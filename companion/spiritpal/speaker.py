"""把一句句文字变成语音并播放，同时把字幕发到游戏里和悬浮窗。
合成和播放分两个线程：播第 1 句时已经在合成第 2 句，减少停顿。"""
from __future__ import annotations

import logging
import queue
import re
import threading
import time

from .audio import StreamAudio

from .tts import clean_for_speech

log = logging.getLogger("spiritpal.speaker")


SPLIT_AT = re.compile(r"[，,、；;：:]")


def split_for_speed(text: str, min_len: int = 14, min_part: int = 5, first_min: int = 3,
                    grow: float = 1.5) -> list[str]:
    """长句在逗号处切成几段（合成慢的声音先念前半句，开口更快）。短句、没有逗号的不切。
    第一段可以很短（“听好了，”）；但后一段不能比前一段长太多（≤ 前一段 × grow + 1），
    不然前一段念完了后一段还没合成好，中间会断一下（实测“听好了，”后空了 1.6 秒）。"""
    if len(text) < min_len:
        return [text]
    cuts = [m.end() for m in SPLIT_AT.finditer(text) if m.end() < len(text)]
    pieces, start = [], 0
    for c in cuts + [len(text)]:
        pieces.append(text[start:c])
        start = c
    parts: list[str] = []
    for p in pieces:
        if not parts:
            parts.append(p)
            continue
        prev = parts[-1]
        too_short_prev = len(prev) < (first_min if len(parts) == 1 else min_part)
        if too_short_prev or len(p) < min_part:
            parts[-1] = prev + p
        else:
            parts.append(p)
    i = 1
    while i < len(parts):   # 后一段比前一段长太多：把前一段并进来（宁可晚一点开口，也别中间断）
        if len(parts[i]) > len(parts[i - 1]) * grow + 1:
            parts[i - 1:i + 1] = [parts[i - 1] + parts[i]]
            i = max(1, i - 1)
        else:
            i += 1
    return [p for p in parts if p.strip()]


