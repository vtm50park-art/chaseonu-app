# -*- coding: utf-8 -*-
"""차선우 앱 5판 — 바깥 도구(클링·탑뷰·ElevenLabs·구글) 로그인(인가)과 토큰 보관.

표준 MCP 인가 순서(파이썬 표준 라이브러리만):
  1) 원격 MCP 주소에 토큰 없이 POST → 401 + WWW-Authenticate 의 resource_metadata (RFC 9728)
     (머리글이 없으면 /.well-known/oauth-protected-resource<경로> 를 직접 읽는다)
  2) 보호 자원 메타의 authorization_servers[0] → 인가 서버 메타 (RFC 8414, 경로 끼워 넣기 → 없으면 openid-configuration)
  3) registration_endpoint 로 동적 등록 (RFC 7591, 공개 클라이언트 token_endpoint_auth_method=none)
  4) PKCE S256 인가 코드 + 루프백 redirect (http://127.0.0.1:<관리 포트 8091>/api/connectors/<이름>/callback)
  5) 토큰 교환(resource = 원격 MCP 주소, RFC 8707) · refresh_token 으로 다시 받기

토큰은 data_dir/connectors/<이름>.json 에만 둔다. 파일 권한은 현재 사용자만(윈도우 icacls, 그 밖 0600).
권한 좁히기가 실패해도 앱은 돌고 경고만 남긴다(경고 = 이벤트 이름뿐, 경로·값 없음).
로그에는 단계 이름·상태 숫자만 — 토큰·코드·state·메일 주소·메일 글은 남기지 않는다.

구글: 클라이언트 id/secret 은 config 의 google 칸에서만 읽는다. 인가 뒤 userinfo 메일을 거절 목록
(config google.reject_accounts — 메일 주소, @도메인, 또는 둘 중 하나의 sha256: 값)과 대조해
걸리면 토큰을 버리고(되돌리기 요청 1번) 거절한다.

5판 초기판: 토큰은 앱 data 폴더에 그냥 둔다(같은 윈도우 계정).
「연결 중계」(별도 계정·DPAPI·짝 열쇠)는 쓰지 않는다.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import ssl
import subprocess
import threading
import time
import urllib.parse

NAME_RX = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
DEFAULT_REJECT = ["sha256:0547033651c3046293000e6892a20be3f36487812e0bf98edb02dddd005c30c8",
                  "sha256:c516ce783057ccde7725f5d13ed8cfb70de62fd11e2df073a0f72b5fa150df65"]      # 주인이 연결하지 않기로 한 계정(주소는 적지 않고 지문만)
PENDING_SEC = 600
USER_AGENT = "chaseonu-app/5"

GOOGLE_DEFAULTS = {
    "auth_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
    "token_endpoint": "https://oauth2.googleapis.com/token",
    "userinfo_endpoint": "https://openidconnect.googleapis.com/v1/userinfo",
    "revoke_endpoint": "https://oauth2.googleapis.com/revoke",
}
GOOGLE_BASE_SCOPES = [
    "openid", "email",
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/gmail.readonly",
    # gmail.compose: 초안 만들기에 필요. 구글 권한상 「보내기」도 허용되는 권한이다(초안만 되는 더 좁은 권한은 없음).
    # 보내기는 앱이 막는다 — gmail_send 는 관리 화면 스위치를 켰을 때만 도구 목록에 생기고, 켜도 ✅ 카드 뒤에만.
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
]


class OAuthError(Exception):
    """사용자에게 보이는 짧은 한국어. 값(토큰·코드·주소 쿼리)은 넣지 않는다."""

    def __init__(self, message: str, code: str = "oauth_error"):
        super().__init__(message)
        self.code = code


def _nolog(*a, **k):
    pass


# ---------------------------------------------------------------------------
# HTTP (http.client — 프록시 설정을 타지 않고, 시험 때는 127.0.0.1 가짜 서버로)
# ---------------------------------------------------------------------------
def http_request(method: str, url: str, body=None, headers=None, timeout: float = 30.0):
    """(상태, 소문자 머리글 dict, 본문 bytes). 연결 실패는 OSError 그대로."""
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise OAuthError("주소 형식이 맞지 않습니다", "bad_url")
    port = u.port or (443 if u.scheme == "https" else 80)
    if u.scheme == "https":
        c = http.client.HTTPSConnection(u.hostname, port, timeout=timeout, context=ssl.create_default_context())
    else:
        c = http.client.HTTPConnection(u.hostname, port, timeout=timeout)
    path = (u.path or "/") + (("?" + u.query) if u.query else "")
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    if isinstance(body, str):
        body = body.encode("utf-8")
    try:
        try:
            c.connect()
        except OSError as e:
            e.unsent = True                   # 연결조차 안 됨 — 아무것도 보내지 않았다(보낸 뒤 끊긴 것과 가른다)
            raise
        c.request(method, path, body, h)
        r = c.getresponse()
        data = r.read()
        hd = {}
        for k, v in r.getheaders():
            k = k.lower()
            hd[k] = (hd[k] + ", " + v) if k in hd else v
        return r.status, hd, data
    finally:
        c.close()


def _json(data: bytes):
    try:
        v = json.loads(data.decode("utf-8"))
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _form(d: dict) -> bytes:
    return urllib.parse.urlencode({k: v for k, v in d.items() if v is not None}).encode("ascii")


# ---------------------------------------------------------------------------
# 토큰 보관
# ---------------------------------------------------------------------------
def restrict_path(path: str, is_dir: bool = False, log=_nolog) -> bool:
    """현재 사용자만 읽고 쓰게. 실패하면 False + 경고 이벤트(앱은 계속)."""
    try:
        if os.name == "nt":
            user = os.environ.get("USERNAME") or ""
            dom = os.environ.get("USERDOMAIN") or ""
            who = (dom + "\\" + user) if (dom and user) else user
            if not who:
                raise OSError("no user")
            grant = who + (":(OI)(CI)F" if is_dir else ":F")
            r = subprocess.run(["icacls", path, "/inheritance:r", "/grant:r", grant],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20,
                               creationflags=0x08000000)
            if r.returncode != 0:
                raise OSError("icacls")
        else:
            os.chmod(path, 0o700 if is_dir else 0o600)
        return True
    except Exception as e:  # noqa
        log("token_perm_warn", kind=("dir" if is_dir else "file"), err=type(e).__name__)
        return False


class TokenStore:
    """data_dir/connectors/<이름>.json. 값은 절대 로그·결과에 내보내지 않는다."""

    def __init__(self, data_dir: str, log=_nolog):
        self.dir = os.path.join(os.path.abspath(data_dir), "connectors")
        self.log = log
        self.lock = threading.Lock()

    def path(self, name: str) -> str:
        if not NAME_RX.match(name or ""):
            raise OAuthError("연결 이름이 맞지 않습니다", "bad_name")
        return os.path.join(self.dir, name + ".json")

    def _ensure_dir(self):
        if not os.path.isdir(self.dir):
            os.makedirs(self.dir, exist_ok=True)
            restrict_path(self.dir, True, self.log)

    def load(self, name: str) -> dict:
        p = self.path(name)
        try:
            with open(p, "r", encoding="utf-8") as f:
                v = json.load(f)
            return v if isinstance(v, dict) else {}
        except FileNotFoundError:
            return {}
        except Exception:
            return {}

    def save(self, name: str, obj: dict) -> bool:
        """임시 파일을 먼저 만들고 → 권한을 좁힌 뒤 → 내용을 쓰고 → 바꿔 끼운다. 반환: 권한 좁히기 성공 여부."""
        p = self.path(name)
        with self.lock:
            self._ensure_dir()
            tmp = p + "." + secrets.token_hex(4) + ".tmp"
            fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            ok = restrict_path(tmp, False, self.log)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False)
            os.replace(tmp, p)
            if not ok:
                ok = restrict_path(p, False, self.log)
            return ok

    def clear(self, name: str):
        """연결 끊기: 파일 내용을 빈 기록으로 덮는다(값 남기지 않음)."""
        if os.path.exists(self.path(name)):
            self.save(name, {"kind": "none", "cleared_at": int(time.time())})

    def status(self, name: str) -> dict:
        t = self.load(name)
        kind = t.get("kind") or "none"
        live = (kind == "oauth" and bool(t.get("access_token"))) or (kind == "api_key" and bool(t.get("api_key")))
        connected = live and not t.get("dead")      # dead = 401·refresh 실패로 죽은 것을 확인(관리 화면 「다시 연결」)
        out = {"name": name, "connected": connected, "kind": kind if connected else "none"}
        if live and t.get("dead"):
            out["dead"] = True
        if connected:
            out["connected_at"] = t.get("connected_at")
            if t.get("account_hint"):
                out["account_hint"] = t["account_hint"]
        return out

    def mark_dead(self, name: str):
        """도구가 401·refresh 실패를 확인하면 표시만(값은 그대로 — 「다시 연결」로 새로 받음)."""
        t = self.load(name)
        if t and not t.get("dead") and t.get("kind") in ("oauth", "api_key"):
            t["dead"] = True
            self.save(name, t)
            self.log("connector_dead", connector=name)

    def save_api_key(self, name: str, key: str) -> bool:
        key = (key or "").strip()
        if not key or len(key) > 400 or any(c.isspace() for c in key):
            raise OAuthError("열쇠 형식이 맞지 않습니다", "bad_key")
        ok = self.save(name, {"kind": "api_key", "api_key": key, "connected_at": int(time.time())})
        self.log("connector_key_saved", connector=name, perm=int(ok))
        return ok


# ---------------------------------------------------------------------------
# PKCE · 발견
# ---------------------------------------------------------------------------
def pkce_pair():
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode("ascii")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


def parse_www_authenticate(value: str) -> dict:
    out = {}
    for m in re.finditer(r'([A-Za-z_][A-Za-z0-9_\-]*)\s*=\s*(?:"([^"]*)"|([^\s,]+))', value or ""):
        out[m.group(1).lower()] = m.group(2) if m.group(2) is not None else m.group(3)
    return out


def _well_known(url: str, suffix: str) -> str:
    """RFC 8414/9728 경로 끼워 넣기: https://h/a/b → https://h/.well-known/<suffix>/a/b"""
    u = urllib.parse.urlsplit(url)
    path = u.path.rstrip("/")
    return urllib.parse.urlunsplit((u.scheme, u.netloc, "/.well-known/" + suffix + path, "", ""))


