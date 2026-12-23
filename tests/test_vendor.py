"""连不上 GitHub 也能装：自带文件没坏，UE4SS 下不动时改用自带的那份（没有 pwsh 就跳过后半）。"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor"
PS1 = ROOT / "tools/install/install.ps1"
sys.path.insert(0, str(ROOT / "companion"))


def check_files():
    rows = re.findall(r"^\| `([^`]+)` \|.*`([0-9a-f]{64})` \|$", (VENDOR / "README.md").read_text(encoding="utf-8"), re.M)
    assert {n for n, _ in rows} == {f.name for f in VENDOR.iterdir() if f.name != "README.md"}
    for name, sha in rows:
        assert hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() == sha, name
    names = zipfile.ZipFile(next(VENDOR.glob("phantom*.zip"))).namelist()
    assert "dwmapi.dll" in names and "ue4ss/UE4SS.dll" in names and "ue4ss/LICENSE" in names


def check_en_model():
    from spiritpal import readiness

    calls, have = [], []
    old = readiness.has_en_model, readiness.subprocess.run
    try:
        readiness.has_en_model = lambda: bool(have)
        readiness.subprocess.run = lambda cmd, **k: (calls.append(cmd), have.append(1))
        assert readiness.install_en_model()
        assert "--no-index" in calls[0] and calls[0][-1].endswith(".whl"), "装自带的，不联网"
        assert readiness.install_en_model() and len(calls) == 1, "装过就不再装"
    finally:
        readiness.has_en_model, readiness.subprocess.run = old


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        case, _, what = self.path[1:].partition("/")
        if case == "down":
            self.send_response(503); self.end_headers(); return
        if not what:
            name = "phantombladezero_ue4ss_own.zip" if case == "same" else "phantombladezero_ue4ss_new.zip"
            body = json.dumps({"assets": [{"name": name, "size": 3000, "browser_download_url": f"{base}/{case}/zip"},
                                          {"name": "SHA256SUMS.txt", "size": 9, "browser_download_url": f"{base}/{case}/sum"}]}).encode()
        elif what == "zip":
            if case == "stall":   # 连上了但一个字节也不来
                self.send_response(200); self.send_header("Content-Length", "3000"); self.end_headers(); self.wfile.flush()
                time.sleep(25); return
            body = b"z" * 3000
        else:
            sha = hashlib.sha256(b"z" * 3000).hexdigest() if case == "good" else "0" * 64
            body = f"{sha}  phantombladezero_ue4ss_new.zip\n".encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


def run(case, port, own="/own/phantombladezero_ue4ss_own.zip"):
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ("$ast=[System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$null);"
               "$ast.FindAll({$args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $args[0].Name -in 'Save-Url','Get-UE4SSZip'},$true)"
               " | ForEach-Object { . ([scriptblock]::Create($_.Extent.Text)) };"
               "try { $z = Get-UE4SSZip '%s' '%s' 'http://127.0.0.1:%d/%s'; \"ZIP=[$(Split-Path $z -Leaf)]\" } catch { \"ERR=[$_]\" }"
               ) % (PS1, tmp, own, port, case)
        t = time.time()
        out = subprocess.run([shutil.which("pwsh"), "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=90).stdout
        return out, time.time() - t


if __name__ == "__main__":
    check_files()
    check_en_model()
    if not shutil.which("pwsh"):
        print("没有 pwsh，跳过下载部分")
    else:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_port
        with ThreadPoolExecutor(6) as ex:
            r = {c: ex.submit(run, c, port) for c in ("good", "same", "down", "stall", "badsum")}
            none = ex.submit(run, "down", port, "")
            r = {c: f.result() for c, f in r.items()}
        assert "ZIP=[phantombladezero_ue4ss_new.zip]" in r["good"][0] and "已下载 100%" in r["good"][0], r["good"]
        assert "ZIP=[phantombladezero_ue4ss_own.zip]" in r["same"][0] and "不用下载" in r["same"][0], r["same"]
        for c in ("down", "stall", "badsum"):
            assert "改用自带的" in r[c][0] and "ZIP=[phantombladezero_ue4ss_own.zip]" in r[c][0], (c, r[c])
        assert r["stall"][1] < 40, f"没动静要尽快停：{r['stall'][1]:.0f} 秒"
        assert "ERR=[" in none.result()[0], "没有自带的就报错"
    print("ok")
