"""Kokoro 变调：声音更像卡通角色，时长不变（语速先放慢同样倍数）。"""
import sys, pathlib
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal.tts import pitch_shift


def test_pitch_shift():
    sr = 24000
    a = np.sin(np.arange(sr) * 2 * np.pi * 200 / sr).astype(np.float32)
    assert pitch_shift(a, 0) is a
    b = pitch_shift(a, 12)        # 高八度：长度减半，频率翻倍
    assert len(b) == sr // 2 and b.dtype == np.float32
    zc = np.sum(np.diff(np.sign(b)) != 0) / (len(b) / sr) / 2
    assert 380 < zc < 420, zc
    assert len(pitch_shift(a, 3)) == round(sr / 2 ** (3 / 12))


if __name__ == "__main__":
    test_pitch_shift()
    print("test_voice_pitch OK")
