#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""10판 ComfyUI 켜기 바꿔 끼우기 — 손 명령(pc_run)이 ComfyUI 를 켜는 것이 「확실할 때만」 그 자리를 앱의 엔진 켜기로 바꿔 돌린다.

뿌리: 휴대판 run_*.bat 안의 --windows-standalone-build 는 켤 때마다 브라우저로 그래프 화면을 연다. 앱이 직접 켜는 길(engines.comfy_cmd)만
--disable-auto-launch 를 붙이고, 손 명령은 bat·main.py 를 그대로 돌렸다.

원칙: 조금이라도 모르면 원래 명령을 한 글자도 바꾸지 않는다(그래서 창이 뜰 수 있는 것은 감수). 거부·막기는 없다 — 명령은 언제나 돈다.
- 이름으로 판정하지 않는다. bat 는 실제로 읽어 「ComfyUI main.py 를 켜는 줄 하나 + 곁다리(주석·echo·cd·pause 등)」뿐일 때만, main.py 는 그 폴더가
  설정 comfy_dir 이거나 ComfyUI 파일이 든 폴더일 때만. 풀지 못한 변수·~ 가 든 경로, 어디인지 모르는 작업 폴더(popd·cd - 뒤)는 모르는 것이다.
- swap: 켜는 문장 → 도우미(on)가 앱에게 켜 달라고 하고 기다린다. 앱이 못 켜면 그 자리에서 원래 명령이 돈다.
- flag: 앱 엔진으로 바꾸면 사라질 것(--lowvram 같은 옵션·set 줄·출력 받기·다른 포트·다른 ComfyUI 폴더)이 있으면 원래 명령에 --disable-auto-launch 만.
  bat 에는 인자를 덧붙여도 전해지지 않아, 켜는 줄에만 그 인자를 넣은 사본(data_dir/comfy_noscreen)을 같은 자리에서 돌린다.
