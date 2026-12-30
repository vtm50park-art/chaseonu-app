# -*- coding: utf-8 -*-
"""만들기 — 계획(plan)을 단계마다 하나씩 돌린다.

- 한 번에 하나만 돈다. 단계마다 따로 넣고, 모델이 바뀌는 마디에서 메모리를 비운다. 대화 두뇌는 건드리지 않는다.
- 곁 단계(다듬기·얼굴·손·확대·색)가 멈추면 앞 그림으로 이어 간다. 메모리가 모자라면 가볍게 바꿔 딱 한 번 더, 그래도 안 되면 멈춘다.
- 엔진이 꺼졌거나 PC 가 다시 켜졌으면 하던 일을 스스로 다시 시작하지 않는다.
"""
from __future__ import annotations

import collections
import json
import os
import secrets
import shutil
import struct
import subprocess
import tempfile
import threading
import time

import eyes
import hands

from . import front, graph, guard, plan, png, shot, video, why

EYE = ("Look at this photo of a person. Is the top of the head fully inside the frame? Are both feet or shoes fully inside the frame? Is it only a face close-up? "
       'Reply {"head": true or false, "feet": true or false, "only_face": true or false}.')
EYE_BOX = 'Find every {what} in this image. Reply {{"boxes": [[x1, y1, x2, y2], ...]}} with integers from 0 to 1000 relative to the image size.'
EYE_HAND = 'Look at the hand in this image. Does it look anatomically natural, with five separate fingers at most and correct joints? Reply {"ok": true or false}.'


def dims(path) -> tuple:
    w, h = hands.image_size(path)
    if w or not str(path).lower().endswith(".webp"):
        return int(w), int(h)
    with open(path, "rb") as f:
        b = f.read(40)
    if b[12:16] == b"VP8X":
        return 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little")
    if b[12:16] == b"VP8 ":
        return struct.unpack("<HH", b[26:30])[0] & 0x3FFF, struct.unpack("<HH", b[26:30])[1] & 0x3FFF
    if b[12:16] == b"VP8L":
        n = int.from_bytes(b[21:25], "little")
        return (n & 0x3FFF) + 1, (n >> 14 & 0x3FFF) + 1
    return 0, 0


