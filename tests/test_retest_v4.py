"""第二轮实机复测：pythonw 下语音悄悄退回 Windows 自带的；Windows 语音第二次卡死；薇莉瑟的亮度滑条没反应。"""
import subprocess
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))


def test_no_console_streams():
    code = ("import sys; sys.stdout = sys.stderr = None; import spiritpal; "
            "assert sys.stdout is not None and sys.stderr is not None; print('x', file=sys.stderr)")
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT / "companion").returncode == 0


def test_sapi_new_engine_each_time():
    made = []

    class Engine:
        def __init__(self):
            made.append(self)
            self.runs = 0

        def getProperty(self, k):
            return [] if k == "voices" else 200

        def setProperty(self, *a):
            pass

        def save_to_file(self, text, path):
            import wave
            with wave.open(path, "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(b"\0\0" * 100)

        def runAndWait(self):
            self.runs += 1
            assert self.runs == 1, "同一个引擎跑第二次会卡死"

    pkg, eng = types.ModuleType("pyttsx3"), types.ModuleType("pyttsx3.engine")
    eng.Engine = Engine
    pkg.engine = eng
    sys.modules.update({"pyttsx3": pkg, "pyttsx3.engine": eng})
    from spiritpal.tts import SapiTTS
    t = SapiTTS({}, {})
    for _ in range(3):
        audio, sr = t.synth("你好")
        assert len(audio) == 100


def test_lit_brightness():
    from lupa import LuaRuntime
    L = LuaRuntime(unpack_returned_tuples=True)
    src = (ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts/uebuddy.lua").read_text(encoding="utf-8")
    fn = src[src.index("function M.tuneAlbedo"):src.index("function M.applyMatParams")]
    L.execute("M = {}\n" + fn)
    v = "Albedo_Controls@Skin=1.4,0.6,1,0;Other=1,1,1,0"
    assert L.eval("M.tuneAlbedo")(v, L.table_from({"BuddySaturation": 0.7})) == v
    out = L.eval("M.tuneAlbedo")(v, L.table_from({"BuddyBrightness": 0.5, "BuddyContrast": 1.5, "BuddySaturation": 0.7}))
    assert out == "Albedo_Controls@Skin=1.400,0.300,1.500,0;Other=1,1,1,0", out


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
