"""Pass only numeric observations to the local policy kernel, with the UI acting as final gate."""
import gzip
from collections import Counter
from dataclasses import replace
from itertools import combinations
import json
import math
import os
from pathlib import Path
from queue import Queue,Empty
import subprocess
from threading import Event,Lock,Thread
from time import monotonic
import zlib

from .cube.engine.models import ActionType, BattleDecision, ARCHETYPE_BY_CORE_BADGE_ID, ARCHETYPE_BY_NAME
from .plan import LABELS

ROOT=Path(__file__).with_name("numeric")
POLICY_EXE=ROOT/'policy'/'DuelPolicy.exe'
CORE={v:k%1000 for k,v in ARCHETYPE_BY_CORE_BADGE_ID.items() if k<=80894007}
RACE_DICE=[9,10,10,33,33,38]

def masks(choices,active=()):
    legal={sum(1<<int(i) for i in c.die_indices):c for c in choices}
    # The UI scorer collapses indistinguishable dice. Restore only equivalent
    # positions so the numerics can make the same tie break as in a replay.
    if not active or len(active)>8:return legal
    def signature(ids):
        return tuple(sorted((active[i].pip,active[i].dice_id or 0,bool(active[i].debuffed)) for i in ids))
    by_sig={signature(c.die_indices):c for c in choices}
    for size in {len(c.die_indices) for c in choices}:
        for ids in combinations(range(len(active)),size):
            value=sum(1<<i for i in ids)
            if value in legal:continue
            choice=by_sig.get(signature(ids))
            if choice:legal[value]=replace(choice,die_indices=ids)
    return legal

def payload(state,record,policy,controls,phase,allowed,hot):
    # Never substitute the desired deck for the actual visible die identities.
    tr=state.turn_trackers
    active=state.active_dice
    if (not active or len(active)>8 or not allowed or not state.player_hp or not state.enemy_hp
            or state.player_hp<=0 or state.enemy_hp<=0
            or state.core_badge not in CORE or len(controls) not in (12,13,30,48,49,50)
            or not all(math.isfinite(x) and abs(x)<=1500 for x in controls)):
        return None
    race=len(controls) in (49,50)
    if race and (record['weather']!=40117 or state.weather.code!=40117):return None
    if any(d.index!=i or not 1<=d.pip<=6 for i,d in enumerate(active)):return None
    ids=[int(d.dice_id)-80893000 if d.dice_id is not None and 80893001<=d.dice_id<=80893040 else 1 for d in active]
    total=max(len(ids),len(state.equipped_dice_pool),7 if record['weather']==40305 else 6)
    if total>8:return None
    # Preserve active indices and reconstruct only the inactive remainder from
    # the visually observed inventory. Never infer a missing die from a plan.
    inactive=[1]*(total-len(ids))
    if len(controls)>30:
        pool=[int(q)-80893000 for q in state.equipped_dice_pool
              if q is not None and 80893001<=q<=80893040]
        if len(ids)==6 and all(d.dice_id for d in active):
            pool=list(ids)
        if len(pool)==6 and all(d.dice_id for d in active):
            for q in ids:
                if q not in pool:break
                pool.remove(q)
            if len(pool)==6-len(ids):
                inactive=pool
            else:
                controls=controls[:30]
        else:
            controls=controls[:30]
    if race and sorted(ids+inactive)!=RACE_DICE:
        # A partially observed or different deck must not index the race table.
        controls=controls[:30]
    if CORE[state.core_badge]==3 and state.elixir_pip not in (2,3,4,6):return None
    if state.weather.code in (40104,40118) and not all(d.dice_id for d in active):return None
    used=sum(int(bool(x))<<i for i,x in enumerate((tr.first_4plus_used,tr.first_2minus_used,
        tr.first_triple_used,tr.first_4straight_used,tr.first_2pairs_used,
        getattr(tr,'group_used',False),getattr(tr,'run_used',False),tr.dance_l3_used)))
    phase=min(max(phase,0),len(record['hp'])-1)
    return dict(dice=ids+inactive,pips=[int(d.pip) for d in active],
        items=[int(b)-80895000 for b in state.equipped_badge_ids if 80895001<=b<=80895047],
        core=CORE[state.core_badge],level=max(1,min(int(state.core_badge_level),3)),
        hp=int(state.player_hp),cap=max(int(state.player_hp),record['health']),
        enemy=int(state.enemy_hp),enemyCap=max(int(state.enemy_hp),record['hp'][phase]),
        elixir=int(state.elixir_pip or 0),vials=int(tr.elixir_triggers_used),faces=int(tr.picked_pips_mask)>>1,
        spent=used,taken=int(tr.select_count),points=int(state.turn_score),marks=int(state.benefit_marks or 0),
        weather=int(state.weather.code),phase=phase,round=int(state.turn_number),policy=policy,tune=controls,
        hot=max(int(bool(state.hot_dice_triggered)),hot),blazing=bool(state.blazing_state),busted=bool(tr.prev_turn_busted),
        curse=sum(1<<int(d.index) for d in active if d.debuffed),legal=sorted(allowed))


