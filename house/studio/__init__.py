# -*- coding: utf-8 -*-
"""사진관 — 사진과 영상을 만드는 엔진. 화면(routes)과 두뇌(tools)가 같은 함수를 쓴다. 붙이는 법은 WIRE.md."""
from __future__ import annotations

import json
import os
import re
import threading

import flows
import kids

from . import families, guard, look_in, lora, plan, presets, results, run, shot, video, why
from .kit import Kit

SHOT = {"framing": shot.FRAMING, "facing": shot.FACING, "angle": shot.ANGLE, "lens": shot.LENS, "light": shot.LIGHT}


class Studio:
    def __init__(self, kit):
        self.kit, kit.studio = kit, self
        self.presets, self.results = presets.Presets(kit.data), results.Results(kit.out)
        self.methods = self._read("methods.json", {})
        self.jobs = run.Jobs(kit, self.results)
        self.jobs.on_done = self._thumb

    # ---------------------------------------------------------------- 작은 장부
    def _path(self, n):
        return os.path.join(self.kit.data, n)

    def _read(self, n, d):
        try:
            with open(self._path(n), encoding="utf-8") as f:
                o = json.load(f)
            return o if isinstance(o, type(d)) else d
        except (OSError, ValueError):
            return d

    def _write(self, n, o):
        with open(self._path(n) + ".tmp", "w", encoding="utf-8") as f:
            json.dump(o, f, ensure_ascii=False, indent=1)
        os.replace(self._path(n) + ".tmp", self._path(n))

    def put_methods(self, o) -> dict:
        """만드는 법 책장이 주는 값 칸. {image:{families:{계열:{cfg,guidance,steps_x,sampler,scheduler}},presets:{프리셋:{계열:{…}}}}, video:{families:{줄:{…}},presets:{…}}}. 계열 표의 값 위에 덮인다."""
        ok = {"steps", "steps_x", "cfg", "guidance", "sampler", "scheduler", "shift", "area", "fps", "best", "longest"}
        clean = {}
        for side in ("image", "video"):
            for part in ("families", "presets"):
                for k, v in (((o or {}).get(side) or {}).get(part) or {}).items():
                    if isinstance(v, dict):
                        rows = {a: {x: y for x, y in b.items() if x in ok} for a, b in v.items() if isinstance(b, dict)} if part == "presets" else {x: y for x, y in v.items() if x in ok}
                        clean.setdefault(side, {}).setdefault(part, {})[str(k)] = rows
        self.methods = clean
        self._write("methods.json", clean)
        return clean

    # ---------------------------------------------------------------- 프리셋
    def _thumb(self, j):
        """프리셋의 얼굴 = 그 프리셋으로 만든 마지막 결과."""
        x = next((r for r in j["results"] if r["kind"] == "image"), None) or next((r for r in j["results"] if r.get("poster")), None)
        if j["state"] == "done" and x and not j["S"].get("custom"):
            t = self._read("thumbs.json", {})
            t[j["preset"]] = x.get("poster") or x["url"]
            self._write("thumbs.json", t)

    def preset_view(self, i, full=False, model=None) -> dict:
        p, t = self.presets.get(i), self._read("thumbs.json", {})
        ex = p.get("exact") or {}
        out = {"id": i, "name": p["name"], "say": p.get("say") or "", "for": p.get("for") or "image", "builtin": p["builtin"], "thumb": ex.get("thumb") or t.get(i) or "", "family": (ex.get("model") or {}).get("family") or "", "quality": p.get("quality") or "standard", "shot": p.get("shot") or {},
               "loras": p.get("loras") or [], "want_loras": [{"kind": k, "label": lora.KINDS[k], "strength": v} for k, v in p.get("lora_kinds") or []], "versions": self.presets.versions(i), "version": p["version"], "needs": self.lacks(p, model), "stages": self.stage_view(p)}
        if p.get("graph"):
            out["check"] = {k: p["graph"].get(k) for k in ("unknown", "risky", "looked")}
            out["trusted"] = p.get("trusted") == p["graph"].get("hash")
        return dict(out, body={k: v for k, v in p.items() if k in presets.KEYS and k != "graph"}) if full else out

    @staticmethod
    def stage_view(p) -> dict:
        st = p.get("stages") or {}
        return {q: [k for k, s in st.items() if plan.on(s, q)] for q in plan.Q}

    def lacks(self, p, model=None) -> list:
        """이 프리셋이 지금 바로 못 도는 까닭(모자란 것)."""
        out, ex = [], p.get("exact") or {}
        kind = "video" if p.get("for") == "video" else "image"
        keys = {x["key"]: x for x in self.kit.shelf()} if model is None else model
        if p.get("graph"):
            return [f"부품 {n}" for n in p["graph"].get("unknown") or []]
        m = (ex.get("model") or {}).get("key")
        if m and m not in keys:
            out.append("모델 " + str(ex["model"].get("title") or m))
        elif not any(x["kind"] == kind for x in keys.values()):
            out.append("영상 모델" if kind == "video" else "그림 모델")
        return out + ["LoRA " + str(x.get("name")) for x in p.get("loras") or [] if x.get("key") and x["key"] not in keys]

    def preset_list(self) -> list:
        keys = {x["key"]: x for x in self.kit.shelf()}
        return [self.preset_view(i, model=keys) for i in self.presets.ids()]

    def save(self, job, name="") -> dict:
        """「이 설정 그대로 저장해」."""
        j = self.jobs.get(job)
        if not j["results"]:
            raise ValueError("다 만든 것만 저장할 수 있습니다")
        S, x = j["S"], j["results"][0]
        rec = self.results.get(x["id"]) or {}
        base = self.presets.get(j["preset"])
        guard.texts(name)
        body = presets.merge(base, {"for": "video" if S.get("movie") else "image", "kind": S["kind"], "quality": S["quality"], "shot": S["shot"], "prompt": S["said"], "negative": j["req"].get("negative") or base.get("negative") or "", "loras": [{"key": y["key"], "name": y["name"], "strength": y["model"], "clip": y["clip"]} for y in S["loras"]]})
        for k in ("face", "hands"):
            if (j["req"].get("fix") or {}).get(k) is not None:
                body["stages"][k] = {**(body["stages"].get(k) or {}), "on": "fast" if S.get(k) else "never", **({"denoise": S[k]["denoise"]} if S.get(k) else {})}
        if S.get("upscale") and not base["stages"].get("upscale"):
            body["stages"]["upscale"] = {"on": "fast", "scale": 2, "mix": S["upscale"]["mix"]}
        if j["req"].get("finish"):
            body["stages"]["finish"] = {**(body["stages"].get("finish") or {}), **j["req"]["finish"]}
        if S.get("movie"):
            body["cuts"] = [{k: c[k] for k in ("seconds", "motion", "camera")} for c in S["cuts"]]
        body["seed"] = x["seed"]
        body["base"] = j["preset"] if base["builtin"] else base.get("base") or ""
        body["exact"] = {"model": {"key": S["model"]["key"], "title": S["model"]["title"], "family": S["family"], "size": S["model"]["size"], "sha256": ""}, "lora_files": [{"key": y["key"], "sha256": ""} for y in S["loras"]], "parts": S["parts"], "positive": S.get("positive") or rec.get("positive") or "", "negative": S["negative"], "seed": x["seed"],
                         "values": {k: S.get(k) for k in ("width", "height", "steps", "cfg", "guidance", "sampler", "scheduler", "shift", "refine", "face", "hands", "upscale", "finish", "smooth", "enlarge", "steady") if S.get(k) not in (None, "")}, "graphs": rec.get("graphs") or {}, "nodes": rec.get("nodes") or {}, "engine": rec.get("engine") or "", "thumb": x.get("poster") or x["url"],
                         "result": x["id"]}
        p = self.presets.new(body, name or f"{S['preset_name']} · {S['said'][:20]}".strip(" ·"))
        threading.Thread(target=self._prints, args=(p["id"], S), daemon=True).start()
        self.kit.emit({"presets": True})
        return self.preset_view(p["id"])

    def _prints(self, i, S):
        """모델과 LoRA 의 지문(SHA256). 큰 파일이라 뒤에서 천천히. 한 번 잰 것은 다시 재지 않는다."""
        import conf
        cm, book = conf.old("child_mark"), self._read("prints.json", {})

        def of(path):
            try:
                s = os.stat(path)
            except OSError:
                return ""
            k = f"{path}|{s.st_size}|{s.st_mtime_ns}"
            if k not in book:
                book[k] = cm.sha256(path)
                self._write("prints.json", book)
            return book[k]
        try:
            m, ls = of(S["model"]["path"]), {y["key"]: of(y["path"]) for y in S["loras"]}

            def fill(p):
                p["exact"]["model"]["sha256"] = m
                for y in p["exact"]["lora_files"]:
                    y["sha256"] = ls.get(y["key"], "")
            self.presets.touch(i, fill)
        except (OSError, ValueError, KeyError):
            pass

    def bring(self, o, name="") -> dict:
        """프리셋 꾸러미 · ComfyUI 작업 틀(json · PNG)을 들인다. 살핀 결과를 함께 돌려주고 돌리지는 않는다."""
        guard.texts(name)
        if isinstance(o, dict) and o.get("studio_preset"):
            p = self.presets.take(o)
            if p.get("graph"):
                self._recheck(p)
            return self.preset_view(p["id"])
        c = look_in.check(o, self.kit.engine.nodes())
        for m in c["models"]:
            guard.model(m)
        p = self.presets.new({"for": "image", "kind": "person", "graph": c, "stages": {}}, name or "가져온 작업 틀")
        self.kit.emit({"presets": True})
        return self.preset_view(p["id"])

    def _recheck(self, p) -> dict:
        c = look_in.check(p["graph"]["wf"], self.kit.engine.nodes())
        self.presets.touch(p["id"], lambda q: q.update(graph=c))
        return c

    # ---------------------------------------------------------------- 고를 수 있는 것
    def options(self, q=None) -> dict:
        q = q or {}
        nodes = self.kit.engine.nodes()
        out = {"quality": [{"id": k, "label": v} for k, v in plan.Q_KO.items()], "ratio": list(shot.RATIO), "notes": [], "family": "", "model": None, "shot": {k: [{"id": a, "label": b[0]} for a, b in t.items()] for k, t in SHOT.items()},
               "motion": [{"id": k, "label": v[0]} for k, v in video.MOTIONS.items()], "camera": [{"id": k, "label": v[0]} for k, v in video.CAMERAS.items()], "engine": bool(nodes), "memory": plan.room(self.kit), "favorites": self._read("favorites.json", [])}
        r, two = None, False
        try:
            x = plan.pick_model(self.kit, q.get("model"), "image")
            e = self.kit.entry(x)
            out["model"] = {"id": x["id"], "name": x["name"], "family": e["family"], "size": x["size"], "thumb": x["thumb"]}
            out["family"] = e["family"]
            if families.ready(e["family"]):
                r = families.row(e)
                two = r["lora_clip"]
                try:
                    plan.needs(self.kit, {"row": r, "model": {"folder": e["folder"], "whole": e["whole"]}})
                except why.Why as w:
                    out["notes"].append(w.text)
            else:
                out["notes"].append("이 모델 계열은 아직 사진관의 작업 틀이 없습니다")
        except why.Why as w:
            out["notes"].append(w.text)
        face, hand = plan.finder(self.kit, "face", nodes), plan.finder(self.kit, "hand", nodes)
        out["can"] = {"negative": bool(r and r["cfg"] > 1), "guidance": bool(r and r["guidance"]), "person": bool(r and families.ref_file(r, self.kit.have)), **{k: bool(r and families.control_file(r, self.kit.have, k)) for k in ("pose", "depth", "canny")},
                      "face": bool(face), "hands": bool(hand), "upscale_model": plan.upscaler(self.kit), "lora_clip": two}
        out["values"] = {k: r[k] for k in ("cfg", "guidance", "sampler", "scheduler")} | {"steps": dict(zip(plan.Q, r["steps"]))} if r else {}
        out["models"] = [{"id": x["id"], "name": x["name"], "family": x["base"], "kind": x["kind"], "size": x["size"], "thumb": x["thumb"], "ready": families.ready(x["base"]) if x["kind"] == "image" else x["base"] in video.VIDEO_FAMS} for x in self.kit.shelf() if x["kind"] in ("image", "video")]
        vfam = ""
        try:
            x = plan.pick_model(self.kit, q.get("video"), "video")
            e = self.kit.entry(x)
            v = video.row(e)
            vfam = e["family"]
            tool = video.helpers(self.kit.have, nodes)
            out["video"] = {"id": x["id"], "name": x["name"], "family": vfam, "way": v["way"], "from_image": v["i2v"], "from_text": v["t2v"], "sound": v["sound"], "best_seconds": v["best"], "longest_seconds": round((v["longest"] - 1) / v["fps"], 1), "smooth": bool(tool["smooth"]), "enlarge": tool["enlarge"]["way"], "steady": bool(tool["flow"])}
        except (why.Why, video.Need):
            out["video"] = None
        ls = [x for x in self.kit.shelf() if x["kind"] == "lora"]
        out["loras"] = [lora.view(x, vfam if self.kit.video(x["base"]) else out["family"], two) | {"for": "video" if self.kit.video(x["base"]) else "image"} for x in ls]
        out["lora_kinds"] = lora.KINDS
        return out

    # ---------------------------------------------------------------- 만들기
    def _plan(self, req) -> dict:
        req = dict(req or {})
        if req.get("preset"):
            p = self.presets.get(self.presets.find(req["preset"]), req.get("version"))
            if p.get("graph"):
                return self._custom(p, req)
            if p.get("for") == "video" and req.get("_side") != "image":
                req["_side"] = "video"
        return (plan.movie if req.get("_side") == "video" else plan.image)(self.kit, self.presets, req, self.methods)

    def plan_still(self, s, seed) -> dict:
        """영상의 첫 사진 계획."""
        return plan.image(self.kit, self.presets, {**s, "seed": seed, "count": 1}, self.methods)

    def _custom(self, p, req) -> dict:
        """가져온 작업 틀. 모르는 부품이 있으면 못 돌고, 코드를 돌리는 부품이 있으면 주인이 한 번 눌러야 돈다."""
        c = p["graph"]
        if not c.get("looked") and self.kit.engine.nodes():
            c = self._recheck(p)
        if c["unknown"]:
            raise why.Why("node", "이 작업 틀에 필요한 부품이 그림 엔진에 없습니다: " + ", ".join(c["unknown"][:6]), "그림 엔진 준비에서 그 부품을 넣으면 됩니다. 넣는 것은 주인이 누를 때만 합니다", c["unknown"])
        if c["risky"] and p.get("trusted") != c["hash"]:
            if not req.get("trust"):
                raise why.Why("flow", "코드를 돌리거나 바깥과 이어지는 부품이 들어 있습니다: " + ", ".join(f"{x['node']}({x['why']})" for x in c["risky"][:5]), "그래도 돌리려면 한 번 더 누르면 됩니다", [x["node"] for x in c["risky"]])
            self.presets.touch(p["id"], lambda q: q.update(trusted=c["hash"]))
        said = str(req.get("prompt") or p.get("prompt") or "").strip()
        guard.texts(said)
        guard.texts(req.get("negative"))
        wf = c["wf"]
        if said:
            try:
                wf = flows.adopt(wf, "", "", [])
            except flows.Need as e:
                raise why.Why("flow", str(e)) from None
        img = self.kit.file(req.get("image")) if req.get("image") else ""
        if any(n["class_type"] == "LoadImage" and n["inputs"].get("image") == flows.I for n in wf.values()) and not img:
            raise why.Why("file", "이 작업 틀은 그림이 하나 있어야 합니다", "그림을 붙이면 됩니다")
        seed = int(req["seed"]) if str(req.get("seed") if req.get("seed") is not None else "").isdigit() else plan.secrets.randbelow(1 << 48)
        m = plan.room(self.kit)
        return {"custom": wf, "custom_image": img, "preset": p["id"], "preset_name": p["name"], "quality": "standard", "stages": ["graph"], "count": 1, "notes": [], "said": said, "positive": said, "negative": str(req.get("negative") or ""), "seconds": 60, "seed": seed, "model": {"key": "", "title": ", ".join(c["models"][:2]) or p["name"], "size": 0, "path": ""},
                "row": {"kind": ""}, "family": "", "kind": "person", "shot": {}, "loras": [], "steps": 0, "cfg": 0, "sampler": "", "scheduler": "", "out": [0, 0], "width": 0, "height": 0, "memory": {"peak": 0}, "room": m, "want_loras": [], "parts": {}}

    def plan(self, req) -> dict:
        return plan.view(self._plan(req))

    def make(self, req, pair="") -> dict:
        S = self._plan(req)
        return self.jobs.add(S, {k: v for k, v in req.items() if k != "trust"}, pair)

    def video(self, req) -> dict:
        return self.make({**req, "_side": "video"})

    def again(self, job, change, pair=False) -> dict:
        """앞 작업에서 말한 것만 바꿔 같은 Seed 로."""
        j = self.jobs.get(job)
        change = {k: v for k, v in (change or {}).items() if v is not None}
        req = dict(j["req"])
        for k, v in change.items():
            req[k] = {**(req.get(k) or {}), **v} if isinstance(v, dict) and isinstance(req.get(k) or {}, dict) else v
        if j["kind"] == "image" and "model" not in change and j["S"]["model"].get("id"):
            req["model"] = j["S"]["model"]["id"]
        if "loras" not in change and "model" not in change:
            req["loras"] = [{"id": x["id"], "name": x["name"], "strength": x["model"], "clip": x["clip"]} for x in j["S"]["loras"]]
        if "seed" not in change:
            req["seed"] = j["S"]["seed"]
        if pair:
            req["count"] = 1
        return self.make(req, j["id"] if pair else "")

    def compare(self, job, change=None) -> dict:
        """같은 Seed 전후 비교. 바꿀 것을 말하지 않으면 LoRA 없이 만들어 견준다(LoRA 가 없던 작업이면 얼굴·손 보정 없이)."""
        j = self.jobs.get(job)
        return self.again(j["id"], change or ({"loras": []} if j["S"]["loras"] else {"fix": {"face": 0, "hands": 0}}), True)

    def result_view(self, o) -> dict:
        out = {k: o.get(k) for k in ("id", "day", "created", "kind", "tool", "service", "model", "prompt", "positive", "negative", "seed", "width", "height", "seconds", "fps", "cut", "steps", "cfg", "sampler", "scheduler", "preset", "preset_name", "quality", "shot", "loras", "job", "elapsed")}
        return dict(out, name=o["file"], url=self.kit.media(o["path"], o["file"]))

    def favorite(self, b) -> list:
        """자주 쓰는 LoRA 조합."""
        rows = self._read("favorites.json", [])
        if b.get("drop"):
            rows = [x for x in rows if x["name"] != b["drop"]]
        else:
            guard.texts(b.get("name"), *[x.get("name") for x in b.get("loras") or []])
            n = str(b.get("name") or "").strip()[:60]
            if not n or not b.get("loras"):
                raise ValueError("조합의 이름과 LoRA 를 함께 보내면 됩니다")
            rows = [x for x in rows if x["name"] != n] + [{"name": n, "loras": [{k: x.get(k) for k in ("id", "key", "name", "strength", "clip", "words") if x.get(k) is not None} for x in b["loras"][:12]]}]
        self._write("favorites.json", rows)
        return rows

    def close(self):
        self.jobs.close()


