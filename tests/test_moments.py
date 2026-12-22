"""不要定时巴拉巴拉说话。改成“有事才说”（默认）：看完剧情、Boss 出场 / 打赢、死了、第一次到新地方、
拿到关键道具、打倒精英怪时才开口，而且只说跟这件事有关的话。"""
import pathlib, sys, time, types

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "companion"))
import sim_session
from spiritpal import brain as brain_mod
from spiritpal.config import load_config


def test_default_is_moments():
    assert load_config()["banter"].get("mode") == "moments"
    assert load_config()["vision"].get("story") is True


def test_only_big_moments_in_sim():
    try:
        r = sim_session.run(10, mode="moments", chattiness=0.8, quiet=35)
        chatty = sim_session.run(10, mode="chatty", chattiness=0.8, quiet=35)
    finally:
        brain_mod.time = time
    # 剧本每 5 分钟：100 秒换地图（同一张图只第一次说）、120 Boss 出场、150 死、190 打赢；其余（挨打、摔、发呆、撞墙）都不说
    ok = {0, 100} | {c + d for c in (0, 300) for d in (120, 150, 190)}
    # 不是大事的那几句只能是“1 分钟没人说话”的找话（玩家第二轮：1 分钟不说话再主动找话）
    times = r["times"]
    bad = [t for i, t in enumerate(times) if not any(0 <= t - o <= 6 for o in ok) and (i == 0 or t - times[i - 1] < 58)]
    assert not bad, f"不到 1 分钟就找话了：{bad}，全部 {times}"
    assert r["lines"] >= 6, r
    assert r["lines"] <= chatty["lines"] * 0.6, (r, chatty)
    assert max(b - a for a, b in zip(times, times[1:] + [600])) <= 130, f"冷场太久：{times}"


def test_low_chattiness_still_says_moments():
    """话多少被调到很低（玩家让她少说两次后是 0.05）：大事照样说，不再随机抽签。"""
    try:
        r = sim_session.run(5, mode="moments", chattiness=0.05)
    finally:
        brain_mod.time = time
    for t in (120, 150, 190):
        assert any(0 <= x - t <= 6 for x in r["times"]), (t, r["times"])


def test_director_is_chatty():
    b = brain_mod.Brain.__new__(brain_mod.Brain)
    b.cfg, b.director = {"banter": {}}, False
    assert b.moments()
    b.director = True
    assert not b.moments(), "导演模式拍视频要她多说"
    b.cfg, b.director = {"banter": {"mode": "chatty"}}, False
    assert not b.moments()


def test_is_moment_filters():
    b = brain_mod.Brain.__new__(brain_mod.Brain)
    assert not b._is_moment("big_hit", {})
    assert not b._is_moment("idle_long", {})
    assert not b._is_moment("boss_gone", {"likelyDefeated": False}), "Boss 跑了 / 血条闪没不算"
    assert b._is_moment("boss_gone", {"likelyDefeated": True})
    assert b._is_moment("map_changed", {"map": "A"})
    assert not b._is_moment("map_changed", {"map": "A"}), "同一张图来回跑只说第一次"
    assert b._is_moment("item_got", {"item": "玄铁令"}) and b._is_moment("elite_down", {"name": "铁面判官"})


class _Clock:
    t = 1000.0
    def time(self): return self.t
    def __getattr__(self, n): return getattr(time, n)


def _story_brain(can_see=True):
    b = brain_mod.Brain.__new__(brain_mod.Brain)
    b.cfg = {"vision": {"enabled": True, "story": True}, "banter": {}}
    b.llm_on = True
    b.llm = types.SimpleNamespace(can_see=lambda: can_see)
    b.link = types.SimpleNamespace(s={"inGame": True}, state=lambda: b.link.s, connected=lambda: True)
    got = []
    b.game_event = lambda ev: got.append(ev)
    return b, got


def test_story_done_after_long_cutscene():
    clock = _Clock()
    brain_mod.time = clock
    shots = []
    import spiritpal.vision as vision
    old = vision.grab_screen
    vision.grab_screen = lambda side=1024: (shots.append(clock.t) or f"img{len(shots)}", "ok")
    try:
        b, got = _story_brain()
        # 一段 30 秒的过场（每 3 秒看一次，和 worker 空闲时的节奏一样）
        b.link.s = {"inGame": True, "cutscene": True, "hiddenReason": "cinematic"}
        for _ in range(11):
            b._watch_story(); clock.t += 3
        b.link.s = {"inGame": True}
        b._watch_story(); clock.t += 3
        b._watch_story()
        assert len(got) == 1 and got[0]["type"] == "story_done", got
        assert got[0]["seconds"] >= 25 and got[0]["_img"] == f"img{len(shots)}", got
        assert 4 <= len(shots) <= 7, shots          # 大约每 5 秒一张，不是每次都截
        # 短的镜头（6 秒）不算剧情；按 ESC 暂停也不算
        got.clear()
        b.link.s = {"inGame": True, "hiddenReason": "viewtarget", "cutscene": True}
        for _ in range(2):
            b._watch_story(); clock.t += 3
        b.link.s = {"inGame": True}
        for _ in range(2):
            b._watch_story(); clock.t += 3
        b.link.s = {"inGame": True, "hiddenReason": "paused", "cutscene": True}
        for _ in range(10):
            b._watch_story(); clock.t += 3
        b.link.s = {"inGame": True}
        for _ in range(2):
            b._watch_story(); clock.t += 3
        assert not got, got
    finally:
        vision.grab_screen = old
        brain_mod.time = time


def test_story_without_picture_says_nothing():
    """看不了图：宁可不说，也不说跟剧情无关的话。"""
    b = brain_mod.Brain.__new__(brain_mod.Brain)
    b.llm_on = True
    said = []
    b._speak_stream = lambda *a, **k: said.append(a) or ""
    b._react_story({"type": "story_done", "seconds": 40, "_img": None}, 0)
    assert not said


def test_story_prompt_uses_picture():
    sent = []
    b = brain_mod.Brain.__new__(brain_mod.Brain)
    b.llm_on = True
    b.persona = types.SimpleNamespace(names={"call": "大侠", "me": "本萤", "name": "阿萤"})
    b.history = []
    b._system = lambda extra="": "系统"
    b._style_rules = lambda: ""
    b._remember_line = lambda line: None
    b.llm = types.SimpleNamespace(provider="ollama", with_image=brain_mod.LLM.with_image,
                                  stream=lambda msgs, tools=None, **k: sent.append(msgs) or iter(()))
    b._speak_stream = lambda chunks, cid, mode="chat": (list(chunks), "这段好虐")[1]
    b._react_story({"type": "story_done", "seconds": 40, "_img": "IMG"}, 0)
    last = sent[0][-1]
    assert last.get("images") == ["IMG"] and "剧情" in last["content"] and "不编" in last["content"], last
    assert b.history and "这段好虐" in b.history[-1]["content"]


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
    print("test_moments OK")
