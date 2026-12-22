"""设置页“形象”：精细模型 / 简单模型分两栏；说明文字改成悬停提示。

没装 PySide6 时只测 buddies.py（找模型包、读现在用哪只）。不往真实游戏目录写东西。
"""
import importlib.util
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))

from spiritpal import buddies  # noqa: E402


def make_game(tmp: pathlib.Path, paks=(), cfg_buddy=None):
    mod = tmp / "Game" / "ProjectPBZ" / "Binaries" / "Win64" / "ue4ss" / "Mods" / "SpiritPal"
    (mod / "Scripts").mkdir(parents=True)
    (mod / "runtime").mkdir()
    if cfg_buddy is not None:
        (mod / "Scripts" / "config.lua").write_text(f'local C = {{\n    -- BuddyAsset = "nope"\n    BuddyAsset = "{cfg_buddy}",\n}}\n', encoding="utf-8")
    md = tmp / "Game" / "ProjectPBZ" / "Content" / "Paks" / "~mods"
    md.mkdir(parents=True)
    for n in paks:
        for ext in (".pak", ".utoc", ".ucas"):
            (md / f"{n}{ext}").write_bytes(b"")
    return mod


def test_buddies_module():
    assert len(buddies.FINE_BUDDIES) >= 3
    for p in buddies.FINE_BUDDIES:
        assert p.thumb.exists(), f"缺缩略图 {p.thumb}"
        # 姿势表按名字找 pose_<小写名>.lua，名字写错游戏里就不会动
        assert (ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts" / f"pose_{p.asset.lower()}.lua").exists(), p.asset
    with tempfile.TemporaryDirectory() as t:
        mod = make_game(pathlib.Path(t), paks=["zzz_ZeroPal_Aurelia_P", "zzz_ZeroPal_AureliaR53S80_P"], cfg_buddy="/Game/ZeroPal/Velissea/SK_Velissea.SK_Velissea")
        have = buddies.installed(mod)
        assert have == {"aurelia", "aureliar53s80"}, have
        assert buddies.is_installed(buddies.find("Aurelia"), have) is True
        assert buddies.is_installed(buddies.find("Velissea"), have) is False   # 分档贴图包不算模型包
        assert buddies.current_asset({}, mod) == "Velissea"                  # settings.txt 没写：看 config.lua
        assert buddies.current_asset({"BuddyAsset": "Aurelia"}, mod) == "Aurelia"
        assert buddies.current_asset({"BuddyAsset": "none"}, mod) == ""
    assert buddies.installed(None) is None and buddies.is_installed(buddies.FINE_BUDDIES[0], None) is None


def test_default_persona():
    """预设角色是奥瑞莉、奶蛙和猫主子；老设置里写着 ayin 也能起来，换成默认的女王。"""
    os.environ.pop("SPIRITPAL_EXTRA_PERSONAS", None)
    from spiritpal.config import DEFAULT_PERSONA, load_config, load_persona
    from spiritpal.settings_store import SettingsStore
    assert DEFAULT_PERSONA == "queen" and load_config()["persona"]["name"] == "queen"
    assert sorted(k for k, _ in SettingsStore.list_personas()) == ["maozhu", "naiwa", "queen"]
    assert load_persona("ayin").key == "queen"


def test_settings_page():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP test_settings_page（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel
    from spiritpal import settings_ui as ui
    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as t:
        mod = make_game(pathlib.Path(t), paks=["zzz_ZeroPal_Aurelia_P"], cfg_buddy="Aurelia")
        old_rd = ui.SettingsStore.runtime_dir
        ui.SettingsStore.runtime_dir = lambda self: mod / "runtime"
        try:
            w = ui.SettingsWindow()
        finally:
            ui.SettingsStore.runtime_dir = old_rd
        w._mod_dir = lambda: mod
        written = []
        w._write_game = lambda: written.append(dict(w.game))
        w.store.save_persona_local = lambda *a, **k: None
        # config.lua 里用着奥瑞莉：打开就在“精细模型”栏，选中奥瑞莉
        assert w.seg_kind.value() == "fine" and w.look_stack.currentIndex() == 0
        assert w.buddy_tiles["Aurelia"].isChecked()
        assert w.buddy_tiles["Aurelia"].badge == "" and w.buddy_tiles["Velissea"].badge == "没装"
        assert "奥瑞莉" in w.lbl_kind_now.text()
        # 选简单模型：BuddyAsset 写 none，不然游戏里还是精细模型
        w._choose_skin("cat")
        assert w.game["BuddyAsset"] == "none" and w.game["Skin"] == "cat"
        assert w.plocal["look"] == {"skin": "cat", "buddy": ""}
        assert w.seg_kind.value() == "simple" and w.skin_tiles["cat"].isChecked()
        # 再选回精细模型
        w._choose_fine("Velissea")
        assert w.game["BuddyAsset"] == "Velissea" and w.plocal["look"]["buddy"] == "Velissea"
        assert w.seg_kind.value() == "fine" and w.buddy_tiles["Velissea"].isChecked()
        assert "没装" in w.status.text()
        w._game_timer.stop()
        w._write_game()
        assert written and written[-1]["BuddyAsset"] == "Velissea"
        # 简单模型只留两个设置；扇翅、配色、朝向、精细度都不在页面上了
        for gone in ("s_wing", "swatches", "palette_box", "seg_face", "seg_detail", "seg_qspeed"):
            assert not hasattr(w, gone), gone
        # 说明文字不铺在页面上：除了“API Key”那行的申请链接，页面里不再有成段的提示
        long_hints = [l.text() for i in range(3) for l in w.stack.widget(i).findChildren(QLabel)
                      if l.property("role") == "hint" and len(l.text()) > 40 and l is not w.lbl_keyurl
                      and l is not w.lbl_npu and l is not w.lbl_npu_llm]
        assert not long_hints, long_hints
        assert any("Kokoro" in h.hint for h in w.findChildren(ui.HintLabel))
        w.close()
    print("test_settings_looks OK")


if __name__ == "__main__":
    test_buddies_module()
    test_default_persona()
    test_settings_page()
