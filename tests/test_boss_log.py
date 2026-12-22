"""Boss 挑战档案：次数、死亡、最好成绩、第几次打过；本次小结。"""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "companion"))
from spiritpal.brain import Brain, Memory  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    b = Brain.__new__(Brain)
    b.memory = Memory(Path(d) / "m.json")
    b.session = {"start": 0, "deaths": 0, "beaten": [], "met": []}
    b.banter_on = False
    from collections import deque
    b._events, b._last_fight = deque(maxlen=40), 0.0

    def ev(**k):
        e = dict(k)
        b.game_event(e)
        return e

    e = ev(type="boss_appeared", boss="鬼王")
    assert "第一次" in Brain.boss_note("boss_appeared", e)
    ev(type="player_died", boss="鬼王", bossHpRatio=0.6)
    e = ev(type="player_died", boss="鬼王", bossHpRatio=0.3)
    assert "进步" in Brain.boss_note("player_died", e), Brain.boss_note("player_died", e)
    ev(type="boss_gone", boss="鬼王", likelyDefeated=False)
    import time
    b.memory.data["boss_log"]["鬼王"]["_last_seen"] -= 30
    e = ev(type="boss_appeared", boss="鬼王")
    n = Brain.boss_note("boss_appeared", e)
    assert "第 2 次" in n and "不到一半" in n and "%" not in n, n  # 不给百分比（回放：“残 8%”）
    e = ev(type="boss_gone", boss="鬼王", likelyDefeated=True)
    assert "挑战了 2 次" in Brain.boss_note("boss_gone", e)
    rec = Memory(Path(d) / "m.json").data["boss_log"]["鬼王"]
    assert rec["attempts"] == 2 and rec["deaths"] == 2 and rec["beaten_at"] == 2 and abs(rec["best"] - 0.3) < 1e-9
    s = b.session_summary()
    assert s["deaths"] == 2 and s["beaten"] == "鬼王", s
print("test_boss_log OK")