def discover(mcp_url: str, timeout: float = 20.0, log=_nolog, name: str = "") -> dict:
    """원격 MCP 주소 → {resource, scopes, as_meta}."""
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "chaseonu-app", "version": "5"}}}
    prm_url = None
    try:
        st, hd, _ = http_request("POST", mcp_url, json.dumps(init),
                                 {"Content-Type": "application/json",
                                  "Accept": "application/json, text/event-stream"}, timeout)
        log("oauth_step", connector=name, step="probe", status=st)
        if st == 401:
            prm_url = parse_www_authenticate(hd.get("www-authenticate", "")).get("resource_metadata")
    except OSError as e:
        log("oauth_step", connector=name, step="probe", err=type(e).__name__)
        raise OAuthError("원격 주소에 닿지 않습니다", "unreachable")
    if not prm_url:
        prm_url = _well_known(mcp_url, "oauth-protected-resource")
    st, _, data = http_request("GET", prm_url, None, {"Accept": "application/json"}, timeout)
    log("oauth_step", connector=name, step="resource_meta", status=st)
    prm = _json(data) if st == 200 else {}
    servers = prm.get("authorization_servers") or []
    if not servers:
        raise OAuthError("로그인 서버 정보를 못 찾았습니다", "no_as")
    issuer = str(servers[0])
    as_meta = {}
    for cand in (_well_known(issuer, "oauth-authorization-server"), _well_known(issuer, "openid-configuration"),
                 issuer.rstrip("/") + "/.well-known/openid-configuration"):
        st, _, data = http_request("GET", cand, None, {"Accept": "application/json"}, timeout)
        log("oauth_step", connector=name, step="as_meta", status=st)
        if st == 200:
            as_meta = _json(data)
            if as_meta.get("authorization_endpoint") and as_meta.get("token_endpoint"):
                break
    if not as_meta.get("authorization_endpoint") or not as_meta.get("token_endpoint"):
        raise OAuthError("로그인 서버 정보를 못 찾았습니다", "no_as_meta")
    methods = as_meta.get("code_challenge_methods_supported")
    if methods is not None and "S256" not in methods:
        raise OAuthError("로그인 서버가 안전한 방식(PKCE S256)을 받지 않습니다", "no_pkce")
    return {"resource": prm.get("resource") or mcp_url, "scopes": prm.get("scopes_supported") or [],
            "as_meta": as_meta}


