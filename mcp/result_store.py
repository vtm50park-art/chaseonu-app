"""One date-based view of finished media. Never moves or deletes an existing file."""
import hashlib
import os
from pathlib import Path
import re
import stat
import threading
import time
from urllib.parse import urlsplit

MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".bmp", ".tif", ".tiff",
         ".mp4", ".m4v", ".webm", ".mov", ".mkv", ".avi", ".wav", ".mp3", ".flac", ".ogg", ".aac", ".m4a"}
PUBLIC = {"images": re.compile(r"cs_\d{8}_\d{6}_[0-9a-f]{8}\.(png|jpg|webp)"),
          "videos": re.compile(r"cv_\d{8}_\d{6}_[0-9a-f]{8}\.(mp4|webm|mov|mkv)")}


def plain(path):
    s = path.lstat()
    return not (stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 1024)


def stamp(path):
    s = path.stat()
    return (s.st_dev, s.st_ino or str(path), s.st_size, s.st_mtime_ns)


def digest(path):
    with path.open("rb") as src:
        h = hashlib.sha256()
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
        return h.digest()


def reuse(comfy, folder, kind, sub, filename, target, size, checksum):
    """Only link the local ComfyUI output if the /view response is byte-identical."""
    if not folder or kind != "output" or getattr(comfy, "host", "") not in ("127.0.0.1", "::1", "localhost"):
        return False
    if any(x in ("..", ".") or any(ch in x for ch in ("/", chr(92), ":", chr(0))) for x in (sub, filename)):
        return False
    try:
        root = Path(folder).resolve() / "output"
        src = root / sub / filename
        if not plain(root) or not plain(src.parent) or not plain(src) or not src.is_file():
            return False
        before = stamp(src)
        if before[2] != size or digest(src) != checksum or stamp(src) != before:
            return False
        os.link(src, target)
        return True
    except (OSError, ValueError):
        return False


class Results:
    def __init__(self, cfg):
        tools = cfg["tools"]
        self.root = Path(tools["images_dir"]).resolve().parent / "결과물"
        self.sources = [(tools["images_dir"], "images"), (tools["videos_dir"], "videos"),
                        (cfg["media_edit"]["out_dir"], ""), (cfg["connectors"]["elevenlabs"]["audio_dir"], ""),
                        (tools["browser_download_dir"], ""), (tools["pc_work_dir"], "")]
        try:
            if tools.get("comfy_dir") and urlsplit(tools.get("comfy_url", "")).hostname in ("localhost", "127.0.0.1", "::1"):
                self.sources.append((Path(tools["comfy_dir"]) / "output", ""))
        except ValueError:
            pass
        self.cache = {}
        self.rows = []
        self.busy = True
        self.errors = 0
        self.wake = threading.Event()
        self.stop = threading.Event()

    def start(self):
        threading.Thread(target=self.worker, daemon=True, name="results").start()

    def worker(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                self.sync()
            except Exception:
                self.errors = max(self.errors, 1)
            finally:
                self.busy = False
            self.wake.wait(15)

    def folder(self, date=None):
        self.root.mkdir(exist_ok=True, parents=True)
        if not plain(self.root):
            raise OSError("unsafe root")
        if not date:
            return self.root
        dest = self.root / date
        dest.mkdir(exist_ok=True)
        if not plain(dest):
            raise OSError("unsafe date directory")
        return dest

    def key(self, path, cache):
        before = stamp(path)
        if before in cache:
            return cache[before]
        value = self.cache.get(before) or digest(path)
        if before != stamp(path):
            raise OSError("still writing")
        cache[before] = value
        return value

    def sync(self):
        known, gallery, cache, visited = {}, {}, {}, set()
        errors = 0
        root = self.folder()
        # Build once per scan, using the last scan's hashes for unchanged files.
        for day in root.iterdir():
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day.name) or not plain(day) or not day.is_dir():
                continue
            for path in day.iterdir():
                if self.stop.is_set():
                    return
                try:
                    if path.suffix.lower() in MEDIA and plain(path) and path.is_file():
                        known[self.key(path, cache)] = path
                except OSError:
                    errors += 1
        for directory, kind in self.sources:
            if not directory:
                continue
            base = Path(directory)
            if not base.is_dir() or not plain(base) or base.resolve() == root:
                continue
            for parent, dirs, names in os.walk(base):
                here = Path(parent)
                dirs[:] = [d for d in dirs if not d.startswith(".") and (here / d) != root and plain(here / d)]
                if (here, kind) in visited:
                    dirs.clear()
                    continue
                visited.add((here, kind))
                for name in sorted(names):
                    if self.stop.is_set():
                        return
                    src = here / name
                    if name.startswith((".", "~")) or src.suffix.lower() not in MEDIA:
                        continue
                    try:
                        if not plain(src) or not src.is_file():
                            continue
                        s = src.stat()
                        if not s.st_size or time.time() - s.st_mtime < 2:
                            continue
                        key = self.key(src, cache)
                        date = time.strftime("%Y-%m-%d", time.localtime(s.st_mtime))
                        if key not in known:
                            folder = self.folder(date)
                            dest = folder / name
                            if os.path.lexists(dest):
                                dest = folder / (src.stem[:100] + "_" + key.hex()[:16] + src.suffix)
                            os.link(src, dest)
                            known[key] = dest
                        # Remote clients can only see names served by existing media APIs.
                        if kind and here == base and PUBLIC[kind].fullmatch(name):
                            gallery.setdefault(key, {"day": known[key].parent.name, "name": name,
                                                     "kind": kind, "time": int(s.st_mtime)})
                    except (OSError, ValueError, OverflowError):
                        errors += 1
        self.cache = cache
        self.rows = sorted(gallery.values(), key=lambda item: item["time"], reverse=True)
        self.errors = errors
        self.busy = False
