#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""영상 모델 받는 한 줄(윈도우 PowerShell 5.1 에 그대로 붙여 넣는 것)을 mcp/video_models.json 에서 만든다 — 손으로 적지 않는다.

  python scripts/video_download_line.py [--sets best,fast,finish] [--models "C:\\chaseonu\\comfy\\ComfyUI_windows_portable\\ComfyUI\\models"]
하는 일: 받을 용량과 남은 디스크를 먼저 적고 모자라면 멈춤 → 파일마다 이미 있으면 건너뜀(크기가 다르면 건드리지 않음) → 이어 받기 → 크기·sha256 대조 → 맞으면 제 이름으로.
지우는 명령 없음(지문이 다르면 이름 끝에 .bad 를 붙여 옆에 둔다). 저장소 판(revision)은 고정.
"""
import argparse
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PS = (
    "& { $m='{M}'; $curl='curl.exe'; "
    "if(!(Test-Path $m)){ Write-Host \"ComfyUI 모델 폴더가 없습니다: $m\"; return }; "
    "$l='{L}' -split ';' | ForEach-Object { $a=$_ -split '\\|'; [pscustomobject]@{ d=$a[0]; b=[long]$a[1]; s=$a[2]; u=$a[3]; f=(Join-Path (Join-Path $m $a[0]) ($a[3] -split '/')[-1]) } }; "
    "$need=0; foreach($x in $l){ if(!(Test-Path $x.f)){ $h=0; if(Test-Path ($x.f+'.dl')){ $h=(Get-Item ($x.f+'.dl')).Length }; $need+=$x.b-$h } }; "
    "$free=(Get-Item $m).PSDrive.Free; "
    "Write-Host ('받을 것 {0:N1}GB · 남은 디스크 {1:N1}GB' -f ($need/1GB),($free/1GB)); "
    "if($free -lt $need+2GB){ Write-Host '디스크가 모자라 시작하지 않았습니다. 비운 뒤 다시 붙여 넣어 주세요.'; return }; "
    "$i=0; $ok=0; foreach($x in $l){ $i++; $n=Split-Path $x.f -Leaf; $t=$x.f+'.dl'; "
    "if(Test-Path $x.f){ if((Get-Item $x.f).Length -eq $x.b){ Write-Host \"[$i/$($l.Count)] $n - 이미 있음, 건너뜀\"; $ok++ } else { Write-Host \"[$i/$($l.Count)] $n - 같은 이름의 크기가 다른 파일이 있어 건드리지 않음\" }; continue }; "
    "New-Item -ItemType Directory -Force (Split-Path $x.f) | Out-Null; Write-Host ('[{0}/{1}] {2} - {3:N1}GB 받는 중' -f $i,$l.Count,$n,($x.b/1GB)); "
    "$miss=0; $had=0; while($miss -lt 20){ if(Test-Path $t){ $had=(Get-Item $t).Length }; if($had -ge $x.b){ break }; "
    "& $curl -L --fail -C - -o $t $x.u; $now=0; if(Test-Path $t){ $now=(Get-Item $t).Length }; if($now -ge $x.b){ break }; if($now -gt $had){ $miss=0 } else { $miss++ }; Start-Sleep 5 }; "
    "if(!(Test-Path $t) -or (Get-Item $t).Length -lt $x.b){ Write-Host \"$n - 끝까지 받지 못했습니다. 같은 줄을 다시 붙여 넣으시면 이어 받습니다.\"; return }; "
    "Write-Host \"$n - 지문 맞춰 보는 중\"; "
    "if((Get-Item $t).Length -eq $x.b -and (Get-FileHash $t -Algorithm SHA256).Hash -eq $x.s){ Rename-Item $t $n; $ok++; Write-Host \"$n - 다 받음(지문 맞음)\" } "
    "else { Rename-Item $t ($n+'.bad-'+(Get-Date -Format 'MMddHHmmss')); Write-Host \"$n - 지문이 달라 쓰지 않았습니다. 같은 줄을 다시 붙여 넣으시면 처음부터 받습니다.\" } }; "
    "Write-Host \"끝 - $ok / $($l.Count) 개 준비됨\" }")


def line(sets, models, base="https://huggingface.co", table=None) -> str:
    with open(table or os.path.join(HERE, "..", "mcp", "video_models.json"), encoding="utf-8") as f:
        t = json.load(f)
    rows = ["|".join((m["folder"], str(m["bytes"]), m["sha256"], f"{base}/{m['repo']}/resolve/{m['revision']}/{m['path']}")) for s in sets for m in t["files"] if m["set"] == s]
    out = PS.replace("{M}", models).replace("{L}", ";".join(rows))
    assert "\n" not in out and out.count("'") % 2 == 0
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="best,fast,finish")
    ap.add_argument("--models", default="C:\\chaseonu\\comfy\\ComfyUI_windows_portable\\ComfyUI\\models")
    a = ap.parse_args()
    print(line(a.sets.split(","), a.models))
