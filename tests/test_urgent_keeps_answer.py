"""玩家刚问完，残血提醒插进来，回答不能被整段扔掉：提醒插到最前面喊，回答接着说完。"""
import pathlib
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.brain import Brain  # noqa: E402
from spiritpal.config import load_config, load_persona  # noqa: E402
from spiritpal.llm import Chunk  # noqa: E402
from spiritpal.speaker import Speaker  # noqa: E402


class SlowTTS:
    def synth(self, text):
        time.sleep(0.05)
        return [0.0] * 2400, 24000


class Player:
    """播一句要 0.3 秒，可以被 stop 掐断。"""
    def __init__(self): self.playing, self._stop = False, threading.Event()
    on_level = None
    def stop(self): self._stop.set()
    def play(self, a, r):
        self._stop.clear(); self.playing = True
        self._stop.wait(0.3); self.playing = False
        return True


class Link:
    def state(self): return {"inGame": True, "combat": True, "hp": 50, "hpMax": 1000, "sessionMinutes": 3, "deaths": 1}
    def connected(self): return True
    def __getattr__(self, name): return lambda *a, **k: None


class LLM:
    """像真模型一样一点一点吐字。"""
    tools_supported = False
    provider = "ollama"
    def can_see(self): return False
    def stream(self, msgs, tools=None, max_tokens=0, temperature=None):
        for piece in ["【平静】", "哼，", "上次那个", "怪确实厉害。", "但这次", "你状态更好，", "完全有机会。"]:
            time.sleep(0.15)
            yield Chunk(text=piece)
        yield Chunk(text="", done=True)


def test_speaker_urgent_keeps_rest():
    spoken = []

    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
    sp = Speaker(SlowTTS(), Player(), Link(), UI())
    for t in ["第一句。", "第二句。", "第三句。"]:
        sp.say(t)
    time.sleep(0.15)
    sp.say_urgent("喝药喝药！")
    t0 = time.time()
    while sp.busy and time.time() - t0 < 5:
        time.sleep(0.05)
    assert "喝药喝药！" in spoken and spoken.index("喝药喝药！") <= 1, spoken
    for t in ["第二句。", "第三句。"]:
        assert spoken.count(t) == 1, spoken       # 一句不丢、也不重复
    assert spoken.index("第三句。") > spoken.index("喝药喝药！")
    # 已经念了一大半的那句被掐掉后不重念（整句念两遍像复读）
    class LongPlayer(Player):
        def play(self, a, r):
            self._stop.clear(); self.playing = True
            self._stop.wait(2.0); self.playing = False
            return True
    spoken.clear()
    sp2 = Speaker(SlowTTS(), LongPlayer(), Link(), UI())
    sp2.say("这句已经念了一大半。")
    sp2.say("下一句。")
    time.sleep(1.2)
    sp2.say_urgent("喝药！")
    t0 = time.time()
    while sp2.busy and time.time() - t0 < 8:
        time.sleep(0.05)
    assert spoken.count("这句已经念了一大半。") == 1 and spoken[-2:] == ["喝药！", "下一句。"], spoken


def test_low_hp_does_not_swallow_answer():
    spoken = []

    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass
    cfg = load_config()
    sp = Speaker(SlowTTS(), Player(), Link(), UI())
    b = Brain(cfg, load_persona("ayin"), LLM(), None, Link(), sp, pathlib.Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    b.cfg["banter"]["acks"] = False
    b.quick_urgent = True
    b.persona.data.setdefault("quick_lines", {})["critical_hp"] = ["【激动】喝药喝药！"]
    b.user_said("我上次是怎么死的？")
    time.sleep(0.7)                         # 回答刚说出第一句
    b.game_event({"type": "critical_hp", "hp": 50, "max": 1000, "combat": True})  # “有事才说”模式下也会喊的那种
    t0 = time.time()
    time.sleep(0.3)
    while (sp.busy or getattr(b, "_answering", False) or not b._jobs.empty()) and time.time() - t0 < 8:
        time.sleep(0.05)
    text = "".join(spoken)
    assert "喝药喝药！" in text, spoken
    assert "完全有机会。" in text, f"回答后半段被扔了：{spoken}"


def test_alert_after_answer_generated_but_still_speaking():
    # 真模型 0.14 秒就把 3 句都送进 speaker，回答“想完”了但还在念；这时残血提醒不能清空队列
    spoken = []

    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass

    class FastLLM(LLM):
        def stream(self, msgs, tools=None, max_tokens=0, temperature=None):
            yield Chunk(text="【平静】这局你才死一次，之前不算。按记录你是摔死的。再问本喵就去蹭鱼干了。", done=True)
    sp = Speaker(SlowTTS(), Player(), Link(), UI())
    b = Brain(load_config(), load_persona("ayin"), FastLLM(), None, Link(), sp, pathlib.Path(tempfile.mkdtemp()), UI())
    b.line_pool = False
    b.cfg["banter"]["acks"] = False
    b.quick_urgent = True
    b.persona.data.setdefault("quick_lines", {})["critical_hp"] = ["【激动】喝药喝药！"]
    b.user_said("我上次怎么死的？")
    t0 = time.time()
    while not spoken and time.time() - t0 < 3:
        time.sleep(0.02)
    time.sleep(0.1)
    assert not b._answering                  # 回答已经想完了，只是还在念
    b.game_event({"type": "critical_hp", "hp": 50, "max": 1000, "combat": True})
    t0 = time.time()
    while sp.busy and time.time() - t0 < 6:
        time.sleep(0.05)
    text = "".join(spoken)
    assert "喝药喝药！" in text and "按记录你是摔死的。" in text, spoken


if __name__ == "__main__":
    test_alert_after_answer_generated_but_still_speaking()
    test_speaker_urgent_keeps_rest()
    test_low_hp_does_not_swallow_answer()
    print("test_urgent_keeps_answer OK")
