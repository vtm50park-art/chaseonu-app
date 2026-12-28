# -*- coding: utf-8 -*-
"""유료 도구를 부르신 말씀인가(paid_gate 가 쓴다). 「이름 + 쓰라는 말」이 분명한 꼴일 때만 연다. 애매하면 닫는다.

부정어를 모아 거르는 것이 아니라 허용하는 꼴만 좁게 적어 둔다. 이름만 나온 말(왜 클링으로 했어 · 클링 폴더 열어 · 클링처럼)은 어느 꼴에도 들지 않는다.
  쓰라는 꼴  (앞말) 이름+으로·로·에서·한테·써서 (무엇을) 해 줘·만들어 줘·뽑아·그려·돌려·읽어…    /    이름 써 · 이름 켜    /    이름 영상 만들어 줘
  조회 꼴    이름 … 크레딧·상태·연결·작업 … 알려 줘·보여 줘·얼마야      → 조회 도구만(만들기 0)
  끄는 꼴    「클링 꺼 · 그만 · 취소」 가 말씀 전체일 때만
같은 이름이 여러 번 나오면 마지막 말씀을 따른다.
부탁은 말씀의 끝이어야 한다. 뒤에 말이 더 있으면 그 말이 전부 조건(5초로 · 세로로 · 밝게)·인사·따로 시키는 일(그리고 … 해 줘)일 때만 연다(_tail_ok).
"""
import re

_A, _Z = r"(?<![a-z0-9_])", r"(?![a-z_])"
_H = r"(?<![가-힣])"
# 갈래(tag): std = 보통 · top = 각도 말과 헷갈리는 「탑뷰」 · magi = 악한 기운과 헷갈리는 「마기」 · srv = 추가 유료 서버
NAMES = [
    ("kling", "std", rf"{_H}클링(?:\s?ai)?(?:\s?\d(?:\.\d)?)?(?!_)|{_A}kling(?:[\s-]?ai)?(?:[\s-]?v?\d(?:\.\d)?)?{_Z}"),
    ("topview", "std", rf"{_H}(?:탑뷰\s)?(?:[시씨]댄스|마기\s?2|(?:seedance|magi[\s-]?2){_Z})(?:\s?\d(?:\.\d)?)?"),
    ("topview", "top", rf"{_H}탑뷰(?!_)|{_A}topview(?:\s서비스)?{_Z}"),
    ("topview", "magi", rf"{_H}마기(?!\s?2)|{_A}magi(?![\s-]?2){_Z}"),
    ("dropshot", "std", rf"{_H}드롭\s?샷(?!_)|{_A}drop\s?shot{_Z}"),
    ("elevenlabs", "std", rf"{_H}일레븐\s?랩스?|{_A}eleven\s?labs{_Z}"),
]
_ANY = r"(?:클링|[시씨]댄스|마기|탑뷰|일레븐|드롭\s?샷|kling|topview|seedance|eleven|dropshot)"
COMMON = {"목소리", "이미지", "동영상", "비디오", "효과음", "배경음", "디자인", "썸네일", "video", "image", "music", "voice", "sound", "photo", "audio"}

_INS = r"(?:으로|로|에서|한테|에게|(?:을|를)?\s?(?:써서|사용해서|사용해|이용해서|이용해|켜서|켜고))"
_END = r"(?:\s?(?:줘|줘요|줘라|주라|주세요|주십시오|줄래|줄래요|봐|봐\s?줘))"
_MAKE = rf"(?:(?:만들어|뽑아|그려|돌려|읽어|받아\s?써|바꿔|시켜|맡겨|움직여|찍어|넣어|늘려|고쳐|이어\s?붙여|(?:더빙|생성|제작|녹음|진행|합성)해|(?<![가-힣])해){_END}?|만들자|뽑자|그리자|돌리자|(?<![가-힣])[하가]자|(?<![가-힣])해라|만들어라|(?<![가-힣])부탁(?:해|해요|드려요|드립니다|할게|할게요)?)"
_USE = rf"(?:써{_END}?|돌려{_END}?|써라|쓰자|켜{_END}?|켜라|사용해{_END}?|사용하자|써도\s?(?:돼|된다|좋아))"
_ADV = r"(?:(?:아니|응|어|그래|그래도|좋아|자|그럼|그냥|이번엔|이번에는|이번만|이번\s?건은?|이건|이거|이것도|오늘은|한번|그걸|그거|다시|꼭|차선우|특보|실사로|빨리|얼른)[\s,]+)*"

