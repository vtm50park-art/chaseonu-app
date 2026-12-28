# -*- coding: utf-8 -*-
"""7판 r2 · 8판: Flux 2 Dev 모델 고르기 규칙 한 곳(그림 도구 comfy_image.py · 사진 고치기 틀 auto_prep.py 가 같이 씀).

- 본체: 이름에 flux 2 dev(flux2_dev·FLUX.2-dev 등)
- 글 인코더: mistral … flux / 3 small · flux2 … text/te/encoder
- VAE: flux2 계열 이름만(flux2-vae 등). Flux 1 의 ae.safetensors 는 혼자 있어도 고르지 않는다 → 그때는 Flux 2 흐름을 타지 않음.
"""
import os
import re

FLUX2_RX = re.compile(r"(?i)flux[\W_]*\.?2[\W_]*(dev)")
TE_RX = re.compile(r"(?i)(mistral.*(flux|3[\W_]*small)|flux[\W_]*2.*(text|te|encoder|mistral))")
VAE_RX = re.compile(r"(?i)flux[\W_]*\.?2.*vae|vae.*flux[\W_]*\.?2")


def _pick(names, rx):
    hits = [n for n in names if rx.search(os.path.basename(str(n)))]
    return sorted(hits)[0] if hits else None


def pick_unet(names):
    return _pick(names, FLUX2_RX)


def pick_gguf(names):
    """8판: Flux 2 Dev GGUF(사람 사진 기본 흐름). 이름에 flux 2 dev 이고 .gguf 로 끝나는 것만."""
    return _pick([n for n in names if str(n).lower().endswith(".gguf")], FLUX2_RX)


def pick_lora(names, want):
    """8판: LoRA 이름(예: korean_f2d_1200)이 파일 이름에 든 것. 없으면 None."""
    w = str(want or "").strip().lower()
    if not w:
        return None
    hits = [n for n in names if w in os.path.basename(str(n)).lower()]
    return sorted(hits)[0] if hits else None


def pick_text_encoder(names):
    return _pick(names, TE_RX)


def pick_vae(names):
    """flux2 이름의 VAE 만. ae.safetensors 단독·Flux 1 VAE 는 None."""
    return _pick(names, VAE_RX)
