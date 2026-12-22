"""看一眼：先说怪、危险、接下来会发生什么；打架时只说一句；Boss 出场 / 半血自动看一眼（默认关）。"""
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.brain import Brain  # noqa: E402
from spiritpal.config import load_config, load_persona  # noqa: E402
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


class SeeLLM:
    tools_supported = False
    provider = "ollama"
    def __init__(self, answer): self.answer, self.calls = answer, []
    def can_see(self): return True
    def with_image(self, msgs, img, provider): return msgs + [{"role": "user", "content": "[图]"}]
    def stream(self, msgs, tools=None, max_tokens=0, temperature=None):
        self.calls.append(msgs)
        yield Chunk(text=self.answer, done=True)


class Guides:
    def lookup_scored(self, q):
        if "斧老大" in q:
            return "Boss 斧老大 彭猛：黑光招式一定要闪，跺地之后的蓝光要弹反。", True
        return "", False


def make(st, answer, auto=False):
    spoken, users = [], []

    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): users.append(t)

    cfg = load_config()
    cfg["vision"]["auto_boss"] = auto
    link = Link(st)
    sp = Speaker(NoTTS(), FakePlayer(), link, UI())
    llm = SeeLLM(answer)
    b = Brain(cfg, load_persona("ayin"), llm, Guides(), link, sp, pathlib.Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    b._screenshot = lambda forced: "IMG"
    return b, llm, spoken, users


def settle(b, timeout=8):
    t = time.time()
    time.sleep(0.2)
    while (b.speaker.busy or not b._jobs.empty()) and time.time() - t < timeout:
        time.sleep(0.05)
    time.sleep(0.2)


BOSS = {"inGame": True, "boss": "斧老大", "bossHp": 400, "bossHpMax": 1000, "hp": 300, "hpMax": 1000,
        "combat": True, "deaths": 2, "map": "PBZ_Xigu_WP"}


def test_brief_in_boss_fight():
    b, llm, spoken, _ = make(dict(BOSS), "")
    fight, brief = b._look_brief()
    assert fight
    assert brief.index("怪") < brief.index("危险") < brief.index("玩家自己") < brief.index("预判")
    assert "只说一句" in brief and "三十字" in brief
    assert "斧老大" in brief and "黑光" in brief          # 正在打的 Boss 的攻略带上
    assert "%" not in brief and "400" not in brief       # 血量用话说，不给数字
    assert "不准编招式名" in brief


def test_brief_calm():
    b, *_ = make({"inGame": True, "deaths": 0}, "")
    fight, brief = b._look_brief()
    assert not fight and "最多两句" in brief and "【攻略，只能" not in brief


def test_fight_look_says_one_sentence():
    b, llm, spoken, _ = make(dict(BOSS), "【着急】它在蓄力黑光，赶紧闪开！血条还剩一小半，压上去。别贪刀，留着药。")
    b.look()
    settle(b)
    assert len(spoken) == 1, spoken
    assert "黑光" in spoken[0]


def test_auto_look_off_by_default():
    b, llm, spoken, _ = make(dict(BOSS), "【平静】嗯。")
    assert b.auto_look("x") is False
    b._check_boss_half()
    assert b._jobs.empty()


def test_auto_look_boss_half_once():
    st = dict(BOSS)
    b, llm, spoken, users = make(st, "【着急】它要冲过来了，准备闪！")
    b.cfg["vision"]["auto_boss"] = True
    b._check_boss_half()
    b._check_boss_half()                 # 同一个 Boss 只看一次
    assert b._jobs.qsize() == 1
    settle(b)
    assert spoken and not users          # 自动看的不显示成“你：……”
    st["bossHp"] = 900
    b.game_event({"type": "boss_appeared", "boss": "斧老大", "firstTime": False, "seq": 2})
    settle(b)
    assert len(llm.calls) >= 2           # Boss 再出场：自动看一眼代替普通的出场台词（和上次说的一样时会让她重说一次）


if __name__ == "__main__":
    test_brief_in_boss_fight()
    test_brief_calm()
    test_fight_look_says_one_sentence()
    test_auto_look_off_by_default()
    test_auto_look_boss_half_once()
    print("test_look_battle OK")
