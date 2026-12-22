# 虚幻打包模型：导入 fbx（骨骼模型 + 动作）→ 烹饪 → 打成 ~mods 三件套。不会动游戏目录。
#   powershell -File tools\ue_buddy\build_buddy_pak.ps1 -UnrealRoot "C:\Program Files\Epic Games\UE_5.7" -Fbx C:\ZeroPal\buddies\fish.fbx -Name MyBuddy
# 产物：<Work>\out\~mods\zzz_ZeroPal_<Name>_P.{pak,utoc,ucas}，复制到 <游戏>\ProjectPBZ\Content\Paks\~mods\
# 然后把最后打印的 BuddyAsset / BuddyAnims 两行填进 config.lua。
param(
  [Parameter(Mandatory=$true)][string]$UnrealRoot,
  [Parameter(Mandatory=$true)][string]$Fbx,
  [Parameter(Mandatory=$true)][string]$Name,
  [string]$Work = "C:\ZeroPal\ue",
  # 包文件名（不带扩展名）。默认 zzz_ZeroPal_<Name>_P；有的游戏只挂特定名字的包时可以改，比如 pakchunk99-Windows_P
  [string]$ContainerName = "",
  # 在包里建自己的受光照材质（默认不建：自建材质的包在游戏里整个加载不了，见 import_buddy_ue.py）
  [switch]$WithMaterial,
  # 传给 import_buddy_ue.py 的额外参数，比如替身母材质：-ExtraArgs "--dummy-parent=/Game/.../MI_X.MI_X --dummy-base=/Game/.../M_Y.M_Y"
  [string]$ExtraArgs = ""
)
$ErrorActionPreference = "Stop"
if ($Name -notmatch '^[A-Za-z][A-Za-z0-9_]*$') { throw "Name 只能用英文字母、数字、下划线" }
$proj = Join-Path $Work "ProjectPBZ"           # 工程必须叫 ProjectPBZ，资源路径才和游戏的 /Game/... 对上
$uproject = Join-Path $proj "ProjectPBZ.uproject"
New-Item -ItemType Directory -Force "$proj\Content", "$proj\Config", "$Work\out\~mods" | Out-Null
if (-not (Test-Path $uproject)) {
  '{ "FileVersion": 3, "EngineAssociation": "5.7", "Description": "ZeroPal buddy assets", "Plugins": [ { "Name": "PythonScriptPlugin", "Enabled": true }, { "Name": "EditorScriptingUtilities", "Enabled": true } ] }' | Out-File $uproject -Encoding ascii
  "[/Script/UnrealEd.ProjectPackagingSettings]`r`nbUseIoStore=True`r`nbUseZenStore=False`r`nbShareMaterialShaderCode=False" | Out-File "$proj\Config\DefaultGame.ini" -Encoding ascii
}
# 打开虚拟贴图支持（游戏的角色材质用虚拟贴图取样器，包里要有一份虚拟贴图版的模型贴图，见 import_buddy_ue.py）
$ini = "$proj\Config\DefaultEngine.ini"
if (-not (Test-Path $ini) -or -not (Select-String -Path $ini -Pattern 'r.VirtualTextures=True' -Quiet)) {
  "`r`n[/Script/Engine.RendererSettings]`r`nr.VirtualTextures=True" | Out-File $ini -Append -Encoding ascii
}
$cmd = Join-Path $UnrealRoot "Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
$pak = Join-Path $UnrealRoot "Engine\Binaries\Win64\UnrealPak.exe"
if (-not (Test-Path $cmd)) { throw "找不到 $cmd（UnrealRoot 填虚幻的安装目录，比如 C:\Program Files\Epic Games\UE_5.7）" }
# 虚幻解析 -script= 时会把反斜杠当转义（\t 变成制表符），路径一律用正斜杠
$py = (Join-Path $PSScriptRoot "import_buddy_ue.py") -replace '\\','/'
$fbxArg = (Resolve-Path $Fbx).Path -replace '\\','/'
$log = Join-Path $Work "build_$Name.log"
Remove-Item $log -ErrorAction SilentlyContinue
# 日志统一写 UTF-8（Tee-Object 在 PowerShell 5.1 里是 UTF-16，混着追加会乱码）
function Log([string]$pattern) { process { $_ | Out-File $log -Append -Encoding utf8; if ("$_" -match $pattern) { "$_" } } }

