"""Re-evaluate an opt-in local trace. No login, screen capture or input driver."""
import json
import math
from collections import Counter
from pathlib import Path

from wwduel import plan, routes
from wwduel.advisor import Advisor, RACE_DICE


def _check(ok):
    if not ok:
        raise ValueError('记录格式、编号或数值范围不符')


def _int(x, lo=0, hi=1000000):
    return type(x) is int and lo<=x<=hi


def _vector(v, size, lo, hi):
    return type(v) is list and len(v) in size and all(_int(i,lo,hi) for i in v)


def _validate(board,answer):
    _check(type(board) is dict)
    ranges={'hp':100000,'cap':100000,'enemy':100000,'enemyCap':100000,'core':7,
            'level':3,'policy':len(plan.STYLES)-1,'round':1000,'phase':20,
            'weather':49999,'spent':255,'points':1000000,'taken':1000,'vials':1000,
            'faces':63,'hot':1000,'elixir':6,'marks':10000,'curse':255}
    keys=set(ranges)|{'dice','pips','legal','items','tune','blazing','busted'}
    if 'cut' in board:
        keys.update(('cut','bars','heat2'))
        _check(type(board['cut']) in (int,float) and 0<=board['cut']<=1500)
        _check(_int(board.get('bars'),1,8) and _int(board.get('phase'),0,board['bars']-1))
        _check(_int(board.get('heat2'),0,16))
    _check(set(board)==keys)
    for k,hi in ranges.items():
        _check(_int(board[k],0,hi))
    _check(0<board['hp']<=board['cap'] and 0<board['enemy']<=board['enemyCap'])
    _check(board['core'] and board['level'] and board['weather'] in plan.NOTES)
    _check(board['core']!=3 or board['elixir'] in (2,3,4,6))
    _check(type(board['blazing']) is bool and type(board['busted']) is bool)
    _check(_vector(board['dice'],range(6,9),1,40))
    _check(_vector(board['items'],range(4),1,47))
    _check(_vector(board['pips'],range(1,len(board['dice'])+1),1,6))
    high=(1<<len(board['pips']))-1
    _check(_vector(board['legal'],range(1,high+1),1,high))
    _check(_vector(answer,(5,),-1000000,1000000) and answer[0] in board['legal'] and answer[1] in (0,1))
    tune=board['tune']
    _check(type(tune) is list and len(tune) in (12,13,30,48,49,50)
           and all(type(v) in (int,float) and math.isfinite(v) and abs(v)<=1500 for v in tune))
    if len(tune)>=49:
        _check(board['weather']==40117 and sorted(board['dice'])==RACE_DICE)


def _rows(path):
    if path.is_dir():
        path=path/'events.jsonl'
    _check(path.is_file() and path.stat().st_size<=64*1024*1024)
    last=0
    with path.open('rb') as src:
        for no in range(1,12002):
            line=src.readline(65537)
            if not line:
                break
            _check(no<=12000 and len(line)<=65536)
            row=json.loads(line)
            _check(type(row) is dict and type(row.get('event')) is str)
            now=row.get('t')
            _check(type(now) in (int,float) and last<=now<=365*86400)
            last=now
            yield no,row


def replay(path):
    legal={'/'.join(k):k for k in routes.MAP_KEYS}
    lib=routes.library()
    targets={s.key for stages in lib.plans.values() for s in stages}
    engine=Advisor()
    counts=Counter()
    drift=[]
    elapsed=0
    maps=[]
    try:
        for no,row in _rows(Path(path)):
            event=row['event']
            elapsed=row['t']
            counts[event]+=1
            if event=='map':
                states=row['states']
                _check(type(states) is dict and set(states)==set(legal))
                _check(all(v in ('unknown','open','done','locked') for v in states.values()))
                view=routes.Map.read(row['rank'],{legal[k]:v for k,v in states.items()})
                maps.append(len(view.done))
                counts['unknown']+=sum(v=='unknown' for v in states.values())
            elif event=='target':
                _check(row['key'] in targets)
            elif event=='result':
                _check(row['key'] in targets and row['result'] in ('victory','defeat','rescan'))
                counts[row['result']]+=1
            elif event=='advice':
                board,answer=row['observation'],row['answer']
                _validate(board,answer)
                if not engine.proc:
                    engine.start()
                actual=engine.call(json.dumps(board,allow_nan=False).encode('ascii'),12)
                if actual!=answer:
                    drift.append(no)
            elif event=='decision':
                _check(_vector(row['pips'],range(1,9),1,6))
                _check(_vector(row['chosen'],range(1,9),0,len(row['pips'])-1))
                _check(row['action'] in ('REROLL','SETTLE'))
                _check(row.get('proposed',row['action']) in ('REROLL','SETTLE'))
                counts['applied']+=int(row['applied'] is True)
            elif event=='grid':
                for k in ('visible','active'):
                    _check(isinstance(row[k],list) and len(row[k])<=24
                           and all(isinstance(n,str) and 1<=len(n)<=48 for n in row[k]))
                _check(not (Counter(row['active'])-Counter(row['visible'])))
            elif event=='claim':
                _check(row['page'] in ('tasks','prizes') and row['button'] in
                       ('一键领取','全部领取','领取全部','一键领取奖励','领取','领取奖励'))
            elif event=='reward_check':
                ids=row['tiers']
                _check(_vector(ids,range(31),1,30) and ids==sorted(set(ids)))
                _check(row['direction'] in (-3,3) and _int(row['retry'],0,2))
                counts['recovered_scrolls']+=int(row['retry']>0)
            elif event=='checkpoint':
                counts['confirmed']+=int(row['phase']=='已核实领取')
            elif event=='stash':
                counts['claimed']+=int(row['paid'] is True)
            elif event=='frame':
                _check(row['scene'] in ('map','detail','board','tasks','rewards','gear','prompt'))
            else:
                _check(event in ('start','paused'))
    finally:
        engine.close()
    _check(counts)
    print(f"记录时长 {elapsed:.1f} 秒，地图核对 {len(maps)} 次，未读清档位累计 {counts['unknown']} 次")
    if maps:
        print(f"已覆盖 {maps[0]} → {maps[-1]} 档")
    print(f"胜 {counts['victory']}，负 {counts['defeat']}，待复核 {counts['rescan']}，决策执行 {counts['applied']}/{counts['decision']}")
    print(f"本地重算 {counts['advice']} 个数值建议，差异 {len(drift)} 个")
    if counts['reward_check']:
        print(f"奖励栏核对 {counts['reward_check']} 次，其中原页补滚 {counts['recovered_scrolls']} 次")
    print('记录中已核实领取' if counts['confirmed'] else '记录中无领取完成结论')
    if drift:
        raise ValueError('重算不一致，前十个记录行号 '+','.join(map(str,drift[:10])))
