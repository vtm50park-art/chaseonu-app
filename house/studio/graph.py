# -*- coding: utf-8 -*-
"""작업 틀의 심장 — 계열 표(families)와 정해진 값(S)으로 ComfyUI 엔진용 그래프를 단계마다 하나씩 짠다. 기본 노드만으로 끝까지 간다.

단계: 바탕(base) → 크게 다시 다듬기(refine) → 얼굴·손(region) → 확대(upscale) → 색과 질감(finish). 단계마다 따로 넣고 따로 끝나므로,
뒤 단계가 멈춰도 앞 단계 그림이 남고, 단계 사이에 메모리를 비울 수 있고, 전후를 나란히 볼 수 있다.
S = {model:{name,folder,whole}, row, parts:{짝:파일}, loras:[{file,model,clip}], positive, negative, width, height, steps, cfg, guidance, sampler, scheduler, seed, tile, te_cpu, control, refs, …}
"""
from __future__ import annotations

import math

import flows

Need = flows.Need


class G(dict):
    """노드를 차례로 더하는 그래프. add → [번호, 0]."""

    def add(self, cls, **inputs):
        k = str(len(self) + 1)
        self[k] = {"class_type": cls, "inputs": inputs}
        return [k, 0]

    def name(self, ref, title):
        self[ref[0]]["_meta"] = {"title": title}
        return ref


def nth(ref, i):
    return [ref[0], i]


# ---------------------------------------------------------------- 여는 부분
def load(g, S, inpaint=False) -> dict:
    """모델 · 글 해석 · VAE 를 열고 LoRA 를 차례로 건 뒤 계열의 시프트까지. {model, clip, vae}"""
    r, m, p = S["row"], S["model"], S["parts"]
    dev = "cpu" if S.get("te_cpu") else "default"
    if m["folder"] == "checkpoints":
        a = g.add("CheckpointLoaderSimple", ckpt_name=m["name"])
        clip, vae = nth(a, 1), nth(a, 2)
    else:
        a = g.add("UnetLoaderGGUF", unet_name=m["name"]) if m["name"].lower().endswith(".gguf") else g.add("UNETLoader", unet_name=m["name"], weight_dtype=S.get("weight_dtype") or "default")
        clip = vae = None
    if m["folder"] != "checkpoints" or not m.get("whole"):
        if not r["clip"] or not r["vae"]:
            raise Need("이 계열은 한 파일짜리(checkpoints)여야 합니다")
        node, typ, keys = r["clip"]
        fs = [_part(p, k) for k in keys]
        if node == "CLIPLoader":
            clip = g.add(node, clip_name=fs[0], type=typ, device=dev)
        elif node == "DualCLIPLoader":
            clip = g.add(node, clip_name1=fs[0], clip_name2=fs[1], type=typ, device=dev)
        else:
            clip = g.add(node, **{f"clip_name{i + 1}": f for i, f in enumerate(fs)})
        vae = g.add("VAELoader", vae_name=_part(p, r["vae"]))
    elif p.get("vae_own"):      # 주인이 따로 고른 VAE
        vae = g.add("VAELoader", vae_name=p["vae_own"])
    model = a
    for x in S.get("loras") or []:
        if r["lora_clip"] and x.get("clip"):
            model = g.add("LoraLoader", model=model, clip=clip, lora_name=x["file"], strength_model=float(x["model"]), strength_clip=float(x["clip"]))
            clip = nth(model, 1)
        else:
            model = g.add("LoraLoaderModelOnly", model=model, lora_name=x["file"], strength_model=float(x["model"]))
    return {"model": model, "clip": clip, "vae": vae, "raw": model}


def _part(p, k):
    if not p.get(k):
        raise Need(f"함께 있어야 하는 {flows.PARTS[k][4]} 파일이 아직 없습니다")
    return p[k]


def shift(g, S, model, w, h):
    """계열의 시그마 시프트. Flux 1 은 그릴 크기에 따라 달라진다."""
    x = S["row"]["shift"]
    if not x:
        return model
    if x[0] == "ModelSamplingFlux":
        return g.add("ModelSamplingFlux", model=model, max_shift=x[1], base_shift=0.5, width=w, height=h)
    return g.add(x[0], model=model, shift=float(x[1]))


