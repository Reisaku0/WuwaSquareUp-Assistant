"""One private game worker. The desktop passes a route ID, never a command."""
from pathlib import Path
import json
import hashlib
import http.client
import logging
import os
import queue
import ssl
import sys
import tempfile
import threading
import time
import zipfile

APP=Path(__file__).resolve().parents[1]
HOME=Path(os.environ['LOCALAPPDATA'])/'WuwaBlockDuel'
ROOT=APP/'engine/working'
sys.path[:0]=[str(APP/'duel'),str(ROOT)]
import cloud

CHROME_ZIP='159.0.8154.6/win64/chrome-win64.zip'
CHROME_SOURCES=(
    ('国内镜像','cdn.npmmirror.com','/binaries/chrome-for-testing/'+CHROME_ZIP),
    ('Google 官方','storage.googleapis.com','/chrome-for-testing-public/'+CHROME_ZIP),
)
CHROME_SIZE=217364368
CHROME_SHA256='3e2514fddb71f6727e2079369e03a6a4e105adcb28f05a6bfd875b782bddc431'


def checked(name,value):
    print('@check '+json.dumps([name,value],ensure_ascii=False),flush=True)


def check_stop(event):
    if event is not None and event.is_set():
        raise cloud.Stopped('检查已停止')


def browser_valid(exe,event=None):
    # Check only the program. Cookies, preferences and other user data live
    # in a separate profile that is never touched by installation or repair.
    manifest=Path(__file__).with_name('chrome.sha256').read_text('utf8').splitlines()
    if len(manifest)!=305 or not (exe.parent.parent/'INSTALLATION_COMPLETE').is_file():
        return False
    root=exe.parent.resolve()
    for line in manifest:
        check_stop(event)
        digest,name=line.split('  ',1)
        path=exe.parent/name
        if not path.is_file() or not path.resolve().is_relative_to(root):
            return False
        with path.open('rb') as data:
            if hashlib.file_digest(data,'sha256').hexdigest()!=digest:
                return False
    return True


class DownloadError(Exception):
    pass


def receive_chrome(host,path,offset,chunks,cancel):
    # Only this thread touches the socket. It never owns any local files, so
    # cancellation and failover also work during a blocked DNS or TLS call.
    def send(value):
        while not cancel.is_set():
            try:
                chunks.put(value,timeout=.25)
                return True
            except queue.Full:
                pass
        return False
    conn=None
    try:
        conn=http.client.HTTPSConnection(host,timeout=20)
        conn.request('GET',path,headers={'Range':f'bytes={offset}-'} if offset else {})
        with conn.getresponse() as response:
            if response.status==200:
                offset=0  # A server may ignore Range and send the full archive.
            elif response.status==206:
                if response.getheader('Content-Range')!=f'bytes {offset}-{CHROME_SIZE-1}/{CHROME_SIZE}':
                    raise DownloadError('续传位置不符')
            else:
                raise DownloadError(f'HTTP {response.status}')
            remaining=CHROME_SIZE-offset
            if response.getheader('Content-Length') not in (None,str(remaining)):
                raise DownloadError('安装包大小不符')
            if not send(offset):
                return
            while remaining and not cancel.is_set():
                block=response.read1(min(256*1024,remaining))
                if not block:
                    raise DownloadError('下载中断')
                if not send(block):
                    return
                remaining-=len(block)
    except DownloadError as exc:
        send(exc)
    except TimeoutError:
        send(DownloadError('网络超时'))
    except ssl.SSLCertVerificationError:
        send(DownloadError('证书校验失败'))
    except ssl.SSLError:
        send(DownloadError('安全连接失败'))
    except (OSError,http.client.HTTPException):
        send(DownloadError('网络连接中断'))
    finally:
        if conn is not None:
            conn.close()


