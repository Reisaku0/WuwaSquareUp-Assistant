"""One private game worker. The desktop passes a route ID, never a command."""
from pathlib import Path
from contextlib import contextmanager, nullcontext, suppress
import errno
import json
import hashlib
import http.client
import logging
import os
import queue
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

APP=Path(__file__).resolve().parents[1]
HOME=Path(os.environ['LOCALAPPDATA'])/'WuwaBlockDuel'
ROOT=APP/'engine/working'
sys.path[:0]=[str(APP/'desktop'),str(APP/'duel'),str(ROOT)]
import cloud

CHROME_ZIP='159.0.8154.6/win64/chrome-win64.zip'
CHROME_SOURCES=(
    ('国内镜像','cdn.npmmirror.com','/binaries/chrome-for-testing/'+CHROME_ZIP),
    ('Google 官方','storage.googleapis.com','/chrome-for-testing-public/'+CHROME_ZIP),
)
CHROME_SIZE=217364368
CHROME_UNPACKED=473873781
CHROME_MIGRATED=403401068
CHROME_SHA256='3e2514fddb71f6727e2079369e03a6a4e105adcb28f05a6bfd875b782bddc431'
COMPACT_MARKER='LZX_CHECKED_'+CHROME_SHA256[:16]
CHROME_DIR='chromium-1255'
CHROME_EXE=Path(CHROME_DIR)/'chrome-win64/chrome.exe'
# Earlier releases used Playwright's full installer. These tools aren't part
# of the current dedicated browser and are never needed by launch().
LEGACY_TOOLS={
    'winldd-1007/PrintDeps.exe':'020bac54c953c65a0940b314c8afadd2854de2d83125e7b1393054fafd21f330',
    'ffmpeg-1013/COPYING.LGPLv2.1':'b634ab5640e258563c536e658cad87080553df6f34f62269a21d554844e58bfe',
    'ffmpeg-1013/ffmpeg-win64.exe':'7ccd7bbff94976033f130c802c5aa40801f640d0e7dfb7de12984e88133f329b',
}


def checked(name,value):
    print('@check '+json.dumps([name,value],ensure_ascii=False),flush=True)


def check_stop(event):
    if event is not None and event.is_set():
        raise cloud.Stopped('检查已停止')


def browser_root():
    launcher=Path(os.environ.get('WUWA_DUEL_LAUNCHER',''))
    if not launcher.is_absolute() or launcher.suffix.lower()!='.exe':
        raise cloud.Stopped('无法确定助手所在的文件夹，请从解压后的助手程序启动。')
    return launcher.parent/'程序文件/browser'


def _plain(path):
    # resolve() also catches redirected ancestors of the path from desktop.ini.
    return not path.is_symlink() and not path.is_junction() and path.resolve()==path


def _manifest(*,retired=False):
    # The second list is only for retiring verified files from older installs.
    name='chrome-retired.sha256' if retired else 'chrome.sha256'
    lines=Path(__file__).with_name(name).read_text('utf8').splitlines()
    files={Path(name):digest for digest,name in (line.split('  ',1) for line in lines)}
    if len(files)!=(271 if retired else 34) or any(p.anchor or '..' in p.parts for p in files):
        raise cloud.Stopped('专用浏览器校验清单不完整，请使用完整的程序包')
    return files


def _matches(path,digest):
    if not path.is_file() or not _plain(path):
        return False
    with path.open('rb') as data:
        return hashlib.file_digest(data,'sha256').hexdigest()==digest


def browser_valid(exe,event=None):
    # Check only the program. Cookies, preferences and other user data live
    # in a separate profile that is never touched by installation or repair.
    marker=exe.parent.parent/'INSTALLATION_COMPLETE'
    if not marker.is_file() or not _plain(marker):
        return False
    for name,digest in _manifest().items():
        check_stop(event)
        if not _matches(exe.parent/name,digest):
            return False
    return True


