# -*- coding: utf-8 -*-
"""영상 — 사진(또는 글)에서 컷 하나, 그리고 그 뒤의 마무리 단계.

만들기: Wan 2.1 · 2.2(두 파일 한 벌 · 5B) · LTX(옛 한 파일 · 소리까지 뽑는 2.x) · HunyuanVideo(1 · 1.5), 사진에서(I2V)·글에서(T2V).
마무리(단계마다 따로 돌고 사이에 메모리를 비운다): 프레임 사이 채우기 → 확대 → 떨림·깜빡임과 색 맞춤 → 필름 그레인.
사진에서 시작하면 얼굴·옷·원단 결은 사진에서 온다. 글에는 겉모습을 다시 적지 않고 움직임만 적는다(다시 적으면 다른 사람으로 흐른다).
영상용 LoRA 는 영상 계열끼리만 맞다. Wan 2.2 는 높은 잡음 · 낮은 잡음 두 본체에 따로 건다(이름의 high · low 를 본다).
"""
from __future__ import annotations

import copy
import re

import flows

from .graph import G, Need, nth, open_image, show

# step 크기 배수 · by 프레임 배수(+1) · area (FAST, STANDARD, MASTER) 넓이 · steps 걸음 · best 한 번에 뽑기 좋은 초 · longest 한 번에 견디는 프레임 · act 1MP·1프레임 작업 메모리 어림(GB) · sec 1MP·1프레임·한 걸음 어림 초
ROWS = {
    "wan22": dict(name="Wan 2.2", step=16, by=4, fps=16, area=(576 * 320, 832 * 480, 1280 * 720), steps=(10, 20, 30), cfg=3.5, shift=5.0, sampler="euler", scheduler="simple", best=5, longest=121, act=0.2, sec=0.55, sound=False),
    "wan21": dict(name="Wan 2.1", step=16, by=4, fps=16, area=(576 * 320, 832 * 480, 1280 * 720), steps=(14, 26, 36), cfg=5.5, shift=5.0, sampler="uni_pc", scheduler="simple", best=5, longest=121, act=0.2, sec=0.55, sound=False),
    "wan5b": dict(name="Wan 2.2 5B", step=32, by=4, fps=24, area=(832 * 480, 1280 * 704, 1280 * 704), steps=(12, 22, 34), cfg=5.0, shift=8.0, sampler="uni_pc", scheduler="simple", best=5, longest=121, act=0.08, sec=0.12, sound=False),
    "ltx": dict(name="LTX", step=32, by=8, fps=24, area=(512 * 320, 768 * 512, 1216 * 704), steps=(16, 30, 40), cfg=3.0, shift=0, sampler="euler", scheduler="ltx", best=5, longest=257, act=0.05, sec=0.05, sound=False),
    "ltxav": dict(name="LTX 2.x", step=32, by=8, fps=24, area=(768 * 448, 1280 * 704, 1920 * 1088), steps=(14, 30, 40), cfg=3.0, shift=0, sampler="euler", scheduler="ltx", best=6, longest=361, act=0.09, sec=0.14, sound=True),
    "hunyuan": dict(name="HunyuanVideo", step=16, by=4, fps=24, area=(576 * 320, 848 * 480, 1280 * 720), steps=(12, 24, 40), cfg=1.0, shift=7.0, sampler="euler", scheduler="simple", best=5, longest=129, act=0.2, sec=0.5, sound=False),
    "hunyuan15": dict(name="HunyuanVideo 1.5", step=16, by=4, fps=24, area=(576 * 320, 848 * 480, 1280 * 720), steps=(14, 28, 50), cfg=6.0, shift=7.0, sampler="euler", scheduler="simple", best=5, longest=121, act=0.14, sec=0.3, sound=False),
}
VIDEO_FAMS = ("Wan", "LTX", "Hunyuan 영상")
NEG = "static, frozen, morphing face, changing identity, changing clothes, flickering, warped hands, extra limbs, plastic skin, oversaturated, overexposed, subtitles, watermark, low quality, jittery motion"
NEG_WAN = "色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走"      # Wan 공식 뺄 말

