# 方块对决·命运博弈

云鸣潮简体中文任务，针对 OK-WW v4.0.3 和 16∶9 游戏画面。推荐 1920×1080，最低 1280×720。任务在本机识别云游戏画面，向该页面发送普通按键和鼠标操作。

## 运行

把 `ok_tasks` 中的入口脚本和 `wwduel` 目录放进 OK-WW 的 `working/ok_tasks`。使用 OK-WW 的浏览器设备，先进入云鸣潮大世界。

- 已经在游戏中时，可直接运行 `start.cmd`，按 F8 停止。它使用本机 OK-WW 附带的 Python 和当前游戏会话。其他安装位置需调整文件里的 APP 路径。此入口默认按对手自动推进，最多 64 场，按进度启用推荐配装。落败时若仍有剩余场次，会在原地核对同一位对手并最多重试一次，重试也占一场。
- 下次启动 OK-WW 后，也可在单次任务中运行「方块对决·命运博弈」。这里可以设置指定对手、难度、对局上限、选骰策略和可选的空位配装。停止使用 OK-WW 当前设置的开始／停止热键。
- 运行期间请避免手动操控或同时开启别的自动任务。脚本不购买云游戏时长，云游戏自身的在线计时仍会继续。

## 行为与限制

自动推进读取活动地图的等级、首胜勾和锁定标记。从命运等级 4 开始，先取米米、塞维尼、杰西卡和荒野行者的简单奖励，随后依次挑战布兰登、迪伦简单、乔伊斯和华宴侍者。再取德雷斯困难、热心的机械师困难和群山简单的奖励。按页清理其他场次，最后依次挑战布朗特、雷迪欧、灰脚、弗朗索瓦兹的困难档和曼弗雷德。困难首胜能同时取得简单奖励。五位对手提前打简单拿奖励，之后再补困难。43 人的 64 档共安排 48 场，等级 4 且已完成前三场挑战赛时还剩 45 场。只主动发起简单、困难、挑战赛。指定对手允许重打，执行一场后结束。仅当前对局可以接管正在进行的掷骰。

七页地图收录 43 名对手。识别七页地图模式只统计名单。只到挑战详情模式在开局前停下。寻路按追踪图标、距离、人物名和挑战交互键反馈移动。地形封闭、跨层、画面压缩、对话异常或出现未知确认框时可能暂停。可以从大世界、活动页、对手地图或挑战详情重新开始。

局内根据点数、可得分组合、当前生命、特殊效果和空掷风险选择结算或重投，并在操作后复核游戏计分。随机掷骰和识别误差会影响胜率。快捷入口默认按对手应用策略。原生任务允许选择保守、均衡或激进，也可关闭新建推荐配装。只有能核实的空位可以新建，任务最多登记七套方案，旧方案不覆盖。没有空位、缺装备或旧记录没有图标时保留当前方案，遇到不明确认框则暂停。指定对手时可使用单场推荐，自动推进按阶段复用方案以减少换装。建议从活动地图或大世界开始，直接从某名对手的挑战详情启动会先挑战此人。

## 离线模拟

输入「前置」查看四场对照，输入「前置 模拟」重跑五种挑战顺序。已打完前三场挑战赛和米米、塞维尼、杰西卡、荒野行者简单时，先打淘金客猎手简单拿翡翠，再打布兰登。5 级先打热心的机械师困难和迪伦困难，可用双翠蓝挑战乔伊斯。若优先五场全胜，先以单翠蓝打迪伦困难、乔伊斯，把机械师困难留到 7 级。迪伦只打困难一次，淘金客猎手困难仍要补。两条路线都按 48 场取得全部奖励。默认自动推进沿用原路线。

