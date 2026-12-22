"""新建的角色在设置页删不掉。自建角色能删（挪进 deleted_personas/，连记忆一起），自带角色不能删。"""
import importlib.util
import os
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))

from spiritpal import settings_store as ss  # noqa: E402


def _sandbox(tmp: pathlib.Path):
    """把角色文件夹、程序文件夹指到临时目录，不碰仓库里的文件。"""
    shutil.copytree(ROOT / "companion" / "personas", tmp / "personas",
                    ignore=shutil.ignore_patterns("persona.local.toml"))
    old = (ss.PERSONA_DIR, ss.DELETED_PERSONA_DIR, ss.APP_DIR)
    ss.PERSONA_DIR, ss.DELETED_PERSONA_DIR, ss.APP_DIR = tmp / "personas", tmp / "deleted_personas", tmp
    return old


def _restore(old):
    ss.PERSONA_DIR, ss.DELETED_PERSONA_DIR, ss.APP_DIR = old


def test_store_delete():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        old = _sandbox(tmp)
        try:
            S = ss.SettingsStore
            assert not S.can_delete_persona("queen") and not S.can_delete_persona("maozhu")
            assert not S.can_delete_persona("nobody")
            key = S.create_persona("maozhu", "小试")
            (tmp / f"memory_{key}.json").write_text("{}", encoding="utf-8")
            assert S.can_delete_persona(key)
            dst = S.delete_persona(key)
            assert not (tmp / "personas" / key).exists()
            assert (dst / key / "persona.toml").exists() and (dst / f"memory_{key}.json").exists()
            assert key not in dict(S.list_personas())
            # 再建一个同名的，不会接上旧记忆
            key2 = S.create_persona("maozhu", "小试")
            assert key2 == key and not (tmp / f"memory_{key}.json").exists()
            try:
                S.delete_persona("queen")
                raise AssertionError("自带角色不该能删")
            except ValueError:
                pass
            assert (tmp / "personas" / "queen").exists()
        finally:
            _restore(old)


def test_no_builtin_left():
    """自带角色都被换掉（文件夹不在了）时：删当前角色换到剩下的第一个，最后一个不让删。"""
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        old = _sandbox(tmp)
        try:
            S = ss.SettingsStore
            a = S.create_persona("maozhu", "Ami")
            b = S.create_persona("maozhu", "Naiwa")
            for k in ("queen", "naiwa", "maozhu"):
                shutil.rmtree(tmp / "personas" / k)
            assert sorted(dict(S.list_personas())) == sorted([a, b])
            assert S.fallback_persona(a) == b
            S.delete_persona(a)
            assert not S.can_delete_persona(b), "只剩一个角色不能删"
        finally:
            _restore(old)


def test_settings_delete_button():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QPushButton
    QApplication.instance() or QApplication([])
    from spiritpal import settings_ui as ui
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        old = _sandbox(tmp)
        old_ui = ui.PERSONA_DIR
        ui.PERSONA_DIR = ss.PERSONA_DIR
        try:
            w = ui.SettingsWindow()
            w._confirm_clear = lambda *a, **k: True
            w._switch_persona("maozhu")
            rm = lambda: [b for b in w.findChildren(QPushButton) if b.text() == "删除这个角色" and not b.isHidden()]  # noqa: E731
            assert not rm(), "自带角色不该出删除按钮"
            w._new_persona(None)
            key = w.pkey
            assert key not in ss.BUILTIN_PERSONAS
            QApplication.processEvents()
            assert rm(), "选中自建角色时要有“删除这个角色”"
            rm()[0].click()
            QApplication.processEvents()
            assert w.pkey == ss.DEFAULT_PERSONA
            assert key not in dict(ss.SettingsStore.list_personas())
            assert not (tmp / "personas" / key).exists()     # 切走时没把它又存回来
            w.close()
        finally:
            ui.PERSONA_DIR = old_ui
            _restore(old)


if __name__ == "__main__":
    test_store_delete()
    test_no_builtin_left()
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP test_persona_delete 界面部分（没装 PySide6）")
    else:
        test_settings_delete_button()
    print("test_persona_delete OK")
