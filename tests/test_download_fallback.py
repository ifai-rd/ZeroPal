"""下载断了会换源接着下：Ollama 安装包（install.ps1，没有 pwsh 就跳过）和 GPT-SoVITS（readiness.download）。"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PS1 = ROOT / "tools/install/install.ps1"
sys.path.insert(0, str(ROOT / "companion"))
DATA = os.urandom(6 << 20)
LOG = []


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        p, rng = self.path, self.headers.get("Range")
        LOG.append((p, rng))
        if p.startswith("/dead"):
            self.send_response(503); self.end_headers(); return
        if p == "/tags":
            tags = ["v0.9.9", "v0.40.3-rc1", "v0.40.2", "v0.5.1"]
            body = json.dumps({"Data": {"RevisionMap": {"Tags": [{"Revision": t} for t in tags]}}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        m = re.match(r"bytes=(\d+)-(\d*)", rng or "")
        at = int(m[1]) if m else 0
        if at >= len(DATA):
            self.send_response(416); self.send_header("Content-Length", "0"); self.end_headers(); return
        body = DATA[at:int(m[2]) + 1 if m and m[2] else None]
        self.send_response(206 if m else 200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        try:
            if p.startswith("/slow"):     # 有一点速度，但很慢
                for i in range(0, len(body), 20000):
                    self.wfile.write(body[i:i + 20000]); time.sleep(0.2)
            elif p.startswith("/cut"):    # 下到三分之一就断
                self.wfile.write(body[:len(DATA) // 3]); self.wfile.flush(); self.connection.close()
            else:
                self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *a):
        pass


def ps(code):
    names = "'Get-Speed','Save-Big','Get-OllamaUrls'"
    cmd = ("$ast=[System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$null);"
           "$ast.FindAll({$args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $args[0].Name -in %s},$true)"
           " | ForEach-Object { . ([scriptblock]::Create($_.Extent.Text)) };" % (PS1, names)) + code
    r = subprocess.run([shutil.which("pwsh"), "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=90)
    return r.stdout + r.stderr


if __name__ == "__main__":
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = f"http://127.0.0.1:{srv.server_port}"
    tmp = Path(tempfile.mkdtemp())

    if importlib.util.find_spec("httpx"):
        from spiritpal import readiness as rd

        assert rd.GSV_FILE in rd.GSV_MODELSCOPE and len(rd.GSV_SHA256) == 64
        assert rd.fastest_first([f"{b}/dead", f"{b}/slow", f"{b}/ok"], 1) == [f"{b}/ok", f"{b}/slow", f"{b}/dead"]
        rd.time.sleep, keep = (lambda s: None), rd.time.sleep
        said = []
        rd.download([f"{b}/cut", f"{b}/ok"], tmp / "g.7z", said.append, hashlib.sha256(DATA).hexdigest())
        rd.time.sleep = keep
        assert (tmp / "g.7z").read_bytes() == DATA and any("换个地址" in s for s in said), said

    if not shutil.which("pwsh"):
        print("没有 pwsh，跳过 install.ps1 部分")
    else:
        out = ps(f"$r = Get-OllamaUrls '{b}/dead' '{b}/slow' '{b}/tags' '{b}/ok'; \"TAG=$($r.tag)\"; $r.urls")
        assert "TAG=v0.40.2" in out, out          # 按版本号比大小，不要 rc
        urls = [x for x in out.splitlines() if x.startswith(b)]
        assert urls == [f"{b}/ok/v0.40.2/OllamaSetup.exe", f"{b}/slow/download/v0.40.2/OllamaSetup.exe"], out   # 快的在前

        LOG.clear()
        f = tmp / "o.exe"
        out = ps(f"\"ERR=[$(Save-Big @('{b}/dead','{b}/cut','{b}/ok') '{f}')]\"")
        assert "ERR=[]" in out and f.read_bytes() == DATA, out
        assert "已下载 100%" in out and dict(LOG)["/ok"], "接着已下的部分，不从头来"

        g = tmp / "p.exe"
        Path(f"{g}.part").write_bytes(DATA)        # 上次下完了只差改名
        assert "ERR=[]" in ps(f"\"ERR=[$(Save-Big @('{b}/ok') '{g}')]\"") and g.read_bytes() == DATA
        out = ps(f"\"ERR=[$(Save-Big @('{b}/dead') '{tmp / 'q.exe'}' 1)]\"")
        assert "ERR=[]" not in out and "ERR=[" in out, out
    shutil.rmtree(tmp, ignore_errors=True)
    print("ok")
