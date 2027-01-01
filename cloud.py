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
import shutil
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
GOALS = {'fast': '快速拿满奖励', 'clear': '全图首胜', 'all': '全部任务完成'}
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


@contextmanager
def dedicated_page(pw,event,*,manual=False):
    from playwright.sync_api import Error as BrowserError
    from ok.device.capture_methods.browser import FAKE_POINTER_LOCK_JS
    local=os.environ.get('LOCALAPPDATA')
    if not local or not Path(local).is_absolute():
        raise Stopped('没有可用的 Windows 本地应用数据目录')
    profile=Path(local)/'WuwaBlockDuel'/'Chrome'
    exe=chrome_binary(pw,event)
    if event.is_set():
        raise Stopped('已按 F8 停止')
    try:
        context=pw.chromium.launch_persistent_context(
            user_data_dir=profile,executable_path=exe,headless=False,chromium_sandbox=True,
            no_viewport=True,locale='zh-CN',accept_downloads=False,
            ignore_default_args=['--password-store=basic','--use-mock-keychain'],
            args=['--start-maximized','--no-default-browser-check','--no-first-run',
                  '--disable-extensions','--disable-sync','--force-device-scale-factor=1',
                  '--force-color-profile=srgb','--disable-direct-composition',
                  '--disable-background-timer-throttling','--disable-backgrounding-occluded-windows',
                  '--disable-renderer-backgrounding'])
    except BrowserError as exc:
        raise Stopped('无法启动专用 Chrome，请勿重复启动任务，并检查浏览器目录是否可写') from exc
    try:
        print(f'  阶段   专用 Chrome {context.browser.version} · 扩展和同步已禁用',flush=True)
        page=context.pages[0] if context.pages else context.new_page()
        # A human navigator needs Chrome's native pointer lock.
        if not manual:
            page.add_init_script(script=f'if (location.origin==="https://mc.kurogames.com") ({FAKE_POINTER_LOCK_JS})()')
        try:
            page.goto(CLOUD+'#/',wait_until='domcontentloaded',timeout=60000)
        except BrowserError as exc:
            if page.is_closed() or event.is_set():
                raise Stopped('专用 Chrome 已关闭或收到停止指令') from exc
            raise Disconnected('专用 Chrome 暂时无法连接云鸣潮') from exc
        yield page
    finally:
        if context.browser and context.browser.is_connected():
            context.close()


def game_keys(root):
    path=root/'Game Hotkey.json'
    keys=json.loads(path.read_text('utf-8-sig')) if path.is_file() else {}
    if not isinstance(keys,dict):
        raise Stopped('无法读取 OK-WW 热键配置')
    return {k:keys.get(k,default) for k,default in (('Wheel Key','tab'),('Tool Key','t'))}


def disconnect_notice(page):
    return page.get_by_text(re.compile('已和服务器断开连接|已与服务器断开连接|云服务错误.{0,8}(1020|4012)|网络连接已断开')).first.is_visible()


def check_cloud_notice(page):
    notice=page.get_by_text(re.compile(
        '别处登录|其他设备登录|时长不足|确认支付|确认购买|异地登录|账号冲突|是否退出游戏'
    )).filter(visible=True)
    if notice.count():
        raise Stopped('发现退出、登录冲突或付费提示，未操作')


def login_prompt(page):
    # The SDK may leave a hidden iframe behind after authentication. Never
    # read its contents. Only a frame covering the page should block input.
    return (page.locator('input:visible,textarea:visible,[contenteditable=true]:visible').count()
            or page.locator('iframe.kr-sdk-iframe:visible').evaluate_all(
                '(frames) => frames.includes(document.elementFromPoint(innerWidth/2,innerHeight/2))'))


