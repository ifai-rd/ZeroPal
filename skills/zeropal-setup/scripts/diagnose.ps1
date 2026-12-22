# ZeroPal（零伴）环境诊断：只读，不改任何文件。
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File skills\zeropal-setup\scripts\diagnose.ps1 [-GameDir "D:\...\PBZ"]
param([string]$GameDir = "")
$ErrorActionPreference = "Continue"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..\..")
$R = [ordered]@{}
function Say($k, $v) { $R[$k] = $v; Write-Host ("{0,-14} {1}" -f $k, $v) }
function Tail($path, $n) {
    if (Test-Path $path) { Get-Content $path -Tail $n -Encoding UTF8 -ErrorAction SilentlyContinue } else { @() }
}

Write-Host "== 电脑 =="
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
Say "系统" ("{0} {1}" -f $os.Caption, $os.BuildNumber)
Say "内存GB" ([math]::Round($os.TotalVisibleMemorySize / 1MB, 1))
$cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1
Say "CPU" ("{0}（{1} 线程）" -f $cpu.Name.Trim(), $cpu.NumberOfLogicalProcessors)
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    $g = (& nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader,nounits | Select-Object -First 1) -split ",\s*"
    Say "显卡" $g[0]
    Say "显存MB" ("总 {0}，已用 {1}" -f $g[1], $g[2])
    $R["vram_total_mb"] = [int]$g[1]
} else {
    $v = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Select-Object -First 1
    Say "显卡" ("{0}（没有 nvidia-smi，显存未知）" -f $v.Name)
    $R["vram_total_mb"] = $null
}
$freeC = (Get-PSDrive C -ErrorAction SilentlyContinue).Free
Say "C盘剩余GB" ([math]::Round($freeC / 1GB, 1))

