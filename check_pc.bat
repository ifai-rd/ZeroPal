@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install\install.ps1" -CheckOnly -GameDir "%~1"
pause
