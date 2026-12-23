# 给 AI 助手的说明

适用于 Claude Code、Codex、Cursor、DeepSeek 等所有 AI 工具。先读完这一页再动手，细节按需要再去翻下面指到的文档。
来找你的人大多是普通玩家：用简体中文，少用术语。

## 1. 这是什么

零伴 ZeroPal 给 Steam 版《影之刃零》加一个 AI 伙伴：小精灵跟着玩家飞，会说话、吐槽、查攻略。只能在 Windows 10/11 上用。

它由两半组成，**两半都要装、都要开着**：

| | 游戏里的 mod | 电脑上的陪伴程序 |
|---|---|---|
| 源文件 | `game-mod\` | `companion\` |
| 装到哪 | `<游戏>\platform\steam\ue4ss\Mods\SpiritPal` | 就在原地，依赖装在 `companion\.venv` |
| 负责 | 让她出现、飞、出字幕，读血量和位置 | 听、想、说 |
| 靠什么跑 | UE4SS（mod 加载器），随游戏启动 | Python 3.12、Ollama（大模型）。玩家在零伴窗口（桌面图标）里点“运行”；命令行用 `companion\start.bat` |

两半通过游戏 mod 文件夹里的 `runtime\` 传小文本文件，不走网络端口。
`SpiritPal` / `spiritpal` 是程序内部的名字，就是零伴，不是另一个 mod。

## 2. 先判断你能做什么

| 你的情况 | 怎么做 |
|---|---|
| 能在玩家装游戏的那台 Windows 上运行命令 | 照第 4 节装 |
| 只能看网页、在云端，或者不在那台电脑上 | 装不了，不要试装。介绍它，再请玩家照 [README 的“自己装”](README.md#自己装)做 |
| 在 WSL 里 | 用 `powershell.exe` 运行下面的命令，文件放在 Windows 的盘上（`/mnt/d/…`） |
| 在沙盒里，写不了游戏文件夹或启动不了程序 | 能做的先做；做不了的不要反复重试，把那条命令或要双击的文件告诉玩家，请他来 |

玩家只是问“这是什么”，就只介绍，不要动手装。

## 3. 规矩

**先说清楚、等玩家点头一次，再做：**
- 安装（要下多少、会往游戏文件夹放文件）。点过头以后，后面几步不用逐条再问。
- 修问题时要下载大文件、改游戏文件夹，或者换掉他自己选的设置。
- 装 GPT-SoVITS（约 8GB），它不包含在“帮我装好”里面。

玩家明确叫你更新，或指明要改哪个设置，就是同意了：说一句要做什么，直接做。

**只能请玩家自己做：** 退出和启动游戏、读档、按键试说话、填 API Key 和密码。

**不要做：**
- 游戏开着时改游戏文件夹。先看 `Get-Process PBZ -ErrorAction SilentlyContinue` 有没有输出。
- 改自带的 `companion\config.toml`、`persona.toml`。玩家的设置写在哪，见[配置说明](docs/配置说明.md)。
- 删玩家自己的文件（[有哪些](docs/配置说明.md#哪些是玩家自己的文件)），或把 `config.local.toml` 的内容贴出来（里面可能有 API Key）。
- 去文档没提到的网站下载安装包，或者关掉杀毒软件、改系统安全设置。
- 没有看到证据就说“好了”。没进游戏确认过，就说“程序装好了，还差进游戏确认”。

## 4. 安装

所有命令都在零伴文件夹（有 `install.bat` 的那个）里，用 PowerShell 运行。

**第 1 步：拿到文件。** 玩家已经给了文件夹就用它。目标文件夹里已经有零伴，就是[更新](docs/安装说明.md#更新到新版)，不要重新装一份。都没有才用下面的命令下载（约 80MB），放到全英文路径：

```powershell
Invoke-WebRequest https://github.com/ifai-rd/ZeroPal/archive/refs/heads/main.zip -OutFile D:\zeropal.zip -UseBasicParsing
Expand-Archive D:\zeropal.zip D:\ ; Rename-Item D:\ZeroPal-main ZeroPal ; Set-Location D:\ZeroPal
```

**第 2 步：诊断。** 只读，几秒钟。这是整个项目里最有用的一条命令：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File skills\zeropal-setup\scripts\diagnose.ps1
```

最后的“== 下一步 ==”就是这台电脑还差的命令。没自动找到游戏，就问玩家装在哪，加 `-GameDir "游戏目录"`。

**第 3 步：告诉玩家要装什么、下多少，请他先退出游戏，等他点头。**

**第 4 步：照“下一步”逐条运行。** 都不会停下来提问，已经装好的会跳过。

