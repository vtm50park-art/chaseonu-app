# -*- coding: utf-8 -*-
"""장면을 갇힌 크롬에서 한 장씩 찍기. 시계(clock.js)를 우리가 옮기고 찍으므로 느린 PC 에서도 장 수가 꼭 맞는다.

갇힘: 창 없는 크롬을 새 프로필로 따로 켠다. 모든 요청을 여기서 받아 장면 · 글꼴 · 고른 그림만 내주고 나머지는 끊는다(바깥 주소 · 이 집의 주소 · 파일 모두). 주인의 전용 크롬과는 다른 프로그램이다.
"""
from __future__ import annotations

import base64
import http.client
import json
import mimetypes
import os
import re
import secrets
import select
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse

import conf
from sites import Say

from ..ff import WIN, Halt

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(conf.HOUSE, "static", "fonts")
SITE = "https://motion.invalid"
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob: " + SITE + "; font-src data: " + SITE + "; base-uri 'none'; form-action 'none'"


def chrome(cfg) -> str:
    want = str((cfg.get("tools") or {}).get("browser_executable") or "")
    if want and os.path.isfile(want):
        return want
    if os.name == "nt":
        for root in (os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")):
            for tail in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
                if root and os.path.isfile(os.path.join(root, tail)):
                    return os.path.join(root, tail)
    for n in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        if shutil.which(n):
            return shutil.which(n)
    raise Say("움직이는 글자를 찍을 크롬이 이 PC 에 없습니다. 크롬이나 엣지를 깔면 바로 이어집니다")


class Tab:
    """탭 하나와의 웹소켓(보내는 쪽). 한 줄기에서만 쓴다."""

    def __init__(self, url):
        u = urllib.parse.urlsplit(url)
        self.s = socket.create_connection((u.hostname, u.port), 30)
        self.s.settimeout(15)
        self.s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(secrets.token_bytes(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.buf, self.n, self.serve = bytearray(), 0, None
        while b"\r\n\r\n" not in self.buf:
            self._more()
        del self.buf[:self.buf.index(b"\r\n\r\n") + 4]

    def _more(self):
        d = self.s.recv(1 << 18)
        if not d:
            raise ConnectionError("크롬이 닫힘")
        self.buf += d

    def _take(self, n) -> bytes:
        while len(self.buf) < n:
            self._more()
        d = bytes(self.buf[:n])
        del self.buf[:n]
        return d

    def _read(self) -> dict:
        out = b""
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack(">H", self._take(2))[0] if n == 126 else struct.unpack(">Q", self._take(8))[0] if n == 127 else n
            d = self._take(n)
            if a & 15 == 8:
                raise ConnectionError("크롬이 닫힘")
            if a & 15 in (0, 1, 2):
                out += d
                if a & 128:
                    return json.loads(out)

    def send(self, method, params=None) -> int:
        self.n += 1
        b = json.dumps({"id": self.n, "method": method, "params": params or {}}, ensure_ascii=False).encode()
        k = secrets.token_bytes(4)
        head = b"\x81" + (bytes([128 | len(b)]) if len(b) < 126 else b"\xfe" + struct.pack(">H", len(b)) if len(b) < 65536 else b"\xff" + struct.pack(">Q", len(b)))
        z = int.from_bytes(b, "big") ^ int.from_bytes((k * (len(b) // 4 + 1))[:len(b)], "big")
        self.s.sendall(head + k + z.to_bytes(len(b), "big"))
        return self.n

    def call(self, method, params=None, wait=0) -> dict:
        i = self.send(method, params)
        while True:
            if wait and not self.buf and not select.select([self.s], [], [], wait)[0]:
                raise TimeoutError(method)
            o = self._read()
            if o.get("method") == "Fetch.requestPaused" and self.serve:
                self.serve(o["params"])
            elif o.get("id") == i:
                if "error" in o:
                    raise RuntimeError(str(o["error"].get("message"))[:200])
                return o.get("result") or {}

    def shot(self, wait) -> bytes:
        """보이는 그대로 한 장. 크롬이 드물게 찍기 부탁 하나를 흘려버릴 때가 있어 잠깐 기다려 보고 다시 부탁한다."""
        for k in range(5):
            try:
                return base64.b64decode(self.call("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True}, wait * (k + 1))["data"])
            except TimeoutError:
                continue
        raise TimeoutError("찍기")

    def js(self, code):
        r = self.call("Runtime.evaluate", {"expression": code, "awaitPromise": True, "returnByValue": True})
        if r.get("exceptionDetails"):
            e = r["exceptionDetails"]
            raise Say("장면 코드가 도는 중에 멈췄습니다: " + str((e.get("exception") or {}).get("description") or e.get("text"))[:300])
        return (r.get("result") or {}).get("value")


class Studio:
    """크롬 하나를 켜 두고 여러 탭으로 찍는다. with 로 쓰고 나오면 우리가 켠 크롬만 끈다."""

    def __init__(self, cfg):
        self.cfg = cfg

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="house_motion_")
        safe = (self.cfg.get("tools") or {}).get("browser_sandbox") is not False and not (os.name != "nt" and os.geteuid() == 0)
        self.p = subprocess.Popen([chrome(self.cfg), "--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + self.dir, "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-component-update", "--disable-sync",
                                   "--disable-extensions", "--mute-audio", "--hide-scrollbars", "--force-color-profile=srgb", "--host-resolver-rules=MAP * ~NOTFOUND", "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows", "--disable-background-timer-throttling", "--disable-features=Translate,OptimizationHints,MediaRouter", *([] if safe else ["--no-sandbox"]), "about:blank"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **(WIN or {"start_new_session": True}))
        at, port = os.path.join(self.dir, "DevToolsActivePort"), 0
        for _ in range(300):
            if self.p.poll() is not None:
                break
            try:
                with open(at, encoding="utf-8") as h:
                    port = int(h.readline())
                break
            except (OSError, ValueError):
                time.sleep(0.05)
        self.port, self.tabs = port, []
        if not port:
            self.__exit__()
            raise Say("움직이는 글자를 찍을 크롬을 켜다가 멈췄습니다. 다시 누르면 됩니다")
        return self

    def __exit__(self, *_a):
        for t in getattr(self, "tabs", []):
            try:
                t.s.close()
            except OSError:
                pass
        if self.p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **WIN)
            else:
                import signal
                os.killpg(self.p.pid, signal.SIGKILL)
        self.p.wait()
        for _ in range(20):
            shutil.rmtree(self.dir, ignore_errors=True)
            if not os.path.isdir(self.dir):
                break
            time.sleep(0.1)

    def tab(self, page, w, h, ratio, files) -> Tab:
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request("GET", "/json/version")
        root = Tab(json.loads(c.getresponse().read())["webSocketDebuggerUrl"])
        c.close()
        i = root.call("Target.createTarget", {"url": "about:blank", "newWindow": True, "width": w, "height": h})["targetId"]      # 창을 따로 열어야 여러 줄기가 서로를 가리지 않는다
        root.s.close()
        t = Tab(f"ws://127.0.0.1:{self.port}/devtools/page/{i}")
        self.tabs.append(t)

        def serve(q):
            path = urllib.parse.unquote(q["request"]["url"][len(SITE):]) if q["request"]["url"].startswith(SITE + "/") else ""
            body = kind = None
            m = re.fullmatch(r"/font/([\w.]+\.woff2)", path)
            if path == "/":
                body, kind = page.encode(), "text/html; charset=utf-8"
            elif m and os.path.isfile(os.path.join(FONTS, m.group(1))):
                body, kind = _file(os.path.join(FONTS, m.group(1))), "font/woff2"
            elif path in files:
                body, kind = _file(files[path]), mimetypes.guess_type(files[path])[0] or "application/octet-stream"
            if body is None:
                t.send("Fetch.failRequest", {"requestId": q["requestId"], "errorReason": "BlockedByClient"})
            else:
                t.send("Fetch.fulfillRequest", {"requestId": q["requestId"], "responseCode": 200, "body": base64.b64encode(body).decode(), "responseHeaders": [{"name": "Content-Type", "value": kind}, {"name": "Access-Control-Allow-Origin", "value": "*"}, {"name": "Content-Security-Policy", "value": CSP}]})
        t.serve = serve
        t.call("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
        t.call("Page.enable")
        t.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": ratio, "mobile": False})
        t.call("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        t.call("Page.addScriptToEvaluateOnNewDocument", {"source": _file(os.path.join(HERE, "clock.js")).decode()})
        t.call("Page.navigate", {"url": SITE + "/"})
        for _ in range(600):
            if t.js("location.href === '" + SITE + "/' && document.readyState === 'complete'"):
                break
            time.sleep(0.02)
        t.js("(async()=>{ await __go(); await Promise.all([...document.images].map(i => i.decode().catch(() => 0))); await document.fonts.ready; })()")
        return t

    def shoot(self, page, w, h, ratio, times, files, give, steady=True, tell=None, stop=None) -> list:
        """times 의 때마다 PNG 한 장을 give(번째, bytes) 로 차례대로. steady = 어느 때든 바로 그려지는 장면(여러 탭으로 나눠 찍는다)."""
        many = max(1, min(4, (os.cpu_count() or 2) // 2, len(times) // 6 or 1)) if steady else 1
        done, cv, bad, notes, turn = {}, threading.Condition(), [], [], [0]

        def work(k):
            t, tries, i = None, 0, k
            while i < len(times):
                with cv:
                    cv.wait_for(lambda: bad or i < turn[0] + 24)      # 메모리에 너무 쌓이지 않게
                if bad or stop is not None and stop.is_set():
                    return
                try:
                    if t is None:
                        t = self.tab(page, w, h, ratio, files)
                        for x in times[:i] if not steady else ():      # 흐름이 있는 장면은 앞 때를 다시 밟아 온다
                            t.js(f"__to({x:.6f})")
                    t.js(f"__to({times[i]:.6f})")
                    b = t.shot(1.5 + w * h * ratio * ratio / 1e6)
                    if i == len(times) // 2 or i == len(times) * 3 // 4:
                        notes.extend(t.js("[...__check(), ...__errors.map(e => ['code', e])]") or [])
                except (OSError, http.client.HTTPException) as e:      # 크롬이 드물게 탭 하나를 놓칠 때: 새 탭으로 그 장부터 다시(장 수는 그대로)
                    t, tries = None, tries + 1
                    if tries > 4 or self.p.poll() is not None:
                        with cv:
                            bad.append(e)
                            cv.notify_all()
                        return
                    continue
                except Exception as e:  # noqa
                    with cv:
                        bad.append(e)
                        cv.notify_all()
                    return
                with cv:
                    done[i] = b
                    cv.notify_all()
                i += many
        ts = [threading.Thread(target=work, args=(k,), daemon=True) for k in range(many)]
        for x in ts:
            x.start()
        try:
            for i in range(len(times)):
                with cv:
                    while i not in done and not bad:
                        cv.wait(0.2)
                        if stop is not None and stop.is_set():
                            raise Halt()
                    if bad:
                        raise bad[0]
                    b = done.pop(i)
                    turn[0] = i + 1
                    cv.notify_all()
                give(i, b)
                if tell:
                    tell((i + 1) / len(times))
        except BaseException:
            with cv:
                bad.append(Halt())
                cv.notify_all()
            raise
        finally:
            for x in ts:
                x.join(5)
        return [list(x) for x in dict.fromkeys(tuple(n) for n in notes)]


_cache = {}


def _file(p) -> bytes:
    if p not in _cache:
        with open(p, "rb") as f:
            b = f.read()
        if not p.startswith((HERE, FONTS)):      # 고른 그림은 바뀔 수 있으니 간직하지 않는다
            return b
        _cache[p] = b
    return _cache[p]


def fonts_css(where="") -> str:
    try:
        css = _file(os.path.join(FONTS, "pretendard.css")).decode("utf-8")
    except OSError:
        return ""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.sub(r"url\(\./([\w.]+)\)", lambda m: f"url({where or SITE + '/font/'}{m.group(1)})", css).replace("font-display: swap", "font-display: block")
