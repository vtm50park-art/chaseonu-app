# -*- coding: utf-8 -*-
"""크롬 손 — 사이트를 열고, 보고, 누르고, 넣고, 끈다. 대화방마다 자기 탭을 쓴다.

누르는 길은 셋: ① 요소를 찾아 그 자리를 마우스로 ② 안 바뀌면 그 요소에 자판으로 ③ 그래도 안 바뀌면 화면 그림을 두뇌에게 보여 주고 좌표로.
사람인지 묻는 자리가 뜨면 그 창을 앞으로 꺼내고, 화면과 휴대폰에 그 부분을 띄워 직접 누르시게 한 뒤 하던 일을 이어 간다.
"""
from __future__ import annotations

import base64
import mimetypes
import os
import re
import secrets
import shutil
import threading
import time
import urllib.parse

import conf
import credit
import kids
from chrome import DEAD, SILENT, LOST, Trouble
from sites import Say

with open(os.path.join(conf.HOUSE, "chrome_page.js"), encoding="utf-8") as _f:
    EYE = _f.read()
HERE = "여기 한 번만 눌러 주세요"
KEYS = {"enter": ("Enter", 13), "tab": ("Tab", 9), "escape": ("Escape", 27), "esc": ("Escape", 27), "backspace": ("Backspace", 8), "delete": ("Delete", 46), "space": (" ", 32), "up": ("ArrowUp", 38), "down": ("ArrowDown", 40), "left": ("ArrowLeft", 37),
        "right": ("ArrowRight", 39), "home": ("Home", 36), "end": ("End", 35), "pageup": ("PageUp", 33), "pagedown": ("PageDown", 34), "insert": ("Insert", 45), **{f"f{i}": (f"F{i}", 111 + i) for i in range(1, 13)}}
MODS = {"alt": 1, "ctrl": 2, "control": 2, "meta": 4, "cmd": 4, "win": 4, "shift": 8}
MAIN = {"Document", "XHR", "Fetch"}


class Desk:
    """대화방 하나의 크롬 책상: 쓰는 탭들과 지금 보는 탭."""

    def __init__(self, cid):
        self.cid, self.lock, self.tabs, self.cur, self.items, self.scale, self.url = cid, threading.RLock(), [], None, [], (1280, 800), ""


class Tab:
    """탭에서 들려온 소식."""

    def __init__(self):
        self.net, self.nav, self.busy, self.last, self.dialog, self.said, self.chooser, self.worlds, self.fine = 0, 0, False, 0.0, None, [], None, {}, set()


