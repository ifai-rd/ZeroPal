"""自带的声音：参考录音齐全、长度合适、来源写清楚；没带权重就用底模；角色默认声音都存在；坏了不影响说话。"""
import json
import sys
import tomllib
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import gsv_voices as gv  # noqa: E402

VOICES = {v["id"]: v for v in gv.load_voices(ROOT / "companion/voices")}


def test_files():
    assert set(VOICES) == {"xiaoqing", "laoke"}
    spec = {v["id"]: v for v in json.loads((ROOT / "tools/voices/voices_design.json").read_text(encoding="utf-8"))["voices"]}
    readme = (ROOT / "companion/voices/README.md").read_text(encoding="utf-8")
    for vid, v in VOICES.items():
        assert v["problem"] == "" and not v["gpt_weights"] and not v["sovits_weights"]
        with wave.open(v["ref_audio"]) as w:
            sec = w.getnframes() / w.getframerate()
        assert 3 <= sec <= 10, f"{vid} 参考录音 {sec:.1f} 秒，GPT-SoVITS 要 3～10 秒"
        assert spec[vid]["text"] == v["ref_text"] and spec[vid]["design"], "描述和台词要留档，能重做"
        assert vid in readme


def test_personas():
    for f in (ROOT / "companion/personas").glob("*/persona.toml"):
        voice = tomllib.loads(f.read_text(encoding="utf-8")).get("voice", {})
        if voice.get("gsv_voice"):
            assert voice["gsv_voice"] in VOICES, f"{f.parent.name} 默认声音不存在"


def test_half_weights():
    v = {"ref_audio": VOICES["laoke"]["ref_audio"], "ref_text": "好"}
    assert gv.problem(v) == ""
    assert "SoVITS" in gv.problem({**v, "gpt_weights": __file__})   # 只写了一半：说清楚缺哪个


if __name__ == "__main__":
    test_files()
    test_personas()
    test_half_weights()
    print("ok")
