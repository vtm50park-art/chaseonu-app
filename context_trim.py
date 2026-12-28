# -*- coding: utf-8 -*-
"""13판 앞 대화를 두뇌에 넣을 때만 줄이기(덧붙임 ④⑤⑥) — 저장된 기록·화면은 한 글자도 바꾸지 않는다.

- 차선우가 한 말에서: 바로 이어진 같은 문장(묶음)은 한 번으로, 「카드 승인이 필요합니다 · ✅ 눌러 주시면…」 같은 안내 문장은 뺀다.
- 48판: 바로 다음 답이 처음부터 끝까지 같은 말이면(20자 넘는 답) 뒤엣것 하나만 넣는다 — 두 번째부터.
- 56판: 사이에 다른 답이 끼었거나 인사·말끝만 다른 같은 답은 맨 뒤 하나만 온전히, 앞엣것은 첫 문장만 — 같은 글이 이력에 여러 번 있으면 두뇌가 그것을 또 베낀다.
- 50판: 되풀이로 잡힌 답은 「앞에서 ○○를 제안함」 한 줄로(표·코드·목록은 남긴다).
- 같은 말이 답 여러 개에 걸쳐 이어지면(바로 앞 답들과 똑같음, 3번부터) 맨 끝 하나만 남긴다.
- 이미 만들어진 요약·기억에 되풀이 줄이 들어 있어도 읽을 때 줄인다 — 새 판을 처음 켠 때부터 듣는다.
- 사용자 말씀은 손대지 않는다. 손 작업 결과(앱이 옮긴 실제 출력)도 그대로.
"""
from __future__ import annotations

import re

import echo_say
import near_say
import part_say
import say_guard

RESULT = "[손 작업 결과"
MIN = 12
# 카드·승인 안내(그때만 뜻이 있는 말). 카드가 끝난 뒤에도 남아 있으면 두뇌가 같은 말을 되풀이한다
GUIDE = re.compile(r"카드\s*(의\s*)?승인(이|을)?\s*(필요|기다)|승인(이)?\s*(필요합니다|필요해요|기다리)|승인을\s*(해\s*주|눌러)|(✅|체크|「?실행」?|승인\s*(버튼|단추)?)\s*(를|을)?\s*(한\s*번\s*)?(눌러|누르)|"
                   r"(위|아래|앞|화면)에?\s*(뜬|있는|띄운)?\s*카드를?\s*(봐|눌러|확인해)|카드를\s*(눌러|봐)\s*주|받기\s*카드(를|는)\s*(띄웠|이미)")
_CUT = re.compile(r"(?<=[.!?…])[」\"')*]*\s+|\n+")


def drop_guides(t: str) -> str:
    if not GUIDE.search(t) or "```" in t:
        return t
    out, i = [], 0
    for m in list(_CUT.finditer(t)) + [None]:
        seg = t[i:m.end()] if m else t[i:]
        i = m.end() if m else i
        if seg and not GUIDE.search(seg):
            out.append(seg)
    return "".join(out).rstrip()


def said(t) -> str:
    """차선우가 한 말 하나를 두뇌에 넣을 꼴로."""
    t = str(t or "")
    return t if t.startswith(RESULT) else say_guard.squeeze(drop_guides(t))


def notes(t) -> str:
    """요약·기억: 같은 줄은 한 번만, 안내 줄은 뺀다."""
    out, seen = [], set()
    for ln in str(t or "").split("\n"):
        k = re.sub(r"\s+", " ", re.sub(r"^\s*[-*•·]\s*", "", ln)).strip()
        if len(k) >= MIN and (k in seen or GUIDE.search(k)):
            continue
        seen.add(k)
        out.append(say_guard.squeeze(ln))
    return "\n".join(out)


def rows(rs) -> list:
    """대화 줄들 → 두뇌에 넣을 줄들(dict). 차선우의 똑같은 답이 3번 넘게 이어지면 맨 끝 하나만, 안내뿐인 답은 뺀다(사진·영상이 붙은 줄은 둔다)."""
    out, runs = [], []           # runs: 이어지는 같은 답이 out 의 어디에 있나
    key = None
    rs = [dict(r) for r in rs]
    one = part_say.folded(rs)    # 50판: 되풀이로 잡힌 답은 한 줄로
    for i_, r in enumerate(rs):
        d = dict(r, content=part_say.one_line(r["content"])) if i_ in one else r
        if d.get("role") == "assistant":
            raw = d.get("content") or ""
            d["content"] = said(raw)
            if raw.strip() and not d["content"].strip() and not d.get("images"):
                continue
            k = re.sub(r"\s+", " ", d["content"]).strip()
            if len(k) >= MIN and k == key and not d.get("images"):
                runs.append(len(out))
            else:
                _fold(out, runs)
                key, runs = k, [len(out)]
        out.append(d)
    _fold(out, runs)
    out, later = [d for d in out if d is not None], ""
    for i in range(len(out) - 1, -1, -1):      # 48판: 뒤에서부터, 똑같은 앞 답은 뺀다
        d = out[i]
        if d.get("role") == "assistant" and d["content"].strip() and not str(d["content"]).startswith(RESULT):
            k = str(d["content"]).strip()
            if k == later and len(echo_say.norm(k)) >= echo_say.SHORT and not d.get("images"):
                out[i] = None
            later = k
    out, seen = [d for d in out if d is not None], set()
    for i in range(len(out) - 1, -1, -1):      # 56판: 떨어져 있거나 인사·말끝만 다른 같은 답
        d = out[i]
        if d.get("role") == "assistant" and not d.get("images") and not str(d["content"]).startswith(RESULT):
            k = near_say.key(d["content"])
            if k and k in seen:
                out[i] = dict(d, content=near_say.first(d["content"]))
            seen.add(k)
    return out


def _fold(out: list, runs: list):
    if len(runs) > 2:
        for i in runs[:-1]:
            out[i] = None
