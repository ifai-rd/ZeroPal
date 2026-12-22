"""GPT-SoVITS 声音包：读 voices.json（相对路径、缺文件、没填参考文本）、角色选了声音包就用它的权重和参考录音、
没选还是原来的克隆录音逻辑；设置页下拉框能选能存（没装 PySide6 就跳过那段）。"""
import importlib.util
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal import gsv_voices as gv  # noqa: E402
from spiritpal import tts as ttsmod  # noqa: E402


def make_pack(root: pathlib.Path) -> pathlib.Path:
    pack = root / "gsv" / "pack1"
    for sub, name in (("GPT_weights", "a.ckpt"), ("SoVITS_weights", "a.pth"), ("ref_audios", "a.wav"),
                      ("GPT_weights", "b.ckpt"), ("SoVITS_weights", "b.pth")):
        (pack / sub).mkdir(parents=True, exist_ok=True)
        (pack / sub / name).write_bytes(b"x")
    (pack / "voices.json").write_text(json.dumps({"voices": [
        {"id": "a", "name": "甲", "gpt_weights": "GPT_weights/a.ckpt", "sovits_weights": "SoVITS_weights/a.pth",
         "ref_audio": "ref_audios/a.wav", "ref_text": "那个，请不要这么夸我。", "ref_lang": "zh"},
        {"id": "b", "name": "麦花的", "gpt_weights": "GPT_weights/b.ckpt", "sovits_weights": "SoVITS_weights/b.pth",
         "ref_audio": "ref_audios/b.wav", "ref_text": "随便"},
        {"id": "c", "name": "大美女", "gpt_weights": "GPT_weights/a.ckpt", "sovits_weights": "SoVITS_weights/a.pth",
         "ref_audio": "ref_audios/a.wav", "ref_text": ""},
        {"id": "a", "name": "重复的", "gpt_weights": "x", "sovits_weights": "y", "ref_audio": "z", "ref_text": "w"},
    ]}, ensure_ascii=False), encoding="utf-8")
    (root / "gsv" / "broken").mkdir()
    (root / "gsv" / "broken" / "voices.json").write_text("{坏的")
    return pack


def test_load():
    root = pathlib.Path(tempfile.mkdtemp())
    pack = make_pack(root)
    vs = gv.load_voices(root / "gsv")
    assert [v["id"] for v in vs] == ["a", "b", "c"]          # 重复 id 只留第一个，坏文件跳过
    a = vs[0]
    assert a["gpt_weights"] == str((pack / "GPT_weights" / "a.ckpt").resolve()) and a["problem"] == ""
    assert a["pack"] == "pack1" and a["ref_lang"] == "zh"
    assert "参考录音" in vs[1]["problem"]                      # b.wav 不存在
    assert "ref_text" in vs[2]["problem"]                     # 参考文本没填
    assert gv.load_voices(root / "nope") == []
    assert gv.find_voice({"voices_dir": str(root / "gsv")}, "a")["name"] == "甲"
    assert gv.find_voice({"voices_dir": str(root / "gsv")}, "zzz") is None
    assert gv.voices_folder({}).parts[-2:] == ("my_voices", "gsv")
    # 直接写成列表 [ {...} ] 的 voices.json 也认（社区声音包常见写法）
    bare = root / "bare"
    (bare / "k").mkdir(parents=True)
    for n in ("k.ckpt", "k.pth", "ref.wav"):
        (bare / "k" / n).write_bytes(b"x")
    (bare / "k" / "voices.json").write_text(json.dumps([
        {"id": "k", "name": "K姐", "gpt_weights": "k.ckpt", "sovits_weights": "k.pth",
         "ref_audio": "ref.wav", "ref_text": "喜欢么？"}, "不是字典的跳过"], ensure_ascii=False), encoding="utf-8")
    kv = gv.load_voices(bare)
    assert [(v["id"], v["name"], v["problem"]) for v in kv] == [("k", "K姐", "")]
    return root


