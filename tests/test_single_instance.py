"""陪伴程序只能开一个（实机开了 7 个，一动就一起说一串）：第二个进程拿不到锁，第一个退出后又能拿到。"""
import pathlib
import subprocess
import sys
import tempfile

COMPANION = pathlib.Path(__file__).resolve().parents[1] / "companion"
sys.path.insert(0, str(COMPANION))

HOLD = r'''
import sys, time
sys.path.insert(0, sys.argv[1])
from spiritpal.singleton import acquire
print("got" if acquire(__import__("pathlib").Path(sys.argv[2])) else "busy", flush=True)
time.sleep(float(sys.argv[3]))
'''


def run(lock, wait=0.0):
    return subprocess.Popen([sys.executable, "-c", HOLD, str(COMPANION), str(lock), str(wait)],
                            stdout=subprocess.PIPE, text=True)


def main():
    with tempfile.TemporaryDirectory() as d:
        lock = pathlib.Path(d) / "spiritpal.lock"
        first = run(lock, 30)
        assert first.stdout.readline().strip() == "got"
        second = run(lock)
        assert second.communicate(timeout=20)[0].strip() == "busy", "已经有一个在跑，第二个应该拿不到锁"
        first.kill()
        first.wait()
        third = run(lock)
        assert third.communicate(timeout=20)[0].strip() == "got", "原来那个退出（哪怕被强关）后应该能再开"
        from spiritpal import singleton
        assert singleton.acquire(lock) and singleton.acquire(lock), "同一个进程重复拿不该失败"
        singleton.release()
    print("PASS single instance")


if __name__ == "__main__":
    main()
