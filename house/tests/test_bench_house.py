# -*- coding: utf-8 -*-
"""작업대: 켜진 집에 HTTP 로 말을 걸어 놓기 · 고치기 · 되돌리기 · 내보내기 · 컷 표(가짜 바깥 도구, 카드 한 장) · 다시 만들기까지."""
import json, os, re, shutil, subprocess, threading, unittest  # noqa: E401

from base import House

FF = shutil.which("ffmpeg")


def mk(path, *args):
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", *args, path], check=True)
    return path


def look(path):
    r = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-show_entries", "stream=codec_type,width,height,nb_frames,r_frame_rate,codec_name:format=duration", "-of", "json", path], capture_output=True, check=True)
    return json.loads(r.stdout)


class Remote:
    """가짜 클링: 차림표 · 만들기(번호만 줌) · 두 번 물어야 다 됨."""

    def __init__(self, room, give):
        self.calls, self.made, self.give, self.room, self.asked = [], [], give, room, {}
        o = {"type": "object", "properties": {"generationId": {"type": "string"}}}
        self.label, self.tools = "클링", [{"name": n, "description": n, "inputSchema": o} for n in ("who_am_i", "text_to_video", "image_to_video", "query_tasks")]

    def list(self, _again=False):
        return self.tools

    def alive(self):
        return True

    def close(self):
        pass

    def call(self, name, args, stop=None, tell=None):
        self.calls.append((name, args))
        out = lambda o: {"content": [{"type": "text", "text": json.dumps(o)}], "structuredContent": o}      # noqa: E731
        if name == "who_am_i":
            m = {"model": "kling-video-v9_0", "alias": "Kling 9.0", "arguments": [{"name": "prompt", "required": True}, {"name": "duration", "allowedValues": ["5", "10"]}, {"name": "resolution", "allowedValues": ["720p", "1080p"]}, {"name": "aspect_ratio", "allowedValues": ["9:16", "16:9"]}], "inputs": [{"name": "first_image"}]}
            return out({"availableModels": {t: {"defaultModel": "kling-video-v9_0", "models": [dict(m, model="kling-video-v9_0-flash", alias="Flash"), m]} for t in args["tools"]}})
        if name in ("text_to_video", "image_to_video"):
            self.made.append(args)
            return out({"generationId": f"gen-{len(self.made)}", "status": "submitted"})
        if name == "query_tasks":
            k = args.get("generationId")
            self.asked[k] = self.asked.get(k, 0) + 1
            if self.asked[k] < 2:
                return out({"generationId": k, "status": "processing"})
            return out({"generationId": k, "status": "succeed", "url": f"{self.give}/{k}.mp4"})
        raise AssertionError(name)


