"""Run the OK-WW task in a private Chrome, or explicitly attach to OK-WW."""
import argparse
from contextlib import contextmanager, nullcontext
import ctypes
import gzip
import hashlib
import importlib.metadata
import importlib.util
import json
import logging
import os
import re
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
from types import SimpleNamespace

TASKS = Path(__file__).resolve().parent / 'ok_tasks'
DESKTOP_HOME = None
BROWSERS = TASKS.parent / '.cache' / 'browser'
DRIVER = BROWSERS.parent / 'playwright-1.65.2-cp312'
# OK-WW 4.0.3 ships CPython 3.12 on Windows x64. Some clean installs omit
# Playwright. Only these two pinned wheels are needed, even without pip.
WHEELS = (
    ('51/9b/f071a3f3250017941a9d0ae27b8fe4deb141ce37b6b9fa176ff5bf8f34df/playwright-1.65.2-py3-none-win_amd64.whl',
     'd0aec9e1c97b6f497f3d9f2ad6e1b7f299968e61239d71f100298b0690f3c776'),
    ('c3/71/d79f1791f824f8ff15c2978746640467ae932a2365e0201069f7f272395f/greenlet-3.5.6-cp312-cp312-win_amd64.whl',
     '7ac4abb3877c43af320392c664774eef6fa2cc063c79a55fc02d844a3cbe7395'),
)
GOALS = {'fast': '拿满奖励', 'all': '全部收集', 'caps': '收瓶盖'}
EXPECTED_MINUTES={'fast':300,'all':360,'caps':210}
MODES = {**GOALS,'table':'只打牌'}
CLOUD = 'https://mc.kurogames.com/cloud/'


class Stopped(Exception):
    pass


class Disconnected(Stopped):
    pass


class DisplayChanged(Disconnected):
    """Reacquire the visible UI before applying any more coordinates."""


VIEWPORT = {'width':1920, 'height':1080}
# The web client mounts different streaming providers in different containers.
# Enhanced rendering can keep a decoder video under a canvas in the same player.
GAME_ROOTS = '#game-video, #game-video-huoshan, #game-video-tencent'
PLAYER = (f':is({GAME_ROOTS}) :is(video, canvas):visible, '
          'video:visible, canvas#sr-canvas.gmsdk-video-player:visible')


def driver_available():
    try:
        spec=importlib.util.find_spec('playwright')
        return bool(spec and spec.origin and importlib.util.find_spec('greenlet')
                    and importlib.metadata.version('playwright')=='1.65.2'
                    and importlib.metadata.version('greenlet')=='3.5.6'
                    and (Path(spec.origin).parent/'driver/node.exe').is_file())
    except importlib.metadata.PackageNotFoundError:
        return False


def prepare_driver(event):
    if driver_available():
        return
    if sys.version_info[:2]!=(3,12) or sysconfig.get_platform()!='win-amd64':
        raise Stopped('自动补齐浏览器组件需要 OK-WW 的 Windows x64 Python 3.12')
    if not DRIVER.exists():
        import urllib.request
        import zipfile
        print('  阶段   正在为当前脚本下载并校验浏览器组件，不修改 OK-WW',flush=True)
        try:
            DRIVER.parent.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=DRIVER.parent) as temp:
                payload=Path(temp)/'packages'
                for source,digest in WHEELS:
                    wheel=Path(temp)/'package.whl'
                    checksum=hashlib.sha256()
                    with urllib.request.urlopen('https://files.pythonhosted.org/packages/'+source,
                                                timeout=45) as response, wheel.open('wb') as out:
                        while block:=response.read(256*1024):
                            if event.is_set():
                                raise Stopped('已按 F8 停止')
                            if out.tell()+len(block)>48*1024*1024:
                                raise Stopped('浏览器组件大小异常，未安装')
                            checksum.update(block)
                            out.write(block)
                    if checksum.hexdigest()!=digest:
                        raise Stopped('浏览器组件校验失败，未安装，请重新运行')
                    with zipfile.ZipFile(wheel) as archive:
                        archive.extractall(payload)
                payload.rename(DRIVER)
        except (OSError,zipfile.BadZipFile) as exc:
            raise Stopped('无法准备浏览器组件，请检查 PyPI 连接和任务目录写入权限') from exc
    sys.path.insert(0,str(DRIVER))
    if not driver_available():
        raise Stopped('专用浏览器组件不完整，请将任务包解压到新的可写目录')


