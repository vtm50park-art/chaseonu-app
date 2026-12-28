# -*- coding: utf-8 -*-
"""새 판 깔기 — 「새 판 깔아」 한마디로 저장소의 main 을 받아 이 앱에 합친다(self_fix action=update).

- 바뀌는 것은 앱 코드뿐이다. 대화·기억·만든 도구·그림·로그인(data 폴더)과 config.json 은 읽지도 바꾸지도 않는다.
- 파일마다 셋을 견준다: 바탕(지난번에 깐 판) · 지금 앱 · 새 판. 사용자가 고친 줄은 남기고 새 판이 바꾼 줄만 넣는다. 같은 줄을 둘 다 바꿨으면 깔지 않고 여쭌다.
- 새 판에 없는 파일은 지우지 않는다.
- 아이를 지키는 줄이 빠지거나 바뀐 판은 깔지 않는다. 이 확인은 새 판의 것이 아니라 지금 돌고 있는 이 파일이 한다.
"""
from __future__ import annotations

import ast
import difflib
import io
import json
import os
import re
import shutil
import stat
import urllib.request
import zipfile
import zlib
from http.client import HTTPException

REPO, BRANCH = "vtm50park-art/chaseonu-app", "main"
REPO_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9_.-]{1,100}")
MAX_ZIP, MAX_ALL, MAX_ONE, MAX_FILES = 60 * 1024 ** 2, 200 * 1024 ** 2, 30 * 1024 ** 2, 4000
NOT_APP = {"readme.md", ".gitignore", ".gitattributes", "config.json", "license"}      # 저장소에만 있거나 사용자 것
NOT_DIR = {"data", "tests", "skills", ".git", ".github", "__pycache__"}
KEEP_BASE = 4

_NAME = r"(?:차선우\s*[야아]?\s*,?\s*)?"
_DO = r"(?:깔|설치\s*해|업데이트\s*해|업뎃\s*해)(?:아라|아|라)?(?:\s*(?:줘요|줘라|줘|주세요|줄래요?|봐요?))?"
# 「새 판 …」 과 「앱 …」 만. 「최신 버전 깔아 줘」 처럼 다른 프로그램 이야기일 수 있는 말은 두뇌가 앞뒤를 보고 정한다
_GET = r"(?:을|를|으로|로)?\s*(?:(?:내려\s*)?받아(?:서)?\s*)?(?:좀\s*)?"
SAY_RX = re.compile(rf"\s*{_NAME}(?:깃\s*허브에서\s*)?(?:(?:(?:앱\s*)?새\s*판|앱\s*(?:새|최신)\s*(?:버전|버젼))\s*{_GET}{_DO}|앱\s*(?:을|를)?\s*(?:좀\s*)?(?:업데이트|업뎃)\s*해(?:라)?(?:\s*(?:줘요|줘라|줘|주세요|줄래요?|봐요?))?)\s*[.!~]*\s*")
THEIRS_RX = re.compile(rf"\s*{_NAME}새\s*판\s*으로\s*덮어(?:\s*줘|\s*주세요|라)?\s*[.!~]*\s*")
MINE_RX = re.compile(rf"\s*{_NAME}내\s*(?:것|거|껀|건)\s*(?:은|는|을)?\s*남기고\s*깔아(?:\s*줘|\s*주세요|라)?\s*[.!~]*\s*")


class Stop(Exception):
    """깔지 않는다 — (쉬운 까닭, 다음에 하실 말)."""
    def __init__(self, ko, tell="잠시 뒤 「새 판 깔아」 라고 다시 말씀해 주세요", raw=""):
        super().__init__(ko)
        self.ko, self.tell, self.raw = ko, tell, raw


# 토씨나 앞말이 조금 달라도 알아듣는다. 정해 둔 앞말 + 「새 판」(또는 깃허브·저장소에 올린 것) + 시키는 말로 끝날 때만 — 모르는 낱말이 섞이면(다른 프로그램·물으심·겪은 일) 두뇌가 앞뒤를 본다
_PRE = (r"(?:(?:차선우(?:야|아)?|야|너|네|앱|지금|빨리|바로|얼른|자|그럼|이제|좀|다시|새로|내가|방금|아까|깃(?:\s*(?:허브|헙))?(?:에서|에)?|저장소(?:에서|에|의)?|올린|있는|"
        r"올려\s*(?:놓은|둔|놨으니까?|뒀으니까?)|올렸으니까?|나왔으니까?|거|것|걸|이거|그거)[\s,.~]*)")
