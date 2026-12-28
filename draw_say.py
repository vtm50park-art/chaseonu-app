# -*- coding: utf-8 -*-
"""11판 그림 답 한 번만 — 그림이 실제로 나온 답에서, 도구를 부르기 전의 짧은 예고(「9:16 세로로 바로 띄웁니다.」)만 걷는다.

원칙: 애매하면 남긴다. 예고로 보는 것은 문장 전체가 「그림을 지금 그린다·띄운다·보낸다」 는 말로만 되어 있을 때뿐이다 —
모르는 낱말·지난 일·목록·코드·물음은 그림 말이 섞여 있어도 한 글자도 안 건드린다.
"""
from __future__ import annotations

import re

_SENT = re.compile(r".+?(?:[.!?…~]+(?=\s|$|[가-힣「\"(]|\d{1,2}\s*:)|\n|$)\s*", re.S)
_LIST = re.compile(r"(?m)^\s*(?:[-*•>|]|\d{1,2}[.)])\s|```|\|")
_YES = r"(?:네|넵|넹|예|좋습니다|좋아요|알겠습니다|알겠어요|바로요)"
_ONLY_YES = re.compile(rf"^(?:{_YES}|본부장님|[\s,.!~])*$")
_WAIT = re.compile(r"^(?:잠시만|잠깐만|조금만)\s*(?:기다려\s*(?:주세요|주십시오))?요?$")
_DRAW = r"(?:그려|그리|그릴|그립|띄워|띄우|띄울|띄웁|뽑)"
_ANY = r"(?:만들|만듭|보내|보낼|보냅|보여|작업|처리|준비|진행|생성|시작|올려|올릴|올립|표현|맞춰|맞추|맞출|돌려|돌리|돌릴|가겠|갑|갈|해|할|하겠)"
_SAY = re.compile(rf"^(?P<pre>.*?)(?P<verb>{_DRAW}|{_ANY})(?P<tail>[가-힣 ]{{0,14}}(?:겠습니다|겠어요|게요|니다|중이에요)|게요|니다)$", re.S)
_VIDEO = re.compile(r"(?:영상|비디오)(?:을|를|도|은|는|으로)?\s*(?:(?:바로|지금|곧|얼른|다시|새로|같이)\s*)*$")      # 「영상도 바로 만들겠습니다」 는 그림 예고가 아니다
_PAST = re.compile(r"[았었였렸켰했됐웠졌났왔갔봤줬냈뒀]")
_PIC = re.compile(r"\d{1,2}\s*[:：대]\s*\d{1,2}|세로|가로|정사각|쇼츠|릴스|그림|사진|이미지|실사|비율|\d*\s*장(?:을|만|씩)?$|한\s*장")
_KNOWN = re.compile(r"^(?:\d{1,2}[:：]\d{1,2}.{0,4}|\d{1,2}|세로.{0,3}|가로.{0,3}|정사각.{0,3}|쇼츠.{0,2}|릴스.{0,2}|영화|비율.{0,2}|크기.{0,2}|사이즈.{0,2}|화면.{0,2}|바로|지금|곧|얼른|빨리|금방|우선|"
                    r"한|두|세|네|넉|한장|두장|[한두세네넉]?\s?장.?|하나.?|둘.?|그림.{0,2}|사진.{0,2}|이미지.{0,2}|실사.{0,2}|버전.{0,2}|다시|새로|더|또|로라.?|LoRA.?|걸고|걸어서?|넣고|넣어서?|"
                    r"말씀하신|말씀|대로|요청하신|원하신|이번엔|이번에는|그럼|제가|잘|예쁘게|멋지게|크게|선명하게|으?로|대|해서|그려서|맞춰서?|이렇게)$", re.I)
_DONE = re.compile(r"(?:띄웠|그렸|뽑았|만들었|나왔|완성|보냈|작업했|준비했|올렸|표현했|(?:띄워|그려|뽑아|만들어|보내|올려)\s*드렸)[^.!?\n]{0,10}[.!~…]*\s*$")


def _bare(s: str) -> str:
    t = re.sub(r"[\s.!~…]+$", "", s.strip())
    t = re.sub(r"[,\s]*본부장님$", "", t)
    return re.sub(rf"^(?:(?:{_YES}|본부장님)(?:[,.!\s]+|$))+", "", t).strip()


def announces(sentence: str, request: str = "") -> bool:
    """문장 전체가 짧은 그림 예고인가. request = 사용자 부탁(거기 나온 말은 되풀이일 뿐이라 있어도 된다)."""
    if "?" in sentence:
        return False
    t = _bare(sentence)
    if not t or len(t) > 60:
        return False
    if _WAIT.match(t):
        return True
    m = _SAY.match(t)
    if not m or _PAST.search(m.group("verb") + m.group("tail")) or _VIDEO.search(m.group("pre")):
        return False
    words = [w for w in re.split(r"[\s,.()「」]+", m.group("pre")) if w]
    strange = [w for w in words if not _KNOWN.match(w)]
    if any(w[:2] not in request for w in strange):
        return False                          # 새 이야기가 섞였다 → 남긴다
    return bool(re.match(_DRAW, m.group("verb")) or _PIC.search(m.group("pre")) or not strange)


def before(text: str, request: str = "") -> str:
    """도구를 부르기 전 글 → 예고 문장만 뺀 글. 예고가 한두 문장이 아니면(또는 목록·코드면) 그대로."""
    if _LIST.search(text or ""):
        return text
    parts = _SENT.findall(text or "")
    hit = [announces(p, request) for p in parts]
    if not any(hit) or sum(1 for p, h in zip(parts, hit) if h and not _WAIT.match(_bare(p))) > 2:
        return text
    keep = "".join(p for p, h in zip(parts, hit) if not h).strip()
    return "" if _ONLY_YES.match(keep) else keep


def _side(s):
    return {x for x in ("세로", "가로", "정사각") if x in s} | set(re.findall(r"\d{1,2}:\d{1,2}", s))


def after(text: str, request: str = "") -> str:
    """그린 뒤의 글 한 덩어리에 「…띄웁니다. …띄웠습니다.」 가 같이 들었으면 뒤엣것만. 똑같은 완료 문장이 나란하면 하나만."""
    if _LIST.search(text or ""):
        return text
    parts = _SENT.findall(text or "")
    out = []
    for i, p in enumerate(parts):
        nxt = parts[i + 1] if i + 1 < len(parts) else ""
        if nxt and _DONE.search(nxt) and announces(p, request) and (not _side(p) or not _side(nxt) or _side(p) & _side(nxt)):
            continue
        if out and _DONE.search(p) and _bare(out[-1]) == _bare(p):
            continue
        out.append(p)
    return "".join(out) if len(out) != len(parts) else text
