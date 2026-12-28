# -*- coding: utf-8 -*-
"""차선우 크롬 잇기(결정 54) — 본부장님이 로그인해 두신 차선우 전용 크롬(작업 표시줄, Profile 2) 안에서 크롬 손이 일하게 한다.

크롬 136 부터 기본 폴더의 크롬은 바깥 조종(remote debugging)을 받지 않는다. 그래서 그 크롬에 넣은 확장(chrome_ext)이 크롬의 정식 기능(chrome.debugger)으로
**차선우가 연 탭만** 잡고, 이 파일이 가운데에서 크롬 손(mcp/browser_hands.py)과 잇는다.

  크롬 손(Playwright connect_over_cdp) ⇄ ws /cdp/<열쇠> ⇄ 이 파일 ⇄ ws /ext ⇄ 확장 ⇄ 차선우 탭

- 127.0.0.1 에서만 듣는다. 확장 쪽은 ① 우리 확장의 번호(Origin) ② 앱이 만든 열쇠로 서로 확인(HMAC, 열쇠는 보내지 않음) ③ 처음 짝지을 때 앱이 차선우 프로필에 띄운 탭의 번호를 본 확장만, 그 뒤로는 그 크롬 하나만. 웹사이트·다른 프로그램·다른 프로필은 붙지 못한다.
- 크롬이 닫혀 있으면 그 프로필로 켠다. 다른 프로필·새 폴더로 넘어가지 않는다. 확장이 없으면 「차선우 크롬과 연결이 끊겼습니다」 한 줄(Problem)뿐.
- 연 주소·화면 글·주고받은 말을 어디에도 적지 않는다(CS-PRIV-01).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

SRC = Path(__file__).resolve().parent / "chrome_ext"
LOST = "차선우 크롬과 연결이 끊겼습니다"
MAX_MSG = 200_000_000
UP_MAX = 60_000_000
HERE = {"Browser.getWindowForTarget", "Browser.setWindowBounds", "Page.bringToFront", "Page.close", "Page.setDownloadBehavior", "DOM.setFileInputFiles"}      # 탭에 온 말 가운데 여기서 답하거나 다르게 하는 것


def ext_id(manifest: dict) -> str:
    return "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32])


def _mac(key: str, text: str) -> str:
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def why(r) -> str:
    """확장이 돌려준 까닭 한 줄(크롬의 말 그대로)."""
    if r is None:
        return LOST
    try:
        return str(json.loads(str(r["x"]))["message"])
    except (ValueError, KeyError, TypeError):
        return str(r["x"])


class Gone(Exception):
    pass


class Sock:
    """웹소켓 하나(서버 쪽). 파이썬 기본 묶음만 쓴다."""

    def __init__(self, s: socket.socket, rest: bytes):
        self.s, self.buf, self.lock, self.open = s, bytearray(rest), threading.Lock(), True

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            d = self.s.recv(max(65536, min(n - len(self.buf), 1 << 20)))
            if not d:
                raise Gone()
            self.buf += d
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def recv(self):
        parts, size = [], 0
        while True:
            a, b = self._take(2)
            n = b & 127
            if n == 126:
                n = struct.unpack(">H", self._take(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._take(8))[0]
            size += n
            if size > MAX_MSG or not b & 128:      # 보내는 쪽은 언제나 가려서 보내야 한다
                raise Gone()
            m = self._take(4)
            d = self._take(n)
            if n:
                d = (int.from_bytes(d, "big") ^ int.from_bytes((m * (n // 4 + 1))[:n], "big")).to_bytes(n, "big")
            op = a & 15
            if op == 8:
                raise Gone()
            if op == 9:
                self._put(10, d)
                size -= n
                continue
            if op == 10:
                size -= n
                continue
            parts.append(d)
            if a & 128:
                return json.loads(b"".join(parts).decode("utf-8"))

    def _put(self, op: int, d: bytes):
        n = len(d)
        h = bytes([128 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n))
        with self.lock:
            if not self.open:
                raise Gone()
            self.s.sendall(h + d)

    def send(self, o) -> bool:
        try:
            self._put(1, json.dumps(o, ensure_ascii=False).encode("utf-8", "surrogatepass"))
            return True
        except (OSError, Gone, ValueError):
            return False

    def close(self):
        self.open = False
        for f in (lambda: self.s.shutdown(socket.SHUT_RDWR), self.s.close):
            try:
                f()
            except OSError:
                pass


class Hand:
    """크롬 손 하나(Playwright 연결). 크롬 전체인 척하되 차선우 탭만 보인다."""

    def __init__(self, link, sock):
        self.link, self.sock, self.auto = link, sock, False
        self.main: dict = {}       # 탭 → 이 연결에서 부르는 이름
        self.alias: dict = {}      # 덧붙인 통로 이름 → 탭
        self.wide: set = set()     # 크롬 전체를 보는 통로 이름
        self.fetch = None          # 크롬 전체 붙잡기(켜져 있으면 그 설정)
        self.dl = ""
        self.n = 0

    def name(self, k):
        self.n += 1
        return f"{k}{self.n}"

    def ev(self, method, params, sid=""):
        self.sock.send(dict({"method": method, "params": params}, **({"sessionId": sid} if sid else {})))

    def info(self, tab):
        v = self.link.tabs[tab]
        op = self.link.tabs.get(v.get("o") or 0)
        return dict({"targetId": v["t"], "type": "page", "title": v.get("title") or "", "url": v.get("url") or "about:blank", "attached": True, "canAccessOpener": bool(op), "browserContextId": "chaseonu"},
                    **({"openerId": op["t"]} if op else {}))

    def show(self, tab):
        """이 탭이 있다고 알린다(한 번만)."""
        if tab in self.main or not self.auto or tab not in self.link.tabs:
            return
        self.main[tab] = self.name("t")
        if self.fetch is not None:
            self.link.ask("cmd", tab=tab, method="Fetch.enable", params=self.fetch)
        self.ev("Target.attachedToTarget", {"sessionId": self.main[tab], "targetInfo": self.info(tab), "waitingForDebugger": False})

    def drop(self, tab):
        s = self.main.pop(tab, None)
        for k in [k for k, v in self.alias.items() if v == tab]:
            del self.alias[k]
        if s:
            self.ev("Target.detachedFromTarget", {"sessionId": s, "targetId": self.link.targets.get(tab, "")})

    def tab_of(self, target):
        return next((k for k, v in self.link.tabs.items() if v["t"] == target), None)

    def run(self, m):
        i, sid = m.get("id"), m.get("sessionId") or ""
        back = {"id": i, **({"sessionId": sid} if sid else {})}
        try:
            r = self.do(m.get("method") or "", m.get("params") or {}, sid)
            self.sock.send(dict(back, result=r if isinstance(r, dict) else {}))
        except Problem as e:
            self.sock.send(dict(back, error={"code": -32000, "message": str(e)}))
        except Exception as e:  # noqa — 종류만
            self.sock.send(dict(back, error={"code": -32000, "message": type(e).__name__}))

    def quick(self, m) -> bool:
        """탭 하나에 그대로 넘기면 되는 말: 듣는 실에서 바로 넘기고(차례가 지켜진다) 답은 오는 대로 돌려준다."""
        sid, method, p = m.get("sessionId") or "", m.get("method") or "", m.get("params") or {}
        kid = ""
        if method.startswith("Fetch.") and sid in self.wide and p.get("requestId"):
            tab, kid, rid = str(p["requestId"]).split("|", 2)
            tab, p = int(tab), dict(p, requestId=rid)
        elif sid and sid not in self.wide and method not in HERE:
            tab = self.alias.get(sid) or next((k for k, v in self.main.items() if v == sid), None)
            if tab is None:
                tab, kid = self.link.kids.get(sid), sid
            if tab is None:
                return False
        else:
            return False

        def back(r):
            out = {"id": m.get("id"), **({"sessionId": sid} if sid else {})}
            self.sock.send(dict(out, error={"code": -32000, "message": why(r)}) if r is None or "x" in r else dict(out, result=r.get("r") or {}))
        if method == "Runtime.callFunctionOn" or method.startswith("Input."):
            self.link.last = tab
        self.link.post("cmd", back, tab=tab, sid=kid, method=method, params=p)
        return True

    def do(self, method, p, sid):
        if sid and sid not in self.wide:
            tab = self.alias.get(sid) or next((k for k, v in self.main.items() if v == sid), None)
            if tab is None:
                tab = self.link.kids.get(sid)
                if tab is None:
                    raise Problem("Session with given id not found.")
                kid = sid
            else:
                kid = ""
            return self.page(tab, kid, method, p)
        if method == "Browser.getVersion":
            return {"protocolVersion": "1.3", "product": "Chrome/" + (self.link.chrome or "0.0.0.0"), "revision": "", "userAgent": self.link.ua, "jsVersion": ""}
        if method == "Browser.setDownloadBehavior":
            self.dl = str(p.get("downloadPath") or self.dl)
            return {}
        if method == "Browser.cancelDownload":
            self.link.ask("stopfile", guid=p.get("guid"))
            return {}
        if method == "Target.setAutoAttach":
            if not sid:
                self.auto = True
                for t in sorted(self.link.tabs, key=lambda x: x == self.link.last):      # 마지막으로 일한 탭이 맨 뒤(크롬 손은 맨 뒤 탭부터 본다)
                    self.show(t)
            return {}
        if method == "Target.attachToBrowserTarget":
            s = self.name("w")
            self.wide.add(s)
            return {"sessionId": s}
        if method == "Target.attachToTarget":
            t = self.tab_of(p.get("targetId"))
            if t is None:
                raise Problem("No target with given id found")
            s = self.name("a")
            self.alias[s] = t
            return {"sessionId": s}
        if method == "Target.detachFromTarget":
            s = p.get("sessionId")
            self.alias.pop(s, None)
            if s in self.wide:
                self.wide.discard(s)
                if self.fetch is not None:
                    self.watch(None)
            return {}
        if method == "Target.createTarget":
            v = self.link.ask("new", wait=20)
            self.link.add(v)
            self.show(v["tab"])
            return {"targetId": v["t"]}
        if method in ("Target.closeTarget", "Target.activateTarget"):
            t = self.tab_of(p.get("targetId"))
            if t is not None:
                self.link.ask("close" if method == "Target.closeTarget" else "front", tab=t)
            return {"success": t is not None}
        if method == "Target.getTargetInfo":
            t = self.tab_of(p.get("targetId"))
            return {"targetInfo": self.info(t) if t is not None else {"targetId": "chaseonu", "type": "browser", "title": "", "url": "", "attached": True, "canAccessOpener": False}}
        if method == "Target.getTargets":
            return {"targetInfos": [self.info(t) for t in list(self.link.tabs)]}
        if method == "Target.getBrowserContexts":
            return {"browserContextIds": []}
        if method == "Fetch.enable":
            self.watch(p)
            return {}
        if method == "Fetch.disable":
            self.watch(None)
            return {}
        if method == "Storage.getCookies":
            t = next(iter(self.link.tabs), None)
            if t is None:
                return {"cookies": []}
            return self.link.ask("cmd", tab=t, method=method, params={})
        if method == "Chaseonu.guard":
            return self.link.ask("guard", on=bool(p.get("on")), wait=5)
        if method in ("Browser.close", "Target.setDiscoverTargets", "Security.setIgnoreCertificateErrors"):      # 크롬은 본부장님 것 — 닫지 않는다
            return {}
        raise Problem(f"'{method}' wasn't found")

    def page(self, tab, kid, method, p):
        if method in ("Browser.getWindowForTarget", "Browser.setWindowBounds"):
            return {"windowId": 1, "bounds": {}}
        if method == "Page.bringToFront":
            return self.link.ask("front", tab=tab)
        if method == "Page.close" and not kid:
            return self.link.ask("close", tab=tab)
        if method == "Page.setDownloadBehavior":
            return {}
        if method == "DOM.setFileInputFiles":
            try:
                return self.link.ask("cmd", tab=tab, sid=kid, method=method, params=p)
            except Problem:
                return self.give(tab, kid, p)
        return self.link.ask("cmd", tab=tab, sid=kid, method=method, params=p, wait=180)

    def give(self, tab, kid, p):
        """크롬이 확장에게 파일 자리를 넘기게 해 주지 않을 때(파일 접근 스위치 꺼짐): 앱이 파일을 읽어 그 칸에 넣는다."""
        call = lambda m, **a: self.link.ask("cmd", tab=tab, sid=kid, method=m, params=a)      # noqa: E731
        obj = p.get("objectId") or call("DOM.resolveNode", **{k: p[k] for k in ("nodeId", "backendNodeId") if k in p})["object"]["objectId"]
        files = [str(x) for x in p.get("files") or []]
        if sum(os.path.getsize(x) for x in files) > UP_MAX:
            raise Problem("파일이 너무 큽니다(60MB 까지).")
        import mimetypes
        key = "__" + secrets.token_hex(8)
        call("Runtime.callFunctionOn", objectId=obj, functionDeclaration="function(k){Object.defineProperty(this,k,{value:[],configurable:true})}", arguments=[{"value": key}])
        for x in files:
            call("Runtime.callFunctionOn", objectId=obj, functionDeclaration="function(k,n,t){this[k].push({n,t,b:[]})}",
                 arguments=[{"value": key}, {"value": os.path.basename(x)}, {"value": mimetypes.guess_type(x)[0] or ""}])
            with open(x, "rb") as f:
                while d := f.read(3_000_000):
                    call("Runtime.callFunctionOn", objectId=obj, functionDeclaration="function(k,s){const b=atob(s),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);this[k].at(-1).b.push(u)}",
                         arguments=[{"value": key}, {"value": base64.b64encode(d).decode()}])
        r = call("Runtime.callFunctionOn", objectId=obj, returnByValue=True, arguments=[{"value": key}], functionDeclaration="function(k){const d=new DataTransfer();for(const f of this[k])d.items.add(new File(f.b,f.n,{type:f.t}));delete this[k];"
                 "this.files=d.files;this.dispatchEvent(new Event('input',{bubbles:true,composed:true}));this.dispatchEvent(new Event('change',{bubbles:true}));return this.files.length}")
        if (r.get("result") or {}).get("value") != len(files):
            raise Problem("파일을 칸에 넣지 못했습니다.")
        return {}

    def watch(self, p):
        """크롬 전체 붙잡기 = 차선우 탭마다 붙잡기(안쪽 화면도)."""
        self.fetch = p
        for tab in list(self.link.tabs):
            for kid in [""] + [k for k, t in self.link.kids.items() if t == tab]:
                try:
                    self.link.ask("cmd", tab=tab, sid=kid, method="Fetch.enable" if p is not None else "Fetch.disable", params=p or {})
                except Problem:
                    pass

    def got(self, tab, kid, method, p):
        """크롬이 알려 온 것."""
        main = self.main.get(tab)
        if method == "Fetch.requestPaused" and self.fetch is not None:
            q = dict(p, requestId=f"{tab}|{kid}|{p['requestId']}")
            for s in self.wide:
                self.ev(method, q, s)
            return
        if method == "Page.downloadWillBegin":
            self.ev("Browser.downloadWillBegin", p)
            return
        if method == "Page.downloadProgress":
            if p.get("state") == "canceled":
                self.ev("Browser.downloadProgress", p)
            return                                      # 다 받은 것은 파일 자리를 안 뒤에(file)
        if main is None:
            return
        self.ev(method, p, kid or main)
        if not kid:
            for s, t in list(self.alias.items()):
                if t == tab and method != "Target.attachedToTarget":
                    self.ev(method, p, s)

    def file(self, guid, path, size):
        ok = False
        if path and self.dl:
            try:
                os.makedirs(self.dl, exist_ok=True)
                shutil.move(path, os.path.join(self.dl, guid))
                ok = True
            except OSError:
                pass
        self.ev("Browser.downloadProgress", {"guid": guid, "totalBytes": size or 0, "receivedBytes": size or 0, "state": "completed" if ok else "canceled"})


class Problem(Exception):
    pass


class ChromeLink:
    def __init__(self, home: str, port: int, profile: str = "Profile 2", executable: str = "", user_data: str = "", log=None):
        self.home, self.profile, self.exe, self.user_data = Path(home), profile, executable, user_data
        self.manifest = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
        self.ext, self.log = ext_id(self.manifest), log or (lambda *a, **k: None)
        self.lock, self.ids, self.wait = threading.RLock(), 0, {}
        self.tabs: dict = {}        # 탭 번호 → {t, o, url, title}
        self.targets: dict = {}
        self.kids: dict = {}        # 안쪽 화면 통로 → 탭
        self.sock = None
        self.on = threading.Event()
        self.ua = self.chrome = ""
        self.hands: list = []
        self.name = ""              # 이어진 크롬에 보이는 이름
        self.why = ""               # 붙지 못한 까닭(other = 다른 크롬에 넣은 확장)
        self.opened = 0.0
        self.cut = False            # 본부장님이 크롬 위쪽 줄의 「취소」 를 누르심 — 다시 시키실 때까지 손을 떼고 있는다
        self.last = None            # 마지막으로 일한 탭
        self.key = secrets.token_urlsafe(24)      # 크롬 손에게만 환경으로 넘기는 열쇠(실행 줄·기록·화면에 나오지 않는다)
        self.once: dict = {}        # 한 번 쓰고 버리는 들어오는 자리 → 끝나는 때
        self.lost_at = time.time()  # 앱을 막 켠 때도 확장이 스스로 다시 잇기를 먼저 기다린다
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            self.srv.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", -5), 1)      # 다른 프로그램이 같은 자리에 끼어들지 못하게
        else:
            self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        for k in range(20):                             # 앱을 막 껐다 켠 때: 앞 것이 자리를 놓기를 잠깐 기다린다
            try:
                self.srv.bind(("127.0.0.1", port))
                break
            except OSError:
                if k == 19:
                    raise
                time.sleep(0.25)
        self.port = self.srv.getsockname()[1]
        self.state = self._state()
        self.put_ext()
        self.srv.listen(16)
        threading.Thread(target=self._serve, name="chrome-link", daemon=True).start()

    # ---------- 짝 ----------
    def _state(self) -> dict:
        try:
            d = json.loads((self.home / "link.json").read_text(encoding="utf-8"))
            if re.fullmatch(r"[0-9a-f]{64}", str(d.get("key"))):
                return {"key": d["key"], "who": str(d.get("who") or "")}
        except (OSError, ValueError, AttributeError):
            pass
        return {"key": secrets.token_hex(32), "who": ""}

    def _keep(self):
        self.home.mkdir(parents=True, exist_ok=True)
        t = self.home / "link.json.tmp"
        t.write_text(json.dumps(self.state), encoding="utf-8")
        os.replace(t, self.home / "link.json")

    @property
    def folder(self) -> Path:
        """크롬에 넣을 폴더. 앱을 새 판으로 바꿔 끼워도 자리가 그대로이게 앱 폴더 밖(자료 폴더)에 둔다."""
        return self.home / "chaseonu-chrome"

    def put_ext(self):
        self._keep()
        self.folder.mkdir(parents=True, exist_ok=True)
        for n in ("manifest.json", "bg.js"):
            d = (SRC / n).read_bytes()
            if not (self.folder / n).is_file() or (self.folder / n).read_bytes() != d:
                (self.folder / n).write_bytes(d)
        (self.folder / "pair.json").write_text(json.dumps({"port": self.port, "key": self.state["key"]}), encoding="utf-8")

    def again(self):
        """다시 잇기: 지금 짝을 잊고 다음에 붙는 우리 확장을 새 짝으로."""
        with self.lock:
            self.state["who"], self.why, self.opened = "", "", 0.0
            self._keep()
            s = self.sock
        self._drop_sock(s)

    def _drop_sock(self, s):
        if s is None:
            return
        s.close()
        end = time.time() + 5
        while self.sock is s and time.time() < end:
            time.sleep(0.02)

    # ---------- 듣기 ----------
    def _serve(self):
        while True:
            try:
                s, _ = self.srv.accept()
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
                    s.close()
                    return
                d += x
            head, _, rest = d.partition(b"\r\n\r\n")
            ls = head.decode("latin-1").split("\r\n")
            h = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in ls[1:])}
            path = (ls[0].split(" ") + ["", ""])[1]
            host = h.get("host", "")
            if host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):      # 이름을 바꿔 들어오는 사이트(DNS 바꿔치기)
                return self._http(s, 403, "")
            if path == "/ready" and not h.get("origin") and hmac.compare_digest(h.get("x-key", "").encode("latin-1", "replace"), self.key.encode()):
                r = self.ready()
                if r["ok"]:
                    n = secrets.token_urlsafe(24)
                    self.once = {k: v for k, v in self.once.items() if v > time.time()}
                    self.once[n], r["once"] = time.time() + 30, n
                return self._http(s, 200, json.dumps(r, ensure_ascii=False))
            if h.get("upgrade", "").lower() != "websocket":
                return self._http(s, 200, self.page()) if path.split("?")[0] == "/hello" else self._http(s, 404, "")
            isext = path == "/ext" and h.get("origin") == "chrome-extension://" + self.ext
            ishand = path.startswith("/cdp/") and not h.get("origin") and self.once.pop(path[5:], 0) > time.time()
            if ishand:                                  # 손은 하나. 앞의 손이 뒷정리까지 끝낸 뒤에만 받는다(일하는 중인 손을 밀어내지 않는다)
                end = time.time() + 15
                while self.hands and time.time() < end:
                    time.sleep(0.05)
                ishand = not self.hands
            if not isext and not ishand:
                return self._http(s, 403, "")
            acc = base64.b64encode(hashlib.sha1((h.get("sec-websocket-key", "") + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            s.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            k = Sock(s, rest)
            (self._ext if isext else self._hand)(k)
        except (OSError, Gone, ValueError, KeyError, TypeError):
            pass
        finally:
            try:
                s.close()
            except OSError:
                pass

    @staticmethod
    def _http(s, code, body):
        b = body.encode("utf-8")
        s.sendall(f"HTTP/1.1 {code} X\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'none'; style-src 'unsafe-inline'\r\nX-Frame-Options: DENY\r\nContent-Length: {len(b)}\r\nConnection: close\r\n\r\n".encode() + b)

    def page(self) -> str:
        """크롬을 켤 때 잠깐 띄우는 화면. 확장이 있으면 곧 스스로 닫히고, 없으면 넣는 법이 보인다. 열쇠·연 주소는 적지 않는다."""
        import html
        return ("<!doctype html><html lang=ko><meta charset=utf-8><meta http-equiv=refresh content=3><title>차선우 크롬 잇기</title><style>body{font:18px/1.7 'Malgun Gothic',sans-serif;max-width:640px;margin:12vh auto;padding:0 24px;color:#1d2433;word-break:keep-all}"
                "h1{font-size:26px}li{margin:10px 0}</style>" +
                ("<h1>차선우 크롬과 이어졌습니다</h1><p>이 탭은 닫으셔도 됩니다.</p>" if self.on.is_set() else
                 "<h1>차선우 크롬을 잇는 중입니다</h1><p>몇 초 안에 이어지고 이 탭은 스스로 닫힙니다.</p><p>10초가 지나도 그대로면 처음 한 번만 아래처럼 넣어 주세요.</p><ol><li>주소 칸에 <b>chrome://extensions</b> 를 넣고 엔터</li><li>오른쪽 위 「개발자 모드」 켜기</li>"
                 "<li>「압축해제된 확장 프로그램 로드」 → 이 폴더 고르기<br><b style='word-break:break-all'>" + html.escape(str(self.folder)) + "</b></li></ol>"))

    # ---------- 확장 ----------
    def _ext(self, k: Sock):
        n = secrets.token_hex(16)
        k.send({"t": "hi", "n": n})
        m = k.recv()
        me, mn = str(m.get("me") or ""), str(m.get("n") or "")
        if m.get("t") != "hi" or not re.fullmatch(r"[0-9a-f]{32}", me) or not re.fullmatch(r"[0-9a-f]{32}", mn) or not hmac.compare_digest(_mac(self.state["key"], f"ext|{n}|{mn}|{me}"), str(m.get("mac") or "")):
            return
        with self.lock:
            if self.state["who"] and self.state["who"] != me:      # 다른 크롬(회사·본부장님 프로필)에 넣은 확장과는 잇지 않는다
                if self.on.is_set() or self.where()[2] != 1:
                    self.why = "other"
                    return
                self.state["who"] = ""                     # 앞 크롬에서 빼고 이 크롬에만 넣으셨다 — 옮겨 오신 것이다
            self.name = self.where()[1]
            if not self.state["who"]:                      # 확장을 넣으신 크롬이 곧 차선우 크롬이다(짝 열쇠를 가진 우리 확장만 여기까지 온다)
                self.state["who"], self.why = me, ""
                self._keep()
            old = self.sock
        self._drop_sock(old)                            # 앞 연결의 뒷정리(탭·기다리던 일·크롬 손)가 끝난 뒤에 새 연결을 세운다
        with self.lock:
            self.sock, self.why = k, ""
            self.ua = str(m.get("ua") or "")
            self.chrome = (re.search(r"Chrome/([\d.]+)", self.ua) or ["", ""])[1]
        k.send({"t": "ok", "mac": _mac(self.state["key"], f"app|{mn}|{n}"), "v": self.manifest["version"]})
        k.s.settimeout(70)                              # 확장은 20초마다 신호를 보낸다
        try:
            while True:
                m = k.recv()
                if "id" in m:
                    w = self.wait.pop(m["id"], None)
                    if w:
                        self._answer(w, m)
                elif m.get("e"):
                    self._event(m, k)
        finally:
            with self.lock:
                if self.sock is k:
                    self.sock, self.lost_at = None, time.time()
                    self.on.clear()
                    ws, self.wait = self.wait, {}
                    gone = list(self.tabs)
                    self.tabs, self.kids = {}, {}
                else:
                    ws, gone = {}, []
            for w in ws.values():
                self._answer(w, None)
            for h in list(self.hands) if gone or ws else []:
                h.sock.close()                          # 크롬 손은 다음 일에서 다시 잇는다
            k.close()

    @staticmethod
    def _answer(w, m):
        if "cb" in w:
            w["cb"](m)
        else:
            w["r"] = m
            w["ev"].set()

    def _light(self, tab):
        """뒤에 있는 탭은 크롬이 그리지 않아 캡처가 몇 초씩 멈춘다 → 아주 작은 화면 보내기를 켜 두면 보고 계신 탭을 바꾸지 않고도 그린다(그 그림은 버린다)."""
        for m, p in (("Page.enable", {}), ("Page.startScreencast", {"format": "jpeg", "quality": 1, "maxWidth": 16, "maxHeight": 16}), ("Network.setBypassServiceWorker", {"bypass": True})):
            self.post("cmd", tab=tab, method=m, params=p)

    def add(self, v):
        if v["tab"] not in self.tabs:
            self._light(v["tab"])
            self.tabs[v["tab"]] = {x: v.get(x) for x in ("t", "o", "url", "title")}
            self.targets[v["tab"]] = v["t"]

    def _event(self, m, k):
        e = m["e"]
        if e == "tabs":
            for v in m.get("tabs") or []:
                self.add(v)
            if self.sock is k:
                self.on.set()
        elif e == "pop":
            self.add(m)
            for h in list(self.hands):
                threading.Thread(target=self._quiet, args=(h.show, m["tab"]), daemon=True).start()      # 답을 기다리는 일은 듣는 실 밖에서
        elif e == "gone":
            self.tabs.pop(m["tab"], None)
            self.cut = self.cut or m.get("why") == "canceled_by_user"
            self.kids = {a: b for a, b in self.kids.items() if b != m["tab"]}
            for h in list(self.hands):
                h.drop(m["tab"])
        elif e == "file":
            for h in list(self.hands):
                h.file(m.get("guid"), m.get("path"), m.get("size"))
        elif e == "cdp":
            tab, kid, method, p = m["tab"], m.get("sid") or "", m["method"], m.get("params") or {}
            if method.startswith("Page.screencast"):
                return
            if method == "Target.attachedToTarget":
                self.kids[p["sessionId"]] = tab
                f = next((h.fetch for h in self.hands if h.fetch is not None), None)
                if f is not None:                       # 안쪽 화면은 멈춘 채 붙는다 — 풀리기 전에 붙잡기부터
                    self.post("cmd", tab=tab, sid=p["sessionId"], method="Fetch.enable", params=f)
            elif method == "Target.detachedFromTarget":
                self.kids.pop(p.get("sessionId"), None)
            elif method == "Target.targetInfoChanged" or method == "Page.frameNavigated" and not kid and not (p.get("frame") or {}).get("parentId"):
                v = self.tabs.get(tab)
                if v is not None and p.get("frame"):
                    v["url"] = p["frame"].get("url")
            for h in list(self.hands):
                h.got(tab, kid, method, p)

    @staticmethod
    def _quiet(fn, *a):
        try:
            fn(*a)
        except Problem:
            pass

    def post(self, m, cb=None, **a):
        """보내고 기다리지 않음. 답(또는 끊기면 None)은 cb 로."""
        with self.lock:
            self.ids += 1
            i, k = self.ids, self.sock
            if cb:
                self.wait[i] = {"cb": cb}
        if (not k or not k.send(dict(a, id=i, m=m))) and cb and self.wait.pop(i, None):
            cb(None)

    def ask(self, m, wait=60, **a) -> dict:
        w = {"ev": threading.Event(), "r": None}
        with self.lock:
            self.ids += 1
            i, k = self.ids, self.sock
            self.wait[i] = w
        try:
            if k is None or not k.send(dict(a, id=i, m=m)) or not w["ev"].wait(wait) or w["r"] is None:
                raise Problem(LOST)
            if "x" in w["r"]:
                raise Problem(why(w["r"]))
            return w["r"]["r"]
        finally:
            self.wait.pop(i, None)

    # ---------- 크롬 손 ----------
    def _hand(self, k: Sock):
        k.s.settimeout(None)
        h = Hand(self, k)
        self.hands.append(h)
        try:
            while True:
                m = k.recv()
                # 답을 기다리는 동안에도 다음 말을 받아야 하고(확인창이 뜨면 누르기가 답하지 않는다), 크롬에는 말한 차례대로 닿아야 한다
                if not h.quick(m):
                    threading.Thread(target=h.run, args=(m,), daemon=True).start()
        finally:
            h.fetch = None
            try:
                for tab in list(self.tabs) if self.on.is_set() else []:                 # 크롬 손이 꺼졌는데 요청이 세워진 채 남지 않게, 다음 손이 처음부터 보게
                    self.kids = {a: b for a, b in self.kids.items() if b != tab}
                    self._quiet(lambda: self.ask("fresh", tab=tab, wait=10))
                    self._light(tab)
            finally:                                    # 뒷정리까지 끝낸 뒤에야 다음 손을 받는다
                self.hands = [x for x in self.hands if x is not h]
            k.close()

    # ---------- 앱이 쓰는 것 ----------
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}/cdp/now"

    def public(self) -> dict:
        return {"on": self.on.is_set(), "paired": bool(self.state["who"]), "other": self.why == "other", "folder": str(self.folder), "name": self.name if self.on.is_set() else ""}

    def _chrome(self) -> str:
        if self.exe:
            return self.exe
        for b in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            p = os.path.join(os.environ.get(b) or "", "Google", "Chrome", "Application", "chrome.exe")
            if os.environ.get(b) and os.path.isfile(p):
                return p
        return ""

    def _data(self) -> str:
        return self.user_data or os.path.join(os.environ.get("LOCALAPPDATA") or "", "Google", "Chrome", "User Data")

    def where(self) -> tuple:
        """우리 확장이 들어 있는 크롬 자리 (폴더 이름, 크롬에 보이는 이름, 몇 군데에 들어 있나). 번호로 정해 두지 않는다 — 여럿이면 가장 나중에 넣으신 곳. 확장 번호가 있는지만 본다."""
        d, got = self._data(), []
        try:
            names = [n for n in os.listdir(d) if re.fullmatch(r"(?i)default|profile \d{1,4}", n)]
        except OSError:
            names = []
        for n in names:
            for f in ("Secure Preferences", "Preferences"):
                try:
                    with open(os.path.join(d, n, f), encoding="utf-8") as h:
                        e = ((json.load(h).get("extensions") or {}).get("settings") or {}).get(self.ext)
                except (OSError, ValueError, AttributeError):
                    continue
                if isinstance(e, dict) and e.get("path"):
                    t = str(e.get("last_update_time") or e.get("first_install_time") or e.get("install_time") or "0")
                    got.append((int(t) if t.isdigit() else 0, n))
                    break
        if not got:
            return ("", "", 0)
        n = max(got)[1]
        try:
            with open(os.path.join(d, "Local State"), encoding="utf-8") as h:
                name = str(json.load(h)["profile"]["info_cache"][n].get("name") or "")
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            name = ""
        return (n, name[:40], len(got))

    def ready(self, wait=20.0) -> dict:
        """이어져 있으면 바로. 아니면 차선우 프로필로 크롬을 열어(이미 열려 있으면 그 창에 깨우기 탭 하나) 이어지기를 기다린다. 돌려줌 = {ok} 또는 {why, line, hint}."""
        if self.on.is_set() or self.on.wait(4.0 if self.state["who"] and time.time() - self.lost_at < 120 else 1.0):      # 확장은 끊기면 1.5초 뒤 스스로 다시 잇는다 — 그 사이에 크롬을 건드리지 않는다
            if self.cut:                                # 다시 시키셨으니 손을 뗐던 그 탭부터 잇는다
                self.cut = False
                self._quiet(lambda: self.ask("regrab", wait=10))
            return {"ok": True}
        r = self.open()
        if r:
            return r
        if self.on.wait(wait):
            return {"ok": True}
        if self.why == "other":
            return self._no("other", LOST, "다른 크롬에 넣은 확장이 붙으려 했습니다. 이제 그 크롬을 쓰시려면 설정의 「다시 잇기」 를 눌러 주세요")
        return self._no("lost", LOST, "차선우 크롬에 확장이 켜져 있는지 보시고 「다시 잇기」 를 눌러 주세요")

    def open(self):
        """차선우 프로필로 크롬을 켠다(켜져 있으면 그 창에 깨우기 탭 하나). 돌려줌 = 못 켠 까닭 또는 None. 15초 안에 거듭 켜지 않는다."""
        exe, d, prof = self._chrome(), self._data(), self.where()[0]
        if not exe:
            return self._no("nochrome", "이 컴퓨터에서 크롬을 찾지 못했습니다", "크롬이 깔려 있는지 봐 주세요")
        if not prof:
            if not self.user_data:                      # 확장이 어느 크롬에도 없다 — 아무 크롬이나 열지 않는다
                return self._no("noext", "아직 확장을 넣은 크롬이 없습니다", "차선우가 쓸 크롬에 확장을 넣어 주세요. 넣으신 그 크롬으로 이어집니다")
            prof = self.profile
        if not re.fullmatch(r"(?i)default|profile \d{1,4}", prof) or not os.path.isfile(os.path.join(d, prof, "Preferences")):      # 없는 이름으로 켜면 크롬이 새 프로필을 만든다
            return self._no("noprofile", "작업 표시줄의 차선우 크롬 자리를 찾지 못했습니다", "차선우 크롬을 한 번 여신 뒤 「다시 잇기」 를 눌러 주세요")
        with self.lock:
            if time.time() - self.opened <= 15:
                return None
            self.opened = time.time()
        go = [exe, f"--profile-directory={prof}"] + ([f"--user-data-dir={self.user_data}"] if self.user_data else []) + [f"http://127.0.0.1:{self.port}/hello"]
        kw = {"start_new_session": True}
        if os.name == "nt":                             # 앱의 자식으로 두지 않는다 — 앱을 다시 켤 때(taskkill /T) 본부장님 크롬이 같이 꺼지지 않게
            go, kw = ["cmd", "/c", "start", ""] + go, {"creationflags": 0x08000000}
        try:
            subprocess.Popen(go, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)
        except OSError:
            return self._no("nochrome", "크롬이 열리지 않습니다", "차선우 크롬을 직접 여신 뒤 「다시 잇기」 를 눌러 주세요")
        return None

    @staticmethod
    def _no(why, line, hint):
        return {"ok": False, "why": why, "line": line, "hint": hint}

    def close(self):
        for x in [self.sock] + [h.sock for h in self.hands]:
            if x:
                x.close()
        self.srv.close()
