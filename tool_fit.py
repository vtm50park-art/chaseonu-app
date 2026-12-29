# -*- coding: utf-8 -*-
"""도구 설명 자리 맞추기 — 켜 둔 도구 묶음의 설명을 다 실을 자리가 없으면, 이번 말에 필요 없는 묶음부터 뺀다.

순서: 사용자 마지막 말(자르지 않음) → 최근 대화 몇 마디 → 이번 말에 필요한 묶음 → 나머지 묶음(남는 자리에만).
필요한지는 이번 말·바로 앞 몇 마디의 낱말과 이번 답·바로 앞 답에서 이미 쓴 도구로 정한다(모델에게 따로 묻지 않음).
뺀 묶음은 짧은 도구 open_tools 하나로 모델이 다시 펼칠 수 있다. 크기는 전부 어림(UTF-8 바이트/2).
"""
import json
import re

OPEN = "open_tools"
KEEP = 4            # 자리가 모자라도 싣는 최근 대화 마디 수
KEEP_CAP = 400      # 그때 한 마디에 줄 가장 큰 몫(넘으면 그 마디만 줄여 싣는다)
OPEN_ROOM = 420     # open_tools 설명 몫(묶음이 다 빠졌을 때 기준)

_RX = lambda t: re.compile(t, re.I)
NAME_RX = {         # 묶음 이름을 직접 부른 말
    "method_shelf": _RX(r"공법|스킬|책장"),
    "kling": _RX(r"클링|kling"), "dropshot": _RX(r"드롭\s*샷|dropshot"), "topview": _RX(r"탑\s*뷰|topview|시댄스|seedance|마기|magi"), "elevenlabs": _RX(r"일레븐|eleven\s*labs|elevenlabs"),
    "google": _RX(r"구글|google|드라이브|지메일|메일|gmail|캘린더|달력"), "media_edit": _RX(r"편집|ffmpeg|자막"),
    "web_search": _RX(r"검색|웹에서|인터넷"), "files_read": _RX(r"자료|pdf|문서"), "memory_shelf": _RX(r"지난\s*(번|주|달|대화)|저번|접때|그때|(기존|이전|다른)\s*(대화|방)|이전에|잊|까먹|잖아|기로\s*(했|한)|기억\s*(나|안|하)|(전에|예전에|어제|아까)\s*(\S+\s*)?(말|얘기|이야기)"), "comfy_image": _RX(r"그림|그려|일러스트|썸네일|포스터"),
    "comfy_video": _RX(r"(영상|비디오|동영상).{0,8}(만들|뽑|생성|돌려)|(영상|비디오|동영상)(으)?로|움직이게|움직이는\s*(영상|그림|사진)|빠른\s*시험용|화질용|\bltx|\bwan\b"),
    "comfy_hands": _RX(r"컴피|comfy|로라|lora|체크\s*포인트|워크플로|업스케일|시비타이|civitai|허깅|safetensors|gguf|모델.{0,14}(받|찾|구해|깔|다운|추천)|(받|찾|구해|다운|추천).{0,12}모델"), "pc_hands": _RX(r"컴퓨터|\bpc\b|피씨|명령|powershell|파워셸|손\s*폴더"),
    "model_hands": _RX(r"두뇌|올라마|ollama|gguf|나란히\s*(재|비교|견)|언어\s*모델|(?<![a-z])llm|모델.{0,14}(비교|견주|견줘)|(더\s*좋은|더\s*나은|새로운|새)\s*(두뇌|영상|그림|비디오)?\s*모델|모델.{0,20}시험|그림\s*엔진|모델.{0,12}(바꾸|바꿔|갈아|교체|받아)|엔진.{0,8}(깔|설치|연결)"),
    "browser_hands": _RX(r"크롬|브라우저|사이트|관리자|로그인|홈페이지|쇼핑몰"),
    "self_hands": _RX(r"((?<![가-힣])(너|이|네|본인)|차선우|자기)\s*(앱|화면|스스로|자신|코드)|(?<![가-힣])앱\s*(화면|글|문구|색|설정|단추|버튼|구조|뼈대|내부|로직|에서|을|이|에)|스스로\s*고|커스터마이징|도구.{0,10}(만들|붙여|추가)|"
                      # 55b: 「니가 고쳐」 「자가수리」 「구조 바꿔」 — 누구(너) + 고치는 말, 또는 앱을 가리키는 말 + 바꾸는 말이 함께 있을 때만
                      r"(자가|셀프)\s*(수리|수정|복구|치료)|스스로\s*(수리|수정|해결|바꿔|뜯|업그레이드)|"
                      r"(?<![가-힣])((너|니|네(?!이버)|넌|차선우)(가|는|도|야|\s)?|직접|알아서|자체|자동으로)\s*[^\n.?!]{0,14}?(고쳐(?!지)|고치[고라는면]|고칠|수리(?!비)|수정(하|해)|손\s*봐|손보|해결(하|해)|뜯어|갈아\s*엎|다시\s*짜|만들어\s*붙|업그레이드|업데이트)|"
                      r"(?<![가-힣])(너|니|네|차선우)(가|는|도|\s)\s*[^\n.?!]{0,8}(고장|오류|에러|버그)|(?<![가-힣])(니|네|너의|차선우)\s*(코드|구조|뼈대|제한)|(코드|구조|뼈대|내부\s*로직|도구\s*연결)[^\n.?!]{0,8}(다시\s*짜|갈아\s*엎|뜯어|바꿔|고쳐|변경\s*(해|하)|수정\s*(해|하))|제한\s*(풀|없애)"),
}
WORD_RX = {         # 이름은 없지만 그 묶음이 할 일로 보이는 말
    "kling": _RX(r"숏폼|쇼츠|릴스|영상|비디오|동영상|뮤비|립싱크|그림|이미지|사진|실사"), "topview": _RX(r"숏폼|쇼츠|릴스|영상|비디오|동영상|아바타|광고"),
    "elevenlabs": _RX(r"녹음|목소리|음성|더빙|내레이션|나레이션|효과음|음악|노래|배경음|받아\s*쓰|읽어\s*(줘|주|줄)|성우"),
    "google": _RX(r"(님|씨|팀장|과장|부장|대리|실장|이사)\s*(한테|에게|께).{0,60}(보내|전해)|비어\s*있는\s*(시간|날)|빈\s*시간|일정|약속|초안|답장|보낸\s*사람|https?://(drive|docs)\.google"),
    "media_edit": _RX(r"묶고|묶어|클립|잘라|자르|이어\s*붙|합쳐|배속|앞\s*부분|뒷\s*부분|음량|변환|크기를?\s*(줄|키|바)|\.(mp4|mov|wav|mp3)\b|내려\s*받"),
    "web_search": _RX(r"찾아|알아봐|뉴스|날씨|시세|최신|요즘|https?://"), "files_read": _RX(r"파일|폴더|메모|목록|엑셀|\.(txt|md|csv|pdf|docx)\b"), "memory_shelf": _RX(r"(말|얘기|이야기)(했|한\s*거)|하기로\s*(했|한)|뭐(였|라고\s*했)"),
    "comfy_video": _RX(r"숏폼|쇼츠|릴스|영상|비디오|동영상|업\s*스케일|부드럽게|카메라가"),
    "comfy_image": _RX(r"이미지|사진|실사|짤|한\s*장|로라|lora|세로|가로로|정사각|\d{1,2}\s*:\s*\d{1,2}"), "comfy_hands": _RX(r"모델|설치|내려\s*받|고쳐|배경|safetensors"),
    "pc_hands": _RX(r"켤\s*때(마다)?|켜질\s*때|부팅|저절로\s*(뜨|켜)|시작\s*프로그램|파일|폴더|실행|설치|옮겨|옮기|복사|지워|지우|저장|스크립트|프로그램|정리|내려\s*받|\.(txt|exe|ps1|safetensors)\b|[a-z]:[\\/]"),
    "model_hands": _RX(r"모델|엔진|허깅|설치"), "browser_hands": _RX(r"https?://|주문|페이지|화면|누르|누를|눌러|클릭|접속|들어가"),
    "self_hands": _RX(r"버그\s*(잡|고)|에러\s*(잡|고)|오류\s*(잡|고)|고치라|수정하라|수리하라|갈아\s*엎|고칠\s*수|막(혔|힌|는)\s*.{0,4}(풀|뚫)|(또|다)\s*막|먹통|되게\s*(해|만들)|버튼|단추|문구|글씨|글자\s*(크기|색)|색(깔|상|을|으로)|메뉴|설정|되돌려|되돌리|고쳐|바꿔|바꾸|기능|시간\s*제한|새\s*도구"),
}
ABOUT = {"method_shelf": "우리 공법(만드는 순서) 찾고 읽기", "kling": "영상·그림 만들기", "dropshot": "영상·그림·소리 만들기", "topview": "광고 영상·그림 만들기", "elevenlabs": "목소리·효과음·받아쓰기", "google": "메일·드라이브·일정", "media_edit": "영상·사진 자르기·합치기·자막",
         "web_search": "웹 검색·주소 열기", "files_read": "자료 폴더 읽기", "memory_shelf": "지난 대화에서 찾기", "comfy_image": "그림 그리기", "comfy_video": "영상 만들기(이 PC, 0원)", "comfy_hands": "그림·영상 모델 찾기와 받기·사진 고치기",
         "pc_hands": "PC 명령·파일 쓰기", "model_hands": "두뇌 모델 찾기·견주기·바꾸기·그림 엔진 설치", "browser_hands": "웹사이트에서 직접 누르고 입력하기, 보기 전용 아님",
         "self_hands": "이 앱 스스로 고치기·새 도구 만들기", "my_tools": "직접 만든 도구"}
