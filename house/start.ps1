# 새 집 켜기 — 두 번 눌러도 하나만 켜진다. 이 집의 폴더만 쓴다.
#   .\start.ps1          켜고 인터넷 창을 연다
#   .\start.ps1 -Quiet   켜기만 한다(PC 가 켜질 때 저절로 켜지는 길)
param([switch]$Quiet)
$ErrorActionPreference = "Stop"
$House = Split-Path -Parent $MyInvocation.MyCommand.Path
$Config = Join-Path $House "config.json"
$Utf8 = New-Object System.Text.UTF8Encoding($false)

if (-not (Test-Path -LiteralPath $Config)) {
    Copy-Item -LiteralPath (Join-Path $House "config.example.json") -Destination $Config
    Write-Host "설정 파일을 만들었습니다: $Config"
}
$Cfg = [IO.File]::ReadAllText($Config, $Utf8) | ConvertFrom-Json
$Port = $(if ($Cfg.port) { [int]$Cfg.port } else { 8190 })
$Url = "http://127.0.0.1:$Port"

function Test-House {
    try { $r = Invoke-RestMethod -Uri "$Url/api/state" -TimeoutSec 2; return ($null -ne $r.setup) } catch { return $false }
}

if (-not (Test-House)) {
    $busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($busy) {
        Write-Host "$Port 번 문을 다른 프로그램(PID $($busy.OwningProcess))이 쓰고 있습니다. config.json 의 port 를 다른 숫자로 바꾸면 켜집니다."
        exit 1
    }
    # 파이썬: 설정에 적힌 것 → py → python → 흔한 자리
    $Python = $null
    $tries = @()
    if ($Cfg.tools.python) { $tries += ,@([string]$Cfg.tools.python) }
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) { $tries += ,@($py.Source, "-3") }
    $c = Get-Command python -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { $tries += ,@($c.Source) }
    Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | ForEach-Object { $tries += ,@($_.FullName) }
    foreach ($t in $tries) {
        $exe = $t[0]; $pre = @($t | Select-Object -Skip 1)
        try {
            $v = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($v -and ([version]$v -ge [version]"3.11")) { $Python = $t; break }
        } catch { }
    }
    if (-not $Python) {
        Write-Host "파이썬 3.11 이상이 있으면 켜집니다. setup.ps1 을 돌리면 깔립니다."
        exit 1
    }
    $LogDir = Split-Path -Parent ([string]$Cfg.log_file)
    if (-not [IO.Path]::IsPathRooted($LogDir)) { $LogDir = Join-Path $House $LogDir }
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $env:PYTHONIOENCODING = "utf-8"
    $exe = $Python[0]; $pre = @($Python | Select-Object -Skip 1)
    $list = $pre + @("-u", ('"' + (Join-Path $House "app.py") + '"'), "--config", ('"' + $Config + '"'))
    $ErrLog = Join-Path $LogDir "start.err.log"
    $p = Start-Process -FilePath $exe -ArgumentList $list -WorkingDirectory $House -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $LogDir "start.out.log") -RedirectStandardError $ErrLog
    $up = $false
    foreach ($i in 1..60) {
        if (Test-House) { $up = $true; break }
        if ($p.HasExited) { break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $up) {
        Write-Host "켜는 중에 멈췄습니다. 까닭은 여기 적혀 있습니다: $ErrLog"
        exit 1
    }
}
Write-Host "켜져 있습니다: $Url"
if (-not $Quiet) { Start-Process $Url }
exit 0
