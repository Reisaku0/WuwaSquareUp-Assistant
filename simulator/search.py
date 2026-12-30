"""Paired, staged search. Only loot from prior wins enters a candidate's inventory."""
from engine import *
import itertools, random, math, time
from functools import lru_cache
from observations import SEEN

BOSSES=(6,13,22,35,47,55,63)
TIER={i:k+1 for k,i in enumerate(BOSSES)}
EASY={m['name']:i for i,m in enumerate(MATCHES) if m['mode']=='简单'}
HARD={m['name']:i for i,m in enumerate(MATCHES) if m['mode']=='困难'}
UNIQUE=tuple(i for i,m in enumerate(MATCHES) if m['mode']!='简单' or m['name'] not in HARD)
RED={i for i in DICE if rules.dice[80893000+i].is_red}
PAIR={i for i in DICE if rules.dice[80893000+i].suit_id}
def covered(wins):
    return frozenset(wins)|{EASY[MATCHES[i]['name']] for i in wins if MATCHES[i]['mode']=='困难'}

@lru_cache(None)
def inventory(wins):
    counts=Counter([1]*6+[33,35]);curios={1};cores={1}
    for i in sorted(covered(wins)):
        r=MATCHES[i]['rewards']
        for k,v in DICE.items():counts[k]+=r.count(v)
        curios.update(k for k,v in ITEMS.items() if v in r)
        cores.update(k for k,v in CORES.items() if v in r)
    return ({k:min(v,rules.dice[80893000+k].max_count) for k,v in counts.items() if v>0},
            sorted(curios),sorted(cores))
def reachable(build,wins,rank):
    d,items,cores=inventory(frozenset(wins))
    c,dice,b=build
    return c in cores and set(b)<=set(items) and len(b)<=RANKS[rank-1]['slots'] and Counter(dice)<=Counter(d)
def roll_build(rng,wins,rank,old=None):
    owned,b,c=inventory(frozenset(wins))
    # Mark objectives are hidden. Keep the emblem available for the manual simulator,
    # never optimise against a speculative objective sequence.
    core=rng.choice([x for x in c if x!=7 and (x!=1 or len(c)==1)])
    s=RANKS[rank-1]['slots']
    if old and rng.random()<.76:core=old[0]
    fav={2:(9,10,14,16,18,33,38,7),3:(2,3,5,6,8,18),4:(9,10,11,13,33,38),
         5:(14,15,16,17,18,37),6:(19,20,21,22,24,25)}.get(core,())
    good={1,5,6,8,13,15,21,27,29,30}|{3:{32},4:{34,4},5:{3,33},6:{31}}.get(core,set())
    def weighted(pool,weights):
        return rng.choices(pool,weights=weights,k=1)[0]
    chosen=[]
    if old and rng.random()<.74:
        remove=rng.choice(old[1])
        chosen=[x for x in old[1] if x!=remove]
    while len(chosen)<6:
        pool=[i for i in owned if chosen.count(i)<owned[i] and (i not in PAIR or
              len(chosen)<=4 and owned[i]>=2) and (i not in RED or RED.isdisjoint(chosen))]
        x=weighted(pool,[(1+3*(i in fav))*(1+2*(i in RED)) for i in pool])
        chosen.extend([x]*(2 if x in PAIR else 1))
    take=[]
    if old and rng.random()<.70:
        take=list(old[2])
        if take and rng.random()<.65:take.pop(rng.randrange(len(take)))
    while len(take)<min(s,len(b)):
        pool=[i for i in b if i not in take]
        take.append(weighted(pool,[5 if i in good else 1 for i in pool]))
    return core,tuple(sorted(chosen)),tuple(sorted(take))

def loss(result,n):
    # Posterior smoothing for sparse exploratory samples. Penalise retry count first,
    # then actions. Weights are equivalent to an additional 150 seconds per failed try.
    p=(result['wins']+0.5)/(n+1)
    per=[(x+.5)/(n/3+1) for x in result['scenarioWins']]
    return (result['ticks']/n+1500*(1-p))/p + 350*(1-min(per))

def batched(machine,jobs):
    for start in range(0,len(jobs),768):
        yield from machine.run(jobs[start:start+768])

def score(machine,pool,events,n,seed):
    jobs=[job(i,k,b,a,n,seed) for b,a in pool for i,k in events]
    rs=iter(batched(machine,jobs))
    return sorted([(sum(loss(next(rs),n) for _ in events)/len(events),b,a) for b,a in pool])

def evolve(machine,rng,events,wins,rank,width,rounds,seed,anchors=()):
    # Elitism with fresh common random numbers, then an independent re-ranking.
    top=list(anchors)
    for stage in range(rounds):
        candidates=set(top[:width//4])
        for it in range(width*8):
            if len(candidates)>=width:break
            old=rng.choice(top)[0] if top and rng.random()<.82 else None
            b=roll_build(rng,wins,rank,old)
            candidates.add((b,rng.randrange(5)))
        ranked=score(machine,sorted(candidates),events,96,seed+stage)
        top=[(b,a) for _,b,a in ranked[:max(6,width//10)]]
    final=score(machine,top,events,540,seed+rounds)
    return [(b,a) for _,b,a in final]

def block(machine,work):
    rng=random.Random(870331)
    early=(6,13,22)
    patterns=[(),(1,),(3,),(5,),(16,),(18,),(25,),(1,3),(1,5),(1,16),(3,5),(3,16),
              (3,25),(5,16),(16,18),(16,25),(18,25),(1,3,5),(1,3,16),(3,5,16),
              (3,16,25),(1,16,25),(5,16,25),(16,18,25),(1,3,16,25),(3,5,16,25),(1,3,5,16,25)]
    # Try every listed path under the same set of gatekeepers.
    bridge={}
    for n,pat in enumerate(patterns):
        finalists=evolve(machine,rng,[(35,4),(47,5),(55,6)],early+pat,4,78,3,8300)
        bridge[pat]=finalists[:4]
        if n%5==0:print('bridge',n,machine.n,flush=True)
    allsets={}
    farms={
        'mid':(1,3,5,17,19,26,32),
        'pairs':(1,3,5,8,12,15,17,19,24,26,32,37,41,43),
        'late':(1,3,5,8,12,15,17,19,24,26,32,37,41,43,44,49,54,60,61,62),
    }
    for name,pat in farms.items():
        for ii,events in enumerate(([(63,7)],[(21,7),(57,7),(24,7),(43,7),(46,7),(60,7)],[(55,6),(32,6),(19,6)])):
            wins=(BOSSES[:5] if ii==2 else BOSSES[:6])+tuple(i for i in pat if i not in [q[0] for q in events])
            if ii==2:wins=tuple(i for i in wins if i not in (37,41,43,44,49,54,60,61,62))
            winner=evolve(machine,rng,events,wins,6 if ii==2 else 7,340,5,15088+100*ii)
            allsets[name+str(ii)]=winner[:10]
            print(name,ii,winner[:1],machine.n,flush=True)
    obj=dict(bridge=list(bridge.items()),late=allsets,plays=machine.n)
    (work/'sets.json').write_text(json.dumps(obj,ensure_ascii=False),'utf8')
    return obj

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    opt=ap.parse_args()
    opt.work.mkdir(exist_ok=True,parents=True)
    with Machine(8) as ma:block(ma,opt.work)