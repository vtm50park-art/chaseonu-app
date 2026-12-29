# -*- coding: utf-8 -*-
"""작업 틀 — 계열마다 ComfyUI 기본 노드로 짠 흐름과, 그 계열이 함께 있어야 도는 짝(글 해석 · VAE)의 표.

SD 1.5 · SDXL · SD 3 · Flux 1·2 · Qwen-Image · Z-Image · Chroma · Lumina 2 의 한 파일짜리는 이미 있는 mcp/model_slot.flow 를 그대로 쓰고, 없는 것만 여기서 짠다.
가져온 작업 틀(예시 그림이나 저장소에 든 것)은 화면용 꼴이어도 엔진용 꼴로 바꿔 자리로 만든다.
틀 안의 빈칸: {{PROMPT}} {{NEG}} {{SEED}} {{IMAGE}}. 크기·길이는 돌리기 직전에 넣는다.
"""
from __future__ import annotations

import copy
import json
import re
import struct
import zlib

import conf

ms = conf.old("model_slot")
Need = ms.Need
P, G, S, I = "{{PROMPT}}", "{{NEG}}", "{{SEED}}", "{{IMAGE}}"

# ---------------------------------------------------------------- 짝: 이름 → (폴더, 이미 있는지 보는 이름 꼴, 저장소, 파일, 화면 이름)
PARTS = {
    "clip_l": ("text_encoders", r"^clip[\W_]*l(?![a-z])", "comfyanonymous/flux_text_encoders", "clip_l.safetensors", "글 해석(clip_l)"),
    "clip_g": ("text_encoders", r"^clip[\W_]*g(?![a-z])", "Comfy-Org/stable-diffusion-3.5", "text_encoders/clip_g.safetensors", "글 해석(clip_g)"),
    "t5": ("text_encoders", r"(?<!um)t5[\W_]*xxl", "comfyanonymous/flux_text_encoders", "t5xxl_fp16.safetensors", "글 해석(t5xxl)"),
    "umt5": ("text_encoders", r"umt5", "Comfy-Org/Wan-2.1", "split_files/text_encoders/umt5_xxl_fp16.safetensors", "글 해석(umt5)"),
    "qwen4b": ("text_encoders", r"^(?!.*vl).*qwen[\W_]*3[\W_]*4b", "Comfy-Org/Z-Image-Turbo", "split_files/text_encoders/qwen_3_4b.safetensors", "글 해석(qwen_3_4b)"),
    "qwen8b": ("text_encoders", r"^(?!.*vl).*qwen[\W_]*3[\W_]*8b", "Comfy-Org/Flux-2-Klein-9B", "split_files/text_encoders/qwen_3_8b.safetensors", "글 해석(qwen_3_8b)"),
    "qwen06": ("text_encoders", r"qwen[\W_]*3[\W_]*0?6b", "circlestone-labs/Anima", "split_files/text_encoders/qwen_3_06b_base.safetensors", "글 해석(qwen_3_06b)"),
    "qwenvl": ("text_encoders", r"qwen[\W_]*2[\W_]*5[\W_]*vl", "Comfy-Org/Qwen-Image", "split_files/text_encoders/qwen_2.5_vl_7b.safetensors", "글 해석(qwen_2.5_vl_7b)"),
    "mistral": ("text_encoders", r"mistral.*flux[\W_]*2", "Comfy-Org/Flux-2-Dev", "split_files/text_encoders/mistral_3_small_flux2_fp8.safetensors", "글 해석(mistral_3_small_flux2)"),
    "gemma2b": ("text_encoders", r"gemma[\W_]*2[\W_]*2b", "Comfy-Org/Lumina-Image-2", "split_files/text_encoders/gemma_2_2b_fp16.safetensors", "글 해석(gemma_2_2b)"),
    "llava": ("text_encoders", r"^(?!.*vision).*llava[\W_]*llama3", "Comfy-Org/Hunyuan-Video", "split_files/text_encoders/llava_llama3_fp16.safetensors", "글 해석(llava_llama3)"),
    "llama8b": ("text_encoders", r"llama[\W_]*3[\W_]*1[\W_]*8b", "Comfy-Org/HiDream", "split_files/text_encoders/llama_3.1_8b_instruct_fp8_scaled.safetensors", "글 해석(llama_3.1_8b)"),
    "clip_l_hi": ("text_encoders", r"clip_l_hidream", "Comfy-Org/HiDream", "split_files/text_encoders/clip_l_hidream.safetensors", "글 해석(clip_l_hidream)"),
    "clip_g_hi": ("text_encoders", r"clip_g_hidream", "Comfy-Org/HiDream", "split_files/text_encoders/clip_g_hidream.safetensors", "글 해석(clip_g_hidream)"),
    "ae": ("vae", r"^ae(?![a-z])|^flux(?![\W_]*2).*(vae|ae)$", "Comfy-Org/Z-Image-Turbo", "split_files/vae/ae.safetensors", "VAE(ae)"),
    "flux2vae": ("vae", r"flux[\W_]*2.*vae", "Comfy-Org/Flux-2-Dev", "split_files/vae/flux2-vae.safetensors", "VAE(flux2-vae)"),
    "qwenvae": ("vae", r"qwen[\W_]*image[\W_]*vae", "Comfy-Org/Qwen-Image", "split_files/vae/qwen_image_vae.safetensors", "VAE(qwen_image_vae)"),
    "wanvae": ("vae", r"^(?!.*alpha).*wan[\W_]*2[\W_]*1[\W_]*vae", "Comfy-Org/Wan-2.1", "split_files/vae/wan_2.1_vae.safetensors", "VAE(wan_2.1)"),
    "wan22vae": ("vae", r"wan[\W_]*2[\W_]*2[\W_]*vae", "Comfy-Org/Wan-2.2", "split_files/vae/wan2.2_vae.safetensors", "VAE(wan2.2)"),
    "hyvae": ("vae", r"hunyuan[\W_]*video[\W_]*vae", "Comfy-Org/Hunyuan-Video", "split_files/vae/hunyuan_video_vae_bf16.safetensors", "VAE(hunyuan_video)"),
    "sdxlvae": ("vae", r"sdxl.*vae", "stabilityai/sdxl-vae", "sdxl_vae.safetensors", "VAE(sdxl)"),
    "sdvae": ("vae", r"vae[\W_]*ft[\W_]*mse", "stabilityai/sd-vae-ft-mse-original", "vae-ft-mse-840000-ema-pruned.safetensors", "VAE(sd 1.5)"),
    "mochivae": ("vae", r"mochi.*vae", "Comfy-Org/Mochi-Preview", "split_files/vae/mochi_vae.safetensors", "VAE(mochi)"),
}