class Speaker:
    def __init__(self, tts, player, link, ui=None):
        self.tts, self.player, self.link, self.ui = tts, player, link, ui
        self._text_q: queue.Queue = queue.Queue()
        self._audio_q: queue.Queue = queue.Queue(maxsize=3)
        self._gen = 0  # 打断时自增，旧任务作废
        self._busy = 0
        self._lock = threading.Lock()
        self.muted = False
        self.cache: dict = {}   # 提前合成好的短句（“让我瞅瞅”这类应声），说的时候不用等合成
        self._playing = None  # 正在播的那句 (text, emote)
        self._synthing = None  # 正在合成的那句
        self._play_t0 = 0.0
        self.hush = None  # 返回 True 时一个字都不说（过场动画）：已经在说的掐掉，排着的丢掉
        threading.Thread(target=self._hush_loop, daemon=True, name="hush").start()
        threading.Thread(target=self._synth_loop, daemon=True, name="tts").start()
        threading.Thread(target=self._play_loop, daemon=True, name="play").start()

    @property
    def busy(self) -> bool:
        return self._busy > 0 or not self._text_q.empty() or not self._audio_q.empty() or self.player.playing

    def say(self, text: str, emote: str | None = None):
        text = text.strip()
        if not text:
            return
        if getattr(self.tts, "split_long", False) and not getattr(self.tts, "streams", False):
            # 整句合成时才切：边合成边播时服务端自己按标点流水线，切开反而每段都要重新起步、中间会空一下
            parts = split_for_speed(text)
        else:
            parts = [text]
        with self._lock:   # 读 gen 和入队放在锁里：插队（say_urgent）同时进来的句子才不会被当成作废的
            for i, part in enumerate(parts):
                self._busy += 1
                self._text_q.put((self._gen, part, emote if i == 0 else None, time.time()))

    def precache(self, texts):
        """后台把几句常用短句先合成好（GPT-SoVITS 一句要一秒多，应声要马上出来）。
        要说的话优先：有句子在排队或正在合成时先等着（GPT-SoVITS 一次只合成一句，
        实测换声音后预合成 9 句占了十来秒，这期间新台词全在排队，听起来像 GPT-SoVITS 特别慢）。"""
        tts = self.tts

        def run():
            for t in texts:
                while self._synthing or not self._text_q.empty():
                    time.sleep(0.1)
                if self.tts is not tts:   # 又换声音了，这批作废
                    return
                spoken = clean_for_speech(t)
                key = (id(tts), spoken)
                if not spoken or key in self.cache:
                    continue
                try:
                    self.cache[key] = tts.synth(spoken)
                except Exception as e:  # noqa: BLE001
                    log.debug("预合成失败：%s", e)
                    return
        threading.Thread(target=run, daemon=True, name="tts-precache").start()
    def say_urgent(self, text: str, emote: str | None = None):
        """要紧的话插到最前面（残血喊喝药）：正在播的那句掐掉，插完再把没说完的接着说，不扔。
        问完 1 秒残血，回答说到一半整段被丢掉。"""
        text = text.strip()
        if not text:
            return
        with self._lock:
            # 正在念的那句：刚开口（不到 0.8 秒）就掐掉的，提醒完重念；已经念了一大半的不重念（整句念两遍很怪）
            pending = [self._playing] if self._playing and time.time() - self._play_t0 < 0.8 else []
            for q in (self._audio_q, None, self._text_q):   # 按原来的顺序：合成好的、正在合成的、还没合成的
                if q is None:
                    if self._synthing:
                        pending.append(self._synthing)
                    continue
                try:
                    while True:
                        item = q.get_nowait()
                        self._busy = max(0, self._busy - 1)
                        if item[0] == self._gen:
                            pending.append((item[1], item[2]))
                except queue.Empty:
                    pass
            self._playing = self._synthing = None
            self._gen += 1
            for t, e in [(text, emote), *pending]:   # 在锁里重新排队：别的线程这时说的句子只能排在后面
                self._busy += 1
                self._text_q.put((self._gen, t, e, time.time()))
        self.player.stop()

    def stop(self):
        """立刻闭嘴（按下说话键时打断自己）。"""
        if log.isEnabledFor(logging.DEBUG):
            import traceback
            n = self._text_q.qsize() + self._audio_q.qsize() + (1 if self._synthing else 0)
            log.debug("闭嘴：丢掉排队的 %d 句（%s）", n, " ← ".join(f.name for f in traceback.extract_stack(limit=5)[:-1][::-1]))
        self._gen += 1
        self._playing = self._synthing = None
        self.player.stop()
        for q in (self._text_q, self._audio_q):
            try:
                while True:
                    q.get_nowait()
                    with self._lock:
                        self._busy = max(0, self._busy - 1)
            except queue.Empty:
                pass
        self.link.talking(False)
        self.link.clear()
        if self.ui:
            self.ui.speaking(False)

    def _hushed(self) -> bool:
        try:
            return bool(self.hush and self.hush())
        except Exception:
            return False

    def _hush_loop(self):
        """说着说着进了过场动画：0.25 秒内闭嘴，字幕也撤掉。"""
        was = False
        while True:
            time.sleep(0.25)
            hushed = self._hushed()
            if hushed and self.busy:
                if not was:
                    log.info("进了过场动画，闭嘴")   # 只在刚进过场时记一次（实机 2 秒记了 7 次）
                self.stop()
            was = hushed

    def _synth_loop(self):
        while True:
            # 取出和标记“正在合成”要在同一把锁里，插队时才不会漏掉这句
            with self._lock:
                try:
                    gen, text, emote, t_in = self._text_q.get_nowait()
                except queue.Empty:
                    gen = None
                if gen is not None and gen != self._gen:   # 已作废（打断 / 插队时已重新排过）
                    log.debug("作废的句子不念：%s", text)
                    self._busy = max(0, self._busy - 1)
                    continue
                if gen is not None:
                    self._synthing = (text, emote)
            if gen is None:
                time.sleep(0.03)
                continue
            spoken = clean_for_speech(text)
            audio, rate = None, 24000
            t0 = time.time()
            if spoken and not self.muted:
                try:
                    hit = self.cache.get((id(self.tts), spoken))
                    if hit:
                        audio, rate = hit
                    elif getattr(self.tts, "streams", False) and hasattr(self.tts, "synth_stream"):
                        res = self.tts.synth_stream(spoken)   # 边合成边播：拿到开头就交给播放
                        audio, rate = (res, res.rate) if isinstance(res, StreamAudio) else res
                    else:
                        audio, rate = self.tts.synth(spoken)
                except Exception as e:
                    log.warning("语音合成失败：%s", e)
                try:   # 每句都打印用的是哪个声音（换声音后能一眼看出生效没有）
                    label = self.tts.voice_label() if hasattr(self.tts, "voice_label") else type(self.tts).__name__
                except Exception:  # noqa: BLE001
                    label = type(self.tts).__name__
                who = getattr(self, "who", "")
                # 排队：从决定说这句到开始合成等了多久（前面的句子、预合成占着）；合成：到能开口用了多久
                log.info("【%s%s%s】%s（排队 %.1f 秒，合成 %.1f 秒）", f"{who}｜" if who else "", label,
                         "，提前合成好的" if hit else "", spoken, t0 - t_in, time.time() - t0)
            while True:   # 放进待播队列和清掉“正在合成”要一起做，免得插队时这句两头都不在、被弄丢
                with self._lock:
                    try:
                        self._audio_q.put_nowait((gen, text, emote, audio, rate))
                        if gen == self._gen:
                            self._synthing = None
                        break
                    except queue.Full:
                        pass
                time.sleep(0.05)
            if isinstance(audio, StreamAudio):   # 这句收完再合成下一句（CPU 上两句一起合成谁都慢）
                while not audio.wait_done(0.1):
                    if gen != self._gen:
                        audio.cancel()
                        break

    def _play_loop(self):
        while True:
            gen, text, emote, audio, rate = self._audio_q.get()
            try:
                if gen != self._gen:
                    log.debug("作废的句子不念（已合成）：%s", text)
                    continue
                if self._hushed():
                    log.debug("过场动画里不说：%s", text)
                    continue
                n = len(audio) if audio is not None else 0
                if isinstance(audio, StreamAudio):   # 还没收完，按字数估个时长给字幕和嘴型
                    n, dur = 1, max(1.5, len(text) * 0.22)
                else:
                    dur = n / rate if n else max(1.8, len(text) * 0.2)
                self._playing, self._play_t0 = (text, emote), time.time()
                log.info("💬 %s", text)
                self.link.say(text, dur + 1.2)
                self.link.talking(True, dur + 1)
                if emote:
                    self.link.emote(emote)
                if self.ui:
                    self.ui.subtitle(text, dur + 1.5)
                    self.ui.speaking(True)
                if n:
                    self.player.play(audio, rate)
                else:
                    end = time.time() + dur
                    while time.time() < end and gen == self._gen:
                        time.sleep(0.05)
            finally:
                if gen == self._gen:
                    self._playing = None
                with self._lock:
                    self._busy = max(0, self._busy - 1)
                if self._audio_q.empty() and self._text_q.empty():
                    self.link.talking(False)
                    if self.ui:
                        self.ui.speaking(False)
