"""问“我上次怎么死的”，她只能照死亡记录说；编出来的 Boss 名（血煞魔君）不念。"""
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import test_self_tune as t  # noqa: E402


def test_death_record_in_prompt_and_fake_names_dropped():
    b, llm, spoken = t.make(["【惊讶】怎么连名字都没记住？血煞魔君！上次你是被小怪围死的。"])
    b.game_event({"type": "player_died", "deaths": 1})
    t.settle(b)
    llm.msgs.clear()
    spoken.clear()
    llm.answers = ["【惊讶】怎么连名字都没记住？血煞魔君！上次你是被小怪围死的。"]
    b.user_said("我上次死是不是他把我打死的？")
    t.settle(b)
    sys_prompt = llm.msgs[-1][0]["content"]
    assert "【这局的死亡记录】第 1 次" in sys_prompt and "不是 Boss" in sys_prompt, sys_prompt[-400:]
    assert not any("血煞魔君" in x for x in spoken), spoken
    assert any("小怪" in x for x in spoken), spoken


def test_real_boss_name_kept():
    b, llm, spoken = t.make([])
    b.memory.data["boss_log"] = {"赤鬼王": {"attempts": 1, "deaths": 1, "best": None, "beaten_at": None, "first": "2026-12-12"}}
    assert b._known_name("赤鬼王")
    assert not b._known_name("血煞魔君")
    b.game_event({"type": "player_died", "boss": "赤鬼王", "bossHpRatio": 0.4, "deaths": 1})
    t.settle(b)
    assert "死在 Boss 赤鬼王 手里" in b._death_lines(), b._death_lines()


if __name__ == "__main__":
    test_death_record_in_prompt_and_fake_names_dropped()
    test_real_boss_name_kept()
    print("test_no_made_up_death OK")
