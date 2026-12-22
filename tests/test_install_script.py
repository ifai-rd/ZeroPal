"""一键安装脚本（install.bat → tools/install/install.ps1）的静态检查。

Windows 自带的 PowerShell 5.1 读没有 BOM 的 UTF-8 脚本会把中文读乱；中文弯引号 “” 在 PowerShell 里算字符串的引号，
写在 "..." 里会把字符串提前截断（写这个脚本时就踩了一次）。有 pwsh 的话再真的解析一遍、跑一下“按显卡挑模型”。"""
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PS1 = ROOT / "tools/install/install.ps1"
BATS = [ROOT / "install.bat", ROOT / "check_pc.bat", ROOT / "companion/setup.bat"]


def test_encoding_and_line_endings():
    raw = PS1.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "ps1 要带 BOM，不然 Windows PowerShell 5.1 读中文会乱码"
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), "ps1 用 CRLF 换行"
    for b in BATS:
        data = b.read_bytes()
        assert b"\n" not in data.replace(b"\r\n", b""), f"{b.name} 要用 CRLF 换行"
        assert b"chcp 65001" in data, f"{b.name} 要先切 UTF-8 代码页"


def test_no_curly_quotes_in_powershell():
    text = PS1.read_text(encoding="utf-8-sig")
    for ch in "“”‘’":
        assert ch not in text, f"install.ps1 里不要用中文引号 {ch}（PowerShell 会把它当成字符串的引号），用「」"


def test_entry_points_call_script():
    assert "tools\\install\\install.ps1" in (ROOT / "install.bat").read_text(encoding="utf-8")
    chk = (ROOT / "check_pc.bat").read_text(encoding="utf-8")
    assert "-CheckOnly" in chk
    setup = (ROOT / "companion/setup.bat").read_text(encoding="utf-8")
    assert "SPIRITPAL_MODEL" in setup and "SPIRITPAL_NO_PAUSE" in setup


def test_recommendation_matches_setup_skill():
    """推荐的模型和装机说明（skills/zeropal-setup）里的表一致。"""
    text = PS1.read_text(encoding="utf-8-sig")
    skill = (ROOT / "skills/zeropal-setup/SKILL.md").read_text(encoding="utf-8")
    for m in set(re.findall(r"qwen3\.5:\d+b", text)):
        assert m in skill, f"{m} 不在装机说明的表里"
    assert "install-report.txt" in (ROOT / ".gitignore").read_text(encoding="utf-8")


def test_pwsh_parse_and_recommend():
    pwsh = shutil.which("pwsh")
    if not pwsh:
        print("没有 pwsh，跳过真解析")
        return
    script = (
        "$e=$null;$ast=[System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e);"
        "if($e){$e|%%{'ERR '+$_.Extent.StartLineNumber+': '+$_.Message}; exit 1};"
        "$fn=$ast.FindAll({$args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $args[0].Name -eq 'Get-Recommendation'},$true)[0];"
        ". ([scriptblock]::Create($fn.Extent.Text));"
        "foreach($c in @(@(16376,$true,32,16),@(12282,$true,32,16),@(8188,$true,16,8),@(6144,$true,16,8),@(0,$false,8,4)))"
        "{ $r=Get-Recommendation $c[0] $c[1] $c[2] $c[3]; $r.mode+' '+$r.model }"
    ) % str(PS1).replace("'", "''")
    out = subprocess.run([pwsh, "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    got = [x.strip() for x in out.stdout.strip().splitlines()]
    assert got == ["local qwen3.5:9b", "local qwen3.5:4b", "local qwen3.5:4b", "local qwen3.5:2b", "nogpu"], got


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
