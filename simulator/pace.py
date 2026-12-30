"""Remove unnecessary rerolls only when paired checks preserve first-clear rates."""
from pressure import *

def run(work):
    doc=data(work,'ready.json')
    schedule=doc['order']
    t,r,m,n=load(work)
    with Machine(8) as ma:
        tr=Trials(ma,247512)
        # Protect high-variance bosses and all weak matchups.
        targets=[i for i in schedule if i not in BOSSES and i not in (24,28,41,60)]
        stream={}
        for i in targets:
            w=doc['winners'][str(i)]
            b,a,u=unpack(w['chosen'])
            reduced=[(b,pi,ctrl) for pi,ctrl in t[::3]]
            for cost in (70,140,240,365,480):
                for p,c in [(a,u),(6,NORM)]:
                    y=list(c)
                    for j in (0,1,2,3,6):
                        y[j]=min(1490,max(-1490,y[j]-cost))
                    reduced.append((b,p,tuple(y)))
            stream[i]=list(dict.fromkeys([(b,a,u)]+reduced))
        def test(stream,n,seed):
            jobs=[job(i,doc['winners'][str(i)]['rank'],b,a,n,seed,tune=u)
                  for i,table in stream.items() for b,a,u in table]
            rr=iter(batched(ma,jobs))
            return {i:[(v,r['wins']/n,r['ticks']/max(1,r['wins']),r['rolls']/max(1,r['wins']),
                           min(r['scenarioWins'])*3/n) for v,r in zip(table,itertools.islice(rr,len(table)))]
                    for i,table in stream.items()}
        preliminary=test(stream,1422,551069)
        finalists={}
        for i,table in preliminary.items():
            v,p,s,l,f=table[0]
            if p<.963:continue
            pool=[z for z in table[1:] if z[1]>=max(.955,p-.012) and z[2]<s*.976 and z[3]<l]
            pool.sort(key=lambda z:z[2]-1200*z[1]-150*z[4])
            if pool:finalists[i]=[v]+[x[0] for x in pool[:5]]
        wins=test(finalists,19998,551070)
        for i,table in wins.items():
            v,p,s,l,f=table[0]
            keep=[z for z in table[1:] if z[1]>=max(.96,p-.0025) and z[2]<s*.978 and z[3]<l and z[4]>=f-.005]
            if keep:
                nx,pr,c,rolls,floor=min(keep,key=lambda z:z[2]-2000*z[1]-200*z[4])
                w=doc['winners'][str(i)]
                w['chosen']=nx
                w['reserve']=v
                print(i,round(p,4),round(pr,4),round(l,2),round(rolls,2),flush=True)
        print('pace trials',ma.n)
        doc['n']+=ma.n
        (work/'final.json').write_text(json.dumps(doc),'utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    run(ap.parse_args().work)
