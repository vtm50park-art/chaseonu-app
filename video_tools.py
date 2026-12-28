# -*- coding: utf-8 -*-
"""차선우 앱 5판 초기판 — 동영상 첨부(조각 올리기·이어 올리기)와 영상 살펴보기(FFmpeg 하나로).

· 23:14 지시:
- 대화창 첨부에 동영상(mp4·mov·webm), 한 개 4GB 까지. 휴대폰(터널 8090)에서도 올라가게 조각으로 나눠 올리고
  이어 붙인다(끊기면 받은 데까지 묻고 이어서).
- data_dir/attachments/<대화>/ 에 저장. 화면엔 첫 장면 미리보기 + 길이·크기.
- 모델에게는 영상 대신 「영상 파일: 경로 · 길이 · 해상도」 한 줄(ffprobe) + 첫·중간·끝 장면 3장(사진 첨부와 같은 길).
- 드라이브 영상 분석은 1초에 1장(최대 60장, 60초 이하 쇼츠는 전부) — 장면 번호 = 초.
- 새 편집 도구를 들이지 않는다(Remotion 도입 안 함). 영상 처리는 FFmpeg(ffmpeg·ffprobe) 하나로.
- 원본은 덮어쓰지 않는다(장면 사진·소리는 늘 새 파일). 막기·거부 없음(형식·크기 확인만).

표준 라이브러리만. 로그·결과에 파일 내용은 넣지 않는다.
"""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time

VIDEO_TYPES = {"mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
VIDEO_EXT_ALIAS = {"m4v": "mp4", "qt": "mov"}
VIDEO_NAME_RX = re.compile(r"^[0-9a-f]{32}\.(mp4|mov|webm)$")
AUDIO_NAME_RX = re.compile(r"^[0-9a-f]{32}\.m4a$")
UPLOAD_ID_RX = re.compile(r"^[0-9a-f]{32}$")


def ext_of(name: str, mime: str = "") -> str | None:
    e = os.path.splitext(str(name or ""))[1].lower().lstrip(".")
    e = VIDEO_EXT_ALIAS.get(e, e)
    if e in VIDEO_TYPES:
        return e
    for k, v in VIDEO_TYPES.items():
        if str(mime or "").lower() == v:
            return k
    return None


def find_tools(ffmpeg_cfg: str = ""):
    """(ffmpeg, ffprobe) 실제 경로 — 없으면 ""(영상은 그래도 받고, 길이·장면만 모름)."""
    ff = str(ffmpeg_cfg or "")
    ffmpeg = ff if (ff and os.path.isfile(ff)) else (shutil.which(ff or "ffmpeg") or "")
    ffprobe = ""
    if ffmpeg:
        d, b = os.path.split(ffmpeg)
        cand = os.path.join(d, b.replace("ffmpeg", "ffprobe"))
        if cand != ffmpeg and os.path.isfile(cand):
            ffprobe = cand
    ffprobe = ffprobe or shutil.which("ffprobe") or ""
    return ffmpeg, ffprobe


def _run(cmd, timeout):
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000   # CREATE_NO_WINDOW
    return subprocess.run(cmd, capture_output=True, timeout=timeout, **kw)


def probe(ffprobe: str, path: str, timeout: float = 60.0) -> dict | None:
    """{"duration": 초, "width", "height", "has_audio", "format"} — 영상으로 못 읽으면 None."""
    if not ffprobe:
        return None
    try:
        r = _run([ffprobe, "-v", "error", "-show_entries",
                  "format=duration,format_name:stream=codec_type,width,height,duration",
                  "-of", "json", path], timeout)
        j = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except Exception:  # noqa
        return None
    out = {"duration": None, "width": None, "height": None, "has_audio": False,
           "format": str((j.get("format") or {}).get("format_name") or "")}
    vs = [s for s in j.get("streams") or [] if s.get("codec_type") == "video"]
    if not vs:
        return None
    out["width"], out["height"] = vs[0].get("width"), vs[0].get("height")
    for s in j.get("streams") or []:
        if s.get("codec_type") == "audio":
            out["has_audio"] = True
    for v in ((j.get("format") or {}).get("duration"), vs[0].get("duration")):
        try:
            d = float(v)
            if d > 0:
                out["duration"] = round(d, 2)
                break
        except (TypeError, ValueError):
            continue
    return out


def jpeg_dims(b: bytes):
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    return 0, 0


def _scale(edge: int) -> str:
    e = max(64, int(edge))
    return f"scale='if(gte(iw,ih),min({e},iw),-2)':'if(gte(iw,ih),-2,min({e},ih))'"


def frame_at(ffmpeg: str, path: str, t: float, out_dir: str, edge: int = 640, timeout: float = 60.0) -> dict | None:
    """t 초 장면 한 장 → out_dir/<32자리>.jpg (새 파일). {"n","w","h","t"} | None."""
    if not ffmpeg:
        return None
    name = secrets.token_hex(16) + ".jpg"
    dst = os.path.join(out_dir, name)
    try:
        r = _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", path,
                  "-frames:v", "1", "-vf", _scale(edge), "-q:v", "4", "-n", dst], timeout)
    except Exception:  # noqa
        return None
    if r.returncode != 0 or not os.path.isfile(dst):
        if os.path.isfile(dst):
            os.unlink(dst)
        return None
    with open(dst, "rb") as f:
        w, h = jpeg_dims(f.read(65536))
    return {"n": name, "w": w, "h": h, "t": round(t, 2)}


