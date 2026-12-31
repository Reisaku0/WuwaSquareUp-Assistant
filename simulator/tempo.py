"""Offline time model. Distances, teleports, unattended pauses and tutorials are separate."""
from dataclasses import dataclass
from collections import Counter
import math
from engine import MATCHES, HERE, CORES, DICE, ITEMS, RANKS, POLICIES
import json

# Seconds at game speed 2x. Never use the legacy scoring heuristic 'ticks' as a clock.
@dataclass(frozen=True)
class Clock:
    opening: float=12.2         # press Start + VS + first prompt
    weather: float=.75
    turn: float=.25             # marginal first throw, beyond the roll cost
    roll: float=4.0
    select: float=.22
    enemy_first: float=10.0     # includes switching sides and next input window
    enemy_more: float=3.6
    hot: float=1.8
    bust: float=.8
    settle: float=4.1
    stage: float=2.5
    win: float=8.0
    lose: float=5.0
    restart: float=7.0
    resume: float=10.0         # active time to resume after two losses, no human idle time
    interaction: float=4.0     # at NPC, no travel
    hard: float=.88
    double: float=.8
    upgrade: float=3.0
    preset: float=26.0         # six dice, two items, including panel navigation
    recall: float=5.5
    shop: float=22.0
    additional: float=5.0
    claim: float=15.0

    def weights(self):
        # Same order as the ten counters emitted by Rollout.cs.
        return (0,self.turn,self.roll,self.select,self.enemy_first-self.enemy_more,
                self.enemy_more,self.hot,self.bust,self.settle,self.stage)

MID=Clock()
FAST=Clock(9.7,.6,0,3.55,.195,8.0,2.8,1.25,.3,3.5,1.5,6,4,4,5,2.5,.7,.4,2,18,4,12,3,8)
SLOW=Clock(17.0,1.2,.5,5.2,.35,12,5,2.8,1.6,5.5,4.5,12,8,14,20,7,1.7,2,5,41,9,40,8,30)
CLOCKS=(FAST,MID,SLOW)
BOSSES=(6,13,22,35,47,55,63)
VENDORS={16,18,25,26,28}
def kit(row):
    c,d,g=row['kit']
    return c,tuple(sorted(d)),tuple(sorted(g))

def challenge(i,z,t):
    # z = per-attempt averages conditional on a single opponent scenario.
    p=z[0]
    if not 0<p<=1:raise ValueError('insufficient wins for a time estimate')
    n=1/p
    pauses=(1-p)**2/(p*(2-p))
    hands=(z[1]*t.turn+z[2]*t.roll+z[3]*t.select+z[6]*t.hot+z[7]*t.bust+z[8]*t.settle)*n
    enemy=(z[4]*t.enemy_first+(z[5]-z[4])*t.enemy_more)*n
    opening=(t.opening+(t.weather if MATCHES[i]['weather'] else 0))*n
    over=t.win+(n-1)*t.lose+z[9]*n*t.stage
    retry=(n-1)*t.restart+pauses*t.resume
    return [hands,enemy,opening,over,retry,n,pauses,*[y*n for y in z[1:]]]

def metrics(row,t=MID):
    stats=[challenge(row['i'],z,t) for z in row['means']]
    a=[sum(s)/len(stats) for s in zip(*stats)]
    return dict(zip(('play','enemy','open','end','retry','attempts','resumes','turns','rolls','selected',
                     'enemyTurns','enemyRolls','hot','busts','settles','stages'),a),
                time=sum(a[:5]),p=sum(x[0] for x in row['means'])/3,
                noStop=sum(1-(1-x[0])**2 for x in row['means'])/3)

def fixed(rows,t=MID,claim=True):
    builds=set()
    seen=set()
    charges=set()
    last=None
    gear=recalls=visits=0
    for pos,row in enumerate(rows):
        i=row['i']
        m=MATCHES[i]
        b=kit(row)
        # Each comparison starts with its initial Fate kit equipped. Count a full build
        # even for a shared die set, unless an already prepared preset is reused.
        if b!=last:
            if b in builds:
                recalls+=t.recall
            elif pos or b[0]!=1:
                gear+=t.preset+.75*(len(b[2])-2)
                builds.add(b)
            last=b
        charges.update(VENDORS.intersection(b[2]))
        charges.update(row.get('reserve',()))
        visits+=t.interaction
        if m['mode']=='困难':
            visits+=t.hard
            if m['name'] not in seen:visits+=t.double
        if i in BOSSES and m['name'] not in seen:visits+=t.upgrade
        seen.add(m['name'])
    market=t.shop+max(0,len(charges)-1)*t.additional if charges else 0
    return dict(setup=gear,recall=recalls,visit=visits,market=market,claim=t.claim if claim else 0)

