"""Build the offline CN 4.0 match list from local DiceGame and rival-page snapshots.

Usage: python -B build_catalog.py DIRECTORY
DIRECTORY contains npc.json, dicegamedungeongroup.json, dicegamedungeon.json,
dicegamerank.json and the zh-cn nod.wiki dice?tab=rivals page as rivals.html.
The runtime needs only catalog.json. No account, network or game client is used.
"""
from collections import Counter
from html import unescape
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
TASKS = HERE.parent / "ok_tasks"
sys.path.insert(0, str(TASKS))
from wwduel.rivals import ROSTER, match_name


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def require(valid, label):
    if not valid:
        raise ValueError(f"Unexpected snapshot data: {label}")


def read_rewards(path):
    """Use the numeric NPC ID and tier, not the page's display order."""
    rules = read_json(TASKS / "wwduel/cube/data/fatedice_rules.json")
    items = {v["id"]: v["name"] for k in ("dice", "core_badges", "badges") for v in rules[k]}
    modes = {"首胜奖励": "挑战赛", "简单 · 首胜奖励": "简单", "困难 · 首胜奖励": "困难"}
    html = path.read_text(encoding="utf-8-sig")
    cards = re.findall(r'<article class="wd-card" id="dice-(\d+)"[^>]*>(.*?)</article>', html, re.S)
    rewards = {}
    for code, card in cards:
        name = re.search(r"<h4>([^<]+)</h4>", card)
        require(name, code)
        rival = match_name(unescape(name[1]))
        require(rival in ROSTER, name[1])
        for label, loot in re.findall(
            r'<div class="wd-prizes"><small>([^<]+)</small><div class="wd-loot">(.*?)</div>', card, re.S
        ):
            key = (int(code), modes[label])
            require(key not in rewards, key)
            prizes, star, caps = [], 0, 0
            chips = re.findall(
                r'<a class="wd-chip" [^>]*href="([^"]+)"><img[^>]*><span>([^<]+)</span><strong>×(\d+)</strong>',
                loot
            )
            require(chips and len(chips) == loot.count('class="wd-chip"'), key)
            for href, item, qty in chips:
                item, qty = unescape(item), int(qty)
                require(0 < qty < 1000, item)
                if item == "星声" and "/items/3#" in href:
                    star += qty
                elif item == "「旧瓶盖」" and "/items/44010072#" in href:
                    caps += qty
                else:
                    found = re.search(r"focus=(\d+)#dice-\1$", href)
                    require(found and items.get(int(found[1])) == item, (key, item))
                    prizes.extend([item] * qty)
            rewards[key] = (rival, prizes, star, caps)
    require(len(cards) == 43 and len(rewards) == 64, "reward coverage")
    return rewards


def build(src):
    rewards = read_rewards(src / "rivals.html")
    rank_info = sorted(read_json(src / "dicegamerank.json"), key=lambda x: x["RankLevel"])
    ranks = [dict(level=r["RankLevel"], hp=r["HpMaxDescParam"], slots=r["UnlockBadgeSlot"],
                  cap=r["CoreBadgeMaxLevel"]) for r in rank_info]
    require([r["level"] for r in ranks] == list(range(1, 9)), "ranks")
    # 201 and 1008 are not displayed on the event map and have SortIndex 99.
    npcs = sorted((n for n in read_json(src / "npc.json") if n["Id"] not in (201, 1008)),
                  key=lambda n: (n["ListId"], n["SortIndex"]))
    require(len(npcs) == len(ROSTER) == 43, "NPC count")
    battles = {d["Id"]: d for d in read_json(src / "dicegamedungeon.json")}
    groups = {}
    for group in read_json(src / "dicegamedungeongroup.json"):
        if group["ChallengeType"] not in (0, 1) or group["NpcId"] in (201, 1008):
            continue
        key = (group["NpcId"], group["ChallengeType"])
        require(key not in groups and not group["ChallengeCostItemId"], key)
        groups[key] = group

    matches = []
    for index, (npc, rival) in enumerate(zip(npcs, ROSTER.values()), 1):
        code = npc["Id"]
        require(npc["ListId"] == rival.page and npc["SortIndex"] == index, rival.name)
        require(npc["IsBoss"] == rival.main, rival.name)
        for hard, rank in enumerate((rival.level, rival.hard)):
            if not rank:
                continue
            mode = "困难" if hard else rival.normal
            name, prizes, star, caps = rewards.pop((code, mode))
            require(name == rival.name, (code, mode, name, rival.name))
            group = groups.pop((code, hard))
            instance, = group["InsList"]
            d = battles[instance]
            require(d["GroupId"] == group["Id"] and not d["ChallengeCostItemId"], instance)
            require(d["Rank"] == rank and d["EnemyHpList"] and min(d["EnemyHpList"]) > 0, instance)
            matches.append(dict(name=name, page=rival.page, row=rival.row, mode=mode, npc=code,
                                id=instance, rank=rank, hp=d["EnemyHpList"], weather=d["WeatherId"],
                                max_hot=d["NpcMaxHotDice"], rewards=prizes, star=star, caps=caps,
                                recommended=group["RecommandRank"], unlock=group["UnlockCondition"],
                                scene=group["SceneType"], drop=group["FirstClearDropId"]))
    require(not rewards and not groups and len({m["id"] for m in matches}) == 64, "unmapped stages")
    return {"ranks": ranks, "matches": matches}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    catalog = build(Path(sys.argv[1]))
    dest = HERE / "catalog.json"
    dest.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rows = catalog["matches"]
    print(len(rows), dict(Counter(row["mode"] for row in rows)), "stars", sum(row["star"] for row in rows))
