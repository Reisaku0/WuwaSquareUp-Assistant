"""Activity entry, checked map selections, and free fast travel."""
import time

from . import sense as see
from .rivals import ROSTER, PAGES, route
from .travel import Paused, shot, terminal, approach


def button(t, f, area, label):
    return next((b for b in see.boxes(t,f,area) if see.clean(b.name)==label), None)


def open_map(t):
    end = time.monotonic()+33
    last_open = 0.
    opens = 0
    actions = 0
    while time.monotonic()<end and actions<9:
        f = shot(t)
        view = see.read_map(t,f)
        if view:
            return view, f
        if see.hud(f):
            if opens<3 and time.monotonic()-last_open>3:
                t.send_key('f1',down_time=.1,after_sleep=1.3)
                last_open = time.monotonic()
                opens += 1
                continue
            t.sleep(.38)
            continue
        label = see.text(t,f,(.008,.02,.28,.099))
        target = None
        if '终端' in label and terminal(t,f):
            t.click(.496,.196,down_time=.09,after_sleep=1.2)
            last_open = time.monotonic()
            opens += 1
            actions += 1
            continue
        if see.title(label):
            target = button(t,f,(.68,.80,.96,.913),'寻找对手')
        elif '推荐活动' in label or '限时活动' in label or '活动一览' in label:
            if see.title(see.text(t,f,(.71,.105,.998,.195))):
                target = button(t,f,(.73,.85,.99,.969),'前往')
            else:
                target = next((b for b in see.boxes(t,f,(.075,.114,.217,.944),target_height=1440)
                               if see.title(see.clean(b.name))),None)
                if not target and actions<3:
                    t.executor.interaction.scroll(int(t.width*.149),int(t.height*.43),5)
                    actions += 1
                    t.sleep(.62)
                    continue
        if target:
            actions += 1
            t.click(*target.center(),down_time=.09,after_sleep=1.25)
        else:
            t.sleep(.45)
    raise Paused('未找到活动入口。可从大世界、方块对决活动页或寻找对手地图启动')


def read_page(t, old, page, selected=''):
    if page != old.page:
        t.click(.067,.283+.089*(page-1),down_time=.08,after_sleep=.78)
    elif selected and selected != old.detail:
        t.click(.192,see.row_center(ROSTER[selected].row),down_time=.09,after_sleep=.75)
    for i in range(5):
        f = shot(t)
        if see.active_page(f)==page:
            m = see.read_map(t,f)
            if m and (not selected or m.detail==selected):
                return m, f
        t.sleep(.35)
    raise Paused(f'未能核对第 {page} 页{selected}，已停止选择')


def scan(t):
    view, f = open_map(t)
    names = set()
    for page in PAGES:
        view, f = read_page(t,view,page)
        names.update(view.read)
        t.info_set(f'地图 {page}', '、'.join(view.read))
    t.info_set('地图识别',f'{len(names)} / {len(ROSTER)}')
    if len(names)!=len(ROSTER):
        t.info_set('待复核','、'.join(n for n in ROSTER if n not in names))


def choose(t, specific, difficulty, finished):
    m, f = open_map(t)
    seen = {}
    level = m.level
    if specific:
        rival = ROSTER[specific]
        choices = [(specific, rival.normal if rival.main or difficulty=='自动' else difficulty)]
    else:
        choices = route()
    for name,mode in choices:
        if (name,mode) in finished:
            continue
        rival = ROSTER[name]
        if mode=='困难' and not rival.hard:
            raise Paused(f'{name} 没有困难难度')
        if not specific and level:
            if rival.main and rival.level > level+1:
                continue
            # Enemy level is not an unlock condition. Both early hard clears
            # award key dice and are deliberately attempted once level 4 is reached.
            hard_at = 4 if name in ('米米','威吉老妈') else rival.hard
            if mode=='困难' and level<hard_at:
                continue
            if not rival.main and level<rival.level:
                continue
        if rival.page not in seen:
            m, f = read_page(t,m,rival.page)
            seen[m.page] = (m,f)
            t.info_set('地图',f'第 {m.page} 页 · ' + '、'.join(m.read))
        page, screenshot = seen[rival.page]
        state = see.stamp(screenshot,rival.row,int(mode=='困难'))
        if state=='locked':
            if specific:
                raise Paused(f'{name} 的{mode}尚未解锁')
            continue
        if state=='done' and not specific:
            continue
        if m.page != page.page:
            m, f = read_page(t,m,page.page)
        if name not in m.read and not specific:
            t.log_info(f'第 {page.page} 页未识别到{name}，本轮跳过')
            continue
        m, f = read_page(t,m,rival.page,name)
        # Re-read independently. A moving pointer or stale tab is insufficient.
        m, f = read_page(t,m,rival.page,name)
        if not specific and see.stamp(f,rival.row,int(mode=='困难'))=='done':
            continue
        t.info_set('对手',f'{name} · {mode}')
        return name, mode, f
    return None


def travel(t, name, f):
    go = button(t,f,(.68,.87,.98,.966),'前往')
    if not go:
        raise Paused(f'{name} 的前往按钮不可用')
    t.click(*go.center(),down_time=.09,after_sleep=.94)
    end = time.monotonic()+65
    clicks = 0
    while time.monotonic()<end:
        f = shot(t)
        popup = see.confirm(t,f)
        if popup=='travel':
            if clicks>=2:
                raise Paused('快速旅行未生效，未重复确认')
            clicks += 1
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
