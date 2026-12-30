"""Activity entry, checked map selections, and free fast travel."""
import time

from . import sense as see
from .rivals import ROSTER, PAGES
from .plan import entry, route
from .travel import Paused, shot, terminal, approach, converse
from .records import trace


def button(t, f, area, label):
    hits=[b for b in see.boxes(t,f,area) if see.clean(b.name)==label]
    return hits[0] if len(hits)==1 else None


def _check_popup(t,f):
    if see.confirm(t,f):
        raise Paused('进入地图时检测到确认框，未操作')


def _event_button(t,f,label):
    if see.title(label):
        return button(t,f,(.68,.80,.96,.913),'寻找对手')
    return None


def _open(t, want_map):
    end=time.monotonic()+33
    last_open=0.
    opens=actions=scrolls=back=0
    awaiting_map=False
    while time.monotonic()<end and actions<10:
        f=shot(t)
        _check_popup(t,f)
        view=see.read_map(t,f)
        if view:
            if want_map:
                return view,f
            if back>=2:
                raise Paused('未能从对手地图返回方块对决活动页')
            t.send_key('esc',after_sleep=.85)
            actions+=1
            back+=1
            continue
        if see.hud(f):
            if opens<3 and time.monotonic()-last_open>3:
                t.send_key('f1',down_time=.1,after_sleep=1.3)
                last_open=time.monotonic()
                opens+=1
            else:
                t.sleep(.38)
            continue
        label=see.text(t,f,(.008,.02,.28,.099))
        if '终端' in label and terminal(t,f):
            t.click(.496,.196,down_time=.09,after_sleep=1.2)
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
        if not target:
            listing=any(k in label for k in ('推荐活动','限时活动','常驻活动','活动一览'))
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
            awaiting_map=see.clean(target.name)=='寻找对手'
            actions+=1
            t.click(*target.center(),down_time=.09,after_sleep=1.25)
        else:
            t.sleep(.45)
    raise Paused('未找到活动入口。可从大世界、方块对决活动页或寻找对手地图启动')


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
    t.send_key('esc',after_sleep=.75)
    for _ in range(16):
        f=shot(t)
        _check_popup(t,f)
        if (see.hud(f) or see.read_map(t,f) or terminal(t,f)
                or _event_button(t,f,see.text(t,f,(.008,.02,.28,.099)))):
            return
        if see.dialogue_icons(f):
            converse(t,name,after=True)
            continue
        t.sleep(.4)
    raise Paused('离开挑战详情后未能核实当前画面')


class _MapUnreadable(Paused):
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
    for sample in range(4):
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


def snapshot(t):
    """Return all 64 states. A missed page never turns into a completed task."""
    states={k:'unknown' for r in ROSTER.values() for k in _slots(r)}
    view,f=open_map(t)
    levels=[]
    # Visit the current page first so six changes are sufficient, even on resume.
    for page in (view.page,*(i for i in PAGES if i!=view.page)):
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
        t.info_set(f'地图 {page}', '、'.join(view.read))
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


def _target(t,name,kind,allow_repeat):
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
                raise Paused(f'{name}的{kind}难度标记不稳定，未前往')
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
        raise Paused(f'未能核实{name}的{kind}难度标记，未前往')
    t.info_set('对手',f'{name} · {kind}')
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


def travel(t, name, f):
    go=button(t,f,(.68,.87,.98,.966),'前往')
    if not go:
        raise Paused(f'{name} 的前往按钮不可用')
    t.click(*go.center(),down_time=.09,after_sleep=.94)
    end=time.monotonic()+65
    clicks=0
    while time.monotonic()<end:
        f=shot(t)
        popup=see.confirm(t,f)
        if popup=='travel':
            if clicks>=2:
                raise Paused('快速旅行未生效，未继续确认')
            clicks+=1
            t.click(.655,.629,down_time=.09,after_sleep=1.55)
        elif popup:
            raise Paused('出现非传送确认，未点击')
        elif see.hud(f):
            t.sleep(.48)
            t.info_set('阶段',f'寻找{name}')
            approach(t,name)
            return
        else:
            t.sleep(.5)
    raise Paused('传送超时或未进入大世界')
