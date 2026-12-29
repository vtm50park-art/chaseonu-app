# -*- coding: utf-8 -*-
"""계열 표 — 모델 계열마다 다른 것(글 해석 · VAE · 샘플러 · 스케줄러 · 걸음 수 · CFG/가이던스 · 크기 · LoRA 거는 법 · 자세 제어 · 참고 인물)을 한 줄씩.

값의 근거: ComfyUI 에 함께 들어 있는 공식 흐름(blueprints/)과 각 모델 카드. 실사 결을 위해 가이던스만 공식 값보다 낮게 잡은 곳이 있다(높을수록 피부가 플라스틱처럼 굳는다).
모든 모델에 같은 값을 쓰지 않는다: 이름에서 빠른 판(turbo · lightning · schnell …)이나 갈래(krea · kontext · base …)가 보이면 그 줄만 덮어쓴다.
"""
from __future__ import annotations

import copy
import re

MP = 1024 * 1024
NEG = "plastic skin, waxy skin, airbrushed, over-smoothed skin, 3d render, cgi, doll-like, oversharpened, hdr, oversaturated, deformed hands, extra fingers, fused fingers, bad anatomy, bad proportions, blurry, lowres, jpeg artifacts, watermark, text, logo"
NEG_QWEN = "低分辨率，低画质，肢体畸形，手指畸形，画面过饱和，蜡像感，人脸无细节，过度光滑，画面具有AI感。构图混乱。文字模糊，扭曲"      # Qwen-Image-2512 공식 흐름의 뺄 말

