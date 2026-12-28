#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""9판 「크롬 손」 — 나가려는 바꾸기·보내기 요청 하나를 읽는 규칙(표준 라이브러리만, 브라우저를 만지지 않음).

r4 원칙(길 1): 앱이 「이건 괜찮다」 고 스스로 봐주지 않는다. 카드 없이 두는 것은 아래 MEASURERS 에 고정한 바깥 측정 서비스뿐.
- read(...)   : 요청 하나 → 어디로·어떤 방식·작업 이름·하는 일(카드 글자용), 그리고 「조회예요」 를 견줄 지문(forms).
- forms       : 본문·주소·머리글을 **바이트 그대로** 이어 만든 지문. 빼고 견주는 칸은 셋뿐이고 한 번에 한 가지만 뺀다 —
                same(찾는 글·쪽수) / token(위조 방지 표) / num. 글자를 못 읽으면 빼는 것 없이 통째로.
- outside()   : 고정 목록의 측정 서비스인가.
- ad()·by_itself() : 카드 없이 **막을** 광고·추적 요청인가(결정 30 ⑦). 봐주어 보내는 것이 아니다.

요청 본문은 이 안에서 읽고 버린다. 돌려주는 것에 본문·입력한 값은 없다. 저장하는 것은 앱이 준 무작위 열쇠를 섞은 지문(seal)뿐.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import urllib.parse

import browser_rules as rules

READ = {"GET", "HEAD", "OPTIONS"}             # 이 밖의 방식은 이름이 무엇이든 바꾸기·보내기로 본다
HOW = {"POST": "보내기", "PUT": "바꾸기", "PATCH": "바꾸기", "DELETE": "지우기"}
_OVERRIDE = ("x-http-method-override", "x-http-method", "x-method-override")

# ---------------------------------------------------------------- 카드 없이 두는 바깥 측정 서비스: 호스트가 글자 그대로 같을 때만(뒤가 비슷한 이름·하위 이름은 아님)
_ALL, _GOOGLE_AD = r"^/", r"^/(ccm/collect|pagead/|measurement/)"
MEASURERS = {h: _ALL for h in (
    "www.google-analytics.com", "ssl.google-analytics.com", "region1.google-analytics.com", "region1.analytics.google.com", "analytics.google.com", "www.googletagmanager.com",
    "stats.g.doubleclick.net", "googleads.g.doubleclick.net", "ad.doubleclick.net", "www.googleadservices.com", "pagead2.googlesyndication.com", "wcs.naver.com", "bc.ad.daum.net",
    "in.hotjar.com", "metrics.hotjar.io", "content.hotjar.io", "vc.hotjar.io", "bam.nr-data.net", "api.amplitude.com", "api2.amplitude.com", "api.mixpanel.com", "api-js.mixpanel.com",
    "api.segment.io", "sslwidget.criteo.com", "bat.bing.com", "analytics.tiktok.com", *(f"{c}.clarity.ms" for c in "abcdefghijklmnopqrstuvwxyz"))}
MEASURERS.update({"www.google.com": _GOOGLE_AD, "www.google.co.kr": _GOOGLE_AD, "www.facebook.com": r"^/tr/?$"})


def outside(method: str, url: str, page_url: str) -> bool:
    """고정 목록의 측정 서비스로 가는 요청인가. 지금 보는 사이트가 그 서비스 자신이면 아니다."""
    try:
        u = urllib.parse.urlsplit(url)
        return method == "POST" and u.scheme == "https" and u.port in (None, 443) and bool(re.match(MEASURERS.get((u.hostname or "").lower(), r"(?!)"), u.path or "/")) \
            and rules.site_of(url) != rules.site_of(page_url)
    except ValueError:
        return False


# ---------------------------------------------------------------- 카드 없이 **막는** 광고·추적 요청(결정 30 ⑦). 보내 주는 것이 아니라 보내지 않는 것이라 모양으로 가려도 새 나가는 것은 없다
AD_HOSTS = frozenset("""doubleclick.net googlesyndication.com googleadservices.com googletagservices.com adtrafficquality.google adnxs.com adnxs-simple.com rubiconproject.com pubmatic.com openx.net criteo.com criteo.net
casalemedia.com indexww.com amazon-adsystem.com 3lift.com sharethrough.com smartadserver.com adsrvr.org bidswitch.net lijit.com sovrn.com media.net contextweb.com gumgum.com teads.tv taboola.com outbrain.com yieldmo.com
33across.com sonobi.com onetag-sys.com adform.net smilewanted.com seedtag.com unrulymedia.com 360yield.com kargo.com minutemedia-prebid.com snigelweb.com adtelligent.com id5-sync.com liadm.com crwdcntrl.net rlcdn.com
scorecardresearch.com quantserve.com moatads.com doubleverify.com adsafeprotected.com btloader.com adkernel.com admanmedia.com richaudience.com inmobi.com mgid.com rtbhouse.com creativecdn.com a-mo.net
stackadapt.com triplelift.com undertone.com nextmillmedia.com playwire.com intergient.com google-analytics.com hotjar.com hotjar.io clarity.ms""".split())
_AUCTION = re.compile(r"(?i)(^|/)(openrtb2?|prebid[\w-]*|header-?bid(ding|der)?|hb[-_](auction|bid|multi))(\.\w+)?(/|$)")      # 광고 입찰에만 쓰는 말
_BID = re.compile(r"(?i)(^|/)(rtb2?|auctions?|bid-?(requests?|der|ding)|bids?)(\.\w+)?(/|$)")      # 진짜 경매 사이트도 쓰는 말 — 만지지 않은 화면에서 저절로 나온 것만
_TRACK = re.compile(r"(?i)(^|/)(cdn-cgi/rum|_?axiom|_vercel/(insights|speed-insights)|web-?vitals|rum|page-?views?|beacon|telemetry|impressions?|track(\.\w+)*)(/|$)")