def three_frames(ffmpeg: str, path: str, dur, out_dir: str, edge: int = 640) -> list:
    """첨부 영상: 첫·중간·끝 장면 3장(길이를 모르면 첫 장면 하나)."""
    d = float(dur or 0)
    times = [0.0] if d <= 0 else [0.0, d / 2.0, max(0.0, d - min(0.25, d / 4.0))]
    out = []
    for t in times:
        fr = frame_at(ffmpeg, path, t, out_dir, edge)
        if fr:
            out.append(fr)
    return out


def per_second_frames(ffmpeg: str, path: str, dur, out_dir: str, edge: int = 384, max_n: int = 60,
                      timeout: float = 600.0) -> list:
    """분석용: 1초에 1장(0초, 1초, …) — 최대 max_n 장. 60초 이하 쇼츠는 전부. 장면 번호 = 초(t)."""
    if not ffmpeg:
        return []
    d = float(dur or 0)
    n = max(1, min(int(max_n), int(math.ceil(d - 1e-3)) if d > 0 else 1))
    tmp = tempfile.mkdtemp(prefix="cs_frames_", dir=out_dir)
    out = []
    try:
        r = _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", path,
                  "-vf", "fps=1:round=down," + _scale(edge), "-frames:v", str(n), "-q:v", "5",
                  os.path.join(tmp, "f%04d.jpg")], timeout)
        files = sorted(f for f in os.listdir(tmp) if re.match(r"^f\d{4}\.jpg$", f))
        if r.returncode != 0 and not files:
            return []
        for i, f in enumerate(files[:n]):
            name = secrets.token_hex(16) + ".jpg"
            os.replace(os.path.join(tmp, f), os.path.join(out_dir, name))
            with open(os.path.join(out_dir, name), "rb") as fh:
                w, h = jpeg_dims(fh.read(65536))
            out.append({"n": name, "w": w, "h": h, "t": float(i)})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def extract_audio(ffmpeg: str, path: str, out_dir: str, timeout: float = 600.0) -> str | None:
    """받아쓰기용 소리만 새 파일(<32자리>.m4a, 모노 64k). 소리가 없으면 None. 원본은 그대로."""
    if not ffmpeg:
        return None
    name = secrets.token_hex(16) + ".m4a"
    dst = os.path.join(out_dir, name)
    try:
        r = _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", path, "-vn", "-ac", "1",
                  "-c:a", "aac", "-b:a", "64k", "-n", dst], timeout)
    except Exception:  # noqa
        return None
    if r.returncode != 0 or not os.path.isfile(dst) or os.path.getsize(dst) < 64:
        if os.path.isfile(dst):
            os.unlink(dst)
        return None
    return dst


def human_size(n) -> str:
    n = float(n or 0)
    for u, k in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= k:
            v = n / k
            return (f"{v:.1f}" if v < 100 else f"{v:.0f}") + u
    return f"{int(n)}바이트"


def human_dur(d) -> str:
    try:
        d = float(d)
    except (TypeError, ValueError):
        return "길이 모름"
    if d <= 0:
        return "길이 모름"
    m, s = divmod(int(round(d)), 60)
    return f"{m}:{s:02d}"


