# -*- coding: utf-8 -*-
"""종류 가리기: 이름 없이 파일 머리만으로. CASES 는 공개된 코드(ComfyUI model_detection)를 보고 만든 머리, heads_real.json.gz 는 진짜 파일에서 온 머리다."""
import gzip
import json
import os
import tempfile
import unittest

import base  # noqa: F401 — 집 폴더를 찾는 길을 연다
import heads
from fakes import LORA_XL, SDXL, ZIMG, gguf, st

P = "model.diffusion_model."
UNET = lambda c: {P + "input_blocks.1.1.transformer_blocks.0.attn2.to_k.weight": (320, c), "cond_stage_model.x": (1,), "first_stage_model.decoder.conv_in.weight": (512, 4, 3, 3)}      # noqa: E731
FLUX = lambda w, d, s: {f"double_blocks.{d - 1}.img_attn.qkv.weight": (w * 3, w), f"single_blocks.{s - 1}.linear1.weight": (w * 7, w), "img_in.weight": (w, 64)}      # noqa: E731
F2 = lambda w: {"double_stream_modulation_img.lin.weight": (w * 6, w), "double_blocks.0.img_attn.qkv.weight": (w * 3, w), "single_blocks.0.linear1.weight": (w * 9, w)}      # noqa: E731
WAN = lambda w, i: {"head.modulation": (1, 2, w), "patch_embedding.weight": (w, i, 1, 2, 2), "blocks.0.cross_attn.q.weight": (w, w), "blocks.0.self_attn.q.weight": (w, w)}      # noqa: E731
CASES = (
    (UNET(768), "image", "checkpoints", "SD 1.5", ""), (SDXL, "image", "checkpoints", "SDXL 계열", ""),
    ({P + "joint_blocks.0.context_block.attn.qkv.weight": (4608, 1536), "text_encoders.clip_l.x": (1,)}, "image", "checkpoints", "SD 3", ""),
    (FLUX(3072, 19, 38), "image", "diffusion_models", "Flux 1", ""), (F2(6144), "image", "diffusion_models", "Flux 2 Dev", ""), (F2(4096), "image", "diffusion_models", "Flux 2 Klein", "9b"), (F2(3072), "image", "diffusion_models", "Flux 2 Klein", "4b"),
    ({"transformer_blocks.0.img_mlp.net.0.proj.weight": (12288, 3072), "transformer_blocks.0.txt_mod.1.weight": (18432, 3072)}, "image", "diffusion_models", "Qwen-Image", ""),
    (ZIMG, "image", "diffusion_models", "Z-Image", ""), ({**FLUX(3072, 19, 38), "distilled_guidance_layer.layers.0.in_layer.weight": (5120, 5120)}, "image", "diffusion_models", "Chroma", ""),
    ({"layers.0.attention.qkv.weight": (6912, 2304), "layers.0.feed_forward.w1.weight": (9216, 2304)}, "image", "diffusion_models", "Lumina 2", ""),
    ({"caption_projection.0.linear.weight": (2560, 4096), "double_stream_blocks.0.block.attn1.to_q.weight": (2560, 2560)}, "image", "diffusion_models", "HiDream", ""),
    ({"double_layers.0.attn.w1q.weight": (3072, 3072), "text_encoders.x": (1,)}, "image", "checkpoints", "AuraFlow", ""),
    ({"blocks.0.mlp.layer1.weight": (8192, 2048), "llm_adapter.blocks.0.cross_attn.q_proj.weight": (1024, 1024)}, "image", "diffusion_models", "Anima", ""),
    (WAN(5120, 16), "video", "diffusion_models", "Wan", "t2v"), (WAN(5120, 36), "video", "diffusion_models", "Wan", "i2v"), (WAN(1536, 16), "video", "diffusion_models", "Wan", "1.3b"), (WAN(3072, 48), "video", "diffusion_models", "Wan", "5b"),
    ({**WAN(5120, 36), "img_emb.proj.0.bias": (1280,)}, "video", "diffusion_models", "Wan", "i2v21"),
    ({**FLUX(3072, 20, 40), "txt_in.individual_token_refiner.blocks.0.norm1.weight": (3072,)}, "video", "diffusion_models", "Hunyuan 영상", ""),
    ({P + "transformer_blocks.0.attn1.to_q.weight": (4096, 4096), P + "patchify_proj.weight": (4096, 128), "vae.decoder.conv_in.conv.weight": (1024, 128, 3, 3, 3)}, "video", "checkpoints", "LTX", ""),
    ({"t5_yproj.weight": (1536, 4096), "blocks.0.attn.qkv_x.weight": (9216, 3072)}, "video", "diffusion_models", "Mochi", ""),
    (LORA_XL, "lora", "loras", "SDXL 계열", ""),
    ({"lora_unet_double_blocks_19_img_attn_qkv.lora_down.weight": (16, 3072), "lora_unet_single_blocks_39_linear1.lora_down.weight": (16, 3072)}, "lora", "loras", "Hunyuan 영상", ""),
    ({"lora_unet_double_blocks_18_img_attn_qkv.lora_down.weight": (16, 3072), "lora_unet_single_blocks_37_linear1.lora_down.weight": (16, 3072)}, "lora", "loras", "Flux 1", ""),
    ({"diffusion_model.blocks.0.cross_attn.k.lora_A.weight": (32, 5120), "diffusion_model.blocks.0.cross_attn.k.lora_B.weight": (5120, 32)}, "lora", "loras", "Wan", ""),
    ({"decoder.conv_in.weight": (512, 16, 3, 3), "encoder.conv_in.weight": (128, 3, 3, 3)}, "vae", "vae", "", ""),
    ({"text_model.encoder.layers.0.self_attn.q_proj.weight": (768, 768)}, "text_encoder", "text_encoders", "", ""),
    ({"controlnet_blocks.0.weight": (3072, 3072), "controlnet_x_embedder.weight": (3072, 64)}, "controlnet", "controlnet", "", ""),
)


