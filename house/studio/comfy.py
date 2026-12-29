# -*- coding: utf-8 -*-
"""그림 엔진과 이야기하기 — 넣기 · 진행(웹소켓) · 끝난 것 읽기 · 멈춤 · 메모리 비우기. 표준 라이브러리만.

한 번에 하나만 넣고, 같은 실패를 스스로 되풀이하지 않는다. 진행 소식이 끊겨도 끝났는지는 기록(/history)으로 안다.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import socket
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import guard, why

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class Ears(threading.Thread):
    """진행 소식. 한 걸음(step)·지금 도는 부품을 알려 준다. 안 들려도 일은 된다."""

    def __init__(self, url, cid, tell):
        super().__init__(daemon=True, name="studio-ears")
        self.url, self.cid, self.tell, self.over, self.ready, self.sock = url, cid, tell, False, threading.Event(), None

    def run(self):
        try:
            u = urllib.parse.urlsplit(self.url)
            self.sock = s = socket.create_connection((u.hostname, u.port or 80), timeout=10)
            s.sendall((f"GET {u.path.rstrip('/')}/ws?clientId={self.cid} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
            f = s.makefile("rb")
            if b" 101 " not in f.readline():
                return
            while f.readline().strip():
                pass
            s.settimeout(None)
            self.ready.set()
            whole = b""
            while not self.over:
                a = f.read(2)
                if len(a) < 2:
                    return
                fin, op, n = a[0] & 0x80, a[0] & 15, a[1] & 127
                n = struct.unpack(">H", f.read(2))[0] if n == 126 else struct.unpack(">Q", f.read(8))[0] if n == 127 else n
                d = f.read(n)
                if op == 8:
                    return
                if op == 9:      # ping → pong
                    m = os.urandom(4)
                    s.sendall(bytes([0x8A, 0x80 | len(d)]) + m + bytes(x ^ m[i % 4] for i, x in enumerate(d)))
                elif op in (0, 1):
                    whole += d
                    if fin:
                        t, whole = whole, b""
                        try:
                            o = json.loads(t)
                        except ValueError:
                            continue
                        self.tell(o.get("type"), o.get("data") or {})
        except (OSError, struct.error, ValueError):
            pass
        finally:
            self.ready.set()

    def close(self):
        self.over = True
        try:
            self.sock.shutdown(2)
        except (OSError, AttributeError):
            pass


class Comfy:
    def __init__(self, url):
        self.base, self._info, self._pre = url, (0.0, {}), None

    def url(self) -> str:
        """새 엔진은 /api 를 앞에 붙인 길만 남긴다. 되는 쪽을 한 번 알아 두고 쓴다."""
        if self._pre is None:
            for pre in ("/api", ""):
                try:
                    with _open(self.base() + pre + "/system_stats", timeout=4) as r:
                        if "system" in json.loads(r.read()):
                            self._pre = pre
                            break
                except urllib.error.HTTPError:
                    continue
                except (OSError, ValueError):
                    break
        return self.base() + (self._pre or "")

    def ask(self, path, body=None, timeout=30):
        d = json.dumps(body).encode() if body is not None else None
        with _open(urllib.request.Request(self.url() + path, d, {"Content-Type": "application/json"}), timeout=timeout) as r:
            b = r.read()
        return json.loads(b) if b.strip() else {}

    def nodes(self, fresh=False) -> dict:
        """엔진이 가진 부품 표. 꺼져 있으면 빈 것."""
        if fresh or not self._info[1] or time.time() - self._info[0] > 300:
            try:
                self._info = (time.time(), self.ask("/object_info", timeout=60))
            except (OSError, ValueError):
                self._info = (0.0, {})
        return self._info[1]

    def stats(self) -> dict:
        try:
            return self.ask("/system_stats", timeout=4)
        except (OSError, ValueError):
            return {}

    def free(self):
        """올려 둔 모델을 내리고 메모리를 비운다."""
        try:
            self.ask("/free", {"unload_models": True, "free_memory": True}, 10)
        except (OSError, ValueError):
            pass

    def put(self, raw: bytes, ext=".png") -> str:
        """그림을 엔진의 입력 폴더로 → 이름."""
        b, n = "s" + secrets.token_hex(8), "studio_" + secrets.token_hex(6) + ext
        body = f'--{b}\r\nContent-Disposition: form-data; name="image"; filename="{n}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + raw + f"\r\n--{b}--\r\n".encode()
        with _open(urllib.request.Request(self.url() + "/upload/image", body, {"Content-Type": "multipart/form-data; boundary=" + b}), timeout=60) as r:
            o = json.loads(r.read())
        return (o["subfolder"] + "/" if o.get("subfolder") else "") + o["name"]

    def get(self, x) -> bytes:
        q = urllib.parse.urlencode({k: x.get(k) or "" for k in ("filename", "subfolder", "type")})
        with _open(self.url() + "/view?" + q, timeout=600) as r:
            return r.read()

    @staticmethod
    def name(x) -> str:
        """나온 파일을 다음 단계가 바로 읽는 이름."""
        return (x["subfolder"] + "/" if x.get("subfolder") else "") + x["filename"] + f" [{x.get('type') or 'output'}]"

    def fit(self, wf) -> dict:
        """엔진 판에 맞춘다: 옛 판의 영상 저장 노드는 칸이 단순하다."""
        s = self._info[1].get("SaveVideo") if self._info[1] else None
        f = (((s or {}).get("input") or {}).get("required") or {}).get("format")
        if f and f[0] != "COMFY_DYNAMICCOMBO_V3":
            for n in wf.values():
                if n["class_type"] == "SaveVideo":
                    n["inputs"] = {"video": n["inputs"]["video"], "filename_prefix": n["inputs"]["filename_prefix"], "format": "mp4", "codec": "h264"}
        return wf

    def run(self, wf, stop, tell=lambda step, steps, node: None, limit=0.0) -> dict:
        """그래프 하나를 끝까지. {제목: [{filename,…}] 또는 글 목록}. 안 되면 Why, 멈추면 Stop."""
        guard.graph(wf)
        info = self.nodes()
        lost = [n["class_type"] for n in wf.values() if info and n["class_type"] not in info]
        if lost:
            raise why.Why("node", f"그림 엔진에 「{lost[0]}」 부품이 없어 멈췄습니다", what=lost)
        wf = self.fit(wf)
        cid, mine = secrets.token_hex(16), {"id": ""}

        def hear(kind, d):
            if d.get("prompt_id") in (None, mine["id"]):
                if kind == "progress":
                    tell(int(d.get("value") or 0), int(d.get("max") or 0), (wf.get(str(d.get("node"))) or {}).get("class_type") or "")
                elif kind == "executing" and d.get("node"):
                    tell(0, 0, (wf.get(str(d["node"])) or {}).get("class_type") or "")
        ears = Ears(self.url(), cid, hear)
        ears.start()
        ears.ready.wait(3)
        try:
            try:
                pid = mine["id"] = str(self.ask("/prompt", {"prompt": wf, "client_id": cid}, 60).get("prompt_id") or "")
            except urllib.error.HTTPError as e:
                raise why.refused(e.read(1 << 20), e.code, wf) from None
            except (OSError, ValueError):
                raise why.Why("engine", "그림 엔진이 꺼져 있어 멈췄습니다") from None
            t0, deaf = time.time(), 0
            while True:
                if stop.is_set() or limit and time.time() - t0 > limit:
                    for p, b in (("/queue", {"delete": [pid]}), ("/interrupt", {"prompt_id": pid})):
                        try:
                            self.ask(p, b, 10)
                        except (OSError, ValueError):
                            pass
                    if stop.is_set():
                        raise why.Stop()
                    raise why.Why("etc", "정해 둔 시간보다 오래 걸려 여기서 멈췄습니다", "더 작은 크기나 FAST 로 하면 됩니다")
                try:
                    h, deaf = self.ask("/history/" + pid, timeout=20).get(pid), 0
                except (OSError, ValueError):
                    h, deaf = None, deaf + 1
                    if deaf > 24:      # 12초쯤 답이 없으면 꺼진 것
                        raise why.Why("engine", "그림 엔진이 도는 중에 꺼졌습니다. 대개 그래픽 메모리가 모자랄 때입니다", "품질을 한 단계 낮춰 다시 누르면 됩니다. 스스로 되풀이하지는 않습니다") from None
                if h:
                    return self._read(h, wf)
                stop.wait(0.5)
        finally:
            ears.close()

    def _read(self, h, wf) -> dict:
        st = h.get("status") or {}
        for m in st.get("messages") or []:
            if isinstance(m, list) and m and m[0] == "execution_error":
                raise why.ran(m[1].get("exception_message") or m[1].get("exception_type") or "", m[1].get("node_type") or "")
            if isinstance(m, list) and m and m[0] == "execution_interrupted":
                raise why.Stop()
        if st.get("status_str") == "error":
            raise why.ran("")
        out = {}
        for k, n in (h.get("outputs") or {}).items():
            title = ((wf.get(k) or {}).get("_meta") or {}).get("title") or k
            fs = [x for v in n.values() if isinstance(v, list) for x in v if isinstance(x, dict) and x.get("filename")]
            out[title] = fs or [t for t in n.get("text") or [] if isinstance(t, str)]
        return out
