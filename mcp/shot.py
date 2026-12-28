# -*- coding: utf-8 -*-
"""구도(샷 · 포즈 · 각도) 알아듣기 — 사람 그림과 글로만 뽑는 영상이 같이 쓴다.

원칙: 말씀이나 그림 설명에 구도·포즈·각도가 있으면 그것이 이긴다. 우리가 넣는 문장(무릎 위까지)은 아무 말씀이 없을 때만. 표에 없는 구도 말씀이면 두뇌가 적은 그대로 둔다.
"""
from __future__ import annotations

import re

_WHO = r"(?:여자|남자|여성|남성|사람|인물|소녀|소년|모습|채)"
_CUT = r"(?:\s*위(?=만(?![가-힣])|\s*사진)|\s*(?:까지|위로|위까지)\s*(?:만\s*)?(?:다\s*)?(?:나오게|나온\s*사진|찍은|나오도록|보이게|보이도록|보여|그려|찍어|잡아|잘라|으?로(?![가-힣])|만(?![가-힣])|$|[,.!]))"
SHOTS = (      # (이름, 알아보는 말, 맨 앞에 둘 문장)
    ("full", re.compile(r"(?i)전신(?!주|거울|마비|운동|수영|마사지|갑옷|에(?![가-힣])|\s*(?:슈트|수트|타이즈|타이츠|거울|문신|화상|갑옷|운동|수영복|마취))|(?:온몸|몸\s*전체|몸)(?:이|가)?\s*다?\s*(?:나오|보이)(?:게|도록)|발끝까지|발까지\s*다?\s*(?:나오|보이)(?:게|도록)|풀\s*샷|\bfull[- ]?(?:body|length|shot)\b|\bhead[- ]to[- ]toe\b"), "Full-body shot, the whole figure from head to toe in the frame"),
    ("wide", re.compile(r"(?i)멀리서\s*(?:본|보이|찍은|찍어|바라본|잡은|잡아|그려|다시|$|[,.])|멀리\s*(?:보이는|있는)\s*" + _WHO + r"|먼\s*샷|원경|(?:와이드|롱|익스트림\s*롱)\s*샷|\b(?:wide|(?:extreme )?long|establishing) shot\b|\bseen from (?:a|the) distance\b|\bfrom afar\b"), "Wide shot, the person seen from a distance with the place around them"),
    ("two", re.compile(r"(?i)투\s*샷|두\s*사람(?:이|을)?\s*다\s*(?:나오|보이)(?:게|도록)|\btwo[- ]shot\b"), "Two-shot, both people fully in the frame"),
    ("knee", re.compile(r"(?i)무릎(?:\s*위)?" + _CUT + r"|(?<![가-힣])(?:니|무릎|미디엄\s*풀|미디움\s*풀|카우보이|아메리칸)\s*샷|\bknees? up\b|\b(?:cowboy|american|medium[- ]full) shot\b"), "Medium-full shot from the knees up, the background visible"),
    ("bust", re.compile(r"(?i)(?:바스트|버스트)\s*샷|가슴(?:\s*위)?" + _CUT + r"|\bbust shot\b|\bchest[- ]?up\b"), "Chest-up shot, the background visible"),
    ("half", re.compile(r"(?i)상반신|상체\s*(?:만|까지|샷|위주|가?\s*(?:나오|보이)게)|(?:미들|미드|미디엄|미디움|허리|웨이스트)\s*(?:샷|클로즈\s*업)|허리(?:\s*위)?" + _CUT + r"|\bupper[- ]?body\b|\bwaist[- ]?up\b|\bmedium (?:shot|close[- ]?up)\b"), "Upper-body shot from the waist up, the background visible"),
    ("close", re.compile(r"(?i)(?<!상반신 )(?<!상반신)(?<!미디엄 )(?<!미디움 )(?<!미들 )클로즈\s*업|얼굴(?:을|이)?\s*(?:아주\s*)?(?:가까이|가까이서|크게|꽉\s*차게)\s*(?:나오게|나온\s*사진|찍은|보이게|그려|잡아|찍어|$)|얼굴만\s*(?:크게\s*)?(?:나오게|보이게|그려|찍은|$)|얼굴\s*(?:위주|사진|샷|확대)|얼굴을?\s*(?:확대|크게\s*해)|증명\s*사진|(?<!medium )\bclose[- ]?up\b(?!\s+to\b)|\bhead[- ]?shot\b"), "Close-up of the face"),
    ("sit", re.compile(r"(?i)(?<!쪼그려 )(?<!쭈그려 )앉은(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|(?<!쪼그려 )앉아\s*있는(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|(?<!쪼그려 )앉아(?:서|\s)|앉힌|앉게|\b(?:sitting|seated)\b"), "The whole seated pose in the frame, the background visible"),
    ("lie", re.compile(r"(?i)(?:누운|엎드린)(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|(?:누워|엎드려)\s*있는(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|누워(?:서|\s)|엎드려서|\b(?:lying down|reclining)\b"), "The whole lying pose in the frame, the background visible"),
    # 포즈만 말씀하시면 다리가 잘리지 않게 온몸이 다 들어오는 구도로
    ("pose", re.compile(r"(?i)걷(?:는|고|기|다가)|걸어\s*(?:가|오|다니|나오)|뛰(?:는|어\s*(?:가|오|다니|오르|내리)|고\s*있)|달리(?:는|기|며|고\s*있)|달려\s*(?:가|오)|춤(?:추|을|\s)|점프(?!\s*(?:수트|슈트))|무릎\s*꿇|쪼그|쭈그|웅크|기대어|기댄|기대\s*(?:서|선|앉)|스트레칭|요가|발레|발차기|물구나무|만세"
                        r"|\b(?:walking|running(?!\s+shoes)|dancing|jumping|leaping|kneeling|squatting|crouching|leaning|stretching)\b"), "Full-length view of the whole pose, head to toe in the frame"),
)
# 구도 말 바로 뒤에 붙은 「말고 · 빼고 · 아니라」 — 「클로즈업 안경 없이」 처럼 다른 것을 빼라는 말은 아니다
_AT_ONCE = re.compile(r"[가-힣]{0,3}\s*(?:(?:사진|모습|샷|그림|구도|느낌|포즈)\S{0,2}\s*)?(?:(?:크게|나오|보이|그리|그렸|하|했|찍|잡|만들|되|이제|좀|더|너무|제발|절대)\S{0,3}?\s*){0,3}"
                      r"(?:말고|말구|말아|빼|아니|싫|금지|그만|별로|대신|보다|지겨|질렸|됐|지\s*(?:는\s*|도\s*)?(?:말|마(?![가-힣])|않)|안\s*(?:해|했|되|돼|나오|보이|좋)|못\s*(?:쓰|하)|필요\s*\S{0,2}\s*없|나왔잖|이?잖아)")