def _previous_browser(settings,event):
    saved=settings.value('browserRoot')
    old=Path(saved) if isinstance(saved,str) else Path()
    candidates=[HOME/'browser']
    if (old.is_absolute() and len(old.drive)==2 and '..' not in old.parts
            and old.parts[-2:]==('程序文件','browser') and '\0' not in str(old)):
        candidates.insert(0,old)
    for root in candidates:
        if root==cloud.BROWSERS:
            continue
        exe=root/CHROME_EXE
        try:
            if _chrome_io(event,browser_valid,exe,event):
                return exe
        except OSError:
            continue  # The previous drive may no longer be connected.


def _in_use(exe):
    import psutil,win32file
    if any(p.info['exe'] and Path(p.info['exe'])==exe for p in psutil.process_iter(['exe'])):
        return True
    # A second worker can have selected this exe but not launched it yet.
    try:
        win32file.CreateFile(str(exe),win32file.GENERIC_READ,0,None,
                             win32file.OPEN_EXISTING,0,None).Close()
    except win32file.error as exc:
        return exc.winerror in (32,33)
    return False


def _retire_browser(exe):
    # Never delete a directory tree based on an INI value. Remove only known
    # matching files, starting with the executable (locked if it just started).
    root=exe.parents[2]
    if _in_use(exe) or not _plain(root):
        return
    files=_manifest()|_manifest(retired=True)
    if not _matches(exe,files.pop(Path('chrome.exe'))):
        return
    exe.unlink()
    dirs={root,exe.parent,exe.parent.parent}
    for name,digest in files.items():
        path=exe.parent/name
        if _matches(path,digest):
            path.unlink()
        for parent in name.parents:
            dirs.add(exe.parent/parent)
    if root==HOME/'browser':
        for name,digest in LEGACY_TOOLS.items():
            path=root/name
            if _matches(path,digest):
                path.unlink()
                dirs.add(path.parent)
        links=root/'.links'
        if links.is_dir() and _plain(links):
            dirs.add(links)
            for link in links.iterdir():
                if len(link.name)==40 and link.is_file() and _plain(link) and link.stat().st_size<=32768:
                    value=link.read_bytes()
                    if (value.lower().replace(b'\\',b'/').endswith(b'/playwright/driver/package')
                            and hashlib.sha1(value,usedforsecurity=False).hexdigest()==link.name):
                        link.unlink()
    for folder in sorted(dirs,key=lambda p:len(p.parts),reverse=True):
        if not _plain(folder):
            continue
        if folder==exe.parent.parent or folder.name in ('winldd-1007','ffmpeg-1013'):
            for name in ('INSTALLATION_COMPLETE','DEPENDENCIES_VALIDATED',COMPACT_MARKER):
                marker=folder/name
                if marker.is_file() and _plain(marker) and marker.stat().st_size==0:
                    marker.unlink()
        with suppress(OSError):
            folder.rmdir()


def _storage(message):
    print('@storage '+message,flush=True)


def _ntfs(folder):
    import win32api,win32file
    return win32api.GetVolumeInformation(win32file.GetVolumePathName(str(folder)))[-1]=='NTFS'