def resume_stream(page,event,*,wait_login=False):
    """Let the user handle a first login. Only enter an authenticated cloud session."""
    end=time.monotonic()+240
    login_until=None
    launched=closed=False
    while time.monotonic()<(login_until or end):
        if event.is_set() or page.is_closed() or not page.url.startswith(CLOUD):
            raise Stopped('云游戏页面已离开或收到停止指令')
        check_cloud_notice(page)
        entry=page.get_by_text('进入游戏',exact=True).filter(visible=True)
        if login_prompt(page) or (wait_login and not launched and not entry.count()
                and page.get_by_text('开始游戏',exact=True).first.is_visible() and not has_stream(page)):
            if not wait_login or launched:
                raise Stopped('需要用户登录，未提交输入')
            if login_until is None:
                print('  阶段   请在专用 Chrome 完成登录或验证，登录后自动继续 · F8 停止',flush=True)
                login_until=time.monotonic()+600
            event.wait(.75)
            continue
        if login_until:
            end=time.monotonic()+240
            login_until=None
        if disconnect_notice(page):
            if not closed:
                for label in ('退出游戏','确定'):
                    found=page.get_by_text(label,exact=True)
                    if (found.count()==1 and found.is_visible() and disconnect_notice(page)
                            and not event.is_set() and not login_prompt(page)):
                        check_cloud_notice(page)
                        found.click(timeout=2400)
                        closed=True
                        break
        elif has_stream(page):
            return launched
        elif not launched and entry.count()==1:
            page.set_viewport_size(VIEWPORT)
            if not event.is_set() and not login_prompt(page) and entry.count()==1:
                check_cloud_notice(page)
                entry.click(timeout=2500)
                launched=True
                print('  阶段   等待恢复云端画面',flush=True)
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
                     'live.py','advisor.py','battle.py','travel.py','flight.py','cavern.py','station.py','hall.py','menu.py','prep.py','sense.py',
                     'stash.py','records.py','marker.py','rivals.py','plan.py','wardrobe/cards.py',
                     'wardrobe/__init__.py','wardrobe/loadout.py','numeric/run.ps1')),
                 *(package/'numeric'/name for name in ('Duel.cs','Policy.cs','Rollout.cs','Forecast.cs','Race.cs')),
                 package/'numeric/values.json.gz',package/'numeric/decision.json.gz',
                 *(package/'cube/data'/item for item in ('dice_net.npz','digit_bank.npz',
                     'dp_tables.npz','fatedice_rules.json','icon_bank.npz'))):
        if not file.is_file() or not file.stat().st_size:
            raise Stopped(f'缺少任务或运行文件 {file.name}')
    for name in ('cv2','numpy','onnxocr','openvino','PySide6'):
        if importlib.util.find_spec(name) is None:
            raise Stopped(f'OK-WW Python 缺少依赖 {name}')
    if not (package/'numeric/policy/DuelPolicy.exe').is_file() and not shutil.which('pwsh'):
        raise Stopped('未找到 PowerShell 7 (pwsh)')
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

    def move(self,x,y):
        self.check()
        self.p.mouse.move(x,y)

    def restore_game_input(self):
        # The cloud overlay can suspend all keyboard input after loss of focus.
        # Called only after repeated failed movement on a verified world screen.
        self.check()
        self.release()
        self.p.bring_to_front()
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
        self.p.mouse.wheel(0,-count*100)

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


def toggle_guide(event):
    signal=getattr(event,'guide',None)
    if signal is not None and not event.is_set():
        if signal.is_set():
            signal.clear()
        else:
            signal.set()


def watch_stop(event):
    held=False
    while not event.wait(.035):
        if ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8000:
            event.set()
        if hasattr(event,'guide'):
            pressed=bool(ctypes.windll.user32.GetAsyncKeyState(0x78)&0x8000)
            if pressed and not held:
                toggle_guide(event)
            held=pressed


