"""语音让她“多说话”，她把话多少 0.9→0.95、找话间隔 25→15，可还是一分钟一句。
原因：有事才说模式有个 60 秒的下限，不看这两个设置；小事也一律不说。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_map_names import make  # noqa: E402


def test_gap_follows_settings():
    b, _, _ = make("PBZ_Xigu_WP", [])
    assert b.moments()
    b.quiet_seconds, b.chattiness = 35, 0.8
    assert abs(b._moment_gap() - 60) < 1, "默认还是一分钟"
    b.quiet_seconds, b.chattiness = 15, 0.95
    assert b._moment_gap() < 20, b._moment_gap()
    b.quiet_seconds, b.chattiness = 120, 0.3
    assert b._moment_gap() > 200, "让她少说：间隔变长"
    b.quiet_seconds, b.chattiness = 1, 1.0
    assert b._moment_gap() >= 10, "最短 10 秒"


def test_high_chattiness_lets_small_events_through():
    b, _, _ = make("PBZ_Xigu_WP", [])
    pushed = []
    b._push = lambda prio, job: pushed.append(job)
    b.banter_on = True
    b.chattiness = 0.8
    b.game_event({"type": "fell", "meters": 8})
    assert not pushed, "平时：摔一下不算大事，不说"
    b.chattiness = 0.95
    b._last_spoke = 0
    b.game_event({"type": "fell", "meters": 8})
    assert pushed, "让她多说以后：小事也说"


if __name__ == "__main__":
    test_gap_follows_settings()
    test_high_chattiness_lets_small_events_through()
    print("test_talk_more OK")