def chrome_binary(pw,event):
    """Install the full Chrome for Testing pinned by this OK-WW Playwright build."""
    exe=Path(pw.chromium.executable_path).resolve()
    if (not exe.is_relative_to(BROWSERS.resolve()) or exe.name!='chrome.exe'
            or exe.parent.name not in ('chrome-win64','chrome-win32')):
        raise Stopped('此版本的 Playwright 未提供专用 Chrome，请检查 OK-WW 版本')
    files=[exe,exe.parent.parent/'INSTALLATION_COMPLETE',
           *(exe.parent/f for f in ('chrome.dll','icudtl.dat','resources.pak','locales/zh-CN.pak'))]
    if not all(p.is_file() for p in files):
        print('  阶段   正在下载专用 Chrome',flush=True)
        env=dict(os.environ,PLAYWRIGHT_SKIP_BROWSER_GC='1',PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT='60000')
        for key in ('PLAYWRIGHT_DOWNLOAD_HOST','PLAYWRIGHT_CHROMIUM_DOWNLOAD_HOST',
                    'PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD','NODE_TLS_REJECT_UNAUTHORIZED'):
            env.pop(key,None)
        # Never invoke "install chrome", which targets the system browser.
        import playwright
        driver=Path(playwright.__file__).resolve().parent/'driver'
        cmd=[driver/'node.exe',driver/'package/cli.js','install','--no-shell','chromium']
        try:
            with subprocess.Popen(cmd,env=env,stdin=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as result:
                deadline=time.monotonic()+900
                while result.poll() is None:
                    if event.wait(.25) or time.monotonic()>deadline:
                        result.terminate()
                        if event.is_set():
                            raise Stopped('已停止下载，未打开云游戏')
                        raise subprocess.TimeoutExpired(cmd,900)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise Stopped('专用 Chrome 下载未完成，请检查网络和目录写入权限后重试') from exc
        if event.is_set():
            raise Stopped('已按 F8 停止，未打开云游戏')
        if result.returncode or not all(p.is_file() for p in files):
            raise Stopped('专用 Chrome 安装不完整，请检查网络和磁盘空间后重试，未调用系统浏览器')
    return exe


# Let the SDK cache one set of methods at startup. During a handoff these
# methods must follow the current owner, even if the SDK saved a reference.
_POINTER_OWNER="""install => {
    const doc=Document.prototype, el=Element.prototype;
    const real=Object.getOwnPropertyDescriptor(doc,'pointerLockElement').get;
    const request=el.requestPointerLock, exit=doc.exitPointerLock;
    install();
    const fake=Object.getOwnPropertyDescriptor(doc,'pointerLockElement').get;
    const simulate=el.requestPointerLock, release=doc.exitPointerLock;
    let player=false;
    Object.defineProperty(doc,'pointerLockElement',{configurable:true,
        get(){ return (player ? real : fake).call(this); }});
    el.requestPointerLock=function(...args){
        return (player ? request : simulate).apply(this,args);
    };
    doc.exitPointerLock=function(){
        return (player ? exit : release).call(this);
    };
    const unlock=()=>{
        const target=real.call(document);
        if (!player && target) {
            // Keep the SDK in relative mode while freeing Chrome's real cursor.
            window.__okFakePointerLock=target;
            exit.call(document);
        }
    };
    // An outstanding native request may finish after the player presses F9.
    document.addEventListener('pointerlockchange',unlock,true);
    window.__duelPlayerWalk=enabled=>{
        if (player===enabled) return;
        player=enabled;
        // Only drop our simulated lock. The SDK interprets the synthetic
        // unlock event from release() as Escape and opens the terminal.
        // A real player-initiated exit still uses the native method above.
        if (player) window.__okFakePointerLock=null;
        else unlock();
    };
    // CDP scales client coordinates, but Chrome reports camera deltas in
    // physical pixels. Preserve the calibrated turns only for automation.
    for (const type of ['pointermove','mousemove']) {
        let previous;
        window.addEventListener(type,e=>{
            const scale=window.__duelScale;
            if (player || !scale || scale===1 || !e.isTrusted) { previous=null; return; }
            const point={movementX:e.clientX,movementY:e.clientY};
            for (const key of ['movementX','movementY']) {
                const raw=e[key]/scale;
                // Use the exact logical distance when the physical pixel was
                // rounded, without treating a recenter or tab switch as a turn.
                const delta=previous ? point[key]-previous[key] : raw;
                const value=Math.abs(raw-delta)<=1/scale+.01 ? delta : raw;
                Object.defineProperty(e,key,{value:Math.round(value),configurable:true});
            }
            previous=point;
        },true);
    }
}"""


class _FrameStats:
    """No text or images from the page may cross the diagnostics channel."""
    def __init__(self):
        self.enabled=os.environ.get('DUEL_WORKER_PIPE')=='1'
        self.width=self.height=0
        self.scale=self.zoom=1
        self.renderer='none'
        self.reset()

    def reset(self):
        self.counts=dict.fromkeys(('direct','empty','dialog','error','stream','raf','screenshot','fit','front'),0)
        self.due=time.monotonic()+30

    def record(self,key):
        if not self.enabled:
            return
        self.counts[key]+=1
        if key in ('error','screenshot') and self.counts[key]==1:
            self.emit('error' if key=='error' else 'fallback')
        elif key not in ('empty','dialog','error') and time.monotonic()>=self.due:
            # Count a miss and the resulting read in the same sample.
            self.emit('sample')

    def emit(self,event):
        if not self.enabled or not any(self.counts.values()):
            return
        data=dict(event=event,renderer=self.renderer,width=self.width,height=self.height,
                  scale=round(self.scale,4),zoom=round(self.zoom,4),**self.counts)
        try:
            print('@frames '+json.dumps(data,separators=(',',':')),flush=True)
        except OSError:
            self.enabled=False
        # Error snapshots are cumulative within the current 30-second interval.
        if event in ('end','sample'):
            self.reset()


class _GameDisplay:
    """One dedicated Chrome tab. Keep the stream and OCR at 1080p, scale only its presentation."""
    def __init__(self,page):
        self.cdp=page.context.new_cdp_session(page)
        self.outer=None
        self.scale=self.zoom=1
        self.lobby=None
        self.stats=_FrameStats()

    def restore(self,page):
        if self.outer is not None:
            self.cdp.send('Emulation.clearDeviceMetricsOverride')
            self.outer=None
            self.scale=self.zoom=1
            page.evaluate('window.__duelScale=1')

    def fit(self,page,lobby):
        # Measure the content area, excluding the actual tab strip, taskbar
        # and window frame. A maximized and a restored window differ here.
        if self.outer is not None and self.lobby==lobby:
            # A retry on the same page must not briefly drop the fitted scale.
            current=page.evaluate("""() => [outerWidth,outerHeight,!!document.fullscreenElement,
                innerWidth,innerHeight,visualViewport.scale,devicePixelRatio]""")
            if (current[:3]==self.outer and current[3:5]==[VIEWPORT['width'],VIEWPORT['height']]
                    and all(abs(x-1)<=.001 for x in current[5:])):
                view=self.cdp.send('Page.getLayoutMetrics')['cssVisualViewport']
                if abs(view.get('zoom',1)-self.zoom)<=.001:
                    page.evaluate('s=>window.__duelScale=s',self.scale*self.zoom)
                    return
        self.restore(page)
        self.cdp.send('Emulation.setPageScaleFactor',{'pageScaleFactor':1})
        view=self.cdp.send('Page.getLayoutMetrics')['cssVisualViewport']
        w,h=view['clientWidth'],view['clientHeight']
        # Chrome remembers site zoom independently of monitor DPI. Compensate
        # in this tab only, without shortcuts or changing the user's setting.
        self.zoom=view.get('zoom',1)
        outer=page.evaluate('[outerWidth,outerHeight,!!document.fullscreenElement]')
        if min(w,h)<=0:
            raise DisplayChanged('窗口不可见，正在等待云游戏画面')
        # Playwright's lobby locators expect 1:1 input. Once in game all
        # input goes through Controls, including camera motion and drags.
        self.scale=1 if lobby else min(w/VIEWPORT['width'],h/VIEWPORT['height'])
        size={key:round(value*self.zoom) for key,value in VIEWPORT.items()}
        self.cdp.send('Emulation.setDeviceMetricsOverride',dict(
            **size,deviceScaleFactor=1/self.zoom,mobile=False,scale=self.scale,dontSetVisibleSize=True))
        self.outer=outer
        self.lobby=lobby
        self.stats.width,self.stats.height=w,h
        self.stats.scale,self.stats.zoom=self.scale,self.zoom
        self.stats.record('fit')
        page.evaluate('s=>window.__duelScale=s',self.scale*self.zoom)


def fit_viewport(page,*,lobby=False):
    display=getattr(page,'_duel_display',None)
    if display is None:  # An explicitly attached OK-WW tab keeps its own browser settings.
        page.set_viewport_size(VIEWPORT)
    else:
        display.fit(page,lobby)


def restore_lobby(page,*,force=False):
    display=getattr(page,'_duel_display',None)
    if display is not None and display.outer is not None and (force or not has_stream(page)):
        display.restore(page)


def capture_css(page,*,clip=None,timeout=4200):
    """Read logical CSS pixels without changing the fitted view or input mapping."""
    import base64
    display=getattr(page,'_duel_display',None)
    if display is None:
        if clip:
            return page.screenshot(timeout=timeout,clip=clip)
        return page.screenshot(timeout=timeout,scale='css',type='jpeg',quality=97)
    if clip:
        # Chrome's screenshot clip is expressed in zoomed page units.
        view=display.cdp.send('Page.getLayoutMetrics')['cssVisualViewport']
        if abs(view.get('zoom',1)-display.zoom)>.001 or abs(view['scale']-1)>.001:
            raise DisplayChanged('大厅缩放已改变，未读取旧位置的时长')
        options=dict(clip=dict(scale=1,**{k:v*display.zoom for k,v in clip.items()}))
    else:
        options=dict(format='jpeg',quality=97)
    image=display.cdp.send('Page.captureScreenshot',dict(fromSurface=True,**options),timeout=timeout)
    return base64.b64decode(image['data'],validate=True)


def _show_game(page):
    window=getattr(page,'_duel_window',None)
    if window is not None:
        window.show()


def _player_walk(page,enabled):
    if getattr(page,'_duel_display',None) is not None and not page.is_closed() and page.url.startswith(CLOUD):
        page.evaluate('enabled=>window.__duelPlayerWalk?.(enabled)',enabled)


def _hand_back(page):
    _stop_frame_stream(page)
    _show_game(page)
    try:
        _player_walk(page,True)
    except Exception:
        pass  # Closing or reloading a retained tab must not restart the route.


@contextmanager
def dedicated_page(pw,event,*,manual=False,browser_installer=None):
    from playwright.sync_api import Error as BrowserError
    from ok.device.capture_methods.browser import FAKE_POINTER_LOCK_JS
    local=os.environ.get('LOCALAPPDATA')
    if not local or not Path(local).is_absolute():
        raise Stopped('没有可用的 Windows 本地应用数据目录')
    profile=Path(local)/'WuwaBlockDuel'/'Chrome'
    exe=(browser_installer or chrome_binary)(pw,event)
    if event.is_set():
        raise Stopped('已按 F8 停止')
    factory=None if manual else getattr(event,'window_factory',None)
    hidden=bool(factory and event.background and not event.manual.is_set())

    def open_chrome(background):
        return pw.chromium.launch_persistent_context(
            user_data_dir=profile,executable_path=exe,headless=False,chromium_sandbox=True,
            no_viewport=True,locale='zh-CN',accept_downloads=False,
            ignore_default_args=['--password-store=basic','--use-mock-keychain'],
            args=[*(factory.launch_args() if background else ['--start-maximized']),
                  '--no-default-browser-check','--no-first-run',
                  '--disable-extensions','--disable-sync','--force-device-scale-factor=1',
                  '--force-color-profile=srgb','--disable-direct-composition',
                  '--disable-background-timer-throttling','--disable-backgrounding-occluded-windows',
                  '--disable-renderer-backgrounding'])
    context=None
    try:
        while True:
            try:
                context=open_chrome(hidden)
                page=context.pages[0] if context.pages else context.new_page()
                page._duel_display=_GameDisplay(page)
                if factory:
                    page._duel_window=factory(page,event,hidden)
                break
            except Exception as exc:
                # Only switch before navigation. Never reconnect a live game
                # merely to display it, or wait on an unreturnable window.
                if not hidden:
                    raise Stopped('无法启动专用 Chrome，请勿重复启动任务，并检查浏览器目录是否可写') from exc
                if context:
                    context.close()
                    context=None
                if event.is_set():
                    raise Stopped('已按 F8 停止')
                hidden=False
                event.background=False
                print('@background fallback',flush=True)
                print('  提示   无法验证后台窗口，已切换至可见窗口',flush=True)
        print(f'  阶段   专用 Chrome {context.browser.version} · 扩展和同步已禁用',flush=True)
        if not manual:
            page.add_init_script(script=f'if (location.origin==="https://mc.kurogames.com") ({_POINTER_OWNER})({FAKE_POINTER_LOCK_JS})')
        try:
            page.goto(CLOUD+'#/',wait_until='domcontentloaded',timeout=60000)
        except BrowserError as exc:
            if page.is_closed() or event.is_set():
                raise Stopped('专用 Chrome 已关闭或收到停止指令') from exc
            raise Disconnected('专用 Chrome 暂时无法连接云鸣潮') from exc
        yield page
    finally:
        if context and context.browser and context.browser.is_connected():
            context.close()


def game_keys(root):
    path=root/'Game Hotkey.json'
    keys=json.loads(path.read_text('utf-8-sig')) if path.is_file() else {}
    if not isinstance(keys,dict):
        raise Stopped('无法读取 OK-WW 热键配置')
    return {k:keys.get(k,default) for k,default in (('Wheel Key','tab'),('Tool Key','t'))}


_DISCONNECT=re.compile('已[和与]服务器断开连接|云服务错误.{0,8}(1020|4012)|网络连接已断开|'
                       '服务器连接中断|游戏异常关闭|云游戏服务异常|云游戏重连失败')
_QUEUE_PICK='请自行选择排队队列 · 选完自动继续'
_QUEUE_WAIT=re.compile(r'正在(?:为您|为你)?排队|排队中|排队人数|排队位置|排队进度|前方(?:还)?(?:有|剩)?\d+人|'
                       r'预计排队时[间长]|(?:退出|取消|离开)排队|已排队\d+|排队等待中|正在等待进入游戏')
_TIME_LABEL=re.compile(r'(?:剩余|可用)?免费(?:游玩|游戏)?时[长间]|(?:剩余|可用)(?:游玩|游戏)?时[长间]|'
                       r'(?:游玩|游戏)时[长间]剩余')
_DURATION=re.compile(r'(?:(\d{1,5})(?:小时|时|h))?(?:(\d{1,6})(?:分钟|分|min))?(?:(\d{1,2})(?:秒|s))?',re.I)
_PASS_DAYS=re.compile(r'(?:正在享受畅玩卡权益|畅玩卡(?:权益)?(?:消耗中|生效中|有效期|剩余|还剩))'
                      r'(?:剩余)?(?:时长|时间)?[:：]?(\d{1,4})天')
_OFFER=re.compile(r'每日|每天|赠送|领取|购买|兑换|充值|累计|上限|限时|新购|续费|开通|可领|登录送')
_PRODUCT=re.compile(r'[/／每](?:日|天)|上限|后(?:领取|刷新|重置)|仅需|售价|特惠|体验装|'
                    r'(?:立即|可)(?:领取|兑换|购买|开通)|[¥￥]|[0-9]+(?:个?库币|元)')


def _pass_days(text):
    # A bare product name with a number of days is not an active subscription.
    values=set()
    for card in _PASS_DAYS.finditer(text):
        if _OFFER.search(text[max(0,card.start()-5):card.start()]) or _PRODUCT.match(text,card.end()):
            continue
        values.add(int(card[1]))
    return values.pop() if len(values)==1 else 0


def _portal_text(page):
    # Visible page text only. Do not enter the authentication iframe or read
    # input values. Never pass this string to logging or diagnostics.
    text=page.evaluate("() => document.body?.innerText || ''")
    return re.sub(r'\s+','',text).replace('：',':')


def disconnect_notice(page):
    return bool(_DISCONNECT.search(_portal_text(page)))


def _queue_state(text):
    if '排队模式偏好' in text or '请选择排队队列' in text:
        return _QUEUE_PICK
    if _DISCONNECT.search(text):
        return ''  # A connection error can cover the old queue surface.
    return '正在排队' if _QUEUE_WAIT.search(text) else ''


def queue_notice(page):
    return _queue_state(_portal_text(page))


def _minute_values(text):
    """Only labelled balances, never a daily grant, price or combined paid total."""
    found=set()
    labels=list(_TIME_LABEL.finditer(text))
    explicit=any('免费' in m[0] for m in labels)
    for label in labels:
        if '免费' not in label[0] and (explicit or re.search('畅玩卡|付费|库币|充值|购买',text)):
            continue
        before=text[max(0,label.start()-5):label.start()]
        if ((_OFFER.search(before) or before.endswith(('付费','非','不含')))
                and not re.match(r'[:：]?0(?:分钟|分|秒)',text[label.end():])):
            continue
        tail=re.sub(r'^[:：]?(?:剩余|可用|还有|仅剩)?[:：]?', '',text[label.end():])
        unit=re.match(r'[(（]分钟[)）][:：]?(\d{1,6})(?![\d.:：])',tail)
        clock=re.match(r'(\d{1,5})[:：]([0-5]\d)[:：]([0-5]\d)(?!\d)',tail)
        value=unit or clock or _DURATION.match(tail)
        if not value[0] or tail[value.end():].startswith(('天','日','后可领')) or _PRODUCT.match(tail,value.end()):
            continue
        if unit:
            found.add(int(unit[1]))
            continue
        hours,minutes,seconds=map(int,value.groups('0'))
        if not clock and (seconds>=60 or hours and minutes>=60):
            continue
        found.add(hours*60+minutes+int(seconds>0))
    return found


def _free_minutes(text):
    found=_minute_values(text)
    return found.pop() if len(found)==1 else None


def _lobby_minutes(page,event):
    """Read only the balance column of the signed-in lobby. Never save the image."""
    import cv2
    import numpy as np
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    # This fallback runs only for a missing quantity, never to override zero,
    # resolve conflicting balances or infer ownership from an advertisement.
    reader=getattr(event,'lobby_reader',None)
    if reader is None:
        reader=event.lobby_reader=ONNXPaddleOcr(use_angle_cls=False,use_npu=False,use_openvino=True)
    if event.is_set() or login_prompt(page):
        return None
    raw=capture_css(page,clip=dict(x=1180,y=320,width=720,height=590),timeout=2200)
    crop=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    if crop is None:
        return None
    rows=reader.ocr(crop,cls=False)[0] or []
    # The free balance must be one complete row above the visible entry,
    # not a number borrowed from the paid row or a banner elsewhere.
    rows=[(box[0][1],re.sub(r'\s+','',line)) for box,(line,score) in rows if score>=.90]
    buttons=[y for y,line in rows if line=='进入游戏']
    if len(buttons)!=1:
        return None
    free=[line for y,line in rows if 0<buttons[0]-y<300 and '免费' in line]
    if len(free)==1 and re.match(r'^(?:剩余|可用)?免费(?:游玩|游戏)?时[长间]',free[0]):
        return _free_minutes(free[0])
    return None


def _forget_time(event):
    """A new login or lobby invalidates both balances, even on the same tab."""
    had_balance=getattr(event,'pass_days',0) or getattr(event,'free_minutes',None) is not None
    event.free_minutes=event._time_state=None
    event.pass_days=0
    if had_balance and os.environ.get('DUEL_WORKER_PIPE')=='1':
        print('@passdays 0\n@minutes None',flush=True)


def _time_check(text,event,*,playing=False,visual=None):
    minutes=_free_minutes(text) if visual is None else visual
    days=_pass_days(text)
    if minutes is None and not days and playing and not _PASS_DAYS.search(text):
        return
    if playing and not _PASS_DAYS.search(text):
        days=getattr(event,'pass_days',0)
    if days!=getattr(event,'pass_days',0):
        event._time_state=None
    if days!=getattr(event,'pass_days',0) and os.environ.get('DUEL_WORKER_PIPE')=='1':
        print('@passdays '+str(days),flush=True)
    event.pass_days=days
    if os.environ.get('DUEL_WORKER_PIPE')=='1' and minutes!=getattr(event,'free_minutes',None):
        print('@minutes '+str(minutes),flush=True)
    event.free_minutes=minutes
    if minutes==0 and not days:
        raise Stopped('免费时长已用完，请自行确认剩余权益，未使用库币')
    expected=getattr(event,'expected_minutes',0)
    state='card' if days else 'unknown' if minutes is None else 'low' if minutes<expected else 'ok'
    if state==getattr(event,'_time_state',None):
        return  # Keep the measured value current without notifying each minute.
    event._time_state=state
    if state=='card':
        print(f'  阶段   畅玩卡剩余 {days} 天'+(f' · 免费时长 {minutes} 分钟' if minutes is not None else ''),flush=True)
    elif state=='unknown':
        print('  提示   未读到剩余免费时长，请留意云游戏提示',flush=True)
    elif state=='low':
        basis='按剩余进度' if getattr(event,'has_estimate',False) else '从头开始'
        print(f'  提示   剩余免费时长 {minutes} 分钟 · {basis}预计约 {expected} 分钟，时长可能不足',flush=True)
    else:
        print(f'  阶段   剩余免费时长 {minutes} 分钟',flush=True)


def check_cloud_notice(page):
    text=_portal_text(page)
    if '游玩时间已全部耗尽' in text:
        raise Stopped('游玩时间已全部耗尽，请自行处理时长，未使用库币')
    if re.search(r'(?:免费|剩余|可用|游戏|游玩)(?:游玩|游戏)?时[长间](?:已|已经)?(?:全部)?(?:耗尽|用完|用尽|为零|消耗完毕)',text):
        raise Stopped('免费时长已用完，请自行确认剩余权益，未使用库币')
    if re.search('别处登录|其他设备登录|异地登录|账号冲突|是否退出游戏|顶号|强制登录',text):
        raise Stopped('发现退出或登录冲突提示，未操作')
    if re.search(r'(?:免费时长即将耗尽|畅玩卡权益即将失效).{0,12}使用付费时长',text):
        raise Stopped('即将使用付费时长，请先在云鸣潮处理付费提示，助手未确认付费')
    if re.search(r'确认支付|确认购买|确认付费|确认扣费|自动续费|(?:使用|扣除|消耗|支付|扣取|花费|扣减).{0,10}库币|'
                 r'库币(?:支付|购买|不足|扣费|继续|消耗中|计费中)|(?:付费|购买)继续|(?:继续|开始)付费|'
                 r'付费时长(?:消耗中|计费中)|(?:即将|将|将会|自动|正在)(?:优先|自动)?(?:切换至|转为|使用|消耗)(?:付费时长|付费模式)',text):
        raise Stopped('云游戏出现付费提示，请自行选择，未使用库币')
    if re.search('时长不足(?![0-9])',text) and not _free_minutes(text):
        raise Stopped('云游戏提示时长不足，请核对免费权益，未使用库币')
    return text


def _reconnect(page,event):
    """Only an explicit recovery action may dismiss a disconnect notice."""
    restore_lobby(page,force=True)
    for label in ('重新连接','重新连接游戏','重连','重新进入游戏','重新进入','重试','返回大厅'):
        button=page.get_by_text(label,exact=True).filter(visible=True)
        if button.count()!=1:
            continue
        dialogs=page.locator('dialog:visible,[role=dialog]:visible,[aria-modal=true]:visible')
        if dialogs.count() and (dialogs.count()!=1 or not dialogs.get_by_text(label,exact=True).count()
                                or not _DISCONNECT.search(re.sub(r'\s+','',dialogs.inner_text()))):
            continue
        if event.is_set() or login_prompt(page):
            return False
        text=check_cloud_notice(page)
        _time_check(text,event,playing=True)
        if event.is_set() or not _DISCONNECT.search(text) or _queue_state(text):
            return False
        button.click(timeout=2400)
        return True
    return False


def login_prompt(page,event=None):
    # The SDK may leave a hidden iframe behind after authentication. Never
    # read its contents. Only a frame covering the page should block input.
    visible=(page.locator('input:visible,textarea:visible,[contenteditable=true]:visible').count()
            or page.locator('iframe.kr-sdk-iframe:visible').evaluate_all(
                '(frames) => frames.includes(document.elementFromPoint(innerWidth/2,innerHeight/2))'))
    if visible and event is not None:
        _forget_time(event)
    return visible


_LOBBY_HINT='点击空白区域关闭'
_LOBBY_WAIT='先关掉云鸣潮的弹窗 · 关掉后助手会接着来'


def _lobby_cover(page,entry):
    """A plain overlay can intercept the entry even without a dialog role."""
    if page.locator('dialog:visible,[aria-modal=true]:visible,[role=dialog]:visible').count():
        return True
    if page.get_by_text(_LOBBY_HINT,exact=True).filter(visible=True).count():
        return True
    return entry.evaluate_all("""buttons => {
        if (buttons.length!==1) return true;
        const el=buttons[0];
        const r=el.getBoundingClientRect();
        const top=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
        return !!top && !el.contains(top) && !top.contains(el);
    }""")


def _dismiss_lobby_cover(page,event):
    """Only a verified, non-interactive part of the hint's own backdrop."""
    hint=page.get_by_text(_LOBBY_HINT,exact=True).filter(visible=True)
    entry=page.get_by_text('进入游戏',exact=True).filter(visible=True)
    if hint.count()!=1 or entry.count()!=1 or login_prompt(page,event):
        return False
    label=hint.element_handle(timeout=500)
    button=entry.element_handle(timeout=500)
    text=check_cloud_notice(page)
    if (_queue_state(text) or _DISCONNECT.search(text) or not page.url.startswith(CLOUD)
            or event.is_set()):
        return False
    # Hit-test and dispatch together. A fading overlay must never pass a
    # physical click to the underlying lobby, even during a long cloud frame.
    return page.evaluate(r"""([label,entry,expected,notice])=>{
        if (!label?.isConnected || !entry?.isConnected || label.innerText?.trim()!==expected ||
            document.body.innerText.replace(/\s+/g,'').replaceAll('：',':')!==notice) return false;
        const visible=e=>e.getClientRects().length && getComputedStyle(e).visibility==='visible';
        if (!visible(label) || !visible(entry) ||
            [...document.querySelectorAll('input,textarea,[contenteditable=true],iframe')].some(visible))
            return false;
        const dialogs=[...document.querySelectorAll('dialog,[aria-modal=true],[role=dialog]')].filter(visible);
        if (dialogs.some(d=>!d.contains(label))) return false;
        let layer=label;
        while (layer.parentElement && layer.parentElement!==document.body &&
               !layer.parentElement.contains(entry) && !dialogs.includes(layer))
            layer=layer.parentElement;
        if (layer===label || layer.contains(entry) ||
            /领取|购买|支付|登录|充值|兑换|续费|库币/.test(layer.innerText)) return false;
        const r=layer.getBoundingClientRect();
        const active='button,a,input,textarea,select,label,iframe,video,canvas,img,svg,[role=button],[role=link],[tabindex],[contenteditable=true]';
        const range=document.createRange();
        const walker=document.createTreeWalker(layer,NodeFilter.SHOW_TEXT);
        const avoid=[];
        for(let n; n=walker.nextNode();) {
            if (!n.data.trim()) continue;
            range.selectNodeContents(n);
            avoid.push(...range.getClientRects());
        }
        for (const [fx,fy] of [[.12,.18],[.88,.18],[.12,.78],[.88,.78],[.5,.85]]) {
            const x=r.x+fx*r.width, y=r.y+fy*r.height;
            const hit=document.elementFromPoint(x,y);
            if (!hit || !layer.contains(hit) || hit.closest(active) ||
                !['DIV','SECTION','DIALOG','ASIDE'].includes(hit.tagName) ||
                (hit!==layer && (hit.onclick || getComputedStyle(hit).cursor==='pointer')) ||
                avoid.some(b=>x>=b.left-8 && x<=b.right+8 && y>=b.top-8 && y<=b.bottom+8)) continue;
            hit.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window,clientX:x,clientY:y}));
            return true;
        }
        return false;
    }""",[label,button,_LOBBY_HINT,text])


def resume_stream(page,event,*,wait_login=False):
    """Let the user handle a first login. Only enter an authenticated cloud session."""
    from playwright.sync_api import TimeoutError as BrowserTimeout
    restore_lobby(page)
    _forget_time(event)
    end=time.monotonic()+240
    login_until=None
    login_seen=entry_seen=None
    launched=False
    queue=''
    disconnected_at=None
    retried=False
    sample=None
    awaiting_entry=False
    covered=notified=False
    dismissals=0
    scans=0
    while True:
        if event.is_set() or page.is_closed() or not page.url.startswith(CLOUD):
            raise Stopped('云游戏页面已离开或收到停止指令')
        window=getattr(page,'_duel_window',None)
        if window is not None:
            window.sync()
        text=check_cloud_notice(page)
        # The player may have to choose the queue. Neither queue status uses
        # up the login or launch timeout, even when a canvas already exists.
        pending=_queue_state(text)
        if pending:
            if queue!=pending:
                if pending==_QUEUE_PICK:
                    _show_game(page)
                restore_lobby(page,force=True)
                print('  阶段   '+pending,flush=True)
            queue=pending
            covered=notified=False
            login_until=disconnected_at=None
            login_seen=entry_seen=None
            awaiting_entry=False
            sample=None
            event.wait(1)
            continue
        if queue:
            queue=''
            end=time.monotonic()+240
            print('  阶段   等待恢复云端画面',flush=True)
        if not awaiting_entry and time.monotonic()>=(login_until or end):
            break
        entry=page.get_by_text('进入游戏',exact=True).filter(visible=True)
        if login_prompt(page,event) or (wait_login and not launched and not entry.count()
                and page.get_by_text('开始游戏',exact=True).first.is_visible() and not has_stream(page)):
            if not wait_login:
                raise Stopped('需要用户登录，未提交输入')
            _forget_time(event)
            launched=False
            entry_seen=sample=None
            covered=notified=False
            awaiting_entry=False
            # A saved login initially paints the signed-out shell.
            if login_seen is None:
                restore_lobby(page,force=True)
                login_seen=time.monotonic()
            if time.monotonic()-login_seen<2:
                event.wait(.35)
                continue
            if login_until is None:
                _show_game(page)
                print('  阶段   请在专用 Chrome 完成登录或验证，登录后自动继续 · F8 停止',flush=True)
                login_until=time.monotonic()+600
            event.wait(.75)
            continue
        login_seen=None
        if login_until:
            end=time.monotonic()+240
            login_until=None
        if _DISCONNECT.search(text):
            _forget_time(event)
            covered=notified=False
            entry_seen=sample=None
            awaiting_entry=False
            if disconnected_at is None:
                print('  阶段   正在重连云游戏',flush=True)
                disconnected_at=time.monotonic()
                retried=launched=False
            if not retried:
                retried=_reconnect(page,event)
            if time.monotonic()-disconnected_at>12:
                raise Disconnected('云服务连接已中断')
        elif not entry.count() and has_stream(page):
            _time_check(text,event,playing=launched)
            return launched
        elif not launched and entry.count()==1:
            disconnected_at=None
            try:
                if _lobby_cover(page,entry):
                    if not covered:
                        _forget_time(event)
                    covered=True
                    entry_seen=sample=None
                    end=time.monotonic()+240
                    if not notified and dismissals<3 and _dismiss_lobby_cover(page,event):
                        dismissals+=1
                    elif not notified:
                        _show_game(page)
                        print('  阶段   '+_LOBBY_WAIT,flush=True)
                        notified=True
                    event.wait(.6)
                    continue
            except BrowserTimeout:
                # The overlay or the entry vanished while it was being read.
                sample=None
                event.wait(.35)
                continue
            if covered:
                covered=notified=awaiting_entry=False
                end=time.monotonic()+240
            if awaiting_entry:
                # A late balance update cannot click through a manual decision.
                event.wait(1)
                continue
            if entry_seen is None:
                _forget_time(event)
                print('  阶段   正在核对云游戏时长',flush=True)
                fit_viewport(page,lobby=True)
                entry_seen=time.monotonic()
                sample=None
                scans=0
                event.wait(.4)
                continue
            elapsed=time.monotonic()-entry_seen
            values=_minute_values(text)
            days=_pass_days(text)
            minutes=next(iter(values)) if len(values)==1 else None
            visual=None
            if (not values and not days and elapsed>=3 and scans<3
                    and not re.search(r'(?:每日|领取|赠送|购买|兑换|上限)(?:剩余)?免费',text)):
                scans+=1
                try:
                    minutes=visual=_lobby_minutes(page,event)
                except Exception as exc:
                    # Optional OCR must not abort login or weaken the checks.
                    print('  提示   大厅时长识别暂不可用 · '+type(exc).__name__,flush=True)
                    scans=3
            current=(minutes,days,visual is not None)
            if ((days or minutes is not None) and current==sample
                    and elapsed>=(2 if days or minutes else 5)):
                # Revalidate after a slow screenshot/model load. Never mix
                # readings from different lobby states or act behind a modal.
                if event.is_set() or login_prompt(page) or entry.count()!=1:
                    continue
                fresh=check_cloud_notice(page)
                if (_queue_state(fresh) or _DISCONNECT.search(fresh) or _minute_values(fresh)!=values
                        or _pass_days(fresh)!=days or _lobby_cover(page,entry)):
                    sample=None
                    event.wait(.4)
                    continue
                _time_check(fresh,event,visual=visual)
                if event.is_set():
                    raise Stopped('已按 F8 停止，未进入云游戏')
                try:
                    entry.click(timeout=2500)
                except BrowserTimeout:
                    check_cloud_notice(page)
                    if entry.count()==1 and not _lobby_cover(page,entry):
                        raise
                    # No blind retry. Classify the cover, login or queue on
                    # the next pass, discarding both old balance samples.
                    entry_seen=sample=None
                    continue
                launched=True
                print('  阶段   等待恢复云端画面',flush=True)
            elif elapsed>=7 and not days and minutes is None:
                _show_game(page)
                _time_check(text,event)
                restore_lobby(page,force=True)
                awaiting_entry=True
                print('  阶段   请确认免费时长 · 确认有免费权益后，请自行点击进入游戏。进入排队或游戏后自动继续',flush=True)
            else:
                sample=current
                event.wait(.4)
                continue
        else:
            entry_seen=sample=None
        event.wait(1)
    if login_until:
        raise Stopped('等待登录超时，请重新启动任务')
    if disconnect_notice(page):
        raise Disconnected('云服务连接已中断')
    raise Stopped('云端画面未恢复，未提交付费或登录操作')


def check_install(root):
    """Static files + local route checks only. No browser, config, process or session probes."""
    package = TASKS / 'wwduel'
    for file in (root/'ok/task/task.py', root/'ok/util/config.py',root/'ok/device/capture_methods/browser.py',
                 TASKS/'BlockDuelTask.py',
                 *(package/name for name in ('routes.py','routes.json','strategy.json','journey.py',
                     'live.py','advisor.py','battle.py','travel.py','flight.py','cavern.py','station.py','hall.py','menu.py','prep.py','sense.py','caps.py','caps_screen.py',
                     'stash.py','records.py','marker.py','rivals.py','plan.py','table.py','endgame.py','estimates.py','wardrobe/cards.py',
                     'wardrobe/__init__.py','wardrobe/loadout.py')),
                 package/'numeric/values.json.gz',package/'numeric/decision.json.gz',
                 *(package/'cube/data'/item for item in ('dice_net.npz','digit_bank.npz',
                     'dp_tables.npz','fatedice_rules.json','icon_bank.npz'))):
        if not file.is_file() or not file.stat().st_size:
            raise Stopped(f'缺少任务或运行文件 {file.name}')
    for name in ('cv2','numpy','onnxocr','openvino','PySide6'):
        if importlib.util.find_spec(name) is None:
            raise Stopped(f'OK-WW Python 缺少依赖 {name}')
    for filename, size in [('race.bin.gz',14*27), ('early-40117.bin.gz',27*53)]:
        with gzip.open(package/'numeric'/filename,'rb') as f:
            if (int.from_bytes(f.read(4),'little')!=0x50117
                    or len(f.read(2*size*73*106+1))!=2*size*73*106):
                raise Stopped(f'数值表损坏 {filename}')
    sys.path.insert(0,str(TASKS))
    from wwduel import routes
    if Path(routes.__file__).resolve() != (package/'routes.py').resolve():
        raise Stopped('加载了其他版本的路线，已停止')
    routes.verify()
    if set(GOALS.values())!=set(routes.GOALS):
        raise Stopped('启动入口与内置路线不一致')
    for file in TASKS.rglob('*.py'):
        compile(file.read_bytes(),str(file),'exec')
    from wwduel import advisor, journey, menu, prep, records, stash
    if not all(Path(m.__file__).resolve().is_relative_to(package.resolve())
               for m in (advisor,journey,menu,prep,records,stash)):
        raise Stopped('任务依赖与当前目录不一致')


class LaunchSettings(dict):
    """Share only task-owned progress with OK-WW. Session switches are never saved."""
    def __init__(self, task, path):
        super().__init__(task.default_config)
        self.path = path
        saved = self._read()
        for k,v in task.default_config.items():
            if k.startswith('_duel_') and k in saved:
                if type(saved[k]) is not type(v):
                    raise Stopped('本地任务记录类型异常，已保留原文件')
                super().__setitem__(k,saved[k])

    def _read(self):
        try:
            obj = json.loads(self.path.read_text('utf-8-sig'))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            raise Stopped('本地任务记录无法读取，已保留原文件') from error
        if not isinstance(obj,dict):
            raise Stopped('本地任务记录格式异常，已保留原文件')
        return obj

    def __setitem__(self,key,value):
        if key.startswith('_duel_'):
            current = self._read()
            current[key] = value
            tmp = None
            try:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile('w',dir=self.path.parent,encoding='utf8',
                                                 prefix='.duel-',delete=False) as f:
                    tmp = Path(f.name)
                    json.dump(current,f,ensure_ascii=False,allow_nan=False,indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp,self.path)
            except (OSError,TypeError,ValueError) as error:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)
                raise Stopped('本地任务记录写入失败，已停止操作') from error
        super().__setitem__(key,value)


