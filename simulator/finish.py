"""Freeze the best attainable profiles, keeping both hard-first and inventory prerequisites."""
from hardcases import *
def data(path,name):
    return json.loads((path/name).read_text('utf8'))
def run(work):
    t,_,_,_=load(work)
    original=data(HERE,'previous.json')
    s=data(work,'stages.json')
    h=data(work,'hard.json')
    auto,extra=schedule()
    R=freeze(h['kit'])
    urgent=(24,39,41)
    # Try the sixth preset only after securing its guaranteed rewards.
    auto=[e for e in auto if e[0] not in urgent and e[0]!=63]+[(i,7,R) for i in urgent]+[(63,7,F)]
    winners={}
    with Machine(8) as ma:
        tr=Trials(ma,4354596)
        history=[]
        for i,k,b in auto:
            for j in sorted(covered([i])-covered(history)):
                r=original['battles'][j]
                assert reachable(b,tuple(history),k),(i,k,b,history)
                candidates=[unpack(x[1]) for x in s['finalists'][str(j)]]
                if j in (*urgent,28,60):
                    candidates+=[unpack(x[1]) for x in h['estimates'][str(j)]]
                if str(j) in h['banks']:candidates+=[unpack(x[1]) for x in h['banks'][str(j)]]
                if j==63:
                    candidates+=[unpack(x[1]) for x in data(work,'polish.json')['results']['end']]
                if j in (6,13,22):
                    prev=build_from_names(r['special'])
                    if reachable(prev,tuple(history),k):candidates.append((prev,r['specialPolicy'],NORM))
                if j in (*urgent,28,60,47,35,63):
                    pool=[(b,a,u) for a,u in t]+[(b,a,u) for _,a,u in candidates]
                    pool=[u for _,u,_ in tr.race([(j,k)],list(dict.fromkeys(pool)),1110,62211)[:15]]
                    for wave in range(6):
                        nextgen=set(pool)
                        while len(nextgen)<200:
                            _,a,u=tr.r.choice(pool)
                            if tr.r.random()<.18:a=tr.r.randrange(5,10)
                            new=shake(tr.r,u[:12])
                            if j==63:new+= (tr.r.choice([.5,1.,1.5,2.]),)
                            nextgen.add((b,a,new))
                        pool=[u for _,u,_ in tr.race([(j,k)],sorted(nextgen),189,62212+wave)[:15]]
                    candidates+=pool
                if not any(c[0]==b for c in candidates):
                    candidates.extend((b,a,u) for a,u in t)
                # Full evaluation contenders must never use their own drop.
                valid=[u for u in dict.fromkeys(candidates) if reachable(u[0],tuple(history),k)]
                rows=tr.race([(j,k)],valid,3312,62601)
                common=[u for _,u,_ in rows if u[0]==b]
                assert common,(i,j,b)
                final=list(dict.fromkeys(common[:5]+[u for _,u,_ in rows[:4]]))
                rows=tr.race([(j,k)],final,16500 if j in (63,24,28,39,41,47,35,60) else 3900,62604)
                normal=[x for x in rows if x[1][0]==b]
                first=normal[0]
                second=next((x for x in normal if x[1][1]!=first[1][1] and x[0]>first[0]-.015),first)
                specialist=rows[0] if rows[0][0]>first[0]+.004 else first
                winners[j]=dict(rank=k,chosen=first[1],reserve=second[1],special=specialist[1])
                if first[2][0]<.93:print('choose',j,first[2],specialist[2],ma.n,flush=True)
            history.append(i)
        assert len(winners)==64
        (work/'locked.json').write_text(json.dumps(dict(order=history,n=h['n']+ma.n,winners=winners)),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)