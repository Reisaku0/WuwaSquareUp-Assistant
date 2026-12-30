"""Goal-driven, bounded automatic play. No game dependencies in the scheduler."""
from collections import Counter
from dataclasses import dataclass, field

from . import routes
from .routes import ALL, FINAL, complete


class Unfinished(RuntimeError):
    """A checkpoint was saved but finishing could not be verified."""


class MissedTarget(RuntimeError):
    """An explicitly verified, safe return to the world after failed travel."""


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

    def __post_init__(self):
        if self.goal not in routes.GOALS or type(self.limit)!=int or not 1<=self.limit<=routes.WIN_LIMIT:
            raise ValueError('自动推进目标或对局预算无效')
        routes.verify()

    def _choose(self, actions):
        valid = [s for s in actions if s.key not in self.blocked and
                 self.losses[s.key]<s.attempts and self.missed[s.key]<4]
        if not valid:
            return None
        ready = [s for s in valid if self.delayed.get(s.key,0)<=self.played]
        return (ready or valid)[0]

    def run(self, io):
        """All effects go through io. Re-read durable game facts at every restart."""
        self.played += int(io.enter())
        saved = io.restore(self.goal)
        self.six = saved.get('six') is not False or self.goal==ALL
        view = None
        stash = None
        fresh = False
        retry = None
        waiting = None
        unchanged = stale = 0
        uncertain=Counter()
        # Bound every branch, including transitions that never start a match.
        for _ in range(self.limit*5+24):
            io.check()
            if view is None:
                view = io.scan()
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
                # Inspect rewards at the first possible endgame, on a resumed
                # boss run, and when the last transition may have been a claim.
                if view.level>=7 or (FINAL,'挑战赛') in view.done:
                    stash=io.inspect(claim=True)
                else:
                    stash=None

            if complete(self.goal,view,stash):
                if fresh and complete(self.goal,view,io.inspect(claim=False)):
                    io.save(self,view,'已核实领取')
                    return
                stale+=1
                if stale>=3:
                    raise Unfinished('奖励领取状态不稳定')
                view=None
                continue

            if self.played>=self.limit:
                if not fresh:
                    view=None
                    continue
                raise Unfinished('达到本次对局预算，仍有目标未确认')

            candidates=list(routes.ordinary(self.goal,view,stash,six=self.six))
            step=self._choose(candidates)
            if step is None and not fresh:
                view=None
                retry=None
                continue
            if step is None:
                step=self._choose(routes.remaining(self.goal,view,stash,six=self.six))
            if step is None:
                if self.blocked or any(self.missed[k]>=4 for k in self.missed):
                    raise Unfinished('仍有目标无法抵达或核对装备，已保留进度')
                if any(self.losses[s.key]>=s.attempts for s in candidates+
                       routes.remaining(self.goal,view,stash,six=self.six)):
                    raise Unfinished('同一目标多次失败，已保留进度')
                stale+=1
                if stale>=3:
                    raise Unfinished('仍有档位、任务或奖励未能核实，请勿当作已完成')
                view=None
                continue

            repeated = step.target in view.done
            if repeated and not fresh:
                view=None
                continue
            if repeated and step.emblem and (not stash or stash.badges is None or step.emblem in stash.badges):
                raise Unfinished('徽记完成状态不明确，未重复开局')
            if repeated and not step.emblem and step.name!='怀亚特':
                raise Unfinished('未经规划的重复挑战')
            io.progress(self,view,step)
            try:
                found=io.select(step,repeated,retry==step.key)
            except MissedTarget:
                retry=None
                self.missed[step.key]+=1
                if self.missed[step.key]>=3:
                    self.delayed[step.key]=self.played+2
                io.save(self,view,'重新定位',step)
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
            if outcome=='blocked':
                self.blocked.add(step.key)
                io.save(self,view,'装备未能核实',step)
                view=None
                continue
            self.played+=1
            stale=0
            if outcome=='rescan':
                uncertain[step.key]+=1
                if uncertain[step.key]>2:
                    raise Unfinished('连续三次未确认对局结果，已保留进度')
                if repeated:
                    # A left-over result panel cannot be credited from a guess.
                    if not io.verify_repeat(step,stash):
                        raise Unfinished('上局结果无法从任务页确认')
                view=None
                continue
            if outcome=='defeat':
                self.losses[step.key]+=1
                n=self.losses[step.key]
                io.save(self,view,'落败',step)
                if n in (4,8,12):
                    self.delayed[step.key]=self.played+2
                if n%2==0:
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
            if repeated or step.emblem:
                io.save(self,view,'待核对任务',step)
                if not io.verify_repeat(step,stash):
                    raise Unfinished('任务进度未增加，停止无效重打')
                view=None
                continue
            view=view.won(step)
            io.save(self,view,'获胜',step)
            fresh=False
            waiting=step
            if step.mode=='挑战赛':
                view=None
        raise Unfinished('重复返回相同界面，已保留进度')
