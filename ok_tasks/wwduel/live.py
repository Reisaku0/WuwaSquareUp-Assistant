"""Link the pure planner to positively identified Chinese game screens."""
from . import menu, sense, stash, records, prep, routes
from .battle import BattleTimeout
from .journey import MissedTarget, Unfinished
from .records import trace
from .rivals import match_name
from .routes import Map, MAP_KEYS, maxed
from .travel import Paused, NavigationMiss, approach, converse, shot


class ScreenPort:
    def __init__(self, task):
        self.t = task
        self.unconfirmed_wins = 0
        self.repeat_wins = None
        self._checked = None

    def check(self):
        self.t.executor.check_enabled()

    def restore(self, goal):
        return records.restore(self.t,goal)

    def save(self, run, view, phase, step=None):
        records.checkpoint(self.t,run,view,phase,step)
        trace(self.t,'checkpoint',phase=phase,attempts=run.played,six=run.six,
              key=step.key if step else '',done=len(view.done))
        if phase=='已核实领取':
            self.t.info_set('阶段',f'{run.goal} · 已核实完成和领取')

    def progress(self, run, view, step):
        self.t.info_set('进度',f'{run.goal} · 已覆盖 {len(view.done)}/{len(MAP_KEYS)} 档 · '
                        f'本次第 {run.played+1} 局 · 此目标第 {run.losses[step.key]+1} 次')
        trace(self.t,'target',key=step.key,losses=run.losses[step.key],rank=view.level)

    def _return(self, name):
        t=self.t
        f=shot(t)
        if sense.read_map(t,f) or stash.current_page(t,f):
            return
        if not name:
            for _ in range(12):
                if sense.hud(f) or sense.read_map(t,f):
                    return
                if sense.dialogue_icons(f):
                    name=match_name(sense.text(t,f,(.30,.706,.70,.808)))
                    if name:break
                if t.challenge_name():
                    return
                t.sleep(.4)
                f=shot(t)
            if not name:
                raise Paused('接管对局结束，尚未确认游戏返回位置')
        converse(t,name,after=True)

    def enter(self):
        t=self.t
        t.info_set('阶段','核对游戏画面及已有进度')
        f=shot(t)
        if sense.hud(f):
            t.sleep(.18)
            shot(t)  # corroborate the profile on a second HUD frame
            return False
        if sense.read_map(t,f):
            return False
        if stash.current_page(t,f):
            self.inspect(claim=False)
            return False
        if prep.leave_list_if_confirmed(t) or t.challenge_name():
            menu.leave_detail(t)
            return False
        if sense.dialogue_icons(f):
            name=match_name(sense.text(t,f,(.30,.706,.70,.808)))
            if name:
                converse(t,name,after=True)
                return False
        # Do not infer an opponent or medal from a previous invocation.
        result=t.resume_battle()
        if result=='playing':
            result=t.finish_battle()
        if result in ('victory','defeat'):
            if result=='victory':
                t.wins+=1
            self._return('')
            return True
        return False

    def _leave_if_needed(self):
        if self.t.challenge_name():
            menu.leave_detail(self.t)

    def scan(self):
        t=self.t
        self._leave_if_needed()
        t.info_set('阶段','核对各页对手及难度')
        for turn in range(3):
            level,states=menu.snapshot(t)
            try:
                view=Map.read(level,states)
            except ValueError as problem:
                if turn==2:
                    raise Unfinished(str(problem)) from problem
                t.sleep(.45)
                continue
            if turn==2 or all(states.get(k) in ('done','locked','open') for k in MAP_KEYS):
                trace(t,'map',rank=view.level,
                      states={'/'.join(k):v for k,v in states.items()})
                return view
            t.sleep(.45)
        raise Unfinished('无法核对活动地图')

    def inspect(self,*,claim):
        # The task page was just read after a repeat. Reuse that one observation
        # across a map refresh, never as the independent last read for completion.
        if claim and self._checked is not None:
            saved,self._checked=self._checked,None
            return saved
        self._checked=None
        t=self.t
        self._leave_if_needed()
        t.info_set('阶段','领取并核对免费奖励' if claim else '复核秘藏和任务进度')
        state=stash.inspect(t,claim=claim)
        trace(t,'stash',claim=claim,level=state.level,points=state.points,wins=state.wins,
              badges=sorted(state.badges) if state.badges is not None else None,
              paid=state.paid,all_tasks=state.all_tasks,dice=state.dice,curios=state.curios,
              wins_exact=state.wins_exact,confirmed_badges=sorted(state.confirmed_badges),
              claim_receipt=state.claim_receipt,last_page_clear=state.last_page_clear)
        t.info_set('秘藏',f"等级 {state.level if state.level is not None else '待核对'} · "
                   f"胜场 {state.wins if state.wins is not None else '待核对'}")
        return state

    def verify_repeat(self, step, previous):
        """Three-win quests can have a display granularity of three games."""
        def accepted(state):
            self._checked=state
            return True
        for _ in range(2):
            self.t.sleep(.5)
            current=self.inspect(claim=True)
            if step.emblem:
                if step.emblem in (current.badges or getattr(current,'confirmed_badges',())):
                    return accepted(current)
                if (current.paid is True and maxed(current)
                        and self.t.config.get('目标路线')!=routes.ALL):
                    return accepted(current)
            elif previous is not None:
                if ((current.wins is not None and previous.wins is not None
                     and current.wins>previous.wins) or
                    (current.points is not None and previous.points is not None
                     and current.points>previous.points) or
                    (current.all_tasks is True and previous.all_tasks is not True)):
                    self.unconfirmed_wins=0
                    return accepted(current)
                if (not previous.wins_exact and previous.wins is not None
                        and current.wins==previous.wins):
                    if self.repeat_wins!=previous.wins:
                        self.unconfirmed_wins=0
                        self.repeat_wins=previous.wins
                    self.unconfirmed_wins+=1
                    return self.unconfirmed_wins<3 and accepted(current)
        return False

    def select(self,step,repeated,retry):
        t=self.t
        try:
            if retry:
                name=t.challenge_name()
                if not name:
                    f=shot(t)
                    if sense.hud(f) and sense.prompt(t,f):
                        approach(t,step.name,timeout=8)
                        name=t.challenge_name()
                if name==step.name:
                    return True
            self._leave_if_needed()
            return menu.select(t,*step.target,allow_repeat=repeated)
        except NavigationMiss as error:
            t.info_set('阶段',f'{step.name}重新定位 · {error}')
            raise MissedTarget(str(error)) from error

    def play(self,step,level):
        self._checked=None
        t=self.t
        observed=getattr(t,'duel_level',0)
        if observed and min(observed,7)!=min(level,7):
            raise Paused('开局前命运等级变化，未启动挑战')
        if t.challenge_name()!=step.name:
            raise Paused('开局前对手变化，未启动挑战')
        step.assign(t,level)
        t.info_set('阶段',f'核对挑战 · {step.name} · {step.mode}')
        equip=t.duel_build is not None and t.config.get('新建推荐配装',True)
        t.duel_build_blocked=False
        if not t.start_challenge(step.mode,auto_equip=equip):
            if t.duel_build_blocked:
                menu.leave_detail(t)
                return 'blocked'
            raise Paused(t.info_get('开局') or '未确认开局')
        t.info_set('阶段',f'对局中 · {step.name}')
        try:
            result=t.finish_battle()
        except BattleTimeout:
            # A delayed result may have returned to the overworld. Only rescan
            # from a verified stable world/map, never retry an unconfirmed click.
            for _ in range(2):
                t.sleep(.45)
                frame=shot(t)
                if sense.confirm(t,frame) or not (sense.hud(frame) or sense.read_map(t,frame)):
                    raise
            t._battle_reset()
            trace(t,'result',key=step.key,result='rescan')
            return 'rescan'
        if result=='victory':
            t.wins+=1
            t.info_set('胜场',t.wins)
        trace(t,'result',key=step.key,result=result)
        self._return(step.name)
        return result
