# -*- coding: utf-8 -*-
"""결정 46 「그림 모델 · 영상 모델」 칸 — 모델 폴더에 있는 것을 그대로 읽어 다 보여 주고, 고르신 모델에 맞는 흐름·크기·단계를 맞춘다.

- 목록은 폴더와 그림 엔진이 알려 주는 이름 그대로다. 이름으로 걸러 내거나 못 끼우게 하는 목록은 없다(아동 표시는 앞부터 있던 comfy_image.Shelf.model_list 가 그대로 거른다).
- 계열은 파일 머리의 칸 이름·크기(safetensors · gguf)로, 모르면 이름으로 안다. 맞는 흐름이 없어도 목록에서 빼지 않고 까닭 한 줄만 적는다.
- 흐름 값은 ComfyUI 공식 흐름 묶음(comfyui-workflow-templates-json 0.1.168)의 값: Z-Image · Flux 1 · Flux 2 Klein · Qwen-Image · Chroma · SD 3.5 · Lumina 2. SDXL·SD 1.5 는 앱에 있던 image_flow.ckpt_flow.
- 결정 56: 함께 있어야 하는 파일이 없으면 무엇이 없는지 모두 모아 말하고(Need.lack — 받는 곳은 model_parts.json), 폴더가 달라도 스스로 찾아 쓴다(lend — 같은 디스크의 하드 링크, 원본은 그대로).
  새 계열의 노드·값은 같은 묶음의 흐름에서 그대로(괄호는 흐름 이름): Krea 2 turbo(image_krea2_turbo_t2i) · Anima(image_anima_base_v1) · ERNIE-Image(image_ernie_image · _turbo) · Flux 3 Klein(image_flux3_klein_t2i · _distilled_t2i) ·
  Qwen-Image 2.1(image_qwen_image_2_1_t2i · _turbo_t2i) · HiDream I1(hidream_i1_full · _dev · _fast) · HiDream O1(image_hidream_o1 · _dev) · Chroma Radiance(image_chroma1_radiance_text_to_image) · Ovis(image_ovis_text_to_image) · LongCat(image_longcat_text_to_image) · OmniGen 2(image_omnigen2_t2i).
  나뉜 파일의 짝은 ComfyUI v0.49.0 nodes.py · nodes_sd3.py 의 설명 그대로(sd3: clip-l, clip-g, t5 · sdxl: clip-l, clip-g · sd: clip-l · lumina2: gemma 2 2B). 칸 이름으로 계열 알아보기는 comfy/model_detection.py.
- 「알아서」 는 정해 둔 한 모델이 아니다. 폴더에 있고 지금 그릴 수 있는 것 가운데 부탁(사람·글자·만화풍·빨리)에 맞는 것을 고른다(choose).
"""
from __future__ import annotations

import json
import os
import re
import struct

import child_mark
import image_flow
import lora_info
from flux2_pick import TE_RX, VAE_RX, pick_text_encoder, pick_vae  # noqa: F401

DIRS = ("diffusion_models", "unet", "checkpoints")
FILE_RX = re.compile(r"(?i)\.(safetensors|sft|gguf|ckpt|pt)$")
NO_FLOW = "이 앱에서는 아직 못 쓰는 모델입니다"
LACK = "같이 쓰는 파일이 없습니다: "
VIDEO_FAMS = ("Wan", "LTX", "Hunyuan 영상", "영상")
_VIDEO_NAME = re.compile(r"(?i)hunyuan[\W_]*video|mochi|cogvideo|cosmos|skyreels|framepack|(?<![a-z])(?:i2v|t2v|ti2v|v2v|flf2v|s2v)(?![a-z])|animate[\W_]*diff|(?<![a-z])video(?![a-z])|seedvr")
GGUF_ARCH = {"sdxl": "SDXL 계열", "sd1": "SD 1.5", "sd3": "SD 3", "qwen_image": "Qwen-Image", "hidream": "HiDream I1", "wan": "Wan", "ltxv": "LTX", "hyvid": "Hunyuan 영상", "lumina2": ""}
_seen: dict = {}


def stem(name) -> str:
    return FILE_RX.sub("", re.split(r"[\\/]", str(name))[-1])


# ---------------------------------------------------------------- 파일 머리
def gguf_head(path) -> tuple:
    """(general.architecture, 칸 이름 → {shape}). 앞부분만 읽는다. 못 읽으면 ("", {})."""
    size = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"GGUF":
                return "", {}
            u32 = lambda: struct.unpack("<I", f.read(4))[0]      # noqa: E731
            u64 = lambda: struct.unpack("<Q", f.read(8))[0]      # noqa: E731

            def text():
                n = u64()
                if n > 1 << 24:
                    raise ValueError("gguf")
                return f.read(n).decode("utf-8", "replace")

            def skip(t):
                if t == 8:
                    return text()
                if t == 9:
                    et, n = u32(), u64()
                    if n > 1 << 24:
                        raise ValueError("gguf")
                    if et in size:
                        f.seek(size[et] * n, 1)
                    else:
                        for _ in range(n):
                            skip(et)
                    return None
                f.seek(size[t], 1)
                return None
            u32()
            nt, nk, arch, out = u64(), u64(), "", {}
            if nt > 100000 or nk > 100000:
                return "", {}
            for _ in range(nk):
                k = text()
                v = skip(u32())
                if k == "general.architecture":
                    arch = str(v or "").lower()
            for _ in range(nt):
                k, nd = text(), u32()
                shape = [u64() for _ in range(min(nd, 8))]
                u32(), u64()
                out[k] = {"shape": shape[::-1]}
            return arch, out
    except (OSError, ValueError, KeyError, struct.error, MemoryError):
        return "", {}


