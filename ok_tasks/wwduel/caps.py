"""Old bottle caps. Only this route can authorize an in-game duel stake."""
from collections import Counter
from dataclasses import replace
import time

from . import estimates, menu, records, routes, sense
from .battle import BattleTimeout
from .journey import MissedTarget, Unfinished, _credit
from .rivals import BOSSES, PAGES, ROSTER
from .travel import Paused, shot


PLAYERS=tuple(name for name,r in ROSTER.items() if not r.main)
MAX_ATTEMPTS=3


def _state(t):
    """Never turn unreadable expenditure history into a new allowance."""
    key=getattr(t,'duel_profile','')
    if not key:
        return {}
    saved=t.config.get('_duel_caps',{})
    current=saved.get(key,{}) if isinstance(saved,dict) else None
    if (not isinstance(current,dict) or any(
            n not in PLAYERS or not isinstance(row,dict)
            or type(row.get('used')) is not int or not 0<=row['used']<=MAX_ATTEMPTS
            or row.get('pending') not in (None,'sent','started')
            or (row.get('pending') and (not row['used'] or type(row.get('before')) is not int
                or not 5<=row['before']<=300 or type(row.get('stake')) is not int
                or not 5<=row['stake']<=min(30,row['before'])))
            or (row.get('left') is not None and
                (type(row['left']) is not int or not 0<=row['left']<=300))
            for n,row in current.items())):
        raise Paused('上次的瓶盖记录读不出来，请先导出诊断包')
    return current


def remaining(t):
    """Last confirmed balances, not predictions derived from wins or ticks."""
    return {n:r['left'] for n,r in _state(t).items() if r.get('left') is not None}


def completed(t):
    return frozenset(n for n,left in remaining(t).items() if left==0)


def attempts(t):
    return {n:r['used'] for n,r in _state(t).items()}


def _save(t,changes):
    key=t.duel_profile
    if not key or key!=getattr(t,'_caps_profile',key) or t.config.get('目标路线')!=routes.CAPS:
        raise Paused('角色或路线已变更，已停止收瓶盖')
    old=_state(t)
    if all(old.get(n)==v for n,v in changes.items()):
        return
    current={**old,**changes}
    t.config['_duel_caps']={**t.config.get('_duel_caps',{}),key:current}
    if _state(t)!=current:
        raise Paused('瓶盖进度没存好，请检查可用空间')


def _balances(t,readings):
    current=_state(t)
    changed={}
    for name,left in readings.items():
        if type(left) is not int or not 0<=left<=300:
            continue
        row=dict(current.get(name,{'used':0}))
        # A partial balance proves at least one previous player encounter.
        # Do not guess how many times someone played before installing us.
        if left!=30:
            row['used']=max(1,row['used'])
        if left==0 or row.get('pending')=='started' or left!=row.get('before'):
            row.pop('pending',None)
            row.pop('before',None)
        row['left']=left
        changed[name]=row
    _save(t,changed)


def observe_selection(t,f,name):
    """Manual games need their own positive evidence. A recommendation isn't one."""
    from . import caps_screen
    t._caps_observed=None
    if name in PLAYERS and t.duel_profile and caps_screen.at_detail(t,f)==name:
        t._caps_observed=(t.duel_profile,name,time.monotonic())


def manual_start(t):
    seen=getattr(t,'_caps_observed',None)
    t._caps_manual=t._caps_observed=None
    if seen and t.duel_profile==seen[0] and time.monotonic()-seen[2]<12:
        t._caps_manual=seen[:2]


def manual_result(t,result):
    seen=getattr(t,'_caps_manual',None)
    t._caps_manual=None
    if not seen or seen[0]!=t.duel_profile or result not in ('victory','defeat'):
        return
    name=seen[1]
    row=_state(t).get(name,{'used':0})
    if not row.get('pending'):
        _save(t,{name:{'used':min(MAX_ATTEMPTS,row['used']+1),'result':result}})


def _detail(t,m,f,name):
    from . import caps_screen
    r=ROSTER[name]
    if m.page!=r.page:
        m,f=menu.read_page(t,m,r.page)
    if m.detail!=name:
        m,f=menu.read_page(t,m,r.page,name)
    if m.read.get(name)!=r.row or m.detail!=name:
        raise Paused(f'看不清{name}的瓶盖数量，请回到对手地图')
    info,f=caps_screen.select_detail(t,name,f)
    return m,f,info