MOTIONS = {      # 고르는 이름 → (화면 글, 움직임 말)
    "subtle": ("가만히 숨 쉬기", "The subject stays almost still, breathing naturally, a small shift of weight, blinking, hair moving slightly in the air"),
    "runway": ("런웨이 걷기", "The model walks toward the camera on the runway with a steady confident stride, heel to toe, hips and shoulders in natural counter-rotation, arms swinging lightly, fabric reacting to every step"),
    "turn": ("돌아서기", "The model slowly turns from front to side and back, the garment swinging and settling with real weight"),
    "pose": ("자세 바꾸기", "The model changes from one editorial pose to another, unhurried, hands moving naturally, eyes returning to the lens"),
    "street": ("거리 걷기", "The person walks along the street at a relaxed pace, looking around, clothes and hair moving with the wind"),
    "beauty": ("얼굴 가까이", "A slow blink, a slight turn of the head, light sliding across the skin, lips parting a little, natural micro expressions"),
    "fabric": ("원단·제품", "The fabric moves softly in a light breeze, folds opening and closing, light travelling over the weave; the product itself keeps its exact shape"),
    "dance": ("춤", "The performer dances to the beat with clear weight shifts, knees and shoulders loose, every move landing and rebounding naturally"),
    "sing": ("노래하기", "The performer sings with feeling, chest rising with each breath, small head movements on the beat, one hand gesturing"),
    "daily": ("일상 몸짓", "An ordinary unposed moment, the person laughs softly, fixes their hair, glances at the phone camera and away"),
    "act": ("연기", "A quiet dramatic beat, the eyes move first, then the head follows, a held breath let go, tension in the jaw releasing"),
}
CAMERAS = {
    "still": ("고정", "locked-off camera on a tripod"), "in": ("돌리 인", "slow smooth dolly in"), "out": ("돌리 아웃", "slow smooth dolly out"), "left": ("왼쪽 트래킹", "camera trucks slowly to the left"), "right": ("오른쪽 트래킹", "camera trucks slowly to the right"),
    "orbit": ("오빗", "slow orbit around the subject, background parallax"), "follow": ("앞에서 따라가기", "camera moves backward in front of the subject at walking speed, keeping the distance"), "behind": ("뒤에서 따라가기", "camera follows behind the subject at walking speed"),
    "up": ("크레인 업", "slow crane up"), "down": ("크레인 다운", "slow crane down"), "tilt": ("틸트 업", "slow tilt up from the shoes to the face"), "hand": ("핸드헬드", "handheld camera with subtle natural shake"), "whip": ("휩 팬", "a quick whip pan that settles on the subject"),
    "slider": ("슬라이더", "low slider move past a blurred foreground"),
}
_MOTION_KO = (("runway", r"런웨이|캣워크|워킹|runway|catwalk"), ("dance", r"춤|댄스|안무|danc"), ("sing", r"노래|부르|립싱크|sing"), ("street", r"거리.*걷|걷|산책|walk"), ("turn", r"돌아서|뒤돌|한\s*바퀴|turn"), ("beauty", r"눈\s*깜|표정|얼굴\s*가까|blink"), ("fabric", r"원단|펄럭|나부|제품|fabric"),
              ("pose", r"포즈|자세\s*바꾸|pose"), ("daily", r"일상|웃|브이로그|laugh"), ("act", r"연기|감정|눈물|act"), ("subtle", r"가만히|숨|정지|still"))
_CAMERA_KO = (("hand", r"핸드\s*헬드|손에\s*든|handheld"), ("in", r"돌리\s*인|다가가|줌\s*인|dolly\s*in|push\s*in"), ("out", r"돌리\s*아웃|물러|멀어|줌\s*아웃|dolly\s*out|pull"), ("orbit", r"오빗|둘레|빙\s*돌|주위를|orbit"), ("behind", r"뒤에서\s*따라|from behind"), ("follow", r"따라가|팔로우|follow"),
              ("tilt", r"틸트|신발부터|발끝부터|tilt"), ("up", r"크레인\s*업|올라가|crane\s*up"), ("down", r"크레인\s*다운|내려오|crane\s*down"), ("left", r"왼쪽"), ("right", r"오른쪽"), ("whip", r"휩|whip"), ("slider", r"슬라이더|slider"), ("still", r"고정|삼각대|locked"))


def hear(text) -> dict:
    """말 → {motion, camera}. 들은 것만."""
    pick = lambda t: next((k for k, rx in t if re.search("(?i)" + rx, str(text or ""))), "")      # noqa: E731
    return {k: v for k, v in (("motion", pick(_MOTION_KO)), ("camera", pick(_CAMERA_KO))) if v}


