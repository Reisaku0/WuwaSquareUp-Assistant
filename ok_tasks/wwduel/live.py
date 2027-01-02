"""Link the pure planner to positively identified Chinese game screens."""
import time
from math import dist
from . import menu, sense, stash, records, prep, routes
from .battle import BattleTimeout
from .cube.engine.models import BattlePhase
from .journey import MissedTarget, QuestOccupied, Unfinished
from .records import trace
from .routes import Map, MAP_KEYS, maxed
from .travel import Paused, DialogueInterrupted, NavigationMiss, WalkSwitched, manual_walk, approach, converse, shot, speaker_name, _frame


class ScreenPort:
    def __init__(self, task):
        self.t = task
        self.unconfirmed_wins = 0
        self.repeat_wins = None
        self._checked = None
        self._entry_stash = None
        self._initial_read = False
        self.nearby = None
        self.last_table = None
        self._interrupted = None
        self._sent = self._landed = None
        self._arrival = None
        self._f_attempts = 0
        self._f_time = 0

    def check(self):
        self.t.executor.check_enabled()

    @property
    def manual(self):
        return manual_walk(self.t)

    def finish_walk_leg(self):
        """A real settlement ends a temporary F9 handoff, never a failed approach."""
        finish=getattr(getattr(self.t.executor,'exit_event',None),'finish_walk_leg',None)
        if finish:
            finish()

    def _player_walk(self,enabled):
        switch=getattr(getattr(self.t.executor,'interaction',None),'player_walk',None)
        if switch:
            switch(enabled)

    @property
    def owned(self):
        return getattr(self.t,'duel_owned',None)

    def message(self,tag,text):
        self.t.info_set(tag,text)

    def inspect_badges(self):
        self._leave_if_needed()
        return stash.inspect_badges(self.t)

    def restore(self, goal):
        return records.restore(self.t,goal)

    def save(self, run, view, phase, step=None):
        if hasattr(self.t.executor,'budget_used'):
            self.t.executor.budget_used=run.played+int(phase=='待核对结果')
        records.checkpoint(self.t,run,view,phase,step)
        if phase=='获胜':
            # Manual players can stay between tables indefinitely. Publish the
            # new count at settlement, without waiting for the next opening.
            self._report_map(view)
        trace(self.t,'checkpoint',phase=phase,attempts=run.played,six=run.six,
              key=step.key if step else '',done=len(view.done))
        if phase=='已核实领取':
            self.t.info_set('阶段',f'{run.goal} · 已核实完成和领取')

    def _report_map(self,view):
        self.t.info_set('首胜进度',f'命运等级 {view.level} · {len(routes.FIRSTS & view.done)}/{len(routes.FIRSTS)} 人 · {len(view.done)}/{len(MAP_KEYS)} 档')

    def progress(self, run, view, step):
        self._offer_help=run.missed[step.key]>=2
        # This only authorizes opening the map. The destination is chosen
        # again after settlement, also when a temporary F9 leg expires.
        self.t.duel_follow=run.following
        self.t.duel_badge_reuse_only=getattr(run,'reuse_only',False)
        self.t.duel_reserved=run.reserved
        self._report_map(view)
        self.t.info_set('进度',f'{run.goal} · 已覆盖 {len(view.done)}/{len(MAP_KEYS)} 档 · '
                        f'本次第 {run.played+1} 局 · 此目标第 {run.losses[step.key]+1} 次')
        trace(self.t,'target',key=step.key,losses=run.losses[step.key],rank=view.level)

    def _return(self, name):
        t=self.t
        f=shot(t)
        if sense.read_map(t,f) or stash.current_page(t,f):
            return
        if not name:
            for _ in range(30):
                if sense.hud(f) or sense.read_map(t,f):
                    return
                if sense.dialogue_icons(f):
                    name=speaker_name(t,f)
                    if name:break
                if t.challenge_name():
                    return
                t.sleep(.4)
                f=shot(t)
            if not name:
                raise Paused('接管对局结束，尚未确认游戏返回位置')
        converse(t,name,after=True)

    def record_result(self,result):
        # A resumed game and a newly started one have the same settlement.
        # Never count an attempt, a map rescan, or a battle with no verdict.
        t=self.t
        if result=='victory':
            t.wins+=1
            t.info_set('胜场',t.wins)
        elif result=='defeat':
            t.duel_defeats=getattr(t,'duel_defeats',0)+1
            t.info_set('负场',t.duel_defeats)
        else:
            return
        self._landed=None
        self.finish_walk_leg()

    def enter(self):
        t=self.t
        self._initial_read=True
        t.info_set('阶段','核对游戏画面及已有进度')
        # _guard_entry enables the automatic route's combat and quest recovery.
        # A player moving their own character retains control of those actions.
        t._guard_entry=not self.manual
        f=shot(t)
        # No pending confirmation belongs to this fresh task.
        menu._check_popup(t,f)
        if sense.hud(f):
            t.sleep(.18)
            shot(t)  # corroborate the profile on a second HUD frame
            return False
        if sense.read_map(t,f):
            return False
        menu.check_lesson(t,f,sense.text(t,f,(.008,.02,.28,.099)))
        if stash.current_page(t,f):
            self._entry_stash=self.inspect(claim=False)
            return False
        if (not self.manual and prep.leave_list_if_confirmed(t)) or t.challenge_name():
            menu.leave_detail(t)
            return False
        if sense.dialogue_icons(f):
            name=speaker_name(t,f)
            if name:
                converse(t,name,after=True)
                return False
        # Do not infer an opponent or medal from a previous invocation.
        return self._join_local()

    def _leave_if_needed(self):
        if self.t.challenge_name():
            menu.leave_detail(self.t)

    def scan(self):
        t=self.t
        if self.manual:
            t._guard_entry=False
        self._leave_if_needed()
        self.nearby=None
        t._entry_table=None
        world=shot(t)
        if sense.hud(world):
            for _ in range(2):
                self.nearby=sense.table_name(t,world)
                if self.nearby:
                    break
                t.sleep(.21)
                world=shot(t)
        t.info_set('阶段','核对各页对手及难度')
        watch=getattr(t,'_map_check',None) or menu.MapCheck()
        for turn in range(3):
            level,states=menu.snapshot(t,opening=self._initial_read,watch=watch)
            self.nearby=t._entry_table or self.nearby
            try:
                view=Map.read(level,states)
            except ValueError as problem:
                if turn==2:
                    raise Unfinished(str(problem)) from problem
                t.sleep(.45)
                continue
            # _stable has already retried uncertain slots locally. The planner
            # can use verified objectives and never credits an unknown stamp.
            watch.reset()
            t.info_set('地图识别',f'命运等级 {view.level} · 已首胜 {len(routes.FIRSTS & view.done)}/{len(routes.FIRSTS)} 人 · 已确认 {len(view.done)}/64 档')
            trace(t,'map',rank=view.level,
                  states={'/'.join(k):v for k,v in states.items()})
            return view
        raise Unfinished('无法核对活动地图')

    def inspect(self,*,claim,rematch=None):
        if not claim and self._entry_stash is not None:
            initial,self._entry_stash=self._entry_stash,None
            return initial
        # An uncertain repeat only needs a read. Never consume a claim for it.
        if not claim and self._checked is not None:
            saved,self._checked=self._checked,None
            return saved
        self._checked=None
        t=self.t
        self._leave_if_needed()
        t.info_set('阶段','领取并核对免费奖励' if claim else '复核秘藏和任务进度')
        initial,self._initial_read=self._initial_read,False
        state=stash.inspect(t,claim=claim,rematch=rematch,
                            normalize_tasks=initial and not claim and t.config.get('目标路线')!=routes.CAPS)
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
            if step.emblem:
                self.last_table=step.name
            return True
        repeat=(step.emblem and previous and previous.badges and previous.dice is not None
                and previous.curios is not None and self.t.config.get('目标路线')==routes.FAST)
        for turn in range(2):
            self.t.sleep(.5)
            current=self.inspect(claim=False,rematch=previous if repeat and not turn else None)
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

    def _local_frame(self):
        """Close only the game's verified event/map after one of our progress reads."""
        t=self.t
        f=_frame(t)
        if (self.manual and not sense.hud(f) and not sense.confirm(t,f)
                and menu._on_return_path(t,f)):
            f=menu._return_to_world(t)
        return f

    def _table_state(self,f):
        """Read-only. A waypoint, another prompt or a nameplate by itself is not a table."""
        t=self.t
        if sense.confirm(t,f):
            return 'busy',None
        if sense.hud(f):
            if t.config.get('目标路线')==routes.CAPS:
                from . import caps
                caps.observe_selection(t,f,None)
            row=sense.prompt_row(t,f)
            if row is None:
                return 'away',None
            name=sense.table_name(t,f,prompt_checked=True)
            if not name and self.manual:
                # The dice identify the activity, never an opponent. Read
                # the speaker or detail instead of guessing from the route.
                return ('dice' if sense.duel_icon(f,row) else 'obscured'),None
            # In the hall the avatar may cover the entire nameplate. Only use
            # a precise three-dimensional table position plus the challenge key.
            if not name:
                from . import hall,station
                pos=hall._point(t,f)
                if pos:
                    matches=[n for n,p in hall.TABLES.items() if dist(pos,p)<=2.5]
                    if len(matches)==1:
                        name=matches[0]
                elif station.position(t,f,at_table=True):
                    name='沉默的男人'
            return ('near',name) if name else ('obscured',None)
        name=prep._rival(t,f)
        if name:
            if (not prep.has_dialog(f) and prep._button(t,f,prep.START,'开始挑战')
                    and prep._button(t,f,prep.BUILD,'装备调整')):
                if t.config.get('目标路线')==routes.CAPS:
                    from . import caps
                    caps.observe_selection(t,f,name)
                return 'detail',name
            return 'busy',None
        if sense.dialogue_icons(f):
            name=speaker_name(t,f)
            if name:
                if sense.title(sense.text(t,f,(.16,.805,.84,.915))):
                    return 'dialogue',name
                # Repeat visitors hear ordinary dialogue, without the event
                # title. Require the actual duel choice AND the exit choice.
                if self._repeat_menu(f):
                    return 'dialogue',name
        return 'other',None

    def _join_local(self):
        """A manually started game has no verified association with the last preset."""
        from .table import _reset
        t=self.t
        _reset(t)
        t.require_emblem=False
        collecting=t.config.get('目标路线')==routes.CAPS
        if collecting:
            from . import caps
            caps.manual_start(t)
        result=t.resume_battle()
        if result=='playing':
            t.info_set('阶段','对局中 · 本局')
            result=t.finish_battle()
        if result not in ('victory','defeat'):
            return False
        if collecting:
            caps.manual_result(t,result)
        self.record_result(result)
        self._return('')
        self._checked=self._entry_stash=None
        self.nearby=self.last_table=None
        return True

    def join_if_started(self):
        """A player can press Start while we read a table or switch walk control."""
        t=self.t
        for attempt in range(2):
            if attempt:
                t.sleep(.2)
            if (self._table_state(_frame(t))[0]!='other' or
                    t._battle_phase(joining=True)==BattlePhase.OUT_OF_BATTLE):
                return False
        return self._join_local()

    def _repeat_menu(self,f):
        options={sense.clean(b.name) for b in sense.boxes(
            self.t,f,(.66,.48,.865,.706),target_height=1440)}
        return '再次挑战' in options and '离开' in options

    def _open_local(self,name):
        """Interact once. Only a fresh pair of observations can authorize a retry."""
        t=self.t
        self.check()
        if not self.manual or self._f_attempts>=2:
            return False
        if self._f_attempts:
            focus=getattr(t.executor.interaction,'restore_game_input',None)
            if focus:
                focus()
            expected=('near',name) if name else ('dice',None)
            if self._table_state(_frame(t))!=expected or not self.manual:
                return False
        self._f_attempts+=1
        self._f_time=time.monotonic()
        t.info_set('阶段',f'与{name}交互' if name else '已看到挑战 · 确认对手')
        t.send_key('f',down_time=.12,after_sleep=.62)
        return True

    def _deliver(self,name,mode,exclude,repeat):
        """Keep the next-opponent map open until the planned transfer is done."""
        t=self.t
        if self._sent==name:
            return
        if self.last_table==name or getattr(t.executor.exit_event,'walk_override',False):
            # A player taking over an automatic walk stays exactly where they are.
            self._sent=name
            self._landed=None
            return
        # The initial scan may have opened a map right over a useful table.
        nearby,self.nearby=self.nearby,None
        if nearby and nearby!=exclude:
            if nearby==name:
                self._sent=name
            return
        f=_frame(t)
        if sense.hud(f):
            state,who=self._table_state(f)
            if state!='away' and not (exclude and (who==exclude or state in ('dice','obscured'))):
                if who==name:
                    self._sent=name
                return
        elif not menu._on_return_path(t,f):
            # Never interrupt a player's own dialogue, match or draft.
            return
        if not self.manual:
            return
        self._sent=name
        self._landed=None
        self.message('带路',f'正在送你去{name}附近')
        if menu.send_nearby(t,name,mode,repeat=repeat):
            self._landed=name

    def wait_table(self,recommended_name,exclude=None,*,mode=None,repeat=False,need_gear=False,join_only=False):
        """A transfer never constrains the player's actual choice of table."""
        t=self.t
        t.duel_follow=''
        t._guard_entry=False
        self._arrival=None
        if not self.manual:
            return None
        self._left_manual=True
        if recommended_name and mode and not join_only and not need_gear:
            self._deliver(recommended_name,mode,exclude,repeat)
        if not self.manual:
            self.message('带路','结束')
            return None
        previous=None
        f=self._local_frame()
        normal='等待开局' if join_only else '等待选桌 · '+(recommended_name or '')
        if recommended_name and self._landed==recommended_name:
            normal=f'去找{recommended_name}，跟着追踪标记走'
        waiting=normal+(' · 先打别人攒装备' if need_gear else '')
        try:
            self._player_walk(True)
            self.message('带路',waiting)
            while self.manual:
                kind,name=self._table_state(f)
                if kind=='other' and t._battle_phase(joining=True)!=BattlePhase.OUT_OF_BATTLE:
                    kind='battle'
                if (kind,name)==previous and self.manual:
                    if kind in ('away','detail','dialogue','battle'):
                        self._f_attempts=0
                    if kind=='battle':
                        self._player_walk(False)
                        if self._join_local():
                            return '@rescan'
                        self._player_walk(True)
                    elif join_only:
                        # Once the goal is paid, an NPC or a selected tab
                        # cannot authorize another challenge. Wait for play.
                        pass
                    elif kind=='away':
                        exclude=None
                        waiting=normal
                        self.message('带路',waiting)
                    elif kind in ('dice','near') and self._f_attempts and time.monotonic()-self._f_time<2.5:
                        # Keep polling through the cloud's input delay.
                        pass
                    elif kind in ('dice','near') and self._f_attempts>=2:
                        self.message('带路','挑战未响应 · '+(name or ''))
                    elif kind=='dice':
                        if not exclude and self._open_local(None):
                            previous=None
                            f=_frame(t)
                            continue
                        self.message('带路',waiting)
                    elif kind=='obscured':
                        # Standing on the previous NPC hides the nameplate
                        # but leaves F visible. No request to interact again.
                        self.message('带路',waiting if exclude else '调整视角 · '+(recommended_name or ''))
                    elif (kind=='dialogue' and name!=exclude and self._repeat_menu(f)
                          and sense._white(f,(.598,.557,.612,.582))<.3):
                        self.message('带路','选择再战 · '+name)
                    elif name and name!=exclude:
                        # Transfer the confirmed observation to the planner
                        # once. No second round of OCR before pressing F.
                        self._arrival=(time.monotonic(),kind,name,f)
                        return name
                    elif name and kind=='detail':
                        # The player entered an unnecessary or locked table.
                        # Do not dismiss their detail or a preset they are editing.
                        self.message('带路','退出详情 · '+name)
                    elif name and kind=='dialogue':
                        self.message('带路','离开对话 · '+name)
                    elif name and name==exclude:
                        self.message('带路',waiting)
                previous=(kind,name)
                t.sleep(.18 if name or kind in ('dice','battle') else .35)
                f=_frame(t)
            if previous==('battle',None):
                self._player_walk(False)
                if self.join_if_started():
                    return '@rescan'
            return None
        finally:
            self._player_walk(False)
            self.message('带路','结束')

    def select_local(self,step,repeated,retry):
        """Open the verified nearby challenge only. Never call approach or menu.select."""
        t=self.t
        self._repeated=repeated
        arrival,self._arrival=self._arrival,None
        if not self.manual:
            return False
        if arrival and arrival[2]==step.name and time.monotonic()-arrival[0]<.5:
            _,kind,name,f=arrival
        else:
            f=self._local_frame()
            kind,name=self._table_state(f)
            # The F key and nameplate can lag the HUD at settlement. No
            # walking, turning or chasing if the player has left the table.
            for _ in range(4 if repeated or retry else 0):
                if kind not in ('away','obscured') or not self.manual:
                    break
                t.sleep(.22)
                f=_frame(t)
                kind,name=self._table_state(f)
            if name!=step.name:
                return False
            t.sleep(.18)
            f=_frame(t)
            if self._table_state(f)!=(kind,name):
                return False
        if not self.manual:
            return False
        if kind=='detail':
            self._f_attempts=0
            return True
        if kind=='near':
            if not self._open_local(name):
                return False
            for _ in range(10):
                frame=_frame(t)
                if not self.manual:
                    return False
                if sense.confirm(t,frame):
                    self._hold_table('挑战前出现确认框，请处理后回到桌边')
                    return False
                rival=prep._rival(t,frame)
                if rival:
                    self._f_attempts=0
                    if rival!=name:
                        t.info_set('当前桌',rival+' · 已换桌，重新选人')
                        return False
                    return True
                if sense.dialogue_icons(frame):
                    speaker=speaker_name(t,frame)
                    if speaker and speaker!=name:
                        t.info_set('当前桌',speaker+' · 已换桌，重新选人')
                        return False
                    if speaker==name or (not speaker and sense.title(sense.text(t,frame,(.16,.805,.84,.915)))):
                        f=frame
                        break
                t.sleep(.28)
            else:
                return False
        self._f_attempts=0
        if self._repeat_menu(f):
            # Only the highlighted rematch is safe, never the exit option.
            if sense._white(f,(.598,.557,.612,.582))<.3:
                self.message('带路','选择再战 · '+name)
                return False
            if not self.manual:
                return False
            t.send_key('f',down_time=.12,after_sleep=.65)
        try:
            converse(t,name)
        except DialogueInterrupted as exc:
            if not self.manual:
                raise
            kind,who=self._table_state(_frame(t))
            if kind=='other' and t._battle_phase(joining=True)!=BattlePhase.OUT_OF_BATTLE:
                # The player finished the dialogue and started before us.
                # wait_table will verify the active board on two fresh frames.
                return False
            if kind=='busy' or (kind=='dialogue' and who==name) or kind=='other':
                self._hold_table(str(exc))
            return False
        return t.challenge_name()==name

    def select(self,step,repeated,retry):
        t=self.t
        if self.manual:
            return False
        t._auto_navigating=True
        try:
            t.info_set('带路',('建议接管' if getattr(self,'_offer_help',False) else '可接管')+' · '+step.name)
            if getattr(self,'_left_manual',False):
                self._left_manual=False
                t._guard_entry=True
                self._repeated=repeated
                if self._resume_walk(step.name):
                    return not self.manual
            return self._select(step,repeated,retry) and not self.manual
        except WalkSwitched:
            t.executor.interaction.release()
            t._auto_navigating=False
            t._guard_entry=False
            t.duel_follow=''
            self._left_manual=True
            # A near-table marker helps only if control comes back at the
            # same coordinates. It never limits which table the player picks.
            if getattr(t,'_close_walk',None)==step.name:
                self._interrupted=step.name,sense.coordinates(t,_frame(t))
            return False
        finally:
            t._auto_navigating=False
            t.info_set('带路','结束')

    def _resume_walk(self,name):
        """One local check on handing back control, before any teleport."""
        t=self.t
        paused,self._interrupted=self._interrupted,None
        landed,self._landed=self._landed,None
        f=shot(t)
        if sense.hud(f):
            focus=getattr(t.executor.interaction,'restore_game_input',None)
            if focus:
                focus()
                f=shot(t)
        kind,who=self._table_state(f)
        if who==name and kind in ('detail','dialogue'):
            t.sleep(.22)
            if self._table_state(shot(t))!=(kind,name):
                return False
            if kind=='dialogue':
                converse(t,name)
            return t.challenge_name()==name
        if kind not in ('near','away','obscured'):
            return False
        if landed!=name and who and who!=name:
            return False
        if landed!=name and who!=name and not sense.npc(t,f,name):
            # No visible name. Only look around if we last saw the marker
            # within 4 m and the player is still on the same spot and floor.
            if not paused or paused[0]!=name or not paused[1]:
                return False
            now=sense.coordinates(t,f)
            if not now or dist(paused[1],now)>3:
                return False
        t.info_set('阶段',f'{name} · 从当前位置接着走' if landed==name else
                   f'{name} · 接回自动跑图，先在附近找桌位')
        try:
            if landed==name:
                # The walker may already be far from the beacon, or too
                # close to the NPC for its tracking icon to be visible.
                approach(t,name)
            else:
                approach(t,name,timeout=20)
        except NavigationMiss:
            return False
        return t.challenge_name()==name

    def _select(self,step,repeated,retry):
        t=self.t
        self._repeated=repeated
        try:
            nearby,self.nearby=self.nearby,None
            previous,self.last_table=self.last_table,None
            same_table=step.name in (previous,nearby)
            if same_table and not t.challenge_name() and not sense.hud(shot(t)):
                here=menu._return_to_world(t)
                if sense.near_target(t,here,step.name,None):
                    t.info_set('阶段',f'原地续打 · {step.name}')
                    approach(t,step.name,timeout=12)
                    return True
            # For a difficulty change at the same table stay with the NPC.
            # A matching prompt, nameplate and fresh difficulty check still apply.
            if retry or same_table:
                name=t.challenge_name()
                if not name:
                    f=shot(t)
                    if (sense.hud(f) and sense.prompt(t,f)
                            and sense.near_target(t,f,step.name,None)):
                        approach(t,step.name,timeout=8)
                        name=t.challenge_name()
                    elif (step.emblem and sense.hud(f) and getattr(t.executor,'feature_set',None)):
                        from . import hall
                        if hall.guide(t,step.name,f,local=True) or previous==step.name:
                            t.info_set('阶段',f'大厅内原地接续 · {step.name}')
                            approach(t,step.name,timeout=20)
                            name=t.challenge_name()
                if name==step.name:
                    t.info_set('阶段',f'原地续打 · {step.name}')
                    return True
            self._leave_if_needed()
            from . import hall
            if ((previous in hall.ROOM or nearby in hall.ROOM or
                    (retry and step.name=='曼弗雷德')) and step.name in hall.TABLES and
                    getattr(t.executor,'feature_set',None)):
                # The activity's default teleport can leave the same building.
                # Verify the map selection first and the actual floor on return.
                if menu._target(t,*step.target,repeated) is None:
                    return False
                here=menu._return_to_world(t)
                if (sense.near_target(t,here,step.name,None) or
                        hall.guide(t,step.name,here,local=True)):
                    t.info_set('阶段',f'大厅内原地接续 · {step.name}')
                    approach(t,step.name,timeout=20)
                    if t.challenge_name()!=step.name:
                        raise Paused(f'未核实大厅对手{step.name}，未开局')
                    return True
            return menu.select(t,*step.target,allow_repeat=repeated)
        except menu.Occupied as error:
            t.info_set('阶段',f'{error} · 稍后复查')
            raise QuestOccupied(str(error)) from error
        except NavigationMiss as error:
            # F may load after the tracker disappears. Reuse only an exact
            # challenge prompt at the same table, never a shop or a talk key.
            if not repeated:
                here=shot(t)
                if (sense.hud(here) and not sense.confirm(t,here)
                        and sense.table_name(t,here)==step.name):
                    t.info_set('阶段',f'{step.name} · 原地复核挑战键')
                    try:
                        approach(t,step.name,timeout=8)
                    except NavigationMiss:
                        pass
                    else:
                        if t.challenge_name()!=step.name:
                            raise Paused(f'未核实{step.name}，未开局')
                        return True
            t.info_set('阶段',f'{step.name}重新定位 · {error}')
            raise MissedTarget(str(error)) from error

    def _hold_table(self,reason):
        hold=getattr(self.t,'hold_table',None)
        if not hold:
            raise Paused(reason)
        hold(reason)

    def _recover_table(self,step,reason):
        """Keep the live route, including the player's actual table and all counters."""
        t=self.t
        profile=t.duel_profile
        t._battle_reset()
        while True:
            if self.join_if_started():
                return '@rescan'
            self._hold_table(reason)
            # F9 may arrive in a list after the player finished editing.
            # Never save/discard a draft or dismiss a confirmation for them.
            prep.leave_list_if_confirmed(t)
            f=_frame(t)
            if t.duel_profile!=profile:
                raise Paused('角色发生变化，未复用原角色进度')
            kind,who=self._table_state(f)
            if kind in ('near','dice','away','obscured','dialogue','detail'):
                # Selection below reads the actual table again. A manual
                # player may already have gone to another useful opponent.
                self.last_table=step.name if who==step.name else None
                return 'reselect'
            reason='请先处理弹窗或结束配装编辑，回到挑战详情再按 F9'

    def play(self,step,level):
        self._entry_stash=None
        self._checked=None
        t=self.t
        observed=getattr(t,'duel_level',0)
        if observed and min(observed,7)!=min(level,7):
            raise Paused('开局前命运等级变化，未启动挑战')
        name=t.challenge_name()
        if not name:
            t.sleep(.22)
            name=t.challenge_name()
        if name!=step.name:
            if not name and self.join_if_started():
                return '@rescan'
            if self.manual:
                return 'reselect'
            raise Paused('开局前对手变化，未启动挑战')
        step.assign(t,level)
        t.duel_rematch=bool(step.emblem and self._repeated)
        t.info_set('阶段',f'核对挑战 · {step.name} · {step.mode}')
        equip=t.duel_build is not None and t.config.get('新建推荐配装',True)
        t.duel_build_blocked=False
        for attempt in range(2):
            if t.start_challenge(step.mode,auto_equip=equip):
                break
            reason=t.info_get('开局') or '未确认开局'
            if '角色' in reason:
                raise Paused(reason)
            # A transient OCR miss before clicking start is cheap to check
            # here. A sent click is retried exclusively by prep on the same UI.
            if (not attempt and not t._start_sent and (t.duel_build_blocked
                    or reason.startswith('配装未核实 · ') or reason in (
                    '对手姓名不清楚或已切换','未同时确认装备调整和开始挑战','无法确认难度选中状态',
                    '开局前难度发生变化','开局前配装发生变化','挑战详情发生变化，未打开配装',
                    '挑战画面尚未稳定','配装点击未送达'))):
                t.sleep(.4)
                state=self._table_state(_frame(t))
                if state==('detail',step.name) and t.challenge_name()==step.name:
                    t.info_set('阶段','原地复核牌桌 · '+step.name)
                    continue
                if (self.manual and not t.duel_build_blocked and state[0]!='busy'
                        and reason in ('对手姓名不清楚或已切换','未同时确认装备调整和开始挑战',
                                       '挑战画面尚未稳定')):
                    # The player can start (including the VS transition) or
                    # change tables between the name check and the first tap.
                    # Drop the old build and wait for a verified table/board.
                    return 'reselect'
            if t.duel_build_blocked:
                # The challenge has not started. A different missing badge
                # can be prepared on this same, positively identified page.
                if self.join_if_started():
                    return '@rescan'
                if step.emblem or not self.manual:
                    self.last_table=step.name
                    return 'blocked'
            if t.duel_gear_failed:
                core=prep.Plan.read(t.duel_build).core
                t.duel_hand_gear.add(core)
                if reason.startswith('配装未核实 · '):
                    reason=f'配装没换好 · 请在装备调整里选好带「{core}」、收藏品放满的方案'
            return self._recover_table(step,reason)
        t.info_set('阶段',f'对局中 · {step.name}')
        t.duel_review=records.Review()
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
            t.duel_review.finish(t,step.key,'rescan')
            return 'rescan'
        if result in ('victory','defeat'):
            self.last_table=step.name
            self.record_result(result)
        if result=='victory':
            # A successful local approach is not a navigation miss on the next visit.
            t._local_target=None
            self._interrupted=t._close_walk=None
        t.duel_review.finish(t,step.key,result)
        self._return(step.name)
        return result
