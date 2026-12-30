"""Offline shop experiment. Never treats an exchange as a route reward."""
from six_tune import *
from offline import ALL, PLAN

FIVE=(35,47,41,28,60)
SHOP=(16,18,25,26,28)
def supply(i):
    r=ALL[i]
    assert PLAN['order'][r['order']-1]==i
    return inventory(frozenset(PLAN['order'][:r['order']-1]))

def market(i,b):
    c,d,g=b
    owned,items,cores=supply(i)
    extras=Counter(d)-Counter(owned)
    if (c not in cores or c==7 or not extras<=Counter({38:1}) or
        any(d.count(x)==1 for x in PAIR) or not set(g)<=set(items).union(SHOP)):
        raise ValueError((i,b))
    job(i,ALL[i]['rank'],b,0,1,1)
    return (38,)*extras[38],tuple(sorted(set(g)-set(items)))

def dice_sets(owned,n=6):
    # Optional extra copy in addition to earned drops, subject to the normal cap.
    counts=Counter(owned)
    counts[38]+=1
    keys=sorted(counts)
    def visit(j,need,red):
        if not need:
            yield ()
            return
        if j==len(keys):return
        die=keys[j]
        cap=min(need,counts[die],rules.dice[80893000+die].max_count)
        if die in RED:cap=min(cap,1-red)
        for a in range(cap+1):
            if a==1 and die in PAIR:continue
            for rest in visit(j+1,need-a,red+a*(die in RED)):
                yield (die,)*a+rest
    yield from visit(0,n,0)

def early_shop(i):
    d,g,c=supply(i)
    return list(itertools.product(c,dice_sets(d),itertools.combinations(sorted(g+list(SHOP)),2)))

def shortlist(scored,size,per_group):
    chosen=dict.fromkeys(u[0] for _,u,_ in scored[:size])
    seen=Counter()
    for _,(b,a,t),_ in scored:
        c,d,g=b
        tags=[(c,d.count(38)==2),(d.count(38)==2,tuple(x for x in g if x in SHOP))]
        for tag in tags:
            if seen[tag]<per_group:chosen[b]=None
            seen[tag]+=1
    return list(chosen)

def screen(tr,i,pool):
    r=ALL[i];k=r['rank']
    orig=profile(r)[0]
    _,a,t=profile(load_old(None)[0][i])
    print('pool',i,len(pool),flush=True)
    for stage,(n,keep,width) in enumerate([(48,2600,25),(243,350,6),(1200,46,2),(5100,7,1)]):
        ranked=[]
        for h in range(0,len(pool),2048):
            pop=[(b,a,t[:30]) for b in pool[h:h+2048]]
            ranked.extend(tr.race([(i,k)],pop,n,4820321+stage))
        ranked.sort(reverse=True)
        pool=shortlist(ranked,keep,width)
        if orig not in pool:pool.append(orig)
        print('stage',i,n,len(pool),ranked[0][1][0],ranked[0][2],tr.ma.n,flush=True)
    return ranked

def remaining(i):
    d,g,c=supply(i)
    (core,dice,items),_,_=profile(ALL[i])
    if i==60:
        # Only another dark green is new. 40117 ignores all equipped items.
        return [(core,tuple(sorted(v+(38,38))),items)
                for v in dice_sets(d,4) if 38 not in v]
    sets=[t for t in itertools.combinations(sorted(g+list(SHOP)),3) if set(t).intersection(SHOP)]
    alternatives={41:[dice,(5,9,11,13,39,39),(4,9,11,38,39,39),(4,9,11,38,38,39),
                         (4,9,10,10,39,39),(4,9,11,13,38,39)],
                  28:[dice,(9,10,10,33,33,38),(9,10,10,38,39,39),(9,10,10,11,38,38),
                         (9,10,10,33,38,38),(9,10,10,38,38,39)]}
    decks=alternatives[i]
    for v in decks:market(i,(core,v,items))
    return list(itertools.product([core],decks,sets))

def run(work):
    results={}
    with Machine(8) as ma:
        tr=Trials(ma,147275)
        for i in FIVE:
            results[i]=screen(tr,i,early_shop(i) if i in (35,47) else remaining(i))
            (work/'sweep4.json').write_text(json.dumps(dict(results=results,n=ma.n)),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
