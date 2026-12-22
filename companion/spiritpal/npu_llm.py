"""大模型跑在英特尔 NPU 上：一个只给陪伴程序自己用的本机小服务，说 OpenAI 兼容的话。

为什么单开一个进程：NPU 第一次要编译模型（一两分钟，之后有缓存几秒），模型占几 GB 内存；
放在单独进程里，陪伴程序照常启动，用不了时主程序还能退回念台词。陪伴程序会自动拉起它（[llm] provider = "npu"）。

用法：python -m spiritpal.npu_llm [--port 8011] [--model 模型目录] [--device NPU]
只监听 127.0.0.1，不对外。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("spiritpal.npu_llm")

DEFAULT_PORT = 8011
# NPU 的大模型要事先定好“提示词最长多少、最少留多少给回答”。人设 + 游戏状态 + 攻略 + 12 轮对话，4096 够用
MAX_PROMPT_LEN = 4096
MIN_RESPONSE_LEN = 512

TOOL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)


def flatten_content(content) -> str:
    """OpenAI 格式的 content 可以是 [{"type": "text"}, {"type": "image_url"}]：只留文字（NPU 上这个模型看不了图）。"""
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return "" if content is None else str(content)


def to_history(messages: list[dict]) -> list[dict]:
    """转成聊天模板认的样子：工具调用的参数变回字典，图片去掉。"""
    out = []
    for m in messages:
        msg = {"role": m.get("role", "user"), "content": flatten_content(m.get("content"))}
        calls = []
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or tc
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except ValueError:
                    args = {"query": args}
            calls.append({"type": "function", "function": {"name": fn.get("name", ""), "arguments": args}})
        if calls:
            msg["tool_calls"] = calls
        if m.get("tool_call_id"):
            msg["tool_call_id"] = m["tool_call_id"]
        out.append(msg)
    return out


def split_tools(text: str) -> tuple[str, list[dict]]:
    """从模型输出里拆出 Qwen 格式的工具调用 <tool_call>{...}</tool_call>。"""
    calls = []
    for m in TOOL_RE.finditer(text):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        args = d.get("arguments", {})
        calls.append({"name": d.get("name", ""), "arguments": args if isinstance(args, dict) else {"query": str(args)}})
    return THINK_RE.sub("", TOOL_RE.sub("", text)).strip(), calls


class StreamFilter:
    """边生成边往外送字，但 <think>…</think> 和 <tool_call>…</tool_call> 里的内容扣下来不送（它们不是要念出来的话）。"""

    def __init__(self):
        self.buf = ""
        self.all = ""
        self.mode = "text"   # text / think / tool

    @staticmethod
    def _partial(buf: str, tags) -> int:
        """buf 末尾是不是某个标签的前半截（比如 "<tool"），是的话返回要留着的字数。"""
        keep = 0
        for tag in tags:
            for k in range(min(len(tag) - 1, len(buf)), 0, -1):
                if buf.endswith(tag[:k]):
                    keep = max(keep, k)
                    break
        return keep

    def feed(self, piece: str) -> str:
        self.all += piece
        self.buf += piece
        out = ""
        while True:
            if self.mode == "text":
                hits = [(self.buf.find(t), t) for t in ("<think>", "<tool_call>") if t in self.buf]
                if hits:
                    i, tag = min(hits)
                    out += self.buf[:i]
                    self.buf = self.buf[i + len(tag):]
                    self.mode = "think" if tag == "<think>" else "tool"
                    continue
                keep = self._partial(self.buf, ("<think>", "<tool_call>"))
                out += self.buf[: len(self.buf) - keep]
                self.buf = self.buf[len(self.buf) - keep:]
                return out
            if self.mode == "think":
                j = self.buf.find("</think>")
                if j >= 0:
                    self.buf = self.buf[j + len("</think>"):].lstrip()
                    self.mode = "text"
                    continue
                self.buf = self.buf[-(len("</think>") - 1):]
                return out
            return out   # tool：全部扣下，最后统一解析

    def finish(self) -> tuple[str, list[dict]]:
        """返回 (还没送出去的正文, 工具调用)。"""
        rest = self.buf if self.mode == "text" else ""
        return rest, split_tools(self.all)[1]


def setup_window(name: str) -> None:
    """Windows：给窗口起个看得懂的标题；关掉“快速编辑”（开着时点一下窗口，程序就会停住等你）。"""
    if os.name != "nt":
        return
    try:
        import ctypes

        k = ctypes.windll.kernel32
        k.SetConsoleTitleW(f"零伴 · NPU 大模型（{name}）")
        k.GetStdHandle.restype = ctypes.c_void_p
        h, mode = ctypes.c_void_p(k.GetStdHandle(-10)), ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x40) | 0x80)
    except Exception as e:  # noqa: BLE001  没有窗口也照常跑
        log.debug("设置窗口失败：%s", e)


def intro(name: str, idle: float) -> str:
    end = f"{int(idle // 60)} 分钟没用到会自己退出，要用时再自动打开。" if idle else ""
    return (f"这是零伴的大模型（{name}），在英特尔 NPU 上跑，她说的话都是这里想出来的。\n"
            f"可以最小化，别关：关了她就答不了话。退出零伴，这个窗口会跟着关。{end}\n"
            "下面是运行日志，只记时间和字数，不记你们聊了什么。\n")


def logged(engine, on_text, **kw) -> None:
    """生成一句，并在日志里记一行：多久开口、一共多久、多少字。不记内容。"""
    t, first, chars = time.time(), [0.0], [0]

    def hear(piece):
        first[0] = first[0] or time.time() - t
        chars[0] += len(piece)
        on_text(piece)

    log.info("收到一个问题，正在想…")
    try:
        engine.generate(on_text=hear, **kw)
    except Exception as e:
        log.warning("这句没答出来（%.1f 秒）：%s", time.time() - t, e)
        raise
    log.info("答完了：%.1f 秒开口，共 %.1f 秒，%d 字", first[0], time.time() - t, chars[0])


class Engine:
    """包一层 OpenVINO GenAI 的 LLMPipeline。NPU 一次只能跑一句，用锁排队。"""

    def __init__(self, model_dir: Path, device: str = "NPU"):
        from .npu import compile_props   # 先导入：它会关掉 OpenVINO 的使用统计

        import openvino_genai as og

        self.og = og
        self.name = model_dir.name
        props = compile_props()
        if device.startswith("NPU"):
            props.update(MAX_PROMPT_LEN=MAX_PROMPT_LEN, MIN_RESPONSE_LEN=MIN_RESPONSE_LEN)
        t = time.time()
        log.info("正在把 %s 加载到 %s，第一次要一两分钟，之后会快很多…", model_dir.name, device)
        done = threading.Event()

        def still():
            while not done.wait(10):
                log.info("还在加载…已经 %.0f 秒", time.time() - t)

        threading.Thread(target=still, daemon=True).start()
        try:
            self.pipe = og.LLMPipeline(str(model_dir), device, **props)
        finally:
            done.set()
        log.info("加载好了，用时 %.0f 秒", time.time() - t)
        self.lock = threading.Lock()
        self.last_used = time.time()

    def generate(self, messages: list[dict], tools: list | None, max_tokens: int, temperature: float,
                 think: bool, on_text) -> None:
        og = self.og
        hist = og.ChatHistory(to_history(messages))
        if tools:
            hist.set_tools(tools)
        hist.set_extra_context({"enable_thinking": bool(think)})
        cfg = og.GenerationConfig()
        cfg.max_new_tokens = int(max_tokens)
        if temperature and temperature > 0:
            cfg.do_sample = True
            cfg.temperature = float(temperature)
            cfg.top_p = 0.9
        else:
            cfg.do_sample = False

        def streamer(piece: str):
            on_text(piece)
            return og.StreamingStatus.RUNNING

        with self.lock:
            self.last_used = time.time()
            try:
                self.pipe.generate(hist, cfg, streamer)
            finally:
                self.last_used = time.time()


def watchdog(srv, engine, parent: int, idle: float, every: float = 10.0):
    """陪伴程序退出了、或者很久没人用（换回 Ollama 了），就自己退出，把几 GB 内存还回去。"""
    from .tts import _pid_alive

    while True:
        time.sleep(every)
        if parent and not _pid_alive(parent):
            log.info("陪伴程序已经退出，NPU 大模型服务跟着退出")
            break
        if idle and not engine.lock.locked() and time.time() - engine.last_used > idle:
            log.info("%d 分钟没人用，NPU 大模型服务先退出（要用时陪伴程序会再拉起）", int(idle // 60))
            break
    srv.shutdown()


def make_handler(engine):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # 不往控制台刷访问日志
            log.debug(fmt, *args)

        def _json(self, code: int, data: dict):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/").endswith("/models"):
                self._json(200, {"object": "list", "data": [{"id": engine.name, "object": "model", "owned_by": "local"}]})
            else:
                self._json(404, {"error": {"message": "not found"}})

        def do_POST(self):
            if self.path.rstrip("/").endswith("/shutdown"):
                log.info("换成别的大模型了，这个窗口现在关闭")
                self._json(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._json(404, {"error": {"message": "not found"}})
                return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
            except ValueError:
                self._json(400, {"error": {"message": "bad json"}})
                return
            kw = dict(messages=req.get("messages") or [], tools=req.get("tools"),
                      max_tokens=int(req.get("max_tokens") or 400), temperature=float(req.get("temperature", 0.8) or 0),
                      think=bool((req.get("chat_template_kwargs") or {}).get("enable_thinking", False)))
            if req.get("stream"):
                self._stream(kw)
            else:
                self._once(kw)

        def _once(self, kw):
            parts = []
            try:
                logged(engine, parts.append, **kw)
            except Exception as e:  # noqa: BLE001
                self._json(500, {"error": {"message": str(e)}})
                return
            text, calls = split_tools("".join(parts))
            msg = {"role": "assistant", "content": text}
            if calls:
                msg["tool_calls"] = [{"id": f"call_{i}", "type": "function",
                                      "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}}
                                     for i, c in enumerate(calls)]
            self._json(200, {"id": "chatcmpl-" + uuid.uuid4().hex[:12], "object": "chat.completion", "model": engine.name,
                             "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if calls else "stop"}]})

        def _stream(self, kw):
            q: queue.Queue = queue.Queue()
            filt = StreamFilter()

            def run():
                try:
                    logged(engine, lambda p: q.put(filt.feed(p)), **kw)
                except Exception:  # noqa: BLE001  原因 logged 已经记了
                    pass
                q.put(None)

            threading.Thread(target=run, daemon=True).start()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            cid = "chatcmpl-" + uuid.uuid4().hex[:12]

            def send(delta: dict, finish=None):
                d = {"id": cid, "object": "chat.completion.chunk", "model": engine.name,
                     "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                self.wfile.write(b"data: " + json.dumps(d, ensure_ascii=False).encode("utf-8") + b"\n\n")
                self.wfile.flush()

            try:
                while True:
                    piece = q.get()
                    if piece is None:
                        break
                    if piece:
                        send({"content": piece})
                rest, calls = filt.finish()
                if rest:
                    send({"content": rest})
                for i, c in enumerate(calls):
                    send({"tool_calls": [{"index": i, "id": f"call_{i}", "type": "function",
                                          "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}}]})
                send({}, "tool_calls" if calls else "stop")
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass   # 那边不听了（被打断），这句照样在后台生成完，不影响下一句
            self.close_connection = True

    return Handler


def serve(engine, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(engine))
    srv.daemon_threads = True
    return srv


def main(argv=None):
    from . import npu

    ap = argparse.ArgumentParser(description="大模型跑在英特尔 NPU 上（OpenAI 兼容接口，只给本机用）")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--model", type=Path, default=None)
    ap.add_argument("--device", default="NPU")
    ap.add_argument("--parent", type=int, default=0, help="陪伴程序的进程号：它退出了这个服务也退出")
    ap.add_argument("--idle", type=float, default=1800, help="多少秒没人用就退出（0 = 不退）")
    a = ap.parse_args(argv)
    model = a.model or npu.model_path(npu.LLM_DIR)
    setup_window(model.name)
    print(intro(model.name, a.idle), flush=True)
    screen = logging.StreamHandler(sys.stdout)
    screen.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(npu.APP_DIR / "npu_llm.log", encoding="utf-8", mode="w"), screen])
    if not (model / "openvino_model.xml").exists():
        log.error("没找到 NPU 大模型 %s：先双击 npu.bat 准备模型", model)
        return 1
    try:
        engine = Engine(model, a.device)
    except Exception:  # noqa: BLE001
        log.exception("NPU 大模型加载失败。可以在“零伴设置 → 灵智”改用本机（Ollama）。30 秒后关闭这个窗口")
        time.sleep(30)
        return 1
    srv = serve(engine, a.port)
    log.info("准备好了，可以跟她说话了（本机地址 http://127.0.0.1:%d/v1）", a.port)
    threading.Thread(target=watchdog, args=(srv, engine, a.parent, a.idle), daemon=True).start()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
