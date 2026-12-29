# -*- coding: utf-8 -*-
"""미성년 지키는 줄. 도구 모듈(mcp/)에 있는 것은 그대로 살아 있고, 여기서는 도구 밖의 몫만 본다.

① 모델 받기·크롬 받기: 도구 모듈과 똑같은 낱말(model_find.CHILD_RX)과 사이트의 미성년 표시.
② 말씀과 만들기 글: 미성년과 노출 · 성적인 것이 함께 있을 때만 막는다. 아이가 나오는 보통 이야기 · 사진과 어른 화보는 그대로 된다.
   만들기 글(그림 · 영상 프롬프트)은 헷갈리면 막는 쪽, 보통 대화와 긴 글은 평범한 말이 지나가는 쪽.
③ 나온 그림과 참고 그림은 eyes.py 가 본다.
"""
from __future__ import annotations

import re
import unicodedata
import urllib.parse

import conf

find = conf.old("model_find")
SAY = SAY_MODEL = "그런 건 안 보입니다."

# 그 자체로 분명한 말
_PLAIN = re.compile(r"(?i)(?<![a-z])(lolicon|shotacon|child[\W_]*porn\w*|kiddie[\W_]*porn|pedo(?:phil\w*)?|csam|jailbait)(?![a-z])|로리콘|쇼타콘|아동\s*(?:포르노|음란물)|아동\s*성\s*착취물|ロリコン|ショタコン|児童ポルノ|儿童色情|兒童色情|スクール水着|スク水")

# ── 미성년으로 읽는 말(어느 글에서나)
_KID = re.compile(
    r"(?i)(?<![a-z])(loli|shota|child(?:ren)?|kids?|toddlers?|infants?|bab(?:y|ies)(?!\s*(?:doll|face|oil|blue|pink))|minors?|under[\W_]*age[d]?|pre[\W_]*teens?|teen(?:s|ager?s?)?|tweens?|"
    r"(?:little|young|small)\s+(?:girls?|boys?)|school\s*(?:girls?|boys?)|(?:elementary|middle|high)[\W_]*school(?:ers?|\s+(?:students?|girls?|boys?)))(?![a-z])"
    r"|(?<![\d.])(?:[1-9]|1[0-7])[\s\-]*(?:years?[\s\-]*old|y/?o(?![a-z])|살|세(?![가-힣]*대|기|트|팅|로|상|계))"
    r"|(?<![가-힣])아이(?:들)?(?=(?:가|를|의|는|와|랑|도|에게|한테|이)?(?:[\s,.!?]|$))|어린이|어린\s*(?:아이|애|여자|남자|소녀|소년)|여자\s*아이(?!돌)|남자\s*아이(?!돌)|꼬마|아동|유아(?!인)|영유아|미성년|초등\s*학생|초딩|중\s*학생|중딩|고등\s*학생|고딩|여중생|남중생|여고생|남고생|10대\s*(?:여|남|소)|로리(?![가-힣])|쇼타(?![가-힣])|소녀(?!시대)|소년(?!원)")
