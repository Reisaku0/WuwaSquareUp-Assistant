# 方块对决·命运博弈

云鸣潮简体中文任务，针对 OK-WW v4.0.3 和 16∶9 游戏画面。推荐 1920×1080，最低 1280×720。任务在本机识别云游戏画面，向该页面发送普通按键和鼠标操作。

## 运行

把 `ok_tasks` 中的入口脚本和 `wwduel` 目录放进 OK-WW 的 `working/ok_tasks`。使用 OK-WW 的浏览器设备，先进入云鸣潮大世界。

- 已经在游戏中时，可直接运行 `start.cmd`，按 F8 停止。它使用本机 OK-WW 附带的 Python 和当前游戏会话。其他安装位置需调整文件里的 APP 路径。此入口默认自动推进，最多三场，使用当前装备。落败时若仍有剩余场次，会在原地核对同一位对手并最多重试一次，重试也占一场。
- 下次启动 OK-WW 后，也可在单次任务中运行「方块对决·命运博弈」。这里可以设置指定对手、难度、对局上限、选骰策略和可选的空位配装。停止使用 OK-WW 当前设置的开始／停止热键。
- 运行期间请避免手动操控或同时开启别的自动任务。脚本不购买云游戏时长，云游戏自身的在线计时仍会继续。

## 行为与限制

自动推进读取活动地图的等级、首胜勾和锁定标记。优先挑战前三位守关者，再安排米米和威吉老妈的困难场、杰西卡的简单场，随后继续挑战和补首胜。只主动发起简单、困难、挑战赛。指定对手允许重打，执行一场后结束。仅当前对局可以接管正在进行的掷骰。

七页地图收录 43 名对手。识别七页地图模式只统计名单。只到挑战详情模式在开局前停下。寻路按追踪图标、距离、人物名和挑战交互键反馈移动。地形封闭、跨层、画面压缩、对话异常或出现未知确认框时可能暂停。可以从大世界、活动页、对手地图或挑战详情重新开始。

局内根据点数、可得分组合、当前生命、特殊效果和空掷风险选择结算或重投，并在操作后复核游戏计分。随机掷骰和识别误差会影响胜率。新建推荐配装默认关闭，打开时只使用可确认的空方案，后续保留玩家选择。

## 来源与许可

本项目采用 AGPL-3.0，见 LICENSE.txt。装备逻辑改编自 [KZHIWEI 的方块对决任务](https://github.com/ok-oldking/ok-wuthering-waves/pull/1977)。计分、决策、识别模型和模板改编自 [Ryshcyn/ok-cube-duel](https://github.com/Ryshcyn/ok-cube-duel)，保留 MIT 许可和署名，见 `ok_tasks/wwduel/cube/LICENSE`。

路线与操作对照了 [锦的速刷顺序](https://www.bilibili.com/video/BV1nyU2zzE6N/)、[速通攻略](https://www.bilibili.com/video/BV1qJUrznEpP/)、[全关卡实录](https://www.bilibili.com/video/BV12WSxzxEE7/) 和 [云鸣潮插件演示](https://www.bilibili.com/video/BV1zVSVzyEyc/)。名单和级别核对了 [活动图鉴](https://nod.wiki/zh-cn/wuthering-waves/wiki/dice?tab=rivals) 与 [DiceGame 数据表](https://github.com/Arikatsu/WutheringWaves_Data/tree/4.0/BinData/DiceGame)。
