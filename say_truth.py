# -*- coding: utf-8 -*-
"""22판(결정 38 ② · 39 ① · 40 ①) 차선우의 답 위에 앱 기록을 붙인다 — 말을 읽고 참·거짓을 판정하지 않고, 돌린 명령이 보기인지 바꾸기인지도 가르지 않는다.

- 「PC 에서 돌린 명령: N건(무엇)」(모델 받기는 「받은 파일: N개」), 목록을 봤으면 「실제 목록: N개 …」. 숫자와 이름은 모두 앱이 적은 손 작업 기록에서만 온다.
- 앱 머리글(「[손 작업 결과 — …」)이나 이 기록 줄을 두뇌가 흉내 내 쓴 것은 지운다.
차선우가 한 말은 고치지도 지우지도 않는다. 내용(성인 표현 등)은 보지 않는다.
"""
from __future__ import annotations

import json
import re

# ---------------------------------------------------------------- 흉내 지우기
_FAKE = re.compile(r"\**\[\s*(?:손\s*작업\s*결과|도구\s*결과|끝까지\s*하기\s*[—-]|앱\s*안내)")
_END = re.compile(r"\[\s*(?:손\s*작업\s*결과|도구\s*결과)\s*끝\s*\]\**")
_OURS = re.compile(r"(?m)^[ \t>*_-]*(?:PC\s*에서\s*(?:실제로\s*한\s*일|돌린\s*명령)\s*:[^\n]*|받은\s*파일\s*:\s*\**\d+\s*개\**(?:\s*·\s*(?:받는 중|시작 전|못 받은 것|이미 있는 것)\s*\d+개)*[ \t]*$|(?:실제|그때\s*본)\s*목록[^\n:]{0,120}:\s*\**(?:파일\s*)?\d+\s*개[^\n]*)\n*")


def strip_fake(text: str) -> tuple:
    """(앱 머리글 흉내를 지운 글, 지웠나). 끝 표시가 없으면 다음 빈 줄까지 지운다."""
    out, cut = str(text or ""), False
    while True:
        m = _FAKE.search(out)
        if not m:
            break
        e = _END.search(out, m.end())
        blank = out.find("\n\n", m.end())
        stop = e.end() if e else blank if blank >= 0 else len(out)
        out, cut = (out[:m.start()].rstrip() + "\n\n" + out[stop:].lstrip()).strip(), True
    out2 = _END.sub("", out)
    return out2.strip() if cut or out2 != out else str(text or ""), cut or out2 != out


# ---------------------------------------------------------------- 돌린 명령의 이름(결정 40 길 1: 보기·바꾸기를 가르지 않고, 앱이 돌린 것을 그대로 옮긴다)
_KO = {w: ko for ko, ws in (
    ("목록 보기", "get-childitem gci dir ls"), ("글 읽기", "get-content gc cat type"), ("있는지 보기", "test-path"), ("파일 옮기기", "move-item mv move mi"),
    ("파일 복사", "copy-item cp copy cpi"), ("지우기", "remove-item rm del ri erase rd rmdir"), ("이름 바꾸기", "rename-item ren rni"), ("폴더 만들기", "mkdir md"),
    ("새로 만들기", "new-item ni"), ("파일에 쓰기", "set-content add-content out-file sc ac"), ("압축", "compress-archive"), ("압축 풀기", "expand-archive"),
    ("프로그램 열기", "start-process saps start"), ("인터넷 주소 부르기", "invoke-webrequest invoke-restmethod iwr irm curl wget"), ("파이썬 돌리기", "python python3 py")) for w in ws.split()}
_PLAIN_PIPE = re.compile(r"(?i)\s*(?:(?:select-object|select|sort-object|sort|format-table|ft|format-list|fl)(?:\s+-?[\w,]+)*|out-string)\s*")
SHOW_CMDS = 8


