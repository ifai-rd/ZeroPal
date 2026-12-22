"""离屏渲染悬浮窗，导出截图检查效果。"""
import os, sys, pathlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter, QColor
from spiritpal.config import load_config, load_persona
from spiritpal.overlay import AvatarWindow, UiBus
app = QApplication([])
cfg = load_config(); persona = load_persona("ayin")
bus = UiBus(); w = AvatarWindow(persona, cfg["overlay"], bus)
w.on_subtitle("哎哟喂，大侠又躺了？本萤的黑历史小本本都快写满啦！", 5)
w.on_user("魔渊怎么打")
w.speaking = True; w.mouth_level = 0.1
img = QImage(w.size(), QImage.Format_ARGB32); img.fill(QColor(70, 60, 55))
w.render(img)
out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/overlay.png"
img.save(out); print("saved", out, w.size())