def _slim_browser(exe,event):
    """Called under the install lock, only after validating all retained files."""
    import win32api
    folder=exe.parent
    marker=folder.parent/COMPACT_MARKER
    try:
        if marker.exists() or _in_use(exe):
            return
        for name,digest in _manifest(retired=True).items():
            check_stop(event)
            path=folder/name
            if _matches(path,digest):
                path.unlink()
        hyphen=folder/'hyphen-data'
        if _plain(hyphen):
            with suppress(OSError):
                hyphen.rmdir()
    except (OSError,win32api.error):
        _storage('精简浏览器时文件暂时不可用，下次启动再试')
        return
    try:
        if _ntfs(folder):
            # Pass the exact verified paths, never a wildcard or a recursive
            # switch that could cover user additions or redirected folders.
            names=list(_manifest())
            if any(not _plain(folder/n) or (folder/n).stat().st_nlink!=1 for n in names):
                _storage('浏览器文件有链接，已跳过磁盘压缩')
                return
            print('  阶段   正在安装专用 Chrome',flush=True)
            tool=Path(win32api.GetSystemDirectory())/'compact.exe'
            started=time.monotonic()
            result=subprocess.run([tool,'/c','/a','/i','/q','/exe:lzx',*names],cwd=folder,
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,timeout=180)
            if result.returncode:
                _storage('浏览器磁盘压缩未完成，沿用原文件')
            else:
                _storage(f'浏览器磁盘压缩完成，用时 {time.monotonic()-started:.1f} 秒')
        else:
            _storage('当前磁盘不支持 NTFS 压缩，浏览器照常启动')
    except (OSError,win32api.error,subprocess.SubprocessError):
        _storage('未能精简浏览器磁盘占用，沿用已验证的文件')
    # Mark even an unsupported volume or a failed compact command so the
    # optional optimization cannot delay every startup on the same computer.
    with suppress(OSError),marker.open('xb'):
        pass
    check_stop(event)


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
        for attempt,(label,host,path) in enumerate(CHROME_SOURCES*2,1):
            check_stop(event)
            print(f'  阶段   正在连接{label} · 第 {attempt} 次尝试',flush=True)
            chunks=queue.Queue(maxsize=8)
            cancel=threading.Event()
            threading.Thread(target=receive_chrome,args=(host,path,output.tell(),chunks,cancel),daemon=True).start()
            started=progress=reported=time.monotonic()
            last=output.tell()
            window=last
            percent=-1
            try:
                while output.tell()<CHROME_SIZE:
                    check_stop(event)
                    now=time.monotonic()
                    if now-progress>25 or now-started>1200:
                        raise DownloadError('网络超时')
                    try:
                        item=chunks.get(timeout=.25)
                    except queue.Empty:
                        continue
                    if isinstance(item,DownloadError):
                        raise item
                    if isinstance(item,int):
                        last=output.seek(item)
                        window=last
                        reported=now
                        output.truncate()
                    else:
                        output.write(item)
                    if output.tell()-last>=256*1024:
                        progress,last=now,output.tell()
                    current=output.tell()*100//CHROME_SIZE
                    if percent!=current or now-reported>=2:
                        percent=current
                        size=output.tell()/1048576
                        speed=(output.tell()-window)/1024/max(.1,now-reported)
                        rate=f' · {speed:.0f} KB/s' if speed else ''
                        print(f'| {percent}% of Chrome · {label} · {size:.1f} / {CHROME_SIZE/1048576:.1f} MB{rate}',flush=True)
                        window,reported=output.tell(),now
                print('  阶段   正在核对专用 Chrome 安装包',flush=True)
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


def _chrome_io(event,operation,*args):
    # A scanner or another Chrome may hold the new DLL or old folder briefly.
    # Retry just the failed operation, never the download or the whole install.
    for delay in (.3,.8,1.8,None):
        try:
            return operation(*args)
        except OSError as exc:
            if delay is None or getattr(exc,'winerror',None) not in (5,32,33):
                raise
            if delay==.3:
                print('  阶段   暂时无法访问浏览器文件，正在原地重试',flush=True)
            if event.wait(delay):
                raise cloud.Stopped('检查已停止')


def _space_hint():
    drive=cloud.BROWSERS.drive
    disk=drive[0]+' 盘' if len(drive)==2 and drive.endswith(':') else '助手所在磁盘'
    return f'{disk}空间不足，请留出 1 GB 后重试'


def _space_needed(size):
    if shutil.disk_usage(cloud.BROWSERS).free<size+16*1024**2:
        raise cloud.Stopped('专用 Chrome 安装空间不足 · '+_space_hint())