# A window shortcut can deliver Alt-down to the game and Alt-up elsewhere.
# Only remember the state of that modifier in this player, never system keys.
_ORPHAN_ALT = """() => {
    const id=Symbol.for('wwduel.alt');
    if (!window[id]) {
        const state=window[id]={down:false,blurred:false};
        window.addEventListener('keydown', e=>{
            if (e.key==='Alt' && !e.repeat) {
                state.down=true;
                state.blurred=false;
                state.since=performance.now();
            }
        },true);
        window.addEventListener('keyup',e=>{
            if (e.key==='Alt') state.down=false;
        },true);
        window.addEventListener('blur',()=>{ if (state.down) state.blurred=true; });
    }
    const s=window[id];
    return s.down && (s.blurred || performance.now()-s.since>350);
}"""


class Controls:
    keys = {'esc':'Escape', 'f1':'F1', 'alt':'Alt', 'space':'Space', 'lshift':'Shift',
            'shift':'Shift', 'ctrl':'Control', 'enter':'Enter', 'tab':'Tab'}

    def __init__(self, page, check, event):
        self.p = page
        self.check = check
        self.event = event
        self.held = set()
        self.buttons = set()

    def mouse_down(self,x=-1,y=-1,name=None,key='left'):
        if min(x,y)>=0:
            self.move(x,y)
        self.check()
        self.buttons.add(key)
        self.p.mouse.down(button=key)

    def mouse_up(self,name=None,key='left'):
        if key in self.buttons:
            self.p.mouse.up(button=key)
            self.buttons.discard(key)

    def click(self,x,y,move=True,down_time=.08,key='left',**kwargs):
        self.mouse_down(x if move else -1,y if move else -1,key=key)
        try:
            self.event.wait(down_time)
        finally:
            self.mouse_up(key=key)
        self.check()

    def send_key(self,key,down_time=.08):
        self.send_key_down(key)
        try:
            self.event.wait(down_time)
        finally:
            self.send_key_up(key)
        self.check()

    def send_key_down(self,key):
        self.check()
        if (key in ('w','a','s','d','space','ctrl','lshift','shift','alt','t')
                and not self.held and self.p.evaluate(_ORPHAN_ALT) is True):
            # A normal camera turn owns its Alt until send_key_up. Never
            # interrupt a chord, grab foreground focus or touch another app.
            self.p.keyboard.up('Alt')
            self.check()
        self.held.add(key)
        self.p.keyboard.down(self.keys.get(key,key))

    def send_key_up(self,key):
        self.p.keyboard.up(self.keys.get(key,key))
        self.held.discard(key)

    def release(self):
        # A disconnected page can reject an up event. Try every remaining input anyway.
        for key in list(self.buttons):
            try:
                self.mouse_up(key=key)
            except Exception:
                pass
        for key in list(self.held):
            try:
                self.send_key_up(key)
            except Exception:
                pass

    def player_walk(self,enabled):
        self.release()
        if not self.event.is_set():
            if enabled:
                _show_game(self.p)
            _player_walk(self.p,enabled)

    @property
    def _scale(self):
        return getattr(getattr(self.p,'_duel_display',None),'scale',1)

    def move(self,x,y):
        self.check()
        scale=self._scale
        # Stay inside the target CSS pixel after Chrome's float conversion.
        if scale!=1:
            x,y=(x+.1)*scale,(y+.1)*scale
        self.p.mouse.move(x,y)

    def restore_game_input(self):
        # The cloud overlay can suspend all keyboard input after loss of focus.
        # Called only after repeated failed movement on a verified world screen.
        self.check()
        self.release()
        if not getattr(getattr(self.p,'_duel_window',None),'hidden',False):
            self.p.bring_to_front()
            if display:=getattr(self.p,'_duel_display',None):
                display.stats.record('front')
        self.event.wait(.16)
        self.check()
        # An active tab may still have a control on the cloud toolbar focused.
        # Restore focus to the unique game surface without clicking an action.
        focused=stream_view(self.p,'focus')
        self.check()
        return focused=='focused'

    def scroll(self,x,y,count):
        self.move(x,y)
        self.check()
        zoom=getattr(getattr(self.p,'_duel_display',None),'zoom',1)
        self.p.mouse.wheel(0,-count*100*self._scale/zoom)

    def drag(self,x0,y0,x1,y1):
        """A bounded drag on a verified, non-action region of a scroll panel."""
        self.move(x0,y0)
        self.event.wait(.12)
        try:
            self.mouse_down()
            self.event.wait(.09)
            for i in range(1,16):
                self.move(round(x0+(x1-x0)*i/15),round(y0+(y1-y0)*i/15))
            self.event.wait(.36)
        finally:
            self.mouse_up()