def parts_of(e) -> list:
    """이 모델 옆에 있어야 하는 짝의 이름들. e = {family, sub, folder, whole}."""
    f, sub, solo = e["family"], e.get("sub") or "", e["folder"] != "checkpoints"
    if f == "SD 3":
        return [] if e.get("whole") else ["clip_l", "clip_g", "t5"]
    if f == "LTX":
        return [] if sub == "av" else ["t5"]
    if not solo and e.get("whole"):
        return []
    return {"Flux 1": ["clip_l", "t5", "ae"], "Chroma": ["t5", "ae"], "Z-Image": ["qwen4b", "ae"], "Qwen-Image": ["qwenvl", "qwenvae"], "Flux 2 Dev": ["mistral", "flux2vae"], "Flux 2": ["mistral", "flux2vae"],
            "Flux 2 Klein": ["qwen8b" if sub == "9b" else "qwen4b", "flux2vae"], "Lumina 2": ["gemma2b", "ae"], "Wan": ["umt5", "wan22vae" if sub == "5b" else "wanvae"], "Hunyuan 영상": ["clip_l", "llava", "hyvae"],
            "HiDream": ["clip_l_hi", "clip_g_hi", "t5", "llama8b", "ae"], "Anima": ["qwen06", "qwenvae"], "Mochi": ["t5", "mochivae"], "SDXL 계열": ["clip_l", "clip_g", "sdxlvae"], "SD 1.5": ["clip_l", "sdvae"],
            "PixArt": ["t5", "sdvae" if sub == "alpha" else "sdxlvae"]}.get(f, [])


