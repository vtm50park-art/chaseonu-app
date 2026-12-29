# -*- coding: utf-8 -*-
"""줄인 그림(WebP). 폭마다 한 번만 만들어 data/small 에 두고, 원본은 그대로 둔다. 만드는 동안에는 원본을 내준다."""
from __future__ import annotations

import hashlib
import os
import queue
import shutil
import subprocess
import threading

WIDTHS = (96, 160, 240, 320, 480, 640, 800, 960, 1280, 1600, 1920, 2560)
KINDS = (".png", ".jpg", ".jpeg", ".webp", ".avif", ".bmp", ".tif", ".tiff", "")


class Small:
    def __init__(self, folder, ffmpeg, log):
        self.dir, self.log = folder, log
        self.exe = ffmpeg or shutil.which("ffmpeg") or ""
        self.lock, self.busy, self.jobs, self.off = threading.Lock(), set(), queue.Queue(), False
        self.works = 0

    def get(self, path, want) -> tuple:
        """(내줄 파일, 다 된 것인가). 줄일 것이 없으면 원본이 곧 다 된 것이다."""
        try:
            w = int(want)
        except (TypeError, ValueError):
            return path, True
        w = next((x for x in WIDTHS if x >= w), 0) if w > 0 else 0
        if not w or not self.exe or os.path.splitext(path)[1].lower() not in KINDS:
            return path, True
        s = os.stat(path)
        out = os.path.join(self.dir, hashlib.sha1(f"{path}|{s.st_mtime_ns}|{s.st_size}".encode()).hexdigest() + f"_{w}.webp")
        if os.path.isfile(out):
            return (out, True) if os.path.getsize(out) else (path, True)      # 빈 파일 = 줄여도 이득이 없던 그림
        with self.lock:
            if out not in self.busy and not self.off:
                self.busy.add(out)
                self.jobs.put((path, out, w, s.st_size))
                if self.works < 2:
                    self.works += 1
                    threading.Thread(target=self._work, daemon=True).start()
        return path, False

    def _work(self):
        while True:
            try:
                path, out, w, size = self.jobs.get(timeout=5)
            except queue.Empty:
                with self.lock:
                    if self.jobs.empty():
                        self.works -= 1
                        return
                continue
            try:
                self._make(path, out, w, size)
            except Exception as e:  # noqa — 원본은 늘 보인다
                self.log("small_fail", err=type(e).__name__)
            with self.lock:
                self.busy.discard(out)

    def _make(self, path, out, w, size):
        if self.off:
            return
        os.makedirs(self.dir, exist_ok=True)
        tmp = out[:-5] + ".tmp.webp"
        kw = {"creationflags": 0x08000000 | 0x00004000} if os.name == "nt" else {}      # 창 없이, 느긋하게(말씀이 먼저다)
        r = subprocess.run([self.exe, "-v", "error", "-y", "-i", path, "-frames:v", "1", "-vf", f"scale='min({w},iw)':-2:flags=lanczos", "-c:v", "libwebp", "-quality", "82", "-map_metadata", "-1", tmp],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, **kw)
        good = r.returncode == 0 and os.path.isfile(tmp) and 0 < os.path.getsize(tmp) < size
        if not good:
            with open(tmp, "wb"):
                pass
        os.replace(tmp, out)

    def close(self):
        self.off = True
