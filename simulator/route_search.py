"""Optimise the whole itinerary. Reuse outfits and minimise transitions between pages."""
import argparse
from search import *

def freeze(b):
    return b[0],tuple(b[1]),tuple(b[2])
def page(i):return MATCHES[i]['page']
def key(i):return page(i), MATCHES[i]['row'], i
def hard(i):return HARD.get(MATCHES[i]['name'],i)
def complete(order):
    wins=set()
    for i in order:
        if i not in wins:
            yield i
            wins.update(covered([i]))
def covered_loot(b,wins):
    # Only a small number of rewards can supply each item. Prefer hard once.
    have=inventory(covered(wins))
    need=Counter(b[1])-Counter(have[0])
    wanted=[DICE[d] for d in need]+[ITEMS[i] for i in b[2] if i not in have[1]]
    sources=set()
    for label in wanted:
        for i,m in enumerate(MATCHES):
            if label in m['rewards'] and i not in covered(wins):
                sources.add(hard(i))
                break
    if not reachable(b,tuple(wins)+tuple(sources),7):
        raise ValueError((b,wins,wanted,sources))
    return tuple(sorted(sources,key=key))

class Pool:
    def __init__(self,ma,n,seed):
        self.ma,self.n,self.seed=ma,n,seed
        self.cache={}
    def add(self,events):
        new=sorted(set(events)-self.cache.keys())
        js=[job(i,k,b,a,self.n,self.seed) for i,k,b in new for a in range(5)]
        result=iter(batched(self.ma,js))
        for e in new:self.cache[e]=sorted((loss(r,self.n),a,r) for a,r in enumerate(itertools.islice(result,5)))
    def best(self,e):return self.cache[e][0]
    def cost(self,route):
        # 3.5 seconds per page change; setup cost is charged once per plan.
        return sum(self.best(e)[0] for e in route)+35*sum(page(x[0])!=page(y[0]) for x,y in zip(route,route[1:]))+420*sum(x[2]!=y[2] for x,y in zip(route,route[1:]))

def itinerary(pat,bridge,late,when=7):
    first=[6,13,22,*pat,35,47]
    if when==7:first.append(55)
    farm=covered_loot(late,tuple(first))
    # Complete useful unlocks first. All ordinary first wins precede the locked final.
    order=tuple(complete([*first,*farm,55,*(i for i in UNIQUE if i not in BOSSES),63]))
    current=[];track=[]
    for i in order:
        k=1+sum(q in BOSSES for q in current)
        if k<=2:b=BASE
        elif k<4 or not set(pat)<=set(current):b=SECOND
        elif k>=when and set(farm)<=set(current):b=late
        else:b=bridge
        if not reachable(b,tuple(current),k):raise ValueError(('not ready',i,b))
        track.append((i,k,b));current.append(i)
    return tuple(track)

def compare(ma,store):
    # First race all bridge candidates and both the skip and early Jessica variants.
    table=Pool(ma,750,31337)
    index={}
    for pat,entries in store['bridge']:
        for build,_ in entries:
            b=freeze(build)
            inputs=tuple(pat)
            # Drop any unlocks not actually needed for this candidate.
            for u in tuple(inputs):
                if reachable(b,(6,13,22)+tuple(i for i in inputs if i!=u),4):
                    inputs=tuple(i for i in inputs if i!=u)
            index.setdefault(b,inputs)
    index[SECOND]=()
    gates=[(35,4),(47,5),(55,6)]
    table.add([(i,k,b) for b in index for i,k in gates]+[(i,4,SECOND) for p in index.values() for i in p]+
              [(i,7,SECOND) for i in UNIQUE]+[(6,1,BASE),(13,2,BASE),(22,3,SECOND)])
    def estimate(b):
        cost=sum(table.best((i,k,b))[0] for i,k in gates)
        for i in index[b]:
            cost+=table.best((i,4,SECOND))[0]
            if hard(i)==i:cost-=table.best((i,7,SECOND))[0]*.85
        return cost
    early=sorted(index,key=estimate)[:9]
    early.extend([SECOND]+[b for b in sorted(index,key=estimate) if 16 in index[b]][:2])
    late=list(dict.fromkeys(freeze(v[0]) for pool in store['late'].values() for v in pool[:5]))
    # Rank late loadouts against two gates and troublesome ordinary matches before
    # paying for the full cross product. Optimal route can retain its bridge outfit.
    testids=[21,24,30,43,46,57,60,63]
    table.add([(i,7,b) for b in late for i in testids])
    late=sorted(late,key=lambda b:sum(table.best((i,7,b))[0]*(3 if i==63 else 1) for i in testids))[:12]
    plans=set()
    for b in dict.fromkeys(early):
        for f in [b]+late:
            for k in [6,7]:
                plans.add(itinerary(index[b],b,f,k))
    table.add([e for route in plans for e in route])
    finalists=sorted(plans,key=lambda x:(table.cost(x),x))[:12]
    print('paths',len(plans),'plays',ma.n,flush=True)
    # Re-rank on unseen seeds so that noise from cheap preliminary races is reduced.
    refined=Pool(ma,2550,49123)
    refined.add(e for path in finalists for e in path)
    best=min(finalists,key=lambda x:(refined.cost(x),x))
    print('top',[(i,k,b if h==0 or best[h-1][2]!=b else '-') for h,(i,k,b) in enumerate(best)][:18],flush=True)
    return best,len(plans)

def choices(ma,route):
    # Find a specialised alternative for each encounter, constrained by the route's inventory.
    rng=random.Random(431212);prev=[];recs={};allopts={}
    for h,(i,k,b) in enumerate(route):
        for target in covered([i]):
            if target in recs:continue
            normal=(target,k,b)
            best=evolve(ma,rng,[(target,k)],tuple(prev),k,88,3,62511+target*5,[(b,a) for a in range(5)])
            allopts[target]=list(dict.fromkeys([b]+[build for build,_ in best[:5]]))
            recs[target]=normal
        prev.append(i)
        if h%10==0:print('specific',h,ma.n,flush=True)
    assert set(recs)==set(range(64))
    valid=Pool(ma,1200,73991)
    valid.add((i,k,u) for i,k,b in recs.values() for u in allopts[i])
    result={}
    for i,k,b in recs.values():
        keys=[(i,k,u) for u in allopts[i]]
        spec=min(keys,key=lambda x:valid.best(x)[0])
        common=valid.cache[i,k,b]
        result[i]=(common[0][1],common[1][1],spec[2],valid.best(spec)[1])
    return result

def main(work):
    store=json.loads((work/'sets.json').read_text('utf8'))
    with Machine(8) as ma:
        route,count=compare(ma,store)
        (work/'route.json').write_text(json.dumps(route),'utf8')
        details=choices(ma,route)
        (work/'recommend.json').write_text(json.dumps(dict(route=route,plans=count,details=details,
                 training=store['plays']+ma.n,phase1=store['plays'])),'utf8')
        print('plays',ma.n,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    main(ap.parse_args().work)