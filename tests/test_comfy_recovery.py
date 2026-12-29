"""Loopback only. No GPU, model loading or changes to app configuration."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "mcp")]
import engines
import slot_pick
import comfy_video as cv
import video_flow as vf
import model_slot as ms
from test_slot_workflow import Engine, XL, FLUX
import comfy_image as ci


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.paths.append(self.path)
        self.send_response(self.server.status)
        self.end_headers()
        self.wfile.write(self.server.body if self.path == "/system_stats" else b"[]")


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "models").mkdir()
        (self.root / "main.py").touch()
        py = self.root / "python_embeded"
        py.mkdir()
        (py / "python.exe").touch()
        self.http = h = HTTPServer(("127.0.0.1", 0), Handler)
        h.status, h.paths, h.body = 200, [], b'{"system": {}, "devices": []}'
        threading.Thread(target=lambda: h.serve_forever(0.01), daemon=True).start()
        self.addCleanup(h.server_close)
        self.addCleanup(h.shutdown)
        self.url = "http://127.0.0.1:%d" % h.server_port
        self.engine = engines.Engines(dict(tools=dict(comfy_url=self.url, comfy_dir=tmp.name)))
        self.engine._spawn = Mock()
        self.engine._kill = Mock()

    def test_running(self):
        send = Mock(return_value="submitted")
        self.assertEqual(self.engine.run_image(send, threading.Event()), "submitted")
        send.assert_called_once_with()
        self.engine._spawn.assert_not_called()

    def test_wrong_port(self):
        for status, body in [(404, b""), (500, b""), (200, b"html"), (200, b"{}")]:
            self.http.status, self.http.body = status, body
            send = Mock()
            r = self.engine.run_image(send, threading.Event())
            self.assertFalse(r["ok"])
            self.assertIn(str(status), r["summary"])
            send.assert_not_called()
        self.engine._spawn.assert_not_called()
        self.engine._kill.assert_not_called()

    def test_portable_start(self):
        with patch.object(self.engine, "comfy_status", side_effect=["offline", "offline", "ready"]):
            self.assertTrue(self.engine.ensure_comfy()["ok"])
        self.engine._spawn.assert_called_once()
        cmd = self.engine._spawn.call_args.args[1]
        self.assertIn(str(self.root / "main.py"), cmd)
        self.assertEqual(cmd[cmd.index("--port")+1], str(self.http.server_port))
        self.assertIn("--disable-auto-launch", cmd)

    def test_unavailable(self):
        self.engine._spawn.side_effect = OSError()
        with patch.object(self.engine, "comfy_status", return_value="offline"):
            send = Mock()
            self.assertFalse(self.engine.run_image(send, threading.Event())["ok"])
            send.assert_not_called()
            self.engine._spawn.assert_called_once()
            (self.root / "main.py").unlink()
            self.assertIn("main.py", self.engine.ensure_comfy()["tried"][0])

    def test_stop(self):
        stop, send = threading.Event(), Mock()
        stop.set()
        with patch.object(self.engine, "comfy_status", return_value="offline"):
            self.assertFalse(self.engine.run_image(send, stop)["ok"])
        send.assert_not_called()
        self.engine._spawn.assert_not_called()

    def test_slow(self):
        with patch.object(self.engine, "comfy_status", return_value="offline"), patch.object(self.engine, "started_by_app", return_value=True):
            self.engine.cfg["tools"]["comfy_start_wait_sec"] = 0
            self.assertFalse(self.engine.ensure_comfy()["ok"])
        self.engine._kill.assert_not_called()
        self.engine._spawn.assert_not_called()

    def test_m5_nested_install(self):
        import server
        expected = "C:/chaseonu/comfy/ComfyUI_windows_portable/ComfyUI"
        self.assertIn(expected, engines.COMFY_CANDIDATES)
        old = self.root / "old" / "models" / "checkpoints"
        old.mkdir(parents=True)
        (old / "stale.safetensors").touch()
        cfg = self.root / "settings.json"
        tools = dict(comfy_dir=str(old.parent.parent), comfy_url=self.url, comfy_install_root=str(self.root))
        with patch.object(server.engines_mod, "COMFY_CANDIDATES", (str(self.root),)):
            cfg.write_text(json.dumps(dict(tools=tools)))
            self.assertEqual(server.load_config(str(cfg))["tools"]["comfy_dir"], str(self.root))
            tools["comfy_start_command"] = ["custom"]
            cfg.write_text(json.dumps(dict(tools=tools)))
            self.assertEqual(server.load_config(str(cfg))["tools"]["comfy_dir"], tools["comfy_dir"])

    def test_verifier_config(self):
        cfg = self.root / "config.json"
        cfg.write_text(json.dumps(self.engine.cfg))
        r = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/verify_slot_output.py"), "--config", str(cfg)],
                           capture_output=True, cwd=self.root, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/system_stats", self.http.paths)
        self.assertNotIn("/prompt", self.http.paths)
        self.assertEqual(json.loads(cfg.read_text()), self.engine.cfg)

    def slot(self, kind, key):
        picker = slot_pick.SlotPick(Mock())
        picker.state = lambda _: dict(pick=key, prev="", base="")
        return picker.args(kind)

    def test_slot_switch(self):
        api = Engine()
        run = ci.make_handlers(api, "", str(self.root), "{{PROMPT}}", 1)["comfy_image"]
        for name in (XL, FLUX, XL):
            args = self.slot("image", "checkpoints/" + name)
            self.assertTrue(args["_only"])
            graph = run(dict(args, prompt="a bag", subject="product"))["structured"]
            self.assertEqual(graph["model"], name)
        with self.assertRaises(ci.base.ToolError):
            run(dict(self.slot("image", "checkpoints/gone.safetensors"), prompt="a bag"))
        self.assertEqual(len(api.submitted), 3)
        self.assertNotIn("_only", self.slot("image", ""))

    def test_video_choice(self):
        api = Engine()
        for m in vf.set_files("fast"):
            api.files.setdefault(m["folder"], []).append(vf.base_name(m["path"]))
        e = next(x for x in ms.rows(lambda d:api.files.get(d, []), lambda *a:"", "video") if x["ready"])
        args = dict(self.slot("video", e["key"]), _plan=True, _image=True, _text="화질용으로 만들어줘")
        run = cv.make_handlers(api, str(self.root), str(self.root))["comfy_video"]
        self.assertEqual(run(dict(args, seconds=1), None)["structured"]["jobs"][0]["slot"], e["key"])
        result = run(dict(args, seconds=vf.WAN_SEC+1), None)["structured"]
        self.assertFalse(result["jobs"])
        self.assertEqual(result["slot_no"]["key"], e["key"])
