# -*- coding: utf-8 -*-
"""56판 — 글자만 조금 바꿔 앞 답을 또 하는 것 · 한 답 안에서 같은 단락 두 번.

앞 답과 견주기(kind). 잡혀도 48판과 같다 — 한 번 다시 받고, 또 같으면 처음 답 그대로. 답을 자르거나 고치지 않는다.
- same  뜻이 그대로: 인사·줄·부호·문장 끝(합니다/해요)만 다르고 문장이 모두 같다. 말투나 줄을 바꿔 달라 하신 말씀이면 아니다.
- row   한 문장(목록 한 줄)만 다르다: 앞 답과 상관없는 새 물음일 때만. 숫자나 낱말 하나만 바뀐 줄 · 새 줄에 이번 말씀의 낱말이 든 것 · 코드는 아니다.
- words 문장을 새로 썼지만 낱말이 거의 다 앞 답의 것: 앞 답에 없던 숫자가 있거나 이번 말씀의 낱말이 들어 있으면 아니다.
한 답 안(Once): 같은 단락(두 문장 넘는 줄, 또는 40자 넘는 줄)이나 그 묶음이 글자 그대로 바로 이어 또 오면 둘째를 내보내지 않는다. 사이에 제목이나 다른 말이 끼면 지우지 않는다. 가사·시·대본·편지, 「두 번」 이라 하신 말씀, 코드·표·목록·인용·제목은 손대지 않는다.
가 → 나 → 가: 답 끝에서 앞의 긴 단락으로 글자 그대로 되돌아간 것도 둘째를 뺀다. 단 가리키는 말(제목·이름표·번호·「…도 같습니다」)이 하나도 없고 여러 가지를 나란히 부르지 않으셨을 때만.
두 번 물어도 같은 답이면 그 답을 드린다. 「같은 말이 또 나와 멈췄습니다」 한 줄로 바꾸는 때는 part_say 의 stuck 에 적었다.
못 잡는 것: 낱말까지 새로 고른 되풀이 · 같은 이야기를 이어서 물으셨을 때 일부만 겹친 되풀이 · 짧은 답 · 짧은 줄로만 된 단락 두 번 · 한 답 안에서 다른 말을 사이에 두고 같은 단락 두 번 가운데 위의 좁은 조건을 벗어난 것(맞는 답일 수 있어 지우지 않는다). 기록에는 숫자만.
"""
from __future__ import annotations

import copy
import difflib
import re
from collections import Counter
from functools import lru_cache

SHORT, PARA, HALF = 20, 40, 30
NOTE = ("[앱 안내 — 본부장님 말씀 아님] 방금 쓴 답은 앞에서 이미 드린 답을 글자만 바꿔 또 한 것이라 내보내지 않았습니다. 본부장님의 이번 말씀을 다시 읽고, 이번 말씀에만 새로 답하세요. "
        "앞 답과 달라진 것이 있으면 달라진 것만, 할 일이면 지금 도구를 부르세요. 그 답이 이번 말씀에 꼭 맞는 답이면 그대로 다시 쓰세요. 이 안내 이야기는 답에 쓰지 마세요.")
# 다시 물어도 앞 답이 또 나왔을 때 대신 드리는 사실 한 줄. 이어서 나오면 다른 것으로 — 이 줄도 되풀이하지 않는다
STUCK = ("죄송합니다. 같은 말이 또 나와 멈췄습니다.",
         "죄송합니다. 다시 물어도 앞에서 드린 말만 나와 띄우지 않았습니다.",
         "죄송합니다. 이번에도 새 답이 나오지 않았습니다. 새 대화에서는 앞 이야기와 떨어져 답할 수 있습니다.",
         "죄송합니다. 아직 새 답이 나오지 않습니다. 설정에서 다른 두뇌로 바꾸는 길이 있습니다.")
