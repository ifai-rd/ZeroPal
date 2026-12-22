"""跑 tests/ 下所有 test_*.py（CI 和本地都用它）。

加新测试只要新建 tests/test_xxx.py，不用改 CI 配置。
测试缺可选依赖时自己打印“跳过”并正常退出即可。
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
only = sys.argv[1:]
failed = []
for t in sorted(HERE.glob("test_*.py")):
    if only and not any(k in t.name for k in only):
        continue
    print(f"=== {t.name}", flush=True)
    # 有的测试用相对 tests/ 的路径，有的用相对仓库根的路径：按文件里写的约定在 tests/ 下跑，失败再在根目录试一次
    r = subprocess.run([sys.executable, str(t)], cwd=HERE, env=env)
    if r.returncode != 0:
        r = subprocess.run([sys.executable, str(t)], cwd=ROOT, env=env)
    if r.returncode != 0:
        failed.append(t.name)
print()
print("全部通过" if not failed else "失败：" + "、".join(failed))
sys.exit(1 if failed else 0)
