# -*- coding: utf-8 -*-
"""12판 영상 흐름 짜기 — 크기 표 · 장면 수 · 사용자 말 읽기 · 흐름 파일 채우기. 네트워크 안 씀, 파일은 이 폴더의 흐름·모델 표만 읽는다.

- 크기는 모두 32 의 배수(LTX 는 32, Wan 은 16 의 배수가 필수 — 32 로 맞추면 둘 다 된다). BIG = 720p 쪽(약 0.92메가픽셀), SMALL = 480p 쪽(빠른 시험용).
- 장면 수: Wan 16fps · 4n+1장, LTX 24fps · 8n+1장. Wan 은 원래 5초 모델이라 5초를 넘으면 LTX 로 뽑는다.
- 가속(적은 단계용으로 줄인) 모델·LoRA 는 쓰지 않는다. 빠른 시험용은 같은 모델을 짧게·작게·적은 단계로 돌리는 것이다.
"""
from __future__ import annotations

import json
import os
import re

import image_flow

HERE = os.path.dirname(os.path.abspath(__file__))
BIG = {"9:16": (704, 1280), "16:9": (1280, 704), "3:4": (832, 1120), "4:3": (1120, 832), "1:1": (960, 960), "21:9": (1472, 640)}
SMALL = {"9:16": (480, 832), "16:9": (832, 480), "3:4": (544, 736), "4:3": (736, 544), "1:1": (640, 640), "21:9": (960, 416)}
MAX_SEC, DEFAULT_SEC, FAST_SEC, WAN_SEC = 10, 5, 3, 5
# 값은 여기 한 곳. wan = LTX 가 이 그래픽카드에서 안 돌 때의 차선책(공식 흐름의 20단계 그대로, 큰 크기)
MODES = {
    "best": {"label": "화질용", "model": "LTX-2.5 dev", "set": "best", "file": "comfy_video.ltx25_dev.json", "sizes": BIG, "fps": 24, "grid": 8, "steps": 30, "save": "26"},
    "wan": {"label": "차선책", "model": "Wan 2.2", "set": "fast", "file": "comfy_video.wan22_i2v.json", "sizes": BIG, "fps": 16, "grid": 4, "steps": 20, "save": "16"},
    "fast": {"label": "빠른 시험용", "model": "Wan 2.2", "set": "fast", "file": "comfy_video.wan22_i2v.json", "sizes": SMALL, "fps": 16, "grid": 4, "steps": 10, "save": "16"},
}
FINISH = {"file": "comfy_video.finish.json", "set": "finish", "save": "19"}
QUALITY = ("best", "fast", "wan", "compare")
VIDEO_NAME_RX = re.compile(r"^cv_\d{8}_\d{6}_[0-9a-f]{8}\.(mp4|webm|mov|mkv)$")
# 같은 모델의 더 좋은 해독기(공식 저장소에서 동의하고 받은 경우)가 폴더에 있으면 그것을 먼저 쓴다
SWAP: dict = {}      # 스스로 키우기: 사용자이 바꾸신 모델(열쇠 → 파일 이름, 설정 tools.video_swap). 그 파일이 없으면 원래 것
# 같은 모델의 다른 판. 가벼운 판(절반 크기)을 받아 두었으면 그것이 먼저다 — 메모리를 덜 써서 큰 영상에서도 PC 가 버틴다
ALSO = {"ltx_video_vae": ("ltx-2.5-video-vae-bf16.safetensors",),
        "wan_high": ("wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",), "wan_low": ("wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",), "wan_text": ("umt5_xxl_fp8_e4m3fn_scaled.safetensors",)}


