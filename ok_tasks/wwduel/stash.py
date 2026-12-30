"""Offline-testable Collector's Stash reader. All buttons require two matching reads."""

from dataclasses import dataclass
import re
from unicodedata import normalize

import cv2
import numpy as np

from . import sense
from .travel import Paused, shot


@dataclass(frozen=True)
class Snapshot:
    wins: int | None = None
    wins_exact: bool = False
    points: int | None = None
    level: int | None = None
    badges: frozenset[int] | None = None
    dice: int | None = None
    curios: int | None = None
    paid: bool | None = None
    all_tasks: bool | None = None
    confirmed_badges: frozenset[int] = frozenset()
    last_page_clear: bool = False
    claim_receipt: bool = False


_TABS = ('命运历程', '命运收集', '命运挑战')
_CORES = {'深岩': 2, '灵药': 3, '聚响': 4, '共舞': 5, '热焰': 6, '不夜': 7}
_ENTRY = ('收集者秘藏', '收集者的秘藏', '秘藏')
_BATCH = ('一键领取', '全部领取', '领取全部', '一键领取奖励')
_BLOCK = re.compile(r'购买|充值|支付|兑换|消耗|花费|押注|下注|补购|开通|续费|付费|订阅|解锁高级|使用瓶盖|需[要用]?\d+瓶盖|退出游戏|取消|是否|确定要|确认要')
_OK = ('已全部领取', '奖励已全部领取', '全部奖励已领取', '所有奖励已领取', '全部已领取')
_NOTICE = ('获得奖励', '获得物品', '领取成功', '奖励领取成功', '恭喜获得')
_CLOSE = ('点击空白处关闭', '点击空白处继续', '点击任意位置继续', '点击空白区域关闭', '点击任意位置关闭')
# The three columns on the tasks page may change order. Read the exact objective.
_GOALS = (
    ('wins', r'累计胜利(3|60)次'),
    ('rank', r'命运等级达到([2-7])'),
    ('opponents', r'累计击败(5|15|25)个?对手'),
    ('dice', r'累计收集(25|35|45)[个枚颗]?方块'),
    ('curios', r'累计收集(15|30)[个件]?收藏品'),
)


@dataclass(frozen=True)
class _Word:
    text: str
    x: float
    y: float
    confidence: float = 1.

    @property
    def name(self):
        return sense.clean(self.text)


def _words(task, frame, area=(.005, .01, .995, .975)):
    h, w = frame.shape[:2]
    result = []
    for b in sense.boxes(task, frame, area, target_height=1440):
        x, y = b.center()
        text = re.sub(r'\s+', '', normalize('NFKC', b.name))
        result.append(_Word(text, x / w, y / h, float(getattr(b, 'confidence', 1.) or 0.)))
    return tuple(sorted(result, key=lambda v: (v.y, v.x)))


def _one(words, labels, area=(0, 0, 1, 1)):
    x, y, a, b = area
    matches = [v for v in words if x <= v.x <= a and y <= v.y <= b and v.name in labels
               and v.confidence >= .76]
    return matches[0] if len(matches) == 1 else None


def _page(words):
    tabs = {w.name for w in words if w.name in _TABS and .12 <= w.x <= .97 and .07 <= w.y <= .19}
    title = any(w.name in _ENTRY and w.x < .32 and w.y < .11 for w in words)
    if len(tabs) >= 2 and (len(tabs) == 3 or title or
            any(_goal(w.name) for w in words if .16 < w.x < .69 and .17 < w.y < .89)):
        page = 'tasks'
    elif (any('命运点数' in w.name and .30 < w.y < .54 for w in words) and
          (title or any(w.name in ('伊甸臻选', '命运赠礼') and w.x < .28 for w in words))):
        page = 'prizes'
    elif (any(sense.title(w.name) and w.y < .12 and w.x < .37 for w in words)
          and _one(words, ('寻找对手',), (.66, .77, .99, .96))):
        page = 'event'
    elif (any(sense.title(w.name) and w.x > .70 and .07 < w.y < .21 for w in words)
          and _one(words, _ENTRY[:2], (.21, .81, .46, .95))
          and (_one(words, ('命运赠礼',), (.17, .75, .45, .93))
               or _one(words, ('奖励预览',), (.76, .66, .99, .85)))):
        page = 'listing'
    else:
        return ''
    if page in ('tasks', 'prizes') and _one(words, _NOTICE, (.20, .06, .80, .55)):
        return 'receipt'
    return page


