"""换大模型时让本机 Ollama 马上卸载旧模型（实测：换到 NPU 后 qwen3.5:4b 还在显存里待满 30 分钟）。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))

from spiritpal.llm import LLM  # noqa: E402


def _rec(llm):
    calls = []
    llm.client.post = lambda url, json=None, timeout=None: calls.append((url, json))
    return calls


def test_unload_local_ollama():
    llm = LLM({"provider": "ollama", "base_url": "http://127.0.0.1:11434", "model": "qwen3.5:4b"})
    calls = _rec(llm)
    llm.unload()
    assert calls == [("http://127.0.0.1:11434/api/generate", {"model": "qwen3.5:4b", "keep_alive": 0})], calls
    print("PASS unload local ollama")


def test_no_unload_elsewhere():
    for cfg in ({"provider": "ollama", "base_url": "http://192.168.1.5:11434", "model": "x"},
                {"provider": "deepseek", "api_key": "k"}):
        llm = LLM(cfg)
        calls = _rec(llm)
        llm.unload()
        assert calls == [], (cfg, calls)
    llm = LLM({"provider": "npu"})   # NPU 服务是自己拉起来的：换走就让它退出
    calls = _rec(llm)
    llm.unload()
    assert [u for u, _ in calls] == [llm.base + "/shutdown"], calls
    print("PASS no unload elsewhere")


if __name__ == "__main__":
    test_unload_local_ollama()
    test_no_unload_elsewhere()
