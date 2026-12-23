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
    docs = [ROOT / "AGENTS.md", ROOT / "README.md", ROOT / "CONTRIBUTING.md", *ROOT.glob("docs/*.md"), *ROOT.glob("skills/*/SKILL.md")]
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


def slug(title):
    """GitHub 给标题生成的锚点。"""
    return re.sub(r"[^\w\- ]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title).strip().lower()).replace(" ", "-")


def test_anchors_exist():
    heads = lambda f: {slug(h) for h in re.findall(r"^#+ (.+)$", re.sub(r"```.*?```", "", f.read_text(encoding="utf-8"), flags=re.S), re.M)}  # noqa: E731
    for d in [ROOT / "AGENTS.md", ROOT / "README.md", ROOT / "CONTRIBUTING.md", *ROOT.glob("docs/*.md"), *ROOT.glob("skills/*/SKILL.md")]:
        for path, anchor in re.findall(r"\]\(([^)#\s]*)#([^)\s]+)\)", d.read_text(encoding="utf-8")):
            if not path.startswith("http"):
                f = d.parent / unquote(path) if path else d
                assert unquote(anchor) in heads(f), f"{d.name}：{path}#{anchor} 没有这个标题"


def test_log_phrases_exist():
    """排错里让人去日志里找的话，程序真的会这么写。"""
    doc = read("docs/排错.md")
    src = "".join(p.read_text(encoding="utf-8") for p in [*(ROOT / "companion/spiritpal").glob("*.py"),
                                                          *(ROOT / "game-mod/ue4ss/Mods/SpiritPal/Scripts").glob("*.lua")])
    for s in ("已加载", "精灵已生成", "准备就绪", "已连上游戏", "你：", "【", "藏起来：", "诊断 刷新方式", "every-frame", "没找到游戏 mod 通信目录",
              "写不了游戏文件夹", "连不上本地大模型服务", "Ollama 里没有模型", "大模型没响应", "余额不足", "API Key 不对", "大模型没换成，先用原来的",
              "没听清", "麦克风打不开", "加载 Kokoro 语音模型", "游戏通信目录"):
        assert s in doc, f"排错里没有：{s}"
        assert s in src, f"程序里没有这句：{s}"
    assert "别处的零伴" in doc and "别处的零伴" in read("skills/zeropal-setup/scripts/diagnose.ps1")
    boot = read("companion/start.bat")
    assert "还没安装依赖" in doc and "还没安装依赖" in boot


def test_settings_keys_exist():
    """配置说明里写的设置项真的存在。"""
    import tomllib

    doc = read("docs/配置说明.md")
    cfg = tomllib.loads(read("companion/config.toml"))
    keys = set(re.findall(r"`\[(\w+)\] (\w+)", doc)) - {("avatar", "file")}
    assert len(keys) >= 9, keys
    for sec, key in keys:
        assert key in cfg.get(sec, {}), f"config.toml 里没有 [{sec}] {key}"
    lua = read("game-mod/ue4ss/Mods/SpiritPal/Scripts/livecfg.lua")
    table = doc.split("## 游戏里的样子")[1]
    for row in re.findall(r"^\| (`.*?) \|", table, re.M):
        for k in re.findall(r"`(\w+)`", row):
            assert re.search(rf"\b{k}\b", lua), f"settings.txt 不认 {k}"
    for name in re.findall(r"`(\w+)` (?:奥瑞莉|奶蛙|猫主子)", doc):
        assert (ROOT / "companion/personas" / name).is_dir(), name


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