class Jobs:
    def __init__(self, kit, results):
        self.kit, self.results, self.jobs, self.line, self.lock, self.wake = kit, results, collections.OrderedDict(), collections.deque(), threading.RLock(), threading.Event()
        self.path, self.steps, self.over, self.on_done, self.last = os.path.join(kit.data, "jobs.json"), os.path.join(kit.data, "steps"), False, lambda j: None, ""
        os.makedirs(self.steps, exist_ok=True)
        try:
            with open(self.path, encoding="utf-8") as f:
                for j in json.load(f):
                    if j["state"] in ("wait", "run"):      # 도는 중에 꺼졌던 일: 스스로 다시 하지 않는다
                        j.update(state="stop", why=why.Why("engine", "도는 중에 집이 꺼졌습니다", "다시 누르면 처음부터 만듭니다").view())
                    self.jobs[j["id"]] = j
        except (OSError, ValueError, KeyError, TypeError):
            pass
        kit.speeds = self._load("speeds.json")
        self.stops = {}
        threading.Thread(target=self._loop, daemon=True, name="studio").start()

    def _load(self, n) -> dict:
        try:
            with open(os.path.join(self.kit.data, n), encoding="utf-8") as f:
                o = json.load(f)
            return o if isinstance(o, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        with self.lock:
            rows = list(self.jobs.values())[-200:]
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False)
            os.replace(tmp, self.path)

    # ---------------------------------------------------------------- 넣기 · 보기 · 멈추기
    def add(self, S, req, pair="") -> dict:
        i = secrets.token_hex(6)
        j = {"id": i, "kind": "video" if S.get("movie") else "image", "state": "wait", "stage": "", "stage_label": "차례 기다림", "step": 0, "steps": 0, "at": 0, "of": len(S["stages"]) * S["count"], "created": int(time.time()), "started": 0, "ended": 0, "why": None, "results": [], "notes": list(S["notes"]), "preset": S["preset"],
             "preset_name": S["preset_name"], "quality": S["quality"], "model": S["model"]["title"], "said": S["said"], "seconds": S["seconds"], "pair": pair, "compare": None, "credit": None, "preview": "", "S": S, "req": req, "times": {}, "fixes": []}
        with self.lock:
            self.jobs[i], self.stops[i] = j, threading.Event()
            if S.get("credits"):
                self._card(j)
            else:
                self.line.append(i)
        self._save()
        self.tell(j)
        self.wake.set()
        return self.view(j)

    def _card(self, j):
        """크레딧이 드는 컷이 있으면 카드 한 장으로 한 번만 여쭙고, 「승인」 이면 줄에 세운다. 기다리는 동안 다른 일은 그대로 돈다."""
        ls, c = j["S"]["credits"], self.kit.cards()
        if c is None:
            raise why.Why("engine", "승인 카드를 띄울 수 없습니다")
        n, est = sum(int(x.get("count") or 1) for x in ls), [x.get("estimate") for x in ls]
        total = sum(est) if all(isinstance(x, (int, float)) for x in est) else ""
        what = f"영상 {n}컷"
        i = c.db.x("INSERT INTO cards(conv_id,service,what,estimate,state,created_at) VALUES(?,?,?,?,?,?)", (0, " · ".join(dict.fromkeys(str(x["service"]) for x in ls)), what, str(total or "모름"), "wait", int(time.time())))
        ev = c.wait[i] = threading.Event()
        j["credit"] = {"id": i, "what": what, "lines": ls, "estimate": total or "모름", "state": "wait"}

        def sit():
            while not ev.wait(0.2):
                if self.stops[j["id"]].is_set() or self.over:
                    c.answer(i, False)
                    break
            c.wait.pop(i, None)
            ok = (c.db.one("SELECT state FROM cards WHERE id=?", (i,)) or {"state": "no"})["state"] == "ok" and not self.stops[j["id"]].is_set()
            j["credit"]["state"] = "ok" if ok else "no"
            with self.lock:
                if ok:
                    self.line.append(j["id"])
                else:
                    j.update(state="stop", ended=time.time(), stage_label="멈춤")
            self._save()
            self.tell(j)
            self.wake.set()
        threading.Thread(target=sit, daemon=True).start()

    def failed(self, w, req) -> dict:
        """시작도 못 한 일. 까닭과 바로 할 일을 같은 자리에 보이게 한 줄로 남긴다."""
        i, now = secrets.token_hex(6), time.time()
        S = {"stages": [], "seed": 0, "model": {"key": "", "id": "", "title": ""}, "loras": [], "said": ""}
        j = {"id": i, "kind": "video" if req.get("_side") == "video" else "image", "state": "fail", "stage": "", "stage_label": w.text, "step": 0, "steps": 0, "at": 0, "of": 0, "created": int(now), "started": now, "ended": now, "why": w.view(), "results": [], "notes": [], "preset": str(req.get("preset") or ""), "preset_name": "", "quality": str(req.get("quality") or "standard"),
             "model": "", "said": "", "seconds": 0, "pair": "", "compare": None, "credit": None, "preview": "", "S": S, "req": req, "times": {}, "fixes": []}
        with self.lock:
            self.jobs[i], self.stops[i] = j, threading.Event()
        self._save()
        return self.view(j)

    def view(self, j) -> dict:
        end = j["ended"] or time.time()
        out = {k: j[k] for k in ("id", "kind", "state", "stage", "stage_label", "step", "steps", "at", "of", "created", "why", "results", "notes", "preset", "preset_name", "quality", "model", "said", "seconds", "pair", "fixes", "times")}
        out.update({k: j[k] for k in ("compare", "credit", "preview") if j.get(k)})
        out.update(elapsed=round(end - j["started"], 1) if j["started"] else 0, seed=j["S"]["seed"], stages=[{"id": k, "label": plan.STAGE[k]} for k in j["S"]["stages"]])
        out.update(stage=plan.STAGE.get(j["stage"], ""), stage_id=j["stage"])      # 화면은 단계 이름으로 지금 자리를 찾는다
        return out

    def list(self) -> list:
        with self.lock:
            return [self.view(j) for j in list(self.jobs.values())[-60:]]

    def live(self) -> list:
        """화면이 처음 열릴 때: 기다리거나 도는 것과 조금 전에 멈춘 것."""
        t = time.time() - 600
        return [v for v in self.list() if v["state"] in ("wait", "run") or v["state"] == "fail" and v["created"] > t]

    def get(self, i) -> dict:
        j = self.jobs.get(str(i or "")) or (next((x for x in reversed(list(self.jobs.values())) if x["state"] == "done"), None) if i in ("", None, "last") else None)
        if not j:
            raise ValueError("그 작업이 없습니다")
        return j

    def stop(self, i) -> bool:
        j = self.jobs.get(i)
        if not j or j["state"] not in ("wait", "run"):
            return False
        self.stops[i].set()
        with self.lock:
            if j["state"] == "wait" and (i in self.line or not j.get("credit")):
                self.line.remove(i) if i in self.line else None
                j.update(state="stop", ended=time.time(), stage_label="멈춤")
        self._save()
        self.tell(j)
        return True

    def tell(self, j):
        self.kit.emit({"job": self.view(j)})

    def close(self):
        self.over = True
        for e in self.stops.values():
            e.set()
        self.wake.set()

    # ---------------------------------------------------------------- 일꾼 하나
    def _loop(self):
        while not self.over:
            with self.lock:
                i = self.line.popleft() if self.line else ""
            if not i:
                self.wake.wait(5)
                self.wake.clear()
                continue
            j = self.jobs[i]
            j.update(state="run", started=time.time())
            Run(self, j, self.stops[i]).go()
            j["ended"] = time.time()
            j["S"].pop("_boxes", None)
            self._save()
            self.tell(j)
            self.kit.log("studio", kind=j["kind"], state=j["state"], sec=round(j["ended"] - j["started"]), why=(j["why"] or {}).get("code", ""))
            with self.lock:
                nxt = self.jobs[self.line[0]]["S"]["model"]["key"] if self.line else ""
            if nxt != j["S"]["model"]["key"] and not self.over:      # 다음 일이 같은 모델이 아니면 비워 대화 두뇌에게 자리를 돌려준다
                self.kit.engine.free()
            try:
                self.on_done(j)
            except Exception as e:  # noqa
                self.kit.log("studio_after", err=type(e).__name__)


