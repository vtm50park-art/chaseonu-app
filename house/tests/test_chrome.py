# -*- coding: utf-8 -*-
"""크롬 손을 진짜로: 크로미움에 우리 확장을 올리고, 지어낸 사이트에서 넣기 · 끌기 · 안쪽 화면 · 그림자 · 올리기 · 받기 · 끊김 · 사람 확인 넘겨받기."""
import glob
import http.server
import json
import os
import shutil
import subprocess
import threading
import time
import unittest

import base

EXE = os.environ.get("CHROME_EXE") or next(iter(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux64/chrome")), "")
A = "<!doctype html><meta charset=utf-8><title>%s</title><style>body{font:16px sans-serif}</style>"
PAGES = {
    "/form": A % "신청서" + """<h1>신청서</h1><form onsubmit="event.preventDefault();out.textContent='보냄:'+[이름.value,동네.value,약관.checked,날.value,소개.innerText].join('|')">
<label>이름 <input id=이름></label><label>비밀 <input type=password id=pw></label><select id=동네 aria-label=동네><option>고르기<option>북쪽 마을<option>남쪽 마을</select>
<label><input type=checkbox id=약관>약관 동의</label><input type=date id=날 aria-label=날짜><div id=소개 contenteditable aria-label=소개 style="border:1px solid;min-height:20px"></div><button>보내기</button></form><p id=out></p>
<div style="height:1600px"></div><button onclick="out.textContent='맨 아래 눌림'">맨 아래 단추</button>""",
    "/drag": A % "끌기" + """<div id=a draggable=true style="width:80px;height:40px;background:#fc0" aria-label=상자>상자</div><div id=b style="width:200px;height:120px;margin:60px;border:2px dashed" tabindex=0 aria-label=바구니>바구니</div>
<div id=k tabindex=0 aria-label=손잡이 style="position:absolute;left:300px;top:20px;width:30px;height:30px;background:#09f"></div><p id=o></p>
<script>a.ondragstart=e=>e.dataTransfer.setData('text','상자');b.ondragover=e=>e.preventDefault();b.ondrop=e=>{e.preventDefault();o.textContent='담김:'+e.dataTransfer.getData('text')};
let on=0;k.onmousedown=()=>on=1;onmousemove=e=>{if(on)k.style.left=e.clientX-15+'px'};onmouseup=()=>{if(on){on=0;o.textContent='손잡이:'+Math.round(k.offsetLeft)}}</script>""",
    "/outer": A % "바깥" + """<h1>바깥</h1><div style="height:900px"></div><iframe src="http://localhost:%PORT%/inner" style="width:420px;height:160px;margin-left:70px"></iframe><iframe src="/inner?2" style="width:420px;height:160px"></iframe>""",
    "/inner": A % "안쪽" + """<label>안쪽 이름 <input id=i></label><button onclick="t.textContent='안쪽 받음:'+i.value+location.search">안쪽 단추</button><p id=t></p>""",
    "/shadow": A % "그림자" + """<x-box></x-box><p id=o></p><script>customElements.define('x-box',class extends HTMLElement{connectedCallback(){const r=this.attachShadow({mode:'open'});r.innerHTML='<input aria-label="그림자 칸"><button>그림자 단추</button>';r.querySelector('button').onclick=()=>o.textContent='그림자:'+r.querySelector('input').value}})</script>""",
    "/stubborn": A % "고집" + """<button id=x aria-label="자판만 듣는 단추">자판</button><div style="position:relative"><button id=y style="width:160px">덮인 단추</button><div style="position:absolute;inset:0" id=cover></div></div><canvas id=c width=300 height=200 style="border:1px solid"></canvas><p id=o></p>
<script>x.onmousedown=e=>e.preventDefault();x.onclick=e=>{if(e.detail===0)o.textContent='자판으로 됨'};y.onclick=()=>o.textContent='덮인 것 됨';c.onclick=e=>{const b=c.getBoundingClientRect();o.textContent='그림판:'+Math.round(e.clientX-b.x)+','+Math.round(e.clientY-b.y)}</script>""",
    "/menu": A % "메뉴" + """<button onclick="m.hidden=!m.hidden" role=combobox aria-label=과일>고르세요</button><div id=m hidden><div role=option tabindex=0 onclick="o.textContent='고름:사과'">사과</div><div role=option tabindex=0 onclick="o.textContent='고름:배'">배</div></div><p id=o></p>
<button onclick="if(confirm('지울까요?'))o.textContent='지움';else o.textContent='그대로'">지우기</button><button onclick="alert('안녕')">알림</button><button onclick="window.open('/inner?new')">새 창</button><button ondblclick="o.textContent='두 번'">두 번 단추</button>""",
    "/up": A % "올리기" + """<input type=file id=f multiple hidden><button onclick="f.click()">사진 올리기</button><p id=o></p><script>f.onchange=async()=>{o.textContent='올라옴:'+(await Promise.all([...f.files].map(async x=>x.name+'='+await x.text()))).join(';')}</script><a href="/file.txt" download>자료 받기</a>""",
    "/human": A % "확인" + """<h1>잠깐만요</h1><p>로봇이 아닙니다 <button id=h style="width:200px;height:60px">확인 칸</button></p><script>h.onclick=()=>{setTimeout(()=>document.body.innerHTML='<h1>들어왔습니다</h1><button>계속</button>',300)}</script>""",
    "/talk": A % "글" + "<h1>글</h1><p>어떤 사이트는 로봇이 아닙니다 라는 칸을 띄운다는 이야기.</p><button>다음</button>",
}


class Site(http.server.BaseHTTPRequestHandler):
    hits: list = []

    def do_GET(self):
        self.hits.append(self.path)
        p = self.path.split("?")[0]
        b = "받은 글".encode() if p == "/file.txt" else PAGES.get(p, "").replace("%PORT%", str(self.server.server_address[1])).encode()
        self.send_response(200 if b else 404)
        self.send_header("Content-Type", "text/plain; charset=utf-8" if p == "/file.txt" else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


@unittest.skipUnless(EXE and shutil.which("Xvfb"), "크로미움과 Xvfb 가 있는 곳에서만")
class Chrome(base.House):
    tools = ("browser_hands",)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()
        cls.at = f"http://127.0.0.1:{cls.site.server_address[1]}"
        for _ in range(6):      # 빈 화면 번호를 스스로 고르게. 방금 끝난 화면이 같은 번호의 문을 뒤늦게 치우는 일이 있어 문이 남아 있는지 보고 쓴다
            r, w = os.pipe()
            cls.x = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "1400x1000x24"], pass_fds=(w,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            os.close(w)
            n = os.read(r, 20).decode().strip()
            os.close(r)
            time.sleep(0.5)
            if n and os.path.exists("/tmp/.X11-unix/X" + n):
                break
            cls.x.terminate()
            cls.x.wait()
        os.environ["DISPLAY"] = ":" + n
        c = cls.app.chrome
        # 크로미움은 켜지면 제 새 판과 구글을 묻는다. 시험에서는 이 PC 밖으로 나가는 길을 통째로 막는다
        c.exe, c.args = EXE, ["--no-sandbox", "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE localhost", f"--load-extension={c.folder}", "--disable-gpu"]
        cls.stop = threading.Event()

    @classmethod
    def tearDownClass(cls):
        p = getattr(cls.app.chrome, "proc", None)
        if p:
            p.terminate()
            p.wait(10)
        cls.x.terminate()
        cls.x.wait()
        cls.site.shutdown()
        super().tearDownClass()

    def do(self, what, /, **a):
        r = self.app.hands.run(self.app.box.specs()["browser_" + what], a, {"cid": a.pop("cid", 1), "text": "", "stop": self.stop, "images": []}, lambda t: None)
        self.last = r
        return r["text"]

    def num(self, word):
        return next(int(x.split(" ")[0]) for x in self.last["text"].split("\n") if "[" in x and word in x)

    def test_01_open_and_form(self):
        t = self.do("open", url=self.at + "/form")
        self.assertIn("[입력칸] 이름", t)
        self.assertTrue(self.call("GET", "/api/chrome")["on"])
        self.do("type", n=self.num("] 이름"), text="홍길동 🌿")
        self.do("type", name="비밀", text="몰래쓴말")
        self.assertNotIn("몰래쓴말", self.last["text"])
        self.do("select", n=self.num("동네"), value="남쪽")
        self.do("click", text="약관 동의")
        self.do("type", name="날짜", text="2026-12-24")
        self.do("type", name="소개", text="안녕하세요 여러분")
        self.assertIn("보냄:홍길동 🌿|남쪽 마을|true|2026-12-24|안녕하세요 여러분", self.do("click", text="보내기"))
        self.assertIn("보냄:홍길동 🌿 님|", (self.do("type", name="이름", text=" 님", add=True), self.do("type", name="이름", text="", add=True, submit=True))[1])
        self.assertIn("맨 아래 눌림", self.do("click", text="맨 아래 단추"))
        self.assertIn("세로", self.do("scroll", to="top"))

    def test_02_same_page_once(self):
        self.do("open", url=self.at + "/talk")
        n = Site.hits.count("/talk")
        self.assertIn("이미 열려", self.do("open", url=self.at + "/talk"))
        self.assertEqual(Site.hits.count("/talk"), n)

    def test_03_drag(self):
        self.do("open", url=self.at + "/drag")
        self.assertIn("담김:상자", self.do("drag", n=self.num("상자"), to=self.num("바구니")))
        w, h = self.app.browser.desks[1].scale
        self.assertRegex(self.do("drag", n=self.num("손잡이"), to_x=600 / w * 1000, to_y=35 / h * 1000), r"손잡이:58\d")

    def test_04_frames(self):
        self.do("open", url=self.at + "/outer")
        t = self.last["text"]
        self.assertEqual(t.count("안쪽 단추"), 4, t)      # 번호 목록 둘 + 글 둘
        ns = [int(x.split(" ")[0]) for x in t.split("\n") if "[입력칸] 안쪽 이름" in x]
        self.do("type", n=ns[0], text="가나")
        bs = [int(x.split(" ")[0]) for x in self.last["text"].split("\n") if "[단추] 안쪽 단추" in x]
        t = self.do("click", n=bs[0]) + self.do("click", n=bs[1])
        self.assertTrue("안쪽 받음:가나" in t and "안쪽 받음:?2" in t or "안쪽 받음:가나?2" in t, t)

    def test_05_shadow(self):
        self.do("open", url=self.at + "/shadow")
        self.do("type", name="그림자 칸", text="속까지")
        self.assertIn("그림자:속까지", self.do("click", text="그림자 단추"))

    def test_06_other_ways(self):
        self.do("open", url=self.at + "/stubborn")
        self.assertIn("자판으로 됨", self.do("click", text="자판만 듣는"))
        self.assertIn("덮인 것 됨", self.do("click", text="덮인 단추"))
        self.do("look", picture=True)
        self.assertEqual((len(self.last["see"]), len(self.last["media"])), (1, 1))
        d = self.app.browser.desks[1]
        f, i, x = next(y for y in d.items if y[2]["k"] == "그림판")
        self.assertRegex(self.do("click", x=(x["x"] + 100) / d.scale[0] * 1000, y=(x["y"] + 50) / d.scale[1] * 1000), r"그림판:(99|100|101),(49|50|51)")

    def test_07_menu_dialog_window(self):
        self.do("open", url=self.at + "/menu")
        self.assertIn("고름:배", self.do("select", n=self.num("과일"), value="배"))
        self.assertIn("지울까요?", self.do("click", text="지우기"))
        self.assertIn("그대로", self.do("dialog", ok=False))
        self.do("click", text="지우기")
        self.assertIn("지움", self.do("dialog", ok=True))
        self.assertIn("알림창: 「안녕」", self.do("click", text="알림"))
        self.assertIn("두 번", self.do("click", text="두 번 단추", how="double"))
        self.assertIn("/inner?new", self.do("click", text="새 창"))
        t = self.do("tabs")
        self.assertIn("(지금) 안쪽", t)
        self.do("tabs", do="close", i=2)
        self.assertIn("메뉴", self.do("look"))

    def test_08_upload_download(self):
        p = self.d("자료 하나.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("내용이다")
        self.do("open", url=self.at + "/up")
        self.assertIn("올라옴:자료 하나.txt=내용이다", self.do("upload", files=[p], n=self.num("사진 올리기")))
        t = self.do("click", text="자료 받기")
        self.assertIn("받은 파일:", t)
        with open(t.split("받은 파일: ")[1].split("\n")[0], encoding="utf-8") as f:
            self.assertEqual(f.read(), "받은 글")

    def test_09_rejoin(self):
        """잇던 줄이 끊겨도 확장이 스스로 다시 잇고, 열어 둔 탭 그대로 이어 간다."""
        self.do("open", url=self.at + "/form")
        self.app.chrome.sock.close()
        t0 = time.time()
        self.assertIn("신청서", self.do("look"))
        self.assertLess(time.time() - t0, 12)
        self.do("type", name="이름", text="다시")
        self.app.chrome.sock.close()
        self.until(lambda: not self.app.chrome.on.is_set())
        d = self.app.browser.desks[1]
        with self.assertRaises(Exception):
            self.app.browser._tab(d)
        self.assertTrue(d.tabs)      # 끊긴 사이에 책상을 비우지 않는다
        self.assertIn("보냄:다시", self.do("click", text="보내기") if "신청서" in self.do("look") else "")

    def test_15_closed_window(self):
        """크롬 창이 통째로 닫혀도 다시 켜고 보던 화면부터 이어 간다."""
        self.do("open", url=self.at + "/menu")
        p = self.app.chrome.proc
        p.terminate()
        p.wait(10)
        self.until(lambda: not self.app.chrome.on.is_set())
        self.app.chrome.opened = 0
        t = self.do("click", text="알림")
        self.assertTrue("다시 열었습니다" in t and "메뉴" in t, t)
        self.assertIn("알림창: 「안녕」", self.do("click", text="알림"))

    def test_16_dead_page(self):
        """화면 하나가 죽어도(크롬은 살아 있음) 오래 기다리지 않고 보던 주소를 새로 열어 이어 간다."""
        self.do("open", cid=3, url=self.at + "/menu")
        h = self.app.browser
        for idle in (True, False):
            tab = h.desks[3].cur
            self.app.chrome.post("cmd", tab=tab, method="Page.crash", params={})
            if idle:
                self.until(lambda: tab not in self.app.chrome.tabs)
            t0 = time.time()
            t = self.do("look", cid=3)
            self.assertTrue("다시 열었습니다" in t and "메뉴" in t, t)
            self.assertLess(time.time() - t0, 10)
        self.assertIn("알림창: 「안녕」", self.do("click", cid=3, text="알림"))

    def test_17_small_screen(self):
        """일하는 동안 대화에 지금 화면이 가고, 끝나면 거둔다. 그림은 그 대화가 보는 화면이다."""
        got, old = [], self.app.browser.emit
        self.app.browser.emit = lambda c, k, d: (got.append((c, d)) if k == "page" else None, old(c, k, d))
        self.addCleanup(setattr, self.app.browser, "emit", old)
        self.do("open", cid=1, url=self.at + "/talk")
        self.assertEqual((got[0][0], got[0][1]["url"], got[0][1]["shot"], got[-1]), (1, self.at + "/talk", "/api/chrome/shot?conv=1", (1, {"done": True})))
        r, b = self.raw("GET", "/api/chrome/shot?conv=1&n=3")
        self.assertTrue(r.status == 200 and b[:2] == b"\xff\xd8")
        self.assertEqual(self.raw("GET", "/api/chrome/shot?conv=99")[0].status, 400)

    def test_10_human(self):
        """사람 확인: 자리를 띄우고 기다리는 동안 다른 대화는 계속되고, 누르신 자리가 그 창으로 가고, 하던 일을 이어 간다."""
        got = []
        t = threading.Thread(target=lambda: got.append(self.app.hands.run(self.app.box.specs()["browser_open"], {"url": self.at + "/human"}, {"cid": 1, "text": "", "stop": self.stop, "images": []}, lambda x: None)["text"]), daemon=True)
        t.start()
        a = self.until(lambda: self.call("GET", "/api/human"), 15)[0]
        self.assertEqual((a["say"], a["conv"]), ("여기 한 번만 눌러 주세요", 1))
        r, b = self.raw("GET", a["shot"])
        self.assertTrue(r.status == 200 and b[:2] == b"\xff\xd8" and len(b) > 1500, (r.status, b[:200].decode("utf-8", "replace"), len(b), a))
        self.assertIn("바깥", self.do("open", cid=2, url=self.at + "/outer"))      # 다른 대화의 크롬 일
        self.assertTrue(t.is_alive())
        h = self.app.browser
        c = h._crop(h.asks[a["id"]])
        b = self.app.browser.js(a_tab := h.asks[a["id"]]["tab"], next(f for f in h.frames(a_tab) if f["top"]), "(() => { const r = document.querySelector('#h').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] })()")
        self.assertTrue(self.call("POST", f"/api/human/{a['id']}", {"x": (b[0] - c["x"]) / c["w"], "y": (b[1] - c["y"]) / c["h"]})["ok"])
        t.join(15)
        self.assertTrue(got and "들어왔습니다" in got[0], got)
        self.assertEqual(self.call("GET", "/api/human"), [])

    def test_11_plain_words(self):
        """글에 그 말이 나올 뿐이면 띄우지 않는다."""
        self.assertIn("이야기", self.do("open", url=self.at + "/talk"))

    def test_12_guards(self):
        self.assertIn("그런 건 안 보입니다.", self.do("open", url="https://huggingface.co/x/toddler_test/resolve/main/a.safetensors"))
        import credit
        for host, name, link, want in (("app.klingai.com", "Generate", False, "클링"), ("app.klingai.com", "가격 보기", False, ""), ("app.klingai.com", "", False, "클링"), ("example.com", "결제", False, ""), ("klingai.com.evil.io", "Generate", False, "")):
            self.assertEqual(credit.press(host, name, link), want)
        self.assertFalse(hasattr(self.app.chrome, "guard"))

    def test_13_brain_sees(self):
        """두뇌가 부르고, 그림을 달라고 하면 그림이 두뇌에게 간다. 저장되는 글에는 그림이 남지 않는다."""
        steps = [["봤습니다"], [{"call": ("browser_look", {"picture": True})}], [{"call": ("browser_open", {"url": self.at + "/talk"})}]]
        self.brain.plan = lambda b: steps.pop()
        c = self.talk("그 글 봐 줘")
        self.assertEqual(c["messages"][-1]["text"], "봤습니다")
        self.assertTrue(any("images" in m or "사진" in m.get("content", "") for m in self.brain.asked[-1]["messages"][-1:]))
        self.assertNotIn("/9j/", json.dumps([dict(x) for x in self.app.db.q("SELECT * FROM messages")], default=str))

    def test_14_only_ours(self):
        """우리 확장이 아니면 문을 열지 않는다."""
        import http.client
        p = self.app.chrome.port
        for h in ({"Origin": "https://evil.example"}, {"Origin": "chrome-extension://" + "a" * 32}, {}):
            c = http.client.HTTPConnection("127.0.0.1", p, timeout=5)
            c.request("GET", "/ext", headers={"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Key": "eA==", "Sec-WebSocket-Version": "13", **h})
            self.assertEqual(c.getresponse().status, 403)
            c.close()


if __name__ == "__main__":
    unittest.main()