def current_page(task, frame):
    """Do not treat an unrelated reward popup as belonging to this activity."""
    return frame is not None and _page(_words(task, frame)) in ('tasks', 'prizes', 'receipt')


def _goal(text):
    if '曼弗雷德' in text and '击败' in text:
        found = [num for name, num in _CORES.items() if name + '徽记' in text]
        return ('badge', found[0]) if len(found) == 1 else None
    for kind, pattern in _GOALS:
        value = re.search(pattern, text)
        if value:
            return kind, int(value[1])
    return None


def _row_data(words):
    """A row's progress usually sits just below its objective, not on the same line."""
    rows = [(w, g) for w in words if .14 <= w.x <= .68 and .175 <= w.y <= .89
            and (g := _goal(w.name))]
    facts = {}
    for j, (w, (kind, num)) in enumerate(rows):
        end = min(w.y + .078, rows[j+1][0].y - .018 if j+1 < len(rows) else .89)
        row = [v for v in words if w.y-.022 <= v.y <= end and .14 < v.x < .938]
        ratios = {(int(d), int(n)) for v in row for n,d in re.findall(
            r'(?<!\d)(\d{1,3})/(\d{1,3})(?!\d)', v.text) if int(n) <= int(d)}
        fractions = dict(ratios)
        if len(fractions) < len(ratios):
            continue
        complete = any(v.name in ('已完成', '已领取', '已达成') for v in row)
        pending = any(v.name in ('进行中', '未完成') for v in row)
        target = 1 if kind == 'badge' else num
        if (complete and pending) or (kind != 'wins' and (
                (complete and fractions.get(target,target) < target) or (pending and fractions.get(target) == target))):
            continue
        if kind == 'wins':
            if 60 in fractions:
                facts['wins'] = (fractions[60], True)
            elif 20 in fractions:
                sets = fractions[20]
                # An unclaimed 3/3 can overlap the last group. Use only a lower bound.
                rem = fractions.get(3)
                exact = sets < 20 and rem in (0, 1, 2)
                facts['wins'] = (3 * sets + (rem if exact else 0), exact)
            elif 3 in fractions:
                facts['wins'] = (fractions[3], False)
        elif kind == 'badge':
            value = fractions.get(1)
            if value is None and complete:
                value = 1
            if value is None and pending:
                value = 0
            if value is not None:
                facts['badge', num] = value
        elif num in fractions or complete:
            facts[kind, num] = fractions.get(num, num)
    return facts


def _summary(facts):
    def count(kind):
        return max((v for k,v in facts.items() if isinstance(k, tuple) and k[0] == kind), default=None)
    wins, exact = facts.get('wins', (None, False))
    observed = {k[1]: v for k,v in facts.items() if isinstance(k, tuple) and k[0] == 'badge'}
    done = frozenset(i for i,v in observed.items() if v)
    badges = done if len(observed) == 6 else None
    dice, curios = count('dice'), count('curios')
    complete = None
    if (wins is not None and wins >= 60 and len(done) == 6 and (dice or 0) >= 45
            and (curios or 0) >= 30 and (count('rank') or 0) >= 7 and (count('opponents') or 0) >= 25):
        complete = True
    elif (0 in observed.values() or (exact and wins < 60)
          or any(key in facts and facts[key] < key[1] for key in
                 [('rank',7), ('opponents',25), ('dice',45), ('curios',30)])):
        complete = False
    return dict(wins=wins, wins_exact=exact, badges=badges, confirmed_badges=done,
                dice=dice, curios=curios, all_tasks=complete)


def _progress(words):
    """Return the level and credited points. A 1000/1000 bar alone is ambiguous."""
    for w in words:
        m = re.search(r'还需(\d{1,4})命运点数可升至(\d{1,2})级', w.name)
        if m and 1 <= int(m[2]) <= 30 and 0 < int(m[1]) <= 1000:
            return int(m[2])-1, 1000*int(m[2])-int(m[1])
    levels, increments = set(), set()
    for w in words:
        if not (.12 <= w.x <= .68 and .30 <= w.y <= .54):
            continue
        m = re.search(r'(?:lv[.]?|秘藏等级)(\d{1,2})(?!\d)', w.text, re.I)
        if m and int(m[1]) <= 30:
            levels.add(int(m[1]))
        m = re.fullmatch(r'(\d{1,4})/1000', w.text)
        if m and int(m[1]) <= 1000:
            increments.add(int(m[1]))
    level = next(iter(levels)) if len(levels) == 1 else None
    inc = next(iter(increments)) if len(increments) == 1 else None
    points = 30000 if level == 30 else (1000*level+inc if level is not None and inc is not None and inc < 1000 else None)
    return level, points


