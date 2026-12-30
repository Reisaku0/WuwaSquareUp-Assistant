"""Sweep interchangeable drops, and prefer presets that cover more than one opponent."""
from six_tune import *
import itertools
W=(4,(9,12,13,18,33,38),(1,27))
def variants(i,k,prior):
    if i in (24,41):
        pool=[(4,9,11,13,39,39),(4,9,11,38,39,39),(4,9,11,33,39,39),(4,5,9,11,39,39),
              (5,9,11,13,39,39),(4,9,11,39,39,40),(4,9,10,10,39,39),(9,10,10,11,39,39)]
        charms=[4,5,6,7,11,13,15,21,22,27,29,34]
    elif i in (28,47):
        pool=[(9,10,10,33,38,39),(9,10,10,38,39,39),(4,9,10,10,38,39),(9,10,10,13,38,39),
              (9,10,10,33,33,38),(9,10,10,11,38,39),(9,10,10,11,33,38),(9,10,10,13,33,38),
              (4,9,10,10,33,38),(5,9,10,10,38,39)]
        charms=[4,6,7,11,15,21,22,23,24,27,29,34]
    else:
        pool=[(9,10,10,c,33,38) for c in (4,7,12,13,18,35,36,39)]
        charms=[1,2,3,4,6,7,9,14,21,27,30]
    for dice in pool:
        for items in itertools.combinations(charms,2 if k<6 else 3):
            b=(3 if i==35 else 4,dice,items)
            if reachable(b,prior,k):yield b
def run(work):
    doc=data(work,'tunings3.json');rr=doc['results']
    rows,order=load_old(work)
    results={}
    with Machine(8) as ma:
        tr=Trials(ma,876142)
        for i,label,alt in [(41,'gray','gray2'),(28,'frank','alt28'),(47,'joy','alt47'),(35,'brandon','simple'),(24,'stone','gray')]:
            r=rows[i];k=r['rank']
            prior=early(i)+(10,8) if i in (35,47) else tuple(j for j in order if j not in (63,i))
            search=list(variants(i,k,prior))
            orig=profile(r)
            controls=[orig[1:],*(unpack(rr[name][0][1])[1:] for name in (label,alt))]
            controls=[(p,v[:30]) for p,v in controls]
            pool=[(b,p,t) for b in search for p,t in controls]
            top=tr.race([(i,k)],pool,375,554905)
            uniq={}
            for s,u,v in top:uniq.setdefault(u[0],u)
            top=tr.race([(i,k)],list(uniq.values())[:75],1920,554906)
            first=[u for _,u,_ in top[:10]]
            first.extend([orig,unpack(rr[label][0][1]),unpack(rr[alt][0][1])])
            checked=tr.race([(i,k)],first,13200,554907)
            results[i]=checked
            print(i,len(search),[(u[0],v) for _,u,v in checked[:3]],ma.n,flush=True)
            (work/'combos3.json').write_text(json.dumps(dict(n=ma.n+doc['n'],results=results)),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
