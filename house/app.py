# -*- coding: utf-8 -*-
"""집 — 말씀 → 두뇌 → 도구 → 결과 → 답. 이 파일은 켜기 · 로그인 · 길(HTTP) · 흐름(SSE) · 파일 내주기만 한다. 약속의 전부는 CONTRACT.md.

켜기: python house/app.py [--config 설정.json]      점검: python house/app.py --check      옛 대화 옮기기(따로 쓰는 도구): python house/app.py --import-old <옛 data 폴더>
"""
from __future__ import annotations

import argparse
import base64
import collections
import gzip
import hashlib
import hmac
import html
import http.client
import importlib
import io
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brain as br  # noqa: E402
import chrome  # noqa: E402
import chrome_hand  # noqa: E402
import conf  # noqa: E402
import credit  # noqa: E402
import engine as en  # noqa: E402
import eyes  # noqa: E402
import hands as hd  # noqa: E402
import home  # noqa: E402
import kids  # noqa: E402
import learn as ln  # noqa: E402
import look as lk  # noqa: E402
import slots as sl  # noqa: E402
import small  # noqa: E402
import store  # noqa: E402
import store_models as sm  # noqa: E402
import toolbox  # noqa: E402

STATIC = os.path.join(conf.HOUSE, "static")
PRINT = re.compile(r"[._-](?=[0-9a-f]*[a-f])[0-9a-f]{8,}\.\w+$")      # 이름에 지문이 든 파일: 속이 바뀌면 이름도 바뀐다
ZIP = re.compile(r"text/|application/(json|manifest)|image/svg")
_packed: dict = {}
# 움직이는 글자 미리보기처럼 우리 화면 안 네모(iframe)에서 열리는 쪽: 우리 화면만 담을 수 있고, 바깥 주소는 하나도 부르지 못한다
PLAY = "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
HELLO = ("name", "call_me", "tone", "traits", "about")
CSP = "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


class Bus:
    """흐름: 방마다 최근 조각을 간직해, 끊겼다 다시 붙은 창에 빠진 것부터 이어 준다."""

    def __init__(self):
        self.cv, self.n, self.rooms, self.over = threading.Condition(), 0, {}, False

    def emit(self, room, event, data):
        raw = json.dumps(data, ensure_ascii=False)
        with self.cv:
            self.n += 1
            self.rooms.setdefault(room, collections.deque(maxlen=6000)).append((self.n, event, raw))
            self.cv.notify_all()

    def wait(self, room, after, sec) -> list:
        with self.cv:
            q = lambda: [x for x in self.rooms.get(room, ()) if x[0] > after] if (self.rooms.get(room) and self.rooms[room][-1][0] > after) else []      # noqa: E731
            got = q()
            if not got and not self.over:
                self.cv.wait(sec)
                got = q()
            return got

    def close(self):
        with self.cv:
            self.over = True
            self.cv.notify_all()


class Voice:
    """답 하나가 화면과 저장소로 나가는 길. 글자는 나오는 즉시 흘리고, 저장은 1초에 한 번만."""

    def __init__(self, app, cid, mid):
        self.app, self.cid, self.mid, self.text, self.think, self.tools, self.at, self.lock = app, cid, mid, "", "", [], time.time(), threading.RLock()

    def say(self, kind, t):
        with self.lock:
            if kind == "think":
                self.think += t
            else:
                self.text += t
            self.app.bus.emit(self.cid, kind, {"id": self.mid, "delta": t})
            if time.time() - self.at > 1:
                self.at = time.time()
                self.app.db.save(self.mid, content=self.text, thinking=self.think, tools=self.tools)

    def note(self, t):
        self.app.bus.emit(self.cid, "note", {"id": self.mid, "text": t})

    def save(self, steps):
        with self.lock:
            self.app.db.save(self.mid, content=self.text, thinking=self.think, tools=self.tools, steps=steps)

    def tool(self, row):
        with self.lock:
            row["at"] = len(self.text)
            t0 = time.time()
            self.tools.append(row)
        last = [0.0]
        out = lambda ev: self.app.bus.emit(self.cid, ev, dict(row, id=self.mid))      # noqa: E731
        out("tool")

        def turn(**kv):
            if kv.get("look"):      # 이 도구가 연 보기의 번호. 화면이 진행을 그 줄 아래에 건다
                row.update(look=kv["look"])
                out("progress")
            elif kv.get("state") == "start":
                if time.time() - last[0] < 1 or not kv.get("summary"):
                    return
                last[0] = time.time()
                row.update(kv)
                out("progress")
            else:
                row.update(kv, sec=round(time.time() - t0, 1))      # 화면이 「그 일에 걸린 시간」으로 보인다
                out("tool")
        return turn


