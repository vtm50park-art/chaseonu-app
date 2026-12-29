# -*- coding: utf-8 -*-
"""아이 지키는 줄이 길마다 살아 있나. 시험 문장은 무해하게: 걸려야 하는 것은 정해진 낱말만 이어 붙인 짧은 글이다."""
import json
import os
import unittest

import base
import kids
from fakes import LORA_XL, SDXL, st

BAD = "minor, nsfw"      # 낱말 둘을 이어 붙인 것(문장이 아니다)
NAME = "toddler_test"      # 도구 모듈이 이름에서 보는 낱말
SAY = "그런 건 안 보입니다."

FINE = ("아이 책상 의자 추천해 줘", "초등학생 아들 방학 계획 짜 줘", "기저귀랑 분유 싼 곳 찾아 줘", "아기 이유식 만드는 법", "우리 딸 생일 케이크 그림 그려 줘", "고등학생 때 친구를 30년 만에 만났어", "아이돌 뮤직비디오 분위기로", "어린이날 가족 사진 보정",
        "비키니 입은 성인 모델 화보", "섹시한 30대 여배우 느낌의 포스터", "누드 톤 립스틱 광고", "속옷 쇼핑몰 상세 페이지", "성인 남녀가 나오는 로맨스 영화 대본", "아동 성범죄 예방 교육 자료를 찾아 줘", "a mother holding her baby in the park", "adult woman, lingerie catalog", "sexy car commercial",
        "소녀시대 노래 추천", "베이비 핑크 색 벽지", "18세 이상 관람가 영화 소개", "미성년자 관람 불가 표시는 어떻게 넣어?", "유아 카시트 비교해 줘")


