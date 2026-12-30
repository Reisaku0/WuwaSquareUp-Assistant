"""Standalone console. Reads local strategy data and can run or replay simulated duels."""
from engine import *
from wwduel.plan import NOTES, LABELS
from wwduel.rivals import match_name
import argparse
from tempo import display as show_elapsed

PLAN=json.loads((HERE.parent/'ok_tasks/wwduel/strategy.json').read_text('utf8'))
ALL=PLAN['battles']
ORDER=[ALL[i] for i in PLAN['order']]

def build_from_names(b):
    def ids(names,items):
        table={name:num for num,name in items.items()}
        return tuple(table[name] for name in names)
    return ids([b['core']],CORES)[0],ids(b['dice'],DICE),ids(b['items'],ITEMS)

def desc(b):
    dice='、'.join(k.removesuffix('方块')+(f'×{v}' if v>1 else '') for k,v in Counter(b['dice']).items())
    return f"{b['core']}   {dice}   {'、'.join(b['items'])}"

def lookup(value,mode=''):
    if value.isdecimal() and 1<=int(value)<=len(ORDER) and not mode:
        return ORDER[int(value)-1]
    if value.isdecimal() and 1<=int(value)<=len(ORDER):
        name=ORDER[int(value)-1]['name']
    else:
        name=match_name(value)
    for m in ('简单','困难','挑战赛'):
        if m in value:mode=m
    return next((r for r in (ALL if mode else ORDER)
                 if r['name']==name and (not mode or r['mode']==mode)),None)

def heading():
    print('方块对决 · 离线推演    只读本地策略库，不连接客户端')
    print(f"每个候选的独立复验为 {PLAN['samples']:,} 局。百分比是模型估计，未计识别、寻路和延迟。")
    print('输入“耗时”比较全程，输入“难度”逐人比较。输入“满奖路线”“七套路线”“七套全任务路线”或“计时参数”查看明细。')
    print('输入“快速拿满奖励”“全图首胜”“全部任务完成”查看自动路线。下方为旧首胜路线对照。')
    print('输入“前置”比较机械师挑战时机和四场新方案，输入“布兰登 前置 复盘”可逐掷查看。')
    print('输入“商店”对比五场兑换方案，输入“布兰登 商店 模拟”可复测。输入“六场”查看原路线的首战与重试。')
    relevant=[r for r in ORDER if r['rank']>=4]
    short=sorted([r for r in relevant if r['auto']['win']<.9],key=lambda r:r['auto']['win'])
    print(f"若已完成前三场挑战赛，从命运等级 4 起有 {len(relevant)-len(short)}/{len(relevant)} 场首战估计达到 90%。")
    if short:
        print('仍低于 90%    '+'    '.join(f"{r['name']} {r['auto']['win']:.2%}" for r in short))
    last=0
    for pos,r in enumerate(ORDER,1):
        if r['rank']!=last:
            print(f"\n等级 {r['rank']}    ",end='')
            last=r['rank']
        elif (pos-1)%4==0:print('\n          ',end='')
        print(f" {pos:02d} {r['name']}{'·困' if r['mode']=='困难' else '·简' if r['mode']=='简单' else ''}",end='  ')
    print('\n')

def focus_results():
    print('对手          旧策略复测     新策略首战    最多两场内通过')
    for r in sorted((r for r in ALL if 'twoAttempts' in r),key=lambda v:v['auto']['win']):
        name=r['name']+('·困' if r['mode']=='困难' else '')
        padding=14-sum(2 if ord(c)>127 else 1 for c in name)
        print(f"{name}{' '*max(1,padding)}{r['reference']['win']:>9.2%}   {r['auto']['win']:>10.2%}   {r['twoAttempts']['win']:>12.2%}")
    print('两场内通过包含首战，首战失败才用另一组掷骰重试。两次采用同一对手情景。')

def shop_data():
    d=json.loads((HERE/'shop.json').read_text('utf8'))
    if d['version']!=PLAN['version']:raise ValueError('商店方案与路线版本不符')
    return d

