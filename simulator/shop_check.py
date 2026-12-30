"""Single-attempt holdout. The default route and the installed task are never written."""
import base64
from tempfile import TemporaryDirectory
from shop_fit import *
import endgame

SEED=1209751733
N=900000
GREEN=(4,(9,10,10,33,38,38),(6,21,15))

def two_greens(folder):
    # Pair slots in Pack must stay adjacent. Rebuild both the trainer and lookup
    # in isolation so that neither can silently use the single-green policy.
    sim=folder/'simulator'
    numeric=folder/'ok_tasks/wwduel/numeric'
    sim.mkdir()
    numeric.mkdir(parents=True)
    src=HERE.parent/'ok_tasks/wwduel/numeric'
    for path in [HERE/'Endgame.cs', *src.glob('*.cs'), src/'run.ps1']:
        code=path.read_text('utf8')
        if path.name in ('Endgame.cs','Race.cs'):
            if '9,10,10,33,33,38' not in code:raise ValueError('canonical deck changed')
            code=code.replace('9,10,10,33,33,38','9,10,10,38,38,33')
        out=sim if path.name=='Endgame.cs' else numeric
        (out/path.name).write_text(code,'utf8')
    endgame.build(sim,GREEN)
    return sim

def sample(machine,i,u):
    b,a,t=u
    market(i,b)
    return measure(machine,i,ALL[i]['rank'],u,SEED,N)

def measure(machine,i,k,u,seed,n):
    if n<=0 or n%3000:raise ValueError('holdout requires complete batches')
    b,a,t=u
    jobs=[job(i,k,b,a,3000,seed,offset=x,tune=t,collect=True)
          for x in range(0,n,3000)]
    results=list(batched(machine,jobs))
    outcomes=b''.join(base64.b64decode(r['outcomes'],validate=True) for r in results)
    wins=sum(r['wins'] for r in results)
    by=[sum(r['scenarioWins'][s] for r in results) for s in range(3)]
    if len(outcomes)!=n or sum(by)!=wins or outcomes.count(1)!=wins:
        raise ValueError('bad simulator output')
    stats=dict(wins=wins,win=wins/n,byScenario=[x/(n//3) for x in by],
               turns=sum(r['turns'] for r in results)/n,rolls=sum(r['rolls'] for r in results)/n)
    return stats,outcomes

def compared(trial,ref):
    stats,new=trial
    old=ref[1]
    delta=stats['win']-ref[0]['win']
    discord=sum(a!=b for a,b in zip(new,old,strict=True))
    n=len(new)
    margin=1.96*math.sqrt(max(0,discord/n-delta**2)/(n-1))
    return dict(**stats,delta=delta,margin=margin)

def choose(fit,extra,i):
    baseline=profile(ALL[i])
    if i==60:return baseline
    ranked=extra[str(i)] if i in (28,47) else fit[str(i)]['best']
    winner=unpack(ranked[0][1])
    market(i,winner[0])
    return winner

def targeted(i,standard):
    if i not in (35,28,47):return standard
    b={35:(3,(9,10,10,33,38,38),(21,28)),
       28:(4,(9,10,10,11,33,33),(21,26,27)),
       47:(4,(9,10,10,33,38,39),(21,28))}[i]
    market(i,b)
    return b,standard[1],(0,)*50

def check(work,out):
    fit=data(work,'fit4.json')['results']
    extra=data(work,'final4.json')['results']
    general={i:choose(fit,extra,i) for i in FIVE}
    winners={i:targeted(i,u) for i,u in general.items()}
    b,a,t=profile(ALL[60])
    if len(t)!=49 or b[1]!=(9,10,10,33,33,38):raise ValueError('unexpected Tashia strategy')
    with TemporaryDirectory(dir=work) as folder:
        with Machine(8,home=two_greens(Path(folder))) as test:
            double=sample(test,60,(GREEN,a,t))
    doc=dict(version=PLAN['version'],seed=SEED,samples=N,results={})
    with Machine(8,shop=True) as ma:
        for i in FIVE:
            regular=profile(ALL[i])
            u=winners[i]
            b,a,t=u
            extras,items=market(i,b)
            ref=sample(ma,i,regular)
            cache={regular:ref}
            def trial(v):
                if v not in cache:cache[v]=sample(ma,i,v)
                return compared(cache[v],ref)
            current=trial(u)
            earned=sum(MATCHES[x]['caps'] for x in covered(PLAN['order'][:ALL[i]['order']-1]))
            row=dict(rank=ALL[i]['rank'],routeCaps=earned,build=build_names(b,RANKS[ALL[i]['rank']-1]['cap']),
                     policy=a,tune=t,required=[DICE[d] for d in extras]+[ITEMS[q] for q in items],
                     baseline=ref[0],chosen=current)
            if i in (28,47):row['general']=trial(general[i])
            if i==35:
                # A controlled 2x2 on the same policy, even if the tuned policy differs.
                c,d,g=regular[0]
                for key,deck,gear in [('item',d,(21,28)),('green',(9,10,10,33,38,38),g),
                                      ('both',(9,10,10,33,38,38),(21,28))]:
                    row[key]=trial(((c,deck,gear),*regular[1:]))
            if i==60:
                row['green']=compared(double,ref)
                # The disabling rule must clear HP accessories as well as scoring items.
                disabled=(b[0],b[1],(21,26,28))
                if sample(ma,60,(disabled,a,t))[1]!=ref[1]:raise ValueError('40117 item leak')
            print('paired',i,ref[0]['win'],current['win'],current['margin'],row['required'],flush=True)
            doc['results'][str(i)]=row
        doc['evaluations']=ma.n+N
    out.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n','utf8')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--output',type=Path)
    opt=ap.parse_args()
    check(opt.work.resolve(),opt.output or opt.work/'shop.json')
