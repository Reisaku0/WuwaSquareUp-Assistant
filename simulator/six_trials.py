"""Compare the guide builds using the corrected NPC and the same simulated streams."""
from six_gear import *
DEFAULT=(.9,0.,0.,0.,.6,125,220,120,70,15,-25,0,0,10,0,-40,0,0)
SCALE=(.18,.17,.15,.18,.3,175,180,150,95,100,80,75,40,100,80,110,100,95)
COEFS=SCALES+SCALE
def v3(t):
    return extended(t)+DEFAULT if len(t)<48 else t
def kits(i,b):
    opts=[b]
    if i==35:
        opts+=[(3,b[1],(21,27)),(3,(9,10,10,33,36,38),(21,27)),(3,(9,10,10,33,33,38),(21,27)),
               (3,(9,10,10,33,38,38),(21,27)), (2,(9,10,10,33,33,38),(4,10)),
               (3,(2,4,6,7,8,38),(21,27)),(2,(4,9,33,36,38,40),(1,4)),
               (3,(4,9,10,10,33,38),(21,27)), (3,(9,10,10,33,38,39),(21,27))]
    elif i==47:
        opts.extend((4,d,g) for d in [(9,10,10,38,39,39),(9,10,10,33,38,39)] for g in [(21,27),(6,21),(4,21)])
    elif i==60:
        opts.extend((4,d,b[2]) for d in [(4,9,33,35,36,38),(9,10,10,33,38,38),(9,10,10,18,33,38),
                    (4,9,10,10,33,38),(9,10,10,16,33,38),(9,10,10,33,35,38),(9,10,10,33,36,38)])
    elif i in (24,41):
        opts.extend((4,d,g) for d in [b[1],(5,9,11,39,39,40),(5,9,11,33,39,39),(4,9,11,13,39,39)]
                    for g in [(7,11,15),(7,11,21),(7,15,21),(6,15,21)])
    elif i==28:
        opts+=[F,(4,(5,9,10,10,38,39),(15,21,22)),(4,(9,10,10,33,38,39),(15,21,22)),
                (4,(9,10,10,33,38,38),(15,21,22)),(4,(9,10,10,38,39,39),(7,15,21))]
    return list(dict.fromkeys(opts))
def run(work):
    rows,order=load_old(work)
    doc=data(work,'gear3.json')
    result={}
    with Machine(8) as ma:
        tr=Trials(ma,476490)
        for i in (60,47,24,41,28,35):
            r=rows[i];k=r['rank']
            b,a,t=profile(r)
            bank=[unpack(u) for _,u,_ in doc['banks'][str(i)][:2]]
            controls=[(a,t),(a,v3(t)),(a,extended(t)+(1,0,0,0,.7,0,300,100,0,0,-15,0,0,0,0,0,0,0))]
            controls+=[(a,u) for _,a,u in bank]
            controls+=[(a,v3(u)) for _,a,u in bank]
            if i==35:controls.append(profile(r,'special')[1:])
            grid=[(build,pi,v) for build in kits(i,b) for pi,v in controls]
            ranked=tr.race([(i,k)],grid,4725,163354)
            unique={}
            for e in ranked:unique.setdefault(e[1][0],e)
            final=tr.race([(i,k)],[e[1] for e in unique.values()]+[(b,a,t)],20100,163358)
            print('best',i,[(x[0],v,len(x[2])) for _,x,v in final[:3]],ma.n,flush=True)
            result[i]=final
            (work/'kits3.json').write_text(json.dumps(dict(results=result,n=ma.n+doc['n'])),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