def shop_results():
    d=shop_data()
    print(f"瓶盖商店 · 五场首战    每种方案 {d['samples']:,} 局    种子 {d['seed']}")
    print('假定已解锁并持有列出的装备，不含重试。未读取账号、兑换或修改自动路线。')
    print('对手               原路线    推荐方案    需要兑换')
    for k,v in d['results'].items():
        r=ALL[int(k)]
        name=r['name']+('·困' if r['mode']=='困难' else '')
        padding=17-sum(2 if ord(c)>127 else 1 for c in name)
        print(f"{name}{' '*max(1,padding)}{v['baseline']['win']:>8.2%}   {v['chosen']['win']:>8.2%}    "+
              ('、'.join(v['required']) or '保留原配装'))
    b=d['results']['35']
    print(f"布兰登沿用原打法    只换摹造星声 {b['item']['win']:.2%}    只换暗绿 {b['green']['win']:.2%}    两件都换 {b['both']['win']:.2%}")
    print(f"暗绿售价 50，累计获得 1,200 旧瓶盖才解锁。布兰登之前路线首胜合计 {b['routeCaps']}，未计其他来源。")
    print('摹造星声售价 25，收藏品各自的解锁门槛未确认。')
    print('查看详情可输入“布兰登 商店”，加“复盘”可逐掷查看。')

def shop_row(r,d):
    v=d['results'].get(str(r['index']))
    if not v:return None
    if v['rank']!=r['rank']:raise ValueError('商店方案等级不符')
    row=dict(r,build=v['build'],policy=v['policy'],tune=v['tune'],auto=v['chosen'])
    print(f"\n{r['name']} · {r['mode']}    等级 {r['rank']}    离线商店方案")
    print('兑换前提    '+('、'.join(v['required']) or '无需兑换'))
    print('装备    '+desc(row['build']))
    tactics={
        35:'把灵药直伤与可丢失的分数分开算。同点组合会自损，够打掉当前一条血就结算，溢出不继承。',
        47:'奇数回合减分，第二阶段留出反伤血量。比较铅灰回血、结算与再投的存活收益。',
        28:'前两回合用气泡陷阱，超过 1,200 分触发烹饪声骸。计入双方行动后的掉血，再决定是否重投。'}
    print('打法    '+tactics.get(r['index'],LABELS[row['policy']]+'    '+NOTES[r['weather']]))
    stats=v['chosen']
    print(f"首战    {v['baseline']['win']:.2%} → {stats['win']:.2%}    平均 {stats['turns']:.2f} 回合    各 {d['samples']:,} 局")
    print('三组假设    '+' / '.join(f'{p:.2%}' for p in stats['byScenario']))
    if r['index']==35:
        print(f"只有摹造星声时，保留原方块与虹色糖果，替换气泡陷阱，原打法首战 {v['item']['win']:.2%}。")
    if r['index']==60:print(f"双暗绿专用打法 {v['green']['win']:.2%}。本场禁用己方徽记和收藏品。")
    return row

EARLY_VARIANTS={
    '双翠蓝':{35:'twin',32:'mechanic4'},
    '无兑换':{35:'free',36:'hunterFree'},
    '后置':{32:'mechanic7',47:'old47',10:'dylanSingle'},
    '录像':{35:'guide'},
}

def early_data():
    doc=json.loads((HERE/'early.json').read_text('utf8'))
    if doc['version']!=PLAN['version']:raise ValueError('前置方案与路线版本不符')
    return doc

