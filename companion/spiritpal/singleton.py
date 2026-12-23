"""陪伴程序只能开一个。

实机：重开了 7 次游戏，每次都多启动一个陪伴程序，旧的没关。7 个程序看同一份游戏状态、各说各的，
玩家一动就一下子冒出一串话。现在启动时先锁住一个文件，锁不到说明已经有一个在跑，新的直接退出。
程序退出（包括崩溃、被任务管理器结束）时系统会自动放开锁，不会留下“假占用”。
"""
from __future__ import annotations

import os
from pathlib import Path

_held = None  # 拿到的锁文件要一直开着，程序结束才放开


def acquire(path: Path) -> bool:
    """拿到锁返回 True；已经有别的陪伴程序拿着就返回 False。"""
    global _held
    if _held is not None:
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    try:
        f.seek(0)
        f.truncate()
        f.write(f" pid={os.getpid()}")   # 开头空一格：第一个字节锁着，别的程序读不到（control.lock_pid）
        f.flush()
    except OSError:
        pass  # Windows 锁住的字节写不了也没关系，锁本身才是关键
    _held = f
    return True


def release():
    global _held
    if _held is not None:
        try:
            _held.close()
        finally:
            _held = None
