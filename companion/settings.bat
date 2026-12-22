@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo 还没安装依赖，先双击 setup.bat
  pause & exit /b 1
)
start "" .venv\Scripts\pythonw.exe -m spiritpal.settings_ui
