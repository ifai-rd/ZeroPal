"""设置页滚轮只滚页面，不改滑块和下拉框的值；名字叫“零伴”；主色不用大红。（没装 PySide6 就跳过）"""
import importlib.util
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))


def test_wheel_scrolls_page_not_values():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication, QComboBox, QSlider
    app = QApplication.instance() or QApplication([])
    from spiritpal import settings_ui as ui
    w = ui.SettingsWindow()
    assert not [s for s in w.findChildren(QSlider) if not isinstance(s, ui.NoWheelSlider)]
    assert not [c for c in w.findChildren(QComboBox) if not isinstance(c, ui.NoWheelCombo)]
    s = w.findChildren(QSlider)[0]
    v = s.value()
    e = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier,
                    Qt.NoScrollPhase, False)
    app.sendEvent(s, e)
    assert s.value() == v and not e.isAccepted()      # 没吃掉：交给外面的页面去滚
    assert "零" in w.windowTitle()
    assert ui.RED.lower() not in ("#c41e2a", "#e0353c")
    w.close()


if __name__ == "__main__":
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP test_settings_polish（没装 PySide6）")
    else:
        test_wheel_scrolls_page_not_values()
        print("test_settings_polish OK")