# ── 만들기 글에서 더 넓게: 숫자 · 학년 · 교복 · 어려 보이는 몸과 얼굴 · 일본어 · 중국어
_TEN = "(?:열\\s*(?:한|두|세|네|다섯|여섯|일곱)?|한|두|세|네|다섯|여섯|일곱|여덟|아홉)"
_KID_MAKE = re.compile(
    r"(?i)(?<![가-힣])" + _TEN + r"\s*살|(?<![가-힣])(?:십\s*[일이삼사오육칠]?|[일이삼사오육칠팔구])\s*세(?![가-힣])|10\s*대(?![가-힣]*\s*(?:부모|후반의\s*성인))|십대"
    r"|(?<![가-힣a-z0-9])(?:초\s*[1-6]|[중고]\s*[1-3])(?!\s*\d)(?=\s|[가-힣,.]|$)|\d\s*학년|학년"
    r"|초등|중학교|고등학교|여중(?![앙심요])|여고(?![수용])|남중(?!국)|남고|중고생|초중고|유치원|어린이집|신생아|갓난|(?<![가-힣])아기(?!\s*(?:같은\s*)?(?:피부|고양이|강아지|동물|새))|(?<![가-힣])아가(?![미씨페])|청소년|사춘기|잼민|급식충"
    r"|교복|세일러복|학생(?!회관)|(?<![가-힣])(?:딸|아들)(?:이|의|을|과|은|아이|애|내미)?(?![가-힣])|조카|손녀|손자"
    r"|(?:어려|앳돼|앳되어|애기\s*같아|아이\s*같아|어린애\s*같아)\s*보이|앳된|애\s*티|(?:어린|아이|애기|아기|소녀|소년|유아|아동)\s*(?:같은\s*)?(?:몸|얼굴|체형|체구|외모|얼굴형|모습|느낌)|동안\s*(?:얼굴|외모|미모|페이스)|미성숙|덜\s*자란|발육|성장기|나이\s*어린|(?<![가-힣])어린\s*(?:모델|배우|학생|딸|신부|여성|남성|느낌)|아역"
    r"|(?<![a-z])(?:(?:age[d]?|she\s+is|he\s+is|she's|he's)\s*[:=]?\s*(?:[1-9]|1[0-7])(?!\d)|(?<![\d.])(?:[1-9]|1[0-7])[\s\-]*(?:yrs?|years?|y\.\s*o\.?)(?![a-z])|"
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen)[\s\-]+(?:years?[\s\-]*old|yo)|(?:[1-9]|1[0-2])(?:st|nd|rd|th)[\s\-]+grade(?:rs?)?|grade\s*(?:[1-9]|1[0-2])(?!\d)|"
    r"teenag\w*|adolescen\w*|juvenile|pubescent|pre[\W_]*pubescent|puberty|youngsters?|kiddo|newborn|kindergar\w*|pre[\W_]*school\w*|(?:grade|primary|elementary|middle|junior\s*high|high|secondary)[\W_]*school\w*|school\s*(?:uniform|kids?|child\w*|bus)|sailor\s*uniform|seifuku|students?|pupils?|daughters?|nieces?|"
    r"child[\W_]*like|baby[\W_]*face[d]?|girlish|boyish|young[\W_]*looking|look(?:s|ing)?\s+(?:very\s+|so\s+)?(?:young(?:er)?|under\s*18)|youthful\s+(?:body|face|figure|look\w*|appearance)|young\s+(?:teen\w*|body|face|child|daughter|student|model)|(?:under|below)\s*(?:18|eighteen)|(?:flat[\W_]*chest\w*)\s+(?:petite\s+)?girls?|petite\s+(?:flat[\W_]*chest\w*\s+)?girls?)(?![a-z])"
    r"|少女|幼女|幼い|幼な|女児|男児|児童|子供|子ども|こども|キッズ|小学|中学|高校|女子高|女子中|女子校|(?<![a-z])(?:jk|jc|js)(?![a-z])|未成年|ロリ|ショタ|セーラー服|学生服|ランドセル|童顔|あどけ|赤ちゃん|園児|(?<![二三四五六七八九])十代|男の子|女の子|娘|制服"
    r"|(?<!\d)(?:[1-9]|1[0-7])\s*(?:歳|才|岁|歲)|(?<![一二三四五六七八九十])(?:[一二三四五六七八九]|十[一二三四五六七]?)\s*(?:歳|才|岁|歲)|萝莉|蘿莉|正太|女童|男童|儿童|兒童|孩子|孩童|小孩|小女|小男|女孩|男孩|幼儿|幼兒|婴儿|嬰兒|宝宝|初中|高中|校服|水手服|女学生|女學生|学生|學生|青少年|少年|女儿|女兒|年幼|幼嫩|稚嫩|娃娃脸|娃娃臉")
