"""导演模式：话最多、提醒全开、每句话带时间记进“台词记录”；“现在说一句”键不管冷却。"""
import sys, time, tempfile, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
__import__("os").environ.setdefault("SPIRITPAL_EXTRA_PERSONAS", str(ROOT / "tests" / "fixtures" / "personas"))  # 阿萤已不是自带角色，只留作测试角色
from spiritpal.config import load_config, load_persona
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


class CountLLM:
    def __init__(self): self.msgs = []
    def stream(self, msgs, tools=None, **k):
        self.msgs.append(msgs)
        yield Chunk(text=f"【开心】好戏开场{'甲乙丙丁戊己庚辛'[len(self.msgs) % 8]}！", done=True)


def settle(b):
    t = time.time(); time.sleep(0.1)
    while (b.speaker.busy or not b._jobs.empty()) and time.time() - t < 8:
        time.sleep(0.05)
    time.sleep(0.1)


def main():
    spoken = []
    class UI:
        def subtitle(self, t, s): spoken.append(t)
        def speaking(self, on): pass
        def status(self, t): pass
        def user_text(self, t): pass
    cfg = load_config()
    cfg["banter"].update(director=True, director_until=time.time() + 600, chattiness=0.1, min_gap_seconds=60, off=["fell"])
    app_dir = pathlib.Path(tempfile.mkdtemp())
    llm = CountLLM()
    b = Brain(cfg, load_persona("ayin"), llm, None, FakeLink(), Speaker(NoTTS(), FakePlayer(), FakeLink(), UI()), app_dir, UI())
    b.line_pool = False
    assert b.chattiness == 1.0 and b.min_gap <= 6 and b.off == set(), (b.chattiness, b.min_gap, b.off)
    # 现在说一句：刚说完也照样说
    b._last_spoke = time.time()
    b.say_now()
    settle(b)
    assert spoken and "游戏实时状态" in llm.msgs[-1][-1]["content"], spoken
    files = list((app_dir / "台词记录").glob("*.txt"))
    assert files, "导演模式要记台词"
    rec = files[0].read_text(encoding="utf-8").strip().splitlines()
    assert rec and "\t快捷键\t好戏开场" in rec[-1], rec
    # 关掉导演模式：恢复设置里的值，也不再记
    cfg2 = load_config()
    cfg2["banter"].update(director=False, chattiness=0.3)
    b.reload(cfg2, b.persona)
    assert b.chattiness == 0.3 and not b.line_log
    print("test_director OK")


if __name__ == "__main__":
    main()
