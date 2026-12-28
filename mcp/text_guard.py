#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""8판 글자 지키기 — 「넣은 사진 고쳐 그리기」에서 그림 엔진이 글자를 그리는 길을 없앤다.

이 파일은 글자 인식 파이썬(설정 tools.ocr_python — 비우면 메인 PC ComfyUI 의 python_embeded 를 스스로 찾음)으로
따로 돈다. 앱 서버·도구 서버는 표준 라이브러리만 쓰므로 그림 계산(numpy·Pillow)과 글자 인식(EasyOCR 한국어)은 여기서만.

명령(전부 결과는 JSON 한 덩어리를 표준출력 마지막 줄에):
  probe  --models DIR                       글자 인식이 되는지(패키지·모델 파일) → {ok, backend, missing[], why}
  detect --image P --models DIR             줄 단위 글자 상자 → {ok, lines:[{box:[x0,y0,x1,y1], text, conf}], size}
  mask   --image P --lines J --out M.png    고쳐 그릴 덮개(흰색 = 다시 그림, 검정 = 글자 칸 — 그대로 둠)
  finish --orig P --edited E --lines J --out O [--replace R.json] [--browser B] [--font F] [--models DIR]
         → 원본 글자 칸을 원래 자리·원래 픽셀 그대로 다시 붙이고(가장자리 3px 만 부드럽게), 바꿀 줄은 바탕을 늘여 지운 뒤
           새 글자를 HTML→PNG(프리텐다드)로 얹는다. 붙인 뒤 다시 글자 인식을 돌려 원본에 없던 글자(엔진이 그린 외계어)가
           보이면 그 자리를 원본으로 되돌리고, 그래도 남으면 ok=false(결과를 내보내지 않음).

규칙(지시서 8판):
- 신뢰도 0.5 이상은 글자, 0.3~0.5 도 글자로 보고 지킴, 0.3 미만은 무시.
- 크기 상관없이(작은 날짜·가격 포함) 한 줄이라도 있으면 모든 글자 칸을 지킨다. 작은 글자를 놓치지 않게 확대(mag_ratio 2)로 찾는다.
- 새 글자는 그림 엔진이 아니라 HTML→PNG 렌더(프리텐다드 static/fonts)로. 브라우저(엣지·크롬)를 못 찾을 때만 같은 프리텐다드 글꼴
  파일을 Pillow 로 그린다(일반 고딕 금지 — 프리텐다드 파일이 없으면 바꾸지 않고 실패로 돌려준다).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
# 앱이 ComfyUI 파이썬을 건드리지 않고 따로 폴더(--target)에 깐 글자 인식 패키지 — ComfyUI 쪽 패키지(torch·numpy)가 먼저
_SITE = os.environ.get("CHASEONU_OCR_SITE") or ""
if _SITE and os.path.isdir(_SITE) and _SITE not in sys.path:
    sys.path.append(_SITE)
FONT_FILE = os.path.join(APP, "static", "fonts", "PretendardVariable.woff2")
CONF_KEEP = 0.3          # 이 아래는 무시
CONF_SURE = 0.5          # 이 위는 확실한 글자(0.3~0.5 도 지킴 — 보고 칸만 나눔)
FEATHER = 3              # (옛 값, 덮개 여유 계산에만) 붙일 때 바깥 가장자리 부드럽게(px)
ALIEN_FEATHER = 6        # (옛 값)
HOLD = 4                 # 8판 r1: 글자 칸 바로 바깥 4px 는 원본 그대로(원본 비율 1)
FADE = 72                # 그 바깥 72px 동안 원본 → 엔진으로 천천히(코사인) — 네모판 경계가 눈에 안 보이게
ALIEN_HOLD = 4           # 외계어 되돌림: 찾은 상자 + 4px 는 원본(색 맞춤) 그대로
ALIEN_FADE = 32          # 그 바깥 32px 동안 천천히 엔진 그림으로
ALIEN_CONF = 0.1         # 외계어 검사: 신뢰도 0.1 이상이면 한 글자라도 글자로 봄
EASYOCR_FILES = ("craft_mlt_25k.pth", "korean_g2.pth")
WEIGHTS = (300, 400, 500, 600, 700, 800, 900)