STUCK_PIC = "그림은 나왔습니다. 함께 쓴 글은 앞에서 드린 말과 같아 뺐습니다."
SCOLD = re.compile(r"(?:같은|똑같은|했던|하던|그)\s*(?:말|소리|답|얘기)(?:을|만|이)?\s*(?:하네|하냐|하지|해$|해[?!.]|하고|또|나오|나와|이잖|잖|좀\s*그만)|(?:반복|되풀이)|또\s*(?:그래|그\s*(?:말|소리|답))")
_END = re.compile(r"(?<=[.!?…])[」』\"'”’)*\]]*\s+|\n+")
_BUL = re.compile(r"^\s*(?:[-*•·+>]|\d{1,3}[.)]|[①-⑳]|#{1,6})\s+")
_WORD = re.compile(r"\d+(?:[.,:]\d+)*|[A-Za-z]+|[가-힣]+")
_KNUM = re.compile(r"[영일이삼사오육칠팔구십백천만억]{2,}")      # 이십 · 천구백만
_MARK = re.compile(r"[✅☑✔✓⬜☐❌✗○●×%]")
_NUM = re.compile(r"\d+(?:[.,:]\d+)*")
_CHAT = re.compile(r"네|넵|예|응|말씀|잘|들었습니다|이해했습니다|확인했습니다|알겠습니다|알겠어요|그럼|그러면|좋습니다|좋아요|본부장님|안녕하세요|감사합니다|고맙습니다|죄송합니다|죄송해요|바로|다시|잠시만|조금만|기다려주세요|기다려주십시오|드리겠습니다|드릴게요|(?:답|정리|알려|말씀)(?:해)?(?=드리|드릴)|[^0-9A-Za-z가-힣]")
_STOCK = re.compile(r"언제든|궁금하신|필요하시면|더필요한|도움이필요|도와드리|좋은하루")
_LEAD = re.compile(r"말씀이시|말씀하신|물으셨|물어보신|궁금하시|답변|답을드리|정리해드|알려드|말씀드리")
_SHAPE = re.compile(r"고쳐|고치|바꿔|바꾸|수정|다듬|번역|영어|영문|일본어|중국어|말투|말고|존댓말|높임|반말|편하게|부드럽|딱딱|공손|정중|친근|자연스|짧게|길게|간결|깔끔|줄여|줄이|늘려|한\s*줄|줄로|문단|줄\s*(?:바꿈|띄|간격|나눠)|띄워|굵게|강조|정돈|보기\s*(?:좋|편)|읽기|오타|맞춤법|완성본|최종|끊어|나눠|이어서|번호\s*(?:를|로)?\s*(?:붙|매)|기호|글머리|이모|크게|작게")
_REDO = re.compile(r"써\s*(?:줘|봐)|적어|정리|요약|간단|복사(?!기)|인쇄(?!기|소)|출력|순서|차례|표로|목록으로|확인")      # 새 일을 시키시는 말로도 흔하다 — 앞 답 이야기일 때만
_SURE = re.compile(r"확실|정말|진짜|맞아|맞지|맞나|맞는|정확|그래\?|그렇지|틀림없")
_ASKS = re.compile(r"\?|뭐|무엇|무슨|몇|언제|어디|누구|어때|어떻|어느|얼마|왜|추천|골라|알려|찾아|만들|지어|그려|해\s*(?:줘|봐|주)|써\s*줘|까\s*$|지\s*$|나\s*$|냐")
_CODE = re.compile(r"```|^\s*\|", re.M)
_SKIP = re.compile(r"^\s*(?:\||[-*•+>]\s|\d{1,3}[.)]\s|[①-⑳]|#|https?://)")
# 가 → 나 → 가: 무엇에 대한 글인지 가리키는 말(제목 · 이름표 · 차례 · 「…도 같습니다」). 하나라도 있으면 같은 글이 맞는 답일 수 있다
_POINT = re.compile(r"^\S{1,8}도(?=\s)|도\s+(?:이|그|비|마|똑)|같습|같아|같은|같이|마찬가지|똑같|역시|다르지|비슷|이렇|이러|다음|번째|첫째|둘째|셋째|먼저|이번엔|한편|반대로|경우|쪽|요일|층|단계|호기|지점|님|에게|한테|께|질문|답변|예시|[:：]|\d|\*\*|[「『<\[(]")
_MANY = re.compile(r"[가-힣](?:이랑|랑|하고)\s*[가-힣]|[가-힣](?:과|와|및)\s+[가-힣]|[,·/&]|별로|별\s|마다|각|모두|전부|둘|셋|(?<![가-힣])(?:두|세|네|여러)\s|층|요일|단계|순서|차례|비교|차이|(?<![가-힣])[가-힣]{1,3}(문|팔|옷|날|층|월|동|반|호|집|편|쪽)\s+[가-힣]{1,3}\1")
_TWICE = re.compile(r"(?:두|세|네|다섯|여러|\d+)\s*(?:번|통|벌|부|개|장|가지)|[가-힣](?:이랑|하고)\s|반복|되풀이|앞뒤로?|같은\s*(?:말|글|문장|인사)|처음(?:과|이랑)\s*끝|발표문|연설문|각각|따로|똑같이|그대로|번역|원문|비교")
WRITTEN = re.compile(r"초안|문구|(?<![가-힣])글(?![가-힣]{2})|안내|소개|회의록|보고서|건배사|인사말|사과문|답글|문자|편지|메일|공지|가사|대본|축사|이름\s*(?:지어|추천)")      # 써 드린 글을 달라 하신 말씀 — 고쳐 드린 것일 때가 많다
_PIECE = re.compile(r"가사|노래|후렴|작사|(?<![가-힣])시(?![가-힣])|구호|응원|대본|대사|스크립트|멘트|편지|메일|문자|공지|안내문|소설|이야기\s*(?:하나|한\s*편|지어|써|만들|해)|동화|(?<![가-힣])기도|연설|축사|주문서|양식|서식")
_STOP = set("있습 있어 있는 있으 없습 없는 합니 하는 하시 하고 하면 해요 했습 됩니 되는 되고 돼요 입니 그리 또한 그래 하지 것이 것은 것을 것도 정도 이렇 그렇 드립 드리 드릴 주세 주시 보세 좋습 좋아 좋은 좋을 편이 이나 에서 으로 이고".split()) | set("이그저안못더좀잘다또꼭참한두세네수것때등및제를을은는가도로에의와과면")


