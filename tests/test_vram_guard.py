"""显存保护：显存紧时不带截图，太紧时这句先不问（连崩三次：大模型抢不到显存崩了，游戏跟着崩）。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "companion"))
from spiritpal.llm import LLM, LowVRAM  # noqa: E402


def msgs():
    return [{"role": "system", "content": "s"}, {"role": "user", "content": "这是什么", "images": ["IMG"]}]


def main():
    llm = LLM({"provider": "ollama", "base_url": "http://127.0.0.1:11434"})
    llm.vram_free = lambda: 5000
    assert llm._vram_guard(msgs())[-1].get("images") == ["IMG"], "显存够就照常带图"
    llm.vram_free = lambda: 1000
    out = llm._vram_guard(msgs())
    assert "images" not in out[-1] and "没看画面" in out[-1]["content"], out
    llm.vram_free = lambda: 300
    try:
        llm._vram_guard(msgs())
        raise AssertionError("显存太紧应该先不问")
    except LowVRAM:
        pass
    llm.vram_free = lambda: None
    assert llm._vram_guard(msgs())[-1].get("images"), "查不到显存时照常工作"
    remote = LLM({"provider": "ollama", "base_url": "http://192.168.1.5:11434"})
    remote.vram_free = lambda: 100
    assert remote._vram_guard(msgs())[-1].get("images"), "大模型在别的电脑上时不管本机显存"
    print("PASS vram guard")


if __name__ == "__main__":
    main()


def test_llm_down():
    import httpx  # noqa: F401
    from spiritpal.llm import LLMDown
    llm = LLM({"provider": "ollama", "base_url": "http://127.0.0.1:9", "auto_launch": False})
    llm.vram_free = lambda: None
    try:
        list(llm.stream([{"role": "user", "content": "hi"}]))
        raise AssertionError("服务没开应该报 LLMDown")
    except LLMDown:
        pass
    calls = []
    llm2 = LLM({"provider": "ollama", "base_url": "http://127.0.0.1:9", "launch": "fake-ollama"})
    llm2._launch_cmd = lambda: calls.append(1) or None
    assert llm2.ensure_server(wait=0.1) is False and calls == [1]
    assert llm2.ensure_server(wait=0.1) is False and calls == [1], "一分钟内不重复拉"
    print("PASS llm down")


if __name__ == "__main__":
    test_llm_down()
