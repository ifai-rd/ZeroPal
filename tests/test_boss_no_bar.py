"""实机：追命的血条 mod 没认出来，整场没有 boss_appeared / boss_gone。
1) 打赌后挨打间隙的 combat_end 被说成“活着出来了”，像是赌局已经赢了；
2) 在它跟前死了 3 次，档案是空的，没问要不要听打法。"""
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))
from test_map_names import make, settle  # noqa: E402
from test_guide_current_boss import guide  # noqa: E402

ZHUIMING = "组织猎杀者 追命"
NEAR = {"X": -65000, "Y": 194000, "Z": -17761}   # boss_spots.toml 里追命的位置旁边
FAR = {"X": 900000, "Y": 0, "Z": 0}


def at(b, pos):
    b.link.st["pos"] = dict(pos)
    b.link.st.pop("boss", None)


def die(b, n):
    b._last_event.clear()
    b._last_spoke = 0
    b.game_event({"type": "player_died", "deaths": n})
    settle(b)


def test_death_near_spot_counts_and_offers_tip():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    b.llm.answers = ["【平静】又倒了？要不要听听打法？"] * 6
    at(b, NEAR)
    for i in range(3):
        die(b, i + 1)
    rec = b.memory.data["boss_log"][ZHUIMING]
    assert rec["deaths"] == 3, rec
    assert getattr(b, "_tip_offer", None) and b._tip_offer[0] == ZHUIMING, spoken
    assert rec["tip_tier"] == 1
    # 第 4 次不再问
    b._tip_offer = None
    die(b, 4)
    assert not b._tip_offer


def test_missed_third_death_still_offers_on_fourth():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    at(b, NEAR)
    b.memory.data["boss_log"] = {ZHUIMING: {"attempts": 1, "deaths": 3, "best": None, "beaten_at": None}}
    die(b, 4)   # 第 3 次那回被挡掉了：第 4 次补问
    assert getattr(b, "_tip_offer", None) and b._tip_offer[0] == ZHUIMING


def test_recently_identified_still_counts_when_moved_a_bit():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    at(b, NEAR)
    assert b._boss_here() == ZHUIMING
    at(b, FAR)
    die(b, 1)
    assert b.memory.data["boss_log"][ZHUIMING]["deaths"] == 1
    b._near_boss = (ZHUIMING, time.time() - 600)   # 很久以前认的不算
    die(b, 2)
    assert b.memory.data["boss_log"][ZHUIMING]["deaths"] == 1


def test_far_away_death_is_not_boss():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    at(b, FAR)
    die(b, 1)
    assert not b.memory.data.get("boss_log")


def test_combat_end_near_boss_is_quiet():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    b.chattiness = 1.0
    b.llm.answers = ["【得意】哟，仆人居然活着出来了。"] * 3
    at(b, NEAR)
    n = len(b.llm.msgs)
    for _ in range(5):
        b._last_event.clear()
        b._last_spoke = 0
        b.game_event({"type": "combat_end"})
        settle(b)
    assert len(b.llm.msgs) == n and not spoken, spoken


def test_combat_end_wording_not_a_win():
    from spiritpal.lines import POOL_DESC, event_facts
    assert "不代表打赢" in POOL_DESC["combat_end"]
    assert "赌" in event_facts("combat_end", {})


def test_model_forgot_to_ask_program_asks():
    # 实测：第 3 次死模型只吐槽了两句，没问；程序要补一句，问出口了才记“问过”
    b, g, spoken = make("PBZ_Xigu_WP", [])
    guide(b, g)
    at(b, NEAR)
    b.memory.data["boss_log"] = {ZHUIMING: {"attempts": 2, "deaths": 2, "best": None, "beaten_at": None}}
    b.llm.answers = ["【得意】药罐子连追命都打不过？下次给本小姐看清楚再出手。"] * 3
    die(b, 3)
    assert any("怎么打" in t or "打法" in t for t in spoken), spoken
    assert b.memory.data["boss_log"][ZHUIMING]["tip_tier"] == 1
    # 刚问完：复活、开打这些不插嘴
    n = len(b.llm.msgs)
    b._last_event.clear()
    b.game_event({"type": "player_respawned", "deaths": 3})
    settle(b)
    assert len(b.llm.msgs) == n


def test_chat_bet_recorded_and_mentioned_on_death():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    at(b, NEAR)
    b.llm.answers = ["【得意】赌就赌，本小姐赌你第 3 次才过。"] * 5
    b.user_said("那你觉得我们能打赢吗？我们赌一把。")
    settle(b)
    rec = b.memory.data["boss_log"][ZHUIMING]
    assert 2 <= rec["bet"] <= 5, rec
    sp = b.llm.msgs[-1][0]["content"]
    assert f"第 {rec['bet']} 次" in sp and "打赌" in sp, sp[-300:]
    n = len(b.llm.msgs)
    die(b, 1)
    asked = [m[-1]["content"] for m in b.llm.msgs[n:] if "游戏事件" in m[-1]["content"]]
    assert asked and "赌" in asked[0], asked


def scanner(b):
    sent = []

    def send(*parts):
        if parts and parts[0] == "scan_nearby":
            sent.append(parts[1])
    b.link.send = send
    return sent


def answer_scan(b, sent, lst):
    b.link.st["nearby"] = {"id": sent[-1], "list": lst}


def test_nobar_boss_win_settles_bet():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    at(b, NEAR)
    b.memory.data["boss_log"] = {ZHUIMING: {"attempts": 2, "deaths": 2, "best": None, "beaten_at": None, "bet": 4}}
    sent = scanner(b)
    hook = lambda hp: [{"name": "Monster_HookMan", "hp": hp, "max": 18720, "d": 500}]
    b._watch_nobar_boss()
    assert sent, "Boss 跟前应该扫附近"
    answer_scan(b, sent, hook(3000))
    b._nobar["sent"] = 0
    b._watch_nobar_boss()
    assert abs(b._nobar_ratio() - 3000 / 18720) < 1e-6
    for _ in range(2):
        answer_scan(b, sent, [])
        b._nobar["sent"] = 0
        b._watch_nobar_boss()
    rec = b.memory.data["boss_log"][ZHUIMING]
    assert rec["beaten_at"] == 3, rec          # 死了 2 次，第 3 次打过
    from spiritpal.brain import Brain
    note = Brain.boss_note("boss_gone", {"_rec": rec})
    assert "你赌输了" in note, note            # 赌第 4 次，第 3 次就过了


def test_nobar_full_hp_boss_missing_is_not_win():
    b, g, spoken = make("PBZ_Xigu_WP", [])
    at(b, NEAR)
    sent = scanner(b)
    b._watch_nobar_boss()
    answer_scan(b, sent, [{"name": "Monster_HookMan", "hp": 18000, "max": 18720, "d": 500}])
    for _ in range(3):
        b._nobar["sent"] = 0
        b._watch_nobar_boss()
        answer_scan(b, sent, [])
    assert not (b.memory.data.get("boss_log") or {}).get(ZHUIMING, {}).get("beaten_at")


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("test_boss_no_bar OK")