_NEW = r"새\s*판(?:이|을|를|으로|로)?(?![가-힣])"
_MID = r"(?:\s*(?:(?:내려\s*)?받아(?:서)?|좀|다시|빨리|바로|지금|얼른|나왔으니까?|올렸으니까?|올려\s*(?:놨|뒀)으니까?|앱에|네가|너가|직접|스스로|알아서)(?![가-힣]))*"
_CMD = r"\s*(?:깔아|설치\s*해|업데이트\s*해|업뎃\s*해|적용\s*해)(?:라|(?:\s*(?:봐라|봐요?|줘라|줘요?|주세요|줄래요?)))?\s*[.!~ㅎㅋ^]*\s*"
LOOSE_RX = re.compile(rf"\s*{_PRE}*{_NEW}{_MID}{_CMD}|\s*(?=[^\n]*(?:깃\s*(?:허브|헙)?|저장소))(?=[^\n]*(?:올린|올렸|올려|새로))(?:{_PRE})+{_MID}{_CMD}")
HEAD_RX = re.compile(rf"\s*{_PRE}*{_NEW}")
_NOT = re.compile(r"지\s*마|지\s*말|말고|말아|기능|어떻|방법|왜|언제|뭐|무엇|\?|돼|되나|되면|되니|될까|할까|깔렸|깔았|깔린|했|안\s*깔|면|기\s*전|아서|자마자|나서|느려|고장|꺼져|내일|나중|야\s*하|그림|그려")


def said(text) -> str | None:
    """새 판을 깔라는 말씀이면 how("" · theirs · mine), 아니면 None."""
    t = str(text or "")
    if len(t) > 80:
        return None
    if THEIRS_RX.fullmatch(t):
        return "theirs"
    if MINE_RX.fullmatch(t):
        return "mine"
    if SAY_RX.fullmatch(t) or LOOSE_RX.fullmatch(t):
        return ""
    return None


ASK_RX = re.compile(r"새\s*판[^\n]{0,20}(?:깔렸|깔았|깔린|설치\s*(?:됐|되었|했)|들어갔|적용\s*(?:됐|되었))|지금\s*(?:몇|무슨|어느)\s*판|최신\s*판\s*(?:이야|이냐|맞|인가)")
TOLD_RX = re.compile(r"(?:새\s*판|최신\s*판|chaseonu-app|action\s*=\s*update)[^\n]{0,160}?(?:깔았(?!는지|나|을까)|깔고\s*있|설치했|설치\s*(?:됐|되었|완료|중입)|설치가\s*(?:끝|완료)|업데이트했|업데이트\s*(?:됐|되었|완료)|적용했|적용\s*(?:됐|되었|완료))")
OURS_RX = re.compile(r"chaseonu-app|self_fix|action\s*=\s*update")


def only_said(asked_, told) -> str:
    """두뇌가 이 앱의 새 판을 깔았다고 말했나 — do(까시라는 말씀이었다) · note(사실만 적는다) · ""(이 앱 이야기가 아니다)."""
    a, t = str(asked_ or ""), str(told or "")
    head = bool(HEAD_RX.match(a))
    if not TOLD_RX.search(t) or not (head or OURS_RX.search(t)):
        return ""
    return "do" if said(a) is not None or head and re.search(r"깔|설치|업데이트|업뎃|적용", a) and not _NOT.search(a) else "note"


def asked(text) -> bool:
    """새 판이 깔렸는지 물으시는 짧은 말씀인가."""
    t = str(text or "")
    return len(t) <= 60 and bool(ASK_RX.search(t))


