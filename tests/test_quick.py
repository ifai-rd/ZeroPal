"""快捷开关（右键头像 / 托盘 / 快捷键）：存盘、头顶对话框写给游戏、语速、菜单。"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))

from spiritpal import settings_store  # noqa: E402
from spiritpal.quick import CHATTY, QuickSettings, chatty_level, quick_values, set_speed_mul, speed_mul  # noqa: E402


def make_env():
    d = Path(tempfile.mkdtemp())
    (d / "config.toml").write_text((ROOT / "companion" / "config.toml").read_text(encoding="utf-8"), encoding="utf-8")
    rt = d / "runtime"
    rt.mkdir()

    class Store(settings_store.SettingsStore):
        def __init__(self):
            super().__init__(d)

        def runtime_dir(self):
            return rt

    return d, rt, Store


def test_defaults():
    d, rt, Store = make_env()
    q = QuickSettings(Store).values()
    assert q == {"subtitles": True, "voice": True, "speed": "normal", "avatar": True, "chatty": "chatty", "bubble": True}, q


def test_set_persists_and_rereads():
    d, rt, Store = make_env()
    qs = QuickSettings(Store)
    assert qs.toggle("subtitles") == "头像字幕：关"
    assert qs.set("speed", "fast") == "语速：快"
    # 设置页这时候改了别的东西：快捷开关不能拿旧的覆盖掉
    other = Store()
    other.set("llm.model", "别的模型")
    other.save_app()
    assert qs.set("voice", False) == "声音：关"
    st = Store()
    assert st.get("llm.model") == "别的模型"
    assert st.get("quick.subtitles") is False and st.get("quick.voice") is False and st.get("quick.speed") == "fast"
    assert abs(speed_mul(st.cfg) - 1.2) < 1e-9


def test_bubble_goes_to_game():
    d, rt, Store = make_env()
    qs = QuickSettings(Store)
    assert qs.toggle("bubble") == "头顶对话框：关"
    txt = (rt / "settings.txt").read_text(encoding="utf-8")
    assert "ShowBubble\t0" in txt, txt
    assert qs.values()["bubble"] is False
    qs.toggle("bubble")
    assert "ShowBubble\t1" in (rt / "settings.txt").read_text(encoding="utf-8")


def test_chatty_levels():
    d, rt, Store = make_env()
    qs = QuickSettings(Store)
    assert qs.set("chatty", "quiet") == "话多少：安静"
    st = Store()
    assert st.get("banter.quiet_seconds") == CHATTY["quiet"]["quiet_seconds"]
    assert qs.values()["chatty"] == "quiet"
    assert chatty_level({"quiet_seconds": 22}) == "chatty"
    assert chatty_level({"quiet_seconds": 0}) == "quiet"


def test_bad_values():
    assert quick_values({"quick": {"speed": "飞快"}})["speed"] == "normal"
    d, rt, Store = make_env()
    try:
        QuickSettings(Store).set("speed", "飞快")
        raise AssertionError("应当拒绝")
    except ValueError:
        pass


def test_speed_mul_engines():
    class K:          # Kokoro / GPT-SoVITS：speed
        speed = 1.1

    class P:          # Piper：length_scale
        length_scale = 0.9

    class G:
        speed = 1.0

        def __init__(self):
            self._kokoro = K()

    k, p, g = K(), P(), G()
    for m in (1.2, 0.85, 1.0):      # 来回调不能越调越快
        set_speed_mul(k, m)
        set_speed_mul(p, m)
        set_speed_mul(g, m)
    assert abs(k.speed - 1.1) < 1e-9 and abs(p.length_scale - 0.9) < 1e-9
    set_speed_mul(g, 1.2)
    assert abs(g.speed - 1.2) < 1e-9 and abs(g._kokoro.speed - 1.32) < 1e-9
    set_speed_mul(None, 1.2)


def test_only_talk_key():
    """组合快捷键都去掉，只留说话键；闭嘴、看一眼、开关这些在右键菜单里。"""
    import tomllib
    hk = tomllib.loads((ROOT / "companion" / "config.toml").read_text(encoding="utf-8"))["hotkeys"]
    assert hk == {"push_to_talk": "`"}, hk
    main = (ROOT / "companion" / "spiritpal" / "__main__.py").read_text(encoding="utf-8")
    assert "combos={})" in main and '"看一眼屏幕": look_now' in main and '"让她闭嘴": stop_talking' in main


def test_menu_gui():
    if importlib.util.find_spec("PySide6") is None:
        print("跳过界面部分（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMenu

    from spiritpal.overlay import AvatarHit, build_quick_menu

    QApplication.instance() or QApplication([])
    got = []
    menu = QMenu()
    vals = {"bubble": True, "subtitles": False, "voice": True, "speed": "fast", "chatty": "normal", "avatar": True}
    build_quick_menu(menu, vals, lambda k, v: got.append((k, v)), {"-1": None, "退出": lambda: got.append("quit")})
    acts = {a.text(): a for a in menu.actions() if a.text()}
    assert acts["头像字幕"].isChecked() is False
    assert acts["头顶对话框（游戏里头上的字）"].isChecked() is True
    acts["头像字幕"].trigger()
    assert got[-1] == ("subtitles", True), got
    speed = next(a for a in menu.actions() if a.text().startswith("语速"))
    assert speed.text() == "语速：快"
    slow = next(a for a in speed.menu().actions() if a.text() == "慢")
    slow.trigger()
    assert got[-1] == ("speed", "slow"), got
    acts["退出"].trigger()
    assert got[-1] == "quit"
    # 重建不会越加越多
    n = len(menu.actions())
    build_quick_menu(menu, vals, lambda k, v: None, {"退出": lambda: None})
    assert len(menu.actions()) <= n
    AvatarHit(lambda pos: None)


if __name__ == "__main__":
    test_defaults()
    test_set_persists_and_rereads()
    test_bubble_goes_to_game()
    test_chatty_levels()
    test_bad_values()
    test_speed_mul_engines()
    test_only_talk_key()
    test_menu_gui()
    print("test_quick OK")
