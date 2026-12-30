"""Second pass. Races tactical variants under matching random streams and inventories."""
from search import *
from route_search import freeze
from offline import build_from_names
import argparse

# Verified or transcribed loadouts. Optional shop copies are never presumed owned.
VIDEO=[
 (2,(9,10,10,36,33,38),(1,4,27)),(4,(9,10,10,11,13,38),(4,6,34)),
 (3,(2,3,4,5,8,38),(32,4,27)),(5,(14,15,15,17,17,38),(3,7,14)),
 (6,(19,22,25,25,33,38),(31,6,21)),(7,(26,27,29,30,31,32),(35,6,20)),
 (2,(9,10,10,33,38,38),(4,1,2)),(2,(33,38,9,38,37,37),(1,2,12)),
 (2,(33,38,38,33,16,26),(12,6,26))]
BASE3=(4,(9,10,10,11,13,38),(6,21,34))
BASE2=(4,(9,10,10,13,33,38),(4,27))
BRIDGE=(4,(9,10,10,33,38,1),(1,27))
NOCORE=(2,(9,10,10,33,33,38),(1,4,27))
DANCE=(5,(14,15,15,17,17,38),(3,21,33))
NORM=(0,)*12
STEPS=(125,165,205,195,210,200,295,140,100,135,180,.55)

def performance(r,n):
    p=r['wins']/n
    floor=min(r['scenarioWins'])*3/n
    return p + .14*floor - .001*r['rolls']/n

class Trials:
    def __init__(self, machine,seed=481861):
        self.ma=machine
        self.r=random.Random(seed)
    def race(self,events,pop,n,seed):
        assert n%3==0
        js=[job(i,k,b,a,n,seed,tune=t) for b,a,t in pop for i,k in events]
        rr=iter(batched(self.ma,js))
        rows=[]
        for u in pop:
            v=[next(rr) for _ in events]
            rows.append((sum(performance(r,n) for r in v)/len(v),u,[round(r['wins']/n,4) for r in v]))
        return sorted(rows,reverse=True)
    def decision(self,events,b,width=120,waves=5):
        r=self.r
        top=[(b,a,NORM) for a in range(5,10)]
        for k in range(waves):
            pool=set(top)
            while len(pool)<width:
                _,a,t=r.choice(top)
                step=(1.55-.9*k/max(1,waves-1))
                new=tuple(round(max(-4*s,min(4*s,v+s*step*r.gauss(0,1))),3)
                          if r.random()<.50 else v for v,s in zip(t,STEPS))
                pool.add((b,a if r.random()<.72 else r.randrange(5,10),new))
            top=[row[1] for row in self.race(events,sorted(pool),111,10350+k)[:12]]
        return self.race(events,top,1512,11464)[:3]

def tune(work):
    with Machine(8) as m:
        trial=Trials(m)
        outcomes=[]
        for ev,b in [([(63,7)],BASE3), ([(35,4)],BASE2), ([(60,7)],NOCORE),
                     ([(47,5),(55,6)],BASE2), ([(19,7),(21,7),(46,7)],BASE3),
                     ([(30,7),(37,7)],DANCE), ([(3,4),(16,4)],SECOND)]:
            w=trial.decision(ev,b,100,6)
            print(ev,w[0],m.n,flush=True)
            outcomes.append(w)
        (work/'tactics.json').write_text(json.dumps(dict(options=outcomes,n=m.n)),'utf8')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    tune(ap.parse_args().work)