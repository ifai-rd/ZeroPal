"""一直听：双击说话键开关、按音量切句、她说话时不收音、丢掉太短的和她自己的回声、没人说话自动关。"""
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal.hotkey import Hotkeys  # noqa: E402
from spiritpal.open_mic import OpenMic, Segmenter, keep_text  # noqa: E402

RATE = 16000
rng = np.random.default_rng(1)


def noise(sec, lv=0.003):
    return (rng.standard_normal(int(RATE * sec)) * lv).astype(np.float32)


def voice(sec, lv=0.08):
    t = np.arange(int(RATE * sec)) / RATE
    return (np.sin(2 * np.pi * 220 * t) * lv * 1.4).astype(np.float32)


def test_segmenter_cuts_sentences():
    s = Segmenter()
    out = s.feed(np.concatenate([noise(2), voice(1.5), noise(1.2), voice(0.8), noise(1.2)]))
    assert len(out) == 2, len(out)
    assert 1.3 < len(out[0]) / RATE < 1.8, len(out[0]) / RATE


def test_segmenter_ignores_blips_and_learns_noise():
    s = Segmenter()
    assert s.feed(np.concatenate([noise(1), voice(0.1), noise(2)])) == []   # 咔哒一声不算
    loud_bg = Segmenter()
    loud_bg.feed(noise(6, lv=0.01))        # 开音箱、游戏声大：门槛自动抬高
    assert loud_bg.threshold > s.threshold
    assert loud_bg.feed(noise(3, lv=0.01)) == []


def test_keep_text():
    said = ["【开心】这个Boss黑光一定要闪开！", "别贪刀，留着药。"]
    assert not keep_text("嗯", said)
    assert not keep_text("啊啊", said)
    assert not keep_text("Boss黑光一定要闪开", said)       # 她自己的声音被收进来
    assert keep_text("这个Boss怎么打", said)
    assert keep_text("你看我血还够吗", said)


def test_open_mic_gating_and_idle():
    got, busy = [], {"v": False}
    m = OpenMic({"idle_off_seconds": 60}, got.append, lambda: busy["v"])
    m.on = True                           # 不开声卡，直接喂
    m.last_heard = 0
    busy["v"] = True                      # 她在说话：完全不收
    m.step(np.concatenate([voice(1.5), noise(1.2)]), now=1)
    busy["v"] = False
    m.step(np.concatenate([voice(1.5), noise(1.2)]), now=1.2)   # 刚说完半秒内也不收
    assert got == []
    m.step(np.concatenate([noise(0.5), voice(1.5), noise(1.2)]), now=2)
    assert len(got) == 1
    m.paused = True                       # 按住说话时让给按键
    m.step(np.concatenate([voice(1.5), noise(1.2)]), now=3)
    assert len(got) == 1
    m.paused = False
    m.stop = lambda: setattr(m, "on", False)
    m.step(noise(0.3), now=70)
    assert m.on is False                  # 一分钟没人说话自动关


def test_speaker_or_headphones_auto():
    busy = {"v": True}
    m = OpenMic({}, lambda a: None, lambda: busy["v"])
    assert m.mode == "speaker"                      # 没判断出来前按音箱算（保守）
    t = [0.0]

    def talk(chunk, n=30):                           # 她说一段话，说完停一下
        busy["v"] = True
        for _ in range(n):
            m.step(chunk(0.1), now=t[0]); t[0] += 0.1
        busy["v"] = False
        m.step(noise(0.1), now=t[0]); t[0] += 2

    talk(noise)
    talk(noise)
    assert m.mode == "speaker"                      # 两段听不到她还不够，不轻易换成耳机（10 分钟跳 17 次）
    talk(noise)
    assert m.mode == "headphones" and m.tail < 0.5  # 连着三段都听不到：戴耳机
    talk(voice)
    assert m.mode == "speaker" and m.tail >= 0.8 and m.seg.ratio > 3   # 有一段听得到她：马上回到音箱
    talk(noise)
    talk(noise)
    assert m.mode == "speaker"
    # 戴耳机：她说话时你开口，直接打断她，你的话照样收下
    barged, got = [], []
    hp = OpenMic({"output": "headphones"}, got.append, lambda: True, on_barge=lambda: barged.append(1))
    hp.step(np.concatenate([noise(0.5), voice(1.5), noise(1.2)]), now=1)
    assert barged == [1] and len(got) == 1
    fixed = OpenMic({"output": "headphones"}, lambda a: None, lambda: True)
    for i in range(60):
        fixed.step(voice(0.1), now=i * 0.1)
    assert fixed.mode == "headphones"               # 手动指定了就不自动改


def test_double_tap():
    ups, dbl = [], []
    hk = Hotkeys({"push_to_talk": "`"}, lambda: None, lambda short=False: ups.append(short), {},
                 on_double=lambda: dbl.append(1))
    hk._ptt_press(10.0)
    hk._ptt_release(10.1)
    hk._ptt_press(10.3)
    hk._ptt_release(10.4)
    assert dbl == [1] and ups == [True, True]
    hk._ptt_press(20.0)
    hk._ptt_release(21.5)                  # 正常按住说话
    assert ups[-1] is False and dbl == [1]
    hk._ptt_press(30.0)
    hk._ptt_release(30.1)
    hk._ptt_press(31.5)
    hk._ptt_release(31.6)                  # 隔太久，不算双击
    assert dbl == [1]
    # 没开双击时行为不变：每次都识别
    plain = []
    hk2 = Hotkeys({"push_to_talk": "`"}, lambda: None, lambda: plain.append(1), {})
    hk2._ptt_press(1.0)
    hk2._ptt_release(1.1)
    assert plain == [1]


if __name__ == "__main__":
    test_segmenter_cuts_sentences()
    test_segmenter_ignores_blips_and_learns_noise()
    test_keep_text()
    test_open_mic_gating_and_idle()
    test_speaker_or_headphones_auto()
    test_double_tap()
    print("test_open_mic OK")