def which(e) -> tuple:
    """모델 하나(entry) → (줄 이름, 사진에서 되나, 글에서 되나)."""
    f, sub, n = e["family"], e.get("sub") or "", re.split(r"[\\/]", str(e["name"]))[-1]
    i2v, t2v = bool(re.search(r"(?i)i2v", n)), bool(re.search(r"(?i)t2v", n))
    if f == "Wan":
        if sub == "5b" or re.search(r"(?i)ti2v|5b", n):
            return "wan5b", True, True
        i = sub.startswith("i2v") or i2v
        old = sub in ("i2v21", "1.3b") or re.search(r"(?i)wan[\W_]*2[\W_]*1", n)
        return "wan21" if old else "wan22", i, not i
    if f == "LTX":
        return "ltxav" if sub == "av" or re.search(r"(?i)ltx[\W_]*2[\W_]*[0-9]", n) else "ltx", True, True
    if f == "Hunyuan 영상":
        return "hunyuan15" if re.search(r"(?i)1[\W_]?5", n) else "hunyuan", i2v or not t2v, not i2v
    raise Need("영상을 만드는 작업 틀이 이 계열에는 아직 없습니다")


def row(e, values=None) -> dict:
    """영상 모델의 값 한 벌. 이름에 빠른 판(distilled · lightning · turbo)이 보이면 걸음과 CFG 를 그에 맞춘다. values = 책장에서 온 덮어쓸 값."""
    way, i, t = which(e)
    r = dict(copy.deepcopy(ROWS[way]), way=way, i2v=i, t2v=t, kind="")
    if re.search(r"(?i)distill|lightning|lightx2v|turbo|rapid|(?<!\d)[48][\W_]*steps?", re.split(r"[\\/]", str(e["name"]))[-1]):
        k = 4 if re.search(r"(?i)(?<!\d)4[\W_]*steps?|lightx2v|lightning", e["name"]) else 8
        r.update(steps=(k, k, k + 2), cfg=1.0, kind="빠른 판")
    r["negative"] = "" if r["cfg"] <= 1 else NEG_WAN if way.startswith("wan") else NEG
    for k, v in (values or {}).items():
        if k in r and k not in ("way", "i2v", "t2v", "step", "by"):
            r[k] = tuple(v) if isinstance(v, list) else v
    return r


def parts(way, have) -> dict:
    """같이 있어야 하는 파일 {짝: 이름}. 없는 것은 빈 글."""
    find = lambda d, rx: next((n for n in sorted(have(d)) if re.search(rx, n) and not n.lower().endswith(".gguf")), "")      # noqa: E731
    one = lambda k: flows.part_name(k, have)      # noqa: E731
    if way.startswith("wan"):
        v = "wan22vae" if way == "wan5b" else "wanvae"
        return {"umt5": one("umt5"), v: one(v)}
    if way == "ltx":
        return {"t5": one("t5")}
    if way == "ltxav":
        return {"ltx_text": find("text_encoders", r"(?i)gemma.*ltx|ltx.*gemma") or find("text_encoders", r"(?i)gemma[\W_]*[34][\W_]*12b"), "ltx_vvae": find("vae", r"(?i)ltx.*video[\W_]*vae"), "ltx_avae": find("vae", r"(?i)ltx.*audio[\W_]*vae")}
    if way == "hunyuan15":
        return {"qwenvl": one("qwenvl"), "byt5": find("text_encoders", r"(?i)byt5"), "hy15vae": find("vae", r"(?i)hunyuan[\W_]*video[\W_]*1?[\W_]?5.*vae|hunyuan.*15.*vae")}
    return {"clip_l": one("clip_l"), "llava": one("llava"), "hyvae": one("hyvae")}


LABEL = {"ltx_text": "글 해석(LTX용 gemma)", "ltx_vvae": "VAE(LTX 영상)", "ltx_avae": "VAE(LTX 소리)", "byt5": "글 해석(byt5)", "hy15vae": "VAE(HunyuanVideo 1.5)"}


def label(k) -> str:
    return LABEL.get(k) or flows.PARTS[k][4]


def lora_side(name) -> str:
    """Wan 2.2 LoRA 가 높은 잡음용인가 낮은 잡음용인가. 표시가 없으면 둘 다."""
    m = re.search(r"(?i)(high|low)(?=[\W_]*(?:noise|lighting|model|v\d|\d|\.|$))|(?<![a-z])(hn|ln)(?![a-z])", re.split(r"[\\/]", str(name))[-1])
    return "" if not m else "high" if (m.group(1) or m.group(2)).lower() in ("high", "hn") else "low"


