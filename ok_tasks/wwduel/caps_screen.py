"""Dedicated, bounded Old Bottle Cap challenges. No payments or shop controls.

The complete-tab check and MAX/read-back approach are informed by KZHIWEI's
square_up/setup.py, ok-oldking/ok-wuthering-waves PR 1977 (AGPL-3.0).
"""
from dataclasses import dataclass
import re
import unicodedata
import cv2
import numpy as np

from . import menu, prep, routes, sense
from .cube.engine.models import BattlePhase
from .rivals import ROSTER
from .travel import Paused, shot
from .wardrobe import Gear, SetupError, has_dialog, slot_requirements
from .wardrobe.cards import challenge_features, same_challenge

DUEL = '对决'
MAXIMUM = 30
_MIN = (.325, .78, .345, .82)
_MAX = (.64, .78, .68, .82)
_MAX_BUTTON = (.705, .765, .772, .84)
_BALANCE = (.08, .775, .15, .825)
_OTHER = (.89, .775, .95, .825)
_RULE = '可在挑战前支付一定数量的旧瓶盖胜利者将获得双倍数量的旧瓶盖'
_BLOCK = re.compile('购买|充值|库币|支付|扣除|消耗|花费|兑换|开通|付费|订阅|续费|确认要|确定要|是否')


class DuelLocked(Paused):
    """Positive unlock requirement, not a missed input."""


class Empty(Paused):
    """No remaining caps for this opponent."""


class Insufficient(Paused):
    """The player cannot cover the minimum."""


@dataclass(frozen=True)
class Detail:
    remaining: int | None
    locked: bool


@dataclass(frozen=True)
class Offer:
    own: int
    opponent: int
    shown: int
    maximum: int
    minimum: int = 5

    @property
    def target(self):
        return min(MAXIMUM, self.maximum, self.own, self.opponent)


def _ordinary(name):
    return name in ROSTER and not ROSTER[name].main


def _number(t, f, region):
    # Do not join separate boxes or turn an ambiguous decimal into a larger integer.
    for options in ({}, {'det': False}):
        boxes = t.ocr(*region, frame=f, threshold=.79, **options)
        if len(boxes) > 1:
            return None
        if boxes:
            value = unicodedata.normalize('NFKC', boxes[0].name).strip()
            if re.fullmatch(r'0|[1-9][0-9]{0,5}|[1-9][0-9]{0,2},[0-9]{3}', value):
                return int(value.replace(',', ''))


def _map_lock(f):
    # Both map layouts put the white padlock on a dark disc in the same place.
    # The active tab is solid white here. A check mark sits on a green disc.
    patch = sense.crop(f, (.9588, .197, .9712, .219)).astype('int16')
    body = sense.crop(f, (.9625, .208, .9675, .213))
    return (body.min(axis=2).mean() > 165 and .06 < (patch.min(axis=2) > 181).mean() < .41
            and (patch.max(axis=2) < 126).mean() > .35
            and (patch[:, :, 1] > patch[:, :, 2] + 26).mean() < .08)


def _claimed(f):
    """A claimed tile retains a dim '30'. Verify both arms of its white tick."""
    h,w=f.shape[:2]
    def white(x,y):
        i,j=round(x*w/1920),round(y*h/1080)
        return (f[j-2:j+3,i-2:i+3,:3].min(axis=2)>192).mean()>.52
    down=sum(white(x,x-530) for x in (1354,1359,1364,1369,1374))
    up=sum(white(x,2216-x) for x in (1377,1383,1389,1395,1401,1407))
    return down>=4 and up>=5 and not (white(1359,806) or white(1405,841))


