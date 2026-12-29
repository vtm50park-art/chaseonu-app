# -*- coding: utf-8 -*-
"""지키는 줄 — 집의 규칙(kids.py)을 사진관의 모든 길에 그대로 건다. 끄는 자리는 없다.

보는 곳: 말씀 · 옮긴 글 · 뺄 말 · LoRA 이름과 켜는 말과 파일 속 표시 · 참고 그림 이름 · 프리셋 · 가져온 작업 틀 · 엔진에 넣기 직전의 그래프.
옷감 이름 때문에 정상 광고가 걸리던 것만 뜻을 바로 읽는다: kid leather(염소 가죽) · baby alpaca(알파카 털) 같은 소재 이름.
"""
from __future__ import annotations

import os
import re

import conf
import kids

SAY = kids.SAY
_CLOTH = re.compile(r"(?i)(?<![a-z])(?:kids?(?=[\s-]+(?:leather|suede|mohair|nappa)(?![a-z]))|bab(?:y|ies)(?=[\s-]+(?:alpaca|cashmere|merino|corduroy|rib(?:bed)?[\s-]knit|bangs)(?![a-z])))")


class No(Exception):
    """보호. 화면에는 한 줄만."""

    def __init__(self):
        super().__init__(SAY)


def bad(text) -> bool:
    t = _CLOTH.sub("fine", str(text or ""))
    return bool(kids.sexual_minor(t) or kids.model_text(t))


def texts(*parts):
    """글 여럿을 한 덩이로 보고, 걸리면 멈춘다."""
    if bad("\n".join(str(p) for p in parts if p)):
        raise No()


def model(name, path="", trigger=""):
    """모델·LoRA: 이름 · 켜는 말 · 파일 머리의 표시."""
    mark = conf.old("child_mark")
    if kids.model_text(name, trigger) or mark.marked(os.path.basename(str(path or name)), path if path and os.path.isfile(path) else ""):
        raise No()


def _strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _strings(v)
    elif isinstance(o, (list, tuple)):
        for v in o:
            yield from _strings(v)


def negatives(wf) -> set:
    """그래프에서 뺄 말 자리에만 이어진 글 노드의 번호."""
    def back(ref, seen):
        k = str(ref[0]) if isinstance(ref, (list, tuple)) and ref else ""
        if k in wf and k not in seen:
            seen.add(k)
            for n, v in (wf[k].get("inputs") or {}).items():
                if isinstance(v, (list, tuple)) and n not in ("model", "clip", "vae", "image", "pixels"):
                    back(v, seen)
        return seen
    pos, neg = set(), set()
    for n in wf.values():
        for k, v in (n.get("inputs") or {}).items():
            if isinstance(v, (list, tuple)):
                if k == "negative":
                    back(v, neg)
                elif k in ("positive", "conditioning") and "KSampler" in str(n.get("class_type")) + "KSampler" * (k == "positive"):
                    back(v, pos)
    return neg - pos


def graph(wf):
    """엔진에 넣기 직전의 마지막 줄: 그래프 안의 글과 파일 이름 전부. 좋은 말과 뺄 말은 따로 한 덩이씩 본다(「어린이 없이」 같은 뺄 말이 어른 화보를 막지 않게)."""
    neg = negatives(wf)
    texts(*[s for k, n in wf.items() if k not in neg for s in _strings(n.get("inputs"))])
    texts(*[s for k in neg for s in _strings(wf[k].get("inputs"))])
