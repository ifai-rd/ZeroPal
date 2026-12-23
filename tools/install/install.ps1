# 零伴 ZeroPal 一键安装：先给电脑做个体检，再一步一步装好（每一步都会先问你）。
# 用法：双击仓库根目录的 install.bat；只想体检不装东西：双击 check_pc.bat
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\install\install.ps1 [-CheckOnly] [-GameDir "D:\...\PBZ"] [-Yes] [-Step 哪一步]
# 给 AI 助手和脚本用（全程不停下来问）：
#   -Yes           每一步都当作同意，不等按键。要先征得玩家同意再用
#   -Step          只做一步：mod（UE4SS、游戏内 mod、模型包）/ model（Ollama 和大模型）/ companion（Python 和依赖）/ voice（提前下好语音模型）/ shortcut（重新建桌面图标，几秒钟；装 companion 时会自动建）。不写 = 全部
#   -Model         指定大模型，比如 qwen3.5:2b；none = 省显卡模式。不写 = 按显卡推荐
#   -UE4SSZip      自己下载好的 UE4SS 压缩包路径（连不上 GitHub 时用）
#   -Force         体检有不满足的项也继续
#   退出码：0 = 好了；1 = 出错；2 = 要玩家先做一件事（看最后的「还差」）。过程同时记在 install-log.txt
# 体检结果会存到仓库根目录的 install-report.txt，求助时把它发给别人（里面没有密码、账号这类东西）。
param([switch]$CheckOnly, [string]$GameDir = "", [switch]$Yes,
      [ValidateSet("all", "mod", "model", "companion", "voice", "shortcut")][string]$Step = "all",
      [string]$Model = "", [string]$UE4SSZip = "", [switch]$Force)
$ErrorActionPreference = "Continue"
# 从 PowerShell 7 里启动 5.1 时会带来 7 的模块路径，Get-CimInstance 这些命令就找不到：换回系统自己的
if ($PSVersionTable.PSVersion.Major -lt 6) { $env:PSModulePath = [Environment]::GetEnvironmentVariable("PSModulePath", "Machine") }
$ProgressPreference = "SilentlyContinue"   # 5.1 的进度条会让下载慢很多倍
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
try { $Host.UI.RawUI.WindowTitle = $(if ($CheckOnly) { "零伴 ZeroPal 电脑体检" } else { "零伴 ZeroPal 一键安装" }) } catch {}

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Companion = Join-Path $Root "companion"
$Report = New-Object System.Collections.Generic.List[string]
$Problems = New-Object System.Collections.Generic.List[string]
$Todo = New-Object System.Collections.Generic.List[string]      # 要玩家自己做的
$Failed = New-Object System.Collections.Generic.List[string]    # 出错的
function Doing($s) { return ($Step -eq "all" -or $Step -eq $s) }
function Finish {
    if ($Failed.Count) { Write-Host "出错：" -ForegroundColor Red; $Failed | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red } }
    if ($Todo.Count) { Write-Host "还差：" -ForegroundColor Yellow; $Todo | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow } }
    $code = $(if ($Failed.Count) { 1 } elseif ($Todo.Count) { 2 } else { 0 })
    if ($Yes) { Write-Host "RESULT: $(@('ok', 'error', 'need_user')[$code])"; try { Stop-Transcript | Out-Null } catch {} }
    else { Read-Host "按回车关闭" | Out-Null }
    exit $code
}

function Pad($t, $w) {
    # 中文在终端里占两格，按显示宽度补空格，中英文混排的行才对得齐
    $n = 0
    foreach ($ch in $t.ToCharArray()) { if ([int]$ch -gt 0x2E80) { $n += 2 } else { $n += 1 } }
    return $t + (" " * [math]::Max(1, $w - $n))
}
function Line($mark, $k, $v, $color = "Gray") {
    $s = "{0} {1}{2}" -f (Pad $mark 6), (Pad $k 18), $v
    Write-Host $s -ForegroundColor $color
    $Report.Add($s) | Out-Null
}
function Ok($k, $v) { Line "[好]" $k $v "Green" }
function Warn($k, $v) { Line "[注意]" $k $v "Yellow" }
function Bad($k, $v) { Line "[不行]" $k $v "Red"; $Problems.Add("$k：$v") | Out-Null }
function Info($k, $v) { Line "    " $k $v }
function Title($t) { Write-Host ""; Write-Host "==== $t ====" -ForegroundColor Cyan; $Report.Add("") | Out-Null; $Report.Add("==== $t ====") | Out-Null }
function Ask($q) {
    if ($Yes) { return $true }
    while ($true) {
        $a = Read-Host "$q （Y = 是，N = 跳过）"
        if ($a -match '^[Yy是]') { return $true }
        if ($a -match '^[Nn否]') { return $false }
    }
}
function Test-Url($u) {
    try {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 4 -Method Head -ErrorAction Stop | Out-Null
        return [math]::Round($sw.Elapsed.TotalSeconds, 1)
    } catch {
        # 有的网站不让 HEAD，但能连上就算通
        if ($_.Exception.Response) { return [math]::Round($sw.Elapsed.TotalSeconds, 1) }
        return $null
    }
}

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

# ------------------------------------------------------------------ 找游戏
function Find-Game {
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
            if (Test-Path (Join-Path $c "ProjectPBZ")) { return $c }
        }
    }
    return $null
}

