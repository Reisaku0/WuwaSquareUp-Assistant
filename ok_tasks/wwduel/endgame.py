"""Small, bounded finish search after the map's ordinary first wins.

The trained hard encounters all use one loadout. Each contributes one
distinct collectible or one die. Collapse equivalent drops, but retain
the mechanic separately: the second turquoise unlocks three boss builds.
"""
from itertools import combinations
from math import prod

from . import routes

GOAL = 30000
GATE = ('热心的机械师','困难')


def points(wins, badges, dice, curios):
    # Only valid with all rank and opponent-count milestones.
    return (11500 + 300*(min(60,wins)//3) + 1500*badges
            + 1000*(dice>=25) + 1000*(dice>=35) + 1500*(dice>=45)
            + 1000*(curios>=15) + 1500*(curios>=30))


def _subsets(rows):
    for n in range(len(rows)+1):
        yield from combinations(rows,n)


def _hard_groups(view, stash, lib, bag, excluded):
    """Optimal prefix per (dice, curios, turquoise) with today's single-drop catalog."""
    dice,curios,gate=[],[],[]
    for s in lib.plans['all']:
        if (s.mode!='困难' or s.key in excluded or s.target not in view.opened
                or not routes.can_wear(s,bag)):
            continue
        drops=lib.loot[s.target]
        if len(drops)!=1:
            continue
        item=drops[0]
        if s.target==GATE and bag[item]<2:
            gate.append(s)
        elif item in routes.CURIOS and not bag[item] and stash.curios<30:
            curios.append(s)
        elif item in routes.LIMITS and stash.dice<45:
            dice.append(s)
    for group in (dice,curios):
        group.sort(key=lambda s:(s.seconds,-s.lower))
    for key in _subsets(gate):
        for d in range(min(len(dice),max(0,45-stash.dice-len(key)))+1):
            for c in range(min(len(curios),max(0,30-stash.curios))+1):
                # A partial set that does not cross a tier never beats the
                # faster safe filler. Only the mechanic can unlock a build.
                if c and stash.curios+c not in (15,30):
                    continue
                if d and stash.dice+d+len(key) not in (25,35,45):
                    continue
                yield key+tuple(dice[:d])+tuple(curios[:c]),d+len(key),c,bool(key)


def _cost(path,current,prepared):
    """Use the simulator's measured retry-inclusive seconds. No second division by p."""
    total=0.
    kits=set(prepared)
    for s in path:
        total+=s.seconds+routes.OPENING_SECONDS
        if s.build!=current:
            total+=13 if s.build in kits else 75
            current=s.build
        kits.add(s.build)
    return total


def best_path(view,stash,*,excluded=(),here=None,current=None,prepared=()):
    """Return a proposed path, () for receipt verification, or None if evidence is short."""
    final=routes.FINAL_TABLE
    if (not routes.FIRSTS-{final}<=view.done or view.level<7 or
            final not in view.done|view.opened or stash is None):
        return None
    first=final not in view.done
    if not first and routes.maxed(stash):
        return ()
    if (None in (stash.badges,stash.wins,stash.dice,stash.curios)
            or not stash.wins_exact or (first and stash.badges)
            or not set(getattr(stash,'confirmed_badges',()))<=stash.badges):
        return None
    base=points(stash.wins,len(stash.badges),stash.dice,stash.curios)
    credited=max(stash.points or 0,base)
    if not first and credited>=GOAL:
        return ()
    lib=routes.library()
    bag=routes.bag_for(view)
    filler=lib.fills['full']
    fill=(filler.key not in excluded and filler.target in view.done and routes.can_wear(filler,bag))
    candidates=[]
    for hard,d,c,gate in _hard_groups(view,stash,lib,bag,excluded):
        available=bag.copy()
        if gate:
            available.update(lib.loot[GATE])
        boss=[s for s in lib.plans['all'] if s.emblem and s.emblem not in stash.badges
              and s.key not in excluded and routes.can_wear(s,available)]
        boss.sort(key=lambda s:(s.build!=current,s.build!=filler.build,s.seconds,-s.lower))
        for badges in _subsets(boss):
            if first and not badges:
                continue
            wins=stash.wins+len(hard)+len(badges)
            earned=points(wins,len(stash.badges)+len(badges),stash.dice+d,stash.curios+c)
            deficit=GOAL-(credited+earned-base)
            extra=max(0,(deficit+299)//300*3-wins%3)
            if extra and (not fill or wins+extra>60):
                continue
            # All non-boss games use the same endgame kit. Group those games
            # together and avoid leaving the current table unnecessarily.
            block=hard+(filler,)*extra
            if here==filler.name and extra:
                block=(filler,)*extra+hard
            orders=[block+badges]
            if block and badges and not gate:
                orders.append(badges+block)
            for path in orders:
                if not path:
                    continue
                seconds=_cost(path,current,prepared)
                # Within a small timing margin prefer the safer plan. Product
                # of lower estimates is a ranking signal, not a live win rate.
                safety=prod(s.lower for s in path)
                candidates.append((seconds,safety,path))
    if not candidates:
        return None
    # Times are estimates, not stopwatch readings. Pay at most 5% over
    # the shortest forecast for a higher conservative first-try score.
    ceiling=min(c[0] for c in candidates)*1.05
    return min((c for c in candidates if c[0]<=ceiling),
               key=lambda c:(-c[1],c[2][0].name!=here,c[0],len(c[2])))[2]
