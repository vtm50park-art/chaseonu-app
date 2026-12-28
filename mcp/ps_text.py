#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""6판 PowerShell 결과 정리 — pc_hands(출력 직후)와 server(카드 결과 칸)가 같이 쓴다.

- _x000D_ · _x000A_ (PowerShell 이 XML 로 내보낼 때 쓰는 줄바꿈 표기) → 진짜 줄바꿈.
- `#< CLIXML` 묶음(오류가 XML 로 직렬화된 것) → 오류 문장만 한 줄(예: 「경로가 없습니다: C:\\VTM\\…」).
- 원문은 건드리지 않고 따로 돌려준다(화면에서는 「원문 펼치기」에만).
표준 라이브러리만 쓴다. 모델 글은 여기에 들어오지 않는다 — 들어오는 것은 실행한 프로세스의 출력뿐.
"""
from __future__ import annotations

import html
import re

_X_RX = re.compile(r"_x([0-9A-Fa-f]{4})_")
_S_RX = re.compile(r'<S\s+S="(Error|Warning|warning|error|Information|Verbose|Debug)"\s*>(.*?)</S>', re.S)
_ANY_S_RX = re.compile(r"<S(?:\s+[^>]*)?>(.*?)</S>", re.S)
_CLIXML_RX = re.compile(r"#<\s*CLIXML\s*\r?\n?(<Objs\b.*?</Objs>)", re.S)
_QUOTED_RX = re.compile(r"['‘’\"“”]([A-Za-z]:\\[^'‘’\"“”]*|\\\\[^'‘’\"“”]+|[^'‘’\"“”]*[\\/][^'‘’\"“”]*)['‘’\"“”]")
_NOT_FOUND_HINTS = ("ItemNotFoundException", "PathNotFound", "DirectoryNotFoundException", "FileNotFoundException",
                    "존재하지 않으므로", "찾을 수 없습니다", "does not exist", "Cannot find path",
                    "Could not find a part of the path", "경로의 일부를 찾을 수 없습니다")
_NOISE_PREFIX = ("위치 줄:", "At line:", "+ CategoryInfo", "+ FullyQualifiedErrorId", "+ ", "    + ", "~")


def unescape_newlines(s: str) -> str:
    """CLIXML 밖 보통 출력: 줄바꿈 표기(_x000D_·_x000A_)만 푼다 — 정상 이름 file_x0041_name.txt 는 그대로(REWORK 1차 하)."""
    if not s:
        return ""
    s = re.sub(r"_x000[Dd]__x000[Aa]_|_x000[DdAa]_", "\n", s)
    return s.replace("\r\n", "\n").replace("\r", "\n")


def unescape_x(s: str) -> str:
    """_x000D__x000A_ 같은 표기를 진짜 글자로. 줄바꿈은 \\n 하나로 맞춘다."""
    if not s:
        return ""
    s = _X_RX.sub(lambda m: chr(int(m.group(1), 16)), s)
    return s.replace("\r\n", "\n").replace("\r", "\n")


def _clixml_lines(xml: str) -> tuple[list, list]:
    """(오류 줄들, 그 밖의 줄들). XML 파서를 쓰지 않는다(깨진 묶음도 최대한 읽게)."""
    errs, other = [], []
    for kind, body in _S_RX.findall(xml):
        txt = unescape_x(html.unescape(body))
        (errs if kind.lower() == "error" else other).append(txt)
    if not errs and not other:
        for body in _ANY_S_RX.findall(xml):
            other.append(unescape_x(html.unescape(body)))
    return errs, other


def error_sentence(text: str) -> str:
    """오류 글 여러 줄 → 쉬운 한 줄. 경로 없음이면 「경로가 없습니다: <경로>」.
    경로는 오류 문장 줄(「Get-Item : '…' 경로는 …」)과 CategoryInfo 의 ObjectNotFound 칸에서만 꺼낸다
    (「+ 명령 원문」 되풀이 줄의 따옴표 경로를 오류 경로로 착각하지 않게)."""
    t = unescape_newlines(text or "").strip()
    if not t:
        return ""
    lines = [ln.strip() for ln in t.split("\n")]
    msg = next((s for s in lines if s and not s.startswith(_NOISE_PREFIX) and not set(s) <= set("~ ")), "")
    if any(h in t for h in _NOT_FOUND_HINTS):
        m = _QUOTED_RX.search(msg)
        path = m.group(1) if m else ""
        if not path and ("ItemNotFoundException" in t or "PathNotFound" in t):
            m2 = re.search(r"ObjectNotFound:\s*\((.+?)(?::String)?\)\s*\[", t)
            path = m2.group(1) if m2 else ""
        path = path.strip()
        return ("경로가 없습니다: " + path) if path else "경로가 없습니다"
    if msg:
        m = re.match(r"^[A-Za-z][\w-]*\s*:\s*(.+)$", msg)
        return (m.group(1) if m else msg)[:240]
    return t.split("\n", 1)[0][:240]


def clean(raw: str) -> dict:
    """프로세스 출력 원문 → {text: 정리한 글, error_line: 오류 한 줄(없으면 ''), had_clixml: bool}.
    CLIXML 묶음은 오류 한 줄로 바꾸고(원문은 raw 에 그대로), 나머지 글은 _x000D_ 만 풀어 그대로 둔다."""
    raw = raw or ""
    had = "#< CLIXML" in raw or "#<CLIXML" in raw
    err_lines: list = []
    out = raw

    def repl(m):
        errs, other = _clixml_lines(m.group(1))
        if errs:
            err_lines.append("".join(errs))
        keep = [o.strip() for o in other if o.strip() and "Preparing modules" not in o]
        return ("\n".join(keep) + "\n") if keep else ""
    if had:
        out = _CLIXML_RX.sub(repl, out)
        out = re.sub(r"#<\s*CLIXML\s*", "", out)      # 짝이 안 맞는 머리만 남은 경우
    out = unescape_newlines(out)        # CLIXML 묶음 안은 위에서 이미 다 풀었음
    out = re.sub(r"\n{3,}", "\n\n", out).strip("\n")
    err = error_sentence("\n".join(err_lines)) if err_lines else ""
    if not err:
        # CLIXML 없이 글자로 온 오류(-OutputFormat Text): 「Get-Item : … 존재하지 않으므로…」 첫 오류 문장
        if re.search(r"^[A-Za-z][\w-]*\s*:\s.+", out, re.M) and any(h in out for h in _NOT_FOUND_HINTS + ("+ CategoryInfo",)):
            err = error_sentence(out)
    text = out
    if err and had:
        text = err + (("\n" + out) if out.strip() else "")
    elif err and not had:
        # 글자 오류 묶음(위치 줄·CategoryInfo)은 한 줄로 줄이고 그 밖 출력은 그대로
        keep = [ln for ln in out.split("\n") if not ln.strip().startswith(_NOISE_PREFIX)
                and not (re.match(r"^[A-Za-z][\w-]*\s*:\s.+", ln.strip()) and any(h in ln for h in _NOT_FOUND_HINTS))
                and not set(ln.strip()) <= set("~")]
        rest = "\n".join(k for k in keep if k.strip())
        text = err + ("\n" + rest if rest else "")
    return {"text": text, "error_line": err, "had_clixml": had}
