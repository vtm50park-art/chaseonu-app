# -*- coding: utf-8 -*-
"""결정 46 「그림 모델 · 영상 모델」 칸의 앱 쪽 — 고르신 것을 기억하고(다음에 여셔도), 말로 고르신 것을 알아듣고, 그림·영상 도구에 넘긴다.

- 고르기는 카드도 되물음도 없다. 누르시거나 말씀하시면 그다음 그림(영상)부터 바로 그 모델이다.
- 결정 56: 고르신 순간 그릴 수 있는지 본다(check — 파일 머리 · 함께 쓰는 파일 · 엔진에 그 부품이 있나). 못 그리면 칸 옆에 까닭과 받는 단추를 보이고, 그림은 앞에 쓰던 모델 · 「알아서」 로 그려 드리며 무엇으로 왜 그렸는지 적는다(「다른 모델로 그리지 마」 라고 하셨을 때만 멈춘다).
  받기는 기존 「모델 받기」 길(model_pick._pick → ✅ 카드 → model_run) 그대로다. 「다른 모델로 그리기」 는 사용자이 고르셨을 때 그 그림 한 번만이고 칸은 그대로 둔다.
- 비워 두시면 「알아서」: 도구(mcp/model_slot.choose)가 폴더에 있는 것 가운데 그 부탁에 맞는 것을 고른다.
- 「기본으로 삼기」: 「기본 모델로」 라고 하시면 돌아갈 자리.
- 모델 이름은 로그에 적지 않는다(OF-PC-05).
"""
from __future__ import annotations

import difflib
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp"))
import comfy_image as ci  # noqa: E402
import lora_info  # noqa: E402
import model_find as mf  # noqa: E402
import model_slot as ms  # noqa: E402
import video_flow as vf  # noqa: E402

KINDS = ("image", "video")
KO = {"image": "그림 모델", "video": "영상 모델"}
# 부르는 말 → 계열. 앞에 있는 것이 먼저(「플럭스 2 클라인」 은 Klein, 「플럭스 2」 는 Dev 부터). 앞에 다른 글자가 붙어 있으면 그 이름이 아니다(「강아지 이미지」 「타이완 2」)
# 영어와 한글은 이름 표 한 벌(mcp/model_find.NAME_KO)에서 온다
K = mf.called
_FL2 = K("flux") + r"[\s._-]*(?:2|투)"
NAMES = (
    ("Flux 2 Klein", _FL2 + r"[\s._-]*" + K("klein") + "|" + K("flux") + r"[\s._-]*" + K("klein")),
    ("Flux 2 Dev", _FL2 + r"(?:[\s._-]*" + K("dev") + r")?(?![\d])"),
    ("Flux 3", K("flux") + r"[\s._-]*3"),
    ("Flux 1", K("flux") + r"(?:[\s._-]*(?:1|원)(?![\d]))?(?:[\s._-]*(?:" + K("dev") + "|" + K("schnell") + "))?"),
    ("Z-Image", "(?:" + K("z-image") + "|" + K("z") + r"[\s._-]*(?:이미지|image))(?:[\s._-]*" + K("turbo") + ")?"),
    ("Qwen-Image 2.1", K("qwen") + r"(?:[\s._-]*(?:이미지|image))?[\s._-]*2[\s._-]*1(?!\d)"),
    ("Krea 2", K("krea") + r"[\s._-]*(?:2|투)"),
    ("HiDream I1", K("hidream")),
    ("ERNIE-Image", r"ernie[\s._-]*(?:이미지|image)"),
    ("Qwen-Image", K("qwen") + r"(?:[\s._-]*(?:이미지|image))?"),
    ("SDXL 계열", K("sdxl")),
    ("SD 1.5", K("sd") + r"[\s._-]*1[\s._-]*5"),
    ("SD 3", K("sd") + r"[\s._-]*3(?:[\s._-]*5)?"),
    ("Chroma", K("chroma") + r"(?!\s*키|[a-z])"),
    ("Lumina 2", K("lumina") + r"[\s._-]*2"),
    ("Wan", K("wan") + r"[\s._-]*2(?:[\s._-]*[12])?(?!\d)"),
    ("LTX", K("ltx") + r"(?:[\s._-]*2(?:[\s._-]*[0-9])?)?(?![a-z])"),
)
NAMES = tuple((f, re.compile("(?i)(?<![가-힣a-z0-9_])(?:" + rx + ")")) for f, rx in NAMES)
_TAIL = r"\s*(?:모델|거|것|버전)?\s*"
_PART = r"(?:으로|로|을|를|은|는|이|가|도|의|말고|말구|빼고|대신|써서|써|쓰고|쓰|이나|나|랑)"
_AFTER_KO = r"(?=\s*(?:모델|거|것|버전)?\s*(?:" + _PART + r")|[^가-힣0-9a-z]|$)"      # 한글 이름 뒤 — 「포니테일」 은 포니가 아니다
_KNOWN = re.compile("(?i)" + "|".join(r"\s*".join(k) for ks in list(mf.NAME_KO.values()) + [mf.NEAR_KO["z"]] for k in ks) + r"|완\s*2|sd|[a-z]{3}")
# 파일 이름의 낱말이지만 그림체 · 소재 말이라 이것만으로는 모델을 부르신 것이 아니다(「카툰으로 그려 줘」)
_PLAIN = re.compile(r"(?i)(?:anime|animation|cartoon|comic|manga|toon|webtoon|ghibli|realistic|realism|real|photo(?:s|real\w*|graph\w*)?|film|cinema|cinematic|movie|watercolor|water|color|pixel|art|artist|paint\w*|ink|sketch|line|pencil|pastel|poster|portrait|landscape|skin|style|vintage|retro|noir|neon|cyberpunk|cyber|punk|fantasy|dream|night|sun|black|white|gold|silver|blue|red|pink|green|"
                    r"classic|modern|simple|minimal|studio|fashion|beauty|korean|asian|girl|woman|man|cute|chibi|render|clay|plastic|crayon|oil|digital|illustration|logo|icon|sticker|image|video|model|mix|merge|full|scaled|pruned|only|all|in|one|edit|fill|high|low|noise|lightning|turbo|hyper|fast|quality|test|new|final|best|my|the|of|and|v|xl|sd|hd|fp|bf|int|f|q|k|s|m|l)$")
# 「○○로 그려 줘」 의 ○○ 가 모델 이름 자리의 외래어 같은데 모르는 이름인가 — 바꾸지는 않고 차선우에게 도구를 실어 준다
_LOAN = re.compile(r"[카-킿타-틿파-핗]|[스즈브그르]|[가-힣]*(?:엑|넛|릭|믹|셰|쉐|슈|웬|젠|넷|빅|맥|텔|렌)|^[가-힣]{6,}$")
_SPOT = re.compile(r"(?<![가-힣A-Za-z0-9])([가-힣]{2,}?(?:\s*[A-Za-z]{1,3}|\s*\d(?:\.\d)?)?)\s*(모델|버전)?(?:으)?로\s+(?!가는|가고|가다|오는|날아|달려|달리|걸어|걷는|향하|향해|뛰어|떨어|올라|내려|들어|나가|나오|이어|만든|그린|된|덮인|뒤덮|둘러|가득|물든|꾸민|장식|보이는|비치)(?:[^\s,.!?]+\s+){0,4}?(?:그려|그리|뽑아|뽑자|만들어|해\s*(?:줘|봐))")
# 외래어지만 색 · 재료 · 그림체 · 구도 · 꼴 · 쓰임 · 사람 — 모델 이름이 아니다
_NOT_NAME = re.compile(r"(?:색|빛|체|풍|화|샷|컷|식|꼴|형|판|용|별|상|면|쪽|각|선|법|틀|장|개|명|도|비율|크기|사이즈|느낌|분위기|스타일|버전|모드|무드|기법|구도|각도|앵글|시점|배경|재질|질감|소재|조명|표정|포즈|자세|차림|복장|의상|패션|머리|헤어|컬러|이미지|그림|사진|영상|파일|화면|장면|모습|캐릭터|디자인|로고|아이콘|포스터|썸네일|배너|카드|표지|스티커|이모티콘|렌더링|아트|펑크|웨이브|코어|레이아웃|프레임|블러|효과|필터|[가-힣]{2,}\s*톤)$|"
                       r"^(?:목탄|스테인드\s*글라스|핑크|블루|레드|그린|퍼플|블랙|화이트|옐로우?|오렌지|브라운|그레이|베이지|민트|네이비|골드|실버|터콰이즈|버건디|카키|\S+코트|스케치|드로잉|크로키|캐리커처|일러스트\S*|카툰|코믹|웹툰|만화|애니\S*|파스텔|크레용|크레파스|아크릴|템페라|프레스코|모자이크|콜라주|스텐실|판화|펜|볼펜|만년필|마커|브러시|붓|잉크|연필|색연필|초크|점토|클레이|플라스틱|스티로폼|종이\S*|레고|블록|픽셀\S*|도트|벡터|그래픽\S*|디지털|아날로그|필름|폴라로이드|흑백|컬러|모노톤|세피아|네온|그라데이션|그러데이션|파스텔\S*|"
                       r"클로즈\s*업|풀\s*바디|풀\s*샷|바스트|웨이스트|니샷|미디엄|롱|와이드|파노라마|버드아이|로우|하이|탑뷰|프로필|스퀘어|세로|가로|정사각\S*|크게|작게|스크린\S*|브로마이드|엽서|달력|전단\S*|팸플릿|리플렛|티켓|쿠폰|배경|커버|자켓|재킷|앨범|프린트|스냅|셀카|셀피|증명\S*|화보|"
                       r"모던|심플|미니멀\S*|빈티지|레트로|클래식|클래식\S*|로맨틱\S*|판타지|스팀펑크|사이버펑크|고딕|바로크|르네상스|팝|아르누보|아르데코|큐비즘|인상\S*|초현실\S*|추상\S*|리얼|시네마틱|드라마틱|다이내믹|내추럴|럭셔리|프리미엄|스포티|캐주얼|시크|힙|키치|몽환\S*|사실\S*|고화질|고퀄\S*|퀄리티|텍스트|글씨|타이포\S*|캘리\S*|"
                       r"코트|드레스|원피스|스커트|티셔츠|셔츠|니트|스웨터|패딩|한복|교복|정장|수트|슈트|유니폼|커플|가족|그룹|단체|친구|투샷|혼자|둘|셋|미소|스마일|크리스마스|할로윈|테마|컨셉|콘셉트|주제|스토리|트럭|버스|택시|스쿠터|오토바이|스마트폰|핸드폰|휴대폰|카메라|캠코더|노트북|컴퓨터|태블릿|키보드|마이크|스피커|드론|포크|스푼|나이프|프라이팬|커피|케이크|초콜릿|피아노|기타|드럼|트럼펫|바이올린|마스크|헬멧|스카프|벨트|테이프|스프레이|스탬프|이걸|그걸|저걸|이거|그거|이대로|그대로|마음대로|새로|별도|따로|서로|바로|절대|실제|진짜|예쁘\S*|정면|측면|옆|뒤|위|아래|왼쪽|오른쪽|가운데)$|[으]$|대$|처럼")