# ---------------------------------------------------------------- 받기
def fetch(repo, opener=None) -> bytes:
    if not REPO_RX.fullmatch(repo or ""):
        raise Stop("새 판을 받을 저장소 주소가 잘못 적혀 있습니다", "설정 self_update_repo 를 「주인/저장소」 꼴로 고쳐 주세요")
    url = f"https://codeload.github.com/{repo}/zip/refs/heads/{BRANCH}"
    try:
        with (opener or urllib.request.urlopen)(urllib.request.Request(url, headers={"User-Agent": "app-update"}), timeout=60) as r:
            raw = r.read(MAX_ZIP + 1)
    except (OSError, HTTPException) as e:
        raise Stop("깃허브에서 새 판을 받지 못했습니다", raw=f"{type(e).__name__} {getattr(e, 'code', '')}".strip())
    if len(raw) > MAX_ZIP:
        raise Stop("새 판이 너무 커서 받지 않았습니다")
    return raw


def unpack(raw: bytes) -> tuple:
    """(커밋 번호, {파일: 내용}). 폴더 밖으로 나가는 이름·바로 가기는 받지 않는다."""
    out, total = {}, 0
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise Stop("새 판의 파일이 너무 많아 받지 않았습니다")
        for i in infos:
            rel = i.filename.partition("/")[2]
            parts = rel.split("/")
            if not rel or "\\" in rel or ":" in rel or any(p in ("", ".", "..") for p in parts) or stat.S_ISLNK(i.external_attr >> 16):
                raise Stop("새 판에 이상한 파일 이름이 있어 깔지 않았습니다", raw=rel[:80])
            if parts[0].lower() in NOT_DIR or "__pycache__" in parts or len(parts) == 1 and parts[0].lower() in NOT_APP:
                continue
            total += i.file_size
            if i.file_size > MAX_ONE or total > MAX_ALL:
                raise Stop("새 판이 너무 커서 받지 않았습니다")
            out[rel] = z.read(i)
    except (zipfile.BadZipFile, EOFError, NotImplementedError, RuntimeError, zlib.error) as e:
        raise Stop("받은 새 판이 깨져 있습니다", raw=type(e).__name__)
    if not {"server.py", "self_restart.py", "self_test.py", "start.ps1", "static/app.js"} <= set(out):
        raise Stop("받은 것이 차선우 앱이 아닙니다", "저장소 main 에 앱 코드가 그대로 있는지 봐 주세요")
    m = re.fullmatch(rb"[0-9a-f]{40}", z.comment or b"")
    return (m.group().decode() if m else ""), out


