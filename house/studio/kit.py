# -*- coding: utf-8 -*-
"""집과 사진관 사이의 이음매 — 사진관은 집(app)의 것을 여기서만 부른다. 시험에서는 이 자리에 가짜를 끼운다."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys

import heads

from . import comfy


class Kit:
    def __init__(self, app):
        self.app, self.cfg = app, app.cfg
        self.data = os.path.join(app.cfg["data_dir"], "studio")
        s = app.cfg.get("studio") or {}
        self.out = s.get("out_dir") or os.path.join(os.path.dirname(os.path.normpath(app.cfg["tools"]["images_dir"])), "결과물")
        self.vram_gb, self.keep_gb = float(s.get("vram_gb") or 0), float(s.get("keep_gb") or 4)
        self.engine = comfy.Comfy(lambda: str(app.cfg["tools"]["comfy_url"]).rstrip("/"))
        for d in (self.data, self.out):
            os.makedirs(d, exist_ok=True)

    def room(self, stop, say):
        """영상 앞에서 두뇌와 앞 그림 모델을 메모리에서 내린다."""
        self.app.eng.make_room(stop, say)

    # ---------------------------------------------------------------- 가진 것
    def shelf(self) -> list:
        return self.app.shop.shelf()

    def entry(self, x) -> dict:
        return self.app.shop.entry(x)

    def have(self, folder) -> list:
        return self.app.shop.have(folder)

    def mate(self, e) -> str:
        """Wan 2.2 의 나머지 한 파일. 없으면 '?'."""
        return self.app.shop._mate_file(e)

    def slots(self) -> dict:
        return self.app.slots.now()

    def size(self, folder, name) -> int:
        try:
            return os.path.getsize(os.path.join(self.app.shop.models, folder, name))
        except OSError:
            return 0

    # ---------------------------------------------------------------- 엔진과 메모리
    def wake(self, stop, say) -> str:
        """그림 엔진이 꺼져 있으면 켠다. 못 켜면 까닭."""
        return self.app.eng.comfy(stop, say)

    def memory(self) -> dict:
        """{total, chat} GB. total = 그래픽 몫(설정 → 엔진이 말해 준 것 → 64), chat = 대화 두뇌가 쓰는 만큼."""
        total = self.vram_gb
        if not total:
            d = (self.engine.stats().get("devices") or [{}])[0]
            total = (d.get("vram_total") or 0) / 1024 ** 3 if d.get("type") not in (None, "cpu") else 0
        try:
            chat = sum(m.get("size_vram") or 0 for m in self.app.eng.ollama("/api/ps", timeout=4).get("models") or []) / 1024 ** 3
        except Exception:  # noqa
            chat = 0.0
        return {"total": round(total or 64.0, 1), "chat": round(chat, 1)}

    # ---------------------------------------------------------------- 두뇌에게 부탁하기(없으면 없는 대로)
    def _chat(self, content, images=(), model="", tokens=400) -> str:
        m = model or self.slots()["brain"]
        r = self.app.eng.ollama("/api/chat", "POST", {"model": m, "stream": False, "think": False, "messages": [{"role": "user", "content": content, **({"images": list(images)} if images else {})}],
                                                      "options": {"temperature": 0.1, "num_predict": tokens, "num_ctx": int(self.cfg["num_ctx"]) if m == self.slots()["brain"] else 8192}, "keep_alive": self.cfg.get("keep_alive", -1)}, 150)
        return re.sub(r"(?s)<think>.*?</think>", "", str((r.get("message") or {}).get("content") or "")).strip()

    def english(self, text) -> str:
        """그림 모델이 알아듣는 영어로. 못 옮기면 빈 글."""
        try:
            t = self._chat("Translate this image description into plain English for an image model. Keep every detail, add nothing, output only the English text.\n\n" + str(text)[:3000], tokens=700)
            return t if t and not re.search(r"[가-힣]", t) else ""
        except Exception:  # noqa
            return ""

    def eye(self, png: bytes, question) -> dict | None:
        """보는 두뇌에게 그림을 보이고 JSON 으로 답을 받는다. 볼 줄 아는 두뇌가 없으면 None."""
        now = self.slots()
        m = now.get("eye") or (now["brain"] if self.app.eng.can(now["brain"], "vision") else "")
        if not m:
            return None
        try:
            t = self._chat(question + "\nAnswer with one JSON object only.", [base64.b64encode(png).decode()], m, 200)
            o = json.loads(re.search(r"(?s)\{.*\}", t).group(0))
            return o if isinstance(o, dict) else None
        except Exception:  # noqa — 못 봤으면 모르는 것
            return None

    # ---------------------------------------------------------------- 파일 · 소식 · 폴더
    def media(self, path, title="") -> str:
        return self.app.files.add(path, title)["url"]

    def file(self, ref) -> str:
        """붙인 파일 번호 · /media 주소 · 이름 → 이 PC 의 경로(없으면 빈 글). 집의 장부와 그림 폴더에 있는 것만."""
        ref = (ref.get("id") or ref.get("url") or "") if isinstance(ref, dict) else ref
        n = str(ref or "").strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        o = self.studio.results.get(n) if getattr(self, "studio", None) else None      # 사진관 결과 번호
        if o:
            return o["path"]
        f = self.app.files.get(n)
        if f and os.path.isfile(f["path"]):
            return f["path"]
        t = self.cfg["tools"]
        for d in (t["images_dir"], t["videos_dir"], self.cfg["attach_dir"]):
            p = os.path.join(d, n)
            if n and os.path.isfile(p):
                return p
        for r, _d, fs in os.walk(self.out):
            if n in fs:
                return os.path.join(r, n)
        return ""

    def cards(self):
        """집의 승인 카드 장부(크레딧이 드는 바깥 도구에만 쓴다)."""
        return getattr(self.app, "cards", None)

    def emit(self, data):
        self.app.bus.emit("all", "studio", data)

    def log(self, event, **kv):
        self.app.log(event, **kv)

    def ffmpeg(self) -> str:
        f = str((self.cfg.get("media_edit") or {}).get("ffmpeg") or "")
        return f if f and os.path.isfile(f) else shutil.which("ffmpeg") or ""

    def open(self, path) -> bool:
        """그 파일이 든 폴더를 화면에 연다."""
        d = os.path.dirname(path)
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                x = "open" if sys.platform == "darwin" else shutil.which("xdg-open")
                if not x:
                    return False
                subprocess.Popen([x, d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            return False

    @staticmethod
    def video(base) -> bool:
        return base in heads.VIDEO