# 말씀 어디에든 있으면 닫는 것 — 이 PC 로 하라는 말 · 미룸 · 남의 글을 다루는 부탁 · 남의 말 · 물음
_LOCAL = r"로컬|이\s?(?:pc|피시|컴퓨터)|컴피|comfy|여기서|(?:내|우리)\s?(?:pc|컴)|\bltx|\bwan\b"
_LATER = r"나중에|이따|다음에|다음\s?(?:주|달|번)|월말|내일|아껴|아끼|아깝|아까워|놔\s?두|냅두|(?<![가-힣])두고\s|패스|스[톱탑](?![가-힣])|멈춰|잠깐|보류|필요\s?없|안\s?가도|풀어\s?(?:줄|주)|허락|물어보고|고민|노노"
_OTHERS = r"답장|회신|요약|번역|맞춤법|교정|무슨\s?(?:뜻|말|소리)|뜻[이은]|라는|라고|자는데|자고\s?(?:했|해|하)|달라는|달라고|적힌|써\s?있|메일|카톡|문자|회의록|공지|댓글|<<|왜|누가|어제|지난\s?(?:번|주|달)에|하래|달래|거\s?아니|할까|안\s?되면|안되면"
_STOP = re.compile(rf"{_LOCAL}|{_LATER}|{_OTHERS}", re.I)
# 이름과 부탁 사이에 있으면 닫는 것 — 이미 만든 것·만드는 이야기(「클링으로 만든 영상」 · 「클링으로 하면」)
_TOLD = re.compile(r"(?<![가-힣])(?:만든|만들(?!어|고\s)|만드[는니]|만들어|뽑은|뽑아|뽑으|찍은|찍어|그린|그려\s|받은|돌린|돌려\s|바꾼|읽은|한\s?(?:거|것)|할\s|했|해\s?(?:준|줬|달|주)|해야|온\s|하(?:면|려|는|지|자|라|기|던|도|고)(?![가-힣]*늘))"
                   r"|말고|취소\s?$|중지\s?$|해지\s?$|삭제\s?$|정리\s?$|비교\s?$|확인\s?$|설명\s?$|소개\s?$")
_BEFORE = re.compile(r"[:：]|(?:이|가|께서)\s*$|면\s|말고|하지\s?마")
# 부탁 뒤에 와도 되는 말 — 이 꼴로 전부 읽히지 않으면 무엇이든 닫는다
_N = r"(?:\d+(?:\.\d+)?|한|두|세|네|다섯|열)"
_COND = (rf"(?:{_N}\s?(?:초|분|장|개|컷|편)(?:짜리)?(?:로|만|씩|으로)?|\d{{3,4}}\s?p(?:로)?|[248]\s?k(?:로)?|\d+\s?(?:[:대]|대\s)\s?\d+(?:\s?비율)?(?:으로|로)?|(?:세로|가로|정사각형?)(?:\s?(?:영상|화면|비율))?(?:으로|로)?"
         r"|화질은?|분위기는?|느낌은?|(?:좋|높|밝|어둡|환하|따뜻하|차분하|부드럽|빠르|느리|길|짧|크|작|예쁘|멋지|멋있|자연스럽|화사하|잔잔하|고급스럽|선명하|진하|연하)게|천천히|(?:어둡|밝|길|짧|크|작|빠르|느리|진하|과하|흔들리)지\s않게"
         r"|(?:너무|좀|조금|더|아주|살짝|최대한|근데|단|그리고)|(?:소리|자막|글자|글씨|음악|배경음악|로고|사람|얼굴)(?:은|는|이|가|을|를)?\s?(?:없이|없게|빼고|넣지\s?마|안\s?(?:나오|들어가|보이|바뀌)게|많게|적게)"
         r"|(?:별|꽃|눈|비|구름|나무|색|빛|물|사람)(?:이|은|는)?\s?(?:많|적|진하|밝)게|부탁(?:해|해요|드려요|드립니다|할게)|고마워요?|감사(?:해요?|합니다)|빨리|얼른|바로|지금|제발|꼭|응)")