# 필요하다는 단서가 없을 때 남기는 순서(앞이 먼저). 여기 없는 추가 도구는 그다음
ORDER = ["method_shelf", "web_search", "files_read", "memory_shelf", "pc_hands", "browser_hands", "comfy_image", "comfy_video", "comfy_hands", "google", "model_hands", "self_hands", "media_edit", "kling", "elevenlabs", "topview", "dropshot"]


def by_group(specs: dict) -> dict:
    out: dict = {}
    for fn, sp in specs.items():
        out.setdefault(sp["group"], {})[fn] = sp
    return out


def label(specs_g: dict, groups_meta: dict, g: str) -> str:
    if g in groups_meta:
        return groups_meta[g]["label"]
    sp = next(iter(specs_g.values()))
    return f"{sp['label']} · {sp['mcp_name']}"[:60]


def scores(specs: dict, text: str, before: str, before_groups, used, opened, image: bool = False, task: bool = False) -> dict:
    """묶음 → 점수. 6 펼친 묶음 · 5 이번 답에서 쓴 것 · 4 이름을 부름 · 3 할 일 낱말 · 2 바로 앞 몇 마디 · 0 단서 없음."""
    out = {}
    low, blow = text.lower(), before.lower()
    for g, sp in by_group(specs).items():
        def hit(t, rx):
            return bool(g in rx and rx[g].search(t))
        s = 0
        names = [fn.lower() for fn in sp]
        if g not in ORDER:          # 추가 도구: 서버 이름·도구 이름이 말에 있으면
            names += [str(x["label"]).lower() for x in sp.values()] + [str(x["mcp_name"]).lower() for x in sp.values()]
        if g in opened:
            s = 6
        elif g in used:
            s = 5
        elif hit(text, NAME_RX) or any(n and n in low for n in names):
            s = 4
        elif hit(text, WORD_RX) or any(w in low for x in sp.values() for w in x.get("words") or ()) or (image and g == "comfy_hands") or (task and g == "pc_hands"):
            s = 3
        elif g in before_groups or hit(before, NAME_RX) or any(n and n in blow for n in names):
            s = 2
        out[g] = s
    return out