def out(obj):
    sys.stdout.write("\n" + json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------------ 글자 인식
def models_dir_easyocr(models):
    return os.path.join(models, "easyocr")


def probe(models):
    missing = []
    try:
        import numpy  # noqa: F401
        from PIL import Image  # noqa: F401
    except Exception as e:  # noqa
        return {"ok": False, "backend": "", "missing": ["numpy·Pillow"], "why": "no_imaging", "err": type(e).__name__}
    try:
        import easyocr  # noqa: F401
    except Exception as e:  # noqa
        return {"ok": False, "backend": "easyocr", "missing": ["easyocr 패키지"], "why": "no_package", "err": type(e).__name__}
    d = models_dir_easyocr(models)
    for f in EASYOCR_FILES:
        if not os.path.isfile(os.path.join(d, f)):
            missing.append(f)
    if missing:
        return {"ok": False, "backend": "easyocr", "missing": missing, "why": "no_model", "dir": d}
    return {"ok": True, "backend": "easyocr", "missing": [], "why": "", "dir": d}


_READER = {}


def reader(models):
    if "r" not in _READER:
        import easyocr
        try:
            import torch
            gpu = bool(torch.cuda.is_available())
        except Exception:  # noqa
            gpu = False
        import warnings
        warnings.filterwarnings("ignore")
        _READER["r"] = easyocr.Reader(["ko", "en"], gpu=gpu, model_storage_directory=models_dir_easyocr(models),
                                      download_enabled=False, verbose=False)
    return _READER["r"]


def merge_lines(segs):
    """EasyOCR 조각 → 줄. 세로로 반 이상 겹치고 가로 틈이 글자 높이 1.2배 안이면 한 줄."""
    segs = sorted(segs, key=lambda s: (s["box"][1], s["box"][0]))
    lines = []
    for s in segs:
        x0, y0, x1, y1 = s["box"]
        h = y1 - y0
        best = None
        for ln in lines:
            lx0, ly0, lx1, ly1 = ln["box"]
            lh = ly1 - ly0
            ov = min(y1, ly1) - max(y0, ly0)
            if ov < 0.5 * min(h, lh):
                continue
            gap = max(x0 - lx1, lx0 - x1)
            if gap <= 1.2 * max(h, lh):
                best = ln
                break
        if best is None:
            lines.append({"box": [x0, y0, x1, y1], "parts": [s]})
        else:
            best["parts"].append(s)
            b = best["box"]
            best["box"] = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
    outl = []
    for ln in lines:
        parts = sorted(ln["parts"], key=lambda s: s["box"][0])
        outl.append({"box": [int(v) for v in ln["box"]], "text": " ".join(p["text"] for p in parts).strip(),
                     "conf": round(min(p["conf"] for p in parts if not p.get("noise")) if any(not p.get("noise") for p in parts)
                                   else min(p["conf"] for p in parts), 3),
                     "sure": all(p["conf"] >= CONF_SURE for p in parts),
                     "parts_": parts})
    outl.sort(key=lambda l_: (l_["box"][1], l_["box"][0]))
    return outl


ALNUM_RX = re.compile(r"[0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ]")
HANGUL_RX = re.compile(r"[가-힣]")


def recheck(r, arr, box):
    """신뢰도가 0.5 아래인 조각은 둘레를 조금 넓힌 잘라 낸 칸을 1배·2배로 다시 읽어 더 높은 값을 쓴다."""
    import numpy as np
    from PIL import Image
    H, W = arr.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    p = 6
    crop = Image.fromarray(arr[max(0, y0 - p):min(H, y1 + p), max(0, x0 - p):min(W, x1 + p)]).convert("L")
    best = (None, -1.0)
    for sc in (1, 2):
        c = crop if sc == 1 else crop.resize((crop.width * 2, crop.height * 2), Image.LANCZOS)
        try:
            res = r.recognize(np.asarray(c))
        except Exception:  # noqa
            continue
        for _b, t, cf in res:
            if float(cf) > best[1] and str(t).strip():
                best = (str(t).strip(), float(cf))
    return best


def looks_noise(text, conf):
    """사진 속 동그라미·나뭇잎이 「0」「C」「(」로 읽히는 일 막기: 글자·숫자가 하나뿐인 영문·숫자·기호 줄은 0.9 이상만."""
    al = ALNUM_RX.findall(text)
    if not al:
        return True
    if len(al) == 1 and not HANGUL_RX.search(text) and conf < 0.9:
        return True
    return False


def detect_arr(arr, models):
    r = reader(models)
    res = r.readtext(arr, mag_ratio=2.0, text_threshold=0.6, low_text=0.35)
    segs, ignored = [], []
    for box, text, conf in res:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        bx = [min(xs), min(ys), max(xs), max(ys)]
        text, conf = str(text).strip(), float(conf)
        if conf < CONF_SURE and len(ALNUM_RX.findall(text)) >= 2:   # 한 글자 조각(동그라미 오인식 꼴)은 다시 읽어 올리지 않음
            t2, c2 = recheck(r, arr, bx)
            if t2 is not None and c2 > conf:
                text, conf = t2, c2
        if conf < CONF_KEEP or not text:
            ignored.append({"text": text, "conf": round(conf, 3), "box": [int(v) for v in bx]})
            continue
        segs.append({"box": bx, "text": text, "conf": conf, "noise": looks_noise(text, conf)})
    lines = []
    for ln in merge_lines(segs):
        # 줄 전체가 동그라미 오인식 꼴 조각뿐이면 버린다(같은 줄의 「-」「:」 같은 기호는 옆 글자와 한 줄로 지킴)
        if all(p_.get("noise") for p_ in ln.pop("parts_", [])) or looks_noise(ln["text"], ln["conf"]):
            ignored.append({"text": ln["text"], "conf": ln["conf"], "box": ln["box"]})
            continue
        lines.append(ln)
    return lines, ignored


def detect(image, models):
    import numpy as np
    from PIL import Image
    im = Image.open(image).convert("RGB")
    lines, ignored = detect_arr(np.asarray(im), models)
    return {"ok": True, "lines": lines, "ignored": ignored, "size": list(im.size)}


# ------------------------------------------------------------------ 상자·덮개
def pad_box(box, size, extra=0):
    x0, y0, x1, y1 = box
    h = max(1, y1 - y0)
    p = max(3, int(round(0.25 * h))) + extra
    W, H = size
    return [max(0, x0 - p), max(0, y0 - p), min(W, x1 + p), min(H, y1 + p)]


def box_mask(size, boxes):
    import numpy as np
    W, H = size
    m = np.zeros((H, W), bool)
    for b in boxes:
        x0, y0, x1, y1 = [int(v) for v in b]
        m[y0:y1, x0:x1] = True
    return m


def dilate(m, n):
    import numpy as np
    out_ = m.copy()
    for _ in range(n):
        p = np.pad(out_, 1)
        out_ = (p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
                | p[:-2, :-2] | p[:-2, 2:] | p[2:, :-2] | p[2:, 2:])
    return out_


MASK_RAMP = 28          # 덮개 경사(px): 글자 칸 둘레에서 엔진이 고치는 힘을 0 → 1 로 천천히 올림(사각 자국 막기)


def dist_out(m, maxd):
    """덮개 m 밖으로 몇 px 떨어졌는지(안 = 0, maxd 넘으면 maxd+1). 가로세로·대각을 번갈아 넓혀 팔각(둥근 모서리)으로 잼."""
    import numpy as np
    d = np.full(m.shape, maxd + 1, np.int32)
    d[m] = 0
    cur = m.copy()
    for i in range(1, maxd + 1):
        p = np.pad(cur, 1)
        nxt = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
        if i % 2 == 0:
            nxt = nxt | p[:-2, :-2] | p[:-2, 2:] | p[2:, :-2] | p[2:, 2:]
        d[nxt & ~cur] = i
        cur = nxt
        if cur.all():
            break
    return d


def soft_alpha(m, hold, fade):
    """원본 비율: 덮개 안·바로 바깥 hold px = 1, 그 바깥 fade px 동안 코사인으로 1 → 0."""
    import numpy as np
    if not m.any():
        return np.zeros(m.shape)
    ys, xs = np.nonzero(m)
    H, W = m.shape
    pad = hold + fade + 2
    y0, y1, x0, x1 = max(0, ys.min() - pad), min(H, ys.max() + pad + 1), max(0, xs.min() - pad), min(W, xs.max() + pad + 1)
    d = dist_out(m[y0:y1, x0:x1], hold + fade)
    t = np.clip((d - hold) / float(fade), 0, 1)
    a = np.where(d <= hold, 1.0, 0.5 * (1 + np.cos(np.pi * t)))
    out_ = np.zeros(m.shape)
    out_[y0:y1, x0:x1] = a
    return out_


def plate_boxes(O, boxes):
    """글자가 얹힌 작은 바탕판(가격표·날짜 띠처럼 둘레와 색이 다른 닫힌 판)을 찾아 그 판 전체를 지킬 칸에 더한다.
    글자 칸 둘레 띠의 색과 비슷한(±14) 화소를 칸에서부터 넓혀 가다, 정해 둔 창(칸 높이 2배·칸 너비 1.5배 밖)에 닿으면
    「큰 바탕(카드·하늘)」이라 더하지 않는다. 판을 반만 지키면 나머지 반이 흐려져 판이 잘려 보이므로."""
    import numpy as np
    H, W = O.shape[:2]
    out_ = []
    for b in boxes:
        x0, y0, x1, y1 = [int(v) for v in b]
        bh, bw = y1 - y0, x1 - x0
        X0, Y0 = max(0, x0 - int(1.5 * bw)), max(0, y0 - 2 * bh)
        X1, Y1 = min(W, x1 + int(1.5 * bw)), min(H, y1 + 2 * bh)
        win = O[Y0:Y1, X0:X1].astype(int)
        ring = ring_pixels(O, [x0, y0, x1, y1], 2).astype(int)
        if not len(ring) or float(np.abs(ring - np.median(ring, 0)).mean()) > 6:
            continue                       # 칸 둘레가 고르지 않음 — 판 위의 글자가 아님
        col = np.median(ring, 0)
        sim = np.abs(win - col).max(-1) <= 14
        reg = np.zeros(sim.shape, bool)
        reg[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] = True
        for _ in range(max(bh, bw) * 3):
            p = np.pad(reg, 1)
            nxt = (p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]) & (sim | reg)
            if (nxt == reg).all():
                break
            reg = nxt
        if reg[0].any() or reg[-1].any() or reg[:, 0].any() or reg[:, -1].any():
            continue                       # 창 끝까지 번짐 — 큰 바탕
        ys, xs = np.nonzero(reg)
        pb = [X0 + int(xs.min()) - 2, Y0 + int(ys.min()) - 2, X0 + int(xs.max()) + 3, Y0 + int(ys.max()) + 3]
        pb = [max(0, pb[0]), max(0, pb[1]), min(W, pb[2]), min(H, pb[3])]
        if (pb[2] - pb[0]) * (pb[3] - pb[1]) > (x1 - x0) * (y1 - y0) * 1.1:
            out_.append(pb)
    return out_


