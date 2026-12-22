"""用自己的录音当声音（GPT-SoVITS）：把录音整理成参考音频，检查能不能用。

场景：拍了室友的照片做成角色，再让室友录一段话，角色就用他的声音说话。
前提：录音的人知道并同意。没勾“已同意”就不用这段录音。
录音只存在本机 companion/my_voices/ 里，不进仓库。
"""
from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np

MIN_SEC, MAX_SEC = 3.0, 10.0   # GPT-SoVITS 的参考音频要 3~10 秒


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    from .tts import _wav_bytes_to_np

    return _wav_bytes_to_np(Path(path).read_bytes())


def write_wav(path: Path, audio: np.ndarray, rate: int):
    a = np.clip(audio, -1, 1)
    pcm = (a * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())


def trim_silence(audio: np.ndarray, rate: int, thresh: float = 0.02) -> np.ndarray:
    loud = np.flatnonzero(np.abs(audio) > thresh)
    if loud.size == 0:
        return audio[:0]
    pad = int(0.15 * rate)
    return audio[max(0, loud[0] - pad): loud[-1] + pad]


def pause_cut(audio: np.ndarray, rate: int, lo: float = 4.0, hi: float = 9.8) -> int:
    """在 lo~hi 秒之间找最安静的 0.1 秒（多半是句子之间的停顿），返回切点。
    实测：直接在 9.5 秒硬切会切在半句话上，克隆出来的声音会怪。"""
    win = int(0.1 * rate)
    a, b = int(lo * rate), min(len(audio), int(hi * rate))
    if b - a <= win:
        return b
    seg = np.abs(audio[a:b])
    energy = np.convolve(seg, np.ones(win) / win, mode="valid")
    return a + int(np.argmin(energy)) + win // 2


def make_reference(audio: np.ndarray, rate: int, dest: Path) -> tuple[Path, float]:
    """去掉头尾静音；超过 10 秒就在 4~9.8 秒之间找个停顿切开；存成 16 位 wav。太短（不到 3 秒）报错。"""
    a = trim_silence(np.asarray(audio, dtype=np.float32), rate)
    sec = len(a) / rate
    if sec < MIN_SEC:
        raise ValueError(f"录音太短（有声音的部分只有 {sec:.1f} 秒），至少要 3 秒，最好 5~10 秒")
    if sec > MAX_SEC:
        a = trim_silence(a[: pause_cut(a, rate)], rate)
    peak = float(np.max(np.abs(a))) or 1.0
    a = a * min(1.0, 0.9 / peak) if peak > 0.9 else a
    write_wav(dest, a, rate)
    return dest, len(a) / rate


def check(voice: dict) -> str:
    """自己的录音能不能用；能用返回空字符串，否则返回原因。"""
    path = (voice or {}).get("clone_audio") or ""
    if not path:
        return "还没选录音"
    if not Path(path).exists():
        return f"找不到录音文件 {path}"
    if not voice.get("clone_consent"):
        return "没勾“录音的人已同意”，不会用这段录音"
    if not (voice.get("clone_text") or "").strip():
        return "要填上录音里说的话（可以点“自动听写”）"
    return ""
