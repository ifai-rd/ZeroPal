"""install.ps1 -Yes 下大模型：进度一行行打出来，出错说得清。用假的 Ollama 服务跑真的 PowerShell 函数（没有 pwsh 就跳过）。"""
import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PS1 = Path(__file__).resolve().parents[1] / "tools/install/install.ps1"


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"models":[]}')

    def do_POST(self):
        name = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        self.send_response(200); self.end_headers()
        rows = [{"status": "pulling", "total": 3_000_000_000, "completed": i * 30_000_000} for i in range(1, 101)] + [{"status": "success"}]
        if name == "layers":   # 分两块下，第二块也要报进度
            rows = [{"status": "pulling", "digest": g, "total": t, "completed": t * i // 20} for g, t in (("a", 700_000_000), ("b", 2_600_000_000)) for i in range(1, 21)] + [{"status": "success"}]
        if name == "retry":   # 一直发状态行、字节不动：也要告诉玩家还在等
            import time
            for _ in range(34):
                self.wfile.write(b'{"status":"pulling manifest"}\n'); self.wfile.flush(); time.sleep(0.5)
            return
        for r in ({"bad": [{"error": "file does not exist"}], "fakeip": [{"error": "dial tcp: non-public address 198.18.0.5"}]}.get(name, rows)):
            self.wfile.write((json.dumps(r) + "\n").encode())

    def log_message(self, *a):
        pass


def run(name, port):
    cmd = ("$ast=[System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$null);"
           "$fn=$ast.FindAll({$args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $args[0].Name -eq 'Get-Model'},$true)[0];"
           ". ([scriptblock]::Create($fn.Extent.Text)); $e = Get-Model 'none' '%s' 'http://127.0.0.1:%d'; \"ERR=[$e]\"") % (PS1, name, port)
    return subprocess.run([shutil.which("pwsh"), "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60).stdout


if __name__ == "__main__":
    if not shutil.which("pwsh"):
        print("没有 pwsh，跳过")
    else:
        srv = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        out = run("good", srv.server_port)
        assert "ERR=[]" in out and "51%" in out and "下载好了" in out, out
        assert out.count("%") <= 22, "进度别刷屏"
        out = run("layers", srv.server_port)
        assert out.count("100%") == 2 and "50%（1.3 / 2.6 GB）" in out, out
        assert "ERR=[file does not exist]" in run("bad", srv.server_port)
        assert "198.18" in run("fakeip", srv.server_port)
        out = run("retry", srv.server_port)
        assert "15 秒没有新进度" in out or "16 秒没有新进度" in out, out
        assert "下载中断了" in out
        print("ok")
