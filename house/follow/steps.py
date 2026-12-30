# -*- coding: utf-8 -*-
"""하는 순서 ↔ 글. 순서는 「가르치기」 카드의 글 그대로 간직한다: 사람이 읽고 고치는 글이 곧 차선우가 따라 하는 글이다.

    수노로 노래 만들기
    쓸 때: 노래를 만들어 달라고 하실 때
    1. 열기 https://suno.com/create
    2. 넣기 「Lyrics」 ← {가사}
    3. 누르기 「Create」 · 되면 「Generating」
    4. 기다리기 「{제목}」
    5. 받기 「Download」 (곳: 맨 위 노래의 오른쪽) (확실하지 않음)

줄 하나 = {do, what, value, url, where, show, maybe, sure}. {이름} 은 할 때마다 바뀌는 빈칸.
"""
from __future__ import annotations

import re
import urllib.parse

VERB = {"open": "열기", "click": "누르기", "type": "넣기", "select": "고르기", "drag": "끌기", "upload": "올리기", "download": "받기", "wait": "기다리기", "key": "자판", "scroll": "넘기기", "login": "로그인"}
_SAY = {"open": "열기|열고|들어가기|접속(?:하기)?|open|goto|navigate", "click": "누르기|클릭(?:하기)?|click|press|tap", "type": "넣기|입력(?:하기)?|적기|쓰기|type|input|fill", "select": "고르기|선택(?:하기)?|select|choose", "drag": "끌기|드래그(?:하기)?|drag",
        "upload": "올리기|업로드(?:하기)?|첨부(?:하기)?|upload", "download": "받기|내려받기|다운로드(?:하기)?|download|save", "wait": "기다리기|대기(?:하기)?|wait", "key": "자판|키|key|keys", "scroll": "넘기기|스크롤(?:하기)?|scroll", "login": "로그인(?:하기)?|login|sign ?in"}
_DO = [(k, re.compile(rf"(?i)^(?:{v})(?![가-힣A-Za-z])")) for k, v in _SAY.items()]
BLANK = re.compile(r"\{([^{}\n]{1,30})\}")
_NAMED = re.compile(r"[「『\"“'‘]([^「」『』\"“”'‘’\n]{1,120})[」』\"”'’]")
_URL = re.compile(r"(?i)\b(?:https?://\S+|(?:localhost|\d+\.\d+\.\d+\.\d+)(?::\d+)?(?:/\S*)?|(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*)?)")
MAX = 60

# 같은 뜻으로 보는 단추 글자
SAME = [set(x.split("|")) for x in ("create|generate|make|만들기|생성|생성하기|노래만들기", "lyrics|가사", "style|styles|스타일|styleofmusic", "title|songtitle|제목", "download|다운로드|내려받기|받기|저장하기", "upload|업로드|올리기|파일올리기", "login|signin|로그인",
        "next|다음", "save|저장", "search|검색|찾기", "send|submit|보내기|제출|전송", "more|moreoptions|moreactions|더보기|⋯|…|⋮", "close|닫기|x|✕|×", "custom|커스텀|직접설정", "continue|계속|계속하기", "ok|confirm|확인", "cancel|취소", "delete|삭제|지우기", "play|재생", "file|파일")]
SECRET = re.compile(r"(?i)비밀\s*번호|비번|암호|패스\s*워드|pass\s*word|pass\s*code|passwd|\bpw\b|인증\s*(?:번호|코드)|일회용|\botp\b|\bpin\b|verification\s*code|2fa")
CARD = re.compile(r"(?i)카드\s*번호|card\s*number|\bcvc\b|\bcvv\b|보안\s*코드|유효\s*기간|주민\s*(?:등록)?\s*번호")
_ID = re.compile(r"(?i)아이디|이메일|e-?mail|user\s*name|user\s*id|전화\s*번호|phone")
_IN = re.compile(r"(?i)^(?:로그인|log\s*in|sign\s*in|다음|next|계속|continue|확인|ok)$")


def flat(t, n=0) -> str:
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t[:n] if n else t


def bare(t) -> str:
    """견줄 때 쓰는 꼴: 띄어쓰기와 부호를 뺀 소문자."""
    return re.sub(r"[^\w⋯…⋮✕×]+", "", str(t or "").lower()).replace("_", "")


