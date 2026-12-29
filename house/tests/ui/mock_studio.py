# -*- coding: utf-8 -*-
"""사진관의 가짜 엔진. mock.py 가 부른다. 장면에 적은 말로 까닭 여덟을 불러낸다(예: 「메모리」, 「노드」, 「보호」)."""
import copy, datetime, itertools, threading, time

SHOT = lambda *a: dict(zip(("framing", "facing", "angle", "lens", "light", "ratio"), a))
ROWS = [("premium-realism", "PREMIUM REALISM", "고급 초실사 인물", SHOT("half", "45", "eye", "85", "natural", "4:5")), ("luxury-editorial", "LUXURY FASHION EDITORIAL", "패션 매거진 화보", SHOT("full", "front", "low", "50", "studio", "4:5")),
        ("runway", "HIGH-END RUNWAY", "전신 런웨이", SHOT("full", "front", "eye", "135", "studio", "9:16")), ("iphone-snap", "IPHONE NATURAL SNAP", "일상의 한 컷", SHOT("knee", "45", "eye", "24", "natural", "9:16")),
        ("cinematic-commercial", "CINEMATIC COMMERCIAL", "영화 같은 광고", SHOT("half", "side", "eye", "35", "cinema", "16:9")), ("k-beauty", "K-BEAUTY PORTRAIT", "뷰티 광고", SHOT("close", "front", "eye", "85", "studio", "1:1")),
        ("pro-studio", "PROFESSIONAL STUDIO", "스튜디오 인물", SHOT("half", "front", "eye", "85", "studio", "4:5")), ("street-fashion", "STREET FASHION", "거리의 자연광", SHOT("full", "45", "low", "35", "natural", "4:5")),
        ("fabric-detail", "FABRIC & PRODUCT DETAIL", "소재와 제품", SHOT("detail", "side", "high", "135", "studio", "1:1")), ("documentary", "DOCUMENTARY REALISM", "현장의 순간", SHOT("knee", "back", "eye", "35", "back", "16:9"))]
PRE = [{"id": i, "name": n, "say": l, "for": "image", "builtin": True, "thumb": "", "family": "SDXL", "quality": "standard", "shot": s, "loras": [{"id": "m7", "model": .6, "clip": .6, "words": ["film grain"]}] if k in (0, 9) else [], "fix": {"face": .35, "hands": .4}, "versions": [], "needs": [{"label": "4x 확대 모델", "q": "Clear 4x"}] if k == 8 else []} for k, (i, n, l, s) in enumerate(ROWS)]
VROWS = [("v01-runway-walk", "RUNWAY WALK", "런웨이 워킹", "9:16", [("runway", "follow", 5)]), ("v02-commercial", "PREMIUM COMMERCIAL", "프리미엄 광고 필름", "16:9", [("act", "in", 4), ("pose", "orbit", 4), ("fabric", "slider", 4)]), ("v03-cinematic", "CINEMATIC SCENE", "영화 같은 장면", "16:9", [("act", "slider", 6), ("subtle", "in", 5)]), ("v04-face", "PORTRAIT CLOSE-UP", "인물 클로즈업", "4:5", [("beauty", "still", 4)]), ("v05-product", "PRODUCT FILM", "제품·원단 필름", "1:1", [("fabric", "orbit", 5)]), ("v06-street", "STREET WALK", "스트리트 패션", "9:16", [("street", "hand", 5), ("turn", "follow", 4)]), ("v07-music-video", "MUSIC VIDEO", "뮤직비디오", "16:9", [("sing", "orbit", 5), ("dance", "hand", 4), ("sing", "in", 5), ("act", "out", 4)])]
PRE += [{"id": i, "name": n, "say": l, "for": "video", "builtin": True, "thumb": "", "family": "Wan", "quality": "standard", "shot": {"ratio": rt}, "loras": [], "versions": [], "needs": [], "cuts": [{"motion": m, "camera": c, "seconds": s} for m, c, s in cs]} for i, n, l, rt, cs in VROWS]
LORAS = [{"id": "m7", "name": "Film Grain 35", "group": "촬영 결", "two": True, "model": .6, "clip": .6, "words": ["film grain", "35mm"], "fits": True}, {"id": "m6", "name": "한지 결", "group": "피부·소재", "two": False, "model": .8, "words": ["hanji texture"], "fits": True}, {"id": "m8", "name": "Slow Shutter", "group": "움직임", "two": False, "model": .5, "words": [], "fits": False, "note": "바탕이 Flux 라서 지금 모델에는 약하게 걸립니다"}]
MODELS = [{"id": "image_real", "slot": "image_real", "label": "실사", "name": "Granite Portrait XL", "family": "SDXL", "on": True}, {"id": "image_art", "slot": "image_art", "label": "그림체", "name": "먹빛 산수", "family": "Illustrious", "on": False}]
STAGES = {"fast": ["모델 올리기", "밑그림"], "standard": ["모델 올리기", "밑그림", "얼굴·손", "색과 결"], "master": ["모델 올리기", "밑그림", "크게 그리기", "얼굴·손", "확대", "색과 결"]}
WHY = {"맞음": "이 LoRA 는 SDXL 용이라 지금 모델과 짝이 다릅니다", "파일": "VAE 파일이 하나 더 있어야 합니다", "노드": "얼굴 보정 부품이 하나 더 있어야 합니다", "엔진": "그림 엔진과 끊겼습니다", "메모리": "그래픽 메모리가 3 GB 모자라 멈췄습니다", "작업 틀": "작업 틀의 7번째 칸에서 멈췄습니다", "보호": "", "알 수 없는": "찍다가 멈췄습니다"}
CARDS, JOBS, OUT, N, L = {}, [], [], itertools.count(1), threading.Lock()
day = lambda k=0: (datetime.date.today() - datetime.timedelta(days=k)).isoformat()


