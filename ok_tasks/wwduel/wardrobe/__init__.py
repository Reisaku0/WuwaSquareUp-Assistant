"""New-preset-only adaptation, 2026-12-30, of the grid reader and loadout controls from
KZHIWEI/ok-wuthering-waves, src/task/square_up/setup.py, licensed under AGPL-3.0.
https://github.com/KZHIWEI/ok-wuthering-waves/tree/320d7f1e7bf35075962e2e72c87f4e060f908c57

Only a verified blank preset may lead to the equipment editor. No edit, delete,
or replace action exists on the preset-list page.
"""
import re
from collections import Counter

import cv2

from .cards import card_features, challenge_features, read_emblem, same_icons, selected, slot_rows
from .loadout import EMBLEMS, InvalidPlan, Plan, choose_dice, choose_curios, full_name

COLUMNS = (.0797, .1477, .2156, .2844)
MAIN = (.55, .75, .92, .92)
DICE_TAB, CURIO_TAB = (.115, .14), (.25, .14)
TAB_CORNER = {DICE_TAB: .06, CURIO_TAB: .3}
DETAILS = (.008, .02, .17, .10)
PICKING = (.06, .07, .35, .17)
NEW = (.1, .31, .45, .95)
PRESET_LIMIT = 7
RISK = re.compile('押注|下注|投入|押入|赌注|旧瓶盖|消耗|购买|支付|充值|兑换|扣除')


def has_dialog(frame):
    h, w = frame.shape[:2]
    message = frame[round(.42*h):round(.535*h), round(.32*w):round(.68*w), :3]
    return (message.min(axis=2) > 190).mean() > .58


class SetupError(RuntimeError):
    """A screen or an allowed transition could not be verified."""


class _KeepCurrent(Exception):
    """Known, recoverable equipment limitation before saving anything."""


