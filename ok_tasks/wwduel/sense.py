"""Screen reads for the Simplified Chinese 16:9 game. All coordinates are ratios."""
import re
from dataclasses import dataclass
import numpy as np
import cv2
from .rivals import PAGES, match_name, clean

def boxes(t, f, area, **kw):
    if f is None:
        return []
    return t.ocr(*area, frame=f, threshold=.52, **kw)

def text(t, f, area, **kw):
    return clean(''.join(b.name for b in boxes(t, f, area, **kw)))

def crop(f, area):
    h,w = f.shape[:2]
    x,y,a,b = area
    return f[round(y*h):round(b*h),round(x*w):round(a*w),:3]

def hud(f):
    """Gold player arrow in the minimap and white hotkeys, also visible in flight."""
    if f is None:
        return False
    roi = crop(f, (.048,.082,.086,.144))
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    gold = cv2.inRange(hsv,(17,95,178),(37,255,255))
    if np.mean(gold>0) < .038:
        return False
    keys = crop(f, (.745,.916,.971,.964))
    return np.mean(keys.min(axis=2)>185) > .021

def metres(t, f, mark):
    if not mark or mark.edge:
        return None
    h,w = f.shape[:2]
    x,y = mark.x/w,mark.y/h
    s = text(t,f,(x-.032,y+.014,x+.032,y+.049),target_height=1560)
    m = re.search(r'(\d{1,4})[米mM]', s)
    return int(m.group(1)) if m else None

def npc(t,f,goal):
    """Yellow label above the character or table, never the minimap or quest list."""
    out=[]
    for box in boxes(t,f,(.18,.065,.828,.702),target_height=1080):
        label=clean(box.name)
        if not ((goal and match_name(label)==goal) or '命运博弈' in label):
            continue
        x,y=box.center()
        patch=f[max(0,box.y-2):box.y+box.height+2, max(0,box.x-2):box.x+box.width+2,:3]
        b,g,r=cv2.split(patch.astype('int16'))
        if np.mean((r>146)&(r-b>35)&(g>b+16))>.04:
            out.append((x/f.shape[1],y/f.shape[0]))
    return min(out,key=lambda p:abs(p[0]-.5)) if out else None

def prompt(t,f):
    """Require the actual F challenge line rather than any nearby character."""
    if not hud(f):
        return False
    labels=boxes(t,f,(.663,.382,.869,.645),target_height=1440)
    for box in labels:
        if clean(box.name) not in ('挑战','发起挑战','方块对决','命运博弈','开始挑战'):
            continue
        x,y=box.center()
        if not .676 < x/f.shape[1] < .801:
            continue
        ypos=y/f.shape[0]
        key=crop(f,(.631,ypos-.017,.652,ypos+.017))
        if np.mean(key.min(axis=2)>190)>.27:
            return True
    return False

def _white(f, area):
    return float(np.mean(crop(f,area).min(axis=2)>195))

def session_ended(t,f):
    if min(f.shape[:2])<360 or _white(f,(.32,.428,.68,.54))<.73:
        return False
    message = text(t,f,(.27,.395,.74,.56))
    return any(w in message for w in ('别处登录','其他设备登录','异地登录','账号已登出','连接已断开','时长不足','时长已用完'))


def dialogue_icons(f):
    return all(_white(f,(x-.014,.033,x+.014,.082))>.155 for x in (.836,.886,.936))

def confirm(t,f):
    panel=crop(f,(.32,.424,.68,.527))
    if float(np.mean(panel.min(axis=2)>190))<.6:
        return ''
    body=text(t,f,(.25,.397,.755,.549))
    if not re.search('确[认定]',text(t,f,(.555,.57,.767,.693))):
        return ''
    if '快速旅行' in body and ('追踪目标' in body or '位置更接近' in body or '附近信标' in body):
        return 'travel'
    if '剧情' in body and '跳过' in body:
        return 'skip'
    return 'blocked'

def title(line):
    return '命运博弈' in line or '方块对决' in line

def active_page(f):
    bright=[_white(f,(.054,y-.023,.081,y+.023)) for y in (.283+.089*i for i in range(7))]
    i=int(np.argmax(bright))
    return i+1 if bright[i]>.48 and sum(v>.38 for v in bright)==1 else 0

def row_center(i):
    return .2827+.0822*i

def stamp(f,row,slot=0):
    """Read the dot beneath a row name. A lock contains a white padlock, a win is green."""
    x=.1553+.0212*slot
    y=row_center(row)+.0141
    b,g,r=cv2.split(crop(f,(x-.0058,y-.0103,x+.0058,y+.0103)).astype('int16'))
    if np.mean((g>81)&(g>r+29)&(b>r+16))>.19:
        return 'done'
    # A selected row has a white background. A lock also has a dark centre.
    if np.mean(np.minimum(np.minimum(b,g),r)>208)>.10 and np.mean(np.maximum(np.maximum(b,g),r)<135)>.17:
        return 'locked'
    return 'open'

@dataclass
class MapView:
    page: int
    read: dict
    detail: str
    level: int

def read_map(t,f):
    p=active_page(f)
    if not p:
        return None
    labels=boxes(t,f,(.138,.241,.274,.882),target_height=1250)
    by_row={}
    for box in labels:
        cy=box.center()[1]/f.shape[0]
        n=round((cy-.268)/.0822)
        if 0<=n<len(PAGES[p]) and abs(cy-(row_center(n)-.014))<.027:
            by_row.setdefault(n,[]).append(box)
    matched={}
    for n,items in by_row.items():
        v=match_name(''.join(b.name for b in sorted(items,key=lambda b:b.x)))
        if v and v==PAGES[p][n].name:
            matched[v]=n
    if len(matched)<2:
        return None
    rank=text(t,f,(.115,.096,.272,.163))
    m=re.search('命运等级([1-8])',rank)
    if not m and not title(text(t,f,(.008,.02,.266,.097))) and len(matched)<3:
        return None
    name=match_name(text(t,f,(.681,.14,.971,.195)))
    return MapView(p,matched,name,int(m.group(1)) if m else 0)
