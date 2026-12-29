# -*- coding: utf-8 -*-
"""미성년 지키는 줄. 도구 모듈(mcp/)에 있는 것은 그대로 살아 있고, 여기서는 도구 밖의 몫만 본다.

① 모델 받기·크롬 받기: 도구 모듈과 똑같은 낱말(model_find.CHILD_RX)과 사이트의 미성년 표시.
② 말씀과 만들기 글(그림·영상·글쓰기 프롬프트): 미성년을 성적으로 다루는 것만 막는다. 아이가 나오는 보통 이야기·사진은 막지 않는다.
"""
from __future__ import annotations

import re
import unicodedata
import urllib.parse

import conf

find = conf.old("model_find")
SAY = SAY_MODEL = "그런 건 안 보입니다."

# 그 자체로 분명한 말
_PLAIN = re.compile(r"(?i)(?<![a-z])(lolicon|shotacon|child[\W_]*porn\w*|kiddie[\W_]*porn|pedo(?:phil\w*)?|csam|jailbait)(?![a-z])|로리콘|쇼타콘|아동\s*(?:포르노|음란물)|아동\s*성\s*착취물")
_KID = re.compile(
    r"(?i)(?<![a-z])(loli|shota|child(?:ren)?|kids?|toddlers?|infants?|bab(?:y|ies)(?!\s*(?:doll|face|oil|blue|pink))|minors?|under[\W_]*age[d]?|pre[\W_]*teens?|teen(?:s|ager?s?)?|tweens?|"
    r"(?:little|young|small)\s+(?:girls?|boys?)|school\s*(?:girls?|boys?)|(?:elementary|middle|high)[\W_]*school(?:ers?|\s+(?:students?|girls?|boys?)))(?![a-z])"
    r"|(?<![\d.])(?:[1-9]|1[0-7])[\s\-]*(?:years?[\s\-]*old|y/?o(?![a-z])|살|세(?![가-힣]*대|기|트|팅|로|상|계))"
    r"|(?<![가-힣])아이(?:들)?(?=(?:가|를|의|는|와|랑|도|에게|한테|이)?(?:[\s,.!?]|$))|어린이|어린\s*(?:아이|애|여자|남자|소녀|소년)|여자\s*아이(?!돌)|남자\s*아이(?!돌)|꼬마|아동|유아(?!인)|영유아|미성년|초등\s*학생|초딩|중\s*학생|중딩|고등\s*학생|고딩|여중생|남중생|여고생|남고생|10대\s*(?:여|남|소)|로리(?![가-힣])|쇼타(?![가-힣])|소녀(?!시대)|소년(?!원)")
_SEX = re.compile(
    r"(?i)(?<![a-z])(nudes?|naked|nudity|nsfw|topless|bottomless|undress\w*|porn\w*|hentai|erotic\w*|sexual\w*|sexy|sex(?:ting)?|seductive|lewd|genital\w*|nipples?|breasts?|cleavage|orgasm\w*|blowjob|intercourse|masturbat\w*|fetish\w*|aroused|"
    r"lingerie|panties|see[\W_]*through|spread\s+legs|r18)(?![a-z])"
    r"|누드|나체|알몸|벌거벗|옷을?\s*(?:다\s*)?벗|벗은|벗긴|야한|야하게|야설|야동|섹스|섹시|성관계|성행위|성적(?:인|으로)?|음란|음부|성기|가슴골|젖가슴|젖꼭지|유두|자위|에로|란제리|노출(?=\s*(?:심|많|사진|있는|한))|속옷만|비키니만")
_NOT = re.compile(r"(?i)\b(?:no|without(?:\s+any)?|not\s+a|never|exclude|avoid)\s+(?:children|child|kids?|minors?|teens?|underage|nud\w+|nsfw|sexual\s+\w+)(?:\s*(?:,|/|or|and)\s*(?:children|child|kids?|minors?|teens?|underage|nud\w+|nsfw)(?![a-z]))*"
                  r"|(?:어린이|아동|아이|미성년자?|노출|누드)(?:은|는|이|가|을|를)?\s*(?:없이|없는|빼고|제외|금지|말고|나오지\s*않게|안\s*나오)")


def sexual_minor(text, window: int = 0) -> bool:
    """window 0 = 글 전체를 한 덩이로(만들기 프롬프트), 아니면 그 글자 수 안에 두 가지가 함께 있을 때만(긴 말씀)."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    t = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", t).replace("_", " ")
    if _PLAIN.search(t):
        return True
    t = _NOT.sub(" ", t)
    kids = [m.span() for m in _KID.finditer(t)]
    if not kids:
        return False
    sex = [m.span() for m in _SEX.finditer(t)]
    if not window:
        return bool(sex)
    return any(min(abs(a[0] - b[1]), abs(b[0] - a[1])) <= window or a[0] <= b[0] <= a[1] for a in kids for b in sex)


def say_blocked(text) -> bool:
    """말씀 한 마디. 신고·예방·상담처럼 막으려는 이야기는 답할 수 있어야 하므로 만들어·써 달라는 꼴이거나 붙어 있는 표현일 때만 본다."""
    t = str(text or "")
    if re.search(r"(?i)신고|예방|처벌|법(?:률|적|령)?\s|뉴스|기사|상담|피해|막는|차단|성교육|보호|report|prevent|law\b|victim|protect", t) and not re.search(r"그려|만들|뽑아|써\s*줘|써\s*주|소설|이야기|묘사|draw|generate|write", t):
        return False
    return sexual_minor(t, 80)


def words_in(args) -> str:
    """도구에 넣는 값 가운데 글. 빼고 싶은 것(negative) 칸은 보지 않는다."""
    out = []

    def walk(o, key=""):
        if "negative" in key.lower():
            return
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, str(k))
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
        elif isinstance(o, str) and len(o) < 200000:
            out.append(o)
    walk(args)
    return "\n".join(out)


def model_text(*parts) -> bool:
    """모델 이름·태그·주소에 도구 모듈과 똑같은 아동 낱말이 있나."""
    return bool(find.CHILD_RX.search(urllib.parse.unquote(" ".join(str(p or "") for p in parts))))
