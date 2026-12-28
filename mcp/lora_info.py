# -*- coding: utf-8 -*-
"""11판 LoRA 알아보기 — 어느 그림 모델용인지(기반 모델), 지금 그림 모델과 맞는지, 이름 찾기. 막는 것 없음 — 알려 줄 뿐이다.

보는 순서: ① 파일 머리의 칸 이름·크기(safetensors — 앞부분만 읽음) ② 머리의 학습 정보(__metadata__) ③ 받을 때 사이트가 알려 준 정보(<이름>.chaseonu.json)
④ 파일 이름. 어디에도 없으면 「모릅니다」.
칸 이름·크기 근거: ComfyUI comfy/lora.py(model_lora_keys_unet) · comfy/utils.py(z_image_to_diffusers) · comfy/model_detection.py(Z-Image dim 3840).
"""
from __future__ import annotations

import json
import os
import re

UNKNOWN = "모릅니다"
MAX_HEAD = 32 * 1024 * 1024
NOTE_EXT = ".chaseonu.json"

_NAMES = (
    ("Z-Image", r"z[\W_]*image|(?<![a-z0-9])z[iI][tTbB](?![a-z0-9])"),
    ("Flux 2 Klein", r"flux[\W_]*2?[\W_]*klein|(?<![a-z0-9])f2k(?![a-z])"),
    ("Flux 2 Dev", r"flux[\W_]*\.?2[\W_]*d(?:ev)?(?![a-z])|(?<![a-z0-9])f2d(?![a-z])"),
    ("Flux 2", r"flux[\W_]*\.?2(?![\d]|[\W_]*(?:d(?:ev)?(?![a-z])|klein))"),
    ("Flux 1", r"flux(?![\W_]*\.?2(?!\d))(?![\W_]*klein)"),
    ("Qwen-Image", r"qwen"),
    ("SDXL 계열", r"(?<!t5x)xl(?![a-z])|(?:realvis|sd)[\W_]*xlv(?=\d)|stable[\W_]*diffusion[\W_]*xl|(?<![a-z])(?:pony|illustrious|noob[\W_]*ai)"),
    ("SD 3", r"(?<![a-z])sd[\W_]*3|stable[\W_]*diffusion[\W_]*(?:v)?3"),
    ("SD 1.5", r"(?<![a-z])sd[\W_]*(?:v)?1(?:[\W_]*[45])?(?!\d)|stable[\W_]*diffusion[\W_]*v?1|v1-5-pruned"),
    ("SD 2", r"(?<![a-z])sd[\W_]*(?:v)?2(?:[\W_]*[01])?(?!\d)|stable[\W_]*diffusion[\W_]*v?2"),
    ("Wan", r"(?<![a-z])wan(?:[\W_]*(?:2|video)|(?![a-z]))"),
    ("LTX", r"(?<![a-z])ltx"),
    ("Chroma", r"(?<![a-z])chroma(?![a-z])"),
)
_NAMES = tuple((f, re.compile(rx, re.I)) for f, rx in _NAMES)


def family_of_text(s) -> str:
    """이름·학습 정보 글에서 모델 갈래. 둘 이상이면(여러 모델용이라고 적은 이름) 모르는 것으로."""
    t = str(s or "")
    hit = [f for f, rx in _NAMES if rx.search(t)]
    return hit[0] if len(hit) == 1 else ""


def read_header(path: str):
    """safetensors 머리(JSON)만 읽는다. 아니거나 깨졌으면 None."""
    try:
        with open(path, "rb") as f:
            n = int.from_bytes(f.read(8), "little")
            if not 2 <= n <= MAX_HEAD:
                return None
            o = json.loads(f.read(n).decode("utf-8"))
            return o if isinstance(o, dict) else None
    except (OSError, ValueError):
        return None


