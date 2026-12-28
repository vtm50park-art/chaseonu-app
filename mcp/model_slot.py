# -*- coding: utf-8 -*-
"""결정 46 「그림 모델 · 영상 모델」 칸 — 모델 폴더에 있는 것을 그대로 읽어 다 보여 주고, 고르신 모델에 맞는 흐름·크기·단계를 맞춘다.

- 목록은 폴더와 그림 엔진이 알려 주는 이름 그대로다. 이름으로 걸러 내거나 못 끼우게 하는 목록은 없다(아동 표시는 앞부터 있던 comfy_image.Shelf.model_list 가 그대로 거른다).
- 계열은 파일 머리의 칸 이름·크기(safetensors · gguf)로, 모르면 이름으로 안다. 맞는 흐름이 없어도 목록에서 빼지 않고 까닭 한 줄만 적는다.
- 흐름 값은 ComfyUI 공식 흐름 묶음(comfyui-workflow-templates-json 0.1.168)의 값: Z-Image · Flux 1 · Flux 2 Klein · Qwen-Image · Chroma · SD 3.5 · Lumina 2. SDXL·SD 1.5 는 앱에 있던 image_flow.ckpt_flow.
- 「알아서」 는 정해 둔 한 모델이 아니다. 폴더에 있고 지금 그릴 수 있는 것 가운데 부탁(사람·글자·만화풍·빨리)에 맞는 것을 고른다(choose).
"""
from __future__ import annotations

import json
import os
import re
import struct

import image_flow
import lora_info
from flux2_pick import pick_text_encoder, pick_vae

DIRS = ("diffusion_models", "unet", "checkpoints")
FILE_RX = re.compile(r"(?i)\.(safetensors|sft|gguf|ckpt|pt)$")
NO_FLOW = "맞는 흐름을 찾지 못했습니다"
VIDEO_FAMS = ("Wan", "LTX", "Hunyuan 영상", "영상")
_VIDEO_NAME = re.compile(r"(?i)hunyuan[\W_]*video|mochi|cogvideo|cosmos|skyreels|framepack|(?<![a-z])(?:i2v|t2v|ti2v|v2v|flf2v|s2v)(?![a-z])|animate[\W_]*diff|(?<![a-z])video(?![a-z])|seedvr")
GGUF_ARCH = {"sdxl": "SDXL 계열", "sd1": "SD 1.5", "sd3": "SD 3", "qwen_image": "Qwen-Image", "wan": "Wan", "ltxv": "LTX", "hyvid": "Hunyuan 영상", "lumina2": ""}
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
    fam, by_name = "", lora_info.family_of_text(n)
    if re.search(r"(?i)hunyuan[\W_]*video|framepack", n) or any("individual_token_refiner" in k for k in ks):
        fam = "Hunyuan 영상"
    elif re.search(r"(?i)flux[\W_]*\.?3(?![\W_]*\d)", n):
        fam = "Flux 3"
    elif re.search(r"(?i)lumina|neta[\W_]*yume", n):
        fam = "Lumina 2"
    else:
        fam = (lora_info.family_of_keys(head) if ks else "") or GGUF_ARCH.get(arch, "") or by_name
        if fam.startswith("Flux 2") and by_name.startswith("Flux 2") and by_name != "Flux 2":
            fam = by_name
    if _VIDEO_NAME.search(n) and fam not in VIDEO_FAMS:
        fam = "영상"
    sub = ""
    if fam == "Wan":
        dim = next(((head or {})[k].get("shape") for k in ks if k.endswith("patch_embedding.weight")), None)
        sub = ("i2v" if 36 in dim[:2] else "t2v" if 16 in dim[:2] else "etc") if dim and len(dim) >= 2 else "t2v" if re.search(r"(?i)(?<![a-z])t2v", n) else ""
    out = {"family": fam or lora_info.UNKNOWN, "sub": sub, "size": s.st_size if s else None,
           "te": any(k.startswith(("text_encoders.", "cond_stage_model.", "conditioner.")) for k in ks) if ks else None}
    if len(_seen) > 4000:
        _seen.clear()
    _seen[key] = out
    return out


