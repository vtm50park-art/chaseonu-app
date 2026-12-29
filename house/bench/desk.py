# -*- coding: utf-8 -*-
"""작업 파일: JSON 한 장과 되돌리기 기록. 화면과 두뇌가 같은 do(op) 를 쓴다.

{id, name, size:[w,h], fps, loud, grain, duck, match, tracks:[{kind:"video"|"overlay"|"audio"|"text", clips:[…]}]}
- video: 틈 없이 이어진다. 놓인 차례가 곧 시간. clip = {id, path, name, kind, in, out, speed, trans:{kind,sec}, fit, vol, mute, fade_in, fade_out, look:{…}, match, from:{…}}
- overlay · audio · text: 놓인 때(at, 초)를 스스로 가진다. 나누기 · 옮기기 · 자르기는 모두 같은 칸을 고친다. 원본 파일은 건드리지 않는다.
기록은 걸음마다 파일 하나(h/<번호>.json)라 되돌리기에 끝이 없고, 껐다 켜도 이어진다.
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import shutil
import threading
import time

import kids
from sites import Say

from . import ff as F
from . import text as T

KINDS = ("video", "overlay", "audio", "text")
SIZES = {"세로": (1440, 2560), "가로": (2560, 1440), "정사각": (1440, 1440), "4:5": (1440, 1800)}
TRANS = {"cut": "", "dissolve": "fade", "fade": "fadeblack", "slide": "slideleft", "slide_right": "slideright", "slide_up": "slideup", "slide_down": "slidedown"}
TRANS_KO = {"컷": "cut", "디졸브": "dissolve", "페이드": "fade", "밀기": "slide"}
LOOK = {"bright": (-0.4, 0.4), "contrast": (0.5, 1.6), "sat": (0.0, 2.0), "warm": (-1.0, 1.0)}
SAY_CLIP = "그 컷이 작업대에 없습니다. 번호나 이름을 다시 고르면 됩니다"


def guard(*texts, window=0):
    """컷 표 · 프롬프트 · 자막 · 파일 이름 · 바깥으로 가는 글에 같은 줄."""
    t = "\n".join(str(x) for x in texts if x)
    if kids.sexual_minor(t, window) or kids.model_text(t):
        raise Say(kids.SAY)


def num(v, lo, hi, first=None) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        if first is None:
            raise Say("숫자로 적으면 됩니다") from None
        return first


def size_of(v, now=(1440, 2560)) -> list:
    if isinstance(v, str) and v in SIZES:
        return list(SIZES[v])
    m = re.fullmatch(r"\s*(\d{2,5})\s*[x:×*]\s*(\d{2,5})\s*", str(v)) if isinstance(v, str) else None
    w, h = (int(m.group(1)), int(m.group(2))) if m else (v[0], v[1]) if isinstance(v, (list, tuple)) and len(v) == 2 else now
    if w < 100:      # 비율로 적은 것
        w, h = (1440, 1440 * h / w) if w <= h else (1440 * w / h, 1440)
    return [int(num(x, 64, 4096)) // 2 * 2 for x in (w, h)]


# ---------------------------------------------------------------- 시간 셈
def length(c) -> float:
    return max(0.0, (c["out"] - c["in"]) / (c.get("speed") or 1.0)) if "out" in c else float(c.get("len") or 0)


def lay(doc) -> list:
    """영상 줄의 자리: [{clip, start, n, over}] 모두 장(frame) 수. over = 앞 컷과 겹치는 장 수(전환)."""
    fps, at, out = doc["fps"], 0, []
    for c in track(doc, "video"):
        n = max(1, round(length(c) * fps))
        t = c.get("trans") or {}
        over = min(round(float(t.get("sec") or 0) * fps), n // 2, out[-1]["n"] // 2) if out and TRANS.get(t.get("kind")) else 0
        at -= over
        out.append({"clip": c, "start": at, "n": n, "over": over})
        at += n
    return out


def track(doc, kind) -> list:
    return next(t["clips"] for t in doc["tracks"] if t["kind"] == kind)


def total(doc) -> float:
    ls = lay(doc)
    v = (ls[-1]["start"] + ls[-1]["n"]) / doc["fps"] if ls else 0.0
    rest = [c["at"] + length(c) for k in ("overlay", "text", "audio") for c in track(doc, k) if not (k == "audio" and c.get("role") == "music")]
    return v or max(rest + [c["at"] + length(c) for c in track(doc, "audio")] + [0.0])


def new_id() -> str:
    return "c" + secrets.token_hex(4)


class Desk:
    def __init__(self, folder, probe):
        self.dir, self.probe, self.lock = folder, probe, threading.RLock()
        os.makedirs(folder, exist_ok=True)

    # ---------------------------------------------------------------- 기록
    def _p(self, i, *more) -> str:
        if not re.fullmatch(r"b[0-9a-f]{8}", str(i)):
            raise Say("그 작업이 없습니다. 목록에서 다시 고르면 됩니다")
        return os.path.join(self.dir, i, *more)

    @staticmethod
    def _read(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _write(p, o):
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(o, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)

    def head(self, i) -> dict:
        try:
            return self._read(self._p(i, "head.json"))
        except OSError:
            raise Say("그 작업이 없습니다. 목록에서 다시 고르면 됩니다") from None

    def get(self, i) -> dict:
        with self.lock:
            return self._read(self._p(i, "h", f"{self.head(i)['now']}.json"))

    def _keep(self, i, doc, what):
        h = self.head(i)
        n = h["now"] + 1
        self._write(self._p(i, "h", f"{n}.json"), doc)
        for k in range(n + 1, h["top"] + 1):      # 되돌린 뒤 새로 고치면 앞으로 갈 길은 새 길이 된다
            F._drop(self._p(i, "h", f"{k}.json"))
        self._write(self._p(i, "head.json"), dict(h, now=n, top=n, name=doc["name"], what=what, updated=time.time()))

    def step(self, i, by) -> bool:
        with self.lock:
            h = self.head(i)
            n = h["now"] + by
            if not 0 <= n <= h["top"]:
                return False
            self._write(self._p(i, "head.json"), dict(h, now=n, updated=time.time(), name=self._read(self._p(i, "h", f"{n}.json"))["name"]))
            return True

    def list(self) -> list:
        out = []
        for n in os.listdir(self.dir):
            if re.fullmatch(r"b[0-9a-f]{8}", n) and os.path.isfile(os.path.join(self.dir, n, "head.json")):
                h, d = self.head(n), self.get(n)
                out.append({"id": n, "name": h["name"], "updated": h["updated"], "size": d["size"], "sec": round(total(d), 2), "clips": len(track(d, "video"))})
        return sorted(out, key=lambda x: -x["updated"])

    def new(self, name="", size="세로", fps=30, keep=None) -> str:
        guard(name)
        i = "b" + secrets.token_hex(4)
        doc = {"id": i, "name": T.clean(name)[:80] or time.strftime("작업 %m월 %d일 %H:%M"), "size": size_of(size), "fps": int(num(fps, 10, 60, 30)), "loud": -14, "grain": 0.0, "duck": 10, "tracks": [{"kind": k, "clips": []} for k in KINDS], **(keep or {})}
        with self.lock:
            os.makedirs(self._p(i, "h"))
            self._write(self._p(i, "h", "0.json"), doc)
            self._write(self._p(i, "head.json"), {"now": 0, "top": 0, "name": doc["name"], "updated": time.time(), "what": "새 작업"})
        return i

    def drop(self, i):
        """목록에서 내린다. 폴더 이름 앞에 _ 를 붙여 두므로 되살릴 수 있다."""
        with self.lock:
            self.head(i)
            q = os.path.join(self.dir, "_" + i)
            shutil.rmtree(q, ignore_errors=True)
            os.replace(self._p(i), q)

    # ---------------------------------------------------------------- 하기
    def do(self, i, a) -> dict:
        """{op, …} 하나, 또는 {ops:[…]} 여러 개를 한 걸음으로."""
        with self.lock:
            doc = copy.deepcopy(self.get(i))
            ops = a.get("ops") if isinstance(a.get("ops"), list) else [a]
            before, ids = json.dumps(doc, sort_keys=True), []
            for x in ops:
                fn = getattr(self, "o_" + str(x.get("op") or ""), None) if isinstance(x, dict) else None
                if not fn:
                    raise Say("고를 수 있는 일: " + " ".join(OPS))
                got = fn(doc, x)
                ids += got if isinstance(got, list) else [got] if got else []
            if json.dumps(doc, sort_keys=True) != before:
                self._keep(i, doc, str(a.get("op") or "여러 가지"))
            return {"doc": doc, "clips": ids}

    # 찾기: id, 「2」 · 「2번」(영상 줄의 차례), last
    def find(self, doc, who, kinds=KINDS) -> tuple:
        w = str(who if who is not None else "").strip()
        m = re.fullmatch(r"#?(\d+)\s*(?:번|번째)?(?:\s*컷)?", w)
        kinds = kinds if isinstance(kinds, (list, tuple)) else (kinds,)
        for k in kinds:
            cs = track(doc, k)
            for n, c in enumerate(cs):
                if c["id"] == w:
                    return k, cs, n, c
        cs = track(doc, kinds[0])
        n = int(m.group(1)) - 1 if m else len(cs) - 1 if w in ("last", "마지막", "끝") else -1
        if 0 <= n < len(cs):
            return kinds[0], cs, n, cs[n]
        raise Say(SAY_CLIP)

    def make(self, a) -> dict:
        p = os.path.realpath(str(a.get("path") or ""))
        guard(a.get("name"), os.path.basename(p))
        i = self.probe(p)
        kind = "image" if F.kind_of(p) == "image" else "video" if i["video"] else "audio"
        sec = i["sec"] or 4.0
        x = num(a.get("in", 0), 0, max(0, sec - 0.04), 0) if kind != "image" else 0.0
        z = num(a.get("out"), x + 0.04, sec if kind != "image" else 600, sec if kind != "image" else num(a.get("len"), 0.1, 600, 4.0))
        return {"id": new_id(), "path": p, "name": str(a.get("name") or os.path.basename(p))[:120], "kind": kind, "in": round(x, 3), "out": round(z, 3), "speed": 1.0, "sound": i["audio"], "vol": 0.0, **({"from": a["from"]} if isinstance(a.get("from"), dict) else {})}

    def o_add(self, doc, a):
        """path 를 놓는다. track 을 안 적으면 영상 · 그림은 영상 줄, 소리는 소리 줄. index(1부터) 또는 at(초)."""
        c = self.make(a)
        k = a.get("track") if a.get("track") in KINDS[:3] else "audio" if c["kind"] == "audio" else "video"
        if (k == "audio") != (c["kind"] == "audio") and not (k == "audio" and c["sound"]):
            raise Say("그림과 영상은 영상 줄이나 겹치기 줄에, 소리는 소리 줄에 놓으면 됩니다")
        cs = track(doc, k)
        if k == "video":
            n = a.get("index")
            cs.insert(int(num(n, 1, len(cs) + 1)) - 1 if n else len(cs), c)
            if a.get("trans"):
                self.o_trans(doc, dict(a["trans"] if isinstance(a["trans"], dict) else {"kind": a["trans"]}, clip=c["id"]))
        else:
            c["at"] = num(a.get("at", 0), 0, 36000, 0)
            if k == "audio":
                c["role"] = a.get("role") if a.get("role") in ("music", "voice", "sfx") else "music" if self.probe(c["path"])["sec"] > 20 else "voice"
                c["vol"] = num(a.get("vol"), -60, 12, -6.0 if c["role"] == "music" else 0.0)
                if c["role"] == "music":
                    c.update(fade_in=0.05, fade_out=1.2)
            else:
                self._box(c, a)
            cs.append(c)
        return c["id"]

    @staticmethod
    def _box(c, a):
        """겹치기 자리: x·y 는 가운데(0~1), w 는 화면 너비의 몫, full=true 면 화면 가득."""
        b = c.get("box") or {"x": 0.5, "y": 0.5, "w": 0.4}
        b.update({k: num(a[k], 0.01, 1.5 if k == "w" else 1.0) for k in ("x", "y", "w") if a.get(k) is not None})
        c["box"] = "full" if a.get("full") is True or c.get("box") == "full" and a.get("full") is not False and not any(k in a for k in ("x", "y", "w")) else b
        if a.get("opacity") is not None:
            c["opacity"] = num(a["opacity"], 0, 1)
        c.setdefault("mute", True)

    def o_text(self, doc, a):
        """글 하나 {text, at, len, style, where, color, x, y, scale} 또는 자막 여러 줄 {lines:[{at,len,text}]}. clip 을 적으면 그 컷에 맞춘다."""
        rows = a.get("lines") if isinstance(a.get("lines"), list) else [a]
        ids = []
        for r in rows:
            r = dict(a, **r)
            t = T.clean(r.get("text"))
            if not t:
                raise Say("화면에 넣을 글을 적어 주세요")
            guard(t)
            c = {"id": new_id(), "text": t[:600], "style": r.get("style") if r.get("style") in T.STYLES else "자막", "at": 0.0, "len": 3.0}
            if r.get("clip"):
                _k, _cs, n, _c = self.find(doc, r["clip"], "video")
                x = lay(doc)[n]
                c.update(at=x["start"] / doc["fps"], len=x["n"] / doc["fps"])
            c.update(at=round(num(r.get("at"), 0, 36000, c["at"]), 3), len=round(num(r.get("len"), 0.1, 3600, c["len"]), 3))
            self._text(c, r)
            track(doc, "text").append(c)
            ids.append(c["id"])
        track(doc, "text").sort(key=lambda c: c["at"])
        return ids

    @staticmethod
    def _text(c, r):
        if r.get("where") in (*T.SPOTS, "auto"):
            c["where"] = r["where"]
            c.pop("x", None), c.pop("y", None)
        for k, lo, hi in (("x", 0, 1), ("y", 0, 1), ("scale", 0.3, 3)):
            if r.get(k) is not None:
                c[k] = num(r[k], lo, hi)
        if re.fullmatch(r"#?[0-9a-fA-F]{6}", str(r.get("color") or "")):
            c["color"] = r["color"].lstrip("#").upper()
        if r.get("style") in T.STYLES:
            c["style"] = r["style"]

    def o_edit(self, doc, a):
        """글 클립의 글 · 모양 · 자리, 겹치기의 자리 · 크기 · 진하기, 소리의 갈래(role)를 고친다."""
        k, _cs, _n, c = self.find(doc, a.get("clip"), ("text", "overlay", "audio"))
        if k == "text":
            if a.get("text") is not None:
                guard(a["text"])
                c["text"] = T.clean(a["text"])[:600] or c["text"]
            self._text(c, a)
            c.update({x: round(num(a[x], 0 if x == "at" else 0.1, 36000), 3) for x in ("at", "len") if a.get(x) is not None})
        elif k == "overlay":
            self._box(c, a)
        elif a.get("role") in ("music", "voice", "sfx"):
            c["role"] = a["role"]

    def o_trim(self, doc, a):
        """쓸 구간. in · out 은 원본의 초. head · tail 은 앞뒤에서 덜어 낼 초(보이는 시간)."""
        k, _cs, _n, c = self.find(doc, a.get("clip"))
        if k == "text":
            return self.o_edit(doc, dict(a, clip=c["id"]))
        top = self.probe(c["path"])["sec"] if c["kind"] != "image" else 600.0
        x = num(a["in"], 0, top) if a.get("in") is not None else c["in"] + num(a.get("head", 0), 0, 36000) * c["speed"]
        z = num(a["out"], 0, top) if a.get("out") is not None else c["out"] - num(a.get("tail", 0), 0, 36000) * c["speed"]
        if a.get("len") is not None:
            z = min(top, x + num(a["len"], 0.04, 36000) * c["speed"])
        if z - x < 0.04:
            raise Say("남는 길이가 없습니다. 시작과 끝을 다시 적으면 됩니다")
        if k != "video" and a.get("in") is not None and a.get("keep_at") is not True:
            c["at"] = max(0.0, round(c["at"] + (x - c["in"]) / c["speed"], 3))      # 앞을 자르면 남은 소리의 때는 그대로
        c.update({"in": round(x, 3), "out": round(z, 3)})

    def o_split(self, doc, a):
        """at = 작업 시간(초)에서 둘로. clip 을 적고 cut 을 적으면 그 컷 안의 초."""
        fps = doc["fps"]
        if a.get("clip"):
            k, cs, n, c = self.find(doc, a["clip"])
            start = lay(doc)[n]["start"] / fps if k == "video" else c["at"]
        else:
            t = num(a.get("at"), 0, 36000)
            k, cs = "video", track(doc, "video")
            n = next((i for i, x in enumerate(lay(doc)) if x["start"] <= t * fps < x["start"] + x["n"]), -1)
            if n < 0:
                raise Say("그 때에는 컷이 없습니다")
            c, start = cs[n], lay(doc)[n]["start"] / fps
        off = num(a["cut"], 0, 36000) if a.get("cut") is not None else num(a.get("at"), 0, 36000) - start
        whole = length(c)
        if not 0.04 <= off <= whole - 0.04:
            raise Say("컷의 안쪽을 고르면 둘로 나뉩니다")
        d = copy.deepcopy(c)
        d["id"] = new_id()
        d.pop("trans", None)
        if k == "text":
            c["len"], d["len"], d["at"] = round(off, 3), round(whole - off, 3), round(c["at"] + off, 3)
        else:
            mid = round(c["in"] + off * c["speed"], 3)
            c["out"], d["in"] = mid, mid
            c.pop("fade_out", None), d.pop("fade_in", None)
            if k != "video":
                d["at"] = round(c["at"] + off, 3)
        cs.insert(n + 1, d)
        return [c["id"], d["id"]]

    def o_move(self, doc, a):
        """영상 줄은 to(몇 번째), 나머지는 at(초). track 을 적으면 다른 줄로."""
        k, cs, n, c = self.find(doc, a.get("clip"))
        to = a.get("track") if a.get("track") in KINDS[:3] and k != "text" else k
        if to != k:
            if (to == "audio") and not c.get("sound") or to != "audio" and c["kind"] == "audio":
                raise Say("소리는 소리 줄에, 그림과 영상은 영상 줄이나 겹치기 줄에 놓으면 됩니다")
            start = lay(doc)[n]["start"] / doc["fps"] if k == "video" else c["at"]
            cs.remove(c)
            c.pop("trans", None)
            if to == "video":
                c.pop("at", None)
                track(doc, to).append(c)
            else:
                c["at"] = round(start, 3)
                if to == "overlay":
                    self._box(c, dict(a, full=a.get("full", "w" not in a)))
                else:
                    c.update(role="voice", mute=False)
                track(doc, to).append(c)
            cs = track(doc, to)
        if to == "video":
            if a.get("to") is not None:
                cs.remove(c)
                cs.insert(int(num(a["to"], 1, len(cs) + 1)) - 1, c)
        elif a.get("at") is not None:
            c["at"] = round(num(a["at"], 0, 36000), 3)
        return c["id"]

    def o_drop(self, doc, a):
        for w in a.get("clips") or [a.get("clip")]:
            _k, cs, _n, c = self.find(doc, w)
            cs.remove(c)

    def o_speed(self, doc, a):
        """0.25 ~ 4 배. 소리 높이는 그대로."""
        k, _cs, _n, c = self.find(doc, a.get("clip"), KINDS[:3])
        if c["kind"] == "image":
            raise Say("그림은 길이로 맞추면 됩니다")
        c["speed"] = round(num(a.get("speed"), 0.25, 4) if a.get("speed") is not None else num((c["out"] - c["in"]) / num(a.get("len"), 0.04, 36000), 0.25, 4), 4)

    def o_trans(self, doc, a):
        """그 컷이 들어올 때의 전환. clip 을 비우면 모든 컷 사이."""
        kind = TRANS_KO.get(a.get("kind"), a.get("kind"))
        if kind not in TRANS:
            raise Say("전환: 컷 · 디졸브 · 페이드 · 밀기")
        t = {"kind": kind, "sec": num(a.get("sec"), 0.05, 3, 0.5)} if kind != "cut" else None
        for c in [self.find(doc, a["clip"], "video")[3]] if a.get("clip") else track(doc, "video")[1:]:
            c.pop("trans", None)
            if t:
                c["trans"] = dict(t)

    def o_fit(self, doc, a):
        """whole = 잘리지 않게(빈 곳은 pad 색) · fill = 화면을 채우게(cx·cy 로 어디를 살릴지)."""
        fit = {"잘리지 않게": "whole", "채우기": "fill"}.get(a.get("fit"), a.get("fit"))
        if fit not in ("whole", "fill"):
            raise Say("크기 맞춤: 잘리지 않게(whole) · 채우기(fill)")
        for c in [self.find(doc, a["clip"], ("video", "overlay"))[3]] if a.get("clip") else track(doc, "video"):
            c["fit"] = fit
            c.update({k: num(a[k], 0, 1) for k in ("cx", "cy") if a.get(k) is not None})
            if re.fullmatch(r"#?[0-9a-fA-F]{6}", str(a.get("pad") or "")):
                c["pad"] = a["pad"].lstrip("#")

    def o_volume(self, doc, a):
        """db: 0 = 그대로. mute: 끄기. clip 을 비우고 role(music · voice · sfx · video)을 적으면 그 소리 모두."""
        if a.get("clip"):
            cs = [self.find(doc, a["clip"], KINDS[:3])[3]]
        else:
            cs = track(doc, "video") if a.get("role") == "video" else [c for c in track(doc, "audio") if c.get("role") == a.get("role")]
        for c in cs:
            if a.get("db") is not None:
                c["vol"], c["mute"] = num(a["db"], -60, 24), False
            if isinstance(a.get("mute"), bool):
                c["mute"] = a["mute"]

    def o_fade(self, doc, a):
        """소리와 그림의 서서히 켜고 끄기(초)."""
        c = self.find(doc, a.get("clip"), KINDS[:3])[3]
        c.update({"fade_" + k: num(a[k], 0, 10) for k in ("in", "out") if a.get(k) is not None})

    def o_duck(self, doc, a):
        """말소리가 나올 때 음악을 몇 dB 낮출까. 0 이면 끔."""
        doc["duck"] = num(a.get("db"), 0, 30, 10) if a.get("on") is not False else 0

    def o_look(self, doc, a):
        """bright · contrast · sat · warm. match = 이 컷의 색을 다른 컷에 맞춤("none" 이면 풂). clip 을 비우면 모든 컷."""
        cs = [self.find(doc, a["clip"], ("video", "overlay"))[3]] if a.get("clip") else track(doc, "video")
        ref = a.get("match")
        rid = self.find(doc, ref, "video")[3]["id"] if ref and ref != "none" else ""
        for c in cs:
            lk = dict(c.get("look") or {}, **{k: num(a[k], *LOOK[k]) for k in LOOK if a.get(k) is not None})
            if lk:
                c["look"] = lk
            if ref:
                c.pop("match", None)
                if rid and rid != c["id"]:
                    c["match"] = rid

    def o_grain(self, doc, a):
        doc["grain"] = num(a.get("amount"), 0, 1, 0.4)

    def o_sound(self, doc, a):
        """영상에서 소리를 떼어 소리 줄에 같은 때로 놓고, 영상은 조용하게."""
        _k, _cs, n, c = self.find(doc, a.get("clip"), "video")
        if not c.get("sound"):
            raise Say("이 컷에는 소리가 없습니다")
        d = {k: copy.deepcopy(v) for k, v in c.items() if k in ("path", "name", "in", "out", "speed", "sound", "vol", "from")}
        d.update(id=new_id(), kind="audio", at=round(lay(doc)[n]["start"] / doc["fps"], 3), role="voice")
        c["mute"] = True
        track(doc, "audio").append(d)
        return d["id"]

    def o_sync(self, doc, a):
        """입 맞는 구간만 쓰기. ranges = 원본의 [[시작,끝],…] 초, song_at = 원본 0초가 놓일 작업의 초. 구간마다 화면 가득한 겹치기로 제 때에 놓이고, 밑에 깔린 컷과 노래는 그대로다."""
        k, cs, _n, c = self.find(doc, a.get("clip"), ("video", "overlay"))
        rs = [(num(r[0], 0, 36000), num(r[1], 0, 36000)) for r in a.get("ranges") or [] if isinstance(r, (list, tuple)) and len(r) == 2]
        rs = [r for r in rs if r[1] - r[0] >= 0.1]
        if not rs:
            raise Say("입이 맞는 구간을 [[시작, 끝], …] 초로 적으면 됩니다")
        at, top, ids = float(a.get("song_at") or 0), self.probe(c["path"])["sec"], []
        cs.remove(c)
        for x, z in rs:
            d = copy.deepcopy(c)
            x, z = max(x, -at), min(z, top)
            if z - x < 0.1:
                continue
            d.update(id=new_id(), at=round(at + x, 3), speed=1.0, mute=True, box="full", **{"in": round(x, 3), "out": round(z, 3)})
            d.pop("trans", None)
            track(doc, "overlay").append(d)
            ids.append(d["id"])
        return ids

    def o_replace(self, doc, a):
        """컷 바꿔 끼우기: 자리 · 길이 · 전환 · 색은 그대로, 파일만 새것으로. 새것이 짧으면 있는 만큼."""
        k, cs, n, c = self.find(doc, a.get("clip"), KINDS[:3])
        d = self.make(a)
        if (d["kind"] == "audio") != (c["kind"] == "audio"):
            raise Say("그림은 그림끼리, 소리는 소리끼리 바꿔 끼우면 됩니다")
        want = length(c)
        if d["kind"] != "image" and a.get("out") is None:
            d["out"] = round(min(d["out"], d["in"] + want), 3)
        elif d["kind"] == "image":
            d["out"] = round(want, 3)
        cs[n] = dict({x: c[x] for x in ("id", "trans", "fit", "cx", "cy", "pad", "vol", "mute", "fade_in", "fade_out", "look", "match", "at", "box", "opacity", "role") if x in c}, **{x: v for x, v in d.items() if x not in ("id", "vol")})
        return c["id"]

    def o_set(self, doc, a):
        """이름 · 크기 · 초당 장 수 · 맞출 음량."""
        if a.get("name"):
            guard(a["name"])
            doc["name"] = T.clean(a["name"])[:80]
        if a.get("size"):
            doc["size"] = size_of(a["size"], doc["size"])
        if a.get("fps") is not None:
            doc["fps"] = int(num(a["fps"], 10, 60))
        if a.get("loud") is not None:
            doc["loud"] = num(a["loud"], -30, -9)


OPS = [n[2:] for n in vars(Desk) if n.startswith("o_")]
