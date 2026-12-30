"""Compare conditional roll/settle thresholds without using the evaluation seeds."""
from finish import *
from collections import defaultdict
from copy import deepcopy

# Conditional terms for HP, stage, round, useful pairs, and the first hot roll.
SCALES=STEPS+(0.4,155,160,150,160,95,100,165,160,160,120,185,220,200,125,90,0.7,0.8)
def extended(u):
    return u+(0.,)*(len(SCALES)-len(u))
def evolve(tr,i,k,b,init):
    rng=tr.r
    top=[(b,a,extended(t)) for _,a,t in init]
    best=[]
    for step in range(10):
        pop=set(top)
        while len(pop)<305:
            _,a,u=rng.choice(top)
            if rng.random()<.35:
                _,_,v=rng.choice(top)
                u=tuple(rng.choice((x,y)) for x,y in zip(u,v))
            scale=1.45-.085*step
            v=tuple(round(max(-min(1490,6*d),min(1490,6*d,x+d*scale*rng.gauss(0,1))),3)
                       if rng.random()<(.18 if j<12 else .27) and (i==63 or j!=12) else x
                       for j,(x,d) in enumerate(zip(u,SCALES)))
            pop.add((b,rng.randrange(5,10) if rng.random()<.13 else a,v))
        table=tr.race([(i,k)],sorted(pop),231 if step<6 else 420,753008+step)
        top=[u for _,u,_ in table[:18]]
        best.extend(top[:3])
    table=tr.race([(i,k)],list(dict.fromkeys(top+best+init)),2730,753144)
    return tr.race([(i,k)],list(dict.fromkeys([u for _,u,_ in table[:6]]+init[:1])),16200,753145)
def run(work):
    lock=data(work,'locked.json')
    t=load(work)[0]
    common=deepcopy(lock)
    cases=[(i,None) for i in (63,35,47,28,24,41,60,6,13,22,16)]
    salt=(3,(9,10,10,18,33,38),(1,27))
    cases.extend([(35,salt),(25,salt),(9,salt),(35,(3,salt[1],(21,27))),(25,SECOND),(35,J)])
    with Machine(8) as ma:
        tr=Trials(ma,892755)
        others=[]
        for i,kit in cases:
            w=lock['winners'][str(i)]
            k=w['rank']
            orig=unpack(w['chosen'])
            b=kit or orig[0]
            raw=[(b,a,u) for a,u in t]+[(b,a,u) for _,a,u in map(unpack,[w['chosen'],w['reserve'],w['special']])]
            best=[u for _,u,_ in tr.race([(i,k)],list(dict.fromkeys(raw)),1410,732285)[:6]]
            choices=evolve(tr,i,k,b,([(b,*orig[1:])] if not kit else [])+best)
            score,first,rates=choices[0]
            ref=next((x for x in choices if x[1]==orig),None)
            print(i,kit or 'defaults',rates,ref and ref[2],ma.n,flush=True)
            if not kit:
                if ref and score>ref[0]+.001:
                    chosen=common['winners'][str(i)]
                    chosen['chosen']=first
                    chosen['reserve']=next((u for f,u,_ in choices if u[1]!=first[1] and score-f<.012),first)
                    if w['special']==w['chosen']:chosen['special']=first
            else:others.append([i,kit,choices])
            common['n']=lock['n']+ma.n
            common['checks']=others
            (work/'pressure.json').write_text(json.dumps(common),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
