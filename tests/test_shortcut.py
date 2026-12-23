"""桌面图标：装完自动建；玩家删掉的不再冒出来，双击 create_shortcut.bat 能找回；建不成不算安装失败。"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PS1 = ROOT / "tools/install/shortcut.ps1"
read = lambda rel: (ROOT / rel).read_text(encoding="utf-8-sig")

# 图标：Windows 各处要用的大小都有
sizes = Image.open(ROOT / "companion/zeropal.ico").info["sizes"]
assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes, sizes

# 装依赖成功以后才建；不检查它的退出码
setup = read("companion/setup.bat")
assert setup.index("pip install -r requirements.txt") < setup.index("shortcut.ps1") < setup.index(":check")
assert "errorlevel" not in setup[setup.index("shortcut.ps1"):].splitlines()[1]
assert "-Force" in read("create_shortcut.bat") and "-Force" not in setup
for bat in re.findall(r'"(\w+\.bat)"', read("tools/install/shortcut.ps1")):
    assert (ROOT / "companion" / bat).exists(), bat
print("图标和安装脚本 ok")

pwsh = shutil.which("pwsh")
if pwsh:
    with tempfile.TemporaryDirectory() as t:
        desk, menu = Path(t, "桌面"), Path(t, "开始菜单")
        # Linux 上没有 WScript.Shell：换成一个把内容写成文本的假货
        fake = Path(t, "run.ps1")
        fake.write_text('''param([switch]$Force, [switch]$Broken)
function global:New-Object($Type, $ComObject) {
    if ($global:Bad) { throw "拒绝访问" }
    $o = [pscustomobject]@{}
    $o | Add-Member ScriptMethod CreateShortcut { param($f)
        $l = [pscustomobject]@{ File = $f; TargetPath = ""; WorkingDirectory = ""; IconLocation = ""; Description = "" }
        $l | Add-Member ScriptMethod Save { Set-Content -LiteralPath $this.File -Value "$($this.TargetPath)|$($this.IconLocation)" }
        $l }
    $o }
$global:Bad = $Broken
& "%s" -Desktop "%s" -StartMenu "%s" -Force:$Force
exit $LASTEXITCODE
''' % (PS1, desk, menu), encoding="utf-8-sig")

        def run(*a):
            r = subprocess.run([pwsh, "-NoProfile", "-File", str(fake), *a], capture_output=True, text=True, encoding="utf-8", timeout=120)
            return r.returncode, r.stdout + r.stderr

        icon = desk / "零伴 ZeroPal.lnk"
        start, settings = menu / "零伴 ZeroPal/零伴 ZeroPal.lnk", menu / "零伴 ZeroPal/零伴设置.lnk"
        code, out = run()
        assert code == 0 and icon.exists() and start.exists() and settings.exists(), out
        assert "start.bat|" in icon.read_text(encoding="utf-8") and "zeropal.ico,0" in icon.read_text(encoding="utf-8")
        assert "settings.bat|" in settings.read_text(encoding="utf-8")
        icon.write_text("旧位置", encoding="utf-8")
        run()
        assert "start.bat" in icon.read_text(encoding="utf-8"), "搬了家要改成新位置"
        icon.unlink()
        code, out = run()
        assert code == 0 and not icon.exists() and "create_shortcut.bat" in out, out
        run("-Force")
        assert icon.exists()
        code, out = run("-Broken")
        assert code == 1 and "不影响使用" in out, out
    print("建、更新、删了不重建、找回、失败提示 ok")

# AI 助手找得到：诊断会报图标在不在，安装脚本有单独一步，AI 说明和排错里写了
diag = read("skills/zeropal-setup/scripts/diagnose.ps1")
assert 'Say "快捷方式"' in diag and "-Step shortcut" in diag
assert "| `shortcut` |" in read("AGENTS.md") and "create_shortcut.bat" in read("AGENTS.md")
assert "-Step shortcut" in read("docs/排错.md")
if pwsh:
    with tempfile.TemporaryDirectory() as t:
        root = Path(t, "zp")
        shutil.copytree(ROOT / "tools/install", root / "tools/install")
        (root / "companion").mkdir()
        # Linux 上没有 WScript.Shell，正好当作沙盒里建不成：要说清楚请玩家做什么
        r = subprocess.run([pwsh, "-NoProfile", "-File", str(root / "tools/install/install.ps1"), "-Yes", "-Step", "shortcut"],
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert r.returncode == 2 and "RESULT: need_user" in r.stdout and "create_shortcut.bat" in r.stdout, r.stdout + r.stderr
        assert "体检" not in r.stdout, r.stdout
print("AI 助手能查到、能重建 ok")
