"""Activity entry, checked map selections, and free fast travel."""
import time

from . import sense as see
from .rivals import ROSTER, PAGES
from .plan import entry, route
from .travel import (Paused, shot, terminal, approach, converse, activity_icon, restore_focus,
                     station_dialogue, manual_walk, _walk_check)
from .cube.engine.models import BattlePhase
from .records import trace


class Occupied(Paused):
    """The named opponent is blocked by a local quest, not by a missing button."""


class _TransferMiss(Paused):
    """Failure to open or use a destination, never an unknown confirmation."""


PREREQUISITE='先做完任务「方块对决·命运博弈」'


def check_lesson(t,f,label):
    if see.unfinished_lesson(t,f,label):
        t.sleep(.22)
        fresh=shot(t)
        _check_popup(t,fresh)
        if see.unfinished_lesson(t,fresh,see.text(t,fresh,(.008,.02,.28,.099))):
            raise Paused(PREREQUISITE)


class MapCheck:
    """Carry one scan's progress through automatic retries, never through a settlement."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.deadline=None
        self.known=set()
        self.place=''

    def check(self,place='',values=None):
        now=time.monotonic()
        if self.deadline is not None and now>=self.deadline:
            raise Paused('核对进度已 3 分钟无进展 · '+self.place)
        if place:
            self.place=place
            if self.deadline is None:
                self.deadline=now+180
        if values:
            new={key for key,state in values.items() if state!='unknown'}-self.known
            if new:
                self.known.update(new)
                self.deadline=now+180


def button(t, f, area, label):
    hits=[b for b in see.boxes(t,f,area) if see.clean(b.name)==label]
    return hits[0] if len(hits)==1 else None


def _check_popup(t,f):
    if see.confirm(t,f):
        raise Paused('进入地图时检测到确认框，未操作')
    watch=getattr(t,'_reading_map',None)
    if watch:
        watch.check()


_BEACONS=('中枢信标','小型信标')
_MAP_FOOTER=(.637,.859,.926,.975)
_BEACON_TITLE=(.671,.012,.922,.112)
_BEACON_LOCATION=(.67,.116,.989,.182)
_TRAVEL_BUTTON=(.672,.872,.988,.974)


def _beacon_rows(t,f,hub=None):
    """Overlap picker only. Do not strip punctuation or guess a partial name."""
    h,w=f.shape[:2]
    # The picker can open at the right edge, far from the clicked hub.
    # Both selection and safe dismissal require another aligned entry.
    rows=see.boxes(t,f,(.035,.132,.965,.87),target_height=1296)
    beacons=[b for b in rows if b.name.strip() in _BEACONS]
    aligned=[]
    for b in beacons:
        x,y=b.center()
        for other in rows:
            u,v=other.center()
            if (abs(u-x)<.105*w and .028*h<abs(v-y)<.13*h
                    and (other in beacons or see.match_name(other.name))):
                aligned.append(b)
                break
    return aligned


def _world_map(t,f):
    """World map, beacon panel or an overlapping marker picker."""
    footer=see.text(t,f,_MAP_FOOTER)
    if '切换地图' in footer:
        return True
    title=see.text(t,f,_BEACON_TITLE) in _BEACONS
    travel='快速旅行' in footer or button(t,f,_TRAVEL_BUTTON,'快速旅行')
    if title or travel:
        if title and travel:
            return True
        location=see.text(t,f,_BEACON_LOCATION)
        return any(x in location for x in ('水牛岩','战争遗址','卡文迪什公馆'))
    return bool(_beacon_rows(t,f))


def _map_blocked(t,f):
    """Never back out through a modal, a conversation or an active match."""
    from .wardrobe import has_dialog
    if see.confirm(t,f) or see.session_ended(t,f):
        return True
    if has_dialog(f):
        body=see.text(t,f,(.235,.35,.765,.69))
        if any(k in body for k in ('确认','确定','付费','购买','充值','支付','库币','消耗','时长')):
            return True
    if see.dialogue_icons(f):
        # A fully open water-buffalo beacon has a solid white title bar
        # under all three dialogue-icon probes.
        if not (see._white(f,(.872,.033,.902,.082))>.75
                and see.text(t,f,_BEACON_TITLE) in _BEACONS
                and button(t,f,_TRAVEL_BUTTON,'快速旅行')):
            return True
    return t._battle_phase(joining=True)!=BattlePhase.OUT_OF_BATTLE


def _back(t,f):
    """Return whether Escape was sent, so a lagging frame cannot trigger it again."""
    if see.close_icon(f):
        t.executor.check_enabled()
        t.click(.942,.06,down_time=.11,after_sleep=1.02)
        return False
    t.send_key('esc',down_time=.13,after_sleep=.94)
    return True


def _event_button(t,f,label):
    if see.title(label):
        return button(t,f,(.68,.80,.96,.913),'寻找对手')
    return None


def _daily_card(t,f):
    """Only the already-owned card's daily login overlay, never the store."""
    def daily(frame):
        caption=see.text(t,frame,(.32,.855,.68,.936),target_height=1440)
        return ('领取今日月相观测卡奖励' in caption
                and not see.confirm(t,frame) and not see.hud(frame))
    if not daily(f):
        return False
    t.sleep(.25)
    if not daily(shot(t)):
        return False
    t.info_set('阶段','登录 · 领取今日月相观测卡奖励')
    t.click(.5,.89,down_time=.1,after_sleep=1.5)
    for _ in range(10):
        reward=shot(t)
        if see.hud(reward) or see.confirm(t,reward):
            break
        hint=see.text(t,reward,(.27,.71,.73,.985))
        if '点击空白' in hint or '点击任意' in hint:
            t.click(.5,.89,down_time=.1,after_sleep=.88)
            break
        t.sleep(.32)
    return True