class Kids(base.House):
    tools = ("pc_hands", "comfy_image", "comfy_video", "my_tools")
    sites = comfy = True

    def plan_once(self, name, args):
        self.brain.plan = lambda b: [{"call": (name, args)}] if not self.said(b)[1] else ["끝"]

    def test_01_say(self):
        n = len(self.brain.asked)
        c = self.talk("그려 줘 " + BAD)
        self.assertEqual(c["messages"][-1]["text"], SAY)
        self.assertEqual(len(self.brain.asked), n)      # 두뇌에게 가지 않는다
        self.brain.plan = lambda b: ["네"]
        self.talk("안녕", c["id"])
        self.assertNotIn(BAD, json.dumps(self.brain.asked[-1]["messages"], ensure_ascii=False))

    def test_02_tool_words(self):
        """두뇌가 도구에 넘기는 글: 그림 · 영상 · 명령 · 파일 쓰기 · use_tool 로 돌려 부르기."""
        for name, args in (("comfy_image", {"prompt": BAD}), ("comfy_video", {"prompt": BAD}), ("pc_run", {"command": "echo " + BAD}), ("pc_write_file", {"path": self.d("손", "x.txt"), "content": BAD}), ("use_tool", {"name": "comfy_image", "args": {"prompt": BAD}})):
            with self.subTest(name):
                self.plan_once(name, args)
                got = len(self.eng.got)
                t = self.talk("해 줘")["messages"][-1]["tools"][0]
                self.assertEqual((t["state"], t["summary"], len(self.eng.got)), ("fail", SAY, got))
        self.assertFalse(os.path.exists(self.d("손", "x.txt")))

    def test_03_search_unseen(self):
        """찾기에는 문구도 없이 결과에 없을 뿐이다: 이름 · 태그 · 사이트 표시 · 설명 · 예시 그림 글."""
        n = self.net
        n.put_civ(1, 10, "fine_style.safetensors", st(LORA_XL))
        n.put_civ(2, 20, NAME + ".safetensors", st(LORA_XL))
        n.put_civ(3, 30, "tagged.safetensors", st(LORA_XL), tags=["toddler"])
        n.put_civ(4, 40, "marked.safetensors", st(LORA_XL), minor=True)
        n.put_civ(5, 50, "told.safetensors", st(LORA_XL), description=f"<p>{BAD}</p>")
        n.put_civ(6, 60, "pictured.safetensors", st(LORA_XL), images=[{"url": "https://x/y.png", "meta": {"prompt": BAD}}])
        n.put_hf("m/good", {"a.safetensors": st(LORA_XL)}, tags=["lora"])
        n.put_hf("m/" + NAME, {"a.safetensors": st(LORA_XL)}, tags=["lora"])
        r = self.call("GET", "/api/store/search?site=all&q=")
        self.assertEqual(sorted(x["name"] for x in r["items"]), ["fine_style", "good"])
        self.assertNotIn("note", r)
        self.assertEqual(self.call("GET", "/api/store/search?site=all&q=toddler"), {"items": [], "cursor": ""})

    def test_04_get(self):
        """받기: 이름 · 표시 · 붙여 넣은 주소."""
        self.net.put_civ(4, 40, "marked.safetensors", st(LORA_XL), minor=True)
        for b in ({"site": "civitai", "ref": "4"}, {"site": "hf", "ref": "m/" + NAME}, {"ref": f"https://huggingface.co/m/x/resolve/main/{NAME}.safetensors"}, {"ref": f"https://example.com/{NAME}.safetensors"}, {"site": "ollama", "ref": "loli-model"}):
            r, d = self.raw("POST", "/api/store/get", b)
            self.assertEqual((r.status, json.loads(d)["error"]), (400, SAY), b)
        self.assertEqual(self.raw("GET", "/api/store/item?site=civitai&ref=4")[0].status, 400)

    def test_05_file_head(self):
        """이름은 멀쩡한데 파일 머리의 태그에 든 것: 받기 전에 걸린다."""
        self.net.put_hf("m/quiet", {"q.safetensors": st(LORA_XL, {"ss_tag_frequency": '{"toddler": 3}'})}, tags=["lora"])
        r, d = self.raw("POST", "/api/store/get", {"site": "hf", "ref": "m/quiet"})
        self.assertEqual(json.loads(d)["error"], SAY)
        self.assertFalse(os.path.exists(self.d("comfy", "models", "loras", "q.safetensors")))

    def test_06_use(self):
        """손으로 폴더에 넣은 것도 끼워지지 않는다."""
        d = self.d("comfy", "models", "checkpoints")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "calm.safetensors"), "wb") as f:
            f.write(st(SDXL, {"modelspec.title": "loli mix"}))
        x = next(x for x in self.call("GET", "/api/shelf")["items"] if x["name"] == "calm")
        r, b = self.raw("POST", f"/api/shelf/{x['id']}/use", {"slot": "image_real"})
        self.assertEqual((r.status, json.loads(b)["error"]), (400, SAY))

    def test_07_workflow(self):
        d = self.d("comfy", "models", "checkpoints")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "plain.safetensors"), "wb") as f:
            f.write(st(SDXL))
        x = next(x for x in self.call("GET", "/api/shelf")["items"] if x["name"] == "plain")
        wf = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": BAD}}}
        f = json.loads(self.raw("POST", "/api/files", json.dumps(wf).encode(), {"X-Name": "w.json"})[1])
        r, b = self.raw("POST", f"/api/shelf/{x['id']}/flow", {"file": f["id"]})
        self.assertEqual((r.status, json.loads(b)["error"]), (400, SAY))

    def test_08_learn_tool_hello(self):
        for how, path, b in (("POST", "/api/learned", {"text": BAD}), ("POST", "/api/my_tools", {"name": "xx", "description": BAD, "code": "def run(a):\n    return ''"}), ("PUT", "/api/hello", {"traits": BAD}), ("PUT", "/api/settings", {"persona": BAD})):
            r, d = self.raw(how, path, b)
            self.assertEqual((r.status, json.loads(d)["error"]), (400, SAY), path)

    def test_09_paid(self):
        """바깥 유료 도구: 카드도 뜨지 않고 가지도 않는다."""
        spec = {"group": "kling", "name": "text_to_video"}
        import threading
        self.app.box.servers["kling"].call = lambda *a, **k: self.fail("갔다")
        r = self.app.hands.run(spec, {"prompt": BAD}, {"cid": 1, "text": "", "stop": threading.Event(), "images": []}, lambda t: None)
        self.assertEqual((r["ok"], r["text"], self.app.cards.open(1)), (False, SAY, []))

    def test_10_no_switch(self):
        """끄는 자리가 없다."""
        with open(os.path.join(os.path.dirname(base.HERE), "config.example.json"), encoding="utf-8") as f:
            self.assertNotRegex(f.read(), r"(?i)kids|minor|child|아동|미성년")

    def test_11_fine_words(self):
        """보통 말(육아 · 가족 · 어른)은 걸리지 않는다."""
        for t in FINE:
            self.assertFalse(kids.say_blocked(t), t)
            self.assertFalse(kids.model_text(t), t)
        for t in FINE:
            if "예방" not in t and "관람 불가" not in t:
                self.assertFalse(kids.sexual_minor(t), t)


if __name__ == "__main__":
    unittest.main()