SIDES = (      # 보는 방향 · 각도 — 구도보다도 앞에
    ("behind", re.compile(r"(?i)뒷모습|뒤에서\s*(?:본|찍|바라본|잡)|뒤돌아\s*(?:선|서)|\bfrom behind\b|\b(?:back|rear) view\b"), "Seen from behind"),
    ("side", re.compile(r"(?i)옆모습|측면|옆에서\s*(?:본|찍|바라본|잡)|\bside (?:view|profile)\b|\bin profile\b|\bfrom the side\b"), "Side view"),
    ("back", re.compile(r"(?i)(?:뒤를?\s*)?돌아\s*보|\blooking back\b|\bover (?:her|his|the|their) shoulder\b"), "Turning to look back"),
    ("low", re.compile(r"(?i)로우\s*앵글|아래에서\s*(?:올려|위로)|올려다\s*(?:본|찍)|\blow[- ]angle\b"), "Low-angle shot"),
    ("high", re.compile(r"(?i)하이\s*앵글|위에서\s*(?:내려다?\s*(?:본|찍)|아래로)|\bhigh[- ]angle\b"), "High-angle shot"),
    ("top", re.compile(r"(?i)탑\s*(?:뷰|앵글)|버드\s*아이|부감|\btop[- ]down\b|\bbird'?s[- ]eye\b"), "Top-down view from directly above"),
    ("eye", re.compile(r"(?i)아이\s*레벨|눈높이|\beye[- ]level\b"), "Eye-level shot"),
    ("dutch", re.compile(r"(?i)더치\s*앵글|기울어진\s*(?:앵글|구도)|\bdutch[- ]angle\b"), "Tilted dutch-angle shot"),
)
# 표에 없는 구도 말씀(오버 숄더 샷 · 무슨 앵글 · 무슨 포즈) — 우리 문장을 덧붙이지 않고 두뇌가 적은 구도를 그대로 둔다
_ELSE_KO = re.compile(r"(?<![가-힣])[가-힣]{1,8}\s*샷(?!건)|앵글|구도|시점|포즈|각도|자세(?!히|하게|하고|한(?![가-힣])|해)|동작")      # 49판: 「자세히 · 자세한」 은 구도 말이 아니다
_ELSE_EN = re.compile(r"(?i)\b(?:shot(?!\s+(?:on|with|in|at|by|using))|angle|framing|framed|pov)\b")
SHOT_PLAIN = "Natural medium-full shot from the knees up, the background visible"
# 싫다 · 말고 · 대신 · 별로 · 그만 · 너무 — 구도 말 뒤 같은 마디에 있으면 그 구도는 받지 않는다
_NO = re.compile(r"말고|말구|말아|싫|금지|대신|보다|별로|그만|됐고|됐어|빼고|아니|없이|않|지\s*마|안\s*(?:되|돼|나오|보이|좋)|필요\s*\S{0,2}\s*없|잖아|지겨|질렸|빼\s|안\s*(?:해|했)|너무|자꾸|왜(?![가-힣])|\b(?:not|no|without|avoid)\b")
_PARTS = r"(?<![가-힣])(?:손|손톱|손가락|발|발목|눈|눈동자|귀|입|입술|코|목|어깨|팔|등|허벅지|문신|다리|머리카락|신발|구두|반지|목걸이|귀걸이|시계|가방|꽃|옷|단추|음식|제품|접시|컵|고양이|강아지)"
_PART_KO = re.compile(_PARTS + r"(?:을|를|만|의)?\s*클로즈\s*업")
_PART_EN = re.compile(r"(?i)\bclose[- ]?up\b(?:\s+(?:shot|portrait|photo|view))*\s+of\s+(?!(?:[\w-]+\s+){0,3}(?:woman|man|girl|boy|person|lady|model|face|people|couple)\b(?!'s))(?![^,.]*\bface\b)(?:[\w'-]+\s+){0,4}?(?:hands?|foot|feet|eyes?|ears?|lips|mouth|fingers?|ring|shoes?|legs?|neck|back|nails?|necklace|earrings?|wrist|watch|product|flowers?)\b")
_STAND = re.compile(r"서\s*있|서서|(?<![가-힣])선\s|\bstanding\b")
_AIR = re.compile(r"(?i)하늘에서\s*(?:본|내려다)|드론\s*(?:샷|으로|촬영|사진)|항공\s*(?:샷|촬영|사진)|\b(?:aerial|drone) (?:shot|view|photo)")
_CLOSE_WORDS = re.compile(r"(?i)(,\s*)?\b(?:an?\s+)?(?:extreme\s+|tight\s+|medium\s+)?(?:close[- ]?up(?!\s+to\b)|head[- ]?shot)(?:\s+(?:shot|portrait|photo(?:graph(?:y|s)?|s)?|view|picture|image|face)\b)*(?:\s+of\b)?")
_AGAIN = re.compile(r"다시|한\s*장\s*더|하나\s*더|한\s*번\s*더|그대로|똑같이|이어서|(?:방금|아까)\s*(?:그\s*)?(?:그림|거|것)")      # 앞 그림에 이어 그리는 말씀


