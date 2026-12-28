# -*- coding: utf-8 -*-
"""구도(샷 · 포즈 · 각도) 알아듣기 — 사람 그림과 글로만 뽑는 영상이 같이 쓴다.

원칙: 말씀이나 그림 설명에 구도·포즈·각도가 있으면 그것이 이긴다. 우리가 넣는 문장(무릎 위까지)은 아무 말씀이 없을 때만. 표에 없는 구도 말씀이면 두뇌가 적은 그대로 둔다.
"""
from __future__ import annotations

import re
from functools import lru_cache

_WHO = r"(?:여자|남자|여성|남성|사람|인물|소녀|소년|모습|채)"
_CUT = r"(?:\s*위(?=만(?![가-힣])|\s*사진)|\s*(?:까지|위로|위까지)\s*(?:만\s*)?(?:다\s*)?(?:나오게|나온\s*사진|찍은|나오도록|보이게|보이도록|보여|그려|찍어|잡아|잘라|으?로(?![가-힣])|만(?![가-힣])|$|[,.!]))"
SHOTS = (      # (이름, 알아보는 말, 맨 앞에 둘 문장)
    ("full", re.compile(r"(?i)(?<![대오안완사발회운충직])(?:전신|젼신|전씬|전싄)(?!주|거울|마비|운동|수영|마사지|갑옷|세계|청|에(?![가-힣])|(?:이|은|도)?\s*(?:슈트|수트|토시|타이즈|타이츠|레깅스|쫄쫄이|스타킹|보호복|방호복|작업복|래시가드|바디\s*슈트|거울|문신|타투|화상|갑옷|운동|수영복|마취|마비|마사지|피로|통증|근육|근력|건강|검진|검사|샤워|관리|땀|가려|쑤시|쑤셔|아프|아파|저리|결리|뻐근|뻣뻣|멍|안마|스캔|스캐너|엑스레이|크림|로션|제모|촬영\s*검사|욕))|(?:온몸|몸\s*전체|몸)(?:이|가)?\s*(?:다|전부|모두)?\s*(?:나오|보이)(?:게|도록|는(?!\s*(?:게|것)\s*싫))|풀\s*바디|온몸\s*(?:좀|다|그려|샷|사진)|(?<![가-힣])다리\s*좀\s*(?:보자|보여)|발\s*끝까지|발까지\s*다?\s*(?:(?:나오|보이)(?:게|도록)|나와야|보여야)|머리(?:부터|에서)\s*발까지|몸\s*전체(?:를|로|가)?\s*(?:다\s*)?(?:그려|찍어|뽑아|사진|샷)|(?<![가-힣])전\s신\s*(?:샷|사진)|정신\s*샷|(?:풀|플|전체)\s*샷|\bfull[- ]?(?:body|length|shot)\b|\bhead[- ]to[- ]toe\b"), "Full-body shot, the whole figure from head to toe in the frame"),
    ("wide", re.compile(r"(?i)멀리서\s*(?:본|보이|찍은|찍어|바라본|잡은|잡아|그려|다시|$|[,.])|멀리\s*(?:보이는|있는)\s*" + _WHO + r"|먼\s*샷|원경|(?:와이드|롱|익스트림\s*롱)\s*샷|\b(?:wide|(?:extreme )?long|establishing) shot\b|\bseen from (?:a|the) distance\b|\bfrom afar\b"), "Wide shot, the person seen from a distance with the place around them"),
    ("two", re.compile(r"(?i)투\s*샷|두\s*사람(?:이|을)?\s*다\s*(?:나오|보이)(?:게|도록)|\btwo[- ]shot\b"), "Two-shot, both people fully in the frame"),
    ("knee", re.compile(r"(?i)무릎(?:\s*위)?" + _CUT + r"|(?<![가-힣])(?:니|무릎|미디엄\s*풀|미디움\s*풀|카우보이|아메리칸)\s*샷|\bknees? up\b|\b(?:cowboy|american|medium[- ]full) shot\b"), "Medium-full shot from the knees up, the background visible"),
    ("bust", re.compile(r"(?i)(?:바스트|버스트)\s*샷|가슴(?:\s*위)?" + _CUT + r"|\bbust shot\b|\bchest[- ]?up\b"), "Chest-up shot, the background visible"),
    ("half", re.compile(r"(?i)상반신|상체\s*(?:만|까지|샷|위주|가?\s*(?:나오|보이)게)|(?:미들|미드|미디엄|미디움|허리|웨이스트)\s*(?:샷|(?:클로즈|크로즈|클로스)\s*(?:업|엎))|허리(?:\s*위)?" + _CUT + r"|\bupper[- ]?body\b|\bwaist[- ]?up\b|\bmedium (?:shot|close[- ]?up)\b"), "Upper-body shot from the waist up, the background visible"),
    ("close", re.compile(r"(?i)(?<!상반신 )(?<!상반신)(?<!미디엄 )(?<!미디움 )(?<!미들 )(?:클로즈|크로즈|클로스|클로우즈|클로드)\s*(?:업|엎|압)|얼굴(?:을|이)?\s*(?:아주\s*)?(?:가까이|가까이서|크게|꽉\s*차게)\s*(?:나오게|나온\s*사진|찍은|보이게|그려|잡아|찍어|$)|얼굴만\s*(?:크게\s*)?(?:나오게|보이게|그려|찍은|$)|얼굴\s*(?:위주|사진|샷|확대)|얼굴을?\s*(?:확대|크게\s*해)|증명\s*사진|(?<!medium )\bclose[- ]?up\b(?!\s+to\b)|\bhead[- ]?shot\b"), "Close-up of the face"),
    ("sit", re.compile(r"(?i)(?<!쪼그려 )(?<!쭈그려 )앉은(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|(?<!쪼그려 )앉아\s*있는(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|(?<!쪼그려 )앉아(?:서|\s)|앉힌|앉게|\b(?:sitting|seated)\b"), "The whole seated pose in the frame, the background visible"),
    ("lie", re.compile(r"(?i)(?:누운|엎드린)(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|(?:누워|엎드려)\s*있는(?!\s*(?:고양이|강아지|개(?![가-힣])|새(?![가-힣])|곰|토끼|인형|비둘기|까치|말(?![가-힣])|옆|키|자리))|누워(?:서|\s)|엎드려서|\b(?:lying down|reclining)\b"), "The whole lying pose in the frame, the background visible"),
    # 포즈만 말씀하시면 다리가 잘리지 않게 온몸이 다 들어오는 구도로
    ("pose", re.compile(r"(?i)걷(?:는|고|기|다가)|걸어\s*(?:가|오|다니|나오)|뛰(?:는|어\s*(?:가|오|다니|오르|내리)|고\s*있)|달리(?:는|기|며|고\s*있)|달려\s*(?:가|오)|춤(?:추|을|\s)|점프(?!\s*(?:수트|슈트))|무릎\s*꿇|쪼그|쭈그|웅크|기대어|기댄|기대\s*(?:서|선|앉)|스트레칭|요가|발레|발차기|물구나무|만세"
                        r"|\b(?:walking|running(?!\s+shoes)|dancing|jumping|leaping|kneeling|squatting|crouching|leaning|stretching)\b"), "Full-length view of the whole pose, head to toe in the frame"),
)
# 구도 말 바로 뒤에 붙은 「말고 · 빼고 · 아니라」 — 「클로즈업 안경 없이」 처럼 다른 것을 빼라는 말은 아니다
_AT_ONCE = re.compile(r"[가-힣]{0,3}\s*(?:(?:사진|모습|샷|그림|구도|느낌|포즈)\S{0,2}\s*)?(?:(?:크게|나오|보이|그리|그렸|하|했|찍|잡|만들|되|이제|좀|더|너무|제발|절대)\S{0,3}?\s*){0,3}"
                      r"(?:말고|말구|말아|빼|아니|싫|금지|그만|별로|대신|보다|지겨|지겹|질렸|됐|지\s*(?:는\s*|도\s*)?(?:말|마(?![가-힣])|않)|안\s*(?:해|했|되|돼|나오|보이|좋)|못\s*(?:쓰|하)|필요\s*\S{0,2}\s*없|나왔잖|이?잖아)")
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
_NO = re.compile(r"말고|말구|말아|싫|금지|대신|보다|별로|그만|됐고|됐어|빼고|아니|없이|않|지\s*마|안\s*(?:되|돼|나오|보이|좋)|필요\s*\S{0,2}\s*없|잖아|지겨|지겹|질렸|빼\s|안\s*(?:해|했)|너무|자꾸|왜(?![가-힣])|\b(?:not|no|without|avoid)\b")
_PARTS = r"(?<![가-힣])(?:손|손톱|손가락|발|발목|눈|눈동자|귀|입|입술|코|목|어깨|팔|등|허벅지|문신|다리|머리카락|신발|구두|반지|목걸이|귀걸이|시계|가방|꽃|옷|단추|음식|제품|접시|컵|고양이|강아지)"
_PART_KO = re.compile(_PARTS + r"(?:을|를|만|의)?\s*(?:클로즈|크로즈|클로스)\s*(?:업|엎)")
_PART_EN = re.compile(r"(?i)\bclose[- ]?up\b(?:\s+(?:shot|portrait|photo|view))*\s+of\s+(?!(?:[\w-]+\s+){0,3}(?:woman|man|girl|boy|person|lady|model|face|people|couple)\b(?!'s))(?![^,.]*\bface\b)(?:[\w'-]+\s+){0,4}?(?:hands?|foot|feet|eyes?|ears?|lips|mouth|fingers?|ring|shoes?|legs?|neck|back|nails?|necklace|earrings?|wrist|watch|product|flowers?)\b")
_STAND = re.compile(r"서\s*있|서서|(?<![가-힣])선\s|\bstanding\b")
_AIR = re.compile(r"(?i)하늘에서\s*(?:본|내려다)|드론\s*(?:샷|으로|촬영|사진)|항공\s*(?:샷|촬영|사진)|\b(?:aerial|drone) (?:shot|view|photo)")
_CLOSE_WORDS = re.compile(r"(?i)(,\s*)?\b(?:an?\s+)?(?:extreme\s+|tight\s+|medium\s+)?(?:close[- ]?up(?!\s+to\b)|head[- ]?shot)(?:\s+(?:shot|portrait|photo(?:graph(?:y|s)?|s)?|view|picture|image|face)\b)*(?:\s+of\b)?")
_AGAIN = re.compile(r"다시|한\s*장\s*더|하나\s*더|한\s*번\s*더|그대로|똑같이|이어서|(?:방금|아까)\s*(?:그\s*)?(?:그림|거|것)")      # 앞 그림에 이어 그리는 말씀


