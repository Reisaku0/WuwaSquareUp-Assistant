"""Portable shortcut for an existing, authorized OK-WW cloud session."""
import argparse
import ctypes
import gzip
import importlib.util
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

TASKS = Path(__file__).resolve().parent / 'ok_tasks'
GOALS = {'fast': '快速拿满奖励', 'clear': '全图首胜', 'all': '全部任务完成'}
CLOUD = 'https://mc.kurogames.com/cloud/'


class Stopped(Exception):
    pass


def check_install(root):
    """Static files + local route checks only. No browser, config, process or session probes."""
    package = TASKS / 'wwduel'
    for file in (root/'ok/task/task.py', root/'ok/util/config.py', TASKS/'BlockDuelTask.py',
                 *(package/name for name in ('routes.py','routes.json','strategy.json','journey.py',
                     'live.py','advisor.py','battle.py','travel.py','menu.py','prep.py','sense.py',
                     'stash.py','records.py','marker.py','rivals.py','plan.py','wardrobe/cards.py',
                     'wardrobe/__init__.py','wardrobe/loadout.py','numeric/run.ps1')),
                 *(package/'numeric'/name for name in ('Duel.cs','Policy.cs','Rollout.cs','Forecast.cs','Race.cs')),
                 package/'numeric/values.json.gz',
                 *(package/'cube/data'/item for item in ('dice_net.npz','digit_bank.npz',
                     'dp_tables.npz','fatedice_rules.json','icon_bank.npz'))):
        if not file.is_file() or not file.stat().st_size:
            raise Stopped(f'缺少任务或运行文件 {file.name}')
    for name in ('cv2','numpy','playwright','onnxocr','openvino','PySide6'):
        if importlib.util.find_spec(name) is None:
            raise Stopped(f'OK-WW Python 缺少依赖 {name}')
    if not shutil.which('pwsh'):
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

    def scroll(self,x,y,count):
        self.move(x,y)
        self.check()
        self.p.mouse.wheel(0,-count*100)


def watch_stop(event):
    while not event.wait(.035):
        if ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8000:
            event.set()


class Session:
    scene = ocr_po_translation = None
    debug = False
    config = {'ocr':{'default':{'lib':'onnxocr'}}}
    text_fix = {}

    def __init__(self, page, reader, event):
        self.p = page
        self.reader = reader
        self.exit_event = event
        self.interaction = Controls(page,self.guard_input,event)
        self.device_manager = SimpleNamespace(get_preferred_device=lambda:{'device':'browser'},
                                              supported_ratio=16/9)
        deadline = time.monotonic()+40
        while not self.video_ready():
            if time.monotonic()>=deadline:
                raise Stopped('等待云游戏画面超时，未提交登录或排队操作')
            self.sleep(.5)
        self.next_frame()
        self.method = SimpleNamespace(width=self.frame.shape[1],height=self.frame.shape[0])

    def check_enabled(self,*args,**kwargs):
        if self.exit_event.is_set():
            raise Stopped('已按 F8 停止')
        if self.p.is_closed() or not self.p.url.startswith(CLOUD):
            raise Stopped('云鸣潮页面已离开')

    reset_scene = check_enabled

    def blocked_by_pause(self):
        return False

    def nullable_frame(self):
        return self.frame

    def ocr_lib(self,name):
        return self.reader

    def sleep(self,seconds):
        self.exit_event.wait(max(0,seconds))
        self.check_enabled()

    def video_ready(self):
        self.check_enabled()
        if self.p.locator('input:visible,textarea:visible,[contenteditable=true]:visible').count():
            raise Stopped('页面需要用户输入，已停止操作')
        count = self.p.locator('video:visible').count()
        if count>1:
            raise Stopped('云游戏画面不唯一，未接管')
        return count==1

    def guard_input(self):
        if not self.video_ready():
            raise Stopped('云游戏画面已消失，已停止操作')
        self.check_enabled()

    def next_frame(self):
        import cv2
        import numpy as np
        self.guard_input()
        capture = self.p.screenshot(timeout=4200,scale='css')
        f = cv2.imdecode(np.frombuffer(capture,np.uint8),cv2.IMREAD_COLOR)
        if f is None or (hasattr(self,'frame') and f.shape!=self.frame.shape):
            raise Stopped('画面尺寸已变化，请重新启动任务')
        self.check_enabled()
        self.frame = f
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