@contextmanager
def _chrome_archive(temp,event):
    # Keep a verified download only after a failed local install. Recheck its
    # digest on the same open handle used by ZipFile, even after restarting.
    cache=cloud.BROWSERS/('pending-'+CHROME_SHA256[:16]+'.zip')
    if cache.is_symlink() or cache.is_junction():
        raise cloud.Stopped('浏览器安装包指向其他位置，已取消修复')
    if cache.is_file() and cache.stat().st_size==CHROME_SIZE:
        with _chrome_io(event,cache.open,'rb') as data:
            verified=hashlib.file_digest(data,'sha256').hexdigest()==CHROME_SHA256
            if verified:
                print('  阶段   已核实上次下载的安装包，无需重新下载',flush=True)
                _space_needed(CHROME_UNPACKED)
                data.seek(0)
                yield data
        if verified:
            try:
                cache.unlink(missing_ok=True)
            except OSError:
                pass  # A locked download cannot invalidate a verified install.
            return
    _space_needed(CHROME_SIZE+CHROME_UNPACKED)
    archive=temp/'chrome.zip'
    try:
        download_chrome(archive,event)
    except OSError as exc:
        raise cloud.Stopped(_install_error('保存安装包',exc)) from exc
    try:
        yield archive
    except (OSError,cloud.Stopped):
        try:
            archive.replace(cache)
            print('  阶段   已保留安装包，下次修复会先校验并复用',flush=True)
        except OSError:
            pass  # Report the original error, not the optional cache write.
        raise


def _install_error(stage,exc):
    # Do not log exception text, filenames, profile paths or account names.
    win=getattr(exc,'winerror',None)
    code=win or exc.errno
    if win in (39,112) or exc.errno==errno.ENOSPC:
        hint=_space_hint()
    elif win in (32,33):
        hint='文件被占用，请关闭助手打开的云游戏窗口后重试'
    elif win in (225,226):
        hint='安全软件拦截了文件，请先查看保护历史记录'
    elif win==206 or exc.errno==errno.ENAMETOOLONG:
        hint=r'文件夹层级太深，把助手挪到浅一点的位置，比如 D:\掷个大的。'
    elif win==5 or isinstance(exc,PermissionError):
        hint='这个文件夹不让写入，把助手挪到别的文件夹再打开。'
    elif isinstance(exc,FileNotFoundError):
        hint='安装文件缺失，请查看安全软件记录并重新检查'
    else:
        hint='请重新检查，仍失败请导出诊断包'
    detail=f'（系统 {code}）' if code is not None else ''
    return f'专用 Chrome {stage}失败{detail} · {hint}'


