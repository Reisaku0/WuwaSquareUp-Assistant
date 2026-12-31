"""One private game worker. The desktop passes a route ID, never a command."""
from pathlib import Path
import json
import hashlib
import logging
import os
import sys
import threading
import time

APP=Path(__file__).resolve().parents[1]
HOME=Path(os.environ['LOCALAPPDATA'])/'WuwaBlockDuel'
ROOT=APP/'engine/working'
sys.path[:0]=[str(APP/'duel'),str(ROOT)]
import cloud


def checked(name,value):
    print('@check '+json.dumps([name,value],ensure_ascii=False),flush=True)


def browser_valid(exe):
    # Check only the program. Cookies, preferences and other user data live
    # in a separate profile that is never touched by installation or repair.
    manifest=Path(__file__).with_name('chrome.sha256').read_text('utf8').splitlines()
    if not manifest or not (exe.parent.parent/'INSTALLATION_COMPLETE').is_file():
        return False
    for line in manifest:
        digest,name=line.split('  ',1)
        path=exe.parent/name
        if not path.is_file() or not path.resolve().is_relative_to(exe.parent.resolve()):
            return False
        with path.open('rb') as data:
            if hashlib.file_digest(data,'sha256').hexdigest()!=digest:
                return False
    return True


def prepare_chrome(pw,event):
    exe=Path(pw.chromium.executable_path)
    folder=exe.parent.parent
    if folder.parent.resolve()!=cloud.BROWSERS.resolve() or folder.name!='chromium-1255':
        raise cloud.Stopped('浏览器组件版本不匹配，请使用完整的程序包')
    if not browser_valid(exe):
        if folder.exists():
            if folder.is_symlink() or folder.is_junction():
                raise cloud.Stopped('专用浏览器目录指向其他位置，已取消修复')
            print('  阶段   检测到专用 Chrome 文件损坏，正在重新安装',flush=True)
            folder.rename(folder.with_name('incomplete-'+str(time.time_ns())))
        cloud.chrome_binary(pw,event)
        if not browser_valid(exe):
            raise cloud.Stopped('专用 Chrome 文件校验失败，未运行，请重试')
    if event.is_set():
        raise cloud.Stopped('检查已停止')
    return exe


def diagnose(event):
    from wwduel.advisor import Advisor, POLICY_EXE
    from playwright.sync_api import sync_playwright
    from ok.feature.FeatureSet import FeatureSet
    from ok.device.capture_methods.browser import FAKE_POINTER_LOCK_JS
    from config import config
    from BlockDuelTask import BlockDuelTask
    from src.task.AutoCombatTask import AutoCombatTask
    from src.task.SkipDialogTask import AutoDialogTask
    from src.task.MainQuestTask import MainQuestTask
    from src.scene.WWScene import WWScene
    checked('core','任务与 64 档对手数据可用')
    if not POLICY_EXE.is_file():
        raise cloud.Stopped('缺少内置对局服务，请重新解压完整程序')
    solver=Advisor()
    try:
        solver.start()
    finally:
        solver.close()
    checked('policy','本地计算服务已响应')
    templates=dict(config['template_matching'])
    templates['template_folder']=str(ROOT/templates['template_folder'])
    if not Path(templates['template_folder']).is_dir():
        raise cloud.Stopped('缺少界面识别模板')
    import cv2
    import numpy as np
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    matcher=FeatureSet(False,templates.pop('coco_feature_json',None),**templates)
    matcher.ensure_feature('on_the_wall')
    if not matcher.feature_exists('on_the_wall'):
        raise cloud.Stopped('缺少寻路模板，需修复程序文件')
    reader=ONNXPaddleOcr(use_angle_cls=False,use_npu=False,use_openvino=True)
    sample=np.full((68,230,3),255,dtype=np.uint8)
    cv2.putText(sample,'12345',(12,53),cv2.FONT_HERSHEY_SIMPLEX,2,(0,0,0),3,cv2.LINE_AA)
    result=reader.ocr(sample,det=False,cls=False)
    if not result or not result[0] or result[0][0][0].strip()!='12345':
        raise cloud.Stopped('本地文字识别检查未通过，请尝试修复')
    checked('vision','模板与文字识别测试通过')
    os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(cloud.BROWSERS)
    with sync_playwright() as pw:
        exe=prepare_chrome(pw,event)
        test=pw.chromium.launch(executable_path=exe,headless=True,chromium_sandbox=True)
        try:
            page=test.new_page(viewport=cloud.VIEWPORT)
            if not page.evaluate('''() => innerWidth===1920 && innerHeight===1080 &&
                    RTCRtpReceiver.getCapabilities('video').codecs.some(c=>c.mimeType==='video/H264')'''):
                raise cloud.Stopped('专用浏览器未通过画面和视频解码检查')
        finally:
            test.close()
        checked('browser','专用 Chrome 与视频解码可用')


def main():
    mode=sys.argv[1] if len(sys.argv)==2 else ''
    if mode not in (*cloud.MODES,'check','diagnose'):
        return 2
    HOME.mkdir(parents=True,exist_ok=True)
    os.chdir(HOME)
    logging.disable(logging.INFO)
    cloud.DESKTOP_HOME=HOME
    cloud.BROWSERS=HOME/'browser'
    cloud.DRIVER=HOME/'playwright-1.65.2-cp312'
    for key in ('PLAYWRIGHT_NODEJS_PATH','PLAYWRIGHT_HOST_PLATFORM_OVERRIDE','NODE_OPTIONS'):
        os.environ.pop(key,None)
    cloud.check_install(ROOT)
    if not cloud.driver_available():
        raise cloud.Stopped('浏览器组件不完整，请重新打开完整程序包')
    event=threading.Event()
    event.guide=None
    def watch():
        try:
            # Avoid holding Python's buffered stdin lock during shutdown.
            pending=b''
            while not event.is_set():
                chunk=os.read(sys.stdin.fileno(),32)
                if not chunk:
                    return
                pending+=chunk
                while b'\n' in pending:
                    line,pending=pending.split(b'\n',1)
                    if line.strip()!=b'guide':
                        return
                    cloud.toggle_guide(event)
                if len(pending)>16:
                    return
        except OSError:
            pass
        finally:
            event.set()
    if os.environ.get('DUEL_WORKER_PIPE')=='1':
        threading.Thread(target=watch,daemon=True).start()
    if mode in ('check','diagnose'):
        diagnose(event)
        return 0
    remaining=os.environ.get('DUEL_REMAINING_GAMES','96')
    if (not remaining.isascii() or not remaining.isdecimal() or len(remaining)>2
            or not 1<=int(remaining)<=96):
        raise cloud.Stopped('剩余对局预算无效，未打开云游戏')
    return cloud.run(ROOT,int(remaining),False,mode,False,reconnect=True,stop_event=event)


if __name__=='__main__':
    try:
        sys.exit(main())
    except cloud.Stopped as error:
        print('  提示   '+str(error),flush=True)
        sys.exit(1)
    except Exception as error:
        import traceback
        where=' > '.join(f'{Path(s.filename).name}({s.lineno})' for s in traceback.extract_tb(error.__traceback__)[-4:])
        print(f'  异常   {type(error).__name__} · {where}',flush=True)
        sys.exit(1)