_CLOSER = re.compile(r"(?:얼굴|표정|이목구비|눈썹|(?<![가-힣])눈(?!\s*(?:오|내리|이\s*(?:오|내리)|덮|쌓))|입술|(?<![가-힣])(?:입(?!은|고|힌)|코|손(?!에))|주름살|피부|화장(?!한|하고)|귀걸이|목걸이|머리카락|머릿결)[^,.!?]{0,12}?자세(?:히|하게)")
_CUTOFF = r"(?:(?:안|못)\s*(?:나오|나와|나왔|보이|보여)(?!\S{0,3}(?:게|도록|면)|\S{0,2}도\s*(?:돼|되|상관|괜))|(?:잘|짤)(?:렸|랐|려(?!도)|리(?!게)|린\s*(?:거|그림|사진)|라(?!\s*(?:줘|주)))|어디(?:\s*갔|야|\s*있)|없(?:잖|네|냐|어(?![가-힣])))"
_NOPE = r"(?!\S*지\s*(?:는\s*)?(?:않|말|마))"
# 크기 이름 대신 몸으로 하신 말씀 → 그 크기로 읽는다(55a판 표에 하체 · 무릎 밑을 보탬)
_BODILY = (
    (re.compile(r"(?:머리부터\s*)?(?<![가-힣])(?:(?:발\s*끝|발|다리|구두|신발|하이힐|온몸)까지|몸(?:통)?까지\s*(?:다|전부|쫙))\s*(?:(?:다|전부|좀|쫙|제대로)\s*)*(?:나오|나와|나온|보이|보여|담|넣|잡)" + _NOPE + r"\S*"), "전신샷으로, "),
    (re.compile(r"(?<![가-힣])(?:두\s*|양\s*)?(?:발끝|발목|발|다리|종아리|무릎\s*(?:밑|아래)|하체|하반신|몸)(?:이|가|은|는|를|도|까지|까지도)?\s*(?:(?:왜|자꾸|또|다|계속|하나도|전혀)\s*){0,2}" + _CUTOFF + r"\S*(?:\s*(?:하|되)?지?\s*(?:마|말아|않게)\S*)?|(?<![가-힣])다리\s*잘리게\s*하지\s*\S+"), "전신이라니까, "),
    (re.compile(r"(?:(?<=^)|(?<=[,.!?] )|(?<=몸 )|(?<=사람 )|(?<=거 )|(?<=여자 )|(?<=남자 )|(?<=모습 ))전체(?:가|를)?\s*다?\s*(?:보이|나오)(?:게|도록)"), "전신샷으로, "),
    (re.compile(r"(?:뒤로\s*)?(?:좀\s*)?물러(?:나|서)(?:서)?(?![는은])(?!\s*있)"), "전신샷으로, "),
    (re.compile(r"(?:(?<=^)|(?<=[,.!?] )|(?<=말고 )|(?<=이제 )|(?<=그냥 )|(?<=또야 )|(?<=뭐야 ))얼굴(?:(?:만|로)\s*(?:해(?![가-힣])|해\s*(?:줘|주)|가자)|\s*크게\s*(?:하|해)\S*|로\s*(?:바꿔|다시|그려|뽑)|(?<=말고 얼굴)(?:로|만)?(?=\s*(?:$|[,.!])))"), "클로즈업으로, "),
)
_NAMES = (("전신", 1), ("상반신", 2), ("클로즈업", 2), ("바스트", 2))
_NEAR_NAME = re.compile(r"(?<![가-힣])([가-힣]{2,4}?)(?=\s?(?:샷|샸|셧|삿|쌋|샥)(?!건))")
_KNOWN = re.compile(r"인생|감성|셀카|전시|화보|풀|롱|투|원|니|무릎|허리|미들|미드|미디")