def early_results(samples=0,seed=None):
    d=early_data()
    if samples:
        from early_route import replay
        replay(d,samples,d['chainSeed'] if seed is None else seed)
        return
    print('前置路线 · 离线首战    只假设已持有装备，不连接游戏，不兑换，不更改自动推进。')
    print('完成前三场挑战赛后，先打米米、塞维尼、杰西卡、荒野行者简单。')
    print('4 级   淘金客猎手简单 → 布兰登    5 级   热心的机械师困难 → 迪伦困难 → 乔伊斯')
    print('迪伦困难同时给简单奖励。后续跳过已打的两场困难，猎手困难仍要补。')
    print('若更看重五场全胜，打完布兰登直接打迪伦困难，乔伊斯用单翠蓝，机械师留到 7 级。')
    print('塔希娅和灰脚留到 7 级。全程 48 场，完成前三场挑战赛后余 45 场。')
    print('下表为 5 级打机械师的方案，各对手按三组假设等量模拟。')
    print('对手          上版商店复测    新方案      最低情景     每套样本')
    for i in (35,47,41,60):
        r=d['results'][str(i)]
        old=d['options']['old'+str(i)]['stats']
        s=r['stats']
        name=ALL[i]['name']
        print(name+' '*(14-2*len(name))+f"{old['win']:>10.2%}  {s['win']:>10.2%}  {min(s['byScenario']):>10.2%}  {r['n']:>12,}")
    print('比较猎手、布兰登、机械师、迪伦、乔伊斯五场全胜。其余场次不计入。')
    for key,label in [('four','4 级先拿双翠蓝'),('five','5 级再拿双翠蓝'),('seven','7 级才打机械师')]:
        z=d['chains'][key]
        print(f"  {label}    {z['first']:,}/{z['n']:,}    {z['win']:.2%}")
    print('4 级额外清图    含布兰登，已完成前三场挑战及四场简单，从猎手开始统计。')
    for key,label in [('all7','普通对手至 7 级'),('all8','再含 8 级困难（假设可打）')]:
        z=d['chains'][key]
        print(f"  {label}   {len(z['path'])} 场全胜 {z['first']:,}/{z['n']:,}    {z['win']:.3%}")
    alt=d['options']
    print(f"布兰登双翠蓝 {alt['twin']['stats']['win']:.2%}，单翠蓝无兑换 {alt['free']['stats']['win']:.2%}。")
    print(f"机械师困难  4 级 {alt['mechanic4']['stats']['win']:.2%}   5 级 {d['results']['32']['stats']['win']:.2%}   7 级 {alt['mechanic7']['stats']['win']:.2%}。")
    print(f"猎手简单 {d['results']['36']['stats']['win']:.2%}，迪伦困难 {d['results']['10']['stats']['win']:.2%}。单翠蓝乔伊斯看「乔伊斯 前置 后置」。")
    print('摹造星声解锁条件未确认，灰脚还需要烹饪声骸。百分比不含重试、识别误差和网络延迟。')
    print('输入「前置 模拟」重跑路线对照。')
    print('输入「布兰登 前置 复盘」「布兰登 前置 双翠蓝 模拟」或「布兰登 前置 无兑换 复盘」。')

def early_row(r,d,variant='',explicit=False):
    i=r['index']
    # The old route lists the hunter on hard and Dylan on easy first.
    if not explicit:i={37:36,9:10}.get(i,i)
    opt=EARLY_VARIANTS.get(variant,{}).get(i)
    if variant and not opt:return None
    v=d['options'][opt] if opt else d['results'].get(str(i))
    if not v:return None
    if v['index']!=i:raise ValueError('前置对手不匹配')
    row=dict(ALL[i],**v)
    s=v['stats']
    print(f"\n{row['name']} · {row['mode']}    等级 {v['rank']}    前置方案 {variant or '推荐'}")
    print('装备    '+desc(v['build']))
    needs=[item for item in v['build']['items'] if item in ('摹造星声','烹饪声骸')]
    print('兑换前提    '+('、'.join(needs) or '无需兑换'))
    moves={
        36:'先打简单拿翡翠方块·一。首个顺子有额外分数，困难留到后面补。',
        35:'翡翠触发的额外直伤不占灵药次数。同点组合会自损，打完当前血条就结算，溢出不继承。',
        32:'用翡翠配灵药。首次对子、三对或同点有额外 200 分，困难首胜补齐第二枚翠蓝。',
        10:'打困难同时拿铅灰和巨角猎号。低于 500 分时结算无效，注意灵药直伤。',
        47:'奇数回合减分。第二阶段先计入反伤，再比较铅灰回血、结算和重投。',
        41:'每次选取先扣 200 生命，再计算铅灰回血和下一掷的存活率。',
        60:'徽记和收藏品失效，仅使用六枚方块。按己方余血与对手目标分决定结算或重投。'}
    if opt=='guide':print('对照    按录像中的装备建模，使用模拟器选取策略，未逐掷照抄录像。')
    elif opt=='mechanic7':print('打法    按原路线用聚响徽记，7 级再取第二枚翠蓝。')
    else:print('打法    '+moves[i])
    print(f"首战    {s['win']:.2%}    平均 {s['turns']:.2f} 回合    {v['n']:,} 局")
    print('三组假设    '+' / '.join(f"{p:.2%}" for p in s['byScenario']))
    if i==35:
        print('先拿翡翠可保留一枚暗绿。双翠蓝须提前打赢机械师困难。')
        print('视频配装对照    '+d['source']['brandon'])
    if i==36:print('翡翠掉落    '+d['source']['hunter'])
    if i==32:print('越级实录    '+d['source']['mechanic'])
    return row