# ---------------------------------------------------------------- 집에 붙는 두 곳
_lock = threading.Lock()


def of(app) -> Studio:
    """집 하나에 사진관 하나."""
    with _lock:
        if getattr(app, "_studio", None) is None:
            app._studio = Studio(Kit(app))
        return app._studio


def routes(how, path, body, app, query=None):
    """/api/studio 아래의 길. path = "presets/01-…/export" 꼴(앞의 /api/studio/ 는 떼도 되고 안 떼도 된다). 답은 dict·list, 없는 길이면 None.
    까닭이 있어 못 하는 것은 {ok:false, why:{kind,text,fix}} 로 돌려준다(던지지 않는다)."""
    p = [x for x in re.sub(r"^/?(?:api/)?studio/?", "", str(path or "")).split("/") if x]
    s, b, q = of(app), body or {}, query or {}
    try:
        return _route(s, how, p, b, q)
    except Exception as e:  # noqa
        w = why.of(e)
        if w.code == "etc" and not isinstance(e, why.Why):
            raise
        return {"ok": False, "error": w.text, "why": w.view()}


def _route(s, how, p, b, q):
    w, i, do = (p + ["", "", ""])[:3]
    if w == "presets":
        if not i:
            if how != "POST":
                return s.preset_list()
            x = s.presets.copy(s.presets.find(b["from"]), str(b.get("name") or "")) if b.get("from") else s.presets.new(b, str(b.get("name") or ""))
            return {"ok": True, "preset": s.preset_view(x["id"])}
        if i == "import" and how == "POST":
            o = b.get("data") or b.get("bundle") or b
            path = s.kit.file(b.get("file")) if b.get("file") else ""
            if path:
                with open(path, "rb") as f:
                    raw = f.read(64 << 20)
                try:
                    o = flows.from_png(raw) if raw[:4] == b"\x89PNG" else json.loads(raw.decode("utf-8-sig"))
                except ValueError:
                    o = None
                if not o:
                    raise ValueError("이 파일에는 작업 틀이나 프리셋이 들어 있지 않습니다")
            return {"ok": True, "preset": s.bring(o, str(b.get("name") or ""))}
        if do == "restore" and how == "POST":
            s.presets.restore(i, b.get("version"))
        elif do == "export":
            return s.presets.export(i)
        elif do:
            return None
        elif how == "PATCH":
            i = s.presets.patch(i, b)["id"]
        elif how == "DELETE":
            return {"ok": s.presets.drop(i)}
        elif how == "GET":
            if q.get("version"):
                return s.presets.get(i, q["version"])
            return s.preset_view(i, True)
        return {"ok": True, "preset": s.preset_view(i, True)}
    if w == "options":
        return s.options(q)
    if w == "plan" and how == "POST":
        return dict(s.plan(b), ok=True)
    if w in ("make", "video") and how == "POST":
        j = s.video(b) if w == "video" else s.make(b)
        return {"ok": True, "job": j["id"], "view": j}
    if w == "jobs":
        if not i:
            return s.jobs.list()
        if do == "stop" and how == "POST":
            return {"ok": s.jobs.stop(i)}
        return s.jobs.view(s.jobs.get(i))
    if w in ("compare", "change") and how == "POST":
        j = s.compare(b.get("job"), b.get("change")) if w == "compare" else s.again(b.get("job"), b.get("change") or {})
        return {"ok": True, "job": j["id"], "view": j}
    if w == "save" and how == "POST":
        return {"ok": True, "preset": s.save(b.get("job"), str(b.get("name") or ""))}
    if w == "results":
        if i:
            o = s.results.get(i)
            return dict(s.result_view(o), record={k: v for k, v in o.items() if k != "path"}) if o else None
        return {"days": s.results.days(), "items": [s.result_view(o) for o in s.results.list(q.get("day") or "")]}
    if w == "open" and how == "POST":
        o = s.results.get(b.get("id"))
        path = o["path"] if o else os.path.join(s.results.root, "x")
        return {"ok": s.kit.open(path), "folder": os.path.dirname(path)}
    if w == "loras":
        if i == "favorites":
            return {"ok": True, "favorites": s.favorite(b)} if how == "POST" else s._read("favorites.json", [])
        if i == "check" and how == "POST":      # 겹침 살피기
            e = s.options({"model": b.get("model")})
            got, words, notes = plan.pick_loras(s.kit, b.get("loras") or [], e["family"], {"lora_clip": e["can"]["lora_clip"]}, {})
            return {"ok": True, "loras": [{k: x[k] for k in ("id", "name", "model", "clip", "kind")} for x in got], "words": words, "notes": notes}
    if w == "methods":
        return {"ok": True, "methods": s.put_methods(b)} if how in ("POST", "PUT") else s.methods
    return None


