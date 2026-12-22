"""设置页的 ⓘ：鼠标移上去、点一下都要看得到说明，移开就收起；默认话量是“话痨”。"""
import importlib.util
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "companion"))


def test_default_chatty():
    try:
        import tomllib
    except ImportError:
        import tomli as tomllib
    from spiritpal.quick import CHATTY
    b = tomllib.loads((ROOT / "companion" / "config.toml").read_text(encoding="utf-8"))["banter"]
    assert {k: b[k] for k in ("quiet_seconds", "chattiness")} == CHATTY["chatty"]


def test_hints():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP 设置页 ⓘ（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel
    from spiritpal import settings_ui as ui
    app = QApplication.instance() or QApplication([])
    w = ui.SettingsWindow()
    w.show()
    app.processEvents()
    marks = [x for x in w.findChildren(QLabel) if "ⓘ" in x.text()]
    assert len(marks) > 20 and all(isinstance(x, ui.HintLabel) for x in marks), "有 ⓘ 的地方都要能显示说明"
    for m in marks:
        p = QPointF(3, 3)
        app.sendEvent(m, QEnterEvent(p, p, p))
        assert w.hint_pop.isVisible() and w.hint_pop.text() == m.hint and len(m.hint) > 10, m.text()
        app.sendEvent(m, QEvent(QEvent.Leave))
        assert not w.hint_pop.isVisible()
    page = [p for p in w.findChildren(ui.Page) if p.isVisible()][0]
    seen = [m for m in marks if page.isAncestorOf(m) and m.isVisible()]
    assert seen
    for m in seen:
        page.ensureWidgetVisible(m)
        app.processEvents()
        QTest.mouseClick(m, Qt.LeftButton)
        assert w.hint_pop.isVisible() and w.rect().contains(w.hint_pop.geometry()), m.text()
    w.close()


if __name__ == "__main__":
    test_default_chatty()
    test_hints()
    print("test_settings_hints OK")
