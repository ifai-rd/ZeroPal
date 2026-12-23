"""控制窗口：看状态、运行、停止、重启陪伴程序；关窗口不影响她；命令行也能停、能查。"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

COMPANION = Path(__file__).resolve().parents[1] / "companion"
sys.path.insert(0, str(COMPANION))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if importlib.util.find_spec("PySide6") is None:
    print("跳过：没装 PySide6")
    sys.exit(0)
from PySide6.QtWidgets import QApplication  # noqa: E402

from spiritpal import __main__ as m, control, settings_ui as ui, singleton  # noqa: E402

app = QApplication.instance() or QApplication([])
tmp = Path(tempfile.mkdtemp())
control.LOCK, control.RUN_LOG = tmp / "spiritpal.lock", tmp / "start.log"
NAME = f"zeropal-test-{os.getpid()}"
for fn in (control.ask, control.status, control.stop):   # 测试用自己的名字，不碰真开着的
    fn.__defaults__ = tuple(NAME if d == control.NAME else d for d in fn.__defaults__)

# 假的陪伴程序：拿锁、开接口、1 秒后“准备好”。mode：deaf 不开接口；stuck 收到停止也不走
FAKE = r'''
import os, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1]); mode = sys.argv[4]
if mode == "broken": print("ERROR 麦克风坏了"); sys.exit(1)
from spiritpal.singleton import acquire
end = time.monotonic() + (15 if os.environ.get("SPIRITPAL_RESTART") else 0)
while not acquire(Path(sys.argv[2])):
    if time.monotonic() > end: sys.exit(9)
    time.sleep(.1)
if mode == "deaf": time.sleep(60)
from PySide6.QtCore import QCoreApplication
from spiritpal import control
app = QCoreApplication([]); t0 = time.monotonic()
ok = lambda: time.monotonic() - t0 > 1
srv = control.serve(app, lambda: {"state": "ready" if ok() else "starting", "text": "" if ok() else "加载语音识别…", "game": False},
                    (lambda: None) if mode == "stuck" else app.quit, sys.argv[3])
app.exec()
'''


def fake(mode="ok", restart=False):
    env = {**os.environ, **({"SPIRITPAL_RESTART": "1"} if restart else {})}
    with open(control.RUN_LOG, "wb") as out:
        return subprocess.Popen([sys.executable, "-c", FAKE, str(COMPANION), str(control.LOCK), NAME, mode], env=env,
                                stdout=out, stderr=subprocess.STDOUT)


def until(cond, what, sec=20):
    end = time.monotonic() + sec
    while not cond():
        assert time.monotonic() < end, what
        app.processEvents()
        time.sleep(0.02)


# ---- 没有界面时：状态、停止
assert control.status()["state"] == "off" and control.stop()
p = fake()
until(lambda: control.status()["state"] == "starting" and control.status()["text"], "启动中要说到哪一步了")
until(lambda: control.status()["state"] == "ready", "要变成准备好了")
assert control.status()["pid"] == p.pid == control.lock_pid()
assert control.stop() and p.wait(5) == 0, "应该是正常退出"
assert control.status()["state"] == "off"
for mode in ("deaf", "stuck"):   # 不应、应了不走：最后都要能停下来
    p = fake(mode)
    until(control.is_locked, "没拿到锁")
    if mode == "stuck":
        until(lambda: control.status()["state"] == "ready", mode)
    assert control.stop(wait=1), mode
    p.wait(5)
control.LOCK.write_text("1234")   # 旧版写的格式：第一位读不到，不能猜，免得结束错程序
assert control.lock_pid() is None
control.LOCK.unlink()
print("看状态、正常停、停不下来时结束它 ok")

# ---- 窗口
runs = []
mode = ["ok"]
control.run = lambda restart=False: runs.append((restart, fake(mode[0], restart))) or runs[-1][1]
opened = []
w = ui.SettingsWindow()
pw = w.power
assert pw.btn.text() == "▶ 运行" and "没有运行" in pw.head.text() and not pw.again.isEnabled()
pw.watch()
pw.btn.click()
assert not pw.btn.isEnabled() and "正在启动" in pw.head.text(), "点了马上有反应，不能连点"
pw.btn.click()
until(lambda: pw.btn.text() == "■ 停止" and pw.btn.isEnabled(), "启动中也能停")
until(lambda: "运行中" in pw.head.text(), "要显示运行中")
assert len(runs) == 1 and "打开游戏" in pw.note.text()
pw.again.click()
until(lambda: len(runs) == 2 and not pw.doing and "运行中" in pw.head.text(), "重启后要回到运行中")
assert runs[1][0] is True and runs[0][1].wait(5) == 0 and runs[1][1].poll() is None
pw.btn.click()
assert "正在停止" in pw.head.text()
until(lambda: pw.btn.text() == "▶ 运行" and pw.btn.isEnabled(), "停了要变回运行")
assert runs[1][1].wait(5) == 0
mode[0] = "broken"
pw.btn.click()
until(lambda: "没启动起来" in pw.head.text(), "没起来要说")
assert "麦克风坏了" in pw.note.text() and pw.btn.text() == "▶ 运行" and pw.btn.isEnabled()
mode[0] = "ok"
pw.btn.click()
until(lambda: "运行中" in pw.head.text(), "出过错也能再运行")
print("运行、停止、重启、没起来 ok")

# 改了要重启的设置：开着就重启；没开就不动
hits = []
pw.restart = lambda: hits.append(1)
assert w._restart_her()
until(lambda: hits, "开着时要重启")
# 正在下载时关窗口先问；不下载时直接关，她还在
w.get_gsv.busy = True
w._confirm_clear = lambda *a: opened.append(a) or False
w.show()
assert not w.close() and opened, "下载中要先问"
w.get_gsv.busy = False
assert w.close()
app.processEvents()
assert runs[-1][1].poll() is None and control.status()["state"] == "ready", "关窗口不能把她停掉"
assert control.stop()
until(lambda: True, "")
assert not w._restart_her() or pw.running
print("关窗口不影响她 ok")

# ---- main()：已经开着时再启动 = 打开控制窗口；控制窗口叫的重启 = 等旧的退出
m.APP_DIR = tmp
shown, started = [], []
control.open_window = lambda: shown.append(1)


class Started(Exception):
    pass


def boot():
    started.append(1)
    raise Started


m.setup_logging = boot
hold = fake()
until(control.is_locked, "没拿到锁")
sys.argv = ["spiritpal"]
m.main()
assert shown and not started
os.environ["SPIRITPAL_RESTART"] = "1"
until(lambda: control.status()["state"] == "ready", "")
assert control.ask("stop")["ok"]
try:
    m.main()
except Started:
    pass
assert started and len(shown) == 1 and "SPIRITPAL_RESTART" not in os.environ
singleton.release()
hold.wait(5)
for flag, code in (("--status", 3), ("--stop", 0)):
    sys.argv = ["spiritpal", flag]
    try:
        m.main()
        raise AssertionError(flag)
    except SystemExit as e:
        assert e.code == code, (flag, e.code)
print("再启动、重启、命令行 ok")
