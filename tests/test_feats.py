"""江湖称号、Boss 赌局、回归问候、战报图。"""
import sys, time, tempfile, pathlib, importlib.util
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
sys.path.insert(0, str(ROOT / "tests"))
from spiritpal.feats import Feats, TITLES
from spiritpal.brain import Brain, BANTER_GROUPS, DEFAULT_EVENTS
from test_character_card import make_brain, EchoLLM, wait
from spiritpal.config import load_persona


def test_titles():
    mem = {"total_deaths": 0}
    f = Feats(mem)
    got = []
    for _ in range(3):
        got += f.observe("player_died", {"cause": "fall"})
    assert [t["name"] for t in got] == ["轻功大师"], got
    for _ in range(3):
        got += f.observe("healed", {"wasted": True})
    assert "药罐子" in f.title_names()
    # 同一个 Boss 死满 10 次
    got = f.observe("player_died", {"boss": "新娘阿花", "_rec": {"deaths": 10, "beaten_at": None}})
    assert got and got[0]["name"] == "新娘阿花的老熟人"
    assert not f.observe("player_died", {"boss": "新娘阿花", "_rec": {"deaths": 11}}), "同一个称号只封一次"
    # 死了十几次终于打过
    got = f.observe("boss_gone", {"boss": "新娘阿花", "likelyDefeated": True, "_rec": {"deaths": 12, "beaten_at": 13}})
    assert any(t["name"] == "十年磨一剑" for t in got)
    mem["total_deaths"] = 50
    assert any(t["name"] == "死去活来" for t in f.observe("map_changed", {}))
    assert all(len(t) == 5 for t in TITLES)
    assert "titles" in BANTER_GROUPS and "title_earned" in DEFAULT_EVENTS
    print("titles OK")


def test_brain_titles_and_bet():
    llm = EchoLLM()
    b, spoken = make_brain(load_persona("ayin"), llm)
    for _ in range(3):
        b.game_event({"type": "player_died", "cause": "fall"})
    t0 = time.time()
    while time.time() - t0 < 8 and not any("江湖称号" in m[-1]["content"] for m in llm.msgs):
        time.sleep(0.05)
    assert any("轻功大师" in m[-1]["content"] for m in llm.msgs), [m[-1]["content"] for m in llm.msgs]
    assert "轻功大师" in b._system()
    # Boss 赌局：第一次遇到时立下赌注，打过时对账
    ev = {"type": "boss_appeared", "boss": "巨斧彭猛"}
    b._boss_log("boss_appeared", ev)
    bet = b.memory.data["boss_log"]["巨斧彭猛"]["bet"]
    assert 3 <= bet <= 7 and f"第 {bet} 次" in Brain.boss_note("boss_appeared", ev)
    rec = b.memory.data["boss_log"]["巨斧彭猛"]
    rec["attempts"] = bet + 2
    ev2 = {"type": "boss_gone", "boss": "巨斧彭猛", "likelyDefeated": True}
    b._boss_log("boss_gone", ev2)
    assert "赌赢了还多赢了" in Brain.boss_note("boss_gone", ev2)
    print("brain titles/bet OK")


def test_days_away():
    llm = EchoLLM()
    b, spoken = make_brain(load_persona("ayin"), llm)
    b.memory.data["last_seen"] = time.time() - 5 * 86400
    b.game_event({"type": "session_start"})
    wait(llm.msgs, 1)
    assert "5 天" in llm.msgs[-1][-1]["content"], llm.msgs[-1][-1]["content"]
    assert b.memory.data["last_seen"] > time.time() - 10
    print("days away OK")


def test_report_card():
    if importlib.util.find_spec("PIL") is None:
        print("SKIP report card（没装 pillow）")
        return
    from spiritpal.report_card import make_card
    out = pathlib.Path(tempfile.mkdtemp())
    mem = {"total_deaths": 37, "boss_log": {"巨斧彭猛": {"attempts": 3, "deaths": 2, "beaten_at": 3}},
           "titles": [{"name": "轻功大师"}]}
    p = make_card("阿萤", "大侠", {"minutes": 42, "deaths": 5, "beaten": "巨斧彭猛", "met": "巨斧彭猛"}, mem,
                  "今天表现还行！", out)
    from PIL import Image
    im = Image.open(p)
    assert im.size == (1080, 1440) and p.parent == out
    print("report card OK")


if __name__ == "__main__":
    test_titles()
    test_brain_titles_and_bet()
    test_days_away()
    test_report_card()
    print("test_feats OK")
