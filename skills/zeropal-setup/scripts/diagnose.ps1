# ZeroPal（零伴）环境诊断：只读，不改任何文件。最后会列出「下一步」该运行什么。
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File skills\zeropal-setup\scripts\diagnose.ps1 [-GameDir "D:\...\PBZ"]
param([string]$GameDir = "")
$ErrorActionPreference = "Continue"
# 从 PowerShell 7 里启动 5.1 时会带来 7 的模块路径，Get-CimInstance 这些命令就找不到：换回系统自己的
if ($PSVersionTable.PSVersion.Major -lt 6) { $env:PSModulePath = [Environment]::GetEnvironmentVariable("PSModulePath", "Machine") }
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..\..")
$Info = [ordered]@{}
$NA = "查不到（权限不够）"   # 只读沙箱里系统查询会失败，别显示成 0 或「没有」
$Next = New-Object System.Collections.Generic.List[string]
$Installer = "powershell -NoProfile -ExecutionPolicy Bypass -File tools\install\install.ps1 -Yes"
$fix = @{ mod = $false; model = $false; companion = $false; voice = $false }
function Say($k, $v) { $Info[$k] = $v; Write-Host ("{0,-14} {1}" -f $k, $v) }
function Tail($path, $n) {
    if (Test-Path $path) { Get-Content $path -Tail $n -Encoding UTF8 -ErrorAction SilentlyContinue | ForEach-Object { if ($_.Length -gt 200) { $_.Substring(0, 200) + "…" } else { $_ } } } else { @() }
}

Write-Host "== 电脑 =="
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
Say "系统" ($(if ($os) { "{0} {1}" -f $os.Caption, $os.BuildNumber } else { $NA }))
Say "内存GB" ($(if ($os) { [math]::Round($os.TotalVisibleMemorySize / 1MB, 1) } else { $NA }))
$cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1
Say "CPU" ($(if ($cpu) { "{0}（{1} 线程）" -f $cpu.Name.Trim(), $cpu.NumberOfLogicalProcessors } else { $NA }))
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    $g = (& nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader,nounits | Select-Object -First 1) -split ",\s*"
    Say "显卡" $g[0]
    Say "显存MB" ("总 {0}，已用 {1}" -f $g[1], $g[2])
    $Info["vram_total_mb"] = [int]$g[1]
} else {
    $v = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Select-Object -First 1
    Say "显卡" ("{0}（没有 nvidia-smi，显存未知）" -f $v.Name)
    $Info["vram_total_mb"] = $null
}
$freeC = (Get-PSDrive C -ErrorAction SilentlyContinue).Free
Say "C盘剩余GB" ($(if ($freeC) { [math]::Round($freeC / 1GB, 1) } else { $NA }))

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
$exeDir = $null; $live = $false
if ($GameDir) {
    foreach ($p in @("platform\steam", "platform\wegame")) { if (Test-Path (Join-Path $GameDir "$p\PBZ.exe")) { $exeDir = Join-Path $GameDir $p; break } }
}
$gameOn = [bool](Get-Process PBZ -ErrorAction SilentlyContinue)
if ($exeDir) {
    # 游戏里的 mod 每秒都写 state.json：只读沙箱看不到进程时，靠它判断游戏开没开
    $sf = Get-Item (Join-Path $exeDir "ue4ss\Mods\SpiritPal\runtime\state.json") -ErrorAction SilentlyContinue
    $live = [bool]($sf -and ((Get-Date) - $sf.LastWriteTime).TotalSeconds -lt 10)
}
if ($live) { $gameOn = $true }
Say "游戏在运行" ($(if (-not $gameOn -and -not $os) { $NA } else { $gameOn }))
if (-not $exeDir) { $Next.Add("问玩家游戏装在哪（Steam 里右键游戏 → 管理 → 浏览本地文件），后面的命令都加上 -GameDir 那个目录") | Out-Null }
if ($exeDir) {
    $ue = (Test-Path (Join-Path $exeDir "dwmapi.dll")) -and (Test-Path (Join-Path $exeDir "ue4ss"))
    Say "UE4SS" ($(if ($ue) { "已装" } else { "没装" }))
    if (-not $ue) { $fix.mod = $true }
    $modDir = Join-Path $exeDir "ue4ss\Mods\SpiritPal"
    $modsTxt = Join-Path $exeDir "ue4ss\Mods\mods.txt"
    # mod 文件夹里有 enabled.txt 时，UE4SS 不看 mods.txt 也会加载它
    $enabled = (Test-Path (Join-Path $modDir "enabled.txt")) -or ((Test-Path $modsTxt) -and ((Get-Content $modsTxt -Raw) -match "(?m)^\s*SpiritPal\s*:\s*1"))
    $ver = ""
    if (Test-Path "$modDir\Scripts\main.lua") { $m = Select-String -Path "$modDir\Scripts\main.lua" -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1; if ($m) { $ver = $m.Matches[0].Groups[1].Value } }
    Say "零伴mod" ($(if (Test-Path $modDir) { "已装 v$ver，" + $(if ($enabled) { "已启用" } else { "mods.txt 里没启用" }) } else { "没装" }))
    $here = Select-String -Path (Join-Path $Root "game-mod\ue4ss\Mods\SpiritPal\Scripts\main.lua") -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1
    if ($here) { $here = $here.Matches[0].Groups[1].Value }
    if (-not $enabled -or -not $ver -or ($here -and $here -ne $ver)) { $fix.mod = $true }
    $packs = @(Get-ChildItem (Join-Path $GameDir "ProjectPBZ\Content\Paks\~mods") -Filter "zzz_ZeroPal_*_P.ucas" -ErrorAction SilentlyContinue | ForEach-Object { $_.Name -replace '^zzz_ZeroPal_|_P\.ucas$', '' })
    Say "精细模型包" ($(if ($packs) { $packs -join ", " } else { "没装（没有也能用，会显示简单模型）" }))
    if (-not $packs) { $fix.mod = $true }
    $state = Join-Path $modDir "runtime\state.json"
    if (Test-Path $state) {
        $age = [int]((Get-Date) - (Get-Item $state).LastWriteTime).TotalSeconds
        Say "游戏内mod" ($(if ($age -lt 10) { "正在运行（state.json $age 秒前刚写过）" } else { "现在没在运行（state.json 上次写是 $age 秒前）" }))
        $Info["mod_live"] = ($age -lt 10)
    } else { Say "游戏内mod" "还没运行过（进游戏读档后才会有 state.json）"; $Info["mod_live"] = $false }
    $Info["runtime_dir"] = Join-Path $modDir "runtime"
    $ueLog = Tail (Join-Path $exeDir "ue4ss\UE4SS.log") 400 | Where-Object { $_ -match "SpiritPal" } | Select-Object -Last 5
    if ($ueLog) { Write-Host "UE4SS.log 里的零伴记录："; $ueLog | ForEach-Object { Write-Host "  $_" } }
    $spLog = Tail (Join-Path $modDir "runtime\spiritpal.log") 15
    if ($spLog) { Write-Host "spiritpal.log 最后几行："; $spLog | ForEach-Object { Write-Host "  $_" } }
}