# ------------------------------------------------------------------ 按显卡挑大模型（和 docs/配置说明.md「挑大模型」的表一致）
# 返回 @{ mode = "local"/"nogpu"; model = "..."; why = "..." }
function Get-Recommendation($vramMb, $isNvidia, $ramGb, $threads) {
    if ($isNvidia -and $vramMb -ge 15000) { return @{ mode = "local"; model = "qwen3.5:9b"; why = "显存 16GB 级别，和游戏一起跑也够，用效果最好的 9b" } }
    if ($isNvidia -and $vramMb -ge 11000) { return @{ mode = "local"; model = "qwen3.5:4b"; why = "显存 12GB 级别，游戏约 5.7GB + 4b 约 3.8GB，有余量（默认配置）" } }
    if ($isNvidia -and $vramMb -ge 7500) { return @{ mode = "local"; model = "qwen3.5:4b"; why = "显存 8GB 级别，能跑 4b，游戏里建议开 DLSS「平衡」省显存" } }
    if ($isNvidia -and $vramMb -ge 5500) { return @{ mode = "local"; model = "qwen3.5:2b"; why = "显存 6GB 级别，只能放下 2b（还没实测过，聊天效果可能一般）。也可以用省显卡模式或远程 AI" } }
    if ($ramGb -ge 16 -and $threads -ge 12) { return @{ mode = "local"; model = "qwen3.5:2b"; why = "没有能用的 N 卡，2b 用 CPU 跑（会慢几秒）。更省事：省显卡模式（不能聊天）或远程 AI（按用量付费）" } }
    return @{ mode = "nogpu"; model = ""; why = "显卡和 CPU 都不太够跑本地大模型。推荐「省显卡模式」：事件来了念写好的台词，零延迟、不占显卡，但不能聊天；想聊天就在设置页 → 灵智 里接远程 AI" }
}

# ------------------------------------------------------------------ -Yes 时下大模型：走 Ollama 的接口，每 5% 打一行进度（ollama pull 的进度条记不进日志）
function Get-Model($exe, $name, $base = "http://127.0.0.1:11434") {
    $up = { try { Invoke-RestMethod "$base/api/tags" -TimeoutSec 3 -ErrorAction Stop | Out-Null; $true } catch { $false } }
    if (-not (& $up)) {
        Start-Process $exe -ArgumentList "serve" -WindowStyle Hidden
        foreach ($i in 1..15) { Start-Sleep 2; if (& $up) { break } }
        if (-not (& $up)) { return "Ollama 服务没启动起来" }
    }
    try {
        $req = [Net.HttpWebRequest]::Create("$base/api/pull")
        $req.Method = "POST"; $req.ContentType = "application/json"; $req.Proxy = $null
        $req.Timeout = 60000
        $body = [Text.Encoding]::UTF8.GetBytes((@{ model = $name } | ConvertTo-Json -Compress))
        $s = $req.GetRequestStream(); $s.Write($body, 0, $body.Length); $s.Close()
        $rd = New-Object IO.StreamReader($req.GetResponse().GetResponseStream())
        $last = -5; $layer = ""; $bytes = 0; $seen = Get-Date; $said = 15   # 按「字节多久没增加」计时：Ollama 重试时每秒都发状态行，不能算有进展
        $t = $rd.ReadLineAsync()
        while ($true) {
            $got = $t.Wait(1000)
            $idle = [int]((Get-Date) - $seen).TotalSeconds
            if ($idle -ge 300) { return "5 分钟没有动静，下载中断了" }
            if ($idle -ge $said) { Write-Host "还在等下载服务器…（$idle 秒没有新进度）"; $said += 15 }
            if (-not $got) { continue }
            $row = $t.Result
            if ($null -eq $row) { break }
            $t = $rd.ReadLineAsync()
            if (-not $row.Trim()) { continue }
            $d = $row | ConvertFrom-Json
            if ($d.error) { return "$($d.error)" }
            if ($d.status -eq "success") { Write-Host "大模型 $name 下载好了" -ForegroundColor Green; return "" }
            if ($d.completed -and $d.completed -ne $bytes) { $bytes = $d.completed; $seen = Get-Date; $said = 15 }
            if ($d.total -gt 1e8 -and $d.completed) {
                if ("$($d.digest)" -ne $layer) { $layer = "$($d.digest)"; $last = -5 }   # 模型分几块下，每块各算各的进度
                $pct = [int][math]::Floor(100 * $d.completed / $d.total)
                if ($pct -ge $last + 5) { $last = $pct; Write-Host ("下载 {0}：{1}%（{2:N1} / {3:N1} GB）" -f $name, $pct, ($d.completed / 1e9), ($d.total / 1e9)) }
            }
        }
        return "下载中断了"
    } catch { return "$($_.Exception.GetBaseException().Message)" }
}

# ------------------------------------------------------------------ 自动装 UE4SS：从它的官方 Release 下载、核对校验码（下不动就用自带的），解压到 PBZ.exe 旁边
# 下载一个文件：连不上、15 秒没有新数据、或者总共超过 $limit 秒就停，边下边报进度
function Save-Url($url, $file, $limit = 180) {
    $rq = [Net.HttpWebRequest]::Create($url)
    $rq.UserAgent = "installer"; $rq.Timeout = 15000; $rq.ReadWriteTimeout = 15000
    $rs = $rq.GetResponse()
    $in = $rs.GetResponseStream(); $to = [IO.File]::Create($file)
    try {
        $buf = New-Object byte[] 65536; $got = 0; $last = 0; $sw = [Diagnostics.Stopwatch]::StartNew(); $all = $rs.ContentLength
        while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
            $to.Write($buf, 0, $n); $got += $n
            if ($all -gt 0 -and $got * 100 / $all -ge $last + 20) { $last = [int][math]::Floor($got * 100 / $all); Write-Host "  已下载 $last%" }
            if ($sw.Elapsed.TotalSeconds -gt $limit) { throw "太慢了，$limit 秒只下了 $([math]::Round($got / 1MB, 1)) MB" }
        }
        if ($all -gt 0 -and $got -ne $all) { throw "下载中途断了" }
    } finally { $to.Close(); $rs.Close() }
}