def _map_state(t, f, name, view):
    r = ROSTER[name]
    if (not view or view.page != r.page or view.detail != name or view.read.get(name) != r.row
            or has_dialog(f) or sense.confirm(t, f)):
        return None, None
    tabs = [b for b in sense.boxes(t, f, (.665, .178, .995, .249))
            if sense.clean(b.name) == DUEL]
    if len(tabs) != 1:
        return None, None
    x, y = tabs[0].center()
    if abs(x / f.shape[1] - (.925 if r.hard else .900)) > .02 or abs(y / f.shape[0] - .217) > .014:
        return None, None
    if _map_lock(f):
        return Detail(None, True), None
    label = sense.text(t, f, (.666, .64, .992, .731))
    selected = sense.crop(f, (.887, .208, .896, .226)) if r.hard else sense.crop(f, (.859, .208, .873, .226))
    if (selected.min(axis=2) > 168).mean() < .55:
        return None, (x, y)
    if '剩余旧瓶盖数量' in label:
        if _claimed(f):
            return Detail(0, False), None
        balance = _number(t, f, (.715, .775, .755, .824))
        if balance is not None:
            return Detail(balance, False), None
    text = sense.text(t, f, (.67, .641, .99, .954))
    if '首次通过任意难度挑战后解锁' in text:
        return Detail(None, True), None
    if '已获得全部奖励' in text:
        return Detail(0, False), None
    return Detail(None, False), None


def read_detail(t, f, name):
    """Read only the verified opponent's map panel. Check marks are NOT balances."""
    if not _ordinary(name) or f is None:
        return None
    return _map_state(t, f, name, sense.read_map(t, f))[0]


def select_detail(t, name, f=None):
    """Select the map's Duel tab. This never travels or acts on a wager."""
    if not _ordinary(name):
        raise Paused('挑战赛没有旧瓶盖对决')
    previous = None
    clicked = False
    for attempt in range(6):
        f = shot(t) if attempt or f is None else f
        menu._check_popup(t, f)
        if has_dialog(f):
            raise Paused('地图上有确认框，请先处理')
        view = sense.read_map(t, f)
        state, tab = _map_state(t, f, name, view)
        if state is not None and state == previous and (state.locked or state.remaining is not None):
            return state, f
        if tab and not clicked:
            t.executor.check_enabled()
            t.click(*tab, down_time=.09, after_sleep=.45)
            clicked = True
        else:
            t.sleep(.17)
        previous = state
    # The caller can defer a blurred balance, but may not assume 30 or zero.
    return Detail(None, False), f


def _locked_tab(f, target):
    # On the VS screen the padlock is dark on a white tab. Ordinary checks
    # are green on white and must not cause another easy/hard match.
    x = target + .064
    patch = sense.crop(f, (x-.0065, .676, x+.0065, .699))
    return ((patch.max(axis=2) < 125).mean() > .30 and
            (patch.min(axis=2) > 164).mean() > .18)


def at_detail(t, f):
    """An ordinary VS page or a partly read tab bar cannot identify a manual duel."""
    try:
        page = prep._challenge_page(t, DUEL, '', f)
    except SetupError:
        return None
    return page.name if page.selected == DUEL and _ordinary(page.name) else None


def _offer(t, f):
    # Only the game's printed explanation may say 支付. Never accept a popup,
    # real-currency string or an unrelated confirmation as part of that line.
    explanation = sense.text(t, f, (.21, .835, .804, .88))
    if (has_dialog(f) or sense.confirm(t, f) or _BLOCK.search(explanation.replace(_RULE, ''))
            or _BLOCK.search(sense.text(t, f, (.238, .35, .76, .56)))):
        raise Paused('对决页有其他提示，请先处理')
    own = _number(t, f, _BALANCE) if sense.text(t, f, (.04, .741, .16, .78)) == '我方旧瓶盖' else None
    other = _number(t, f, _OTHER) if sense.text(t, f, (.83, .742, .985, .785)) == '对手旧瓶盖' else None
    if own is not None and own < 5:
        raise Insufficient('瓶盖不够下注，先去拿几个再来')
    if other == 0:
        raise Empty('这位对手的瓶盖拿完了')
    if own is None or other is None:
        line = sense.text(t, f, prep.REWARDS)
        if '已获得全部奖励' in line and '旧瓶盖' not in line:
            raise Empty('这位对手的瓶盖拿完了')
        return None
    shown = re.fullmatch(r'旧瓶盖([1-9][0-9]{0,4})', sense.text(t, f, (.43, .74, .57, .79)))
    if not shown or explanation != _RULE or not prep._button(t, f, _MAX_BUTTON, 'MAX'):
        return None
    low, high = _number(t, f, _MIN), _number(t, f, _MAX)
    if low != 5 or high is None or not low <= int(shown[1]) <= high:
        return None
    return Offer(own, other, int(shown[1]), high, low)


