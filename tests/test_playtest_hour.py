"""玩家实玩 1 小时：找话题太密太重复、编“刚才打得帅”、残血说发呆、夹英文。"""
import sys, pathlib, time
from collections import deque
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal.lines import english_words, themes_of, wrong_mood
from spiritpal import brain as brain_mod


def test_mood_checks():
    calm = {"_calm": True}
    assert wrong_mood("ambient", calm, "刚才那一拳打得真帅！")
    assert wrong_mood("ambient", calm, "上次你被怪物追得满地图乱飞")
    assert not wrong_mood("ambient", {"_calm": False}, "刚才那一拳打得真帅！")
    assert not wrong_mood("ambient", calm, "这地方风好大，走慢点看看风景。")
    assert themes_of("本萤可是江湖第一说书人") == ["自夸"]
    assert wrong_mood("ambient", {"_themes": ["死亡次数"]}, "今天还是零死亡，厉害！")
    assert not wrong_mood("ambient", {"_themes": ["死亡次数"]}, "前面那座桥看着不太结实。")
    assert english_words("咱们可是 undefeated 的无敌传说") == ["undefeated"]
    assert english_words("这个 Boss 的 BUFF 好烦") == []
    assert wrong_mood("big_hit", {}, "Ouch！挨了一下")


def test_state_checks():
    """回放第 3 轮：满血说残血、Boss 不在场说 Boss 快没血、找话题说“听说”。"""
    full = {"_hp": 1.0, "_boss": "", "_boss_names": ["魔渊"]}
    assert wrong_mood("ambient", full, "看你这残血模样，还不喝药？")
    assert wrong_mood("poke", full, "魔渊那 Boss 血条都快见底了")
    assert wrong_mood("idle_long", full, "把魔渊老儿那点渣血熬干喽")
    assert not wrong_mood("ambient", {**full, "_hp": 0.2}, "残血了还敢乱跑？")
    fighting = {"_hp": 1.0, "_boss": "魔渊", "_boss_names": ["魔渊"]}
    assert not wrong_mood("ambient", fighting, "魔渊只剩渣血了，冲！")
    assert wrong_mood("ambient", {}, "听说江湖上有人靠捡石头当金条发家致富？")
    assert not wrong_mood("big_hit", {}, "听说这招很疼？")


def test_round4_checks():
    assert wrong_mood("session_start", {}, "恭喜零伤通关，本萤先给你磕头！")
    assert not wrong_mood("session_start", {}, "大侠来啦，今天打哪儿？")
    assert wrong_mood("ambient", {"_minutes": 6}, "这半小时里你死了两次")
    assert wrong_mood("ambient", {"_minutes": 30}, "玩了一个多小时了，歇会儿？")
    assert not wrong_mood("ambient", {"_minutes": 70}, "玩了一个多小时了，歇会儿？")
    assert not wrong_mood("ambient", {"_minutes": 6}, "这地方真安静。")
    # 第 5 轮
    assert wrong_mood("ambient", {"_minutes": 9}, "才玩九分钟就硬挺了六刻钟")
    assert not wrong_mood("ambient", {"_minutes": 20}, "都一刻钟了，还在这儿转悠？")
    assert wrong_mood("ambient", {"_minutes": 5}, "一炷香的工夫了")
    from spiritpal.lines import allowed_numbers, bad_numbers
    assert bad_numbers("留点血看它残 8% 再开打", allowed_numbers({"best": 0.08})) == [8]


def test_no_fake_death():
    zero = {"_deaths": 0}
    assert wrong_mood("combat_end", zero, "哟呵，死而复生？")
    assert wrong_mood("ambient", zero, "这才三分钟就躺了？")
    assert wrong_mood("big_hit", zero, "大侠你才死了半截血呢？")
    assert not wrong_mood("combat_end", {"_deaths": 2}, "又躺了两回，还行吧？")
    assert not wrong_mood("player_died", zero, "躺了？起来！")
    assert not wrong_mood("combat_end", zero, "打完了，喘口气。")


def test_nofound_only_says_not_found():
    from spiritpal.brain import NOFOUND_OK
    assert not NOFOUND_OK.search("先别慌，把魂弹扔进怪肚子里就行。")
    assert NOFOUND_OK.search("攻略本里没写这一关的本事。")
    assert NOFOUND_OK.search("你去 B 站搜搜看吧")


def test_ambient_backs_off():
    """一直没人理：找话题越来越稀，最长不超过 90 秒；不会一小时说 99 句。"""
    import sim_session
    try:
        r = sim_session.run(10, director=False, no_events=True, quiet=15)
    finally:
        brain_mod.time = time
    print("没事件 10 分钟：", {k: v for k, v in r.items() if k != "times"})
    assert r["lines"] <= 16, r          # 15 秒一句的话是 40 句
    assert r["max_gap"] <= 95, r
    try:
        d = sim_session.run(10, director=True, no_events=True)
    finally:
        brain_mod.time = time
    assert d["max_gap"] <= 50, d   # 导演模式：最多停 45 秒


def test_no_idle_when_hurt():
    b = brain_mod.Brain.__new__(brain_mod.Brain)
    b._events = deque(maxlen=40)
    b.link = type("L", (), {"state": lambda s: {"hp": 100, "hpMax": 850}})()
    assert b._busy_fighting(time.time())          # 残血
    b.link = type("L", (), {"state": lambda s: {"hp": 800, "hpMax": 850}})()
    assert not b._busy_fighting(time.time())
    b._events.append((time.time() - 3, "big_hit"))
    assert b._busy_fighting(time.time())          # 3 秒前挨了重击


if __name__ == "__main__":
    test_mood_checks()
    test_state_checks()
    test_round4_checks()
    test_nofound_only_says_not_found()
    test_no_fake_death()
    test_no_idle_when_hurt()
    test_ambient_backs_off()
    print("test_playtest_hour OK")