def part_name(key, have) -> str:
    """이미 있는 짝의 파일 이름(없으면 빈 글)."""
    d, rx = PARTS[key][:2]
    names = [n for n in have(d) + (have("clip") if d == "text_encoders" else []) if re.search("(?i)" + rx, ms.stem(n)) and not str(n).lower().endswith(".gguf")]
    return sorted(names)[0] if names else ""


def lacking(e, have) -> list:
    return [k for k in parts_of(e) if not part_name(k, have)]


# ---------------------------------------------------------------- 틀 짜기
class _Wf(dict):
    def add(self, cls, **inputs):
        k = str(len(self) + 1)
        self[k] = {"class_type": cls, "inputs": inputs}
        return [k, 0]


def _n(ref, i):
    return [ref[0], i]


def ready(e) -> bool:
    return e["family"] in ("SD 1.5", "SD 2", "SDXL 계열", "SD 3", "Flux 1", "Flux 2 Dev", "Flux 2", "Flux 2 Klein", "Qwen-Image", "Z-Image", "Chroma", "Lumina 2", "HiDream", "AuraFlow", "Anima", "PixArt",
                           "Wan", "LTX", "Hunyuan 영상", "Mochi") and not (e["family"] == "LTX" and e.get("sub") == "av")


def build(e, have, mate="") -> dict:
    """모델 하나 → 엔진용 흐름. e = {name, folder, family, sub, whole, size}. mate = Wan 2.2 의 짝(높은·낮은 잡음) 파일. 짝이 없으면 Need."""
    f, sub, name, ck = e["family"], e.get("sub") or "", e["name"], e["folder"] == "checkpoints"
    if f in ("SD 1.5", "SD 2", "SDXL 계열", "Lumina 2") and ck or f == "SD 3" and ck and e.get("whole") or f in ("Flux 1", "Flux 2 Dev", "Flux 2", "Flux 2 Klein", "Qwen-Image", "Z-Image", "Chroma"):
        x = dict(e, te=bool(e.get("whole")))
        if f == "Flux 2 Klein" and not re.search(r"(?i)[49]b", ms.stem(name)):      # 옛 틀은 이름에서 4b·9b 를 읽는다 — 속으로 가린 것을 크기 칸으로 알려 준다
            x["size"] = 13 * 1024 ** 3 if sub == "9b" else 1
        return ms.flow(x, have, P)
    if not ready(e):
        raise Need("이 계열의 작업 틀이 아직 없습니다")

    def part(k):
        n = part_name(k, have)
        if not n:
            raise Need(f"함께 있어야 하는 {PARTS[k][4]} 파일이 아직 없습니다")
        return n
    w = _Wf()
    if ck:
        m = w.add("CheckpointLoaderSimple", ckpt_name=name)
        clip, vae = _n(m, 1), _n(m, 2)
    else:
        m = w.add("UnetLoaderGGUF", unet_name=name) if name.lower().endswith(".gguf") else w.add("UNETLoader", unet_name=name, weight_dtype="default")
        clip = vae = None
    one = lambda k, t: w.add("CLIPLoader", clip_name=part(k), type=t, device="default")      # noqa: E731
    two = lambda a, b, t: w.add("DualCLIPLoader", clip_name1=part(a), clip_name2=part(b), type=t, device="default")      # noqa: E731
    v = lambda k: w.add("VAELoader", vae_name=part(k))      # noqa: E731
    text = lambda t: w.add("CLIPTextEncode", text=t, clip=clip)      # noqa: E731
    size = dict(width=1024, height=1024, batch_size=1)

    def sample(model, pos, neg, latent, steps, cfg, sampler="euler", scheduler="simple"):
        return w.add("KSampler", model=model, positive=pos, negative=neg, latent_image=latent, seed=S, steps=steps, cfg=cfg, sampler_name=sampler, scheduler=scheduler, denoise=1)

    def picture(latent):
        w.add("SaveImage", images=w.add("VAEDecode", samples=latent, vae=vae), filename_prefix="cs")
        return dict(w)

    def movie(latent, fps, tiled=False):
        im = w.add("VAEDecodeTiled", samples=latent, vae=vae, tile_size=512, overlap=64, temporal_size=64, temporal_overlap=8) if tiled else w.add("VAEDecode", samples=latent, vae=vae)
        w.add("SaveVideo", **{"video": w.add("CreateVideo", images=im, fps=fps), "filename_prefix": "chaseonu_video", "format": "mp4", "format.codec": "auto"})
        return dict(w)
    if f == "SDXL 계열":
        clip, vae = two("clip_l", "clip_g", "sdxl"), v("sdxlvae")
        return picture(sample(m, text(P), text(G), w.add("EmptyLatentImage", **size), 25, 6, "dpmpp_2m", "karras"))
    if f == "SD 1.5":
        clip, vae = one("clip_l", "stable_diffusion"), v("sdvae")
        return picture(sample(m, text(P), text(G), w.add("EmptyLatentImage", width=512, height=768, batch_size=1), 25, 7, "dpmpp_2m", "karras"))
    if f == "SD 3":
        if not ck:
            raise Need("SD 3 은 checkpoints 자리에 두는 파일이어야 그림이 풀립니다")
        clip = w.add("TripleCLIPLoader", clip_name1=part("clip_l"), clip_name2=part("clip_g"), clip_name3=part("t5"))
        return picture(sample(w.add("ModelSamplingSD3", model=m, shift=3), text(P), text(G), w.add("EmptySD3LatentImage", **size), 28, 4.5, "dpmpp_2m", "sgm_uniform"))
    if f == "Lumina 2":
        clip, vae = one("gemma2b", "lumina2"), v("ae")
        return picture(sample(w.add("ModelSamplingAuraFlow", model=m, shift=6), text(P), text(G), w.add("EmptySD3LatentImage", **size), 25, 4, "res_multistep"))
    if f == "HiDream":
        fast = bool(re.search(r"(?i)fast|dev", ms.stem(name)))
        clip, vae = w.add("QuadrupleCLIPLoader", clip_name1=part("clip_l_hi"), clip_name2=part("clip_g_hi"), clip_name3=part("t5"), clip_name4=part("llama8b")), v("ae")
        return picture(sample(w.add("ModelSamplingSD3", model=m, shift=3 if not fast else 6), text(P), text(G), w.add("EmptySD3LatentImage", **size), 28 if fast else 50, 1 if fast else 5, "lcm" if fast else "uni_pc", "normal" if fast else "simple"))
    if f == "AuraFlow":
        if not ck or not e.get("whole"):
            raise Need("글 해석이 함께 든 한 파일짜리가 필요합니다")
        return picture(sample(w.add("ModelSamplingAuraFlow", model=m, shift=1.73), text(P), text(G), w.add("EmptyLatentImage", **size), 25, 3.5, "uni_pc", "normal"))
    if f == "Anima":
        clip, vae = one("qwen06", "stable_diffusion"), v("qwenvae")
        return picture(sample(m, text(P), text(G), w.add("EmptyLatentImage", **size), 30, 4, "er_sde", "simple"))
    if f == "PixArt":
        clip, vae = one("t5", "pixart"), v("sdvae" if sub == "alpha" else "sdxlvae")
        return picture(sample(m, text(P), text(G), w.add("EmptyLatentImage", **size), 20, 4.5, "dpmpp_2m", "karras"))
    if f == "Mochi":
        clip, vae = one("t5", "mochi"), v("mochivae")
        return movie(sample(m, text(P), text(G), w.add("EmptyMochiLatentVideo", width=848, height=480, length=37, batch_size=1), 30, 4.5), 24, True)
    if f == "Hunyuan 영상":
        clip, vae = two("clip_l", "llava", "hunyuan_video"), v("hyvae")
        pos = text(P)
        zero = w.add("ConditioningZeroOut", conditioning=pos)
        return movie(sample(w.add("ModelSamplingSD3", model=m, shift=7), w.add("FluxGuidance", conditioning=pos, guidance=6), zero, w.add("EmptyHunyuanLatentVideo", width=848, height=480, length=73, batch_size=1), 20, 1), 24, True)
    if f == "LTX":
        clip = one("t5", "ltxv")
        if not ck:
            raise Need("LTX 는 checkpoints 자리에 두는 한 파일짜리가 필요합니다")
        fast = bool(re.search(r"(?i)distill", ms.stem(name)))
        c = w.add("LTXVConditioning", positive=text(P), negative=text(G), frame_rate=25)
        la = w.add("EmptyLTXVLatentVideo", width=768, height=512, length=97, batch_size=1)
        sig = w.add("LTXVScheduler", steps=8 if fast else 30, max_shift=2.05, base_shift=0.95, stretch=True, terminal=0.1, latent=la)
        out = w.add("SamplerCustom", model=m, add_noise=True, noise_seed=S, cfg=1 if fast else 3, positive=c, negative=_n(c, 1), sampler=w.add("KSamplerSelect", sampler_name="euler"), sigmas=sig, latent_image=la)
        return movie(out, 25)
    # Wan
    clip, vae = one("umt5", "wan"), v("wan22vae" if sub == "5b" else "wanvae")
    pos, neg = text(P), text(G)
    if sub == "5b":
        la = w.add("Wan22ImageToVideoLatent", vae=vae, width=1280, height=704, length=81, batch_size=1)
        return movie(sample(w.add("ModelSamplingSD3", model=m, shift=8), pos, neg, la, 20, 5, "uni_pc"), 24)
    if sub.startswith("i2v"):
        c = w.add("WanImageToVideo", positive=pos, negative=neg, vae=vae, width=832, height=480, length=81, batch_size=1, start_image=w.add("LoadImage", image=I))
        pos, neg, la = c, _n(c, 1), _n(c, 2)
    else:
        la = w.add("EmptyHunyuanLatentVideo", width=832, height=480, length=81, batch_size=1)
    if not mate:
        return movie(sample(w.add("ModelSamplingSD3", model=m, shift=8), pos, neg, la, 30, 6, "uni_pc"), 16)
    m2 = w.add("UnetLoaderGGUF", unet_name=mate) if mate.lower().endswith(".gguf") else w.add("UNETLoader", unet_name=mate, weight_dtype="default")
    k = dict(positive=pos, negative=neg, steps=20, cfg=3.5, sampler_name="euler", scheduler="simple", noise_seed=S)
    a = w.add("KSamplerAdvanced", model=w.add("ModelSamplingSD3", model=m, shift=8), add_noise="enable", latent_image=la, start_at_step=0, end_at_step=10, return_with_leftover_noise="enable", **k)
    b = w.add("KSamplerAdvanced", model=w.add("ModelSamplingSD3", model=m2, shift=8), add_noise="disable", latent_image=a, start_at_step=10, end_at_step=10000, return_with_leftover_noise="disable", **k)
    return movie(b, 16)