def ad(url: str, sites) -> str:
    """누가 만졌든 광고라고 말할 수 있는, 바깥 광고 서버로 가는 요청인가: "광고"(이름난 회사 · 광고 입찰에만 쓰는 주소 꼴) | "". sites = 지금 보는 사이트들(그 안으로 가는 것은 광고로 치지 않음)."""
    try:
        u = urllib.parse.urlsplit(str(url or ""))
        h = (u.hostname or "").rstrip(".").lower()
    except ValueError:
        return ""
    if not h or rules.site_of(url) in sites:
        return ""
    p = h.split(".")
    if any(".".join(p[i:]) in AD_HOSTS for i in range(len(p) - 1)):
        return "광고"
    return "광고" if _AUCTION.search(u.path or "/") else ""


def by_itself(url: str, sites, ping: bool) -> str:
    """열린 뒤 아무도 만지지 않은 화면이 저절로 내는 요청 가운데 여쭙지 않고 막을 것: 다른 사이트로 가는 것 전부, 같은 사이트면 답을 쓰지 않는 신호(sendBeacon)와 이름난 추적 주소만.
    "추적" = 주소가 추적·입찰 꼴이라 뒤에 또 나와도 같은 것으로 볼 것 · "저절로" = 그 밖(뒤에 또 나오면 카드)."""
    site, path = rules.site_of(url), urllib.parse.urlsplit(url).path or "/"
    away = bool(site) and site not in sites
    if _TRACK.search(path) or away and _BID.search(path):
        return "추적"
    return "저절로" if away or ping else ""


def verb(method: str, headers: dict) -> str:
    """실제 방식. GET 에 「사실은 DELETE」 머리글을 붙이는 사이트는 그 방식으로 본다."""
    m = str(method or "GET").upper()
    if m in READ or m == "POST":
        over = next((str(v).strip().upper() for k, v in (headers or {}).items() if str(k).lower() in _OVERRIDE), "")
        if over and over not in READ:
            return over
    return m


# 요청이 하는 일이 「지우기·결제·송금·환불·보내기」 로 보이나 → 카드 글, 그리고 「조회예요」 단추를 두지 않음
_KINDS = (("지우기", r"delete|del|remove|rm|erase|destroy|purge|wipe|clear|drop|trash|withdraw(?:al)?|unregister"), ("결제", r"pay|payment|checkout|purchase|buy|charge"), ("송금", r"transfer|remit(?:tance)?"),
          ("환불", r"refund"), ("발송", r"send|dispatch|submit|publish"))
_KIND_RX = [(k, re.compile(r"(?i)(?<![a-z])(?:" + rx + r")(?:s|ed|ing)?(?![a-z])")) for k, rx in _KINDS]
_KO_KIND = {"결제": "결제", "구매": "결제", "송금": "송금", "이체": "송금", "삭제": "지우기", "탈퇴": "지우기", "보내기": "발송", "발송": "발송", "전송": "발송", "환불": "환불", "취소 확정": "취소"}
_LOOKUP_RX = re.compile(r"(?i)^(list|search|select|get|find|query|view|detail|details|history|count|info|summary)$|(list|search|history|detail|count)$|^(get|select|find|search)(?![a-z])")


_VIEW_NO = re.compile(r"(?i)(?<![a-z])(log ?out|sign ?out|log ?off|cancel(?:led|ing|ation)?|approve|reject|deactivate|disable)(?![a-z])|로그아웃|지우|지움|비우|없애|승인|거절|취소")