class TaskEvent(threading.Event):
    """One dedicated window, with a fresh walking preference for each task."""
    def __init__(self,goal,auto=True,*,reusable=False):
        super().__init__()
        self.lock=threading.RLock()
        self.shutdown=threading.Event()
        self.guide=None
        self.manual=threading.Event()
        self.auto_walk=auto
        self.background=False
        if not auto:
            self.manual.set()
        self.expected_minutes=EXPECTED_MINUTES.get(goal,0)
        self.reusable=reusable
        self.detached=False
        self.waiting=False
        self.request=None

    @property
    def walk_override(self):
        return self.auto_walk==self.manual.is_set()

    def finish_walk_leg(self):
        with self.lock:
            if not self.is_set() and self.walk_override:
                _walk_state(self,self.auto_walk)

    def request_start(self,goal,auto,limit,*,background=False):
        # Only a fresh click after the handoff may re-arm this worker. Neither
        # queued input from the last route nor a second click can do it.
        with self.lock:
            if not (self.reusable and not self.detached and self.waiting and goal in GOALS and 1<=limit<=96):
                return False
            self.waiting=False
            self.guide=None
            self.expected_minutes=EXPECTED_MINUTES[goal]
            self.has_estimate=False
            self.background=background
            self.auto_walk=auto
            if auto:
                self.manual.clear()
            else:
                self.manual.set()
            self.clear()
            self.request=(goal,limit)
            return True


