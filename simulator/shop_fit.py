"""Re-evaluate shop alternatives with lookahead, then fit a policy for each finalist."""
from shop_search import *
from six_freeze import rerank

def controls(i):
    from_bank=[profile(ALL[j])[1:] for j in (i,35,47,28,41,24,39)]
    old=profile(load_old(None)[0][i])
    return list(dict.fromkeys([(a,t[:48]) for a,t in from_bank]+[old[1:],(7,v3(NORM)),(8,v3(NORM))]))

def variations(i,early):
    (core,d,g),a,t=profile(ALL[i])
    kits=[(core,d)]
    if i==35:
        kits.extend((c,tuple(sorted((9,10,10,m,38,38)))) for c,m in ((3,33),(3,18),(4,13),(4,33),(2,33)))
    if i==47:
        kits.extend((4,tuple(sorted((9,10,10,m,38,38)))) for m in (39,33,13))
        kits.extend([(4,(9,10,10,13,38,39)),(3,(9,10,10,33,38,38))])
    if i==28:
        kits.extend((4,tuple(sorted((9,10,10,m,38,38)))) for m in (39,33,11))
        kits.extend((4,(9,10,10,m,38,39)) for m in (39,33))
    if i==41:
        kits.extend((4,q) for q in [(4,9,11,38,39,39),(4,9,11,38,38,39),(4,9,38,38,39,39),
                       (9,11,13,38,39,39),(9,10,10,38,39,39),(4,9,10,10,39,39)])
    if i==60:
        kits.extend((4,tuple(sorted((9,10,10,m,38,38)))) for m in (4,11,33,39))
        kits.extend([(4,(4,9,10,10,33,38)),(4,(9,10,10,33,38,39))])
    builds=[(c,die,g) for c,die in kits]
    if i!=60:
        for c,die in kits[:4]:
            for item in SHOP:
                for rest in itertools.combinations(g,len(g)-1):
                    builds.append((c,die,tuple(sorted((*rest,item)))))
            for item in (16,18,25,26):
                for rest in itertools.combinations(g,len(g)-2):
                    builds.append((c,die,tuple(sorted((*rest,item,28)))))
    for _,u,_ in early[str(i)][:12]:builds.append(unpack(u)[0])
    for b in dict.fromkeys(builds):
        market(i,b)
        yield b

def race_full(tr,i,builds):
    k=ALL[i]['rank']
    ranked=[]
    for h in range(0,len(builds),12):
        batch=builds[h:h+12]
        pop=[(b,a,t) for a,t in controls(i) for b in batch]
        check=tr.race([(i,k)],pop,1830,6632001)
        unique={}
        for _,u,_ in check:unique.setdefault(u[0],u)
        ranked+=tr.race([(i,k)],list(unique.values()),10200,6632183)
        ranked.sort(reverse=True)
        print('lookahead',i,h+len(batch),'/',len(builds),ranked[0][1][0],ranked[0][2],tr.ma.n,flush=True)
    return ranked

def finalists(i,ranked):
    original=profile(ALL[i])[0]
    best=[u[0] for _,u,_ in ranked if any(market(i,u[0]))]
    top=best[:3]
    if i==35:
        top.extend([(3,(9,10,10,33,38,38),(21,27)),(3,original[1],(21,28))])
    if i in (47,41,28):
        # Always give the strongest single exchange on the old dice a separate fit.
        top+=next(([b] for b in best if b[1]==original[1] and len(market(i,b)[1])==1),[])
        top+=next(([b] for b in best if b[1].count(38)==2),[])
    return list(dict.fromkeys(top))

def optimize(tr,i,ranked):
    k=ALL[i]['rank']
    options=[profile(ALL[i])]
    for b in finalists(i,ranked):
        init=controls(i)+[u[1:] for _,u,_ in ranked[:5]]
        fits=tune(tr,i,k,b,init,turns=12,width=270)
        options.extend(u for _,u,_ in fits[:3])
        options.extend(u for _,u,_ in ranked if u[0]==b)
    final=rerank(tr.ma,i,k,options,2532301,n=72000)
    final.sort(key=lambda z:z[2][0],reverse=True)
    print('fitted',i,final[0][1][0],final[0][2],tr.ma.n,flush=True)
    return final

def fit(work):
    early=data(work,'sweep4.json')['results']
    results={}
    with Machine(8) as ma:
        tr=Trials(ma,512711)
        for i in FIVE:
            builds=list(variations(i,early))
            ranked=race_full(tr,i,builds)
            results[i]=dict(ranked=ranked,best=optimize(tr,i,ranked) if i!=60 else [])
            (work/'fit4.json').write_text(json.dumps(dict(n=ma.n,results=results)),'utf8')

def close_calls(work):
    # Sweep odd-biased dice and the two-turn bonus for attrition. Refit Joyce's
    # two-stage policies on the same inventory, including the +400 HP option.
    prior=data(work,'fit4.json')['results']
    out={}
    with Machine(8) as ma:
        tr=Trials(ma,651252)
        for i in (28,47):
            k=ALL[i]['rank']
            if i==28:
                bag={x:supply(i)[0][x] for x in (4,5,11,13,33,38,39)}
                decks=[tuple(sorted((9,10,10)+v)) for v in dice_sets(bag,3)]
                accessories=[(21,26,27),(21,22,26)]
            else:
                bag={x:supply(i)[0][x] for x in (12,13,18,33,35,38,39)}
                decks=[tuple(sorted((9,10,10)+v)) for v in dice_sets(bag,3)]
                accessories=[(21,28)]
            builds=list(itertools.product([4],decks,accessories))
            for b in builds:market(i,b)
            ranked=race_full(tr,i,builds)
            top=[unpack(u) for _,u,_ in prior[str(i)]['best'][:3]]
            candidates=top+[u for _,u,_ in ranked[:8]]
            keep=[u[0] for _,u,_ in ranked[:3]]
            if i==28:keep.append((4,(9,10,10,11,33,33),(21,26,27)))
            keep.append(top[0][0])
            for b in dict.fromkeys(keep):
                init=controls(i)+[u[1:] for u in candidates]
                improved=tune(tr,i,k,b,init,turns=15,width=315)
                candidates.extend(u for _,u,_ in improved[:3])
            final=rerank(ma,i,k,candidates,1983207,n=132000)
            final.sort(key=lambda z:z[2][0],reverse=True)
            print('attrition',i,final[0][1][0],final[0][2],ma.n,flush=True)
            out[i]=final
            (work/'final4.json').write_text(json.dumps(dict(n=ma.n,results=out)),'utf8')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    work=ap.parse_args().work
    fit(work)
    close_calls(work)