# 앱 소개 글(Client ID Metadata Document): 자동 등록 대신 이 주소를 앱 이름표로 쓰는 곳(ElevenLabs)이 있다. 저장소의 client.json 과 같은 글
CLIENT_DOC = "https://cdn.jsdelivr.net/gh/vtm50park-art/chaseonu-app@main/client.json"


def client_doc(as_meta: dict, redirect_uri: str) -> dict | None:
    ok = as_meta.get("client_id_metadata_document_supported") is True and re.fullmatch(r"http://127\.0\.0\.1:8091/api/connectors/(kling|topview|elevenlabs|dropshot)/callback", redirect_uri)
    return {"client_id": CLIENT_DOC, "client_secret": None} if ok else None


def register_client(as_meta: dict, redirect_uri: str, timeout=20.0, log=_nolog, name="") -> dict:
    ep = as_meta.get("registration_endpoint")
    doc = client_doc(as_meta, redirect_uri)
    if not ep and doc:
        log("oauth_step", connector=name, step="client_doc")
        return doc
    if not ep:
        raise OAuthError("이 서비스는 앱 자동 등록을 받지 않습니다 — 차선책(열쇠 방식)이 필요합니다", "no_registration")
    body = {"client_name": "차선우 (VTM 본부장 PC)", "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none"}
    st, _, data = http_request("POST", ep, json.dumps(body, ensure_ascii=False),
                               {"Content-Type": "application/json", "Accept": "application/json"}, timeout)
    log("oauth_step", connector=name, step="register", status=st)
    reg = _json(data)
    if (st not in (200, 201) or not reg.get("client_id")) and doc:
        return doc
    if st not in (200, 201) or not reg.get("client_id"):
        raise OAuthError("앱 등록이 거절됐습니다(되돌아올 주소를 안 받아 줄 수 있음)", "register_refused")
    ru = reg.get("redirect_uris")
    if isinstance(ru, list) and ru and redirect_uri not in ru:
        raise OAuthError("앱 등록이 되돌아올 주소를 바꿨습니다", "register_redirect_changed")
    return {"client_id": reg["client_id"], "client_secret": reg.get("client_secret")}


