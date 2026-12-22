"""实机：游戏 PC 开了系统代理后，连本机 GPT-SoVITS 的请求也被转给代理（502），语音退回默认女声。
本机和局域网地址不读系统代理。"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "companion"))
from spiritpal.netutil import client_kwargs, is_local  # noqa: E402


def test_is_local():
    for u in ("http://127.0.0.1:9880/tts", "http://localhost:11434", "http://192.168.1.5:9880", "10.0.0.2:8000",
              "http://[::1]:9880"):
        assert is_local(u), u
    for u in ("https://api.deepseek.com/v1", "https://store.steampowered.com", "", "http://8.8.8.8"):
        assert not is_local(u), u


def test_clients_skip_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://192.168.1.6:7897")
    monkeypatch.setenv("HTTPS_PROXY", "http://192.168.1.6:7897")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    import httpx
    local = httpx.Client(**client_kwargs("http://127.0.0.1:9880/tts"))
    assert not local._mounts, "本机地址不该挂代理"
    remote = httpx.Client(**client_kwargs("https://api.deepseek.com"))
    assert remote._mounts, "远程地址照样走系统代理"
    from spiritpal.llm import LLM
    assert not LLM({"provider": "ollama", "base_url": "http://127.0.0.1:11434", "model": "x"}).client._mounts