def scan_page(t,m,f,values):
    """Read alongside the seven normal pages, without an extra map traversal."""
    if t.config.get('目标路线')!=routes.CAPS or t.duel_profile!=t._caps_profile:
        raise Paused('角色或路线已变更，已停止收瓶盖')
    known=completed(t)|t._caps_known
    for r in PAGES[m.page]:
        name=r.name
        if (r.main or name in known or name in t._caps_scan
                or values.get((name,'简单'))!='done' or m.read.get(name)!=r.row):
            continue
        # A pending payment, changed stamp or unknown balance always requires
        # a fresh read. Re-entering an untouched table still checks both
        # balances again at the actual VS screen before spending anything.
        row=_state(t).get(name,{})
        if (row.get('left')==30 and not row.get('used') and not row.get('pending')
                and sense.stamp(f,r.row,2 if r.hard else 1)=='open'):
            continue
        t.info_set('阶段',f'查看旧瓶盖 · {name}')
        m,f,info=_detail(t,m,f,name)
        t._caps_scan[name]=info
    return m,f


def forecast_page(t,m,f,values):
    """For the other two cards, read only marked duels, never an actual VS page."""
    cleared=t._caps_forecast
    for r in PAGES[m.page]:
        if (r.main or r.name in cleared or values.get((r.name,'简单'))!='done'
                or m.read.get(r.name)!=r.row or sense.stamp(f,r.row,2 if r.hard else 1)!='done'):
            continue
        # A green check proves a win but not that a partial stake collected everything.
        m,f,info=_detail(t,m,f,r.name)
        if not info.locked and info.remaining==0:
            cleared.add(r.name)
    return m,f


def _scan(io,known=frozenset()):
    t=io.t
    t._caps_known=known
    t._caps_scan={}
    try:
        view=io.scan()
        details=t._caps_scan
    finally:
        t._caps_scan=None
        t._caps_known=frozenset()
    _balances(t,{n:d.remaining for n,d in details.items() if not d.locked})
    return replace(view,owned=io.owned),{n for n,d in details.items() if d.locked}


def _read_after(io,name):
    """Have the game confirm an empty opponent, including after a partial win."""
    io._leave_if_needed()
    m,f=menu.open_map(io.t)
    _,_,info=_detail(io.t,m,f,name)
    if not info.locked:
        _balances(io.t,{name:info.remaining})


def _progress(io,view,stash):
    io.message('瓶盖进度',f'{len(completed(io.t))}/{len(PLAYERS)} 人')
    io.message('路线估计',estimates.summary(view,stash,auto_walk=not io.manual,task=io.t))


def _step(view,name,mode):
    lib=routes.library()
    path=lib.plans['fast']+lib.plans['clear']+lib.plans['all']
    action=next(s for s in path if s.target==(name,mode))
    return routes._at_rank(action,view.level,routes.bag_for(view),path)


def _equip(t,view,name):
    """Keep the opponent's actual rules, using the strongest owned common preset."""
    r=ROSTER[name]
    step=_step(view,name,'困难' if r.hard else '简单')
    full=routes.library().fills['full']
    if view.level>=full.rank and routes.can_wear(full,routes.bag_for(view)):
        step=replace(step,build=full.build)
    step.assign(t,view.level,duel=True)
    t.duel_match.update(mode='对决',cut=None)
    t.duel_rematch=False
    t.duel_follow=''
    # caps_screen enables reuse-only for its own call. Leave the next
    # ordinary unlock on the normal equipment policy.
    t.duel_badge_reuse_only=False
    t.duel_reserved=frozenset()
    t.caps_enemy_rank=0
    t.caps_offer=None
    t.info_set('对手',name+' · 对决')


def _pending(t,name,rival,stake):
    row=_state(t).get(name,{'used':0})
    offer=t.caps_offer
    if (rival!=name or name not in PLAYERS or row.get('pending')
            or row['used']>=MAX_ATTEMPTS or row.get('left')==0 or not offer
            or type(stake) is not int or not 5<=stake<=min(30,offer.own,offer.opponent)
            or offer.opponent>300 or stake!=offer.shown or stake!=offer.target):
        raise Paused('本局对手、瓶盖数量或补打次数有变化，请检查挑战页')
    # Persist the reservation BEFORE sending Start. A timeout, crash, or
    # reconnect cannot give the same opponent a new first-round allowance.
    used=max(row['used'],int(offer.opponent!=30))
    reserve=getattr(t,'reserve_duel',None)
    if reserve is not None:
        reserve()
    _save(t,{name:dict(used=used+1,pending='sent',before=offer.opponent,stake=stake)})
    return True