def never_open(labels, url: str) -> str:
    """보기 전용 판에서 주소로도 열지 않을 링크인가(걸린 말 | ""). 글자는 「삭제 내역 보기」 처럼 보기만 하는 말이면 괜찮다. 주소는 경로·물음표 뒤까지."""
    for t in labels or []:
        w = rules.judge_label(t) or (not rules.is_view_label(t) and (kind_of("", "", "", [_split(t)]) or (_VIEW_NO.search(_split(rules.norm(t))) or [""])[0]))
        if w:
            return str(w)
    u = urllib.parse.urlsplit(str(url or ""))
    path = _unquote(_unquote(u.path)[0])[0]
    words = [_split(re.sub(r"[-.]", " ", _unquote(x)[0])) for n, v in _pairs(u.query + "&" + u.fragment) for x in (n, v)]
    seg = [_split(re.sub(r"[-.]", " ", x)) for x in path.split("/") if x]
    return kind_of("GET", path, "", words) or next((m[0] for x in seg + words for m in [_VIEW_NO.search(x)] if m), "") or next((w for w in map(rules.danger_word, words) if w), "")


# 카드에서 빼는 것은 꼭 둘(여기 적힌 이름·값만). 애매하면 카드
_FIND = {"q", "query", "keyword", "search", "검색어"}                      # ① 글 찾기 칸
_STATE = {"status", "state"}                                              # ② 상태 거르기 칸과, 그 값으로 올 수 있는 상태 말
_STATE_WORD = re.compile(r"(?i)(cancel|cancell?ed|refund|refunded|pay|paid|payment|취소|취소됨|취소완료|환불|환불됨|환불완료|결제|결제됨|결제완료)")
_PLAIN = {"sort", "order", "orderby", "dir", "lang"}                      # ② 와 함께 있어도 되는 칸
_BARE = re.compile(r"(?i)\s*(delete|del|remove|rm|erase|destroy|purge|wipe|clear|drop|trash|unregister|삭제|지우기|탈퇴)\s*")
_CHANGE = re.compile(r"(?i)(?<![a-z])(update|modify|change|set|save|edit|proc|process|exec|execute|action|act|ajax|api|ok|do|run|write|insert|put|post)(?![a-z])")
_ID_NAME = re.compile(r"(?i)(id|ids|no|nos|num|number|seq|idx|sn|key|code|uid|pk|번호)$")


def risky_url(url: str) -> str:
    """누르기를 켠 판에서 카드로 여쭐 주소인가(걸린 말 | ""). never_open 과 같되 둘만 뺀다.
    ① 찾기·목록 경로에서 글 찾기 칸의 값(「/search?q=결제 오류」), 다른 칸에 그런 말이 없을 때.
    ② 목록·검색·보기 경로에서 status·state 의 값이 취소·환불·결제 상태 말 하나뿐이고, 주소 어디에도 번호나 id 꼴 칸이 없을 때(「/order/list?status=cancel」)."""
    hit = never_open([], url)
    try:
        u = urllib.parse.urlsplit(str(url or ""))
    except ValueError:
        return hit
    if not hit or u.fragment or ";" in u.query or not u.query:
        return hit
    path = _unquote(_unquote(u.path)[0])[0]
    segs = [_split(re.sub(r"[-.]", " ", re.sub(r"\.\w{2,5}$", "", x))).lower().split() for x in path.split("/") if x]
    last = segs[-1][-1] if segs and segs[-1] else ""
    if ";" in path or "%" in path or _CHANGE.search(" ".join(w for x in segs for w in x)):
        return hit
    finding, looking = last in ("list", "search", "find", "목록", "검색"), last in ("list", "search", "find", "view", "목록", "검색", "보기")
    raw = [(x, *(_unquote(y)[0].strip() for y in (x.partition("=")[0], x.partition("=")[2]))) for x in u.query.split("&") if x]
    ids = bool(re.search(r"\d", path)) or any(_ID_NAME.search(n) or n.lower() not in _FIND and re.search(r"\d", v) for _x, n, v in raw)

    def skip(n, v):
        if re.search(r"[;&=|{}()<>%\[\]]", v):               # 칸 하나에 다른 것을 이어 넣은 꼴
            return False
        if n.lower() in _FIND:
            return finding and not (ids and _BARE.fullmatch(v))
        return n.lower() in _STATE and looking and not ids and bool(_STATE_WORD.fullmatch(v)) and all(m.lower() in _STATE | _FIND | _PLAIN for _x, m, _v in raw)
    rest = "&".join(x for x, n, v in raw if not skip(n, v))
    return never_open([], urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, rest, "")))


def _split(t: str) -> str:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(t)).replace("_", " ")


def kind_of(method: str, path: str, op: str, values) -> str:
    """요청이 하는 일(지우기·결제·송금·환불·발송·취소). 그렇게 안 보이면 빈 글."""
    if method == "DELETE":
        return "지우기"
    seg = [_split(x) for x in urllib.parse.unquote(path).split("/") if x]
    lookup = bool(seg) and bool(_LOOKUP_RX.search(re.sub(r"\.\w{2,5}$", "", seg[-1])))
    for t, noun in [(x, True) for x in seg] + [(_split(op), False)] + [(_split(v), False) for v in values]:
        w = rules.danger_word(t)
        k = _KO_KIND.get(w, "") or next((k for k, rx in _KIND_RX if rx.search(t)), "")
        if re.search(r"지우|지움|비우|없애", t):
            k = "지우기"
        if k and not (noun and lookup and k != "지우기"):      # /payment/list 는 결제 목록 보기, /delete/list 는 지우기
            return k
    return ""


