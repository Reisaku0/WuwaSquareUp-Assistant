"""Private local resume hints and optional, cropped offline diagnostics."""
import hashlib
import json
from pathlib import Path
import re
import time

from . import sense
from .travel import Paused


def identify(task,frame):
    """Read a UID only on the game HUD. Never save the original text or a HUD frame."""
    if not sense.hud(frame):
        return
    now=time.monotonic()
    if now<getattr(task,'_next_profile_check',0):
        return
    task._next_profile_check=now+1.0
    raw=sense.text(task,frame,(.77,.933,1.,1.),target_height=1440)
    match=re.search(r'UID([0-9]{7,12})(?![0-9])', raw, re.I)
    if not match:
        task._candidate_profile=''
        return
    code=hashlib.sha256(('wwduel/4/cn/'+match[1]).encode('ascii')).hexdigest()[:24]
    if task.duel_profile and task.duel_profile!=code:
        raise Paused('角色标识已变更，已停止，未复用其他角色数据')
    if getattr(task,'_candidate_profile','')==code:
        task.duel_profile=code
        task._next_profile_check=now+20
    else:
        task._candidate_profile=code
        task._next_profile_check=now+.10


def restore(task,goal):
    key=task.duel_profile
    saved=task.config.get('_duel_runs')
    old=saved.get(key) if key and isinstance(saved,dict) else None
    if (isinstance(old,dict) and old.get('version')==1 and old.get('goal')==goal
            and old.get('phase')!='已核实领取'):
        return old
    return {}


def checkpoint(task,run,view,phase,step):
    """The next invocation still consults the game. A click is never a win."""
    key=task.duel_profile
    if not key:
        return
    old=task.config.get('_duel_runs')
    saved=dict(old) if isinstance(old,dict) else {}
    saved[key]={'version':1, 'goal':run.goal, 'phase':phase, 'six':run.six,
                'rank':view.level, 'last':step.key if step else '',
                'losses':run.losses.get(step.key,0) if step else 0,
                'done':['/'.join(p) for p in sorted(view.done)]}
    task.config['_duel_runs']=saved


# The frames are black outside the necessary, named regions. No raw OCR dumps,
# desktop, world/HUD, browser chrome, account details or input-field captures.
REGIONS={
    'map':((.005,.015,.285,.89),(.68,.13,.97,.215)),
    'detail':((.005,.02,.21,.104),(.028,.415,.90,.72),(.24,.72,.87,.96)),
    'board':((.14,.035,.85,.87),(.63,.85,.97,.942)),
    'tasks':((.005,.015,.988,.963),),
    'rewards':((.005,.015,.988,.963),),
}


class Trace:
    def __init__(self,folder=None):
        from datetime import datetime
        root=folder or Path(__file__).resolve().parents[2]/'.cache'/'duel-replay'
        self.folder=Path(root)/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        self.folder.mkdir(parents=True,exist_ok=False)
        self.start=time.monotonic()
        self.count=0
        self.frames=0
        self.saved={}

    def log(self,event,**fields):
        if self.count>=12000:
            return
        row=dict(t=round(time.monotonic()-self.start,3),event=event,**fields)
        with (self.folder/'events.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')
        self.count+=1

    def frame(self,scene,image):
        import cv2
        import numpy as np
        if scene not in REGIONS or image is None or self.frames>=160 or sense.hud(image):
            return
        # Avoid exhausting the capture budget on repeated scans of the same menu.
        ceiling={'map':28,'board':42,'detail':42,'tasks':24,'rewards':24}
        if self.saved.get(scene,0)>=ceiling[scene]:
            return
        h,w=image.shape[:2]
        masked=np.zeros((h,w,3),np.uint8)
        for left,top,right,bottom in REGIONS[scene]:
            y,x=slice(round(top*h),round(bottom*h)),slice(round(left*w),round(right*w))
            masked[y,x]=image[y,x,:3]
        masked[round(.92*h):,round(.73*w):]=0
        ok,buf=cv2.imencode('.png',masked)
        if ok:
            self.frames+=1
            self.saved[scene]=self.saved.get(scene,0)+1
            filename=f'{self.frames:03}-{scene}.png'
            (self.folder/filename).write_bytes(buf.tobytes())
            self.log('frame',scene=scene,file=filename)


def trace(task,event,**fields):
    recorder=getattr(task,'duel_trace',None)
    if recorder is None:
        return
    try:
        if event=='frame':
            recorder.frame(**fields)
        else:
            recorder.log(event,**fields)
    except OSError:
        task.duel_trace=None
        task.info_set('诊断','无法写入本地记录，已停止记录')
