@echo off
chcp 65001 >nul
title ZeroPal
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo 还没安装依赖，先双击 setup.bat
  pause & exit /b 1
)
rem python.exe shows a log window; change it to pythonw.exe below to hide the window.
.venv\Scripts\python.exe -m spiritpal
