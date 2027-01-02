"""Reversible background play for the packaged Windows Chrome only."""
import ctypes
import time

import win32api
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


def _cloaked(hwnd):
    # A cloaked window still counts as visible to IsWindowVisible. Bit 1 means
    # its own program did it, the others that it is on another virtual desktop.
    state=ctypes.c_uint(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(hwnd),14,ctypes.byref(state),4)
    return state.value


def _on_screen(hwnd):
    return bool(win32api.MonitorFromWindow(hwnd,win32con.MONITOR_DEFAULTTONULL))


class GameWindow:
    """Only the Playwright thread touches the native window or its CDP session."""
    def __init__(self,page,event,hidden):
        self.page,self.event=page,event
        self.cdp=page._duel_display.cdp
        self.casting=False
        self.hwnd=None
        self.next_probe=0
        self.hidden=False
        if hidden:
            self._hide()

    @staticmethod
    def launch_args():
        # Headless Chrome cloaks its own window and no other process may undo
        # that. Open a normal window beyond every screen and hide it instead.
        # The same window must fit on a laptop when the player takes over.
        width=min(1920,win32api.GetSystemMetrics(0)-32)
        height=min(1200,win32api.GetSystemMetrics(1)-96)
        return ['--window-position=-32000,-32000',f'--window-size={max(640,width)},{max(420,height)}']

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
            self._place()
            win32gui.ShowWindow(self.hwnd,win32con.SW_SHOWNA)
            # The player has to see it, but may be typing somewhere else. Plain
            # HWND_TOP stays below the active program without taking its focus.
            for order in (win32con.HWND_TOPMOST,win32con.HWND_NOTOPMOST):
                win32gui.SetWindowPos(self.hwnd,order,0,0,0,0,
                                      win32con.SWP_NOMOVE|win32con.SWP_NOSIZE|win32con.SWP_NOACTIVATE)
            if not win32gui.IsWindowVisible(self.hwnd) or _cloaked(self.hwnd)&1 or not _on_screen(self.hwnd):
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

    def _place(self):
        """Bring a window that was never on a screen to the middle of the main one."""
        if _on_screen(self.hwnd):
            return
        left,top,right,bottom=win32gui.GetWindowRect(self.hwnd)
        area=win32api.GetMonitorInfo(win32api.MonitorFromPoint((0,0),win32con.MONITOR_DEFAULTTOPRIMARY))['Work']
        x=area[0]+max(0,(area[2]-area[0]-(right-left))//2)
        y=area[1]+max(0,(area[3]-area[1]-(bottom-top))//2)
        win32gui.SetWindowPos(self.hwnd,0,x,y,0,0,
                              win32con.SWP_NOSIZE|win32con.SWP_NOZORDER|win32con.SWP_NOACTIVATE)

    def _return_focus(self):
        """Hiding from outside leaves the keyboard with the hidden window."""
        if win32gui.GetForegroundWindow()!=self.hwnd:
            return
        below=win32gui.GetWindow(self.hwnd,win32con.GW_HWNDNEXT)
        while below and (not win32gui.IsWindowVisible(below) or win32gui.IsIconic(below) or _cloaked(below)
                         or not win32gui.GetWindowText(below)):
            below=win32gui.GetWindow(below,win32con.GW_HWNDNEXT)
        ours=win32api.GetCurrentThreadId()
        theirs=win32process.GetWindowThreadProcessId(self.hwnd)[0]
        try:
            win32process.AttachThreadInput(ours,theirs,True)
            try:
                win32gui.SetForegroundWindow(below or win32gui.GetDesktopWindow())
            finally:
                win32process.AttachThreadInput(ours,theirs,False)
        except win32gui.error:
            pass  # Another program took the keyboard first.

    def _hide(self):
        if not self.hwnd:
            self._bind()
        if (len(self.page.context.pages)!=1 or not self._owns(self.hwnd)
                or win32gui.IsIconic(self.hwnd) or not win32gui.IsWindowVisible(self.hwnd)):
            raise RuntimeError('请保留一个正常显示的专用窗口')
        # Chrome may throttle the canvas of a hidden window to 1 Hz unless
        # something consumes its frames.
        self.cdp.on('Page.screencastFrame',self._ack)
        self.casting=True
        self.cdp.send('Page.startScreencast',dict(format='jpeg',quality=1,maxWidth=16,maxHeight=9,everyNthFrame=30))
        if not self._owns(self.hwnd):
            raise RuntimeError('专用窗口已变化')
        win32gui.ShowWindow(self.hwnd,win32con.SW_HIDE)
        if win32gui.IsWindowVisible(self.hwnd):
            raise RuntimeError('窗口仍在显示')
        self._return_focus()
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
