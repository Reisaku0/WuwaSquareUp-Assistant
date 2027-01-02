"""Goal-driven, bounded automatic play. No game dependencies in the scheduler."""
from collections import Counter
from dataclasses import dataclass, field, replace

from . import endgame, estimates, routes
from .routes import ALL, FINAL, complete


class Unfinished(RuntimeError):
    """A checkpoint was saved but finishing could not be verified."""


class MissedTarget(RuntimeError):
    """Safe to select another opponent from the world or the verified map."""


class QuestOccupied(MissedTarget):
    """Retry after travelling elsewhere, without pressing a locked button."""


def _earned(stash,view):
    """Include achieved tasks that may not yet have been cashed in."""
    if (stash is None or not routes.FIRSTS<=view.done or view.level<7 or
            None in (stash.wins,stash.badges,stash.dice,stash.curios)):
        return stash
    # All rank and first-win milestones are satisfied on this map.
    earned=endgame.points(stash.wins,len(stash.badges),stash.dice,stash.curios)
    if routes.maxed(stash) or earned<=(stash.points or 0):
        return stash
    # An estimate can trigger a final inspection but never prove payment.
    return replace(stash,points=earned,paid=None)


def _credit(stash,view,step):
    """In-memory forecast after a verified win. Never certify a claim with it."""
    if stash is None:
        return None
    after=view.won(step)
    loot=routes.library().loot
    bag=routes.bag_for(view)
    gain=Counter(x for k in after.done-view.done for x in loot[k])
    wins=min(60,stash.wins+1) if stash.wins is not None else None
    dice=stash.dice
    if dice is not None:
        dice+=sum(q for x,q in gain.items() if x in routes.LIMITS)
    curios=stash.curios
    if curios is not None:
        curios+=len((set(gain)-set(bag)).intersection(routes.CURIOS))
    badges=stash.badges
    if step.emblem and badges is not None:
        badges=badges|{step.emblem}
    # Playing additional hard tiers cannot undo a verified level-30 claim.
    received=routes.maxed(stash) and stash.paid is True
    forecast=replace(stash,wins=wins,dice=dice,curios=curios,badges=badges,
                     paid=True if received else None,all_tasks=None,
                     claim_receipt=received and stash.claim_receipt,
                     last_page_clear=received and stash.last_page_clear)
    return _earned(forecast,after)