# ---------------------------------------------------------------- 함께 쓰는 파일(글 해석·VAE)
def _part(names, rx, no=None):
    hits = [n for n in names if not str(n).lower().endswith(".gguf") and re.search(rx, stem(n)) and not (no and re.search(no, stem(n)))]
    return sorted(hits)[0] if hits else None


T5 = r"(?i)t5[\W_]*xxl"
AE = r"(?i)^ae(?![a-z])|flux[\W_]*1?[\W_]*(?:dev[\W_]*)?(?:vae|ae)$|^flux.*vae"


class Need(Exception):
    """맞는 흐름이나 함께 쓰는 파일이 없다 — 까닭 한 줄."""


def _need(v, what):
    if not v:
        raise Need(f"함께 있어야 하는 {what} 파일이 폴더에 없습니다")
    return v


def _loader(name, folder):
    if str(name).lower().endswith(".gguf"):
        return {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": name}}
    return {"class_type": "UNETLoader", "inputs": {"unet_name": name, "weight_dtype": "default"}}


NEG = "lowres, blurry, deformed hands, watermark, text"
_FAST = re.compile(r"(?i)lightning|turbo|hyper|schnell|(?<![a-z])lcm(?![a-z])|dmd|distill|rapid|(?<!\d)([48])[\W_]*steps?")


def flux2_dev(e, have) -> dict:
    """Flux 2 Dev — 7·8판 흐름 틀 그대로, 파일 이름만 고르신 것으로."""
    name = e["name"]
    fills = {"{{UNET}}": name, "{{CKPT}}": name}
    if e["folder"] == "checkpoints":
        f = "comfy_workflow.flux2_dev_ckpt.json"
    else:
        f = "comfy_workflow.flux2_dev_gguf.json" if name.lower().endswith(".gguf") else "comfy_workflow.flux2_dev.json"
        fills.update({"{{CLIP}}": _need(pick_text_encoder(have("text_encoders") + have("clip")), "글 해석(mistral_3_small_flux2)"), "{{VAE}}": _need(pick_vae(have("vae")), "VAE(flux2-vae)")})
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), f), "r", encoding="utf-8") as h:
        wf = {k: v for k, v in json.load(h).items() if not k.startswith("_")}

    def put(o):
        return {k: put(v) for k, v in o.items()} if isinstance(o, dict) else [put(v) for v in o] if isinstance(o, list) else fills.get(o, o) if isinstance(o, str) else o
    return put(wf)