def _duel(io,view,name,following=''):
    from . import caps_screen
    t=io.t
    if t.challenge_name()!=name:
        if io.join_if_started():
            return '@rescan'
        return 'reselect'
    _equip(t,view,name)
    t.duel_follow=following
    t.caps_pending=lambda rival,stake:_pending(t,name,rival,stake)
    try:
        caps_screen.start(t,name,view.level,allow_wager=True)
    except caps_screen.Empty:
        _balances(t,{name:0})
        return 'empty'
    except caps_screen.DuelLocked:
        return 'locked'
    except Paused as exc:
        if not _state(t).get(name,{}).get('pending') and not getattr(t,'_start_sent',False):
            reason=str(exc)
            if reason.startswith(('对决装备有变化，','对决配装没选好 · ','收藏品没带齐，',
                                  '没看清对决页的瓶盖数量，')):
                # Stay at this table. On Continue re-read the offer, equipment
                # and identity before authorizing any click on Start.
                t.caps_pending=None
                return io._recover_table(_step(view,name,'简单'),reason)
            if io.manual and reason=='桌前对手变了，请先看一下游戏画面' and io.join_if_started():
                return '@rescan'
        raise
    finally:
        t.caps_pending=None
    row=_state(t).get(name,{})
    if row.get('pending')!='sent':
        raise Paused('本局瓶盖记录不完整，请检查挑战页')
    _save(t,{name:{**row,'pending':'started'}})
    if t.caps_enemy_rank in range(1,9):
        t.duel_match['hp']=[1000+600*t.caps_enemy_rank]
    io.message('阶段','对局中 · '+name)
    t.duel_review=records.Review()
    t._confirmed_result=None
    try:
        result=t.finish_battle()
    except BattleTimeout:
        for _ in range(2):
            t.sleep(.45)
            f=shot(t)
            if sense.confirm(t,f) or not (sense.hud(f) or sense.read_map(t,f)):
                raise
        t._battle_reset()
        result='rescan'
    if result not in ('victory','defeat','rescan'):
        raise Paused('本局结果看不清，先不要重复开局')
    # With a confirmed final win and the whole opponent balance at stake,
    # the table is empty. Do not reopen the event menu just to prove it again.
    # A stats-to-HUD transition alone, a partial stake, or a loss needs a read.
    cleared=(result=='victory' and t._confirmed_result==result
             and row['before']==row['stake'])
    settled=dict(used=row['used'],result=result,stake=row['stake'])
    if cleared:
        settled['left']=0
    _save(t,{name:settled})
    t.duel_review.finish(t,name+'/对决',result)
    if result!='rescan':
        io.record_result(result)
    else:
        io.finish_walk_leg()
    io.last_table=name
    io._return(name)
    if not cleared:
        _read_after(io,name)
    return result


def _choices(t,view,locked,missed,losses,last,*,skip=None):
    """Use the lowest unfinished pass. Never chase a loss while another table awaits."""
    rows=_state(t)
    choices={}
    todo=[]
    for name in PLAYERS:
        if name==skip:
            continue
        row=rows.get(name,{})
        used=row.get('used',0)
        if row.get('left')==0 or row.get('pending') or used>=MAX_ATTEMPTS:
            continue
        todo.append(used)
        if losses[name]>=3:
            continue
        if (name,'简单') not in view.done:
            if (name,'简单') not in view.opened:
                continue
            mode='简单'
        elif name in locked:
            if not ROSTER[name].hard or (name,'困难') not in view.opened:
                continue
            mode='困难'
        else:
            mode='对决'
        choices[name]=(used,mode)
    # If an earlier pass is behind a chapter gate, unlock it before a retry.
    # The final challenge never unlocks any additional opponent pages.
    first=min((u for n,(u,_) in choices.items() if missed[n]<3),default=MAX_ATTEMPTS)
    if todo and first>min(todo) and view.level<len(BOSSES):
        gate=BOSSES[view.level-1]
        if (gate,'挑战赛') in view.opened and losses[gate]<3 and missed[gate]<3:
            return {gate:'挑战赛'}
    order=sorted(choices,key=lambda n:(n==last,missed[n],losses[n]))
    return {n:choices[n][1] for n in order if choices[n][0]<=first}


def _reason(t,missed,losses):
    state=_state(t)
    remaining={n for n in ROSTER if state.get(n,{}).get('left')!=0}
    reasons=[]
    for test,hint in (
            (lambda n:state.get(n,{}).get('pending'),'上次开局结果不清楚，先检查这几桌'),
            (lambda n:state.get(n,{}).get('used',0)>=MAX_ATTEMPTS
                and state[n].get('left') is None,'已补打 2 次，余量未核实'),
            (lambda n:state.get(n,{}).get('used',0)>=MAX_ATTEMPTS,'已补打 2 次，仍有瓶盖'),
            (lambda n:missed[n]>=3,'未能走到'),
            (lambda n:losses[n]>=3,'还没打赢解锁关卡')):
        names=[n for n in ROSTER if n in remaining and test(n)]
        if names:
            reasons.append(hint+' · '+'、'.join(names))
            remaining.difference_update(names)
    return '。'.join(reasons) or '还有对手没开放对决，请先查看活动地图'