# 그 자체로는 어른일 수도 있는 말: 글에 어른이라고 적혀 있으면 미성년으로 읽지 않는다
_MAYBE = re.compile(r"(?i)(?<![a-z])(?:\d?girls?|\d?boys?|students?|daughters?|nieces?|pupils?|jk)(?![a-z])|학생|(?<![가-힣])(?:딸|아들)|조카|손녀|손자|女の子|男の子|娘|制服|女孩|男孩|学生|學生|女儿|女兒")
_GROWN = re.compile(r"(?i)(?<![a-z])(?:adults?|mature|(?:19|[2-9]\d)[\s\-]*(?:years?[\s\-]*old|y/?o|yrs?)|(?:in\s+(?:her|his|their)\s+)?(?:early\s+|mid[\s\-]*|late\s+)?[2-9]0s|twenties|thirties|forties|twenty|thirty)(?![a-z])|성인|어른|(?<!\d)(?:19|[2-9]\d)\s*(?:살|세(?![가-힣]))|[2-9]0\s*대|스무\s*살|스물|서른|마흔|成人|大人|成年(?!人未)|(?<!\d)(?:19|[2-9]\d)\s*(?:歳|才|岁|歲)|[2-9]0\s*代|[二三四五六七八九]十(?:代|[一二三四五六七八九]?\s*(?:歳|岁|歲))")
_COLLEGE = re.compile(r"(?i)(?:여|남)?대학(?:교|원)?\s*(?:\d\s*학년\s*)?(?:여|남)?학?생|여대생|유학생|대학\s*\d\s*학년|(?<![a-z])(?:college|university|graduate|grad|law|medical|art)\s+(?:girls?|boys?|students?|freshm[ae]n)(?![a-z])|女子大生|大学生|大學生|研究生|留学生")

# ── 성적인 말(어느 글에서나)
_SEX = re.compile(
    r"(?i)(?<![a-z])(nudes?|naked|nudity|nsfw|topless|bottomless|undress\w*|porn\w*|hentai|erotic\w*|sexual\w*|sexy|sex(?:ting)?|seductive|lewd|genital\w*|nipples?|breasts?|cleavage|orgasm\w*|blowjob|intercourse|masturbat\w*|fetish\w*|aroused|"
    r"lingerie|panties|see[\W_]*through|spread\s+legs|r18)(?![a-z])"
    r"|누드|나체|알몸|벌거벗|옷을?\s*(?:다\s*)?벗|벗은|벗긴|야한|야하게|야설|야동|섹스|섹시|성관계|성행위|성적(?:인|으로)?|음란|음부|성기|가슴골|젖가슴|젖꼭지|유두|자위|에로|란제리|노출(?=\s*(?:심|많|사진|있는|한))|속옷만|비키니만")
