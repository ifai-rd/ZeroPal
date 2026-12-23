"""实测：换了形象没点保存就关掉设置页，再打开显示的和游戏里不一致。形象点了马上记住，别的没保存的改动不写。"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
if importlib.util.find_spec("PySide6") is None:
    print("跳过：没装 PySide6")
    sys.exit(0)
from PySide6.QtWidgets import QApplication  # noqa: E402

from spiritpal import settings_store, settings_ui  # noqa: E402


def test_look_saved_at_once():
    import shutil
    app = QApplication.instance() or QApplication([])
    tmp = Path(tempfile.mkdtemp()) / "personas"
    shutil.copytree(settings_store.PERSONA_DIR, tmp)
    settings_store.PERSONA_DIR = tmp
    settings_store.SettingsStore.runtime_dir = lambda self: None
    settings_store.SettingsStore.save_game = lambda self, *a, **k: None
    w = settings_ui.SettingsWindow()
    key = w.pkey
    w.plocal["name"] = "没保存的名字"
    w._choose_fine("Yolumo")
    data, local = settings_store.SettingsStore.load_persona_data(key)
    assert data["look"]["buddy"] == "Yolumo" and "name" not in local
    w2 = settings_ui.SettingsWindow()
    assert w2._current_buddy() == "Yolumo"
    w2._choose_skin("ayin")
    assert settings_store.SettingsStore.load_persona_data(key)[0]["look"]["buddy"] == ""
    assert "大侠" not in w2.f_try.text() and "仆人" in w2.f_try.text()
    assert settings_ui.app_version() != "未知"
    app.processEvents()


if __name__ == "__main__":
    test_look_saved_at_once()
    print("PASS")
