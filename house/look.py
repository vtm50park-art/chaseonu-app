# -*- coding: utf-8 -*-
"""인테리어 — 화면 꾸밈 하나(색·배경·글씨·간격·이름·인사말·css). 바꾸면 모든 창에 바로, 언제든 되돌리기."""
from __future__ import annotations

import json
import re

import store

FIRST = {"theme": "dark", "accent": "#c8a45c", "bg": {"kind": "none", "url": "", "dim": 0.5, "blur": 0}, "font": "", "scale": 1, "density": "normal", "radius": 14, "motion": True,
         "name": "차선우", "avatar": "", "face": "small", "greeting": "", "layout": "", "css": ""}
_OUT = re.compile(r"(?i)(?:https?|ftp|wss?|file|blob|javascript|vbscript)\s*:[^\s\"')]*|//[^\s\"')]*")
_IN = re.compile(r"(?i)^(?:/(?:media|static)/[\w./%\-]+|data:image/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+|#[\w-]+)$")


def clean_css(t) -> str:
    """꾸밈 css 는 이 화면 안에서만: 바깥 주소를 부르는 것(url·@import·주소 글자)과 숨긴 글자(\\ 로 돌려 쓰기)를 뺀다."""
    t = str(t or "")[:200000]
    t = re.sub(r"/\*.*?(?:\*/|$)", " ", t, flags=re.S)
    t = re.sub(r"\\[0-9a-fA-F]{1,6}\s?|\\", "", t)
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", t).replace("<", "")
    t = re.sub(r"(?i)@(?:import|charset|namespace)\b[^;{]*;?", "", t)

    ok = []

    def url(m):
        u = m.group(1).strip().strip("'\"").strip()
        if not _IN.match(u) or ".." in u:
            return "none"
        ok.append(u)
        return f"\x01{len(ok) - 1}\x01"
    t = re.sub(r"(?is)(?:url|src)\(\s*((?:\"[^\"]*\"|'[^']*'|[^)]*))\s*\)", url, t)
    t = re.sub(r"(?i)expression\s*\(|-moz-binding\s*:|behavior\s*:", "x-off:", t)
    return re.sub(r"\x01(\d+)\x01", lambda m: f'url("{ok[int(m.group(1))]}")', _OUT.sub("", t)).strip()


def clean(new: dict, resolve) -> dict:
    """아는 칸만. resolve(글) → 이 집 안의 그림 주소(/media/…) 또는 빈 글."""
    out = {}
    for k, v in (new or {}).items():
        if k not in FIRST or v is None:
            continue
        if k == "css":
            v = clean_css(v)
        elif k == "bg":
            v = {"url": v} if isinstance(v, str) else v if isinstance(v, dict) else {}
            v = {x: y for x, y in v.items() if x in FIRST["bg"]}
            if "url" in v:
                raw = str(v["url"] or "")
                v["url"] = resolve(raw)
                if raw and not v["url"]:
                    v.pop("url")
                elif v["url"]:
                    v.setdefault("kind", "video" if re.search(r"(?i)\.(mp4|webm)$", v["url"]) else "image")
                else:
                    v.setdefault("kind", "none")
            for x in ("dim", "blur"):
                if x in v:
                    try:
                        v[x] = max(0.0, min(1.0 if x == "dim" else 80.0, float(v[x])))
                    except (TypeError, ValueError):
                        v.pop(x)
        elif k == "face":      # 차선우 얼굴이 화면에 얼마나 보이나
            if v not in ("small", "hide", "big"):
                continue
        elif k == "avatar":
            v = resolve(str(v)) if v else ""
        elif k in ("scale", "radius"):
            try:
                v = max(0.6, min(2.0, float(v))) if k == "scale" else max(0, min(60, float(v)))
            except (TypeError, ValueError):
                continue
        elif not isinstance(v, (str, int, float, bool, dict, list)):
            continue
        elif isinstance(v, str):
            v = _OUT.sub("", re.sub(r"[<>{};\\]", "", v)) if k in ("accent", "font", "theme", "density", "layout") else v
            v = v[:2000]
        out[k] = v
    return out


class Look:
    def __init__(self, db, emit, resolve):
        self.db, self.emit, self.resolve = db, emit, resolve

    def now(self) -> dict:
        v = self.db.getj("look", {}) or {}
        return dict(FIRST, **dict(v, bg=dict(FIRST["bg"], **(v.get("bg") or {}))))

    def put(self, new, whole=False, keep_old=True) -> dict:
        old = self.now()
        c = clean(new, self.resolve)
        cur = dict(FIRST if whole else old, **c)
        cur["bg"] = dict(FIRST["bg"] if whole else old["bg"], **(c.get("bg") or {}))
        if cur != old:
            if keep_old:
                self.db.setj("look_back", ((self.db.getj("look_back", []) or [])[-29:]) + [old])
            self.db.setj("look", cur)
            self.emit("look", {"look": cur})
        return cur

    def saved(self) -> list:
        return [{"id": r["id"], "name": r["name"], "look": json.loads(r["value"])} for r in self.db.q("SELECT * FROM saved WHERE kind='look' ORDER BY id")]

    def save(self, name, look=None) -> int:
        v = dict(self.now(), **clean(look or {}, self.resolve))
        return self.db.x("INSERT INTO saved(kind,name,value,created_at) VALUES('look',?,?,?)", (str(name or "꾸밈")[:60], json.dumps(v, ensure_ascii=False), store.now()))

    def wear(self, i) -> dict | None:
        if str(i) in ("prev", "back", "undo"):
            back = self.db.getj("look_back", []) or []
            if not back:
                return None
            self.db.setj("look_back", back[:-1])
            return self.put(back[-1], whole=True, keep_old=False)
        if str(i) in ("first", "plain", "default"):
            return self.put({}, whole=True)
        r = self.db.one("SELECT value FROM saved WHERE kind='look' AND id=?", (i,))
        return self.put(json.loads(r["value"]), whole=True) if r else None