def like(a, b) -> float:
    """단추 글자 둘이 얼마나 같은가 0~1."""
    x, y = bare(a), bare(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    if any(x in g and y in g for g in SAME):
        return 0.95
    s, l = sorted((x, y), key=len)
    if len(s) > 1 and s in l:
        return 0.62 + 0.33 * len(s) / len(l)
    for g in SAME:      # 「Write some lyrics」 와 「가사」
        for p, q in ((x, y), (y, x)):
            if p in g and any(len(w) > 1 and w in q for w in g):
                return 0.62 + 0.2 * max(len(w) for w in g if len(w) > 1 and w in q) / len(q)
    u, v = ({w for w in re.findall(r"[가-힣]+|[a-z0-9]+", str(t).lower())} for t in (a, b))
    return 0.6 * len(u & v) / max(1, len(u | v))


# ---------------------------------------------------------------- 줄 하나
def step(do, what="", value="", url="", where="", show="", maybe=False, sure=True) -> dict:
    return {"do": do, "what": flat(what, 120), "value": str(value or "").strip()[:4000], "url": url, "where": flat(where, 60), "show": flat(show, 80), "maybe": bool(maybe), "sure": bool(sure)}


def address(u) -> str:
    """주소줄에 보인 글 → 열 수 있는 주소. 로그인 표처럼 긴 값은 떼어 낸다."""
    m = _URL.search(str(u or ""))
    if not m:
        return ""
    u = m.group(0).rstrip(".,)」』\"'")
    if not re.match(r"(?i)https?://", u):
        u = ("http://" if re.match(r"(?i)localhost|\d+\.\d+\.\d+\.\d+", u) else "https://") + u
    p = urllib.parse.urlsplit(u)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if len(v) <= 24 and not re.search(r"(?i)token|session|auth|code|state|key", k)]
    return urllib.parse.urlunsplit((p.scheme, p.netloc.rsplit("@", 1)[-1], p.path or "/", urllib.parse.urlencode(q), ""))


def line(s) -> str:
    q, do = lambda t: "「" + re.sub("[「」]", "", t) + "」", s["do"]      # noqa: E731
    v = re.sub(r"\s*\n\s*", " ⏎ ", s["value"])
    t = VERB[do]
    if do == "open":
        t += " " + s["url"]
    elif do == "wait":
        t += " " + (q(s["what"]) if s["what"] else s["value"] or "5초")
    elif do in ("key", "scroll"):
        t += " " + v
    elif do == "drag":
        t += f" {q(s['what'])} → {q(v)}"
    elif do != "login":
        t += (" " + q(s["what"]) if s["what"] else "") + (f" ← {v}" if do in ("type", "select", "upload") else "")
    return t + (f" · 되면 {q(s['show'])}" if s["show"] else "") + (f" (곳: {re.sub('[()]', ' ', s['where'])})" if s["where"] else "") + (" (있으면)" if s["maybe"] else "") + ("" if s["sure"] else " (확실하지 않음)")