def _add_decision_inputs(task,state,match,req):
    """Enable the fitted policy only on the verified build and a complete observation."""
    cut=match.get('cut')
    verified=getattr(task,'_verified_build',None)
    rules=getattr(task,'_rules',None)
    enemy_cap=getattr(task,'_observed_caps',{}).get(req['phase'],match['hp'][req['phase']])
    req['enemyCap']=max(req['enemy'],enemy_cap)
    if (type(cut) not in (int,float) or not 0<=cut<=1500 or not rules
            or getattr(task,'_joined_mid_turn',False) or req['round']<1
            or req['weather']!=match['weather'] or task._duel_phase!=req['phase']
            or state.enemy_hp>enemy_cap or len(req['tune'])!=len(task.duel_tune)):
        return
    build=match['build']
    if not verified:
        # A recovered preset has no trusted card fingerprint. Use the detail
        # screen and a full in-game roll as independent proof for this turn.
        # Never turn this into a saved binding or fill an unseen die.
        detail=getattr(task,'_equipped_dice_pool',())
        seen=getattr(task,'_session_dice_pool',())
        if (req['weather']!=40412 or getattr(task,'duel_emblem','')!=build['core']
                or len(detail)!=6 or Counter(detail)!=Counter(seen)
                or any(i not in rules.dice for i in detail)
                or sorted(rules.dice[i].name for i in detail)!=sorted(build['dice'])):
            return
        from .wardrobe.loadout import Plan
        verified=Plan.read(build)
    if (verified.core!=build['core'] or sorted(verified.items)!=sorted(build['items'])
            or sorted(verified.dice)!=sorted(build['dice']) or len(verified.items)!=build['level']):
        return
    if req['weather']==40117:
        if req['core']!=1 or req['level']!=1 or state.equipped_badge_ids:return
    elif (ARCHETYPE_BY_NAME.get(verified.core)!=state.core_badge
          or state.core_badge_level!=build['level']
          or any(i not in rules.badges for i in state.equipped_badge_ids)
          or sorted(rules.badges[i].name for i in state.equipped_badge_ids)!=sorted(verified.items)):
        return
    # A full roll can establish the pool. For partial rolls restore only
    # previously seen dice, including inactive dice needed on the next refill.
    expected=list(verified.dice)
    if req['weather']==40305:expected.append('苍白方块')
    active=[d.dice_id for d in state.active_dice]
    remaining=getattr(state,'remaining_dice_pool',())
    if remaining and len(remaining)==len(active) and Counter(remaining)!=Counter(active):
        return
    pool=active.copy() if len(active)==len(expected) else list(state.equipped_dice_pool)
    if (len(pool)!=len(expected) or (not req['taken'] and len(active)!=len(pool))
            or any(i not in rules.dice for i in pool)
            or sorted(rules.dice[i].name for i in pool)!=sorted(expected)):
        return
    for i in active:
        if i not in pool:return
        pool.remove(i)
    dice=[int(i)-80893000 for i in active+pool]
    cap=match['health']+400*(28 in req['items'])
    if 40 in req['items'] and all(i==1 for i in dice):cap=cap*13//10
    heat=state.turn_trackers.heat_energy*2 if req['core']==6 else 0
    if state.player_hp>cap or not 0<=heat<=16:return
    req.update(cut=cut,bars=len(match['hp']),heat2=round(heat),dice=dice,cap=cap)


class PolicyUnavailable(RuntimeError):
    """Safe to display. Never include paths, child output or game observations."""


