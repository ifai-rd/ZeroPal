"""零伴陪伴程序。"""
import os
import sys

# pythonw（没有黑窗口）启动时 stdout、stderr 是 None，kokoro 的日志一导入就报错，语音会悄悄退回 Windows 自带的
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