def read_line(t) -> dict | None:
    """글 한 줄 → 순서 한 줄. 정해 둔 꼴이 아니면 None."""
    t = re.sub(r"^\s*(?:\d{1,3}\s*[.)]|[-*•·])\s*", "", str(t)).strip()
    sure = "확실하지 않음" not in t
    maybe = bool(re.search(r"\(\s*있으면\s*\)", t))
    w = re.search(r"\(\s*곳\s*:\s*([^()]*)\)", t)
    t = re.sub(r"\(\s*(?:확실하지 않음|있으면|곳\s*:[^()]*)\s*\)", "", t).strip()
    m = re.search(r"\s*[·,]?\s*되면\s*[「\"“]([^「」\"“”]+)[」\"”]\s*(?:보임)?\s*$", t)
    show, t = (m.group(1), t[:m.start()]) if m else ("", t)
    do = next((k for k, rx in _DO if rx.match(t)), "")
    if do:
        rest = re.sub(r"^\S+\s*", "", t) if do != "login" else ""
    else:      # 「Create」 누르기
        m = re.match(r"^(「[^」]+」|\S+)\s*(?:단추|버튼|칸|메뉴|탭)?\s*(?:을|를|에)?\s*(누르기|클릭|고르기|선택|받기|다운로드|기다리기|열기)$", t)
        if not m:
            return None
        do, rest = next(k for k, rx in _DO if rx.match(m.group(2))), m.group(1)
    kw = {"where": w.group(1) if w else "", "show": show, "maybe": maybe, "sure": sure}
    left, _a, val = rest.partition("←")
    left = left.strip()
    named = _NAMED.search(left)
    what = named.group(1) if named else re.sub(r"\s*(?:단추|버튼|칸)$", "", left)
    val = val.strip().replace(" ⏎ ", "\n")
    if do == "open":
        u = address(rest) if not named else ""
        return step("open", url=u, **kw) if u else step("click", what, **kw) if what else None
    if do == "wait":
        m = re.fullmatch(r"(?:약\s*)?(\d+(?:\.\d+)?)\s*(초|분)?", left)
        return step("wait", value=f"{float(m.group(1)) * (60 if m.group(2) == '분' else 1):g}초", **kw) if m else step("wait", what, **kw) if what else step("wait", value="5초", **kw)
    if do in ("key", "scroll"):
        return step(do, value=re.sub("[「」]", "", rest) or {"key": "Enter", "scroll": "아래"}[do], **kw)
    if do == "login":
        return step("login", **kw)
    if do == "drag":
        a, _b, c = rest.partition("→")
        a, c = (re.sub("[「」\"“”]", "", x).strip() for x in (a, c))
        return step("drag", a, c, **kw) if a and c else None
    if do == "type" and SECRET.search(what):
        return step("login")
    if do in ("type", "select"):
        return step(do, what, val or ("{" + what + "}"), **kw) if what else None
    if do == "upload":
        return step(do, what, val or "{파일}", **kw)
    return step(do, what, **kw) if what or kw["where"] else None


# ---------------------------------------------------------------- 순서 하나
def write(w) -> str:
    return "\n".join([flat(w["name"], 60)] + ([f"쓸 때: {flat(w['when'], 160)}"] if w.get("when") else []) + [f"{k}. {line(s)}" for k, s in enumerate(w["steps"], 1)])


def read(text) -> tuple:
    """글 → ({name, when, steps}, 읽지 못한 줄들)."""
    w, lost = {"name": "", "when": "", "steps": []}, []
    for t in str(text or "").replace("\r", "").split("\n"):
        t = t.strip()
        if not t:
            continue
        m = re.match(r"쓸\s*때\s*[:：]\s*(.*)", t)
        if m:
            w["when"] = m.group(1)
            continue
        s = read_line(t)
        if s:
            w["steps"].append(s)
        elif not w["name"] and not w["steps"]:
            w["name"] = flat(t, 60)
        else:
            lost.append(t)
    w["steps"] = w["steps"][:MAX]
    if not w["name"]:
        u = next((s["url"] for s in w["steps"] if s["url"]), "")
        w["name"] = (urllib.parse.urlsplit(u).hostname or "").replace("www.", "") + " 하는 순서" if u else flat(lost[0], 40) if lost else "하는 순서"
    return w, lost


def blanks(w) -> list:
    """빈칸 이름들(나온 차례)."""
    return list(dict.fromkeys(n.strip() for s in w["steps"] for k in ("url", "what", "value", "show") for n in BLANK.findall(s[k])))


def filled(s, fill) -> dict:
    put = lambda t: BLANK.sub(lambda m: str(fill.get(m.group(1).strip(), m.group(0))), t)      # noqa: E731
    return dict(s, url=BLANK.sub(lambda m: urllib.parse.quote(str(fill.get(m.group(1).strip(), "")), safe=""), s["url"]), what=put(s["what"]), value=put(s["value"]), show=flat(put(s["show"]), 80))


def doing(s) -> str:
    """진행 줄에 보일 말. 넣는 값은 보이지 않고 칸 이름만."""
    b = BLANK.findall(s["value"])
    n = b[0] if b and s["do"] in ("type", "upload") else s["what"] or s["where"]
    n = BLANK.sub(r"\1", n)
    return {"open": "사이트 여는 중", "click": f"「{n}」 누르는 중", "type": f"{n} 넣는 중", "select": f"{n} 고르는 중", "drag": f"「{n}」 끄는 중", "upload": f"{n} 올리는 중", "download": "파일 받는 중", "wait": f"「{n}」 기다리는 중" if n else "잠깐 기다리는 중",
            "key": "자판 누르는 중", "scroll": "화면 넘기는 중", "login": "로그인 보는 중"}[s["do"]]


