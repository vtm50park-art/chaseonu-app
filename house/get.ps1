# First line for a freshly installed Windows 11 (no git, no python, no winget needed).
#   irm https://raw.githubusercontent.com/vtm50park-art/chaseonu-app/new-house/house/get.ps1 | iex
# Options go in $env:HOUSE_ARGS before that line, e.g.  $env:HOUSE_ARGS = "-SkipComfy"
# ASCII only: Windows PowerShell 5.1 reads piped text before any encoding is known.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$repo = "https://github.com/vtm50park-art/chaseonu-app.git"
$branch = "new-house"
$app = "C:\chaseonu-house\app"
function Find-Git {
    $c = Get-Command git -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $p = Join-Path $env:ProgramFiles "Git\cmd\git.exe"
    if (Test-Path $p) { return $p }
}
$git = Find-Git
if (-not $git) {
    Write-Host "Installing git ..."
    $x = (Invoke-RestMethod -Uri "https://api.github.com/repos/git-for-windows/git/releases/latest").assets | Where-Object { $_.name -match "^Git-[\d.]+-64-bit\.exe$" } | Select-Object -First 1
    $f = Join-Path $env:TEMP "git-setup.exe"
    Invoke-WebRequest -Uri $x.browser_download_url -OutFile $f -UseBasicParsing
    Start-Process -FilePath $f -ArgumentList "/VERYSILENT /NORESTART /SP- /SUPPRESSMSGBOXES" -Wait
    $git = Find-Git
}
if (-not $git) { throw "git was not installed. Open PowerShell as administrator and run the same line again." }
$ErrorActionPreference = "Continue"      # git writes progress to stderr
if (Test-Path $app) {
    # Also covers a half-finished clone, and a folder owned by the administrator window (safe.directory, this folder only)
    $g = @("-c", ("safe.directory=" + $app.Replace("\", "/")), "-C", $app)
    if (-not (Test-Path (Join-Path $app ".git\HEAD"))) { & $git init -q $app }
    & $git @g fetch --depth 1 $repo $branch
    if ($LASTEXITCODE -eq 0) {
        if (Test-Path (Join-Path $app ".git\index")) { & $git @g checkout -B $branch FETCH_HEAD } else { & $git @g checkout -f -B $branch FETCH_HEAD }
    }
} else {
    New-Item -ItemType Directory -Force -Path (Split-Path $app) | Out-Null
    & $git clone --depth 1 --branch $branch $repo $app
}
$setup = Join-Path $app "house\setup.ps1"
if (-not (Test-Path $setup)) { throw "The download did not finish. Run the same line again." }
$more = @(([string]$env:HOUSE_ARGS).Split(" ") | Where-Object { $_ })
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup @more
