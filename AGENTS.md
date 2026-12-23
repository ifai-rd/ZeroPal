# 给 AI 助手（Claude Code、Codex、Cursor、DeepSeek 等）

零伴 ZeroPal 是 Steam 版《影之刃零》的 AI 陪伴 mod：游戏里有个小精灵跟着玩家飞，会说话、吐槽、查攻略。只在 Windows 10/11 上跑。它由两半组成，**两半都要装**：

- `game-mod/`：游戏里的 UE4SS Lua mod，负责让她出现，把血量、位置写进 `runtime\state.json`
- `companion/`：电脑上的 Python 程序，负责听、想、说

来找你的人大多是普通玩家：用简体中文，少用术语。

## 先判断你在哪

- **你能在玩家的 Windows 电脑上运行命令** → 直接按下面“安装”做。
- **你只能看网页或在云端**（装不了）→ 不要假装能装，也不要在云端试装。把这段告诉玩家：
  > 这是给《影之刃零》加 AI 伙伴的免费 mod，默认全在你自己电脑上跑。要 Windows、Steam 版游戏、约 10GB 硬盘，建议 8GB 以上显存。
  > 装法：到 https://github.com/ifai-rd/ZeroPal 点 Code → Download ZIP，解压到 `D:\ZeroPal` 这样的全英文路径，退出游戏，双击 `install.bat`，照着提示按 Y。大约 20 分钟。
  > 玩法：先开游戏读档，再双击 `companion\start.bat`，按住 Esc 下面的 `` ` `` 键跟她说话。

## 安装（在玩家电脑上）

所有命令都在仓库根目录、用 PowerShell 运行。

1. **拿到文件。** 还没有的话，放到全英文路径。没有 git 就下 ZIP（约 80MB，GitHub 慢就多试一次，或请玩家用浏览器下好给你）。玩家给了别的地址或文件夹，就用他给的：
   ```powershell
   Invoke-WebRequest https://github.com/ifai-rd/ZeroPal/archive/refs/heads/main.zip -OutFile D:\zeropal.zip -UseBasicParsing
   Expand-Archive D:\zeropal.zip D:\ ; Rename-Item D:\ZeroPal-main ZeroPal ; Set-Location D:\ZeroPal
   ```
2. **诊断**（只读，几秒）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File skills\zeropal-setup\scripts\diagnose.ps1
   ```
   看最后的“== 下一步 ==”，里面就是这台电脑还差的命令。
3. **问玩家一次就够**：告诉他还要装什么、下载多大（见下表）、会往游戏文件夹里放文件，请他先退出游戏。玩家已经说过“帮我装好”，也要把大小告诉他，但不用逐步再问。
4. **照“下一步”逐条运行**，每条都不会停下来提问。做完再诊断一次，直到只剩“启动陪伴程序”。

   | 命令 `tools\install\install.ps1 -Yes -Step …` | 做什么 | 下载 | 大约多久 |
   |---|---|---|---|
   | `mod` | UE4SS、游戏内 mod、模型包 | 约 10MB | 1 分钟内 |
   | `model` | Ollama 和大模型（按显存挑） | 5～9GB | 10～30 分钟 |
   | `companion` | Python 3.12 和依赖 | 约 2GB | 5～15 分钟 |
   | `voice` | 语音识别和合成的模型 | 约 1.5GB | 3～10 分钟 |

   退出码 0 = 好了，1 = 出错，2 = 要玩家先做一件事。最后一行是 `RESULT: ok / error / need_user`，过程在 `install-log.txt`。
   **后三步可能超过你的命令时限**：放到后台运行，隔一会儿看一次 `install-log.txt` 的最后几行，进度都在里面。断了就重跑同一条，会接着来。
   **下载失败**：脚本自己会换下载源，重跑一次还不行，就照 [docs/排错.md](docs/排错.md) 的“下载失败时”做。不要自己去找别的网站下载安装包。
5. **启动**。`start.bat` 会一直开着，不要在前台等它：
   ```powershell
   Start-Process companion\start.bat
   ```
   `companion\spiritpal.log` 出现“准备就绪”就是启动好了，一般一分钟内，最多等两分钟。