def _walk_state(event,auto):
    if auto:
        event.manual.clear()
    else:
        event.manual.set()
    print('@walk '+('auto' if auto else 'manual'),flush=True)


def set_auto_walk(event,auto):
    """Only the home switch changes the default. Its latest value wins."""
    with getattr(event,'lock',nullcontext()):
        if event.is_set() or not hasattr(event,'manual'):
            return
        event.auto_walk=auto
        _walk_state(event,auto)


def resume_paused(event):
    # A second click in the same pause must never turn into a travel command.
    signal=getattr(event,'guide',None)
    if signal is not None and not event.is_set():
        signal.set()


def handle_f9(event):
    with getattr(event,'lock',nullcontext()):
        if event.is_set():
            return
        if getattr(event,'guide',None) is not None:
            resume_paused(event)
        elif hasattr(event,'manual'):
            _walk_state(event,event.manual.is_set())


def watch_stop(event):
    held=False
    lifetime=getattr(event,'shutdown',event)
    while not lifetime.wait(.2 if event.is_set() else .035):
        if event.is_set():
            continue
        if ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8000:
            event.set()
        if hasattr(event,'guide'):
            pressed=bool(ctypes.windll.user32.GetAsyncKeyState(0x78)&0x8000)
            if pressed and not held:
                handle_f9(event)
            held=pressed


# Match CSS input coordinates and the rendered video, not Windows display
# resolution. An adaptive 720p or 900p stream is fine if it fills the viewport.
STREAM_VIEW="""async (elements, {roots, size, action, outer, scale}) => {
    // Playwright :visible includes zero-opacity and off-screen decoder layers.
    const shown=elements.filter(el=>{
        const r=el.getBoundingClientRect();
        return r.right>0 && r.bottom>0 && r.left<innerWidth && r.top<innerHeight &&
               el.checkVisibility({opacityProperty:true,visibilityProperty:true});
    });
    const container=el=>el.closest(roots);
    const managed=shown.filter(container);
    const candidates=managed.length ? managed : shown;
    if (!candidates.length) {
        window.__duelFrameStream?.stop();
        return 'missing';
    }
    const full=candidates.filter(el=>{
        const b=el.getBoundingClientRect();
        return Math.abs(b.width-innerWidth)<=1 && Math.abs(b.height-innerHeight)<=1 &&
               Math.abs(b.left)<=1 && Math.abs(b.top)<=1;
    });
    const pool=full.length ? full : candidates;
    let v=pool[0];
    if (pool.length>1) {
        // Only combine one full-frame decoder and its enhanced display surface.
        // Distinct players, two canvases, or two videos stay ambiguous.
        if (full.length!==2 || !container(v) || container(v)!==container(full[1]) ||
            v.tagName===full[1].tagName) return 'multiple';
        v=full.find(el=>el.tagName==='CANVAS');
    }
    const previous=window.__duelFrameStream;
    if (previous && (previous.source!==v || previous.width!==v.width || previous.height!==v.height))
        previous.stop();
    if (action==='probe') return 'present';
    const canvas=v.tagName==='CANVAS';
    const w=canvas?v.width:v.videoWidth, h=canvas?v.height:v.videoHeight;
    const rect=v.getBoundingClientRect();
    const issue=(status,b=rect,x=w,y=h)=>({
        status,viewport:[innerWidth,innerHeight],source:[x,y],
        window:[outerWidth,outerHeight,!!document.fullscreenElement],
        visible:[visualViewport.width,visualViewport.height].map(Math.round),
        box:[b.width,b.height,b.left,b.top].map(Math.round)
    });
    if (outer) {
        if (outerWidth && outerHeight && (outerWidth!==outer[0] || outerHeight!==outer[1] ||
            !!document.fullscreenElement!==outer[2])) return issue('refit');
        window.__duelScale=scale;
    }
    if (innerWidth!==size.width || innerHeight!==size.height ||
        Math.abs(visualViewport.scale-1)>.001 || (outer && Math.abs(devicePixelRatio-1)>.001))
        return issue('resize');
    if (!w || !h || (!canvas && (v.readyState<2 || v.paused))) return 'waiting';
    // Enhancement may hide the actual decoder or leave it at its native size.
    // Only use a live decoder in this player's own container. A hidden movie
    // elsewhere on the page is not evidence of the stream resolution.
    const sources=new Set(pool);
    if (canvas && container(v)) {
        for (const video of container(v).querySelectorAll('video')) {
            if (video.readyState<2 || video.paused || video.ended) continue;
            if (video.classList.contains('gmsdk-video-player') ||
                video.srcObject?.getVideoTracks?.().some(t=>t.readyState==='live'))
                sources.add(video);
        }
    }
    for (const el of sources) {
        const x=el.tagName==='CANVAS'?el.width:el.videoWidth;
        const y=el.tagName==='CANVAS'?el.height:el.videoHeight;
        if (!x || !y) return 'waiting';
        if (Math.abs(x-y*16/9)>1) return issue('aspect',rect,x,y);
        if (y<720 || x<1280) return issue('low',rect,x,y);
    }
    if (!full.length) return issue('bounds');
    // The player can report a full-size video while its old parent clips it.
    for (let el=v.parentElement; el && el!==document.body; el=el.parentElement) {
        const style=getComputedStyle(el);
        if (style.overflowX==='visible' && style.overflowY==='visible') continue;
        const b=el.getBoundingClientRect();
        if ((style.overflowX!=='visible' && (b.left>1 || b.right<innerWidth-1)) ||
            (style.overflowY!=='visible' && (b.top>1 || b.bottom<innerHeight-1))) return issue('bounds',b);
    }
    if (visualViewport.width<innerWidth-1 || visualViewport.height<innerHeight-1) return issue('resize');
    if (action==='focus') {
        // A plain canvas/video silently ignores focus(). On a stalled
        // stream this left subsequent T and movement events on a button.
        if (document.activeElement!==v && !v.hasAttribute('tabindex')) v.tabIndex=-1;
        v.focus({preventScroll:true});
        return document.activeElement===v && document.hasFocus() ? 'focused' : 'unfocused';
    }
    if (action!=='capture' && action!=='capture_canvas') return canvas ? 'canvas' : 'video';
    if (canvas!==(action==='capture_canvas')) return issue('resize');
    // A composited dialog must never be silently replaced by the game underneath.
    const dialog=()=>document.querySelector('[aria-modal=true]:not([hidden])');
    if (dialog()) return {miss:'dialog'};
    function read(source) {
        const c=document.createElement('canvas');
        c.width=innerWidth; c.height=innerHeight;
        c.getContext('2d',{alpha:false}).drawImage(source,0,0,c.width,c.height);
        if (canvas) {
            const test=document.createElement('canvas');
            test.width=12; test.height=8;
            const ctx=test.getContext('2d');
            ctx.drawImage(c,0,0,12,8);
            const pixels=ctx.getImageData(0,0,12,8).data;
            if (!pixels.some((v,i)=>i%4!==3 && v>4)) return null;
        }
        return c.toDataURL('image/jpeg',.97).split(',')[1];
    }
    let miss='empty';
    try {
        const data=read(v);
        if (data) return {method:'direct',data};
    } catch { miss='error'; }
    // WebGL may discard its buffer immediately after presentation. An unattached
    // video sees completed frames without asking Chrome to change the viewport.
    function deadline(promise,ms) {
        let timer;
        const expired=new Promise(resolve=>{timer=setTimeout(()=>resolve(false),ms)});
        return Promise.race([promise,expired]).finally(()=>clearTimeout(timer));
    }
    function valid() {
        return v.isConnected && (canvas ? v.width===w && v.height===h : !v.ended) &&
               innerWidth===size.width && innerHeight===size.height;
    }
    if (canvas && v.captureStream) {
        let state=window.__duelFrameStream;
        try {
            if (!state) {
                const video=document.createElement('video');
                video.muted=true;
                video.playsInline=true;
                const stream=v.captureStream();
                const stop=()=>{
                    if (window.__duelFrameStream!==state) return;
                    delete window.__duelFrameStream;
                    window.removeEventListener('pagehide',stop);
                    observer.disconnect();
                    video.pause();
                    video.srcObject=null;
                    for (const track of stream.getTracks()) track.stop();
                };
                const observer=new MutationObserver(()=>{if (!v.isConnected) stop()});
                state=window.__duelFrameStream={source:v,width:w,height:h,video,stop};
                observer.observe(document,{childList:true,subtree:true});
                window.addEventListener('pagehide',stop);
                video.srcObject=stream;
                await deadline(video.play(),400);
            }
            const {video}=state;
            // Wait for a new presentation, never replay the previous winning frame.
            let id;
            const ready=new Promise(resolve=>{
                id=video.requestVideoFrameCallback(()=>resolve(true));
            });
            const fresh=await deadline(ready,180);
            if (!fresh) video.cancelVideoFrameCallback(id);
            if (!valid() || state!==window.__duelFrameStream) return issue('resize');
            if (dialog()) return {miss:'dialog'};
            const data=fresh && video.readyState>=2 && read(video);
            if (data) return {method:'stream',miss,data};
            state.stop();
        } catch { state?.stop(); }
    }
    // Read synchronously inside the callback, before the drawing buffer clears.
    let id;
    const pending=new Promise(resolve=>{
        id=requestAnimationFrame(()=>{
            try { resolve(valid() && read(v)); } catch { resolve(null); }
        });
    });
    const data=await deadline(pending,200);
    cancelAnimationFrame(id);
    if (!valid()) return issue('resize');
    if (dialog()) return {miss:'dialog'};
    return data ? {method:'raf',miss,data} : {miss};
}"""


def _stop_frame_stream(page):
    try:
        if not page.is_closed():
            page.evaluate('() => window.__duelFrameStream?.stop()')
    except Exception:
        pass  # A discarded execution context already lost its in-page player.


_LAYOUT_ERRORS=('resize','refit','bounds','aspect','low')


def _layout_message(view):
    def size(pair):
        return f'{pair[0]}×{pair[1]}'
    viewport='视口 '+size(view['viewport'])
    source='源画面 '+size(view['source'])
    if view['status']=='low':
        kind,detail,advice='画面低于 720p',source,'请在云游戏中切换到高清，等画面清晰后再试'
    elif view['status']=='aspect':
        kind,detail,advice='视频比例',source+'，需要 16:9','请在云游戏中选择 16:9 分辨率'
    elif view['status']=='bounds':
        box=view['box']
        kind,detail='播放器边界',f'画面 {size(box)}，偏移 ({box[2]}, {box[3]})，{viewport}'
        advice='请最大化窗口并切换一次云游戏全屏'
    else:
        kind,detail='浏览器视口',viewport+'，可见 '+size(view['visible'])
        advice='请最大化窗口后按 Ctrl+0'
    return f'画面校准失败 · {kind} · {detail} · {advice}'


