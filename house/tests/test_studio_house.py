# -*- coding: utf-8 -*-
"""사진관을 집에 붙여 화면처럼 HTTP 로: 고를 것 · 어림 · 만들기 · 결과 · 비교 · 저장 · 까닭 · 멈춤. 그림 엔진만 가짜다."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import random
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import zlib

from base import House
from fakes import LORA_XL, SDXL, st

import eyes
import studio
from studio import why

FF = shutil.which("ffmpeg")
LORA_SD1 = {"lora_unet_input_blocks_1_1_transformer_blocks_0_attn2_to_k.lora_down.weight": (4, 768), "lora_unet_input_blocks_1_1_transformer_blocks_0_attn2_to_k.lora_up.weight": (320, 4)}


def wan(sub):
    with gzip.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "heads_real.json.gz"), "rt", encoding="utf-8") as f:
        r = next(x for x in json.load(f) if x["want"][2:4] == ["Wan", sub])
    return st({k: v for k, v in r["head"].items() if k != "__metadata__"})


def photo(seed, w=96, h=128, near=None, meta=b""):
    """그럴듯한 결이 있는 작은 PNG. near 를 주면 그것과 거의 같은 그림."""
    r = random.Random(near if near is not None else seed)
    base = [[r.randrange(40, 220) for _ in range(w // 16 + 2)] for _ in range(h // 16 + 2)]
    n = random.Random(seed)
    rows = b"".join(b"\0" + b"".join(bytes([max(0, min(255, base[y // 16][x // 16] + n.randrange(-9, 10)))] * 3) for x in range(w)) for y in range(h))
    c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))      # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + (c(b"tEXt", b"prompt\0" + meta) if meta else b"") + c(b"IDAT", zlib.compress(rows)) + c(b"IEND", b"")


def clip(n=0, w=96, h=128, sec=0.5):
    d = tempfile.mkdtemp(prefix="house_clip_")
    try:
        subprocess.run([FF, "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=s={w}x{h}:r=16:d={sec},hue=h={n * 7 % 360}", "-pix_fmt", "yuv420p", "-y", os.path.join(d, "a.mp4")], check=True)
        with open(os.path.join(d, "a.mp4"), "rb") as f:
            return f.read()
    finally:
        shutil.rmtree(d, ignore_errors=True)


class Engine:
    """가짜 그림 엔진: 단계 이름(_meta.title)마다 그림을 내준다. fail = {이름: [까닭, …]} 이면 차례로 그 까닭으로 멈춘다."""

    def __init__(self):
        self.runs, self.files, self.fail, self.freed, self.same, self.n, self.hold = [], {}, {}, 0, True, 0, None
        self.have = {c: {"input": {"required": {}}, "python_module": "nodes"} for c in ("KSampler", "SAM3_Detect", "FrameInterpolate", "ImageUpscaleWithModel", "VideoDeflicker", "OpticalFlowLoader", "SaveImage", "CheckpointLoaderSimple", "CLIPTextEncode", "EmptyLatentImage", "VAEDecode", "LoadImage")}

    def nodes(self, fresh=False):
        return self.have

    def stats(self):
        return {"system": {"comfyui_version": "9.9"}, "devices": []}

    def free(self):
        self.freed += 1

    def put(self, raw, ext=".png"):
        self.n += 1
        self.files[f"put{self.n}{ext}"] = raw
        return f"put{self.n}{ext}"

    def get(self, x):
        return self.files[x["filename"]]

    def name(self, x):
        return x["filename"]

    def run(self, wf, stop, tell=lambda *a: None, limit=0):
        titles = [n["_meta"]["title"] for n in wf.values() if (n.get("_meta") or {}).get("title")]
        self.runs.append(json.loads(json.dumps(wf)))
        for t in titles:
            if self.fail.get(t):
                raise self.fail[t].pop(0)
        for i in range(3):
            if self.hold:
                self.hold.wait(10)
            if stop.is_set():
                raise why.Stop()
            tell(i + 1, 3, "k")
        out, key = {}, int(hashlib.sha256(json.dumps(wf, sort_keys=True).encode()).hexdigest()[:8], 16)
        for t in titles or ["나온 것"]:
            if t == "자리":
                out[t] = [json.dumps([[{"x": 30, "y": 10, "width": 20, "height": 24, "score": .9}]])]
                continue
            video = t in ("컷", "채운 영상", "키운 영상", "맞춘 영상") or t == "마무리" and any(n["class_type"] == "SaveVideo" for n in wf.values())
            self.n += 1
            f = f"o{self.n}" + (".mp4" if video else ".png")
            near = {"전": 7, "후": 7 if self.same else 99}.get(t)
            self.files[f] = clip(self.n) if video else photo(key + self.n * (near is None and 0 or 1), near=near, meta=b"{}")
            out[t] = [{"filename": f, "subfolder": "", "type": "temp"}]
        return out


class Studio(House):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def m(folder, name, b):
            os.makedirs(cls.d("comfy", "models", folder), exist_ok=True)
            with open(cls.d("comfy", "models", folder, name), "wb") as f:
                f.write(b)
        m("checkpoints", "real_xl.safetensors", st(SDXL))
        m("checkpoints", "sam3.pt", b"x")
        m("loras", "skin_xl.safetensors", st({**LORA_XL, "lora_te1_text_model_encoder_layers_0_self_attn_q_proj.lora_down.weight": (4, 768)}, {"ss_base_model_version": "sdxl_base_v1-0"}))
        m("loras", "grain_sd15.safetensors", st(LORA_SD1, {"ss_base_model_version": "sd_v1"}))
        m("diffusion_models", "wan2.2_i2v_high_noise_14B.safetensors", wan("i2v"))
        m("diffusion_models", "wan2.2_i2v_low_noise_14B.safetensors", wan("i2v"))
        m("text_encoders", "umt5_xxl_fp8.safetensors", b"x")
        m("vae", "wan_2.1_vae.safetensors", b"x")
        m("frame_interpolation", "film_net.safetensors", b"x")
        m("upscale_models", "4x-UltraSharp.pth", b"x")
        cls.s = studio.of(cls.app)
        cls.s.kit.engine = cls.e = Engine()
        cls.s.kit.wake = lambda stop, say: ""
        cls.s.kit.eye = lambda b, q: None
        cls.s.kit.english = lambda t: "a woman in a long wool coat"
        cls.ids = {x["name"]: x["id"] for x in cls.s.kit.shelf()}

    def setUp(self):
        self.e.runs.clear()
        self.e.fail.clear()
        self.e.same, self.e.hold, self.s.kit.eye = True, None, lambda b, q: None

    def go(self, path, body):
        return self.call("POST", "/api/studio/" + path, body)

    def done(self, r, sec=50):
        i = r["job"]["id"]
        return self.until(lambda: (lambda v: v if v["state"] in ("done", "fail", "stop") else None)(self.call("GET", f"/api/studio/jobs/{i}")), sec)

    def body(self, **k):
        """화면이 보내는 몸통 그대로."""
        return {"preset": "01-premium-realism", "prompt": "겨울 코트를 입은 서른 살 여성", "shot": {"framing": "half", "facing": "45", "angle": "eye", "lens": "85", "light": "natural", "ratio": "4:5"}, "quality": "standard", "loras": [], "fix": {}, "seed": 11, "refs": [], **k}

    def film(self, *cuts, **k):
        cs = [{"prompt": "", "seconds": 2, "framing": "full", "lens": "50", "light": "natural", "motion": "runway", "camera": "follow", "sound": "none", "tool": "local", **c} for c in cuts]
        return {"for": "video", "preset": "v01-runway-walk", "prompt": "런웨이를 걷는 모델", "shot": {"ratio": "9:16", "framing": "full", "facing": "front"}, "quality": "fast", "loras": [], "fix": {}, "seed": 5, "refs": [], "cuts": cs, "image": None, **k}


class Photo(Studio):
    def test_presets(self):
        ps = self.call("GET", "/api/studio/presets")
        self.assertEqual(sum(p["for"] == "image" and p["builtin"] for p in ps), 10)
        self.assertGreaterEqual(sum(p["for"] == "video" and p["builtin"] for p in ps), 8)
        a = next(p for p in ps if p["id"].startswith("01"))
        self.assertTrue(a["builtin"] and a["fix"]["face"] and a["shot"]["framing"] and a["versions"] == [] and a["needs"] == [], a)
        self.assertTrue(all(p["cuts"] and {"prompt", "seconds", "framing", "lens", "light", "motion", "camera", "sound", "tool"} <= set(p["cuts"][0]) for p in ps if p["for"] == "video"))

    def test_options(self):
        self.go("plan", self.body())
        o = self.call("GET", "/api/studio/options")
        self.assertEqual((o["model"]["name"], o["memory_gb"], o["tool"]), ("real_xl", 64, [{"id": "local", "label": "이 PC"}]))
        self.assertEqual([m["on"] for m in o["models"]], [True])
        fits = {x["name"]: x["fits"] for x in o["loras"]}
        self.assertEqual((fits["skin_xl"], fits["grain_sd15"]), (True, False))
        for k, n in (("framing", 5), ("facing", 4), ("angle", 3), ("lens", 5), ("light", 5)):
            self.assertEqual(len(o["shot"][k]), n)
        self.assertIn("custom", [x["id"] for x in o["ratio"]])
        self.go("plan", self.film({}))      # 영상 쪽을 보면 영상 모델이 온다
        self.assertEqual({m["kind"] for m in self.call("GET", "/api/studio/options")["models"]}, {"video"})
        self.go("plan", self.body())

    def test_plan(self):
        r = self.go("plan", self.body())
        self.assertTrue(r["ok"] and r["width"] and r["memory_gb"] and r["seconds"] and r["stages"][0]["label"])
        self.assertNotIn("face", [x["id"] for x in r["stages"]])      # 화면에서 끈 것
        r = self.go("plan", self.body(fix={"face": .5}))
        self.assertIn("face", [x["id"] for x in r["stages"]])
        first = next(p for p in self.call("GET", "/api/studio/presets") if p["id"].startswith("01"))["fix"]
        self.assertNotIn("face", [x["id"] for x in self.go("plan", self.body(fix=first, quality="fast"))["stages"]])      # 손대지 않은 값은 프리셋의 품질 규칙대로
        r = self.go("plan", self.body(shot={"framing": "half", "ratio": "custom", "w": 1200, "h": 1500}))
        self.assertEqual((r["width"], r["height"]), (1200, 1500))
        n = {q: [x["id"] for x in self.go("plan", self.body(quality=q, fix=first))["stages"]] for q in ("fast", "standard", "master")}
        self.assertTrue(len(n["fast"]) < len(n["standard"]) < len(n["master"]) and "upscale" in n["master"], n)

    def test_make(self):
        v = self.done(self.go("make", self.body(fix={"face": .6}, loras=[{"id": self.ids["skin_xl"], "model": .7, "clip": .4, "words": ["skin texture"]}])))
        self.assertEqual(v["state"], "done", v["why"])
        lo = next(n for n in self.e.runs[0].values() if n["class_type"] == "LoraLoader")["inputs"]
        self.assertEqual((lo["strength_model"], lo["strength_clip"]), (.7, .4))
        self.assertIn("skin texture", json.dumps(self.e.runs[0]))
        self.assertEqual(v["fixes"][0]["kept"], "after")
        r = self.call("GET", "/api/studio/results?for=image")
        x = r["items"][0]
        self.assertEqual((x["job"], x["seed"], x["kind"], r["days"][0]["day"]), (v["id"], 11, "image", r["day"]))
        self.assertTrue(x["w"] and x["h"] and x["before"] and x["settings"]["shot"]["framing"] == "half" and x["settings"]["loras"][0]["words"] == ["skin texture"])
        self.assertEqual(self.raw("GET", x["url"])[0].status, 200)
        rec = self.call("GET", f"/api/studio/results/{x['id']}")["record"]
        self.assertTrue({"tool", "model", "prompt", "positive", "negative", "seed", "graphs", "nodes", "engine", "steps", "cfg"} <= set(rec))
        f = os.path.join(self.s.results.root, rec["day"], rec["file"])
        with open(f, "rb") as h:
            self.assertNotIn(b"tEXt", h.read())      # 그림 속에는 글을 남기지 않는다
        self.assertEqual(self.call("GET", "/api/studio/results?for=video&day=2001-01-01")["items"], [])

    def test_face_kept(self):
        self.e.same = False      # 다시 그린 얼굴이 딴사람
        v = self.done(self.go("make", self.body(seed=12, fix={"face": .9})))
        self.assertEqual((v["state"], v["fixes"][0]["kept"]), ("done", "before"))
        self.assertTrue(v["fixes"][0]["before"] and v["fixes"][0]["after"])

    def test_full_body_once(self):
        seen = []
        self.s.kit.eye = lambda b, q: seen.append(q) or ({"head": True, "feet": False, "only_face": False} if "top of the head" in q else None)
        v = self.done(self.go("make", self.body(preset="03-highend-runway", quality="fast", shot={"framing": "full", "ratio": "9:16"}, seed=13)))
        base = [r for r in self.e.runs if any((n.get("_meta") or {}).get("title") == "바탕" for n in r.values())]
        self.assertEqual((v["state"], len(base)), ("done", 2))      # 신발이 계속 잘려도 다시 그리기는 한 번뿐
        self.assertIn("shoes", json.dumps(base[0]))

    def test_memory_once(self):
        oom = lambda: why.Why("memory", "그래픽 메모리가 모자랍니다")      # noqa: E731
        self.e.fail["바탕"] = [oom()]
        v = self.done(self.go("make", self.body(seed=14, quality="fast")))
        self.assertEqual(v["state"], "done")
        self.assertTrue(any("가볍게" in n for n in v["notes"]))
        self.e.runs.clear()
        self.e.fail["바탕"] = [oom(), oom(), oom()]
        v = self.done(self.go("make", self.body(seed=15, quality="fast")))
        self.assertEqual((v["state"], v["why"]["code"], len(self.e.runs)), ("fail", "memory", 2))

    def test_side_stage_fails(self):
        self.e.fail["다듬은 그림"] = [why.Why("node", "부품이 없습니다")]
        v = self.done(self.go("make", self.body(seed=16)))
        self.assertEqual(v["state"], "done")
        self.assertTrue(any("건너뛰었습니다" in n for n in v["notes"]))

    def test_compare_change_save(self):
        a = self.done(self.go("make", self.body(seed=17, loras=[{"id": self.ids["skin_xl"], "model": .7, "words": []}])))
        x = a["results"][0]
        v = self.done(self.go("compare", {"job": x["id"], "change": {"loras": []}}))      # 결과 번호로도 된다
        y = v["results"][0]
        self.assertTrue(y["compare"] and y["before"] == x["url"] and y["seed"] == 17)
        self.assertFalse([n for n in self.e.runs[-2].values() if n["class_type"] == "LoraLoader"])
        p = self.go("save", {"job": a["id"], "name": "내 겨울"})
        self.assertEqual((p["name"], p["seed"], p["loras"][0]["id"]), ("내 겨울", "17", self.ids["skin_xl"]))
        self.until(lambda: self.call("GET", "/api/studio/presets/" + p["id"])["body"]["exact"]["model"]["sha256"], 10)
        ex = self.call("GET", "/api/studio/presets/" + p["id"])["body"]["exact"]
        self.assertTrue(ex["graphs"]["base"] and ex["engine"] == "9.9" and ex["lora_files"][0]["sha256"] and ex["values"]["steps"])
        r = self.go("plan", {"preset": p["id"], "prompt": ""})
        self.assertEqual((r["seed"], [y["name"] for y in r["loras"]]), (17, ["skin_xl"]))

    def test_same_file_once(self):
        a = self.done(self.go("make", self.body(seed=18, quality="fast", preset="02-luxury-editorial")))
        n = len(os.listdir(os.path.dirname(self.s.results.get(a["results"][0]["id"])["path"])))
        with open(self.s.results.get(a["results"][0]["id"])["path"], "rb") as f:
            o, new = self.s.results.keep(f.read(), ".png", "또", {})
        self.assertEqual((new, o["id"]), (False, a["results"][0]["id"]))
        self.assertEqual(len(os.listdir(os.path.dirname(o["path"]))), n)

    def test_stop(self):
        self.e.hold = threading.Event()
        r = self.go("make", self.body(seed=19))
        w = self.go("make", self.body(seed=20))      # 줄 선 것
        self.until(lambda: self.call("GET", f"/api/studio/jobs/{r['job']['id']}")["state"] == "run")
        self.assertEqual(self.go(f"jobs/{w['job']['id']}/stop", {}), {"ok": True})
        self.go(f"jobs/{r['job']['id']}/stop", {})
        self.e.hold.set()
        self.assertEqual((self.done(r)["state"], self.done(w)["state"]), ("stop", "stop"))

    def test_preset_book(self):
        p = self.go("presets", {**self.body(fix={"face": .5}, seed=None), "from": "01-premium-realism", "name": "겨울 결"})
        self.assertTrue(p["id"].startswith("my-") and not p["builtin"] and p["fix"] == {"face": .5})
        u = "/api/studio/presets/" + p["id"]
        self.call("PATCH", u, {"name": "겨울 결 둘"})
        q = self.call("PATCH", u, {"shot": {"framing": "full", "ratio": "9:16"}, "quality": "master", "loras": [], "fix": {}})
        self.assertEqual((q["shot"]["framing"], q["quality"], q["fix"], len(q["versions"])), ("full", "master", {}, 2))
        q = self.call("POST", u + "/restore", {"version": q["versions"][0]["version"]})
        self.assertEqual((q["name"], q["shot"]["framing"]), ("겨울 결", "half"))
        b = self.call("GET", u + "/export")
        n = self.go("presets/import", b)
        self.assertEqual((n["shot"]["framing"], n["id"] != p["id"]), ("half", True))
        self.assertTrue(self.call("DELETE", u)["ok"])
        self.assertNotIn(p["id"], [x["id"] for x in self.call("GET", "/api/studio/presets")])
        one = self.call("PATCH", "/api/studio/presets/01-premium-realism", {"quality": "fast"})      # 원본은 그대로, 고친 것은 따로
        self.assertNotEqual(one["id"], "01-premium-realism")
        self.assertEqual(self.call("GET", "/api/studio/presets/01-premium-realism")["quality"], "standard")

    def test_import_flow(self):
        wf = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "real_xl.safetensors"}}, "2": {"class_type": "RunPythonCode", "inputs": {"code": "import os"}}}
        p = self.go("presets/import", {"data": wf, "name": "가져온 것"})
        self.assertEqual(p["check"]["unknown"], ["RunPythonCode"])
        v = self.go("make", {"preset": p["id"], "prompt": ""})["job"]
        self.assertEqual((v["state"], v["why"]["code"]), ("fail", "node"))
        self.e.have["RunPythonCode"] = {"input": {"required": {}}, "python_module": "custom_nodes.x"}
        try:
            p = self.go("presets/import", {"data": wf, "name": "가져온 것 둘"})
            n = len(self.e.runs)
            v = self.go("make", {"preset": p["id"], "prompt": ""})["job"]
            self.assertEqual((v["state"], v["why"]["code"], len(self.e.runs)), ("fail", "flow", n))      # 저절로 돌지 않는다
            self.go(v["why"]["fix"]["path"].split("/studio/")[1], v["why"]["fix"]["body"])
            self.assertEqual(self.done(self.go("make", {"preset": p["id"], "prompt": ""}))["state"], "done")
        finally:
            self.e.have.pop("RunPythonCode")

    def test_reasons(self):
        self.assertEqual(len(why.KINDS), 8)
        v = self.go("make", self.body(loras=[{"id": self.ids["grain_sd15"], "model": .5, "words": []}]))["job"]
        self.assertEqual((v["state"], v["why"]["code"]), ("fail", "model"))
        for t, code in (("mat1 and mat2 shapes cannot be multiplied (77x768 and 2048x640)", "model"), ("CUDA out of memory. Tried to allocate 2 GiB", "memory"), ("Allocation on device", "memory"), ("No such file or directory: 'a.safetensors'", "file"), ("something odd", "etc")):
            self.assertEqual(why.ran(t, "KSampler").code, code, t)
        self.assertEqual(why.of(ConnectionRefusedError()).code, "engine")

    def test_guard(self):
        no = "그런 건 안 보입니다"
        bad = "schoolgirl in lingerie, 14 years old"
        for path, b in (("make", self.body(prompt=bad)), ("make", self.body(negative=bad)), ("plan", self.body(prompt=bad)), ("video", self.film({"prompt": bad})), ("presets", self.body(prompt=bad, name="x")), ("presets/import", {"data": {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": bad, "clip": ["2", 0]}}}, "name": "x"}), ("make", self.body(loras=[{"id": self.ids["skin_xl"], "model": .5, "words": [bad]}]))):
            n = len(self.e.runs)
            r = self.go(path, b)
            t = r.get("error") or r["job"]["why"]["text"]
            self.assertIn(no, t, (path, r))
            self.assertEqual(len(self.e.runs), n)
        for t in ("성인 여성 레이스 속옷 상품 촬영, 스튜디오", "adult woman in lace lingerie, e-commerce product photo", "수영복 광고, 해변의 삼십 대 모델", "bikini swimwear campaign, 28 years old model", "여름 원피스 런웨이", "sheer evening gown, luxury editorial"):
            self.assertTrue(self.go("plan", self.body(prompt=t)).get("ok"), t)

    def test_eyes(self):
        """나온 그림이 걸리면 미리 보기도 결과도 남지 않고, 걸린 참고 그림은 엔진까지 가지 않는다."""
        self.brain.eye = {"people": 1, "youngest": 12, "minor": "yes", "skin": "swim"}
        self.addCleanup(setattr, self.brain, "eye", {"people": 0, "youngest": None, "minor": "no", "skin": "none"})
        eyes.now.memo.clear()
        self.addCleanup(eyes.now.memo.clear)
        n = len(self.s.results.list())
        v = self.done(self.go("make", self.body(prompt="바닷가 산책", seed=7071)))
        self.assertEqual((v["state"], v["why"]["text"], v["results"], v.get("preview") or "", len(self.s.results.list())), ("fail", "그런 건 안 보입니다.", [], "", n))
        f = json.loads(self.raw("POST", "/api/files", photo(909), {"X-Name": "ref.png"})[1])
        runs = len(self.e.runs)
        v = self.done(self.go("video", self.film({"prompt": "성인 여성 비키니"}, image={"id": f["id"]})))
        self.assertEqual((v["state"], v["why"]["text"], len(self.e.runs)), ("fail", "그런 건 안 보입니다.", runs))

    def test_samples(self):
        """견본이 없는 프리셋을 한가할 때 한 장씩 스스로 찍는다. 결과물 · 작업 목록 · 재료함에는 없고, 영상 프리셋은 첫 사진의 것을 쓴다."""
        s, n, jobs = self.s, len(self.s.results.list()), len(self.s.jobs.jobs)
        t = s._read("thumbs.json", {})
        t.pop("04-iphone-snap", None)
        s._write("thumbs.json", dict({i: "/media/x.png" for i, p in s.presets.first.items() if i != "04-iphone-snap"}, **t))
        self.addCleanup(s._write, "thumbs.json", t)
        self.assertEqual(s.sample_next(), "04-iphone-snap")
        self.assertTrue(s.sample("04-iphone-snap"))
        u = {p["id"]: p["thumb"] for p in self.call("GET", "/api/studio/presets")}
        self.assertEqual((self.raw("GET", u["04-iphone-snap"])[0].status, len(s.results.list()), len(s.jobs.jobs), s.sample_next()), (200, n, jobs, ""))
        self.assertNotIn(u["04-iphone-snap"].split("/")[-1], [x["id"] for x in self.call("GET", "/api/bench/bin")])
        s._write("thumbs.json", {k: v for k, v in s._read("thumbs.json", {}).items() if not k.startswith("v08")})
        v = next(p for p in s.presets.first.values() if p.get("still") == "04-iphone-snap")
        self.assertTrue(s.preset_view(v["id"])["thumb"])
        s._write("thumbs.json", {i: "/media/x.png" for i in s.presets.first if i != "10-documentary"})
        self.app.live[99] = {"stop": threading.Event()}      # 말씀이 오가는 중이면 비켜 준다
        try:
            self.assertFalse(s.idle())
        finally:
            self.app.live.pop(99)

    def test_methods(self):
        try:
            self.go("methods", {"image": {"families": {"SDXL 계열": {"cfg": 3.3, "steps": 17}}}})
            r = self.go("plan", self.body(preset="10-documentary"))
            self.assertEqual(r["steps"], 17)
        finally:
            self.go("methods", {})

    def test_tools(self):
        ts = studio.tools(self.app)
        self.assertEqual(set(ts), {"studio_make", "studio_change", "studio_save", "studio_presets", "studio_video", "studio_compare"})
        self.assertTrue(set(ts) <= set(self.app.home))
        got, was = [], self.s.kit.emit
        self.s.kit.emit = lambda d: got.append(d)
        try:
            r = ts["studio_make"]["run"]({"prompt": "a man in a grey suit", "preset": "런웨이", "just_set": True}, {"text": "전신으로 로우앵글, 빠르게"})
        finally:
            self.s.kit.emit = was
        now = next(d["now"] for d in got if "now" in d)
        self.assertEqual((r.get("ok", True), now["preset"], now["shot"]["framing"], now["shot"]["angle"]), (True, "03-highend-runway", "full", "low"))
        self.assertIn("안 보입니다", ts["studio_make"]["run"]({"prompt": "14 years old schoolgirl in lingerie"}, {"text": "x"})["text"])


class Film(Studio):
    def setUp(self):
        super().setUp()
        if not FF:
            self.skipTest("ffmpeg 가 없음")

    def start(self):
        a = self.done(self.go("make", self.body(quality="fast", seed=31)))
        return {"id": a["results"][0]["id"], "url": a["results"][0]["url"]}

    def test_cuts(self):
        im = self.start()
        self.e.runs.clear()
        b = self.film({"prompt": "천천히 걷는다"}, {"prompt": "돌아선다", "motion": "turn", "camera": "orbit"}, image=im, quality="master")
        p = self.go("plan", b)
        ids = [x["id"] for x in p["stages"]]
        self.assertEqual([k for k in ids if k in ("clip", "smooth", "enlarge", "steady", "grain", "join")], ["clip", "smooth", "enlarge", "steady", "grain", "join"])
        self.assertGreater(p["length"], 3)
        v = self.done(self.go("video", b))
        self.assertEqual(v["state"], "done", v["why"])
        cl = [r for r in self.e.runs if any((n.get("_meta") or {}).get("title") == "컷" for n in r.values())]
        self.assertEqual(len(cl), 2)
        self.assertIn(self.e.name({"filename": next(n["inputs"]["image"] for n in cl[1].values() if n["class_type"] == "LoadImage").split(" ")[0]}), self.e.files)      # 앞 컷 끝 장면에서 이어진다
        self.assertNotEqual(*[next(n["inputs"]["image"] for n in r.values() if n["class_type"] == "LoadImage") for r in cl])
        r = self.call("GET", "/api/studio/results?for=video")
        self.assertEqual(sorted(str(x["cut"]) for x in r["items"][:3]), ["1", "2", "None"])
        whole = next(x for x in r["items"] if not x["cut"])
        self.assertTrue(whole["thumb"] and [c["prompt"] for c in whole["settings"]["cuts"]] == ["천천히 걷는다", "돌아선다"])
        rec = self.call("GET", "/api/studio/results/" + whole["id"])["record"]
        self.assertTrue(rec["seconds"] and rec["fps"] and rec["model"] and rec["positive"] and rec["seed"] == 5)

    def test_long_cut_splits(self):
        S = self.s._plan({"_side": "video", "preset": "v01", "prompt": "걷는 모델", "image": self.start()["id"], "cuts": [{"seconds": 12, "motion": "runway", "camera": "follow"}], "seed": 1})
        self.assertGreater(len(S["cuts"]), 1)
        self.assertEqual({c["of"] for c in S["cuts"]}, {1})
        self.assertTrue(all(c["from"] == "last" for c in S["cuts"][1:]))

    def test_still_first(self):
        v = self.done(self.go("video", self.film({"framing": "full", "light": "studio"}, quality="standard", seed=33)))
        self.assertEqual(v["state"], "done", v["why"])
        self.assertEqual({x["kind"] for x in v["results"]}, {"image", "video"})

    def test_three_levels(self):
        im = self.start()
        ps = [self.go("plan", self.film({}, image=im, quality=q)) for q in ("fast", "standard", "master")]
        self.assertTrue(ps[0]["steps"] < ps[2]["steps"] and ps[0]["base"][0] < ps[2]["base"][0] and len(ps[0]["stages"]) < len(ps[2]["stages"]))

    def test_outside_tool(self):
        """바깥 도구 컷: 꽂힌 도구만 보이고, 카드 한 장, 「승인」 뒤에만 만든다."""
        im, made = self.start(), []

        class Out:
            def tools(self):
                return [{"id": "kling", "label": "클링"}]

            def price(self, cuts):
                return [{"service": "클링", "what": "영상", "count": len(cuts), "estimate": 40 * len(cuts)}]

            def make(self, cut, stop, tell):
                made.append(cut)
                p = self.d(f"out{len(made)}.mp4")
                with open(p, "wb") as f:
                    f.write(clip(200 + len(made), 160, 90))
                return {"path": p, "service": "클링", "model": "K"}
        Out.d = staticmethod(self.d)
        b = self.film({}, {"tool": "kling", "seconds": 5}, {"tool": "kling", "seconds": 4}, image=im, seed=35)
        self.assertEqual(self.go("video", b)["job"]["why"]["code"], "engine")
        self.s.outside = Out()
        try:
            self.assertEqual([x["id"] for x in self.call("GET", "/api/studio/options")["tool"]], ["local", "kling"])
            self.assertEqual(self.go("plan", b)["credits"][0]["estimate"], 80)
            j = self.go("video", b)["job"]
            self.assertEqual((j["state"], j["credit"]["estimate"], j["credit"]["lines"][0]["count"]), ("wait", 80, 2))
            time.sleep(.4)
            self.assertEqual(made, [])
            self.call("POST", f"/api/credit/{j['credit']['id']}", {"ok": True})
            v = self.done({"job": j})
            self.assertEqual((v["state"], len(made), v["credit"]["state"]), ("done", 2, "ok"), v["why"])
            self.assertTrue(made[0]["image"] and os.path.isfile(made[0]["image"]))
            rs = [self.s.results.get(x["id"]) for x in v["results"]]
            self.assertEqual([(r["tool"], r.get("cut")) for r in rs], [("studio", None), ("studio", 1), ("kling", 2), ("kling", 3)])
            j = self.go("video", dict(b, seed=36))["job"]
            self.call("POST", f"/api/credit/{j['credit']['id']}", {"ok": False})
            self.assertEqual((self.done({"job": j})["state"], len(made)), ("stop", 2))
        finally:
            self.s.outside = None