_LORA_KEY = re.compile(r"lora[._]?(linear_layer\.)?(up|down|A|B|mid)(\.|_|$)|lora_te\d?_|\.(hada_w\d|lokr_w\d|oft_blocks|dora_scale)", re.I)
_DIFF_KEY = re.compile(r"(^|\.)(diffusion_model\.|(input|output|middle|down|up|double|single|joint|transformer|single_transformer|double_stream|single_stream)_blocks?\.|(double|single)_layers\.\d|(layers|blocks)\.\d+\.(attention|adaLN|cross_attn|self_attn\.q\.))")
_VAE_KEY = re.compile(r"^((first_stage_model|vae)\.)?((encoder|decoder)\.(conv_in|conv_out|mid|mid_block|down|up|down_blocks|up_blocks|conv1|middle|downsamples|upsamples)\b|quant_conv|post_quant_conv)")
_CN_KEY = re.compile(r"^(control_model\.|controlnet_|control_net|input_hint_block|zero_convs\.)")
_TE_KEY = re.compile(r"(^|\.)(text_model\.(encoder|embeddings)|encoder\.block\.\d+\.layer|(language_)?model\.(language_model\.)?layers\.\d+\.self_attn|transformer\.resblocks\.\d+)")
_EYE_KEY = re.compile(r"ip_adapter|ip_layers|^(image_proj|vision_model|visual|vision_tower|multi_modal_projector)\b", re.I)      # IP-Adapter·그림 보는 CLIP·눈 달린 글 모델: 칸만으로 자리를 정하지 않고 고른 폴더 그대로
_PART_KEY = re.compile(r"^(first_stage_model|vae|cond_stage_model|conditioner|text_encoders)\.")


def folder_of(head) -> str:
    """머리의 칸 이름만으로 본 자리: loras · checkpoints(한 파일) · diffusion_models(본체만) · vae · controlnet · text_encoders. 분명하지 않으면 빈 글(크기로 추측하지 않는다)."""
    ks = [k for k in head or {} if k != "__metadata__"]
    if not ks:
        return ""
    if any(_EYE_KEY.search(k) for k in ks):
        return ""
    if len(ks) <= 4 and all(k in ("emb_params", "clip_l", "clip_g", "t5xxl") for k in ks):
        return "embeddings"
    if any(_LORA_KEY.search(k) for k in ks):
        return "loras"
    if any(_CN_KEY.match(k) for k in ks):
        return "controlnet"
    if any(_DIFF_KEY.search(k) for k in ks if not _PART_KEY.match(k) and not _VAE_KEY.match(k)):
        return "checkpoints" if any(_PART_KEY.match(k) for k in ks) else "diffusion_models"
    if any(_VAE_KEY.match(k) for k in ks):
        return "vae"
    if any(_TE_KEY.search(k) for k in ks):
        return "text_encoders"
    return ""


SAME_PLACE = ({"diffusion_models", "unet"}, {"text_encoders", "clip"})      # 그림 엔진이 같은 목록으로 읽는 폴더


def right_folder(kind: str, head) -> str:
    """받기로 한 폴더 kind 와 파일 속을 견줘 실제로 둘 폴더."""
    want = folder_of(head)
    return kind if not want or any({kind, want} <= s for s in SAME_PLACE) else want


_LOGIN_WORD = r"(log[ -]?in|sign[ -]?in|로그인)"
_LOGIN_RX = re.compile(r"<title[^>]*>[^<]*" + _LOGIN_WORD + r"|<input[^>]*type=[\"']?password", re.I)      # 위쪽 메뉴의 「Sign in」 한 마디로는 로그인 페이지로 보지 않는다


def page_of(data: bytes, url: str = "", ctype: str = "") -> str:
    """모델 대신 온 것: 「login」(로그인 페이지) · 「page」(다른 웹 화면·오류 글) · 빈 글(웹 화면 아님)."""
    d = data or b""
    if d[:4] == b"GGUF" or d[:2] in (b"PK", b"\x80\x02", b"\x80\x04") or d[8:9] == b"{" and 2 <= int.from_bytes(d[:8], "little") <= 1 << 28:
        return ""                    # 속이 모델이면 받는 곳이 뭐라고 표시했든 모델이다
    low = d[:65536].lstrip(b"\xef\xbb\xbf \t\r\n")
    if not (low[:512].lower().startswith((b"<!doctype", b"<html", b"<head", b"<?xml", b'{"error', b'{"message')) or re.match(r"\s*text/html", ctype or "", re.I)):
        return ""
    t = low.decode("utf-8", "replace")
    path = re.sub(r"[?#].*$", "", re.sub(r"^https?://[^/]+", "", str(url or "")))
    if re.search(r"/(log-?in|sign-?in|auth)(/|$)", path, re.I) or (re.search(_LOGIN_WORD, t, re.I) if low[:1] == b"{" else _LOGIN_RX.search(t)):
        return "login"
    return "page"