# ---------------------------------------------------------------------------
# 조각 올리기 보관함: data_dir/attachments/_uploads/<id>.part + <id>.json (+ 다 받으면 <id>.jpg 첫 장면)
# ---------------------------------------------------------------------------
class UploadStore:
    def __init__(self, root: str, max_bytes: int, chunk_bytes: int, ttl_sec: float, ffmpeg_cfg: str = ""):
        self.dir = os.path.join(os.path.abspath(root), "_uploads")
        os.makedirs(self.dir, exist_ok=True)
        self.max_bytes, self.chunk_bytes, self.ttl = int(max_bytes), int(chunk_bytes), float(ttl_sec)
        self.ffmpeg_cfg = ffmpeg_cfg
        self.lock = threading.Lock()
        self.busy: set = set()

    def _p(self, uid: str, ext: str) -> str:
        if not UPLOAD_ID_RX.match(uid or ""):
            raise KeyError(uid)
        return os.path.join(self.dir, uid + ext)

    def meta(self, uid: str) -> dict | None:
        try:
            with open(self._p(uid, ".json"), "r", encoding="utf-8") as f:
                m = json.load(f)
            return m if isinstance(m, dict) else None
        except (OSError, ValueError, KeyError):
            return None

    def _save(self, uid: str, m: dict):
        tmp = self._p(uid, ".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False)
        os.replace(tmp, self._p(uid, ".json"))

    def new(self, name: str, size: int, mime: str = "", device_id=None) -> dict:
        ext = ext_of(name, mime)
        if not ext:
            raise ValueError("video_type")
        if not isinstance(size, int) or size <= 0:
            raise ValueError("bad_size")
        if size > self.max_bytes:
            raise ValueError("video_too_large")
        uid = secrets.token_hex(16)
        open(self._p(uid, ".part"), "xb").close()
        m = {"id": uid, "name": os.path.basename(str(name))[:200], "ext": ext, "size": size, "received": 0,
             "done": False, "created": time.time(), "touched": time.time(), "device": device_id}
        self._save(uid, m)
        return m

    def put(self, uid: str, offset: int, rfile, length: int) -> dict:
        """offset 이 받은 데까지와 같을 때만 이어 쓴다. 다르면 ValueError('offset', 받은 데까지)."""
        with self.lock:
            if uid in self.busy:
                raise ValueError("busy")
            m = self.meta(uid)
            if not m:
                raise KeyError(uid)
            if m["done"]:
                raise ValueError("done")
            if offset != m["received"]:
                raise ValueError("offset")
            if length <= 0 or length > self.chunk_bytes * 2 or m["received"] + length > m["size"]:
                raise ValueError("bad_length")
            self.busy.add(uid)
        got = 0
        try:
            with open(self._p(uid, ".part"), "r+b") as f:
                f.seek(m["received"])
                f.truncate()
                while got < length:
                    b = rfile.read(min(1 << 20, length - got))
                    if not b:
                        break
                    f.write(b)
                    got += len(b)
            if got != length:   # 끊김 — 받은 조각은 버리고 다음에 같은 자리부터
                with open(self._p(uid, ".part"), "r+b") as f:
                    f.truncate(m["received"])
                raise ConnectionError("short")
            m["received"] += got
            m["touched"] = time.time()
            self._save(uid, m)
            return m
        finally:
            with self.lock:
                self.busy.discard(uid)

    def finish(self, uid: str) -> dict:
        """다 받았으면 영상인지 확인(ffprobe) + 첫 장면(<id>.jpg). 영상이 아니면 error 표시."""
        m = self.meta(uid)
        if not m or m["received"] != m["size"]:
            return m or {}
        if m.get("done"):
            return m
        ffmpeg, ffprobe = find_tools(self.ffmpeg_cfg)
        part = self._p(uid, ".part")
        info = probe(ffprobe, part) if ffprobe else None
        if ffprobe and info is None:
            m["error"] = "not_video"
        else:
            info = info or {}
            m.update({"duration": info.get("duration"), "width": info.get("width"), "height": info.get("height"),
                      "has_audio": info.get("has_audio", False), "probe": bool(ffprobe)})
            fr = frame_at(ffmpeg, part, 0.0, self.dir, 640) if ffmpeg else None
            if fr:
                os.replace(os.path.join(self.dir, fr["n"]), self._p(uid, ".jpg"))
                m["thumb_w"], m["thumb_h"] = fr["w"], fr["h"]
        m["done"] = True
        self._save(uid, m)
        return m

    def thumb_path(self, uid: str) -> str | None:
        try:
            p = self._p(uid, ".jpg")
        except KeyError:
            return None
        return p if os.path.isfile(p) else None

    def take(self, uid: str, dest_dir: str) -> dict | None:
        """다 받은 영상을 대화 폴더로 옮긴다(이름은 서버가 새로 짓는다). 돌려줌: 영상 기록(dict)."""
        m = self.meta(uid)
        if not m or not m.get("done") or m.get("error"):
            return None
        os.makedirs(dest_dir, exist_ok=True)
        vname = secrets.token_hex(16) + "." + m["ext"]
        os.replace(self._p(uid, ".part"), os.path.join(dest_dir, vname))
        thumb = None
        tp = self.thumb_path(uid)
        if tp:
            thumb = secrets.token_hex(16) + ".jpg"
            os.replace(tp, os.path.join(dest_dir, thumb))
        for ext in (".json",):
            try:
                os.unlink(self._p(uid, ext))
            except OSError:
                pass
        return {"v": vname, "orig": m.get("name") or "", "size": m["size"], "dur": m.get("duration"),
                "w": m.get("width"), "h": m.get("height"), "audio": bool(m.get("has_audio")), "thumb": thumb,
                "tw": m.get("thumb_w"), "th": m.get("thumb_h")}

    def drop(self, uid: str):
        for ext in (".part", ".json", ".jpg", ".json.tmp"):
            try:
                os.unlink(self._p(uid, ext))
            except (OSError, KeyError):
                pass

    def cleanup(self) -> int:
        """ttl 이 지나도록 손대지 않은 조각(다 못 올린 것·올렸지만 보내지 않은 것)만 지운다."""
        n = 0
        now_ = time.time()
        for f in os.listdir(self.dir):
            if not f.endswith(".json"):
                continue
            uid = f[:-5]
            if not UPLOAD_ID_RX.match(uid):
                continue
            m = self.meta(uid)
            if m and now_ - float(m.get("touched") or m.get("created") or 0) > self.ttl and uid not in self.busy:
                self.drop(uid)
                n += 1
        return n
