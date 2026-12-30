"""Final route selection. All equipment is validated against the previous clear prefix."""
from polish import *
from observations import EXTRA,SEEN,VIDEO as ARCHIVE

def load(work):
    race=json.loads((work/'races.json').read_text('utf8'))['groups']
    final=json.loads((work/'polish.json').read_text('utf8'))
    modes=final['results']
    controls=list(dict.fromkeys([unpack(row[1])[1:] for group in [race,modes] for table in group.values() for row in table[:2]]+
                    tactics(work)[::3]+[(a,NORM) for a in range(10)]))
    for u in modes['end']:controls.append(unpack(u[1])[1:])
    return controls,race,modes,final['n']

A=(3,(9,10,10,13,33,38),(1,27))
J=(4,(9,10,10,33,38,39),(21,27))
K=(4,(9,10,10,33,33,38),(6,21,15))
F=(4,(9,10,10,11,38,39),(15,21,22))

def schedule():
    steps=[(BASE,[6,13]),(SECOND,[22,0,2,16]),(A,[25,35,9]),(J,[47,55,19,32,49])]
    done=[i for _,ids in steps for i in ids]
    remainder=[i for i in UNIQUE if i not in done and i!=63]
    steps+=[(K,remainder),(F,[63])]
    prev=[];plan=[];extra=[]
    for b,ids in steps:
        for i in ids:
            k=1+len(set(prev)&set(BOSSES))
            if not reachable(b,tuple(prev),k):raise ValueError((b,i,prev))
            plan.append((i,k,b))
            for j in sorted(covered([i])):
                if j!=i and j not in covered(prev):extra.append((j,k,b))
            prev.append(i)
    assert len(plan)+len(extra)==64 and len(covered(prev))==64
    return plan,extra

def run(work):
    controls,races,options,n0=load(work)
    route,extra=schedule()
    saved=json.loads((HERE/'previous.json').read_text('utf8'))
    old=saved['battles']
    with Machine(8) as ma:
        tr=Trials(ma,751239)
        events=route+extra
        ranked={}
        # Sample controls for every encounter, with no reuse of the evaluation seed.
        for start in range(0,64,8):
            subset=events[start:start+8]
            batch=[job(i,k,b,a,450,923901,tune=t) for i,k,b in subset for a,t in controls]
            results=iter(batched(ma,batch))
            for i,k,b in subset:
                scores=sorted(((performance(r,450), (b,a,t)) for r,(a,t) in zip(itertools.islice(results,len(controls)),controls)),reverse=True)
                ranked[i]=[u for _,u in scores[:6]]
        finalists={}
        for i,k,b in events:
            oldstyle=old[i]['policy']
            pool=ranked[i]+[(b,oldstyle,NORM)]
            rows=tr.race([(i,k)],pool,3000,923902)
            finalists[i]=rows
        print('initial',ma.n,[(i,round(finalists[i][0][2][0]*100,1)) for i,k,b in route if finalists[i][0][2][0]<.925],flush=True)
        for i,k,b in route:
            if finalists[i][0][2][0]>=.93:continue
            initial=[x[1] for x in finalists[i]];group=initial
            for turn in range(5):
                new=set(group)
                while len(new)<120:
                    _,a,t=tr.r.choice(group)
                    t=shake(tr.r,t[:12])+(tr.r.choice((.5,1.,1.5)),) if i==63 else shake(tr.r,t[:12])
                    if a<5 or tr.r.random()<.18:a=tr.r.randrange(5,10)
                    new.add((b,a,t))
                group=[u for _,u,_ in tr.race([(i,k)],sorted(new),162,92500+turn)[:10]]
            f=tr.race([(i,k)],group+initial,4800,92461)
            finalists[i]=tr.race([(i,k)],[u for _,u,_ in f[:5]]+initial[:1],12000,92462)
            print('focus',i,finalists[i][0][2][0],ma.n,flush=True)
        (work/'stages.json').write_text(json.dumps(dict(plan=route,extra=extra,finalists=finalists,n=n0+ma.n)),'utf8')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)