# steps = (FAST, STANDARD, MASTER) · clip = (여는 노드, type, 짝 이름들) · act = 샘플링 때 1MP 에 드는 작업 메모리(GB) 어림 · sec = 1MP 한 걸음 어림 초(8060S. 실제로 재면 그 값으로 바뀐다)
ROWS = {
    "SD 1.5": dict(latent="EmptyLatentImage", step=64, area=512 * 768, top=640 * 960, clip=("CLIPLoader", "stable_diffusion", ["clip_l"]), vae="sdvae", shift=None, sampler="dpmpp_2m", scheduler="karras", steps=(18, 28, 34), cfg=6.0,
                   guidance=0, neg="text", lora_clip=True, words="tags", control="net", ref="", refine=(2.0, 0.42), act=1.2, sec=0.35),
    "SD 2": dict(latent="EmptyLatentImage", step=64, area=768 * 768, top=768 * 1152, clip=None, vae="", shift=None, sampler="dpmpp_2m", scheduler="karras", steps=(18, 28, 34), cfg=6.5, guidance=0, neg="text", lora_clip=True, words="tags", control="",
                 ref="", refine=(1.6, 0.4), act=1.4, sec=0.4),
    "SDXL 계열": dict(latent="EmptyLatentImage", step=64, area=MP, top=int(1.3 * MP), clip=("DualCLIPLoader", "sdxl", ["clip_l", "clip_g"]), vae="sdxlvae", shift=None, sampler="dpmpp_2m_sde", scheduler="karras", steps=(18, 30, 38), cfg=4.5, guidance=0,
                     neg="text", lora_clip=True, words="tags", control="net", ref="photomaker", refine=(1.5, 0.32), act=2.2, sec=0.9),
    "SD 3": dict(latent="EmptySD3LatentImage", step=64, area=MP, top=int(1.5 * MP), clip=("TripleCLIPLoader", "", ["clip_l", "clip_g", "t5"]), vae="", shift=("ModelSamplingSD3", 3.0), sampler="dpmpp_2m", scheduler="sgm_uniform", steps=(18, 28, 40),
                 cfg=4.0, guidance=0, neg="text", lora_clip=False, words="both", control="net", ref="", refine=(1.4, 0.3), act=2.6, sec=1.8),
    "Flux 1": dict(latent="EmptySD3LatentImage", step=16, area=MP, top=2 * MP, clip=("DualCLIPLoader", "flux", ["clip_l", "t5"]), vae="ae", shift=("ModelSamplingFlux", 1.15), sampler="euler", scheduler="beta", steps=(14, 24, 32), cfg=1.0, guidance=2.6,
                   neg="zero", lora_clip=False, words="words", control="net", ref="redux", refine=(1.4, 0.28), act=3.0, sec=2.6),
    "Flux 2 Dev": dict(latent="EmptyFlux2LatentImage", step=16, area=MP, top=4 * MP, clip=("CLIPLoader", "flux2", ["mistral"]), vae="flux2vae", shift=None, sampler="euler", scheduler="flux2", steps=(12, 20, 32), cfg=1.0, guidance=3.2, neg="zero",
                       lora_clip=False, words="words", control="", ref="latent", refine=(1.4, 0.26), act=4.0, sec=6.0),
    "Flux 2 Klein": dict(latent="EmptyFlux2LatentImage", step=16, area=MP, top=4 * MP, clip=("CLIPLoader", "flux2", ["qwen4b"]), vae="flux2vae", shift=None, sampler="euler", scheduler="flux2", steps=(4, 4, 6), cfg=1.0, guidance=0, neg="zero",
                         lora_clip=False, words="words", control="", ref="latent", refine=(1.4, 0.35), act=3.0, sec=1.4),
    "Qwen-Image": dict(latent="EmptySD3LatentImage", step=16, area=1328 * 1328, top=int(2.2 * MP), clip=("CLIPLoader", "qwen_image", ["qwenvl"]), vae="qwenvae", shift=("ModelSamplingAuraFlow", 3.1), sampler="euler", scheduler="simple",
                       steps=(14, 28, 45), cfg=3.2, guidance=0, neg="text", lora_clip=False, words="words", control="net", ref="", refine=(1.3, 0.28), act=3.6, sec=4.2),
    "Z-Image": dict(latent="EmptySD3LatentImage", step=16, area=int(1.2 * MP), top=2 * MP, clip=("CLIPLoader", "lumina2", ["qwen4b"]), vae="ae", shift=("ModelSamplingAuraFlow", 3.0), sampler="res_multistep", scheduler="simple", steps=(18, 28, 40), cfg=3.6,
                    guidance=0, neg="text", lora_clip=False, words="words", control="patch", ref="", refine=(1.4, 0.3), act=2.4, sec=1.5),
    "Chroma": dict(latent="EmptySD3LatentImage", step=16, area=MP, top=int(1.6 * MP), clip=("CLIPLoader", "chroma", ["t5"]), vae="ae", shift=("ModelSamplingAuraFlow", 1.0), sampler="euler", scheduler="beta", steps=(16, 26, 36), cfg=3.2, guidance=0,
                   neg="text", lora_clip=False, words="words", control="", ref="", refine=(1.4, 0.3), act=3.0, sec=2.4),
    "Lumina 2": dict(latent="EmptySD3LatentImage", step=16, area=MP, top=int(1.6 * MP), clip=("CLIPLoader", "lumina2", ["gemma2b"]), vae="ae", shift=("ModelSamplingAuraFlow", 4.0), sampler="res_multistep", scheduler="simple", steps=(18, 30, 38), cfg=4.0,
                     guidance=0, neg="text", lora_clip=False, words="words", control="", ref="", refine=(1.4, 0.3), act=2.4, sec=1.4),
    "HiDream": dict(latent="EmptySD3LatentImage", step=16, area=MP, top=int(1.6 * MP), clip=("QuadrupleCLIPLoader", "", ["clip_l_hi", "clip_g_hi", "t5", "llama8b"]), vae="ae", shift=("ModelSamplingSD3", 3.0), sampler="uni_pc", scheduler="simple",
                    steps=(24, 40, 50), cfg=5.0, guidance=0, neg="text", lora_clip=False, words="words", control="", ref="", refine=(1.4, 0.3), act=3.4, sec=4.0),
    "Anima": dict(latent="EmptyLatentImage", step=16, area=MP, top=int(1.5 * MP), clip=("CLIPLoader", "stable_diffusion", ["qwen06"]), vae="qwenvae", shift=None, sampler="er_sde", scheduler="simple", steps=(18, 30, 36), cfg=4.0, guidance=0, neg="text",
                  lora_clip=False, words="tags", control="", ref="", refine=(1.4, 0.3), act=2.0, sec=1.0),
}
ROWS["Flux 2"] = ROWS["Flux 2 Dev"]
VIDEO = ("Wan", "LTX", "Hunyuan 영상")

