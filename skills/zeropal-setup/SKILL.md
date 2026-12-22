---
name: zeropal-setup
description: 帮玩家在 Windows 上安装、配置、排错《影之刃零》AI 飞行陪伴精灵（零伴 ZeroPal）：装 UE4SS 和 mod、装 Python 和本地大模型、按显卡挑模型、改角色/声音/外观/按键、看日志修问题。玩家说“帮我装零伴”“精灵不出来”“她不说话”“换个声音/性格/模型”时使用。
---

# ZeroPal（零伴）安装与配置助手

你在帮一位**可能完全不懂电脑配置**的玩家。原则：

- 先诊断，再动手；每一步做完都验证。
- 用简体中文、说人话，不甩术语。需要玩家亲手做的（比如在游戏里按键、点设置），一步一句写清楚。
- **会下载几个 GB 的东西、会改游戏文件夹之前，先告诉玩家要做什么、占多少空间，等他同意。**
- 改游戏文件夹之前，先确认游戏没在运行：`Get-Process PBZ -ErrorAction SilentlyContinue` 没输出才继续。
- 只改“本地覆盖文件”，不改仓库里的默认文件（见“配置文件地图”）。这样玩家点“恢复默认”或删掉覆盖文件就能回到出厂设置。
- 不要帮玩家把角色改成现有游戏、动漫里的角色（名字、形象、声音都不行），也不要用没经过同意的真人录音。

## 0. 先诊断

**玩家自己能双击的**：根目录的 `check_pc.bat`（只体检，结果存 `install-report.txt`）和 `install.bat`（体检完一步一步装，每步都问）。玩家已经跑过的话，先读 `install-report.txt`，里面有显卡、内存、硬盘、网络、游戏和 UE4SS 的情况，还有推荐的大模型。

你要更细的信息（已下载的模型、最近的报错日志），在项目根目录（有 `install_mod.bat` 的那个文件夹）运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File skills\zeropal-setup\scripts\diagnose.ps1
```

它会打印：显卡型号和显存、内存、Python 版本、Ollama 和已下载的模型、游戏目录、UE4SS 和 mod 是否装好、陪伴程序是否装好、最近的错误日志。根据结果决定从下面哪一步开始。

## 1. 按显卡挑模型（最重要）

游戏本身就吃显存（4K 原生画质约 5.7GB，开 DLSS 会少 1~2GB）。大模型必须和游戏一起放进显存，否则两边都卡。

| 显存 | 大模型（`[llm] model`） | 说明 |
|---|---|---|
| ≥ 16GB | `qwen3.5:9b` | 人设效果最好 |
| 12GB | `qwen3.5:4b`（默认） | 实测游戏 5.7GB + 4b 3.8GB，有余量。开了 DLSS 可以试 9b，但 9b 合计约 12.1GB，几乎塞满 |
| 8GB | `qwen3.5:4b`，并建议游戏开 DLSS「平衡」 | |
| ≤ 6GB | `qwen3.5:2b`（**还没实测过**，人设和攻略效果未知），或把大模型放到另一台电脑（`base_url` 填那台的地址） | |
| 没有 N 卡 | `qwen3.5:2b`（CPU 跑，会慢；未实测） | |

语音识别（SenseVoice）和语音合成（Kokoro）默认都在 CPU 上跑，不占显卡，一般不用动。

## 2. 安装流程

### 2.1 UE4SS（游戏 mod 加载器）
- 诊断显示已装好就跳过。
- 下载：<https://github.com/KintaroModding/ue4ss/releases> 里的 `phantombladezero_ue4ss_*.zip`（选最新版）。
- 解压后把 `dwmapi.dll` 和 `ue4ss` 文件夹复制到 `<游戏>\platform\steam\`（和 `PBZ.exe` 同一层）。
- 国内连不上 GitHub 时：请玩家用浏览器手动下载 zip，告诉你放在哪，你再解压复制。

### 2.2 游戏内 mod
```powershell
.\install_mod.bat
```
它会自动找游戏、复制 `SpiritPal` 到 `ue4ss\Mods\`、在 `mods.txt` 启用，再把 `model-packs\` 里的精细模型包复制到 `<游戏>\ProjectPBZ\Content\Paks\~mods\`（游戏开着会被占用，先退出）。验证：`<游戏>\platform\steam\ue4ss\Mods\SpiritPal\Scripts\main.lua` 存在，`mods.txt` 里有 `SpiritPal : 1`。

### 2.3 Python 3.12 和陪伴程序
- 没有 Python 3.12：`winget install -e --id Python.Python.3.12`（不要装 3.13 及以上，部分语音库不支持）。
- 国内网络装依赖慢：先 `setx PIP_INDEX_URL https://mirrors.cloud.tencent.com/pypi/simple`（实测比阿里云镜像快很多），新开一个终端再继续。
- 下载语音模型慢或失败：`setx HF_ENDPOINT https://hf-mirror.com`；SenseVoice 走 ModelScope，国内一般能直接下。
- Kokoro 只在第一次需要联网下载；下载完以后程序直接读本机缓存（`%USERPROFILE%\.cache\huggingface\hub\models--hexgrad--Kokoro-82M-v1.1-zh`），不再联网。
- 运行 `companion\setup.bat`，最后的环境检查每项都是 ✓ 就行。

