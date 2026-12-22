"""设置页按屏幕可用区域定大小：4K 电视开 300% 缩放只剩约 1280×672，原来固定 1180×780 底部被裁掉。
每种屏幕尺寸开一个子进程，用 Qt offscreen 的 configfile 模拟屏幕。（没装 PySide6 就跳过）"""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]

CHILD = r"""
import sys
sys.path.insert(0, sys.argv[1])
from PySide6.QtWidgets import QApplication
app = QApplication([])
from spiritpal import settings_ui as ui
w = ui.SettingsWindow()
a = app.primaryScreen().availableGeometry()
g = w.geometry()
print(a.width(), a.height(), g.x(), g.y(), g.width(), g.height(), w.minimumWidth(), w.minimumHeight())
"""


def measure(width: int, height: int) -> list[int]:
    with tempfile.TemporaryDirectory() as d:
        cfg = pathlib.Path(d) / "screen.json"
        cfg.write_text(json.dumps({"screens": [{"name": "s", "x": 0, "y": 0, "width": width, "height": height,
                                                 "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
        env = dict(os.environ, QT_QPA_PLATFORM=f"offscreen:configfile={cfg}")
        out = subprocess.run([sys.executable, "-c", CHILD, str(ROOT / "companion")], env=env,
                             capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stderr
        return [int(x) for x in out.stdout.strip().splitlines()[-1].split()]


def test_fits_small_screen():
    aw, ah, x, y, w, h, mw, mh = measure(1280, 672)
    assert (aw, ah) == (1280, 672)
    assert x >= 0 and y >= 0 and x + w <= aw and y + h <= ah, (x, y, w, h)
    assert mw <= aw and mh <= ah


def test_keeps_design_size_on_big_screen():
    aw, ah, x, y, w, h, *_ = measure(1920, 1040)
    assert (w, h) == (1180, 780)
    assert x + w // 2 == aw // 2 and y + h // 2 == ah // 2      # 居中


if __name__ == "__main__":
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP test_settings_fit_screen（没装 PySide6）")
    else:
        test_fits_small_screen()
        test_keeps_design_size_on_big_screen()
        print("test_settings_fit_screen OK")