def norm(t) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ]+", "", str(t or ""))


def _cut(ch: str) -> tuple:
    n = ord(ch) - 0xAC00
    return n // 588, n % 588 // 28, n % 28


def _put(a: int, b: int, c: int = 0) -> str:
    return chr(0xAC00 + a * 588 + b * 28 + c)


_BACK = {1: 0, 6: 20, 9: 8, 10: 11, 14: 13}      # 해→하 · 져→지 · 와→오 · 돼→되 · 줘→주


def stem(w: str) -> str:
    """문장 끝 낱말에서 말끝만 뗀 줄기: 됩니다·돼요·된다 → 되, 맑습니다·맑아요 → 맑. 지난 일(었)과 아닌 말(안·않·없)은 남는다."""
    if len(w) < 2 or not re.fullmatch(r"[가-힣]+", w):
        return w
    if re.search(r"(?:세요|십시오)$", w):
        s = re.sub(r"(?:세요|십시오)$", "시", w)
    elif re.search(r"게요?$", w) and len(w) > 2 and _cut(w.rstrip("요")[-2])[2] == 8:      # 할게요 = 하겠습니다
        a, b, _c = _cut(w.rstrip("요")[-2])
        s = w.rstrip("요")[:-2] + _put(a, b)
    elif re.search(r"니[다까]$", w) and len(w) > 2 and _cut(w[-3])[2] == 17:
        a, b, _c = _cut(w[-3])
        s = w[:-3] if w[-3] == "습" else w[:-3] + _put(a, b)
    elif w[-1] == "요":
        s = re.sub(r"(?:지|네|군|는데|거든)$", "", w[:-1])
        s = re.sub(r"(?:이에|예)$", "이", s)
        if len(s) > 1 and s[-1] in "라러" and "가" <= s[-2] <= "힣" and _cut(s[-2])[2] == 8:      # 올라요 → 오르
            a, b, _c = _cut(s[-2])
            s = s[:-2] + _put(a, b) + "르"
        elif len(s) > 1 and s[-1] in "아어여":
            s = s[:-1] + ("이" if s[-1] == "여" else "")
        elif s and _cut(s[-1])[2] == 0 and _cut(s[-1])[1] in _BACK:
            a, b, _c = _cut(s[-1])
            s = s[:-1] + _put(a, _BACK[b])
    elif re.search(r"(?:한|된|는|인)다$", w):
        a, b, _c = _cut(w[-2])
        s = w[:-2] if w[-2] == "는" else w[:-2] + _put(a, b)
    elif w[-1] == "다":
        s = w[:-1]
    else:
        return w
    s = re.sub(r"(?<=.)겠$", "", s)
    if len(s) > 1 and s[-1] == "우":                # 뜨거워요 = 뜨겁습니다
        s = s[:-1]
    if s and _cut(s[-1])[2] in (17, 19, 7, 8):       # 낫습니다/나아요 · 돕습니다/도와요 · 줄어듭니다/줄어들어요
        a, b, _c = _cut(s[-1])
        s = s[:-1] + _put(a, b)
    return s or w


def _chat(s: str) -> bool:
    return not _CHAT.sub("", re.sub(r"\s+", "", s)) or bool(_STOCK.search(re.sub(r"\s+", "", s)))


