# 零伴 ZeroPal：把游戏内 mod 装进《影之刃零》（需要先装好 PBZ 专用 UE4SS）
param([string]$GameDir = "")
$ErrorActionPreference = "Stop"
# 从 PowerShell 7 里启动 5.1 时会带来 7 的模块路径，Get-CimInstance 这些命令就找不到：换回系统自己的
if ($PSVersionTable.PSVersion.Major -lt 6) { $env:PSModulePath = [Environment]::GetEnvironmentVariable("PSModulePath", "Machine") }
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Find-Game {
    $roots = @()
    foreach ($k in @("HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam")) {
        try { $p = (Get-ItemProperty $k -ErrorAction Stop); if ($p.SteamPath) { $roots += $p.SteamPath }; if ($p.InstallPath) { $roots += $p.InstallPath } } catch {}
    }
    $libs = @()
    foreach ($r in $roots) {
        $vdf = Join-Path $r "steamapps\libraryfolders.vdf"
        if (Test-Path $vdf) {
            foreach ($m in [regex]::Matches((Get-Content $vdf -Raw), '"path"\s+"([^"]+)"')) { $libs += $m.Groups[1].Value.Replace("\\\\", "\") }
        }
        $libs += $r
    }
    foreach ($l in ($libs | Select-Object -Unique)) {
        foreach ($n in @("PBZ", "Phantom Blade Zero", "PhantomBladeZero")) {
            $c = Join-Path $l "steamapps\common\$n"
            if (Test-Path (Join-Path $c "ProjectPBZ")) { return $c }
        }
    }
    return $null
}

if (-not $GameDir) { $GameDir = Find-Game }
if (-not $GameDir -or -not (Test-Path (Join-Path $GameDir "ProjectPBZ"))) {
    Write-Host "没自动找到游戏目录。请把游戏根目录（里面有 ProjectPBZ 和 platform 文件夹）拖到 install_mod.bat 上，或运行：" -ForegroundColor Yellow
    Write-Host '  powershell -ExecutionPolicy Bypass -File install_mod.ps1 -GameDir "D:\SteamLibrary\steamapps\common\PBZ"'
    exit 1
}
Write-Host "游戏目录：$GameDir"

$exeDir = $null
foreach ($p in @("platform\steam", "platform\wegame")) {
    $d = Join-Path $GameDir $p
    if (Test-Path (Join-Path $d "PBZ.exe")) { $exeDir = $d; break }
}
if (-not $exeDir) { Write-Host "没找到 platform\steam\PBZ.exe，目录不对？" -ForegroundColor Red; exit 1 }

$mods = Join-Path $exeDir "ue4ss\Mods"
if (-not (Test-Path $mods)) {
    Write-Host "还没装 UE4SS（$mods 不存在）。" -ForegroundColor Red
    Write-Host "请先按 docs\安装说明.md 第 1 步安装 PBZ 专用 UE4SS，再运行本脚本。"
    exit 1
}

$src = Join-Path $PSScriptRoot "game-mod\ue4ss\Mods\SpiritPal"
$dst = Join-Path $mods "SpiritPal"
if (Test-Path $dst) {
    # 保留用户改过的 config.lua
    $cfg = Join-Path $dst "Scripts\config.lua"
    if (Test-Path $cfg) { Copy-Item $cfg "$cfg.bak" -Force; Write-Host "已备份你的 config.lua → config.lua.bak" }
}
New-Item -ItemType Directory -Force -Path $dst | Out-Null
Copy-Item -Path (Join-Path $src "*") -Destination $dst -Recurse -Force
New-Item -ItemType Directory -Force -Path (Join-Path $dst "runtime") | Out-Null

$modsTxt = Join-Path $mods "mods.txt"
$lines = @()
if (Test-Path $modsTxt) { $lines = @(Get-Content $modsTxt -Encoding UTF8 | ForEach-Object { $_.TrimStart([char]0xFEFF) }) }
$lines = $lines | Where-Object { $_ -notmatch '^\s*SpiritPal\s*:' }
$out = @(); $inserted = $false
foreach ($l in $lines) {
    if (-not $inserted -and $l -match '^\s*Keybinds\s*:') { $out += "SpiritPal : 1"; $inserted = $true }
    $out += $l
}
if (-not $inserted) { $out += "SpiritPal : 1"; if (-not ($lines -match '^\s*Keybinds\s*:')) { $out += "Keybinds : 1" } }
[System.IO.File]::WriteAllLines($modsTxt, [string[]]$out, (New-Object System.Text.UTF8Encoding($false)))  # 不带 BOM，UE4SS 才认
Write-Host "已安装到：$dst" -ForegroundColor Green

# 精细模型包（奥瑞莉、薇莉瑟、Yolumo）：model-packs\ 里的 .pak/.utoc/.ucas 复制到 Paks\~mods
$packSrc = Join-Path $PSScriptRoot "model-packs"
$packs = @(Get-ChildItem $packSrc -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^zzz_ZeroPal_.+_P\.(pak|utoc|ucas)$' })
if ($packs.Count) {
    $packDst = Join-Path $GameDir "ProjectPBZ\Content\Paks\~mods"
    New-Item -ItemType Directory -Force -Path $packDst | Out-Null
    try {
        $packs | ForEach-Object { Copy-Item $_.FullName -Destination $packDst -Force }
        Write-Host "已装精细模型包：$($packs.Count) 个文件 → $packDst" -ForegroundColor Green
    } catch {
        Write-Host "精细模型包没复制成功（游戏开着时文件会被占用）。退出游戏后再双击一次 install_mod.bat。" -ForegroundColor Yellow
        $packFail = $true
    }
} else {
    Write-Host "没有精细模型包，先用简单模型。想要奥瑞莉等精细模型：下载模型包，解压到 model-packs 文件夹，再双击 install_mod.bat。" -ForegroundColor Yellow
}
Write-Host "mods.txt 已启用 SpiritPal。启动游戏、读档，大约 2 秒后精灵就会出现在你右肩旁边。"
if ($packFail) { exit 1 }
exit 0
