"""Tune target-reaching versus expected-score policies under identical opposing rolls."""
from six_trials import *
R3=(4,(4,9,11,13,39,39),(7,11,21))
SUPPORT=(3,(9,10,10,18,33,38),(21,27))
BRIDGE3=(3,(9,10,10,18,33,38),(1,27))
def mutate3(r,t,s):
    return tuple(round(max(-min(1480,5.5*w),min(min(1480,5.5*w),x+w*r.gauss(0,s))),4)
                 if r.random()<(.20 if j>=30 else .11) and j!=12 else x
                 for j,(x,w) in enumerate(zip(t,COEFS)))
def tune(tr,i,k,b,controls,turns=10,width=260):
    r=tr.r
    init=list(dict.fromkeys([(b,a,t) for a,t in controls]+[(b,a,v3(t)) for a,t in controls]))
    init=tr.race([(i,k)],init,1740,344313)
    top=[u for _,u,_ in init[:9]]
    top+=[u for _,u,_ in init if len(u[2])==48][:5]
    best=[]
    for j in range(turns):
        pool=set(top)
        while len(pool)<width:
            _,a,t=r.choice(top)
            if len(t)<48 and r.random()<.9:t=v3(t)
            if r.random()<.32:
                _,_,v=r.choice(top)
                if len(v)==len(t):t=tuple(r.choice((x,y)) for x,y in zip(t,v))
            if r.random()<.15:a=r.randrange(5,10)
            pool.add((b,a,mutate3(r,t,1.55-.85*j/turns)))
        choices=tr.race([(i,k)],sorted(pool),225 if j<turns*.55 else 426,344501+j)
        top=[u for _,u,_ in choices[:15]]
        best.extend(top[:3])
    checks=list(dict.fromkeys([u for _,u,_ in init[:4]]+best+top))
    choices=tr.race([(i,k)],checks,4902,344810)
    short=list(dict.fromkeys([u for _,u,_ in choices[:7]]+[init[0][1]]))
    final=tr.race([(i,k)],short,20100,344844)
    print('entry',i,b[1:],final[0][2],len(final[0][1][2]),tr.ma.n,flush=True)
    return final
def run(work):
    rows,order=load_old(work)
    trial=data(work,'kits3.json')
    results={}
    with Machine(8) as ma:
        tr=Trials(ma,640264)
        for label,i,b in [
            ('tash',60,K),('brandon',35,SUPPORT),('gray',41,R3),('stone',24,R3),
            ('frank',28,F),('joy',47,J),('radio',39,R3),
            ('simple',35,BRIDGE3),('alt28',28,K),
            ('alt47',47,(4,(9,10,10,38,39,39),(21,27))),
            ('gray2',41,(4,R3[1],(6,15,21))),
            ('jade',35,(3,(9,10,10,33,33,38),(21,27)))]:
            r=rows[i]
            controls=[profile(r)[1:],profile(r,'special')[1:]]
            controls+=[unpack(u)[1:] for _,u,_ in trial['results'].get(str(i),[])][:8]
            controls+=[profile(rows[j])[1:] for j in (24,28,35,41,47,60)]
            results[label]=tune(tr,i,r['rank'],b,controls,12 if i in (35,60,41) else 9)
            doc=dict(n=ma.n+trial['n'],results=results)
            (work/'tunings3.json').write_text(json.dumps(doc),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