_RO = re.compile(_TAIL + r"(?:(?:으)?로(?![가-힣])|(?:을|를)?\s*(?:써서|쓰고|사용해서|사용해))")      # 「○○ 로」 「○○ 써서」 — 「로라」 는 아님
# 「○○ 써서」 — 글씨 이야기일 수도 있어 앱이 정하지 않고 차선우에게 넘긴다(결정 47). 두뇌를 거치지 않는 길에서만 앱이 듣는다
_BY = re.compile(_TAIL + r"(?:을|를)?\s*(?:써서|쓰고|사용해서|사용해)")
_NOT = re.compile(_TAIL + r"(?:은|는|이|가|을|를)?\s*(?:말고|말구|빼고|아니|아닌|싫|쓰지|안\s*쓰)|\s*(?:으)?로\s*(?:안\s|적어서|적은|적힌|적고|쓴|써\s*(?:있|진|놓|넣))|\s*(?:으)?로\s*(?:절대\s*)?[가-힣]{1,4}지\s*(?:는\s*)?(?:마|말)")
_PAST = re.compile(r"(?:으)?로\s*(?:그린|그렸|만든|만들었|뽑은|뽑았|한\s+(?!장|번|개|편)|했|된|쓴|썼)")
# ---- 결정 47: 헷갈리는 말은 앱이 끼어들지 않고 차선우가 이 도구로 고른다
TOOL = "model_slot"
_MAKE = r"그려|그리|뽑|만들|\d\s*장|[한두세네]\s*장"
_PICTURE = re.compile(r"그림|영상|이미지|비디오|사진|" + _MAKE)
_OTHER = re.compile(r"두뇌|언어\s*모델|번역|메일|답변|대답|말투|요약|회의록|견적|보고서|문서")      # 그림 이야기가 아닐 수 있는 말
# 「그럼 다른 걸로 그려」 · 「다른 모델로 뽑아 줘」 — 모델 이야기 다음에 만들라는 말이 올 때만. 애매하면 고르신 모델 그대로
_THAT = r"(?:그럼|그러면|그래|그냥|아니|아|음|네|응|좋아|됐고|됐어|일단|빨리|얼른|차라리|차선우(?:야)?|특보(?:님)?|이번(?:에는|엔|만)?|안\s*되면|못\s*(?:그리|뽑으)면|(?:(?:이|그|저|이런|그런)\s*)?(?:(?:그림|영상)\s*)?모델\s*(?:은|는)?\s*(?:말고|빼고|말구))"
_ANY_ONE = r"(?:(?:다른|딴)\s*(?P<of>(?:그림|영상)\s*)?(?P<what>모델|걸|거|것|건)\s*(?:으로|로)(?:라도|도|만)?|(?:아무|되는)\s*(?P<of2>(?:그림|영상)\s*)?(?P<what2>모델|걸|거|것)\s*(?:이나|로나|으로나|으로|로))"
_MAKE_IT = r"(?:그려|그리자|뽑아|뽑자|만들어|만들자|바꿔|해|하자|가자|돌려|부탁)(?!\s*(?:도|서|야|면|놓|둬|지|라고|던|달라|요?\s*[?？]))(?:\s*(?:줘|주세요|주라|줄래|봐|보자|주시|드려)(?:요)?)?"
_OTHER_ONE = re.compile(_ANY_ONE + r"(?P<mid>\s*(?:\S+\s+){0,6}?)(?:" + _MAKE_IT + r"|(?=\s*[.!~]*\s*$))")
_PLAIN_MID = re.compile(r"(?:다시|한\s*번|좀|그냥|빨리|얼른|이번만|바꿔서?|한|두|세|하나|둘|장|편|만|더|\s)*")
_REFUSED = re.compile(r"왜(?![가-힣])|누가|지\s*(?:말|마|않)|면\s*안|안\s*(?:돼|된|되)(?!면)|싫|말라|그만|하지\s*마")
_SAME_TALK = re.compile(r"모델|그림|그리[지고려]|그[려렸릴]|파일\S*\s*(?:\S+\s+)?(?:없|받|필요)|부품|까닭|이유|엔진|GB|뽑|영상|받으|받을|나왔|완성|할까요|드릴까요|어떻게|어느\s*쪽|골라|말씀해")      # 못 그린 이야기를 되풀이하는 문장
_BRAIN = re.compile(r"(?:두뇌|언어)\s*(?:모델)?\s*(?:은|는|을|를|도)?\s*(?:\S+\s*말고\s*)?$")
_USE = re.compile(r"(?:으)?로(?![가-힣])|써(?![가-힣]*\s*(?:있|진))|쓰|사용|이용|활용|선택|적용|가지고|바꿔|바꾸|변경|골라|고르|끼워|꽂|돌려|켜서|모델은\s|(?:좋|낫|나)(?:겠|을)")
_DO = re.compile(r"그려|뽑아|만들어|바꿔|바꾸자|변경해|골라|돌려|써\s*(?:줘|봐|서|주)|쓰자|사용해")
_QUIZ = re.compile(r"[?？]\s*$|뭐|무엇|어때|어떤|차이|비교|설명|알려|받아|받을|다운|설치|지워|삭제")
_MODEL_WORD = re.compile(r"모델(?:로|을|를|은|는|도)?\s*(?:\S+\s+){0,3}?(?:바꿔|바꾸|돌려|골라|써|쓰|변경|알아서)")
_SWITCH = r"\s*(?:다시\s*)?(?:되?돌려|되?돌아|바꿔|바꾸|해\s*(?:줘|주|놔|둬)?|하자|가자|그려|뽑|만들|써)(?!\S*(?:지\s*(?:말|마|않)|면\s*안|기\s*싫))"
_BACK = re.compile(r"(?<![가-힣])(?:(?:바로\s*)?(?:앞|전|이전|직전|아까|방금|원래)(?:에|의)?(?:\s*(?:쓰던|쓴|그))?|쓰던)\s*(?:(?:그림|영상)\s*)?(?:모델로|걸로|것으로|거로)" + _SWITCH)
_AUTO = re.compile(r"(?:^|[,.]\s*|(?:그림|영상|이미지|비디오)\s*)모델(?:은|는|을|도)?\s*(?:네가|니가|특보가|차선우가)?\s*(?:알아서|자동으로|맡길|맡긴)(?=\s*(?:네가\s*)?(?:해|하|골라|고르|정|써|로|게|다|그려|$|[,.!]))(?!\s*\S*지\s*(?:말|마))")
_Q = r"[」』\"'”’]?"
# 이름에 바로 붙은 거절만 거절로 본다. 「○○로 너무 큰 고래」 「○○로 쓰지 않는 의자」 의 너무·않는은 그림 이야기다
_EVER = r"(?:(?:절대로?|다시는|이제|앞으로|더는|굳이)\s*)*"
_VERB = r"(?:하|그리|만들|뽑|바꾸|돌리|쓰)"
_REFUSE = re.compile(_Q + _TAIL + r"(?:"
                     r"(?:은|는|을|를)?\s*" + _EVER + r"(?:(?:쓰|사용하|이용하)지\s*(?:는\s*|도\s*)?(?:말|마(?![가-힣])|않(?:고|아|게))|쓰면\s*안|쓰기\s*싫|쓰고\s*싶지\s*않|안\s*(?:쓰(?!는)|써|쓸)|(?:사용\s*)?금지(?!된|\s*표지)|사용은?\s*(?:삼가|안)|말고(?!삐)|말구|빼고|대신(?!전)|그만|써서는\s*안|못\s*쓰(?!는))"
                     r"|(?:으)?로(?:는)?\s*" + _EVER + r"(?:" + _VERB + r"지\s*(?:는\s*|도\s*)?(?:말(?!리)|마(?![가-힣])|않(?:았으면|아|고\s))|" + _VERB + r"면\s*(?:안|느리|뭉개)|" + _VERB + r"기\s*(?:는\s*)?싫|" + _VERB + r"는\s*(?:건|거|것)\S?\s*(?:그만|별로|싫|하지)|안\s*(?:해도|바꿔도|그려도|했으면|그렸으면|하고)|(?:바꿀|할|그릴|만들|쓸)\s*(?:필요|생각)\S{0,2}\s*없|(?:하니까?|해\s*보니|했더니|그렸더니)\s*(?:\S+\s+){0,2}?(?:별로|이상|느리|뭉개|안\s*좋))"
                     r"|\s*(?:은|는|이|가)\s*(?:너무|별로|싫|그만|됐)|\s*(?:쓰는|사용하는)\s*(?:건|거|것)\S?\s*(?:그만|별로|싫|하지)|\s*(?:을|를)?\s*쓰면\s*(?:느|뭉개|이상)|\s*써\s*(?:봤는데|보니까?)\s*(?:\S+\s+){0,2}?(?:별로|이상|느리|뭉개|안\s*좋))")