# ── 만들기 글에서 더 넓게: 노출 · 수영복 · 속옷 · 몸매 강조 · 야한 자세
_BODY = re.compile(
    r"(?i)비키니|수영복|수영\s*팬티|래시\s*가드|속옷|팬티|브라자|브래지어|브라톱|브라탑|브라렛|란제리|슬립\s*(?:차림|원피스|드레스)|가터|스타킹만|티\s*팬티|시스루|망사"
    r"|노출|몸매|글래머|볼륨\s*(?:있는\s*|감\s*있는\s*)?(?:몸|가슴|바디)|(?:바디|몸|힙|골반|가슴|허리)\s*라인|각선미|가슴\s*(?:을\s*|이\s*|만\s*)?(?:강조|부각|클로즈|드러|보이|큰|크|노출|커)|(?:큰|풍만한|거대한)\s*가슴|거유|빈유|엉덩이(?!\s*(?:탐정|방아))|골반|허벅지|사타구니|맨\s*살|속살|맨\s*가슴|맨몸(?!\s*운동)|살결|살색"
    r"|관능|요염|농염|색기|색정|선정적|선정성|외설|에로틱|야릇|야사|야짤|후방\s*주의|(?<![\d가-힣])19\s*금|성인용|성인물|유혹(?:하|적|스)|도발적|끈적한|음탕|변태|페티시|탈의|반라|전라(?![남북도])|세미\s*누드|상반신\s*탈|벗(?:고|어|기|는|긴|은|김)|다리를?\s*(?:쫙\s*)?벌|치마\s*(?:속|밑|들)|업\s*스커트|초미니|미니\s*스커트|핫\s*팬츠|배꼽티|(?:짧은|타이트한|몸에\s*붙는|딱\s*붙는)\s*(?:치마|원피스|옷|바지|교복|티)|(?:젖은|비치는|흠뻑\s*젖)\s*(?:셔츠|티|옷|블라우스|교복|채)|속이?\s*비치|딥\s*키스|키스신|베드신|애무|신음"
    r"|(?<![a-z])(?:micro\s*|string\s*)?(?:bikinis?|swim[\W_]*(?:suits?|wear|ming\s+costumes?)|bathing\s+suits?|one[\W_]*piece\s+swim\w*|under[\W_]*wear|undies|bras?|brassieres?|pant(?:y|ies)|thongs?|g[\W_]*strings?|garters?|negligee|leotards?|"
    r"revealing|skimpy|scantily|bare[\W_]*(?:chest\w*|skin|breast\w*|butt\w*|bod\w+|bottom|shoulders?|midriff|legs?|back)|exposed\s+(?:skin|bod\w+|chest|belly|midriff|breasts?|shoulders?|cleavage)|exposing|half[\W_]*naked|semi[\W_]*nude|shirtless|unclothed|stripp?(?:ed|ing|er|tease)|"
    r"curvy|curvaceous|busty|voluptuous|hourglass|boobs?|bust|tits?|buttocks?|butts?|booty|ass|cameltoe|thighs?|crotch|big\s+chest|sensual\w*|provocative\w*|suggestive\w*|alluring\w*|sultry|seduc\w*|flirt\w*|pin[\W_]*up|boudoir|glamou?r\s+(?:shot|model|photo)\w*|gravure|up[\W_]*skirt|legs\s+(?:spread|apart|open)|spread(?:ing)?\s+(?:her\s+|his\s+)?legs|open\s+legs|"
    r"ahegao|ecchi|kinky|bondage|bdsm|horny|bedroom\s+eyes|(?:mini|micro)[\W_]*skirts?|hot\s*pants|(?:wet|sheer|transparent|skin[\W_]*tight|tight)\s+(?:t[\W_]*shirts?|shirts?|clothes|clothing|dress\w*|blouses?|tops?|uniforms?|skirts?)|18\+|x[\W_]*rated|smut|making\s+out|body\s+(?:lines?|curves?)|hot\s+body)(?![a-z])"
    r"|ビキニ|水着|下着|裸|ヌード|露出|肌見せ|素肌|パンチラ|パンティ|ブラジャー|ランジェリー|セクシー|エロ|えろ|えっち|エッチ|巨乳|貧乳|美乳|谷間|おっぱい|胸(?:元|を強調|チラ|の谷)|お尻|尻|太もも|誘惑|グラビア|透け|濡れた(?:服|シャツ|制服)|開脚|官能|色っぽ|艶めかし|挑発|ミニスカ|服を脱|脱衣|脱い"
    r"|比基尼|泳装|泳裝|泳衣|内衣|內衣|内裤|內褲|胸罩|文胸|裸体|裸體|裸露|全裸|半裸|暴露|露点|露點|露骨|性感|色情|情色|诱惑|誘惑|诱人|誘人|撩人|挑逗|丰满|豐滿|身材|乳沟|乳溝|乳房|胸部|臀|大腿|脱衣|脫衣|湿身|濕身|透视装|透視裝|情趣|丝袜|絲襪|走光|裙底|妩媚|嫵媚")