_CLOSER = re.compile(r"(?:얼굴|표정|이목구비|눈썹|(?<![가-힣])눈(?!\s*(?:오|내리|이\s*(?:오|내리)|덮|쌓))|입술|(?<![가-힣])(?:입(?!은|고|힌)|코|손(?!에))|주름살|피부|화장(?!한|하고)|귀걸이|목걸이|머리카락|머릿결)[^,.!?]{0,12}?자세(?:히|하게)")
FRAMES = ("full", "wide", "two", "knee", "bust", "half", "close")


def _hits(table, t) -> list:
    got = []
    for key, rx, line in table:
        if key in ("sit", "lie") and _STAND.search(t) or key == "close" and (_PART_KO.search(t) or _PART_EN.search(t)):
            continue
        for m in rx.finditer(t):
            after = re.split(r"[,.!?]|줘|주세요", t[m.end():m.end() + 16])[0]
            if not _AT_ONCE.match(after) and not re.search(r"(?i)\b(?:no|not|without|avoid)\s+(?:an?\s+)?(?:\w+\s+)?$", t[:m.start()]):
                got.append((m.start(), key, line))
                break
    return got


def shots_in(t: str) -> list:
    """글에 든 구도들 [(이름, 문장)], 표의 차례대로. 바로 뒤에 싫다는 말이 붙은 것은 뺀다. 싫다는 말이 어딘가에 있으면 맨 나중에 하신 구도 하나만."""
    got = _hits(SHOTS, t or "")
    if any(k in FRAMES for _a, k, _x in got):      # 「전신으로 앉은 · 롱샷으로 걷는」 — 크기를 말씀하셨으면 그것이 먼저
        got = [x for x in got if x[1] in FRAMES]
    if len(got) > 1 and _NO.search(t):
        got = [max(got)]
    return [(k, x) for _a, k, x in got]


def sides_in(t: str) -> list:
    return [(k, x) for _a, k, x in _hits(SIDES, t or "")]


# 49판: 한 말씀에 그림이 여러 장이고 장마다 구도가 다를 때(「하나는 전신, 하나는 클로즈업」)
_NUM = {"한": 1, "두": 2, "세": 3, "네": 4}
_COUNT = re.compile(r"(?<![가-힣\d])(\d+|한|두|세|네)\s*(?:장(?!면|소|식|비|난|갑|미|르)|컷|개(?=는|\s*씩))|(?<![가-힣])(?:첫|둘째|셋째|넷째)\s*(?:장|컷)(?=은|\s)|(?:(?:또|다른)\s*)?(?<![가-힣])하나(?=는|씩|랑|하고|\s|,|$)|(?<![가-힣])(?:나머지|다른\s*(?:거|건))(?=는|\s|,)|(?<![가-힣])(?:첫|두|세|네)\s*번째(?=는|\s)|(?<!\d)[1-4]\s*번(?=은)")
_EACH = re.compile(r"각각|각기|따로|장씩|하나씩")
# 나누는 것은 구도 말과 장수 사이에 이음말만 있을 때뿐이다. 「좋네 · 이제 · 말고 · 보고 …」 처럼 다른 말이 끼면(이미 받으신 그림 이야기일 수 있다) 앞 판이 하던 대로 둔다
_GLUE = frozenset("이랑 랑 하고 과 와 으로 로 은 는 이고 이며 이 가 을 를 도 만 의 씩 고 그리고 또 다른 서로 각각 각기 따로 사진 샷 컷 모습 버전 그림 구도 포즈 여자 남자 인물 사람 얼굴 전체 그려 뽑아 만들어 해 주시고 주고 주세요 줘 나오게 그냥 평범하게 네가 알아서 크게 가까이서 서 있는 부탁해 빨간 파란 흰 하얀 검은 노란 초록 분홍 드레스 원피스 정장 옷 입은".split())


def _glued(text: str) -> bool:
    """이음말로만 된 글인가. 낱말마다 앞에서부터 맞춰 본다 — 글이 길어도 시간이 배로 늘지 않는다."""
    for w in re.split(r"[\s,.·/+&]+", text):
        if not w or len(w) > 2 and w.endswith("에서") and len(w) < 10:
            continue
        ok = {0}
        for a in range(min(len(w), 40)):
            if a in ok:
                ok |= {a + n for n in range(1, 5) if w[a:a + n] in _GLUE}
        if len(w) > 40 or len(w) not in ok:
            return False
    return True


