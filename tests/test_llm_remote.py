"""远程 AI 接口（DeepSeek / 百炼 / 其他 OpenAI 兼容）：用本地假服务器模拟，不真的联网。"""
import json, os, sys, shutil, tempfile, threading, pathlib, http.server, socketserver
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from spiritpal.llm import LLM, RemoteError, resolve, REMOTE_PRESETS
from spiritpal.config import load_config

REQ = []
MODE = {"status": 200, "no_image": False}


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body, ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else body.encode())

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer sk-good":
            return self._send(401, '{"error":{"message":"Authentication Fails"}}')
        if MODE["status"] != 200:
            return self._send(MODE["status"], '{"error":{"message":"x"}}')
        self._send(200, json.dumps({"data": [{"id": "deepseek-v4-flash"}, {"id": "deepseek-v4-pro"}]}))

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        REQ.append(req)
        if MODE["status"] != 200:
            return self._send(MODE["status"], '{"error":{"message":"Insufficient Balance"}}')
        last = req["messages"][-1]["content"]
        if isinstance(last, list) and MODE["no_image"]:
            return self._send(400, '{"error":{"message":"image_url is not supported"}}')
        if req.get("tools") and "记住" in str(last):
            parts = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "remember", "arguments": '{"fact": '}}]}}]},
                     {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"玩家用双刀"}'}}]}}]}]
        else:
            parts = [{"choices": [{"delta": {"reasoning_content": "想一想"}}]},
                     {"choices": [{"delta": {"content": "大侠"}}]},
                     {"choices": [{"delta": {"content": "好呀！"}}]}]
        body = "".join(f"data: {json.dumps(p, ensure_ascii=False)}\n\n" for p in parts) + "data: [DONE]\n\n"
        self._send(200, body, "text/event-stream")


srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"


def mk(provider="deepseek", key="sk-good", **kw):
    cfg = {"provider": provider, "base_url": "http://127.0.0.1:11434", "model": "qwen3.5:4b",
           "remote_base_url": URL, "api_key": key, "think": False, "temperature": 0.85}
    cfg.update(kw)
    return LLM(cfg)


# ---- 配置换算
r = resolve({"provider": "deepseek", "base_url": "http://127.0.0.1:11434", "model": "qwen3.5:4b"})
assert r["remote"] and r["base"] == "https://api.deepseek.com" and r["model"] == "deepseek-v4-flash", r
r = resolve({"provider": "dashscope"})
assert r["base"].endswith("/compatible-mode/v1") and r["model"] == "qwen-plus"
r = resolve({"provider": "ollama", "model": "qwen3.5:4b"})
assert not r["remote"] and r["base"] == "http://127.0.0.1:11434" and r["model"] == "qwen3.5:4b"
os.environ["DEEPSEEK_API_KEY"] = "sk-env"
assert resolve({"provider": "deepseek"})["api_key"] == "sk-env"
assert resolve({"provider": "deepseek", "api_key": "sk-cfg"})["api_key"] == "sk-cfg"
del os.environ["DEEPSEEK_API_KEY"]
# 默认 config.toml 还是本机 Ollama，新增字段读得出来
cfg = load_config(ROOT / "companion" / "config.toml")
assert cfg["llm"]["provider"] == "ollama" and cfg["llm"]["remote_model"] == ""
assert not LLM(cfg["llm"]).remote
print("配置换算 ✓")

# ---- 连接检查
assert "API Key" in mk(key="").check()
assert "不对" in mk(key="sk-bad").check()
assert mk().check() is None
MODE["status"] = 402
assert "余额" in mk().check()
MODE["status"] = 200
assert "连不上" in LLM({"provider": "custom", "remote_base_url": "http://127.0.0.1:1", "api_key": "k"}).check()
assert "地址" in LLM({"provider": "custom", "api_key": "k"}).check()
print("连接检查 ✓")

