"""Use a sixth preset only if it improves previously weak difficult encounters."""
from stages import *
from route_search import complete
def run(work):
    t,race,pol,n=load(work)
    old=json.loads((work/'stages.json').read_text('utf8'))
    route,extra=schedule()
    keys={i:k for i,k,b in route}
    lead=[i for i,k,b in route if b not in (K,F)]
    before=set(lead+[1,5,8,10,12,15,17,21,26,30,34,37,43,44,46,48,50,53,54,61,62])
    late=sorted(covered(before))
    targets=[24,28,39,41]
    with Machine(8) as ma:
        tr=Trials(ma,927456)
        base=[A,J,K,F,BASE3,VIDEO[1],*(freeze(v[1][0]) for group in ['trio','cross','end'] for v in race[group][:4])]
        base+=[(4,(9,10,10,11,39,39),(6,15,21)),(4,(9,10,10,11,13,39),(6,15,21)),(3,(2,3,5,6,33,38),(6,21,32))]
        banks={}
        for i in targets+[35,47,60]:
            k=keys[i]
            done=tuple(late)
            if i in (35,47):done=(0,2,6,9,13,16,22,25)+((35,) if i==47 else ())
            b0=next(b for j,_,b in route if j==i)
            banks[i]=combined(tr,[(i,k)],done,base+[b0],t,495,7,4 if i in (28,39,41,47) else 2 if i==60 else 3)
            print('specific',i,banks[i][0][1][:2],banks[i][0][2],ma.n,flush=True)
        pool=list(dict.fromkeys([b for b in base if reachable(b,tuple(late),7)]+
                     [u[0] for i in targets for _,u,_ in banks[i][:5]]))
        fits={}
        for i in targets+[60]:
            controls=[x[1][1:] for x in banks[i][:4]]+[x for x in t[::4]]
            ranked=tr.race([(i,7)],[(b,a,tune) for b in pool for a,tune in controls],777,437211)
            seen=set();top=[]
            for _,u,_ in ranked:
                if u[0] in seen:continue
                seen.add(u[0]);top.append(u)
            fin=tr.race([(i,7)],top,5550,447212)
            fits[i]={u[0]:(p,u,w) for p,u,w in fin}
        def gain(b):
            return sum(max(0, fits[i][b][0]-fits[i][K][0]) for i in fits)
        chosen=max(pool,key=gain)
        print('sixth',chosen,[(i,fits[i][chosen][2],fits[i][K][2]) for i in fits],flush=True)
        result=dict(n=old['n']+ma.n,kit=chosen,banks=banks,estimates={i:[v[chosen],v[K],v[F]] for i,v in fits.items()})
        (work/'hard.json').write_text(json.dumps(result),'utf-8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)