def _install_chrome(exe,event,settings):
    folder=exe.parent.parent
    stage='检查文件'
    try:
        if not _plain(exe.parent):
            raise cloud.Stopped('专用浏览器目录指向其他位置，已取消修复')
        if _chrome_io(event,browser_valid,exe,event):
            _slim_browser(exe,event)
            return exe,None
        previous=_previous_browser(settings,event)
        if previous and _in_use(previous):
            print('  阶段   专用 Chrome 正在运行，本次沿用原位置，关闭后下次再迁移',flush=True)
            return previous,None
        stage='准备目录'
        cloud.BROWSERS.mkdir(parents=True,exist_ok=True)
        with (tempfile.TemporaryDirectory(dir=cloud.BROWSERS,prefix='i-',ignore_cleanup_errors=True) as temp,
              (nullcontext() if previous else _chrome_archive(Path(temp),event)) as archive):
            staging=Path(temp)/folder.name
            if previous:
                stage='迁移文件'
                _space_needed(CHROME_MIGRATED)
                print('  阶段   正在迁移已校验的专用 Chrome，无需重新下载',flush=True)
                for name in _manifest():
                    check_stop(event)
                    dest=staging/exe.parent.name/name
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    _chrome_io(event,shutil.copyfile,previous.parent/name,dest)
            else:
                stage='解压'
                print('  阶段   正在解压专用 Chrome',flush=True)
                with _chrome_io(event,zipfile.ZipFile,archive) as package:
                    for member in package.infolist():
                        check_stop(event)
                        _chrome_io(event,package.extract,member,staging)
            stage='校验文件'
            print('  阶段   正在检查浏览器文件',flush=True)
            _chrome_io(event,(staging/'INSTALLATION_COMPLETE').touch)
            staged_exe=staging/exe.relative_to(folder)
            if not _chrome_io(event,browser_valid,staged_exe,event):
                raise cloud.Stopped('专用 Chrome 文件校验失败 · 请检查安全软件记录后重新修复')
            _slim_browser(staged_exe,event)
            check_stop(event)
            print('  阶段   正在安装已校验的浏览器文件',flush=True)
            # Publish only the verified build. Keep a damaged install intact
            # until then, and restore its name if the final move fails.
            backup=None
            stage='备份旧文件'
            if folder.exists():
                backup=_chrome_io(event,folder.rename,folder.with_name('incomplete-'+str(time.time_ns())))
            stage='安装文件'
            try:
                check_stop(event)
                _chrome_io(event,staging.rename,folder)
            except (OSError,cloud.Stopped):
                if backup is not None:
                    try:
                        backup.rename(folder)
                    except OSError as exc:
                        raise cloud.Stopped(_install_error('还原旧版',exc)) from exc
                raise
        if (previous or backup) and not _chrome_io(event,browser_valid,exe,event):
            raise cloud.Stopped('迁移后校验失败，原浏览器已保留，请查看安全软件记录后重试')
        if backup:
            # Only this repair's backup, and only a recognized Chrome build.
            # An unrelated file, even one with a known name, must survive.
            marker=backup/'INSTALLATION_COMPLETE'
            with suppress(OSError):
                if _plain(marker) and marker.is_file() and marker.stat().st_size==0:
                    _retire_browser(backup/exe.relative_to(folder))
        return exe,previous
    except zipfile.BadZipFile as exc:
        raise cloud.Stopped('专用 Chrome 解压失败 · 安装包读取异常，请重新检查') from exc
    except OSError as exc:
        raise cloud.Stopped(_install_error(stage,exc)) from exc


def prepare_chrome(pw,event):
    from PySide6.QtCore import QLockFile,QSettings
    check_stop(event)
    exe=Path(pw.chromium.executable_path)
    if exe!=cloud.BROWSERS/CHROME_EXE:
        raise cloud.Stopped('浏览器组件版本不匹配，请使用完整的程序包')
    # The desktop may spawn another worker while a different copy is updating.
    lock=QLockFile(str(HOME/'browser-install.lock'))
    lock.setStaleLockTime(0)
    while not lock.tryLock(250):
        check_stop(event)
        if lock.error()!=QLockFile.LockFailedError:
            raise cloud.Stopped('无法锁定专用浏览器安装目录，请检查本机用户目录的写入权限')
    try:
        ini=HOME/'desktop.ini'
        if not _plain(ini):
            raise cloud.Stopped('助手设置文件指向其他位置，未迁移浏览器')
        settings=QSettings(str(ini),QSettings.IniFormat)
        selected,previous=_install_chrome(exe,event,settings)
        # Pin the chosen image before releasing the install lock. Windows
        # denies deletion until this worker finishes or hands the image back.
        if hasattr(event,'chrome_guard'):
            if event.chrome_guard:
                event.chrome_guard.close()
            event.chrome_guard=selected.open('rb')
        if selected!=exe:
            return selected
        if settings.value('browserRoot')!=str(cloud.BROWSERS):
            settings.setValue('browserRoot',str(cloud.BROWSERS))
            settings.sync()
        if previous and settings.status()==QSettings.NoError:
            with suppress(OSError):
                _retire_browser(previous)
        return selected
    finally:
        lock.unlock()


def diagnose(event):
    from wwduel.advisor import Advisor, PolicyUnavailable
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
    solver=Advisor()
    try:
        solver.start(event)
    except PolicyUnavailable as error:
        check_stop(event)
        checked('policy',f'常规重投可用（{error}）')
    else:
        checked('policy',solver.status)
    finally:
        solver.close()
    check_stop(event)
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
        print('  阶段   正在测试专用 Chrome 和视频解码',flush=True)
        test=pw.chromium.launch(executable_path=exe,headless=True,chromium_sandbox=True,timeout=30000)
        try:
            page=test.new_page(viewport=cloud.VIEWPORT)
            if not page.evaluate('''() => innerWidth===1920 && innerHeight===1080 &&
                    RTCRtpReceiver.getCapabilities('video').codecs.some(c=>c.mimeType==='video/H264')'''):
                raise cloud.Stopped('专用浏览器未通过画面和视频解码检查')
        finally:
            test.close()
        checked('browser','专用 Chrome 与视频解码可用')