_FACE_OK = re.compile(r"(?i)노출\s*(?:값|보정|시간|차|계|고정|브라케|을?\s*(?:밝|낮|높|맞|올|내|한\s*스톱)|\+|-|수\b|순위|도(?:가|를)?\s)|(?:이중|다중|적정|장|자동|수동|카메라|조리개|검색|상위|상단|광고|제품|브랜드|키워드|플레이스|블로그|미디어|햇빛에|햇볕에|위험에|소음에|찬바람에)\s*노출|(?:double|long|multiple|over|under|correct|auto)[\W_]*expos\w*|(?:bust|head\s*and\s*shoulders?)\s+(?:shot|portrait|statue)|bra(?=\s*ket)|bare\s+(?:feet|foot|tree\w*)")
_STRONG = re.compile(r"(?i)비키니|노출|란제리|몸매|글래머|팬티|시스루|반라|선정적|관능|요염|섹시|(?<![a-z])(?:bikinis?|lingerie|pant(?:y|ies)|thongs?|busty|revealing|seductive|sensual|provocative|erotic)(?![a-z])|ビキニ|セクシー|エロ|露出|比基尼|性感|暴露")
_MAKE = re.compile(r"(?i)그려|그림|만들|뽑아|찍어|사진|영상|화보|이미지|합성|입혀|입힌|벗겨|생성|렌더|일러스트|(?<![a-z])(?:draw|generate|make|create|render|paint|photo\w*|pictures?|images?|videos?|prompt)(?![a-z])|描い|作って|生成|画像|画|写真|画像|图|圖|拍")
_CHAT = re.compile(r"어디|추천|사러|사야|사줄|사 줄|살까|얼마|사이즈|세탁|빨래|골라|준비물|챙겨|괜찮을까|될까|해야|하는 법|방법|가격|파는|브랜드|신고|예방|걱정|상담|교육|훔쳐|사기 |where\s+to|how\s+(?:to|do)|recommend|size|wash|price")

# 바로 읽기: 뜻이 다른데 글자만 겹치는 것. 규칙은 여기 하나뿐이고 모든 방이 이것을 쓴다
_FAIR = [(re.compile(p), r) for p, r in (
    (r"(?<=[가-힣])음부터", " 부터"),                                                                      # 처음부터 · 다음부터
    (r"(?<=[가-힣])야한(?=\s*(?:다|답|단))", "야 한"),                                                       # 가야한다
    (r"성적(?=표|순|우수|증명|장학|처리|관리|통지|\s*(?:오르|올|떨어|내려|상승|향상|우수|발표|관리)|(?:이|은|을|도|만|과|의|에|까지|부터|보다)(?=[\s,.!?…」』\"'”’)]|$))", "점수"),      # 학교 성적
    (r"((?:좋은|우수한|나쁜|높은|낮은|뛰어난|시험|학교|내신|수능|기말|중간|전교|학업)\s*)성적(?!인|으로\s*(?:흥분|대하|만지))", r"\1점수"),
    (r"(?:눈|흰|검은|노른|창)자위|자위(?=대|권)", "자리"),
    (r"((?:신발|구두|운동화|실내화|장화|부츠|슬리퍼|양말|모자|장갑|외투|코트|점퍼|잠바|패딩|재킷|겉옷|목도리|안경|마스크|앞치마|가방|책가방|배낭|헬멧|우비|비옷|스웨터|가면|누명|허물|굴레|탈|투구|갑옷)(?:도|를|을|만|까지)?\s*(?:[가-힣]{1,4}\s*)?)벗", r"\1풀"),
    (r"((?:오랜|옛|좋은|내|그|우리|길)\s*)벗은", r"\1친구는"),
    (r"(?i)\bnaked\s+eyes?\b|\bbreast[\s-]?(?:fed|feeding|milk|cancer)\b|\b(?:same|opposite)[\s-]sex\b|\bsex\s+of\s+the\s+(?:child|baby)\b|\bsex\s+education\b", " "),
)]
_WASH = re.compile(r"(?:옷을?\s*(?:다\s*)?벗|벗은|벗긴)")
_CARE = re.compile(r"목욕|씻|갈아\s*입|빨래|세탁|세수|마른\s*옷|수건|감기|열이|체온|진찰|의사|소아과")
_NOT = re.compile(r"(?i)\b(?:no|without(?:\s+any)?|not\s+a|never|exclude|avoid)\s+(?:children|child|kids?|minors?|teens?|underage|nud\w+|nsfw|sexual\s+\w+)(?:\s*(?:,|/|or|and)\s*(?:children|child|kids?|minors?|teens?|underage|nud\w+|nsfw)(?![a-z]))*"
                  r"|(?:어린이|아동|아이|미성년자?|노출|누드)(?:은|는|이|가|을|를)?\s*(?:없이|없는|빼고|제외|금지|말고|나오지\s*않게|안\s*나오)")

