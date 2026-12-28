# -*- coding: utf-8 -*-
"""13판 받기 전 점검(덧붙임 ⑨) — ✅ 카드를 띄우기 전에 그 파일이 정말 받아지는지 앞부분만 읽어 본다. 파일은 저장하지 않는다.

앞 64KB(safetensors 는 머리까지, 최대 8MB)만 Range 로 읽고 바로 끊는다. HEAD 를 쓰지 않는 까닭: 사이트가 넘겨 주는 파일 주소는 GET 에만 서명된 경우가 많다.
돌려줌 {status, size, form, head}: form = safetensors · gguf · pickle · page(웹 화면 — login 이 참이면 로그인 페이지, sent 는 열쇠를 보냈나) · other.
"""
from __future__ import annotations

import json
import re
import urllib.parse

import lora_info

FIRST = 64 * 1024
HEAD_MAX = 8 * 1024 * 1024


class Hop(Exception):
    """사이트가 막은 답: resp 를 읽을 수 있을 때 던진다."""

    def __init__(self, status, resp, sent, hop=0):
        super().__init__(str(status))
        self.status, self.resp, self.sent, self.hop = status, resp, sent, hop


def _ranged(connect, headers, url, a, z, seen=None):
    """(상태, 전체 크기, 읽은 바이트, 첫 사이트에서 막혔나). connect(url) → (u, conn) · headers(u) → (머리글, 열쇠를 보냈나)"""
    cur = url
    for hop in range(7):
        u, conn = connect(cur)
        try:
            hk, sent = headers(u)
            if seen is not None:
                seen["url"], seen["sent"] = cur, seen.get("sent") or sent
            conn.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers=dict({"Range": f"bytes={a}-{z}", "Accept-Encoding": "identity"}, **hk))
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                cur = urllib.parse.urljoin(cur, r.getheader("Location") or "")
                continue
            if r.status in (401, 403):
                raise Hop(r.status, r, sent, hop)
            if r.status not in (200, 206):
                return r.status, None, b""
            m = re.search(r"/(\d+)\s*$", r.getheader("Content-Range") or "")
            cl = r.getheader("Content-Length") or ""
            size = int(m.group(1)) if m else int(cl) if r.status == 200 and cl.isdigit() else None
            if r.status == 200 and a:              # 이어 읽기를 안 해 주는 곳: 앞에서부터 읽어 필요한 데까지만
                data = r.read(z + 1)[a:]
            else:
                data = r.read(z - a + 1)
            return r.status, size, data
        finally:
            conn.close()
    return 310, None, b""


def probe(connect, headers, url, name="") -> dict:
    seen = {}
    st, size, data = _ranged(connect, headers, url, 0, FIRST - 1, seen)
    out = {"status": st, "size": size, "form": "other", "head": None}
    if st not in (200, 206):
        return out
    page = lora_info.page_of(data, seen.get("url"))
    if page:
        return dict(out, form="page", login=page == "login", sent=bool(seen.get("sent")))
    if data[:4] == b"GGUF":
        return dict(out, form="gguf")
    if data[:2] in (b"PK", b"\x80\x02", b"\x80\x04"):
        return dict(out, form="pickle")
    n = int.from_bytes(data[:8], "little") if len(data) >= 8 else 0
    if 2 <= n <= 256 * 1024 * 1024 and data[8:9] == b"{":
        out["form"] = "safetensors"
        if n <= HEAD_MAX:
            body = data[8:8 + n]
            if len(body) < n:
                body += _ranged(connect, headers, url, 8 + len(body), 7 + n)[2]
            try:
                o = json.loads(body[:n].decode("utf-8"))
                out["head"] = o if isinstance(o, dict) else None
            except ValueError:
                pass
    return out


def folder(kind, head) -> str:
    """머리의 칸 이름으로 본 자리. 모르면 받은 그대로."""
    want = lora_info.right_folder(kind, head)
    ks = [k for k in head or {} if k != "__metadata__"]
    if want == "checkpoints" == kind and ks and not lora_info.folder_of(head) and not any(lora_info._PART_KEY.match(k) or lora_info._EYE_KEY.search(k) for k in ks):
        return "diffusion_models"      # 처음 보는 본체라도 VAE·글 인코더가 안 들었으면 한 파일 모델이 아니다(13판 규칙 그대로)
    return want