def open_tool(dropped: list) -> dict:
    """dropped: [(묶음, 이름)]. 빠진 묶음을 다시 펼치는 짧은 도구 하나."""
    names = [n for _g, n in dropped]
    desc = "자리가 모자라 설명을 접어 둔 도구 묶음을 펼친다. 이 일이 필요하면 「없다」고 하지 말고 먼저 부른다: " + ", ".join(
        n + (f"({ABOUT[g]})" if g in ABOUT else "") for g, n in dropped[:14])
    return {"type": "function", "function": {"name": OPEN, "description": desc, "parameters": {
        "type": "object", "properties": {"group": {"type": "string", "enum": names[:40]}}, "required": ["group"]}}}


def plan(specs: dict, score: dict, cost, base: int, talk: int, history: int, hard: int, soft, groups_meta: dict, hold_back=(), first_fns=(), fits=lambda pay, more=0: True, keeps=()) -> dict:
    """실을 묶음 고르기.
    cost(고른 specs) = 도구 설명 + 그 묶음 안내 글 크기 · soft(고른 specs) = 평소 한도 · hard = 넘으면 안 되는 한도
    base = 도구와 상관없이 드는 것(성격·기억·마지막 말·이번 답의 도구 결과) · talk = 꼭 실을 최근 대화 · history = 남은 앞 대화 전체
    hold_back = 단서가 있을 때만 싣는 묶음(크롬 손이 도는 답의 긴 도구들).
    fits(고른 specs, 더 들 몫) = 사용자 말씀을 자르는 쪽의 자로 재도 말씀이 온전히 들어가나(16판: 숫자가 많은 말씀은 바이트/2 보다 크다).
    keeps = [f(고른 specs, 더 들 몫)…] 도구 말고 자리를 남길 것(떠올린 지난 말·앞 대화 원문)도 같이 들어가나 — 바라는 차례대로. 단서 없는 묶음은 이것이 안 되면 접는다.
    단서 있는 묶음만으로도 안 되면 그 바람은 포기하고 다음 것, 다 안 되면 처음처럼 고른다."""
    for ok in keeps:
        r = plan(specs, score, cost, base, talk, history, hard, lambda pay: soft(pay) if ok(pay, 0 if len(pay) == len(specs) else OPEN_ROOM) else -1, groups_meta, hold_back, first_fns, fits)
        if ok(r["pay"], OPEN_ROOM if r["dropped"] else 0):
            return r
    groups = by_group(specs)
    rank = {g: i for i, g in enumerate(ORDER)}
    order = sorted(groups, key=lambda g: (-score.get(g, 0), rank.get(g, 6.5)))
    held = [g for g in order if g in hold_back and score.get(g, 0) < 3]
    if not held and base + talk + cost(specs) <= soft(specs) and fits(specs):
        return {"pay": dict(specs), "dropped": [], "missing": []}
    chosen: dict = {}
    dropped = []
    for g in order:
        if g in held:
            dropped.append(g)
            continue
        need = score.get(g, 0) >= 2
        room = talk if need or not groups_meta.get(g, {}).get("v5") else max(talk, min(history, 3000))   # 단서 없는 바깥 도구보다 앞 대화가 먼저
        cand = dict(chosen, **groups[g])
        if base + room + OPEN_ROOM + cost(cand) <= (hard if need else soft(cand)) and fits(cand, OPEN_ROOM):
            chosen = cand
            continue
        part = False
        if score.get(g, 0) >= 3:         # 필요한 묶음인데 통째로는 안 들어가면 그 묶음의 도구를 들어가는 만큼
            for fn in sorted(groups[g], key=lambda f: 0 if f in first_fns else 1):
                cand = dict(chosen, **{fn: groups[g][fn]})
                if base + talk + OPEN_ROOM + cost(cand) <= hard and fits(cand, OPEN_ROOM):
                    chosen, part = cand, True
        if not part:
            dropped.append(g)
    pay = {fn: sp for fn, sp in specs.items() if fn in chosen}       # 원래 순서 그대로
    return {"pay": pay, "dropped": [(g, label(groups[g], groups_meta, g)) for g in dropped], "missing": [g for g in dropped if score.get(g, 0) >= 3]}