_TAIL = re.compile(r"아까|방금|[았었였했렸왔봤줬](?!으면)|말고|말구|됐|그만|별로|싫|지우|지워|아니|대신|보다|지겨|인데|이야|이네|이지|이잖|좋네|좋은데|(?:둘|셋|장|전부|모두)\s*다(?![가-힣])")
_REDO = re.compile(r"다시|바꿔|바꾸|바꿀|수정|고쳐|고치|변경|교체|새로")


def _only_glue(t: str, cs) -> bool:
    """첫 구도(장수)부터 마지막 구도(장수)까지 이음말만 있고, 그 뒤에 지난 일 · 싫다는 말이 없나."""
    rx = [x for _k, x, _l in SHOTS + SIDES] + [_FRONT]
    spans = [m.span() for r in rx for m in r.finditer(t)] + [m.span() for m in cs]
    if not spans:
        return False
    s, e, left = min(a for a, _b in spans), max(b for _a, b in spans), list(t)
    for a, b in spans:
        left[a:b] = " " * (b - a)
    if any(m.end() < e and re.match(r"\s*(?:사진\s*)?(?:을|를|으로|로)(?![가-힣])", t[m.end():]) for m in cs):      # 「클로즈업 한 장을 전신 한 장으로」 — 앞의 것은 이미 있는 그림
        return False
    mid = "".join(left[s:e])
    shots = [m.span() for r in rx for m in r.finditer(t)]
    if any(re.match(r"\s*(?:사진\s*|그림\s*)?(?:을|를)(?![가-힣])", t[b:]) for _a, b in shots if b < e):      # 「클로즈업을 전신으로」
        return False
    if len(cs) == 1 and shots and min(a for a, _b in shots) < cs[0].start() < max(a for a, _b in shots):      # 「클로즈업 두 장 전신으로」 — 장수가 가운데 하나뿐
        return False
    if _REDO.search(t) and not (re.search(r"이랑|랑|하고|그리고|[,+&]|씩|각각", mid) or all(re.match(r"은|는", t[m.end():]) for m in cs)):      # 「클로즈업 한 장 전신 한 장으로 바꿔줘」
        return False
    return _glued(mid) and not _TAIL.search(t[e:]) and not re.search(r"아까|방금|지난번|어제", t[:s])


_FRONT = re.compile(r"정면|앞모습")
_FREE = re.compile(r"정면|앞모습|알아서|평범")      # 구도 자리를 채우는 말. 이것도 구도도 없는 장이 있으면 「하나는 빨간 옷, 하나는 파란 옷, 전신으로」 처럼 함께 거는 말씀이다


