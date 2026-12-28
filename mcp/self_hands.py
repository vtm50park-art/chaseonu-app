#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 self_hands — 차선우가 자기 앱을 살펴보기(self_look)와, 고치기(self_fix)·도구 만들기(self_tool)의 설명.

여기서 바로 답하는 것은 읽기(self_look)뿐이다. 고치기·도구 만들기는 사용자 ✅ 카드 뒤에 앱(self_fix.py)이 한다.
비밀 칸(열쇠·비밀번호)과 대화 폴더(data)는 어떤 길로도 보여 주지 않는다. 저장된 열쇠 원문은 앱이 결과에서 한 번 더 가린다.

사용: python self_hands.py --app-dir <앱> --config <config.json> --data-dir <data> [--skip <폴더>]…
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _mcp_base as base  # noqa: E402
sys.path.append(os.path.dirname(HERE))
from key_scan import KEY_RX  # noqa: E402
sys.path.pop()

TOOLS = [
    {"name": "self_look",
     "description": "이 앱(차선우 자신)의 화면 글·코드·설정 보기. guide(설명서) · find(query: 화면 문구) → 파일:줄 · read(file, start) · settings(query) · history",
     "inputSchema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["guide", "find", "read", "settings", "history"]},
         "query": {"type": "string"}, "file": {"type": "string"}, "start": {"type": "integer"}}, "required": ["action"]}},
    {"name": "self_fix",
     "description": "이 앱을 고친다(✅ 뒤 백업·시험·다시 켜기까지). title=쉬운 한 줄. old 는 read 로 본 글 그대로, 새 파일은 file·content. settings={칸: 값}. action=undo 는 되돌리기, action=update 는 깃허브의 새 판 받아 깔기(title 없이)",
     "inputSchema": {"type": "object", "properties": {
         "title": {"type": "string"},
         "changes": {"type": "array", "items": {"type": "object", "properties": {
             "file": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}, "content": {"type": "string"}, "all": {"type": "boolean"}}}},
         "settings": {"type": "object"}, "action": {"type": "string", "enum": ["fix", "undo", "update"]}, "number": {"type": "integer"}}}},
    {"name": "self_tool",
     "description": "새 도구를 만들어 붙인다(✅). name 은 영어, code=파이썬 def run(args) → 글이나 dict",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string"}, "description": {"type": "string"}, "params": {"type": "object"}, "code": {"type": "string"},
         "try_args": {"type": "object"}, "needs_card": {"type": "boolean"}, "action": {"type": "string", "enum": ["add", "remove"]}}, "required": ["name"]}},
]
TEXT = (".py", ".js", ".css", ".html", ".json", ".ps1", ".md", ".svg", ".txt")
FIRST = {".html": 0, ".js": 1, ".css": 2, ".py": 3, ".json": 4, ".ps1": 5, ".svg": 6, ".txt": 7, ".md": 8}
SECRET_RX = re.compile(r"(?i)secret|token|passw|(^|[._])(api_?)?keys?($|[._])|열쇠|비밀번호|credential|cookie(?!_secure)")
LINE_MAX, ROOM = 300, 3500
GUIDE = "앱설명서.md"
CHROME_RX = re.compile(r"(?i)크롬|브라우저|browser|chrome|보기\s*전용|누르기|눌러|클릭|마우스")
HIDE = "●●●● (비밀 칸)"


def veil(t: str) -> str:
    """두뇌에게 가는 글의 열쇠 꼴을 끝 4자만 남기고 가린다(저장된 열쇠 원문은 앱이 한 번 더)."""
    return KEY_RX.sub(lambda m: "••••" + m.group(0)[-4:], t)


def secret_key(key: str) -> bool:
    return bool(SECRET_RX.search(key))


def flat(o, pre="", out=None) -> dict:
    """설정을 점으로 이은 칸으로. 앱이 속으로 쓰는 _ 칸은 뺀다."""
    out = {} if out is None else out
    for k, v in o.items():
        if str(k).startswith("_"):
            continue
        if isinstance(v, dict) and v:
            flat(v, pre + str(k) + ".", out)
        else:
            out[pre + str(k)] = v
    return out


def mask(key, v):
    """비밀 칸은 있는지 없는지만."""
    if secret_key(key):
        return HIDE if v else "(비어 있음)"
    if isinstance(v, list) and any(isinstance(x, dict) for x in v):
        return f"(목록 {len(v)}개)"
    return v


def load_cfg(app_dir, config) -> dict:
    """기본값까지 합친 지금 설정 — server.py 가 읽는 것과 같은 함수로."""
    sys.path.insert(0, app_dir)
    try:
        import server
        return server.load_config(config)
    finally:
        sys.path.remove(app_dir)