# Match CSS input coordinates and the rendered video, not Windows display
# resolution. An adaptive 720p or 900p stream is fine if it fills the viewport.
STREAM_VIEW="""(elements, {roots, size, action}) => {
    // Playwright :visible includes zero-opacity and off-screen decoder layers.
    const shown=elements.filter(el=>{
        const r=el.getBoundingClientRect();
        return r.right>0 && r.bottom>0 && r.left<innerWidth && r.top<innerHeight &&
               el.checkVisibility({opacityProperty:true,visibilityProperty:true});
    });
    const container=el=>el.closest(roots);
    const managed=shown.filter(container);
    const candidates=managed.length ? managed : shown;
    if (!candidates.length) return 'missing';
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
    if (action==='probe') return 'present';
    if (innerWidth !== size.width || innerHeight !== size.height) return 'resize';
    const canvas=v.tagName==='CANVAS';
    const w=canvas?v.width:v.videoWidth, h=canvas?v.height:v.videoHeight;
    if (!w || !h || (!canvas && (v.readyState<2 || v.paused))) return 'waiting';
    if (!full.length || h<720 || Math.abs(w/h-innerWidth/innerHeight)>.015) return 'mismatch';
    if (action==='focus') {
        // A plain canvas/video silently ignores focus(). On a stalled
        // stream this left subsequent T and movement events on a button.
        if (document.activeElement!==v && !v.hasAttribute('tabindex')) v.tabIndex=-1;
        v.focus({preventScroll:true});
        return document.activeElement===v && document.hasFocus() ? 'focused' : 'unfocused';
    }
    if (action!=='capture' || canvas) return canvas ? 'canvas' : 'video';
    if (document.querySelector('[aria-modal=true]:not([hidden])')) return null;
    const c=document.createElement('canvas');
    c.width=innerWidth; c.height=innerHeight;
    try {
        c.getContext('2d',{alpha:false}).drawImage(v,0,0,c.width,c.height);
        return c.toDataURL('image/jpeg',.97).split(',')[1];
    } catch(e) { return null; }
}"""


def stream_view(page,action='layout'):
    result=page.locator(PLAYER).evaluate_all(STREAM_VIEW,dict(roots=GAME_ROOTS,size=VIEWPORT,action=action))
    if action=='capture' and result in ('multiple','missing','resize','waiting','mismatch','canvas'):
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
        self.device_manager = SimpleNamespace(get_preferred_device=lambda:{'device':'browser'},
                                              supported_ratio=16/9)
        # On a cold start the cloud player can exist long before the first
        # decoded game frame. Do not use that time for menu navigation.
        deadline = time.monotonic()+(100 if launched else 40)
        self.launch_deadline = deadline if launched else 0
        consecutive=0
        resized=False
        while consecutive<2:
            status=self.video_layout()
            if status=='resize' and not resized:
                self.p.set_viewport_size(VIEWPORT)
                resized=True
            consecutive=consecutive+1 if status in ('canvas','video') else 0
            if time.monotonic()>=deadline:
                if status in ('resize','mismatch'):
                    raise Stopped('云端视频未铺满 1920×1080 视口或源画面低于 720p，未发送操作')
                raise Disconnected('等待云游戏画面超时，未提交登录或排队操作')
            if consecutive<2:
                self.sleep(.2 if consecutive else .5)
        self.next_frame()
        if self.renderer=='canvas':
            # A full-sized canvas can precede the first decoded cloud frame.
            # Look for movement inside the game, away from the network overlay.
            import cv2
            def sample():
                return cv2.resize(self.frame[140:925,300:1620],(160,90),interpolation=cv2.INTER_AREA)
            first=sample()
            while True:
                self.sleep(.24)
                self.next_frame()
                current=sample()
                if current.std()>4 and cv2.absdiff(first,current).max()>3:
                    break
                if time.monotonic()>=deadline:
                    raise Disconnected('云游戏画布没有更新，未发送游戏输入')
        self.method = SimpleNamespace(width=self.frame.shape[1],height=self.frame.shape[0])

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
        if login_prompt(self.p):
            raise Stopped('页面需要用户输入，已停止操作')
        status=stream_view(self.p)
        if status=='multiple':
            raise Stopped('云游戏画面不唯一，未接管')
        return status

    def guard_input(self):
        status=self.video_layout()
        if status=='missing':
            raise Disconnected('云游戏画面已消失，已停止操作')
        if status not in ('canvas','video') or status!=getattr(self,'renderer',status):
            raise DisplayChanged('云端画面布局变化，已取消旧坐标操作')
        self.renderer=status
        self.check_enabled()

    def next_frame(self):
        import cv2
        import numpy as np
        self.guard_input()
        if getattr(self,'reconnect',False) and time.monotonic()>=getattr(self,'_next_cloud_check',0):
            self._next_cloud_check=time.monotonic()+2.5
            check_cloud_notice(self.p)
            if disconnect_notice(self.p):
                raise Disconnected('检测到云端连接已断开')
        import base64
        encoded=None
        if self.renderer=='video':
            encoded=stream_view(self.p,'capture')
        if encoded:
            capture=base64.b64decode(encoded,validate=True)
        else:
            if self.renderer=='video':
                self.guard_input()
            capture=self.p.screenshot(timeout=4200,scale='css',type='jpeg',quality=97)
        f = cv2.imdecode(np.frombuffer(capture,np.uint8),cv2.IMREAD_COLOR)
        if f is None or f.shape[:2]!=(VIEWPORT['height'],VIEWPORT['width']):
            raise DisplayChanged('云端捕获尺寸变化，已取消旧坐标操作')
        self.check_enabled()
        self.frame = f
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