# ---------------------------------------------------------------- 본문 읽기
def body_bytes(request: dict):
    """(바이트, 다 읽었나). 파일이 섞였거나 너무 커서 크롬이 안 주면 (b"", False)."""
    parts = request.get("postDataEntries")
    if parts:
        try:
            raw = [x.get("bytes") for x in parts]
            return b"".join(base64.b64decode(x) for x in raw if x), all(raw)
        except (ValueError, AttributeError):
            return b"", False
    t = request.get("postData")
    if t is None:
        return b"", not request.get("hasPostData")
    return str(t).encode("utf-8", "surrogatepass"), "\ufffd" not in str(t)


def _text(b: bytes):
    """(사람이 읽을 글, UTF-8 이었나). 옛 한글(EUC-KR·CP949)은 카드 글자와 낱말 살피기에만 풀어 쓴다."""
    try:
        return b.decode("utf-8"), True
    except UnicodeDecodeError:
        pass
    try:
        return b.decode("cp949"), False
    except UnicodeDecodeError:
        return b.decode("latin-1"), False


def _unquote(raw: str):
    """%XX 한 토막 → (글, UTF-8 이었나)."""
    return _text(urllib.parse.unquote_to_bytes(raw.replace("+", " ")))


def _pairs(t: str) -> list:
    out = []
    for seg in t.split("&"):
        n, _, v = seg.partition("=")
        if seg:
            out.append((_unquote(n)[0], _unquote(v)[0]))
    return out


def _json(t):
    t = str(t).strip()
    if t[:1] in "{[":
        try:
            return json.loads(t)
        except ValueError:
            return None
    return None


MAX_FIELDS = 3000


def fields(text: str, ctype: str, query: str):
    try:
        return _fields(text, ctype, query)
    except (OverflowError, RecursionError):
        return None                                    # 너무 길어 끝까지 못 읽음 = 모르는 것


def _fields(text: str, ctype: str, query: str):
    """본문·주소 뒤를 [(칸 이름, 값)] 으로. 못 읽는 꼴이면 None."""
    out = []

    def walk(name, v, depth=0):
        if len(out) > MAX_FIELDS or depth > 12:
            out.append(("…", None))
            raise OverflowError
        if isinstance(v, dict):
            for k in v:
                walk(f"{name}.{k}", v[k], depth + 1)
        elif isinstance(v, list):
            out.append((name + "#", len(v)))
            for i, x in enumerate(v):
                walk(f"{name}[{i}]", x, depth + 1)
        else:
            j = _json(v) if isinstance(v, str) else None
            if j is not None:
                walk(name + "{}", j, depth + 1)
            else:
                out.append((name, v))
    for k, v in _pairs(query):
        walk("?" + k, v)
    t = text.strip()
    if not t:
        return out
    j = _json(t)
    if j is not None:
        walk("", j)
        return out
    m = re.search(r'boundary="?([^";]+)', ctype, re.I)
    if "multipart/form-data" in ctype.lower() and m:
        for part in text.split("--" + m.group(1))[1:-1]:
            head, _, val = part.partition("\r\n\r\n")
            n = re.search(r'name="([^"]*)"', head)
            if not n or "filename=" in head:
                return None
            walk(n.group(1), val.rstrip("\r\n"))
        return out
    if "=" in t and re.match(r"^[^\s<{]+$", t):
        for k, v in _pairs(t):
            walk(k, v)
        return out
    return None


