"""过场动画、暂停时她不说话（实玩反馈：过场里还在说）；小圆头像能画出来。"""
import os, sys, pathlib, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
import sim_session
from spiritpal import brain as brain_mod


def test_quiet_in_cutscene():
    try:
        r = sim_session.run(5, director=True, cutscene=True)
    finally:
        brain_mod.time = time
    inside = [t for t in r["times"] if 61 <= t % 300 < 100]
    assert not inside, f"过场动画里说话了：{inside}"
    assert r["lines"] >= 10, r
    assert brain_mod._cutscene({"hiddenReason": "cinematic"})
    assert brain_mod._cutscene({"hiddenReason": "paused"})
    assert not brain_mod._cutscene({"hiddenReason": "combat"})
    assert not brain_mod._cutscene({})


def test_round_avatar_paints():
    import importlib.util
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP 小圆头像（没装 PySide6，和 test_settings_card 一样）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from spiritpal.config import load_config, load_persona
    from spiritpal.overlay import AvatarWindow, UiBus
    app = QApplication.instance() or QApplication([])
    cfg = load_config()["overlay"]
    assert cfg.get("style") == "round" and cfg["size"] <= 120
    for name in ("ayin", "maozhu"):
        w = AvatarWindow(load_persona(name), cfg, UiBus())
        w.on_subtitle("测试字幕，看看气泡能不能画出来", 3)
        img = w.grab().toImage()
        assert not img.isNull()
        # 头像画在右下角：中心那一点不是透明的
        c = img.pixelColor(int(img.width() - cfg["size"] * 1.5), int(img.height() - cfg["size"] * 1.5))
        assert c.alpha() > 0, (name, c.alpha())
    del app


if __name__ == "__main__":
    test_quiet_in_cutscene()
    test_round_avatar_paints()
    print("test_cutscene_quiet OK")
