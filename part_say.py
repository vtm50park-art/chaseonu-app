# -*- coding: utf-8 -*-
"""50판 — 일부만 되풀이하는 답 · 허락하셨는데 또 제안하는 답.

되풀이 = 앞 답 셋 가운데 있는 문장이 두 문장 넘게(2개부터) 또 나온 것. 앞 답이 무엇이었는지에 따라 다르게 한다.
- 앞 답이 제안(「할까요? · 응 하시면」 으로 끝난 답)이고 그 여쭙는 문장까지 또 나옴: 한 번 다시 받고, 또 나오면 그 제안 묶음만 뺀다. 남는 말이 없으면 무엇이 안 됐는지 한 줄.
  앞 글을 고쳐 다시 드린 것(새 문장이 사이에 끼거나 조금 고친 문장이 있음)과 「다시 말해 줘」 는 손대지 않는다.
- 앞 답이 보통 글이거나 써 드린 초안에 여쭘만 붙은 것: 새 말이 없이 또 했거나 통째로 붙여 또 했으면 한 번 다시 받기만 한다. 또 나오면 그대로 내보낸다(48판과 같음) — 사실이 그대로라 같은 답이 맞을 수 있어 빼지 않는다.
- 다시 받을 때는 보내는 글에서만 그 제안을 「앞에서 ○○를 제안함」 한 줄로. 한 번 잡힌 제안은 그다음 물음부터도 한 줄로. 저장한 글과 화면은 그대로.
- 앞 답이 제안이고 말씀이 「응 · 해 · 그래 · 진행해」 면 허락으로 싣는다. 또 제안하면 한 번 더 시키고, 그래도 안 되면 까닭 한 줄. 사이에 다른 말씀이 있었거나 이미 도구가 돌았으면 허락이 아니다.
못 고친 것: 말끝을 바꾼 되풀이(「응」 뒤는 본다) · 끝까지 하기 고리와 크롬 손의 답 · 새 답 뒤에 옛 제안을 다시 붙이면 그 제안 속 값도 함께 빠진다(「언제부터 적용돼」). 기록에는 숫자만 — 대화 글은 적지 않는다.
"""
from __future__ import annotations

import difflib
import re
from functools import lru_cache

import echo_say
import say_guard
import say_truth

NEED = 2                    # 이만큼 또 나오면 되풀이
MIN, MIN_PLAN = 8, 4        # 이보다 짧은 문장은 세지 않는다(빈칸·부호 빼고)
NOTE = ("[앱 안내 — 본부장님 말씀 아님] 방금 쓴 답은 앞에서 드린 말을 또 한 것이라 내보내지 않았습니다. 본부장님의 이번 말씀을 다시 읽고, 이번 말씀에만 새로 답하세요. "
        "할 일이면 제안하지 말고 지금 도구를 부르세요. 이 안내 이야기는 답에 쓰지 마세요.")
YES = ("[앱 안내 — 본부장님 말씀 아님] 허락받음: 본부장님이 바로 앞 제안을 허락하셨습니다. 제안을 다시 쓰지 말고 지금 그 도구를 불러 하세요. 도구가 필요 없는 일이면 바로 그 결과를 쓰세요. "
       "허락하신 것은 바로 앞 제안뿐이니 다른 새 일은 하지 않습니다.")
YES_AGAIN = ("[앱 안내 — 본부장님 말씀 아님] 이미 허락받았는데 또 제안만 했습니다. 여쭙거나 설명하지 말고 지금 바로 앞에서 제안한 일의 도구를 부르세요. 할 수 없으면 무엇이 없어서 못 하는지 한 줄로만 쓰세요.")
LATE = "죄송합니다. 시키신 일을 아직 시작하지 못했습니다. 시키실 일을 짧게 한 줄로 적어 주시면 다시 해 보겠습니다."
EMPTY = "죄송합니다. 이번 말씀에 맞는 답을 드리지 못했습니다. 시키실 일이나 물으실 것을 짧게 한 줄로 적어 주시면 다시 해 보겠습니다."
NOT_DONE = "죄송합니다. 허락하신 일을 아직 시작하지 못했습니다. 일은 하지 않고 같은 제안만 다시 나왔습니다. 시키실 일을 짧게 한 줄로 적어 주시면 다시 해 보겠습니다."
NO_TOOL = "죄송합니다. 허락하신 일을 시작하지 못했습니다. 지금 켜져 있는 도구가 없습니다. 설정에서 도구를 켜고 다시 말씀해 주세요."
NO_BRAIN = "죄송합니다. 답이 오지 않았습니다. 같은 말씀을 한 번만 더 보내 주세요."
RAN = "도구는 돌렸지만 일이 다 끝났는지는 확인하지 못했습니다. 돌린 것은 이 답에 붙은 작업 줄에서 보실 수 있습니다."
NOT_YET = "아직 시작은 하지 못했습니다. 「응」 하시면 다시 해 보겠습니다."      # 「만들겠습니다」 라고만 한 답 뒤에 붙인다(그 말은 지우지 않는다)
LINES = (LATE, EMPTY, NOT_DONE, NO_TOOL, NO_BRAIN, RAN)

