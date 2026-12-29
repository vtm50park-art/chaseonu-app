# -*- coding: utf-8 -*-
"""작업대의 가짜 서버. 고치기는 진짜 house/bench/desk.py 를 그대로 쓴다(화면과 서버의 약속이 어긋나면 바로 드러나게)."""
import atexit, itertools, json, math, os, shutil, struct, sys, tempfile, threading, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from bench import desk  # noqa: E402

N = itertools.count(1)
MOTION = [("title-rise", "제목 떠오르기", 3.0), ("lower-third", "아래 이름표", 4.0), ("count-up", "숫자 오르기", 3.0), ("quote", "한 줄 말", 4.0), ("list-in", "줄줄이 나오기", 5.0), ("logo-end", "끝맺음", 3.0)]


def wav(sec, hz, beat=0):
    r = 8000
    s = b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * hz * i / r) * (math.exp(-((i / r) % beat) * 9) if beat else .5))) for i in range(int(sec * r)))
    return b"RIFF" + struct.pack("<I", 36 + len(s)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, r, r * 2, 2, 16) + b"data" + struct.pack("<I", len(s)) + s


class Bench:
    def __init__(self, emit, files, png):
        self.emit, self.files, self.dir, self.jobs = emit, files, tempfile.mkdtemp(prefix="bench_"), []
        atexit.register(shutil.rmtree, self.dir, True)
        self.sec, self.bin = {}, []
        self.desk = desk.Desk(os.path.join(self.dir, "desk"), lambda p: {"video": p.endswith(("webm", "png")), "audio": p.endswith(("webm", "wav")), "sec": self.sec.get(p, 0)})
        clip = files["clip.webm"][1]
        for n, t in (("새벽 항구.webm", "local"), ("돌아서는 사람.webm", "kling"), ("비 온 뒤 골목.webm", "topview"), ("먼 불빛.webm", "dropshot")):
            self.put(n, clip, 3.0, {"tool": t, "model": "Wan 2.2" if t == "local" else t, "prompt": n[:-5] + ", 천천히 다가간다", "seed": 8800 + len(self.bin)})
        self.put("항구 사진.png", png("항구", 480, 640), 0, {"tool": "local", "model": "Granite Portrait XL", "prompt": "새벽 항구", "seed": 1})
        self.put("잔잔한 음악.wav", wav(24, 220, .5), 24, {"tool": "elevenlabs", "model": "music", "prompt": "잔잔한 피아노"})
        self.put("첫 줄 말소리.wav", wav(2.5, 330), 2.5, {"tool": "elevenlabs", "model": "speech", "prompt": "오늘도 불은 켜져 있다"})
        i = self.desk.new("항구의 새벽")
        P = [b["path"] for b in self.bin]
        self.desk.do(i, {"ops": [{"op": "add", "path": P[0], "from": self.bin[0]["from"]}, {"op": "add", "path": P[1], "from": self.bin[1]["from"], "trans": "dissolve"}, {"op": "add", "path": P[2], "from": self.bin[2]["from"]}, {"op": "add", "path": P[5], "at": 0, "from": self.bin[5]["from"]}, {"op": "add", "path": P[6], "at": 1, "from": self.bin[6]["from"]}, {"op": "text", "text": "오늘도 불은 켜져 있다", "at": 1, "len": 2.5}]})

    def put(self, name, data, sec, frm):
        p = os.path.join(self.dir, f"{next(N)}_{name}")
        open(p, "wb").write(data)
        self.sec[os.path.realpath(p)] = sec
        k = os.path.basename(p)
        self.files[k] = ({"webm": "video/webm", "png": "image/png", "wav": "audio/wav"}[p.rsplit(".", 1)[1]], data)
        self.bin.append({"id": k, "path": os.path.realpath(p), "name": name, "kind": {"webm": "video", "png": "image", "wav": "audio"}[p.rsplit(".", 1)[1]], "sec": sec, "url": "/media/" + k, "thumb": "/media/" + k if name.endswith("png") else "", "from": frm, "time": time.time()})
        return self.bin[-1]

    def view(self, i):
        d, h = self.desk.get(i), self.desk.head(i)
        for t in d["tracks"]:
            for c in t["clips"]:
                b = next((b for b in self.bin if b["path"] == c.get("path")), None)
                if b:
                    c.update(url=b["url"], sec=b["sec"], thumb=b["thumb"])
                    if c.get("role") == "music":
                        c["beats"] = [round(x * .5, 2) for x in range(int(b["sec"] * 2))]
        return dict(d, undo=h["now"] > 0, redo=h["now"] < h["top"])

    def say(self, i, j=None):
        self.emit("all", "bench", {"bench": i, **({"job": {k: v for k, v in j.items() if k[0] != "_"}} if j else {"changed": True})})

    def run(self, i, j, done, credit=None):
        if credit:
            j.update(state="wait", credit=dict(credit, id=f"sb{j['id']}", state="wait"))
            self.cards[j["credit"]["id"]] = j
            self.say(i, j)
            while j["credit"]["state"] == "wait":
                time.sleep(.05)
            if j["credit"]["state"] == "no":
                j["state"] = "stop"
                return self.say(i, j)
        for k in range(1, 13):
            if j["state"] == "stop":
                return self.say(i, j)
            j.update(state="run", progress=round(k / 12, 2), left=12 - k)
            self.say(i, j)
            time.sleep(.12)
        done(j)
        j["state"] = "done"
        self.say(i, j)
        self.say(i)

    def job(self, i, kind, done, credit=None, **more):
        j = {"id": next(N), "kind": kind, "state": "queue", "progress": 0, **more}
        self.jobs.append(j)
        threading.Thread(target=self.run, args=(i, j, done, credit), daemon=True).start()
        return {"job": dict(j)}

    def handle(self, M, p, q, d):
        s = p.split("/")[3:]
        try:
            if not s:
                return self.desk.list() if M == "GET" else self.view(self.desk.new(d.get("name") or "", d.get("size") or "세로"))
            if s == ["bin"]:
                return {"items": [b for b in reversed(self.bin) if not q.get("q") or q["q"] in b["name"]]}
            if s[0] == "motion":
                if len(s) == 1:
                    return {"scenes": [{"id": a, "name": n, "len": t, "preview": "/media/clip.webm", "fields": [{"key": "text", "label": "글", "type": "text", "value": n}, *([{"key": "sub", "label": "작은 글", "type": "text", "value": "아래에 한 줄"}] if a in ("lower-third", "quote") else []), {"key": "color", "label": "색", "type": "color", "value": "#d3a86c"}, {"key": "font", "label": "글꼴", "type": "choice", "value": "sans", "options": [{"id": "sans", "label": "고딕"}, {"id": "serif", "label": "명조"}]}, {"key": "speed", "label": "빠르기", "type": "number", "value": 1, "min": .5, "max": 2, "step": .1}, {"key": "where", "label": "자리", "type": "choice", "value": "center", "options": [{"id": "top", "label": "위"}, {"id": "center", "label": "가운데"}, {"id": "bottom", "label": "아래"}]}]} for a, n, t in MOTION]}
                return None
            i = s[0]
            if len(s) == 1:
                if M == "DELETE":
                    self.desk.drop(i)
                    return {"ok": True}
                if M == "PATCH":
                    self.desk.do(i, dict(d, op="set"))
                return self.view(i)
            if s[1] == "do":
                for x in d.get("ops") or [d]:
                    b = next((b for b in self.bin if b["path"] == x.get("path")), None)
                    if b:
                        x.setdefault("from", b["from"])
                        x.setdefault("name", b["name"].rsplit(".", 1)[0])
                if d.get("op") == "motion":      # 장면은 겹치기 줄에 얹힌다
                    r = self.desk.do(i, {"op": "add", "path": self.bin[0]["path"], "track": "overlay", "at": d.get("at") or 0, "out": 2.5, "full": True, "name": next(n for a, n, t in MOTION if a == d["scene"]), "from": {"tool": "motion", "scene": d["scene"], "values": d["values"]}})
                else:
                    r = self.desk.do(i, d)
                return dict(self.view(i), clips=r["clips"])
            if s[1] in ("undo", "redo"):
                self.desk.step(i, -1 if s[1] == "undo" else 1)
                return self.view(i)
            if s[1] == "jobs":
                next(j for j in self.jobs if str(j["id"]) == s[2])["state"] = "stop"
                return {"ok": True}
            if s[1] in ("preview", "export"):
                return self.job(i, s[1], lambda j: j.update(url="/media/clip.webm", name="항구의 새벽.mp4", size=48_000_000))
            if s[1] == "remake":
                out = [c for t in self.desk.get(i)["tracks"] for c in t["clips"] if c["id"] in d["clips"]]
                tool = d.get("tool") or "local"

                def done(j):
                    for c in out:
                        b = self.put(c["name"].rsplit(".", 1)[0] + " 새것.webm", self.files["clip.webm"][1], 3.0, {"tool": tool, "model": tool, "prompt": d.get("prompt") or "", "seed": 1})
                        self.desk.do(i, {"op": "replace", "clip": c["id"], "path": b["path"], "from": b["from"], "name": b["name"][:-5]})
                ko = {"kling": "클링", "topview": "탑뷰", "dropshot": "드롭샷"}
                return self.job(i, "remake", done, {"what": f"{len(out)}컷 다시 만들기", "lines": [{"service": ko[tool], "what": "영상", "count": len(out), "estimate": 60 * len(out)}], "estimate": 60 * len(out)} if tool in ko else None, clips=d["clips"])
        except desk.Say as e:
            return {"ok": False, "error": str(e)}
        return None

    cards = {}

    def answer(self, k, ok):
        self.cards[k]["credit"]["state"] = "ok" if ok else "no"
