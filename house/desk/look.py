# -*- coding: utf-8 -*-
"""보기와 읽기 — 링크 · 영상 · 소리 · 사진 · 문서를 끝까지 보고 읽어, 시각이나 쪽 번호가 붙은 글로.

일 하나 = {id, state:wait|run|need|done|fail|stop, kind, title, note, at:{n,total,unit}, text, cuts, need, error}. 뒤에서 돌고 화면에는 `look` 흐름으로 간다.
읽은 쪽 · 본 장면 · 나눠 적은 것은 바로 저장해서, 끊기거나 껐다 켜도 하던 데서 잇는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time

from . import docs as D
from .common import DATA_RULE, SAY, Halt, Say, bad, bad_doc, chunks, clock, cut_to, fence, flat, grams, guard, js, kind_of, now, read_json, run, tokens
from .watch import NeedLogin, said, subs

SCHEMA = """
CREATE TABLE IF NOT EXISTS looks (id INTEGER PRIMARY KEY AUTOINCREMENT, state TEXT NOT NULL, src TEXT NOT NULL, ask TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS docs (sha TEXT PRIMARY KEY, kind TEXT NOT NULL, unit TEXT NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', n INTEGER NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS pages (id INTEGER PRIMARY KEY AUTOINCREMENT, sha TEXT NOT NULL, n INTEGER NOT NULL, text TEXT NOT NULL, eye TEXT, pics TEXT NOT NULL DEFAULT '0', UNIQUE(sha, n));
CREATE VIRTUAL TABLE IF NOT EXISTS page_words USING fts5(g, tokenize="unicode61 remove_diacritics 0");
CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
FIRST_ASK = "시각이 붙은 정리: 무슨 이야기인지 · 첫 3초에 붙잡는 것(훅) · 컷 길이와 리듬 · 카메라 · 빛 · 색 · 소리 · 따라 할 점"
ALL = re.compile(r"요약|정리|전체|전부|모두|빠짐|줄거리|목차|훑|차근|처음부터|summar|overall|whole")
_ASKY = re.compile(r"^(?:얼마|무엇|뭐|뭘|어디|언제|누구|누가|왜|어떻게|어떤|몇|알려|적혀|적힌|나와|나오|있는|있나|있어|정해|되어|돼|이거|여기|문서|파일|쪽|페이지|대해|관해|해줘|주세요|찾아)[가-힣]*$")
PIC_MAX, CUT_MAX = 40, 160
EYE_DOC = "이 쪽에 적힌 글을 보이는 차례 그대로 모두 옮겨 적는다. 표는 [표] 를 쓰고 칸을 | 로 나눈다. 그림 · 도표 · 사진은 [그림] 을 쓰고 무엇이 보이는지 한두 문장. 설명이나 인사말 없이 적힌 것만."
EYE_PIC = "이 문서 쪽의 그림 · 사진 · 도표만 설명한다. 하나에 한두 문장, 도표면 숫자와 흐름까지. 본문 글은 다시 옮기지 않는다. 그림이 없으면 「없음」."
EYE_CUT = """영상의 컷 {n}개다. 그림 하나가 컷 하나이고, 한 그림 안에 그 컷의 처음 · 가운데 · 끝 장면이 왼쪽부터 놓여 있다(짧은 컷은 한 장면).
그림 차례대로 JSON 배열만 답한다. 칸: shot(전신/무릎 위/상반신/얼굴 가까이/손·물건/넓은 풍경) · camera(세 장면이 달라진 것으로 본 움직임: 멈춤/다가감/멀어짐/옆으로/따라감/손에 듦) · light(빛의 방향과 세기) · color(색감) · what(누가 무엇을 하는지, 어디인지) · words(화면에 적힌 글자, 없으면 빈 글)
[{{"shot":"","camera":"","light":"","color":"","what":"","words":""}}]"""
CUT_KEYS = ("shot", "camera", "light", "color", "what", "words")


class Look:
    def __init__(self, db, mind, tools, files, emit, log, folder, py="", chrome=None, on_done=None):
        """files.get(번호) → {path, name, kind} · files.add(경로) → {url}. chrome(url, stop, tell) = 주인의 크롬에서 보는 길(없어도 된다)."""
        self.db, self.mind, self.tools, self.files, self.emit, self.log, self.dir, self.py, self.chrome, self.on_done = db, mind, tools, files, emit, log, folder, py, chrome, on_done or (lambda p, t: None)
        self.live, self.lock, self.gate, self.off = {}, threading.RLock(), threading.Semaphore(3), False

    # ---------------------------------------------------------------- 일
    def start(self):
        for r in self.db.q("SELECT id FROM looks WHERE state IN ('wait','run')"):      # 껐다 켠 뒤 이어서
            self._go(r["id"])

    def close(self):
        self.off = True
        for j in list(self.live.values()):
            j["stop"].set()

    def add(self, url="", files=(), ask="", plain=False) -> dict:
        ask, url = str(ask or "").strip()[:4000], str(url or "").strip()
        got = []
        for f in files or []:
            x = self.files.get(f) if not os.path.isfile(str(f)) else {"path": os.path.abspath(str(f)), "name": os.path.basename(str(f))}
            if not x or not os.path.isfile(x["path"]):
                raise Say("그 파일을 찾는 데서 멈췄습니다. 다시 올려 주시면 봅니다")
            got.append({"path": x["path"], "name": x["name"]})
        if not url and not got:
            raise Say("링크를 붙이거나 파일을 올리면 봅니다")
        guard(ask, url, *[g["name"] for g in got])
        kinds = {kind_of(g["path"]) for g in got}
        kind = "link" if url else "image" if kinds == {"image"} else kinds.pop() if len(kinds) == 1 else "file"
        if len(got) > 1 and kind != "image":
            raise Say("영상 · 소리 · 문서는 하나씩 보내 주시면 끝까지 봅니다. 사진은 여러 장을 한꺼번에 봅니다")
        i = self.db.x("INSERT INTO looks(state,src,ask,kind,title,created_at) VALUES('wait',?,?,?,?,?)", (js({"url": url, "files": got, "plain": bool(plain)}), ask, kind, url or got[0]["name"] + (f" 외 {len(got) - 1}장" if len(got) > 1 else ""), now()))
        self._go(i)
        return self.get(i)

    def _go(self, i):
        with self.lock:
            if i in self.live:
                return
            r = self.db.one("SELECT * FROM looks WHERE id=?", (i,))
            self.live[i] = j = {"id": i, "stop": threading.Event(), "src": json.loads(r["src"]), "ask": r["ask"], "kind": r["kind"], "title": r["title"], "state": "wait", "body": {"note": "차례를 기다리는 중", "at": None, "text": "", "cuts": [], "says": []},
                                "told": 0.0, "end": threading.Event(), "dir": os.path.join(self.dir, "look", str(i))}
        threading.Thread(target=self._run, args=(j,), daemon=True, name=f"look-{i}").start()

    def _run(self, j):
        why = ""
        try:
            with self.gate:
                if j["stop"].is_set():
                    raise Halt()
                self._put(j, "run", note="여는 중")
                os.makedirs(j["dir"], exist_ok=True)
                {"link": self._link, "video": self._film, "audio": self._sound, "image": self._photo}.get(j["kind"], self._doc)(j)
            if (bad if j["kind"] in ("link", "video", "audio", "image") else bad_doc)(j["body"]["text"]):
                raise Say(SAY)
            self._put(j, "done", note="다 봤습니다")
            for f in j["src"]["files"][:1]:
                self.on_done(f["path"], j["body"]["text"])
        except Halt:
            if not self.off:
                self._put(j, "stop", note="멈췄습니다. 다시 누르면 하던 데서 잇습니다")
        except NeedLogin:
            self._put(j, "need", note="크롬에서 로그인하시면 이어서 봅니다", need={"what": "login", "label": "크롬에서 열기", "do": "집의 크롬에서 이 영상을 열어 로그인해 두고 「이어 보기」를 누르면 됩니다", "url": j["src"]["url"]})
        except Say as e:
            why = str(e)
        except TimeoutError:
            why = "오래 기다려도 답이 오지 않아 여기서 멈췄습니다. 다시 누르면 하던 데서 잇습니다"
        except Exception as e:  # noqa
            self.log("look_fail", err=type(e).__name__)
            why = f"보다가 집 안에서 멈췄습니다({type(e).__name__}). 다시 누르면 하던 데서 잇습니다"
        if why:
            if why == SAY:
                j["body"].update(text="", cuts=[], says=[])
            self._put(j, "fail", note=why, error=why)
        if j["state"] in ("done", "stop", "fail") and os.path.isdir(j["dir"]):      # 받은 영상은 치우고 컷 그림만 남긴다
            for n in os.listdir(j["dir"]):
                if n.startswith(("film.", "hear.", "sub.")) and (j["state"] == "done" or n.startswith("hear.")):
                    os.remove(os.path.join(j["dir"], n))
        with self.lock:
            self.live.pop(j["id"], None)
        j["end"].set()

    def _put(self, j, state=None, **kv):
        j["body"].update(kv)
        if state:
            j["state"] = state
            if state != "need":
                j["body"].pop("need", None)
            if state == "run":
                j["body"].pop("error", None)
        t, step = time.time(), re.sub(r"[\d:%/ ]+", "", str(kv.get("note") or ""))
        if state or t - j["told"] > 0.4 or step and step != j.get("step"):      # 하는 일이 바뀌면 바로, 숫자만 바뀌면 띄엄띄엄
            j["told"], j["step"] = t, step or j.get("step")
            self.db.x("UPDATE looks SET state=?, title=?, kind=?, body=? WHERE id=?", (j["state"], j["title"], j["kind"], js(j["body"]), j["id"]))
            self.emit("look", {"job": self._pub(j["id"], j["state"], j["kind"], j["title"], j["ask"], dict(j["body"], text="", says=[], cuts=[], len=len(j["body"]["text"])))})

    @staticmethod
    def _pub(i, state, kind, title, ask, b) -> dict:
        return dict({"id": i, "state": state, "kind": kind, "title": title, "ask": ask, "note": "", "at": None, "text": "", "cuts": [], "says": [], "need": None, "error": ""}, **b)

    def get(self, i) -> dict | None:
        j = self.live.get(int(i))
        if j:
            return self._pub(j["id"], j["state"], j["kind"], j["title"], j["ask"], j["body"])
        r = self.db.one("SELECT * FROM looks WHERE id=?", (int(i),))
        return dict(self._pub(r["id"], r["state"], r["kind"], r["title"], r["ask"], json.loads(r["body"])), time=r["created_at"]) if r else None

    def list(self, n=40) -> list:
        return [dict(self.get(r["id"]), text="", cuts=[], says=[]) for r in self.db.q("SELECT id FROM looks ORDER BY id DESC LIMIT ?", (n,))]

    def do(self, i, what) -> bool:
        i = int(i)
        if what == "stop":
            if i in self.live:
                self.live[i]["stop"].set()
                return True
            return False
        if what in ("again", "resume") and self.db.one("SELECT 1 FROM looks WHERE id=?", (i,)):
            self._go(i)
            return True
        return False

    def wait(self, i, stop, sec, tell=None) -> dict:
        j, end = self.live.get(int(i)), time.time() + sec
        while j and not j["end"].wait(0.1) and time.time() < end:
            if tell:
                tell(j["body"]["note"])
            if stop.is_set():
                j["stop"].set()
        return self.get(i)

    def _memo(self, key, make):
        """한 번 본 것은 다시 묻지 않는다."""
        k = hashlib.sha1(key.encode()).hexdigest()
        r = self.db.one("SELECT value FROM seen WHERE key=?", (k,))
        if r:
            return json.loads(r["value"])
        v = make()
        if v:
            self.db.x("INSERT OR REPLACE INTO seen(key,value) VALUES(?,?)", (k, js(v)))
        return v

    # ---------------------------------------------------------------- 두뇌에게 정리
    def _write(self, j, name, units, ask, rule=""):
        """units = [(표시, 글)]. 한 번에 들어가면 바로, 아니면 나눠 적은 뒤 모아서. 답은 나오는 대로 흘린다."""
        stop, note = j["stop"], lambda t: self._put(j, note=t)
        out = 2400
        room = max(1500, int((self.mind.ctx - out) * 0.86) - 700)
        total = sum(tokens(t) + 12 for _m, t in units)
        if j["src"].get("plain") and total < 9000:      # 대화 중인 두뇌가 부른 것: 자료를 그대로 넘겨 그 두뇌가 답한다
            j["body"]["text"] = "\n".join(f"[{m}] {t}" for m, t in units)
            return
        ps = chunks(units, room)
        level = 0
        while len(ps) > 1:
            level += 1
            notes = []
            for k, p in enumerate(ps):
                note(f"나눠 읽는 중 {k + 1}/{len(ps)}")
                j["body"]["at"] = {"n": k + 1, "total": len(ps), "unit": "묶음"} if level > 1 else j["body"]["at"]
                body = "\n".join(f"[{m}] {t}" for m, t in p)
                q = [{"role": "system", "content": "긴 자료를 나눠 읽으며 적어 두는 사람이다. " + DATA_RULE},
                     {"role": "user", "content": f"{fence(name, body)}\n\n물음: {ask}\n\n이 부분에서 물음에 필요한 것을 빠뜨리지 말고 적는다. 줄마다 앞에 [표시]를 그대로 옮겨 단다. 숫자 · 이름 · 날짜는 자료 그대로. 필요한 것이 없으면 「없음」."}]
                t = self._memo(f"{level}|{ask}|{hashlib.sha1(body.encode()).hexdigest()}|{self.mind.ctx}", lambda q=q: self.mind.say(q, stop, None, 1600, hot=0.2)["text"].strip())
                if t and t != "없음":
                    notes.append((f"{p[0][0]}~{p[-1][0]}" if p[0][0] != p[-1][0] else p[0][0], t))
            if sum(tokens(t) for _m, t in notes) >= 0.9 * sum(tokens(t) for p in ps for _m, t in p):      # 줄지 않으면 고르게 잘라 끝낸다
                notes = [(m, cut_to(t, max(80, room // max(1, len(notes)) - 20))) for m, t in notes]
            ps = chunks(notes or [("전체", "물음에 맞는 것이 없음")], room)
        note("정리하는 중")
        body = "\n".join(f"[{m}] {t}" for m, t in ps[0]) if ps else ""
        last = [0.0]

        def on(t):
            j["body"]["text"] += t
            last[0] += len(t)
            self.emit("look", {"id": j["id"], "delta": t})
        q = [{"role": "system", "content": "보고 읽은 것을 쉬운 한국어로 답하는 사람이다. " + DATA_RULE}, {"role": "user", "content": f"{fence(name, body)}\n\n물음: {ask}\n\n{rule}"}]
        while True:
            j["body"]["text"] = ""
            r = self.mind.say(q, stop, on, out, whole=False, hot=0.3)
            if r["why"] == "halt":
                raise Halt()
            if r["why"] == "down":
                raise Say("정리하다가 두뇌 엔진과의 연결이 끊겼습니다. 읽은 것은 남아 있어 다시 누르면 정리만 이어 합니다")
            if r["why"] != "yield":
                break
            self.emit("look", {"id": j["id"], "clear": True})
        if not j["body"]["text"].strip():
            raise Say("두뇌가 빈 답을 내서 여기서 멈췄습니다. 읽은 것은 남아 있어 다시 누르면 정리만 이어 합니다")

    # ---------------------------------------------------------------- 영상
    def _link(self, j):
        """링크 하나. 끝까지 받은 것이 있으면 다시 받지 않는다."""
        url, tell = j["src"]["url"], lambda t: self._put(j, note=t)
        keep = os.path.join(j["dir"], "got.json")
        got = None
        if os.path.isfile(keep):
            with open(keep, encoding="utf-8") as f:
                got = json.load(f)
            got = got if os.path.isfile(got.get("path") or "") else None
        if not got:
            try:
                got = self.tools.fetch(url, j["dir"], j["stop"], tell)
            except NeedLogin:
                v = self.chrome and self.chrome(url, j["stop"], tell)
                if not v:
                    raise
                return self._shots(j, v)
            with open(keep, "w", encoding="utf-8") as f:
                json.dump(got, f, ensure_ascii=False)
        guard(got.get("check") or got["title"])
        j["title"] = got["title"] or url
        if not got["path"]:
            raise Say("이 링크에서는 소개글만 있고 영상을 받는 데서 멈췄습니다. 영상 파일을 올리면 끝까지 봅니다")
        k = kind_of(got["path"])
        if k == "image":
            j["src"]["files"] = [{"path": got["path"], "name": got["title"]}]
            return self._photo(j)
        self._film(j, got["path"], got) if k == "video" else self._sound(j, got["path"], got)

    def _shots(self, j, v):
        """주인의 크롬에서 띄엄띄엄 찍은 화면으로 본 것."""
        guard(v["title"])
        j["title"] = v["title"] or j["title"]
        cuts = [[a, (v["shots"][k + 1][0] if k + 1 < len(v["shots"]) else a + 3)] for k, (a, _p) in enumerate(v["shots"])]
        self._see_cuts(j, None, cuts, [], [p for _a, p in v["shots"]])
        self._tell_film(j, {"title": j["title"], "by": "", "about": v["text"][:3000]}, cuts[-1][1], [], "소리는 듣지 못함", "크롬 화면을 3초마다 본 것")

    def _film(self, j, path="", got=None):
        path, got, stop = path or j["src"]["files"][0]["path"], got or {}, j["stop"]
        i = self.tools.ff.info(path, stop)
        if not i["video"]:
            return self._sound(j, path, got)
        sec = i["sec"] or got.get("sec") or 0
        j["body"]["at"] = {"n": 0, "total": round(sec), "unit": "초"}
        says, note = got.get("says") or [], ""
        side = os.path.splitext(path)[0]
        for e in (".ko.srt", ".srt", ".ko.vtt", ".vtt"):      # 옆에 놓인 자막 파일
            if not says and os.path.isfile(side + e):
                with open(side + e, encoding="utf-8", errors="replace") as f:
                    says = subs(f.read())
        mark = self._mark(path)
        if not says and i["audio"]:
            self._put(j, note="말소리를 듣는 중")
            says, note = self._hear(j, path, sec)
        cuts = self._memo(f"cuts|{mark}", lambda: self.tools.cuts(path, sec, stop, lambda t: self._put(j, note=t)))
        if len(cuts) <= 1 and sec > 20:      # 컷 없이 이어지는 영상은 고르게 나눠 본다
            step = max(5.0, sec / 40)
            cuts = [[round(a * step, 2), round(min(sec, (a + 1) * step), 2)] for a in range(int(sec / step) + 1) if a * step < sec - 0.5]
            note += " · 컷 없이 이어지는 영상이라 고르게 나눠 봄"
        self._see_cuts(j, path, cuts, says)
        if i["audio"]:
            loud = self._memo(f"loud|{mark}", lambda: self.tools.loud(path, stop))
        else:
            loud = "소리 줄이 없는 영상"
        self._tell_film(j, dict(got, w=i["w"], h=i["h"]), sec, says, loud, note.strip(" ·"))

    def _hear(self, j, path, sec):
        """(받아쓴 말, 남길 말). 끝까지 받아쓴 것만 간직한다(듣다 만 것은 다시 누르면 처음부터 듣는다)."""
        part = []

        def go():
            says, why = self.tools.hear(path, j["dir"], j["stop"], lambda t: self._put(j, note=t), "", sec)
            part[:] = [says, why]
            return {"says": says} if says and not why else None
        got = self._memo(f"hear|{self._mark(path)}", go)
        return (got["says"], "") if got else (part[0], part[1] or "말소리가 없습니다")

    @staticmethod
    def _mark(path) -> str:
        """큰 파일의 빠른 지문: 크기 + 앞 · 가운데 · 뒤."""
        n, h = os.path.getsize(path), hashlib.sha1()
        with open(path, "rb") as f:
            for at in {0, max(0, n // 2), max(0, n - (1 << 20))}:
                f.seek(at)
                h.update(f.read(1 << 20))
        return f"{n}:{h.hexdigest()}"

    def _see_cuts(self, j, path, cuts, says, pics=None):
        """컷마다 그림을 뽑아 보는 눈에게. 표(cuts)를 채운다."""
        stop, rows = j["stop"], []
        for n, (a, b) in enumerate(cuts):
            rows.append(dict({"n": n + 1, "start": a, "end": b, "sec": round(b - a, 2), "say": said(says, a, b), "pic": ""}, **{k: "" for k in CUT_KEYS}))
        j["body"]["cuts"] = rows
        eye = self.mind.eyes()
        want = list(range(len(rows)))
        if len(want) > CUT_MAX:
            want = sorted({round(k * (len(rows) - 1) / (CUT_MAX - 1)) for k in range(CUT_MAX)})
            j["body"]["few"] = f"컷 {len(rows)}개 가운데 고르게 {len(want)}개를 눈으로 봄"
        if not eye:
            j["body"]["few"] = "「보는 눈」 자리가 비어 있어 컷 길이와 말로만 봄. 창고에서 사진 보는 모델을 끼우면 장면까지 봅니다"
        ready = []
        for c, n in enumerate(want):
            if stop.is_set():
                raise Halt()
            r = rows[n]
            f = pics[n] if pics else os.path.join(j["dir"], f"cut_{n + 1:04d}.jpg")
            if pics or os.path.isfile(f) or self.tools.strip(path, r["start"], r["end"], f, stop):
                r["pic"] = self.files.add(f)["url"]
                ready.append((r, f))
            if eye and (len(ready) == 4 or c == len(want) - 1 and ready):
                self._put(j, note=f"장면을 보는 중 {c + 1}/{len(want)}", at={"n": round(r["end"]), "total": round(rows[-1]["end"]), "unit": "초"})
                self._ask_cuts(ready, stop)
                ready = []
            elif not eye:
                ready = []
        self._put(j)

    def _ask_cuts(self, ready, stop):
        ims = []
        for _r, f in ready:
            with open(f, "rb") as h:
                ims.append(h.read())
        key = "cut|" + self.mind.eyes() + "|" + "".join(hashlib.sha1(b).hexdigest() for b in ims)

        def ask():
            t = self.mind.see(ims, EYE_CUT.format(n=len(ims)), stop, 260 * len(ims) + 200)
            o = read_json(t)
            o = [o] if isinstance(o, dict) else o
            if isinstance(o, list) and len(o) >= len(ims) and all(isinstance(x, dict) for x in o):
                return o[:len(ims)]
            if len(ims) == 1:
                return [o[0]] if isinstance(o, list) and o and isinstance(o[0], dict) else [{"what": flat(t, 300)}]
            return [self._one_cut(b, stop) for b in ims]      # 묶어 물은 답의 수가 맞지 않으면 하나씩
        for (r, _f), o in zip(ready, self._memo(key, ask)):
            for k in CUT_KEYS:
                r[k] = flat(o.get(k), 300)
            if bad(" ".join(r[k] for k in CUT_KEYS), window=0):
                raise Say(SAY)

    def _one_cut(self, b, stop) -> dict:
        t = self.mind.see([b], EYE_CUT.format(n=1), stop, 460)
        o = read_json(t)
        o = o[0] if isinstance(o, list) and o else o
        return o if isinstance(o, dict) else {"what": flat(t, 300)}

    def _tell_film(self, j, got, sec, says, loud, note):
        rows = j["body"]["cuts"]
        j["body"]["says"] = [{"at": a, "to": b, "text": t} for a, b, t in says]
        n = [r["sec"] for r in rows]
        head = f"제목: {got.get('title') or j['title']}" + (f" · 올린 이: {got['by']}" if got.get("by") else "") + f" · 길이 {clock(sec)}" + (f" · 화면 {got['w']}×{got['h']}" if got.get("w") else "") + \
               f"\n컷 {len(rows)}개 · 평균 {sum(n) / max(1, len(n)):.1f}초 · 가장 짧은 {min(n, default=0):.1f}초 · 가장 긴 {max(n, default=0):.1f}초\n소리: {loud}" + "".join(f"\n{x}" for x in (note, j["body"].get("few")) if x) + (f"\n소개글: {got['about'][:3000]}" if got.get("about") else "")
        seen = any(r["what"] for r in rows)
        units = [("소개", head)]
        for r in rows:
            t = " · ".join(f"{k} {r[c]}" for k, c in (("크기", "shot"), ("카메라", "camera"), ("빛", "light"), ("색", "color"), ("장면", "what"), ("화면 글자", "words"), ("말", "say")) if r[c])
            units.append((f"{clock(r['start'])}~{clock(r['end'])} 컷{r['n']} {r['sec']:.1f}초", t or "(본 것 없음)"))
        if says and not seen:
            units += [(clock(a), t) for a, _b, t in says]
        if bad("\n".join(t for _m, t in units[1:])):
            raise Say(SAY)
        j["body"]["note_film"] = note
        self._write(j, "영상을 보고 들은 것", units, j["ask"] or FIRST_ASK, "시각(0:12)을 달아 답한다. 자료의 컷 길이와 말을 근거로 쓰고, 보지 못하거나 듣지 못한 것은 그렇다고 한 줄로 적는다.")

    def _sound(self, j, path="", got=None):
        path, got = path or j["src"]["files"][0]["path"], got or {}
        sec = self.tools.ff.info(path, j["stop"])["sec"] or got.get("sec") or 0
        j["body"]["at"] = {"n": 0, "total": round(sec), "unit": "초"}
        says, note = (got["says"], "") if got.get("says") else self._hear(j, path, sec)
        loud = self.tools.loud(path, j["stop"])
        if note and not says and not j["ask"]:
            j["ask"] = "이 소리의 길이와 세기를 알려 주고, 말소리를 듣지 못한 까닭을 그대로 전한다"
        if bad("\n".join(t for _a, _b, t in says)):
            raise Say(SAY)
        j["body"]["says"] = [{"at": a, "to": b, "text": t} for a, b, t in says]
        self._write(j, "소리를 들은 것", [("소개", f"제목: {j['title']} · 길이 {clock(sec)} · {loud}" + (f"\n{note}" if note else ""))] + [(clock(a), t) for a, _b, t in says], j["ask"] or "시각이 붙은 정리: 무슨 이야기인지, 중요한 말, 정한 것과 할 일", "시각(0:12)을 달아 답한다.")

    # ---------------------------------------------------------------- 사진
    def _photo(self, j):
        fs, stop = j["src"]["files"], j["stop"]
        if not self.mind.eyes():
            raise Say("「보는 눈」 자리가 비어 있어 사진을 보는 데서 멈췄습니다. 창고에서 사진 보는 모델을 끼우면 봅니다")
        ask, units = j["ask"] or "무엇이 보이는지, 구도 · 빛 · 색 · 글자까지 알려 준다", []
        for k, f in enumerate(fs):
            self._put(j, note=f"사진을 보는 중 {k + 1}/{len(fs)}", at={"n": k, "total": len(fs), "unit": "장"})
            with open(f["path"], "rb") as h:
                b = self._picture(h.read(), j)
            t = self._memo(f"photo|{ask if len(fs) == 1 else ''}|{self.mind.eyes()}|{hashlib.sha1(b).hexdigest()}", lambda b=b: self.mind.see([b], (f"이 사진을 보고 답한다. 물음: {ask}" if len(fs) == 1 else f"이 사진에 보이는 것을 빠짐없이 적는다(사람 · 옷 · 물건 · 곳 · 구도 · 빛 · 색 · 글자). 나중에 이 물음에 쓰인다: {ask}") + "\n한국어로만, 보이는 것만.", stop, 900).strip())
            if bad(t, window=0):
                raise Say(SAY)
            units.append((f"{k + 1}번 사진 {f['name']}", t))
        if len(units) == 1:
            j["body"]["text"] = units[0][1]
            if not units[0][1]:
                raise Say("보는 눈이 빈 답을 내서 여기서 멈췄습니다. 다시 누르면 한 번 더 봅니다")
            return
        self._write(j, "사진들을 본 것", units, ask, "몇 번 사진인지 달아 답한다.")

    def _picture(self, b, j) -> bytes:
        """보는 눈이 읽는 꼴(PNG · JPG)로. 아주 큰 사진은 줄인다."""
        if (b[:8] == b"\x89PNG\r\n\x1a\n" or b[:2] == b"\xff\xd8") and len(b) < 3 << 20 or not self.tools.ff.exe:
            return b
        os.makedirs(j["dir"], exist_ok=True)
        a, o = os.path.join(j["dir"], "pic_" + secrets.token_hex(4)), os.path.join(j["dir"], "pic_" + secrets.token_hex(4) + ".jpg")
        with open(a, "wb") as f:
            f.write(b)
        run([self.tools.ff.exe, "-v", "error", "-y", "-i", a, "-frames:v", "1", "-vf", "scale='min(1600,iw)':-2", "-q:v", "3", o], j["stop"], 60)
        out = b
        if os.path.isfile(o):
            with open(o, "rb") as f:
                out = f.read() or b
            os.remove(o)
        os.remove(a)
        return out

    # ---------------------------------------------------------------- 문서
    def load(self, path, j) -> dict:
        """문서를 쪽으로 저장하고 {sha, kind, unit, title, note, n}. 읽어 둔 문서는 바로."""
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        sha = h.hexdigest()
        r = self.db.one("SELECT * FROM docs WHERE sha=?", (sha,))
        if r and not r["note"].startswith("쪽 번호"):
            return dict(r)

        def tell(n, of):
            self._put(j, note=f"{n}/{of}쪽을 여는 중", at={"n": n, "total": of, "unit": "쪽"})
        d = D.open_doc(path, j["stop"], tell, self.py)
        rows = [("DELETE FROM page_words WHERE rowid IN (SELECT id FROM pages WHERE sha=?)", (sha,)), ("DELETE FROM pages WHERE sha=?", (sha,))]
        for p in d["pages"]:
            pics = str(p["pics"]) if d["kind"] == "pdf" else js(p["pics"][:12]) if p["pics"] else "0"
            rows.append(("INSERT INTO pages(sha,n,text,pics) VALUES(?,?,?,?)", (sha, p["n"], p["text"], pics)))
            rows.append(("INSERT INTO page_words(rowid,g) VALUES(last_insert_rowid(),?)", (" ".join(grams(p["text"])),)))
        rows.append(("INSERT OR REPLACE INTO docs(sha,kind,unit,title,note,n,created_at) VALUES(?,?,?,?,?,?,?)", (sha, d["kind"], d["unit"], os.path.basename(path), d["note"], len(d["pages"]), now())))
        if any(bad_doc(p["text"]) for p in d["pages"]):
            raise Say(SAY)
        if not d["pages"]:
            raise Say("이 문서에는 읽을 글과 그림이 없어 여기서 멈췄습니다. 다른 파일이면 다시 올려 주세요")
        self.db.many(rows)
        return dict(self.db.one("SELECT * FROM docs WHERE sha=?", (sha,)))

    def page(self, path, n) -> dict:
        """화면에 펼칠 한 쪽 {n, total, text, pic}. 쪽 그림은 한 번만 뜬다."""
        j = {"id": 0, "stop": threading.Event(), "src": {}, "ask": "", "kind": "doc", "title": "", "state": "run", "body": {"text": "", "at": None, "note": ""}, "told": 0.0, "dir": ""}
        doc = self.load(path, j)
        n = max(1, min(doc["n"], int(n)))
        r = self.db.one("SELECT text, eye FROM pages WHERE sha=? AND n=?", (doc["sha"], n)) or {"text": "", "eye": ""}
        pic = os.path.join(self.dir, "pages", f"{doc['sha'][:24]}_{n}.png")
        if doc["kind"] == "pdf" and doc["unit"] == "쪽" and not os.path.isfile(pic):
            d = os.path.join(self.dir, "pages", "t" + secrets.token_hex(4))
            try:
                got = D.pdf_png(path, [n], d, j["stop"], self.py).get(n)
                if got:
                    os.replace(got, pic)
            except (Say, OSError):
                pass      # 그림을 못 뜨면 글로
            finally:
                shutil.rmtree(d, ignore_errors=True)
        return {"n": n, "total": doc["n"], "text": "\n".join(x for x in (r["text"], r["eye"]) if x), "pic": self.files.add(pic, f"{n}쪽")["url"] if os.path.isfile(pic) else ""}

    def eyes_on(self, path, doc, ns, j, pictures=True):
        """글이 없는 쪽은 그림으로 떠서 읽고, 그림이 든 쪽은 그림도 본다. ns = 볼 쪽(None = 전부)."""
        blind, look = [], []
        for r in self.db.q("SELECT n, text, pics FROM pages WHERE sha=? AND eye IS NULL ORDER BY n", (doc["sha"],)):
            if ns is not None and r["n"] not in ns:
                continue
            if doc["kind"] == "pdf":
                big = float(r["pics"] or 0)
                (blind if len(re.sub(r"\s", "", r["text"])) < 20 and big > 0.02 else look if big >= 0.06 else []).append(r["n"])
            elif r["pics"] != "0":
                look.append(r["n"])
        look = look if pictures else []
        if not blind and not look:
            return ""
        if not self.mind.eyes():
            return f"그림으로만 된 {len(blind)}쪽은 「보는 눈」 자리가 비어 있어 읽지 못함. 창고에서 사진 보는 모델을 끼우면 읽습니다" if blind else ""
        say = f"그림이 든 {len(look)}{doc['unit']} 가운데 앞의 {PIC_MAX}{doc['unit']}만 그림까지 봄" if len(look) > PIC_MAX else ""
        todo = sorted([(n, True) for n in blind] + [(n, False) for n in look[:PIC_MAX]])
        z = D.Zip(path) if doc["kind"] != "pdf" else None
        for k in range(0, len(todo), 6):
            part = todo[k:k + 6]
            pngs = D.pdf_png(path, [n for n, _b in part], j["dir"], j["stop"], self.py) if doc["kind"] == "pdf" else {}
            for m, (n, whole) in enumerate(part):
                self._put(j, note=f"{n}{doc['unit']}{'을' if doc['unit'] in ('쪽', '장', '부분') else '를'} 눈으로 읽는 중", at={"n": n, "total": doc["n"], "unit": doc["unit"]})
                if doc["kind"] == "pdf":
                    if not pngs.get(n):
                        continue
                    with open(pngs[n], "rb") as f:
                        ims = [self._picture(f.read(), j)]
                    os.remove(pngs[n])
                else:
                    names = json.loads(self.db.one("SELECT pics FROM pages WHERE sha=? AND n=?", (doc["sha"], n))["pics"])
                    ims = [self._picture(b, j) for b in (z.pic(x) for x in names[:4]) if len(b) > 2000]
                t = self.mind.see(ims, EYE_DOC if whole else EYE_PIC, j["stop"], 2600 if whole else 500).strip() if ims else ""
                if bad_doc(t):
                    raise Say(SAY)
                t = "" if t.strip(" .「」") == "없음" else t if whole or not t else "[그림] " + t
                r = self.db.one("SELECT id, text FROM pages WHERE sha=? AND n=?", (doc["sha"], n))
                self.db.many([("UPDATE pages SET eye=? WHERE id=?", (t, r["id"])), ("DELETE FROM page_words WHERE rowid=?", (r["id"],)), ("INSERT INTO page_words(rowid,g) VALUES(?,?)", (r["id"], " ".join(grams(r["text"] + "\n" + t))))])
        return say

    def pages(self, doc, ns=None) -> list:
        return [(f"{r['n']}{doc['unit']}", "\n".join(x for x in (r["text"], r["eye"]) if x) or "(글이 없는 " + doc["unit"] + ")") for r in self.db.q("SELECT n, text, eye FROM pages WHERE sha=? ORDER BY n", (doc["sha"],)) if ns is None or r["n"] in ns]

    def find(self, doc, ask, room) -> list | None:
        """물음과 맞는 쪽들. 물음의 낱말이 거의 안 보이면 None(처음부터 끝까지 읽는다)."""
        words = [w for w in (_ASKY.sub("", x) for x in re.findall(r"[가-힣]+|[A-Za-z0-9]+", ask)) if grams(w)]
        g = list(dict.fromkeys(x for w in words for x in grams(w)))[:60]
        if not g:
            return None
        hit = self.db.q("SELECT p.n, bm25(page_words) s, page_words.g g FROM page_words JOIN pages p ON p.id=page_words.rowid WHERE page_words MATCH ? AND p.sha=? ORDER BY s LIMIT 400", (" OR ".join(f'"{x}"' for x in g), doc["sha"]))
        # 몇 쪽에만 나오는 낱말이 하나라도 들었어야 「찾았다」고 본다. 어디에나 있는 낱말뿐이면 끝까지 읽는다
        few, pages = max(3, doc["n"] * 0.15), [set(h["g"].split()) for h in hit]
        rare = [w for w in words if 0 < sum(set(grams(w)[:2]) <= x for x in pages) <= few]
        if not rare:
            return None
        hit = [h for h, x in zip(hit, pages) if any(set(grams(w)[:2]) <= x for w in rare)][:24]
        ns, used = set(), 0
        for h in hit:
            for n in (h["n"], h["n"] + 1, h["n"] - 1):
                r = self.db.one("SELECT text, eye FROM pages WHERE sha=? AND n=?", (doc["sha"], n))
                if r and n not in ns:
                    k = tokens(r["text"] + (r["eye"] or "")) + 12
                    if used + k > room and ns:
                        return sorted(ns)
                    ns.add(n)
                    used += k
        return sorted(ns)

    def _doc(self, j):
        path = j["src"]["files"][0]["path"]
        self._put(j, note="문서를 여는 중")
        doc = self.load(path, j)
        want = pages_of(j["src"].get("pages") or j["ask"], doc["n"]) if doc["unit"] in ("쪽", "장", "시트") else None
        note = self.eyes_on(path, doc, want, j)
        ask, room = j["ask"] or "무슨 문서인지, 중요한 내용과 숫자를 빠뜨리지 않고 정리", int((self.mind.ctx - 2400) * 0.8) - 700
        us = self.pages(doc, want)
        if want is None and not ALL.search(ask) and j["ask"] and sum(tokens(t) for _m, t in us) > room:
            ns = self.find(doc, ask, room)
            if ns:
                us = self.pages(doc, set(ns))
                j["body"]["read"] = f"{doc['n']}{doc['unit']} 가운데 물음과 맞는 {len(ns)}{doc['unit']}을 읽음"
        j["body"]["at"] = {"n": doc["n"], "total": doc["n"], "unit": doc["unit"]}
        j["body"]["doc"] = {"pages": doc["n"], "unit": doc["unit"]}
        self._write(j, doc["title"], [("문서", f"{doc['title']} · 모두 {doc['n']}{doc['unit']}" + "".join(f"\n{x}" for x in (doc["note"], note) if x))] + us, ask, f"근거가 된 곳을 (12{doc['unit']}) 처럼 달아 답한다.")

    def read(self, path, pages="", ask="", j=None, chars=12000) -> str:
        """두뇌의 도구가 바로 읽는 길: 쪽을 적으면 그 쪽 글, 물음이면 맞는 쪽, 둘 다 없으면 앞에서부터."""
        doc = self.load(path, j)
        ns = pages_of(pages, doc["n"], True) if pages else None
        if ns is None and ask and not ALL.search(ask):
            f = self.find(doc, ask, chars // 2)
            ns = set(f) if f else None
        self.eyes_on(path, doc, ns if ns is not None else set(range(1, 9)), j)
        out, used, last = [], 0, 0
        for m, t in self.pages(doc, ns):
            if used and used + len(t) > chars:
                break
            out.append(f"[{m}]\n{t[:chars]}")
            used += len(t)
            last = m
        return f"{doc['title']} · 모두 {doc['n']}{doc['unit']}" + (f" · 여기 실은 것은 {len(out)}{doc['unit']}(마지막 {last}). 더 볼 곳은 pages 에 적는다" if len(out) < doc["n"] else "") + "\n" + fence(doc["title"], "\n\n".join(out))


def pages_of(t, total, bare=False) -> set | None:
    """「12쪽부터 15쪽」 · 「3-5쪽」 · 「p.7」 · (bare) 「3,5-8」 → {쪽}. 안 적혀 있으면 None."""
    t, out, u = str(t or ""), set(), r"\s*(?:쪽|페이지|장(?!면|소|점|르|비|식)|시트|p\b)"
    if bare and re.fullmatch(r"[\d\s,\-~쪽장]+", t):
        for m in re.finditer(r"(\d+)(?:\s*[-~]\s*(\d+))?", t):
            out |= set(range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1))
    else:
        for m in re.finditer(r"(\d+)" + u + r"?\s*(?:부터|에서|[-~])\s*(\d+)" + u, t):
            out |= set(range(int(m.group(1)), int(m.group(2)) + 1))
        for m in re.finditer(r"(\d+)" + u + r"|(?i:\bp\.?\s*)(\d+)", t):
            if not re.match(r"\s*(?:으로|로|분량|이내|안에|짜리)", t[m.end():]):
                out.add(int(m.group(1) or m.group(2)))
    out = {n for n in out if 1 <= n <= total}
    return out or None


def drop(folder):
    shutil.rmtree(folder, ignore_errors=True)