@dataclass
class _View:
    frame: np.ndarray
    words: tuple
    page: str
    previous: np.ndarray | None = None


def _read(task, frame=None, after_claim=False):
    frame = shot(task) if frame is None else frame
    words = _words(task, frame)
    page = _page(words)
    notice = _one(words, _NOTICE, (.20, .06, .80, .55))
    if after_claim and notice and _one(words, _CLOSE, (.16, .55, .84, .98)):
        page = 'receipt'
    if (sense.confirm(task, frame) or any(_BLOCK.search(w.name) for w in words)
            or any(w.name in ('确定', '确认', '继续') for w in words)):
        raise Paused('秘藏出现确认、交易或其他未知提示，未点击')
    if any(w.name == '等级提升' and .25 < w.x < .75 for w in words):
        page = 'animation'
    return _View(frame, words, page)


def _steady(task, pages, *, frame=None, after_claim=False):
    """React only to labels that persist at the same coordinates on two observations."""
    prev = None
    for _ in range(7):
        v = _read(task, frame, after_claim)
        frame = None
        if v.page in pages and prev and prev.page == v.page:
            stable = tuple(w for w in v.words if any(a.text == w.text and abs(w.x-a.x) < .015
                           and (a.confidence >= .76 or w.confidence < .76)
                           and abs(w.y-a.y) < .012 for a in prev.words))
            if _page(stable) == v.page or (v.page == 'receipt' and after_claim
                    and _one(stable, _NOTICE, (.20, .06, .80, .55))):
                return _View(v.frame, stable, v.page, prev.frame)
        prev = v
        task.sleep(.24)
    raise Paused('秘藏页变化或文字无法复核，已保留进度')


def _tap(task, word):
    task.executor.check_enabled()
    task.click(round(word.x * task.width), round(word.y * task.height),
               down_time=.09, after_sleep=.65)


def _close_receipt(task, view):
    close = _one(view.words, _CLOSE, (.16, .55, .84, .98))
    if not close or not _one(view.words, _NOTICE, (.20, .06, .80, .55)):
        raise Paused('未核实免费奖励回执，未操作弹窗')
    _tap(task, close)
    return _steady(task, ('tasks', 'prizes'))


def _icons(frame):
    # Both sidebar icons must be present in the same column. Resolve their
    # centre inside the known rail, including the narrow letterbox variation.
    centers = []
    for y in (.16, .285):
        region = sense.crop(frame, (.080, y-.035, .145, y+.035))
        bright = region.min(axis=2) > 172
        if not .052 < np.mean(bright) < .32:
            return None
        rows, cols = np.where(bright)
        height, width = bright.shape
        if not (.40 < np.ptp(np.percentile(rows, (2,98)))/height < .95
                and .19 < np.ptp(np.percentile(cols, (2,98)))/width < .56
                and .25 < np.mean(rows)/height < .73
                and rows.size < .94*(np.ptp(rows)+1)*(np.ptp(cols)+1)):
            return None
        centers.append(.080 + .065 * np.mean(cols)/width)
    return float(np.mean(centers)) if abs(centers[0]-centers[1]) <= .010 else None


def _sidebar(task, view, target):
    if target == view.page:
        return view
    if {target, view.page} != {'tasks', 'prizes'}:
        raise Paused('不在秘藏内页，未切换标签')
    label = ('任务','秘藏任务') if target == 'tasks' else ('奖励','秘藏奖励')
    tab = _one(view.words, label, (.045,.08,.16,.37))
    if not tab:
        center = _icons(view.frame)
        before = _icons(view.previous) if view.previous is not None else None
        if center is None or before is None or abs(center-before) > .006:
            raise Paused('秘藏侧栏标记不明，未切换标签')
        tab = _Word('', center, .285 if target == 'tasks' else .16)
    _tap(task, tab)
    return _steady(task, (target,))


def _scroll(task, page, count):
    task.executor.check_enabled()
    task.executor.interaction.scroll(int(task.width*.54),
                                     int(task.height*(.56 if page=='tasks' else .69)), count)
    task.sleep(.56)
    return _steady(task, (page,))