def total(rows,t=MID):
    slots=len({kit(r) for r in rows}-{kit(rows[0])})
    f=fixed(rows,t)
    parts=[metrics(r,t) for r in rows]
    combined={key:sum(v[key] for v in parts) for key in parts[0] if key not in ('p','noStop')}
    combined.update(f)
    combined['time']+=sum(f.values())
    combined['slots']=slots
    combined['noStop']=sum(math.prod(1-(1-r['means'][s][0])**2 for r in rows) for s in range(3))/3
    return combined

def points(wins,emblems,missing=0):
    # Full map, including both collection milestones.
    return 17500+300*min(20,wins//3)+1500*(emblems-missing)


def aggregate(events):
    if events.ndim!=2 or not len(events) or len(events)%3 or events.shape[1]!=10:
        raise ValueError('unbalanced or malformed duel samples')
    return events.reshape(-1,3,10).mean(axis=0).tolist()

def simulate(machine,row,n,seed):
    import base64
    import numpy as np
    from engine import job
    i=row['i']
    trials=[job(i,row['k'],row['kit'],row['policy'],min(n-start,3000),seed,
                tune=row['tune'],offset=start,timing=True,cut=row.get('cut')) for start in range(0,n,3000)]
    out=[]
    for r in machine.run(trials):
        z=np.frombuffer(base64.b64decode(r['events'],validate=True),dtype='<u2').reshape(-1,10)
        if z[:,0].sum()!=r['wins']:raise ValueError('outcome mismatch')
        out.append(z)
    events=np.concatenate(out)
    if len(events)!=n:raise ValueError('sample count mismatch')
    return events

def trajectories(rows,events,count,seed,t=MID):
    """Sample with replacement within each scenario, preserving win/time correlations."""
    import numpy as np
    clock=np.full(count,sum(fixed(rows,t).values()))
    attempts=np.zeros(count,dtype=np.int32)
    stops=np.zeros_like(attempts)
    scenario=np.arange(count)%3
    # Each trial keeps its difficulty scenario across all fights and retries.
    for row in rows:
        i=row['i']
        z=events(row)
        if len(z)%3 or not z[:,0].reshape(-1,3).any(axis=0).all():
            raise ValueError('每组都须有胜局，请增加抽样量')
        rng=np.random.default_rng([seed,i,row['kit'][0]])
        active=np.arange(count)
        base=t.opening+(t.weather if MATCHES[i]['weather'] else 0)
        step=0
        while len(active):
            step+=1
            ix=rng.integers(len(z)//3,size=len(active))*3+scenario[active]
            draw=z[ix]
            cost=sum(w*draw[:,k] for k,w in enumerate(t.weights()) if w)
            clock[active]+=cost+base+np.where(draw[:,0],t.win,t.lose+t.restart)
            attempts[active]+=1
            active=active[draw[:,0]==0]
            if step%2==0:
                clock[active]+=t.resume
                stops[active]+=1
    return dict(n=count,mean=float(clock.mean()),p50=float(np.quantile(clock,.5)),
                p90=float(np.quantile(clock,.90)),p95=float(np.quantile(clock,.95)),
                runs=float(attempts.mean()),over64=float((attempts>64).mean()),
                blocked=float((stops>0).mean()))

def rewards(rows,acquired,initial_dice=0):
    from search import covered,inventory
    done=covered({r['i'] for r in rows})
    unclaimed=sorted(set(range(len(MATCHES)))-done)
    dice=initial_dice+sum(name in DICE.values() for i in done for name in MATCHES[i]['rewards'])
    count=len(set(inventory(done)[1])|set(acquired))
    # Legacy tables excluded the starter dice. Live task snapshots count them.
    missing=int(dice<45)+int(count<30)
    if dice<35 or count<15:raise ValueError('insufficient collection for lower milestones')
    stars=sum(MATCHES[i]['star'] for i in done)
    score=points(len(rows),sum(r['i']==63 for r in rows),missing)
    return score,stars,dice,count,unclaimed

def check_route(rows,initial_dice=0):
    from search import covered,inventory
    from engine import job
    done=frozenset()
    badges=[]
    acquired=set()
    for r in rows:
        i=r['i']
        c,d,g=kit(r)
        if i==63:
            if any(j not in done and MATCHES[j]['mode']!='困难' for j in range(63)) or c in badges or c not in range(2,8):
                raise ValueError('invalid Manfred challenge')
            badges.append(c)
        elif i in done:raise ValueError('duplicate first clear')
        rank=1+len(done.intersection(BOSSES))
        if rank!=r['k'] or (i in BOSSES[:-1] and BOSSES[rank-1]!=i):raise ValueError('rank or boss mismatch')
        owned,items,cores=inventory(done)
        extra=set(r.get('reserve',()))
        if not extra<=VENDORS:raise ValueError('invalid shop accessory')
        acquired.update(set(g).intersection(VENDORS)|extra)
        if 25*len(acquired)>sum(MATCHES[x]['caps'] for x in done):
            raise ValueError('unfunded exchange')
        if c not in cores or not set(g)<=set(items)|acquired or not Counter(d)<=Counter(owned):
            raise ValueError(f"unavailable equipment before {i}")
        job(i,rank,r['kit'],r['policy'],1,0,tune=r['tune'])
        done=covered(done|{i})
    score,stars,_,_,_=rewards(rows,acquired,initial_dice)
    if stars!=500 or score<30000:
        raise ValueError('incomplete rewards')
    return badges,acquired



# Each alias is also accepted as a command, followed by 路线.
NAMES={
    'starslean40':'满奖','starslean41':'满奖一兑','starslean45':'满奖五兑',
    'starscompact630':'满奖六徽','starsnine40':'九套满奖','starsnine41':'九套满奖一兑',
    'starsnine45':'九套满奖五兑','starslean30':'八套满奖六徽','starsnine30':'十套满奖六徽',
    'lean':'七套','sevendirect':'七套全直困','sevenboth':'七套全分打','sevenbuy':'七套兑换',
    'onlymimi':'米米改直困','onlywanderer':'荒野改直困','bothrush':'两人改直困',
    'onlysev':'塞维尼改直困','onlyjess':'杰西卡改直困',
    'strict6':'七套四简六徽','compact6':'七套五简六徽','compactall':'七套全任务',
    'nine':'九套','eight':'八套','free':'十套','latebuy':'末段兑换','shop':'提前兑换',
    'direct':'全直困','q1':'一简','six':'两简','q3':'三简','q5':'五简','q7':'七简',
    'both':'全分打','dance':'共舞收尾','fallback':'补全六徽','constrained6':'七套再加一套',
    'old':'旧配装','prevshop':'旧兑换','all':'全任务','shopall':'兑换全任务',
}

def route(data,name):
    rows=[dict(data['rows'][str(ix)]) for ix in data['scenarios'][name]['path']]
    # Manfred's rematches use the final rank. Both ranks have identical combat stats.
    if (RANKS[6]['hp'],RANKS[6]['cap'],RANKS[6]['slots'])!=(RANKS[7]['hp'],RANKS[7]['cap'],RANKS[7]['slots']):
        raise ValueError('须按新等级属性重新抽样')
    if data['scenarios'][name].get('reserve'):
        rows[-1]['reserve']=data['scenarios'][name]['reserve']
    first=True
    for row in rows:
        if row['i']==63:
            row['k']=7 if first else 8
            first=False
    return rows

def comparison(data):
    print(f"从1级自由挑战至全图首胜及秘藏满档，2倍速，每条路线抽样 {data['repeats']:,} 次。单位为分钟。")
    print('满奖含43人首胜星声和常驻、限时秘藏满档。全清另含全部困难掉落。分打仅计双难度对手。')
    print('以下为旧版路线的离线对照，预设不含初始装备。未清栏仅统计跳过的困难档。')
    print('路线  | 预设 分打 未清 末战徽记 目标胜场 期望局数 积分  平均  中位  90%用时  超64局  两连败  瓶盖')
    for name,label in NAMES.items():
        rows=route(data,name)
        x=total(rows)
        v=data['scenarios'][name]
        badges,shop=check_route(rows)
        score,_,_,_,unclaimed=rewards(rows,shop)
        if not name.startswith('stars') and unclaimed:raise ValueError('missing first clears')
        pairs=len(rows)-42-len(badges)
        print(f"{label} | {x['slots']:2}  {pairs:2}  {len(unclaimed):2}  {len(badges)}  {len(rows)}  {x['attempts']:5.2f}  "
              f"{score}  {x['time']/60:.2f}  {v['p50']/60:.2f}  {v['p90']/60:.2f}  "
              f"{v['over64']:5.1%}  {v['blocked']:5.1%}  {25*len(shop)}")
    print('双领计1胜。收集满时51胜加5徽记得30100分。6徽记可少一项1500分的收集任务，60胜且全任务为32500分。')
    print('改直困组以七套全清为基准，用耗时短的其他简单关补足51胜。兑换组按已解锁且瓶盖足够计算。')
    print('计入重试、恢复操作与一次集中领奖。未计定位传送、赶路、翻页复核、教学和网络延迟。64 局仅作对照，当前运行上限为 96 局。')
    print('输入上方名称加“路线”查看每场配装，输入“难度”逐人比较。')

def pair_table(data):
    rows=route(data,'lean')
    check_route(rows)
    byid={x['i']:x for x in rows}
    fast={x['i'] for x in route(data,'starslean40')}
    def get(key):return data['rows'][str(key)]
    print('七套方案，第一次碰面用相同等级和装备比较。时间含重试和交互，不摊换装、后续掉落及补胜。')
    print('对手 | 直困等级 首胜率 期望局数 秒 | 简单/补困等级 首胜率各自  期望总局数 秒 | 直困省秒  只简秒  满奖/全清')
    for key,pair in data['pairs'].items():
        i=int(key)
        hard=byid[i]
        direct=get(pair['leanDirect']) if pair['early'] else hard
        easy=byid[i-1] if pair['early'] else get(pair['easy'])
        if not (easy['i']==i-1 and direct['i']==i and easy['k']==direct['k'] and kit(easy)==kit(direct)):
            raise ValueError('difficulty comparison mismatch')
        a,b,c=map(metrics,(direct,easy,hard))
        once=a['time']+MID.interaction+MID.hard+MID.double
        twice=b['time']+c['time']+2*MID.interaction+MID.hard
        action='先简' if pair['early'] else '直困'
        short='只简' if i not in fast else action
        print(f"{MATCHES[i]['name']} | {direct['k']}  {a['p']:.1%}  {a['attempts']:.2f}  {once:.1f} | "
              f"{easy['k']}/{hard['k']}  {b['p']:.1%}/{c['p']:.1%}  {b['attempts']+c['attempts']:.2f}  "
              f"{twice:.1f} | {twice-once:+.1f}  {b['time']+MID.interaction:.1f}  {short}/{action}")

def detail(data,name,samples,seed):
    rows=route(data,name)
    badges,spend=check_route(rows)
    v=data['scenarios'][name]
    if samples:
        from engine import Machine
        if not 300<=samples<=60000 or samples%3:
            raise ValueError('每场样本数须为300至60000之间的3的倍数')
        seed=data['seed'] if seed is None else seed
        if not 0<=seed<2**31:raise ValueError('请使用非负32位有符号整数种子')
        raw={}
        with Machine(6,shop=True) as machine:
            for r in rows:
                raw[r['key']]=z=simulate(machine,r,samples,seed)
                r['means']=aggregate(z)
        v=trajectories(rows,lambda r:raw[r['key']],data['repeats'],seed)
        print(f'每场重算 {samples:,} 局，种子 {seed}。仅本次显示。')
    x=total(rows)
    score,stars,dice,count,unclaimed=rewards(rows,spend)
    print(f"{NAMES[name]}路线  {len(rows)}胜  {x['attempts']:.2f}局  {score}分  "
          f"期望{x['time']/60:.2f}分钟  中位{v['p50']/60:.2f}分钟  P90 {v['p90']/60:.2f}分钟")
    print(f"首胜星声{stars}  首胜方块{dice}  收藏品含初始及兑换{count}  曼弗雷德{len(badges)}徽记")
    if unclaimed:
        print('只打简单，以下困难掉落未取  '+'、'.join(MATCHES[i]['name']+'（'+'、'.join(MATCHES[i]['rewards'])+'）' for i in unclaimed))
    else:print('全图64档奖励全部覆盖。')
    if spend:print(f'假设商品已解锁。预计需{25*len(spend)}瓶盖兑换  '+'、'.join(ITEMS[j] for j in sorted(spend)))
    labels={}
    for r in rows:
        c,d,g=b=kit(r)
        if b in labels:continue
        labels[b]='初始' if c==1 else f"方案{len(labels)}"
        dice_label='、'.join(DICE[i].replace('方块','')+(f'×{n}' if n>1 else '') for i,n in Counter(d).items())
        print(labels[b],CORES[c],dice_label,'、'.join(ITEMS[i] for i in g))
    print('序号 等级  对手 难度  方案  策略  首战胜率  期望局数  本站秒  累计分钟')
    elapsed=prev=0
    for j,r in enumerate(rows,1):
        m=MATCHES[r['i']]
        s=metrics(r)
        overhead=sum(fixed(rows[:j],MID,False).values())
        duration=s['time']+overhead-prev
        prev=overhead
        elapsed+=duration
        print(f"{j:02}  {r['k']}  {m['name']} {m['mode']}  {labels[kit(r)]}  {POLICIES[r['policy']]}  "
              f"{s['p']:.2%}  {s['attempts']:.2f}  {duration:.1f}  {elapsed/60:.2f}")
    print(f"最后领奖 {x['claim']:.0f} 秒。全程试算 {v['n']:,} 次，超64局 {v['over64']:.2%}，"
          f"至少一次两连败 {v['blocked']:.2%}，期望恢复 {x['resumes']:.2f} 次。")
    print('分项秒数  '+'  '.join(f"{title}{x[k]:.1f}" for k,title in zip(
        ('play','enemy','open','end','retry','setup','recall','visit','market','claim'),
        ('己方','对方','开场','结算和转阶段','重开恢复','新配','切换','交互升级','兑换','领奖'))))
    print('动作均值  '+'  '.join(f"{title}{x[k]:.1f}" for k,title in zip(
        ('turns','rolls','selected','hot','busts','settles','enemyTurns','enemyRolls','stages'),
        ('己方回合','掷骰','选取','连击','空掷','主动结算','对手回合','对手掷骰','转阶段'))))
    print('快、中、慢三套计时假设（分钟）  '+' / '.join(f"{total(rows,c)['time']/60:.2f}" for c in CLOCKS))
    print(f"每次进度复核若额外等待1分钟，全程平均增加{x['resumes']:.2f}分钟。己方每掷若多等0.1秒，平均增加{x['rolls']/600:.2f}分钟。")
    print('2倍速模型，不含教学、移动、传送、掉线和无人看管时的停顿。45方块只计首胜掉落，初始机兵模型计入收藏。')
    if len(badges)==5:
        print('按实际积分收尾。收集少1500分时可补齐该项，或预先选用满奖六徽路线。')
    elif count<30 or dice<45:
        print('六徽记补足未完成的收集任务积分。')

def display(command,version,samples=0,seed=None):
    if command in ('快速拿满奖励','全图首胜','全部任务完成','耗时'):
        from progression import show
        show(command,samples,seed)
        if command!='耗时':return True
    aliases={label+'路线':key for key,label in NAMES.items()}
    aliases['完整路线']='lean'
    aliases['全清路线']='lean'
    if command not in ('耗时','难度','计时参数') and command not in aliases:return False
    data=json.loads((HERE/'timing.json').read_text('utf8'))
    if data['version']!=version:raise ValueError('路线数据与策略库版本不一致')
    if command=='耗时':comparison(data)
    elif command=='难度':pair_table(data)
    elif command=='计时参数':
        print('每次动作的估算秒数。快、中、慢为敏感性分析，不是实测置信区间。')
        titles=('开场','环境说明','每回合额外','掷骰','每块选取','敌方首掷含换边','敌方续掷','连击','空掷','主动结算',
                '转阶段','胜利','失败','重开','两败恢复','交互','困难选择','双领','升级','新建两件套','复用','首件兑换','再兑一件','最终领奖')
        for k,title in zip(vars(MID),titles):
            print(title,' / '.join(f'{getattr(c,k):g}' for c in CLOCKS))
        print('新配装每多或少一件收藏品增减0.75秒。估计人为离开额外耗时，用期望恢复次数乘每次离开秒数。')
    else:
        detail(data,aliases[command],samples,seed)
    return True
