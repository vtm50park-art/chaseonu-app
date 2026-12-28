# -*- coding: utf-8 -*-
"""말씀 속 비밀번호 값 찾기 — 두 단계로 나눈다.

① 이 PC 안(지시 장부·새 방에 싣는 원문·인수인계 메모와 파일·방 제목): 자리가 분명한 값만 가린다. 원문 대화는 어차피 같은 PC 의 대화 기록에 있다.
   「비밀번호는 X 야 · 비번 X 로 바꿔 줘 · 패스워드: X · 새 비밀번호 X. · 비밀번호라는 말이 든 문장의 qwer1234 꼴 · 로그인은 boss / X 야」 의 X.
   「비밀번호 찾기 버튼」 「비밀번호는 필수로」 「로그인 화면 / 회원가입 화면」 처럼 화면 말·꾸밈말이면 값이 아니다.
② PC 밖(메모 백업): 고르지 않고 통째로 뺀다 — 비밀번호·로그인 이야기가 없다고 증명된 방(rooms.clean)의 메모만 내용을 올리고, 메모장은 그런 줄을 줄째 뺀다 — private().
다른 말씀에까지 번지는 값(rare)은 우연히 겹치기 어려운 것뿐이다. 한글·흔한 낱말은 그 말씀 안에서만 가린다.
"""
import re

KEY = r"(?i:비번|비밀\s?번호|암호(?!화)|패스\s?워드|인증\s?번호|(?<![a-z])(?:pw|pwd|pin|passwd|password|passcode)(?![a-z]))"
_TALK = re.compile(KEY + r"|(?i:접근\s*열쇠|토큰|(?<![a-z])(?:token|api\s?key|secret)(?![a-z]))")
_SIGN = re.compile(r"(?i)로그인|접속|계정|아이디|(?<![a-z])(?:id|login|account)(?![a-z])|들어가")
# 값이 아니라 화면 말·꾸밈말
_THING = re.compile(r"(?:화면|칸|버튼|단추|문구|창|페이지|방식|규칙|글자|숫자|번호|찾기|입력|변경|초기화|분실|재발급|저장|보기|표시|강화|설정|재설정|안내|링크|메일|문자|표|아이콘|배열|배너|시안|글꼴|자리|길이|확인|기능|항목|메뉴|오류|에러|부분|쪽|옆|앞|뒤|위|아래|안|밖|새로|좀|다|전부|다시|이거|이걸|그걸|그거|이것|그것|이렇게|그렇게|이대로|그대로|문제|이상|중요|필수|선택|필요|영문|영어|한글|특수문자|대문자|소문자|별표|점|동그라미|크게|작게|짧게|길게|먼저|나중|같은|다른|뭐|뭔데|무엇|언제|어디|왜|안내문|금지|비공개|공개|기본|직접|자동|수동|이전|예전|처음|다음|마지막|왼쪽|오른쪽|가운데|중앙|상단|하단|\S*(?:색|체|형|식|용|화면|버튼|자리|이상|이하))(?:은|는|이|가|을|를|도|만|의)?")
_BE = r"(?:이야|야|입니다|이에요|예요|이라고|라고|임|거든)"
_SO = r"(?:인데|이고|이며)"
_TO = r"(?:이걸로|그걸로|으로|로)"
_SET = r"(?:바꿔|바꾸|변경|설정|지정|해|맞춰|초기화|로그인|접속|들어가|넣어|써)"
_END = r"(?=[\s.,!]|$)"
_WORD = r"[^\s,「」『』'\"‘’“”●]"
_RULES = [re.compile(x) for x in (
    rf"{KEY}(?:\s?(?:은|는|이|가|을|를))?\s*[:=]\s*['\"‘“「]?(?P<v>{_WORD}+?)(?={_BE}{_END}|['\"’”」\s,]|$)",                       # 패스워드: X
    rf"{KEY}(?:\s?(?:은|는|이|가|을|를))?\s*['\"‘“「](?P<v>[^'\"’”」\n]{{2,40}})['\"’”」]",                                              # 비번은 「X」
    rf"{KEY}(?:\s?(?:은|는|이|가|을|를))?\s+(?:그거\s+|그냥\s+|이제\s+)?(?P<v>{_WORD}{{1,40}})\s+(?:{_BE}|{_SO}|{_TO}){_END}",          # 비번 X 로 · 암호는 X 야(띄어 적으심)
    rf"{KEY}\s?(?:은|는|이|가)\s*(?P<v>{_WORD}{{2,40}}?)(?:{_BE}|{_SO}){_END}",                                                     # 비밀번호는 X이고
    rf"{KEY}(?:\s?(?:은|는|이|가|을|를))?\s+(?P<v>{_WORD}{{2,40}}?){_TO}\s*{_SET}",                                                     # 비번 X로 바꿔 줘
    rf"{KEY}\s?(?:은|는)\s+(?P<v>{_WORD}{{2,40}})\s*(?:[.!]|$)",                                                                    # 비밀번호는 X.
    rf"(?:새|바뀐|현재|지금)\s*{KEY}\s+(?P<v>{_WORD}{{2,40}}?)(?=[.,!]|\s*$)",                                                    # 새 비밀번호 X.
    rf"{KEY}[을를]?\s*(?:바꿔|변경해|설정해)\s?(?:줘|주세요)?\s+(?P<v>{_WORD}{{2,40}}?){_TO}\s*[.!]?\s*$",                          # 비번 바꿔 줘 X로
    rf"{KEY}.*?(?<![\w가-힣/.\-])(?P<v>[A-Za-z][A-Za-z0-9!@#$%^&*_\-]{{3,40}})\s?(?:이야|야|입니다){_END}",                       # 비밀번호 … dolphin 이야
)]
_PAIR = re.compile(rf"(?<![\w가-힣/.:])[\w가-힣][\w가-힣.@\-]{{0,30}}\s*/\s*(?P<v>{_WORD}{{3,40}}?)(?P<t>\s?(?:이야|야|입니다|인데|이고|으로|로){_END}|(?=[\s,]|$))(?P<r>[^\n]*)")
_TOKEN = re.compile(r"(?<![\w가-힣/.\-:@])(?P<v>[A-Za-z0-9!@#$%^&*_+=\-]{4,64})(?![\w/@\-]|\.\w)(?=(?:으로|로|이야|야|입니다|인데|이고|임|를|을|은|는)?(?:[^가-힣\w]|$))")
_UNIT = re.compile(r"(?i)\d+(?:\.\d+)?(?:px|pt|em|rem|ms|kb|mb|gb|fps|dpi|x\d+)?")


