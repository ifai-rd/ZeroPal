"""换声音后预合成应声短语，不能挡住真正要说的话；每句日志带“排队 / 合成”秒数。"""
import logging
import pathlib
import sys
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal.speaker import Speaker  # noqa: E402


class FakePlayer:
    playing = False
    on_level = None
    def stop(self): pass
    def play(self, a, r): return True


class Link:
    def __getattr__(self, name): return lambda *a, **k: None


class SlowTTS:
    """一次只能合成一句（像 GPT-SoVITS 服务），每句 0.3 秒。"""
    def __init__(self):
        self.lock = threading.Lock()
        self.order = []
    def synth(self, text):
        with self.lock:
            self.order.append(text)
            time.sleep(0.3)
        import numpy as np
        return np.zeros(10, dtype=np.float32), 24000


def test_real_line_goes_first():
    tts = SlowTTS()
    sp = Speaker(tts, FakePlayer(), Link())
    sp.precache([f"应声{i}" for i in range(8)])
    time.sleep(0.1)              # 预合成已经开始第一句
    sp.say("前面有个拿大刀的家伙")
    t0 = time.time()
    while "前面有个拿大刀的家伙" not in tts.order and time.time() - t0 < 5:
        time.sleep(0.02)
    i = tts.order.index("前面有个拿大刀的家伙")
    assert i <= 1, tts.order     # 最多等正在合成的那一句应声，不用等 8 句全做完
    t0 = time.time()
    while len(tts.order) < 9 and time.time() - t0 < 5:
        time.sleep(0.05)
    assert len(tts.order) == 9, tts.order   # 说完后应声接着预合成


def test_precache_dropped_after_voice_change():
    tts = SlowTTS()
    sp = Speaker(tts, FakePlayer(), Link())
    sp.say("先说一句")
    sp.precache(["嗯", "我瞧瞧"])
    sp.tts = SlowTTS()            # 还没轮到预合成就换了声音：旧的这批不做了
    time.sleep(1.0)
    assert not {"嗯", "我瞧瞧"} & set(tts.order), tts.order


def test_log_has_timing():
    records = []

    class H(logging.Handler):
        def emit(self, r): records.append(r.getMessage())
    logging.getLogger("spiritpal").addHandler(H())
    logging.getLogger("spiritpal").setLevel(logging.INFO)
    sp = Speaker(SlowTTS(), FakePlayer(), Link())
    sp.who = "主人"
    sp.say("你好")
    t0 = time.time()
    while not any("你好" in m and "合成" in m for m in records) and time.time() - t0 < 3:
        time.sleep(0.05)
    line = next(m for m in records if m.startswith("【") and "你好" in m)
    assert "排队" in line and "合成 0.3" in line, line


if __name__ == "__main__":
    test_real_line_goes_first()
    test_precache_dropped_after_voice_change()
    test_log_has_timing()
    print("test_precache_yields OK")