def _command(event,command):
    if command in (b'walk.manual',b'walk.auto'):
        cloud.set_auto_walk(event,command==b'walk.auto')
    elif command in (b'background.on',b'background.off'):
        with event.lock:
            if not event.is_set():
                event.background=command==b'background.on'
    elif command==b'swap':
        cloud.handle_f9(event)
    elif command==b'resume':
        cloud.resume_paused(event)
    elif command==b'stop':
        event.set()
    elif command.startswith(b'start '):
        fields=command.split()
        if (len(fields) not in (4,5) or fields[1] not in (b'fast',b'all',b'caps')
                or len(fields)==5 and fields[4] not in (b'0',b'1')
                or fields[2] not in (b'0',b'1') or not fields[3].isdigit()
                or len(fields[3])>2 or not 1<=int(fields[3])<=96):
            return False
        event.request_start(fields[1].decode('ascii'),fields[2]==b'1',int(fields[3]),
                            background=len(fields)==5 and fields[4]==b'1')
    else:
        return False
    return True


def _watch(event):
    try:
        # Never hold Python's buffered stdin lock while exiting. A stop
        # ends the task, not the pipe that belongs to this window.
        pending=b''
        while not event.shutdown.is_set():
            chunk=os.read(sys.stdin.fileno(),64)
            if not chunk:
                return
            pending+=chunk
            while b'\n' in pending:
                line,pending=pending.split(b'\n',1)
                if not _command(event,line.strip()):
                    return
            if len(pending)>32:
                return
    except OSError:
        pass
    finally:
        with event.lock:
            event.detached=True
            event.set()


def main():
    mode=sys.argv[1] if len(sys.argv)==2 else ''
    if mode not in (*cloud.GOALS,'check','diagnose'):
        return 2
    HOME.mkdir(parents=True,exist_ok=True)
    os.chdir(HOME)
    logging.disable(logging.INFO)
    cloud.DESKTOP_HOME=HOME
    cloud.BROWSERS=browser_root()
    cloud.DRIVER=HOME/'playwright-1.65.2-cp312'
    for key in ('PLAYWRIGHT_NODEJS_PATH','PLAYWRIGHT_HOST_PLATFORM_OVERRIDE','NODE_OPTIONS'):
        os.environ.pop(key,None)
    cloud.check_install(ROOT)
    if not cloud.driver_available():
        raise cloud.Stopped('浏览器组件不完整，请重新打开完整程序包')
    pipe=os.environ.get('DUEL_WORKER_PIPE')=='1'
    event=cloud.TaskEvent(mode,os.environ.get('DUEL_AUTO_WALK')!='0',reusable=pipe and mode in cloud.GOALS)
    if event.reusable:
        from background import GameWindow
        event.window_factory=GameWindow
        event.background=os.environ.get('DUEL_BACKGROUND')=='1'
    if pipe:
        threading.Thread(target=_watch,args=(event,),daemon=True).start()
    event.chrome_guard=None
    try:
        if mode in ('check','diagnose'):
            diagnose(event)
            return 0
        remaining=os.environ.get('DUEL_REMAINING_GAMES','96')
        if (not remaining.isascii() or not remaining.isdecimal() or len(remaining)>2
                or not 1<=int(remaining)<=96):
            raise cloud.Stopped('剩余对局预算无效，未打开云游戏')
        return cloud.run(ROOT,int(remaining),False,mode,False,reconnect=True,stop_event=event,
                         browser_installer=prepare_chrome)
    finally:
        if event.chrome_guard:
            event.chrome_guard.close()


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
