"""Same live numeric policy, with the local 2x cloud timings. No client access."""
import json

from engine import CORES, DICE, HERE, ITEMS, MATCHES, Machine
import tempo


def play_seconds(events):
    import numpy as np
    turns, rolls = events[:,1].astype(float), events[:,2].astype(float)
    return np.maximum(14, -12.70628525 + 29.42676283*turns + 11.26234443*(rolls-turns))


def measure(events):
    """Three equiprobable rival scenarios. A retry stays in the same scenario."""
    means = tempo.aggregate(events)
    t = play_seconds(events).reshape(-1,3).mean(0)
    if any(z[0] <= 0 for z in means):
        raise ValueError('某组对手样本没有胜局，请增加样本量')
    seconds = sum((a+60)/z[0]-60 for a,z in zip(t,means))/3
    return dict(means=means,seconds=float(seconds))


def estimate(rows):
    # The 60 seconds per visit include a fresh opening, detail checks and
    # exit dialogue. The re-entry charge in measure() covers failed attempts.
    # No extra opening is charged for those retries. Map rereads after pairs
    # of defeats are accounted for separately.
    gear=tempo.fixed(rows,tempo.Clock(preset=75,recall=13))
    stats=[tempo.metrics(r) for r in rows]
    # The three complete routes use nine scans in the scheduler: launch,
    # six promotions, the last ordinary win and the end of the badge run.
    scans=9+sum(s['resumes'] for r,s in zip(rows,stats) if r['i']!=63)
    # An initial inventory and a single final claim visit. Count
    # neither NPC transitions nor re-entry as another gallery visit.
    initial,claim=55,80
    fight=sum(r['seconds'] for r in rows)
    total=fight+60*len(rows)+gear['setup']+gear['recall']+25*scans+initial+claim
    return dict(fight=fight,total=total,starts=sum(s['attempts'] for s in stats),
                busts=sum(s['busts'] for s in stats),setup=gear['setup']+gear['recall'],
                scans=scans,claims=1,audits=1,stash_seconds=initial+claim)


def show(command,samples=0,seed=None):
    from wwduel import routes
    data=json.loads((HERE/'progression.json').read_text('utf8'))
    # This benchmark compares fixed historical paths, not the live wager route.
    plans={routes.FAST:'fast','首胜对照':'clear',routes.ALL:'all'}
    goals=plans if command=='耗时' else {command:plans[command]}
    if samples and (not 300<=samples<=60000 or samples%3 or seed is not None and not 0<=seed<2**31):
        raise ValueError('样本量须为 300 至 60000 的 3 的倍数，种子须为非负 32 位有符号整数')
    print('离线对照路线从 1 级、0 场已计胜利开始。已计入的胜场可省去补胜。')
    for goal,name in goals.items():
        rows=tempo.route(data,name)
        badges,spend=tempo.check_route(rows,initial_dice=7)
        score,stars,dice,count,_=tempo.rewards(rows,spend,initial_dice=7)
        if samples:
            with Machine() as machine:
                for row in rows:
                    first=data['seed'] if seed is None else seed
                    z=tempo.simulate(machine,row,samples,first+1019*row['i'] if seed is None else seed)
                    row.update(measure(z))
        x=estimate(rows)
        print(f"{goal}  {len(rows)}胜  期望{x['starts']:.2f}局  首胜星声{stars}  "
              f"秘藏{score}分  方块{dice}  收藏{count}  末战{len(badges)}徽记")
        print(f"对战含重试{x['fight']/60:.1f}分钟，含开局、配装与核对约{x['total']/60:.1f}分钟")
        print(f"其中配装{x['setup']/60:.1f}分钟，地图复核约{x['scans']:.1f}次，初查和最后领奖共{x['stash_seconds']}秒")
        if command=='耗时':continue
        print('序号  命运等级  对手  难度  预计首胜率  对战秒数')
        last=None
        for n,row in enumerate(rows,1):
            c,d,g=tempo.kit(row)
            if last!=(c,d,g):
                print(CORES[c],'、'.join(DICE[v] for v in d),' / ','、'.join(ITEMS[v] for v in g))
                last=c,d,g
            m=MATCHES[row['i']]
            extra='可省' if goal==routes.FAST and (m['name'],m['mode']) in routes.EXTRA else ''
            print(f"{n:02d}  {row['k']}级  {m['name']}  {m['mode']}  "
                  f"{tempo.metrics(row)['p']:.1%}  {row['seconds']:.1f}  {extra}")
    print('云端 2 倍速模型，含重试和两败复核，未计教学、传送、跑图、卡顿和掉线。')
