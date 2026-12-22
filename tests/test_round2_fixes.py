"""回放第 2 轮剩下的小毛病：八分血、死了说赢、换地图走台词池。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "companion"))

from spiritpal.lines import POOL_DESC, allowed_numbers, bad_numbers, pool_key, wrong_mood  # noqa: E402


def test_hp_fraction_always_bad():
    ok = allowed_numbers({"bossHpRatio": 0.08, "deaths": 8})
    assert 8 in ok  # 别的字段允许 8，但“八分血”还是要拦
    assert bad_numbers("这回居然把老魔拖剩八分血？", ok) == [8]
    assert bad_numbers("老魔只剩三成血了", ok) == [3]
    assert bad_numbers("死了八次还不服？", ok) == []


def test_died_no_win():
    assert wrong_mood("player_died", {}, "本喵就勉为其难陪你再赢一次！")
    assert wrong_mood("player_respawned", {}, "起来，这把一定赢")
    assert wrong_mood("boss_gone", {"playerDead": True}, "恭喜打过了")
    assert not wrong_mood("player_died", {}, "就差一点点就赢了，可惜！")
    assert not wrong_mood("player_died", {}, "又躺了？")
    assert not wrong_mood("boss_gone", {"likelyDefeated": True}, "赢了！")


def test_map_changed_pooled():
    assert "map_changed" in POOL_DESC
    assert pool_key("map_changed", {"map": "PBZ_X"}) == "map_changed"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("OK")