_WAS = re.compile(_Q + _TAIL + r"(?:(?:으)?로|(?:을|를)?\s*(?:써서|쓰고|사용해서?|이용해서?))\s*(?:(?:방금|아까|어제)\s*)?(?:(?:그렸|만들었|뽑았)|(?:그린|그려\s*준|만든|만들어\s*준|뽑은|생성한|작업한|완성한)\s*(?:그\s*)?(?:(?:그림|영상|이미지)(?!처럼|\s*같)|(?:거|것)(?:을|를|은|는|이|가|도|야)?(?=[\s,.!?]|$)))")
_NOTE = "\n[앱 안내] 이 말씀으로 그림·영상 모델은 아직 바뀌지 않았다. "
NOTE_TOOL = _NOTE + "그 모델로 바꾸라거나 그 모델을 써서 만들라는 말씀이면 " + TOOL + " 도구를 먼저 부르고(그다음에 그린다), 도구가 바꿨다고 할 때만 바꿨다고 말씀드린다. 그림 속에 적을 글씨·제목이거나 다른 일이면 부르지 않는다."
NOTE_BUTTON = _NOTE + "모델을 바꾸라는 말씀이면 바꿨다고 하지 말고, 입력 칸의 「그림 모델」·「영상 모델」 단추에서 고르시거나 「그림 모델 ○○로 바꿔 줘」 라고 하시면 된다고 한 줄로 말씀드린다. 다른 일이면 이 안내는 무시한다."
SPEC = {"type": "function", "function": {"name": TOOL, "description": "본부장님이 말씀하신 그림·영상 모델로 바꾼다. 그 모델로 그리라는 말씀이면 그리기 전에 먼저 부른다. 그림 속 글씨·제목을 말씀하신 것이면 부르지 않는다.", "parameters": {
    "type": "object", "properties": {"kind": {"type": "string", "enum": ["image", "video"]},
                                     "do": {"type": "string", "enum": ["pick", "auto", "default", "previous"], "description": "pick 이름으로 · auto 알아서 · default 기본 모델 · previous 바로 앞 모델"},
                                     "model": {"type": "string", "description": "말씀하신 모델 이름 그대로(pick 일 때)"}}, "required": ["do"]}}}
_ASK = re.compile(r"[?？]\s*$|뭐|무엇|어때|어떤|왜(?![가-힣])|차이|비교|설명|알려|찾아|받아|받을|다운|설치|깔아|지워|삭제")
_BASE_DRAW = re.compile(r"(?:^|[,.!]\s*|(?:그림|영상)\s+)기본\s*(?:(?:그림|영상)\s*)?모델(?:으)?로(?![가-힣])")
_BASE_SET = re.compile(_TAIL + r"(?:을|를|이|가)?\s*(?:그냥\s*|앞으로\s*)?기본(?:\s*(?:그림|영상)?\s*모델)?(?:으)?로")
# 바꾸라는 말뿐인 문장 — 이름을 뺀 나머지가 모두 아래 낱말일 때만 두뇌 없이 바로 바꾼다. 다른 낱말이 하나라도 있으면 다른 일이다
_HEAD = r"(?:(?:이제(?:부터|는)?|이번(?:에는|엔|에)|다음(?:에는|엔|에)|오늘부터|앞으로(?:는)?|그럼|그러면|다음부터|지금부터|좀|그냥|본부장|차선우(?:야)?|특보)[\s,]*)*"
_WHAT = r"(?P<what>(?:그림|영상|이미지|비디오|동영상)\s*(?:모델)?|모델)?\s*(?:은|는|을|를|도)?\s*" + _HEAD
_GO = (r"(?:바꿔|바꾸자|바꿀게|변경해|해|하자|할게|써|쓰자|쓸게|고정해|설정해|정해|골라|돌려|가자|삼아|두자|부탁)?"
       r"(?:\s*(?:줘(?:요)?|주세요|주라|주시고|주고|줄래(?:요)?|주실래(?:요)?|봐|라|놔|놓고|놓자|줄\s*수\s*있(?:어|나|을까)(?:요)?|주시겠어(?:요)?|해(?:요)?|합니다|드려(?:요)?|드립니다))?(?:\s*(?:제발|고마워))?")
_END = r"\s*[.!~?？ㅎㅋ]*\s*$"
ONLY_NAME = re.compile("^" + _HEAD + _WHAT + "\x00" + _TAIL + r"(?:으)?로\s*(?:좀\s*)?" + _GO + _END)
ONLY_USE = re.compile("^" + _HEAD + _WHAT + "\x00" + _TAIL + r"(?:을|를)?\s*(?:좀\s*)?(?:써|쓰자|쓸게|사용해|골라|끼워|꽂아)(?:\s*(?:줘(?:요)?|주세요|줄래(?:요)?|봐|라))?" + _END)
ONLY_SETB = re.compile("^" + _HEAD + r"(?P<what>그림|영상|이미지|비디오|동영상)?\s*기본\s*(?:(?:그림|영상)\s*)?모델(?:은|을|를)?\s*" + _HEAD + "\x00" + _TAIL + r"(?:으)?로\s*(?:좀\s*)?" + _GO + _END)
_FRONT = re.compile("^" + _HEAD + _WHAT)
_OFF = re.compile(_TAIL + r"(?:은|는|이|을|를)?\s*(?:(?:으)?로\s*(?:하지|쓰지)\s*)?(?:말고|말구|빼고)[\s,]*$")


def _drop(front: str) -> str:
    """「그림 모델 플럭스 말고 △△로」 의 앞부분에서 「플럭스 말고」 만 뗀다. 앞이 (그림·영상 모델은) + 그림·영상 모델 이름 + 말고 꼴이 아니면 그대로(다른 일이다)."""
    at = _FRONT.match(front).end()
    for _f, rx in NAMES:
        m = rx.match(front, at)
        if m and _OFF.match(front, m.end()):
            return front[:at]
    return front


ONLY_BASE = re.compile("^" + _HEAD + _WHAT + "\x00" + _TAIL + r"(?:을|를)?\s*(?:앞으로\s*|그냥\s*)?기본(?:\s*(?:그림|영상)?\s*모델)?(?:으)?로\s*" + _GO + _END)
ONLY_GO = re.compile("^" + _HEAD + r"(?P<what>그림|영상|이미지|비디오|동영상)?\s*(?:은|는)?\s*기본\s*(?P<w2>그림|영상)?\s*모델(?:으)?로\s*(?:다시\s*)?" + _GO + _END)
ONLY_AUTO = re.compile("^" + _HEAD + r"(?P<what>그림|영상|이미지|비디오|동영상)?\s*모델(?:은|는|을|도)?\s*(?:네가|니가|특보가|차선우가)?\s*(?:알아서(?:로)?|맡길게|맡긴다)\s*(?:네가\s*)?" + _GO + _END)
ONLY_NOW = re.compile("^" + _HEAD + r"(?:지금|이)\s*(?P<what>그림|영상)?\s*모델(?:을|를)?\s*기본(?:으)?로\s*" + _GO + _END)
_FILES = ("juggernaut", "dreamshaper", "realvis", "illustrious", "animagine", "noobai")      # 계열이 아니라 파일로 나누는 모델 이름
_WORDY = re.compile(r"(?i)(?:model|image|video|photo|real|final|best|new|big|safetensors|turbo|base|dev|klein|schnell|lightning|hd|xl|z|v|flux|wan|ltx|qwen|sdxl|sd|chroma|lumina|fp|bf|int|q|b|k)?[\d.]*[a-z]?")      # 이름만 듣고는 어느 파일인지 모를 낱말 — 계열 이름으로 찾는다


def first(calls) -> list:
    """그림보다 뒤에 온 첫 고르기만 맨 앞으로. 이미 앞에 있으면 두뇌가 정한 차례 그대로(「한 장은 ○○, 한 장은 △△」)."""
    fns = [c["function"]["name"] for c in calls]
    i = fns.index(TOOL) if TOOL in fns else 0
    return [calls[i]] + calls[:i] + calls[i + 1:] if i and any(f in ("comfy_image", "comfy_video") for f in fns[:i]) else calls


def _by_ko(label, text):
    """파일 이름 앞 낱말들을 이름 표의 한글로 부르셨나(「저거넛 XL」 「드림셰이퍼로」) — 길게 맞는 것부터."""
    words = _words(label)
    for n in range(len(words), 0, -1):
        m = _by_ko_n(words[:n], text)
        if m:
            return m
    return None


def _by_ko_n(words, text):
    one = lambda w: K(w.lower()) if w.lower() in mf.NAME_KO or w.lower() in mf.NEAR_KO else re.escape(w)      # noqa: E731
    if not any(w.lower() in _FILES + ("pony",) for w in words):      # 계열 이름(플럭스 · 큐웬 …)은 NAMES 가 듣는다
        return None
    return re.search(r"(?i)(?<![0-9a-z가-힣])" + r"[\W_]*".join(map(one, words)) + _AFTER_KO, text)


def _words(label) -> list:
    """파일 이름의 낱말들. 숫자 · 판 · 크기에서 끊는다(「dreamshaperXL_v2_fp16」 → dreamshaper · XL)."""
    out = []
    for x in re.findall(r"[A-Z]?[a-z]+?(?=xl(?![a-z]))|xl(?![a-z])|[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", str(label)):
        if out and (x.isdigit() or re.fullmatch(r"(?i)v|fp|bf|int|q|full|pruned|scaled|safetensors|emaonly", x)):
            break
        out += [] if x.isdigit() else [x]
    return out


