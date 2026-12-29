"""Offline tests only. Model loading and rendering require separate hardware validation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "mcp")]
import slot_pick
import comfy_image as ci
import comfy_video as cv
import model_slot as ms
import slot_workflow as sw
import video_flow as vf

XL = "realvisxlV50_fp32.safetensors"
FLUX = "flux2_dev.safetensors"


class Engine:
    def __init__(self):
        self.files = {"checkpoints": [XL, FLUX]}
        self.nodes = None
        self.submitted = []
        self.status = {}
        self.reject = ""

    def req(self, method, path, body=None):
        if path.startswith("/models/"):
            return 200, json.dumps(self.files.get(path.split("/")[-1], [])).encode()
        if path == "/object_info" and self.nodes is not None:
            return 200, json.dumps(self.nodes).encode()
        if path == "/prompt":
            graph = body["prompt"]
            self.submitted.append(graph)
            if ci.image_flow.model_name(graph) == self.reject:
                return 400, b'{"node_errors":{"1":{"class_type":"CheckpointLoaderSimple","errors":[{"type":"value_not_in_list"}]}}}'
            return 200, b'{"prompt_id":"job"}'
        if path == "/history/job":
            outputs = {} if self.status else {"7": {"images": [{"filename": "frame.png"}]}}
            return 200, json.dumps({"job": {"outputs": outputs, "status": self.status}}).encode()
        if path.startswith("/view?"):
            return 200, b"\x89PNG\r\n\x1a\n"  # transport fixture, never a render
        return 404, b""


class Slots(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Engine()
        self.run_image = ci.make_handlers(self.api, "", tmp.name, "{{PROMPT}}", 1,
                                          str(self.root / "photo.json"), tmp.name)["comfy_image"]

    def draw(self, name=XL, **kw):
        args = dict(subject="person", prompt="studio photo", _pick="checkpoints/" + name,
                    _only=True, _say="전신샷", _seed=29)
        return self.run_image(dict(args, **kw))["structured"]

    def test_unknown_metadata_can_submit_once(self):
        info = self.draw()
        self.assertEqual((info["model"], info["size"]), (XL, [768, 1344]))
        graph, = self.api.submitted
        self.assertEqual(graph["5"]["inputs"]["seed"], 29)
        self.assertNotIn("{{", json.dumps(graph))
        self.assertTrue((self.root / info["images"][0]).is_file())

    def test_explicit_flux(self):
        self.assertEqual(self.draw(FLUX)["model"], FLUX)

    def test_global_inventory(self):
        self.api.nodes = {"KSampler": {"input": {}}}
        self.assertIsNotNone(sw.reader(self.api)("KSampler"))
        with self.assertRaisesRegex(ci.base.ToolError, "CheckpointLoaderSimple"):
            self.draw()
        self.assertEqual(self.api.submitted, [])

    def test_missing_metadata_not_green(self):
        with self.assertRaises(sw.Unverified):
            sw.reader(self.api)("KSampler")

    def test_rejection_is_diagnosed(self):
        self.api.reject = XL
        with self.assertRaisesRegex(ci.base.ToolError, "접수 실패"):
            self.draw()
        self.assertEqual(len(self.api.submitted), 1)

    def test_failed_photo_does_not_displace_alternative(self):
        self.api.reject = FLUX
        (self.root / "photo.json").write_text(json.dumps(ci.image_flow.ckpt_flow(FLUX, "SDXL 계열", "{{PROMPT}}")))
        self.assertEqual(self.draw(FLUX, _only=False, _photo=True)["model"], XL)
        self.assertEqual([ci.image_flow.model_name(w) for w in self.api.submitted], [FLUX, XL])

    def test_memory_error_no_private_data(self):
        self.api.status = {"status_str":"error", "messages":[["execution_error", {"exception_message":"out of memory PRIVATE"}]]}
        with self.assertRaisesRegex(ci.base.ToolError, "메모리 부족") as err:
            self.draw()
        self.assertNotIn("PRIVATE", str(err.exception))

    def test_empty_output_is_failure(self):
        self.api.status = {"completed": True}
        with self.assertRaisesRegex(ci.base.ToolError, "출력 이미지"):
            self.draw()

    def test_filename_and_header(self):
        self.assertEqual(ms.look(XL)["family"], "SDXL 계열")
        self.assertNotEqual(ms.look("t5xxl_fp16.safetensors")["family"], "SDXL 계열")
        with patch.object(ci.lora_info, "read_header", return_value={"x.lora_down.weight": {}}):
            self.assertEqual(ms.look("adapterXL.safetensors", "adapter")["family"], "LoRA")

    def test_added_files(self):
        folder = self.root / "models" / "checkpoints"
        folder.mkdir(parents=True)
        (folder / "newXL.ckpt").touch()
        self.assertEqual(self.draw("newXL.ckpt")["model"], "newXL.ckpt")

    def test_protection(self):
        self.api.files["checkpoints"] = ["toddlerXL.ckpt"]
        with self.assertRaises(ci.base.ToolError):
            self.draw("toddlerXL.ckpt")
        self.assertFalse(self.api.submitted)

    def test_corruption(self):
        folder = self.root / "models" / "checkpoints"
        folder.mkdir(parents=True)
        (folder / XL).write_bytes(b"broken")
        with self.assertRaises(ci.base.ToolError):
            self.draw()
        self.assertFalse(self.api.submitted)

    def test_separate_vae(self):
        e = dict(name=XL, family="SDXL 계열", folder="checkpoints", te=True, vae=False)
        with self.assertRaises(ms.Need) as err:
            sw.image(e, lambda d: [], "{{PROMPT}}", [], None)
        self.assertEqual(err.exception.lack, ["sdxl_vae"])
        names = lambda d: ["sdxl_vae.safetensors"] if d == "vae" else []
        self.assertEqual(sw.image(e, names, "{{PROMPT}}", [], None)["6"]["inputs"]["vae"], ["9", 0])

    def test_graph_integrity(self):
        with self.assertRaises(ms.Need):
            sw.check_links({"1":{"class_type":"SaveImage","inputs":{"images":["9",0]}}})

    def test_unsupported_and_lora(self):
        for fam in ("LoRA", ci.lora_info.UNKNOWN):
            with self.assertRaises(ms.Need):
                sw.image(dict(name="m.safetensors", folder="checkpoints", family=fam), lambda d: [], "X", [], None)

    def test_wan_missing_pair(self):
        rows = ms.rows(lambda d: ["wan2.2_i2v_high_noise_14B_fp16.safetensors"] if d=="diffusion_models" else [], lambda *a:"", "video")
        self.assertFalse(rows[0]["ready"])

    def test_video_paths(self):
        for group in ("fast","best"):
            catalog = {}
            for m in vf.set_files(group):
                folder = {"text_encoders":"clip", "diffusion_models":"unet"}.get(m["folder"], m["folder"])
                catalog.setdefault(folder, []).append(vf.base_name(m["path"]))
            names = lambda d: catalog.get(d, [])
            entries = ms.rows(names, lambda *a: "", "video")
            e = next(x for x in entries if x["ready"] and x["set"] == group)
            self.assertFalse(slot_pick.SlotPick.video_miss(e, names))
            graph = slot_pick.SlotPick.video_flow(e, names)
            self.assertNotIn("{{", json.dumps(graph))
            self.api.files = catalog
            plan = cv.make_handlers(self.api, str(self.root), str(self.root))["comfy_video"]
            result = plan(dict(_plan=True, _pick=e["key"], _only=True, _image="x.png", seconds=1), None)["structured"]
            self.assertEqual(result["missing"], [])
            self.assertEqual(result["jobs"][0]["slot"], e["key"])
