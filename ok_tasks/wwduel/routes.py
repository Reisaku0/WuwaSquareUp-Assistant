"""Pure task planning. A route orders possible actions; it is never proof of completion."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path

from . import plan
from .rivals import ROSTER, BOSSES
from .wardrobe.loadout import Plan, LIMITS, CURIOS

FAST, CLEAR, ALL = '快速拿满奖励', '全图首胜', '全部任务完成'
# Use the same seven presets across all three goals. The five-emblem
# alternative remains available for a role already using that loadout.
GOALS = {FAST:'starscompact630', CLEAR:'compact6', ALL:'compactall'}
FIVE = {FAST:'starslean40', CLEAR:'lean', ALL:'compactall'}
FINAL = BOSSES[-1]
WIN_LIMIT = 96
MAP_KEYS = frozenset((r.name, mode) for r in ROSTER.values()
                     for mode in ((r.normal, '困难') if r.hard else (r.normal,)))
FIRSTS = frozenset((r.name,r.normal) for r in ROSTER.values())


@dataclass(frozen=True)
class Step:
    name: str
    mode: str
    rank: int
    build: Plan
    policy: int
    tune: tuple
    lower: float
    seconds: float
    emblem: int = 0

    @property
    def target(self):
        return (self.name,self.mode)

    @property
    def key(self):
        return f"{self.name}/{self.mode}/{self.emblem}"

    @property
    def attempts(self):
        return 16 if self.lower < .6 else 10

    def assign(self, task, rank):
        if rank < self.rank or rank > 8:
            raise ValueError('当前等级与路线不符')
        stats = library().ranks[rank-1]
        build = dict(core=self.build.core, dice=list(self.build.dice),
                     items=list(self.build.items), level=stats['cap'])
        task.duel_match = dict(plan.entry(*self.target), rank=rank, health=stats['hp'],
                               build=build, policy=self.policy, tune=list(self.tune))
        task.duel_policy, task.duel_tune = self.policy, list(self.tune)
        task.duel_build = None if self.build.core == '命运徽记' else build
        task.require_emblem = bool(self.emblem)
        task.info_set('对手', f'{self.name} · {self.mode} · {self.build.core}')
        task.info_set('打法', plan.LABELS[self.policy]+' · '+plan.NOTES[task.duel_match['weather']])


@dataclass(frozen=True)
class Library:
    plans: dict
    loot: dict
    ranks: tuple
    fills: dict


def cover(done, target):
    done.add(target)
    if target[1] == '困难':
        done.add((target[0], '简单'))


def inventory(done, loot):
    bag = Counter({'苍白方块':6, '翠蓝方块':1, '深黄方块':1, '机兵模型':1, '命运徽记':1})
    for key in done:
        bag.update(loot[key])
    return bag


def can_wear(step, bag):
    b = step.build
    return Counter((*b.dice, *b.items, b.core)) <= bag


@lru_cache(None)
def library():
    doc = json.loads(Path(__file__).with_name('routes.json').read_text('utf-8'))
    targets = doc['targets']
    keys = [(m['name'],m['mode']) for m in targets]
    if doc['version'] != 3 or len(keys) != 64 or set(keys) != MAP_KEYS:
        raise ValueError('自动路线与活动地图不一致')
    for i, m in enumerate(targets):
        base = plan.entry(*keys[i])
        if base['id'] != m['id'] or base['index'] != i:
            raise ValueError('自动路线对手编号不符')
    ranks = tuple(doc['ranks'])
    if [(r['level'],r['hp'],r['cap']) for r in ranks] != [
            (j+1,hp,min(3,1+int(j>=3)+int(j>=5))) for j,hp in enumerate(
                (1800,2500,3500,4250,5000,5750,6500,6500))]:
        raise ValueError('命运等级数据不符')
    emblems = {name:int(num) for num,name in doc['emblems'].items()}
    steps = {}
    for code, raw in doc['steps'].items():
        name,mode = keys[raw['i']]
        b = Plan.read(raw['build'])
        k,policy,tune = raw['level'],raw['policy'],tuple(raw['tune'])
        if (not 1<=k<=7 or raw['build']['level'] != ranks[k-1]['cap']
                or not 0 < raw['lower'] <= 1 or not 0 < raw['seconds'] < 3600
                or type(policy) is not int or not 0<=policy<len(plan.STYLES)
                or len(tune) not in (12,13,30,48,49,50)
                or (len(tune)==50 and plan.entry(name,mode)['weather']!=40117)
                or not all(type(x) in (int,float) and abs(x)<=1500 for x in tune)):
            raise ValueError('自动路线参数错误 '+code)
        emblem = emblems[b.core] if name==FINAL else 0
        steps[int(code)] = Step(name,mode,k,b,policy,tune,raw['lower'],raw['seconds'],emblem)
    paths = {key:tuple(steps[i] for i in ids) for key,ids in doc['plans'].items()}
    return Library(paths,dict(zip(keys,(x['rewards'] for x in targets))),ranks,
                   {k:steps[v] for k,v in doc['fills'].items()})


@lru_cache(None)
def verify():
    """Check all task payloads without loading any game or session."""
    lib = library()
    result = {}
    for name, length in (('starslean40',51),('lean',51),('compactall',60),
                         ('starscompact630',51),('compact6',53)):
        steps = lib.plans[name]
        done, medals, builds = set(),set(),set()
        for step in steps:
            level = 1+sum((b,'挑战赛') in done for b in BOSSES)
            if step.emblem:
                if (FIRSTS-{(FINAL,'挑战赛')}-done or step.emblem not in range(2,8)
                        or step.emblem in medals):
                    raise ValueError('曼弗雷德前置或徽记冲突')
                medals.add(step.emblem)
            elif step.target in done or medals:
                raise ValueError('首胜路线重复或顺序不符')
            if min(level,7)!=step.rank or not can_wear(step,inventory(done,lib.loot)):
                raise ValueError('装备或等级尚未解锁 '+step.key)
            cover(done,step.target)
            if step.build.core!='命运徽记':
                builds.add(step.build)
        earned = Counter(v for key in done for v in lib.loot[key])
        dice = sum(earned[x] for x in LIMITS)
        items = len(set(earned).intersection(CURIOS)|{'机兵模型'})
        points = 17500+300*min(20,length//3)+1500*(len(medals)-(dice<45)-(items<30))
        if (len(steps)!=length or not FIRSTS<=done or len(builds)>7 or dice<35 or items<15
                or points<30000 or (not name.startswith('stars') and done!=MAP_KEYS)
                or (name=='compactall' and points!=32500)):
            raise ValueError('自动路线不满足目标 '+name)
        result[name] = (len(steps), len(done), len(medals), len(builds), points)
    shared={s.build for k in GOALS.values() for s in lib.plans[k] if s.build.core!='命运徽记'}
    if len(shared)>7 or lib.fills['two'].build not in shared:
        raise ValueError('跨路线切换将用尽预设')
    for step in lib.fills.values():
        if step.mode!='简单' or step.name!='怀亚特' or not can_wear(step,inventory(MAP_KEYS,lib.loot)):
            raise ValueError('补胜路线错误')
    return result


@dataclass(frozen=True)
class Map:
    level: int
    done: frozenset
    opened: frozenset

    @classmethod
    def read(cls,level,states):
        done = set()
        for key in MAP_KEYS:
            if states.get(key)=='done':
                cover(done,key)
        prefix = [states.get((n,'挑战赛')) for n in BOSSES]
        if type(level) is not int or not 1<=level<=8:
            # Derive rank only from a complete ordered run of challenge stamps.
            first = next((i for i,x in enumerate(prefix) if x!='done'),7)
            if any(x not in ('open','locked','done') for x in prefix) or 'done' in prefix[first:]:
                raise ValueError('看不清当前命运等级')
            level = first+1
        for i,state in enumerate(prefix,1):
            if ((i<level and state in ('open','locked')) or
                    (state=='done' and i>=level and i!=7)):
                raise ValueError('命运等级与挑战赛进度矛盾')
        opened = frozenset(k for k in MAP_KEYS-done if states.get(k)=='open')
        return cls(level,frozenset(done),opened)

    def won(self,step):
        # Short-lived optimistic state only. Refresh at rank changes, before
        # any repeat, and before accepting a completed route.
        done=set(self.done)
        cover(done,step.target)
        return Map(self.level,frozenset(done),self.opened-done)


def maxed(stash):
    return (stash is not None and
            ((stash.level is not None and stash.level>=30) or
             (stash.points is not None and stash.points>=30000)))


def complete(goal, view, stash):
    if not (FIRSTS if goal==FAST else MAP_KEYS)<=view.done:
        return False
    if not maxed(stash) or stash.paid is not True:
        return False
    if goal==ALL:
        return (stash.all_tasks is True and stash.badges==frozenset(range(2,8))
                and stash.wins is not None and stash.wins>=60)
    return True


def scenario(goal,six=True):
    return (GOALS if six else FIVE)[goal]


def ordinary(goal,view,stash,*,six=True):
    """Return only visible eligible opponents with already attainable rewards."""
    lib=library()
    bag=inventory(view.done,lib.loot)
    path=lib.plans[scenario(goal,six)]
    for step in path:
        if step.emblem or step.target not in view.opened or step.rank>view.level:
            continue
        if step.mode=='挑战赛' and (view.level>len(BOSSES) or step.name!=BOSSES[view.level-1]):
            continue
        if goal==FAST and maxed(stash) and (step.name,'简单') in view.done:
            continue
        if can_wear(step,bag):
            yield step


def remaining(goal,view,stash,*,six=True):
    """Only after all map objectives. Never interpret an unknown stamp as open."""
    if not (FIRSTS-{(FINAL,'挑战赛')})<=view.done:
        return []
    if goal!=FAST and MAP_KEYS-{(FINAL,'挑战赛')}-view.done:
        return []
    lib=library()
    path=lib.plans[scenario(goal,six)]
    bag=inventory(view.done,lib.loot)
    played=(FINAL,'挑战赛') in view.done
    known = stash.badges if stash else None
    if not played:
        if ((FINAL,'挑战赛') not in view.opened or view.level<7 or known or
                (stash and getattr(stash,'confirmed_badges',()))):
            return []
        return [s for s in path if s.emblem and can_wear(s,bag)]
    if stash is None or view.level<7 or (goal!=ALL and maxed(stash)):
        return []
    if goal==ALL and stash.all_tasks is True:
        return []
    if known is None:
        return []
    planned = [s for s in path if s.emblem and s.emblem not in known]
    if not planned and len(known)<6:
        planned = [s for s in lib.plans['compactall'] if s.emblem and s.emblem not in known]
    planned = [s for s in planned if can_wear(s,bag)]
    if goal==ALL and planned:
        return planned
    if goal==FAST and stash.dice is not None and 35<=stash.dice<45:
        # Favor remaining hard drops before choosing a slower, sixth emblem.
        candidates=[s for s in lib.plans['lean'] if s.mode=='困难' and s.target in view.opened
                    and any(x in LIMITS for x in lib.loot[s.target]) and can_wear(s,bag)]
        if candidates:
            return candidates
    # A hard-first player may need a few additional wins despite a green map.
    filler=lib.fills['two' if six or goal==ALL else 'three']
    if not can_wear(filler,bag):
        filler=lib.fills['two']
    can_fill=(stash.wins is not None and 0<=stash.wins<60
              and filler.target in view.done and can_wear(filler,bag))
    if can_fill and goal!=ALL and stash.points is not None and 0<stash.points<30000:
        n=math.ceil((30000-stash.points)/300)*3-stash.wins%3
        if n+stash.wins<=60 and (not planned or n*filler.seconds < planned[0].seconds):
            return [filler]
    if goal==FAST and len(known)>=4 and stash.curios is not None and stash.curios<30:
        # A missing sixth emblem (e.g. no empty preset) can sometimes be
        # replaced by finishing the collectible milestone from free drops.
        held=set(bag)&set(CURIOS)
        extras=[]
        for s in lib.plans['compact6']:
            if s.mode!='困难' or s.target not in view.opened or not can_wear(s,bag):
                continue
            gain=(set(lib.loot[s.target])&set(CURIOS))-held
            if gain:
                extras.append(s)
                held.update(gain)
        if stash.curios+len(held-(set(bag)&set(CURIOS)))>=30:
            planned.extend(extras)
    if planned:
        return planned
    if can_fill and goal==ALL:
        return [filler]
    return []
