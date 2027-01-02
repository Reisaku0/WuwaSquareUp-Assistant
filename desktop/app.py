"""Qt desktop shell. Game input stays in a separate, cancellable child process."""
import ctypes
import hashlib
import json
import os
import platform
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import deque
from datetime import datetime
from queue import Empty,Queue
from threading import Lock,Thread

from PySide6.QtCore import QEvent,QObject,QTimer,QUrl,Qt,Signal,Slot,QSettings
from PySide6.QtGui import QColor,QDesktopServices,QIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineSettings
from PySide6.QtWidgets import QApplication,QFileDialog,QMainWindow,QMenu,QMessageBox,QSystemTrayIcon

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
UI=HERE/'ui/index.html'
PANEL=HERE/'ui/panel.html'
HOME=Path(os.environ['LOCALAPPDATA'])/'WuwaBlockDuel'
LOGDIR=HOME/'logs'
APP_NAME='掷个大的！'
VERSION='v1.2.13'
GOALS={'fast':'拿满奖励','all':'全部收集','caps':'收瓶盖'}
FINISHED={'fast':'奖励都领完了','all':'全部打完了','caps':'瓶盖收完了'}
RETAINED={'@retained world':'已回到大世界，请自行关闭云游戏。',
          '@retained page':'奖励已领，未确认回到大世界。云游戏窗口已保留。',
          '@retained stopped':'已交还操作，请自行关闭云游戏。',
          '@retained failed':'已停止操作，云游戏窗口已保留。'}
PROBES=['core','policy','vision','browser']
GAME={'对手','开局','特殊效果','当前决策','战况','首胜进度','徽记进度','地图识别','推荐','打法','配装','策略来源','追踪','带路','复盘','秘藏','胜场','负场','进度','重试','剩余任务','大厅','对话','领奖','路线','建议对手','当前桌','瓶盖进度','收藏提示'}
REDIRECT={'author':'https://space.bilibili.com/180610935','okww':'https://github.com/ok-oldking/ok-wuthering-waves','okscript':'https://github.com/ok-oldking/ok-script',
          'cube':'https://github.com/Ryshcyn/ok-cube-duel','setup':'https://github.com/ok-oldking/ok-wuthering-waves/pull/1977'}
LINKS={'license':HERE/'notices/THIRD_PARTY_NOTICES.txt','source':ROOT/'source.zip'}
LOCAL_PY=ROOT/'engine/python/python.exe'


def notify_launcher(name):
    """A second instance or failed GUI startup must never consume the installer."""
    if not re.fullmatch(r'Local\\WuwaBlockDuel\.Ready\.[0-9a-fA-F]{32}',name):
        return
    kernel=ctypes.WinDLL('kernel32')
    kernel.OpenEventW.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_wchar_p]
    kernel.OpenEventW.restype=ctypes.c_void_p
    kernel.SetEvent.argtypes=kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    event=kernel.OpenEventW(0x0002,False,name)
    if event:
        try:
            kernel.SetEvent(event)
        finally:
            kernel.CloseHandle(event)


def scrub(text):
    text=re.sub(r'\x1b\[[0-9;]*m','',str(text))
    text=re.sub(r'[\x00-\x1f\x7f]+',' ',text)
    # Hide the rest of the line as names, paths and cookies can contain spaces.
    text=re.sub(r'(?i)(?:[a-z][\w+.-]{0,15}://|www\.|[a-z]:[\\/]|\\\\|(?:^|\s)(?:\.{0,2}/|\.{1,2}\\)\w|[?&][\w.-]+=|'
                r'昵称|用户名|角色名|玩家名|游戏名|(?:游戏|玩家|角色|用户)\s*(?:编号|ID)|[账帐][号户]|特征码|'
                r'手机号|密码|验证码|uid|user[ _-]?(?:id|name)|nickname|'
                r'account|game[ _-]?id|cookie|token|password|authorization).*','[已隐去]',text)
    return re.sub(r'\d{7,}|[\w.+-]+@[\w.-]+','[已隐去]',text).strip()[:400]


def frame_stats(payload):
    """Only counters and the two known labels may cross into the diagnostic log."""
    if len(payload)>1024:
        return
    try:
        values=json.loads(payload)
    except (ValueError,RecursionError):
        return
    if (not isinstance(values,dict) or values.get('renderer') not in ('video','canvas','none')
            or values.get('event') not in ('sample','end','error','fallback')):
        return
    stats={'event':values['event'],'renderer':values['renderer']}
    for key in ('width','height','scale','zoom','direct','empty','dialog','error','stream','raf','screenshot','fit','front'):
        value=values.get(key)
        # Exclude identifiers just as scrub() does for ordinary log lines.
        if type(value) in (int,float) and 0<=value<1_000_000:
            stats[key]=value
    return json.dumps(stats,separators=(',',':'))


