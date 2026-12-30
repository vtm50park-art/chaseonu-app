# -*- coding: utf-8 -*-
"""약속(CONTRACT.md)대로 답하는 가짜 서버. 화면만 볼 때 쓴다. 표준 라이브러리만.
  python3 mock.py 8199        빈 집
  python3 mock.py 8199 --met  첫 만남을 마친 집
  python3 mock.py 8199 --long 긴 대화(글 500개) 하나를 넣어 둔다
말씀에 「크레딧」이 있으면 승인 카드, 「길게」가 있으면 오래 말하기, 「꾸며」가 있으면 꾸밈을 스스로 바꾼다."""
import hashlib, http.server, json, os, queue, random, re, signal, struct, sys, threading, time, urllib.parse, zlib

sys.dont_write_bytecode = True
import mock_bench, mock_desk, mock_studio  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "..", "..", "static")
L = threading.RLock()
G = {"pw": None, "sess": set(), "n": 100, "look": None, "look_back": [], "keys": {"hf": "", "civitai": ""}}
LOG = {}
CONVS, FILES, CARDS, JOBS, STOP, LOOKS, SETS = {}, {}, {}, {}, {}, [], []
SUBS = {}          # 대화 번호(또는 "all") → [큐]
GB = 1024 ** 3
G["hello"] = {"done": "--met" in sys.argv, "name": "차선우", "call_me": "본부장님", "tone": "차분하게", "traits": "", "about": ""}
LEARNED = [{"id": 1, "text": "표는 숫자 칸을 오른쪽에 맞춘다.", "kind": "way", "source": "owner", "time": 1766900000}, {"id": 2, "text": "새벽빛과 젖은 바닥이 있는 장면을 좋아하신다. 사람보다 공간이 먼저 보이는 구도를 고르신다.", "kind": "taste", "source": "self", "time": 1766980000}, {"id": 3, "text": "글을 고칠 때는 고친 곳만 먼저 보여 드린다.", "kind": "way", "source": "owner", "time": 1766800000}, {"id": 4, "text": "아침에는 짧은 답을, 밤에는 긴 이야기를 편하게 여기신다.", "kind": "taste", "source": "self", "time": 1766990000}, {"id": 5, "text": "조명 배치 모음.pdf", "kind": "folder", "path": "자료/조명 배치 모음.pdf", "state": "파일 1개 읽음", "source": "owner", "time": 1766700000}]
SETTINGS = {"brains": [{"name": "큰두뇌 27B", "size": 16_400_000_000}, {"name": "날쌘두뇌 8B", "size": 4_900_000_000}, {"name": "글쟁이 12B 긴 이름을 가진 두뇌 IQ4_XS", "size": 7_100_000_000}], "brain": "큰두뇌 27B", "persona": "짧고 또렷하게 답한다.",
            "tools": [{"id": "web", "label": "웹 찾기", "on": True, "ok": True}, {"id": "pc", "label": "컴퓨터 손", "on": True, "ok": True}, {"id": "draw", "label": "그림 그리기", "on": True, "ok": True}, {"id": "video", "label": "영상 만들기", "on": False, "ok": True}, {"id": "files", "label": "파일 읽기", "on": True, "ok": False}]}
FIRST = {"theme": "dark", "accent": "#c8a45c", "bg": {"kind": "none", "url": "", "dim": 0.5, "blur": 0}, "font": "", "scale": 1, "density": "normal", "radius": 14, "motion": True, "name": "", "avatar": "", "greeting": "", "layout": "", "css": ""}
G["look"] = dict(FIRST)
KINDS = ["image", "lora", "video", "brain", "upscale", "controlnet", "vae", "text_encoder", "embedding", "workflow"]
BASE = {"image": ["SDXL", "Illustrious", "Flux", "Pony"], "lora": ["SDXL", "Flux", "Illustrious"], "video": ["Wan", "LTX"], "brain": ["Qwen", "Gemma", "Llama"]}
WORD = ["새벽 항구", "Granite Portrait", "비 온 뒤 골목", "Velvet Noir", "Copper Light", "한지 결", "Marble Hall", "Night Tram", "종이 새", "Slow Shutter", "Ink Harbor", "먹빛 산수", "Studio Eleven", "Film Grain 35", "Blue Hour", "낮은 음", "Northwind", "Long Take"]


def nid():
    with L:
        G["n"] += 1
        return G["n"]


