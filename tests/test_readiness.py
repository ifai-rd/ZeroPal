"""没装好的声音引擎和大模型不能选、不能存；装好了的检查得出来；声音包导入；换大模型先确认新的能用。"""
import importlib.util
import os
import pathlib
import sys
import tempfile
import time
import types
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import gsv_voices, readiness as rd  # noqa: E402


def tmp():
    return pathlib.Path(tempfile.mkdtemp())


def fake_gsv(d):
    (d / "runtime").mkdir(parents=True)
    (d / "GPT_SoVITS" / "pretrained_models").mkdir(parents=True)
    (d / "api_v2.py").write_text("")
    (d / "runtime" / "python.exe").write_text("")
    return d


def test_find_gsv():
    r = tmp()
    assert rd.find_gsv_dir({}, [r]) == ""
    inner = fake_gsv(r / "GPT-SoVITS-v2pro-20250604" / "GPT-SoVITS-v2pro-20250604")
    assert rd.find_gsv_dir({}, [r]) == str(inner), "解压多套一层也要认出来"
    assert rd.find_gsv_dir({"dir": str(inner)}, []) == str(inner)
    from spiritpal.tts import GptSovitsTTS
    t = GptSovitsTTS.__new__(GptSovitsTTS)
    t.cfg, t.url = {"dir": str(inner)}, "http://127.0.0.1:9880/tts"
    cmd, cwd, env = t._launch()
    assert cwd == str(inner) and cmd[-1] == "9880" and "api_v2.py" in cmd and env["CUDA_VISIBLE_DEVICES"] == "-1"
    t.cfg = {"launch": "my.bat"}
    assert t._launch()[0] == "my.bat"


def test_voice_zip():
    r = tmp()
    z = r / "ZeroPal-voices.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("x/pack1/voices.json", '{"voices": [{"id": "f", "name": "福", "gpt_weights": "a.ckpt", "sovits_weights": "a.pth", "ref_audio": "r.wav", "ref_text": "好"}]}')
        for n in ("a.ckpt", "a.pth", "r.wav", "run.exe"):
            f.writestr(f"x/pack1/{n}", "1")
        f.writestr("../evil.ckpt", "1")
    out = r / "voices"
    assert rd.import_voice_zip(z, out) == 4
    assert not (out / "pack1" / "run.exe").exists() and not (r / "evil.ckpt").exists()
    assert gsv_voices.load_voices(out)[0]["problem"] == ""


def test_builtin_listed():
    vs = {v["id"]: v for v in gsv_voices.all_voices({"voices_dir": str(tmp())})}
    assert set(vs) == {"xiaoqing", "laoke"}
    assert all(v["builtin"] and not v["problem"] and not v["gpt_weights"] for v in vs.values())


def test_download_resume():
    if importlib.util.find_spec("httpx") is None:
        return
    import hashlib
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    data = os.urandom(3 << 20)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            at = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            self.send_response(206 if at else 200)
            self.send_header("Content-Length", str(len(data) - at))
            self.end_headers()
            self.wfile.write(data[at:])
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
    f = tmp() / "a.7z"
    f.with_name("a.7z.part").write_bytes(data[:1000])
    rd.download(f"http://127.0.0.1:{s.server_port}/a", f, lambda t: None, hashlib.sha256(data).hexdigest())
    assert f.read_bytes() == data
    s.shutdown()


def test_brain_switch():
    """新大模型用不了时留着原来的，也不卸载它。"""
    import spiritpal.__main__ as m
    from spiritpal import llm as llm_mod
    saved = llm_mod.LLM
    unloaded = []

    class LLM:
        why = "没准备好"

        def __init__(self, cfg):
            self.provider, self.base, self.model = "npu", "x", cfg["model"]

        def check(self):
            return LLM.why

        def unload(self):
            unloaded.append(self.model)
    llm_mod.LLM = LLM
    try:
        app = m.App.__new__(m.App)
        app.bus = None
        old = LLM({"model": "old"})
        app.brain = types.SimpleNamespace(llm=old)
        app._switch_brain({"llm": {"model": "new"}})
        time.sleep(0.3)
        assert app.brain.llm is old and not unloaded
        LLM.why = None
        app._switch_brain({"llm": {"model": "new"}})
        time.sleep(0.3)
        assert app.brain.llm.model == "new" and unloaded == ["old"]
    finally:
        llm_mod.LLM = saved


def test_settings():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP 设置页（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from spiritpal import settings_ui as ui
    app = QApplication.instance() or QApplication([])  # noqa: F841
    w = ui.SettingsWindow()
    saved = []
    w._write_game = lambda: None
    w.store.save_persona_local = lambda *a, **k: None
    w.store.save_app = lambda: saved.append(1)
    w._check_ready = lambda: None
    bad = {"tts": {"kokoro": "", "gptsovits": "还没装", "sapi": "", "none": ""},
           "brain": {"local": "", "npu": "NPU 用的模型还没下载", "models": ["qwen3.5:4b"]}}
    w._ready_done(bad)
    assert not w.seg_tts.btns["gptsovits"].isEnabled() and "没装" in w.seg_tts.btns["gptsovits"].text()
    assert w.seg_tts.btns["kokoro"].isEnabled() and not w.get_gsv.isHidden() and w.get_kokoro.isHidden()
    assert not w.seg_where.btns["npu"].isEnabled() and w.seg_where.btns["local"].isEnabled()
    assert w.cb_model.currentData() == "qwen3.5:4b" and w.cb_pull.findData("qwen3.5:9b") >= 0 and w.cb_pull.findData("qwen3.5:4b") < 0
    assert w._blocker() == "", w._blocker()
    w.seg_tts.set_value("gptsovits")          # 就算绕过去选上了，也存不了
    w._save()
    assert not saved and "还没保存" in w.status.text()
    good = {"tts": dict.fromkeys(bad["tts"], ""), "brain": {**bad["brain"], "npu": ""}}
    w._ready_done(good)
    assert w.seg_tts.btns["gptsovits"].text() == "GPT-SoVITS（推荐）" and w.get_gsv.isHidden()
    w.gsv_usable = []
    w.cb_gsv.setCurrentIndex(0)
    assert "还没有录音" in w._blocker()
    w.seg_tts.set_value("kokoro")
    w.seg_where.set_value("remote")
    os.environ.pop("DEEPSEEK_API_KEY", None)
    assert "API Key" in w._blocker()
    w.seg_where.set_value("local")
    w._ready_done({**good, "brain": {"local": "", "npu": "", "models": ["别的:1b"]}})   # 在用的模型被删了
    assert "没下载" in w.cb_model.currentText() and w._model_name() == "qwen3.5:4b"
    assert w._blocker() == "", "没改过的不拦，免得别的设置也存不了"
    w.close()


if __name__ == "__main__":
    for f in (test_find_gsv, test_voice_zip, test_builtin_listed, test_download_resume, test_brain_switch, test_settings):
        f()
    print("test_readiness OK")