_CONDS = re.compile(rf"(?:{_COND}(?:\s|$))+")
_THEN = re.compile(r"(?:그리고|또|그\s?다음에?)\s(?!.*(?:위|앞|이|그)\s?(?:문장|말|글|제목|버튼|표현|이름)).{2,60}\s?(?:알려|보여|찾아|찾아봐|검색해|읽어|만들어|그려|적어|열어|정리해|봐)\s?(?:줘|줘요|주세요)")
# 「클링으로 … 만들어 줘」 의 가운데(장면 설명)에서는 닫는 까닭으로 보지 않는 낱말
_SCENE = re.compile(r"답장|회신|요약|번역|맞춤법|교정|메일|카톡|문자|회의록|공지|댓글|어제|내일|잠깐|멈춰|고민|허락|패스|뜻[이은]|(?<![가-힣])두고\s")
_FREE = re.compile(rf"({_ANY}\S{{0,6}}?)(?:은|는|을|를)?\s(?:이번만\s|이번엔\s)?(?:예외로\s)?풀어\s?(?:줄게|준다|줬어|줬으니까?|줄\s?테니까?)[\s,.!~]+")      # 「클링 예외로 풀어 줄게 노을 영상 뽑아」
_ELSE = re.compile(r"(?<=줘)[\s,.]+(?:혹시\s)?안\s?되면\s(?:로컬|이\s?pc|여기)(?:로|에서|서)?(?:\s?해\s?줘)?[\s.!~]*$")      # 「클링으로 만들어 줘, 안 되면 로컬로」
_NEG = re.compile(r"말고|말아|(?:지\s?(?:는|도)?\s?(?:마|말))|빼(?![가-힣])|빼고|제외|금지|꺼|끄|그만|취소|중지|멈춰|스톱|스탑|패스|안\s?(?:써|쓰|쓸|할)|싫|없이|필요\s?없|놔두|보류|잠가")
_LOOK = re.compile(r"(?:크레딧|잔액|상태|연결|작업|사용량|한도|목소리\s?목록|계정|맡긴|됐는지|남[았은])")
_LOOK_NO = re.compile(r"폴더|파일|사용법|쓰는\s?법|약관|화면|로고|프롬프트|비교|그려|만들어|써\s?줘|편집|잘라|해지|끊")
_LOOK_END = re.compile(r"(?:알려|보여|확인해|봐)(?:\s?(?:줘|줘요|주세요|봐|줄래))?$|확인$|얼마(?:야|지|예요|나\s?남았[어니지나]\S*)$|남았[어니지나]\S*$|어때$|됐[어니나]$|어떻게\s?됐[어니나]$")
_OFFS = r"(?:꺼|꺼\s?줘|꺼라|끄자|그만|그만해|그만\s?해\s?줘|그만\s?써|그만\s?쓰자|취소|취소해|취소해\s?줘|취소하자|중지|중지해|중지해\s?줘|멈춰|멈춰\s?줘)"
_ANYPAID = re.compile(r"(?:(?:유료|구독)\s?도구(?:으로|로|를|을|은|는)?|(?:유료|구독)(?:으로|로|된\s?거로|된\s?걸로))\s(?:.{0,30}\s)?(?:써|써도\s?(?:돼|된다|좋아)|쓰자|켜|돌려|해|만들어|뽑아|하자)(?:\s?(?:줘|줘요|주세요|봐))?")

_CUT = re.compile(r"(?:[!?~…;\n]|\.(?!\d))+|(?<=줘)\s+|(?<=주세요)\s+|(?<=부탁해)\s+|(?<=줘),\s*|(?<=세요),\s*|(?<=줘요),\s*")
_PAIRS = [("「", "」"), ("『", "』"), ("“", "”"), ("‘", "’"), ("《", "》"), ("〈", "〉"), ("(", ")"), ("（", "）"), ("[", "]"), ("【", "】")]
_DROP = re.compile(r"https?://\S+|\S+\.(?:mp4|mov|webm|mkv|png|jpe?g|webp|gif|wav|mp3|m4a|txt|pdf|docx?|json)\b", re.I)
_YET = re.compile(rf"({_ANY}\S*)\s[^.!?\n]{{0,20}}?(?:말라|말라고|말자고|안\s?쓴다고|비싸다고)\s?했(?:지만|는데)\s")      # 「클링 쓰지 말라고 했지만 이번엔 써」