PHOTOS = sorted(n for n in os.listdir(os.path.join(STATIC, "photos")) if "_640." in n and n.endswith(".webp") and not n.startswith("face"))


def art(seed, w=600, h=800):
    """견본 사진 자리: 이 집의 방 사진을 돌려 쓴다."""
    return open(os.path.join(STATIC, "photos", PHOTOS[zlib.crc32(str(seed).encode()) % len(PHOTOS)]), "rb").read()


def png(seed, w=480, h=640):
    r = random.Random(seed)
    a, b = [r.randrange(30, 120) for _ in "rgb"], [r.randrange(120, 240) for _ in "rgb"]
    rows = b"".join(b"\0" + bytes(int(a[k] + (b[k] - a[k]) * (y / h * .7 + x / w * .3)) for x in range(w) for k in range(3)) for y in range(h))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(rows)) + ch(b"IEND", b"")


FILES["harbor.png"] = ("image/png", png("harbor", 720, 480))
FILES["alley.png"] = ("image/png", png("alley", 480, 640))
FILES["white.svg"] = ("image/svg+xml", b'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><rect width="800" height="600" fill="#fff"/></svg>')
FILES["black.svg"] = ("image/svg+xml", b'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><rect width="800" height="600" fill="#000"/></svg>')
FILES["noise.svg"] = ("image/svg+xml", ('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600">' + "".join(f'<rect x="{x * 40}" y="{y * 40}" width="40" height="40" fill="hsl({(x * 47 + y * 91) % 360} 90% {[12, 50, 92][(x + y) % 3]}%)"/>' for x in range(20) for y in range(15)) + "</svg>").encode())
if os.path.exists(os.path.join(HERE, "clip.webm")):
    FILES["clip.webm"] = ("video/webm", open(os.path.join(HERE, "clip.webm"), "rb").read())


def model(i, kind=""):
    r = random.Random(i * 7 + 1)
    k = kind or KINDS[0 if i % 5 in (0, 1) else 1 if i % 5 == 2 else r.randrange(len(KINDS))]
    site = "hf" if k == "brain" or i % 3 == 0 else "civitai"
    name = f"{WORD[i % len(WORD)]} {'v%d' % (i % 7 + 1) if site == 'civitai' else ''}".strip() if k != "brain" else f"Qwen3-{[4, 8, 14, 27, 32][i % 5]}B-Instruct-GGUF"
    return {"site": site, "ref": f"maker{i}/{name.replace(' ', '-')}" if site == "hf" else str(70000 + i), "name": name, "by": f"maker{i % 23}", "kind": k, "base": r.choice(BASE.get(k, [""])), "size": None if site == "hf" else int(r.uniform(.1, 7) * GB),
            "downloads": r.randrange(300, 2_400_000), "likes": r.randrange(10, 60_000), "thumb": "" if i % 6 == 0 else f"https://images.example/{i}.jpeg", "licence": "apache-2.0", "url": "", "have": False}


SHELF = []
for n, (nm, k, sz, th, use, tr) in enumerate([
        ("큰두뇌 27B", "brain", 16.4, 0, ["brain"], ""), ("날쌘두뇌 8B", "brain", 4.9, 0, [], ""), ("눈 밝은 7B", "brain", 5.2, 0, ["eye"], ""), ("Granite Portrait XL", "image", 6.9, 1, ["image_real"], ""), ("먹빛 산수", "image", 6.6, 1, ["image_art"], ""), ("Copper Light", "image", 6.9, 1, [], ""),
        ("Night Tram", "image", 11.9, 1, [], ""), ("한지 결", "lora", .22, 1, ["loras"], "hanji texture"), ("Film Grain 35", "lora", .14, 1, ["loras"], "film grain"), ("Slow Shutter", "lora", .3, 1, [], "slow shutter"), ("Long Take 14B", "video", 14.3, 1, ["video"], ""), ("Clear 4x", "upscale", .07, 0, ["upscale"], ""), ("고운 VAE", "vae", .33, 0, [], ""), ("t5xxl fp8", "text_encoder", 4.9, 0, [], "")]):
    SHELF.append({"id": f"m{n}", "key": nm, "name": nm, "kind": k, "size": int(sz * GB), "site": "civitai" if th else "hf", "thumb": f"https://images.example/{n + 40}.jpeg" if th else "", "used_by": use, "trigger": tr, "note": "", "base": "SDXL" if k in ("lora", "image") else "", "url": ""})
