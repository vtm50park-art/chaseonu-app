# -*- coding: utf-8 -*-
"""결과물 — 날짜별 한 폴더에 사진과 영상을 함께. 같은 그림은 두 번 저장하지 않는다. 결과마다 만든 기록(도구 · 모델 · 글 · Seed · 길이 · 값 · 그래프)을 JSON 으로 곁에 둔다."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time

from . import png

NOTE = "기록"


class Results:
    def __init__(self, root):
        self.root, self.lock, self.marks = root, threading.RLock(), None

    def _days(self) -> list:
        return sorted((d for d in os.listdir(self.root) if re.fullmatch(r"\d{4}-\d\d-\d\d", d)), reverse=True) if os.path.isdir(self.root) else []

    def _read(self, day) -> list:
        d, out = os.path.join(self.root, day, NOTE), []
        for n in os.listdir(d) if os.path.isdir(d) else []:
            if n.endswith(".json"):
                try:
                    with open(os.path.join(d, n), encoding="utf-8") as f:
                        o = json.load(f)
                except (OSError, ValueError):
                    continue
                o["path"] = os.path.join(self.root, day, str(o.get("file")))
                if o.get("id") and os.path.isfile(o["path"]):
                    out.append(o)
        return sorted(out, key=lambda o: (o.get("at") or o.get("created") or 0, o["id"]), reverse=True)

    def days(self, kind="") -> list:
        """날짜와 그날의 수. kind 를 주면 그쪽(image · video)만."""
        rows = [{"day": d, "n": sum(1 for o in self._read(d) if not kind or o.get("kind") == kind)} for d in self._days()]
        return [r for r in rows if r["n"]]

    def list(self, day="") -> list:
        ds = self._days()
        day = day or (ds[0] if ds else "")
        return self._read(day) if day in ds else []

    def get(self, i) -> dict | None:
        m = re.fullmatch(r"(\d{8})-[0-9a-f]{8}", str(i or ""))
        if not m:
            return None
        d = m.group(1)
        return next((o for o in self._read(f"{d[:4]}-{d[4:6]}-{d[6:]}") if o["id"] == i), None)

    def _known(self) -> dict:
        if self.marks is None:
            self.marks = {o["mark"]: o["id"] for d in self._days() for o in self._read(d) if o.get("mark")}
        return self.marks

    def keep(self, raw: bytes, ext, name, record) -> tuple:
        """(기록, 새로 담았나). 이미 있는 그림이면 앞의 것을 돌려준다."""
        raw = png.clean(raw) if ext == ".png" else raw
        mark = hashlib.sha256(raw).hexdigest()
        with self.lock:
            old = self._known().get(mark)
            o = self.get(old) if old else None
            if o:
                return o, False
            day = time.strftime("%Y-%m-%d")
            d = os.path.join(self.root, day)
            os.makedirs(os.path.join(d, NOTE), exist_ok=True)
            tail = secrets.token_hex(4)
            stem = time.strftime("%H%M%S") + "_" + (re.sub(r"[^\w가-힣]+", "-", str(name or "")).strip("-")[:40] or "사진관") + "_" + tail
            i = day.replace("-", "") + "-" + tail
            with open(os.path.join(d, stem + ext), "xb") as f:
                f.write(raw)
            o = dict(record, v=1, id=i, file=stem + ext, day=day, created=int(time.time()), at=round(time.time(), 3), mark=mark, bytes=len(raw))
            p = os.path.join(d, NOTE, stem + ".json")
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(o, f, ensure_ascii=False, indent=1)
            os.replace(p + ".tmp", p)
            self.marks[mark] = i
            return dict(o, path=os.path.join(d, stem + ext)), True
