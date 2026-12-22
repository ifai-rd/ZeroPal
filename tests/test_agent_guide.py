"""给 AI 助手的引导：说明里写的文件和参数都真的存在；各家工具自动发现的技能和 skills/ 里的一致；检查命令能给程序读。"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
read = lambda p: (ROOT / p).read_text(encoding="utf-8-sig")  # noqa: E731


def test_agents_md_short_and_loaded():
    assert len(read("AGENTS.md").splitlines()) < 150, "AGENTS.md 每次都会读进去，别写太长，细节放 docs 和 skills"
    assert "@AGENTS.md" in read("CLAUDE.md")
    assert "AGENTS.md" in "\n".join(read("README.md").splitlines()[:12]), "README 开头就要把 AI 助手指过去"


def test_skill_stubs_match():
    head = lambda t: re.match(r"---\n(.*?)\n---\n", t, re.S)[1]  # noqa: E731
    names = sorted(p.name for p in (ROOT / "skills").iterdir())
    for base in (".agents/skills", ".claude/skills"):
        assert sorted(p.name for p in (ROOT / base).iterdir()) == names
        for n in names:
            assert head(read(f"{base}/{n}/SKILL.md")) == head(read(f"skills/{n}/SKILL.md")), f"{base}/{n} 的简介要和 skills/{n} 一致"


def test_links_and_params_exist():
    docs = [ROOT / "AGENTS.md", ROOT / "README.md", *ROOT.glob("docs/*.md"), *ROOT.glob("skills/*/SKILL.md")]
    params = re.search(r"param\((.*?)\)\n\$Error", read("tools/install/install.ps1").replace("\r\n", "\n"), re.S)[1]
    steps = re.search(r"ValidateSet\((.*?)\)", params)[1]
    main = read("companion/spiritpal/__main__.py")
    for d in docs:
        text = d.read_text(encoding="utf-8")
        for m in re.finditer(r"\]\(([^)#\s]+)[^)]*\)", text):
            if not m[1].startswith("http"):
                assert (d.parent / unquote(m[1])).exists(), f"{d.name} 的链接不存在：{m[1]}"
        for s in re.findall(r"-Step (\w+)", text):
            assert f'"{s}"' in steps, f"{d.name}：没有 -Step {s}"
        for s in re.findall(r"-m spiritpal((?: --[\w-]+(?: [^\s`]+)?)+)", text):
            for opt in re.findall(r"--[\w-]+", s):
                assert f'"{opt}"' in main, f"{d.name}：没有参数 {opt}"
    for p in ("Yes", "Step", "Model", "UE4SSZip", "GameDir", "Force", "CheckOnly"):
        assert f"${p}" in params


def test_powershell_case_insensitive_names():
    """PowerShell 变量名不分大小写：$R 存着汇总表，foreach ($r in ...) 就把它冲掉了（实测报错并推荐错模型）。"""
    for p in ("skills/zeropal-setup/scripts/diagnose.ps1", "tools/install/install.ps1", "install_mod.ps1"):
        seen = {}
        for v in re.findall(r"\$(?:env:|script:)?([A-Za-z]\w*)", read(p)):
            seen.setdefault(v.lower(), set()).add(v)
        bad = {k: v for k, v in seen.items() if len(v) > 1 and k not in ("null", "true", "false", "psscriptroot")}
        assert not bad, f"{p}：同一个变量写了两种大小写 {bad}"


def test_yes_never_waits():
    """-Yes 时不能停下来等键盘：AI 助手的终端没有键盘，会一直卡住。"""
    text = read("tools/install/install.ps1")
    ask = re.search(r"function Ask.*?\n}", text, re.S)[0]
    assert ask.index("if ($Yes) { return $true }") < ask.index("Read-Host")
    setup = read("companion/setup.bat")
    for i, line in enumerate(setup.splitlines()):
        if re.search(r"\bpause\b", line) and "exit /b 0" not in line:
            assert "SPIRITPAL_NO_PAUSE" in line, f"setup.bat:{i + 1} 会停下来等按键"


def test_check_json():
    env = dict(os.environ, PYTHONIOENCODING="gbk", PYTHONUTF8="0")   # 中文 Windows 上输出被重定向时的样子
    r = subprocess.run([sys.executable, "-m", "spiritpal", "--check", "--json"], cwd=ROOT / "companion", env=env, capture_output=True, timeout=120)
    d = json.loads(r.stdout.decode("utf-8"))
    assert r.returncode == (0 if d["ok"] else 1)
    assert {"game_mod", "llm", "kokoro"} <= {i["id"] for i in d["items"]}
    assert all(i["fix"] for i in d["items"] if not i["ok"]), "没过的每一项都要写怎么修"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