_PRE = re.compile(r"^(?:model\.diffusion_model\.|diffusion_model\.|model\.|net\.)")
_SIGN = (("content_mode_blocks.image.0.attn_out.weight", "Flux 3"), ("caption_projection.0.linear.weight", "HiDream I1"), ("t_embedder1.mlp.0.weight", "HiDream O1"), ("llm_adapter.blocks.0.cross_attn.q_proj.weight", "Anima"),
         ("txtfusion.projector.weight", "Krea 2"), ("layers.0.mlp.linear_fc2.weight", "ERNIE-Image"), ("time_caption_embed.timestep_embedder.linear_1.bias", "OmniGen 2"), ("txt_in.text_norm.weight", "Qwen-Image 2.1"),
         ("embed_image_indicator.weight", "Ideogram 4"), ("double_stream_layers.0.img_instruct_attn.processor.img_to_q.weight", "Boogu"), ("visual_transformer_blocks.0.cross_attention.key_norm.weight", "Kandinsky 5"), ("shared_block_modulation.weight", "MOSS-Image"),
         ("t_block.1.weight", "PixArt"), ("double_layers.0.attn.w1q.weight", "AuraFlow"), ("blocks.0.mlp.layer1.weight", "Cosmos"))
_NAME = tuple((f, re.compile("(?i)" + rx)) for f, rx in (("Krea 2", r"(?<![a-z])krea[\W_]*2"), ("ERNIE-Image", r"ernie[\W_]*image"), ("HiDream O1", r"hidream[\W_]*o1"), ("HiDream I1", r"hidream"), ("Ovis", r"ovis[\W_]*image"), ("LongCat", r"longcat[\W_]*image"),
                                                         ("OmniGen 2", r"omnigen[\W_]*2"), ("Anima", r"(?<![a-z])anima(?![a-z])"), ("Ideogram 4", r"ideogram[\W_]*4")))
_QWEN21 = re.compile(r"(?i)qwen[\W_]*image[\W_]*2[\W_]*[1-9](?!\d)")


def sign(head) -> str:
    """본체의 칸 이름으로 본 계열(ComfyUI 의 model_detection 과 같은 표시). lora_info 가 비슷한 다른 계열로 보던 것(Lumina 2 → Z-Image, Anima → Wan, Ovis · LongCat → Flux 1)을 먼저 가른다. 모르면 빈 글."""
    m = {_PRE.sub("", k, count=1): (v.get("shape") or []) for k, v in (head or {}).items() if k != "__metadata__" and isinstance(v, dict)}
    if any(k.startswith("txt_in.individual_token_refiner.") for k in m):
        return "Hunyuan 이미지" if len(m.get("img_in.proj.weight") or []) == 4 else "Hunyuan 영상"
    if any(k.startswith("double_blocks.0.img_attn.norm.key_norm.") for k in m):
        t = (m.get("txt_in.weight") or [0, 0]) + [0, 0]
        if "double_stream_modulation_img.lin.weight" in m:
            return {6144: "Flux 2 Dev", 4096: "Flux 2 Klein", 3072: "Flux 2 Klein"}.get(t[0], "Flux 2")
        if any(k.startswith("distilled_guidance_layer.") for k in m):
            return "Chroma Radiance" if any(k.startswith("nerf_blocks.") for k in m) else "Chroma"
        if "double_blocks.0.img_mlp.gate_proj.weight" in m and any(k.startswith("txt_norm.") for k in m):
            return "Ovis"
        return "LongCat" if t[1] == 3584 and "vector_in.in_layer.weight" not in m else ""
    if "noise_refiner.0.attention.k_norm.weight" in m and "cap_embedder.1.weight" in m:
        return {2304: "Lumina 2", 3840: "Z-Image"}.get((m["cap_embedder.1.weight"] or [0])[0], "")
    return next((f for k, f in _SIGN if k in m), "")


def look(name, path="") -> dict:
    """{family, sub, size, head}. sub = 같은 계열 안의 갈래(t2v · parts). 파일이 바뀌기 전에는 다시 읽지 않는다."""
    key = (name, path)
    try:
        s = os.stat(path) if path else None
        key += (s.st_mtime_ns, s.st_size) if s else ()
    except OSError:
        s = None
    if key in _seen:
        return _seen[key]
    n, arch, head = stem(name), "", None
    if path:
        if path.lower().endswith(".gguf"):
            arch, head = gguf_head(path)
        else:
            head = lora_info.read_header(path)
    ks = [k for k in head or {} if k != "__metadata__"]
    fam, by_name = sign(head) if ks else "", lora_info.family_of_text(n)
    if fam:
        pass
    elif re.search(r"(?i)hunyuan[\W_]*video|framepack", n) or any("individual_token_refiner" in k for k in ks):
        fam = "Hunyuan 영상"
    elif re.search(r"(?i)flux[\W_]*\.?3(?![\W_]*\d)", n):
        fam = "Flux 3"
    elif re.search(r"(?i)lumina|neta[\W_]*yume", n):
        fam = "Lumina 2"
    else:
        fam = (lora_info.family_of_keys(head) if ks else "") or GGUF_ARCH.get(arch, "") or next((f for f, rx in _NAME if rx.search(n)), "") or by_name
        if fam.startswith("Flux 2") and by_name.startswith("Flux 2") and by_name != "Flux 2":
            fam = by_name
    if ks and lora_info.folder_of(head) == "loras":
        fam = "LoRA"
    if fam == "Qwen-Image" and _QWEN21.search(n):
        fam = "Qwen-Image 2.1"
    if _VIDEO_NAME.search(n) and fam != "LoRA" and fam not in VIDEO_FAMS:
        fam = "영상"
    sub = ""
    if fam == "Wan":
        dim = next(((head or {})[k].get("shape") for k in ks if k.endswith("patch_embedding.weight")), None)
        sub = ("i2v" if 36 in dim[:2] else "t2v" if 16 in dim[:2] else "etc") if dim and len(dim) >= 2 else "t2v" if re.search(r"(?i)(?<![a-z])t2v", n) else ""
    out = {"family": fam or lora_info.UNKNOWN, "sub": sub, "size": s.st_size if s else None,
           "te": any(k.startswith(("text_encoders.", "cond_stage_model.", "conditioner.")) for k in ks) if ks else None,
           "vae": any(k.startswith(("first_stage_model.", "vae.")) for k in ks) if ks else None}
    if len(_seen) > 4000:
        _seen.clear()
    _seen[key] = out
    return out