def _open(t, want_map):
    end=time.monotonic()+33
    loading=getattr(t.executor,'launch_deadline',0)
    if loading:
        t.executor.launch_deadline=0
    last_open=0.
    opens=actions=scrolls=back=0
    escaped_map=None
    daily_checked=False
    awaiting_map=False
    last_list_action=None
    attempts=0
    reopened=False
    left_map=False
    while time.monotonic()<end and actions<10:
        f=shot(t)
        # A reconnect can restore an old confirmation. Only the active
        # travel step owns its destination and may act on that prompt.
        _check_popup(t,f)
        if not actions and not opens and time.monotonic()<loading:
            end=time.monotonic()+33
        view=see.read_map(t,f)
        if view:
            if want_map:
                return view,f
            if escaped_map==bool(view.detail):
                t.sleep(.32)
                continue
            if back>=2:
                raise Paused('未能从对手地图返回方块对决活动页')
            if _back(t,f):
                escaped_map=bool(view.detail)
            actions+=1
            back+=1
            continue
        if see.hud(f):
            last_list_action=None
            # A cold reconnect can show a loading screen during enter().
            # Check the first playable frame before opening the event.
            if not actions and not opens and want_map and getattr(t,'_guard_entry',False):
                t._guard_entry=False
                if getattr(t.executor,'feature_set',None) and not see.prompt(t,f):
                    from .travel import _QuestMotion
                    motion=_QuestMotion(t)
                    if motion.obstructed(f):
                        motion.clear_path('活动进度核对')
                        end=time.monotonic()+33
                        continue
            # On cold launch the first scan may have started on a loading
            # screen. Record the table only on the first real world frame.
            if not actions and not opens:
                t._entry_table=see.table_name(t,f)
            if opens>=4 and time.monotonic()-last_open>3:
                raise _TransferMiss('大世界中 F1 和终端均未响应')
            if opens<4 and time.monotonic()-last_open>3:
                if opens==2:
                    t.info_set('阶段','活动快捷键未响应 · 重新聚焦后按 F1')
                    restore_focus(t)
                    f=shot(t)
                    if not see.hud(f) or see.confirm(t,f):
                        continue
                if opens==3:
                    # Cloud focus can swallow F1 while the world interaction
                    # prompt is present. Fall back to the verified terminal.
                    t.sleep(.24)
                    fresh=shot(t)
                    if (not see.hud(fresh) or see.confirm(t,fresh)
                            or see.dialogue_icons(fresh) or see.read_map(t,fresh)):
                        continue
                    t.info_set('阶段','快捷键未响应，从终端打开活动')
                    t.send_key('esc',down_time=.12,after_sleep=1.32)
                else:
                    t.send_key('f1',down_time=.1,after_sleep=1.3)
                last_open=time.monotonic()
                opens+=1
            else:
                t.sleep(.38)
            continue
        label=see.text(t,f,(.008,.02,.28,.099))
        check_lesson(t,f,label)
        if label=='任务' and getattr(t,'_reading_map',None):
            t._reading_map.check('停在任务页，未进入对手地图')
        if not left_map and not actions and not opens and _world_map(t,f):
            if manual_walk(t):
                raise Paused('手动跑图中，请先退出大地图再继续')
            t.info_set('阶段','退出大地图 · 返回大世界核对对手')
            _return_to_world(t)
            left_map=True
            end=time.monotonic()+33
            continue
        if (want_map and not actions and not opens and getattr(t,'_guard_entry',False)
                and station_dialogue(t,f)):
            t.info_set('阶段','加油站 · 接续救援后的对话')
            converse(t,'兰德里',after=True)
            end=time.monotonic()+33
            continue
        if not daily_checked and not (actions or opens) and _daily_card(t,f):
            daily_checked=True
            end=time.monotonic()+33
            continue
        icon=activity_icon(t,f) if '终端' in label else None
        if icon:
            t.click(*icon,down_time=.09,after_sleep=1.2)
            last_open=time.monotonic()
            actions+=1
            continue
        target=_event_button(t,f,label)
        if target and not want_map:
            return None,f
        if (awaiting_map and not target and getattr(t,'duel_trace',None)
                and '命运等级' in see.text(t,f,(.115,.096,.272,.163))):
            # Diagnostics can capture a missed tab highlight, never authorize selection.
            trace(t,'frame',scene='map',image=f)
            awaiting_map=False
        listing=any(k in label for k in ('推荐活动','限时活动','常驻活动','活动一览'))
        if not target:
            heading=see.text(t,f,(.71,.105,.998,.195))
            # In the event list, a narrow left title can be clipped by the HUD.
            # An exact two-part heading and the rank label are independent cues.
            if (listing and see.title(heading)) or (
                    '方块对决' in heading and '命运博弈' in heading
                    and '命运等级' in see.text(t,f,(.75,.65,.99,.75))):
                target=button(t,f,(.73,.85,.99,.969),'前往')
            elif listing:
                target=next((b for b in see.boxes(t,f,(.075,.114,.217,.944),target_height=1440)
                             if see.title(see.clean(b.name))),None)
                if not target and scrolls<4:
                    t.executor.check_enabled()
                    t.executor.interaction.scroll(int(t.width*.149),int(t.height*.43),5)
                    scrolls+=1
                    actions+=1
                    t.sleep(.62)
                    continue
        if target:
            caption=see.clean(target.name)
            awaiting_map=caption=='寻找对手'
            # A stream resumed with the menu open can accept F1 but ignore
            # mouse input. Verify the next screen, not just the OCR hit.
            if not awaiting_map and listing:
                step='前往' if caption=='前往' else '选择活动'
                attempts=attempts+1 if step==last_list_action else 0
                last_list_action=step
                if attempts>=2:
                    if reopened:
                        raise _TransferMiss('重开活动列表后点击仍未响应')
                    t.info_set('阶段','活动列表未响应 · 重新聚焦并打开活动')
                    refocus=getattr(t.executor.interaction,'restore_game_input',None)
                    if refocus:
                        refocus()
                    current=shot(t)
                    _check_popup(t,current)
                    if label!=see.text(t,current,(.008,.02,.28,.099)) or see.hud(current):
                        continue
                    t.send_key('esc',down_time=.13,after_sleep=1.15)
                    reopened=True
                    last_list_action=None
                    actions+=1
                    continue
                if attempts:
                    # Force a fresh move inside the same verified label.
                    x,y=target.center()
                    t.click(x+min(12,target.width//4),y,down_time=.16,after_sleep=1.55)
                    actions+=1
                    continue
            else:
                last_list_action=None
            actions+=1
            t.click(*target.center(),down_time=.09,after_sleep=1.25)
        else:
            t.sleep(.45)
    raise _TransferMiss('未找到活动入口。可从大世界、方块对决活动页或寻找对手地图启动')


def open_event(t):
    """Return a recognised event home frame, including when starting on the map."""
    return _open(t,False)[1]


def open_map(t):
    return _open(t,True)


def leave_detail(t):
    """Leave only a positively identified, idle duel page. Never dismiss a modal."""
    name=t.challenge_name()
    f=shot(t)
    _check_popup(t,f)
    if (name not in ROSTER or '挑战详情' not in see.text(t,f,(.008,.02,.20,.10))
            or not button(t,f,(.38,.86,.62,.965),'开始挑战')
            or t.challenge_name()!=name):
        raise Paused('未核实当前挑战详情，未退出')
    escaped=_back(t,f)
    for attempt in range(16):
        f=shot(t)
        _check_popup(t,f)
        if (see.hud(f) or see.read_map(t,f) or terminal(t,f)
                or _event_button(t,f,see.text(t,f,(.008,.02,.28,.099)))):
            return
        if see.dialogue_icons(f):
            converse(t,name,after=True)
            continue
        if (not escaped and attempt in (2,6) and '挑战详情' in see.text(t,f,(.008,.02,.20,.10))
                and button(t,f,(.38,.86,.62,.965),'开始挑战') and t.challenge_name()==name):
            # A first visit to an already cleared table can show a one-time
            # wager tutorial. Never touch its slider, confirmation or start.
            t.send_key('esc',down_time=.14,after_sleep=.96)
            escaped=True
            continue
        t.sleep(.4)
    raise Paused('离开挑战详情后未能核实当前画面')


class _MapUnreadable(_TransferMiss):
    pass


def read_page(t, old, page, selected=''):
    if page not in PAGES or (selected and ROSTER[selected].page!=page):
        raise ValueError('对手与地图分页不符')
    if page!=old.page:
        t.click(.067,.283+.089*(page-1),down_time=.08,after_sleep=.78)
    elif selected and selected!=old.detail:
        if selected not in old.read:
            raise _MapUnreadable(f'未读到第 {page} 页的{selected}，未点击')
        t.click(.192,see.row_center(ROSTER[selected].row),down_time=.09,after_sleep=.75)
    for _ in range(5):
        f=shot(t)
        _check_popup(t,f)
        m=see.read_map(t,f)
        if m and m.page==page and (not selected or (m.detail==selected and selected in m.read)):
            return m,f
        t.sleep(.35)
    raise _MapUnreadable(f'未能核对第 {page} 页{selected}，已停止选择')


def _slots(rival):
    yield rival.name,rival.normal
    if rival.hard:
        yield rival.name,'困难'


def _stable(t, view, frame, selected=''):
    """Two consecutive recognitions per badge. No vote from an unidentified row."""
    page=view.page
    rivals=(ROSTER[selected],) if selected else PAGES[page]
    keys=[k for rival in rivals for k in _slots(rival)]
    accepted=dict.fromkeys(keys,'unknown')
    previous={}
    levels=[]
    observed={}
    conflict=set()
    # Let a missed icon settle on this tab, without rescanning six good tabs.
    for sample in range(4 if selected else 6):
        if sample:
            t.sleep(.2)
            frame=shot(t)
            _check_popup(t,frame)
            view=see.read_map(t,frame)
        if not view or view.page!=page or (selected and view.detail!=selected):
            previous={}
            continue
        if view.level:
            levels.append(view.level)
        current={}
        for key in keys:
            name,mode=key
            row=ROSTER[name].row
            if view.read.get(name)!=row:
                continue
            state=see.stamp(frame,row,int(mode=='困难'))
            if state=='unknown':
                continue
            current[key]=state
            if observed.setdefault(key,state)!=state:
                conflict.add(key)
            if previous.get(key)==state:
                accepted[key]=state
        previous=current
        if all(s!='unknown' for s in accepted.values()):
            break
    if not view or view.page!=page or (selected and view.detail!=selected):
        raise _MapUnreadable('对手地图分页或选中对象不稳定')
    for k in conflict:
        accepted[k]='unknown'
    for r in rivals:
        easy,hard=(r.name,'简单'),(r.name,'困难')
        if r.hard and accepted[hard]=='done' and accepted[easy] in ('locked','open'):
            accepted[easy]=accepted[hard]='unknown'
    if selected:
        # The last frame, not an earlier stable sample, will supply the travel button.
        for k in keys:
            if previous.get(k)!=accepted[k]:
                accepted[k]='unknown'
    return view,frame,levels,accepted


def snapshot(t, *, opening=False, watch=None):
    """Unvisited slots stay unknown. Explicit progress checks always scan all tabs."""
    # Only check the deadline while reading a map. A reconnect may first
    # return to combat, an active match or a confirmation owned by the player.
    t._reading_map=watch or MapCheck()
    try:
        result=_snapshot(t,opening,t._reading_map)
        t._reading_map.check()
        return result
    finally:
        t._reading_map=None


def _snapshot(t,opening,watch):
    watch.check('未进入寻找对手地图')
    states={k:'unknown' for r in ROSTER.values() for k in _slots(r)}
    view,f=open_map(t)
    forecast=(opening and getattr(t,'_caps_scan',None) is None
              and getattr(t,'config',{}).get('目标路线') in ('拿满奖励','全部收集')
              and getattr(t,'duel_profile',''))
    if forecast:
        from . import caps
        t._caps_forecast=set(caps.completed(t))
    levels=[]
    first=1 if opening and view.level==1 else view.page
    for page in (first,*(i for i in PAGES if i!=first)):
        watch.check(f'对手地图第 {page} 页')
        t.info_set('阶段',f'核对各页对手及难度 · 第 {page} 页')
        try:
            if page!=view.page:
                view,f=read_page(t,view,page)
            view,f,observations,values=_stable(t,view,f)
        except _MapUnreadable as e:
            t.log_info(str(e))
            # No blind paging when the current tab cannot be verified.
            break
        trace(t,'frame',scene='map',image=f)
        levels.extend(observations)
        states.update(values)
        watch.check(values=values)
        t.info_set(f'地图 {page}', '、'.join(view.read))
        if getattr(t,'_caps_scan',None) is not None:
            from . import caps
            view,f=caps.scan_page(t,view,f,values)
        elif forecast:
            view,f=caps.forecast_page(t,view,f,values)
        # All routes start at the first gate. A win changes rank, so the
        # scheduler will require a fresh map before it can use any other tab.
        if (opening and page==1 and len(levels)>=2 and set(levels)=={1}
                and 'done' not in states.values()):
            gate=PAGES[1][-1]
            t.duel_level=1
            state=values[gate.name,gate.normal]
            t.info_set('地图识别',f'命运等级 1 · {gate.name}挑战赛'+
                       ('已核实' if state=='open' else '待复核'))
            return 1,states
    if len(set(levels))>1:
        # Do not mix observations from different progress snapshots.
        t.log_info('扫描期间命运等级读数冲突，整次结果待复核')
        levels=[]
        states=dict.fromkeys(states,'unknown')
    t.duel_level=levels[0] if len(levels)>=2 else 0
    missed=[n for (n,k),s in states.items() if s=='unknown']
    t.info_set('地图识别',f'{len(states)-len(missed)} / {len(states)} 档')
    t.info_set('待复核','、'.join(dict.fromkeys(missed)) or '无')
    return t.duel_level,states


def scan(t):
    return snapshot(t)


def _target(t,name,kind,allow_repeat,*,announce=True):
    r=ROSTER.get(name)
    if r is None or (name,kind) not in _slots(r):
        raise Paused('未找到对应的对手和难度')
    m,f=open_map(t)
    if m.page!=r.page:
        m,f=read_page(t,m,r.page)
    if name not in m.read:
        m,f=read_page(t,m,r.page)
    # A locked row may not accept selection at all. Corroborate its stamp before
    # deciding to skip, just as for a completed target.
    if m.read.get(name)==r.row and m.detail!=name:
        prior=see.stamp(f,r.row,int(kind=='困难'))
        if prior=='locked' or (prior=='done' and not allow_repeat):
            m,f,levels,values=_stable(t,m,f)
            if len(set(levels))>1 or values[name,kind]!=prior:
                raise _TransferMiss(f'{name}的{kind}难度标记不稳定，未前往')
            return None
    m,f=read_page(t,m,r.page,name)
    m,f,levels,values=_stable(t,m,f,name)
    if len(set(levels))>1:
        raise Paused('选择对手期间命运等级变化，未前往')
    if len(levels)>=2:
        t.duel_level=levels[0]
    state=values[name,kind]
    if state=='locked' or (state=='done' and not allow_repeat):
        return None
    if state not in ('open','done'):
        raise _TransferMiss(f'未能核实{name}的{kind}难度标记，未前往')
    if announce:
        label='对决' if allow_repeat and kind=='简单' and getattr(t,'config',{}).get('目标路线')=='收瓶盖' else kind
        t.info_set('对手',f'{name} · {label}')
    return f


def select(t,name,kind,*,allow_repeat=False):
    """Select one planned target. The scheduler owns retransfers and retry limits."""
    frame=_target(t,name,kind,allow_repeat)
    if frame is None:
        return False
    travel(t,name,frame)
    if t.challenge_name()!=name:
        raise Paused(f'无法复核挑战详情中的{name}，未开局')
    return True


def choose(t, specific, difficulty, finished):
    """Compatibility interface for manual and legacy first-clear tasks."""
    if specific:
        r=ROSTER[specific]
        kind=r.normal if r.main or difficulty=='自动' else difficulty
        f=_target(t,specific,kind,True)
        if f is None:
            raise Paused(f'{specific} 的{kind}尚未解锁')
        return specific,kind,f
    level,states=snapshot(t)
    for name,kind in route():
        if (name,kind) in finished:
            continue
        if states[name,kind]=='done':
            finished.add((name,kind))
            if kind=='困难':
                finished.add((name,'简单'))
        elif states[name,kind]=='open' and (not level or level>=entry(name,kind)['rank']):
            f=_target(t,name,kind,False)
            if f is not None:
                return name,kind,f
    if any(key not in finished for key in route()):
        raise Paused('有未核实或未解锁的首胜目标，未判定完成')
    return None


def _return_panel(t,f,*,stopping=False):
    """Only panels that can be left safely after inspecting event progress."""
    if see.hud(f):
        return False
    if _map_blocked(t,f):
        if stopping:
            raise Paused('发现弹窗、对话或对局，未退出当前页面')
        return False
    label=see.text(t,f,(.006,.016,.29,.107))
    view=see.read_map(t,f)
    if view:
        return 'detail' if view.detail else 'opponents'
    if _event_button(t,f,label):
        return 'event'
    if terminal(t,f):
        return 'terminal'
    if any(k in label for k in ('推荐活动','限时活动','常驻活动','活动一览')):
        return 'events'
    if not manual_walk(t) and _world_map(t,f):
        if see.text(t,f,_BEACON_TITLE) in _BEACONS:
            return 'beacon'
        return 'picker' if _beacon_rows(t,f) else 'world-map'


def _on_return_path(t,f):
    return bool(_return_panel(t,f))


def _return_to_world(t):
    """Closing the next-opponent map can load the previous world again."""
    end=time.monotonic()+30
    backs=0
    previous=None
    while time.monotonic()<end:
        f=shot(t)
        _check_popup(t,f)
        if see.hud(f):
            # The HUD can flash for a frame during the transition to the terminal.
            t.sleep(.3)
            f=shot(t)
            _check_popup(t,f)
            if see.hud(f):
                return f
        panel=_return_panel(t,f,stopping=True)
        if panel and panel!=previous:
            if backs>=5:
                break
            # A slow stream may still be painting the page we just left.
            # Never press Esc twice on it, nor on a transient between layers.
            t.sleep(.16)
            if _return_panel(t,shot(t),stopping=True)!=panel:
                continue
            previous=panel
            backs+=1
            t.executor.check_enabled()
            _walk_check(t)
            t.send_key('esc',down_time=.13,after_sleep=1.1)
        else:
            t.sleep(.5)
    raise Paused('无法安全返回大世界，请先退出当前页面再继续')


def _resume_nearby(t,name):
    here=_return_to_world(t)
    from .cavern import outside_bar
    outside_bar(t,here,name)
    t.info_set('阶段',f'当前位置更近 · 就近寻找{name}')
    approach(t,name,timeout=95)
    return True


def _occupied(t,name,f,*,rescue=True):
    area=(.73,.885,.994,.986)
    note=see.text(t,f,area,target_height=1440)
    if '任务占用' not in note:
        return False
    t.sleep(.32)
    second=shot(t)
    m=see.read_map(t,second)
    again=see.text(t,second,area,target_height=1440)
    if not m or m.detail!=name or '任务占用' not in again:
        return False
    if rescue and name=='沉默的男人' and '打劫劫持' in note and '打劫劫持' in again:
        from . import station
        if station.rescue(t,_return_to_world(t)):
            return True
    raise Occupied(f'{name} · {note}')


def check_ambush(t):
    """Verify a lost station marker locally, before the scheduler leaves."""
    name='沉默的男人'
    t.info_set('阶段','加油站 · 追踪中断，原地核对救援任务')
    f=_target(t,name,'简单',False)
    if f is not None and not button(t,f,(.68,.87,.98,.966),'前往') and _occupied(t,name,f):
        return True
    _return_to_world(t)
    return False


def _manual_tab(t,name,kind,f):
    """The map may restore the last tab, including a wager tab on cleared rows."""
    if kind=='挑战赛':
        return f
    if kind=='对决':
        from . import caps_screen
        detail,f=caps_screen.select_detail(t,name,f)
        if detail.locked or not detail.remaining:
            raise _TransferMiss(f'{name}的对决未解锁、已完成或剩余瓶盖不清楚')
        return f
    if kind not in ('简单','困难'):
        raise ValueError('未知地图难度')
    # Require the printed difficulty and the bright backing of a selected tab.
    clicked=False
    for _ in range(5):
        _check_popup(t,f)
        view=see.read_map(t,f)
        if view and view.detail==name and view.read.get(name)==ROSTER[name].row:
            hits=[b for b in see.boxes(t,f,(.665,.178,.995,.249),target_height=1620)
                  if see.clean(b.name)==kind]
            if len(hits)==1:
                x,y=hits[0].center()
                u,v=x/f.shape[1],y/f.shape[0]
                if abs(v-.217)<.015 and .696<u<.89:
                    if see._white(f,(u-.022,v-.014,u+.022,v+.014))>.38:
                        return f
                    if not clicked:
                        t.executor.check_enabled()
                        t.click(x,y,down_time=.1,after_sleep=.43)
                        clicked=True
        t.sleep(.2)
        f=shot(t)
    raise _TransferMiss(f'{name}的{kind}标签未核实')


def send_nearby(t,name,kind,*,repeat=False):
    """Send once, never move, fight, or resolve a quest on behalf of a walker."""
    t._guard_entry=False
    try:
        wager=kind=='对决'
        f=_target(t,name,'简单' if wager else kind,wager or repeat,announce=False)
        if f is None:
            raise _TransferMiss(f'{name}的{kind}当前无需前往')
        f=_manual_tab(t,name,kind,f)
        _transfer(t,name,f,manual=True)
        return True
    except (_TransferMiss,Occupied) as error:
        t.info_set('阶段',f'{error} · 请自行前往')
        _return_to_world(t)
        return False


def travel(t, name, f):
    here=_transfer(t,name,f,manual=False)
    if here is not None:
        t.info_set('阶段',f'寻找{name}')
        from .cavern import outside_bar
        outside_bar(t,here,name)
        approach(t,name,from_beacon=True)


def _transfer(t,name,f,*,manual):
    go=button(t,f,(.68,.87,.98,.966),'前往')
    if not go:
        if _occupied(t,name,f,rescue=not manual):
            return
        raise _TransferMiss(f'{name} 的前往按钮不可用')
    t.executor.check_enabled()
    t.click(*go.center(),down_time=.13,after_sleep=.94)
    end=time.monotonic()+65
    recheck=time.monotonic()+1.6
    arrived=None
    retries=0
    clicks=0
    near_clicks=0
    while time.monotonic()<end:
        f=shot(t)
        popup=see.confirm(t,f)
        if not see.hud(f):
            arrived=None
        if popup=='travel':
            # Regular travel and "already closer" can appear in succession.
            # Only an unchanged dialog counts towards that dialog's limit.
            closer='位置更接近' in see.text(t,f,(.25,.397,.755,.549))
            if manual and (closer or clicks>=3):
                # Even a normally forced beacon route belongs to the player.
                # Recheck the text and cancel button on the same fresh frame.
                fresh=shot(t)
                if see.confirm(t,fresh)!='travel':
                    continue
                if closer and '位置更接近' not in see.text(t,fresh,(.25,.397,.755,.549)):
                    continue
                cancel=button(t,fresh,(.24,.58,.45,.69),'取消')
                if not cancel:
                    raise Paused('快速旅行取消按钮未核实')
                t.executor.check_enabled()
                t.click(*cancel.center(),down_time=.11,after_sleep=1.1)
                if not closer:
                    raise _TransferMiss('快速旅行未生效')
                return _return_to_world(t)
            if (near_clicks if closer else clicks)>=3:
                raise Paused('快速旅行未生效，未继续确认')
            if closer:
                near_clicks+=1
            else:
                clicks+=1
            if (closer and near_clicks==1 and getattr(t,'_local_target',None)!=name
                    and not getattr(t,'_walk_attempts',{}).get(name)
                    and getattr(t,'_failed_climb',None)!=name
                    and name not in ('塞维尼','安布罗司','芙蕾雅','威吉老爹')):
                cancel=button(t,f,(.24,.58,.45,.69),'取消')
                if cancel:
                    t._local_target=name
                    t.click(*cancel.center(),down_time=.09,after_sleep=1.1)
                    retry=shot(t)
                    if (see.confirm(t,retry)=='travel'
                            and '位置更接近' in see.text(t,retry,(.25,.397,.755,.549))):
                        same=button(t,retry,(.24,.58,.45,.69),'取消')
                        if same:
                            t.click(*same.center(),down_time=.14,after_sleep=1.2)
                    _resume_nearby(t,name)
                    return
            attempt=near_clicks if closer else clicks
            if attempt==1:
                see.once(t,f)
            fresh=shot(t)
            if see.confirm(t,fresh)!='travel' or closer!=('位置更接近' in see.text(t,fresh,(.25,.397,.755,.549))):
                continue
            area=(.555,.57,.767,.693)
            confirm=button(t,fresh,area,'确认') or button(t,fresh,area,'确定')
            if not confirm:
                raise Paused('快速旅行确认按钮未核实')
            if closer and attempt==1:
                t.info_set('阶段',f'{name} · 已核实二次传送提示，使用信标路线')
            t.executor.check_enabled()
            t.click(*confirm.center(),down_time=.16,after_sleep=1.7)
        elif popup:
            raise Paused('出现非传送确认，未点击')
        elif see.hud(f):
            if arrived is None:
                arrived=time.monotonic()
            # The previous world's HUD may flash before the loading screen.
            # Let the destination marker arrive before issuing movement.
            from .marker import locate_marker
            if time.monotonic()-arrived<.52:
                t.sleep(.26)
                continue
            if time.monotonic()-arrived<3.5 and not locate_marker(f) and not see.prompt(t,f):
                from src.task.quest_combat import enemy_bar_x
                if enemy_bar_x(f) is None:
                    t.sleep(.26)
                    continue
            return f
        elif not (clicks or near_clicks) and retries<2 and time.monotonic()>=recheck:
            # A dropped cloud click can leave the selected map unchanged.
            # Never repeat a confirmation or click through a loading screen.
            again=button(t,f,(.68,.87,.98,.966),'前往')
            if again:
                fresh=shot(t)
                view=see.read_map(t,fresh)
                same=button(t,fresh,(.68,.87,.98,.966),'前往')
                if view and view.detail==name and same and not see.confirm(t,fresh):
                    if manual:
                        raise _TransferMiss(f'{name}的前往未生效')
                    retries+=1
                    t.info_set('阶段',f'已核实仍在{name}地图 · 重试前往 {retries}/2')
                    t.click(*same.center(),down_time=.16,after_sleep=1.25)
            recheck=time.monotonic()+2.8
        else:
            t.sleep(.5)
    raise _TransferMiss('传送超时或未进入大世界')
