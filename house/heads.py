# -*- coding: utf-8 -*-
"""파일 머리 읽기 — 이름이 아니라 파일 속(safetensors 의 칸 이름·크기, GGUF 의 적힌 정보)으로 종류와 계열을 가린다.

칸 이름 규칙의 근거: ComfyUI comfy/model_detection.py · comfy/lora.py. 이미 있는 가리개(mcp/lora_info.py)를 먼저 쓰고, 거기 없는 계열만 여기서 더한다.
"""
from __future__ import annotations

import json
import os
import re
import struct

import conf

li = conf.old("lora_info")
VIDEO = ("Wan", "LTX", "Hunyuan 영상", "Mochi", "CogVideoX", "영상")
SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
# 그 칸이 있으면 그 계열(앞에서부터)
MARKS = (
    ("LTX", r"(^|\.)patchify_proj\."),
    ("Hunyuan 영상", r"individual_token_refiner"),
    ("Flux 3", r"content_mode_blocks\."),
    ("HiDream", r"(^|\.)caption_projection\.0\.linear"),
    ("Anima", r"llm_adapter\.blocks\.\d+\.cross_attn"),
    ("Cosmos", r"(^|\.)blocks\.\d+\.mlp\.layer1\.|blocks\.block\d+\.blocks"),
    ("AuraFlow", r"(double|single)_layers\.\d+\.attn\.w[12]q"),
    ("PixArt", r"(^|\.)t_block\.1\."),
    ("Kolors", r"(^|\.)encoder_hid_proj\."),
    ("Mochi", r"(^|\.)t5_yproj\."),
    ("CogVideoX", r"(^|\.)patch_embed\.text_proj\."),
    ("SeedVR2", r"mlp\.(all|vid)\.proj_in"),
    ("Hunyuan DiT", r"(^|\.)mlp_t5\.0\."),
    ("OmniGen 2", r"time_caption_embed\."),
)
MARKS = tuple((f, re.compile(rx)) for f, rx in MARKS)
LORA_HY = re.compile(r"double_blocks[._](\d+)|single_blocks[._](\d+)|(?<!single_)transformer_blocks[._](\d+)|single_transformer_blocks[._](\d+)")


def gguf(b: bytes) -> tuple:
    """GGUF 앞부분 → (적힌 정보, 칸 이름 → 크기). 앞부분만 받아 도중에 끊겨도 읽은 데까지 돌려준다."""
    info, out, at = {}, {}, 4
    if b[:4] != b"GGUF":
        return {}, {}

    def num(f, n):
        nonlocal at
        v = struct.unpack_from("<" + f, b, at)[0]
        at += n
        return v

    def text():
        nonlocal at
        n = num("Q", 8)
        if n > 1 << 24 or at + n > len(b):
            raise EOFError
        v = b[at:at + n].decode("utf-8", "replace")
        at += n
        return v

    def val(t):
        nonlocal at
        if t == 8:
            return text()
        if t == 9:
            et, n = num("I", 4), num("Q", 8)
            if et in SIZES:
                at += SIZES[et] * n
                return n
            for _ in range(n):
                val(et)
            return n
        return num({0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}[t], SIZES[t])
    try:
        num("I", 4)
        nt, nk = num("Q", 8), num("Q", 8)
        for _ in range(min(nk, 100000)):
            k = text()
            info[k] = val(num("I", 4))
        for _ in range(min(nt, 100000)):
            k = text()
            dims = [num("Q", 8) for _ in range(min(num("I", 4), 8))]
            num("I", 4), num("Q", 8)
            out[k] = {"shape": dims[::-1]}
    except (EOFError, struct.error, KeyError):
        pass
    return info, out


def read(path) -> tuple:
    """(머리, GGUF 에 적힌 정보)."""
    try:
        with open(path, "rb") as f:
            first = f.read(4)
            if first == b"GGUF":
                f.seek(0)
                i, h = gguf(f.read(48 << 20))
                return h, i
    except OSError:
        return None, {}
    return li.read_header(path), {}