STR = {"m7": .8, "m8": .45}
SETS += [{"id": 1, "name": "실사 화보", "slots": {}, "on": True}, {"id": 2, "name": "수묵 그림책", "slots": {}, "on": False}]


def slots():
    out = {k: next((m["key"] for m in SHELF if k in m["used_by"]), "") for k in ("brain", "eye", "image_real", "image_art", "image_person", "video", "upscale", "voice")}
    out["loras"] = [{"key": m["key"], "name": m["name"], "strength": STR.get(m["id"], .8)} for m in SHELF if "loras" in m["used_by"]]
    return out


def emit(ch, kind, data):
    with L:
        G["seq"] = G.get("seq", 0) + 1
        ev = (G["seq"], kind, json.dumps(data, ensure_ascii=False))
        LOG.setdefault(ch, []).append(ev)
        for q in SUBS.get(ch, []):
            q.put(ev)


def job_run(i, use):
    j = JOBS[i]
    while j["got"] < j["total"]:
        time.sleep(.12)
        if j["state"] == "cancel":
            return emit("all", "job", {"job": j})
        if j["state"] == "pause":
            continue
        j["state"] = "run"
        j["speed"] = 84_000_000 + random.randrange(9_000_000)
        j["got"] = min(j["total"], j["got"] + j["total"] // j["steps"])
        j["left"] = int((j["total"] - j["got"]) / j["speed"])
        emit("all", "job", {"job": j})
    k = j["kind"]
    SHELF.append({"id": f"m{nid()}", "key": j["name"], "name": j["name"], "kind": k, "size": j["total"], "site": "civitai", "thumb": j["thumb"], "used_by": [], "trigger": "", "note": "", "base": "", "url": ""})
    if use:
        s = {"image": "image_real", "lora": "loras", "video": "video", "upscale": "upscale", "brain": "brain"}.get(k)
        for m in SHELF[:-1]:
            if s != "loras" and s in m["used_by"]:
                m["used_by"].remove(s)
        SHELF[-1]["used_by"] = [s] if s else []
    j["state"] = "done"
    emit("all", "job", {"job": j})
    emit("all", "shelf", {})


SAY = """항구의 새벽을 두 장으로 그렸습니다. **차가운 물빛**과 *가로등 불빛*을 맞세웠어요.

### 두 장의 차이

| 장 | 빛 | 걸린 시간 |
|---|---|--:|
| 첫 장 | 해 뜨기 전 푸른빛 | 12초 |
| 둘째 장 | 젖은 골목의 불빛 | 14초 |

1. 더 어둡게 하고 싶으시면 `dim` 값을 올리고
2. 가로로 길게 뽑으려면
   - 너비를 1536 으로
   - 높이는 그대로

```python
# 크기만 바꿔 다시 그리기
def redraw(width=1536, height=1024):
    return draw("새벽 항구", size=(width, height), steps=28)
```

<script>alert('막혀야 합니다')</script> 더 볼 곳: [그림 안내](https://example.com/guide) · [나쁜 주소](javascript:alert(1))"""


def answer(cid, text):
    c, st = CONVS[cid], STOP[cid]
    m = {"id": nid(), "role": "assistant", "text": "", "think": "", "time": int(time.time()), "files": [], "tools": [], "status": "run", "error": ""}
    with L:
        c["messages"].append(m)
    if c["title"] == "새 대화":
        c["title"] = text.strip().split("\n")[0][:24] or "새 대화"
    def put(k, s, d=.014):
        for t in re.findall(r"[\s\S]{1,5}", s):
            if st.is_set():
                return False
            with L:
                m[k] += t
                emit(cid, k, {"id": m["id"], "delta": t})
            time.sleep(d)
        return True
    def tool(name, label, summary, media=(), ok=True, d=.9):
        if st.is_set():
            return
        t = {"name": name, "label": label, "state": "start", "summary": "", "media": []}
        with L:
            m["tools"].append(t)
            emit(cid, "tool", {"id": m["id"], **t})
        st.wait(d)
        with L:
            t.update(state="done" if ok else "fail", summary=summary, media=list(media))
            emit(cid, "tool", {"id": m["id"], **t})
    if "크레딧" in text:
        put("text", "영상은 바깥 서비스로 만듭니다.\n\n")
        i = nid()
        CARDS[i] = {"id": i, "service": "바깥 영상 서비스", "what": "새벽 항구, 배 한 척이 천천히 들어오는 10초 영상", "estimate": "약 120 크레딧", "state": "wait", "conv": cid, "ev": threading.Event()}
        emit(cid, "credit", {"card": pub(CARDS[i])})
        while not CARDS[i]["ev"].wait(.1) and not st.is_set():
            pass
        if CARDS[i]["state"] == "ok":
            tool("make_video", "영상 만들기", "10초 · 1280×720", ["/media/clip.webm"] if "clip.webm" in FILES else [])
            put("text", "영상이 나왔습니다.")
        else:
            put("text", "만들지 않았습니다.")
    elif "모델 골라" in text:
        put("text", "이 가운데에서 골라 보시면 좋겠습니다.\n\n")
        tool("shelf_list", "가진 모델", "가진 모델 3개")
        m["tools"][-1]["models"] = [dict({k: x[k] for k in ("id", "name", "kind", "thumb", "base", "size", "used_by", "trigger")}, mine=True) for x in SHELF if x["name"] in ("Granite Portrait XL", "Copper Light", "Night Tram", "Slow Shutter")]
        emit(cid, "tool", {"id": m["id"], **m["tools"][-1]})
        put("text", "인물이면 앞의 것이 잘 맞습니다.")
    elif "찍는 법" in text:       # 말로 촬영 설정을 바꾼다
        emit("all", "studio", {"now": {"preset": "runway", "quality": "fast", "shot": {"framing": "knee", "lens": "135", "light": "night", "ratio": "9:16"}}})
        put("text", "무릎 위, 135mm, 야간으로 맞춰 두었습니다.")
    elif "꾸며" in text:
        put("text", "방을 밤길로 바꿔 보겠습니다.\n\n")
        tool("look_set", "꾸밈 바꾸기", "밤길, 주황 불빛")
        G["look"] = dict(G["look"], theme="drive", layout="side", font="pretendard", bg={"kind": "scene", "url": "", "dim": 0, "blur": 0})
        emit("all", "look", {"look": G["look"]})
        put("text", "바꾸었습니다.")
    elif "봐 줘" in text or "읽어" in text:
        doc = "읽어" in text
        t = {"name": "read_doc" if doc else "watch", "label": "문서 읽기" if doc else "보고 듣기", "state": "start", "summary": "", "media": []}
        m["tools"].append(t)
        emit(cid, "tool", {"id": m["id"], **t})
        t.update(look=DESK.watch("계약서.pdf" if doc else "로비를 걷는 영상", "doc" if doc else "video", 48 if doc else 3, "쪽" if doc else "초", st), state="done", summary="다 봄")
        emit(cid, "tool", {"id": m["id"], **t})
        put("text", "기간은 열두 달이고, 끝나기 한 달 전에 말이 없으면 이어집니다 (12쪽). 물어 줄 돈은 31쪽에 있습니다." if doc else "0:00 넓은 로비에서 시작합니다. 0:01 에 천천히 다가가고, 0:02 에 불빛이 바닥에 길게 비칩니다.")
    elif "크롬" in text:
        t = {"name": "browser_open", "label": "크롬에서 하기", "state": "start", "summary": "", "media": []}
        m["tools"].append(t)
        emit(cid, "tool", {"id": m["id"], **t})
        emit(cid, "page", {"title": "바닷가 숙소 예약", "url": "https://example.com/stay", "shot": "/api/chrome/shot"})
        st.wait(1.5)
        DESK.ask_human(cid, st)
        st.wait(.8)
        t.update(state="done", summary="예약 화면까지 열었습니다")
        emit(cid, "page", {"done": True})
        emit(cid, "tool", {"id": m["id"], **t})
        put("text", "예약 화면까지 열어 두었습니다.")
    elif "길게" in text:
        for n in range(1, 400):
            if not put("text", f"{n}번째 줄입니다. 멈추라 하실 때까지 이어서 말합니다.\n\n"):
                break
    elif "짧게" in text:
        put("text", "네, 짧게 답합니다.")
    else:
        put("think", "항구, 새벽, 두 장. 먼저 어울리는 빛을 찾고 그림 모델을 부른다. 비율은 가로 하나와 세로 하나.\n")
        tool("web_search", "웹 찾기", "새벽 항구 사진 참고 8건\nhttps://example.com/a\nhttps://example.com/b")
        tool("draw_image", "그림 그리기", "2장 · 28걸음 · 씨앗 88213", ["/media/harbor.png", "/media/alley.png"], d=1.2)
        put("text", SAY)
        if "실패" in text:
            tool("read_file", "파일 읽기", "그 자리에 파일이 없습니다", ok=False)
    m["status"] = "done"
    c["busy"], c["updated"] = False, int(time.time())
    emit(cid, "done", {"id": m["id"]})


pub = lambda c: {k: c[k] for k in ("id", "service", "what", "estimate", "state")}


STUDIO = mock_studio.Studio(emit, FILES, art)
BENCH = mock_bench.Bench(emit, FILES, png)
DESK = mock_desk.Room(emit, FILES, STATIC)
DESKS = ("/api/archive", "/api/shelves", "/api/books", "/api/see", "/api/human")


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def out(self, o, code=200, ctype="application/json; charset=utf-8", more=()):
        b = o if isinstance(o, bytes) else json.dumps(o, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in more:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def me(self):
        m = re.search(r"house=(\w+)", self.headers.get("Cookie") or "")
        return bool(m and m.group(1) in G["sess"])

    def enter(self):
        k = hashlib.sha1(os.urandom(9)).hexdigest()
        G["sess"].add(k)
        self.out({"ok": True}, more=[("Set-Cookie", f"house={k}; Path=/; HttpOnly; SameSite=Strict")])

    def sse(self, ch, after=None):
        q = queue.Queue()
        with L:
            for ev in LOG.get(ch, []) if after is not None else []:
                if ev[0] > after:
                    q.put(ev)
            SUBS.setdefault(ch, []).append(q)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(b": hi\n\n")
            self.wfile.flush()
            while True:
                try:
                    n, k, d = q.get(timeout=5)
                except queue.Empty:
                    n, k, d = 0, "ping", "{}"
                if k == "cut":
                    break
                self.wfile.write(((f"id: {n}\n" if n else "") + f"event: {k}\ndata: {d}\n\n").encode())
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with L:
                SUBS[ch].remove(q)
            self.close_connection = True

    def media(self, name):
        if name not in FILES:
            return self.out({"error": "없습니다"}, 404)
        t, b = FILES[name]
        m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if m:
            a, z = int(m.group(1)), int(m.group(2) or len(b) - 1)
            return self.out(b[a:z + 1], 206, t, [("Content-Range", f"bytes {a}-{z}/{len(b)}"), ("Accept-Ranges", "bytes")])
        self.out(b, 200, t, [("Accept-Ranges", "bytes")])

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        p, q = urllib.parse.unquote(u.path), dict(urllib.parse.parse_qsl(u.query))
        if p == "/" or p.startswith("/static/"):
            f = os.path.normpath(os.path.join(STATIC, "index.html" if p == "/" else p[8:]))
            if not f.startswith(os.path.normpath(STATIC)) or not os.path.isfile(f):
                return self.out({"error": "없습니다"}, 404)
            t = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json", ".woff2": "font/woff2", ".png": "image/png", ".webp": "image/webp"}.get(os.path.splitext(f)[1], "application/octet-stream")
            csp = [("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")]
            return self.out(open(f, "rb").read(), 200, t, csp)
        if p == "/api/state":
            on = self.me()
            return self.out({"setup": G["pw"] is not None, "login": on, "draw_pace": SETTINGS.get("draw_pace", "real"), **({"brain": {"name": SETTINGS["brain"], "ok": True, "pair": ["큰두뇌 27B", "날쌘두뇌 8B"], "speeds": {"큰두뇌 27B": {"tps": 14, "chars": 22}, "날쌘두뇌 8B": {"tps": 71, "chars": 94}}}, "tools": SETTINGS["tools"], "title": G["look"]["name"]} if on else {})})
        if not self.me():
            return self.out({"ok": False, "error": "로그인해 주세요"}, 401)
        if re.match(r"/api/(human/\d+|chrome)/shot$", p):
            return self.out(open(os.path.join(HERE, "captcha.webp" if "human" in p else "page.webp"), "rb").read(), 200, "image/webp")
        if p.startswith(DESKS):
            r = DESK.handle("GET", p, q, {})
            return self.out(r if r is not None else {"error": "없습니다"}, 200 if r is not None else 404)
        if p.startswith(("/api/studio/", "/api/bench")):
            r = (STUDIO if "studio" in p else BENCH).handle("GET", p, q, {})
            return self.out(r if r is not None else {"error": "없습니다"}, 200 if r is not None else 404)
        if p.startswith("/media/"):
            return self.media(p[7:])
        if p == "/api/convs":
            return self.out([{k: c[k] for k in ("id", "title", "updated")} for c in CONVS.values()])
        m = re.match(r"/api/convs/(\d+)(/events)?$", p)
        if m:
            c = CONVS.get(int(m.group(1)))
            if not c:
                return self.out({"error": "없는 대화입니다"}, 404)
            if m.group(2):
                return self.sse(c["id"], int(q["after"]) if q.get("after", "").isdigit() else None)
            with L:
                return self.out({k: c[k] for k in ("id", "title", "busy", "messages")} | {"cards": [pub(x) for x in CARDS.values() if x["conv"] == c["id"] and x["state"] == "wait"], "seq": G.get("seq", 0), "busy_for": time.time() - c["_at"] if c["busy"] and c.get("_at") else None})
        if p == "/api/events":
            return self.sse("all")
        if p == "/api/settings":
            return self.out(SETTINGS)
        if p == "/api/keys":
            return self.out({k: bool(v) for k, v in G["keys"].items()})
        if p == "/api/store/search":
            at = int(q.get("cursor") or 0)
            have = {m["name"] for m in SHELF}
            r = [model(i, q.get("kind", "")) for i in range(at, at + 24)]
            r = [dict(m, have=m["name"] in have) for m in r if q.get("site", "all") in ("all", m["site"]) and q.get("q", "").lower() in m["name"].lower()]
            return self.out({"items": r, "cursor": str(at + 24) if at < 96 else ""})
        if p == "/api/store/item":
            ref = q.get("ref", "")
            n = int(re.sub(r"\D", "", ref.split("@")[0].split("/")[-1 if q.get("site") == "civitai" else 0]) or 5) % 1000
            o = model(n)
            f = [{"file": f"{o['name']}-{x}.safetensors", "size": int(s * GB), "fits": t, "why": w} for x, s, t, w in (("fp8", 6.6, "좋음", "이 PC 메모리 32GB 에 넉넉합니다"), ("fp16", 13.1, "빠듯", "이 PC 메모리 32GB 의 41% 를 씁니다. 다른 모델과 함께 켜면 느려질 수 있습니다"), ("full", 29.8, "큼", "이 PC 보다 크거나 거의 다 씁니다"))]
            im = [{"url": f"https://images.example/{n + k * 100}.jpeg"} for k in range(6)]
            return self.out(dict(o, ref=ref + "@1", files=f, images=im, trigger="harbor light, blue hour", settings={"steps": 28, "cfgScale": 4.5, "sampler": "DPM++ 2M", "Size": "832x1216"}, desc="**새벽빛**에 맞춘 모델입니다. 물과 돌의 질감이 또렷하고 어두운 곳이 뭉개지지 않습니다.",
                                 versions=[{"id": str(k), "name": f"v{k}", "base": o["base"], "trigger": "harbor light, blue hour", "files": f, "images": im} for k in (3, 2, 1)] if o["site"] == "civitai" else []))
        if p == "/api/store/thumb":
            return self.out(art(q.get("url", "")), 200, "image/webp", [("Cache-Control", "max-age=600")])
        if p == "/api/store/jobs":
            return self.out(list(JOBS.values()))
        if p == "/api/shelf":
            return self.out({"items": [m for m in SHELF], "slots": slots()})
        if p == "/api/slots":
            return self.out(slots())
        if p == "/api/sets":
            return self.out(SETS)
        if p == "/api/look":
            return self.out(G["look"])
        if p == "/api/hello":
            return self.out(G["hello"])
        if p == "/api/learned":
            return self.out(LEARNED)
        if p == "/api/looks":
            return self.out(LOOKS)
        self.out({"error": "없습니다"}, 404)

    do_HEAD = do_GET

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def change(self):
        p, raw = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path), self.body()
        M = self.command
        if self.headers.get("X-House") != "1":
            return self.out({"error": "머리말이 없습니다"}, 403)
        if p == "/api/files" and self.me():
            name = urllib.parse.unquote(self.headers.get("X-Name") or "파일")
            t = self.headers.get("Content-Type") or "application/octet-stream"
            k = f"{nid()}{os.path.splitext(name)[1]}"
            FILES[k] = (t, raw)
            FILES["#" + k] = ("", name)
            time.sleep(.2)
            return self.out({"id": k, "name": name, "kind": t.split("/")[0] if t.split("/")[0] in ("image", "video", "audio") else "file", "url": "/media/" + k})
        d = json.loads(raw or b"{}")
        if p == "/api/setup" and G["pw"] is None:
            G["pw"] = d["password"]
            return self.enter()
        if p == "/api/login":
            return self.enter() if d.get("password") == G["pw"] else self.out({"ok": False, "error": "비밀번호가 맞지 않습니다"}, 401)
        if not self.me():
            return self.out({"ok": False, "error": "로그인해 주세요"}, 401)
        if p.startswith(DESKS):
            r = DESK.handle(M, p, {}, d)
            return self.out(r if r is not None else {"error": "없습니다"}, 200 if r is not None and r.get("ok", True) is not False else 400)
        if p.startswith(("/api/studio/", "/api/bench")):
            r = (STUDIO if "studio" in p else BENCH).handle(M, p, {}, d)
            return self.out(r if r is not None else {"error": "없습니다"}, 200 if r is not None else 404)
        if p == "/api/logout":
            G["sess"].clear()
            return self.out({"ok": True})
        if p == "/api/convs":
            i = nid()
            CONVS[i] = {"id": i, "title": "새 대화", "updated": int(time.time()), "busy": False, "messages": []}
            return self.out({k: CONVS[i][k] for k in ("id", "title", "updated")})
        m = re.match(r"/api/convs/(\d+)(?:/(send|stop))?$", p)
        if m:
            c = CONVS.get(int(m.group(1)))
            if not c:
                return self.out({"error": "없는 대화입니다"}, 404)
            if m.group(2) == "send":
                u = {"id": nid(), "role": "user", "text": d.get("text", ""), "think": "", "time": int(time.time()), "tools": [], "files": [{"name": FILES["#" + f][1], "kind": FILES[f][0].split("/")[0], "url": "/media/" + f} for f in d.get("files", [])]}
                with L:
                    c["messages"].append(u)
                    c["busy"] = True
                    c["_at"] = time.time()
                STOP[c["id"]] = threading.Event()
                threading.Thread(target=answer, args=(c["id"], u["text"]), daemon=True).start()
                return self.out({"ok": True, "message": u})
            if m.group(2) == "stop":
                if c["id"] in STOP:
                    STOP[c["id"]].set()
                return self.out({"ok": True})
            if M == "PATCH":
                c["title"] = d["title"]
            if M == "DELETE":
                CONVS.pop(c["id"])
            return self.out({"ok": True})
        if p.startswith("/api/credit/s"):
            (STUDIO if p[12:] in mock_studio.CARDS else BENCH).answer(p[12:], d["ok"])
            return self.out({"ok": True})
        m = re.match(r"/api/credit/(\d+)$", p)
        if m:
            c = CARDS[int(m.group(1))]
            c["state"] = "ok" if d["ok"] else "no"
            c["ev"].set()
            emit(c["conv"], "credit", {"card": pub(c)})
            return self.out({"ok": True})
        if p == "/api/settings":
            for t in d.get("tools", []):
                next(x for x in SETTINGS["tools"] if x["id"] == t["id"])["on"] = t["on"]
            if d.get("flip"):
                d["brain"] = "날쌘두뇌 8B" if SETTINGS["brain"] == "큰두뇌 27B" else "큰두뇌 27B"
            SETTINGS.update({k: d[k] for k in ("brain", "persona", "draw_pace") if k in d})
            return self.out(SETTINGS)
        if p == "/api/keys":
            G["keys"].update(d)
            return self.out({"ok": True})
        if p == "/api/store/get":
            i, o = nid(), model(int(re.sub(r"\D", "", d["ref"].split("@")[0].split("/")[0]) or 5) % 1000)
            JOBS[i] = {"id": i, "name": o["name"], "kind": o["kind"], "got": 0, "total": o["size"] or int(5.1 * GB), "speed": 0, "left": None, "state": "wait", "note": "", "error": "", "use": bool(d.get("use")), "thumb": o["thumb"], "steps": 60}
            threading.Thread(target=job_run, args=(i, d.get("use")), daemon=True).start()
            return self.out({"ok": True, "job": JOBS[i]})
        m = re.match(r"/api/store/jobs/(\d+)$", p)
        if m:
            JOBS[int(m.group(1))]["state"] = {"pause": "pause", "resume": "run", "cancel": "cancel"}[d["do"]]
            emit("all", "job", {"job": JOBS[int(m.group(1))]})
            return self.out({"ok": True})
        m = re.match(r"/api/shelf/(\w+)(?:/(use|remove))?$", p)
        if m:
            x = next(y for y in SHELF if y["id"] == m.group(1))
            if m.group(2) == "remove":
                SHELF.remove(x)
            elif m.group(2) == "use":
                s = d["slot"]
                if s != "loras":
                    for y in SHELF:
                        y["used_by"] = [z for z in y["used_by"] if z != s]
                x["used_by"] = [z for z in x["used_by"] if z != s] + ([] if d.get("off") else [s])
                if "strength" in d:
                    STR[x["id"]] = d["strength"]
                if s == "brain":
                    SETTINGS["brain"] = x["name"]
                emit("all", "slots", {"slots": slots()})
            else:
                x.update({k: d[k] for k in ("name", "note") if k in d})
            emit("all", "shelf", {})
            return self.out({"ok": True})
        if p == "/api/sets":
            SETS.append({"id": nid(), "name": d["name"], "slots": slots(), "on": True})
            return self.out({"ok": True})
        m = re.match(r"/api/sets/(\w+)/use$", p)
        if m:
            for s in SETS:
                s["on"] = str(s["id"]) == m.group(1)
            return self.out({"ok": True})
        if p == "/api/look":
            G["look_back"].append(G["look"])
            G["look"] = dict(G["look"], **{k: v for k, v in d.items() if k in FIRST})
            emit("all", "look", {"look": G["look"]})
            return self.out(G["look"])
        if p == "/api/looks":
            LOOKS.append({"id": nid(), "name": d["name"], "look": dict(G["look"], **(d.get("look") or {}))})
            return self.out({"ok": True})
        m = re.match(r"/api/looks/(\w+)/use$", p)
        if m:
            G["look"] = next((x["look"] for x in LOOKS if str(x["id"]) == m.group(1)), G["look"])
            emit("all", "look", {"look": G["look"]})
            return self.out(G["look"])
        if p == "/api/hello":
            G["hello"].update({k: v for k, v in d.items() if k in G["hello"]})
            return self.out(G["hello"])
        if p == "/api/learned":
            LEARNED.append({"id": nid(), "text": d.get("text", ""), "kind": d.get("kind", "remember"), "source": "owner", "time": int(time.time())})
            return self.out(LEARNED[-1])
        m = re.match(r"/api/learned/(\d+)$", p)
        if m:
            x = next(y for y in LEARNED if y["id"] == int(m.group(1)))
            LEARNED.remove(x) if M == "DELETE" else x.update(text=d["text"])
            return self.out({"ok": True})
        if p == "/mock/cut":          # 시험용: 흐름을 모두 끊는다
            with L:
                for qs in SUBS.values():
                    for q in qs:
                        q.put((0, "cut", "{}"))
            return self.out({"ok": True})
        self.out({"error": "없습니다"}, 404)

    do_POST = do_PUT = do_PATCH = do_DELETE = change


def seed_long():
    ms = []
    for i in range(500):
        ms.append({"id": nid(), "role": "assistant" if i % 2 else "user", "text": f"{i + 1}번째 글입니다. " + ("**굵은 말**과 `코드`, 그리고 목록\n\n- 하나\n- 둘\n\n```js\nconst a = " + str(i) + ";\n```" if i % 2 else "이것도 봐 주세요."), "think": "", "time": 0, "files": [], "tools": []})
    i = nid()
    CONVS[i] = {"id": i, "title": "긴 대화", "updated": int(time.time()) - 86400 * 3, "busy": False, "messages": ms}


class S(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))      # 꺼질 때 시험 자료를 치운다
    if "--long" in sys.argv:
        seed_long()
    port = int(next((a for a in sys.argv[1:] if a.isdigit()), 8199))
    print(f"http://127.0.0.1:{port}", flush=True)
    S(("127.0.0.1", port), H).serve_forever()