def words(g, S, c, text=None) -> tuple:
    """(좋은 말, 뺄 말). CFG 를 쓰지 않으면 뺄 말 자리는 빈 값(ConditioningZeroOut)이고 글은 보내지 않는다."""
    pos = g.name(g.add("CLIPTextEncode", text=text if text is not None else S["positive"], clip=c["clip"]), "설명")
    neg = g.add("ConditioningZeroOut", conditioning=pos) if S["cfg"] <= 1 else g.name(g.add("CLIPTextEncode", text=S["negative"], clip=c["clip"]), "뺄 말")
    if S.get("guidance"):
        pos = g.add("FluxGuidance", conditioning=pos, guidance=float(S["guidance"]))
    return pos, neg


def sample(g, S, model, pos, neg, latent, w, h, denoise=1.0, steps=None, seed=None):
    """그리기. Flux 2 는 크기를 아는 자기 스케줄러를, 나머지는 KSampler 를 쓴다."""
    steps, seed = int(steps or S["steps"]), int(S["seed"] if seed is None else seed)
    if S["scheduler"] == "flux2":
        guide = g.add("BasicGuider", model=model, conditioning=pos) if S["cfg"] <= 1 else g.add("CFGGuider", model=model, positive=pos, negative=neg, cfg=float(S["cfg"]))
        n = steps if denoise >= 1 else max(steps, math.ceil(steps / max(denoise, 0.05)))
        sig = g.add("Flux2Scheduler", steps=n, width=w, height=h)
        if denoise < 1:
            sig = nth(g.add("SplitSigmasDenoise", sigmas=sig, denoise=round(float(denoise), 3)), 1)
        return g.add("SamplerCustomAdvanced", noise=g.add("RandomNoise", noise_seed=seed), guider=guide, sampler=g.add("KSamplerSelect", sampler_name=S["sampler"]), sigmas=sig, latent_image=latent)
    return g.add("KSampler", model=model, positive=pos, negative=neg, latent_image=latent, seed=seed, steps=steps, cfg=float(S["cfg"]), sampler_name=S["sampler"], scheduler=S["scheduler"], denoise=round(float(denoise), 3))


def decode(g, S, latent, vae, w, h):
    if S.get("tile") or w * h > S.get("tile_over", 1.7e6):
        t = 512 if S.get("tile") == "small" else 768
        return g.add("VAEDecodeTiled", samples=latent, vae=vae, tile_size=t, overlap=96, temporal_size=64, temporal_overlap=8)
    return g.add("VAEDecode", samples=latent, vae=vae)


def encode(g, S, image, vae, w, h):
    if S.get("tile") or w * h > S.get("tile_over", 1.7e6):
        return g.add("VAEEncodeTiled", pixels=image, vae=vae, tile_size=512, overlap=64, temporal_size=64, temporal_overlap=8)
    return g.add("VAEEncode", pixels=image, vae=vae)


def show(g, image, title):
    """그 자리의 그림을 엔진의 임시 폴더에. 다음 단계는 이 파일을 바로 읽는다."""
    return g.name(g.add("PreviewImage", images=image), title)


def open_image(g, name):
    return g.add("LoadImage", image=name)


# ---------------------------------------------------------------- 참고 인물 · 자세
def person(g, S, c, pos, neg, w, h):
    """참고 그림의 사람을 지킨다. 계열마다 길이 다르다."""
    ref = S.get("person")
    if not ref:
        return pos, neg
    way = ref["way"]
    for name in ref["images"][:3]:
        im = open_image(g, name)
        if way in ("latent", "kontext"):
            im = g.add("FluxKontextImageScale", image=im) if way == "kontext" else g.add("ImageScaleToTotalPixels", image=im, upscale_method="lanczos", megapixels=1.0, resolution_steps=16)
            la = g.add("VAEEncode", pixels=im, vae=c["vae"])
            pos = g.add("ReferenceLatent", conditioning=pos, latent=la)
            if S["cfg"] > 1:
                neg = g.add("ReferenceLatent", conditioning=neg, latent=la)
        elif way == "redux":
            v = g.add("CLIPVisionEncode", clip_vision=g.add("CLIPVisionLoader", clip_name=ref["files"]["vision"]), image=im, crop="center")
            pos = g.add("StyleModelApply", conditioning=pos, style_model=g.add("StyleModelLoader", style_model_name=ref["files"]["style"]), clip_vision_output=v, strength=float(ref.get("strength", 0.6)), strength_type="attn_bias")
    return pos, neg