def strong(v: str) -> bool:
    """값다운 꼴: 글자와 숫자가 섞였거나 기호가 든 영문·숫자 덩어리."""
    return bool(re.fullmatch(r"[\x21-\x7e]{5,64}", v)) and not _UNIT.fullmatch(v) and not re.search(r"[/\\]|\.\w{2,4}$", v) and \
        bool(re.search(r"\d", v) and re.search(r"[A-Za-z]", v) or re.search(r"[!@#$%^&*]", v) and re.search(r"[A-Za-z0-9]", v))


def rare(v: str) -> bool:
    """다른 말씀에 나와도 가릴 만큼 우연히 겹치기 어려운 값."""
    return strong(v) or bool(re.fullmatch(r"[A-Za-z]{8,64}", v))


def _find(line: str) -> list:
    """한 줄에서 자리가 분명한 값들 [(시작, 끝)]."""
    out = []
    if re.search(KEY, line):
        for rx in _RULES:
            for m in rx.finditer(line):
                v = m.group("v")
                if len(v) >= 2 and not _THING.fullmatch(v):
                    out.append(m.span("v"))
        for m in _TOKEN.finditer(line):
            v = m.group("v")
            if strong(v) or re.fullmatch(r"\d{4,12}", v) and re.search(KEY, line[max(0, m.start() - 24):m.start()]):      # 「통장 비밀번호 네 자리 4821」
                out.append(m.span("v"))
    if _SIGN.search(line) or re.search(KEY, line):
        for m in _PAIR.finditer(line):
            v = m.group("v")
            given = re.match(r"\s?(?:이야|야|입니다)", m.group("t")) or not (m.group("t") + m.group("r")).strip()      # 로그인 정보를 주시는 꼴: 「… 야」 거나 뒤에 아무 말도 없음
            if strong(v) or given and not _THING.fullmatch(v) and re.search(r"[A-Za-z0-9]", m.group(0).split("/")[0]):
                out.append(m.span("v"))
    return out