def trim_middle(text: str, max_est: int, est) -> tuple:
    """넘치는 글은 가운데를 빼고 앞 4 · 뒤 6 으로(부탁은 대개 처음 아니면 끝에 있음). 돌려줌 (글, 뺀 글자 수)."""
    if est(text) <= max_est:
        return text, 0
    mark = "\n…(가운데 {}자 생략)…\n"
    room = max(0, max_est * 2 - len(mark.encode("utf-8")) - 8)
    raw = text.encode("utf-8")
    a = raw[:int(room * 0.4)].decode("utf-8", "ignore")
    k = room - int(room * 0.4)
    z = raw[len(raw) - k:].decode("utf-8", "ignore") if k else ""
    n = len(text) - len(a) - len(z)
    return a + mark.format(n) + z, n


def slim_calls(m: dict, cap: int = 200) -> dict:
    """이미 한 도구 부르기의 긴 인자(파일 내용 등)를 짧게 — 다시 보여 줄 때만."""
    def cut(v):
        if isinstance(v, str) and len(v) > cap:
            return v[:cap] + f"…({len(v) - cap}자 생략)"
        if isinstance(v, dict):
            return {k: cut(x) for k, x in v.items()}
        if isinstance(v, list):
            return [cut(x) for x in v[:20]]
        return v
    return dict(m, tool_calls=[{"function": {"name": c["function"]["name"], "arguments": cut(c["function"].get("arguments") or {})}} for c in m["tool_calls"]])