def name_of(cmd: str) -> str:
    """명령 하나의 이름. 첫 낱말을 그대로 옮기고, 뒤에 다른 것이 더 붙은 명령이면 「 등」. 첫 낱말이 이름이 아니면 「그 밖의 명령」."""
    c = str(cmd or "").strip()
    if c[:1] in "\"'":                             # 따옴표로 시작하면 명령이 아니라 글이다
        return "그 밖의 명령"
    q = re.match(r"&?\s*(?:\"([^\"]+)\"|'([^']+)')", c)
    w = next((x for x in q.groups() if x), "") if q and c[0] == "&" else (re.match(r"[^\s;|&<>(){}]+", c) or [""])[0]
    base = re.split(r"[\\/]", w)[-1]
    if not re.fullmatch(r"[\w가-힣][\w가-힣. -]{0,40}", base) or "=" in c[:len(w) + 2]:
        return "그 밖의 명령"
    key = re.sub(r"\.(?:exe|cmd|bat|ps1)$", "", base.lower())
    ko = _KO.get(key, base) if key == base.lower() or key in ("curl", "wget", "python", "python3", "py") else base
    dry = " (-WhatIf 흉내만)" if re.search(r"(?i)\s-whatif\b(?!\s*:\s*\$false)", c) else ""
    bare = re.sub(r"\"[^\"$`]*\"|'[^']*'", " Q ", c.lstrip("& "))
    first, *rest = bare.split("|")
    more = re.search(r"[;&\n{}()<>`]|\$\(", first) or any(not _PLAIN_PIPE.fullmatch(x) for x in rest)
    return ko + (" 등" if more else dry)


# ---------------------------------------------------------------- 손 작업 기록
_HANDS = {"pc_run", "pc_write_file", "comfy_setup"}
_MINE = {"batch", "checked", "appcheck"}


