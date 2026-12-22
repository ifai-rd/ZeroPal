"""一直听：双击说话键开，再双击关。不用按着键，直接说话，停顿一下就当说完。

最怕的是把她自己的声音、游戏里的台词当成玩家在说话，然后自问自答，所以：
- 她说话时、说完后半秒内不收音；
- 音量门槛跟着环境噪音自动调（开音箱时门槛更高）；
- 太短的、只有“嗯啊哦”的、和她刚说过的话很像的，都丢掉；
- 5 分钟没人说话自动关。

Segmenter 只做切句，不碰声卡，方便测试。"""
from __future__ import annotations

import logging
import re
import threading
import time

import numpy as np

log = logging.getLogger("spiritpal.open_mic")

RATE = 16000
FRAME = 480          # 30ms 一帧
FILLER_RE = re.compile(r"^[嗯啊哦呃额唔哈嘿诶欸噢喔呀嘛呢吧哎\s，。！？、,.!?~…]*$")


class Segmenter:
    """按音量切句：连续 start_ms 有声音算开始，安静 end_ms 算说完。"""

    def __init__(self, min_level: float = 0.012, ratio: float = 3.0, start_ms: int = 150, end_ms: int = 900,
                 min_ms: int = 500, max_s: float = 15.0):
        self.min_level, self.ratio = float(min_level), float(ratio)
        self.start_frames = max(1, start_ms // 30)
        self.end_frames = max(1, end_ms // 30)
        self.min_frames = max(1, min_ms // 30)
        self.max_frames = int(max_s * 1000 // 30)
        self.noise = float(min_level) / ratio     # 环境噪音（慢慢跟）
        self._buf = np.zeros(0, dtype=np.float32)
        self.starts = 0            # 一共开始说过几次话（打断判断用）
        self.reset()

    def reset(self):
        self.frames: list[np.ndarray] = []
        self.loud_run = 0
        self.quiet_run = 0
        self.talking = False
        self._pre: list[np.ndarray] = []

    @property
    def threshold(self) -> float:
        return max(self.min_level, self.noise * self.ratio)

    def feed(self, audio: np.ndarray) -> list[np.ndarray]:
        """喂 16kHz 单声道，返回这次切出来的整句（可能 0 句）。"""
        out = []
        self._buf = np.concatenate([self._buf, audio.astype(np.float32)])
        while len(self._buf) >= FRAME:
            fr, self._buf = self._buf[:FRAME], self._buf[FRAME:]
            seg = self._frame(fr)
            if seg is not None:
                out.append(seg)
        return out

    def _frame(self, fr: np.ndarray):
        lv = float(np.sqrt(np.mean(fr * fr)))
        loud = lv >= self.threshold
        if not self.talking:
            # 没人说话时慢慢学环境噪音（游戏声、风扇）
            if not loud:
                self.noise += (lv - self.noise) * 0.02
            self._pre = (self._pre + [fr])[-self.start_frames - 3:]
            self.loud_run = self.loud_run + 1 if loud else 0
            if self.loud_run >= self.start_frames:
                self.talking = True
                self.starts += 1
                self.frames = list(self._pre)
                self.quiet_run = 0
            return None
        self.frames.append(fr)
        self.quiet_run = 0 if loud else self.quiet_run + 1
        if self.quiet_run >= self.end_frames or len(self.frames) >= self.max_frames:
            frames = self.frames[:len(self.frames) - min(self.quiet_run, len(self.frames))] or self.frames
            enough = len(frames) >= self.min_frames
            self.reset()
            if enough:
                return np.concatenate(frames)
        return None


def _similar(a: str, b: str) -> bool:
    a = re.sub(r"[^\w]", "", a)
    b = re.sub(r"[^\w]", "", b)
    if not a or not b:
        return False
    if a in b:
        return True
    # 两字组重合多：多半是她自己的声音被麦克风收进来了
    ga = {a[i:i + 2] for i in range(len(a) - 1)} or {a}
    gb = {b[i:i + 2] for i in range(len(b) - 1)} or {b}
    return len(ga & gb) / len(ga) >= 0.75


def keep_text(text: str, recent_said: list[str]) -> bool:
    """识别出来的话要不要交给她。"""
    t = (text or "").strip()
    if len(re.sub(r"[^\w]", "", t)) < 2 or FILLER_RE.match(t):
        return False
    return not any(_similar(t, s) for s in recent_said[-6:])


class OpenMic:
    """一直听。on_text(audio) 拿到一整句的音频；busy() 为真时（她在说话）不收音。"""

    def __init__(self, cfg: dict, on_audio, busy, device=None, on_change=None, on_barge=None):
        self.cfg = cfg or {}
        self.on_audio, self.busy, self.device = on_audio, busy, device
        self.on_change = on_change
        self.on_barge = on_barge   # 戴耳机时她说话你直接开口：打断她
        self.idle_off = float(self.cfg.get("idle_off_seconds", 300))
        self.tail = float(self.cfg.get("after_speak_mute", 0.5))
        self.on = False
        self._stream = None
        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._rate = RATE
        self.seg = self._new_seg()
        self.last_heard = 0.0
        self._busy_until = 0.0
        self.paused = False      # 按住说话时暂停
        out = self.cfg.get("output", "auto")
        self.mode = None
        self.apply_mode(out if out in self.MODES else "speaker")   # 没判断出来之前按音箱算，宁可慢半拍也别自问自答

    def _new_seg(self):
        c = self.cfg
        return Segmenter(min_level=float(c.get("min_level", 0.012)), ratio=float(c.get("noise_ratio", 3.0)),
                         end_ms=int(c.get("end_ms", 900)))

    def toggle(self) -> bool:
        (self.stop if self.on else self.start)()
        return self.on

    def start(self):
        if self.on:
            return
        import sounddevice as sd

        try:
            info = sd.query_devices(self.device, "input")
            self._rate = int(info["default_samplerate"]) or RATE
        except Exception:  # noqa: BLE001
            self._rate = RATE

        def cb(indata, frames, t, status):
            mono = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
            with self._lock:
                self._chunks.append(mono)

        self._stream = sd.InputStream(samplerate=self._rate, channels=1, dtype="float32", device=self.device, callback=cb)
        self._stream.start()
        self.on = True
        self.seg = self._new_seg()
        self.apply_mode(self.mode or "speaker")
        self.last_heard = time.time()
        threading.Thread(target=self._loop, daemon=True, name="open-mic").start()
        log.info("一直听：开")
        if self.on_change:
            self.on_change(True)

    def stop(self):
        if not self.on:
            return
        self.on = False
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:  # noqa: BLE001
                pass
        log.info("一直听：关")
        if self.on_change:
            self.on_change(False)

    def _take(self) -> np.ndarray:
        with self._lock:
            ch, self._chunks = self._chunks, []
        if not ch:
            return np.zeros(0, dtype=np.float32)
        from .audio import resample
        return resample(np.concatenate(ch), self._rate, RATE)

    def step(self, audio: np.ndarray, now: float | None = None):
        """处理一段音频（测试时直接调）。"""
        now = time.time() if now is None else now
        if self.busy() and not self.paused:
            self._listen_echo(audio)
            if self.mode == "headphones":
                # 耳机：她的声音进不了麦克风，你开口就是真在说话，直接打断她接着听
                was = self.seg.starts
                for utt in self.seg.feed(audio):
                    self.last_heard = now
                    self.on_audio(utt)
                if self.seg.starts > was and self.on_barge:
                    log.info("一直听：你开口了，打断她")
                    self.on_barge()
                return
        if not self.busy() and getattr(self, "_echo", None):
            self._vote_echo()
        if self.busy() or self.paused:
            self._busy_until = now + self.tail
            self.seg.reset()
            return
        if now < self._busy_until:
            self.seg.reset()
            return
        for utt in self.seg.feed(audio):
            self.last_heard = now
            self.on_audio(utt)
        if self.idle_off and now - self.last_heard > self.idle_off:
            log.info("一直听：%d 秒没人说话，自动关", int(self.idle_off))
            self.stop()

    # 音箱还是耳机：她说话时麦克风里听不听得到她。听得到 = 音箱，说完多等一会、门槛抬高；听不到 = 耳机，说完马上能接话
    MODES = {"speaker": {"tail": 0.8, "ratio": 4.0}, "headphones": {"tail": 0.25, "ratio": 2.5}}

    def _listen_echo(self, audio: np.ndarray):
        """她说话时记下麦克风电平 / 底噪。一段话说完再投一票（见 _vote_echo）。"""
        if self.cfg.get("output", "auto") != "auto" or not len(audio):
            return
        lv = float(np.sqrt(np.mean(audio * audio)))
        floor = max(self.seg.noise, 1e-4)
        self._echo = getattr(self, "_echo", [])
        self._echo.append(lv / floor)

    def _vote_echo(self):
        """她说完一段：这一段里麦克风听得到她吗。连续 3 段都听不到才算耳机，有一段听得到就回到音箱。
        按几秒的窗口判断，开着音箱 10 分钟跳了 17 次；跳成耳机时门槛低，把游戏声和她自己的声音当成你在说、打断她。
        判断不准一律按音箱：误判成音箱只是反应慢一点，误判成耳机会被自己的声音打断。"""
        echo, self._echo = getattr(self, "_echo", []), []
        if len(echo) < 15:   # 太短（一两个字）不算
            return
        loud = sum(1 for x in echo if x > 3.0) / len(echo)
        vote = "headphones" if loud < 0.03 else "speaker"
        self._votes = (getattr(self, "_votes", []) + [vote])[-3:]
        mode = "headphones" if self._votes == ["headphones"] * 3 else "speaker"
        log.debug("一直听：这段话麦克风里有她声音的比例 %.0f%%，投%s", 100 * loud, "耳机" if vote == "headphones" else "音箱")
        if mode != self.mode:
            self.apply_mode(mode)

    def apply_mode(self, mode: str):
        self.mode = mode
        m = self.MODES[mode]
        self.tail = float(self.cfg.get("after_speak_mute", m["tail"])) if "after_speak_mute" in self.cfg else m["tail"]
        self.seg.ratio = float(self.cfg.get("noise_ratio", m["ratio"])) if "noise_ratio" in self.cfg else m["ratio"]
        log.info("一直听：判断你在用%s（说完等 %.2f 秒再收音，门槛 ×%.1f）", "音箱" if mode == "speaker" else "耳机",
                 self.tail, self.seg.ratio)

    def _loop(self):
        while self.on:
            time.sleep(0.1)
            try:
                self.step(self._take())
            except Exception:  # noqa: BLE001
                log.exception("一直听出错")