def _identify(io):
    """Starting on the event map may not have exposed a HUD profile yet."""
    t=io.t
    if not t.duel_profile:
        menu._return_to_world(t)
        for _ in range(5):
            t.sleep(.25)
            shot(t)
            if t.duel_profile:
                break
    if not t.duel_profile:
        raise Paused('看不清角色标识，请回大世界再点继续')
    t._caps_profile=t.duel_profile


def run(io,limit):
    """One pass plus at most two make-up passes, shared across launches."""
    t=io.t
    if (t.config.get('目标路线')!=routes.CAPS or type(limit) is not int
            or not 1<=limit<=routes.WIN_LIMIT):
        raise Paused('收瓶盖路线或对局数不对，请重新选择任务')
    routes.verify()
    played=int(io.enter())
    _identify(io)
    missed=Counter()
    losses=Counter()
    same=exclude=last=None
    view=stash=None
    dirty=True
    while True:
        io.check()
        if t.duel_profile!=t._caps_profile or t.config.get('目标路线')!=routes.CAPS:
            raise Paused('角色或路线已变更，已停止收瓶盖')
        if view is None:
            # Chapter unlocks do not affect balances at previously read tables.
            known=frozenset(remaining(t)) if stash is not None else frozenset()
            view,locked=_scan(io,known)
            # This route may read the other two cards but must not claim or
            # normalize their rewards, including on a mid-event account.
            io._initial_read=False
            if stash is None:
                stash=io.inspect(claim=False)
            dirty=True
        if dirty:
            _progress(io,view,stash)
            dirty=False
        complete=len(completed(t))==len(PLAYERS)
        if complete:
            io.finish_walk_leg()
            if not io.manual or played>=limit:
                io.message('阶段',routes.CAPS+' · 已核实完成和领取')
                return
            if io.wait_table('',join_only=True)=='@rescan':
                played+=1
                view=stash=None
            continue
        choices=_choices(t,view,locked,missed,losses,last)
        recommended=next((n for n in choices if missed[n]<3),None)
        manual=io.manual
        if not choices or (not manual and not recommended):
            raise Unfinished(_reason(t,missed,losses))
        if played>=limit:
            raise Unfinished('达到本次对局预算，仍有目标未确认')
        if manual:
            best=recommended or next(iter(choices))
            io.message('建议对手',best+' · '+choices[best])
            name=same if same in choices else io.wait_table(best,exclude,mode=choices[best])
            if name=='@rescan':
                played+=1
                view=stash=same=exclude=None
                continue
            if not name:
                same=exclude=None
                continue
            if name not in choices:
                io.message('当前桌',name+' · 本桌结束')
                exclude=name
                same=None
                continue
        else:
            name=same if same in choices and missed[same]<3 else recommended
        kind=choices[name]
        duel=kind=='对决'
        step=_step(view,name,'简单' if duel else kind)
        t.duel_follow=''
        io.message('进度',f'收瓶盖 · 本次第 {played+1} 局 · {name} · {kind}')
        try:
            select=io.select_local if manual else io.select
            found=select(step,duel,same==name)
        except MissedTarget:
            missed[name]+=1
            same=None
            continue
        same=None
        if not found:
            if not manual and not io.manual:
                missed[name]+=1
            exclude=None
            continue
        following=''
        if io.manual and kind=='挑战赛' and played+1<limit:
            following=t.duel_follow='核对新等级'
        elif duel and played+1<limit:
            event=getattr(getattr(t,'executor',None),'exit_event',None)
            if io.manual or not getattr(event,'walk_override',False):
                # This hint only opens the map on a win. The next iteration
                # chooses and verifies the target again using the real result.
                others=_choices(t,view,locked,missed,losses,name,skip=name)
                following=next((n for n in others if missed[n]<3),'')
        result=_duel(io,view,name,following) if duel else io.play(step,view.level)
        if result=='reselect':
            if duel and getattr(io,'last_table',None)==name and t.challenge_name()==name:
                same=name
            elif not manual:
                missed[name]+=1
            continue
        missed.pop(name,None)
        if result=='blocked':
            raise Unfinished('配装未核实 · '+name+'，请检查徽记、方块和收藏品')
        if result=='locked':
            locked.add(name)
            if (name,'困难') in view.opened:
                same=name
            else:
                exclude=name
            continue
        dirty=True
        if result!='empty':
            played+=1
        if result=='@rescan' or (not duel and result=='rescan'):
            view=stash=exclude=None
            continue
        if duel:
            last=exclude=name
            continue
        if result=='victory':
            losses.pop(name,None)
            locked.discard(name)
            stash=_credit(stash,view,step)
            if kind=='挑战赛':
                view=None
            else:
                view=view.won(step)
                same=name
        elif result=='defeat':
            losses[name]+=1
            last=exclude=name
        else:
            raise Unfinished('看不清上局结果，请先查看活动地图')