def run(root,limit,scan,goal,calibrate,audit=False,reconnect=False,okww=False,stop_event=None,*,keep_world=True):
    """Only explicit live launches may install a browser or open the game."""
    event=stop_event or threading.Event()
    result=None
    threading.Thread(target=watch_stop,args=(event,),daemon=True).start()
    try:
        if not okww:
            for name in ('PLAYWRIGHT_NODEJS_PATH','PLAYWRIGHT_HOST_PLATFORM_OVERRIDE','NODE_OPTIONS'):
                os.environ.pop(name,None)
        prepare_driver(event)
        result=_run_browser(root,limit,scan,goal,calibrate,audit,reconnect,okww,event,keep_world=keep_world)
        return result
    finally:
        if result!=0 and stop_event is not None and event.is_set() and (goal!='table' or result is None):
            print('  控制   已停止',flush=True)
        event.set()


# Only known transient stops are eligible. In particular, confirmations,
# changes of player, uncertain payouts and unverified result clicks stay put.
_UNRESPONSIVE={'重开活动列表后点击仍未响应','大世界中 F1 和终端均未响应'}
_RETRYABLE=_UNRESPONSIVE | {
    '未找到活动入口。可从大世界、方块对决活动页或寻找对手地图启动',
    '开局前配装发生变化','开局前命运等级变化，未启动挑战','开局前对手变化，未启动挑战',
    '选择对手期间命运等级变化，未前往','未同时确认装备调整和开始挑战',
    '对手姓名不清楚或已切换','无法确认难度选中状态','开局前难度发生变化',
    '仍有目标无法抵达或核对装备，已保留进度','同一目标多次失败，已保留进度',
    '目标详情与地图反复不符','对手地图分页或选中对象不稳定',
    '无法核对活动地图','看不清当前命运等级','命运等级与挑战赛进度矛盾',
    '未能从对手地图返回方块对决活动页','离开挑战详情后未能核实当前画面',
    '未进入挑战详情，已停止。可在挑战详情直接重新运行','对局结束后尚未回到大世界',
    '接管对局结束，尚未确认游戏返回位置','退出活动地图后未能回到大世界',
    '传送超时或未进入大世界','未检测到大世界画面，未发送移动键',
    '未能复核载具已收起','未能复核载具已收起，当前不在可操作的大世界',
    '载具控制画面已变化','大厅画面已切换，停止移动','离开酒吧时画面发生变化',
    '加油站连续未能出手，已停止，未重新传送','加油站战斗尚未结束，未重新传送',
    '加油站事件未能确认结束，未重新传送',
    '云鸣潮未返回画面，已暂停对局操作','未能确认对局或结算画面，已停止操作',
    '方块对决未收到画面','骰子动画超过 25 秒未结束','对局画面未确定',
    '秘藏页变化或文字无法复核，已保留进度','秘藏侧栏标记不明，未切换标签',
}


def _hold_page(page,event):
    """Keep the existing window alive without input until the user rechecks or stops."""
    resume=threading.Event()
    event.guide=resume
    print('  阶段   已松键并保留云游戏 · F9 重新核对 · F8 停止',flush=True)
    try:
        while not event.is_set() and not page.is_closed() and page.url.startswith(CLOUD):
            if resume.is_set():
                return True
            # Pump Playwright events, including explicit window closure.
            page.wait_for_timeout(350)
        return False
    finally:
        event.guide=None


