"""大模型客户端：本机 Ollama、本机 OpenAI 兼容服务，或远程 AI 接口（DeepSeek、阿里云百炼等）。
支持流式输出和工具调用。"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Iterator

import httpx

from .netutil import client_kwargs

log = logging.getLogger("spiritpal.llm")


class LLMDown(RuntimeError):
    """本机大模型服务没开、也拉不起来。"""


class LowVRAM(RuntimeError):
    """显存太紧，这次先不问大模型（免得它分配失败崩掉、连带游戏一起崩）。"""


@dataclass
class Chunk:
    text: str = ""
    tool_calls: list = field(default_factory=list)  # [{"name":..., "arguments": {...}}]
    done: bool = False


# 远程 AI 接口预设。都是 OpenAI 兼容格式，只是地址、默认模型、关思考的写法不同。
# think_off：关掉“深度思考”要额外带的参数（不关的话首字要等好几秒，陪聊用不上）。
# vision：能不能看图。None = 按模型名猜（名字带 vl、vision 等的能看），也可以在 [llm] 里写 vision = true/false 强制指定。
REMOTE_PRESETS: dict[str, dict] = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-v4-flash",
        "models": ["deepseek-v4-flash", "deepseek-v4-pro"],
        "think_off": {"thinking": {"type": "disabled"}},
        "think_on": {"thinking": {"type": "enabled"}},
        "key_env": "DEEPSEEK_API_KEY",
        "key_url": "https://platform.deepseek.com/api_keys",
        "vision": None,
    },
    "dashscope": {
        "label": "阿里云百炼（通义千问）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "models": ["qwen-plus", "qwen-turbo", "qwen-max", "qwen-vl-plus"],
        "think_off": {"enable_thinking": False},
        "think_on": {"enable_thinking": True},
        "key_env": "DASHSCOPE_API_KEY",
        "key_url": "https://bailian.console.aliyun.com/?apiKey=1",
        "vision": None,
    },
    "custom": {
        "label": "其他（OpenAI 兼容）",
        "base_url": "",
        "model": "",
        "models": [],
        "think_off": {},
        "think_on": {},
        "key_env": "SPIRITPAL_API_KEY",
        "key_url": "",
        "vision": None,   # 按模型名猜
    },
}

# 模型名里带这些字样的，一般能看图
_VISION_NAME = re.compile(r"(?<![a-z])vl|vision|omni|gpt-4o|gpt-4\.1|gpt-5|qwen3\.5|gemini|claude|glm-4v|glm-4\.\dv", re.I)

LOCAL_PROVIDERS = ("ollama", "openai", "npu")
# npu：大模型跑在英特尔 NPU 上（省显存模式）。陪伴程序自己拉起一个本机小服务（spiritpal/npu_llm.py），说 OpenAI 兼容的话
NPU_PORT = 8011


def is_remote(provider: str) -> bool:
    return provider not in LOCAL_PROVIDERS


def resolve(cfg: dict) -> dict:
    """把 [llm] 配置换算成实际要连的地址、模型、密钥。

    本机：provider = "ollama" / "openai"，用 base_url、model。
    远程：provider = "deepseek" / "dashscope" / "custom"，用 remote_base_url、remote_model、api_key
    （留空就用预设）。本机和远程的模型分开记，来回切换不会互相覆盖。
    """
    provider = str(cfg.get("provider", "ollama") or "ollama").strip().lower()
    if provider == "npu":
        port = int(cfg.get("npu_port", NPU_PORT) or NPU_PORT)
        return {"provider": "npu", "remote": False, "base": f"http://127.0.0.1:{port}/v1",
                "model": "qwen3-4b", "api_key": "", "extra_off": {"chat_template_kwargs": {"enable_thinking": False}},
                "extra_on": {"chat_template_kwargs": {"enable_thinking": True}}, "vision": False, "label": "英特尔 NPU"}
    if not is_remote(provider):
        return {"provider": provider, "remote": False,
                "base": str(cfg.get("base_url", "http://127.0.0.1:11434")).rstrip("/"),
                "model": cfg.get("model", "qwen3:8b"),
                "api_key": str(cfg.get("api_key", "") or "").strip(),
                "extra_off": {}, "extra_on": {}, "vision": None, "label": provider}
    p = REMOTE_PRESETS.get(provider, REMOTE_PRESETS["custom"])
    key = str(cfg.get("api_key", "") or "").strip() or os.environ.get(p["key_env"], "").strip()
    vision = cfg.get("vision", "auto")
    if not isinstance(vision, bool):
        vision = p["vision"]
    return {"provider": provider, "remote": True,
            "base": (str(cfg.get("remote_base_url", "") or "").strip() or p["base_url"]).rstrip("/"),
            "model": str(cfg.get("remote_model", "") or "").strip() or p["model"],
            "api_key": key, "extra_off": p["think_off"], "extra_on": p["think_on"],
            "vision": vision, "label": p["label"], "key_url": p["key_url"]}


class LLM:
    def __init__(self, cfg: dict):
        r = resolve(cfg)
        self.remote = r["remote"]
        self.label = r["label"]
        self.key_url = r.get("key_url", "")
        # 远程接口在请求格式上和本机 OpenAI 兼容服务一样，走同一套代码
        self.provider = "openai" if self.remote else r["provider"]
        self.base = r["base"]
        self.model = r["model"]
        self.temperature = float(cfg.get("temperature", 0.8))
        # 模型在显存里留多久（Ollama）。留久了第一句不用等重新加载，但这段时间显卡被占着，
        # 电脑上还有别的程序要用显卡时别调太长
        self.keep_alive = str(cfg.get("keep_alive", "30m"))
        self.think = bool(cfg.get("think", False))
        self.api_key = r["api_key"]
        self.num_ctx = int(cfg.get("num_ctx", 8192))
        self._extra = r["extra_on"] if self.think else r["extra_off"]
        # 远程的连接超时放宽一点（国内连海外服务、或者网络抖动）
        # 本机 Ollama 不走系统代理（实机：开了系统代理后本机请求被转给代理，回 502）
        self.client = httpx.Client(timeout=httpx.Timeout(120, connect=10 if self.remote else 5), **client_kwargs(self.base))
        self.tools_supported = True
        self._vision: bool | None = r["vision"]
        if self.remote and self._vision is None:
            self._vision = bool(_VISION_NAME.search(self.model or ""))

        # 显存保护（只对本地 Ollama）：剩余显存低于这两个数（MB）时，不带截图 / 先不问。0 = 关
        self.vram_image_min = int(cfg.get("vram_image_min_mb", 1500))
        self.vram_min = int(cfg.get("vram_min_mb", 600))
        self.vram_free = None   # 测试时可以换成假函数
        # 本机 Ollama 没开时自动拉起（auto_launch = false 关掉；launch 可填 Ollama 的路径）
        self.auto_launch = bool(cfg.get("auto_launch", True))
        self.launch = str(cfg.get("launch", "") or "")
        self._launch_t = 0.0

    def _vram_guard(self, messages: list[dict]) -> list[dict]:
        if not self._local():
            return messages
        if not (self.vram_image_min or self.vram_min):
            return messages
        if self.vram_free is None:
            from .vram import free_mb
            self.vram_free = free_mb
        free = self.vram_free()
        if free is None:
            return messages
        if self.vram_min and free < self.vram_min:
            log.warning("显存只剩 %d MB，这句先不问大模型（免得显存不够崩掉，连带游戏一起崩）", free)
            raise LowVRAM(f"显存只剩 {free} MB")
        if self.vram_image_min and free < self.vram_image_min and any(m.get("images") for m in messages):
            log.info("显存只剩 %d MB，这次不带截图（看图要多占显存）", free)
            out = []
            for m in messages:
                if m.get("images"):
                    m = {k: v for k, v in m.items() if k != "images"}
                    m["content"] = str(m.get("content", "")) + "\n（这次没看画面：显卡太忙了。别假装看到了画面，只按文字回答。）"
                out.append(m)
            return out
        return messages

    def _local(self) -> bool:
        return self.provider == "ollama" and self.base.split("//")[-1].startswith(("127.0.0.1", "localhost"))

    def _autostart(self) -> bool:
        """本机服务没开时要不要自己拉起：本机 Ollama，或者 NPU 大模型服务。"""
        return self._local() or self.provider == "npu"

    def _launch_cmd(self) -> list[str] | None:
        """怎么拉起本机的 Ollama：[llm] launch 填了就用它；Windows 上找默认安装位置；再不行用 ollama serve。"""
        import os
        import shutil
        from pathlib import Path

        if self.provider == "npu":
            import sys

            from .npu_llm import DEFAULT_PORT

            port = (self.base.rsplit(":", 1)[-1].split("/")[0]) or str(DEFAULT_PORT)
            exe = Path(sys.executable)
            if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
                exe = exe.with_name("python.exe")   # pythonw 没有窗口，日志没地方显示
            return [str(exe), "-m", "spiritpal.npu_llm", "--port", port, "--parent", str(os.getpid()),
                    "--idle", str(_seconds(self.keep_alive))]
        if self.launch:
            return [self.launch]
        if os.name == "nt":
            app = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
            if app.exists():
                return [str(app), "--hide", "--fast-startup"]   # 只在后台跑、不弹窗口；也别趁启动装更新
        exe = shutil.which("ollama")
        return [exe, "serve"] if exe else None

    def ensure_server(self, wait: float = 30.0) -> bool:
        """本机 Ollama 没开就拉起来（实测：电脑重启后 Ollama 没自启，她一直“积极拒绝”、不说话）。
        每分钟最多试一次。返回服务现在能不能连上。"""
        import socket
        import subprocess
        import time
        from urllib.parse import urlparse

        u = urlparse(self.base)

        def up():
            try:
                with socket.create_connection((u.hostname or "127.0.0.1", u.port or 11434), timeout=1.0):
                    return True
            except OSError:
                return False
        if up():
            return True
        if not self._autostart() or not self.auto_launch or time.time() - self._launch_t < 60:
            return False
        if self.provider == "npu":
            from . import npu

            if not npu.ready(npu.LLM_DIR):
                log.warning("NPU 大模型还没准备好：双击 npu.bat，或设置页点“准备模型”")
                return False
            wait = max(wait, 240)   # NPU 第一次要编译一两分钟；之后有缓存，几秒就好
        self._launch_t = time.time()
        cmd = self._launch_cmd()
        if not cmd:
            log.warning("本机大模型服务没开，也没找到 Ollama，没法自动拉起")
            return False
        log.info("本机大模型服务没开，自动拉起：%s", " ".join(cmd))
        try:
            from .config import APP_DIR

            if self.provider == "npu":   # 单独一个窗口，里面有中文日志，玩家知道它在干什么
                kw = {"creationflags": getattr(subprocess, "CREATE_NEW_CONSOLE", 0)}
            else:   # 不能再加 DETACHED_PROCESS：两个一起用时“不要窗口”会失效
                kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
                      "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            subprocess.Popen(cmd, start_new_session=True, cwd=str(APP_DIR), **kw)
        except OSError as e:
            log.warning("拉起 Ollama 失败：%s", e)
            return False
        deadline = time.time() + wait
        while time.time() < deadline:
            if up():
                log.info("大模型服务起来了")
                return True
            time.sleep(0.5)
        log.warning("等了 %d 秒大模型服务还没起来", int(wait))
        return False

    def unload(self) -> None:
        """让本机 Ollama 马上把模型移出显存（换成 NPU 或远程接口时调用；不然要等 keep_alive 到期，显存一直占着）。"""
        if self.provider == "npu":   # 换走了就让 NPU 服务退出，把几 GB 内存还回去；要用时再拉起
            try:
                self.client.post(f"{self.base}/shutdown", timeout=5)
                log.info("已关掉 NPU 大模型服务")
            except Exception as e:  # noqa: BLE001
                log.debug("关 NPU 服务失败：%s", e)
            return
        if not self._local():
            return
        try:
            self.client.post(f"{self.base}/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=10)
            log.info("已让 Ollama 卸载 %s，显存还回去了", self.model)
        except Exception as e:  # noqa: BLE001
            log.debug("卸载 Ollama 模型失败：%s", e)

    def check(self) -> str | None:
        """返回 None 表示正常，否则返回给人看的错误说明。"""
        if self.remote:   # 远程接口：不去拉起本机 Ollama
            return self._check_remote()
        self.ensure_server()
        try:
            if self.provider == "ollama":
                r = self.client.get(f"{self.base}/api/tags")
                r.raise_for_status()
                names = [m.get("name", "") for m in r.json().get("models", [])]
                if not any(n == self.model or n.split(":")[0] == self.model for n in names):
                    return f"Ollama 里没有模型 {self.model}，请先运行：ollama pull {self.model}"
            else:
                self.client.get(f"{self.base}/models", headers=self._headers()).raise_for_status()
        except httpx.HTTPError as e:
            if self.provider == "npu":
                from . import npu

                if not npu.ready(npu.LLM_DIR):
                    return "NPU 大模型还没准备好：双击 companion\\npu.bat，或设置 → 灵智 → 点“准备模型”"
                return f"NPU 大模型服务没起来（{e.__class__.__name__}），看 companion\\npu_llm.log"
            return f"连不上本地大模型服务 {self.base}（{e.__class__.__name__}）。请先启动 Ollama。"
        return None

    def _check_remote(self) -> str | None:
        if not self.base:
            return "远程 AI 接口没填地址。打开设置 → 灵智，填上服务商给的接口地址。"
        if not self.api_key:
            where = f"（在 {self.key_url} 申请）" if self.key_url else ""
            return f"还没填 {self.label} 的 API Key{where}。打开设置 → 灵智填上。"
        try:
            r = self.client.get(f"{self.base}/models", headers=self._headers(), timeout=10)
        except httpx.HTTPError as e:
            return f"连不上 {self.label}（{self.base}，{e.__class__.__name__}）。检查一下网络，或者开了代理的话换个节点。"
        return remote_error(r.status_code, self.label)

    def can_see(self) -> bool:
        """模型能不能看图。Ollama 查 /api/show 的 capabilities；OpenAI 兼容接口默认当作能看（看不了会报错）。"""
        if self._vision is not None:
            return self._vision
        if self.provider != "ollama":
            self._vision = True
            return True
        try:
            r = self.client.post(f"{self.base}/api/show", json={"model": self.model}, timeout=5)
            r.raise_for_status()
            caps = r.json().get("capabilities") or []
            self._vision = "vision" in caps
        except (httpx.HTTPError, ValueError):
            return False   # 这次查不到，下次再查
        return self._vision

    @staticmethod
    def with_image(messages: list[dict], image_b64: str, provider: str = "ollama") -> list[dict]:
        """把截图挂到最后一条用户消息上。"""
        msgs = [dict(m) for m in messages]
        for m in reversed(msgs):
            if m.get("role") == "user":
                if provider == "ollama":
                    m["images"] = [image_b64]
                else:
                    m["content"] = [{"type": "text", "text": m.get("content", "")},
                                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}}]
                break
        return msgs

    def describe(self) -> str:
        """给人看的一句话：现在用的是哪里的哪个模型。"""
        if self.provider == "npu":
            return f"NPU 上的 {self.model}"
        return f"{self.label} 的 {self.model}" if self.remote else f"本机的 {self.model}"

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def stream(self, messages: list[dict], tools: list[dict] | None = None,
               max_tokens: int = 400, temperature: float | None = None) -> Iterator[Chunk]:
        if tools and not self.tools_supported:
            tools = None
        temp = self.temperature if temperature is None else float(temperature)
        messages = self._vram_guard(messages)
        if self._autostart() and not self.ensure_server(wait=20):
            raise LLMDown(f"连不上本机大模型服务 {self.base}")
        try:
            if self.provider == "ollama":
                yield from self._ollama(messages, tools, max_tokens, temp)
            else:
                yield from self._openai(messages, tools, max_tokens, temp)
        except httpx.HTTPStatusError as e:
            body = e.response.text[:300] if e.response is not None else ""
            if e.response is not None and e.response.status_code == 400 and _has_image(messages):
                # 模型看不了图：记下来，这次去掉图片重试，以后也不再截图
                log.info("模型 %s 不支持看图，去掉图片重试", self.model)
                self._vision = False
                yield from self.stream(_drop_images(messages), tools, max_tokens, temperature)
                return
            if tools and ("tool" in body.lower() or e.response.status_code == 400):
                # 模型不支持工具调用：关掉工具重试
                log.info("模型不支持工具调用，改用关键词触发攻略搜索")
                self.tools_supported = False
                yield from self.stream(messages, None, max_tokens, temperature)
                return
            if self.remote and e.response is not None:
                msg = remote_error(e.response.status_code, self.label)
                if msg:
                    raise RemoteError(msg) from e
            raise

    def complete(self, messages: list[dict], max_tokens: int = 400, temperature: float | None = None) -> str:
        return "".join(c.text for c in self.stream(messages, None, max_tokens, temperature))

    # ---------------------------------------------------------------- Ollama
    def _ollama(self, messages, tools, max_tokens, temp=None):
        body = {
            "model": self.model, "messages": messages, "stream": True,
            "options": {"temperature": self.temperature if temp is None else temp, "num_predict": max_tokens,
                        "num_ctx": self.num_ctx},
            "keep_alive": self.keep_alive,
        }
        if not self.think:
            body["think"] = False
        if tools:
            body["tools"] = tools
        with self.client.stream("POST", f"{self.base}/api/chat", json=body) as r:
            if r.status_code >= 400:
                r.read()
                if not self.think and "think" in r.text.lower():
                    # 老版本 Ollama 不认识 think 参数
                    self.think = True
                    yield from self._ollama(messages, tools, max_tokens, temp)
                    return
                r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                d = json.loads(line)
                msg = d.get("message") or {}
                calls = []
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function", {})
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except ValueError:
                            args = {"query": args}
                    calls.append({"name": fn.get("name"), "arguments": args})
                yield Chunk(text=msg.get("content", "") or "", tool_calls=calls, done=d.get("done", False))

    # ---------------------------------------------------------------- OpenAI 兼容
    def _openai(self, messages, tools, max_tokens, temp=None):
        body = {"model": self.model, "messages": messages, "stream": True,
                "temperature": self.temperature if temp is None else temp, "max_tokens": max_tokens}
        body.update(self._extra)
        if tools:
            body["tools"] = tools
        pending: dict[int, dict] = {}
        with self.client.stream("POST", f"{self.base}/chat/completions", json=body, headers=self._headers()) as r:
            if r.status_code >= 400:
                r.read()   # 读出报错正文，后面判断“不支持工具/图片”要用
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                d = json.loads(data)
                ch = (d.get("choices") or [{}])[0]
                delta = ch.get("delta") or {}
                for tc in delta.get("tool_calls") or []:
                    slot = pending.setdefault(tc.get("index", 0), {"name": "", "args": ""})
                    fn = tc.get("function") or {}
                    slot["name"] += fn.get("name") or ""
                    slot["args"] += fn.get("arguments") or ""
                if delta.get("content"):
                    yield Chunk(text=delta["content"])
        calls = []
        for slot in pending.values():
            try:
                args = json.loads(slot["args"] or "{}")
            except ValueError:
                args = {"query": slot["args"]}
            calls.append({"name": slot["name"], "arguments": args})
        yield Chunk(tool_calls=calls, done=True)


def _seconds(spec: str) -> int:
    """Ollama 风格的时长（"30m"、"2h"、"90s"、"-1"）换成秒；不认识的按 30 分钟。-1 / 0 = 一直留着。"""
    m = re.fullmatch(r"\s*(-?\d+)\s*([smh]?)\s*", str(spec or ""))
    if not m:
        return 1800
    n = int(m.group(1))
    return 0 if n <= 0 else n * {"": 1, "s": 1, "m": 60, "h": 3600}[m.group(2)]


class RemoteError(RuntimeError):
    """远程接口报的、能说清楚原因的错（Key 不对、没余额、限流……）。"""


def remote_error(status: int, label: str) -> str | None:
    """远程接口状态码 → 给人看的说明。正常返回 None。"""
    if status < 400 or status == 404:   # 有的服务商没有 /models，不算错
        return None
    if status == 401 or status == 403:
        return f"{label} 的 API Key 不对或已失效，去设置 → 灵智里重新填一下。"
    if status == 402:
        return f"{label} 账户余额不足，充值后就能继续聊。"
    if status == 429:
        return f"{label} 那边说请求太频繁或额度用完了，等一会儿再试。"
    if status >= 500:
        return f"{label} 服务器暂时出问题了（{status}），过一会儿再试。"
    return f"{label} 返回错误 {status}。"


def _has_image(messages: list[dict]) -> bool:
    for m in messages:
        if m.get("images"):
            return True
        c = m.get("content")
        if isinstance(c, list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in c):
            return True
    return False


def _drop_images(messages: list[dict]) -> list[dict]:
    out = []
    for m in messages:
        m = dict(m)
        m.pop("images", None)
        c = m.get("content")
        if isinstance(c, list):
            m["content"] = "".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
        out.append(m)
    return out


def strip_think(text: str) -> str:
    """去掉推理模型的 <think>…</think>。"""
    import re

    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
