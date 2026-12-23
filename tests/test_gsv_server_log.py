"""GPT-SoVITS 服务起不来时，原因要留在 gsv_server.log 里，报错要指过去；排错文档写的提示要和程序里的一样。"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import tts  # noqa: E402

if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp())
    tts.GSV_LOG, tts.PID_FILE = tmp / "gsv_server.log", tmp / "pid"
    t = tts.GptSovitsTTS.__new__(tts.GptSovitsTTS)
    t.cfg, t.url, t.proc = {"launch_timeout": 20}, "http://127.0.0.1:9/tts", None
    t._launch = lambda: ([sys.executable, "-c", "raise ModuleNotFoundError(\"No module named 'x'\")"], str(tmp), dict(os.environ))
    try:
        t._ensure_server()
        raise SystemExit("应该报错")
    except RuntimeError as e:
        assert "gsv_server.log" in str(e), e
    assert "No module named 'x'" in tts.GSV_LOG.read_text(encoding="utf-8")
    src = (ROOT / "companion/spiritpal/tts.py").read_text(encoding="utf-8")
    doc = (ROOT / "docs/排错.md").read_text(encoding="utf-8")
    for s in ("还没装 GPT-SoVITS", "服务没能启动起来", "服务退出了", "找不到声音包里的声音", "不能用：", "用不了（"):
        assert s in src and s in doc, s
    print("ok")