@dataclass
class Journey:
    goal: str
    limit: int = routes.WIN_LIMIT
    played: int = 0
    losses: Counter = field(default_factory=Counter)
    missed: Counter = field(default_factory=Counter)
    blocked: set = field(default_factory=set)
    delayed: dict = field(default_factory=dict)
    six: bool = True
    following: str = ''
    reserved: frozenset = frozenset()
    reuse_only: bool = False
    prepared: set = field(default_factory=set)
    current: object = None

    def __post_init__(self):
        if self.goal not in (routes.FAST,ALL) or type(self.limit)!=int or not 1<=self.limit<=routes.WIN_LIMIT:
            raise ValueError('自动推进目标或对局预算无效')
        routes.verify()

    def _choose(self, actions, *, local=False):
        later=None
        for step in actions:
            key=step.key
            if key in self.blocked or self.losses[key]>=step.attempts or (not local and self.missed[key]>=4):
                continue
            if self.delayed.get(key,0)<=self.played:
                return step
            if later is None:
                later=step
        return later

    def _ordinary(self,view,stash,nearby=None,retry=None):
        steps=list(routes.ordinary(self.goal,view,stash,six=self.six))
        if retry:
            return self._choose(s for s in steps if s.key==retry) or self._choose(steps)
        step=self._choose(steps)
        tables=('贝拉克','米耶尔','乔瓦娜')
        if step and step.name in tables:
            # Preserve the equipped build. Finish a verified table first,
            # then the remaining ground-floor tables before going upstairs.
            for name in (nearby,*tables):
                if name not in tables:
                    continue
                adjacent=self._choose(s for s in steps if s.name==name and s.build==step.build
                                      and self.delayed.get(s.key,0)<=self.played)
                if adjacent:
                    return adjacent
        return step

    def _finish_plan(self,view,stash,nearby):
        if self.goal!=routes.FAST:
            return None
        excluded=self.blocked|{k for k,v in self.missed.items() if v>=4}
        excluded.update(k for k,v in self.losses.items() if v>=3)
        return endgame.best_path(view,stash,here=nearby,excluded=excluded,
                                  current=self.current,prepared=self.prepared)

    def _local(self,view,stash,name,plan,*,allow_preset=False):
        choices=routes.at_table(self.goal,view,stash,name,six=self.six)
        if plan is not None:
            # A player can choose the order of useful tables. Repeating a
            # boss just for XP after the receipt is never useful.
            bag=routes.bag_for(view)
            choices=[s for s in plan if s.name==name and routes.can_wear(s,bag)]
            if not choices and plan:
                # A different verified hard drop may satisfy the very same
                # collection tier. Do not force the player to follow our order.
                lib=routes.library()
                def category(step):
                    if step.mode!='困难' or step.target==endgame.GATE:
                        return None
                    item,=lib.loot[step.target]
                    if item in routes.CURIOS and not bag[item]:
                        return 'curio'
                    if item in routes.LIMITS and stash.dice<45:
                        return 'die'
                useful={category(s) for s in plan}-{None}
                choices=[s for s in lib.plans['all'] if s.name==name and s.target in view.opened
                         and category(s) in useful and routes.can_wear(s,bag)]
            if not choices and name==FINAL and plan and not routes.maxed(stash):
                choices=routes.at_table(self.goal,view,stash,name,six=self.six)
        if name==FINAL and not allow_preset:
            # An early visit is optional. Never probe six incomplete builds
            # while the other tables still have equipment to earn.
            bag=routes.bag_for(view)
            choices=[s for s in choices if routes.can_wear(s,bag)]
        return self._choose((s for s in choices if self.losses[s.key]<3),local=True)

    def _wait(self,io,view,stash,recommend,plan,held,exclude):
        why=(recommend.build.core if recommend.emblem else
             '补累计胜场' if recommend.target in view.done else
             '困难胜利同时计入简单' if recommend.mode=='困难' and (recommend.name,'简单') not in view.done
             else '推进命运等级' if recommend.mode=='挑战赛' else '补'+recommend.mode+'首胜')
        table=held
        while io.manual:
            io.check()
            hint=why
            need_gear=False
            if table:
                # Once the route itself needs the final table, prep can
                # still verify a player's existing preset not seen on the map.
                step=self._local(view,stash,table,plan,allow_preset=recommend.name==FINAL)
                if step:
                    return step
                exclude=table
                reason='本桌结束' if table==held else '当前无需挑战'
                if any(k.startswith(table+'/') for k in self.blocked):
                    reason='暂缓'
                if table==FINAL:
                    bag=routes.bag_for(view)
                    need_gear=view.level<7 or any(not routes.can_wear(s,bag)
                        for s in routes.at_table(self.goal,view,stash,table,six=self.six))
                    if need_gear:
                        reason=hint='先打别人攒装备'
                io.message('当前桌',table+' · '+reason)
            io.message('建议对手',recommend.name+' · '+hint)
            table=io.wait_table(recommend.name,exclude,mode=recommend.mode,
                                repeat=recommend.target in view.done,need_gear=need_gear)
            if table is None or table=='@rescan':
                return table
        return None

    def _finished(self,io,view,stash):
        if self.goal==ALL and hasattr(io,'message'):
            io.message('收藏提示',routes.shop_hint(view,stash))
        # In manual mode a completed account still gets a battle assistant.
        # A player-started game cannot undo receipts. Keep the verified view
        # and do not open the seven map pages after each optional match.
        while True:
            if hasattr(io,'finish_walk_leg'):
                io.finish_walk_leg()
            if not getattr(io,'manual',False):
                io.save(self,view,'已核实领取')
                return
            if self.played>=self.limit:
                raise Unfinished('达到本次对局预算')
            io.check()
            if io.wait_table('',join_only=True)=='@rescan':
                self.played+=1

    def run(self, io):
        """All effects go through io. Re-read durable game facts at every restart."""
        self.played += int(io.enter())
        saved = io.restore(self.goal)
        self.six = saved.get('six') is not False or self.goal==ALL
        view = None
        stash = None
        reviewed = False
        fresh = False
        retry = None
        waiting = None
        unchanged = stale = 0
        uncertain=Counter()
        rechecked=set()
        missing_gear={}
        retraced=set()
        held=exclude=None
        badge_probe=False
        last_report=None
        # Bound every branch, including transitions that never start a match.
        for _ in range(self.limit*5+24):
            io.check()
            if view is None:
                view = io.scan()
                if getattr(io,'owned',None):
                    view=replace(view,owned=io.owned)
                fresh = True
                io.save(self,view,'核对')
                if waiting and waiting.target not in view.done:
                    unchanged += 1
                    if unchanged>=3:
                        raise Unfinished('胜利与地图进度不符，未重复挑战')
                    view = None
                    continue
                waiting = None
                unchanged = 0
                # At rank one the only route step uses starter gear. Check
                # rewards after the mandatory post-win map refresh instead.
                if stash is None and (view.level>1 or view.done):
                    stash=_earned(io.inspect(claim=False),view)

            manual=getattr(io,'manual',False)
            if not manual:
                held=exclude=None
            if missing_gear:
                bag=routes.bag_for(view)
                for key,(rank,previous) in list(missing_gear.items()):
                    if view.level>rank or bag-previous:
                        # A failed badge setup only describes that inventory.
                        # Preserve real losses and all other retry limits.
                        self.blocked.discard(key)
                        rechecked.discard(key)
                        del missing_gear[key]
            if (stash and stash.badges is None and not badge_probe and routes.FINAL_TABLE in view.done
                    and (self.goal==ALL or not routes.maxed(stash)) and hasattr(io,'inspect_badges')):
                badge_probe=True
                read=io.inspect_badges()
                if read is not None and set(stash.confirmed_badges)<=read:
                    stash=_earned(replace(stash,badges=read,confirmed_badges=read),view)
            if hasattr(io,'message') and last_report!=(view,stash,manual):
                io.message('路线估计',estimates.summary(view,stash,auto_walk=not manual,
                                                     task=getattr(io,'t',None)))
                last_report=view,stash,manual

            if complete(self.goal,view,stash):
                if fresh or self.goal==routes.FAST:
                    return self._finished(io,view,stash)
                stale+=1
                if stale>=3:
                    raise Unfinished('奖励领取状态不稳定')
                view=None
                continue

            # This goal is paid at level 30, even when a returning player
            # has fewer than 43 first wins. A forecast can prompt a claim,
            # but only the real receipt above may end the route.
            if self.goal==routes.FAST and routes.maxed(stash):
                if reviewed:
                    raise Unfinished('领取后未核实奖励回执，已保留进度')
                stash=io.inspect(claim=True)
                reviewed=True
                continue

            # An unreadable level after collection is not a points deficit.
            # Only recheck the receipt here, never schedule a filler match.
            if reviewed and (stash is None or (stash.level is None and stash.points is None)):
                stale+=1
                if stale>=3:
                    raise Unfinished('领奖后秘藏等级仍未确认，已保留进度')
                stash=io.inspect(claim=False)
                continue

            if self.played>=self.limit:
                if not fresh:
                    view=None
                    continue
                if not reviewed and (FINAL,'挑战赛') in view.done and routes.maxed(stash):
                    stash=io.inspect(claim=True)
                    reviewed=True
                    continue
                raise Unfinished('达到本次对局预算，仍有目标未确认')

            nearby=getattr(io,'last_table',None) or getattr(io,'nearby',None)
            plan=self._finish_plan(view,stash,nearby)
            step=self._choose(plan) if plan is not None else self._ordinary(view,stash,nearby,retry)
            if plan and hasattr(io,'message'):
                pieces=[f'{sum(bool(s.emblem) for s in plan)} 枚徽记',
                        f'{sum(s.mode=="困难" for s in plan)} 档困难',
                        f'{sum(s.mode=="简单" for s in plan)} 场补胜']
                io.message('路线','快速收尾 · '+'、'.join(p for p in pieces if not p.startswith('0 ')))
            # The first confirmed win at the final table authorizes another
            # missing emblem there. Verify its map stamp before leaving the
            # table or claiming, not between consecutive badge wins.
            at_final=bool(waiting and waiting.name==routes.FINAL and waiting.emblem)
            if plan is None and step is None and not fresh and at_final:
                step=self._choose(s for s in routes.remaining(self.goal,view,stash,six=self.six)
                                  if s.name==routes.FINAL and s.emblem)
            if step is None and not fresh:
                view=None
                retry=None
                continue
            if step is None and plan is None:
                step=self._choose(routes.remaining(self.goal,view,stash,six=self.six))
            required=routes.FIRSTS if self.goal==routes.FAST else routes.MAP_KEYS
            if step is None and not reviewed and required<=view.done:
                # A victory authorizes planning the next distinct emblem only.
                # Enter the stash once at the end and require actual receipts.
                stash=io.inspect(claim=True)
                reviewed=True
                continue
            if step is None:
                if self.blocked:
                    keys=sorted(self.blocked)
                    targets='、'.join(dict.fromkeys(k.split('/')[0] for k in keys))
                    raise Unfinished('配装未核实 · '+targets+'，请检查徽记、方块和收藏品')
                stuck=[k.split('/')[0] for k,v in self.missed.items() if v>=4]
                if stuck:
                    raise Unfinished('未能走到 · '+stuck[0]+'，请走到对手身边后点继续或按 F9')
                candidates=list(routes.ordinary(self.goal,view,stash,six=self.six))
                if any(self.losses[s.key]>=s.attempts for s in candidates+
                       routes.remaining(self.goal,view,stash,six=self.six)):
                    raise Unfinished('同一目标多次失败，已保留进度')
                stale+=1
                if stale>=3:
                    raise Unfinished('仍有档位、任务或奖励未能核实，请勿当作已完成')
                if reviewed:
                    stash=io.inspect(claim=False)
                    continue
                view=None
                continue

            if manual:
                step=self._wait(io,view,stash,step,plan,held,exclude)
                if step=='@rescan':
                    self.played+=1
                    view=stash=held=exclude=retry=waiting=None
                    reviewed=badge_probe=False
                    continue
                if step is None:
                    held=exclude=retry=None
                    continue
                held=step.name
                exclude=None
            repeated = step.target in view.done
            if repeated and not fresh and not (at_final and step.emblem and step.name==routes.FINAL):
                view=None
                continue
            if repeated and step.emblem and (not stash or stash.badges is None or step.emblem in stash.badges):
                raise Unfinished('徽记完成状态不明确，未重复开局')
            if repeated and not step.emblem and step.name!='怀亚特':
                raise Unfinished('未经规划的重复挑战')
            self.following=''
            after=_credit(stash,view,step)
            if not repeated and self.played+1<self.limit:
                won=view.won(step)
                upcoming=None
                if manual:
                    # Finishing another useful difficulty at this same table
                    # takes precedence over any shortcut to the map.
                    if step.mode=='挑战赛' and step.name!=FINAL:
                        # A promotion requires a fresh map even when every
                        # other row on the old map was locked.
                        self.following='核对新等级'
                    elif plan is not None:
                        rest=[s for s in plan if s.key!=step.key]
                        if not any(s.name==step.name for s in rest):
                            upcoming=self._choose(rest)
                    elif not self._local(won,after,step.name,None):
                        upcoming=self._ordinary(won,after)
                elif plan is None and step.mode!='挑战赛':
                    upcoming=self._ordinary(won,after)
                if upcoming and upcoming.name!=step.name:
                    self.following=upcoming.name
            # Prefer a disposable assistant preset over replacing slot 08.
            path=routes.library().plans[routes.scenario(self.goal,self.six)]
            badges=stash.badges if stash else None
            self.reserved=frozenset(s.build for s in path if s.key!=step.key and
                (s.emblem not in (badges or ()) if s.emblem else s.target not in view.done))
            self.reuse_only=bool(step.emblem and step.key not in rechecked and
                                 not routes.can_wear(step,routes.bag_for(view)))
            io.progress(self,view,step)
            try:
                select=io.select_local if manual else io.select
                found=select(step,repeated,retry==step.key)
            except MissedTarget as problem:
                retry=None
                self.missed[step.key]+=1
                if isinstance(problem,QuestOccupied) or self.missed[step.key]>=3:
                    self.delayed[step.key]=self.played+2
                io.save(self,view,'重新定位',step)
                # A missed walk cannot change rank, rewards or match results.
                # If the next promotion is the only remaining route, keep the
                # confirmed snapshot for one recovery cycle. The target's
                # map row and the actual challenge still get checked.
                if (self.missed[step.key]==4 and step.mode=='挑战赛' and not repeated
                        and not isinstance(problem,QuestOccupied) and step.key not in retraced
                        and not self.blocked and self._ordinary(view,stash) is None):
                    retraced.add(step.key)
                    self.missed[step.key]=0
                continue
            if not found and (manual or getattr(io,'manual',False)):
                # Moving away or changing walk control invalidates only
                # this selection. It says nothing about the map or losses.
                held=exclude=retry=None
                continue
            if not found:
                stale+=1
                if stale>=3:
                    raise Unfinished('目标详情与地图反复不符')
                view=None
                retry=None
                continue
            retry=None
            io.save(self,view,'待核对结果',step)
            outcome=io.play(step,view.level)
            if getattr(io,'owned',None):
                view=replace(view,owned=dict(Counter(view.owned or {})|Counter(io.owned)))
                after=_credit(stash,view,step)
            if outcome=='reselect':
                # Equipment and a missed start cannot change the map. F9
                # returns to the actual table, not to the seven-page scan.
                held=exclude=None
                retry=step.key
                io.save(self,view,'原地复核牌桌',step)
                continue
            if outcome=='@rescan':
                # A different, manually started game actually settled.
                self.played+=1
                view=stash=held=exclude=retry=waiting=None
                reviewed=badge_probe=False
                continue
            if outcome=='blocked':
                # A newly saved card can still be dimmed by the list animation.
                # Read the same table once more before buying a long detour
                # through hard-mode drops. This never credits or starts a game.
                if step.emblem and step.key not in rechecked:
                    rechecked.add(step.key)
                    retry=step.key
                    io.save(self,view,'原地复核徽记',step)
                    continue
                self.blocked.add(step.key)
                if step.emblem:
                    missing_gear[step.key]=view.level,routes.bag_for(view)
                if manual and hasattr(io,'message'):
                    io.message('当前桌',step.name+' · 配装未核实')
                io.save(self,view,'装备未能核实',step)
                continue
            self.played+=1
            self.current=step.build
            self.prepared.add(step.build)
            stale=0
            if outcome=='rescan':
                uncertain[step.key]+=1
                if uncertain[step.key]>2:
                    raise Unfinished('连续三次未确认对局结果，已保留进度')
                if repeated:
                    # A left-over result panel cannot be credited from a guess.
                    if not io.verify_repeat(step,stash):
                        raise Unfinished('上局结果无法从任务页确认')
                    stash=io.inspect(claim=False)
                    if step.emblem and fresh:
                        # The table's first-clear stamp was already verified.
                        # Only its task credit can change in a rematch.
                        stash=_earned(stash,view)
                        continue
                else:
                    stash=None
                view=None
                continue
            if outcome=='defeat':
                self.losses[step.key]+=1
                n=self.losses[step.key]
                io.save(self,view,'落败',step)
                if manual and n>=3:
                    raise Unfinished('连续落败 3 次 · '+step.name+'，请检查配装后按 F9')
                if n in (4,8,12):
                    self.delayed[step.key]=self.played+2
                if not manual and n%2==0 and not step.emblem:
                    view=None
                else:
                    retry=step.key
                continue
            if outcome!='victory':
                raise Unfinished('未得到明确对局结果')

            uncertain.pop(step.key,None)
            self.losses.pop(step.key,None)
            self.missed.pop(step.key,None)
            self.delayed.pop(step.key,None)
            reviewed=False
            if getattr(io,'manual',False):
                held=step.name
            if manual and step.emblem and hasattr(io,'inspect_badges'):
                # Never send the player to the next table on a predicted badge.
                actual=io.inspect_badges()
                if (actual is None or step.emblem not in actual or
                        not (getattr(stash,'badges',None) or frozenset())<=actual):
                    raise Unfinished(f'{step.build.core}任务未核实，请查看命运挑战后按 F9')
                if after is not None:
                    after=_earned(replace(after,badges=actual,confirmed_badges=actual),view.won(step))
                io.message('徽记进度',f'{len(actual)}/6 · '+step.build.core+'已核实')
            if repeated:
                if not step.emblem and not stash.wins_exact:
                    if not io.verify_repeat(step,stash):
                        raise Unfinished('任务进度未增加，停止无效重打')
                    stash=io.inspect(claim=False)
                else:
                    stash=after
                io.save(self,view,'获胜',step)
                continue
            if step.emblem and (after is None or after.badges is None):
                stash=None
                view=None
                continue
            view=view.won(step)
            stash=after
            io.save(self,view,'获胜',step)
            fresh=False
            waiting=step
            if step.mode=='挑战赛' and not step.emblem:
                view=None
        raise Unfinished('重复返回相同界面，已保留进度')
