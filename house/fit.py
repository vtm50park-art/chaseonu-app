# -*- coding: utf-8 -*-
"""끼우기 — 모자란 짝을 받고, 작은 그림 한 장(영상은 몇 장짜리)을 실제로 뽑아 본 뒤에만 자리를 바꾼다. 안 되면 앞 모델이 그대로 있다.

길은 셋: ① 계열의 작업 틀(flows.py) ② 모델 페이지의 예시 틀이나 예시 그림에 든 틀 ③ 본부장님이 종류를 직접 고르기.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

import conf
import draw
import flows
import heads
import kids

ms, mark, li = conf.old("model_slot"), conf.old("child_mark"), conf.old("lora_info")
LAND = {"image": ("image_real", "image_art", "image_person"), "video": ("video",), "lora": ("loras",), "brain": ("brain", "eye"), "upscale": ("upscale",)}
FAMILIES = ("SD 1.5", "SDXL 계열", "SD 3", "Flux 1", "Flux 2 Dev", "Flux 2 Klein", "Qwen-Image", "Z-Image", "Chroma", "Lumina 2", "HiDream", "AuraFlow", "Anima", "PixArt", "Wan", "LTX", "Hunyuan 영상", "Mochi")


class Fit:
    """Store 에 섞여 들어간다(창고의 함수를 그대로 쓴다)."""

    # ---------------------------------------------------------------- 이 모델을 어떻게 볼까
    def have(self, folder) -> list:
        """엔진이 보는 그 폴더의 파일 이름들(폴더 기준 이름)."""
        root = os.path.join(self.models, folder)
        return sorted(os.path.relpath(os.path.join(r, n), root).replace("\\", "/") for r, _d, fs in os.walk(root, followlinks=True) for n in fs if n.lower().endswith(li_exts)) if os.path.isdir(root) else []

    def entry(self, x) -> dict:
        """작업 틀을 짤 때 보는 줄. 본부장님이 고른 종류가 있으면 그것이 먼저다."""
        t, m = heads.look(x["path"]), self._meta(x["id"])
        return {"name": x["key"].split("/", 1)[1], "folder": "checkpoints" if x["folder"] == "checkpoints" else "diffusion_models", "family": m.get("family_set") or t["family"], "sub": t["sub"], "whole": t["whole"] or x["folder"] == "checkpoints" and not t["known"],
                "size": x["size"], "known": t["known"] or bool(m.get("family_set"))}

    def _mate_file(self, e) -> str:
        """Wan 2.2 처럼 두 파일이 한 벌인 것의 나머지(높은 ↔ 낮은 잡음)."""
        n = e["name"]
        for a, b in (("high", "low"), ("low", "high"), ("HIGH", "LOW"), ("LOW", "HIGH"), ("High", "Low"), ("Low", "High")):
            m = re.search(rf"(?<![A-Za-z]){a}(?=[-_ ]?(?:[Nn]oise|NOISE|lighting|model))", n)
            if m:
                want = n[:m.start()] + b + n[m.end():]
                return next((x for x in self.have("diffusion_models") + self.have("unet") if x == want), "?")
        return ""

    def flow_of(self, x) -> dict:
        """이 모델의 흐름(빈칸이 든 채). 저장해 둔 것이 있으면 그것, 없으면 계열 틀. 못 짜면 Need."""
        m = self._meta(x["id"])
        if m.get("flow") and os.path.isfile(m["flow"]):
            with open(m["flow"], encoding="utf-8") as f:
                return json.load(f)
        e = self.entry(x)
        mate = self._mate_file(e) if e["family"] == "Wan" else ""
        if mate == "?":
            raise flows.Need("두 파일이 한 벌인 모델입니다. 이름의 high · low 가 바뀐 나머지 하나를 받으면 됩니다")
        if mate and re.search(r"(?i)(?<![a-z])low", e["name"]):
            e["name"], mate = mate, e["name"]
        return flows.build(e, self.have, mate)

    def old_way(self, x) -> bool:
        """이미 있는 그림·영상 도구가 이 모델을 그대로 다루나(인물 손질 · 이어 붙이기 같은 것이 거기 있다)."""
        if self._meta(x["id"]).get("flow"):
            return False
        e = self.entry(x)
        try:
            old = ms.look(os.path.basename(x["path"]), x["path"])
            rows = ms.rows(self.have, lambda d, n: os.path.join(self.models, d, n), "video" if x["kind"] == "video" else "image")
            r = ms.find(rows, x["key"]) or next((r for r in rows if x["name"] in (r.get("pair") or []) or ms.stem(x["key"]) in (r.get("pair") or [])), None)
        except Exception:  # noqa
            return False
        return bool(r and r["ready"] and (old["family"] == e["family"] or old["family"].startswith("Flux 2") and e["family"].startswith("Flux 2")))

    # ---------------------------------------------------------------- 끼우기
    def use(self, i, slot="", strength=None, off=False, with_model="", as_kind=None) -> tuple:
        """(됐나, 한 줄, 받기 번호). 그 자리에서 되는 것은 바로, 그려 봐야 하는 것은 뒤에서 하고 저절로 끼운다."""
        x = self.pick(i)
        if not off and (kids.model_text(x["key"], x["name"]) or x["path"] and mark.marked(os.path.basename(x["path"]), x["path"])):
            return False, kids.SAY, 0
        if as_kind:
            x = self.set_kind(x, **as_kind)
        if off or x["kind"] in ("lora", "upscale") or x["kind"] not in LAND:
            if x["kind"] == "lora" and not off:
                x = next(y for y in self.shelf() if y["id"] == x["id"])
                if with_model:
                    return True, "맞는 모델부터 끼우고 LoRA 를 겁니다", self._fit_job(self.pick(with_model), "", {"lora": x["id"], "strength": strength})
            ok, say = self.slots.use(x, slot, strength, off)
            self.emit("shelf", {})
            return ok, say, 0
        if x["key"] in self.slots.now().values() and (not slot or self.slots.now().get(slot) == x["key"]):
            return True, f"「{x['name']}」 은 이미 끼워져 있습니다", 0
        if x["kind"] == "brain":
            if slot == "eye" or self._meta(x["id"]).get("ok"):
                ok, say = self.slots.use(x, slot)
                self.emit("shelf", {})
                return ok, say, 0
        elif self._meta(x["id"]).get("ok") == self._stamp(x) and not self._lack(x):
            ok, say = self.slots.use(x, slot)
            self.emit("shelf", {})
            return ok, say, 0
        return True, f"「{x['name']}」 을 작게 한 번 돌려 보고 끼웁니다", self._fit_job(x, slot, {})

    def _fit_job(self, x, slot, after) -> int:
        return self._new_job({"way": "fit", "item": x["id"], "slot": slot, "after": after, "name": x["name"], "kind": x["kind"], "size": 0, "files": [], "site": "", "use": True, "at": 0, "extra": {}})

    def _stamp(self, x) -> str:
        try:
            s = os.stat(x["path"])
            return f"{s.st_size}:{s.st_mtime_ns}"
        except OSError:
            return ""

    def _lack(self, x) -> list:
        try:
            return [] if self._meta(x["id"]).get("flow") else flows.lacking(self.entry(x), self.have)
        except Exception:  # noqa
            return []

    def fit(self, i, item, slot, ctx) -> str:
        """받기 일꾼이 부른다. 되면 한 줄, 안 되면 Say(까닭과 할 일). 자리는 실제로 된 뒤에만 바뀐다."""
        x, lv = self.pick(item), self.live[i]

        def note(t):
            lv["note"] = t
            self.emit("job", {"job": self.job(i)})
        if x["kind"] == "brain":
            note("두뇌에게 한마디 시켜 보는 중")
            why = self.eng.try_brain(x["key"])
            if why:
                raise self.Say(f"{why}. 앞 두뇌가 그대로 있습니다")
            self._label(x["id"], {"ok": "1"})
            return self._land(x, slot)
        if x["kind"] not in ("image", "video"):
            if x["kind"] == "lora":
                x = next(y for y in self.shelf() if y["id"] == x["id"])
            return self.slots.use(x, slot)[1] if x["kind"] in LAND else f"「{x['name']}」 을 제자리에 두었습니다. 맞는 모델을 쓰면 저절로 같이 쓰입니다"
        lack = self._lack(x)
        if lack:      # ① 모자란 짝을 스스로 받는다
            note("함께 쓰는 파일 받는 중")
            self._more_files(i, [self.part_file(k) for k in lack], ctx)
        note("그림 엔진 켜는 중")
        why = self.eng.comfy(ctx.cancelled, lambda t: note(t))
        if ctx.cancelled.is_set():
            return ""
        if why:
            return self._land(x, slot) + ". 그림 엔진이 켜지면 바로 씁니다(" + why.rstrip(". ") + ")"
        tried, last = [], None
        for name, get in (("계열의 작업 틀", self.flow_of), ("모델 페이지의 예시 틀", self.borrow)):
            try:
                note(name + "로 작게 그려 보는 중")
                wf = get(x)
                if not wf:
                    continue
                self._trial(x, wf, ctx, note)
                m = {"ok": self._stamp(x)}
                if get == self.borrow:
                    m["flow"] = self._keep_flow(x["id"], wf)
                self._label(x["id"], m)
                return self._land(x, slot) + (" · " + tried[-1] + " 대신 모델 페이지의 예시 틀로 고쳤습니다" if tried else "")
            except flows.Need as e:
                last = str(e)
            except draw.Halt as e:
                if e.code == "stop":
                    return ""
                last = e.say
                if e.code == "node" and "UnetLoaderGGUF" in e.what and "gguf" not in tried:      # GGUF 여는 부품은 스스로 넣고 다시
                    note("GGUF 여는 부품 넣는 중")
                    if self._gguf_part(ctx):
                        tried.append("gguf")
                        try:
                            self._trial(x, self.flow_of(x), ctx, note)
                            self._label(x["id"], {"ok": self._stamp(x)})
                            return self._land(x, slot) + " · GGUF 여는 부품을 새로 넣었습니다"
                        except (flows.Need, draw.Halt) as e2:
                            last = str(e2)
                if e.code in ("memory", "off"):
                    break
            tried.append(name)
        raise self.Say(f"{last or '맞는 작업 틀을 찾다가 멈췄습니다'}. 앞 모델이 그대로 있습니다. 「내 모델」 에서 종류를 직접 골라 끼우면 됩니다")

    def _land(self, x, slot) -> str:
        ok, say = self.slots.use(x, slot if slot in LAND.get(x["kind"], ()) else "")
        self.emit("shelf", {})
        return say if ok else ""

    def _trial(self, x, wf, ctx, note):
        """작은 그림 한 장. 영상은 가장 짧게."""
        e = self.entry(x)
        small = e["family"] in ("SD 1.5",)
        k = dict(size=(384, 384) if small else (512, 512), steps=6)
        if x["kind"] == "video":
            k.update(size=(480, 320), steps=4, length=9 if e["family"] == "LTX" else 7 if e["family"] == "Mochi" else 5)
        img = ""
        if flows.I in json.dumps(wf):
            img = self._gray()
        got = self.runner.run(flows.fill(wf, "a red apple on a wooden table, soft light", seed=7, image=img, **k), ctx.cancelled, note)
        for p in got:      # 시험 그림은 남기지 않는다
            try:
                os.remove(p)
            except OSError:
                pass

    def _gray(self) -> str:
        import struct
        import tempfile
        import zlib
        w, h = 480, 320
        raw = b"".join(b"\0" + bytes((90 + y // 4, 110, 130)) * w for y in range(h))
        chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))      # noqa: E731
        fd, p = tempfile.mkstemp(".png")
        with os.fdopen(fd, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        try:
            return self.runner.upload(p)
        finally:
            os.remove(p)

    def _gguf_part(self, ctx) -> bool:
        """그림 준비 도구의 부품 넣기를 그대로 쓴다. 넣은 뒤 이 집이 켠 엔진만 다시 켠다."""
        try:
            r = self.eng.box.servers["comfy_hands"].call("comfy_setup", {"action": "install_node", "git_url": "https://github.com/city96/ComfyUI-GGUF", "url": "https://github.com/city96/ComfyUI-GGUF"}, ctx.cancelled)
            if r.get("isError"):
                return False
            self.eng.engines._kill("comfy")
            return not self.eng.comfy(ctx.cancelled, lambda t: None)
        except Exception:  # noqa
            return False

    # ---------------------------------------------------------------- 예시 틀 빌리기
    def borrow(self, x):
        """이 모델을 받은 페이지에서 작업 틀을 찾는다: 저장소의 workflow json · 예시 그림(PNG)에 든 틀 · 씨비타이 그림 정보."""
        m = self._meta(x["id"])
        site, ref = m.get("site"), str(m.get("ref") or "")
        if not ref or site not in ("hf", "civitai"):
            return None
        info, best = self.runner.info(), None
        for o in self._samples(site, ref):
            try:
                wf, lost = flows.to_api(o, info)
                if not wf or lost:
                    best = best or (f"예시 틀에는 이 엔진에 없는 부품({', '.join(lost[:4])})이 필요합니다" if lost else None)
                    continue
                if kids.model_text(flows.texts(wf)) or kids.sexual_minor(flows.texts(wf)):
                    continue
                used = {k for n in wf.values() for k in n["inputs"]}
                want = "diffusion_models" if "unet_name" in used and "ckpt_name" not in used else "checkpoints" if "ckpt_name" in used and "unet_name" not in used else x["folder"]
                if want != x["folder"] and x["folder"] in ("checkpoints", "diffusion_models"):      # 틀이 부르는 자리로
                    x.update(self.pick(self._move(x, want)))
                known = [n for d in ("checkpoints", "diffusion_models", "unet", "loras", "vae", "text_encoders", "clip", "controlnet", "upscale_models") for n in self.have(d)]
                return flows.adopt(wf, x["key"].split("/", 1)[1], x["folder"], known)
            except (flows.Need, KeyError, TypeError, IndexError):
                continue
        if best:
            raise flows.Need(best)
        return None

    def _samples(self, site, ref):
        def grab(url, cap=20 << 20):
            u = urllib.parse.urlsplit(url)
            if u.scheme != "https" and f"{u.scheme}://{u.netloc}".lower() not in self.http_ok:
                return b""
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "chaseonu-house"}), timeout=30) as r:
                return r.read(cap)
        try:
            if site == "hf":
                rid = ref.split("@")[0]
                o, _h = self.api("hf", f"/api/models/{rid}")
                names = [str(s.get("rfilename")) for s in o.get("siblings") or []]
                for n in [n for n in names if n.lower().endswith(".json") and re.search(r"(?i)workflow|comfy", n)][:4] + [n for n in names if n.lower().endswith(".png")][:4]:
                    try:
                        b = grab(f"{self.base['hf']}/{rid}/resolve/main/{urllib.parse.quote(n)}")
                        o = json.loads(b) if n.lower().endswith(".json") else flows.from_png(b)
                        if o:
                            yield o
                    except (OSError, ValueError):
                        continue
            else:
                vid = ref.split("@")[-1]
                o, _h = self.api("civitai", f"/api/v1/images?modelVersionId={vid}&limit=10" if vid.isdigit() else f"/api/v1/images?modelId={ref}&limit=10")
                for im in o.get("items") or []:
                    c = (im.get("meta") or {}).get("comfy") if isinstance(im.get("meta"), dict) else None
                    if c:
                        try:
                            yield json.loads(c) if isinstance(c, str) else c
                        except ValueError:
                            continue
        except self.Say:
            return

    def take_flow(self, i, data: bytes) -> str:
        """본부장님이 준 작업 틀(json · 그림)을 이 모델의 틀로. 그려 보고 되면 끼운다."""
        x = self.pick(i)
        try:
            o = flows.from_png(data) if data[:4] == b"\x89PNG" else json.loads(data)
        except ValueError:
            o = None
        if not isinstance(o, dict):
            raise self.Say("이 파일에는 작업 틀이 들어 있지 않습니다. 워크플로 json 이나 ComfyUI 가 만든 PNG 를 주면 됩니다")
        if kids.model_text(json.dumps(o, ensure_ascii=False)) or kids.sexual_minor(json.dumps(o, ensure_ascii=False), 200):
            raise self.Say(kids.SAY)
        wf, lost = flows.to_api(o, self.runner.info())
        if lost:
            raise self.Say("이 틀에는 엔진에 없는 부품이 필요합니다: " + ", ".join(lost[:6]) + ". 그 부품을 넣은 뒤 다시 주면 됩니다")
        self._label_set(x["id"], {"flow": self._keep_flow(x["id"], flows.adopt(wf, x["key"].split("/", 1)[1], x["folder"], sum((self.have(d) for d in ("loras", "vae", "text_encoders", "clip")), []))), "ok": ""})
        return self.use(x["id"])[1]

    def _keep_flow(self, i, wf) -> str:
        d = os.path.join(self.cfg["data_dir"], "flows")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, i + ".json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(wf, f, ensure_ascii=False)
        return p

    # ---------------------------------------------------------------- 종류 직접 고르기 · LoRA 짝
    def set_kind(self, x, kind="", family="") -> dict:
        """본부장님이 고른 종류. 폴더가 다르면 그 자리로 옮긴다."""
        from sites import DIR
        if kind and kind not in DIR:
            raise self.Say("고를 수 있는 종류: " + ", ".join(DIR))
        if family and family not in FAMILIES:
            raise self.Say("고를 수 있는 계열: " + ", ".join(FAMILIES))
        want = x["folder"]
        if kind and kind != x["kind"]:
            want = "diffusion_models" if kind in ("image", "video") and family not in ("", "SD 1.5", "SDXL 계열", "SD 3", "AuraFlow") or kind == "video" else DIR[kind]
        elif family in ("SD 1.5", "SDXL 계열", "SD 3", "AuraFlow") and not heads.look(x["path"])["known"]:
            want = "checkpoints"
        i = self._move(x, want, kind)
        self._label_set(i, dict({"ok": ""}, **({"kind_set": kind} if kind else {}), **({"family_set": family} if family else {})))
        self.emit("shelf", {})
        return self.pick(i)

    def _move(self, x, want, kind="") -> str:
        """다른 자리로 옮긴다. 이름표도 함께. 새 번호를 돌려준다."""
        i = x["id"]
        if want != x["folder"] and x["path"]:
            q = os.path.join(self.models, want, os.path.basename(x["path"]))
            if os.path.exists(q):
                raise self.Say("그 자리에 같은 이름의 파일이 있습니다. 이름을 바꾸면 됩니다")
            os.makedirs(os.path.dirname(q), exist_ok=True)
            os.replace(x["path"], q)
            m = self._meta(i)
            i = self.sid(kind, want + "/" + os.path.basename(q))
            self._label_set(i, m)
        return i

    def lora_match(self, x, all_) -> dict:
        """이 LoRA 가 지금 끼운 모델과 맞나, 안 맞으면 무엇으로 바꾸면 되나."""
        base, now = x["base"], self.slots.now()
        video = base in heads.VIDEO
        fam = {}
        for y in all_:
            if y["kind"] in ("image", "video"):
                fam[y["key"]] = y["base"]
        slot = next((s for s in (("video",) if video else ("image_real", "image_person", "image_art")) if now.get(s)), "")
        ok = heads.fits(base, fam.get(now.get(slot), "")) if slot else None
        out = {"fits": ok, "fits_to": next((y["name"] for y in all_ if slot and y["key"] == now[slot]), "")}
        if ok is not True and base:
            same = [y for y in all_ if y["kind"] in ("image", "video") and heads.fits(base, y["base"]) is True]
            out["swap"] = {"id": same[0]["id"], "name": same[0]["name"]} if same else None
            out["find"] = {"kind": "video" if video else "image", "q": base.replace(" 계열", "").replace(" 영상", " Video")}
        return out


li_exts = (".safetensors", ".sft", ".gguf", ".ckpt", ".pt", ".pth", ".bin")
