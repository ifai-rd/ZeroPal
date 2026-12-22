"""自带角色“奶蛙”：能读、自带的删不掉、形象和声音都对得上，切过去时游戏里的形象跟着换。"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_persona():
    from spiritpal import buddies
    from spiritpal.config import load_persona
    from spiritpal.settings_store import SettingsStore

    p = load_persona("naiwa")
    assert p.key == "naiwa" and p.name == "奶蛙"
    assert not SettingsStore.can_delete_persona("naiwa")
    pd, _ = SettingsStore.load_persona_data("naiwa")
    assert buddies.find(pd["look"]["buddy"]) is not None
    voices = json.loads((ROOT / "companion/voices/voice_m/voices.json").read_text(encoding="utf-8"))
    assert f'"{pd["voice"]["gsv_voice"]}"' in json.dumps(voices)
    assert (ROOT / "companion/personas/naiwa" / pd["avatar"]["file"]).is_file()
    print("PASS naiwa persona")


def test_switch():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP naiwa switch（没有 PySide6）")
        return
    from PySide6.QtWidgets import QApplication

    from spiritpal import settings_store, settings_ui

    app = QApplication.instance() or QApplication([])
    tmp = Path(tempfile.mkdtemp()) / "personas"      # 在临时文件夹里切，别写进仓库里的角色文件夹
    shutil.copytree(settings_store.PERSONA_DIR, tmp)
    settings_store.PERSONA_DIR = tmp
    settings_store.SettingsStore.runtime_dir = lambda self: None
    settings_store.SettingsStore.save_game = lambda self, *a, **k: None
    w = settings_ui.SettingsWindow()
    w._switch_persona("naiwa")
    assert w.pkey == "naiwa" and w.game["BuddyAsset"] == "Yolumo", w.game
    w._collect_persona()   # 保存后，设置页没有的性格标签也要在
    assert w.plocal["traits"] == ["老江湖", "嘴硬心软", "贪吃", "爱吹牛"], w.plocal["traits"]
    w._switch_persona("maozhu")
    assert w.game["BuddyAsset"] == "none" and w.game["Skin"] == "cat", w.game
    w._switch_persona("queen")
    assert w.game["BuddyAsset"] == "Aurelia", w.game
    app.processEvents()
    print("PASS naiwa switch")


if __name__ == "__main__":
    test_persona()
    test_switch()