class DiagnosticLog:
    """An export contains one task, even when several tasks share a worker and a .log."""
    def __init__(self):
        self.data=tempfile.SpooledTemporaryFile(max_size=65536,dir=LOGDIR)
        self.lock=Lock()
        self.end=0
        self.failed=False
        self.tail=deque(maxlen=250)

    def append(self,line):
        self.tail.append((self.end,line))
        if not self.failed:
            try:
                with self.lock:
                    self.data.seek(self.end)
                    self.end+=self.data.write(line)
            except (OSError,ValueError):
                self.failed=True

    def snapshot(self):
        # Capture the boundary on the GUI thread. The writer can compress this
        # snapshot while the same task continues or another one replaces it.
        end,failed,tail=self.end,self.failed,tuple(self.tail)
        def chunks():
            pos=0
            while pos<end:
                try:
                    with self.lock:
                        self.data.seek(pos)
                        part=self.data.read(min(end-pos,65536))
                except (OSError,ValueError):
                    break
                if not part:
                    break
                pos+=len(part)
                yield part
            if failed or pos<end:
                yield '\n提示 临时日志不可用，部分记录可能缺失。\n'.encode()
                for offset,line in tail:
                    if offset>=pos:
                        yield line
        return chunks()


def write_report(target,meta,chunks):
    if target.suffix.lower()!='.zip':
        raise ValueError('invalid target')
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as report:
        report.writestr('diagnosis.json',json.dumps(meta,ensure_ascii=False,indent=2))
        with report.open('events.log','w') as out:
            for chunk in chunks:
                out.write(chunk)