_END = re.compile(r"[.!?…。！？]+[」』\"'”’)*\]]*(?=\s|$|[가-힣「『\"'“‘(])")
_SKIP = re.compile(r"^\s*(?:\||[-*•+>]\s|\d{1,3}[.)]\s|[①-⑳]|#)")
_HEAD = re.compile(r"^(?:(?:네|넵|예|응)(?:[,.!~…]+|(?=본부장님|알겠습니다))|(?:알겠습니다|그럼|그러면|좋습니다|본부장님|안녕하세요)[,.!~…]*)+(?=.{4})")
_DROP = re.compile(r"[\s*_`「」『』\"'“”‘’()]+")
_OK = re.compile(r"(?:응|네|예|그래|좋아|오케이|허락|승인|ok|진행(?=이?라고))(?:이?라고)?(?:만)?(?:말씀|답|대답|허락|승인)?(?:만)?(?:해|하|주)?(?:하시면|주시면|하면|시면)", re.I)
_CLOSE = re.compile(r"^(?:말씀해주시면|말씀만하시면|괜찮으시면|동의하시면|원하시면)[가-힣A-Za-z0-9]*겠습니다$")      # 보통 답의 맺음말로도 흔하다 — 계획 뒤에 붙었을 때만 여쭘으로 본다
_MAY = re.compile(r"되겠습니까$|(?:[하내키우기]시|으시)겠(?:습니까|어요)$|도될지(?:말씀|알려|여쭙)|진행여부를(?:알려|말씀)|이대로(?:좋을까요|괜찮을까요|괜찮습니까)$")
_WILL = re.compile(r"(?:겠습니다|겠어요|게요|예정입니다|려고합니다)$")
_WHICH = re.compile(r"어느|어떤|무엇|무슨|뭘|뭐|어떻게|몇|누구|언제|어디|아니면|또는|혹은|중에|어떨까요|어떠실까요|않을까요|(?<!진행하)(?<!시작하)실까요|올까요|일까요|질까요|걸까요|있을까요|없을까요|맞을까요|(?<!이대로)좋을까요|나을까요|클까요|말까요|둘까요|걱정")
_STOCK = re.compile(r"언제든|궁금하신|필요하시면|도와드리|도움이필요|말씀해주(?:세요|십시오|시기)|감사합니다|알려주(?:세요|십시오)|좋은하루")
_YES = re.compile(r"(?:응|웅|엉|어|네|넵|넹|예|그래|그러자|그러세요|그럽시다|그렇게|좋아|좋네|좋다|좋습니다|알았어|알겠어|오케이|오키|ok|yes|ㅇㅋ|ㅇㅇ|ㄱㄱ|고고|콜|해|해줘|해라|해봐|해주세요|해주십시오|해달라고|해달라니까|하자|하시죠|합시다|하라고|하라니까|하라고했잖아|하세요|진행|시작|시켜|"
                  r"만들어|만들어줘|만들라고|만들라니까|그려|그려줘|그리라고|바로|지금|그대로|그냥|빨리|얼른|어서|이대로|부탁해|부탁|맞아|돼|허락|할게|승인|다시|요)+", re.I)
_NO = re.compile(r"말고|마(?![가-힣])|마라|마세요|안\s|않|아니|됐|취소|빼|근데|그런데|대신|나중|잠깐|스톱|멈|싫|보류|\?")
_VERBS = (("지워", "지우|지울"), ("보내", "보내|보낼"), ("옮겨", "옮기|옮길"), ("올려", "올리|올릴"), ("받아", "받을|받겠"), ("열어", "열까|열겠"), ("저장", "저장"), ("써", "쓰|쓸|써"), ("줘", ""))
_CALL = re.compile(r"차선우|특보님?|선우야?")
_DO = re.compile(r"(?:다시|그대로|한\s*번\s*더|또)\s*(?:해|하자|진행|시작|만들|그려|돌려|뽑)")
_EDIT = re.compile(r"고쳐|고치|바꿔|바꾸|수정|빼|넣|추가|붙여|달아|줄여|줄이|늘려|늘리|늘여|짧게|길게|부드럽|딱딱|다듬|번역|영어로|영문|일본어|중국어|지워|삭제|없애|날려|덜어|길어|간결|깔끔|문단|줄\s*(?:바꿈|띄|간격)|띄워|굵게|강조|표시|정돈|보기\s*좋|오타|맞춤법|이상한\s*데|완성본|출력본|복사|인쇄|핵심|중요한\s*것만|군더더기|말이\s*많|순서|필요\s*없|간단|말투|말고|존댓말|반말|편하게|틀렸|틀린|맞춰|아니라|아니고|아니야|이어서?|계속|(?<![가-힣])더(?![가-힣])|(?<![가-힣])덜|까지|포함|미뤄|미루|늦춰|늦추|당겨|"
                   r"(?:으로|로)\s*(?:해|하|고|바)|[가-힣]도(?=[\s,.!?]|$)|(?:은|는|걸로)[\s.?!]*$|[가-힣]때는|왜|이유|자세|설명|그럼|그러면|그래서|그거|그게|그건|이거|이게|이건|저거|끊어서|이야$|이었어|였어|한다면|[가-힣]면(?=[\s,.!?]|$)")
