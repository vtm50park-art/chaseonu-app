# 차선우 앱 되돌리기 — 스스로 고친 뒤 앱이 안 켜지거나 이상할 때(두뇌도 앱도 필요 없음)
# - 오른쪽 단추 → 「PowerShell 에서 실행」. 마지막 고침 하나를 되돌리고 앱을 켠다. 한 번 더 실행하면 그 전 고침까지.
# - .\되돌리기.ps1 -First : 남아 있는 가장 오래된 백업(처음 판) 전체로 되돌린다.
# - 대화·사진·자료는 건드리지 않는다. 되돌리기 직전의 판도 백업해 둔다.
param([switch]$First)
$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Config = Join-Path $AppDir "config.json"
$DataDir = Join-Path $AppDir "data"
try {
    $cfg = Get-Content -LiteralPath $Config -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($cfg.data_dir) { $DataDir = $(if ([IO.Path]::IsPathRooted([string]$cfg.data_dir)) { [string]$cfg.data_dir } else { Join-Path $AppDir ([string]$cfg.data_dir) }) }
} catch { }
$SelfDir = Join-Path $DataDir "self"
if (-not (Test-Path -LiteralPath (Join-Path $SelfDir "backup"))) {
    Write-Host "되돌릴 백업이 없습니다($SelfDir)."
    exit 1
}
# 파이썬: 앱이 마지막으로 켜졌을 때 쓰던 것 → 없으면 찾기(3.11 이상)
$Python = $null
try {
    $a = Get-Content -LiteralPath (Join-Path $SelfDir "app.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($a.python -and (Test-Path -LiteralPath $a.python)) { $Python = @([string]$a.python) }
} catch { }
if (-not $Python) {
    $cands = @()
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) { $cands += ,@($py.Source, "-3") }
    foreach ($name in @("python", "python3")) {
        $c = Get-Command $name -ErrorAction SilentlyContinue
        if ($c -and $c.Source -notlike "*WindowsApps*") { $cands += ,@($c.Source) }
    }
    foreach ($cand in $cands) {
        $exe = $cand[0]; $pre = @($cand | Select-Object -Skip 1)
        try {
            $v = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($v -and ([version]$v -ge [version]"3.11")) { $Python = $cand; break }
        } catch { }
    }
}
if (-not $Python) {
    Write-Host "파이썬 3.11 이상을 찾지 못했습니다."
    exit 1
}
# 도우미는 백업 속의 것부터(지금 앱의 것은 망가졌을 수 있음)
$Helper = Join-Path $AppDir "self_restart.py"
$nums = Get-ChildItem -LiteralPath (Join-Path $SelfDir "backup") -Directory | Where-Object { $_.Name -match "^\d+$" } | Sort-Object { [int]$_.Name } -Descending
foreach ($d in $nums) {
    $h = Join-Path $d.FullName "app/self_restart.py"
    if (Test-Path -LiteralPath $h) { $Helper = $h; break }
}
$exe = $Python[0]; $pre = @($Python | Select-Object -Skip 1)
$env:PYTHONIOENCODING = "utf-8"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
Write-Host "되돌리는 중입니다. 1분쯤 걸립니다."
$mode = $(if ($First) { "--undo-first" } else { "--undo-last" })
& $exe @pre $Helper $mode --data $DataDir
exit $LASTEXITCODE
