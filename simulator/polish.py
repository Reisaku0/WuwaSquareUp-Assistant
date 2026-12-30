"""Targeted races for difficult stages with immutable independent evaluation seeds."""
from race import *
import itertools
def unpack(key):
    b,a,t=key
    return freeze(b),a,tuple(t)
def run(work):
    data=json.loads((work/'races.json').read_text('utf-8'))
    groups=data['groups'];opts=tactics(work)
    r=random.Random(8946882)
    end=[unpack(row[1]) for row in groups['end']]
    winners={}
    with Machine(8) as m:
        tr=Trials(m,94023)
        late=tuple(i for i in UNIQUE if i!=63)
        # Explore combinations around the 3-die copy + twin obsidian finish. Also
        # compare unpaired utility dice and a recovery-focused build.
        decks=set()
        pool=(3,4,5,6,7,8,11,12,13,16,18,33,33,36,38,39,39,40,40)
        for x in itertools.combinations(pool,3):
            decks.add(tuple(sorted((9,10,10,*x))))
        for x in itertools.combinations(pool,3):
            if 11 not in x and 13 not in x:
                decks.add(tuple(sorted((9,11,13,*x))))
        trinkets=[(6,15,21),(6,21,34),(6,21,27),(15,21,27),(6,15,27),(6,21,22),(6,21,29),
                  (4,6,21),(4,21,34),(15,21,34),(6,27,34),(21,22,27),(15,21,22)]
        first=[]
        for d in sorted(decks):
            if not reachable((4,d,()),late,7):continue
            for j in range(2):
                b,a,t=end[j]
                first.append(((4,d,trinkets[j]),a,t+(1.,)))
        ranked=tr.race([(63,7)],first,225,42094)
        best_d=list(dict.fromkeys(u[0][1] for _,u,_ in ranked[:100]))[:65]
        for b,a,t in end:
            if b[1] not in best_d:best_d.append(b[1])
        pop=[((4,d,s),a,t+(1.,)) for d in best_d for s in trinkets for _,a,t in end[:2]]
        ranked=tr.race([(63,7)],pop,285,42095)
        print('cross',ranked[0],m.n,flush=True)
        top=[x[1] for x in ranked[:54]]
        for wave in range(7):
            pool=set(top)
            while len(pool)<505:
                b,a,t=r.choice(top)
                t=shake(r,t[:12])+(r.choice((0.,.4,1.,1.2,2.0,3.)),)
                if r.random()<.25:b=(4,r.choice(best_d),b[2])
                if r.random()<.28:b=(4,b[1],r.choice(trinkets))
                if r.random()<.22:a=r.randrange(5,10)
                pool.add((b,a,t))
            ranked=tr.race([(63,7)],sorted(pool),270,42200+wave)
            top=[x[1] for x in ranked[:32]]
        ranked=tr.race([(63,7)],top+[(b,a,t+(1.,)) for b,a,t in end],3600,42554)
        winners['end']=tr.race([(63,7)],[u for _,u,_ in ranked[:10]],15000,42555)
        print('end',winners['end'][0],m.n,flush=True)
        for name,ev,seed,core in [('blind',[(60,7)],'tower',2),('gate',[(35,4)],'gate',3),
                                  ('joy',[(47,5)],'strong',4),('health',[(55,6)],'strong',4),
                                  ('hazard',[(28,7),(41,7)],'cross',4),('swap',[(30,7)],'dance',5)]:
            base=[freeze(row[1][0]) for row in groups[seed]]
            done=late
            if name=='gate':done=(0,2,4,6,7,9,11,13,16,18,22,25)
            if name=='joy':done=(0,2,4,6,7,9,11,13,16,18,22,25,35)
            if name=='health':done=(0,2,4,6,7,9,11,13,16,18,22,25,35,47)
            done=tuple(i for i in done if i not in [j for j,k in ev])
            best=combined(tr,ev,done,base+[BASE2,NOCORE,BRIDGE,VIDEO[1],DANCE],opts,400,6,core)
            winners[name]=best
            print(name,best[0][1][:2],best[0][2],m.n,flush=True)
            (work/'polish.json').write_text(json.dumps(dict(n=data['n']+m.n,results=winners)),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)