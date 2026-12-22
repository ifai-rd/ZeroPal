"""英特尔 NPU 加速：把一部分 AI 活交给 Core Ultra 处理器里的 NPU（任务管理器里叫“NPU”或“Intel AI Boost”）。

NPU 不占显卡、也不占 CPU 核心，正好用来给游戏让路：
- 语音识别 SenseVoice 放 NPU，听你说话时不再抢游戏的 CPU（念台词不放 NPU：试过 Kokoro，音质太差）；
- 大模型放 NPU（省显存模式），腾出约 4GB 显存，代价是开口慢 5~10 秒、答得不如本机 Ollama 稳；
- 攻略语义搜索：换个说法问也能找到对的攻略。

全部是可选项：没装 OpenVINO、没有 NPU、模型没准备好、编译失败，都自动退回原来的方式，只在日志里说一声。
模型准备（装组件、下载/转换、打开开关）：设置页点“准备模型”，或双击 npu.bat（= python -m spiritpal --npu-setup）。
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .config import APP_DIR


def utf8_env() -> dict:
    """子进程用 UTF-8：中文 Windows 默认按 GBK 读写，optimum 读 config.json、往管道里打印中文都会出错。"""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def utf8_console():
    """本进程的输出也改成 UTF-8，编不了的字替换掉，打印失败不能让准备过程中途退出。"""
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass

log = logging.getLogger("spiritpal.npu")

# OpenVINO 默认会往英特尔发使用统计，玩家没同意过，关掉（转换模型的子进程也继承这个设置）
os.environ.setdefault("OPENVINO_TELEMETRY_OPTOUT", "1")

MODELS_DIR = APP_DIR / "models" / "npu"
CACHE_DIR = APP_DIR / "models" / "npu" / "cache"   # NPU 第一次要把模型编译一遍（几十秒），编译结果存这里，下次秒开

# 每样东西的模型放哪、从哪来
SENSEVOICE_DIR = "sensevoice"
EMBED_DIR = "qwen3-embedding"
EMBED_REPO = "OpenVINO/Qwen3-Embedding-0.6B-int8-ov"
LLM_DIR = "qwen3-4b"
# NPU 要“按通道”量化的 int4（cw）。官方转好的下不到，就从原版自己转
# OpenVINO 官方没有 NPU 专用（按通道量化）的 Qwen3-4B，实机下载 OpenVINO/Qwen3-4B-int4-cw-ov 报 401（不存在）。
# 直接从原版转换成 NPU 推荐的格式；想用别的现成模型，在 [npu] llm_model 填仓库名
LLM_REPOS: list[str] = []
LLM_SOURCE = "Qwen/Qwen3-4B"

_devices: list[str] | None = None


def models_dir(cfg: dict | None = None) -> Path:
    return MODELS_DIR


def model_path(name: str, cfg: dict | None = None) -> Path:
    return models_dir(cfg) / name


def devices() -> list[str]:
    """OpenVINO 能用的设备（CPU / GPU / NPU）。没装 OpenVINO 返回空列表。只查一次。"""
    global _devices
    if _devices is None:
        try:
            import openvino as ov

            _devices = list(ov.Core().available_devices)
        except Exception as e:  # noqa: BLE001
            log.debug("OpenVINO 不可用：%s", e)
            _devices = []
    return _devices


def recheck() -> None:
    """刚装好组件：下次重新检测设备。"""
    global _devices
    import importlib

    importlib.invalidate_caches()
    _devices = None


def has_npu() -> bool:
    return any(d.startswith("NPU") for d in devices())


def npu_name() -> str:
    """给人看的 NPU 名字，比如“Intel(R) AI Boost”。没有返回空字符串。"""
    if not has_npu():
        return ""
    try:
        import openvino as ov

        return str(ov.Core().get_property("NPU", "FULL_DEVICE_NAME"))
    except Exception:  # noqa: BLE001
        return "NPU"


def wanted(cfg: dict | None, key: str) -> bool:
    """[npu] 里这一项开没开（开了也不代表能用，还要看有没有 NPU、模型在不在）。"""
    return bool((cfg or {}).get(key, False))


def compile_props(extra: dict | None = None) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    props = {"CACHE_DIR": str(CACHE_DIR)}
    props.update(extra or {})
    return props


def ready(name: str, cfg: dict | None = None) -> bool:
    """模型准备好了没（转换/下载完成会写一个 .ok 标记，半截的不算）。"""
    return (model_path(name, cfg) / ".ok").exists()


def status(cfg: dict | None = None) -> dict:
    """给设置页、--check 看的现状。"""
    return {
        "openvino": bool(devices()),
        "npu": has_npu(),
        "name": npu_name(),
        "stt": ready(SENSEVOICE_DIR, cfg),
        "guides": ready(EMBED_DIR, cfg),
        "llm": ready(LLM_DIR, cfg),
    }


def summary(cfg: dict | None = None) -> str:
    """一句话说清楚现在能不能用 NPU。"""
    s = status(cfg)
    if not s["openvino"]:
        return "还没装 NPU 组件：点“准备模型”会自动装（或双击 companion\\npu.bat；只有英特尔 Core Ultra 处理器有 NPU）"
    if not s["npu"]:
        return "这台电脑没检测到 NPU（要英特尔 Core Ultra 处理器，并装好 NPU 驱动），这些开关先不起作用"
    done = [n for k, n in (("stt", "语音识别"), ("llm", "大模型"), ("guides", "攻略搜索")) if s[k]]
    todo = [n for k, n in (("stt", "语音识别"), ("llm", "大模型"), ("guides", "攻略搜索")) if not s[k]]
    msg = f"检测到 {s['name'] or 'NPU'}。"
    msg += f"已准备好：{'、'.join(done)}。" if done else ""
    msg += f"还没准备：{'、'.join(todo)}（点“准备模型”）" if todo else ""
    return msg


# ---------------------------------------------------------------- 模型准备（下载 / 转换）
def _mark_ok(out: Path, info: dict):
    (out / ".ok").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")


def _optimum_export(args: list[str]) -> None:
    """调用 optimum-cli 转换模型。在子进程里跑：转换很吃内存，跑完就还回去。"""
    cmd = [sys.executable, "-m", "optimum.commands.optimum_cli", "export", "openvino", *args]
    log.info("转换模型：%s", " ".join(cmd[3:]))
    r = subprocess.run(cmd, cwd=str(APP_DIR), capture_output=True, text=True, encoding="utf-8", errors="replace", env=utf8_env())
    if r.returncode != 0:
        tail = "\n".join((r.stderr or r.stdout or "").strip().splitlines()[-12:])
        raise RuntimeError(f"模型转换失败：\n{tail}")


def _torch_can_export() -> str | None:
    """转换要用 PyTorch 的 jit.trace，torch 2.16 起删掉了。返回问题说明，没问题返回 None。"""
    try:
        import torch
    except ImportError:
        return "没装 PyTorch（先运行 setup.bat）"
    if not hasattr(torch.jit, "trace"):
        return f"PyTorch {torch.__version__} 不能转换模型，npu.bat 会装 2.15 版；或手动运行：pip install \"torch<2.16\""
    return None


def find_sensevoice_source() -> Path | None:
    """本机 ModelScope 缓存里的 SenseVoiceSmall（第一次用语音识别时 FunASR 下载的那份）。"""
    roots = []
    if os.environ.get("MODELSCOPE_CACHE"):
        roots.append(Path(os.environ["MODELSCOPE_CACHE"]))
    roots.append(Path.home() / ".cache" / "modelscope" / "hub")
    for r in roots:
        for d in (r / "models" / "iic" / "SenseVoiceSmall", r / "iic" / "SenseVoiceSmall"):
            if (d / "config.yaml").exists() and (d / "model.pt").exists():
                return d
    return None


def prepare_sensevoice(cfg: dict | None = None) -> Path:
    src = find_sensevoice_source()
    if not src:
        raise RuntimeError("本机还没有 SenseVoice 模型：先正常启动一次陪伴程序（会自动下载），再来准备 NPU 模型")
    err = _torch_can_export()
    if err:
        raise RuntimeError(err)
    out = model_path(SENSEVOICE_DIR, cfg)
    shutil.rmtree(out, ignore_errors=True)
    _optimum_export(["--model", str(src), "--trust-remote-code", str(out)])
    if not list(out.glob("*.xml")):
        raise RuntimeError("转换完了却没找到模型文件")
    _mark_ok(out, {"source": str(src)})
    return out


# NPU 编译不了动态长度的 SenseVoice（实机：Unsqueeze cannot compute output bounds），
# 要把输入固定成一段 10 秒左右。做法照抄 OpenVINO GenAI 新版（还没发布）的 sensevoice/npu/static_model.cpp：
# 帧数对齐到 16（加上 4 个前缀），按住说话时把声音补静音到正好这么长，更长的切成几段。
SENSEVOICE_NPU_DIR = "sensevoice-npu"
SV_WINDOW_S = 10


def sv_frames(samples: int) -> int:
    """FunASR 特征的帧数：25ms 窗、10ms 步长的 fbank，再每 6 帧叠一帧。"""
    fb = 1 if samples < 400 else 1 + (samples - 400) // 160
    return (fb + 5) // 6


def sv_static_frames(window_s: int = SV_WINDOW_S) -> int:
    n = sv_frames(window_s * 16000)
    return (n + 4 + 15) // 16 * 16 - 4


def sv_samples_for_frames(frames: int) -> int:
    """正好得到 frames 帧的最长声音（样本数）。"""
    return (frames * 6 - 1) * 160 + 400 + 159


def build_sensevoice_static(cfg: dict | None = None) -> Path:
    """从转好的 SenseVoice 做一份固定输入长度的，给 NPU 用（几秒钟；只在第一次或源模型更新后做）。"""
    import openvino as ov

    src = model_path(SENSEVOICE_DIR, cfg)
    out = model_path(SENSEVOICE_NPU_DIR, cfg)
    frames = sv_static_frames()
    stamp = {"source": str(src), "frames": frames, "src_ok": (src / ".ok").stat().st_mtime if (src / ".ok").exists() else 0}
    try:
        if json.loads((out / ".ok").read_text(encoding="utf-8")).get("built") == stamp:
            return out
    except (OSError, ValueError, AttributeError):
        pass
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    model = ov.Core().read_model(str(src / "openvino_model.xml"))
    names = {i.get_any_name() for i in model.inputs}
    shapes = {"input_features": ov.PartialShape([1, frames, 560])}
    for n in ("speech_lengths", "language", "textnorm"):
        if n in names:
            shapes[n] = ov.PartialShape([1])
    model.reshape(shapes)
    ov.save_model(model, str(out / "openvino_model.xml"), compress_to_fp16=False)
    for f in src.iterdir():
        if f.is_file() and f.name not in ("openvino_model.xml", "openvino_model.bin", ".ok"):
            shutil.copy2(f, out / f.name)
    _mark_ok(out, {"built": stamp})
    return out


def _download(repo: str, out: Path) -> None:
    from .config import ensure_hf_mirror

    ensure_hf_mirror()
    from huggingface_hub import snapshot_download

    snapshot_download(repo_id=repo, local_dir=str(out))


def prepare_embed(cfg: dict | None = None) -> Path:
    out = model_path(EMBED_DIR, cfg)
    repo = (cfg or {}).get("embed_model", "") or EMBED_REPO
    shutil.rmtree(out, ignore_errors=True)
    _download(repo, out)
    _mark_ok(out, {"source": repo})
    return out


def prepare_llm(cfg: dict | None = None) -> Path:
    """NPU 上的大模型：[npu] llm_model 填了就先下那个；否则（或下不到）从原版自己转（要 16GB 以上内存、二三十分钟）。"""
    out = model_path(LLM_DIR, cfg)
    want = (cfg or {}).get("llm_model", "") or ""
    repos = [want] if want else LLM_REPOS
    errs = []
    for repo in repos:
        shutil.rmtree(out, ignore_errors=True)
        try:
            _download(repo, out)
            if list(out.glob("openvino_model.xml")):
                _mark_ok(out, {"source": repo})
                return out
            errs.append(f"{repo}：里面没有 OpenVINO 模型")
        except Exception as e:  # noqa: BLE001
            errs.append(f"{repo}：{e}")
    if errs:
        log.warning("下载转好的模型没成功（%s），改为从 %s 自己转换", "；".join(errs), LLM_SOURCE)
    from .config import ensure_hf_mirror

    ensure_hf_mirror()
    shutil.rmtree(out, ignore_errors=True)
    # NPU 推荐：对称 int4、按通道量化（group-size -1）、全部层都量化
    _optimum_export(["--model", LLM_SOURCE, "--task", "text-generation-with-past", "--weight-format", "int4",
                     "--sym", "--group-size", "-1", "--ratio", "1.0", str(out)])
    _mark_ok(out, {"source": LLM_SOURCE})
    return out


PREPARERS = {"stt": prepare_sensevoice, "guides": prepare_embed, "llm": prepare_llm}
LABELS = {"stt": "语音识别（SenseVoice）", "guides": "攻略语义搜索", "llm": "大模型（Qwen3 4B）"}


def prepare(which: list[str], cfg: dict | None = None, say=print) -> bool:
    """准备几样模型。say 用来报进度（命令行是 print，设置页是状态栏）。返回是否全部成功。
    一样失败了接着做下一样；报进度本身出错（比如控制台编码）也不能打断。"""
    raw = say

    def say(msg):
        try:
            raw(msg)
        except Exception:  # noqa: BLE001
            try:
                raw(msg.encode("ascii", "replace").decode("ascii"))
            except Exception:  # noqa: BLE001
                pass

    ok = True
    for k in which:
        have = model_path({"stt": SENSEVOICE_DIR, "guides": EMBED_DIR, "llm": LLM_DIR}[k], cfg)
        if ready(have.name, cfg) and any(f.stat().st_size > 1_000_000 for f in have.glob("*.bin")):
            say(f"[✓] {LABELS[k]}：已经有了，不用重新下载")
            continue
        say(f"准备 {LABELS[k]}…")
        try:
            p = PREPARERS[k](cfg)
            say(f"[✓] {LABELS[k]}：{p}")
        except Exception as e:  # noqa: BLE001
            ok = False
            say(f"[✗] {LABELS[k]}：{e}")
    return ok


# 开关对应的配置项：模型准备好、电脑有 NPU，就把这些打开（大模型改动大——换模型、开口变慢——不自动切，设置页一点就换）
SWITCHES = {"stt": ("stt.device", "npu"), "guides": ("guides.semantic", True)}
PIP_MIRRORS = ["https://pypi.org/simple/", "https://mirrors.cloud.tencent.com/pypi/simple/"]


def _pip(args: list[str], say=print) -> bool:
    """用陪伴程序自己的 Python 装包。玩家设了 PIP_INDEX_URL 就用它，否则先官方源、不行换腾讯云镜像。"""
    idx = [os.environ["PIP_INDEX_URL"]] if os.environ.get("PIP_INDEX_URL") else PIP_MIRRORS
    for url in idx:
        say(f"安装：{' '.join(args)}（下载源 {url}）")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-i", url, *args],
                           cwd=str(APP_DIR), capture_output=True, text=True, encoding="utf-8", errors="replace", env=utf8_env())
        if r.returncode == 0:
            return True
        tail = "\n".join((r.stderr or r.stdout or "").strip().splitlines()[-4:])
        say(f"[!] 没装上：{tail}")
    return False


def ensure_deps(say=print) -> bool:
    """NPU 要用的组件没装就装上（OpenVINO 等）；PyTorch 太新（2.16 删了 jit.trace，转换不了模型）就换 2.15。
    以前要先双击 npu.bat，现在设置页点“准备模型”、或者运行 --npu-setup 都会自己装。"""
    global _devices
    import importlib.util

    need = [m for m in ("openvino", "openvino_genai", "optimum.intel") if _missing(m)]
    if need:
        say(f"还没装 NPU 组件（{'、'.join(need)}），先装上，几分钟…")
        if not _pip(["-r", str(APP_DIR / "requirements-npu.txt")], say):
            return False
        importlib.invalidate_caches()
        _devices = None   # 装好了重新检测设备
    r = subprocess.run([sys.executable, "-c", "import torch,sys; sys.exit(0 if hasattr(torch.jit,'trace') else 3)"],
                       capture_output=True, env=utf8_env())
    if r.returncode == 3:
        say("现在的 PyTorch 太新，转换不了模型，换成 2.15 版（语音照常能用）…")
        if not _pip(["torch>=2.6,<2.16"], say):
            say("[!] PyTorch 换不了（陪伴程序开着时文件被占用）。关掉陪伴程序，双击 companion\\npu.bat 再来一次")
            return False
    return True


def _missing(mod: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(mod) is None
    except (ImportError, ValueError):
        return True


def enable_switches(keys: list[str], cfg: dict | None = None, app_dir: Path = APP_DIR, say=print) -> list[str]:
    """把准备好的几项开关写进 config.local.toml（设置页读写的同一个文件）。没有 NPU 时不开（攻略搜索除外，CPU 也能跑）。"""
    from .settings_store import SettingsStore

    st = SettingsStore(app_dir)
    on = []
    for k in keys:
        if k not in SWITCHES or not ready({"stt": SENSEVOICE_DIR, "guides": EMBED_DIR}[k], cfg):
            continue
        if k != "guides" and not has_npu():
            continue
        path, val = SWITCHES[k]
        st.set(path, val)
        on.append(k)
    if on:
        st.save_app()
        say(f"已打开：{'、'.join(LABELS[k] for k in on)}（陪伴程序开着的话会自动换上，语音识别那项会自动重启）")
    return on


def cmd_setup(cfg: dict, which: str = "all", enable: bool = True) -> int:
    """python -m spiritpal --npu-setup [tts,stt,guides,llm|all]：装组件、准备模型、打开开关，一条命令全做完。"""
    utf8_console()
    npu_cfg = cfg.get("npu", {}) or {}
    if not ensure_deps():
        print("\nNPU 组件没装上（网络不通？），原来的功能不受影响。把上面的内容截图发到 GitHub Issues。")
        return 1
    print(summary(npu_cfg))
    if not has_npu():
        print("（没有 NPU 也可以先准备好模型，换到有 NPU 的电脑上就能直接用）")
    keys = list(PREPARERS) if which in ("", "all") else [k.strip() for k in which.split(",") if k.strip() in PREPARERS]
    ok = prepare(keys, npu_cfg)
    if enable:
        enable_switches(keys, npu_cfg)
    if ok and "llm" in keys:
        print("大模型也准备好了：想用就在设置 → 灵智 → 用哪里的模型 选“英特尔 NPU”（不占显存，但开口慢 5~10 秒，只建议显存不够时用）。")
    print("\n全部准备好了。" if ok else "\n有的没准备好，按上面的提示处理后再运行一次。")
    return 0 if ok else 1