def stream_view(page,action='layout'):
    display=getattr(page,'_duel_display',None)
    result=page.locator(PLAYER).evaluate_all(STREAM_VIEW,dict(
        roots=GAME_ROOTS,size=VIEWPORT,action=action,
        outer=display.outer if display else None,scale=display.scale*display.zoom if display else 1))
    if action.startswith('capture') and isinstance(result,dict) and 'status' not in result:
        if display:
            display.stats.renderer='canvas' if action=='capture_canvas' else 'video'
            if result.get('miss'):
                display.stats.record(result['miss'])
            if result.get('method'):
                display.stats.record(result['method'])
        return result.get('data')
    if isinstance(result,dict) and action!='measure':
        result=result['status']
    if action.startswith('capture') and result in ('multiple','missing','waiting',*_LAYOUT_ERRORS):
        raise DisplayChanged('云端画面布局变化，已取消旧坐标操作')
    return result


def has_stream(page):
    # Detection is separate from the strict layout check before accepting input.
    return stream_view(page,'probe')!='missing'


class Session:
    scene = ocr_po_translation = None
    debug = False
    config = {'ocr':{'default':{'lib':'onnxocr'}}}
    text_fix = {}

    def __init__(self, page, reader, event, *, launched=False):
        self.p = page
        self.reader = reader
        self.exit_event = event
        self.interaction = Controls(page,self.guard_input,event)
        self._frame_valid=False
        self.device_manager = SimpleNamespace(get_preferred_device=lambda:{'device':'browser'},
                                              supported_ratio=16/9)
        # On a cold start the cloud player can exist long before the first
        # decoded game frame. Do not use that time for menu navigation.
        deadline = time.monotonic()+(100 if launched else 40)
        self.launch_deadline = deadline if launched else 0
        self._await_layout(deadline)
        self.next_frame()
        if self.renderer=='canvas':
            # A full-sized canvas can precede the first decoded cloud frame.
            # Look for movement inside the game, away from the network overlay.
            import cv2
            def sample():
                return cv2.resize(self.frame[140:925,300:1620],(160,90),interpolation=cv2.INTER_AREA)
            first=sample()
            while True:
                self._calibration_notice()
                self.sleep(.24)
                self.next_frame()
                current=sample()
                if current.std()>4 and cv2.absdiff(first,current).max()>3:
                    break
                if time.monotonic()>=deadline:
                    raise Disconnected('云游戏画布没有更新，未发送游戏输入')
        self.method = SimpleNamespace(width=self.frame.shape[1],height=self.frame.shape[0])

    def _calibration_notice(self):
        if self._notice_at and time.monotonic()>=self._notice_at:
            print('  阶段   正在校准云游戏画面',flush=True)
            self._notice_at=None

    def _await_layout(self,deadline):
        """Re-measure a settled window and request reflow, never stretch an unverified frame."""
        self._notice_at=time.monotonic()+3
        previous=failed_at=observed=fitted=None
        notified=False
        while True:
            status=self.video_layout()
            self._calibration_notice()
            now=time.monotonic()
            if status in ('canvas','video') and status==previous:
                return status
            if status in _LAYOUT_ERRORS:
                if failed_at is None:
                    failed_at=now
                if now>=min(deadline,failed_at+8):
                    raise Stopped(_layout_message(self._measurement))
                if status=='bounds' and not notified:
                    # The player may have mounted after Chrome's resize event.
                    self.p.evaluate("window.dispatchEvent(new Event('resize'))")
                    notified=True
                elif status in ('resize','refit'):
                    # Wait for the user to finish dragging the window. Refit
                    # each distinct settled geometry at most once.
                    if observed==self._measurement and fitted!=observed:
                        fit_viewport(self.p)
                        fitted=observed
                    observed=self._measurement
                elif status=='bounds' and not fitted and now-failed_at>=1.5:
                    fit_viewport(self.p)
                    fitted=self._measurement
            else:
                failed_at=None
            if now>=deadline:
                raise Disconnected('等待云游戏画面超时，未提交登录或排队操作')
            previous=status
            self.sleep(.2 if status in ('canvas','video') else .4)

    def check_enabled(self,*args,**kwargs):
        if self.exit_event.is_set():
            raise Stopped('已按 F8 停止')
        if self.p.is_closed() or not self.p.url.startswith(CLOUD):
            raise Stopped('云鸣潮页面已离开')

    def reset_scene(self,*args,**kwargs):
        self.check_enabled()
        if self.scene is not None:
            self.scene.reset()

    def blocked_by_pause(self):
        return False

    def nullable_frame(self):
        return self.frame

    def ocr_lib(self,name):
        return self.reader

    def sleep(self,seconds):
        self.exit_event.wait(max(0,seconds))
        self.check_enabled()

    def video_layout(self):
        self.check_enabled()
        # A billing or disconnect overlay can cover a still-playing video.
        # Block input before sending the next mouse or keyboard action.
        text=check_cloud_notice(self.p)
        if _DISCONNECT.search(text) or _queue_state(text):
            raise Disconnected('云端连接变化，正在重新核对')
        if login_prompt(self.p,self.exit_event):
            raise Stopped('页面需要用户输入，已停止操作')
        if _TIME_LABEL.search(text) or _PASS_DAYS.search(text):
            _time_check(text,self.exit_event,playing=True)
        status=stream_view(self.p,'measure')
        if isinstance(status,dict):
            self._measurement=status
            return status['status']
        if status=='multiple':
            raise Stopped('云游戏画面不唯一，未接管')
        return status

    def guard_input(self,*,reading=False):
        window=getattr(self.p,'_duel_window',None)
        if reading and window is not None:
            window.sync(playing=True)
        status=self.video_layout()
        if (reading and status in _LAYOUT_ERRORS and
                not self.interaction.held and not self.interaction.buttons):
            status=self._await_layout(time.monotonic()+10)
        if status=='missing':
            self._frame_valid=False
            raise Disconnected('云游戏画面已消失，已停止操作')
        # Never repair the display and then continue an input based on the
        # old frame. Only a new successful capture can authorize coordinates.
        if (status not in ('canvas','video') or status!=getattr(self,'renderer',status)
                or (not reading and not self._frame_valid)):
            self._frame_valid=False
            raise DisplayChanged('云端画面布局变化，已取消旧坐标操作')
        self.renderer=status
        self.check_enabled()

    def next_frame(self):
        import cv2
        import numpy as np
        self._frame_valid=False
        self.guard_input(reading=True)
        import base64
        encoded=stream_view(self.p,'capture' if self.renderer=='video' else 'capture_canvas')
        if encoded:
            capture=base64.b64decode(encoded,validate=True)
        else:
            self.guard_input(reading=True)
            if display:=getattr(self.p,'_duel_display',None):
                display.stats.record('screenshot')
            capture=capture_css(self.p)
        f = cv2.imdecode(np.frombuffer(capture,np.uint8),cv2.IMREAD_COLOR)
        if f is None:
            raise DisplayChanged('云端捕获尺寸变化，已取消旧坐标操作')
        if f.shape[:2]!=(VIEWPORT['height'],VIEWPORT['width']):
            raise Stopped(f'画面校准失败 · 浏览器视口 · 截图 {f.shape[1]}×{f.shape[0]}，需要 1920×1080'
                          ' · 请最大化窗口后按 Ctrl+0')
        self.check_enabled()
        self.frame = f
        self._frame_valid=True
        if self.scene is not None:
            self.scene.reset()
        return f

    def wait_condition(self,condition,timeout,pre,post,**kwargs):
        end = time.monotonic()+(timeout or 5)
        while time.monotonic()<end:
            if pre:
                pre()
            if kwargs.get('refresh_frame',True):
                self.next_frame()
            result = condition()
            if result:
                if kwargs.get('settle_time',-1)>0:
                    self.sleep(kwargs['settle_time'])
                return result
            if post:
                post()
            self.sleep(.15)
        if kwargs.get('raise_if_not_found'):
            raise Stopped('等待画面状态超时')


def okww_page(pw,root):
    """Explicit compatibility path. The original browser belongs to OK-WW."""
    record = root/'cache'/'playwright'/'DevToolsActivePort'
    if not record.is_file():
        raise Stopped('请先通过 OK-WW 打开已登录的云鸣潮页面')
    try:
        port = int(record.read_text().splitlines()[0])
    except (IndexError,ValueError,OSError) as error:
        raise Stopped('OK-WW 浏览器连接尚未就绪') from error
    if not 1<=port<=65535:
        raise Stopped('OK-WW 浏览器连接尚未就绪')
    browser=pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}',timeout=4200)
    pages=[p for c in browser.contexts for p in c.pages if p.url.startswith(CLOUD)]
    if len(pages)!=1:
        raise Stopped('需要唯一一个由 OK-WW 打开的云鸣潮页面')
    return pages[0]


def run(root,limit,scan,goal,calibrate,audit=False,reconnect=False,okww=False,stop_event=None,*,
        keep_world=True,browser_installer=None):
    """Only explicit live launches may install a browser or open the game."""
    event=stop_event or (TaskEvent(goal) if goal in GOALS else threading.Event())
    if goal in GOALS and not hasattr(event,'manual'):
        event.manual=threading.Event()
        event.guide=None
    result=None
    threading.Thread(target=watch_stop,args=(event,),daemon=True).start()
    try:
        if not okww:
            for name in ('PLAYWRIGHT_NODEJS_PATH','PLAYWRIGHT_HOST_PLATFORM_OVERRIDE','NODE_OPTIONS'):
                os.environ.pop(name,None)
        prepare_driver(event)
        result=_run_browser(root,limit,scan,goal,calibrate,audit,reconnect,okww,event,
                            keep_world=keep_world,browser_installer=browser_installer)
        return result
    finally:
        if hasattr(event,'shutdown'):
            event.shutdown.set()
        if result!=0 and stop_event is not None and event.is_set() and (goal!='table' or result is None):
            print('  控制   已停止',flush=True)
        event.set()


# Only known transient stops are eligible. In particular, confirmations,
# changes of player, uncertain payouts and unverified result clicks stay put.
_UNRESPONSIVE={'重开活动列表后点击仍未响应','大世界中 F1 和终端均未响应'}
_START_TRANSIENT={
    '对手姓名不清楚或已切换','未同时确认装备调整和开始挑战','无法确认难度选中状态',
    '开局前难度发生变化','开局前配装发生变化','挑战详情发生变化，未打开配装',
    '挑战画面尚未稳定','配装点击未送达',
}
_RETRYABLE=_UNRESPONSIVE | _START_TRANSIENT | {
    '未找到活动入口。可从大世界、方块对决活动页或寻找对手地图启动',
    '开局前命运等级变化，未启动挑战','开局前对手变化，未启动挑战',
    '选择对手期间命运等级变化，未前往',
    '目标详情与地图反复不符','对手地图分页或选中对象不稳定',
    '无法核对活动地图','看不清当前命运等级','命运等级与挑战赛进度矛盾',
    '未能从对手地图返回方块对决活动页','离开挑战详情后未能核实当前画面',
    '未进入挑战详情，请回到牌桌或打开挑战详情','对局结束后尚未回到大世界',
    '接管对局结束，尚未确认游戏返回位置','退出活动地图后未能回到大世界',
    '传送超时或未进入大世界','未检测到大世界画面，未发送移动键',
    '未能复核载具已收起','未能复核载具已收起，当前不在可操作的大世界',
    '载具控制画面已变化','大厅画面已切换，停止移动','离开酒吧时画面发生变化',
    '加油站连续未能出手，已停止，未重新传送','加油站战斗尚未结束，未重新传送',
    '加油站事件未能确认结束，未重新传送',
    '云鸣潮未返回画面，已暂停对局操作','未能确认对局或结算画面，已停止操作',
    '方块对决未收到画面','骰子动画超过 25 秒未结束','对局画面未确定',
    '快速旅行未生效，未继续确认','投掷按钮未响应，已停止重复点击',
    '未能读取挑战详情','未核实洞窟追踪标记',
    '秘藏页变化或文字无法复核，已保留进度','秘藏侧栏标记不明，未切换标签',
}


