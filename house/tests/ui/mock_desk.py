# -*- coding: utf-8 -*-
"""보관함 · 긴 글 · 보기의 가짜 두뇌. 저장과 길은 진짜 house/desk 를 그대로 쓰고, 두뇌만 지어낸 글을 돌려준다(약속이 어긋나면 바로 드러나게)."""
import atexit, itertools, json, os, re, shutil, sys, tempfile, threading, time, zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from desk import Desk  # noqa: E402

PROSE = ["등대의 불이 한 바퀴를 돌아 물 위에 길을 냈다.", "서림은 젖은 난간을 짚고 그 길이 끊기는 자리를 오래 보았다.", "배는 아직 오지 않았다.", "\n\n“오늘은 늦네.”\n\n도윤이 난로에서 주전자를 내리며 말했다.", "컵 두 개가 탁자 위에서 김을 올렸다.",
         "서림은 대답 대신 창을 조금 열었다. 바람이 들어와 지도 한쪽이 들렸다.", "\n\n종이에는 붉은 연필로 그은 선이 하나 있었다. 십 년 전에 멈춘 뱃길이었다.", "멀리서 기적이 한 번 울었다. 둘은 같은 쪽을 보았다."]


class Mind:
    ctx, off = 32768, False
    busy = staticmethod(lambda: False)
    rested = staticmethod(lambda: None)
    eyes = staticmethod(lambda: "")
    vec = staticmethod(lambda *a, **k: None)
    see = staticmethod(lambda *a, **k: "")

    def say(self, messages, stop, on=None, n=1200, whole=True, back=False, model="", hot=None):
        ask = messages[-1]["content"]
        if back:
            return {"text": "{}", "why": "stop"}
        if "outline" in ask:
            t = {"outline": "십 년 전에 끊긴 뱃길을 따라 서림이 항구로 돌아온다. 등대지기 도윤은 그 배가 왜 멈췄는지 안다.", "chapters": [{"title": t, "plan": p} for t, p in (("돌아온 사람", "서림이 마지막 배로 내린다."), ("붉은 선", "지도에 그어진 선을 본다."), ("기적 소리", "오지 않을 배가 들어온다."), ("불을 끄는 밤", "등대의 불을 끄기로 한다."))]}
        elif "\"people\"" in ask:
            t = {"people": [{"name": "서림", "age": "서른넷", "about": "떠났다가 돌아온 항해사. 말을 아낀다", "talk": "짧게 끊는다"}, {"name": "도윤", "age": "마흔하나", "about": "등대지기. 비밀을 안다", "talk": "느리고 다정하다"}], "world": "겨울 항구, 등대와 난로가 있는 방", "rules": "불은 해가 진 뒤에만 켠다"}
        elif "어긋나는" in ask:
            t = [{"where": "컵 두 개가 탁자 위에서", "why": "앞 장에서 컵은 하나뿐이었습니다", "how": "「컵 하나」로 고치면 맞습니다"}] if "컵 두 개" in ask else []
        elif "컷" in messages[0]["content"]:
            t = [{"sec": 4, "shot": "넓은 풍경", "camera": "멈춤", "light": "새벽", "color": "푸른빛", "what": "등대 불이 물 위를 돈다", "say": "", "prompt": "겨울 새벽의 등대, 물 위의 불빛"}, {"sec": 5, "shot": "상반신", "camera": "다가감", "light": "난로", "color": "주황", "what": "서림이 창밖을 본다", "say": "오늘은 늦네", "prompt": "창가에 선 항해사, 난로 불빛"}]
        elif "[고칠 곳]" in ask:
            t = "서림은 난간을 놓지 않았다. 길은 물 가운데서 끊겨 있었다."
        elif on is None:
            t = "서림이 돌아와 도윤을 만난다. 오지 않던 배의 기적이 울린다."
        else:
            t = " ".join(PROSE) + " <끝>"
        t, out = t if isinstance(t, str) else json.dumps(t, ensure_ascii=False), ""
        for x in re.findall(r"[\s\S]{1,4}", t) if on else [t]:
            if stop.is_set():
                return {"text": out, "why": "halt"}
            out += x
            if on:
                on(x)
                time.sleep(.02)
            else:
                time.sleep(.35)
        return {"text": out, "why": "stop"}


class Files:
    def __init__(self, files):
        self.files, self.at = files, {}

    def add(self, path, name=""):
        k = "%08x" % zlib.crc32(path.encode()) + os.path.splitext(path)[1]
        self.at[k] = {"id": k, "path": path, "name": name or os.path.basename(path), "kind": "image"}
        kind = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".webm": "video/webm", ".wav": "audio/wav", ".txt": "text/plain; charset=utf-8"}.get(os.path.splitext(path)[1], "application/octet-stream")
        self.files[k] = (kind, open(path, "rb").read())
        return {"id": k, "url": "/media/" + k, "name": self.at[k]["name"], "path": path}

    def get(self, i):
        return self.at.get(i)