# 试 5 秒，看这个地址每秒能下多少字节；连不上 = 0
function Get-Speed($url) {
    try {
        $rq = [Net.HttpWebRequest]::Create($url)
        $rq.UserAgent = "installer"; $rq.Timeout = 8000; $rq.ReadWriteTimeout = 5000; $rq.AddRange(0, 8388607)
        $rs = $rq.GetResponse(); $in = $rs.GetResponseStream()
        $buf = New-Object byte[] 65536; $got = 0; $sw = [Diagnostics.Stopwatch]::StartNew()
        try { while ($sw.Elapsed.TotalSeconds -lt 5 -and ($n = $in.Read($buf, 0, $buf.Length)) -gt 0) { $got += $n } } catch {}
        $rq.Abort()
        return $got / [math]::Max(0.05, $sw.Elapsed.TotalSeconds)
    } catch { return 0 }
}

# 下大文件：几个地址放的是同一个文件，一个断了换下一个，接着已下的部分继续；重跑也能接着下。成功返回空字符串
function Save-Big($urls, $file, $rounds = 3, $idle = 30) {
    $part = "$file.part"; $why = "没有能用的下载地址"; $last = -5
    foreach ($r in 1..$rounds) {
        foreach ($u in $urls) {
            $rs = $null; $to = $null
            try {
                $have = $(if (Test-Path $part) { (Get-Item $part).Length } else { 0 })
                $rq = [Net.HttpWebRequest]::Create($u)
                $rq.UserAgent = "installer"; $rq.Timeout = 20000; $rq.ReadWriteTimeout = $idle * 1000
                if ($have) { $rq.AddRange([long]$have) }
                $rs = $rq.GetResponse()
                if ($have -and [int]$rs.StatusCode -ne 206) { $have = 0 }
                $all = $have + $rs.ContentLength
                $in = $rs.GetResponseStream()
                $to = [IO.File]::Open($part, $(if ($have) { "Append" } else { "Create" }))
                $buf = New-Object byte[] 262144
                while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
                    $to.Write($buf, 0, $n); $have += $n
                    if ($all -gt 0 -and $have * 100 / $all -ge $last + 5) {
                        $last = [int][math]::Floor($have * 100 / $all)
                        Write-Host ("  已下载 {0}%（{1:N2} / {2:N2} GB）" -f $last, ($have / 1e9), ($all / 1e9))
                    }
                }
                if ($have -lt $all) { throw "连接断了" }
                $to.Close(); $to = $null
                Move-Item $part $file -Force
                return ""
            } catch {
                $why = "$($_.Exception.GetBaseException().Message)"
                # 416 = 上次其实已经下完了，只差改名
                if ($_.Exception.GetBaseException().Response -and [int]$_.Exception.GetBaseException().Response.StatusCode -eq 416) { Move-Item $part $file -Force; return "" }
                Write-Host "  $(([uri]$u).Host) 下载断了（$why），换一个地址接着下" -ForegroundColor Yellow
            } finally { if ($to) { $to.Close() }; if ($rs) { $rs.Close() } }
        }
        if ($r -lt $rounds) { Start-Sleep 3 }
    }
    return $why
}

# Ollama 安装包：GitHub 和魔搭（ModelScope）上的同步镜像，哪个快用哪个。返回同一个版本的几个地址，快的在前
function Get-OllamaUrls($ghApi = "https://api.github.com/repos/ollama/ollama/releases/latest", $gh = "https://github.com/ollama/ollama/releases",
                        $msApi = "https://www.modelscope.cn/api/v1/models/Lixiang/ollama-release/revisions", $ms = "https://www.modelscope.cn/models/Lixiang/ollama-release/resolve") {
    $tag = ""; $u = @()
    try {
        $tags = @((Invoke-RestMethod $msApi -TimeoutSec 15 -ErrorAction Stop).Data.RevisionMap.Tags | ForEach-Object { $_.Revision } | Where-Object { $_ -match '^v\d+(\.\d+)+$' })
        $tag = $tags | Sort-Object { [version]$_.Substring(1) } -Descending | Select-Object -First 1
        if ($tag) { $u += "$ms/$tag/OllamaSetup.exe" }
    } catch {}
    if (-not $tag) { try { $tag = (Invoke-RestMethod $ghApi -Headers @{ "User-Agent" = "installer" } -TimeoutSec 15 -ErrorAction Stop).tag_name } catch {} }
    $u += $(if ($tag) { "$gh/download/$tag/OllamaSetup.exe" } else { "$gh/latest/download/OllamaSetup.exe" })
    if ($u.Count -gt 1) {
        $sp = @{}; foreach ($x in $u) { $sp[$x] = Get-Speed $x; Write-Host ("  {0}：每秒 {1:N1} MB" -f ([uri]$x).Host, ($sp[$x] / 1e6)) }
        $u = @($u | Sort-Object { $sp[$_] } -Descending)
    }
    return @{ tag = "$tag"; urls = @($u) }
}