# ---------------------------------------------------------------- 바탕(지난번에 깐 판)
def _bases(self_dir) -> list:
    try:
        with open(os.path.join(self_dir, "base", "list.json"), encoding="utf-8") as f:
            v = json.load(f)
        return [e for e in v if isinstance(e, dict) and re.fullmatch(r"b\d+", str(e.get("dir")))] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def base_add(self_dir, files: dict, n: int, commit=""):
    """n: 이 판을 깐 고침 번호(0 = 처음 켰을 때의 앱)."""
    have, root = _bases(self_dir), os.path.join(self_dir, "base")
    name = "b" + str(1 + max([int(e["dir"][1:]) for e in have] or [0]))
    d = os.path.join(root, name)
    shutil.rmtree(d, ignore_errors=True)
    for r, b in files.items():
        p = os.path.join(d, *r.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b)
    have.append({"dir": name, "n": n, "commit": commit, "files": len(files)})
    keep = have[:1] + have[1:][-KEEP_BASE:]
    tmp = os.path.join(root, "list.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(keep, f)
    os.replace(tmp, os.path.join(root, "list.json"))
    for e in have:
        if e not in keep:
            shutil.rmtree(os.path.join(root, e["dir"]), ignore_errors=True)


def base_now(self_dir, history) -> tuple:
    """(커밋, {파일: 내용}, 그 판을 깐 고침 번호) — 되돌려진 판은 건너뛴다. 못 읽으면 ("", None, 번호)."""
    state = {e.get("n"): e.get("status") for e in history}
    for e in reversed(_bases(self_dir)):
        if e.get("n") and state.get(e["n"], "applied") != "applied":
            continue
        d = os.path.join(self_dir, "base", e["dir"])
        try:
            got = read_all(d)
        except OSError:
            got = {}
        return (e.get("commit") or "", got, e.get("n") or 0) if got and len(got) == e.get("files") else ("", None, e.get("n") or 0)
    return "", None, 0


def read_all(d, names=None) -> dict:
    out = {}
    if names is None:
        names = [os.path.relpath(os.path.join(x, f), d).replace(os.sep, "/") for x, _s, fs in os.walk(d) for f in fs]
    for r in names:
        with open(os.path.join(d, *r.split("/")), "rb") as f:
            out[r] = f.read()
    return out


# ---------------------------------------------------------------- 합치기
def _lf(b: bytes) -> bytes:
    return b if b"\0" in b[:8000] else b.replace(b"\r\n", b"\n")


def _like(c, n: bytes) -> bytes:
    """줄바꿈 꼴은 지금 앱의 것 그대로."""
    return _lf(n).replace(b"\n", b"\r\n") if c and b"\0" not in n[:8000] and b"\0" not in c[:8000] and b"\r\n" in c else n


def merge3(base: list, mine: list, new: list) -> tuple:
    """줄 단위 세 갈래 합치기. (합친 줄, 겹친 곳 [(시작, 끝)] — 바탕의 줄 번호). 겹친 곳에는 mine · new 두 조각을 함께 돌려준다."""
    def blocks(x):
        return difflib.SequenceMatcher(None, base, x, autojunk=False).get_matching_blocks()
    a, b, out, bad = blocks(mine), blocks(new), [], []
    sync, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        lo, hi = max(a[i].a, b[j].a), min(a[i].a + a[i].size, b[j].a + b[j].size)
        if lo < hi:
            sync.append((lo, a[i].b + lo - a[i].a, b[j].b + lo - b[j].a, hi - lo))
        if a[i].a + a[i].size < b[j].a + b[j].size:
            i += 1
        else:
            j += 1
    sync.append((len(base), len(mine), len(new), 0))
    x = y = z = 0
    for p, q, r, n in sync:
        o, m, w = base[x:p], mine[y:q], new[z:r]
        if m == w or w == o:
            out.append(m)
        elif m == o:
            out.append(w)
        else:
            out.append((m, w))
            bad.append((x + 1, max(p, x + 1)))
        out.append(base[p:p + n])
        x, y, z = p + n, q + n, r + n
    return out, bad


def plan(base: dict, cur: dict, new: dict, how="") -> dict:
    """{files: {rel: (전 내용|None, 뒤 내용)}, kept: [내가 고쳐 남긴 파일], merged: [합친 파일], clash: [(파일, 곳 수)]}"""
    files, kept, merged, clash = {}, [], [], []
    for r in sorted(new):
        n, b, c = new[r], base.get(r), cur.get(r)
        if c is not None and _lf(c) == _lf(n):
            continue
        if b is not None and _lf(b) == _lf(n):               # 새 판은 이 파일을 안 바꿨다 → 지금 것(고치셨거나 지우신 것) 그대로
            kept.append(r)
            continue
        if c is None and b is None or c is not None and b is not None and _lf(c) == _lf(b):
            files[r] = (c, _like(c, n))
            continue
        text = c is not None and b is not None and not any(b"\0" in x[:8000] for x in (b, c, n))
        parts, bad = merge3(*[_lf(x).splitlines(keepends=True) for x in (b, c, n)]) if text else ([], [(0, 0)])
        if bad and not how:
            clash.append((r, len(bad)))
            continue
        if not text:
            if how == "theirs":
                files[r] = (c, n)
            else:
                kept.append(r)
            continue
        got = b"".join(x for p in parts for x in ((p[1] if how == "theirs" else p[0]) if isinstance(p, tuple) else p))
        got = _like(c, got)
        if got != c:
            files[r] = (c, got)
            merged.append(r)
        else:
            kept.append(r)
    return {"files": files, "kept": kept, "merged": merged, "clash": clash}


# ---------------------------------------------------------------- 아이 지키는 줄
GUARD_DEFS = {"mcp/model_find.py": ("_Child", "CHILD_RX", "minor", "split_name"), "mcp/comfy_hands.py": ("child_marked",), "server.py": ("child_block",),
              "browser_site.py": ("child",), "model_pick.py": ("child_cmd",)}
GUARD_WHOLE = ("mcp/child_mark.py",)
GUARD_RX = re.compile(r"\b(?:CHILD_RX|CHILD_SAY|child_marked|child_mark|child_block|child_cmd|minor)\b|\.child\(")


def _defs(src: bytes, names) -> dict:
    """그 이름을 정하는 자리들(함수·클래스·대입)의 뜻만 — 설명 글과 줄 자리는 보지 않는다."""
    out = {n: [] for n in names}
    for x in ast.walk(ast.parse(src)):
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if x.name in out:
                for y in ast.walk(x):
                    if isinstance(y, (ast.FunctionDef, ast.ClassDef)) and y.body and isinstance(y.body[0], ast.Expr) and isinstance(y.body[0].value, ast.Constant):
                        y.body[0].value.value = ""
                out[x.name].append(ast.dump(x))
        elif isinstance(x, (ast.Assign, ast.AnnAssign)):
            for t in x.targets if isinstance(x, ast.Assign) else [x.target]:
                if getattr(t, "id", getattr(t, "attr", None)) in out:
                    out[getattr(t, "id", getattr(t, "attr", None))].append(ast.dump(x))
    return out


def _uses(src: bytes) -> dict:
    """그 이름을 쓰는 문장들 — 문장 통째(if 면 조건과 그 아래까지)와, 그 문장을 둘러싼 함수 이름·조건."""
    out = {}

    def own(x):
        """문장의 제 부분(아래 딸린 문장은 뺌)."""
        return " ".join(ast.unparse(v) for _f, v in ast.iter_fields(x) for v in (v if isinstance(v, list) else [v]) if isinstance(v, (ast.expr, ast.withitem, ast.keyword)))

    def go(x, around):
        for c in ast.iter_child_nodes(x):
            if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                go(c, around + (c.name,))
            elif isinstance(c, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                deep = any(isinstance(v, list) and v and isinstance(v[0], (ast.stmt, ast.ExceptHandler, ast.match_case)) for _f, v in ast.iter_fields(c))
                text = own(c) if deep else ast.unparse(c)
                if GUARD_RX.search(text):
                    k = (around, ast.dump(c))
                    out[k] = out.get(k, 0) + 1
                go(c, around + ((own(c),) if isinstance(c, (ast.If, ast.While)) else ()))
    go(ast.parse(src), ())
    return out


def guard(old: dict, new: dict) -> str:
    """아이 지키는 줄이 지금 앱만큼 있나. 괜찮으면 "", 아니면 어디가 다른지. old·new: {파일: 내용}(new 는 합친 뒤)."""
    r = ""
    try:
        for r in GUARD_WHOLE:
            if r in old and _lf(old[r]) != _lf(new.get(r, b"")):
                return r
        for r, names in GUARD_DEFS.items():
            if r in old and _defs(old[r], names) != _defs(new.get(r, b""), names):
                return r
        for r, b in old.items():
            if r.endswith(".py") and r != "self_update.py":
                a, c = _uses(b), _uses(new.get(r, b""))
                if any(c.get(k, 0) < v for k, v in a.items()):
                    return r
        if "self_update.py" in old and ast.dump(_part(old["self_update.py"])) != ast.dump(_part(new.get("self_update.py", b""))):
            return "self_update.py"
    except (SyntaxError, ValueError) as e:
        raise Stop("새 판의 코드가 깨져 있습니다", "저장소의 그 파일을 고친 뒤 다시 말씀해 주세요", f"{r} {type(e).__name__}")
    return ""


def _part(src: bytes):
    """이 확인 자체(GUARD_* · guard · _defs · _uses · _part)."""
    t = ast.parse(src)
    t.body = [x for x in t.body if getattr(x, "name", "") in ("guard", "_defs", "_uses", "_part") or isinstance(x, ast.Assign) and str(getattr(x.targets[0], "id", "")).startswith("GUARD_")]
    return t