def tools(app=None) -> dict:
    """두뇌 도구 여섯. home.tools 와 같은 꼴 {이름: {label, desc, schema, run(args, turn)}}. app 을 안 주면 설명만(run 은 없음)."""
    S, N, B, A, O = {"type": "string"}, {"type": "number"}, {"type": "boolean"}, {"type": "array"}, {"type": "object"}
    pick = lambda t: {"type": "string", "enum": list(t)}      # noqa: E731
    shots = {"type": "object", "properties": {**{k: pick(t) for k, t in SHOT.items()}, "ratio": S}}
    common = {"preset": S, "prompt": S, "negative": S, "quality": pick(plan.Q), "shot": shots, "loras": {"type": "array", "items": {"type": "object", "properties": {"name": S, "strength": N, "clip": N}}}, "seed": N, "model": S, "fix": {"type": "object", "properties": {"face": N, "hands": N}}, "count": N}
    wait = "바로 시작하고 뒤에서 돈다. 다 되면 화면에 저절로 뜬다. 기다리지 말고 답해도 된다"
    s = of(app) if app is not None else None

    def told(j) -> dict:
        n = plan.STAGE
        t = f"만들기를 시작했다(작업 {j['id']}, {j['preset_name']}, {plan.Q_KO[j['quality']]}, {j['model']}, 약 {max(1, round(j['seconds'] / 60))}분, 단계: " + " → ".join(n[x["id"]] for x in j["stages"]) + "). " + wait + "." + ("\n알릴 것: " + " / ".join(j["notes"]) if j["notes"] else "")
        return {"ok": True, "text": t, "summary": f"{j['preset_name']} 만드는 중", "studio_job": j["id"]}

    def safe(fn):
        def go(a, turn):
            try:
                if kids.sexual_minor((turn or {}).get("text"), 80):
                    raise guard.No()
                r = fn(a or {}, turn or {})
                return r if isinstance(r, dict) else {"ok": True, "text": str(r)}
            except Exception as e:  # noqa
                w = why.of(e)
                if w.code == "etc" and not isinstance(e, why.Why):
                    raise
                return {"ok": False, "text": w.text if w.code == "guard" else f"[{why.KINDS[w.code]}] {w.text}. {w.fix}".strip(), "summary": w.text}
        return go

    def near(a, turn, key):
        """「이 사진」: 말로만 가리킨 그림은 이번 대화의 마지막 그림."""
        if a.get(key) in (None, "", "last", "이 사진", "방금") and turn.get("images"):
            a[key] = os.path.basename(turn["images"][-1])
            s.kit.media(turn["images"][-1])
        return a

    def make(a, turn):
        refs = [near({"file": x.get("file"), **x}, turn, "file") for x in a.get("refs") or [] if isinstance(x, dict)]
        heard = {k: v for k, v in shot.hear(turn.get("text")).items() if k != "quality"}
        return told(s.make({**a, "refs": refs, "shot": {**heard, **(a.get("shot") or {})}}))

    def change(a, turn):
        return told(s.again(a.get("job"), {k: v for k, v in a.items() if k != "job"}))

    def save(a, turn):
        p = s.save(a.get("job"), str(a.get("name") or ""))
        return {"text": f"「{p['name']}」 프리셋으로 저장했다(모델 · LoRA · 글 · Seed · 값 · 작업 틀까지 그대로).", "summary": p["name"]}

    def listing(a, turn):
        if a.get("rename") and a.get("name"):
            i = s.presets.find(a["name"])
            return "이름을 바꿨다: " + s.presets.patch(i, {"name": a["rename"]})["name"]
        if a.get("restore") and a.get("name"):
            i = s.presets.find(a["name"])
            v = s.presets.versions(i)
            if len(v) < 2 and a["restore"] is True:
                return {"ok": False, "text": "되돌릴 앞 판이 없다"}
            s.presets.restore(i, v[1]["version"] if a["restore"] is True else a["restore"])
            return "앞 판으로 되돌렸다"
        if a.get("remove") and a.get("name"):
            return {"ok": s.presets.drop(s.presets.find(a["name"])), "text": "휴지통 자리로 옮겼다"}
        rows = s.preset_list()
        return {"text": "\n".join(f"- {p['name']} ({p['id']}) {p['say']}" + (" · 영상" if p["for"] == "video" else "") + (" · 내 것" if not p["builtin"] else "") + (" · 모자람: " + ", ".join(p["needs"]) if p["needs"] else "") for p in rows), "summary": f"프리셋 {len(rows)}개"}

    def film(a, turn):
        if a.get("image") or turn.get("images") and a.get("from_text") is not True:
            a = near(dict(a), turn, "image")
        a = dict(a)
        h = video.hear(turn.get("text"))
        for k in ("motion", "camera"):
            if not a.get(k) and h.get(k) and not a.get("cuts"):
                a[k] = h[k]
        return told(s.video(a))

    def compare(a, turn):
        return told(s.compare(a.get("job"), a.get("change")))
    rows = (
        ("studio_make", "사진관", "사진을 만든다(전문 촬영 결). prompt 는 찍을 사람·옷·장소를 영어로 자세히. preset 은 studio_presets 의 이름. shot 은 말한 것만 넣는다(framing full 전신 knee 무릎 위 half 상반신 close 얼굴). quality fast 시안 standard 보통 master 납품. fix 0 이면 끄고 1 에 가까울수록 세게. refs: [{file, kind: person|pose|depth}]. " + wait,
         {**common, "width": N, "height": N, "refs": {"type": "array", "items": {"type": "object", "properties": {"file": S, "kind": pick(("person", "pose", "depth", "canny"))}}}}, ["prompt"], make),
        ("studio_change", "사진관 고치기", "방금 만든 것에서 말한 것만 바꿔 같은 Seed 로 다시. job 을 비우면 마지막 것", {"job": S, **common, "motion": S, "camera": S, "seconds": N}, [], change),
        ("studio_save", "이 설정 저장", "「이 설정 그대로 저장해」: 만든 것의 모델·LoRA·글·Seed·값·작업 틀을 프리셋으로. job 을 비우면 마지막 것", {"job": S, "name": S}, [], save),
        ("studio_presets", "프리셋", "사진·영상 프리셋 목록. name 과 함께 rename 이름 바꾸기, restore 앞 판으로(true 나 판 번호), remove 치우기", {"name": S, "rename": S, "restore": {}, "remove": B}, [], listing),
        ("studio_video", "영상 만들기", "사진에서 영상을(사진이 없으면 첫 사진부터 스스로). motion 움직임, camera 카메라. 긴 영상은 cuts 로 컷을 나눈다: [{seconds, motion, camera, text}]. join last 앞 컷 끝 장면에서 잇기, still 같은 첫 사진에서 다시. " + wait,
         {"image": S, "preset": S, "prompt": S, "motion": pick(video.MOTIONS), "camera": pick(video.CAMERAS), "seconds": N, "quality": pick(plan.Q), "ratio": S, "cuts": {"type": "array", "items": {"type": "object", "properties": {"seconds": N, "motion": S, "camera": S, "text": S}}}, "join": pick(("last", "still")), "loras": A, "seed": N, "model": S, "sound": B}, [], film),
        ("studio_compare", "전후 비교", "같은 Seed 로 한 가지만 바꿔 전후를 나란히. change 를 비우면 LoRA(없으면 얼굴·손 보정)를 뺀 것과 견준다", {"job": S, "change": O}, [], compare))
    return {n: {"label": la, "desc": d, "schema": {"type": "object", "properties": pr, "required": rq}, "run": safe(fn) if s else None} for n, la, d, pr, rq, fn in rows}