def download_chrome(archive,event):
    with archive.open('w+b') as output:
        for label,host,path in CHROME_SOURCES*2:
            check_stop(event)
            print(f'  阶段   正在下载专用 Chrome · {label}',flush=True)
            chunks=queue.Queue(maxsize=8)
            cancel=threading.Event()
            threading.Thread(target=receive_chrome,args=(host,path,output.tell(),chunks,cancel),daemon=True).start()
            started=progress=time.monotonic()
            last=output.tell()
            percent=-1
            try:
                while output.tell()<CHROME_SIZE:
                    check_stop(event)
                    now=time.monotonic()
                    if now-progress>30 or now-started>1200:
                        raise DownloadError('网络超时')
                    try:
                        item=chunks.get(timeout=.25)
                    except queue.Empty:
                        continue
                    if isinstance(item,DownloadError):
                        raise item
                    if isinstance(item,int):
                        last=output.seek(item)
                        output.truncate()
                    else:
                        output.write(item)
                    if output.tell()-last>=256*1024:
                        progress,last=now,output.tell()
                    current=output.tell()*100//CHROME_SIZE
                    if percent!=current:
                        percent=current
                        print(f'| {percent}% of Chrome',flush=True)
                output.seek(0)
                if hashlib.file_digest(output,'sha256').hexdigest()==CHROME_SHA256:
                    return
                output.seek(0)
                output.truncate()
                raise DownloadError('安装包校验失败')
            except DownloadError as exc:
                reason=str(exc)
                print(f'  阶段   {label} · {reason}',flush=True)
            finally:
                cancel.set()
    raise cloud.Stopped(f'专用 Chrome 下载未完成 · {reason}，请重试或使用浏览器修复包')


def prepare_chrome(pw,event):
    check_stop(event)
    exe=Path(pw.chromium.executable_path)
    folder=cloud.BROWSERS/'chromium-1255'
    if exe!=folder/'chrome-win64/chrome.exe':
        raise cloud.Stopped('浏览器组件版本不匹配，请使用完整的程序包')
    if any(p.is_symlink() or p.is_junction() for p in (cloud.BROWSERS,folder,exe.parent)):
        raise cloud.Stopped('专用浏览器目录指向其他位置，已取消修复')
    try:
        if browser_valid(exe,event):
            return exe
        cloud.BROWSERS.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cloud.BROWSERS,prefix='install-') as temp:
            archive=Path(temp)/'chrome.zip'
            staging=Path(temp)/folder.name
            download_chrome(archive,event)
            print('  阶段   正在解压并校验专用 Chrome',flush=True)
            with zipfile.ZipFile(archive) as package:
                for member in package.infolist():
                    check_stop(event)
                    package.extract(member,staging)
            (staging/'INSTALLATION_COMPLETE').touch()
            if not browser_valid(staging/exe.relative_to(folder),event):
                raise cloud.Stopped('专用 Chrome 文件校验失败，未运行，请重试')
            check_stop(event)
            # Publish only the verified build. Keep a damaged install intact
            # until then, and restore its name if the final move fails.
            backup=None
            if folder.exists():
                backup=folder.rename(folder.with_name('incomplete-'+str(time.time_ns())))
            try:
                staging.rename(folder)
            except OSError:
                if backup is not None:
                    backup.rename(folder)
                raise
        return exe
    except (OSError,zipfile.BadZipFile) as exc:
        raise cloud.Stopped('专用 Chrome 安装不完整，请检查磁盘空间和目录写入权限') from exc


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
    if mode not in (*cloud.GOALS,'check','diagnose'):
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
    event.manual=threading.Event()
    if os.environ.get('DUEL_AUTO_WALK')=='0':
        event.manual.set()
    event.expected_minutes={'fast':300,'clear':330,'all':360}.get(mode,0)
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
                    command=line.strip()
                    if command==b'walk.manual':
                        event.manual.set()
                        request=event.guide
                        if getattr(request,'navigation',False):
                            request.set()
                    elif command==b'walk.auto':
                        event.manual.clear()
                    elif command==b'guide':
                        cloud.toggle_guide(event)
                    else:
                        return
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
    return cloud.run(ROOT,int(remaining),False,mode,False,reconnect=True,stop_event=event,
                     browser_installer=prepare_chrome)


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
