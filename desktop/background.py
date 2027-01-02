"""Reversible background play for the packaged Windows Chrome only."""
import time

import win32con
import win32gui
import win32process
from playwright.sync_api import Error as BrowserError


# A still scene is valid. Check that Chrome is scheduling paints, not that
# the game changed pixels. Four callbacks normally take under 150 ms.
_PAINT = """() => {
    const prev=window.__duelPaint;
    const probe=window.__duelPaint={start:performance.now(),count:0};
    function paint(){
        if (++probe.count<4) requestAnimationFrame(paint);
        else probe.elapsed=performance.now()-probe.start;
    }
    requestAnimationFrame(paint);
    return !prev || probe.start-prev.start<2000 || prev.elapsed<1700;
}"""


class GameWindow:
    """Only the Playwright thread touches the native window or its CDP session."""
    def __init__(self,page,event,hidden):
        self.page,self.event=page,event
        self.cdp=page._duel_display.cdp
        self.hidden=hidden
        self.casting=False
        self.hwnd=None
        self.next_probe=0
        if hidden:
            self._bind()
            self._report()

    @staticmethod
    def size():
        # The same window must fit on a laptop when the player takes over.
        from win32api import GetSystemMetrics
        width=min(1920,GetSystemMetrics(0)-32)
        height=min(1200,GetSystemMetrics(1)-96)
        return f'--window-size={max(640,width)},{max(420,height)}'

    def _bind(self):
        session=self.page.context.browser.new_browser_cdp_session()
        try:
            processes=session.send('SystemInfo.getProcessInfo')['processInfo']
            self.pid,=[p['id'] for p in processes if p['type']=='browser']
        finally:
            session.detach()
        matches=[]
        def collect(hwnd,_):
            if self._owns(hwnd):
                matches.append(hwnd)
        win32gui.EnumWindows(collect,None)
        self.hwnd,=matches  # Never guess by window title or the active program.

    def _owns(self,hwnd):
        return (win32gui.IsWindow(hwnd) and
                win32process.GetWindowThreadProcessId(hwnd)[1]==self.pid and
                win32gui.GetClassName(hwnd)=='Chrome_WidgetWin_1')

    def _report(self):
        try:
            print('@background '+('on' if self.hidden else 'off'),flush=True)
        except OSError:
            pass  # The launcher may have gone away while releasing the window.

    def _ack(self,frame):
        # No frame data is read, saved or sent outside this browser session.
        if self.casting:
            try:
                self.cdp.send('Page.screencastFrameAck',dict(sessionId=frame['sessionId']))
            except BrowserError:
                pass  # The page may have closed with a final callback pending.

    def show(self):
        if self.hidden:
            if not self._owns(self.hwnd):
                raise RuntimeError('专用浏览器窗口已变化，无法交还操作')
            win32gui.ShowWindow(self.hwnd,win32con.SW_SHOWNA)
            if not win32gui.IsWindowVisible(self.hwnd):
                raise RuntimeError('专用浏览器窗口未显示')
            self.hidden=False
            self._report()
        if self.casting:
            self.casting=False
            self.cdp.remove_listener('Page.screencastFrame',self._ack)
            try:
                self.cdp.send('Page.stopScreencast')
            except BrowserError:
                pass  # A lost session cannot keep a local capture open.

    def _hide(self):
        if not self.hwnd:
            self._bind()
        if (len(self.page.context.pages)!=1 or not self._owns(self.hwnd)
                or win32gui.IsIconic(self.hwnd) or not win32gui.IsWindowVisible(self.hwnd)):
            raise RuntimeError('请保留一个正常显示的专用窗口')
        # Native headless startup paints normally. After a window has been
        # shown, hiding it again throttles canvas to 1 Hz without a consumer.
        self.cdp.on('Page.screencastFrame',self._ack)
        self.casting=True
        self.cdp.send('Page.startScreencast',dict(format='jpeg',quality=1,maxWidth=16,maxHeight=9,everyNthFrame=30))
        if not self._owns(self.hwnd):
            raise RuntimeError('专用窗口已变化')
        win32gui.ShowWindow(self.hwnd,win32con.SW_HIDE)
        if win32gui.IsWindowVisible(self.hwnd):
            raise RuntimeError('窗口仍在显示')
        self.hidden=True
        self.next_probe=0
        self._report()

    def sync(self,*,playing=False):
        if (not self.event.background or self.event.manual.is_set() or self.event.is_set()
                or self.event.guide is not None or len(self.page.context.pages)!=1):
            self.show()
            return
        if not playing:
            return
        try:
            if not self.hidden:
                self._hide()
            now=time.monotonic()
            if now>=self.next_probe:
                self.next_probe=now+3
                if not self.page.evaluate(_PAINT):
                    raise RuntimeError('画面刷新过慢')
        except Exception:
            self.event.background=False  # Only this run. A new start can try again.
            self.show()
            print('@background fallback',flush=True)
            print('  提示   后台窗口或画面刷新不稳定，已改用可见窗口继续',flush=True)