def spans(text: str) -> list:
    """글 전체에서 가릴 자리(겹치면 합침). 같은 글 안에 다시 나온 값도."""
    out, i, wait = [], 0, False
    for line in text.split("\n"):
        got = _find(line)
        if wait and line.strip():                    # 「비번」 만 적은 줄 다음 줄의 한 낱말
            s = line.strip()
            if " " not in s and len(s) >= 2 and not _THING.fullmatch(s):
                got.append((line.index(s), line.index(s) + len(s)))
            wait = False
        if re.search(KEY + r"\s*(?:은|는)?\s*[:=]?\s*$", line):
            wait = True
        out += [(i + a, i + b) for a, b in got]
        i += len(line) + 1
    for v in {text[a:b] for a, b in out}:
        for m in re.finditer(r"(?<![A-Za-z0-9가-힣])" + re.escape(v), text):
            out.append(m.span())
    out.sort()
    done = []
    for a, b in out:
        if done and a <= done[-1][1]:
            done[-1] = (done[-1][0], max(b, done[-1][1]))
        else:
            done.append((a, b))
    return done


# hf_ · sk_ 가 든 이름(hf_transformers · risk_assessment2024report · desk_top_banner). 열쇠는 낱말 첫머리에서 시작하고 숫자가 섞이며, 대문자가 있거나 길다(숫자가 없으면 대소문자가 섞인 긴 덩어리)
NAMED = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z0-9_]*(?:hf|sk)_[A-Za-z0-9_]+")


def token(word: str) -> bool:
    """hf_ · sk_ 가 든 낱말 속에 진짜 열쇠 꼴이 있는가. 앞뒤에 무엇이 붙었든(KEY_sk_… · _hf_…_) 그 뒤쪽을 본다."""
    m = re.search(r"(?:hf|sk)_", word)
    if not m:
        return False
    v = word[m.end():].strip("_")
    if not word[:m.start()].strip("_") and re.search(r"\d", v) and (len(v) >= 20 or re.search(r"[A-Z]", v)):
        return True
    for x in v.split("_"):
        mixed = re.search(r"[A-Z]", x) and re.search(r"[a-z]", x)
        if len(x) >= 28 and re.search(r"\d", x) and re.search(r"[A-Za-z]", x) or mixed and (len(x) >= 20 and re.search(r"\d", x) or len(x) >= 24):      # 24자부터는 우연히 숫자가 하나도 없는 열쇠도
            return True
    return False


def named(text: str, a: int, b: int) -> bool:
    """걸린 자리 [a, b) 가 열쇠가 아니라 hf_ · sk_ 가 든 이름의 한 토막인가."""
    if not re.match(r"(?:hf|sk)_", text[a:a + 3]):
        return False
    m, n = re.search(r"[A-Za-z0-9_]*$", text[max(0, a - 200):a]), re.match(r"[A-Za-z0-9_]*", text[b:b + 200])
    return not token(m.group(0) + text[a:b] + n.group(0))


def values(text: str) -> set:
    return {text[a:b] for a, b in spans(text)}


def no_login(text: str) -> str:
    """비밀번호와 같이 적으신 로그인 이름(아이디 boss)을 뺀 글 — 웹 문이 다른 방의 말과 견줄 때, 흔한 아이디 때문에 카드가 더 뜨지 않게."""
    return "\n".join(re.sub(r"(?i)((?:아이디|계정|\bid)\s*(?:은|는|[:=])?\s*)[A-Za-z0-9._%+@\-]{2,}", r"\1", x) if "(가림)" in x else x for x in str(text or "").split("\n"))


def talk(line: str) -> bool:
    """비밀번호·열쇠라는 말이 든 줄인가."""
    return bool(_TALK.search(line) or _find(line))


_PRIVATE = re.compile(r"(?i)암호|비번|비밀\s?번호|(?<![가-힣])비\s번(?![가-힣]*째)|패스\s?(?:워드|코드)|로그\s?인|접속|계정|아이디|와이\s?파이|인증\s?(?:문구|번호)|열쇠\s?말|들어가려면|들어갈\s?(?:때|땐)|들어가는\s?(?:법|방법)|\(가림\)|(?<![a-z])(?:pin|id|login|account|sign\s?in)(?![a-z])")
NO_BACKUP = "[백업 안 함 — 비밀번호나 로그인 이야기가 있던 방]"


def private(text: str) -> bool:
    """비밀번호나 로그인 이야기가 한 번이라도 든 글인가. PC 밖으로 나갈 것을 정할 때만 쓴다 — 값을 알아봤는지는 따지지 않는다."""
    return NO_BACKUP in text or bool(_PRIVATE.search(text) or _TALK.search(text))
