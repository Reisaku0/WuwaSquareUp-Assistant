"""Prune expensive dependencies. Refit the shared late preset with paired comparisons."""
from pressure import *

def run(work):
    z=data(work,'pressure.json')
    first=data(work,'locked.json')
    picks=z['winners']
    R=unpack(picks['24']['chosen'])[0]
    with Machine(8) as ma:
        tr=Trials(ma,629026)
        def save(i,rows,special=True):
            w=picks[str(i)]; best=rows[0]
            if special:w['special']=best[1]
            w['chosen']=best[1]
            w['reserve']=next((u for p,u,_ in rows if u[1]!=best[1][1] and p>best[0]-.009),best[1])
        # The salt die from the same easy win is better here than the iron one.
        for i,kit,rows in z['checks'][:3]:
            save(i,rows)
        picks['35']['special']=z['checks'][3][2][0][1]
        # Only use items from verified early drops. The common set must work for
        # both high-cost selections and the hard 25% cap.
        events=[24,41,39]
        before=tuple(z['order'][:z['order'].index(24)])
        alternatives={R}
        for d in (4,5,7,10,12,13,33,38):
            for j in (5,13):
                dice=list(R[1]);dice[dice.index(j)]=d
                for items in itertools.combinations([4,6,7,15,21,29,34],3):
                    if 21 not in items:continue
                    b=(4,tuple(sorted(dice)),items)
                    if reachable(b,before,7):alternatives.add(b)
        scores={}
        for i in events:
            src=[unpack(x[str(i)][label]) for x in (picks,first['winners']) for label in ('chosen','reserve')]
            grid=sorted(set((b,a,u) for b in alternatives for _,a,u in src))
            grid=tr.race([(i,7)],grid,1002,884144)
            unique={}
            for _,u,_ in grid:unique.setdefault(u[0],u)
            scores[i]=unique
        def grade(b,table):
            vals=[table[i][b][2][0] for i in events]
            return sum(vals)+.75*min(vals)+.8*sum(min(.903,p) for p in vals)
        def measure(alts,seed,n):
            out={}
            for i in events:
                rows=tr.race([(i,7)],[scores[i][b] for b in alts],n,seed)
                out[i]={u[0]:(p,u,r) for p,u,r in rows}
            return out
        scores0=measure(sorted(alternatives),884211,2499)
        shortlist=sorted(alternatives,key=lambda b:(grade(b,scores0),b),reverse=True)[:12]
        board=measure(sorted(set(shortlist+[R])),884212,17700)
        best=max(board[24],key=lambda b:grade(b,board))
        if grade(best,board)<grade(R,board)+.007:best=R
        print('preset',best,[board[i][best][2] for i in events],'before',[board[i][R][2] for i in events],flush=True)
        for i in events:
            w=picks[str(i)]
            bases=[scores[i][best]]+[(best,a,u) for _,a,u in map(unpack,[w['chosen'],w['reserve'],first['winners'][str(i)]['chosen']])]
            res=evolve(tr,i,7,best,bases)
            top=list(dict.fromkeys([u for _,u,_ in res]+bases))
            rows=tr.race([(i,7)],top,31500,887851)
            save(i,rows)
            print(i,rows[0][2],ma.n,flush=True)
            # On the easy version of these fights, use the same staged preset.
            if best!=R:
                j=next(iter(covered([i])-{i}))
                w=picks[str(j)]
                pool=[(best,a,u) for _,a,u in map(unpack,[w['chosen'],w['reserve']])]+top[:3]
                save(j,tr.race([(j,7)],list(dict.fromkeys(pool)),7200,887852))
        # Refine the shortest path through the remaining weak opponents.
        for i in (35,47,60,63,28):
            w=picks[str(i)];b,a,t=unpack(w['chosen'])
            bases=list(dict.fromkeys((b,a,t) for _,a,t in map(unpack,[w['chosen'],w['reserve'],w['special'],first['winners'][str(i)]['chosen']])))
            res=evolve(tr,i,w['rank'],b,bases)
            top=list(dict.fromkeys([u for _,u,_ in res]+bases))
            rows=tr.race([(i,w['rank'])],top,33000,887853)
            save(i,rows,special=i!=35)
            print(i,rows[0][2],ma.n,flush=True)
        z['n']+=ma.n
        del z['checks']
        (work/'ready.json').write_text(json.dumps(z),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