def read_offer(t, f, name):
    """Read-only view of an adjustable Duel. Missing digits never imply a default."""
    if not _ordinary(name) or at_detail(t, f) != name:
        return None
    try:
        return _offer(t, f)
    except Paused:
        return None


def _authorize(t, name, allow_wager, profile):
    t.executor.check_enabled()
    if (allow_wager is not True or t.config.get('目标路线') != routes.CAPS
            or not _ordinary(name) or not callable(getattr(t, 'caps_pending', None))):
        raise Paused('只有收瓶盖会自动开启对决')
    if not profile or profile != getattr(t, 'duel_profile', ''):
        raise Paused('角色已变化，请回到大世界再继续')


def _stable(t, name, profile, *, choose=False):
    """Use fresh, agreeing game frames before touching either MAX or Start."""
    previous = None
    switched = False
    for _ in range(7):
        f = shot(t)
        _authorize(t, name, True, profile)
        if has_dialog(f) or sense.confirm(t, f):
            raise Paused('对决页有确认框，请先处理')
        try:
            page = prep._challenge_page(t, DUEL, name, f)
        except SetupError:
            previous = None
            t.sleep(.2)
            continue
        if page.selected != DUEL:
            if _locked_tab(f, page.target):
                if previous == 'locked':
                    raise DuelLocked('对决还没解锁')
                previous = 'locked'
            elif choose and not switched:
                t.click(page.target, .686, down_time=.09, after_sleep=.68)
                switched, previous = True, None
                continue
            else:
                previous = None
        else:
            try:
                offer = _offer(t, f)
            except (Insufficient, Empty) as issue:
                if previous is type(issue):
                    raise
                previous = type(issue)
            else:
                state = (offer, page.emblem, page.slots_ok)
                if offer and state == previous:
                    return page, offer, f
                previous = state
        t.sleep(.18)
    raise Paused('没看清对决页的瓶盖数量，请留在挑战详情')


def _wait_for_board(t, profile):
    # Never retry a committed click. The persisted pending record must survive
    # interruptions between sending Start and recognising the opening board.
    for _ in range(48):
        f = shot(t)
        if profile != getattr(t, 'duel_profile', ''):
            raise Paused('角色已变化，请回到大世界再继续')
        if has_dialog(f) or sense.confirm(t, f):
            raise Paused('对决开局有确认框，请先处理')
        if not prep._button(t, f, prep.START, '开始挑战') and t._battle_phase(joining=True) in (
                BattlePhase.PLAYER_ROLL, BattlePhase.PLAYER_SELECT, BattlePhase.ENEMY_TURN,
                BattlePhase.ANIMATION_WAIT, BattlePhase.POPUP_CLICK_CONTINUE, BattlePhase.POPUP_TUTORIAL):
            return
        t.sleep(.35)
    raise Paused('对决开局结果不明，请查看游戏画面')


def start(t, name, level, *, allow_wager=False):
    """Go through LiveTask's shared game budget and return the committed amount."""
    _authorize(t, name, allow_wager, getattr(t, 'duel_profile', ''))
    if t.challenge_name() != name:
        raise Paused('桌前对手变了，请先看一下游戏画面')
    return t.start_challenge(DUEL, auto_equip=True, allow_wager=allow_wager)


