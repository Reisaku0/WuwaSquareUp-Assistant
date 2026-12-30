"""Independent, paired, fixed-seed comparison for all 64 match/difficulty entries."""
from finish import data, unpack, reachable, build_from_names, covered, batched, Machine, job, build_names
from engine import HERE, RANKS, MATCHES
from observations import EXTRA, SEEN, VIDEO
from evaluate import stats
import argparse, json, math
from pathlib import Path

def summarize(records,order,mode):
    values=[records[i][mode] for i in order]
    return dict(count=len(order),above90=sum(x['win']>=.9 for x in values),
                firstWins=round(sum(x['win'] for x in values),3),
                retries=round(sum(1/x['win']-1 for x in values),3),
                rolls=round(sum(x['rolls']/x['win'] for x in values),3),
                runNoLoss=math.prod(x['win'] for x in values),
                stratumWins=[round(sum(x['byScenario'][i] for x in values),3) for i in range(3)])

def run(work,n,seed,output):
    prior=data(HERE,'previous.json')
    lock=data(work,'final.json')
    records={}; jobs={}; prev=[]; keys={}
    for pos,i in enumerate(lock['order'],1):
        for j in sorted(covered([i])-covered(prev)):
            m=MATCHES[j]; orig=prior['battles'][j]; w=lock['winners'][str(j)]
            if orig['id']!=m['id']:raise ValueError('opponent table changed')
            k=w['rank']; b,a,t=unpack(w['chosen']); z,q,u=unpack(w['special']); br,ar,tr=unpack(w['reserve'])
            if br!=b or not all(reachable(x,tuple(prev),k) for x in (b,z)):raise ValueError((j,k,b,z))
            slots=RANKS[k-1]['slots']
            chapter=SEEN.get(m['id'],(None,))[0]
            src=''
            if m['id'] in EXTRA:
                p,sec,*_=EXTRA[m['id']]
                src=f'https://www.bilibili.com/video/BV1qJUrznEpP/?p={p}&t={sec}'
            records[j]=dict(index=j,id=m['id'],name=m['name'],mode=m['mode'],page=m['page'],
                rank=k,health=RANKS[k-1]['hp'],order=pos if i==j else None,hp=m['hp'],
                weather=m['weather'],chapter=chapter,sourceURL=src,build=build_names(b,slots),policy=a,tune=t,
                retry=ar,retryTune=tr,special=build_names(z,slots),specialPolicy=q,specialTune=u)
            for label,rank,kit,pi,v in [('auto',k,b,a,t),('tailored',k,z,q,u),('alternative',k,br,ar,tr),
                            ('reference',orig['rank'],build_from_names(orig['build']),orig['policy'],None)]:
                req=job(j,rank,kit,pi,n,seed,**({'tune':v} if v else {}))
                key=json.dumps(req,sort_keys=True)
                jobs[key]=req
                keys[j,label]=key
        prev.append(i)
    assert len(records)==64 and len({m['name'] for m in records.values()})==43
    print(len(jobs),'variants',n*len(jobs),'games',flush=True)
    with Machine(8) as ma:
        # Independent offsets let the CLI reproduce the same samples in parallel batches.
        pieces=[]; chunks=[]
        for req in jobs.values():
            start=len(pieces)
            for off in range(0,n,3000):
                pieces.append(dict(req,offset=off,samples=min(3000,n-off)))
            chunks.append((start,len(pieces)))
        results=list(batched(ma,pieces))
        cached={}
        for key,(l,r) in zip(jobs,chunks):
            group=results[l:r]
            sums={field:sum(v[field] for v in group) for field in
                      ('wins','turns','oneTurn','rolls','busts','ticks','draws')}
            sums['scenarioWins']=[sum(v['scenarioWins'][i] for v in group) for i in range(3)]
            cached[key]=stats(sums,n)
        for (j,label),key in keys.items():records[j][label]=cached[key]
        summary={m:summarize(records,prev,m) for m in ('auto','tailored','reference')}
        summary['previous']=summarize(records,prior['order'],'reference')
        doc=dict(version=2,samples=n,seed=seed,training=lock['n'],holdout=ma.n,
            source=VIDEO,order=prev,summary=summary,battles=[records[j] for j in range(64)])
    print(summary)
    for j in prev:
        r=records[j]
        if j==63 or r['auto']['win']<.92:
            print(j,r['name'],r['mode'],*(r[a]['win'] for a in ['auto','reference','tailored','alternative']),r['auto']['byScenario'])
    print('training',lock['n'],'holdout',ma.n)
    output.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n','utf8')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--samples',type=int,default=90000)
    ap.add_argument('--seed',type=int,default=1850321071)
    ap.add_argument('--output',type=Path,default=HERE.parent/'ok_tasks/wwduel/strategy.json')
    a=ap.parse_args()
    if a.samples<=0 or a.samples%3:ap.error('samples must be a positive multiple of 3')
    run(a.work,a.samples,a.seed,a.output)
