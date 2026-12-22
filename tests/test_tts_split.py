"""合成慢的声音（GPT-SoVITS CPU 版）长句在逗号处切开，先念前半句，开口更快（比显卡版慢一点）。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))
from spiritpal.speaker import split_for_speed  # noqa: E402
from spiritpal import tts as ttsmod  # noqa: E402


def main():
    assert split_for_speed("好的呀！") == ["好的呀！"]
    assert split_for_speed("嗯，好") == ["嗯，好"]
    assert split_for_speed("哼，本女王才不稀罕呢真的不稀罕")[0] != "哼，", "两个字太短，不单独念"
    long = "这个 Boss 先躲红光，再打背后，记住了吗？"
    parts = split_for_speed(long)
    assert len(parts) >= 2 and "".join(parts) == long, parts
    assert all(len(p) >= 5 for p in parts[1:]), parts
    for t in ["听好了，前面那个大家伙出招前会先抬手，看到就往右翻滚，别傻站着挨打。",
              "小跟班，本女王驾到，准你当上这江湖里最会藏拙的高手了！", "小跟班，这一刀还算像样，本女王给你记一功。"]:
        ps = split_for_speed(t)
        assert "".join(ps) == t
        for a, b in zip(ps, ps[1:]):   # 后一段不能比前一段长太多，不然中间会断一下
            assert len(b) <= len(a) * 1.5 + 1, ps
    assert split_for_speed("小跟班，这一刀还算像样，本女王给你记一功。")[0] == "小跟班，这一刀还算像样，"
    assert "".join(split_for_speed("小跟班，本女王驾到，准你当上这江湖里最会藏拙的高手了！")).startswith("小跟班，本女王驾到，")
    assert getattr(ttsmod.GptSovitsTTS, "split_long", False) is True
    assert not getattr(ttsmod.KokoroTTS, "split_long", False), "快的声音不切，免得断句不自然"
    print("PASS tts split")


if __name__ == "__main__":
    main()