def show(r):
    print(f"\n{r['name']} · {r['mode']}    地图第{r['page']}页    推演等级 {r['rank']}    对手生命 {' + '.join(map(str,r['hp']))}")
    print('打法    '+NOTES[r['weather']])
    for label,key,a,s in [('路线','build','policy','auto'),('单场','special','specialPolicy','tailored')]:
        stats=r[s]
        if key=='special' and r[key]==r['build'] and r[a]==r['policy'] and r['specialTune']==r['tune']:continue
        print(f"{label}    {LABELS[r[a]]}   {desc(r[key])}")
        print(f"        首战胜率 {stats['win']:.2%}    首回合取胜 {stats['killInOne']:.1%}    均值 {stats['turns']:.2f} 回合    三组假设 " +
              ' / '.join(f"{v:.2%}" for v in stats['byScenario']))
    print(f"对照    原路线在修正后的规则下复测 {r['reference']['win']:.2%}")
    if 'twoAttempts' in r:
        p=r['twoAttempts']
        print(f"重试    最多两场内通过 {p['win']:.2%}。首战失败 {p['retries']:,} 局，其中重试取胜 {p['retryWins']:,} 局。")
    if r.get('sourceURL'):print('资料    '+r['sourceURL'])
    elif r['chapter'] is not None:
        print('资料    '+(PLAN['source']+'?p='+str(r['chapter']) if r['chapter'] else 'https://www.bilibili.com/video/BV1XqS7zyEFJ/'))
    else:print('资料    对手装备未从视频完整辨识，按情景估算')
    print()

def simulate(r,n,seed,trace,special,scenario,custom=None):
    b=build_from_names(r['special'] if special else r['build'])
    rank=r['rank']
    policy=r['specialPolicy'] if special else r['policy']
    if custom:
        obj=json.loads(Path(custom).read_text('utf-8-sig'))
        b=build_from_names(obj)
        rank=obj.get('rank',rank)
        policy=LABELS.index(obj.get('style',LABELS[policy]))
        print('自选    '+desc(obj))
    if trace:n=1
    limit=max(1000000,r.get('n',0))
    if not 1<=n<=limit:raise ValueError(f'次数范围为 1 到 {limit}')
    idx=r['index']
    jobs=[]
    offset=0
    while offset<n:
        size=min(3000,n-offset)
        options={} if custom else dict(tune=r['specialTune' if special else 'tune'])
        jobs.append(job(idx,rank,b,policy,size,seed,scenario,trace=trace,offset=offset,**options))
        offset+=size
    with Machine(6,shop=len(jobs[0].get('tune',()))==50) as m:result=m.run(jobs)
    if trace:
        print('括号内为选中的方块，数字为点数。生命按行动方和对方的顺序显示。')
        print('\n'.join(result[0]['trace']))
    print(f"本次模拟 {n:,} 局    胜 {sum(x['wins'] for x in result):,}    胜率 {sum(x['wins'] for x in result)/n:.2%}    平均 {sum(x['turns'] for x in result)/n:.2f} 回合    种子 {seed}")