def _mask(t: str):
    """옮긴 말(따옴표·괄호·인용 줄·코드)을 비운다. 닫히지 않은 따옴표가 있으면 어디까지가 옮긴 말인지 몰라 None."""
    t = re.sub(r"```.*?(?:```|$)", " □ ", t, flags=re.S)
    t = "\n".join(x for x in t.split("\n") if not re.match(r"\s*(?:>|\|)", x))

    def q(m):      # 「클링」 으로 — 이름만 따옴표에 넣으신 것은 그대로
        s = m.group(1).strip()
        return s if re.fullmatch(r"(?:클링|탑뷰|드롭\s?샷|일레븐\s?랩스?|kling|topview|dropshot)", s, re.I) else " □ "
    for a, z in _PAIRS:
        a_, z_ = re.escape(a), re.escape(z)
        t = re.sub(rf"{a_}([^{a_}{z_}]*){z_}", q, t)
        if a in t or z in t:
            return None
    for c in ("\"", "`"):
        t = re.sub(rf"{c}([^{c}]*){c}", q, t)
        if c in t:
            return None
    t = re.sub(r"(?<![a-z0-9])'([^']*)'", q, t, flags=re.I)
    return None if re.search(r"(?<![a-z0-9])'", t, re.I) else _DROP.sub(" □ ", t)


def server_name(name: str) -> tuple:
    """추가 유료 서버의 이름 → (갈래, 정규식). 흔한 낱말이거나 두 글자 이하면 「○○ 도구」 라고 하셔야 한다."""
    n = " ".join(str(name or "").lower().split())
    if not n:
        return "srv", r"(?!)"
    rx = re.escape(n).replace(r"\ ", r"\s?")
    common = n in COMMON or len(n) <= 2
    return "srv", rf"(?<![0-9a-z가-힣_]){rx}" + (r"\s?도구" if common else r"(?:\s?도구)?") + r"(?![a-z_])"


def _asks(tag: str, pre: str, rest: str) -> bool:
    """이름의 앞말·뒷말이 쓰라는 꼴인가. rest 는 문장 끝까지."""
    if re.fullmatch(rf"\s?{_INS}", rest) and re.search(r"이번(?:만|엔|에는)\s*$", pre) and re.fullmatch(_ADV, pre.strip() + " "):      # 이번만 클링으로 · 로컬 말고 클링으로
        return tag in ("std", "srv")
    adv = bool(re.fullmatch(_ADV, pre.strip() + " ")) or not pre.strip()
    if re.fullmatch(rf"(?:을|를)?\s?(?:이번엔\s|이번만\s)?{_USE}", rest):          # 클링 써 · 클링 켜
        return adv and tag != "magi"
    m = re.fullmatch(rf"\s?{_INS}(?P<body>(?:\s.*?)??)\s?(?P<v>{_MAKE})", rest) or \
        re.fullmatch(rf"(?P<body>\s(?:광고\s)?영상(?:을|\s?하나|\s?한\s?편)?)\s?(?P<v>(?:만들어|뽑아|돌려){_END}?)", rest)
    if not m and tag == "srv":                                                    # 추가 서버는 무엇을 하는 도구인지 모른다 → 무슨 부탁이든
        m = re.fullmatch(rf"\s?{_INS}(?P<body>\s.*?)\s?(?P<v>[가-힣]+\s?(?:줘|주세요))", rest)
    if not m:
        return False
    body = m.group("body").strip()
    if re.match(r"\s?에서", rest) and not re.match(r"만들|뽑|돌려|그려|해", m.group("v")):      # 「클링에서 온 알림 읽어 줘」
        return False
    if _TOLD.search(body) or _BEFORE.search(pre) or body and m.group("v").startswith("가자"):
        return False
    if re.match(r"바꿔|움직여|찍어|넣어|늘려|고쳐|이어", m.group("v")) and re.match(r"(?:\S*(?:된|는|한|낸)|간|온|쓴)\s", body):      # 「클링으로 저장한 사진 고쳐 줘」 — 무엇을 꾸미는 말이지 클링으로 고치라는 말이 아니다
        return False
    if tag in ("top", "magi"):                                                    # 「탑뷰로 그려 줘」 는 각도일 수 있다
        return adv and (tag == "top" or bool(re.match(r"\s?(?:으?로|에서)", rest))) and not re.search(r"듯|처럼|사진|그림|구도|각도|앵글|시점|느낌", body) and \
            (bool(re.search(r"영상|광고", body)) and m.group("v").startswith(("만들", "뽑", "돌려")) or tag == "top" and not body and re.match(r"해|하자|부탁", m.group("v")) is not None)
    return True


