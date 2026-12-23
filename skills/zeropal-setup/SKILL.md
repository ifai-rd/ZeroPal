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

安装和启动的步骤在仓库根目录的 [AGENTS.md](../../AGENTS.md)，先照那里做。这里是补充：挑模型、改设置、手动装某一步。

在仓库根目录（有 `install_mod.bat` 的文件夹）运行，只读：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File skills\zeropal-setup\scripts\diagnose.ps1
```

它打印显卡和显存、内存、游戏目录、UE4SS、mod、模型包、Python、Ollama、语音模型、有没有在运行、最近的报错，最后是“下一步”命令和一行 JSON。游戏没自动找到就加 `-GameDir "游戏目录"`。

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

想用表里别的模型：安装时加 `-Model qwen3.5:2b`；完全不用大模型写 `-Model none`（省显卡模式）。

## 2. 手动装某一步

`tools\install\install.ps1 -Yes -Step …` 装不上某一步时才用。

- **UE4SS**：连不上 GitHub 时脚本会自动用 `vendor\` 里自带的那份，一般不用管。还是没装上，再让玩家用浏览器下载 <https://github.com/KintaroModding/ue4ss/releases> 里 `phantombladezero_ue4ss_*.zip`（选最新版），再运行 `… -Step mod -UE4SSZip zip的路径`。
- **Python 3.12**：`winget install -e --id Python.Python.3.12`（不要 3.13 以上，部分语音库不支持）。
- **依赖装得慢**：先 `$env:PIP_INDEX_URL="https://mirrors.cloud.tencent.com/pypi/simple/"`，在同一条命令里再运行 `-Step companion`。
- **语音模型下得慢**：先 `$env:HF_ENDPOINT="https://hf-mirror.com"`，在同一条命令里再运行 `-Step voice`。SenseVoice 走 ModelScope，国内能直接下。
- **Ollama**：脚本会在 GitHub 和魔搭镜像里挑快的下，断了能接着下，装之前核对 Ollama 公司的签名。手动装见 [docs/排错.md](../../docs/排错.md) 的“下载失败时”。装好后 `ollama pull qwen3.5:4b`。不要用管道接 `ollama list`，服务没开时会卡住。

### GPT-SoVITS 声音（可选，声音最像真人）

不装也不影响使用：默认的 Kokoro 照常说话。想要更像真人的声音才装，下载约 8GB，要留 25GB 空间，先问玩家要不要。

自带的两个声音已经在 `companion\voices\`，不用另外下载：小晴（女，奥瑞莉、猫主子用）、老柯（男，奶蛙用）。它们是用文字描述合成出来的，不是任何真人、演员或角色的声音，可以放心装；做法和许可见 `companion\voices\README.md`。

```powershell
cd companion; .venv\Scripts\python -m spiritpal --install-gsv D:\
```

`--install-gsv` 后面是要放进去的文件夹，路径不能有中文；里面已经装过就直接用。下载断了会自动换源，重跑同一条会接着下。装好会自动把声音引擎换成 GPT-SoVITS，各角色用自己的默认声音。下载久，放后台。以后它启动失败，程序会自动退回 Kokoro，原因照 [docs/排错.md](../../docs/排错.md) 的“GPT-SoVITS 装了，说话还是默认声音”查。

命令显示“声音引擎已换成 GPT-SoVITS”就算装好，到此为止：不要自己启动服务试听（在沙盒里起不来）。请玩家打开陪伴程序听一句，或在设置页“声音”里点试听。

## 3. 配置文件地图

玩家想改什么，就改对应的地方。**优先让玩家用设置页面**（右键右下角头像或托盘图标 →「更多设置…」，或双击 `companion\settings.bat`），他不会用时你再直接改文件。

| 玩家想改 | 改哪里 | 键 | 何时生效 |
|---|---|---|---|
| 大模型 | `companion\config.local.toml` | `[llm] model` | 几秒后自动换上，不用重启 |
| 声音引擎 | 同上 | `[tts] engine`：`kokoro` / `gptsovits`（推荐，自带一男一女；要另外装 GPT-SoVITS，见上面一节）/ `sapi` / `none` | 几秒后自动换上 |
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

按现象查 [docs/排错.md](../../docs/排错.md)，日志位置也在那里。

- 先看日志再动手，别猜。`companion\spiritpal.log` 每次启动都会重写，重启前先把旧的看完。
- 改完一处就再诊断一次，确认这一处好了再改下一处。

## 5. 做完之后

用两三句话告诉玩家：装了什么、用的哪个模型（为什么）、怎么开始玩（启动游戏读档 → 双击 `companion\start.bat` → 按住 `` ` `` 说话）、想改设置去哪。
