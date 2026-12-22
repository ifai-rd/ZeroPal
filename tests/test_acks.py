"""问了先应一声；回答玩家时不插闲聊、残血提醒不吞问题；联网搜最多等 4 秒；认不出区域时不编路线。"""
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.brain import ACKS, Brain  # noqa: E402
from spiritpal.config import load_config, load_persona  # noqa: E402
from spiritpal.guides import WebGuides  # noqa: E402
from spiritpal.llm import Chunk  # noqa: E402
from spiritpal.speaker import Speaker  # noqa: E402
from spiritpal.tts import NoTTS  # noqa: E402


class FakePlayer:
    playing = False
    on_level = None
    def stop(self): pass
    def play(self, a, r): return True


class Link:
    def __init__(self, st): self.st = st
    def state(self): return self.st
    def connected(self): return True
    def __getattr__(self, name): return lambda *a, **k: None


class SlowLLM:
    tools_supported = False
    provider = "ollama"
    def __init__(self, answer, delay): self.answer, self.delay, self.calls = answer, delay, 0
    def can_see(self): return False
    def stream(self, msgs, tools=None, max_tokens=0, temperature=None):
        self.calls += 1
        time.sleep(self.delay)
        yield Chunk(text=self.answer, done=True)


class NoGuides:
    def lookup_scored(self, q): return "", False


def make(answer, delay, st=None):
    spoken = []

    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass

    cfg = load_config()
    link = Link(st or {"inGame": True, "map": "PBZ_Unknown_WP"})
    sp = Speaker(NoTTS(), FakePlayer(), link, UI())
    llm = SlowLLM(answer, delay)
    b = Brain(cfg, load_persona("ayin"), llm, NoGuides(), link, sp, pathlib.Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    return b, llm, spoken


def settle(b, timeout=10):
    t = time.time()
    time.sleep(0.3)
    while (b.speaker.busy or not b._jobs.empty() or getattr(b, "_answering", False)) and time.time() - t < timeout:
        time.sleep(0.05)
    time.sleep(0.3)


def is_ack(text, b):
    return any(text == a for v in b.ack_lines().values() for a in v)


def test_slow_answer_gets_ack_first():
    b, llm, spoken = make("【开心】你今天状态不错嘛。", 4.0)   # 比“想一想”的应声（ACK_DELAY think 2.5 秒）明显慢；原来正好 2.5 秒，两边抢跑，CI 上时过时不过
    b.user_said("你觉得我今天打得怎么样")
    settle(b)
    assert len(spoken) == 2 and is_ack(spoken[0], b) and spoken[0] in b.ack_lines()["think"], spoken
    assert "状态不错" in spoken[1]


def test_fast_answer_no_ack():
    b, llm, spoken = make("【开心】还行吧。", 0.1)
    b.user_said("你觉得我今天打得怎么样")
    settle(b)
    assert spoken == ["还行吧。"], spoken


def test_ack_uses_names_and_kinds():
    b, *_ = make("", 0)
    acks = b.ack_lines()
    assert set(acks) == set(ACKS)
    assert all("{" not in a for v in acks.values() for a in v)
    me = b.persona.names["me"]
    assert any(me in a for a in acks["look"])


def test_where_to_go_honest_when_region_unknown():
    b, llm, spoken = make("【开心】往左拐，看到红光的稻草人就到了。", 0.1)
    b.user_said("我现在要去哪里")
    settle(b)
    assert llm.calls == 0, "认不出区域时不该让模型编路线"
    assert spoken and "地图" in spoken[-1], spoken


def test_where_lines_rotate_and_death_count():
    b, llm, spoken = make("", 0.1)
    picks = [b._pick_fresh(("a", "b", "c"), "k") for _ in range(30)]
    assert all(x != y for x, y in zip(picks, picks[1:]))
    from spiritpal.lines import wrong_mood
    assert wrong_mood("ambient", {"_deaths": 1, "_total_deaths": 5}, "才玩俩分钟就躺了仨次？")
    assert not wrong_mood("ambient", {"_deaths": 1, "_total_deaths": 5}, "累计躺了5次啦")
    assert not wrong_mood("ambient", {"_deaths": 1}, "一次都没躺？不对，躺了1次")


def test_no_chatter_while_answering_and_urgent_keeps_question():
    st = {"inGame": True, "hp": 100, "hpMax": 1000, "combat": True, "boss": "斧老大"}
    b, llm, spoken = make("【平静】上次是被斧老大一斧子劈倒的。", 1.0, st)
    b.cfg["banter"]["acks"] = False
    b.user_said("我上次死是不是他打死的")
    time.sleep(0.3)
    assert b.answering_user()
    b.game_event({"type": "big_hit", "lost": 300, "hp": 100, "max": 1000})
    b.game_event({"type": "low_hp", "percent": 10, "combat": True, "boss": "斧老大", "hp": 100, "max": 1000})
    settle(b)
    assert any("斧子" in t for t in spoken), f"玩家的问题被吞了：{spoken}"
    assert len(spoken) <= 2, spoken          # 最多插一句短的救命话，不插闲聊


def test_web_budget():
    w = WebGuides.__new__(WebGuides)
    w.BUDGET_SECONDS = 0.5
    w.BACKOFF_SECONDS = 600
    w._search = lambda q: time.sleep(3) or [{"title": "x"}]
    t = time.time()
    assert w.search("怎么打") == []
    assert time.time() - t < 1.2
    assert w.search("别的") == []            # 失败后一段时间内直接跳过


if __name__ == "__main__":
    test_slow_answer_gets_ack_first()
    test_fast_answer_no_ack()
    test_ack_uses_names_and_kinds()
    test_where_to_go_honest_when_region_unknown()
    test_where_lines_rotate_and_death_count()
    test_no_chatter_while_answering_and_urgent_keeps_question()
    test_web_budget()
    print("test_acks OK")
