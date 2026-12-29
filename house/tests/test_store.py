# -*- coding: utf-8 -*-
"""창고(가짜 허깅페이스 · 씨비타이 · 올라마 · ComfyUI): 찾기 → 받기 → 끊김 → 이어받기 → 지문 → 놓기 → 짝 받기 → 그려 보기 → 끼우기 → 되돌리기."""
import os
import struct
import time
import unittest
import zlib

import base
import flows
import sites
from fakes import LORA_XL, SDXL, ZIMG, gguf, st

BODY = os.urandom(3 << 20)


class Shop(base.House):
    tools = ("comfy_image",)
    sites = comfy = True

    @classmethod
    def tearDownClass(cls):
        sites.mf.free_bytes = cls.free
        super().tearDownClass()

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        n = cls.net
        cls.free = sites.mf.free_bytes      # 시험하는 PC 의 남은 디스크에 따라 답이 달라지지 않게
        sites.mf.free_bytes = lambda p: 500 << 30
        n.put_hf("maker/zimage-pretty", {"아무이름.safetensors": st(ZIMG, body=BODY)}, tags=["diffusion-single-file"], pipeline_tag="text-to-image")
        n.put_hf("comfyanonymous/flux_text_encoders", {"clip_l.safetensors": b"c" * 900, "t5xxl_fp16.safetensors": b"t" * 900})
        n.put_hf("Comfy-Org/Z-Image-Turbo", {"split_files/text_encoders/qwen_3_4b.safetensors": st({"model.layers.0.self_attn.q_proj.weight": (2560, 2560)}), "split_files/vae/ae.safetensors": st({"decoder.conv_in.weight": (512, 16, 3, 3), "encoder.conv_in.weight": (128, 3, 3, 3)})})
        n.put_civ(11, 111, "Great XL.safetensors", st(SDXL, body=BODY[:900000]), kind="Checkpoint")
        n.put_civ(12, 121, "shiny_detail.safetensors", st(LORA_XL, {"ss_output_name": "shiny"}, BODY[:500000]))
        n.put_hf("maker/talker-35B-A3B-GGUF", {"talker-35B-A3B-Q4_K_M.gguf": gguf("qwen35moe", **{"qwen35moe.context_length": 4096}) + BODY[:300000], "talker-35B-A3B-Q8_0.gguf": gguf("qwen35moe", **{"qwen35moe.context_length": 4096}) + BODY}, tags=["gguf"], pipeline_tag="text-generation")

    def job(self, i, *want, sec=30):
        return self.until(lambda: next((j for j in [self.call("GET", f"/api/store/jobs/{i}")] if j["state"] in want), None), sec)

    def get(self, **b):
        return self.call("POST", "/api/store/get", b)["job"]["id"]

    def slots(self):
        return self.call("GET", "/api/shelf")["slots"]

    def mine(self, word):
        return next(x for x in self.call("GET", "/api/shelf")["items"] if word in x["name"] or word in x["key"])

    def test_a_search_and_item(self):
        r = self.call("GET", "/api/store/search?site=all&q=&kind=")
        self.assertEqual({x["site"] for x in r["items"]}, {"hf", "civitai"})
        x = self.call("GET", "/api/store/item?site=hf&ref=maker/talker-35B-A3B-GGUF")
        self.assertEqual([f["fits"] for f in x["files"]], ["좋음", "좋음"])
        self.assertTrue(x["files"][0]["speed"]["moe"] and "추정" in x["files"][0]["why"])
        self.assertEqual([f["file"] for f in x["files"] if f["pick"]], ["talker-35B-A3B-Q8_0.gguf"])
        x = self.call("GET", "/api/store/item?site=civitai&ref=12")
        self.assertEqual((x["trigger"], x["ref"], x["versions"][0]["name"]), ("magicword", "12@121", "v1"))

    def test_b_cut_resume_pairs_trial_use(self):
        """이름만으로는 알 수 없는 파일: 두 번 끊겨도 이어 받고, 속으로 가려 제자리에 놓고, 짝 둘을 스스로 받고, 그려 본 뒤 끼운다."""
        k = "hf/maker/zimage-pretty/아무이름.safetensors"
        self.net.cut[k] = 2
        chk = self.call("GET", "/api/store/check?site=hf&ref=maker/zimage-pretty")
        self.assertEqual((chk["ok"], chk["family"], chk["folder"]), (True, "Z-Image", "diffusion_models"))
        j = self.job(self.get(site="hf", ref="maker/zimage-pretty", use=True), "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))
        ranges = [r for p, _a, r in self.net.seen if p == "cdn/" + k and r and not r.startswith("bytes=0-")]
        self.assertGreaterEqual(len(ranges), 2)      # 받던 데서 이었다
        with open(self.d("comfy", "models", "diffusion_models", "아무이름.safetensors"), "rb") as f:
            self.assertEqual(f.read(), self.net.data[k])
        self.assertTrue(os.path.isfile(self.d("comfy", "models", "text_encoders", "qwen_3_4b.safetensors")) and os.path.isfile(self.d("comfy", "models", "vae", "ae.safetensors")))
        self.assertEqual(self.slots()["image_real"], "diffusion_models/아무이름.safetensors")
        wf = self.eng.got[-1]
        self.assertEqual((wf["4"]["inputs"]["width"], wf["5"]["inputs"]["steps"]), (512, 6))
        self.assertEqual(os.listdir(self.d("그림")), [])      # 시험 그림은 남기지 않는다

    def test_c_bad_print(self):
        """지문이 다르면 쓰지 않는다."""
        self.net.put_hf("maker/zimage-bad", {"b.safetensors": st(ZIMG, body=b"1" * 5000)})
        self.net.hf["maker/zimage-bad"]["siblings"][0]["lfs"]["sha256"] = "0" * 64
        j = self.job(self.get(site="hf", ref="maker/zimage-bad"), "done", "fail")
        self.assertEqual(j["state"], "fail")
        self.assertFalse(os.path.exists(self.d("comfy", "models", "diffusion_models", "b.safetensors")))

    def test_d_key_first(self):
        """열쇠가 필요하면 시작하기 전에 할 일 하나를 보이고, 넣는 순간 저절로 받는다. 열쇠는 그 사이트에만 간다."""
        self.net.put_civ(13, 131, "locked.safetensors", st(LORA_XL, body=b"L" * 9000))
        self.net.closed["civ/131"] = "비밀열쇠abcdef123456".replace("비밀열쇠", "key")
        r = self.call("POST", "/api/store/get", {"site": "civitai", "ref": "13"})
        self.assertEqual((r["need"]["what"], r["job"]["state"], r["job"]["got"]), ("key", "pause", 0))
        self.assertIn("열쇠를 한 번 넣으면", r["job"]["note"])
        self.assertEqual(self.call("PUT", "/api/keys", {"civitai": "keyabcdef123456"}), {"hf": False, "civitai": True})
        j = self.job(r["job"]["id"], "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))
        self.assertTrue(any(k == "Bearer keyabcdef123456" for p, k, _r in self.net.seen if p.startswith("/api/download/")))
        self.assertFalse([p for p, k, _r in self.net.seen if p.startswith("cdn/") and k])
        for name in ("house.log",):
            with open(self.d(name), encoding="utf-8") as f:
                self.assertNotIn("keyabcdef123456", f.read())
        self.assertNotIn(b"keyabcdef123456", self.raw("GET", "/api/keys")[1] + self.raw("GET", "/api/store/jobs")[1])

    def test_e_agree_first(self):
        self.net.put_hf("maker/gated-xl", {"g.safetensors": st(LORA_XL, body=b"g" * 5000)}, tags=["lora"], gated="auto")
        self.net.closed["hf/maker/gated-xl/g.safetensors"] = "agree"
        self.call("PUT", "/api/keys", {"hf": "hf_keyabcdefgh"})
        r = self.call("POST", "/api/store/get", {"site": "hf", "ref": "maker/gated-xl"})
        self.assertEqual((r["need"]["what"], r["need"]["url"]), ("agree", self.net.url + "/maker/gated-xl"))
        del self.net.closed["hf/maker/gated-xl/g.safetensors"]      # 주인이 동의 단추를 눌렀다
        j = self.job(r["job"]["id"], "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))

    def test_f_disk_first(self):
        import sites
        old = sites.mf.free_bytes
        self.net.put_hf("maker/zimage-big", {"big.safetensors": st(ZIMG, body=b"2" * 4000000)})
        sites.mf.free_bytes = lambda d: 1000
        try:
            r = self.call("POST", "/api/store/get", {"site": "hf", "ref": "maker/zimage-big"})
            self.assertEqual(r["need"]["what"], "disk")
        finally:
            sites.mf.free_bytes = old
        j = self.job(r["job"]["id"], "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))

    def test_g_elsewhere(self):
        """원래 곳에서 사라지면 지문이 같은 파일을 다른 저장소에서 이어 받는다."""
        b = st(LORA_XL, body=b"s" * 7000)
        self.net.put_hf("first/soft_glow", {"soft_glow.safetensors": b}, tags=["lora"])
        self.net.put_hf("second/copies", {"x/soft_glow.safetensors": b}, tags=["lora"])
        self.net.gone.add("hf/first/soft_glow/soft_glow.safetensors")
        j = self.job(self.get(site="hf", ref="first/soft_glow"), "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))
        self.assertTrue(any(p == "cdn/hf/second/copies/x/soft_glow.safetensors" for p, _k, _r in self.net.seen))

    def test_h_slow_reconnect(self):
        """아주 느려지면 끊고 처음 주소부터 새로 잇는다."""
        import sites
        g = sites._Fetch(None, sites.Blocked)
        g.ctx, g.t0, g.slow_at = sites._Ctx(lambda *a: None), time.time() - 400, time.time() - 60
        g.ctx.speed = 1000
        with self.assertRaises(sites.mf._Retry):
            g._cancel_check()
        g._cancel_check()      # 바로 또 끊지는 않는다

    def test_i_pause_restart(self):
        """멈춤 · 이어받기, 그리고 껐다 켜도 이어진다."""
        self.net.put_hf("maker/zimage-long", {"long.safetensors": st(ZIMG, body=os.urandom(6 << 20))})
        self.net.slow = 0.02
        try:
            i = self.get(site="hf", ref="maker/zimage-long")
            self.until(lambda: self.call("GET", f"/api/store/jobs/{i}")["got"] > 500000)
            self.call("POST", f"/api/store/jobs/{i}", {"do": "pause"})
            time.sleep(0.4)
            a = self.call("GET", f"/api/store/jobs/{i}")
            self.assertEqual(a["state"], "pause")
            self.call("POST", f"/api/store/jobs/{i}", {"do": "resume"})
            self.until(lambda: self.call("GET", f"/api/store/jobs/{i}")["got"] > a["got"])
            type(self).down()
            type(self).up()
            self.assertIn(self.call("GET", f"/api/store/jobs/{i}")["state"], ("run", "wait"))
        finally:
            self.net.slow = 0
        self.assertEqual(self.job(i, "done", "fail")["state"], "done")
        with open(self.d("comfy", "models", "diffusion_models", "long.safetensors"), "rb") as f:
            self.assertEqual(f.read(), self.net.data["hf/maker/zimage-long/long.safetensors"])

    def test_j_fail_keeps_old(self):
        """그려 보다 멈추면 앞 모델이 그대로 살아 있고, 까닭과 할 일이 보인다."""
        was = self.slots()["image_real"]
        self.eng.bad = lambda wf: "CUDA out of memory" if any("Great" in str(v) for n in wf.values() for v in n["inputs"].values()) else ""
        try:
            j = self.job(self.get(site="civitai", ref="11", use=True), "done", "fail")
        finally:
            self.eng.bad = lambda wf: ""
        self.assertEqual(j["state"], "fail")
        self.assertIn("메모리가 모자라", j["error"])
        self.assertIn("앞 모델이 그대로", j["error"])
        self.assertEqual(self.slots()["image_real"], was)
        self.call("POST", f"/api/store/jobs/{j['id']}", {"do": "resume"})      # 이어 누르면 받은 것은 그대로 두고 다시 끼운다
        self.assertEqual(self.job(j["id"], "done")["state"], "done")
        self.assertEqual(self.slots()["image_real"], "checkpoints/Great XL.safetensors")

    def test_k_lora_match(self):
        """LoRA: 계열이 맞는지 보이고, 안 맞으면 맞는 모델로 같이 바꾼다."""
        if "Great" not in str(self.call("GET", "/api/shelf")):
            self.job(self.get(site="civitai", ref="11"), "done")
        self.job(self.get(site="hf", ref="maker/zimage-pretty"), "done")
        self.job(self.get(site="civitai", ref="12"), "done")
        z, xl, lo = self.mine("zimage-pretty"), self.mine("Great"), self.mine("shiny")
        self.call("POST", f"/api/shelf/{z['id']}/use", {"slot": "image_real"})
        self.until(lambda: self.slots()["image_real"] == z["key"])
        lo = self.mine("shiny")
        self.assertEqual((lo["base"], lo["fits"], lo["swap"]["id"], lo["trigger"]), ("SDXL 계열", False, xl["id"], "magicword"))
        self.call("POST", f"/api/shelf/{lo['id']}/use", {"slot": "loras", "strength": 0.6, "with": xl["id"]})
        s = self.until(lambda: self.slots()["loras"] and self.slots())
        self.assertEqual((s["image_real"], s["loras"][0]["strength"]), (xl["key"], 0.6))
        self.assertTrue(self.mine("shiny")["fits"])
        # 다음 그림부터 바로 그 모델과 LoRA 로
        self.brain.plan = lambda b: [{"call": ("comfy_image", {"prompt": "a red apple", "subject": "object"})}] if not self.said(b)[1] else ["그렸습니다"]
        m = self.talk("사과 그려 줘")["messages"][-1]
        self.assertEqual((m["tools"][0]["state"], len(m["tools"][0]["media"])), ("done", 1), m["tools"])
        wf = str(self.eng.got[-1])
        self.assertTrue("Great XL.safetensors" in wf and "shiny_detail.safetensors" in wf and "magicword" in wf, wf)
        r, d = self.raw("GET", m["tools"][0]["media"][0])
        self.assertEqual((r.status, d[:4]), (200, b"\x89PNG"))

    def test_l_unknown_borrow(self):
        """모르는 계열: 예시 그림에 든 작업 틀을 가져와 자리로 만든다."""
        odd = {"strange.block.0.weight": (77, 77), "strange.block.1.weight": (77, 77)}
        wf = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "other.safetensors", "weight_dtype": "default"}}, "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "a castle", "clip": ["1", 0]}},
              "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "bad", "clip": ["1", 0]}}, "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 800, "height": 800, "batch_size": 1}},
              "5": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "seed": 3, "steps": 20}}, "6": {"class_type": "SaveImage", "inputs": {"images": ["5", 0]}}}
        t = b"prompt\0" + base.json.dumps(wf).encode()
        png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(t)) + b"tEXt" + t + struct.pack(">I", zlib.crc32(b"tEXt" + t)) + struct.pack(">I", 0) + b"IEND" + b"\0" * 4
        self.net.put_hf("maker/oddity", {"odd-v1.safetensors": st(odd, body=b"o" * 9000), "example.png": png}, pipeline_tag="text-to-image")
        j = self.job(self.get(site="hf", ref="maker/oddity", file="odd-v1.safetensors", use=True), "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))
        x = self.mine("oddity")
        self.assertIn(x["key"], self.slots().values())
        got = self.eng.got[-1]
        self.assertEqual((got["1"]["inputs"]["unet_name"], got["4"]["inputs"]["width"]), ("odd-v1.safetensors", 512))
        self.assertIn("red apple", got["2"]["inputs"]["text"])

    def test_m_unknown_by_hand(self):
        """예시도 없으면 주인이 종류를 고른다. 자리가 다르면 옮겨 놓고 그려 본다."""
        self.net.put_hf("maker/mute", {"mute.safetensors": st({"odd.weight": (3, 3)}, body=b"m" * 9000)}, pipeline_tag="text-to-image")
        j = self.job(self.get(site="hf", ref="maker/mute", use=True), "done", "fail")
        self.assertEqual(j["state"], "fail")
        self.assertIn("종류를 직접 골라 끼우면 됩니다", j["error"])
        x = self.mine("mute")
        self.assertTrue(x["ask_kind"])
        r = self.call("POST", f"/api/shelf/{x['id']}/use", {"kind": "image", "family": "SDXL 계열"})
        j = self.job(r["job"]["id"], "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))
        self.assertIn("checkpoints/mute.safetensors", self.slots().values())

    def test_n_gguf_brain(self):
        """두뇌: 올라마가 못 받는 곳이면 집이 받아서 넣고, 한마디 시켜 본 뒤 끼운다."""
        j = self.job(self.get(site="hf", ref="maker/talker-35B-A3B-GGUF", use=True), "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))
        self.assertEqual(self.slots()["brain"], "talker-35b-a3b-q8_0:latest")
        self.assertEqual(list(self.brain.blobs.values())[-1], self.net.data["hf/maker/talker-35B-A3B-GGUF/talker-35B-A3B-Q8_0.gguf"])
        self.call("PUT", "/api/settings", {"brain": "brain-a:latest"})
        self.until(lambda: self.slots()["brain"] == "brain-a:latest")
        self.call("PUT", "/api/settings", {"flip": True})      # 두 두뇌 오가기
        self.until(lambda: self.slots()["brain"] == "brain-b:latest")

    def test_o_remove_restore_undo(self):
        self.job(self.get(site="civitai", ref="12"), "done")
        x = self.mine("shiny")
        self.call("POST", f"/api/shelf/{x['id']}/use", {"slot": "loras"})
        n = len(self.slots()["loras"])
        self.call("POST", f"/api/shelf/{x['id']}/remove", {})
        self.assertFalse(any(y["id"] == x["id"] for y in self.call("GET", "/api/shelf")["items"]))
        self.assertEqual(len(self.slots()["loras"]), n - 1)
        self.assertEqual(self.call("GET", "/api/shelf?trash=1")["trash"][0]["id"], x["id"])
        self.call("POST", f"/api/shelf/{x['id']}/restore", {})
        self.assertEqual(self.mine("shiny")["id"], x["id"])
        self.call("POST", "/api/sets/prev/use", {})
        self.assertEqual(len(self.slots()["loras"]), n)
        i = self.call("POST", "/api/sets", {"name": "밤 한 벌"})["id"]
        self.call("POST", f"/api/shelf/{x['id']}/use", {"slot": "loras", "off": True})
        self.call("POST", f"/api/sets/{i}/use", {})
        self.assertEqual(len(self.slots()["loras"]), n)

    def test_p_paste_url(self):
        r = self.call("POST", "/api/store/get", {"ref": f"{self.net.other.url}/models/12?modelVersionId=121"})
        j = self.job(r["job"]["id"], "done", "fail")
        self.assertEqual((j["state"], j["error"]), ("done", ""))

    def test_q_wrong_place(self):
        """LoRA 를 「모델」 이라고 올려 둔 것도 속을 보고 LoRA 자리에."""
        self.net.put_civ(15, 151, "really_a_model.safetensors", st(LORA_XL, body=b"w" * 900), kind="Checkpoint")
        self.job(self.get(site="civitai", ref="15"), "done")
        self.assertTrue(os.path.isfile(self.d("comfy", "models", "loras", "really_a_model.safetensors")))

    def test_r_talk_during_get(self):
        """받는 동안에도 대화는 그대로 된다."""
        self.net.put_hf("maker/zimage-slow", {"slow.safetensors": st(ZIMG, body=os.urandom(4 << 20))})
        self.net.slow = 0.03
        try:
            i = self.get(site="hf", ref="maker/zimage-slow")
            self.brain.plan = lambda b: ["네"]
            t = time.time()
            self.assertEqual(self.talk("안녕")["messages"][-1]["text"], "네")
            self.assertLess(time.time() - t, 1)
            self.assertIn(self.call("GET", f"/api/store/jobs/{i}")["state"], ("run", "wait"))
        finally:
            self.net.slow = 0
        self.job(i, "done")


class Flows(unittest.TestCase):
    def test_every_family_has_a_flow(self):
        """계열마다: 짝이 다 있으면 틀이 짜이고, 없으면 무엇이 모자란지 안다."""
        for fam, sub, folder, whole in (("SD 1.5", "", "checkpoints", True), ("SDXL 계열", "", "checkpoints", True), ("SDXL 계열", "", "diffusion_models", False), ("SD 1.5", "", "diffusion_models", False), ("SD 3", "", "checkpoints", True), ("SD 3", "", "checkpoints", False),
                                        ("Flux 1", "", "diffusion_models", False), ("Flux 1", "", "checkpoints", True), ("Flux 2 Dev", "", "diffusion_models", False), ("Flux 2 Klein", "4b", "diffusion_models", False), ("Flux 2 Klein", "9b", "diffusion_models", False),
                                        ("Qwen-Image", "", "diffusion_models", False), ("Z-Image", "", "diffusion_models", False), ("Chroma", "", "diffusion_models", False), ("Lumina 2", "", "checkpoints", True), ("Lumina 2", "", "diffusion_models", False),
                                        ("HiDream", "", "diffusion_models", False), ("AuraFlow", "", "checkpoints", True), ("Anima", "", "diffusion_models", False), ("Wan", "t2v", "diffusion_models", False), ("Wan", "1.3b", "diffusion_models", False),
                                        ("Wan", "i2v21", "diffusion_models", False), ("Wan", "5b", "diffusion_models", False), ("LTX", "", "checkpoints", False), ("Hunyuan 영상", "", "diffusion_models", False), ("Mochi", "", "diffusion_models", False)):
            e = {"name": "무명.safetensors", "folder": folder, "family": fam, "sub": sub, "whole": whole, "size": 9}
            with self.subTest(fam=fam, sub=sub, folder=folder):
                files = {}
                have = lambda d: files.get(d, [])      # noqa: E731,B023
                lack = flows.lacking(e, have)
                if lack:
                    with self.assertRaises(flows.Need):
                        flows.build(e, have)
                for k in lack:
                    files.setdefault(flows.PARTS[k][0], []).append(flows.PARTS[k][3].rsplit("/", 1)[-1])
                self.assertEqual(flows.lacking(e, have), [])
                wf = flows.fill(flows.build(e, have), "성", seed=5, size=(512, 512), steps=4)
                txt = str(wf)
                self.assertTrue("성" in txt and "{{" not in txt.replace("{{IMAGE}}", "") and any(n["class_type"].startswith("Save") for n in wf.values()))
                for n in wf.values():      # 이은 곳이 모두 있는 부품인가
                    for v in n["inputs"].values():
                        if isinstance(v, list):
                            self.assertIn(v[0], wf)

    def test_screen_workflow(self):
        """화면용 워크플로 → 엔진용: 칸 값 차례 · 씨앗 뒤 칸 · 지나가는 점."""
        info = {"KSampler": {"input": {"required": {"model": ["MODEL"], "seed": ["INT", {"control_after_generate": True}], "steps": ["INT", {}], "cfg": ["FLOAT", {}]}}}, "Loader": {"input": {"required": {"ckpt_name": [["a"], {}]}}}}
        ui = {"nodes": [{"id": 1, "type": "Loader", "widgets_values": ["x.safetensors"]}, {"id": 2, "type": "Reroute", "inputs": [{"name": "", "link": 5, "type": "*"}]}, {"id": 3, "type": "KSampler", "widgets_values": [77, "randomize", 20, 6.5], "inputs": [{"name": "model", "link": 6, "type": "MODEL"}]},
                        {"id": 4, "type": "낯선부품"}], "links": [[5, 1, 0, 2, 0, "MODEL"], [6, 2, 0, 3, 0, "MODEL"]]}
        wf, lost = flows.to_api(ui, info)
        self.assertEqual((wf["3"]["inputs"], lost), ({"model": ["1", 0], "seed": 77, "steps": 20, "cfg": 6.5}, ["낯선부품"]))


if __name__ == "__main__":
    unittest.main()
