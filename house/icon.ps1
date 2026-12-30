# 바탕화면의 차선우 바로가기 그림을 차선우 얼굴로 바꾼다. 여는 곳은 그대로 두고 그림만 바꾼다. 몇 번 돌려도 같다.
#   .\icon.ps1
param([string]$Desktop = [Environment]::GetFolderPath("Desktop"))
$ErrorActionPreference = "Stop"
$House = Split-Path -Parent $MyInvocation.MyCommand.Path
$Ico = Join-Path $House "static\face\app.ico"
if (-not (Test-Path -LiteralPath $Ico)) { Write-Host "그림 파일이 없습니다: $Ico"; exit 1 }
$shell = New-Object -ComObject WScript.Shell
$n = 0
# 한글 이름으로는 저장되지 않는 PC 가 있어, 영어 이름으로 옮겨 고친 뒤 제자리에 덮는다
foreach ($f in @(Get-ChildItem -LiteralPath $Desktop -Filter "*.lnk" | Where-Object { $_.Name -like "차선우*" })) {
    $tmp = Join-Path $House "house-icon.lnk"
    Copy-Item -LiteralPath $f.FullName -Destination $tmp -Force
    $lnk = $shell.CreateShortcut($tmp)
    $lnk.IconLocation = "$Ico,0"
    $lnk.Save()
    Move-Item -LiteralPath $tmp -Destination $f.FullName -Force
    Write-Host "바꿈: $($f.Name)"
    $n++
}
if ($n) { & ie4uinit.exe -show } else { Write-Host "바탕화면에 차선우 바로가기가 없습니다" }
exit 0
