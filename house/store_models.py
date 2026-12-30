# -*- coding: utf-8 -*-
"""창고 — 받는 중 목록(이어받기 · 지문 확인 · 껐다 켜도 이어짐)과 가진 모델(알맞은 자리에 놓기 · 이름표 · 빼기 · 되돌리기). 끼우고 실제로 그려 보는 것은 fit.py.

받기는 두뇌 답과 따로 돈다. 내려받기 본체는 mcp/model_fetch.py 를 그대로 쓴다.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import threading
import time
import urllib.parse
import zipfile

import draw
import fit
import flows
import heads
import kids
import store
from sites import GB, KIND_OF_DIR, Blocked, Say, Sites, _Ctx, _Fetch, find, li, mark, mf


class Store(Sites, fit.Fit):
    Say = Say

    def __init__(self, *a):
        super().__init__(*a)
        self.runner = draw.Runner(self.cfg, self.log)
        self.wake = threading.Event()      # 손이 필요한 받기를 바로 다시 보게(열쇠를 넣었을 때)

    # ---------------------------------------------------------------- 받는 중 목록
    def _spec(self, i, **kv) -> dict:
        with self.lock:
            s = json.loads(self.db.one("SELECT spec FROM jobs WHERE id=?", (i,))["spec"])
            if kv:
                s.update(kv)
                self.db.x("UPDATE jobs SET spec=? WHERE id=?", (json.dumps(s, ensure_ascii=False), i))
            return s

    def job(self, i) -> dict | None:
        r = self.db.one("SELECT * FROM jobs WHERE id=?", (i,))
        if not r:
            return None
        s, lv = json.loads(r["spec"]), self.live.get(i) or {}
        need = s.get("need") if r["state"] == "need" else None
        return {"id": i, "name": s["name"], "kind": s["kind"], "got": lv.get("got", s.get("got", 0)), "total": lv.get("total") or s.get("size") or 0, "speed": lv.get("speed") or 0, "left": lv.get("left"), "state": "pause" if need else r["state"],
                "note": (need or {}).get("do") or lv.get("note") or s.get("note") or "", "error": s.get("error") or "", "need": need, "use": bool(s.get("use")), "shelf_id": s.get("shelf_id") or "", "ref": (s.get("extra") or {}).get("ref") or ""}

    def jobs(self) -> list:
        return [self.job(r["id"]) for r in self.db.q("SELECT id FROM jobs WHERE state NOT IN ('cancel') ORDER BY (state IN ('done')), id DESC LIMIT 60")]

    def _state(self, i, state, **kv):
        self._spec(i, **kv)
        self.db.x("UPDATE jobs SET state=? WHERE id=?", (state, i))
        self.emit("job", {"job": self.job(i)})

    def _new_job(self, spec) -> int:
        i = self.db.x("INSERT INTO jobs(state,spec,created_at) VALUES('wait',?,?)", (json.dumps(spec, ensure_ascii=False), store.now()))
        self._start(i)
        return i

    def get(self, site="", ref="", file="", use=False, kind="") -> dict:
        """받기를 시작하고 바로 돌아온다. 사람 손이 필요하면 need 에 할 일 하나가 담기고, 마치시면 저절로 이어 받는다."""
        spec = self.plan(site, ref, file, kind)
        spec["use"] = use if isinstance(use, str) else bool(use)
        first = lambda s: s.get("model") or [f["url"] for f in s.get("files") or []][:1]      # noqa: E731
        for r in self.db.q("SELECT * FROM jobs WHERE state NOT IN ('done','cancel')"):      # 이미 받는 중인 것이면 그것
            old = json.loads(r["spec"])
            if first(old) and first(old) == first(spec):
                if spec["use"] and not old.get("use"):
                    self._spec(r["id"], use=spec["use"])
                if r["state"] in ("pause", "fail"):
                    self.do(r["id"], "resume")
                return {"ok": True, "job": self.job(r["id"])}
        need = self.gate(spec)      # 받기 전에 먼저: 동의 · 열쇠 · 디스크 · 파일 머리
        self.log("store_get", site=spec["site"], kind=spec["kind"], need=(need or {}).get("what") or "")
        if need:
            i = self.db.x("INSERT INTO jobs(state,spec,created_at) VALUES('need',?,?)", (json.dumps(dict(spec, need=need), ensure_ascii=False), store.now()))
            self.emit("job", {"job": self.job(i)})
            self._watch_needs()
        else:
            i = self._new_job(spec)
        return {"ok": True, "job": self.job(i), "need": need}

    def _watch_needs(self):
        with self.lock:
            if getattr(self, "watcher", None) and self.watcher.is_alive():
                self.wake.set()
                return
            self.watcher = threading.Thread(target=self._needs, daemon=True)
            self.watcher.start()

    def _needs(self):
        """손이 필요한 받기를 20초마다 다시 보고, 풀렸으면 스스로 받기 시작한다."""
        while not self.closing:
            self.wake.wait(float(self.cfg["store"].get("need_sec") or 20))
            self.wake.clear()
            rows = self.db.q("SELECT id FROM jobs WHERE state='need'")
            if not rows or self.closing:
                return
            for r in rows:
                s = self._spec(r["id"])
                try:
                    need = self.gate(s)
                except Say as e:
                    self._state(r["id"], "fail", error=str(e))
                    continue
                if need == s.get("need"):
                    continue
                self._spec(r["id"], need=need, files=s.get("files") or [], kind=s["kind"], family=s.get("family") or "")
                if self.db.one("SELECT state FROM jobs WHERE id=?", (r["id"],))["state"] != "need":
                    continue
                if need:
                    self.emit("job", {"job": self.job(r["id"])})
                else:
                    self._start(r["id"])

    def resume_all(self):
        """껐다 켰을 때 받던 것들을 잇는다."""
        for r in self.db.q("SELECT id FROM jobs WHERE state IN ('wait','run')"):
            self._start(r["id"])
        if self.db.one("SELECT id FROM jobs WHERE state='need'"):
            self._watch_needs()

    def do(self, i, what) -> bool:
        r = self.db.one("SELECT * FROM jobs WHERE id=?", (i,))
        if not r or what not in ("pause", "resume", "cancel"):
            return False
        lv = self.live.get(i)
        if what == "resume":
            for _ in range(100):      # 방금 멈춘 것이면 하던 것이 다 멈출 때까지 잠깐
                if i not in self.live:
                    break
                time.sleep(0.05)
            if r["state"] == "need":
                self._watch_needs()
                self.wake.set()
            elif r["state"] in ("pause", "fail"):
                self._start(i)
            return True
        if r["state"] == "done":
            return False
        if r["state"] == "need" and what == "pause":
            return True
        if lv:
            lv["ctx"].pause = what == "pause"
            lv["ctx"].cancelled.set()
            if what == "cancel":
                self.db.x("UPDATE jobs SET state='cancel' WHERE id=?", (i,))
        elif what == "cancel":
            for f in self._spec(i).get("files") or []:
                for tail in (".part", ".part.json", ".alt.part", ".alt.part.json"):
                    try:
                        os.remove(self._target(f) + tail)
                    except OSError:
                        pass
        self._state(i, what)
        return True

    def _start(self, i):
        with self.lock:
            if i in self.live:
                return
            s = self._spec(i, error="")
            lv = self.live[i] = {"got": s.get("got", 0), "total": s.get("size") or 0, "speed": 0, "left": None, "note": "", "t": 0.0}
            lv["ctx"] = _Ctx(lambda n, t, m, sp, eta: self._tell(i, n, t, m, sp, eta))
        self._state(i, "wait")
        threading.Thread(target=self._run, args=(i,), daemon=True, name=f"store-{i}").start()

    def _tell(self, i, n, total, note, speed, eta):
        lv = self.live.get(i)
        if not lv:
            return
        off = lv.get("off", 0)
        lv.update(got=off + int(n or 0), note=note if note and "받는 중" not in note else "", speed=speed or 0, left=eta)
        if lv.get("sum"):
            lv["total"] = max(lv["sum"], lv["got"])
            if speed:
                lv["left"] = int((lv["total"] - lv["got"]) / max(1, speed))
        elif total:
            lv["total"] = off + int(total)
        if time.time() - lv["t"] > 0.5:
            lv["t"] = time.time()
            self.emit("job", {"job": self.job(i)})

    def _run(self, i):
        lv = self.live[i]
        ctx = lv["ctx"]
        try:
            while not self.gate_.acquire(timeout=0.2):
                if ctx.cancelled.is_set():
                    raise mf.FetchStop("paused" if ctx.pause else "cancelled")
            try:
                if ctx.cancelled.is_set():
                    raise mf.FetchStop("paused" if ctx.pause else "cancelled")
                self._state(i, "run")
                s = self._spec(i)
                item = s["item"] if s["way"] == "fit" else self._pull(i, s, ctx) if s["way"] == "pull" else self._files(i, s, ctx)
                s, note = self._spec(i), self._spec(i).get("note") or ""
                if s.get("use") and item:
                    lv["note"] = "끼우는 중"
                    self.emit("job", {"job": self.job(i)})
                    note = self.fit(i, item, s.get("slot") or (s["use"] if isinstance(s["use"], str) else ""), ctx)
                    if ctx.cancelled.is_set():
                        raise mf.FetchStop("paused" if ctx.pause else "cancelled")
                    after = s.get("after") or {}
                    if after.get("lora"):
                        y = next(z for z in self.shelf() if z["id"] == after["lora"])
                        note += " · " + self.slots.use(y, "loras", after.get("strength"))[1]
            finally:
                self.gate_.release()
            size = lv["total"] or lv["got"]
            self.live.pop(i, None)
            self._state(i, "done", got=size, size=size, note=note, shelf_id=item or "")
            self.emit("shelf", {})
            self.log("store_done", id=i, kind=s["kind"])
        except (mf.FetchStop, Say) as e:
            code = getattr(e, "code", "say")
            got = lv["got"]
            self.live.pop(i, None)
            if self.closing:
                return
            if code in ("key", "gated", "disk") and self._ask_hand(i, got):      # 받다가 손이 필요해졌으면 할 일 하나를 보이고, 풀리면 저절로 잇는다
                return
            if code == "cancelled" and not ctx.pause:
                self._state(i, "cancel")
            elif code in ("paused", "cancelled"):
                self._state(i, "pause", got=got)
            else:
                self._state(i, "fail", got=got, error=self.mask(str(getattr(e, "msg", "") or e)).replace("다시 부르시면", "「이어받기」 를 누르시면").replace("덮지 않았습니다", "앞 것을 그대로 두었습니다").replace("쓰지 않았습니다", "비켜 두었습니다"))
                self.log("store_fail", id=i, why=code)
        except Exception as e:  # noqa
            self.live.pop(i, None)
            self._state(i, "fail", got=lv["got"], error="받다가 멈췄습니다(" + type(e).__name__ + "). 「이어받기」 를 누르시면 이어 받습니다")
            self.log("store_fail", id=i, why=type(e).__name__)

    # ---------------------------------------------------------------- 받기: 파일
    def _target(self, f) -> str:
        d = os.path.join(self.models, f["folder"]) if f.get("folder") else os.path.join(self.cfg["data_dir"], "downloads")
        return os.path.join(d, f["name"])

    def _files(self, i, s, ctx, parts=False) -> str:
        lv = self.live[i]
        first, k = "", s.get("at", 0)
        while True:
            s = dict(self._spec(i), _id=i)
            fs = s["files"]
            lv["sum"] = sum(f["size"] or 0 for f in fs) if all(f["size"] for f in fs) else 0
            if k >= len(fs):
                break
            f = fs[k]
            lv["off"] = sum(x["size"] or 0 for x in fs[:k])
            if not re.fullmatch(r"[^\\/:*?\"<>|\x00-\x1f]{1,200}", f["name"]) or f["name"].startswith("."):
                raise Say("파일 이름을 읽다가 멈췄습니다. 파일 목록에서 다른 것을 고르면 됩니다")
            p = self._target(f)
            if not (os.path.isfile(p) and f["size"] and abs(os.path.getsize(p) - f["size"]) < (1 if f["sha"] and f["site"] == "hf" else 2048)):      # 같은 파일이 이미 있으면 건너뛴다
                stem, ext = os.path.splitext(f["name"])
                n = 1
                while os.path.exists(p):      # 이름만 같은 다른 파일은 덮지 않는다
                    n += 1
                    f["name"] = f"{stem}-{n}{ext}"
                    p = self._target(f)
                self._spec(i, files=fs)
                r = self._fetch(f, p, ctx)
                p = r["target"]
                f["size"] = r["bytes"]
            if not f.get("placed"):
                p = self._place(f, p, s)
                f["placed"] = p
            fs[k] = f
            k += 1
            self._spec(i, files=fs, at=k)
            first = first or p
            if f["folder"]:
                self.placed(p)
        if parts:
            return ""
        s = self._spec(i)
        fs = s["files"]
        if s["kind"] == "brain":
            return self._import_brain(i, s, [f["placed"] for f in fs], ctx)
        main = fs[0]["placed"]
        if s["kind"] == "workflow":
            self._spec(i, note="흐름을 저장했습니다")
            return ""
        item = self._find_path(main)
        if item:
            self._label(item["id"], dict(s.get("extra") or {}, site=s["site"], name=s["name"]))
            seen = self.eng.comfy_has(fs[0]["folder"], os.path.basename(main))
            self._spec(i, note={True: "그림 엔진 목록에 바로 보입니다", False: "그림 엔진 목록에는 아직 안 보입니다", None: ""}[seen] + (f" · 함께 쓰는 파일 {len(fs) - 1}개도 받았습니다" if len(fs) > 1 else ""))
        return item["id"] if item else ""

    def _place(self, f, p, s) -> str:
        """파일 속을 보고 알맞은 폴더로. 이름은 보지 않는다."""
        if mark.marked(os.path.basename(p), p):
            os.remove(p)
            raise Say(kids.SAY)
        if s["kind"] == "workflow":
            return self._workflow(p)
        bad = li.broken(p)
        if bad:
            os.remove(p)
            raise Say("받은 파일이 모델이 아니라서 비웠습니다. 다시 받으면 됩니다" + (". 열쇠를 넣으면 로그인 화면 대신 모델이 옵니다" if bad == "login" else ""))
        t = heads.look(p)
        if t["kind"] == "brain" and s["kind"] != "brain" and f is s["files"][0]:
            s["kind"] = "brain"
            self._spec(s["_id"], kind="brain")
        if t["kind"] == "brain" or s["kind"] == "brain":
            return p
        d = t["folder"] or f["folder"]
        if d != f["folder"]:
            q = os.path.join(self.models, d, os.path.basename(p))
            if not os.path.exists(q):
                os.makedirs(os.path.dirname(q), exist_ok=True)
                mf.rename_new(p, q)
                f["folder"], p = d, q
        x = s.get("extra") or {}
        if f["folder"] == "loras" and (x.get("base") or x.get("trigger")):
            try:
                with open(os.path.splitext(p)[0] + li.NOTE_EXT, "x", encoding="utf-8") as h:
                    json.dump({"from": x.get("url"), "base": x.get("base"), "words": [w.strip() for w in str(x.get("trigger") or "").split(",") if w.strip()][:5]}, h, ensure_ascii=False)
            except OSError:
                pass
        return p

    def _workflow(self, p) -> str:
        out = [os.path.join(self.cfg["tools"]["comfy_dir"], "user", "default", "workflows"), self.cfg["tools"]["comfy_workflows_dir"]]
        got = {}
        if p.lower().endswith(".zip"):
            with zipfile.ZipFile(p) as z:
                for n in z.infolist():
                    if n.filename.lower().endswith(".json") and n.file_size < 20 << 20:
                        got[re.sub(r"[^\w.\- ]", "_", os.path.basename(n.filename))] = z.read(n)
        else:
            with open(p, "rb") as f:
                got[os.path.basename(p)] = f.read()
        if any(kids.model_text(t) or kids.sexual_minor(t, 200) for b in got.values() for t in [b.decode("utf-8", "replace")]):
            os.remove(p)
            raise Say(kids.SAY)
        for d in out:
            os.makedirs(d, exist_ok=True)
            for n, b in got.items():
                if not os.path.exists(os.path.join(d, n)):
                    with open(os.path.join(d, n), "wb") as f:
                        f.write(b)
        os.remove(p)
        return os.path.join(out[0], next(iter(got), ""))

    def _fetch(self, f, p, ctx) -> dict:
        """파일 하나. 끊기거나 느려지면 스스로 다시 잇고(주소가 만료돼도 처음 주소에서 새로 받는다), 이 곳에서 안 되면 지문이 같은 파일을 다른 곳에서 이어 받는다."""
        t = self.cfg["tools"]

        def go(srcs, tries):
            g = _Fetch(self._connect, Blocked, headers=self._headers, denied=self._denied, page=self._page, retry_wait=float(t.get("download_retry_wait_sec", 2)), tries=tries, stall_sec=7 * 86400,
                       margin_bytes=int(float(t.get("disk_margin_gb", 2)) * GB))
            return g.run([{"url": u, "url_key": f["url"].split("?")[0] + f["name"], "site": s, "sha256": f["sha"]} for u, s in srcs], os.path.dirname(p), p, ctx)
        try:
            return go([(f["url"], f["site"])], 12)
        except mf.FetchStop as e:
            if e.code not in ("http", "broken", "page", "hash", "addr", "redirect"):
                raise
            other = self.elsewhere(f)
            self.log("store_elsewhere", n=len(other), why=e.code)
            for x in other:
                try:
                    return go([(x["url"], x["site"])], 12)
                except mf.FetchStop as e2:
                    if e2.code in ("cancelled", "paused", "disk"):
                        raise
            if e.code == "broken":      # 다른 곳도 없으면 처음 곳을 길게 기다리며 잇는다
                return go([(f["url"], f["site"])], 500)
            raise

    def part_file(self, key) -> dict:
        """짝 하나를 받을 꼴로. 크기와 지문은 저장소에 물어 채운다(못 물어도 받는다)."""
        d, _rx, repo, path, _ko = flows.PARTS[key]
        f = {"url": f"{self.base['hf']}/{repo}/resolve/main/{urllib.parse.quote(path)}", "name": path.rsplit("/", 1)[-1], "folder": d, "size": 0, "sha": "", "site": "hf"}
        try:
            o, _h = self.api("hf", f"/api/models/{repo}?blobs=true")
            for x in o.get("siblings") or []:
                if x.get("rfilename") == path:
                    f.update(size=int(x.get("size") or 0), sha=str((x.get("lfs") or {}).get("sha256") or "").lower())
        except Say:
            pass
        return f

    def _more_files(self, i, more, ctx):
        """끼우다 모자란 짝을 같은 받기 줄에서 이어 받는다."""
        s = self._spec(i)
        fs = s.get("files") or []
        self._spec(i, files=fs + more, at=len(fs), size=sum(f["size"] or 0 for f in fs + more))
        self.live[i].update(sum=0, off=0)
        self._files(i, dict(self._spec(i), at=len(fs)), ctx, parts=True)

    # ---------------------------------------------------------------- 받기: 두뇌
    def _pull(self, i, s, ctx) -> str:
        """올라마가 스스로 받는다(끊기면 다시 불러 이어 받고, 지문은 올라마가 본다)."""
        if not self.eng.start_ollama():
            raise Say("두뇌 엔진(올라마)을 켜다가 멈췄습니다. 올라마를 켜신 뒤 「이어받기」 를 누르면 됩니다")
        u, miss, best, parts = urllib.parse.urlsplit(self.cfg["ollama_url"]), 0, 0, {}
        while True:
            err, c = "", None
            C = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
            c = C(u.hostname, u.port or 80, timeout=900)
            done = threading.Event()
            try:
                c.request("POST", u.path.rstrip("/") + "/api/pull", json.dumps({"model": s["model"], "stream": True}).encode(), {"Content-Type": "application/json"})

                def watch(sock=c.sock):
                    while not done.wait(0.2):
                        if ctx.cancelled.is_set():
                            try:
                                sock.shutdown(2)
                            except OSError:
                                pass
                            return
                threading.Thread(target=watch, daemon=True).start()
                r = c.getresponse()
                win = []
                while True:
                    line = r.readline()
                    if not line:
                        err = err or "끊김"
                        break
                    o = json.loads(line)
                    if o.get("error"):
                        err = str(o["error"])
                        break
                    if o.get("status") == "success":
                        return self._brain_done(i, s, s["model"])
                    if o.get("digest") and o.get("total"):
                        parts[o["digest"]] = (int(o.get("completed") or 0), int(o["total"]))
                        got = sum(v[0] for v in parts.values())
                        if got > best:
                            best, miss = got, 0
                        win = [w for w in win if time.time() - w[0] < 12] + [(time.time(), got)]
                        sp = (got - win[0][1]) / max(0.05, win[-1][0] - win[0][0]) if len(win) > 1 else 0
                        tot = max(sum(v[1] for v in parts.values()), s.get("size") or 0)
                        ctx.progress(got, tot, "", speed=int(sp), eta=int((tot - got) / sp) if sp > 1 else None)
                    elif o.get("status"):
                        self.live[i]["note"] = "받은 파일 확인 중" if "verif" in str(o["status"]) else self.live[i]["note"]
            except (OSError, ValueError, http.client.HTTPException):
                err = "끊김"
            finally:
                done.set()
                c.close()
            if ctx.cancelled.is_set():
                raise mf.FetchStop("paused" if ctx.pause else "cancelled")
            low = err.lower()
            net = err == "끊김" or re.search(r"dial tcp|lookup |read tcp|write tcp|wsa|connection (reset|refused)|\beof\b|timed? ?out|no such host|tls|unreachable|\b(429|50[0234])\b", low)
            if not net:
                if re.search(r"401|403|gated|unauthor|restricted", low):
                    return self._by_hand(i, ctx)
                if re.search(r"not found|does not exist|manifest unknown|invalid model|40[04]", low):
                    return self._by_hand(i, ctx)
                if re.search(r"no space|disk", low):
                    raise mf.FetchStop("disk", "디스크가 가득 차 멈췄습니다. 비우면 저절로 이어 받습니다")
                return self._by_hand(i, ctx, err)
            miss += 1
            if miss > (200 if best else 5):
                raise Say("받는 곳에 이어지다 멈췄습니다. 인터넷을 보신 뒤 「이어받기」 를 누르면 됩니다")
            self.live[i]["note"] = "연결이 끊겨 다시 잇는 중"
            if ctx.cancelled.wait(min(60, 2 * 2 ** min(miss - 1, 5))):
                raise mf.FetchStop("paused" if ctx.pause else "cancelled")

    def _by_hand(self, i, ctx, err="") -> str:
        """올라마가 스스로 못 받으면 이 집이 파일을 받아 넣어 준다."""
        s = self._spec(i)
        if not s.get("files"):
            raise Say("그 이름의 두뇌를 찾다가 멈췄습니다" + (f"({err[:120]})" if err else "") + ". 창고에서 찾아 받으면 됩니다")
        self._spec(i, way="file")
        return self._files(i, self._spec(i), ctx)

    def _ask_hand(self, i, got) -> bool:
        try:
            need = self.gate(self._spec(i))
        except Say:
            return False
        if need:
            self._state(i, "need", got=got, need=need)
            self._watch_needs()
        return bool(need)

    def _import_brain(self, i, s, paths, ctx) -> str:
        """받아 둔 GGUF 를 올라마에 넣는다(/api/blobs → /api/create). 다 넣으면 받은 파일은 지운다."""
        if not self.eng.start_ollama():
            raise Say("파일은 다 받았습니다. 두뇌 엔진(올라마)이 꺼져 있어 넣는 데서 멈췄습니다. 켜신 뒤 「이어받기」 를 누르면 됩니다")
        lv, u, files = self.live[i], urllib.parse.urlsplit(self.cfg["ollama_url"]), {}
        lv["note"] = "두뇌 엔진에 넣는 중"
        self.emit("job", {"job": self.job(i)})
        for p in paths:
            sha = mf.sha256_file(p, ctx.cancelled)
            c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=3600)
            try:
                c.request("HEAD", u.path.rstrip("/") + "/api/blobs/sha256:" + sha)
                r = c.getresponse()
                r.read()
                if r.status != 200:
                    with open(p, "rb") as f:
                        c.request("POST", u.path.rstrip("/") + "/api/blobs/sha256:" + sha, f, {"Content-Length": str(os.path.getsize(p))})
                        r = c.getresponse()
                        r.read()
                    if r.status not in (200, 201):
                        raise Say(f"두뇌 엔진에 넣다가 멈췄습니다(상태 {r.status}). 「이어받기」 를 누르면 다시 넣습니다")
            finally:
                c.close()
            files[os.path.basename(p)] = "sha256:" + sha
        name = re.sub(r"[^a-z0-9._\-]+", "-", os.path.splitext(os.path.basename(paths[0]))[0].lower()).strip("-.")[:80] or "brain-" + secrets.token_hex(3)
        try:
            self.eng.ollama("/api/create", "POST", {"model": name, "files": files, "stream": False}, 3600)
        except Exception as e:  # noqa
            raise Say("두뇌 엔진이 이 파일을 여는 데서 멈췄습니다(" + type(e).__name__ + "). 올라마를 새 판으로 올리거나 다른 두뇌를 고르면 됩니다") from None
        for p in paths:
            os.remove(p)
        return self._brain_done(i, s, name)

    def _brain_done(self, i, s, name) -> str:
        real = next((b["name"] for b in self.eng.brains() if b["name"] == name or b["name"] == name + ":latest" or b["name"].lower() == name.lower()), name)
        x = self.sid("brain", real)
        self._label(x, dict(s.get("extra") or {}, site=s["site"], name=s["name"]))
        return x

    # ---------------------------------------------------------------- 가진 모델
    @staticmethod
    def sid(kind, key) -> str:
        return hashlib.sha1(f"{'brain' if kind == 'brain' else 'file'}:{key}".lower().encode()).hexdigest()[:14]

    def _meta(self, i) -> dict:
        r = self.db.one("SELECT meta FROM shelf WHERE id=?", (i,))
        return json.loads(r["meta"]) if r else {}

    def _label(self, i, new: dict):
        r = self.db.one("SELECT meta FROM shelf WHERE id=?", (i,))
        self.db.x("INSERT INTO shelf(id,meta) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET meta=excluded.meta", (i, json.dumps(dict(json.loads(r["meta"]) if r else {}, **{k: v for k, v in new.items() if v not in (None, "")}), ensure_ascii=False)))

    def shelf(self, details=True) -> list:
        meta = {r["id"]: json.loads(r["meta"]) for r in self.db.q("SELECT * FROM shelf")}
        now, out = self.slots.now(), []
        for b in self.eng.brains():
            out.append({"key": b["name"], "id": self.sid("brain", b["name"]), "kind": "brain", "name": b["name"], "size": b["size"], "folder": "", "path": "", "base": ""})
        for d, k in KIND_OF_DIR.items():
            root = os.path.join(self.models, d)
            for r, _ds, fs in os.walk(root, followlinks=True) if os.path.isdir(root) else []:
                for n in fs:
                    p = os.path.join(r, n)
                    if not n.lower().endswith(find.EXTS):
                        continue
                    try:
                        size = os.path.getsize(p)
                    except OSError:
                        continue
                    key, t = d + "/" + os.path.relpath(p, root).replace("\\", "/"), heads.look(p)
                    kind = t["kind"] if k == "image" and t["kind"] in ("video", "upscale") else k
                    out.append({"key": key, "id": self.sid(k, key), "kind": kind, "name": os.path.splitext(n)[0], "size": size, "folder": d, "path": p, "base": t["family"], "sure": t["known"]})
        for x in out:
            m = meta.get(x["id"]) or {}
            x["kind"] = m.get("kind_set") or x["kind"]
            x.update(name=m.get("name") or x["name"], site=m.get("site") or ("hf" if x["key"].startswith("hf.co/") else ""), thumb=m.get("thumb") or "", trigger=m.get("trigger") or "", note=m.get("note") or "", base=m.get("family_set") or x["base"] or m.get("base") or "",
                     url=m.get("url") or "", tried=bool(m.get("ok")))
            if x["kind"] == "lora" and details and not x["trigger"]:
                x["trigger"] = ", ".join(li.inspect(os.path.basename(x["path"]), x["path"])["words"])
            x["used_by"] = [k for k in now if k != "loras" and now[k] == x["key"]] + (["loras"] if any(y["key"] == x["key"] for y in now["loras"]) else [])
        order = ("brain", "image", "video", "lora")
        return sorted(out, key=lambda x: (not x["used_by"], order.index(x["kind"]) if x["kind"] in order else 9, x["name"].lower()))

    def public(self) -> list:
        xs, out = self.shelf(), []
        for x in xs:
            y = {k: x[k] for k in ("id", "key", "name", "kind", "size", "site", "thumb", "used_by", "trigger", "note", "base", "url", "tried")}
            if x["kind"] == "lora":
                y.update(self.lora_match(x, xs))
            elif x["kind"] == "brain":
                y["speed"] = self.brain_speed(x["key"], x["size"])
            elif x["kind"] in ("image", "video"):
                y["ask_kind"] = not x["base"] and not x["tried"]      # 어떤 계열인지 못 가렸을 때만: 직접 고르는 칸을 보인다
            out.append(y)
        return out

    def brain_speed(self, name, size) -> dict | None:
        """실제로 잰 것이 있으면 그것, 없으면 어림."""
        real = (self.db.getj("speeds", {}) or {}).get(name)
        return dict(real, guess=False) if real else self.speed(name, size)

    def _find_path(self, p):
        return next((x for x in self.shelf(False) if x["path"] and os.path.normcase(os.path.abspath(x["path"])) == os.path.normcase(os.path.abspath(p))), None)

    def pick(self, want) -> dict:
        """번호(id)나 이름으로 하나."""
        w = str(want or "").strip().lower()
        xs = self.shelf(False)
        hit = [x for x in xs if x["id"] == w or x["key"].lower() == w] or [x for x in xs if x["name"].lower() == w] or [x for x in xs if w and (w in x["name"].lower() or w in x["key"].lower())]
        if len(hit) != 1:
            raise Say("그 이름의 모델이 창고에 없습니다" if not hit else "이름이 비슷한 것이 여럿입니다: " + ", ".join(x["name"] for x in hit[:8]))
        return hit[0]

    def patch(self, i, new) -> dict:
        x = self.pick(i)
        if new.get("kind") or new.get("family"):
            x = self.set_kind(x, str(new.get("kind") or ""), str(new.get("family") or ""))
        kids_ok = not kids.model_text(new.get("name"), new.get("note"))
        self._label_set(x["id"], {k: str(v)[:2000] for k, v in new.items() if k in ("name", "note", "trigger", "thumb") and kids_ok})
        if "strength" in new and x["kind"] == "lora":
            self.slots.use(self.pick(x["id"]), "loras", new["strength"])
        self.emit("shelf", {})
        return next(y for y in self.public() if y["id"] == x["id"])

    def face(self, key, url, over=False):
        """모델의 표지 그림. 이미 있으면 그대로 두고(over 면 바꾼다), 파일 이름만 알아도 찾는다."""
        k = str(key or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        x = next((y for y in self.shelf(False) if k and y["key"].rsplit("/", 1)[-1].lower() == k), None)
        if x and url and (over or not x["thumb"]):
            self._label_set(x["id"], {"thumb": url})
            self.emit("shelf", {})

    def _label_set(self, i, new):
        r = self.db.one("SELECT meta FROM shelf WHERE id=?", (i,))
        self.db.x("INSERT INTO shelf(id,meta) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET meta=excluded.meta", (i, json.dumps(dict(json.loads(r["meta"]) if r else {}, **new), ensure_ascii=False)))

    def remove(self, i) -> str:
        """휴지통 자리로 옮긴다(같은 디스크 안의 자리 바꾸기라 바로 끝난다). 되돌릴 수 있다."""
        x = self.pick(i)
        if x["kind"] == "brain":
            if x["key"] == self.slots.now()["brain"]:
                raise Say("지금 쓰는 두뇌입니다. 다른 두뇌를 끼우신 뒤 빼 주세요")
            t = "house-trash/" + x["id"]
            self.eng.ollama("/api/copy", "POST", {"source": x["key"], "destination": t}, 60)
            self.eng.ollama("/api/delete", "DELETE", {"model": x["key"]}, 60)
            m = {"key": x["key"], "kind": "brain", "name": x["name"], "trash": t, "size": x["size"]}
        else:
            d = os.path.join(self.cfg["tools"]["comfy_dir"], ".house_trash", x["id"])
            os.makedirs(d, exist_ok=True)
            os.replace(x["path"], os.path.join(d, os.path.basename(x["path"])))
            side = os.path.splitext(x["path"])[0] + li.NOTE_EXT
            if os.path.isfile(side):
                os.replace(side, os.path.join(d, os.path.basename(side)))
            m = {"key": x["key"], "kind": x["kind"], "name": x["name"], "trash": d, "path": x["path"], "size": x["size"]}
        self.db.x("INSERT OR REPLACE INTO trash(id,meta,created_at) VALUES(?,?,?)", (x["id"], json.dumps(m, ensure_ascii=False), store.now()))
        self.slots.drop(x["key"])
        self.emit("shelf", {})
        return f"「{x['name']}」 을 휴지통 자리로 옮겼습니다. 되돌릴 수 있습니다"

    def trash(self) -> list:
        return [dict({k: v for k, v in json.loads(r["meta"]).items() if k in ("name", "kind", "size")}, id=r["id"], time=r["created_at"]) for r in self.db.q("SELECT * FROM trash ORDER BY created_at DESC")]

    def restore(self, i) -> str:
        w = str(i or "").strip().lower()
        hit = [t for t in self.trash() if t["id"] == w] or [t for t in self.trash() if w and w in t["name"].lower()]
        if len(hit) != 1:
            raise Say("휴지통에 그것이 없습니다" if not hit else "이름이 비슷한 것이 여럿입니다")
        m = json.loads(self.db.one("SELECT meta FROM trash WHERE id=?", (hit[0]["id"],))["meta"])
        if m["kind"] == "brain":
            self.eng.ollama("/api/copy", "POST", {"source": m["trash"], "destination": m["key"]}, 60)
            self.eng.ollama("/api/delete", "DELETE", {"model": m["trash"]}, 60)
        else:
            if os.path.exists(m["path"]):
                raise Say("원래 자리에 같은 이름의 파일이 있어 되돌리지 못했습니다")
            os.makedirs(os.path.dirname(m["path"]), exist_ok=True)
            for n in os.listdir(m["trash"]):
                os.replace(os.path.join(m["trash"], n), os.path.join(os.path.dirname(m["path"]), n))
            shutil.rmtree(m["trash"], ignore_errors=True)
        self.db.x("DELETE FROM trash WHERE id=?", (hit[0]["id"],))
        self.emit("shelf", {})
        return f"「{m['name']}」 을 제자리로 되돌렸습니다"

    def close(self):
        """꺼질 때: 받던 것은 멈추되 목록에는 받는 중으로 남겨 다음에 저절로 잇는다."""
        self.closing = True
        for i, lv in list(self.live.items()):
            lv["ctx"].pause = True
            lv["ctx"].cancelled.set()
        for _ in range(30):
            if not self.live:
                break
            time.sleep(0.1)