# ---------------------------------------------------------------------------
# 인가 흐름 (관리 포트 8091 에서만 시작·완료)
# ---------------------------------------------------------------------------
def loopback_redirect(admin_port: int, name: str) -> str:
    return f"http://127.0.0.1:{int(admin_port)}/api/connectors/{name}/callback"


_SKIP_SCOPE = re.compile(r"(ads_|webhooks_|workspace_|group_)")      # 광고 집행·직원 초대 권한은 달라고 하지 않는다(만들기·읽기만 쓴다)


class OAuthFlows:
    """state → 진행 중 흐름(메모리에만, 10분, 한 번 쓰면 사라짐)."""

    def __init__(self, store: TokenStore, log=_nolog, timeout: float = 20.0):
        self.store, self.log, self.timeout = store, log, timeout
        self.lock = threading.Lock()
        self.pending: dict = {}

    def _put(self, flow: dict) -> str:
        state = secrets.token_urlsafe(24)
        flow["exp"] = time.time() + PENDING_SEC
        with self.lock:
            for k in [k for k, v in self.pending.items() if v["exp"] < time.time()]:
                self.pending.pop(k, None)
            self.pending[state] = flow
        return state

    def _take(self, state: str, name: str) -> dict:
        with self.lock:
            flow = self.pending.pop(state or "", None)
        if not flow or flow["exp"] < time.time() or flow["name"] != name:
            raise OAuthError("로그인 시간이 지났거나 맞지 않습니다 — 연결 버튼을 다시 눌러 주세요", "bad_state")
        return flow

    # ----- 원격 MCP(클링·탑뷰·ElevenLabs) -----
    def begin_mcp(self, name: str, mcp_url: str, redirect_uri: str, scopes=None) -> dict:
        self.store.path(name)
        d = discover(mcp_url, self.timeout, self.log, name)
        cl = register_client(d["as_meta"], redirect_uri, self.timeout, self.log, name)
        verifier, challenge = pkce_pair()
        sc = list(scopes) if scopes else [x for x in d["scopes"] if not _SKIP_SCOPE.match(str(x))]
        flow = {"name": name, "kind": "mcp", "verifier": verifier, "redirect_uri": redirect_uri,
                "client_id": cl["client_id"], "client_secret": cl.get("client_secret"),
                "token_endpoint": d["as_meta"]["token_endpoint"],
                "revocation_endpoint": d["as_meta"].get("revocation_endpoint"),
                "resource": d["resource"], "mcp_url": mcp_url, "scope": " ".join(sc)}
        state = self._put(flow)
        q = {"response_type": "code", "client_id": cl["client_id"], "redirect_uri": redirect_uri,
             "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
             "resource": d["resource"]}
        if sc:
            q["scope"] = " ".join(sc)
        ae = d["as_meta"]["authorization_endpoint"]
        url = ae + ("&" if "?" in ae else "?") + urllib.parse.urlencode(q)
        self.log("oauth_step", connector=name, step="begin")
        return {"auth_url": url, "state": state}

    def _exchange(self, flow: dict, code: str) -> dict:
        body = {"grant_type": "authorization_code", "code": code, "redirect_uri": flow["redirect_uri"],
                "client_id": flow["client_id"], "code_verifier": flow["verifier"]}
        if flow.get("client_secret"):
            body["client_secret"] = flow["client_secret"]
        if flow.get("resource"):
            body["resource"] = flow["resource"]
        try:
            st, _, data = http_request("POST", flow["token_endpoint"], _form(body),
                                       {"Content-Type": "application/x-www-form-urlencoded",
                                        "Accept": "application/json"}, self.timeout)
        except OSError as e:
            self.log("oauth_step", connector=flow["name"], step="token", err=type(e).__name__)
            raise OAuthError("로그인 서버에 닿지 않습니다", "unreachable")
        self.log("oauth_step", connector=flow["name"], step="token", status=st)
        tok = _json(data)
        if st != 200 or not tok.get("access_token"):
            raise OAuthError("로그인 마무리(토큰 받기)가 거절됐습니다", "token_refused")
        return tok

    def finish(self, name: str, state: str, code: str, error: str | None = None) -> dict:
        """관리 포트 callback 에서 부른다. 반환: 상태(값 없음)."""
        flow = self._take(state, name)
        if error or not code:
            self.log("oauth_step", connector=name, step="callback", result="denied")
            raise OAuthError("로그인 화면에서 허용되지 않았습니다", "denied")
        tok = self._exchange(flow, code)
        if flow["kind"] == "google":
            return self._finish_google(flow, tok)
        rec = {"kind": "oauth", "access_token": tok["access_token"], "refresh_token": tok.get("refresh_token"),
               "expires_at": int(time.time()) + int(tok.get("expires_in") or 3600),
               "token_endpoint": flow["token_endpoint"], "revocation_endpoint": flow.get("revocation_endpoint"),
               "client_id": flow["client_id"], "client_secret": flow.get("client_secret"),
               "resource": flow["resource"], "mcp_url": flow["mcp_url"], "scope": tok.get("scope") or flow["scope"],
               "connected_at": int(time.time())}
        perm = self.store.save(name, rec)
        self.log("connector_connected", connector=name, perm=int(perm))
        return self.store.status(name) | {"perm_ok": perm}

    # ----- 구글 -----
    def begin_google(self, gcfg: dict, redirect_uri: str) -> dict:
        cid = (gcfg or {}).get("client_id") or ""
        if not cid:
            raise OAuthError("구글 OAuth 클라이언트가 아직 없습니다 — 본부장 손 단계 ⑤ 먼저", "no_client")
        ep = google_endpoints(gcfg)
        verifier, challenge = pkce_pair()
        scopes = google_scopes(gcfg)
        flow = {"name": "google", "kind": "google", "verifier": verifier, "redirect_uri": redirect_uri,
                "client_id": cid, "client_secret": gcfg.get("client_secret") or None,
                "token_endpoint": ep["token_endpoint"], "revocation_endpoint": ep["revoke_endpoint"],
                "userinfo_endpoint": ep["userinfo_endpoint"], "resource": None, "mcp_url": None,
                "scope": " ".join(scopes), "reject": gcfg.get("reject_accounts") or list(DEFAULT_REJECT)}
        state = self._put(flow)
        q = {"response_type": "code", "client_id": cid, "redirect_uri": redirect_uri, "scope": " ".join(scopes),
             "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
             "access_type": "offline", "prompt": "consent select_account"}
        url = ep["auth_endpoint"] + "?" + urllib.parse.urlencode(q)
        self.log("oauth_step", connector="google", step="begin")
        return {"auth_url": url, "state": state, "card_line": "본부장 개인 구글로 연결합니다"}

    def _finish_google(self, flow: dict, tok: dict) -> dict:
        email = ""
        try:
            st, _, data = http_request("GET", flow["userinfo_endpoint"], None,
                                       {"Authorization": "Bearer " + tok["access_token"],
                                        "Accept": "application/json"}, self.timeout)
            self.log("oauth_step", connector="google", step="userinfo", status=st)
            if st == 200:
                email = str(_json(data).get("email") or "")
        except OSError as e:
            self.log("oauth_step", connector="google", step="userinfo", err=type(e).__name__)
        if not email:
            self._revoke(flow, tok)
            raise OAuthError("구글 계정 메일을 확인하지 못해 연결하지 않았습니다", "no_email")
        if is_rejected_account(email, flow["reject"]):
            self._revoke(flow, tok)
            self.log("connector_rejected", connector="google", reason="company_account")
            raise OAuthError("회사 계정은 연결할 수 없습니다 — 본부장 개인 구글 계정으로 다시 로그인해 주세요",
                             "company_account")
        rec = {"kind": "oauth", "access_token": tok["access_token"], "refresh_token": tok.get("refresh_token"),
               "expires_at": int(time.time()) + int(tok.get("expires_in") or 3600),
               "token_endpoint": flow["token_endpoint"], "revocation_endpoint": flow["revocation_endpoint"],
               "client_id": flow["client_id"], "scope": tok.get("scope") or flow["scope"],
               "account_hint": mask_email(email), "connected_at": int(time.time())}
        perm = self.store.save("google", rec)
        self.log("connector_connected", connector="google", perm=int(perm))
        return self.store.status("google") | {"perm_ok": perm}

    def _revoke(self, flow: dict, tok: dict):
        ep = flow.get("revocation_endpoint")
        if not ep:
            return
        for t in (tok.get("refresh_token"), tok.get("access_token")):
            if not t:
                continue
            try:
                st, _, _ = http_request("POST", ep, _form({"token": t, "client_id": flow.get("client_id")}),
                                        {"Content-Type": "application/x-www-form-urlencoded"}, self.timeout)
                self.log("oauth_step", connector=flow["name"], step="revoke", status=st)
            except Exception as e:  # noqa
                self.log("oauth_step", connector=flow["name"], step="revoke", err=type(e).__name__)

    def disconnect(self, name: str):
        """관리 화면 「연결 끊기」(로그아웃) 버튼 전용. 차선우 도구에서는 부르지 않는다."""
        t = self.store.load(name)
        if t.get("kind") == "oauth":
            self._revoke({"name": name, "revocation_endpoint": t.get("revocation_endpoint"),
                          "client_id": t.get("client_id")}, t)
        self.store.clear(name)
        self.log("connector_disconnected", connector=name)


