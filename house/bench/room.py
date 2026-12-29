# -*- coding: utf-8 -*-
"""작업대 방: 고치기 · 재료함 · 미리보기와 내보내기 · 움직이는 글자 · 박자 · 컷 표를 한데 묶는다."""
from __future__ import annotations

import collections
import copy
import hashlib
import json
import os
import re
import secrets
import threading
import time

import credit
import kids
from sites import Say

from . import beat, outside, shots
from . import desk as D
from .ff import FF, Halt, _drop, kind_of
from .motion import Motion
from .render import TAG, Render

SMALL = 360      # 화면에서 보는 모션의 짧은 변


class Room:
    poll_sec = 5.0

    def __init__(self, app, methods=None):
        self.app, self.methods, self.log = app, methods, app.log
        self.dir = os.path.join(app.cfg["data_dir"], "bench")
        self.see = os.path.join(self.dir, "see")
        os.makedirs(self.see, exist_ok=True)
        self.ff = FF(app.cfg, self.see)
        self.desk = D.Desk(os.path.join(self.dir, "desk"), self.ff.probe)
        self.render = Render(app.cfg, os.path.join(self.dir, "cache"), self.ff)
        self.motion = Motion(app.cfg, os.path.join(self.dir, "motion"), self.ff)
        self.render.fine = self.fine
        self.jobs, self.line, self.cv, self.over = collections.OrderedDict(), collections.deque(), threading.Condition(), threading.Event()
        self.know, self.todo, self.klock = {}, collections.OrderedDict(), threading.Condition()
        self.where = self._load("from.json")      # 파일 → 어디서 왔나
        self.shots = shots.Shots(self)
        for f in (self._work, self._learn):
            threading.Thread(target=f, daemon=True, name="bench").start()
        self.shots.resume()

    def close(self):
        self.over.set()
        for j in list(self.jobs.values()):
            j["_stop"].set()
        for r in list(self.shots.live.values()):
            r["stop"].set()
        for c in (self.cv, self.klock):
            with c:
                c.notify_all()

    def emit(self, data):
        self.app.bus.emit("all", "bench", data)

    def _load(self, n) -> dict:
        try:
            return D.Desk._read(os.path.join(self.dir, n))
        except (OSError, ValueError):
            return {}

    # ---------------------------------------------------------------- 파일
    def file(self, ref) -> str:
        """재료함의 번호 · /media 주소 · 사진관 결과 번호 · 이 PC 의 경로 → 경로."""
        s = str((ref.get("path") or ref.get("id") or ref.get("url")) if isinstance(ref, dict) else ref or "").strip()
        f = self.app.files.get(re.sub(r"\?.*$", "", s).rsplit("/", 1)[-1])
        if f:
            return f["path"]
        if os.path.isfile(s):
            return s
        st = self.studio()
        o = st and st.results.get(s)
        if o:
            return o["path"]
        raise Say("그 파일을 찾지 못했습니다. 재료함에서 다시 고르면 됩니다")

    def studio(self):
        try:
            import studio
            return studio.of(self.app)
        except Exception:  # noqa — 사진관 없이도 작업대는 돈다
            return None

    def origin(self, path) -> dict:
        """어디서 왔나: 작업대가 적어 둔 것 → 사진관 기록 → 올린 것."""
        path = os.path.realpath(path)
        if path in self.where:
            return self.where[path]
        d, n = os.path.split(path)
        note = os.path.join(d, "기록", os.path.splitext(n)[0] + ".json")
        if os.path.isfile(note):
            try:
                o = D.Desk._read(note)
                t = {"studio": "local"}.get(o.get("tool"), o.get("tool") or "local")
                return {k: v for k, v in {"tool": t, "model": o.get("model"), "prompt": o.get("prompt"), "seed": o.get("seed"), "result": o.get("id")}.items() if v not in (None, "")}
            except (OSError, ValueError):
                pass
        up = os.path.realpath(str(self.app.cfg.get("attach_dir") or "-"))
        return {"tool": "upload"} if path.startswith(up + os.sep) and os.sep + "바깥" + os.sep not in path else {}

    def came(self, path, frm):
        with self.klock:
            self.where[os.path.realpath(path)] = frm
            D.Desk._write(os.path.join(self.dir, "from.json"), self.where)

    # ---------------------------------------------------------------- 파일을 미리 살펴 두기: 길이 · 작은 그림 · 물결 · 박자
    def facts(self, path, need=("sec", "thumb")) -> dict:
        """아는 만큼 바로 준다. 모르는 것은 뒤에서 살피고 흐름으로 알린다."""
        try:
            key = "|".join(map(str, self.render.mark(path)))
        except OSError:
            return {"gone": True}
        got = self.know.get(key)
        if got is None:
            p = os.path.join(self.see, hashlib.sha1(key.encode()).hexdigest()[:20] + ".json")
            try:
                got = D.Desk._read(p)
            except (OSError, ValueError):
                got = {}
            self.know[key] = got
        miss = [n for n in need if n not in got]
        if miss:
            with self.klock:
                self.todo[key] = (path, list(dict.fromkeys([*self.todo.get(key, ("", []))[1], *miss])))
                self.klock.notify()
        return got

    def settle(self, sec):
        """잠깐만 기다린다(적으면 첫 화면에 다 보이게)."""
        end = time.time() + sec
        with self.klock:
            while self.todo and time.time() < end:
                self.klock.wait(0.05)

    def _learn(self):
        while not self.over.is_set():
            with self.klock:
                while not self.todo and not self.over.is_set():
                    self.klock.wait()
                if self.over.is_set():
                    return
                key, (path, need) = next(iter(self.todo.items()))
            got = dict(self.know.get(key) or {})
            for n in need:
                try:
                    got[n] = getattr(self, "_k_" + n)(path, hashlib.sha1(key.encode()).hexdigest()[:20])
                except Exception:  # noqa — 못 읽는 파일은 빈칸으로
                    got[n] = {"sec": 0, "thumb": ""}.get(n, [])
            self.know[key] = got
            try:
                D.Desk._write(os.path.join(self.see, hashlib.sha1(key.encode()).hexdigest()[:20] + ".json"), got)
            except OSError:
                pass
            with self.klock:
                now = self.todo.get(key)
                left = [n for n in (now or ("", []))[1] if n not in got]
                if left:
                    self.todo[key] = (path, left)
                else:
                    self.todo.pop(key, None)
                done = not self.todo
                self.klock.notify_all()
            if done and not self.over.is_set():
                self.emit({"bin": True, "changed": True})

    def _k_sec(self, path, _h):
        return round(self.ff.probe(path)["sec"], 3)

    def _k_thumb(self, path, h):
        k = kind_of(path)
        if k == "image":
            return path
        if not self.ff.probe(path)["video"]:
            return ""
        out = os.path.join(self.see, h + ".jpg")
        self.ff.run(["-ss", f"{min(1.0, self.ff.probe(path)['sec'] / 3):.3f}", "-i", path, "-frames:v", "1", "-vf", "scale='min(480,iw)':-2", "-q:v", "4"], out)
        return out

    def _k_wave(self, path, _h):
        return beat.wave(self.ff, path)

    def _k_beats(self, path, _h):
        r = beat.find(self.ff, path)
        return r["beats"] if r.get("sure", 1) else []

    def media(self, path, name="") -> str:
        return self.app.files.add(path, name)["url"]

    # ---------------------------------------------------------------- 화면에 갈 작업
    def view(self, i, doc=None, wait=1.2) -> dict:
        d, h = copy.deepcopy(doc or self.desk.get(i)), self.desk.head(i)
        rows = [c for t in d["tracks"] for c in t["clips"] if c.get("path")]
        need = lambda c: ("sec", "wave", *(("beats",) if c.get("role") == "music" else ())) if c["kind"] == "audio" else ("sec", "thumb")      # noqa: E731
        for c in rows:
            self.facts(c["path"], need(c))
        self.settle(wait)
        for c in rows:
            k = self.facts(c["path"], need(c))
            if k.get("gone"):
                c["gone"] = True
                continue
            web, still = c["path"][:-4] + ".webm", c["path"][:-4] + ".png"
            c["url"] = self.media(web if (c.get("from") or {}).get("tool") == "motion" and os.path.isfile(web) else c["path"], c["name"])
            c["sec"] = k.get("sec") or 0
            t = still if (c.get("from") or {}).get("tool") == "motion" and os.path.isfile(still) else k.get("thumb")
            c["thumb"] = self.media(t) if t else ""
            c.update({n: k[n] for n in ("wave", "beats") if k.get(n)})
        return dict(d, undo=h["now"] > 0, redo=h["now"] < h["top"], total=round(D.total(d), 3))

    def bin(self, word="") -> list:
        """재료함: 이 PC 와 바깥에서 만든 것 · 올린 것 · 소리. 새것이 위로."""
        rows, seen, mine = [], set(), os.path.realpath(self.dir) + os.sep
        st, box = self.studio(), getattr(getattr(self.app, "desk", None), "archive", None)
        box = os.path.realpath(box.root) + os.sep if box else ""
        if st:
            for day in st.results._days()[:14]:
                rows += [{"path": o["path"], "name": o.get("prompt") or o["file"], "at": o.get("created") or 0} for o in st.results.list(day)]
        rows += [{"path": f["path"], "name": f["title"], "at": f["created_at"]} for f in self.app.db.q("SELECT * FROM files WHERE kind IN ('image','video','audio') ORDER BY rowid DESC LIMIT 400")]
        out = []
        for r in rows:
            p = os.path.realpath(r["path"])
            if p in seen or p.startswith(mine) or self.app.files.inner(p) or box and p.startswith(box) or not os.path.isfile(p):      # 중간 그림 · 섬네일 · 견본 · 보관함의 사본
                continue
            seen.add(p)
            frm, name = self.origin(p), re.sub(r"\s+", " ", str(r["name"] or os.path.basename(p)))[:80]
            words = [name, os.path.basename(p), str(frm.get("prompt") or "")]
            if any(kids.sexual_minor(w) or kids.model_text(w) for w in words) or word and word.lower() not in " ".join(words).lower():
                continue
            f = self.app.files.add(p, name)
            out.append({"id": f["id"], "path": p, "name": name, "kind": kind_of(p), "url": f["url"], "from": frm, "_at": os.path.getmtime(p)})
            if len(out) >= 200:
                break
        out.sort(key=lambda x: -x["_at"])
        for x in out:
            self.facts(x["path"], ("sec",) if x["kind"] == "audio" else ("sec", "thumb"))
        self.settle(1.2)
        for x in out:
            k = self.facts(x["path"], ("sec",) if x["kind"] == "audio" else ("sec", "thumb"))
            x.pop("_at")
            x.update(sec=k.get("sec") or 0, thumb=x["url"] if x["kind"] == "image" else self.media(k["thumb"]) if k.get("thumb") else "")
        return out

    # ---------------------------------------------------------------- 고치기
    def do(self, i, a, tell=None, stop=None) -> dict:
        """화면과 두뇌가 함께 쓰는 하나의 문. 돌려줌 {doc, clips}."""
        ops = a.get("ops") if isinstance(a.get("ops"), list) else [a]
        own = {"motion": self.o_motion, "beat": self.o_beat, "match": self.o_match}
        if any(isinstance(x, dict) and x.get("op") in own for x in ops):
            r = {"doc": self.desk.get(i), "clips": []}
            for x in ops:
                got = own[x["op"]](i, x, tell, stop) if x.get("op") in own else self.do(i, x)
                r = dict(got, clips=r["clips"] + got["clips"])
        else:
            ops = [self.known(x) for x in ops if isinstance(x, dict)]
            r = self.desk.do(i, {"ops": ops} if len(ops) != 1 else ops[0])
        self.emit({"bench": i, "changed": True})
        return r

    def known(self, x) -> dict:
        """파일 번호를 경로로, 어디서 왔는지와 이름도 함께."""
        if x.get("op") not in ("add", "replace") or not x.get("path"):
            return x
        p = self.file(x["path"])
        frm = x.get("from") if isinstance(x.get("from"), dict) else self.origin(p)
        f = self.app.files.add(p)
        return dict(x, path=p, name=x.get("name") or os.path.splitext(f["name"])[0], **({"from": frm} if frm else {}))

    # ---------------------------------------------------------------- 움직이는 글자
    def words_at(self, doc, at, sec) -> tuple:
        """그 동안 나오는 음악의 박자(장면 안의 초로)."""
        out = []
        for c in D.track(doc, "audio"):
            if c.get("role") == "music" and not c.get("mute"):
                self.facts(c["path"], ("beats",))
                self.settle(20)
                for b in self.facts(c["path"], ("beats",)).get("beats") or []:
                    t = c["at"] + (b - c["in"]) / (c.get("speed") or 1) - at
                    if 0 <= t < sec and c["in"] <= b <= c["out"]:
                        out.append(round(t, 3))
        return sorted(out)

    def o_motion(self, i, a, tell=None, stop=None) -> dict:
        """장면을 찍어 겹치기 줄에. clip 이 이미 놓인 장면이면 값만 바꿔 다시 찍는다. clip 이 컷이면 그 컷에 맞춘다."""
        doc, old, under = self.desk.get(i), None, None
        if a.get("clip"):
            k, cs, n, c = self.desk.find(doc, a["clip"], ("overlay", "video"))
            if (c.get("from") or {}).get("tool") == "motion":
                old = c
            else:
                under = (c, D.lay(doc)[n]["start"] / doc["fps"] if k == "video" else c["at"])
        was = (old or {}).get("from") or {}
        s = self.motion.scene(a.get("scene") or was.get("scene"))
        same = was.get("scene") == s["id"]
        vals = dict(was.get("values") or {} if same else {k: v for k, v in (was.get("values") or {}).items() if k in ("text", "sub", "color", "color2")}, **(a.get("values") or {}))
        sec = D.num(a.get("sec"), 0.2, 120, (was.get("sec") if old else None) or (D.length(under[0]) if under and s["kind"] != "전환" else 0) or s.get("sec") or 3)
        at = D.num(a.get("at"), 0, 36000, old["at"] if old else under[1] if under else 0)
        if s["kind"] == "전환" and not old:      # 가운데(가장 많이 덮는 때)가 컷이 바뀌는 자리에 오게
            cuts = [x["start"] / doc["fps"] for x in D.lay(doc)[1:]]
            mid = under[1] if under and under[1] else min(cuts, key=lambda c: abs(c - at), default=at)
            at = max(0, mid - sec / 2)
        p = self.motion.values(s, vals)
        for k in [k for k in p if k.startswith("image") and p[k]]:
            p[k] = self.file(p[k])
        on_beat = a["beat"] if a.get("beat") is not None else was.get("beat")
        beats = self.words_at(doc, at, sec) if on_beat else None
        frm = {k: v for k, v in {"tool": "motion", "scene": s["id"], "name": s["name"], "values": {k: v for k, v in p.items() if k in {**vals, **s.get("p", {})}}, "sec": sec, "beat": bool(on_beat) or None, "beats": beats, "words": a.get("words") or was.get("words")}.items() if v is not None}
        path = self.look(s, frm, doc, tell, stop)
        name = str(p.get("text") or s["name"]).replace("\n", " ")[:60]
        if old:
            r = self.desk.do(i, {"ops": [{"op": "replace", "clip": old["id"], "path": path, "from": frm, "name": name, "out": sec}, {"op": "move", "clip": old["id"], "at": at}]})
        else:
            ops = [{"op": "add", "path": path, "track": "overlay", "at": round(at, 3), "full": True, "name": name, "from": frm}]
            r = self.desk.do(i, ops[0])
            if a.get("behind"):
                try:
                    r = self.behind(i, r["clips"][0], stop)
                except Say as e:      # 오려 내는 모델이 없으면 글자는 앞에 둔 채로
                    return {"doc": r["doc"], "clips": r["clips"][:1], "say": str(e)}
        return {"doc": r["doc"], "clips": r["clips"][:1]}

    def look(self, s, frm, doc, tell=None, stop=None) -> str:
        """화면에서 볼 작은 판(투명 mov + 브라우저가 트는 webm + 가운데 장면)."""
        W, H = doc["size"]
        fps = 30 if doc["fps"] % 30 == 0 else 24 if doc["fps"] % 24 == 0 else doc["fps"]
        fps = fps / 2 if frm["sec"] > 4 and fps == 30 else fps
        code = hashlib.sha1(json.dumps([s.get("code") or s["id"], frm["scene"], frm["values"], frm["sec"], frm.get("beats"), frm.get("words"), [W, H], fps], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
        out = os.path.join(self.motion.dir, f"m_{code}.mov")
        if not (os.path.isfile(out) and os.path.isfile(out[:-4] + ".webm")):
            r = self.motion.make(s["id"], frm["values"], frm["sec"], (W, H), int(fps), frm.get("words"), frm.get("beats"), small=True, out=out, tell=tell, stop=stop, poster=out[:-4] + ".png")
            self.ff.run(["-i", out, "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-crf", "32", "-b:v", "0", "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1", *TAG, "-an"], out[:-4] + ".webm", stop=stop)
            if r["notes"]:
                self.log("motion_note", scene=s["id"], n=len(r["notes"]))
        return out

    def fine(self, c, W, H, fps, stop) -> str:
        """내보낼 크기로 또렷하게 다시 찍은 모션. 한 번 찍은 것은 간직한다."""
        frm = c.get("from") or {}
        if frm.get("tool") != "motion" or min(W, H) <= SMALL:
            return c["path"]
        try:
            s = self.motion.scene(frm.get("scene"))
        except Say:
            return c["path"]
        if frm.get("scene") != s["id"]:
            return c["path"]
        code = s.get("code") or os.stat(os.path.join(os.path.dirname(os.path.abspath(__file__)), "motion", "scenes", s["id"] + ".js")).st_mtime_ns
        p, have = self.render._file("mo", ".mov", code, frm.get("scene"), frm.get("values"), frm.get("sec"), W, H, fps, frm.get("beats"), frm.get("words"))
        if not have:
            self.motion.make(s["id"], frm.get("values"), frm.get("sec"), (W, H), fps, frm.get("words"), frm.get("beats"), out=p, stop=stop)
        return p

    def behind(self, i, clip, stop=None) -> dict:
        """글자를 사람 뒤로: 밑에 깔린 컷에서 사람만 오려 글자 위에 한 겹 더 놓는다."""
        doc = self.desk.get(i)
        c, fps, ops = self.desk.find(doc, clip, "overlay")[3], doc["fps"], []
        t0, t1 = c["at"], c["at"] + D.length(c)
        for x in D.lay(doc):
            v, s, e = x["clip"], x["start"] / fps, (x["start"] + x["n"]) / fps
            a, b = max(s, t0), min(e, t1)
            if b - a < 0.1 or v["kind"] != "video":
                continue
            q = self.ff.probe(v["path"])
            k = min(1, max(doc["size"]) / max(q["w"], q["h"]))
            size, sp = (round(q["w"] * k / 2) * 2, round(q["h"] * k / 2) * 2), v.get("speed") or 1
            at, sec = v["in"] + (a - s) * sp, (b - a) * sp
            out, have = self.render._file("mo", ".mov", "person", self.render.mark(v["path"]), at, sec, size, fps, self.motion.cutter()[1])
            keep = os.path.join(self.motion.dir, "p_" + os.path.basename(out)[3:])
            if not os.path.isfile(keep):
                self.motion.person(v["path"], at, sec, size, fps, keep, stop)
            ops += [{"op": "add", "path": keep, "track": "overlay", "at": a, "full": True, "name": "사람", "from": {"tool": "motion", "scene": "_person", "over": clip}}]
            ops += [{"op": "speed", "clip": "last", "speed": sp}] if sp != 1 else []
        if not ops:
            raise Say("그 자리에 깔린 영상 컷이 있으면 글자가 사람 뒤로 들어갑니다")
        r = self.desk.do(i, {"ops": ops})
        return {"doc": r["doc"], "clips": [clip]}

    def tried(self, s, wait=False) -> str:
        """장면 고르는 칸의 작은 미리보기 영상."""
        out = os.path.join(self.motion.dir, f"try_{s['id']}_{hashlib.sha1(json.dumps([s.get('code'), s.get('p')], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8]}.mp4")
        ready = os.path.join(os.path.dirname(os.path.abspath(__file__)), "motion", "previews", s["id"] + ".mp4")
        if not s.get("mine") and os.path.isfile(ready):
            return ready
        if not os.path.isfile(out):
            if not wait:
                return ""
            r = self.motion.make(s["id"], None, None, (360, 360), 24, small=True, out=out[:-4] + ".mov")
            back = "0x15171C"
            self.ff.run(["-f", "lavfi", "-i", f"color=c={back}:s={r['size'][0]}x{r['size'][1]}:r=24", "-i", r["path"], "-filter_complex", "[0:v]format=gbrp[b];[1:v]scale=in_color_matrix=bt709:in_range=tv,format=gbrap[m];[b][m]overlay=shortest=1:format=gbrp,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "medium", "-crf", "27", *TAG, "-movflags", "+faststart"], out)
            _drop(r["path"])
        return out

    def scenes(self) -> dict:
        out = []
        for s in self.motion.scenes().values():
            p = self.tried(s)
            out.append({"id": s["id"], "name": s["name"], "kind": s["kind"], "say": s.get("say") or "", "len": s["sec"], "preview": self.media(p, s["name"]) if p else "", "live": not s["mine"], "play": f"/api/bench/motion/{s['id']}/play", "fields": self.motion.fields(s)})
        return {"scenes": out}

    def save_scene(self, a) -> dict:
        s = self.motion.save(a)
        try:
            self.tried(dict(s, mine=True), wait=True)      # 한 번 찍어 보아야 쓸 수 있는 장면이다
        except Exception:
            _drop(os.path.join(self.motion.my, s["id"] + ".json"))
            raise
        return s

    # ---------------------------------------------------------------- 박자와 입
    def o_beat(self, i, a, *_x) -> dict:
        """컷 바뀌는 자리와 글을 음악의 박자에 붙인다. what: cuts · text · all. every: 몇 박마다(적으면 컷 길이를 그만큼으로)."""
        doc = self.desk.get(i)
        music = next((c for c in D.track(doc, "audio") if a.get("music") in (None, "", c["id"]) and (c.get("role") == "music" or a.get("music"))), None)
        if not music:
            raise Say("음악을 소리 줄에 놓으면 박자에 맞춰집니다")
        r, sp = beat.find(self.ff, music["path"]), music.get("speed") or 1
        beats = [music["at"] + (b - music["in"]) / sp for b in r["beats"] if music["in"] <= b <= music["out"]]
        strong = {round(music["at"] + (b - music["in"]) / sp, 3) for b in r["strong"]}
        if len(beats) < 4:
            raise Say("이 음악에서는 박자가 또렷이 잡히지 않습니다. 다른 음악을 놓거나 자리를 손으로 옮기면 됩니다")
        what, every, ops, moved = a.get("what") or "all", int(D.num(a.get("every"), 0, 64, 0)), [], 0
        if what in ("cuts", "all"):
            n = len(D.track(doc, "video"))
            for k in range(n):
                x = D.lay(doc)[k]
                c, s, e = x["clip"], x["start"] / doc["fps"], (x["start"] + x["n"]) / doc["fps"]
                nx = D.lay(doc)[k + 1]["over"] / doc["fps"] / 2 if k + 1 < n else 0      # 전환이 있으면 그 한가운데가 박자에
                if k + 1 == n and not a.get("last"):
                    break
                top = (self.ff.probe(c["path"])["sec"] if c["kind"] != "image" else 600.0) - c["in"]
                can = [b for b in beats if s + 0.4 <= b <= s + top / c["speed"] - nx]
                if not can:
                    continue
                if every:
                    b0 = min(range(len(beats)), key=lambda q: abs(beats[q] - s))
                    to = min(can, key=lambda b: abs(b - beats[min(len(beats) - 1, b0 + every)]))
                else:
                    to = min(can, key=lambda b: abs(b - (e - nx)) - (0.12 if round(b, 3) in strong else 0))
                c["out"] = round(c["in"] + (to + nx - s) * c["speed"], 4)
                ops.append({"op": "trim", "clip": c["id"], "in": c["in"], "out": c["out"]})
                moved += 1
        if what in ("text", "all"):
            for k in ("text", "overlay"):
                for c in D.track(doc, k):
                    b = min(beats, key=lambda b: abs(b - c["at"]))
                    if 0.001 < abs(b - c["at"]) <= 0.35:
                        ops.append({"op": "move", "clip": c["id"], "at": round(b, 3)})
                        moved += 1
        got = self.desk.do(i, {"ops": ops}) if ops else {"doc": doc, "clips": []}
        return {"doc": got["doc"], "clips": [], "say": f"{r['bpm']:.0f} BPM, {moved}군데를 박자에 붙였다"}

    def o_match(self, i, a, *_x) -> dict:
        """노래 부르는 컷을 원곡에 맞춰, 소리가 맞는 구간만 제자리에 놓는다."""
        doc = self.desk.get(i)
        c = self.desk.find(doc, a.get("clip"), ("video", "overlay"))[3]
        song = next((s for s in D.track(doc, "audio") if a.get("song") in (None, "", s["id"]) and (s.get("role") == "music" or a.get("song"))), None)
        if not song or not c.get("sound"):
            raise Say("노래를 소리 줄에 놓고, 소리가 든 컷을 고르면 입이 맞는 구간을 찾습니다")
        m = beat.match(self.ff, c["path"], song["path"])
        if m["sure"] < 0.45 or not m["ranges"]:
            raise Say("이 컷의 소리가 노래와 이어지는 곳을 찾지 못했습니다. 같은 곡으로 만든 컷인지 보면 됩니다")
        r = self.desk.do(i, {"op": "sync", "clip": c["id"], "ranges": m["ranges"], "song_at": song["at"] + m["at"] - song["in"]})
        return {"doc": r["doc"], "clips": r["clips"], "say": f"노래 {m['at']:.2f}초 자리에 {len(m['ranges'])}구간(맞는 정도 {m['sure']:.2f}). 화면에서 입을 한 번 보면 된다"}

    # ---------------------------------------------------------------- 일(미리보기 · 내보내기 · 다시 만들기)
    @staticmethod
    def pub(j) -> dict:
        return {k: v for k, v in j.items() if k[0] != "_"}

    def job(self, i, kind, **more) -> dict:
        j = {"id": secrets.token_hex(5), "bench": i, "kind": kind, "state": "queue", "progress": 0, "_stop": threading.Event(), "_at": 0, **more}
        with self.cv:
            self.jobs[j["id"]] = j
            while len(self.jobs) > 60:
                self.jobs.popitem(last=False)
        return j

    def told(self, j, **kv):
        now = time.time()
        quiet = set(kv) <= {"progress", "say"} and now - j["_at"] < 0.25
        j.update(kv)
        if not quiet:
            j["_at"] = now
            self.emit({"bench": j["bench"], "job": self.pub(j)})

    def film(self, i, kind, preset="", codec="") -> dict:
        self.desk.get(i)
        j = self.job(i, kind, _preset=preset, _codec=codec)
        with self.cv:
            self.line.append(j["id"])
            self.cv.notify_all()
        self.told(j, state="queue")
        return j

    def stop(self, k) -> bool:
        j = self.jobs.get(str(k))
        if not j or j["state"] in ("done", "fail", "stop"):
            return False
        j["_stop"].set()
        if j["state"] == "queue":
            self.told(j, state="stop")
        return True

    def _work(self):
        """섞어 굽는 일은 하나씩(그래픽과 디스크를 나눠 쓰지 않게)."""
        while not self.over.is_set():
            with self.cv:
                while not self.line and not self.over.is_set():
                    self.cv.wait()
                if self.over.is_set():
                    return
                j = self.jobs.get(self.line.popleft())
            if not j or j["_stop"].is_set():
                continue
            t0 = time.time()
            try:
                self.told(j, state="run")
                doc, small = self.desk.get(j["bench"]), j["kind"] == "preview"
                size = D.size_of(j["_preset"], doc["size"]) if j["_preset"] else None
                out = os.path.join(self.dir, "seen", f"{j['id']}.mp4") if small else self.shelf(doc["name"])
                os.makedirs(os.path.dirname(out), exist_ok=True)
                r = self.render.go(doc, out, size=size, small=small, codec="hevc" if j["_codec"] == "hevc" else "h264", tell=lambda p, s: self.told(j, progress=round(p, 3), say=s), stop=j["_stop"])
                name = re.sub(r'[\\/:*?"<>|]+', " ", doc["name"]).strip() + ".mp4"
                if small:
                    for n in sorted(os.scandir(os.path.dirname(out)), key=lambda e: -e.stat().st_mtime)[4:]:
                        _drop(n.path)
                else:
                    self.record(doc, r, out, time.time() - t0)
                self.told(j, state="done", progress=1, url=self.media(out, name), name=name, size=os.path.getsize(out), sec=r["sec"], wh=r["size"], path=out)
                if not small:
                    self.emit({"bin": True})
            except Halt:
                self.told(j, state="stop")
            except Exception as e:  # noqa
                self.log("bench_fail", kind=j["kind"], err=type(e).__name__)
                self.told(j, state="fail", why={"text": str(e)[:300] if isinstance(e, Say) else f"만들다가 멈췄습니다({type(e).__name__}). 다시 누르면 다 된 조각부터 이어집니다"})

    def shelf(self, name) -> str:
        """완성본 자리: 사진관과 같은 결과물/날짜 폴더."""
        st = self.studio()
        root = st.kit.out if st else os.path.join(os.path.dirname(os.path.normpath(self.app.cfg["tools"]["videos_dir"])), "결과물")
        return os.path.join(root, time.strftime("%Y-%m-%d"), time.strftime("%H%M%S") + "_" + (re.sub(r"[^\w가-힣]+", "-", name).strip("-")[:40] or "작업") + "_" + secrets.token_hex(4) + ".mp4")

    def record(self, doc, r, out, took):
        h = hashlib.sha256()
        with open(out, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        d, n = os.path.split(out)
        stem, day = os.path.splitext(n)[0], os.path.basename(d)
        o = {"v": 1, "id": day.replace("-", "") + "-" + stem[-8:], "file": n, "day": day, "created": int(time.time()), "mark": h.hexdigest(), "bytes": os.path.getsize(out), "kind": "video", "tool": "bench", "model": "작업대", "prompt": doc["name"], "width": r["size"][0], "height": r["size"][1], "seconds": r["sec"], "fps": doc["fps"], "elapsed": round(took, 1), "bench": doc}
        os.makedirs(os.path.join(d, "기록"), exist_ok=True)
        D.Desk._write(os.path.join(d, "기록", stem + ".json"), o)
        self.came(out, {"tool": "local", "model": "작업대", "prompt": doc["name"]})

    # ---------------------------------------------------------------- 컷 표가 쓰는 것
    def connected(self, g) -> bool:
        c = self.app.connected()
        v = c.get(g) if isinstance(c, dict) else next((x for x in c if x.get("id") == g), None)
        return bool(self.app.box.on(g) and (v.get("on") if isinstance(v, dict) else v))

    def think(self, text) -> str:
        """화면에서 시작한 컷 표를 지금 두뇌에게. 늘 쓰는 앞글을 그대로 두어 대화가 느려지지 않는다."""
        br = self.app.brain
        tools = self.app.box.pack(self.app.box.specs())[0]
        r = br._stream(self.app.slots.now()["brain"] if "brain" in self.app.slots.now() else self.app.cfg["model"], [{"role": "system", "content": self.app.system()}, {"role": "user", "content": text}], tools, threading.Event(), lambda *_: None, 6000)
        for c in r.get("calls") or []:      # 두뇌가 도구로 답했으면 그 속의 표를 쓴다
            f = c.get("function") or c
            if isinstance(f.get("arguments"), dict) and f["arguments"].get("shots"):
                return json.dumps(f["arguments"], ensure_ascii=False)
        return r.get("text") or ""

    def estimate(self, q) -> str:
        srv = self.app.box.servers[q["service"]]
        if q["service"] == "topview":
            try:
                k = {k: v for k, v in q["args"]["req"].items() if k in ("taskType", "model", "resolution", "duration", "aspectRatio", "sound")}
                r = srv.call("topview_estimate_task_credits", {"req": k})
                n = None if r.get("isError") else credit._number(outside.data(r), ("estimatedCredits", "totalCredits", "credits", "credit", "cost", "total"))
                return f"약 {n:,.1f} 크레딧" if n else "모름"
            except Exception:  # noqa
                return "모름"
        return credit.estimate(self.app.cfg, srv, q["service"], q["tool"], q["args"])

    def ask_card(self, cid, service, what, est, stop, on_card) -> bool:
        """승인 카드 한 장. 대화에서 시작했으면 대화에, 화면에서 시작했으면 작업대에도 같은 카드가 보인다."""
        cards = copy.copy(self.app.cards)

        def emit(c, name, data):
            self.app.cards.emit(c, name, data)
            on_card(data.get("card"))
        cards.emit = emit
        ok = cards.ask(cid, service, what, est, stop)
        on_card(None)
        return ok

    def local(self, s, turn, tell) -> list:
        """이 PC 로 컷 하나. 사진관이 있으면 사진관(첫 그림 → 영상)으로."""
        if s["kind"] in ("voice", "sfx", "music"):
            raise Say("말소리와 소리는 일레븐랩스를 이으면 만들어집니다")
        st = self.studio()
        if not st:
            sp = self.app.box.specs()["comfy_image" if s["kind"] == "image" else "comfy_video"]
            a = {"prompt": s["prompt"]} | ({} if s["kind"] == "image" else {"seconds": s["sec"]})
            r = self.app.hands.run(sp, a, turn, tell)
            if not r["ok"]:
                raise Say(r["text"][:300])
            return [f for f in r.get("files") or [] if f.get("path")]
        req = {"prompt": s["prompt"], "shot": {"ratio": s.get("ratio")}, **({"negative": s["negative"]} if s.get("negative") else {}), **({"model": s["model"]} if s.get("model") else {}), **({"seed": s["seed"]} if s.get("seed") else {})}
        refs = [os.path.basename(self.media(p)) for p in s.get("refs") or []]
        if s["kind"] == "image":
            j = st.make(dict(req, refs=[{"id": r, "role": "face" if n == 0 else "mood"} for n, r in enumerate(refs)]))
        else:
            j = st.video(dict(req, cuts=[{"prompt": s["prompt"], "seconds": s["sec"], "sound": "voice" if s.get("line") else "room" if s.get("sound") else "none"}], **({"image": {"id": refs[0]}} if refs else {})))
        while True:
            v = st.jobs.view(st.jobs.get(j["id"]))
            if v["state"] in ("done", "fail", "stop"):
                break
            tell(f"{v.get('stage_label') or v.get('stage') or '차례 기다림'} {v.get('step') or 0}/{v.get('steps') or 0}")
            if turn["stop"].wait(0.4):
                st.jobs.stop(j["id"])
                raise Halt()
        if v["state"] != "done":
            w = v.get("why") or {}
            raise Say(f"{w.get('text') or '이 PC 에서 만들다가 멈췄습니다'}. {w['fix'] if isinstance(w.get('fix'), str) else ''}".strip())
        want = "image" if s["kind"] == "image" else "video"
        rs = [o for o in (st.results.get(x["id"] if isinstance(x, dict) else x) for x in v["results"]) if o]
        rs = [o for o in rs if o["kind"] == want] or rs
        if not rs:
            raise Say("만든 결과를 찾지 못했습니다. 결과물 폴더를 보면 됩니다")
        o = next((x for x in rs if not x.get("cut")), rs[0])
        s["seed"] = o.get("seed")
        return [dict(self.app.files.add(o["path"], o["file"]), path=o["path"])]

    def redo(self, i, clips, tool="", prompt="", cid=0, model="", refs=None) -> dict:
        """고른 컷만 다시. 화면의 일(job) 하나로 보인다."""
        if not clips:
            raise Say("다시 만들 컷을 고르면 됩니다")
        t = self.shots.redo(i, [str(c) for c in clips], tool, str(prompt or ""), model, cid, refs=refs)
        return self.run_table(t, "remake")

    def run_table(self, t, kind="shots", only=()) -> dict:
        j, n = self.job(t["bench"], kind, table=t["id"], name=t["name"]), len(only or t["shots"])

        def card(c):
            if c:
                lines = [{"service": outside.NAME[g], "what": "컷", "count": len(ss), "estimate": " + ".join(dict.fromkeys(s.get("credit") or "모름" for s in ss))} for g in dict.fromkeys(s["tool"] for s in t["shots"] if s["state"] == "card") for ss in [[s for s in t["shots"] if s["tool"] == g and s["state"] == "card"]]]
                self.told(j, state="wait", credit=dict(c, lines=lines))
            else:
                j.pop("credit", None)
                self.told(j, state="run")

        def tell(t_, s, p):
            done = sum(x["state"] == "done" for x in t_["shots"])
            self.told(j, progress=round(min(0.97, (done + 0.4) / n), 3), say=f"{s['n']}번 컷 · {p}"[:120])
        self.told(j, state="run")
        run = self.shots.start(t, only, j["_stop"], tell, card)

        def end():
            run["done"].wait()
            bad = [s for s in t["shots"] if s["state"] in ("fail", "no") and (not only or s["n"] in only)]
            good = [s for s in t["shots"] if s["state"] == "done"]
            if j["_stop"].is_set():
                self.told(j, state="stop")
            elif bad and not good:
                self.told(j, state="stop" if all(s["state"] == "no" for s in bad) else "fail", why={"text": bad[0].get("why") or "만들다가 멈췄습니다"})
            else:
                self.told(j, state="done", progress=1, **({"say": " / ".join(f"{s['n']}번: {s.get('why')}" for s in bad)[:400]} if bad else {}))
        threading.Thread(target=end, daemon=True).start()
        return j


class Outside:
    """사진관이 바깥 도구로 컷을 만들 때 쓰는 자리(studio.outside). 카드는 사진관이 이미 띄웠으므로 그 한 번만 쓴다."""

    def __init__(self, room):
        self.r = room

    def tools(self) -> list:
        return [{"id": g, "label": outside.NAME[g]} for g in ("kling", "topview", "dropshot") if self.r.connected(g)]

    def _plan(self, c) -> dict:
        s = {"tool": c["tool"], "kind": "video", "prompt": c["prompt"], "sec": float(c.get("seconds") or 5), "ratio": c.get("ratio") or "9:16", "res": "720p" if c.get("quality") != "master" else "1080p", "sound": c.get("sound") not in ("", "none", None), "refs": [c["image"]] if c.get("image") else []}
        if self.r.methods:
            v = self.r.methods.fields(c["prompt"]).get("video") or {}
            s["likes"], s["res"] = v.get("models") or [], str(v.get("res") or s["res"])
        D.guard(c["prompt"])
        return self.r.shots.out.plan(s)

    def price(self, cuts) -> list:
        by = {}
        for c in cuts:
            by.setdefault(c["tool"], []).append(self.r.estimate(self._plan(dict(c, image=""))))
        out = []
        for g, es in by.items():
            n = [float(m.group(0).replace(",", "")) for m in (re.search(r"\d[\d,.]*", e) for e in es) if m]
            out.append({"service": outside.NAME[g], "what": "영상", "count": len(es), "estimate": round(sum(n)) if len(n) == len(es) else None})
        return out

    def make(self, cut, stop, tell) -> dict:
        q = self._plan(cut)
        run, s = {"stop": stop, "t": {"cid": 0}}, {"kind": "video", "service": q["service"], "poll": q.get("poll") or {}}
        r = self.r.shots._call(run, q["service"], q["tool"], q["args"], tell, True)
        if not r["ok"]:
            raise Say(r["text"][:300])
        fs = [f for f in r.get("files") or [] if f.get("path") and f["kind"] == "video"]
        if not fs:
            s["ticket"] = self.r.shots.out.ticket(r["text"])
            fs = self.r.shots._fetch(run, s, tell) if s["ticket"] else []
        if not fs:
            raise Say("결과를 받지 못했습니다. 그 서비스 화면에서 확인하면 됩니다")
        return {"path": fs[0]["path"], "service": outside.NAME[q["service"]], "model": q["model"]}



