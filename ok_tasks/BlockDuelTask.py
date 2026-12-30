"""Simplified Chinese cloud Wuthering Waves, one-time task for OK-WW."""
from contextlib import contextmanager
import ctypes
import time

from wwduel import menu, sense, plan
from wwduel.advisor import Advisor
from wwduel.battle import DuelBattleBase, BattleTimeout
from wwduel.prep import SetupMixin
from wwduel.rivals import ROSTER, match_name
from wwduel.travel import Paused, approach, converse, shot


@contextmanager
def exclusive_session():
    """The live shortcut and native task must never both control a match."""
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.CreateMutexW.argtypes = (ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p)
    api.CreateMutexW.restype = ctypes.c_void_p
    api.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = api.CreateMutexW(None,False,r'Local\OKWW_WuwaBlockDuel')
    if not handle:
        raise Paused('无法检查正在运行的任务')
    try:
        if ctypes.get_last_error()==183:
            raise Paused('方块对决任务已在运行')
        yield
    finally:
        api.CloseHandle(handle)


class BlockDuelTask(SetupMixin, DuelBattleBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.init_setup()
        self.name = '方块对决·命运博弈'
        self.description = '云鸣潮简中 16:9。自动识别地图、寻找对手并对局。跳过押注模式，指定对手只打一局。'
        self.default_config.update({
            '运行模式':'自动推进', '指定对手':'自动', '指定难度':'自动',
            '最多对局':64, '落败后原地重试一次':True, '新建推荐配装':True,
            '指定对手使用专属方案':True,
        })
        for k, opts in {
            '运行模式':['自动推进','只到挑战详情','仅当前对局','识别七页地图'],
            '指定对手':['自动',*ROSTER],
            '指定难度':['自动','简单','困难'],
        }.items():
            self.config_type[k] = {'type':'drop_down','options':opts}

    def next_frame(self):
        frame = super().next_frame()
        if frame is not None and sense.session_ended(self,frame):
            raise Paused('云鸣潮会话已结束或已在别处登录，未确认弹窗')
        return frame

    def validate_config(self, key, value):
        if key=='最多对局' and (not isinstance(value,int) or not 1<=value<=64):
            return '最多对局应为 1 到 64 之间的整数'

    def run(self):
        self.duel_match = None
        self.duel_policy = self.duel_tune = None
        self._advisor = Advisor()
        self.duel_build = None
        self._duel_active = None
        self._battle_reset()
        self.wins = 0
        self.stopped_reason = ''
        try:
            if not self.is_browser():
                raise Paused('请在 OK-WW 中选择云鸣潮浏览器设备')
            with exclusive_session():
                self._run_route()
        except (Paused, BattleTimeout) as error:
            self.stopped_reason = str(error)
            self.info_set('阶段',f'已暂停 · {error}')
            self.log_info(f'本次获胜 {self.wins} 场，{error}')
            return False
        finally:
            self._advisor.close()
        return True

    def _run_route(self):
        mode = self.config.get('运行模式','自动推进')
        target = self.config.get('指定对手','自动')
        target = '' if target=='自动' else target
        difficulty = self.config.get('指定难度','自动') if target else '自动'
        limit = self.config.get('最多对局',64) if not target and mode=='自动推进' else 1
        if ((target and target not in ROSTER) or self.validate_config('最多对局',limit)
                or difficulty not in ('自动','简单','困难')):
            raise Paused('请检查指定对手、难度和最多对局设置')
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
        finished, retried = set(), set()
        retry = None
        for turn in range(limit):
            self.executor.check_enabled()
            self.info_set('进度',f'第 {turn+1} / {limit} 场，已胜 {self.wins} 场')
            f = shot(self)
            self.duel_match = self.duel_policy = self.duel_build = None
            name = self.challenge_name()
            kind = ''
            in_game = False
            if retry:
                previous, kind = retry
                retry = None
                if not name and sense.prompt(self,f):
                    approach(self,previous,timeout=8)
                    name = self.challenge_name()
                if name!=previous:
                    raise Paused('未确认原对手，已停止重试')
            if not name and sense.dialogue_icons(f) and not sense.hud(f):
                speaker = match_name(sense.text(self,f,(.30,.706,.70,.808)))
                if speaker and (not target or speaker==target):
                    converse(self,speaker,after=True)
                    name = self.challenge_name()
            if not name and mode!='只到挑战详情' and not target:
                in_game = self._resume()
            if not in_game:
                if name:
                    if target and name!=target:
                        raise Paused(f'当前对手是{name}，与指定对手不同')
                    rival = ROSTER[name]
                    if not kind:
                        kind = rival.normal if rival.main or difficulty=='自动' else difficulty
                        if not target and mode=='自动推进':
                            kind = next((d for n,d in plan.route() if n==name and (n,d) not in finished),kind)
                else:
                    if mode=='仅当前对局':
                        raise Paused('请在挑战详情或对局内启动')
                    self.info_set('阶段','核对活动地图和首胜标记')
                    choice = menu.choose(self,target,difficulty,finished)
                    if not choice:
                        self.info_set('阶段','当前没有可识别的未完成目标')
                        return
                    name,kind,f = choice
                    menu.travel(self,name,f)
                    if self.challenge_name()!=name:
                        raise Paused(f'无法复核挑战详情中的{name}，未开局')
                if mode=='只到挑战详情':
                    self.info_set('阶段',f'已找到{name}，停在挑战详情')
                    return
                plan.assign(self,name,kind,(name,kind) in retried,manual=bool(target))
                auto = (mode=='自动推进' and self.duel_build is not None
                        and self.config.get('新建推荐配装',True))
                if not self.start_challenge(kind,auto_equip=auto):
                    raise Paused(self.info_get('开局') or '未能确认开局')
            self.info_set('阶段',f'对局中 · {name or "接管当前对局"}')
            while True:
                result = self.battle_tick()
                if result in ('victory','defeat'):
                    break
                self.sleep(.24)
            if result!='victory':
                if name:
                    converse(self,name,after=True)
                if (name and turn+1<limit and (name,kind) not in retried
                        and self.config.get('落败后原地重试一次',True)):
                    retry = (name,kind)
                    retried.add(retry)
                    self.info_set('阶段',f'{name}挑战失败，在原地重试一次')
                    continue
                raise Paused(f'{name or "当前对局"}挑战失败，已停止')
            self.wins += 1
            self.info_set('胜场',self.wins)
            self.info_set('阶段',f'{name or "当前对局"}获胜，等待返回')
            if not name:
                break
            finished.add((name,kind))
            if kind=='困难':
                finished.add((name,'简单'))
            converse(self,name,after=True)
        self.info_set('阶段',f'已完成，获胜 {self.wins} 场')

    def _resume(self):
        """Recognize only a duel screen, including the first-game tutorial."""
        frame = shot(self)
        if sense.hud(frame) or sense.active_page(frame):
            return False
        hint = sense.text(self,frame,(.35,.88,.65,.97))
        if (('继续' in hint and '特殊效果' in sense.text(self,frame,(.36,.015,.64,.11)))
                or (any(x in hint for x in ('最后一页','确认','确定')) and
                    any(x in sense.text(self,frame,(.03,.25,.36,.50)) for x in
                        ('挑战赛选手','生命阶段','特殊效果','连击与空掷','计分规则')))):
            self._battle_last_seen = self._battle_started = time.monotonic()
            return True
        state = self.battle_tick(frame)
        if state=='victory':
            self.wins += 1
            raise Paused('已退出上一局胜利页面，返回大世界后可继续')
        return state=='playing'
