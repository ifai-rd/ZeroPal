"""实机装机踩过的坑：批处理里的中文注释会被 cmd 当命令执行；管道里用 ollama list 会卡住；torch 2.16 让 Kokoro 起不来。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_bat_comments_are_ascii():
    for p in [*ROOT.glob("*.bat"), *(ROOT / "companion").glob("*.bat")]:
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip().lower().startswith("rem"):
                assert line.isascii(), f"{p.name}:{i} 注释要用英文，中文会被 cmd 当成命令"


def test_no_piped_ollama_list():
    for rel in ("tools/install/install.ps1", "skills/zeropal-setup/scripts/diagnose.ps1", "companion/setup.bat"):
        for line in (ROOT / rel).read_text(encoding="utf-8-sig").splitlines():
            if not line.strip().lower().startswith(("rem", "#")):
                assert not re.search(r"ollama\)? (list|ps)\b|\$ol (list|ps)\b", line), f"{rel} 会卡住：{line.strip()}"


def test_torch_pinned():
    assert "torch<2.16" in (ROOT / "companion/requirements.txt").read_text(encoding="utf-8").split()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