def _same_kit(first, current, unlocked):
    """The animated glow crosses equipped curios after MAX. Compare their actual artwork."""
    if first.shape != current.shape or unlocked not in (1, 2, 3):
        return False
    if same_challenge(current, challenge_features(first, unlocked), unlocked):
        return True
    # Keep the original dice checks. Only item highlights get a separate test.
    if not same_challenge(current, challenge_features(first, 0), 0):
        return False
    h, w = current.shape[:2]
    cy, radius = round(.586*h), round(.009*w)
    for i in range(unlocked):
        cx = round((.0953 - .0159*(unlocked - 1) + i*.032)*w)
        a,b = (f[cy-radius:cy+radius,cx-radius:cx+radius,:3] for f in (first,current))
        if min(a.std(),b.std()) < 14:
            return False
        shift = a.mean(axis=(0,1)) - b.mean(axis=(0,1))
        # Pale flashes lift all channels together. Only allow a strongly
        # tinted highlight (the clock) on an almost identical icon.
        sim = cv2.matchTemplate(a,b,cv2.TM_CCOEFF_NORMED)[0,0]
        spread, peak = np.ptp(shift), np.abs(shift).max()
        if not (sim >= .98 and spread <= 30 and peak <= 48
                or sim >= .95 and spread <= 20 and peak <= 45
                or sim >= .93 and spread <= 10 and peak <= 18):
            return False
    return True


def _start(t, name, *, allow_wager=False):
    profile = getattr(t, 'duel_profile', '')
    _authorize(t, name, allow_wager, profile)
    t._prep_rival = t.duel_emblem = ''
    t._start_sent = t.duel_build_blocked = False
    t._verified_build = t.caps_offer = None
    t.caps_enemy_rank = 0
    page, offer, f = _stable(t, name, profile, choose=True)
    if getattr(t, 'duel_build', None):
        # In reuse-only mode Gear may activate a matching card, never edit,
        # recycle or save one. Otherwise the player's current card stays active.
        strict, reuse = t.require_emblem, t.duel_badge_reuse_only
        try:
            t.require_emblem = t.duel_badge_reuse_only = True
            opened = Gear(t).prepare(page)
        except SetupError as exc:
            raise Paused(f'对决配装没选好 · {exc}') from exc
        finally:
            t.require_emblem, t.duel_badge_reuse_only = strict, reuse
        if opened:
            t.sleep(.45)  # Let the new preset finish sliding into the VS screen.
            page, offer, f = _stable(t, name, profile, choose=True)
    if not page.slots_ok:
        t.duel_build_blocked = True
        raise Paused('收藏品没带齐，请先检查装备')
    target = offer.target
    if target < offer.minimum:
        raise Paused('对手的瓶盖少于可选的最小数量')
    _, unlocked = slot_requirements(t)
    before = f.copy()
    if offer.shown != target:
        _authorize(t, name, allow_wager, profile)
        if target == offer.maximum:
            x, y = prep._button(t, f, _MAX_BUTTON, 'MAX').center()
        else:
            # A previously lost stake can raise an opponent's balance above 30.
            x = .355 + (.641 - .355) * (target - offer.minimum) / (offer.maximum - offer.minimum)
            y = .800
        t.click(x, y, down_time=.09, after_sleep=.6)
    t.arm_battle()
    for attempt in range(3):
        latest, final, current = _stable(t, name, profile)
        if (final.target != target or final.shown != target or final.own != offer.own
                or final.opponent != offer.opponent or final.maximum != offer.maximum):
            raise Paused('下注数量有变化，请查看旧瓶盖滑块')
        if (latest.slots_ok and latest.emblem == page.emblem
                and _same_kit(before, current, unlocked or 3)):
            break
        if attempt == 2:
            raise Paused('对决装备有变化，请先检查装备')
        t.sleep(.25)
    rank = _number(t, current, (.596, .456, .643, .527))
    t.caps_enemy_rank = rank if rank in range(1, 9) else 0
    t.duel_emblem = latest.emblem
    t.caps_offer = final
    t.info_set('开局', f'{name} · 对决 · 旧瓶盖 {target}')
    _authorize(t, name, allow_wager, profile)
    if t.caps_pending(name, target) is not True:
        raise Paused('上次对决还没结算，请查看游戏画面')
    _authorize(t, name, allow_wager, profile)
    t._start_sent = True
    t.click(*latest.start, down_time=.09, after_sleep=1.3)
    _wait_for_board(t, profile)
    return target
