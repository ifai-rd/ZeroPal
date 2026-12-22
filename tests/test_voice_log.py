"""每句话在终端打印“谁｜用的哪个声音”（换了声音听不出区别，要能一眼看出生效没有）。"""
import logging
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))
from spiritpal import tts as ttsmod  # noqa: E402
from spiritpal.speaker import Speaker  # noqa: E402

import numpy as np  # noqa: E402


class FakePlayer:
    playing = False
    on_level = None
    volume = 1.0
    def stop(self): pass
    def play(self, a, r): return True


class Link:
    def connected(self): return True
    def __getattr__(self, name): return lambda *a, **k: None


class UI:
    def __getattr__(self, name): return lambda *a, **k: None


class Pack(ttsmod.TTS):
    label = "声音包“甲”（GPT-SoVITS）"
    def synth(self, text): return np.zeros(10, dtype=np.float32), 24000


records = []


class H(logging.Handler):
    def emit(self, r): records.append(r.getMessage())


logging.getLogger("spiritpal").addHandler(H())
logging.getLogger("spiritpal").setLevel(logging.INFO)
logging.getLogger().addHandler(H())
logging.getLogger().setLevel(logging.INFO)

sp = Speaker(Pack(), FakePlayer(), Link(), UI())
sp.who = "女王"
sp.say("大侠，又躺了？")
t = time.time()
while not any("又躺了" in m for m in records) and time.time() - t < 5:
    time.sleep(0.05)
line = next(m for m in records if "又躺了" in m)
assert line.startswith("【女王｜声音包“甲”（GPT-SoVITS）】"), line

# GPT-SoVITS 退回 Kokoro 时要说清楚
g = ttsmod.GptSovitsTTS.__new__(ttsmod.GptSovitsTTS)
g.label, g.voice = "声音包“麦花的”（GPT-SoVITS）", {"kokoro_voice": "zf_002"}
assert g.voice_label() == "声音包“麦花的”（GPT-SoVITS）"
g._kokoro = Pack()
g.cfg = {}
g._fallback("你好", "连不上")
assert "Kokoro zf_002" in g.voice_label() and "连不上" in g.voice_label()
assert ttsmod.NoTTS().voice_label() == "NoTTS"
print("test_voice_log OK")