def models() -> dict:
    with open(os.path.join(HERE, "video_models.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def base_name(p) -> str:
    return re.split(r"[\\/]", str(p))[-1]


def set_files(name: str) -> list:
    return [m for m in models()["files"] if m["set"] == name]


def norm_sets(v) -> list:
    """받을 묶음 이름들(best·fast·finish). all 은 셋 다."""
    v = [v] if isinstance(v, str) else v if isinstance(v, list) else []
    v = [x for y in v for x in re.split(r"[\s,]+", str(y).strip().lower())]
    names = list(models()["sets"])
    return names if "all" in v else [n for n in names if n in v]


# ---------------------------------------------------------------- 길이 · 비율 · 화질
def frames(mode: str, seconds) -> int:
    m = MODES[mode]
    return int(round(float(seconds) * m["fps"] / m["grid"])) * m["grid"] + 1


_NOT_LEN = r"(?!\s*(?:뒤|후|만에|간격|마다|전|부터|까지|동안|쯤\s*(?:뒤|후)|에\s*(?:한|두|세|네|몇|\d+)\s*(?:번|장|바퀴)))"
_SEC = re.compile(r"(?<!처음 )(?<!처음)(?<!첫 )(?<!첫)(?<!마지막 )(?<![\d.])(\d{1,2}(?:\.\d)?)\s*초" + _NOT_LEN)
# 길이를 분명히 말한 꼴이 먼저 — 「5초 영상」 「5초 세로 영상」 「5초짜리」 「5초로」 「영상 5초」
_SEC_SURE = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d)?)\s*초\s*(?:정도(?:의)?\s*|쯤\s*|가량\s*)?(?:짜리|길이|(?:으)?로(?![가-힣])|(?:(?:세로|가로|정사각|짧은|쇼츠|릴스|화질용|빠른|시험용)\s*)*(?:동영상|영상|비디오|클립))"
                       r"|(?:동영상|영상|비디오|길이)(?:을|를|은|는)?\s*(\d{1,2}(?:\.\d)?)\s*초" + _NOT_LEN)


def pick_seconds(text, arg, mode: str) -> tuple:
    """(초, 알릴 말). 사용자 말의 「○초 영상·○초짜리」 > 그 밖의 「○초」 > 모델이 고른 값 > 기본(빠른 시험용 3초, 그 밖 5초)."""
    t = str(text or "")
    said = [float(a or b) for a, b in _SEC_SURE.findall(t)] or [float(x) for x in _SEC.findall(t)]
    try:
        a = float(arg)
        a = a if a == a and a > 0 else None
    except (TypeError, ValueError):
        a = None
    v = a if a is not None and (not said or a in said) else said[0] if said else None
    if v is None and re.search(r"짧게|짧은", t):
        v = FAST_SEC
    if v is None:
        return (FAST_SEC if mode == "fast" else DEFAULT_SEC), ""
    if v > MAX_SEC:
        return MAX_SEC, f"영상은 한 번에 {MAX_SEC}초까지라 {MAX_SEC}초로 만듭니다."
    return max(1.0, v), ""


_MOVE = re.compile(r"(?:가로|세로)(?:로|으로|질러)?\s*(?:천천히\s*|살짝\s*|쭉\s*)?(?:움직|이동|패닝|팬|지나|걸|흐르|스쳐|훑|가로지|날|달|뛰)[가-힣]*")


def nearest(w, h) -> str:
    """그림 크기에 가장 가까운 비율."""
    import math
    if not w or not h:
        return ""
    return min(BIG, key=lambda r: abs(math.log((w / h) / (BIG[r][0] / BIG[r][1]))))


def pick_ratio(text, arg, image_ratio: str) -> str:
    """비율. 그림이 있으면 그 그림의 비율이 기본 — 사용자이 비율을 말씀하셨을 때만 바꾼다(모델이 저 혼자 고른 값으로 얼굴이 잘리지 않게)."""
    t = _MOVE.sub(" ", str(text or ""))
    t = re.sub(r"(\d\s*[:：∶]\s*\d{1,2})\s*(?=(?:짜리\s*)?(?:영상|비디오|동영상))", r"\1 비율 ", t)      # 「16:9 영상으로」
    if image_ratio and not any(image_flow.ratios_in(t)[:3]):
        return image_ratio
    return image_flow.pick_ratio(t, arg, image_ratio) or "16:9"


_FAST = re.compile(r"빠른\s*시험|시험용|빠른\s*쪽")
_BEST = re.compile(r"화질용|화질\s*쪽")
_BOTH = re.compile(r"나란히|비교|둘\s*다|두\s*가지|각각|하나씩|같이")
_NOT_THAT = re.compile(r"(?:빠른\s*시험용?|시험용|화질용)\s*(?:영상\s*)?(?:은|는|이|가)?\s*(?:말고|아니라|아니고|대신|빼고)")
_WAN = re.compile(r"차선책|완\s*2|(?i:(?<![a-z])wan(?![a-z]))")


def said_quality(text) -> bool:
    """사용자이 화질용·빠른 시험용·차선책을 말로 정하셨나(두뇌가 고른 값은 세지 않는다)."""
    t = _NOT_THAT.sub(" ", str(text or ""))
    return bool(_FAST.search(t) or _BEST.search(t) or re.search(r"차선책", t))


