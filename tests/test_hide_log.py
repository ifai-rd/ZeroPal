"""藏起来 / 回来了 要写进日志（镜头贴脸的来回切换不记）。"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "..", "game-mod", "ue4ss", "Mods", "SpiritPal", "Scripts", "main.lua"), encoding="utf-8").read()

def test_hide_log_lines_present():
    assert 'U.log("藏起来："' in src
    assert 'U.log("回来了' in src
    assert 'noisy' in src and '"camera_close"' in src

if __name__ == "__main__":
    test_hide_log_lines_present(); print("ok")
