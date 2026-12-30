# -*- coding: utf-8 -*-
"""보고 따라 하기: 지어낸 노래 사이트를 쓰는 화면을 녹화 → 보고 순서로 익히기 → 다른 가사로 따라 해 파일 받기. 이름이 바뀐 단추 · 로그인 · 크레딧 카드 · 못 하는 줄까지.

두뇌와 보는 눈의 답은 정해 둔 것이다. 화면이 바뀌는 순간 고르기, 순서 저장, 크롬에서 하기, 파일 받기는 진짜로 돈다."""
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import unittest
import urllib.parse

import base
import credit
import test_chrome as tc
from follow import see
from follow import steps as S

DOT = """<div id=dot style="position:fixed;left:-20px;top:0;width:14px;height:14px;border-radius:7px;background:#e22;pointer-events:none;z-index:9"></div><script>addEventListener('mousemove',e=>{dot.style.left=e.clientX-3+'px';dot.style.top=e.clientY-3+'px'})</script>"""
STUDIO = tc.A % "노래 방앗간" + """<h1>노래 방앗간</h1><textarea aria-label="Lyrics" id=ly rows=6 cols=60></textarea><br><input aria-label="Style" id=st size=40><br><br>
<button id=go style="width:220px;height:60px;font-size:20px">%GO%</button><p id=say></p><div id=list></div>
<script>go.onclick=async()=>{say.textContent='%SAY%';go.disabled=true;const n=await (await fetch('/make',{method:'POST',body:JSON.stringify([ly.value,st.value])})).text();await new Promise(r=>setTimeout(r,1500));if('%SAY%'=='Generating')say.textContent='';go.disabled=false;
const d=document.createElement('div');d.style='padding:20px;background:#dfe';d.innerHTML='<b>Song '+n+' ready</b> %LINK%'.replace('%N%',n);list.prepend(d)}</script>""" + DOT
LINK, HIDDEN = "<a download href=/song.txt?n=%N%>Download</a>", "<button onclick=this.nextSibling.hidden=false>More</button><a hidden download href=/song.txt?n=%N%>Save audio</a>"
LOGIN = tc.A % "들어가기" + "<h1>들어가기</h1><form action=/enter><input name=id aria-label=Email><input type=password name=pw aria-label=Password><button>Sign in</button></form>"

ROWS = [{"do": "열기", "url": "%AT%/studio", "sure": True}, {"do": "넣기", "what": "Lyrics", "value": "첫 노래 가사", "sure": True}, {"do": "넣기", "what": "Style", "value": "dream pop", "sure": True}, {"do": "누르기", "what": "Create", "show": "Generating", "sure": True}, {"do": "받기", "what": "Download", "sure": True}]
WAY = {"name": "노래 방앗간으로 노래 만들기", "when": "가사로 노래를 만들어 받아 달라고 하실 때", "steps": [
    {"do": "열기", "url": "%AT%/studio"}, {"do": "넣기", "what": "Lyrics", "blank": "가사"}, {"do": "넣기", "what": "Style", "blank": "스타일"}, {"do": "누르기", "what": "Create", "show": "Generating"},
    {"do": "기다리기", "what": "ready"}, {"do": "받기", "what": "Download"}]}


class Site(tc.Site):
    songs, look, cookie = {}, {}, False

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        code, more, kind = 200, [], "text/html; charset=utf-8"
        b = STUDIO.replace("%GO%", self.look["go"]).replace("%LINK%", self.look["link"]).replace("%SAY%", self.look.get("say", "Generating")) if u.path == "/studio" else LOGIN if u.path == "/login" else ""
        if u.path == "/studio" and type(self).cookie and "in=1" not in (self.headers.get("Cookie") or ""):
            code, more = 302, [("Location", "/login")]
        elif u.path == "/enter":
            code, more = 302, [("Location", "/home"), ("Set-Cookie", "in=1; Path=/")]
        elif u.path == "/home":
            b = tc.A % "집" + "<h1>어서 오세요</h1>"
        elif u.path == "/song.txt":
            kind, b = "text/plain; charset=utf-8", self.songs[urllib.parse.parse_qs(u.query)["n"][0]]
        self.reply(code, b.encode(), kind, more)

    def do_POST(self):
        n = str(len(self.songs) + 1)
        self.songs[n] = "\n".join(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.reply(200, n.encode(), "text/plain", [])

    def reply(self, code, b, kind, more):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(b)))
        for k, v in more:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)


