# -*- coding: utf-8 -*-
"""13판 말 되풀이 끊기 — 답 글자 흐름에서 같은 문장(또는 같은 문장 묶음)이 바로 이어서 3번 나오면 그 자리에서 끊는다.

「정상 되풀이」 를 자르지 않는 기준(붙어서 이어진 것만 센다 — 사이에 다른 글이 있으면 처음부터 다시 셈):
  - 문장: 마침표·물음표·느낌표·말줄임으로 끝나거나 40자(빈칸 빼고) 이상이고, 되풀이되는 묶음(1~12문장)이 12자 이상 → 3번
    끝 부호가 없어도 「…다·요·죠·까」 로 맺은 한국어 문장(12자 이상)은 3번. 이모지·물결로 끝난 문장은 8자부터 3번
  - 숫자만 바뀌는 같은 문장 → 40번(표·코드·되풀이 부탁은 세지 않음)
  - 짧은 줄(가사·시·외침처럼 끝 부호 없는 줄, 12자 안 되는 묶음)·목록 줄·인용 줄, 기록·주소·JSON 줄 → 12번
  - 가사·노래·시·대본·구호를 부탁하셨거나 「2~10번 써 줘」 라고 하신 답 → 12번(「반복해」·11번 이상은 200번)
  - 표 줄(| … |) → 40번 · 코드 블록 안 → 200번
이미 나온 글은 고치지 않는다. 끊을 자리만 알려 준다.
"""
from __future__ import annotations

import re

HARD, SOFT, ROWS, CODE = 3, 12, 40, 200
MIN_CHARS, LONG_LINE, MAX_BLOCK, KEEP, NUMS = 12, 40, 12, 2500, 40
_PIC = r"\u2600-\u27bf\u2b50\u2b55\ufe0f\u200d\U0001f000-\U0001faff"
_CUT = re.compile(r"[.!?…。！？]+[」』\"'”’)*]*(?=\s|[가-힣])\s*|\n+|(?<=[가-힣])(?:[~〜～]+\s*[%s]*|\s?[%s]+)[~〜～\s]*\s" % (_PIC, _PIC))
_TAIL = re.compile(r"[가-힣]\s*[~〜～%s][~〜～\s%s]*$" % (_PIC, _PIC))
_SAID = re.compile(r"(?:다|요|죠|까|니다)[」』\"'”’)*]*$")                                       # 끝 부호 없이 맺은 한국어 문장
_DATA = re.compile(r"^\s*(?:https?://|[{}\[\]<]|\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}:\d{2}|\[?(?:INFO|WARN|ERROR|DEBUG)\b)")      # 기록·주소·JSON 줄
_LIST = re.compile(r"^\s*(?:[-*•+>]|\d{1,3}[.)]|[①-⑳])\s*\S")
_MANY = re.compile(r"(되풀이|반복)(해|하|시)|(열|스무|백|천)\s*번")
_TIMES = re.compile(r"(\d+)\s*번(?:만|씩|을|이나)?\s*(?:써|적어|말해|외쳐|불러|반복|되풀이)")                # 「1번 적어 줘」 는 차례 번호 — 되풀이 부탁이 아니다
_VERSE = re.compile(r"가사|노래|후렴|랩\b|작사|시\s*(한\s*편|를|좀)?\s*(써|지어)|구호|응원|대본|대사|챈트|스크립트|멘트|(?<![가-힣])훅(?![가-힣])|훅을|lyric|song|chorus|poem", re.I)


def asked(text: str) -> int:
    """부탁하신 말로 보아 몇 번까지 봐줄까."""
    t = str(text or "")
    n = max([int(x[:6]) for x in _TIMES.findall(t)] or [0])
    return CODE if n > 10 or _MANY.search(t) else SOFT if n > 1 or _VERSE.search(t) else HARD