### 2.4 Ollama 和大模型
- `winget install -e --id Ollama.Ollama`，装完它会在后台运行。
- 按第 1 节的表下载模型，例如 `ollama pull qwen3.5:4b`（约 3.3GB）。
- 默认模型不是表里推荐的那个时，写进 `companion\config.local.toml`（见第 3 节）。

### 2.5 验证
```powershell
cd companion
.venv\Scripts\python -m spiritpal --check
```
全部通过后，让玩家：启动游戏读档 → 双击 `companion\start.bat` → 按住 Esc 下面的 `` ` `` 键说话。游戏要用「无边框窗口」模式，桌面立绘才能盖在游戏上面。

## 3. 配置文件地图

玩家想改什么，就改对应的地方。**优先让玩家用设置页面**（右键右下角头像或托盘图标 →「更多设置…」，或双击 `companion\settings.bat`），他不会用时你再直接改文件。

| 玩家想改 | 改哪里 | 键 | 何时生效 |
|---|---|---|---|
| 大模型 | `companion\config.local.toml` | `[llm] model` | 几秒后自动换上，不用重启 |
| 声音引擎 | 同上 | `[tts] engine`：`kokoro` / `gptsovits`（推荐，自带女声、男声；要另外装 GPT-SoVITS 和声音包，见 `docs/使用说明.md`）/ `sapi` / `none` | 几秒后自动换上 |
| 音量 | 同上 | `[tts] volume` | 下一句话 |
| 话痨程度 | 同上 | `[banter] chattiness`（0~1）、`min_gap_seconds`、`enabled` | 下一句话 |
| 按键 | 同上 | `[hotkeys] push_to_talk`（如 `` "`" ``、`"caps_lock"`、`"f9"`、`"mouse_x1"`）。只有这一个键能改 | 重启陪伴程序 |
| 联网搜攻略 | 同上 | `[guides] web_search`（国内网络建议 `false`，用本地攻略包） | 下一句话 |
| 她说话时游戏顿一下 | 同上 | `[perf] cpu_threads`（默认 4，调小更不抢 CPU，但她开口会慢一点）、`low_priority` | 重启 |
| 游戏目录找不到 | 同上 | `[game] game_dir = "D:/SteamLibrary/steamapps/common/PBZ"` | 重启 |
| 当前用哪个角色 | 同上 | `[persona] name`（`companion\personas\` 下的文件夹名） | 几秒后自动换上 |
| 角色名字、称呼、性格 | `companion\personas\<角色>\persona.local.toml` | `name`、`player_call`、`system_prompt` | 下一句话 |
| 角色音色、语速 | 同上 | `[voice] kokoro_voice`（中文女声，编号**不连续**，比如没有 `zf_020`；只能用 `companion\spiritpal\tts.py` 里 `KOKORO_ZH_FEMALE` 列出的，或设置页下拉框里的）、`speed` | 下一句话 |
| 精灵颜色（只对阿萤生效） | 同上 `[colors]` 和下面的 settings.txt | `body` / `wing` / `accent`，0~1 的 RGB 数组 | 游戏内 2 秒 |
| 换形象（精细模型） | settings.txt（见下） | `BuddyAsset`：`Aurelia`（奥瑞莉）/ `Velissea`（薇莉瑟）/ `Yolumo` / `none`（改用下面的简单模型） | 游戏内 2 秒 |
| 换形象（简单模型） | settings.txt | 先把 `BuddyAsset` 设成 `none`，再设 `Skin`：`ayin` / `crane` / `lantern` / `sword` / `sparrow` / `cat`，或 `runtime\skins\` 里导入的文件名（不带 .skin） | 游戏内 2 秒 |
| 用网上下载的 3D 模型 | 让玩家在设置页「角色 → 形象 → 简单模型 → ＋ 导入模型」里选文件；或者运行 `.venv\Scripts\python -c "from spiritpal import skins; s=skins.voxelize(r'模型路径'); open(r'<游戏>\...\runtime\skins\'+s.id+'.skin','w',encoding='utf-8').write(skins.dumps(s))"`，再把 `Skin` 设成 `s.id` | 支持 .glb/.gltf/.vrm/.obj/.stl/.ply；FBX 要先用 Blender 导出 .glb。会变成像素风小方块。只用玩家有权使用的模型 | 游戏内 2 秒 |
| 站着不动时 | settings.txt | `IdleStyle`：`float`（飘在身边，默认）/ `perch`（落肩，人形角色会穿模）/ `orbit`（绕着飞） | 游戏内 2 秒 |
| 看一眼屏幕 | `config.local.toml` | `[vision] enabled`、`auto_on_words`（说“你看这个”时自动截图）；手动看：右键头像 →「看一眼屏幕」。要能看图的模型（qwen3.5 系列可以）；全屏独占模式截图是黑的，让玩家改成无边框窗口 | 下一句话 |
| 精灵大小、位置、扇翅幅度、灯光、战斗时躲开还是隐身、气泡字号 | `<游戏>\platform\steam\ue4ss\Mods\SpiritPal\runtime\settings.txt` | 每行 `键<Tab>值`，见下 | 游戏内 2 秒，不用重进 |

`settings.txt` 可用的键（其它键会被忽略，数值会被限制在安全范围内）：
`Scale`(0.4~2.5)、`Mode`(`shoulder_right`/`shoulder_left`/`above`)、`SideOffset`、`HeightOffset`、`BackOffset`、`WingAmplitude`(0.3~1.8)、`LightIntensity`(0~5000)、`LightRadius`、`BubbleFontSize`(12~40)、`ShowBubble`(1/0)、`CombatMode`(`hide` 飞走/`dodge` 躲到一边)、`BossBehavior`(`hide`/`follow`)、`IdleStyle`(`float`/`perch`/`orbit`)、`BuddyAsset`、`BuddyScale`、`Skin`、`PerchDelay`(2~60 秒)、`BodyColor`/`WingColor`/`AccentColor`/`HairColor`/`LightColor`（`r,g,b`，0~1）。

写 TOML 时只写要改的键，例如：

```toml
[llm]
model = "qwen3.5:9b"