class Run:
    """작업 하나."""

    def __init__(self, box, j, stop):
        self.box, self.kit, self.j, self.S, self.stop, self.eng = box, box.kit, j, j["S"], stop, box.kit.engine
        self.told, self.graphs, self.nodes, self.quiet, self.blind = 0.0, {}, {}, False, set()
        self.made = []      # 엔진 폴더에 남은 것들

    # ---------------------------------------------------------------- 진행
    def stage(self, k, extra=""):
        self.j.update(stage=k, stage_label=plan.STAGE[k] + (f" {extra}" if extra else ""), step=0, steps=0, at=self.j["at"] + (0 if extra and self.j["stage"] == k else 1))
        self.box.tell(self.j)
        if self.stop.is_set():
            raise why.Stop()

    def hear(self, step, steps, node):
        if steps > 1:
            self.j.update(step=step, steps=steps)
        if time.time() - self.told > 0.7:
            self.told = time.time()
            self.box.tell(self.j)

    def note(self, t):
        if t and t not in self.j["notes"]:
            self.j["notes"].append(t)

    def play(self, name, wf) -> dict:
        """그래프 하나를 돌리고 걸린 시간을 적는다."""
        t = time.time()
        out = self.eng.run(wf, self.stop, self.hear)
        self.made += [x for v in out.values() for x in v if isinstance(x, dict)]
        self.graphs[name] = json.loads(json.dumps(wf))
        self.j["times"][name] = round(self.j["times"].get(name, 0) + time.time() - t, 1)
        return out

    def light(self, name, make, main=False) -> dict:
        """돌려 보고, 그래픽 메모리가 모자라면 가볍게 바꿔 딱 한 번만 더."""
        try:
            return self.play(name, make())
        except why.Why as e:
            if e.code != "memory" or self.stop.is_set():
                raise
        self.eng.free()
        self.stop.wait(1.5)
        S = self.S
        was = (S.get("tile"), S.get("te_cpu"))
        S["tile"] = "small"
        if S["model"]["folder"] != "checkpoints" and not S.get("movie"):
            S["te_cpu"] = True
        if main and was[0] == "small":
            plan.lighten(S, 2) if not S.get("movie") else S.update(width=S["width"] * 4 // 5 // S["row"]["step"] * S["row"]["step"], height=S["height"] * 4 // 5 // S["row"]["step"] * S["row"]["step"])
        self.note("그래픽 메모리가 모자라 가볍게 바꿔 한 번 더 했습니다")
        return self.play(name, make())

    def take(self, x) -> tuple:
        """나온 그림 → (바이트, 다음 단계가 읽을 이름)."""
        return self.eng.get(x), self.eng.name(x)

    # ---------------------------------------------------------------- 처음부터 끝까지
    def go(self):
        j = self.j
        try:
            self.seen()
            why_not = "" if self.S.get("away") else self.kit.wake(self.stop, lambda t: j.update(stage_label=t) or self.box.tell(j))
            if self.stop.is_set():
                raise why.Stop()
            if why_not:
                raise why.Why("engine", why_not)
            if self.S.get("movie") and not self.S.get("away") and hasattr(self.kit, "room"):
                self.kit.room(self.stop, lambda t: j.update(stage_label=t) or self.box.tell(j))
            self.nodes = {} if self.S.get("away") else self.eng.nodes(True)
            if j["S"].get("custom"):
                self.custom()
            elif j["S"].get("movie"):
                Film(self).go()
            else:
                for n in range(self.S["count"]):
                    self.photo(n)
            j.update(state="done", stage="", stage_label="다 됐습니다")
        except why.Stop:
            j.update(state="stop", stage_label="멈춤")
        except Exception as e:  # noqa — 여덟 갈래 하나로
            w = why.of(e)
            if w.code == "etc" and not isinstance(e, why.Why):
                f = e.__traceback__
                while f.tb_next:
                    f = f.tb_next
                self.kit.log("studio_fail", err=type(e).__name__, at=f"{os.path.basename(f.tb_frame.f_code.co_filename)}:{f.tb_lineno}")
            j.update(state="fail", why=w.view(), stage_label=w.text)

    def ready(self):
        """참고 그림을 엔진에 올리고 자세 그림을 마련한다."""
        S = self.S
        if S.get("person") and not S["person"]["images"]:
            S["person"]["images"] = [self.upload(p) for p in S["person"]["paths"][:3]]
        c = S.get("control")
        if c and not c.get("image"):
            self.stage("control")
            if c.get("draw"):
                c["image"] = self.eng.put(shot.skeleton(S["width"], S["height"], S["shot"], c.get("walk")))
            else:
                try:
                    o = self.play("control", graph.pose_map(self.upload(c["path"]), c["what"], c["map"]))["자세"][0]
                    c["image"] = self.eng.name(o)
                except why.Why as e:
                    if e.code == "guard":
                        raise
                    self.note(f"참고 사진에서 자세를 뽑다가 멈춰 말로만 맞췄습니다({e.text})")
                    S["control"] = None

    def upload(self, path) -> str:
        with open(path, "rb") as f:
            return self.eng.put(f.read(), os.path.splitext(path)[1].lower() or ".png")

    def base(self, seed) -> tuple:
        S = self.S
        t = time.time()
        try:
            o = self.light("base", lambda: graph.base(dict(S, seed=seed)), True)
        except why.Why as e:      # 저절로 건 자세 제어 때문에 멈췄으면 그것만 빼고 한 번 더
            if not (S.get("control") or {}).get("draw") or e.code in ("guard", "engine", "memory"):
                raise
            S["control"] = None
            self.note(f"자세 잡기 파일이 맞지 않아 빼고 만들었습니다({e.text})")
            o = self.light("base", lambda: graph.base(dict(S, seed=seed)), True)
        b, name = self.take(o["바탕"][0])
        if png.flat(b):
            raise why.Why("model", "검거나 한 색뿐인 그림이 나왔습니다. 모델과 VAE 가 맞지 않거나 이 그래픽카드가 그 정밀도를 다루지 못할 때 그렇습니다", "다른 판(fp16 · Q8)을 고르거나 VAE 를 바꾸면 됩니다")
        k = S["family"] + "/" + S["row"]["kind"]      # 이 PC 의 실제 빠르기
        self.speed(k, (time.time() - t) / (S["steps"] * S["width"] * S["height"] / 1048576))
        return b, name

    def speed(self, k, v):
        sp = self.kit.speeds
        sp[k] = round(min(sp.get(k, v), v) * 0.4 + v * 0.6, 3)
        try:
            with open(os.path.join(self.kit.data, "speeds.json"), "w", encoding="utf-8") as f:
                json.dump(sp, f)
        except OSError:
            pass

    def photo(self, n=0, keep=True):
        """사진 한 장."""
        S, seed = self.S, self.S["seed"] + n
        self.ready()
        self.stage("base")
        raw, name = self.base(seed)
        w, h = S["width"], S["height"]
        raw, name, seed = self.framed(raw, name, seed)
        first = raw
        if S["stages"][-1] not in ("base", "control"):
            self.look(raw)
            self.j["preview"] = self.step(f"{self.j['id']}_{n}_base", png.clean(raw))
        for k in S["stages"]:
            if k in ("control", "base"):
                continue
            self.stage(k)
            try:
                if k == "refine":
                    f = S["refine"]
                    raw, name = self.take(self.light(k, lambda: graph.refine(dict(S, seed=seed), name, f["width"], f["height"], f["denoise"], f["steps"]))["다듬은 그림"][0])
                    w, h = f["width"], f["height"]
                elif k in ("face", "hands"):
                    raw, name = self.touch(k, raw, name, w, h, seed)
                elif k == "upscale":
                    u = S["upscale"]
                    self.eng.free()      # 그리는 모델을 내리고 확대 모델만
                    raw, name = self.take(self.play(k, graph.upscale(name, u["width"], u["height"], u["model"], u["mix"]))["확대"][0])
                    w, h = u["width"], u["height"]
                elif k == "finish":
                    raw, name = self.take(self.play(k, graph.finish(name, w, h, S["finish"], seed))["마무리"][0])
            except why.Why as e:      # 곁 단계는 앞 그림으로 이어 간다
                if e.code in ("guard", "engine"):
                    raise
                self.note(f"{plan.STAGE[k]} 단계를 건너뛰었습니다: {e.text}")
        if not keep:
            return raw, name, w, h
        return self.put(raw, ".png", w, h, seed, first)

    # ---------------------------------------------------------------- 구도 확인
    def framed(self, raw, name, seed) -> tuple:
        S = self.S
        if S["shot"].get("framing") not in ("full", "knee") or S["kind"] != "person":
            return raw, name, seed
        bad = self.off(raw, name)
        if not bad:
            return raw, name, seed
        self.stage("base", "(구도를 맞춰 한 번 더)")
        T = dict(S, seed=seed + 7919)
        push = "Wide full-length view, the person is small in the frame, head and both shoes completely visible with empty floor below. " if S["shot"]["framing"] == "full" else "Wider view, camera further away. "
        T["positive"] = push + S["positive"]
        if T.get("control"):
            T["control"] = dict(T["control"], strength=min(1.0, T["control"]["strength"] + 0.2), until=0.7)
        raw2, name2 = self.take(self.light("base", lambda: graph.base(T), True)["바탕"][0])
        if self.off(raw2, name2):
            self.note(f"{bad}. 한 번 더 그려도 맞지 않아 첫 그림으로 이어 갔습니다")
            return raw, name, seed
        S["positive"] = T["positive"]
        self.note(f"{bad}. 구도를 맞춰 다시 그린 그림입니다")
        return raw2, name2, seed + 7919

    def off(self, raw, name) -> str:
        boxes, eye = self.boxes("face", raw, name, ask=False), self.kit.eye(raw, EYE)
        w, h = png.size(raw)
        big = shot.proportions(boxes, h, self.S["shot"])
        if big and big < 5.5:
            self.note(f"머리가 몸에 견줘 큽니다(약 {big}등신)")
        return shot.cropped(self.S["shot"], boxes, w, h, eye)

    # ---------------------------------------------------------------- 얼굴 · 손
    def boxes(self, what, raw, name, ask=True) -> list:
        """[(x,y,w,h)] 큰 것부터. 찾는 부품이 없으면 보는 두뇌에게 묻는다."""
        w, h = png.size(raw)
        what1 = "face" if what == "face" else "hand"
        d, out = None if what1 in self.blind else plan.finder(self.kit, what1, self.nodes), []
        if d:
            try:
                o = self.play("find_" + what1, graph.find(name, what1, d))
                if d["way"] == "impact":
                    out = [(x * w, y * h, a * w, b * h) for x, y, a, b in png.blobs(self.eng.get(o["가림"][0]))]
                else:
                    v = json.loads((o.get("자리") or ["[]"])[0])
                    v = v[0] if v and isinstance(v[0], list) else v if isinstance(v, list) else [v]
                    out = [(b["x"], b["y"], b["width"], b["height"]) for b in v if isinstance(b, dict) and b.get("width")]
            except why.Why as e:
                if e.code in ("guard", "engine"):
                    raise
                self.blind.add(what1)
                d = None
            except (ValueError, KeyError, TypeError, IndexError):
                d = None
        if not d and ask:
            o = self.kit.eye(raw, EYE_BOX.format(what=f"human {what1}")) or {}
            for b in o.get("boxes") or []:
                try:
                    x, y, x2, y2 = (float(v) for v in b)
                except (TypeError, ValueError):
                    continue
                if 0 <= x < x2 <= 1000 and 0 <= y < y2 <= 1000:
                    out.append((x * w / 1000, y * h / 1000, (x2 - x) * w / 1000, (y2 - y) * h / 1000))
            if not o:
                self.note(("얼굴" if what1 == "face" else "손") + "을 찾는 파일이 없어 그 부분 다듬기를 건너뜁니다. 창고에서 SAM3 를 받으면 됩니다")
        out = [b for b in out if b[2] >= 12 and b[3] >= 12 and b[2] * b[3] < w * h * 0.7]
        return sorted(out, key=lambda b: -b[2] * b[3])

    def touch(self, k, raw, name, w, h, seed) -> tuple:
        """얼굴이나 손을 하나씩: 오려 크게 보고 조금 다시 그린 뒤, 나아졌을 때만 바꾼다."""
        S, f = self.S, self.S[k]
        r = S["row"]
        side = r.get("side") or (768 if r["area"] < 700000 else 1024)
        for n, (x, y, bw, bh) in enumerate(self.boxes(k, raw, name)[:f["most"]]):
            p = f["pad"]
            m = max(bw, bh) * (1 + p)
            x0, y0 = max(0, int(x + bw / 2 - m / 2)), max(0, int(y + bh / 2 - m / 2))
            x1, y1 = min(w, int(x0 + m)), min(h, int(y0 + m))
            box = (x0, y0, x1 - x0, y1 - y0)
            row = {"part": k, "n": n + 1, "box": list(box)}
            if max(box[2:]) > side * 0.8:      # 이미 충분히 크게 그려진 것은 손대지 않는다
                self.j["fixes"].append(dict(row, kept="before", why="이미 충분히 또렷합니다"))
                continue
            text = ("Close view of the same adult face in the same photograph, " + S["subject"][:300] + ". Real pores and uneven natural skin, natural eyes with one catchlight, loose hairs, same expression and same light." if k == "face" else
                    "A natural human hand in the same photograph, relaxed fingers with correct joints, real skin, knuckles and nails, same light.")
            guard.texts(text)
            o = self.light(k, lambda: graph.region(dict(S, seed=seed), name, box, text, f["denoise"], f["steps"], side, seed + 31 * (n + 1)))
            a, b = self.eng.get(o["전"][0]), self.eng.get(o["후"][0])
            v = png.compare(a, b)
            ok, say = self.better(k, v, a, b)
            i = f"{self.j['id']}_{k}{n + 1}"
            row.update(v, kept="after" if ok else "before", why=say, before=self.step(i + "_a", a), after=self.step(i + "_b", b))
            self.j["fixes"].append(row)
            if ok:
                raw, name = self.take(o["고친 그림"][0])
        return raw, name

    def better(self, k, v, a, b) -> tuple:
        """나아졌나. 얼굴은 같은 사람인가(큰 생김새)와 결이 밀리지 않았나, 손은 생김새가 크게 달라지지 않았나와 보는 두뇌의 답."""
        if k == "face":
            if v["same"] < 0.86 or v["diff"] > 0.075:
                return False, "얼굴이 달라져 원래 것으로 두었습니다"
            if v["texture"] < 0.72:
                return False, "피부가 매끈하게 밀려 원래 것으로 두었습니다"
            if v["texture"] > 2.6:
                return False, "너무 또렷해져 원래 것으로 두었습니다"
            return True, "더 또렷해졌습니다"
        if v["same"] < 0.5 or v["diff"] > 0.14 or v["texture"] < 0.6 or v["texture"] > 3.2:
            return False, "모양이 크게 달라져 원래 것으로 두었습니다"
        x, y = self.kit.eye(b, EYE_HAND), None
        if x is not None and x.get("ok") is False:
            y = self.kit.eye(a, EYE_HAND)
            if (y or {}).get("ok") is not False:
                return False, "원래 손이 더 자연스러워 그대로 두었습니다"
        return True, "손을 다듬었습니다"

    def look(self, raw):
        """화면이나 폴더에 가기 전에 본다. 걸리면 엔진에 남은 것까지 지우고 멈춘다."""
        no = eyes.output(raw, self.words())
        if no:
            eyes.wipe_named(self.kit.cfg, self.made)
            raise why.guard() if no == eyes.SAY else why.Why("engine", no, "")

    def words(self) -> str:
        S = self.S
        return "\n".join(str(x) for x in (S.get("said"), S.get("positive"), *[v for c in S.get("cuts") or [] if isinstance(c, dict) for v in (c.get("positive"), c.get("prompt"))]) if x)

    def seen(self):
        """참고 그림: 미성년으로 보이면 성적인 만들기에 쓰지 않는다."""
        S = self.S
        if eyes.refs(self.words(), [*((S.get("person") or {}).get("paths") or []), (S.get("control") or {}).get("path"), S.get("image"), S.get("end"), S.get("custom_image")]):
            raise why.guard()

    def step(self, i, raw, ext=".png") -> str:
        p = os.path.join(self.box.steps, i + ext)
        with open(p, "wb") as f:
            f.write(raw)
        return self.kit.media(p)

    # ---------------------------------------------------------------- 담기
    def record(self, w, h, seed) -> dict:
        S = self.S
        stats = {} if S.get("away") else self.eng.stats().get("system") or {}
        used = {n["class_type"] for g in self.graphs.values() for n in g.values()}
        return {"tool": "studio", "service": "이 PC", "kind": self.j["kind"], "model": S["model"]["title"], "model_key": S["model"]["key"], "family": S["family"], "prompt": S["said"], "positive": S.get("positive") or "", "negative": S["negative"], "seed": seed, "width": w, "height": h, "steps": S["steps"], "cfg": S["cfg"],
                "guidance": S.get("guidance") or 0, "sampler": S["sampler"], "scheduler": S["scheduler"], "preset": S["preset"], "preset_name": S["preset_name"], "quality": S["quality"], "shot": S["shot"], "loras": [{k: x[k] for k in ("key", "name", "model", "clip")} for x in S["loras"]], "job": self.j["id"], "settings": front.settings(S, self.j["req"]), "fixes": self.j["fixes"],
                "values": {k: S[k] for k in ("refine", "face", "hands", "upscale", "finish", "smooth", "enlarge", "steady", "cuts", "join") if S.get(k)}, "graphs": self.graphs, "nodes": {c: str((self.nodes.get(c) or {}).get("python_module") or "") for c in sorted(used)}, "engine": str(stats.get("comfyui_version") or ""),
                "times": self.j["times"], "elapsed": round(time.time() - self.j["started"], 1)}

    def put(self, raw, ext, w, h, seed, first=None, poster=None, **more) -> dict:
        self.look(raw)
        tag = f"{self.j['id']}_{secrets.token_hex(3)}"
        for k, b in (("before", png.clean(first) if first is not None and first is not raw and not self.j["pair"] else None), ("poster", poster)):
            if b:
                self.step(f"{tag}_{k}", b)
                more[k] = f"{tag}_{k}.png"
        if self.j["pair"]:
            more["pair"] = self.j["pair"]
        o, new = self.box.results.keep(raw, ext, more.pop("name", "") or self.S["preset_name"], dict(self.record(w, h, seed), **more))
        x = dict(self.kit.studio.item(o), new=new)
        if not new:
            self.note("똑같은 그림이 이미 있어 두 번 저장하지 않았습니다")
        if self.j["pair"]:
            a = self.box.results.get(self.j["pair"])
            x["compare"] = bool(a)
            if a:
                x["before"] = self.kit.media(a["path"], a["file"])
                self.j["compare"] = {"before": self.kit.studio.item(a), "after": x}
        self.j["results"].append(x)
        if not self.quiet:
            self.box.tell(self.j)
        return x

    # ---------------------------------------------------------------- 가져온 작업 틀
    def custom(self):
        import flows
        S = self.S
        self.stage("graph")
        img = self.upload(S["custom_image"]) if S.get("custom_image") else ""
        out = self.play("graph", flows.fill(S["custom"], S["positive"], S["negative"] or "", seed=S["seed"], image=img))
        fs = [x for v in out.values() for x in v if isinstance(x, dict)]
        fs = [x for x in fs if x.get("type") != "temp"] or fs
        if not fs:
            raise why.Why("flow", "돌기는 했는데 나온 파일이 없습니다. 작업 틀에 저장 단계가 있어야 합니다")
        for x in fs:
            ext = os.path.splitext(x["filename"])[1].lower()
            if ext in (".png", ".mp4", ".webp", ".jpg", ".jpeg", ".webm"):
                b = self.eng.get(x)
                w, h = png.size(b)
                self.put(b, ext, w, h, S["seed"])


class Film:
    """영상 하나: 첫 사진 → 컷마다 만들기 → 메모리 비우기 → 채우기 → 확대 → 맞추기 → 그레인 → 잇기."""

    def __init__(self, run):
        self.r, self.S, self.kit, self.eng = run, run.S, run.kit, run.eng

    def go(self):
        r, S = self.r, self.S
        start = {"path": S["image"]} if S["image"] else {}
        if S.get("still"):
            r.stage("still")
            start = self.still()
        end = r.upload(S["end"]) if S.get("end") else ""
        clips, last, ref = [], start, start
        for c in S["cuts"]:
            r.stage("clip", f"{c['n']}/{len(S['cuts'])}" if len(S["cuts"]) > 1 else "")
            image = last if c["from"] == "last" else start
            if c.get("tool"):
                clips.append(self.outside(c, image))
                last = clips[-1]["tail"] or last
                ref = ref or last
                continue
            fin, name = end if c is S["cuts"][-1] else "", self.name(image)
            follow = c["from"] == "last" and c["n"] > 1

            def make(c=c, name=name, fin=fin, follow=follow):
                return video.build(dict(S, positive=c["positive"], length=c["length"], seed=c["seed"], skip_first=follow), name, fin)
            t = time.time()
            o = r.light("clip", make, True)
            r.speed("video/" + S["way"], (time.time() - t) / (S["steps"] * S["width"] * S["height"] / 1048576 * c["length"]))
            mid = self.eng.get(o["가운데 장면"][0])
            if png.flat(mid):
                raise why.Why("model", "검거나 한 색뿐인 영상이 나왔습니다. 모델과 VAE 가 맞지 않거나 이 그래픽카드가 그 정밀도를 다루지 못할 때 그렇습니다", "다른 판(fp16 · Q8)을 고르면 됩니다")
            r.look(mid)
            r.j["preview"] = r.step(f"{r.j['id']}_clip{c['n']}", mid)
            last = {"item": o["끝 장면"][0]}
            ref = ref or {"item": o["가운데 장면"][0]}
            clips.append({"n": c["n"], "file": o["컷"][0], "frames": c["length"] - (1 if follow else 0), "mid": mid, "cut": c})
        far = [c for c in clips if c.get("raw")]
        clips, everyone = [c for c in clips if not c.get("raw")], clips
        after = [k for k in S["stages"] if k in ("smooth", "enlarge", "steady", "grain")]
        after = after if clips else []
        if after:
            self.eng.free()      # 영상 모델을 내리고 마무리 도구만
        fps, w, h = S["row"]["fps"], S["width"], S["height"]
        for k in after:
            many = len(clips) > 1
            f2, w2, h2 = fps, w, h
            try:
                done = []
                for c in clips:
                    r.stage(k, f"{c['n']}/{len(clips)}" if many else "")
                    name, n = self.eng.name(c["file"]), c["frames"]
                    if k == "smooth":
                        z = S["smooth"]
                        wf, n, f2, title = video.smooth(name, fps, z["file"], z["times"], S["sound"]), (n - 1) * z["times"] + 1, fps * z["times"], "채운 영상"
                    elif k == "enlarge":
                        z = S["enlarge"]
                        wf, w2, h2, title = video.enlarge(name, fps, z["width"], z["height"], z, S["seed"], S["sound"]), z["width"], z["height"], "키운 영상"
                    elif k == "steady":
                        z = S["steady"]
                        wf, title = video.steady(name, fps, z["flow"], self.name(ref) if len(everyone) > 1 else "", z["strength"], z["color"], S["sound"]), "맞춘 영상"
                    else:
                        wf, title = video.finish(name, fps, w, h, n, S["finish"], S["seed"] + c["n"], S["sound"]), "마무리"
                    done.append(dict(c, file=r.play(k, wf)[title][0], frames=n))
                clips, fps, w, h = done, f2, w2, h2
                self.eng.free() if k == "enlarge" else None
            except why.Why as e:
                if e.code in ("guard", "engine"):
                    raise
                r.note(f"{plan.STAGE[k]} 단계를 건너뛰었습니다: {e.text}")
        if not clips:      # 모두 바깥 컷이면 첫 컷의 크기로. 섞였으면 우리 컷에 맞춘다
            w, h = dims_of(far[0]["raw"]) or (w, h)
        rows = sorted([*clips, *far], key=lambda c: c["n"])
        raws = [c.get("raw") or self.eng.get(c["file"]) for c in rows]
        secs = [c["cut"]["seconds"] if c.get("raw") else c["frames"] / fps for c in rows]
        whole = raws[0]
        if len(raws) > 1:
            r.stage("join")
            whole = join(self.kit.ffmpeg(), raws, (w, h, fps) if far else None)
            if not whole:
                r.note("컷을 이을 수 없어 컷마다 따로 담았습니다. 작업대에서 이으면 됩니다")
        base = {"fps": fps, "sound": S["sound"]}
        if whole:
            r.put(whole, ".mp4", w, h, S["seed"], poster=rows[0].get("mid"), seconds=round(sum(secs), 2), positive=" / ".join(c["positive"] for c in S["cuts"]), **base, **self.who(rows[0], S) if len(rows) == 1 else {})
        if len(raws) > 1:      # 컷마다도 따로 담아 작업대의 재료로 쓴다
            for c, b, sec in zip(rows, raws, secs):
                r.put(b, ".mp4", w, h, c["cut"]["seed"], poster=c.get("mid"), seconds=round(sec, 2), positive=c["cut"]["positive"], cut=c["n"], name=f"{S['preset_name']} 컷{c['n']}", **base, **self.who(c, S))

    @staticmethod
    def who(c, S) -> dict:
        """바깥 도구로 만든 컷이면 어디서 만들었는지."""
        m = c.get("made")
        return {"tool": c["cut"]["tool"], "service": m.get("service") or c["cut"]["tool"], "model": m.get("model") or S["model"]["title"], "model_key": "", "credit": m.get("credit")} if m else {}

    def name(self, x) -> str:
        """장면 하나 → 그림 엔진이 읽을 이름."""
        if not x:
            return ""
        if not x.get("name"):
            x["name"] = self.eng.name(x["item"]) if x.get("item") else self.r.upload(x["path"]) if x.get("path") else self.eng.put(x["raw"])
        return x["name"]

    def raw(self, x) -> bytes:
        if x.get("path"):
            with open(x["path"], "rb") as f:
                return f.read()
        return x.get("raw") or self.eng.get(x["item"])

    def outside(self, c, image) -> dict:
        """컷 하나를 바깥 도구로. 첫 장면이 있으면 그 그림에서 시작한다."""
        r, o, path = self.r, self.kit.studio.outside, ""
        if image:
            path = image.get("path") or os.path.join(self.box_dir(), f"{r.j['id']}_start{c['n']}.png")
            if not image.get("path"):
                with open(path, "wb") as f:
                    f.write(self.raw(image))
        try:
            made = o.make(dict(plan._out_cut(self.S, c), image=path, end=self.S.get("end") or ""), r.stop, lambda t: r.j.update(stage_label=str(t)) or r.box.tell(r.j))
        except why.Why:
            raise
        except Exception as e:  # noqa
            if r.stop.is_set():
                raise why.Stop() from None
            raise why.Why("engine", f"{c['tool']} 에서 멈췄습니다: {str(e)[:160] or type(e).__name__}", "다시 만들거나 이 PC 로 바꾸면 됩니다") from None
        if r.stop.is_set():
            raise why.Stop()
        with open(made["path"], "rb") as f:
            b = f.read()
        ff = self.kit.ffmpeg()
        head, tail = frame(ff, made["path"], False), frame(ff, made["path"], True)
        return {"n": c["n"], "raw": b, "frames": 0, "mid": head, "cut": c, "made": made, "tail": {"raw": tail} if tail else {}}

    def box_dir(self) -> str:
        return self.r.box.steps

    def still(self) -> dict:
        """그림 모델로 첫 사진을 만들어 결과에도 담고, 영상 모델에게 자리를 비워 준다."""
        r = self.r
        S = self.kit.studio.plan_still(self.S["still"], self.S["seed"])
        sub = Run(r.box, dict(r.j, S=S, stage="", results=r.j["results"], notes=r.j["notes"], fixes=r.j["fixes"], times=r.j["times"]), r.stop)
        sub.nodes, sub.stage, sub.hear, sub.quiet = r.nodes, lambda k, extra="": None, r.hear, True
        raw, name, w, h = sub.photo(0, keep=False)
        sub.j["kind"] = "image"
        sub.put(raw, ".png", w, h, S["seed"], name=S["preset_name"] + " 첫 사진")
        r.j["preview"] = r.j["results"][-1]["url"]
        self.eng.free()
        return {"raw": raw}


def _ff(cmd, cwd=None):
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    return subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=1800, **kw)