6. **请玩家做你做不了的**：启动游戏并读档（显示模式选“无边框窗口”），几秒后小精灵会飞到身边；按住 Esc 下面的 `` ` `` 键说句话。然后再跑一次诊断，两边都显示“正在运行”就装好了。

**可选：更像真人的声音。** 装好并能用以后再提一句：“想要更像真人的声音，可以再装 GPT-SoVITS，约 8GB。”玩家想要再照 [skills/zeropal-setup/SKILL.md](skills/zeropal-setup/SKILL.md) 的“GPT-SoVITS 声音”装。自带的一男一女两个声音已经在项目里；不装就用默认声音，什么都不影响。

**你在沙盒里运行时**（写不了游戏文件夹、启动不了程序）：不要反复重试，把那一步的命令给玩家，请他自己运行；`-Step mod` 可以换成双击 `install_mod.bat`，启动就是双击 `companion\start.bat`。沙盒会改文件夹权限，`start.bat` 启动时会自动修；日志还说“写不了游戏文件夹”，就照 [docs/排错.md](docs/排错.md) 修一下文件夹权限。

没亲眼看到第 6 步的结果，就告诉玩家“程序装好了，还差进游戏确认”，不要说全部成功。

## 更新到新版

先请玩家退出游戏和陪伴程序。新 ZIP 解压到临时文件夹，再用 `robocopy <新文件夹> <原文件夹> /E` 覆盖过去（**不要加 `/MIR`、`/PURGE`**，会删掉她的记忆和玩家的设置；robocopy 退出码 0～7 都算成功；想核对文件时跳过 `companion\.venv`，那里有几万个文件），然后运行 `-Step mod`、`-Step companion`，再启动。

## 出问题时

1. 再跑一次诊断，看“下一步”。它只说缺什么，和玩家说的现象对不上时，以日志为准。
2. 玩家只说“帮我查”：先告诉他原因和打算怎么修。要改游戏文件夹、要下载、要换他自己选的设置，等他点头再动手。
3. 按现象查 [docs/排错.md](docs/排错.md)，里面写了看哪个日志、怎么修。
4. 更细的单项检查：`cd companion; .venv\Scripts\python -m spiritpal --check --json`

## 想改设置、做角色、改代码

| 玩家想要 | 看这个 |
|---|---|
| 换声音、角色、形象、大模型、按键 | [skills/zeropal-setup/SKILL.md](skills/zeropal-setup/SKILL.md) 的“配置文件地图” |
| 拼一个新形象、用现成 3D 模型 | [skills/zeropal-skin/SKILL.md](skills/zeropal-skin/SKILL.md) |
| 照一张图做 3D 角色（不用 Blender） | [skills/zeropal-model-from-image/SKILL.md](skills/zeropal-model-from-image/SKILL.md) |
| 做带真骨骼的精细模型 | [docs/建模指南.md](docs/建模指南.md) 和 [docs/模型制作规范.md](docs/模型制作规范.md) |
| 改代码 | [CONTRIBUTING.md](CONTRIBUTING.md)、[docs/技术说明.md](docs/技术说明.md)。测试：`pip install -r tests/requirements-ci.txt`，再 `python tests/run_all.py`（不需要游戏和显卡） |

## 不要做

- 不要改 `companion\config.toml` 和自带的 `persona.toml`；玩家的设置写进 `config.local.toml`、`persona.local.toml`，只写要改的键。
- 不要替玩家输入 API Key 或密码，也不要把 `config.local.toml` 的内容贴出来。让他在设置页（`companion\settings.bat`）里自己填。
- 不要在游戏运行时往游戏文件夹里复制文件。
- 不要删 `memory_*.json`（她的记忆）和 `my_voices\`。
- 不要在诊断脚本以外自己猜原因、大改系统设置。查不出来就把 `install-report.txt` 和日志最后 50 行整理好，请玩家发到 [Issues](https://github.com/ifai-rd/ZeroPal/issues)。

游戏文件夹里的 mod 叫 `SpiritPal`，日志叫 `spiritpal.log`，Python 模块也叫 `spiritpal`：这是程序内部的名字，不是别的 mod。
