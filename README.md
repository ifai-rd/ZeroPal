# 零伴 ZeroPal · 影之刃零 AI 飞行陪伴精灵

一位会跟着你飞、会说话、会吐槽、会帮你查攻略的 AI 伙伴。语音识别、大模型、语音合成都能跑在你自己的电脑上，不用注册账号，也不花钱。

![三个精细模型：奥瑞莉、薇莉瑟、Yolumo](docs/looks.jpg)

> **AI 助手（Agent）请先读 [AGENTS.md](AGENTS.md)**：怎么跟玩家介绍、怎么一条条命令装好、出问题怎么查，都在里面。
> 人自己装，看下面的[安装](#安装)。

## 她能做什么

- **跟着你飞**：在你身边飞，跑起来贴身跟上，战斗时自己让开视野，过场动画时自动隐身。
- **陪你说话**：按住 `` ` ``（数字 1 左边那个键）说话，松开后她用语音回答，头顶同时出字幕。
- **看得懂游戏**：知道你的血量、在哪张图、在打哪个 Boss、这次死了几次。你死了、残血了、打赢了，她都会接话。
- **帮你查攻略**：问“这个 Boss 怎么打”，她先翻自带的攻略，再联网搜；查不到就老实说不知道。
- **记得住你**：累计死亡数、打过的 Boss、你让她记住的事，下次开游戏还在。
- **声音像真人**：自带一男一女两个 GPT-SoVITS 声音，装好 GPT-SoVITS 就能用；不装也有 Kokoro 的一百来个中文声音可选。
- **全都能换**：性格、声音、外形各自独立，设置页里点点鼠标就能改。

默认角色叫**奥瑞莉**：女王性格，高傲、毒舌、护短，叫你“仆人”，你得叫她“主人”或“女王”。另外自带两个角色：“奶蛙”（圆滚滚的小怪物蛙，说话像走南闯北的老江湖大叔）和“猫主子”（傲娇橘猫），也可以自己写一个。

![游戏里的样子](docs/ingame.jpg)

全部功能和按键见 [使用说明](docs/使用说明.md)。

## 需要什么

- Windows 10/11，Steam 版《影之刃零》
- 显卡建议 8GB 显存以上。显存小的话，可以用更小的模型、远程 AI 接口，或者完全不用大模型的“省显卡模式”
- 大约 10GB 硬盘空间；想用 GPT-SoVITS 声音，再留 25GB

## 安装

两种装法选一种，大约 20 分钟，大部分时间在下载模型。

### 让 AI 助手帮你装

电脑上有能运行命令的 AI 助手（DeepSeek、Claude Code、Codex、Cursor 等），先退出游戏，再把这句话发给它：

```
帮我在这台电脑上装好零伴：https://github.com/ifai-rd/ZeroPal 。先读仓库里的 AGENTS.md，照着做，装到 D:\ZeroPal。
```

以后出了问题，在 `D:\ZeroPal` 里打开它，说“零伴出问题了，帮我查一下”，再说清楚现象就行。

### 自己装

1. 点页面上的 Code → Download ZIP，或者到 [Releases](https://github.com/ifai-rd/ZeroPal/releases) 下载 `ZeroPal-vX.Y.Z.zip`
2. 解压到**全英文路径**，比如 `D:\ZeroPal`
3. 退出游戏，双击 **`install.bat`**

它会先检查你的电脑（显卡、内存、硬盘、麦克风、网络、游戏），按显存挑合适的大模型，再一步步带你装完，三个精细模型也会一起放进游戏。每一步都会先问你，下载大文件前会说清楚有多大；国内网络会自动换成国内的下载源。

只想看看电脑够不够，双击 **`check_pc.bat`**，它什么都不装。

装完以后：双击 `companion\start.bat` 启动陪伴程序，再开游戏读档，几秒后她就会飞到你身边。想让她的声音更像真人，看 [GPT-SoVITS 声音](docs/使用说明.md#gpt-sovits-声音推荐)。哪一步卡住了，看 [安装说明](docs/安装说明.md) 和 [排错](docs/排错.md)。

## 换形象，或者自己做一个

设置页（双击 `companion\settings.bat`）的“形象”里可以直接换：

| 类型 | 有哪些 |
|---|---|
| 精细模型 | 奥瑞莉、薇莉瑟、Yolumo。有真骨骼，会眨眼，头发和裙摆会飘 |
| 简单模型 | 阿萤、纸鹤、灯笼妖、小剑灵、团雀、小橘 |

想要自己的形象，有四条路，从易到难：

| 你手上有什么 | 怎么做 |
|---|---|
| 一个想法 | 把 [做形象的技能](skills/zeropal-skin/SKILL.md) 交给 AI 助手，说“给我做一只会飞的小狐狸” |
| 一个 3D 模型（.glb / .obj） | 设置页 → 角色 → 形象 → 简单模型 → ＋ 导入模型，选文件 |
| 一张图 | 把 [照图做角色的技能](skills/zeropal-model-from-image/SKILL.md) 和图一起交给 AI 助手。不用装 Blender 和虚幻 |
| 想做到自带那三个的程度 | 看 [建模指南](docs/建模指南.md)，要用 Blender 和虚幻 5.7 |

三个精细模型的网格、贴图和 Blender 工程都在 [`assets/models/`](assets/models)，可以拿来当参考。

## 这个文件夹里有什么

| 目录 | 内容 |
|---|---|
| `game-mod/` | 游戏里的 mod（UE4SS Lua）：让她出现、跟随、字幕、读游戏状态 |
| `companion/` | 桌面陪伴程序（Python）：听、想、说，还有设置页面 |
| `model-packs/` | 三个精细模型包，安装时自动放进游戏 |
| `assets/models/` | 精细模型的源文件 |
| `AGENTS.md`、`skills/` | 给 AI 助手看的操作说明 |
| `docs/` | 说明文档 |
| `tools/`、`tests/` | 安装、绑骨、打包脚本，自动测试 |

## 文档

- 玩家：[安装说明](docs/安装说明.md) · [使用说明](docs/使用说明.md) · [排错](docs/排错.md) · [机制与理念](docs/机制与理念.md)
- 做角色：[建模指南](docs/建模指南.md) · [制作规范和检查清单](docs/模型制作规范.md) · [模型调试手册](docs/模型调试手册.md)
- 开发：[技术说明](docs/技术说明.md) · [参与开发](CONTRIBUTING.md) · [更新日志](CHANGELOG.md)

## 安全和隐私

- 她只“看”游戏（血量、位置、Boss 血条），不改存档、不改数值、不替你操作。
- 默认全部在本机运行，你说的话不出你的电脑。只有联网查攻略会上网，可以关掉。
- 如果你改用远程 AI 接口，你说的话、游戏状态和“看一眼”的截图会发给你选的服务商。API Key 只存在你电脑上的 `companion\config.local.toml`。

## 参考与致谢

- 「龙伙伴」Dragon Companion（Nexus #1314）：参考了它“跟在肩膀/头顶、站着时绕圈、过场和暂停时隐藏”的玩法思路。它的作者不允许修改或衍生其文件，所以本项目**没有使用它的任何代码或资源**，跟随算法是重新写的。
- [PhantomGladiator](https://github.com/LingYi-Liang/PhantomGladiator)（MIT）和 [PBZ Item Beacon](https://github.com/han088693-debug/phantom-blade-zero-mods)（MIT）：从它们的开源代码里学习了影之刃零上 UE4SS 的接口用法。
- [PBZModLoader](https://github.com/zoneoflkf/PBZModLoader) 的 SDK 用于查阅游戏反射类型。
- [Karin 换装 MOD 的材质与贴图记录](https://github.com/ccd775/GameModdingKnowledge/blob/main/games/phantom-blade-zero/MATERIALS_AND_TEXTURES.md)：受光材质的方向从这里确认。
- [ModCraft](https://www.modcraft.games/editor)：可以用它的桌面端一键安装 UE4SS。

用到的第三方软件和模型见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 许可证

[MIT](LICENSE)。这是玩家自制的 mod，和《影之刃零》的开发商、发行商没有关系。
