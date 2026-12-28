#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""차선우 앱 6판 「끝까지 하기 고리」 — 목표 → 단계 → 단계마다 실행·확인.

뿌리(5판까지): 손 카드가 끝나면 결과를 대화에 붙이기만 하고 모델에게 다음 걸음을 시키지 않았다
(server.py _hand_run). 실패하면 거기서 멈추고 「대기」 — 사용자이 실장에게 물어야 다음이 진행됐다.

6판 규칙(지시서 1절, 전부 서버가 지킨다 — 모델 말만 믿지 않는다):
- 모델이 task_steps 로 일을 열면, 그 일의 카드가 끝날 때마다 서버가 결과(정리한 오류 원문 포함)를 모델에게
  되먹이고 다음 걸음을 정하게 한다. 새 명령은 언제나 새 카드 — 사용자 ✅ 없이는 실행 0(카드 건너뛰기 없음).
- 읽기만 하는 명령(Get-ChildItem·Test-Path·Get-Item 등)을 한 차례에 2개 이상 부르면 카드 한 장으로 묶는다
  (카드에 명령 원문 전부). 읽기 전용 판정은 보수적으로 — 파이프(보기 바꾸기 말고)·;·리디렉션·-Force·$( 가 섞이면 읽기 아님.
- 같은 단계가 같은 이유로 2번 실패하면 세 번째 같은 방식은 카드를 띄우지 않는다 → 다른 길 1번 →
  그래도 안 되면 「멈춤」 + 사용자께 한 줄(무엇이·왜·해 본 것 2가지·누를 버튼 하나). 해 본 것은 서버 기록(카드)에서만 쓴다.
- 완료는 실제 확인된 것만: task_done 의 check_card 출력(프로그램 출력)에 expect 글자가 있어야, 그리고 마지막 쓰기 카드보다
  뒤에 돈 확인이어야 「완료」. 아니면 되돌려 확인 카드를 먼저 띄우게 한다.
- 같은 이름 폴더가 여러 개 나오면 ComfyUI 표준 위치(ComfyUI\\models\\<종류>)를 서버가 골라 알려 준다
  (custom_nodes·user·venv·site-packages 아래 같은 이름은 부품 폴더라 고르지 않음).
로그에는 시각·번호·성공 여부만(명령 원문·출력·대화 글 없음 — 기존 로그 규칙 그대로).
"""
from __future__ import annotations

import fnmatch
import http.client
import json
import re
import threading
import time

import ko_only
import near_say
import say_guard

TASK_FNS = {"task_steps", "task_done", "task_stuck"}
MAX_NUDGES = 3           # 모델이 다음 걸음(도구)을 내지 않을 때 다시 묻는 횟수 — 넘으면 「멈춤」(사실대로)
MAX_ROUNDS = 40          # 한 일 안에서 모델에게 묻는 차례 상한(끝없는 고리 방지)

TASK_TOOLS = [
    {"type": "function", "function": {
        "name": "task_steps",
        "description": ("PC 에서 할 일을 맡으면 명령보다 먼저 부른다: 목표(goal)와 단계 목록(steps, 쉬운 한국어 3~6개). "
                        "단계가 넘어가면 current(지금 단계 번호, 1부터)로 다시 부른다. 실행되는 것은 없다."),
        "parameters": {"type": "object", "properties": {
            "goal": {"type": "string", "description": "맡은 일 한 줄"},
            "steps": {"type": "array", "items": {"type": "string"}, "description": "단계 목록"},
            "current": {"type": "integer", "description": "지금 단계 번호(1부터)"}}, "required": ["goal", "steps"]}}},
    {"type": "function", "function": {
        "name": "task_done",
        "description": ("맡은 일이 실제로 끝났을 때만 부른다. check_card = 끝난 것을 확인한 카드 번호(옮겼으면 대상 폴더 목록을 본 카드), "
                        "expect = 그 카드 출력에 보여야 할 글자(예: 파일 이름). 앱이 그 카드의 실제 출력에서 expect 를 찾아 맞을 때만 완료로 적는다."),
        "parameters": {"type": "object", "properties": {
            "summary": {"type": "string", "description": "무엇을 했는지 한 줄"},
            "where": {"type": "string", "description": "결과가 있는 곳(경로)"},
            "check_card": {"type": "integer"}, "expect": {"type": "string"}},
            "required": ["summary", "check_card", "expect"]}}},
    {"type": "function", "function": {
        "name": "task_stuck",
        "description": ("다른 길(다른 명령·다른 경로·찾기)까지 해 봐도 안 될 때만 부른다. why = 왜(오류 원문 근거), "
                        "need = 본부장님께 여쭐 것 하나, button = 본부장님이 누를 버튼 글."),
        "parameters": {"type": "object", "properties": {
            "why": {"type": "string"}, "need": {"type": "string"}, "button": {"type": "string"}},
            "required": ["why", "need"]}}},
]

TASK_NOTE = (
    "[끝까지 하기] PC 에서 할 일을 맡으면 ① task_steps 로 목표·단계를 먼저 정하고 ② 단계마다 명령 카드(pc_run)를 띄운다. "
    "카드가 끝나면 앱이 알려 주는 실제 결과를 읽고 다음 걸음을 스스로 정한다. "
    "③ 경로·파일을 짐작으로 쓰지 않는다 — 쓰기·옮기기 전에 Test-Path 로 있는지 보고, 없으면 Get-ChildItem <윗 폴더> -Recurse "
    "-Filter <이름> 으로 찾는다. ④ 같은 이름 폴더가 여러 개면 ComfyUI 표준 위치 ComfyUI\\models\\<종류> 를 고른다"
    "(custom_nodes·user·venv 아래 같은 이름은 부품 폴더라 고르지 않는다). ⑤ 실패하면 멈추지 말고 오류 원문을 읽어 다른 길로 다시 한다. "
    "같은 단계가 같은 이유로 2번 실패하면 세 번째는 다른 방식으로. ⑥ 끝나면 실제로 확인한 카드로 task_done(옮겼으면 그 폴더 목록 카드). "
    "⑦ 다른 길까지 안 되면 task_stuck. 명령 결과를 지어 말하지 않는다 — 결과는 카드에만 있다. "
    "읽기만 하는 명령(찾기·확인)은 한 번에 여러 개 불러도 된다(카드 한 장으로 묶인다).")

# ---------------- 명령 읽기(보수적) ----------------
_READ_VERBS = {"get-childitem", "gci", "dir", "ls", "test-path", "get-item", "gi", "resolve-path", "rvpa",
               "get-location", "pwd", "get-itemproperty", "gp"}
_VIEW_VERBS = {"select-object", "select", "sort-object", "sort", "out-string", "format-list", "fl", "format-table", "ft",
               "format-wide", "fw", "measure-object", "measure"}
_ALIAS = {"gci": "get-childitem", "dir": "get-childitem", "ls": "get-childitem", "gi": "get-item", "mv": "move-item",
          "move": "move-item", "mi": "move-item", "cp": "copy-item", "copy": "copy-item", "cpi": "copy-item",
          "rm": "remove-item", "del": "remove-item", "ri": "remove-item", "erase": "remove-item", "rd": "remove-item",
          "rmdir": "remove-item", "md": "new-item", "mkdir": "new-item", "ni": "new-item", "ren": "rename-item",
          "rni": "rename-item", "rvpa": "resolve-path", "gp": "get-itemproperty", "pwd": "get-location"}
# 허용 목록(보수적): 글자·숫자·한글·공백·경로 글자(\ / : . _ -)·와일드카드(* ?)·따옴표·~ 와 $env:이름 만.
# 하위 실행이 될 수 있는 글자 — 괄호 ( ) · $( · @( · { } 스크립트 블록 · [ ] 형식 호출([IO.File]::Delete) · & · . 호출 ·
# 백틱 이어쓰기 · = 대입 · , · ; · 리디렉션 · # — 가 하나라도 있으면 읽기 아님.
_SAFE_ARG_RX = re.compile(r"^(?:[A-Za-z0-9_\-\.\\:/ *?~'\"가-힣ㄱ-ㅎㅏ-ㅣ]|\$env:[A-Za-z_][A-Za-z0-9_]*)+$")


def readonly_command(cmd: str) -> bool:
    """찾기·확인만 하는 명령인가(허용 목록 방식, 보수적).
    한 줄 · 단계마다 안전 글자만 · 첫 단계가 읽기 명령 · 파이프 뒤는 보기 바꾸기(Select-Object 등)만 ·
    -Force 등 위험 칸 없음 · 단계 첫 낱말이 . 이나 & 로 시작(호출)하면 아님 · $ 는 $env:이름 만."""
    c = str(cmd or "").strip()
    if not c or "\n" in c or "\r" in c or len(c) > 600:
        return False
    if re.search(r"(?i)(^|\s)-(force|outvariable|ov|pipelinevariable|pv|erroraction|ea|credential|stream)\b", c):
        return False
    stages = [s.strip() for s in c.split("|")]
    for i, st in enumerate(stages):
        if not st or not _SAFE_ARG_RX.match(st):
            return False
        if re.search(r"\$(?!env:[A-Za-z_])", st):
            return False
        verb = st.split()[0].lower()
        if verb.startswith((".", "&")):
            return False
        if i == 0 and verb not in _READ_VERBS:
            return False
        if i > 0 and verb not in _VIEW_VERBS:
            return False
    return True


def _tokens(stmt: str) -> list:
    out, cur, q = [], "", None
    for ch in stmt:
        if q:
            if ch == q:
                q = None
            else:
                cur += ch
        elif ch in "'\"":
            q = ch
        elif ch.isspace():
            if cur:
                out.append(cur)
                cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def parse_command(cmd: str) -> dict:
    """첫 문장의 동사·경로 인자·-Destination·-Filter 만 대강 읽는다(단계·방식 구분용 — 실행 판정에는 쓰지 않음)."""
    first = re.split(r"[;\n|]", str(cmd or "").strip(), maxsplit=1)[0]
    t = _tokens(first)
    if not t:
        return {"verb": "", "paths": [], "dest": "", "filter": ""}
    verb = _ALIAS.get(t[0].lower(), t[0].lower())
    paths, dest, flt = [], "", ""
    i = 1
    while i < len(t):
        a = t[i]
        if a.startswith("-") and len(a) > 1:
            k = a[1:].lower()
            if k in ("destination", "dest") and i + 1 < len(t):
                dest = t[i + 1]
                i += 2
                continue
            if k in ("filter", "include") and i + 1 < len(t):
                flt = t[i + 1]
                i += 2
                continue
            if k in ("path", "literalpath") and i + 1 < len(t):
                paths.append(t[i + 1])
                i += 2
                continue
            if k in ("depth", "itemtype", "name", "value", "encoding") and i + 1 < len(t) and not t[i + 1].startswith("-"):
                i += 2
                continue
            i += 1
            continue
        paths.append(a)
        i += 1
    if verb in ("move-item", "copy-item") and not dest and len(paths) >= 2:
        dest = paths.pop(1)
    if verb == "get-childitem" and not flt and len(paths) >= 2:
        flt = paths.pop(1)
    return {"verb": verb, "paths": paths, "dest": dest, "filter": flt}


def _base(p: str) -> str:
    return re.split(r"[\\/]", str(p or "").rstrip("\\/"))[-1].lower()


def step_key(cmd: str) -> str:
    pc = parse_command(cmd)
    if readonly_command(cmd):
        return "read:" + pc["verb"] + ":" + (pc["filter"].lower() or _base(pc["paths"][0] if pc["paths"] else "."))
    return pc["verb"] + ":" + _base(pc["paths"][0] if pc["paths"] else pc["dest"])


def way_key(cmd: str) -> str:
    pc = parse_command(cmd)
    norm = lambda s: re.sub(r"\\+", "\\\\", str(s or "").strip().strip("'\"").lower().rstrip("\\"))
    return "|".join([pc["verb"]] + [norm(p) for p in pc["paths"]] + ["->" + norm(pc["dest"]), "f:" + pc["filter"].lower()])


_WIN_PATH_RX = re.compile(r"(?m)^\s*([A-Za-z]:\\[^\r\n]*?)\s*$")
_PART_DIRS = ("\\custom_nodes\\", "\\user\\", "\\venv\\", "\\.venv\\", "\\site-packages\\", "\\python_embeded\\",
              "\\node_modules\\")


def pick_standard(output: str) -> list:
    """출력 속 Windows 경로 줄에서 끝 이름이 같은 것이 2개 이상이면 ComfyUI 표준 위치(…\\ComfyUI\\models\\<종류>)를 고른다.
    돌려줌: [(고른 경로, 뺀 경로 목록)]."""
    paths = [m.group(1).rstrip("\\") for m in _WIN_PATH_RX.finditer(output or "")]
    groups: dict = {}
    for p in paths:
        groups.setdefault(_base(p), []).append(p)
    out = []
    for name, ps in groups.items():
        if len(ps) < 2:
            continue
        std = [p for p in ps if re.search(r"(?i)\\comfyui\\models\\" + re.escape(name) + r"$", p)
               and not any(d in p.lower() + "\\" for d in _PART_DIRS)]
        if std:
            out.append((std[0], [p for p in ps if p != std[0]]))
    return out


# ---------------- 6판 REWORK 2차: 완료 확인은 앱이 직접 만든 명령으로(모델 확인 카드는 근거 아님) ----------------
WILD_RX = re.compile(r"[*?\[\]]")


# PowerShell 이 작은따옴표로 읽는 글자 전부(곧은 ' + 둥근 ‘ ’ ‚ ‛). 이 글자가 든 경로는 앱이 확인 명령을 만들지 않는다(판정 불가)
PS_QUOTES = "'\u2018\u2019\u201A\u201B"


def ps_quote(p: str) -> str:
    """PowerShell 작은따옴표 글자. -LiteralPath 와 함께 — 와일드카드·변수 풀이 없음.
    작은따옴표 꼴 글자(곧은·둥근 4종)가 든 경로는 받지 않는다(ValueError) — move_plan·verify_done 이 먼저 「판정 불가」로 막는다."""
    p = str(p)
    if any(q in p for q in PS_QUOTES):
        raise ValueError("quote_in_path")
    return "'" + p + "'"


def _strip_q(p: str) -> str:
    return str(p or "").strip().strip("'\"").rstrip("\\/")


def _split_win(p: str) -> tuple:
    p = _strip_q(p).replace("/", "\\")
    return (p.rsplit("\\", 1)[0], p.rsplit("\\", 1)[1]) if "\\" in p else ("", p)


def move_plan(cmd: str):
    """Move-Item·Copy-Item 명령 원문 → 앱이 확인할 대상. None = 옮기기·복사 아님.
    {verb, src, srcdir, pattern, wild, dest, destdir, destname, undecidable}. 출발지 이름에 * ? [ ] → wild(이름은 앱이 목록으로 확정).
    폴더 자리에 와일드카드·상대 경로·변수 → undecidable(완료 판정 불가)."""
    pc = parse_command(cmd)
    if pc["verb"] not in ("move-item", "copy-item") or not pc["paths"] or not pc["dest"]:
        return None
    src, dest = _strip_q(pc["paths"][0]), _strip_q(pc["dest"])
    srcdir, pattern = _split_win(src)
    out = {"verb": pc["verb"], "src": src, "srcdir": srcdir, "pattern": pattern, "wild": bool(WILD_RX.search(pattern)),
           "dest": dest, "undecidable": ""}
    absr = lambda x: bool(re.match(r"^[A-Za-z]:\\", x))
    if any(q in src + dest for q in PS_QUOTES):
        out["undecidable"] = "경로에 작은따옴표 꼴 글자(' ‘ ’ ‚ ‛)가 있어 앱이 안전한 확인 명령을 만들 수 없습니다"
    elif not absr(src) or not absr(dest) or "$" in src + dest:
        out["undecidable"] = "경로가 절대 경로가 아니거나 변수가 들어 있어 앱이 대상을 정할 수 없습니다"
    elif WILD_RX.search(srcdir) or WILD_RX.search(dest):
        out["undecidable"] = "폴더 자리에 와일드카드가 있어 앱이 대상을 정할 수 없습니다"
    last = _split_win(dest)[1]
    if not out["wild"] and re.search(r"\.[A-Za-z0-9]{1,12}$", last) and "." in pattern:
        out["destdir"], out["destname"] = _split_win(dest)          # 파일 이름까지 준 대상
    else:
        out["destdir"], out["destname"] = dest, ("" if out["wild"] else pattern)
    return out


def check_commands(mv: dict, phase: str) -> list:
    """앱이 만드는 전·후 확인 명령(읽기만, -LiteralPath). [(role, command)]"""
    if mv["wild"]:
        lst = lambda d: f"Get-ChildItem -LiteralPath {ps_quote(d)} -File | Select-Object -ExpandProperty Name"
        return [(phase + ":src", lst(mv["srcdir"])), (phase + ":dest", lst(mv["destdir"]))]
    destfull = mv["destdir"] + "\\" + mv["destname"]
    out = [(phase + ":src", f"Test-Path -LiteralPath {ps_quote(mv['src'])}"),
           (phase + ":dest", f"Test-Path -LiteralPath {ps_quote(destfull)}")]
    if phase == "after":
        out.append(("after:info", f"Get-Item -LiteralPath {ps_quote(destfull)} | Format-List FullName, Length, LastWriteTime"))
    return out


def _lines(txt) -> list:
    return [ln.strip() for ln in str(txt or "").splitlines() if ln.strip()]


def _truth(txt):
    ls = [x.lower() for x in _lines(txt)]
    return True if ls[:1] == ["true"] else (False if ls[:1] == ["false"] else None)


def friendly_block(reason: str, cmd: str) -> tuple:
    """(왜, 필요한 것, 버튼 글, 버튼이 보낼 말). 서버 기록의 실패 이유로만 만든다."""
    if reason.startswith("path:"):
        p = reason[5:]
        if "\\downloads\\" in p.lower() + "\\" and re.search(r"\.[a-z0-9]{2,12}$", p.lower()):
            return ("파일이 내려받기 폴더에 없습니다", "내려받기부터 다시 할까요", "내려받기부터 다시 하기", "내려받기부터 다시 해 줘")
        return ("경로가 없습니다: " + p, "맞는 위치를 알려 주시겠어요", "위치 다시 찾기", "위치를 다시 찾아 줘")
    if reason.startswith("dest:"):
        return ("옮길 곳 폴더가 없습니다: " + reason[5:], "옮길 곳을 정해 주시겠어요", "옮길 곳 다시 찾기", "옮길 곳을 다시 찾아 줘")
    if reason.startswith("empty:"):
        return ("찾아도 나오지 않습니다: " + reason[6:], "어디에 있는지 알려 주시겠어요", "다시 찾아 보기", "다시 찾아 줘")
    if reason.startswith("app:"):              # 결정 38 ②(나): 앱이 스스로 멈춘 것 — 앱이 적은 실제 까닭 그대로
        return (reason[4:].split(". ")[0].rstrip("."), "단추를 누르시면 이어서 합니다", "이어서 하기", "이어서 해 줘")
    if reason.startswith("again:"):
        return ("같은 목록만 되풀이해 보고 남은 일로 넘어가지 못해 앱이 멈췄습니다", "단추를 누르시면 남은 일을 이어서 합니다", "이어서 하기", "이어서 해 줘")
    if reason == "stuck":
        return ("차선우가 더 할 방법을 찾지 못했습니다", "어떻게 이어 할지 한 줄로 알려 주세요", "다른 방법으로 하기", "다른 방법으로 해 줘")
    if reason.startswith("exit:"):              # 기계 부호는 화면에 내지 않는다
        return ("명령이 실패했습니다", "단추를 누르시면 다른 방법으로 합니다", "다른 방법으로 하기", "다른 방법으로 해 줘")
    if reason.startswith("canceled"):
        return ("본부장님이 카드를 취소했습니다", "다른 방법으로 할까요", "다른 방법으로 하기", "다른 방법으로 해 줘")
    if reason.startswith("engine"):
        # 8판: 앱이 엔진을 2번 스스로 켜 본 뒤에만 여기로 온다(묻지 않음)
        return ("차선우 모델 엔진을 2번 켜 보았지만 응답하지 않습니다", "메인 컴퓨터에서 올라마가 오류로 꺼지지 않았는지 봐 주세요",
                "다시 이어서 하기", "이어서 해 줘")
    if reason.startswith(("notmoved:", "notverified:")):
        why = reason.split(":", 1)[1].strip()
        if "맞는 파일이 없었습니다" in why:
            return ("출발지에 맞는 파일이 없습니다 — " + why, "파일이 어디 있는지 알려 주시겠어요", "다시 찾아 보기", "파일을 다시 찾아 줘")
        return ("앱 확인에서 옮겨지지 않았습니다 — " + why, "어떻게 할지 알려 주시겠어요", "다시 해 보기", "다시 해 줘")
    if reason.startswith("browser_install"):      # 9판 크롬 손
        return ("크롬 손 준비물 설치가 2번 다 되지 않았습니다", "이 컴퓨터의 인터넷 연결을 확인해 주세요", "다시 설치하기", "크롬 손 준비물을 다시 설치하고 이어서 해 줘")
    if reason.startswith("browser_steps"):
        return ("크롬에서 동작을 많이 했는데도 끝내지 못했습니다", "이어서 할까요", "이어서 하기", "이어서 해 줘")
    if reason.startswith("browser_same"):
        return ("크롬 화면이 눌러도 그대로입니다", "크롬 창을 한번 봐 주시고 어떻게 할지 알려 주시겠어요", "다시 해 보기", "화면을 다시 보고 이어서 해 줘")
    if reason.startswith("nostep"):
        return ("차선우가 다음 걸음(명령)을 정하지 못했습니다", "어떻게 할지 한 줄로 알려 주시겠어요", "이어서 하기", "이어서 해 줘")
    return ("같은 단계가 계속 실패합니다: " + reason, "다른 방법으로 할까요", "다른 방법으로 하기", "다른 방법으로 해 줘")


class FinishLoop:
    """App 에 붙는 고리. app 의 db·hand_prepare·hand_create·build_context·hub 를 쓴다."""

    def __init__(self, app, hand_note: str, hand_fns: set, now, guard_mod=None):
        self.app = app
        self.guard = guard_mod
        self.hand_note = hand_note
        self.hand_fns = hand_fns
        self.now = now
        self.lock = threading.RLock()
        self.threads: dict = {}          # task_id -> Thread(살아 있는 고리)
        self.conns: dict = {}            # 13판 ⑫ conv_id -> 지금 두뇌에게 묻는 연결(멈춘 일을 깨울 때 끊는다)
        db = app.db
        with db.lock:
            db.conn.executescript("""
CREATE TABLE IF NOT EXISTS tasks (          -- 6판 끝까지 하기 고리 한 일
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id INTEGER NOT NULL,
    goal TEXT NOT NULL,
    steps TEXT NOT NULL DEFAULT '[]',
    step_idx INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',     -- active | blocked | done | stopped
    phase TEXT NOT NULL DEFAULT 'thinking',    -- active 일 때: thinking | waiting | running
    log TEXT NOT NULL DEFAULT '[]',            -- 카드마다 {card, step, way, ok, reason, cmd}
    rule TEXT NOT NULL DEFAULT '{}',           -- {alt: {step, reason, ways}} 같은 이유 2번 → 다른 길 1번
    nudges INTEGER NOT NULL DEFAULT 0,
    rounds INTEGER NOT NULL DEFAULT 0,
    blocked TEXT NOT NULL DEFAULT '{}',
    done_line TEXT NOT NULL DEFAULT '',
    started_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    finished_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_tasks_conv ON tasks(conv_id, id);
""")
            cols = {r[1] for r in db.conn.execute("PRAGMA table_info(hand_actions)")}
            if "task_id" not in cols:
                db.conn.execute("ALTER TABLE hand_actions ADD COLUMN task_id INTEGER")
            if "kind" not in {r[1] for r in db.conn.execute("PRAGMA table_info(tasks)")}:      # 9판: browser = 크롬 손이 이어 가는 일
                db.conn.execute("ALTER TABLE tasks ADD COLUMN kind TEXT NOT NULL DEFAULT ''")
            if "say_id" not in {r[1] for r in db.conn.execute("PRAGMA table_info(tasks)")}:
                db.conn.execute("ALTER TABLE tasks ADD COLUMN say_id INTEGER")          # 이 일을 시키신 말씀(결정 40)
            db.conn.execute("CREATE TRIGGER IF NOT EXISTS hand_of_task AFTER UPDATE OF task_id ON hand_actions WHEN NEW.task_id IS NOT NULL BEGIN "
                            "UPDATE hand_actions SET say_id=COALESCE((SELECT say_id FROM tasks WHERE id=NEW.task_id), say_id) WHERE id=NEW.id; END")      # 일에 묶인 손 작업은 그 일을 시키신 말씀의 것
            # 앱이 다시 켜졌을 때 모델에게 묻던 중이던 일은 끊긴 것 — 「멈춤」으로 사실대로
            db.conn.execute("UPDATE tasks SET status='blocked', blocked=?, updated_at=? WHERE status='active' AND phase='thinking'",
                            (json.dumps({"why": "앱이 다시 켜져 고리가 끊겼습니다", "need": "이어서 할까요",
                                         "button": {"label": "이어서 하기", "say": "이어서 해 줘"}, "tried": []},
                                        ensure_ascii=False), now()))
            db.conn.commit()

    # ---------------- 저장 ----------------
    def get(self, tid):
        r = self.app.db.one("SELECT * FROM tasks WHERE id=?", (int(tid),))
        return dict(r) if r else None

    def active_for(self, cid):
        mine = self.app.cuts.here(cid)       # 17판: 여러 컷 일은 그 일의 답에서만 보인다(뽑는 동안 하신 다른 말씀이 그 일을 고치거나 닫지 않게)
        r = self.app.db.one("SELECT * FROM tasks WHERE conv_id=? AND status IN ('active','blocked') AND " + ("id=?" if mine else "kind<>?") + " ORDER BY id DESC LIMIT 1",
                            (cid, mine or "cuts"))
        return dict(r) if r else None

    def save(self, t: dict, **kw):
        kw["updated_at"] = self.now()
        sets = ", ".join(f"{k}=?" for k in kw)
        vals = [json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in kw.values()]
        self.app.db.x(f"UPDATE tasks SET {sets} WHERE id=?", (*vals, t["id"]))
        t.update(kw)

    def open(self, cid: int, goal: str, steps: list, current=None, boss=False) -> dict:
        """task_steps: 이 대화의 일(진행·멈춤)이 있으면 이어서(목표·단계 고침), 없으면 새로. boss=True 면 goal 은 사용자 말씀 그대로."""
        goal = re.sub(r"\s+", " ", str(goal or "") if boss else ko_only.field(goal)).strip()[:160] or "맡은 일"      # 10판: 상태 띠·카드에 보이는 글도 한국어만
        steps = [re.sub(r"\s+", " ", ko_only.field(s, f"{i}단계")).strip()[:80] for i, s in enumerate((x for x in steps or [] if str(x).strip()), 1)][:8]
        t = self.active_for(cid)
        if t:
            kw = {"goal": t["goal"] if t.get("kind") == "cuts" else goal, "steps": steps or json.loads(t["steps"])}
            if t["status"] == "blocked":
                kw.update(status="active", phase="thinking", blocked={}, rule={}, nudges=0)
            if isinstance(current, int) and current >= 1:
                kw["step_idx"] = current - 1
            self.save(t, **kw)
            return self.get(t["id"])
        idx = current - 1 if isinstance(current, int) and current >= 1 else 0
        n = self.now()
        tid = self.app.db.x("INSERT INTO tasks(conv_id,goal,steps,step_idx,status,phase,started_at,updated_at) "
                            "VALUES(?,?,?,?,?,?,?,?)", (cid, goal, json.dumps(steps, ensure_ascii=False), idx, "active",
                                                        "thinking", n, n))
        self.app.db.x("UPDATE tasks SET say_id=? WHERE id=?", (self.app.say_now(cid), tid))
        self.app.log("task_open", task=tid, steps=len(steps))
        return self.get(tid)

    def set_step(self, t: dict, current):
        try:
            c = int(current)
        except (TypeError, ValueError):
            return
        n = len(json.loads(t["steps"]) or [])
        if c >= 1 and (not n or c <= n):
            self.save(t, step_idx=c - 1)

    # ---------------- 카드 만들기(고리·대화 공통) ----------------
    def make_cards(self, t: dict, cid: int, calls: list, outside: bool, refuse_note: list) -> list:
        """calls: [(fn, raw_args)] (pc_run·pc_write_file …). 읽기 전용 pc_run 2개 이상 → 카드 한 장
        (명령마다 다시 점검해 하나라도 위험·판정 불가면 묶지 않고 따로 카드).
        같은 이유 2번 실패한 단계의 같은 방식은 카드를 띄우지 않는다(refuse_note 에 이유).
        한 차례 장수 상한은 없다(결정 39 ③ — 넷째부터 말없이 빠졌다. 되풀이·전체 건수는 no_cards.skip 이 본다). 돌려줌: 만든 카드 번호 목록."""
        app = self.app
        rule = json.loads(t["rule"] or "{}") if t else {}
        alt = rule.get("alt") if isinstance(rule.get("alt"), dict) else None
        ro, rest = [], []
        for fn, a in calls:
            if fn == "pc_run" and readonly_command(str(a.get("command") or "")):
                ro.append(a)
            else:
                rest.append((fn, a))
        made = []
        if len(ro) >= 2:
            hid = self.make_batch(t, cid, ro, outside)
            if hid:
                made.append(hid)
            else:
                rest = [("pc_run", a) for a in ro] + rest     # 묶을 수 없음(위험·판정 불가 섞임) → 따로
        else:
            rest = [("pc_run", a) for a in ro] + rest
        for fn, a in rest:
            if t and "step" in a:
                self.set_step(t, a.get("step"))
            if t and alt and fn == "pc_run":
                cmd = str(a.get("command") or "")
                if step_key(cmd) == alt.get("step") and way_key(cmd) in (alt.get("ways") or []):
                    refuse_note.append(f"같은 단계가 같은 이유로 2번 실패한 방식이라 카드를 띄우지 않았습니다: {cmd[:160]} — "
                                       "다른 길(찾기·다른 경로·다른 명령)로 부르세요.")
                    app.log("task_same_way_refused", task=t["id"])
                    continue
            refuse, why, info = app.hand_prepare(cid, fn, a)
            if refuse:
                refuse_note.append(f"카드를 띄우지 못했습니다({refuse})")
                continue
            made.append(self.create_card(t, cid, info, outside))
        if t and made:
            self.save(t, phase="waiting")
        return made

    def make_batch(self, t, cid: int, ros: list, outside: bool):
        """읽기만 하는 명령 여러 개 → 카드 한 장(kind='batch'). 카드에 명령 원문 전부.
        명령마다 카드 점검(hand_prepare)을 다시 해 지움(danger)·경로 판정 불가(빨간 줄 말고 남는 unsure)·
        읽기 실패가 하나라도 있으면 묶지 않는다(None) — 위험 표시가 묶음에 가려지지 않게."""
        app = self.app
        cmds, reds = [], []
        for a in ros:
            refuse, why, info = app.hand_prepare(cid, "pc_run", a)
            if refuse:
                return None
            p = info.get("plan") or {}
            extra_unsure = [u for u in (p.get("unsure") or []) if u not in (p.get("red_lines") or [])]
            if info.get("danger") or extra_unsure or not p.get("reading_ok", True):
                app.log("task_batch_refused", task=t["id"] if t else 0)
                return None
            cmds.append({"command": info["args"]["command"], "cwd": info["args"].get("cwd") or "",
                         "cwd_full": p.get("cwd"), "reading": info.get("summary") or "", "step": a.get("step")})
            for r in p.get("red_lines") or []:
                if r not in reds:
                    reds.append(r)
        if len(cmds) < 2:
            return None
        if t:
            for c in cmds:
                if c["step"] is not None:
                    self.set_step(t, c["step"])
        n = len(cmds)
        info = {"fn": "pc_run", "args": [{"command": c["command"], "cwd": c["cwd"]} for c in cmds],
                "plan": {"commands": [{k: c[k] for k in ("command", "cwd", "cwd_full", "reading")} for c in cmds],
                         "readonly": True, "red_lines": reds, "unsure": reds,
                         "short_summary": f"찾기·확인 {n}개",      # 7판 B: 제목은 짧은 동사구만
                         "target": cmds[0]["command"][:80], "cwd": cmds[0]["cwd_full"]},
                "summary": f"읽기만 하는 찾기·확인 명령 {n}개(바꾸는 것 없음)", "danger": 0}
        hid = app.hand_create(cid, info, outside, kind="batch")
        if t:
            app.db.x("UPDATE hand_actions SET task_id=? WHERE id=?", (t["id"], hid))
        app.log("task_batch", task=t["id"] if t else 0, n=n)
        return hid

    # ---------------- 카드가 끝난 뒤 ----------------
    def card_outcome(self, row) -> dict:
        """카드 한 장의 결과 → {ok, reason, cmd, step, way, readonly, out}. 이유는 프로그램 출력(정리한 오류 한 줄)에서만."""
        rj = json.loads(row["result_json"] or "{}")
        args = json.loads(row["args"] or "{}")
        status = row["status"]
        items = rj.get("items") if isinstance(rj.get("items"), list) else None
        if row["kind"] in ("batch", "checked", "appcheck"):
            cmds = [str(a.get("command") or "") for a in args] if isinstance(args, list) else []
            if row["kind"] == "checked":       # 앱 확인을 붙인 옮기기 카드: 단계·방식은 차선우 명령(main) 으로
                cmds = [str(a.get("command") or "") for a in args if a.get("role") == "main"] or cmds
        else:
            cmds = [str(args.get("command") or args.get("path") or "")] if isinstance(args, dict) else [""]
        cmd = cmds[0] if cmds else ""
        oc = {"card": row["id"], "cmd": cmd, "cmds": cmds, "ok": status == "done", "reason": "",
              "readonly": row["kind"] in ("batch", "appcheck") or (row["kind"] != "checked" and row["fn"] == "pc_run" and readonly_command(cmd)),
              "app": row["kind"] == "appcheck",
              "step": step_key(cmd) if row["fn"] == "pc_run" else row["fn"] + ":" + _base(cmd),
              "way": way_key(cmd) if row["fn"] == "pc_run" else row["fn"] + ":" + cmd.lower()}
        if status in ("stopped", "canceled"):
            oc["reason"] = "canceled"
            return oc
        if status != "done":
            el = str(rj.get("error_line") or "")
            if items:
                mains = [it for it in items if it.get("role") == "main"]
                bad = [it for it in (mains or items) if not it.get("ok")]
                el = str((bad[0] if bad else items[0]).get("error_line") or "")
                if bad:
                    oc["cmd"] = bad[0].get("command") or cmd
                    oc["step"], oc["way"] = step_key(oc["cmd"]), way_key(oc["cmd"])
            pc = parse_command(oc["cmd"])
            m = re.match(r"^경로가 없습니다: (.+)$", el)
            m2 = re.match(r"^옮길 곳 폴더가 없습니다: (.+)$", el)
            if m2:
                oc["reason"] = "dest:" + m2.group(1).strip()
            elif m:
                oc["reason"] = "path:" + m.group(1).strip()
            elif el.startswith("경로가 없습니다") and pc["verb"] in ("move-item", "copy-item") and pc["dest"]:
                oc["reason"] = "dest:" + pc["dest"]
            elif el:
                oc["reason"] = "err:" + el[:80]
            else:
                oc["reason"] = "exit:" + str(rj.get("exit_code"))
            return oc
        if row["kind"] == "checked":
            v = self.verify_move(row)
            oc["verify"] = v
            if v["state"] is False:          # 종료 코드 0 이어도 앱 확인으로 옮겨진 게 없으면 실패(와일드카드 빈 옮기기 등)
                oc["ok"] = False
                oc["reason"] = "notmoved:" + v["why"][:160]
            return oc
        if row["kind"] == "appcheck":
            v = self.verify_appcheck(row)
            oc["verify"] = v
            if not v["ok"]:
                oc["ok"] = False
                oc["reason"] = "notverified:" + v["why"][:160]
            return oc
        # 성공했지만 찾기 결과가 비었으면 「찾지 못함」(다른 길로 쳤을 때 실패로 센다)
        outs = [it for it in (items or [])] or [{"command": cmd, "output": rj.get("clean") or "", "ok": True}]
        searches = [it for it in outs if parse_command(it.get("command") or "")["verb"] == "get-childitem"
                    and re.search(r"(?i)\s-(recurse|r|filter|include)\b", " " + str(it.get("command") or ""))]
        if searches and all(not str(it.get("output") or "").strip() for it in searches):
            pc = parse_command(searches[0].get("command") or "")
            oc["ok"] = False
            oc["reason"] = "empty:" + (pc["filter"] or (pc["paths"][0] if pc["paths"] else ""))
            oc["empty_search"] = True
        return oc

    def spawn(self, t: dict, fn):
        """9판: 고리 실 하나를 띄운다(살아 있는 고리로 셈 — 상태 띠가 두 번 묻지 않게)."""
        def go():
            try:
                fn()
            except Exception as e:  # noqa
                self.app.log("task_error", task=t["id"], err=type(e).__name__)
                tt = self.get(t["id"])
                if tt and tt["status"] == "active":
                    self.block(tt, "nostep", None)
            finally:
                with self.lock:
                    if self.threads.get(t["id"]) is threading.current_thread():
                        self.threads.pop(t["id"], None)
        th = threading.Thread(target=go, name=f"task-{t['id']}-browser", daemon=True)
        with self.lock:
            self.threads[t["id"]] = th
        th.start()

    def after_card(self, hid: int):
        """_hand_run 끝에서 부른다(카드가 일에 묶여 있을 때). 고리 다음 차례를 따로 실을에서."""
        row = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,))
        if not row or not row["task_id"]:
            return
        if (self.get(row["task_id"]) or {}).get("kind") == "cuts":      # 17판 여러 컷 일
            return self.app.cuts.after(row)
        th = threading.Thread(target=self._after_card, args=(row["task_id"], hid), name=f"task-{row['task_id']}",
                              daemon=True)
        with self.lock:
            self.threads[row["task_id"]] = th
        th.start()

    def cut(self, tid: int):
        """13판 ⑫: 대답 없는 두뇌 요청 하나를 끊는다(고리는 그대로 — 엔진을 살펴보고 같은 차례를 다시 묻는다)."""
        t = self.get(tid)
        conn = self.conns.get(t["conv_id"]) if t else None
        try:
            if conn is not None and conn.sock is not None:
                conn.sock.shutdown(2)
        except OSError:
            pass

    def halt(self, cid: int, since, stop=None):
        """: 사용자이 「멈춤」 하신 답의 일(그 답이 열었거나 손댄 일)을 멈춘 일로 닫는다 — 지킴이도 상태 띠도 도로 깨우지 않는다.
        그 답이 손대지 않은 앞의 일(카드 ✅ 를 기다리는 일 등)은 그대로 둔다. 이어 하시려면 다시 말씀하시거나 「다시 하기」."""
        n = self.now()
        self.app.db.x("UPDATE tasks SET status='stopped', phase='', updated_at=?, finished_at=? WHERE conv_id=? AND status IN ('active','blocked') AND kind<>'cuts' AND updated_at>=?", (n, n, int(cid), int(since)))
        if self.app.cuts.here(cid) and (stop is None or self.app.cuts.holds(cid, stop)):          # 17판: 여러 컷 일의 답이면 도는 컷·기다리는 카드까지 전부
            self.app.cuts.stop(self.app.cuts.here(cid), say=True)

    def kick(self, t: dict, note: str = ""):
        """열린 일에 기다리는 카드도, 살아 있는 고리도 없으면 모델에게 다음 걸음을 다시 묻는다(멈춘 채 두지 않음)."""
        if t.get("kind") == "cuts":
            return self.app.cuts.poke(t["id"])
        with self.lock:
            if self.alive(t["id"]):
                return
            th = threading.Thread(target=self._kick, args=(t["id"], note), name=f"task-{t['id']}-kick", daemon=True)
            self.threads[t["id"]] = th
        th.start()

    def _kick(self, tid: int, note: str):
        try:
            t = self.get(tid)
            if not t or t["status"] != "active":
                return
            left = self.app.db.one("SELECT COUNT(*) n FROM hand_actions WHERE task_id=? AND status IN ('pending','running')",
                                   (tid,))["n"]
            if left:
                return
            self.think(t, None, {}, [note or "일을 열었지만 아직 띄운 명령 카드가 없습니다. 지금 단계의 명령을 도구로 부르세요."])
        except Exception as e:  # noqa
            self.app.log("task_error", task=tid, err=type(e).__name__)
            t = self.get(tid)
            if t and t["status"] == "active":
                self.block(t, "nostep", None)
        finally:
            with self.lock:
                if self.threads.get(tid) is threading.current_thread():
                    self.threads.pop(tid, None)

    def card_canceled(self, hid: int):
        row = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,))
        if not row or not row["task_id"]:
            return
        t = self.get(row["task_id"])
        if not t or t["status"] != "active":
            return
        if t["kind"] == "cuts" and row["fn"] == "cuts_permit":
            return self.app.cuts.declined(row)      # 결정 24: 시작 카드를 닫으심 = 실행 0
        if t["kind"] == "cuts":
            return self.app.cuts.poke(t["id"])      # 도는 컷이 끝난 뒤 「카드를 닫으셨다」 로 멈춘다
        left = self.app.db.one("SELECT COUNT(*) n FROM hand_actions WHERE task_id=? AND status IN ('pending','running')",
                               (t["id"],))["n"]
        if left:
            return
        said = str(row["result"] or "").strip()          # 앱이 닫은 카드에는 까닭이 적혀 있다. 사용자이 닫으신 카드는 비어 있다
        self.block(t, "app:" + said if said else "canceled", row, extra_tried=None)

    @staticmethod
    def _items_by_role(row) -> dict:
        rj = json.loads(row["result_json"] or "{}")
        return {it.get("role"): it for it in (rj.get("items") or []) if isinstance(it, dict) and it.get("role")}

    def verify_move(self, row) -> dict:
        """앱이 붙인 전·후 확인(-LiteralPath)으로 실제로 옮겨졌는지. state True(확인됨) / False(안 옮겨짐) / 'pending'(이름 확정 → 확인 카드)."""
        plan = json.loads(row["plan"] or "{}")
        mv = plan.get("move") or {}
        it = self._items_by_role(row)
        main = it.get("main") or {}
        if not main.get("ok"):
            return {"state": False, "why": "차선우 명령이 실패했습니다"}
        copy = mv.get("verb") == "copy-item"
        if mv.get("wild"):
            pat = mv["pattern"].lower()
            b_src = [n for n in _lines((it.get("before:src") or {}).get("output")) if fnmatch.fnmatch(n.lower(), pat)]
            b_dst = [n.lower() for n in _lines((it.get("before:dest") or {}).get("output"))]
            a_src = [n.lower() for n in _lines((it.get("after:src") or {}).get("output"))]
            a_dst = [n.lower() for n in _lines((it.get("after:dest") or {}).get("output"))]
            if not b_src:
                return {"state": False, "why": f"옮기기 전 출발지({mv['srcdir']})에 {mv['pattern']} 에 맞는 파일이 없었습니다"}
            moved = [n for n in b_src if n.lower() in a_dst and n.lower() not in b_dst and (copy or n.lower() not in a_src)]
            if not moved:
                return {"state": False, "why": "출발지 파일이 목적지에 새로 나타나지 않았습니다"}
            exp = []
            for n in moved:
                exp.append([mv["destdir"] + "\\" + n, True])
                if not copy:
                    exp.append([mv["srcdir"] + "\\" + n, False])
            return {"state": "pending", "names": moved, "expect": exp, "info": [mv["destdir"] + "\\" + n for n in moved]}
        destfull = mv["destdir"] + "\\" + mv["destname"]
        b_src, b_dst = _truth((it.get("before:src") or {}).get("output")), _truth((it.get("before:dest") or {}).get("output"))
        a_src, a_dst = _truth((it.get("after:src") or {}).get("output")), _truth((it.get("after:dest") or {}).get("output"))
        info = (it.get("after:info") or {}).get("output") or ""
        if b_src is not True:
            return {"state": False, "why": f"옮기기 전 출발지에 {mv['src']} 가 없었습니다"}
        if a_dst is not True or not re.search(r"(?im)^FullName\s*:\s*" + re.escape(destfull) + r"\s*$", info):
            return {"state": False, "why": f"옮긴 뒤 목적지에 {destfull} 가 없습니다"}
        if copy and b_dst is True:
            return {"state": False, "why": f"목적지에 {destfull} 가 원래 있었습니다(복사됐는지 앱이 가릴 수 없음)"}
        if not copy and b_dst is not False:
            return {"state": False, "why": f"옮기기 전 목적지에 같은 이름 {destfull} 가 원래 있었습니다(옮겨졌는지 앱이 가릴 수 없음)"}
        if not copy and a_src is not False:
            return {"state": False, "why": f"옮긴 뒤에도 출발지에 {mv['src']} 가 남아 있습니다"}
        return {"state": True, "paths": [destfull], "info": info.strip()}

    def verify_appcheck(self, row) -> dict:
        plan = json.loads(row["plan"] or "{}")
        it = self._items_by_role(row)
        for i, (path, want) in enumerate(plan.get("expect") or []):
            got = _truth((it.get(f"test:{i}") or {}).get("output"))
            if got is not bool(want):
                return {"ok": False, "why": f"{path} — {'있어야' if want else '없어야'} 하는데 {'있음' if got else ('없음' if got is False else '확인 못 함')}"}
        for i, path in enumerate(plan.get("info") or []):
            out = (it.get(f"info:{i}") or {}).get("output") or ""
            if not re.search(r"(?im)^FullName\s*:\s*" + re.escape(path) + r"\s*$", out):
                return {"ok": False, "why": f"{path} 의 이름·크기·수정 시각을 읽지 못했습니다"}
        return {"ok": True, "paths": list(plan.get("info") or [])}

    def make_appcheck(self, t, cid: int, expect: list, info: list, verify_for, title: str, auto_done=None):
        """앱이 직접 만든 확인 카드(읽기만, -LiteralPath). ✅ 없이는 실행 0 — 다른 카드와 같다."""
        args = [{"command": f"Test-Path -LiteralPath {ps_quote(p)}", "cwd": "", "role": f"test:{i}"} for i, (p, _w) in enumerate(expect)]
        args += [{"command": f"Get-Item -LiteralPath {ps_quote(p)} | Format-List FullName, Length, LastWriteTime", "cwd": "",
                  "role": f"info:{i}"} for i, p in enumerate(info)]
        cmds = [{"command": a["command"], "cwd": "", "cwd_full": self.app.cfg["tools"]["pc_work_dir"], "reading": "", "role": a["role"]}
                for a in args]
        hid = self.app.hand_create(cid, {"fn": "pc_run", "args": args,
                                         "plan": {"commands": cmds, "readonly": True, "red_lines": [], "unsure": [],
                                                  "short_summary": "옮긴 파일 확인" if "옮긴 파일" in title else "앱 확인",
                                                  "target": title[:300],     # 7판 B: 이름 목록은 제목 아래 한 줄 칸
                                                  "expect": expect, "info": info, "verify_for": verify_for, "auto_done": auto_done,
                                                  "cwd": self.app.cfg["tools"]["pc_work_dir"]},
                                         "summary": title + " · 앱이 만든 확인 명령(읽기만)", "danger": 0}, False, kind="appcheck")
        if t:
            self.app.db.x("UPDATE hand_actions SET task_id=? WHERE id=?", (t["id"], hid))
            self.save(self.get(t["id"]), phase="waiting")
        self.app.log("task_appcheck", task=t["id"] if t else 0)
        return hid

    def create_card(self, t, cid: int, info: dict, outside: bool) -> int:
        """일 안의 카드 만들기. 옮기기·복사(pc_run)면 앱이 만든 전·후 확인 명령을 같은 카드에 붙인다(kind='checked' —
        카드 얼굴에 앱 확인 명령 원문까지 전부 보이고, ✅ 한 번에 차례로: 앱 확인(전) → 차선우 명령 → 앱 확인(후))."""
        app = self.app
        mv = move_plan(str(info["args"].get("command") or "")) if t and info["fn"] == "pc_run" and isinstance(info["args"], dict) else None
        if mv and not mv["undecidable"]:
            main = {"command": info["args"]["command"], "cwd": info["args"].get("cwd") or "", "role": "main"}
            args = [{"command": c, "cwd": "", "role": r} for r, c in check_commands(mv, "before")] + [main] + \
                   [{"command": c, "cwd": "", "role": r} for r, c in check_commands(mv, "after")]
            plan = dict(info.get("plan") or {}, move=mv, checked=True,
                        commands=[{"command": a["command"], "role": a["role"]} for a in args])
            hid = app.hand_create(cid, dict(info, args=args, plan=plan), outside, kind="checked")
        else:
            if mv and mv["undecidable"]:
                info = dict(info, plan=dict(info.get("plan") or {}, move_undecidable=mv["undecidable"]))
            hid = app.hand_create(cid, info, outside)
        if t:
            app.db.x("UPDATE hand_actions SET task_id=? WHERE id=?", (t["id"], hid))
        return hid

    def _after_card(self, tid: int, hid: int):
        try:
            t = self.get(tid)
            if not t or t["status"] != "active":
                return
            row = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,))
            if self.app.browser.owns(row):          # 9판 크롬 손 카드·설치 카드
                return self.app.browser.after_card(t, row)
            left = self.app.db.one("SELECT COUNT(*) n FROM hand_actions WHERE task_id=? AND status IN ('pending','running') "
                                   "AND id<>?", (tid, hid))["n"]
            oc = self.card_outcome(row)
            log = json.loads(t["log"] or "[]")
            ent = {k: oc.get(k) for k in ("card", "cmd", "step", "way", "ok", "reason", "readonly", "app")}
            v0 = oc.get("verify")
            if isinstance(v0, dict) and row["kind"] in ("checked", "appcheck"):
                # 카드에도 앱 확인 판정을 적는다(명령이 종료 코드 0 이어도 옮겨지지 않았으면 카드가 「성공」으로만 보이지 않게)
                st_ = v0.get("state") if row["kind"] == "checked" else v0.get("ok")
                rj_ = json.loads(row["result_json"] or "{}")
                rj_["app_verify"] = {"state": st_, "why": v0.get("why") or "", "paths": v0.get("paths") or [],
                                     "names": v0.get("names") or []}
                self.app.db.x("UPDATE hand_actions SET result_json=? WHERE id=?", (json.dumps(rj_, ensure_ascii=False), row["id"]))
            log.append(ent)
            rule = json.loads(t["rule"] or "{}")
            notes = []
            v = oc.get("verify") or {}
            if row["kind"] == "checked" and v.get("state") == "pending" and oc["reason"] != "canceled":
                # 와일드카드 옮기기: 앱이 목록으로 확정한 이름마다 -LiteralPath 확인 카드를 띄운다(✅ 뒤 판정)
                ent["verified"] = "pending"
                self.save(t, log=log, rule=rule)
                ck = self.make_appcheck(t, row["conv_id"], v["expect"], v["info"], row["id"],
                                        f"앱 확인 — 옮긴 파일 {len(v['names'])}개(이름 확정: {', '.join(v['names'][:3])}{' …' if len(v['names']) > 3 else ''})")
                self.post(row["conv_id"], "", [{"type": "hand", "hand_id": ck}, {"type": "task", "task_id": t["id"]}])
                return
            if row["kind"] == "checked" and v.get("state") is True:
                ent["verified"] = True
                ent["paths"] = v["paths"]
                notes.append("앱 확인: 옮김 확인됨 — " + "; ".join(v["paths"]) + ". 다음 단계가 없으면 task_done 을 부르세요.")
            if row["kind"] == "checked" and v.get("state") is False:
                notes.append("앱 확인: 옮겨지지 않았습니다 — " + v["why"])
            if row["kind"] == "appcheck":
                plan = json.loads(row["plan"] or "{}")
                for e in log:
                    if e.get("card") == plan.get("verify_for"):
                        e["verified"] = True if v.get("ok") else False
                        if v.get("ok"):
                            e["paths"] = v["paths"]
                if v.get("ok"):
                    notes.append("앱 확인: 확인됨 — " + "; ".join(v["paths"]) + ". 다음 단계가 없으면 task_done 을 부르세요.")
                    if plan.get("auto_done"):
                        self.save(t, log=log, rule=rule)
                        self.finish(self.get(t["id"]), {"summary": plan["auto_done"], "check_card": row["id"],
                                                        "_verified_where": "; ".join(v["paths"])}, "")
                        return
                else:
                    notes.append("앱 확인: 확인되지 않았습니다 — " + v["why"])
            if oc["reason"] == "canceled":
                self.save(t, log=log)
                if not left:
                    self.block(t, "canceled", row)
                return
            alt = rule.get("alt") if isinstance(rule.get("alt"), dict) else None
            if alt and alt.get("waiting"):
                # 같은 이유 2번 뒤 「다른 길 1번」이 이 카드 — 안 되면 멈춤
                if not oc["ok"]:
                    self.save(t, log=log)
                    self.block(t, alt["reason"], row, alt_card=oc)
                    return
                rule = {}
                notes.append("다른 길이 통했습니다. 이 결과로 다음 걸음을 정하세요.")
            elif not oc["ok"]:
                same = [e for e in log if not e.get("ok") and e.get("step") == oc["step"] and e.get("reason") == oc["reason"]]
                if len(same) >= 2:
                    rule = {"alt": {"step": oc["step"], "reason": oc["reason"], "ways": sorted({e["way"] for e in same}),
                                    "waiting": True}}
                    notes.append(f"같은 단계가 같은 이유({oc['reason']})로 2번 실패했습니다. 세 번째는 같은 방식 금지 — "
                                 "다른 길(찾기·다른 경로·다른 명령) 한 번만 하세요. 그래도 안 되면 앱이 멈추고 본부장님께 여쭙니다.")
            self.save(t, log=log, rule=rule)
            if left:
                return                       # 같은 차례에 띄운 다른 카드가 아직 남음 — 다 끝난 뒤 한 번에 묻는다
            self.think(t, row, oc, notes)
        except Exception as e:  # noqa
            self.app.log("task_error", task=tid, err=type(e).__name__)
            t = self.get(tid)
            if t and t["status"] == "active":
                self.block(t, "nostep", None)
        finally:
            with self.lock:
                if self.threads.get(tid) is threading.current_thread():
                    self.threads.pop(tid, None)

    # ---------------- 모델에게 다음 걸음 묻기 ----------------
    def feedback(self, t: dict, row, oc: dict, notes: list) -> str:
        steps = json.loads(t["steps"] or "[]")
        cur = steps[t["step_idx"]] if steps and 0 <= t["step_idx"] < len(steps) else ""
        rj = json.loads(row["result_json"] or "{}") if row is not None else {}
        lines = [f"[끝까지 하기 — 앱 안내(본부장님 말씀 아님). 아래 결과는 앱이 실제 프로그램 출력에서 옮긴 것]",
                 f"일: {t['goal']}" + (f" · 단계 {t['step_idx'] + 1}/{len(steps)}: {cur}" if steps else "")]
        if len(steps) > 1:                                       # 결정 38 ②(가): 지금 단계만 보이면 이미 한 일을 또 한다
            lines.append("단계 전부: " + " → ".join(f"{i}. {s}" for i, s in enumerate(steps, 1)) + " (단계 번호는 늦을 수 있습니다. 실제로 한 것은 아래 줄입니다)")
        done = [e for e in json.loads((self.get(t["id"]) or {"log": ""})["log"] or "[]") if e.get("ok") and e.get("cmd")]
        if done:
            lines.append("이미 된 명령(또 부르지 마세요):")
            lines += [f"  ✓ {re.sub(chr(10), ' ', str(c))[:200]}" for c in dict.fromkeys(e["cmd"] for e in done[-8:])]
        if row is not None:
            verdict = "성공" if row["status"] == "done" and oc.get("ok", True) is not False else \
                ("찾지 못함" if oc.get("empty_search") else "실패")
            lines.append(f"방금 카드 {row['id']} 결과: {verdict}" + (f" · {rj.get('error_line')}" if rj.get("error_line") else ""))
            items = rj.get("items") if isinstance(rj.get("items"), list) else [
                {"command": oc.get("cmd"), "output": rj.get("clean") or "", "exit_code": rj.get("exit_code"),
                 "error_line": rj.get("error_line")}]
            ROLE = {"before:src": "앱 확인(옮기기 전·출발지)", "before:dest": "앱 확인(옮기기 전·목적지)",
                    "after:src": "앱 확인(옮긴 뒤·출발지)", "after:dest": "앱 확인(옮긴 뒤·목적지)", "after:info": "앱 확인(옮긴 뒤·파일 정보)"}
            items = sorted(items, key=lambda x: 0 if x.get("role") in (None, "main") else 1)   # 차선우 명령 먼저
            for it in items[:10]:
                out = str(it.get("output") or "").strip()
                rl = it.get("role")
                lab = "명령" if rl in (None, "main") else ROLE.get(rl, "앱 확인")
                lines.append(f"- {lab}: {str(it.get('command') or '')[:300]}\n  종료 코드 {it.get('exit_code')}"
                             + (f" · {it.get('error_line')}" if it.get("error_line") else "")
                             + "\n  출력: " + ((out[:1200] + ("\n…(뒷부분 생략)" if len(out) > 1200 else "")) if out else "(없음)"))
                for std, rest in pick_standard(out):
                    lines.append(f"표준 위치: {std} (같은 이름 {len(rest)}개는 custom_nodes·user·venv 아래 부품 폴더라 고르지 않음)")
            if rj.get("where"):
                w = rj["where"]
                lines.append(f"실행: 컴퓨터 {w.get('computer')} · 사용자 {w.get('user')} · 작업 폴더 {w.get('cwd')}")
            if oc.get("reason", "").startswith(("path:", "dest:")):
                lines.append("짐작한 경로일 수 있습니다. Test-Path 로 확인하고, 없으면 Get-ChildItem <윗 폴더> -Recurse "
                             "-Directory(파일이면 -File) -Filter <이름> 으로 찾으세요.")
            if row["status"] == "done" and not oc.get("readonly"):
                lines.append("쓰기·옮기기가 끝났습니다. 대상 폴더 목록을 보는 카드로 확인한 뒤 task_done(check_card, expect) 를 부르세요.")
        lines += notes
        lines.append("시키신 일에서 아직 안 한 다음 걸음을 도구로 부르세요(pc_run 카드 · task_done · task_stuck). 다 됐으면 task_done 입니다. 결과를 지어 말하지 마세요.")
        return "\n".join(lines)

    def think(self, t: dict, row, oc: dict, notes: list):
        """모델에게 다음 걸음을 묻는다. 도구를 안 내면 MAX_NUDGES 번까지 다시 묻고, 그래도 없으면 멈춤(사실대로)."""
        app = self.app
        cid = t["conv_id"]
        note = self.feedback(t, row, oc or {}, notes)
        if t.get("kind") == "browser":              # 9판: 크롬 손 일 안의 다른 카드가 끝남 → 크롬 손 고리로 이어 감
            return app.browser.loop(t, note=note)
        while True:
            t = self.get(t["id"])
            if not t or t["status"] != "active":
                return
            if t["rounds"] >= MAX_ROUNDS:
                return self.block(t, "nostep", row)
            # 사용자 말에 답하는 중이면 끝날 때까지 기다린다
            for _ in range(1200):
                with app.active_lock:
                    busy = cid in app.active
                if not busy:
                    break
                time.sleep(0.5)
            self.save(t, phase="thinking", rounds=t["rounds"] + 1)
            try:
                content, calls = self.model_round(cid, note)
            except Exception as e:  # noqa
                app.log("task_engine_error", task=t["id"], err=type(e).__name__)
                # 8판(덧붙임 1): 「엔진을 켠 뒤 이어서 할까요」 묻지 않는다 — 앱이 엔진을 스스로 켜고 응답을 기다린 뒤 같은 차례를
                #  다시 묻는다. 같은 이유로 2번 못 켤 때만 멈춤.
                off = lambda _s=0: (self.get(t["id"]) or {}).get("status") != "active"  # noqa: E731 — 기다리는 동안 그만두신 일
                eng = app.engines.ensure_ollama(attempts=2, on_wait=off) if hasattr(app, "engines") else {"ok": False, "tried": []}
                if off():
                    return
                if eng.get("ok"):
                    try:
                        content, calls = self.model_round(cid, note)
                    except Exception as e2:  # noqa
                        app.log("task_engine_error", task=t["id"], err=type(e2).__name__)
                        return self.block(t, "engine", row, extra_tried=eng.get("tried") or [
                            "차선우 모델 엔진 켜기 — 켜졌지만 다시 물어도 답이 오지 않음"])
                else:
                    return self.block(t, "engine", row, extra_tried=eng.get("tried"))
            t = self.get(t["id"])
            if not t or t["status"] != "active":
                return
            content = self.truth(t, content, calls)
            if any(c["function"]["name"] in app.browser_fns for c in calls):     # 9판: 다음 걸음이 크롬 손
                return app.browser.loop(t, note=note, calls=calls, content=content)
            refuse_note, hand_calls, again = [], [], ""
            finished = False
            for c in calls:
                fn, a = c["function"]["name"], c["function"].get("arguments") or {}
                if not isinstance(a, dict):
                    a = {}
                if fn == "task_steps":
                    self.open(cid, a.get("goal") or t["goal"], a.get("steps") or json.loads(t["steps"]), a.get("current"), boss=not a.get("goal"))
                    t = self.get(t["id"])
                elif fn == "task_done":
                    ok, why = self.verify_done(t, a)
                    if ok:
                        self.finish(t, a, content)
                        finished = True
                        break
                    if a.get("_made_card"):        # 앱이 확인 카드를 띄움 → ✅ 뒤 앱이 판정(모델 차례 끝)
                        self.post(cid, content, [{"type": "hand", "hand_id": a["_made_card"]}, {"type": "task", "task_id": t["id"]}])
                        finished = True
                        break
                    refuse_note.append("완료로 적지 않았습니다: " + why)
                elif fn == "task_stuck":
                    ok, why = self.stuck_allowed(t)
                    if ok:
                        self.block(t, (json.loads(t["rule"] or "{}").get("alt") or {}).get("reason") or "stuck", row,
                                   model=a)
                        finished = True
                        break
                    refuse_note.append("아직 멈추지 않습니다: " + why)
                elif fn in ("pc_run", "pc_write_file"):
                    seen = self.seen_already(t, a) if fn == "pc_run" else None
                    if seen is not None:
                        again = str(a.get("command") or "")[:120]
                        refuse_note.append(f"같은 확인을 이미 두 번 했고 결과가 같아 또 돌리지 않았습니다: {str(a.get('command'))[:200]}\n  그 출력: {seen[:1200] or '(없음)'}\n이 결과로 남은 일을 하거나, 다 됐으면 task_done 을 부르세요.")
                        continue
                    hand_calls.append((fn, a))
            if finished:
                return
            made = []
            if hand_calls:
                conv = app.db.one("SELECT outside_read FROM conversations WHERE id=?", (cid,))
                made = self.make_cards(t, cid, hand_calls, bool(conv and conv["outside_read"]), refuse_note)
            if made:
                self.post(cid, content, [{"type": "hand", "hand_id": h} for h in made] + [{"type": "task", "task_id": t["id"]}])
                self.save(self.get(t["id"]), nudges=0)
                app.log("task_step_cards", task=t["id"], n=len(made))
                return
            n = t["nudges"] + 1
            self.save(t, nudges=n)
            if n >= MAX_NUDGES:
                # 앱 확인에서 실제 원인이 나온 일이면 그 원인으로 멈춘다(「다음 걸음을 못 정함」 대신 사실대로)
                lg = json.loads(t["log"] or "[]")
                real = next((e.get("reason") for e in reversed(lg) if str(e.get("reason") or "").startswith(("notmoved:", "notverified:"))), None)
                return self.block(t, real or ("again:" if again else "nostep"), row, extra_tried=[f"같은 목록 보기 2번 — 결과가 같음: {again}"] if again and not real else None)
            note = (note + "\n" + "\n".join(refuse_note) + "\n" if refuse_note else note + "\n") + \
                "명령·확인 카드나 task_done·task_stuck 중 하나를 꼭 도구로 부르세요(글로만 답하면 일이 멈춥니다)."

    def ask_id(self, t):
        """이 일을 시키신 말씀의 번호."""
        if t.get("say_id"):
            return t["say_id"]
        return self.app.db.one("SELECT MAX(id) i FROM messages WHERE conv_id=? AND role='user' AND created_at<=?", (t["conv_id"], t["started_at"]))["i"]

    def truth(self, t, content, calls) -> str:
        """결정 39 ①: 고리 안의 말에도 앱 기록 줄을 붙인다. 다음 도구를 같이 부른 말은 아직 하는 중이라 흉내만 지운다."""
        if not (content or "").strip():
            return content
        st_ = self.app.say_truth
        return st_.clean(content) if calls else st_.check(self.app, t["conv_id"], self.ask_id(t), content)

    def seen_already(self, t, a):
        """같은 읽기 명령을 이 일에서 이미 두 번 했고, 그 사이·그 뒤에 바꾸는 명령이 없었고, 두 출력이 같으면 그 출력. 아니면 None."""
        flat = lambda x: re.sub(r"\s+", " ", str(x or "")).strip()      # noqa: E731
        cmd, same = flat(a.get("command")), []
        if not readonly_command(cmd):
            return None
        for r in self.app.db.q("SELECT * FROM hand_actions WHERE task_id=? AND status IN ('done','failed','stopped') ORDER BY id DESC LIMIT 30", (t["id"],)):
            if r["kind"] in ("batch", "appcheck"):               # 읽기만 하는 묶음 — 그 속의 같은 명령도 센다
                it = next((i for i in json.loads(r["result_json"] or "{}").get("items") or [] if flat(i.get("command")) == cmd and i.get("ok")), None)
                if it:
                    same.append(str(it.get("output") or "").strip())
                    if len(same) == 2:
                        return same[0] if same[0] == same[1] else None
                continue
            x = json.loads(r["args"] or "{}")
            mine = flat(x.get("command")) if isinstance(x, dict) and r["fn"] == "pc_run" else ""
            if not mine or not readonly_command(mine):
                return None
            if mine == cmd and r["status"] == "done":
                same.append(str(json.loads(r["result_json"] or "{}").get("clean") or "").strip())
                if len(same) == 2:
                    return same[0] if same[0] == same[1] else None
        return None

    def model_round(self, cid: int, note: str, extra=None):
        """extra: 9판 크롬 손 고리의 앞 걸음들(부른 도구·결과). None 이면 6판 그대로."""
        app = self.app
        app.says.into_task(cid)          # 13판 ㉒ 「지금 보내기」 하신 말씀을 다음 걸음 전에
        app.orders.sync()                # 16판 지시 장부
        specs = app.hub.specs()
        hand_specs = {k: v for k, v in specs.items() if v["fn"] in ("pc_run", "pc_write_file") and v.get("row") is None}
        bro = {k: v for k, v in specs.items() if v["fn"] in app.browser_fns and v.get("row") is None}
        if extra is None:
            hand_specs.update({k: v for k, v in bro.items() if k in app.browser_first})
            est, tail = app.est_tokens, 0
            early = {k: v for k, v in bro.items() if k in getattr(app, "browser_early", ())}
            tools = app.hub.ollama_tools(dict(hand_specs, **early)) + TASK_TOOLS
            sysx = self.hand_note + "\n" + TASK_NOTE + ("\n" + app.browser_note[0] if bro else "")
            if early:                        # 52판: 누르기·입력도 처음부터. 말씀과 최근 대화가 밀리면 열기·보기만
                need = app.talk_need(cid)
                tail = est(json.dumps(tools, ensure_ascii=False)) + est(note) + 24
                if est(app.fit_system(app.head(cid), sysx, tail + need["last"])) + 8 + tail + need["last"] + min(need["talk"], 1600) > app.hard_budget():
                    tools = app.hub.ollama_tools(hand_specs) + TASK_TOOLS
                    sysx = self.hand_note + "\n" + TASK_NOTE + "\n" + app.browser_note[2]
            messages, _d, _total = app.build_context(cid, reserve=2000 + len(note) // 2, system_extra=sysx,
                                                     hard_reserve=app.est_tokens(json.dumps(tools, ensure_ascii=False)) + app.est_tokens(note) + 24,
                                                     budget=app.budget() + app.browser_overhead(None, sysx))
        else:
            hand_fns = set(hand_specs)
            hand_specs.update(bro)
            tools = app.hub.ollama_tools(hand_specs) + [x for x in TASK_TOOLS if x["function"]["name"] != "task_steps"]
            sysx = self.hand_note + "\n" + app.browser_note[1]
            b = app.browser_budget()
            est = app.est_tokens
            conv = app.db.one("SELECT summary FROM conversations WHERE id=?", (cid,))
            need = app.talk_need(cid)                # 사용자 마지막 말은 자르지 않는다 — 화면 글은 그 나머지 자리에

            def left():
                tl = est(json.dumps(tools, ensure_ascii=False)) + est(note) + 24
                return app.hard_budget() - est(app.fit_system(app.head(cid), sysx, tl + need["last"] + 1500)) - 8 - tl - need["last"] - min(need["talk"], 800)
            if left() < 2500 and not any(m.get("tool_name") in hand_fns for m in extra):     # 자리가 모자라면 이 일에 안 쓰는 PC 손 설명부터 뺀다
                tools = [x for x in tools if x["function"]["name"] not in hand_fns]
                sysx = app.browser_note[1]
            room = max(400, left() - app.eye.weight(extra))      # 51판: 붙일 화면 그림의 몫
            ex = app.browser.fit(app.browser.compact(extra, room, est), room, est)
            used = sum(est(m.get("content") or "") + 8 + (est(json.dumps(m["tool_calls"], ensure_ascii=False)) if m.get("tool_calls") else 0) for m in ex)
            messages, _d, _total = app.build_context(cid, reserve=est(json.dumps(tools, ensure_ascii=False)) + est(note) + 16 + used,
                                                     system_extra=sysx, budget=b, as_tool=False)
            messages += ex
        messages.append({"role": "system", "content": note})
        content, calls = self._ask(cid, messages, tools, extra is not None)
        if ko_only.wanted(app.last_user_text(cid)):      # 한자·외국어를 부탁하신 답은 거르지 않는다(결정 39 ③)
            return content.strip(), calls
        f = ko_only.run(content)
        if f.garbled() and not calls and extra is not None:
            # 10판: 이 글은 그대로 사용자 화면의 끝말이 된다 → 한국어로만 한 번 더(도구 없이 — 새로 도는 도구 0)
            app.log("ko_again", han=f.han, kor=f.kor, loop=1)
            try:
                content, _no = self._ask(cid, messages + [{"role": "system", "content": ko_only.AGAIN}], None, True)
                return ko_only.settle(f.text, ko_only.run(content)).strip(), []
            except (OSError, http.client.HTTPException, RuntimeError, ValueError) as e:
                app.log("ko_again_error", err=type(e).__name__)
                return ko_only.with_note(f.text).strip(), []
        # 카드와 같이 온 글은 한국어 부분만. 6판 고리의 글만 있는 답은 화면에 안 나가고 고리가 다시 묻는다
        return f.text.strip(), calls

    def _ask(self, cid: int, messages: list, tools, in_browser: bool):
        """올라마 요청 한 번(한꺼번에 받기) → (글, 부른 도구)."""
        app = self.app
        body = app.chat_payload(app.photos.keep_room(messages, tools), False, False)
        if tools:
            body["tools"] = tools
        conn = app.upstream_conn()
        if in_browser:
            app.browser.conns[cid] = conn           # 「그만」이면 이 연결을 바로 끊는다
        self.conns[cid] = conn
        try:
            conn.request("POST", app.up_base + "/api/chat", json.dumps(body, ensure_ascii=False).encode("utf-8"),
                         {"Content-Type": "application/json"})
            r = conn.getresponse()
            data = r.read()
            if r.status != 200:
                raise RuntimeError(f"upstream_{r.status}")
            content, calls = "", []
            for line in data.decode("utf-8").splitlines() or [""]:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if obj.get("done"):
                    app.rooms.learn(body, obj.get("prompt_eval_count"))
                m = obj.get("message") or {}
                content += m.get("content") or ""
                for c in m.get("tool_calls") or []:
                    f = c.get("function") or {}
                    args = f.get("arguments")
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except Exception:
                            args = {}
                    calls.append({"function": {"name": str(f.get("name") or ""), "arguments": args or {}}})
            return say_guard.cut(content.strip())[0], calls        # 13판: 되풀이는 거기까지만
        finally:
            if self.conns.get(cid) is conn:
                self.conns.pop(cid, None)
            if in_browser and app.browser.conns.get(cid) is conn:
                app.browser.conns.pop(cid, None)
            conn.close()

    def post(self, cid: int, content: str, tools: list):
        app = self.app
        content = app.nocards.say(app.say_truth.strip_fake(content)[0])      # 결정 38 ②(다): 두뇌가 흉내 낸 앱 머리글은 싣지 않는다
        if content and not re.match(r"멈춤 —|완료 —", content):        # 13판: 바로 앞에 한 말과 똑같으면 버린다
            r = app.db.one("SELECT id, role, content FROM messages WHERE conv_id=? AND content<>'' AND content NOT LIKE '[손 작업 결과%' ORDER BY id DESC LIMIT 1", (cid,))
            if r and r["role"] == "assistant" and (re.sub(r"\s+", " ", r["content"]).strip() == re.sub(r"\s+", " ", content).strip() or near_say.key(content) and near_say.key(content) == near_say.key(r["content"])):      # 56판: 인사·말끝만 다른 것도
                app.log("say_same")
                if not tools:
                    return r["id"]
                content = ""
        of = next((r["say_id"] for k, tb in (("task_id", "tasks"), ("hand_id", "hand_actions")) for t in tools if isinstance(t, dict) and t.get(k) for r in [app.db.one(f"SELECT say_id FROM {tb} WHERE id=?", (t[k],))] if r and r["say_id"]), None)      # 일·카드에 딸린 말이면 그것을 시키신 말씀의 답
        of = of or app.say_now(cid)
        mid = app.db.x("INSERT INTO messages(conv_id,role,content,status,created_at,tools,say_id) VALUES(?,?,?,?,?,?,?)",
                       (cid, "assistant", app.redact_text(content or ""), "done", self.now(), app.redact_text(json.dumps(tools, ensure_ascii=False)), of))
        if (content or "").strip() and app.say_truth.none_ran(app, cid, of):
            app.db.x("UPDATE messages SET pc0=1 WHERE id=?", (mid,))
        app.db.x("UPDATE conversations SET updated_at=? WHERE id=?", (self.now(), cid))
        return mid

    # ---------------- 완료·멈춤 ----------------
    @staticmethod
    def _norm_path(p: str) -> str:
        return re.sub(r"\\+", "\\\\", str(p or "").strip().strip("'\"").replace("/", "\\")).rstrip("\\").lower()

    def write_target(self, row):
        """마지막 쓰기·옮기기 카드의 대상(앱이 명령 원문에서 읽음): (폴더, 파일 이름, 전체 경로) 또는 None."""
        args = json.loads(row["args"] or "{}")
        if row["fn"] == "pc_write_file" and isinstance(args, dict):
            full = str(args.get("path") or "").strip()
            return (full.rsplit("\\", 1)[0] if "\\" in full else "", _base(full), full) if full else None
        if row["fn"] != "pc_run" or not isinstance(args, dict):
            return None
        pc = parse_command(str(args.get("command") or ""))
        if pc["verb"] in ("move-item", "copy-item") and pc["paths"] and pc["dest"]:
            src_name = re.split(r"[\\/]", pc["paths"][0].strip("'\"").rstrip("\\/"))[-1]
            dest = pc["dest"].strip("'\"").rstrip("\\/")
            last = re.split(r"[\\/]", dest)[-1]
            if re.search(r"\.[A-Za-z0-9]{1,12}$", last) and last.lower() != src_name.lower() and "." in src_name:
                return (dest.rsplit("\\", 1)[0], last, dest)          # 새 이름으로 옮김
            if last.lower() == src_name.lower():
                return (dest.rsplit("\\", 1)[0], last, dest)
            return (dest, src_name, dest + "\\" + src_name)
        if pc["verb"] in ("new-item", "set-content", "out-file", "add-content") and pc["paths"]:
            full = pc["paths"][0].strip("'\"")
            return (full.rsplit("\\", 1)[0] if "\\" in full else "", _base(full), full)
        return None

    def verify_done(self, t: dict, a: dict):
        """완료 판정은 앱이 한다(REWORK 2차 — 모델이 낸 확인 카드 출력은 쓰기 완료의 근거로 쓰지 않음).
        쓰기·옮기기를 한 일이면: 마지막으로 성공한 쓰기 카드가 **앱이 만든 확인 명령**(-LiteralPath 전·후 비교 / 이름마다
        Test-Path·Get-Item)으로 확인됐을 때만 완료. 옮기기·복사가 아닌 쓰기는 앱이 대상 전체 경로 확인 카드를 띄우고
        ✅ 뒤 확인되면 그때 완료(a["_made_card"]). 대상을 정할 수 없으면(와일드카드 폴더·변수·상대 경로) 완료 판정 불가.
        쓰기가 없는 찾기 일만 확인 카드 출력의 한 줄 정확 일치(expect)로 본다."""
        if t.get("kind") == "cuts":
            return self.app.cuts.verify(t, a)
        log = json.loads(t["log"] or "[]")
        writes = [e for e in log if not e.get("readonly") and not e.get("app")]
        if writes:
            okw = [e for e in writes if e.get("ok")]
            if not okw:
                return False, "쓰기·옮기기가 아직 한 번도 성공하지 않았습니다 — 원래 있던 파일로는 완료가 아닙니다."
            last = max(okw, key=lambda e: e["card"])
            if last.get("verified") is True:
                a["_verified_where"] = "; ".join(last.get("paths") or [])
                a["check_card"] = last["card"]
                return True, ""
            if last.get("verified") == "pending":
                return False, "앱 확인 카드가 아직 끝나지 않았습니다 — 그 카드가 끝나면 앱이 판정합니다."
            if last.get("verified") is False:
                return False, "앱 확인에서 대상이 확인되지 않았습니다 — 다시 하세요."
            wrow = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (last["card"],))
            plan = json.loads(wrow["plan"] or "{}") if wrow else {}
            if plan.get("move_undecidable"):
                return False, "완료 판정 불가: " + plan["move_undecidable"] + " — 파일 이름과 절대 경로를 정해 다시 옮기세요."
            tg = self.write_target(wrow) if wrow else None
            if not tg or WILD_RX.search(tg[2]) or not re.match(r"^[A-Za-z]:\\", tg[2]) or any(q in tg[2] for q in PS_QUOTES):
                return False, "완료 판정 불가: 앱이 쓴 대상의 정확한 경로를 정할 수 없습니다 — 파일 이름과 절대 경로를 정해 다시 하세요."
            hid = self.make_appcheck(t, t["conv_id"], [[tg[2], True]], [tg[2]], last["card"], f"앱 확인 — {tg[1]} 있는지",
                                     auto_done=re.sub(r"\s+", " ", str(a.get("summary") or "맡은 일을 마쳤습니다")).strip()[:160])
            a["_made_card"] = hid
            return False, f"앱이 확인 카드(카드 {hid})를 띄웠습니다 — ✅ 뒤 앱이 판정합니다."
        try:
            cc = int(a.get("check_card"))
        except (TypeError, ValueError):
            return False, "check_card(확인한 카드 번호)가 없습니다."
        row = self.app.db.one("SELECT * FROM hand_actions WHERE id=? AND task_id=?", (cc, t["id"]))
        if not row or row["status"] != "done":
            return False, f"카드 {cc} 가 이 일에서 성공으로 끝난 카드가 아닙니다."
        rj = json.loads(row["result_json"] or "{}")
        outs = [str(it.get("output") or "") for it in (rj.get("items") or [])] or [str(rj.get("clean") or "")]
        exp = str(a.get("expect") or "").strip()
        if len(exp) < 3 or WILD_RX.search(exp):
            return False, "확인할 대상(정확한 전체 이름)이 없습니다."
        for o in outs:
            for ln in _lines(o):
                if ln.lower() == exp.lower() or self._norm_path(ln).endswith("\\" + exp.lower()):
                    a["_verified_where"] = ln if ("\\" in ln or "/" in ln) else ""
                    return True, ""
        return False, f"카드 {cc} 의 실제 출력 한 줄에 「{exp}」 가 정확히 없습니다."

    def stuck_allowed(self, t: dict):
        if t.get("kind") == "cuts":
            return self.app.cuts.stuck_ok(t)
        rule = json.loads(t["rule"] or "{}")
        log = json.loads(t["log"] or "[]")
        fails = [e for e in log if not e.get("ok")]
        if t["nudges"] >= MAX_NUDGES - 1:
            return True, ""
        if len({e["way"] for e in fails}) >= 3:
            return True, ""
        if rule.get("alt"):
            return False, "같은 이유로 2번 실패한 뒤 다른 길을 아직 한 번도 해 보지 않았습니다 — 다른 길로 한 번 하세요."
        return False, "다른 길(찾기·다른 경로·다른 명령)이 아직 남아 있습니다 — 먼저 해 보세요."

    def tried(self, t: dict) -> list:
        """해 본 것(서버 기록 = 실제 카드에서만). 같은 방식은 묶어 「N번」."""
        log = json.loads(t["log"] or "[]")
        groups = []
        for e in log:
            if e.get("ok") and e.get("readonly"):
                continue
            g = next((x for x in groups if x["way"] == e.get("way")), None)
            if g:
                g["n"] += 1
                g["cards"].append(e["card"])
                g["reason"] = e.get("reason") or g["reason"]
                continue
            groups.append({"way": e.get("way"), "cmd": e.get("cmd") or "", "n": 1, "cards": [e["card"]],
                           "reason": e.get("reason") or "", "ok": e.get("ok")})
        out = []
        for g in groups:
            r = g["reason"]
            res = ("찾지 못함" if r.startswith("empty:") else "경로가 없습니다" if r.startswith(("path:", "dest:"))
                   else "취소됨" if r == "canceled" else ("실패" if r else "성공"))
            out.append({"text": f"{self.reading(g['cmd'])}" + (f" {g['n']}번" if g["n"] > 1 else "") + f" — {res}",
                        "cards": g["cards"], "command": g["cmd"]})
        return out

    def reading(self, cmd: str) -> str:
        app = self.app
        pc = parse_command(cmd)
        if pc["verb"] == "get-childitem" and pc["filter"] and re.search(r"(?i)\s-(recurse|r)\b", " " + cmd):
            return f"{(pc['paths'] or ['.'])[0]} 아래 전체에서 {pc['filter']} 찾기"
        try:
            r = self.guard.describe_command(cmd, app.cfg["tools"]["pc_work_dir"], app.hand_env(), None)
        except Exception:  # noqa
            r = None
        return r or cmd[:120]

    def block(self, t: dict, reason: str, row, alt_card=None, model=None, extra_tried=None, app_says=None):
        why, need, blabel, bsay = friendly_block(reason or "", "")
        if model and reason == "stuck":
            last = next((e.get("reason") for e in reversed(json.loads((self.get(t["id"]) or {"log": ""})["log"] or "[]")) if e.get("reason")), "")      # 결정 38 ②(나): 까닭은 앱 기록으로만 — 두뇌가 쓴 까닭은 싣지 않는다
            why, need, blabel, bsay = friendly_block(last, "") if last else (why, need, blabel, bsay)
        if app_says:                                  # 앱이 제 기록으로 쓴 까닭(여러 컷 영상의 「4컷 중 2컷만」 따위)은 그대로 싣는다 — 두뇌가 쓴 model 과 다르다
            why, need = (re.sub(r"\s+", " ", app_says[k]).strip()[:n] for k, n in (("why", 160), ("need", 80)))
            blabel = bsay = app_says["button"][:24]
        n_ = sum(1 for e in json.loads((self.get(t["id"]) or {"log": ""})["log"] or "[]") if str(e.get("reason") or "").startswith("exit:"))
        if why == "명령이 실패했습니다" and n_ > 1:
            why = f"명령이 {n_}번 실패했습니다"
        tried = self.tried(self.get(t["id"]) or t)
        if extra_tried:   # 8판: 앱이 스스로 해 본 것(엔진 켜기 등)도 해 본 것 칸에
            tried = tried + [{"text": str(x)[:200], "cards": [], "command": ""} for x in extra_tried]
        what = t["goal"]
        info = {"what": what, "why": why, "need": need, "tried": tried[-2:] if len(tried) > 2 else tried,
                "tried_all": len(tried), "button": {"label": blabel, "say": bsay}, "reason": reason,
                "card": row["id"] if row is not None else None}
        self.save(t, status="blocked", phase="", blocked=info, finished_at=self.now())
        lines = [f"멈춤 — {what}", f"· 왜: {why}"]
        for i, x in enumerate(info["tried"], 1):
            lines.append(f"· 해 본 것 {i}: {x['text']}" + (f" (카드 {', '.join(str(c) for c in x['cards'])})" if x['cards'] else ""))
        lines.append(f"· 필요한 것: {need}")
        self.post(t["conv_id"], "\n".join(lines), [{"type": "task_block", "task_id": t["id"]}])
        self.app.log("task_blocked", task=t["id"])

    def finish(self, t: dict, a: dict, content: str):
        if t.get("kind") == "cuts":          # 17판: 두뇌의 요약 말고 앱 기록으로만
            return self.app.cuts.close(t, a)
        summary = re.sub(r"\s+", " ", ko_only.field(self.app.say_truth.clean(a.get("summary"))) or "맡은 일을 마쳤습니다").strip()[:160]
        st_ = self.app.say_truth                      # 결정 39 ①: 완료 상자도 앱 기록 숫자가 먼저, 차선우가 한 말은 그 아래
        rec = st_.record(st_.Acts(self.app, t["conv_id"], self.ask_id(t)))
        where = str(a.get("_verified_where") or "").strip()[:300]     # 앱이 실제 출력에서 확인한 경로만(모델 where 안 씀)
        if rec:
            line = "완료 — " + "".join(x + "\n" for x in rec) + (f"결과: {where}\n" if where else "") + f"차선우 말: {summary}"
        else:
            line = f"완료 — {summary}" + (f" · 결과: {where}" if where else "") + f" (카드 {int(a['check_card'])} 앱 확인)"
        self.save(t, status="done", phase="", done_line=line, finished_at=self.now())
        self.post(t["conv_id"], line, [{"type": "task_done", "task_id": t["id"]}])
        self.app.log("task_done", task=t["id"])

    # ---------------- 상태 띠 ----------------
    def public(self, t: dict) -> dict:
        steps = json.loads(t["steps"] or "[]")
        return {"id": t["id"], "conv_id": t["conv_id"], "goal": t["goal"], "steps": steps, "step_idx": t["step_idx"],
                "status": t["status"], "phase": t["phase"], "started_at": t["started_at"],
                "blocked": json.loads(t["blocked"] or "{}"), "done_line": t["done_line"]}

    def alive(self, tid: int) -> bool:
        with self.lock:
            th = self.threads.get(tid)
        return bool(th and th.is_alive())