class RepeatGuard:
    def __init__(self, ask: str = ""):
        self.least = asked(ask)
        self.buf, self.fence, self.units = "", False, []      # units: (견줄 글, 이 토막의 갈래별 한도)
        self.hit = False

    def _limit(self, seg: str) -> int:
        s = seg.strip()
        if self.fence:
            return CODE
        if s.startswith("|"):
            return ROWS
        if _LIST.match(s):
            return SOFT
        if "\n" in seg and _DATA.match(s):
            return SOFT
        body = re.sub(r"\s+", "", s)
        return HARD if re.search(r"[.!?…。！？][」』\"'”’)*]*$", s) or len(body) >= LONG_LINE or _TAIL.search(s) or len(body) >= MIN_CHARS and _SAID.search(s) else SOFT

    def _unit(self, seg: str, line_start: bool) -> bool:
        s = seg.strip()
        if line_start and s.startswith("```"):
            self.fence = not self.fence
            self.units.clear()
            return False
        if not s:
            return False
        lim = self._limit(seg)
        key = re.sub(r"\s+", " ", s)
        if lim == ROWS and re.fullmatch(r"[|\s:-]+", key):
            return False
        nums = re.sub(r"\d+", "#", key) if lim in (HARD, SOFT) and self.least < CODE else ""
        self.units.append((key, max(lim, self.least), nums, bool(_TAIL.search(s))))
        del self.units[:-KEEP]
        u = self.units
        for k in range(1, MAX_BLOCK + 1):                     # 맨 끝의 k 토막이 바로 앞에도 똑같이 있나
            block = u[-k:]
            if len(block) < k:
                break
            small = sum(len(re.sub(r"\s+", "", b[0])) for b in block) < (8 if all(b[3] for b in block) else MIN_CHARS)
            need = max([b[1] for b in block] + [SOFT if small else HARD])
            if len(u) < k * need:
                continue
            if all(u[-1 - i][0] == u[-1 - i - k * j][0] for j in range(1, need) for i in range(k)):
                return True
        for k in range(1, 4):                                 # 숫자만 바뀌는 되풀이
            if nums and len(u) >= k * NUMS and all(x[2] for x in u[-k:]) and len(re.findall(r"[가-힣]", "".join(x[2] for x in u[-k:]))) >= 8 and _SAID.search(re.sub(r"[.!?…]+$", "", key)) and all(u[-1 - i][2] == u[-1 - i - k * j][2] for j in range(1, NUMS) for i in range(k)):
                return True
        return False

    def feed(self, piece: str) -> bool:
        """글 조각을 넣는다. True = 여기서 끊을 것."""
        if self.hit:
            return True
        self.buf += piece or ""
        while True:
            m = _CUT.search(self.buf)
            if not m or (m.end() == len(self.buf) and "\n" not in m.group(0) and not m.group(0)[-1:].isspace()):
                break
            seg, start = self.buf[:m.end()], getattr(self, "_nl", True)
            self.buf = self.buf[m.end():]
            self._nl = "\n" in seg
            if self._unit(seg, start):
                self.hit = True
                return True
        if len(self.buf) > 4000:                              # 끝 부호도 줄바꿈도 없이 이어지는 되풀이(「네네네…」「가나다가나다…」)
            t = self.buf[-2400:]
            if not self.fence and re.search(r"(.{1,200}?)\1{11,}$", t, re.S):
                self.hit = True
                return True
            self.buf = self.buf[-2400:]
        return False


def cut(text: str, ask: str = "") -> tuple:
    """다 온 글에서: (되풀이가 시작되면 거기까지, 끊었나)."""
    g, t, i = RepeatGuard(ask), str(text or ""), 0
    while i < len(t):
        j = min(len(t), i + 24)
        if g.feed(t[i:j]):
            return t[:j].rstrip(), True
        i = j
    return (t, True) if g.feed("\n") else (t, False)


def squeeze(text: str) -> str:
    """두뇌에게 다시 보여 줄 때만: 바로 이어진 같은 문장은 한 번으로(되풀이를 보고 또 되풀이하지 않게). 화면·저장한 글은 그대로 둔다."""
    t = str(text or "")
    if "```" in t or len(t) < 2 * MIN_CHARS:
        return t
    segs, i = [], 0
    for m in _CUT.finditer(t):
        segs.append(t[i:m.end()])
        i = m.end()
    if i < len(t):
        segs.append(t[i:])
    keys, out = [re.sub(r"\s+", " ", x).strip() for x in segs], []
    i = 0
    while i < len(segs):
        k = next((k for k in range(1, MAX_BLOCK + 1) if len(out) >= k and [keys[j] for j in out[-k:]] == keys[i:i + k] and sum(len(re.sub(r"\s+", "", x)) for x in keys[i:i + k]) >= MIN_CHARS), 0)
        if k:
            i += k
        else:
            out.append(i)
            i += 1
    return "".join(segs[j] for j in out)


class Hold:
    """바로 앞 말과 똑같은 말을 두 번 보내지 않게: 새 글이 앞 말(prev 가운데 하나)의 앞부분과 같은 동안 쥐고 있다가,
    달라지면 한꺼번에 내보내고, 끝까지 같으면 버린다(화면에 한 번도 안 나감)."""

    def __init__(self, prev):
        self.prev = [p for p in (self.norm(x) for x in prev or []) if len(re.sub(r"\s+", "", p)) >= 6]
        self.free = not self.prev

    @staticmethod
    def norm(t) -> str:
        return re.sub(r"\s+", " ", str(t or "")).strip()

    def wait(self, text: str) -> bool:
        """지금까지의 글을 아직 쥐고 있어야 하나."""
        if self.free:
            return False
        n = self.norm(text)
        if any(p.startswith(n) for p in self.prev):
            return True
        self.free = True
        return False

    def same(self, text: str) -> bool:
        return not self.free and self.norm(text) in self.prev