def person_words(g, S, c) -> tuple | None:
    """글과 참고 그림을 함께 읽는 계열(Qwen-Image-Edit · PhotoMaker)."""
    ref = S.get("person")
    if not ref or ref["way"] not in ("qwen_edit", "photomaker"):
        return None
    ims = [open_image(g, n) for n in ref["images"][:3]]
    if ref["way"] == "photomaker":
        # 사람을 가리키는 낱말 바로 뒤에 photomaker 가 와야 한다
        text = S["positive"] if "photomaker" in S["positive"] else "photograph of a person photomaker, " + S["positive"]
        pos = g.add("PhotoMakerEncode", photomaker=g.add("PhotoMakerLoader", photomaker_model_name=ref["files"]["photomaker"]), image=ims[0], clip=c["clip"], text=text)
        return pos, g.add("CLIPTextEncode", text=S["negative"], clip=c["clip"]) if S["cfg"] > 1 else g.add("ConditioningZeroOut", conditioning=pos)
    k = {f"image{i + 1}": g.add("FluxKontextImageScale", image=im) for i, im in enumerate(ims)}
    pos = g.add("TextEncodeQwenImageEditPlus", clip=c["clip"], prompt=S["positive"], vae=c["vae"], **k)
    neg = g.add("ConditioningZeroOut", conditioning=pos) if S["cfg"] <= 1 else g.add("TextEncodeQwenImageEditPlus", clip=c["clip"], prompt=S["negative"], vae=c["vae"], **k)
    f = lambda x: g.add("FluxKontextMultiReferenceLatentMethod", conditioning=x, reference_latents_method="index_timestep_zero")      # noqa: E731
    return f(pos), f(neg)


def control(g, S, c, model, pos, neg, w, h):
    """자세·깊이 그림으로 구도를 잡는다."""
    x = S.get("control")
    if not x:
        return model, pos, neg
    im = g.add("ImageScale", image=open_image(g, x["image"]), upscale_method="lanczos", width=w, height=h, crop="center")
    if x["way"] == "patch":
        return g.add("QwenImageDiffsynthControlnet", model=model, model_patch=g.add("ModelPatchLoader", name=x["file"]), vae=c["vae"], image=im, strength=float(x["strength"])), pos, neg
    n = g.add("ControlNetLoader", control_net_name=x["file"])
    if x.get("union"):
        from . import families
        n = g.add("SetUnionControlNetType", control_net=n, type=families.UNION_TYPE.get(x["what"], "auto"))
    a = g.add("ControlNetApplyAdvanced", positive=pos, negative=neg, control_net=n, image=im, strength=float(x["strength"]), start_percent=0.0, end_percent=float(x.get("until", 0.6)), vae=c["vae"])
    return model, a, nth(a, 1)


# ---------------------------------------------------------------- 단계
def base(S) -> G:
    g = G()
    w, h, c = S["width"], S["height"], load(g, S)
    got = person_words(g, S, c)
    pos, neg = got if got else words(g, S, c)
    pos, neg = person(g, S, c, pos, neg, w, h)
    model, pos, neg = control(g, S, c, shift(g, S, c["model"], w, h), pos, neg, w, h)
    if S["row"]["ref"] == "qwen_edit":
        model = g.add("CFGNorm", model=model, strength=1.0)
    la = g.add(S["row"]["latent"], width=w, height=h, batch_size=1)
    show(g, decode(g, S, sample(g, S, model, pos, neg, la, w, h), c["vae"], w, h), "바탕")
    return g


def refine(S, image, w, h, denoise, steps) -> G:
    """바탕 그림을 키운 뒤 같은 모델로 조금만 다시 그려 결을 채운다."""
    g = G()
    c = load(g, S)
    pos, neg = words(g, S, c)
    big = g.add("ImageScale", image=open_image(g, image), upscale_method="lanczos", width=w, height=h, crop="disabled")
    out = sample(g, S, shift(g, S, c["model"], w, h), pos, neg, encode(g, S, big, c["vae"], w, h), w, h, denoise, steps)
    show(g, decode(g, S, out, c["vae"], w, h), "다듬은 그림")
    return g


