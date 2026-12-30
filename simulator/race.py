"""Joint gear/policy search with elites retained across waves and new random streams."""
from specialize import *
from itertools import combinations
def tactics(work):
    raw=json.loads((work/'tactics.json').read_text('utf8'))
    return [(a,tuple(tune)) for rows in raw['options'] for _,(_,a,tune),_ in rows]+[(a,NORM) for a in range(5,10)]

def randomize(tr,ts):
    a,t=tr.r.choice(ts)
    return a,tuple(t)

def shake(r,u):
    return tuple(round(max(-5*s,min(5*s,v+s*.75*r.gauss(0,1))),3)
                 if r.random()<.45 else v for v,s in zip(u,STEPS))

def combined(tr,ev,done,starts,tacs,width=450,cycles=6,core=None):
    k=ev[0][1]
    items,drops,cores=inventory(frozenset(done))
    def valid(b):
        return reachable(b,done,k) and (not core or b[0]==core)
    top=[(b,a,t) for b in starts if valid(b) for a,t in tacs[::3]]
    r=tr.r
    for w in range(cycles):
        candidates=set(top)
        for draw in range(width*8):
            if len(candidates)>=width:break
            prev,a,t=r.choice(top) if top else (None,*randomize(tr,tacs))
            if r.random()<.24:a,t=randomize(tr,tacs)
            if r.random()<.6:t=shake(r,t)
            if prev is None or r.random()<.74:
                b=roll_build(r,done,k,prev if r.random()<.85 else None)
                if core:b=(core,b[1],b[2])
                if prev and r.random()<.42:b=(b[0],prev[1],b[2])
                if prev and r.random()<.30:b=(b[0],b[1],prev[2])
                if prev and r.random()<.3:
                    keep=list(prev[1]);j=r.randrange(6)
                    pool=[i for i in items if i not in PAIR and (i not in RED or RED.isdisjoint(keep)) and keep.count(i)<items[i]]
                    if keep[j] not in PAIR and pool:
                        keep[j]=r.choice(pool);b=(b[0],tuple(sorted(keep)),b[2])
            else:b=prev
            if valid(b):candidates.add((b,a,t))
        ranked=tr.race(ev,sorted(candidates),120,52622+w)
        top=[u for _,u,_ in ranked[:max(12,width//14)]]
    ranked=tr.race(ev,top,1398,17873)
    return tr.race(ev,[u for _,u,_ in ranked[:7]],6300,17874)

def main(work):
    t=tactics(work)
    z=json.loads((work/'tactics.json').read_text('utf8'))
    res={}
    early=(6,13,22,0,2,4,7,9,11,16,25)
    late=tuple(i for i in UNIQUE if i!=63)
    basic=(6,13,22,0,2,11,16)
    presets=[BASE2,BRIDGE,BASE3,NOCORE,DANCE,*VIDEO,
        (4,(9,10,10,12,33,38),(1,27)),(4,(9,10,10,33,36,38),(4,27)),
        (4,(9,10,10,12,13,38),(4,27)),(4,(9,10,10,13,33,38),(21,27)),
        (4,(9,10,10,11,13,38),(6,21,27)),(4,(9,10,10,11,13,38),(6,21,15))]
    with Machine(8) as m:
        tr=Trials(m,48792)
        for name,ev,done,n,cycles,core in [
            ('end',[(63,7)],late,820,9,4),
            ('simple',[(35,4),(47,5)],basic,360,6,4),
            ('strong',[(35,4),(47,5)],early,420,6,4),
            ('tower',[(60,7)],tuple(i for i in late if i!=60),480,6,2),
            ('gate',[(35,4)],early,480,6,None),
            ('cross',[(3,7),(17,7),(28,7)],tuple(i for i in late if i not in (3,17,28)),480,6,4),
            ('dance',[(3,7),(17,7),(28,7)],tuple(i for i in late if i not in (3,17,28)),470,6,5),
            ('trio',[(19,7),(37,7),(46,7)],tuple(i for i in late if i not in (19,37,46)),370,5,4),
            ('start',[(13,2),(22,3)],(6,0,2,4,7),250,5,None)]:
            result=combined(tr,ev,done,presets,t,n,cycles,core)
            print(name,result[0][1][:2],result[0][2],m.n,flush=True)
            res[name]=result
            (work/'races.json').write_text(json.dumps(dict(groups=res,n=m.n+z['n'])),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    main(ap.parse_args().work)