def _powershell():
    # The packaged app must never launch pwsh.exe from the game directory,
    # PATH or a Store stub. Use an already installed PowerShell 7 only.
    if os.name!='nt':
        import shutil
        return shutil.which('pwsh')
    import ctypes,re,winreg
    buf=ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None,0x26,None,0,buf)!=0:return None
    programs=Path(buf.value)
    exe=programs/'PowerShell/7/pwsh.exe'
    if exe.is_file():return str(exe)
    # Store installs are not enumerable under WindowsApps. Use only the
    # registered package name and construct the path under Program Files.
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r'Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages') as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                name=winreg.EnumKey(key,i)
                if re.fullmatch(r'Microsoft\.PowerShell_7\.[0-9.]+_(x64|arm64|x86)__8wekyb3d8bbwe',name):
                    exe=programs/'WindowsApps'/name/'pwsh.exe'
                    if exe.is_file():return str(exe)
    except OSError:
        pass
    return None


_launch_lock=Lock()

def _launch(command):
    options=dict(cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                 env=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT='1',POWERSHELL_UPDATECHECK='Off'))
    if os.name!='nt':return subprocess.Popen(command,**options)
    import ctypes
    # Child inherits this process error mode. Restore the worker's mode
    # immediately, including when Windows refuses to start the executable.
    kernel=ctypes.windll.kernel32
    with _launch_lock:
        previous=kernel.GetErrorMode()
        kernel.SetErrorMode(previous|0x0001|0x0002|0x8000)
        try:
            return subprocess.Popen(command,creationflags=subprocess.CREATE_NO_WINDOW,**options)
        finally:
            kernel.SetErrorMode(previous)


class _Channel:
    """One request at a time. Bound creation and the large table write as well as the reply."""
    def __init__(self,command):
        self.proc=None
        self.requests=Queue()
        self.replies=Queue()
        self.closed=Event()
        self.thread=Thread(target=self._serve,args=(command,),daemon=True,name='duel-local-decisions')
        try:self.thread.start()
        except RuntimeError:raise PolicyUnavailable('服务线程无法启动') from None

    def _serve(self,command):
        p=None
        try:
            p=self.proc=_launch(command)
            if self.closed.is_set():return  # Creation finished after cancellation.
            while not self.closed.is_set():
                raw=self.requests.get()
                if raw is None:break
                p.stdin.write(raw+b'\n')
                p.stdin.flush()
                line=p.stdout.readline(4096)
                if not line:raise BrokenPipeError()
                if not line.endswith(b'\n'):raise ValueError()
                self.replies.put(json.loads(line))
            # A healthy kernel exits cleanly on EOF.
            p.stdin.close()
            p.wait(timeout=.35)
        except (ValueError,RecursionError):
            self.replies.put(PolicyUnavailable('响应无效'))
        except (OSError,subprocess.SubprocessError) as exc:
            message='启动失败' if p is None else '通信中断'
            code=getattr(exc,'winerror',None) or getattr(exc,'errno',None)
            if code:message+=f' {code}'
            if p:
                try:message=f'退出 0x{p.wait(timeout=.15)&0xffffffff:08X}'
                except (OSError,subprocess.TimeoutExpired):pass
            self.replies.put(PolicyUnavailable(message))
        finally:
            if p:
                self._stop()
                try:p.wait(timeout=.5)
                except (OSError,subprocess.TimeoutExpired):pass
                for stream in (p.stdin,p.stdout):
                    try:stream.close()
                    except OSError:pass

    def _stop(self):
        p=self.proc
        if p and p.poll() is None:
            try:p.kill()
            except OSError:pass

    def close(self):
        # Closing a buffered stdin from here can block on the writer's lock.
        self.closed.set()
        self.requests.put(None)
        self.thread.join(.12)
        if self.thread.is_alive():
            self._stop()
            self.thread.join(.48)

    def call(self,raw,timeout,cancel=None):
        self.requests.put(raw)
        deadline=monotonic()+timeout
        while True:
            if cancel is not None and cancel.is_set():raise PolicyUnavailable('已停止')
            left=deadline-monotonic()
            if left<=0:raise PolicyUnavailable('响应超时')
            try:
                answer=self.replies.get(timeout=left if cancel is None else min(.1,left))
                break
            except Empty:pass
        if isinstance(answer,PolicyUnavailable):raise answer
        return answer