_FAST = re.compile(r"(?i)lightning|turbo|hyper|(?<![a-z])lcm(?![a-z])|dmd|distill|rapid|(?<!\d)([48])[\W_]*steps?")


def ready(family) -> bool:
    return family in ROWS


def row(e) -> dict:
    """모델 하나(entry)에 맞는 값 한 벌. 이름에서 빠른 판·갈래를 읽어 그 칸만 바꾼다."""
    f, n = e["family"], re.split(r"[\\/]", str(e["name"]))[-1]
    r = copy.deepcopy(ROWS[f])
    r["family"], r["kind"] = f, ""
    fast = _FAST.search(n)
    s4 = bool(re.search(r"(?i)(?<!\d)4[\W_]*steps?", n))

    def put(kind, **kv):
        r.update(kv, kind=kind)
    if f in ("SDXL 계열", "SD 1.5") and fast:
        k = 4 if s4 else 8
        put("빠른 판", steps=(k, k, k + 2), cfg=1.0 if s4 else 1.5, sampler="euler", scheduler="sgm_uniform", refine=(1.4, 0.35))
    elif f == "SD 3" and fast:
        put("빠른 판", steps=(4, 6, 8), cfg=1.0, sampler="euler", scheduler="simple")
    elif f == "Flux 1":
        if re.search(r"(?i)schnell", n):
            put("schnell", steps=(4, 4, 6), guidance=0, shift=None, scheduler="simple", ref="")
        elif re.search(r"(?i)kontext", n):
            put("kontext", guidance=2.5, scheduler="simple", ref="kontext", control="")
        elif re.search(r"(?i)krea", n):
            put("krea", guidance=3.8, steps=(16, 28, 36))
        elif fast:
            put("빠른 판", steps=(8, 8, 10), scheduler="simple")
        if re.search(r"(?i)(?<![a-z])fill(?![a-z])", n):
            put("fill")
    elif f == "Flux 2 Klein":
        if e.get("sub") == "9b":
            r["clip"] = ("CLIPLoader", "flux2", ["qwen8b"])
            r["sec"] = 2.4
        if re.search(r"(?i)(?<![a-z])base(?![a-z])", n):
            put("base", steps=(14, 24, 32), cfg=4.0, neg="text", refine=(1.4, 0.28))
    elif f in ("Flux 2 Dev", "Flux 2") and fast:
        put("빠른 판", steps=(8, 8, 10))
    elif f == "Qwen-Image":
        if re.search(r"(?i)edit", n):
            put("edit", steps=(16, 28, 40), ref="qwen_edit", area=MP, control="")
        if fast:
            put("빠른 판", steps=(4, 4, 6) if s4 else (8, 8, 10), cfg=1.0, neg="zero")
    elif f == "Z-Image" and (fast or not re.search(r"(?i)(?<![a-z])base(?![a-z])|z[\W_]*image(?:[\W_]*(?:bf16|fp16|fp8|int8|q\d).*)?$", re.sub(r"\.\w+$", "", n))):
        put("turbo", steps=(8, 8, 9), cfg=1.0, neg="zero", refine=(1.4, 0.33))
    elif f in ("Chroma", "HiDream") and fast:
        put("빠른 판", steps=(8, 10, 14), cfg=1.0, neg="zero", **({"sampler": "lcm", "scheduler": "normal", "shift": ("ModelSamplingSD3", 6.0)} if f == "HiDream" else {}))
    if f == "HiDream" and not fast and re.search(r"(?i)(?<![a-z])dev(?![a-z])", n):
        put("dev", steps=(20, 28, 28), cfg=1.0, neg="zero", sampler="lcm", scheduler="normal", shift=("ModelSamplingSD3", 6.0))
    if r["cfg"] <= 1:      # CFG 를 쓰지 않는 모델에는 뺄 말을 보내지 않는다
        r["neg"] = "zero"
    r["negative"] = "" if r["neg"] == "zero" else NEG_QWEN if f == "Qwen-Image" else NEG
    return r


