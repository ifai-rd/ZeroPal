"""用自己的录音当声音：整理录音、没同意不用、设置页能存。"""
import os, sys, pathlib, tempfile, importlib.util
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal.voice_clone import check, make_reference, read_wav
from spiritpal import tts as ttsmod


def _voice(sec, sr=32000, lead=1.0):
    t = np.arange(int(sec * sr)) / sr
    a = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    z = np.zeros(int(lead * sr), dtype=np.float32)
    return np.concatenate([z, a, z]), sr


def test_reference():
    d = pathlib.Path(tempfile.mkdtemp())
    a, sr = _voice(6)
    p, secs = make_reference(a, sr, d / "x.wav")
    assert 6 <= secs <= 6.4, secs              # 头尾静音剪掉了
    b, sr2 = read_wav(p)
    assert sr2 == sr and abs(len(b) / sr - secs) < 0.01
    a, sr = _voice(15)
    _, secs = make_reference(a, sr, d / "y.wav")
    assert secs <= 10, secs                    # 太长截到 10 秒以内
    # 两句话中间有 0.5 秒停顿（在 6 秒处）：要切在停顿上，不是硬切在 9.5 秒的半句话上
    s1, _ = _voice(6, lead=0)
    s2, _ = _voice(7, lead=0)
    gap = np.zeros(int(0.5 * sr), dtype=np.float32)
    _, secs = make_reference(np.concatenate([s1, gap, s2]), sr, d / "w.wav")
    assert 5.8 <= secs <= 6.5, secs
    a, sr = _voice(1.5)
    try:
        make_reference(a, sr, d / "z.wav")
        raise AssertionError("太短应该报错")
    except ValueError as e:
        assert "太短" in str(e)
    return p


def test_consent_required():
    p = test_reference()
    v = {"clone_audio": str(p), "clone_text": "大侠，又躺了？", "clone_consent": False}
    assert "同意" in check(v)
    try:
        ttsmod.GptSovitsTTS({"quiet_hours": ""}, v)
        raise AssertionError("没同意不该用")
    except RuntimeError as e:
        assert "同意" in str(e)
    v["clone_consent"] = True
    assert check(v) == ""
    t = ttsmod.GptSovitsTTS({"quiet_hours": "00:00-23:59"}, v)   # 安静时段：不连服务也能建
    assert t.ref.endswith(".wav") and t.prompt == "大侠，又躺了？"
    try:
        ttsmod.GptSovitsTTS({"quiet_hours": "", "url": "http://127.0.0.1:9/tts"}, v)
        raise AssertionError("服务没开又没填 launch，应该报错（好让程序退回 Kokoro）")
    except RuntimeError as e:
        assert "还没装" in str(e)
    assert "填上" in check({**v, "clone_text": " "})
    # 克隆时切回底模：会去调 set_gpt_weights / set_sovits_weights
    calls = []

    class C:
        def get(self, url, params=None, **k):
            calls.append((url, params))
            return type("R", (), {"raise_for_status": lambda s: None})()

        def post(self, *a, **k):
            raise RuntimeError("服务没开")
    import httpx
    real = httpx.Client
    real_alive = ttsmod.GptSovitsTTS._alive
    httpx.Client = lambda **k: C()
    ttsmod.GptSovitsTTS._alive = lambda self: True   # 假装服务开着（现在按端口判断）
    try:
        t = ttsmod.GptSovitsTTS({"base_gpt_weights": "g.ckpt", "base_sovits_weights": "s.pth", "quiet_hours": "",
                                 "gpt_weights": "role.ckpt", "sovits_weights": "role.pth"}, v)
        t.warmup()   # 服务没开也不报错
        sw = [(u.rsplit("/", 1)[1], p["weights_path"]) for u, p in calls if p]
        assert sw == [("set_gpt_weights", "g.ckpt"), ("set_sovits_weights", "s.pth")], sw   # 克隆：切底模
        calls.clear()
        cfg = {"ref_audio_path": "ref.wav", "prompt_text": "你好", "quiet_hours": "",
               "gpt_weights": "role.ckpt", "sovits_weights": "role.pth"}
        ttsmod.GptSovitsTTS(cfg, {})
        sw = [(u.rsplit("/", 1)[1], p["weights_path"]) for u, p in calls if p]
        assert sw == [("set_gpt_weights", "role.ckpt"), ("set_sovits_weights", "role.pth")], sw   # 角色：切角色权重
    finally:
        httpx.Client = real
        ttsmod.GptSovitsTTS._alive = real_alive


