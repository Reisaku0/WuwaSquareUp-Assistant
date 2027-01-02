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


def _missing(goal, view, stash):
    fields = []
    unknown = []
    quick = goal == routes.FAST
    remaining = len((routes.FIRSTS if quick else routes.MAP_KEYS) - view.done)
    if remaining:
        fields.append(f'{remaining} 人首胜' if quick else f'{remaining} 档首胜')
    if goal == routes.ALL:
        if not stash or stash.badges is None:
            unknown.append('徽记')
        elif len(stash.badges) < 6:
            fields.append(f'{6-len(stash.badges)} 枚徽记')
        if not stash or not stash.wins_exact or stash.wins is None:
            unknown.append('胜场')
        elif stash.wins < 60:
            fields.append(f'{stash.wins}/60 胜')
        for label, value, target in [('方块', stash and stash.dice, 45), ('收藏', stash and stash.curios, 30)]:
            if value is None:
                unknown.append(label)
            elif value < target:
                fields.append(f'{label} {value}/{target}')
    if not routes.maxed(stash):
        if stash and stash.level is not None:
            fields.append(f'秘藏 {stash.level}/30 级')
        else:
            unknown.append('秘藏')
    if unknown:
        fields.append('、'.join(unknown)+'待核对')
    return ' · '.join(fields)


def _line(goal, view, stash, auto_walk):
    if routes.complete(goal, view, stash):
        return dict(missing='已完成并领取', games='0 局', time='0 分钟', minutes=0)
    missing = _missing(goal, view, stash)
    path = _project(goal, view, stash)
    if path is None or (not path and goal == routes.ALL and (not stash or stash.all_tasks is not True)):
        return dict(missing=missing or '任务待核对', games='待核对', time='待核对', minutes=None)
    if not path:
        label = '只需领取奖励' if stash.paid is False and routes.maxed(stash) else '核对并领取奖励'
        return dict(missing=label, games='0 局', time='约 1–2 分钟', minutes=2)
    if goal == routes.FAST and routes.FIRSTS - {routes.FINAL_TABLE} <= view.done:
        for suffix, count in [('枚徽记', sum(bool(s.emblem) for s in path)),
                              ('档困难', sum(s.mode == '困难' for s in path)),
                              ('场补胜', sum(s.mode == '简单' for s in path))]:
            if count:
                missing += f' · {count} {suffix}'
    low, high = _budget(path)
    if auto_walk:
        tables = len({s.name for s in path})
        near, far = _TRAVEL_SECONDS
        low += tables * near / 60
        high += tables * far / 60
    lo, hi = max(1, int(low)), ceil(high)
    # The model stores the lowest of three opponent success rates. Give a
    # planning range from required wins to conservative expected attempts.
    n = len(path)
    tries = ceil(sum(1/s.lower for s in path))
    games = str(n) if tries == n else f'{n}–{tries}'
    minutes = str(hi) if lo == hi else f'{lo}–{hi}'
    return dict(missing=missing or '任务待核对', games=f'约 {games} 局', time=f'约 {minutes} 分钟', minutes=hi)


def summary(view, stash, auto_walk=True):
    """JSON-ready comparison of the three goals on the same game snapshot."""
    return {code: _line(goal, view, stash, auto_walk) for goal, code in routes.GOALS.items()}
