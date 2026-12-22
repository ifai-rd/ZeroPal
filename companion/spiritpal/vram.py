"""查显卡还剩多少显存（只读，不占显卡）。

连崩三次：游戏 + 本地大模型 + 语音合成把 12GB 显存占满，进战斗时游戏再要一点，
大模型分配显存失败直接崩溃，游戏跟着崩。所以问大模型之前先看一眼剩多少，不够就不带图或者先不问。
查不到（没有 NVIDIA 显卡、没装驱动）时返回 None，调用方当作“不知道”，照常工作。
"""
from __future__ import annotations

import logging
import subprocess
import sys
import time

log = logging.getLogger("spiritpal.vram")

_cache: tuple[float, int | None] = (0.0, None)
_broken = False


def _query() -> int | None:
    global _broken
    if _broken:
        return None
    try:
        import pynvml  # nvidia-ml-py，装了就用（最快）

        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        return int(pynvml.nvmlDeviceGetMemoryInfo(h).free // (1024 * 1024))
    except Exception:  # noqa: BLE001
        pass
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0   # CREATE_NO_WINDOW：别闪黑框
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2, creationflags=flags)
        return int(out.stdout.strip().splitlines()[0])
    except Exception as e:  # noqa: BLE001
        _broken = True
        log.debug("查不到显存（%s），显存保护不生效", e)
        return None


def free_mb(max_age: float = 1.0) -> int | None:
    """显卡剩余显存（MB），1 秒内重复查用缓存。"""
    global _cache
    now = time.time()
    if now - _cache[0] > max_age:
        _cache = (now, _query())
    return _cache[1]
