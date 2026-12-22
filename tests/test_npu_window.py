"""NPU 大模型的窗口有说明和日志（不记聊天内容）；设置页保存不抹掉别处加的设置。"""
import logging
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import llm as llm_mod  # noqa: E402
from spiritpal import npu, npu_llm  # noqa: E402
from spiritpal.settings_store import SettingsStore  # noqa: E402


def test_log_without_content():
    lines = []
    h = logging.Handler()
    h.emit = lambda r: lines.append(r.getMessage())
    npu_llm.log.addHandler(h)
    npu_llm.log.setLevel(logging.INFO)

    class Good:
        def generate(self, on_text, **kw):
            on_text("秘密")
            on_text("内容")

    class Bad:
        def generate(self, on_text, **kw):
            raise RuntimeError("坏了")

    got = []
    npu_llm.logged(Good(), got.append, messages=[{"content": "玩家的话"}])
    try:
        npu_llm.logged(Bad(), got.append)
        raise AssertionError("错误要继续往外抛")
    except RuntimeError:
        pass
    npu_llm.log.removeHandler(h)
    text = "\n".join(lines)
    assert got == ["秘密", "内容"] and "4 字" in text and "坏了" in text
    assert "秘密" not in text and "玩家的话" not in text
    assert "别关" in npu_llm.intro("qwen3-4b", 1800) and "30 分钟" in npu_llm.intro("qwen3-4b", 1800)


def test_launch_flags():
    """NPU 服务开自己的窗口、不丢输出；Ollama 照旧不弹窗口。"""
    import subprocess
    seen = []
    saved = subprocess.Popen, npu.ready
    fake = {"CREATE_NEW_CONSOLE": 0x10, "CREATE_NO_WINDOW": 0x08000000}
    old = {k: getattr(subprocess, k, None) for k in fake}
    subprocess.Popen, npu.ready = (lambda cmd, **kw: seen.append(kw)), (lambda *a: True)
    try:
        for k, v in fake.items():
            setattr(subprocess, k, v)
        for provider in ("npu", "ollama"):
            x = llm_mod.LLM({"provider": provider, "base_url": "http://127.0.0.1:9", "model": "m", "launch": "x"})
            x._launch_t = 0
            real, llm_wait = x.ensure_server, 0
            import time
            t0, tick = time.time, [0.0]
            time.time = lambda: (tick.__setitem__(0, tick[0] + 100), t0() + tick[0])[1]   # 不真等
            try:
                real(wait=llm_wait)
            finally:
                time.time = t0
    finally:
        subprocess.Popen, npu.ready = saved
        for k, v in old.items():
            if v is None:
                delattr(subprocess, k)
    assert len(seen) == 2, seen
    assert seen[0]["creationflags"] == 0x10 and "stdout" not in seen[0]
    assert seen[1]["creationflags"] == 0x08000000 and seen[1]["stdout"] == subprocess.DEVNULL


def test_save_keeps_outside_changes():
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "config.toml").write_text('[tts]\nengine = "kokoro"\n', encoding="utf-8")
    page = SettingsStore(d)                 # 设置页先打开
    (d / "config.local.toml").write_text('[tts.gptsovits]\nlaunch = "start.bat"\n', encoding="utf-8")
    page.set("tts.engine", "gptsovits")
    page.save_app()
    again = SettingsStore(d)
    assert again.get("tts.engine") == "gptsovits" and again.get("tts.gptsovits.launch") == "start.bat"


def test_notes_not_spoken():
    """模型编的【系统提示……】一个字都不念，前后正常的话照念。"""
    from spiritpal.brain import Brain

    b = Brain.__new__(Brain)
    b.llm = None
    said = []

    class Speaker:
        def __getattr__(self, name):
            return lambda *a, **k: said.append(a[0] if a else "")
    b.speaker = b.ui = Speaker()
    out = []

    def run(parts):
        state, got = {}, []
        for s in parts:
            try:
                b._say_limited(s, None, state)
            except Exception:  # noqa: BLE001  过了过滤、走到真正说话那步（这里没装声音）
                got.append(s)
        return got
    out = run(["【系统提示：检测到玩家正在询问游戏。", "请用角色口吻回答！", "】", "系统提示：不要出戏。", "仆人，起来。"])
    assert out == ["仆人，起来。"], out


def test_shutdown_and_skip_ready():
    import json
    import urllib.request
    from types import SimpleNamespace

    srv = npu_llm.serve(SimpleNamespace(name="m"), 0)
    import threading
    t = threading.Thread(target=srv.serve_forever)
    t.start()
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/v1/shutdown", data=b"", method="POST")
    r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5)
    assert json.loads(r.read())["ok"]
    t.join(5)
    assert not t.is_alive()

    d = pathlib.Path(tempfile.mkdtemp())
    old, npu.MODELS_DIR = npu.MODELS_DIR, d
    saved = npu.PREPARERS
    ran = []
    npu.PREPARERS = {k: (lambda cfg, k=k: ran.append(k)) for k in saved}
    try:
        m = d / npu.LLM_DIR
        m.mkdir(parents=True)
        (m / ".ok").write_text("{}")
        (m / "openvino_model.bin").write_bytes(b"0" * 1_100_000)
        assert npu.prepare(["llm", "guides"], say=lambda s: None) and ran == ["guides"], ran
    finally:
        npu.MODELS_DIR, npu.PREPARERS = old, saved


if __name__ == "__main__":
    test_log_without_content()
    test_launch_flags()
    test_save_keeps_outside_changes()
    test_notes_not_spoken()
    test_shutdown_and_skip_ready()
    print("test_npu_window OK")