def pick_quality(text, arg) -> str:
    """best · fast · wan · compare, 말씀이 없으면 빈 글(받아 둔 것 중 가장 좋은 것). 사용자이 종류를 말씀하셨으면 모델이 고른 값보다 먼저."""
    t = _NOT_THAT.sub(" ", str(text or ""))
    a = arg if arg in QUALITY else ""
    if _BOTH.search(t) and _FAST.search(t) and _BEST.search(t):
        return "compare"
    if _WAN.search(t) and not _FAST.search(t):
        return "wan"
    if bool(_FAST.search(t)) != bool(_BEST.search(t)):
        return "fast" if _FAST.search(t) else "best"
    return a or ("fast" if _FAST.search(t) else "")


# ---------------------------------------------------------------- 흐름 채우기
def find_files(have: dict, keys=None) -> tuple:
    """have: 폴더 → 받아 둔 이름들. 돌려줌 (열쇠 → ComfyUI 에 넘길 이름, 없는 파일들). 하위 폴더에 있어도 찾는다."""
    got, miss = {}, []
    for m in models()["files"]:
        if keys is not None and m["key"] not in keys:
            continue
        names = have.get(m["folder"]) or []
        want = ([base_name(SWAP[m["key"]])] if m["key"] in SWAP else []) + list(ALSO.get(m["key"], ())) + [base_name(m["path"])]
        hit = next((n for w in want for n in names if base_name(n).lower() == w.lower()), None)
        if hit:
            got[m["key"]] = hit
        else:
            miss.append(m)
    return got, miss


def load(name: str) -> dict:
    with open(os.path.join(HERE, name), "r", encoding="utf-8") as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith("_")}


def _put(o, fills):
    if isinstance(o, dict):
        return {k: _put(v, fills) for k, v in o.items()}
    if isinstance(o, list):
        return [_put(v, fills) for v in o]
    return fills.get(o, o) if isinstance(o, str) else o


