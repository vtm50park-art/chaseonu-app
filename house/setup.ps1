# 새 집 처음 깔기 — 윈도우 11 을 막 새로 깐 PC 용.
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
# - 이미 깔린 것은 건너뛴다. 끊기면 다시 돌리면 이어진다.
# - 단계마다 「됨 / 안 됨」 한 줄. 끝에 자가 점검 표.
# - 로그인 · 비밀번호 · 열쇠는 묻지 않는다. 마지막에 어디서 하는지만 적어 준다.
#   -Root C:\다른자리   모델 · 그림 · 자료가 놓일 자리(기본 C:\chaseonu-house)
#   -OneBrain           기본 두뇌와 사진 보는 모델만 받는다(그냥 돌리면 단추 하나로 오갈 빠른 두뇌까지)
#   -SkipBrain -SkipComfy -SkipCheck   그 단계를 뒤로 미룬다
param([string]$Root = "C:\chaseonu-house", [switch]$OneBrain, [switch]$SkipBrain, [switch]$SkipComfy, [switch]$SkipCheck)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
$OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"
$House = Split-Path -Parent $MyInvocation.MyCommand.Path
$Config = Join-Path $House "config.json"
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$Rows = New-Object System.Collections.ArrayList
$TaskName = "새 집"

function Row([string]$name, [bool]$ok, [string]$say) {
    $say = ($say -replace "\s+", " ").Trim()
    if ($say.Length -gt 300) { $say = $say.Substring(0, 300) }
    [void]$Rows.Add([pscustomobject]@{ "단계" = $name; "결과" = $(if ($ok) { "됨" } else { "안 됨" }); "내용" = $say })
    Write-Host ("[{0}] {1} — {2}" -f $(if ($ok) { "됨" } else { "안 됨" }), $name, $say)
}
function Step([string]$name, [scriptblock]$do) {
    Write-Host ""
    Write-Host "== $name"
    try { Row $name $true ([string](& $do | Select-Object -Last 1)); return } catch { Row $name $false $_.Exception.Message }
}
function Refresh-Path {
    $all = @([Environment]::GetEnvironmentVariable("Path", "Machine"), [Environment]::GetEnvironmentVariable("Path", "User"), $env:Path) -join ";"
    $env:Path = (@($all -split ";" | Where-Object { $_ } | Select-Object -Unique)) -join ";"
}
# 화면에 그대로 흘려보내며 돌리고 끝 번호만 돌려준다(PowerShell 5.1 은 오류 줄이 나오면 멈추므로 이 안에서만 푼다)
function Run([string]$exe, [string[]]$list) {
    $was = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $exe @list 2>&1 | ForEach-Object { Write-Host "  $_" }; return $LASTEXITCODE } finally { $ErrorActionPreference = $was }
}
function Find-Python {
    $tries = @()
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) { $tries += ,@($py.Source, "-3") }
    $c = Get-Command python -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { $tries += ,@($c.Source) }
    Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | ForEach-Object { $tries += ,@($_.FullName) }
    foreach ($t in $tries) {
        $exe = $t[0]; $pre = @($t | Select-Object -Skip 1)
        try {
            $v = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2]); print(sys.executable)" 2>$null
            if ($v -and ([version]$v[0] -ge [version]"3.11")) { return [string]$v[1] }
        } catch { }
    }
    return $null
}
function Find-Exe([string]$name, [string[]]$places) {
    $c = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return [string]$c.Source }
    foreach ($p in $places) { if ($p -and (Test-Path -LiteralPath $p)) { return $p } }
    return $null
}
# 막 깐 윈도우는 winget 이 들어 있어도 아직 켜지지 않은 때가 있다. 한 번 깨워 본다
function Have-Winget {
    if (Get-Command winget -ErrorAction SilentlyContinue) { return $true }
    try { Add-AppxPackage -RegisterByFamilyName -MainPackage "Microsoft.DesktopAppInstaller_8wekyb3d8bbwe" -ErrorAction Stop } catch { }
    $env:Path += ";$env:LOCALAPPDATA\Microsoft\WindowsApps"
    return [bool](Get-Command winget -ErrorAction SilentlyContinue)
}
# winget 이 끝내 없을 때: 만든 곳에서 곧바로 받아 조용히 깐다
function Direct([string]$id) {
    $dir = Join-Path $env:TEMP "house-setup"
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $get = { param($url, $name) $to = Join-Path $dir $name; Write-Host "  받습니다 · $url"; Invoke-WebRequest -Uri $url -OutFile $to -UseBasicParsing; $to }
    switch ($id) {
        "Python.Python.3.12" { $f = & $get "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" "python.exe"; $a = "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1" }
        "Git.Git" {
            $x = (Invoke-RestMethod -Uri "https://api.github.com/repos/git-for-windows/git/releases/latest").assets | Where-Object { $_.name -match "^Git-[\d.]+-64-bit\.exe$" } | Select-Object -First 1
            $f = & $get $x.browser_download_url "git.exe"; $a = "/VERYSILENT /NORESTART /SP- /SUPPRESSMSGBOXES"
        }
        "Microsoft.VCRedist.2015+.x64" { $f = & $get "https://aka.ms/vs/17/release/vc_redist.x64.exe" "vc_redist.exe"; $a = "/install /quiet /norestart" }
        "Ollama.Ollama" { $f = & $get "https://ollama.com/download/OllamaSetup.exe" "ollama.exe"; $a = "/VERYSILENT /NORESTART /SUPPRESSMSGBOXES" }
        "Google.Chrome" { $m = & $get "https://dl.google.com/chrome/install/googlechromestandaloneenterprise64.msi" "chrome.msi"; $f = "msiexec.exe"; $a = "/i `"$m`" /qn /norestart" }
        "Gyan.FFmpeg" {
            $z = & $get "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" "ffmpeg.zip"
            Expand-Archive -LiteralPath $z -DestinationPath (Join-Path $dir "ffmpeg") -Force
            $bin = Join-Path $Root "bin"
            New-Item -ItemType Directory -Force -Path $bin | Out-Null
            Get-ChildItem (Join-Path $dir "ffmpeg") -Recurse -Include "ffmpeg.exe", "ffprobe.exe" | Copy-Item -Destination $bin -Force
            $was = [string][Environment]::GetEnvironmentVariable("Path", "User")
            if (($was -split ";") -notcontains $bin) { [Environment]::SetEnvironmentVariable("Path", ($was.TrimEnd(";") + ";" + $bin).TrimStart(";"), "User") }
            return
        }
    }
    # -Wait 는 깔개가 띄운 프로그램까지 기다린다. 올라마는 다 깔고 스스로 켜져 있어 영영 끝나지 않으므로 깔개만 기다린다
    $p = Start-Process -FilePath $f -ArgumentList $a -PassThru
    $null = $p.Handle
    $p.WaitForExit()
    Write-Host "  깔기 끝 번호 $($p.ExitCode)"
}
# 이미 있으면 그대로, 없으면 winget 으로, 그것도 안 되면 만든 곳에서 곧바로
function Need([string]$id, [scriptblock]$find) {
    $at = & $find
    if ($at) { return "이미 있음 · $at" }
    $code = "없음"
    if (Have-Winget) {
        $code = Run "winget" @("install", "--id", $id, "-e", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity")
        Refresh-Path
        $at = & $find
    }
    if (-not $at) {
        Direct $id
        Refresh-Path
        $at = & $find
    }
    if (-not $at) { throw "winget($code)으로도, 곧바로 받아서도 깔리지 않았습니다($id). 인터넷을 본 뒤 다시 돌리면 이어집니다. 관리자로 연 PowerShell 인지도 봅니다" }
    return "깔았음 · $at"
}
function Ollama-Exe { Find-Exe "ollama" @("$env:LOCALAPPDATA\Programs\Ollama\ollama.exe", "$env:ProgramFiles\Ollama\ollama.exe") }
# 바로가기는 영어 이름으로 만든 뒤 이름을 바꾼다(윈도우 글자 설정이 한국어가 아니면 한글 이름으로는 저장되지 않는다)
function Link([string]$to, [string]$line) {
    $tmp = Join-Path $House "house-link.lnk"
    $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($tmp)
    $lnk.TargetPath = "powershell.exe"; $lnk.Arguments = $line; $lnk.WorkingDirectory = $House; $lnk.WindowStyle = 7
    $lnk.IconLocation = (Join-Path $House "static\face\app.ico") + ",0"
    $lnk.Save()
    Move-Item -LiteralPath $tmp -Destination $to -Force
}
# 관리자 창에서 풀린 그림 엔진 폴더는 관리자만 열 수 있게 잠겨 있다(파이썬 3.12.4 부터 임시 폴더가 그렇다). 집은 보통 권한으로 켜지므로 윗 폴더의 권한을 그대로 물려받게 한다
function Open-Folder([string]$dir) {
    $dir = [IO.Path]::GetFullPath($dir)
    if (-not (Get-Acl -LiteralPath $dir).AreAccessRulesProtected) { return }
    Write-Host "  폴더 권한을 맞춥니다(1~2분) · $dir"
    $code = Run "icacls.exe" @($dir, "/reset", "/T", "/C", "/Q")
    if ($code -ne 0) { throw "그림 엔진 폴더의 권한을 맞추다 멈췄습니다($code). 관리자로 연 PowerShell 에서 다시 돌리면 이어집니다" }
}
function Read-Config { [IO.File]::ReadAllText($Config, $Utf8) | ConvertFrom-Json }
function Ollama-Up([string]$url) { try { [void](Invoke-RestMethod -Uri "$url/api/version" -TimeoutSec 3); return $true } catch { return $false } }

Refresh-Path
Write-Host "새 집을 깝니다. 코드 자리: $House · 모델과 자료 자리: $Root"

Step "파이썬" { Need "Python.Python.3.12" { Find-Python } }
Step "git" { Need "Git.Git" { Find-Exe "git" @("$env:ProgramFiles\Git\cmd\git.exe") } }
# 그림 엔진과 받아쓰기가 쓰는 마이크로소프트 실행 파일(msvcp140.dll). 막 깐 윈도우에는 없을 수 있다
Step "실행 파일 묶음" { Need "Microsoft.VCRedist.2015+.x64" { $d = "$env:SystemRoot\System32\msvcp140.dll"; if (Test-Path -LiteralPath $d) { $d } } }
Step "ffmpeg" { Need "Gyan.FFmpeg" { Find-Exe "ffmpeg" @("$env:LOCALAPPDATA\Microsoft\WinGet\Links\ffmpeg.exe", (Join-Path $Root "bin\ffmpeg.exe")) } }
Step "크롬" { Need "Google.Chrome" { Find-Exe "chrome" @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") } }
Step "올라마" {
    $say = Need "Ollama.Ollama" { Ollama-Exe }
    # 두뇌를 메모리에 계속 올려 두고, 둘과 사진 보는 모델까지 함께 올려 둔다. 다음에 켜질 올라마부터 쓰인다.
    $want = @{ OLLAMA_KEEP_ALIVE = "-1"; OLLAMA_MAX_LOADED_MODELS = "3"; OLLAMA_NUM_PARALLEL = "1"; OLLAMA_FLASH_ATTENTION = "1" }
    $new = $false
    foreach ($k in $want.Keys) {
        if (-not [Environment]::GetEnvironmentVariable($k, "User")) {
            [Environment]::SetEnvironmentVariable($k, $want[$k], "User")
            Set-Item -Path "Env:$k" -Value $want[$k]
            $new = $true
        }
    }
    if ($new) {      # 방금 깔려 켜진 올라마는 옛 값을 들고 있으니 한 번 다시 켠다
        Get-Process -Name "ollama app", "ollama" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
        Start-Process -FilePath (Ollama-Exe) -ArgumentList "serve" -WindowStyle Hidden
    }
    $say
}

Step "새 집" {
    $py = Find-Python
    if (-not $py) { throw "파이썬 단계가 되면 이어집니다" }
    New-Item -ItemType Directory -Force -Path $Root | Out-Null
    $venv = Join-Path $Root "py\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venv)) {
        $code = Run $py @("-m", "venv", (Join-Path $Root "py"))
        if ($code -ne 0) { throw "이 집만 쓰는 파이썬 방을 만들다 멈췄습니다($code). 다시 돌리면 이어집니다" }
    }
    $made = -not (Test-Path -LiteralPath $Config)
    $t = [IO.File]::ReadAllText($(if ($made) { Join-Path $House "config.example.json" } else { $Config }), $Utf8)
    if ($made) { $t = $t.Replace("C:/chaseonu-house", $Root.TrimEnd("\").Replace("\", "/")) }
    # 비어 있는 칸만 채운다. 적어 둔 값은 그대로 둔다
    $gb = 0
    try { $gb = [int][math]::Round((Get-CimInstance Win32_PhysicalMemory | Measure-Object Capacity -Sum).Sum / 1073741824) } catch { }
    $t = $t.Replace('"python": ""', '"python": "' + $venv.Replace("\", "/") + '"')
    $t = $t.Replace('"memory_gb": 0,', '"memory_gb": ' + $gb + ',')      # 그래픽 몫을 떼어 둔 뒤에도 꽂힌 메모리 전체를 적는다
    [IO.File]::WriteAllText($Config, $t, $Utf8)
    $say = $(if ($made) { "설정을 만들었음 · 메모리 $gb GB" } else { "설정은 있던 것 그대로" })
    $cfg = Read-Config
    $t = $cfg.tools
    foreach ($d in @($cfg.data_dir, (Split-Path -Parent $cfg.log_file), $t.files_dir, $t.images_dir, $t.videos_dir, $t.pc_work_dir, $t.comfy_workflows_dir, $t.browser_download_dir, $cfg.media_edit.out_dir)) {
        if ($d) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
    }
    $say
}

Step "문서와 링크 읽기" {
    $py = [string](Read-Config).tools.python
    # PDF · 영상 링크 · 받아쓰기. 받아쓰기 모델(약 1.6GB)은 영상을 처음 볼 때 한 번만 받는다
    $code = Run $py @("-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "pypdfium2", "yt-dlp", "faster-whisper")
    if ($code -ne 0) { throw "부품을 받다가 멈췄습니다($code). 다시 돌리면 이어집니다. 이것 없이도 대화와 그림은 됩니다" }
    "PDF · 영상 링크 · 받아쓰기 부품이 있음"
}

Step "두뇌 받기" {
    if ($SkipBrain) { return "이번에는 건너뜀. 집 안 창고에서도 받을 수 있습니다" }
    $cfg = Read-Config
    $exe = Ollama-Exe
    if (-not $exe) { throw "올라마 단계가 되면 이어집니다" }
    if (-not (Ollama-Up $cfg.ollama_url)) { Start-Process -FilePath $exe -ArgumentList "serve" -WindowStyle Hidden }
    foreach ($i in 1..60) { if (Ollama-Up $cfg.ollama_url) { break }; Start-Sleep -Seconds 1 }
    $names = @([string]$cfg.model, [string]$cfg.eye_model)      # 대화하는 것과 사진 보는 것부터
    if (-not $OneBrain) { $names += @($cfg.brain_pair) }
    foreach ($n in ($names | Where-Object { $_ } | Select-Object -Unique)) {
        $have = @((Invoke-RestMethod -Uri "$($cfg.ollama_url)/api/tags" -TimeoutSec 10).models | ForEach-Object { $_.name })
        if ($have -contains $n) { Write-Host "  이미 있음 · $n"; continue }
        Write-Host "  받습니다 · $n (수 GB ~ 수십 GB 라 오래 걸립니다. 끊겨도 받던 데서 이어집니다)"
        $code = 1
        foreach ($i in 1..5) { & $exe pull $n; $code = $LASTEXITCODE; if ($code -eq 0) { break }; Start-Sleep -Seconds 5 }
        if ($code -ne 0) { throw "$n 을 받다가 멈췄습니다. 다시 돌리면 받던 데서 이어집니다" }
    }
    $names -join " · "
}

Step "켜질 때 저절로 켜지기" {
    $line = '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + (Join-Path $House "start.ps1") + '" -Quiet'
    $me = "$env:USERDOMAIN\$env:USERNAME"
    try {
        $act = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $line -WorkingDirectory $House
        $set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
        $who = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $TaskName -Action $act -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $me) -Settings $set -Principal $who -Force -ErrorAction Stop | Out-Null
        "작업 스케줄러 「$TaskName」 · 이 사용자가 윈도우에 들어올 때"
    } catch {      # 관리자가 아닌 창에서는 작업 등록이 막히는 PC 가 있다 → 시작 폴더 바로가기
        Link (Join-Path ([Environment]::GetFolderPath("Startup")) "$TaskName.lnk") $line
        "시작 폴더 바로가기로 걸었음"
    }
}

Step "바탕화면 바로가기" {
    Link (Join-Path ([Environment]::GetFolderPath("Desktop")) "차선우.lnk") ('-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + (Join-Path $House "start.ps1") + '"')
    "두 번 누르면 켜지고 화면이 열립니다"
}

Step "그림 엔진(ComfyUI)" {
    if ($SkipComfy) { return "이번에는 건너뜀. 다시 돌리면 깔립니다" }
    $cfg = Read-Config
    if (Test-Path -LiteralPath (Join-Path $cfg.tools.comfy_dir "main.py")) { Open-Folder (Split-Path -Parent $cfg.tools.comfy_dir); return "이미 있음 · $($cfg.tools.comfy_dir)" }
    $code = Run ([string]$cfg.tools.python) @("-u", (Join-Path $House "app.py"), "--config", $Config, "--comfy")
    $cfg = Read-Config
    if (Test-Path -LiteralPath $cfg.tools.comfy_dir) { Open-Folder (Split-Path -Parent $cfg.tools.comfy_dir) }
    if ($code -ne 0) { throw "깔다가 멈췄습니다(까닭은 바로 위 줄). 받아 둔 것은 남아 있어 다시 돌리면 이어집니다" }
    "깔았음 · $($cfg.tools.comfy_dir) · 그림 모델은 집 안 창고에서 받습니다"
}

if (-not $SkipCheck -and (Test-Path -LiteralPath $Config)) {
    Write-Host ""
    Write-Host "== 자가 점검(두뇌 한 마디 · 도구 목록 · 그림 엔진 · 크롬)"
    $cfg = Read-Config
    # 이 집이 이미 켜져 있으면 크롬 자리가 겹치므로, 이 폴더의 app.py 만 잠깐 끈다
    Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains((Join-Path $House "app.py")) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    $was = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $out = @(& ([string]$cfg.tools.python) "-u" (Join-Path $House "app.py") "--config" $Config "--check" 2>$null)
    $ErrorActionPreference = $was
    foreach ($l in $out) {
        $c = @([string]$l -split "\|" | ForEach-Object { $_.Trim() })
        if ($c.Count -ge 3) { [void]$Rows.Add([pscustomobject]@{ "단계" = "점검: " + $c[1]; "결과" = $c[0]; "내용" = ($c[2..($c.Count - 1)] -join " · ") }) }
    }
    if (-not $out.Count) { Row "자가 점검" $false "점검이 시작되지 않았습니다. start.ps1 을 돌리면 까닭이 적힌 파일 자리가 나옵니다" }
}

Write-Host ""
Write-Host "================ 모아 보기"
$Rows | Format-Table -AutoSize -Wrap | Out-String -Width 200 | Write-Host
$left = @($Rows | Where-Object { $_."결과" -eq "안 됨" }).Count
if ($left) { Write-Host "안 된 것이 $left 개 있습니다. 까닭을 본 뒤 이 파일을 다시 돌리면 된 것은 건너뛰고 이어집니다." }
Write-Host "이제 사람이 할 일:"
Write-Host "  1) 바탕화면 「차선우」 → 첫 비밀번호 정하기(이 PC 화면에서만 열립니다)"
Write-Host "  2) 첫 만남에서 부르는 말 · 말투 보기(차선우 · 본부장님으로 되어 있습니다)"
Write-Host "  3) 필요할 때: 화면의 열쇠(허깅페이스 · Civitai) · 잇기(바깥 도구) · 이 집이 여는 크롬 창에서 사이트 로그인"
Write-Host "  4) 크롬 손: 화면에서 「크롬 열어 줘」 → 열린 크롬 창에 적힌 세 줄대로 확장을 한 번 넣기(SETUP.md 6번)"
if (Test-Path -LiteralPath $Config) {
    # 이 창은 관리자다. 집과 크롬까지 관리자로 켜지지 않게, 걸어 둔 작업(보통 권한)으로 켜고 뜨기를 기다린다. 안 되면 아래 줄이 켠다
    try {
        Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
        $u = "http://127.0.0.1:$([int](Read-Config).port)/api/state"
        foreach ($i in 1..60) { try { [void](Invoke-RestMethod -Uri $u -TimeoutSec 2); break } catch { Start-Sleep -Seconds 1 } }
    } catch { }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $House "start.ps1")
}
exit $left
