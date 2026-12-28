#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 web_search — 키 없는 웹 검색(빙 → 다음 → DuckDuckGo) + 고른 주소 본문 글 읽기(읽기 전용).

사용: python web_search.py [--order bing,daum,ddg] [--bing-base https://www.bing.com/search]
                           [--daum-base https://search.daum.net/search]
                           [--base https://html.duckduckgo.com/html/] [--lite-base https://lite.duckduckgo.com/lite/]
                           [--timeout 20] [--max-chars 4000]

검색 순서(--order, 기본 bing,daum,ddg). 한 곳이 상태 200 이 아니거나·결과 0개·연결 실패면 다음 곳으로 넘어간다.
- 빙: GET --bing-base?q=..&setlang=ko&cc=KR&adlt=off(세이프서치 끔). li.b_algo 의 h2 a · .b_caption p.
      빙 주소 변환 링크(bing.com/ck/a?..&u=a1<base64url>)는 원래 주소로 풀고, 그 밖의 bing.com 자기 링크는 뺀다.
- 다음: GET --daum-base?w=tot&q=.. 웹문서 묶음(c-doc-web 안 c-title·c-contents-desc, 또는 옛 모양
      ul.c-list-basic li · div.wrap_cont 안 div.item-title a / a.f_link_b · p.desc / .item-contents).
- DDG: --base 에 폼 POST(q, kl=kr-kr), 200 이 아니거나 0개면 --lite-base 에 같은 POST 한 번.
요청 머리말은 세 곳 모두 브라우저 모양(UA · Accept · Accept-Language), 쿠키 저장·로그인 없음.
그곳 실패로 보고 다음 곳으로: 200 아님 · 0개 · 연결 실패(DNS 포함) · 리다이렉트 너무 많음/갈 곳 없음 · 파서 등 예상 못 한 오류.
결과 0개: 세 곳 모두 200 일 때만 「결과가 없습니다」, 실패가 섞였으면 「검색 결과를 받지 못했습니다(빙 N · 다음 N · DDG N)」.
검색 사이트가 내부망 등 열면 안 되는 주소로 리다이렉트하면 다음 곳으로 넘어가지 않고 멈춘다.
망가진 주소 줄은 그 줄만 버림. 악성 겹 HTML 대비 깊이(MAX_DEPTH)·묶음 수(MAX_CANDIDATES)·찾기 방문(FIND_VISITS) 상한.

주소 안전 검사(검색 세 곳·fetch_url 모두, 리다이렉트마다 다시) — 검색 기준 주소도 예외가 아니다:
- http/https 만(file://·ftp:// 등 거부)
- localhost·*.localhost 이름 거부
- DNS 로 풀린 IP 가 하나라도 공인 주소가 아니면 거부(127/8·10/8·172.16/12·192.168/16·169.254/16·0.0.0.0·::1·사설 IPv6 등)
- 검사한 IP 로 바로 접속(검사 뒤 DNS 가 바뀌는 수법 방지), https 는 원래 이름으로 인증서 확인
- 본문 MAX_BYTES 상한
시험 전용 장치: 환경변수 CHASEONU_TEST_FAKE_SEARCH_ORIGIN 이 정확히 「http://127.0.0.1:<포트>」 일 때만 그 출처 하나를
가짜 검색 서버로 보고 내부 주소 검사를 건너뛴다(접속은 127.0.0.1 고정). DDG 기준 주소(--base)를 같은 꼴로
적어 둔 옛 시험 설정에서도 그 출처 하나만 그렇게 본다. 그 밖의 인수·config 로는 켤 수 없고,
다른 모양의 값(다른 IP·이름·https·경로 붙은 값)은 무시한다.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import html
import http.client
import ipaddress
import os
import re
import socket
import ssl
import sys
import urllib.parse
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5
ENGINE_SEC = 7
REFUSE = ("열 수 없는 주소입니다(내부망·이 컴퓨터·http/https 아닌 주소는 열지 않습니다). "
          "본부장님이 직접 말씀하신 집·회사 기계 주소면 browser_open 으로 여세요.")
# 검색 요청 머리말(세 곳 공통, 브라우저 모양)
SEARCH_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
ACCEPT_LANG = "ko-KR,ko;q=0.9,en;q=0.8"
ENGINES = ("bing", "daum", "ddg")
DEFAULT_ORDER = list(ENGINES)
ENGINE_LABEL = {"bing": "빙", "daum": "다음", "ddg": "DDG"}
DEFAULT_BING = "https://www.bing.com/search"
DEFAULT_DAUM = "https://search.daum.net/search"
TEST_ORIGIN_ENV = "CHASEONU_TEST_FAKE_SEARCH_ORIGIN"
_TEST_ORIGIN_RX = re.compile(r"http://127\.0\.0\.1:([0-9]{4,5})")


class Blocked(Exception):
    pass


def origin_of(u: urllib.parse.SplitResult) -> tuple:
    port = u.port or (443 if u.scheme == "https" else 80)
    return (u.scheme, (u.hostname or "").lower(), port)


def ip_ok(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if not ip.is_global:
        return False
    if ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_private or ip.is_unspecified:
        return False
    return True


class Body(bytes):
    """본문. 쓰는 법은 bytes 그대로이고 cut 만 더 있다: "" 끝까지 받음 · "short" 알려 준 길이보다 짧게 끊김 · "max" 상한에서 일부러 멈춤 · "open" 길이를 안 알려 줘 끝까지인지 알 수 없음.
    웹 검색은 cut 을 보지 않고 받은 데까지 보여 준다. (chunked 가 도중에 끊기면 http.client 가 IncompleteRead 를 낸다)"""
    cut = ""


class Fetcher:
    """주소 검사·IP 고정·리다이렉트 재검사·크기 상한 공용 접속기.
    이 기본형은 base_url 과 같은 출처 하나를 검사 예외로 둔다 — comfy_hands 의 내려받기 허용 출처(시험용 가짜
    내려받기 서버) 용도로만 남겨 둔 것이고, web_search 는 쓰지 않는다(아래 SearchFetcher)."""

    def __init__(self, base_url: str, timeout: float):
        self.base = urllib.parse.urlsplit(base_url)
        self.base_origin = origin_of(self.base)
        self.timeout = timeout

    def _exempt(self, scheme: str, host: str, port: int):
        """검사 예외면 (접속 고정값) 을, 아니면 False. 기본형: base_url 과 같은 출처 → None(이름으로 접속)."""
        if (scheme, host, port) == self.base_origin:
            return None
        return False

    def check(self, url: str):
        """(split, 접속할 (family, IP)) 를 돌려주거나 Blocked."""
        try:
            u = urllib.parse.urlsplit(url.strip())
        except ValueError:
            raise Blocked("bad_url")
        if u.scheme not in ("http", "https"):
            raise Blocked("scheme")
        try:
            host = (u.hostname or "").lower().rstrip(".")
            port = u.port or (443 if u.scheme == "https" else 80)
        except ValueError:
            raise Blocked("port")
        if not host:
            raise Blocked("no_host")
        if u.username or u.password:
            raise Blocked("userinfo")
        ex = self._exempt(u.scheme, host, port)
        if ex is not False:
            return u, ex
        if host == "localhost" or host.endswith(".localhost") or host.endswith(".local") \
                or host in ("localhost.localdomain", "ip6-localhost", "ip6-loopback"):
            raise Blocked("localhost")
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError, OSError):
            raise Blocked("dns")
        ips = [(fam, sa[0]) for fam, _t, _p, _c, sa in infos]
        if not ips:
            raise Blocked("dns")
        for _fam, ip in ips:
            if not ip_ok(ip):
                raise Blocked("private_ip")
        return u, ips[0]

    def _conn(self, u, pinned):
        port = u.port or (443 if u.scheme == "https" else 80)
        host = u.hostname
        if pinned is None:
            if u.scheme == "https":
                return http.client.HTTPSConnection(host, port, timeout=self.timeout)
            return http.client.HTTPConnection(host, port, timeout=self.timeout)
        _fam, ip = pinned
        timeout = self.timeout

        class Pinned(http.client.HTTPConnection):
            def connect(self):
                self.sock = socket.create_connection((ip, port), timeout)

        class PinnedTLS(http.client.HTTPSConnection):
            def connect(self):
                raw = socket.create_connection((ip, port), timeout)
                ctx = ssl.create_default_context()
                self.sock = ctx.wrap_socket(raw, server_hostname=host)

        if u.scheme == "https":
            return PinnedTLS(host, port, timeout=timeout)
        return Pinned(host, port, timeout=timeout)

    def _request(self, method: str, url: str, body: bytes | None = None, extra_headers: dict | None = None,
                 accept: str = "text/html,text/plain;q=0.9,*/*;q=0.1"):
        """get·post 공통. 리다이렉트를 손으로 따라가며 매 단계 check() 다시 → IP 고정 접속(_conn) → MAX_BYTES 상한.
        301·302·303 은 GET(본문 없이)으로, 307·308 은 같은 방법·같은 본문으로 따라간다.
        (최종 주소, 상태, content-type, 본문)"""
        cur = url
        for hop in range(MAX_REDIRECTS + 1):
            try:
                u, pinned = self.check(cur)
            except Blocked as e:
                if hop:   # 리다이렉트로 받은 주소가 검사에 걸림(첫 주소와 구분 — 이유는 args[0] 그대로)
                    raise Blocked(e.args[0] if e.args else "blocked", "redirect")
                raise
            conn = self._conn(u, pinned)
            path = u.path or "/"
            if u.query:
                path += "?" + u.query
            headers = {"User-Agent": UA, "Accept": accept, "Accept-Language": ACCEPT_LANG}
            if method == "POST":
                headers.update(extra_headers or {})
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            try:
                conn.request(method, path, body=body if method == "POST" else None, headers=headers)
                r = conn.getresponse()
                if r.status in (301, 302, 303, 307, 308):
                    loc = r.getheader("Location") or ""
                    r.read(65536)
                    if not loc:
                        raise Blocked("redirect_no_location")
                    cur = urllib.parse.urljoin(cur, loc)
                    if r.status in (301, 302, 303):
                        method, body = "GET", None
                    continue
                data = r.read(MAX_BYTES + 1)
                out, size = Body(data[:MAX_BYTES]), str(r.getheader("Content-Length") or "").strip()      # 길이는 압축된 채로 센 값이고 여기서도 풀지 않은 채로 받으므로 그대로 견준다
                out.cut = "max" if len(data) > MAX_BYTES else "" if r.chunked else ("short" if len(data) < int(size) else "") if size.isdigit() else "open"
                return cur, r.status, (r.getheader("Content-Type") or "").lower(), out
            finally:
                conn.close()
        raise Blocked("too_many_redirects")

    def get(self, url: str, accept: str | None = None):
        """리다이렉트를 손으로 따라가며 매번 검사. (최종 주소, 상태, content-type, 본문)
        accept 를 주면(검색) 그 Accept 머리말로, 안 주면(fetch_url) 예전 그대로."""
        if accept:
            return self._request("GET", url, accept=accept)
        return self._request("GET", url)

    def post(self, url: str, form: dict):
        """폼(application/x-www-form-urlencoded) POST. 검사·IP 고정·크기 상한·리다이렉트는 get() 과 같은 _request.
        Referer·Origin 은 보내는 주소 자기 출처(html 이면 https://html.duckduckgo.com, lite 면 https://lite.duckduckgo.com)
        — 브라우저가 그 페이지의 검색 칸에서 보낼 때와 같은 모양이라 봇 확인에 덜 걸린다."""
        u = urllib.parse.urlsplit(url.strip())
        origin = f"{u.scheme}://{u.netloc}"
        body = urllib.parse.urlencode(form).encode("utf-8")
        return self._request("POST", url, body, {"Referer": origin + "/", "Origin": origin}, accept=SEARCH_ACCEPT)


def test_origin_from_env(value: str | None = None):
    """시험 전용 가짜 검색 서버 출처. 값이 정확히 http://127.0.0.1:<1024~65535> 일 때만 (scheme, host, port),
    그 밖(비었거나·다른 IP·이름·https·경로·꼬리 붙은 값)은 None — 운영에는 이 환경변수가 없다."""
    v = os.environ.get(TEST_ORIGIN_ENV, "") if value is None else value
    m = _TEST_ORIGIN_RX.fullmatch(v or "")
    if not m:
        return None
    port = int(m.group(1))
    if not 1024 <= port <= 65535:
        return None
    return ("http", "127.0.0.1", port)


class SearchFetcher(Fetcher):
    """web_search 전용 접속기 — 검색 기준 주소(빙·다음·DDG)도 출처 예외가 없다.
    모든 주소가 check()(스킴·이름·공인 IP)·IP 고정·리다이렉트마다 재검사·MAX_BYTES 를 거친다.
    예외는 시험 전용 test_origin(test_origin_from_env 로 걸러진 http://127.0.0.1:<포트> 하나) 뿐이고,
    그때도 접속은 127.0.0.1 로 고정한다."""

    def __init__(self, timeout: float, test_origin: tuple | None = None):
        self.timeout = timeout
        ok = test_origin is not None and test_origin_from_env("%s://%s:%d" % test_origin) == tuple(test_origin)
        self.test_origin = tuple(test_origin) if ok else None

    def _exempt(self, scheme: str, host: str, port: int):
        if self.test_origin is not None and (scheme, host, port) == self.test_origin:
            return (socket.AF_INET, "127.0.0.1")
        return False


# ---------------------------------------------------------------------------
# HTML → 글
# ---------------------------------------------------------------------------
class TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "head", "iframe", "object"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "header",
             "footer", "blockquote", "pre", "ul", "ol", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag in self.SKIP:
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self.skip:
            return
        self.out.append(data)

    def text(self):
        t = "".join(self.out)
        t = re.sub(r"[ \t\r\f\v]+", " ", t)
        t = re.sub(r"\n\s*\n+", "\n", t)
        return t.strip()


def html_to_text(body: bytes, ctype: str):
    m = re.search(r"charset=([\w-]+)", ctype)
    enc = m.group(1) if m else None
    if not enc:
        m2 = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I)
        enc = m2.group(1).decode("ascii", "ignore") if m2 else "utf-8"
    try:
        s = body.decode(enc, errors="replace")
    except LookupError:
        s = body.decode("utf-8", errors="replace")
    if "html" not in ctype and not re.search(r"<html|<body|<p[\s>]", s[:5000], re.I):
        return "", s.strip()
    p = TextExtractor()
    try:
        p.feed(s)
        p.close()
    except Exception:
        pass
    return re.sub(r"\s+", " ", p.title).strip(), p.text()


class DDGParser(HTMLParser):
    """html.duckduckgo.com 결과: a.result__a(제목·주소) 와 .result__snippet(요약)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results = []
        self.cur = None
        self.depth = 0

    VOID = {"img", "br", "hr", "input", "meta", "link", "wbr", "source", "area", "col", "embed"}

    def handle_starttag(self, tag, attrs):
        if self.cur:
            if tag not in self.VOID:
                self.depth += 1
            return
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "a" and "result__a" in cls:
            self.results.append({"title": "", "url": a.get("href") or "", "snippet": ""})
            self.cur, self.depth = "title", 1
        elif "result__snippet" in cls and self.results:
            self.cur, self.depth = "snippet", 1

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if self.cur and tag not in self.VOID:
            self.depth -= 1
            if self.depth <= 0:
                self.cur = None

    def handle_data(self, data):
        if self.cur and self.results:
            self.results[-1][self.cur] += data


class LiteParser(DDGParser):
    """lite.duckduckgo.com/lite/ 결과: 표 안 a.result-link(제목·주소) 와 td.result-snippet(요약)."""

    def handle_starttag(self, tag, attrs):
        if self.cur:
            if tag not in self.VOID:
                self.depth += 1
            return
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "a" and "result-link" in cls:
            self.results.append({"title": "", "url": a.get("href") or "", "snippet": ""})
            self.cur, self.depth = "title", 1
        elif "result-snippet" in cls and self.results:
            self.cur, self.depth = "snippet", 1


def clean_ddg_url(href: str) -> str:
    href = html.unescape(href or "")
    if href.startswith("//"):
        href = "https:" + href
    u = urllib.parse.urlsplit(href)
    if u.hostname and u.hostname.endswith("duckduckgo.com") and u.path.startswith("/l/"):
        q = urllib.parse.parse_qs(u.query)
        if q.get("uddg"):
            return q["uddg"][0]
    return href


# ---------------------------------------------------------------------------
# 빙·다음 결과: 작은 트리로 만들어 묶음 단위로 고른다(표준 라이브러리만)
# ---------------------------------------------------------------------------
# 악성·망가진 HTML 이 시간을 잡아먹지 않게(2MB 안에서도 몇 초 안에 끝나게) 거는 상한
MAX_DEPTH = 256          # 트리 겹 깊이 — 넘는 태그는 지금 자리에 붙이고 더 들어가지 않음
CLOSE_WALK = 16          # 닫지 않은 <li>·<p> 를 찾아 올라가는 칸 수
FIND_VISITS = 5000       # 묶음 하나 안에서 찾기·글 모으기 때 보는 마디 수
MAX_CANDIDATES = 40      # 검색처 한 곳에서 살펴보는 결과 묶음 수
TEXT_MAX = 2000          # 마디 하나에서 모으는 글자 수


class Node:
    __slots__ = ("tag", "attrs", "kids", "parent")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.kids, self.parent = tag, attrs, [], parent

    def cls(self):
        return (self.attrs.get("class") or "").split()

    def iter(self, limit=None):
        st, seen = [self], 0
        while st:
            n = st.pop()
            yield n
            seen += 1
            if limit is not None and seen >= limit:
                return
            st.extend(k for k in reversed(n.kids) if isinstance(k, Node))

    def find(self, pred, limit=FIND_VISITS):
        for n in self.iter(limit):
            if n is not self and pred(n):
                return n
        return None

    def top_level(self, pred, cap=MAX_CANDIDATES):
        """pred 에 맞는 마디를 문서 순서로, 맞은 마디 안쪽은 내려가지 않고(겹친 묶음은 한 번만), cap 개까지. 선형."""
        out, st = [], [self]
        while st and len(out) < cap:
            n = st.pop()
            if n is not self and pred(n):
                out.append(n)
                continue
            st.extend(k for k in reversed(n.kids) if isinstance(k, Node))
        return out

    def text(self, limit=FIND_VISITS):
        out, st, seen, size = [], [self], 0, 0
        while st and seen < limit and size < TEXT_MAX:
            n = st.pop()
            seen += 1
            if isinstance(n, str):
                out.append(n)
                size += len(n)
            elif n.tag not in ("script", "style", "template") or n is self:
                st.extend(reversed(n.kids))
        return re.sub(r"\s+", " ", "".join(out)[:TEXT_MAX]).strip()


class TreeBuilder(HTMLParser):
    """작은 트리 만들기. 열린 태그를 스택과 이름별 개수로 들고 있어 닫는 태그 처리가 선형(닫히지 않은 겹 태그·
    엉뚱한 닫는 태그가 많아도 제곱으로 늘지 않음). 깊이는 MAX_DEPTH 까지만."""
    VOID = {"img", "br", "hr", "input", "meta", "link", "wbr", "source", "area", "col", "embed", "base", "param",
            "track"}
    SELF_CLOSE = {"p": ("p",), "li": ("li",), "dt": ("dt", "dd"), "dd": ("dt", "dd"), "tr": ("tr",),
                  "td": ("td", "th"), "th": ("td", "th"), "option": ("option",)}
    SCOPE = {"ul", "ol", "table", "div", "section", "article", "c-doc-web", "c-card", "dl", "select"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.stack = [self.root]
        self.open = {}

    def _pop(self):
        n = self.stack.pop()
        self.open[n.tag] -= 1
        return n

    def handle_starttag(self, tag, attrs):
        closes = self.SELF_CLOSE.get(tag)
        if closes and any(self.open.get(c) for c in closes):
            # 닫지 않은 <li>·<p> 가 이어지면 앞 것을 닫는다(가장 가까운 묶음 안에서만, CLOSE_WALK 칸까지)
            for i in range(len(self.stack) - 1, max(0, len(self.stack) - 1 - CLOSE_WALK), -1):
                n = self.stack[i]
                if n.tag in self.SCOPE:
                    break
                if n.tag in closes:
                    while len(self.stack) > i:
                        self._pop()
                    break
        parent = self.stack[-1]
        node = Node(tag, {k: (v or "") for k, v in attrs}, parent)
        parent.kids.append(node)
        if tag not in self.VOID and len(self.stack) < MAX_DEPTH:
            self.stack.append(node)
            self.open[tag] = self.open.get(tag, 0) + 1

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].kids.append(Node(tag, {k: (v or "") for k, v in attrs}, self.stack[-1]))

    def handle_endtag(self, tag):
        if not self.open.get(tag):
            return   # 열린 적 없는 닫는 태그는 바로 무시
        while len(self.stack) > 1:
            if self._pop().tag == tag:
                return

    def handle_data(self, data):
        self.stack[-1].kids.append(data)


def build_tree(body: bytes):
    tb = TreeBuilder()
    try:
        tb.feed(body.decode("utf-8", errors="replace"))
        tb.close()
    except Exception:
        pass
    return tb.root


def has_cls(tag, c):
    return lambda n: (tag is None or n.tag == tag) and c in n.cls()


def decode_bing_ck(href: str) -> str:
    """빙 주소 변환 링크 bing.com/ck/a?..&u=a1<base64url> → 원래 http/https 주소. 못 풀면 받은 링크 그대로."""
    try:
        u = urllib.parse.urlsplit(href)
        host = (u.hostname or "").lower()
        if not (host == "bing.com" or host.endswith(".bing.com")) or not u.path.startswith("/ck/a"):
            return href
        val = urllib.parse.parse_qs(u.query).get("u", [""])[0]
        if not val.startswith("a1"):
            return href
        b = val[2:]
        if not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", b):   # base64url 글자가 아닌 게 섞이면 풀지 않음
            return href
        b = b.rstrip("=")
        raw = base64.urlsafe_b64decode(b + "=" * (-len(b) % 4))
        out = raw.decode("utf-8")
        ou = urllib.parse.urlsplit(out)
        if ou.scheme in ("http", "https") and ou.hostname and not re.search(r"[\s\x00-\x1f]", out):
            return out
    except (ValueError, binascii.Error, UnicodeDecodeError):
        pass
    return href


def is_bing_ck(href: str) -> bool:
    """망가진 주소(ValueError)는 ck 가 아닌 것으로 — 그 줄은 tidy 에서 버려진다."""
    try:
        u = urllib.parse.urlsplit(href)
        host = (u.hostname or "").lower()
    except ValueError:
        return False
    return (host == "bing.com" or host.endswith(".bing.com")) and u.path.startswith("/ck/a")


def parse_bing(body: bytes):
    """li.b_algo → h2 a(제목·주소), .b_caption p 없으면 첫 p(요약). (제목, 주소, 요약, 빙 자기 링크 허용 여부)"""
    out = []
    for li in build_tree(body).top_level(has_cls("li", "b_algo")):
        h2 = li.find(lambda n: n.tag == "h2")
        a = h2.find(lambda n: n.tag == "a" and n.attrs.get("href")) if h2 else None
        if a is None:
            continue
        cap = li.find(has_cls(None, "b_caption"))
        p = cap.find(lambda n: n.tag == "p") if cap else None
        if p is None:
            p = li.find(lambda n: n.tag == "p")
        href = a.attrs["href"]
        ck = is_bing_ck(href)
        out.append((a.text(), decode_bing_ck(href) if ck else href, p.text() if p else "", ck))
    return out


DAUM_DROP = ("search.daum.net", "ad.daum.net")


def parse_daum(body: bytes):
    """다음 통합검색 웹문서 묶음. 새 모양: <c-doc-web> 안 <c-title>(data-href 또는 첫 a href)·<c-contents-desc>.
    옛 모양: ul.c-list-basic li · div.wrap_cont 안 div.item-title a 또는 a.f_link_b · p.desc 또는 .item-contents."""
    root = build_tree(body)
    out = []
    for doc in root.top_level(lambda n: n.tag == "c-doc-web"):
        t = doc.find(lambda n: n.tag == "c-title")
        if t is None:
            continue
        href = t.attrs.get("data-href") or ""
        if not href:
            a = t.find(lambda n: n.tag == "a" and n.attrs.get("href"))
            href = a.attrs["href"] if a else ""
        d = doc.find(lambda n: n.tag == "c-contents-desc")
        out.append((t.text(), href, d.text() if d else "", False))
    if out:
        return out
    # 이미 고른 묶음 안의 묶음(li 안 wrap_cont)은 top_level 이 한 번만 준다
    boxes = root.top_level(lambda n: (n.tag == "li" and n.parent is not None and n.parent.tag == "ul"
                                      and "c-list-basic" in n.parent.cls())
                           or (n.tag == "div" and "wrap_cont" in n.cls()))
    for box in boxes:
        it = box.find(has_cls("div", "item-title"))
        a = it.find(lambda n: n.tag == "a" and n.attrs.get("href")) if it else None
        if a is None:
            a = box.find(lambda n: n.tag == "a" and "f_link_b" in n.cls() and n.attrs.get("href"))
        if a is None:
            continue
        d = box.find(has_cls("p", "desc")) or box.find(has_cls(None, "item-contents"))
        out.append((a.text(), a.attrs["href"], d.text() if d else "", False))
    return out


def clean_order(order) -> list:
    """검색 순서 거르기: 아는 이름(bing·daum·ddg)만, 겹침 없이. 남는 게 없으면 기본 순서."""
    if isinstance(order, str):
        order = order.split(",")
    out = []
    for x in order if isinstance(order, (list, tuple)) else []:
        x = str(x).strip().lower() if isinstance(x, str) else ""
        if x in ENGINES and x not in out:
            out.append(x)
    return out or list(DEFAULT_ORDER)


def clean_base(v, default: str) -> str:
    """검색 기준 주소 거르기: http/https·이름 있는 주소 문자열만, 아니면 기본값(주소 안전 검사는 접속 때 따로)."""
    if not isinstance(v, str) or not v.strip() or len(v) > 500:
        return default
    try:
        u = urllib.parse.urlsplit(v.strip())
        ok = u.scheme in ("http", "https") and bool(u.hostname) and not u.username and not u.password \
            and not u.query and not u.fragment
        _ = u.port
    except ValueError:
        return default
    return v.strip() if ok else default


def cut(t: str, n: int) -> str:
    """n 자를 넘으면 n-1 자 + 「…」."""
    return t if len(t) <= n else t[:n - 1] + "…"


def make_handlers(f: Fetcher, max_chars: int, lite_base: str = "https://lite.duckduckgo.com/lite/",
                  order=None, bing_base: str = DEFAULT_BING, daum_base: str = DEFAULT_DAUM,
                  ddg_base: str | None = None):
    """f: 접속기(운영은 SearchFetcher). ddg_base 를 안 주면 f.base(옛 호출 모양 호환)."""
    order = clean_order(order if order is not None else DEFAULT_ORDER)
    if ddg_base is None:
        ddg_base = urllib.parse.urlunsplit(f.base) if hasattr(f, "base") else "https://html.duckduckgo.com/html/"

    quick = f                                    # 검색처 한 곳이 대답 없이 매달려도 도구 상한(30초) 안에 마지막 곳까지 가게 7초씩
    if isinstance(f, SearchFetcher) and f.timeout > ENGINE_SEC:
        quick = SearchFetcher(ENGINE_SEC, f.test_origin)

    def tidy(rows, own_hosts):
        out, seen = [], set()
        for title, link, snip, ck in rows:
            link = (link or "").strip()   # 속성값은 파서가 이미 &amp; 등을 풀어 둠
            if link.startswith("//"):
                link = "https:" + link
            try:
                lu = urllib.parse.urlsplit(link)
                ok = lu.scheme in ("http", "https") and bool(lu.hostname)
                host = (lu.hostname or "").lower()
                _ = lu.port
            except ValueError:
                continue   # 망가진 주소(http://[bad/x 등)는 그 줄만 버림
            if not ok:
                continue
            if not ck and any(host == h or host.endswith("." + h) for h in own_hosts):
                continue   # 광고·검색 사이트 자기 링크(빙 주소 변환 링크는 ck 로 따로 허용)
            title = re.sub(r"\s+", " ", title or "").strip()
            snip = re.sub(r"\s+", " ", snip or "").strip()
            if not title or link in seen:
                continue
            seen.add(link)
            out.append({"title": cut(title, 200), "url": link[:500], "snippet": cut(snip, 400)})
            if len(out) >= 5:
                break
        return out

    def pick_ddg(parser_cls, body: bytes):
        p = parser_cls()
        try:
            p.feed(body.decode("utf-8", errors="replace"))
        except Exception:
            pass
        rows = []
        for r in p.results:
            try:
                rows.append((r["title"], clean_ddg_url(r["url"]), r["snippet"], False))
            except ValueError:
                continue   # 망가진 주소는 그 줄만 버림
        return tidy(rows, ("duckduckgo.com",))

    def with_query(base_url, params):
        u = urllib.parse.urlsplit(base_url)
        return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path or "/", urllib.parse.urlencode(params), ""))

    def run_bing(q):
        _f, st, _ct, body = quick.get(with_query(bing_base, [("q", q), ("setlang", "ko"), ("cc", "KR"), ("adlt", "off")]),
                                  accept=SEARCH_ACCEPT)
        return st, (tidy(parse_bing(body), ("bing.com",)) if st == 200 else [])

    def run_daum(q):
        _f, st, _ct, body = quick.get(with_query(daum_base, [("w", "tot"), ("q", q)]), accept=SEARCH_ACCEPT)
        return st, (tidy(parse_daum(body), DAUM_DROP) if st == 200 else [])

    def run_ddg(q):
        # html 먼저, 상태 200 이 아니거나 결과 0개면 lite 로 한 번만 넘어간다. 상태는 마지막 시도 값.
        form = {"q": q, "kl": "kr-kr"}
        st, out = None, []
        for url, parser_cls in ((ddg_base, DDGParser), (lite_base, LiteParser)):
            _f, st, _ct, body = quick.post(url, form)
            if st != 200:
                continue
            out = pick_ddg(parser_cls, body)
            if out:
                break
        return st, out

    runners = {"bing": run_bing, "daum": run_daum, "ddg": run_ddg}

    def web_search(args):
        q = str(args.get("query") or "").strip()[:300]
        if not q:
            raise base.ToolError("검색어가 비어 있습니다.", "검색어 없음")
        out, tried = [], []
        for eng in order:
            out = []
            try:
                status, out = runners[eng](q)
            except Blocked as e:
                why = e.args[0] if e.args else ""
                if why in ("dns", "too_many_redirects", "redirect_no_location"):
                    # 이름 못 풂·리다이렉트가 너무 많음·갈 곳 없는 리다이렉트 = 그곳 실패, 다음 곳으로
                    # (다음 곳도 같은 check()·IP 고정을 거치므로 안전선은 그대로)
                    tried.append((eng, "연결 실패" if why == "dns" else "실패"))
                    continue
                if len(e.args) > 1 and e.args[1] == "redirect":
                    # 검색 사이트가 내부망·이 컴퓨터 등 열면 안 되는 주소로 보냄 → 다음 곳으로 넘어가지 않고 멈춤
                    raise base.ToolError("검색 사이트가 열면 안 되는 주소로 보내서 멈췄습니다. 1~2분 뒤 다시 물어봐 주세요.",
                                         "검색 멈춤")
                # 설정한 검색 주소 자체가 검사에 걸림
                raise base.ToolError("검색 주소 설정이 잘못되었습니다.", "검색 주소 오류")
            except (OSError, http.client.HTTPException, ssl.SSLError):
                tried.append((eng, "연결 실패"))
                continue
            except Exception:   # 파서 등 예상 못 한 오류 = 그곳 실패, 다음 곳으로(종류·내용은 남기지 않음)
                tried.append((eng, "실패"))
                continue
            tried.append((eng, str(status)))
            if out:
                break
        if not out and all(st == "200" for _e, st in tried):
            return {"text": f"검색어 「{q}」 결과가 없습니다. 다른 말로 물어봐 주세요.",
                    "structured": {"summary": "결과 0개", "sources": []}}
        if not out:   # 한 곳이라도 실패가 섞이고 결과 0개
            parts = " · ".join(f"{ENGINE_LABEL[e]} {st}" for e, st in tried)
            raise base.ToolError(f"검색 결과를 받지 못했습니다({parts}). 1~2분 뒤 다시 물어봐 주세요.", "검색 실패")
        lines = [f"검색어: {q}"]
        for i, r in enumerate(out, 1):
            lines.append(f"{i}. {r['title']}\n   주소: {r['url']}\n   요약: {r['snippet']}")
        return {"text": base.clip("\n".join(lines), max_chars),
                "structured": {"summary": f"결과 {len(out)}개",
                               "sources": [{"title": r["title"], "url": r["url"]} for r in out]}}

    def fetch_url(args):
        url = str(args.get("url") or "").strip()[:2000]
        try:
            final, status, ctype, body = f.get(url)
        except Blocked:
            raise base.ToolError(REFUSE, "열 수 없는 주소")
        except (OSError, http.client.HTTPException, ssl.SSLError):
            raise base.ToolError("도구가 응답하지 않았습니다(그 주소에 연결하지 못함).", "도구가 응답하지 않았습니다")
        if status != 200:
            raise base.ToolError(f"페이지를 받지 못했습니다(상태 {status}).", "페이지 오류")
        if not (re.match(r"text/|application/([\w.-]+\+)?(json|xml)", ctype) or "html" in ctype or not ctype):      # 결정 36: 사이트 API 가 주는 json·xml 도 글이다(21판 앞까지는 「글 아님」 으로 돌려보냈다)
            raise base.ToolError("글 페이지가 아니라 읽지 않았습니다.", "글 아님")
        title, text = html_to_text(body, ctype)
        head = f"{title}\n주소: {final}\n\n" if title else f"주소: {final}\n\n"
        return {"text": base.clip(head + text, max_chars),
                "structured": {"summary": "글 1개 읽음",
                               "sources": [{"title": (title or final)[:200], "url": final[:500]}]}}

    return {"web_search": web_search, "fetch_url": fetch_url}


TOOLS = [
    {"name": "web_search", "description": "공개 웹을 검색해 제목·주소·요약 5개를 받는다(읽기 전용).",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "description": "검색어"}},
                     "required": ["query"]}},
    {"name": "fetch_url", "description": "검색 결과에서 고른 공개 웹 주소의 본문 글(앞 4천 자)을 읽는다.",
     "inputSchema": {"type": "object", "properties": {"url": {"type": "string", "description": "http/https 주소"}},
                     "required": ["url"]}},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--order", default=",".join(DEFAULT_ORDER))
    ap.add_argument("--bing-base", default=DEFAULT_BING)
    ap.add_argument("--daum-base", default=DEFAULT_DAUM)
    ap.add_argument("--base", default="https://html.duckduckgo.com/html/")
    ap.add_argument("--lite-base", default="https://lite.duckduckgo.com/lite/")
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--max-chars", type=int, default=4000)
    a = ap.parse_args()
    # 시험 전용 출처: 환경변수, 또는 --base 를 이 컴퓨터(http://127.0.0.1:<포트>)로 적어 둔 옛 시험 설정. 그 밖의 주소는 어떤 것도 검사 예외가 없다
    f = SearchFetcher(a.timeout, test_origin_from_env() or test_origin_from_env("/".join(a.base.split("/")[:3])))
    base.serve("chaseonu-web-search", "3.0", TOOLS,
               make_handlers(f, a.max_chars, clean_base(a.lite_base, "https://lite.duckduckgo.com/lite/"),
                             clean_order(a.order), clean_base(a.bing_base, DEFAULT_BING),
                             clean_base(a.daum_base, DEFAULT_DAUM),
                             clean_base(a.base, "https://html.duckduckgo.com/html/")))


if __name__ == "__main__":
    main()
