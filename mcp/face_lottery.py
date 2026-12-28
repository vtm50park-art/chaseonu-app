# -*- coding: utf-8 -*-
"""8판 얼굴 뽑기 표(덧붙임 2) — 같은 「예쁜 여자」 한 마디에도 매번 다른 얼굴.

칸: 나이대 · 얼굴형 · 눈매 · 쌍꺼풀 · 코 · 입술 · 피부 톤 · 헤어. 칸마다 무작위로 하나씩 골라 영어 문장으로 그림 설명에 넣는다.
- 「아이돌급·큰 눈·작은 얼굴·완벽한 피부」 같은 흔한 말은 쓰지 않는다.
- 피부는 comfy_image 의 피부 6항목(VTM 연기·실사감 공법 2절) 그대로 — 이 표는 피부 「톤」만 고른다.
- 사용자 말에 이미 적힌 칸(예: 20대·단발·남자)은 표에서 고르지 않는다.
- 여러 장을 한 번에 뽑으면 장마다 조합이 겹치지 않게(모든 쌍이 3칸 이상 다르게) 고르고 시드도 겹치지 않게 한다.
"""
from __future__ import annotations

import re
import secrets

AGE = ("in her early twenties", "in her mid twenties", "in her late twenties", "in her early thirties",
       "in her mid thirties", "in her late thirties", "in her early forties")
AGE_M = tuple(a.replace("her", "his") for a in AGE)
FACE = ("an oval face", "a slightly long face", "a soft round face", "a heart-shaped face", "a square jawline softened at the chin",
        "high cheekbones and a tapered chin", "a wide forehead and a short chin", "a diamond-shaped face")
EYES = ("calm downturned eyes", "slightly upturned cat-like eyes", "long narrow eyes", "round gentle eyes",
        "almond eyes set a little wide apart", "deep-set eyes with a steady gaze", "narrow eyes with a quiet look")
LID = ("no double eyelid (monolid)", "inner double eyelids", "faint outer double eyelids", "thin parallel double eyelids",
       "hooded eyelids", "uneven eyelids, one side slightly deeper")
NOSE = ("a straight narrow nose bridge", "a low soft nose bridge with a rounded tip", "a slightly upturned nose tip",
        "a small bump on the nose bridge", "a wide soft nose", "a long straight nose with a defined tip")
LIPS = ("thin lips with a clear cupid's bow", "full lower lip and thinner upper lip", "wide lips with soft corners",
        "small lips with slightly downturned corners", "evenly full lips", "lips with a natural uneven tone")
# 8판 r1: 한국인 범위 안의 피부 톤만(olive·주근깨 태닝 등 외국인 쪽으로 끄는 값 뺌)
TONE = ("fair skin with a cool pink undertone", "light skin with a warm yellow undertone", "neutral light beige skin",
        "warm medium beige skin", "healthy light tan skin", "pale skin with a faint rosy flush")
HAIR_F = ("straight black hair at shoulder length", "a chin-length bob with blunt ends", "long dark brown hair with loose waves",
          "a low ponytail with loose strands around the face", "short layered hair tucked behind the ears",
          "long straight hair with curtain bangs", "a messy bun with flyaway strands", "soft dark brown hair with loose waves")
HAIR_M = ("short black hair with a natural side part", "a buzz cut", "slightly long hair swept back", "wavy medium-length hair",
          "short textured crop with a fringe", "neat undercut with dark brown top")
FIELDS = ("age", "face", "eyes", "lids", "nose", "lips", "tone", "hair")

# 흔한 말 — 표에 없고, 사용자 말에 있어도 그림 설명에서 지운다
BANNED_RX = re.compile(r"(?i)(,\s*)?(아이돌\s*급|아이돌\s*같은|큰\s*눈|작은\s*얼굴|완벽한\s*피부|도자기\s*피부|"
                       r"idol[- ]?(?:like|level|style|grade)|k-?pop idol face|(?:big|large) (?:doe |round |bright |expressive |beautiful )?eyes|huge eyes|small face|tiny face|"
                       r"perfect(?:ly)?\s+(?:smooth\s+)?skin|flawless(?:\s+skin)?|porcelain\s+skin)")
