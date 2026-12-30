"""Dedicated late-stage search. Keep the original route; unlocks must precede the duel."""
from route_search import *
def main(work):
    src=json.loads((work/'recommend.json').read_text('utf8'))
    prev=[];rng=random.Random(713589)
    with Machine(8) as ma:
        for i,k,build in src['route']:
            if i in (60,63):
                r=src['details'][str(i)]
                anchors=[(freeze(build),r[0]),(freeze(r[2]),r[3])]
                last=anchors
                for wave in range(3):
                    last=evolve(ma,rng,[(i,k)],tuple(prev),k,
                                1350 if i==63 else 490,7,77160+10*wave,last[:24]+anchors)
                    anchors+=last[:12]
                    print('wave',wave,i,last[:1],ma.n,flush=True)
                opts=sorted({(kit,p) for kit,_ in anchors for p in range(5)})
                top=score(ma,opts,[(i,k)],3300,79162)
                final=score(ma,[(b,a) for _,b,a in top[:7]]+anchors[:2],[(i,k)],15000,75512)
                print('late',i,final[:3],ma.n,flush=True)
                _,kit,policy=final[0]
                src['details'][str(i)]=[r[0],r[1],kit,policy]
            prev.append(i)
        src['training']+=ma.n
    (work/'finalists.json').write_text(json.dumps(src),'utf8')
if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--work',type=Path,required=True)
    main(args.parse_args().work)