function Install-Ollama {
    Write-Host "正在找 Ollama 的下载地址，试试哪个快..."
    $src = Get-OllamaUrls
    $dir = Join-Path $env:LOCALAPPDATA "ZeroPal-download"
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $exe = Join-Path $dir "OllamaSetup-$($src.tag).exe"
    if (-not (Test-Path $exe)) {
        Write-Host "正在下载 Ollama $($src.tag)（约 2GB）..."
        $err = Save-Big $src.urls $exe
        if ($err) { return "下载失败：$err" }
    }
    # 不管从哪下的，都要有 Ollama 公司的数字签名才运行
    $sig = Get-AuthenticodeSignature $exe
    if ("$($sig.Status)" -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "O=Ollama Inc\.") {
        Remove-Item $exe -Force -ErrorAction SilentlyContinue
        return "下载的安装包签名不对（$($sig.Status)），已删掉，没有运行"
    }
    Write-Host "签名没问题（Ollama Inc.），正在安装，约一两分钟..."
    try {
        $p = Start-Process $exe -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru -ErrorAction Stop
        $null = $p.Handle
        if (-not $p.WaitForExit(900000)) { return "安装程序 15 分钟没结束" }   # 不能用 -Wait：它会连装完自动打开的 Ollama 一起等
        if ($p.ExitCode) { return "安装程序退出码 $($p.ExitCode)" }
    } catch { return "$($_.Exception.Message)" }
    Remove-Item $exe -Force -ErrorAction SilentlyContinue
    return ""
}

# 官方最新版下不动时，用仓库 vendor 文件夹里自带的那份
function Get-UE4SSZip($tmp, $own, $api = "https://api.github.com/repos/KintaroModding/ue4ss/releases/latest") {
    try {
        Write-Host "正在找 UE4SS 的最新版..."
        $rel = Invoke-RestMethod $api -Headers @{ "User-Agent" = "installer" } -TimeoutSec 15 -ErrorAction Stop
        $a = $rel.assets | Where-Object { $_.name -like "phantombladezero_ue4ss_*.zip" } | Select-Object -First 1
        if (-not $a) { throw "最新的 Release 里没有 phantombladezero_ue4ss_ 开头的 zip" }
        if ($own -and (Split-Path $own -Leaf) -eq $a.name) { Write-Host "自带的 $($a.name) 就是最新版，不用下载"; return $own }
        Write-Host "正在下载 $($a.name)（$([math]::Round($a.size / 1MB, 1)) MB）..."
        $zip = Join-Path $tmp $a.name
        Save-Url $a.browser_download_url $zip
        $s = $rel.assets | Where-Object { $_.name -eq "SHA256SUMS.txt" } | Select-Object -First 1
        if ($s) {
            $sumFile = Join-Path $tmp "SHA256SUMS.txt"
            Save-Url $s.browser_download_url $sumFile 30
            $line = Get-Content $sumFile | Where-Object { $_ -match [regex]::Escape($a.name) } | Select-Object -First 1
            if ($line -and ($line -notmatch (Get-FileHash $zip -Algorithm SHA256).Hash)) { throw "下载的 zip 和官方校验码对不上" }
        }
        return $zip
    } catch {
        if (-not $own) { throw }
        Write-Host "从 GitHub 下不动（$($_.Exception.GetBaseException().Message)），改用自带的 $(Split-Path $own -Leaf)" -ForegroundColor Yellow
        return $own
    }
}