# ---------------------------------------------------------------- 함께 쓰는 파일(글 해석·VAE)
def _part(names, rx, no=None):
    hits = [n for n in names if not str(n).lower().endswith(".gguf") and re.search(rx, stem(n)) and not (no and re.search(no, stem(n)))]
    return sorted(hits)[0] if hits else None


class Need(Exception):
    """맞는 흐름이나 함께 쓰는 파일이 없다 — 까닭 한 줄. lack = 없는 파일의 열쇠(model_parts.json) · node = 그림 엔진에 깔아야 하는 부품."""

    def __init__(self, text, lack=(), node=""):
        super().__init__(text)
        self.lack, self.node = list(lack), node


_parts: dict = {}


def parts() -> dict:
    if not _parts:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_parts.json"), "r", encoding="utf-8") as h:
            _parts.update({p["key"]: p for p in json.load(h)["parts"]})
    return _parts


def short(ko) -> str:
    """「글 해석(t5xxl)」 → 「t5xxl」."""
    m = re.search(r"\((.+)\)$", ko)
    return m.group(1) if m else ko


def part_row(key) -> dict:
    """없는 파일 하나 → 화면과 받기에 쓸 것."""
    p = parts()[key]
    name = p.get("name") or p["path"].rsplit("/", 1)[-1]
    return {"key": key, "label": short(p["ko"]), "file": name, "folder": p["folder"], "size": p["bytes"], "sha256": p["sha256"], "url": f"https://huggingface.co/{p['repo']}/resolve/{p['revision']}/{p['path']}", "page": "https://huggingface.co/" + p["repo"], "gated": bool(p.get("gated"))}


HOMES = {"text_encoders": ("text_encoders", "clip"), "vae": ("vae",)}
FAR = ("text_encoders", "clip", "vae", "checkpoints", "diffusion_models", "unet")      # 제자리에 없을 때 더 찾아보는 폴더


def _match(p, far=False):
    if p["key"] == "mistral":
        if far:      # flux2_pick 의 규칙은 글 해석 폴더 안에서만 맞다(본체 이름의 safetensors 속 「te」 에도 걸린다)
            return lambda names: _part(names, r"(?i)mistral.*(?:flux|3[\W_]*small)")
        return lambda names: pick_text_encoder([n for n in names if not str(n).lower().endswith(".gguf")])
    if p["key"] == "flux2_vae":      # small_decoder = 같은 자리에 쓰는 공식 파일(image_flux2_text_to_image)
        return lambda names: pick_vae(names) or _part(names, r"(?i)^full_encoder_small_decoder$")
    return lambda names: _part(names, p["rx"], p.get("no"))


SAME = {"diffusion_models": ("diffusion_models", "unet"), "unet": ("unet", "diffusion_models"), "text_encoders": ("text_encoders", "clip"), "clip": ("clip", "text_encoders")}      # 엔진이 한 목록으로 말하는 두 폴더


def where(path_of, folder, name) -> str:
    """목록에 있던 이름 → 이 PC 의 경로. 엔진은 unet 에 있는 것도 diffusion_models 라고 말한다."""
    return next((p for p in (path_of(f, name) for f in SAME.get(folder, (folder,))) if p), "")


def lend(models_dir, path, name, home) -> str:
    """다른 폴더에 있는 파일(path)을 엔진이 읽는 폴더 home 에도 보이게 한다 — 같은 디스크의 하드 링크(공간 0, 원본은 그대로). 엔진은 물을 때마다 폴더를 다시 읽어 껐다 켤 일이 없다. 돌려줌: 못 했으면 까닭."""
    bits = [x for x in re.split(r"[\\/]", str(name)) if x]
    if not models_dir or not path or not bits or ".." in bits or ":" in str(name):
        return "이 PC 에서 파일 자리를 알 수 없습니다"
    a, b = path, os.path.join(models_dir, home, *bits)
    try:
        if os.path.exists(b):
            return "" if os.path.samefile(a, b) else f"{home} 폴더에 이름은 같고 내용이 다른 파일이 있어 이어 쓰지 못했습니다"
        os.makedirs(os.path.dirname(b), exist_ok=True)
        try:
            os.link(a, b)
        except OSError:
            os.symlink(os.path.abspath(a), b)      # 다른 드라이브면 바로 가기로
        return ""
    except OSError:
        return "다른 드라이브에 있는 파일이라 앱이 이어 쓰지 못했습니다"


def _loader(name, folder):
    if str(name).lower().endswith(".gguf"):
        return {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": name}}
    return {"class_type": "UNETLoader", "inputs": {"unet_name": name, "weight_dtype": "default"}}


NEG = "lowres, blurry, deformed hands, watermark, text"
_FAST = re.compile(r"(?i)lightning|turbo|hyper|schnell|(?<![a-z])lcm(?![a-z])|dmd|distill|rapid|(?<!\d)([48])[\W_]*steps?")


def flux2_dev(e, need, one) -> dict:
    """Flux 2 Dev — 7·8판 흐름 틀 그대로, 파일 이름만 고르신 것으로."""
    name = e["name"]
    fills = {"{{UNET}}": name, "{{CKPT}}": name}
    if one:
        f = "comfy_workflow.flux2_dev_ckpt.json"
    else:
        f = "comfy_workflow.flux2_dev_gguf.json" if name.lower().endswith(".gguf") else "comfy_workflow.flux2_dev.json"
        fills.update({"{{CLIP}}": need("mistral"), "{{VAE}}": need("flux2_vae")})
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), f), "r", encoding="utf-8") as h:
        wf = {k: v for k, v in json.load(h).items() if not k.startswith("_")}

    def put(o):
        return {k: put(v) for k, v in o.items()} if isinstance(o, dict) else [put(v) for v in o] if isinstance(o, list) else fills.get(o, o) if isinstance(o, str) else o
    return put(wf)


def inside(e) -> tuple:
    """(글 해석이 들었나, VAE 가 들었나, 엔진이 읽는 폴더). 머리를 못 읽은 파일은 놓인 폴더로 짐작한다."""
    full = e["folder"] == "checkpoints" or e["name"].lower().endswith((".ckpt", ".pt"))
    if e["name"].lower().endswith(".gguf"):
        te = vae = False
    elif e["family"] == "HiDream O1":      # 한 파일이 모두인 모델
        te = vae = True
    else:
        te, vae = (full if e.get(k) is None else e[k] for k in ("te", "vae"))
        if e["family"] not in ("SDXL 계열", "SD 1.5"):
            vae = vae or te and e["folder"] == "checkpoints"
    return te, vae, "checkpoints" if te or vae else "diffusion_models"