# ---------------------------------------------------------------- GraphQL
def _gql_ops(doc: str):
    """글 속 작업들 [(종류, 이름, 맨 윗칸들)]. 못 읽으면 None."""
    s = re.sub(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"', '""', doc)
    s = re.sub(r"#[^\n]*", " ", s)
    out, i = [], 0
    while i < len(s):
        k = s.find("{", i)
        if k < 0:
            break
        head = s[i:k].strip(" \t\r\n,")
        depth, j, top, paren = 0, k, "", 0
        while j < len(s):
            c = s[j]
            if c in "([":
                paren += 1
            elif c in ")]":
                paren -= 1
            elif paren == 0 and c == "{":
                depth += 1
            elif paren == 0 and c == "}":
                depth -= 1
                if depth == 0:
                    break
            if depth == 1 and paren == 0:
                top += c if c not in "{}" else " "
            j += 1
        if depth:
            return None
        i = j + 1
        m = re.match(r"^(query|mutation|subscription|fragment)?\s*(\w+)?", head)
        if m.group(1) == "fragment":
            continue
        roots = sorted(set(re.findall(r"(?<![\w@$.])([A-Za-z_]\w*)(?!\s*:)(?![\w])", re.sub(r"@\w+", " ", top))))
        out.append((m.group(1) or "query", m.group(2) or "", ",".join(roots)[:300]))
    return out


def graphql(text: str, ctype: str, path: str, query: str):
    """GraphQL 이 아니면 None. 맞으면 {"name": 화면에 보일 이름, "id": 기억할 이름 | "" }."""
    j = _json(text)
    if j is None and "application/graphql" in ctype.lower():
        j = {"query": text}
    if j is None and "=" in text:
        f = dict(_pairs(text))
        j = f if re.search(r"[{]", f.get("query", "")) else None
    many = j if isinstance(j, list) else [j]
    q0 = dict(_pairs(query))

    def is_op(o):
        return isinstance(o, dict) and (isinstance(o.get("query"), str) and "{" in o["query"] or "operationName" in o
                                        or isinstance((o.get("extensions") or {}) if isinstance(o.get("extensions"), dict) else None, dict) and "persistedQuery" in (o.get("extensions") or {}))
    ops = [o for o in many if is_op(o)]
    if not ops:
        if re.search(r"(^|/)graphql(/|$)", path.lower()) or "{" in q0.get("query", ""):
            return {"name": "", "id": ""}          # GraphQL 주소인데 무슨 작업인지 못 읽음
        return None
    if len(ops) != len(many):
        return {"name": "", "id": ""}
    names, ids, kinds = [], [], []
    for o in ops:
        want = o.get("operationName") if isinstance(o.get("operationName"), str) else ""
        ext = o.get("extensions") if isinstance(o.get("extensions"), dict) else {}
        pq = ext.get("persistedQuery") if isinstance(ext.get("persistedQuery"), dict) else {}
        if isinstance(o.get("query"), str) and o["query"].strip():
            got = _gql_ops(o["query"]) or []
            hit = [x for x in got if x[1] == want] if want else (got if len(got) == 1 else [])
            if len(hit) != 1:
                return {"name": want[:60], "id": ""}
            kind, name, roots = hit[0]
            names.append(name or roots.split(",")[0])
            kinds.append(kind)
            ids.append(f"{kind}:{name}:{roots}:{hashlib.sha256(o['query'].encode('utf-8')).hexdigest()}" if name and kind == "query" else "")
        else:
            names.append(want)
            kinds.append("")
            ids.append(f"saved:{want}:{pq.get('sha256Hash')}" if want and pq.get("sha256Hash") else "")
    return {"name": " · ".join(x for x in names if x)[:80], "id": "|".join(sorted(ids)) if all(ids) else "", "mutation": "mutation" in kinds}


# ---------------------------------------------------------------- 「조회예요」 지문
# 고정된 좁은 이름 목록(칸 이름 끝 토막이 글자 그대로 이것일 때만). 날짜·상태·정렬·개수·번호는 넣지 않는다 — 값이 다르면 다시 카드
_N_SEARCH = set("q kw keyword search searchword searchtext searchkeyword searchvalue srchword srchtext srchkeyword schword schtext schkeyword 검색어 찾는말".split())
_N_PAGE = set("page pageno pagenum pagenumber pageindex currentpage currentpageno curpage 쪽".split())
_NUM_LAST = r"(id|no|num|number|seq|idx|sn|번호)"
_NUM_RX = re.compile(r"^" + _NUM_LAST + r"$|^(order|ord|member|mem|user|item|goods|product|prod|board|bbs|post|article|gift|customer|cust|delivery|shop|store|seller|coupon|notice|주문|회원|상품|선물|고객|배송|글)" + _NUM_LAST + r"$")
# 크롬이 스스로 붙이고 사이트 코드가 못 바꾸는 머리글. 이 밖의 머리글은 값까지 같아야 한다(보낸 화면의 주소 referer 도). 쿠키는 저장소에서 읽어 따로 견준다(cookie_print)
_BROWSER_HEADERS = re.compile(r"^(user-agent|accept-encoding|cookie|content-length|connection|host|upgrade-insecure-requests|dnt|sec-.*|save-data)$")
# 부를 때마다 바뀌는 바깥 측정 도구의 쿠키: 이름이 글자 그대로 이것이고 **동시에** 값이 그 도구의 숫자 꼴일 때만 뺀다(이름만 빌린 명령은 빼지 않음)
_SEP = r"(?:\||%7C|\^|%5E)"
_MEASURE_COOKIES = {"_ga": r"GA1\.\d\.\d+\.\d+", "_gid": r"GA1\.\d\.\d+\.\d+", "_gat": r"1", "_fbp": r"fb\.\d\.\d+\.\d+", "_gcl_au": r"1\.1\.\d+\.\d+",
                    "_clsk": rf"[0-9a-z]{{5,12}}{_SEP}\d{{13}}{_SEP}\d+{_SEP}[01]{_SEP}[a-z]\.clarity\.ms(?:/|%2F)collect", "wcs_bt": r"s_[0-9a-f]{8,16}:\d{10}"}
_GA4_NAME = re.compile(r"_ga_[A-Z0-9]{8,12}")       # GA4 는 이름에 측정 번호가 붙음
_GA4_VALUE = r"GS1\.\d(\.\d+){7}|GS2\.\d\.s\d+(\$[a-z]\d+)+"
# 부를 때마다 바뀌는 위조 방지 표. 이름이 이것이고 **동시에** 값이 긴 무작위 꼴일 때만. token·key·nonce 같은 넓은 이름과 화면 상태를 담는 __VIEWSTATE 는 넣지 않는다
_N_FORGERY = re.compile(r"^x?(csrf|xsrf)(middleware)?(token)?$|^requestverificationtoken$")
_WORDS_RX = re.compile(r"(?i)delete|remove|erase|purge|wipe|clear|cancel|refund|transfer|remit|payment|purchase|send|submit|list|select|update|insert|order|admin")


def _random(x: str) -> bool:
    """긴 무작위 꼴인가: 스무 자 넘고, 글자·숫자가 잘게 섞였고, 읽히는 말이 없음. 애매하면 아니다(그대로 견줌)."""
    if len(x) < 20 or not re.fullmatch(r"[A-Za-z0-9+/=_\-.:%]+", x) or len(re.findall(r"[A-Za-z]", x)) < 4 or len(set(x)) < 10 or (len(x) <= 200 and _WORDS_RX.search(x)):
        return False
    if re.fullmatch(r"[0-9a-fA-F]{32,}|[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", x):
        return len(re.findall(r"\d+", x)) >= 4       # 흔한 십육진 표·UUID
    bits = re.findall(r"[A-Z]?[a-z]+|[A-Z]+|\d+", x)
    ones = sum(len(b) == 1 for b in bits) / max(1, len(bits))             # 무작위 글은 한 글자 토막이 많고, 사람이 지은 이름은 거의 없다
    return len(re.findall(r"\d+", x)) >= 2 and sum(map(len, bits)) / max(1, len(bits)) <= 3.4 and ones >= 0.2


def _leaf(name: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", name.lower())


def _forgery(name: str, v) -> bool:
    return isinstance(v, str) and bool(_N_FORGERY.match(re.sub(r"[^0-9a-z]", "", name.lower()))) and _random(v.strip())


def _role(name: str, v) -> str:
    """칸 하나의 쓰임: same(찾는 글·쪽수) · token · num · 빈 글(그대로 견줌). 조금이라도 이상하면 빈 글."""
    n, x = _leaf(name), str("" if v is None else v)
    if isinstance(v, (bool, float)) or v is None:
        return ""
    if n in _N_PAGE:
        return "same" if re.fullmatch(r"\d{1,6}", x) else ""
    if n in _N_SEARCH:
        ok = isinstance(v, str) and len(x) <= 200 and not re.search(r"[\x00-\x1f\x7f\ufffd]|^\s*[{\[<]", x) and not kind_of("", "", "", [x])
        return "same" if ok else ""
    if _forgery(name, v):
        return "token"
    return "num" if _NUM_RX.match(n) and re.fullmatch(r"\d{1,20}", x) and int(x) > 0 else ""


def _uniq(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("같은 칸이 두 번")
    return d


_TOK = re.compile(r'\s*("(?:[^"\\]|\\.)*"|-?\d[\d.eE+\-]*|true|false|null|[{}\[\],:])')


def _json_parts(t: str, at: str):
    """JSON 글을 [글자 그대로 | (칸, 이름, 값, 글자 그대로)] 토막으로. 이상하면 None."""
    try:
        json.loads(t, object_pairs_hook=_uniq)
    except (ValueError, RecursionError):
        return None
    out, stack, key, last, pos = [], [], None, 0, 0
    while True:
        m = _TOK.match(t, pos)
        if not m:
            break
        x, a, pos = m.group(1), m.start(1), m.end()
        if x in "{[":
            stack.append(x)
            key = None
        elif x in "}]":
            stack.pop()
            key = None
        elif x == ",":
            key = None
        elif x != ":":
            if stack and stack[-1] == "{" and key is None and re.match(r"\s*:", t[pos:pos + 40]):
                key = json.loads(x)
            elif key is not None:
                out += [t[last:a], (at + key, key, json.loads(x), x)]
                last, key = pos, None
    return out + [t[last:]]


def _form_parts(t: str, at: str) -> list:
    """a=1&b=2 를 토막으로(풀기 전 글자 그대로). 이름·값이 UTF-8 로 안 풀리거나 같은 이름이 두 번이면 그 칸은 그대로 견줌."""
    segs = t.split("&")
    names = [_unquote(x.partition("=")[0]) for x in segs]
    out = []
    for i, (seg, (n, ok)) in enumerate(zip(segs, names)):
        raw, eq, v = seg.partition("=")
        val, ok2 = _unquote(v)
        out.append(("&" if i else "") + raw + eq)
        out.append((at + n, re.sub(r"^.*\.", "", n), val, v) if ok and ok2 and eq and [x[0] for x in names].count(n) == 1 else v)
    return out


def _multi_parts(t: str, mark: str):
    """크롬이 만든 multipart(칸 사이 표시만 매번 다름)."""
    ps = t.split("--" + mark)
    if len(ps) < 3 or ps[0] or ps[-1] not in ("--\r\n", "--"):
        return None
    heads = [p.partition("\r\n\r\n") for p in ps[1:-1]]
    ns = [re.fullmatch(r'\r\nContent-Disposition: form-data; name="([^"]*)"', h[0]) for h in heads]
    keys = [m and m.group(1) for m in ns]
    out = []
    for k, (h, _, v) in zip(keys, heads):
        out.append("\x00--" + h + "\r\n\r\n")
        out.append((k, k, v[:-2], v[:-2]) if k is not None and v.endswith("\r\n") and keys.count(k) == 1 else v)
    return out


def _sha(v) -> str:
    return hashlib.sha256(v if isinstance(v, bytes) else json.dumps(v, ensure_ascii=True, sort_keys=True).encode("ascii")).hexdigest()


MULTI_RX = re.compile(r"^multipart/form-data;\s*boundary=(-{2,}WebKitFormBoundary[0-9A-Za-z]{16})$")


def _forms(site, method, path, query, h: dict, body: bytes, extra) -> tuple:
    """({"same":…, "token":…, "num": {칸: …}}, 번호 칸들). 지문은 이 프로세스 안에서만 쓰고 저장할 때는 seal 로 한 번 더 섞는다."""
    ctype = h.get("content-type", "")
    text, utf8 = _text(body)
    m = MULTI_RX.match(ctype)
    parts = None
    if utf8 and body:
        parts = _multi_parts(text, m.group(1)) if m else _json_parts(text, "") if text.lstrip()[:1] in ("{", "[") else _form_parts(text, "") if re.match(r"^[^\s<{]+=[^\s<]*$", text) else None
    if m and parts is not None:
        ctype = "multipart/form-data; boundary=*"
    segs = path.split("/")
    num_at = [i for i, x in enumerate(segs) if re.fullmatch(r"\d{1,20}", x)]
    where = [x for i, x in enumerate(segs) for x in ("/", ("주소의 번호", "id", x, x) if [i] == num_at else x)]
    cells = where + ["\x00?"] + (_form_parts(query, "?") if query else []) + ["\x00H"]
    for k, v in sorted((k, v) for k, v in h.items() if k != "content-type" and not _BROWSER_HEADERS.match(k)):
        if k == "referer":                         # 보낸 화면의 주소: 물음표 뒤의 찾는 글·쪽수만 본문과 같은 규칙으로
            a, q, b = v.partition("?")
            cells += [k + ":", a, q] + (_form_parts(b, "@?") if q else [])
            continue
        cells += [k + ":", ("@" + k, k, v, v) if _forgery(k, v) else v]
    cells += ["\x00B"] + (parts if parts is not None else [_sha(body)])
    base = [site, method, ctype, extra]

    def fp(role, only=None):
        return _sha(base + [role] + [["*", c[0], c[3][:1] == '"'] if isinstance(c, tuple) and _role(c[1], c[2]) == role and (only is None or c[0] == only) else c[3] if isinstance(c, tuple) else c for c in cells])
    nums = [c[0] for c in cells if isinstance(c, tuple) and not c[0].startswith("@") and _role(c[1], c[2]) == "num"]
    return {"same": fp("same"), "token": fp("token"), "num": {n: fp("num", n) for n in nums[:12]}}, nums


def cookie_print(cookies) -> str:
    """그 주소로 실릴 쿠키 전부의 지문(이름·값·자리). 하나라도 바뀌거나 늘거나 줄면 달라진다."""
    out = []
    for c in cookies:
        n, v = str(c.get("name") or ""), str(c.get("value") or "")
        rx = _MEASURE_COOKIES.get(n) or (_GA4_VALUE if _GA4_NAME.fullmatch(n) else "")
        if not (rx and re.fullmatch(rx, v)):
            out.append([n, v, str(c.get("domain") or ""), str(c.get("path") or "")])
    return _sha(sorted(out))


def _cell(v) -> str:
    return hashlib.sha256(_SALT + str(v).encode("utf-8")).hexdigest()


def other_id(cells: dict, ids) -> bool:
    """버튼에 달린 번호(이름이 같은 칸)와 다른 번호가 실렸나. 요청의 값은 지문으로만 견준다."""
    want: dict = {}
    for n, v in ids:
        want.setdefault(_leaf(n), set()).add(_cell(v))
    return any(k in cells and cells[k] not in v for k, v in want.items())


def seal(key: str, form: str) -> str:
    """저장하는 지문: 대화마다 무작위로 지은 열쇠를 섞는다."""
    return hmac.new(key.encode("ascii"), form.encode("ascii"), hashlib.sha256).hexdigest()[:40]


def known(forms, book, cookies: str) -> bool:
    """「조회예요」 하신 것과 같은가(쿠키까지). book = [(열쇠, {지문}, 번호 칸 이름 | "", 쿠키 지문)]."""
    if not forms or not cookies:
        return False
    for key, prints, num, ck in book:
        if seal(key, cookies) != ck:
            continue
        if {seal(key, forms["same"]), seal(key, forms["token"])} & prints or num and num in forms["num"] and seal(key, forms["num"][num]) in prints:
            return True
    return False


OP_RX = re.compile(r"(?i)(^|[.\[\]{}?_\-])(cmd|command|action|act|mode|method|op|oper|operation|func|function|task|job|proc|process|service|svc|event)$")
_SALT = secrets.token_bytes(16)


def read(method: str, url: str, headers: dict, request: dict, typed=()) -> dict:
    """{"method","how","kind","site","path","op","forms","num","sig","addr"} — 본문·입력값 없음.
    forms=None 이면 「조회예요」 로 기억할 수 없는 요청. num = 카드에서 고를 수 있는 번호 칸. sig = 이 요청 그대로. addr = 닫으신 것을 알아볼 단위(사이트+주소+방식+작업 이름)."""
    u = urllib.parse.urlsplit(url)
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    ctype = h.get("content-type", "")
    body, whole = body_bytes(request)
    text, utf8 = _text(body)
    site, path = rules.host_key(url), u.path or "/"
    fs = fields(text, ctype, u.query) if whole else None
    out = {"method": method, "how": HOW.get(method, "보내기"), "kind": kind_of(method, _unquote(path)[0], "", []), "site": site, "path": path, "op": "", "forms": None, "num": "",
           "sig": hashlib.sha256(_SALT + json.dumps([method, url]).encode("ascii") + body).hexdigest() if whole else secrets.token_hex(16)}
    out["cells"] = {}
    for n, v in fs or []:
        k = _leaf(re.split(r"[.\[{}?]", re.sub(r"[\]}]+$", "", n))[-1])
        if re.fullmatch(r"\d{1,20}", str(v)):
            out["cells"][k] = _cell(v)
    vals = [str(v) for n, v in fs or [] if v is not None and _leaf(re.split(r"[.\[{}?]", re.sub(r"[\]}]+$", "", n))[-1]) not in _N_SEARCH]
    flags = [_split(re.split(r"[.\[{}?]", n)[-1]) for n, v in fs or [] if str(v).strip().lower() in ("true", "1", "y", "yes")]      # del_yn=Y 처럼 이름이 할 일이고 값이 「예」
    g = graphql(text, ctype, path, u.query) if whole else None
    op = extra = ""
    if g is not None:
        op, extra = g["name"], g["id"]
        out["kind"] = out["kind"] or kind_of("", "", g["name"], []) or ("바꾸기" if g.get("mutation") else "")
        vals = [str(v) for n, v in fs or [] if v is not None and ".variables" in "." + n]
    else:
        op = next((str(v) for n, v in fs or [] if isinstance(v, str) and OP_RX.search(n) and re.fullmatch(r"[A-Za-z][\w.\-]{1,39}", v)), "")
    out["op"] = "" if op in typed else op                        # 사용자이 넣은 글이 작업 이름으로 적히지 않게(글자 수 상관없이)
    out["addr"] = hashlib.sha256(_SALT + json.dumps([site, method, re.sub(r"\d+", "#", path), op]).encode("ascii")).hexdigest()
    out["kind"] = out["kind"] or kind_of("", "", "", flags + [v for v in vals if len(v) <= 200 and v not in typed])
    if out["kind"] == "지우기":
        out["how"] = "지우기"
    elif out["kind"] in ("결제", "송금", "환불", "발송", "취소"):
        out["how"] = out["kind"]
    if whole and not out["kind"] and not (g is not None and not extra):
        out["forms"], nums = _forms(site, method, path, u.query, h, body, extra)
        # 번호 칸이 꼭 하나이고, 본문을 읽었고, 주소·칸 이름·값 어디에도 되돌릴 수 없는 말이 없을 때만 「번호만 다른 것도」 를 둔다
        words = [_split(re.sub(r"\.\w{2,5}$", "", x)) for x in _unquote(path)[0].split("/")] + [_split(x) for n, v in fs or [] for x in (n, "" if v is None else v)] + [_split(op)]
        if len(nums) == 1 and fs is not None and utf8 and not any(kind_of("", "", "", [w]) or rules.danger_word(w) for w in words):
            out["num"] = nums[0]
    return out