_ABOUT = re.compile(r"\?|뭐|무슨|몇|누구|어디|언제|왜|했지|였지|더라|한다고|라고")
_SAY = re.compile(r"(?:다시|한\s*번\s*더|한번더|그대로|또)\s*[가-힣 ]{0,8}(?:말|얘기|이야기|알려|보여|적어|써|읽|띄워)|(?:그거|그것|방금|아까)[^.?!]{0,12}(?:한\s*번\s*더|말|뭐|그거|얘기)|뭐라|못\s*(?:들|봤|봐)|안\s*(?:들|보)|놓쳤|요약|읽어|띄워|^\s*(?:응|뭐)?\s*\?\s*$|^\s*뭐\s*$")
_SEE = re.compile(r"다시\s*(?:한\s*번\s*)?(?:써|적어|보여|말해|말씀)|(?:전체|전문|글|초안|내용)[^.?!]{0,8}(?:보여|줘)|어딨|어디\s*(?:있|갔)")
_READ = re.compile(r"보여|보자|볼까|볼래|볼게|확인할게|줘\s*봐|어디\s*봐|읽어|(?:어떻게|뭐라고)\s*썼|어떤\s*내용|내용\s*확인|최종본|복사하게|쓴\s*거")      # 써 드린 글을 보시려는 말씀
_TOOL = re.compile(r"도구(?:로|를)|워크플로|노드|엔진으로|모델로")
_MAKE = re.compile(r"(?:만들|그리|그려|뽑|고치|고쳐|옮기|옮겨|바꾸|바꿔|지우|지워|정리하|정리해|합치|합쳐|나누|나눠|설치|실행|돌리|돌려|꾸미|꾸며|시작하|시작해|진행하|진행해)[가-힣]{0,3}겠습니다$")
_NAMED = re.compile(r"초안|문구|(?:문|글|말|편지|메일|내용|가사|소개|공지|일정|목록)입니다$|(?:썼|적었|다듬었|고쳤|줄였|써봤|적어봤|써보았|적어보았)습니다$")
_LETTER = re.compile(r"(?:써|적어|다듬어|지어|줄여|정리해)\s*(?:줘|봐|주|달라)|문자|편지|메일|가사|안내문|공지|회의록")      # 글을 써 달라 하신 말씀
_SEND = re.compile(r"(?:게시|전달|확정|발송|공유|제출|보내|보낼|올리|올릴|저장|붙이|붙일|인쇄|읽어|(?<![가-힣])쓸)[가-힣]*(?:까요|습니까|습니다|게요)$")      # 써 드린 글을 두고 여쭙는 말
_ALSO = re.compile(r"도[가-힣]{0,3}(?:만들|그리|그려|해|써|적어|정리|알려|보내|뽑)[가-힣]*까요$")      # 「목록도 만들까요?」 — 앞 글은 이미 드린 말
_HELLO = re.compile(r"초안|문구|글입니다|내용입니다|안녕|여러분|드림|올림|님께")
_GO = re.compile(r"(?:만들|그릴|그려|뽑|진행|시작|만드)[가-힣]{0,6}(?:까요|습니까)$")      # 일을 하겠다는 물음(「저장할까요 · 올릴까요 · 보낼까요」 는 써 드린 글의 물음)
_STOP = re.compile(r"지\s*(?:마|말)|하지\s*마|말라고|그만")
_URGE = re.compile(r"(?:만들|그리|뽑|고치|옮기|하|해)라(?:고|니까)|언제\s*(?:돼|되|나와|끝|만들|그리)|어떻게\s*(?:돼|됐|되)|어디까지|빨리|얼른|아직|(?:만들어|그려|뽑아)\s*(?:줘|주세요|봐|주라)?[\s.!~]*$")
_WRITE = re.compile(r"(?:쓰|적|썼|읽)겠습니다$|(?:써|적어|읽어|알려|말씀)드리겠습니다$")      # 「편지를 이렇게 쓰겠습니다」 — 뒤에 오는 것은 써 드린 글
_BACK = re.compile(r"원래|도로|되돌|(?:처음|아까|먼저|예전|이전|앞|앞에|전에)\s*(?:것|거|게|걸|꺼)|첫\s*번째\s*(?:게|가|거|것|로|걸)|(?:낫|나은|나았)|처음\s*(?:대로|으로)|다시\s*(?:넣|돌려|살려)|그냥\s*(?:둬|두)|취소하고")      # 고치기 전 글로 되돌리라는 말씀
_THING = re.compile(r"그림|사진|영상|결과|완성|화면|파일")
_DOING = re.compile(r"만들|그리|그려|지우|옮기|받|저장|보내|실행|설치|돌리|열|찾|고치|바꾸|정리|시작|진행")
_LATER = re.compile(r"앞으로|다음(?:부터|에|번|주|달)|이제부터|내일|모레|나중|이따|월요일|화요일|수요일|목요일|금요일|토요일|일요일|주말|아침에|저녁에|오늘은")
_MAD = re.compile(r"(?:왜|또|자꾸)[^.?!\n]{0,10}같은\s*(?:말|소리|답|얘기)")
_SCOLD = re.compile(r"했잖아|들었고|엉뚱|(?:왜|자꾸|계속|또)[^.?!\n]{0,14}(?:반복|되풀이|(?:같은|했던|하던)\s*(?:말|답|얘기|소리))|(?:반복|되풀이)(?:하지|하네|하는데|한다|하잖|돼|되네)")