def prompt(motion, camera, more="", from_image=True, look="") -> str:
    """움직임 → 더 하신 말 → 카메라 → 지킬 것. 글에서 시작하면 겉모습(look)이 맨 앞에 온다."""
    m = MOTIONS.get(motion, MOTIONS["subtle"])[1]
    c = CAMERAS.get(camera, CAMERAS["still"])[1]
    keep = "The same person with the same face, hair, outfit and lighting as the first frame from beginning to end" if from_image else "One consistent person, outfit and light from beginning to end"
    ps = [look if not from_image else "", str(more or "").strip(), m if motion or not more else "", c[0].upper() + c[1:], keep, "Real skin and fabric texture, natural weight and inertia, smooth consistent frames"]
    return ". ".join(p.strip().rstrip(".") for p in ps if p and p.strip()) + "."


def frames(r, seconds) -> int:
    return max(1, min((r["longest"] - 1) // r["by"], round(float(seconds) * r["fps"] / r["by"]))) * r["by"] + 1


def size(r, ratio, area) -> tuple:
    a = min(area, r["area"][2])
    w = (a * ratio) ** 0.5
    f = lambda v: max(r["step"] * 8, round(v / r["step"]) * r["step"])      # noqa: E731
    return f(w), f(a / w)


def save(g, images, fps, audio=None, crf=12, title="영상"):
    v = g.add("CreateVideo", images=images, fps=fps, **({"audio": audio} if audio else {}))
    return g.name(g.add("SaveVideo", **{"video": v, "filename_prefix": "studio/clip", "format": "mp4", "format.codec": "h264", "format.codec.encoding": "re-encode", "format.codec.encoding.crf": float(crf)}), title)


# ---------------------------------------------------------------- 컷 하나
def build(S, image="", end="") -> G:
    """S = {row, model:{name,folder}, mate, parts, loras:[{file,model}], positive, negative, width, height, length, fps, steps, cfg, sampler, scheduler, shift, seed, sound, tile, skip_first}. image 가 없으면 글에서. end 는 끝 장면(되는 계열만)."""
    r, p, w, h, n = S["row"], S["parts"], S["width"], S["height"], S["length"]
    way = r["way"]
    if image and not r["i2v"]:
        raise Need("이 영상 모델은 글로만 만드는 판(T2V)이라 사진에서 시작할 수 없습니다. I2V 판을 끼우면 됩니다")
    if not image and not r["t2v"]:
        raise Need("이 영상 모델은 첫 사진이 있어야 합니다. 사진을 고르면 됩니다")
    for k, v in p.items():
        if not v:
            raise Need(f"함께 있어야 하는 {label(k)} 파일이 아직 없습니다")
    g = G()

    def body(name, side=""):
        if S["model"]["folder"] == "checkpoints":
            m = g.add("CheckpointLoaderSimple", ckpt_name=name)
        else:
            m = g.add("UnetLoaderGGUF", unet_name=name) if name.lower().endswith(".gguf") else g.add("UNETLoader", unet_name=name, weight_dtype=S.get("weight_dtype") or "default")
        raw = m
        for x in S.get("loras") or []:
            if not side or lora_side(x["file"]) in ("", side):
                m = g.add("LoraLoaderModelOnly", model=m, lora_name=x["file"], strength_model=float(x["model"]))
        return m, raw
    dev = "cpu" if S.get("te_cpu") else "default"
    one = lambda f, t: g.add("CLIPLoader", clip_name=f, type=t, device=dev)      # noqa: E731
    two = lambda a, b, t: g.add("DualCLIPLoader", clip_name1=a, clip_name2=b, type=t, device=dev)      # noqa: E731
    sd3 = lambda m: g.add("ModelSamplingSD3", model=m, shift=float(S["shift"]))      # noqa: E731
    fit = lambda name: g.add("ImageScale", image=open_image(g, name), upscale_method="lanczos", width=w, height=h, crop="center")      # noqa: E731
    first = fit(image) if image else None
    k = dict(steps=int(S["steps"]), cfg=float(S["cfg"]), sampler_name=S["sampler"], scheduler=S["scheduler"])
    box, audio, seed = dict(width=w, height=h, length=n, batch_size=1), None, int(S["seed"])

    def text(clip):
        pos = g.name(g.add("CLIPTextEncode", text=S["positive"], clip=clip), "설명")
        return pos, g.add("ConditioningZeroOut", conditioning=pos) if S["cfg"] <= 1 else g.name(g.add("CLIPTextEncode", text=S["negative"], clip=clip), "뺄 말")
    if way.startswith("wan"):
        m, _ = body(S["model"]["name"], "high" if S.get("mate") else "")
        pos, neg = text(one(p["umt5"], "wan"))
        vae = g.add("VAELoader", vae_name=p["wan22vae" if way == "wan5b" else "wanvae"])
        if way == "wan5b":
            la = g.add("Wan22ImageToVideoLatent", vae=vae, **box, **({"start_image": first} if image else {}))
        elif image:
            c = g.add("WanFirstLastFrameToVideo", positive=pos, negative=neg, vae=vae, **box, start_image=first, end_image=fit(end)) if end else g.add("WanImageToVideo", positive=pos, negative=neg, vae=vae, **box, start_image=first)
            pos, neg, la = c, nth(c, 1), nth(c, 2)
        else:
            la = g.add("EmptyHunyuanLatentVideo", **box)
        if S.get("mate"):
            m2, _ = body(S["mate"], "low")
            half = max(1, k["steps"] // 2)
            a = g.add("KSamplerAdvanced", model=sd3(m), positive=pos, negative=neg, latent_image=la, add_noise="enable", noise_seed=seed, start_at_step=0, end_at_step=half, return_with_leftover_noise="enable", **k)
            out = g.add("KSamplerAdvanced", model=sd3(m2), positive=pos, negative=neg, latent_image=a, add_noise="disable", noise_seed=0, start_at_step=half, end_at_step=10000, return_with_leftover_noise="disable", **k)
        else:
            out = g.add("KSampler", model=sd3(m), positive=pos, negative=neg, latent_image=la, seed=seed, denoise=1.0, **k)
    elif way == "ltx":
        m, raw = body(S["model"]["name"])
        if S["model"]["folder"] != "checkpoints":
            raise Need("이 LTX 는 checkpoints 자리에 두는 한 파일짜리가 맞습니다")
        vae = nth(raw, 2)
        pos, neg = text(one(p["t5"], "ltxv"))
        c = g.add("LTXVConditioning", positive=pos, negative=neg, frame_rate=float(r["fps"]))
        pos, neg = c, nth(c, 1)
        if image:
            c = g.add("LTXVImgToVideo", positive=pos, negative=neg, vae=vae, image=g.add("LTXVPreprocess", image=first, img_compression=20), **box, strength=1.0)
            pos, neg, la = c, nth(c, 1), nth(c, 2)
        else:
            la = g.add("EmptyLTXVLatentVideo", **box)
        sig = g.add("LTXVScheduler", steps=k["steps"], max_shift=2.05, base_shift=0.95, stretch=True, terminal=0.1, latent=la)
        out = g.add("SamplerCustom", model=m, add_noise=True, noise_seed=seed, cfg=k["cfg"], positive=pos, negative=neg, sampler=g.add("KSamplerSelect", sampler_name=S["sampler"]), sigmas=sig, latent_image=la)
    elif way == "ltxav":
        m, _ = body(S["model"]["name"])
        vae, avae = g.add("VAELoader", vae_name=p["ltx_vvae"]), g.add("VAELoader", vae_name=p["ltx_avae"])
        pos, neg = text(one(p["ltx_text"], "ltxv"))
        c = g.add("LTXVConditioning", positive=pos, negative=neg, frame_rate=float(r["fps"]))
        la = g.add("EmptyLTXVLatentVideo", **box)
        if image:
            la = g.add("LTXVImgToVideoInplace", vae=vae, image=g.add("LTXVPreprocess", image=first, img_compression=18), latent=la, strength=1.0, bypass=False)
        both = g.add("LTXVConcatAVLatent", video_latent=la, audio_latent=g.add("LTXVEmptyLatentAudio", frames_number=n, frame_rate=int(r["fps"]), batch_size=1, audio_vae=avae))
        fast = k["cfg"] <= 1
        guide = g.add("LTXVDualCFGGuider", model=m, positive=c, negative=nth(c, 1), video_cfg=k["cfg"], audio_cfg=1.0 if fast else 7.0)
        sig = g.add("ManualSigmas", sigmas="1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0") if fast else g.add("LTXVScheduler", steps=k["steps"], max_shift=2.05, base_shift=0.95, stretch=True, terminal=0.1)
        s = g.add("SamplerCustomAdvanced", noise=g.add("RandomNoise", noise_seed=seed), guider=guide, sampler=g.add("KSamplerSelect", sampler_name="euler_ancestral" if fast else S["sampler"]), sigmas=sig, latent_image=both)
        out = g.add("LTXVSeparateAVLatent", av_latent=s)
        if S.get("sound"):
            audio = g.add("LTXVAudioVAEDecode", samples=nth(out, 1), audio_vae=avae)
    else:
        m, _ = body(S["model"]["name"])
        new = way == "hunyuan15"
        vae = g.add("VAELoader", vae_name=p["hy15vae" if new else "hyvae"])
        pos, neg = text(two(p["qwenvl"], p["byt5"], "hunyuan_video_15") if new else two(p["clip_l"], p["llava"], "hunyuan_video"))
        if not image:
            la = g.add("EmptyHunyuanVideo15Latent" if new else "EmptyHunyuanLatentVideo", **box)
        elif new:
            c = g.add("HunyuanVideo15ImageToVideo", positive=pos, negative=neg, vae=vae, **box, start_image=first)
            pos, neg, la = c, nth(c, 1), nth(c, 2)
        else:
            c = g.add("HunyuanImageToVideo", positive=pos, vae=vae, **box, guidance_type="v2 (replace)", start_image=first)
            pos, la = c, nth(c, 1)
        if not new:
            pos = g.add("FluxGuidance", conditioning=pos, guidance=6.0)
        out = g.add("KSampler", model=sd3(m), positive=pos, negative=neg, latent_image=la, seed=seed, denoise=1.0, **k)
    im = g.add("VAEDecodeTiled", samples=out, vae=vae, tile_size=256 if S.get("tile") == "small" else 512, overlap=64, temporal_size=64, temporal_overlap=16)
    show(g, g.add("ImageFromBatch", image=im, batch_index=n // 2, length=1), "가운데 장면")
    show(g, g.add("ImageFromBatch", image=im, batch_index=n - 1, length=1), "끝 장면")
    if S.get("skip_first") and n > 2:      # 앞 컷의 끝 장면에서 이어 받은 컷은 겹치는 첫 장면을 뺀다
        im = g.add("ImageFromBatch", image=im, batch_index=1, length=n - 1)
    save(g, im, float(r["fps"]), audio, 8, "컷")
    return g


# ---------------------------------------------------------------- 마무리 단계(영상 파일 → 영상 파일)
def _open(g, name):
    c = g.add("GetVideoComponents", video=g.add("LoadVideo", file=name))
    return c, nth(c, 1)


def smooth(name, fps, file, times=2, sound=False) -> G:
    """프레임 사이 채우기."""
    g = G()
    im, au = _open(g, name)
    save(g, g.add("FrameInterpolate", interp_model=g.add("FrameInterpolationModelLoader", model_name=file), images=im, multiplier=int(times)), float(fps) * int(times), au if sound else None, 8, "채운 영상")
    return g


def enlarge(name, fps, w, h, how, seed=1, sound=False) -> G:
    """확대. how = {way: seedvr|model|plain, …}. SeedVR2 는 결을 새로 채우고, 확대 모델은 장면마다 키운 뒤 원래 결과 섞고, 둘 다 없으면 lanczos."""
    g = G()
    im, au = _open(g, name)
    big = g.add("ImageScale", image=im, upscale_method="lanczos", width=w, height=h, crop="disabled")
    if how["way"] == "seedvr":
        vae, m = g.add("VAELoader", vae_name=how["vae"]), g.add("UNETLoader", unet_name=how["model"], weight_dtype="default")
        la = g.add("SeedVR2TemporalChunk", latent=g.add("VAEEncodeTiled", pixels=g.add("SeedVR2Preprocess", resized_images=big), vae=vae, tile_size=512, overlap=64, temporal_size=64, temporal_overlap=8), temporal_overlap=0, chunking_mode="auto")
        c = g.add("SeedVR2Conditioning", model=m, vae_conditioning=la)
        s = g.add("KSampler", model=m, seed=int(seed), steps=1, cfg=1.0, sampler_name="euler", scheduler="simple", positive=c, negative=nth(c, 1), latent_image=la, denoise=1.0)
        d = g.add("VAEDecodeTiled", samples=g.add("SeedVR2TemporalMerge", latents=s, temporal_overlap=nth(la, 1)), vae=vae, tile_size=512, overlap=64, temporal_size=64, temporal_overlap=8)
        big = g.add("SeedVR2PostProcessing", images=d, original_resized_images=big, color_correction_method="lab")
    elif how["way"] == "model":
        up = g.add("ImageScale", image=g.add("ImageUpscaleWithModel", upscale_model=g.add("UpscaleModelLoader", model_name=how["model"]), image=im), upscale_method="lanczos", width=w, height=h, crop="disabled")
        big = g.add("ImageBlend", image1=big, image2=up, blend_factor=float(how.get("mix", 0.55)), blend_mode="normal")
    save(g, big, float(fps), au if sound else None, 8, "키운 영상")
    return g


def steady(name, fps, flow="", ref="", strength=0.7, color=0.6, sound=False) -> G:
    """깜빡임 줄이기(움직임을 따라 앞뒤 장면과 맞춤)와 색 맞춤(첫 컷의 기준 장면에)."""
    g = G()
    im, au = _open(g, name)
    if flow:
        im = g.add("VideoDeflicker", optical_flow=g.add("OpticalFlowLoader", model_name=flow), images=im, strength=float(strength), direction="bidirectional", threshold=0.1)
    if ref:
        im = g.add("ColorTransfer", image_target=im, image_ref=open_image(g, ref), method="reinhard_lab", source_stats="uniform", strength=float(color))
    save(g, im, float(fps), au if sound else None, 8, "맞춘 영상")
    return g


def finish(name, fps, w, h, n, f, seed, sound=False) -> G:
    """색과 그레인. 그레인은 장면마다 다른 알갱이라 필름처럼 살아 움직인다."""
    g = G()
    im, au = _open(g, name)
    v = lambda k: float(f.get(k) or 0)      # noqa: E731
    if v("contrast") and abs(v("contrast") - 1) > 0.004:
        im = g.add("AdjustContrast", images=im, factor=v("contrast"))
    if v("saturation") and v("saturation") < 0.996:
        im = g.add("ImageBlend", image1=im, image2=g.add("ImageRGBToYUV", image=im), blend_factor=round(1 - v("saturation"), 3), blend_mode="normal")
    if v("bloom") > 0:
        im = g.add("ImageBlend", image1=im, image2=g.add("ImageBlur", image=im, blur_radius=15, sigma=5.0), blend_factor=min(0.4, v("bloom")), blend_mode="screen")
    if v("grain") > 0:
        z = max(1.0, v("grain_size") or 1.4)
        x = g.add("ImageAddNoise", image=g.add("EmptyImage", width=max(64, round(w / z)), height=max(64, round(h / z)), batch_size=int(n), color=0x808080), seed=int(seed) & 0xFFFFFFFF, strength=0.2)
        x = g.add("ImageRGBToYUV", image=x)
        im = g.add("ImageBlend", image1=im, image2=g.add("ImageScale", image=x, upscale_method="bicubic", width=w, height=h, crop="disabled"), blend_factor=min(1.0, v("grain")), blend_mode="soft_light")
    save(g, im, float(fps), au if sound else None, 14, "마무리")
    return g


def helpers(have, nodes) -> dict:
    """이 PC 에 있는 마무리 도구. nodes 가 비었으면(엔진이 꺼짐) 파일만 본다."""
    ok = lambda *n: not nodes or all(x in nodes for x in n)      # noqa: E731
    find = lambda d, rx: next((n for n in sorted(have(d)) if re.search(rx, n)), "")      # noqa: E731
    out = {"smooth": find("frame_interpolation", r"(?i)film|rife") if ok("FrameInterpolate") else "", "flow": find("optical_flow", r"(?i)raft") if ok("VideoDeflicker", "OpticalFlowLoader") else "", "enlarge": {"way": "plain"}}
    m, v = find("diffusion_models", r"(?i)seedvr2?"), find("vae", r"(?i)seedvr")
    if m and v and ok("SeedVR2Conditioning"):
        out["enlarge"] = {"way": "seedvr", "model": m, "vae": v}
    elif have("upscale_models"):
        out["enlarge"] = {"way": "model", "model": sorted(have("upscale_models"))[0]}
    return out
