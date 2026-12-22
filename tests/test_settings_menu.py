"""新建角色、导入模型点开的小菜单要用深底浅字，别让 Windows 默认白底配骨白字看不清。（没装 PySide6 就跳过）"""
import importlib.util
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))


def _lum(c):
    return 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()


def test_popup_menu_dark_and_readable():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication, QMenu
    app = QApplication.instance() or QApplication([])
    from spiritpal import settings_ui as ui
    assert "QMenu {" in ui.QSS and "QMenu::item:selected" in ui.QSS
    w = ui.SettingsWindow()
    m = QMenu(w)
    m.addAction("复制当前角色")
    m.popup(w.mapToGlobal(w.rect().center()))
    app.processEvents()
    img = m.grab().toImage()
    bg = QColor(img.pixel(img.width() - 3, img.height() // 2))
    m.close()
    w.close()
    assert _lum(bg) < 0.2, f"菜单底色太亮：{bg.name()}"
    assert _lum(QColor(ui.BONE)) - _lum(bg) > 0.6     # 字和底差得够开


if __name__ == "__main__":
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP test_settings_menu（没装 PySide6）")
    else:
        test_popup_menu_dark_and_readable()
        print("test_settings_menu OK")
