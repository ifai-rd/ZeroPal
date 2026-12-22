"""Kokoro 本地加载：找本机缓存快照、列出本机音色、清单里没有 zf_020。不需要真装 kokoro。"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "companion"))
from spiritpal import tts  # noqa: E402

assert "zf_020" not in tts.KOKORO_ZH_FEMALE
assert len(tts.KOKORO_ZH_FEMALE) == len(set(tts.KOKORO_ZH_FEMALE)) == 55
assert all(v.startswith("zf_") for v in tts.KOKORO_ZH_FEMALE)

with tempfile.TemporaryDirectory() as d:
    os.environ["HF_HOME"] = d
    os.environ["HOME"] = os.environ["USERPROFILE"] = d  # 不碰真实缓存
    assert tts.kokoro_local_dir() is None
    assert tts.kokoro_voices() == tts.KOKORO_ZH_FEMALE  # 没下载时用官方清单

    snap = Path(d) / "hub" / "models--hexgrad--Kokoro-82M-v1.1-zh" / "snapshots" / "abc"
    (snap / "voices").mkdir(parents=True)
    assert tts.kokoro_local_dir() is None  # 缺 config.json 和 .pth 不算
    (snap / "config.json").write_text("{}")
    (snap / "kokoro-v1_1-zh.pth").write_bytes(b"")
    for v in ("zf_001", "zf_003", "zm_020", "af_sol"):
        (snap / "voices" / f"{v}.pt").write_bytes(b"")
    assert tts.kokoro_local_dir() == snap
    assert tts.kokoro_voices() == ["zf_001", "zf_003", "zm_020"]  # 只列本机有的中文声音，女声在前

print("test_tts_local OK")