输入「布兰登 前置 复盘」查看逐掷选择。可加「双翠蓝」「无兑换」「录像」做对照。「乔伊斯 前置 后置」显示机械师留到 7 级的配装。摹造星声、烹饪声骸只按已经持有计算。录像对照使用画面中辨识出的装备，选取由模型执行。[翡翠掉落](https://www.bilibili.com/video/BV1ugUSz8EZ1/?p=23&t=2)、[4 级挑战机械师困难](https://www.bilibili.com/video/BV1qJUrznEpP/?p=3&t=124)、[双翠蓝实录](https://www.bilibili.com/video/BV1qJUrznEpP/?p=3&t=866) 和 [塔希娅规则](https://www.bilibili.com/video/BV1ugUSz8EZ1/?p=43&t=35) 用于核对。越级挑战 8 级困难只做假设分析。

在命令行运行 `offline.cmd 前置 --samples 60000` 复测。每轮固定同一组对手假设，各场按对手编号独立掷骰，全胜要求每场一次通过。五场比较只计猎手、布兰登、机械师、迪伦和乔伊斯，机械师后置时假定已通过中间的升级挑战。清图对照从猎手起至布兰登止，场数不同。单场复测可用 `offline.cmd 布兰登 --early --samples 900000` 或 `offline.cmd 布兰登 --variant 双翠蓝 --trace`。在 simulator 目录执行 `python endgame.py --early 输出目录` 重建五张离线决策表。

运行 `offline.cmd` 查看全部路线。输入「商店」查看五场首战对照。输入「布兰登 商店 复盘」查看逐掷过程，也可输入「乔伊斯 商店 模拟」重新抽样。商店模式只假设已经持有对应装备，不读取账号、不兑换，未改变自动推进和无兑换路线。输入「六场」对照本次重点优化的对手、首战与最多两场的结果。输入姓名或路线序号查看配装与打法，输入 `曼弗雷德 复盘` 显示双方每次掷骰、选取和结算，输入 `杰西卡困难 模拟` 重新抽样。离线入口只读取本地文件，不会连接游戏。使用本机 Python、NumPy 和 PowerShell 7 自带的 .NET 编译器。

```powershell
.\offline.cmd 商店
.\offline.cmd 布兰登 --shop --samples 900000
.\offline.cmd 弗朗索瓦兹困难 --shop --trace
.\offline.cmd 六场
.\offline.cmd 布兰登 --samples 150000
.\offline.cmd 曼弗雷德 --trace --seed 1850321071
.\offline.cmd 杰西卡 --mode 困难 --special --samples 3000
```

`--custom` 接受本地 JSON 文件，字段为 core、dice、items、rank 和 style。使用完整中文名称、六颗方块、当前等级已开放的收藏品格数。示例配装见 `ok_tasks/wwduel/strategy.json` 每条记录的 build。手动自选须自行满足拥有条件。路线搜索会按奖励获取顺序筛选装备。

商店模式按原路线前置奖励，额外允许一颗暗绿及便携炊具、噩梦泳圈、自律机兵、烹饪声骸、摹造星声。未确认收藏品各自的解锁门槛。[柜台画面](https://www.bilibili.com/video/BV17zS5z2Eai/?t=20)显示摹造星声售价 25 旧瓶盖。[暗绿方块画面](https://www.bilibili.com/video/BV1qJUrznEpP/?p=1&t=218)显示累计获得 1,200 才解锁，售价 50。路线统计只计首胜奖励，其他途径及已有余额没有计入。

商店复验每个方案首战 90 万局，三组对手假设各 30 万，原配装和推荐配装使用相同种子。决策表按离散血量和分数估算后续获胜概率，实际对局仍逐掷结算。布兰登区分灵药已造成的直伤和空掷会损失的分数。乔伊斯按回合奇偶、阶段和回血决策，对手热量采用抽样估计。弗朗索瓦兹计入双方行动结束的生命损失。塔希娅的双暗绿另训练一张专用表进行对照。表格只包含模型结果，未验证云端识别、输入时延或真实对局胜率。

在 `simulator` 目录依次运行 `shop_search.py`、`shop_fit.py`、`shop_check.py`，分别传入相同的 `--work` 目录即可复算。最后一步默认写入工作目录的 `shop.json`。三个预计算文件随模拟器提供，独立重建可用 `python endgame.py --shop 工作目录`，不会覆盖原来的塔希娅表。

第三版保留旧路线的场数。米米和塞维尼简单首胜后，使用聚响打一轮杰西卡、荒野行者。取得虹色糖果后再打布兰登。先完成能获得深空、铸铁和不稳节律的关卡，布朗特、雷迪欧与灰脚再共用一套方案。弗朗索瓦兹等移动电话解锁后和曼弗雷德共用最后一套。装备全部取自初始库存与先前首胜奖励，脚本不会购买柜台物品。

复算第三版时先用 endgame.py 构建塔希娅的血量与剩骰查找表。依次执行 simulator 中的 six_gear.py、six_trials.py、six_tune.py、six_combos.py、six_freeze.py 和 holdout.py，均传入同一个已创建的 `--work` 目录。最后一步传入 `--focus --seed 1078206541 --samples 150000`，可用 `--output` 指定文件。focus_baseline.json 为第二版冻结的装备与参数。六场按相同对手情景、独立掷骰重试一次，只有首战未胜的样本计入重试次数。塔希娅的查找表按 500 点我方生命、200 点敌方生命和 50 分的网格近似计算，使用禁徽记场地和暗金、双黑曜、双翠蓝、暗绿这一组合。其他数值策略按剩余方块、阶段和血量比较继续投掷的收益及达标概率。若方块池无法核实，则不能依赖专属表。

要重新计算第二版策略，在 simulator 中依次执行 specialize.py、race.py、polish.py、stages.py、hardcases.py、finish.py、pressure.py、refine.py、pace.py 和 holdout.py。各步均传入同一个已创建的 `--work` 目录。第二版复算默认在工作目录写入 legacy-v2.json，可用 `--output` 写入其他路径。previous.json 保留原路线配装和策略作为对照。仅在修改计分规则时先运行 rebuild.py 重建重投表和本地数值引擎的输入表。

固定每个对手的可用装备后，比较不同的选取顺序、当前生命、敌方剩余阶段、连击前后的重投阈值。在同一版模型下，新旧方案使用相同种子复验。第三版每种方案 150,000 局，第二版每种方案 90,000 局。相同输入只跑一次。结果衡量单场首战胜率，未测量地图移动和云游戏延迟。第二版自动推进复用六套装备，指定单场时可能推荐其他已解锁的装备。手动选择固定风格或数值计算失败时，脚本会使用普通选骰策略。

局内按双方交替行动推演，处理空掷、连击、直伤、回血、阶段生命和 42 条场地规则。初始库存按本次已知的初始方案，初始骰子不同会影响前期结果。三个情景等权，分别为参考配装、加强对手决策、改变未知装备及阶段叠加时机。用户可用 `--scenario 0`、`1`、`2` 单独计算。未获得完整对手 AI、共用图标的方块品级、不夜的随机任务和部分叠加结算顺序，相关效果使用近似模型。训练排除依赖未知任务的不夜徽记。最终统计适用于模型，无法保证连胜。模拟和实时脚本共用计分规则、重投期望表和策略参数。快速批量模拟近似计算部分混合组合和后续收益，实时脚本以屏幕可选组合、实际得分及生命为准。

## 来源与许可

本项目采用 AGPL-3.0，见 LICENSE.txt。装备逻辑改编自 [KZHIWEI 的方块对决任务](https://github.com/ok-oldking/ok-wuthering-waves/pull/1977)。计分、决策、识别模型和模板改编自 [Ryshcyn/ok-cube-duel](https://github.com/Ryshcyn/ok-cube-duel)，保留 MIT 许可和署名，见 `ok_tasks/wwduel/cube/LICENSE`。

第三版重点核对了[布兰登的三级共舞及赝作星声](https://www.bilibili.com/video/BV171UyzcEab/?t=22)、[布兰登阶段血量](https://www.bilibili.com/video/BV1FmU2zqEVY/?t=1786)、[塔希娅禁用徽记与收藏品](https://www.bilibili.com/video/BV1ugUSz8EZ1/?p=43&t=49)、[乔伊斯阶段规则](https://www.bilibili.com/video/BV1ugUSz8EZ1/?p=30&t=18) 和[灰脚困难装备](https://www.bilibili.com/video/BV1qJUrznEpP/?p=3&t=1950)。灰脚第一件收藏品按画面推测为单车模型。游戏对手的具体决策阈值未公开。

路线与操作对照了 [锦的速刷顺序](https://www.bilibili.com/video/BV1nyU2zzE6N/)、[速通攻略](https://www.bilibili.com/video/BV1qJUrznEpP/)、[保留暗金的选骰示范](https://www.bilibili.com/video/BV16jUrzpEnf/?t=173)、[六套配装](https://www.bilibili.com/video/BV1bK2GzSEnw/?t=142)、[聚响计分表](https://www.bilibili.com/video/BV12WSxzxEE7/?p=34&t=45)、[共舞计分表](https://www.bilibili.com/video/BV12WSxzxEE7/?p=35&t=43)、[全关卡实录](https://www.bilibili.com/video/BV12WSxzxEE7/) 和 [云鸣潮插件演示](https://www.bilibili.com/video/BV1zVSVzyEyc/)。名单和级别核对了 [活动图鉴](https://nod.wiki/zh-cn/wuthering-waves/wiki/dice?tab=rivals)、[难度与等级说明](https://nod.wiki/zh-cn/wuthering-waves/wiki/dice?tab=rules)、[特殊效果表](https://nod.wiki/zh-cn/wuthering-waves/wiki/dice?tab=weather)、[米米困难实战](https://www.bilibili.com/video/BV1XqS7zyEFJ/) 与 [DiceGame 数据表](https://github.com/Arikatsu/WutheringWaves_Data/tree/4.0/BinData/DiceGame)。
