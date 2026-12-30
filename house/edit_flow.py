# -*- coding: utf-8 -*-
"""사진 고치기 — 받아 둔 고치기 모델(Qwen-Image-Edit · Flux Kontext · Flux 2)로 「이것만 바꿔」 를 한다. 틀은 사진관의 심장(studio/graph)을 같이 쓴다.

예전 고치기 틀(SDXL · Flux 1)은 사진 전체를 다시 그리는 길이라, 고치기 모델이 하나라도 있으면 이 길이 먼저다."""
from __future__ import annotations

import re
import secrets

import conf
import flows
from studio import families, graph

# 고치기 모델이 좋아하는 크기(FluxKontextImageScale 이 맞추는 크기와 같다). 원본과 같은 자리에 겹치게 이 가운데서 고른다.
SIZES = [(672, 1568), (688, 1504), (720, 1456), (752, 1392), (800, 1328), (832, 1248), (880, 1184), (944, 1104), (1024, 1024)]
SIZES += [(h, w) for w, h in SIZES[:-1]]
ORDER = ("qwen_edit", "kontext", "latent")


def size_for(wh) -> tuple:
    w, h = wh if wh and wh[0] and wh[1] else (1, 1)
    return min(SIZES, key=lambda s: abs(s[0] / s[1] - w / h))


def find(shop, want=""):
    """(모델 줄, 계열 표의 줄). 없으면 None. 고르신 그림 모델이 고칠 줄 알면 그것이 먼저다."""
    got = []
    for x in shop.shelf(False):
        if x["kind"] != "image":
            continue
        try:
            e = shop.entry(x)
            r = families.row(e)
        except Exception:  # noqa — 못 읽는 파일은 지나간다
            continue
        way = r.get("ref") if r else ""
        if way in ORDER and (way != "latent" or e["family"].startswith("Flux 2")) and not flows.lacking(e, shop.have):
            got.append((x["key"] != want, ORDER.index(way), -x["size"], x["key"], x, r))
    got.sort(key=lambda t: t[:4])
    return got[0][4:] if got else None


def build(shop, x, r, images, prompt, wh, seed=None, quality=1, hurry=8) -> dict:
    """그림 이름(엔진에 올린 것) 1~3장과 말씀 → 엔진용 틀. 첫 장이 고칠 사진이다."""
    e, w_h = shop.entry(x), size_for(wh)
    parts = {k: flows.part_name(k, shop.have) for k in flows.parts_of(e)}
    S = {"model": {"name": e["name"], "folder": e["folder"], "whole": e["whole"]}, "row": r, "parts": parts, "loras": [], "positive": prompt, "negative": r["negative"], "width": w_h[0], "height": w_h[1],
         "steps": r["steps"][quality], "cfg": r["cfg"], "guidance": r["guidance"], "sampler": r["sampler"], "scheduler": r["scheduler"], "seed": secrets.randbelow(1 << 48) if seed is None else seed,
         "person": {"way": r["ref"], "images": list(images)[:3], "files": {}}}
    fast = conf.old("image_flow").lightning(shop.have("loras"), hurry, edit=True) if hurry and r["ref"] == "qwen_edit" and r["cfg"] > 1 else None
    if fast:      # 가속 LoRA 가 있으면 몇 걸음으로 끝난다(뺄 말은 쓰지 않는다)
        S.update(loras=[{"file": fast[0], "model": 1.0, "clip": 0}], steps=fast[1], cfg=1.0, negative="")
    g = graph.base(S)
    for n in g.values():
        if n["class_type"] == "PreviewImage":
            n.update(class_type="SaveImage", inputs={"images": n["inputs"]["images"], "filename_prefix": "house_edit"})
    return dict(g)


_KEEP = "Keep everything else in the image exactly the same: the same face, identity, pose, composition, camera angle, background, lighting and colors."


def words(prompt) -> str:
    """고칠 것만 바꾸라는 말을 붙인다. 이미 적혀 있으면 그대로."""
    p = str(prompt or "").strip()
    return p if re.search(r"(?i)\b(keep|preserve|unchanged|same)\b|그대로", p) else f"{p.rstrip('. ')}. {_KEEP}"
