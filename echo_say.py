# -*- coding: utf-8 -*-
"""48판 — 새 말씀에 앞 답을 처음부터 끝까지 또 하는 것 막기.

- 새 답이 바로 앞 답(셋까지)과 똑같이 가는 동안만 화면에 내보내지 않고 쥐고 있는다. 한 글자라도 달라지면 바로 내보내고 손대지 않는다.
- 끝까지 글자 그대로 똑같으면(앞뒤 빈칸만 뗌) 딱 한 번만 다시 받는다. 다시 받은 답이 비었거나 또 똑같으면 처음 답을 그대로 내보낸다.
- 다시 말해 달라 하셨거나 같은 말씀을 또 하신 때, 짧은 답은 건드리지 않는다. 답을 자르거나 고치는 일은 없다.
- 띄어쓰기·부호·들여쓰기가 하나라도 다르면 여기서는 그대로 둔다(56판 near_say 가 이어서 본다). 그래서 버려지는 글은 언제나 위 화면에 있는 글과 똑같다.
일부만 되풀이는 part_say(50판), 인사·줄·부호·말끝·한 줄만 바꾼 되풀이는 near_say(56판). 기록(app.log)에는 숫자만 — 대화 글은 적지 않는다.
"""
from __future__ import annotations

import re

SHORT = 20                  # 이보다 짧은 답(빈칸·부호 빼고)은 보지 않는다
NOTE = ("[앱 안내 — 본부장님 말씀 아님] 방금 쓴 답은 바로 앞에서 드린 답과 똑같아 내보내지 않았습니다. 바로 위 본부장님의 이번 말씀을 다시 읽고, 이번 말씀에만 답하세요. "
        "앞 답을 다시 달라고 하신 말씀이면 그 내용을 빠짐없이 다시 쓰세요. 이 안내 이야기는 답에 쓰지 마세요.")

_MARK = re.compile(r"\s+|[.,!?~…\"'“”‘’]+(?!\d)")
_SCOLD = re.compile(r"말고|했잖아|들었고|(?:왜|자꾸|계속|또)[^.?!\n]{0,14}(?:반복|되풀이|(?:같은|했던|하던)\s*(?:말|답|얘기|소리))|(?:반복|되풀이)(?:하지|하네|하는데|한다|하잖|돼|되네)")
_AGAIN = re.compile(r"다시|그대로|한\s*번(?:만)?\s*더|또\s*(?:말|알려|보여|적어|써)|반복|되풀이|복사|방금|아까|앞에서|위에서|뭐라고|처음부터|정리|요약|못\s*(?:들|봤|봐)|안\s*(?:들|보)|놓쳤|읽어\s*(?:줘|봐|주)|응\s*\?")
_MISSED = re.compile(r"(?:화면|창|답|글자|글씨|소리)[^.?!\n]{0,14}(?:못\s*(?:봤|들었|읽었)|안\s*(?:보여|보였|들려|들렸)|놓쳤)|(?:느라|다가|바람에|중이라|중이어서|러워서|끄러워|려서)[^.?!\n]{0,8}(?:못\s*(?:들|봤|읽)|놓쳤)")      # 56판: 「화면이 넘어가서 못 봤어」
_RECALL = re.compile(r"(?:랬|했|그랬|(?:다고|라고|자고)\s*(?:했|그랬|말했))(?:지|더라|었지|나)\s*[?~.!]*$")      # 「언제 하랬지 · 뭐라 그랬지 · 나간다고 했지」
_FILL = re.compile(r"^(?:정말|진짜|있어|있나|있지|있니|없어|없나|없지|없니|혹시|언제|어디|나간|하랬|그랬|랬지)")
_STATE = re.compile(r"(?:지금은|아직도?|이제는?|(?:됐|끝났|왔|갔|했|됐나|받았|보냈|나왔)(?:어|나|니|지|냐|습니까)?)\s*\?*\s*$")
_TALK = re.compile(r"^(?:얘기|이야기|띄워|들려|번만|다시|그대로|한번|한|번|더|또|말해|말한|말하|말씀|알려|보여|적어|써|읽어|반복|되풀이|복사|방금|아까|앞에서|위에서|뭐라|했지|했어|했더|처음부터|정리|요약|못|안|들었|들려|들리|봤|놓쳤|네|예|좀|지금|이제|까지|내용|그거|그것|이거|이것|거|것|위|줘|줄래|주세요|주라|해|부탁|본부장|차선우|대화|답|소리|내서|작아|간단|짧게|한줄|줄로|어때|어떠|어떤|어떻|뭐)")
_WORD = re.compile(r"[0-9A-Za-z가-힣]+")


def norm(t) -> str:
    """말씀을 견주거나 길이를 잴 때만: 빈칸과 문장 부호를 뺀 글."""
    return _MARK.sub("", str(t or ""))


def topics(t) -> set:
    return {w[:2] for w in _WORD.findall(str(t or "")) if len(w) >= 2 and not _TALK.match(w)}


def core(t) -> set:
    """물음의 알맹이: 「정말 · 있어 · 없어 · 언제」 처럼 어느 물음에나 붙는 말은 뺀다."""
    return {w for w in topics(t) if not _FILL.match(w)}


def recalls(ask: str, about: str) -> bool:
    """앞에서 드린 말을 되짚어 물으시나: 「거래처 전화 언제 하랬지 · 방금 뭐라 그랬지」. 이야깃거리가 그때 것과 하나라도 겹치거나 따로 없을 때만."""
    c = core(ask)
    return bool(_RECALL.search(ask or "")) and (not c or any(w in about for w in c))


def status(ask: str, answer: str) -> bool:
    """「지금은? · 설치는 됐어?」 에 「아직 끝나지 않았습니다」 — 물을 때마다 같은 답이 맞을 수 있다."""
    return bool(_STATE.search(ask or "") and len(str(answer)) < 80 and re.match(r"\s*(?:네|아니|아직)", str(answer)))


def tail(ask: str) -> bool:
    """바로 앞 물음에 이어 짧게 물으심(「박 이사는? · 저녁에도 없지?」) — 답이 앞과 같을 수 있다."""
    t = str(ask or "").strip()
    return len(norm(t)) <= 10 and bool(re.fullmatch(r"(?:\S+\s+){0,2}\S+(?:은|는|도)\s*\?+|(?:\S+\s+){0,2}\S+도\s+(?:없|있|됐|왔|했|그래|맞)\S*\s*\?*", t))


def wants_again(ask: str, before: str = "", prev: str = "") -> bool:
    """앞 답을 또 드리는 것이 맞는 말씀인가: 같은 말씀을 또 하심 · 「다시 말해 줘·못 들었어」 처럼 새 이야기가 없는 말씀. 「방금 밥 먹었는데 커피는」 은 아니다."""
    a = _MARK.sub("", str(ask or ""))
    if a and a == norm(before) or topics(ask) and topics(ask) == topics(before) or core(ask) and core(ask) == core(before):
        return True
    if _SCOLD.search(ask or ""):
        return False
    if _MISSED.search(ask or "") or recalls(ask, f"{before} {prev}") or re.search(r"(?:^|[\s,.])다시(?:\s*(?:한\s*번|좀))?[\s.!~]*$", ask or ""):
        return True
    m = re.search(r"못\s*봤|안\s*보", ask or "")
    if m and any(len(w) == 1 and w not in "나내또잘안못다좀걸거것뭐답말글넌난" for w in _WORD.findall(ask[:m.start()])):      # 「차 키 못 봤어?」 — 앞 답 이야기가 아니다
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