class _Progress:
    """One desktop invocation, across page retries and dedicated Chrome restarts."""
    def __init__(self,limit,automatic):
        self.limit=limit
        self.automatic=automatic
        self.used=self.wins=self.defeats=self.failures=0
        self.in_flight=False
        self.profile=''
        self.pipe=os.environ.get('DUEL_WORKER_PIPE')=='1'

    def started(self):
        if self.used>=self.limit:
            raise Stopped('达到本次对局预算，仍有目标未确认')
        self.used+=1
        self.in_flight=True
        if self.pipe:
            print(f'@used {self.used}',flush=True)

    def retry(self,event,reason):
        if event.is_set():
            raise Stopped('已按 F8 停止')
        if self.used>=self.limit and not self.in_flight:
            raise Stopped('达到本次对局预算，仍有目标未确认')
        delays=(2,5,15,45,120)
        delay=delays[min(self.failures,len(delays)-1)]
        self.failures+=1
        print(f'  重试   {reason} · {delay} 秒后重新核对进度',flush=True)
        if event.wait(delay):
            raise Stopped('已按 F8 停止')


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
    """Stop all input. Only the Playwright owner waits for the user to close Chrome."""
    import gc
    from playwright.sync_api import Error as BrowserError
    event.set()
    if page.is_closed():
        return
    try:
        print('@retained '+status if pipe else '  阶段   自动操作已停止，请自行关闭云游戏窗口',flush=True)
    except OSError:
        pass  # Closing the launcher must not close the game.
    gc.collect()  # Release cycles holding OCR models and game frames.
    try:
        # Chrome may keep a persistent context alive with zero open tabs.
        # Never close another tab the player opened in the same window.
        while page.context.pages:
            page.context.pages[0].wait_for_event('close',timeout=0)
    except BrowserError:
        pass  # The browser may already have closed. Never reconnect after the receipt.