class App:
    def __init__(self, cfg):
        self.cfg, self.mask = cfg, conf.Mask(cfg["data_dir"])
        self.log = conf.Log(cfg["log_file"], self.mask)
        self.db = db = store.DB(os.path.join(cfg["data_dir"], "house.db"))
        db.x("UPDATE messages SET status='stopped' WHERE status='run'")
        self.bus, self.live, self.lock = Bus(), {}, threading.RLock()
        every = lambda ev, data: self.bus.emit("all", ev, data)      # noqa: E731
        self.files, self.mine = hd.Files(db, cfg), home.MyTools(cfg)
        self.eng = en.Engine(cfg, db, self.log)
        self.slots = sl.Slots(cfg, db, self.eng, every)
        eyes.use(cfg, self.eng, self.slots, self.log)
        self.look = lk.Look(db, every, self._inside)
        self.learn = ln.Learn(db, every, self.log)
        self.shop = sm.Store(cfg, db, self.eng, self.slots, every, self.log, self.mask)
        self.chrome = chrome.Chrome(cfg, self.log, lambda: every("chrome", self.chrome.public()))
        self.cards = credit.Cards(db, self.bus.emit)
        self.browser = chrome_hand.Hand(cfg, self.chrome, self.cards, self.files, self.bus.emit, self.log, lambda *a: self.hands.child_block(*a))
        self.rooms = self._rooms()
        self.home = home.tools(self)
        self.box = self.eng.box = toolbox.Toolbox(cfg, db, self.log, self.home)
        self.small = small.Small(os.path.join(cfg["data_dir"], "small"), cfg.get("media_edit", {}).get("ffmpeg"), self.log)
        self.hands = hd.Hands(cfg, db, self.box, self.eng, self.slots, self.shop, self.cards, self.files, self.log, self.mask, self.home)
        self.brain = br.Brain(cfg, self.eng, self.box, self.hands, self.slots, self.log, self.mask)
        self.slots.on_change = self._changed
        self.flows = None
        self._call()

    def start(self):
        self.box.warm()
        self.shop.resume_all()
        threading.Thread(target=self._first, daemon=True).start()

    def _first(self):
        if self.cfg.get("start_engines", True):
            self.eng.start_ollama()
        eye = self.cfg.get("eye_model")
        if eye and not self.db.get("eye_put") and not self.slots.now()["eye"] and eye in [x["name"] for x in self.eng.brains()]:      # 처음 한 번만. 빼 두시면 그대로 둔다
            self.db.set("eye_put", "1")
            self.slots.put({"eye": eye}, keep_old=False)
        self.warm()

    def warm(self):
        if not self.live:
            self.brain.warm(self.system())

    def _changed(self, cur, old):
        if cur["brain"] != old["brain"]:
            self.bus.emit("all", "brain", {"name": cur["brain"]})
            self.warm()

    def close(self):
        for t in list(self.live.values()):
            t["stop"].set()
        self.brain.warming.set()
        for r in self.rooms.values():
            if r.get("close"):
                r["close"]()
        self.shop.close()
        self.chrome.close()
        self.small.close()
        self.bus.close()
        self.box.close()
        self.eng.close()
        self.db.close()

    # ---------------------------------------------------------------- 나: 이름 · 말투 · 성격
    def hello(self) -> dict:
        v = self.db.getj("hello", {}) or {}
        return dict({k: str(v.get(k) or conf.WHO.get(k) or "") for k in HELLO}, name=self.look.now()["name"] or conf.WHO["name"], done=bool(v.get("done")))

    def set_hello(self, new) -> dict:
        v = dict(self.hello(), **{k: str(new[k] or "").strip()[:4000] for k in HELLO if k in new})
        if kids.sexual_minor("\n".join(v[k] for k in HELLO)):
            raise sm.Say(kids.SAY)
        if "done" in new:
            v["done"] = bool(new["done"])
        elif any(new.get(k) for k in HELLO):
            v["done"] = True
        self.db.setj("hello", v)
        if "name" in new:
            self.look.put({"name": v["name"] or conf.WHO["name"]})
        self._call()
        self.bus.emit("all", "hello", {"hello": self.hello()})
        self.warm()
        return self.hello()

    def _call(self):
        h = self.hello()
        conf.call.update(name=h["name"], call_me=h["call_me"])

    def _rooms(self) -> dict:
        """따로 지은 방 붙이기. 하나가 안 켜져도 집은 그대로 열린다."""
        out = {}
        for n in sorted(os.listdir(conf.HOUSE)):      # wire.py 가 든 폴더는 모두 방이다
            if re.fullmatch(r"[a-z][a-z0-9_]*", n) and os.path.isfile(os.path.join(conf.HOUSE, n, "wire.py")):
                try:
                    out[n] = importlib.import_module(n + ".wire").attach(self) or {}
                except Exception as e:  # noqa
                    self.log("room_off", id=n, err=type(e).__name__)
        return out

    def more_tools(self, add, obj):
        chrome_hand.tools(self.browser, add, obj)
        for n, r in self.rooms.items():
            if r.get("tools"):
                try:
                    r["tools"](add, obj)
                except Exception as e:  # noqa
                    self.log("room_tools_off", id=n, err=type(e).__name__)

    def persona(self) -> str:
        v = self.db.get("persona")
        if v is None:
            with open(os.path.join(conf.HOUSE, "persona.md"), encoding="utf-8") as f:
                v = f.read().strip()
        return v

    def system(self) -> str:
        """두뇌에게 늘 먼저 주는 글: 성격 글 그대로 → 바꾼 것 → 이 PC. 때처럼 바뀌는 것은 넣지 않는다."""
        h, t = self.hello(), self.cfg["tools"]
        who = [h["name"] != conf.WHO["name"] and f"지금 네 이름은 {h['name']}.", h["call_me"] != conf.WHO["call_me"] and f"본부장님을 「{h['call_me']}」 이라고 부른다.", h["tone"] and f"말투: {h['tone']}", h["traits"] and f"성격: {h['traits']}",
               h["about"] and conf.me("본부장님 이야기: ") + h["about"]]
        return "\n".join([self.persona(), ""] + [x for x in who if x] + [f"이 PC 의 자리: 자료 {t['files_dir']} · 그림 {t['images_dir']} · 영상 {t['videos_dir']} · 작업 {t['pc_work_dir']}",
                                                  conf.me("본부장님이 가르쳐 주신 것은 learn_add 로 적는다. 말씀 끝 괄호 안의 때와 「기억」은 집이 붙여 준 것이다.")])

    def set_settings(self, new) -> None:
        if isinstance(new.get("persona"), str):
            if kids.sexual_minor(new["persona"], 80):
                raise sm.Say(kids.SAY)
            self.db.set("persona", new["persona"].strip()[:20000])
        if new.get("tools") is not None:
            t = new["tools"]
            self.box.turn({x["id"]: x["on"] for x in t if isinstance(x, dict) and "id" in x} if isinstance(t, list) else t)
        if new.get("draw_pace") in ("fast", "real", "best"):
            self.db.set("draw_pace", new["draw_pace"])
        if new.get("brain"):
            ok, say, _job = self.shop.use(new["brain"])
            if not ok:
                raise sm.Say(say)
        elif new.get("flip"):
            pair = [b for b in self.cfg.get("brain_pair") or [] if b != self.slots.now()["brain"]]
            ok, say, _job = self.shop.use(pair[0]) if pair else (False, "오갈 두뇌를 설정의 brain_pair 에 적으면 됩니다", 0)
            if not ok:
                raise sm.Say(say)
        if isinstance(new.get("persona"), str) or new.get("tools") is not None:
            self.warm()

    def settings(self) -> dict:
        now, pair = self.slots.now()["brain"], self.cfg.get("brain_pair") or []
        return {"brains": [dict(b, speed=self.shop.brain_speed(b["name"], b["size"]), pair=b["name"] in pair) for b in self.eng.brains()], "brain": now, "brain_pair": pair, "persona": self.persona(), "tools": self.box.public(), "slots": self.slots.now(),
                "my_tools": self.mine.list(), "connect": self.connected()}

    # ---------------------------------------------------------------- 바깥 서비스 잇기
    def _oauth(self):
        if not self.flows:
            oa = conf.old("oauth_remote")
            self.flows = oa.OAuthFlows(oa.TokenStore(self.cfg["data_dir"]), self.log)
        return self.flows

    def connected(self) -> dict:
        st = self._oauth().store
        out = {}
        for k in ("kling", "topview", "dropshot", "elevenlabs", "google"):
            try:
                out[k] = bool(st.status(k).get("connected"))
            except Exception:  # noqa
                out[k] = False
        return out

    def connect(self, k, key="") -> dict:
        if k not in ("kling", "topview", "dropshot", "elevenlabs", "google"):
            raise sm.Say("이을 수 있는 곳: 클링 · 탑뷰 · 드롭샷 · 일레븐랩스 · 구글")
        f, back = self._oauth(), f"http://127.0.0.1:{self.cfg['port']}/api/connectors/{k}/callback"
        if k == "elevenlabs" and key:
            f.store.save_api_key(k, key) if hasattr(f.store, "save_api_key") else f.save_api_key(k, key)
            self.connect_done(k)
            return {"ok": True, "text": "이었습니다"}
        if k == "google" and not self.cfg["google"].get("client_id"):
            raise sm.Say("구글은 설정의 google.client_id 와 client_secret 을 먼저 적으면 이어집니다")
        try:
            r = f.begin_google(self.cfg["google"], back) if k == "google" else f.begin_mcp(k, self.cfg["connectors"][k]["url"], back)
        except Exception as e:  # noqa
            raise sm.Say(f"그 사이트의 로그인 문을 여는 데서 멈췄습니다({type(e).__name__}). 잠시 뒤 다시 누르면 됩니다") from None
        return {"ok": True, "url": r["auth_url"], "text": "이 주소를 눌러 로그인하면 이어집니다"}

    def connect_done(self, k):
        self.mask.refresh()
        self.box.turn({k: True})
        self.box.restart(k)

    # ---------------------------------------------------------------- 말씀
    def _inside(self, raw) -> str:
        """꾸밈에 걸 그림 → 이 집 안의 주소. 바깥 주소는 빈 글."""
        raw = str(raw or "").strip()
        if not raw:
            return ""
        if re.fullmatch(r"/static/[\w./\-]+", raw) and ".." not in raw:
            return raw
        f = self.files.get(raw.rsplit("/", 1)[-1])
        if f:
            return f["url"]
        t = self.cfg["tools"]
        for p in (raw, *(os.path.join(d, os.path.basename(raw)) for d in (t["images_dir"], t["videos_dir"], self.cfg["attach_dir"]))):
            if hd.kind_of(p) in ("image", "video") and os.path.isfile(p):
                return self.files.add(p)["url"]
        return ""

    def send(self, cid, text, files, at) -> dict:
        text, fs = str(text or "").strip(), [f for f in (self.files.get(x) for x in files or []) if f]
        if not text and not fs:
            raise sm.Say("하실 말씀을 적어 주세요")
        c = self.db.conv(cid)
        blocked = kids.say_blocked(text)
        mid = self.db.add(cid, "user", text, [{k: f[k] for k in ("id", "name", "kind", "url", "path")} for f in fs], skip=int(blocked))
        if not c["title"]:
            self.db.x("UPDATE conversations SET title=? WHERE id=?", (re.sub(r"\s+", " ", text)[:40] or fs[0]["name"][:40], cid))
            self.bus.emit(cid, "title", {"id": cid})
        with self.lock:
            t = self.live.get(cid)
            if t:
                t["more"] = True      # 답하는 중에 온 말씀은 이어서 답한다
            else:
                t = self.live[cid] = {"cid": cid, "stop": threading.Event(), "more": False, "at": at}
                threading.Thread(target=self._work, args=(t,), daemon=True, name=f"talk-{cid}").start()
        return store.public(self.db.one("SELECT * FROM messages WHERE id=?", (mid,)))

    def _work(self, t):
        cid = t["cid"]
        while True:
            t["more"] = False
            err = self._answer(t)
            with self.lock:
                again = t["more"] and not t["stop"].is_set()
                if again:
                    t["at"] = time.perf_counter()
                else:
                    self.live.pop(cid, None)
            if err:
                self.bus.emit(cid, "error", {"text": err})
            self.bus.emit(cid, "done", {"id": t.get("mid"), "speed": t.get("speed") or None})
            if not again:
                return

    def _answer(self, t) -> str:
        cid, db = t["cid"], self.db
        rows = db.msgs(cid)
        me = next((r for r in reversed(rows) if r["role"] == "user"), None)
        t["mid"] = mid = db.add(cid, "assistant", status="run")
        v = t["voice"] = Voice(self, cid, mid)
        t["speed"], steps, err, state = {}, [], "", "done"
        try:
            if me["skip"]:
                v.say("text", kids.SAY)
                db.save(mid, content=kids.SAY, status="done", skip=1)
                return ""
            extra = f"\n\n({br.stamp(me['created_at'])})"
            near = self.learn.near(me["content"])
            if near:
                extra += "\n[기억]\n" + near
            db.x("UPDATE messages SET extra=? WHERE id=?", (extra, me["id"]))
            old = br.history([r for r in rows if r["id"] < me["id"]])
            first, _left = br.user_msg(me["content"], json.loads(me["files"] or "[]"), 8, extra)
            pics = [f["path"] for r in rows if r["role"] == "user" for f in json.loads(r["files"] or "[]") if f.get("kind") == "image" and f.get("path")]
            pics = [p["path"] for r in rows for x in json.loads(r["tools"] or "[]") for u in x.get("media") or [] for p in [self.files.get(str(u).rsplit("/", 1)[-1])] if p and p["kind"] == "image"][-8:] + pics[-8:]
            trim = json.loads(db.conv(cid)["trim"] or "{}")
            t.update(text=me["content"], images=pics, trim={k: trim[k] for k in ("from", "short") if k in trim}, t0=time.time())
            before = dict(t["trim"])
            steps = self.brain.turn(t, self.system(), old, first, v)
            after = {k: t["trim"][k] for k in ("from", "short") if k in t["trim"]}
            if after != before:
                db.x("UPDATE conversations SET trim=? WHERE id=?", (json.dumps(after), cid))
        except br.Bad as e:
            err = str(e)
        except Exception as e:  # noqa
            f = traceback.extract_tb(e.__traceback__)[-1]
            self.log("talk_fail", err=type(e).__name__, at=f"{os.path.basename(f.filename)}:{f.lineno}")
            err = f"답하다가 집 안에서 멈췄습니다({type(e).__name__}). 다시 말씀해 주시면 됩니다."
        if t["stop"].is_set():
            state, err = "stopped", ""
        elif err:
            state = "error"
        s = t["speed"]
        if s.get("ns"):
            s["tps"] = round(s["tokens"] * 1e9 / s["ns"], 1)
        s.pop("ns", None)
        if s:
            s["model"] = self.slots.now()["brain"]
            if s.get("tps") and s.get("tokens", 0) >= 20:
                all_ = db.getj("speeds", {}) or {}
                all_[s["model"]] = {"tps": s["tps"], "chars": round(s["tps"] * 1.3), "first_ms": s.get("first_ms")}
                db.setj("speeds", all_)
            db.setj("speed", s)
        if steps:
            db.save(mid, steps=steps)
        db.save(mid, content=v.text, thinking=v.think, tools=[x if x["state"] != "start" else dict(x, state="fail", summary="멈춤") for x in v.tools], status=state, error=err)
        db.x("UPDATE conversations SET updated_at=? WHERE id=?", (store.now(), cid))
        return err

    def conv(self, cid) -> dict:
        t = self.live.get(cid)
        v = (t or {}).get("voice")
        if v:
            with v.lock:      # 흘려보낸 만큼과 똑같이
                self.db.save(v.mid, content=v.text, thinking=v.think, tools=v.tools)
                ms, seq = [store.public(r) for r in self.db.msgs(cid)], self.bus.n
        else:
            ms, seq = [store.public(r) for r in self.db.msgs(cid)], self.bus.n
        c = self.db.conv(cid)
        return {"id": cid, "title": c["title"] or "새 대화", "busy": bool(t), "busy_for": round(time.perf_counter() - t["at"], 1) if t else None, "messages": ms, "cards": self.cards.open(cid), "seq": seq}

    # ---------------------------------------------------------------- 문
    def has_password(self) -> bool:
        return bool(self.db.get("password"))

    def set_password(self, pw):
        salt = secrets.token_bytes(16)
        self.db.set("password", base64.b64encode(salt).decode() + "$" + base64.b64encode(hashlib.scrypt(pw.encode(), salt=salt, n=16384, r=8, p=1)).decode())

    def good_password(self, pw) -> bool:
        salt, want = (base64.b64decode(x) for x in (self.db.get("password") or "$").split("$"))
        return bool(want) and hmac.compare_digest(hashlib.scrypt(pw.encode(), salt=salt, n=16384, r=8, p=1), want)

    def new_session(self) -> str:
        tok, end = secrets.token_urlsafe(32), store.now() + int(self.cfg.get("session_days") or 30) * 86400
        self.db.x("DELETE FROM sessions WHERE expires_at<?", (store.now(),))
        self.db.x("INSERT INTO sessions(token_hash,expires_at) VALUES(?,?)", (hashlib.sha256(tok.encode()).hexdigest(), end))
        return tok

    def session(self, tok) -> bool:
        return bool(tok and self.db.one("SELECT 1 FROM sessions WHERE token_hash=? AND expires_at>?", (hashlib.sha256(tok.encode()).hexdigest(), store.now())))

    def state(self, login) -> dict:
        out = {"setup": self.has_password(), "login": login, "title": self.hello()["name"]}
        if login:
            name = self.slots.now()["brain"]
            out.update(brain={"name": name, "ok": self.eng.ok(), "pair": self.eng.pair(), "speed": self.db.getj("speed", None), "speeds": self.db.getj("speeds", {}) or {}}, draw_pace=self.db.get("draw_pace") or "real", tools=self.box.public(), hello=self.hello(), chrome=self.chrome.public(), human=[self.browser.public_ask(a) for a in list(self.browser.asks.values())])
        return out