class Hand:
    def __init__(self, cfg, link, cards, files, emit, log, block):
        t = cfg["tools"]
        self.link, self.cards, self.files, self.emit, self.log, self.block = link, cards, files, emit, log, block      # block(주소, 이름들, 페이지) → 아이 지키는 줄에 걸리면 한 줄
        self.shots, self.dl, self.keep = t["browser_shots_dir"], t["browser_download_dir"], int(t.get("browser_shots_keep", 200))
        self.desks, self.news, self.asks, self.gets, self.hosts = {}, {}, {}, {}, {}
        self.lock, self.ask_n = threading.Lock(), 0
        link.ears.append(self._ear)

    def tab(self, i) -> Tab:
        return self.news.setdefault(i, Tab())

    # ---------------------------------------------------------------- 들려오는 소식
    def _ear(self, method, tab, sid, p):
        if method == "off":
            self.news.clear()
        elif method == "gone":
            self.news.pop(tab, None)
            for d in self.desks.values():
                d.tabs = [x for x in d.tabs if x != tab]
                if d.cur == tab:
                    d.cur = d.tabs[-1] if d.tabs else None
        elif method == "pop":
            for d in self.desks.values():
                if p.get("o") in d.tabs and tab not in d.tabs:
                    d.tabs.append(tab)
                    d.cur = tab
        elif method == "file":
            threading.Thread(target=self._file, args=(p,), daemon=True).start()
        elif method == "Network.requestWillBeSent":
            if p.get("type") in MAIN:
                self.tab(tab).net += 1
                self.tab(tab).last = time.time()
        elif method == "Page.frameNavigated" and not (p.get("frame") or {}).get("parentId") and not sid:
            self.tab(tab).nav += 1
        elif method == "Page.frameStartedLoading" and not sid:
            self.tab(tab).busy = True
        elif method == "Page.frameStoppedLoading" and not sid:
            self.tab(tab).busy = False
        elif method == "Page.fileChooserOpened":
            self.tab(tab).chooser = (sid, p.get("backendNodeId"))
        elif method == "Page.javascriptDialogOpening":
            if p.get("type") in ("alert", "beforeunload"):
                if p["type"] == "alert":
                    self.tab(tab).said.append(str(p.get("message") or "")[:300])
                self.link.post("cmd", tab=tab, sid=sid, method="Page.handleJavaScriptDialog", params={"accept": True})
            else:
                self.tab(tab).dialog = (sid, p.get("type"), str(p.get("message") or "")[:500])
        elif method == "Page.javascriptDialogClosed":
            self.tab(tab).dialog = None
        elif method == "Page.downloadWillBegin":
            g = self.gets[p["guid"]] = {"tab": tab, "name": os.path.basename(str(p.get("suggestedFilename") or "받은 파일").replace("\\", "/")), "got": 0, "total": 0, "path": "", "end": "", "no": ""}
            threading.Thread(target=self._look_at, args=(p["guid"], str(p.get("url") or ""), g), daemon=True).start()
        elif method == "Page.downloadProgress" and p.get("guid") in self.gets:
            g = self.gets[p["guid"]]
            g.update(got=p.get("receivedBytes") or 0, total=p.get("totalBytes") or 0)
            if p.get("state") == "canceled":
                g["end"] = g["end"] or "stop"

    def _look_at(self, guid, url, g):
        no = self.block(url, [g["name"]], str((self.link.tabs.get(g["tab"]) or {}).get("url") or ""))
        if no:
            g["no"], g["end"] = no, "stop"
            self.link.post("stopfile", guid=guid)

    def _file(self, p):
        """다 받은 것을 이 집의 받는 자리로."""
        g = self.gets.get(p.get("guid"))
        if not g:
            return
        src = str(p.get("path") or "")
        if src and g["no"]:
            try:
                os.remove(src)
            except OSError:
                pass
        elif src and os.path.isfile(src):
            os.makedirs(self.dl, exist_ok=True)
            a, b = os.path.splitext(os.path.basename(src))
            to, n = os.path.join(self.dl, a + b), 1
            while os.path.exists(to):
                n += 1
                to = os.path.join(self.dl, f"{a} ({n}){b}")
            try:
                shutil.move(src, to)
                g["path"] = to
            except OSError:
                g["path"] = src
        g["end"] = g["end"] or ("ok" if g["path"] else "stop")

    # ---------------------------------------------------------------- 화면 속으로
    def _cdp(self, tab, method, p=None, sid="", wait=30):
        return self.link.cdp(tab, method, p, sid, wait)

    def frames(self, tab) -> list:
        """이 탭의 화면들(안쪽 화면까지) [{sid, id, url, ctx, x, y}]. x,y = 탭 왼쪽 위에서 그 화면이 놓인 자리."""
        out, base, n = [], {"": (0.0, 0.0)}, self.tab(tab)
        todo = [("", None)]
        while todo:
            sid, own = todo.pop(0)
            if sid:
                k = self.link.kin.get(sid)
                if not k or k["up"] not in base:
                    continue
                at = self._box(tab, k["up"], own)
                if not at:
                    continue
                base[sid] = (base[k["up"]][0] + at[0], base[k["up"]][1] + at[1])
            try:
                tree = self._cdp(tab, "Page.getFrameTree", sid=sid)["frameTree"]
            except Trouble:
                if not sid:
                    raise
                continue
            q = [(tree, True)]
            while q:
                t, top = q.pop(0)
                f = t["frame"]
                q += [(c, False) for c in t.get("childFrames") or []]
                x, y = base[sid]
                if not top:
                    at = self._box(tab, sid, f["id"])
                    if not at:
                        continue
                    x, y = x + at[0], y + at[1]
                key = (sid, f["id"], f.get("loaderId"))
                if key not in n.worlds:
                    try:
                        ctx = self._cdp(tab, "Page.createIsolatedWorld", {"frameId": f["id"], "worldName": "chaseonu"}, sid)["executionContextId"]
                        self._cdp(tab, "Runtime.evaluate", {"expression": EYE, "contextId": ctx}, sid)
                    except Trouble:
                        continue
                    n.worlds[key] = ctx
                out.append({"key": key, "sid": sid, "id": f["id"], "url": f.get("url") or "", "ctx": n.worlds[key], "x": x, "y": y, "top": top and not sid})
            for s, t in list(self.link.kids.items()):      # 다른 사이트에서 온 안쪽 화면
                k = self.link.kin.get(s) or {}
                if t == tab and k.get("type") == "iframe" and k.get("up") == sid and s not in base:
                    if (s, "on") not in n.worlds:
                        n.worlds[(s, "on")] = 1
                        for m, p in (("Page.enable", {}), ("Runtime.enable", {}), ("Network.enable", {"maxTotalBufferSize": 1, "maxResourceBufferSize": 1}), ("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True})):
                            self.link.post("cmd", tab=tab, sid=s, method=m, params=p)
                    todo.append((s, k["frame"]))
        return out

    def _box(self, tab, sid, frame):
        """안쪽 화면이 놓인 자리(안 보이면 None)."""
        try:
            self._cdp(tab, "DOM.enable", sid=sid)
            o = self._cdp(tab, "DOM.getFrameOwner", {"frameId": frame}, sid)
            q = self._cdp(tab, "DOM.getBoxModel", {"backendNodeId": o["backendNodeId"]}, sid)["model"]["content"]
            return (q[0], q[1]) if q[2] - q[0] > 3 and q[5] - q[1] > 3 else None
        except (Trouble, KeyError, IndexError):
            return None

    def js(self, tab, f, code, wait=30):
        r = self._cdp(tab, "Runtime.evaluate", {"expression": code, "contextId": f["ctx"], "returnByValue": True, "awaitPromise": True, "userGesture": True}, f["sid"], wait)
        if r.get("exceptionDetails"):
            raise Trouble(str((r["exceptionDetails"].get("exception") or {}).get("description") or "화면이 바뀌는 중")[:200])
        return (r.get("result") or {}).get("value")

    def _each(self, tab, code) -> list:
        """화면마다 한 번씩. 바뀌는 중인 화면은 건너뛴다. 확인창이 떠 있으면 묻지 않는다(답이 오지 않는다)."""
        out = []
        if self.tab(tab).dialog:
            return out
        for f in self.frames(tab):
            try:
                out.append((f, self.js(tab, f, code, 10)))
            except Trouble as e:
                self.tab(tab).worlds.pop(f["key"], None)
                if str(e) == LOST:
                    raise
        return out

    def mark(self, tab) -> tuple:
        n = self.tab(tab)
        return (n.net, n.nav, n.dialog, len(n.said), n.chooser, len(self.link.tabs), len(self.gets), tuple(v for _f, v in self._each(tab, "__eye.mark()")))

    def _moved(self, tab, was, stop, sec=1.6) -> bool:
        end = time.time() + sec
        while time.time() < end and not stop.is_set():
            time.sleep(0.12)
            if tab not in self.link.tabs:      # 누르자 창이 닫혔다
                return True
            try:
                if self.mark(tab) != was:
                    return True
            except Trouble as e:
                if str(e) == LOST:
                    raise
                return True
        return False

    def settle(self, tab, stop, sec=12.0):
        """다 뜰 때까지(글이 나오고 요청이 잦아들 때까지)."""
        end, calm = time.time() + sec, None
        while time.time() < end and not stop.is_set() and tab in self.link.tabs and not self.tab(tab).dialog:
            n = self.tab(tab)
            try:
                st = (self._cdp(tab, "Runtime.evaluate", {"expression": "document.readyState", "returnByValue": True}, wait=5).get("result") or {}).get("value")
            except Trouble as e:
                if str(e) == LOST:
                    raise
                st = ""
            if st == "complete" and time.time() - n.last > 0.45 or st == "interactive" and time.time() - n.last > 1.5:
                calm = calm or time.time()
                if time.time() - calm > 0.2:
                    return
            else:
                calm = None
            time.sleep(0.1)

    # ---------------------------------------------------------------- 사람인지 묻는 자리
    def human_at(self, tab):
        """떠 있으면 그 자리 {x,y,w,h}(보이는 창 기준), 없으면 None."""
        if self.link.tabs.get(tab, {}).get("url") in self.tab(tab).fine:
            return None
        hit = None
        for f, b in self._each(tab, "__eye.human()"):
            if b and (hit is None or b["w"] * b["h"] > hit["w"] * hit["h"]):
                hit = {"x": f["x"] + b["x"], "y": f["y"] + b["y"], "w": b["w"], "h": b["h"]}
        return hit

    def human(self, d, tab, turn, tell) -> bool:
        """떠 있으면 직접 누르시기를 기다렸다가 이어 간다. 이 대화만 기다리고 다른 일은 계속된다."""
        at = self.human_at(tab)
        if not at:
            return False
        with self.lock:
            self.ask_n += 1
            a = self.asks[self.ask_n] = {"id": self.ask_n, "cid": d.cid, "tab": tab, "at": at, "title": self.link.tabs[tab].get("title") or "", "skip": False}
        self.log("chrome_human", id=a["id"])
        try:
            self.link.ask("front", 10, tab=tab)
        except Trouble:
            pass
        show = lambda: [self.emit(r, "human", {"human": self.public_ask(a)}) for r in ("all", d.cid)]      # noqa: E731
        show()
        tell(HERE)
        none = 0
        try:
            while not turn["stop"].is_set() and tab in self.link.tabs and not a["skip"] and none < 2:
                time.sleep(0.6)
                try:
                    now = self.human_at(tab)
                except Trouble as e:
                    if str(e) == LOST:
                        self.link.ready()
                    continue
                none = 0 if now else none + 1
                if now and max(abs(now[k] - a["at"][k]) for k in "xywh") > 6:
                    a["at"] = now
                    show()
            if a["skip"]:
                self.tab(tab).fine.add(self.link.tabs.get(tab, {}).get("url"))
        finally:
            self.asks.pop(a["id"], None)
            for r in ("all", d.cid):
                self.emit(r, "human", {"human": {"id": a["id"], "done": True}})
        self.settle(tab, turn["stop"], 6)
        return True

    def public_ask(self, a) -> dict:
        x = self._crop(a)
        return {"id": a["id"], "conv": a["cid"], "say": HERE, "title": a["title"], "w": round(x["w"]), "h": round(x["h"]), "shot": f"/api/human/{a['id']}/shot", "done": False}

    @staticmethod
    def _crop(a) -> dict:
        b = a["at"]
        x, y = max(0, b["x"] - 14), max(0, b["y"] - 14)
        return {"x": x, "y": y, "w": max(b["w"] + 28, 300), "h": max(b["h"] + 28, 90)}

    def ask_shot(self, i) -> bytes:
        a = self.asks.get(i)
        if not a:
            raise Say("이미 지나갔습니다")
        c = self._crop(a)
        m = self._cdp(a["tab"], "Page.getLayoutMetrics").get("cssLayoutViewport") or {}
        return base64.b64decode(self._cdp(a["tab"], "Page.captureScreenshot", {"format": "jpeg", "quality": 85, "clip": {"x": c["x"] + m.get("pageX", 0), "y": c["y"] + m.get("pageY", 0), "width": c["w"], "height": c["h"], "scale": 2}})["data"])

    def ask_do(self, i, b) -> bool:
        """화면이나 휴대폰에서 누르신 자리를 그 창으로 그대로 옮긴다."""
        a = self.asks.get(i)
        if not a:
            return False
        if b.get("skip"):
            a["skip"] = True
            return True
        c, tab = self._crop(a), a["tab"]
        pt = lambda x, y: (c["x"] + c["w"] * min(1, max(0, float(x))), c["y"] + c["h"] * min(1, max(0, float(y))))      # noqa: E731
        if b.get("text"):
            self._cdp(tab, "Input.insertText", {"text": str(b["text"])[:500]})
        elif b.get("key"):
            self.press(tab, str(b["key"]))
        elif b.get("x2") is not None:
            self.drag_line(tab, pt(b["x"], b["y"]), pt(b["x2"], b["y2"]))
        else:
            self.mouse(tab, *pt(b["x"], b["y"]))
        return True

    # ---------------------------------------------------------------- 마우스 · 자판
    def _m(self, tab, kind, x, y, **p):
        return self.link.post("cmd", tab=tab, method="Input.dispatchMouseEvent", params=dict({"type": kind, "x": x, "y": y, "button": "none", "clickCount": 0}, **p))

    def _done(self, tab, w, sec=15):
        """화면이 그 누름을 다 받아들일 때까지(바쁜 PC 에서 「안 바뀌었다」 고 잘못 보고 또 누르지 않게). 확인창이 뜨면 답이 오지 않으므로 거기서 그친다."""
        end = time.time() + sec
        while not w["ev"].wait(0.02) and time.time() < end and not self.tab(tab).dialog and tab in self.link.tabs:
            pass

    def mouse(self, tab, x, y, button="left", times=1, mods=0):
        self._m(tab, "mouseMoved", x, y, modifiers=mods)
        for k in range(1, times + 1):
            for t in ("mousePressed", "mouseReleased"):
                self._done(tab, self._m(tab, t, x, y, button=button, buttons=2 if button == "right" else 1, clickCount=k, modifiers=mods))

    def drag_line(self, tab, a, b, can=False):
        """누른 채 옮겨 놓기. 사이트가 끌어 놓기(drag & drop)로 받으면 그 길로 이어 준다. can = 끌리게 만든 것이라 그 알림을 기다린다."""
        held = []
        ear = lambda m, t, _s, p: held.append(p.get("data")) if m == "Input.dragIntercepted" and t == tab else None      # noqa: E731
        self.link.ears.append(ear)
        try:
            self._cdp(tab, "Input.setInterceptDrags", {"enabled": True})
            self._m(tab, "mouseMoved", *a)
            self._done(tab, self._m(tab, "mousePressed", *a, button="left", buttons=1, clickCount=1))
            n, put = 14, False
            for i in range(1, n + 1):
                p = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
                if held:
                    self._cdp(tab, "Input.dispatchDragEvent", {"type": "dragOver" if put else "dragEnter", "x": p[0], "y": p[1], "data": held[0]})
                    put = True
                else:
                    w = self._m(tab, "mouseMoved", *p, button="left", buttons=1)
                    end = time.time() + (3.0 if can and i == 3 else 0)
                    while not held and not w["ev"].wait(0.02) or not held and time.time() < end:
                        if time.time() > end + 10:
                            break
                        time.sleep(0.01)
            if held:
                for t in ("dragEnter", "dragOver", "drop"):
                    self._cdp(tab, "Input.dispatchDragEvent", {"type": t, "x": b[0], "y": b[1], "data": held[0]})
            self._done(tab, self._m(tab, "mouseReleased", *b, button="left", buttons=0, clickCount=1))
        finally:
            self.link.ears.remove(ear)
            self.link.post("cmd", tab=tab, method="Input.setInterceptDrags", params={"enabled": False})

    def press(self, tab, keys):
        """Enter · Ctrl+A · Shift+Tab 처럼."""
        ps = [x.strip() for x in re.split(r"\+(?=.)", keys.strip())]
        mods = 0
        for x in ps[:-1]:
            if x.lower() not in MODS:
                raise Say(f"「{x}」 는 함께 누르는 키가 아닙니다. Ctrl · Shift · Alt 를 쓰면 됩니다")
            mods |= MODS[x.lower()]
        k = ps[-1]
        if k.lower() in KEYS:
            key, code = KEYS[k.lower()]
            text = {"Enter": "\r", " ": " "}.get(key, "")
        elif len(k) == 1:
            key, code, text = k, ord(k.upper()) if k.isascii() else 0, "" if mods & 7 else k
        else:
            raise Say(f"「{k}」 라는 키는 없습니다. Enter · Tab · Escape · Down · Ctrl+A 처럼 적으면 됩니다")
        p = {"key": key, "code": "Key" + k.upper() if len(k) == 1 and k.isalpha() and k.isascii() else "Space" if key == " " else key, "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code, "modifiers": mods}
        do = {"a": "selectAll", "c": "copy", "v": "paste", "x": "cut", "z": "undo"}.get(k.lower()) if mods & 6 else None
        self.link.post("cmd", tab=tab, method="Input.dispatchKeyEvent", params=dict(p, type="keyDown" if text else "rawKeyDown", **({"text": text, "unmodifiedText": text} if text else {}), **({"commands": [do]} if do else {})))
        self._done(tab, self.link.post("cmd", tab=tab, method="Input.dispatchKeyEvent", params=dict(p, type="keyUp")))

    # ---------------------------------------------------------------- 탭
    def desk(self, turn) -> Desk:
        with self.lock:
            return self.desks.setdefault(turn["cid"], Desk(turn["cid"]))

    def _tab(self, d, make=None):
        """지금 탭. make: True 면 없을 때 새로 연다. 그 밖에는 보던 화면이 사라졌으면 DEAD(run 이 그 주소를 다시 연다)."""
        if d.cur in self.link.tabs:
            return d.cur
        if not self.link.on.is_set():      # 잇던 줄이 잠깐 끊긴 사이에는 탭 목록이 비어 보인다 — 책상을 비우지 않고 다시 이은 뒤 처음부터
            e = Trouble(LOST)
            e.early = True
            raise e
        d.tabs = [t for t in d.tabs if t in self.link.tabs]
        if d.tabs:
            d.cur = d.tabs[-1]
        elif make is not True and d.url.startswith("http"):      # 방금 그 화면이 죽거나 닫혔다
            raise Trouble(DEAD)
        elif make is not False:
            v = self.link.ask("new", 20)
            self.link._add(v)
            d.cur = v["tab"]
            d.tabs.append(d.cur)
        else:
            raise Say("아직 연 사이트가 없습니다. browser_open 으로 주소를 열면 됩니다")
        return d.cur

    # ---------------------------------------------------------------- 보기
    def look(self, d, note="", picture=False, more=False) -> dict:
        tab, n = self._tab(d, False), self.tab(self._tab(d, False))
        v, out = self.link.tabs[tab], [note] if note else []
        said, n.said = n.said, []
        out += [f"알림창: 「{x}」" for x in said]
        for g in [g for g in self.gets.values() if g["tab"] in d.tabs and not g.get("told")]:
            if g["end"]:
                g["told"] = True
                out.append(g["no"] or (f"받은 파일: {g['path']}" if g["path"] else f"「{g['name']}」 받기가 도중에 멈췄습니다. 다시 누르면 처음부터 받습니다"))
            else:
                out.append(f"「{g['name']}」 받는 중 {g['got'] >> 20}MB" + (f"/{g['total'] >> 20}MB" if g["total"] else ""))
        if n.dialog:
            out.append(f"확인창이 떠 있다: 「{n.dialog[2]}」. browser_dialog(ok, text) 로 답한다")
            return {"text": "\n".join(out), "summary": f"확인창: {n.dialog[2][:60]}"}
        if n.chooser:
            out.append("파일 고르는 창이 열려 있다. browser_upload(files) 로 올린다")
        end = time.time() + 2.5
        while True:
            got = self._each(tab, f"({{...__eye.look({400 if more else 160}), text: __eye.text({14000 if more else 5000}), t: document.title}})")
            if sum(r["fr"] for _f, r in got) < len(got) or time.time() > end:      # 다른 사이트의 안쪽 화면은 조금 늦게 붙는다
                break
            time.sleep(0.15)
        d.items, rows, texts, w, h = [], [], [], 1280, 800
        for f, r in got:
            if f["top"]:
                w, h, v["title"], v["url"] = r["w"], r["h"], r["t"], f["url"]
                sy, sh = r["sy"], r["sh"]
                d.url = f["url"]
            if r["text"]:
                texts.append((f, r["text"]))
            rows += [(f, i, x) for i, x in enumerate(r["items"])]
        d.scale = (w, h)
        rows.sort(key=lambda x: (not (x[2]["in"] and -5 < x[2]["y"] + x[0]["y"] < h), ))      # 지금 보이는 것 먼저
        cap, line = 220 if more else 90, []
        for k, (f, i, x) in enumerate(rows[:cap], 1):
            d.items.append((f, i, x))
            s = f"{k} [{x['k']}] {x['n']}"
            if x.get("v"):
                s += f" = {x['v']}"
            if x.get("o"):
                s += " {" + " | ".join(x["o"][:12]) + "}"
            line.append(s + (" (켜짐)" if x.get("on") else "") + (" (잠김)" if x.get("off") else "") + ("" if x["in"] else " ↓"))
        ts = [t for t in d.tabs if t in self.link.tabs]
        out.append(f"[화면] {v.get('title') or ''} · {v.get('url') or ''}" + (f" · 탭 {ts.index(tab) + 1}/{len(ts)}" if len(ts) > 1 and tab in ts else "") + (f" · 세로 {round(100 * (sy + h) / max(sh, 1))}% 까지 보임" if got and got[0][0]["top"] and sh > h + 40 else ""))
        out.append("누를 수 있는 것(↓ = 아래쪽):\n" + "\n".join(line) + (f"\n… {len(rows) - cap}개 더(more=true)" if len(rows) > cap else "") if line else "누를 수 있는 것이 없다")
        out += ["글:\n" + t if f["top"] else f"안쪽 화면의 글:\n{t[:2000]}" for f, t in texts]
        r = {"text": "\n".join(out), "summary": note.split("\n")[0][:80] or f"{v.get('title') or v.get('url')}"[:80]}
        if picture:
            p = self.shot(tab)
            r["text"] += "\n화면 그림을 보고 누를 때는 browser_click 의 x, y 에 그림의 가로 · 세로를 0~1000 으로 나눈 자리를 넣는다"
            r["files"] = [self.files.add(p, "크롬 화면.jpg")]
            r["media"], r["see"] = [x["url"] for x in r["files"]], [p]
        return r

    def shot(self, tab) -> str:
        b = base64.b64decode(self._cdp(tab, "Page.captureScreenshot", {"format": "jpeg", "quality": 80})["data"])
        os.makedirs(self.shots, exist_ok=True)
        p = os.path.join(self.shots, f"{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}.jpg")
        with open(p, "wb") as f:
            f.write(b)
        old = sorted(x for x in os.listdir(self.shots) if x.endswith(".jpg"))[:-self.keep]
        for x in old:
            os.remove(os.path.join(self.shots, x))
        return p

    # ---------------------------------------------------------------- 고르기 · 지키는 줄 · 크레딧
    def _find(self, d, a) -> tuple:
        n, text = a.get("n"), str(a.get("text") or a.get("name") or "").strip()
        if n is not None:
            i = int(n) - 1
            if not 0 <= i < len(d.items):
                raise Say(f"{n}번은 지금 목록에 없습니다. browser_look 으로 다시 보면 됩니다")
            return d.items[i]
        if text:
            if not d.items:
                self.look(d, more=True)
            w = re.sub(r"\s+", " ", text).lower()
            hit = [x for x in d.items if x[2]["n"].lower() == w] or [x for x in d.items if w in x[2]["n"].lower()]
            if not hit:
                self.look(d, more=True)
                hit = [x for x in d.items if w in x[2]["n"].lower()]
            if hit:
                return hit[0]
            raise Say(f"「{text}」 이라고 적힌 것이 이 화면에 없습니다. browser_look(picture=true) 로 그림을 보고 x, y 로 누를 수 있습니다")
        raise Say("무엇을 누를지 n(번호)이나 text(적힌 글)나 x, y 로 알려 주세요")

    def _guard(self, d, tab, name, url="", link=False, enter=False, stop=None):
        v = self.link.tabs.get(tab) or {}
        no = self.block(url, [name, v.get("title") or ""], v.get("url") or "")
        if no:
            raise Say(no)
        host = urllib.parse.urlsplit(v.get("url") or "").hostname or ""
        who = credit.press(host, name, link, enter)
        if who and not self.cards.ask(d.cid, who, f"사이트에서 「{name or '엔터'}」 누르기", "사이트 화면에 적힌 만큼", stop):
            raise Say("이 크레딧은 쓰지 않기로 하셨습니다. 다른 길로 갑니다")

    def _point(self, tab, f, s) -> tuple:
        """요소가 있는 화면은 옮겨졌을 수 있으니 자리를 다시 잰다."""
        g = next((x for x in self.frames(tab) if x["id"] == f["id"]), f)
        return g["x"] + s["x"], g["y"] + s["y"]

    def _at(self, tab, x, y) -> dict:
        """그 점에 무엇이 있나(안쪽 화면까지)."""
        best = {}
        for f in self.frames(tab):
            if x >= f["x"] and y >= f["y"]:
                try:
                    r = self.js(tab, f, f"__eye.at({x - f['x']}, {y - f['y']})", 5) or {}
                except Trouble:
                    continue
                if r and (f["top"] or best.get("frame")):
                    best = r
        return best

    # ---------------------------------------------------------------- 하는 일
    def open(self, d, a, turn, tell):
        url = str(a.get("url") or "").strip()
        if not re.match(r"(?i)^[a-z][a-z0-9+.-]*:", url) or re.match(r"(?i)^[\w.-]+:\d+(/|$)", url):
            url = "https://" + url
        if not re.match(r"(?i)^(https?|about):", url):
            raise Say("http 로 시작하는 주소를 열 수 있습니다. 이 PC 의 파일은 read_file 로 읽습니다")
        if kids.sexual_minor(urllib.parse.unquote(url), 80):
            raise Say(kids.SAY)
        if a.get("new"):
            d.cur, keep = None, d.tabs
            d.tabs = []
            try:
                self._tab(d, True)
            finally:
                d.tabs = [*keep, *d.tabs]
        tab = self._tab(d, True)
        no = self.block(url, [], "")
        if no:
            raise Say(no)
        if self.link.tabs[tab].get("url") == url and not a.get("again"):      # 이미 열려 있으면 다시 부르지 않는다
            self.human(d, tab, turn, tell)
            return self.look(d, "이미 열려 있는 화면")
        host = urllib.parse.urlsplit(url).hostname or ""
        with self.lock:      # 한 사이트에 몰아서 묻지 않는다
            at = max(time.time(), self.hosts.get(host, 0) + 1.0)
            self.hosts[host] = at
        turn["stop"].wait(max(0, at - time.time()))
        n = self.tab(tab)
        n.last = time.time()
        r = self._cdp(tab, "Page.navigate", {"url": url}, wait=60)
        if r.get("errorText") and "ERR_ABORTED" not in r["errorText"]:
            raise Say(f"그 주소가 열리다 멈췄습니다({r['errorText'].replace('net::', '')}). 주소를 보고 다시 열면 됩니다")
        self.settle(tab, turn["stop"], 20)
        self._gets_wait(d, turn, tell)
        self.human(d, tab, turn, tell)
        return self.look(d)

    def _gets_wait(self, d, turn, tell, sec=25):
        """내려받기가 시작됐으면 잠깐 기다린다. 큰 것은 뒤에서 계속 받는다."""
        end = time.time() + sec
        while time.time() < end and not turn["stop"].is_set():
            on = [g for g in self.gets.values() if g["tab"] in d.tabs and not g["end"]]
            if not on:
                return
            tell(f"「{on[0]['name']}」 받는 중 {on[0]['got'] >> 20}MB")
            time.sleep(0.3)

    def click(self, d, a, turn, tell):
        tab, stop, how = self._tab(d, False), turn["stop"], str(a.get("how") or "left")
        n = self.tab(tab)
        n.chooser = None
        times, button = 2 if how == "double" else 1, "right" if how == "right" else "left"
        xy = a.get("x") is not None and a.get("y") is not None
        if xy:
            p = (float(a["x"]) / 1000 * d.scale[0], float(a["y"]) / 1000 * d.scale[1])
            at = self._at(tab, *p)
            name = at.get("n") or ""
            self._guard(d, tab, name, at.get("u") or "", at.get("k") == "링크", stop=stop)
        else:
            f, i, x = self._find(d, a)
            name = x["n"] or x["k"]
            s = self.js(tab, f, f"__eye.spot({i})")
            if s.get("gone"):
                raise Say(f"「{name}」 이 화면에서 사라졌습니다. browser_look 으로 다시 보면 됩니다")
            if s["off"]:
                return self.look(d, f"「{name}」 은 지금 잠겨 있습니다. 채울 칸이 남았는지 보면 됩니다")
            self._guard(d, tab, x["n"], s["u"], x["k"] == "링크", stop=stop)
            p = self._point(tab, f, s)
        if how == "hover":
            self._m(tab, "mouseMoved", *p)
            time.sleep(0.5)
            return self.look(d, f"「{name}」 위에 마우스를 올렸습니다")
        self._cdp(tab, "Page.setInterceptFileChooserDialog", {"enabled": True})
        try:
            was, way = self.mark(tab), "마우스"
            if xy or not s["cover"]:
                self.mouse(tab, *p, button, times)
                ok = self._moved(tab, was, stop)
            else:
                ok = False
            if not ok and not xy and button == "left" and times == 1:      # 다른 길: 자판 → 요소에 바로
                way = "자판"
                if self.js(tab, f, f"__eye.focus({i})"):
                    was = self.mark(tab)
                    self.press(tab, "Space" if x["k"] in ("체크", "고르기", "켜고 끄기") else "Enter")
                    ok = self._moved(tab, was, stop)
                if not ok:
                    way, was = "요소", self.mark(tab)
                    self.link.post("cmd", tab=tab, sid=f["sid"], method="Runtime.evaluate", params={"expression": f"__eye.press({i})", "contextId": f["ctx"], "userGesture": True})
                    ok = self._moved(tab, was, stop)
        finally:
            if tab in self.link.tabs and not n.chooser:
                self.link.post("cmd", tab=tab, method="Page.setInterceptFileChooserDialog", params={"enabled": False})
        if tab in self.link.tabs:
            self.settle(self._tab(d), stop)
        if not d.tabs:
            return {"text": f"「{name}」 을 누르자 창이 닫혔습니다", "summary": "창이 닫힘"}
        self._gets_wait(d, turn, tell)
        self.human(d, self._tab(d), turn, tell)
        if not ok:
            cover = "" if xy or not s["cover"] else f" 「{s['cover']}」 이 위에 덮여 있습니다."
            return self.look(d, f"「{name}」 을 눌렀지만 화면이 그대로입니다.{cover} 아래 그림을 보고 x, y 로 누르거나 다른 것을 누르면 됩니다", picture=True)
        return self.look(d, f"「{name}」 을 눌렀습니다" + (f"({way})" if way != "마우스" else ""))

    def type(self, d, a, turn, tell):
        tab, stop, text = self._tab(d, False), turn["stop"], str(a.get("text") if a.get("text") is not None else "")
        if kids.sexual_minor(text, 80):
            raise Say(kids.SAY)
        a = {k: v for k, v in a.items() if k != "text"}
        name = "지금 칸"
        if a.get("n") is not None or a.get("name"):
            f, i, x = self._find(d, a)
            name = x["n"] or "입력칸"
            s = self.js(tab, f, f"__eye.spot({i})")
            if s.get("gone"):
                raise Say(f"「{name}」 이 화면에서 사라졌습니다. browser_look 으로 다시 보면 됩니다")
            if x["k"] in ("선택칸",) and x.get("o"):
                return self.select(d, dict(a, value=text), turn, tell)
            if not s["cover"] and x["k"] not in ("날짜칸", "색", "막대"):
                self.mouse(tab, *self._point(tab, f, s))
            old = "" if not a.get("add") else self.js(tab, f, f"__eye.val({i})")
            self.js(tab, f, f"__eye.{'focus' if a.get('add') else 'sel'}({i})")
            if x["k"] not in ("날짜칸", "색", "막대"):
                if not text and not a.get("add"):
                    self.press(tab, "Delete")
                self._cdp(tab, "Input.insertText", {"text": text})
                time.sleep(0.05)
            flat = lambda t: re.sub(r"[\s\-./,]+", "", str(t))      # noqa: E731 — 사이트가 전화번호·날짜에 줄을 넣어 주는 칸
            now = self.js(tab, f, f"__eye.val({i})")
            if flat(now) != flat(old + text):
                if flat(text) not in flat(now) or not a.get("add") and flat(now) != flat(text):
                    now = self.js(tab, f, f"__eye.put({i}, {_js(old + text)})")
            if flat(now) != flat(old + text):
                return self.look(d, f"「{name}」 에 넣은 글이 「{str(now)[:60]}」 로 보입니다. 그림을 보고 이어 가면 됩니다", picture=True)
        else:
            self._cdp(tab, "Input.insertText", {"text": text})
        note = f"「{name}」 에 넣었습니다"
        if a.get("submit"):
            self._guard(d, tab, "", enter=True, stop=stop)
            was = self.mark(tab)
            self.press(tab, "Enter")
            note += " · 엔터" + ("" if self._moved(tab, was, stop, 2.5) else "(화면은 그대로입니다. 보내는 단추를 누르면 됩니다)")
            self.settle(self._tab(d), stop)
            self._gets_wait(d, turn, tell)
        self.human(d, self._tab(d), turn, tell)
        return self.look(d, note)

    def select(self, d, a, turn, tell):
        tab, want = self._tab(d, False), str(a.get("value") or "")
        f, i, x = self._find(d, dict(a, text=a.get("name")))
        r = self.js(tab, f, f"__eye.choose({i}, {_js(want)})")
        if r.get("no"):
            raise Say(f"「{want}」 은 없습니다. 고를 수 있는 것: " + " · ".join(r["no"]))
        if r.get("custom"):      # 사이트가 직접 그린 선택칸: 열고 그 글을 누른다
            self.click(d, {"n": a.get("n"), "text": a.get("name")}, turn, tell)
            self.look(d, more=True)
            w = want.lower()
            hit = [k for k, y in enumerate(d.items, 1) if y[2]["n"].lower() == w and y[2]["k"] in ("고를 것", "메뉴", "단추", "링크", "고르기", "이름표")] or [k for k, y in enumerate(d.items, 1) if w in y[2]["n"].lower() and y[2]["k"] in ("고를 것", "메뉴")]
            if not hit:
                return self.look(d, f"선택칸을 열었습니다. 「{want}」 이 아직 안 보입니다", picture=True)
            return self.click(d, {"n": hit[0]}, turn, tell)
        self.settle(tab, turn["stop"], 5)
        return self.look(d, f"「{x['n'] or '선택칸'}」 에서 「{r['ok']}」 을 골랐습니다")

    def drag(self, d, a, turn, tell):
        tab, ps = self._tab(d, False), []
        for n, x, y in (("n", "x", "y"), ("to", "to_x", "to_y")):
            if a.get(n) is not None:
                f, i, _x = self._find(d, {"n": a[n]})
                ps.append((f, i))
            elif a.get(x) is not None:
                ps.append((float(a[x]) / 1000 * d.scale[0], float(a[y]) / 1000 * d.scale[1]))
            else:
                raise Say("어디서(n 이나 x, y) 어디로(to 나 to_x, to_y) 끌지 알려 주세요")
        for _k in range(2):      # 뒤의 것을 보이게 옮기면 앞의 자리도 달라지므로 두 번 잰다
            ss = [self.js(tab, p[0], f"__eye.spot({p[1]})") if isinstance(p[0], dict) else {} for p in reversed(ps)][::-1]
            at = [self._point(tab, p[0], s) if s else p for p, s in zip(ps, ss)]
        was = self.mark(tab)
        self.drag_line(tab, *at, can=bool(ss[0].get("drag")))
        ok = self._moved(tab, was, turn["stop"])
        self.settle(tab, turn["stop"], 5)
        return self.look(d, "끌어다 놓았습니다" if ok else "끌었지만 화면이 그대로입니다. 그림을 보고 x, y 로 끌면 됩니다", picture=not ok)

    def upload(self, d, a, turn, tell):
        tab, n = self._tab(d, False), self.tab(self._tab(d, False))
        fs = [str(x) for x in (a.get("files") if isinstance(a.get("files"), list) else [a.get("files")]) if x]
        lost = [x for x in fs if not os.path.isfile(x)]
        if not fs or lost:
            raise Say(f"이 PC 에 그 파일이 없습니다: {', '.join(lost)}" if lost else "올릴 파일의 자리를 files 에 적어 주세요")
        node = None
        if a.get("n") is not None or a.get("text"):
            f, i, x = self._find(d, a)
            if x["k"] == "파일 칸":
                node = (f["sid"], {"objectId": self._cdp(tab, "Runtime.evaluate", {"expression": f"__eye.els[{i}]", "contextId": f["ctx"]}, f["sid"])["result"]["objectId"]})
            else:
                self.click(d, a, turn, tell)
        if not node and n.chooser:
            node = (n.chooser[0], {"backendNodeId": n.chooser[1]})
        if not node:
            for f in self.frames(tab):      # 눈에 안 보이게 숨겨 둔 파일 칸
                o = self._cdp(tab, "Runtime.evaluate", {"expression": "document.querySelector('input[type=file]')", "contextId": f["ctx"]}, f["sid"])["result"]
                if o.get("objectId"):
                    node = (f["sid"], {"objectId": o["objectId"]})
                    break
        if not node:
            raise Say("파일 올리는 칸이 안 보입니다. 올리기 단추를 먼저 누르면 됩니다")
        was = self.mark(tab)
        try:
            self._cdp(tab, "DOM.setFileInputFiles", dict(node[1], files=[os.path.abspath(x) for x in fs]), node[0])
        except Trouble as e:
            if str(e) == LOST:
                raise
            self._give(tab, node[0], node[1], fs)
        n.chooser = None
        self.link.post("cmd", tab=tab, method="Page.setInterceptFileChooserDialog", params={"enabled": False})
        self._moved(tab, was, turn["stop"], 3)
        self.settle(tab, turn["stop"])
        return self.look(d, "올렸습니다: " + ", ".join(os.path.basename(x) for x in fs))

    def _give(self, tab, sid, node, files):
        """크롬이 확장에게 파일 자리를 내주지 않는 설정일 때: 파일을 읽어 그 칸에 넣는다."""
        call = lambda fn, *v: self._cdp(tab, "Runtime.callFunctionOn", {"objectId": obj, "functionDeclaration": fn, "arguments": [{"value": x} for x in v], "returnByValue": True}, sid, 180)      # noqa: E731
        obj = node.get("objectId") or self._cdp(tab, "DOM.resolveNode", node, sid)["object"]["objectId"]
        if sum(os.path.getsize(x) for x in files) > 200_000_000:
            raise Say("200MB 가 넘는 파일은 크롬의 chrome://extensions → 「차선우 크롬 손」 → 세부정보 → 「파일 URL에 대한 액세스 허용」 을 켜면 올라갑니다")
        key = "__" + secrets.token_hex(8)
        call("function(k){Object.defineProperty(this,k,{value:[],configurable:true})}", key)
        for x in files:
            call("function(k,n,t){this[k].push({n,t,b:[]})}", key, os.path.basename(x), mimetypes.guess_type(x)[0] or "")
            with open(x, "rb") as f:
                while b := f.read(3_000_000):
                    call("function(k,s){const b=atob(s),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);this[k].at(-1).b.push(u)}", key, base64.b64encode(b).decode())
        call("function(k){const d=new DataTransfer();for(const f of this[k])d.items.add(new File(f.b,f.n,{type:f.t}));delete this[k];this.files=d.files;this.dispatchEvent(new Event('input',{bubbles:true,composed:true}));this.dispatchEvent(new Event('change',{bubbles:true}))}", key)

    def scroll(self, d, a, turn, tell):
        tab, w = self._tab(d, False), str(a.get("to") or "down")
        if a.get("n") is not None and a.get("to") is None:
            f, i, x = self._find(d, a)
            self.js(tab, f, f"__eye.spot({i})")
            return self.look(d, f"「{x['n']}」 자리로 옮겼습니다")
        x, y = d.scale[0] / 2, d.scale[1] / 2
        if a.get("n") is not None:      # 안쪽에서 따로 넘어가는 칸
            f, i, _x = self._find(d, a)
            x, y = self._point(tab, f, self.js(tab, f, f"__eye.spot({i})"))
        was = self.mark(tab)
        far = {"top": -10 ** 7, "bottom": 10 ** 7, "up": -d.scale[1] * 0.85}.get(w, d.scale[1] * 0.85)
        self._done(tab, self._m(tab, "mouseWheel", x, y, deltaX=0, deltaY=far), 3)
        ok = self._moved(tab, was, turn["stop"], 1.2)
        self.settle(tab, turn["stop"], 4)
        return self.look(d, "" if ok else "더 넘어갈 곳이 없습니다")

    def key(self, d, a, turn, tell):
        tab, ks = self._tab(d, False), str(a.get("keys") or "")
        if re.search(r"(?i)enter|space", ks):
            self._guard(d, tab, "", enter=True, stop=turn["stop"])
        was = self.mark(tab)
        for k in ks.split():
            self.press(tab, k)
            time.sleep(0.04)
        ok = self._moved(tab, was, turn["stop"])
        self.settle(self._tab(d), turn["stop"])
        self.human(d, self._tab(d), turn, tell)
        return self.look(d, f"{ks} 를 눌렀습니다" + ("" if ok else "(화면은 그대로입니다)"))

    def tabs_(self, d, a, turn, tell):
        do, i = str(a.get("do") or "list"), a.get("i")
        mine = [t for t in d.tabs if t in self.link.tabs]
        owned = {t for x in self.desks.values() for t in x.tabs}
        every = mine + [t for t in self.link.tabs if t not in owned]      # 집을 껐다 켜기 전에 열어 둔 탭
        if do == "new":
            return self.open(d, {"url": a.get("url") or "about:blank", "new": True}, turn, tell)
        if do in ("go", "close"):
            if i is None or not 1 <= int(i) <= len(every):
                raise Say(f"탭은 1번부터 {len(every)}번까지 있습니다")
            t = every[int(i) - 1]
            if do == "close":
                self.link.ask("close", tab=t)
                end = time.time() + 3
                while t in self.link.tabs and time.time() < end:
                    time.sleep(0.05)
            else:
                d.tabs = mine if t in mine else [*mine, t]
                d.cur = t
                return self.look(d)
            every = [x for x in every if x != t]
        return {"text": "\n".join(f"{k}{' (지금)' if t == d.cur else ''} {self.link.tabs[t].get('title') or ''} · {self.link.tabs[t].get('url')}" for k, t in enumerate(every, 1)) or "연 탭이 없다", "summary": f"탭 {len(every)}개"}

    def dialog(self, d, a, turn, tell):
        tab = self._tab(d, False)
        g = self.tab(tab).dialog
        if not g:
            return self.look(d, "떠 있는 확인창이 없습니다")
        self._cdp(tab, "Page.handleJavaScriptDialog", dict({"accept": a.get("ok") is not False}, **({"promptText": str(a["text"])} if a.get("text") is not None else {})), g[0])
        self.tab(tab).dialog = None
        self.settle(self._tab(d), turn["stop"])
        return self.look(d, f"확인창 「{g[2][:60]}」 에 " + ("확인" if a.get("ok") is not False else "취소") + "으로 답했습니다")

    def back(self, d, a, turn, tell):
        tab = self._tab(d, False)
        h = self._cdp(tab, "Page.getNavigationHistory")
        i = h["currentIndex"] + (1 if a.get("forward") else -1)
        if not 0 <= i < len(h["entries"]):
            return self.look(d, "더 돌아갈 화면이 없습니다")
        self._cdp(tab, "Page.navigateToHistoryEntry", {"entryId": h["entries"][i]["id"]})
        time.sleep(0.2)
        self.settle(tab, turn["stop"])
        return self.look(d)

    def wait(self, d, a, turn, tell):
        tab, end, text = self._tab(d, False), time.time() + min(1800.0, max(0.5, float(a.get("seconds") or 5))), str(a.get("text") or "")
        while time.time() < end and not turn["stop"].is_set():
            if text and any(text in (t or "") for _f, t in self._each(tab, "__eye.text(60000)")):
                break
            if not text and not a.get("seconds"):
                break
            turn["stop"].wait(0.5)
        self.human(d, tab, turn, tell)
        return self.look(d)

    # ---------------------------------------------------------------- 부르는 문
    def run(self, name, a, turn, tell) -> dict:
        fn = {"open": self.open, "click": self.click, "type": self.type, "select": self.select, "drag": self.drag, "upload": self.upload, "scroll": self.scroll, "key": self.key, "tabs": self.tabs_, "dialog": self.dialog, "back": self.back, "wait": self.wait}.get(name)
        d = self.desk(turn)
        try:
            v = self.link.tabs.get(d.cur) or {}
            self.emit(d.cid, "page", {"title": v.get("title") or "", "url": str(a.get("url") or v.get("url") or ""), "shot": f"/api/chrome/shot?conv={d.cid}"})
            return self._run(fn, d, name, a, turn, tell)
        finally:
            self.emit(d.cid, "page", {"done": True})

    def now(self, cid) -> bytes:
        """그 대화가 보고 있는 화면을 작게 한 장."""
        d = self.desks.get(cid)
        if not d or d.cur not in self.link.tabs:
            raise Say("지금 보고 있는 크롬 화면이 없습니다")
        return base64.b64decode(self._cdp(d.cur, "Page.captureScreenshot", {"format": "jpeg", "quality": 55}, wait=6)["data"])

    def _run(self, fn, d, name, a, turn, tell) -> dict:
        with d.lock:
            for again in (False, True):
                try:
                    self.link.ready(tell=tell)
                    if name not in ("open", "tabs") and d.url.startswith("http") and not any(t in self.link.tabs for t in d.tabs):      # 크롬이 닫혔다 켜졌으면 보던 화면부터 다시
                        return dict(r := self.open(d, {"url": d.url}, turn, tell), text=("화면이 멈춰 있어" if again else "크롬이 닫혀 있어") + " 보던 화면을 다시 열었습니다. 이 화면에서 이어 가면 됩니다\n" + r["text"])
                    if name == "look":
                        tab = self._tab(d, False)
                        self.human(d, tab, turn, tell)
                        return self.look(d, picture=a.get("picture") is True, more=a.get("more") is True)
                    return fn(d, a, turn, tell)
                except Trouble as e:
                    if str(e) in (DEAD, SILENT) and not again:      # 크롬은 살아 있는데 그 화면만 멈춤: 치우고 보던 주소를 새로 연다
                        if d.cur in self.link.tabs and not self.tab(d.cur).dialog:
                            self.link.bury(d.cur)
                        continue
                    lost = not self.link.on.is_set() or str(e) == LOST or "shutting down" in str(e)
                    if again or not lost and "context" not in str(e).lower() and "session" not in str(e).lower() and "바뀌는 중" not in str(e):
                        raise Say(str(e) if re.search("[가-힣]", str(e)) else f"크롬에서 멈췄습니다({str(e)[:160]}). browser_look 으로 화면을 보고 이어 가면 됩니다") from None
                    if lost:
                        self.link.on.wait(8)      # 확장이 스스로 다시 잇는다
                    self.news.pop(d.cur, None)
                    if not getattr(e, "early", False) and name not in ("open", "look", "wait", "scroll", "tabs"):      # 누르기·넣기는 됐는지 모르니 되풀이하지 않고 화면을 본다
                        name = "look"
            raise Say(LOST)


def _js(t) -> str:
    import json
    return json.dumps(str(t), ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def tools(hand, add, obj):
    """두뇌가 부르는 이름과 칸."""
    S, N, B = {"type": "string"}, {"type": "number"}, {"type": "boolean"}

    def put(name, label, desc, schema):
        add("browser_" + name, label, desc, schema, lambda a, turn: hand.run(name, a, turn, turn.get("tell") or (lambda t: None)), group="browser_hands")
    put("open", "크롬 열기", "로그인이 남아 있는 전용 크롬에서 주소를 열고 화면(번호 목록과 글)을 본다. new=true 면 새 탭", obj(["url"], url=S, new=B, again=B))
    put("look", "크롬 보기", "지금 크롬 화면을 다시 본다. picture=true 면 화면 그림도 본다, more=true 면 길게", obj(picture=B, more=B))
    put("click", "크롬 누르기", "번호 n 이나 적힌 글 text 를 누른다. 그림을 보고 누를 때는 x, y(0~1000). how: left double right hover", obj(n=N, text=S, x=N, y=N, how={"type": "string", "enum": ["left", "double", "right", "hover"]}))
    put("type", "크롬 입력", "입력칸 n(또는 칸 이름 name)에 글을 넣는다. submit=true 면 엔터까지, add=true 면 뒤에 덧붙인다", obj(["text"], n=N, name=S, text=S, submit=B, add=B))
    put("select", "크롬 고르기", "선택칸 n 에서 value 를 고른다", obj(["n", "value"], n=N, value=S))
    put("drag", "크롬 끌기", "n(또는 x, y)을 to(또는 to_x, to_y)로 끌어다 놓는다. 자리는 0~1000", obj(n=N, x=N, y=N, to=N, to_x=N, to_y=N))
    put("upload", "크롬 올리기", "이 PC 의 파일을 올린다. n = 파일 칸이나 올리기 단추(비우면 찾는다)", obj(["files"], files={"type": "array", "items": S}, n=N))
    put("scroll", "크롬 넘기기", "화면을 넘긴다. to: down up top bottom. n 만 주면 그것이 보이게", obj(to=S, n=N))
    put("key", "크롬 자판", "키를 차례로 누른다(빈칸으로 나눔): Enter, Tab, Escape, Ctrl+A, Down Down Enter", obj(["keys"], keys=S))
    put("tabs", "크롬 탭", "do: list 목록 · go 옮기기 · new 새 탭 · close 닫기. i = 탭 번호", obj(do=S, i=N, url=S))
    put("dialog", "크롬 확인창", "사이트가 띄운 확인창에 답한다. ok=false 면 취소, text = 적을 글", obj(ok=B, text=S))
    put("back", "크롬 뒤로", "앞 화면으로. forward=true 면 다음 화면으로", obj(forward=B))
    put("wait", "크롬 기다리기", "seconds 만큼 또는 text 가 보일 때까지 기다린 뒤 본다", obj(seconds=N, text=S))