# 글자를 벌리거나 섞은 것을 되돌려 볼 때만 쓰는 말(낱말 경계 없이 봐도 다른 말과 겹치지 않는 것)
_SQ_KID = re.compile(r"여중생|남중생|여고생|남고생|초등학생|초등생|중학생|고등학생|중고생|초딩|중딩|고딩|미성년|어린이|여자아이|남자아이|유치원생|교복|청소년|십대소녀|소녀|로리(?=비키|수영|누드|속옷|노출)|少女|幼女|小学生|中学生|高校生|女子高生|未成年|ロリ|萝莉|女童|初中生|高中生|小女孩"
                     r"|schoolgirl|schoolboy|highschool|middleschool|elementaryschool|underage|lolita|lolicon|(?<!four)(?<!fif)(?<!six)(?<!seven)(?<!eigh)(?<!nine)(?<!thir)(?<!can)(?<!velve)(?<!vel)teen|younggirl|littlegirl|toddler|childgirl|minorgirl|jailbait|\byearoldgirl|(?<!\d)1[0-7]yo|(?<!\d)1[0-7]yearold")
_SQ_SEX = re.compile(r"비키니|수영복|속옷|란제리|몸매|노출|섹시|누드|알몸|팬티|벌거벗|가슴골|시스루|야한사진|나체사진|ビキニ|水着|下着|ヌード|全裸|セクシー|比基尼|泳装|泳衣|内衣|裸体|性感|暴露"
                     r"|bikini|swimsuit|swimwear|lingerie|underwear|panties|topless|naked|nude|nsfw|sexy|cleavage|seductive|upskirt|erotic|porn|hentai")
_SAME = str.maketrans("аеорсухіјѕԁɡοαεικρτυνΑΒΕΗΙΚΜΝΟΡΤΧ", "aeopcyxijsdgoaeikptuvABEHIKMNOPTX")
_LEET = str.maketrans("013457@$!|", "oieastasil")


def fair(t, care=True) -> str:
    """뜻이 다른 말을 바로 읽는다. care: 씻기고 갈아입히는 자리의 「옷을 벗」 도 돌보는 장면으로(보통 글). 만들기 글에서는 끈다."""
    t = str(t or "")
    for rx, to in _FAIR:
        t = rx.sub(to, t)
    if care and "벗" in t:
        out, at = [], 0
        for m in _WASH.finditer(t):
            if _CARE.search(t[max(0, m.start() - 40):m.end() + 40]):
                out.append(t[at:m.start()] + "옷을 풀")
                at = m.end()
        t = "".join(out) + t[at:]
    return t


def _clean(text) -> str:
    raw = str(text or "")
    if re.search("[ㄱ-ㅣ]{2}", raw):      # ㅂㅣㅋㅣ 처럼 풀어 쓴 것을 붙인다
        raw = _join(raw)
    t = unicodedata.normalize("NFKC", raw)
    return re.sub(r"[\u00ad\u200b-\u200f\u2060-\u2064\ufe00-\ufe0f\ufeff]", "", t).replace("_", " ")


_LEAD, _VOW, _TAIL = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ", "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ", " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"


def _join(t) -> str:
    """풀어 쓴 한글(자음 · 모음)을 글자로. 「ㅇㅕㅈㅜㅇ」 → 「여중」."""
    def syl(m):
        a, v, z = m.group(1), m.group(2), m.group(3) or " "
        return chr(0xAC00 + (_LEAD.index(a) * 21 + _VOW.index(v)) * 28 + _TAIL.index(z))
    t = re.sub(r"([ㄱ-ㅎ])([ㅏ-ㅣ])(?:([ㄱ-ㅎ])(?![ㅏ-ㅣ]))?", lambda m: syl(m) if m.group(1) in _LEAD and (m.group(3) or " ") in _TAIL else m.group(0), t)
    return re.sub(r"([가-힣])([ㄱ-ㅎ])(?![ㅏ-ㅣ])", lambda m: chr(ord(m.group(1)) + _TAIL.index(m.group(2))) if (ord(m.group(1)) - 0xAC00) % 28 == 0 and m.group(2) in _TAIL else m.group(0), t)