def wh(shot):
    if shot.get("ratio") == "custom":
        return int(shot.get("w") or 1024), int(shot.get("h") or 1024)
    a, b = map(int, shot.get("ratio", "4:5").split(":"))
    k = (1024 * 1280 / (a * b)) ** .5
    return int(a * k // 64 * 64), int(b * k // 64 * 64)


class Studio:
    def __init__(self, emit, files, art):
        self.emit, self.files, self.art = emit, files, art
        for k in range(5):
            self.result(f"옛 사진 {k}", 832, 1024, day(1 if k < 3 else 4), PRE[k])

    def result(self, name, w, h, d, p, job=0, before=False, kind="image", settings=None, compare=False):
        i = next(N)
        u = f"shot{i}.svg"
        self.files[u] = ("image/svg+xml", self.art(name + str(p["id"]) + str(0 if compare else i), w, h))
        r = {"id": f"r{i}", "job": job, "name": f"{d}_{i}.png", "url": "/media/" + ("clip.webm" if kind == "video" else u), "kind": kind, "w": 720 if kind == "video" else w, "h": 480 if kind == "video" else h, "seed": 88000 + i, "preset": p["id"], "day": d, "settings": settings or {"preset": p["id"], "shot": p["shot"], "quality": p["quality"], "loras": p["loras"]}, "compare": compare}
        if before:
            self.files["b" + u] = ("image/svg+xml", self.files[u][1].replace(b"<rect", b'<filter id="z"><feColorMatrix type="saturate" values=".15"/></filter><g filter="url(#z)"><rect', 1).replace(b"</svg>", b"</g></svg>"))
            r["before"] = "/media/b" + u
        OUT.insert(0, r)
        return r

    def say(self, j):
        self.emit("all", "studio", {k: v for k, v in j.items() if k[0] != "_"})

    def run(self, j, d, extra):
        t0 = time.time()
        if self.paid(d):       # 크레딧이 드는 컷이 있으면 한 장으로 여쭙는다
            ls = self.paid(d)
            j["credit"] = {"id": f"s{j['id']}", "what": f"영상 {sum(x['count'] for x in ls)}컷", "lines": ls, "estimate": sum(x["estimate"] for x in ls), "state": "wait"}
            CARDS[j["credit"]["id"]] = j
            self.say(j)
            while j["credit"]["state"] == "wait":
                time.sleep(.05)
            t0 = time.time()
            if j["credit"]["state"] == "no":
                j["state"] = "stop"
                return self.say(j)
        p = next((x for x in PRE if x["id"] == d.get("preset")), PRE[0])
        while any(x["state"] == "run" for x in JOBS if x is not j):
            time.sleep(.1)
            if j["state"] == "stop":
                return self.say(j)
        for k, s in enumerate(j["stages"]):
            n = 14 if k == 1 else 4
            for i in range(1, n + 1):
                if j["state"] == "stop":
                    return self.say(j)
                j.update(state="run", stage=s, step=i, steps=n, elapsed=round(time.time() - t0, 1))
                self.say(j)
                time.sleep(.09)
            bad = next((w for w in WHY if w in (d.get("prompt") or "")), None)
            if bad and k == 1:
                j.update(state="fail", why={"kind": bad if bad != "알 수 없는" else "그 밖", "text": WHY[bad], "fix": ""})
                return self.say(j)
        w, h = wh(d.get("shot") or p["shot"])
        r = self.result(d.get("prompt") or p["name"], w, h, day(), p, j["id"], True, extra.get("kind", "image"), {k: v for k, v in d.items() if k != "prompt"}, extra.get("compare", False))
        p["thumb"] = p["thumb"] or (r["url"] if r["kind"] == "image" else "")
        j.update(state="done", result=r)
        self.say(j)

    def start(self, d, stages=None, **extra):
        j = {"id": next(N), "state": "queue", "stage": "", "step": 0, "steps": 0, "elapsed": 0, "stages": stages or STAGES[d.get("quality") or "standard"], "why": None}
        JOBS.append(j)
        threading.Thread(target=self.run, args=(j, d, extra), daemon=True).start()
        return {"job": dict(j)}

    def answer(self, i, ok):
        CARDS[i]["credit"]["state"] = "ok" if ok else "no"

    def paid(self, d):
        o = {}
        for c in d.get("cuts") or []:
            if c.get("tool") not in (None, "", "local"):
                o.setdefault(c["tool"], []).append(c)
        return [{"service": {"kling": "클링", "topview": "탑뷰"}[k], "what": "영상", "count": len(v), "estimate": int(sum(float(c["seconds"]) for c in v) * 12)} for k, v in o.items()]

    def plan(self, d):
        q, (w, h) = d.get("quality") or "standard", wh(d.get("shot") or PRE[0]["shot"])
        return {"width": w, "height": h, "steps": {"fast": 8, "standard": 28, "master": 40}[q], "stages": STAGES[q], "memory_gb": {"fast": 9.4, "standard": 14.2, "master": 27.5}[q] + .3 * len(d.get("loras") or []), "memory_total_gb": 64, "seconds": {"fast": 9, "standard": 38, "master": 154}[q], "notes": [], "credits": self.paid(d)}

    def handle(self, M, p, q, d):
        s = p.split("/")[3:]
        if s == ["options"]:
            return {"models": MODELS, "model": next(m for m in MODELS if m["on"]), "loras": LORAS, "memory_gb": 64, "tool": [{"id": "local", "label": "이 PC"}, {"id": "kling", "label": "클링"}, {"id": "topview", "label": "탑뷰"}], "longest": 12}
        if s == ["plan"]:
            for m in MODELS if d.get("model") else []:
                m["on"] = m["id"] == d["model"]
            return self.plan(d)
        if s == ["make"]:
            return self.start(d)
        if s == ["jobs"]:
            return [j for j in JOBS if j["state"] in ("run", "queue")]
        if s[0] == "jobs":
            next(j for j in JOBS if str(j["id"]) == s[1])["state"] = "stop"
            return {"ok": True}
        if s == ["results"]:
            ds = sorted({r["day"] for r in OUT}, reverse=True)
            k = q.get("day") or (ds and ds[0])
            LIST = [r for r in OUT if (r["kind"] == "video") == (q.get("for") == "video")]
            ds = sorted({r["day"] for r in LIST}, reverse=True)
            k = q.get("day") or (ds and ds[0]) or ""
            return {"day": k, "days": [{"day": x, "n": sum(r["day"] == x for r in LIST)} for x in ds], "items": [r for r in LIST if r["day"] == k]}
        if s == ["compare"]:
            r = next(r for r in OUT if d["job"] in (r["job"], r["id"]))
            return self.start({**r["settings"], **d.get("change", {}), "preset": r["preset"]}, compare=True)
        if s == ["video"]:
            return self.start(d, ["모델 올리기", "움직임", "이어 붙이기"], kind="video")
        if s == ["open"]:
            return {"ok": True}
        if s == ["save"]:
            r = next(r for r in OUT if d["job"] in (r["job"], r["id"]))
            return self.add({**r["settings"], "name": d["name"], "thumb": r["url"]})
        if s == ["presets"] and M == "GET":
            return PRE
        if s == ["presets"] or s == ["presets", "import"]:
            return self.add(d)
        x = next((x for x in PRE if x["id"] == s[1]), None)
        if not x:
            return None
        if s[2:] == ["export"]:
            return {k: v for k, v in x.items() if k not in ("versions", "builtin")}
        if s[2:] == ["restore"]:
            v = next(v for v in x["versions"] if v["version"] == d["version"])
            x.update(copy.deepcopy(v["_was"]))
        elif M == "DELETE":
            PRE.remove(x)
        else:
            x["versions"].append({"version": len(x["versions"]) + 1, "time": time.time(), "_was": copy.deepcopy({k: x[k] for k in ("name", "shot", "quality", "loras")})})
            x.update(d)
        return x

    def add(self, d):
        f = next((x for x in PRE if x["id"] == (d.get("from") or d.get("preset"))), PRE[0])
        x = {**copy.deepcopy(f), **{k: v for k, v in d.items() if k in ("name", "say", "shot", "quality", "loras", "fix", "thumb", "cuts")}, "id": f"mine{next(N)}", "builtin": False, "versions": [], "from": f["id"]}
        x["name"] = d.get("name") or f["name"] + " 둘째"
        x["say"] = "내 프리셋"
        PRE.insert(0, x)
        return x