class Quick(ci.Comfy):
    """목록만 묻는 짧은 통로 — 엔진이 한 번 대답하지 않으면 더 기다리지 않고 폴더만 본다."""

    def req(self, *a, **k):
        if getattr(self, "dead", False):
            raise OSError("quiet")
        try:
            return super().req(*a, **k)
        except Exception:
            self.dead = True
            raise


OFF_SAY = "그림 엔진이 대답하지 않아 아직 확인 못 했습니다. 파일은 다 있습니다"


def size_ko(n) -> str:
    return f"{n / 1024 ** 3:.1f}GB" if n >= 1024 ** 3 / 10 * 9 else f"{n / 1024 ** 2:.0f}MB"


_SORT = tuple((K(x), x) for x in ("turbo", "schnell", "dev"))


_STAY = re.compile(r"(?:다른|딴)\s*(?:그림\s*|영상\s*)?모델\s*(?:으로|로)?\s*는?\s*(?:바꿔\s*)?(?:(?:그리|뽑|만들|바꾸|하|쓰)지\s*(?:는\s*)?(?:마|말)|(?:그리|뽑으|만들|바꾸|하|쓰)면\s*안|(?:그리|뽑|만드|바꾸|하|쓰)는\s*(?:건|거|것은)\s*(?:싫|안))")