def _claim_button(view):
    word = _one(view.words, _BATCH, (.15,.76,.985,.975))
    if word:
        return word
    if view.page == 'tasks':
        for v in view.words:
            if (v.name in ('领取', '领取奖励') and v.confidence >= .82 and .74 < v.x < .95
                    and .18 < v.y < .88 and any(_goal(row.name) and .15 < row.x < .67
                    and -.027 < v.y-row.y < .077 for row in view.words)):
                return v
    return None


def _claim(task, view, clicked):
    """Never replay the same free button on an unchanged set of objectives."""
    receipt = False
    for _ in range(6):
        button = _claim_button(view)
        if not button:
            break
        signature = (view.page, button.name, round(button.y,2),
                     tuple((w.name, round(w.y,2)) for w in view.words if _goal(w.name)))
        if signature in clicked:
            break
        clicked.add(signature)
        _tap(task, button)
        nxt = _steady(task, (view.page, 'receipt'), after_claim=True)
        if nxt.page == 'receipt':
            nxt = _close_receipt(task, nxt)
            receipt = button.name in _BATCH
        if nxt.page != view.page:
            raise Paused('领取后页面发生变化，需要重新核对')
        view = nxt
    return view, receipt


def _tasks(task, view, claim):
    from .records import trace
    facts, clicked, conflict = _row_data(view.words), set(), set()
    if claim:
        facts.pop('wins', None)
    fallback = _progress(view.words)
    for tab in _TABS:
        target = _one(view.words, (tab,), (.13, .07, .97, .19))
        if not target:
            continue
        _tap(task, target)
        view = _steady(task, ('tasks',))
        view = _scroll(task, 'tasks', 12)
        previous = None
        for step in range(5):
            if claim:
                view, _ = _claim(task, view, clicked)
            if (reading := _progress(view.words))[0] is not None:
                fallback = reading
            for key,value in _row_data(view.words).items():
                if key in facts and facts[key] != value:
                    conflict.add(key)
                facts[key] = value
            signature = tuple((_goal(w.name),round(w.y,2)) for w in view.words if _goal(w.name))
            if signature == previous or step == 4:
                break
            previous = signature
            trace(task,'frame',scene='tasks',image=view.frame)
            view = _scroll(task, 'tasks', -3)
    for key in conflict:
        facts.pop(key, None)
    return view, _summary(facts), fallback


def _ticks(frame):
    """Paired bright check marks over the two reward tracks, excluding the pinned tier."""
    h,w = frame.shape[:2]
    def positions(lo, hi):
        band = sense.crop(frame, (.185, lo, .975, hi))
        image = (band.min(axis=2) > 185).astype('uint8')
        _, labels, stats, _ = cv2.connectedComponentsWithStats(image)
        cols = []
        for i,(x,y,dx,dy,area) in enumerate(stats[1:], 1):
            if not (.020 < dx/w < .044 and .022 < dy/h < .058 and .12 < area/(dx*dy) < .45):
                continue
            # The bottom vertex lies left of centre, with both ends higher.
            yy, xx = np.where(labels[y:y+dy,x:x+dx] == i)
            vertex, left, right = (yy[(xx/dx >= a) & (xx/dx < b)] for a,b in
                                   ((.28,.48),(.0,.16),(.82,1.)))
            if (vertex.size and left.size and right.size and np.mean(vertex)/dy > .64
                    and np.mean(left)/dy < .66 and np.mean(right)/dy < .31):
                cols.append(.185 + (x+dx/2)/w)
        return sorted(cols)
    a,b = positions(.564,.694), positions(.698,.836)
    return [x for x in a if any(abs(x-y)<.009 for y in b)]


def _checked_tiers(task, frame):
    cols = _ticks(frame)
    if len(cols) < 5 or not all(.078 < b-a < .108 for a,b in zip(cols,cols[1:])):
        return set()
    labels = _words(task,frame,(.20,.50,.96,.59))
    # OCR sometimes joins adjacent labels and reads the pinned 30 and the
    # last ordinary 30 as "3030". No other concatenated numbers are accepted.
    ids = [int(x) for w in sorted(labels,key=lambda b:b.x) for x in
           re.findall(r'(?<!\d)\d{1,2}(?!\d)',re.sub(r'(?<!\d)3030(?!\d)', '30:30', w.text))]
    if len(ids) >= 2 and ids[-1] == 30 and (ids[-2] == 30 or ids[-2] < 29):
        if cols[-1] <= .87:
            return set()
        ids.pop()
        cols.pop()
    # Ignore a clipped first label only at the last page, where the left
    # edge can show the tail of "23" without either of its check marks.
    if len(ids) == len(cols)+1 and ids[0] in (3,23) and ids[1:] == list(range(24,31)):
        ids.pop(0)
    if len(ids) != len(cols) or not ids or not 1 <= ids[0] <= ids[-1] <= 30:
        return set()
    return set(ids) if ids == list(range(ids[0],ids[-1]+1)) else set()


