"""零伴已经开着时，再双击一次桌面图标，就让开着的那个打开设置页（一个图标管启动和设置）。"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

# 每个零伴文件夹一个名字：电脑上放了两份时，不会叫错
NAME = "ZeroPal-summon-" + hashlib.md5(str(Path(__file__).resolve()).lower().encode()).hexdigest()[:8]


def listen(parent, on_summon, name: str = NAME):
    """开着的那个：有人来叫就运行 on_summon。"""
    from PySide6.QtNetwork import QLocalServer

    srv = QLocalServer(parent)
    if not srv.listen(name):
        QLocalServer.removeServer(name)   # 上次没正常退出留下的
        srv.listen(name)

    def come():
        while c := srv.nextPendingConnection():
            c.close()
            c.deleteLater()
        on_summon()
    srv.newConnection.connect(come)
    return srv


def call(name: str = NAME) -> bool:
    """后开的那个：叫一声。没人应（还在启动，或没有界面）返回 False。"""
    from PySide6.QtNetwork import QLocalSocket

    if os.name == "nt":   # 玩家刚双击过，前台权限在这个进程手里，让出去，设置页才能跳到最前面
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    s = QLocalSocket()
    s.connectToServer(name)
    if not s.waitForConnected(1000):
        return False
    s.waitForDisconnected(1500)
    return True


def open_settings(app_dir: Path, name: str = NAME):
    """叫开着的那个打开设置页；叫不应就单独开一个设置窗口。"""
    if call(name):
        return
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")   # 不带黑窗口
    subprocess.Popen([str(quiet if quiet.exists() else exe), "-m", "spiritpal.settings_ui"], cwd=str(app_dir))  # noqa: S603
