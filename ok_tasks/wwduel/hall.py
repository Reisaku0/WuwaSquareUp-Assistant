"""Indoor approach to the ground-floor tables and the upper viewing boxes."""
from math import atan2, dist, pi, remainder
import re

from . import sense
from .marker import locate_marker
from .travel import shot, turn, walk, Paused

TABLES={'乔瓦娜':(12013,-2941,-565),'米耶尔':(12030,-2940,-570),
        '贝拉克':(12013,-2933,-570),'曼弗雷德':(12022,-2943,-570),
        '塔希娅':(12032,-2927,-570)}
ROOM=tuple(TABLES)


def at_table(t,f,name):
    """Disambiguate overlapping nameplates only at an observed table location."""
    if name not in TABLES:
        return False
    pos=_point(t,f)
    return bool(pos and dist(pos,TABLES[name])<=2.5)


def _point(t,f):
    # Only accept the gaming hall, its stairs and the entrance court.
    # The coordinate commas and minus signs can merge into the carpet.
    if not sense.hud(f):
        return None
    reader=getattr(t.executor,'reader',None)
    if reader:
        result=reader.ocr(sense.crop(f,(.018,.973,.128,.998)),det=False,cls=False)
        if result and result[0]:
            raw,confidence=result[0][0]
            nums=re.sub(r'[^0-9]','',raw)
            if confidence>=.82 and re.fullmatch(r'1[12]\d{3}29\d\d5[67]\d2?',nums):
                xyz=(int(nums[:5]),-int(nums[5:9]),-int(nums[9:12]))
                if _inside(xyz):
                    return xyz
    xyz=sense.coordinates(t,f)
    if xyz and _inside(xyz):
        return xyz


def _inside(xyz):
    x,y,z=xyz
    return 11965<=x<=12085 and -2982<=y<=-2913 and -578<=z<=-560


def _path(pos,name):
    x,y,z=pos
    way=[]
    if y<=-2950 or (x<12010 and y<=-2936 and z<-569):
        # The straight line from the dartboard ends in a flower bed.
        # Walk along the front instead, turning in at the wide red stairs.
        if x>=12046:
            if y>-2963:
                way.append((x,-2966))
            elif x>=12063:
                way.append((12056,-2967))
            way.append((12036,-2965))
        if x<12010:
            if y>-2954:
                way.append((x,-2958))
            way.append((12005,-2958))
        way.extend(((12021,-2956),(12023,-2946)))
        x,y,z=12023,-2946,-570
    if name=='乔瓦娜':
        if z<=-568:
            if y< -2923:
                if x>=12027:
                    way.extend(((12030,y),(12030,-2924)))
                elif x<12018:
                    way.append((12019,y))
                way.append((12020,-2923))
            way.extend(((12022,-2918),(12010,-2918)))
        if z<=-568 or y>=-2925:
            way.append((12012,-2923))
        if z<=-568 or y>=-2933:
            way.append((12012,-2932))
        way.append((12013,-2941))
    elif name in ('米耶尔','塔希娅'):
        if x<12022:
            way.append((12019,-2946))
        if x<12028:
            way.append((12028,-2945))
        if name=='塔希娅' and y< -2931:
            if y< -2943:
                way.append((12030,-2941))
            way.append((12030,-2928))
    elif name=='曼弗雷德':
        if x>=12027:
            way.extend(((12030,-2944),(12023,-2945)))
        elif x<12018 or y>-2937:
            way.append((12019,-2941))
        way.append((12022,-2943))
    return way


def guide(t,name,f,*,local=False):
    if name not in ROOM:
        return
    pos=_point(t,f)
    if pos is None:
        t.sleep(.38)
        f=shot(t)
        pos=_point(t,f)
    if pos is None:
        return
    inside=12009<=pos[0]<=12037 and -2948<=pos[1]<=-2916 and -571<=pos[2]<=-569
    upper=name=='乔瓦娜' and 12009<=pos[0]<=12017 and -2946<=pos[1]<=-2916 and -566<=pos[2]<=-564
    if local and not (inside or upper):
        return
    if not local and not locate_marker(f):
        # The tracking die can vanish immediately after the dartboard teleport.
        # Require two consistent coordinate reads at a known start point.
        starts=((11976,-2959,-574),(12074,-2970,-565))
        if not (inside or upper) and all(dist(pos,beacon)>6 for beacon in starts):
            return
        t.sleep(.22)
        again=_point(t,shot(t))
        if not again or dist(again,pos)>1.6:
            return
    # Do not walk all the way back to the aisle after crossing a seat.
    way=[] if local and dist(pos,TABLES[name])<=8 else _path(pos,name)
    if local and (not way or way[-1]!=TABLES[name][:2]):
        way.append(TABLES[name][:2])
    if not way:
        return
    t.info_set('阶段',f'{name} · 绕过吧台走西侧楼梯' if name=='乔瓦娜'
               else f'{name} · 沿大厅通道靠近牌桌')
    keys=('w','wd','d','sd','s','sa','a','wa')
    bearing=None
    previous=None
    last_key=stalls=0
    resets=0
    anomalies=0
    for _ in range(36):
        f=shot(t)
        if not sense.hud(f) or sense.confirm(t,f):
            raise Paused('大厅画面已切换，停止移动')
        pos=_point(t,f)
        if pos is None:
            t.sleep(.3)
            f=shot(t)
            pos=_point(t,f)
            if not sense.hud(f) or sense.confirm(t,f):
                return
            if pos is None:
                if resets>=4:
                    return
                # Change the background under the translucent coordinates.
                turn(t,0,(-1 if resets%2 else 1)*150)
                resets+=1
                continue
        xy=pos[:2]
        if previous and dist(previous,xy)>16:
            # A single wrong digit can move the readout to another block.
            if anomalies>=2:
                return
            anomalies+=1
            t.sleep(.3)
            continue
        if name in TABLES and dist(pos,TABLES[name])<=2.5 and sense.prompt(t,f):
            return True
        while way and dist(way[0],xy)<=(3.1 if way[0][1]<=-2955 else 1.85):
            way.pop(0)
        if not way:
            return bool(name in TABLES and dist(pos,TABLES[name])<=2.5)
        if previous:
            moved=dist(previous,xy)
            stalls=stalls+1 if moved<1.2 else 0
            if stalls>=3:
                return
            if moved>=1.7:
                real=atan2(xy[1]-previous[1],xy[0]-previous[0])-last_key*pi/4
                if bearing is None or moved>=4 or abs(remainder(real-bearing,2*pi))<.63:
                    bearing=real
        target=way[0]
        desired=atan2(target[1]-xy[1],target[0]-xy[0])
        key=round((desired-bearing)*4/pi)%8 if bearing is not None else (0,4,2)[stalls]
        seconds=min(1.8 if bearing is not None else .6,max(.31,dist(target,xy)/4.95))
        previous,last_key=xy,key
        t.info_set('大厅',f'{pos} → {target} · {keys[key]}')
        near_seat=(name=='乔瓦娜' and abs(pos[2]-TABLES[name][2])<=1 and dist(pos,TABLES[name])<=5)
        hop=stalls==1 and (pos[2]<-567 or xy[1]<=-2956 or near_seat)
        walk(t,keys[key],min(seconds,.18) if hop and near_seat else seconds,jump=hop)

