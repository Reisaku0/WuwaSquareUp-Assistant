"""Read-only forecasts. No estimate can establish a win or authorize a claim."""
from math import ceil

from . import endgame, routes


def _budget(path):
    """Minutes, excluding travel. Step.seconds already pays for failed openings."""
    # Match simulator/progression.py after the initial inspection. Bounds use
    # a recalled preset vs. creating every distinct missing preset once.
    seconds = 80 + 25 * (1 + sum(s.mode == '挑战赛' and not s.emblem for s in path))
    seen, previous = set(), None
    setup = 0
    for step in path:
        seconds += step.seconds + routes.OPENING_SECONDS
        if not step.emblem:
            p = step.lower
            seconds += 25 * (1-p)**2 / (p*(2-p))
        if step.build != previous and step.build.core != '命运徽记':
            seconds += 13
            if step.build not in seen:
                setup += 75 - 13
                seen.add(step.build)
        previous = step.build
    return seconds / 60, (seconds + setup) / 60


# First and third quartiles for 52 recorded transfers to a verified table.
# Use the same allowance when two goals have the same remaining opponents.
_TRAVEL_SECONDS = (63,193)


def _project(goal, view, stash):
    lib = routes.library()
    maximum = routes.maxed(stash)
    if goal == routes.FAST and routes.FIRSTS - {routes.FINAL_TABLE} <= view.done:
        finish = endgame.best_path(view, stash)
        if finish is not None or routes.FINAL_TABLE in view.done:
            return finish

    # Use the current planner's choice of double clears, then fill in any
    # later chapters that are still locked. Never count a hard win twice.
    path = lib.plans[routes.GOALS[goal]]
    steps = []
    done = set(view.done)
    preferred = list(routes.ordinary(goal, view, stash)) if view.level >= 7 else []
    for s in [*preferred, *path]:
        if s.emblem or s.target in done:
            continue
        if goal == routes.FAST:
            if maximum and s.mode == '困难':
                continue
            if s.target in routes.EXTRA and s.target in view.opened and view.level >= 7 and s not in preferred:
                continue
        steps.append(s)
        routes.cover(done, s.target)

    known = stash.badges if stash else None
    first = int(routes.FINAL_TABLE not in done)
    if first and (known or getattr(stash, 'confirmed_badges', ())):
        return None
    if maximum and goal != routes.ALL and not first:
        return steps
    if known is None and not first:
        return None
    badges = [s for s in lib.plans['all'] if s.emblem and s.emblem not in (known or ())]
    wins = stash.wins if stash and stash.wins_exact else None
    if goal == routes.ALL:
        steps.extend(badges)
        if wins is None and not steps:
            return None
        if wins is not None:
            steps.extend([lib.fills['full']] * max(0, 60-wins-len(steps)))
    elif maximum:
        steps.extend(badges[:first])
    else:
        # Only new drops can advance a collection. An already-owned curio
        # does not become a second one by clearing another difficulty.
        held = routes.bag_for(view)
        gains = [item for k in done-view.done for item in lib.loot[k]]
        dice = (stash.dice if stash and stash.dice is not None
                else sum(held[k] for k in routes.LIMITS))
        dice += sum(item in routes.LIMITS for item in gains)
        curios = (stash.curios if stash and stash.curios is not None
                  else len(set(held).intersection(routes.CURIOS)))
        curios += len((set(gains)-held.keys()).intersection(routes.CURIOS))
        for count in range(first, len(badges)+1):
            future = (wins or 0) + len(steps) + count
            points = endgame.points(future, len(known or ())+count, dice, curios)
            if points >= endgame.GOAL:
                break
        steps.extend(badges[:count])
        if wins is not None and points < endgame.GOAL:
            extra = 3*ceil((endgame.GOAL-points)/300) - future%3
            if future + extra > 60:
                return None
            steps.extend([lib.fills['full']] * extra)
    return steps


def _missing(goal, view, stash, path):
    quick=goal==routes.FAST
    n=len((routes.FIRSTS if quick else routes.MAP_KEYS)-view.done)
    fields=[f'{n} 位对手' if quick else f'{n} 档难度'] if n else []
    if quick:
        medals=sum(bool(step.emblem) for step in (path or ()))
    elif stash and stash.badges is not None:
        medals=6-len(stash.badges)
    else:
        medals=0
    if medals:
        fields.append(f'{medals} 枚徽记')
    if not fields:
        if goal==routes.ALL and stash and stash.wins_exact and stash.wins is not None and stash.wins<60:
            fields.append(f'{60-stash.wins} 胜')
        elif stash and stash.level is not None and stash.level<30:
            fields.append(f'秘藏 {30-stash.level} 级')
    return '还差'+'、'.join(fields) if fields else '还要看任务和奖励'


def _range(missing,lo,hi):
    lo,hi=max(1,int(lo)),max(1,ceil(hi))
    label=str(hi) if lo==hi else f'{lo}–{hi}'
    return dict(missing=missing,time=f'约 {label} 分钟',minutes=hi)


def _done():
    return dict(missing='已经拿满了',time='0 分钟',minutes=0)


def _line(goal,view,stash,auto_walk):
    if routes.complete(goal, view, stash):
        return _done()
    if goal==routes.FAST and routes.maxed(stash):
        return _range('还要领取奖励',1,2)
    path=_project(goal,view,stash)
    missing=_missing(goal,view,stash,path)
    if path is None or (not path and goal==routes.ALL and (not stash or stash.all_tasks is not True)):
        return dict(missing=missing,time='看完任务再估算',minutes=None)
    if not path:
        return _range('还要领取奖励',1,2)
    low,high=_budget(path)
    if auto_walk:
        tables=len({s.name for s in path})
        near,far=_TRAVEL_SECONDS
        low+=tables*near/60
        high+=tables*far/60
    return _range(missing,low,high)


def _caps(view,auto_walk,task):
    ordinary=set(routes.ROSTER)-set(routes.BOSSES)
    todo=ordinary
    if task is not None:
        from . import caps
        todo=ordinary-caps.completed(task)-getattr(task,'_caps_forecast',set())
    if not todo:
        return _done()
    # One initial visit per uncleared table. Add the easy unlocks separately.
    unlocks=sum((name,'简单') not in view.done for name in todo)
    games=len(todo)+unlocks
    # At 2x the first two cleared tables took 94–130 s including
    # selection/settlement. Allow longer games; walking is added below.
    low,high=games*1.9+1,games*2.6+2
    if auto_walk:
        low+=len(todo)*_TRAVEL_SECONDS[0]/60
        high+=len(todo)*_TRAVEL_SECONDS[1]/60
    return _range(f'还差 {len(todo)} 位对手',low,high)


def summary(view,stash,auto_walk=True,*,task=None):
    """Forecast each goal on the same character and game snapshot."""
    return dict(fast=_line(routes.FAST,view,stash,auto_walk),
                all=_line(routes.ALL,view,stash,auto_walk),
                caps=_caps(view,auto_walk,task))