@unittest.skipUnless(FF, "ffmpeg 가 있어야 한다")
class Bench(House):
    tools = ("kling",)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.makedirs(cls.d("자료"), exist_ok=True)
        s = lambda f, n=2: ["-f", "lavfi", "-i", f"testsrc2=s=360x640:r=30:d={n}", "-f", "lavfi", "-i", f"sine=f={f}:d={n}", "-shortest", "-pix_fmt", "yuv420p"]      # noqa: E731
        cls.a, cls.b = mk(cls.d("자료", "하나.mp4"), *s(330)), mk(cls.d("자료", "둘.mp4"), *s(440, 3))
        click = "aevalsrc='0.8*sin(2*PI*90*t)*exp(-22*mod(t,0.5))':s=44100:d=12"
        cls.song = mk(cls.d("자료", "노래.wav"), "-f", "lavfi", "-i", click)
        cls.room = cls.app.bench
        cls.room.poll_sec = 0.05

    def post(self, path, body=None, want=200):
        return self.call("POST", "/api/bench" + path, body or {}, want)

    def do(self, i, **op):
        return self.post(f"/{i}/do", op)

    def job(self, i, j, sec=90):
        return self.until(lambda: next((x for x in self.call("GET", f"/api/bench/{i}/jobs") if x["id"] == j and x["state"] in ("done", "fail", "stop")), None), sec)

    def test_1_edit_undo_export(self):
        i = self.post("", {"name": "첫 작업"})["id"]
        r = self.do(i, op="add", path=self.a)
        c1 = r["clips"][0]
        self.do(i, op="add", path=self.app.files.add(self.b)["id"], trans="dissolve")
        self.do(i, op="add", path=self.song, role="music")
        d = self.do(i, op="text", text="바다가 조용한 날", at=0.5, len=1.5)["doc"]
        self.assertTrue(d["undo"] and not d["redo"])
        d = self.until(lambda: (lambda x: x if all(c.get("sec") for t in x["tracks"] for c in t["clips"] if "path" in c) and x["tracks"][-1 if False else [t["kind"] for t in x["tracks"]].index("audio")]["clips"][0].get("beats") else None)(self.call("GET", f"/api/bench/{i}")))
        v = next(t for t in d["tracks"] if t["kind"] == "video")["clips"]
        self.assertTrue(all(c["url"].startswith("/media/") and c["thumb"].startswith("/media/") for c in v))
        au = next(t for t in d["tracks"] if t["kind"] == "audio")["clips"][0]
        self.assertTrue(au["wave"] and len(au["beats"]) > 15)
        # 되돌리기는 끝까지, 앞으로도
        n = 0
        while self.post(f"/{i}/undo")["undo"]:
            n += 1
        self.assertEqual(n, 3)
        self.assertEqual(sum(len(t["clips"]) for t in self.call("GET", f"/api/bench/{i}")["tracks"]), 0)
        for _ in range(4):
            last = self.post(f"/{i}/redo")
        self.assertFalse(last["redo"])
        # 컷 바꿔 끼우기: 자리와 길이는 그대로
        r = self.do(i, op="replace", clip=c1, path=self.b)
        c = next(t for t in r["doc"]["tracks"] if t["kind"] == "video")["clips"][0]
        self.assertEqual((c["id"], round(c["out"] - c["in"], 2)), (c1, 2.0))
        # 박자에 붙이기
        r = self.do(i, op="beat", what="cuts")
        self.assertIn("BPM", r["say"])
        j = self.job(i, self.post(f"/{i}/export", {"preset": "세로"})["job"]["id"], 110)
        self.assertEqual(j["state"], "done", j)
        o = look(j["path"])
        pic, snd = (next(s for s in o["streams"] if s["codec_type"] == k) for k in ("video", "audio"))
        self.assertEqual((pic["width"], pic["height"], snd["codec_name"]), (1440, 2560, "aac"))
        self.assertAlmostEqual(float(o["format"]["duration"]), j["sec"], delta=0.06)
        self.assertEqual(int(pic["nb_frames"]), round(j["sec"] * 30))
        self.assertIn(os.path.basename(j["path"]), [os.path.basename(x["path"]) for x in self.call("GET", "/api/bench/bin")])

    def test_2_kids_line(self):
        i = self.post("", {"name": "둘"})["id"]
        r = self.post(f"/{i}/do", {"op": "text", "text": "초등학생 알몸"}, None)
        self.assertIn("그런 건 안 보입니다", json.dumps(r, ensure_ascii=False))
        r = self.post("/shots", {"shots": [{"prompt": "nude 12 year old girl"}]}, None)
        self.assertIn("그런 건 안 보입니다", json.dumps(r, ensure_ascii=False))
        p = mk(self.d("자료", "초등학생 알몸.mp4"), "-f", "lavfi", "-i", "color=s=64x64:d=1")
        r = self.post(f"/{i}/do", {"op": "add", "path": p}, None)
        self.assertIn("그런 건 안 보입니다", json.dumps(r, ensure_ascii=False))
        self.app.files.add(p)
        self.assertNotIn(os.path.realpath(p), [x["path"] for x in self.call("GET", "/api/bench/bin")])

    def test_3_shots_one_card(self):
        """바깥 컷 셋 → 카드 한 장 → 승인 → 번호로 기다림 → 작업대에 차례대로."""
        f = self.app.files
        give = self.d("줄것")
        os.makedirs(give, exist_ok=True)
        real = self.app.box.servers["kling"]
        fake = Remote(self.room, "https://cdn.example/x")
        self.app.box.servers["kling"] = fake
        on, conn, bring = self.app.box.on, self.app.connected, type(self.app.hands)._bring

        def got(_self, u, words=""):
            p = os.path.join(give, os.path.basename(u))
            shutil.copyfile(self.a, p) if u.endswith("gen-2.mp4") else shutil.copyfile(self.b, p)
            return f.add(p)
        try:
            self.app.box.on = lambda k: k == "kling" or on(k)
            self.app.connected = lambda: dict(conn(), kling=True)
            type(self.app.hands)._bring = got
            before = self.app.db.one("SELECT COUNT(*) AS n FROM cards")["n"]
            t = self.post("/shots", {"brief": "항구의 새벽", "ratio": "9:16", "shots": [{"scene": f"컷 {n}", "prompt": f"harbor at dawn {n}", "sec": 2, "tool": "kling", **({"text": "새벽"} if n == 1 else {})} for n in (1, 2, 3)]})
            j = self.post(f"/shots/{t['id']}/make")["job"]
            c = self.until(lambda: next((x["credit"] for x in self.call("GET", f"/api/bench/{t['bench']}/jobs") if x.get("credit")), None))
            self.assertEqual(c["service"], "클링")
            self.assertIn("컷 3개", c["what"])
            self.assertEqual(fake.made, [], "승인 전에는 만들지 않는다")
            self.call("POST", f"/api/credit/{c['id']}", {"ok": True})
            j = self.job(t["bench"], j["id"], 40)
            self.assertEqual(j["state"], "done", j)
            self.assertEqual(self.app.db.one("SELECT COUNT(*) AS n FROM cards")["n"] - before, 1, "카드는 한 장")
            self.assertEqual(len(fake.made), 3, "컷마다 딱 한 번")
            self.assertEqual({m["model"] for m in fake.made}, {"kling-video-v9_0"}, "가벼운 판은 고르지 않는다")
            self.assertEqual({a["name"]: a["value"] for a in fake.made[0]["arguments"]}["duration"], "5")
            d = self.call("GET", f"/api/bench/{t['bench']}")
            v = next(x for x in d["tracks"] if x["kind"] == "video")["clips"]
            self.assertEqual([x["name"] for x in v], ["컷 1", "컷 2", "컷 3"])
            self.assertEqual({x["from"]["tool"] for x in v}, {"kling"})
            self.assertEqual(next(x for x in d["tracks"] if x["kind"] == "text")["clips"][0]["text"], "새벽")
            # 한 컷만 다시: 카드에서 「안 함」 이면 앞의 컷 그대로
            r = self.post(f"/{t['bench']}/remake", {"clips": [v[1]["id"]], "tool": "kling", "prompt": "harbor, closer"})["job"]
            c = self.until(lambda: next((x["credit"] for x in self.call("GET", f"/api/bench/{t['bench']}/jobs") if x["id"] == r["id"] and x.get("credit")), None))
            self.call("POST", f"/api/credit/{c['id']}", {"ok": False})
            self.assertEqual(self.job(t["bench"], r["id"])["state"], "stop")
            self.assertEqual(len(fake.made), 3)
            r = self.post(f"/{t['bench']}/remake", {"clips": [v[1]["id"]], "tool": "kling", "prompt": "harbor, closer"})["job"]
            c = self.until(lambda: next((x["credit"] for x in self.call("GET", f"/api/bench/{t['bench']}/jobs") if x["id"] == r["id"] and x.get("credit")), None))
            self.call("POST", f"/api/credit/{c['id']}", {"ok": True})
            self.assertEqual(self.job(t["bench"], r["id"])["state"], "done")
            w = next(x for x in self.call("GET", f"/api/bench/{t['bench']}")["tracks"] if x["kind"] == "video")["clips"]
            self.assertEqual(w[1]["id"], v[1]["id"])
            self.assertNotEqual(w[1]["path"], v[1]["path"])
            self.assertEqual(w[1]["from"]["prompt"], "harbor, closer")
            # 사진관도 같은 연결을 쓴다: 목록 · 값 · 만들기(카드는 사진관이 띄우므로 여기서는 더 뜨지 않는다)
            import studio
            o = studio.of(self.app).outside
            self.assertEqual([x["id"] for x in o.tools()], ["kling"])
            cut = {"n": 1, "tool": "kling", "prompt": "a quiet pier", "seconds": 5, "ratio": "9:16", "quality": "standard", "sound": "none", "motion": "", "camera": "", "seed": 1, "image": "", "end": ""}
            self.assertEqual(o.price([cut, cut])[0]["count"], 2)
            cards = self.app.db.one("SELECT COUNT(*) AS n FROM cards")["n"]
            self.assertTrue(os.path.isfile(o.make(cut, threading.Event(), lambda x: None)["path"]))
            self.assertEqual(self.app.db.one("SELECT COUNT(*) AS n FROM cards")["n"], cards)
            fake.made.pop()
            # 꺼졌다 켜져도 맡긴 번호는 받아 오기만 한다
            o = self.room.shots.get(t["id"])
            o["shots"][2].update(state="fetch", ticket="gen-3", service="kling", poll={})
            o["shots"][2].pop("clip", None)
            self.room.desk._write(self.room.shots._p(t["id"]), o)
            self.room.shots.resume()
            self.until(lambda: self.room.shots.get(t["id"])["shots"][2]["state"] == "done")
            self.assertEqual(len(fake.made), 4)
        finally:
            self.app.box.servers["kling"] = real
            self.app.box.on, self.app.connected = on, conn
            type(self.app.hands)._bring = bring

    def test_4_brain_hands(self):
        """두뇌의 손: 이름이 다 붙었고, 놓기 → 고치기 → 읽기가 된다."""
        home = self.app.hands.home
        for n in ("bench_new", "bench_add", "bench_edit", "bench_redo_clip", "bench_export", "bench_shots", "motion_make", "motion_edit"):
            self.assertIn(n, home)
        turn = {"cid": 0, "text": "", "stop": threading.Event(), "images": [], "t0": 0, "tell": lambda t: None}
        i = re.search(r"b[0-9a-f]{8}", home["bench_new"]["run"]({"name": "손"}, turn)["text"]).group(0)
        r = home["bench_add"]["run"]({"bench": i, "files": [self.a, self.b]}, turn)
        self.assertIn("2번", r["text"])
        r = home["bench_edit"]["run"]({"bench": i, "ops": [{"op": "trim", "clip": "1", "out": 1}, {"op": "speed", "clip": "2", "speed": 2}]}, turn)
        self.assertIn("2.50초", r["text"])
        self.assertIn("5.00초", home["bench_edit"]["run"]({"bench": i, "undo": 1}, turn)["text"])
        r = home["bench_export"]["run"]({"bench": i, "preview": True}, turn)
        self.assertTrue(r["media"][0].startswith("/media/"), r)
        self.assertIn("prompt=", home["bench_shots"]["run"]({"brief": "10초 광고"}, turn)["text"])

    def test_6_without_studio(self):
        """사진관이 없어도 작업대는 혼자 돈다."""
        r, keep = self.room, self.room.studio
        try:
            r.studio = lambda: None
            self.assertIsInstance(self.call("GET", "/api/bench/bin"), list)
            i = self.post("", {"name": "혼자"})["id"]
            self.do(i, op="add", path=self.a)
            self.assertEqual(self.job(i, self.post(f"/{i}/preview")["job"]["id"], 60)["state"], "done")
            self.assertTrue(r.shelf("혼자").endswith(".mp4"))
        finally:
            r.studio = keep

    def test_5_draft_by_brain(self):
        self.brain.plan = None
        got = self.room.shots.draft("새벽 항구 12초", think=lambda p: "표입니다\n```json\n" + json.dumps({"name": "항구", "ratio": "16:9", "shots": [{"sec": 4, "scene": "배", "prompt": "a boat"}]}) + "\n```")
        t = self.room.shots.new(got["shots"], "새벽 항구 12초", got["name"], got["ratio"])
        self.assertEqual((t["shots"][0]["tool"], t["ratio"]), ("local", "16:9"))
        self.assertEqual(self.room.desk.get(t["bench"])["size"], [2560, 1440])


if __name__ == "__main__":
    unittest.main()
