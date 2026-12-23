"""一个桌面图标管两件事：零伴没开时启动，开着时再双击就打开设置；在设置页里点重启不会被当成“再双击”。"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

COMPANION = Path(__file__).resolve().parents[1] / "companion"
sys.path.insert(0, str(COMPANION))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication  # noqa: E402

from spiritpal import __main__ as m, settings_ui, singleton, summon  # noqa: E402

app = QCoreApplication.instance() or QCoreApplication([])
name = f"zeropal-test-{os.getpid()}"
hits = []
srv = summon.listen(app, lambda: hits.append(1), name)
code = "import sys; sys.path.insert(0, sys.argv[1]); from spiritpal.summon import call; print(call(sys.argv[2]))"


def call(n):
    p = subprocess.Popen([sys.executable, "-c", code, str(COMPANION), n], stdout=subprocess.PIPE, text=True)
    end = time.monotonic() + 30
    while p.poll() is None and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return p.communicate(timeout=5)[0].strip()


assert call(name) == "True" and hits == [1]
assert call(name) == "True" and hits == [1, 1], "第二次叫也要应"
assert call(name + "-没人") == "False" and len(hits) == 2
print("开着的那个会应 ok")

# 叫不应：单独开设置窗口
ran = []
old = summon.subprocess.Popen
summon.subprocess.Popen = lambda cmd, **k: ran.append(cmd)
summon.open_settings(COMPANION, name + "-没人")
summon.subprocess.Popen = old
assert ran and ran[0][1:] == ["-m", "spiritpal.settings_ui"] and hasattr(settings_ui, "main"), ran
print("叫不应就单独开 ok")

# main()：锁被占着时，平时双击 = 开设置；设置页叫的重启 = 等旧的退出
with tempfile.TemporaryDirectory() as t:
    m.APP_DIR = Path(t)
    opened, started = [], []
    summon.open_settings = lambda d, *a: opened.append(d)

    class Started(Exception):
        pass

    def boot():
        started.append(1)
        raise Started
    m.setup_logging = boot
    hold = subprocess.Popen([sys.executable, "-c", "import sys,time; sys.path.insert(0, sys.argv[1]); from spiritpal.singleton import acquire;"
                             "from pathlib import Path; print(acquire(Path(sys.argv[2])), flush=True); time.sleep(float(sys.argv[3]))",
                             str(COMPANION), str(Path(t) / "spiritpal.lock"), "4"], stdout=subprocess.PIPE, text=True)
    assert hold.stdout.readline().strip() == "True"
    sys.argv = ["spiritpal"]
    m.main()
    assert opened == [Path(t)] and not started
    os.environ["SPIRITPAL_RESTART"] = "1"
    try:
        m.main()
    except Started:
        pass
    assert started and len(opened) == 1, "重启要等旧的退出，不能变成打开设置"
    assert "SPIRITPAL_RESTART" not in os.environ
    singleton.release()
    hold.wait()
print("双击和重启分得清 ok")