class Acts:
    """한 말씀 뒤 이 대화에서 실제로 돈 손 작업."""

    def __init__(self, app, cid, uid):
        self.app = app
        u = app.db.one("SELECT id, content, created_at FROM messages WHERE id=?", (uid,)) if uid else None
        # 그 말씀 번호가 적힌 것만. 번호를 적기 전(21판까지)의 줄은 시각으로
        self.all = app.db.q("SELECT id, kind, fn, args, status, result, result_json FROM hand_actions WHERE say_id=? OR say_id IS NULL AND conv_id=? AND created_at>=? ORDER BY id", (uid, cid, u["created_at"])) if u else []
        self.rows = [r for r in self.all if r["fn"] in _HANDS or r["kind"] in _MINE]      # 그림·영상·편집처럼 앱의 다른 도구가 한 일은 명령으로 세지 않는다
        self.ran = self.bad = self.off = self.running = self.waiting = self.own = self.files = self.getting = self.get_wait = self.get_bad = self.have = 0
        self.gets = False                # 앱의 모델 받기 카드가 있었나
        self.what: dict = {}             # 돌린 명령의 이름 → 몇 번(차례대로)
        self.runs: list = []             # [(명령, 출력)] — 된 것만, 차례대로
        for r in self.rows:
            self._count(r)
        br = getattr(app, "browser", None)                    # 결정 44: 크롬 손이 받은 것도 같은 줄에 — 카드의 「받았습니다 / 못 받았습니다」 와 어긋나지 않게
        self.web = br.files_of(uid) if br is not None and uid else (0, 0)
        self.files, self.get_bad, self.gets = self.files + self.web[0], self.get_bad + self.web[1], self.gets or any(self.web)

    @staticmethod
    def _json(x, empty):
        try:
            return json.loads(x or "") or empty
        except ValueError:
            return empty

    def _count(self, r):
        st, rj, a = r["status"], self._json(r["result_json"], {}), self._json(r["args"], {})
        if r["fn"] == "comfy_setup" and str((a if isinstance(a, dict) else {}).get("action") or "").startswith("download_"):
            self.gets = True
            dl = rj.get("dl") or {}
            items = [i for i in dl.get("items") or [] if isinstance(i, dict)]
            many = re.search(r"영상 모델 (\d+)개", str(dl.get("kind") or ""))      # 영상 모델은 묶음으로 받는다(파일 수는 받기 도구가 적은 것)
            got = sum(i.get("state") in ("ok", "unsure") for i in items) if items else int(many.group(1)) if many and st == "done" else int(st == "done")      # unsure = 받기는 끝났고 확인만 안 됨
            have = sum(i.get("state") == "fail" and i.get("why") == "이미 있음" for i in items) if items else int(st == "failed" and bool(re.search(r"이미 받아 (?:둔|두)|이미 있", str(r["result"] or ""))))
            self.have += have
            self.files += got
            nc = getattr(self.app, "nocards", None)          # 확인 카드를 켜 두셨으면 누르시기 전에는 시작 전. 꺼져 있으면(기본) 답이 끝나자마자 받는다
            wait = st == "pending" and nc is not None and not nc.off
            self.get_wait += wait
            self.getting += st == "running" or st == "pending" and not wait
            self.get_bad += (sum(i.get("state") in ("fail", "stop") for i in items) if items else int(st in ("failed", "stopped", "canceled"))) - have
            return
        items = rj.get("items")
        if isinstance(items, list) and items:                # 한 카드에 묶어 돌린 명령들 — 명령마다 센다
            for i in (x for x in items if isinstance(x, dict)):
                cmd, ok = str(i.get("command") or ""), bool(i.get("ok"))
                self._one(r if i.get("role") in (None, "main") else dict(r, kind="appcheck"), "done" if ok else "failed", cmd, str(i.get("output") or "") + ("\n…(뒷부분 생략)" if i.get("truncated") else ""))
            return
        cmd = str(a.get("command") or "") if isinstance(a, dict) else ""
        cut = rj.get("truncated") or "…(뒷부분 생략)" in str(r["result"] or "")
        self._one(r, st, cmd, str(rj.get("clean") or "") + ("\n…(뒷부분 생략)" if cut else ""))

    def _one(self, r, st, cmd, out):
        if st == "done":
            self.runs.append((cmd, out))
        if r["kind"] == "continue":
            return
        if r["kind"] == "appcheck":
            self.own += st in ("done", "failed", "stopped")
            return
        self.waiting += st == "pending"
        self.off += st == "canceled" and not str(r["result"] or "").startswith("방금 한 것과 똑같아")
        if st in ("done", "failed", "stopped", "running"):
            self.ran += 1
            self.bad += st in ("failed", "stopped")
            self.running += st == "running"
            n = {"pc_write_file": "파일에 쓰기", "comfy_setup": "그림 엔진 손보기"}.get(r["fn"]) or name_of(cmd)
            self.what[n] = self.what.get(n, 0) + 1

    def line(self) -> str:
        """「PC 에서 돌린 명령: N건(무엇) …」 · 「받은 파일: N개 …」 — 무엇을 바꿨는지 앱이 판단하지 않는다."""
        tail = lambda *x: "".join(f" · {w} {n}{u}" for w, n, u in x if n)      # noqa: E731
        names = [w + (f" {n}번" if n > 1 else "") for w, n in self.what.items()]
        what = "(" + " · ".join(names[:SHOW_CMDS]) + (f" 외 {len(names) - SHOW_CMDS}가지" if len(names) > SHOW_CMDS else "") + ")" if names else ""
        among = [f"{n}건 {w}" for n, w in ((self.bad, "안 됨"), (self.running, "도는 중")) if n]
        pc = f"PC 에서 돌린 명령: {self.ran}건{what}" + (" — 그중 " + " · ".join(among) if among else "") + tail(("시작 전", self.waiting, "건"), ("돌리지 않은 것", self.off, "건"), ("앱이 따로 확인한 것", self.own, "건"))
        get = f"받은 파일: {self.files}개" + tail(("받는 중", self.getting, "개"), ("시작 전", self.get_wait, "개"), ("못 받은 것", self.get_bad, "개"), ("이미 있는 것", self.have, "개"))
        if self.gets:
            return get + ("\n\n" + pc if self.ran + self.waiting + self.off + self.own else "")
        return pc


