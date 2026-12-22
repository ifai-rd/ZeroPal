"""设置页角色卡冒烟测试（没装 PySide6 就跳过；不写任何文件）。"""
import os, sys, pathlib, importlib.util
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))


def main():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP test_settings_card（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from spiritpal import settings_ui as ui
    app = QApplication.instance() or QApplication([])
    w = ui.SettingsWindow()
    w._write_game = lambda: None            # 不往游戏目录写
    w.store.save_persona_local = lambda *a, **k: None
    assert w.nav.button(0) and w.stack.count() == 5, "导航：角色、灵智、战斗与跟随、按键、关于"
    # 阿萤自带手写人设：标签只作参考
    assert w._custom_prompt and w.custom_note.isVisible() is False or w._custom_prompt
    # 改称呼：气泡跟着变
    w.f_call.setCurrentText("阿杰")
    w._refresh_live()
    assert "阿杰" in w.bubble_lbl.text(), w.bubble_lbl.text()
    # 改回按标签生成：人设按标签重写
    w._back_to_traits()
    for t, b in w.trait_btns.items():
        b.setChecked(t in ("傲娇", "贪吃"))
    w._traits_changed()
    p = w.f_prompt.toPlainText()
    assert "傲娇" not in p and "嘴上说" in p and "阿杰" in p, p
    # 手改人设 → 变成自定义，不再被标签覆盖
    w.f_prompt.setPlainText(p + "\n- 特别怕水。")
    assert w._custom_prompt
    w.f_name.setText("小灯")
    w._refresh_live()
    assert "特别怕水" in w.f_prompt.toPlainText()
    # 选形象记到角色上
    w._choose_skin("cat")
    assert w.plocal["look"]["skin"] == "cat" and w.game["Skin"] == "cat"
    w._collect_persona()
    pl = w.plocal
    assert pl["player_call"] == "阿杰" and pl["prompt_from_traits"] is False and pl["greeting"]["mode"] in ("ai", "fixed")
    print("test_settings_card OK")


if __name__ == "__main__":
    main()