@lru_cache(2048)
def parts(text: str) -> tuple:
    """문장(줄)마다 (견줄 글, 원래 글). 인사와 「언제든 말씀해 주세요」 는 뺀다."""
    out = []
    for s in (x for ln in str(text or "").split("\n") for x in _END.split(_BUL.sub("", ln))):
        s = s.strip()
        ws = _WORD.findall(s)
        if not ws or _chat(s):
            continue
        out.append((s if "=" in s else "".join(_MARK.findall(s)) + "".join(ws[:-1]) + stem(ws[-1]), s))
    return tuple(out)


@lru_cache(2048)
def key(text: str) -> tuple:
    """뜻이 그대로인 두 답이 같아지는 열쇠. 짧은 답과 코드·표가 든 답은 글자 그대로만 본다(빈 값)."""
    if _CODE.search(str(text or "")) or len(norm(text)) < SHORT:
        return ()
    ks = [k for k, _s in parts(text)]
    return tuple(ks) if sum(map(len, ks)) >= SHORT * 3 // 4 else ()


def _heads(t) -> list:
    """낱말 앞 두 글자(숫자는 통째) — 조사와 말끝이 달라도 같은 낱말로 본다."""
    return [w if w[0].isdigit() else w[0] if 1 < len(w) < 4 and w[1] in "은는이가을를으고게지기다아어며면의도에로와과만" and "가" <= w[0] <= "힣" and _cut(w[0])[2] else w[:2].lower() for w in _WORD.findall(str(t or ""))]


def _has(h: str, bag) -> bool:
    return h in bag or len(h) == 2 and not h[0].isdigit() and h[0] in bag and h[0] not in _STOP


def overlap(prev: str, text: str) -> tuple:
    """(새 답의 낱말 가운데 앞 답에도 있는 몫, 앞 답의 낱말 가운데 새 답에도 있는 몫)."""
    a, b = (Counter(h for _k, s in parts(x) for h in _heads(s) if h not in _STOP) for x in (prev, text))
    if not a or not b:
        return 0.0, 0.0
    near = lambda x, y: sum(n for h, n in x.items() if _has(h, y)) / sum(x.values())      # noqa: E731
    return near(b, a), near(a, b)


def first(text: str) -> str:
    """두뇌에 다시 보여 줄 때만: 또 한 답을 첫 문장 하나로(차례는 그대로 두고 되풀이의 본만 줄인다). 저장한 글과 화면은 그대로."""
    p = parts(text)
    return p[0][1] if p else str(text or "")


def sure(ask: str, about: set, prev: str) -> bool:
    """앞 답이 맞는지 되물으신 말씀인가(「정말 삼 층 맞아?」). 「정말 배고프다」 는 아니다."""
    left = {w for w in about if not _SURE.search(w)}
    return bool(_SURE.search(ask or "")) and (not left or any(w in prev for w in left))