def recording_record(settings,mode):
    """Consume the explicit log chain for a single recorded build switch."""
    empty=(0,0,None)
    chain=settings.value('recordingLogs','')
    if not chain:
        return empty
    settings.setValue('recordingLogs','')
    settings.sync()
    if not isinstance(chain,str):
        return empty
    names=chain.split('|')
    if (names!=sorted(set(names)) or len(names)>96
            or any(not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[0-9]{6}\.log',n) for n in names)):
        return empty
    wins=defeats=0
    started=None
    try:
        if not 0<=time.time()-(LOGDIR/names[-1]).stat().st_mtime<=1800:
            return empty
        for name in names:
            routes=0
            with (LOGDIR/name).open(encoding='utf-8-sig') as log:
                for line in log:
                    parts=line.rstrip().split('  ',2)
                    if len(parts)!=3:
                        continue
                    clock,tag,text=parts
                    if tag=='路线' and text.startswith('开始 · '):
                        routes+=1
                        if routes!=1 or text!='开始 · '+GOALS[mode]:
                            return empty
                        if started is None:
                            started=int(datetime.strptime(name[:8]+clock,'%Y%m%d%H:%M:%S').timestamp()*1000)
                    elif routes and text.isdigit():
                        # Values are cumulative, each result is emitted once.
                        wins+=tag=='胜场'
                        defeats+=tag=='负场'
            if not routes:
                return empty
    except (OSError,ValueError,OverflowError):
        return empty
    return wins,defeats,started


class LocalPage(QWebEnginePage):
    def __init__(self,parent,document=UI):
        super().__init__(parent)
        self.document=document
        self.setBackgroundColor(QColor('#15100e'))

    def acceptNavigationRequest(self,url,kind,main):
        return main and url.isLocalFile() and Path(url.toLocalFile()).resolve()==self.document


class PanelBridge(QObject):
    """Window controls, travel mode and an explicit resume command."""
    message=Signal(str)
    control=Signal(str)

    def __init__(self,window):
        super().__init__(window)
        self.win=window
        self.ready=False
        self.backlog=[]

    def post(self,**values):
        data=json.dumps(values,ensure_ascii=False)
        if self.ready:
            self.message.emit(data)
        else:
            self.backlog.append(data)

    @Slot(str)
    def action(self,name):
        if name=='ready':
            self.ready=True
            for data in self.backlog:
                self.message.emit(data)
            self.backlog.clear()
        elif name=='hide':
            self.win.collapse()
        elif name in ('resume','swap'):
            self.control.emit(name)
        elif name=='pin':
            self.win.pinned=not self.win.pinned
            self.win.setWindowFlag(Qt.WindowStaysOnTopHint,self.win.pinned)
            self.win.show()
            self.post(pinned=self.win.pinned)
        elif name=='move':
            self.win.windowHandle().startSystemMove()
        elif name=='resize':
            self.win.windowHandle().startSystemResize(Qt.RightEdge|Qt.BottomEdge)


class LivePanel(QMainWindow):
    def __init__(self,main,settings):
        super().__init__()
        self.settings=settings
        self.setWindowTitle('实时战报 · '+APP_NAME)
        self.setWindowIcon(QIcon(str(HERE/'icon.ico')))
        self.setWindowFlags(Qt.Window|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.pinned=True
        self.setMinimumSize(328,484)
        bounds=QApplication.primaryScreen().availableGeometry()
        self.resize(min(406,max(344,bounds.width()//5)),min(844,bounds.height()-52))
        self.move(bounds.right()-self.width()-16,bounds.center().y()-self.height()//2)
        self.view=QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.setCentralWidget(self.view)
        self.page=LocalPage(self.view,PANEL)
        self.view.setPage(self.page)
        self.page.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls,False)
        self.channel=QWebChannel(self)
        self.bridge=PanelBridge(self)
        self.channel.registerObject('panel',self.bridge)
        self.page.setWebChannel(self.channel)
        self.page.load(QUrl.fromLocalFile(str(PANEL)))
        self.menu=QMenu(self)
        self.menu.addAction('显示战报',self.restore)
        self.menu.addAction('打开主窗口',main.bring_up)
        self.tray=QSystemTrayIcon(self.windowIcon(),self)
        self.tray.setToolTip(APP_NAME+' · 点一下显示或收起战报')
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.toggle)
        self.tray.messageClicked.connect(self.restore)

    def begin(self,goal,started=None):
        self.bridge.post(reset=True,goal=goal,started=started or int(time.time()*1000),
                         pinned=self.pinned,mode='running')
        self.tray.show()
        self.show()

    def collapse(self):
        self.hide()
        # Windows 默认把新图标收进任务栏的小箭头里，第一次告诉玩家去哪找。
        if not self.settings.value('tray_told',False,bool):
            self.settings.setValue('tray_told',True)
            self.alert('战报收在这里了','点一下这个图标就回来，任务照常运行。')

    def restore(self):
        self.setWindowState(self.windowState()&~Qt.WindowMinimized)
        self.show()
        self.raise_()

    def toggle(self,reason):
        if reason==QSystemTrayIcon.Trigger:
            self.collapse() if self.isVisible() and not self.isMinimized() else self.restore()

    def alert(self,title,text,*,important=False):
        if important or not self.isVisible():
            self.tray.showMessage(title,text,self.windowIcon(),8000)
        if important:
            QApplication.alert(self,8000)


class Engine(QObject):
    message=Signal(str)
    exported=Signal(str)

    def __init__(self,window):
        super().__init__(window)
        try:
            LOGDIR.mkdir(parents=True,exist_ok=True)
        except OSError:
            pass  # Keep the in-memory tail available when the log folder is read-only.
        self.win=window
        self.queue=Queue()
        self.history=deque(maxlen=250)
        self.events=DiagnosticLog()
        self.completed_meta=None
        self.exporting=False
        self.exported.connect(self.on_exported)
        self.pending=[]
        self.panel=None
        self.file=LOGDIR/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.log')
        self.ready_event=os.environ.pop('WUWA_DUEL_READY','')
        self.settings=QSettings(str(HOME/'desktop.ini'),QSettings.IniFormat)
        self.launcher=Path(os.environ.get('WUWA_DUEL_LAUNCHER',''))
        if self.launcher.is_absolute() and self.launcher.is_file():
            folder=str(self.launcher.parent)
            key=hashlib.sha256(folder.casefold().encode('utf8')).hexdigest()[:12]
            self.settings.setValue('installations/'+key,folder.encode('utf8').hex())
            self.settings.sync()
        choice=self.settings.value('route','fast')
        if choice=='clear':
            choice='all'
            self.settings.setValue('route',choice)
        self.state=dict(mode='checking',goal=choice if choice in GOALS else 'fast',
                        autoWalk=self.settings.value('autoWalk',choice!='table',bool),estimates={},freeMinutes=None,
                        background=self.settings.value('background',False,bool),backgroundActive=False,
                        checks={},wins=0,defeats=0,hint='载入任务与识别组件',percent=-1,phase='')
        self.awake=False
        self.walk_now=self.state['autoWalk']
        self.reusing=False
        self.shop=''
        self.notified=set()
        QApplication.instance().aboutToQuit.connect(self.release_sleep)
        self.proc=None
        self.retained=None
        self.current=''
        self.closed=False
        self.bound=False
        storage=os.environ.pop('WUWA_DUEL_COMPACT','')
        if storage:
            self.note('安装',storage)
        self.verified=False
        self.stopping=False
        self.issue=''
        self.retry_at=0.
        self.crashes=self.win_offset=self.defeat_offset=self.game_count=0
        self.remaining=96
        self.timer=QTimer(self)
        self.timer.setInterval(130)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def prevent_sleep(self):
        # Thread-local Windows request. Do not alter the power plan or keep the display lit.
        if not self.awake:
            self.awake=bool(ctypes.windll.kernel32.SetThreadExecutionState(0x80000001))
            if not self.awake:
                self.note('提示','无法阻止系统自动睡眠，请检查电源设置','warn')

    def release_sleep(self):
        if self.awake:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            self.awake=False

    def send(self,**kwargs):
        if self.bound:
            self.message.emit(json.dumps(kwargs,ensure_ascii=False))

    def note(self,tag,text,kind='normal'):
        row=dict(time=time.strftime('%H:%M:%S'),tag=tag,text=scrub(text),kind=kind)
        self.pending.append(row)
        self.history.append(row)
        self.record(row['time'],tag,row['text'])

    def record(self,clock,tag,text):
        if self.completed_meta is None:
            self.events.append(f'{clock} {tag} {text}\n'.encode('utf-8','replace'))
        try:
            with self.file.open('a',encoding='utf-8') as fp:
                fp.write(f'{clock}  {tag}  {text}\n')
        except (OSError,UnicodeError):
            self.send(toast='日志目录写入失败，当前记录仅保留在窗口中。')

    def flush(self):
        self.state['walkNow']=self.walk_now if self.current in GOALS else self.state['autoWalk']
        self.send(state=self.state,logs=self.pending)
        if self.panel and self.state['mode'] not in ('checking','ready','broken'):
            self.panel.bridge.post(mode=self.state['mode'],logs=self.pending,retained=self.state.get('retained'),
                                   autoWalk=self.walk_now,resumable=self.state.get('resumable',False))
        self.pending=[]

    def export(self):
        if self.exporting:
            return
        filename=APP_NAME+'-诊断-'+time.strftime('%Y%m%d-%H%M%S')+'.zip'
        path,_=QFileDialog.getSaveFileName(self.win,'导出诊断包',str(LOGDIR/filename),'ZIP 文件 (*.zip)')
        if not path:
            return
        meta,chunks=self.report_meta(),self.events.snapshot()
        def save():
            try:
                write_report(Path(path),meta,chunks)
                result='诊断包存好了。'
            except (OSError,ValueError,zipfile.LargeZipFile):
                result='保存失败，请换一个可写位置。'
            self.exported.emit(result)
        self.exporting=True
        try:
            Thread(target=save).start()
        except RuntimeError:
            self.on_exported('暂时无法导出诊断包，请稍后再试。')

    @Slot(str)
    def on_exported(self,result):
        self.exporting=False
        self.send(toast=result)

    def report_meta(self):
        return self.completed_meta or {
            'version':VERSION,'os':platform.win32_ver()[1],'python':platform.python_version(),
            'route':self.state['goal'],'mode':self.state['mode'],
            'checks':{k:scrub(v) for k,v in self.state['checks'].items() if k in PROBES}}

    def report(self,target):
        write_report(target,self.report_meta(),self.events.snapshot())

    def uninstall(self):
        if self.proc or self.retry_at or (self.retained and self.retained.poll() is None):
            self.send(toast='先关掉助手和它的浏览器，再来一次。')
            return
        try:
            script=self.launcher.with_name('卸载.cmd')
            # Never run an arbitrary same-name batch file from a download folder.
            with zipfile.ZipFile(ROOT/'source.zip') as source:
                content=source.read('WuwaBlockDuel/卸载.cmd')
            if (not self.launcher.is_absolute() or script.is_symlink() or script.is_junction()
                    or script.stat().st_size!=len(content) or script.read_bytes()!=content):
                raise ValueError()
            self.settings.sync()
            cmd=Path(os.environ['SystemRoot'])/'System32/cmd.exe'
            subprocess.Popen([str(cmd),'/d','/v:off','/c',r'.\卸载.cmd','--confirmed',str(os.getpid())],
                             cwd=script.parent,creationflags=subprocess.CREATE_NEW_CONSOLE)
        except (OSError,ValueError,KeyError,zipfile.BadZipFile):
            self.send(toast='找不到配套的卸载文件。请重新解压完整压缩包。')
            return
        self.win.close()

    def alert_once(self,title,text):
        if title not in self.notified:
            self.notified.add(title)
            self.panel.alert(title,text,important=True)

    def pause_notice(self,reason):
        # One copy of the player-facing language for both panels and the tray.
        if not self.panel:
            return
        panel=self.panel
        detail=reason.removeprefix('已暂停 · ')
        if detail.startswith('先做完任务「方块对决·命运博弈」'):
            panel.alert('先做完任务「方块对决·命运博弈」','跟曼弗雷德学完进阶规则，再点开始',important=True)
            return
        if detail.startswith('核对进度已 3 分钟无进展 · '):
            panel.alert('核对进度已 3 分钟无进展',detail.partition(' · ')[2]+'。回到大世界，再点「继续」。',important=True)
            return
        payload=json.dumps(reason)
        def show(msg):
            if self.panel is panel and (self.state.get('resumable') or self.state['mode']=='failed'):
                panel.alert('停下等你',msg or '看一下游戏画面，再点继续。',important=True)
        self.win.page.runJavaScript(
            "(()=>{const p=paused("+payload+");return p.action+'。'+p.full;})()",show)

    @Slot(str)
    def command(self,action):
        if action=='ready':
            self.bound=True
            self.send(state=self.state,version=VERSION,logs=list(self.history),maximized=self.win.isMaximized())
            if not self.current:
                self.launch('check')
            if self.ready_event and self.win.isVisible() and self.proc and self.proc.poll() is None:
                notify_launcher(self.ready_event)
                self.ready_event=''
        elif action.startswith('window.'):
            self.win.window_action(action[7:])
        elif action=='uninstall':
            self.uninstall()
        elif action=='export':
            self.export()
        elif action=='panel' and self.panel:
            self.panel.restore()
        elif action in LINKS:
            if not LINKS[action].exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(LINKS[action]))):
                self.send(toast='未能打开本地文件，请检查程序目录。')
        elif action in REDIRECT:
            QDesktopServices.openUrl(QUrl(REDIRECT[action]))
        elif action in ('stop','quit'):
            self.closed=action=='quit'
            self.stop()
        elif action=='diagnose' and not self.proc and not self.retry_at:
            self.launch('diagnose')
        elif action in ('walk.manual','walk.auto','background.on','background.off','resume','swap') and self.state['mode']!='stopping':
            if action in ('resume','swap') and (action=='resume')!=bool(self.state.get('resumable')):
                return
            if action=='background.on' and not self.state.get('walkNow',self.state['autoWalk']):
                return
            if self.current in GOALS and self.proc:
                try:
                    self.proc.stdin.write((action+'\n').encode('ascii'))
                    self.proc.stdin.flush()
                except (OSError,ValueError):
                    self.send(toast='没点上，再点一次。')
                    return
            if action in ('walk.auto','walk.manual'):
                self.set_walk(action=='walk.auto')
                self.flush()
            elif action in ('background.on','background.off'):
                self.state.pop('backgroundFallback',None)
                self.state['background']=action=='background.on'
                self.settings.setValue('background',self.state['background'])
                self.flush()
        elif action.startswith(('choose.','start.')) and action.split('.',1)[1] in GOALS and self.current not in GOALS:
            goal=action.split('.',1)[1]
            if goal!=self.state['goal'] and self.verified:
                self.state.update(mode='ready',phase='',hint='',wins=0,defeats=0)
                self.state.pop('retained',None)
            self.state['goal']=goal
            self.settings.setValue('route',goal)
            if action.startswith('choose.'):
                self.send(state=self.state)
            if action.startswith('start.') and not self.proc and self.verified:
                self.launch(goal)

    def set_walk(self,auto):
        self.settings.setValue('autoWalk',auto)
        self.state['autoWalk']=auto
        self.note('路线','已开启自动跑图' if auto else '自己跑图 · 助手先送你到附近，你走最后一段')

    def launch(self,mode):
        if self.proc or self.retry_at:
            return
        if self.retained and self.retained.poll() is not None:
            self.retained=None
        self.reusing=False
        self.shop=''
        self.notified.clear()
        self.walk_now=self.state['autoWalk']
        self.crashes=self.win_offset=self.defeat_offset=0
        self.remaining=96
        self.issue=''
        self.stopping=False
        self.current=mode
        self.state.pop('retained',None)
        self.state.update(percent=-1,phase='',resumable=False)
        if mode in GOALS:
            self.events=DiagnosticLog()
            self.completed_meta=None
            if self.panel is None:
                self.panel=LivePanel(self.win,self.settings)
                self.panel.bridge.control.connect(self.command)
            self.win_offset,self.defeat_offset,started=recording_record(self.settings,mode)
            self.panel.begin(mode,started)
            if started is not None:
                self.panel.bridge.post(logs=[dict(tag='胜场',text=str(self.win_offset)),
                                             dict(tag='负场',text=str(self.defeat_offset))])
            self.prevent_sleep()
            self.state.update(estimates={},freeMinutes=None,passDays=0)
            hint='打开专用浏览器并核对游戏进度'
            self.state.update(mode='running',wins=self.win_offset,defeats=self.defeat_offset,phase='正在启动',hint=hint)
            self.note('路线','开始 · '+GOALS[mode],'game')
        else:
            self.verified=False
            self.state.update(mode='checking',checks={},hint='校验本地依赖和任务数据')
            self.note('自检','正在检查任务、计算服务、识别和专用浏览器')
        self.flush()
        if mode in GOALS and self.retained:
            self.proc,self.retained=self.retained,None
            self.game_count=0
            self.reusing=True
            try:
                request=f"start {mode} {int(self.walk_now)} {self.remaining} {int(self.state['background'])}\n"
                self.proc.stdin.write(request.encode('ascii'))
                self.proc.stdin.flush()
                return
            except (OSError,ValueError):
                # Wait for that worker's exit receipt before starting a replacement.
                return
        self.spawn_worker(mode)

    def spawn_worker(self,mode):
        self.state.pop('backgroundFallback',None)
        self.game_count=0
        command=[str(LOCAL_PY),'-I','-B','-u','-X','utf8',str(HERE/'worker.py'),mode]
        env=dict(os.environ,DUEL_WORKER_PIPE='1',PYTHONUTF8='1',DUEL_AUTO_WALK=str(int(self.state['autoWalk'])),
                 DUEL_BACKGROUND=str(int(self.state['background'])),DUEL_REMAINING_GAMES=str(self.remaining))
        try:
            self.proc=subprocess.Popen(command,cwd=HOME,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            self.issue='内置运行环境不可用，请关闭窗口并重新打开程序以修复。'
            self.finish(1)
            return
        def read(p):
            try:
                with p.stdout:
                    for raw in p.stdout:
                        self.queue.put((p,raw.decode('utf8','replace').strip()))
            finally:
                self.queue.put((p,p.wait()))
        Thread(target=read,args=(self.proc,),daemon=True).start()

    def stop(self):
        if self.retry_at:
            self.retry_at=0.
            self.stopping=True
            self.finish(1)
            return
        if not self.proc:
            if self.closed:
                self.win.close()
            return
        if self.stopping:
            return
        self.stopping=True
        self.state.update(mode='stopping',hint='正在松开按键')
        self.note('控制','已请求停止')
        self.flush()
        try:
            self.proc.stdin.write(b'stop\n')
            self.proc.stdin.flush()
        except (OSError,ValueError):
            pass

    def parse(self,line):
        if not line:
            return
        if line.startswith('@frames '):
            if self.current in GOALS and not self.reusing:
                stats=frame_stats(line[8:])
                if stats:
                    self.record(time.strftime('%H:%M:%S'),'@frames',stats)
            return
        if line=='@reused':
            self.reusing=False
            self.note('阶段','沿用已打开的云游戏')
            return
        if line.startswith('@storage '):
            self.note('安装',line[9:])
            return
        if line=='@background fallback':
            self.state.update(backgroundFallback=True,backgroundActive=False)
            return
        if line in ('@background on','@background off'):
            self.state.pop('backgroundFallback',None)
            self.state['backgroundActive']=line=='@background on'
            self.note('窗口','云鸣潮已在后台运行' if self.state['backgroundActive'] else '已显示云鸣潮窗口')
            return
        if line in ('@renderer canvas','@renderer video'):
            self.note('画面','画布模式（Canvas）' if line=='@renderer canvas' else '视频模式（Video）')
            return
        if line in ('@walk auto','@walk manual'):
            if self.current in GOALS and not self.stopping:
                self.walk_now=line=='@walk auto'
            return
        if line.startswith('@estimates '):
            data=json.loads(line[11:])
            if self.current in GOALS and set(data)==set(GOALS):
                self.state['estimates']=data
            return
        if line.startswith('@minutes '):
            minutes=line[9:]
            self.state['freeMinutes']=int(minutes) if minutes.isdecimal() else None
            return
        if line.startswith('@passdays '):
            days=line[10:]
            self.state['passDays']=int(days) if days.isdecimal() else 0
            return
        if line.startswith('@used '):
            used=line[6:]
            if used.isdecimal() and self.game_count<=int(used)<=self.remaining:
                self.game_count=int(used)
            else:
                self.game_count=self.remaining
                self.note('异常','本次局数记录异常，已关闭崩溃重启','warn')
            return
        if line.startswith('@check '):
            key,value=json.loads(line[7:])
            if key in PROBES:
                value=scrub(value)
                self.state['checks'][key]=value
                self.state.update(hint={'core':'正在启动本地计算服务','policy':'正在测试文字识别',
                    'vision':'正在校验专用 Chrome','browser':'环境检查完成'}[key],percent=-1)
                self.note('自检',value)
            return
        if self.current not in GOALS:
            match=re.search(r'\|\s*(\d{1,3})% of Chrome(?: · (.+))?',line)
            if match:
                pct=min(100,int(match[1]))
                self.state.update(hint=match[2] or '正在下载专用 Chrome',percent=pct)
                return
        row=re.fullmatch(r'([\u4e00-\u9fff]{2,6})\s{2,}(.+)',line)
        if not row:
            return
        tag,text=row.groups()
        if tag=='控制':
            self.stopping=True
            return
        if tag not in GAME|{'阶段','提示','异常'}:
            return
        if tag=='进度' and (self.win_offset or self.defeat_offset):
            text=re.sub(r'本次第 (\d+) 局',lambda m:f'本次第 {int(m[1])+self.win_offset+self.defeat_offset} 局',text)
        if tag in ('胜场','负场') and text.isdigit():
            text=str((self.win_offset if tag=='胜场' else self.defeat_offset)+int(text))
            self.crashes=0
            self.state['wins' if tag=='胜场' else 'defeats']=int(text)
        text=scrub(text)
        issue=tag=='异常' or any(w in text for w in ('暂停','超时','未能','无法','失败','错误','损坏','未操作','未确认','不完整'))
        if issue or tag=='提示':
            self.issue=text
        self.note(tag,text,'warn' if issue else 'game' if tag in GAME else 'normal')
        if self.stopping:
            return
        if tag=='收藏提示':
            self.shop=text
            return
        if tag=='阶段' and self.current not in GOALS:
            self.state.update(hint=text,percent=-1)
        elif tag=='阶段' and text.startswith('先关掉云鸣潮的弹窗'):
            title,_,hint=text.partition(' · ')
            self.state.update(phase=title,hint=hint)
            self.alert_once(title,hint)
        elif tag=='阶段' and text.startswith('请确认免费时长'):
            self.state.update(phase='没读到免费时长',hint=text)
            self.alert_once('没读到免费时长','还有时长，就在云鸣潮里点「进入游戏」，后面助手接着来。')
        elif tag=='阶段' and text.startswith('请自行选择排队队列'):
            self.state.update(phase='选一个排队队列',hint=text)
            self.alert_once('选一个排队队列','在云鸣潮里选，选完自动继续。')
        elif tag=='提示' and '时长可能不足' in text:
            self.alert_once('免费时长可能不够','用完了助手会停下，不会替你付费。')
        elif tag=='阶段' and text.startswith(('正在重新核对当前目标','原地复核牌桌')):
            self.state.update(phase='正在继续',hint=text,resumable=False)
        elif tag=='带路' and text.startswith(('挑战未响应','选择再战')):
            again=text.startswith('选择再战')
            self.state.update(phase='请选「再次挑战」' if again else '挑战键没响应',
                              hint='打开挑战详情后会自动接手。' if again else '请按 F 打开挑战，助手会自动接手。')
        elif tag=='阶段' and text.startswith('已松键并保留云游戏'):
            reason=text.split(' · ',3)[-1]
            self.issue=reason
            if not self.state.get('resumable') or self.state.get('hint')!=text:
                self.state.update(phase='停下等你',hint=text,resumable=True)
                self.pause_notice(reason)
        elif tag in ('阶段','提示','异常','进度','徽记进度','对手','追踪','开局','配装','复盘','秘藏','重试','地图识别'):
            self.state['hint']=text
            if self.current in GOALS:
                self.state['phase']='等待登录' if '请在专用 Chrome' in text else '运行中 · '+GOALS[self.current]
                if self.state['phase']=='等待登录':
                    self.alert_once('登录云鸣潮','登录好就自动开始。')

    def finish(self,code,retained=None):
        self.state['resumable']=False
        self.state.pop('backgroundFallback',None)
        self.state['backgroundActive']=False
        self.reusing=False
        if retained:
            self.retained=self.proc
            self.state['retained']=retained.split()[1]
            self.stopping=retained=='@retained stopped'
        if self.proc and not retained:
            self.proc.stdin.close()
        self.proc=None
        checking=self.current not in GOALS
        if not checking:
            # After handing the browser back the player can change accounts.
            self.state.update(freeMinutes=None,passDays=0)
        # A native DLL crash skips the Python recovery loop. Normal exits,
        # activation failures, cancellation and safety stops never retry here.
        if (not checking and not self.stopping and not self.closed
                and (code & 0xffffffff) in (0xc0000005,0xc0000374,0xc0000409,0xc00000fd)
                and self.game_count<self.remaining):
            self.remaining-=self.game_count
            self.win_offset=self.state['wins']
            self.defeat_offset=self.state['defeats']
            delay=(5,20,60,120)[min(self.crashes,3)]
            self.crashes+=1
            self.retry_at=time.monotonic()+delay
            hint=f'运行进程意外中断，{delay} 秒后重连并核对进度'
            self.state.update(hint=hint,phase='自动恢复')
            self.note('重试',hint,'warn')
            self.flush()
            return
        self.release_sleep()
        self.current=''
        s=self.state
        s['percent']=-1
        if self.stopping:
            self.stopping=False
            s.update(mode='stopped',hint=RETAINED.get(retained,'进度以游戏内记录为准，下次运行时会重新核对。'))
            self.note('控制','任务已停止')
        elif checking:
            self.verified=code==0 and len(s['checks'])==len(PROBES)
            if self.verified:
                s.update(mode='ready',hint='专用浏览器已就绪，开始后将自动核对进度。')
                fallback=s['checks']['policy'].startswith(('备用','常规'))
                self.note('自检','检查完成，已启用备用方案' if fallback else '所有检查均已通过')
            else:
                reason=self.issue or f'检查进程异常结束（{code}），请重新打开程序修复。'
                s.update(mode='broken',hint=reason)
                self.note('异常',reason,'warn')
        elif code==0:
            s.update(mode='complete',hint=self.shop if s['goal']=='all' else '')
            self.note('任务','已完成 · '+GOALS[s['goal']])
            self.panel.alert(FINISHED[s['goal']],'云游戏还开着，不玩了记得关。' if retained else '可以关掉助手了。')
        else:
            reason=self.issue or RETAINED.get(retained) or f'任务未完成（{code}），可在「遇到问题」里重新检查。'
            s.update(mode='failed',hint=reason)
            self.note('暂停',reason,'warn')
            self.pause_notice(reason)
        if not checking:
            self.completed_meta=self.report_meta()
        self.flush()
        if self.closed:
            self.win.close()

    def tick(self):
        if self.retry_at:
            if ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8000:
                self.stop()
            elif time.monotonic()>=self.retry_at:
                self.retry_at=0.
                self.state.update(hint='重新连接专用浏览器')
                self.flush()
                self.spawn_worker(self.current)
            return
        changed=False
        for _ in range(60):
            try:
                owner,row=self.queue.get_nowait()
            except Empty:
                break
            if owner is not self.proc:
                if owner is self.retained and isinstance(row,int):
                    self.retained=None
                    self.state.pop('retained',None)
                    changed=True
                continue
            if isinstance(row,int):
                if self.reusing and not self.stopping and not self.closed and row==0:
                    self.reusing=False
                    self.proc=None
                    self.spawn_worker(self.current)
                    return
                self.finish(row)
                return
            if self.current in GOALS and row in RETAINED:
                self.finish(1 if row=='@retained failed' else 0,row)
                return
            self.parse(row)
            if not row.startswith('@frames '):
                changed=True
        if changed:
            self.flush()


class Window(QMainWindow):
    EDGES={'n':Qt.TopEdge,'s':Qt.BottomEdge,'w':Qt.LeftEdge,'e':Qt.RightEdge,
           'nw':Qt.TopEdge|Qt.LeftEdge,'ne':Qt.TopEdge|Qt.RightEdge,
           'sw':Qt.BottomEdge|Qt.LeftEdge,'se':Qt.BottomEdge|Qt.RightEdge}

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.Window|Qt.FramelessWindowHint|Qt.WindowSystemMenuHint|
                            Qt.WindowMinMaxButtonsHint|Qt.WindowCloseButtonHint)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(HERE/'icon.ico')))
        screen=QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(820,540)
        self.resize(min(1100,screen.width()-50),min(842,screen.height()-58))
        self.move(screen.center()-self.rect().center())
        self.view=QWebEngineView(self)
        self.setCentralWidget(self.view)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.page=LocalPage(self.view)
        self.view.setPage(self.page)
        self.page.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls,False)
        self.channel=QWebChannel(self)
        self.engine=Engine(self)
        self.channel.registerObject('desktop',self.engine)
        self.page.setWebChannel(self.channel)
        self.page.load(QUrl.fromLocalFile(str(UI)))

    def window_action(self,action):
        if action=='close':
            self.close()  # Always go through closeEvent, including during a run.
        elif action=='minimize':
            self.showMinimized()
        elif action=='maximize':
            self.showNormal() if self.isMaximized() else self.showMaximized()
        elif action=='move':
            self.windowHandle().startSystemMove()
        elif action in self.EDGES and not self.isMaximized():
            self.windowHandle().startSystemResize(self.EDGES[action])

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.WindowStateChange and hasattr(self,'engine'):
            self.engine.send(maximized=self.isMaximized())

    def bring_up(self):
        self.setWindowState(self.windowState()&~Qt.WindowMinimized)
        self.show()
        self.activateWindow()

    def closeEvent(self,event):
        engine=self.engine
        if engine.proc or engine.retry_at:
            event.ignore()
            if engine.current in GOALS:
                engine.send(close=True)
            else:
                engine.closed=True
                engine.stop()
        else:
            if engine.retained and engine.retained.stdin:
                try:
                    engine.retained.stdin.close()
                except OSError:
                    pass
            if engine.panel:
                engine.panel.tray.hide()
                engine.panel.close()
            event.accept()


def main():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('WuwaBlockDuel.Desktop')
    app=QApplication(sys.argv)
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(QIcon(str(HERE/'icon.ico')))
    kernel=ctypes.windll.kernel32
    kernel.CreateMutexW.restype=ctypes.c_void_p
    mutex=kernel.CreateMutexW(None,False,'Local\\WuwaBlockDuel.Desktop')
    if mutex and kernel.GetLastError()==183:
        # The previous release may still own the shared single-instance mutex.
        find=ctypes.windll.user32.FindWindowW
        hwnd=find(None,APP_NAME) or find(None,'方块对决助手')
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd,9)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        return 0
    try:
        window=Window()
        window.show()
    except (OSError,RuntimeError) as exc:
        QMessageBox.critical(None,APP_NAME,'无法准备程序，请检查当前用户目录的可写权限。')
        return 1
    return app.exec()


if __name__=='__main__':
    sys.exit(main())