[tts]
engine = "sapi"
```

新建角色：复制 `companion\personas\maozhu` 整个文件夹改名，改里面的 `persona.toml`（名字、性格）和立绘，再把 `[persona] name` 设成新文件夹名。或者用设置页面的「新建角色」。

## 4. 排错

先看日志，别猜：

| 日志 | 位置 |
|---|---|
| UE4SS 总日志 | `<游戏>\platform\steam\ue4ss\UE4SS.log` |
| 游戏内精灵 | `<游戏>\platform\steam\ue4ss\Mods\SpiritPal\runtime\spiritpal.log` |
| 陪伴程序 | `companion\spiritpal.log` |

| 现象 | 查什么 | 怎么修 |
|---|---|---|
| 游戏里没有精灵 | UE4SS.log 有没有 `[SpiritPal] v… 已加载` | 没有：UE4SS 没装好或 mods.txt 没启用，重做 2.1/2.2。有但没“精灵已生成”：看 spiritpal.log；让玩家在游戏里按 `Ctrl+Shift+F10` 写诊断再看 |
| 精灵一卡一卡 | spiritpal.log 的“诊断 刷新方式”是不是 `every-frame` | 不是：UE4SS 版本太老，换最新版 |
| 战斗时挡视线 | settings.txt | `CombatMode` 设 `hide`，或调小 `BuddyScale`（精细模型）/ `Scale`（简单模型） |
| 换了形象但游戏里没变（还是带翅膀的小人） | spiritpal.log 里“换形象：…” | 写的是 `换形象：ayin` + “读取失败”：`Skin` 名字和 `runtime\skins\` 里的文件名对不上 |
| 导入的模型侧着/背对玩家 | — | 设置页导入时选“转 90°/180°/270°”重新导入 |
| 说“你看”她却说看不见 | `ollama show <模型>` 的 Capabilities 有没有 vision | 没有：换 qwen3.5 系列；有但说一片黑：游戏改无边框窗口 |
| 她不说话 | `python -m spiritpal --check` | “连不上本地大模型”：开 Ollama / `ollama pull` 模型；模型名和 `[llm] model` 不一致：改成一样 |
| 按 `` ` `` 没反应 | 输入法 | 切英文输入，或把 `push_to_talk` 改成 `"f9"`、`"caps_lock"`、`"mouse_x1"` |
| 游戏变卡 | 任务管理器 → 性能 → GPU 专用显存 | 显存快满：换小一号模型；游戏开 DLSS「质量/平衡」；帧率上限设 60 |
| 她回话很慢 | 同上 | 模型被挤到内存了，换小模型 |
| 她开口前、或设置页试听时干等十来秒 | `companion\spiritpal.log` 里“加载 Kokoro 语音模型”那行有没有“本地” | 没有“本地”：Kokoro 还没下载完整，设好 `HF_ENDPOINT` 后重启陪伴程序让它下完。音色填了列表里没有的（比如 `zf_020`）也会这样，改回列表里的 |
| 说她编攻略 | `companion\guides\` | 本地攻略包没有这段内容就会说不知道；可以把攻略写成 `.md` 放进去，用 `#` 标题分段 |
| 游戏更新后失效 | UE4SS.log | 等 UE4SS 更新；精灵最多不出现，不会影响存档 |

## 5. 做完之后

用两三句话告诉玩家：装了什么、用的哪个模型（为什么）、怎么开始玩（启动游戏 → 双击 `start.bat` → 按住 `` ` `` 说话）、想改设置去哪。