def protect_boxes(O, lines, size):
    """지킬 칸 = 글자 줄 칸 + (있으면) 그 글자가 얹힌 작은 바탕판."""
    kb = [pad_box(l_["box"], size) for l_ in lines]
    return kb, plate_boxes(O, kb)


def make_mask(image, lines, outp):
    """덮개: 흰색 = 엔진이 다시 그려도 되는 곳 · 검정 = 글자 칸(+ 바로 바깥 4px). 그 둘레 72px 는 회색으로 서서히 밝아진다
    (붙일 때 쓰는 원본 비율과 같은 곡선) — 엔진이 바꾼 색·결이 글자 칸 쪽으로 천천히 원본으로 돌아온다."""
    import numpy as np
    from PIL import Image
    im = Image.open(image)
    kb, pb = protect_boxes(np.asarray(im.convert("RGB")), lines, im.size)
    keep = box_mask(im.size, kb + pb)
    val = 1.0 - soft_alpha(keep, HOLD, FADE)
    Image.fromarray((val * 255 + 0.5).astype("uint8"), "L").save(outp)
    return {"ok": True, "protected_px": int(keep.sum()), "hold_px": HOLD, "fade_px": FADE, "size": list(im.size)}


# ------------------------------------------------------------------ 바탕 지우기(그림 엔진 아님)
def ring_pixels(arr, b, t=3):
    H, W = arr.shape[:2]
    x0, y0, x1, y1 = b
    top = arr[max(0, y0 - t):y0, x0:x1].reshape(-1, 3)
    bot = arr[y1:min(H, y1 + t), x0:x1].reshape(-1, 3)
    lef = arr[y0:y1, max(0, x0 - t):x0].reshape(-1, 3)
    rig = arr[y0:y1, x1:min(W, x1 + t)].reshape(-1, 3)
    import numpy as np
    return np.concatenate([top, bot, lef, rig], 0)


def erase_region(arr, b):
    """바탕색·주변 늘이기: 칸 위·아래 줄을 세로로 잇고(열마다), 좌·우 칸을 가로로 이어 둘을 평균. 바탕이 고르면 바탕색 하나로."""
    import numpy as np
    H, W = arr.shape[:2]
    x0, y0, x1, y1 = b
    ring = ring_pixels(arr, b).astype(float)
    bg = np.median(ring, 0) if len(ring) else np.array([255.0, 255.0, 255.0])
    if len(ring) and float(np.abs(ring - bg).mean()) < 4.0:
        fill = np.broadcast_to(bg, (y1 - y0, x1 - x0, 3)).copy()
    else:
        f = arr.astype(float)
        top = f[max(0, y0 - 3):y0, x0:x1].mean(0) if y0 > 0 else None
        bot = f[y1:min(H, y1 + 3), x0:x1].mean(0) if y1 < H else None
        top = bot if top is None else top
        bot = top if bot is None else bot
        if top is None:
            top = bot = np.broadcast_to(bg, (x1 - x0, 3)).astype(float)
        hgt = y1 - y0
        ty = (np.arange(hgt) + 1) / (hgt + 1)
        vert = top[None] * (1 - ty)[:, None, None] + bot[None] * ty[:, None, None]
        lef = f[y0:y1, x0 - 3:x0].mean(1) if x0 >= 3 else vert[:, 0]
        rig = f[y0:y1, x1:x1 + 3].mean(1) if x1 + 3 <= W else vert[:, -1]
        wid = x1 - x0
        tx = (np.arange(wid) + 1) / (wid + 1)
        hor = lef[:, None] * (1 - tx)[None, :, None] + rig[:, None] * tx[None, :, None]
        fill = (vert + hor) / 2
    return np.clip(fill + 0.5, 0, 255).astype("uint8"), bg


