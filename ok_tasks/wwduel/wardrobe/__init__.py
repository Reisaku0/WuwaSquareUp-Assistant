"""New-preset-only adaptation, 2026-12-30, of the grid reader and loadout controls from
KZHIWEI/ok-wuthering-waves, src/task/square_up/setup.py, licensed under AGPL-3.0.
https://github.com/KZHIWEI/ok-wuthering-waves/tree/320d7f1e7bf35075962e2e72c87f4e060f908c57

Only a verified blank preset may lead to the equipment editor. No edit, delete,
or replace action exists on the preset-list page.
"""
import re
from collections import Counter

import cv2

from .loadout import choose_dice, choose_curios, full_name

COLUMNS = (.0797, .1477, .2156, .2844)
MAIN = (.55, .75, .92, .92)
DICE_TAB, CURIO_TAB = (.115, .14), (.25, .14)
TAB_CORNER = {DICE_TAB: .06, CURIO_TAB: .3}
DETAILS = (.008, .02, .17, .10)
PICKING = (.06, .07, .35, .17)
NEW = (.1, .31, .45, .95)


class SetupError(RuntimeError):
    """A screen or an allowed transition could not be verified."""


class Gear:
    def __init__(self, task):
        self.task = task

    def _shot(self):
        frame = self.task.next_frame()
        if frame is None:
            raise SetupError('配装期间未收到画面')
        return frame

    def _find(self, region, text, frame=None):
        if frame is None:
            frame = self._shot()
        return next((b for b in self.task.ocr(*region, frame=frame, threshold=.52)
                     if text in ''.join(b.name.split())), None)

    def _wait(self, region, text):
        box = self.task.wait_until(lambda: self._find(region, text), time_out=5, refresh_frame=False)
        if not box:
            raise SetupError(f'未找到「{text}」，配装已停止')
        return box

    def _click(self, x, y, after_sleep=.55):
        self.task.executor.check_enabled()
        self.task.click(x, y, down_time=.08, after_sleep=after_sleep)

    def _tap(self, region, text, after=1):
        self._click(*self._wait(region, text).center(), after_sleep=after)

    def _close_list(self):
        self.task.send_key('esc', down_time=.08, after_sleep=1.15)
        self._wait(DETAILS, '挑战详情')

    def _new_slot(self, page):
        self._click(*page.build, after_sleep=1.1)
        self._wait(MAIN, '编辑')
        current = self._current_slot()
        if current:
            for _ in range(6):
                frame = self._shot()
                blank = self._find(NEW, '空白方案', frame)
                if blank:
                    self._click(*blank.center(), after_sleep=.8)
                    self._tap(MAIN, '新建方案')
                    self._wait(PICKING, '选择残象徽记')
                    return current
                self.task.scroll(.25, .6, -3)
                self.task.sleep(.65)
        self._close_list()
        return ''

    def _pick_emblem(self):
        # Bedrock is the first unlock. Fate is always available during onboarding.
        for key in 'd' * 8 + 'a' * 8:
            frame = self._shot()
            text = ''.join(b.name for b in self.task.ocr(.68, .09, .90, .19, frame=frame))
            text = ''.join(text.split())
            level = re.search(r'等级\D?([123])', text)
            name = next((s for s in ('深岩徽记', '命运徽记') if s in text), '')
            if name == '深岩徽记' or (name == '命运徽记' and key == 'a'):
                button = self._find((.80, .84, .985, .93), '下一步', frame)
                if button and not self._find((.65, .73, .98, .95), '未解锁', frame):
                    self._click(*button.center(), after_sleep=1)
                    self._wait(MAIN, '完成调整')
                    return name, int(level[1]) if level else 1
            if not self._find(PICKING, '选择残象徽记', frame):
                raise SetupError('已离开徽记选择页')
            self.task.send_key(key, down_time=.10, after_sleep=.7)
        raise SetupError('未能确认可用的深岩或命运徽记')

    def _cells(self):
        """Items on the left of the edit page: [(name, x, y, equipped)], from left to right and top to bottom."""
        frame = self._shot()
        if not self._find(MAIN, '完成调整', frame):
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
                        if number := re.search(r'\d\d', box.name):
                            return number.group()
            self.task.sleep(.4)
        return ''

    def prepare(self, page):
        """Create a single dedicated preset. Later runs respect the player's active choice."""
        task = self.task
        if task.config.get('_duel_preset'):
            task.info_set('配装', '沿用当前方案，不编辑已有方案')
            return False
        task.info_set('配装', '检查空白方案')
        previous = self._new_slot(page)
        if not previous:
            task.info_set('配装', '未确认空位，沿用当前方案')
            return True
        emblem, level = self._pick_emblem()
        task.info_set('配装', f'{emblem} · 选择方块')
        dice, equipped = self._fill(DICE_TAB, choose_dice)
        if len(equipped) != 6 or Counter(equipped) != Counter(choose_dice(dice)):
            raise SetupError('未能核对六颗方块，未保存方案')
        task.info_set('配装', '选择收藏品')
        _, curios = self._fill(CURIO_TAB, lambda items: choose_curios(items, level))
        save = self._wait(MAIN, '完成调整')
        # Set the guard before saving so a delayed acknowledgement or F9 cannot
        # cause a duplicate blank slot to be consumed on the next run.
        task.config['_duel_preset'] = '待核实'
        self._click(*save.center(), after_sleep=1)
        self._wait(MAIN, '编辑')
        task.config['_duel_build'] = [emblem, *equipped, *curios]
        for _ in range(3):
            use = self._find(MAIN, '使用方案')
            if not use:
                break
            self._click(*use.center(), after_sleep=1.15)
        slot = self._current_slot()
        if not slot or slot == previous:
            raise SetupError('新建方案已保存，未能确认启用')
        task.config['_duel_preset'] = slot
        task.info_set('配装', f'方案 {slot} · {emblem} · {len(curios)} 件收藏品')
        self._close_list()
        return True