def flow(e, have, mark, links=None, path_of=None) -> dict:
    """목록의 한 줄(e) → ComfyUI 흐름. have(폴더) → 이름들. 못 짜면 Need(까닭). links 를 주면 다른 폴더에 있어 이어야 할 파일을 (있는 폴더, 이름, 쓸 폴더) 로 담는다. path_of(폴더, 이름) → 이 PC 의 경로(다른 폴더에서 찾은 것이 정말 그 파일인지 머리를 본다)."""
    name, fam, folder = e["name"], e["family"], e["folder"]
    n, lack, links = stem(name), [], [] if links is None else links
    m = _FAST.search(n)
    quick = bool(m)
    steps4 = 4 if re.search(r"(?i)schnell|(?<!\d)4[\W_]*steps?", n) else 8

    def need(key):
        """함께 쓰는 파일의 이름 — 제 폴더에 없으면 다른 모델 폴더에서 찾아 잇고, 어디에도 없으면 모아 둔다."""
        p = parts()[key]
        hit = _match(p)([x for d in HOMES[p["folder"]] for x in have(d)])
        for d in FAR if not hit else ():
            hit = d not in HOMES[p["folder"]] and _match(p, True)([x for x in have(d) if other_kind(d, x, p["folder"])])
            if hit:
                links.append((d, hit, p["folder"]))
                break
        if not hit:
            lack.append(key)
        return hit or ""

    def other_kind(d, x, want):
        """이름만 비슷한 모델 본체(「…incl_clips_t5xxl…」)를 글 해석 파일로 잇지 않게."""
        q = where(path_of, d, x) if path_of else ""
        return lora_info.folder_of(lora_info.read_header(q)) in ("", want) if q else True

    def done(wf):
        if lack:
            raise Need(LACK + " · ".join(short(parts()[k]["ko"]) for k in lack), lack)
        return wf
    if fam == "LoRA":
        raise Need("LoRA는 단독 실행할 수 없습니다. 같은 계열의 기본 모델을 고르고 LoRA로 추가해 주세요")
    if fam == lora_info.UNKNOWN:
        raise Need(NO_FLOW + ". 어떤 모델인지 알 수 없는 파일이니 목록의 다른 모델을 골라 주세요")
    te, vae, home = inside(e)
    if home != folder:
        links.append((folder, name, home))
    if fam in ("Flux 2 Dev", "Flux 2"):
        return done(flux2_dev(e, need, te))
    if fam in ("SDXL 계열", "SD 1.5", "SD 2") and te:
        wf = image_flow.ckpt_flow(name, fam, mark)
        if not vae and fam in ("SDXL 계열", "SD 1.5"):
            decoder = need("sdxl_vae" if fam == "SDXL 계열" else "sd15_vae")
            wf["9"] = {"class_type": "VAELoader", "inputs": {"vae_name": decoder}}
            wf["6"]["inputs"]["vae"] = ["9", 0]
        if quick:      # 적은 단계로 줄여 만든 모델 — 보통 값으로 그리면 타 버린다
            wf["5"]["inputs"].update(steps=steps4, cfg=1.5 if steps4 == 8 else 1, sampler_name="euler", scheduler="sgm_uniform")
        return done(wf)
    wf = {"4": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
          "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": "cs", "images": ["6", 0]}}}
    k = {"seed": "{{SEED}}", "denoise": 1, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "sampler_name": "euler", "scheduler": "simple"}
    zero = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}}

    def node(i, cls, **inputs):
        wf[i] = {"class_type": cls, "inputs": inputs}
        return [i, 0]

    def enc(t, clip):
        return {"class_type": "CLIPTextEncode", "inputs": {"text": t, "clip": clip}}

    def shift(v, cls="ModelSamplingAuraFlow"):
        k["model"] = node("10", cls, model=["1", 0], shift=v)
    clip, v = ["1", 1] if te else ["8", 0], ["1", 2] if vae else ["9", 0]
    wf["1"] = {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": name}} if home == "checkpoints" else _loader(name, folder)

    def files(names, ctype, vname):
        """글 해석(하나 · 둘 · 셋 · 넷)과 VAE — 모델 파일 안에 든 것은 따로 열지 않는다."""
        if not te:
            got = [need(x) for x in names]
            many = {f"clip_name{i}": x for i, x in enumerate(got, 1)}
            if len(got) == 1:
                node("8", "CLIPLoader", clip_name=got[0], type=ctype, device="default")
            elif len(got) == 2:
                node("8", "DualCLIPLoader", **many, type=ctype, device="default")
            else:
                node("8", {3: "TripleCLIPLoader", 4: "QuadrupleCLIPLoader"}[len(got)], **many)
        if not vae:
            node("9", "VAELoader", vae_name=need(vname))

    def custom(guider, sigmas, latent="4"):
        """KSampler 대신 갈래마다 다른 뽑기(guider · sigmas 가 따로인 흐름)."""
        node("11", "RandomNoise", noise_seed="{{SEED}}")
        node("12", "KSamplerSelect", sampler_name="euler")
        node("5", "SamplerCustomAdvanced", noise=["11", 0], guider=guider, sampler=["12", 0], sigmas=sigmas, latent_image=[latent, 0])
        node("6", "VAEDecode", samples=["5", 0], vae=v)
        return done(wf)
    if fam == "Z-Image":
        files(["qwen3_4b"], "lumina2", "ae")
        shift(3)
        base = not quick and bool(re.search(r"(?i)(?<![a-z])base(?![a-z])|z[\W_]*image(?:[\W_]*(?:bf16|fp16|fp8|int8|q\d).*)?$", n))
        k.update(steps=25 if base else 8, cfg=4 if base else 1, sampler_name="res_multistep")
        neg = enc("", clip) if base else zero
    elif fam == "Flux 1":
        files(["clip_l", "t5xxl"], "flux", "ae")
        k.update(steps=steps4 if quick else 20, cfg=1)
        if not re.search(r"(?i)schnell", n):
            k["positive"] = node("10", "FluxGuidance", conditioning=["2", 0], guidance=3.5)
        neg = zero
    elif fam == "Qwen-Image":
        files(["qwen25vl"], "qwen_image", "qwen_vae")
        shift(3.1)
        k.update(steps=steps4 if quick else 50 if "2512" in n else 20, cfg=1 if quick else 4)
        neg = zero if quick else enc("", clip)
    elif fam == "Qwen-Image 2.1":
        files(["qwen3vl_8b"], "qwen_image", "qwen21_vae")
        wf["4"]["class_type"] = "EmptyLatentImage"
        node("2", "TextEncodeQwenImage21", clip=clip, prompt=mark, negative_prompt="", resolution=1024)
        node("10", "QwenImage21Cache", model=["1", 0], device="auto", dtype="default")
        if quick:
            node("3", "CFGGuider", model=["10", 0], positive=["2", 0], negative=["2", 1], cfg=1)
            return custom(["3", 0], node("13", "ManualSigmas", sigmas="1.0, 0.978453, 0.95418, 0.926626, 0.89508, 0.845148, 0.704534, 0.414568, 0"))
        k.update(model=["10", 0], negative=["2", 1], steps=25, cfg=1)
        node("5", "KSampler", **k)
        node("6", "VAEDecode", samples=["5", 0], vae=v)
        return done(wf)
    elif fam == "Chroma":
        files(["t5xxl"], "chroma", "ae")
        shift(1)
        k.update(steps=steps4 if quick else 26, cfg=1 if quick else 3.5, scheduler="beta")
        neg = enc("low quality, blurry, watermark, text", clip)
    elif fam == "Chroma Radiance":
        if not te:
            node("8", "CLIPLoader", clip_name=need("t5xxl"), type="chroma", device="default")
        clip = node("14", "T5TokenizerOptions", clip=clip, min_padding=0, min_length=0)
        v = node("9", "VAELoader", vae_name="pixel_space")      # 파일이 아니라 엔진 안에 든 것
        node("4", "EmptyChromaRadianceLatentImage", width=1024, height=1024, batch_size=1)
        node("15", "ChromaRadianceOptions", model=["1", 0], preserve_wrapper=True, start_sigma=1, end_sigma=0, nerf_tile_size=-1, force_sequential_txt_ids=False)
        node("16", "ModelSamplingAuraFlow", model=["15", 0], shift=1)
        wf["2"], wf["3"] = enc(mark, clip), enc("This low quality greyscale unfinished sketch is inaccurate and flawed. The image is very blurred and lacks detail with excessive chromatic aberrations and artifacts. The image is overly saturated with excessive bloom.", clip)
        return custom(node("10", "CFGGuider", model=["16", 0], positive=["2", 0], negative=["3", 0], cfg=3.5), node("13", "BetaSamplingScheduler", model=["16", 0], steps=30, alpha=0.4, beta=0.4))
    elif fam == "SD 3":
        files(["clip_l", "clip_g", "t5xxl"], "sd3", "sd3_vae")
        k.update(steps=steps4 if quick else 20, cfg=1 if quick else 4, scheduler="sgm_uniform")
        neg = enc("", clip)
    elif fam in ("SDXL 계열", "SD 1.5"):      # 본체만 든 파일(글 해석과 VAE 는 따로). 뽑는 값은 한 파일짜리와 같다
        xl = fam != "SD 1.5"
        files(["clip_l", "clip_g"] if xl else ["clip_l"], "sdxl" if xl else "stable_diffusion", "sdxl_vae" if xl else "sd15_vae")
        side = 1024 if xl else 512
        node("4", "EmptyLatentImage", width=side, height=side, batch_size=1)
        k.update(steps=steps4 if quick else 28, cfg=(1.5 if steps4 == 8 else 1) if quick else 6, sampler_name="euler" if quick else "dpmpp_2m", scheduler="sgm_uniform" if quick else "karras")
        neg = enc(NEG, clip)
    elif fam == "Lumina 2":
        files(["gemma2"], "lumina2", "ae")
        shift(4)
        k.update(steps=30, cfg=4, sampler_name="res_multistep")
        neg = enc("blurry, worst quality, low quality, watermark, text", clip)
    elif fam == "Flux 2 Klein":
        big = re.search(r"(?i)9b", n) or not re.search(r"(?i)4b", n) and (e.get("size") or 0) > 12 * 1024 ** 3
        base = bool(re.search(r"(?i)(?<![a-z])base(?![a-z])", n))
        files(["qwen3_8b" if big else "qwen3_4b"], "flux2", "flux2_vae")
        wf["4"]["class_type"] = "EmptyFlux2LatentImage"
        wf["3"] = enc("", clip) if base else zero
        wf["2"] = enc(mark, clip)
        return custom(node("10", "CFGGuider", model=["1", 0], positive=["2", 0], negative=["3", 0], cfg=5 if base else 1), node("13", "Flux2Scheduler", steps=20 if base else 4, width=1024, height=1024))
    elif fam == "Flux 3":
        base = bool(re.search(r"(?i)(?<![a-z])base(?![a-z])", n))
        files(["qwen3vl_4b"], "flux3", "flux2_vae")
        wf["4"]["class_type"] = "EmptyFlux2LatentImage"
        k.update(steps=50 if base else 16, cfg=3.5 if base else 1)
        neg = enc("", clip)
    elif fam == "Krea 2" and not re.search(r"(?i)raw", n):
        files(["qwen3vl_4b"], "krea2", "qwen_vae")
        wf["4"]["class_type"] = "EmptyLatentImage"
        k.update(steps=8, cfg=1)
        neg = zero
    elif fam == "Anima":
        files(["qwen3_06b"], "stable_diffusion", "qwen_vae")
        wf["4"]["class_type"] = "EmptyLatentImage"
        k.update(steps=8 if quick else 30, cfg=1 if quick else 4)
        neg = enc("worst quality, low quality, score_1, score_2, score_3, blurry, jpeg artifacts, sepia", clip)
    elif fam == "ERNIE-Image":
        files(["ministral"], "flux2", "flux2_vae")
        wf["4"]["class_type"] = "EmptyFlux2LatentImage"
        k.update(steps=8 if quick else 20, cfg=1 if quick else 4)
        neg = zero if quick else enc("", clip)
    elif fam == "Ovis":
        files(["ovis25"], "ovis", "ae")
        shift(3)
        k.update(steps=20, cfg=5)
        neg = enc("", clip)
    elif fam == "LongCat":
        files(["qwen25vl"], "longcat_image", "ae")
        k.update(model=node("10", "CFGNorm", model=["1", 0], strength=1, pre_cfg=False), positive=node("11", "FluxGuidance", conditioning=["2", 0], guidance=4), negative=node("12", "FluxGuidance", conditioning=["3", 0], guidance=4), steps=20, cfg=4)
        neg = enc("blurry, low resolution, oversaturated, harsh lighting, messy composition, distorted face, extra fingers, bad anatomy, cheap jewelry, plastic texture, cartoon, illustration, anime, watermark, text, logo", clip)
    elif fam == "OmniGen 2":
        files(["qwen25vl_3b"], "omnigen2", "ae")
        wf["2"], wf["3"] = enc(mark, clip), enc("blurry, low quality, distorted, ugly, bad anatomy, deformed, poorly drawn", clip)
        return custom(node("10", "DualCFGGuider", model=["1", 0], cond1=["2", 0], cond2=["3", 0], negative=["3", 0], cfg_conds=5, cfg_cond2_negative=2, style="regular"), node("13", "BasicScheduler", model=["1", 0], scheduler="simple", steps=20, denoise=1))
    elif fam == "HiDream I1":
        files(["clip_l_hidream", "clip_g_hidream", "t5xxl", "llama31"], "", "ae")
        dev, fast = bool(re.search(r"(?i)(?<![a-z])dev(?![a-z])", n)), bool(re.search(r"(?i)(?<![a-z])fast(?![a-z])", n))
        shift(6 if dev else 3, "ModelSamplingSD3")
        k.update(steps=28 if dev else 16 if fast else 50, cfg=1 if dev or fast else 5, sampler_name="lcm" if dev or fast else "uni_pc", scheduler="normal" if dev or fast else "simple")
        neg = enc("bad ugly jpeg artifacts", clip)
    elif fam == "HiDream O1":
        dev = bool(re.search(r"(?i)(?<![a-z])dev(?![a-z])", n))
        node("4", "EmptyHiDreamO1LatentImage", width=2048, height=2048, batch_size=1)
        wf["2"], wf["3"] = enc(mark, clip), enc("", clip)
        m1 = node("10", "ModelNoiseScale", model=["1", 0], noise_scale=7.6 if dev else 8)
        node("13", "BasicScheduler", model=m1, scheduler="normal", steps=28 if dev else 40, denoise=1)
        if dev:
            node("12", "SamplerLCM", s_noise=1, s_noise_end=1, noise_clip_std=2.5)
        else:
            m1 = node("11", "HiDreamO1PatchSeamSmoothing", model=m1, start_percent=0.8, end_percent=1, pattern="single_shift", passes="ramp_2_4", blend="median", strength=1)
            node("12", "KSamplerSelect", sampler_name="dpmpp_2m_sde_gpu")
        node("5", "SamplerCustom", model=m1, add_noise=True, noise_seed="{{SEED}}", cfg=1 if dev else 5, positive=["2", 0], negative=["3", 0], sampler=["12", 0], sigmas=["13", 0], latent_image=["4", 0])
        node("6", "VAEDecode", samples=["5", 0], vae=v)
        return wf
    else:
        raise Need(NO_FLOW + (". Krea 2 는 이름에 turbo 가 든 것을 골라 주세요" if fam == "Krea 2" else f"({fam}). 목록의 다른 모델을 골라 주세요"))
    wf["2"], wf["3"] = enc(mark, clip), neg
    wf["5"] = {"class_type": "KSampler", "inputs": k}
    wf["6"] = {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": v}}
    return done(wf)


LOADS = {"unet_name": "diffusion_models", "ckpt_name": "checkpoints", "vae_name": "vae", "clip_name": "text_encoders", "clip_name1": "text_encoders", "clip_name2": "text_encoders", "clip_name3": "text_encoders", "clip_name4": "text_encoders"}
NODE_KO = {"UnetLoaderGGUF": "GGUF 모델을 여는 부품이 그림 엔진에 없습니다"}


def exact(wf, have) -> dict:
    """여는 이름을 엔진 목록의 글자 그대로로(윈도우의 하위 폴더는 엔진이 \\ 로 적는다)."""
    for nd in wf.values():
        for x, d in LOADS.items():
            v = nd["inputs"].get(x)
            if isinstance(v, str):
                nd["inputs"][x] = next((y for f in {"text_encoders": ("text_encoders", "clip"), "diffusion_models": ("diffusion_models", "unet")}.get(d, (d,)) for y in have(f) if str(y).replace("\\", "/").lower() == v.replace("\\", "/").lower()), v)
    return wf


def refused(wf, ask, files=True) -> Need | None:
    """이 흐름을 엔진이 받을까 — 노드가 다 있나, 여는 파일과 고른 값이 엔진 목록에 있나(그리지는 않는다). files=False 면 여는 파일 이름은 보지 않는다(다른 폴더에 있어 아직 잇지 않은 것). ask(노드) → 엔진이 말한 그 노드의 정보, 그런 노드가 없으면 None, 엔진이 대답하지 않으면 OSError."""
    infos = {c: ask(c) for c in dict.fromkeys(nd["class_type"] for nd in wf.values())}
    miss = [c for c, i in infos.items() if i is None]
    if miss:
        return Need(NODE_KO.get(miss[0]) or f"그림 엔진이 옛 판이라 이 모델에 쓰는 부품({', '.join(miss[:3])})이 없습니다. 그림 엔진을 새 판으로 올리셔야 합니다", node="gguf" if "UnetLoaderGGUF" in miss else "engine")
    flat = lambda v: str(v).replace("\\", "/").lower()      # noqa: E731
    for nd in wf.values():
        spec = (infos[nd["class_type"]] or {}).get("input") or {}
        for x, v in nd["inputs"].items():
            if x in LOADS and not files or nd["class_type"] == "LoadImage":
                continue
            t = next(((spec.get(g) or {})[x] for g in ("required", "optional") if x in (spec.get(g) or {})), None)
            opts = t[0] if t and isinstance(t[0], list) else (t[1] or {}).get("options") if t and len(t) > 1 and isinstance(t[1], dict) and t[0] == "COMBO" else None
            if isinstance(opts, list) and isinstance(v, str) and flat(v) not in map(flat, opts):
                return Need(f"그림 엔진 목록에 「{stem(v)}」 파일이 아직 안 보입니다" if x in LOADS else f"그림 엔진이 옛 판이라 이 모델에 쓰는 값({v})을 모릅니다. 그림 엔진을 새 판으로 올리셔야 합니다", node="" if x in LOADS else "engine")
    return None


# ---------------------------------------------------------------- 목록
def rows(have, path_of, kind="image", make=None) -> list:
    """폴더에 있는 그림(영상) 모델 전부. have(폴더) → 이름들 · path_of(폴더, 이름) → 이 PC 의 경로(모르면 빈 글) · make(줄) = 흐름을 짜 보는 함수(그릴 수 있는지).
    줄 = {key, name, folder, label, family, size, ready, why}. 영상의 두 파일짜리(Wan 2.2)는 한 줄."""
    out, been, same = [], set(), {}
    for d in DIRS:
        for n in sorted(have(d), key=str.lower):
            if not lora_info.safe(n) or not FILE_RX.search(n):
                continue
            fold = "checkpoints" if d == "checkpoints" else "diffusion_models"
            if (fold, n.replace("\\", "/").lower()) in been:
                continue
            been.add((fold, n.replace("\\", "/").lower()))
            p = path_of(d, n) or (path_of("unet", n) if d == "diffusion_models" else "")
            i = look(n, p)
            try:      # 앱이 이어 둔 같은 파일(lend)은 한 줄로 — 엔진이 읽는 폴더의 것을 남긴다
                t = os.stat(p) if p else None
            except OSError:
                t = None
            twin = same.get((t.st_dev, t.st_ino)) if t and t.st_ino else None
            if twin is not None and twin["folder"] != fold:
                if inside(twin)[2] != twin["folder"]:
                    twin.update(key=fold + "/" + n.replace("\\", "/"), name=n, folder=fold)
                continue
            if (i["family"] in VIDEO_FAMS) != (kind == "video"):
                continue
            out.append({"key": fold + "/" + n.replace("\\", "/"), "name": n, "folder": fold, "label": stem(n), "family": i["family"], "sub": i["sub"], "size": i["size"], "te": i["te"],
                        "vae": i["vae"], "broken": bool(p and lora_info.broken(p)), "kid": child_mark.marked(n, p)})
            if t and t.st_ino:
                same[(t.st_dev, t.st_ino)] = out[-1]
    if kind == "video":
        return _video(out)
    for e in out:
        e["why"], e["need"] = "파일이 깨져 있습니다. 그 파일을 지우신 뒤 다시 받으시면 됩니다" if e["broken"] else "", []
        if e["kid"]:      # 목록에는 두되 쓸 수 있다고 하지 않는다
            e["why"] = child_mark.SAY.rstrip(".")
        if not e["why"]:
            try:
                (make or (lambda x: flow(x, have, "{{PROMPT}}", None, path_of)))(e)
            except Need as x:
                e["why"], e["need"], e["node"] = str(x), [part_row(k) for k in x.lack], x.node
        e["ready"] = not e["why"]
    return out


_HL = re.compile(r"(?i)(high|low)(?=[\W_]*(?:noise|lighting|model|q\d|fp|bf|$|[\W_]))|(?<![a-z])(hn|ln)(?![a-z])")


def _video(items) -> list:
    out, pairs = [], {}
    for e in items:
        m = _HL.search(e["label"]) if e["family"] == "Wan" else None
        if m:
            side = "high" if m.group(0).lower() in ("high", "hn") else "low"
            name = e["label"][:m.start()] + "*" + e["label"][m.end():]
            pairs.setdefault((os.path.dirname(e["key"]), name.lower()), {})[side] = e
            continue
        why = "파일이 깨져 있습니다. 그 파일을 지우신 뒤 다시 받으시면 됩니다" if e["broken"] else ""
        if not why and e["family"] == "LTX":
            if re.search(r"(?i)ltx[\W_]*(?:v|video)?[\W_]*(?:0[\W_]*9|13b|2(?![\W_]*5)(?:[\W_]*\d)?)", e["label"]) or re.search(r"(?i)distill", e["label"]):
                why = NO_FLOW + ". LTX 는 2.5 dev 만 됩니다"
            else:
                e["swap"] = {"ltx_model": e["name"]}
        elif not why and re.search(r"(?i)seedvr", e["label"]):
            why = "뽑은 영상을 크게 다듬을 때 쓰는 모델이라 혼자서는 영상을 만들지 못합니다"
        elif not why:
            why = NO_FLOW + (". Wan 은 두 파일이 한 벌인 2.2 만 됩니다" if e["family"] == "Wan" else ". 목록의 다른 모델을 골라 주세요")
        if e["folder"] != "diffusion_models" and not why:
            e["links"] = [(e["folder"], e["name"], "diffusion_models")]
        out.append(dict(e, set="best" if e["family"] == "LTX" else "fast", why=why))
    for got in pairs.values():
        one = got.get("high") or got.get("low")
        e = dict(one, kid=any(x["kid"] for x in got.values()), set="fast", size=sum(x["size"] or 0 for x in got.values()) or None, why="", pair=[x["label"] for x in got.values()])
        e["label"] = one["label"] if len(got) < 2 else re.sub(r"(?i)[\W_]*noise(?=[\W_]|$)", "", _HL.sub("", one["label"]))
        e["label"] = re.sub(r"([\W_])[\W_]+", r"\1", e["label"]).strip("_-. ") if len(got) == 2 else e["label"]
        if any(x["broken"] for x in got.values()):
            e["why"] = "파일이 깨져 있습니다. 그 파일을 지우신 뒤 다시 받으시면 됩니다"
        elif len(got) < 2:
            e["why"] = "두 파일이 한 벌인 모델인데 이름에 " + ("low" if "high" in got else "high") + " 가 든 나머지 하나가 없습니다"
        elif any(x["sub"] == "t2v" for x in got.values()):
            e["why"] = NO_FLOW + ". 첫 그림을 넣을 수 없는 모델입니다"
        else:
            e["swap"] = {"wan_high": got["high"]["name"], "wan_low": got["low"]["name"]}
            e["links"] = [(x["folder"], x["name"], "diffusion_models") for x in got.values() if x["folder"] != "diffusion_models"]
        out.append(e)
    for e in out:
        e.pop("broken", None)
        if e["kid"]:
            e["why"] = child_mark.SAY.rstrip(".")
        e["ready"] = not e["why"]
    return sorted(out, key=lambda e: e["label"].lower())


def find(items, key):
    """기억해 둔 열쇠 → 지금 목록의 줄. 폴더를 옮기셨어도 같은 파일 이름이 하나뿐이면 그것."""
    k = str(key or "").lower()
    if not k:
        return None
    hit = next((e for e in items if e["key"].lower() == k), None) or next((e for e in items if "/" in k and e["key"].lower().split("/", 1)[1] == k.split("/", 1)[1]), None)
    same = [e for e in items if e["name"].replace("\\", "/").rsplit("/", 1)[-1].lower() == k.rsplit("/", 1)[-1]]
    return hit or (same[0] if len(same) == 1 else None)


# ---------------------------------------------------------------- 「알아서」
_TOON = re.compile(r"(?i)\b(?:anime|manga|cartoon|comic|webtoon|illustration|chibi)\b|애니|만화|웹툰|일러스트|캐릭터\s*그림")
_TOON_MODEL = re.compile(r"(?i)anime|illustri|noob|animagine|pony|toon|manga|cartoon|neta|yume")
_LETTER = re.compile(r"(?i)\b(?:text|lettering|typography|sign(?:board)?\s+(?:that\s+)?(?:says|reading)|poster|logo|infographic|title\s+card)\b|글자|글씨|문구|간판|포스터|안내문|로고|제목")
_HURRY = re.compile(r"(?:빨리|빠르게|얼른|대충|급하게)\s*(?:좀\s*)?(?:(?:딱\s*)?(?:한|두)\s*장|하나|그려|뽑|띄워|보여|만들)|초안|시안(?!\s*(?:색|블루|톤))")
# 그림을 넣어 고치는 용도로 나온 것 — 고르시면 그대로 끼우고, 「알아서」 만 먼저 고르지 않는다
_NOT_AUTO = re.compile(r"(?i)refiner|inpaint|(?<![a-z])fill(?![a-z])|kontext|(?<![a-z])edit(?![a-z])|canny|depth|redux|control|layered|upscal")
ORDER = {
    "person": ("Flux 2 Dev", "Flux 1", "Qwen-Image", "SDXL 계열", "Z-Image", "Flux 2 Klein", "Chroma", "SD 3", "Lumina 2", "SD 1.5", "SD 2"),
    "letter": ("Qwen-Image", "Flux 2 Dev", "Z-Image", "Flux 2 Klein", "Flux 1", "SD 3", "Chroma", "Lumina 2", "SDXL 계열", "SD 1.5", "SD 2"),
    "toon": ("SDXL 계열", "Lumina 2", "Qwen-Image", "Flux 2 Dev", "Chroma", "Flux 1", "Z-Image", "Flux 2 Klein", "SD 3", "SD 1.5", "SD 2"),
    "hurry": ("Z-Image", "Flux 2 Klein", "SDXL 계열", "Flux 1", "SD 1.5", "Flux 2 Dev", "Qwen-Image", "Chroma", "SD 3", "Lumina 2", "SD 2"),
    "other": ("Flux 2 Dev", "Qwen-Image", "Flux 1", "Z-Image", "Flux 2 Klein", "Chroma", "SDXL 계열", "SD 3", "Lumina 2", "SD 1.5", "SD 2"),
}


def job_of(say, prompt, person) -> str:
    """부탁이 어떤 일인가. 사람 그림은 앞 판 그대로 언제나 사람. 빨리·글자는 사용자 말씀으로만 본다(두뇌가 지은 영어 설명의 no text · rough 에 흔들리지 않게)."""
    t = re.sub(r"\S+\s*(?:없는|없이|빼고|말고|넣지|쓰지|안\s*(?:넣|들어))", " ", str(say or ""))
    p = re.sub(r"(?i)\b(?:no|without(?:\s+any)?)\s+[\w ]+", " ", str(prompt or ""))
    return "person" if person else "hurry" if _HURRY.search(t) else "toon" if _TOON.search(t + " " + p) else "letter" if _LETTER.search(t if t.strip() else p) else "other"


def choose(items, say, prompt, person, now="") -> dict | None:
    """폴더에 있고 그릴 수 있는 것 가운데 이 부탁에 맞는 것. now = 기본 흐름 파일이 쓰는 모델(같은 계열이 여럿이면 그것이 먼저)."""
    job, best = job_of(say, prompt, person), None
    for e in items:
        if e.get("broken") or not (e["ready"] or stem(now).lower() == e["label"].lower()) or _NOT_AUTO.search(e["label"]) or e["family"] not in ORDER[job]:
            continue
        toon = bool(_TOON_MODEL.search(e["label"]))
        fast = bool(_FAST.search(e["label"])) or e["family"] == "Z-Image"
        k = (0 if job != "toon" or toon else 1, 1 if job in ("person", "other") and toon else 0, ORDER[job].index(e["family"]),
             0 if stem(now).lower() == e["label"].lower() else 1, int(fast != (job == "hurry")), 0 if e["name"].lower().endswith(".gguf") else 1, e["label"].lower())
        if best is None or k < best[0]:
            best = (k, e)
    return best[1] if best else None
