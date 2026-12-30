"""Independent validation. Estimates come from simulated battles, never from a live account."""
from route_search import *
from observations import VIDEO


def stats(r,n):
    return dict(wins=r['wins'],win=round(r['wins']/n,6),byScenario=[round(x/(n//3),5) for x in r['scenarioWins']],
                turns=round(r['turns']/n,3),killInOne=round(r['oneTurn']/n,6),rolls=round(r['rolls']/n,3),
                busts=round(r['busts']/n,3),delay=round(r['ticks']/n,3),timeout=r['draws'])
def validate(ma,store,n,seed):
    route=[(i,k,freeze(b)) for i,k,b in store['route']]
    rec=store['details']
    # Reserve the last free preset for the final three-stage opponent.
    if 'phase1' in store and store.get('dedicated'):
        route=[(i,k,freeze(rec[str(i)][2]) if i==63 else b) for i,k,b in route]
    data={}; prev=[]; jobs=[]
    for order,(src,k,b) in enumerate(route,1):
        if not reachable(b,tuple(prev),k):raise ValueError((src,k,b))
        for i in sorted(covered([src])):
            if i in data:continue
            a,retry,u,s=rec[str(i)]
            u=freeze(u)
            if i==63 and store.get('dedicated'):
                a=s;retry=4 if a!=4 else 2
            if not reachable(u,tuple(prev),k):raise ValueError(('unreachable',i,u,prev))
            row=MATCHES[i];ref=SEEN.get(row['id'])
            data[i]=dict(index=i,id=row['id'],name=row['name'],mode=row['mode'],page=row['page'],
                order=order if i==src else None,rank=k,hp=row['hp'],weather=row['weather'],
                chapter=ref[0] if ref else None,build=build_names(b,RANKS[k-1]['slots']),
                policy=a,retry=retry,special=build_names(u,RANKS[k-1]['slots']),specialPolicy=s)
            for kit,pi in [(b,a),(BASE if k<3 else SECOND,1),(u,s),(b,retry)]:
                jobs.append(job(i,k,kit,pi,n,seed))
        prev.append(src)
    assert len(data)==64 and len({m['name'] for m in data.values()})==43
    checks=list(batched(ma,jobs))
    for idx,(i,row) in enumerate(data.items()):
        for z,kind in enumerate(('auto','reference','tailored','alternative')):
            row[kind]=stats(checks[4*idx+z],n)
    summary={}
    for mode in ('auto','reference','tailored'):
        vals=[data[i][mode] for i,k,b in route]
        summary[mode]=dict(firstWins=round(sum(x['win'] for x in vals),3),
            retries=round(sum(1/x['win']-1 for x in vals),3),
            rolls=round(sum(x['rolls']/x['win'] for x in vals),3),
            runNoLoss=math.prod(x['win'] for x in vals),
            stratumWins=[round(sum(x['byScenario'][i] for x in vals),3) for i in range(3)])
    # Pair the old priority prefix and a "Jessica before Ambrosio" variation.
    old=[6,13,22,1,12,16,35,47,55,63]
    old=list(complete([*old,*(i for i in UNIQUE if i not in BOSSES)]))
    jobs=[];rank=1
    for i in old:
        jobs.append(job(i,rank,BASE if rank<3 else SECOND,1,n,seed))
        if i in BOSSES:rank=min(7,rank+1)
    old_stats=[stats(r,n) for r in ma.run(jobs)]
    summary['previous']=dict(firstWins=sum(x['win'] for x in old_stats),retries=sum(1/x['win']-1 for x in old_stats),
                             rolls=sum(x['rolls']/x['win'] for x in old_stats))
    early=ma.run([job(16,k,SECOND,a,n,seed) for k in (3,4) for a in range(5)])
    summary['jessica']=[max(z['wins']/n for z in early[x:x+5]) for x in (0,5)]
    return dict(version=1,samples=n,seed=seed,training=store['training'],holdout=ma.n,
                paths=store['plans'],source=VIDEO,summary=summary,
                order=[i for i,k,b in route],battles=[data[i] for i in range(64)])
def main(work,n,seed,output):
    store=json.loads((work/'finalists.json').read_text('utf8'))
    store['dedicated']=True
    with Machine(8) as ma:
        data=validate(ma,store,n,seed)
    print(data['summary'])
    print('training',data['training'],'holdout',data['holdout'])
    for i in data['order']:
        r=data['battles'][i]
        if i in BOSSES or r['auto']['win']<.80:
            print(r['name'],r['mode'],*(r[k]['win'] for k in ['auto','reference','tailored','alternative']))
    output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n','utf8')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--samples',type=int,default=45000)
    ap.add_argument('--seed',type=int,default=174225709)
    ap.add_argument('--output',type=Path,default=HERE.parent/'ok_tasks/wwduel/strategy.json')
    opt=ap.parse_args()
    if opt.samples<=0 or opt.samples%3:ap.error('samples must be a positive multiple of 3')
    main(opt.work,opt.samples,opt.seed,opt.output)