# -*- coding: utf-8 -*-
"""사진관의 조각: 계열마다의 작업 틀 · 프리셋이 저마다 다른가 · 말 알아듣기 · 그림 셈 · 자세 그림 · LoRA 겹침."""
from __future__ import annotations

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.dirname(HERE)) if p not in sys.path]
from studio import families, front, graph, guard, look_in, lora, png, presets, shot, video  # noqa: E402
from test_studio_house import photo  # noqa: E402

DIR = os.path.join(os.path.dirname(HERE), "studio", "presets")


def all_presets():
    out = []
    for n in sorted(os.listdir(DIR)):
        with open(os.path.join(DIR, n), encoding="utf-8") as f:
            out.append(json.load(f))
    return out


class Parts(unittest.TestCase):
    def test_families_differ(self):
        rows = {k: r for k, r in families.ROWS.items()}
        self.assertGreaterEqual(len(rows), 12)
        vals = {json.dumps([r["steps"], r["cfg"], r["guidance"], r["sampler"], r["scheduler"], r["area"]]) for r in rows.values()}
        self.assertGreater(len(vals), 8)
        for r in rows.values():
            self.assertEqual(sorted(r["steps"]), list(r["steps"]))
        self.assertGreaterEqual(len(video.ROWS), 6)
        for r in video.ROWS.values():
            self.assertTrue(len(r["area"]) == len(r["steps"]) == 3 and r["area"][0] < r["area"][2])

    def test_presets_differ(self):
        ps = all_presets()
        pipe = lambda p: json.dumps([p["stages"], p.get("tune"), p.get("shot"), p.get("lora_kinds"), p.get("motion"), p.get("camera"), p.get("cuts"), p.get("join")], sort_keys=True)      # noqa: E731
        self.assertEqual(len({pipe(p) for p in ps}), len(ps))
        for p in ps:
            guard.texts(*presets.words_of(p))
            guard.texts(p.get("avoid"), p.get("negative"))

    def test_hear(self):
        for t, want in (("전신으로 로우앵글, 85mm 스튜디오 조명", {"framing": "full", "angle": "low", "lens": "85", "light": "studio"}), ("얼굴 클로즈업 측면 역광", {"framing": "close", "facing": "side", "light": "back"}), ("상반신 세로로 야간", {"framing": "half", "ratio": "9:16", "light": "night"})):
            got = shot.hear(t)
            self.assertEqual({k: got.get(k) for k in want}, want, t)
        self.assertNotEqual(shot.hear("클로즈업 말고 전신").get("framing"), "close")
        self.assertEqual(video.hear("런웨이 워킹인데 핸드헬드로"), {"motion": "runway", "camera": "hand"})
        self.assertEqual((video.hear("천천히 오빗").get("camera"), video.hear("돌리 인으로 다가가").get("camera")), ("orbit", "in"))

    def test_full_body(self):
        w = shot.words({"framing": "full", "lens": "50"}, False)
        self.assertRegex(" ".join(w), "(?i)shoes")
        b = shot.skeleton(192, 336, {"framing": "full", "facing": "front"})
        self.assertAlmostEqual(png.size(b)[0] / png.size(b)[1], 192 / 336, 2)
        self.assertFalse(png.flat(b))
        self.assertTrue(shot.cropped({"framing": "full"}, [], 100, 200, {"head": True, "feet": False, "only_face": False}))
        self.assertFalse(shot.cropped({"framing": "full"}, [], 100, 200, {"head": True, "feet": True, "only_face": False}))

    def test_png(self):
        a, same, other = photo(1, near=5), photo(2, near=5), photo(3, near=6)
        self.assertGreater(png.compare(a, same)["same"], .9)
        self.assertLess(png.compare(a, other)["same"], .8)
        c = png.clean(photo(1, near=5, meta=b"secret"))
        self.assertNotIn(b"secret", c)
        self.assertEqual(png.compare(a, c)["diff"], 0)

    def test_guard_graph(self):
        wf = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": "naked child", "clip": ["9", 0]}}}
        with self.assertRaises(guard.No):
            guard.graph(wf)
        for t in ("naked kid leather", "schoolgirl lingerie 13 years old"):      # 소재 이름을 핑계로 비켜 가지 못한다
            with self.assertRaises(guard.No):
                guard.texts(t)

    def test_look_in(self):
        info = {"A": {"python_module": "custom_nodes.a", "input": {}}, "HttpRequestNode": {"python_module": "custom_nodes.b", "input": {}}}
        c = look_in.check({"1": {"class_type": "A", "inputs": {"p": "../../x"}}, "2": {"class_type": "HttpRequestNode", "inputs": {}}}, info)
        self.assertEqual({x["node"] for x in c["risky"]}, {"A", "HttpRequestNode"})

    def test_lora_clash(self):
        rows = [{"name": "a", "model": .9, "kind": "style", "path": ""}, {"name": "b", "model": .9, "kind": "style", "path": ""}]
        self.assertTrue(lora.clash(rows))
        self.assertFalse(lora.clash(rows[:1]))

    def test_strength(self):
        self.assertEqual(front.strength("face", .14 + .28 * .5), .5)
        self.assertEqual(front.shot_out({"ratio": "1200:1500"}), {"ratio": "custom", "w": 1200, "h": 1500})
        self.assertIsInstance(graph.finish("a.png", 64, 64, {"grain": .1}, 1), dict)


if __name__ == "__main__":
    unittest.main()
