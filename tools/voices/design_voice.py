"""用一段文字描述“设计”出一个新声音，录成 GPT-SoVITS 能用的参考录音。自带的两个声音就是这样做的。

声音是 Qwen3-TTS VoiceDesign（Apache-2.0）按文字描述凭空合成的：没有用任何真人、演员或游戏角色的录音。
做自己的声音：复制一份 voices_design.json，改描述和台词，再运行（要 N 卡，约 6GB 显存，下载约 5GB）：

    python -m venv .venv-voice
    .venv-voice\\Scripts\\pip install torch --index-url https://download.pytorch.org/whl/cu128
    .venv-voice\\Scripts\\pip install qwen-tts soundfile
    .venv-voice\\Scripts\\python tools\\voices\\design_voice.py 我的描述.json 输出文件夹

每个声音出 takes 条，文件名是 id_种子.wav；同一个种子能重做出差不多的结果。挑一条好的，
和台词一起写进 companion\\my_voices\\gsv\\<名字>\\voices.json（照 companion\\voices 里的写）。
"""
import argparse
import json
from pathlib import Path

MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", nargs="?", default=str(Path(__file__).with_name("voices_design.json")))
    ap.add_argument("out", nargs="?", default="voice_takes")
    ap.add_argument("--model", default=MODEL, help="模型名，或已经下载好的文件夹")
    ap.add_argument("--only", default="", help="只做这几个 id，逗号隔开")
    a = ap.parse_args()

    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cuda = torch.cuda.is_available()
    model = Qwen3TTSModel.from_pretrained(a.model, device_map="cuda:0" if cuda else "cpu",
                                          dtype=torch.bfloat16 if cuda else torch.float32)
    only = {x for x in a.only.split(",") if x}
    for v in spec["voices"]:
        if only and v["id"] not in only:
            continue
        for seed in range(v.get("seed", 1), v.get("seed", 1) + v.get("takes", 1)):
            torch.manual_seed(seed)
            wavs, rate = model.generate_voice_design(text=v["text"], language="Chinese", instruct=v["design"])
            f = out / f"{v['id']}_{seed}.wav"
            sf.write(f, wavs[0], rate)
            print(f"{f}  {len(wavs[0]) / rate:.1f} 秒", flush=True)


if __name__ == "__main__":
    main()
