#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""9판 「크롬 손」 판정 규칙 — 표준 라이브러리만. server.py(카드 판정)와 browser_hands.py(실행 직전 대조)가 같이 쓴다.

- host_key(url): 사이트 허용의 단위. 호스트 이름이 글자 그대로 같아야 같은 사이트(evil-example.com·example.com.evil.com 은 다름).
  포트가 다르면 다른 사이트. 맨 앞 www. 만 같은 사이트로 본다(www 붙은 주소와 안 붙은 주소는 같은 주인).
- check_url(url): http/https 만. 계정이 섞인 주소·역슬래시·제어 글자는 열지 않는다(주소 읽는 법이 크롬과 달라질 수 있어서).
- judge(facts): 버튼 글자에 지시서의 되돌릴 수 없는 말이 있나. 재료는 모델의 말이 아니라 **브라우저가 화면에서 읽은 값**
  (글자·aria-label·title·value·alt, 버튼이 물음에 답하는 것이면 그 물음). 글자로 모르는 것은 나가는 요청을 보고 붙잡는다(browser_hands.py).
"""
from __future__ import annotations

import base64
import html
import json
import ipaddress
import re
import unicodedata
import urllib.parse

DEFAULT_PORT = {"http": 80, "https": 443}
COMPANY_GOOGLE_HOSTS = ("drive.google.com", "mail.google.com", "docs.google.com", "sheets.google.com", "slides.google.com",
                        "calendar.google.com", "contacts.google.com", "chat.google.com", "meet.google.com",
                        "keep.google.com", "photos.google.com", "groups.google.com", "sites.google.com",
                        "admin.google.com", "accounts.google.com", "myaccount.google.com", "gmail.com")
RED_GOOGLE = "회사 구글 화면입니다"
RED_IRREVERSIBLE = "되돌릴 수 없는 버튼입니다"
RED_HELD = "사이트에 아직 보내지 않았습니다"
RED_ADDR = "되돌릴 수 없는 주소로 보입니다"
MASK = "●●●●"


def norm(t) -> str:
    """전각·합쳐진 글자를 펴고 안 보이는 글자(폭 없는 글자·그림글자 모양 고르기 U+FE0F 등)를 뺀 한 줄."""
    t = unicodedata.normalize("NFKC", str(t or ""))
    t = "".join(ch for ch in t if not ("\ufe00" <= ch <= "\ufe0f" or "\U000e0100" <= ch <= "\U000e01ef" or ch in "\u115f\u1160\u3164\uffa0\u034f")
                and (unicodedata.category(ch) not in ("Cf", "Cc") or ch in "\n\t "))
    return re.sub(r"\s+", " ", t).strip()


def readable(t: str) -> bool:
    """사람이 읽을 글자가 있나. 그림글자(🗑️·❌)·화살표·아이콘 글꼴(사용자 영역)뿐이면 아니다."""
    return any(unicodedata.category(ch)[0] in "LN" for ch in norm(t) if not "\ue000" <= ch <= "\uf8ff")


def host_key(url: str) -> str:
    """http/https 주소 → 「example.com」 또는 「example.com:8443」. 그 밖의 주소(about:blank 등)는 빈 글."""
    try:
        u = urllib.parse.urlsplit(str(url or "").strip())
        if u.scheme.lower() not in DEFAULT_PORT or not u.hostname:
            return ""
        h = u.hostname.rstrip(".").lower()
        try:
            h.encode("ascii")
        except UnicodeEncodeError:
            h = h.encode("idna").decode("ascii")
        if h.startswith("www.") and h.count(".") >= 2:
            h = h[4:]
        if ":" in h:
            h = "[" + h + "]"
        p = u.port
        return h if p is None or p == DEFAULT_PORT[u.scheme.lower()] else f"{h}:{p}"
    except (ValueError, UnicodeError):
        return ""


# 여러 사람이 이름을 나눠 쓰는 주소(앞 이름이 다르면 남의 사이트)
_SHARED = ("github.io", "gitlab.io", "vercel.app", "netlify.app", "pages.dev", "workers.dev", "web.app", "firebaseapp.com", "herokuapp.com", "myshopify.com", "cafe24.com", "imweb.me", "blogspot.com", "tistory.com",
           "amazonaws.com", "azurewebsites.net", "cloudfront.net", "ngrok.io", "ngrok-free.app", "ts.net")


def site_of(url: str) -> str:
    """같은 주인의 사이트인지 보는 단위(등록 도메인 — shop.example.co.kr 과 api.example.co.kr 은 같음). 주소가 아니면 빈 글."""
    try:
        h = (urllib.parse.urlsplit(str(url or "")).hostname or "").rstrip(".").lower()
    except ValueError:
        return ""
    if not h or ":" in h or re.fullmatch(r"[\d.]+", h):
        return h
    p = h.split(".")
    n = 3 if len(p) > 2 and (".".join(p[-2:]) in _SHARED or len(p[-1]) == 2 and re.fullmatch(r"co|or|go|ne|ac|re|pe|com|net|org|gov|edu|hs|ms|es|kg|sc", p[-2])) else 2
    return ".".join(p[-n:])


def inner(url, page_url="") -> bool:
    """이 PC 나 집·회사 안의 기계 주소인가(192.168.… · 127.0.0.1 · localhost · nas.local · 이름만 있는 기계). 보던 화면이 바로 그런 안쪽 이름(*.localhost)이면 같은 꼴은 안쪽으로 치지 않는다."""
    def host(u):
        try:
            return (urllib.parse.urlsplit(u if "//" in str(u) else "//" + str(u or "")).hostname or "").rstrip(".").lower()
        except ValueError:
            return ""
    h, own = host(url), host(page_url)
    try:
        return not ipaddress.ip_address(h).is_global
    except ValueError:
        if h.endswith(".localhost"):
            return not own.endswith(".localhost")
        return bool(h) and ("." not in h or h.endswith((".local", ".lan", ".internal", ".intranet", ".home", ".home.arpa", ".corp")))


def check_url(url) -> tuple:
    """(깨끗한 주소 | None, 왜 안 되는지)."""
    s = str(url or "").strip()
    if not s:
        return None, "열 주소가 비어 있습니다."
    if len(s) > 2000 or re.search(r"[\x00-\x20\x7f\\]", s):
        return None, "주소에 쓸 수 없는 글자가 있어 열지 않았습니다."
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*:", s) or re.match(r"^[\w.\-]+:\d{1,5}(/|$|\?)", s):
        s = "https://" + s
    try:
        u = urllib.parse.urlsplit(s)
        _ = u.port
    except ValueError:
        return None, "주소 모양이 맞지 않아 열지 않았습니다."
    if u.scheme.lower() not in DEFAULT_PORT:
        return None, "http·https 주소만 엽니다."
    if "@" in u.netloc:
        return None, "주소 안에 계정이 들어 있어 열지 않았습니다."
    if not host_key(s):
        return None, "주소에 사이트 이름이 없습니다."
    return s, ""


def show_host(host: str) -> str:
    """xn-- 주소를 한글 등 사람이 읽는 꼴로(못 풀면 그대로). 화면에는 언제나 실제 주소도 같이 보인다."""
    name, sep, port = host.rpartition(":") if re.search(r":\d+$", host or "") else (host or "", "", "")
    out = []
    for lab in name.split("."):
        try:
            out.append(lab.encode("ascii").decode("idna") if lab.startswith("xn--") else lab)
        except (UnicodeError, ValueError):
            return host
    return ".".join(out) + sep + port


def odd_letters(host: str) -> bool:
    """라틴·한글과 똑같이 생긴 다른 나라 글자(키릴·그리스 등)가 섞였나 — 비슷한 이름에 속지 않게 카드에 알림."""
    return any(unicodedata.name(ch, "").startswith(("CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "COPTIC", "LATIN SMALL LETTER DOTLESS")) for ch in show_host(host))


def show_url(url: str, n: int = 90) -> str:
    """카드·화면에 보일 주소: 물음표 뒤(검색어·열쇠가 섞일 수 있음)는 뺀다."""
    s = re.split(r"[?#]", str(url or ""), maxsplit=1)[0]
    return s if len(s) <= n else s[: n - 1] + "…"


def company_google(url: str, extra=()) -> bool:
    h = host_key(url).split(":")[0]
    hosts = tuple(COMPANY_GOOGLE_HOSTS) + tuple(str(x).lower() for x in (extra or ()) if str(x).strip())
    return bool(h) and any(h == x or h.endswith("." + x) for x in hosts)


# ---------------------------------------------------------------- 되돌릴 수 없는 버튼
# 9판 r2: 카드가 뜨는 때는 둘뿐이다. (가) 버튼 글자가 지시서에 적힌 말 — 여기서 본다. (나) 글자로는 안 걸렸는데 실제로 바꾸기·보내기 요청이
#  나가려 할 때 — browser_hands.py 가 나가기 전에 붙잡는다. 그래서 여기 낱말은 늘리지 않는다(늘리면 카드만 많아지고 빠져나가는 길은 그대로다).
#  영어 칸은 같은 말의 영어 표기일 뿐 새 낱말이 아니다.
WORDS = (("결제", r"pay(?:ment)?(?: now)?|checkout"), ("구매", r"buy|purchase"), ("송금", r"remit(?:tance)?"), ("이체", r"transfer"), ("삭제", r"delete|remove"),
         ("탈퇴", r"close account"), ("보내기", r"send"), ("발송", r"dispatch"), ("전송", r"send"), ("환불", r"refund"), ("취소 확정", r"confirm cancell?ation"))
_KO_RX = [(ko, re.compile(r"[^\w]*".join(ko.replace(" ", "")))) for ko, _en in WORDS]
_EN_RX = [(ko, re.compile(r"(?i)(?<![a-z])(?:" + en + r")(?![a-z])")) for ko, en in WORDS]
# 「○○ 내역·목록·보기」 처럼 보기만 하는 말로 끝나고 하는 말(실행·하기·후)이 앞에 없으면 보기로 본다
VIEW_RX = re.compile(r"(내역|목록|리스트|조회|조회기록|이력|기록|현황|안내|약관|정책|통계|관리|번호|방법|검색|보기|찾기|상세|상세보기|완료건|대기건|정보|설정|순|정렬|일자|날짜|히스토리|history|list|log|"
                     r"details?|view|search|settings)\s*(보기|조회|열기|가기|바로가기|검색|이동|페이지|화면|view)?\s*[()\[\]\d,.건개›+·:]*$", re.I)
DO_RX = re.compile(r"(실행|처리|하기|하고|한\s*뒤|한\s*후|후|및|즉시|바로|and|&)(?=\s|$)")
# 물음에 답하는 버튼에서 닫기 쪽 말과 그 자리를 떠나 보기만 하는 말
CLOSE_RX = re.compile(r"^(닫기|창\s*닫기|취소|아니오|아니요|아뇨|아니|cancel|no|no,? thanks|no,? cancel|close|dismiss|뒤로|뒤로\s*가기|돌아가기|나중에|나중에\s*하기|접기|이전|이전으로|목록|목록으로|검색|조회|상세|상세\s*보기|"
                      r"back|go back|not now|never mind|keep|[x×✕✖]|‹|›)$", re.I)
ASK_RX = re.compile(r"\?|(까요|니까|나요|래요|겠어요|을까|를까|할까|볼까)\s*$|are you (really )?sure|do you (really )?want", re.I)


def danger_word(text: str) -> str:
    """글 속의 지시서 낱말(없으면 빈 글). 「삭 제」 「삭·제」 는 삭제, 「미결 제품」 은 결제가 아님, 「내보내기」 는 보내기가 아님."""
    t = re.sub(r"내\s*보내기", " ", norm(text))
    for ko, rx in _KO_RX:
        for m in rx.finditer(t):
            gap = len(m.group(0)) > len(ko.replace(" ", ""))
            if not gap or m.start() == 0 or not t[m.start() - 1].isalnum():
                return ko
    return next((ko for ko, rx in _EN_RX if rx.search(t.replace("_", " "))), "")


def is_view_label(text: str) -> bool:
    """「삭제 내역 보기」 「환불 상세」 = 보기. 「내역 삭제」 「삭제 실행 > 목록 이동」 = 보기 아님(토막마다 따로 본다)."""
    parts = [x for x in re.split(r"\s*[>→›»|]\s*", norm(text)) if x]
    for t in parts:
        m = VIEW_RX.search(t)
        if (not m and danger_word(t)) or (m and DO_RX.search(t[: m.start()]) and danger_word(t[: m.start()])):
            return False
    return any(VIEW_RX.search(t) for t in parts)


WAIT_RX = re.compile(r"^(결제|구매|송금|이체|삭제|탈퇴|발송|전송|환불|보내기)\s*대기\s*(건)?\s*[(\[]?\s*[\d,]*\s*(건)?\s*[)\]]?$")       # 「발송 대기」 = 아직 안 한 것의 이름. 「완료」 는 처리 버튼에도 쓰여 넣지 않는다


def judge_label(text: str) -> str:
    """버튼 글자 하나에 든 지시서 낱말(보기 글이면 빈 글)."""
    w = danger_word(text)
    return "" if not w or is_view_label(text) or WAIT_RX.match(norm(text)) else w


def asks(text: str) -> tuple:
    """(되묻는 문장, 그 속의 지시서 낱말). 「되돌릴 수 없습니다」 같은 안내는 물음이 아니다."""
    for s in re.split(r"(?<=[.!?\n。])\s*", str(text or "")):
        w = danger_word(s) if ASK_RX.search(norm(s)) else ""
        if w:
            return norm(s)[:80], w
    return "", ""


NO = {"danger": False, "why": "", "word": ""}


def judge(f: dict) -> dict:
    """facts(브라우저가 읽은 값) → {"danger": bool, "why": 쉬운 말, "word": 걸린 말}.
    kind · labels[](글자·aria-label·title·value·alt) · dialog·near(버튼을 감싼 가장 가까운 글 — 버튼이 「네」 뿐이면 무엇에 대한 「네」 인지)."""
    if f.get("kind") in ("input", "select"):
        return dict(NO)                       # 칸을 누르는 것은 글 쓸 자리를 잡는 것뿐
    labels = [norm(x) for x in (f.get("labels") or []) if norm(x)]
    for t in labels:
        w = judge_label(t)
        if w:
            return {"danger": True, "why": f"버튼 글자에 「{t if len(t) <= 14 else w}」", "word": w}
    if labels and all(CLOSE_RX.match(t) or is_view_label(t) for t in labels):
        return dict(NO)
    for ctx in (f.get("dialog"), f.get("near")):
        q, w = asks(ctx)
        if w:
            return {"danger": True, "why": f"「{q}」 물음에 답하는 버튼", "word": w}
    return dict(NO)


def judge_submit(f: dict) -> dict:
    """엔터: 엔터가 누를 버튼을 버튼과 똑같이 본다. 어느 버튼인지 정해져 있지 않으면 같은 자리의 버튼 전부. 검색칸도 예외 없음."""
    for c in (f.get("enter") or {}).get("cands") or []:
        j = judge(c)
        if j["danger"]:
            return dict(j, button=(c.get("labels") or [""])[0])
    return dict(NO)


def judge_option(f: dict) -> dict:
    """고르는 순간 실행되는 선택칸이 있다 → 고르려는 글자를 버튼 글자와 똑같이."""
    w = judge_label(f.get("option") or "")
    return {"danger": True, "why": f"고를 것에 「{w}」", "word": w} if w else dict(NO)


# ---------------------------------------------------------------- 입력한 값은 남기지 않는다
def typed_note(name: str, text: str, secret: bool) -> str:
    """기록에 남는 것은 이것뿐: 어느 칸에 몇 자."""
    return f"「{name}」에 {MASK} 입력함({len(text)}자)" if secret else f"「{name}」 칸에 {len(text)}자 입력함"


_ENC = ("", "!'()*-._~", "!#$&'()*+,-./:;=?@_~")        # 전부 · encodeURIComponent · encodeURI
_GAP = r"[\s\-_.()/+·]"
_FORMS: dict = {}


def _shapes(v: str, secret: bool) -> list:
    """넣은 값 하나가 화면 제목·주소·물음 글에 섞여 나올 수 있는 꼴(정규식 토막)들."""
    out = set()
    for b in {v, unicodedata.normalize("NFC", v), unicodedata.normalize("NFD", v)}:
        enc = {urllib.parse.quote(b, safe=s) for s in _ENC} | {urllib.parse.quote_plus(b)}
        enc |= {urllib.parse.quote(e, safe="") for e in enc}
        enc |= {urllib.parse.quote(e, safe="") for e in enc}
        out |= {b, " ".join(b.split()), json.dumps(b)[1:-1], json.dumps(b, ensure_ascii=False)[1:-1], html.escape(b), html.escape(b, quote=False)} | enc
        try:
            out.add(urllib.parse.quote(b.encode("cp949"), safe=""))
        except UnicodeEncodeError:
            pass
        if secret:
            raw = b.encode("utf-8")
            for x in (base64.b64encode(raw).decode(), base64.urlsafe_b64encode(raw).decode()):
                out |= {x, x.rstrip("="), urllib.parse.quote(x, safe="")}
            out.add(raw.hex())
    res = []
    for x in out:
        if len(x) < 2:
            continue
        r = re.escape(x)
        if x.isdigit():
            r = r"(?<!\d)" + r + r"(?!\d)"
        elif len(x) < 6:                               # 짧은 영문은 다른 낱말 속까지 지우지 않게
            r = (r"(?<![0-9A-Za-z])" if re.match(r"[0-9A-Za-z]", x) else "") + r + (r"(?![0-9A-Za-z])" if re.search(r"[0-9A-Za-z]$", x) else "")
        res.append((len(x), r))
    core = re.sub(_GAP, "", v)
    if len(core) >= 4 and (core != v or core.isdigit()) and len(core) <= 60:      # 줄표·빈칸을 빼거나 넣은 꼴(010-0000-0000 ↔ 01000000000)
        gap = f"(?:{_GAP}|%20|%2D|%2E|%2F){{0,2}}"
        r = gap.join(re.escape(c) if c.isascii() else f"(?:{re.escape(c)}|{re.escape(urllib.parse.quote(c))})" for c in core)
        res.append((len(core), r"(?<![0-9A-Za-z])" + r + r"(?![0-9A-Za-z])"))
    return res


def cover(text, values, secret=False) -> str:
    """글에서 넣은 값들을 ●●●● 로. 글자 그대로만이 아니라 인코딩(두세 겹)·대소문자·줄표 뺀 숫자 꼴까지. 한 글자 값은 가릴 수 없어 뺀다."""
    t = str(text or "")
    vs = tuple(v for v in values if len(v) >= 2 and v != MASK)
    if not t or not vs:
        return t
    k = (vs, secret)
    rx = _FORMS.get(k)
    if rx is None:
        if len(_FORMS) > 40:
            _FORMS.clear()
        rx = _FORMS[k] = re.compile("|".join(r for _n, r in sorted((x for v in vs for x in _shapes(v, secret)), key=lambda x: -x[0])), re.I)
    return rx.sub(MASK, t)


def cover_json(text, fn) -> str:
    """저장된 JSON 이면 글자 칸만 가린다(숫자를 지워 JSON 이 깨지지 않게)."""
    def walk(v):
        return fn(v) if isinstance(v, str) else [walk(x) for x in v] if isinstance(v, list) else {k: walk(x) for k, x in v.items()} if isinstance(v, dict) else v
    if str(text or "")[:1] in ("{", "["):
        try:
            old = json.loads(text)
            new = walk(old)
            return text if new == old else json.dumps(new, ensure_ascii=False)
        except ValueError:
            pass
    return fn(text)


_GENERIC = re.compile(r"회원|고객|사용자|주문|상품|제품|선물|게시글|글|쿠폰|관리자?|목록|리스트|내역|상세|정보|수정|편집|고치기|바꾸기|위험(한)?|일|설정|삭제|탈퇴|환불|결제|취소|처리|보기|조회|검색|등록|페이지|화면|구역|영역|작업|기능|"
                      r"danger|zone|delete|remove|settings?|admin|list|details?|member|user|order|edit|page|manage(ment)?|[\W_\d]", re.I)


def specific(t: str) -> bool:
    """제목에 누구(무엇)인지가 들었나. 「회원 관리」 「위험한 일」 처럼 화면 이름뿐이면 아니다. 세 자리 넘는 번호가 있으면 맞다."""
    return bool(re.search(r"\d{3,}", t)) or len(_GENERIC.sub("", str(t or ""))) >= 2


def frame(url: str) -> str:
    """저장하는 주소: 사이트와 경로의 틀만. 짧은 영문 이름·번호가 아닌 토막(%XX·한글·긴 숫자·긴 글)은 「…」. 물음표 뒤는 없음."""
    s = re.split(r"[?#]", str(url or ""), maxsplit=1)[0]
    m = re.match(r"^(https?://[^/]*)?(.*)$", s, re.S)
    return (m.group(1) or "") + "/".join(x if re.fullmatch(r"|[A-Za-z][A-Za-z_.\-]{0,29}\d{0,3}(\.[a-z]{2,5})?|\d{1,6}", x) else "…" for x in m.group(2).split("/"))


def looks_secret(v: str) -> bool:
    """칸 이름으로는 모르지만 값이 비밀번호처럼 생겼나(대문자·소문자·숫자·기호 중 셋 넘게 섞인 여덟 자 넘는 한 덩어리) — 사용자 말씀·화면 글에서도 가릴 것."""
    v = str(v or "")
    if len(v) < 8 or re.search(r"\s|[^\x21-\x7e]", v) or re.match(r"(?i)^(https?://|[\w.+\-]+@[\w\-]+\.)", v):
        return False
    return sum(bool(re.search(rx, v)) for rx in (r"[a-z]", r"[A-Z]", r"\d", r"[^\w\-]")) >= 3


# ---------------------------------------------------------------- 「그만」 — 말 어디에 있어도. 애매하면 멈추는 쪽
_NOT_STOP_RX = re.compile(r"(그만\s*두|그만\s*하|멈추|멈춰\s*있|중단하|중지하|스톱하)지\s*(는\s*)?(말|마|않)[가-힣]*|그만큼|그만한\s|그만저만|그만이(야|지|에요|죠|었)|그만\s*둔|그만\s*두신|그만\s*뒀[가-힣]*|그만\s*두었[가-힣]*|"
                          r"(중지|중단|정지)\s*(된|되었|됐|돼|상태|상품|목록|내역|이력|건|회원|여부|일자|날짜)[가-힣]*|(걱정|신경\s*쓰|염려)하?지\s*(마|말)[가-힣]*|non-?stop|논스톱", re.I)
_STOP_WORD_RX = re.compile(r"그만|멈춰|멈추|멈출|스톱|스탑|중지|중단|하지\s*마|하지\s*말|손\s*떼|(?<![a-z])stop(?![a-z])", re.I)
_STOP_CANCEL_RX = re.compile(r"^\s*(차선우(\s*특보)?[\s,.!]*)?(아니\s*)?(그거\s*|그냥\s*|다\s*)?취소\s*(해|해\s*줘|할게|하자|해요|하세요)?\s*[.!~…]*\s*$")
_MORE_RX = re.compile(r"(하고|말고|대신|다른|찾|알려|열어|보여|그리고|다음|해\s*줘\s*\S|눌러)")


def is_stop(text: str) -> bool:
    t = _NOT_STOP_RX.sub(" ", str(text or ""))
    return bool(_STOP_WORD_RX.search(t) or _STOP_CANCEL_RX.match(t))


def stop_only(text: str) -> bool:
    """다른 부탁 없이 멈추라는 말뿐인가 — 그러면 두뇌에게 묻지 않고 앱이 바로 답한다."""
    return is_stop(text) and len(str(text)) <= 30 and not _MORE_RX.search(str(text))


class _Match:
    """옛 이름(STOP_RX.match)을 쓰는 곳을 위해."""

    def __init__(self, fn):
        self.fn = fn

    def match(self, t):
        return self.fn(t) or None


STOP_RX, STOP_ONLY_RX = _Match(is_stop), _Match(stop_only)
