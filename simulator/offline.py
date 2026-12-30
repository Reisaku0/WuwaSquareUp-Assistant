"""Standalone console. Reads local strategy data and can run or replay simulated duels."""
from engine import *
from wwduel.plan import NOTES, LABELS
from wwduel.rivals import match_name
import argparse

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
    print('首胜路线按进度跳过已完成项。困难获胜可以同时取得简单奖励。')
    print('输入“六场”可查看重点对手的首战与重试数据。')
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
    if not 1<=n<=1000000:raise ValueError('次数范围为 1 到 1000000')
    idx=r['index']
    jobs=[]
    offset=0
    while offset<n:
        size=min(3000,n-offset)
        options={} if custom else dict(tune=r['specialTune' if special else 'tune'])
        jobs.append(job(idx,rank,b,policy,size,seed,scenario,trace=trace,offset=offset,**options))
        offset+=size
    with Machine(6) as m:result=m.run(jobs)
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
    ap.add_argument('--seed',type=int,default=PLAN['seed'])
    ap.add_argument('--custom',help='自选配装的本地 JSON')
    ap.add_argument('--list',action='store_true')
    opt=ap.parse_args()
    if opt.target:
        if opt.target=='六场':
            focus_results()
            return
        row=lookup(opt.target,opt.mode)
        if not row:ap.error('找不到这个对手或难度')
        show(row)
        if opt.samples or opt.trace or opt.custom:
            simulate(row,opt.samples or 3000,opt.seed,opt.trace,opt.special,opt.scenario,opt.custom)
        return
    heading()
    if opt.list:return
    while True:
        try:cmd=input('输入序号或姓名查看策略，加「复盘」看逐掷记录，加「模拟」跑3000局，回车退出  ').strip()
        except (KeyboardInterrupt,EOFError):break
        if not cmd:break
        if cmd=='六场':
            focus_results()
            continue
        row=lookup(cmd.replace('模拟','').replace('复盘','').replace('单场','').strip())
        if not row:
            print('未找到对手，可输入“杰西卡困难”或“曼弗雷德 复盘”。')
            continue
        show(row)
        if '模拟' in cmd or '复盘' in cmd:
            simulate(row,3000,opt.seed,'复盘' in cmd,'单场' in cmd,opt.scenario)

if __name__=='__main__':main()