| `tools\install\install.ps1 -Yes -Step …` | 装什么 | 下载 | 大约多久 |
|---|---|---|---|
| `mod` | UE4SS、游戏里的 mod、三个精细模型 | 很小，文件都自带 | 1 分钟内 |
| `model` | Ollama 和大模型（按显存自动挑） | 约 2GB + 3～7GB | 10～30 分钟 |
| `companion` | Python 3.12 和依赖 | 约 2GB | 5～15 分钟 |
| `voice` | 听和说用的语音模型 | 约 1.5GB | 3～10 分钟 |
| `shortcut` | 桌面图标和开始菜单入口。装 `companion` 时会自动建，不用另外运行；图标丢了、挪了文件夹才用它重建 | 不用下载 | 几秒 |

- 最后一行 `RESULT: ok`（退出码 0）是好了，`error`（1）是出错，`need_user`（2）是要玩家先做一件事，事情写在上面几行。
- 后三条可能超过你的命令时限：放后台运行，隔一会儿看 `install-log.txt` 最后几行。断了就重跑同一条，会接着来。
- 下载失败：重跑一次；还不行，照[排错的“下载失败”](docs/排错.md#下载失败)换源。

再诊断一次，直到“下一步”只剩启动。

**第 5 步：启动陪伴程序。** 它会一直开着，不要在前台等它：

```powershell
Start-Process companion\start.bat
```

一两分钟内 `companion\spiritpal.log` 会出现“准备就绪”。查状态、停止（重启就是先停止再启动）：

```powershell
Set-Location companion
.venv\Scripts\python.exe -m spiritpal --status   # 没有运行 / 正在启动 / 准备好了，连上游戏没有
.venv\Scripts\python.exe -m spiritpal --stop
Set-Location ..
```

**第 6 步：请玩家进游戏确认。** 显示模式选“无边框窗口”，读档，几秒后精灵会飞到身边；按住 `` ` `` 键（Esc 下面）说句话。再诊断一次，“游戏内mod”那行是“正在运行”，“陪伴程序在运行”那行是“在运行，准备就绪，连上过游戏”，才算装好。

**做完告诉玩家：** 装了什么、用的哪个大模型、以后怎么开始玩（双击桌面上的“零伴 ZeroPal”图标，点“运行”，再开游戏；停止和改设置也在这个窗口里）。图标在不在，看诊断的“快捷方式”那行；没有就运行 `-Step shortcut`，沙盒不让写桌面就请玩家双击 `create_shortcut.bat`。最后可以提一句：想要更像真人的声音，可以再装 [GPT-SoVITS](docs/配置说明.md#gpt-sovits推荐)。

## 5. 出问题时

**先分清是哪台电脑。** 玩家说的是朋友的、别的电脑，就不要在这台上诊断和翻日志：直接按现象查[排错](docs/排错.md)，把步骤写给他。

是这台电脑：

1. **先诊断**（第 4 节第 2 步那条），再看日志。诊断只知道缺什么；和玩家说的现象对不上时，以日志为准。
2. **找到断在哪一环。** [排错](docs/排错.md)开头的“七个环节”列出了每一环正常时日志里会有哪句话，从上往下第一个没有的就是问题所在。
3. **按那一环查表**，告诉玩家原因和打算怎么修。
4. **一次只改一处**，改完再诊断一次，确认这处好了再改下一处。陪伴程序每次启动都会重写日志，重启前先看完旧的。
5. **表里没有、或试过两种办法还不行，就停下来**，不要重装系统组件、不要猜。把 `install-report.txt` 和对应日志最后 50 行整理好（去掉 API Key），请玩家发到 [Issues](https://github.com/ifai-rd/ZeroPal/issues)。

## 6. 其他事情看哪里

每件事只在一个地方写，以那里为准。
**角色**指名字、性格、声音，**形象**指长什么样，两者分开换。玩家拿着图或模型说“做个角色”，要的是形象；做完再问他要不要配性格。

| 要做的事 | 看这个 |
|---|---|
| 换声音、角色、形象、大模型、按键，改任何设置 | [docs/配置说明.md](docs/配置说明.md) |
| 手动安装、更新、换文件夹、卸载 | [docs/安装说明.md](docs/安装说明.md) |
| 按键和玩法 | [docs/使用说明.md](docs/使用说明.md) |
| 拼一个简单的新形象 | [skills/zeropal-skin/SKILL.md](skills/zeropal-skin/SKILL.md) |
| 照一张图、或用现成的 3D 模型做角色 | [skills/zeropal-model-from-image/SKILL.md](skills/zeropal-model-from-image/SKILL.md) |
| 做带真骨骼的精细模型 | [docs/建模指南.md](docs/建模指南.md) |
| 改代码 | [CONTRIBUTING.md](CONTRIBUTING.md)、[docs/技术说明.md](docs/技术说明.md) |