# ---------------------------------------------------------------- 돌리기 직전 손보기
def fill(wf, prompt, neg="", seed=1, image="", size=None, length=None, steps=None, loras=()) -> dict:
    """빈칸을 채우고, 크기·길이·걸음 수(작게 해 볼 때)와 LoRA 를 넣은 새 흐름."""
    wf = copy.deepcopy(wf)
    word = {P: prompt, G: neg or ms.NEG, I: image}

    def put(o):
        if isinstance(o, dict):
            return {k: put(v) for k, v in o.items()}
        if isinstance(o, list):
            return [put(v) for v in o]
        if o == S:
            return int(seed)
        if isinstance(o, str):
            for k, v in word.items():
                o = o.replace(k, v)
        return o
    wf = {k: v for k, v in put(wf).items() if isinstance(v, dict) and "class_type" in v}
    for n in wf.values():
        i = n["inputs"]
        if size and isinstance(i.get("width"), int) and isinstance(i.get("height"), int):
            i["width"], i["height"] = size
        if length and isinstance(i.get("length"), int):
            i["length"] = length
        if steps and isinstance(i.get("steps"), int):
            r = steps / max(1, i["steps"])
            for x in ("start_at_step", "end_at_step"):
                if isinstance(i.get(x), int) and i[x] < 1000:
                    i[x] = max(0, round(i[x] * r))
            i["steps"] = steps
    if loras:
        conf.old("image_flow").add_loras(wf, list(loras))
    return wf


