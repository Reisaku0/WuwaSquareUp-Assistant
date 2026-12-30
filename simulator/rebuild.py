"""Enumerate fair dice, then solve the optimal stop recursion on the shared score grid."""
from engine import Core, HERE, ScoringEngine, rules
from wwduel.cube.engine.models import TurnTrackers
from itertools import combinations, combinations_with_replacement
from collections import Counter
from math import factorial, prod
from functools import lru_cache
import numpy as np

def solve(core,level):
    scoring=ScoringEngine(rules)
    @lru_cache(None)
    def shape(group):
        row=scoring.score_exact_subset(group,core_badge=core,core_badge_level=level,
                                       turn_trackers=TurnTrackers(dance_l3_used=True))
        return row[0] if row else 0
    bins=np.arange(161,dtype=float)*25.
    rolls=[]
    for count in range(1,7):
        dist=Counter()
        for faces in combinations_with_replacement(range(1,7),count):
            p=factorial(count)/prod(factorial(c) for c in Counter(faces).values())/6**count
            best=[]
            for n in range(1,count+1):
                gain=max(map(shape,combinations(faces,n)))
                if gain>0:best.append(((count-n-1)%6,gain))
            dist[tuple(best)]+=p
        rolls.append(dist)
    R=np.zeros((6,len(bins)))
    B=np.array([d[()] for d in rolls])
    flat=[(k,m,p) for k,d in enumerate(rolls) for m,p in d.items() if m]
    offsets=np.cumsum([0]+[len(m) for _,m,_ in flat[:-1]])
    remain,gain=np.array([a for _,m,_ in flat for a in m],dtype=int).T
    weight=np.array([p for _,_,p in flat])
    label=np.array([k for k,_,_ in flat])
    V=np.tile(bins,(6,1))
    for i in range(160,-1,-1):
        u=bins[i]+gain
        j=np.minimum(159,u//25).astype(int)
        f=(np.minimum(4000,u)-25*j)/25
        for _ in range(200 if i==160 else 1):
            v=(1-f)*V[remain,j]+f*V[remain,j+1]+np.maximum(0,u-4000)
            ev=np.bincount(label,weights=weight*np.maximum.reduceat(v,offsets),minlength=6)
            prev=V[:,i].copy()
            R[:,i]=ev
            V[:,i]=np.maximum(bins[i],ev)
            if i==160 and np.max(abs(prev-V[:,i]))<1e-7:break
    assert np.isfinite(R).all() and np.all(np.diff(V,axis=1)>=-1e-6)
    return R,V,B

if __name__=='__main__':
    target=HERE.parent/'ok_tasks/wwduel/cube/data/dp_tables.npz'
    with np.load(target,allow_pickle=False) as z:data=dict(z)
    for core,name in [(Core.RESONANCE,'resonance'),(Core.DANCE,'dance')]:
        for lv in range(1,4):
            new=solve(core,lv)
            for prefix,array in zip('RVB',new):
                key=f'{prefix}_{name}_{lv}'
                if prefix=='R':print(key,round(data[key][5,0],1),round(array[5,0],1))
                data[key]=array.astype(data[key].dtype)
    np.savez_compressed(target,**data)
    import gzip,json
    from engine import packet
    payload=json.dumps(dict(packet(),threads=1),separators=(',',':')).encode()
    (HERE.parent/'ok_tasks/wwduel/numeric/values.json.gz').write_bytes(gzip.compress(payload,mtime=0))