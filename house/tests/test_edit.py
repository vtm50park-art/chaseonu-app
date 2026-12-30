# -*- coding: utf-8 -*-
"""사진 고치기 모델 잇기 · 쓸 곳만 말씀하셔도 비율 · 빠르게 실사 최고로 · 손발이 틀리면 한 번 다시 · 가속."""
import os
import threading
import unittest
import zlib

import base
import conf
import faces
from fakes import ZIMG, st

vf, imf = conf.old("video_flow"), conf.old("image_flow")
QWEN = {"transformer_blocks.0.attn.add_k_proj.weight": (3072, 3072), "img_in.weight": (3072, 64), "txt_in.weight": (3072, 3584), "txt_norm.weight": (3584,)}


def png(w, h):
    c = lambda t, d: len(d).to_bytes(4, "big") + t + d + zlib.crc32(t + d).to_bytes(4, "big")      # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + c(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + b"\x08\x02\0\0\0") + c(b"IDAT", zlib.compress(b"\0" * (w * 3 + 1) * h)) + c(b"IEND", b"")


class Words(unittest.TestCase):
    def test_use_to_ratio(self):
        for t, r in (("미드폼용으로 카페 여자 한 장", "16:9"), ("롱폼용", "16:9"), ("숏폼용 전신 사진", "9:16"), ("숏폼용으로 그려 줘", "9:16"), ("쇼츠용", "9:16"), ("릴스용", "9:16"), ("SNS용으로 그려 줘", "1:1"), ("sns용", "1:1"), ("인스타용 사진", "1:1"),
                     ("인스타 스토리용", "9:16"), ("카드뉴스용", "1:1"), ("유튜브 썸네일로 쓸 그림", "16:9"), ("유튜브 쇼츠용", "9:16"), ("SNS용인데 16:9로", "16:9"), ("SNS용 말고 숏폼용", "9:16")):
            with self.subTest(t=t):
                self.assertEqual(imf.pick_ratio(t, "3:4"), r)
        for t in ("오늘 SNS 봤어?", "카페에 앉은 여자", "유튜브에서 봤는데 멋지더라"):
            self.assertEqual(imf.pick_ratio(t, "3:4"), "3:4", t)

    def test_video_hurry(self):
        files = {k: k + ".safetensors" for k in ("wan_high", "wan_low", "wan_text", "wan_vae")}
        wf, info = vf.build("fast", files, "p", "9:16", 5, 1, "a.png")
        self.assertFalse(vf.hurry(wf, info, ["nice_style.safetensors", "wan2.2_i2v_lightning_4steps_high_noise.safetensors"]))
        self.assertTrue(vf.hurry(wf, info, ["wan2.2_i2v_lightning_4steps_high_noise.safetensors", "wan2.2_i2v_lightning_4steps_low_noise.safetensors"]))
        a, b = wf["12"]["inputs"], wf["13"]["inputs"]
        self.assertEqual((a["steps"], a["cfg"], a["end_at_step"], b["start_at_step"], b["cfg"], info["steps"]), (4, 1.0, 2, 2, 1.0, 4))
        for k, side in (("10", "high"), ("11", "low")):
            self.assertIn(side, wf[wf[k]["inputs"]["model"][0]]["inputs"]["lora_name"])


class Faces(unittest.TestCase):
    def test_each_person_differs(self):
        f = faces.Faces()
        a = [f.words(1, "a korean woman in a cafe", "카페에 앉은 여자") for _ in range(30)]
        self.assertEqual(len(set(a)), 30)
        for x, y in zip(a, a[1:]):
            self.assertFalse(set(x.split(": ")[1].split(", ")) & set(y.split(": ")[1].split(", ")))
        self.assertEqual(f.words(1, "a korean woman at the beach", "같은 사람으로 바닷가에서"), a[-1])
        self.assertNotEqual(f.words(1, "a woman", "다른 사람으로 다시 그려 줘"), a[-1])
        self.assertTrue(f.words(2, "a woman", "같은 사람으로"))
        for p, s in (("a woman with single-lidded eyes", ""), ("a woman", "무쌍에 고양이상"), ("two women laughing", ""), ("a woman from behind", ""), ("a woman", "세 명이 웃는 사진")):
            self.assertEqual(f.words(1, p, s), "", (p, s))