def _tail_ok(rest: list, asks) -> bool:
    """부탁 뒤에 남은 문장들이 전부 조건·인사·따로 시키는 일인가."""
    return all(not x or _CONDS.fullmatch(x) or _THEN.fullmatch(x) or asks(x) for s in rest for x in (y.strip() for y in s.split(",")))


def _body(rest: str) -> str:
    """이름 뒤에서 마지막 부탁 말을 뺀 장면 설명."""
    m = re.fullmatch(rf"\s?{_INS}(?P<body>(?:\s.*?)??)\s?{_MAKE}", rest)
    return m.group("body") if m else ""


def short_answer(text: str, servers: dict) -> str:
    """앱이 「어느 것으로 할까요」 라고 여쭌 바로 다음의 짧은 답(「클링」 「클링으로」 「클링이요」 「클링 써」) → 그 묶음, 아니면 빈 글."""
    t = re.sub(r"[\s.!~]+$", "", " ".join(str(text or "").lower().split()))
    got = {k for k, rx in [(k, rx) for k, _t, rx in NAMES] + [(k, rx) for k, (_t, rx) in servers.items()]
           if re.fullmatch(rf"{_ADV}(?:{rx})(?:으로|로|이요|요|이야|야|으로요|로요|으로\s?할게|로\s?할게)?(?:\s?(?:{_USE}|{_MAKE}))?", t)}
    return got.pop() if len(got) == 1 else ""