# ---------------------------------------------------------------------------
# 토큰 다시 받기 (bridge·google_tools 프로세스에서도 씀)
# ---------------------------------------------------------------------------
def refresh(store: TokenStore, name: str, timeout: float = 20.0, log=_nolog, client_secret: str | None = None) -> bool:
    t = store.load(name)
    if t.get("kind") != "oauth" or not t.get("refresh_token") or not t.get("token_endpoint"):
        return False
    body = {"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": t.get("client_id")}
    sec = client_secret or t.get("client_secret")
    if sec:
        body["client_secret"] = sec
    if t.get("resource"):
        body["resource"] = t["resource"]
    try:
        st, _, data = http_request("POST", t["token_endpoint"], _form(body),
                                   {"Content-Type": "application/x-www-form-urlencoded",
                                    "Accept": "application/json"}, timeout)
    except OSError as e:
        log("oauth_step", connector=name, step="refresh", err=type(e).__name__)
        return False
    log("oauth_step", connector=name, step="refresh", status=st)
    tok = _json(data)
    if st != 200 or not tok.get("access_token"):
        return False
    t["access_token"] = tok["access_token"]
    if tok.get("refresh_token"):
        t["refresh_token"] = tok["refresh_token"]
    t["expires_at"] = int(time.time()) + int(tok.get("expires_in") or 3600)
    store.save(name, t)
    return True