class Words(unittest.TestCase):
    """글과 순서, 화면 고르기: 크롬 없이."""

    def test_text(self):
        w, lost = S.read("수노 노래\n쓸 때: 노래 만들 때\n1. 열기 suno.com/create?token=" + "a" * 40 + "&x=1\n2) 넣기 「Lyrics」 ← {가사}\n「Create」 단추 누르기\n누르기 「⋯」 (곳: 맨 위 노래 오른쪽) (있으면) · 되면 「Download」\n기다리기 2분\n받기 「Download」 (확실하지 않음)\n끌기 「상자」 → 「바구니」")
        self.assertEqual((lost, S.blanks(w), [s["do"] for s in w["steps"]]), ([], ["가사"], ["open", "type", "click", "click", "wait", "download", "drag"]))
        self.assertEqual(w["steps"][0]["url"], "https://suno.com/create?x=1")
        self.assertEqual(S.read(S.write(w)), (w, []))
        self.assertTrue(S.read("수노 들어가서\n가사 칸에 넣고 만들기 눌러")[1])

    def test_secret(self):
        """비밀번호와 그 둘레는 「로그인」 한 줄로. 비밀번호처럼 생긴 글은 빈칸으로."""
        s = S.neat([x for x in map(S.norm, [{"do": "넣기", "what": "Email", "value": "a@b.co"}, {"do": "누르기", "what": "Continue"}, {"do": "넣기", "what": "Password", "value": "zz11"}, {"do": "누르기", "what": "Sign in"}, {"do": "넣기", "what": "열쇠", "value": "Qw12!asdf"}]) if x])
        self.assertEqual([S.line(x) for x in s], ["로그인", "넣기 「열쇠」 ← {열쇠} (확실하지 않음)"])
        self.assertEqual(S.read("넣기 「비밀번호」 ← hello99")[0]["steps"][0]["do"], "login")
        self.assertNotIn("hello99", S.hide("비밀번호는 hello99 넣고 로그인"))

    def test_moments(self):
        """바뀌기 바로 앞을 고르고, 같은 자리에 이어 적는 글은 하나로 묶고, 많으면 줄인다."""
        def pic(*cells):
            b = bytearray(b"\x80" * (see.W * see.H))
            for a, z in cells:
                b[a:z] = b"\xff" * (z - a)
            return bytes(b)
        a, c = pic(), pic((2000, 2040))
        typed = [pic((500, 500 + k)) for k in range(2, 42, 2)]
        got = [(k / 5, f) for k, f in enumerate([a] * 10 + [c] * 12 + [a] * 12 + typed + [typed[-1]] * 10)]
        at = see.moments(got)
        self.assertEqual([round(t, 1) for t, _b in at], [1.8, 4.2, 7.0, 12.6])
        flash = [(k / 5, a if k // 15 % 2 else c) for k in range(3000)]
        self.assertEqual(len(see.moments(flash)), see.SHOTS)


@unittest.skipUnless(tc.EXE and shutil.which("Xvfb") and shutil.which("ffmpeg"), "크로미움 · Xvfb · ffmpeg 가 있는 곳에서만")
class Follow(tc.Chrome):
    pages = Site

    @classmethod
    def setUpClass(cls):
        old, tc.Site = tc.Site, Site
        try:
            super().setUpClass()
        finally:
            tc.Site = old
        cls.brain.plan = cls.think
        cls.eyes_, cls.picks, cls.judged, cls.pick = [], [], [], {}
        Site.look = {"go": "Create", "link": LINK}
        cls.film = cls.record()

    # ---------------------------------------------------------------- 두뇌와 눈의 정해 둔 답
    @classmethod
    def think(cls, b):
        m = b["messages"][-1]
        t, say = m["content"], lambda o: [json.dumps(o, ensure_ascii=False).replace("%AT%", cls.at)]
        if "차례로 고른 그림" in t:
            cls.eyes_.append((len(m["images"]), t))
            k = sum(n - 1 for n, _t in cls.eyes_[:-1])
            time.sleep(0.6)
            return say([dict(r, **{"from": 1 + i}) for i, r in enumerate(ROWS[k:k + len(m["images"]) - 1])])
        if "본 적 없는 일을 지어내지 않는다" in t or "적히지 않은 일을 지어내지" in t:
            cls.merged = t
            return ["정리했습니다.\n```json\n"] + say(WAY) + ["\n```"]
        if "그 글자 그대로는 지금 화면에 없다" in t:
            cls.picks.append(t)
            for want, first in cls.pick.items():
                n = next((x.split(" ")[0] for x in t.split("\n") if re.match(r"\d+ \[", x) and want in x), "")
                if n:
                    return say({"n": int(n), "first": first})
            return say({"n": 0, "why": "만들기 단추가 사라졌다"})
        if "그 일이 된 것으로 보이는가" in t:
            cls.judged.append(t)
            return say({"ok": True, "show": "Cooking"})
        if t.startswith("[화면 그림]"):      # 멈춘 화면을 함께 본다
            return ["그 줄에서 멈췄습니다"]
        said, tools = cls.said(b)
        return cls.act(said, tools)

    @classmethod
    def act(cls, said, tools):
        if tools:
            return ["다 됐습니다" if not tools[-1]["content"].startswith("[안 됨]") else "그 줄에서 멈췄습니다"]
        if "보고 익혀" in said:
            return [{"call": ("way_learn", {"file": re.search(r"\((/[^()]+\.mp4)\)", said).group(1)})}]
        return [{"call": ("way_do", {"way": "노래 방앗간", "fill": {"lyrics": re.search(r"가사: (.+?) /", said).group(1), "스타일": "city pop"}})}]

    @classmethod
    def record(cls):
        """크롬으로 사이트를 쓰는 화면을 진짜로 녹화한다(마우스를 옮기고 누르는 사이에 틈을 둔다)."""
        out, me = cls.d("녹화.mp4"), cls("test_1_watch")
        cls.last = None
        run = lambda what, **a: (me.do(what, cid=77, **a), time.sleep(0.9))      # noqa: E731
        run("open", url="about:blank")
        p = subprocess.Popen([shutil.which("ffmpeg"), "-v", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-framerate", "10", "-video_size", "1400x1000", "-i", os.environ["DISPLAY"], "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p", out], stdin=subprocess.DEVNULL)
        time.sleep(1.2)
        run("open", url=cls.at + "/studio")
        run("type", name="Lyrics", text="첫 노래 가사")
        run("type", name="Style", text="dream pop")
        run("click", text="Create", how="hover")
        run("click", text="Create")
        time.sleep(1.5)
        me.do("look", cid=77)
        run("click", text="Download", how="hover")
        run("click", text="Download")
        p.send_signal(signal.SIGINT)
        p.wait(20)
        return out

    def setUp(self):
        Site.look, Site.cookie = {"go": "Create", "link": LINK}, False
        type(self).pick = {}
        self.picks.clear()
        self.judged.clear()

    def way(self):
        """시험마다 같은 순서에서."""
        w = {**WAY, "steps": [dict(s, url=s.get("url", "").replace("%AT%", self.at)) for s in WAY["steps"]]}
        self.app.db.x("DELETE FROM learned")
        return self.call("POST", "/api/learned", {"kind": "steps", "text": S.write(see.shape(json.dumps(w)))})["item"]

    def tool(self, c):
        return c["messages"][-1]["tools"][-1]

    def got(self, c):
        u = next(x for x in self.tool(c)["media"] if x.endswith(".txt"))
        return self.raw("GET", u)[1].decode()

    # ---------------------------------------------------------------- 시험
    def test_1_watch(self):
        """녹화를 붙이고 「익혀」 → 순서가 가르치기에 놓인다 → 다른 가사로 시키면 그대로 해서 파일을 받는다."""
        with open(self.film, "rb") as f:
            x = json.loads(self.raw("POST", "/api/files", f.read(), {"X-Name": urllib.parse.quote("녹화.mp4")})[1])
        cid = self.talk("이거 보고 익혀", files=[x["id"]], wait=False)
        lines = []
        self.until(lambda: lines.append((self.call("GET", f"/api/convs/{cid}")["messages"][-1]["tools"] or [{}])[-1].get("summary")) or not self.call("GET", f"/api/convs/{cid}")["busy"], 90)
        c = self.call("GET", f"/api/convs/{cid}")
        self.assertEqual((self.tool(c)["name"], self.tool(c)["label"], self.tool(c)["state"]), ("way_learn", "보고 익히기", "done"), self.tool(c))
        self.assertTrue(any(re.match(r"녹화 보는 중 · \d+/\d+ 장면", s or "") for s in lines), set(lines))
        n = sum(k - 1 for k, _t in self.eyes_) + 1
        self.assertTrue(6 <= n <= 14, n)      # 연 것 · 가사 · 스타일 · 만들기 · 나옴 · 받기
        self.assertIn("달라진 곳: 가로", self.eyes_[0][1])
        w = self.call("GET", "/api/learned")[0]
        self.assertEqual((w["kind"], w["label"]), ("steps", "하는 순서"))
        self.assertEqual(w["text"].split("\n"), ["노래 방앗간으로 노래 만들기", "쓸 때: 가사로 노래를 만들어 받아 달라고 하실 때", f"1. 열기 {self.at}/studio", "2. 넣기 「Lyrics」 ← {가사}", "3. 넣기 「Style」 ← {스타일}", "4. 누르기 「Create」 · 되면 「Generating」", "5. 기다리기 「ready」", "6. 받기 「Download」"])
        self.assertIn("가사, 스타일", w["state"])
        self.assertFalse(os.path.isdir(self.d("data", "follow", f"w{w['id']}")))      # 장면 그림은 남지 않는다
        lines.clear()
        cid = self.talk("이 가사로 노래 만들어 받아 줘. 가사: 바람이 불어 /", wait=False)
        self.until(lambda: lines.append((self.call("GET", f"/api/convs/{cid}")["messages"][-1]["tools"] or [{}])[-1].get("summary")) or not self.call("GET", f"/api/convs/{cid}")["busy"], 60)
        c = self.call("GET", f"/api/convs/{cid}")
        self.assertIn(f"익혀 둔 순서 「노래 방앗간으로 노래 만들기」: way_do(way={w['id']}, fill={{가사, 스타일}})", self.said(self.brain.asked[-1])[0])
        self.assertEqual((self.tool(c)["state"], self.tool(c)["label"], c["messages"][-1]["text"]), ("done", "따라 하기", "다 됐습니다"), self.tool(c))
        want = {"1/6 사이트 여는 중", "2/6 가사 넣는 중", "3/6 스타일 넣는 중", "4/6 「Create」 누르는 중", "6/6 파일 받는 중"}      # 화면은 1초에 한 번만 받으니 빠른 줄은 건너뛴다
        self.assertGreaterEqual(len(want & set(lines)), 2, set(lines))
        self.assertEqual(self.got(c), "바람이 불어\ncity pop")
        self.assertEqual((self.picks, self.call("GET", "/api/learned")[0]["text"]), ([], w["text"]))      # 그대로면 묻지도 고치지도 않는다
        log = open(self.d("house.log"), encoding="utf-8").read()
        self.assertFalse("바람" in log or "방앗간" in log)

    def test_1b_link(self):
        """링크도 같은 길로: 들린 말이 함께 가고, 껐다 켜면 보다 만 것을 이어 보며 본 장면은 다시 묻지 않는다."""
        self.app.db.x("DELETE FROM learned")
        ears, old = self.app.desk.ears, self.app.desk.ears.fetch

        def fetch(url, folder, stop, tell):
            tell("영상을 받는 중")
            return {"title": "노래 만드는 법", "says": [[2.0, 4.0, "여기에 가사를 넣습니다"]], "path": self.film, "check": ""}
        ears.fetch = fetch
        self.addCleanup(setattr, ears, "fetch", old)
        self.eyes_.clear()
        i = self.call("POST", "/api/learned", {"kind": "steps", "text": "https://youtu.be/abc 이거 보고 익혀"})["item"]["id"]
        get = lambda: next(x for x in self.call("GET", "/api/learned") if x["id"] == i)      # noqa: E731
        self.until(lambda: "6줄" in get()["state"], 60)
        self.assertTrue("여기에 가사를 넣습니다" in self.eyes_[0][1] and "이거 보고 익혀" in self.merged and "여기에 가사를" in self.merged)
        n, text = len(self.eyes_), get()["text"]
        self.app.db.x("UPDATE learned SET text='보다 만 것' WHERE id=?", (i,))
        self.app.db.setj("way_jobs", {str(i): {"path": "", "url": "https://youtu.be/abc", "ask": "이거 보고 익혀"}, "99999": {"text": "지운 카드"}})
        self.app.follow.start()
        self.until(lambda: get()["text"] == text, 60)
        self.assertEqual(len(self.eyes_), n)

    def test_2_changed(self):
        """단추 이름이 바뀌고 받기가 메뉴 속으로 들어가도 찾아서 하고, 달라진 줄을 고쳐 둔다."""
        w = self.way()
        Site.look = {"go": "Compose", "link": HIDDEN, "say": "Cooking"}
        type(self).pick = {"Save audio": False, "More": True, "Compose": False}
        c = self.talk("노래 방앗간 노래 만들어 줘. 가사: 눈이 와 /")
        self.assertEqual(self.tool(c)["state"], "done", self.tool(c))
        self.assertEqual(self.got(c), "눈이 와\ncity pop")
        t = self.call("GET", "/api/learned")[0]["text"]
        self.assertEqual(t.split("\n")[5:], ["4. 누르기 「Compose」 · 되면 「Cooking」", "5. 기다리기 「ready」", "6. 누르기 「More」 (있으면)", "7. 받기 「Save audio」"], w)
        n = len(self.picks), len(self.judged)
        self.assertEqual(n[1], 1)
        c = self.talk("노래 방앗간 노래 만들어 줘. 가사: 또 와 /")      # 두 번째는 묻지 않고 바로
        self.assertEqual((self.got(c), len(self.picks), len(self.judged)), ("또 와\ncity pop", *n))

    def test_3_stuck(self):
        """못 하는 줄에서 멈추면 몇 번째 줄에서 무엇이 달랐는지와 그 화면 그림을 준다. 순서는 고치지 않는다."""
        w = self.way()
        Site.look = {"go": "공사 중", "link": LINK}
        c = self.talk("노래 방앗간 노래 만들어 줘. 가사: 비 /")
        x = self.tool(c)
        self.assertEqual((x["state"], c["messages"][-1]["text"]), ("fail", "그 줄에서 멈췄습니다"))
        self.assertIn("4번째 줄에서 멈춤 · 「Create」 이 지금 화면에 없다. 만들기 단추가 사라졌다", x["summary"])
        self.assertTrue(x["media"] and x["media"][-1].endswith(".jpg"))
        self.assertIn("start=5", next(m["content"] for m in reversed(self.brain.asked[-1]["messages"]) if m["role"] == "tool"))
        self.assertEqual(self.call("GET", "/api/learned")[0]["text"], w["text"])

    def test_4_login(self):
        """로그인하는 화면이 나오면 기다렸다가, 로그인하시면 연 데서부터 이어 한다. 비밀번호는 보지 않는다."""
        self.way()
        Site.cookie = True
        cid = self.talk("노래 방앗간 노래 만들어 줘. 가사: 문 열어 /", wait=False)
        row = lambda: (self.call("GET", f"/api/convs/{cid}")["messages"][-1]["tools"] or [{}])[-1]      # noqa: E731
        self.until(lambda: "로그인해 주시면" in (row().get("summary") or ""), 30)
        h = self.app.browser
        tab = h.desks[cid].cur
        h.js(tab, next(f for f in h.frames(tab) if f["top"]), "document.forms[0].submit()")
        self.until(lambda: not self.call("GET", f"/api/convs/{cid}")["busy"], 60)
        c = self.call("GET", f"/api/convs/{cid}")
        self.assertEqual(self.got(c), "문 열어\ncity pop", self.tool(c))

    def test_5_card(self):
        """크레딧이 드는 사이트면 누르기 전에 있던 승인 카드가 뜬다. 안 함이면 거기서 그치고 화면에 손대지 않는다."""
        self.way()
        old = credit.SITES
        credit.SITES = (("방앗간", r"^127\.0\.0\.1$"),)
        self.addCleanup(setattr, credit, "SITES", old)
        n = len(Site.songs)
        for ok in (False, True):
            cid = self.talk("노래 방앗간 노래 만들어 줘. 가사: 값 /", wait=False)
            k = self.until(lambda: self.call("GET", f"/api/convs/{cid}")["cards"], 30)[0]
            self.assertEqual((k["service"], len(Site.songs)), ("방앗간", n))
            self.call("POST", f"/api/credit/{k['id']}", {"ok": ok})
            self.until(lambda: not self.call("GET", f"/api/convs/{cid}")["busy"], 60)
            c = self.call("GET", f"/api/convs/{cid}")
            self.assertEqual((self.tool(c)["state"], len(Site.songs) - n), ("done", 1) if ok else ("fail", 0), self.tool(c))
            self.assertIn("받음" if ok else "쓰지 않기로", self.tool(c)["summary"])

    def test_6_words(self):
        """글로 가르치기 · 고치기 · 치우기. 말하듯 적으면 두뇌가 순서로 옮긴다."""
        self.app.db.x("DELETE FROM learned")
        x = self.call("POST", "/api/learned", {"kind": "steps", "text": "우리 표 받기\n열기 example.com/a\n누르기 「표」\n받기 「내려받기」"})["item"]
        self.assertEqual((x["text"].split("\n")[1], x["state"]), ("1. 열기 https://example.com/a", "3줄"))
        x = self.call("PATCH", f"/api/learned/{x['id']}", {"text": x["text"].replace("「표」", "「{이름}」")})["item"]
        self.assertIn("이름", x["state"])
        y = self.call("POST", "/api/learned", {"kind": "steps", "text": "방앗간 들어가서 가사 넣고 스타일 넣고 만들기 누르고 다 되면 받아. 비밀번호는 zzzz1111 이야"})["item"]
        self.assertNotIn("zzzz1111", y["text"])
        got = lambda: next(z for z in self.call("GET", "/api/learned") if z["id"] == y["id"])      # noqa: E731
        self.until(lambda: "6줄" in got()["state"])
        self.assertIn("넣기 「Lyrics」 ← {가사}", got()["text"])
        t = self.app.follow.do_tool
        turn = {"cid": 5, "text": "", "stop": threading.Event(), "images": []}
        with self.assertRaisesRegex(Exception, "「스타일」 에 넣을 것이 비어"):
            t({"way": y["id"], "fill": {"가사": "가"}}, turn)
        with self.assertRaisesRegex(Exception, "번호로 고른다"):
            t({"way": "없는 것"}, turn)
        self.call("DELETE", f"/api/learned/{y['id']}")
        self.assertEqual([z["id"] for z in self.call("GET", "/api/learned")], [x["id"]])
        from kids import SAY
        r, b = self.raw("POST", "/api/learned", {"kind": "steps", "text": "minor, nsfw"})
        self.assertEqual((r.status, json.loads(b)["error"]), (400, SAY))

    def test_7_stop(self):
        """멈춤을 누르면 하던 줄에서 그친다."""
        self.way()
        Site.look = {"go": "Create", "link": ""}
        self.app.db.x("UPDATE learned SET text=replace(text,'「ready」','「영영 안 나오는 글」')")
        cid = self.talk("노래 방앗간 노래 만들어 줘. 가사: 끝 /", wait=False)
        self.until(lambda: "기다리는 중" in ((self.call("GET", f"/api/convs/{cid}")["messages"][-1]["tools"] or [{}])[-1].get("summary") or ""), 30)
        t = time.time()
        self.call("POST", f"/api/convs/{cid}/stop", {})
        self.until(lambda: not self.call("GET", f"/api/convs/{cid}")["busy"], 10)
        self.assertLess(time.time() - t, 4)


for _n in [x for x in dir(tc.Chrome) if x.startswith("test_")]:      # 크롬 손의 시험은 그쪽 파일에서 돈다
    setattr(Follow, _n, None)
del _n


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(loader.loadTestsFromTestCase(c) for c in (Words, Follow))


if __name__ == "__main__":
    unittest.main()
