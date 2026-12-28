#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 google_tools — 사용자 개인 구글(드라이브·지메일·캘린더) REST, 표준 라이브러리만.

사용: python google_tools.py --data-dir "C:/VTM/chaseonu/data" --config "C:/VTM/chaseonu/config.json"
                           [--allow-dir <이름만 적었을 때 찾아볼 폴더>]... [--timeout 25] [--allow-send 0|1] [--allow-delete 0|1]

- 토큰: data_dir/connectors/google.json (oauth_remote, 5판 초기판 — 앱 data 폴더에 그냥 둠). 클라이언트 id/secret·켜기 칸은 config 의 google 칸에서만.
- 읽기: drive_list · drive_read · gmail_list · gmail_read · calendar_list — 카드 없음, 결과에 structuredContent.external_text=true
- 영상 내려받기: drive_download(공유 링크·파일 id) — 읽기라 카드 없음. --download-root/<대화 번호>/ 에
  서버가 지은 이름(32자리 16진수.확장자)으로 저장, 원본 이름은 결과에만. 연결 계정으로 열리지 않으면(403·404) 또는
  주인이 회사 계정(config google.reject_accounts)이면 「개인 드라이브로 옮겨 주시면 봅니다」 한 줄.
  (서버가 그 뒤 모든 카드에 「이 대화는 바깥 글을 읽었습니다 — 시키신 일과 다르면 ⏸」 빨간 줄을 붙이는 표시).
- 쓰기: drive_upload · gmail_draft · calendar_create (+ 켰을 때만 gmail_send · drive_delete).
  mode="plan"(기본) 이면 보내지 않고 카드용 요약(받는 사람·제목·본문 앞부분·파일 이름 원문 + plan_id)만.
  mode="run" + 같은 인자 + plan_id 일 때만 실제로 보낸다(✅ 카드 뒤 서버가 부름).
- google.allow_send / google.allow_delete 가 false(화면에서 끄신 때)면 gmail_send · drive_delete 는 tools/list 에 아예 없다.
- 로그·오류 출력에 메일·파일 글, 메일 주소, 토큰을 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import mimetypes
import os
import re
import secrets
import ssl
import sys
import time
import urllib.parse
from email.message import EmailMessage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import _mcp_base as base  # noqa: E402
import oauth_remote as oa  # noqa: E402

DEFAULT_API = {"drive_api": "https://www.googleapis.com/drive/v3",
               "drive_upload_api": "https://www.googleapis.com/upload/drive/v3",
               "gmail_api": "https://gmail.googleapis.com/gmail/v1",
               "calendar_api": "https://www.googleapis.com/calendar/v3"}
MAX_UPLOAD = 50 * 1024 * 1024
NOT_PERSONAL = "개인 드라이브로 옮겨 주시면 봅니다"
VIDEO_EXT = {"video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm", "video/x-m4v": "mp4"}
VIDEO_EXT_BY_NAME = {".mp4": "mp4", ".m4v": "mp4", ".mov": "mov", ".webm": "webm"}
_ID_RX = re.compile(r"^[A-Za-z0-9_-]{10,200}$")
DISCONNECTED_TEXT = "구글 연결이 끊겼습니다 — 메인 PC 관리 화면에서 「구글 연결」을 다시 눌러 주세요."
DISCONNECTED_CHIP = "연결이 끊겼습니다 — 메인 PC 설정에서 다시 연결"


def drive_file_id(link) -> str | None:
    """공유 링크(…/file/d/<id>/… · open?id= · uc?id= · docs…/d/<id>) 또는 파일 id 그대로 → id."""
    v = str(link or "").strip()
    if _ID_RX.match(v):
        return v
    try:
        u = urllib.parse.urlsplit(v)
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not (u.hostname or "").endswith(("drive.google.com", "docs.google.com")):
        return None
    m = re.search(r"/d/([A-Za-z0-9_-]{10,200})", u.path or "")
    if m:
        return m.group(1)
    q = urllib.parse.parse_qs(u.query or "")
    for k in ("id",):
        if q.get(k) and _ID_RX.match(q[k][0]):
            return q[k][0]
    return None
