"""Freeze feasible route, reserved fallback and lobby-specific loadouts before validation."""
from six_combos import *

def rerank(ma,i,k,options,seed,n=48000):
    options=list(dict.fromkeys(options))
    batch=[job(i,k,b,a,3000,seed,tune=t,offset=off) for b,a,t in options for off in range(0,n,3000)]
    result=iter(batched(ma,batch))
    scores=[]
    for u in options:
        trial=list(itertools.islice(result,n//3000))
        win=sum(v['wins'] for v in trial)/n
        floor=min(sum(v['scenarioWins'][j] for v in trial) for j in range(3))*3/n
        count=sum(v['rolls'] for v in trial)/n
        scores.append((win+.105*floor-.00023*count,u,(round(win,5),round(floor,5),round(count,2))))
    return sorted(scores,reverse=True)
def run(work):
    rows,order=load_old(work)
    doc=data(work,'combos3.json')
    tuned=data(work,'tunings3.json')['results']
    order=[i for i in order if i!=28]
    order.insert(order.index(63),28) # final gear has been earned; no extra loadout
    assignments={16:W,25:W,35:SUPPORT,9:SUPPORT,24:R3,39:R3,41:R3,28:F,47:J,60:K}
    labels={35:'brandon',24:'stone',41:'gray',28:'frank',47:'joy',60:'tash',39:'radio'}
    winners={}
    with Machine(8) as ma:
        tr=Trials(ma,437836)
        past=[]
        for src in order:
            for i in sorted(covered([src])-covered(past)):
                row=rows[i]
                k=row['rank']
                orig=profile(row)
                b=assignments.get(src,orig[0])
                if not reachable(b,tuple(past),k):raise ValueError((i,k,b))
                use=orig
                alt=(b,row['retry'],tuple(row['retryTune']))
                special=profile(row,'special')
                if src in assignments:
                    ctrls=[orig[1:],alt[1:],special[1:]]+[profile(rows[j])[1:] for j in (16,25,35,47,24,28,41,60,39)]
                    ctrls+=[(a,NORM) for a in range(10)]
                    if i in labels:
                        ctrls+=[unpack(u[1])[1:] for u in tuned[labels[i]]]
                        ctrls+=[unpack(u[1])[1:] for u in doc['results'].get(str(i),[])[:5]]
                    candidates=list(dict.fromkeys((b,a,t) for a,t in ctrls))
                    if i in (35,47,41,28):
                        extra=tune(tr,i,k,b,[u[1:] for u in candidates],turns=11,width=276)
                        candidates+=[u for _,u,_ in extra]
                    if i==60:candidates+=[(K,6,v3(orig[2])+(1,))]
                    waves=tr.race([(i,k)],list(dict.fromkeys(candidates)),6000,919001)
                    pool=[u for _,u,_ in waves[:7]]
                    if orig[0]==b:pool.append(orig)
                    if i in labels:pool.append((b,*unpack(tuned[labels[i]][0][1])[1:]))
                    if i==60:pool.append(candidates[-1])
                    scores=rerank(ma,i,k,pool,919002,69000 if i in TARGETS else 21000)
                    best,use,stats=scores[0]
                    alt=next((u for p,u,_ in scores if u[1]!=use[1] and p>best-.002),use)
                    special=use
                    print('locked',i,b[0],use[1],len(use[2]),stats,ma.n,flush=True)
                if not reachable(special[0],tuple(past),k):special=use
                winners[i]=dict(rank=k,chosen=use,reserve=alt,special=special)
            past.append(src)
        assert set(winners)==set(range(64))
        assert len({winners[i]['chosen'][0] for i in order if winners[i]['chosen'][0]!=BASE})<=7
        (work/'focus.json').write_text(json.dumps(dict(n=ma.n+doc['n'],order=order,winners=winners)),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