def run(root,limit,scan,goal,calibrate,audit=False):
    """Only reached after an explicit live launch. Never launch or close the browser."""
    from playwright.sync_api import sync_playwright, Error as BrowserError
    record = root/'cache'/'playwright'/'DevToolsActivePort'
    if not record.is_file():
        raise Stopped('请先通过 OK-WW 打开已登录的云鸣潮页面')
    try:
        port = int(record.read_text().splitlines()[0])
    except (IndexError,ValueError,OSError) as error:
        raise Stopped('OK-WW 浏览器连接尚未就绪') from error
    if not 1<=port<=65535:
        raise Stopped('OK-WW 浏览器连接尚未就绪')
    # Project tasks first, only the base framework is provided by OK-WW.
    sys.path[:0] = [str(TASKS),str(root)]
    os.chdir(root)
    logging.disable(logging.INFO)
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    from BlockDuelTask import BlockDuelTask
    from ok.util.config import Config

    class LiveTask(BlockDuelTask):
        def info_set(self,key,value):
            if key in ('进度','对手','追踪','阶段','特殊效果','当前决策','地图识别','开局','打法',
                       '配装','推荐','策略来源','重试','剩余任务','路线','领奖','秘藏','诊断') and self.info.get(key)!=value:
                print(f'  {key}   {value}',flush=True)
            super().info_set(key,value)

    print('方块对决 · '+('只核对进度' if audit else '识别七页地图' if scan else GOALS[goal])+
          '    按 F8 停止    请勿同时操作其他 OK-WW 任务',flush=True)
    event = threading.Event()
    threading.Thread(target=watch_stop,args=(event,),daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}',timeout=4200)
            pages = [p for c in browser.contexts for p in c.pages if p.url.startswith(CLOUD)]
            if len(pages)!=1:
                raise Stopped('需要唯一一个由 OK-WW 打开的云鸣潮页面')
            host = Session(pages[0],None,event)
            try:
                host.reader = ONNXPaddleOcr(use_angle_cls=False,use_npu=False,use_openvino=True)
                host.guard_input()
                t = LiveTask(host,SimpleNamespace(tr=lambda x:x))
                t.config = LaunchSettings(t,root/Config.config_folder/'BlockDuelTask.json')
                t.config['最多对局'] = limit
                t.config['目标路线'] = GOALS[goal]
                t.duel_calibrate = calibrate
                if scan or audit:
                    t.config['运行模式'] = '只核对进度' if audit else '识别七页地图'
                return 0 if t.run() else 1
            finally:
                host.interaction.release()
    except BrowserError as error:
        raise Stopped('云鸣潮画面连接中断，已停止操作') from error
    finally:
        event.set()


def main(argv=None):
    parser = argparse.ArgumentParser(description='使用本项目的方块对决任务',allow_abbrev=False)
    parser.add_argument('working',type=Path,nargs='?',default=Path(sys.executable).parent.parent/'working')
    parser.add_argument('--goal',choices=GOALS,default='fast',help='fast 满奖，clear 全图首胜，all 全部任务')
    parser.add_argument('--limit',type=int,default=96,help='本次对局预算，默认 96')
    read = parser.add_mutually_exclusive_group()
    read.add_argument('--scan',action='store_true',help='只识别七页对手地图')
    read.add_argument('--audit',action='store_true',help='核对七页地图与秘藏，不挑战、不配装、不领取')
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
        print(f'离线自检通过 · {GOALS[args.goal]} · 上限 {args.limit} 局 · 未连接游戏')
        return 0
    try:
        return run(root,args.limit,args.scan,args.goal,args.calibrate,args.audit)
    except Stopped as error:
        print(error,file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('已停止')
        return 1


if __name__=='__main__':
    sys.exit(main())
