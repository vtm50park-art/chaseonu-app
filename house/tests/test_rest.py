# -*- coding: utf-8 -*-
"""문 · 경로 · 파일 · 꾸밈 · 첫 만남 · 가르치기 · 크레딧 카드 · 자기 도구 · 옛 대화 옮기기 · 가리기."""
import json
import os
import sqlite3
import threading
import time
import unittest

import base
import conf
import look
import store


class Rest(base.House):
    tools = ("my_tools", "pc_hands", "memory_shelf")

    # ---------------------------------------------------------------- 문
    def test_login(self):
        keep = type(self).cookie
        try:
            type(self).cookie = ""
            self.assertEqual({k: v for k, v in self.call("GET", "/api/state").items() if k != "title"}, {"setup": True, "login": False})
            for how, path in (("GET", "/api/convs"), ("GET", "/api/events"), ("GET", "/media/x.png"), ("PUT", "/api/settings"), ("GET", "/api/learned"), ("GET", "/api/keys")):
                self.call(how, path, {} if how != "GET" else None, want=401)
            self.call("POST", "/api/login", {"password": "틀린 말"}, want=401)
            self.call("POST", "/api/setup", {"password": "새로 정하기"}, want=409)
            r, _d = self.raw("POST", "/api/login", {"password": "열쇠말 1234"})
            c = r.getheader("Set-Cookie")
            self.assertTrue("HttpOnly" in c and "SameSite=Strict" in c)
            self.assertNotIn("열쇠말", str([tuple(x) for x in self.app.db.q("SELECT value FROM settings")]))
        finally:
            type(self).cookie = keep

    def test_need_mark(self):
        """바꾸는 요청은 이 집 화면의 머리말이 있어야 한다."""
        self.assertEqual(self.raw("POST", "/api/convs", {}, {"X-House": None})[0].status, 403)
        self.assertEqual(self.raw("DELETE", "/api/convs/1", None, {"X-House": "0"})[0].status, 403)

    def test_setup_only_here(self):
        pw = self.app.db.get("password")
        self.app.db.x("DELETE FROM settings WHERE key='password'")
        try:
            for h in ({"Host": "house.example"}, {"X-Forwarded-For": "1.2.3.4"}):
                self.assertEqual(self.raw("POST", "/api/setup", {"password": "바깥에서"}, h)[0].status, 403)
        finally:
            self.app.db.set("password", pw)

    def test_paths(self):
        for p in ("/static/../app.py", "/static/..%2fapp.py", "/static/%2e%2e/config.json", "/static/..%5capp.py", "/../../etc/passwd", "/static//etc/passwd", "/media/..%2f..%2fhouse.log", "/media/house.db", "/static/fonts/../../conf.py", "/app.py"):
            self.assertEqual(self.raw("GET", p)[0].status, 404, p)
        r, d = self.raw("GET", "/")
        self.assertTrue(r.status == 200 and b"<html" in d[:300].lower() and "default-src 'self'" in r.getheader("Content-Security-Policy"))
        self.assertEqual(self.raw("GET", "/static/app.js")[0].getheader("Content-Type"), "text/javascript; charset=utf-8")

    def test_range_and_files(self):
        b = os.urandom(5000)
        f = json.loads(self.raw("POST", "/api/files", b, {"X-Name": "a.mp4"})[1])
        for rg, code, want in (("bytes=0-9", 206, b[:10]), ("bytes=4990-", 206, b[4990:]), ("bytes=-5", 206, b[-5:]), (None, 200, b), ("bytes=9000-", 416, b"")):
            r, d = self.raw("GET", f["url"], head={"Range": rg} if rg else {})
            self.assertEqual((r.status, d), (code, want))
        s = json.loads(self.raw("POST", "/api/files", b"<svg onload=alert(1)>", {"X-Name": "..%2F..%2Fx.svg"})[1])
        r, _d = self.raw("GET", s["url"])
        self.assertTrue(r.getheader("Content-Disposition").startswith("attachment") and s["name"] == "x.svg")

    # ---------------------------------------------------------------- 꾸밈
    def test_css(self):
        for bad in ("@import url(//e.com/a.css);", "a{background:url(https://e.com/x)}", "a{background:u\\72l(http://e.com/x)}", "a{background:image-set('https://e.com/a.png' 1x)}", "a{b:url('/media/../x')}", "</style><script>x</script>", "a{src:url(//e.com)}", "@im/**/port '//e.com'"):
            t = look.clean_css(bad)
            self.assertNotRegex(t, r"e\.com|<|\.\.|@import", bad)
        self.assertIn('url("/media/ab.png")', look.clean_css("a{background:url('/media/ab.png');color:#fff}"))

    def test_look(self):
        a = self.call("GET", "/api/look")
        got = []
        t = threading.Thread(target=lambda: got.extend(self.app.bus.wait("all", self.app.bus.n, 5)))
        t.start()
        time.sleep(0.05)
        self.call("PUT", "/api/look", {"theme": "garden", "accent": "#112233;x:url(https://e.com)", "css": "b{color:red}", "모르는칸": 1})
        t.join()
        self.assertEqual(got[0][1], "look")
        i = self.call("POST", "/api/looks", {"name": "온실"})["id"]
        self.assertEqual(self.call("POST", "/api/looks/prev/use", {})["look"]["theme"], a["theme"])
        self.assertEqual(self.call("POST", f"/api/looks/{i}/use", {})["look"]["theme"], "garden")
        self.brain.plan = lambda b: [{"call": ("look_set", {"theme": "theatre", "greeting": "어서 오세요"})}] if not self.said(b)[1] else ["바꿨습니다"]
        self.talk("더 어둡고 웅장하게")
        v = self.call("GET", "/api/look")
        self.assertEqual((v["theme"], v["greeting"], "e.com" in str(v)), ("theatre", "어서 오세요", False))

    # ---------------------------------------------------------------- 첫 만남 · 가르치기
    def test_hello(self):
        """처음부터 차선우이고 본부장님이라 부른다. 성격 글은 글자 하나 안 바꾸고 맨 앞에. 화면으로도 말로도 바꾼다."""
        h = self.call("GET", "/api/hello")
        self.assertEqual((h["name"], h["call_me"], h["tone"], h["traits"], h["done"]), ("차선우", "본부장님", "", "", False))
        self.assertEqual(self.call("GET", "/api/state")["title"], "차선우")
        with open(os.path.join(conf.HOUSE, "persona.md"), encoding="utf-8") as f:
            own = f.read().strip()
        front = self.app.system()
        self.assertTrue(front.startswith(own + "\n"))
        self.assertTrue(self.call("PUT", "/api/hello", {"done": True})["done"])
        self.assertEqual(self.app.system(), front)      # 첫 인사를 마쳐도 앞부분은 같은 글자
        try:
            self.call("PUT", "/api/hello", {"call_me": "선배", "tone": "다정하게"})
            self.brain.plan = lambda b: [{"call": ("self_set", {"traits": "차분함"})}] if not self.said(b)[1] else ["네, 선배"]
            self.talk("차분하게 가자")
            h = self.call("GET", "/api/hello")
            self.assertEqual((h["name"], h["call_me"], h["traits"]), ("차선우", "선배", "차분함"))
            self.brain.plan = lambda b: ["네"]
            self.talk("안녕")
            s = self.brain.asked[-1]["messages"][0]["content"]
            self.assertTrue(s.startswith(own) and "선배" in s and "다정하게" in s)
            self.assertEqual(conf.me("본부장님이 멈췄습니다. 본부장님께 본부장님은"), "선배가 멈췄습니다. 선배께 선배는")
        finally:
            self.call("PUT", "/api/hello", {"name": "", "call_me": "", "tone": "", "traits": ""})
        self.assertEqual(self.app.system(), front)

    def test_learn(self):
        """가르친 것은 관련 있는 말씀에만, 말씀 뒤에 붙는다. 자료 폴더도 읽는다."""
        self.brain.plan = lambda b: [{"call": ("learn_add", {"text": "커피는 산미 없는 원두를 좋아한다", "kind": "taste"})}] if "가르" in self.said(b)[0] and not self.said(b)[1] else ["네"]
        self.talk("가르쳐 줄게")
        a = self.call("POST", "/api/learned", {"text": "보고서는 표부터 쓴다", "kind": "way"})["item"]
        d = os.path.join(self.dir, "교재")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "정원.txt"), "w", encoding="utf-8") as f:
            f.write("수국은 물을 많이 주고 반그늘에서 키운다.\n" * 3)
        g = self.call("POST", "/api/learned", {"path": d})["item"]
        self.until(lambda: "1개 읽음" in next(x for x in self.call("GET", "/api/learned") if x["id"] == g["id"])["state"])
        for say, want in (("커피 원두 하나 골라 줘", "산미 없는"), ("수국은 어떻게 키워?", "반그늘"), ("보고서 써 줘", "표부터")):
            self.talk(say)
            m = self.brain.asked[-1]["messages"]
            self.assertIn(want, m[-1]["content"])
            self.assertNotIn(want, m[0]["content"])
        self.talk("오늘 날씨 이야기")
        self.assertNotIn("[기억]", self.brain.asked[-1]["messages"][-1]["content"])
        self.call("PATCH", f"/api/learned/{a['id']}", {"text": "보고서는 그림부터 쓴다"})
        self.assertIn("그림부터", self.app.learn.near("보고서 써 줘"))
        self.call("DELETE", f"/api/learned/{a['id']}")
        self.assertNotIn("그림부터", self.app.learn.near("보고서 써 줘"))
        self.call("DELETE", f"/api/learned/{g['id']}")
        self.assertEqual(self.app.learn.near("수국은 어떻게 키워?"), "")
        f = json.loads(self.raw("POST", "/api/files", "수선화는 이른 봄에 핀다".encode(), {"X-Name": "bom.txt"})[1])
        x = self.call("POST", "/api/learned", {"text": "봄.txt", "kind": "folder", "file": f["id"]})["item"]
        self.until(lambda: "이른 봄" in self.app.learn.near("수선화는 언제 피어?"))
        self.assertEqual((x["text"], x["source"]), ("봄.txt", "owner"))
        self.assertTrue(all(x["from"] for x in self.call("GET", "/api/learned")))

    # ---------------------------------------------------------------- 자기 도구 · 크레딧
    def test_own_tool(self):
        def plan(b):
            res = [r["content"] for r in self.said(b)[1]] + [""]
            n = len(res) - 1
            return [[{"call": ("use_tool", {"name": "tool_make", "args": {"name": "double_it", "description": "두 배로", "code": "def run(args):\n    return '두 배는 ' + str(args['n'] * 2)", "params": {"n": {"type": "integer"}}}})}],
                    [{"call": ("use_tool", {"name": "double_it", "args": {"n": 21}})}], ["답 42" if "두 배는 42" in res[-2 if n else 0] else "답 " + str(res)]][n]
        self.brain.plan = plan
        self.assertEqual(self.talk("두 배 도구 만들어서 써 봐")["messages"][-1]["text"], "답 42")
        self.assertEqual([x["name"] for x in self.call("GET", "/api/my_tools")], ["double_it"])
        self.call("DELETE", "/api/my_tools/double_it")
        self.assertEqual(self.call("GET", "/api/my_tools"), [])

    def test_credit_card(self):
        """크레딧은 승인해야만 간다. 멈춤을 누르면 안 가는 것으로 끝난다."""
        got = []
        cid = self.call("POST", "/api/convs", {})["id"]
        for ok in (True, False, None):
            stop = threading.Event()
            t = threading.Thread(target=lambda: got.append(self.app.cards.ask(cid, "클링", "text_to_video · 바다", "약 10 크레딧", stop)))
            t.start()
            c = self.until(lambda: self.call("GET", f"/api/convs/{cid}")["cards"])[0]
            self.assertEqual((c["state"], c["service"], c["estimate"]), ("wait", "클링", "약 10 크레딧"))
            stop.set() if ok is None else self.call("POST", f"/api/credit/{c['id']}", {"ok": ok})
            t.join(5)
        self.assertEqual(got, [True, False, False])

    # ---------------------------------------------------------------- 옛 대화 · 가리기
    def test_import_old(self):
        d = os.path.join(self.dir, "old")
        os.makedirs(d)
        p = os.path.join(d, "app.db")
        c = sqlite3.connect(p)
        c.executescript("CREATE TABLE conversations(id INTEGER PRIMARY KEY, title TEXT, created_at INT, updated_at INT); CREATE TABLE messages(id INTEGER PRIMARY KEY, conv_id INT, role TEXT, content TEXT, thinking TEXT, status TEXT, created_at INT);"
                        "INSERT INTO conversations VALUES(7,'지어낸 방',1,2); INSERT INTO messages VALUES(1,7,'user','하나','', 'done',1),(2,7,'assistant','둘','','done',2);")
        c.commit()
        c.close()
        was = os.stat(p).st_mtime_ns
        db = store.DB(os.path.join(self.dir, "새것.db"))
        self.assertEqual(store.import_old(db, d), {"rooms": 1, "messages": 2, "already": 0})
        self.assertEqual(store.import_old(db, d), {"rooms": 0, "messages": 0, "already": 2})
        db.drop_conv(db.convs()[0]["id"])
        store.import_old(db, d)
        self.assertEqual(db.convs(), [])      # 지운 방은 되살아나지 않는다
        db.close()
        self.assertEqual(os.stat(p).st_mtime_ns, was)

    def test_mask(self):
        m = conf.Mask(self.dir)
        for t in ("api_key=abcdef123456789", "Authorization: Bearer abcdefghijklmnop", "비밀번호: 바다거북이다", "hf_abcdefghijklmnopqrstuvwxyz0123456789"):
            self.assertIn("••••", m(t), t)
        self.assertEqual(m("비밀번호를 바꾸는 법"), "비밀번호를 바꾸는 법")

    def test_house_say(self):
        """도구가 지은 말의 부름말만 따라 바뀐다. 읽어 온 글은 글자 하나 바꾸지 않는다."""
        from toolbox import house_say
        self.assertEqual(house_say("comfy_hands", "본부장님이 중단했습니다.", True), "본부장님이 중단했습니다.")
        self.assertEqual(house_say("comfy_image", "미성년으로 표시된 모델이라 쓰지 않습니다.", True), "그런 건 안 보입니다.")
        conf.call["call_me"] = "대장"
        try:
            self.assertEqual(house_say("comfy_hands", "본부장님께 알려 드리세요. 본부장이 켰을 때만", True), "대장께 알려 드리세요. 대장이 켰을 때만")
            for g in ("files_read", "pc_hands", "browser_hands"):
                t = "첫 줄\n본부장님 앞으로 온 글"
                self.assertEqual(house_say(g, t, False), t)
            out = "".join(json.dumps(s["tool"], ensure_ascii=False) for s in self.app.box.specs().values())
            self.assertNotRegex(out, "본부장|주인|✅")
        finally:
            conf.call["call_me"] = "본부장님"

    def test_small(self):
        """?w= 는 줄인 WebP 를 한 번만 만든다. 만드는 동안은 원본, 원본은 그대로."""
        import subprocess
        p = os.path.join(self.dir, "큰 그림.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=2000x1200,noise=alls=40", "-frames:v", "1", p], check=True)
        with open(p, "rb") as f:
            b = f.read()
        u = json.loads(self.raw("POST", "/api/files", b, {"X-Name": "a.png"})[1])["url"]
        t = time.time()
        r, d = self.raw("GET", u + "?w=600")
        self.assertTrue(d == b and r.getheader("Cache-Control") == "no-store" and time.time() - t < 0.2)
        r, d = self.until(lambda: (lambda x: x if x[0].getheader("Content-Type") == "image/webp" else None)(self.raw("GET", u + "?w=600")))
        self.assertTrue(len(d) < len(b) / 3 and d[:4] == b"RIFF" and "max-age" in r.getheader("Cache-Control"))
        self.raw("GET", u + "?w=630")
        time.sleep(0.2)
        self.assertEqual(len(os.listdir(self.d("data", "small"))), 1)      # 비슷한 폭은 같은 것을 쓴다
        self.assertEqual(self.raw("GET", u)[1], b)
        self.assertEqual(self.raw("GET", u + "?w=big")[1], b)
        s = json.loads(self.raw("POST", "/api/files", b"not a picture", {"X-Name": "b.png"})[1])["url"]
        self.raw("GET", s + "?w=600")
        self.until(lambda: "max-age" in self.raw("GET", s + "?w=600")[0].getheader("Cache-Control"))
        self.assertEqual(self.raw("GET", s + "?w=600")[1], b"not a picture")

    def test_topview_price(self):
        """탑뷰 견적은 값을 req 안에 넣어 묻고, 견적 번호로 만들 때는 그때 들은 값을 쓴다."""
        import credit
        got = []

        class Srv:
            @staticmethod
            def _rpc(_m, p, limit=0):
                got.append(p)
                return {"content": [{"type": "text", "text": json.dumps({"result": {"estimatedCredits": 9, "estimatedPayableCredits": 8.4}})}]}
        t = credit.estimate(self.app.cfg, Srv, "topview", "topview_generate_video", {"req": {"taskType": "omni_reference", "model": "m", "resolution": "720", "duration": 12, "prompt": "바다", "inputImages": [{}, {}]}})
        self.assertEqual((t, got[0]), ("약 8 크레딧", {"name": "topview_estimate_task_credits", "arguments": {"req": {"model": "m", "resolution": "720", "duration": 12, "taskType": "omni_reference", "inputImageCount": 2}}}))
        credit.heard("topview_quote_creation", {"structuredContent": {"quoteId": "q1", "price": {"estimatedCredits": 21}}})
        self.assertEqual([credit.estimate(self.app.cfg, Srv, "topview", "topview_submit_creation", {"req": {"quoteId": q, "idempotencyKey": "k"}}) for q in ("q1", "q2")], ["약 21 크레딧", "모름"])

    def test_brain_pair(self):
        """state 의 두뇌 짝: 이 PC 에 있는 것만, 깊은 것 먼저."""
        got = lambda: (setattr(self.app.eng, "seen_pair", (0.0, [])), self.call("GET", "/api/state")["brain"]["pair"])[1]      # noqa: E731
        self.assertEqual(got(), ["brain-a:latest", "brain-b:latest"])
        b = self.brain.models.pop("brain-b:latest")
        try:
            self.assertEqual(got(), ["brain-a:latest"])
        finally:
            self.brain.models["brain-b:latest"] = b

    def test_face_and_rooms(self):
        """얼굴 크기 칸, 그리고 따로 지은 방이 약속대로 붙는지."""
        self.assertEqual(self.call("GET", "/api/look")["face"], "small")
        self.call("PUT", "/api/look", {"face": "hide"})
        self.call("PUT", "/api/look", {"face": "아무거나"})
        self.assertEqual(self.call("GET", "/api/look")["face"], "hide")
        self.app.rooms["시험"] = {"routes": {"room1": lambda web, how, rest, q, b: web.play("<p>움직임</p>") if rest == ["play"] else {"how": how, "b": b, "q": q}}}
        try:
            self.assertEqual(self.call("POST", "/api/room1/x?a=1", {"c": 2}), {"how": "POST", "b": {"c": 2}, "q": {"a": "1"}})
            r, d = self.raw("GET", "/api/room1/play")
            csp = r.getheader("Content-Security-Policy")
            self.assertTrue("frame-ancestors 'self'" in csp and "connect-src 'none'" in csp and "http" not in csp and d.decode() == "<p>움직임</p>")
        finally:
            del self.app.rooms["시험"]
        self.assertEqual(self.raw("GET", "/api/room1/x")[0].status, 404)

    def test_static_fast(self):
        import gzip
        with open(os.path.join(conf.HOUSE, "static", "app.js"), "rb") as f:
            b = f.read()
        r, d = self.raw("GET", "/static/app.js", head={"Accept-Encoding": "gzip"})
        self.assertTrue(r.getheader("Content-Encoding") == "gzip" and gzip.decompress(d) == b and len(d) < len(b) * 0.6)
        self.assertEqual(self.raw("GET", "/static/app.js", head={"Accept-Encoding": "gzip", "If-None-Match": r.getheader("ETag")})[0].status, 304)
        self.assertEqual(self.raw("GET", "/static/app.js")[1], b)
        import app
        for n, long in (("photos/lobby.3f9ac21b.avif", True), ("a-52b6fdf0.webp", True), ("app.js", False), ("cat-20261229.png", False)):
            self.assertEqual(bool(app.PRINT.search(n)), long, n)
        self.assertEqual((app.hd.mime("a.avif"), app.hd.mime("a.webp")), ("image/avif", "image/webp"))

    def test_scripts(self):
        """윈도우 스크립트: 한글이 깨지지 않게 BOM, 설정 파일의 채울 칸이 그대로 있나."""
        h = conf.HOUSE
        for n in ("start.ps1", "setup.ps1"):
            with open(os.path.join(h, n), "rb") as f:
                self.assertEqual(f.read(3), b"\xef\xbb\xbf", n)
        with open(os.path.join(h, "config.example.json"), encoding="utf-8") as f:
            t = f.read()
        for x in ('"python": ""', '"memory_gb": 0,', "C:/chaseonu-house"):
            self.assertIn(x, t)

    def test_log_has_no_words(self):
        self.brain.plan = lambda b: ["무지개다리 이야기"]
        self.talk("보랏빛수달 이야기 해 줘")
        with open(self.d("house.log"), encoding="utf-8") as f:
            t = f.read()
        self.assertNotRegex(t, "보랏빛수달|무지개다리")

    def test_dead_tool(self):
        """도구가 도는 중에 꺼져도 대화는 이어지고, 다음에 부르면 다시 켜진다."""
        def plan(b):
            n = len(self.said(b)[1])
            return [{"call": ("pc_run", {"command": "kill -9 $PPID" if not n else "echo 살아남"})}] if n < 2 else ["됨" if "살아남" in self.said(b)[1][-1]["content"] else "안 됨"]
        self.brain.plan = plan
        self.assertEqual(self.talk("해 봐")["messages"][-1]["text"], "됨")


if __name__ == "__main__":
    unittest.main()
