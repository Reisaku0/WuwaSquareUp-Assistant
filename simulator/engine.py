"""Compile the live scoring rules and run offline battles via the installed .NET runtime."""
from collections import Counter
from observations import observed
from itertools import combinations_with_replacement
from pathlib import Path
import json
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ok_tasks"))
from wwduel.cube.engine import CoreBadgeArchetype as Core, ScoringEngine, RulesRepository
from wwduel.cube.engine.dp_solver import DpTableBank
from wwduel.cube.engine.models import TurnTrackers
from wwduel.cube.engine.scoring import PAIR_SCORE_RESONANCE, DANCE_STRAIGHT_SCORES, group_faces

DATA = json.loads((HERE / 'catalog.json').read_text('utf-8'))
MATCHES = DATA['matches']
RANKS = DATA['ranks']
rules = RulesRepository()
DICE = {d.id % 1000: d.name for d in rules.dice.values()}
ITEMS = {d.id % 1000: d.name for d in rules.badges.values()}
CORES = {i: rules.core_badges[80894000+i].name for i in range(1,8)}
BASE = (1,(1,1,1,1,33,35),(1,))
SECOND = (2,(1,1,9,33,35,38),(1,))
POLICIES = ('保守','均衡','激进','速结','追分','保留连击组合','稳健连击','抢先破段','保命反打','冲刺连击')
def build_names(build, lvl):
    c,d,b = build
    return dict(core=CORES[c],dice=[DICE[n] for n in d],items=[ITEMS[n] for n in b],level=lvl)

def packet():
    """Each subset is identified by six base-9 face counts, not by a die permutation."""
    eng=ScoringEngine(rules)
    bank=DpTableBank.get_default()
    assert bank.loaded and bank.score_step==25 and bank.score_cap==4000
    hands=[]
    profiles=[(Core.FATE,1,None)]+[(core,lv,None) for core in (Core.DEEP_ROCK,Core.RESONANCE,Core.DANCE)
                                  for lv in (1,2,3)]+[(Core.ELIXIR,1,face) for face in (2,3,4,6)]
    for p,(core,lvl,pip) in enumerate(profiles):
        for size in range(1,9):
            for b in combinations_with_replacement(range(1,7),size):
                row=eng.score_exact_subset(b,core_badge=core,core_badge_level=lvl,elixir_pip=pip,
                        turn_trackers=TurnTrackers(dance_l3_used=True))
                if row is None: continue
                score,labels=row
                # Split direct damage from the points that can be lost on a bust.
                trig=min(3,b.count(pip)) if pip else 0
                singles=sum(x.startswith('单') for x in labels)
                if core==Core.ELIXIR:
                    score-=75*trig
                flags=(any(x.startswith('顺子') for x in labels) | (any('个' in x for x in labels)<<1)
                       | (('三对' in labels)<<2) | ((singles==size)<<3)
                       | (any(x.startswith('顺子') and int(x[-1])-int(x[2])>=3 for x in labels)<<4))
                code=sum(9**(i-1) for i in b)
                pairbase=sum(PAIR_SCORE_RESONANCE[int(a[-1])] for a in labels if a.startswith('对子'))
                straightbase=sum(DANCE_STRAIGHT_SCORES[tuple(range(int(a[2]),int(a[-1])+1))]
                    if core==Core.DANCE else {5:(500 if a[2]=='1' else 750),6:1500}[int(a[-1])-int(a[2])+1]
                    for a in labels if a.startswith('顺子'))
                evenbase=straightbase
                for label in labels:
                    if label=="三对" and any(v%2==0 for v in b):evenbase+=1000
                    if '个' in label and int(label[-1])%2==0:
                        evenbase+=int(label[-1])*100*(2**(int(label[0])-3))
                    if label.startswith('对子') and int(label[-1])%2==0:
                        evenbase+=PAIR_SCORE_RESONANCE[int(label[-1])]
                hands.append([p,code,score,flags,labels.count("单1"),labels.count("单5"),
                            sum(a.startswith('对子') for a in labels),sum(a.startswith('灵药') for a in labels),
                            pairbase,straightbase,*group_faces(labels,b),evenbase])
    ev=[]
    for c,l,ep in profiles:
        ev.append(bank._R[bank.resolve_key(c,l)].tolist())
    return dict(hands=hands,ev=ev,weights=[[]]+[list(rules.dice[80893000+i].face_probs) for i in range(1,41)])

class Machine:
    def __init__(self, workers=6, *, home=HERE, shop=False):
        env=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT='1',POWERSHELL_UPDATECHECK='Off')
        script=home/'shop.ps1' if shop else home.parent/'ok_tasks/wwduel/numeric/run.ps1'
        self.proc=subprocess.Popen(['pwsh','-NoProfile','-NonInteractive','-File',str(script)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding='utf-8', env=env, cwd=home,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        info=self.call(dict(**packet(),threads=max(1,min(workers,12))))
        self.n=0
        if info!='ready': raise RuntimeError(info)
    def call(self,obj):
        self.proc.stdin.write(json.dumps(obj,ensure_ascii=True,separators=(',',':'))+'\n')
        self.proc.stdin.flush()
        line=self.proc.stdout.readline()
        if not line: raise RuntimeError("simulator exited")
        return json.loads(line)
    def run(self,jobs):
        if not jobs:return []
        result=self.call(jobs)
        if len(result)!=len(jobs): raise RuntimeError("incomplete batch")
        self.n+=sum(j['samples'] for j in jobs)
        return result
    def close(self):
        self.proc.stdin.close()
        if self.proc.wait(timeout=15): raise RuntimeError("simulator failed")
    def __enter__(self):return self
    def __exit__(self,*args): self.close()

def job(i,rank,build,policy,samples,seed,scenario=-1,**extra):
    m=MATCHES[i]
    r=RANKS[rank-1]
    core,dice,items=build
    if not 1<=rank<=8 or not 1<=core<=7 or not 0<=policy<len(POLICIES):raise ValueError('rank/build/policy')
    if len(dice)!=6 or any(q not in DICE or count>rules.dice[80893000+q].max_count for q,count in Counter(dice).items()):
        raise ValueError(build)
    if sum(rules.dice[80893000+q].is_red for q in dice)>1:raise ValueError('red die cap')
    if len(items)>r['slots'] or len(set(items))!=len(items) or not set(items)<=ITEMS.keys():raise ValueError(items)
    if scenario not in (-1,0,1,2) or type(samples)!=int or not 0<samples<=1000000:raise ValueError("scenario/samples")
    extra={**observed(m),**extra}
    return dict(id=m['id'],hp=m['hp'],weather=m['weather'],rank=m['rank'],maxHot=m['max_hot'],
                health=r['hp'],level=r['cap'],core=core,dice=dice,items=items,policy=policy,
                samples=samples,seed=seed,scenario=scenario,**extra)