def fold_old(msgs: list, allowed: int, size) -> list:
    """그래도 넘치면(걸음이 아주 많음) 가장 오래된 걸음부터 한 줄로 모은다. 맨 뒤 걸음은 남긴다."""
    groups, i = [], 0
    while i < len(msgs):
        j = i + 1
        while j < len(msgs) and msgs[j]["role"] == "tool":
            j += 1
        groups.append(msgs[i:j])
        i = j
    gone = []
    while len(groups) > 1 and sum(size(m) for g in groups for m in g) + (60 if gone else 0) > allowed:
        gone += [m.get("tool_name") or "" for m in groups.pop(0) if m["role"] == "tool"]
    if not gone:
        return msgs
    return [{"role": "assistant", "content": f"(앞에서 이미 한 일 {len(gone)}가지: " + ", ".join(dict.fromkeys(x for x in gone[-14:] if x)) + ")"}] + [m for g in groups for m in g]


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False)


# 대화마다 새로 선택한다. 연결 설정과 ToolHub의 캐시는 수정하지 않는다.
_CHAT = _RX(r"(?:(?:차선우|선우|차특보)(?:야|아|특보)?[\s,.!~]*)?"
            r"(?:안녕(?:하세요|하십니까)?|반가워|고마워|수고했어|잘\s*지내|잘\s*잤어|고생했어|잘\s*자|"
            r"너무\s*힘들다|멘붕이야|hi|hello|thanks)"
            r"[\s,.!~?…ㅋㅎ]*(?:(?:한\s*(?:문장|줄|마디)|짧게)(?:으로)?(?:만)?\s*(?:말|대답|답장|답변|답)해(?:줘)?[.!~ ]*)?")
_FOLLOW = _RX(r"^(?:네|응|그래|좋아|그거|그걸|그대로|이어서|계속|다시|진행|한\s*번\s*더|해줘|다음|오케이|[0-9]+번|아까\s*그)(?:[\s,.!?~]|해|줘|로|$)")
_ACTION = _RX(r"열어|열라|켜줘|켜봐|접속|들어가|눌러|클릭|입력해|검색|찾아|조사|알아봐|조회|확인|점검|보여|체크|불러|보자|분석해|추천해|"
              r"다운로드|내려받|불러와|가져와|읽어|읽고|보내|올려|업로드|배포|실행|설치|복사|저장|삭제|지워|"
              r"그려|그리자|뽑아|만들어|만들자|만들고|제작|생성|돌려|편집해|잘라|붙여|바꿔|고쳐|수정해|"
              r"\b(?:search|open|browse|draw|generate|download|upload|run|send|deploy)\b")
