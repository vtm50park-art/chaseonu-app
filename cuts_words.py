#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""17판 「여러 컷 영상」 의 말 읽기 — 시작 카드를 띄울 말씀인가 · 컷 수 · 완성본 길이 · 비율 · 멈추라는 말.

여기서는 「카드를 띄울까」 만 정한다. 실제로 만드는 문은 카드의 ✅ 하나다. 그래서 애매하면 읽지 않고 「정하지 않음」 으로 둔다.
"""
from __future__ import annotations

import re
import sys

vm = sys.modules.get("chaseonu_video_maker")      # 서버가 먼저 읽어 둔 것(앱 폴더 밖에서 켜도 찾게)
if vm is None:
    import video_maker as vm

VID = r"(?:동영상|영상|비디오|필름)"
# 그 말만으로 영상인 것 / 「영상」 이나 길이·컷이 같이 있어야 영상인 것
_FILM = r"(?:광고|뮤비|뮤직\s*비디오|티저|예고편|트레일러|단편\s*영화|웹\s*드라마|커머셜|(?<![A-Za-z])CF(?![A-Za-z]))"
_MAYBE = r"(?:홍보|드라마|스토리|이야기|브이로그|다큐)"
_ONES = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_TENS = {"열": 10, "스물": 20, "서른": 30, "마흔": 40, "쉰": 50, "예순": 60, "일흔": 70, "여든": 80, "아흔": 90}
_NUM = {**_ONES, **_TENS, "스무": 20, "백": 100, **{a + b: x + y for a, x in _TENS.items() for b, y in _ONES.items()}}      # 열두 · 스물네 · 서른 …
_N = r"(?:\d{1,3}|" + "|".join(sorted((k for k in _NUM if not re.search("하나$|둘$|셋$|넷$", k)), key=len, reverse=True)) + ")"
_CUT = r"(?:컷|장면|씬)"
_COUNT_RX = re.compile(rf"(?<![가-힣\d])({_N})\s*(?:개\s*(?:의\s*)?)?{_CUT}(?!\s*(?:번|째|만\s*더))|{_CUT}\s*(?:을|를|은)?\s*(?:딱\s*|총\s*)?({_N}|하나|둘|셋|넷)\s*(?:개|장)?(?=\s|$|로|짜리|으로|만|를|을|,|\.)")
_MANY_RX = re.compile(rf"(?:여러|몇)\s*(?:개\s*(?:의\s*)?)?{_CUT}|{_CUT}\s*(?:여러|몇)\s*개|{_CUT}(?:마다|별로|들을)|이어\s*붙")
_NOT_SPLIT_RX = re.compile(rf"(?:나누|이어\s*붙이|잇|쪼개)지\s*(?:는\s*)?(?:말|마)|{_CUT}\s*없이")
_MID = (rf"(?:{vm._HOW}|{_N}\s*(?:개\s*(?:의\s*)?)?{_CUT}(?:으로|로|짜리로?|에)?|{_CUT}\s*(?:여러\s*개|{_N}\s*개?)(?:으로|로|짜리로?)?|여러\s*{_CUT}(?:으로|로|을)?|(?:나눠|나누어|쪼개|이어\s*붙여|이어|엮어)(?:서)?|된|"
        r"(?:총\s*|전체\s*)?\d+\s*(?:분|초)(?:\s*\d+\s*초)?(?:짜리)?(?:로|으로)?|제대로|멋진|멋지게|예쁜|짧게|길게|이\s*(?:사진|그림)(?:으로)?)")
_DO = r"(?:만들어|뽑아|제작해|생성해|찍어|이어\s*붙여)"
# 「만들어 줘라고 했다」 「만들어 줘서 고마워」 「만들어 줘 라고 안 했어」 는 부탁이 아니다
_GIVE = rf"(?:{vm._GIVE}|볼래(?:요)?|볼까(?:요)?|드려(?:요)?)(?!\s*(?:서(?:\s|$)|(?:라|이라)?고(?:\s*(?:는|안|했|하|한|할|말|그|써|부탁))|라는|라며|라던|란\s|는데|지\s*않))"
_ASK = rf"(?:{_DO}\s*{_GIVE}|{_DO}(?=[\s.!~]*$)|(?:만들|뽑)고\s*(?=(?:자막|업\s*스케일)(?:도|까지|을)?\s*(?:$|넣|달아|해\s|해$|부탁))|(?:만들|뽑|찍)자(?!고)|(?:제작\s*|제작을\s*)?{vm._PLEASE})"
_P = r"(?:으로|로|을|를|도|만)?"
FILM_RX = re.compile(rf"(?P<f>{_FILM})(?:\s*{VID})?\s*{_P}\s*(?:{_MID}\s*,?\s*)*{_ASK}", re.I)
MAYBE_RX = re.compile(rf"{_MAYBE}\s*(?:를|을|로)?\s*{VID}\s*{_P}\s*(?:{_MID}\s*,?\s*)*{_ASK}|{VID}\s*(?:광고|홍보|드라마)\s*{_P}\s*(?:{_MID}\s*)*{_ASK}")
VIDEO_RX = re.compile(rf"{VID}\s*{_P}\s*(?:{_MID}\s*,?\s*)*{_ASK}")
# 영상이 아닌 광고: 검색 광고·배너·문안
_TEXT_AD_RX = re.compile(r"버스|지하철|카드\s*뉴스|간판|엘리베이터|검색|네이버|구글|키워드|파워\s*링크|배너|지면|신문|잡지|전단|라디오|블로그|문자|옥외|현수막|포스터|이미지|사진\s*광고|글\s*광고")
_FILM_HINT_RX = re.compile(rf"{VID}|{_CUT}|\d\s*초|세로|가로|유튜브|릴스|쇼츠")
AWAY_RX = re.compile(r"클링|탑뷰|드롭샷|시댄스|런웨이|캡컷|힉스필드|번역해|전해\s*줘|(?i:kling|topview|sora|veo|runway|capcut)")
# 붙여 넣은 글을 다루라는 말: 그 뒤의 글은 사용자 부탁이 아니다
_PASTE_RX = re.compile(r"(?:다음|아래|밑|이|위)\s*(?:의\s*)?(?:글|문장|내용|카톡|메일|문자|대화|메시지|기사|답장|초안)|요약해|맞춤법|답장\s*(?:써|해)|고쳐\s*줘|번역|뭐라고\s*답")
_QUOTE_RX = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|‘[^’\n]*’|'[^'\n]*'|「[^」\n]*」|『[^』\n]*』|\"[^\"]*\"|“[^”]*”|```.*?```", re.S)
_TOLD_RX = re.compile(r"(?:말|글|문장|답|답장|메시지|카톡|문구|멘트|제목)\s*[:：].*$")


def stops(text: str) -> bool:
    """멈추라는 말인가(도는 일이나 떠 있는 카드가 있을 때만 묻는다)."""
    return bool(STOP_RX.match(str(text or "")) or SOFT_STOP_RX.match(str(text or "")))


def own(text: str) -> str:
    """사용자이 직접 부탁하신 부분만: 따옴표 속 · 붙여 넣은 글 · 「고객: …」 줄을 뺀다."""
    t = _QUOTE_RX.sub(" ", str(text or ""))
    lines = t.split("\n")
    first = next((i for i, x in enumerate(lines) if x.strip()), 0)
    if len(lines) > 1 and _PASTE_RX.search(lines[first]):
        lines = lines[:first + 1]
    out = []
    for x in lines:
        if re.match(r"^\s*(?:>|\|)", x) or re.match(r"^\s*[-•*·]?\s*(?:[가-힣]{2,4}\s*(?:님|팀장|실장|과장|대표|이사|부장|대리)?)\s*[:：]", x):
            continue
        out.append(_TOLD_RX.sub(" ", x))
    t = "\n".join(out).strip()
    return t if len(t) <= 1200 else t[:600] + "\n" + t[-600:]


_NOT_THIS_RX = re.compile(rf"(?:\d+(?:\.\d)?\s*[분초](?:\s*\d+\s*초)?(?:짜리)?|{_N}\s*(?:개\s*(?:의\s*)?)?{_CUT}|{_CUT}\s*(?:{_N}|하나|둘|셋|넷)\s*개?|\d+\s*[:：대]\s*\d+|세로|가로|정사각(?:형)?)\s*(?:말고|대신)")


def _meant(t: str) -> str:
    """「15초 말고 20초」 → 앞의 값을 지운다. 뒤의 것만 말씀하신 값이다."""
    return _NOT_THIS_RX.sub(" ", _digits(t))


def split_n(text: str) -> int:
    """말씀하신 컷 수. 「여러 컷」 이면 0, 나누라는 말이 없으면 -1."""
    t = _meant(own(text))
    if _NOT_SPLIT_RX.search(t):
        return -1
    ns = [int(x) if x.isdigit() else _NUM.get(x, 0) for m in _COUNT_RX.finditer(t) for x in (m.group(1) or m.group(2),)]
    ns = [n for n in ns if n]
    if ns:
        return ns[0] if len(set(ns)) == 1 else 0 if max(ns) > 1 else -1
    return 0 if _MANY_RX.search(t) else -1


def wants(text: str) -> bool:
    """이어 붙일 영상을 부탁하신 말인가(시작 카드를 띄울까). 「영상 하나 만들어 줘」 는 아니다(12판 그대로 한 편)."""
    t = own(text)
    if not t or AWAY_RX.search(t):
        return False
    n = split_n(text)
    if n == 1:
        return False
    # 「샴푸 광고, 컷 4개, 15초. 만들어 줘」 「광고를 만들고 싶어. 컷 3개로 해 줘」 — 문장이 나뉜 부탁
    if re.search(rf"{_FILM}[^\n]{{0,40}}{_CUT}[^\n]{{0,20}}[.,]\s*{_ASK}|{_FILM}\s*(?:{VID}\s*)?(?:을|를)?\s*(?:만들고|찍고)\s*싶[^\n]{{0,6}}[.!]?\s*[^\n]{{0,20}}{_CUT}[^\n]{{0,12}}해\s*{vm._GIVE}", t) and n > 1:
        return True
    for s in re.split(r"[.!?\n]+", t):
        m = FILM_RX.search(s)
        if m and not (_TEXT_AD_RX.search(s[:m.start()]) and not _FILM_HINT_RX.search(s)):
            return True
        if MAYBE_RX.search(s) or n >= 0 and VIDEO_RX.search(s):
            return True
    return False


def grounds(text: str) -> bool:
    """두뇌가 컷 단계를 적었을 때, 말씀에도 근거가 있나: 영상 부탁이고 나누라는 말이나 광고·뮤비 같은 말이 직접 하신 말씀에 있을 때만."""
    t = own(text)
    return vm.asks_video(t) and not vm.ONE_RX.search(t) and not AWAY_RX.search(t) and (split_n(text) == 0 or split_n(text) >= 2 or bool(re.search(_FILM, t)))


# ---------------------------------------------------------------- 길이
_KO = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}


def _digits(t: str) -> str:
    """「일분 · 삼십초 · 십오초 · 15s」 → 숫자로."""
    def ko(m):
        w = m.group(1)
        if "십" in w:
            a, _, b = w.partition("십")
            v = (_KO.get(a, 1) if a else 1) * 10 + (_KO.get(b, 0) if b else 0)
        else:
            v = _KO.get(w, 0)
        return f"{v}{m.group(2)}" if v else m.group(0)
    t = re.sub(r"(?<![가-힣])반\s*분(?!위|기)", "30초", t)
    t = re.sub(r"(?<![가-힣])([일이삼사오육칠팔구]?십[일이삼사오육칠팔구]?|[일이삼사오육칠팔구])\s*(분|초)(?!위|기)", ko, t)
    return re.sub(r"(?i)(\d)\s*(?:s|sec|secs|seconds?)(?![a-z])", r"\1초", t)


_T = r"(?<![\d:])(\d{1,3}(?:\.\d)?)\s*분(?!위)(?:\s*(\d{1,2})\s*초)?|(?<![\d:.])(\d{1,3}(?:\.\d)?)\s*초"
_TIME_RX = re.compile(_T)
_PART_RX = re.compile(r"(?:첫|처음|마지막|앞|뒤|끝|중간)\s*(?:부분\s*)?$")
_PER_RX = re.compile(rf"(?:{_CUT}\s*(?:마다|당|별로|하나에|하나당)|한\s*{_CUT}\s*에?|각각?|{_CUT}은)\s*$")
_WHOLE_RX = re.compile(r"(?:총|전체|합쳐서?|모두|다\s*해서|완성본)\s*(?:길이\s*)?(?:는|은)?\s*$")


def times(text: str) -> dict:
    """{total: 완성본 초(모르면 0), each: 컷 하나 초(모르면 0)}. 서로 다른 길이가 둘 넘게 나와 못 가르면 모름으로 둔다."""
    t = _meant(own(text))
    whole, each, loose = [], [], []
    for m in _TIME_RX.finditer(t):
        v = float(m.group(1)) * 60 + float(m.group(2) or 0) if m.group(1) else float(m.group(3))
        a, z = t[max(0, m.start() - 12):m.start()], t[m.end():m.end() + 12]
        if re.match(r"\s*(?:쯤\s*|만\s*|동안\s*)?(?:뒤|후|전에|안에|만에|기다|쉬|있다|걸려|에서\s*\d|~|-\s*\d|부터)", z) or re.search(r"(?:에서|~|-|부터)\s*$", a):
            loose += [v, -v]                         # 「15초에서 20초」 · 「10분 뒤에」 — 가르지 않는다
            continue
        if _PART_RX.search(a) or re.match(r"\s*(?:에|째|부근)(?:\s|$)", z) or re.match(r"\s*(?:부분|지점|동안)", z):
            continue
        if _WHOLE_RX.search(a):
            whole.append(v)
        elif _PER_RX.search(a) or re.match(rf"\s*(?:씩|짜리\s*{_CUT})", z):
            each.append(v)
        else:
            loose.append(v)
    loose = [v for v in loose if v > 0] if not any(v < 0 for v in loose) else [0, 1] if any(v > 0 and v < 600 for v in loose) else []
    e = each[0] if len(set(each)) == 1 else 0.0
    total = whole[0] if len(set(whole)) == 1 else loose[0] if not whole and len(set(loose)) == 1 else 0.0
    n = split_n(text)
    if not total and not whole and not loose and e and n > 1:
        total = e * n
    return {"total": total, "each": e}


def ratio(text: str) -> str:
    """말씀하신 화면 모양(세로·가로·비율). 모르면 빈 글."""
    flow = sys.modules.get("image_flow")
    if flow is None:
        import image_flow as flow
    t = _meant(own(text))
    if re.search(r"쇼츠|숏츠|릴스|숏폼", t):
        return "9:16"
    nums, strong, weak, _soft = flow.ratios_in(t)
    got = nums or strong or weak
    return got[-1] if got else ""


# 카드의 값을 고치는 말씀에 붙어도 되는 말. 이 밖의 낱말이 하나라도 남으면 고침이 아니다(「회의 10분 줄여 줘」 의 회의)
_FILLER_RX = re.compile(r"(?:아니|아냐|음|그냥|그럼|좀|조금|다시|이번엔|전부|모두|총|전체|완성본|길이|시간|비율|모양|화면|크기|영상|광고|컷|장면|개|수|짜리|버전|으로|로|은|는|이|가|을|를|도|만|하고|해서|그리고|랑|이랑|말고|대신|"
                        r"늘려|줄여|바꿔|바꾸자|고쳐|맞춰|올려|내려|만들어|뽑아|해|하자|가자|할게|할래|줘|주세요|요|봐|부탁|부탁해)")


def left_words(text: str) -> list:
    """값과 이음말을 걷어 낸 뒤 남는 낱말들."""
    out = []
    for w in re.findall(r"[가-힣A-Za-z0-9]+", text):
        if _FILLER_RX.sub("", w):
            out.append(w)
    return out


# 지금 컷 수에 더하고 빼는 말: 「두 컷 더」 「컷 하나 빼 줘」
_MORE_RX = re.compile(rf"(?:({_N})\s*(?:개\s*)?{_CUT}|{_CUT}\s*(?:을|를)?\s*({_N}|하나|둘|셋|넷)\s*개?)\s*(?:만\s*|정도\s*)?(?:(더|추가)(?=\s*(?:$|[.!~]|넣|추가|만들|뽑|늘|붙|해|하자|줘))|(?:빼|줄여|줄이|없애))(?:\s*(?:넣어|추가해|만들어|뽑아|늘려|붙여|해))?")
# 답 끝에 카드의 사실 줄을 붙일 때: 말씀에 영상 이야기가 있거나, 두뇌가 바꿨다고 말했을 때
CARD_RX = re.compile(r"컷|영상|광고|카드|자막|세로|가로(?![등수])")
CHANGED_SAY_RX = re.compile(r"바꿨|고쳤|수정|적용")
# 카드 값의 말(물건 바꾸기 「A 말고 B」 와 가르려고)
VALUE_RX = re.compile(r"(?i)컷|장면|\d\s*(?:초|분(?!위|기))|세로|가로|정사각|비율|길이|자막|업\s*스케일|화질|배\s*속|속도|크기|\d\s*k(?![a-z])")


def talks_value(text: str) -> bool:
    return bool(VALUE_RX.search(_digits(own(text))))


def fixed(text: str, before: str = "") -> dict:
    """시작 카드가 떠 있을 때 하신 말씀이 카드의 값을 분명히 가리킬 때만: {n, sec, ratio, more, say}. 애매하면 빈 것 — 앱이 「카드는 그대로입니다」 한 줄로 알린다.
    more = 지금 컷 수에 더하거나 뺄 수 · say = 값 말고 내용을 바꾸신 말: 앞 부탁(before)의 물건을 바꾸거나(「샴푸 말고 린스로」), 장면을 넣고 빼거나, 자막·업스케일·빠르기를 시키거나 말리신 것."""
    t = own(text)
    if not t or len(t) > 80 or ASKING_RX.search(t):
        return {}
    d, more = _meant(t), 0
    m = _MORE_RX.search(d)
    if m:
        w = m.group(1) or m.group(2)
        more = (int(w) if w.isdigit() else _NUM.get(w, 0)) * (1 if m.group(3) else -1)
        d = d[:m.start()] + " " + d[m.end():]
    n, sec, shape, ex = split_n(d), times(d)["total"], ratio(d), extras(t) | refused(t)
    if not re.search(rf"{VID}|광고|뮤비", t):
        ex = ex - {"video_resize"}                  # 「화면 크기 줄여 줘」 — 영상 이야기인지 애매하다
    bare = _TIME_RX.sub(" ", d)
    for rx in [rx for _k, rx in _EXTRA + _REFUSE]:
        bare = rx.sub(" ", bare)
    bare = re.sub(rf"{_CUT}\s*{_N}\s*개?|{_N}\s*(?:개\s*(?:의\s*)?)?{_CUT}|\d+\s*[:：대]\s*\d+|세로|가로|정사각(?:형)?|쇼츠|숏츠|릴스|숏폼", " ", _COUNT_RX.sub(" ", bare))
    if (n > 1 or sec or shape or more or ex) and not left_words(bare) and not re.search(r"더|추가", d) and not re.search(r"\d\s*[분초]\s*(?:만\s*|정도\s*)?(?:늘|줄|빼|넣)", d) and not (more and n > 0):
        return {k: v for k, v in (("n", n if n > 1 else 0), ("sec", sec), ("ratio", shape), ("more", more), ("say", int(bool(ex)))) if v}
    m = re.search(r"([가-힣A-Za-z0-9]{2,})\s*(?:말고|대신)\s*\S{1,20}?(?:으로|로)(?:\s*(?:바꿔|해|만들어|가자|하자)\s*(?:줘|주세요|요)?)?\s*[.!~]*$|([가-힣A-Za-z0-9]{2,}?)(?:을|를)\s*\S{1,20}?(?:으로|로)\s*바꿔\s*(?:줘|주세요|요)?\s*[.!~]*$", t)
    if m and not talks_value(m.group(0)) and (not before or (m.group(1) or m.group(2)) in before):
        return {"say": 1}
    if re.search(rf"{_CUT}(?:\s*(?:에|을|를|은|도|하나|한\s*개)[^.!?\n]{{0,16}}|\s*)(?:넣어|추가해|빼|없애|바꿔)\s*(?:줘|주세요|자|요)?\s*[.!~]*$", t):
        return {"say": 1}
    return {}


def same_thing(text: str, before: str) -> bool:
    """앞 부탁과 같은 영상 이야기인가(새 낱말이 하나도 없다)."""
    return all(w[:2] in before for w in left_words(_TIME_RX.sub(" ", _digits(own(text)))) if not re.match(rf"{_N}?{_CUT}|\d", w))


# ---------------------------------------------------------------- 카드에 적을 덧일: 해 달라고 분명히 시키신 것만
_DO_IT = r"\s*(?:꼭|좀|크게|작게|예쁘게|한국어로|한글로|영어로)?\s*"
_EXTRA = (("video_subtitles", re.compile(rf"자막\s*(?:을|도|은|까지)?{_DO_IT}(?:넣어|넣고|달아|달고|붙여|깔아|입혀|추가해|포함해)(?!\s*(?:지|주지)\s*(?:말|마))|자막\s*(?:이|도|은)?\s*(?:들어간|들어가게|있게|있는)")),
          ("video_speed", re.compile(r"(?:\d+(?:\.\d+)?|두|반)\s*배\s*속\s*(?:으로|로|해)|(?<!인터넷)(?<!인터넷 )속도\s*(?:를|도|는)?\s*(?:빠르게|느리게|올려|높여|늦춰|줄여|낮춰)\s*(?:해|줘|서)?")),
          ("video_resize", re.compile(r"(?:(?:영상|화면)\s*(?:크기|사이즈)|해상도)\s*(?:를|도)?\s*(?:바꿔|바꾸고|키워|키우고|줄여|맞춰)")),
          ("upscale", re.compile(rf"업\s*스케일\s*(?:을|도|까지|링|링도|링까지)?{_DO_IT}(?:해(?!\s*(?:지|주지)\s*(?:말|마))|하고|하자|부탁)|업\s*스케일\s*까지(?=\s*(?:$|[.,!]))|(?i:[24]\s*k)\s*(?:화질\s*)?(?:로|으로)|고화질로")))
# 「업스케일이랑 자막도 넣어 줘」 처럼 묶어 말씀하신 덧일 — 묶음의 어느 것도 놓치면 빠진 채 「완료」 로 적힌다
_ADD = r"(?:자막|업\s*스케일(?:링)?)"
# 시키시는 말끝만: 「해 줘」 「넣어 주세요」 「부탁해」 「하자」 — 「해결됐어」 「추가 안 해도 돼」 「하고 싶지 않아」 는 아니다
_PLEASE = r"(?:(?:넣어|달아|붙여|깔아|입혀|(?:추가|포함)?\s*해)(?:\s*(?:줘|주세요|주라|달라)(?!야|도|서)요?|요|라(?!고|는)|(?=\s*(?:$|[.,!~\n])))|(?:추가|포함)?\s*(?:하자|부탁)(?!\s*하지)|(?:넣고|달고|(?:추가|포함)?\s*하고)(?=\s)(?!\s*(?:싶|있|나서|말고)))"
_BOTH = re.compile(rf"{_ADD}(?:\s*(?:이랑|랑|하고|과|와|및|그리고|도|까지|[,·/&+])+\s*{_ADD})+\s*(?:을|를|도|은|는|까지)?\s*(?:둘\s*다|모두|다|같이|함께)?{_DO_IT}{_PLEASE}")
_ONE = re.compile(rf"({_ADD})(?:은|만){_DO_IT}{_PLEASE}")
_NO = r"\s*(?:은|는|을|도|이)?\s*(?:없이|없는|빼고|빼\s*(?:줘|주세요)|말고|(?:하|넣|달|붙이)지\s*(?:는\s*)?(?:말|마|않)|안\s*(?:넣|달|해|붙|들어))"
_REFUSE = (("video_subtitles", re.compile("자막" + _NO)), ("video_speed", re.compile(r"배\s*속" + _NO)), ("upscale", re.compile(r"업\s*스케일" + _NO)))


def refused(text: str) -> set:
    """하지 말라고 하신 덧일."""
    t = own(text)
    return {k for k, rx in _REFUSE if rx.search(t)}


def extras(text: str) -> set:
    """해 달라고 분명히 시키신 덧일. 「속도감 있는」 「선명한 색감」 같은 꾸밈말은 아니다."""
    t = own(text)
    both = " ".join(m.group(0) for m in _BOTH.finditer(t))
    also = {k for k, w in (("video_subtitles", "자막"), ("upscale", "스케일")) if w in both}
    also |= {"video_subtitles" if m.group(1) == "자막" else "upscale" for m in _ONE.finditer(t)}
    return ({k for k, rx in _EXTRA if rx.search(t)} | also) - refused(text)


def cut_text(text: str) -> str:
    """컷 하나를 뽑을 때 읽을 말씀: 완성본 길이를 빼고(안 그러면 컷마다 15초 → 10초가 된다)."""
    return _TIME_RX.sub(" ", _digits(str(text or "")))


# ---------------------------------------------------------------- 멈추라는 말
_OBJ = r"(?:(?:이거|그거|저거|영상|광고|뮤비|컷|일|작업|전부|모두|다|이제|잠깐|일단|지금|당장|빨리|바로|제발|아니|야|선우야|차선우|됐어|됐고)(?:들)?(?:도|은|는|을|를|좀)?[\s,.!]*){0,5}(?:(?:만드는|만들던|뽑는|뽑던|하는|하던)\s*(?:거|것|일|영상|컷)(?:을|도)?\s*)?"
_STOP = (r"(?:멈춰|멈춤|멈추라고|멈추라니까|멈추자|멈출래|멈춥시다|중지|정지|중단|스톱|스탑|(?i:stop)|취소|그만(?:\s*(?:만들어|뽑아|해|하자|둬|둬라|두자|만들자|하라고|좀))?|(?:만들|뽑|하|찍)지\s*(?:마|말아|말고\s*멈춰))"
         r"(?:라|봐|줘|둬)?\s*(?:해|하자|하라고|시켜)?\s*(?:줘|주세요|봐)?(?:요|라)?")
STOP_RX = re.compile(rf"^\s*{_OBJ}{_STOP}(?:[\s,.!~ㅠㅜ;]*(?:제발|빨리|당장|지금|좀|고마워|됐어|선우야|차선우))*[\s.!~ㅠㅜ]*$")
OK_RX = re.compile(r"^(?:\s*(?:응|어|네|예|그래|좋아|좋습니다|오케이|오키|ㅇㅋ|ㅇㅇ|ok|okay|얼른|빨리|빨랑|바로|지금|당장|이제|어서|그럼|그냥|그거|그걸로|그걸|이대로|그대로|좀|다|영상|광고|카드|승인|허락|허락할게|허락한다|시작|진행|시작하자|진행하자|시작해도\s*돼|눌렀어|누를게|"
                   r"시작해|진행해|만들어|만들자|해|하자|해라|가자|가|고고|고|부탁해|줘|주세요|요|봐)[\s,.!~ㅋㅎ]*)+$", re.I)
GO_WORD_RX = re.compile(r"시작|진행|승인|허락|그대로|만들|누를|눌렀|빨리|얼른")
# 카드가 떠 있거나 도는 동안에만 멈춤으로 듣는 말
SOFT_STOP_RX = re.compile(r"^\s*(?:아니|그냥)?[\s,.]*(?:(?:이제|그만)\s*됐(?:어|습니다)|(?:이제\s*)?안\s*(?:만들어도|뽑아도)\s*(?:돼|됩니다|괜찮아))(?:요)?[\s.!~]*$")
GO_RX = re.compile(r"^(?:응|네|예|그래)?[\s,.]*(?:그럼\s*)?(?:이어서|계속|마저|다시)\s*(?:해|하자|진행|시작|만들|이어)[^\n]{0,16}$")
DONE_SAY_RX = re.compile(r"완성|완료|다\s*(?:됐|되었|만들었|뽑았)|끝났|나왔(?:습니다|어요)|만들었(?:습니다|어요)|만들어\s*(?:드렸|놨)|준비(?:됐|되었)")
FULL_SAY_RX = re.compile(r"완성(?!본)|완료|다\s*(?:됐|되었|만들었)|끝났|이었습니다|이어\s*붙였")
BEGUN_SAY_RX = re.compile(r"시작했|만들고\s*있|뽑고\s*있|진행\s*중|작업\s*중|뽑는\s*중|만드는\s*중")
ASKING_RX = re.compile(r"[?？]|할까요|드릴까요|알려\s*주|말씀해\s*주|주시면|골라\s*주|정해\s*주")
