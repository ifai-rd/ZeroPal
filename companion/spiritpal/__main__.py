"""零伴 ZeroPal · 桌面陪伴程序入口。

python -m spiritpal            正常启动（悬浮立绘 + 托盘 + 按键说话）
python -m spiritpal --check    检查环境（大模型、麦克风、游戏目录）；没过退出码是 1，加 --json 给程序读
python -m spiritpal --prepare  提前下好语音识别和语音合成的模型（约 1.5GB）
python -m spiritpal --install-gsv D:\\   装 GPT-SoVITS（声音更像真人，自带一男一女）
python -m spiritpal --voices   试听 Kokoro 中文女声，挑一个喜欢的
python -m spiritpal --console  不开界面，在命令行里打字聊天（调试用）
python -m spiritpal --preview-skin 形象 输出.png   画形象三视图（做形象时自查）
python -m spiritpal --voxelize 模型.glb 输出.skin  3D 模型转像素风形象
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

from .config import APP_DIR, DEFAULT_PERSONA, load_config, load_persona, resolve_runtime_dir

log = logging.getLogger("spiritpal")


_CFG_PATH = None  # 命令行 --config 指定的配置文件（热更新时按它重读）


def setup_logging():
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if getattr(root, "_spiritpal_handlers", False):
        return   # 已经配过，别加第二遍（实测日志每行重复两次）
    root._spiritpal_handlers = True
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(fmt)
    root.addHandler(h)
    fh = logging.FileHandler(APP_DIR / "spiritpal.log", encoding="utf-8", mode="w")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    for noisy in ("httpx", "httpcore", "faster_whisper", "urllib3", "phonemizer", "jieba"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def check_items(cfg) -> list[dict]:
    """环境检查，每项 {id, ok, need, text, fix}。need=False 的没过也能用。"""
    from .llm import LLM

    out = []

    def add(id_, ok, text, fix="", need=True):
        out.append({"id": id_, "ok": bool(ok), "need": need, "text": text, "fix": "" if ok else fix})
    rt = resolve_runtime_dir(cfg["game"])
    if rt and rt.exists():
        add("game_mod", True, f"找到游戏 mod 通信目录：{rt}")
    else:
        add("game_mod", False, f"没找到游戏 mod 的 runtime 目录（{rt}）",
            "先运行 install_mod.bat；游戏不在 Steam 默认位置就在 config.local.toml 写 [game] game_dir")
    if not cfg["llm"].get("enabled", True):
        add("llm", True, "省显卡模式：不用大模型，念写好的台词")
    else:
        llm = LLM(cfg["llm"])
        err = llm.check()
        add("llm", not err, err or f"大模型可用：{llm.describe()}", "按提示装好 Ollama 和模型，或在设置页「灵智」里换别的")
    try:
        import sounddevice as sd
    except Exception as e:  # noqa: BLE001
        add("audio", False, f"音频组件异常：{e}", "重新运行 companion\\setup.bat")
    else:
        for kind, zh in (("input", "麦克风"), ("output", "扬声器")):
            try:
                add(kind, True, f"默认{zh}：{sd.query_devices(kind=kind)['name']}")
            except Exception as e:  # noqa: BLE001
                add(kind, False, f"没有可用的{zh}：{e}", f"插上{zh}，在 Windows 声音设置里设成默认" + ("；没有麦克风也能用，只是不能跟她说话" if kind == "input" else ""),
                    need=kind == "output")
    for mod, why, need in [("funasr", "语音识别 SenseVoice", True), ("faster_whisper", "语音识别 Whisper（备用，可选）", False),
                           ("kokoro", "Kokoro 语音", True), ("PySide6", "悬浮立绘", True), ("pynput", "按键", True),
                           ("ddgs", "联网搜攻略（可选）", False)]:
        try:
            __import__(mod)
            add(mod, True, f"{why}：{mod}")
        except Exception as e:  # noqa: BLE001  装了但坏了（比如缺 DLL）也算没装好
            add(mod, False, f"{why}：{mod} 用不了（{e.__class__.__name__}：{e}）", "重新运行 companion\\setup.bat", need)
    return out


def cmd_check(cfg, persona, as_json=False) -> int:
    items = check_items(cfg)
    ok = all(i["ok"] or not i["need"] for i in items)
    if as_json:
        import json

        print(json.dumps({"ok": ok, "persona": persona.name, "items": items}, ensure_ascii=False, indent=1))
        return 0 if ok else 1
    print(f"角色：{persona.name}（{persona.dir}）")
    for i in items:
        print(f"[{'✓' if i['ok'] else '✗' if i['need'] else '!'}] {i['text']}" + (f"\n     → {i['fix']}" if i["fix"] else ""))
    from .npu import summary

    print(f"[i] 英特尔 NPU：{summary(cfg.get('npu', {}) or {})}")
    print("\n一切正常，可以启动了！" if ok else "\n有问题的项按提示处理后再试。")
    return 0 if ok else 1


def cmd_prepare(cfg) -> int:
    """提前下好语音模型，第一次启动就不用等。"""
    from . import readiness
    from .stt import build_stt

    bad = 0
    if (cfg.get("tts", {}) or {}).get("engine", "kokoro") != "none":
        try:
            if readiness.kokoro_problem():
                readiness.install_kokoro(print)
            print("[✓] Kokoro 语音模型")
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"[✗] Kokoro 语音模型：{e}")
    try:
        print("正在准备语音识别模型，没下过的话约 1GB…")
        build_stt(cfg["stt"])
        print("[✓] 语音识别模型")
    except Exception as e:  # noqa: BLE001
        bad += 1
        print(f"[✗] 语音识别模型：{e}")
    return 1 if bad else 0


def cmd_install_voices(gsv_parent: str | None, voices_zip: str | None) -> int:
    """命令行版的“设置 → 声音 → 下载安装 / 导入声音包”。装好了就把声音引擎换过去。"""
    from . import readiness
    from .settings_store import SettingsStore

    store = SettingsStore()
    gsv = lambda: (store.get("tts", {}) or {}).get("gptsovits", {}) or {}  # noqa: E731
    try:
        if gsv_parent:
            d = readiness.find_gsv_dir(gsv()) or readiness.find_gsv_dir({}, [Path(gsv_parent)])
            if not d:
                if not gsv_parent.isascii():
                    raise RuntimeError("文件夹路径里有中文，GPT-SoVITS 会启动不了，换一个")
                d = readiness.install_gsv(Path(gsv_parent), print)
            store.set("tts.gptsovits.dir", d)
            store.save_app()
            print(f"[✓] GPT-SoVITS：{d}")
        if voices_zip:
            print(f"[✓] 声音包：放好 {readiness.import_voice_zip(Path(voices_zip))} 个文件")
    except (RuntimeError, OSError, ValueError) as e:
        print(f"[✗] {e}")
        return 1
    if readiness.gsv_problem(gsv()):
        print("还差：GPT-SoVITS（--install-gsv 文件夹）")
        return 2
    store.set("tts.engine", "gptsovits")
    store.save_app()
    print("[✓] 声音引擎已换成 GPT-SoVITS，陪伴程序开着的话几秒后自动换上")
    return 0


def cmd_voices(cfg, persona):
    from .audio import Player
    from .tts import KokoroTTS

    player = Player(cfg["tts"].get("output_device", ""))
    base = dict(persona.get("voice", default={}) or {})
    from .tts import kokoro_voices

    t = None
    for v in kokoro_voices():  # 只列真实存在的女声（编号不连续）
        try:
            t = t or KokoroTTS(cfg["tts"].get("kokoro", {}), {**base, "kokoro_voice": v})
            t.voice = v
            audio, rate = t.synth(f"大侠，我是{v[-3:]}号，今天也要努力别死哦！")
        except Exception as e:
            print(f"{v} 失败：{e}")
            continue
        print(f"正在播放 {v}  （Ctrl+C 停止）")
        player.play(audio, rate)
        time.sleep(0.3)


class App:
    def __init__(self, cfg, persona, ui_enabled=True):
        from .audio import Player, Recorder
        from .game_link import GameLink

        self.cfg, self.persona = cfg, persona
        self.link = GameLink(resolve_runtime_dir(cfg["game"]))
        if self.link.denied and os.environ.get("SPIRITPAL_FIXPERM") == "1":
            log.info("交给 start.bat 修好文件夹权限再重新启动")
            logging.shutdown()
            os._exit(75)
        if not self.link.ok and not self.link.denied:
            log.warning("没找到游戏 mod 通信目录，先以“只有桌面立绘”的模式运行。装好 mod 后重启本程序。")
        elif self.link.ok:
            log.info("游戏通信目录：%s", self.link.dir)
        self.recorder = Recorder(cfg["stt"].get("input_device", ""))
        self.player = Player(cfg["tts"].get("output_device", ""), float(cfg["tts"].get("volume", 1.0)))
        self.bus = None
        self.stt = self.brain = self.speaker = None
        self.ready = False
        self.failed = False
        self.loading = ""               # 启动到哪一步了（控制窗口显示）
        self.was_connected = False
        self.cfg_path = _CFG_PATH
        self.on_persona_changed = None  # 换角色时界面（立绘）跟着换
        self.apply_quick = None         # 快捷开关（头像字幕、声音、语速）生效
        self.open_mic = None            # 一直听（双击说话键）
        self.on_open_mic = None         # 界面：头像外圈呼吸光
        self._watch_next = 0.0
        self._watch_sig = None

    def load_models(self):
        """耗时加载放后台线程：Whisper、TTS、大模型预热。"""
        from .brain import Brain
        from .guides import GuideFinder
        from .llm import LLM
        from .speaker import Speaker
        from .stt import build_stt
        from .tts import build_tts

        ui = self.bus
        try:
            if ui: ui.status("加载语音识别…")
            try:
                self.stt = build_stt(self.cfg["stt"], extra_hint=self.persona.name)
            except Exception as e:
                log.error("语音识别加载失败（听不到你说话了）：%s", e)
            if ui: ui.status("加载语音合成…")
            tts = build_tts(self.cfg["tts"], self.persona.get("voice", default={}) or {})
            if hasattr(tts, "warmup"):  # GPT-SoVITS 冷启动第一句要二十多秒，后台先念一句
                threading.Thread(target=tts.warmup, daemon=True, name="tts-warmup").start()
            self.speaker = Speaker(tts, self.player, self.link, ui)
            self.speaker.who = self.persona.name   # 终端里每句话前面打印“谁｜用的哪个声音”
            if self.bus and getattr(self, "apply_quick", None):
                self.bus.call_soon(lambda: self.apply_quick(self.cfg))
            llm = LLM(self.cfg["llm"])
            llm_on = bool(self.cfg["llm"].get("enabled", True))
            err = llm.check() if llm_on else None
            if err:
                log.error(err + "（先念写好的台词顶着）")
                if ui: ui.status(err[:40])
            guides = GuideFinder(self.cfg["guides"], APP_DIR)
            self.brain = Brain(self.cfg, self.persona, llm, guides, self.link, self.speaker, APP_DIR, ui)
            self.speaker.precache([x for v in self.brain.ack_lines().values() for x in v])   # 应声提前合成好
            self.brain.on_setting = getattr(self, "on_setting", None)
            self.brain.settings_now = getattr(self, "settings_now", None)
            if self.cfg["banter"].get("report_card", True):
                self.brain.on_recap = self.make_report
            if llm_on and not err and not llm.remote:   # 远程接口不用预热（还白花一次调用）
                if ui: ui.status("预热大模型…")
                try:
                    llm.complete([{"role": "user", "content": "你好"}], max_tokens=1)
                except Exception:
                    pass
            elif not llm_on:
                log.info("省显卡模式：不用大模型")
            self.ready = True
            if ui: ui.status("")
            self.brain.memory.data["sessions"] = self.brain.memory.data.get("sessions", 0) + 1
            self.brain.memory.save()
            self.brain.game_event({"type": "session_start"})
            log.info("准备就绪！按住 [%s] 说话。", self.cfg["hotkeys"].get("push_to_talk"))
        except Exception:
            log.exception("初始化失败")
            self.failed = True
            if ui: ui.status("初始化失败，看 spiritpal.log")

    # ------------------------------------------------------------ 按键说话
    def ptt_down(self):
        if not self.ready:
            return
        if self.open_mic:
            self.open_mic.paused = True
        self.brain.interrupt()
        try:
            self.recorder.start()
        except Exception as e:
            log.error("麦克风打不开：%s", e)
            return
        if self.bus: self.bus.listening(True)
        self.link.emote("listen")   # 按键时别跳，转头看主角就好

    def ptt_up(self, short: bool = False):
        if not self.ready:
            return
        audio = self.recorder.stop()
        if self.open_mic:
            self.open_mic.paused = False
        if self.bus: self.bus.listening(False)
        if short:
            return   # 只点了一下（可能是在双击开“一直听”），不识别
        # 松开那一刻截图（说完话时的画面才是要问的），跟着这一句走，后台截、不耽误识别
        threading.Thread(target=self.brain.talk_key_up, daemon=True, name="talk-shot").start()
        threading.Thread(target=self._transcribe, args=(audio,), daemon=True).start()

    # ------------------------------------------------------------ 一直听（双击说话键）
    def toggle_open_mic(self):
        if not self.ready or not self.stt:
            return
        if self.open_mic is None:
            from .open_mic import OpenMic
            self.open_mic = OpenMic(self.cfg.get("open_mic", {}) or {}, self._heard,
                                    lambda: bool(self.speaker and self.speaker.busy),
                                    device=self.recorder.device, on_change=self._open_mic_changed,
                                    on_barge=self.brain.interrupt)
        try:
            on = self.open_mic.toggle()
        except Exception as e:  # noqa: BLE001
            log.error("一直听打不开麦克风：%s", e)
            return
        self.speaker.say("我听着呢，直接说就行。" if on else "好，不听了，要说话就按住键。", "happy")

    def _open_mic_changed(self, on: bool):
        if self.bus:
            self.bus.status("一直听：开（双击说话键关）" if on else "")
            if self.on_open_mic:
                self.bus.call_soon(lambda: self.on_open_mic(on))

    def _heard(self, audio):
        threading.Thread(target=self._transcribe, args=(audio, True), daemon=True).start()

    def _transcribe(self, audio, open_mic: bool = False):
        if not self.stt:
            return
        if self.bus and not open_mic: self.bus.status("识别中…")
        try:
            text = self.stt.transcribe(audio)
        except Exception as e:
            log.warning("识别失败：%s", e)
            text = ""
        if self.bus and not open_mic: self.bus.status("")
        if text and not re.search(r"\w", text):
            text = ""   # 只识别出标点（“。”“。。”）：当没听清
        if text and open_mic:
            from .open_mic import keep_text
            said = [m.get("content", "") for m in (self.brain.history or []) if m.get("role") == "assistant"]
            if not keep_text(text, said):
                log.info("一直听：丢掉“%s”（太短，或像是她自己说的）", text)
                return
        if text:
            emo = getattr(self.stt, "last_emotion", None)
            log.info("你：%s%s", text, f"（语气：{emo}）" if emo else "")
            self.brain.user_said(text, emotion=emo)
        elif self.bus and not open_mic:
            self.bus.status("没听清，再说一次？")

    def typed(self, text):
        if self.ready and text:
            log.info("你（打字）：%s", text)
            self.brain.user_said(text)

    # ------------------------------------------------------------ 游戏事件
    def pump(self):
        if not self.ready:
            return
        self._hot_reload()
        conn = self.link.connected()
        if conn and not self.was_connected:
            log.info("已连上游戏！")
            colors = self.persona.get("colors", default=None)
            self.link.set_persona(self.persona.name, colors)
        self.was_connected = conn
        self._session_watch(conn)
        for ev in self.link.poll_events():
            log.info("游戏事件：%s", ev)
            self.brain.game_event(ev)


    # 战报图：退出游戏时自动存一张，托盘菜单也能手动生成
    def make_report(self, line: str = ""):
        from .report_card import make_card
        n = self.persona.names
        summary = self.brain.session_summary() if self.brain else {}
        mem = self.brain.memory.data if self.brain else {}
        path = make_card(n["name"], n["call"], summary, mem, line or (self.brain.last_recap if self.brain else ""),
                         self.cfg["banter"].get("report_dir") or None)
        if self.bus:
            self.bus.status(f"战报图已保存到 {path.parent}")
        return path

    # 设置页保存后热更新：不用重启陪伴程序
    def _watch_files(self):
        key = self.cfg["persona"].get("name", DEFAULT_PERSONA)
        local = (self.cfg_path or APP_DIR / "config.toml").with_name("config.local.toml")
        pdir = APP_DIR / "personas" / key
        sig = []
        for f in (local, pdir / "persona.toml", pdir / "persona.local.toml"):
            try:
                sig.append(f.stat().st_mtime_ns)
            except OSError:
                sig.append(0)
        return tuple(sig)

    def _hot_reload(self):
        now = time.time()
        if now < self._watch_next:
            return
        self._watch_next = now + 2.0
        from .chat_reset import RECORDS_FLAG, take_flag
        if take_flag(APP_DIR) and self.brain:
            self.brain.clear_chat()   # 设置页点了“清空聊天记录”
        if take_flag(APP_DIR, RECORDS_FLAG) and self.brain:
            self.brain.clear_records()   # 设置页点了“清空游戏记录”
        sig = self._watch_files()
        if self._watch_sig is None:
            self._watch_sig = sig
            return
        if sig == self._watch_sig:
            return
        try:
            cfg = load_config(self.cfg_path)
            persona = load_persona(cfg["persona"].get("name", DEFAULT_PERSONA))
        except Exception as e:  # noqa: BLE001
            log.warning("设置改了，但读新设置失败（先用旧的）：%s", e)
            self._watch_sig = sig
            return
        old_cfg, old_p = self.cfg, self.persona
        self.cfg, self.persona = cfg, persona
        self._watch_sig = self._watch_files()
        self.brain.reload(cfg, persona)
        if self.speaker:
            self.speaker.who = persona.name
        if getattr(self, "apply_quick", None):
            self.apply_quick(cfg)
        if cfg.get("llm") != old_cfg.get("llm"):
            self._switch_brain(cfg)

        def voice_sig(c, p):   # 只调音量不用重新加载声音
            return {k: v for k, v in (c.get("tts") or {}).items() if k != "volume"}, p.get("voice", default={})
        if self.player and cfg.get("tts") != old_cfg.get("tts"):
            self.player.volume = float(cfg["tts"].get("volume", 1.0))
        voice_new, voice_old = voice_sig(cfg, persona), voice_sig(old_cfg, old_p)
        if voice_new != voice_old:
            self._voice_seq = seq = getattr(self, "_voice_seq", 0) + 1

            def rebuild():
                from .tts import KokoroTTS, build_tts
                try:
                    old = self.speaker.tts
                    want = persona.get("voice", default={}) or {}
                    if isinstance(old, KokoroTTS) and not getattr(old, "fallback_from", "") and voice_new[0] == voice_old[0]:
                        old.retune(want)
                    else:
                        self._say_status("正在换声音，换好之前先用原来的…")
                        new = build_tts(cfg["tts"], want)
                        if seq != self._voice_seq:   # 又改了一次，这个不用了
                            return
                        if getattr(new, "fallback_from", "") and old is not None:
                            self._say_status("新声音没启动成功，先用原来的。到设置页“声音”看看装好没有")
                            return
                        self.speaker.tts = new
                        if hasattr(old, "stop_server") and not hasattr(new, "stop_server"):
                            old.stop_server()   # 不用 GPT-SoVITS 了，把几 GB 内存还回去
                        self._say_status("声音换好了")
                    from .quick import set_speed_mul, speed_mul
                    set_speed_mul(self.speaker.tts, speed_mul(cfg))
                    if hasattr(self.speaker.tts, "warmup"):
                        threading.Thread(target=self.speaker.tts.warmup, daemon=True, name="tts-warmup").start()
                    self.speaker.precache([x for v in self.brain.ack_lines().values() for x in v])
                    log.info("声音已换好")
                except Exception as e:  # noqa: BLE001
                    log.error("换声音失败，先用原来的：%s", e)
            threading.Thread(target=rebuild, daemon=True).start()
        if self.link.connected():
            self.link.set_persona(persona.name, persona.get("colors", default=None))
        if persona.key != old_p.key or persona.get("avatar", default={}) != old_p.get("avatar", default={}):
            if self.on_persona_changed:
                self.on_persona_changed(persona)
        log.info("设置已更新：%s（%s）", persona.name, "换了角色" if persona.key != old_p.key else "同一个角色")
        if persona.key != old_p.key:
            self.brain.game_event({"type": "session_start"})

    def _say_status(self, text: str):
        log.info("%s", text)
        if getattr(self, "bus", None):
            self.bus.notice(text)

    def _switch_brain(self, cfg):
        """换大模型：先确认新的能用（NPU 要加载半分钟到两分钟），再换上；期间照常用原来的。"""
        from .llm import LLM

        def ident(m):
            return tuple(getattr(m, k, None) for k in ("provider", "base", "model"))
        old, new = self.brain.llm, LLM(cfg["llm"])
        self._brain_seq = seq = getattr(self, "_brain_seq", 0) + 1
        if old is None or ident(old) == ident(new):   # 只改了温度之类
            self.brain.llm = new
            return

        def run():
            self._say_status(f"正在换大模型（{new.model}），换好之前先用原来的…")
            why = new.check()
            if seq != self._brain_seq:
                return
            if why:
                self._say_status(f"大模型没换成，先用原来的：{why}")
                return
            self.brain.llm = new
            self._say_status(f"大模型换好了（{new.model}）")
            # 实测：从 Ollama 换到 NPU 后，旧模型还在显存里待满 30 分钟，省显存白换了
            if getattr(old, "unload", None):
                old.unload()
        threading.Thread(target=run, daemon=True, name="brain-switch").start()

    # 进出游戏：退出时小结、玩久了提醒休息
    def _session_watch(self, conn: bool):
        now = time.time()
        st = self.link.state() if conn else {}
        in_game = bool(conn and st.get("inGame"))
        if in_game and not getattr(self, "_in_game_since", None):
            self._in_game_since = now
            self._next_break = now + 60 * float(self.cfg["banter"].get("break_reminder_minutes", 120) or 0)
        if in_game:
            self._last_in_game = now
            brk = float(self.cfg["banter"].get("break_reminder_minutes", 120) or 0)
            if brk > 0 and now >= getattr(self, "_next_break", now + 1):
                self._next_break = now + 60 * brk
                self.brain.game_event({"type": "long_session", "minutes": int((now - self._in_game_since) / 60)})
        elif getattr(self, "_in_game_since", None) and now - getattr(self, "_last_in_game", now) > 20:
            # 连续 20 秒不在游戏里（退到桌面或关了游戏）才算结束，读图、切菜单不算
            played = (self._last_in_game - self._in_game_since) / 60
            self._in_game_since = None
            if played >= 10 and self.cfg["banter"].get("session_recap", True):
                self.brain.game_event({"type": "session_end", **self.brain.session_summary()})


def _open_report(path):
    """生成完打开图片所在文件夹，方便直接拖去发。"""
    import subprocess
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(path)])  # noqa: S603,S607
        else:
            subprocess.Popen(["xdg-open", str(path.parent)])  # noqa: S603,S607
    except OSError:
        pass


def run_gui(cfg, persona):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .hotkey import Hotkeys
    from .overlay import AvatarWindow, UiBus, make_tray

    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    app = App(cfg, persona)
    bus = UiBus()
    app.bus = bus
    app.player.on_level = bus.level

    win = AvatarWindow(persona, cfg["overlay"], bus, state_fn=lambda: app.link.state() if app.link and app.link.connected() else {}) if cfg["overlay"].get("enabled", True) else None
    if win:
        win.show()

    def persona_changed(p):
        if win:
            win.load_avatar(p.dir / ((p.get("avatar", default={}) or {}).get("file", "avatar.svg")))
    app.on_persona_changed = persona_changed

    # 快捷开关：右键头像 / 托盘 / 快捷键 / 设置页 共用，存在 config.local.toml
    from .quick import QuickSettings, quick_values, set_speed_mul, speed_mul
    from .settings_store import SettingsStore

    quick = QuickSettings(SettingsStore)
    app.apply_quick = lambda c: apply_quick(c)

    def apply_quick(c):
        q = quick_values(c)
        if win:
            win.show_subtitles = q["subtitles"]
            if win.isVisible() != q["avatar"]:
                win.setVisible(q["avatar"])
        if app.speaker:
            app.speaker.muted = not q["voice"]
            set_speed_mul(app.speaker.tts, speed_mul(c))

    def quick_set(key, value):
        try:
            msg = quick.set(key, value)
        except Exception as e:  # noqa: BLE001
            log.warning("快捷开关没改成：%s", e)
            return
        apply_quick(quick.store.cfg)   # 马上生效；话多少等 2 秒内的热更新带给大脑
        if win and win.isVisible():
            win.toast(msg)
        else:
            bus.status(msg)
        log.info("快捷开关：%s", msg)

    def on_setting(name, value, minutes):
        """她自己调了设置：存盘并同步界面；临时的到时间改回去。返回出错说明或 None。"""
        from .self_tune import SETTINGS
        where = SETTINGS[name][3]
        old = quick.tune_values().get(name)
        done = threading.Event()
        err = []

        def run():
            try:
                quick.set_path(where, value)
                apply_quick(quick.store.cfg)
            except Exception as e:  # noqa: BLE001
                err.append(str(e))
            done.set()
        bus.call_soon(run)
        done.wait(3)
        if minutes and not err and old is not None:
            t = threading.Timer(60 * minutes, lambda: bus.call_soon(lambda: (quick.set_path(where, old),
                                                                            apply_quick(quick.store.cfg))))
            t.daemon = True
            t.start()
        return err[0] if err else None

    def quick_toggle(key):
        quick_set(key, not quick.values()[key])

    def toggle_overlay():
        quick_toggle("avatar")

    def toggle_mute():
        quick_toggle("voice")

    def toggle_banter():
        if app.brain:
            app.brain.set_banter(not app.brain.banter_on)
            bus.status("主动吐槽：开" if app.brain.banter_on else "主动吐槽：关")

    def stop_talking():
        if app.brain:
            app.brain.interrupt()

    def look_now():
        if app.ready:
            app.brain.interrupt()
            app.brain.look()

    hk = cfg["hotkeys"]
    app.on_setting, app.settings_now = on_setting, quick.tune_values
    app.on_open_mic = (lambda on: setattr(win, "open_mic", on)) if win else None
    keys = Hotkeys(hk, app.ptt_down, app.ptt_up, on_double=(lambda: threading.Thread(
        target=app.toggle_open_mic, daemon=True).start()) if (cfg.get("open_mic") or {}).get("double_tap", True) else None,
        combos={})   # 只留说话键，组合快捷键全去掉（闭嘴、看一眼、吐槽开关这些在右键头像 / 托盘菜单里）
    keys.start()

    # 控制窗口是单独的程序：这样它能停掉、重启陪伴程序，自己还在
    from . import control

    def status_now():
        state = "failed" if app.failed else "ready" if app.ready else "starting"
        return {"state": state, "text": app.loading, "game": bool(app.link and app.link.connected())}

    bus.sig_status.connect(lambda t: setattr(app, "loading", "" if app.ready else t))
    qapp._control = control.serve(qapp, status_now, qapp.quit)

    from PySide6.QtWidgets import QMenu

    from .overlay import build_quick_menu

    def report():
        threading.Thread(target=lambda: _open_report(app.make_report()), daemon=True).start()

    extra = {
        "-1": None,
        "看一眼屏幕": look_now,
        "让她闭嘴": stop_talking,
        "主动吐槽 开/关": toggle_banter,
        "生成战报图": report,
        "-2": None,
        "设置和控制…": control.open_window,
        "退出": qapp.quit,
    }

    # 查不到攻略时：托盘弹一条“去 B 站搜”，点通知或菜单里那一项就打开搜索页
    last_link = {}

    def open_last_link():
        if last_link.get("url"):
            import webbrowser
            webbrowser.open(last_link["url"])

    def on_link(title, url):
        last_link.update(title=title, url=url)
        if tray is not None:
            tray.showMessage("攻略本里没查到", f"点这里去{title}")

    bus.sig_link.connect(on_link)

    def fill_menu(menu):
        ext = dict(extra)
        if last_link.get("url"):
            ext = {"-0": None, last_link["title"]: open_last_link, **ext}
        build_quick_menu(menu, quick.values(), lambda k, v: bus.call_soon(lambda: quick_set(k, v)), ext)

    avatar_menu = QMenu()

    def show_avatar_menu(pos):
        fill_menu(avatar_menu)
        avatar_menu.popup(pos)

    if win:
        win.attach_menu(show_avatar_menu)
    tray = None
    tray = make_tray(qapp, persona, {}, on_show=fill_menu)
    tray.messageClicked.connect(open_last_link)
    tray.activated.connect(lambda why: control.open_window() if why == tray.ActivationReason.DoubleClick else None)
    apply_quick(cfg)
    tray.showMessage("零伴 ZeroPal", f"{persona.name}正在醒来…按住 {hk.get('push_to_talk')} 跟她说话")

    def stop_voice_server():
        # 托盘“退出”也要关掉自己拉起的语音服务（不全靠 atexit）
        tts = getattr(app.speaker, "tts", None) if app.speaker else None
        if tts is not None and hasattr(tts, "stop_server"):
            tts.stop_server()
    qapp.aboutToQuit.connect(stop_voice_server)

    timer = QTimer()
    timer.timeout.connect(app.pump)
    timer.start(200)
    threading.Thread(target=app.load_models, daemon=True).start()
    sys.exit(qapp.exec())


def run_console(cfg, persona):
    app = App(cfg, persona)
    app.load_models()
    print(f"命令行模式：直接输入文字和{persona.name}聊天，输入 q 退出。")
    stop = threading.Event()

    def pump_loop():
        while not stop.is_set():
            app.pump()
            time.sleep(0.2)

    threading.Thread(target=pump_loop, daemon=True).start()
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line.lower() in ("q", "quit", "exit"):
            break
        app.typed(line)
    stop.set()


def apply_perf(perf: dict):
    """让陪伴程序给游戏让路：限制语音模型用的 CPU 线程数，进程优先级调低。
    必须在加载 PyTorch / 语音模型之前调用（线程数环境变量只在库初始化时读取）。"""
    import os

    threads = int(perf.get("cpu_threads", 4) or 0)
    if threads > 0:
        for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            os.environ.setdefault(var, str(threads))
        try:
            import torch  # noqa: F401  已装才设置；没装就跳过

            torch.set_num_threads(threads)
        except Exception:  # noqa: BLE001
            pass
    low = bool(perf.get("low_priority", True))
    if low:
        try:
            if sys.platform == "win32":
                import ctypes

                BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
                ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
            else:
                os.nice(5)
        except Exception:  # noqa: BLE001
            low = False
    logging.getLogger("spiritpal").info("性能：推理线程 %s，低优先级 %s", threads or "不限", low)


def cmd_skin_tools(args):
    """形象工具：给玩家或 AI 助手在不开游戏的情况下做形象、看效果。"""
    import numpy as np

    from . import skins

    if args.voxelize:
        src, out = args.voxelize
        s = skins.voxelize(Path(src))
        # 重新生成已有的形象时保留原来的名字（比如“小动物模型”），不要变成文件名
        if Path(out).exists():
            try:
                old = skins.parse(Path(out).read_text(encoding="utf-8", errors="ignore"))
                if old.name:
                    s.name = old.name
            except Exception:  # noqa: BLE001
                pass
        note = ""
        try:
            st = skins.export_hd(Path(src), Path(out).parent, Path(out).stem)
            s.hd = st["spm"]
            note = f"；高清版 {st['tris']} 个三角形（{'、'.join(st['files'])}，要和 .skin 放在同一个文件夹）"
        except skins.ImportErrorCN as e:
            note = f"；高清版没做成：{e}"
        Path(out).write_text(skins.dumps(s, f"由 {Path(src).name} 转换"), encoding="utf-8")
        print(f"转好了：{s.voxel_count} 个方块，{len(s.colors)} 种颜色 → {out}{note}")
        return
    src, out = args.preview_skin
    p = Path(src)
    if p.exists():
        s = skins.parse(p.read_text(encoding="utf-8"))
    else:
        s = skins.load(src, None)
    if not s or not (s.parts or s.voxels):
        print(f"读不出形象：{src}")
        sys.exit(1)
    img = np.hstack([skins.render(s, 360, az, wing_deg=w) for az, w in ((0, 0), (40, 25), (90, -25))])
    skins.save_png(img, Path(out))
    print(f"{s.name or p.stem}：{len(s.parts)} 个部件、{s.voxel_count} 个方块 → {out}（左：正面，中：斜侧，右：侧面；精灵面朝画面）")


def main():
    ap = argparse.ArgumentParser(prog="spiritpal")
    ap.add_argument("--config", type=Path)
    ap.add_argument("--check", action="store_true", help="检查环境，没过退出码是 1")
    ap.add_argument("--status", action="store_true", help="陪伴程序开没开、准备好没有、连上游戏没有；准备好了退出码是 0，否则 3")
    ap.add_argument("--stop", action="store_true", help="停掉正在运行的陪伴程序")
    ap.add_argument("--json", action="store_true", help="和 --check 一起用，输出 JSON")
    ap.add_argument("--prepare", action="store_true", help="提前下好语音识别和语音合成的模型（约 1.5GB）")
    ap.add_argument("--install-gsv", metavar="文件夹", help="把 GPT-SoVITS 装到这个文件夹里（下载约 8GB，要留 25GB）；里面已经有就直接用")
    ap.add_argument("--install-voices", metavar="声音包.zip", help="导入你自己的 GPT-SoVITS 声音包")
    ap.add_argument("--voices", action="store_true")
    ap.add_argument("--console", action="store_true")
    ap.add_argument("--preview-skin", nargs=2, metavar=("形象文件或名字", "输出.png"),
                    help="把一个形象画成正面/斜侧/侧面三张预览图（不用开游戏）")
    ap.add_argument("--voxelize", nargs=2, metavar=("3D模型", "输出.skin"),
                    help="把 3D 模型转成像素风形象文件")
    ap.add_argument("--npu-setup", nargs="?", const="all", metavar="tts,stt,guides,llm",
                    help="英特尔 NPU 加速：下载/转换要用的模型（默认全部）")
    for s in (sys.stdout, sys.stderr):   # 输出被重定向时中文 Windows 默认用 GBK，打印 ✓ 会直接报错
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8" if not s.isatty() else s.encoding, errors="replace")
    args = ap.parse_args()
    if args.preview_skin or args.voxelize:
        cmd_skin_tools(args)
        return
    if args.npu_setup:
        logging.basicConfig(level=logging.INFO, format="%(message)s")   # 不碰 spiritpal.log：陪伴程序可能正开着
        from .npu import cmd_setup

        sys.exit(cmd_setup(load_config(args.config), args.npu_setup))
    if args.status or args.stop:
        from .control import cmd_status, cmd_stop

        sys.exit(cmd_stop() if args.stop else cmd_status())
    if args.install_gsv or args.install_voices:
        sys.exit(cmd_install_voices(args.install_gsv, args.install_voices))
    if not (args.check or args.voices or args.prepare):
        # 实机：开了 7 个陪伴程序，一动就一起说一串。只留一个（日志也要在拿到锁之后再开，不然会把正在跑的那个的日志清空）
        from .singleton import acquire

        lock = APP_DIR / "spiritpal.lock"
        until = time.monotonic() + (20 if os.environ.pop("SPIRITPAL_RESTART", "") else 0)   # 控制窗口叫我重启：等旧的退干净
        while not (got := acquire(lock)) and time.monotonic() < until:
            time.sleep(0.2)
        if not got:
            print("零伴已经开着，不再开第二个，帮你打开控制窗口。")
            from .control import open_window

            open_window()
            return
    if args.check or args.voices or args.prepare:   # 只查一下：别把 spiritpal.log 清空，排错要看上次的日志
        logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    else:
        setup_logging()
    cfg = load_config(args.config)
    global _CFG_PATH
    _CFG_PATH = args.config
    persona = load_persona(cfg["persona"].get("name", DEFAULT_PERSONA))
    if (cfg.get("tts", {}) or {}).get("engine", "kokoro") == "kokoro" or (cfg.get("stt", {}) or {}).get("engine") == "whisper":
        from .config import ensure_hf_mirror
        from .tts import kokoro_local_dir

        if not kokoro_local_dir():  # 已经下载过就不用测网络
            ensure_hf_mirror()
    if not args.check:
        apply_perf(cfg.get("perf", {}) or {})
    if args.prepare:
        sys.exit(cmd_prepare(cfg))
    if args.check:
        sys.exit(cmd_check(cfg, persona, args.json))
    elif args.voices:
        cmd_voices(cfg, persona)
    elif args.console:
        run_console(cfg, persona)
    else:
        run_gui(cfg, persona)


if __name__ == "__main__":
    main()