def make_tts(cfg, voice):
    calls = []
    orig = (ttsmod.GptSovitsTTS._ensure_server, ttsmod.GptSovitsTTS._set_weights)
    ttsmod.GptSovitsTTS._ensure_server = lambda self: calls.append("ensure")
    ttsmod.GptSovitsTTS._set_weights = lambda self, g, s: calls.append((g, s))
    try:
        return ttsmod.GptSovitsTTS(cfg, voice), calls
    finally:
        ttsmod.GptSovitsTTS._ensure_server, ttsmod.GptSovitsTTS._set_weights = orig


def test_tts_uses_pack(root):
    if importlib.util.find_spec("httpx") is None:
        print("SKIP 声音包合成参数（没装 httpx）")
        return
    cfg = {"voices_dir": str(root / "gsv"), "gpt_weights": "G.ckpt", "sovits_weights": "S.pth",
           "ref_audio_path": "global.wav", "prompt_text": "全局", "prompt_lang": "ja",
           "base_gpt_weights": "baseG", "base_sovits_weights": "baseS"}
    wav = root / "me.wav"
    wav.write_bytes(b"x")
    clone = {"clone_audio": str(wav), "clone_text": "我录的", "clone_consent": True}

    # 选了声音包：用它的权重、参考录音、参考文本和语言，优先于克隆录音
    t, calls = make_tts(cfg, {**clone, "gsv_voice": "a"})
    p = t._params("你好", False)
    assert p["ref_audio_path"].endswith("a.wav") and p["prompt_text"] == "那个，请不要这么夸我。" and p["prompt_lang"] == "zh"
    assert calls[-1][0].endswith("a.ckpt") and calls[-1][1].endswith("a.pth")

    # 没选声音包：原来的逻辑不变（克隆录音 + 底模；没有克隆录音就用全局）
    t, calls = make_tts(cfg, dict(clone))
    p = t._params("你好", False)
    assert p["prompt_text"] == "我录的" and p["prompt_lang"] == "ja" and calls[-1] == ("baseG", "baseS")
    t, calls = make_tts(cfg, {})
    assert t._params("x", False)["ref_audio_path"] == "global.wav" and calls[-1] == ("G.ckpt", "S.pth")

    # 选了不能用的声音：报错，让 build_tts 退回别的引擎
    for vid, word in (("c", "ref_text"), ("zzz", "找不到")):
        try:
            make_tts(cfg, {"gsv_voice": vid})
            raise AssertionError("应该报错")
        except RuntimeError as e:
            assert word in str(e), e


def test_settings(root):
    if importlib.util.find_spec("PySide6") is None:
        print("SKIP 设置页声音包（没装 PySide6）")
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from spiritpal import settings_ui as ui
    app = QApplication.instance() or QApplication([])  # noqa: F841
    w = ui.SettingsWindow()
    w._write_game = lambda: None
    w.store.save_persona_local = lambda *a, **k: None
    w._gsv_cfg = lambda: {"voices_dir": str(root / "gsv")}
    w.seg_tts.set_value("gptsovits")
    w._fill_gsv("b")
    w._voice_vis()
    assert w.cb_gsv.count() == 6 and w.cb_gsv.currentData() == "b"
    assert "⚠" in w.cb_gsv.currentText()                       # 不能用的标出原因
    assert w.row_clone.isHidden()                              # 选了声音包，克隆录音那行藏起来
    _, voice = w._voice_cfg()
    assert voice["gsv_voice"] == "b"
    w._collect_persona()                                       # 点“保存”时真的写进角色设置（实机：漏存，换声音不生效）
    assert w.plocal["voice"]["gsv_voice"] == "b"
    w.cb_gsv.setCurrentIndex(0)
    assert not w.row_clone.isHidden()
    assert w._voice_cfg()[1]["gsv_voice"] == ""
    w._fill_gsv("gone")                                        # 包被挪走：保留选择，标“找不到了”
    assert w.cb_gsv.currentData() == "gone" and "找不到" in w.cb_gsv.currentText()
    w.seg_tts.set_value("kokoro")
    w._voice_vis()
    assert w.row_gsv.isHidden() and w.row_clone.isHidden()
    w.close()


if __name__ == "__main__":
    r = test_load()
    test_tts_uses_pack(r)
    test_settings(r)
    print("test_gsv_voices OK")