def pushpull_fill(arr, box, margin=32):
    """칸을 둘레 색으로 메우기(밀고 당기기: 칸 밖 화소만 2배씩 줄여 평균 → 다시 키워 빈 곳을 채움). 줄무늬·사각 없이 부드럽게.
    엔진이 그린 외계어 자리를 지울 때 씀(그림 엔진 아님)."""
    import numpy as np
    H, W = arr.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    X0, Y0, X1, Y1 = max(0, x0 - margin), max(0, y0 - margin), min(W, x1 + margin), min(H, y1 + margin)
    img = arr[Y0:Y1, X0:X1].astype(float)
    known = np.ones(img.shape[:2], bool)
    known[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] = False

    def rec(im, kn):
        h, w = kn.shape
        if kn.all() or h <= 1 or w <= 1:
            if not kn.any():
                return np.broadcast_to(im.mean((0, 1)), im.shape).copy()
            return im
        hh, ww = (h + 1) // 2, (w + 1) // 2
        pi = np.zeros((hh * 2, ww * 2, 3))
        pk = np.zeros((hh * 2, ww * 2))
        pi[:h, :w] = im * kn[..., None]
        pk[:h, :w] = kn
        sw = pk.reshape(hh, 2, ww, 2).sum((1, 3))
        sc = pi.reshape(hh, 2, ww, 2, 3).sum((1, 3))
        small = sc / np.maximum(sw, 1e-9)[..., None]
        filled = rec(small, sw > 0)
        up = filled.repeat(2, 0).repeat(2, 1)[:h, :w]
        for _k in range(2):     # 계단(네모 덩어리) 없이 — [1,2,1] 로 가로·세로 고르기
            pp = np.pad(up, ((1, 1), (0, 0), (0, 0)), mode="edge")
            up = (pp[:-2] + 2 * pp[1:-1] + pp[2:]) / 4
            pp = np.pad(up, ((0, 0), (1, 1), (0, 0)), mode="edge")
            up = (pp[:, :-2] + 2 * pp[:, 1:-1] + pp[:, 2:]) / 4
        out_ = im.copy()
        out_[~kn] = up[~kn]
        return out_
    for _ in range(2):          # 한 번 채운 뒤 칸 안만 한 번 더 고르게
        img = rec(img, known)
    return np.clip(img[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] + 0.5, 0, 255).astype("uint8")


# ------------------------------------------------------------------ 글자 모양 재기
def ink_of(arr, b, bg):
    """칸 안 글자 잉크: 바탕과 색 거리가 큰 픽셀. (잉크 마스크, 잉크 상자[x0,y0,x1,y1] 이미지 좌표, 글자색)"""
    import numpy as np
    x0, y0, x1, y1 = b
    crop = arr[y0:y1, x0:x1].astype(float)
    d = np.sqrt(((crop - bg) ** 2).sum(-1))
    mx = float(d.max()) if d.size else 0.0
    if mx < 20:
        return None, None, None
    m = d > max(20.0, 0.45 * mx)
    ys, xs = np.nonzero(m)
    strong = d >= np.percentile(d[m], 70)
    color = np.median(crop[strong], 0)
    return m, [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1], color


def pil_font(size, weight):
    from PIL import ImageFont
    f = ImageFont.truetype(FONT_FILE, max(4, int(round(size))))
    try:
        f.set_variation_by_axes([weight])
    except Exception:  # noqa
        pass
    return f


