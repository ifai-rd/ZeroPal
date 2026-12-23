@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==== 零伴 ZeroPal 陪伴程序：安装依赖 ====
rem An AI agent sandbox may leave this folder marked low-integrity; pip then hangs. Raise it first, like start.bat does.
for %%i in ("%~dp0.." "%~dp0.") do icacls "%%~fi" /setintegritylevel "(OI)(CI)M" >nul 2>nul
where py >nul 2>nul
if errorlevel 1 (
  echo 没找到 Python 3.12。
  if defined SPIRITPAL_NO_PAUSE goto :nopython
  where winget >nul 2>nul
  if errorlevel 1 goto :nopython
  choice /c YN /m "要我用 Windows 自带的 winget 自动安装 Python 3.12 吗（约 30MB）"
  if errorlevel 2 goto :nopython
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  if errorlevel 1 goto :nopython
  echo.
  echo Python 装好了。请关掉这个窗口，再双击一次 setup.bat 继续。
  pause & exit /b 0
)
if not exist .venv (
  py -3.12 -m venv .venv 2>nul || py -3.11 -m venv .venv 2>nul || py -3 -m venv .venv
)
call .venv\Scripts\activate.bat

rem Pick the faster package index (PyPI or the Tencent mirror) unless PIP_INDEX_URL is already set.
if not defined PIP_INDEX_URL (
  for /f %%i in ('powershell -NoProfile -NonInteractive -InputFormat None -Command "$u=@('https://pypi.org/simple/','https://mirrors.cloud.tencent.com/pypi/simple/'); $best=$u[0]; $t=99; foreach($x in $u){ $s=[Diagnostics.Stopwatch]::StartNew(); try { Invoke-WebRequest ($x+'pip/') -UseBasicParsing -TimeoutSec 6 | Out-Null; if($s.Elapsed.TotalSeconds -lt $t){$t=$s.Elapsed.TotalSeconds; $best=$x} } catch {} }; $best"') do set "PIP_INDEX_URL=%%i"
)
echo 下载源：%PIP_INDEX_URL%
python -m pip install --upgrade pip
echo [ZeroPal] 正在装依赖。最后一步 Installing 约 5 分钟没有新输出是正常的，不要关窗口
pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo 有依赖装失败了。再双击一次 setup.bat 会接着装；还不行看 docs\排错.md 的“下载失败”。
  if not defined SPIRITPAL_NO_PAUSE pause
  exit /b 1
)
rem English word model for the Kokoro voice, bundled because GitHub is often unreachable. The program retries it if this fails.
for %%f in (..\vendor\en_core_web_sm-*.whl) do pip install --no-deps --no-index "%%f"
rem Desktop and Start menu shortcuts. A failure here does not matter.
powershell -NoProfile -NonInteractive -InputFormat None -ExecutionPolicy Bypass -File "%~dp0..\tools\install\shortcut.ps1"
rem install.bat picks the model by GPU and passes it in SPIRITPAL_MODEL; none = no local model.
if not defined SPIRITPAL_MODEL set "SPIRITPAL_MODEL=qwen3.5:4b"
if /i "%SPIRITPAL_MODEL%"=="none" goto :check
rem Offer to pull the model if it is missing. Look on disk: "ollama list" in a pipe hangs when the service is not running.
set "OLLAMA_DIR=%OLLAMA_MODELS%"
if not defined OLLAMA_DIR set "OLLAMA_DIR=%USERPROFILE%\.ollama\models"
if defined SPIRITPAL_NO_PAUSE goto :check
where ollama >nul 2>nul
if not errorlevel 1 (
  if not exist "%OLLAMA_DIR%\manifests\registry.ollama.ai\library\%SPIRITPAL_MODEL::=\%" (
    echo.
    echo 还没有大模型 %SPIRITPAL_MODEL%（4b 约 3.4GB，12GB 显存的显卡边玩边聊最稳）。
    choice /c YN /m "现在下载吗"
    if not errorlevel 2 ollama pull %SPIRITPAL_MODEL%
  )
)
echo.
:check
echo ==== 检查环境 ====
python -m spiritpal --check
if errorlevel 1 (
  echo.
  echo 依赖装好了，但上面打 ✗ 的项还要处理，办法见 docs\排错.md。
  if not defined SPIRITPAL_NO_PAUSE pause
  exit /b 3
)
echo.
echo 装好了！双击桌面上的“零伴 ZeroPal”启动（没有图标就双击 start.bat）；想换形象、声音、性格，启动后再双击一次图标，就是设置。
if not defined SPIRITPAL_NO_PAUSE pause
exit /b 0

:nopython
echo 请先手动安装 Python 3.12：https://www.python.org/downloads/
echo 国内打不开就用镜像：https://registry.npmmirror.com/binary.html?path=python/3.12.10/ 下载 python-3.12.10-amd64.exe
echo 安装时一定要勾选 Add python.exe to PATH，装完再双击 setup.bat。
if not defined SPIRITPAL_NO_PAUSE pause
exit /b 1