function Install-UE4SS($exeDir, $zip) {
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("zeropal-ue4ss-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    try {
        if (-not $zip) {
            $own = Get-ChildItem (Join-Path $Root "vendor") -Filter "phantombladezero_ue4ss_*.zip" -ErrorAction SilentlyContinue | Select-Object -First 1
            $zip = Get-UE4SSZip $tmp $(if ($own) { $own.FullName } else { "" })
        }
        $out = Join-Path $tmp "x"
        Expand-Archive -LiteralPath $zip -DestinationPath $out -Force -ErrorAction Stop
        $dll = Get-ChildItem $out -Recurse -File -Filter "dwmapi.dll" | Select-Object -First 1
        if (-not $dll -or -not (Test-Path (Join-Path $dll.DirectoryName "ue4ss"))) { throw "zip 里没有 dwmapi.dll 和 ue4ss 文件夹，不是影之刃零用的那个" }
        Copy-Item (Join-Path $dll.DirectoryName "*") -Destination $exeDir -Recurse -Force -ErrorAction Stop
        return ""
    } catch { return "$($_.Exception.Message)" }
    finally { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

# ================================================================== 1. 体检
if ($Yes -and -not $CheckOnly) { try { Start-Transcript -Path (Join-Path $Root "install-log.txt") -Append -Force | Out-Null } catch {} }
if ($Step -eq "shortcut" -and -not $CheckOnly) {   # 只建图标，用不着体检
    $global:LASTEXITCODE = 0
    & (Join-Path $PSScriptRoot "shortcut.ps1") -Force
    if ($LASTEXITCODE) { $Todo.Add("桌面图标没建成，多半是 AI 助手的沙盒不让写桌面：请玩家双击零伴文件夹里的 create_shortcut.bat") | Out-Null }
    Finish
}
Title "第 1 步：电脑体检（只看不改）"
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
$build = [int]($os.BuildNumber)
if ($build -ge 19041 -and [Environment]::Is64BitOperatingSystem) { Ok "系统" ("{0}（{1}）" -f $os.Caption, $build) }
elseif ($build -gt 0) { Bad "系统" ("{0}（{1}）：需要 64 位 Windows 10 2004 以上或 Windows 11" -f $os.Caption, $build) }

$ramGb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
if (-not $ramGb) { Warn "内存" "查不到（权限不够）" }
elseif ($ramGb -ge 16) { Ok "内存" "$ramGb GB" }
elseif ($ramGb -ge 12) { Warn "内存" "$ramGb GB：能用，开着游戏再跑语音会有点紧，别同时开太多浏览器标签" }
else { Bad "内存" "$ramGb GB：太少了，游戏本身就要 16GB" }

$cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1
$threads = [int]$cpu.NumberOfLogicalProcessors
if ($threads -ge 8) { Ok "CPU" ("{0}（{1} 线程）" -f $cpu.Name.Trim(), $threads) }
else { Warn "CPU" ("{0}（{1} 线程）：语音识别和合成在 CPU 上跑，她开口会慢一点" -f $cpu.Name.Trim(), $threads) }

$vram = 0; $isNvidia = $false; $gpuName = ""
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    $g = (& nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>$null | Select-Object -First 1) -split ",\s*"
    if ($g.Count -ge 2) { $isNvidia = $true; $gpuName = $g[0]; $vram = [int]$g[1] }
}
if (-not $isNvidia) {
    $vc = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Sort-Object AdapterRAM -Descending | Select-Object -First 1
    $gpuName = $vc.Name
}
if ($isNvidia -and $vram -ge 7500) { Ok "显卡" ("{0}，显存 {1} GB" -f $gpuName, [math]::Round($vram / 1024, 1)) }
elseif ($isNvidia) { Warn "显卡" ("{0}，显存 {1} GB：偏小，见下面的推荐" -f $gpuName, [math]::Round($vram / 1024, 1)) }
else { Warn "显卡" ("{0}：不是 N 卡或没装 N 卡驱动，本地大模型只能用 CPU 跑" -f $gpuName) }

$drive = (Get-Item $Root).PSDrive
if ($Step -eq "model") {   # 大模型下到 Ollama 的文件夹，不一定和零伴同一个盘
    $od = Get-PSDrive ([IO.Path]::GetPathRoot($(if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { $HOME })).Substring(0, 1)) -ErrorAction SilentlyContinue
    if ($od) { $drive = $od }
}
$freeGb = [math]::Round($drive.Free / 1GB, 1)
# 只做一步就只看那一步要多少；已经装过（有 .venv）的只提醒，不拦
$needGb = @{ all = $(if ($drive.Name -eq "C") { 15 } else { 5 }); mod = 1; model = $(if ($Model -eq "none") { 0 } elseif (Get-Command ollama -ErrorAction SilentlyContinue) { 5 } else { 10 }); companion = 4; voice = 3 }[$Step]
if ($freeGb -ge $needGb) { Ok "硬盘" ("{0}: 盘还剩 {1} GB（要用约 {2}GB）" -f $drive.Name, $freeGb, $needGb) }
elseif ($Step -ne "model" -and $freeGb -ge 1 -and (Test-Path (Join-Path $Companion ".venv\Scripts\python.exe"))) { Warn "硬盘" ("{0}: 盘只剩 {1} GB：已经装过，更新够用；要下新的大模型就先腾点地方" -f $drive.Name, $freeGb) }
elseif ($Step -ne "all") { Bad "硬盘" ("{0}: 盘只剩 {1} GB，这一步要留约 {2}GB" -f $drive.Name, $freeGb, $needGb) }
else { Bad "硬盘" ("{0}: 盘只剩 {1} GB，要留约 {2}GB（各样多大见 docs\安装说明.md）" -f $drive.Name, $freeGb, $needGb) }
$sysFree = [math]::Round((Get-PSDrive C -ErrorAction SilentlyContinue).Free / 1GB, 1)
if ($drive.Name -ne "C" -and $sysFree -lt 8) { Warn "C 盘" "只剩 $sysFree GB：不够装本地大模型（Ollama 和模型默认都放 C 盘）。腾出地方，或者用远程 AI、省显卡模式，见 docs\排错.md 的「C 盘不够」" }

$mics = @(Get-CimInstance Win32_PnPEntity -ErrorAction SilentlyContinue | Where-Object { $_.PNPClass -eq "AudioEndpoint" -and $_.Name -match "麦克风|Microphone|Mic" -and $_.Status -eq "OK" })
if ($mics.Count) { Ok "麦克风" ($mics[0].Name) } else { Warn "麦克风" "没找到。没有麦克风也能玩，只是不能和她说话（她照样会吐槽）" }

if (Test-Path (Join-Path $Root ".git")) { Info "仓库" $Root }
if ($Root -match "[^\x00-\x7F]") { Warn "路径" "放仓库的文件夹路径里有中文，个别语音库可能读不了。最好放到 D:\ZeroPal 这种全英文路径" }

# ---- 网络：决定从哪下载
Title "网络（决定从哪里下载）"
$net = [ordered]@{}
foreach ($kv in @(@("PyPI 官方", "https://pypi.org/simple/pip/"), @("腾讯云 PyPI 镜像", "https://mirrors.cloud.tencent.com/pypi/simple/pip/"),
                 @("Ollama 模型仓库", "https://registry.ollama.ai/v2/"), @("GitHub", "https://github.com"),
                 @("HuggingFace", "https://huggingface.co"), @("HF 国内镜像", "https://hf-mirror.com"), @("ModelScope", "https://www.modelscope.cn"))) {
    $t = Test-Url $kv[1]
    $net[$kv[0]] = $t
    if ($null -ne $t) { Ok $kv[0] "$t 秒" } else { Warn $kv[0] "连不上" }
}
$useMirror = ($null -eq $net["PyPI 官方"] -or $net["PyPI 官方"] -gt 3) -and ($null -ne $net["腾讯云 PyPI 镜像"])
$useHfMirror = ($null -eq $net["HuggingFace"]) -and ($null -ne $net["HF 国内镜像"])
if ($useMirror) { Info "下载源" "Python 依赖用腾讯云镜像（比官方快）" }
if ($useHfMirror) { Info "语音模型" "HuggingFace 连不上，Kokoro 语音模型改从 hf-mirror.com 下载" }
if ($null -eq $net["GitHub"]) { Warn "GitHub" "连不上：不要紧，UE4SS 会用自带的那份" }

# ---- 游戏
Title "游戏"
if (-not $GameDir) { $GameDir = Find-Game }
$exeDir = $null
if ($GameDir -and (Test-Path (Join-Path $GameDir "ProjectPBZ"))) {
    Ok "游戏目录" $GameDir
    foreach ($p in @("platform\steam", "platform\wegame")) { if (Test-Path (Join-Path $GameDir "$p\PBZ.exe")) { $exeDir = Join-Path $GameDir $p; break } }
} else {
    Bad "游戏目录" "没找到《影之刃零》。装在别处的话这样运行：install.bat ""D:\SteamLibrary\steamapps\common\PBZ"""
}
$ue4ss = $false
if ($exeDir) {
    $ue4ss = (Test-Path (Join-Path $exeDir "dwmapi.dll")) -and (Test-Path (Join-Path $exeDir "ue4ss\Mods"))
    if ($ue4ss) { Ok "UE4SS" "已装（mod 加载器）" } else { Warn "UE4SS" "还没装（mod 加载器，下一步会带你装）" }
    $modDir = Join-Path $exeDir "ue4ss\Mods\SpiritPal"
    $verOf = { param($f) if (Test-Path $f) { $m = Select-String -Path $f -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1; if ($m) { $m.Matches[0].Groups[1].Value } } }
    $here = & $verOf (Join-Path $Root "game-mod\ue4ss\Mods\SpiritPal\Scripts\main.lua")
    $inGame = & $verOf (Join-Path $modDir "Scripts\main.lua")
    $modsTxt = Join-Path $exeDir "ue4ss\Mods\mods.txt"
    $enabled = (Test-Path (Join-Path $modDir "enabled.txt")) -or ((Test-Path $modsTxt) -and ((Get-Content $modsTxt -Raw -Encoding UTF8) -match "(?m)^\s*SpiritPal\s*:\s*1"))
    if (-not (Test-Path $modDir)) { Info "零伴 mod" "还没装" }
    elseif (-not $enabled) { Warn "零伴 mod" "装了 v$inGame，但 mods.txt 里没启用（下一步装 mod 时会顺手启用）" }
    elseif ($here -and $inGame -and $here -ne $inGame) { Warn "零伴 mod" "游戏里是 v$inGame，这个文件夹里是 v$here（下一步装 mod 会更新）" }
    else { Ok "零伴 mod" "已装 v$inGame，已启用" }
}

# ---- 软件
Title "软件"
$py = Get-Command py -ErrorAction SilentlyContinue
$py312 = $false
if ($py) { $py312 = [bool](& py -0p 2>$null | Select-String -Pattern "3\.1[12]") }
if ($py312) { Ok "Python" "已有 3.11/3.12" } else { Info "Python" "还没有 3.12（会帮你装，约 30MB）" }
$venv = Join-Path $Companion ".venv\Scripts\python.exe"
if (Test-Path $venv) { Ok "陪伴程序" "这个文件夹的依赖已装（companion\.venv）" } else { Info "陪伴程序" "这个文件夹里还没装依赖（约 2GB；别的文件夹装过的不算，每个文件夹各用各的）" }
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) { $c = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"; if (Test-Path $c) { $ollama = Get-Item $c } }
$models = @()
if ($ollama) {
    $models = @(Get-OllamaModels)
    Ok "Ollama" ("已装，已下载的模型：{0}" -f ($(if ($models) { $models -join ", " } else { "无" })))
} else { Info "Ollama" "还没装（跑本地大模型用，安装包约 2GB）" }

# ---- 推荐
Title "推荐的玩法"
$rec = Get-Recommendation $vram $isNvidia $ramGb $threads
if ($Model -eq "none") { $rec = @{ mode = "nogpu"; model = ""; why = "按你说的用「省显卡模式」：念写好的台词，不能聊天" } }
elseif ($Model) { $rec = @{ mode = "local"; model = $Model; why = "按你指定的" } }
if ($rec.mode -eq "local") { Ok "大模型" ("{0}：{1}" -f $rec.model, $rec.why) } else { Warn "大模型" $rec.why }
Info "语音" "语音识别（SenseVoice）和语音合成（Kokoro）都在 CPU 上跑，不占显卡"
Info "游戏设置" "游戏用「无边框窗口」，桌面立绘才能盖在游戏上面"

$reportPath = Join-Path $Root "install-report.txt"
$head = "零伴体检报告 " + (Get-Date -Format "yyyy-MM-dd HH:mm") + "（发给别人求助时用，里面没有账号密码）"
[System.IO.File]::WriteAllLines($reportPath, [string[]](@($head) + $Report), (New-Object System.Text.UTF8Encoding($true)))
Write-Host ""
Write-Host "体检报告已存到 $reportPath" -ForegroundColor Cyan
if ($Problems.Count) {
    Write-Host "有几项不满足，装了也可能跑不起来：" -ForegroundColor Red
    $Problems | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
}
if ($CheckOnly) { exit 0 }
if ($Problems.Count -and $Yes -and -not $Force) {
    $Problems | ForEach-Object { $Todo.Add("体检没过：$_") | Out-Null }
    $Todo.Add("解决上面的问题再运行；确定要继续就加 -Force") | Out-Null
    Finish
}
if ($Problems.Count -and -not (Ask "还要继续安装吗")) { exit 1 }

# ================================================================== 2. UE4SS + 游戏内 mod
if (Doing "mod") {
Title "第 2 步：游戏内 mod"
$gameOn = [bool](Get-Process PBZ -ErrorAction SilentlyContinue)
if ($gameOn -and $Yes) { $Todo.Add("游戏正在运行：退出游戏，再运行一次 -Step mod") | Out-Null }
elseif (-not $exeDir) { $Todo.Add("没找到游戏：用 -GameDir 写明游戏目录（里面有 ProjectPBZ 和 platform）") | Out-Null }
else {
if ($gameOn) {
    Write-Host "游戏正在运行。请先退出游戏，再按回车继续。" -ForegroundColor Yellow
    Read-Host | Out-Null
}
if ($exeDir -and -not $ue4ss) {
    Write-Host "要先装 UE4SS（游戏的 mod 加载器，别人做的开源工具，先找官方最新版，下不动就用自带的）。"
    if ($UE4SSZip -or (Ask "要我自动下载并装好 UE4SS 吗")) {
        $err = Install-UE4SS $exeDir $UE4SSZip
        if ($err) { Write-Host "自动安装没成功：$err" -ForegroundColor Yellow }
        else { $ue4ss = $true; Write-Host "UE4SS 装好了：$exeDir" -ForegroundColor Green }
    }
}
if (-not $ue4ss -and $Yes) {
    $Todo.Add("UE4SS 没装上：用浏览器下载 https://github.com/KintaroModding/ue4ss/releases 里 phantombladezero_ue4ss_ 开头的 zip，再运行 -Step mod -UE4SSZip 那个zip的路径") | Out-Null
} elseif (-not $ue4ss) {
    Write-Host "手动装："
    Write-Host "  1. 浏览器会打开下载页，下载 phantombladezero_ue4ss_ 开头的最新 zip"
    Write-Host "  2. 解压，把里面的 dwmapi.dll 和整个 ue4ss 文件夹复制到：$exeDir"
    Write-Host "     （和 PBZ.exe 放在一起）"
    if (Ask "现在打开下载页吗") { Start-Process "https://github.com/KintaroModding/ue4ss/releases" ; Start-Process explorer.exe $exeDir }
    Read-Host "复制好了按回车" | Out-Null
    $ue4ss = (Test-Path (Join-Path $exeDir "dwmapi.dll")) -and (Test-Path (Join-Path $exeDir "ue4ss\Mods"))
    if (-not $ue4ss) { Write-Host "还是没找到 $exeDir\dwmapi.dll 和 ue4ss\Mods。先跳过 mod，装好后双击 install_mod.bat 就行。" -ForegroundColor Yellow }
}
if ($ue4ss -and (Ask "把零伴 mod 装进游戏吗（复制 mod 和精细模型包，改 mods.txt 启用它）")) {
    $global:LASTEXITCODE = 1   # 子脚本没启动起来（比如被沙盒拦了）也算失败
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "install_mod.ps1") -GameDir $GameDir
    if ($LASTEXITCODE) { $Failed.Add("游戏内 mod 没装好，看上面 install_mod.ps1 的提示") | Out-Null }
}
}
}