def pil_ink(text, size, weight):
    """(잉크 마스크 numpy bool, 잉크 상자 높이, 채움 비율)."""
    import numpy as np
    from PIL import Image, ImageDraw
    f = pil_font(size, weight)
    w = int(f.getlength(text) + size * 2)
    h = int(size * 2.2)
    im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(im).text((size // 2, size // 2), text, font=f, fill=255)
    a = np.asarray(im) > 110
    ys, xs = np.nonzero(a)
    if not len(ys):
        return a, 0, 0.0
    hh = ys.max() - ys.min() + 1
    ww = xs.max() - xs.min() + 1
    return a, hh, float(a.sum()) / float(hh * ww)


def fit_font(orig_text, ink_mask, ink_box):
    """원래 줄과 같은 크기·굵기: 원문 글자(인식 결과)를 프리텐다드로 그려 잉크 높이·채움 비율이 가장 가까운 값."""
    ih = ink_box[3] - ink_box[1]
    iw = ink_box[2] - ink_box[0]
    fill = float(ink_mask.sum()) / float(max(1, ih * iw))
    ref = orig_text if orig_text.strip() else "가"
    best = None
    for wgt in WEIGHTS:
        _a, h100, _f = pil_ink(ref, 100, wgt)
        if not h100:
            continue
        size = 100.0 * ih / h100
        _a2, _h2, f2 = pil_ink(ref, size, wgt)
        score = abs(f2 - fill)
        if best is None or score < best[0]:
            best = (score, size, wgt)
    if best is None:
        return max(8.0, ih * 1.25), 600
    return best[1], best[2]


def align_of(line_box, size, all_lines):
    """줄 정렬: 그림 가운데에 걸쳐 있으면 가운데, 오른쪽 끝에 붙어 있으면 오른쪽, 그 밖은 왼쪽."""
    W = size[0]
    x0, _y0, x1, _y1 = line_box
    cx = (x0 + x1) / 2
    if abs(cx - W / 2) <= 0.03 * W:
        return "center"
    if x0 > W / 2 and (W - x1) <= 0.12 * W:
        return "right"
    return "left"


# ------------------------------------------------------------------ HTML → PNG
def find_browser(hint=""):
    if hint and os.path.isfile(hint):
        return hint
    env = os.environ.get("CHASEONU_BROWSER", "")
    if env and os.path.isfile(env):
        return env
    cands = []
    for root in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("LOCALAPPDATA", "")):
        if root:
            cands += [os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"),
                      os.path.join(root, "Google", "Chrome", "Application", "chrome.exe")]
    for c in cands:
        if os.path.isfile(c):
            return c
    for n in ("msedge", "chromium", "chromium-browser", "google-chrome", "chrome"):
        w = shutil.which(n)
        if w:
            return w
    return ""


def html_render(texts, size, weight, browser):
    """검정 글자 · 흰 바탕으로 줄마다 그린다(프리텐다드 파일을 글 안에 넣어 글꼴이 늦게 붙는 일 없게, font-display:block).
    돌려줌 [잉크 알파(0~1 float) …] 줄 순서대로, 각 줄의 잉크 맨 위 y(같은 기준선에서 잰 값)."""
    import numpy as np
    from PIL import Image
    with open(FONT_FILE, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    px = max(4, int(round(size)))
    row_h = int(px * 2.4)
    width = int(max(len(t) for t in texts) * px * 1.25 + px * 4)
    height = row_h * len(texts) + 20
    rows = "".join(f'<div class="r" style="top:{10 + i * row_h + int(px * 0.6)}px">{esc(t)}</div>' for i, t in enumerate(texts))
    html = ("<!doctype html><html><head><meta charset='utf-8'><style>"
            "@font-face{font-family:'PretendardV8';src:url(data:font/woff2;base64," + b64 + ") format('woff2-variations');"
            "font-weight:45 920;font-display:block}"
            f"html,body{{margin:0;padding:0;background:#fff;width:{width}px;height:{height}px;overflow:hidden}}"
            f".r{{position:absolute;left:{px}px;font-family:'PretendardV8';font-size:{px}px;font-weight:{int(weight)};"
            "line-height:1;color:#000;white-space:pre;font-kerning:normal;-webkit-font-smoothing:antialiased}"
            "</style></head><body>" + rows + "</body></html>")
    td = tempfile.mkdtemp(prefix="cs-txt-")
    hp = os.path.join(td, "t.html")
    pp = os.path.join(td, "t.png")
    with open(hp, "w", encoding="utf-8") as f:
        f.write(html)
    url = "file:///" + hp.replace("\\", "/").lstrip("/")
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
           "--no-first-run", "--no-default-browser-check", "--disable-component-update", "--disable-extensions",
           "--disable-background-networking", "--virtual-time-budget=3000", "--user-data-dir=" + os.path.join(td, "prof"),
           f"--window-size={width},{height}", "--screenshot=" + pp, url]
    if os.name != "nt":
        cmd.insert(1, "--no-sandbox")
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        im = Image.open(pp).convert("L")
        a = 1.0 - np.asarray(im).astype(float) / 255.0
    finally:
        shutil.rmtree(td, ignore_errors=True)
    outs = []
    for i in range(len(texts)):
        band = a[10 + i * row_h: 10 + (i + 1) * row_h]
        outs.append((band, 10 + i * row_h))
    return outs


def pil_render(texts, size, weight):
    import numpy as np
    from PIL import Image, ImageDraw
    f = pil_font(size, weight)
    px = max(4, int(round(size)))
    row_h = int(px * 2.4)
    width = int(max(f.getlength(t) for t in texts) + px * 4)
    im = Image.new("L", (width, row_h * len(texts) + 20), 0)
    d = ImageDraw.Draw(im)
    for i, t in enumerate(texts):
        d.text((px, 10 + i * row_h + int(px * 0.6)), t, font=f, fill=255)
    a = np.asarray(im).astype(float) / 255.0
    return [(a[10 + i * row_h: 10 + (i + 1) * row_h], 10 + i * row_h) for i in range(len(texts))]


def render(texts, size, weight, browser):
    return html_render(texts, size, weight, browser) if browser else pil_render(texts, size, weight)


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def bbox_alpha(a, thr=0.25):
    import numpy as np
    ys, xs = np.nonzero(a > thr)
    if not len(ys):
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


# ------------------------------------------------------------------ 붙이기
def feather_alpha(keep, n=FEATHER):
    """글자 칸 안 = 1(원본 그대로), 바깥 n px 은 1→0 으로 줄어듦, 그 밖 0."""
    import numpy as np
    a = keep.astype(float)
    cur = keep
    for i in range(1, n + 1):
        nxt = dilate(cur, 1)
        ring = nxt & ~cur
        a[ring] = (n + 1 - i) / (n + 1)
        cur = nxt
    return a


def finish(orig, edited, lines, outp, replace=None, browser="", models=""):
    import numpy as np
    from PIL import Image
    o_im = Image.open(orig).convert("RGB")
    e_im = Image.open(edited).convert("RGB")
    if e_im.size != o_im.size:
        e_im = e_im.resize(o_im.size, Image.LANCZOS)
    O = np.asarray(o_im).copy()
    E = np.asarray(e_im).copy()
    size = o_im.size
    report = {"kept": [], "replaced": [], "renderer": "", "postcheck": {}, "restored_alien": 0}
    rep = {}
    for r in replace or []:
        try:
            rep[int(r["line"])] = str(r["to"])
        except Exception:  # noqa
            continue
    # 1) 원본 칸 붙이기(바꿀 줄은 원본에서 바탕을 늘여 지운 칸을 붙임)
    base = O.copy()
    texts_info = []
    for i, ln in enumerate(lines):
        b = pad_box(ln["box"], size)
        if i in rep:
            fill, bg = erase_region(O, b)
            m, ib, color = ink_of(O, b, bg)
            x0, y0, x1, y1 = b
            base[y0:y1, x0:x1] = fill
            texts_info.append((i, ln, b, ib, m, color, bg))
    keep_boxes, plates = protect_boxes(O, lines, size)
    keep = box_mask(size, keep_boxes + plates)
    a = soft_alpha(keep, HOLD, FADE)[..., None]      # 칸 안 + 바로 바깥 4px = 원본 · 그 바깥 72px 동안 천천히 엔진으로
    R = np.clip(a * base + (1 - a) * E + 0.5, 0, 255).astype("uint8")
    for i, ln in enumerate(lines):
        if i not in rep:
            report["kept"].append({"line": i, "text": ln["text"], "conf": ln["conf"]})
    # 2) 새 글자 얹기(HTML → PNG, 프리텐다드)
    if texts_info:
        if not os.path.isfile(FONT_FILE):
            return {"ok": False, "why": "no_font", "error": "프리텐다드 글꼴 파일이 없어 글자를 바꾸지 않았습니다."}
        br = find_browser(browser)
        report["renderer"] = "html:" + os.path.basename(br) if br else "pillow-pretendard"
        for (i, ln, b, ib, m, color, bg) in texts_info:
            new = rep[i]
            if ib is None:
                ib = ln["box"]
                m = np.ones((ib[3] - ib[1], ib[2] - ib[0]), bool)
                color = np.array([0.0, 0.0, 0.0])
            size_px, wgt = fit_font(ln["text"], m, ib)
            W = size[0]
            align = align_of(ln["box"], size, lines)
            # 줄이 그림 밖으로 나가면 글자 크기를 줄여 맞춘다
            for _try in range(6):
                pair = render([ln["text"] or new, new], size_px, wgt, br)
                (a_ref, _o1), (a_new, _o2) = pair
                rb, nb = bbox_alpha(a_ref), bbox_alpha(a_new)
                if not nb:
                    return {"ok": False, "why": "render_empty", "error": "새 글자를 그리지 못했습니다."}
                nw = nb[2] - nb[0]
                if align == "center":
                    nx0 = int(round((ib[0] + ib[2]) / 2 - nw / 2))
                elif align == "right":
                    nx0 = ib[2] - nw
                else:
                    nx0 = ib[0]
                margin = max(2, int(0.02 * W))
                if nx0 >= margin and nx0 + nw <= W - margin:
                    break
                size_px *= 0.88
            # 세로: 같은 렌더에서 원문 줄 잉크 맨 위와 새 줄 잉크 맨 위의 차이를 그대로(기준선 맞춤)
            dy = (nb[1] - (rb[1] if rb else nb[1]))
            ny0 = ib[1] + dy
            glyph = a_new[nb[1]:nb[3], nb[0]:nb[2]]
            H = size[1]
            gx0, gy0 = max(0, nx0), max(0, ny0)
            gx1, gy1 = min(W, nx0 + glyph.shape[1]), min(H, ny0 + glyph.shape[0])
            g = glyph[gy0 - ny0:gy1 - ny0, gx0 - nx0:gx1 - nx0][..., None]
            under = R[gy0:gy1, gx0:gx1].astype(float)
            R[gy0:gy1, gx0:gx1] = np.clip(g * color + (1 - g) * under + 0.5, 0, 255).astype("uint8")
            report["replaced"].append({"line": i, "from": ln["text"], "to": new, "font_px": round(float(size_px), 1),
                                       "weight": int(wgt), "align": align, "color": [int(c) for c in color],
                                       "box": [gx0, gy0, gx1, gy1], "font": "Pretendard Variable"})
    # 3) 다시 인식 — 원본과 픽셀이 다른 곳에서 글자(신뢰도 0.1 이상, 한 글자도)가 읽히면 엔진이 그린 외계어로 보고 그 자리를
    #    원본 픽셀로 되돌린다(지킨 칸·새로 얹은 줄과 겹친 부분은 빼고). 4번 되돌려도 남으면 내보내지 않는다. 글자 없던 사진도 같다.
    replaced_regions, allowed = [], []
    for r_ in report["replaced"]:
        x0, y0, x1, y1 = pad_box(r_["box"], size, 2)
        replaced_regions.append(([x0, y0, x1, y1], R[y0:y1, x0:x1].copy()))
        kb = keep_boxes[r_["line"]]       # 새로 얹은 줄 자리 = 새 글자 상자 ∪ 원래 줄 칸(+ 글자 높이 절반 여유)
        m_ = max(4, (y1 - y0) // 2)
        allowed.append([max(0, min(x0, kb[0]) - m_), max(0, min(y0, kb[1]) - m_), min(size[0], max(x1, kb[2]) + m_),
                        min(size[1], max(y1, kb[3]) + m_)])
    if models:
        report["postcheck"] = postcheck_restore(O, R, models, report, allowed=allowed,
                                                protect=keep_boxes + plates)
        if not report["postcheck"].get("ok"):
            return {"ok": False, "why": "alien_text", "error": "고친 그림에 원본에 없던 글자 모양이 남아 내보내지 않았습니다.",
                    "report": report}
        R = report["postcheck"].pop("_R")
    # 4) 마지막: 지킨 원본 칸이 언제나 이긴다 — 원본 칸을 다시 붙이고(새로 얹은 줄 자리는 얹은 그대로), 실제 픽셀 차이 0 인 줄만 센다
    R = R.copy()
    for x0, y0, x1, y1 in plates:            # 바탕판(바꿀 줄은 지운 바탕 그대로 · 새로 얹은 줄 자리는 아래에서 다시 덮음)
        R[y0:y1, x0:x1] = base[y0:y1, x0:x1]
    report["plates"] = plates
    for i, ln in enumerate(lines):
        if i not in rep:
            x0, y0, x1, y1 = keep_boxes[i]
            R[y0:y1, x0:x1] = O[y0:y1, x0:x1]
    for (x0, y0, x1, y1), pix in replaced_regions:
        R[y0:y1, x0:x1] = pix
    verified = []
    for k in report["kept"]:
        x0, y0, x1, y1 = keep_boxes[k["line"]]
        k["max_diff"] = int(np.abs(R[y0:y1, x0:x1].astype(int) - O[y0:y1, x0:x1].astype(int)).max()) if x1 > x0 and y1 > y0 else 0
        if k["max_diff"] == 0:
            verified.append(k["line"])
    report["kept_verified"] = len(verified)
    Image.fromarray(R, "RGB").save(outp)
    report["ok"] = True
    return report


def same_frac(O, R, box):
    import numpy as np
    x0, y0, x1, y1 = [int(v) for v in box]
    a, b = O[y0:y1, x0:x1], R[y0:y1, x0:x1]
    if not a.size:
        return 1.0
    return float((np.abs(a.astype(int) - b.astype(int)).max(-1) == 0).mean())


def detect_all(arr, models):
    """외계어 검사용: 글자 자리 찾기를 조금 더 예민하게(text 0.5 · low 0.3), 신뢰도 0.1 이상이면 한 글자·기호도 모두."""
    r = reader(models)
    res = r.readtext(arr, mag_ratio=2.0, text_threshold=0.5, low_text=0.3)
    out_ = []
    for box, text, conf in res:
        if float(conf) < ALIEN_CONF:
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        out_.append({"box": [int(min(xs)), int(min(ys)), int(max(xs)) + 1, int(max(ys)) + 1], "text": str(text).strip(),
                     "conf": round(float(conf), 3)})
    return out_


def _hp(A):
    """세부 결: 화소와 둘레 5×5 평균의 차(세 색 중 큰 값)."""
    import numpy as np
    A = A.astype(float)
    k = 2
    p = np.pad(A, ((k, k), (k, k), (0, 0)), mode="edge")
    c = np.cumsum(np.cumsum(p, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0), (0, 0)))
    n = 2 * k + 1
    s_ = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return np.abs(A - s_ / (n * n)).max(-1)


def _boxblur(A, k):
    import numpy as np
    A = A.astype(float)
    p = np.pad(A, ((k, k), (k, k), (0, 0)), mode="edge")
    c = np.cumsum(np.cumsum(p, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0), (0, 0)))
    n = 2 * k + 1
    return (c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]) / (n * n)