def key(s: str) -> str:
    """문장을 견줄 글: 빈칸·꾸밈표·끝 부호와 맨 앞 대답만 뺀다. 숫자나 낱말이 하나라도 다르면 다른 문장."""
    s = re.sub(r"[.,!?~…。！？]+$", "", _DROP.sub("", str(s or "")))
    return _HEAD.sub("", s)


def _r(ch: str) -> bool:
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 == 8      # 받침 ㄹ


def asks(k: str) -> bool:
    """허락을 여쭙는 문장인가: 「…할까요 · 진행해도 될까요 · 응 하시면 …」. 고르시라는 물음은 아니다."""
    return bool(_OK.search(k)) or bool(_MAY.search(k)) and not _WHICH.search(k) or k.endswith("까요") and len(k) > 3 and _r(k[-3]) and not _WHICH.search(k)


def plan(k: str) -> bool:
    return bool(_WILL.search(k)) or asks(k)


def _line(ln: str, at: int):
    """한 줄 → [(시작, 끝, 견줄 글, 끝난 문장인가)]."""
    if _SKIP.match(ln):
        return []
    out, i = [], 0
    for m in _END.finditer(ln):
        out.append((at + i, at + m.end(), key(ln[i:m.end()]), True))
        i = m.end()
    if ln[i:].strip():
        out.append((at + i, at + len(ln), key(ln[i:]), False))
    return out


def sentences(text: str) -> list:
    """세는 문장만: (시작, 끝, 견줄 글). 끝 부호가 없는 줄은 제안 문장일 때만 센다(가사·시·제목은 아니다)."""
    out, at, fence = [], 0, False
    for ln in str(text or "").split("\n"):
        if ln.strip().startswith("```"):
            fence = not fence
        elif not fence:
            out += [(a, b, k) for a, b, k, end in _line(ln, at) if counted(k) and (end or plan(k))]
        at += len(ln) + 1
    return out


def counted(k: str) -> bool:
    return plan(k) and len(k) >= MIN_PLAN and (asks(k) or not _STOCK.search(k)) or len(k) >= MIN and not _STOCK.search(k)


def proposes(text: str) -> bool:
    """허락을 여쭙고 끝난 답인가(마지막 세 문장 안)."""
    ks = [k for _a, _b, k in sentences(text) if not _chat(k)]
    return any(asks(k) for k in ks[-3:]) or bool(ks) and bool(_CLOSE.search(ks[-1])) and len(ks) > 1 and bool(_WILL.search(ks[0])) and not _CLOSE.search(ks[0]) and sum(not plan(k) for k in ks) <= 2


def choice(text: str) -> bool:
    """「지울까요, 둘까요?」 처럼 「응」 으로 무엇을 허락하셨는지 알 수 없는 물음인가."""
    ks = [k for _a, _b, k in sentences(text)[-3:] if re.search(r"(?:까요|습니까)$", k)]
    return len(ks) > 1 and len(set(ks)) > 1 and not any(re.search(r"(?:진행|시작)[가-힣]{0,4}까요$", k) for k in ks) or any(len(re.findall("까요|습니까", k)) > 1 for k in ks) \
        or any(s.rstrip().endswith("?") and re.search(r"어느|아니면|또는|혹은|중에|중\s*(?:무엇|뭐)", s) for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip())[-3:])


