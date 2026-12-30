"""Short feedback-controlled moves. A missed cloud frame never authorizes a click."""
from math import ceil
import time
from .marker import locate_marker
from .rivals import match_name
from . import sense as see


class Paused(RuntimeError):
    pass


def shot(t):
    f=t.next_frame()
    if f is None or f.shape[0]<720 or abs(f.shape[1]/f.shape[0]-16/9)>.015:
        raise Paused('请使用 16:9 云游戏画面，最低 1280×720')
    return f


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
    pressed=[]
    try:
        for key in keys:
            pressed.append(key)
            t.send_key_down(key)
        if jump:
            t.sleep(.12)
            t.send_key('space',down_time=.1)
        t.sleep(seconds)
    finally:
        for key in reversed(pressed):
            io.send_key_up(key)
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
        if last_skip and time.monotonic()-last_skip<5 and see.confirm(t,f)=='skip':
            t.click(.655,.629,down_time=.08,after_sleep=1.1)
            last_skip=0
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
    edge_count=detours=0
    sprint_at=0.
    while time.monotonic()<end:
        f=shot(t)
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
        if see.prompt(t,f):
            t.sleep(.15)
            if see.prompt(t,shot(t)):
                t.info_set('阶段',f'与{name or "骰手"}交互')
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
                raise Paused(f'{name} 的追踪标记已消失，未识别到挑战键')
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
            stagnant=stagnant+1 if last_distance is not None and distance>=last_distance-1 else 0
            last_distance=distance
        if seen>7 and time.monotonic()-progress>32:
            raise Paused(f'{name} 可能位于不同高度或被障碍物挡住，已松开移动键')
        # During a climb the camera swings around and repeatedly puts the
        # target on the bottom edge. A sustained sprint clears overhangs where
        # an ordinary jump drops back to exactly the same distance.
        if (last_distance and last_distance>16 and abs(dx)<.205
                and time.monotonic()-progress>5 and time.monotonic()>sprint_at
                and (stagnant>=2 or (stagnant and marker.edge and y>.63))):
            t.info_set('阶段',f'攀越障碍 · {name}')
            walk(t,('w','lshift'),1.65)
            sprint_at=time.monotonic()+5.5
            continue
        if marker.edge:
            edge_count+=1
            if edge_count>11:
                raise Paused('目标在视野外，无法安全靠近')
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
        if stagnant>=5:
            detours+=1
            walk(t,'wa' if detours%2 else 'wd',.58,jump=True)
            stagnant=2
            continue
        jump=stagnant>=2 or (distance and distance>25 and y>.55)
        secs=.60 if distance is None else min(1.55,max(.15,(distance-3)/10))
        walk(t,'w',secs,jump=jump)
    raise Paused(f'前往{name}超时')