def _reward_status(task, view, level):
    """Verify both tracks in either mode. A receipt alone cannot prove every tier."""
    if _claim_button(view):
        return False, False
    if level != 30:
        return None, False
    if any(v.name in _BATCH for v in view.words):
        return None, False
    if _one(view.words, _OK):
        return True, False
    from .records import trace
    tiers = set()
    last = False
    for direction in (3, -3):
        prior = None
        for _ in range(12):
            if _claim_button(view):
                return False, False
            trace(task,'frame',scene='rewards',image=view.frame)
            ids = _checked_tiers(task, view.frame)
            if not ids or view.previous is None or ids != _checked_tiers(task, view.previous):
                return None, last
            if ids == prior:
                break
            last |= set(range(24,31)) <= ids
            tiers.update(ids)
            if len(tiers) == 30:
                return True, last
            prior = ids
            view = _scroll(task, 'prizes', direction)
    return None, last


def _listing(task):
    """A confirmed event home can return to the selected listing or the overworld."""
    task.send_key('esc', after_sleep=.92)
    tried = False
    for _ in range(5):
        frame = shot(task)
        if sense.hud(frame) and not tried:
            if sense.confirm(task,frame):
                raise Paused('活动列表出现确认提示，未操作')
            task.send_key('f1',down_time=.1,after_sleep=1.3)
            tried = True
            continue
        if _page(_words(task,frame)) == 'listing':
            return _steady(task, ('listing',), frame=frame)
        task.sleep(.26)
    return None


def _open(task, frame):
    from . import menu
    page = _page(_words(task,frame))
    if page in ('tasks', 'prizes', 'receipt'):
        view = _steady(task, ('tasks','prizes','receipt'), frame=frame)
        return _close_receipt(task, view) if view.page == 'receipt' else view
    if page == 'listing':
        view = _steady(task, ('listing',), frame=frame)
    else:
        frame = menu.open_event(task)
        if _page(_words(task, frame)) != 'event':
            return None
        view = _steady(task, ('event',), frame=frame)
        if not _one(view.words, _ENTRY, (.03,.12,.98,.97)):
            view = _listing(task)
    if view:
        enter = (_one(view.words, _ENTRY[:2], (.21,.81,.46,.95)) if view.page == 'listing'
                 else _one(view.words, _ENTRY, (.03,.12,.98,.97)))
        if enter:
            _tap(task, enter)
            return _steady(task, ('tasks','prizes'))
    menu.open_event(task)
    return None


def _prize_progress(task,view):
    words = view.words + _words(task,view.frame,(.18,.34,.65,.52))
    reading = _progress(words)
    if reading[0] is None:
        # At 720p the stylized Lv. and 30 may be split by the wider crop.
        # Re-OCR the level card. A bare number or 1000/1000 is insufficient.
        reading = _progress(words + _words(task,view.frame,(.176,.29,.43,.51)))
    return reading


def inspect(task, *, claim=False):
    """Read credited progress and return to the event home. Only claim=True can collect."""
    from . import menu
    from .records import trace
    view = _open(task, shot(task))
    if view is None:
        return Snapshot()
    view = _sidebar(task,view,'tasks')
    trace(task,'frame',scene='tasks',image=view.frame)
    view, fields, (level,points) = _tasks(task,view,claim)
    view = _sidebar(task,view,'prizes')
    trace(task,'frame',scene='rewards',image=view.frame)
    receipt = False
    if claim:
        view, receipt = _claim(task,view,set())
    # Reading the level in a tight crop avoids confusing the stylized digits
    # with the reward cards and illustrations below them.
    confirm = _steady(task, ('prizes',))
    first = _prize_progress(task,view)
    second = _prize_progress(task,confirm)
    if first == second and first[0] is not None:
        if level is not None and first[0] != level:
            level = points = None
        else:
            level = first[0]
            if first[1] is not None:
                points = first[1]
    paid, last = _reward_status(task,confirm,level)
    task.send_key('esc',after_sleep=.83)
    menu.open_event(task)
    return Snapshot(level=level, points=points, paid=paid, last_page_clear=last,
                    claim_receipt=receipt, **fields)