def color_matched_original(O, R, avoid, k=24):
    """원본 픽셀의 생김새(획·무늬)는 그대로, 밝기·색만 그 자리 결과 그림 둘레에 맞춘 것: O + (흐린 R − 흐린 O).
    흐리게 할 때 되돌릴 자리(avoid — 낙서·가짜 글자)는 빼고 둘레만 평균(낙서 색이 번지지 않게).
    외계어 자리를 원본으로 되돌릴 때 원본 색 그대로 붙이면 고쳐 그린 둘레와 색이 달라 네모 자국이 남으므로 이것을 붙인다."""
    import numpy as np
    w = (~avoid).astype(float)[..., None]
    Rf, Of = R.astype(float), O.astype(float)

    def mean_at(kk):
        ww = _boxblur(w, kk)
        return _boxblur(Rf * w, kk) / np.maximum(ww, 1e-3), _boxblur(Of * w, kk) / np.maximum(ww, 1e-3), ww
    # 가까운 둘레(k) → 둘레가 거의 다 낙서면 넓은 둘레(3k) → 그래도 없으면 그림 전체. 넓힐 때도 낙서 자리는 늘 뺀다
    # (빼지 않으면 가짜 글자 색이 번져 회색 네모). 바꿔 타는 자리는 부드럽게 섞어 선이 생기지 않게.
    keep = ~avoid
    d_all = (Rf[keep] - Of[keep]).mean(0) if keep.any() else np.zeros(3)
    r1, o1, w1 = mean_at(k)
    r3, o3, w3 = mean_at(3 * k)
    t3 = np.clip(w3 / 0.05, 0, 1)
    off3 = t3 * (r3 - o3) + (1 - t3) * d_all
    t1 = np.clip(w1 / 0.15, 0, 1)
    off = t1 * (r1 - o1) + (1 - t1) * off3
    rb, ob = off, 0.0
    return np.clip(O.astype(float) + rb - ob, 0, 255)