# ---------------------------------------------------------------- 실제 목록
_LIST = re.compile(r"(?i)^\s*(?:get-childitem|gci|dir|ls)(?![\w-])")
_PS_DIR = re.compile(r"^d[a-zA-Z-]{4,5}\s+\d{2,4}[-./]\s?\d{1,2}[-./]\s?\d{1,4}\.?\s+(?:오전|오후|AM|PM)?\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:AM|PM))?\s+(\S.*)$")      # 폴더 줄에는 크기가 없다 — 「2024 사진」 의 2024 는 이름이다
_PS_ROW = re.compile(r"^([dl-][a-zA-Z-]{4,5})\s+\d{2,4}[-./]\s?\d{1,2}[-./]\s?\d{1,4}\.?\s+(?:오전|오후|AM|PM)?\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:AM|PM))?\s+(?:(\d+)\s+)?(\S.*)$")
_LS_ROW = re.compile(r"^([dl-])[rwxsStT-]{9}[.+@]?\s+\d+\s+\S+\s+\S+\s+\d+\s+\S+\s+\S+\s+[\d:]+\s(.+)$")
_TOP = re.compile(r"^\s*(?:디렉터리|Directory)\s*:|^\s*Mode\s+LastWriteTime|^\s*-{3,}[\s-]*$|^\s*(?:total|합계)\s+\d+\s*$")


SHOW = 5


def listing(cmd: str, out: str):
    """목록 명령의 출력 → (파일 이름들, 폴더 이름들, 둘을 가를 수 있나). 하나라도 모르는 꼴이 섞였거나 끝까지 온 것이 아니면 None."""
    if not _LIST.match(cmd) or re.search(r"[;&\n<>{}`]|\$\(|(?i:\b(?:env|hk\w\w|cert|function|variable|alias|registry):)", cmd) or "…(뒷부분 생략)" in out or len(out) >= 7800:
        return None
    pipe = cmd.split("|", 1)[1] if "|" in cmd else ""
    if pipe and not re.fullmatch(r"(?i)\s*(?:select-object|select)\s+(?:-expandproperty\s+)?(?:name|fullname)\s*", pipe) and not re.fullmatch(r"(?i)\s*(?:(?:sort-object|sort)(?:\s+-?(?:property|name|length|lastwritetime|descending))*|out-string|(?:format-table|ft)(?:\s+-(?:autosize|wrap|auto))*)\s*", pipe):
        return None
    files, dirs, plain = [], [], []
    for ln in out.splitlines():
        if not ln.strip() or _TOP.match(ln) or ln.strip() == "(출력 없음)" or re.fullmatch(r"\s*Name\s*", ln):
            continue
        d, m, l_ = _PS_DIR.match(ln.strip()), _PS_ROW.match(ln.strip()), _LS_ROW.match(ln.strip())
        if re.search(r"찾을 수 없|거부되었|거부됨|CategoryInfo|FullyQualifiedErrorId|cannot access|No such file|Permission denied", ln):
            return None
        if d:
            dirs.append(d.group(1).strip())
        elif m:
            (dirs if m.group(1)[0] == "d" else files).append(m.group(3).strip())
        elif l_:
            (dirs if l_.group(1) == "d" else files).append(l_.group(2).strip())
        else:
            plain.append(ln.strip())
    dirs, plain = [x for x in dirs if x not in (".", "..")], [x for x in plain if x not in (".", "..")]
    if plain:
        if files or dirs or any(x.endswith(":") for x in plain):
            return None
        for x in plain:                          # 이름만 나온 목록: 점이 없으면 파일인지 폴더인지 모른다 — 모두 몇 개인지만 말한다
            b = re.split(r"[\\/]", x)[-1]
            (files if re.search(r"\.[A-Za-z0-9]{1,12}$", b) else dirs).append(b)
    return files, dirs, not plain


_PICK = re.compile(r"(?i)-(filter|include|exclude|first|last|file|directory|ad|af)\b|[*?]")      # 골라 본 목록 — 전체라고 말하지 않는다

