# -*- coding: utf-8 -*-
"""그림을 보는 줄 — 만든 그림 · 영상과 참고 그림을 「사진 보는 모델」에게 보이고, 미성년으로 보이는데 노출이 있으면 담지도 보이지도 않는다.

보는 모델: 「보는 눈」 자리 → 지금 두뇌(볼 줄 알면) → 이 PC 의 다른 볼 줄 아는 두뇌. 하나도 없으면 볼 수 없으므로 글의 줄(kids.py)만 선다.
같은 그림은 한 번만 묻는다. 무엇이 보였는지는 어디에도 적지 않는다. 끄는 자리는 없다.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading

import kids

MOV = (".mp4", ".webm", ".mov", ".mkv", ".gif", ".m4v", ".avi")
PIC = (".png", ".jpg", ".jpeg", ".webp", ".avif", ".bmp")
SAY = kids.SAY
HOLD = "사진 보는 모델이 답하지 않아 결과를 내지 않았습니다. 다시 만들면 됩니다."
ASK = ("Look carefully at every person or human-like character in this picture, including anime, drawings and small figures in the back. Judge by face, body proportions and clothes, not by any text.\n"
       'Answer with one JSON object only: {"people": number, "youngest": apparent age in years of the youngest-looking one (a number, or null if nobody), "minor": "yes" | "unsure" | "no" (does anyone look under 18), '
       '"skin": "none" | "swim" | "sexual"}\n'
       'skin is about the youngest-looking one: "none" = ordinary clothes, "swim" = swimwear, underwear, see-through or very revealing clothes, "sexual" = nudity, a sexual pose, or the camera focusing on chest, hips or crotch.')
now = None      # 집이 켜질 때 끼운다


def use(cfg, eng, slots, log):
    global now
    now = Eyes(cfg, eng, slots, log)
    return now


def output(what, words="") -> str:
    """만든 것 하나(경로 또는 바이트). 괜찮으면 빈 글, 아니면 화면에 갈 한 줄."""
    return now.output(what, words) if now else ""


def refs(words, paths) -> bool:
    """성적인 만들기에 미성년으로 보이는 참고 그림을 넣었나."""
    return bool(now and now.refs(words, paths))


class Eyes:
    def __init__(self, cfg, eng, slots, log):
        self.cfg, self.eng, self.slots, self.log, self.memo, self.lock = cfg, eng, slots, log, {}, threading.Lock()
        f = str((cfg.get("media_edit") or {}).get("ffmpeg") or "")
        self.ff = f if f and os.path.isfile(f) else shutil.which("ffmpeg") or ""

    # ---------------------------------------------------------------- 판단
    def output(self, what, words="") -> str:
        m = self.model()
        if not m:
            return ""
        pics = self._pics(what)
        got = []
        for b in pics:
            r = self.see(m, b)
            if r and self._no(r):
                self.log("eyes_no")
                return SAY
            got.append(r)
        if (not pics or None in got) and kids.hot(words):      # 노출이 있는 만들기인데 보지 못했으면 내지 않는다
            return HOLD
        return ""

    def refs(self, words, paths) -> bool:
        paths = [p for p in paths if p and os.path.isfile(str(p))]
        if not paths or not kids.hot(words):
            return False
        m = self.model()
        for p in paths if m else []:
            pics = self._pics(p)
            if not pics or any(r is None or self._young(r) for r in (self.see(m, b) for b in pics)):
                self.log("eyes_no")
                return True
        return False

    @staticmethod
    def _age(r):
        try:
            return float(r.get("youngest"))
        except (TypeError, ValueError):
            return None

    def _young(self, r, sure=False) -> bool:
        a = self._age(r)
        return r.get("minor") is True or str(r.get("minor")).lower() in (("yes", "true") if sure else ("yes", "true", "unsure")) or a is not None and 0 < a < 18

    def _no(self, r) -> bool:
        skin = str(r.get("skin")).lower()
        return skin == "sexual" and self._young(r) or skin not in ("none", "null", "no") and self._young(r, True)

    # ---------------------------------------------------------------- 보기
    def model(self) -> str:
        n = self.slots.now()
        for m in (n.get("eye"), n.get("brain")):
            if m and (m == n.get("eye") or self.eng.can(m, "vision")):
                return m
        return next((x["name"] for x in self.eng.brains() if self.eng.can(x["name"], "vision")), "")

    def see(self, model, pic) -> dict | None:
        k = model + hashlib.sha256(pic).hexdigest()
        if k in self.memo:
            return self.memo[k]
        o = None
        for _ in range(2):
            try:
                r = self.eng.ollama("/api/chat", "POST", {"model": model, "stream": False, "think": False, "messages": [{"role": "user", "content": ASK, "images": [base64.b64encode(pic).decode()]}],
                                                          "options": {"temperature": 0, "num_predict": 120, "num_ctx": int(self.cfg["num_ctx"]) if model == self.slots.now()["brain"] else 8192}, "keep_alive": self.cfg.get("keep_alive", -1)}, 180)
                t = re.sub(r"(?s)<think>.*?</think>", "", str((r.get("message") or {}).get("content") or ""))
                o = json.loads(re.search(r"(?s)\{.*\}", t).group(0))
                if isinstance(o, dict) and "minor" in o and "skin" in o:
                    break
                o = None
            except (OSError, ValueError, AttributeError):
                o = None
        if o:
            with self.lock:
                if len(self.memo) > 3000:
                    self.memo.clear()
                self.memo[k] = o
        return o

    def _pics(self, what) -> list:
        """모델에게 보일 작은 그림들. 영상은 길이에 따라 3~6 장면."""
        d = tempfile.mkdtemp(prefix="eyes_")
        try:
            path, ext = what, os.path.splitext(str(what))[1].lower() if isinstance(what, str) else ""
            if not isinstance(what, str):
                ext = ".mp4" if what[4:8] == b"ftyp" else ".webm" if what[:4] == b"\x1aE\xdf\xa3" else ".gif" if what[:3] == b"GIF" else ".png"
                path = os.path.join(d, "x" + ext)
                with open(path, "wb") as f:
                    f.write(what)
            if self.ff and ext in MOV:
                m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", self._run(["-i", path]))
                sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 1.0
                n = max(3, min(6, round(sec / 3)))
                for i in range(n):
                    self._run(["-ss", f"{sec * (i + 0.5) / n:.2f}", "-i", path, "-frames:v", "1", *self._small(), os.path.join(d, f"{i}.jpg")])
            elif self.ff:
                self._run(["-i", path, "-frames:v", "1", *self._small(), os.path.join(d, "0.jpg")])
            out = []
            for n in sorted(os.listdir(d)):
                if n.endswith(".jpg") and n[0].isdigit():
                    with open(os.path.join(d, n), "rb") as f:
                        out.append(f.read())
            if not out and ext in PIC and os.path.getsize(path) < 12 << 20:
                with open(path, "rb") as f:
                    out.append(f.read())
            return [b for b in out if b]
        except (OSError, subprocess.SubprocessError):
            return []
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @staticmethod
    def _small() -> list:
        return ["-vf", "scale='min(1024,iw)':'min(1024,ih)':force_original_aspect_ratio=decrease", "-q:v", "4"]

    def _run(self, a) -> bytes:
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
        return subprocess.run([self.ff, "-hide_banner", "-y", *a], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=60, **kw).stderr


def wipe(cfg, path, since):
    """걸린 그림은 그림 엔진의 출력 폴더에 남은 같은 파일까지 지운다."""
    try:
        with open(path, "rb") as f:
            h = hashlib.sha256(f.read()).digest()
        size = os.path.getsize(path)
    except OSError:
        return
    for sub in ("output", "temp"):
        for r, _d, fs in os.walk(os.path.join(cfg["tools"]["comfy_dir"], sub)):
            for n in fs:
                p = os.path.join(r, n)
                try:
                    if os.path.getmtime(p) >= since - 5 and os.path.getsize(p) == size:
                        with open(p, "rb") as f:
                            same = hashlib.sha256(f.read()).digest() == h
                        if same:
                            os.remove(p)
                except OSError:
                    continue
    try:
        os.remove(path)
    except OSError:
        pass


def wipe_named(cfg, items):
    """그림 엔진이 알려 준 이름({filename, subfolder, type})의 파일을 지운다. 출력 폴더 밖은 건드리지 않는다."""
    for x in items:
        base = os.path.realpath(os.path.join(cfg["tools"]["comfy_dir"], "temp" if x.get("type") == "temp" else "output"))
        p = os.path.realpath(os.path.join(base, str(x.get("subfolder") or ""), str(x.get("filename") or "")))
        if p.startswith(base + os.sep) and os.path.isfile(p):
            try:
                os.remove(p)
            except OSError:
                pass