class Gear:
    def __init__(self, task):
        self.task = task
        self.profile = getattr(task, 'duel_profile', '')
        self._draft = False
        self.pending = None

    def _check_profile(self):
        if not self.profile or self.profile != getattr(self.task, 'duel_profile', ''):
            raise SetupError('配装期间角色发生变化')

    def _shot(self):
        self._check_profile()
        frame = self.task.next_frame()
        if frame is None:
            raise SetupError('配装期间未收到画面')
        h, w = frame.shape[:2]
        if abs(w / h - 16 / 9) > .015:
            raise SetupError('装备页面比例发生变化')
        if has_dialog(frame):
            body = ''.join(b.name for b in self.task.ocr(.23, .37, .77, .57, frame=frame, threshold=.45))
            if RISK.search(''.join(body.split())):
                raise SetupError('检测到装备消耗提示，未确认')
            raise SetupError('配装期间出现确认框，未点击')
        return frame

    def _find(self, region, text, frame=None, *, exact=False):
        if frame is None:
            frame = self._shot()
        for box in self.task.ocr(*region, frame=frame, threshold=.52):
            label = ''.join(box.name.split())
            if label == text or (not exact and text in label):
                return box
        return None

    def _wait(self, region, text, *, exact=False):
        box = self.task.wait_until(lambda: self._find(region, text, exact=exact), time_out=5, refresh_frame=False)
        if not box:
            raise SetupError(f'未找到「{text}」，配装已停止')
        return box

    def _click(self, x, y, after_sleep=.55):
        self._check_profile()
        self.task.executor.check_enabled()
        if self.task.click(x, y, down_time=.08, after_sleep=after_sleep) is False:
            raise SetupError('配装点击未送达')

    def _close_list(self):
        # Never affirm a dialog or leave an unknown page. The editor may only
        # have been reached from a verified new, blank slot.
        for _ in range(4):
            frame = self._shot()
            if self._find(DETAILS, '挑战详情', frame):
                return
            if not (self._find(DETAILS, '装备调整', frame) or
                    (self._draft and (self._find(PICKING, '选择残象徽记', frame) or
                                      self._find(MAIN, '完成调整', frame, exact=True)))):
                raise SetupError('无法确认装备界面，未继续操作')
            self.task.send_key('esc', down_time=.08, after_sleep=1.15)
        self._wait(DETAILS, '挑战详情')

    def _list_frame(self):
        frame = self._shot()
        if not self._find(DETAILS, '装备调整', frame) or not self._find(MAIN, '编辑', frame, exact=True):
            raise SetupError('未确认装备方案列表')
        return frame

    def _blank(self, frame, rows):
        """Require a numbered predecessor just above the blank's label."""
        blank = self._find(NEW, '空白方案', frame, exact=True)
        if not blank or not rows:
            return None
        last = max(rows)
        y = rows[last]
        if not (.16 < blank.center()[1] / frame.shape[0] - y < .24) or int(last) >= 19:
            return None
        icons = card_features(frame, y)
        if not same_icons(frame, y, icons):
            return None
        return blank, {'last': last, 'anchor': icons, 'slot': f'{int(last)+1:02d}'}

    def _new_slot(self):
        frame = self._list_frame()
        rows = slot_rows(self.task, frame)
        blank = self._blank(frame, rows)
        if (not blank or blank[1]['slot'] != self.blank['slot'] or
                not same_icons(frame, rows[self.blank['last']], self.blank['anchor'])):
            raise _KeepCurrent('空白方案位置未能复核')
        self._click(*blank[0].center(), after_sleep=.8)
        frame = self._shot()
        create = self._find(MAIN, '新建方案', frame, exact=True)
        if not create or not self._find(DETAILS, '装备调整', frame) or self._find(MAIN, '编辑', frame, exact=True):
            raise _KeepCurrent('未确认新建方案按钮')
        self._click(*create.center(), after_sleep=1)
        self._wait(PICKING, '选择残象徽记')
        self._draft = True

    def _pick_emblem(self, plan):
        # Bedrock is the first unlock. Fate is always available during onboarding.
        for key in 'd' * 8 + 'a' * 8:
            frame = self._shot()
            text = ''.join(b.name for b in self.task.ocr(.68, .09, .90, .19, frame=frame))
            text = ''.join(text.split())
            level = re.search(r'等级\D?([123])', text)
            if not self._find(PICKING, '选择残象徽记', frame):
                raise SetupError('已离开徽记选择页')
            names = [s for s in EMBLEMS if s in text]
            name = names[0] if len(names) == 1 else ''
            wanted = plan.core if plan else '深岩徽记'
            if name == wanted or (not plan and name == '命运徽记' and key == 'a'):
                button = self._find((.80, .84, .985, .93), '下一步', frame, exact=True)
                if button and not self._find((.65, .73, .98, .95), '未解锁', frame):
                    slots = int(level[1]) if level else 1
                    if plan and len(plan.items) > slots:
                        raise _KeepCurrent('未确认足够的收藏品槽位')
                    self._click(*button.center(), after_sleep=1)
                    self._wait(MAIN, '完成调整')
                    return name, slots
            self.task.send_key(key, down_time=.10, after_sleep=.7)
        raise _KeepCurrent(f'未确认可用的{wanted}')

    def _cells(self):
        """Items on the left of the edit page: [(name, x, y, equipped)], from left to right and top to bottom."""
        frame = self._shot()
        if not self._draft or not self._find(MAIN, '完成调整', frame, exact=True):
            raise SetupError('新建方案编辑页已消失')
        h, w = frame.shape[:2]
        cells = []
        for box in self.task.ocr(.03, .28, .34, .86, frame=frame, threshold=.50):
            cx, name_y = box.center()[0] / w, box.center()[1] / h
            column = min(COLUMNS, key=lambda c: abs(c - cx))
            row = name_y - .066             # Rows may not line up after scrolling, so derive the position from the text
            # Pips may be read as "000" and new items have a "New" tag; real names have Chinese characters or a longer word
            if (len(box.name) < 3 or not re.search('[一-龥]{2}|[A-Za-z]{4}', box.name)
                    or abs(column - cx) > .03 or not .24 < row < .785):
                continue
            # The cloud encoder can turn a gold border almost white. A hovered
            # but unselected cell has a white outline and no horizontal minus.
            edge = frame[round((row - .02) * h):round((row + .02) * h),
                         round((column - .035) * w):round((column - .027) * w), :3]
            b, g, r = edge.astype(int).transpose(2, 0, 1)
            gold = ((r > 155) & (g > 155) & (r - b > 12) & (g - b > 8)).mean(axis=0).max()
            sign = frame[round((row - .053) * h):round((row - .038) * h),
                         round((column + .021) * w):round((column + .030) * w), :3]
            minus = (sign.min(axis=2) > 168).mean(axis=1).max()
            name = full_name(box.name, self._is_special(frame, column, name_y))
            if not name:
                continue
            cells.append((name, column, row, bool(gold > .55 and minus > .48)))
        return sorted(cells, key=lambda c: (round(c[2] / .15), c[1]))

    @staticmethod
    def _is_special(frame, column, name_y):
        """Whether the strip below an item is purple; name_y is the height of its name, just below the strip."""
        h, w = frame.shape[:2]
        strip = frame[round((name_y - .022) * h):round((name_y - .008) * h),
                      round((column - .02) * w):round((column + .02) * w), :3]
        if not strip.size:
            return False
        rows = strip.reshape(strip.shape[0], -1, 3).mean(axis=1)
        b, g, r = rows[rows.sum(axis=1).argmax()]
        return bool(b > r > g + 40)

    def _scroll_grid(self, direction, amount=4):
        # Background scrolling goes to the real cursor unless the list is held down first. Press between two columns, not on
        # an item
        x, y, interaction = round(.1135 * self.task.width), round(.5 * self.task.height), self.task.executor.interaction
        if not hasattr(interaction, 'mouse_down') or not hasattr(interaction, 'mouse_up'):
            self.task.executor.check_enabled()
            self.task.scroll(x, y, direction * amount)
            self.task.sleep(.6)
            return
        for _ in range(2):
            self.task.executor.check_enabled()
            interaction.move(x, y)
            self.task.sleep(.15)
            try:
                interaction.mouse_down(x, y)
                self.task.sleep(.2)
                self.task.scroll(x, y, direction * amount)
                self.task.sleep(.25)
            finally:
                interaction.mouse_up()
            self.task.sleep(.3)

    def _grid_view(self):
        frame = self._shot()
        h, w = frame.shape[:2]
        crop = frame[round(.24 * h):round(.86 * h), round(.04 * w):round(.32 * w), :3]
        return cv2.resize(crop, (140, 176), interpolation=cv2.INTER_AREA).astype(int)

    def _scroll_moved(self, direction, amount=4):
        """Scroll once and return whether the list moved. Compares the picture, as half a row brings up no new names."""
        before = self._grid_view()
        self._scroll_grid(direction, amount)
        return bool((abs(self._grid_view() - before).max(axis=2) > 30).mean() > .03)

    def _scroll_to_top(self):
        still = 0
        for _ in range(12):
            still = 0 if self._scroll_moved(1, 20) else still + 1
            if still == 2:                  # Scrolls are sometimes lost, so the top is only reached after two without movement
                return

    def _unequip(self):
        """Unequip everything on this page and return its cells. Clicks are sometimes lost, so check afterwards."""
        cells = self._cells()
        for _ in range(3):
            worn = [cell for cell in cells if cell[3]]
            for _, x, y, _ in worn:
                self._click(x + .0255, y - .046, after_sleep=.4)     # The minus sign in the top right corner
            if not worn:
                break
            self.task.sleep(.2)
            cells = self._cells()
        return cells

    def _replace(self, choose):
        """Unequip everything, then equip choose(all names). Returns (all names, names actually equipped)."""
        seen, pages, still, moved = Counter(), 0, 0, True
        for _ in range(24):                 # Unequip and collect names until the list stops moving; one scroll is about one row
            page = [c[0] for c in self._unequip()]
            # Items with the same name are next to each other, so take the most seen on one page; joining pages would count
            # some twice after a misread
            merged = seen | Counter(page)
            # The first page is not full (16 fit, with some room for misreads). Pages scrolled by half a row are not full
            # either, so later ones do not count
            if not pages and len(page) < 14:
                try:
                    choose(list(merged.elements()))
                except _KeepCurrent:
                    # OCR may have missed a few cells on a full grid. Scroll before
                    # concluding a requested item has not been obtained.
                    pass
                else:
                    seen = merged
                    break
            still = 0 if moved or merged != seen else still + 1
            if still == 2:                  # Scrolls are sometimes lost, so the bottom is only reached after two without movement
                break
            seen = merged
            moved = self._scroll_moved(-1)
            pages += 1
        names = list(seen.elements())
        if pages:
            self._scroll_to_top()
        wanted, worn = choose(names), []
        self.task.sleep(.4)
        for i in range(pages + 1):
            worn += self._wear(Counter(wanted) - Counter(worn))
            if len(worn) >= len(wanted) or i == pages:
                break
            self._scroll_grid(-1)
        return names, worn

    def _open_tab(self, tab):
        """Switch to the dice or curio tab, and return once it is really shown."""
        def selected():
            frame = self._shot()
            if not self._draft or not self._find(MAIN, '完成调整', frame, exact=True):
                raise SetupError('未确认新建方案编辑页')
            h, w = frame.shape[:2]
            x, y = TAB_CORNER[tab], tab[1]
            return frame[round((y - .01) * h):round((y + .01) * h),
                              round((x - .004) * w):round((x + .004) * w), :3].mean() > 180
        for _ in range(4):
            if selected():
                self.task.sleep(.5)              # Wait for the list to refresh
                return
            self._click(*tab, after_sleep=.8)
        if not selected():
            raise SetupError('未能确认配装页签')

    def _fill(self, tab, choose):
        """Change the equipment, and try once more if something is missing. Returns (all names, names actually equipped)."""
        for attempt in range(2):
            self._open_tab(tab)
            if attempt:                     # The last try may have ended at the bottom of the list
                self._scroll_to_top()
            names, worn = self._replace(choose)
            if sorted(worn) == sorted(choose(names)):
                break
        return names, worn

    def _wear(self, wanted):
        """Equip what is wanted on the current page. Returns what was actually equipped."""
        start = [c[0] for c in self._cells() if c[3]]
        worn, stuck = start, 0
        # Clicks are sometimes lost, so go by what is equipped; a locked slot can never be filled
        for _ in range(10):
            now = [c[0] for c in self._cells() if c[3]]
            stuck = 0 if len(now) > len(worn) else stuck + 1
            worn = now
            missing = wanted - (Counter(worn) - Counter(start))
            clicked = False
            for name, x, y, equipped in self._cells():
                if not equipped and missing[name] > 0:
                    missing[name] -= 1
                    self._click(x, y, after_sleep=.45)
                    clicked = True
            if not clicked or stuck >= 3:
                break
            self.task.sleep(.3)
        worn = [c[0] for c in self._cells() if c[3]]
        return list((Counter(worn) - Counter(start)).elements())

    def _current_slot(self):
        """Number of the preset marked as active, or an empty string if unreadable."""
        for _ in range(4):
            frame = self._shot()
            if tag := self._find((.37, .08, .49, .95), '当前使用', frame):
                h, w = frame.shape[:2]
                top = tag.y / h
                if top<.80:
                    for box in self.task.ocr(.428,top+.081,.486,min(.995,top+.205),frame=frame,threshold=.55):
                        if re.fullmatch(r'0[1-9]|1[0-9]',box.name):
                            return box.name
                crop = frame[round((top + .09) * h):round((top + .19) * h), round(.42 * w):round(.48 * w)]
                if crop.size:
                    crop = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
                    crop = cv2.copyMakeBorder(crop, 40, 40, 40, 40, cv2.BORDER_REPLICATE)
                    for box in self.task.ocr(frame=crop):
                        if number := re.fullmatch(r'0[1-9]|1[0-9]', ''.join(box.name.split())):
                            return number.group()
            self.task.sleep(.4)
        return ''

    def _records(self):
        """Unscoped legacy records have no owner. Never import them into a role."""
        if not isinstance(self.profile, str) or not self.profile.strip():
            raise _KeepCurrent('角色未核实')
        profiles = self.task.config.get('_duel_profiles', {})
        state = profiles.get(self.profile, {}) if isinstance(profiles, dict) else None
        if not isinstance(state, dict) or not isinstance(state.get('presets', []), list):
            raise _KeepCurrent('角色方案记录异常')
        records = {}
        for row in state.get('presets', []):
            if (not isinstance(row, dict) or not isinstance(row.get('slot'), str)
                    or not re.fullmatch(r'0[1-9]|1[0-9]', row['slot'])
                    or not Plan.restore(row.get('build')) or row['slot'] in records):
                raise _KeepCurrent('角色方案记录异常')
            records[row['slot']] = row
        self.pending = state.get('pending')
        if self.pending is not None:
            p = self.pending
            if (not isinstance(p, dict) or not Plan.restore(p.get('build'))
                    or not isinstance(p.get('last'), str) or not re.fullmatch(r'0[1-9]|1[0-8]', p['last'])
                    or p.get('slot') != f"{int(p['last'])+1:02d}" or p['slot'] in records):
                raise _KeepCurrent('角色待核实记录异常')
        return records

    def _store(self, records, pending=None):
        """Commit a single write-ahead record through OK-WW or LaunchSettings."""
        self._check_profile()
        state = {'presets': list(records.values()), 'pending': pending}
        profiles = dict(self.task.config.get('_duel_profiles', {}))
        profiles[self.profile] = state
        self.task.config['_duel_profiles'] = profiles
        if self.task.config.get('_duel_profiles', {}).get(self.profile) != state:
            raise SetupError('无法保存角色配装记录')
        self.pending = pending

    def _recover(self, records, frame, rows, blank):
        """A failed save may be retried only if the very same blank is still empty."""
        p = self.pending
        if not p or p['last'] not in rows or not same_icons(frame, rows[p['last']], p.get('anchor')):
            return
        slot = p['slot']
        if slot in rows and read_emblem(frame, rows[slot]) == p['build'][0]:
            # Power could have failed before capturing the new icons. Charge
            # this slot to the cap, but never infer its dice or curios.
            records[slot] = {'slot': slot, 'build': p['build'], 'icons': ''}
        elif not blank or blank[1]['slot'] != slot:
            return
        self._store(records)

    def _scroll_list(self, amount):
        self._check_profile()
        self.task.executor.check_enabled()
        self.task.scroll(.25, .6, amount)
        self.task.sleep(.65)

    def _locate(self, slot, current):
        for attempt in range(7):
            frame = self._list_frame()
            rows = slot_rows(self.task, frame)
            if slot in rows:
                return frame, rows[slot]
            if attempt < 6:
                self._scroll_list(-3 if slot > max(rows, default=current) else 3)
        raise _KeepCurrent(f'无法定位方案 {slot}')

    def _reuse(self, current, slot, icons, core):
        """Only activate a verified card. No button for editing or deleting is used."""
        frame, y = self._locate(slot, current)
        if not same_icons(frame, y, icons) or read_emblem(frame, y) != core:
            raise _KeepCurrent(f'方案 {slot} 的装备无法复核')
        if current != slot:
            self._click(.26, y - .072, after_sleep=.8)
            frame = self._list_frame()
            y = slot_rows(self.task, frame).get(slot)
            use = self._find(MAIN, '使用方案', frame, exact=True)
            if not (use and y and selected(frame, y) and same_icons(frame, y, icons)
                    and read_emblem(frame, y) == core):
                raise _KeepCurrent(f'未确认选中方案 {slot}')
            self._click(*use.center(), after_sleep=1.15)
        if self._current_slot() != slot:
            raise SetupError(f'无法确认当前使用方案 {slot}')
        self.task.info_set('配装', f'已核对方案 {slot} · {core}')

    def _select(self, current, records, plan):
        """Reuse an exact preset or a visually verified emblem. Never edit a user's row."""
        exact = next((r for r in records.values() if Plan.restore(r['build']) == plan), None)
        if exact and exact.get('icons'):
            try:
                self._reuse(current, exact['slot'], exact['icons'], plan.core)
                return plan
            except _KeepCurrent:
                # A deleted or edited slot is not proof of ownership. Scan for
                # a usable badge and do not duplicate the disputed plan.
                pass
        if current != '01' or exact:
            self._scroll_list(30)
        fallback = None
        last_view = None
        still = 0
        for attempt in range(8):
            frame = self._list_frame()
            rows = slot_rows(self.task, frame)
            blank = self._blank(frame, rows)
            self._recover(records, frame, rows, blank)
            recorded = any(Plan.restore(r['build']) == plan for r in records.values())
            can_create = (not recorded and not self.pending
                          and len(records) < PRESET_LIMIT and plan.core != '命运徽记')
            for slot, y in rows.items():
                if read_emblem(frame, y) != plan.core:
                    continue
                icons = card_features(frame, y)
                if same_icons(frame, y, icons) and (not fallback or slot == current):
                    fallback = (slot, icons)
            if fallback and not self.pending and (not can_create or getattr(self.task, 'require_emblem', False)):
                break
            if blank:
                if can_create and blank[1]['slot'] not in records and blank[1]['slot'] != current:
                    self.blank = blank[1]
                    actual = self._new_build(plan)
                    self._save(current, actual, records)
                    return actual
                break
            view = tuple(sorted((k, round(v, 2)) for k, v in rows.items()))
            still = still + 1 if view and view == last_view else 0
            if still >= 2:
                break
            last_view = view
            if attempt < 7:
                self._scroll_list(-3)
        if fallback:
            slot, icons = fallback
            # This is an observed card, not evidence of the planned dice tier.
            self._reuse(current, slot, icons, plan.core)
            return None
        if self.pending:
            raise _KeepCurrent('上次保存尚未核实')
        raise _KeepCurrent('未找到可复用的同徽记方案或可用空位')

    def _new_build(self, plan):
        self._new_slot()
        emblem, slots = self._pick_emblem(plan)
        self.task.info_set('配装', f'{emblem} · 选择方块')

        def require(wanted, owned):
            if Counter(wanted) - Counter(owned):
                raise _KeepCurrent('未识别到全部推荐装备')
            return list(wanted)

        pick_dice = (lambda owned: require(plan.dice, owned)) if plan else choose_dice
        pick_items = (lambda owned: require(plan.items, owned)) if plan else (lambda owned: choose_curios(owned, slots))
        dice, equipped = self._fill(DICE_TAB, pick_dice)
        if len(equipped) != 6 or Counter(equipped) != Counter(pick_dice(dice)):
            raise _KeepCurrent('未能复核六颗方块')
        self.task.info_set('配装', '选择收藏品')
        items, chosen = self._fill(CURIO_TAB, pick_items)
        if Counter(chosen) != Counter(pick_items(items)):
            raise _KeepCurrent('未能复核收藏品')
        actual = Plan.read(dict(core=emblem, dice=equipped, items=chosen, level=slots))
        if plan and actual != plan:
            raise _KeepCurrent('实际装备与目标不一致')
        return actual

    def _save(self, previous, actual, records):
        slot = self.blank['slot']
        if (not self._draft or self.pending or len(records) >= PRESET_LIMIT
                or slot == previous or slot in records):
            raise SetupError('未确认可保存的新方案')
        # Journal before the only persistent action. After saving, bind the new
        # card to this role before attempting a separate activation click.
        self._store(records, {**self.blank, 'build': actual.saved()})
        save = self._wait(MAIN, '完成调整', exact=True)
        self._click(*save.center(), after_sleep=1)
        self._draft = False
        self._wait(MAIN, '编辑', exact=True)
        frame = self._list_frame()
        y = slot_rows(self.task, frame).get(slot)
        if not y or not selected(frame, y) or read_emblem(frame, y) != actual.core:
            raise _KeepCurrent('新方案保存状态待核实')
        icons = card_features(frame, y)
        if not same_icons(frame, y, icons):
            raise _KeepCurrent('新方案图标不清楚')
        current = previous if self._find(MAIN, '使用方案', frame, exact=True) else self._current_slot()
        if current not in (previous, slot):
            raise _KeepCurrent('当前使用的方案不明确')
        records[slot] = {'slot': slot, 'build': actual.saved(), 'icons': icons}
        self._store(records)
        self._reuse(current, slot, icons, actual.core)

    def prepare(self, page):
        """Return True when the caller must verify challenge details again."""
        task = self.task
        task._verified_build = None
        opened = False
        confirmed = None
        try:
            plan = Plan.read(getattr(task, 'duel_build', None))
            records = self._records()
            active = getattr(task, '_duel_active', None)
            if active and len(active) == 3 and active[:2] == (self.profile, plan):
                frame = self._shot()
                if (active[2] and challenge_features(frame) == active[2]
                        and read_emblem(frame) == plan.core):
                    task._verified_build = plan
                    task.info_set('配装', f'沿用已核对的{plan.core}方案')
                    return False
            task._duel_active = None
            if (page.emblem == plan.core and (getattr(task, 'require_emblem', False)
                    or plan.core == '命运徽记') and not self.pending
                    and not any(Plan.restore(r['build']) == plan and r.get('icons') for r in records.values())):
                task.info_set('配装', f'沿用当前{plan.core}方案')
                return False
            task.info_set('配装', '检查装备方案')
            frame = self._shot()
            button = self._find((.015, .60, .18, .68), '装备调整', frame, exact=True)
            if not button or not self._find(DETAILS, '挑战详情', frame):
                raise SetupError('挑战详情发生变化，未打开配装')
            self._click(*button.center(), after_sleep=1.1)
            self._wait(MAIN, '编辑', exact=True)
            opened = True
            current = self._current_slot()
            if not current:
                raise _KeepCurrent('无法核对当前方案编号')
            confirmed = self._select(current, records, plan)
        except (_KeepCurrent, InvalidPlan) as exc:
            task.info_set('配装', f'{exc}，沿用当前方案')
        if opened:
            self._close_list()
            if confirmed:
                frame = self._shot()
                if read_emblem(frame) == confirmed.core:
                    task._duel_active = (self.profile, confirmed, challenge_features(frame))
                    task._verified_build = confirmed
        return opened