def lists(acts) -> list:
    """본 목록마다 한 줄(서로 다른 곳 가운데 마지막 둘까지)."""
    seen: dict = {}
    for i, (cmd, out) in enumerate(acts.runs):
        got = listing(cmd, out)
        if got is not None:
            key = re.sub(r"\s+", " ", cmd).strip().lower()
            seen.pop(key, None)
            seen[key] = (i, cmd, got)
    last = list(seen.values())[-2:]
    lines = []
    for i, cmd, (files, dirs, sure) in last:
        n, names = len(files) + len(dirs), files + dirs
        later = sum(not _LIST.match(c) or listing(c, o) is None for c, o in acts.runs[i + 1:])      # 목록을 본 뒤 돌린 것 — 그 사이 달라졌을 수 있다(무엇을 바꿨는지는 가르지 않는다)
        tag = [x for x in (_where(cmd) if len(last) > 1 else "", "골라 본 것" if _PICK.search(cmd) else "", "하위 폴더까지" if re.search(r"(?i)\s-(?:recurse|r|s)\b", cmd) else "") if x]
        count = f"파일 {len(files)}개 · 폴더 {len(dirs)}개" if sure and dirs else f"{n}개"
        lines.append(("그때 본 목록" if later else "실제 목록") + (f"({' · '.join(tag)})" if tag else "") + f": {count}" + (" " + " · ".join(names[:SHOW]) if names else "") + (f" 외 {n - SHOW}개" if n > SHOW else "") + (f" (그 뒤 명령 {later}건을 더 돌려 지금과 다를 수 있음)" if later else ""))
    return lines


def _where(cmd: str) -> str:
    """목록 명령이 본 곳의 끝 두 칸(어느 폴더인지 가르기)."""
    m = re.search(r"\"([^\"]+)\"|'([^']+)'|(?<=\s)((?:[A-Za-z]:|[~/.$])[^\s|]*)", cmd)
    return "\\".join([x for x in re.split(r"[\\/]", next(x for x in m.groups() if x)) if x][-2:])[:40] if m else "지금 폴더"


def record(acts) -> list:
    """이 답에 붙일 앱 기록 줄들. 돌린 것도 세워 둔 것도 없으면 빈 목록(그때는 화면이 「PC 에서 돌린 명령: 0건」 을 작은 글씨로 적는다 — messages.pc0)."""
    if not any(r["kind"] != "appcheck" for r in acts.rows) and not any(acts.web):
        return []
    return acts.line().split("\n\n") + lists(acts)


MINE = re.compile(r"(?m)^[ \t(\[]*앞에서 (?:「[^\n]*」 제안함[.)\]]*|제안함:)[ \t]*(?:\n|$)")      # 50판: 앱이 두뇌에게 앞 제안을 줄여 보인 한 줄 — 흉내 내면 지운다


def clean(text: str) -> str:
    """흉내 낸 앱 머리글과 기록 줄을 지운 차선우의 말."""
    t = MINE.sub("", strip_fake(text)[0])
    t2 = _OURS.sub("", t)
    return t2.strip() if t2 != t else t


_LINE = re.compile(r"(?:PC 에서 돌린 명령|받은 파일): \d")
_STALE = re.compile(r"\d+건 도는 중| · (?:시작 전 \d+[건개]|받는 중 \d+개)")


def refresh(app, cid):
    """손 작업이 끝나거나 닫힐 때마다: 하는 중에 적어 둔 「도는 중 1건」 「시작 전 1건」 「받는 중 1개」 를 끝난 숫자로 고쳐 적는다. 그 뒤에 다른 말씀을 하셨어도 앞 답까지 고친다."""
    for m in app.db.q("SELECT id, content, created_at, say_id FROM messages WHERE conv_id=? AND role='assistant' AND (content LIKE '%도는 중%' OR content LIKE '%시작 전%' OR content LIKE '%받는 중%') ORDER BY id DESC LIMIT 50", (cid,)):
        head = "완료 — " if str(m["content"]).startswith("완료 — ") else ""
        gap = "\n" if head else "\n\n"
        parts = str(m["content"])[len(head):].split(gap)
        n = 0
        while n < len(parts) and _LINE.match(parts[n]):
            n += 1
        if not n or not _STALE.search("\n".join(parts[:n])):
            continue
        u = m["say_id"] or app.db.one("SELECT MAX(id) i FROM messages WHERE conv_id=? AND role='user' AND id<?", (cid, m["id"]))["i"]
        acts = Acts(app, cid, u)
        app.db.x("UPDATE messages SET content=? WHERE id=?", (head + gap.join(acts.line().split("\n\n") + parts[n:]), m["id"]))