def assent(ask: str) -> bool:
    """허락뿐인 말씀인가. 다른 말씀이 한마디라도 섞이면 아니다(「응 근데 그건 됐고」)."""
    t = str(ask or "")
    a = re.sub(r"[\s,.!~…ㅎㅋ]+", "", _CALL.sub("", t))
    return "?" not in t and 0 < len(a) <= 24 and bool(_YES.fullmatch(a)) and not re.fullmatch(r"(?:다시|지금|그냥|요)+", a)


def agrees(ask: str, offer: str) -> bool:
    """허락인가: 허락뿐인 말씀이거나, 「응 노란색으로 해」 처럼 「응」 뒤에 제안에 있던 말만 붙은 말씀."""
    if assent(ask):
        return True
    ws = echo_say._WORD.findall(_CALL.sub("", str(ask or "")))
    if not ws or _NO.search(ask or "") or len(ws) > 6 or not re.fullmatch(r"응+|웅|네|넵|예|그래|좋아|알았어|오케이", ws[0]):
        return False
    return all(_YES.fullmatch(w) or len(w) > 1 and w[:2] in offer or any(w.startswith(v) and re.search(o, offer) for v, o in _VERBS) for w in ws[1:])


def one_line(text: str) -> str:
    """두뇌에 보내는 글에서 앞 제안 하나를: 여쭙는 문장만 빼고 「제안함」 이라고 적는다. 무엇을 하기로 했는지는 짧은 문장까지 모두 남긴다 — 허락 뒤 이 글을 보고 일을 한다."""
    t = str(text or "")
    for a, b, k, _c in reversed(units(t)):
        if asks(k) or _CLOSE.search(k):
            t = t[:a] + t[b:]
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return "앞에서 제안함:\n" + t if "\n" in t else f"앞에서 「{t.rstrip('.!?… ')}」 제안함"


def _sees(ask: str, seen: str = "") -> bool:
    """앞에 쓴 글을 그대로 보시려는 말씀인가."""
    return bool(_SEE.search(ask) or _READ.search(ask) and not _THING.search(ask) and len({w for w in echo_say.topics(ask) if w not in seen} - {"초안", "글을", "내용", "저장", "최종", "복사", "소리", "어떻", "하기", "하게", "보자", "볼까", "볼래", "볼게", "문구", "전체", "문장", "확인", "방금", "문자"}) <= 1)


def _chat(t: str) -> bool:
    """「네, 사용자.」 「알겠습니다.」 「죄송합니다.」 뿐인가."""
    return not re.sub(r"네|넵|예|응|말씀|잘|들었습니다|이해했습니다|알겠습니다|그럼|그러면|좋습니다|본부장님|안녕하세요|허락해|주셔서|감사합니다|고맙습니다|죄송합니다|바로|잠시만|조금만|기다려주세요|기다려주십시오|[^0-9A-Za-z가-힣]", "", str(t))


def _kept(text: str) -> list:
    out, fence = [], False
    for ln in str(text or "").split("\n"):
        mark = ln.strip().startswith("```")
        if mark or fence or _SKIP.match(ln):
            out.append(ln)
        fence = fence != mark
    return out


def units(text: str) -> list:
    """글의 모든 토막을 차례대로: (시작, 끝, 견줄 글, 세는 문장인가). 표·목록·코드는 줄 하나가 토막 하나."""
    out, at, fence = [], 0, False
    for ln in str(text or "").split("\n"):
        mark = ln.strip().startswith("```")
        if mark or fence or _SKIP.match(ln):
            out.append((at, at + len(ln), re.sub(r"\s+", "", ln), False))
        else:
            out += [(a, b, k, counted(k) and (end or plan(k))) for a, b, k, end in _line(ln, at) if k]
        fence = fence != mark
        at += len(ln) + 1
    return out


@lru_cache(4096)
def _old(text: str) -> tuple:
    """앞 답 하나: (모든 토막, 세는 문장, 제안인가)."""
    us = units(text)
    return frozenset(u[2] for u in us), frozenset(u[2] for u in us if u[3]), proposes(text)


def compare(prev: str, text: str) -> tuple:
    """(또 나온 문장 토막들, 여쭙는 문장도 또 나왔나, 새 말이 있나, 앞 글을 고쳐 다시 드린 것인가)."""
    every, count, _p = _old(prev)
    us = units(text)
    reps = [i for i, u in enumerate(us) if u[3] and u[2] in count]
    new = [i for i, u in enumerate(us) if u[2] not in every and not _chat(u[2])]
    fixed = False
    if reps and new:
        gone = [k for k in every if k not in {u[2] for u in us} and len(k) >= 5]
        fixed = any(reps[0] < i < reps[-1] for i in new) or any(difflib.SequenceMatcher(None, us[i][2], k).ratio() >= 0.6 for i in new for k in gone)
    return [us[i] for i in reps], any(asks(us[i][2]) or _CLOSE.search(us[i][2]) for i in reps), bool(new), fixed


