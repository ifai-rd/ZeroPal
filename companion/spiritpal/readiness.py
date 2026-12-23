"""哪些声音引擎、哪些大模型已经装好了；没装的怎么装。设置页用它决定哪些能选、哪些旁边给下载按钮。

这里不碰界面，方便测试。检查只看本机（硬盘和本机端口），不联网；下载的函数用 say(文字) 报进度，失败抛 RuntimeError。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import string
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from .config import APP_DIR

GSV_REPO = "lj1995/GPT-SoVITS-windows-package"
GSV_FILE = "GPT-SoVITS-v2pro-20250604.7z"      # 官方 Windows 整合包，自带 Python 环境和底模
GSV_SHA256 = "bd60d0796553ff05d8568136e199c13e0dc22ebe2ed24273134e34ed6f215cd6"
# 魔搭上的同一个文件（校验码一样），国内比 HuggingFace 和 hf-mirror 快得多
GSV_MODELSCOPE = f"https://www.modelscope.cn/models/FlowerCry/gpt-sovits-7z-pacakges/resolve/master/{GSV_FILE}"
GSV_NEED_GB = 25                                # 压缩包约 8 GB + 解压后约 11 GB，留点余量
OLLAMA_URL = "https://ollama.com/download"
RECOMMENDED_MODELS = (("qwen3.5:4b", "默认，12GB 显存边玩边聊最稳"), ("qwen3.5:9b", "效果更好，要 16GB 显存"), ("qwen3.5:2b", "显存 6GB 以下用"))


# ---------------------------------------------------------------- 声音
def has_en_model() -> bool:
    """Kokoro 念英文单词要用的小模型（spaCy 的 en_core_web_sm）。"""
    return importlib.util.find_spec("en_core_web_sm") is not None


def install_en_model() -> bool:
    """从仓库自带的 vendor 文件夹装，不联网。缺了它，misaki 会去 GitHub 下载，连不上时直接退出，整个 Kokoro 都用不了。"""
    if has_en_model():
        return True
    whl = sorted((Path(__file__).resolve().parents[2] / "vendor").glob("en_core_web_sm-*.whl"))
    if not whl:
        return False
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--no-index", str(whl[-1])], check=False,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    importlib.invalidate_caches()
    return has_en_model()


def kokoro_problem() -> str:
    from .tts import kokoro_local_dir

    if importlib.util.find_spec("kokoro") is None:
        return "语音组件没装好，重新双击 setup.bat"
    snap = kokoro_local_dir()
    if not snap or not list((snap / "voices").glob("zf_*.pt")):
        return "模型还没下载（约 350 MB）"
    if not has_en_model():
        return "还差念英文单词的小模型（自带，不用联网）"
    return ""


def is_gsv_dir(d: str | Path) -> bool:
    d = Path(d) if d else None
    return bool(d and (d / "api_v2.py").is_file() and (d / "runtime" / "python.exe").is_file()
                and (d / "GPT_SoVITS" / "pretrained_models").is_dir())


def find_gsv_dir(cfg: dict, roots: list[Path] | None = None) -> str:
    """GPT-SoVITS 装在哪：设置里填的优先，再看各个盘根目录和 ZeroPal 旁边叫 GPT-SoVITS… 的文件夹。"""
    if is_gsv_dir(cfg.get("dir", "")):
        return str(cfg["dir"])
    if roots is None:
        roots = [APP_DIR.parent, APP_DIR.parent.parent]
        if os.name == "nt":
            roots += [Path(f"{c}:\\") for c in string.ascii_uppercase[2:] if os.path.exists(f"{c}:\\")]
    for r in roots:
        try:
            hits = sorted(r.glob("GPT-SoVITS*"), reverse=True)
        except OSError:
            continue
        for d in hits:
            for x in (d, *(p for p in sorted(d.glob("GPT-SoVITS*")) if p.is_dir())):   # 解压时多套了一层
                if is_gsv_dir(x):
                    return str(x)
    return ""


def port_open(url: str, default: int) -> bool:
    import socket

    u = urlparse(url)
    try:
        with socket.create_connection((u.hostname or "127.0.0.1", u.port or default), timeout=0.5):
            return True
    except OSError:
        return False


def gsv_problem(cfg: dict) -> str:
    launch = str(cfg.get("launch", "") or "")
    if launch and (Path(launch).exists() or not Path(launch).suffix):   # 不带后缀的当成命令，不检查
        return ""
    if find_gsv_dir(cfg) or port_open(cfg.get("url", "http://127.0.0.1:9880/tts"), 9880):
        return ""
    return "还没装 GPT-SoVITS（下载约 8 GB，装好约 11 GB）"


def tts_problems(tts_cfg: dict) -> dict[str, str]:
    """每个声音引擎一条：空字符串 = 能用，否则是给人看的原因。"""
    return {"kokoro": kokoro_problem(), "gptsovits": gsv_problem(tts_cfg.get("gptsovits", {}) or {}),
            "sapi": "" if os.name == "nt" else "只有 Windows 有", "none": ""}


# ---------------------------------------------------------------- 大脑
def ollama_exe() -> str:
    if os.name == "nt":
        p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        if p.exists():
            return str(p)
    return shutil.which("ollama") or ""


def ollama_models(base: str) -> list[str] | None:
    """已经下载的模型。先问服务；服务没开就看硬盘上的清单（不去拉起服务）。没装 Ollama 返回 None。"""
    import httpx

    from .netutil import client_kwargs

    try:
        r = httpx.get(f"{base.rstrip('/')}/api/tags", timeout=3, **client_kwargs(base))
        r.raise_for_status()
        return sorted(m.get("name", "") for m in r.json().get("models", []) if m.get("name"))
    except (httpx.HTTPError, ValueError):
        pass
    if not ollama_exe():
        return None
    root = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models") / "manifests"
    out = []
    for f in root.glob("*/*/*/*"):
        if f.is_file():
            ns, name, tag = f.parts[-3:]
            out.append(f"{name}:{tag}" if ns == "library" else f"{ns}/{name}:{tag}")
    return sorted(out)


def has_model(names: list[str] | None, model: str) -> bool:
    return bool(names) and (model in names or f"{model}:latest" in names)


def brain_problems(llm_cfg: dict) -> dict:
    """{"local": 原因, "npu": 原因, "models": [已下载的]}；空字符串 = 能用。"""
    from . import npu

    names, local = [], ""
    if str(llm_cfg.get("provider", "ollama")) != "openai":   # openai = 自己搭的本机服务，不查
        got = ollama_models(str(llm_cfg.get("base_url", "http://127.0.0.1:11434")))
        names = got or []
        local = "还没装 Ollama" if got is None else ("" if got else "还没下载模型")
    if not npu.devices():
        npu.recheck()   # 可能刚装好组件
    if npu.devices() and not npu.has_npu():
        on_npu = "这台电脑没有英特尔 NPU"
    elif not npu.devices():
        on_npu = "NPU 组件和模型还没装"
    else:
        on_npu = "" if npu.ready(npu.LLM_DIR) else "NPU 用的模型还没下载（约 2.5 GB）"
    return {"local": local, "npu": on_npu, "models": names}


# ---------------------------------------------------------------- 下载安装
def _gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def download(url: str | list[str], dest: Path, say, sha256: str = "") -> Path:
    """能断点续传的下载。下完核对大小，有校验码也核对。给几个地址（同一个文件）时，断了就换下一个接着下。"""
    import httpx

    part = dest.with_name(dest.name + ".part")
    last, tries = 0.0, 0
    urls = [url] if isinstance(url, str) else list(url)
    while True:
        have = part.stat().st_size if part.exists() else 0
        try:
            with httpx.stream("GET", urls[0], headers={"Range": f"bytes={have}-"} if have else {}, follow_redirects=True,
                              timeout=httpx.Timeout(30 if len(urls) > 1 else 60, connect=20)) as r:
                if r.status_code == 416:   # 已经下完了
                    break
                r.raise_for_status()
                if have and r.status_code != 206:
                    have = 0
                total = have + int(r.headers.get("Content-Length", 0) or 0)
                with open(part, "ab" if have else "wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
                        have += len(chunk)
                        tries = 0
                        if time.time() - last > 1:
                            last = time.time()
                            say(f"下载中 {_gb(have)} / {_gb(total)}" if total else f"下载中 {_gb(have)}")
                if total and have < total:
                    raise httpx.ReadError("连接断了")
            break
        except httpx.HTTPError as e:
            tries += 1
            if tries > 5:
                raise RuntimeError(f"下载断了（{e}）。再试一次会接着下") from e
            urls.append(urls.pop(0))
            say("网络断了一下，换个地址接着下…" if len(urls) > 1 else "网络断了一下，正在接着下…")
            time.sleep(3 * tries)
    if sha256:
        say("正在核对文件…")
        h = hashlib.sha256()
        with open(part, "rb") as f:
            while b := f.read(1 << 22):
                h.update(b)
        if h.hexdigest() != sha256:
            part.unlink()
            raise RuntimeError("下载的文件不完整，已删掉，请再试一次")
    os.replace(part, dest)
    return dest


def fastest_first(urls: list[str], seconds: float = 4.0) -> list[str]:
    """每个地址试几秒，快的排前面；连不上的放最后。"""
    import httpx

    def speed(u: str) -> float:
        got, t0 = 0, time.time()
        try:
            with httpx.stream("GET", u, headers={"Range": "bytes=0-33554431"}, follow_redirects=True, timeout=httpx.Timeout(seconds, connect=seconds)) as r:
                r.raise_for_status()
                for chunk in r.iter_bytes(1 << 16):
                    got += len(chunk)
                    if time.time() - t0 > seconds:
                        break
        except httpx.HTTPError:
            pass
        return got / max(0.05, time.time() - t0)

    return sorted(urls, key=speed, reverse=True)


def install_kokoro(say) -> None:
    from .config import ensure_hf_mirror
    from .tts import KOKORO_REPO

    if not install_en_model():
        raise RuntimeError("念英文单词的小模型没装上：检查 vendor 文件夹里有没有 en_core_web_sm 开头的文件，再重新双击 setup.bat")
    if not kokoro_problem():
        return
    say("正在下载 Kokoro 语音模型，约 350 MB…")
    ensure_hf_mirror()
    from huggingface_hub import snapshot_download

    snapshot_download(repo_id=KOKORO_REPO, allow_patterns=["config.json", "*.pth", "voices/*"])
    if kokoro_problem():
        raise RuntimeError(kokoro_problem())


def install_gsv(parent: Path, say) -> str:
    """下载官方整合包并解压到 parent，返回装好的文件夹。"""
    parent.mkdir(parents=True, exist_ok=True)
    pack = parent / GSV_FILE
    if not pack.exists():
        free = shutil.disk_usage(parent).free
        if free < GSV_NEED_GB * 1e9:
            raise RuntimeError(f"{parent} 只剩 {_gb(free)}，要留出 {GSV_NEED_GB} GB，换个盘再装")
        say("正在试哪个下载源快…")
        bases = dict.fromkeys(b.rstrip("/") for b in (os.environ.get("HF_ENDPOINT", ""), "https://huggingface.co", "https://hf-mirror.com") if b)
        urls = fastest_first([GSV_MODELSCOPE] + [f"{b}/{GSV_REPO}/resolve/main/{GSV_FILE}" for b in bases])
        say(f"从 {urlparse(urls[0]).hostname} 下载")
        download(urls, pack, say, GSV_SHA256)
    say("正在解压，要几分钟…")
    cmds = []
    for p in (Path(os.environ.get("ProgramFiles", "")) / "7-Zip" / "7z.exe",):
        if p.exists():
            cmds.append([str(p), "x", "-y", f"-o{parent}", str(pack)])
    tar = Path(os.environ.get("SystemRoot", "")) / "System32" / "tar.exe"
    cmds.append([str(tar) if tar.exists() else "tar", "-xf", str(pack), "-C", str(parent)])
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            continue
        found = find_gsv_dir({}, [parent])
        if r.returncode == 0 and found:
            pack.unlink()   # 自己下的压缩包，解压成功就不留着占 8 GB
            return found
    raise RuntimeError(f"没能自动解压。请用 7-Zip 解压 {pack}，再点“已经装过，选文件夹”")


def pull_ollama(base: str, model: str, say) -> None:
    import httpx

    from .netutil import client_kwargs

    try:
        with httpx.stream("POST", f"{base.rstrip('/')}/api/pull", json={"model": model},
                          timeout=httpx.Timeout(300, connect=10), **client_kwargs(base)) as r:
            r.raise_for_status()
            last = 0.0
            for line in r.iter_lines():
                d = json.loads(line) if line.strip() else {}
                if d.get("error"):
                    if "redirect target" in d["error"] or "198.18." in d["error"]:
                        raise RuntimeError("被代理软件拦住了。下载时先关掉 Clash 这类代理，或者在它的 fake-ip-filter 里加上 +.ollama.com 和 +.r2.cloudflarestorage.com")
                    raise RuntimeError(re.sub(r"https?://\S+", "（网址）", d["error"])[:120])
                if d.get("status") == "success":
                    return
                if time.time() - last > 1:
                    last = time.time()
                    done, total = d.get("completed") or 0, d.get("total") or 0
                    say(f"正在下载 {model}：{_gb(done)} / {_gb(total)}" if total else f"正在下载 {model}…")
    except httpx.HTTPError as e:
        raise RuntimeError(f"下载断了（{e}）。再点一次会接着下") from e
    raise RuntimeError("下载没做完，再点一次会接着下")


def import_voice_zip(path: Path, dest: Path | None = None) -> int:
    """把声音包压缩包放进 my_voices/gsv。只收声音文件，返回放进去几个文件。"""
    dest = dest or APP_DIR / "my_voices" / "gsv"
    ok = {".ckpt", ".pth", ".wav", ".json", ".txt", ".md"}
    n = 0
    with zipfile.ZipFile(path) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        packs = {str(Path(i.filename).parent) for i in files if Path(i.filename).name == "voices.json"}
        if not packs:
            raise RuntimeError("这个压缩包里没有 voices.json，不是声音包")
        for i in files:
            p = Path(i.filename)
            if str(p.parent) not in packs or p.suffix.lower() not in ok:
                continue
            folder = p.parent.name or path.stem
            if folder in ("", ".", ".."):
                continue
            out = dest / folder / p.name
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".tmp")
            with z.open(i) as src, open(tmp, "wb") as f:
                shutil.copyfileobj(src, f, 1 << 20)
            os.replace(tmp, out)
            n += 1
    return n
