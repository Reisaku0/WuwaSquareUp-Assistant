"""Hide and show the dedicated Chrome window while the assistant plays."""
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
    """Only the Playwright thread touches the native window or its CDP session.

    The player alone hides the window. It comes back by itself when the player
    is needed, and then stays until the player hides it again.
    """
    def __init__(self,page,event):
        self.page,self.event=page,event
        self.cdp=page._duel_display.cdp
        self.hidden=False
        self.casting=False
        self.hwnd=None
        self.next_probe=0
        self.reported=''
        event.hide_window=False

    def _bind(self):
        session=self.page.context.browser.new_browser_cdp_session()
        try:
            processes=session.send('SystemInfo.getProcessInfo')['processInfo']
            self.pid,=[p['id'] for p in processes if p['type']=='browser']
        finally:
            session.detach()
        matches=[]
        def collect(hwnd,_):
            # Chrome's own bubbles and menus share the class but have an owner.
            if self._owns(hwnd) and not win32gui.GetWindow(hwnd,win32con.GW_OWNER):
                matches.append(hwnd)
        win32gui.EnumWindows(collect,None)
        self.hwnd,=matches  # Never guess by window title or the active program.

    def _owns(self,hwnd):
        return (win32gui.IsWindow(hwnd) and
                win32process.GetWindowThreadProcessId(hwnd)[1]==self.pid and
                win32gui.GetClassName(hwnd)=='Chrome_WidgetWin_1')

    def _report(self,state,*,again=False):
        # shown: the player may hide it. needed: the player has to use it.
        if state==self.reported and not again:
            return
        self.reported=state
        try:
            print('@window '+state,flush=True)
        except OSError:
            pass  # The launcher may have gone away while releasing the window.

    def _ack(self,frame):
        # No frame data is read, saved or sent outside this browser session.
        if self.casting:
            try:
                self.cdp.send('Page.screencastFrameAck',dict(sessionId=frame['sessionId']))
            except BrowserError:
                pass  # The page may have closed with a final callback pending.

    def _show(self):
        if self.hidden:
            if not self._owns(self.hwnd):
                raise RuntimeError('专用浏览器窗口已变化，无法交还操作')
            win32gui.ShowWindow(self.hwnd,win32con.SW_SHOWNA)
            if not win32gui.IsWindowVisible(self.hwnd):
                raise RuntimeError('专用浏览器窗口未显示')
            self.hidden=False
        if self.casting:
            self.casting=False
            self.cdp.remove_listener('Page.screencastFrame',self._ack)
            try:
                self.cdp.send('Page.stopScreencast')
            except BrowserError:
                pass  # A lost session cannot keep a local capture open.

    def _raise(self):
        """Put the window in front without taking the keyboard from another program."""
        if not self.hwnd:
            self._bind()
        if win32gui.IsIconic(self.hwnd):
            win32gui.ShowWindow(self.hwnd,win32con.SW_SHOWNOACTIVATE)
        # Plain HWND_TOP stays below the active program.
        for order in (win32con.HWND_TOPMOST,win32con.HWND_NOTOPMOST):
            win32gui.SetWindowPos(self.hwnd,order,0,0,0,0,
                                  win32con.SWP_NOMOVE|win32con.SWP_NOSIZE|win32con.SWP_NOACTIVATE)

    def _hide(self):
        if not self.hwnd:
            self._bind()
        if not self._owns(self.hwnd):
            raise RuntimeError('专用窗口已变化')
        if win32gui.IsIconic(self.hwnd):
            # Chrome draws a minimized page slowly even while it is hidden.
            win32gui.ShowWindow(self.hwnd,win32con.SW_SHOWNOACTIVATE)
        # Chrome may throttle the canvas of a hidden window to 1 Hz unless
        # something consumes its frames.
        self.cdp.on('Page.screencastFrame',self._ack)
        self.casting=True
        self.cdp.send('Page.startScreencast',dict(format='jpeg',quality=1,maxWidth=16,maxHeight=9,everyNthFrame=30))
        win32gui.ShowWindow(self.hwnd,win32con.SW_HIDE)
        if win32gui.IsWindowVisible(self.hwnd):
            raise RuntimeError('窗口仍在显示')
        self.hidden=True
        self.next_probe=0

    def call_player(self,*,handed_back=False):
        """The player has to act. A hide asked for earlier no longer counts."""
        self.event.hide_window=False
        # After a stop the player is usually still using the assistant. A pause
        # only interrupts other programs if the game could not be seen at all.
        front=not self.event.is_set() and (self.hidden or not handed_back and self.reported!='needed')
        self._show()
        if front:
            self._raise()
        self._report('needed')

    def sync(self,*,playing=False):
        if (self.event.manual.is_set() or self.event.is_set()
                or self.event.guide is not None or len(self.page.context.pages)!=1):
            self.call_player()
            return
        if not playing and self.reported in ('','needed'):
            return  # Only the game itself ends a login, queue or other request.
        try:
            if self.event.hide_window:
                if not self.hidden:
                    self._hide()
                now=time.monotonic()
                if now>=self.next_probe:
                    self.next_probe=now+3
                    if not self.page.evaluate(_PAINT):
                        raise RuntimeError('画面刷新过慢')
            elif self.hidden:
                self._show()
                self._raise()
            self._report('hidden' if self.hidden else 'shown')
        except Exception:
            self.event.hide_window=False
            self._show()
            self._report('shown',again=True)
            print('  提示   游戏窗口没法一直藏着，已重新显示',flush=True)