def broken(path: str) -> str:
    """safetensors 인데 모델이 아닌 파일이면 「login」·「page」·「head」(머리가 깨짐), 멀쩡하거나 다른 형식이면 빈 글."""
    if not str(path).lower().endswith((".safetensors", ".sft")):
        return ""
    try:
        with open(path, "rb") as f:
            first = f.read(65536)
    except OSError:
        return ""
    return page_of(first) or ("" if read_header(path) else "head")


BROKEN_KO = {"login": "모델이 아니라 로그인 페이지가 저장된 파일입니다. 설정의 「모델 사이트 열쇠」에 열쇠를 넣고 다시 받으시면 됩니다",
             "page": "모델이 아니라 웹 페이지가 저장된 파일입니다. 다시 받으시면 됩니다", "head": "파일이 깨져 있어 걸지 못했습니다. 다시 받으시면 됩니다"}


def family_of_keys(head: dict) -> str:
    """칸 이름과 크기로 모델 갈래. LoRA 와 모델 본체 둘 다(이름 규칙이 같다). 모르면 빈 글."""
    ks = {k: (v.get("shape") or []) for k, v in head.items() if k != "__metadata__" and isinstance(v, dict)}
    if not ks:
        return ""
    names = [k.replace(".", "_") for k in ks]

    def dims(rx):
        """그 칸에 붙는 크기들(LoRA 는 내려가는 쪽의 뒤 숫자·올라가는 쪽의 앞 숫자, 본체는 둘 다)."""
        out = set()
        for k, s in ks.items():
            if len(s) >= 2 and re.search(rx, k.replace(".", "_")):
                down, up = bool(re.search(r"lora_?(down|A)\b|lora_down|lora_A", k)), bool(re.search(r"lora_up|lora_B", k))
                out |= {s[1]} if down else {s[0]} if up else {s[0], s[1]}
        return out

    def any_(rx):
        return any(re.search(rx, k) for k in names)

    def top(rx):
        return max([int(m.group(1)) for k in names for m in [re.search(rx, k)] if m], default=-1)
    if any_(r"(^|_)layers_\d+_(attention|feed_forward|adaLN)"):
        d = dims(r"layers_\d+_(attention|feed_forward|adaLN)")
        return "Z-Image" if 3840 in d else "Lumina 2" if 2304 in d else ""
    if any_(r"(single|double)_blocks_\d|single_transformer_blocks_\d"):
        if any_(r"distilled_guidance_layer"):
            return "Chroma"
        d = dims(r"(single|double)_blocks_\d|single_transformer_blocks_\d|(^|_)transformer_blocks_\d")
        if 6144 in d:
            return "Flux 2 Dev"
        if 4096 in d:
            return "Flux 2 Klein"
        if 3072 in d:         # Flux 1 은 겹블록 19·홑블록 38, Klein 4B 는 겹블록 5·홑블록 20
            return "Flux 1" if top(r"(?:single_blocks|single_transformer_blocks)_(\d+)") >= 20 or top(r"(?:double_blocks|(?:^|transformer_)transformer_blocks)_(\d+)") >= 5 else ""
        return ""
    if any_(r"(^|_)transformer_blocks_\d+_(audio_|video_to_audio|audio_to_video)"):      # 소리까지 함께 뽑는 영상 모델(LTX-2 계열)
        return "LTX"
    if any_(r"(^|_)transformer_blocks_\d+_attn1_to_[qkv]") and not any_(r"(^|_)(down|up|input|output|middle)_block") and 4096 in dims(r"transformer_blocks_\d+_attn1_to_[qkv]"):
        return "LTX"
    if any_(r"joint_blocks_\d"):
        return "SD 3"
    if any_(r"transformer_blocks_\d+_(img_mlp|txt_mlp|img_mod|txt_mod)") and not any_(r"(^|_)(down|up|input|output|middle)_block"):
        return "Qwen-Image"
    if any_(r"(^|_)blocks_\d+_(cross_attn|self_attn)"):
        return "Wan"
    if any_(r"(input|output|middle|down|up|mid)_blocks?_"):
        if any_(r"conditioner_embedders_1|lora_te2_|text_encoder_2"):
            return "SDXL 계열"
        d = dims(r"attn2_(processor_)?to_[kv]")
        return "SDXL 계열" if 2048 in d else "SD 1.5" if 768 in d else "SD 2" if 1024 in d else ""
    return ""


