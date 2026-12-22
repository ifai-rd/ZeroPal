"""设置页只能开一个：第二次打开只把第一个叫到前面（实测开了两个、显存撑爆）。"""
import importlib.util
import os
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))


def main():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP settings single（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget
    from spiritpal import settings_ui as su

    app = QApplication.instance() or QApplication([])
    name = f"SpiritPalSettingsTest{os.getpid()}"
    assert not su._wake_existing(name), "没开的时候不该叫得到"
    w = QWidget()
    su._serve_single(w, name)
    assert su._wake_existing(name), "开着一个时，第二次应该叫到它"
    for _ in range(20):
        app.processEvents()
    assert w.isVisible(), "被叫到后应该显示出来"
    w._single_srv.close()
    print("PASS settings single")


if __name__ == "__main__":
    main()