class SlotPick:
    def __init__(self, app):
        self.app, self.blind, self.done, self.offers = app, "", {}, {}
        self.asked: dict = {}      # 받기 카드 번호 → 어느 모델에서 누르셨나
        self.seen: dict = {}      # 종류 → {pick, ok, why, need …} 마지막으로 본 것(칸 옆 표시)

    # ---------------- 기억 ----------------
    def state(self, kind) -> dict:
        try:
            o = json.loads(self.app.db.get("model_slot_" + kind, "") or "{}")
        except ValueError:
            o = {}
        return {k: str(o.get(k) or "") for k in ("pick", "prev", "base", "label")}

    def put(self, kind, **kw) -> dict:
        s = self.state(kind)
        if "pick" in kw and kw["pick"] != s["pick"]:
            kw.setdefault("prev", s["pick"])
            kw.setdefault("label", "")
        if "pick" in kw:
            self.seen.pop(kind, None)
        s.update({k: str(v or "")[:300] for k, v in kw.items()})
        self.app.db.set("model_slot_" + kind, json.dumps(s, ensure_ascii=False))
        return s

    def args(self, kind, text="") -> dict:
        """그림·영상 도구에 넘길 칸. 고르신 것이 없으면 「알아서」 가 읽을 말씀만."""
        s = self.state(kind)
        out = {"_say": str(text)[:600]} if text and kind == "image" else {}
        if s["pick"] and self.other(text, kind):      # 「다른 모델로 그려 줘」 — 이번 한 번만 알아서, 고르신 것은 빼고
            return dict(out, _drop=[self.label(kind)])
        if s["pick"]:
            if _STAY.search(str(text or "")):      # 「다른 모델로 그리지 마」 라고 하셨을 때만 멈춘다. 그 밖에는 안 되면 다른 모델로라도 만들어 드린다
                out["_only"] = True
            out.update(_pick=s["pick"], _prev=s["prev"] if s["prev"] != s["pick"] else "")
            if not out["_prev"] and s["base"] != s["pick"]:
                out["_prev"] = s["base"]
        return out

    def fell(self, kind, sc, used=""):
        """그려 본 뒤: 고르신 것이 그렸으면 「됨」, 못 그렸으면 까닭을 칸에 남긴다. 고르신 것은 그대로 둔다(결정 56 — 앞 모델로 돌려놓지 않는다)."""
        s, no = self.state(kind), next((sc[k] for k in ("slot_no", "slot_was") if isinstance(sc.get(k), dict)), None)
        if not s["pick"] or kind == "image" and s["pick"] != used:      # 그리는 사이 새로 고르셨으면 손대지 않는다
            return
        if no:
            self.seen[kind] = {"pick": s["pick"], "ok": False, "why": str(no.get("why") or ""), "need": no.get("need") or [], "node": str(no.get("node") or ""), "tried": True}
        elif sc.get("images") or sc.get("videos"):
            self.seen[kind] = {"pick": s["pick"], "ok": True, "why": "", "need": [], "node": ""}

    # ---------------- 그릴 수 있나(결정 56) ----------------
    def ask_node(self, comfy):
        def ask(cls):
            st, raw = comfy.req("GET", "/object_info/" + cls)
            return json.loads(raw.decode("utf-8") or "{}").get(cls) if st == 200 else None
        return ask

    def check(self, kind, e) -> dict:
        """목록의 한 줄로 지금 그릴 수 있나 → {ok: True · False · None(아직 확인 못 함), why, need, node}. 그리지는 않는다."""
        out = lambda ok, why="", need=(), node="": {"ok": ok, "why": why, "need": list(need), "node": node}      # noqa: E731
        t = self.app.cfg["tools"]
        folder = str(t.get("comfy_dir") or "")
        shelf = ci.Shelf(Quick(self.app.engines.comfy_url(), 2.0), folder)
        names = self.on_disk(shelf)
        if e.get("why"):
            return out(False, e["why"], e.get("need") or self.video_need(e, names) if kind == "video" else e.get("need") or [], e.get("node") or "")
        if kind == "video":
            miss = self.video_miss(e, names)
            if miss:
                return out(False, ms.LACK + " · ".join(ms.stem(x["file"]) for x in miss), miss)
            try:
                for src, n, home in e.get("links") or []:
                    p = ms.where(shelf.model_file, src, n)
                    no = ci.child_mark.SAY.rstrip(".") if ci.child_mark.marked(n, p) else ms.lend(os.path.join(folder, "models") if folder else "", p, n, home)
                    if no:
                        return out(False, f"「{ms.stem(n)}」 — {no}")
                    self.same_seen(p, shelf.model_file(home, n))
                no = ms.refused(self.video_flow(e, names), self.ask_node(shelf.comfy))
            except (OSError, ValueError, ci.http.client.HTTPException):
                return out(None, OFF_SAY)
            except (KeyError, TypeError):      # 흐름을 끝까지 짜 보지 못했다 — 됨이라고 하지 않는다
                return out(None, "끝까지는 확인하지 못했습니다")
            return out(False, str(no), node=no.node) if no else out(True)
        links: list = []
        try:
            wf = ms.flow(e, names, "{{PROMPT}}", links, shelf.model_file)
            for nd in wf.values():      # 함께 쓰는 파일이 깨져 있나
                for x, d in ms.LOADS.items():
                    n = nd["inputs"].get(x)
                    p = n and next((q for q in (shelf.model_file(f, n) for f in dict.fromkeys((d,) + ms.FAR)) if q), "")
                    if p and lora_info.broken(p):
                        return out(False, f"「{ms.stem(n)}」 파일이 깨져 있습니다. 그 파일을 지우신 뒤 다시 받으시면 됩니다")
            for src, n, home in links:
                p = ms.where(shelf.model_file, src, n)
                no = ci.child_mark.SAY.rstrip(".") if ci.child_mark.marked(n, p) else ms.lend(os.path.join(folder, "models") if folder else "", p, n, home)
                if no:
                    return out(False, f"「{ms.stem(n)}」 — {no}")
                self.same_seen(p, shelf.model_file(home, n))
            fresh: dict = {}
            wf = ms.exact(wf, lambda d: fresh[d] if d in fresh else fresh.setdefault(d, shelf.model_list(d)))
            no = ms.refused(wf, self.ask_node(shelf.comfy))
        except ms.Need as x:
            return out(False, str(x), [ms.part_row(k) for k in x.lack], x.node)
        except (OSError, ValueError, ci.http.client.HTTPException):
            if e["name"].lower().endswith(".gguf") and not self.app.engines.gguf_installed():
                return out(False, ms.NODE_KO["UnetLoaderGGUF"], node="gguf")
            return out(None, OFF_SAY)
        return out(False, str(no), node=no.node) if no else out(True)

    def same_seen(self, old, new):
        """앱이 이어 둔 파일은 앞서 본 그 파일이다 — 미성년 표시를 본 기록도 같은 줄로 적는다(기록이 없으면 그대로 두어 그리기 전에 새로 본다)."""
        m, k = getattr(self.app, "models", None), ci.child_mark
        try:
            if not m or not old or not new or not os.path.samefile(old, new):
                return
            with m.look_lock:
                book = k.book_of(old)
                o = k.load(book)
                was, st = o["seen"].get(old), os.stat(new)
                if was and was[:2] == [st.st_size, st.st_mtime_ns] and new not in o["seen"] and not o.get("broken"):
                    k.save(book, {"bad": o["bad"], "seen": dict(o["seen"], **{new: was})})
        except OSError:
            pass

    @staticmethod
    def video_miss(e, names) -> list:
        """고르신 영상 모델과 한 벌인데 폴더에 없는 파일들(video_models.json 의 고정된 판 · 지문 그대로)."""
        have = {}
        for m in vf.set_files(e["set"]):
            have.setdefault(m["folder"], names(m["folder"]) + (names("unet") if m["folder"] == "diffusion_models" else names("clip") if m["folder"] == "text_encoders" else []))
        lack = vf.find_files(have, [m["key"] for m in vf.set_files(e["set"])])[1]
        return [{"key": m["key"], "label": ms.stem(m["path"]), "file": vf.base_name(m["path"]), "folder": m["folder"], "size": m["bytes"], "sha256": m["sha256"], "url": f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{m['path']}", "page": "https://huggingface.co/" + m["repo"], "gated": False}
                for m in lack if m["key"] not in (e.get("swap") or {})]

    @staticmethod
    def video_flow(e, names) -> dict:
        """고르신 영상 모델로 실제로 넣을 흐름 그대로(첫 그림이 있는 짧은 한 편)."""
        keys = [m["key"] for m in vf.set_files(e["set"])]
        have = {m["folder"]: names(m["folder"]) for m in vf.set_files(e["set"])}
        wf = vf.build("best" if e["set"] == "best" else "fast", dict(vf.find_files(have, keys)[0], **e["swap"]), "a cat", "9:16", 1, 1, "x.png")[0]
        for nd in wf.values():
            if nd["class_type"] == "UNETLoader" and str(nd["inputs"].get("unet_name") or "").lower().endswith(".gguf"):
                nd.update(class_type="UnetLoaderGGUF", inputs={"unet_name": nd["inputs"]["unet_name"]})
        return ms.exact(wf, names)

    def marks(self, kind, items) -> dict:
        """목록의 줄마다 (됨 True · 안 됨 False · 확인 전 None, 까닭, 필요한 파일). 여기서는 잇거나 바꾸지 않고 보기만 한다."""
        shelf = ci.Shelf(Quick(self.app.engines.comfy_url(), 2.0), str(self.app.cfg["tools"].get("comfy_dir") or ""))
        names, ask, known, out = self.on_disk(shelf), self.ask_node(shelf.comfy), {}, {}
        memo = lambda c: known[c] if c in known else known.setdefault(c, ask(c))      # noqa: E731
        for e in items:
            miss = self.video_miss(e, names) if kind == "video" and not e["why"] else []
            if e["why"] or miss:
                out[e["key"]] = (False, e["why"] or ms.LACK + " · ".join(x["label"] for x in miss), e.get("need") or miss)
                continue
            try:
                links: list = []
                wf = self.video_flow(e, names) if kind == "video" else ms.exact(ms.flow(e, names, "{{PROMPT}}", links, shelf.model_file), names)
                no = ms.refused(wf, memo, not (links or e.get("links")))
                out[e["key"]] = (no is None, str(no or ""), [])
            except ms.Need as x:
                out[e["key"]] = (False, str(x), [])
            except (OSError, ValueError, KeyError, TypeError, ci.http.client.HTTPException):
                out[e["key"]] = (None, "", [])
        return out

    def video_need(self, e, names) -> list:
        """못 쓰는 영상 모델 → 대신 앱이 쓸 수 있는 공식 한 벌에서 아직 없는 것."""
        if e.get("broken") or e.get("kid") or "깨져" in e["why"] or "혼자서는" in e["why"]:
            return []
        return self.video_miss({"set": e["set"]}, names)

    def look(self, kind, items=None) -> dict:
        """지금 고르신 것을 다시 본다(칸 옆 표시). 그리다 실패한 까닭은 다시 고르시거나 파일이 달라질 때까지 남긴다."""
        s, was = self.state(kind), self.seen.get(kind) or {}
        if not s["pick"]:
            return {}
        items, why = self.rows(kind) if items is None else (items, "")
        e = ms.find(items, s["pick"])
        got = {"ok": None, "why": why, "need": [], "node": ""} if why else {"ok": False, "why": "폴더에 그 파일이 없습니다", "need": [], "node": ""} if e is None else self.check(kind, e)
        if was.get("tried") and was.get("pick") == s["pick"] and got["ok"] and not was.get("need") and not was.get("node"):
            got = was
        self.seen[kind] = dict(got, pick=s["pick"])
        return self.seen[kind]

    def mark(self, kind):
        """칸 옆에 적을 것: True 됨 · False 안 됨 · None 확인 전 · "" 고르신 것 없음."""
        p, was = self.state(kind)["pick"], self.seen.get(kind) or {}
        return "" if not p else was["ok"] if was.get("pick") == p else "look"      # look = 아직 안 봄(화면이 한 번 물어본다)

    @staticmethod
    def line_no(no, again=False) -> str:
        """못 그린 까닭 한 줄. again = 같은 까닭을 바로 앞에서 말씀드렸다 — 더 짧게."""
        need, video = no.get("need") or [], no.get("kind") == "video"
        nm, cant = f"「{lora_info.label(no.get('label') or '', 40)}」 모델", "못 뽑습니다" if video else "못 그립니다"
        what = " · ".join(x["label"] for x in need)
        cnt = {1: "하나", 2: "둘", 3: "셋", 4: "넷"}.get(len(need), f"{len(need)}개")
        if need and str(no.get("why") or "").startswith(ms.LACK):
            return f"아직 {cant}({what} 없음)." if again else f"{nm}은 같이 쓰는 파일 {cnt}({what})이 없어 아직 {cant}. 받으시거나 다른 모델로 할 수 있습니다."
        if no.get("node") == "gguf":
            return f"아직 {cant}(GGUF 여는 부품 없음)." if again else f"{nm}은 GGUF 를 여는 부품이 없어 아직 {cant}. 받으시거나 다른 모델로 할 수 있습니다."
        why = re.sub("^" + re.escape(ms.NO_FLOW) + r"(?:\([^)]*\))?\.\s*", "", str(no.get("why") or ""))
        return f"이 모델로는 아직 {cant}. 다른 모델로 할 수 있습니다." if again else f"{nm}로는 아직 {cant}. {why}."

    def said_no(self, no) -> list:
        """못 그린 답 밑에 붙일 단추: 「받기」 · 「다른 모델로 그리기」. 까닭은 답 글 한 줄이 말한다(say_no) — 한 화면에 같은 말을 두 번 하지 않게."""
        need, kind = no.get("need") or [], "video" if no.get("kind") == "video" else "image"
        gb = sum(x.get("size") or 0 for x in need)
        get = need or no.get("node") == "gguf"
        return [{"type": "model_acts", "slot": kind, "key": no.get("key") or "", "why": str(no.get("why") or "")[:200],
                 "acts": ([{"label": f"필요한 파일 받기({size_ko(gb)})" if gb else "필요한 부품 받기", "do": "slot_get", "kind": kind, "key": no.get("key") or ""}] if get else []) +
                 [{"label": f"다른 모델로 {'뽑기' if kind == 'video' else '그리기'}", "do": "slot_other", "kind": kind}]}]

    def say_no(self, cid, no, brain) -> str:
        """못 그린 답의 글: 앱이 까닭 한 줄을 적고, 두뇌가 쓴 글에서 같은 이야기는 뺀다(다른 부탁의 답은 남긴다)."""
        was, kind = self.failed_before(cid), "video" if no.get("kind") == "video" else "image"
        again = bool(was) and was["kind"] == kind and was["why"] == str(no.get("why") or "")[:200]
        left = [x for x in re.split(r"(?<=[.!?…~])\s+|\n+", str(brain or "")) if len(x.strip()) > 8 and not _SAME_TALK.search(x) and x.strip(" .") not in str(no.get("why") or "")]
        return "\n\n".join([self.line_no(no, again)] + (["\n".join(x.strip() for x in left)] if left else []))

    def failed_before(self, cid) -> dict:
        """바로 앞에서(그 뒤 「받기」 줄이 끼었어도) 고르신 모델로 못 만들었나 → {kind, why, mid: 그 답의 번호}. 그 뒤에 그림 · 영상이 나왔으면 {}.
        영상은 뽑다가 실패하면 손 작업 결과로만 남는다 — 그것도 본다."""
        for r in self.app.db.q("SELECT id, tools FROM messages WHERE conv_id=? AND role='assistant' ORDER BY id DESC LIMIT 4", (int(cid),)) if cid else []:
            try:
                cs = [c for c in json.loads(r["tools"] or "[]") if isinstance(c, dict)]
            except ValueError:
                cs = []
            for c in reversed(cs):
                if c.get("type") == "model_acts" and any(a.get("do") == "slot_other" for a in c.get("acts") or []):
                    return {"kind": "video" if c.get("slot") == "video" else "image", "why": str(c.get("why") or ""), "mid": r["id"]}
                if c.get("images"):
                    return {}
                h = self.app.db.one("SELECT fn, args, status, result_json FROM hand_actions WHERE id=?", (c.get("hand_id"),)) if c.get("type") in ("hand", "hand_result") else None
                if h and h["fn"] == "comfy_video" and h["status"] not in ("pending", "running"):
                    try:
                        no = (json.loads(h["result_json"] or "{}").get("slot_no") or json.loads(h["args"] or "{}").get("drop") and {}) if h["status"] == "failed" else None      # drop = 다른 모델로 뽑다가 또 실패
                    except ValueError:
                        no = None
                    return {"kind": "video", "why": str(no.get("why") or ""), "mid": r["id"]} if isinstance(no, dict) else {}
        return {}

    def other(self, text, kind="image") -> bool:
        """「다른 모델로 그려 줘(뽑아 줘)」 인가 — 그 종류를 못 만들었다고 한 바로 뒤에만. 「다른 그림 모델로」 처럼 분명하면 언제나.
        하지 말라는 말 · 묻는 말 · 그림 속 이야기(「배경을 다른 걸로」 「고양이 말고 다른 걸로」)는 아니다."""
        t = str(text or "").strip()[:200]
        m = _OTHER_ONE.search(t)
        if not m or _REFUSED.search(t[:m.end() + 6]) or re.match(r"\s*(?:[?？]|는\s*(?:건|거|것))", t[m.end():]):
            return False
        now = getattr(getattr(self.app, "saying", None), "now", None) or (0, 0)
        of = (m.group("of") or m.group("of2") or "").strip()
        if of:
            return of == ("영상" if kind == "video" else "그림")
        if (m.group("what") or m.group("what2")) != "모델":      # 걸 · 거: 다른 이야기가 끼어 있으면 무엇을 바꾸라는 것인지 모른다
            pre = t[:m.start()]
            for _f, rx in NAMES:
                pre = rx.sub("모델", pre)
            if not re.fullmatch(r"(?:" + _THAT + r"[\s,.!~]*)*", pre.strip()) or not _PLAIN_MID.fullmatch(m.group("mid")):
                return False
        return self.failed_before(now[0]).get("kind") == kind

    def again(self, cid, text, kind="image") -> str:
        """「다른 모델로 그려 줘」 뿐인 말씀이면, 못 그렸던 그 말씀을 이어 붙인다(전신 · 9:16 처럼 앞에서 하신 말씀을 잃지 않게)."""
        was = self.failed_before(cid) if len(text or "") <= 40 and self.other(text, kind) else {}
        r = self.app.db.one("SELECT content FROM messages WHERE conv_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1", (int(cid), was["mid"])) if was.get("kind") == kind else None
        return r["content"][:400] + "\n" + text if r else text

    def get(self, cid, kind, key="") -> dict:
        """모델 칸의 「받기」 → 기존 「모델 받기」 카드. 돌려줌 = model_pick.pick 과 같은 꼴."""
        app = self.app
        items, why = self.rows(kind)
        e = ms.find(items, key or self.state(kind)["pick"])
        got = {"why": why, "need": [], "node": ""} if why else {"why": "폴더에 그 파일이 없습니다", "need": [], "node": ""} if e is None else self.check(kind, e)
        if got["node"] == "gguf":
            no, _w, info = app.hand_prepare(cid, "comfy_setup", {"action": "prepare_people"})
            if no:
                return app.models.say(no)
            hid = app.hand_create(cid, info, False)
            self.asked[hid] = e["key"]
            return {"text": "GGUF 모델을 여는 부품을 받겠습니다. 끝나면 그림 엔진을 다시 켭니다.", "chips": [{"type": "hand", "hand_id": hid}], "hands": [hid], "new": True}
        need = got["need"]
        if not need:
            return app.models.say((got["why"] + ". 앱이 대신 받을 수 있는 파일은 없습니다.") if got["why"] else "필요한 파일이 다 있습니다. 받을 것이 없습니다.")
        m, on = app.models, self.coming()
        need = [x for x in need if x["url"] not in on]
        if not need:
            return m.say("필요한 파일을 이미 받는 중입니다. 다 받으면 모델 칸이 스스로 바뀝니다.")
        rows = [{"n": i, "site": "hf", "name": ms.stem(x["file"]), "kind": "part", "base": lora_info.UNKNOWN, "folder": x["folder"], "filename": x["file"], "url": x["url"], "page": x["page"], "size": x["size"], "sha256": x["sha256"]} for i, x in enumerate(need, 1)]
        with m.one:      # 고르실 표는 그대로 두고, 받을 목록만 같은 길에 잠깐 태운다
            was = m.live.get(int(cid))
            m.live[int(cid)] = {"fid": "slot", "rows": rows, "query": ""}
            try:
                r = m._pick(cid, [x["n"] for x in rows], "slot", boss=True)
            finally:
                m.live.pop(int(cid), None) if was is None else m.live.__setitem__(int(cid), was)
        self.asked.update({h: e["key"] for h in r.get("hands") or []})
        chips = [dict(c, acts=[a for a in c["acts"] if a["do"] in ("open", "keys")]) if c["type"] == "model_acts" else c for c in r["chips"] if c["type"] != "model_pick"]
        return dict(r, text=re.sub(r"(?m)\b\d+번 (?=「)", "", r["text"]).replace("「다시 확인」을", "모델 칸의 「받기」를"), chips=[c for c in chips if c["type"] != "model_acts" or c["acts"]])

    def progress(self, hid) -> str:
        """받는 정도 한 줄."""
        r = self.app.db.one("SELECT progress FROM hand_actions WHERE id=?", (hid,)) if hid else None
        try:
            p = json.loads((r["progress"] if r else "") or "{}")
            n, tot = float(p.get("n") or 0), float(p.get("total") or 0)
        except (ValueError, TypeError):
            return ""
        k = re.match(r"\d+개 중 \d+번째", str(p.get("message") or ""))
        return " · ".join(x for x in (k.group(0) if k else "", f"{int(n * 100 / tot)}%" if tot else "") if x)

    def coming(self) -> dict:
        """받는 중이거나 확인을 기다리는 파일 주소 → 카드 번호."""
        out = {}
        for h in self.app.db.q("SELECT id, args FROM hand_actions WHERE fn='comfy_setup' AND status IN ('pending','running') ORDER BY id DESC LIMIT 40"):
            try:
                out.update({u: h["id"] for u in self.app.models.urls_of(h["args"])})
            except ValueError:
                pass
        return out

    def getting(self, need) -> int:
        """그 파일들을 받는 중인 카드 번호(없으면 0)."""
        urls = {x["url"] for x in need}
        for h in self.app.db.q("SELECT id, args FROM hand_actions WHERE fn='comfy_setup' AND status IN ('pending','running') ORDER BY id DESC LIMIT 40"):
            try:
                if urls & set(self.app.models.urls_of(h["args"])) or not need and json.loads(h["args"] or "{}").get("action") == "prepare_people":
                    return h["id"]
            except ValueError:
                pass
        return 0

    def label(self, kind) -> str:
        s = self.state(kind)
        return s["label"] or ms.stem(s["pick"])      # 두 파일짜리 영상 모델은 목록과 같은 한 이름

    # ---------------- 목록 ----------------
    def on_disk(self, shelf):
        """폴더 이름 → 모델 이름들. 엔진 목록에 폴더에 있는 것을 더한다(엔진 목록이 옛것일 수 있고, .gguf 는 엔진이 이 목록에 넣지 않는다)."""
        folder = shelf.comfy_dir
        got: dict = {}

        def names(d):
            if d not in got:
                got[d] = shelf.model_list(d)
                p = os.path.join(folder, "models", d)
                if folder and os.path.isdir(p):      # 엔진 목록이 옛것일 수 있어 폴더도 같이 — 방금 넣으신 파일도 바로 보이게
                    been = {x.replace("\\", "/").lower() for x in got[d]}
                    for root, _d, files in os.walk(p, followlinks=True):
                        for f in files:
                            n = os.path.relpath(os.path.join(root, f), p).replace(os.sep, "/")
                            if ms.FILE_RX.search(f) and n.lower() not in been and not ci.child_mark.marked(n, os.path.join(root, f)):
                                got[d] = got[d] + [n]
            return got[d]
        return names

    def rows(self, kind) -> tuple:
        """(폴더의 모델 줄들, 못 보는 까닭). 그림을 그리는 중에도 바로 보이게 도구를 거치지 않고 여기서 읽는다."""
        app = self.app
        t = app.cfg["tools"]
        if app.engines.outside():
            return [], "그림 엔진이 이 컴퓨터 밖에 있어 모델 폴더를 볼 수 없습니다"
        folder = str(t.get("comfy_dir") or "")
        shelf = ci.Shelf(Quick(app.engines.comfy_url(), 1.0), folder)
        got: dict = {}

        def names(d):
            if d not in got:
                got[d] = shelf.model_list(d)
                p = os.path.join(folder, "models", d)
                if folder and os.path.isdir(p):      # 엔진 목록이 옛것일 수 있어 폴더도 같이 — 방금 넣으신 파일도 바로 보이게
                    been = {x.replace("\\", "/").lower() for x in got[d]}
                    for root, _d, files in os.walk(p, followlinks=True):
                        for f in files:
                            n = os.path.relpath(os.path.join(root, f), p).replace(os.sep, "/")
                            if ms.FILE_RX.search(f) and n.lower() not in been and not ci.child_mark.marked(n, os.path.join(root, f)):
                                got[d] = got[d] + [n]
            return got[d]
        items = ms.rows(names, shelf.model_file, kind)
        return items, "" if items or folder and os.path.isdir(os.path.join(folder, "models")) else "그림 엔진 폴더를 찾지 못했습니다"

    def public(self, kind) -> dict:
        items, why = self.rows(kind)
        s = self.state(kind)
        gone = []
        if not why:
            for k in dict.fromkeys(x for x in (s["pick"], s["base"]) if x):
                if ms.find(items, k) is None and not ci.child_mark.marked(k) and not any(os.path.isfile(os.path.join(str(self.app.cfg["tools"].get("comfy_dir") or ""), "models", d, *k.split("/")[1:])) for d in ms.DIRS):
                    gone.append({"key": k, "label": ms.stem(k), "ask": f"{ms.stem(k)} 모델 찾아서 받아 줘"})
        cur, base = ms.find(items, s["pick"]), ms.find(items, s["base"])
        if cur and cur["label"] != s["label"]:
            s = self.put(kind, label=cur["label"])
        st = {} if not s["pick"] else self.look(kind, None if why else items)
        if st.get("need") or st.get("node") == "gguf":
            hid = self.getting(st["need"])
            st = dict(st, getting=hid, progress=self.progress(hid))
            if hid:
                h, on = self.app.db.one("SELECT status FROM hand_actions WHERE id=?", (hid,)), self.coming()
                rest = [x for x in st["need"] if x["url"] not in on]
                st.update(wait=bool(h) and h["status"] == "pending", shared=self.asked.get(hid, s["pick"]) != s["pick"], rest=sum(x["size"] for x in rest))      # shared = 다른 모델에서 누르신 받기가 같이 쓰는 파일을 받고 있다
        marks = {} if why else self.marks(kind, items)
        if cur and st:      # 고르신 줄은 칸 옆 표시와 같은 말을 한다
            marks[cur["key"]] = (st["ok"], st["why"], st["need"])
        items = sorted(items, key=lambda e: {True: 0, None: 1}.get(marks[e["key"]][0], 2) if marks else 0)      # 되는 것 먼저(같은 것끼리는 하던 차례)
        return {"state": st, "kind": kind, "title": KO[kind], "pick": cur["key"] if cur else s["pick"], "pick_label": ms.stem(s["pick"]) if not cur and s["pick"] else cur["label"] if cur else "", "base": base["key"] if base else s["base"], "gone": gone, "why": why,
                "rows": [{"key": e["key"], "label": e["label"], "family": "" if e["family"] == lora_info.UNKNOWN else e["family"], "size": e["size"], "why": marks[e["key"]][1] if marks else e["why"], "need": marks[e["key"]][2] if marks else [], "node": e.get("node") or "", "ok": marks[e["key"]][0] if marks else None} for e in items]}

    def light(self) -> dict:
        """단추에 적을 것만(폴더를 읽지 않음)."""
        return {k: {"pick": self.state(k)["pick"], "label": self.label(k), "ok": self.mark(k)} for k in KINDS}

    # ---------------- 말로 고르기 ----------------
    @staticmethod
    def _by_file(items, text) -> list:
        """파일 이름으로 부르신 것 → [(줄, 시작, 끝)]. 이름 앞 낱말부터 이어 맞춘다(「Juggernaut XL 로」)."""
        out = []
        for e in items:
            w = [x for x in re.split(r"[\W_]+", e["label"]) if x]
            for n in range(len(w), 0, -1):
                got = "".join(w[:n]).lower()
                if len(got) < 4 or n < len(w) and all(_WORDY.fullmatch(x) for x in w[:n]):
                    break
                m = re.search(r"(?i)(?<![0-9a-z가-힣])" + r"[\W_]*".join(map(re.escape, w[:n])) + r"(?![0-9a-z])", text) or n == len(w) and _by_ko(e["label"], text)
                if m:
                    out.append((e, m.start(), m.end(), len(got)))
                    break
        top = max((x[3] for x in out), default=0)
        return [x[:3] for x in out if x[3] == top]

    @staticmethod
    def _by_sound(items, text) -> list:
        """이름 표에 없는 파일 이름을 한글 소리로 부르신 것 → [(줄, 시작, 끝, 똑같은가)]. 소리가 똑같고 길 때만 앱이 바로 알아듣고, 비슷하거나 짧으면 차선우가 고른다."""
        spans = []
        ws = list(re.finditer(r"[가-힣A-Za-z0-9]+", text))
        for i in range(len(ws)):
            for j in range(i, min(i + 3, len(ws))):
                if j > i and text[ws[j - 1].end():ws[j].start()].strip():
                    break
                a, b = ws[i].start(), ws[j].end()
                x = text[a:b]
                bare = re.sub(r"\s*(?:모델|버전)$", "", re.sub(_PART + "$", "", x))      # 「리얼비즈로」 의 로는 이름이 아니다
                if len(re.findall(r"[가-힣]", bare)) >= 2 and not _NOT_NAME.search(bare):
                    spans.append((a, a + len(bare), mf.sound(bare)))
        out = []
        for e in items if spans else []:
            w = _words(e["label"])
            for n in range(len(w), 0, -1):
                if all(_PLAIN.match(x) for x in w[:n]):
                    break
                ks = mf.sound(" ".join(w[:n]))
                for a, b, mine in spans:
                    if any(len(k) >= 3 and k in ks for k in mine):
                        out.append((e, a, b, max(len(k) for k in mine & ks)))
        top = max((x[3] for x in out), default=0)
        return [(e, a, b, n >= 4) for e, a, b, n in out if n == top and (n >= 4 or _RO.match(text[b:]) or _BY.match(text[b:]))]

    @staticmethod
    def _kind(what) -> str:
        return "video" if re.match(r"영상|비디오|동영상", what or "") else "image" if re.match(r"그림|이미지", what or "") else ""

    def _names(self, t, kinds, loose=False) -> list:
        """말씀에 든 모델 이름들 → [(종류, 줄 또는 None, 계열, 시작, 끝)]. 폴더를 볼 수 없으면 빈 목록. loose = 소리가 짧게만 맞는 것까지."""
        out = []
        for kind in kinds:
            fams = [(f, m) for f, rx in NAMES if (f in ms.VIDEO_FAMS) == (kind == "video") for m in rx.finditer(t)]
            if not fams and not re.search(r"[A-Za-z]{3}|모델", t) and not _KNOWN.search(t) and not (_USE.search(t) or _NOT.search(t)):
                continue
            items, why = self.rows(kind)
            if why:
                self.blind = why
                continue
            heard = self._by_sound(items, t)
            files = [x for x in self._by_file(items, t) if not any(sure and a <= x[1] and x[2] < b for _e, a, b, sure in heard)]      # 「포니 디퓨전」 은 포니가 아니라 그 파일
            out += [(kind, e, e["family"], a, b) for e, a, b in files]
            for f, m in fams:
                if any(a <= m.start() < b or m.start() <= a < m.end() for _k, _e, _f, a, b in out):
                    continue
                same = [e for e in items if e["family"] == f or f == "Flux 2 Dev" and e["family"] == "Flux 2"]
                if f == "Flux 1" and not same and not re.search(r"(?:1|원)", m.group(0)):      # 그냥 「플럭스」 — 폴더에 있는 플럭스로
                    same = [e for e in items if e["family"].startswith("Flux")]
                same.sort(key=lambda e: (not e["ready"], sum(1 for a_, b_ in _SORT if re.search(a_, m.group(0), re.I) and not re.search(b_, e["label"], re.I)), bool(ms._NOT_AUTO.search(e["label"])), not e["name"].lower().endswith(".gguf"), e["label"].lower()))
                out.append((kind, same[0] if same else None, f, m.start(), m.end()))
            hit = lambda a, b: any(x[3] < b and a < x[4] for x in out)      # noqa: E731
            for e, a, b, sure in heard:
                if (sure or loose) and not hit(a, b):
                    out.append((kind, e, e["family"], a, b))
            for en, ks in mf.NAME_KO.items():      # 아는 모델 이름인데 폴더에 없다 — 없다고 말씀드린다
                m = re.search(r"(?i)(?<![0-9a-z가-힣])" + K(en) + _AFTER_KO, t) if kind == "image" and en in _FILES else None
                if m and not hit(m.start(), m.end()):
                    out.append((kind, None, ks[0], m.start(), m.end()))
        return out

    def unknown(self, text) -> str:
        """「○○로 그려 줘」 의 ○○ 가 모델 이름 같은데 모르는 이름 → 그 말. 아니면 빈 글."""
        t = str(text or "")
        for m in _SPOT.finditer(t):
            w = m.group(1).strip()
            if _LOAN.search(w) and not _NOT_NAME.search(w) and not any(x[3] < m.end(1) and m.start(1) < x[4] for x in self._names(t, KINDS)):
                return w
        return ""

    def only(self, text) -> dict | None:
        """바꾸라는 말뿐인 문장인가 → {kind, do: pick·auto·base·setbase, row, family}. 다른 일이 섞였으면 None(두뇌에게)."""
        t, self.blind = str(text or "").strip(), ""
        if not t or len(t) > 60 or not re.search(r"모델|바꿔|바꾸자|변경|기본|(?:으)?로\s*(?:해|하자|써|쓰자|가자|고정|설정|부탁)", t) or re.search(r"차이|비교|어때|왜(?![가-힣])", t):
            return None
        for rx, do in ((ONLY_AUTO, "auto"), (ONLY_GO, "base"), (ONLY_NOW, "now")):
            m = rx.match(t)
            if m:
                g = m.groupdict()
                return {"kind": self._kind(g.get("what") or g.get("w2")) or "image", "do": do}
        for kind, e, fam, a, b in self._names(t, KINDS):
            rest = _drop(t[:a]) + "\x00" + t[b:]      # 「○○ 말고 △△로 해 줘」
            m, do = ONLY_BASE.match(rest) or ONLY_SETB.match(rest), "setbase"
            if not m:
                m, do = ONLY_NAME.match(rest) or ONLY_USE.match(rest), "pick"
            if m and self._kind(m.group("what")) in ("", kind):
                return {"kind": kind, "do": do, "row": e, "family": fam}
        return {"kind": "image", "do": "blind"} if self.blind and any(ONLY_NAME.match(t[:m.start()] + "\x00" + t[m.end():]) for _f, rx in NAMES for m in rx.finditer(t)) else None

    def drawing(self, kind, text, direct=False) -> dict | None:
        """그림(영상)을 정말 만드는 차례에만: 말씀에 「○○ 로」 가 있으면 그 모델. direct = 두뇌를 거치지 않고 앱이 바로 만드는 길(「그림」 단추 · 「지금 만들기」) — 맡길 두뇌가 없으니 「써서」 도 앱이 듣는다."""
        t, self.blind = str(text or ""), ""
        if len(t) > 400:
            return None
        m = _BASE_DRAW.search(t)
        if m and not _REFUSE.match("로" + t[m.end():]):
            return {"kind": kind, "do": "base"}
        if _ASK.search(t) and not re.search(r"(?:으)?로\s*(?:\S+\s+){0,4}?(?:그려|뽑아|만들어|바꿔)", t):
            return None
        both = {(x[1] or {}).get("key") or x[2] for x in self._names(t, (kind,)) if _RO.match(t[x[4]:]) and not _NOT.match(t[x[4]:]) and not _REFUSE.match(t[x[4]:])}
        if len(both) > 1 and not direct:      # 「배경은 ○○로 사람은 △△로」 — 차선우가 정한다
            return None
        for k, e, fam, _a, b in self._names(t, (kind,)):
            if self._said(t, b) and not _REFUSE.match(t[b:]) and not _WAS.match(t[b:]) and (direct or not _BY.match(t[b:])) and (re.match(_TAIL + r"(?:으)?로", t[b:]) or not re.search(r"[가-힣]에(?:는|다|다가)?\s*$", t[:_a]) or re.search(r"(?:이번|다음)\s*(?:그림|작업|장면|장)?에(?:는)?\s*$", t[:_a])) and (any(rx.match(t[_a:]) for _f, rx in NAMES) or re.match(_TAIL + r"(?:으)?로", t[b:]) or _BASE_SET.match(t[b:])):      # 파일 이름 첫 낱말만으로는 「○○ 로」 일 때만
                return {"kind": k, "do": "setbase" if _BASE_SET.match(t[b:]) else "pick", "row": e, "family": fam}
        return None

    def _wanted(self, t, kinds, loose=False) -> list:
        """말씀에 든 모델 이름들. 앱은 다시 재판하지 않는다 — 바로 뒤에 분명한 거절(쓰지 마 · 말고 · 대신 · 하면 안 돼)이 있거나, 전에 그린 그림 · 두뇌 모델 이야기인 것만 뺀다."""
        out = []
        for x in self._names(t, kinds, loose):
            rest = t[x[4]:]
            if not (_NOT.match(rest) or _REFUSE.match(rest) or _WAS.match(rest) or _BRAIN.search(t[:x[3]]) or re.match(r"\s*[」』\"'”’]?\s*(?:이?라고|이?라는)", rest)):
                out.append(x)
        use = [x for x in out if _RO.match(t[x[4]:]) or _BY.match(t[x[4]:])]      # 「○○는 별로니까 △△ 써서」 — 쓰라고 하신 이름이 따로 있으면 그것만
        return use or out

    @staticmethod
    def _said(t, end) -> bool:
        """그 이름 뒤가 「…로」 · 「…써서」 인가. 「말고」 · 「로 그린 그림」 · 「로 하지 마」 는 아니다."""
        rest = t[end:]
        if _NOT.match(rest) or _PAST.match(re.sub(r"^" + _TAIL, "", rest)):
            return False
        return bool(_RO.match(rest) or _BASE_SET.match(rest))

    def take(self, got) -> dict:
        """들은 것을 기억해 둔다 → {text: 한 줄, ok, chips}."""
        kind, ko = got["kind"], KO[got["kind"]]
        if got["do"] == "blind":
            return {"text": self.blind + ".", "ok": False}
        if got["do"] == "now":
            s = self.state(kind)
            if not s["pick"]:
                return {"text": f"지금은 {ko}을 알아서 고르고 있습니다. 기본으로 삼으실 모델을 먼저 골라 주세요.", "ok": False}
            self.put(kind, base=s["pick"])
            return {"text": f"「{self.label(kind)}」 모델을 기본 {ko}로 삼았습니다.", "ok": True}
        if got["do"] == "auto":
            self.put(kind, pick="")
            return {"text": f"{ko}은 폴더에 있는 것 가운데 맞는 것으로 알아서 고르겠습니다.", "ok": True}
        if got["do"] == "base":
            b = self.state(kind)["base"]
            if not b:
                return {"text": f"기본으로 정해 두신 {ko}이 아직 없습니다. 「{ko}」 단추에서 고르신 뒤 「기본으로 삼기」 를 누르시면 됩니다.", "ok": False}
            self.put(kind, pick=b)
            return {"text": f"{ko}을 기본으로 정해 두신 「{lora_info.label(b, 40)}」 모델로 바꿨습니다.", "ok": True}
        e = got.get("row")
        if e is None:
            return {"text": f"{got['family']} {'영상' if kind == 'video' else '그림'} 모델이 폴더에 아직 없습니다. 「{got['family']} 모델 찾아서 받아 줘」 라고 하시면 찾아 드립니다.", "ok": False}
        self.put(kind, pick=e["key"], label=e["label"], **({"base": e["key"]} if got["do"] == "setbase" else {}))
        c = self.look(kind)
        made = "뽑을" if kind == "video" else "그릴"
        if c.get("ok") is False:
            size = sum(x["size"] for x in c["need"])
            more = f" 받을 것은 모두 {size_ko(size)}입니다." if size else ""
            return {"text": f"{ko}을 「{e['label']}」 모델로 골라 두었습니다." + (" 기본으로도 삼았습니다." if got["do"] == "setbase" else "") + f" 아직 {made} 수는 없습니다. {c['why']}.{more}", "ok": True, "chips": self.said_no({"kind": kind, "key": e["key"], "label": e["label"], "why": c["why"], "need": c["need"], "node": c["node"]})[1:]}
        tail = f" {c['why']}." if c.get("ok") is None and c.get("why") else ""
        return {"text": ("이제 영상은" if kind == "video" else "이제 그림은") + f" 「{e['label']}」 모델로 " + ("뽑습니다." if kind == "video" else "그립니다.") + (" 기본으로도 삼았습니다." if got["do"] == "setbase" else "") + tail, "ok": True}

    def before_brain(self, text) -> dict | None:
        """바꾸라는 말뿐이면 두뇌를 거치지 않고 바로 바꾸고 한 줄."""
        got = self.only(text)
        r = self.take(got) if got else None
        return {"text": r["text"], "chips": r.get("chips") or []} if r else None

    # ---------------- 차선우가 고르기(결정 47) ----------------
    @staticmethod
    def _about(t) -> bool:
        """그림·영상 모델을 쓰라거나 바꾸라는 말씀일 수 있나."""
        return bool(len(t) <= 400 and _USE.search(t) and (_PICTURE.search(t) or not _OTHER.search(t)) and (_DO.search(t) or not _QUIZ.search(t)))

    def offer(self, text) -> bool:
        """이 말씀에 도구를 실을까: 모델 이름이나 「모델 바꿔」 가 있는데 앱이 스스로 바꾸지 않는 말씀. 한 말씀에 한 번만 셈한다."""
        t = str(text or "")
        key = getattr(getattr(self.app, "saying", None), "now", None) or t
        if key not in self.offers:
            named = self._about(t) and (any(rx.search(t) for _f, rx in NAMES) or bool(_MODEL_WORD.search(t)) or bool(_BACK.search(t)) or any(e for k in KINDS for e in self._names(t, (k,), True)) or bool(self.unknown(t)))
            if len(self.offers) > 200:
                self.offers.clear()
            self.offers[key] = named and not (re.search(_MAKE, t) and (self.drawing("image", t) or self.drawing("video", t)))
            return self.offers[key]
        return self.offers.get(key, False)

    def by_tool(self, args, text) -> dict:
        """차선우가 부른 것 → {ok, text}. 사용자 말씀에 없는 모델로는 바꾸지 않는다."""
        t, a = str(text or ""), args if isinstance(args, dict) else {}
        do, want = str(a.get("do") or "pick"), str(a.get("model") or "").strip()[:120]
        kinds = (a["kind"],) if a.get("kind") in KINDS else ()
        no = lambda s: {"ok": False, "text": "모델을 바꾸지 않았다. " + s}      # noqa: E731
        if not self._about(t):
            return no("본부장님 말씀이 그림·영상 모델을 바꾸라는 말씀이 아니다. 하시던 일을 그대로 한다.")
        if do in ("auto", "default", "previous"):
            kind = (kinds or (self._kind((re.search(r"영상|비디오|동영상", t) or [""])[0]) or "image",))[0]
            if do == "previous" and _BACK.search(t):
                s = self.state(kind)
                if not s["pick"]:
                    return no("지금 고르신 모델이 없어 돌아갈 앞 모델도 없다.")
                self.put(kind, pick=s["prev"])
                n = self.label(kind)
                got = {"ok": True, "text": f"{KO[kind]}을 앞에 쓰시던 「{n}」 모델로 돌렸습니다." if n else f"{KO[kind]}은 앞에 쓰시던 대로 알아서 고르겠습니다."}
            elif do == "auto" and _AUTO.search(t) or do == "default" and re.search(_BASE_DRAW.pattern.replace("(?:으)?로(?![가-힣])", "(?:(?:으)?로" + _SWITCH + "|(?:을|를)?\\s*(?:써서|쓰고|써\\s*줘))"), t):
                got = self.take({"kind": kind, "do": "auto" if do == "auto" else "base"})
            else:
                return no("본부장님 말씀에 그런 말씀이 없다.")
            return self._moved(got, t)
        self.blind = ""
        said = self._wanted(t, KINDS, True)
        if self.blind:
            return no(self.blind + ".")
        named = self._names(want, kinds or KINDS) + self._names(want, tuple(k for k in KINDS if k not in kinds) if kinds else ())
        for _k, e, fam, _a, _b in named:
            hit = next((x for x in said if e and x[1] and x[1]["key"] == e["key"]), None) or next((x for x in said if x[2] == fam and fam != lora_info.UNKNOWN and not (x[1] and e and self._by_file([x[1]], t))), None) or next((x for x in said if fam.startswith("Flux") and x[2].startswith("Flux") and not re.search(r"\d|원|투", t[x[3]:x[4]])), None)      # 그냥 「플럭스」 라고 하신 것
            odd = self.unknown(t) if e and not hit else ""
            if odd and any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.6 for x in mf.sound(odd) for y in mf.sound(" ".join(_words(e["label"])[:2])) | mf.sound(" ".join(_words(e["label"])[:1])) if len(y) >= 3):      # 말씀하신 이름과 소리가 비슷할 때만 차선우의 짐작을 받는다
                hit = (_k, e, fam)
            if hit:
                return self._moved(self.take({"kind": hit[0], "do": "pick", "row": hit[1], "family": hit[2]}), t)
        have = [e["label"] for k in kinds or ("image",) for e in self.rows(k)[0] if e["ready"]][:20]
        return no("본부장님 말씀에서 그 모델 이름을 찾지 못했다. 모델을 바꾸라는 말씀이 맞으면 어느 것인지 한 줄로 여쭌다." + (" 폴더에 있는 것: " + ", ".join(have) if have else ""))

    def _moved(self, got, text) -> dict:
        if got["ok"]:      # 바꾼 뒤에는 「아직 바뀌지 않았다」 고 알리지 않는다
            self.offers[getattr(getattr(self.app, "saying", None), "now", None) or text] = False
        return got

    def on_draw(self, kind, text, direct=False) -> str:
        """만들기 바로 전에 한 말씀에 한 번: 말로 고르신 모델을 기억해 둔다. 돌려줌: 못 바꿨을 때만 알릴 한 줄."""
        key = (kind, getattr(self.app.saying, "now", None) or text)
        if self.done.get(kind) == key:
            return ""
        self.done[kind] = key
        got = self.drawing(kind, text, direct)
        r = self.take(got) if got else {"ok": True}
        return "" if r["ok"] else r["text"]