# ================================================================== 3. Python + 陪伴程序
if ((Doing "companion") -or (Doing "voice")) {
Title "第 3 步：陪伴程序（Python 和依赖，约 2GB）"
if (-not $py312) {
    if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "用 Windows 自带的 winget 装 Python 3.12 吗（约 30MB）")) {
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    } else {
        $Todo.Add("手动装 Python 3.12：https://www.python.org/downloads/ （安装时勾选 Add python.exe to PATH），装完重新双击 install.bat") | Out-Null
        Finish
    }
}
}
if ($useMirror) { $env:PIP_INDEX_URL = "https://mirrors.cloud.tencent.com/pypi/simple/" }
if ($useHfMirror) {
    $env:HF_ENDPOINT = "https://hf-mirror.com"
    if (-not $Yes -and (Ask "以后也一直用 hf-mirror.com 下载语音模型吗（写进你的用户环境变量 HF_ENDPOINT）")) { setx HF_ENDPOINT https://hf-mirror.com | Out-Null }
}

# ================================================================== 4. 大模型
$want = $rec.model
if ($rec.mode -eq "local" -and (Doing "model")) {
    Title "第 4 步：本地大模型（$want）"
    if (-not $ollama) {
        if (Ask "装 Ollama 吗（跑本地大模型的软件，安装包约 2GB）") {
            $oErr = Install-Ollama
            if ($oErr) { Write-Host "Ollama 没装上：$oErr" -ForegroundColor Yellow }
            $c = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
            if (Test-Path $c) { $ollama = Get-Item $c }
        }
    }
    if ($ollama -and ($models -notcontains $want) -and (Ask "下载大模型 $want 吗（2b 约 2～3GB、4b 约 3.4GB、9b 约 6.6GB）")) {
        $pullErr = $(if ($Yes) { Get-Model $ollama $want } else { & $ollama pull $want | Out-Host; if ($LASTEXITCODE) { "退出码 $LASTEXITCODE" } })
        if ($pullErr) { Write-Host "$pullErr" -ForegroundColor Red }
        if ("$pullErr" -match "198\.18\.|non-public") { $Failed.Add("大模型 $want 下不了：网络代理（Clash 这类，可能装在路由器上）开着 fake-ip 模式，Ollama 不接受它给的地址。关掉代理，或者在代理的 fake-ip 排除名单里加 *.r2.cloudflarestorage.com 和 registry.ollama.ai，再运行一次 -Step model") | Out-Null }
        elseif ($pullErr) { $Failed.Add("大模型 $want 没下完：再运行一次 -Step model 会接着下。开着 Clash 这类代理时先关掉") | Out-Null }
    }
    if (-not $ollama) { $Todo.Add("Ollama 没装上$(if ($oErr) { "（$oErr）" })：再运行一次 -Step model 会接着下；还不行，用浏览器从 https://www.modelscope.cn/models/Lixiang/ollama-release/files 选最新版本下载 OllamaSetup.exe，双击装好再运行 -Step model。不想等，可以先用省显卡模式（-Step model -Model none）或在设置页接远程 AI") | Out-Null }
}

# 把推荐的设置写进 config.local.toml（只写还没设过的，不动你自己改过的）
$local = Join-Path $Companion "config.local.toml"
$text = if (Test-Path $local) { Get-Content $local -Raw -Encoding UTF8 } else { "# 本机设置，覆盖 config.toml。删掉这个文件 = 恢复默认。`r`n" }
$changed = $false
if (-not (Doing "model") -or $pullErr) { }   # 没下成就别写进设置，不然她会只剩固定台词
elseif ($text -notmatch "(?m)^\s*\[llm\]") {
    if ($rec.mode -eq "local" -and $want -ne "qwen3.5:4b") { $text += "`r`n[llm]`r`nmodel = `"$want`"`r`n"; $changed = $true }
    elseif ($rec.mode -eq "nogpu") { $text += "`r`n[llm]`r`n# 省显卡模式（安装时按体检结果设的）。想聊天：设置页 → 灵智 里接远程 AI 或改回 true`r`nenabled = false`r`n"; $changed = $true }
} elseif ($rec.mode -eq "local") {
    $cur = [regex]::Match($text, '(?m)^\s*model\s*=\s*"([^"]+)"').Groups[1].Value
    if ($cur -and $cur -ne $want -and $models -notcontains $cur) { $Todo.Add("设置里选的大模型是 $cur，但没下载。把 companion\config.local.toml 的 [llm] model 改成 $want，或者问过玩家再运行 -Step model -Model $cur") | Out-Null }
    else { Info "大模型" "config.local.toml 里已经有 [llm]，没动它。要换模型在设置页 → 灵智 里改" }
}
if ($GameDir -and -not (Find-Game) -and $text -notmatch "(?m)^\s*game_dir\s*=") {
    $text += "`r`n[game]`r`ngame_dir = `"$($GameDir.Replace('\', '/'))`"`r`n"; $changed = $true
}
if ($changed) {
    [System.IO.File]::WriteAllText($local, $text, (New-Object System.Text.UTF8Encoding($false)))
    Info "设置" "已写进 companion\config.local.toml"
}

if (Doing "companion") {
Title "第 5 步：装陪伴程序的依赖并检查"
$env:SPIRITPAL_MODEL = $(if ($want) { $want } else { "none" })
$env:SPIRITPAL_NO_PAUSE = "1"
$bat = "`"$(Join-Path $Companion 'setup.bat')`""
$global:LASTEXITCODE = 1
if ($Yes) { & cmd /c $bat 2>&1 | ForEach-Object { if ("$_" -notmatch "RemoteException$") { Write-Host "$_" } } } else { & cmd /c $bat }   # -Yes 时逐行转一遍，install-log.txt 里才看得到进度
if (-not (Test-Path $venv)) { $Failed.Add("陪伴程序的依赖没装好，看上面 setup.bat 的提示") | Out-Null }
elseif ($LASTEXITCODE -eq 1) { $Failed.Add("有依赖没装上，看上面 pip 的报错；再运行一次 -Step companion 会接着装") | Out-Null }
elseif ($LASTEXITCODE) { $Todo.Add("环境检查有没过的项，看上面 [✗] 那几行") | Out-Null }
}
if ((Doing "voice") -and (Test-Path $venv) -and (Ask "现在把语音识别和语音合成的模型下好吗（约 1.5GB，不下的话第一次启动时再下）")) {
    Title "第 6 步：下载语音模型"
    Push-Location $Companion
    $global:LASTEXITCODE = 1
    if ($Yes) { & $venv -u -m spiritpal --prepare 2>&1 | ForEach-Object { if ("$_" -notmatch "RemoteException$") { Write-Host "$_" } } } else { & $venv -m spiritpal --prepare }
    if ($LASTEXITCODE) { $Failed.Add("语音模型没下完：再运行一次 -Step voice 会接着下") | Out-Null }
    Pop-Location
} elseif ($Step -eq "voice") { $Failed.Add("还没装陪伴程序的依赖：先运行 -Step companion") | Out-Null }

if ($Step -ne "all" -or $Failed.Count -or $Todo.Count) { Finish }
Title "装好了"
Write-Host "1. 启动游戏、读档（用「无边框窗口」模式）"
Write-Host "2. 双击桌面上的「零伴 ZeroPal」图标（没有的话双击 companion\start.bat）"
Write-Host "3. 按住 Esc 下面那个 `` 键说话，松开她就回答"
Write-Host "想换形象、声音、性格：开始菜单里打开「零伴设置」，或双击 companion\settings.bat。出问题看 docs\排错.md。"
Finish
