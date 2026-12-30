# -*- coding: utf-8 -*-
"""사람마다 다른 얼굴 — 그림 모델은 「예쁜 여자」 처럼 넓게 말하면 늘 평균 얼굴을 그린다. 그래서 새 사람을 그릴 때마다 이목구비를 하나씩 정해 붙인다.

얼굴을 직접 말씀하셨거나, 참고 얼굴 · 얼굴 LoRA 를 쓰거나, 여럿이 나오거나, 그림체로 그릴 때는 손대지 않는다. 「같은 사람으로」 는 그 대화의 앞 얼굴을 다시 쓴다.
"""
from __future__ import annotations

import random
import re

PARTS = (
    ("a long oval face", "a softly rounded face", "a heart-shaped face with a narrow chin", "a square jawline with defined corners", "a diamond-shaped face with wide cheekbones", "a short face with full cheeks", "a slim face with a clean, straight jaw"),
    ("single-lidded almond eyes", "large round eyes with double lids", "long narrow eyes with inner double lids", "slightly downturned gentle eyes", "upturned cat-like eyes", "deep-set eyes with heavy lids", "wide-set clear eyes", "hooded eyes with a calm gaze"),
    ("straight thick brows", "softly arched thin brows", "natural bushy brows", "flat low-set brows"),
    ("a high straight nose bridge", "a small rounded nose", "a slightly aquiline nose", "a short nose with a soft tip", "a broad natural nose"),
    ("full lips with a clear cupid's bow", "thin wide lips", "a small mouth with a plump lower lip", "lips with naturally upturned corners", "a wide mouth with even lips"),
    ("light freckles across the nose", "a small mole under one eye", "a small mole near the lips", "a faint dimple on one cheek", "slightly asymmetrical features", "visible smile lines", "a small scar in one eyebrow", "prominent collarbones and a long neck", "slightly protruding ears", "warm tan skin", "cool fair skin"),
)
SAME = re.compile(r"같은\s*(?:사람|얼굴|인물|여자|남자|모델|분|애)|(?:얼굴|사람|인물)(?:은|는|을|를)?\s*(?:그대로|똑같|유지|바꾸지)|아까\s*(?:그|걔|사람|여자|남자|얼굴)|(?:그|이|방금)\s*(?:사람|여자|남자|얼굴|인물)|다시\s*(?:그려|뽑아|만들어)|(?i:same (?:person|face|woman|man))")
FRESH = re.compile(r"(?:다른|새로운|새)\s*(?:사람|얼굴|인물|여자|남자|모델)|얼굴(?:을|만|도)?\s*(?:바꿔|다르게|다양)")
TOLD = re.compile(r"(?i)\b(?:(?:oval|round|heart|square|diamond|angular|slim|long)[- ]?(?:shaped)?\s+face|jaw(?:line)?|cheekbones?|(?:mono|single|double)[- ]?(?:lid|eyelid)\w*|(?:almond|round|narrow|upturned|downturned|hooded|deep-set|cat)[- ]?(?:like |shaped )?eyes?|freckles?|dimples?|mole|(?:straight|aquiline|small|high) nose)\b|얼굴형|쌍꺼풀|무쌍|광대|턱선|눈매|콧대|주근깨|보조개|점\s*있는|동그란\s*눈|고양이\s*상|강아지\s*상|여우\s*상")
MANY = re.compile(r"(?i)\b(?:two|three|four|five|several|many|group|couple|crowd|friends|family|people|women|men|girls|boys)\b|둘이|셋이|커플|여럿|친구들|사람들|단체|[두세네]\s*(?:명|사람)|[2-9]\s*(?:명|인)")
HIDDEN = re.compile(r"(?i)\b(?:from behind|back view|faceless|silhouette|no face)\b|뒷모습|얼굴\s*(?:없이|안\s*보이|빼고)|실루엣")


class Faces:
    def __init__(self, rnd=None):
        self.rnd, self.last, self.used = rnd or random.Random(), {}, []

    def words(self, cid, prompt, said="") -> str:
        """이 사람에게 붙일 이목구비. 붙일 자리가 아니면 빈 글."""
        both = f"{said} {prompt}"
        if TOLD.search(both) or HIDDEN.search(both) or MANY.search(both):
            return ""
        if cid in self.last and SAME.search(said) and not FRESH.search(said):
            return self.last[cid]
        got = []
        for i, part in enumerate(PARTS):      # 바로 앞 세 사람에게 쓴 것은 피한다
            near = {u[i] for u in self.used[-3:]}
            got.append(self.rnd.choice([x for x in part if x not in near]))
        self.used = (self.used + [got])[-3:]
        self.last[cid] = "a distinct individual, not a generic model face: " + ", ".join(got)
        return self.last[cid]
