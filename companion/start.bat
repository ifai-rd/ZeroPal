@echo off
chcp 65001 >nul
title ZeroPal
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo 还没安装依赖，先双击 setup.bat
  pause & exit /b 1
)
rem python.exe shows a log window; change it to pythonw.exe below to hide the window.
rem Exit code 75: this folder was marked low-integrity by an AI agent sandbox. Fix it once and start again.
set "SPIRITPAL_FIXPERM=1"
.venv\Scripts\python.exe -m spiritpal
if not errorlevel 75 exit /b %errorlevel%
if errorlevel 76 exit /b %errorlevel%
echo 这个文件夹的权限被 AI 助手的沙盒改过，正在修，几秒就好……
for %%i in ("%~dp0..") do set "ROOT=%%~fi"
icacls "%ROOT%" /setintegritylevel "(OI)(CI)M" >nul
set "SPIRITPAL_FIXPERM="
.venv\Scripts\python.exe -m spiritpal
