# -*- coding: utf-8 -*-
"""허가서 글이 표준 원문과 「똑같은지」 만 본다. 막는 낱말을 찾는 곳이 아니다(그것은 brain_find.judge).

- 원문은 licences/ 폴더에 그대로 넣어 두었다(apache.org · SPDX 목록에서 받은 것. README 31절에 출처).
- 정리하는 것은 저작권 줄 · 빈칸과 줄바꿈 · 따옴표 모양 · 대소문자 · http/https 뿐이다. 그러고도 한 낱말이라도 남거나 빠지면 같지 않다.
"""
from __future__ import annotations

import os
import re

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licences")
# 지우는 저작권 줄은 아주 좁은 꼴뿐이다: 「Copyright (c) 연도 이름」, 이름은 짧은 낱말 여섯 개까지, 마침표 뒤에 글 없음, 주소 없음.
# 이 꼴이 아니거나 아래 낱말이 하나라도 있으면 지우지 않는다 → 표준 원문에 없는 글로 남아 「모름」 이 되고 그 줄이 화면에 보인다
_SLOT = re.compile(r"copyright (\(c\) )?([\[{]yyyy[\]}] [\[{]name of copyright owner[\]}]|<year> <copyright holders>|<year> <owner>\.?)( all rights reserved\.?)?", re.I)
_COPY = re.compile(r"(?:copyright\s*(?:\(c\)|©)?|\(c\)|©)\s*(\d{4}(?:\s*[-–,]\s*(?:\d{4}|present))*,?\s+)?(?:by\s+)?(\S.*?)(?:[.,]?\s+all rights reserved)?\.?", re.I)
_NAME = re.compile(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9&'-]*,?|[A-Z]\.|&|(?:Inc|Ltd|Co|Corp|LLC)\.,?", re.I)
_BAN = re.compile(r"(?<![a-z])(us(e|es|ed|age|ers?|ing)|only|not|no|non|never|none|for|in|to|if|must|may|cannot|without|outside|except|pay|paid|fees?|contact|personal|academic|evaluation|rok|kr|eu|uk)(?![a-z])|prohibit|forbid|exclu|except|restrict|commercial|licen|research|korea|seoul|permi|allow|requir|available", re.I)


def owner_line(ln: str) -> bool:
    if _SLOT.fullmatch(ln):
        return True
    m = _COPY.fullmatch(ln)
    if not m or not (m.group(1) or re.match(r"(copyright\s*)?(\(c\)|©)", ln, re.I)):
        return False
    ws = m.group(2).split()
    return len(ws) <= 6 and all(_NAME.fullmatch(w) for w in ws) and not _BAN.search(m.group(2))


_TITLE = re.compile(r"^(the )?mit license( \(mit\))? (?=permission is hereby)", re.I)


def words(text: str) -> list:
    out = []
    for ln in str(text or "").lstrip("\ufeff").replace("\r", "").split("\n"):
        ln = re.sub(r"^\s*#{1,4}\s+", "", ln).strip()
        if not owner_line(ln) and not re.fullmatch(r"[Aa]ll [Rr]ights [Rr]eserved\.?", ln):
            out.append(ln)
    t = re.sub(r"\s+", " ", " ".join(out)).strip()
    for a, b in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"), ("http://www.apache.org", "https://www.apache.org"), ("{}", "[]")):
        t = t.replace(a, b)
    return _TITLE.sub("", t).split()


def wiped(text: str) -> list:
    """견줄 때 지운 저작권 줄 그대로(빈칸을 채우지 않은 본보기 줄은 표준 원문의 것이라 뺀다)."""
    ls = [re.sub(r"^\s*#{1,4}\s+", "", x).strip() for x in str(text or "").replace("\r", "").split("\n")]
    return [x for x in ls if owner_line(x) and not _SLOT.fullmatch(x)]


def _load() -> dict:
    out = {}
    for f in sorted(os.listdir(HERE)):
        if f.endswith(".txt"):
            with open(os.path.join(HERE, f), encoding="utf-8") as h:
                w = [x.lower() for x in words(h.read())]
            out[f[:-4]] = [w]
            if "appendix:" in w:                      # 아파치 원문의 「덧붙임: 쓰는 법」 은 허가 조건이 아니어서(원문이 끝난 뒤에 붙음) 빼고 싣는 곳이 많다
                out[f[:-4]].append(w[:w.index("appendix:")])
    return out


STANDARD = _load()


def same(text: str) -> str:
    """표준 원문과 똑같으면 그 이름, 아니면 ""."""
    w = [x.lower() for x in words(text)]
    return next((k for k, vs in STANDARD.items() if w in vs), "")


def left(text: str) -> str:
    """가장 비슷한 표준 원문에 없는 글(앞뒤로 같은 곳을 떼어 낸 나머지)."""
    raw = words(text)
    w, best = [x.lower() for x in raw], None
    for v in (v for vs in STANDARD.values() for v in vs):
        a = next((i for i, (x, y) in enumerate(zip(v, w)) if x != y), min(len(v), len(w)))
        b = next((i for i, (x, y) in enumerate(zip(reversed(v[a:]), reversed(w[a:]))) if x != y), min(len(v), len(w)) - a)
        if best is None or a + b > best[0]:
            best = (a + b, a, len(w) - b)
    return " ".join(raw[best[1]:best[2]]) if best and best[0] > 20 else " ".join(raw)
