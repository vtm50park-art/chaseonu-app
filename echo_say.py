# -*- coding: utf-8 -*-
"""48판 — 새 말씀에 앞 답을 처음부터 끝까지 또 하는 것 막기.

- 새 답이 바로 앞 답(셋까지)과 똑같이 가는 동안만 화면에 내보내지 않고 쥐고 있는다. 한 글자라도 달라지면 바로 내보내고 손대지 않는다.
- 끝까지 글자 그대로 똑같으면(앞뒤 빈칸만 뗌) 딱 한 번만 다시 받는다. 다시 받은 답이 비었거나 또 똑같으면 처음 답을 그대로 내보낸다.
- 다시 말해 달라 하셨거나 같은 말씀을 또 하신 때, 짧은 답은 건드리지 않는다. 답을 자르거나 고치는 일은 없다.
- 띄어쓰기·부호·들여쓰기가 하나라도 다르면 고친 답일 수 있어 그대로 내보낸다. 그래서 버려지는 글은 언제나 위 화면에 있는 글과 똑같다.
못 고친 것(다음 판): 일부만 되풀이 · 앞에 인사만 붙인 되풀이 · 줄·부호만 바꾼 되풀이 · 말끝을 바꾼 되풀이 · 한 줄만 바꾼 목록. 기록(app.log)에는 숫자만 — 대화 글은 적지 않는다.
"""
from __future__ import annotations

import re

SHORT = 20                  # 이보다 짧은 답(빈칸·부호 빼고)은 보지 않는다
NOTE = ("[앱 안내 — 본부장님 말씀 아님] 방금 쓴 답은 바로 앞에서 드린 답과 똑같아 내보내지 않았습니다. 바로 위 본부장님의 이번 말씀을 다시 읽고, 이번 말씀에만 답하세요. "
        "앞 답을 다시 달라고 하신 말씀이면 그 내용을 빠짐없이 다시 쓰세요. 이 안내 이야기는 답에 쓰지 마세요.")

_MARK = re.compile(r"\s+|[.,!?~…\"'“”‘’]+(?!\d)")
_SCOLD = re.compile(r"말고|했잖아|들었고|(?:왜|자꾸|계속|또)[^.?!\n]{0,14}(?:반복|되풀이|(?:같은|했던|하던)\s*(?:말|답|얘기|소리))|(?:반복|되풀이)(?:하지|하네|하는데|한다|하잖|돼|되네)")
_AGAIN = re.compile(r"다시|그대로|한\s*번\s*더|또\s*(?:말|알려|보여|적어|써)|반복|되풀이|복사|방금|아까|앞에서|위에서|뭐라고|처음부터|정리|요약|못\s*(?:들|봤|봐)|안\s*(?:들|보)|놓쳤|읽어\s*(?:줘|봐|주)|응\s*\?")
_TALK = re.compile(r"^(?:다시|그대로|한번|한|번|더|또|말해|말한|말하|말씀|알려|보여|적어|써|읽어|반복|되풀이|복사|방금|아까|앞에서|위에서|뭐라|했지|했어|처음부터|정리|요약|못|안|들었|들려|들리|봤|놓쳤|네|예|좀|지금|이제|까지|내용|그거|그것|이거|이것|거|것|위|줘|줄래|주세요|주라|해|부탁|본부장|차선우|대화|답|소리|내서|작아|간단|짧게|한줄|줄로|어때|어떠|어떤|어떻|뭐)")
_WORD = re.compile(r"[0-9A-Za-z가-힣]+")


def norm(t) -> str:
    """말씀을 견주거나 길이를 잴 때만: 빈칸과 문장 부호를 뺀 글."""
    return _MARK.sub("", str(t or ""))


def topics(t) -> set:
    return {w[:2] for w in _WORD.findall(str(t or "")) if len(w) >= 2 and not _TALK.match(w)}


def wants_again(ask: str, before: str = "", prev: str = "") -> bool:
    """앞 답을 또 드리는 것이 맞는 말씀인가: 같은 말씀을 또 하심 · 「다시 말해 줘·못 들었어」 처럼 새 이야기가 없는 말씀. 「방금 밥 먹었는데 커피는」 은 아니다."""
    a = _MARK.sub("", str(ask or ""))
    if a and a == norm(before) or topics(ask) and topics(ask) == topics(before):
        return True
    if _SCOLD.search(ask or ""):
        return False
    return bool(_AGAIN.search(ask or "") or a in ("응?", "뭐", "뭐?")) and all(w in f"{before} {prev}" for w in topics(ask))


class Echo:
    """한 말씀 동안 쓰는 견주기. prev = 바로 앞 답부터 셋까지 — 두뇌가 한 답에 꽂히면 한 번 고친 다음 말씀에서 두 개 앞의 답을 또 한다."""

    def __init__(self, prev=(), ask: str = "", before: str = ""):
        prev = [str(p) for p in prev][:3]
        self.off = wants_again(ask, before, " ".join(prev))
        self.prev = [] if self.off else [p.strip() for p in prev if len(norm(p)) >= SHORT]
        self.done = False           # 이 말씀에서 이미 한 번 다시 받았다
        self.start()

    def start(self):
        """두뇌에 한 번 물을 때마다."""
        self.go, self.hit = not self.prev or self.done, False

    def wait(self, text: str) -> bool:
        """지금까지의 글이 앞 답 하나와 똑같이 가고 있나(아직 쥐고 있어야 하나)."""
        if not self.go:
            n = text.strip()
            self.go = not any(p.startswith(n) for p in self.prev)
        return not self.go

    def same(self, text: str) -> bool:
        """처음부터 끝까지 글자 그대로 똑같은가."""
        return text.strip() in self.prev
