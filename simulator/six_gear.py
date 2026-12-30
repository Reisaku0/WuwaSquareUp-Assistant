"""Challenge-specific gear trials. No inventory or login is read."""
from pressure import *
TARGETS=(35,60,47,24,41,28)
def load_old(work):
    doc=data(HERE,'focus_baseline.json')
    return {r['index']:r for r in doc['battles']},doc['order']
def profile(r,key='build'):
    return (build_from_names(r[key]),r['policy' if key=='build' else 'specialPolicy'],tuple(r['tune' if key=='build' else 'specialTune']))
def early(i):
    return (6,13,22,0,2,16,25,9,4,7,11,14,18,20,23,27,31,33)+((35,36,38,40,42,45) if i==47 else ())
def run(work):
    rows,order=load_old(work)
    tactics=[profile(rows[j])[1:] for j in TARGETS]+[profile(rows[35],'special')[1:]]+[(j,NORM) for j in (0,1,3,5,6,7,8,9)]
    out={}
    with Machine(8) as ma:
        tr=Trials(ma,544089)
        for i in TARGETS:
            r=rows[i];k=r['rank']
            u=profile(r)
            available=early(i) if i in (35,47) else tuple(j for j in order if j not in (i,63))
            # Independently observed Deep Rock and amplification sets. No shop assumed.
            dice=[(4,9,33,36,38,40),(4,9,33,35,36,38),(9,10,10,33,33,38),(9,10,10,33,38,38),
                  (9,10,10,33,35,38),(9,10,10,18,33,38),(9,10,10,33,38,39),(9,10,10,38,39,39)]
            pairs=[(1,27),(4,27),(21,27),(6,21),(4,6),(1,4)]
            if k>=6:pairs=[(6,15,21),(7,15,21),(4,6,21),(6,21,27)]
            starts=[profile(r)[0],profile(r,'special')[0],J,K,F,A,*VIDEO]
            starts.extend((c,d,item) for c in ([1] if i==60 else [2,3,4]) for d in dice for item in (pairs[:1] if i==60 else pairs))
            extras=available+(32,43,49,61,15,34)
            trial=[(b,u[1],u[2]) for b in dict.fromkeys(starts) if reachable(b,extras,k)]
            trial.append(u)
            rate=tr.race([(i,k)],trial,4902,35136)
            print('prior',i,next(v for _,x,v in rate if x==u), 'observed',[(x[0],v) for _,x,v in rate[:2]],flush=True)
            banks=[]
            for c in ({35:[3,4,2],47:[4,3,5],60:[2],24:[4,3],41:[4],28:[4]}[i]):
                pool=[b for b in starts if reachable(b,available,k)]
                f=combined(tr,[(i,k)],available,pool,tactics,620,8,c)
                banks.extend(f)
            out[i]=sorted(banks,reverse=True)[:15]
            print('fit',i,out[i][0][1][:2],out[i][0][2],ma.n,flush=True)
            (work/'gear3.json').write_text(json.dumps(dict(n=ma.n,banks=out)),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