def none_ran(app, cid, uid) -> bool:
    """이 말씀 뒤로 앱이 PC 에서 돌린 것도 세워 둔 것도 없는가 — 화면이 「PC 에서 돌린 명령: 0건」 을 적는다. 말씀이 PC 일인지는 가르지 않는다."""
    a = Acts(app, cid, uid) if uid else None
    return bool(a) and not a.all and not any(a.web)


# 56판: 앱이 그림을 재 보니 전신이 아니거나 재지 못했는데 「발끝까지 나왔습니다」 라고 한 문장. 여기서만 두뇌의 말을 뺀다
_WHOLE = re.compile(r"전신|온\s*몸|풀\s*샷|풀\s*바디|발끝|발까지|다리까지|신발까지|머리부터|몸\s*전체")
_WHOLE_DONE = re.compile(r"나왔|나옵|나와\s*있|나온\s*(?:그림|사진|것|거)|보입|보여요|보이(?:네|시|실|죠|는\s*(?:그림|사진))|들어왔|들어갔|들어가\s*있|들어와\s*있|들어간|담았|담겼|담긴|그렸|그려\s*(?:드렸|냈|봤|놨|왔)|그린\s*(?:그림|것|거)|완성|맞췄|맞춰\s*(?:드렸|그)|잡았|잡혔|뽑았|만들었|만들어\s*드렸|됐|되었|성공|(?:그림|사진|모습|전신|샷)(?:입니다|이에요|예요)")
_WHOLE_NOT = re.compile(r"않|못|(?<![가-힣])안\s|잘렸|잘려|덜\s|모자라|부족|아닙|아니")


_WHOLE_SEEN = re.compile(r"발끝|발까지|다리까지|신발까지|머리부터|(?:전신|온\s*몸|몸\s*전체)\S*\s*(?:모두|전부|다|완전히|제대로)\s")
_SEEN = re.compile(r"나왔|나옵|나와\s*있|보입|보여요|보이(?:네|시|실|죠)|들어왔|들어갔|들어가\s*있|들어와\s*있|담겼")


def whole(text: str, line: str, always=True) -> str:
    """잰 결과 한 줄(line)을 답 맨 앞에 두고, 그와 어긋나는 문장을 뺀다. always 가 아니면(재지 못한 때) 「발끝까지 다 보입니다」 처럼 본 듯이 한 말만 빼고, 뺀 것이 있을 때만 붙인다."""
    parts = re.split(r"(?<=[.!?…])(?=\s)|(?<=\n)", str(text or ""))
    what, done = (_WHOLE, _WHOLE_DONE) if always else (_WHOLE_SEEN, _SEEN)      # 「발끝까지 나오게 잡았습니다」 는 어떻게 그렸는지의 설명이라 재지 못한 때에는 둔다
    keep = [p for p in parts if not (what.search(p) and done.search(p) and not _WHOLE_NOT.search(p))]
    if len(keep) == len(parts) and not always:
        return text
    return (line + "\n\n" + re.sub(r"\n{3,}", "\n\n", "".join(keep)).strip()).strip() or "그림 나왔습니다."


def check(app, cid, uid, text) -> str:
    """차선우의 답 하나 → 맨 위에 앱 기록을 붙인 답(돌린 것이 없으면 흉내만 지운 그대로)."""
    t = clean(text)
    if not str(text or "").strip():
        return t
    return "\n\n".join(record(Acts(app, cid, uid)) + ([t] if t.strip() else []))
