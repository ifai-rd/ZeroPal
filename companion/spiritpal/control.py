"""控制窗口和陪伴程序之间的联系：看状态、运行、停止、重启。

陪伴程序开着时一直锁着 spiritpal.lock（见 singleton.py），并在本机开一个小接口（只有本机能连）。
控制窗口（settings_ui.py）、`python -m spiritpal --status / --stop` 都从这里走。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from .config import APP_DIR

# 每个零伴文件夹一个名字：电脑上放了两份时，不会管错
NAME = "ZeroPal-" + hashlib.md5(str(Path(__file__).resolve()).lower().encode()).hexdigest()[:8]
LOCK = APP_DIR / "spiritpal.lock"
RUN_LOG = APP_DIR / "start.log"   # 从控制窗口运行时，启动过程的输出（没起来时看这个）
STATES = {"off": "没有运行", "starting": "正在启动", "ready": "准备好了", "failed": "启动出错"}


# ---------------------------------------------------------------- 陪伴程序这一头
def serve(parent, status, stop, name: str = NAME):
    """status() 返回状态字典；stop() 让程序正常退出。"""
    from PySide6.QtNetwork import QLocalServer

    srv = QLocalServer(parent)
    srv.setSocketOptions(QLocalServer.UserAccessOption)
    if not srv.listen(name):
        QLocalServer.removeServer(name)   # 上次没正常退出留下的
        srv.listen(name)

    def come():
        while c := srv.nextPendingConnection():
            c.readyRead.connect(lambda c=c: answer(c))
            c.disconnected.connect(c.deleteLater)
            if c.canReadLine():
                answer(c)

    def answer(c):
        if not c.canReadLine():
            return
        cmd = bytes(c.readLine()).decode("utf-8", "replace").strip()
        out = {**status(), "pid": os.getpid()} if cmd == "status" else {"ok": cmd == "stop"}
        c.write((json.dumps(out, ensure_ascii=False) + "\n").encode())
        c.flush()
        c.disconnectFromServer()
        if cmd == "stop":
            stop()
    srv.newConnection.connect(come)
    return srv


# ---------------------------------------------------------------- 控制这一头
def ask(cmd: str, name: str = NAME, wait: float = 1.5) -> dict | None:
    """问一句。没人应（没开，或刚启动还没准备好接口）返回 None。会等，别在界面线程里用。"""
    from PySide6.QtNetwork import QLocalSocket

    s = QLocalSocket()
    s.connectToServer(name)
    if not s.waitForConnected(int(wait * 1000)):
        return None
    s.write(cmd.encode() + b"\n")
    s.flush()
    end = time.monotonic() + wait
    while not s.canReadLine() and time.monotonic() < end:
        if not s.waitForReadyRead(200) and not s.canReadLine() and s.state() != QLocalSocket.LocalSocketState.ConnectedState:
            break
    try:
        return json.loads(bytes(s.readLine()).decode("utf-8"))
    except ValueError:
        return None


def is_locked(lock: Path | None = None) -> bool:
    """陪伴程序开着吗。只看，不去抢锁（抢锁会让正好在启动的那个以为已经开了一个）。"""
    try:
        with open(lock or LOCK, "rb", buffering=0) as f:
            if os.name == "nt":
                f.read(1)   # 被锁住的字节读不出来
                return False
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def lock_pid(lock: Path | None = None) -> int | None:
    try:
        with open(lock or LOCK, "rb", buffering=0) as f:
            f.seek(1)   # 第一个字节锁着，读不了
            m = re.match(rb"pid=(\d+)", f.read(40))
            return int(m.group(1)) if m else None
    except OSError:
        return None


def status(name: str = NAME, lock: Path | None = None) -> dict:
    """{"state": off / starting / ready / failed, "text": 正在做什么, "game": 连上游戏没有, "pid": …}"""
    if not is_locked(lock):
        return {"state": "off", "text": "", "game": False, "pid": None}
    return ask("status", name) or {"state": "starting", "text": "", "game": False, "pid": lock_pid(lock)}


def run(restart: bool = False) -> subprocess.Popen:
    """在后台运行陪伴程序，不开黑窗口。走 start.bat，文件夹权限不对时它会修。"""
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "SPIRITPAL_FROM_WINDOW": "1"}
    env.pop("SPIRITPAL_RESTART", None)
    if restart:
        env["SPIRITPAL_RESTART"] = "1"   # 旧的还在退出，等它退干净再开
    cmd = ["cmd", "/c", str(APP_DIR / "start.bat")] if os.name == "nt" else [sys.executable, "-m", "spiritpal"]
    with open(RUN_LOG, "wb") as out:
        return subprocess.Popen(cmd, cwd=str(APP_DIR), env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,  # noqa: S603
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def stop(wait: float = 15.0, name: str = NAME, lock: Path | None = None) -> bool:
    """停掉陪伴程序：先请它正常退出，过了 wait 秒还不走（或根本不应）就结束它。返回停没停下来。"""
    if not is_locked(lock):
        return True
    pid = lock_pid(lock)
    asked = ask("stop", name, 3.0)
    end = time.monotonic() + (wait if asked else 0)
    while is_locked(lock) and time.monotonic() < end:
        time.sleep(0.2)
    if is_locked(lock) and pid and lock_pid(lock) == pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        end = time.monotonic() + 5
        while is_locked(lock) and time.monotonic() < end:
            time.sleep(0.2)
    return not is_locked(lock)


def why_failed() -> str:
    """没启动起来时，挑一句最有用的话。"""
    try:
        lines = [x.strip() for x in RUN_LOG.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    except OSError:
        return ""
    bad = [x for x in lines if re.search(r"ERROR|Error:|失败|找不到|还没安装", x)]
    return (bad or lines or [""])[-1][-160:]


def open_window():
    """打开控制窗口。已经开着一个时，它自己会把那个叫到前面。"""
    if os.name == "nt":   # 玩家刚点过，前台权限在这个进程手里，让出去，窗口才能跳到最前面
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")   # 不带黑窗口
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPIRITPAL_")}
    subprocess.Popen([str(quiet if quiet.exists() else exe), "-m", "spiritpal.settings_ui"], cwd=str(APP_DIR), env=env)  # noqa: S603


def cmd_status() -> int:
    s = status()
    print("零伴：" + STATES[s["state"]] + (f"（{s['text']}）" if s["text"] else "") +
          ("，已连上游戏" if s["game"] else "，还没连上游戏" if s["state"] == "ready" else ""))
    return 0 if s["state"] == "ready" else 3


def cmd_stop() -> int:
    ok = stop()
    print("零伴已停止" if ok else "没停下来：在任务管理器里结束 python.exe，或者重启电脑")
    return 0 if ok else 1
