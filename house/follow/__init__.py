# -*- coding: utf-8 -*-
"""보고 따라 하기 — 화면 녹화나 유튜브를 보고 하는 순서를 익히고, 말씀하시면 크롬에서 그대로 한다.

    steps.py  순서 ↔ 글(사람이 고치는 그 글)
    see.py    녹화 → 순서
    run.py    순서 → 크롬에서 한 줄씩
    wire.py   집에 붙이기. 도구 둘: way_learn(익히기) · way_do(따라 하기)

순서는 「배운 것」 의 한 종류(kind: steps)로 간직한다. 그래서 가르치기 화면 · 고치기 · 지우기 · 말씀에 맞는 것 떠올리기를 그대로 쓴다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time

import eyes
from chrome import Trouble
from desk.common import SAY, VID, Halt, bad, flat, guard, kind_of
from desk.watch import NeedLogin
from learn import grams
from sites import Say
from toolbox import Stopped

from . import see
from . import steps as S
from .run import Run

LINK = re.compile(r"https?://\S+")
FILMS = re.compile(r"(?i)https?://(?:[\w-]+\.)*(?:youtube\.com|youtu\.be|vimeo\.com|instagram\.com|tiktok\.com|loom\.com|naver\.tv|dailymotion\.com)/|\.(?:mp4|webm|mov|mkv|m4v)(?:\?|$)")
JOBS = "way_jobs"


class Follow:
    def __init__(self, learn, hand, desk, files, db, log, folder):
        self.learn, self.hand, self.desk, self.files, self.db, self.log, self.dir = learn, hand, desk, files, db, log, folder
        self.live, self.lock, self.gate, self.off = {}, threading.RLock(), threading.Semaphore(1), False
        learn.way = self

    # ---------------------------------------------------------------- 익히기
    @staticmethod
    def film(path) -> bool:
        return str(path).lower().endswith(VID)

    hide = staticmethod(S.hide)

    def take(self, i, text, path=""):
        """「배운 것」 i 번으로 새로 들어온 것: 녹화 파일 · 링크 · 적어 주신 글."""
        m = LINK.search(text) if not path else None
        rest = (text[:m.start()] + text[m.end():]).strip() if m else ""
        if path or m and (not rest or FILMS.search(m.group(0)) and "\n" not in text.strip()):
            return self._go(i, {"path": path, "url": m.group(0) if m else "", "ask": rest if m else "" if self.film(text) else text})
        w, lost = S.read(text)
        if w["steps"] and not lost:
            return self.keep(i, w)
        self._go(i, {"text": text})

    def keep(self, i, w):
        n = sum(not s["sure"] for s in w["steps"])
        b = S.blanks(w)
        self.learn.set(i, S.write(w), f"{len(w['steps'])}줄" + (" · 할 때마다 바뀌는 것: " + ", ".join(b) if b else "") + (f" · 확실하지 않은 줄 {n}개" if n else ""), S.flat(w["name"] + " " + w["when"]))

    def _go(self, i, src):
        with self.lock:
            old = self.live.get(i)
            if old:
                old["stop"].set()
            j = self.live[i] = {"id": i, "src": src, "stop": threading.Event(), "end": threading.Event(), "note": "차례를 기다리는 중", "why": "", "at": 0.0}
            self.db.setj(JOBS, dict(self.db.getj(JOBS, {}) or {}, **{str(i): src}))
        self.learn.set(i, None, j["note"])
        threading.Thread(target=self._work, args=(j,), daemon=True, name=f"way-{i}").start()

    def _tell(self, j, t):
        j["note"] = t
        if not self.db.one("SELECT 1 FROM learned WHERE id=?", (j["id"],)):      # 카드를 지우셨다
            j["stop"].set()
            raise Halt()
        if time.time() - j["at"] > 0.7:
            j["at"] = time.time()
            self.learn.set(j["id"], None, t)

    def _work(self, j):
        i, src, d, why = j["id"], j["src"], os.path.join(self.dir, f"w{j['id']}"), ""
        try:
            with self.gate:
                if j["stop"].is_set():
                    raise Halt()
                if src.get("text"):
                    self._tell(j, "순서로 옮기는 중")
                    w = see.from_text(self.desk.mind, src["text"], j["stop"])
                else:
                    os.makedirs(d, exist_ok=True)
                    w = self._watch(j, src, d)
            if not w or not w["steps"]:
                raise Say("줄마다 「누르기 「단추」」 「넣기 「칸」 ← {가사}」 꼴로 적으면 순서로 간직합니다" if src.get("text") else "녹화에서 누르거나 넣는 것이 보이지 않아 멈췄습니다. 화면 전체가 또렷이 보이게 다시 녹화해 주시면 됩니다")
            if bad(S.write(w)):
                raise Say(SAY)
            self._tell(j, "적는 중")
            self.keep(i, w)
        except Halt:
            why = "" if self.off or self.desk.mind.off else "멈췄습니다. 다시 넣어 주시면 이어서 봅니다"
        except NeedLogin:
            why = "로그인해야 보이는 영상입니다. 집의 크롬에서 그 사이트에 로그인해 두고 다시 넣어 주시면 봅니다"
        except (Say, ValueError) as e:
            why = str(e)
        except Exception as e:  # noqa
            self.log("way_fail", err=type(e).__name__)
            why = f"보다가 집 안에서 멈췄습니다({type(e).__name__}). 다시 넣어 주시면 됩니다"
        shutil.rmtree(d, ignore_errors=True)      # 받은 영상과 장면 그림은 남기지 않는다
        j["why"] = why
        if why:
            self.learn.set(i, None, why)
        with self.lock:
            if self.live.get(i) is j:
                self.live.pop(i)
                if not (self.off or self.desk.mind.off):
                    self.db.setj(JOBS, {k: v for k, v in (self.db.getj(JOBS, {}) or {}).items() if k != str(i)})
        j["end"].set()

    def _watch(self, j, src, d) -> dict | None:
        mind, ears, stop, tell = self.desk.mind, self.desk.ears, j["stop"], lambda t: self._tell(j, t)
        if not mind.eyes():
            raise Say("「보는 눈」 자리가 비어 있어 녹화를 보는 데서 멈췄습니다. 창고에서 사진 보는 모델을 끼우면 봅니다")
        path, got, pics = src.get("path") or "", {}, []
        if src.get("url"):
            try:
                got = ears.fetch(src["url"], d, stop, tell)
                path = got["path"]
            except NeedLogin:
                v = self.desk.look.chrome and self.desk.look.chrome(src["url"], stop, tell)
                if not v:
                    raise
                got, pics = {"title": v["title"], "says": []}, [(a, None, p) for a, p in v["shots"]][:see.SHOTS]
        title = got.get("title") or os.path.splitext(os.path.basename(path))[0]
        guard(title, got.get("check") or "", src.get("ask") or "")
        says = got.get("says") or []
        if not pics:
            if not os.path.isfile(path):
                raise Say("녹화 파일이 그 자리에 없어 멈췄습니다. 다시 넣어 주시면 봅니다")
            info = ears.ff.info(path, stop)
            if not info["video"]:
                raise Say("화면이 든 영상 파일이면 보고 익힙니다")
            if info["audio"] and not says:
                tell("말소리를 듣는 중")
                says, _why = ears.hear(path, d, stop, tell, "", info["sec"])
            tell("화면이 바뀌는 곳을 고르는 중")
            at = see.moments(see.frames(ears.ff, path, info["sec"], stop), lambda t: tell(f"화면이 바뀌는 곳을 고르는 중 {t}"))
            pics = see.shots(ears.ff, path, at, d, stop)
        if len(pics) < 2:
            return None
        tell(f"녹화 보는 중 · 1/{len(pics)} 장면")
        rows = see.rows(mind, pics, says, stop, lambda t: tell("녹화 보는 중 · " + t), self._memo)
        tell("순서로 적는 중")
        return see.tidy(mind, rows, says, title, src.get("ask") or "", stop)

    def _memo(self, ims, ask, make):
        """한 번 본 장면은 다시 묻지 않는다(껐다 켜도 이어 보게)."""
        return self.desk.look._memo("way|" + self.desk.mind.eyes() + "|" + hashlib.sha1((ask + "|").encode() + b"".join(hashlib.sha1(b).digest() for b in ims)).hexdigest(), make)

    def start(self):
        """껐다 켠 뒤: 보다 만 것을 이어서."""
        for k, src in list((self.db.getj(JOBS, {}) or {}).items()):
            if self.db.one("SELECT 1 FROM learned WHERE id=?", (int(k),)):
                self._go(int(k), src)

    def close(self):
        self.off = True
        for j in list(self.live.values()):
            j["stop"].set()
        for j in list(self.live.values()):
            j["end"].wait(3)

    # ---------------------------------------------------------------- 찾기
    def all(self) -> list:
        return [dict(id=r["id"], text=r["text"], state=r["state"], **S.read(r["text"])[0]) for r in self.db.q("SELECT * FROM learned WHERE kind='steps' ORDER BY id DESC")]

    def hint(self, r) -> str:
        """말씀 뒤 「기억」 에 붙는 한 줄."""
        w = S.read(r["text"])[0]
        return f"- 익혀 둔 순서 「{w['name']}」: way_do(way={r['id']}" + (", fill={" + ", ".join(S.blanks(w)) + "}" if S.blanks(w) else "") + ") 로 그대로 한다" if w["steps"] else ""

    def pick(self, word, said="") -> dict:
        ws = [w for w in self.all() if w["steps"]]
        if not ws:
            raise Say("아직 익힌 순서가 없다. 녹화나 링크, 적어 주신 글이 있으면 way_learn 으로 먼저 익힌다")
        word = str(word or "").strip()
        hit = [w for w in ws if str(w["id"]) == word.strip("번# ")] or [w for w in ws if S.bare(w["name"]) == S.bare(word)]
        if not hit:
            g = set(grams(word + " " + said[:300]))
            by = sorted(((len(g & set(grams(w["name"] + " " + w["when"]))), w["id"], w) for w in ws), key=lambda x: x[:2], reverse=True)
            if by[0][0] >= 2 and (len(by) == 1 or by[0][0] > by[1][0]):
                hit = [by[0][2]]
        if not hit:
            raise Say("어느 순서인지 번호로 고른다:\n" + "\n".join(f"- {w['id']}번 {w['name']}" + (f" ({w['when']})" if w["when"] else "") for w in ws[:30]))
        return hit[0]

    # ---------------------------------------------------------------- 두뇌 도구
    def learn_tool(self, a, turn) -> dict:
        path, url, text = "", str(a.get("url") or "").strip(), str(a.get("text") or "").strip()
        if a.get("file"):
            path = self.desk._path(a["file"], turn)
        if not (path or url or text):
            path = self._last_film(turn)
        if path and not self.film(path):
            raise Say("화면이 움직이는 녹화 파일(mp4 · mkv · webm · mov)이면 보고 익힌다. 글로 적힌 순서는 text 에 넣는다")
        if a.get("way"):      # 있던 순서를 고친다
            i = self.pick(a["way"])["id"]
            self.learn.edit(i, {"text": text}) if text else self._go(i, {"path": path, "url": url, "ask": str(a.get("ask") or "")})
        elif url or path:
            i = self.learn.add(url if not path else "", "steps", "owner", path)["id"]
            if a.get("ask"):
                self.live.get(i, {"src": {}})["src"]["ask"] = str(a["ask"])
        else:
            i = self.learn.add(text, "steps")["id"]
        j, end = self.live.get(i), time.time() + 1200
        with self.desk._hold(turn.get("cid")):
            while j and not j["end"].wait(0.2) and time.time() < end:
                (turn.get("tell") or (lambda t: None))(j["note"])
                if turn["stop"].is_set():
                    j["stop"].set()
                    raise Stopped()
        if j and not j["end"].is_set():
            return {"text": "녹화가 길어 뒤에서 이어 보는 중이다. 다 보면 「가르치기」 에 순서가 놓인다. 기다리지 말고 답한다.", "summary": j["note"]}
        if j and j["why"]:
            return {"ok": False, "text": j["why"], "summary": j["why"]}
        r = self.db.one("SELECT * FROM learned WHERE id=?", (i,))
        w = S.read(r["text"])[0]
        return {"text": f"{i}번으로 익혔다. 「가르치기」 에서 고치실 수 있다. 확실하지 않은 줄이 있으면 그 줄만 짧게 말씀드린다.\n{r['text']}", "summary": f"「{w['name']}」 {len(w['steps'])}줄 익힘"}

    def _last_film(self, turn) -> str:
        for r in self.db.q("SELECT files FROM messages WHERE conv_id=? ORDER BY id DESC", (turn.get("cid") or 0,)):
            for f in reversed(json.loads(r["files"] or "[]")):
                if f.get("path") and self.film(f["path"]) and os.path.isfile(f["path"]):
                    return f["path"]
        raise Say("볼 녹화가 이 대화에 없다. 파일이나 링크를 file · url 에 적는다")

    def fills(self, w, fill, start) -> dict:
        """두뇌가 적은 칸 이름을 순서의 빈칸에 맞춘다."""
        if isinstance(fill, str):
            try:
                fill = json.loads(fill)
            except ValueError:
                fill = {}
        fill = {str(k).strip("{} "): v if isinstance(v, str) else "\n".join(map(str, v)) if isinstance(v, list) else str(v) for k, v in fill.items() if v is not None} if isinstance(fill, dict) else {}
        need = S.blanks(dict(w, steps=w["steps"][start - 1:]))
        out, left = {n: fill[n] for n in need if n in fill}, {k: v for k, v in fill.items() if k not in need}
        for n in need:
            if n not in out and left:
                k = max(left, key=lambda x: S.like(x, n))
                if S.like(k, n) > 0.6 or len(left) == 1 and len([x for x in need if x not in out]) == 1:
                    out[n] = left.pop(k)
        lack = [n for n in need if n not in out]
        if lack:
            raise Say("「" + "」 「".join(lack) + "」 에 넣을 것이 비어 있다. 말씀에서 찾아 넣고, 없으면 어울리게 지어 fill 에 모두 적어 다시 부른다. 비워 둘 칸은 빈 글로 적는다")
        return out

    def do_tool(self, a, turn) -> dict:
        w = self.pick(a.get("way"), str(turn.get("text") or ""))
        start = max(1, min(len(w["steps"]), int(a.get("start") or 1)))
        run = Run(self.hand, self.desk.mind, w, self.fills(w, a.get("fill"), start), turn, lambda n: self.desk._path(n, turn))
        try:
            with self.desk._hold(turn.get("cid")):
                r = run.go(start)
        except Halt:
            raise Stopped() from None
        except Trouble as e:
            raise Say(str(e)) from None
        fs, lost = [], []
        for p in r["got"]:
            no = eyes.output(p, " ".join(run.fill.values())) if kind_of(p) in ("image", "video") else ""
            if no:
                os.remove(p)
                lost.append(no)
            else:
                fs.append(self.files.add(p))
        more = "".join(f"\n{x}" for x in [*lost, *r["notes"]]) + ("\n받은 파일: " + ", ".join(f["path"] for f in fs) if fs else "")
        out = {"files": fs, "media": [f["url"] for f in fs]}
        if r["ok"]:
            new = S.write(dict(w, steps=r["steps"]))
            now = self.db.one("SELECT text FROM learned WHERE id=?", (w["id"],))
            fixed = new != w["text"] and now and now["text"] == w["text"]      # 하는 동안 직접 고치셨으면 그대로 둔다
            if fixed:
                self.keep(w["id"], S.read(new)[0])
            return dict(out, ok=not lost, text=f"「{w['name']}」 {len(w['steps'])}줄을 다 했다." + (" 달라진 곳은 순서에 고쳐 두었다." if fixed else "") + more + f"\n지금 화면의 글:\n{r['page']}", summary=f"「{w['name']}」 다 함" + (f" · {fs[-1]['name']} 받음" if fs else ""))
        k, look = r["line"], r["look"] or {"text": ""}
        say = f"「{w['name']}」 {len(w['steps'])}줄 가운데 {k}번째 줄 「{r['what']}」 에서 멈췄다. {r['why']}{more}"
        if not r["card"]:
            say += f"\n아래 화면을 보고 그 줄만 크롬 도구로 마칠 수 있으면 마친 뒤 way_do 를 start={k + 1} 로 잇는다. 안 되면 몇 번째 줄에서 무엇이 달랐는지 그대로 말씀드린다.\n{look['text']}"
        return dict(out, ok=False, text=say, summary=flat(f"{k}번째 줄에서 멈춤 · {r['why']}", 120), files=fs + (look.get("files") or []), media=out["media"] + (look.get("media") or []), see=look.get("see"))

    def tools(self, add, obj):
        T = {"type": "string"}
        add("way_learn", "보고 익히기", "사이트에서 하는 일을 보고 익힌다. 화면 녹화 파일(file)이나 사용법 영상 링크(url), 또는 말로 적어 주신 순서(text)를 「이거 보고 익혀」 「이렇게 하는 거야」 하시면 부른다. ask = 무엇을 익힐지. 있던 순서를 고칠 때는 way 에 번호. 내용만 알려고 영상을 볼 때는 watch",
            obj(file=T, url=T, text=T, ask=T, way=T), self.learn_tool, group="follow")
        add("way_do", "따라 하기", "익혀 둔 순서대로 크롬에서 끝까지 한다(넣기 · 누르기 · 기다리기 · 파일 받기). 「수노로 이 가사 노래 만들어 받아 줘」 처럼 익힌 일을 시키시면 browser_ 도구보다 먼저 이것을 부른다. way = 이름이나 번호, fill = 빈칸마다 넣을 글 {가사: …}. start = 멈춘 뒤 이을 줄",
            obj(["way"], way=T, fill={"type": "object"}, start={"type": "number"}), self.do_tool, group="follow")