# 上次半路失败留下的旧资源（空骨骼的动作）会让虚幻删目录时报错，先直接删文件
Remove-Item -Recurse -Force (Join-Path $proj (Join-Path "Content\ZeroPal" $Name)) -ErrorAction SilentlyContinue
Write-Host "1/3 导入 fbx、建材质……"
& $cmd $uproject -run=pythonscript "-script=`"$py`" `"$fbxArg`" $Name$(if ($WithMaterial) { ' --with-material' })$(if ($ExtraArgs) { ' ' + $ExtraArgs })" -AllowStdOutLogVerbosity -unattended -nosplash -stdout 2>&1 | Log "OK /Game|BuddyAsset|BuddyAnims|Error|导入失败|认不出|动作压缩|压缩|贴图|材质槽|替身|材质实例|材质参数"
if (-not (Select-String -Path $log -Pattern "OK /Game/ZeroPal/$Name/" -Quiet)) { throw "导入没成功（日志里没有 OK 行），先别烹饪，详见 $log" }
Write-Host "2/3 烹饪（第一次要编译着色器，可能要十几分钟）……"
& $cmd $uproject -run=Cook -TargetPlatform=Windows "-CookDir=$(($proj -replace '\\','/'))/Content/ZeroPal/$Name" -NoDefaultMaps -NoGameAlwaysCook -unattended -nullrhi -nosplash -stdout 2>&1 | Log "Success|Error|LogCook: Display: Cook"
if ($LASTEXITCODE -ne 0) { throw "烹饪失败 $LASTEXITCODE，详见 $log" }

Write-Host "3/3 打包……"
$cooked = Join-Path $proj "Saved\Cooked\Windows"
$cookedBuddy = Join-Path $cooked (Join-Path "ProjectPBZ\Content\ZeroPal" $Name)
if (-not (Test-Path $cookedBuddy)) { throw "烹饪结果里没有 $cookedBuddy，详见 $log" }
$files = Get-ChildItem $cookedBuddy -Recurse -File
if (-not $files) { throw "烹饪结果里没有 ZeroPal\$Name，详见 $log" }
$tmp = New-Item -ItemType Directory -Force (Join-Path $env:TEMP "zeropal-pak-$Name")
$resp = Join-Path $tmp "response.txt"
($files | ForEach-Object { '"{0}" "../../../{1}"' -f ($_.FullName -replace '\\','/'), (($_.FullName.Substring($cooked.Length + 1)) -replace '\\','/') }) | Out-File $resp -Encoding utf8
$cn = if ($ContainerName) { $ContainerName } else { "zzz_ZeroPal_${Name}_P" }
"-Output=`"$Work\out\~mods\$cn.utoc`" -ContainerName=$cn -ResponseFile=`"$resp`"" | Out-File (Join-Path $tmp "commands.txt") -Encoding utf8
& $pak $uproject "-CreateGlobalContainer=$tmp\global.utoc" "-CookedDirectory=$cooked" "-Commands=$tmp\commands.txt" "-PackageStoreManifest=$cooked\ProjectPBZ\Metadata\packagestore.manifest" "-ScriptObjects=$cooked\ProjectPBZ\Metadata\scriptobjects.bin" -TargetPlatform=Windows -unattended 2>&1 | Log "Error|Display: Done"
# IoStore 容器旁边要有一个同名的小 .pak 才会被挂载
"ZeroPal $Name" | Out-File "$tmp\marker.txt" -Encoding ascii
"`"$($tmp -replace '\\','/')/marker.txt`" `"../../../ProjectPBZ/Content/ZeroPal/$Name/marker.txt`"" | Out-File "$tmp\marker-resp.txt" -Encoding ascii
& $pak "$Work\out\~mods\$cn.pak" "-Create=$tmp\marker-resp.txt" | Out-Null
Get-ChildItem "$Work\out\~mods\$cn.*" | Select-Object Name, Length
Write-Host "把上面三个文件复制到 <游戏>\ProjectPBZ\Content\Paks\~mods\，再把下面两行填进 config.lua："
# 日志行前面带时间和 "LogPython: "，只取 BuddyAsset / BuddyAnims 开始的部分
Select-String -Path $log -Pattern "(BuddyAsset|BuddyAnims) = .*" | Select-Object -Last 2 | ForEach-Object { $_.Matches[0].Value }
Write-Host "或者不改 config.lua：在 runtime\settings.txt 里加一行  BuddyAsset<Tab>$Name  （动作自动找，改了立即生效）"
