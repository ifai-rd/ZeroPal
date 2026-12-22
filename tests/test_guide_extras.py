"""方案里的小改动：点到为止 / 细说、防剧透、查不到给 B 站入口、卡关先问、认 Boss 说依据和纠正、上次玩到哪。"""
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from test_map_names import make, settle  # noqa: E402
from test_guide_current_boss import guide, queen, with_scan  # noqa: E402

HOOK = [{"name": "Monster_HookMan", "max": 18720, "d": 302}]


def sys_prompt(b):
    return b.llm.msgs[-1][0]["content"]


def test_brief_by_default_then_detail():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.user_said("彭猛怎么打")
    settle(b)
    assert "点到为止" in sys_prompt(b), sys_prompt(b)[-300:]
    g.queries.clear()
    b.user_said("细说")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0], g.queries
    sp = sys_prompt(b)
    assert "玩家要你细说" in sp and "点到为止" not in sp


def test_spoiler_pref():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    n = len(b.llm.msgs)
    b.user_said("以后别剧透")
    settle(b)
    assert b.memory.data["prefs"]["no_spoilers"] is True
    assert len(b.llm.msgs) == n and spoken and "剧情" in spoken[-1], spoken
    b.user_said("彭猛怎么打")
    settle(b)
    assert "不想被剧透" in sys_prompt(b)
    b.user_said("真结局是什么")   # 问的就是剧情：照答
    settle(b)
    assert "不想被剧透" not in sys_prompt(b)


def test_nofound_offers_bilibili_link():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    links = []
    b.ui.offer_link = lambda t, u: links.append((t, u))
    g.lookup_scored = lambda q: (g.queries.append(q) or "", False)
    b.llm.answers = ["【平静】没查到，去B站搜搜吧。"] * 3
    b.user_said("彭猛怎么打")
    settle(b)
    assert links and "search.bilibili.com" in links[0][1] and "彭猛" in links[0][0], links


def test_tip_offer_then_yes():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.llm.answers = ["【平静】又倒了？要不要听听打法？"] * 3
    for i in range(3):
        b.game_event({"type": "boss_appeared", "boss": "彭猛"})
        b.memory.data["boss_log"]["彭猛"]["_last_seen"] = 0
        b._last_event.clear()          # 测试里不管冷却
        b._last_spoke = 0
        b.game_event({"type": "player_died", "boss": "彭猛", "deaths": i + 1})
        settle(b)
    assert getattr(b, "_tip_offer", None) and b._tip_offer[0] == "彭猛", spoken
    g.queries.clear()
    b.user_said("要")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0], g.queries


def test_tip_offer_no():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b._tip_offer = ("彭猛", time.time())
    b.user_said("不用，我自己来")
    settle(b)
    assert not g.queries and "自己来" in spoken[-1], spoken


def test_says_why_and_accepts_correction():
    b, g, spoken = queen(HOOK)
    b.user_said("主人，前面这个boss怎么打？")
    settle(b)
    assert "血特别厚" in sys_prompt(b), sys_prompt(b)[:400]
    g.queries.clear()
    b.user_said("不是这个，是彭猛")
    settle(b)
    assert g.queries and "彭猛" in g.queries[0], g.queries
    assert b.boss_cn("Monster_HookMan") == "斧老大 彭猛"


def test_last_session_note():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    b.game_event({"type": "boss_appeared", "boss": "彭猛"})
    b.game_event({"type": "player_died", "boss": "彭猛", "deaths": 1, "bossHpRatio": 0.3})
    b.game_event({"type": "session_end"})
    prev = b.memory.data["last_session"]
    assert prev["stuck"] == "彭猛" and prev["map"] == "悲泣溪谷", prev
    note = b._last_session_note(prev)
    assert "悲泣溪谷" in note and "彭猛" in note and "死了 1 次" in note, note


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
    print("test_guide_extras OK")