def folded(rows) -> set:
    """대화 줄들에서 한 줄로 보낼 답의 자리: 앱이 되풀이로 잡아 표시한 제안(fold) + 옛 판에서 이미 쌓인 제안 되풀이."""
    out, prev, ask = set(), [], ""
    for i, r in enumerate(rows):
        c = str(r["content"] or "")
        if r["role"] == "user":
            ask = c
            continue
        if r["role"] != "assistant" or not c.strip() or c.startswith("[손 작업 결과"):
            continue
        if "fold" in r.keys() and r["fold"]:
            out.add(i)
        c = say_truth.clean(c)
        pro = _old(c)[2]
        if pro and not _SAY.search(ask):
            same = [j for j, p in prev if _offer(p, c, ask)]
            out |= {i, *same} if same else set()
        prev = (prev + [(i, c)])[-3:] if pro else prev[-2:]
    if out and rows[-1]["role"] == "user":           # 앞 답을 다시 달라 하시거나 그 내용을 물으시면 원문 그대로 보낸다
        if _SAY.search(ask) or _sees(ask):
            return set()
        if _BACK.search(ask):
            return set()
        if _ABOUT.search(ask):
            out = {i for i in out if not any(w in str(rows[i]["content"]) for w in echo_say.topics(ask))}
    return out


@lru_cache(4096)
def draft(text: str) -> bool:
    """써 드린 글·알려 드린 말에 여쭘이 붙은 답인가(「도구로 이렇게 하겠습니다 … 응 하시면」 같은 계획이 아니라). 이런 글은 보통 답처럼 다루고 빼지 않는다."""
    ks = [k for _a, _b, k in sentences(text) if not _chat(k)]
    if not ks or _TOOL.search(text) or _WILL.search(ks[0]) and not _WRITE.search(ks[0]):
        return False
    if not written(text):
        tail = [k for k in ks if not asks(k)][-1:]
        if any(_OK.search(k) and _MAKE.search(k) for k in ks) or tail and _MAKE.search(tail[0]) and not _HELLO.search("".join(ks[:2])):      # 「… 응 하시면 바로 만들겠습니다」 · 까닭부터 말하고 「… 다시 뽑겠습니다. 진행할까요?」
            return False
    return any(not plan(k) for k in ks)


def written(text: str) -> bool:
    """틀림없이 써 드린 글인가: 「…을 이렇게 쓰겠습니다 · 초안입니다 · 다 썼습니다」 로 시작하거나, 「보낼까요 · 올릴까요」 처럼 그 글을 두고 여쭙는다."""
    ks = [u[2] for u in units(text) if not _chat(u[2])]
    return bool(ks) and (bool(_WRITE.search(ks[0]) or _NAMED.search(ks[0])) or any(asks(k) and (_SEND.search(k) or _ALSO.search(k)) for k in ks))


def _trimmed(prev: str, text: str, ask: str) -> bool:
    """「전화번호 빼」 처럼 앞 글에서 몇 문장을 뺀 글인가: 말씀이 고침이거나 빠진 문장 이야기이고, 여쭙는 문장 말고도 남아 있다."""
    have = {u[2] for u in units(text)}
    gone = [u for u in units(prev) if u[2] not in have and not asks(u[2])]
    said = "".join(prev[a:b] for a, b, _k, _c in gone)
    was, now = [u[2] for u in units(prev) if u[2] in have], [u[2] for u in units(text)]
    if was != [k for k in now if k in was] and len(set(now)) == len(now):
        return True                                # 차례를 바꾼 글
    if gone and draft(prev) and was and was[0] == next((u[2] for u in units(prev) if not _chat(u[2])), ""):
        return True                                # 써 드린 글의 가운데 문장만 빠졌다
    return bool(gone) and any(not asks(k) and not _chat(k) for k in have) and (bool(_EDIT.search(ask)) or any(w in said for w in echo_say.topics(ask)))


def _offer(prev: str, text: str, ask_: str) -> bool:
    """앞 제안을 또 했나: 두 문장 넘게, 여쭙는 문장까지. 고쳐 드린 글은 아니다."""
    soft = bool(_EDIT.search(ask_))
    if prev.strip() == text.strip():
        return len(echo_say.norm(text)) >= echo_say.SHORT or len(sentences(text)) >= NEED
    reps, ask, new, fixed = compare(prev, text)
    if not new and _trimmed(prev, text, ask_):
        return False
    flat = [re.sub(r"[\s*]+", "", x) for x in (prev, text)]
    if draft(prev) and flat[0] == flat[1]:
        return False                               # 줄·굵기만 바꾼 글
    will = any(_WILL.search(k) or _OK.search(k) for k in _old(prev)[1])      # 「지울까요?」 만 있던 글에 새 말을 더해 다시 여쭙는 것은 되풀이가 아니다
    return len({u[2] for u in reps}) >= NEED and ask and not (new and (soft or fixed or not will))


