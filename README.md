<div align="center">

# 掷个大的！

**云鸣潮「方块对决·命运博弈」的全自动助手**<br>
自己找对手 · 自己配装 · 自己掷骰 · 自己领奖励

Windows 10 / 11（64 位），免费，仅供个人学习交流。<br>
作者：B 站 [**零酱Reisaku**](https://space.bilibili.com/180610935)

[**⬇ 下载最新版**](../../releases/latest) · [问题反馈](../../issues) · [开发说明](doc/开发说明.md)

网盘下载：[夸克网盘](https://pan.quark.cn/s/3c576657de2d) · [百度网盘](https://pan.baidu.com/s/1cckIAcwRv_5TH_RenzsrAw?pwd=knab) · [迅雷云盘](https://pan.xunlei.com/s/VPAGuAsHg8n3B45vhjXcceukA1?pwd=y87s)

</div>

<p align="center"><img src="doc/main.png" alt="主窗口：选一条路线，点开始" width="760"></p>

选一条路线，点「开始」，剩下的它自己来。2027 年 1 月 1 日用新号从 0 开始实测，43 位对手首战全部打赢，用了 4 小时 21 分。测试时边跑边修过路线，所以不保证每台电脑都能从头到尾不用管。

## 开始前先做三件事

1. **做完活动任务「方块对决·命运博弈」。** 联觉等级到 14 级，并在潮汐任务「锈骨的挽歌」里抵达旧伊甸，或抵达水牛岩后再离开，就能接到。跟曼弗雷德打完三局教学，才能自由找人挑战。
2. **开好新联邦的传送点。** 助手会传送、飞行、走到对手面前，但不做探索。附近没有传送点时只能绕远路，也更容易走不到。
3. **调好云鸣潮的画面。** 60 帧，画质选「均衡」，关闭「全局滤镜」。助手靠看画面认人、认路、认牌，滤镜会改变颜色。

## 下载和第一次打开

1. 下载 `WuwaSquareUp-Assistant-win-x64.zip`（约 490 MB），**全部解压**到任意文件夹。
2. 双击「掷个大的！.exe」。第一次打开要准备运行文件，再下载一个专用浏览器（约 210 MB），请留出 2 GB 左右的空间。
3. 选一条路线，决定是否开启「自动跑图」，点「开始」。检查还没完成时可以先点开始。换路线后需重新点一次。
4. 在弹出的专用浏览器里登录云鸣潮。这一步只能你本人来，登录信息只存在你自己的电脑上。登录好后，助手会自己接着做。

> [!TIP]
> **看到「Windows 已保护你的电脑」？** 这是个人做的免费工具，没有买代码签名。点「更多信息」→「仍要运行」。只从本页或本页列出的网盘下载，可以用发布页上的校验码核对。

**专用浏览器下载失败？** 1.2.3 会先用国内镜像，失败自动换源，并校验文件。在用 1.2.2 可以打开原网盘的 1.2.2 文件夹，下载「仅在专用浏览器下载失败时使用」的修复包，全部解压后双击「双击修复.cmd」，完成后再打开助手。

云游戏在线会消耗时长。任务结束会停止操作并保留云游戏，请自行关闭窗口。

## 选哪条路线

| 路线 | 适合谁 | 从头打大约多久 |
| --- | --- | --- |
| **快速拿满奖励**（推荐） | 43 人首胜和 30 级秘藏，可能跳过部分困难和徽记 | 4–5 小时 |
| **全图首胜** | 64 档首胜和 30 级秘藏，直赢困难同时算简单首胜 | 4.5–5.5 小时 |
| **全部任务** | 另补齐六项徽记、60 胜及收集任务 | 5–6 小时 |

**已经打过一半？** 直接选想达到的目标。读完进度点「对比三条路线」，能看到各自还差什么、大约几局、多久。估算含失败重试，不含排队和玩家操作。换目标先停止再开始，助手会重新读游戏记录。三条路线都不兑换旧瓶盖、不押注。

**只想补曼弗雷德的徽记？** 选「全部任务」，关闭「自动跑图」。等战报推荐下一位后，直接走到曼弗雷德身边。看到挑战提示就松手，助手会核实缺项、配装、开局和重试。本桌结束后按 F8 停下，未领的奖励自行领取。如果整条路线都完成了，助手会统一领奖。

**自己跑图**时可以换顺序。战报里的下一位是建议，走到任何已解锁且有用的对手身边都可以。若名字被挡住，调一下视角或自己按 F 进入挑战详情。想让助手接着跑，重新打开「自动跑图」即可。

## 打的时候看哪里

<img src="doc/panel.png" alt="实时战报小窗" width="300" align="right">

- **战报小窗**放在游戏旁边，写着现在在找谁、还有多远、这把怎么打、打赢了几位。可以缩到右下角托盘，不影响任务。
- **想停就按 F8**，或者点「停止」。
- **想临时带路**，自动跑图时按 F9，带到战报指定的对手旁。想自由换人，关闭「自动跑图」。
- **战报显示暂停**，按提示处理，再按 F9 重新核对。若八个方案位已满，按需手动空出一个位置。助手不会改写玩家自建方案。
- **云游戏排队**会一直等。提示选择队列时自己选，选完自动继续。助手不会替你确认花费库币，遇到时长耗尽请本人处理或按 F8 停止。
- **它停下来了**，窗口会写明出了什么事、要你做什么。还是不行，就到「遇到问题」里导出记录，发到[问题反馈](../../issues)。记录里没有登录信息、截图和游戏存档。

<br clear="right">

## 常见问题

**会占用我的鼠标键盘吗？** 不会。它操作的是自己那个独立浏览器，你可以做别的事。别在其他地方登录同一个游戏账号。

**本地客户端能用吗？** 不能，只支持云鸣潮，简体中文。

**会不会封号？** 它只看画面、模拟点击，不读内存，也不改游戏文件。但库洛的公平运营声明明确反对使用第三方工具和自动脚本，查到可能会扣除收益或封号。用不用请自己判断，风险自己承担。

**怎么删干净？** 关掉助手和专用浏览器，删掉解压出来的文件夹，再删掉 `%LOCALAPPDATA%\WuwaBlockDuel`。这个文件夹里有你的登录信息，不要发给别人。

## 来源与致谢

这个工具站在几位作者的肩膀上，感谢他们把成果开源。遇到本工具的问题，请在本仓库反馈，不要去打扰他们。

| 项目 | 作者 | 用在哪里 | 许可 |
| --- | --- | --- | --- |
| [OK-WW](https://github.com/ok-oldking/ok-wuthering-waves) v4.0.3 | ok-oldking 与贡献者 | 云游戏操作、自动战斗、画面识别，本工具在它的基础上二次开发 | AGPL-3.0 |
| [ok-script](https://github.com/ok-oldking/ok-script) 3.0.37（[官网](https://ok-script.com/)） | ok-oldking | 自动化框架 | Apache-2.0 + Commons Clause 及附加条款 |
| [方块对决任务](https://github.com/ok-oldking/ok-wuthering-waves/pull/1977) | [KZHIWEI](https://github.com/KZHIWEI) | 自动配装，有改动 | AGPL-3.0 |
| [ok-cube-duel](https://github.com/Ryshcyn/ok-cube-duel) v1.2.5 | [Ryshcyn](https://github.com/Ryshcyn) | 计分、选骰、骰子和数字识别，有改动 | MIT |

其他组件、字体和各自的许可原文见 [THIRD_PARTY_NOTICES.txt](desktop/notices/THIRD_PARTY_NOTICES.txt)，软件里点「关于」也能看到。

- 本项目以 [AGPL-3.0](LICENSE.txt) 开源，源码在本仓库，安装包里也附了一份。你可以修改和转发，请保留全部署名和许可，改过的版本同样要开源。
- OK-WW 的作者声明「仅供个人学习与交流使用，请勿用于任何商业或营利性目的」，ok-script 的许可不允许出售。**本工具免费，请勿售卖、代跑收费或用于其他营利。花钱买到的都是别人转卖的。**
- 本项目是玩家自制，与库洛游戏、OK-WW 和上面各位作者都没有隶属关系。游戏名称、图标、画面和角色形象的权利归库洛游戏等权利人，不在开源许可的范围内。权利人如有异议，请在[问题反馈](../../issues)提出，会尽快处理。

<details>
<summary>核对规则和打法时参考过的视频与资料</summary>

第三版重点核对了[布兰登的三级共舞及赝作星声](https://www.bilibili.com/video/BV171UyzcEab/?t=22)、[布兰登阶段血量](https://www.bilibili.com/video/BV1FmU2zqEVY/?t=1786)、[塔希娅禁用徽记与收藏品](https://www.bilibili.com/video/BV1ugUSz8EZ1/?p=43&t=49)、[乔伊斯阶段规则](https://www.bilibili.com/video/BV1ugUSz8EZ1/?p=30&t=18) 和[灰脚困难装备](https://www.bilibili.com/video/BV1qJUrznEpP/?p=3&t=1950)。灰脚第一件收藏品按画面推测为单车模型。游戏对手的具体决策阈值未公开。

路线与操作对照了 [锦的速刷顺序](https://www.bilibili.com/video/BV1nyU2zzE6N/)、[速通攻略](https://www.bilibili.com/video/BV1qJUrznEpP/)、[保留暗金的选骰示范](https://www.bilibili.com/video/BV16jUrzpEnf/?t=173)、[六套配装](https://www.bilibili.com/video/BV1bK2GzSEnw/?t=142)、[聚响计分表](https://www.bilibili.com/video/BV12WSxzxEE7/?p=34&t=45)、[共舞计分表](https://www.bilibili.com/video/BV12WSxzxEE7/?p=35&t=43)、[全关卡实录](https://www.bilibili.com/video/BV12WSxzxEE7/) 和 [云鸣潮插件演示](https://www.bilibili.com/video/BV1zVSVzyEyc/)。名单和级别核对了 [活动图鉴](https://nod.wiki/zh-cn/wuthering-waves/wiki/dice?tab=rivals)、[难度与等级说明](https://nod.wiki/zh-cn/wuthering-waves/wiki/dice?tab=rules)、[特殊效果表](https://nod.wiki/zh-cn/wuthering-waves/wiki/dice?tab=weather)、[米米困难实战](https://www.bilibili.com/video/BV1XqS7zyEFJ/) 与 [DiceGame 数据表](https://github.com/Arikatsu/WutheringWaves_Data/tree/4.0/BinData/DiceGame)。

</details>