class Advisor:
    """Use one child for the whole task. No network, screenshots, window handles or game commands."""
    def __init__(self):
        self._channel=None
        self.failed=False
        self.status=''
        self.warmed=set()
    @property
    def proc(self):
        return self._channel.proc if self._channel else None
    def close(self):
        if self._channel:
            self._channel.close()
            self._channel=None
        self.warmed.clear()
    def start(self,cancel=None):
        self.close()
        self.status=''
        try:tables=gzip.decompress((ROOT/'values.json.gz').read_bytes())
        except (OSError,EOFError,zlib.error):raise PolicyUnavailable('策略表读取失败') from None
        issues=[]
        for name in ('内置','备用'):
            if cancel is not None and cancel.is_set():raise PolicyUnavailable('已停止')
            try:
                if name=='内置':
                    if not POLICY_EXE.is_file():raise PolicyUnavailable('文件缺失')
                    command=[str(POLICY_EXE)]
                else:
                    pwsh=_powershell()
                    if not pwsh or not (ROOT/'run.ps1').is_file():break
                    command=[pwsh,'-NoLogo','-NoProfile','-NonInteractive','-File',str(ROOT/'run.ps1')]
                self._channel=_Channel(command)
                if self.call(tables,10,cancel)!='ready':raise PolicyUnavailable('初始化失败')
                self.status='本地计算服务已响应' if not issues else f'备用计算服务已响应（{issues[0]}）'
                self.failed=False
                return
            except (PolicyUnavailable,OSError) as error:
                self.close()
                issues.append(name+(str(error) if isinstance(error,PolicyUnavailable) else '文件不可读'))
        raise PolicyUnavailable('，'.join(issues))
    def call(self,raw,timeout,cancel=None):
        try:return self._channel.call(raw,timeout,cancel)
        except PolicyUnavailable:
            self.close()
            raise
    def advise(self,task,state,choices):
        match=getattr(task,'duel_match',None)
        if self.failed or not match or task.config.get('策略风格','按对手')!='按对手':return None
        controls=getattr(task,'duel_tune',None)
        if not controls:return None
        allowed=masks(choices,state.active_dice)
        for rejected in getattr(task,'_rejected_picks',()):
            allowed.pop(sum(1<<i for i in rejected),None)
        req=payload(state,match,task.duel_policy,controls,task._duel_phase,allowed,task._duel_hot)
        def fallback(reason):
            task.info_set('策略来源',reason+'，改用常规重投计算')
            return None
        if req is None:return fallback('当前画面不足以核实对手策略')
        _add_decision_inputs(task,state,match,req)
        cancel=getattr(getattr(task,'executor',None),'exit_event',None)
        try:
            if not self.proc:
                self.start(cancel)
                if self.status.startswith('备用'):task.log_info(self.status)
            key=(req['weather'],req['core'],req['level'],tuple(sorted(req['dice'])),tuple(sorted(req['items'])))
            forecast=len(req['tune'])>=48
            timeout=8 if forecast and key not in self.warmed else 1.5
            result=self.call(json.dumps(req,separators=(',',':'),allow_nan=False).encode('ascii'),timeout,cancel)
            if forecast:self.warmed.add(key)
            if not isinstance(result,list) or len(result)!=5 or not all(type(i)==int for i in result):
                raise ValueError('malformed numeric advice')
            mask,reroll,gain,settle,direct=result
            choice=allowed.get(mask)
            if not choice or reroll not in (0,1):return fallback('未能复核建议组合')
            if not reroll and state.turn_score+choice.gain_score<state.weather.min_settle_score:
                return fallback('未达到最低结算分')
            if reroll and state.weather.min_select_count>1 and choice.remaining_dice==1:
                return fallback('剩余方块不足')
            if state.weather.require_hot_dice_to_kill and not state.hot_dice_triggered and not reroll and settle>=state.enemy_hp-1:
                return fallback('需要先触发连击')
            source=('牌组未核实，使用基础参数' if len(req['tune'])!=len(controls) else
                    '动态血量决策' if 'cut' in req else
                    '塔希娅高精度表' if len(controls)==50 else '离线选优')
            task.info_set('策略来源',source+' · 已核对可选组合')
            if getattr(task,'duel_trace',None) is not None:
                from .records import trace
                trace(task,'advice',observation=req,answer=result)
            action=ActionType.REROLL if reroll else ActionType.SETTLE
            text='重投' if reroll else '结算'
            return BattleDecision(action,tuple(choice.die_indices),state.turn_score+choice.gain_score,
                f"{LABELS[task.duel_policy]} · {'+'.join(choice.combo_labels)} · {text}，预计结算 {settle}，直伤 {direct}")
        except (PolicyUnavailable,OSError,ValueError,subprocess.SubprocessError) as error:
            self.failed=True
            self.close()
            if cancel is not None and cancel.is_set():task.executor.check_enabled()
            task.info_set('策略来源','本地推演不可用，改用常规重投计算')
            reason=str(error) if isinstance(error,PolicyUnavailable) else type(error).__name__
            task.log_info(f'数值推演不可用（{reason}），改用常规重投计算，保留画面合法性检查')
            return None
