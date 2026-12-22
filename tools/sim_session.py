"""模拟玩一局（假时钟、假大模型），看她多久说一句、有没有冷场或刷屏。调“话痨”参数用。

用法：python tools/sim_session.py [分钟数，默认 10] [--director]
不连游戏、不用显卡；大模型换成一个按顺序编号回话的假模型，只看“什么时候说话”，不看说得好不好。
"""
from __future__ import annotations

import sys
import tempfile
import time as _real_time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色

from spiritpal import brain as brain_mod  # noqa: E402
from spiritpal.config import load_config, load_persona  # noqa: E402
from spiritpal.llm import Chunk  # noqa: E402
from spiritpal.speaker import Speaker  # noqa: E402
from spiritpal.tts import NoTTS  # noqa: E402


class Clock:
    t = 1_000_000.0

    def time(self):
        return self.t

    def __getattr__(self, name):
        return getattr(_real_time, name)


CLOCK = Clock()


class FakeLLM:
    tools_supported = False
    provider = "ollama"
    n = 0

    def can_see(self):
        return False

    def stream(self, msgs, tools=None, **k):
        FakeLLM.n += 1
        yield Chunk(text=f"【开心】第{'甲乙丙丁戊己庚辛壬癸'[FakeLLM.n % 10]}{FakeLLM.n}号台词好玩哦！", done=True)


class Link:
    def __init__(self):
        self.s = {"inGame": True}

    def state(self):
        return self.s

    def connected(self):
        return True

    def __getattr__(self, name):
        return lambda *a, **k: None


def script(minutes: int):
    """一局的剧本：秒 → (事件, 状态变化)。照“探索 → 小怪 → Boss → 发呆 → 探索”循环。"""
    ev = {0: [{"type": "session_start"}]}
    for base in range(0, minutes * 60, 300):
        def at(sec, e):
            ev.setdefault(base + sec, []).append(e)
        at(20, {"type": "combat_start"})
        at(30, {"type": "big_hit", "lost": 200, "hp": 300, "max": 1000})
        at(48, {"type": "combat_end"})
        at(70, {"type": "fell", "meters": 15})
        at(100, {"type": "map_changed", "map": "PBZ_Test"})
        at(120, {"type": "boss_appeared", "boss": "魔渊"})
        at(135, {"type": "big_hit", "lost": 300, "hp": 200, "max": 1000, "boss": "魔渊"})
        at(141, {"type": "healed", "from": 20, "to": 60, "wasLow": True, "wasted": False})
        at(150, {"type": "player_died", "deaths": base // 300 + 1, "boss": "魔渊", "bossHpRatio": 0.4})
        at(156, {"type": "player_respawned"})
        at(190, {"type": "boss_gone", "boss": "魔渊", "likelyDefeated": True, "playerDead": False})
        at(215, {"type": "idle_long", "seconds": 15, "stage": 1})
        at(260, {"type": "idle_long", "seconds": 60, "stage": 2})
        at(280, {"type": "stuck"})
    return ev


def run(minutes=10, director=False, quiet=None, chattiness=None, verbose=False, cutscene=False, no_events=False,
        mode="chatty"):
    brain_mod.time = CLOCK
    spoken = []

    class UI:
        def subtitle(self, t, s):
            spoken.append((CLOCK.t, t))

        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass

    cfg = load_config()
    cfg["banter"]["director"] = director
    cfg["banter"]["mode"] = mode   # 默认按“话多”模拟（老测试测的是它）；mode="moments" 模拟有事才说
    cfg["banter"]["director_until"] = 4e9 if director else 0   # 模拟时钟从 0 起，期限给远一点
    if quiet is not None:
        cfg["banter"]["quiet_seconds"] = quiet
    if chattiness is not None:
        cfg["banter"]["chattiness"] = chattiness
    link = Link()
    sp = Speaker(NoTTS(), type("P", (), {"playing": False, "on_level": None, "stop": lambda s: None,
                                          "play": lambda s, a, r: True})(), link, UI())
    b = brain_mod.Brain(cfg, load_persona("ayin"), FakeLLM(), None, link, sp, Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    start = CLOCK.t
    ev = {} if no_events else script(minutes)
    for sec in range(minutes * 60):
        CLOCK.t = start + sec
        phase = sec % 300
        link.s = {"inGame": True, "combat": not no_events and (20 <= phase < 48 or 120 <= phase < 190),
                  "boss": "魔渊" if (120 <= phase < 190 and not no_events) else None,
                  "dead": 150 <= phase < 156 and not no_events}
        if cutscene and 60 <= phase < 100:   # 每 5 分钟一段 40 秒的过场动画
            link.s["cutscene"] = True
        for e in ev.get(sec, []):
            b.game_event(dict(e))
        t0 = _real_time.time()
        while (not b._jobs.empty() or sp.busy) and _real_time.time() - t0 < 2:
            _real_time.sleep(0.005)
        if b._jobs.empty() and not sp.busy:
            b._maybe_ambient()
            while sp.busy and _real_time.time() - t0 < 2:
                _real_time.sleep(0.005)
    # 一句可能被切成几条字幕：同一秒的算一句
    times = sorted({round(t - start) for t, _ in spoken})
    gaps = [b2 - a for a, b2 in zip([0] + times, times + [minutes * 60])]
    if verbose:
        for t, s in spoken:
            print(f"{int(t - start) // 60:02d}:{int(t - start) % 60:02d}  {s}")
    return {"lines": len(times), "per_min": round(len(times) / minutes, 1), "max_gap": max(gaps),
            "gaps_over_40s": sum(g > 40 for g in gaps), "times": times}


if __name__ == "__main__":
    m = int(next((a for a in sys.argv[1:] if a.isdigit()), 10))
    r = run(m, director="--director" in sys.argv, verbose="-v" in sys.argv)
    print(f"{m} 分钟：说了 {r['lines']} 句（每分钟 {r['per_min']}），最长冷场 {r['max_gap']} 秒，超过 40 秒的冷场 {r['gaps_over_40s']} 次")
