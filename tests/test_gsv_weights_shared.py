"""GPT-SoVITS 服务只挂一套权重，设置页试听切走以后，陪伴程序下一句要自己切回来（实测：试听“麦花的”后
女王接着两句还是麦花的声音）。"""
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))
from spiritpal import tts as ttsmod  # noqa: E402

ttsmod.WEIGHTS_FILE = pathlib.Path(tempfile.mkdtemp()) / "w.txt"


class Resp:
    def raise_for_status(self):
        pass


class Client:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def get(self, url, params=None):
        if self.fail:
            raise RuntimeError("连不上")
        self.calls.append((url.rsplit("/", 1)[1], params["weights_path"]))
        return Resp()


def make(weights):
    t = ttsmod.GptSovitsTTS.__new__(ttsmod.GptSovitsTTS)
    t.cfg = {"url": "http://127.0.0.1:9880/tts"}
    t.client = Client()
    t._weights = weights
    return t


queen = make(("voice_a.ckpt", "voice_a.pth"))
trial = make(("maihuade.ckpt", "maihuade.pth"))

queen._set_weights(*queen._weights)            # 陪伴程序启动时切到甲
queen.client.calls.clear()
queen._ensure_weights()
assert queen.client.calls == []                # 没被动过：不重复切

trial._set_weights(*trial._weights)            # 设置页试听切到麦花的
queen._ensure_weights()                        # 女王下一句前发现被切走了，切回甲
assert queen.client.calls == [("set_gpt_weights", "voice_a.ckpt"), ("set_sovits_weights", "voice_a.pth")]
queen.client.calls.clear()
queen._ensure_weights()
assert queen.client.calls == []

none = make(("", ""))                          # 没配权重（用服务默认的）：不管
none._ensure_weights()
assert none.client.calls == []

bad = make(("x.ckpt", "x.pth"))                # 切换失败：记录作废，下次合成前再试
bad.client = Client(fail=True)
bad._set_weights(*bad._weights)
assert not ttsmod.WEIGHTS_FILE.exists()
queen._ensure_weights()
assert len(queen.client.calls) == 2
print("test_gsv_weights_shared OK")
