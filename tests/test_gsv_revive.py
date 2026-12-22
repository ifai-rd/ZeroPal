"""GPT-SoVITS 服务中途挂了：先用备用声音说，并自动重新拉起（实测：一直报“目标计算机积极拒绝”，她不出声）。"""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))
from spiritpal import tts as ttsmod  # noqa: E402


class DeadProc:
    returncode = 1

    def poll(self):
        return 1


class FakeKokoro:
    def synth(self, text):
        return ("kokoro", text)


def make(alive):
    t = ttsmod.GptSovitsTTS.__new__(ttsmod.GptSovitsTTS)
    t.cfg = {"launch": "start_api.bat", "url": "http://127.0.0.1:9880/tts"}
    t.quiet = ""
    t.proc = DeadProc()
    t._kokoro = FakeKokoro()
    t._weights = ("", "")
    t.url = t.cfg["url"]
    state = {"alive": alive, "launched": 0}
    t._alive = lambda: state["alive"]

    def ensure():
        state["launched"] += 1
        t.proc = None   # 假装拉起来了，但端口还没开
    t._ensure_server = ensure
    t._set_weights = lambda *a: None
    return t, state


def main():
    t, st = make(alive=False)
    out = t.synth("你好呀")
    assert out == ("kokoro", "你好呀"), "服务挂了要先用备用声音说"
    time.sleep(0.2)   # 后台拉起
    assert st["launched"] == 1, "自己拉起的服务挂了要重新拉起"
    t.synth("再说一句")
    assert st["launched"] == 1, "一分钟内不要反复重拉"
    t._revive_t = time.time() - 61
    t.synth("过了一分钟")
    time.sleep(0.2)
    assert st["launched"] == 2, "过一分钟可以再试"

    t2, st2 = make(alive=False)
    t2.cfg = {"url": t2.url}   # 没填 launch：别人开的服务，不拉，只用备用声音
    assert t2.synth("嗯") == ("kokoro", "嗯") and st2["launched"] == 0
    print("PASS gsv revive")


if __name__ == "__main__":
    main()