Write-Host "`n== 陪伴程序 =="
$py = Get-Command py -ErrorAction SilentlyContinue
Say "Python" ($(if ($py) { ((& py -0p 2>$null) -join "; ") } else { "没装（需要 3.12）" }))
$venv = Join-Path $Root "companion\.venv\Scripts\python.exe"
Say "依赖环境" ($(if (Test-Path $venv) { "已装（companion\.venv）" } else { "没装" }))
if (-not (Test-Path $venv)) { $fix.companion = $true }
$kokoro = Test-Path (Join-Path $(if ($env:HF_HOME) { $env:HF_HOME } else { Join-Path $HOME ".cache\huggingface" }) "hub\models--hexgrad--Kokoro-82M-v1.1-zh\snapshots")
$en = Test-Path (Join-Path $Root "companion\.venv\Lib\site-packages\en_core_web_sm")   # Kokoro 念英文要用的小模型
$sense = [bool](Get-ChildItem $(if ($env:MODELSCOPE_CACHE) { $env:MODELSCOPE_CACHE } else { Join-Path $HOME ".cache\modelscope" }) -Recurse -Filter "model.pt" -ErrorAction SilentlyContinue | Where-Object { $_.FullName -match "SenseVoice" })
Say "语音模型" ("合成 Kokoro：{0}；识别 SenseVoice：{1}" -f $(if (-not $kokoro) { "没下载" } elseif (-not $en) { "差一个念英文的小模型" } else { "已下载" }), $(if ($sense) { "已下载" } else { "没下载" }))
if (-not $kokoro -or -not $en -or -not $sense) { $fix.voice = $true }
$comp = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "-m\s+spiritpal(\s|$)" -and $_.CommandLine -notmatch "--(check|prepare|install)" })
# 别的文件夹里的零伴也开着：她会说两遍，而且玩家用的不是这一份
$other = @($comp | Where-Object { $_.ExecutablePath -match "\\companion\\\.venv\\" -and -not $_.ExecutablePath.StartsWith("$Root\", [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { $_.ExecutablePath -replace "\\companion\\\.venv\\.*$", "" } | Select-Object -Unique)
if ($other) { Say "别处的零伴" ("也开着：" + ($other -join "；") + "。同时开两份她会说两遍，只留一份") }
if ($other -and -not ($comp | Where-Object { "$($_.ExecutablePath)".StartsWith("$Root\", [StringComparison]::OrdinalIgnoreCase) })) { $comp = @() }   # 开着的都是别处的，这一份没开
# 桌面图标和开始菜单：在不在，打开的是不是这一份
$bat = Join-Path $Root "companion\settings.bat"
$noLink = $true; $linkElse = ""; $seen = @()
foreach ($p in @(@("桌面", "Desktop", "零伴 ZeroPal.lnk"), @("开始菜单", "Programs", "零伴 ZeroPal\零伴 ZeroPal.lnk"))) {
    $dir = [Environment]::GetFolderPath($p[1])
    $f = $(if ($dir) { Join-Path $dir $p[2] } else { "" })
    if ($f -and (Test-Path -LiteralPath $f)) {
        $noLink = $false; $to = ""
        try { $to = (New-Object -ComObject WScript.Shell).CreateShortcut($f).TargetPath } catch {}
        if ($to -and $to -ne $bat) { $linkElse = $to; $seen += "$($p[0])有，但打开的是 $to" } else { $seen += "$($p[0])有" }
    } else { $seen += "$($p[0])没有" }
}
Say "快捷方式" (($seen -join "，") + "（重新建：install.ps1 -Yes -Step shortcut）")
$logAll = Tail (Join-Path $Root "companion\spiritpal.log") 3000
$ready = [bool]($logAll | Where-Object { $_ -match "准备就绪" })
# 陪伴程序开着时一直锁着 spiritpal.lock 的第一个字节：看不到进程的沙盒里，靠读不读得出来判断
$locked = $false
$lock = Join-Path $Root "companion\spiritpal.lock"
if (-not $os -and (Test-Path $lock)) {
    try { $fs = [IO.File]::Open($lock, "Open", "Read", "ReadWrite"); try { [void]$fs.ReadByte() } finally { $fs.Dispose() } } catch { $locked = $true }
}
$linked = [bool]($logAll | Where-Object { $_ -match "已连上游戏" })
Say "陪伴程序在运行" ($(if (-not $comp -and -not $locked) { "没有" } elseif ($ready) { "在运行，准备就绪" + $(if ($linked) { "，连上过游戏" } else { "，还没连上游戏" }) } else { "在运行，还在加载" }))
$local = Join-Path $Root "companion\config.local.toml"
$eng = [regex]::Match($(if (Test-Path $local) { Get-Content $local -Raw -Encoding UTF8 } else { "" }), '(?m)^\s*engine\s*=\s*"(kokoro|gptsovits|sapi|piper|none)"').Groups[1].Value
Say "声音引擎" ($(if ($eng) { $eng } else { "kokoro（默认）" }))
$gsv = @(Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | ForEach-Object { Get-ChildItem $_.Root -Directory -Filter "GPT-SoVITS*" -ErrorAction SilentlyContinue } | Where-Object { Test-Path (Join-Path $_.FullName "api_v2.py") } | ForEach-Object { $_.FullName })
$gdir = [regex]::Match($(if (Test-Path $local) { Get-Content $local -Raw -Encoding UTF8 } else { "" }), "(?m)^\s*dir\s*=\s*[`"']([^`"']+)[`"']").Groups[1].Value.Replace('\\', '\')   # 设置里选的文件夹
if ($gdir -and (Test-Path (Join-Path $gdir "api_v2.py")) -and $gsv -notcontains $gdir) { $gsv = @($gdir) + $gsv }
Say "GPT-SoVITS" ($(if ($gsv) { "已有：" + ($gsv -join "；") } else { "各盘根目录没找到（可选，不装也能用）" }))
Say "本地配置" ($(if (Test-Path $local) { "有 config.local.toml" } else { "无（全部默认）" }))
$model = "qwen3.5:4b"
foreach ($f in @((Join-Path $Root "companion\config.toml"), $local)) {
    if (Test-Path $f) { $m = Select-String -Path $f -Pattern '^\s*model\s*=\s*"([^"]+)"' | Where-Object { $_.Line -notmatch "Qwen/" } | Select-Object -First 1; if ($m) { $model = $m.Matches[0].Groups[1].Value } }
}
$cfgText = $(if (Test-Path $local) { Get-Content $local -Raw -Encoding UTF8 } else { "" })
$prov = [regex]::Match($cfgText, '(?m)^\s*provider\s*=\s*"([^"]+)"').Groups[1].Value
$llmOff = $cfgText -match '(?ms)^\s*\[llm\][^\[]*?^\s*enabled\s*=\s*false'
$needOllama = (-not $llmOff) -and (-not $prov -or $prov -eq "ollama")
Say "当前大模型" ($(if ($llmOff) { "关着（省显卡模式）" } elseif ($needOllama) { $model } else { "$prov（不用 Ollama）" }))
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
$sizes = @{ "qwen3.5:2b" = "2～3 GB"; "qwen3.5:4b" = "约 3.4 GB"; "qwen3.5:9b" = "约 6.6 GB" }
$ol = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ol) { $cand = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"; if (Test-Path $cand) { $ol = $cand } }
if ($ol) {
    $names = @(Get-OllamaModels)
    Say "Ollama模型" ($(if ($names) { $names -join ", " } else { "一个都没有" }))
    Say "模型已下载" ($names -contains $model)
    if ($needOllama -and $names -notcontains $model) {
        if ($names -and $cfgText -match '(?m)^\s*model\s*=') { $Next.Add("设置里选的大模型是 $model，但没下载。告诉玩家，让他选：把 companion\config.local.toml 的 [llm] model 改成已有的 $($names -join ' 或 ')（马上能用），或者下载它（$(if ($sizes[$model]) { $sizes[$model] } else { "几 GB" })，$Installer -Step model -Model $model）") | Out-Null }
        else { $fix.model = $true }
    }
    try {
        $ps = (Invoke-RestMethod "http://127.0.0.1:11434/api/ps" -TimeoutSec 3 -ErrorAction Stop).models
        if ($ps) { Say "显存里的模型" (($ps | ForEach-Object { $_.name }) -join ", ") }
    } catch { Say "Ollama服务" "没在运行（陪伴程序启动时会自动拉起）" }
} else {
    Say "Ollama" "没装"
    if ($needOllama) { $fix.model = $true }
}
$cLog = Tail (Join-Path $Root "companion\spiritpal.log") 400 | Where-Object { $_ -match "ERROR|WARNING|失败|错误|Traceback" -and $_ -notmatch "trust_remote_code" } | Select-Object -Last 8
if ($cLog) { Write-Host "陪伴程序最近的报错："; $cLog | ForEach-Object { Write-Host "  $_" } }
if ($eng -eq "gptsovits") {
    if (-not $gsv) { Write-Host "声音选了 GPT-SoVITS，但没找到它：重新装，或在设置页“声音”里点“已经装过，选文件夹”。这期间用默认声音说话" }
    $gLog = Join-Path $Root "companion\gsv_server.log"
    if (($cLog -match "GPT-SoVITS|gptsovits") -and (Test-Path $gLog)) { Write-Host "GPT-SoVITS 服务最后几行（companion\gsv_server.log）："; Get-Content $gLog -Tail 8 -Encoding Default | ForEach-Object { Write-Host "  $_" } }
}

Write-Host "`n== 建议的大模型 =="
$vr = $Info["vram_total_mb"]
$rec = if ($null -eq $vr) { "qwen3.5:2b（没有 N 卡，用 CPU 跑会慢；想聊得顺就用远程 AI，见 docs\配置说明.md）" } elseif ($vr -ge 15000) { "qwen3.5:9b" } elseif ($vr -ge 7500) { "qwen3.5:4b" } else { "qwen3.5:2b" }
Say "推荐" $rec

Write-Host "`n== 下一步 =="
if ($fix.mod -and $exeDir) {
    if ($gameOn) { $Next.Add("请玩家先退出游戏") | Out-Null }
    $Next.Add("$Installer -Step mod") | Out-Null
}
if ($fix.model) { $Next.Add("$Installer -Step model") | Out-Null }
if ($fix.companion) { $Next.Add("$Installer -Step companion") | Out-Null }
if ($fix.voice) { $Next.Add("$Installer -Step voice") | Out-Null }
if (-not $Next.Count) {
    if (-not $comp -and -not $locked) { $Next.Add("都装好了，但陪伴程序没开（已确认）。她不说话、听不到你就是因为这个，不用再查别的。启动它：Start-Process companion\start.bat，或请玩家双击桌面上的「零伴 ZeroPal」图标，点「运行」") | Out-Null }
    if (-not $Info["mod_live"]) { $Next.Add("请玩家启动游戏并读档（显示模式选「无边框窗口」），再运行一次这个诊断") | Out-Null }
    if (($comp -or $locked) -and $Info["mod_live"]) { $Next.Add("都在运行。请玩家按住 `` 键（Esc 下面）说一句话试试；还有问题就按现象查 docs\排错.md") | Out-Null }
}
if ((Test-Path $venv) -and ($noLink -or $linkElse)) { $Next.Add("$Installer -Step shortcut（$(if ($noLink) { "桌面和开始菜单都还没有零伴的图标" } else { "图标打开的是别处的零伴，先问玩家要用哪一份" })）") | Out-Null }
$n = 0; $Next | ForEach-Object { $n++; Write-Host "$n. $_" }
$Info["next"] = @($Next)

Write-Host "`n== JSON =="
$Info | ConvertTo-Json -Compress
