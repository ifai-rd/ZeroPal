"""角色卡：性格标签生成人设、改称呼后人设和事件提示跟着换、开场白（固定 / AI 没开时退回）、热更新、形象跟角色走。"""
import json, sys, time, tempfile, pathlib, tomllib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.config import load_config, load_persona, Persona
from spiritpal.persona_kit import compose_prompt, personalize, fill, TRAITS, STARTERS
from spiritpal.brain import Brain
from spiritpal.llm import Chunk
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


class DeadLLM:
    """大模型没开：一调用就报错。"""
    def stream(self, *a, **k):
        raise ConnectionError("Ollama 没开")
    def complete(self, *a, **k):
        raise ConnectionError("Ollama 没开")


class EchoLLM:
    def __init__(self): self.msgs = []
    def stream(self, msgs, tools=None, **k):
        self.msgs.append(msgs)
        yield Chunk(text="【开心】来啦来啦！", done=True)


def make_brain(persona, llm):
    spoken = []
    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass
    cfg = load_config()
    sp = Speaker(NoTTS(), FakePlayer(), FakeLink(), UI())
    b = Brain(cfg, persona, llm, None, FakeLink(), sp, pathlib.Path(tempfile.mkdtemp()), UI())
    return b, spoken


def wait(lst, n, timeout=8):
    t = time.time()
    while len(lst) < n and time.time() - t < timeout:
        time.sleep(0.05)


def test_kit():
    p = compose_prompt("小橘", "铲屎的", "本喵", ["傲娇", "贪吃"], "能吃吗")
    assert "小橘" in p and "铲屎的" in p and "本喵" in p and "能吃吗" in p, p
    assert TRAITS["傲娇"].format(call="铲屎的", me="本喵") in p
    assert len(p) < 600, "人设要一屏以内"
    for s in STARTERS.values():
        assert all(t in TRAITS for t in s["traits"])
    base = {"name": "阿萤", "call": "大侠", "me": "本萤"}
    cur = {"name": "小灯", "call": "阿杰", "me": "本萤"}
    assert personalize("大侠又死了，阿萤记下了。{call}加油", base, cur) == "阿杰又死了，小灯记下了。阿杰加油"
    # 单字自称不替换，免得把“我”字全换掉
    assert personalize("我来了", {"me": "我"}, {"me": "本喵"}) == "我来了"
    assert fill("{call}，{name}来啦{oops}", "阿萤", "大侠", "本萤") == "大侠，阿萤来啦{oops}"
    print("kit OK")


def test_personas_have_card_fields():
    for key in ("ayin", "maozhu"):
        base = ROOT / "tests/fixtures/personas" if key == "ayin" else ROOT / "companion/personas"
        d = tomllib.loads((base / f"{key}/persona.toml").read_text(encoding="utf-8"))
        assert d.get("self_call") and d.get("traits") and d.get("greeting", {}).get("text"), key
        assert d.get("look", {}).get("skin"), key
        skin = d["look"]["skin"]
        assert (ROOT / f"game-mod/ue4ss/Mods/SpiritPal/Scripts/skins/{skin}.skin").exists(), skin
    print("persona fields OK")


def test_rename_flows_into_prompts():
    persona = load_persona("ayin")
    persona.data["player_call"] = "阿杰"   # 设置页把“大侠”改成“阿杰”
    llm = EchoLLM()
    b, spoken = make_brain(persona, llm)
    sysmsg = b._system()
    assert "阿杰" in sysmsg and "大侠" not in sysmsg, "人设里写死的“大侠”要换成新称呼"
    b._react({"type": "player_died", "deaths": 3})   # 直接走反应流程，不受随机概率影响
    ev = llm.msgs[-1][-1]["content"]
    assert "大侠" not in ev, ev
    print("rename OK")


def test_greeting_fixed_and_fallback():
    persona = load_persona("ayin")
    persona.data["greeting"] = {"mode": "fixed", "text": "{call}，{name}到！"}
    b, spoken = make_brain(persona, EchoLLM())
    b.game_event({"type": "session_start"})
    wait(spoken, 1)
    assert spoken and spoken[0] == "大侠，阿萤到！", spoken
    # AI 模式但大模型没开：退回固定那句，不报错
    persona2 = load_persona("maozhu")
    b2, spoken2 = make_brain(persona2, DeadLLM())
    b2.game_event({"type": "session_start"})
    wait(spoken2, 1)
    assert spoken2 and "铲屎的" in spoken2[0], spoken2
    print("greeting OK")


def test_hot_reload():
    persona = load_persona("ayin")
    llm = EchoLLM()
    b, spoken = make_brain(persona, llm)
    cfg = load_config()
    cfg["banter"]["roast"] = 0.1
    cfg["banter"]["off"] = ["fell"]
    cat = load_persona("maozhu")
    b.memory.data["total_deaths"] = 37
    b.memory.data["facts"] = ["玩家喜欢双刀"]
    b.reload(cfg, cat)
    assert b.memory.data["total_deaths"] == 37, "换角色后死亡数要带过去"
    assert not b.memory.data.get("facts"), "记住的事属于原来的角色"
    assert b.persona.key == "maozhu" and b.roast == 0.1 and "fell" in b.off
    assert "memory_maozhu.json" in str(b.memory.path)
    assert "本喵" in b._system()
    print("hot reload OK")


def test_app_watch():
    """陪伴程序发现 persona.local.toml 变了 → 重读并交给 brain。"""
    import spiritpal.__main__ as m
    app = m.App.__new__(m.App)
    app.cfg = load_config(); app.persona = load_persona("ayin")
    app.cfg_path = None; app._watch_next = 0; app._watch_sig = None; app.on_persona_changed = None
    calls = []
    class B:
        llm = None
        def reload(self, cfg, p): calls.append(p.name)
        def game_event(self, ev): calls.append(ev["type"])
    class L:
        def connected(self): return False
    app.brain, app.link = B(), L()
    app.speaker = app.player = None
    sig = (1, 2, 3)
    app._watch_files = lambda: sig
    app._hot_reload()          # 第一次只记下现状
    assert calls == []
    sig = (1, 2, 4)
    app._watch_next = 0
    app._hot_reload()
    assert calls and calls[0] == app.persona.name, calls
    print("app watch OK")


if __name__ == "__main__":
    test_kit()
    test_personas_have_card_fields()
    test_rename_flows_into_prompts()
    test_greeting_fixed_and_fallback()
    test_hot_reload()
    test_app_watch()
    print("test_character_card OK")