# ---------------------------------------------------------------- 두뇌가 적어 준 것을 다듬기
def looks_secret(v) -> bool:
    """비밀번호처럼 생긴 글(띄어쓰기 없이 글자 · 숫자 · 부호가 섞인 것, 점으로 가려진 것)."""
    v = str(v or "").strip()
    if re.fullmatch(r"[•●*·∙]{3,}", v):
        return True
    if not 8 <= len(v) <= 64 or re.search(r"\s|[가-힣]|^https?:|^[\w.+-]+@[\w-]+\.\w|\.[A-Za-z0-9]{2,4}$|^[\d.:/\-]+$", v):
        return False
    kinds = sum(bool(re.search(p, v)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^\w]"))
    return kinds >= 3


def hide(t) -> str:
    """적어 주신 글에 비밀번호가 섞여 있으면 그 글자만 가린다."""
    return re.sub(r"(?i)((?:비밀\s*번호|비번|암호|pass\s*word|passwd|\bpw)[」\"]?\s*(?:칸에|에는|에|은|는|←|[:=])?\s*)([!-~]{4,})", r"\1••••", t)


def norm(o) -> dict | None:
    """두뇌가 준 dict 하나 → 순서 한 줄. 비밀번호는 여기서 버린다."""
    if not isinstance(o, dict):
        return None
    d = flat(o.get("do")).lower()
    do = d if d in VERB else next((k for k, rx in _DO if rx.match(d)), "")
    if not do:
        return None
    what, value, url = flat(o.get("what"), 120), str(o.get("value") or "").strip(), address(o.get("url"))
    b = re.sub(r"[{}「」\s]+", " ", str(o.get("blank") or "")).strip()[:30]
    if do == "type" and (SECRET.search(what) or SECRET.search(value) or SECRET.search(b)):
        return step("login")
    if CARD.search(what):
        b = b or what[:30]
    if b:
        value = "{" + b + "}"
    sure = o.get("sure") not in (False, "false", "아니오", 0)
    if looks_secret(value):
        value, sure = "{" + (what[:30] or "값") + "}", False
    where, show = flat(o.get("where"), 60), flat(o.get("show"), 80)
    show = "" if looks_secret(show) else show
    maybe = o.get("maybe") in (True, "true")
    if do == "open":
        return step(do, url=url, show=show, sure=sure) if url else step("click", what, where=where, show=show, sure=sure) if what else None
    if do == "wait":
        n = re.search(r"\d+(?:\.\d+)?", value)
        return step(do, what or show, "" if what or show else f"{n.group(0) if n else 5}초", sure=sure)
    if do in ("key", "scroll"):
        return step(do, value=value or what or ("Enter" if do == "key" else "아래"), show=show, sure=sure)
    if do in ("type", "select"):
        return step(do, what, value or "{" + (what[:30] or "값") + "}", where=where, show=show, maybe=maybe, sure=sure and bool(what)) if what or where else None
    if do == "upload":
        return step(do, what, value if BLANK.search(value) else "{파일}", where=where, show=show, sure=sure)
    if do == "drag":
        return step(do, what, value, sure=sure) if what and value else None
    return step(do, what, where=where, show=show, maybe=maybe, sure=sure and bool(what or do == "login")) if what or where or do == "login" else None


def neat(steps) -> list:
    """이어서 넣은 것은 한 줄로, 로그인 둘레의 아이디 · 단추는 「로그인」 한 줄로."""
    out = []
    for s in steps:
        p = out[-1] if out else None
        if p and s["do"] == p["do"] == "type" and like(p["what"], s["what"]) > 0.9:
            out[-1] = s
        elif p and s["do"] == p["do"] and (s["do"] == "login" or line(s) == line(p) and s["do"] in ("open", "wait", "scroll")):
            continue
        else:
            out.append(s)
    k = 0
    while k < len(out):
        if out[k]["do"] == "login":
            while k and (out[k - 1]["do"] == "type" and _ID.search(out[k - 1]["what"]) or out[k - 1]["do"] == "click" and _IN.match(out[k - 1]["what"])):
                out.pop(k - 1)
                k -= 1
            while k + 1 < len(out) and out[k + 1]["do"] in ("click", "key") and (_IN.match(out[k + 1]["what"]) or out[k + 1]["value"].lower() == "enter"):
                out.pop(k + 1)
        k += 1
    return out[:MAX]