def stroke_marks(O, R, skip):
    """새로 생긴 가는 획(글자 조각 꼴) 찾기: 원본이 매끈하던 자리(세부 결 낮음)에 결과에서만 또렷한 가는 선이 생긴 덩어리.
    크기 6~140px 덩어리만(원본이 매끈하던 자리에 한해서). 인식기가 글자로 못 읽는 자모 조각·낙서용."""
    import numpy as np
    hR, hO = _hp(R), _hp(O)
    cand = (hR > 14) & (hR > 2.5 * hO + 8) & ~skip      # 원본 결보다 훨씬 또렷한 새 획만(원래 무늬가 있던 곳은 웬만해선 안 건드림)
    H, W = cand.shape
    ys, xs = np.nonzero(cand)
    if len(ys) > 400000:
        return []
    pts = set(zip(ys.tolist(), xs.tolist()))
    boxes = []
    while pts:
        sy, sx = pts.pop()
        st, n, y0, y1, x0, x1 = [(sy, sx)], 1, sy, sy, sx, sx
        while st:
            y, x = st.pop()
            for dy in (-2, -1, 0, 1, 2):
                for dx in (-2, -1, 0, 1, 2):
                    q = (y + dy, x + dx)
                    if q in pts:
                        pts.discard(q)
                        st.append(q)
                        n += 1
                        y0, y1, x0, x1 = min(y0, q[0]), max(y1, q[0]), min(x0, q[1]), max(x1, q[1])
        h, w = y1 - y0 + 1, x1 - x0 + 1
        if 6 <= max(h, w) <= 140 and n >= 8:
            boxes.append([x0, y0, x1 + 1, y1 + 1])
    return boxes


def same_structure(O, R, box):
    """상자 안 세부 결(획·무늬)이 원본과 같은가 — 밝기·색만 달라진 자리(색 맞춘 되돌림)는 같다고 봄."""
    import numpy as np
    x0, y0, x1, y1 = [int(v) for v in box]
    if x1 - x0 < 2 or y1 - y0 < 2:
        return True
    a = _hp(O[max(0, y0 - 3):y1 + 3, max(0, x0 - 3):x1 + 3])
    b = _hp(R[max(0, y0 - 3):y1 + 3, max(0, x0 - 3):x1 + 3])
    return float(np.abs(a - b).mean()) < 2.0 and float(np.abs(a - b).max()) < 30


