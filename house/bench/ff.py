# -*- coding: utf-8 -*-
"""ffmpeg 부르기: 자리 찾기 · 재기 · 돌리기(진행 · 멈춤). 셸을 거치지 않고, 만든 파일은 다 된 뒤에만 제 이름으로 놓는다."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading

from sites import Say

WIN = {"creationflags": 0x08000000} if os.name == "nt" else {}
IMG, VID, AUD = (".png", ".jpg", ".jpeg", ".webp", ".bmp"), (".mp4", ".webm", ".mov", ".mkv", ".m4v", ".gif"), (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")


class Halt(Exception):
    """「멈춤」."""


def kind_of(p) -> str:
    e = os.path.splitext(str(p))[1].lower()
    return "image" if e in IMG else "video" if e in VID else "audio" if e in AUD else "file"


class FF:
    def __init__(self, cfg, cache):
        self.cfg, self.lock = cfg, threading.Lock()
        self.memo_path = os.path.join(cache, "probe.json")
        try:
            with open(self.memo_path, encoding="utf-8") as f:
                self.memo = json.load(f)
        except (OSError, ValueError):
            self.memo = {}

    def bin(self, name="ffmpeg") -> str:
        """설정의 media_edit.ffmpeg → PATH. 편집 도구(mcp/media_edit.py)와 같은 차례."""
        got = str((self.cfg.get("media_edit") or {}).get("ffmpeg") or "")
        got = got if os.path.isfile(got) else shutil.which(got) if got else ""
        got = got or shutil.which("ffmpeg") or ""
        if got and name != "ffmpeg":
            near = os.path.join(os.path.dirname(got), name + (".exe" if os.name == "nt" else ""))
            got = near if os.path.isfile(near) else shutil.which(name) or ""
        if not got:
            raise Say("영상 편집 엔진(FFmpeg)을 깔면 바로 이어집니다. 「편집 엔진 깔아 줘」라고 말씀하시면 됩니다")
        return got

    # ---------------------------------------------------------------- 재기
    def probe(self, path) -> dict:
        """{sec, w, h, fps, video, audio}. 돌려 찍은 휴대폰 영상은 보이는 크기로."""
        try:
            s = os.stat(path)
        except OSError:
            raise Say(f"「{os.path.basename(str(path))}」 파일이 그 자리에 없습니다. 재료함에서 다시 고르면 됩니다") from None
        key = f"{os.path.realpath(path)}|{s.st_mtime_ns}|{s.st_size}"
        if key in self.memo:
            return dict(self.memo[key])
        r = subprocess.run([self.bin("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,avg_frame_rate,r_frame_rate,duration:stream_disposition=attached_pic:stream_side_data=rotation",
                            "-of", "json", path], capture_output=True, timeout=60, stdin=subprocess.DEVNULL, **WIN)
        try:
            j = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
        except ValueError:
            j = {}
        out = {"sec": 0.0, "w": 0, "h": 0, "fps": 0.0, "video": False, "audio": False}
        for x in j.get("streams") or []:
            if x.get("codec_type") == "audio":
                out["audio"] = True
            elif x.get("codec_type") == "video" and not out["video"] and not (x.get("disposition") or {}).get("attached_pic"):
                w, h = int(x.get("width") or 0), int(x.get("height") or 0)
                turn = next((abs(int(float(d["rotation"]))) for d in x.get("side_data_list") or [] if "rotation" in d), 0)
                out.update(video=True, w=h if turn % 180 == 90 else w, h=w if turn % 180 == 90 else h, fps=next((v for v in map(_rate, (x.get("avg_frame_rate"), x.get("r_frame_rate"))) if 1 <= v <= 240), 0.0))
                out["sec"] = _num(x.get("duration"))
        out["sec"] = round(out["sec"] or _num((j.get("format") or {}).get("duration")), 3)
        if kind_of(path) == "image":
            out.update(sec=0.0, audio=False)
        if not out["video"] and not out["audio"]:
            raise Say(f"「{os.path.basename(path)}」 는 영상 · 그림 · 소리로 읽히지 않습니다")
        with self.lock:
            self.memo[key] = dict(out)
            if len(self.memo) > 4000:
                self.memo = dict(list(self.memo.items())[-2000:])
            tmp = self.memo_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.memo, f, ensure_ascii=False)
            os.replace(tmp, self.memo_path)
        return out

    # ---------------------------------------------------------------- 돌리기
    def run(self, args, out="", cwd=None, sec=0.0, tell=None, stop=None) -> str:
        """out 이 있으면 곁에 「만드는 중」 이름으로 만든 뒤 옮긴다. tell(0~1)."""
        stem, ext = os.path.splitext(out)
        tmp = f"{stem}.part{os.getpid()}_{threading.get_ident()}{ext}" if out else ""
        cmd = [self.bin(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-nostats", "-progress", "pipe:1", *args, *([tmp] if tmp else [])]
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, **WIN)
        err, done = [], threading.Event()
        t = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)
        t.start()

        def watch():
            while not done.wait(0.1):
                if stop is not None and stop.is_set():
                    p.kill()
                    return
        threading.Thread(target=watch, daemon=True).start()
        try:
            for line in p.stdout:
                if tell and sec and line.startswith(b"out_time_us="):
                    v = line[12:].strip()
                    if v.isdigit():
                        tell(min(1.0, int(v) / 1e6 / sec))
            p.wait()
        finally:
            done.set()
            if p.poll() is None:
                p.kill()
                p.wait()
            t.join(5)
            p.stdout.close(), p.stderr.close()
        if stop is not None and stop.is_set():
            _drop(tmp)
            raise Halt()
        if p.returncode or tmp and not os.path.isfile(tmp):
            _drop(tmp)
            why = (err[0] if err else b"").decode("utf-8", "replace").strip().split("\n")[-1][:200]
            raise Say(f"영상 편집 엔진이 도는 중에 멈췄습니다: {why or p.returncode}")
        if out:
            os.replace(tmp, out)
        return out

    def raw(self, args, cwd=None) -> bytes:
        """작게 뽑아 재기(색 · 소리 흐름 · 얼굴 자리)."""
        r = subprocess.run([self.bin(), "-hide_banner", "-nostdin", "-loglevel", "error", *args], capture_output=True, stdin=subprocess.DEVNULL, cwd=cwd, **WIN)
        return r.stdout

    def said(self, args, cwd=None) -> str:
        r = subprocess.run([self.bin(), "-hide_banner", "-nostdin", "-nostats", *args], capture_output=True, stdin=subprocess.DEVNULL, cwd=cwd, **WIN)
        return r.stderr.decode("utf-8", "replace")


def _num(v) -> float:
    try:
        return max(0.0, float(v))
    except (TypeError, ValueError):
        return 0.0


def _rate(v) -> float:
    a, _, b = str(v or "").partition("/")
    return _num(a) / (_num(b) or 1)


def _drop(p):
    try:
        if p:
            os.remove(p)
    except OSError:
        pass
