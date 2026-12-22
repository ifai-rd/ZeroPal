"""本地语音识别：faster-whisper。"""
from __future__ import annotations

import logging

import re

import numpy as np

log = logging.getLogger("spiritpal.stt")

# 给 Whisper 的提示词：让它更容易认对游戏里的词
GAME_HINT = "影之刃零，魂，杀气，格挡，完美格挡，闪避，处决，杀招，绝技，Boss，攻略，阿萤。"


EMOTION_ZH = {"HAPPY": "开心", "ANGRY": "生气", "SAD": "难过", "FEARFUL": "害怕", "SURPRISED": "惊讶", "DISGUSTED": "嫌弃"}


class SenseVoiceSTT:
    """阿里 SenseVoice Small（FunASR）：中文短句又快又准，还能听出说话人的情绪。CPU 即可。"""

    def __init__(self, cfg: dict, extra_hint: str = ""):
        from funasr import AutoModel

        device = cfg.get("device", "cpu")
        if device in ("auto", "npu"):   # npu 的那份走 SenseVoiceNPU，到这里说明 NPU 用不了
            device = "cpu"
        log.info("加载 SenseVoice Small（%s）…首次会从 ModelScope 下载约 1GB", device)
        self.model = AutoModel(model=cfg.get("sensevoice_model", "iic/SenseVoiceSmall"),
                               vad_model="fsmn-vad", vad_kwargs={"max_single_segment_time": 30000},
                               device=device, disable_update=True)
        self.language = cfg.get("language", "zh") or "auto"
        self.last_emotion = None

    def transcribe(self, audio: np.ndarray) -> str:
        self.last_emotion = None
        if len(audio) < 16000 * 0.3:
            return ""
        res = self.model.generate(input=audio.astype(np.float32), cache={}, language=self.language,
                                  use_itn=True, batch_size_s=60, merge_vad=True)
        if not res:
            return ""
        raw = res[0].get("text", "")
        for tag, zh in EMOTION_ZH.items():
            if f"<|{tag}|>" in raw:
                self.last_emotion = zh
                break
        # 直接去掉 <|zh|><|HAPPY|><|Speech|> 这类标签，不用 rich_transcription_postprocess（它会塞表情符号）
        text = re.sub(r"<\|[^|]*\|>", "", raw).strip()
        return to_simplified(text)


class SenseVoiceNPU:
    """SenseVoice 跑在英特尔 NPU 上（OpenVINO GenAI 的 ASRPipeline），不占 CPU。和 CPU 版一样能听出情绪。
    NPU 只能编译固定长度的输入：模型固定成约 10 秒一段（npu.build_sensevoice_static），
    每句话补静音到正好一段，超过的切成几段分别识别再接起来。"""

    def __init__(self, cfg: dict, extra_hint: str = ""):
        from . import npu

        if not npu.ready(npu.SENSEVOICE_DIR):
            raise RuntimeError("还没准备 NPU 语音识别模型（双击 npu.bat，或设置页点“准备模型”）")
        if not npu.has_npu():
            raise RuntimeError("这台电脑没检测到 NPU")
        import openvino_genai as og

        log.info("加载 SenseVoice Small（NPU）…第一次要编译几十秒，之后秒开")
        path = npu.build_sensevoice_static()
        self.window = npu.sv_samples_for_frames(npu.sv_static_frames())
        self.pipe = og.ASRPipeline(str(path), "NPU", **npu.compile_props())
        self.language = cfg.get("language", "zh") or "auto"
        self.last_emotion = None
        self._run(np.zeros(16000, dtype=np.float32))   # 先跑一下：编译、检查能用

    def _run(self, piece: np.ndarray):
        buf = np.zeros(self.window, dtype=np.float32)
        buf[:len(piece)] = piece[:self.window]
        return self.pipe.generate(buf.tolist(), language=self.language, use_itn=True)

    def transcribe(self, audio: np.ndarray) -> str:
        self.last_emotion = None
        if len(audio) < 16000 * 0.3:
            return ""
        audio = audio.astype(np.float32)
        parts = []
        for i in range(0, len(audio), self.window):
            piece = audio[i:i + self.window]
            if i and len(piece) < 16000 * 0.3:
                break
            res = self._run(piece)
            texts = list(getattr(res, "texts", []) or [])
            if not texts:
                continue
            if not parts:
                meta = (getattr(res, "metadata", None) or [{}])[0] or {}
                emo = str(meta.get("emotion", "") or "").strip("<|>").upper()
                self.last_emotion = EMOTION_ZH.get(emo)
            parts.append(re.sub(r"<\|[^|]*\|>", "", texts[0]).strip())
        return to_simplified("".join(parts))


def build_stt(cfg: dict, extra_hint: str = ""):
    engine = cfg.get("engine", "sensevoice")
    order = [engine] + [e for e in ("sensevoice", "whisper") if e != engine]
    if engine == "sensevoice" and cfg.get("device") == "npu":
        order.insert(0, "sensevoice_npu")
    classes = {"sensevoice_npu": SenseVoiceNPU, "sensevoice": SenseVoiceSTT, "whisper": WhisperSTT}
    for name in order:
        try:
            return classes[name](cfg, extra_hint)
        except Exception as e:
            log.warning("语音识别 %s 加载失败：%s", "SenseVoice（NPU）" if name == "sensevoice_npu" else name, e)
    raise RuntimeError("没有可用的语音识别引擎")


class WhisperSTT:
    def __init__(self, cfg: dict, extra_hint: str = ""):
        from faster_whisper import WhisperModel

        device = cfg.get("device", "cpu")
        compute = cfg.get("compute_type", "int8")
        if device == "npu":
            device = "cpu"
        if device == "auto":
            try:
                import ctranslate2

                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                device = "cpu"
        if device == "cpu" and compute in ("float16", "int8_float16"):
            compute = "int8"
        model = cfg.get("whisper_model", cfg.get("model", "small"))
        log.info("加载 Whisper 模型 %s（%s/%s）…首次会自动下载", model, device, compute)
        self.model = WhisperModel(model, device=device, compute_type=compute)
        self.last_emotion = None
        self.language = cfg.get("language", "zh") or None
        self.hint = (GAME_HINT + extra_hint).strip()

    def transcribe(self, audio: np.ndarray) -> str:
        if len(audio) < 16000 * 0.3:  # 不到 0.3 秒，多半是误触
            return ""
        segments, _ = self.model.transcribe(
            audio, language=self.language, beam_size=3, vad_filter=True,
            initial_prompt=self.hint, condition_on_previous_text=False,
        )
        text = "".join(s.text for s in segments).strip()
        # Whisper 偶尔会把提示词原样吐出来
        if text and text in self.hint:
            return ""
        return to_simplified(text)


_T2S = None


def to_simplified(text: str) -> str:
    """Whisper 中文有时输出繁体，转成简体（装了 opencc 才转）。"""
    global _T2S
    if _T2S is None:
        try:
            from opencc import OpenCC

            _T2S = OpenCC("t2s")
        except Exception:
            _T2S = False
    return _T2S.convert(text) if _T2S else text
