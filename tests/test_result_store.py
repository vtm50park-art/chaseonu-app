import hashlib
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
import result_store as rs


class ResultTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.tools = dict(images_dir=self.base/"images", videos_dir=self.base/"videos",
                          pc_work_dir=self.base/"work", browser_download_dir=self.base/"downloads",
                          comfy_url="http://127.0.0.1:8188", comfy_dir=self.base/"engine")
        self.r = rs.Results(dict(tools=self.tools, media_edit=dict(out_dir=self.base/"work/edit"),
                                 connectors=dict(elevenlabs=dict(audio_dir=self.base/"work/sound"))))
        self.t = time.time() - 20

    def write(self, name, data=b"one", age=0):
        p = self.base/name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        os.utime(p, (self.t-age, self.t-age))
        return p

    def files(self):
        return list(self.r.root.glob("*/*"))

    def test_dedupe_across_days_and_restart(self):
        first = self.write("images/cs_20261229_110000_a012bcde.png")
        other = self.write("work/edit/copy.png", age=86400)
        self.write("engine/output/out.png")
        self.r.sync()
        self.r.cache.clear()
        self.r.sync()
        self.assertEqual(len(self.files()), 1)
        self.assertTrue(first.samefile(self.files()[0]))
        self.assertEqual(self.files()[0].parent.name, time.strftime("%Y-%m-%d", time.localtime(self.t)))
        self.assertEqual(other.read_bytes(), b"one")
        self.assertEqual(len(self.r.rows), 1)

    def test_collision_and_cache(self):
        self.write("work/edit/a.mp4")
        self.write("engine/output/a.mp4", b"two")
        self.r.sync()
        with patch.object(rs, "digest", side_effect=AssertionError):
            self.r.sync()
        self.assertEqual({x.read_bytes() for x in self.files()}, {b"one", b"two"})
        self.assertFalse(self.r.rows)

    def test_filter_and_gallery(self):
        for name in ["work/a.mp4.part", "work/.tmp.png", "work/key.txt", "work/.tmp/a.png"]:
            self.write(name)
        self.write("work/empty.mp4", b"")
        self.write("work/live.png", age=-60)
        self.write("work/sound/song.wav", b"music")
        self.write("videos/cv_20261229_110000_abcd1234.mp4")
        self.r.sync()
        self.assertEqual(len(self.files()), 2)
        self.assertEqual([v["kind"] for v in self.r.rows], ["videos"])

    def test_link_failure_retries_without_deleting(self):
        src = self.write("images/a.jpg")
        with patch.object(os, "link", side_effect=OSError):
            self.r.sync()
        self.assertEqual(self.r.errors, 1)
        self.assertTrue(src.exists())
        self.r.sync()
        self.assertEqual(self.r.errors, 0)
        self.assertTrue(src.samefile(self.files()[0]))

    def test_skip_symlinks(self):
        src = self.write("private/p.png")
        self.write("work/a.txt")
        try:
            (self.base/"work/link.png").symlink_to(src)
            (self.base/"work/link").symlink_to(src.parent, target_is_directory=True)
        except OSError:
            self.skipTest("No symlink privilege")
        self.r.sync()
        self.assertFalse(self.files())

    def test_local_verified_only(self):
        src = self.write("engine/output/p.png")
        dest = self.base/"app.png"
        def link(host="localhost", sub="", data=b"one"):
            return rs.reuse(SimpleNamespace(host=host), self.tools["comfy_dir"], "output", sub,
                            src.name, dest, len(data), hashlib.sha256(data).digest())
        self.assertFalse(link(host="remote"))
        self.assertFalse(link(sub=".."))
        self.assertFalse(link(data=b"two"))
        self.assertTrue(link())
        self.assertTrue(src.samefile(dest))
        self.assertFalse(link())