def parse(b: bytes) -> tuple:
    """받은 앞부분(바이트) → (머리, 적힌 정보)."""
    if b[:4] == b"GGUF":
        i, h = gguf(b)
        return h, i
    n = int.from_bytes(b[:8], "little")
    try:
        o = json.loads(b[8:8 + n]) if 2 <= n <= li.MAX_HEAD and len(b) >= 8 + n else None
    except ValueError:
        o = None
    return o if isinstance(o, dict) else None, {}


LLM = {"clip", "llama", "gemma", "gemma2", "gemma3", "gemma4", "mistral3", "t5", "t5encoder"}


def tell(head, info=None, name="") -> dict:
    """{kind, folder, family, sub, whole(글 해석까지 든 한 파일), known(속으로 가렸나), why}. 이름은 속이 말해 주지 않을 때만 참고."""
    info, ks = info or {}, {k: (v.get("shape") or []) for k, v in (head or {}).items() if k != "__metadata__" and isinstance(v, dict)}
    arch, meta = str(info.get("general.architecture") or "").lower(), (head or {}).get("__metadata__") or {}
    ms = conf.old("model_slot")
    if info and (any(k.endswith(".context_length") for k in info) or arch.startswith(("qwen3", "qwen2", "qwen35", "llama", "gemma", "mistral", "gpt", "phi", "glm", "deepseek"))) and arch not in ms.GGUF_ARCH:
        return {"kind": "text_encoder" if arch in ("t5", "t5encoder") else "brain", "folder": "", "family": arch, "sub": "", "whole": False, "known": True, "why": "파일에 적힌 정보", "experts": info.get(arch + ".expert_used_count"), "ctx": info.get(arch + ".context_length")}
    folder = li.folder_of(head) if ks else ""
    if info and ks and not folder:
        folder = "diffusion_models"
    text = "\n".join(ks)
    fam, why = "", "파일 속 칸 이름과 크기"
    if folder in ("", "diffusion_models", "checkpoints", "loras"):
        fam = next((f for f, rx in MARKS if any(rx.search(k) for k in ks)), "")
        if not fam and "adaln_single.emb.timestep_embedder" in text and "pos_embed.proj" in text and "patchify_proj" not in text:
            fam = "PixArt"      # diffusers 꼴(LTX 에도 adaln_single 이 있어 patchify_proj 로 가른다)
        cap = next((s for k, s in ks.items() if k.endswith("cap_embedder.1.weight") and len(s) == 2), None)
        if cap and cap[0] in (2304, 3840):      # 같은 뼈대: 폭 2304 = Lumina 2, 3840 = Z-Image
            fam = "Lumina 2" if cap[0] == 2304 else "Z-Image"
        if fam == "Cosmos" and folder == "loras" and any(2048 in s for s in ks.values()) and not re.search("(?i)cosmos", str(name) + json.dumps(meta)):
            fam = "Anima"      # Anima 는 Cosmos 2B 에서 자랐고 LoRA 가 걸리는 칸이 똑같다 — 이름이나 적힌 정보에 Cosmos 가 없으면 Anima
        mod = next((s for k, s in ks.items() if k.endswith("double_stream_modulation_img.lin.weight") and len(s) == 2), None)
        if mod:      # Flux 2: 폭 6144 = Dev, 4096 = Klein 9B, 3072 = Klein 4B
            fam = "Flux 2 Dev" if 6144 in mod else "Flux 2 Klein"
        if not fam and folder == "loras":      # Hunyuan 영상과 Flux 1 은 칸 크기가 같다 — 블록 수로 가린다
            top = [-1] * 4
            for m in LORA_HY.finditer(text):
                for i in range(4):
                    if m.group(i + 1):
                        top[i] = max(top[i], int(m.group(i + 1)))
            if li.family_of_keys(head) == "Flux 1" and (top[0] == 19 or top[1] == 39 or top[2] == 19 and top[3] == 39):
                fam = "Hunyuan 영상"
        fam = fam or (li.family_of_keys(head) if ks else "") or ms.GGUF_ARCH.get(arch, "")
        if not fam and arch == "flux":
            fam = "Flux 1"
        if fam and folder == "":
            folder = "diffusion_models"
    if not folder and re.search(r"(^|\.)(model\.0|conv_first|body\.0|model\.diffusion)\b", text) and len(ks) < 3000 and not fam and ks:
        folder = "upscale_models"
    known = bool(fam) or folder in ("vae", "text_encoders", "controlnet", "embeddings", "upscale_models")
    if not fam and folder in ("", "diffusion_models", "checkpoints", "loras"):
        for k in ("ss_base_model_version", "modelspec.architecture", "ss_sd_model_name", "baseModel"):
            fam = fam or li.family_of_text(meta.get(k) if isinstance(meta, dict) else "")
        why = "파일에 적힌 학습 정보" if fam else ""
        if not fam:
            fam, why = li.family_of_text(re.split(r"[\\/]", str(name))[-1]), "파일 이름"
    sub, dims = "", next((s for k, s in ks.items() if k.endswith("patch_embedding.weight") and len(s) >= 2), None)
    if fam == "Wan" and dims:
        inn, wide = dims[1], dims[0]
        if inn not in (16, 32, 36, 48) and wide in (16, 32, 36, 48):
            inn, wide = wide, inn
        sub = {48: "5b", 36: "i2v"}.get(inn, "t2v")
        if sub == "i2v" and "img_emb.proj" in text:
            sub = "i2v21"
        if sub == "t2v" and wide == 1536:
            sub = "1.3b"
    if fam == "PixArt":      # 앞 판(alpha)만 화면 크기·비율 칸이 따로 있고 그림을 푸는 VAE 가 다르다
        sub = "alpha" if re.search(r"aspect_ratio_embedder|csize_embedder|ar_embedder", text) else "sigma"
    if fam == "CogVideoX":
        sub = "" if "\nblocks." in "\n" + text or ".diffusion_model.blocks." in text else "diffusers"
    if fam == "Flux 2 Klein":
        sub = "9b" if any(4096 in s for s in ks.values()) else "4b" if ks else ""
    if fam == "LTX" and "audio" in text:
        sub = "av"
    whole = any(k.startswith(("text_encoders.", "cond_stage_model.", "conditioner.")) for k in ks)
    if folder == "checkpoints" and not whole and fam not in ("SDXL 계열", "SD 1.5", "SD 2", "SD 3", "LTX", ""):
        folder = "diffusion_models"      # 글 해석이 안 든 파일은 본체 자리에 두어야 그림 엔진이 읽는다
    kind = {"loras": "lora", "vae": "vae", "text_encoders": "text_encoder", "controlnet": "controlnet", "embeddings": "embedding", "upscale_models": "upscale"}.get(folder) or \
        ("video" if fam in VIDEO else "upscale" if fam == "SeedVR2" else "image" if folder else "")
    return {"kind": kind, "folder": folder, "family": fam, "sub": sub, "whole": whole, "known": known, "why": why if fam else "", "experts": None}


_memo: dict = {}


def look(path) -> dict:
    """이 PC 의 파일 하나. 바뀌기 전에는 다시 읽지 않는다."""
    try:
        s = os.stat(path)
    except OSError:
        return tell(None, None, path)
    k = (path, s.st_mtime_ns, s.st_size)
    if k not in _memo:
        if len(_memo) > 4000:
            _memo.clear()
        h, i = read(path)
        _memo[k] = tell(h, i, path)
    return _memo[k]


def fits(lora: str, model: str):
    """LoRA 와 모델의 계열이 맞나 True · False · 모름 None."""
    if {lora, model} == {"Cosmos", "Anima"}:      # Anima 는 Cosmos 를 바탕으로 만든 것이라 LoRA 속만으로는 갈라지지 않는다
        return None
    return li.fits(lora or li.UNKNOWN, model or li.UNKNOWN)