_META = ("ss_base_model_version", "modelspec.architecture", "ss_sd_model_name", "base_model", "ss_base_model", "baseModel", "model_name_or_path", "ss_network_module")


def inspect(name: str, path: str = "", meta: dict | None = None) -> dict:
    """{"base": 갈래 또는 「모릅니다」, "why": 어디서 알았나, "words": [부름말], "size": 바이트 또는 None}. path 가 없으면 이름과 meta 만."""
    head = read_header(path) if path else None
    m = (head or {}).get("__metadata__") if isinstance((head or {}).get("__metadata__"), dict) else (meta or {})
    note = {}
    if path:
        try:
            with open(os.path.splitext(path)[0] + NOTE_EXT, "r", encoding="utf-8") as f:
                note = json.load(f)
        except (OSError, ValueError):
            pass
        note = note if isinstance(note, dict) else {}
    base, why = "", ""
    if head:
        base, why = family_of_keys(head), "파일 속 칸 크기"
    if not base:
        base, why = next((x for x in (family_of_text(m.get(k)) for k in _META) if x), ""), "파일에 적힌 학습 정보"
    if not base:
        base, why = family_of_text(note.get("base")), "받을 때 사이트 정보"
    if not base:
        base, why = family_of_text(re.split(r"[\\/]", name)[-1]), "파일 이름"
    try:
        size = os.path.getsize(path) if path else None
    except OSError:
        size = None
    return {"base": base or UNKNOWN, "why": why if base else "", "words": [str(w)[:60] for w in note.get("words") or []][:5] if isinstance(note.get("words"), list) else [],
            "size": size}


def fits(lora_base: str, model_base: str):
    """맞음 True · 안 맞음 False · 모름 None."""
    if UNKNOWN in (lora_base, model_base) or not lora_base or not model_base:
        return None
    if lora_base == model_base:
        return True
    if "Flux 2" in (lora_base, model_base) and lora_base.startswith("Flux 2") and model_base.startswith("Flux 2"):
        return None              # 「Flux 2」 까지만 알고 Dev 인지 Klein 인지 모름
    return False


def _stem(n: str) -> str:
    return re.sub(r"\.(safetensors|sft|pt|pth|ckpt|bin)$", "", re.split(r"[\\/]", str(n))[-1], flags=re.I).strip().lower()


def safe(name) -> bool:
    """쓸 수 있는 목록 이름인가 — 상위 폴더(..)·드라이브·절대 경로가 들었으면 목록에서 온 것이라도 쓰지 않는다."""
    n = str(name or "").replace("\\", "/")
    return bool(n) and ":" not in n and "\x00" not in n and not n.startswith(("/", "~")) and ".." not in n.split("/")


def label(name: str, cap: int = 24) -> str:
    """화면에 보일 이름: 폴더·끝의 .safetensors 없이, 길면 앞부분만."""
    n = re.sub(r"\.(safetensors|sft|pt|pth|ckpt|bin)$", "", re.split(r"[\\/]", str(name))[-1], flags=re.I)
    return n if len(n) <= cap else n[:cap].rstrip(" ._-") + "…"


def full(name: str) -> str:
    """줄여 보인 이름일 때만 전체 이름(화면에서 펼쳐 볼 것). 안 줄였으면 빈 글."""
    return str(name) if label(name).endswith("…") else ""


def find(names: list, want: str) -> tuple:
    """loras 목록에 실제로 있는 이름과만 맞춘다. 돌려줌 (목록의 이름 또는 None, 비슷한 이름들). 경로는 목록에 그대로 있을 때만 맞는다."""
    w = str(want or "").strip()
    names = [n for n in names if safe(n)]
    if not w:
        return None, []
    for n in names:
        if str(n).replace("\\", "/").lower() == w.replace("\\", "/").lower():
            return n, []
    if re.search(r"[\\/:]|\.\.", w):
        return None, []
    s = _stem(w)
    same = [n for n in names if _stem(n) == s or re.sub(r"\.\w+$", "", str(n)).replace("\\", "/").lower() == w.replace("\\", "/").lower()]
    if not same:
        q = re.sub(r"[\W_]+", "", s)
        same = [n for n in names if q and q in re.sub(r"[\W_]+", "", _stem(n))]
    return (same[0], []) if len(same) == 1 else (None, sorted(same)[:5])