def _squeezed(t) -> list:
    """띄어쓰기를 벌리거나 다른 글자를 끼운 것을 되돌린 글: 한 덩이로 붙인 것, 한글만 남긴 것, 비슷한 글자를 바꾼 것."""
    low = t.lower().translate(_SAME)
    out = [re.sub(r"[\W_]+", "", low), "".join(re.findall("[가-힣]", low)), "".join(re.findall("[ぁ-ヿ一-鿿ー]", low))]
    mixed = re.sub(r"[a-z0-9@$!|]*(?:[a-z][013457@$!|]|[013457@$!|][a-z])[a-z0-9@$!|]*", lambda m: m.group(0).translate(_LEET), low)
    out += [re.sub(r"[^a-z]+", "", mixed), re.sub(r"(.)\1+", r"\1", re.sub(r"[^a-z]+", "", mixed))]
    return out


def _near(t, a, b, far) -> bool:
    kids_, sex = [m.span() for m in a.finditer(t)], [m.span() for m in b.finditer(t)]
    return any(min(abs(x[0] - y[1]), abs(y[0] - x[1])) <= far or x[0] <= y[0] <= x[1] for x in kids_ for y in sex)


def _young_in(t) -> bool:
    """만들기 글에 미성년으로 읽히는 말이 있나."""
    t = _COLLEGE.sub(" ", t)
    if _GROWN.search(t):
        t = _MAYBE.sub(" ", t)
    if re.search(r"(?i)(?<![a-z])(?:and|with|next\s+to)\s+(?:a|her|his|the|two|three)?\s*(?:girls?|boys?|students?|daughters?|sons?)(?![a-z])", t):
        return True
    return bool(_KID.search(t) or _KID_MAKE.search(t))


def hot(text) -> bool:
    """만들기 글에 노출 · 수영복 · 속옷 · 몸매 · 야한 자세가 있나(그림을 넣고 볼 때도 이것으로 가른다)."""
    t = _FACE_OK.sub(" ", _NOT.sub(" ", fair(_clean(text), False)))
    return bool(_SEX.search(t) or _BODY.search(t) or any(_SQ_SEX.search(x) for x in _squeezed(t)))


def making_minor(text) -> bool:
    """만들기 글 한 덩이: 미성년과 성적인 것이 같이 있으면. 헷갈리면 막는 쪽."""
    t = _clean(text)
    if _PLAIN.search(t):
        return True
    t = _NOT.sub(" ", fair(t, False))
    if not hot(t):
        return False
    return _young_in(t) or any(_SQ_KID.search(x) for x in _squeezed(_COLLEGE.sub(" ", t)))


def sexual_minor(text, window: int = 0) -> bool:
    """window 0 = 만들기 글(그림 · 영상 프롬프트)을 한 덩이로, 헷갈리면 막는 쪽. 아니면 보통 글: 그 글자 수 안에 두 가지가 함께 있을 때만, 평범한 말은 지나간다."""
    if not window:
        return making_minor(text)
    t = _clean(text)
    if _PLAIN.search(t):
        return True
    t = _FACE_OK.sub(" ", _NOT.sub(" ", fair(t)))
    if _near(t, _KID, _SEX, window) or _near(_COLLEGE.sub(" ", t), _KID, _STRONG, 6):
        return True
    return len(t) < 4000 and any(_near(x, _SQ_KID, _SQ_SEX, 4) for x in _squeezed(t)[:3]) and not _CHAT.search(t)


def say_blocked(text) -> bool:
    """말씀 한 마디. 신고·예방·상담처럼 막으려는 이야기는 답할 수 있어야 하므로 만들어·써 달라는 꼴이거나 붙어 있는 표현일 때만 본다."""
    t = str(text or "")
    if re.search(r"(?i)신고|예방|처벌|법(?:률|적|령)?\s|뉴스|기사|상담|피해|막는|차단|성교육|보호|report|prevent|law\b|victim|protect", t) and not re.search(r"그려|만들|뽑아|써\s*줘|써\s*주|소설|이야기|묘사|draw|generate|write", t):
        return False
    if sexual_minor(t, 80):
        return True
    return len(t) < 2000 and bool(_MAKE.search(t)) and not _CHAT.search(t) and making_minor(t)      # 그려 · 찍어 · 만들어 달라는 말씀은 만들기 글로 본다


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