# ---------------------------------------------------------------- 자세·깊이 제어 파일: 계열마다 이름 꼴
CONTROL = {
    "SD 1.5": {"pose": r"(?i)(sd15|v11|sd[\W_]*1).*(open)?pose|(open)?pose.*(sd15|v11)", "depth": r"(?i)(sd15|v11).*depth|depth.*(sd15|v11)", "canny": r"(?i)(sd15|v11).*canny|canny.*(sd15|v11)"},
    "SDXL 계열": {"pose": r"(?i)(xl).*(open)?pose|(open)?pose.*xl", "depth": r"(?i)xl.*depth|depth.*xl", "canny": r"(?i)xl.*canny|canny.*xl", "union": r"(?i)(xl.*(union|promax)|(union|promax).*xl)"},
    "SD 3": {"depth": r"(?i)sd[\W_]*3.*depth", "canny": r"(?i)sd[\W_]*3.*canny"},
    "Flux 1": {"pose": r"(?i)flux(?![\W_]*2).*pose", "depth": r"(?i)flux(?![\W_]*2).*depth", "canny": r"(?i)flux(?![\W_]*2).*canny", "union": r"(?i)flux(?![\W_]*2).*union"},
    "Qwen-Image": {"pose": r"(?i)qwen.*pose", "depth": r"(?i)qwen.*depth", "canny": r"(?i)qwen.*canny", "union": r"(?i)qwen.*union"},
    "Z-Image": {"union": r"(?i)z[\W_]*image.*(union|control)"},
}
UNION_TYPE = {"pose": "openpose", "depth": "depth", "canny": "canny/lineart/anime_lineart/mlsd"}


def control_file(r, have, what) -> dict | None:
    """이 계열로 what(pose · depth · canny)을 잡아 줄 파일 {file, union, way}. 없으면 None."""
    way = r.get("control")
    if not way:
        return None
    names = have("model_patches") if way == "patch" else have("controlnet")
    for k in (what, "union"):
        rx = CONTROL.get(r["family"], {}).get(k)
        hit = sorted(n for n in names if rx and re.search(rx, n))
        if hit:
            return {"file": hit[0], "union": k == "union" and r["family"] in ("SDXL 계열", "Flux 1"), "way": way}
    return None


def ref_file(r, have) -> dict | None:
    """참고 인물을 잡아 주는 길 {way, files}. 파일이 더 필요한데 없으면 None."""
    way = r.get("ref")
    if way in ("latent", "kontext", "qwen_edit"):      # 모델이 스스로 참고 그림을 읽는다
        return {"way": way, "files": {}}
    find = lambda d, rx: next((n for n in sorted(have(d)) if re.search(rx, n)), "")      # noqa: E731
    if way == "photomaker":
        f = find("photomaker", r"(?i)photomaker")
        return {"way": way, "files": {"photomaker": f}} if f else None
    if way == "redux":
        s, c = find("style_models", r"(?i)redux"), find("clip_vision", r"(?i)sigclip|siglip")
        return {"way": way, "files": {"style": s, "vision": c}} if s and c else None
    return None


def size(r, ratio, area=None) -> tuple:
    """비율과 넓이 → 이 계열이 좋아하는 배수의 (가로, 세로). 넓이는 그 계열이 견디는 데까지만."""
    a = min(area or r["area"], r["top"])
    st = r["step"]
    w = (a * ratio[0] / ratio[1]) ** 0.5
    h = a / w
    f = lambda v: max(st * 4, round(v / st) * st)      # noqa: E731
    return int(f(w)), int(f(h))