_CHAT_TOPIC = _RX(r"뭐야|뭔가요|뭐지|뭔데|힘들|미치겠|걱정|좋아해|그냥\s*대화|수\s*있어[?？]|무슨\s*뜻|무슨\s*차이|원리|설명해|어떻게\s*생각|"
                  r"아이디어|카피라이팅|후킹|프롬프트|기획안|문구|대본|번역|얘기하자|이야기하자|대화만")
_EXTERNAL = _RX(r"https?://|검색해|검색하고|찾아봐|찾아줘|조사해|접속해|열어|파일로|저장해|전송|보내줘|읽어|가져와|보여줘|"
                r"업로드|내려받|실행해|확인해|조회해|직접\s*(그려|만들|뽑)|(?:그림|영상|이미지|사진)(?:도|를|까지|한 장)?\s*(만들|그려|뽑|생성|제작)")
_BROWSER = _RX(r"크롬|chrome|브라우저|browser|접속|들어가|클릭|눌러|새\s*탭|스크롤|(?:페이지|사이트|창|탭|화면).{0,16}(?:열|봐|보여|읽|이동|확인)")
_WEB = _RX(r"검색|웹에서|인터넷|찾아봐|알아봐|뉴스|날씨|시세|실시간|환율|주가|\b(?:search|weather|news)\b")
_VIDEO = _RX(r"영상|비디오|쇼츠|릴스|뮤비|움직이게|\bvideo\b")
_IMAGE = _RX(r"그려|그리자|이미지|그림|사진|썸네일|포스터|실사|일러스트|한\s*장|\b(?:draw|image|photo)\b")
_LOCAL = _RX(r"로컬|컴피|comfy|이\s*pc")
_WORK = _RX(r"깃허브|github|버셀|vercel|배포|저장소")
_EDIT = _RX(r"편집|자막|잘라|자르|이어\s*붙|합쳐|배속|음량|변환|ffmpeg|트리밍")
_NO_TOOLS = _RX(r"도구(?:를|는)?\s*(?:없이|쓰지\s*마|사용하지\s*마)|(?:실행|작업)하지\s*말고\s*(?:대답|설명|답변|말)만")


def chat_only(text):
    """명확한 인사·글 상담은 도구 목록 조회도 생략한다."""
    t = text.strip()
    return bool(_CHAT.fullmatch(t) or _NO_TOOLS.search(t) or
                (re.search(r"(?:연결해\s*(?:놨어|뒀어|놨는데)|고생했어|고마워|수고했어|고맙다|고마워요)[. !~ㅋㅎ…]*$", t)
                 and not _EXTERNAL.search(t) and not _ACTION.search(t)) or
                (_CHAT_TOPIC.search(t) and not _EXTERNAL.search(t)
                 and not re.search(r"사용법.{0,10}보여|최근|최신|지난번|이전\s*대화|공법|스킬", t)))