def test_quiet_hours():
    import time
    at = lambda h, m=0: time.struct_time((2026, 12, 11, h, m, 0, 0, 345, 0))  # noqa: E731
    q = ttsmod.in_quiet_hours
    assert q("00:00-08:00", at(3)) and not q("00:00-08:00", at(8)) and not q("00:00-08:00", at(23, 59))
    assert q("23:00-07:00", at(23, 30)) and q("23:00-07:00", at(6)) and not q("23:00-07:00", at(12))
    assert not q("", at(3))


def test_launch_and_stop():
    """服务没开：按 launch 拉起来，等它能用；关的时候只关自己拉起的。"""
    import socket, sys as _s
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = so.getsockname()[1]
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "ref.wav").write_bytes(b"")
    cfg = {"url": f"http://127.0.0.1:{port}/tts", "ref_audio_path": str(d / "ref.wav"), "prompt_text": "你好",
           "quiet_hours": "", "launch": f'"{_s.executable}" -m http.server {port} --bind 127.0.0.1', "launch_timeout": 20}
    t = ttsmod.GptSovitsTTS(cfg, {})
    assert t.proc is not None and t._alive()
    t.stop_server()
    import time
    for _ in range(20):
        if not t._alive():
            break
        time.sleep(0.25)
    assert not t._alive()


def test_adopt_orphan_from_last_run():
    """上次陪伴程序被强关、服务漏在后台：这次启动认出来接手，退出时一起关；用户自己开的（没记录）不动。"""
    import socket, sys as _s, time
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = so.getsockname()[1]
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "ref.wav").write_bytes(b"")
    old_pid_file = ttsmod.PID_FILE
    ttsmod.PID_FILE = d / "pid"
    try:
        cfg = {"url": f"http://127.0.0.1:{port}/tts", "ref_audio_path": str(d / "ref.wav"), "prompt_text": "你好",
               "quiet_hours": "", "launch": f'"{_s.executable}" -m http.server {port} --bind 127.0.0.1', "launch_timeout": 20}
        first = ttsmod.GptSovitsTTS(cfg, {})
        assert ttsmod.PID_FILE.exists()
        first.proc = None                       # 模拟：陪伴程序被强关，没来得及关服务
        second = ttsmod.GptSovitsTTS(cfg, {})
        assert second.proc is None and second._orphan > 0
        second.stop_server()
        for _ in range(20):
            if not second._alive():
                break
            time.sleep(0.25)
        assert not second._alive() and not ttsmod.PID_FILE.exists()
        # 没有记录的服务（用户自己开的）：不接手
        third = ttsmod.GptSovitsTTS.__new__(ttsmod.GptSovitsTTS)
        third.proc, third._orphan = None, 0
        third._adopt_orphan()
        assert third._orphan == 0
    finally:
        ttsmod.PID_FILE = old_pid_file


def test_settings_saves_clone():
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP 设置页录音（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from spiritpal import settings_ui as ui
    app = QApplication.instance() or QApplication([])
    w = ui.SettingsWindow()
    w._write_game = lambda: None
    w.store.save_persona_local = lambda *a, **k: None
    w.seg_tts.set_value("gptsovits")
    w._fill_gsv("")      # 选“我自己录的声音”（自带角色默认用自带的声音）
    w._voice_vis()
    assert not w.row_clone.isHidden()
    w.clone_audio = "/tmp/x.wav"
    w.f_clone_text.setText("你好呀")
    w.cb_consent.setChecked(True)
    _, voice = w._voice_cfg()
    assert voice["clone_audio"] == "/tmp/x.wav" and voice["clone_text"] == "你好呀" and voice["clone_consent"] is True
    w.close()


if __name__ == "__main__":
    test_adopt_orphan_from_last_run()
    test_consent_required()
    test_quiet_hours()
    test_launch_and_stop()
    test_settings_saves_clone()
    print("test_voice_clone OK")