def region(S, image, box, text, denoise, steps, side, seed) -> G:
    """한 군데(얼굴·손)만 오려 크게 보고 조금 다시 그린 뒤, 가장자리를 녹여 제자리에 붙인다. 고치기 전 조각도 같이 내놓아 견준다."""
    x, y, bw, bh = box
    k = side / max(bw, bh)
    st = max(16, S["row"]["step"] if S["row"]["step"] <= 16 else 16)
    w, h = max(st, round(bw * k / st) * st), max(st, round(bh * k / st) * st)
    g = G()
    c = load(g, S)
    pos, neg = words(g, S, c, text)
    src = open_image(g, image)
    cut = g.add("ImageCrop", image=src, width=bw, height=bh, x=x, y=y)
    big = g.add("ImageScale", image=cut, upscale_method="lanczos", width=w, height=h, crop="disabled")

    def soft(a, b):
        fx, fy = max(1, a // 6), max(1, b // 6)
        return g.add("FeatherMask", mask=g.add("SolidMask", value=1.0, width=a, height=b), left=fx, top=fy, right=fx, bottom=fy)
    la = g.add("SetLatentNoiseMask", samples=encode(g, S, big, c["vae"], w, h), mask=soft(w, h))
    model = g.add("DifferentialDiffusion", model=shift(g, S, c["model"], w, h), strength=1.0)
    im = decode(g, S, sample(g, S, model, pos, neg, la, w, h, denoise, steps, seed), c["vae"], w, h)
    back = g.add("ImageScale", image=im, upscale_method="lanczos", width=bw, height=bh, crop="disabled")
    out = g.add("ImageCompositeMasked", destination=src, source=back, x=x, y=y, resize_source=False, mask=soft(bw, bh))
    see = lambda im: g.add("ImageScale", image=im, upscale_method="area", width=max(1, round(bw * 320 / max(bw, bh))), height=max(1, round(bh * 320 / max(bw, bh))), crop="disabled")      # noqa: E731
    show(g, out, "고친 그림")
    show(g, see(cut), "전")
    show(g, see(g.add("ImageCrop", image=out, width=bw, height=bh, x=x, y=y)), "후")
    return g


def upscale(image, w, h, model="", mix=0.65) -> G:
    """확대. 확대 모델은 매끈하게 밀거나 과하게 또렷하게 만드는 버릇이 있어 원래 결과 섞는다(mix = 확대 모델 몫)."""
    g = G()
    src = open_image(g, image)
    plain = g.add("ImageScale", image=src, upscale_method="lanczos", width=w, height=h, crop="disabled")
    if model:
        big = g.add("ImageScale", image=g.add("ImageUpscaleWithModel", upscale_model=g.add("UpscaleModelLoader", model_name=model), image=src), upscale_method="lanczos", width=w, height=h, crop="disabled")
        plain = g.add("ImageBlend", image1=plain, image2=big, blend_factor=float(mix), blend_mode="normal")
    show(g, plain, "확대")
    return g


def finish(image, w, h, f, seed) -> G:
    """색과 질감. 기본 노드만: 과한 선명함 빼기 → 대비·채도·따뜻함 → 빛 번짐 → 필름 그레인(밝은 곳·어두운 곳보다 가운데 톤에 앉는다)."""
    g = G()
    im = open_image(g, image)
    v = lambda k: float(f.get(k) or 0)      # noqa: E731
    if v("soft") > 0:
        im = g.add("ImageBlend", image1=im, image2=g.add("ImageBlur", image=im, blur_radius=1, sigma=0.8), blend_factor=min(1.0, v("soft")), blend_mode="normal")
    if f.get("contrast") and abs(v("contrast") - 1) > 0.004:
        im = g.add("AdjustContrast", images=im, factor=v("contrast"))
    if f.get("saturation") and v("saturation") < 0.996:
        im = g.add("ImageBlend", image1=im, image2=g.add("ImageRGBToYUV", image=im), blend_factor=round(1 - v("saturation"), 3), blend_mode="normal")
    if abs(v("warmth")) > 0.004:
        t = min(1.0, abs(v("warmth")))
        tint = (0x80 + int(40 * t), 0x80 + int(8 * t), 0x80 - int(40 * t)) if v("warmth") > 0 else (0x80 - int(34 * t), 0x80, 0x80 + int(38 * t))
        im = g.add("ImageBlend", image1=im, image2=g.add("EmptyImage", width=w, height=h, batch_size=1, color=tint[0] << 16 | tint[1] << 8 | tint[2]), blend_factor=0.5, blend_mode="soft_light")
    if v("bloom") > 0:
        im = g.add("ImageBlend", image1=im, image2=g.add("ImageBlur", image=im, blur_radius=21, sigma=6.0), blend_factor=min(0.4, v("bloom")), blend_mode="screen")
    if v("grain") > 0:
        size = max(1.0, v("grain_size") or 1.0)
        gw, gh = max(64, round(w / size)), max(64, round(h / size))
        n = g.add("ImageAddNoise", image=g.add("EmptyImage", width=gw, height=gh, batch_size=1, color=0x808080), seed=int(seed) & 0xFFFFFFFF, strength=0.22)
        n = g.add("ImageBlend", image1=n, image2=g.add("ImageRGBToYUV", image=n), blend_factor=0.75, blend_mode="normal")      # 색 노이즈는 조금만
        if size > 1:
            n = g.add("ImageScale", image=n, upscale_method="bicubic", width=w, height=h, crop="disabled")
        im = g.add("ImageBlend", image1=im, image2=n, blend_factor=min(1.0, v("grain")), blend_mode="soft_light")
    show(g, im, "마무리")
    return g


# ---------------------------------------------------------------- 찾기(얼굴 · 손)와 자세 뽑기
def find(image, what, d) -> G:
    """얼굴(face)·손(hand)이 어디 있나. d = {way, file}: sam3 · mediapipe · impact(있을 때만)."""
    g = G()
    im = open_image(g, image)
    if d["way"] == "sam3":
        a = g.add("CheckpointLoaderSimple", ckpt_name=d["file"])
        c = g.add("CLIPTextEncode", text={"face": "face:6", "hand": "hand:6"}[what], clip=nth(a, 1))
        b = nth(g.add("SAM3_Detect", model=a, image=im, conditioning=c, threshold=0.5, refine_iterations=0, individual_masks=False), 1)
        g.name(g.add("PreviewAny", source=b), "자리")
    elif d["way"] == "mediapipe":
        b = nth(g.add("MediaPipeFaceLandmarker", face_detection_model=g.add("LoadMediaPipeFaceLandmarker", model_name=d["file"]), image=im, detector_variant="both", num_faces=6, min_confidence=0.5, missing_frame_fallback="empty"), 1)
        g.name(g.add("PreviewAny", source=b), "자리")
    else:
        m = g.add("BboxDetectorCombined_v2", bbox_detector=g.add("UltralyticsDetectorProvider", model_name=d["file"]), image=im, threshold=0.5, dilation=0)
        show(g, g.add("ImageScaleToTotalPixels", image=g.add("MaskToImage", mask=m), upscale_method="area", megapixels=0.06, resolution_steps=1), "가림")
    return g


def pose_map(image, what, d) -> G:
    """참고 사진 → 자세·깊이·윤곽 그림."""
    g = G()
    im = g.add("ImageScaleToTotalPixels", image=open_image(g, image), upscale_method="lanczos", megapixels=1.0, resolution_steps=16)
    if d["way"] == "canny":
        o = g.add("Canny", image=im, low_threshold=0.25, high_threshold=0.6)
    elif d["way"] == "da3":
        o = g.add("DA3Render", **{"da3_geometry": g.add("DA3Inference", da3_model=g.add("LoadDA3Model", model_name=d["file"], weight_dtype="default"), image=im, resolution=504, resize_method="upper_bound_resize", mode="mono"), "output": "depth",
                                  "output.normalization": "v2_style", "output.apply_sky_clip": False})
    elif d["way"] == "sdpose":
        a = g.add("CheckpointLoaderSimple", ckpt_name=d["file"])
        k = g.add("SDPoseKeypointExtractor", model=a, vae=nth(a, 2), image=im, batch_size=1)
        o = g.add("SDPoseDrawKeypoints", keypoints=k, draw_body=True, draw_hands=True, draw_face=False, draw_feet=True, stick_width=4, face_point_size=2, score_threshold=0.4, draw_head=True)
    else:
        o = g.add(d["way"], image=im, resolution=1024, **({"detect_hand": "enable", "detect_body": "enable", "detect_face": "disable"} if "Pose" in d["way"] else {}))
    show(g, o, "자세")
    return g