- open: 켜는 김에 그래프 화면(8188)까지 여는 문장은 그대로 연다. 화면을 띄우지 말라고 하신 때만 그 문장을 뺀다(결정 40). 화면만 여는 명령은 손대지 않는다.
도우미와 앱은 data_dir/comfy_swap/<번호> 폴더의 파일로 이야기한다(want → done).
"""
from __future__ import annotations

import hashlib
import json
import ntpath
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import urllib.parse

FLAG = "--disable-auto-launch"
RED_SWAP = "그림 엔진만 켭니다. ComfyUI 창은 뜨지 않습니다"            # 누르기 전 카드의 빨간 줄
RED_SHOW = "그림 엔진을 켜고, 말씀하신 ComfyUI 화면만 엽니다"
RED_OPEN = "ComfyUI 그래프 화면을 크롬에 엽니다"
DID, WAS_ON, DID_ORIG = "그림 엔진을 켰습니다", "그림 엔진이 이미 켜져 있습니다", "원래 명령으로 그림 엔진을 켰습니다"      # 끝난 뒤 한 줄
NOT_YET = "원래 명령을 실행했지만 그림 엔진은 아직 켜지지 않았습니다"
NO_SCREEN = "말씀대로 화면은 열지 않았습니다. 보시려면 「컴피 화면 열어 줘」라고 말씀해 주세요."

_ASK = re.compile(r"(8188|comfy\s*ui|컴피|노드|그래프|워크플로)[^.!?\n]{0,25}(열어|열자|열까|띄워|보여|보자|보고\s*싶)", re.I)
_ASK_NOT = re.compile(r"(지\s*마|말고|말아|않게|안\s*(열|뜨|띄|보)|왜|닫)")
_ONCE = {"--help", "-h", "--version", "--quick-test-for-ci"}          # 켜는 것이 아니라 한 번 보고 끝나는 것
_PY = re.compile(r"(python(\d(\.\d+)?)?w?|py|pyw)(\.exe)?$", re.I)
_UNKNOWN = re.compile(r"[$%~*?`\"'<>|]")                              # 풀지 못한 변수·홈·와일드카드가 든 경로
_ENV = re.compile(r"(?i)\$env:\w+\s*=|(^|[\n;&(\"]\s*)(set|export)\s+\w+=")      # 앱 엔진에는 전해지지 않는 환경값
_START = {"start-process", "saps", "start", "invoke-item", "ii", "xdg-open", "explorer", "chrome", "msedge"}
_BAT_SIDE = re.compile(r"(?i)(rem|echo|title|pause|exit|cls|color|chcp|timeout|setlocal|endlocal|set(?!\s*/p))(?=[\s.:/]|$)[^&|<>]*$")
_BAD_KEEP = re.compile(r"[^\w\\/:.\-]")                               # 사본 경로에 이런 글자가 있으면 따옴표 속에 그대로 못 넣는다
_TOK = re.compile(r"""(?P<gap>[ \t,]+) | (?P<sep>\r?\n|&&|\|\||[;{}()|]) | (?P<note>(?<![^\s;{(])\#[^\n]*) | (?P<to>(?<!\S)[\d*]?>>?(?:&\d)?|>>?(?:&\d)?)
                      | (?P<amp>&) | (?P<word>(?:"[^"\n]*"|'[^'\n]*'|[^\s,;{}()|&"'<>])+) | (?P<odd>.)""", re.X | re.S)


def asked_to_see(text: str) -> bool:
    """사용자 말씀이 그래프 화면을 열어 달라는 뜻인가."""
    t = str(text or "")
    return bool(_ASK.search(t)) and not _ASK_NOT.search(t)


def told_shut(text: str) -> bool:
    """그래프 화면을 띄우지 말라고 하신 말씀인가. 결정 40 E24: 그런 말씀이 없으면, 명령에 적힌 「화면 열기」 를 앱이 빼지 않는다."""
    t = str(text or "")
    return bool(re.search(r"(?i)8188|comfy\s*ui|컴피|노드|그래프|워크플로|창|화면", t) and re.search(r"(열|뜨|띄우|띄|보이)\s*지\s*(마|말|않게|않도록)|안\s*(열|뜨|띄|보이)[가-힣]{0,2}(게|도록)|닫(아|고|은)", t))


def with_no_launch(cmd: list) -> list:
    """설정 comfy_start_command 에 --disable-auto-launch 한 번. bat 이면 그 안의 켜는 줄을 읽어 같은 인자로 바로 켠다(확실하지 않으면 그대로)."""
    cmd = [str(x) for x in cmd]
    bat = next((x for x in cmd if x.lower().endswith((".bat", ".cmd"))), None)
    if bat:
        b = read_bat(_at(None, bat) or "", None, "")
        if not b or b["env"]:
            return cmd
        cmd = b["argv"]
    return [x for x in cmd if x not in ("--auto-launch", FLAG)] + [FLAG]


# ---------------------------------------------------------------- 파일·경로(실제로 있는 것만 믿는다)
def _os(p: str) -> str:
    return p if os.name == "nt" else p.replace("\\", "/")


def _at(cwd, p: str):
    """절대 경로(글자). 모르면 None."""
    p = p.replace("/", "\\")
    if not p or _UNKNOWN.search(p):
        return None
    p = ntpath.join(cwd, p) if cwd else p
    drive, rest = ntpath.splitdrive(p)
    return ntpath.normpath(p) if rest[:1] == "\\" and (drive or os.name != "nt") else None


def _file(cwds, p: str):
    """cwds 가운데 실제로 그 파일이 있는 자리 하나. 없거나 서로 다르면 None."""
    got = {q for q in (_at(c, p) for c in cwds) if q and os.path.isfile(_os(q))}
    return got.pop() if len(got) == 1 else None


def _same(a: str, b: str) -> bool:
    try:
        return os.path.samefile(_os(a), _os(b))
    except (OSError, ValueError):
        return False


def main_py(args: list, cwds: list, comfy_dir: str):
    """파이썬 인자가 진짜 ComfyUI 의 main.py 를 켜는가 → {"i": 몇 번째 인자, "path", "port", "opts": 앱 엔진으로 바꾸면 사라질 옵션} | None."""
    i = next((k for k, x in enumerate(args) if x not in ("-s", "-u", "-B", "-I", "-E")), 0)
    path = _file(cwds, args[i]) if args and re.search(r"(?i)(^|[\\/])main\.py$", args[i]) else None
    if not path or any(x in _ONCE or _UNKNOWN.search(x) for x in args):
        return None
    d = ntpath.dirname(path)
    if not _same(d, comfy_dir) and not (os.path.isdir(_os(d + "\\comfy")) and os.path.isfile(_os(d + "\\nodes.py"))):
        return None
    more = re.sub(r"--listen[= ]127\.0\.0\.1(?!\S)", "", re.sub(r"--port[= ](\d+)", r"--port=\1", " ".join(args[i + 1:]))).split()
    return {"i": i, "path": path, "port": next((int(x[7:]) for x in more if re.fullmatch(r"--port=\d+", x)), 0),
            "opts": [x for x in more if not x.startswith("--port=") and x not in (FLAG, "--auto-launch", "--windows-standalone-build")]}


def read_bat(path: str, cwd, comfy_dir: str):
    """bat 을 실제로 읽어, 실행 줄이 ComfyUI main.py 를 켜는 줄 하나뿐이면 main_py 의 답 + {"argv", "env": set 줄이 있나, "copy": 그 줄에만 FLAG 를 넣은 글}.
    다른 일이 하나라도 있거나 못 읽으면 None."""
    try:
        with open(_os(path), "rb") as f:
            raw = f.read(65537).decode("latin-1")            # 글자 그대로(한글 줄의 코드 페이지를 바꾸지 않음). 경로만 아래에서 푼다
    except (OSError, ValueError):
        return None
    base = ntpath.dirname(path)
    can_copy = base.isascii() or not re.search(r"(?i)%~dp0", raw)      # 한글 폴더 이름은 bat 의 코드 페이지를 몰라 사본에 옮겨 적지 않는다
    raw = re.sub(r"(?i)%~dp0\\?", lambda _m: (base.rstrip("\\") + "\\").encode().decode("latin-1"), raw)
    can_copy = can_copy and not re.search(r"(?i)%(~[a-z]*)?0", raw)      # 자기 이름·자리(%~dpn0 등)를 쓰는 bat 는 사본에서 뜻이 달라진다
    lines, cwds, hit = raw.split("\n"), [cwd, base], None
    for n, ln in enumerate(lines):
        t = re.sub(r"\s%\*$", "", ln.strip().lstrip("@").strip())
        if t.endswith("^") or not hit and re.match(r"(?i)exit(?=[\s/]|$)", t):      # 다음 줄을 먹거나 켜는 줄까지 가지 않는다(goto·if·이름표는 아래에서 모르는 줄)
            return None
        if not t or t.startswith("::") or re.match(r"(?i)rem\s", t) or _BAT_SIDE.match(t):
            continue
        st = _split(t, 0, len(t), "cmd")
        if not st or len(st) != 1 or st[0]["pipe"]:
            return None
        w = [x["v"].encode("latin-1").decode("utf-8", "replace") for x in st[0]["w"]]
        if w[0].lower() in ("cd", "pushd"):
            ok = len(w) == 2 and not ntpath.splitdrive(w[1])[0] or len(w) == 3 and w[1].lower() == "/d"
            cwds = [c for c in (_at(c, w[-1]) for c in cwds) if c and os.path.isdir(_os(c))] if ok else []
            continue
        m = main_py(w[1:], cwds, comfy_dir) if _PY.match(ntpath.basename(w[0].replace("/", "\\"))) else None
        exe = w[0] if not re.search(r"[\\/]", w[0]) else _file(cwds, w[0]) or _file(cwds, w[0] + ".exe")
        if hit or not m or not exe or ln.lower().count("main.py") != 1:
            return None
        k = re.search(r"(?i)main\.py\"?", ln).end()
        lines[n] = ln[:k] + " " + FLAG + ln[k:]
        argv = [_os(exe), *w[1:]]
        argv[m["i"] + 1] = _os(m["path"])
        hit = dict(m, argv=argv, opts=m["opts"] + ["받기"] * st[0]["keep"])
    return dict(hit, env=bool(re.search(r"(?im)^[@\s]*set\s", raw)), copy="\n".join(lines) if can_copy else "") if hit else None


# ---------------------------------------------------------------- 명령 읽기(실행하지 않음)
def _split(t: str, a: int, b: int, lang: str):
    """문장 [{"s","e","w": 낱말, "pipe": 앞뒤에 | 가 붙었나, "keep": 출력을 파일로 받나}]. 뜻을 다 알 수 없는 글(여러 줄 문자열·이어 쓰기 등)이면 None."""
    if re.search({"ps": r"@['\"]|<#|`|\$\(", "cmd": r"[\^']", "sh": r"\\|`|\$\(|<<"}[lang], t[a:b]):
        return None
    out, cur, to = [], {"w": [], "pipe": False, "keep": False}, False
    for m in [*_TOK.finditer(t, a, b), None]:
        k, v = (m.lastgroup, m.group(0)) if m else ("sep", "")
        if k == "odd" or k == "note" and lang == "cmd" or k == "amp" and lang == "ps" and cur["w"]:
            return None
        if k == "word" and to:
            to, cur["keep"] = False, cur["keep"] or v.strip("\"'").lower() not in ("/dev/null", "$null", "nul")
            cur["e"] = m.end()
        elif k == "word" and (cur["w"] or v.lower() not in ((".",) if lang == "ps" else ("call", "nohup", "."))):
            cur["w"].append({"s": m.start(), "e": m.end(), "v": v.replace('"', "").replace("'", "") if lang != "cmd" else v.replace('"', ""),
                             "q": v[0] if v[0] in "\"'" and v[-1] == v[0] else ""})
            cur.setdefault("s", m.start())
            cur["e"] = m.end()
        elif k == "word":
            cur.setdefault("s", m.start())
        elif k == "to":
            to = not v[-2:-1] == "&"
            cur["e"] = m.end()
        elif k == "amp" and lang == "ps":                            # & "파일" — 부르기 표시
            cur["s"] = m.start()
        elif k in ("sep", "amp"):
            cur["pipe"] = cur["pipe"] or v == "|"
            out += [cur] if cur["w"] else []
            cur, to = {"w": [], "pipe": v == "|", "keep": False}, False
    return out


class Scan:
    """hits = [{"kind": swap|flag|open, "s","e","lang", "x": 고칠 낱말, "new": 그 낱말의 새 글 | 읽은 bat, "bat", "port"}]"""

    def __init__(self, text: str, lang: str, cwd: str, port: int, comfy_dir: str):
        self.t, self.port, self.comfy = text, port, comfy_dir
        self.hits = [h for h in self.walk(0, len(text), lang, None if re.search(r"[{}()]", text) else _at(None, cwd)) if h]      # 중괄호 속은 어느 폴더에서 돌지 모른다

    def walk(self, a, b, lang, cwd):
        """문장마다 켜기면 hit, 아니면 None(cd 는 빼고)."""
        out = []
        for st in _split(self.t, a, b, lang) or []:
            w, s = st["w"], st["s"]
            name = w[0]["v"].lower()
            if name in ("cd", "chdir", "set-location", "sl"):
                to = [x["v"] for x in w[1:] if x["v"].lower() not in ("/d", "-path", "-literalpath")]
                cwd = _at(cwd, to[0]) if len(to) == 1 and not re.search(r"[{}()]", self.t) and (lang != "cmd" or "/d" in w[1]["v"].lower()) else None
                cwd = cwd if cwd and os.path.isdir(_os(cwd)) else None
                continue
            if re.match(r"(pushd|popd|push-location|pop-location|iex|invoke-expression|.*\.ps1)$", name):
                cwd = None
            # 파워셸: & 나 . 없이 따옴표로 시작하면 실행이 아니라 글자다. 앞줄이 쉼표로 끝나면 그 줄의 이어지는 값이다
            text = lang == "ps" and (self.t[w[0]["s"]] in "\"'" and s == w[0]["s"] or self.t[a:s].rstrip().endswith(","))
            h = self.judge(w, [cwd], lang, 0) if not text and self.t[a:s].count("(") <= self.t[a:s].count(")") else None
            if h and h.get("bat") and h["bat"] in re.sub(r"(?i)test-path[^)\n;]*", "", self.t[:s]).lower():      # 바로 앞에서 그 bat 를 고쳤을 수 있다
                h = None
            if h:
                h.update(s=s, e=st["e"], lang=lang)
                if h["kind"] == "swap" and (st["keep"] or st["pipe"] or _ENV.search(self.t[:s])):
                    h["kind"] = "flag"
            out.append(h)
        return out

    def judge(self, w, cwds, lang, depth, many=False):
        """낱말들 → hit | None. w[0] = 부르는 프로그램, many = -ArgumentList 의 낱말들(쉼표로 잇는다)."""
        v = w[0]["v"]
        name = re.sub(r"\.exe$", "", ntpath.basename(v.replace("/", "\\")).lower())
        if name.endswith((".bat", ".cmd")):
            p = _file(cwds, v) if depth or lang == "cmd" or re.search(r"[\\/]", v) else None      # 파워셸은 .\ 없이는 그 폴더 것을 안 돌린다
            b = read_bat(p, cwds[0], self.comfy) if p and len(w) == 1 else None
            return self.hit(b, w[0], b, bat=name) if b else None
        if _PY.match(name):
            one = depth and len(w) == 2 and " " in w[1]["v"]              # -ArgumentList "-s main.py …" 한 덩어리
            args = w[1]["v"].split() if one else [x["v"] for x in w[1:]]
            m = main_py(args, cwds, self.comfy)
            if not m:
                return None
            x = w[1] if one else w[m["i"] + 1]
            raw = self.t[x["s"]:x["e"]]
            return self.hit(m, x, re.sub(r"(?i)(main\.py)", rf"\1 {FLAG}", raw, count=1) if one else raw + (f",'{FLAG}'" if many else " " + FLAG))
        if depth > 2:
            return None
        if name in ("sh", "bash") and lang == "sh" and len(w) == 2:
            return self.judge(w[1:], cwds, lang, depth + 1)
        if name in ("cmd", "powershell", "pwsh"):                    # cmd /c · powershell -Command 묶음: 안에 켜기 하나(와 cd)뿐일 때만
            ln, i = ("cmd", 1) if name == "cmd" else ("ps", next((k for k, x in enumerate(w) if re.match(r"(?i)-(command|c)$", x["v"])), 0))
            m = re.match(r"(?i)(/[ck]|-command|-c)(\s+|$)", w[i]["v"]) if 0 < i < len(w) else None
            if not m:
                return None
            if m.end() == len(w[i]["v"]):
                i, m = i + 1, None
            if i >= len(w) or many and i + 1 < len(w):
                return None
            q = len(w[i]["q"]) if i + 1 == len(w) else 0
            got = self.walk(w[i]["s"] + q + (m.end() if m else 0), w[-1]["e"] - q, ln, cwds[0])
            return got[0] if len(got) == 1 and got[0] and got[0]["kind"] != "open" else None
        h = self.start(w[1:], cwds, lang, depth) if name in _START else None
        if h and h.get("bat") and name in ("explorer", "invoke-item", "ii", "xdg-open"):      # 껍데기는 bat 가 있는 폴더에서 연다 → 다른 자리의 사본은 못 쓴다
            h["new"] = dict(h["new"], copy="")
        return h

    def hit(self, m, x, new, bat=""):
        other = m["port"] and m["port"] != self.port or os.path.isdir(_os(self.comfy)) and not _same(ntpath.dirname(m["path"]), self.comfy)
        return {"kind": "flag" if m["opts"] or m.get("env") or other else "swap", "x": x, "new": new, "bat": bat, "port": m["port"] or self.port}

    def start(self, w, cwds, lang, depth):
        """Start-Process · start "" · Invoke-Item. 뜻을 아는 인자만 있을 때."""
        keys = {"-filepath": "to", "-path": "to", "-argumentlist": "args", "-args": "args", "-workingdirectory": "dir", "-windowstyle": "win"}
        got, key = {"to": [], "": [], "args": [], "dir": []}, ""
        for x in w[1:] if lang == "cmd" and w and w[0]["q"] else w:      # start "제목" 프로그램
            k = x["v"].lower()
            if lang == "cmd" and k in ("/b", "/min") or lang == "ps" and k in ("-wait", "-nonewwindow"):
                continue
            if lang == "ps" and k.startswith("-") and not x["q"]:
                if k not in keys:
                    return None
                key = keys[k]
                continue
            got.setdefault(key, []).append(x)
            key = key if key == "args" else ""
        w = [*got["to"], *got[""], *got["args"]]
        if not w:
            return None
        if re.match(rf"(?i)https?://(localhost|127\.0\.0\.1):{self.port}(/|$)", w[0]["v"]):
            return {"kind": "open"}
        return self.judge(w, [_at(cwds[0], x["v"]) for x in got["dir"][:1]] + cwds[:1], lang, depth + 1, lang == "ps")


def _port(cfg: dict) -> int:
    return urllib.parse.urlsplit(str((cfg.get("tools") or {}).get("comfy_url") or "")).port or 8188


def scan(cmd: str, cfg: dict, cwd: str = "") -> list:
    t = cfg.get("tools") or {}
    n = os.path.basename(str((t.get("pc_shell") or ["powershell"])[0]).replace("\\", "/")).lower()
    lang = "cmd" if n.startswith("cmd") else "sh" if n in ("sh", "bash", "dash", "zsh") else "ps"
    wd = str(t.get("pc_work_dir") or "")
    ok = not _BAD_KEEP.search(os.path.abspath(str(cfg.get("data_dir") or ".")))
    try:
        hits = Scan(str(cmd or ""), lang, (_at(wd, cwd) or "") if cwd else wd, _port(cfg), str(t.get("comfy_dir") or "")).hits
        return [h for h in hits if not (h["kind"] == "flag" and h["bat"] and not (ok and h["new"]["copy"]))]      # 사본을 둘 수 없으면 원래 명령 그대로
    except Exception:  # noqa — 읽다가 걸리면 모르는 것 → 원래 명령 그대로
        return []


def reds(cmd: str, cfg: dict, cwd: str = "", asked: bool = False, shut: bool = False) -> list:
    """누르시기 전 카드에 알릴 빨간 줄(막지 않음)."""
    kinds = {h["kind"] for h in scan(cmd, cfg, cwd)}
    if asked or "open" in kinds and "swap" in kinds and not shut:
        return [RED_SHOW] if "swap" in kinds else []
    return [RED_SWAP] if kinds & {"swap", "flag"} else [RED_OPEN] if kinds else []


# ---------------------------------------------------------------- 바꿔 끼우기
def flagged(cmd: str, h: dict, keep: str) -> str:
    """켜는 문장에 --disable-auto-launch 만 넣은 글. bat 는 사본의 경로로(사본을 둘 수 없으면 원래 글)."""
    x, new = h["x"], h["new"]
    if isinstance(new, dict):
        body = new["copy"].encode("latin-1")
        path = os.path.join(keep, hashlib.sha256(body).hexdigest()[:10], h["bat"])
        if not new["copy"] or _BAD_KEEP.search(path):
            return cmd[h["s"]:h["e"]]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(body)
        new = x["q"] + path + x["q"]
    return cmd[h["s"]:x["s"]] + new + cmd[x["e"]:h["e"]]


def _q(p: str, lang: str) -> str:
    return '"' + p + '"' if lang == "cmd" else "'" + p.replace("'", "''" if lang == "ps" else "'\\''") + "'"


def rewrite(cmd: str, hits: list, folder: str, keep: str, asked: bool, shut: bool = False, limit: int = 8000) -> str:
    on = os.path.join(folder, "on.cmd" if os.name == "nt" else "on")
    launch, opens = any(h["kind"] == "swap" for h in hits), any(h["kind"] == "open" for h in hits)
    out, i = "", 0
    for h in hits:
        ln = h["lang"]
        if asked and h["kind"] != "swap":                           # 화면을 보자고 하셨으면 화면을 여는 것은 그대로
            continue
        if h["kind"] == "open" and not shut:                        # 명령에 적힌 화면 열기는 그대로 돈다
            continue
        if h["kind"] == "open":
            new = {"ps": "[void]0", "cmd": "(call )", "sh": ":"}[ln]
        else:
            new = flagged(cmd, h, keep)
        if h["kind"] == "swap":
            go = {"ps": "& ", "cmd": "call ", "sh": "sh "}[ln] + _q(on, ln) + (" show" if asked and not opens else " on")
            new = f"{go}; if ($LASTEXITCODE -ne 0) {{ {new} }}" if ln == "ps" else f"{go} || {new}" if ln == "cmd" else f"{go} || {{ {new}; }}"
            if cmd[:h["s"]].rstrip().endswith(("&&", "||")) or cmd[h["e"]:].lstrip()[:2] in ("&&", "||"):      # 앞뒤와 이어진 문장은 한 덩어리로
                new = {"ps": ". { %s }", "cmd": "( %s )", "sh": "{ %s; }"}[ln] % new
        out += cmd[i:h["s"]] + new
        i = h["e"]
    out += cmd[i:]
    return out if len(out) <= limit else cmd


class Swap:
    """명령 하나를 바꿔 끼워 돌리는 동안: 도우미의 부탁(want)을 보고 앱의 엔진 켜기를 부른다."""

    def __init__(self, app, args: dict, asked: bool, stop, shut: bool = False):
        self.app, self.stop, self.args = app, stop, args
        self.line, self.folder, self.port, self.shut = "", "", 0, False      # port = 원래 명령으로 돈 엔진이 켜졌는지 볼 자리
        self.over, self.th = threading.Event(), None
        cmd = str(args.get("command") or "")
        hits = scan(cmd, app.cfg, args.get("cwd") if isinstance(args.get("cwd"), str) else "")
        kinds = {h["kind"] for h in hits}
        if not kinds & {"swap", "flag"}:                               # 화면만 여는 명령은 그대로
            return
        try:
            data = os.path.abspath(str(app.cfg.get("data_dir") or "."))
            self.folder = os.path.join(data, "comfy_swap", secrets.token_hex(4))
            new = rewrite(cmd, hits, self.folder, os.path.join(data, "comfy_noscreen"), asked, shut)
            if new == cmd:
                return
            self.shut = "open" in kinds and not asked and shut
            if "swap" in kinds:
                self._files()
                self.th = threading.Thread(target=self._serve, daemon=True)
                self.th.start()
            else:
                self.port = next(h["port"] for h in hits if h["kind"] == "flag")
                if self._up():
                    self.line, self.port = WAS_ON, 0
            self.args = dict(args, command=new)
        except Exception as e:  # noqa — 무엇이 걸려도 원래 명령은 그대로 돈다
            app.log("comfy_swap_error", err=type(e).__name__)
            self.args = args

    def _up(self) -> bool:
        try:
            socket.create_connection(("127.0.0.1", self.port), 1).close()
            return True
        except OSError:
            return False

    def _files(self):
        os.makedirs(self.folder, exist_ok=True)
        py = sys.executable or "python"
        if re.search(r"(?i)pythonw\.exe$", py) and os.path.isfile(py[:-5] + ".exe"):
            py = py[:-5] + ".exe"
        me = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp", "comfy_on.py")
        url = self.app.engines.comfy_url()
        with open(os.path.join(self.folder, "url"), "w", encoding="utf-8") as f:
            f.write(url)
        if os.name == "nt":
            with open(os.path.join(self.folder, "on.cmd"), "w", encoding="mbcs", newline="") as f:
                f.write(f'@"{py}" "{me}" "{self.folder}" %1\r\n@exit /b %ERRORLEVEL%\r\n')
        else:
            with open(os.path.join(self.folder, "on"), "w", encoding="utf-8") as f:
                f.write(f'exec {_q(py, "sh")} {_q(me, "sh")} {_q(self.folder, "sh")} "$1"\n')
        self._beat()

    def _beat(self):
        with open(os.path.join(self.folder, "alive"), "w") as f:
            f.write(str(time.time()))

    def _serve(self):
        seen, last, end = set(), 0.0, None
        while True:
            try:
                names = os.listdir(self.folder)
            except OSError:
                return
            for n in names:
                if n.startswith("want.") and n not in seen:
                    seen.add(n)
                    self._one(n[5:])
            if time.time() - last > 1:
                last = time.time()
                try:
                    self._beat()
                except OSError:
                    return
            if self.over.is_set():      # 명령이 끝남 — 뒤에서 도는 문장(& · Start-Job)이 늦게 부를 수 있어 조금 더
                end = end or time.time() + (0.3 if seen else 1.5)
                if time.time() > end:
                    return
            time.sleep(0.05)

    def _one(self, key: str):
        def waiting(_sec):
            try:
                self._beat()
            except OSError:
                pass
            return self.stop.is_set()
        self._beat()
        try:
            r = self.app.engines.ensure_comfy(need_gguf=False, attempts=1, on_wait=waiting)
        except Exception as e:  # noqa
            self.app.log("comfy_swap_error", err=type(e).__name__)
            r = {"ok": False}
        ok = bool(r.get("ok"))
        self.line, self.port = (DID if r.get("started") else self.line or WAS_ON, 0) if ok else ("", _port(self.app.cfg))
        self.app.log("comfy_swap", ok=int(ok), started=int(bool(r.get("started"))))
        tmp = os.path.join(self.folder, "tmp." + key)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ok": ok}, f)
        os.replace(tmp, os.path.join(self.folder, "done." + key))

    def close(self) -> str:
        """명령이 끝난 뒤: 카드 결과에 붙일 한 줄(실제로 일어난 일만)."""
        self.over.set()
        if self.th:
            self.th.join(400)
            shutil.rmtree(self.folder, ignore_errors=True)      # 이 명령을 위해 방금 만든 도우미 폴더만
        if self.port:                                             # 원래 명령으로 돌았다 → 실제로 켜졌는지 잠깐 보고 사실대로
            end = time.time() + 8
            while not self._up() and time.time() < end and not self.stop.is_set():
                time.sleep(0.3)
            self.line = DID_ORIG if self._up() else NOT_YET
        return self.line and self.line + (". " + NO_SCREEN if self.shut else "")