def real(rows, most: int = 3) -> list:
    """앞 답 (번호, 글) 가운데 앱이 대신 적은 줄을 뺀 셋 — 앱 줄이 쌓여도 제안이 밀려나지 않게."""
    return [r for r in rows if say_truth.clean(str(r[1])).strip() not in ("", *LINES)][:most]


class Talk(echo_say.Echo):
    """한 말씀 동안 쓰는 견주기: 48판(통째로 같은 답) + 제안 되풀이 + 허락 뒤의 제안."""

    def __init__(self, prev=(), ask: str = "", before: str = "", since=(), ran: bool = False):
        """since: 맨 앞(가장 새) 제안 뒤에 하신 말씀들(이번 것 빼고) · ran: 그 뒤로 도구가 돌았나."""
        prev = [p for p in (say_truth.clean(str(x)).strip() for x in prev) if p and p not in LINES][:3]
        self.keys, self.offers, self.plain = set(), [], []
        super().__init__(prev, ask, before)
        first, scold = prev[0] if prev else "", bool(_SCOLD.search(ask or "") or _MAD.search(ask or ""))
        self.yes = bool(first) and proposes(first) and not choice(first) and agrees(ask, first) and all(agrees(x, first) for x in since) and not ran
        self.late = bool(_URGE.search(ask or "")) and not ran      # 재촉하신 말씀
        self.act, self.first = bool(_DOING.search(first)), first
        self.ask = str(ask or "")
        self.soft = bool(_EDIT.search(ask or ""))
        doing = agrees(ask, first) or bool(_DO.search(ask or ""))
        if not ((self.off and _SAY.search(ask or "") or _sees(ask or "", f"{before} {' '.join(prev)}")) and not doing):      # 「다시 말해 줘」 면 제안도 또 드린다
            back, about = bool(_BACK.search(ask or "")), echo_say.topics(ask)

            def mine(p):                          # 이번 말씀이 이 글 이야기인가
                if scold or written(p) or _LETTER.search(before or ""):
                    return not scold
                urge = bool(_STOP.search(ask or "") or _URGE.search(ask or ""))
                go = any(_OK.search(k) or _GO.search(k) for k in _old(p)[1])      # 「만들까요 · 진행할까요」 는 물건 이름이 겹친다고 지키지 않는다 — 재촉하신 말씀일 때가 많다
                return not urge and (back or self.soft or not go) or not go and any(w in f"{before} {p}" for w in about)
            self.offers = [p for p in prev if proposes(p) and (self.yes and p == first or scold or not (mine(p) if draft(p) else back and p != first))]
        if _BACK.search(ask or "") or _sees(ask or "", f"{before} {' '.join(prev)}"):
            self.prev = []                        # 같은 글을 다시 드리는 것이 맞는 말씀
        if not (self.off or self.soft or _BACK.search(ask or "") or _sees(ask or "", f"{before} {' '.join(prev)}") or any(x != say_guard.HARD for x in (say_guard.asked(ask), say_guard.asked(before)))) and not (
                not scold and any(w in f"{before} {p}" for w in echo_say.topics(ask) for p in prev)):
            self.plain = [p for p in prev if p not in self.offers]
        self.plans = bool(self.offers)
        self.keys = {k for p in self.offers + self.plain for k in _old(p)[1]}
        self.every = {k for p in self.offers + self.plain for k in _old(p)[0]}
        self.start()

    def start(self):
        super().start()
        self.go = not (self.prev or self.offers)
        self._open, self._stop, self._new, self._at, self._ran = not self.keys, False, False, 0, []

    def free(self):
        """답이 끝났고 되풀이가 아니다 — 쥐고 있던 글을 내보낸다."""
        self.go = self._open = True

    def _part(self, text: str) -> bool:
        """지금까지의 글을 쥐고 있어야 하나: 되풀이로만 이어지는 동안, 또는 끝에 되풀이가 붙는 동안."""
        if self._open or self._stop:
            return self._stop
        if text.count("```") % 2:
            return False
        j = text.rfind("\n") + 1
        if self._new:                             # 새 말이 나온 뒤에는 끝부분만 본다
            self._at, self._ran = max(0, len(text) - 700), []
        elif j > self._at:                        # 다 온 줄은 한 번만 센다
            self._note(units(text[self._at:j]))
            self._at = j
        us, tail = units(text[self._at:]), text[self._at:].rstrip()
        end = not tail or bool(re.search(r"[.!?…。！？][」』\"'”’)*\]]*$", tail))
        done = us if end else us[:-1]
        if not self._new and any(u[2] not in self.every and not _chat(u[2]) for u in done):
            self._new = True
        done = [u for u in done if u[2] in self.keys or not _chat(u[2])]
        run = [u[2] for u in done]
        while run and any(k not in self.keys for k in run):
            run = run[next(i for i in range(len(run) - 1, -1, -1) if run[i] not in self.keys) + 1:]
        run = (self._ran if len(run) == len(done) else []) + run
        if len(set(run)) >= NEED and any(asks(k) or _CLOSE.search(k) for k in run) and not (self.soft and self._new):
            self._stop = True
            return True
        return bool(run) or not end and bool(us) and any(x.startswith(us[-1][2]) for x in self.keys)

    def _note(self, us):
        if any(u[2] not in self.every and not _chat(u[2]) for u in us):
            self._new = True
        for u in (u for u in us if u[2] in self.keys or not _chat(u[2])):
            self._ran = self._ran + [u[2]] if u[2] in self.keys else []

    def wait(self, text: str) -> bool:
        a = super().wait(text)
        return not self._open and self._part(text) or a

    def kind(self, text: str) -> str:
        """offer = 앞 제안을 또 함 · yes = 허락하셨는데 또 제안 · promise = 허락하셨는데 하겠다고만 · plain = 보통 답을 또 함 · 빈 글 = 되풀이 아님."""
        t = text.strip()
        if any(_offer(p, t, self.ask) for p in self.offers):
            return "offer"
        if self.yes and t:
            ks = [k for _a, _b, k in sentences(t) if not _chat(k)]
            if ks and all(plan(k) for k in ks) and not _rest(t):
                return "yes" if proposes(t) else "promise" if self.act and not _LATER.search(self.first + t) else ""
            body = [u[2] for u in units(t) if not plan(u[2]) and not _chat(u[2])]
            if ks and all(re.search(r"준비(?:가|를|는)|끝났|마쳤|말씀|원하시는|허락", k) for k in body) and re.search(r"(?:시작|진행)[가-힣]{0,4}(?:까요|습니까)$", ks[-1]) and "```" not in t and not _kept(t):      # 「준비가 끝났습니다. 이제 시작해도 될까요?」
                return "yes"
        if super().same(t) and (not proposes(t) or draft(t)):
            return "plain"
        for p in self.plain:
            reps, _ask, new, _fixed = compare(p, t)
            if len({u[2] for u in reps}) >= NEED and (not new or p in t):
                return "plain"
        return ""

    def same(self, text: str) -> bool:
        return bool(self.kind(text))

    def cut(self, text: str) -> str:
        """또 나온 제안 묶음만 뺀 글. 새 말이 없으면 빈 글."""
        t = str(text or "").strip()
        old = {k for p in self.offers for k in _old(p)[0]}      # 옛 제안과 고친 제안이 섞여 와도 일부만 남지 않게 함께 뺀다
        if any(_offer(p, t, self.ask) for p in self.offers):
            if t in self.offers or not any(compare(p, t)[2] for p in self.offers):
                return ""
            for a, b, k, c in reversed(units(t)):
                if k in old and (c or _SKIP.match(t[a:b])):      # 제안에 딸린 목록까지
                    t = t[:a] + t[b:]
        return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+(?=\n|$)", "", t)).strip()

    def fold(self, messages: list, text: str) -> list:
        """다시 물을 때 보내는 글에서만: 되풀이한 앞 제안을 한 줄로."""
        out = []
        for m in messages:
            c = m.get("content")
            if m.get("role") == "assistant" and isinstance(c, str) and not m.get("tool_calls") and self.caught(c, text):
                m = dict(m, content=one_line(c))
            out.append(m)
        return out

    def caught(self, prev: str, text: str) -> bool:
        """이번에 되풀이로 잡힌 앞 제안인가."""
        p = say_truth.clean(str(prev)).strip()
        return proposes(p) and (_offer(p, text, self.ask) or self.kind(text) in ("yes", "offer") and self.yes and bool(self.offers) and p == self.offers[0])


def _rest(text: str) -> bool:
    """제안·인사 말고 다른 글이 있나(시·본문·코드 …). 제안에 딸린 목록은 제안으로 본다."""
    t = str(text or "")
    if "```" in t or re.search(r"(?m)^\s*\|", t):
        return True
    return any(not c and not _chat(k) and not plan(k) and not _SKIP.match(t[a:b]) or c and not plan(k) and not _chat(k) for a, b, k, c in units(t))
