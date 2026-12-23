"""发布包不能缺文件：给玩家看的文档里链接到的、安装脚本要用的，都得打进去。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
yml = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
line = next(x for x in yml.splitlines() if "git archive" in x)
assert " HEAD -- . " in line, "要整个仓库一起打包，不要逐个列名字"
left_out = [ROOT / x for x in re.findall(r"':!([^']+)'", line)]
assert left_out == [ROOT / "tests", ROOT / ".github"], left_out

bad = []
for md in ROOT.rglob("*.md"):
    if any(d in md.parents for d in left_out) or {".git", ".venv", "node_modules"} & set(md.parts):
        continue
    for link in re.findall(r"\]\(([^)#\s]+)", md.read_text(encoding="utf-8")):
        if re.match(r"[a-z]+:", link):
            continue
        p = (md.parent / link).resolve()
        if not p.exists() or any(p == d or d in p.parents for d in left_out):
            bad.append(f"{md.relative_to(ROOT)} -> {link}")
assert not bad, bad
print("发布包不缺文件 ok")