# ---------------------------------------------------------------- 가져온 작업 틀
def from_png(b: bytes) -> dict | None:
    """그림(PNG)에 들어 있는 작업 틀. 엔진용(prompt)이 있으면 그것, 없으면 화면용(workflow)."""
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    at, got = 8, {}
    while at + 8 <= len(b):
        n, t = struct.unpack(">I4s", b[at:at + 8])
        d = b[at + 8:at + 8 + n]
        try:
            if t == b"tEXt":
                k, _, v = d.partition(b"\0")
                got[k.decode("latin-1")] = v.decode("utf-8", "replace")
            elif t == b"iTXt":
                k, _, r = d.partition(b"\0")
                z, r = r[0], r[2:]
                r = r.split(b"\0", 2)[2]
                got[k.decode("latin-1")] = (zlib.decompress(r) if z else r).decode("utf-8", "replace")
        except (IndexError, zlib.error):
            pass
        if t == b"IEND":
            break
        at += 12 + n
    for k in ("prompt", "workflow"):
        try:
            o = json.loads(got.get(k) or "")
            if isinstance(o, dict) and o:
                return o
        except ValueError:
            continue
    return None


def to_api(o, info) -> tuple:
    """작업 틀 → (엔진용 흐름, 이 엔진에 없는 부품 이름들). 화면용 꼴이면 info(엔진의 /object_info)를 보고 바꾼다."""
    if not isinstance(o, dict):
        return {}, []
    o = o.get("prompt") if isinstance(o.get("prompt"), dict) else o
    if not isinstance(o.get("nodes"), list):
        wf = {str(k): {"class_type": v["class_type"], "inputs": dict(v.get("inputs") or {})} for k, v in o.items() if isinstance(v, dict) and v.get("class_type")}
        return wf, sorted({v["class_type"] for v in wf.values() if info and v["class_type"] not in info})
    links = {x[0]: x for x in o.get("links") or [] if isinstance(x, list) and len(x) >= 5}
    nodes = {n["id"]: n for n in o["nodes"] if isinstance(n, dict) and "id" in n}
    skip, wf, lost = {"Note", "MarkdownNote", "Reroute", "PrimitiveNode"}, {}, set()

    def source(lid, deep=0):
        x = links.get(lid)
        if not x or deep > 60:
            return None
        n = nodes.get(x[1]) or {}
        if n.get("type") == "Reroute" or n.get("mode") == 4:      # 지나가는 점·꺼 둔 부품은 그 앞으로 거슬러 간다
            ins = [i for i in n.get("inputs") or [] if i.get("link") is not None and (n.get("type") == "Reroute" or i.get("type") == x[5])]
            return source(ins[0]["link"], deep + 1) if ins else None
        if n.get("type") == "PrimitiveNode":
            return ("값", (n.get("widgets_values") or [None])[0])
        return [str(x[1]), x[2]]
    for i, n in nodes.items():
        t = n.get("type")
        if t in skip or n.get("mode") in (2, 4):
            continue
        if t not in info:
            lost.add(str(t))
            continue
        wired, vals, ins = {}, n.get("widgets_values"), {}
        for x in n.get("inputs") or []:
            if x.get("link") is not None:
                s = source(x["link"])
                if s is not None:
                    wired[x["name"]] = s[1] if isinstance(s, tuple) else s
        spec = {**((info[t].get("input") or {}).get("required") or {}), **((info[t].get("input") or {}).get("optional") or {})}
        q = list(vals) if isinstance(vals, list) else []
        for k, d in spec.items():
            kind, opt = (d[0] if d else ""), (d[1] if isinstance(d, list) and len(d) > 1 and isinstance(d[1], dict) else {})
            wid = isinstance(kind, list) or kind in ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO")
            if wid and not opt.get("forceInput"):
                if isinstance(vals, dict):
                    v = vals.get(k, opt.get("default"))
                else:
                    v = q.pop(0) if q else opt.get("default")
                    if (opt.get("control_after_generate") or k in ("seed", "noise_seed")) and q and q[0] in ("fixed", "increment", "decrement", "randomize"):
                        q.pop(0)
                if v is not None:
                    ins[k] = v
            if k in wired:
                ins[k] = wired[k]
        wf[str(i)] = {"class_type": t, "inputs": ins}
    return wf, sorted(lost)