Write-Host "`n== 游戏 =="
if (-not $GameDir) {
    $roots = @()
    foreach ($k in @("HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam")) {
        try { $p = Get-ItemProperty $k -ErrorAction Stop; if ($p.SteamPath) { $roots += $p.SteamPath }; if ($p.InstallPath) { $roots += $p.InstallPath } } catch {}
    }
    $libs = @()
    foreach ($r in $roots) {
        $vdf = Join-Path $r "steamapps\libraryfolders.vdf"
        if (Test-Path $vdf) { foreach ($m in [regex]::Matches((Get-Content $vdf -Raw), '"path"\s+"([^"]+)"')) { $libs += $m.Groups[1].Value.Replace('\\', '\') } }
        $libs += $r
    }
    foreach ($l in ($libs | Select-Object -Unique)) {
        foreach ($n in @("PBZ", "Phantom Blade Zero", "PhantomBladeZero")) {
            $c = Join-Path $l "steamapps\common\$n"
            if (Test-Path (Join-Path $c "ProjectPBZ")) { $GameDir = $c; break }
        }
        if ($GameDir) { break }
    }
}
Say "游戏目录" ($(if ($GameDir) { $GameDir } else { "没找到（可用 -GameDir 指定）" }))
$exeDir = $null
if ($GameDir) {
    foreach ($p in @("platform\steam", "platform\wegame")) { if (Test-Path (Join-Path $GameDir "$p\PBZ.exe")) { $exeDir = Join-Path $GameDir $p; break } }
}
Say "游戏在运行" ([bool](Get-Process PBZ -ErrorAction SilentlyContinue))
if ($exeDir) {
    $ue = (Test-Path (Join-Path $exeDir "dwmapi.dll")) -and (Test-Path (Join-Path $exeDir "ue4ss"))
    Say "UE4SS" ($(if ($ue) { "已装" } else { "没装（见技能说明 2.1）" }))
    $modDir = Join-Path $exeDir "ue4ss\Mods\SpiritPal"
    $modsTxt = Join-Path $exeDir "ue4ss\Mods\mods.txt"
    $enabled = (Test-Path $modsTxt) -and ((Get-Content $modsTxt -Raw) -match "(?m)^\s*SpiritPal\s*:\s*1")
    $ver = ""
    if (Test-Path "$modDir\Scripts\main.lua") { $m = Select-String -Path "$modDir\Scripts\main.lua" -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1; if ($m) { $ver = $m.Matches[0].Groups[1].Value } }
    Say "零伴mod" ($(if (Test-Path $modDir) { "已装 v$ver，" + $(if ($enabled) { "已启用" } else { "mods.txt 里没启用" }) } else { "没装（运行 install_mod.bat）" }))
    $R["runtime_dir"] = Join-Path $modDir "runtime"
    $ueLog = Tail (Join-Path $exeDir "ue4ss\UE4SS.log") 400 | Where-Object { $_ -match "SpiritPal" } | Select-Object -Last 5
    if ($ueLog) { Write-Host "UE4SS.log 里的零伴记录："; $ueLog | ForEach-Object { Write-Host "  $_" } }
    $spLog = Tail (Join-Path $modDir "runtime\spiritpal.log") 15
    if ($spLog) { Write-Host "spiritpal.log 最后几行："; $spLog | ForEach-Object { Write-Host "  $_" } }
}

Write-Host "`n== 陪伴程序 =="
$py = Get-Command py -ErrorAction SilentlyContinue
Say "Python" ($(if ($py) { ((& py -0p 2>$null) -join "; ") } else { "没装（需要 3.12）" }))
$venv = Join-Path $Root "companion\.venv\Scripts\python.exe"
Say "依赖环境" ($(if (Test-Path $venv) { "已装（companion\.venv）" } else { "没装（运行 companion\setup.bat）" }))
$local = Join-Path $Root "companion\config.local.toml"
Say "本地配置" ($(if (Test-Path $local) { "有 config.local.toml" } else { "无（全部默认）" }))
$model = "qwen3.5:4b"
foreach ($f in @((Join-Path $Root "companion\config.toml"), $local)) {
    if (Test-Path $f) { $m = Select-String -Path $f -Pattern '^\s*model\s*=\s*"([^"]+)"' | Where-Object { $_.Line -notmatch "Qwen/" } | Select-Object -First 1; if ($m) { $model = $m.Matches[0].Groups[1].Value } }
}
Say "当前大模型" $model
function Get-OllamaModels {
    # 不能用 ollama list：服务没开时它会拉起后台服务，服务占着输出管道，脚本就一直等下去
    try {
        $r = Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 -ErrorAction Stop
        return @($r.models | ForEach-Object { $_.name } | Where-Object { $_ })
    } catch {}
    $dir = $(if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $HOME ".ollama/models" })
    $lib = Join-Path $dir "manifests/registry.ollama.ai/library"
    return @(Get-ChildItem $lib -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $n = $_.Name; Get-ChildItem $_.FullName -File -ErrorAction SilentlyContinue | ForEach-Object { "${n}:$($_.Name)" } })
}
$ol = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ol) { $cand = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"; if (Test-Path $cand) { $ol = $cand } }
if ($ol) {
    $names = @(Get-OllamaModels)
    Say "Ollama模型" ($(if ($names) { $names -join ", " } else { "一个都没有" }))
    Say "模型已下载" ($names -contains $model)
    try {
        $ps = (Invoke-RestMethod "http://127.0.0.1:11434/api/ps" -TimeoutSec 3 -ErrorAction Stop).models
        if ($ps) { Say "显存里的模型" (($ps | ForEach-Object { $_.name }) -join ", ") }
    } catch { Say "Ollama服务" "没在运行（陪伴程序启动时会自动拉起）" }
} else {
    Say "Ollama" "没装（winget install -e --id Ollama.Ollama）"
}
$cLog = Tail (Join-Path $Root "companion\spiritpal.log") 400 | Where-Object { $_ -match "ERROR|WARNING|失败|错误|Traceback" } | Select-Object -Last 8
if ($cLog) { Write-Host "陪伴程序最近的报错："; $cLog | ForEach-Object { Write-Host "  $_" } }

Write-Host "`n== 建议的大模型 =="
$vr = $R["vram_total_mb"]
$rec = if ($null -eq $vr) { "qwen3.5:2b（没有 N 卡，用 CPU 跑）" } elseif ($vr -ge 15000) { "qwen3.5:9b" } elseif ($vr -ge 7500) { "qwen3.5:4b" } else { "qwen3.5:2b" }
Say "推荐" $rec

Write-Host "`n== JSON =="
$R | ConvertTo-Json -Compress
