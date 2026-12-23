@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo 还没安装依赖，先双击 setup.bat
  pause & exit /b 1
)
rem An AI agent sandbox may leave this folder low-integrity; then nothing started from here can write settings. Fix it first.
.venv\Scripts\python.exe -c "import os;p=os.path.join(os.environ['LOCALAPPDATA'],'zeropal.tmp');open(p,'w').close();os.remove(p)" 2>nul
if errorlevel 1 for %%i in ("%~dp0.." "%~dp0.") do icacls "%%~fi" /setintegritylevel "(OI)(CI)M" >nul
start "" .venv\Scripts\pythonw.exe -m spiritpal.settings_ui
