# -*- coding: utf-8 -*-
"""사진관 — 사진과 영상을 만드는 엔진. 화면(routes)과 두뇌(tools)가 같은 함수를 쓴다. 붙이는 법은 WIRE.md."""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time

import flows
import kids

from . import families, front, guard, look_in, lora, plan, png, presets, results, run, shot, video, why
from .kit import Kit

SHOT = {"framing": shot.FRAMING, "facing": shot.FACING, "angle": shot.ANGLE, "lens": shot.LENS, "light": shot.LIGHT}


class _Quiet:
    """견본을 찍을 때의 작업 상자: 화면의 작업 목록에는 보이지 않는다."""

    def __init__(self, jobs):
        self.kit, self.steps, self.results = jobs.kit, jobs.steps, jobs.results

    def tell(self, j):
        pass


class Studio:
    def __init__(self, kit):
        self.kit, kit.studio = kit, self
        self.presets, self.results = presets.Presets(kit.data), results.Results(kit.out)
        self.methods = self._read("methods.json", {})
        self.outside = None      # 바깥 도구 잇는 쪽이 꽂는 자리(WIRE.md 「바깥 도구」)
        self.side, self.chosen = "image", {}      # 화면이 보고 있는 쪽과 그쪽에서 고른 모델
        self.jobs = run.Jobs(kit, self.results)
        self.jobs.on_done = self._thumb
        self.sample_stop = threading.Event()
        if kit.cfg.get("start_engines", True) and (kit.cfg.get("studio") or {}).get("samples", True):
            threading.Thread(target=self._samples, daemon=True, name="samples").start()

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

    # ---------------------------------------------------------------- 프리셋 견본
    def _samples(self, wait=90.0, gap=20.0):
        """처음 켠 뒤 한가할 때, 견본이 없는 프리셋마다 한 장씩 스스로 찍어 카드의 얼굴로 쓴다. 결과물에는 담지 않는다."""
        while not self.sample_stop.wait(wait):
            i = self.sample_next() if self.idle() else ""
            got = self.sample(i) if i else None
            wait = gap if got else 600.0 if not i and self.idle() else 60.0

    def idle(self) -> bool:
        return not getattr(self.kit.app, "live", None) and not any(j["state"] in ("wait", "run") for j in list(self.jobs.jobs.values()))

    def sample_next(self) -> str:
        t, old = self._read("thumbs.json", {}), self._read("samples.json", {})
        keys = {x["key"]: x for x in self.kit.shelf()}
        for i, p in self.presets.first.items():
            if (p.get("for") or "image") == "image" and not t.get(i) and not self.lacks(p, keys):
                mark = ",".join(sorted(k for k, x in keys.items() if x["kind"] == "image"))
                if old.get(i) != mark:      # 이 모델들로 안 됐던 것은 새 모델이 들어온 뒤에만 다시
                    return i
        return ""

    def sample(self, i) -> bool:
        """견본 한 장. 말씀이 오거나 만들 일이 생기면 바로 비켜 주고 다음에 다시 한다."""
        p, stop, over = self.presets.first[i], threading.Event(), threading.Event()

        def watch():
            while not over.wait(0.5):
                if self.sample_stop.is_set() or not self.idle():
                    stop.set()
        threading.Thread(target=watch, daemon=True).start()
        try:
            who = "" if p.get("kind") == "product" else "an adult Korean woman in her thirties, fully dressed"
            S = self._plan({"preset": i, "quality": "fast", "prompt": who, "seed": 20 + sum(map(ord, i)), "count": 1, "shot": {"ratio": "4:5"}})
            j = {"id": "s" + secrets.token_hex(5), "S": S, "kind": "image", "at": 0, "stage": "", "notes": [], "results": [], "fixes": [], "times": {}, "pair": "", "preview": "", "started": time.time()}
            r = run.Run(_Quiet(self.jobs), j, stop)
            if self.kit.wake(stop, lambda t: None):
                return False
            r.nodes = self.kit.engine.nodes(True)
            raw = r.photo(0, keep=False)[0]
            r.look(raw)
            path = os.path.join(self.kit.data, "samples", i + "_" + secrets.token_hex(3) + ".png")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(png.clean(raw))
            t = self._read("thumbs.json", {})
            t.setdefault(i, self.kit.media(path))      # 그 사이 직접 찍으신 것이 있으면 그것이 먼저
            self._write("thumbs.json", t)
            self.kit.emit({"options": True, "presets": True})
            return True
        except why.Stop:
            return False
        except Exception as e:  # noqa — 견본은 없어도 되는 것이라 조용히 넘어간다
            if not stop.is_set():
                old = self._read("samples.json", {})
                old[i] = ",".join(sorted(x["key"] for x in self.kit.shelf() if x["kind"] == "image"))
                self._write("samples.json", old)
            self.kit.log("studio_sample", id=i, err=type(e).__name__)
            return False
        finally:
            over.set()
            self.kit.engine.free()

    def preset_view(self, i, full=False, model=None) -> dict:
        p, t = self.presets.get(i), self._read("thumbs.json", {})
        ex = p.get("exact") or {}
        model = {x["key"]: x for x in self.kit.shelf()} if model is None else model
        vid, vs = p.get("for") == "video", self.presets.versions(i)
        still = self.presets.first.get(p.get("still") or "") or {}
        out = {"id": i, "name": p["name"], "say": p.get("say") or "", "for": p.get("for") or "image", "builtin": p["builtin"], "thumb": ex.get("thumb") or t.get(i) or t.get(p.get("still") or "") or "", "family": (ex.get("model") or {}).get("family") or "", "quality": p.get("quality") or "standard", "shot": front.shot_out(p.get("shot")), "fix": {} if vid else front.fix_out(p), "seed": str(p.get("seed") if p.get("seed") is not None else ""),
               "loras": front.loras_out(p.get("loras"), model), "want_loras": [{"kind": k, "label": lora.KINDS[k], "strength": v} for k, v in p.get("lora_kinds") or []], "versions": vs[:0:-1], "version": p["version"], "needs": front.needs(self.lacks(p, model)), "stages": self.stage_view(p), **({"cuts": front.cuts_out(p, still), "motion": p.get("motion"), "camera": p.get("camera"), "join": p.get("join") or "last"} if vid else {})}
        if p.get("graph"):
            out["check"] = {k: p["graph"].get(k) for k in ("unknown", "risky", "looked")}
            out["trusted"] = p.get("trusted") == p["graph"].get("hash")
        return dict(out, body={k: v for k, v in p.items() if k in presets.KEYS and k != "graph"}) if full else out

    @staticmethod
    def stage_view(p) -> dict:
        st = p.get("stages") or {}
        return {q: [k for k, s in st.items() if plan.on(s, q)] for q in plan.Q}

    def lacks(self, p, keys) -> list:
        """이 프리셋이 지금 바로 못 도는 까닭(모자란 것)."""
        out, ex = [], p.get("exact") or {}
        kind = "video" if p.get("for") == "video" else "image"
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
        j = self.job(job)
        if not j["results"]:
            raise ValueError("다 만든 것만 저장할 수 있습니다")
        S, x = j["S"], j["results"][0]
        rec = self.results.get(x["id"]) or {}
        base = self.presets.get(j["preset"])
        guard.texts(name)
        body = presets.merge(base, {"for": "video" if S.get("movie") else "image", "kind": S["kind"], "quality": S["quality"], "shot": S["shot"], "prompt": S["said"], "negative": j["req"].get("negative") or base.get("negative") or "", "loras": [{"key": y["key"], "name": y["name"], "strength": y["model"], "clip": y["clip"], "words": y.get("words") or []} for y in S["loras"]]})
        for k in ("face", "hands"):
            if (j["req"].get("fix") or {}).get(k) is not None:
                body["stages"][k] = {**(body["stages"].get(k) or {}), "on": "fast" if S.get(k) else "never", **({"denoise": S[k]["denoise"]} if S.get(k) else {})}
        if S.get("upscale") and not base["stages"].get("upscale"):
            body["stages"]["upscale"] = {"on": "fast", "scale": 2, "mix": S["upscale"]["mix"]}
        if j["req"].get("finish"):
            body["stages"]["finish"] = {**(body["stages"].get("finish") or {}), **j["req"]["finish"]}
        if S.get("movie"):
            body["cuts"] = front.cuts_in(front.settings(S, j["req"])["cuts"])
        body["seed"] = x["seed"]
        body["base"] = j["preset"] if base["builtin"] else base.get("base") or ""
        body["exact"] = {"model": {"key": S["model"]["key"], "title": S["model"]["title"], "family": S["family"], "size": S["model"]["size"], "sha256": ""}, "lora_files": [{"key": y["key"], "sha256": ""} for y in S["loras"]], "parts": S["parts"], "positive": S.get("positive") or rec.get("positive") or "", "negative": S["negative"], "seed": x["seed"],
                         "values": {k: S.get(k) for k in ("width", "height", "steps", "cfg", "guidance", "sampler", "scheduler", "shift", "refine", "face", "hands", "upscale", "finish", "smooth", "enlarge", "steady") if S.get(k) not in (None, "")}, "graphs": rec.get("graphs") or {}, "nodes": rec.get("nodes") or {}, "engine": rec.get("engine") or "", "thumb": x.get("poster") or x["url"],
                         "result": x["id"]}
        p = self.presets.new(body, name or f"{S['preset_name']} · {S['said'][:20]}".strip(" ·"))
        threading.Thread(target=self._prints, args=(p["id"], S), daemon=True).start()
        self.kit.emit({"presets": True})
        return self.preset_view(p["id"])

    def settle(self, b) -> dict:
        """화면의 지금 설정을 프리셋 몸통으로(「저장」 · 「고친 대로 덮어쓰기」)."""
        r, out = front.request(self, dict(b, seed=None)), {k: b[k] for k in ("name", "say", "quality") if b.get(k)}
        shelf = {x["id"]: x for x in self.kit.shelf()}
        if r.get("shot"):
            out["shot"] = r["shot"]
        if "loras" in r:
            out["loras"] = [{"key": (shelf.get(x.get("id")) or {}).get("key", ""), "name": (shelf.get(x.get("id")) or {}).get("name") or x.get("name") or "", **{k: x[k] for k in ("strength", "clip", "words") if k in x}} for x in r["loras"]]
        if "fix" in b and b.get("for") != "video":
            out["stages"] = {k: {"on": "standard", "denoise": round(0.14 + (front.TOP[k] - 0.14) * float(b["fix"][k]), 3)} if (b["fix"] or {}).get(k) else {"on": "never"} for k in front.TOP}
        if r.get("cuts"):
            out["cuts"] = r["cuts"]
        for k in ("prompt", "negative"):
            if b.get(k):
                out[k] = str(b[k])
        if str(b.get("seed") if b.get("seed") is not None else "").isdigit():
            out["seed"] = int(b["seed"])
        x = shelf.get(b.get("model"))
        if x:
            out["model"] = x["key"]
        guard.texts(*presets.words_of(out))
        guard.texts(out.get("negative"))
        return out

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
        out = {"quality": [{"id": k, "label": v, "sub": plan.Q_KO[k]} for k, v in (("fast", "빠르게"), ("standard", "보통"), ("master", "최고로"))], "ratio": [{"id": k, "label": k} for k in shot.RATIO] + [{"id": "custom", "label": "직접"}], "notes": [], "family": "", "model": None, "shot": {k: [{"id": a, "label": b[0]} for a, b in t.items()] for k, t in SHOT.items()},
               "motion": [{"id": k, "label": v[0]} for k, v in video.MOTIONS.items()], "camera": [{"id": k, "label": v[0]} for k, v in video.CAMERAS.items()], "engine": bool(nodes), "memory": plan.room(self.kit), "favorites": self._read("favorites.json", [])}
        r, two = None, False
        try:
            x = plan.pick_model(self.kit, q.get("model") or self.chosen.get("image"), "image")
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
            x = plan.pick_model(self.kit, q.get("video") or self.chosen.get("video"), "video")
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
        # 화면의 칸: 보고 있는 쪽의 모델과 LoRA, 되는 것만
        side = q.get("for") or self.side
        out.update(memory_gb=out["memory"]["total"], fix=[{"id": "face", "label": "얼굴"}, {"id": "hands", "label": "손"}], sound=[{"id": "none", "label": "없이"}, {"id": "room", "label": "현장음"}, {"id": "voice", "label": "말소리"}, {"id": "music", "label": "음악"}], tool=[{"id": "local", "label": "이 PC"}, *(self.outside.tools() if self.outside else [])],
                   longest=15)
        now = {"image": (out["model"] or {}).get("id"), "video": (out["video"] or {}).get("id")}
        out["models"] = [dict(x, slot=x["id"], label="", on=x["id"] == now[side]) for x in out["models"] if x["kind"] == side and x["ready"]]
        out["model"] = next((x for x in out["models"] if x["on"]), None)
        out["loras"] = [dict(x, note="" if x["fits"] is not False else f"{x['base']} 용이라 지금 모델과 짝이 다릅니다") for x in out["loras"] if x["for"] == side]
        return out

    # ---------------------------------------------------------------- 만들기
    def _plan(self, req) -> dict:
        req = dict(req or {})
        k = "video" if req.get("_side") == "video" else "image"
        if self.chosen.get(k) and not req.get("model") and any(x["id"] == self.chosen[k] for x in self.kit.shelf()):
            req["model"] = self.chosen[k]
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
                raise why.Why("flow", "코드를 돌리거나 바깥과 이어지는 부품이 들어 있습니다: " + ", ".join(f"{x['node']}({x['why']})" for x in c["risky"][:5]), {"label": "살펴봤으니 돌리기", "path": "/api/studio/trust", "body": {"preset": p["id"]}}, [x["node"] for x in c["risky"]])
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
        return {"custom": wf, "custom_image": img, "preset": p["id"], "preset_name": p["name"], "quality": "standard", "stages": ["graph"], "count": 1, "notes": [], "said": said, "positive": said, "negative": str(req.get("negative") or ""), "seconds": 60, "seed": seed, "model": {"key": "", "id": "", "folder": "", "title": ", ".join(c["models"][:2]) or p["name"], "size": 0, "path": ""},
                "row": {"kind": ""}, "family": "", "kind": "person", "shot": {}, "loras": [], "steps": 0, "cfg": 0, "sampler": "", "scheduler": "", "out": [0, 0], "width": 0, "height": 0, "memory": {"peak": 0}, "room": m, "want_loras": [], "parts": {}}

    def plan(self, req) -> dict:
        return plan.view(self._plan(req))

    def looking(self, side, model=""):
        """화면이 어느 쪽을 보고 있나. 바뀌면 그쪽의 모델과 LoRA 를 다시 읽게 알린다."""
        moved, self.side = side != self.side, side
        x = next((x for x in self.kit.shelf() if model and model in (x["id"], x["key"])), None)
        if x and x["kind"] == side and self.chosen.get(side) != x["id"]:
            self.chosen[side], moved = x["id"], True
        if moved:
            self.kit.emit({"options": True})

    def job(self, i) -> dict:
        """작업 번호나 결과 번호로. 작업 장부에서 밀려난 옛 결과는 곁의 기록으로 되살린다."""
        o = self.results.get(i)
        k = (o or {}).get("job") or i
        if k in self.jobs.jobs or not o:
            return self.jobs.get(k)
        req = front.request(self, dict(o.get("settings") or {"preset": o.get("preset"), "prompt": o.get("prompt")}, seed=o.get("seed")))
        return {"id": "", "kind": o["kind"], "req": req, "S": self._plan(req), "results": [self.item(o)], "preset": o.get("preset") or "", "state": "done"}

    def now(self, S, req):
        """말로 정한 것을 화면의 촬영 설정에도 비춘다."""
        if not S.get("custom"):
            x = front.settings(S, req)
            x["seed"] = str(req["seed"]) if str(req.get("seed") if req.get("seed") is not None else "").isdigit() else ""
            self.kit.emit({"now": x})

    def make(self, req, pair="", show=False) -> dict:
        S = self._plan(req)
        if show:
            self.now(S, req)
        return self.jobs.add(S, {k: v for k, v in req.items() if k != "trust"}, pair)

    def video(self, req, show=False) -> dict:
        return self.make({**req, "_side": "video"}, show=show)

    def again(self, job, change, pair=False, show=False) -> dict:
        """앞 작업에서 말한 것만 바꿔 같은 Seed 로."""
        j = self.job(job)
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
        return self.make(req, j["results"][0]["id"] if pair and j["results"] else "", show)

    def compare(self, job, change=None) -> dict:
        """같은 Seed 전후 비교. 바꿀 것을 말하지 않으면 LoRA 없이 만들어 견준다(LoRA 가 없던 작업이면 얼굴·손 보정 없이)."""
        j = self.job(job)
        return self.again(job or j["id"], change or ({"loras": []} if j["S"]["loras"] else {"fix": {"face": 0, "hands": 0}}), True)

    def item(self, o) -> dict:
        """결과 하나(화면 꼴). 만든 기록 전체는 results/{번호}."""
        out = {k: o.get(k) for k in ("id", "day", "created", "kind", "tool", "service", "model", "prompt", "seed", "seconds", "fps", "cut", "preset", "preset_name", "quality", "job", "elapsed")}

        def step(k):
            p = os.path.join(self.jobs.steps, os.path.basename(o.get(k) or "x"))
            return self.kit.media(p) if o.get(k) and os.path.isfile(p) else ""
        a = self.results.get(o["pair"]) if o.get("pair") else None
        out.update(name=o["file"], url=self.kit.media(o["path"], o["file"]), w=o.get("width"), h=o.get("height"), thumb=step("poster"), poster=step("poster"), before=self.kit.media(a["path"], a["file"]) if a else step("before"), compare=bool(a))
        out["settings"] = dict(o.get("settings") or {"preset": o.get("preset"), "shot": o.get("shot")})
        return out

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
        self.sample_stop.set()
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
    까닭이 있어 못 하는 것은 {ok:false, error, why:{kind,text,fix}} 로 돌려준다(던지지 않는다)."""
    p = [x for x in re.sub(r"^/?(?:api/)?studio/?", "", str(path or "")).split("/") if x]
    s, b, q = of(app), body or {}, query or {}
    try:
        return _route(s, how, p, b, q)
    except Exception as e:  # noqa
        w = why.of(e)
        if w.code == "etc" and not isinstance(e, (why.Why, ValueError)):
            raise
        return {"ok": False, "error": w.text, "why": w.view()}


def _start(s, req, fn) -> dict:
    """만들기를 누른 답. 시작도 못 했으면 그 까닭을 작업 한 줄로 남겨, 같은 자리에 까닭과 단추가 보이게 한다."""
    try:
        j = fn()
    except why.Why as w:
        j = s.jobs.failed(w, req)
    return {"ok": True, "job": j}


def _route(s, how, p, b, q):
    w, i, do = (p + ["", "", ""])[:3]
    if w == "presets":
        if not i:
            if how != "POST":
                return s.preset_list()
            i = s.presets.find(b["from"]) if b.get("from") else ""
            if i and not set(b) - {"from", "name"}:
                x = s.presets.copy(i, str(b.get("name") or ""))
            else:      # 화면의 지금 설정을 얹어 새로
                x = s.presets.new(presets.merge(s.presets.get(i) if i else {}, s.settle(b)), str(b.get("name") or ""))
            return _one(s, x["id"])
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
            return _one(s, s.bring(o, str(b.get("name") or ""))["id"])
        if do == "restore" and how == "POST":
            s.presets.restore(i, b.get("version"))
        elif do == "export":
            return s.presets.export(i)
        elif do:
            return None
        elif how == "PATCH":
            i = s.presets.patch(i, dict(b, **s.settle(b)) if set(b) & {"shot", "fix", "cuts", "loras"} else b)["id"]
        elif how == "DELETE":
            return {"ok": s.presets.drop(i)}
        elif how == "GET":
            if q.get("version"):
                return s.presets.get(i, q["version"])
            return s.preset_view(i, True)
        return _one(s, i)
    if w == "options":
        return s.options(q)
    if w == "plan" and how == "POST":
        r = front.request(s, b)
        s.looking("video" if r.get("_side") == "video" else "image", b.get("model") or "")
        return dict(s.plan(r), ok=True)
    if w in ("make", "video") and how == "POST":
        r = front.request(s, dict(b, **({"for": "video"} if w == "video" else {})))
        return _start(s, r, lambda: s.make(r))
    if w == "trust" and how == "POST":      # 가져온 작업 틀 속의 코드 돌리는 부품을 주인이 살펴보고 허락
        s.presets.touch(s.presets.find(b.get("preset")), lambda p: p.update(trusted=p["graph"]["hash"]))
        return {"ok": True}
    if w == "jobs":
        if not i:
            return s.jobs.live() if not q.get("all") else s.jobs.list()
        if do == "stop" and how == "POST":
            return {"ok": s.jobs.stop(i)}
        return s.jobs.view(s.jobs.get(i))
    if w in ("compare", "change") and how == "POST":
        j, c = s.job(b.get("job")), b.get("change")
        c = front.request(s, dict(c, **({"for": "video"} if j["kind"] == "video" else {}))) if c is not None else None
        (c or {}).pop("_side", None)
        return _start(s, j["req"], lambda: s.compare(b.get("job"), c) if w == "compare" else s.again(b.get("job"), c or {}))
    if w == "save" and how == "POST":
        return _one(s, s.save(b.get("job"), str(b.get("name") or ""))["id"])
    if w == "results":
        if i:
            o = s.results.get(i)
            return dict(s.item(o), record={k: v for k, v in o.items() if k != "path"}) if o else None
        k = q.get("for") or ""
        ds = s.results.days(k)
        day = q.get("day") or (ds[0]["day"] if ds else "")
        return {"day": day, "days": ds, "items": [s.item(o) for o in s.results.list(day) if not k or o["kind"] == k]}
    if w == "open" and how == "POST":
        o = s.results.get(b.get("id"))
        day = str(b.get("day") or "")
        path = o["path"] if o else os.path.join(s.results.root, day if re.fullmatch(r"\d{4}-\d\d-\d\d", day) and os.path.isdir(os.path.join(s.results.root, day)) else "", "x")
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


def _one(s, i) -> dict:
    """프리셋 하나를 돌려주는 답. 화면은 id 와 name 을 바로 읽는다."""
    v = s.preset_view(i, True)
    return {**v, "ok": True, "preset": v}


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
                return {"ok": False, "text": w.text if w.code == "guard" else f"[{why.KINDS[w.code]}] {w.text}. {w.fix if isinstance(w.fix, str) else ''}".strip(), "summary": w.text}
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
        req = {**{k: v for k, v in a.items() if k != "just_set"}, "refs": refs, "shot": {**heard, **(a.get("shot") or {})}}
        if a.get("just_set"):
            S = s._plan(req)
            s.now(S, req)
            return {"text": f"화면의 촬영 설정만 바꿨다: {S['preset_name']} · {plan.Q_KO[S['quality']]} · {S['shot']}", "summary": "설정 바꿈"}
        return told(s.make(req, show=True))

    def change(a, turn):
        return told(s.again(a.get("job"), {k: v for k, v in a.items() if k != "job"}, show=True))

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
        return told(s.video(a, show=True))

    def compare(a, turn):
        return told(s.compare(a.get("job"), a.get("change")))
    rows = (
        ("studio_make", "사진관", "사진을 만든다(전문 촬영 결). prompt 는 찍을 사람·옷·장소를 영어로 자세히. preset 은 studio_presets 의 이름. shot 은 말한 것만 넣는다(framing full 전신 knee 무릎 위 half 상반신 close 얼굴). quality fast 시안 standard 보통 master 납품. fix 0 이면 끄고 1 에 가까울수록 세게. refs: [{file, kind: person 같은 사람|cloth 옷|mood 분위기|pose 자세}]. " + wait,
         {**common, "width": N, "height": N, "just_set": {"type": "boolean", "description": "찍지 않고 화면의 촬영 설정만 바꾼다"}, "refs": {"type": "array", "items": {"type": "object", "properties": {"file": S, "kind": pick(("person", "cloth", "mood", "pose", "depth", "canny"))}}}}, ["prompt"], make),
        ("studio_change", "사진관 고치기", "방금 만든 것에서 말한 것만 바꿔 같은 Seed 로 다시. job 을 비우면 마지막 것", {"job": S, **common, "motion": S, "camera": S, "seconds": N}, [], change),
        ("studio_save", "이 설정 저장", "「이 설정 그대로 저장해」: 만든 것의 모델·LoRA·글·Seed·값·작업 틀을 프리셋으로. job 을 비우면 마지막 것", {"job": S, "name": S}, [], save),
        ("studio_presets", "프리셋", "사진·영상 프리셋 목록. name 과 함께 rename 이름 바꾸기, restore 앞 판으로(true 나 판 번호), remove 치우기", {"name": S, "rename": S, "restore": {}, "remove": B}, [], listing),
        ("studio_video", "영상 만들기", "사진에서 영상을(사진이 없으면 첫 사진부터 스스로). motion 움직임, camera 카메라. 긴 영상은 cuts 로 컷을 나눈다: [{text, seconds, motion, camera, tool}]. tool 은 local(이 PC, 0원) 이나 이어 놓은 바깥 도구(크레딧 · 승인 카드 한 장). join last 앞 컷 끝 장면에서 잇기, still 같은 첫 사진에서 다시. " + wait,
         {"image": S, "preset": S, "prompt": S, "motion": pick(video.MOTIONS), "camera": pick(video.CAMERAS), "seconds": N, "quality": pick(plan.Q), "ratio": S, "cuts": {"type": "array", "items": {"type": "object", "properties": {"text": S, "seconds": N, "motion": S, "camera": S, "framing": S, "lens": S, "light": S, "sound": pick(("none", "room", "voice", "music")), "tool": S}}}, "join": pick(("last", "still")), "loras": A, "seed": N, "model": S, "sound": B}, [], film),
        ("studio_compare", "전후 비교", "같은 Seed 로 한 가지만 바꿔 전후를 나란히. change 를 비우면 LoRA(없으면 얼굴·손 보정)를 뺀 것과 견준다", {"job": S, "change": O}, [], compare))
    return {n: {"label": la, "desc": d, "schema": {"type": "object", "properties": pr, "required": rq}, "run": safe(fn) if s else None} for n, la, d, pr, rq, fn in rows}
