"""Run with python -m unittest discover -s tests -p test_person_sdxl.py"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
import comfy_image

XL = "realvisxlV50_fp32.safetensors"
FLUX = "flux2_dev.safetensors"


class FakeComfy:
    def __init__(self, names):
        self.names = names
        self.graph = None

    def req(self, method, path, body=None):
        if path.startswith("/models/"):
            names = self.names if path == "/models/checkpoints" else []
            return 200, json.dumps(names).encode()
        if path == "/prompt":
            self.graph = body["prompt"]
            return 200, b'{"prompt_id":"test"}'
        if path == "/history/test":
            return 200, b'{"test":{"outputs":{"7":{"images":[{"filename":"sample.png"}]}}}}'
        if path.startswith("/view?"):
            return 200, b"\x89PNG\r\n\x1a\n"
        return 404, b""


class PersonRouting(unittest.TestCase):
    def render(self, names, broken=None, **options):
        api = FakeComfy(names)
        with tempfile.TemporaryDirectory() as tmp:
            if broken:
                folder = Path(tmp) / "models" / "checkpoints"
                folder.mkdir(parents=True)
                (folder / broken).write_bytes(b"invalid")
            run = comfy_image.make_handlers(api, "", tmp, "{{PROMPT}}", 2, comfy_dir=tmp)
            result = run["comfy_image"]({"subject": "person", "prompt": "studio photo", **options})
        return result["structured"], api.graph

    def test_auto_portrait(self):
        info, graph = self.render([FLUX, "sd15.ckpt", "photo/" + XL], _say="전신샷")
        self.assertEqual(info["model"], "photo/" + XL)
        self.assertEqual(graph["1"]["class_type"], "CheckpointLoaderSimple")
        self.assertEqual(info["size"], [768, 1344])
        self.assertIn("studio photo", graph["2"]["inputs"]["text"])
        self.assertIsInstance(graph["5"]["inputs"]["seed"], int)
        self.assertNotIn("{{", json.dumps(graph))
        self.assertEqual(graph["7"]["inputs"]["images"], ["6", 0])

    def test_explicit_flux_wins(self):
        info, _ = self.render([XL, FLUX], _pick="checkpoints/" + FLUX)
        self.assertEqual(info["model"], FLUX)

    def test_explicit_sdxl_and_ratio(self):
        info, graph = self.render(["aXL.ckpt", XL], _pick="checkpoints/" + XL, aspect_ratio="16:9")
        self.assertEqual(info["model"], XL)
        self.assertEqual(graph["4"]["inputs"]["width"], 1344)
        self.assertEqual(graph["4"]["inputs"]["height"], 768)

    def test_unusable_candidates(self):
        info, _ = self.render(["inpaintXL.ckpt", "../unsafeXL.ckpt", "child_sdxl.ckpt", FLUX])
        self.assertEqual(info["model"], FLUX)

    def test_broken_sdxl(self):
        info, _ = self.render([XL, FLUX], broken=XL)
        self.assertEqual(info["model"], FLUX)

    def test_previous_slot(self):
        info, _ = self.render([XL, FLUX], _pick="missing.ckpt", _prev="checkpoints/" + FLUX)
        self.assertEqual(info["model"], FLUX)

    def test_multiple_sdxl(self):
        info, _ = self.render(["animeXL.ckpt", XL, FLUX])
        self.assertEqual(info["model"], XL)

    def test_flux_fallback(self):
        info, _ = self.render([FLUX])
        self.assertEqual(info["model"], FLUX)

    def test_quick_profile(self):
        _, graph = self.render(["sdxl_lightning_4steps.safetensors"])
        self.assertEqual(graph["5"]["inputs"]["steps"], 4)

    def test_product_stays_on_existing_route(self):
        info, _ = self.render([XL, FLUX], subject="product")
        self.assertEqual(info["model"], FLUX)