class Heads(unittest.TestCase):
    def test_all(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d = t.name
        for i, (keys, kind, folder, fam, sub) in enumerate(CASES):
            p = os.path.join(d, f"x{i}.safetensors")
            with open(p, "wb") as f:
                f.write(st(keys))
            t = heads.look(p)
            with self.subTest(fam=fam, kind=kind, sub=sub):
                self.assertEqual((t["kind"], t["folder"], t["family"], t["sub"], t["known"]), (kind, folder, fam, sub, True))

    def test_real(self):
        """진짜 모델 파일에서 앞부분만 읽어 온 머리(칸 이름과 크기만, 되풀이되는 층은 처음과 끝만). 이름은 주지 않는다."""
        with gzip.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "heads_real.json.gz"), "rt", encoding="utf-8") as f:
            rows = json.load(f)
        self.assertGreater(len(rows), 58)
        for r in rows:
            t = heads.tell({k: v if k == "__metadata__" else {"shape": v} for k, v in r["head"].items()}, r["info"])
            with self.subTest(r["from"]):
                self.assertEqual([t[k] for k in ("kind", "folder", "family", "sub", "whole", "known")], r["want"])

    def test_gguf(self):
        h, i = heads.parse(gguf("qwen35moe", **{"qwen35moe.context_length": 9, "qwen35moe.expert_used_count": 8}))
        self.assertEqual((heads.tell(h, i)["kind"], heads.tell(h, i)["experts"]), ("brain", 8))
        b = gguf("flux", [("double_blocks.18.img_attn.qkv.weight", (3072, 9216)), ("single_blocks.37.linear1.weight", (3072, 21504))])
        h, i = heads.parse(b)
        self.assertEqual((heads.tell(h, i)["family"], heads.tell(h, i)["folder"]), ("Flux 1", "diffusion_models"))
        h, i = heads.parse(b[:-20])      # 앞부분만 받아 도중에 끊긴 것
        self.assertEqual(heads.tell(h, i)["kind"], "image")


if __name__ == "__main__":
    unittest.main()
