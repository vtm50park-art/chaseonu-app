# -*- coding: utf-8 -*-
"""LoRA 여러 장 — 갈래 나누기 · 모델/글 세기 따로 · 켜는 말 · 계열 맞음 · 서로 겹침 · 즐겨찾기에 담을 꼴."""
from __future__ import annotations

import os
import re

import conf
import heads

KINDS = {"skin": "피부 질감", "cloth": "의상", "style": "촬영 스타일", "light": "조명", "pose": "포즈", "person": "인물 일관성", "motion": "영상 움직임", "detail": "디테일", "fast": "빠르게", "etc": "그 밖"}
_RX = (("fast", r"lightning|turbo|hyper|(?<![a-z])lcm|dmd|lightx2v|(?<!\d)[48][\W_]*steps?"), ("skin", r"skin|pore|피부|freckle|blemish"), ("light", r"light(?!ning)|조명|rim|backlit|golden[\W_]*hour|low[\W_]*key"), ("pose", r"pose|포즈|gesture|walking|runway"),
       ("motion", r"motion|camera|dolly|orbit|pan(?![a-z])|zoom|움직임"), ("cloth", r"dress|outfit|cloth|fashion|suit|hanbok|의상|fabric|jacket|lingerie|swim"), ("detail", r"detail|sharp|texture|hand|eye|hair|add[\W_]*more"),
       ("person", r"face|person|character|consist|인물|identity|girl|woman|man(?![a-z])|model"), ("style", r"film|photo|style|analog|cinema|kodak|fuji|iphone|snap|polaroid|real|editorial|스타일"))
_BLOCK = re.compile(r"(input_blocks|output_blocks|middle_block|down_blocks|up_blocks|mid_block|double_blocks|single_blocks|single_transformer_blocks|transformer_blocks|joint_blocks|layers|blocks)[._]\d+(?:[._]\d+)?")


def kind(x) -> str:
    t = f"{x.get('name') or ''} {x.get('trigger') or ''} {x.get('note') or ''}"
    if x.get("base") in heads.VIDEO and not re.search("(?i)" + _RX[0][1], t):
        return "motion"
    return next((k for k, rx in _RX if re.search("(?i)" + rx, t)), "etc")


_memo: dict = {}


def inside(path) -> dict:
    """파일 속: 글 해석 몫이 있나(clip), 어느 토막을 건드리나(blocks), 얼마나 큰가(rank)."""
    try:
        s = os.stat(path)
    except OSError:
        return {"clip": None, "blocks": frozenset(), "rank": 0}
    key = (path, s.st_mtime_ns, s.st_size)
    if key not in _memo:
        h = conf.old("lora_info").read_header(path) or {}
        ks = [k for k in h if k != "__metadata__"]
        blocks = frozenset(m.group(0).replace("_", ".") for k in ks for m in [_BLOCK.search(k)] if m)
        rank = max((min(v.get("shape") or [0]) for k, v in h.items() if k != "__metadata__" and re.search(r"lora_?(down|A)", k) and len(v.get("shape") or []) >= 2), default=0)
        _memo[key] = {"clip": any(re.search(r"lora_te|text_encoder|(^|\.)te\d?[._]|conditioner|cond_stage", k) for k in ks) if ks else None, "blocks": blocks, "rank": rank}
    return _memo[key]


def words(x) -> list:
    """켜는 말."""
    return [w.strip() for w in str(x.get("trigger") or "").split(",") if w.strip()][:5]


def view(x, family, two) -> dict:
    """화면에 보일 한 줄. two = 이 모델 계열이 글 세기를 따로 받나."""
    i = inside(x.get("path") or "")
    k = kind(x)
    return {"id": x["id"], "name": x["name"], "kind": k, "kind_label": KINDS[k], "base": x.get("base") or "", "fits": heads.fits(x.get("base") or "", family) if family else None, "clip": bool(two and i["clip"] is not False), "words": words(x), "thumb": x.get("thumb") or "", "group": KINDS[k], "two": bool(two and i["clip"] is not False), "model": 0.8}


def clash(rows) -> list:
    """겹쳐서 망가지기 쉬운 짝을 알려 준다. rows = [{name, model, kind, path}] → 글 목록."""
    out, live = [], [r for r in rows if abs(float(r.get("model") or 0)) > 0.01]
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            if a["kind"] == b["kind"] and a["kind"] in ("person", "style", "light", "fast"):
                out.append(f"「{a['name']}」 와 「{b['name']}」 는 둘 다 {KINDS[a['kind']]}이라 서로 당깁니다. 하나를 0.4 아래로 낮추면 됩니다")
                continue
            x, y = inside(a.get("path") or "")["blocks"], inside(b.get("path") or "")["blocks"]
            same = len(x & y) / max(1, min(len(x), len(y)))
            if x and y and same > 0.8 and abs(a["model"]) + abs(b["model"]) > 1.5:
                out.append(f"「{a['name']}」 와 「{b['name']}」 는 같은 자리를 {round(same * 100)}% 함께 건드립니다. 세기를 합쳐 1.4 안팎으로 낮추면 안정됩니다")
    total = sum(abs(float(r["model"])) for r in live if r["kind"] != "fast")
    if len(live) > 2 and total > 2.4:
        out.append(f"세기를 모두 더하면 {total:.1f} 입니다. 2 안팎으로 낮추면 얼굴과 피부가 덜 뭉갭니다")
    return out