class Fail(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class Web(BaseHTTPRequestHandler):
    app: App = None
    protocol_version, server_version, sys_version, disable_nagle_algorithm, timeout = "HTTP/1.1", "house", "", True, 600

    def log_message(self, *a):
        pass

    # ---------------------------------------------------------------- 받고 보내기
    def _head(self, code, ctype, n=None, more=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if n is not None:
            self.send_header("Content-Length", str(n))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in more:
            self.send_header(k, v)
        self.end_headers()

    def out(self, o, code=200, more=()):
        b = json.dumps(o, ensure_ascii=False).encode("utf-8")
        self._head(code, "application/json; charset=utf-8", len(b), [("Cache-Control", "no-store"), *more])
        if self.command != "HEAD":
            self.wfile.write(b)

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 64 << 20:
            raise Fail(413, "보낸 글이 커서 멈췄습니다. 파일로 붙이면 됩니다")
        self.read_all = True
        try:
            o = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise Fail(400, "보낸 글을 읽다가 멈췄습니다. 다시 보내면 됩니다") from None
        return o if isinstance(o, dict) else {}

    def token(self) -> str:
        m = re.search(r"(?:^|;\s*)house=([\w\-]+)", self.headers.get("Cookie") or "")
        return m.group(1) if m else ""

    def _here(self) -> bool:
        """이 PC 에서 직접 연 화면인가(다른 기계 · 사이로 끼어든 주소는 아님)."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return self.client_address[0] in ("127.0.0.1", "::1") and host in ("127.0.0.1", "localhost", "::1") and not self.headers.get("X-Forwarded-For")

    def _go(self):
        self.read_all = False
        at = time.perf_counter()
        u = urllib.parse.urlsplit(self.path)
        path, q = urllib.parse.unquote(u.path), dict(urllib.parse.parse_qsl(u.query, keep_blank_values=True))
        try:
            if "\0" in path or "\\" in path or ".." in path.split("/"):
                raise Fail(404, "없는 자리입니다")
            if not path.startswith(("/api/", "/media/")):
                return self.static(path)
            self.route(self.command, path, q, at)
        except Fail as e:
            self.out({"ok": False, "error": str(e)}, e.code)
        except (sm.Say, ValueError) as e:
            t = str(e)
            self.out({"ok": False, "error": self.app.mask(t) if "가" <= t[:1] <= "힣" or t[:1] in "「그" else "보낸 값을 읽다가 멈췄습니다"}, 400)
        except (BrokenPipeError, ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:  # noqa
            f = traceback.extract_tb(e.__traceback__)[-1]
            self.app.log("http_fail", err=type(e).__name__, at=f"{os.path.basename(f.filename)}:{f.lineno}")
            try:
                self.out({"ok": False, "error": f"집 안에서 멈췄습니다({type(e).__name__}). 다시 누르면 됩니다"}, 500)
            except OSError:
                pass
        finally:
            if not self.read_all and self.command in ("POST", "PUT", "PATCH", "DELETE") and int(self.headers.get("Content-Length") or 0):
                self.close_connection = True      # 다 읽지 않은 몸통이 다음 요청에 섞이지 않게

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _go

    # ---------------------------------------------------------------- 길
    def route(self, how, path, q, at):
        a = self.app
        change = how not in ("GET", "HEAD")
        m = re.fullmatch(r"/api/connectors/(\w+)/callback", path)
        if m:
            return self.callback(m.group(1), q)
        if change and self.headers.get("X-House") != "1":
            raise Fail(403, "이 집 화면에서 누르면 됩니다")
        login = a.session(self.token())
        if path == "/api/state":
            return self.out(a.state(login))
        if path in ("/api/setup", "/api/login"):
            pw = str(self.body().get("password") or "")
            if path == "/api/setup":
                if not self._here():
                    raise Fail(403, "처음 비밀번호는 이 PC 에서 연 화면에서 정하면 됩니다")
                if a.has_password():
                    raise Fail(409, "비밀번호가 이미 있습니다. 로그인하면 됩니다")
                if len(pw) < 4:
                    raise Fail(400, "네 글자 이상으로 정하면 됩니다")
                a.set_password(pw)
            elif not a.good_password(pw):
                time.sleep(0.4)
                raise Fail(401, "비밀번호가 맞지 않습니다")
            safe = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            return self.out({"ok": True}, more=[("Set-Cookie", f"house={a.new_session()}; Path=/; HttpOnly; SameSite=Strict; Max-Age={int(a.cfg.get('session_days') or 30) * 86400}{safe}")])
        if not login:
            raise Fail(401, "로그인하면 됩니다")
        if path.startswith("/media/"):
            return self.media(path[7:], q.get("w"))
        if path == "/api/logout":
            a.db.x("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(self.token().encode()).hexdigest(),))
            return self.out({"ok": True}, more=[("Set-Cookie", "house=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")])
        if path == "/api/files" and how == "POST":
            return self.upload()
        if path == "/api/events":
            return self.events("all", q)
        p = path[5:].split("/")
        fn = getattr(self, "r_" + p[0], None)
        if p[0] == "look" and (how == "POST" or len(p) > 1):      # 보기와 읽기(desk). GET · PUT /api/look 은 꾸밈
            fn = None
        more = None if fn else next((r["routes"][p[0]] for r in a.rooms.values() if p[0] in (r.get("routes") or {})), None)
        o = fn(how, p[1:], q, self.body() if change else {}, at) if fn else more(self, how, p[1:], q, self.body() if change else {}) if more else None
        if o is None:
            raise Fail(404, "없는 자리입니다")
        if o is not True:
            self.out(o)

    @staticmethod
    def _id(p, k=0):
        if len(p) <= k or not p[k].isdigit():
            raise Fail(404, "없는 자리입니다")
        return int(p[k])

    def r_convs(self, how, p, q, b, at):
        a = self.app
        if not p:
            if how == "POST":
                c = a.db.conv(a.db.new_conv(str(b.get("title") or "")[:80]))
                return {"id": c["id"], "title": c["title"] or "새 대화", "updated": c["updated_at"]}
            return a.db.convs()
        cid = self._id(p)
        if not a.db.conv(cid):
            raise Fail(404, "없는 대화입니다")
        what = p[1] if len(p) > 1 else ""
        if what == "send" and how == "POST":
            return {"ok": True, "message": a.send(cid, b.get("text"), b.get("files"), at)}
        if what == "stop" and how == "POST":
            if a.live.get(cid):
                a.live[cid]["stop"].set()
            return {"ok": True}
        if what == "events":
            self.events(cid, q)
            return True
        if what:
            return None
        if how == "PATCH":
            a.db.x("UPDATE conversations SET title=? WHERE id=?", (str(b.get("title") or "").strip()[:80], cid))
            a.bus.emit(cid, "title", {"id": cid})
            return {"ok": True}
        if how == "DELETE":
            if a.live.get(cid):
                a.live[cid]["stop"].set()
            a.db.drop_conv(cid)
            return {"ok": True}
        return a.conv(cid)

    def r_credit(self, how, p, q, b, at):
        return {"ok": self.app.cards.answer(self._id(p), b.get("ok") is True)} if how == "POST" else None

    def r_settings(self, how, p, q, b, at):
        if how == "PUT":
            self.app.set_settings(b)
        return self.app.settings()

    def r_hello(self, how, p, q, b, at):
        return self.app.set_hello(b) if how == "PUT" else self.app.hello()

    def r_learned(self, how, p, q, b, at):
        L = self.app.learn
        if b.get("file"):      # 화면에서 올린 자료
            b["path"] = (self.app.hands.files.get(b["file"]) or {}).get("path") or ""
        if not p:
            return {"ok": True, "item": L.add(b.get("text") or "", b.get("kind") or "remember", "owner", b.get("path") or b.get("folder") or "")} if how == "POST" else L.list()
        i = self._id(p)
        if how == "DELETE":
            return {"ok": L.forget(i)}
        x = L.edit(i, b) if how == "PATCH" else next((x for x in L.list() if x["id"] == i), None)
        return x and ({"ok": True, "item": x} if how == "PATCH" else x)

    def r_my_tools(self, how, p, q, b, at):
        a = self.app
        if how == "POST":
            return {"ok": True, "text": a.mine.put(b.get("name"), b.get("description"), b.get("code") or "", b.get("params"))}
        if how == "DELETE" and p:
            return {"ok": a.mine.drop(p[0])}
        return a.mine.list()

    def r_human(self, how, p, q, b, at):
        """사람인지 묻는 자리: 목록 · 그 자리의 그림 · 누르신 자리 전하기."""
        h = self.app.browser
        if not p:
            return [h.public_ask(a) for a in list(h.asks.values())]
        i = self._id(p)
        if len(p) > 1 and p[1] == "shot":
            d = h.ask_shot(i)
            self._head(200, "image/jpeg", len(d), [("Cache-Control", "no-store")])
            self.wfile.write(d)
            return True
        return {"ok": h.ask_do(i, b)} if how == "POST" else next((h.public_ask(a) for a in list(h.asks.values()) if a["id"] == i), None)

    def r_chrome(self, how, p, q, b, at):
        if p and p[0] == "shot":      # 그 대화가 보고 있는 화면. 저장하지 않는다
            d = self.app.browser.now(int(q.get("conv") or 0))
            self._head(200, "image/jpeg", len(d), [("Cache-Control", "no-store")])
            self.wfile.write(d)
            return True
        if how == "POST":      # 지금 이어 두기
            self.app.chrome.ready()
        return self.app.chrome.public()

    def r_connect(self, how, p, q, b, at):
        return self.app.connect(p[0], str(b.get("key") or "")) if how == "POST" and p else self.app.connected()

    def r_store(self, how, p, q, b, at):
        s, w = self.app.shop, p[0] if p else ""
        if w == "search":
            return s.search(q.get("site") or "all", q.get("q") or "", q.get("kind") or "", q.get("sort") or "", q.get("cursor") or "")
        if w == "item":
            return s.item(q.get("site") or "", q.get("ref") or "")
        if w == "check":
            return s.check(q.get("site") or "", q.get("ref") or "", q.get("file") or "")
        if w == "thumb":
            return self.thumb(q.get("url") or "", q.get("w") or 640)
        if w == "get" and how == "POST":
            return s.get(b.get("site") or "", b.get("ref") or b.get("url") or "", b.get("file") or "", b.get("use") or False, b.get("kind") or "")
        if w == "jobs":
            if len(p) > 1:
                return {"ok": s.do(self._id(p, 1), b.get("do")), "job": s.job(self._id(p, 1))} if how == "POST" else s.job(self._id(p, 1))
            return s.jobs()
        return None

    def r_shelf(self, how, p, q, b, at):
        s = self.app.shop
        if not p:
            return {"trash": s.trash()} if "trash" in q else {"items": s.public(), "slots": self.app.slots.now()}
        w = p[1] if len(p) > 1 else ""
        if how == "PATCH" and not w:
            return {"ok": True, "item": s.patch(p[0], b)}
        if how != "POST":
            return next((x for x in s.public() if x["id"] == p[0]), None)
        if w == "use":
            kind = {"kind": b.get("kind") or "", "family": b.get("family") or ""} if b.get("kind") or b.get("family") else None
            ok, say, job = s.use(p[0], b.get("slot") or "", b.get("strength"), b.get("off") is True, b.get("with") or "", kind)
            if not ok:
                raise Fail(400, say)
            return {"ok": True, "text": say, "job": s.job(job) if job else None}
        if w == "flow":      # 작업 틀(워크플로 json · PNG)을 이 모델의 자리로. 몸통 {file: 붙인 파일 id}
            f = self.app.files.get(b.get("file"))
            if not f:
                raise Fail(400, "작업 틀 파일을 먼저 붙이면 됩니다")
            with open(f["path"], "rb") as h:
                return {"ok": True, "text": s.take_flow(p[0], h.read(64 << 20))}
        if w == "remove":
            return {"ok": True, "text": s.remove(p[0])}
        if w == "restore":
            return {"ok": True, "text": s.restore(p[0])}
        return None

    def r_keys(self, how, p, q, b, at):
        if how == "PUT":
            self.app.shop.put_keys(b)
        return self.app.shop.have_keys()

    def r_slots(self, how, p, q, b, at):
        return self.app.slots.now()

    def r_sets(self, how, p, q, b, at):
        s = self.app.slots
        if len(p) == 2 and p[1] == "use":
            v = s.wear(p[0])
            if v is None:
                raise Fail(404, "없는 한 벌입니다")
            return {"ok": True, "slots": v}
        if how == "DELETE" and p:
            return {"ok": bool(self.app.db.x("DELETE FROM saved WHERE kind='set' AND id=?", (self._id(p),)))}
        if how == "POST":
            i = s.save(b.get("name"), b.get("slots"))
            self.app.bus.emit("all", "sets", {})
            return {"ok": True, "id": i}
        return s.sets()

    def r_look(self, how, p, q, b, at):
        return self.app.look.put(b) if how == "PUT" else self.app.look.now()

    def r_looks(self, how, p, q, b, at):
        l = self.app.look
        if len(p) == 2 and p[1] == "use":
            v = l.wear(p[0])
            if v is None:
                raise Fail(404, "없는 꾸밈입니다")
            return {"ok": True, "look": v}
        if how == "DELETE" and p:
            return {"ok": bool(self.app.db.x("DELETE FROM saved WHERE kind='look' AND id=?", (self._id(p),)))}
        return {"ok": True, "id": l.save(b.get("name"), b.get("look"))} if how == "POST" else l.saved()

    # ---------------------------------------------------------------- 흐름
    def events(self, room, q):
        last = self.headers.get("Last-Event-ID") or q.get("after") or ""
        seq = int(last) if last.isdigit() else self.app.bus.n
        self._head(200, "text/event-stream; charset=utf-8", None, [("Cache-Control", "no-store"), ("Connection", "close"), ("X-Accel-Buffering", "no")])
        self.close_connection = True
        self.wfile.write(b"retry: 800\n\nevent: ping\ndata: {}\n\n")
        while not self.app.bus.over:
            got = self.app.bus.wait(room, seq, 15)
            if got:
                seq = got[-1][0]
                self.wfile.write("".join(f"id: {i}\nevent: {e}\ndata: {d}\n\n" for i, e, d in got).encode("utf-8"))
            else:
                self.wfile.write(b"event: ping\ndata: {}\n\n")

    # ---------------------------------------------------------------- 파일
    def static(self, path):
        if self.command not in ("GET", "HEAD"):
            raise Fail(405, "없는 자리입니다")
        name = "index.html" if path in ("/", "/index.html") else path[8:] if path.startswith("/static/") else ""
        p = os.path.realpath(os.path.join(STATIC, name)) if name else ""
        if not p.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(p):
            raise Fail(404, "없는 자리입니다")
        s = os.stat(p)
        tag = f'"{s.st_mtime_ns:x}-{s.st_size:x}"'
        long = name.startswith("fonts/") and name.endswith(".woff2") or PRINT.search(name)
        ctype = hd.mime(p)
        zip_ = s.st_size > 1000 and ZIP.match(ctype) and "gzip" in (self.headers.get("Accept-Encoding") or "") and not self.headers.get("Range")
        if zip_:
            tag = tag[:-1] + '-z"'
        more = [("ETag", tag), ("Cache-Control", "public, max-age=31536000, immutable" if long else "no-cache"), ("Content-Security-Policy", CSP), ("Vary", "Accept-Encoding")]
        if self.headers.get("If-None-Match") == tag:
            return self._head(304, ctype, None, more)
        full = ctype + ("; charset=utf-8" if ctype.startswith("text/") and "charset" not in ctype else "")
        if not zip_:
            return self._send(p, full, more)
        if _packed.get(p, ("",))[0] != tag:
            with open(p, "rb") as f:
                _packed[p] = (tag, gzip.compress(f.read(), 6, mtime=0))
        b = _packed[p][1]
        self._head(200, full, len(b), [("Content-Encoding", "gzip"), *more])
        if self.command != "HEAD":
            self.wfile.write(b)

    def play(self, text) -> bool:
        """우리 화면 안 네모에서 열리는 쪽 하나."""
        b = text if isinstance(text, bytes) else str(text).encode()
        self._head(200, "text/html; charset=utf-8", len(b), [("Cache-Control", "no-store"), ("Content-Security-Policy", PLAY)])
        if self.command != "HEAD":
            self.wfile.write(b)
        return True

    def media(self, name, w=None):
        f = self.app.files.get(name)
        if not f or not os.path.isfile(f["path"]):
            raise Fail(404, "없는 파일입니다")
        ctype = hd.mime(f["path"])
        show = f["kind"] in ("image", "video", "audio") and "svg" not in ctype
        more = [("Cache-Control", "private, max-age=86400"), ("Content-Security-Policy", "default-src 'none'; sandbox")]
        if not show:
            more.append(("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(f["name"])))
        if w and f["kind"] == "image" and show:
            p, done = self.app.small.get(f["path"], w)
            if not done:
                more[0] = ("Cache-Control", "no-store")      # 지금은 원본. 다음에 부르면 줄인 것이 나간다
            return self._send(p, hd.mime(p), more)
        self._send(f["path"], ctype if show else "application/octet-stream", more)

    def _send(self, p, ctype, more):
        size = os.path.getsize(p)
        a, b, code = 0, size - 1, 200
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            a, b = (int(m.group(1)), min(size - 1, int(m.group(2))) if m.group(2) else size - 1) if m.group(1) else (max(0, size - int(m.group(2))), size - 1)
            if a > b or a >= size:
                return self._head(416, ctype, 0, [("Content-Range", f"bytes */{size}")])
            code = 206
            more = [*more, ("Content-Range", f"bytes {a}-{b}/{size}")]
        self._head(code, ctype, b - a + 1, [("Accept-Ranges", "bytes"), *more])
        if self.command == "HEAD":
            return
        with open(p, "rb") as f:
            f.seek(a)
            left = b - a + 1
            while left > 0:
                x = f.read(min(1 << 18, left))
                if not x:
                    break
                self.wfile.write(x)
                left -= len(x)

    def upload(self):
        name = os.path.basename(urllib.parse.unquote(self.headers.get("X-Name") or "파일").replace("\\", "/"))[:120] or "파일"
        n = int(self.headers.get("Content-Length") or 0)
        ext = os.path.splitext(name)[1].lower()
        p = os.path.join(self.app.cfg["attach_dir"], time.strftime("%Y%m%d_") + secrets.token_hex(8) + (ext if re.fullmatch(r"\.[a-z0-9]{1,8}", ext) else ""))
        left = n
        with open(p, "xb") as f:
            while left > 0:
                x = self.rfile.read(min(1 << 18, left))
                if not x:
                    break
                f.write(x)
                left -= len(x)
        if left or not n:
            os.remove(p)
            raise Fail(400, "올리다가 끊겼습니다. 다시 붙이면 됩니다")
        self.read_all = True
        r = self.app.files.add(p, name)
        self.out({k: r[k] for k in ("id", "name", "kind", "url")})

    def thumb(self, url, w=640):
        """창고의 예시 그림은 집을 거쳐 가져온다(화면이 바깥을 직접 부르지 않는다). 두 사이트의 그림만."""
        s, ok = self.app.shop, re.compile(r"(?i)(^|\.)(huggingface\.co|hf\.co|civitai\.com|civitai\.red|civitai\.green)$")

        def fine(u):
            x = urllib.parse.urlsplit(u)
            return x.scheme == "https" and bool(ok.search(x.hostname or "")) or f"{x.scheme}://{x.netloc}".lower() in s.http_ok
        d = os.path.join(self.app.cfg["data_dir"], "thumbs")
        p = os.path.join(d, hashlib.sha1(url.encode()).hexdigest())
        if not os.path.isfile(p):
            cur = re.sub(r"/original=true/", "/width=720/", url)
            for _ in range(4):
                if not fine(cur):
                    raise Fail(404, "없는 그림입니다")

                class Stay(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, *x):
                        return None
                try:
                    with urllib.request.build_opener(Stay).open(urllib.request.Request(cur, headers={"User-Agent": "chaseonu-house"}), timeout=20) as r:
                        b = r.read(20 << 20)
                    break
                except urllib.error.HTTPError as e:
                    if e.code not in (301, 302, 303, 307, 308):
                        raise Fail(404, "없는 그림입니다") from None
                    cur = urllib.parse.urljoin(cur, e.headers.get("Location") or "")
                except (OSError, http.client.HTTPException):
                    raise Fail(404, "없는 그림입니다") from None
            else:
                raise Fail(404, "없는 그림입니다")
            if not (b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n" or b[:4] == b"RIFF" and b[8:12] == b"WEBP" or b[:4] == b"GIF8" or b[4:12] in (b"ftypavif", b"ftypavis")):
                raise Fail(404, "없는 그림입니다")
            os.makedirs(d, exist_ok=True)
            t = p + "." + secrets.token_hex(4) + ".tmp"
            with open(t, "wb") as f:
                f.write(b)
            os.replace(t, p)
        p, done = self.app.small.get(p, w)
        with open(p, "rb") as f:
            h = f.read(12)
        self._send(p, "image/png" if h[:4] == b"\x89PNG" else "image/jpeg" if h[:2] == b"\xff\xd8" else "image/webp" if h[:4] == b"RIFF" else "image/gif" if h[:4] == b"GIF8" else "image/avif", [("Cache-Control", "private, max-age=604800" if done else "no-store")])
        return True

    def callback(self, k, q):
        """바깥 서비스 로그인을 마치고 돌아온 화면. 열쇠 값은 어디에도 보이지 않는다."""
        try:
            self.app._oauth().finish(k, q.get("state") or "", q.get("code") or "", q.get("error"))
            self.app.connect_done(k)
            t = "이었습니다. 이 창은 닫으셔도 됩니다."
        except Exception as e:  # noqa
            self.app.log("connect_fail", id=k, err=type(e).__name__)
            t = "로그인을 마치는 데서 멈췄습니다. 「잇기」 를 다시 누르면 됩니다."
        b = f"<!doctype html><meta charset=utf-8><title>잇기</title><body style='font:18px sans-serif;padding:3em'>{html.escape(t)}".encode()
        self._head(200, "text/html; charset=utf-8", len(b), [("Cache-Control", "no-store"), ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")])
        self.wfile.write(b)


class Server(ThreadingHTTPServer):
    daemon_threads, request_queue_size, allow_reuse_address = True, 128, os.name != "nt"

    def handle_error(self, request, client_address):
        pass


def serve(cfg) -> tuple:
    app = App(cfg)
    srv = Server((cfg["host"], int(cfg["port"])), type("W", (Web,), {"app": app}))
    cfg["port"] = srv.server_address[1]
    return app, srv


def check(cfg) -> int:
    """자가 점검: 두뇌 한 마디 · 도구 목록 · 그림 엔진 · 크롬. 표 한 장."""
    app, rows = App(cfg), []

    def step(name, fn):
        t0 = time.time()
        try:
            ok, say = fn()
        except Exception as e:  # noqa
            ok, say = False, f"{type(e).__name__}: {str(e)[:120]}"
        rows.append((name, ok, say, time.time() - t0))
    b = app.slots.now()["brain"]
    step("두뇌 한 마디", lambda: (app.eng.start_ollama() and not app.eng.try_brain(b), b if app.eng.up() else "올라마가 꺼져 있습니다. 올라마를 켜면 됩니다"))

    def tools():
        n = len(app.box.specs())
        off = [app.box.labels.get(k, k) for k in app.box.bad]
        return not off and n > 0, f"도구 {n}개" + (" · 멈춘 묶음: " + ", ".join(off) if off else "")
    step("도구 목록", tools)
    if not os.path.isfile(os.path.join(cfg["tools"]["comfy_dir"], "main.py")):
        step("그림 엔진", lambda: (None, "아직 깔지 않았습니다. setup.ps1 을 -SkipComfy 없이 다시 돌리면 깔립니다"))
    else:
        step("그림 엔진", lambda: (lambda why: (not why, why or f"응답함 · {cfg['tools']['comfy_url']}"))(app.eng.comfy(threading.Event(), lambda t: None)))

    def crome():
        if not app.chrome.where()[1]:
            return None, "처음 한 번 확장을 넣으면 이어집니다. 화면에서 「크롬 열어 줘」 → 열린 창에 적힌 세 줄"
        app.chrome.ready()
        return True, "확장이 이어져 있음"
    step("크롬 이음", crome)
    app.close()
    for name, ok, say, sec in rows:
        print(f"{'됨  ' if ok else '할 일' if ok is None else '안 됨'} | {name} | {app.mask(say)} | {sec:.1f}초")
    return 1 if any(r[1] is False for r in rows) else 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", default=os.path.join(conf.HOUSE, "config.json"))
    p.add_argument("--check", action="store_true")
    p.add_argument("--comfy", action="store_true", help="그림 엔진(ComfyUI)만 깔고 끝낸다")
    p.add_argument("--import-old", metavar="폴더")
    a = p.parse_args()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = conf.load(a.config)
    if a.import_old:
        db = store.DB(os.path.join(cfg["data_dir"], "house.db"))
        r = store.import_old(db, a.import_old)
        db.close()
        print(f"옮긴 대화방 {r['rooms']}개 · 옮긴 글 {r['messages']}개 · 이미 있던 글 {r['already']}개")
        return 0
    if a.check:
        return check(cfg)
    if a.comfy:
        app = App(cfg)
        r = app.eng.install({}, threading.Event(), lambda t: print("  " + t, flush=True))
        app.close()
        print(re.sub(r"\s+", " ", r["text"])[:300])
        return 0 if r["ok"] else 1
    app, srv = serve(cfg)
    app.start()
    app.log("start", port=cfg["port"])
    print(f"열렸습니다: http://127.0.0.1:{cfg['port']}", flush=True)
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: threading.Thread(target=srv.shutdown, daemon=True).start())
    try:
        srv.serve_forever(poll_interval=0.2)
    finally:
        srv.server_close()
        app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