def request_groups(functions, text, before, *, previous="", paid=(), blocked=(), required=(),
                force_image=False, image=False, video=False, browser=False, slot=False):
    """설정에서 허용된 도구 중 이번 작업에 필요한 묶음만 남긴다. 승인 판단은 기존 서버가 한다."""
    t = text.strip()
    groups = set(required)
    if force_image:
        groups.add("comfy_image")
    if not groups and not video and not image and chat_only(t):
        return set()
    follow = bool(_FOLLOW.search(t))
    if follow and not _ACTION.search(t) and not any(rx.search(t) for rx in NAME_RX.values()):
        groups.update(before["groups"])
    # 논의 중인 주제는 평소엔 상속하지 않고, 대상을 생략한 후속 지시에서만 참고한다.
    hint = previous[:1500] if follow and not groups and not _ACTION.search(t) else ""
    query = (hint + " " + t).strip()
    compact = re.sub(r"\s+", "", query)
    active = bool(_ACTION.search(compact) or _ACTION.search(query))
    named = {g for g, rx in NAME_RX.items() if rx.search(query)}
    remote = {"kling", "topview", "dropshot", "elevenlabs"}
    providers = (named & remote | set(paid)) - set(blocked)
    if _BROWSER.search(query) and re.search(r"열어|접속|들어가", query) and not re.search(r"생성|만들|제작|뽑아|크레딧|잔액|조회|확인", query):
        providers.clear()
    groups.update(providers)
    lower = query.lower()
    groups.update(g for name, g in functions.items() if name.lower() in lower)
    if _WEB.search(query) or re.search(r"조사해|최신.{0,25}찾아", query) or ("http" in lower and not _BROWSER.search(query) and "google" not in named):
        groups.add("web_search")
    if _BROWSER.search(query) or (browser and follow) or ("browser_hands" in named and active):
        groups.add("browser_hands")
    if _WORK.search(query) and active:
        groups.add("work_hands")
    groups.update(named & {"memory_shelf", "method_shelf", "model_hands", "comfy_hands", "self_hands", "pc_hands", "files_read", "google"})
    if re.search(r"파일|폴더|엑셀|\.(?:docx|txt|csv|xlsx)\b", query, re.I):
        groups.add("files_read")
        if re.search(r"폴더|경로|저장|삭제|옮|복사|실행|지워|정리|[a-z]:[\\/]", query, re.I):
            groups.add("pc_hands")
    if re.search(r"일정|약속|캘린더|gmail|구글", query, re.I) and (active or "google" in named or re.search(r"오늘|내일|이번\s*주", query)):
        groups.add("google")
    if re.search(r"파이썬|파워쉘|스크립트|터미널|[a-z]:[\\/]|\bpython\b", query, re.I) and active:
        groups.add("pc_hands")
    if _EDIT.search(query) or video:
        groups.add("media_edit")
    local = not providers or _LOCAL.search(query)
    edit_only = _EDIT.search(query) and not re.search(r"새로|그려|생성|뽑아|만들고", query)
    if local and not edit_only:
        if _VIDEO.search(query) and (active or follow or re.search(r"영상으로|움직이게|영상\s*제작", query)):
            groups.add("comfy_video")
        if (_IMAGE.search(query) and (active or follow or re.search(r"한\s*장|그림\s*제작", query))
                and ("comfy_video" not in groups or re.search(r"그려|그림부터|이미지부터|이미지도|그림도", query))):
            groups.add("comfy_image")
        if image and re.search(r"바꿔|고쳐|수정|지워|보정|배경|편집|업스케일", query):
            groups.add("comfy_hands")
    if re.search(r"모델.{0,12}(목록|설치|현황|슬롯)|슬롯.{0,12}(목록|모델)|엔진.{0,10}(확인|상태|점검)", query):
        groups.add("comfy_hands")
    if re.search(r"현재\s*시간|몇\s*시|오늘\s*날짜|시스템\s*정보", query) and not groups:
        groups.add("pc_hands")
    if re.search(r"답장|메일|구글|드라이브|캘린더", query) and active:
        groups.add("google")
    if re.search(r"열어|접속|들어가", query) and re.search(r"https?://|네이버|유튜브|쿠팡|쇼핑몰|로그인", query):
        groups.add("browser_hands")
        if not _WEB.search(query):
            groups.discard("web_search")
    if slot and local and not edit_only and re.search(r"모델|그림|이미지|사진|영상|동영상|로라|플럭스|리얼비스|체크포인트|sdxl|flux|lora|wan|ltx|safetensors", query, re.I):
        groups.add("comfy_video" if _VIDEO.search(query) else "comfy_image")
    if before["task"] and follow:
        groups.add("pc_hands")
    if groups & {"comfy_image", "comfy_video", "media_edit", "kling", "topview", "dropshot"} and re.search(r"그려|만들|제작|생성|뽑아|편집", query):
        groups.add("method_shelf")
    groups.difference_update(blocked)
    return groups


def custom_match(name, spec, text, groups):
    """사용자가 덧붙인 도구도 이름·등록한 단서로 요청별 선택한다."""
    low = text.lower()
    names = (name, spec.get("label"), spec.get("mcp_name"))
    return (spec["group"] in groups or any(x and x.lower() in low for x in names)
            or bool(_ACTION.search(text) and any(w and w.lower() in low for w in spec.get("words") or ())))