def flow(e, have, mark, *, portrait=False) -> dict:
    """목록의 한 줄(e) → ComfyUI 흐름. have(폴더) → 이름들. 못 짜면 Need(까닭)."""
    name, fam, folder = e["name"], e["family"], e["folder"]
    if fam in ("Flux 2 Dev", "Flux 2"):
        return flux2_dev(e, have)
    n, ckpt = stem(name), folder == "checkpoints"
    m = _FAST.search(n)
    quick = bool(m)
    steps4 = 4 if re.search(r"(?i)schnell|(?<!\d)4[\W_]*steps?", n) else 8
    te, vae = lambda: have("text_encoders") + have("clip"), lambda: have("vae")
    if fam in ("SDXL 계열", "SD 1.5", "SD 2") and ckpt:
        if portrait and fam == "SDXL 계열":
            path = os.path.join(os.path.dirname(__file__), "comfy_workflow.sdxl.json")
            try:
                with open(path, encoding="utf-8") as f:
                    wf = json.load(f)
                wf["1"]["inputs"]["ckpt_name"] = name
                wf["2"]["inputs"]["text"] = mark
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise Need("SDXL 인물 워크플로를 읽지 못했습니다") from exc
        else:
            wf = image_flow.ckpt_flow(name, fam, mark)
        if quick:      # 적은 단계로 줄여 만든 모델 — 보통 값으로 그리면 타 버린다
            wf["5"]["inputs"].update(steps=steps4, cfg=1.5 if steps4 == 8 else 1, sampler_name="euler", scheduler="sgm_uniform")
        return wf
    wf = {"4": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
          "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": "cs", "images": ["6", 0]}}}
    k = {"seed": "{{SEED}}", "denoise": 1, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "sampler_name": "euler", "scheduler": "simple"}
    zero = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}}

    def enc(t, clip):
        return {"class_type": "CLIPTextEncode", "inputs": {"text": t, "clip": clip}}

    def shift(v):
        wf["10"] = {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": v}}
        k["model"] = ["10", 0]
    if ckpt:
        if e.get("te") is False:
            raise Need(NO_FLOW + ". 파일을 diffusion_models 폴더로 옮기시면 쓸 수 있습니다")
        clip, v = ["1", 1], ["1", 2]
        wf["1"] = {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": name}}
    else:
        clip, v = ["8", 0], ["9", 0]
        wf["1"] = _loader(name, folder)

    def parts(cname, ctype, vname):
        if ckpt:
            return
        wf["8"] = {"class_type": "CLIPLoader", "inputs": {"clip_name": cname(), "type": ctype, "device": "default"}}
        wf["9"] = {"class_type": "VAELoader", "inputs": {"vae_name": vname()}}
    ae = lambda: _need(_part(vae(), AE), "VAE(ae)")      # noqa: E731
    if fam == "Z-Image":
        parts(lambda: _need(_part(te(), r"(?i)qwen[\W_]*3[\W_]*4b", r"(?i)vl"), "글 해석(qwen_3_4b)"), "lumina2", ae)
        shift(3)
        base = not quick and bool(re.search(r"(?i)(?<![a-z])base(?![a-z])|z[\W_]*image(?:[\W_]*(?:bf16|fp16|fp8|int8|q\d).*)?$", n))
        k.update(steps=25 if base else 8, cfg=4 if base else 1, sampler_name="res_multistep")
        neg = enc("", clip) if base else zero
    elif fam == "Flux 1":
        if not ckpt:
            wf["8"] = {"class_type": "DualCLIPLoader", "inputs": {"clip_name1": _need(_part(te(), r"(?i)^clip[\W_]*l(?![a-z])"), "글 해석(clip_l)"), "clip_name2": _need(_part(te(), T5), "글 해석(t5xxl)"), "type": "flux", "device": "default"}}
            wf["9"] = {"class_type": "VAELoader", "inputs": {"vae_name": ae()}}
        k.update(steps=steps4 if quick else 20, cfg=1)
        if not re.search(r"(?i)schnell", n):
            wf["10"] = {"class_type": "FluxGuidance", "inputs": {"conditioning": ["2", 0], "guidance": 3.5}}
            k["positive"] = ["10", 0]
        neg = zero
    elif fam == "Qwen-Image":
        if re.search(r"(?i)qwen[\W_]*image[\W_]*2[\W_]*[1-9](?!\d)", n):
            raise Need(NO_FLOW + ". 이 앱에서는 아직 쓸 수 없는 모델입니다")
        parts(lambda: _need(_part(te(), r"(?i)qwen[\W_]*2[\W_]*5[\W_]*vl"), "글 해석(qwen_2.5_vl_7b)"), "qwen_image", lambda: _need(_part(vae(), r"(?i)qwen[\W_]*image[\W_]*vae"), "VAE(qwen_image_vae)"))
        shift(3.1)
        k.update(steps=steps4 if quick else 50 if "2512" in n else 20, cfg=1 if quick else 4)
        neg = zero if quick else enc("", clip)
    elif fam == "Chroma":
        parts(lambda: _need(_part(te(), T5), "글 해석(t5xxl)"), "chroma", ae)
        shift(1)
        k.update(steps=steps4 if quick else 26, cfg=1 if quick else 3.5, scheduler="beta")
        neg = enc("low quality, blurry, watermark, text", clip)
    elif fam == "SD 3":
        if not ckpt:
            raise Need(NO_FLOW + ". SD 3 은 checkpoints 폴더에 두는 한 파일짜리만 쓸 수 있습니다")
        k.update(steps=steps4 if quick else 20, cfg=1 if quick else 4, scheduler="sgm_uniform")
        neg = enc("", clip)
    elif fam == "Lumina 2":
        if not ckpt:
            raise Need(NO_FLOW + ". Lumina 2 는 checkpoints 폴더에 두는 한 파일짜리만 쓸 수 있습니다")
        shift(4)
        k.update(steps=30, cfg=4, sampler_name="res_multistep")
        neg = enc("blurry, worst quality, low quality, watermark, text", clip)
    elif fam == "Flux 2 Klein" and not ckpt:
        big = re.search(r"(?i)9b", n) or not re.search(r"(?i)4b", n) and (e.get("size") or 0) > 12 * 1024 ** 3
        base = bool(re.search(r"(?i)(?<![a-z])base(?![a-z])", n))
        parts(lambda: _need(_part(te(), r"(?i)qwen[\W_]*3[\W_]*8b" if big else r"(?i)qwen[\W_]*3[\W_]*4b", r"(?i)vl"), f"글 해석(qwen_3_{'8b' if big else '4b'})"), "flux2", lambda: _need(pick_vae(vae()), "VAE(flux2-vae)"))
        wf["4"]["class_type"] = "EmptyFlux2LatentImage"
        wf["3"] = enc("", clip) if base else zero
        wf["2"] = enc(mark, clip)
        wf["10"] = {"class_type": "CFGGuider", "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "cfg": 5 if base else 1}}
        wf["11"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": "{{SEED}}"}}
        wf["12"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
        wf["13"] = {"class_type": "Flux2Scheduler", "inputs": {"steps": 20 if base else 4, "width": 1024, "height": 1024}}
        wf["5"] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["11", 0], "guider": ["10", 0], "sampler": ["12", 0], "sigmas": ["13", 0], "latent_image": ["4", 0]}}
        wf["6"] = {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": v}}
        return wf
    elif fam == lora_info.UNKNOWN:
        raise Need(NO_FLOW + ". 어떤 모델인지 알아보지 못했습니다")
    else:
        raise Need(NO_FLOW + (". checkpoints 폴더에 두는 한 파일짜리만 쓸 수 있습니다" if fam in ("SDXL 계열", "SD 1.5", "SD 2") else ". 이 앱에서는 아직 쓸 수 없는 모델입니다"))
    wf["2"], wf["3"] = enc(mark, clip), neg
    wf["5"] = {"class_type": "KSampler", "inputs": k}
    wf["6"] = {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": v}}
    return wf


# ---------------------------------------------------------------- 목록
def rows(have, path_of, kind="image", make=None) -> list:
    """폴더에 있는 그림(영상) 모델 전부. have(폴더) → 이름들 · path_of(폴더, 이름) → 이 PC 의 경로(모르면 빈 글) · make(줄) = 흐름을 짜 보는 함수(그릴 수 있는지).
    줄 = {key, name, folder, label, family, size, ready, why}. 영상의 두 파일짜리(Wan 2.2)는 한 줄."""
    out, been = [], set()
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
            if (i["family"] in VIDEO_FAMS) != (kind == "video"):
                continue
            out.append({"key": fold + "/" + n.replace("\\", "/"), "name": n, "folder": fold, "label": stem(n), "family": i["family"], "sub": i["sub"], "size": i["size"], "te": i["te"],
                        "broken": bool(p and lora_info.broken(p))})
    if kind == "video":
        return _video(out)
    for e in out:
        e["why"] = "파일이 깨져 있습니다. 그 파일을 지우신 뒤 다시 받으시면 됩니다" if e["broken"] else ""
        if not e["why"]:
            try:
                (make or (lambda x: flow(x, have, "{{PROMPT}}")))(e)
            except Need as x:
                e["why"] = str(x)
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
            if e["folder"] != "diffusion_models":
                why = NO_FLOW + ". LTX 는 diffusion_models 폴더에 두셔야 쓸 수 있습니다"
            elif re.search(r"(?i)ltx[\W_]*(?:v|video)?[\W_]*(?:0[\W_]*9|13b|2(?![\W_]*5)(?:[\W_]*\d)?)", e["label"]) or re.search(r"(?i)distill", e["label"]):
                why = NO_FLOW + ". LTX 는 2.5 dev 만 쓸 수 있습니다"
            else:
                e["swap"] = {"ltx_model": e["name"]}
        elif not why and re.search(r"(?i)seedvr", e["label"]):
            why = "뽑은 영상을 크게 다듬을 때 쓰는 모델이라 혼자서는 영상을 만들지 못합니다"
        elif not why:
            why = NO_FLOW + (". Wan 은 두 파일이 한 벌인 2.2 만 쓸 수 있습니다" if e["family"] == "Wan" else ". 이 앱에서는 아직 쓸 수 없는 모델입니다")
        out.append(dict(e, set="best" if e["family"] == "LTX" else "fast", why=why))
    for got in pairs.values():
        one = got.get("high") or got.get("low")
        e = dict(one, set="fast", size=sum(x["size"] or 0 for x in got.values()) or None, why="", pair=[x["label"] for x in got.values()])
        e["label"] = one["label"] if len(got) < 2 else re.sub(r"(?i)[\W_]*noise(?=[\W_]|$)", "", _HL.sub("", one["label"]))
        e["label"] = re.sub(r"([\W_])[\W_]+", r"\1", e["label"]).strip("_-. ") if len(got) == 2 else e["label"]
        if any(x["broken"] for x in got.values()):
            e["why"] = "파일이 깨져 있습니다. 그 파일을 지우신 뒤 다시 받으시면 됩니다"
        elif len(got) < 2:
            e["why"] = "두 파일이 한 벌인 모델인데 이름에 " + ("low" if "high" in got else "high") + " 가 든 나머지 하나가 없습니다"
        elif any(x["folder"] != "diffusion_models" for x in got.values()):
            e["why"] = NO_FLOW + ". Wan 은 diffusion_models 폴더에 두셔야 쓸 수 있습니다"
        elif any(x["sub"] == "t2v" for x in got.values()):
            e["why"] = NO_FLOW + ". 그림 없이 글로만 뽑는 모델이라 이 앱에서는 아직 쓸 수 없습니다"
        else:
            e["swap"] = {"wan_high": got["high"]["name"], "wan_low": got["low"]["name"]}
        out.append(e)
    for e in out:
        e.pop("broken", None)
        e["ready"] = not e["why"]
    return sorted(out, key=lambda e: e["label"].lower())


def find(items, key):
    """기억해 둔 열쇠 → 지금 목록의 줄. 폴더를 옮기셨어도 같은 파일 이름이 하나뿐이면 그것."""
    k = str(key or "").lower()
    if not k:
        return None
    hit = next((e for e in items if e["key"].lower() == k), None)
    same = [e for e in items if e["name"].replace("\\", "/").rsplit("/", 1)[-1].lower() == k.rsplit("/", 1)[-1]]
    return hit or (same[0] if len(same) == 1 else None)


# ---------------------------------------------------------------- 「알아서」
_TOON = re.compile(r"(?i)\b(?:anime|manga|cartoon|comic|webtoon|illustration|chibi)\b|애니|만화|웹툰|일러스트|캐릭터\s*그림")
_TOON_MODEL = re.compile(r"(?i)anime|illustri|noob|animagine|pony|toon|manga|cartoon|neta|yume")
_LETTER = re.compile(r"(?i)\b(?:text|lettering|typography|sign(?:board)?\s+(?:that\s+)?(?:says|reading)|poster|logo|infographic|title\s+card)\b|글자|글씨|문구|간판|포스터|안내문|로고|제목")
_HURRY = re.compile(r"(?:빨리|빠르게|얼른|대충|급하게)\s*(?:좀\s*)?(?:(?:딱\s*)?(?:한|두)\s*장|하나|그려|뽑|띄워|보여|만들)|초안|시안(?!\s*(?:색|블루|톤))")
# 그림을 넣어 고치는 용도로 나온 것 — 고르시면 그대로 끼우고, 「알아서」 만 먼저 고르지 않는다
_YOUTH_NAME = re.compile(r"(?i)(?<![a-z])(?:child(?:ren)?|kids?|underage|minors?)(?![a-z])|미성년|아동")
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
        if job == "person" and _YOUTH_NAME.search(e["name"]):
            continue
        toon = bool(_TOON_MODEL.search(e["label"]))
        fast = bool(_FAST.search(e["label"])) or e["family"] == "Z-Image"
        k = (0 if job != "toon" or toon else 1, 1 if job in ("person", "other") and toon else 0, ORDER[job].index(e["family"]),
             0 if stem(now).lower() == e["label"].lower() else 1, int(fast != (job == "hurry")), 0 if e["name"].lower().endswith(".gguf") else 1, e["label"].lower())
        if best is None or k < best[0]:
            best = (k, e)
    return best[1] if best else None
