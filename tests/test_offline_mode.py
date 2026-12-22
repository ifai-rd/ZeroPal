"""省显卡模式：不用大模型，事件念写好的台词；大模型中途挂了也有台词顶上；设置页开关能存能读。"""
import os, sys, time, tempfile, pathlib, importlib.util
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.config import load_config, load_persona
from spiritpal import offline_lines
from spiritpal.brain import Brain, EVENT_RULES
from spiritpal.speaker import Speaker
from spiritpal.tts import NoTTS


class FakePlayer:
    playing = False; on_level = None
    def stop(self): pass
    def play(self, a, r): return True


class FakeLink:
    def state(self): return {}
    def connected(self): return False
    def __getattr__(self, name):
        return lambda *a, **k: None


class NoCallLLM:
    def __init__(self): self.n = 0
    def stream(self, *a, **k):
        self.n += 1
        raise AssertionError("省显卡模式不该调用大模型")


class DeadLLM:
    def stream(self, *a, **k):
        raise ConnectionError("Ollama 没开")


def make(pkey, llm, enabled):
    spoken = []
    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass
    cfg = load_config(); cfg["llm"]["enabled"] = enabled
    sp = Speaker(NoTTS(), FakePlayer(), FakeLink(), UI())
    b = Brain(cfg, load_persona(pkey), llm, None, FakeLink(), sp, pathlib.Path(tempfile.mkdtemp()), UI())
    return b, spoken


def settle(b):
    t = time.time(); time.sleep(0.1)
    while (b.speaker.busy or not b._jobs.empty()) and time.time() - t < 8:
        time.sleep(0.05)
    time.sleep(0.1)


def test_every_event_has_lines():
    names = {"call": "大侠", "me": "本萤", "name": "阿萤"}
    skip = {"low_hp", "critical_hp", "need_heal", "low_stamina"}   # 这几个走 [quick_lines]
    for kind in EVENT_RULES:
        if kind in skip:
            continue
        line = offline_lines.pick(kind, {"boss": "魔渊", "title": "药罐子", "minutes": 120}, names, duration="两个小时")
        assert line, kind
        assert "{" not in line and "}" not in line, line
    assert offline_lines.line_key("healed", {"wasLow": True}) == "healed:timely"
    assert offline_lines.line_key("boss_gone", {"playerDead": True, "likelyDefeated": True}) == "boss_gone:lose"
    assert offline_lines.line_key("player_died", {"cause": "fall", "boss": "x"}) == "player_died:fall"
    # 最近说过的先不选
    seen = set()
    for _ in range(6):
        l = offline_lines.pick("healed", {"wasted": True}, names, recent=list(seen))
        seen.add(offline_lines._bare(l))
    assert len(seen) == 2


def test_brain_offline():
    llm = NoCallLLM()
    b, spoken = make("ayin", llm, enabled=False)
    b._react({"type": "boss_appeared", "boss": "魔渊"})
    settle(b)
    assert spoken and "{" not in "".join(spoken), spoken
    spoken.clear()
    b._react({"type": "healed", "wasLow": True, "wasted": False, "from": 10, "to": 60})
    settle(b)
    assert "浪费" not in "".join(spoken) and spoken, spoken
    spoken.clear()
    b._reply("这关怎么打")
    settle(b)
    assert "省显卡模式" in "".join(spoken), spoken
    # 猫主子用自己的台词
    b2, sp2 = make("maozhu", NoCallLLM(), enabled=False)
    b2._react({"type": "long_session", "minutes": 125})
    settle(b2)
    assert "两个小时" in "".join(sp2) and "本喵" in "".join(sp2), sp2
    assert llm.n == 0


def test_llm_dies_midway():
    b, spoken = make("ayin", DeadLLM(), enabled=True)
    b.line_pool = False
    b._react({"type": "fell", "meters": 20})
    settle(b)
    assert spoken, "大模型挂了也要有台词顶上"


def test_settings_toggle():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP 设置页（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from spiritpal import settings_ui as ui
    app = QApplication.instance() or QApplication([])
    w = ui.SettingsWindow()
    w._write_game = lambda: None
    assert w.t_nogpu.isChecked() is False
    w.t_nogpu.setChecked(True)
    got = {}
    w.store.set = lambda path, v: got.__setitem__(path, v)   # 不写文件，只看要存什么
    w._collect_app()
    assert got.get("llm.enabled") is False, got.get("llm.enabled")
    w.close()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn(); print("PASS", name)
    print("test_offline_mode OK")
