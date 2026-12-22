"""设置页加“清空聊天记录”。清聊天内容，留游戏记录；陪伴程序开着时也马上生效。"""
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from test_map_names import make, settle  # noqa: E402
from spiritpal.chat_reset import RECORDS_FLAG, clear_files, clear_record_files, take_flag  # noqa: E402


def test_clear_files_keeps_game_records():
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "memory_ayin.json").write_text(json.dumps({
        "facts": ["叫我老板"], "last_session": {"stuck": "彭猛"}, "total_deaths": 9,
        "boss_log": {"彭猛": {"deaths": 3}}, "prefs": {"no_spoilers": True}, "boss_names": {"X": "彭猛"}}), encoding="utf-8")
    assert clear_files(d) == 1
    data = json.loads((d / "memory_ayin.json").read_text(encoding="utf-8"))
    assert data["facts"] == [] and "last_session" not in data
    assert data["total_deaths"] == 9 and data["boss_log"] and data["prefs"]["no_spoilers"] and data["boss_names"]
    assert take_flag(d) and not take_flag(d)


def test_clear_records_keeps_chat():
    """称号这些也能清。清死亡数、Boss 档案、称号；聊天、学会的名字、偏好留着。"""
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "memory_maozhu.json").write_text(json.dumps({
        "facts": ["叫我老板"], "last_session": {"stuck": "彭猛"}, "total_deaths": 9, "sessions": 4,
        "bosses": {"彭猛": 2}, "boss_log": {"彭猛": {"deaths": 3}}, "feats": {"fell": 5},
        "titles": [{"id": "fall", "name": "失足大侠"}], "prefs": {"no_spoilers": True}, "boss_names": {"X": "彭猛"}}), encoding="utf-8")
    assert clear_record_files(d) == 1
    data = json.loads((d / "memory_maozhu.json").read_text(encoding="utf-8"))
    assert data["total_deaths"] == 0 and data["sessions"] == 0 and data["bosses"] == {} and data["boss_log"] == {}
    assert "titles" not in data and "feats" not in data
    assert data["facts"] == ["叫我老板"] and data["last_session"] and data["prefs"]["no_spoilers"] and data["boss_names"]
    assert take_flag(d, RECORDS_FLAG) and not take_flag(d, RECORDS_FLAG) and not take_flag(d)


def test_running_brain_forgets_records():
    b, g, spoken = make("PBZ_Xigu_WP", ["【开心】好，记住了。"])
    b.memory.remember("叫我老板")
    b.memory.data.update(total_deaths=5, titles=[{"id": "x", "name": "失足大侠"}], boss_log={"彭猛": {"deaths": 3}})
    b.clear_records()
    assert b.memory.data["total_deaths"] == 0 and not b.memory.data.get("titles") and b.memory.data["boss_log"] == {}
    assert b.memory.data["facts"] == ["叫我老板"]
    saved = json.loads(b.memory.path.read_text(encoding="utf-8"))
    assert saved["total_deaths"] == 0 and "titles" not in saved
    settle(b)


def test_running_brain_forgets():
    b, g, spoken = make("PBZ_Xigu_WP", ["【开心】好，记住了。"])
    b.memory.remember("叫我老板")
    b.history.append({"role": "user", "content": "叫我老板"})
    b.memory.data["total_deaths"] = 5
    b.clear_chat()
    assert not b.history and b.memory.data["facts"] == [] and b.memory.data["total_deaths"] == 5
    saved = json.loads(b.memory.path.read_text(encoding="utf-8"))
    assert saved["facts"] == []
    settle(b)


def test_settings_page_has_button():
    src = (ROOT / "companion" / "spiritpal" / "settings_ui.py").read_text(encoding="utf-8")
    assert "清空聊天记录" in src and "box.clickedButton() is yes" in src   # 先确认（深色弹窗）
    assert "清空游戏记录" in src and "_confirm_clear" in src
    main = (ROOT / "companion" / "spiritpal" / "__main__.py").read_text(encoding="utf-8")
    assert "take_flag(APP_DIR)" in main and "clear_chat()" in main
    assert "take_flag(APP_DIR, RECORDS_FLAG)" in main and "clear_records()" in main


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
    print("test_clear_chat OK")
