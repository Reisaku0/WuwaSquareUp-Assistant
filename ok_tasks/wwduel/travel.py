"""Short feedback-controlled moves. A missed cloud frame never authorizes a click."""
from contextlib import ExitStack
from math import ceil
import time
from .marker import locate_marker
from .rivals import match_name
from . import sense as see


class Paused(RuntimeError):
    pass


class NavigationMiss(Paused):
    """Only raised in a stable overworld where re-opening the map is safe."""


def shot(t):
    t.executor.check_enabled()
    f=t.next_frame()
    if (f is None or f.ndim!=3 or f.shape[2] not in (3,4)
            or f.shape[0]<720 or abs(f.shape[1]/f.shape[0]-16/9)>.015):
        raise Paused('请使用 16:9 云游戏画面，最低 1280×720')
    return f


def _miss(t,reason):
    for _ in range(2):
        f=shot(t)
        if not see.hud(f) or see.confirm(t,f) or see.dialogue_icons(f):
            raise Paused(f'{reason}，当前不在可操作的大世界')
        t.sleep(.15)
    raise NavigationMiss(reason)


def turn(t, dx, dy):
    # Alt temporarily gives the cursor to the UI. Recenter it before sending
    # relative camera movements so the pointer never reaches the Chrome edge.
    io=t.executor.interaction
    t.executor.check_enabled()
    try:
        t.send_key_down('alt')
        t.sleep(.18)
        io.move(t.width//2,t.height//2)
        t.sleep(.12)
    finally:
        io.send_key_up('alt')
    t.sleep(.18)
    steps=max(1,ceil(max(abs(dx),abs(dy))/45))
    for i in range(1,steps+1):
        t.executor.check_enabled()
        io.move(round(t.width/2+dx*i/steps),round(t.height/2+dy*i/steps))
    t.sleep(.39)


def walk(t, keys, seconds, jump=False):
    io=t.executor.interaction
    # Install every release before the corresponding press. A cancelled press
    # or one failed release must not prevent releasing the other movement keys.
    with ExitStack() as held:
        for key in keys:
            t.executor.check_enabled()
            held.callback(io.send_key_up,key)
            t.send_key_down(key)
        if jump:
            t.sleep(.12)
            try:
                t.send_key_down('space')
                t.sleep(.1)
            finally:
                io.send_key_up('space')
        t.sleep(seconds)
    t.sleep(.32)


def terminal(t,f):
    return ('终端' in see.text(t,f,(.04,.019,.172,.1))
            and '活动' in see.text(t,f,(.445,.235,.544,.347)))


def converse(t, name, after=False):
    end=time.monotonic()+(65 if after else 35)
    last_skip=0
    world_since=None
    known=False
    while time.monotonic()<end:
        f=shot(t)
        popup=see.confirm(t,f)
        if popup:
            if popup!='skip' or not last_skip or time.monotonic()-last_skip>=5:
                raise Paused('对话中出现非预期确认框，未点击')
            t.click(.655,.629,down_time=.08,after_sleep=1.1)
            last_skip=0
            continue
        if after and (see.hud(f) or terminal(t,f)):
            # The HUD may flash once before the NPC's closing dialogue.
            if world_since is None:
                world_since=time.monotonic()
            if time.monotonic()-world_since>=2.25:
                return
            t.sleep(.34)
            continue
        world_since=None
        if '挑战详情' in see.text(t,f,(.005,.02,.22,.105)):
            return
        if see.dialogue_icons(f):
            speaker=match_name(see.text(t,f,(.30,.706,.70,.808)))
            if speaker and name and speaker!=name:
                raise Paused(f'对话对象是{speaker}，与目标{name}不同')
            if speaker:
                known=True
            if known and time.monotonic()-last_skip>2:
                t.click(.054,.06,down_time=.09,after_sleep=.62)
                last_skip=time.monotonic()
                continue
        t.sleep(.32)
    if after:
        raise Paused('对局结束后尚未回到大世界')
    raise Paused('未进入挑战详情，已停止。可在挑战详情直接重新运行')


def approach(t, name, *, timeout=165):
    """Use only a verified die target or the expected gold name. No blind movement."""
    end=time.monotonic()+timeout
    blank=0
    last_distance=None
    stagnant=lost=seen=0
    best=None
    progress=time.monotonic()
    last_x=last_y=.5
    edge_count=unstuck=0
    while time.monotonic()<end:
        f=shot(t)
        if see.confirm(t,f):
            raise Paused('寻路中出现确认框，未执行移动或交互')
        if not see.hud(f):
            if '挑战详情' in see.text(t,f,(.008,.02,.20,.10)):
                return
            if terminal(t,f):
                t.send_key('esc',after_sleep=.8)
                continue
            blank+=1
            if blank>36:
                raise Paused('未检测到大世界画面，未发送移动键')
            t.sleep(.4)
            continue
        blank=0
        marker=locate_marker(f)
        if see.near_target(t,f,name,marker):
            t.sleep(.15)
            fresh=shot(t)
            if not see.confirm(t,fresh) and see.near_target(t,fresh,name,locate_marker(fresh)):
                t.info_set('阶段',f'与{name}交互')
                t.executor.check_enabled()
                t.send_key('f',down_time=.12,after_sleep=.58)
                return converse(t,name)
            continue
        if marker is None:
            lost+=1
            # Near the top or bottom of the screen the game hides the metres
            # label. Only tilt the camera until we see the confirmed die again.
            if seen and lost in (2,5) and (last_y<.34 or last_y>.63):
                pitch=-245 if last_y<.34 else 215
                turn(t,round((last_x-.5)*t.width*.60),round(pitch*t.height/1080))
                continue
            tag=see.npc(t,f,name)
            if tag is not None and (name or seen):
                x,y=tag
                t.info_set('阶段',f'已找到{name} · 靠近桌旁')
                if abs(x-.5)>.106:
                    turn(t,int((x-.5)*t.width*.81),0)
                else:
                    walk(t,'w',.29 if y<.40 else .17)
            elif seen and lost<=2 and abs(last_x-.5)<.085 and last_distance is not None and last_distance<=12:
                walk(t,'w',.18)
            else:
                t.sleep(.35)
            if lost>=12:
                _miss(t,f'{name} 的追踪标记已消失，未识别到挑战键')
            continue
        seen+=1
        lost=0
        distance=see.metres(t,f,marker)
        x,y=marker.x/t.width,marker.y/t.height
        last_x,last_y=x,y
        dx=x-.5
        t.info_set('追踪',f'{name} · '+(f'{distance} 米' if distance is not None else '校正方向'))
        t.log_debug(f'跟随骰子 {x:.3f} {y:.3f} edge={marker.edge} d={distance}')
        if distance is not None:
            if best is None or distance < best-1:
                best=distance
                progress=time.monotonic()
                unstuck=0
            stagnant=stagnant+1 if last_distance is not None and distance>=last_distance-1 else 0
            last_distance=distance
        elapsed=time.monotonic()-progress
        if seen>7 and elapsed>32:
            _miss(t,f'{name} 可能位于不同高度或被障碍物挡住，已松开移动键')
        # OK-WW's MainQuestTask escalates a stall at 5/9/13/17 seconds.
        # Use that order with short cloud-safe key presses. Do not follow the
        # unrelated gold story marker or run through a disappearing target.
        if (stagnant>=2 and last_distance is not None and last_distance>3
                and abs(dx)<.205 and unstuck<4 and elapsed>=(5,9,13,17)[unstuck]):
            unstuck+=1
            t.info_set('阶段',f'绕过障碍 · {name} · {unstuck}/4')
            if unstuck==1:
                walk(t,'w',.55,jump=True)
            elif unstuck in (2,3):
                walk(t,'sa' if unstuck==2 else 'sd',.65)
            elif last_distance>16:
                walk(t,('w','lshift'),1.65,jump=True)
            else:
                walk(t,'s',.55,jump=True)
            continue
        if marker.edge:
            edge_count+=1
            if edge_count>11:
                _miss(t,'目标在视野外，无法安全靠近')
            pitch=275 if y>.60 else -135 if y<.32 else 0
            if abs(dx)>.078:
                yaw=(1 if dx>0 else -1)*(650 if abs(dx)>.20 else 385)
            else:
                yaw=round(dx*1920*.86)
            turn(t,round(yaw*t.width/1920),round(pitch*t.height/1080))
            if abs(dx)<.062 and edge_count>=3:
                f2=shot(t)
                again=locate_marker(f2)
                if again and again.edge and see.hud(f2) and abs(again.x/t.width-.5)<.062:
                    walk(t,'w',.40,jump=True)
            continue
        edge_count=0
        if abs(dx)>.06 or y<.175 or y>.81:
            tilt=-220 if y<.175 else 220 if y>.81 else 0
            turn(t,int(dx*t.width*.86),round(tilt*t.height/1080))
            continue
        jump=distance is not None and distance>25 and y>.55
        secs=.60 if distance is None else min(1.55,max(.15,(distance-3)/10))
        walk(t,'w',secs,jump=jump)
    _miss(t,f'前往{name}超时')