def texts(wf) -> str:
    return "\n".join(v for n in wf.values() for v in n["inputs"].values() if isinstance(v, str))


def adopt(wf, name, folder, known) -> dict:
    """가져온 흐름을 자리로: 말씀·뺄 말·씨앗이 들어갈 칸을 비우고, 모델 칸에 이 파일을, 이 PC 에 같은 이름이 있는 다른 파일은 그 이름으로."""
    wf = copy.deepcopy(wf)

    def writer(ref, deep=0):
        n = wf.get(str(ref[0])) if isinstance(ref, list) and ref else None
        if not n or deep > 12:
            return []
        own = [k for k in ("text", "prompt", "clip_l", "t5xxl", "clip_g", "string", "value") if isinstance(n["inputs"].get(k), str)]
        return [(n, k) for k in own] or [x for v in n["inputs"].values() if isinstance(v, list) for x in writer(v, deep + 1)]
    good, bad = [], []
    for n in wf.values():
        i = n["inputs"]
        good += writer(i.get("positive")) or writer(i.get("conditioning")) if "positive" in i or n["class_type"] == "BasicGuider" else []
        bad += writer(i.get("negative")) if "negative" in i else []
        for k in ("seed", "noise_seed"):
            if isinstance(i.get(k), int):
                i[k] = S
        if n["class_type"] == "LoadImage":
            i["image"] = I
        for k, v in i.items():
            if isinstance(v, str) and re.search(r"(?i)\.(safetensors|gguf|sft|ckpt|pth?)$", v):
                if k in ("ckpt_name", "unet_name", "model_name") and (folder == "checkpoints") == (k == "ckpt_name"):
                    i[k] = name
                else:
                    same = [x for x in known if ms.stem(x).lower() == ms.stem(v).lower()]
                    i[k] = same[0] if same else v
    ids = {id(n) for n, _k in good}
    for n, k in bad:
        if id(n) not in ids:
            n["inputs"][k] = G
    for n, k in good:
        n["inputs"][k] = P
    if not good:
        raise Need("가져온 작업 틀에서 설명이 들어갈 칸을 찾지 못했습니다")
    return wf