def _retryable(reason):
    # Match complete messages, never just a fragment of a confirmation or receipt.
    if reason in _RETRYABLE:
        return True
    from wwduel.rivals import ROSTER
    name='(?:'+'|'.join(map(re.escape,ROSTER))+')'
    place=r'[\u3400-\u9fff·]{1,20}'
    kind=r'(?:简单|困难|挑战赛)'
    return bool(re.fullmatch(
        rf'{name}的{kind}难度标记不稳定，未前往|未能核实{name}的{kind}难度标记，未前往|'
        rf'无法复核挑战详情中的{name}，未开局|未核实(?:大厅对手)?{name}，未开局|{name} 的前往按钮不可用|'
        rf'未读到第 [1-7] 页的{name}，未点击|未能核对第 [1-7] 页{name}?，已停止选择|'
        rf'未能核实{place}地图|未核实{place}(?:小型|中枢)信标，未传送|{place}传送后未核实追踪标记|'
        r'方块对决状态停滞超过 \d+ 秒，已停止操作',reason))


def _hold_page(page,event,reason,*,at_table=False):
    """Keep the existing window alive without input until the user rechecks or stops."""
    _hand_back(page)
    resume=threading.Event()
    event.guide=resume
    action='原地继续' if at_table else '重新核对'
    print(f'  阶段   已松键并保留云游戏 · F9 {action} · F8 停止 · '+reason,flush=True)
    try:
        while not event.is_set() and not page.is_closed() and page.url.startswith(CLOUD):
            if resume.is_set():
                _player_walk(page,False)
                print('  阶段   原地复核牌桌 · 保留地图和任务进度' if at_table else
                      '  阶段   正在重新核对当前目标',flush=True)
                return True
            # Pump Playwright events, including explicit window closure.
            page.wait_for_timeout(350)
        return False
    finally:
        event.guide=None


class _BudgetReached(Stopped):
    """Another click on Start is required before opening any more matches."""


class _Progress:
    """One desktop invocation, across page retries and dedicated Chrome restarts."""
    def __init__(self,limit,automatic):
        self.limit=limit
        self.automatic=automatic
        self.used=self.wins=self.defeats=self.failures=self.misses=0
        self.in_flight=False
        self.profile=''
        self.map_check=None
        self.pipe=os.environ.get('DUEL_WORKER_PIPE')=='1'

    def started(self):
        if self.used>=self.limit:
            raise _BudgetReached('达到本次对局预算，仍有目标未确认')
        self.used+=1
        self.in_flight=True
        if self.pipe:
            print(f'@used {self.used}',flush=True)

    def retry_task(self,reason):
        if not _retryable(reason):
            return False
        # Browser reconnections have a separate backoff and do not spend
        # a game-screen attempt. The third failed check waits for the player.
        self.misses+=1
        return self.misses<3

    def reset_retries(self):
        self.misses=self.failures=0
        if self.map_check is not None:
            self.map_check.reset()

    def retry(self,event,reason):
        if event.is_set():
            raise Stopped('已按 F8 停止')
        if self.used>=self.limit and not self.in_flight:
            raise _BudgetReached('达到本次对局预算，仍有目标未确认')
        delays=(2,5,15,45,120)
        delay=delays[min(self.failures,len(delays)-1)]
        self.failures+=1
        print(f'  重试   {reason} · {delay} 秒后重新核对进度',flush=True)
        if event.wait(delay):
            raise Stopped('已按 F8 停止')


def _recover_world(task):
    """Back out of recognised menus only. ScreenPort.enter owns active games."""
    from wwduel import menu,sense
    from wwduel.travel import shot
    f=shot(task)
    if sense.confirm(task,f)=='travel':
        # Only a verified Cancel is allowed for a stale travel request.
        task._guard_entry=True
        menu.open_map(task)
    else:
        menu._check_popup(task,f)
        if sense.hud(f):
            return
        label=sense.text(task,f,(.006,.016,.29,.107))
        if '切换地图' in sense.text(task,f,(.637,.859,.926,.975)):
            fresh=shot(task)
            menu._check_popup(task,fresh)
            if '切换地图' not in sense.text(task,fresh,(.637,.859,.926,.975)):
                return
            task.send_key('esc',after_sleep=1.2)
        elif not (sense.read_map(task,f) or menu._event_button(task,f,label) or menu.terminal(task,f)
                  or any(k in label for k in ('推荐活动','限时活动','常驻活动','活动一览'))):
            return
    task.info_set('阶段','返回大世界，重新核对进度')
    menu._return_to_world(task)


def _finish_world(task):
    """Leave the activity from verified screens, then verify the world twice."""
    from wwduel import menu,sense
    from wwduel.travel import shot,Paused
    task.info_set('阶段','奖励领取已核实 · 返回大世界')
    menu._return_to_world(task)
    task.sleep(.85)
    f=shot(task)
    if not sense.hud(f) or sense.confirm(task,f):
        raise Paused('未能复核返回大世界，保留窗口')
    task.info_set('阶段','已返回大世界 · 自动操作结束，云游戏已保留')


def _return_after_claim(task,page,event):
    """The receipt is final. Retry only safe menu navigation, never the route."""
    from wwduel.travel import Paused
    for attempt in range(3):
        if event.is_set() or page.is_closed():
            break
        try:
            _finish_world(task)
            return 'world'
        except Exception as issue:
            if (isinstance(issue,Paused) and '确认' not in str(issue)
                    and attempt<2 and not event.wait(1)):
                continue
            reason=str(issue) if isinstance(issue,(Paused,Stopped)) else type(issue).__name__
            print(f'  提示   奖励已领取，未确认返回大世界 · {reason}',flush=True)
            break
    return 'page'


def _keep_browser(page,event,status,pipe):
    """Release input. Only a new request from this launcher may reuse its own tab."""
    import gc
    from playwright.sync_api import Error as BrowserError
    event.set()
    if page.is_closed():
        return
    _hand_back(page)
    try:
        # The player owns further resizing. No screenshots or game commands
        # are allowed until the next start request.
        restore_lobby(page,force=True)
    except Exception:
        pass
    if pipe and getattr(event,'reusable',False):
        with event.lock:
            event.waiting=True
    try:
        print('@retained '+status if pipe else '  阶段   自动操作已停止，请自行关闭云游戏窗口',flush=True)
    except OSError:
        pass  # Closing the launcher must not close the game.
    gc.collect()  # Release cycles holding OCR models and game frames.
    try:
        # Pump Playwright close events on this thread. The stdin and hotkey
        # threads only signal intent and never touch the tab themselves.
        while pipe and getattr(event,'reusable',False) and not event.detached and page.context.pages:
            with event.lock:
                request,event.request=event.request,None
            if request is not None:
                if page.is_closed() or not page.url.startswith(CLOUD):
                    print('  提示   原来的云鸣潮页面已离开，请先回到云鸣潮',flush=True)
                    with event.lock:
                        event.set()
                        event.waiting=True
                    print('@retained failed',flush=True)
                    continue
                print('@reused',flush=True)
                return request
            page.context.pages[0].wait_for_timeout(200)
        # Chrome may keep a persistent context alive with zero open tabs.
        # Never close another tab the player opened in the same window.
        while page.context.pages:
            page.context.pages[0].wait_for_event('close',timeout=0)
    except BrowserError:
        pass  # The browser may already have closed. Never reconnect after the receipt.


