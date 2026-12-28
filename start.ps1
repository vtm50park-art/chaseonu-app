# 차선우 특보 앱 시작 (윈도 메인 PC)
# - 포트 두 개: 8090 = 터널이 가리키는 포트(밖에서 쓰는 화면) / 8091 = 메인 PC 화면 전용 관리 포트.
#   ** 터널은 8090 만 가리킨다. 8091 은 절대 터널에 연결하지 않는다. ** (8091 에서 연 화면만 기기 허용·첫 비밀번호 설정 가능)
# - 이미 8090(또는 config 의 port)에서 떠 있으면 다시 띄우지 않는다.
# - 파이썬 경로를 찾아 server.py 를 창 없이 띄운다.
# - 로그: 앱 폴더 옆 logs\chaseonu-app.out.log (대화 글·도구 결과 글은 찍히지 않는다)
# - 첫 실행: 비밀번호가 없으면 메인 PC 브라우저로 첫 설정 화면을 연다(터널보다 먼저, setup_local_only 기본 true).
$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Config = Join-Path $AppDir "config.json"
$LogDir = Join-Path (Split-Path -Parent $AppDir) "logs"
$OutLog = Join-Path $LogDir "chaseonu-app.out.log"
$ErrLog = Join-Path $LogDir "chaseonu-app.err.log"

if (-not (Test-Path $Config)) {
    Write-Host "config.json 이 없습니다. config.example.json 을 복사해 config.json 으로 만든 뒤 다시 실행하세요."
    exit 1
}
$Port = 8090
$AdminPort = 8091
try {
    $cfg = Get-Content $Config -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($cfg.port) { $Port = [int]$cfg.port }
    if ($null -ne $cfg.admin_port) { $AdminPort = [int]$cfg.admin_port }
} catch { }

# 1) 이미 떠 있는지
$busy = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "이미 실행 중입니다 (127.0.0.1:$Port, PID $($busy[0].OwningProcess)). 다시 띄우지 않습니다."
    exit 0
}

# 2) 파이썬 찾기 (3.11 이상)
$Python = $null
$candidates = @()
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) { $candidates += ,@($py.Source, "-3") }
foreach ($name in @("python", "python3")) {
    $c = Get-Command $name -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { $candidates += ,@($c.Source) }
}
Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "C:\Program Files\Python3*\python.exe" -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | ForEach-Object { $candidates += ,@($_.FullName) }
foreach ($cand in $candidates) {
    $exe = $cand[0]; $pre = @($cand | Select-Object -Skip 1)
    try {
        $v = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($v -and ([version]$v -ge [version]"3.11")) { $Python = $cand; break }
    } catch { }
}
if (-not $Python) {
    Write-Host "파이썬 3.11 이상을 찾지 못했습니다. python.org 에서 설치한 뒤 다시 실행하세요."
    exit 1
}

# 2-1) 스스로 고친 뒤 다시 켜다 만 일이 남아 있으면 그 도우미가 마저 켠다(안 켜지면 도우미가 전으로 되돌리고 켬)
$DataDir = Join-Path $AppDir "data"
if ($cfg -and $cfg.data_dir) { $DataDir = $(if ([IO.Path]::IsPathRooted([string]$cfg.data_dir)) { [string]$cfg.data_dir } else { Join-Path $AppDir ([string]$cfg.data_dir) }) }
$StateFile = Join-Path $DataDir "self/restart.json"
if (Test-Path -LiteralPath $StateFile) {
    try {
        $st = Get-Content -LiteralPath $StateFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if (@("waiting", "swapping", "switching", "watching") -contains $st.phase) {
            $Helper = Join-Path $DataDir ("self/backup/" + [string]$st.n + "/app/self_restart.py")
            if (Test-Path -LiteralPath $Helper) {
                $exe = $Python[0]; $pre = @($Python | Select-Object -Skip 1)
                & $exe @pre $Helper --resume --data $DataDir
                if ($LASTEXITCODE -ne 3) { exit $LASTEXITCODE }
            }
        }
    } catch { Write-Host "다시 켜기 기록을 읽지 못해 평소대로 켭니다." }
}

# 3) 띄우기
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$exe = $Python[0]; $pre = @($Python | Select-Object -Skip 1)
# 지난 실행 로그는 .1 로 하나만 남긴다(Start-Process 는 덧붙여 쓰기를 못 함)
foreach ($f in @($OutLog, $ErrLog)) { if (Test-Path $f) { Move-Item -Force $f "$f.1" } }
$argList = $pre + @("-u", ('"' + (Join-Path $AppDir "server.py") + '"'), "--config", ('"' + $Config + '"'))
$env:PYTHONIOENCODING = "utf-8"
$p = Start-Process -FilePath $exe -ArgumentList $argList -WorkingDirectory $AppDir -WindowStyle Hidden `
    -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog -PassThru
Start-Sleep -Seconds 2
$ok = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($ok) {
    Write-Host "차선우 특보 앱 시작 (PID $($p.Id))"
    Write-Host "  터널용 화면 : http://127.0.0.1:$Port   <- 터널 앱은 이 주소만 가리킵니다"
    if ($AdminPort -gt 0) {
        Write-Host "  메인 PC 전용: http://127.0.0.1:$AdminPort   <- 이 PC 의 인터넷 창에서만 엽니다(터널 연결 금지)"
    }
    Write-Host "로그: $OutLog"
    # 첫 비밀번호는 메인 PC 화면에서 먼저 정한다(setup_local_only 기본 true). 터널 연결은 그 뒤에.
    try {
        $st = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/state" -TimeoutSec 5
        if (-not $st.setup_done) {
            Write-Host ""
            Write-Host "아직 비밀번호가 없습니다. 이 메인 PC 화면에서 먼저 정하세요(터널 연결은 그 다음)."
            # 첫 설정은 관리 포트(8091) 화면에서만 되므로 그 주소를 연다(관리 포트를 끈 경우만 8090)
            $SetupPort = $(if ($AdminPort -gt 0) { $AdminPort } else { $Port })
            Write-Host "브라우저를 엽니다: http://127.0.0.1:$SetupPort"
            Start-Process "http://127.0.0.1:$SetupPort"
        }
    } catch { }
} else {
    Write-Host "시작하지 못했습니다. $ErrLog 를 확인하세요(대화 글은 들어 있지 않습니다)."
    exit 1
}