def access_token(store: TokenStore, name: str, log=_nolog, client_secret=None) -> str | None:
    t = store.load(name)
    if t.get("kind") != "oauth" or not t.get("access_token"):
        return None
    if int(t.get("expires_at") or 0) - 60 < time.time():
        if refresh(store, name, log=log, client_secret=client_secret):
            t = store.load(name)
    return t.get("access_token")


# ---------------------------------------------------------------------------
# 구글 보조
# ---------------------------------------------------------------------------
def google_endpoints(gcfg: dict) -> dict:
    out = dict(GOOGLE_DEFAULTS)
    for k in GOOGLE_DEFAULTS:
        if (gcfg or {}).get(k):
            out[k] = gcfg[k]
    return out


def google_scopes(gcfg: dict) -> list:
    sc = list(GOOGLE_BASE_SCOPES)
    if (gcfg or {}).get("allow_send"):
        sc.append("https://www.googleapis.com/auth/gmail.send")
    if (gcfg or {}).get("allow_delete"):
        sc.append("https://www.googleapis.com/auth/drive")
    return sc


def is_rejected_account(email: str, reject_list) -> bool:
    """정확 일치(주소) 또는 '@도메인' 항목(그 도메인 전체). 대소문자·앞뒤 빈칸 무시.
    gmail.com 처럼 도메인만으로 거르지 않는다 — 목록에 적힌 것만."""
    e = (email or "").strip().lower()
    if not e or "@" not in e:
        return True
    dom = "@" + e.rsplit("@", 1)[1]
    for item in (reject_list if reject_list is not None else DEFAULT_REJECT):
        it = str(item or "").strip().lower()
        if not it:
            continue
        if it.startswith("sha256:"):
            if it[7:] in (hashlib.sha256(e.encode()).hexdigest(), hashlib.sha256(dom.encode()).hexdigest()):
                return True
        elif it.startswith("@"):
            if dom == it:
                return True
        elif e == it:
            return True
    return False


def mask_email(email: str) -> str:
    e = (email or "").strip()
    if "@" not in e:
        return ""
    user, dom = e.split("@", 1)
    return (user[:1] + "***@" + dom) if user else ("***@" + dom)