def _run_browser(root,limit,scan,goal,calibrate,audit,reconnect,okww,event,*,
                 keep_world=True,browser_installer=None):
    from playwright.sync_api import sync_playwright, Error as BrowserError, TimeoutError as BrowserTimeout
    # Project tasks first, only the base framework is provided by OK-WW.
    sys.path[:0] = [str(TASKS),str(root)]
    os.chdir(DESKTOP_HOME or root)
    logging.disable(logging.INFO)
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    from BlockDuelTask import BlockDuelTask,exclusive_session
    from wwduel.menu import MapCheck,PREREQUISITE
    from wwduel.travel import Paused
    from ok.util.config import Config
    from ok.feature.FeatureSet import FeatureSet
    from config import config as okww_config
    if DESKTOP_HOME:
        Config.config_folder=str(DESKTOP_HOME/'configs')

    table=goal=='table'
    if table and (scan or audit):
        raise Stopped(MODES[goal]+'不能同时执行地图扫描或奖励核对')
    progress=_Progress(limit,bool(DESKTOP_HOME) and not (table or scan or audit or calibrate or okww))

    class LiveTask(BlockDuelTask):
        receipt=False

        def _run_route(self):
            manual=getattr(event,'manual',None)
            if progress.misses and not progress.in_flight and not (manual and manual.is_set()):
                _recover_world(self)
            return super()._run_route()

        def hold_table(self, reason):
            """F9 before a match must not tear down the current Journey."""
            host=self.executor
            host.interaction.release()
            manual=getattr(event,'manual',None)
            if (progress.automatic and not progress.in_flight and not (manual and manual.is_set())
                    and reason in _START_TRANSIENT and getattr(self,'_start_sent',None) is False
                    and getattr(self,'duel_build_blocked',None) is False):
                # Only the automatic route may abandon a stale, unstarted table.
                # Hand it to the same bounded recovery as other recognition misses.
                raise Paused(reason)
            if not _hold_page(host.p,event,reason,at_table=True):
                raise Stopped('云游戏页面已离开或收到停止指令')
            host.guard_input()

        def next_frame(self):
            frame=super().next_frame()
            profile=getattr(self,'duel_profile','')
            if progress.automatic and profile:
                if progress.profile and progress.profile!=profile:
                    raise Stopped('角色标识已变更，未继续自动推进')
                progress.profile=profile
            return frame

        def resume_battle(self):
            result=super().resume_battle()
            if progress.automatic and result in ('playing','victory','defeat') and not progress.in_flight:
                progress.started()
            return result

        def reserve_duel(self):
            # A wager uses a different Start button. Charge it once even if
            # the cloud disconnects immediately after sending the click.
            if progress.automatic:
                progress.started()

        def start_challenge(self,*args,**kwargs):
            # A resumed match uses one local Journey slot, but must not cost
            # a second global slot. A vanished match cannot free that slot.
            if progress.automatic:
                progress.in_flight=False
                if progress.used>=progress.limit:
                    raise _BudgetReached('达到本次对局预算，仍有目标未确认')
            entered=super().start_challenge(*args,**kwargs)
            # Wagers reserved a slot immediately before sending their click.
            if progress.automatic and entered and not progress.in_flight:
                progress.started()
            return entered

        def info_set(self,key,value):
            if key=='路线估计':
                if progress.pipe and self.info.get(key)!=value:
                    print('@estimates '+json.dumps(value,ensure_ascii=False),flush=True)
                    minutes=value[goal]['minutes']
                    if minutes is not None:
                        event.expected_minutes=minutes
                        event.has_estimate=True
                        free=getattr(event,'free_minutes',None)
                        if (free is not None and not getattr(event,'pass_days',0)
                                and free<minutes and getattr(event,'_time_state',None)!='low'):
                            event._time_state='low'
                            print(f'  提示   剩余免费时长 {free} 分钟 · 剩余预计约 {minutes} 分钟，时长可能不足',flush=True)
                return super().info_set(key,value)
            if goal in GOALS and key=='阶段' and value==GOALS[goal]+' · 已核实完成和领取':
                self.receipt=True
            if progress.automatic:
                if key=='进度':
                    # A new local Journey may follow a navigation retry
                    # without starting a new recording or losing matches.
                    value=re.sub(r'本次第 (\d+) 局',f'本次第 {progress.used+1} 局',value)
                if key in ('胜场','负场','复盘') or key=='阶段' and value=='核对各页对手及难度':
                    progress.in_flight=False
                if key=='胜场':
                    value+=progress.wins
                    progress.reset_retries()
                elif key=='负场':
                    value+=progress.defeats
                    progress.reset_retries()
                if key=='阶段' and value.startswith('已暂停 · ') and _retryable(value[6:]):
                    return super().info_set(key,value)
            if key in ('进度','首胜进度','徽记进度','瓶盖进度','收藏提示','战况','对手','追踪','大厅','带路','阶段','胜场','负场','特殊效果','当前决策','地图识别','开局','打法','建议对手','当前桌',
                       '配装','推荐','策略来源','重试','剩余任务','路线','领奖','秘藏','诊断','对话','提示','复盘') and self.info.get(key)!=value:
                print(f'  {key}   {value}',flush=True)
            super().info_set(key,value)

    print('方块对决 · '+('只核对进度' if audit else '识别七页地图' if scan else MODES[goal])+
          '    按 F8 停止    请勿同时操作其他 OK-WW 任务',flush=True)
    if not okww:
        os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(BROWSERS)
        reconnect=True
    hotkeys=game_keys(root/Config.config_folder)
    result=None
    retained=None

    def play(page):
        nonlocal result,limit,retained
        reconnects=0
        while True:
            host=t=None
            if event.is_set() or page.is_closed() or not page.url.startswith(CLOUD):
                raise Stopped('云游戏页面已离开或收到停止指令')
            try:
                launched=reconnect and resume_stream(page,event,wait_login=not okww)
                fit_viewport(page)
                host=Session(page,None,event,launched=launched)
                if progress.pipe:
                    print('@renderer '+host.renderer,flush=True)
                host.reconnect=reconnect
                host.budget_used=0
                templates=dict(okww_config['template_matching'])
                if DESKTOP_HOME:
                    templates['template_folder']=str(root/templates['template_folder'])
                host.feature_set=FeatureSet(False,templates.pop('coco_feature_json',None),**templates)
                host.reader=getattr(event,'lobby_reader',None) or ONNXPaddleOcr(use_angle_cls=False,use_npu=False,use_openvino=True)
                event.lobby_reader=None
                host.guard_input()
                t=LiveTask(host,SimpleNamespace(tr=lambda x:x))
                if progress.map_check is None:
                    progress.map_check=MapCheck()
                t._map_check=progress.map_check
                t.duel_hotkeys=hotkeys
                t.config=LaunchSettings(t,root/Config.config_folder/'BlockDuelTask.json')
                if table:
                    t.config['运行模式']=MODES[goal]
                else:
                    t.config['目标路线']=GOALS[goal]
                t.duel_calibrate=calibrate
                if DESKTOP_HOME:
                    t.duel_trace_root=DESKTOP_HOME/'replays'
                if scan or audit:
                    t.config['运行模式']='只核对进度' if audit else '识别七页地图'
                if t.config.get('运行模式') !='自动推进' or t.config.get('指定对手') not in ('自动',''):
                    progress.automatic=False
                t.config['最多对局']=limit-progress.used+int(progress.in_flight)
                if progress.automatic and t.config['最多对局']<=0:
                    raise _BudgetReached('达到本次对局预算')
                completed=t.run()
                if table:
                    result=1
                    return
                if completed:
                    if progress.automatic and not t.receipt:
                        raise Stopped('路线完成状态未核实，未退出云端会话')
                    # Returning to the world can never reopen a completed route.
                    result=0
                    if keep_world and t.receipt and not okww:
                        host.interaction.release()
                        retained=_return_after_claim(t,page,event)
                    return
                reason=t.stopped_reason
                if reason==PREREQUISITE:
                    # Completing the lesson requires unrestricted player control.
                    # Keep this tab reusable for a fresh Start, with no retry loop.
                    print('  提示   '+reason,flush=True)
                    result=1
                    if keep_world and not okww:
                        retained='failed'
                    return
                if not progress.automatic:
                    result=1
                    return
                if reason in ('达到本次对局预算','达到本次对局预算，仍有目标未确认'):
                    raise _BudgetReached(reason)
                # A fresh Journey otherwise erases local failure limits without
                # ever spending a game. A verified result clears this counter.
                if not progress.retry_task(reason):
                    host.interaction.release()
                    if progress.misses>=3:
                        reason='连续 3 次核对失败 · '+reason
                    if _hold_page(page,event,reason):
                        progress.reset_retries()
                        continue
                    result=1
                    return
                check_cloud_notice(page)
                if login_prompt(page,event) or (not queue_notice(page) and not disconnect_notice(page)
                        and page.locator('[aria-modal=true]:visible, [role=dialog]:visible').count()):
                    raise Stopped('云游戏出现输入要求或其他提示，未自动重试')
                reconnects=0
            except Disconnected as error:
                if table:
                    raise
                if not progress.automatic:
                    if host is not None:
                        limit-=host.budget_used
                    if (not reconnect and not isinstance(error,DisplayChanged)) or reconnects>=3 or limit<1 or event.is_set():
                        raise
                    reconnects+=1
                    print('  阶段   重新连接并核实进度',flush=True)
                    continue
                check_cloud_notice(page)
                if login_prompt(page,event):
                    raise Stopped('页面需要用户输入，已停止操作')
                # A dropped stream can return directly to the authenticated
                # lobby without a disconnect notice. Keep this tab and let
                # resume_stream recheck the single free entry action. A
                # closed window, F8 and a successful receipt never get here.
                if (not has_stream(page) and not queue_notice(page) and not disconnect_notice(page)
                        and page.locator('[aria-modal=true]:visible, [role=dialog]:visible').count()):
                    raise Stopped('云端出现其他确认框，未重新进入')
                reason='重新校准云游戏画面' if isinstance(error,DisplayChanged) else '云端连接中断'
            finally:
                if host is not None:
                    host.interaction.release()
                _stop_frame_stream(page)
                if display:=getattr(page,'_duel_display',None):
                    display.stats.emit('end')
                if t is not None and progress.automatic:
                    progress.wins+=getattr(t,'wins',0)
                    progress.defeats+=getattr(t,'duel_defeats',0)
            progress.retry(event,reason)

    def drive(page,crashed):
        while True:
            try:
                play(page)
                return
            except _BudgetReached:
                raise
            except (BrowserError,Disconnected) as problem:
                # A transient frame/navigation failure (including a late F9
                # hand-off) does not mean Chrome died. Keep the same budget.
                if (not progress.automatic or result is not None or event.is_set()
                        or page.is_closed() or not page.url.startswith(CLOUD) or crashed.is_set()):
                    raise
                why='云端交互超时' if isinstance(problem,BrowserTimeout) else '云端画面暂时中断'
                progress.retry(event,why+'，保留原窗口重新核对')
            except Exception as problem:
                if (not progress.automatic or result is not None or event.is_set()
                        or page.is_closed() or not page.url.startswith(CLOUD) or crashed.is_set()):
                    raise
                reason=str(problem) if isinstance(problem,Stopped) else type(problem).__name__
                print(f'  提示   操作暂停 · {reason}',flush=True)
                if not _hold_page(page,event,reason):
                    raise
                progress.reset_retries()

    while True:
        if event.is_set():
            raise Stopped('已按 F8 停止')
        crashed=threading.Event()
        try:
            # Chrome can outlive the launcher. A second launcher must not
            # open a new tab or touch the retained profile.
            lock=nullcontext() if okww else exclusive_session(
                r'Local\WuwaBlockDuel.Chrome','专用云游戏窗口仍在运行，请先自行关闭该窗口')
            with lock, sync_playwright() as pw, (
                    nullcontext(okww_page(pw,root)) if okww else dedicated_page(
                        pw,event,manual=table,browser_installer=browser_installer)) as page:
                if table:
                    # A table session ends only by user request or a safety stop.
                    # No route retry, menu navigation or reward handling here.
                    try:
                        play(page)
                    except Exception as issue:
                        if not event.is_set():
                            reason=str(issue) if isinstance(issue,Stopped) else type(issue).__name__
                            print(f'  提示   {reason}',flush=True)
                    stopped=event.is_set() or page.is_closed()
                    if not okww and not page.is_closed():
                        _keep_browser(page,event,'stopped' if stopped else 'failed',progress.pipe)
                    elif stopped:
                        print('  控制   已停止',flush=True)
                    return 0 if stopped else 1
                if progress.automatic:
                    page.on('crash',lambda *_:crashed.set())
                reusable=progress.pipe and getattr(event,'reusable',False) and not okww
                while True:
                    try:
                        drive(page,crashed)
                    except (BrowserError,Stopped) as error:
                        if crashed.is_set():
                            raise Disconnected('专用 Chrome 渲染进程异常') from error
                        if page.is_closed() or not page.url.startswith(CLOUD):
                            raise Stopped('云游戏页面已离开') from error
                        if reusable and isinstance(error,_BudgetReached):
                            print(f'  阶段   这次已打满 {limit} 局，点开始可接着打',flush=True)
                            event.set()
                        if not reusable or not event.is_set():
                            raise
                    if reusable and event.is_set():
                        retained='stopped'
                        result=0
                    if not retained:
                        break
                    restart=_keep_browser(page,event,retained,progress.pipe)
                    if not restart:
                        break
                    # A different goal starts from game progress. Never inherit
                    # the previous receipt, local wins, target or retry count.
                    goal,limit=restart
                    progress=_Progress(limit,True)
                    result=retained=None
                    if not event.is_set():
                        _player_walk(page,False)
                        _walk_state(event,not event.manual.is_set())
                        print(f'  阶段   正在开始{GOALS[goal]}',flush=True)
        except Paused as error:
            raise Stopped(str(error)) from error
        except (BrowserError,Disconnected) as error:
            if result is None:
                if not progress.automatic:
                    if isinstance(error,Disconnected):
                        raise
                    raise Stopped('云鸣潮画面连接中断，已停止操作') from error
                progress.retry(event,'连接异常，重启专用浏览器')
                continue
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description='使用本项目的方块对决任务',allow_abbrev=False)
    parser.add_argument('working',type=Path,nargs='?',default=Path(sys.executable).parent.parent/'working')
    parser.add_argument('--goal',choices=MODES,default='fast',help='fast 拿满奖励，all 全部收集，caps 收瓶盖，table 只打牌（旧版接口）')
    parser.add_argument('--limit',type=int,default=96,help='本次对局预算，默认 96')
    read = parser.add_mutually_exclusive_group()
    read.add_argument('--scan',action='store_true',help='只识别七页对手地图')
    read.add_argument('--audit',action='store_true',help='核对七页地图与秘藏，不挑战、不配装、不领取')
    parser.add_argument('--reconnect',action='store_true',help='云端异常断开后从已有登录恢复，最多三次')
    parser.add_argument('--okww',action='store_true',help='仅连接 OK-WW 已打开的云鸣潮，跳过专用 Chrome')
    parser.add_argument('--check',action='store_true',help='仅检查本地依赖及路线，不连接游戏')
    parser.add_argument('--calibrate',action='store_true',help='启用任务的脱敏校准记录')
    args = parser.parse_args(argv)
    if not 1<=args.limit<=96:
        parser.error('最多对局应为 1 到 96 之间的整数')
    root = args.working.resolve()
    try:
        check_install(root)
    except Exception as error:
        print(f'离线自检失败 · {error}',file=sys.stderr)
        return 1
    if args.check:
        if not driver_available() and not DRIVER.exists():
            print('首次联网启动将自动补齐专用浏览器组件')
        detail='手动跑图和开局' if args.goal=='table' else f'上限 {args.limit} 局'
        print(f'离线自检通过 · {MODES[args.goal]} · {detail} · 未连接游戏')
        return 0
    try:
        return run(root,args.limit,args.scan,args.goal,args.calibrate,args.audit,args.reconnect,args.okww)
    except Stopped as error:
        print(error,file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('已停止')
        return 1


if __name__=='__main__':
    sys.exit(main())
