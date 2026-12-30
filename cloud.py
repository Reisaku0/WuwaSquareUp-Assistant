"""Run the installed one-time task without restarting an active OK-WW session."""
import argparse
import ctypes
import logging
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import cv2
import numpy as np
from playwright.sync_api import sync_playwright, Error as BrowserError


class Stopped(Exception):
    pass


class Controls:
    keys = {'esc':'Escape', 'f1':'F1', 'alt':'Alt', 'space':'Space', 'lshift':'Shift'}

    def __init__(self, page, check):
        self.p = page
        self.check = check
        self.held = set()
        self.pressed = False

    def mouse_down(self,x,y):
        self.move(x,y)
        self.pressed = True
        self.p.mouse.down()

    def mouse_up(self):
        if self.pressed:
            self.p.mouse.up()
            self.pressed = False

    def click(self,x,y,move=True,down_time=.08,key='left',**kwargs):
        self.check()
        if move and min(x,y)>=0:
            self.p.mouse.move(x,y)
        self.p.mouse.down(button=key)
        try:
            time.sleep(down_time)
        finally:
            self.p.mouse.up(button=key)

    def send_key(self,key,down_time=.08):
        self.send_key_down(key)
        try:
            time.sleep(down_time)
        finally:
            self.send_key_up(key)

    def send_key_down(self,key):
        self.check()
        self.held.add(key)
        self.p.keyboard.down(self.keys.get(key,key))

    def send_key_up(self,key):
        self.p.keyboard.up(self.keys.get(key,key))
        self.held.discard(key)

    def release(self):
        try:
            self.mouse_up()
        except BrowserError:
            pass
        for key in list(self.held):
            try:
                self.send_key_up(key)
            except BrowserError:
                pass

    def move(self,x,y):
        self.check()
        self.p.mouse.move(x,y)

    def scroll(self,x,y,count):
        self.move(x,y)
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
        self.interaction = Controls(page,self.check_enabled)
        self.device_manager = SimpleNamespace(get_preferred_device=lambda:{'device':'browser'},
                                              supported_ratio=16/9)
        self.next_frame()
        self.method = SimpleNamespace(width=self.frame.shape[1],height=self.frame.shape[0])

    def check_enabled(self,*args,**kwargs):
        if self.exit_event.is_set():
            raise Stopped('已按 F8 停止')
        if self.p.is_closed() or not self.p.url.startswith('https://mc.kurogames.com/cloud/'):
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

    def next_frame(self):
        self.check_enabled()
        if self.p.locator('input:visible').count() or not self.p.locator('video:visible').count():
            raise Stopped('没有可用的游戏画面，请在 OKWW 中先进入云鸣潮大世界')
        capture = self.p.screenshot(timeout=4200,scale='css')
        f = cv2.imdecode(np.frombuffer(capture,np.uint8),cv2.IMREAD_COLOR)
        if f is None or (hasattr(self,'frame') and f.shape!=self.frame.shape):
            raise Stopped('画面尺寸已变化，请重新启动任务')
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
                return result
            if post:
                post()
            self.sleep(.15)


def run(root, limit, scan):
    root = root.resolve()
    record = root/'cache'/'playwright'/'DevToolsActivePort'
    if not record.is_file():
        raise Stopped('请先通过 OKWW 启动云鸣潮并进入游戏')
    port = int(record.read_text().splitlines()[0])
    if not 1<=port<=65535:
        raise Stopped('OKWW 浏览器连接尚未就绪')
    sys.path[:0] = [str(root),str(root/'ok_tasks')]
    os.chdir(root)
    logging.disable(logging.INFO)
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    from BlockDuelTask import BlockDuelTask

    from ok.util.config import Config

    class LaunchSettings(dict):
        # Share only the verified preset records with the native OK-WW task.
        # Command-line mode, limit and strategy never overwrite user preferences.
        def __init__(self,task):
            super().__init__(task.default_config)
            self.saved = Config(BlockDuelTask.__name__,task.default_config,validator=task.validate)
            self.update({k:self.saved.get(k,v) for k,v in task.default_config.items() if k.startswith('_duel_')})

        def __setitem__(self,key,value):
            if key.startswith('_duel_'):
                self.saved[key] = value
            super().__setitem__(key,value)

    class LiveTask(BlockDuelTask):
        def info_set(self,key,value):
            if key in ('进度','对手','追踪','阶段','特殊效果','当前决策','地图识别','开局','打法','配装','推荐','策略来源') and self.info.get(key)!=value:
                print(f'  {key}   {value}',flush=True)
            super().info_set(key,value)

    print('方块对决 · 命运博弈    按 F8 停止    请勿同时操作其他 OKWW 任务',flush=True)
    event = threading.Event()
    threading.Thread(target=watch_stop,args=(event,),daemon=True).start()
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}',timeout=4200)
        pages = [p for c in browser.contexts for p in c.pages
                 if p.url.startswith('https://mc.kurogames.com/cloud/')]
        if len(pages)!=1:
            raise Stopped('需要一个由 OKWW 打开的云鸣潮游戏页面')
        reader = ONNXPaddleOcr(use_angle_cls=False,use_npu=False,use_openvino=True)
        host = Session(pages[0],reader,event)
        try:
            t = LiveTask(host,SimpleNamespace(tr=lambda x:x))
            t.config = LaunchSettings(t)
            t.config['最多对局'] = limit
            if scan:
                t.config['运行模式'] = '识别七页地图'
            return 0 if t.run() else 1
        finally:
            host.interaction.release()
            event.set()
            # Only disconnect this client. OK-WW owns the cloud browser.


if __name__=='__main__':
    parser = argparse.ArgumentParser(description='接管正在运行的 OKWW 云鸣潮')
    parser.add_argument('working',type=Path)
    parser.add_argument('--limit',type=int,default=64)
    parser.add_argument('--scan',action='store_true')
    args = parser.parse_args()
    try:
        sys.exit(run(args.working,args.limit,args.scan))
    except Stopped as error:
        print(error)
        sys.exit(1)
    except KeyboardInterrupt:
        print('已停止')
        sys.exit(1)
    except BrowserError:
        print('云鸣潮画面连接中断，请先在 OKWW 中进入游戏')
        sys.exit(1)
