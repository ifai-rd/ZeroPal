# 建快捷方式：桌面上一个「零伴 ZeroPal」（没开时启动，开着时再双击就打开设置，见 companion\spiritpal\summon.py），开始菜单里「零伴 ZeroPal」文件夹（启动、设置）。
# setup.bat 装完依赖会自动运行；玩家也可以双击根目录的 create_shortcut.bat（带 -Force）重新建。
# 不带 -Force 时，玩家自己删掉的桌面图标不会再冒出来：开始菜单里已经有了，就说明以前建过。
# -Desktop、-StartMenu 只给测试用。建不成不算安装失败，只提醒一句。
param([switch]$Force, [string]$Desktop = [Environment]::GetFolderPath("Desktop"),
      [string]$StartMenu = [Environment]::GetFolderPath("Programs"))
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$Companion = (Resolve-Path (Join-Path $PSScriptRoot "..\..\companion")).Path
$Icon = Join-Path $Companion "zeropal.ico"

function New-Link($file, $bat, $about) {
    # 先用英文名存到临时文件夹再改名：有的系统上直接存中文文件名会失败
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("zeropal_{0}.lnk" -f [guid]::NewGuid().ToString("N"))
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($tmp)
    $s.TargetPath = Join-Path $Companion $bat
    $s.WorkingDirectory = $Companion
    $s.IconLocation = "$Icon,0"
    $s.Description = $about
    $s.Save()
    New-Item -ItemType Directory -Force -Path (Split-Path $file) | Out-Null
    Move-Item -LiteralPath $tmp -Destination $file -Force
}

try {
    $deskLink = Join-Path $Desktop "零伴 ZeroPal.lnk"
    $menu = Join-Path $StartMenu "零伴 ZeroPal"
    $before = Test-Path -LiteralPath (Join-Path $menu "零伴 ZeroPal.lnk")
    $onDesk = $Force -or -not $before -or (Test-Path -LiteralPath $deskLink)
    if ($onDesk) { New-Link $deskLink "start.bat" "启动零伴；已经开着时打开设置" }
    New-Link (Join-Path $menu "零伴 ZeroPal.lnk") "start.bat" "启动零伴；已经开着时打开设置"
    New-Link (Join-Path $menu "零伴设置.lnk") "settings.bat" "换形象、声音、性格"
    if ($onDesk) { Write-Host "[快捷方式] 桌面上有「零伴 ZeroPal」图标了，开始菜单里也有。双击启动；开着时再双击就是设置" }
    else { Write-Host "[快捷方式] 开始菜单里的「零伴 ZeroPal」已更新。桌面图标以前删掉了，想要就双击 create_shortcut.bat" }
} catch {
    Write-Host "[快捷方式] 桌面图标没建成（$($_.Exception.Message)）。不影响使用：双击 create_shortcut.bat 再建一次，或者直接双击 companion\start.bat"
    exit 1
}