class Edit(base.House):
    tools = ("comfy_image", "comfy_hands")
    comfy = True

    def put(self, folder, name, data=b"x" * 64):
        p = self.d("comfy", "models", folder)
        os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, name), "wb") as f:
            f.write(data)

    def ask(self, name, args, text="", images=()):
        return self.app.hands.run({"group": "comfy_image" if name == "comfy_image" else "comfy_hands", "name": name}, args, {"cid": 1, "text": text, "stop": threading.Event(), "images": list(images), "t0": 0}, lambda t: None)

    def of(self, cls):
        return [n["inputs"] for n in self.eng.got[-1].values() if n["class_type"] == cls]

    def test_a_edit(self):
        self.put("diffusion_models", "qwen_image_edit_2511_fp8mixed.safetensors", st(QWEN))
        self.put("text_encoders", "qwen_2.5_vl_7b.safetensors")
        self.put("vae", "qwen_image_vae.safetensors")
        pic = self.d("그림", "bear.png")
        os.makedirs(os.path.dirname(pic), exist_ok=True)
        with open(pic, "wb") as f:
            f.write(png(900, 1600))
        r = self.ask("comfy_edit", {"prompt": "Change the sweater to blue"}, "스웨터만 파란색으로", [pic])
        self.assertTrue(r["ok"], r["text"])
        self.assertIn("Keep everything else", self.of("TextEncodeQwenImageEditPlus")[0]["prompt"])
        k, z = self.of("KSampler")[0], self.of("EmptySD3LatentImage")[0]
        self.assertEqual((k["steps"], bool(self.of("SaveImage")), z["width"], z["height"]), (28, True, 752, 1392))
        self.assertEqual(len(r["media"]), 1)
        for n in (4, 8):
            self.put("loras", f"Qwen-Image-Edit-2511-Lightning-{n}steps-V1.0-bf16.safetensors")
        for say, n in (("파란색으로", 8), ("빨리 파란색으로", 4), ("최고 화질로 파란색으로", 28)):
            self.assertTrue(self.ask("comfy_edit", {"prompt": "Change the sweater to blue"}, say, [pic])["ok"])
            k = self.of("KSampler")[0]
            self.assertEqual((k["steps"], k["cfg"] == 1.0, len(self.of("LoraLoaderModelOnly"))), (n, n < 28, int(n < 28)), say)

    def test_b_three_ways(self):
        self.put("diffusion_models", "qwen_image_2512_fp8_e4m3fn.safetensors", st(QWEN))
        self.put("text_encoders", "qwen_2.5_vl_7b.safetensors")
        self.put("vae", "qwen_image_vae.safetensors")
        self.put("diffusion_models", "z_image_turbo_bf16.safetensors", st(ZIMG))
        self.put("text_encoders", "qwen_3_4b.safetensors")
        self.put("vae", "ae.safetensors")
        self.put("loras", "Qwen-Image-2512-Lightning-8steps-V1.0-bf16.safetensors")
        a = {"prompt": "a woman standing in a cafe, full body", "subject": "person"}
        for say, model, fast in (("숏폼용 전신 사진", "qwen_image_2512", 1), ("숏폼용 전신 사진 빨리", "z_image_turbo", 0), ("숏폼용 전신 사진 최고 화질로", "qwen_image_2512", 0)):
            r = self.ask("comfy_image", dict(a), say)
            self.assertTrue(r["ok"], r["text"])
            t = str(self.eng.got[-1])
            self.assertIn(model, t, say)
            self.assertIn("a distinct individual", t)
            self.assertIn("big toes on the inner side", t)
            self.assertEqual("2512-Lightning-8steps" in t, bool(fast), say)
            if fast:
                self.assertEqual((self.of("KSampler")[0]["steps"], self.of("KSampler")[0]["cfg"]), (8, 1.0))
            n = next(x["inputs"] for x in self.eng.got[-1].values() if "width" in x["inputs"] and "height" in x["inputs"])
            self.assertLess(n["width"] / n["height"], 0.6)
        self.call("PUT", "/api/settings", {"draw_pace": "fast"})
        self.assertEqual((self.call("GET", "/api/state")["draw_pace"], self.app.hands.pace("한 장"), self.app.hands.pace("실사로 한 장"), self.app.hands.pace("빨리 말고 최고로")), ("fast", "fast", "real", "best"))
        self.call("PUT", "/api/settings", {"draw_pace": "real"})

    def home(self, name, args, text=""):
        return self.app.hands.run({"group": "home", "name": name, "home": True}, args, {"cid": 1, "text": text, "stop": threading.Event(), "images": [], "t0": 0}, lambda t: None)

    def test_d_faces_of_models(self):
        self.test_b_three_ways()
        by = {x["name"]: x for x in self.app.shop.public()}
        q, z = by["qwen_image_2512_fp8_e4m3fn"], by["z_image_turbo_bf16"]
        self.assertTrue(q["thumb"].startswith("/media/") and z["thumb"].startswith("/media/"))      # 처음 그린 그림이 표지가 된다
        r = self.home("shelf_list", {"show": ["qwen_image_2512"]})
        self.assertEqual([m["name"] for m in r["models"]], ["qwen_image_2512_fp8_e4m3fn"])
        self.assertEqual(self.home("shelf_list", {})["models"], [])
        self.assertEqual({m["kind"] for m in self.home("shelf_list", {"show": []})["models"]} - {"image", "video", "lora"}, set())
        seat = dict(self.app.slots.now())      # 이번 한 번만 다른 모델로. 끼워 둔 자리는 그대로
        self.assertTrue(self.ask("comfy_image", {"prompt": "a red apple", "subject": "object", "model": "z_image"}, "Z 모델로 사과")["ok"])
        self.assertIn("z_image_turbo", str(self.eng.got[-1]))
        self.assertEqual(dict(self.app.slots.now()), seat)
        self.app.shop._label_set(z["id"], {"thumb": ""})
        r = self.home("shelf_sample", {})
        self.assertTrue(r["ok"], r["text"])
        self.assertIn(z["name"], [m["name"] for m in r["models"]])
        self.assertTrue(next(x for x in self.app.shop.public() if x["id"] == z["id"])["thumb"].startswith("/media/"))

    def test_e_room_before_film(self):
        """영상 앞에서 두뇌를 내리고 그림 엔진을 비운다. 영상이 끝나도 엔진을 비운다."""
        e, seen, up = self.app.eng, [], [{"name": "큰두뇌:27b"}, {"name": "눈:7b"}]

        def ollama(path, method="GET", body=None, timeout=10.0):
            if path == "/api/ps":
                return {"models": list(up)}
            seen.append((body["model"], body["keep_alive"]))
            up[:] = [m for m in up if m["name"] != body["model"]]
            return {}
        e.ollama, e.comfy_free = ollama, lambda: seen.append("free")
        self.app.hands._film = lambda *a: seen.append("film") or {}
        self.app.hands._engine_on = lambda *a: None
        try:
            self.app.hands._do_comfy_video(None, {}, {"stop": threading.Event(), "text": ""}, lambda t: None)
        finally:
            del e.ollama, e.comfy_free, self.app.hands._film, self.app.hands._engine_on
        self.assertEqual(seen, ["free", ("큰두뇌:27b", 0), ("눈:7b", 0), "film", "free"])

    def test_f_light_files_first(self):
        d = {"diffusion_models": ["wan2.2_i2v_high_noise_14B_fp16.safetensors", "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors", "wan2.2_i2v_low_noise_14B_fp16.safetensors", "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"]}
        got = vf.find_files(d, ["wan_high", "wan_low"])[0]
        self.assertTrue(all("fp8" in v for v in got.values()), got)

    def test_c_limbs(self):
        self.test_b_three_ways()
        seen, n0 = iter([False]), len(self.eng.got)
        self.app.hands._limbs = lambda r, say: next(seen)
        try:
            self.assertTrue(self.ask("comfy_image", {"prompt": "a woman dancing", "subject": "person"}, "춤추는 사진")["ok"])
        finally:
            del self.app.hands._limbs
        self.assertEqual(len(self.eng.got) - n0, 2)
        n0 = len(self.eng.got)
        self.assertTrue(self.ask("comfy_image", {"prompt": "a red apple", "subject": "object"}, "사과")["ok"])
        self.assertEqual(len(self.eng.got) - n0, 1)

    def test_g_limb_words(self):
        """단발 · 금발의 「발」, 기다리다의 「다리」, 맞춤의 「춤」은 몸이 아니다. 손 말씀이 없으면 손 이야기를 붙이지 않는다."""
        from hands import limb_words
        for s in ("단발머리 여자가 카페 창가에서 웃는 사진", "금발 모델", "버스를 기다리는 여자", "맞춤 정장 남자", "출발하는 기차 앞 여자", "손님 많은 가게 주인", "개발자 남자", "a woman with a short bob, upper body"):
            self.assertEqual(limb_words(s), "", s)
        for s in ("전신 사진", "맨발로 걷는 여자", "왼발을 든 발레리나", "의자에 앉은 여자", "춤추는 사진", "긴 다리", "a woman dancing"):
            w = limb_words(s)
            self.assertIn("left foot", w, s)
            self.assertNotIn("finger", w, s)
        for s in ("손을 흔드는 여자", "두 손으로 컵을 든 남자", "오른손에 꽃", "a hand holding a cup"):
            self.assertIn("finger", limb_words(s), s)


if __name__ == "__main__":
    unittest.main()