def build(mode: str, files: dict, prompt: str, ratio: str, seconds, seed: int, image: str = "") -> tuple:
    """(흐름, 정보). image 가 비면 글만으로(LTX 만). files: 열쇠 → 이름(find_files)."""
    m = MODES[mode]
    w, h = m["sizes"][ratio]
    n = frames(mode, seconds)
    wf = load(m["file"])
    if not image:
        if mode != "best":
            raise ValueError("wan needs an image")
        for k in ("8", "9", "10", "12"):                 # 첫 그림을 넣는 자리만 빼고 빈 장면을 바로 잇는다
            wf.pop(k)
        wf["14"]["inputs"]["video_latent"] = ["11", 0]
    fills = {"{{" + k + "}}": v for k, v in files.items()}
    fills.update({"{{PROMPT}}": prompt, "{{IMAGE}}": image, "{{WIDTH}}": w, "{{HEIGHT}}": h, "{{LENGTH}}": n, "{{FPS}}": m["fps"], "{{SEED}}": int(seed),
                  "{{STEPS}}": m["steps"], "{{SPLIT}}": m["steps"] // 2})
    # 얼굴 복원은 여기(뽑은 뒤, 마무리 앞)에 붙일 자리 — 이번 판에는 없음
    return _put(wf, fills), {"width": w, "height": h, "frames": n, "fps": m["fps"], "seconds": round((n - 1) / m["fps"], 2), "steps": m["steps"], "save": m["save"]}


def build_finish(files: dict, video: str, seed: int) -> tuple:
    fills = {"{{" + k + "}}": v for k, v in files.items()}
    fills.update({"{{VIDEO}}": video, "{{SEED}}": int(seed)})
    return _put(load(FINISH["file"]), fills), {"save": FINISH["save"]}


def hurry(wf: dict, info: dict, names) -> bool:
    """Wan 2.2 첫 그림 영상의 가속 LoRA(4걸음) 짝이 받아져 있으면 건다. 공식 흐름의 가속 켠 쪽과 같은 값: 4걸음 · 2에서 나눔 · CFG 1."""
    pair = {}
    for n in names:
        b = n.replace("\\", "/").lower()
        if re.search(r"i2v", b) and re.search(r"wan[\W_]*2[\W_]*2", b) and re.search(r"lightning|lightx2v|4[\W_]*steps?", b):
            side = next((s for s, rx in _SIDE if rx.search(b)), "")
            pair.setdefault(side, n)
    if not pair.get("high") or not pair.get("low") or "12" not in wf or "13" not in wf:
        return False
    for loader, side in (("1", "high"), ("2", "low")):
        image_flow.add_loras(wf, [(pair[side], 1.0)], loader)
    wf["12"]["inputs"].update(steps=4, cfg=1.0, end_at_step=2)
    wf["13"]["inputs"].update(steps=4, cfg=1.0, start_at_step=2)
    info["steps"] = 4
    return True


_SIDE = (("high", re.compile(r"(?i)high[\W_]*noise|(?<![a-z])hn(?![a-z])")), ("low", re.compile(r"(?i)low[\W_]*noise|(?<![a-z])ln(?![a-z])")))


def add_loras(wf: dict, loras: list, mode: str) -> tuple:
    """LoRA 를 건다(image_flow.add_loras 그대로). Wan 은 모델이 둘이라 두 갈래 모두에 — 이름에 high/low noise 라고 적힌 짝 LoRA 만 그 갈래에.
    돌려줌 (걸었는가, 알릴 말)."""
    if mode == "best":
        return image_flow.add_loras(wf, loras), []
    tags = {name: next((s for s, rx in _SIDE if rx.search(base_name(name))), "") for name, _st in loras}
    ok = True
    for loader, side in (("1", "high"), ("2", "low")):
        mine = [(n, st) for n, st in loras if tags[n] in ("", side)]
        if mine:
            ok = image_flow.add_loras(wf, mine, loader) and ok
    return ok, [f"「{n}」 LoRA 는 이름에 적힌 대로 {'앞' if t == 'high' else '뒤'} 절반을 뽑는 모델에만 걸었습니다." for n, t in tags.items() if t]


# ---------------------------------------------------------------- 진행
# 차례(rank)대로만 앞으로 간다 — 엔진이 뒤늦게 다른 모델을 열어도 화면의 말이 뒤로 돌아가지 않게
RANK = {"open": 0, "read": 0, "sample": 1, "up": 1, "decode": 2, "fill": 3, "save": 4}
_STAGE = (("sample", ("SamplerCustomAdvanced", "KSamplerAdvanced")), ("open", ("UNETLoader", "CLIPLoader", "VAELoader", "FrameInterpolationModelLoader")),
          ("read", ("CLIPTextEncode", "LoadImage", "ImageScale", "LTXVPreprocess", "LTXVImgToVideoInplace", "WanImageToVideo", "LoadVideo", "GetVideoComponents",
                    "ResizeImageMaskNode", "SeedVR2Preprocess", "VAEEncode")),
          ("up", ("KSampler", "SeedVR2TemporalChunk", "SeedVR2Conditioning", "SeedVR2TemporalMerge", "SeedVR2PostProcessing")), ("fill", ("FrameInterpolate",)),
          ("decode", ("VAEDecode", "VAEDecodeTiled", "LTXVAudioVAEDecode", "LTXVSeparateAVLatent")), ("save", ("CreateVideo", "SaveVideo")))
FIRST = "준비 중 · 처음에는 몇 분 걸릴 수 있습니다"
STAGE_TEXT = {"open": FIRST, "read": FIRST, "sample": FIRST, "up": "크게 다듬는 중", "fill": "장면 사이 채우는 중", "decode": "뽑은 것을 영상으로 바꾸는 중", "save": "영상 파일로 묶는 중"}


def stage(cls: str) -> str:
    return next((k for k, v in _STAGE if cls in v), "read")


def sampler_steps(wf: dict) -> dict:
    """뽑기 노드 번호 → 그 노드가 돌 단계 수(흐름에 적힌 값). 마무리 흐름은 1단계짜리라 비운다(단계로 세지 않음)."""
    out = {}
    for k, n in wf.items():
        i = n["inputs"]
        if n["class_type"] == "KSamplerAdvanced":
            out[k] = max(1, min(i["steps"], i["end_at_step"]) - i["start_at_step"])
        elif n["class_type"] == "SamplerCustomAdvanced":
            out[k] = wf[str(i["sigmas"][0])]["inputs"]["steps"]
    return out


def left_text(sec) -> str:
    """남은 시간 — 언제나 (추정)."""
    m = int(round(float(sec) / 60))
    if m < 1:
        return "약 1분 안(추정)"
    return (f"약 {m}분" if m < 60 else f"약 {m // 60}시간" + (f" {m % 60}분" if m % 60 else "")) + " 남음(추정)"


def took_text(sec) -> str:
    s = int(round(float(sec)))
    h, s = divmod(s, 3600)
    return (f"{h}시간 " if h else "") + (f"{s // 60}분 " if h or s >= 60 else "") + f"{s % 60}초"


def sec_text(v) -> str:
    v = round(float(v), 1)
    return str(int(v)) if v == int(v) else str(v)