def frame(ffmpeg, path, last) -> bytes:
    """영상의 첫 장면이나 끝 장면(PNG)."""
    if not ffmpeg:
        return b""
    try:
        where = ["-sseof", "-0.6", "-i", path, "-update", "1"] if last else ["-i", path, "-frames:v", "1"]
        d = tempfile.mkdtemp(prefix="studio_")
        try:
            _ff([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *where, os.path.join(d, "f.png")])
            with open(os.path.join(d, "f.png"), "rb") as f:
                return f.read()
        finally:
            shutil.rmtree(d, ignore_errors=True)
    except (OSError, subprocess.SubprocessError):
        return b""


def dims_of(raw):
    """MP4 의 크기(영상 트랙 tkhd)."""
    i = 0
    while (i := raw.find(b"tkhd", i + 1)) > 0:
        n = 84 if raw[i + 4] == 0 else 96
        w, h = struct.unpack(">II", raw[i + n - 4:i + n + 4]) if len(raw) > i + n + 4 else (0, 0)
        if w >> 16 and h >> 16:
            return w >> 16, h >> 16
    return None


def join(ffmpeg, raws, same=None) -> bytes:
    """컷 잇기. 한 엔진에서 나온 컷은 다시 풀지 않고 잇는다. same = (너비, 높이, 빠르기) 를 주면 저마다 다른 컷을 그 규격으로 맞춘 뒤 잇는다. 안 되면 빈 것."""
    if not ffmpeg:
        return b""
    d = tempfile.mkdtemp(prefix="studio_")
    try:
        with open(os.path.join(d, "list.txt"), "w", encoding="utf-8") as f:
            for n, b in enumerate(raws):
                with open(os.path.join(d, f"{n}.mp4"), "wb") as h:
                    h.write(b)
                if same:
                    w, h2, fps = same
                    loud = b"Audio:" in _ff([ffmpeg, "-hide_banner", "-i", f"{n}.mp4"], d).stderr
                    quiet = [] if loud else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest"]
                    p = _ff([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", f"{n}.mp4", *quiet, "-map", "0:v:0", "-map", "0:a:0" if loud else "1:a:0", "-vf", f"scale={w}:{h2}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h2},setsar=1,fps={fps},format=yuv420p",
                             "-c:v", "libx264", "-crf", "14", "-preset", "medium", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", f"s{n}.mp4"], d)
                    if p.returncode:
                        return b""
                f.write(f"file '{'s' if same else ''}{n}.mp4'\n")
        p = _ff([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "-map_metadata", "-1", "-movflags", "+faststart", "out.mp4"], d)
        if p.returncode:
            return b""
        with open(os.path.join(d, "out.mp4"), "rb") as f:
            return f.read()
    except (OSError, subprocess.SubprocessError):
        return b""
    finally:
        shutil.rmtree(d, ignore_errors=True)