def _jamo(t: str) -> list:
    return [x for c in t for n in [ord(c) - 0xAC00] for x in (n // 588, 100 + n % 588 // 28, 200 + n % 28)]


def _spell(m) -> str:
    """샷 앞 말의 오타 — 자모 하나둘만 다르면 그 구도(「전싱샷 · 즌신샷」)."""
    w = m.group(1)
    if _KNOWN.match(w):
        return w
    return next((n for n, far in _NAMES if len(n) == len(w) and n != w and sum(a != b for a, b in zip(_jamo(n), _jamo(w))) <= far), w)


@lru_cache(64)
def plain(t: str) -> str:
    """빈칸을 하나로 · 샷 이름 오타 · 몸으로 하신 말씀을 크기 이름으로."""
    t = re.sub(r"\s+", " ", t or "")
    if not re.search(r"[가-힣]", t):
        return t
    t = _NEAR_NAME.sub(_spell, t)
    for rx, put in _BODILY:
        t = rx.sub(put, t)
    return t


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


# ---------------- 56판: 바라시는 구도와 나무라시는 구도 가려 듣기 ----------------
# 「전신샷을 그리라는데 왜 클로즈업만 나와?」 — 바라시는 것은 전신, 나무라시는 것은 클로즈업이다. 구도 말마다 바로 뒤(와 바로 앞)의 말로 가린다.
_J = r"\s*(?:샷|사진|컷|그림|모습|구도|버전)?\s*(?:(?:만|밖에|이|가|은|는|을|를|도|으?로|좀|까지)\s*){0,2}"
_MID = r"(?:(?:왜|자꾸|계속|또|맨날|매번|하나도|한\s*번도|전혀|제대로|도대체|대체|아직도?|절대|다|이렇게|여전히|잘|끝까지|이제|굳이|더|안)\s+|(?:왜|자꾸|계속|또|다)){0,3}\s*"
# 바라시는데 안 나온다는 말씀. 「안 나오게 · 안 나와도 돼 · 안 나왔으면」 은 빼 달라는 말씀이라 여기 넣지 않는다
_LACK = re.compile(_J + _MID + r"(?:(?:안|못)\s*(?:나오|나와|나왔|나옴|나온|나옵|보이|보여|보임|그려|그리|그렸|그린|찍|뽑|만들|담|잡)(?!\S{0,3}(?:게(?![가-힣])|도록|으?면)|\S{0,2}도\s*(?:돼|되|된|됨|됩|좋|상관|괜)|는\s*(?:걸로|거로|것으로|구도|쪽|그림|사진))"
                   r"|(?:나오|보이|그리|그려지|되|잡히)지\s*(?:를|도|가)?\s*않(?!\S{0,2}(?:게|도록|으?면)|고)"
                   r"|(?:그리|하|뽑|찍|만들|나오)면\s*(?:되|돼|됩)|없(?:잖|네|어(?!도)|냐|는데)|어디(?:\s*(?:갔|있)|\?)|언제\s*(?:나|그|돼|되)|빠졌|빠뜨|빼\s*먹|(?:짤|잘)(?:렸|려(?!도)|리(?!게))|나와야|보여야|나오라|(?:이)?어야\s*(?:지|한|하|돼|되)|여야\s*(?:지|한|하|돼|되)|(?:뭔지\s*)?(?:몰라|모르(?:냐|니|나|네)))"
                   r"|\s*(?:샷|사진)?\s*(?:이|가|으?로|로|으로는)?\s*(?:(?:왜|자꾸|계속|또|아직도?)\s*)*안\s*(?:되|돼|됐|됨)(?=네|잖|냐|나(?!오)|는데|는\s*거|니|어\s*\?|\?|ㅠ|ㅜ)"
                   r"|\s*(?:샷|사진)?\s*(?:이|가)?\s*(?:아니|아닌)(?=잖|네|야(?![가-힣])|냐|데|거든|었|ㅠ|면)"
                   r"|\s*(?:샷|사진)?\s*말고(?:는|\s*딴|\s*다른)\s*\S{0,6}\s*(?:싫|필요\s*없|안\s*(?:돼|되|받)|그리지|하지|보내지|주지)")
_NEEDLESS = re.compile(_J + _MID + r"(?:(?:안|못)\s*\S{1,4}도\s*(?:돼|되|된|됨|됩|좋|상관|괜)|(?:안|못)\s*\S{1,3}면\s*(?:좋|해|한|싶)|나중에|다음에|제외|생략|삭제|패스|질리|안\s*바라|아닌\s*(?:걸|거|것|쪽)|(?:하|그리|그러|찍|뽑)지\s*(?:좀\s*)?마(?:라|세|요|십)|(?:그린|나온)\s*(?:거|것|그림)?\s*(?:좀\s*|다\s*)?지[워우]|피해\s*(?:줘|주)|피하고|없애|안\s*(?:할래|할게|볼래|원해))|\s*(?:샷|사진)?\s*(?:은|는)\s*(?:부담|답답|지루|식상|심심|재미\s*없)|\s*(?:샷|사진)?\s*(?:은|는)\s*너무(?!\s*(?:좋|예|이쁘|멋))")      # 「전신은 안 나와도 돼」
# 이미 하신 말씀을 되짚으실 때(「전신이라고 · 전신 그리라는데 · 전신 달라니까」)
_TOLD = re.compile(r"(?P<gap>(?:(?!아니|말고|말라|말랬|싫|그만|빼|안\s|못\s|지겨|질리|나왔|나온|나오|나와|했으면)[^,.!?\n]){0,14}?)(?:라는데|라니까|라니깐|라고|래도|랬|라며|라면서|달라|달랬|달래|다니까|다고|자고|자니까|라\s*했|주문|부탁|말했|말씀|얘기했|이야기했|원했|원해|원한|시켰)")
_TOLD_NOT = re.compile(r"(?:고(?:는)?)?\s*(?:하|그러|말하)?지\s*(?:는\s*|좀\s*)?(?:마|말)|(?:냐|니(?!까)|어(?![가-힣]))|(?:고(?:는)?)?\s*(?:내가\s*|누가\s*)?(?:한\s*적|언제|안\s*했|하지\s*않|했(?:냐|니|나(?![가-힣])|어\s*\?)|그랬(?:냐|니|어\s*\?))")
_SAID_SO = re.compile(r"(?:고(?:는)?)?\s*(?:내가\s*|분명히?\s*|아까\s*)?(?:말|얘기)?\s*(?:안\s*(?:했|그랬|하)\S{0,3}|(?:하지|그러지)\s*않았\S{0,3})\s*\?")      # 「내가 전신이라고 안 했어?」 — 했다는 말씀이다
# 나온 것을 이르는 말. 「나오게 · 나왔으면 · 그려 줘」 는 부탁이라 뺀다
_CAME = re.compile(_J + _MID + r"(?:나와(?!야|\s*(?:줘|주))|나오(?!게|도록|면|라)|나왔(?!으면)|나옴|나옵|나온\s*(?:거|건|다)|보이(?!게|도록|면)|보여(?!\s*(?:줘|주|야|달))|이야(?![가-힣])|야(?![가-힣])|이?냐(?![가-힣])|이?네(?![가-힣])|이?잖|이지(?!만)|이니(?![가-힣])|라니(?!까|깐)|그렸(?!으면)|그려\s*(?:놨|놓|대|댔|졌|지|버|주(?:네|냐|니|잖|는데|더))|그려져|그리(?:냐|니(?!까)|네|는\s*(?:거|건|데)|고\s*있)|뽑(?:았(?!으면)|네|냐|혀)|만들(?:었(?!으면)|어\s*놨)|(?:그려|만들어|보내|뽑아)\s*줬(?!으면)|왔(?!으면)|줬|주(?:냐|네|잖)|됐(?!고)|돼\s*(?:버|있)|되(?:냐|네|잖)|뜨|떴|했(?!으면|는데)|하(?:냐|네|고\s*있)|투성|천지|뿐)")
_CROSS_B = re.compile(r"(?:왜|자꾸|계속|또|맨날|매번|이번에도|여전히|아직도?|대체|언제까지|무슨|웬)(?![가-힣])|아니라|아니고|대신|안\s*(?:나|그|보)|못\s*(?:나|그)|라는데|라니까|라고|랬|달라|달랬|는데")
_CROSS_A = re.compile(r"왜(?![가-힣])|자꾸|계속|맨날|매번|또(?![가-힣])|이?잖|이?냐(?![가-힣])|투성|천지|밖에|(?:^|\s)만(?![가-힣])|라니(?!까|깐)|지겹")
_WHY_B = re.compile(r"(?:(?<![가-힣])왜|자꾸|누가)\s*(?:(?:자꾸|계속|맨날|또|다|이렇게|맘대로|마음대로|멋대로|(?:한|두)\s*장은|얼굴)\s*){0,3}$")
_ASK_A = re.compile(_J + r"(?:(?:다시|빨리|얼른|제발|한\s*장(?:만)?|하나(?:만)?|크게|예쁘게|제대로)\s*){0,3}(?:(?:그려|뽑아|만들어|찍어|보내|바꿔|보여|해)\s*(?:줘(?!\s*\?)|주세|주라|주면|주고|주시|봐|달|드|라)|그려(?:[,.!~]|$)|부탁)")
_REFER = re.compile(r"\s*(?:을|를|은|는|이|가|으로|로|한\s*장|도|이랑|랑)?\s*(?:\S{1,6}\s+)?(?:보고|보면서|참고|참조|첨부|올린|올렸|올릴|넣었|넣은|줄게|줬|드릴|보낼|보냈|바탕|토대|기준|쓰고|써서|이용|활용|처럼|대로)")      # 「얼굴 사진 참고해서」 — 넣으신 사진 이야기지 구도가 아니다
_REFER_B = re.compile(r"(?:이|그|첨부한|올린|보낸|넣은|드린|준)\s*(?:여자|남자)?\s*$")
_FACE_PIC = re.compile(r"얼굴\s*사진")
# 나온 것을 가리켜 나무라시는 말(「클로즈업이 뭐야 · 또야 · 누가 해달래 · 치우고」)
_WHAT = re.compile(_J + r"(?:(?:대체|도대체|이게)\s*)?(?:뭐(?:야|냐|니|예요)|뭔데|또(?:야|냐|네)|누가\s*\S*\s*(?:달래|달랬|시켰|하래|그리래)|치우|왔(?:네|어|는데|잖))")
# 「이게 무슨 전신이야」 — 전신이 아니라고 나무라시는 말
_THIS_B = re.compile(r"(?:(?:이게|이거|이건|이것이|저게|그게|어디가|뭐가|이런\s*게)(?:\s*(?:무슨|대체|도대체|어딜\s*봐서))?|무슨|이지)\s*$")
_THIS_A = re.compile(r"\s*(?:샷|사진|그림)?\s*(?:이)?(?:야|냐|니|라고\s*\?|에요|예요)(?![가-힣])")
# 구도 이름이 아니어도 나온 것을 이르는 말 — 「전신이 아니고 얼굴만 나와 · 전신 말고 왜 이래」
_CAME_ANY = re.compile(r"나와(?!야|\s*(?:줘|주|도))|나오(?!게|도록|면|라)|나왔(?!으면)|나옴|왜\s*(?:이래|이러|그래|이렇|이런|이\s*모양)|이모양|(?:그렸|그려놨|그려\s*놨|줬|보여|있(?:네|어|잖|냐|는데)|이잖|잖아|이네|뭐야|이냐)(?!으면)")
_PUT = re.compile(_J + r"(?:(?:샷|사진)?\s*(?:으)?로(?![가-힣])|하자|가자|해(?!달|놓|놨)|그려|그리자|뽑아|좀|부탁)")
_ASK_ANY = re.compile(r"(?:그려|뽑아|만들어|찍어|바꿔|보내|해)\s*(?:줘|주세|주라|봐|달)|(?:나오|보이)(?:게|도록)|부탁")


_NEXT = re.compile(r"이번엔|이번에|이제|나왔|봤|받았|에서\s*$|좋은데|좋네|마음에")      # 두 구도 사이의 이 말 — 앞의 것은 이미 나온 그림 이야기


def _judge(t: str, raw: bool = False) -> list:
    return [list(x) for x in _judged(t, raw)]


@lru_cache(64)
def _judged(t: str, raw: bool) -> tuple:
    """크기 말마다 [(자리, 이름, 문장, 뜻)]. 뜻: want(바라시는데 안 나온다 · 이미 말씀하셨다) · ok(그냥 부탁) · bad(나온 것을 나무라심) · no(말고 · 싫어).
    raw = 이어 가기에서 쓸 때: 부탁 말이 붙은 것(ask)과 나온 것 이야기(came)를 뭉뚱그리지 않는다."""
    spans = []
    for key, rx, line in SHOTS:
        if key not in FRAMES or key == "close" and (_PART_KO.search(t) or _PART_EN.search(t)):
            continue
        spans += [[m.start(), m.end(), key, line, m.group(0)] for m in rx.finditer(t)]
    spans.sort()
    out = []
    for i, (a, b, key, line, word) in enumerate(spans):
        rest = re.split(r"[.!\n]|(?<=\?)", t[b:b + 80])[0]                    # 이 문장의 끝까지
        after = rest[:max(0, spans[i + 1][0] - b)] if i + 1 < len(spans) else rest      # 다음 구도 말 앞까지
        after, near_ = after[:40], re.split(r"[,?]|줘|주세요", after[:16])[0]
        before = re.split(r"[.!?\n]", t[spans[i - 1][1] if i else 0:a])[-1][-30:]
        if re.search(r"(?i)\b(?:no|not|without|avoid)\s+(?:an?\s+)?(?:\w+\s+)?$", t[:a]):
            kind = "no"
        elif _FACE_PIC.fullmatch(word) and (_REFER.match(after) or _REFER_B.search(before)):
            continue
        else:
            told, lack, came, ask = _TOLD.match(after), _LACK.match(after), _CAME.match(after), _ASK_A.match(after)
            only, why = bool(re.search(r"만$", word)), _WHY_B.search(before)
            if re.match(r"\s*(?:샷|사진)?\s*밖에\s*(?:안|못|없)", after):      # 「상반신밖에 안 보이는데」
                kind = "bad"
            elif _NEEDLESS.match(after):
                kind = "no"
            elif lack or came and re.search(r"언제(?:쯤|나|면)?\s*$", before) or _THIS_B.search(before) and _THIS_A.match(after) and not re.search(r"또|맨날|자꾸|왜", before):
                kind = "want"
            elif re.match(_J + r"인?\s*줄\s*알았", after):      # 「전신인 줄 알았더니 상반신이네」
                kind = "want"
            elif told and _SAID_SO.match(after[told.end():]):
                kind = "want"
            elif told and _TOLD_NOT.match(after[told.end():]) or told and re.search(r"누가|언제", before[-8:]):
                kind = "bad"
            elif told and not re.search(r"그리지|하지", told.group("gap")):
                kind = "want"
            elif _WHAT.match(after):
                kind = "bad"
            elif (m := _AT_ONCE.match(after if came and not _AT_ONCE.match(near_) and "?" not in after else near_)) and not (came and re.search(r"이?잖아$", m.group(0))):
                off, turn_ = after[m.end():] + rest[len(after):], re.search(r"대신|아니|보다", m.group(0))
                said_ = turn_ and (why or re.search(r"왜(?![가-힣])", off)) or (turn_ or "말고" in m.group(0)) and _CAME_ANY.search(off)      # 「전신이 아니고 · 전신 말고」 뒤에 나온 것 이야기가 오면 바뀌어 나왔다는 말씀이다
                kind = "want" if said_ and not _ASK_ANY.search(off) else "swap" if turn_ else "no"
            elif ask and not (why and ("만" in after[:4] or re.search(r"그려[,.!~]?$", ask.group(0)))):
                kind = "ask"
            elif came and (only or _CROSS_A.search(after[:came.end() + 2]) or _CROSS_B.search(before)) or why:
                kind = "bad"
            else:
                kind = "came" if came else "ask" if _PUT.match(after) and not re.search(r"(?:계속|맨날|또)\s*$", before) else "ok"
        out.append([a, key, line, kind])
    if any(x[3] == "bad" for x in out):      # 「전신이 아니라 클로즈업이 나와」 — 바꿔 달라는 말이 아니라 바뀌어 나왔다는 말씀
        out = [[a, k, x, "want" if w == "swap" else w] for a, k, x, w in out]
    if any(x[3] == "want" for x in out):      # 바라시는 것이 따로 있으면, 부탁 말이 붙지 않은 다른 크기는 나온 것 이야기다
        mine = {k for _a, k, _x, w in out if w == "want"}
        if re.search(r"(?<![가-힣])왜(?![가-힣])", t) and not _ASK_ANY.search(t):      # 「왜 클로즈업 달랬는데 전신을 그려」
            out = [[a, k, x, "ok" if w == "ask" and k not in mine and re.match(_J + r"그려\s*(?:$|[,.?])", t[a:].split(" ", 1)[-1] if " " in t[a:] else "") else w] for a, k, x, w in out]
        out = [[a, k, x, "bad" if w in ("came", "ok") and k not in mine else w] for a, k, x, w in out]
    if raw:
        return tuple(sorted(out))
    return tuple(sorted([a, k, x, {"came": "ok", "swap": "no"}.get(w, w)] for a, k, x, w in out))


def blamed(t: str) -> set:
    """나무라시거나 싫다고 하신 크기 말. 같은 말씀에서 바라시기도 한 것은 뺀다."""
    got = _judge(plain(t))
    return {k for _a, k, _x, w in got if w in ("bad", "no")} - {k for _a, k, _x, w in got if w in ("ok", "ask", "want")}


def shots_in(t: str) -> list:
    """글에 든 구도들 [(이름, 문장)], 표의 차례대로. 싫다 · 나무라시는 것은 뺀다. 싫다는 말이 어딘가에 있거나 이미 하신 말씀을 되짚으시면 맨 나중에 바라신 구도 하나만."""
    t = plain(t)
    told = [x for x in _judge(t) if x[3] in ("ok", "ask", "want")]
    if told:      # 「전신으로 앉은 · 롱샷으로 걷는」 — 크기를 말씀하셨으면 그것이 먼저
        last = {k: (a, k, x) for a, k, x, _w in told}      # 같은 말을 거듭하셨으면 나중 자리
        if "full" in last:
            last.pop("wide", None)      # 「전신으로 멀리서」 는 전신
        got = [last[k] for k in FRAMES if k in last]
        if len(got) > 1 and (_NO.search(t) or any(x[3] == "want" for x in told) or _NEXT.search(t[min(got)[0]:max(got)[0]]) or re.search(r"(?:지금|현재|이거|이건)\s*(?:얼굴\s*)?$", t[:min(got)[0]])):
            got = [max(got)]
        asked = {k for _a, k, _x, w in told if w == "ask"}
        if len(got) > 1 and len(asked) == 1 and not pictures_in(t):      # 부탁 말이 붙은 크기가 하나뿐이고 다른 것과 이어진 말이 아니면 그것(「클로즈업 병 걸렸냐 전신 그려」)
            spots = sorted(got)
            ends = {a: max(m.end() for _k, rx, _l in SHOTS if _k == k for m in rx.finditer(t) if m.start() == a) for a, k, _x in spots}
            if not all(_glued(t[ends[a[0]]:b[0]]) for a, b in zip(spots, spots[1:])):
                got = [x for x in got if x[1] in asked]
        return [(k, x) for _a, k, x in got]
    got = [x for x in _hits(SHOTS, t) if x[1] not in FRAMES]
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


def shot_of(prompt: str, say: str = "", nth: int = 0, keep: str = "") -> tuple:
    """(맨 앞에 둘 구도 문장, 얼굴 클로즈업인가, 두뇌가 적은 클로즈업을 지울까). 문장이 비면 그림 설명에 든 구도를 그대로 둔다.
    keep = 앞에서 말씀하신 구도 이름(앱만 넣는 칸) — 이번 말씀에 새 구도가 없으면 이어 간다."""
    prompt = prompt or ""
    say = say_for(prompt, say or "", nth)
    said, wrote, turn, turned = kept(say, keep) or shots_in(say), shots_in(prompt), sides_in(say), sides_in(prompt)
    off = blamed(say)
    wrote = [w for w in wrote if w[0] not in off or w[0] == "close"]      # 싫다고 하신 크기를 두뇌가 적어도 받지 않는다(클로즈업은 아래에서 글까지 지운다)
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


# ---------------- 56판: 한번 말씀하신 구도 이어 가기 ----------------
_LAST = {"full", "knee", "bust", "half"}      # 다른 구도를 말씀하실 때까지. 클로즈업 · 먼 샷은 「다시 · 한 장 더」 때만(새 그림마다 얼굴만 나오지 않게), 두 사람 샷은 잇지 않는다
_FREE_SHOT = re.compile(r"(?:구도|샷|앵글)\S{0,2}\s*(?:네가\s*|너가\s*|좀\s*|그냥\s*)?(?:알아서|마음대로|맘대로|자유|정해|골라|고르|맡길|맡겨|편한|상관\s*없|아무|신경\s*쓰지|바꿔|바꾸|다르게|달리)|(?:알아서|마음대로|맘대로|아무|다른|새로운|딴|색다른)\s*(?:구도|샷|앵글)")
_OTHER_SHOT = re.compile(r"(?i)오버\s*(?:더\s*)?숄더|(?:1|일)\s*인칭|\bpov\b|셀카|셀피|증명\s*사진|프로필\s*사진|\bover[- ]the[- ]shoulder\b|\bselfie\b")
# 더 다가가라는 말씀 — 전신에서 한 걸음(「더 가까이」 상반신, 「얼굴 더 크게」 얼굴)
_NEARER = re.compile(r"(?<!너무 )(?<!왜 )(?<!이렇게 )(?:더\s*가까이|가까이(?:서)?\s*(?:찍|그려|잡|와|가|해|로|부탁|$)|(?:가까이|앞으로|좀|더)\s*당겨|확대\s*(?:해|좀)|줌\s*인|얼굴\s*(?:을|이)?\s*(?:좀\s*)?더\s*(?:크게|가까이))(?!\S*\s*(?:말고|말아|마(?![가-힣])|나왔|나오잖))")
# 이어 오던 크기와 다른 한 장을 부탁하시는 말(여권 사진 · 손 그려 줘) — 그 그림 뒤로는 잇지 않는다
_ONCE = re.compile(r"셀카|셀피|여권\s*사진|반명함|증명\s*사진|프로필\s*사진|(?<![가-힣])얼굴\s*(?:을|만)?\s*(?:하나\s*)?(?:그려|뽑|보여)|(?<![가-힣])(?:입술|눈|손|귀|발|반지)\s*(?:을|를|만)?\s*(?:그려|뽑)")


def frame_in(t: str) -> str:
    """이 말씀이 정한 크기 하나. 장마다 다르면 빈 글."""
    got = [k for k, _x in shots_in(t) if k in FRAMES]
    return got[0] if len(got) == 1 else ""


# 나온 그림을 두고 하시는 말 · 되묻는 말 · 나무라시는 말의 표시
_ABOUT = re.compile(r"\?|(?<![가-힣])(?:왜|또|자꾸|계속|맨날|매번|어째서?|도대체|대체|무슨|웬|이게|이거|이건|이것|저게|어디가)(?![가-힣])|알았(?:더니|는데|어|지)|더니|잖|인데|라며|라면서|[가-힣](?:네|냐|니|구나|군|구만|더라)(?=\s*(?:$|[,.!~ㅋㅠㅜ])|\s+(?:다시|그려|한\s*장))|밖에|뭐야|뭔데|나왔(?!으면)|(?:보이|나오)는데|나온\s*(?:거|건)|나오(?:네|는데|고)|됐네|되어\s*버|돼\s*버|안\s*(?:했|그랬)|못\s*(?:알아|들)|이상")
_TURN = re.compile(_J + r"(?:(?:더\s*)?(?:좋겠|낫겠|어때|어떨까)|(?:이제|그냥|다시|좀|한\s*번)\s*){0,2}(?:(?:으)?로(?![가-힣])\s*(?:(?:다시|좀|한\s*장|이제)\s*){0,2}(?:해|그려|바꿔|바꾸|가자|하자|부탁|뽑|찍|만들|보내|줘|주세|고쳐|수정|변경|$|[,.!])|(?:그려|뽑아|만들어|찍어|보내|보여|바꿔)\s*(?:줘|주|봐|달|라|$|[,.!])|(?:하자|가자|부탁|줘(?![가-힣])))")      # 크기 말 바로 뒤의 시키시는 말
_ENOUGH = re.compile(r"(?:샷|사진|그림|구도)?\s*(?:(?:만|뿐)(?![가-힣])(?!\s*(?:그려|뽑|해|줘|있으면|나오게))|투성|천지|또야|(?:은|는|이|도)?\s*(?:이제\s*)?(?:지겨|지겹|질[려렸리]|싫|그만|됐고|됐어|별로(?!\s*\S*(?:안|좋|예|네))|필요\s*없|말고|말구|빼|금지))")      # 이어 오던 크기를 이제 그만하라는 말씀

_IS_IT = re.compile(r"(?:샷|사진|그림|구도)?\s*(?:이|가)?\s*(?:아니(?:야|냐|에요|예요|지|잖|네)|맞(?:아|지|나|냐)|(?:이)?야(?=\s*\?)|(?:이)?(?:냐|니|네)(?![가-힣])|인\s*(?:거|가|데)|인가|(?:이)?예요(?=\s*\?))")      # 「이거 상반신 아니야?」 — 나온 그림을 두고 되묻는 말씀이지 바꾸라는 말씀이 아니다


@lru_cache(256)
def decide(t: str, keep: str) -> str:
    """이어 오던 구도(keep)를 이 말씀이 어떻게 하나: keep = 그대로 · free = 놓음 · 그 밖은 새 크기 이름.
    원칙: 분명히 바꾸시거나 거절하신 때만 풀린다. 나온 그림을 두고 하시는 말 · 되묻는 말 · 헷갈리는 말은 모두 지키는 쪽."""
    t = str(t or "")
    q = plain(t)
    about, got = bool(_ABOUT.search(q)), _judge(q, True)
    ends = {(m.start(), k): m.end() for k, rx, _l in SHOTS if k in FRAMES for m in rx.finditer(q)}
    ends = {a: ends[(a, k)] for a, k, _x, _w in got}
    turn = {a: bool(_TURN.match(q[ends[a]:ends[a] + 80])) for a, *_r in got}
    if pictures_in(t) or not about and len({k for _a, k, _x, w in got if w in ("ok", "ask", "want", "came")}) > 1 and len(shots_in(t)) > 1:
        return "free"                                     # 한 말씀에 크기가 여럿 — 장마다 다르게
    new = frame_in(t)
    if new and new != keep:
        kind = {w for _a, k, _x, w in got if k == new}
        spoke = any(turn[a] for a, k, _x, _w in got if k == new)
        if about and not spoke and all(_IS_IT.match(q[ends[a]:ends[a] + 40]) for a, k, _x, _w in got if k == new):
            return "keep"
        mine = {w for _a, k, _x, w in got if k == keep}
        if spoke or kind & {"ask", "want"} or not about and kind & {"ok"}:
            if not (mine & {"want", "ask"} and max(a for a, k, _x, _w in got if k == keep) > max(a for a, k, _x, _w in got if k == new)):
                return new
        return "keep" if not mine & {"no"} else new
    if new == keep:
        return "keep"
    for a, k, _x, w in got:
        if k == keep and (w in ("no", "bad") and _ENOUGH.match(q[ends[a]:ends[a] + 80].lstrip()) or w == "bad" and re.search(r"누가\s*$", q[:a]) or w in ("no", "swap") and not about):
            return "free"
    ask = bool(_ASK_ANY.search(q))
    if (ask or not about) and (_FREE_SHOT.search(t) or _OTHER_SHOT.search(t) or _ONCE.search(q) or _PART_KO.search(t) or _AIR.search(t)):
        return "free"
    return "keep"


def freed(t: str, keep: str) -> bool:
    """이어 오던 구도를 놓으라는 말씀인가(「구도 알아서 · 전신 말고 · 왜 자꾸 전신만 나와」, 다른 구도 말씀)."""
    return decide(t, keep) != "keep"


def step(keep: str, shape: str, t: str, ratio=lambda t: "") -> tuple:
    """말씀 하나를 지난 뒤의 (이어 갈 구도, 그 구도에 말씀하신 비율). 구도 말이 들어 있으면 나머지 글이 무엇이든 구도 말씀이다."""
    t = str(t or "")[:4000]
    key, do = frame_in(t), decide(t, keep) if keep else ""
    if do == "keep" and key != keep:
        now = [k for k, _x in kept(t, keep)]
        return (now[0], ratio(t)) if now and now[0] != keep else (keep, ratio(t) or shape)
    if key and not pictures_in(t):
        if _ONCE.search(plain(t)):
            return "", ""
        return (keep, shape) if _NOT_FOLK.search(t) and not _FOLK.search(t) else (key, ratio(t))      # 「강아지 전신」 은 사람 구도로 잇지 않는다
    return "", ""


CARRY = {"full": "전신샷으로", "wide": "롱샷으로", "two": "투샷으로", "knee": "니샷으로", "bust": "바스트샷으로", "half": "상반신샷으로", "close": "클로즈업으로"}


def carry(say, before="") -> tuple:
    """말씀 하나와 앞에서 이어 온 크기 이름 → (그림 도구에 넘길 말씀, 다음에 이어 갈 크기). 앞 말씀들의 목록과 비율 읽는 함수를 주면 (이어 갈 구도, 비율)."""
    if not isinstance(say, str):
        keep, shape = "", ""
        for t in say:
            keep, shape = step(keep, shape, t, before or (lambda t: ""))
        return keep, shape
    on = [k for k, _x in kept(say, before)]
    return (CARRY[on[0]] + ", " + say if on else say), step(before, "", say)[0]


def kept(say: str, keep: str) -> list:
    """이번 말씀에 이어 갈 구도 [(이름, 문장)]. 새 구도를 말씀하셨거나 놓으라고 하셨으면 빈 목록."""
    if not keep or keep not in _LAST and not (keep in ("close", "wide") and _AGAIN.search(say or "")):
        return []
    mine = shots_in(say)
    if frame_in(say) == keep or freed(say, keep) or keep == "full" and any(k == "lie" for k, _x in mine) or keep in ("close", "wide") and mine:
        return []
    if keep in ("full", "knee", "half", "bust") and _NEARER.search(say):
        keep = "close" if re.search(r"얼굴", say) or keep in ("half", "bust") else "half"
    return [(k, x) for k, _r, x in SHOTS if k == keep]


_FRAME_EN = re.compile(r"(?i)(,\s*)?\b(?:an?\s+)?(?:half[- ]?body|upper[- ]?body|waist[- ]?up|chest[- ]?up|knees?[- ]?up|(?:medium|mid)(?:[- ](?:full|long|close[- ]?up))?|three[- ]quarter(?:[- ]length)?)(?:\s+(?:shot|portrait|photo(?:graph)?|view|framing|crop|image)\b)+(?:\s+of\b)?|(,\s*)?\b(?:an?\s+)?(?:cowboy|american|bust)\s+shot\b(?!\s+glass)(?:\s+of\b)?|(,\s*)?\b(?:from the )?(?:waist|chest|knees|shoulders)[- ]up\b|(,\s*)?\b(?:half|upper)[- ]body\b|(,\s*)?\bface (?:filling|fills) the frame\b|(,\s*)?\b(?:cropped|framed) at the (?:waist|chest|knees|shoulders|thighs?)\b")
_FACE_PORTRAIT = re.compile(r"(?i)\b(?:(?:beauty|studio|face|facial|tight)\s+)?portrait(?:\s+(?:photo(?:graph)?|shot|picture))?\s+of\b")
_WHOLE_WORDS = re.compile(r"(?i)(,\s*)?\b(?:an?\s+)?full[- ]?(?:body|length)\b(?:\s+(?:shot|portrait|photo(?:graph)?|view|picture|image))?(?:\s+of\b)?|(,\s*)?\bhead[- ]to[- ]toe\b")
MORE_FULL = "The camera stands far enough back that both feet and shoes touch the ground inside the frame, with empty space above the head and below the feet"      # 전신이 덜 들어와 한 번 더 그릴 때만


def tidy(prompt: str, say: str, nth: int = 0, keep: str = "") -> str:
    """말씀하신 크기와 어긋나는 크기 말을 두뇌의 설명에서 걷는다(「waist-up portrait of」 가 남으면 앞에 전신이라고 적어도 끌려간다)."""
    say = say_for(prompt, say or "", nth)
    got = [k for k, _x in kept(say, keep)] or [k for k, _x in shots_in(say) if k in FRAMES]
    if got[:1] == ["full"] and (len(got) == 1 or any(k == "full" for k, _x in shots_in(prompt))):
        return _FACE_PORTRAIT.sub("a photo of", _FRAME_EN.sub(" ", prompt))
    if "full" in blamed(say):
        return _WHOLE_WORDS.sub(" ", prompt)
    return prompt


def stands(prompt: str, say: str, nth: int = 0, keep: str = "") -> bool:
    """전신이 다 들어왔는지 재 볼 그림인가 — 바라시는 구도가 전신이고, 앉거나 누운 포즈가 아닐 때만."""
    say = say_for(prompt, say or "", nth)
    got = shots_in(say) or []
    if not ([k for k, _x in got] == ["full"] and not kept(say, keep) or any(k == "full" for k, _x in kept(say, keep))) or _PART_KO.search(say) or _AIR.search(say):
        return False
    return not any(_LOW.search(t) for t in (say, prompt or "")) and not any(k in ("top", "high") for k, _x in sides_in(say) + sides_in(prompt or ""))


_LOW = re.compile(r"(?i)앉|점프|물구나무|요가|스트레칭|발차기|누워|누운|눕|엎드|무릎\s*꿇|쪼그|쭈그|웅크|\b(?:sit(?:s|ting)?|seated|lying|reclin\w*|kneel\w*|squat\w*|crouch\w*|curled)\b")


def ratio_of(say: str, prompt: str = "", nth: int = 0, count: int = 1, keep: str = "") -> str:
    """구도에 맞는 가로세로(크기 말씀도 두뇌가 고른 값도 없을 때만). 비면 사람 3:4 · 그 밖 1:1. 한 번에 여러 구도를 뽑으면 한 크기로 그리므로 비운다."""
    mine = [say_for(prompt, say or "", nth + i) for i in range(max(1, count))]
    got = {(kept(x, keep) or shots_in(x) or [("", "")])[0][0] for x in mine}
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


def for_video(prompt: str, say: str, person: bool = True, keep: str = "") -> str:
    """글로만 뽑는 영상(첫 그림이 없음): 말씀하신 구도를 맨 앞에. 말씀이 없으면 손대지 않는다. 첫 그림이 있으면 그 그림의 구도가 그대로 이어진다.
    person: 말씀이나 설명에 사람이 분명히 있나. 아니면 샷 크기와 각도만."""
    if not shots_in(say) and not sides_in(say) and not (person and kept(say, keep)):
        return prompt
    line, _c, drop = shot_of(prompt, say, 0, keep if person else "")
    both = _NOBODY.sub(" ", say + " " + prompt)
    if line and not person and not _FOLK.search(both) and (_NOT_FOLK.search(_NOBODY.sub(" ", say).strip()) or not _BODY.search(both)):
        mine = say_for(prompt, say)
        line = ". ".join([x for _k, x in sides_in(mine)][:2] + [_THING[k] for k, _x in shots_in(mine)[:1] if k in _THING])
    prompt = tidy(prompt, say, 0, keep) if person else prompt
    body = re.sub(r"\s{2,}", " ", _CLOSE_WORDS.sub(" ", prompt) if drop else prompt).strip(" ,.")
    return f"{line}. {body}" if line and not body.startswith(line) else prompt