def _run_browser(root,limit,scan,goal,calibrate,audit,reconnect,okww,event,*,keep_world=True):
    from playwright.sync_api import sync_playwright, Error as BrowserError, TimeoutError as BrowserTimeout
    # Project tasks first, only the base framework is provided by OK-WW.
    sys.path[:0] = [str(TASKS),str(root)]
    os.chdir(DESKTOP_HOME or root)
    logging.disable(logging.INFO)
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    from BlockDuelTask import BlockDuelTask,exclusive_session
    from wwduel.travel import Paused
    from ok.util.config import Config
    from ok.feature.FeatureSet import FeatureSet
    from config import config as okww_config
    if DESKTOP_HOME:
        Config.config_folder=str(DESKTOP_HOME/'configs')

    table=goal=='table'
    if table and (scan or audit):
        raise Stopped('只打牌不能同时执行地图扫描或奖励核对')
    progress=_Progress(limit,bool(DESKTOP_HOME) and not (table or scan or audit or calibrate or okww))

    class LiveTask(BlockDuelTask):
        receipt=False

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

        def start_challenge(self,*args,**kwargs):
            # A resumed match uses one local Journey slot, but must not cost
            # a second global slot. A vanished match cannot free that slot.
            if progress.automatic:
                progress.in_flight=False
                if progress.used>=progress.limit:
                    raise Stopped('达到本次对局预算，仍有目标未确认')
            entered=super().start_challenge(*args,**kwargs)
            if progress.automatic and entered:
                progress.started()
            return entered

        def info_set(self,key,value):
            if not table and key=='阶段' and value==GOALS[goal]+' · 已核实完成和领取':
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
                    progress.failures=0
                elif key=='负场':
                    value+=progress.defeats
                    progress.failures=0
                if key=='阶段' and value.startswith('已暂停 · ') and value[6:] in _RETRYABLE:
                    return super().info_set(key,value)
            if key in ('进度','首胜进度','战况','对手','追踪','大厅','带路','阶段','胜场','负场','特殊效果','当前决策','地图识别','开局','打法',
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
                page.set_viewport_size(VIEWPORT)
                host=Session(page,None,event,launched=launched)
                host.reconnect=reconnect
                host.budget_used=0
                templates=dict(okww_config['template_matching'])
                if DESKTOP_HOME:
                    templates['template_folder']=str(root/templates['template_folder'])
                host.feature_set=FeatureSet(False,templates.pop('coco_feature_json',None),**templates)
                host.reader=ONNXPaddleOcr(use_angle_cls=False,use_npu=False,use_openvino=True)
                host.guard_input()
                t=LiveTask(host,SimpleNamespace(tr=lambda x:x))
                t.duel_hotkeys=hotkeys
                t.config=LaunchSettings(t,root/Config.config_folder/'BlockDuelTask.json')
                if table:
                    t.config['运行模式']='只打牌'
                else:
                    t.config['目标路线']=GOALS[goal]
                t.duel_calibrate=calibrate
                if DESKTOP_HOME:
                    t.duel_trace_root=DESKTOP_HOME/'replays'
                if scan or audit:
                    t.config['运行模式']='只核对进度' if audit else '识别七页地图'
                if t.config.get('运行模式')!='自动推进' or t.config.get('指定对手') not in ('自动',''):
                    progress.automatic=False
                t.config['最多对局']=limit-progress.used+int(progress.in_flight)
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
                if not progress.automatic:
                    result=1
                    return
                if reason not in _RETRYABLE:
                    host.interaction.release()
                    if _hold_page(page,event):
                        continue
                    result=1
                    return
                check_cloud_notice(page)
                if login_prompt(page) or page.locator('[aria-modal=true]:visible, [role=dialog]:visible').count():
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
                if login_prompt(page):
                    raise Stopped('页面需要用户输入，已停止操作')
                # A dropped stream can return directly to the authenticated
                # lobby without a disconnect notice. Keep this tab and let
                # resume_stream recheck the single free entry action. A
                # closed window, F8 and a successful receipt never get here.
                if (not has_stream(page) and not disconnect_notice(page)
                        and page.locator('[aria-modal=true]:visible, [role=dialog]:visible').count()):
                    raise Stopped('云端出现其他确认框，未重新进入')
                reconnects+=1
                if reconnects>=3:
                    raise
                reason='重新校准云游戏画面' if isinstance(error,DisplayChanged) else '云端连接中断'
            finally:
                if host is not None:
                    host.interaction.release()
                if t is not None and progress.automatic:
                    progress.wins+=getattr(t,'wins',0)
                    progress.defeats+=getattr(t,'duel_defeats',0)
            progress.retry(event,reason)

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
                    nullcontext(okww_page(pw,root)) if okww else dedicated_page(pw,event,manual=table)) as page:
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
                try:
                    while True:
                        try:
                            play(page)
                            if retained:
                                _keep_browser(page,event,retained,progress.pipe)
                            break
                        except BrowserTimeout:
                            if (not progress.automatic or result is not None or event.is_set()
                                    or page.is_closed() or not page.url.startswith(CLOUD) or crashed.is_set()):
                                raise
                            progress.retry(event,'云端交互超时，保留原窗口重新核对')
                        except (Disconnected,BrowserError):
                            raise
                        except Exception as problem:
                            if (not progress.automatic or result is not None or event.is_set()
                                    or page.is_closed() or not page.url.startswith(CLOUD) or crashed.is_set()):
                                raise
                            reason=str(problem) if isinstance(problem,Stopped) else type(problem).__name__
                            print(f'  提示   操作暂停 · {reason}',flush=True)
                            if not _hold_page(page,event):
                                raise
                except (BrowserError,Stopped) as error:
                    if crashed.is_set():
                        raise Disconnected('专用 Chrome 渲染进程异常') from error
                    if isinstance(error,BrowserError) and (page.is_closed() or not page.url.startswith(CLOUD)):
                        raise Stopped('云游戏页面已离开') from error
                    raise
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
    parser.add_argument('--goal',choices=MODES,default='fast',help='fast 满奖，clear 全图首胜，all 全部任务，table 只打牌')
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
