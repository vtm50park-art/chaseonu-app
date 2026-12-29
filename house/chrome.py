# -*- coding: utf-8 -*-
"""전용 크롬 잇기 — 로그인이 남아 있는 전용 크롬에 넣은 확장(chrome_ext)과 이 집을 잇는다. 차선우가 연 탭만 다룬다.

  손(chrome_hand.py) → 이 파일 ⇄ ws://127.0.0.1:<문>/ext ⇄ 확장(chrome.debugger) ⇄ 탭

- 127.0.0.1 에서만 듣는다. 우리 확장의 번호(Origin)와 폴더에 써 둔 열쇠(HMAC, 열쇠는 오가지 않음)를 서로 확인한 뒤에만 잇는다.
- 끊기면 확장이 스스로 다시 잇고, 창이 닫혀 있으면 그 프로필로 켠다. 크롬은 평소 그대로 켠다(자동화 표시를 숨기거나 꾸미지 않는다).
- 연 주소·화면 글을 기록에 적지 않는다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time

import conf
from sites import Say

SRC = os.path.join(conf.HOUSE, "chrome_ext")
DEAD, SILENT = "화면 하나가 멈췄습니다", "크롬에서 답이 오지 않습니다"
LOST = "전용 크롬과 이어져 있지 않습니다"
MAX = 200_000_000


class Cut(Exception):
    """소켓이 닫힘."""


class Trouble(Say):
    """크롬이 돌려준 까닭 한 줄."""


def ext_id(key) -> str:
    return "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(base64.b64decode(key)).hexdigest()[:32])


def mac(key, text) -> str:
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


class Sock:
    """웹소켓 하나(서버 쪽)."""

    def __init__(self, s, rest=b""):
        self.s, self.buf, self.lock, self.open = s, bytearray(rest), threading.Lock(), True

    def _take(self, n) -> bytes:
        while len(self.buf) < n:
            d = self.s.recv(max(65536, min(n - len(self.buf), 1 << 20)))
            if not d:
                raise Cut()
            self.buf += d
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def recv(self) -> dict:
        parts, size = [], 0
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack(">H", self._take(2))[0] if n == 126 else struct.unpack(">Q", self._take(8))[0] if n == 127 else n
            if not b & 128 or size + n > MAX:
                raise Cut()
            k, d = self._take(4), self._take(n)
            if n:
                d = (int.from_bytes(d, "little") ^ int.from_bytes((k * (n // 4 + 1))[:n], "little")).to_bytes(n, "little")
            op = a & 15
            if op == 8:
                raise Cut()
            if op == 9:
                self._put(10, d)
            elif op < 3:
                parts.append(d)
                size += n
                if a & 128:
                    o = json.loads(b"".join(parts))
                    if not isinstance(o, dict):
                        raise Cut()
                    return o

    def _put(self, op, d):
        n = len(d)
        h = bytes([128 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n))
        with self.lock:
            self.s.sendall(h + d)

    def send(self, o) -> bool:
        try:
            self._put(1, json.dumps(o, ensure_ascii=False).encode("utf-8"))
            return True
        except OSError:
            return False

    def close(self):
        self.open = False
        for f in (lambda: self.s.shutdown(socket.SHUT_RDWR), self.s.close):
            try:
                f()
            except OSError:
                pass


class Chrome:
    def __init__(self, cfg, log, changed=None):
        t = cfg["tools"]
        self.home = os.path.join(cfg["data_dir"], "chrome")
        self.own, self.exe, self.args, self.dl = t["browser_profile_dir"], t.get("browser_executable") or "", list(t.get("browser_args") or []), t["browser_download_dir"]
        self.log, self.changed = log, changed or (lambda: None)
        with open(os.path.join(SRC, "manifest.json"), encoding="utf-8") as f:
            self.manifest = json.load(f)
        self.ext, self.folder = ext_id(self.manifest["key"]), os.path.join(self.home, "차선우 크롬 손")
        self.lock, self.ids, self.wait = threading.RLock(), 0, {}
        self.tabs, self.kids, self.kin, self.ears = {}, {}, {}, []      # 탭 {번호: {t,o,url,title}} · 안쪽 화면 {통로: 탭} · 듣는 이
        self.sock, self.on, self.cut, self.opened = None, threading.Event(), False, 0.0
        self.srv = socket.socket()
        if os.name == "nt":
            self.srv.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", -5), 1)
        else:
            self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.state = self._state()
        want = int(t.get("browser_link_port") or 0) or self.state.get("port") or 0
        for p in (want, want, want, 0):      # 막 껐다 켠 때는 앞 것이 문을 놓기를 잠깐 기다린다
            try:
                self.srv.bind(("127.0.0.1", p))
                break
            except OSError:
                time.sleep(0.4)
        self.port = self.srv.getsockname()[1]
        self._put_ext()
        self.srv.listen(16)
        threading.Thread(target=self._serve, daemon=True).start()

    # ---------------------------------------------------------------- 짝
    def _state(self) -> dict:
        try:
            with open(os.path.join(self.home, "pair.json"), encoding="utf-8") as f:
                d = json.load(f)
            if re.fullmatch(r"[0-9a-f]{64}", str(d.get("key"))):
                return d
        except (OSError, ValueError, AttributeError):
            pass
        return {"key": secrets.token_hex(32)}

    def _put_ext(self):
        """크롬에 넣을 폴더는 자료 폴더에 둔다(집을 새 판으로 바꿔도 자리가 그대로이게)."""
        os.makedirs(self.folder, exist_ok=True)
        body = {n: open(os.path.join(SRC, n), "rb").read() for n in ("manifest.json", "bg.js")}      # noqa: SIM115
        self.state["port"] = self.port
        body["pair.json"] = json.dumps(self.state).encode()
        for n, b in [*((os.path.join(self.folder, n), b) for n, b in body.items()), (os.path.join(self.home, "pair.json"), body["pair.json"])]:
            try:
                with open(n, "rb") as f:
                    if f.read() == b:
                        continue
            except OSError:
                pass
            with open(n + ".tmp", "wb") as f:
                f.write(b)
            os.replace(n + ".tmp", n)

    # ---------------------------------------------------------------- 듣기
    def _serve(self):
        while True:
            try:
                s, _a = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(s,), daemon=True).start()

    def _one(self, s):
        try:
            s.settimeout(10)
            d = b""
            while b"\r\n\r\n" not in d:
                x = s.recv(4096)
                if not x or len(d) > 16384:
                    return
                d += x
            head, _x, rest = d.partition(b"\r\n\r\n")
            ls = head.decode("latin-1").split("\r\n")
            h = {k.strip().lower(): v.strip() for k, _s, v in (x.partition(":") for x in ls[1:])}
            path = (ls[0].split(" ") + ["", ""])[1]
            if h.get("host") not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
                return self._http(s, 403, "")
            if h.get("upgrade", "").lower() != "websocket":
                return self._http(s, 200, self._hello()) if path.split("?")[0] == "/hello" else self._http(s, 404, "")
            if path != "/ext" or h.get("origin") != "chrome-extension://" + self.ext:
                return self._http(s, 403, "")
            acc = base64.b64encode(hashlib.sha1((h.get("sec-websocket-key", "") + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            s.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._ext(Sock(s, rest))
        except (OSError, Cut, ValueError, KeyError, TypeError):
            pass
        finally:
            try:
                s.close()
            except OSError:
                pass

    @staticmethod
    def _http(s, code, body):
        b = body.encode()
        s.sendall(f"HTTP/1.1 {code} X\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'none'; style-src 'unsafe-inline'\r\nX-Frame-Options: DENY\r\nContent-Length: {len(b)}\r\nConnection: close\r\n\r\n".encode() + b)

    def _hello(self) -> str:
        """크롬을 켤 때 잠깐 뜨는 화면. 확장이 있으면 곧 스스로 닫히고, 없으면 넣는 법이 보인다."""
        return ("<!doctype html><html lang=ko><meta charset=utf-8><meta http-equiv=refresh content=3><title>차선우 크롬</title><style>body{font:18px/1.7 'Malgun Gothic',sans-serif;max-width:640px;margin:12vh auto;padding:0 24px;color:#1d2433;word-break:keep-all}"
                "h1{font-size:26px}li{margin:10px 0}</style>" +
                ("<h1>이어졌습니다</h1><p>이 탭은 닫으셔도 됩니다.</p>" if self.on.is_set() else
                 "<h1>잇는 중입니다</h1><p>몇 초 안에 이어지고 이 탭은 스스로 닫힙니다.</p><p>그대로면 처음 한 번만 이렇게 넣으면 됩니다.</p><ol><li>주소 칸에 <b>chrome://extensions</b> 를 넣고 엔터</li><li>오른쪽 위 「개발자 모드」 켜기</li>"
                 "<li>왼쪽 위 「압축해제된 확장 프로그램 로드」 → 이 폴더 고르기<br><b style='word-break:break-all'>" + html.escape(self.folder) + "</b></li></ol>"))

    def _ext(self, k):
        n = secrets.token_hex(16)
        k.send({"t": "hi", "n": n})
        m = k.recv()
        me, mn = str(m.get("me") or ""), str(m.get("n") or "")
        if m.get("t") != "hi" or not re.fullmatch(r"[0-9a-f]{32}", me) or not re.fullmatch(r"[0-9a-f]{32}", mn) or not hmac.compare_digest(mac(self.state["key"], f"ext|{n}|{mn}|{me}"), str(m.get("mac") or "")):
            return
        old = self.sock
        if old:
            old.close()
            end = time.time() + 5
            while self.sock is old and time.time() < end:
                time.sleep(0.02)
        self.sock = k
        k.send({"t": "ok", "mac": mac(self.state["key"], f"app|{mn}|{n}"), "v": self.manifest["version"]})
        k.s.settimeout(70)      # 확장은 20초마다 신호를 보낸다
        why = ""
        try:
            while True:
                m = k.recv()
                if "id" in m:
                    w = self.wait.pop(m["id"], None)
                    if w:
                        w["r"] = m
                        w["ev"].set()
                elif m.get("e"):
                    self._event(m, k)
        except (OSError, Cut, ValueError) as e:
            why = type(e).__name__
        finally:
            self._drop(k, why)

    def _drop(self, k, why):
        """끊긴 줄 하나를 치운다. 읽는 쪽이 알아채든 보내다가 알아채든 한 번만."""
        k.close()
        with self.lock:
            if self.sock is not k:
                return
            self.sock, self.opened = None, 0.0      # 크롬이 닫힌 것이면 바로 다시 켤 수 있게
            self.on.clear()
            ws, self.wait, self.tabs, self.kids, self.kin = self.wait, {}, {}, {}, {}
        for w in ws.values():
            w["ev"].set()
        self.log("chrome_off", why=why)
        self._tell("off", 0, "", {})
        self.changed()

    def _event(self, m, k):
        e = m["e"]
        if e == "tabs":
            for v in m.get("tabs") or []:
                self._add(v)
            if self.sock is k:
                self.on.set()
                self.log("chrome_on")
                self.changed()
        elif e == "pop":
            self._add(m)
            self._tell("pop", m["tab"], "", m)
        elif e == "gone":
            self.tabs.pop(m["tab"], None)
            self.cut = self.cut or m.get("why") == "canceled_by_user"
            self.kids = {a: b for a, b in self.kids.items() if b != m["tab"]}
            self._tell("gone", m["tab"], "", m)
        elif e == "file":
            self._tell("file", 0, "", m)
        elif e == "cdp":
            tab, sid, method, p = m["tab"], m.get("sid") or "", m["method"], m.get("params") or {}
            if method == "Page.screencastFrame":
                return
            if method == "Target.attachedToTarget":
                i = p.get("targetInfo") or {}
                self.kids[p["sessionId"]] = tab
                self.kin[p["sessionId"]] = {"type": i.get("type"), "frame": i.get("targetId"), "up": sid}
            elif method == "Target.detachedFromTarget":
                self.kids.pop(p.get("sessionId"), None)
                self.kin.pop(p.get("sessionId"), None)
            elif method == "Inspector.targetCrashed" and not sid:      # 그 화면만 죽음. 기다리던 일은 영영 답이 없으므로 바로 놓는다
                self.bury(tab)
            elif method == "Page.frameNavigated" and not sid and not (p.get("frame") or {}).get("parentId") and tab in self.tabs:
                self.tabs[tab]["url"] = p["frame"].get("url")
            self._tell(method, tab, sid, p)

    def bury(self, tab):
        """답이 없는 탭 하나를 치운다. 기다리던 일은 DEAD 로 끝난다."""
        with self.lock:
            self.tabs.pop(tab, None)
            ws = [w for w in self.wait.values() if w.get("tab") == tab]
        self.log("chrome_tab_dead")
        self.post("close", tab=tab)
        for w in ws:
            w["r"] = {"x": DEAD}
            w["ev"].set()

    def _tell(self, *a):
        for f in list(self.ears):
            try:
                f(*a)
            except Exception as e:  # noqa
                self.log("chrome_ear", err=type(e).__name__)

    def _add(self, v):
        if v["tab"] not in self.tabs:
            self.tabs[v["tab"]] = {x: v.get(x) for x in ("t", "o", "url", "title")}
            for method, p in (("Inspector.enable", {}), ("Page.enable", {}), ("Runtime.enable", {}), ("Network.enable", {"maxTotalBufferSize": 1, "maxResourceBufferSize": 1, "maxPostDataSize": 0}), ("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True}),
                              ("Emulation.setFocusEmulationEnabled", {"enabled": True}), ("Page.startScreencast", {"format": "jpeg", "quality": 1, "maxWidth": 16, "maxHeight": 16})):
                # 뒤에 있는 탭도 그려지고 글이 들어가게(앞에 보고 계신 탭을 바꾸지 않는다)
                self.post("cmd", tab=v["tab"], method=method, params=p)

    # ---------------------------------------------------------------- 보내기
    def post(self, m, **a):
        """보내고 바로 돌아온다. 돌려준 것을 done() 에 주면 크롬이 그 일을 마칠 때까지 기다린다."""
        w = {"ev": threading.Event(), "r": None, "tab": a.get("tab")}
        with self.lock:
            self.ids += 1
            i, k = self.ids, self.sock
            if k:
                self.wait[i] = w
        if not k or not k.send(dict(a, id=i, m=m)):
            self.wait.pop(i, None)
            w["ev"].set()
            if k:
                self._drop(k, "send")
        return w

    def ask(self, m, wait=60, **a) -> dict:
        w = {"ev": threading.Event(), "r": None, "tab": a.get("tab")}
        with self.lock:
            self.ids += 1
            i, k = self.ids, self.sock
            self.wait[i] = w
        try:
            if k is None:
                raise Trouble(LOST)
            if not k.send(dict(a, id=i, m=m)):
                self._drop(k, "send")
                raise Trouble(LOST)
            if not w["ev"].wait(wait):
                raise Trouble(SILENT)
            if w["r"] is None:
                raise Trouble(LOST)
            if "x" in w["r"]:
                x = str(w["r"]["x"])
                try:
                    x = str(json.loads(x)["message"])
                except (ValueError, KeyError, TypeError):
                    pass
                raise Trouble(x)
            return w["r"]["r"]
        finally:
            self.wait.pop(i, None)

    def cdp(self, tab, method, params=None, sid="", wait=60) -> dict:
        return self.ask("cmd", wait, tab=tab, sid=sid, method=method, params=params or {})

    # ---------------------------------------------------------------- 켜기
    def public(self) -> dict:
        return {"on": self.on.is_set(), "folder": self.folder, "put": bool(self.where()[1])}

    def _exe(self) -> str:
        if self.exe:
            return self.exe
        if os.name != "nt":
            return next((p for p in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome") if os.path.isfile(p)), "")
        for b in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            p = os.path.join(os.environ.get(b) or "", "Google", "Chrome", "Application", "chrome.exe")
            if os.environ.get(b) and os.path.isfile(p):
                return p
        return ""

    def where(self) -> tuple:
        """우리 확장이 들어 있는 크롬 자리 (자료 폴더, 프로필). 전용 폴더가 먼저, 없으면 평소 크롬에 넣으신 프로필."""
        usual = os.path.join(os.environ.get("LOCALAPPDATA") or "", "Google", "Chrome", "User Data") if os.name == "nt" else ""
        for d in (self.own, usual):
            got = []
            for n in os.listdir(d) if d and os.path.isdir(d) else []:
                if not re.fullmatch(r"(?i)default|profile \d{1,4}", n):
                    continue
                for f in ("Secure Preferences", "Preferences"):
                    try:
                        with open(os.path.join(d, n, f), encoding="utf-8") as h:
                            e = ((json.load(h).get("extensions") or {}).get("settings") or {}).get(self.ext)
                    except (OSError, ValueError, AttributeError):
                        continue
                    if isinstance(e, dict) and e.get("path"):
                        got.append((str(e.get("last_update_time") or e.get("first_install_time") or "0").rjust(20, "0"), n))
                        break
            if got:
                return d, max(got)[1]
        return self.own, ""

    def ready(self, wait=20.0, tell=None):
        """이어져 있으면 바로, 아니면 잠깐 기다렸다가 전용 크롬을 켠다. 이어지지 않으면 Trouble(무엇을 하면 되는지 한 줄)."""
        if not (self.on.is_set() or self.on.wait(3.0 if self.where()[1] else 0.2)):
            if tell:
                tell("전용 크롬을 여는 중")
            self.open()
            if not self.on.wait(wait if self.where()[1] or self.args else 2):
                raise Trouble("전용 크롬에 확장이 아직 이어지지 않았습니다. 방금 열린 크롬 창에 적힌 세 줄대로 한 번만 넣으면 이어집니다" if not self.where()[1] else "전용 크롬은 열렸는데 확장이 답하지 않습니다. 그 창의 chrome://extensions 에서 「차선우 크롬 손」 을 켜면 이어집니다")
        if self.cut:      # 크롬 위쪽 줄의 「취소」 로 손을 뗐던 탭을 다시 잡는다
            self.cut = False
            self.ask("regrab", 10)

    def open(self):
        exe = self._exe()
        if not exe:
            raise Trouble("이 PC 에서 크롬을 찾지 못했습니다. 크롬을 깔면 이어집니다")
        with self.lock:
            if time.time() - self.opened < 15:      # 막 켠 참이다
                return
            self.opened = time.time()
        d, prof = self.where()
        os.makedirs(d, exist_ok=True)
        go = [exe, f"--user-data-dir={d}", f"--profile-directory={prof or 'Default'}", "--no-first-run", "--no-default-browser-check", *self.args, f"http://127.0.0.1:{self.port}/hello"]
        if d != self.own:
            go = [x for x in go if not x.startswith("--user-data-dir")]
        kw = {"start_new_session": True}
        if os.name == "nt":      # 집의 자식으로 두지 않는다 — 집을 껐다 켜도 크롬은 그대로다
            go, kw = ["cmd", "/c", "start", "", *go], {"creationflags": 0x08000000}
        try:
            self.proc = subprocess.Popen(go, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)
        except OSError:
            raise Trouble("크롬이 켜지다 멈췄습니다. 크롬을 한 번 직접 연 뒤 다시 시키시면 됩니다") from None

    def close(self):
        self.srv.close()
        k = self.sock
        if k:
            k.close()


if __name__ == "__main__":
    sys.exit("app.py 가 부른다")
