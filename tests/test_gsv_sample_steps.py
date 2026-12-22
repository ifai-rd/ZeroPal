"""GPT-SoVITS v3/v4 声音开口慢：要把 sample_steps 传给 api_v2，默认 8 步（服务默认 32 步，CPU 上太慢）。"""
import pathlib
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import tts as ttsmod  # noqa: E402


def params(cfg):
    t = object.__new__(ttsmod.GptSovitsTTS)
    t.cfg, t.ref, t.prompt, t.prompt_lang, t.speed = cfg, "ref.wav", "参考", "zh", 1.1
    return t._params("你好", True)


def main():
    assert params({})["sample_steps"] == 8, "没填时默认 8 步"
    assert params({"sample_steps": 4})["sample_steps"] == 4, "填了就按填的传"
    assert params({"sample_steps": "16"})["sample_steps"] == 16, "设置文件里写成字符串也要认"
    assert params({"sample_steps": "abc"})["sample_steps"] == 8, "乱填回到默认"
    assert params({"sample_steps": 0})["sample_steps"] == 1 and params({"sample_steps": 99})["sample_steps"] == 32, "限制在 1～32"
    p = params({})
    assert p["streaming_mode"] is True and p["text"] == "你好", "原来的参数不能丢"
    cfg = tomllib.loads((ROOT / "companion" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["tts"]["gptsovits"]["sample_steps"] == 8, "默认设置里要写上 sample_steps = 8"
    print("PASS gsv sample_steps")


if __name__ == "__main__":
    main()