def squeeze_in(messages: list, over) -> list:
    """한 번 더 물으며 붙인 안내만큼 자리를 비운다. over(보낼 것) = 아직 넘치나. 사용자 이번 말씀 · 성격과 기억 · 안내는 건드리지 않는다.
    차례: 오래된 앞 답은 첫 문장만 → 오래된 앞 대화부터 뺌(바로 앞 한 번은 끝까지 둔다) → 도구 결과의 뒷부분 → 바로 앞 한 번."""
    out = list(messages)
    last = lambda: max((i for i, m in enumerate(out) if m.get("role") == "user"), default=0)      # noqa: E731
    for i in range(last()):
        if not over(out):
            return out
        m = out[i]
        if m.get("role") == "assistant" and not m.get("tool_calls") and isinstance(m.get("content"), str):
            f = first(m["content"])
            if len(f) < len(m["content"]):
                out[i] = dict(m, content=f)

    def drop(keep):
        while over(out):
            u = last()
            olds = [i for i in range(u) if out[i].get("role") != "system"]
            if len(olds) <= keep:
                return
            out.pop(olds[0])
    drop(2)
    for _ in range(12):
        tools = [i for i, m in enumerate(out) if m.get("role") == "tool" and len(str(m.get("content") or "")) > 200]
        if not tools or not over(out):
            break
        i = max(tools, key=lambda k: len(out[k]["content"]))
        out[i] = dict(out[i], content=out[i]["content"][:max(180, len(out[i]["content"]) * 3 // 4)] + "\n…(뒷부분 생략)")
    drop(0)
    return out


def topics(about: set) -> set:
    """「언제 · 어디」 처럼 어느 말씀에나 나오는 물음말은 이야깃거리로 세지 않는다."""
    return {w for w in about if not re.match(r"언제|어디|누구|얼마|며칠|무슨|무엇|어느|추천|알려|찾아|골라|하나", w)}


def other(ask: str) -> bool:
    """무엇을 물으시는 말씀인가(「비행기 몇 시 출발이야」) — 앞 글을 고치라는 말씀이 아니다."""
    return bool(re.search(r"\?|뭐|무슨|몇|며칠|언제|어디|누구|얼마|왜", ask or ""))


_TIME = re.compile(r"\d|[일이삼사오육칠팔구십]\s*(?:시|일|월|분|주|년)|(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:시(?!면|고|는|던|지|려|기)|달|주|번|해)|요일|오전|오후|아침|점심|저녁|밤|새벽|오늘|내일|모레|어제|그제|이번|다음|지난|주말|매일|매달|매주|날|때|전에|뒤에|후에|중에|봄|여름|가을|겨울|아직|지금|곧|바로")
_VALUE = re.compile(r"\d|[일이삼사오육칠팔구십백천만]{1,6}\s*(?:원|개|명|장|분|시간|일|킬로|미터|도|프로|퍼센트|병|대)|(?:한|두(?!시면|시고|세요|었|고|는|면|지)|세(?!요)|네(?![\s,.])|다섯|여섯|일곱|여덟|아홉|열)\s*[가-힣]|무료|공짜|없")


_SPOT = re.compile(r"(?:에서|에|으로|로)\s|(?:집|곳|쪽|데|실|층|역|점|관|장|(?<!금)방)(?:이|은|입니다|이에요|로|의|\s)|(?:앞|옆|뒤|위|아래|안|밖)(?:에|입니다|이에요|의\s)")
_WHO = re.compile(r"님|(?<![가-힣])[가-힣]{2,3}\s*(?:씨|과장|부장|차장|대리|팀장|실장|사장|이사|대표|선생|주임|사원)|과장|부장|차장|대리|팀장|실장|사장|이사|대표|담당|직원|선생|친구|어머|아버|가족|손님|본인|제가|저입니다")
_UNKNOWN = re.compile(r"모르|모릅|못\s*(?:했|찾|봤|합)|없습|없어|없네|알\s*수|아직|확인(?:이|해|하)|기록에")      # 「기록에 없습니다」 는 어느 물음에도 맞는 답일 수 있다


def timely(t: str) -> bool:
    """때나 값을 이르는 말인가(「오늘이야?」)."""
    return bool(_TIME.search(t) or _VALUE.search(t))


def meets(ask: str, answer: str) -> bool:
    """때 · 값 · 곳 · 사람을 물으셨고 답에 그것이 있나."""
    return bool(re.search(r"언제|몇|며칠|얼마|어디|누구|누가", ask or "")) and not misses(ask, answer)


def misses(ask: str, answer: str) -> bool:
    """물으신 꼴(때 · 값 · 곳 · 사람)에 맞는 것이 답에 하나도 없나 — 다른 이야기인 것이 낱말로 분명한 때. 다른 물음이면 가르지 않는다."""
    if _UNKNOWN.search(answer):
        return False
    if not re.search(r"자주|얼마나|몇\s*번", ask or ""):      # 「두 주에 한 번 · 말릴 때는」 은 언제인지도 얼마인지도 아니다
        answer = re.sub(r"\S+에\s*(?:한|두|세|네)\s*번|\S+\s*때(?:는|에는)", " ", answer)
    if re.search(r"(?<![가-힣])(?:누구|누가)", ask or ""):
        return not _WHO.search(answer)
    if re.search(r"어디", ask or "") and not re.search(r"어디까지", ask or ""):
        return not _SPOT.search(answer)
    when, value = re.search(r"언제|몇\s*시|며칠|몇\s*월", ask or ""), re.search(r"얼마|몇\s*(?!시|월)[가-힣]", ask or "")
    return bool(when and not _TIME.search(answer) or value and not when and not _VALUE.search(answer))


def shape(ask: str, apart: bool) -> bool:
    """글은 그대로 두고 꼴만 바꿔 달라 하셨거나, 맞는지 되물으신 말씀인가."""
    return bool(_SHAPE.search(ask or "") or not apart and (_SURE.search(ask or "") or _REDO.search(ask or "")))


def kind(prev: str, text: str, ask: str, about: set, apart: bool) -> str:
    """앞 답 하나를 또 했나: same · row · words · "". about = 이번 말씀의 낱말, apart = 앞 물음·앞 답과 상관없는 말씀이고 앞 답이 써 드린 글·제안도 아닌가."""
    if len(norm(text)) < SHORT or len(norm(prev)) < SHORT or shape(ask, apart):
        return ""
    if prev.strip() == text.strip():
        return "same"
    a, b = key(prev), key(text)
    if a and b and (a == b or apart and Counter(a) == Counter(b)):
        return "same"
    if not apart or "```" in prev or "```" in text:
        return ""
    pa, pb = parts(prev), parts(text)
    ka, kb = Counter(k for k, _s in pa), Counter(k for k, _s in pb)
    new, gone = [s for k, s in pb if k not in ka], [s for k, s in pa if k not in kb]
    kept = sum((ka & kb).values())
    if new and new[0] == pb[0][1] and len(norm(new[0])) <= SHORT and _LEAD.search(re.sub(r"\s+", "", new[0])):
        new, pb = new[1:], pb[1:]                         # 「점심 말씀이시군요.」 — 인사로 본다
        if a and not new and not gone:
            return "same"
    fresh, said = norm(" ".join(new)), norm(ask)
    if any(w not in prev and w in fresh for w in about) or len(said) > 1 and said in fresh and said not in norm(prev):
        return ""
    if not pb or pb[0][0] not in ka and overlap(prev, pb[0][1])[0] < 0.6:      # 새 말로 시작한 답은 이번 말씀에 답한 것이다
        return ""
    if kept >= 2 and len(new) <= 1 and len(gone) == 1:
        if (_ASKS.search(ask or "") or other(ask)) and (not new or difflib.SequenceMatcher(None, norm(new[0]), norm(gone[0])).ratio() < 0.6):
            return "row"
        if new and difflib.SequenceMatcher(None, norm(new[0]), norm(gone[0])).ratio() >= 0.6:      # 값만 바뀐 줄은 고친 답이다
            return ""
    nums = lambda t: set(_NUM.findall(t)) | {w for w in _KNUM.findall(t)}      # noqa: E731
    if len(pb) < 2 or not new or not gone or not nums(text) <= nums(prev):      # 더하거나 빼기만 한 글은 새로 쓴 것이 아니다
        return ""
    if any(overlap(prev, s)[0] < 0.34 for s in new):      # 앞 답에 없던 말로 된 문장이 하나라도 있다
        return ""
    x, y = overlap("\n".join(gone), "\n".join(new))       # 그대로인 문장은 빼고, 바뀐 문장끼리 견준다
    return "words" if min(x, y) >= 0.45 and x + y >= 1.0 else ""


class Hold:
    """화면에 내보내기 전에 쥐고 있을까: 낱말이 앞 답 하나의 것으로만 이어지는 동안. 첫 낱말부터 다르면 바로 내보낸다."""

    def __init__(self, prev):
        self.bags = [set(_heads(p)) for p in prev]
        self.go = not self.bags
        self.at, self.n, self.hits, self.first = 0, 0, [0] * len(self.bags), None      # 다 온 낱말은 한 번만 센다

    def wait(self, text: str) -> bool:
        if self.go:
            return False
        end = max(text.rfind(" "), text.rfind("\n")) + 1
        for w in _WORD.findall(text[self.at:end]):
            if _chat(w):
                continue
            h, self.n = _heads(w)[0], self.n + 1
            got = [_has(h, b) for b in self.bags]
            self.first = self.first or got
            self.hits = [a + b for a, b in zip(self.hits, got)]
        self.at = max(self.at, end)
        if not self.n:
            return len(text) < 60
        self.go = not any(f and k * 5 >= self.n * 2 for f, k in zip(self.first, self.hits))
        return not self.go


class Once:
    """한 답 안에서 같은 글이 바로 이어 두 번. see(지금까지 온 글) → 내보낼 글. 뺄 것이 없으면 한 글자도 바뀌지 않는다.
    빼는 것은 넷뿐: 단락(묶음)이 글자 그대로 바로 이어 또 온 것 · 한 줄 안에서 앞부분을 통째로 또 한 것 · 답 끝에서 앞의 긴 단락으로 되돌아간 것(_back, 아주 좁게) · 도구 전에 드린 말을 도구 뒤에 그대로 또 한 것.
    사이에 제목이나 다른 말이 한 줄이라도 끼면(「배」 · 「이 층」 · 「화요일도 같습니다.」) 같은 글이 맞는 답일 수 있어 손대지 않는다 — 잘못 지우는 것이 되풀이보다 나쁘다."""

    def __init__(self, ask: str = "", before: str = "", lead: str = ""):
        """lead = 이 답에서 도구를 부르기 바로 전에 이미 드린 말."""
        self.off = bool(_TWICE.search(ask or "") or _PIECE.search(ask or "") or _PIECE.search(before or ""))
        lead = str(lead or "").strip()
        self.lead = lead if not self.off and len(norm(lead)) >= 8 and re.search(r"[.!?…]$", lead) and "```" not in lead else ""
        self.many = bool(_MANY.search(ask or ""))         # 여러 가지를 나란히 부르신 말씀
        self.cut = 0                                      # 뺀 횟수
        self._reset()

    def _reset(self):
        self.at, self.out, self.fence, self.gone = 0, "", False, False
        self.rows: list = []                              # 내보낸 줄(빈 줄 빼고): (글, para | line | skip)
        self.held, self.sizes, self.n = "", [], 0         # 또 온 묶음인지 보느라 쥔 글 · 묶음 크기 후보 · 지금까지 맞은 줄 수

    @staticmethod
    def _para(s: str) -> bool:
        n = len(re.findall(r"[.!?…](?=\s|$)", s))
        return bool(n) and (len(norm(s)) >= PARA or n > 1 and len(norm(s)) >= SHORT)

    def _starts(self, same) -> list:
        """바로 앞 k 줄이 통째로 또 시작되는가 — 되는 k 들. 목록·표·코드가 든 묶음은 보지 않는다."""
        out, para = [], False
        for k in range(1, min(len(self.rows), 40) + 1):
            r, kind_ = self.rows[-k]
            if kind_ == "skip":
                break
            para = para or kind_ == "para"
            if para and same(r):
                out.append(k)
        return out

    def _half(self, ln: str, whole: bool):
        """한 줄 안에서 앞부분을 통째로 또 함 → (남길 끝, 뒤에 더 붙은 글의 시작 또는 None=아직 오는 중)."""
        for m in re.finditer(r"[.!?…]\s+", ln):
            a, b = ln[:m.end()].rstrip(), ln[m.end():]
            if len(norm(a)) < HALF or len(re.findall(r"[.!?…](?=\s|$)", a)) < 2:
                continue
            if b.startswith(a) and (len(b) == len(a) or b[len(a)].isspace()):
                return m.start() + 1, m.end() + len(a)
            if b and not whole and a.startswith(b):
                return m.start() + 1, None
        return None

    def _front(self, s: str) -> int:
        """바로 앞 단락을 그대로 또 쓰고 말을 더 붙인 줄이면 그 단락의 길이."""
        r, k = self.rows[-1] if self.rows else ("", "")
        return len(r) if k == "para" and len(norm(r)) >= PARA and s.startswith(r) and s[len(r):len(r) + 1].isspace() else 0

    def see(self, text: str, final: bool = False) -> str:
        if self.off:
            return text
        if self.at and text[:self.at] != self.seen:       # 앞이 바뀐 글이면 처음부터
            self._reset()
        lead = self._lead(text, final)
        if lead is None:
            return ""
        if not self.at and lead:
            self.at, self.cut = lead, self.cut + 1
        while True:
            j = text.find("\n", self.at)
            if j < 0 and not final or self.at >= len(text):
                break
            j = len(text) if j < 0 else j + 1
            self._take(text[self.at:j])
            self.at = j
        self.seen = text[:self.at]
        if final and self.held:
            if self._back():
                self.held, self.sizes, self.n, self.cut = "", [], 0, self.cut + 1
            else:
                self._let_go()
        got = self.out + ("" if final else self._tail(text[self.at:]))
        return got.rstrip() if self.cut or not final else text

    def _tail(self, tail: str) -> str:
        """아직 다 오지 않은 줄에서 지금 보여도 되는 데까지."""
        s = tail.strip()
        if self.fence or not s:
            return self.held if self.fence else ""
        if self.held:
            if any(self.rows[-k + self.n][0].startswith(s) for k in self.sizes):
                return ""
            c = copy.copy(self)                           # 묶음이 아니었다 — 내보낸 셈 치고 이 줄을 다시 본다
            c.rows = list(self.rows)
            c._let_go()
            return c.out[len(self.out):] + c._tail(tail)
        if _SKIP.match(tail):
            return tail
        if self._starts(lambda r: r.startswith(s)):
            return ""
        n = self._front(s + " ")
        if n:
            return s[n:].lstrip()
        h = self._half(tail, False)
        return tail[:h[0]] + (tail[h[1]:] if h[1] else "") if h else tail

    def _lead(self, text: str, final: bool):
        """맨 앞이 도구 전에 드린 말 그대로면 거기까지 뺀다. None = 아직 모른다(쥔다)."""
        if not self.lead or self.at:
            return 0
        n = len(text) - len(text.lstrip())
        t = text[n:]
        if t.startswith(self.lead):
            rest = t[len(self.lead):]
            if not rest and not final:
                return None
            return n + len(self.lead) + len(rest) - len(rest.lstrip()) if rest[:1].isspace() and rest.strip() else 0
        return None if not final and self.lead.startswith(t) else 0

    def _back(self) -> bool:
        """답 끝에서 앞의 긴 단락으로 글자 그대로 되돌아갔나(가 → 나 → 가). 무엇에 대한 글인지 가리키는 말이 하나라도 있거나, 여러 가지를 나란히 부르신 말씀이거나, 헷갈리면 아니라고 본다."""
        if self.many or any(k == "skip" for _s, k in self.rows):
            return False
        long_ = lambda s: len(re.findall(r"[.!?…](?=\s|$)", s)) > 1 and len(norm(s)) >= HALF      # noqa: E731
        again = [ln.strip() for ln in self.held.splitlines() if ln.strip()]
        rest = [s for s, _k in self.rows if s not in again]
        # 되풀이된 단락은 길고, 나머지도 모두 온전한 단락이어야 한다. 한 문장짜리 줄은 「무엇은 …」 으로 시작하지 않을 때만
        def points(s):
            """온전한 단락이면 첫 문장과 끝 문장의 꼬리만 본다 — 가운데의 「전기 용량도 미리」 는 가리키는 말이 아니다."""
            ps = [x for x in re.split(r"(?<=[.!?…])\s+", s) if x]
            return _POINT.search(ps[0]) or len(ps) > 1 and re.search(r"같|마찬가지|비슷|이렇|이러|다음|아래|순서|[:：]$", ps[-1]) if long_(s) else _POINT.search(s)
        return bool(rest) and all(long_(s) for s in again) and all(
            not points(s) and (long_(s) or re.search(r"[.!?…]$", s) and len(norm(s)) >= 12 and not re.match(r"[가-힣A-Za-z0-9 ]{1,12}?(?:은|는)\s", s)) for s in rest)

    def _let_go(self):
        """또 온 묶음이 아니었다 — 쥐고 있던 글을 그대로 내보낸다."""
        held, self.held, self.sizes, self.n = self.held, "", [], 0
        for ln in held.splitlines(keepends=True):
            self._keep(ln)

    def _keep(self, ln: str):
        s = ln.strip()
        if s:
            self.rows.append((s, "skip" if _SKIP.match(ln) else "para" if self._para(s) else "line"))
        self.out += ln

    def _take(self, ln: str):
        s = ln.strip()
        if s.startswith("```") or self.fence:
            if self.held:
                self._let_go()
            if s.startswith("```"):
                self.fence = not self.fence
                self.rows.append((s, "skip"))
            self.out += ln
            return
        if not s:
            if self.held:
                self.held += ln
            elif not (self.gone and self.out.endswith("\n\n")):      # 뺀 단락 앞뒤의 빈 줄이 겹치지 않게
                self.out += ln
            return
        if self.held:
            left = [k for k in self.sizes if self.rows[-k + self.n][0] == s]
            if not left:
                self._let_go()
                return self._take(ln)
            self.sizes = left
        elif not _SKIP.match(ln):
            self.sizes = self._starts(lambda r: r == s)
        if self.sizes:
            self.held, self.n = self.held + ln, self.n + 1
            if self.n in self.sizes:                      # 묶음이 통째로 또 왔다
                self.held, self.sizes, self.n, self.gone, self.cut = "", [], 0, True, self.cut + 1
            return
        self.gone = False
        n = 0 if _SKIP.match(ln) else self._front(s)
        if n:
            ln, self.cut = s[n:].lstrip() + ln[len(ln.rstrip()):], self.cut + 1
        h = None if _SKIP.match(ln) else self._half(ln.strip(), True)
        if h:
            s = ln.strip()
            ln, self.cut = s[:h[0]] + s[h[1]:] + ln[len(ln.rstrip()):], self.cut + 1
        self._keep(ln)