BANNED_WORDS = ("아이돌급", "큰 눈", "작은 얼굴", "완벽한 피부", "idol-like", "big eyes", "small face", "perfect skin", "flawless")

MALE_RX = re.compile(r"(?i)\b(man|men|boy|boys|male|husband|father|groom|guy|gentleman)\b|남자|남성|소년|아빠|아버지|신랑|할아버지")
AGE_RX = re.compile(r"(?i)\b(\d{1,2}\s*(?:s|years? old|-year-old))\b|\b(teen|teenager|young|old|elderly|middle-aged|child|kid|baby)\b|"
                    r"\d{1,2}\s*대|\d{1,2}\s*살|할머니|할아버지|(?<![가-힣])(?:아이|아기)(?:[가를이는의와도]|들)?(?![가-힣])|노인|중년|소녀|소년|청년")
HAIR_RX = re.compile(r"(?i)\b(hair|bob|ponytail|bun|bangs|buzz|braid|bald)\b|머리|단발|장발|포니테일|앞머리|삭발|묶음")
TONE_RX = re.compile(r"(?i)\b(fair|pale|tan|tanned|olive|dark skin|freckle)\w*|피부\s*톤|까무잡잡|하얀\s*피부|태닝")


def strip_banned(prompt: str) -> str:
    out = BANNED_RX.sub("", prompt or "")
    out = re.sub(r"\s*,\s*(,\s*)+", ", ", out)
    return re.sub(r"\s{2,}", " ", out).strip(" ,.")


def is_male(prompt: str) -> bool:
    return bool(MALE_RX.search(prompt or ""))


def draw(prompt: str, n: int = 1) -> list:
    """얼굴 조합 n 개(dict: 칸 → 문구). 사용자 말에 이미 있는 칸은 None. 모든 쌍이 3칸 이상 다르게."""
    male = bool(MALE_RX.search(prompt or ""))
    skip = {"age": bool(AGE_RX.search(prompt or "")), "hair": bool(HAIR_RX.search(prompt or "")),
            "tone": bool(TONE_RX.search(prompt or ""))}
    pools = {"age": AGE_M if male else AGE, "face": FACE, "eyes": EYES, "lids": LID, "nose": NOSE, "lips": LIPS,
             "tone": TONE, "hair": HAIR_M if male else HAIR_F}
    picks = []
    for _ in range(max(1, n)):
        for _try in range(200):
            c = {f: (None if skip.get(f) else pools[f][secrets.randbelow(len(pools[f]))]) for f in FIELDS}
            if all(sum(1 for f in FIELDS if c[f] != p[f]) >= 3 for p in picks):
                break
        picks.append(c)
    return picks


def sentence(c: dict, male: bool = False, short: bool = False) -> str:
    """조합 → 그림 설명에 넣을 영어 한 문장(흔한 말 없음). 8판 r1: 언제나 한국인(LoRA 가 없어도)."""
    who = "Korean man" if male else "Korean woman"
    feats = [c[f] for f in (("face", "eyes", "nose") if short else ("face", "eyes", "lids", "nose", "lips")) if c.get(f)]      # short = 얼굴 클로즈업이 아닌 그림: 얼굴 글이 길면 얼굴로 당겨진다
    s = f"A specific, individual face of a {who}" + (" " + c["age"] if c.get("age") else "")
    s += ": " + ", ".join(feats)
    if c.get("tone"):
        s += ", " + c["tone"] + (" from the face to the neck" if short else "")
    if c.get("hair"):
        s += ", " + c["hair"]
    return s + (". Not a generic or averaged face." if short else ". East Asian Korean features. Not a generic or averaged face.")


def unique_seeds(n: int) -> list:
    seen = set()
    while len(seen) < n:
        seen.add(secrets.randbelow(2 ** 31))
    return list(seen)
