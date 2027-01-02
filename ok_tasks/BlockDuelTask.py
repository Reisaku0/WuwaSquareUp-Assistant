"""Simplified Chinese cloud Wuthering Waves, one-time task for OK-WW."""
from contextlib import contextmanager
import ctypes
import time

from wwduel import menu, sense, plan, routes, records, stash
from wwduel.journey import Journey, Unfinished
from wwduel.live import ScreenPort
from wwduel.advisor import Advisor
from wwduel.battle import DuelBattleBase, BattleTimeout
from wwduel.prep import SetupMixin
from wwduel.rivals import ROSTER, match_name
from wwduel.travel import Paused, converse, shot


@contextmanager
def exclusive_session(name=r'Local\OKWW_WuwaBlockDuel',busy='方块对决任务已在运行'):
    """Protect a Windows session. By default only one task can control a match."""
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.CreateMutexW.argtypes = (ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p)
    api.CreateMutexW.restype = ctypes.c_void_p
    api.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = api.CreateMutexW(None,False,name)
    if not handle:
        raise Paused('无法检查正在运行的任务')
    try:
        if ctypes.get_last_error()==183:
            raise Paused(busy)
        yield
    finally:
        api.CloseHandle(handle)


class BlockDuelTask(SetupMixin, DuelBattleBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.init_setup()
        self.name = '方块对决·命运博弈'
        self.description = '云鸣潮简中 16:9。拿满奖励、全部收集只打常规挑战。选收瓶盖会自动用旧瓶盖对决，每局最多 30 个，输后最多补两次。只打牌时由你开局。'
        self.default_config.update({
            '运行模式':'自动推进', '指定对手':'自动', '指定难度':'自动',
            '目标路线':routes.FAST, '最多对局':routes.WIN_LIMIT, '新建推荐配装':True,
            '_duel_runs':{}, '_duel_caps':{},
            '指定对手使用专属方案':True,
        })
        for k, opts in {
            '运行模式':['自动推进','只打牌','只到挑战详情','仅当前对局','识别七页地图','只核对进度'],
            '目标路线':list(routes.GOALS),
            '指定对手':['自动',*ROSTER],
            '指定难度':['自动','简单','困难'],
        }.items():
            self.config_type[k] = {'type':'drop_down','options':opts}

    def next_frame(self):
        frame = super().next_frame()
        if frame is not None and sense.session_ended(self,frame):
            raise Paused('云鸣潮会话已结束或已在别处登录，未确认弹窗')
        if frame is not None and getattr(self,'_track_profile',False):
            records.identify(self,frame)
        return frame

    def validate_config(self, key, value):
        if key=='最多对局' and (type(value) is not int or not 1<=value<=routes.WIN_LIMIT):
            return f'最多对局应为 1 到 {routes.WIN_LIMIT} 之间的整数'

    def run(self):
        self.duel_owned = {}
        self.duel_badge_reuse_only = False
        self.duel_match = None
        self.duel_follow = ''
        self._vehicle_slot = 3
        self._wheel_origin = None
        self._walk_attempts = {}
        self._local_target = None
        self.duel_policy = self.duel_tune = None
        self.duel_trace = None
        self.require_emblem = False
        self._track_profile = True
        self.duel_profile = self._candidate_profile = ''
        self._next_profile_check = 0
        self._verified_build = None
        self._advisor = Advisor()
        self.duel_build = None
        self._duel_active = None
        self._battle_reset()
        self.wins = 0
        self.duel_defeats = 0
        self.stopped_reason = ''
        try:
            if not self.is_browser():
                raise Paused('请在 OK-WW 中选择云鸣潮浏览器设备')
            with exclusive_session():
                if getattr(self,'duel_calibrate',False):
                    self.duel_trace=records.Trace(getattr(self,'duel_trace_root',None))
                    self.info_set('诊断',str(self.duel_trace.folder))
                self._run_route()
        except (Paused, BattleTimeout, Unfinished) as error:
            self.stopped_reason = str(error)
            records.trace(self,'paused',reason=type(error).__name__)
            self.info_set('阶段',f'已暂停 · {error}')
            self.log_info(f'本次获胜 {self.wins} 场，{error}')
            return False
        finally:
            self._track_profile=False
            self.duel_owned.clear()
            self._advisor.close()
        return True

    def _run_route(self):
        mode = self.config.get('运行模式','自动推进')
        if mode=='只打牌':
            from wwduel.table import play_tables
            self._track_profile=False
            play_tables(self)
            return
        target = self.config.get('指定对手','自动')
        target = '' if target=='自动' else target
        difficulty = self.config.get('指定难度','自动') if target else '自动'
        limit = self.config.get('最多对局',routes.WIN_LIMIT) if not target and mode=='自动推进' else 1
        if ((target and target not in ROSTER) or self.validate_config('最多对局',limit)
                or difficulty not in ('自动','简单','困难')):
            raise Paused('请检查指定对手、难度和最多对局设置')
        if mode=='只核对进度':
            port=ScreenPort(self)
            receipt=port.inspect(claim=False) if stash.current_page(self,shot(self)) else None
            view=port.scan()
            if receipt is None:
                receipt=port.inspect(claim=False)
            self.info_set('阶段',f'已核对 {len(view.done)}/64 档首胜 · 秘藏'
                          +('确认领完' if receipt.paid is True else '未能确认领完')
                          +' · 未开局或领取')
            return
        if mode=='识别七页地图':
            f = shot(self)
            if sense.dialogue_icons(f) and not sense.hud(f):
                speaker = match_name(sense.text(self,f,(.30,.706,.70,.808)))
                if speaker:
                    converse(self,speaker,after=True)
            menu.scan(self)
            self.info_set('阶段','地图核对结束')
            return
        if mode not in ('自动推进','只到挑战详情','仅当前对局'):
            raise Paused('无法识别运行模式')
        if mode=='自动推进' and not target:
            goal=routes.goal_name(self.config.get('目标路线',routes.FAST))
            if goal not in routes.GOALS:
                raise Paused('目标路线无法识别')
            records.trace(self,'start',goal=goal,limit=limit)
            if goal==routes.CAPS:
                from wwduel import caps
                caps.run(ScreenPort(self),limit)
                return
            Journey(goal,limit).run(ScreenPort(self))
            return

        # Explicit single-opponent and inspection tools do not run the full route.
        f=shot(self)
        name=self.challenge_name()
        if not name and sense.dialogue_icons(f) and not sense.hud(f):
            speaker=match_name(sense.text(self,f,(.30,.706,.70,.808)))
            if speaker and (not target or speaker==target):
                converse(self,speaker,after=True)
                name=self.challenge_name()
        if not name and mode=='仅当前对局' and not target:
            result=self.resume_battle()
            if result=='playing':
                result=self.finish_battle()
            if result in ('victory','defeat'):
                self.wins=int(result=='victory')
                self.info_set('阶段','当前对局获胜' if self.wins else '当前对局落败')
                return
        if not name:
            if mode=='仅当前对局':
                raise Paused('请在挑战详情或对局内启动')
            choice=menu.choose(self,target,difficulty,set())
            if not choice:
                raise Paused('没有可核实的待挑战目标')
            name,kind,f=choice
            menu.travel(self,name,f)
            if self.challenge_name()!=name:
                raise Paused('挑战详情与地图不符')
        else:
            if target and target!=name:
                raise Paused(f'当前对手是{name}，与指定对手不同')
            rival=ROSTER[name]
            kind=rival.normal if rival.main or difficulty=='自动' else difficulty
        if mode=='只到挑战详情':
            self.info_set('阶段',f'已找到{name}，停在挑战详情')
            return
        if (name,kind) not in routes.MAP_KEYS:
            raise Paused('该对手没有指定的挑战难度')
        plan.assign(self,name,kind,manual=bool(target))
        equip=(mode=='自动推进' and self.duel_build is not None
               and self.config.get('新建推荐配装',True))
        if not self.start_challenge(kind,auto_equip=equip):
            raise Paused(self.info_get('开局') or '未确认开局')
        self.wins=int(self.finish_battle()=='victory')
        self.info_set('阶段','单局获胜' if self.wins else '单局落败')

    def finish_battle(self):
        while True:
            result=self.battle_tick()
            if result in ('victory','defeat'):
                return result
            if result!='playing':
                raise Paused('对局画面未确定')
            self.sleep(.24)

    def resume_battle(self):
        """Only resume a positively identified live duel or its result."""
        frame=shot(self)
        if sense.hud(frame) or sense.read_map(self,frame):
            return 'outside'
        hint=sense.text(self,frame,(.35,.88,.65,.97))
        if (('继续' in hint and '特殊效果' in sense.text(self,frame,(.36,.015,.64,.11)))
                or (any(x in hint for x in ('最后一页','确认','确定')) and
                    any(x in sense.text(self,frame,(.03,.25,.36,.50)) for x in
                        ('挑战赛选手','生命阶段','特殊效果','连击与空掷','计分规则')))):
            self._battle_last_seen=self._battle_started=time.monotonic()
            return 'playing'
        return self.battle_tick(frame)