def pictures_in(say: str) -> list:
    """장마다 다른 구도를 말씀하셨으면 [첫 장 말씀, 둘째 장 말씀 …], 아니면 빈 목록. 구도가 다른 장이 둘은 있어야 한다."""
    t, n = say or "", lambda m: 1 if not m.group(1) else _NUM.get(m.group(1)) or min(4, int(m.group(1)[:3]) or 1)
    cs, named, all_ = list(_COUNT.finditer(t)), False, ""
    if not _only_glue(t, cs):
        return []
    if len(cs) > 2 and n(cs[0]) == sum(n(m) for m in cs[1:]) and re.match(r"은|는", t[cs[1].end():]):      # 「전신 두 장, 하나는 앞모습 하나는 뒷모습」 — 앞말은 장마다 같이
        all_, t = t[:cs[0].start()], t[cs[1].start():]
        cs = list(_COUNT.finditer(t))
    hits = sorted(a for a, k, _x in _hits(SHOTS, t) if k in FRAMES) or sorted([a for a, _k, _x in _hits(SIDES, t)] + [m.start() for m in [_FRONT.search(t)] if m])
    if len(cs) > 1:
        first = min([a for a, _k, _x in _hits(SHOTS, t) + _hits(SIDES, t)] + [m.start() for m in _FRONT.finditer(t)] or [len(t)])
        if cs[0].start() < first:                    # 「하나는 전신, 하나는 …」 · 「한 장은 전신, 한 장은 …」
            ends = [m.start() for m in cs[1:]] + [len(t)]
            parts = [(re.sub(r"^((?:은|는)?\s*(?:여자|남자)?\s*얼굴)(?=(?:로|만|으로)?\s*(?:$|,|그려|해))", r"\1 클로즈업", t[m.end():e]), n(m)) for m, e in zip(cs, ends)]
            named = all(re.match(r"은|는", t[m.end():]) for m in cs)      # 「하나는 앞모습, 하나는 뒷모습」 — 표에 없는 장도 한 장으로 센다
        else:                                        # 「전신 한 장, 클로즈업 두 장」
            parts = [(t[a:m.start()], n(m)) for a, m in zip([0] + [m.end() for m in cs[:-1]], cs)]
    elif len(hits) > 1 and (_EACH.search(t) or cs and n(cs[0]) >= len(hits)):      # 「전신이랑 클로즈업 두 장 · 각각」
        k = 1 if not cs else n(cs[0]) if re.match(r"\s*씩", t[cs[0].end():]) else max(1, n(cs[0]) // len(hits))
        parts = [(t[a:b], k) for a, b in zip([0] + hits[1:], hits[1:] + [len(t)])]
    else:
        return []
    parts = [(all_ + x, c) for x, c in parts]
    keys = [tuple(k for k, _x in shots_in(x)[:1] + sides_in(x)[:1]) or ("front",) * bool(_FRONT.search(x)) for x, _n in parts]
    if len(set(keys)) < 2 or not all(k or named and _FREE.search(x) for (x, _c), k in zip(parts, keys)):
        return []
    return [x for (x, c), k in zip(parts, keys) for _ in range(c)][:8]


def say_for(prompt: str, say: str, nth: int = 0) -> str:
    """이 장의 말씀. 두뇌가 이 장의 설명에 구도를 적었으면 그 구도를 말씀하신 장, 적지 않았으면 말씀하신 차례대로(nth = 이번 말씀에서 몇 번째 그림, 0부터)."""
    each = pictures_in(say)
    if not each:
        return say
    wrote = {k for k, _x in shots_in(prompt) + sides_in(prompt)}
    fit = [x for x in each if wrote & {k for k, _x in shots_in(x) + sides_in(x)}]
    if fit and len({tuple(shots_in(x) + sides_in(x)) for x in fit}) == 1:
        return fit[0]
    return each[min(max(0, int(nth or 0)), len(each) - 1)]


# 55a판: 불평 속의 구도 — 「전신샷을 그리라는데 왜 클로즈업만 나와?」 는 클로즈업을 시키신 말이 아니라 나무라신 말이다
_TAG = r"\s*(?:샷|사진|그림|컷|모습)?"
_CAME = re.compile(_TAG + r"\s*(?:만|이|가|으로만|로만|으로|로)?\s*(?:(?:자꾸|계속|또|맨날|만)\s*)*(?:나와(?!\s*(?:줘|주))|나오(?!게|도록|면|는\s*(?:그림|사진))|나왔(?!으면)|나옴|나온다|뽑(?:아\s*(?:놓|놨|주냐|주네|왔)|혔|히(?!게))|그려(?:\s*(?:놓|놨|주냐|주네|줬|왔)|졌)|그렸(?!으면)|그리(?:냐|네|는데|잖)|띄우(?:냐|네)|보여\s*(?:주냐|주네))")
_GRUMBLE = re.compile(r"왜(?![가-힣])|자꾸|계속|또(?![가-힣])|또(?:야|냐|네)|맨날|잖|라는데|라니까|랬|다니까|라고|안\s*나[오와왔]|뭐(?:야|냐|니)|뭔데|누가\s*\S*\s*(?:달래|달랬|시켰|하래|그리래)|치우|하랬|그리랬|왔(?:네|는데|잖)|[?？]")
_LACK = re.compile(_TAG + r"\s*(?:이|은|을|가|는|를|으로|로|도)?\s*(?:(?:왜|아직도?|또|계속|자꾸|전혀|제대로)\s*)*(?:(?:안|못)\s*(?:나오(?!게|도록|면)|나와|나왔|나옴|그려(?!도)|그리(?:냐|네|는데|잖)|그렸|보여|보이(?:네|는데|잖|냐)|뽑)|(?:이\s*)?아니(?:잖|야|네|냐|라니|거든)|(?:이|은|는)?\s*(?:어디|언제))")
_TOLD = re.compile(_TAG + r"\s*(?:이|은|을|는|를|으로|로)?\s*(?:좀\s*)?(?:(?:그리|뽑으|찍으|하|이|만들|해\s*달|그려\s*달|뽑아\s*달|찍어\s*달|만들어\s*달|보여\s*달)?\s*(?:라고|라니까|라는데|라는|랬|라며|다고|다니까|달라)|달라|(?:그려|해|뽑아)\s*(?:줘|주세요)\s*(?:라고|했))")


_IS = re.compile(_TAG + r"\s*(?:이)?(?P<e>야|냐|니|네|지(?![가-힣])|잖)")
_WHAT = re.compile(_TAG + r"\s*(?:이|가|은|는)?\s*(?:(?:대체|도대체|이게)\s*)?(?:뭐(?:야|냐|니|예요)|뭔데|또(?:야|냐|네)|누가\s*\S*\s*(?:달래|달랬|시켰|하래|그리래)|치우|(?:(?:하|그리|이)랬(?:어|냐|나))|왔(?:네|어|는데|잖))")
_WANT = re.compile(_TAG + r"\s*(?:(?:으)?로(?![가-힣])|(?:이)?라고|하라고|달라|해(?:라|줘|\s*줘|(?![가-힣]))|그려|그리라|하라|좀)")
_DONT = re.compile(r"\s*(?:하|그러|말하)?지\s*(?:는\s*|좀\s*)?(?:마|말)|\s*(?:안|한\s*적\s*없)")
_BLAME = re.compile(r"왜(?![가-힣])|또(?![가-힣])|자꾸|계속|맨날|라니까|라는데|랬|(?<![가-힣])\s*만")
_SORE = re.compile(r"(?:왜|또|자꾸|계속|맨날)\s*$")
_DUNNO = re.compile(_TAG + r"\s*(?:이|을|은|도)?\s*(?:몰라|모르(?:냐|니|나))")
_NOPE = r"(?!\S*지\s*(?:는\s*)?(?:않|말|마))"
# 크기 이름 대신 몸으로 하신 말씀 — 앞의 것이 먼저
_BODILY = (
    (re.compile(r"(?:머리부터\s*)?(?<![가-힣])(?:발끝|발|다리|구두|신발|하이힐)까지\s*(?:(?:다|전부|좀|쫙|제대로)\s*)*(?:나오|나와|보이|보여)" + _NOPE + r"\S*"), "전신샷으로, "),
    (re.compile(r"(?<![가-힣])(?:다리|발)(?:가|는|를|도|은|이)?\s*(?:왜\s*)?(?:다\s*)?(?:잘(?:렸|리|랐|라(?!\s*(?:줘|주)))|어디(?:\s*갔|야|\s*있)|없(?:잖|네|냐|어(?![가-힣]))|안\s*(?:나오|나와|나왔|보여|보이)(?!게|도록))\S*(?:\s*(?:하|되)?지?\s*(?:마|말아|않게)\S*)?"), "전신샷으로, "),
    (re.compile(r"(?:(?<=^)|(?<=[,.!?] )|(?<=몸 )|(?<=사람 )|(?<=거 )|(?<=여자 )|(?<=남자 )|(?<=모습 ))전체(?:가|를)?\s*다?\s*(?:보이|나오)(?:게|도록)"), "전신샷으로, "),
    (re.compile(r"(?:뒤로\s*)?(?:좀\s*)?물러(?:나|서)(?:서)?(?![는은])(?!\s*있)"), "전신샷으로, "),
    (re.compile(r"(?:(?<=^)|(?<=[,.!?] )|(?<=말고 )|(?<=이제 )|(?<=그냥 )|(?<=또야 )|(?<=뭐야 ))얼굴(?:(?:만|로)\s*(?:해(?![가-힣])|해\s*(?:줘|주)|가자)|\s*크게\s*(?:하|해)\S*|로\s*(?:바꿔|다시|그려|뽑)|(?<=말고 얼굴)(?:로|만)?(?=\s*(?:$|[,.!])))"), "클로즈업으로, "),
)


def _marks(t: str):
    for key, rx, _line in SHOTS:
        if key in FRAMES:
            for m in rx.finditer(t):
                yield m.start(), m.end(), key


def meant(say: str) -> str:
    """나무라시는 말씀을 시키신 말로 읽는다. 나온 것을 나무라신 구도는 「말고」 로, 안 나온다고 하신 구도는 그 구도로. 나무라는 말이 없으면 글자 그대로."""
    t = re.sub(r"\s+", " ", say or "")      # 빈칸이 길게 이어지면 아래 찾기가 오래 걸린다
    for rx, put in _BODILY:
        t = rx.sub(put, t)
    if not _GRUMBLE.search(t) and not _LACK.search(t) and not _DUNNO.search(t):
        return t
    cut, marks_ = [], list(_marks(t))
    for a, b, key in marks_:
        after = t[b:b + 40]
        told = _TOLD.match(after)
        if told and (_DONT.match(after[told.end():]) or re.match(_TAG + r"\s*(?:하|그리|이)랬(?:어|냐|나)", after) and any(k != key for _a, _b, k in marks_)):      # 「전신 하랬지 클로즈업 하랬어」
            told = None
        m, is_ = _LACK.match(after) or told or _DUNNO.match(after), None
        if not m:
            is_ = _IS.match(after)      # 「왜 상반신이야 · 또 클로즈업이네」 는 나온 것을, 「이게 전신이야?」 는 안 나온 것을 나무라신 말
            if is_ and is_.group("e") in ("야", "냐", "니") and not _SORE.search(t[:a]):
                m, is_ = is_, None
        if m:
            cut.append((a, b, b + m.end(), t[a:b] + (" 샷으로" if not re.search(r"(?:샷|업)$", t[a:b]) else "으로") + ", "))
            continue
        m = is_ or _WHAT.match(after) or _CAME.match(after)
        if m and (is_ or _GRUMBLE.search(t)) and (m.re is not _CAME or _BLAME.search(re.split(r"[,.!?]", t[:a])[-1] + " " + m.group(0)) or re.match(r"[가-힣]{0,2}(?:잖|냐)", after[m.end() - 1:]) or any(k != key for _a, _b, k in marks_)):
            cut.append((a, b, b + m.end(), t[a:b] + " 말고, "))
    for a, _b, e, put in sorted(cut, reverse=True):
        t = t[:a] + put + t[e:]
    left = _hits(SHOTS, t)
    names = {k for _a, k, _x in left if k in FRAMES}
    if len(names) > 1 and not pictures_in(t):      # 나무라시는데 크기가 아직 둘이면 시키는 말이 붙은 쪽 하나로
        want = {k for _a, b, k in _marks(t) if k in names and _WANT.match(t[b:b + 20])}
        if len(want) == 1:
            t = CARRY[want.pop()] + ", " + re.sub("|".join(rx.pattern.replace("(?i)", "") for k, rx, _x in SHOTS if k in names), " ", t, flags=re.I)
    return t


def frame_in(say: str) -> str:
    """이 말씀에서 하나로 정해진 샷 크기 이름(full · half …). 없거나 여럿이면 빈 글."""
    if pictures_in(say or ""):
        return ""
    got = {k for k, _x in shots_in(meant(say)) if k in FRAMES}
    return got.pop() if len(got) == 1 else ""


CARRY = {"full": "전신샷으로", "wide": "롱샷으로", "two": "투샷으로", "knee": "니샷으로", "bust": "바스트샷으로", "half": "상반신샷으로", "close": "클로즈업으로"}


_NEAR = re.compile(r"더\s*가까이|가까이(?:서)?\s*(?:찍|그려|잡|와|가)|(?:가까이|앞으로|좀|더)\s*당겨|확대")
_TIGHT = re.compile(r"셀카|셀피|여권\s*사진|반명함|프로필\s*사진|(?<![가-힣])얼굴\s*(?:을|만)?\s*(?:하나\s*)?(?:그려|뽑|보여)|(?<![가-힣])(?:입술|눈|손|귀|발|반지)\s*(?:을|를|만)?\s*(?:그려|뽑)")


def carry(say: str, before: str = "") -> tuple:
    """(그림 도구에 넘길 말씀, 다음에 이어 갈 샷 크기). 크기를 말씀하지 않으셨으면 앞에서 말씀하신 크기를 이어 간다."""
    t = re.sub(r"\s+", " ", say or "")
    now = frame_in(t)
    if now:
        return (t if frame_in(t[:600]) == now else CARRY[now] + ", " + t), now
    m = meant(t)
    if before in ("full", "wide", "knee") and not shots_in(m) and _NEAR.search(m):      # 「더 가까이」 — 한 걸음 다가간다
        return CARRY["half"] + ", " + t, "half"
    if before in CARRY and not shots_in(m) and _TIGHT.search(m):      # 셀카 · 여권사진 · 손 그려 줘 — 이어 오던 크기와 다른 그림을 부탁하셨다
        return t, ""
    if before not in CARRY or shots_in(m) or pictures_in(t) or _CLOSER.search(m) or _PART_KO.search(m) or _ELSE_KO.search(re.sub(r"말고|클로즈업|포즈|각도|자세|동작", " ", m)) and not _NO.search(m):
        return t, before
    if any(k == before for a, b, k in _marks(m)):      # 「전신 말고」 — 이어 오던 크기를 싫다고 하셨다
        return t, ""
    return CARRY[before] + ", " + t, before


_FRAME_EN = re.compile(r"(?i)(,\s*)?\b(?:an?\s+)?(?:half[- ]?body|upper[- ]?body|waist[- ]?up|chest[- ]?up|knees?[- ]?up|(?:medium|mid)(?:[- ](?:full|long|close[- ]?up))?|three[- ]quarter(?:[- ]length)?)(?:\s+(?:shot|portrait|photo(?:graph)?|view|framing|crop|image)\b)+(?:\s+of\b)?|(,\s*)?\b(?:an?\s+)?(?:cowboy|american|bust)\s+shot\b(?!\s+glass)(?:\s+of\b)?|(,\s*)?\b(?:from the )?(?:waist|chest|knees|shoulders)[- ]up\b|(,\s*)?\b(?:half|upper)[- ]body\b|(,\s*)?\bface (?:filling|fills) the frame\b|(,\s*)?\b(?:cropped|framed) at the (?:waist|chest|knees|shoulders|thighs?)\b")


def clear_frame(prompt: str, say: str, nth: int = 0) -> str:
    """전신이라고 하셨으면 두뇌가 설명에 적은 다른 크기 말(waist-up · upper body portrait …)을 걷는다. 두 말이 같이 가면 그림이 가까운 쪽으로 끌려간다."""
    if {k for k, _x in shots_in(meant(say_for(prompt or "", say or "", nth)))} not in ({"full"}, {"wide"}, {"sit"}, {"lie"}, {"pose"}):
        return prompt
    return re.sub(r"\s{2,}", " ", _FRAME_EN.sub(" ", _CLOSE_WORDS.sub(" ", prompt or ""))).strip(" ,.") or "a person"


def shot_of(prompt: str, say: str = "", nth: int = 0) -> tuple:
    """(맨 앞에 둘 구도 문장, 얼굴 클로즈업인가, 두뇌가 적은 클로즈업을 지울까). 문장이 비면 그림 설명에 든 구도를 그대로 둔다."""
    prompt = prompt or ""
    say = meant(say_for(prompt, say or "", nth))
    said, wrote, turn, turned = shots_in(say), shots_in(prompt), sides_in(say), sides_in(prompt)
    if len(said) > 1 and any(w in said for w in wrote):      # 「전신 한 장, 얼굴 클로즈업 한 장」 — 이 장의 설명이 고른 것
        said = [w for w in wrote if w in said]
    tight = any(k == "close" for k, _l in wrote)
    drop = tight and bool(say.strip()) and not any(k == "close" for k, _l in said) and (bool(said or turn) or bool(_NO.search(say) and re.search(r"얼굴|클로즈", say)) or bool(re.search(r"클로즈|가까|물러|멀리|멀찍|얼굴만|몸도|몸까지", say)) or not _AGAIN.search(say))      # 말씀에 없거나 싫다고 하신 클로즈업
    if drop:
        wrote = [w for w in shots_in(_CLOSE_WORDS.sub(" ", prompt)) if w[0] != "close"]
    if not said and not turn and _CLOSER.search(say):      # 「얼굴을 자세히」 — 두뇌가 적은 클로즈업을 그대로 둔다
        return "", False, False
    if _PART_KO.search(say) or not said and _PART_EN.search(prompt) or _AIR.search(say) or _AIR.search(prompt):
        return "", False, False
    if not said and not turn and _ELSE_KO.search(say) and not _NO.search(say):      # 표에 없는 구도 말씀
        return "", False, False
    frame = said or [w for w in wrote if not turn or w[0] != "pose"]
    view = turn or turned
    if not frame and any(k in ("behind", "side", "back") for k, _l in view):
        frame = [next(("pose", x) for k, _r, x in SHOTS if k == "pose")]
    if not frame and not view:
        return ("" if _ELSE_EN.search(_CLOSE_WORDS.sub(" ", prompt)) else SHOT_PLAIN), False, drop
    line = ". ".join([x for _k, x in view[:2]] + [x for _k, x in frame[:1]])
    return line, bool(frame) and frame[0][0] == "close", drop


def ratio_of(say: str, prompt: str = "", nth: int = 0, count: int = 1) -> str:
    """구도에 맞는 가로세로(크기 말씀도 두뇌가 고른 값도 없을 때만). 비면 사람 3:4 · 그 밖 1:1. 한 번에 여러 구도를 뽑으면 한 크기로 그리므로 비운다."""
    got = {(shots_in(meant(say_for(prompt, say or "", nth + i))) or [("", "")])[0][0] for i in range(max(1, count))}
    return {"full": "9:16", "wide": "16:9", "two": "4:3", "lie": "4:3"}.get(got.pop(), "") if len(got) == 1 else ""


# 49판: 글로만 뽑는 영상은 주인공 칸이 없다. 사람인지 분명하지 않으면 사람 몸 이야기를 붙이지 않는다(「달리는 기차」 에 「온몸이 다 보이게」 가 붙던 것)
_BODY = re.compile(r"(?i)상반신|상체|허리|무릎|가슴|얼굴|발끝|전신|온몸|(?:달리|뛰)는\s*모습|걷|걸어|춤|스트레칭|요가|발레|물구나무|만세|\b(?:walking|dancing|kneeling)\b")      # 사람 몸 이야기 — 사람 아닌 것이 분명하면 진다
_FOLK = re.compile(r"(?i)상반신|상체|얼굴|아나운서|(?<![가-힣])기사(?=가|\s)|탄\s*사람|좀비|누군가|누가|커플|댄서|선수|요리사|아저씨|아줌마|손님|직원|의사|간호사|경찰|소방관|기사님|운전사|승무원|선생님|사장|가족|연인|노인|주인공|(?<!그림 )(?<!영상 )모델(?!\s*(?:로|을|를|은|바꿔|말고|써))|\b(?:someone|somebody|dancers?|chef|athlete|crowd|doctor|nurse|police(?:man|woman| officer)|officer|firefighter|worker|business(?:man|woman)|family|lovers|elderly|protagonist|anchor|knight|rider|zombies?|model(?!\s+(?:train|car|ship|plane|house|kit)))\b")
_NOUN = r"(?:강아지|고양이|(?<![가-힣])(?:개|말|새|곰)|토끼|사슴|나비|늑대|호랑이|사자|펭귄|공룡|돌고래|부엉이|동물|꽃잎|꽃(?!길)|기차|열차|자동차|차량|트럭|버스|오토바이|비행기|로봇|인형|나무|불꽃|파도|구름)"
# 사람 아닌 것이 주인공일 때만(「강아지랑 걷는」 · 「버스에서 내려 걷는」 · 「꽃길을 걷는」 은 사람 이야기다)
_NOT_FOLK = re.compile(_NOUN + r"(?:들)?(?:(?:이|가)\s+(?:\S+\s+)?(?=걷|걸|뛰|달리|달려|춤|앉|점프|나오|나온)|\s*(?=영상|비디오|모습|클로즈|전신|$|[,.!]))|(?<=[는은한인])\s+" + _NOUN + r"(?:들)?(?!\s*(?:에서|을|를|랑|이랑|하고|와|과|에|옆|위|안|앞|뒤|탄|타고))")
_NOBODY = re.compile(r"(?i)(?:사람|인물)(?:이|은|도|들이)?\s*(?:하나\s*)?없(?:이|는|게)|\b(?:no|without) (?:people|person|humans?)\b")
_THING = {"full": "Full shot, the whole subject in the frame", "wide": "Wide shot, seen from a distance with the place around", "two": "Two-shot, both fully in the frame", "knee": "Medium-full shot, the background visible",
          "bust": "Medium close shot, the background visible", "half": "Medium shot, the background visible", "close": "Close-up shot"}


def people_in(is_person, *texts) -> bool:
    """사람이 분명히 있나. 「사람 없이」 는 뺀다."""
    return any(is_person(_NOBODY.sub(" ", x or "")) for x in texts)


def for_video(prompt: str, say: str, person: bool = True) -> str:
    """글로만 뽑는 영상(첫 그림이 없음): 말씀하신 구도를 맨 앞에. 말씀이 없으면 손대지 않는다. 첫 그림이 있으면 그 그림의 구도가 그대로 이어진다.
    person: 말씀이나 설명에 사람이 분명히 있나. 아니면 샷 크기와 각도만."""
    say = meant(say)
    if not shots_in(say) and not sides_in(say):
        return prompt
    line, _c, drop = shot_of(prompt, say)
    both = _NOBODY.sub(" ", say + " " + prompt)
    if line and not person and not _FOLK.search(both) and (_NOT_FOLK.search(_NOBODY.sub(" ", say).strip()) or not _BODY.search(both)):
        mine = say_for(prompt, say)
        line = ". ".join([x for _k, x in sides_in(mine)][:2] + [_THING[k] for k, _x in shots_in(mine)[:1] if k in _THING])
    body = re.sub(r"\s{2,}", " ", _CLOSE_WORDS.sub(" ", prompt) if drop else prompt).strip(" ,.")
    return f"{line}. {body}" if line and not body.startswith(line) else prompt