def crop(line: str, at: int = 0) -> str:
    if len(line) <= LINE_MAX:
        return line
    a = max(0, at - 100)
    return ("…" if a else "") + line[a:a + LINE_MAX] + ("…" if a + LINE_MAX < len(line) else "")


def make_handlers(a):
    sys.path.insert(0, a.app_dir)
    import self_restart as sr
    sys.path.remove(a.app_dir)

    def files():
        fs = [f for f in sr.app_files(a.app_dir, a.config, a.skip) if f.lower().endswith(TEXT)]
        return sorted(fs, key=lambda f: (FIRST.get(os.path.splitext(f)[1].lower(), 9), f))

    def text(rel):
        with open(os.path.join(a.app_dir, *rel.split("/")), "rb") as f:
            return f.read().decode("utf-8-sig").replace("\r\n", "\n")

    def pick(name):
        """app.js 처럼 이름만 적어도 찾는다."""
        n = str(name or "").strip().strip("\"'").replace("\\", "/")
        full = os.path.normpath(n if os.path.isabs(n) else os.path.join(a.app_dir, n))
        fs = files()
        low = {f.lower(): f for f in fs}
        try:
            rel = os.path.relpath(full, a.app_dir).replace(os.sep, "/").lower()
        except ValueError:
            rel = ""
        if rel in low:
            return low[rel]
        same = [f for f in fs if f.lower().rsplit("/", 1)[-1] == n.lower().rsplit("/", 1)[-1]]
        if len(same) == 1:
            return same[0]
        raise base.ToolError("그런 앱 파일이 없습니다." + (" 이 중 하나로 적어 주세요: " + ", ".join(same) if same else " 먼저 find 로 자리를 찾아 주세요."), "파일 없음")

    def find(args):
        q = re.sub(r"\s+", " ", str(args.get("query") or "")).strip().strip("「」\"'“”")
        if not q:
            raise base.ToolError("query 에 화면에 보이는 문구나 낱말을 적어 주세요.", "찾을 말 없음")
        words = [w.lower() for w in re.split(r"[\s·.,!?()\[\]「」:]+", q) if len(w) >= 2] or [q.lower()]
        exact, near = [], []
        for f in files():
            try:
                lines = text(f).split("\n")
            except (OSError, UnicodeDecodeError):
                continue
            for i, ln in enumerate(lines):
                low = re.sub(r"\s+", " ", ln).lower()
                if q.lower() in low:
                    exact.append((f, i, lines, max(0, ln.lower().find(q.lower()))))
                elif not exact:
                    n = sum(w in low for w in words)
                    if n and n * 2 >= len(words):
                        near.append((-n, len(near), (f, i, lines, max(0, ln.lower().find(next(w for w in words if w in low))))))
        hits = exact or [x[2] for x in sorted(near, key=lambda x: x[:2])]
        if not hits:
            raise base.ToolError(f"「{q}」 는 앱 파일에 없습니다. 더 짧은 낱말로 다시 찾아 주세요.", "찾지 못함")
        out, used = [], 0
        for f, i, lines, at in hits[:12]:
            near_ = [f"{j + 1}| {crop(lines[j], at if j == i else 0) if j == i else lines[j][:120]}" for j in range(max(0, i - 2), min(len(lines), i + 3))]
            b = f"{f}:{i + 1}\n" + "\n".join(near_)
            if out and used + len(b) > ROOM:
                break
            out.append(b)
            used += len(b)
        head = f"「{q}」 " + (f"{len(exact)}곳" if exact else f"그대로는 없음 — 비슷한 곳 {len(hits)}곳") + (f"(앞 {len(out)}곳만)" if len(hits) > len(out) else "")
        return head + "\n\n" + "\n\n".join(out), f"{len(hits)}곳 찾음"

    def read(args):
        f = pick(args.get("file"))
        try:
            lines = text(f).split("\n")
        except UnicodeDecodeError:
            raise base.ToolError("글로 된 파일이 아닙니다.", "글 파일 아님")
        a0 = max(1, int(args.get("start") or 1))
        n = min(120, max(1, int(args.get("lines") or 60)))
        if a0 > len(lines):
            raise base.ToolError(f"{f} 는 {len(lines)}줄까지입니다.", "줄 번호가 큼")
        out, used, i = [], 0, a0
        while i <= len(lines) and i < a0 + n:
            row = f"{i}| {lines[i - 1]}"
            if out and used + len(row) > ROOM:
                break
            out.append(row[:ROOM] + ("…(줄이 길어 뒤를 뺌)" if len(row) > ROOM else ""))
            used += len(row)
            i += 1
        more = f"\n(이어서 보려면 start={i})" if i <= len(lines) else ""
        return f"{f} {a0}~{i - 1}줄 (모두 {len(lines)}줄). 앞의 「번호| 」 는 old 에 넣지 않는다.\n" + "\n".join(out) + more, f"{f} {a0}~{i - 1}줄"

    def guide(args):
        """앱설명서.md 를 제목 단위로 쪽 나눠. start = 몇 쪽."""
        try:
            t = text(GUIDE)
        except OSError:
            raise base.ToolError("설명서 파일이 없습니다. find 로 찾아 주세요.", "설명서 없음")
        pages = [""]
        for sec in re.split(r"\n(?=##+ )", t):
            if pages[-1] and len(pages[-1]) + len(sec) > ROOM:
                pages.append("")
            pages[-1] += ("\n" if pages[-1] else "") + sec
        n = min(len(pages), max(1, int(args.get("start") or 1)))
        return f"앱 설명서 {n}쪽 (모두 {len(pages)}쪽" + (f", 다음은 guide start={n + 1}" if n < len(pages) else "") + ")\n" + pages[n - 1], f"설명서 {n}쪽"

    def settings(args):
        q = str(args.get("query") or "").strip().lower()
        rows = flat(load_cfg(a.app_dir, a.config))
        keys = [k for k in rows if not q or all(w in (k + " " + str(mask(k, rows[k]))).lower() for w in q.split())]
        if not keys and CHROME_RX.search(q):      # 「크롬 누르기」 처럼 한국어로 찾아도 크롬 칸이 나오게
            keys = [k for k in rows if "browser" in k]
        out, used = [], 0
        for k in keys:
            s = f"{k} = {json.dumps(mask(k, rows[k]), ensure_ascii=False)}"[:200]
            if used + len(s) > ROOM:
                break
            out.append(s)
            used += len(s) + 1
        if not out:
            raise base.ToolError("그런 설정 칸이 없습니다. query 를 비우거나 짧은 영어 낱말로 찾아 주세요.", "칸 없음")
        return (f"설정 칸 {len(keys)}개" + (f" 중 앞 {len(out)}개(query 로 좁혀 주세요)" if len(out) < len(keys) else "") +
                " · 바꾸려면 self_fix settings\n" + "\n".join(out)), f"설정 {len(out)}칸"

    def hist(_args):
        import time
        ko = {"applied": "적용됨", "undone": "되돌림", "rolled_back": "안 켜져 저절로 되돌아옴"}
        if _args.get("start"):
            e = next((x for x in sr.history(a.data_dir) if x.get("n") == int(_args["start"]) and x.get("kind") == "fix"), None)
            if not e:
                raise base.ToolError("그 번호의 고침이 없습니다.", "번호 없음")
            t = [f"[{c['file']}]" + (" 가린 글(••••)이 있어 그대로 되돌려 쓸 수 없음. 열쇠는 본부장님이 설정 화면에서 넣으신다" if c.get("masked") or "••••" in str(c) else "") + f"\n전: {c.get('old', '(없던 파일)')}\n후: {c.get('new', c.get('content', ''))}" for c in e.get("changes") or []] + \
                [f"[설정 {k}] 전: {v.get('old') if v.get('had') else '(처음 값)'}" for k, v in (e.get("settings") or {}).items()]
            return (f"{e['n']}번 {e.get('title')}\n" + ("\n".join(t) or "바뀐 글이 커서 적어 두지 않았습니다."))[:ROOM], f"{e['n']}번 고침"
        rows = [f"{e['n']}번 · {time.strftime('%m/%d %H:%M', time.localtime(e.get('at') or 0))} · {e.get('title')} · {ko.get(e.get('status'), e.get('status'))}" + (f" · 자기 시험 {e['test']['passed']}가지 통과" if e.get("test") else "")
                for e in reversed(sr.history(a.data_dir)) if e.get("kind") == "fix"][:20]
        return ("고친 기록(그때의 전·후 글은 history start=번호)\n" + "\n".join(rows)) if rows else "아직 고친 적이 없습니다.", f"고친 기록 {len(rows)}개"

    def self_look(args, ctx):
        act = {"guide": guide, "find": find, "read": read, "settings": settings, "history": hist}.get(str(args.get("action") or "find"))
        if act is None:
            raise base.ToolError("action 은 guide · find · read · settings · history 중 하나입니다.", "모르는 할 일")
        try:
            t, s = act(args)
        except base.ToolError as e:
            raise base.ToolError(veil(str(e)), veil(e.summary))
        return {"text": veil(t), "structured": {"summary": veil(s)}}

    def card_only(args, ctx):
        raise base.ToolError("고치기는 ✅ 카드 뒤에 앱이 합니다.", "카드로만")

    return {"self_look": self_look, "self_fix": card_only, "self_tool": card_only}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-dir", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--skip", action="append", default=[])
    a = ap.parse_args()
    base.serve_threaded("chaseonu-self-hands", "1.0", TOOLS, make_handlers(a))


if __name__ == "__main__":
    main()