MODE_PROP = {"mode": {"type": "string", "enum": ["plan", "run"], "description": "plan=카드용 요약만(기본), run=✅ 뒤 실행"},
             "plan_id": {"type": "string", "description": "run 때 plan 이 준 확인 값"}}


def _sch(props, req, write=False):
    p = dict(props)
    if write:
        p.update(MODE_PROP)
    return {"type": "object", "properties": p, "required": req}


READ_TOOLS = [
    {"name": "drive_list", "description": "구글 드라이브 파일 목록(이름 검색 가능, 읽기 전용).",
     "inputSchema": _sch({"name_contains": {"type": "string"}, "max": {"type": "integer"}}, [])},
    {"name": "drive_read", "description": "구글 드라이브 파일 글 읽기(문서·글 파일, 읽기 전용).",
     "inputSchema": _sch({"file_id": {"type": "string"}}, ["file_id"])},
    {"name": "gmail_list", "description": "지메일 목록(검색어 가능, 보낸 사람·제목·날짜·짧은 미리보기).",
     "inputSchema": _sch({"query": {"type": "string"}, "max": {"type": "integer"}}, [])},
    {"name": "gmail_read", "description": "지메일 한 통 읽기.",
     "inputSchema": _sch({"message_id": {"type": "string"}}, ["message_id"])},
    {"name": "calendar_list", "description": "캘린더 일정 목록(오늘부터 며칠).",
     "inputSchema": _sch({"days": {"type": "integer"}}, [])},
    {"name": "drive_download", "description": "본부장 개인 구글 드라이브의 영상(공유 링크 또는 파일 id)을 내려받아 분석에 씀"
                                              "(읽기 — 카드 없음). 받은 뒤 서버가 1초에 1장 장면과 길이·해상도를 붙여 준다.",
     "inputSchema": _sch({"link": {"type": "string", "description": "드라이브 공유 링크 또는 파일 id"}}, ["link"])},
]
WRITE_TOOLS = [
    {"name": "drive_upload", "description": "파일을 구글 드라이브에 올리기(이 PC 어디의 파일이든. path=전체 경로). ✅ 뒤에만.",
     "inputSchema": _sch({"path": {"type": "string"}, "folder_id": {"type": "string"}}, ["path"], True)},
    {"name": "gmail_draft", "description": "지메일 초안 만들기(보내지 않음). ✅ 뒤에만.",
     "inputSchema": _sch({"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
                         ["to", "subject", "body"], True)},
    {"name": "calendar_create", "description": "캘린더 일정 만들기. ✅ 뒤에만.",
     "inputSchema": _sch({"summary": {"type": "string"}, "start": {"type": "string", "description": "ISO 시각"},
                          "end": {"type": "string"}, "description": {"type": "string"}},
                         ["summary", "start", "end"], True)},
]
SEND_TOOL = {"name": "gmail_send", "description": "지메일 보내기(본부장이 관리 화면에서 켰을 때만). ✅ 뒤에만.",
             "inputSchema": _sch({"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
                                 ["to", "subject", "body"], True)}
DELETE_TOOL = {"name": "drive_delete", "description": "드라이브 파일 휴지통으로(본부장이 켰을 때만). ✅ 뒤에만.",
               "inputSchema": _sch({"file_id": {"type": "string"}, "file_name": {"type": "string"}},
                                   ["file_id"], True)}


def tool_list(gcfg: dict) -> list:
    out = READ_TOOLS + WRITE_TOOLS
    if gcfg.get("allow_send") is True:
        out = out + [SEND_TOOL]
    if gcfg.get("allow_delete") is True:
        out = out + [DELETE_TOOL]
    return out


def plan_id(name, a) -> str:
    keep = {k: v for k, v in a.items() if k not in ("mode", "plan_id")}
    return hashlib.sha256(json.dumps([name, keep], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class Disconnected(Exception):
    def __init__(self, kind: str = "net"):
        super().__init__(kind)
        self.kind = kind     # auth(토큰 없음·401·refresh 실패) · net(닿지 않음·5xx)


class NotPersonal(Exception):
    """연결 계정으로 열리지 않음(403·404) 또는 주인이 회사 계정."""


class Google:
    def __init__(self, data_dir, gcfg, allow_dirs, timeout, download_root="", download_max_mb=4096.0, secret_places=()):
        self.secret_places = [os.path.join(data_dir, "connectors"), *secret_places]
        self.gcfg = gcfg or {}
        self.store = oa.TokenStore(data_dir)
        self.allow_dirs = [os.path.realpath(d) for d in (allow_dirs or []) if d]
        self.download_root = os.path.realpath(download_root) if download_root else ""
        self.download_max = int(float(download_max_mb) * 1024 * 1024)
        self.timeout = timeout
        self.api = {k: (self.gcfg.get(k) or v).rstrip("/") for k, v in DEFAULT_API.items()}

    # ----- HTTP -----
    def _req(self, method, url, body=None, ctype="application/json", raw=False, not_personal=False):
        sec = self.gcfg.get("client_secret") or None
        for attempt in (0, 1):
            tok = oa.access_token(self.store, "google", client_secret=sec)
            if not tok:
                raise Disconnected("auth")
            h = {"Authorization": "Bearer " + tok, "Accept": "application/json"}
            if body is not None:
                h["Content-Type"] = ctype
            try:
                st, hd, data = oa.http_request(method, url, body, h, self.timeout)
            except (OSError, oa.OAuthError):
                raise Disconnected()
            if st == 401 and attempt == 0:
                if oa.refresh(self.store, "google", client_secret=sec):
                    continue
                raise Disconnected("auth")
            if st == 401:
                raise Disconnected("auth")
            if st >= 500:
                raise Disconnected()
            if not_personal and st in (403, 404):
                raise NotPersonal()
            if st not in (200, 201, 204):
                raise base.ToolError("구글 쪽에서 거절했습니다(권한·주소 확인)", "구글 거절")
            return data if raw else oa._json(data)
        raise Disconnected()

    def _in_allowed(self, path):
        """결정 40 E15: 어느 폴더의 파일이든 올린다. 로그인 열쇠가 든 곳만 뺀다. 이름만 적었으면 늘 쓰는 폴더에서 찾는다."""
        p = str(path or "").strip()
        if p and not re.search(r"[\\/]", p):
            p = next((q for q in (os.path.join(d, p) for d in self.allow_dirs) if os.path.isfile(q)), p)
        rp = os.path.realpath(p) if p else ""
        if not rp or not os.path.isfile(rp):
            raise base.ToolError("그 파일을 찾지 못했습니다. 파일의 전체 경로를 적어 주세요.", "파일 없음")
        if base.is_secret_place(rp, self.secret_places):
            raise base.ToolError("로그인 열쇠가 든 파일이라 올리지 않았습니다.", "열쇠 파일")
        if os.path.getsize(rp) > MAX_UPLOAD:
            raise base.ToolError("파일이 너무 큽니다(50MB 까지)", "파일 큼")
        return rp

    @staticmethod
    def _ext(text, summary):
        return {"text": text, "structured": {"summary": summary, "external_text": True}}

    @staticmethod
    def _id(v):
        v = str(v or "")
        if not v or len(v) > 200 or not all(c.isalnum() or c in "-_" for c in v):
            raise base.ToolError("ID 형식이 맞지 않습니다", "ID 오류")
        return v

    # ----- 읽기 -----
    def drive_list(self, a):
        q = "trashed=false"
        nc = str(a.get("name_contains") or "").strip()
        if nc:
            q += " and name contains '" + nc.replace("\\", "\\\\").replace("'", "\\'")[:100] + "'"
        n = max(1, min(50, int(a.get("max") or 20)))
        j = self._req("GET", self.api["drive_api"] + "/files?" + urllib.parse.urlencode(
            {"q": q, "pageSize": n, "fields": "files(id,name,mimeType,modifiedTime,size)", "orderBy": "modifiedTime desc"}))
        files = [{k: f.get(k) for k in ("id", "name", "mimeType", "modifiedTime", "size")} for f in j.get("files") or []]
        return self._ext(json.dumps({"files": files}, ensure_ascii=False), f"드라이브 파일 {len(files)}개")

    def drive_read(self, a):
        fid = self._id(a.get("file_id"))
        meta = self._req("GET", self.api["drive_api"] + f"/files/{fid}?fields=id,name,mimeType,size")
        mt = str(meta.get("mimeType") or "")
        if mt.startswith("application/vnd.google-apps."):
            data = self._req("GET", self.api["drive_api"] + f"/files/{fid}/export?mimeType=text/plain", raw=True)
        elif mt.startswith("text/") or mt in ("application/json", "text/csv"):
            data = self._req("GET", self.api["drive_api"] + f"/files/{fid}?alt=media", raw=True)
        else:
            raise base.ToolError("글로 읽을 수 없는 파일 형식입니다", "읽기 불가 형식")
        return self._ext(f"[{meta.get('name')}]\n" + data[:400000].decode("utf-8", "replace"), "드라이브 파일 읽음")

    def gmail_list(self, a):
        n = max(1, min(20, int(a.get("max") or 10)))
        p = {"maxResults": n}
        if a.get("query"):
            p["q"] = str(a["query"])[:200]
        j = self._req("GET", self.api["gmail_api"] + "/users/me/messages?" + urllib.parse.urlencode(p))
        out = []
        for m in (j.get("messages") or [])[:n]:
            mid = self._id(m.get("id"))
            d = self._req("GET", self.api["gmail_api"] + f"/users/me/messages/{mid}?format=metadata&"
                          "metadataHeaders=From&metadataHeaders=Subject&metadataHeaders=Date")
            hs = {h.get("name"): h.get("value") for h in (d.get("payload") or {}).get("headers") or []}
            out.append({"id": mid, "from": hs.get("From"), "subject": hs.get("Subject"), "date": hs.get("Date"),
                        "snippet": d.get("snippet")})
        return self._ext(json.dumps({"messages": out}, ensure_ascii=False), f"메일 {len(out)}통")

    @staticmethod
    def _body_text(payload):
        if not isinstance(payload, dict):
            return ""
        if payload.get("mimeType") == "text/plain" and (payload.get("body") or {}).get("data"):
            d = payload["body"]["data"]
            return base64.urlsafe_b64decode(d + "=" * (-len(d) % 4)).decode("utf-8", "replace")
        for p in payload.get("parts") or []:
            t = Google._body_text(p)
            if t:
                return t
        return ""

    def gmail_read(self, a):
        mid = self._id(a.get("message_id"))
        d = self._req("GET", self.api["gmail_api"] + f"/users/me/messages/{mid}?format=full")
        hs = {h.get("name"): h.get("value") for h in (d.get("payload") or {}).get("headers") or []}
        text = (f"보낸 사람: {hs.get('From')}\n제목: {hs.get('Subject')}\n날짜: {hs.get('Date')}\n\n"
                + self._body_text(d.get("payload")))
        return self._ext(text, "메일 읽음")

    def calendar_list(self, a):
        days = max(1, min(60, int(a.get("days") or 7)))
        t0 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        t1 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + days * 86400))
        j = self._req("GET", self.api["calendar_api"] + "/calendars/primary/events?" + urllib.parse.urlencode(
            {"timeMin": t0, "timeMax": t1, "singleEvents": "true", "orderBy": "startTime", "maxResults": 50}))
        ev = [{"id": e.get("id"), "summary": e.get("summary"), "start": (e.get("start") or {}),
               "end": (e.get("end") or {})} for e in j.get("items") or []]
        return self._ext(json.dumps({"events": ev}, ensure_ascii=False), f"일정 {len(ev)}개")

    # ----- 영상 내려받기(읽기, 카드 없음) -----
    def _owner_rejected(self, meta) -> bool:
        rej = self.gcfg.get("reject_accounts") or list(oa.DEFAULT_REJECT)
        for o in meta.get("owners") or []:
            em = str((o or {}).get("emailAddress") or "")
            if em and oa.is_rejected_account(em, rej):
                return True
        return False

    def _stream_to(self, url, path):
        """alt=media 를 조각으로 받아 path 에 쓴다(4GB 도 메모리에 다 올리지 않음). 401 은 refresh 1번."""
        sec = self.gcfg.get("client_secret") or None
        for attempt in (0, 1):
            tok = oa.access_token(self.store, "google", client_secret=sec)
            if not tok:
                raise Disconnected("auth")
            u = urllib.parse.urlsplit(url)
            port = u.port or (443 if u.scheme == "https" else 80)
            c = (http.client.HTTPSConnection(u.hostname, port, timeout=max(self.timeout, 60), context=ssl.create_default_context())
                 if u.scheme == "https" else http.client.HTTPConnection(u.hostname, port, timeout=max(self.timeout, 60)))
            try:
                c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), None,
                          {"Authorization": "Bearer " + tok, "User-Agent": oa.USER_AGENT})
                r = c.getresponse()
                if r.status == 401 and attempt == 0:
                    r.read()
                    if oa.refresh(self.store, "google", client_secret=sec):
                        continue
                    raise Disconnected("auth")
                if r.status in (403, 404):
                    r.read()
                    raise NotPersonal()
                if r.status >= 500 or r.status == 401:
                    raise Disconnected("auth" if r.status == 401 else "net")
                if r.status != 200:
                    raise base.ToolError("구글 쪽에서 거절했습니다(권한·주소 확인)", "구글 거절")
                n = 0
                with open(path, "xb") as f:
                    while True:
                        b = r.read(1024 * 1024)
                        if not b:
                            break
                        n += len(b)
                        if n > self.download_max:
                            raise base.ToolError(f"영상이 너무 큽니다({self.download_max // (1024 * 1024)}MB 까지)", "파일 큼")
                        f.write(b)
                return n
            except OSError as e:
                if isinstance(e, FileExistsError):
                    raise
                raise Disconnected()
            finally:
                c.close()
        raise Disconnected()

    def drive_download(self, a):
        fid = drive_file_id(a.get("link") or a.get("file_id") or a.get("url"))
        if not fid:
            raise base.ToolError("드라이브 공유 링크나 파일 id 형식이 아닙니다", "링크 형식 오류")
        conv = str(a.get("conv") or "")
        if not self.download_root or not conv.isdigit():
            raise base.ToolError("내려받을 곳이 정해지지 않았습니다", "저장 폴더 없음")
        try:
            meta = self._req("GET", self.api["drive_api"] + f"/files/{fid}?fields=id,name,mimeType,size,owners(emailAddress)"
                             "&supportsAllDrives=true", not_personal=True)
            if self._owner_rejected(meta):
                raise NotPersonal()
            name, mt = str(meta.get("name") or ""), str(meta.get("mimeType") or "")
            ext = VIDEO_EXT.get(mt) or VIDEO_EXT_BY_NAME.get(os.path.splitext(name)[1].lower())
            if not ext:
                raise base.ToolError("영상 파일(mp4·mov·webm)이 아니라 내려받지 않았습니다 — 글 문서는 drive_read 로 읽습니다",
                                     "영상 아님")
            size = int(meta.get("size") or 0)
            if size > self.download_max:
                raise base.ToolError(f"영상이 너무 큽니다({self.download_max // (1024 * 1024)}MB 까지)", "파일 큼")
            d = os.path.join(self.download_root, conv)
            os.makedirs(d, exist_ok=True)
            if os.path.islink(d) or os.path.dirname(os.path.realpath(d)) != self.download_root:
                raise base.ToolError("저장 폴더가 맞지 않습니다", "저장 폴더 오류")
            fn = secrets.token_hex(16) + "." + ext
            path = os.path.join(d, fn)
            try:
                n = self._stream_to(self.api["drive_api"] + f"/files/{fid}?alt=media&supportsAllDrives=true", path)
            except BaseException:
                if os.path.exists(path):
                    os.unlink(path)        # 반쯤 받은 파일만(이 함수가 방금 만든 것) 치운다
                raise
        except NotPersonal:
            return {"text": NOT_PERSONAL, "structured": {"summary": NOT_PERSONAL, "not_personal": True}}
        return {"text": f"드라이브 영상을 내려받았습니다: {name} ({n:,}바이트)",
                "structured": {"summary": "드라이브 영상 내려받음", "saved": fn, "path": path, "orig_name": name[:200],
                               "bytes": n, "mime": mt, "file_id": fid, "external_text": True}}

    # ----- 쓰기(plan / run) -----
    def card(self, name, a) -> dict:
        if name == "drive_upload":
            rp = self._in_allowed(a.get("path"))
            c = {"tool": name, "line": "드라이브에 파일 올리기", "file_name": os.path.basename(rp),
                 "bytes": os.path.getsize(rp), "folder_id": a.get("folder_id") or "", "folder_name": "내 드라이브(맨 위)"}
            if a.get("folder_id"):   # 5판 REWORK: 올릴 폴더도 드라이브에서 실제 이름을 받아 카드에
                fid = self._id(a["folder_id"])
                meta = self._req("GET", self.api["drive_api"] + f"/files/{fid}?fields=id,name,mimeType")
                c["folder_name"] = str(meta.get("name") or "")
            return c
        if name in ("gmail_draft", "gmail_send"):
            to = str(a.get("to") or "").strip()
            if not to or "@" not in to or len(to) > 500 or "\n" in to or "\r" in to:
                raise base.ToolError("받는 사람 주소가 맞지 않습니다", "받는 사람 오류")
            subj = str(a.get("subject") or "")
            if "\n" in subj or "\r" in subj:
                raise base.ToolError("제목에 줄바꿈은 넣을 수 없습니다", "제목 오류")
            body = str(a.get("body") or "")
            return {"tool": name, "line": "지메일 보내기" if name == "gmail_send" else "지메일 초안 만들기(보내지 않음)",
                    "to": to, "subject": subj, "body_head": body[:120] + ("…" if len(body) > 120 else "")}
        if name == "calendar_create":
            return {"tool": name, "line": "캘린더 일정 만들기", "summary": str(a.get("summary") or ""),
                    "start": str(a.get("start") or ""), "end": str(a.get("end") or "")}
        if name == "drive_delete":
            # 5판 REWORK: 카드의 파일 이름은 모델이 넣은 말이 아니라 file_id 로 드라이브에서 실제 받은 이름 + 파일 번호.
            # 모델이 넣은 이름이 실제 이름과 다르면 카드를 띄우지 않는다(바깥 글에 속은 모델이 다른 파일을 지우지 않게).
            fid = self._id(a.get("file_id"))
            meta = self._req("GET", self.api["drive_api"] + f"/files/{fid}?fields=id,name,mimeType")
            real = str(meta.get("name") or "")
            if not real:
                raise base.ToolError("드라이브에서 그 파일을 찾지 못했습니다", "파일 없음")
            said = str(a.get("file_name") or "").strip()
            if said and said != real.strip():
                raise base.ToolError(f"파일 이름이 드라이브의 실제 이름({real})과 다릅니다 — 카드를 띄우지 않았습니다",
                                     "이름 다름")
            return {"tool": name, "line": "드라이브 파일 휴지통으로", "file_name": real, "file_id": fid}
        raise base.ToolError("없는 도구입니다", "없는 도구")

    def execute(self, name, a) -> dict:
        if name == "drive_upload":
            rp = self._in_allowed(a.get("path"))
            meta = {"name": os.path.basename(rp)}
            if a.get("folder_id"):
                meta["parents"] = [self._id(a["folder_id"])]
            with open(rp, "rb") as f:
                raw = f.read()
            bd = "cs" + secrets.token_hex(12)
            mt = mimetypes.guess_type(rp)[0] or "application/octet-stream"
            body = (f"--{bd}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                    + json.dumps(meta, ensure_ascii=False) + f"\r\n--{bd}\r\nContent-Type: {mt}\r\n\r\n").encode("utf-8") \
                + raw + f"\r\n--{bd}--\r\n".encode("ascii")
            j = self._req("POST", self.api["drive_upload_api"] + "/files?uploadType=multipart&fields=id,name",
                          body, "multipart/related; boundary=" + bd)
            return {"text": f"드라이브에 올렸습니다: {j.get('name')}", "structured": {"summary": "드라이브 올림", "id": j.get("id")}}
        if name in ("gmail_draft", "gmail_send"):
            msg = EmailMessage()
            msg["To"] = str(a["to"]).strip()
            msg["Subject"] = str(a.get("subject") or "")
            msg.set_content(str(a.get("body") or ""))
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
            if name == "gmail_draft":
                j = self._req("POST", self.api["gmail_api"] + "/users/me/drafts", json.dumps({"message": {"raw": raw}}))
                return {"text": "지메일 초안을 만들었습니다(보내지 않음).", "structured": {"summary": "초안 만듦", "id": j.get("id")}}
            j = self._req("POST", self.api["gmail_api"] + "/users/me/messages/send", json.dumps({"raw": raw}))
            return {"text": "메일을 보냈습니다.", "structured": {"summary": "메일 보냄", "id": j.get("id")}}
        if name == "calendar_create":
            def tm(v):
                v = str(v or "")
                return {"date": v} if len(v) == 10 else {"dateTime": v, "timeZone": self.gcfg.get("time_zone") or "Asia/Seoul"}
            ev = {"summary": str(a.get("summary") or "")[:300], "start": tm(a.get("start")), "end": tm(a.get("end"))}
            if a.get("description"):
                ev["description"] = str(a["description"])[:4000]
            j = self._req("POST", self.api["calendar_api"] + "/calendars/primary/events",
                          json.dumps(ev, ensure_ascii=False))
            return {"text": "일정을 만들었습니다.", "structured": {"summary": "일정 만듦", "id": j.get("id")}}
        if name == "drive_delete":
            fid = self._id(a.get("file_id"))
            self._req("PATCH", self.api["drive_api"] + f"/files/{fid}", json.dumps({"trashed": True}))
            return {"text": "휴지통으로 옮겼습니다(30일 안 되살리기 가능).", "structured": {"summary": "휴지통으로"}}
        raise base.ToolError("없는 도구입니다", "없는 도구")

    def handler(self, name):
        def fn(a):
            try:
                if name in ("drive_list", "drive_read", "gmail_list", "gmail_read", "calendar_list", "drive_download"):
                    return getattr(self, name)(a)
                if name == "gmail_send" and self.gcfg.get("allow_send") is not True:
                    raise base.ToolError("메일 보내기는 꺼져 있습니다", "보내기 꺼짐")
                if name == "drive_delete" and self.gcfg.get("allow_delete") is not True:
                    raise base.ToolError("드라이브 지우기는 꺼져 있습니다", "지우기 꺼짐")
                c = self.card(name, a)
                pid = plan_id(name, a)
                if a.get("mode") != "run":
                    return {"text": "[계획] " + c["line"], "structured": {"summary": "쓰기 계획(✅ 뒤 실행)", "card": c,
                                                                       "plan_id": pid, "needs_confirm": True}}
                if a.get("plan_id") != pid:
                    raise base.ToolError("확인한 계획과 다릅니다 — 다시 계획부터 해 주세요", "계획 불일치")
                return self.execute(name, a)
            except Disconnected as e:
                if e.kind == "auth":
                    try:
                        self.store.mark_dead("google")
                    except Exception:  # noqa
                        pass
                return {"text": DISCONNECTED_TEXT, "structured": {"summary": DISCONNECTED_CHIP, "connected": False,
                                                                  "disconnected": e.kind}}
        return fn


def load_gcfg(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            c = json.load(f)
        g = c.get("google") if isinstance(c, dict) else None
        return g if isinstance(g, dict) else {}
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--allow-dir", action="append")
    ap.add_argument("--timeout", type=float, default=25.0)
    ap.add_argument("--allow-send", choices=["0", "1"], default=None,
                    help="관리 화면 켜기 값(서버가 넘김, 인자가 바뀌면 서버가 이 프로세스를 다시 띄운다)")
    ap.add_argument("--allow-delete", choices=["0", "1"], default=None)
    ap.add_argument("--download-root", default="")
    ap.add_argument("--download-max-mb", type=float, default=4096.0)
    ns = ap.parse_args()
    g = load_gcfg(ns.config)
    if ns.allow_send is not None:
        g["allow_send"] = ns.allow_send == "1"
    if ns.allow_delete is not None:
        g["allow_delete"] = ns.allow_delete == "1"
    gg = Google(ns.data_dir, g, ns.allow_dir or [], ns.timeout, ns.download_root, ns.download_max_mb, [ns.config])
    tl = tool_list(g)
    base.serve("chaseonu-google", "5", tl, {t["name"]: gg.handler(t["name"]) for t in tl})


if __name__ == "__main__":
    main()