# ---- 对话：流式、关思考、不念推理内容
REQ.clear()
llm = mk()
assert llm.describe() == "DeepSeek 的 deepseek-v4-flash"
assert llm.complete([{"role": "user", "content": "你好"}]) == "大侠好呀！"
assert REQ[-1]["thinking"] == {"type": "disabled"} and REQ[-1]["model"] == "deepseek-v4-flash"
assert REQ[-1]["temperature"] == 0.85
mk(think=True).complete([{"role": "user", "content": "你好"}])
assert REQ[-1]["thinking"] == {"type": "enabled"}
mk("dashscope").complete([{"role": "user", "content": "你好"}])
assert REQ[-1]["enable_thinking"] is False and REQ[-1]["model"] == "qwen-plus"
mk("custom", remote_model="my-model").complete([{"role": "user", "content": "你好"}])
assert "thinking" not in REQ[-1] and "enable_thinking" not in REQ[-1] and REQ[-1]["model"] == "my-model"
print("对话 ✓")

# ---- 工具调用（分段拼起来的参数）
chunks = list(mk().stream([{"role": "user", "content": "记住我用双刀"}], tools=[{"type": "function", "function": {"name": "remember"}}]))
calls = [c for ch in chunks for c in ch.tool_calls]
assert calls == [{"name": "remember", "arguments": {"fact": "玩家用双刀"}}], calls
print("工具调用 ✓")

# ---- 看图：DeepSeek 默认看不了；名字带 vl 的能看；不支持图片时自动去掉图片重试
assert not mk().can_see()
assert mk("dashscope", remote_model="qwen-vl-plus").can_see()
assert mk("custom", remote_model="some-chat").can_see() is False
assert mk(vision=True).can_see()
MODE["no_image"] = True
llm = mk(vision=True)
msgs = LLM.with_image([{"role": "user", "content": "你看这个"}], "AAAA", llm.provider)
assert llm.complete(msgs) == "大侠好呀！"
assert REQ[-1]["messages"][-1]["content"] == "你看这个" and not llm.can_see()
MODE["no_image"] = False
print("看图 ✓")

# ---- 服务商报错变成人话
MODE["status"] = 402
try:
    mk().complete([{"role": "user", "content": "你好"}])
    raise AssertionError("应该报错")
except RemoteError as e:
    assert "余额" in str(e)
MODE["status"] = 200
print("报错说明 ✓")

# ---- 设置页：切到远程、保存，再切回本机（没装 PySide6 就跳过）
try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
except Exception:
    print("跳过设置页测试：没装 PySide6")
else:
    from spiritpal import settings_ui
    from spiritpal.settings_store import SettingsStore, load_toml
    tmp = pathlib.Path(tempfile.mkdtemp())
    shutil.copy(ROOT / "companion" / "config.toml", tmp / "config.toml")
    settings_ui.SettingsStore = lambda: SettingsStore(tmp)
    app = QApplication.instance() or QApplication([])
    w = settings_ui.SettingsWindow()
    w._load_models = lambda loud=False: None
    assert w.seg_where.value() == "local" and w.row_svc.isHidden()
    w.seg_where.set_value("remote"); w._mind_vis()
    assert not w.row_key.isHidden() and w.row_local.isHidden()
    w.cb_svc.setCurrentIndex(w.cb_svc.findData("deepseek"))
    w.f_key.setText("sk-test")
    w._collect_app(); w.store.save_app()
    loc = load_toml(tmp / "config.local.toml")["llm"]
    assert loc["provider"] == "deepseek" and loc["api_key"] == "sk-test" and loc["remote_model"] == "deepseek-v4-flash", loc
    assert loc["model"] == "qwen3.5:4b"   # 本机模型没被覆盖
    w2 = settings_ui.SettingsWindow()
    assert w2.seg_where.value() == "remote" and w2.f_key.text() == "sk-test" and w2.cb_svc.currentData() == "deepseek"
    w2.cb_svc.setCurrentIndex(w2.cb_svc.findData("dashscope"))
    assert w2.cb_rmodel.currentText() == "qwen-plus"
    w2.seg_where.set_value("local"); w2._collect_app()
    assert w2.store.get("llm.provider") == "ollama"
    w.close(); w2.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print("设置页 ✓")

srv.shutdown()
print("远程 AI 接口测试全部通过")