class Room:
    def __init__(self, emit, files, static):
        self.emit, self.dir, self.n, self.looks, self.human = emit, tempfile.mkdtemp(prefix="house_desk_"), itertools.count(1), {}, {}
        atexit.register(shutil.rmtree, self.dir, True)
        self.d = Desk(os.path.join(self.dir, "data"), os.path.join(self.dir, "keep"), Mind(), Files(files), lambda k, v: emit("all", k, v), lambda *a, **k: None, skip=[], idle=9999)
        self.d.archive.name_one = lambda: False
        ph = os.path.join(static, "photos")
        src = sorted(n for n in os.listdir(ph) if n.endswith("_640." + n.split(".")[-2] + ".webp") and not n.startswith("face")) if os.path.isdir(ph) else []
        now, titles = int(time.time()), ["비 온 뒤의 온실", "밤 바닷길", "로비 저녁빛", "빈 화랑의 아침", "극장 막 앞", "제도실의 등", "진열장", "나무 문 창고", "촬영 전 스튜디오", "편집실 책상"]
        for i, n in enumerate(src[:16]):
            p = os.path.join(self.dir, f"s{i}.webp")
            open(p, "wb").write(open(os.path.join(ph, n), "rb").read() + b"\0" * i)
            self.d.archive.add(p, title=titles[i % len(titles)], tool=["studio", "topview", "kling"][i % 3], model="Granite Portrait XL", prompt=f"{titles[i % len(titles)]}, 낮은 시선, 고요한 빛", origin="got" if i % 7 == 6 else "made", tags=["빛", "공간", titles[i % len(titles)].split()[0]], at=now - [0, 0, 0, 0, 0, 1, 1, 1, 3, 3, 3, 3, 9, 9, 9, 30][i] * 86400 - i * 60, work="항구의 새벽" if i < 5 else "")
        for name, b, t in (("항구.webm", files["clip.webm"][1], "로비를 걷는 영상"), ("메모.txt", "새벽 네 시, 안개. 배가 들어오기 전에 찍는다.".encode(), "촬영 메모")):
            p = os.path.join(self.dir, name)
            open(p, "wb").write(b)
            self.d.archive.add(p, title=t, tool="kling" if "webm" in name else "", prompt="", at=now - 40)
        b = self.d.books.make({"title": "겨울 뱃길", "kind": "novel", "words": 3000, "chapters": [{"title": "돌아온 사람", "plan": "서림이 마지막 배로 내린다."}, {"title": "붉은 선", "plan": "지도에 그어진 선을 본다."}, {"title": "기적 소리", "plan": ""}]})
        self.d.books.put(b["id"], b["chapters"][0]["id"], {"text": " ".join(PROSE[:5]).replace(" \n", "\n") + "\n\n" + PROSE[1]})

    def handle(self, how, path, q, b):
        p = path[5:].strip("/").split("/")
        if p[0] == "human":
            return self.touch(how, p, b)
        if p[0] == "see":
            if p[1:] == ["jobs"]:
                return list(self.looks.values())
            if p[1:] == ["page"]:
                n = int(q.get("n") or 1)
                return {"n": n, "total": 48, "text": f"{n}쪽\n\n계약 기간은 시작한 날부터 열두 달이다. 끝나기 한 달 전에 어느 쪽도 말이 없으면 같은 조건으로 이어진다.", "pic": ""}
            j = self.looks.get(int(p[1]))
            if j and how == "POST":
                j["state"] = "stop" if p[2] == "stop" else j["state"]
                return {"ok": True}
            return j
        try:
            return self.d.routes(how, p, q, lambda: b)
        except Exception as e:  # noqa
            if type(e).__name__ != "Say":
                raise
            return {"ok": False, "error": str(e)}

    # ---------------------------------------------------------------- 대화 속 보기
    def watch(self, title, kind, total, unit, stop):
        i = next(self.n)
        j = self.looks[i] = {"id": i, "state": "run", "kind": kind, "title": title, "ask": "", "note": "여는 중", "at": None, "text": "", "cuts": [], "says": [], "need": None, "error": ""}
        for k in range(1, 7):
            if stop.wait(.35) or j["state"] == "stop":
                j["state"] = "stop"
                break
            j.update(note="장면을 보는 중" if unit == "초" else "읽는 중", at={"n": total * k // 6, "total": total, "unit": unit})
            self.emit("all", "look", {"job": j})
        if j["state"] == "run":
            j["cuts"] = [{"n": n + 1, "start": a, "end": a + 1, "sec": 1, "say": "오늘도 불은 켜져 있다" if n == 1 else "", "pic": "/media/harbor.png" if n % 2 else "/media/alley.png", "shot": "넓은 풍경", "camera": "다가감", "light": "새벽빛", "color": "푸른빛", "what": "물 위로 불빛이 지나간다", "words": ""} for n, a in enumerate((0, 1, 2))] if unit == "초" else []
            j.update(state="done", note="다 봤습니다", text="본 것")
        self.emit("all", "look", {"job": j})
        return i

    def ask_human(self, cid, stop):
        i = next(self.n)
        h = self.human[i] = {"id": i, "conv": cid, "say": "여기 한 번만 눌러 주세요", "title": "예약 확인", "w": 360, "h": 240, "shot": f"/api/human/{i}/shot", "done": False}
        ev = h_ev = threading.Event()
        self.human[i] = dict(h, _ev=h_ev, _got=[])
        for r in ("all", cid):
            self.emit(r, "human", {"human": h})
        while not ev.wait(.1) and not stop.is_set():
            pass
        self.human.pop(i, None)
        for r in ("all", cid):
            self.emit(r, "human", {"human": {"id": i, "done": True}})

    def touch(self, how, p, b):
        pub = lambda h: {k: v for k, v in h.items() if k[0] != "_"}      # noqa: E731
        if len(p) == 1:
            return [pub(h) for h in self.human.values()]
        h = self.human.get(int(p[1]))
        if not h:
            return {"ok": False}
        h["_got"].append(b)
        self.last = h["_got"]
        if b.get("skip") or b.get("x") is not None and .05 < b["x"] < .35 and .3 < b["y"] < .7:
            h["_ev"].set()
        return {"ok": True}