def postcheck_restore(O, R, models, report, rounds=4, allowed=(), protect=()):
    import numpy as np
    out = {"rounds": []}
    size = (O.shape[1], O.shape[0])
    skip = box_mask(size, list(allowed) + list(protect))      # 겹친 부분은 빼고(지킨 칸은 마지막에 원본으로 다시 붙음)
    for rnd in range(rounds + 1):
        found = detect_all(R, models)
        alien, masks = [], []
        for f_ in found:
            if same_frac(O, R, f_["box"]) >= 0.9 or same_structure(O, R, f_["box"]):
                continue                     # 원본 픽셀(또는 원본 생김새 그대로 색만 맞춘) 자리 — 엔진이 만든 글자가 아님
            fx0, fy0, fx1, fy1 = f_["box"]
            fa = max(1, (fx1 - fx0) * (fy1 - fy0))
            if any(max(0, min(fx1, b[2]) - max(fx0, b[0])) * max(0, min(fy1, b[3]) - max(fy0, b[1])) >= 0.4 * fa for b in allowed):
                continue                     # 새로 얹은 줄을 읽은 것
            m = box_mask(size, [pad_box(f_["box"], size, 4)]) & ~skip
            if m.sum() < 4:
                continue                     # 지킨 칸·새 줄 안에만 있는 것
            alien.append(f_)
            masks.append(m)
        marks = stroke_marks(O, R, skip)
        for b in marks:
            m = box_mask(size, [pad_box(b, size, 2)]) & ~skip
            if m.sum() >= 4:
                alien.append({"box": b, "text": "(획)", "conf": 0.0})
                masks.append(m)
        out["rounds"].append({"found": len(found), "marks": len(marks), "alien": [f_["text"] for f_ in alien][:40]})
        if not alien:
            out["ok"] = True
            out["_R"] = R
            return out
        if rnd == rounds:
            break
        m = np.logical_or.reduce(masks)
        aa = soft_alpha(m, ALIEN_HOLD, ALIEN_FADE)
        aa[skip] = 0.0
        aa = aa[..., None]
        # 되돌릴 자리: 원본 생김새 그대로, 밝기·색만 둘레 결과에 맞춤(네모 자국 방지)
        T = color_matched_original(O, R, aa[..., 0] > 0)
        R = np.clip(aa * T + (1 - aa) * R + 0.5, 0, 255).astype("uint8")
        report.setdefault("alien_boxes", []).extend([pad_box(f_["box"], size, 4) for f_ in alien])
        report["restored_alien"] += len(alien)
    out["ok"] = False
    return out


def read_boxes(image, boxes, models):
    """정해진 칸(원본에서 찾은 줄 상자 + 붙이기 여유)만 잘라 다시 읽기 — 같은 픽셀이면 같은 글자가 나와야 한다."""
    import numpy as np
    from PIL import Image
    im = Image.open(image).convert("RGB")
    arr = np.asarray(im)
    r = reader(models)
    outr = []
    for b in boxes:
        x0, y0, x1, y1 = pad_box(b, im.size)
        res = r.readtext(arr[y0:y1, x0:x1], mag_ratio=2.0)
        res = sorted(res, key=lambda t: min(p[0] for p in t[0]))
        outr.append({"box": [x0, y0, x1, y1], "text": " ".join(str(t[1]).strip() for t in res).strip(),
                     "conf": round(min([float(t[2]) for t in res] or [0.0]), 3)})
    return outr


def _overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["probe", "detect", "mask", "finish", "read", "alien"])
    ap.add_argument("--models", default="")
    ap.add_argument("--image", default="")
    ap.add_argument("--lines", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--orig", default="")
    ap.add_argument("--edited", default="")
    ap.add_argument("--replace", default="")
    ap.add_argument("--browser", default="")
    a = ap.parse_args()
    t0 = time.time()
    try:
        if a.cmd == "probe":
            r = probe(a.models)
        elif a.cmd == "detect":
            p = probe(a.models)
            r = detect(a.image, a.models) if p["ok"] else dict(p, ok=False)
        elif a.cmd == "read":
            with open(a.lines, "r", encoding="utf-8") as f:
                r = {"ok": True, "lines": read_boxes(a.image, [l_["box"] for l_ in json.load(f)], a.models)}
        elif a.cmd == "alien":     # 시험용: 결과 그림에서 원본과 픽셀이 다른 곳의 글자(외계어)
            import numpy as np
            from PIL import Image
            O_ = np.asarray(Image.open(a.orig).convert("RGB"))
            R_ = np.asarray(Image.open(a.image).convert("RGB").resize((O_.shape[1], O_.shape[0])))
            found = detect_all(R_, a.models)       # 신뢰도 0.1 이상·한 글자도
            def is_alien(f_):
                return same_frac(O_, R_, f_["box"]) < 0.9 and not same_structure(O_, R_, f_["box"])
            r = {"ok": True, "found": [dict(f_, same=round(same_frac(O_, R_, f_["box"]), 3)) for f_ in found],
                 "alien": [f_["text"] for f_ in found if is_alien(f_)],
                 "marks": len(stroke_marks(O_, R_, np.zeros(O_.shape[:2], bool)))}
        elif a.cmd == "mask":
            with open(a.lines, "r", encoding="utf-8") as f:
                r = make_mask(a.image, json.load(f), a.out)
        else:
            with open(a.lines, "r", encoding="utf-8") as f:
                lines = json.load(f)
            rep = []
            if a.replace:
                with open(a.replace, "r", encoding="utf-8") as f:
                    rep = json.load(f)
            r = finish(a.orig, a.edited, lines, a.out, rep, a.browser, a.models)
    except Exception as e:  # noqa
        r = {"ok": False, "why": "error", "error": type(e).__name__ + ": " + str(e)[:300]}
    r["sec"] = round(time.time() - t0, 2)
    out(r)


if __name__ == "__main__":
    main()
