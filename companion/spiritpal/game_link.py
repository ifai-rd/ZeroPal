"""和游戏内 mod 通信（runtime/ 目录下的几个文本文件）。

state.json   游戏 → 程序：状态快照
events.jsonl 游戏 → 程序：事件流
inbox.txt    程序 → 游戏：指令（首行 #epoch）
ack.txt      游戏 → 程序：已处理到哪一行
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

log = logging.getLogger("spiritpal.game")

MAX_INBOX_LINES = 60


def _clean(s: str) -> str:
    return str(s).replace("\t", " ").replace("\r", " ").replace("\n", " ")


class GameLink:
    def __init__(self, runtime_dir: Path | None):
        self.dir = Path(runtime_dir) if runtime_dir else None
        self._lock = threading.Lock()
        self._events_pos = 0
        self._state: dict = {}
        self._state_mtime = 0.0
        self._epoch = ""
        self._lines = 0
        self.denied = False   # 找到了游戏文件夹但写不进去
        if self.ok:
            try:
                self._reset_inbox()
            except OSError as e:
                # 实机：AI 助手在沙盒里装的，文件夹被标成“低完整性”，从这里启动的程序就写不了游戏文件夹
                root = Path(__file__).resolve().parents[2]
                log.error("写不了游戏文件夹 %s（%s），她进不了游戏。多半是 AI 助手的沙盒改过这个文件夹的权限。"
                          '关掉陪伴程序，在命令提示符里运行：icacls "%s" /setintegritylevel "(OI)(CI)M"，再重新启动。提示“拒绝访问”就用管理员身份打开命令提示符', self.dir, e.strerror or e, root)
                self.dir, self.denied = None, True
                return
            # 从当前事件文件末尾开始读，不回放旧事件
            try:
                self._events_pos = (self.dir / "events.jsonl").stat().st_size
            except OSError:
                self._events_pos = 0

    @property
    def ok(self) -> bool:
        return self.dir is not None and self.dir.exists()

    # ------------------------------------------------------------ 读
    def state(self) -> dict:
        if not self.ok:
            return {}
        p = self.dir / "state.json"
        try:
            m = p.stat().st_mtime
        except OSError:
            return self._state
        if m != self._state_mtime:
            for _ in range(3):
                try:
                    self._state = json.loads(p.read_text(encoding="utf-8"))
                    self._state_mtime = m
                    break
                except (OSError, ValueError):
                    time.sleep(0.01)  # 游戏正在写，稍后再读
        return self._state

    def connected(self) -> bool:
        """游戏在运行并且 mod 在写状态（最近 5 秒内更新过）。"""
        if not self.ok:
            return False
        try:
            return time.time() - (self.dir / "state.json").stat().st_mtime < 5
        except OSError:
            return False

    def poll_events(self) -> list[dict]:
        if not self.ok:
            return []
        p = self.dir / "events.jsonl"
        try:
            size = p.stat().st_size
        except OSError:
            return []
        if size < self._events_pos:  # 游戏重启或文件被清空
            self._events_pos = 0
        if size == self._events_pos:
            return []
        out = []
        try:
            with open(p, "rb") as f:
                f.seek(self._events_pos)
                data = f.read()
        except OSError:
            return []
        # 只消费完整的行
        end = data.rfind(b"\n")
        if end < 0:
            return []
        self._events_pos += end + 1
        for line in data[: end + 1].splitlines():
            try:
                out.append(json.loads(line.decode("utf-8")))
            except ValueError:
                continue
        return out

    # ------------------------------------------------------------ 写
    def _reset_inbox(self):
        self._epoch = uuid.uuid4().hex[:8]
        self._lines = 0
        self._write_atomic(f"#epoch\t{self._epoch}\n")

    def _write_atomic(self, text: str):
        p = self.dir / "inbox.txt"
        tmp = self.dir / "inbox.tmp"
        tmp.write_text(text, encoding="utf-8", newline="\n")
        for i in range(20):  # Windows 上游戏可能正好在读，稍等重试
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                time.sleep(0.02)
        log.warning("重置 inbox 失败（文件被占用）")

    def _acked(self) -> int:
        try:
            ep, n = (self.dir / "ack.txt").read_text(encoding="utf-8").split("\t")
            return int(n) if ep == self._epoch else -1
        except (OSError, ValueError):
            return -1

    def send(self, *parts):
        if not self.ok:
            return
        line = "\t".join(_clean(p) for p in parts) + "\n"
        with self._lock:
            try:
                if self._lines >= MAX_INBOX_LINES and self._acked() == self._lines:
                    self._reset_inbox()
                with open(self.dir / "inbox.txt", "a", encoding="utf-8", newline="\n") as f:
                    f.write(line)
                self._lines += 1
            except OSError as e:
                log.warning("写入游戏指令失败: %s", e)

    # 便捷指令
    def say(self, text: str, seconds: float = 0):
        self.send("say", text, f"{seconds:.1f}")

    def talking(self, on: bool, seconds: float = 30):
        self.send("talk", "1" if on else "0", f"{seconds:.0f}")

    def emote(self, name: str):
        self.send("emote", name)

    def clear(self):
        self.send("clear")

    def set_persona(self, name: str, colors: dict | None):
        self.send("name", name)
        if colors:
            def c(k):
                v = colors.get(k)
                return ",".join(f"{x:.3f}" for x in v) if v else ""
            self.send("colors", c("body"), c("wing"), c("accent"))