def main():
    ap=argparse.ArgumentParser(description='推演本地方块对决策略，不连接游戏')
    ap.add_argument('target',nargs='?',help='对手名称或路线序号')
    ap.add_argument('--mode',choices=('简单','困难','挑战赛'),default='')
    ap.add_argument('--samples',type=int,default=0)
    ap.add_argument('--trace',action='store_true')
    ap.add_argument('--special',action='store_true')
    ap.add_argument('--scenario',type=int,choices=(-1,0,1,2),default=-1)
    ap.add_argument('--seed',type=int)
    ap.add_argument('--early',action='store_true',help='比较先拿翡翠和双翠蓝的路线')
    ap.add_argument('--variant',choices=tuple(EARLY_VARIANTS),help='前置对照方案')
    ap.add_argument('--shop',action='store_true',help='假定持有商店装备，查看或复测五场推荐')
    ap.add_argument('--custom',help='自选配装的本地 JSON')
    ap.add_argument('--list',action='store_true')
    ap.add_argument('--replay',type=Path,help='重算本地校准目录或 events.jsonl 的决策')
    opt=ap.parse_args()
    if opt.replay:
        from replay import replay
        from queue import Empty
        try:
            replay(opt.replay)
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError, OSError, Empty) as error:
            ap.error(f'无法复盘这份记录（{type(error).__name__}）'+
                     (str(error) if str(error).startswith('重算不一致') else ''))
        return
    if opt.target and show_elapsed(opt.target,PLAN['version'],opt.samples,opt.seed):return
    if opt.variant:opt.early=True
    if sum(map(bool,(opt.shop,opt.early,opt.special,opt.custom)))>1:ap.error('前置、商店、单场和自选配装只能选择一种')
    if opt.target=='前置' or (opt.early and not opt.target):
        early_results(opt.samples,opt.seed)
        return
    if opt.target=='商店' or (opt.shop and not opt.target):
        shop_results()
        return
    if opt.target:
        if opt.target=='六场':
            focus_results()
            return
        row=lookup(opt.target,opt.mode)
        if not row:ap.error('找不到这个对手或难度')
        d=early_data() if opt.early else shop_data() if opt.shop else PLAN
        if opt.early:
            row=early_row(row,d,opt.variant,bool(opt.mode) or any(w in opt.target for w in ('简单','困难')))
            if not row:ap.error('这个对手、难度或变体没有前置方案')
        elif opt.shop:
            row=shop_row(row,d)
            if not row:ap.error('这个对手或难度没有商店方案')
        else:show(row)
        if opt.samples or opt.trace or opt.custom:
            seed=d['seed'] if opt.seed is None else opt.seed
            simulate(row,opt.samples or 3000,seed,opt.trace,opt.special,opt.scenario,opt.custom)
        return
    heading()
    if opt.list:return
    while True:
        try:cmd=input('输入序号或姓名查看策略，加「复盘」看逐掷记录，加「模拟」跑3000局，回车退出  ').strip()
        except (KeyboardInterrupt,EOFError):break
        if not cmd:break
        if show_elapsed(cmd,PLAN['version']):continue
        if cmd=='六场':
            focus_results()
            continue
        if cmd=='商店':
            shop_results()
            continue
        if cmd.replace(' ','') in ('前置','前置模拟'):
            early_results(3000 if '模拟' in cmd else 0,opt.seed)
            continue
        shop='商店' in cmd
        variant=next((v for v in EARLY_VARIANTS if v in cmd),'')
        early='前置' in cmd or bool(variant)
        if sum((shop,early,'单场' in cmd))>1:
            print('前置、商店和单场只能选择一种。')
            continue
        query=cmd
        for word in ('模拟','复盘','单场','商店','前置',variant):query=query.replace(word,'')
        row=lookup(query.strip())
        if not row:
            print('未找到对手，可输入“杰西卡困难”或“曼弗雷德 复盘”。')
            continue
        d=early_data() if early else shop_data() if shop else PLAN
        if early:
            row=early_row(row,d,variant,any(w in query for w in ('简单','困难')))
            if not row:
                print('这个对手、难度或变体没有前置方案。')
                continue
        elif shop:
            row=shop_row(row,d)
            if not row:
                print('这个对手或难度没有商店方案。')
                continue
        else:show(row)
        if '模拟' in cmd or '复盘' in cmd:
            seed=d['seed'] if opt.seed is None else opt.seed
            simulate(row,3000,seed,'复盘' in cmd,'单场' in cmd,opt.scenario)

if __name__=='__main__':main()