def hear(lines: list, whole: str, servers: dict) -> dict:
    """사용자이 직접 하신 줄들 → {"make": 쓰라고 하신 묶음들, "look": 조회만, "no": 쓰지 말라고 하신, "off": 끄라고 하신, "any": 이름 없이 유료로 하라고 하셨나}.
    whole = 보내신 글 전체(인용 표시·다루어 달라는 부탁이 있는지) · servers = {묶음: (갈래, 정규식)}."""
    out = {"make": set(), "look": set(), "no": set(), "off": set(), "any": False}
    names = [(k, tag, re.compile(rx)) for k, tag, rx in NAMES + [(k, t_, rx) for k, (t_, rx) in servers.items()]]
    cut = lambda x: x if len(x) <= 3000 else x[:2000] + " \n " + x[-1000:]  # noqa: E731 — 아주 긴 글은 부탁이 오는 처음과 끝만
    full, t = _mask(cut(str(whole)).lower()), _mask(cut("\n".join(lines)).lower())
    if t is None or full is None:
        return out
    last = {}                                             # 묶음 → 마지막에 하신 뜻(make · look · no)
    t = re.sub(r"[ \t]+", " ", t)
    t, full = _YET.sub(r"\1 ", t), _YET.sub(r"\1 ", re.sub(r"[ \t]+", " ", full))
    t = re.sub(rf"(만들|뽑|그리|돌리|읽)고\s(?=\S*{_ANY})", lambda m: {"만들": "만들어", "뽑": "뽑아", "그리": "그려", "돌리": "돌려", "읽": "읽어"}[m.group(1)] + " 줘 ", t)
    # 「로컬 말고 클링으로」 · 「탑뷰 말고 클링으로」 — 앞의 것을 떼고 읽는다(떼어 낸 이름은 쓰지 말라고 하신 것)
    for k, _tag, rx in names:
        t2 = re.sub(rf"(?:{rx.pattern})(?:(?:으로|로|은|는)?\s?말고|\s?대신에?)\s(?=\S)", " ", t)
        if t2 != t:
            last[k], t = "no", t2
    skip = r"(?:로컬|이\s?pc|컴피\S*?|여기)(?:으로|로|은|는)?\s?(?:말고|됐고)\s|(?:로컬|이\s?pc)(?:이|은|는|가)?\s?별로(?:네|네요|야|다|라서?|니까?|고)?[\s,.]+"
    fix = lambda x: re.sub(r"(만들어|뽑아|그려|해)\s?주되\s", r"\1 줘. ", _FREE.sub(r"\1으로 ", re.sub(skip, " 이번만 ", _ELSE.sub("", x))))  # noqa: E731
    t, full = fix(t), fix(full)
    speak = bool(re.search(r"일레븐|eleven", t)) and bool(re.search(r"라고\s?(?:읽어|말해)(?:\s?(?:줘|줘요|주세요))?[\s.!~]*$", t))      # 「…라고 읽어 줘」 는 일레븐랩스로 읽을 글
    if speak:
        t, full = (re.sub(r"라고\s?말해(?=(?:\s?(?:줘|줘요|주세요))?[\s.!~]*$)", "라고 읽어", x) for x in (t, full))
        full = re.sub(r"(?:이)?라고\s?(?=읽어(?:\s?(?:줘|줘요|주세요))?[\s.!~]*$)", " ", full)
    said, marks, at = [], [], 0
    for m in list(_CUT.finditer(t)) + [None]:
        s = re.sub(r"\s+", " ", t[at:m.start() if m else len(t)]).strip(" ,")
        if s:
            said.append(s)
            marks.append(m.group(0) if m else "")
        at = m.end() if m else at
    shut = bool(_STOP.search(full))
    paid_ask = lambda x: any(_asks(tag, x[:m.start()], x[m.end():]) for _k, tag, rx in names for m in rx.finditer(x))  # noqa: E731

    def stopped(rest):                                    # 장면 설명 속의 낱말(「문자 메시지 보는 장면」)은 닫는 까닭이 아니다
        b = _body(rest).strip()
        return shut if not shut or not b else bool(_STOP.search(full.replace(b, _SCENE.sub(" ", b), 1)))
    bare = re.sub(r"[\s.!~…]+$", "", " ".join(t.split()))
    for k, _tag, rx in names:
        if re.fullmatch(rf"{_ADV}(?:{rx.pattern})(?:은|는|을|를|좀)?\s?(?:이제\s|좀\s)*{_OFFS}", bare):
            out["off"].add(k)
    for i, s in enumerate(said):
        hits = sorted((m.start(), m.end(), k, tag) for k, tag, rx in names for m in rx.finditer(s))
        for a, b, k, tag in hits:
            if any(x < a < y or x == a and y > b for x, y, *_ in hits):            # 「탑뷰 시댄스」 는 긴 이름 하나로
                continue
            rest, asked, others = s[b:], "?" in marks[i], [h for h in hits if h[2] != k]
            only = i == len(said) - 1 and i and not s[:a].strip() and tag == "std" and re.fullmatch(rf"\s?{_INS}", rest) and re.search(rf"\s{_MAKE}$", said[i - 1])      # 「노을 영상 만들어 줘. 클링으로」
            if not stopped(rest) and not others and (not asked or re.search(r"줄래요?$", rest)) and (only or _asks(tag, s[:a], rest)) \
                    and not any("?" in x for x in marks[i + 1:]) and _tail_ok(said[i + 1:], paid_ask):
                last[k] = "make"
            elif not shut and _LOOK.search(rest) and _LOOK_END.search(rest) and not _LOOK_NO.search(rest) and not others and not _BEFORE.search(s[:a]) and not rest.startswith("처럼"):
                last[k] = "look"
            elif _NEG.search(rest) or _NEG.search(s[:a]):
                last[k] = "no"
    for k, w in last.items():
        out["no" if k in out["off"] else w].add(k)
    out["no"] |= out["off"]
    out["any"] = not shut and not last and any(_ANYPAID.search(s) and re.fullmatch(rf"(?:.*\s)?{_ANYPAID.pattern}", s) and not _NEG.search(s) for s in said)
    return out
