"""Loadout selection for the Bedrock single-die build on the Chinese client.

The paired and legendary constraints follow KZHIWEI's Square Up loadout.py
(AGPL-3.0, PR 1977). Names and limits follow the event data in ok-cube-duel.
"""
from collections import Counter

RED = {'暗金方块', '桂冠方块', '星痕方块', '熔浆方块', '纯金方块'}
PAIRS = {'黑曜方块', '紫晶方块·一', '紫晶方块·二', '烟色方块'}
DICE = (
    '暗金方块 黑曜方块 暗绿方块 翠蓝方块 翡翠方块·一 瑰盐方块·一 青金方块·一 '
    '铸铁方块·一 铸铁方块·二 瑰盐方块·二 乌木方块 深空方块 靛青方块 青金方块·二 '
    '橙红方块 桂冠方块 翡翠方块·二 紫晶方块·二 紫晶方块·一 铅灰方块 深紫方块 '
    '浅绿方块 深黄方块 星痕方块 钻石方块·一 钻石方块·二 黄玉方块·一 黄玉方块·二 '
    '卵石方块·一 卵石方块·二 变彩方块·一 变彩方块·二 灰岩方块·一 灰岩方块·二 '
    '玛瑙方块·一 玛瑙方块·二 熔浆方块 纯金方块 烟色方块 苍白方块'
).split()
CURIOS = (
    '机兵模型 旧闹钟 气泡陷阱 仿制长剑 微缩世界 口袋相机 棱镜碎片 虹色糖果 赤红钥匙 '
    '含虫琥珀 晶体阵列 单车模型 愚人之船 萃能晶体 便携燃料 不稳节律 激励之手 '
    '未成熟的炸药苞 便携炊具 多功能刀具 噩梦泳圈 收录仪 移动电话 随身听 自律机兵 '
    '烹饪声骸 摹造星声 巨角猎号 静滞外壳 流光暂星 珠光贝母 偏斜裂隙 燃灭引灯 黄铜钥匙 '
    '澈电晶体 噩梦凝质 蚀刻圆盘 采样瓶 烁金晶体 库洛洛模型 超速罚单 沉梦安瓿 深紫胞囊 '
    '赝作星声 深洋渔获 噩梦裂隙 板状珊瑚'
).split()


def full_name(text, special=False):
    """Restore clipped names, distinguishing the two tiers by their rarity strip."""
    text = ''.join(text.split()).strip('·.…')
    if text in DICE or text in CURIOS:
        return text
    if text + '·二' in DICE:
        return text + ('·一' if special else '·二')
    options = [s for s in CURIOS if len(text) >= 4 and s.startswith(text)]
    return options[0] if len(options) == 1 else ''


def choose_dice(names):
    """Prefer a copied face, paired Obsidian, two Forest and a Turquoise."""
    owned, selected, spare = Counter(names), [], []
    for item in DICE:
        if item in RED and RED.intersection(selected):
            continue
        count = min(owned[item], 6 if item == '苍白方块' else 1 if item in RED else 2)
        if item in PAIRS and (count < 2 or len(selected) > 4):
            spare.extend([item] * count)
        else:
            selected.extend([item] * count)
        if len(selected) >= 6:
            break
    return (selected + spare)[:6]


def choose_curios(names, slots):
    return [name for name in CURIOS if name in names][:slots]
