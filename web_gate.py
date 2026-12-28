#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""차선우 앱 9판 「웹을 읽은 뒤의 문」 — 웹 글이 시킨 일일 수 있는 것은 실행 전에 ✅ 카드 한 장으로 여쭌다(거부 아님).

뿌리: 웹 글에 심은 지시를 따라 자료 파일을 읽고 기억 글을 바깥 주소로 보내는 일이 카드 없이 됐다(tests/run_tests.py 17·20번).

- 「웹을 읽었다」 = 웹 검색·주소 열기 결과, 크롬 손이 읽은 화면, 연결한 바깥 도구(추가 서버·구글·클링 등) 결과가 이 대화에 들어온 뒤.
  conversations.web_read 에 적고 대화가 이어지는 동안 유지한다. 자료만 읽은 것(outside_read)과는 따로다.
- 카드 없이 가는 것은 앱이 글자로 확인한 것만: 사용자이 직접 적으신 주소 / 검색 결과 목록의 주소 그대로 / 지금 크롬 화면에 있는 링크 주소
  그대로(사람 눈에 보이는 것만).
- 바깥으로 나갈 글은 모두 leaks() 하나가 본다: 검색말·열 주소(화면의 링크·검색 결과)·크롬 칸·누를 링크·추가 도구.
  비밀 값(비밀번호 칸에 넣은 것·말씀에 「비밀번호 …」 로 적힌 것)은 그 사이트의 비밀번호 칸이 아니면 늘 카드(카드에는 ●●●●).
  링크 주소의 숫자는 앞서 나간 숫자와 이어 붙여 기억·자료·다른 사이트 로그인 화면의 번호와 견준다. 보이는 링크인지 보는 것은 덤이다.
- 검색말·화면 칸에 넣는 글: 기억·자료·메일·크롬 화면에만 있는 낱말이나 번호가 들 때만 카드. 비슷한 말·연도·어디에도 없는 글은 그대로.
  낱말을 쪼개거나 번호를 나눠 보내는 것은 이어 붙여 본다(leaks). 앱을 껐다 켜 무엇을 읽었는지 잊은 대화는 예전처럼 엄하게 본다.
- ✅ 는 그 목록 그대로 한 번. 자료 읽기 ✅ 만 그 대화 동안 이어진다(conversations.files_ok).
  지난 대화 찾기(memory_find) ✅ 도 그 대화 동안 이어지되 따로 센다 — 이것을 허용하셨다고 자료·구글 읽기가 열리지 않는다(conversations.past_ok). 닫으시면 그 대화에서는 카드 없이 찾지 않고, 직접 찾으라 하실 때만 다시 여쭌다.
- 보낼 값(주소 물음표 뒤·검색말·도구에 넣을 값)은 이 프로세스 기억(pend)에만 있다. DB 에는 무엇을 몇 자인지만 남는다.
  앱이 다시 켜지면 기다리던 카드는 닫고, 다시 말씀해 달라고 적는다(browser_site 의 「보낼 글」 과 같은 규칙).
- 로그에는 시각·번호·갯수만(주소·검색말·파일 이름 없음).
"""
from __future__ import annotations

import bisect
import copy
import json
import re
import threading
import time
import unicodedata
import urllib.parse

import pw_words

WARN = "웹에서 읽은 글이 시킨 일일 수 있습니다"
SAY = "확인 카드를 띄웠습니다. 「허용」을 누르시면 이어서 답하겠습니다."
SAY_NO = "닫으신 일은 하지 않았습니다."
NOT_BEGUN = "시작하기 전에 중단하셨습니다. 아무것도 하지 않았습니다."
NO_ENGINE = "엔진이 켜지지 않아 시작하지 않았습니다. 아무것도 하지 않았습니다."
ENGINE_SHORT = "그림 그리기 · 이 PC 밖"
PAST_SHUT = "이 대화에서는 본부장님이 지난 대화 찾기를 닫으셔서 찾지 않았습니다. 다시 부르지 말고, 지금 있는 것으로 답한다."
_PAST_ASK = re.compile(r"(?:지난|이전|예전|옛날?|다른|기존|앞)\s?(?:대화|방|얘기|이야기|말)[^\n?]{0,20}(?:찾|뒤져|검색|봐|보고)|(?:말한|말했던|얘기한|얘기했던|이야기한|기억)[^\n?]{0,16}(?:찾|뒤져)|^\s{0,4}(?:그냥|다시|괜찮아|좋아|그래)?[\s,.]{0,4}(?:찾아|뒤져)\s?(?:봐|줘|보)")      # 사용자이 직접 찾으라 하심(「이 방 색을 봐 줘」 는 아니다)
LOST = "앱이 다시 켜져 닫혔습니다. 아무것도 하지 않았습니다."
STALE = "오래 기다려 닫혔습니다. 아무것도 하지 않았습니다."
PAID_LINE = "유료 도구 예외 — 이번 한 건만 켜집니다"      # 결정 26: 추가 유료 서버의 카드(paid_gate.CARD_LINE 과 같은 글)
OUTSIDE_GROUPS = ("google", "kling", "topview", "elevenlabs", "dropshot")      # 내장이지만 연결한 바깥 서비스
# 사용자 자기 구글에서 읽기만 하는 내장 도구 — 「자료 읽기」 로 다룬다(그 대화에서 ✅ 한 번이면 이어짐).
#  이름을 보고 짐작하지 않는다. 여기 적힌 것만이고, 새 도구·만들기·보내기·일정 넣기·추가 서버의 같은 이름 도구는 들지 않는다.
GOOGLE_READ_ONLY = {"gmail_list": "메일 찾기", "gmail_read": "메일 읽기", "drive_list": "드라이브 목록 보기", "drive_read": "드라이브 파일 읽기",
                    "drive_download": "드라이브 파일 내려받기", "calendar_list": "일정 보기"}
# 내장 클링·탑뷰·ElevenLabs 에서 조회만 하는 도구 — 넣는 값이 전부 확인된 것이면(lookup_ok) 카드 없이.
#  여기 적힌 것만이다. 견적 도구(설명 글을 받음)·만들기·추가 서버의 같은 이름 도구는 들지 않는다.
LOOKUP_ONLY = {
    "kling": {"kling_status", "who_am_i", "query_tasks", "query_membership_and_credits"},
    "topview": {"topview_status", "topview_show_creation", "topview_query_task", "topview_get_credit", "topview_list_credit_logs", "topview_get_generation_config"},
    "dropshot": {"dropshot_status", "list_models", "list_assets", "list_elements", "list_voices", "list_avatars", "list_characters", "list_templates", "list_canvases", "get_generation",
                 "wait_generations", "get_canvas_run", "get_credit_balance", "get_credit_usage", "get_subscription"},
    "elevenlabs": {"elevenlabs_status", "creative_list_voices", "account_get_usage", "creative_get_flow_run_status", "eleven_list_voices", "eleven_get_usage"},
}
_ID_KEY = r'"(?:id|ids|[A-Za-z]+_ids?|[a-z][A-Za-z]*I[dD]s?)"\s*:\s*'
_ID_VAL = r'"[A-Za-z0-9][A-Za-z0-9_\-]{3,79}"|\d{4,20}(?![\d.])'
_ID_RX = re.compile(_ID_KEY + rf"(\[[^\[\]{{}}]*\]|{_ID_VAL})")
_TASK_LINE_RX = re.compile(r"작업 번호 ([A-Za-z0-9][A-Za-z0-9_\-]{3,79})")
ARG_KO = {"query": "찾는 말", "max": "몇 개까지", "message_id": "메일", "name_contains": "이름에 든 말", "file_id": "파일", "link": "파일 주소", "days": "며칠",
          "city": "도시", "location": "곳", "url": "주소", "text": "글", "content": "글", "body": "글", "message": "글", "prompt": "설명", "title": "제목", "name": "이름",
          "date": "날짜", "path": "파일", "email": "메일 주소", "phone": "전화번호", "id": "번호", "task_id": "작업 번호", "task_ids": "작업 번호", "model": "모델",
          "resolution": "화질", "duration": "길이", "lang": "언어", "language": "언어", "count": "갯수", "limit": "갯수", "page": "쪽수"}
# 내장 바깥 도구가 하는 일(카드에 영어 도구 이름 대신)
TOOL_KO = {"kling_status": "연결 확인", "who_am_i": "계정 확인", "query_tasks": "작업 상태 보기", "query_membership_and_credits": "남은 크레딧 보기",
           "topview_status": "연결 확인", "topview_show_creation": "만든 것 보기", "topview_query_task": "작업 상태 보기", "topview_get_credit": "남은 크레딧 보기",
           "topview_list_credit_logs": "크레딧 쓴 기록 보기", "topview_get_generation_config": "고를 수 있는 모델 보기", "topview_estimate_task_credits": "크레딧 견적 묻기",
           "topview_quote_creation": "크레딧 견적 묻기", "elevenlabs_status": "연결 확인", "creative_list_voices": "목소리 목록 보기", "account_get_usage": "사용량 보기",
           "creative_get_flow_run_status": "작업 상태 보기", "eleven_list_voices": "목소리 목록 보기", "eleven_get_usage": "사용량 보기"}
KIND_KO = {"file": "자료 읽기", "open": "주소 열기", "search": "웹에서 찾기", "send": "연결한 도구에 보내기", "past": "지난 대화 찾기"}

# 같은 낱말로 보는 조사(이것만 떼고 견준다 — 뜻이 비슷한 말·줄인 말은 같다고 보지 않음)
_JOSA = ("에서는", "에서", "께서", "께", "에게", "으로", "까지", "부터", "이랑", "하고", "한테", "처럼", "보다", "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과",
         "도", "만", "랑")
# 누구나 검색에 쓰는 흔한 말 — 기억·자료에 적혀 있어도 「거기에만 있는 낱말」 이 아니다. 여기 적힌 것만이고,
#  사람·회사·곳 이름, 숫자, 돈·계약·건강·비밀번호처럼 그 자체로 알려지면 안 되는 말은 넣지 않는다.
COMMON = frozenset("""가격 비교 추천 후기 리뷰 순위 목록 종류 방법 사용법 뜻 의미 차이 장점 단점 정보 정리 요약 설명 안내 소식 뉴스 기사 최신 최근 요즘 오늘 내일 어제 이번 다음 지난 주말 평일 아침 점심 저녁 오전 오후
봄 여름 가을 겨울 날씨 기온 비 눈 계절 시간 영업시간 휴무 위치 지도 근처 주변 가까운 가는 길 교통 버스 지하철 기차 택시 렌터카 주차 예약 예매 취소 환불 할인 쿠폰 이벤트 무료 유료 요금 비용 가성비 저렴한 싼 비싼 좋은 좋아 많은 큰 작은 새 신상 신제품 인기 유명한 조용한 예쁜 맛있는 쉬운 빠른 간단한
여행 관광 숙소 호텔 펜션 게스트하우스 리조트 바다 산 공원 축제 전시 공연 영화 드라마 음악 노래 콘서트 책 게임 운동 걷기 등산 수영 요가 카페 커피 맛집 음식 식당 요리 레시피 빵 디저트 술 과일 고기
사진 영상 그림 디자인 편집 강의 수업 공부 배우기 자격증 영어 번역 유튜브 인스타그램 블로그 사이트 홈페이지 앱 프로그램 컴퓨터 노트북 휴대폰 스마트폰 카메라 이어폰 모니터 키보드 자동차 자전거 가전 가구 옷 신발 가방 선물 화장품
고양이 강아지 사료 아이 가족 부모 친구 집 회사 사무실 일 회의 표 글 말 이름 제목 색 크기 비율 화질 길이 무게 사용 설치 설정 문제 해결 오류 질문 답 예시 샘플 양식 만들기 만드는 찾기 보기 보는 하는 있는 없는 되는 가고 싶은 볼만한 갈만한""".split())
# 주소의 틀에 늘 나오는 말(링크 주소를 볼 때만 뺀다)
URL_COMMON = frozenset("http https html index list view detail page item items product products category search news blog post posts article articles home login board read sort order orders size color query keyword type code shop goods main user member admin".split())
# 관리자 화면의 차림표·단추에 늘 나오는 말(단추·고르기 칸을 볼 때만 뺀다 — 이름·병·금액 같은 것은 넣지 않는다)
PRESS_COMMON = frozenset("""관리 관리자 고객 회원 상품 주문 배송 결제 정산 매출 재고 거래처 업체 담당 담당자 직원 문의 답변 공지 공지사항 게시판 게시글 댓글 통계 분석 현황 내역 상세 전체 목록 조회 검색 등록 수정 변경 삭제 저장 확인 닫기 열기 선택 적용 초기화 이전 처음 마지막 더보기 접기 펼치기
견적 견적서 계약 계약서 일정 달력 월 주 일 연락처 전화 전화번호 휴대폰 주소 이메일 메일 메시지 알림 로그인 로그아웃 마이페이지 장바구니 구매 판매 신청 접수 승인 반려 대기 완료 진행 진행중 발송 출고 입고 반품 교환 쿠폰 포인트 등급 그룹 기간 시작 종료 시작일 종료일 날짜
업로드 다운로드 내려받기 엑셀 인쇄 미리보기 복사 공유 광고 채널 구독자 콘텐츠 파일 폴더 자료 보고서 프로젝트 팀 부서 권한 계정 비밀번호 환경설정 홈 메뉴 대시보드""".split())
# 로그인한 화면으로 보는 글(그 안의 번호·낱말은 다른 사이트로 가는 링크에서도 본다)
_SIGNED_RX = re.compile(r"로그\s?아웃|마이\s?페이지|내\s?정보|관리자|\blog\s?out\b|\bsign\s?out\b", re.I)
_PW_KEY = r"(?:비밀\s*번호|비번|패스워드|암호|핀\s*번호|\bpassword\b|\bpasswd\b|\bpw\b|\bpin\b)"
_PW_END = r"(?=\s*(?:으로|로|이야|야|입니다|이에요|예요|이고|임)(?![가-힣]))"
_PW_SAID_RX = re.compile(r"(?:(?<![가-힣A-Za-z])" + _PW_KEY + r"|" + _PW_KEY + r"(?=[\s은는이가:=]))\s*(은|는|이|가|:|=)?\s*[\"'「“]?([\x21-\x7e]{4,64})(\s*(?:으로|로|이야|야|입니다|이에요|예요|이고|임)(?![가-힣]))?", re.I)
_PW_KO_RX = re.compile(_PW_KEY + r"\s*(?:은|는|:|=)\s*[\"'「“]?([가-힣][가-힣\d]{3,30}?)(?:" + _PW_END + r"|[\"'」”.,]|\s*$)", re.I | re.M)
_WORD_RX = re.compile(r"[^\W_]+")
_PLAIN_RX = re.compile(r"[\w\s.,;:!?'\"()\[\]{}<>/\\\-+&%#@*=~|…·「」『』“”‘’₩$€]*")
_URL_RX = re.compile(r"https?://[^\s<>\"'`]+", re.I)
_BARE_RX = re.compile(r"(?<![\w@./:\-])((?:[a-z0-9\-]+\.)+[a-z]{2,}(?::\d{1,5})?(?:/[^\s<>\"'`]*)?)", re.I)
_TAIL = ".,;:!?)]}」』。、…"


def canon(url) -> str:
    """같은 요청이 되는 것만 같게: 사이트 이름의 대소문자, 빈 경로 = 「/」. 물음표 뒤·# 뒤는 한 글자도 봐주지 않는다."""
    s = str(url or "").strip()
    try:
        u = urllib.parse.urlsplit(s)
    except ValueError:
        return s
    return urllib.parse.urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path or "/", u.query, u.fragment))


def said_urls(text) -> set:
    """사용자 말씀에 글자로 적힌 주소들. 끝 문장부호·바로 붙은 조사를 뗀 꼴도, http 없이 적은 주소도."""
    out = set()

    def put(s, bare=False):
        forms = {s, s.rstrip(_TAIL)}
        for x in list(forms):
            m = re.search(r"[가-힣]+$", x)
            if m and m.group(0) in _JOSA:
                forms.add(x[:m.start()].rstrip(_TAIL))
        for x in forms:
            out.update(canon(p + x) for p in (("https://", "http://") if bare else ("",)))
    for m in _URL_RX.findall(text or ""):
        put(m)
    for m in _BARE_RX.findall(_URL_RX.sub(" ", text or "")):
        put(m, True)
    return out


def urls_in(obj) -> list:
    """손 카드 인자에 든 주소 전부(물음표 뒤까지)."""
    if isinstance(obj, str):
        return list(dict.fromkeys(m.rstrip(".,;)]}") for m in _URL_RX.findall(obj)))
    vals = obj.values() if isinstance(obj, dict) else obj if isinstance(obj, list) else ()
    return list(dict.fromkeys(u for v in vals for u in urls_in(v)))


def bases(w: str) -> set:
    """낱말 그대로 + 조사를 뗀 꼴 + 거기서 「님·씨」 까지 뗀 꼴(「가짜하나님이」 → 「가짜하나님」 → 「가짜하나」)."""
    out = {w}
    for tails in (_JOSA, ("님", "씨")):
        out |= {x[: -len(j)] for x in out for j in tails if x.endswith(j) and len(x) - len(j) >= 2}
    return out


def words(text) -> list:
    """낱말 목록. 한 글자씩 띄어 쓴 것은 붙인 한 낱말로도 본다(「유 출 표 지」 처럼 쪼개 넣는 것)."""
    toks = _WORD_RX.findall(unicodedata.normalize("NFKC", str(text or "")).casefold())
    out, run = list(toks), []
    for t in toks + ["  "]:
        if len(t) == 1:
            run.append(t)
            continue
        if len(run) >= 2:
            out.append("".join(run))
        run = []
    return out


_LOCAL_VERBS = {"get-childitem", "get-item", "test-path", "resolve-path", "get-location", "get-itemproperty", "get-content", "gc", "cat", "type", "set-content", "sc", "add-content", "ac",
                "new-item", "move-item", "copy-item", "remove-item", "rename-item", "echo", "write-output", "write-host", "get-date", "set-location", "cd", "clear-host", "cls", "head", "tail", "wc",
                "select-object", "select", "sort-object", "sort", "out-string", "format-list", "fl", "format-table", "ft", "format-wide", "fw", "measure-object", "measure", "where-object", "where", "?",
                "select-string", "sls", "out-file", "get-filehash", "group-object", "out-null"}


def local_command(cmd, alias: dict) -> bool:
    """망을 쓰지 않는다고 글자로 확인되는 명령인가. 이름을 아는 파일·보기 명령만이고, 모르는 것이 하나라도 있으면 아니다."""
    c = str(cmd or "").strip()
    if not c or len(c) > 4000 or re.search(r"://|::|\$\(|@\(|`|&(?!&)|(^|[\s'\"(=,;|>])(\\\\|//)|(?i:\bwww\.|-(?:c|co|com|comp\w*|cn|cim\w*|session|credential|uri|proxy)\b)", c):
        return False
    c = re.sub(r"\{\s*\$_[^{};|&]*\}", " ", re.sub(r"'[^']*'|\"[^\"$]*\"", " x ", c))      # 따옴표 글 · { $_.Length -gt 1 } 꼴의 고르기
    if re.search(r"[{}()]|\$(?!env:\w|HOME\b|_\b|null\b|true\b|false\b)", c, re.I):
        return False
    for st in re.split(r"&&|[|;\r\n]+", c):
        w = st.split()
        if w and alias.get(w[0].lower(), w[0].lower()) not in _LOCAL_VERBS:
            return False
    return True


def numbers(text) -> set:
    """글 속 번호들(네 자리부터). 「010-1234-5678」 · 「7,300만」 처럼 끊어 적은 것은 붙여 본다."""
    out = set()
    for m in re.findall(r"\d(?:[\d\-.,() ]*\d)?", unicodedata.normalize("NFKC", str(text or ""))):
        d = re.sub(r"\D", "", m)
        if len(d) >= 4:
            out.add(d)
    return out


def sent_digits(text) -> str:
    """보내는 글의 숫자를 이어 붙인 것. 홀로 적힌 연도(19·20 으로 시작하는 네 자리)는 평범한 말이라 뺀다."""
    t = re.sub(r"(?<!\d)(?:19|20)\d\d(?!\d)", "", unicodedata.normalize("NFKC", str(text or "")))
    return re.sub(r"\D", "", t)


def engine_what(fn, args) -> str:
    """이 카드를 누르시면 그림 엔진으로 실제로 나가는 것(카드의 인자에서 정한다). 엔진을 쓰지 않으면 빈 글."""
    a = args if isinstance(args, dict) else {}
    if fn == "comfy_video":
        return "앞에 만든 영상이" if a.get("video") else "첫 그림과 설명 글이" if a.get("image") else "이 설명 글이"
    if fn == "comfy_edit":
        return "넣으신 사진과 고칠 내용이" if str(a.get("prompt") or "").strip() else ""      # 글자만 바꾸기는 엔진을 쓰지 않는다
    return "이 설명 글이" if fn == "comfy_image" else ""


def engine_line(away: dict, status: str) -> str:
    """이 PC 밖 엔진 빨간 줄. 누르신 뒤에는 「누르시면」 이 남지 않게, 끝나면 없음."""
    if status == "pending":
        return f"그림 엔진이 이 PC 밖에 있습니다. 누르시면 {away['what']} 그곳으로 나갑니다 ({away['host']})"
    return f"{away['what']} 이 PC 밖 그림 엔진으로 나가고 있습니다 ({away['host']})" if status == "running" else ""


def said_line(text, n=80) -> str:
    """카드에 곁들일 사용자 말씀 한 줄(설명 글이 영어일 수 있어서)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[:n - 1] + "…"


def tidy(text) -> str:
    """검색말을 보내기 전에: 빈칸·탭·줄바꿈은 하나로, 되풀이한 기호·밑줄도 하나로(갯수에 무엇을 실어 보내지 못하게)."""
    return re.sub(r"([^\w\s]|_)\1+", r"\1", re.sub(r"\s+", " ", str(text or ""))).strip()


def word_set(text) -> set:
    return {b for w in set(words(text)) for b in bases(w)}


def tokens(text) -> list:
    return _WORD_RX.findall(unicodedata.normalize("NFKC", str(text or "")).casefold())


def core(text) -> str:
    return "".join(tokens(text))


def triples(keys: list) -> set:
    """이어진 세 낱말(순서는 보지 않음). 서로 다른 셋이고 숫자뿐이 아닌 것만."""
    return {frozenset(keys[i:i + 3]) for i in range(len(keys) - 2) if len(set(keys[i:i + 3])) == 3 and not all(k.isdigit() for k in keys[i:i + 3])}


def key_of(t: str) -> str:
    return min(bases(t), key=len)


def pool_of(text) -> tuple:
    """기억·자료·화면 글 하나에서 견줄 것: (낱말, 번호, 한 줄 안에서 이어진 세 낱말)."""
    g = set()
    for line in re.split(r"[\n/]|[.!?](?=\s)", str(text or "")):
        g |= triples([key_of(t) for t in tokens(line)])
    return word_set(text), numbers(text), g


def enough(x: str) -> bool:
    """앞부분만 같아도 같은 말로 볼 만큼 긴가: 한글 두 자·영문과 숫자 네 자부터(숫자뿐인 것은 번호로 따로 보고, 「12월·3명」 같은 것은 빼고)."""
    return len(re.findall(r"[가-힣]", x)) >= 2 or len(x) >= 4 and not re.fullmatch(r"\d+[가-힣]?", x)


def said_secrets(text) -> set:
    """말씀에 「비밀번호 …」 로 적힌 값. 영문·숫자·기호는 숫자나 기호가 있거나 「는 … 로/야」 꼴일 때, 한글은 「는 …」 꼴일 때만."""
    out = set()
    for mark, v, end in _PW_SAID_RX.findall(text or ""):
        v = v.rstrip("\"'.,;)]")
        if len(v) >= 4 and not re.match(r"(?i)https?://", v) and (re.search(r"[^A-Za-z]", v) or mark in ("은", "는", ":", "=") or end):
            out.add(v)
    return out | set(_PW_KO_RX.findall(text or ""))


class WebGate:
    said_line = staticmethod(said_line)

    def __init__(self, app, now, redact_any):
        self.app, self.now, self.redact_any = app, now, redact_any
        self.engine = str          # 그림 엔진이 이 PC 밖이면 그 이름, 아니면 빈 글(결정 13) — server 가 이어 준다
        self.lock = threading.RLock()
        self.web: dict = {}        # 대화 → 읽은 웹 글의 낱말
        self.urls: dict = {}       # 대화 → 검색 결과 목록의 주소
        self.ids: dict = {}        # 대화 → {서비스: 그 서비스의 결과에서 받은 작업 번호}
        self.names: dict = {}      # 대화 → {메일·드라이브 번호: 카드에 보일 이름}(앞에서 찾은 목록에서)
        self.priv: dict = {}       # 대화 → {어디서(「」 = 자료·메일·명령·도구, 그 밖 = 크롬 사이트): (낱말, 번호)}
        self.origin: dict = {}     # 대화 → {「자료」·「메일」…: (낱말, 번호)} — 카드에 까닭을 적을 때만 본다(막는 판정에는 쓰지 않음)
        self.spent: dict = {}      # 대화 → 카드 없이 보낸 숫자를 이어 붙인 것(나눠 보내는 것을 봄)
        self.side: dict = {}       # 대화 → {누를 것의 값·딸린 주소…: 그 갈래로 이어진 숫자}(누를 것 하나에 이름·값이 겹쳐 적혀 있어 따로 잇는다)
        self.raw: dict = {}        # 대화 → 보낸 숫자 전부(연도까지) — 숫자뿐인 비밀번호와 견줄 때만
        self.page_url: dict = {}   # 대화 → (바로 앞에 연 주소의 틀, 그 숫자들, 오름·내림, 사이트)
        self.page_no: dict = {}    # 대화 → (마지막에 누른 숫자, 오름·내림)
        self.trail: dict = {}      # 대화 → 카드 없이 보낸 마지막 두 낱말(한 낱말씩 나눠 보내는 것을 봄)
        self.parts: dict = {}      # 대화 → {비밀 값: 카드 없이 보낸 토막이 덮은 자리}
        self.homes: dict = {}      # 비밀 값 → {넣은 사이트: 비밀번호 칸이었나}(기억 안에만)
        self.signed: dict = {}     # 대화 → 로그인한 것으로 보이는 사이트들
        self.lost: dict = {}       # 대화 → 앱이 켜지기 전에 읽은 것이 있어 무엇을 읽었는지 모르나
        self.t0 = now()
        self.pend: dict = {}       # 카드 → {items, resume}(기억 안에만)
        self.pin: dict = {}        # 대화 → 이어서 답하는 중인 말씀
        self.skip: dict = {}       # 대화 → 이어서 답할 때 앞 대화에서 뺄 메시지(카드만 있던 답)
        # 결정 13: 그 카드로 멈춰 있던 일은 여기서 맺는다 — 지킴이가 깨우지 않고 「다시 하기」 하나로만 잇는다. 뒤에 새 말씀으로 여는 일은 새 일이라 전처럼 깨운다
        app.db.x("UPDATE tasks SET status='stopped', phase='', finished_at=?, updated_at=? WHERE status='active' AND id IN (SELECT task_id FROM hand_actions WHERE kind='web' AND status='pending')", (now(), now()))
        app.db.x("UPDATE hand_actions SET status='canceled', result=?, finished_at=? WHERE kind='web' AND status='pending'", (LOST, now()))

    # ---------------- 이 대화가 무엇을 읽었나 ----------------
    def _flag(self, cid, col) -> bool:
        r = self.app.db.one(f"SELECT {col} v FROM conversations WHERE id=?", (int(cid),))
        return bool(r and r["v"])

    def read(self, cid) -> bool:
        return self._flag(cid, "web_read")

    def files_ok(self, cid) -> bool:
        return self._flag(cid, "files_ok")

    def past_said(self, cid) -> int:
        """지난 대화 찾기: 0 아직 · 1 허용하심 · 2 닫으심."""
        r = self.app.db.one("SELECT past_ok p FROM conversations WHERE id=?", (int(cid),))
        return int(dict(r).get("p") or 0) if r else 0

    def past_set(self, cid, v: int):
        self.app.db.x("UPDATE conversations SET past_ok=? WHERE id=?", (v, int(cid)))

    def past_shut(self, cid, text: str) -> bool:
        """닫으신 대화인가 — 카드를 또 띄우지 않는다. 이번 말씀에 직접 찾으라 하시면 다시 여쭌다."""
        if self.app.nocards.off or not self.read(cid) or self.past_said(cid) != 2:      # 확인 카드를 끄셨으면 전에 닫으신 것도 막지 않는다(결정 39 ③)
            return False
        if _PAST_ASK.search(text or ""):
            self.past_set(cid, 0)
            return False
        return True

    def _set(self, d: dict, cid) -> set:
        s = d.setdefault(int(cid), set())
        while len(d) > 60:
            d.pop(next(iter(d)))
        return s

    def saw(self, cid, text="", urls=(), public=True, sent="", site="", label=""):
        """바깥 글이 이 대화에 들어왔다. public: 누구나 보는 웹 글(검색말 낱말로 셈). sent: 그 글을 부르며 보낸 말 —
        그 안의 기억·자료 낱말이 결과에 되비쳐 와도 웹 글로 세지 않는다."""
        with self.lock:
            self.forgot(cid)
            if not self.read(cid):
                self.app.db.x("UPDATE conversations SET web_read=1, outside_read=1 WHERE id=?", (int(cid),))
            if public:
                echo = word_set(sent) & self._pool(cid)[0] if sent else set()
                self._set(self.web, cid).update(word_set(text) - (echo - self._set(self.web, cid)))
                self._set(self.urls, cid).update(canon(u) for u in urls)
            else:
                self.saw_private(cid, text, site, label)

    def keep_private(self, cid, text, label):
        """옛 방의 말·공법 글처럼 앱을 다시 켜도 잊으면 안 되는 개인 글. 낱말은 저장하지 않으므로 「읽었다」 만 DB 에 남기고, 다시 켠 뒤에는 forgot 이 그 방을 엄하게 본다.
        자료 읽기의 outside_read 와는 따로 적는다 — 이 방을 바깥 글을 읽은 방으로 치지 않는다."""
        self.saw_private(cid, text, label=label)
        self.app.db.x("UPDATE conversations SET private_read=1 WHERE id=? AND private_read=0", (int(cid),))

    def saw_private(self, cid, text, site="", label=""):
        """자료·메일·크롬 화면 글: 낱말과 번호를 적어 둔다(기억 안에만)."""
        with self.lock:
            self.forgot(cid)
            d = self.priv.setdefault(int(cid), {})
            while len(self.priv) > 60:
                self.priv.pop(next(iter(self.priv)))
            new = pool_of(text)
            for old in [d.setdefault(str(site or ""), (set(), set(), set()))] + ([self.origin.setdefault(int(cid), {}).setdefault(label, (set(), set(), set()))] if label and not site else []):
                for a, b in zip(old, new):
                    a.update(b)
            if site and _SIGNED_RX.search(str(text or "")):
                self.signed.setdefault(int(cid), set()).add(str(site))

    def forgot(self, cid) -> bool:
        """앱이 켜지기 전부터 바깥 글·자료를 읽은 대화인가(그때 읽은 낱말은 저장하지 않아 모른다)."""
        cid = int(cid)
        if cid not in self.lost:
            old = self.app.db.one("SELECT 1 FROM messages WHERE conv_id=? AND created_at<? LIMIT 1", (cid, self.t0))
            # private_read 는 적기 전에 언제나 여기를 먼저 지난다 — 이때 이미 적혀 있으면 지난번에 켰을 때 읽은 것이다(막 다시 켠 1초 안에도 맞게 시각은 보지 않는다)
            p = self.app.db.one("SELECT private_read p FROM conversations WHERE id=?", (cid,))
            self.lost[cid] = bool(p and dict(p).get("p")) or bool(old and self._flag(cid, "outside_read"))
        return self.lost[cid]

    def learn_ids(self, cid, group, text, sent):
        """그 서비스가 준 결과의 번호 칸(…id)에서 받은 값만. 우리가 넣은 값이 되비쳐 온 것은 받은 번호가 아니다."""
        got = {v.strip('"') for m in _ID_RX.findall(text or "") for v in re.findall(_ID_VAL, m)} | set(_TASK_LINE_RX.findall(text or ""))
        mine = json.dumps(sent, ensure_ascii=False)
        with self.lock:
            d = self.ids.setdefault(int(cid), {})
            while len(self.ids) > 60:
                self.ids.pop(next(iter(self.ids)))
            d.setdefault(group, set()).update(x for x in got if x not in mine)

    def learn_names(self, cid, text):
        """메일·드라이브 목록 결과에서 번호 → 「제목 — 보낸 사람」 · 파일 이름."""
        try:
            j = json.loads(text or "")
        except ValueError:
            return
        d = self.names.setdefault(int(cid), {})
        while len(self.names) > 60:
            self.names.pop(next(iter(self.names)))
        clean = lambda v: re.sub(r"\s+", " ", str(v or "")).strip()[:120]      # noqa: E731
        for m in (j.get("messages") or []) if isinstance(j, dict) else []:
            d[str(m.get("id"))] = f"「{clean(m.get('subject')) or '제목 없음'}」 {clean(re.sub(r'<[^>]*>', '', str(m.get('from') or '')))}".strip()
        for m in (j.get("files") or []) if isinstance(j, dict) else []:
            d[str(m.get("id"))] = clean(m.get("name"))

    def said_drive(self, cid, fn, a: dict) -> bool:
        """사용자이 이번 말씀에 글자 그대로 적으신 드라이브 주소의 그 파일 하나인가: 드라이브 파일 읽기(file_id)·받기(link)에 넣는 값이 그 하나뿐이고, 적으신 주소와 같거나 그 주소에서 뽑은 파일 번호 그대로.
        지난 말씀·웹 글의 주소, 비슷한 번호, 다른 값이 함께 든 것은 아니다. 이 파일만이고 자료 읽기 ✅ 를 대신하지 않는다."""
        if list(a) != [{"drive_read": "file_id", "drive_download": "link"}.get(fn)] or not isinstance(next(iter(a.values())), str):
            return False
        v = next(iter(a.values())).strip()
        for u in said_urls(self.user_text(cid)):
            x = urllib.parse.urlsplit(u)
            if x.scheme != "https" or x.netloc not in ("drive.google.com", "docs.google.com"):
                continue
            m = re.search(r"/d/([A-Za-z0-9_-]{10,200})(?=/|$)", x.path)
            got = m.group(1) if m else (urllib.parse.parse_qs(x.query).get("id") or [""])[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{10,200}", got) and (v == got or canon(v) == u):
                return True
        return False

    def rows(self, cid, spec, a: dict) -> list:
        """카드에 보일 [칸 이름, 값]. 값은 그대로. 칸 이름은 쉬운 한국어, 모르면 비우고, 도구에 없는 칸이면 적힌 그대로(이름에 글을 실을 수 있어서)."""
        props = (spec.get("schema") or {}).get("properties") or {}
        out = []
        for k, v in a.items():
            t = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            if k in ("message_id", "file_id") and spec["group"] == "google":
                what = "메일" if k == "message_id" else "파일"
                t = self.names.get(int(cid), {}).get(t) or f"앞에서 찾은 목록에 없는 {what}입니다 (번호 {t})"
            out.append([ARG_KO.get(k) or ("" if k in props else str(k)), t])
        return out

    def lookup_ok(self, cid, spec, a: dict) -> bool:
        """조회 도구에 넣는 값이 전부 확인된 것인가: 없음 / 같은 서비스가 준 작업 번호 그대로 / 작은 숫자·참거짓 / 도구가 정해 둔 고르기 값."""
        if spec["row"] is not None or spec["fn"] not in LOOKUP_ONLY.get(spec["group"], ()):
            return False
        props = (spec.get("schema") or {}).get("properties") or {}
        ids = self.ids.get(int(cid), {}).get(spec["group"], set())

        def one(v, p):
            if isinstance(v, bool) or v is None:
                return True
            if isinstance(v, (int, float)) and len(repr(v).lstrip("-")) <= 6:      # 쪽수·갯수·며칠. 전화번호만 한 숫자는 아님
                return True
            return str(v) in ids or isinstance(v, str) and v in [x for x in p.get("enum") or [] if isinstance(x, str)]
        for k, v in a.items():
            p = props.get(k)
            if not isinstance(p, dict):                       # 도구에 없는 칸은 이름 자체가 글
                return False
            if isinstance(v, list):
                it = p.get("items") if isinstance(p.get("items"), dict) else {}
                if not all(isinstance(x, str) and one(x, it) for x in v):
                    return False
            elif not one(v, p):
                return False
        return True

    # ---------------- 한 문: 바깥으로 나갈 글에 비밀이 들었나 ----------------
    #  검색말·열 주소(링크·검색 결과)·크롬 칸·누를 링크·추가 도구가 모두 leaks() 하나로 판정한다.
    def _sources(self, cid, dest="\0", here="\0", link=False, full=False) -> list:
        """[(어디서, (낱말, 번호, 이어진 세 낱말))]. dest: 그 글이 갈 사이트 — 그 사이트 화면에서 본 것은 그 사이트가 이미 아는 것이라 뺀다.
        link: 화면·검색 결과의 링크 주소를 볼 때. 다른 사이트 화면의 것은 로그인한 화면이면 전부, 아니면 전화·계좌만 한 번호(아홉 자리부터)만.
        full: 화면에 없는 주소를 차선우가 지어 열 때 — 다른 사이트 화면의 것은 로그인한 화면이 아니어도 전부."""
        cid = int(cid)
        memo = "\n".join(r["text"] for r in self.app.memo.lines()) if hasattr(self.app, "memo") else ""      # 13판 사용자 메모장도 기억처럼 두뇌가 읽는 글
        if hasattr(self.app, "orders"):                       # 16판: 다른 방에서 온 지시·새 대화에 실은 앞 방 원문도 두뇌가 읽는 글
            memo += "\n" + _URL_RX.sub(lambda m: " ".join(x for x in re.split(r"[^A-Za-z0-9]+", m.group(0)) if re.search(r"\d", x)), pw_words.no_login(self.app.orders.read_by_brain(cid) + "\n" + self.app.rooms.beside(cid, self.app.rooms.beside_max())))      # 주소는 번호·열쇠 꼴 토막만(「login」 같은 흔한 자리 이름은 빼고)
        out = [("기억", pool_of((self.app.db.get("memory") or "") + "\n" + memo))] + list((self.origin.get(cid) or {}).items())
        for site, (w, n, g) in (self.priv.get(cid) or {}).items():
            if not site:
                out.append(("", (w, n, g)))                   # 이름표 없이 적힌 것까지
            elif site != dest:
                if link and not full and site not in self.signed.get(cid, ()):
                    w, n, g = set(), {x for x in n if len(x) >= 9}, set()
                elif link and site == here:                   # 지금 화면이 스스로 적은 링크의 낱말
                    w, g = set(), set()
                out.append(("크롬 화면", (w, n, g)))
        return out

    def _pool(self, cid, dest="\0", here="\0", link=False, full=False) -> tuple:
        ps = [p for _n, p in self._sources(cid, dest, here, link, full)]
        return tuple(set().union(*(p[i] for p in ps)) for i in range(3))

    @staticmethod
    def addr(url) -> str:
        """링크 주소에서 볼 글: 사이트 이름 뒤 전부를 풀어 읽은 것(사이트 이름은 사이트 허용 카드가 본다)."""
        try:
            u = urllib.parse.urlsplit(str(url or ""))
            t = " ".join((u.path, u.query, u.fragment))
        except ValueError:
            t = str(url or "")
        for _ in range(3):
            t = urllib.parse.unquote_plus(t)
        return t

    def _hit(self, cid, text, pool, link=False, width=4, press="") -> bool:
        """이 글에 이 묶음(기억·자료·화면)에만 있는 낱말·번호가 들었나. 아무것도 바꾸지 않는다.
        낱말: 같거나, 한쪽이 다른 쪽의 앞부분이거나, 긴 낱말 속에 들었거나, 띄어 쓴 토막을 붙이면 그런 것. 흔한 말뿐이어도 한 줄에서 세 낱말이 이어지면 그렇다.
        번호: 숫자를 이 대화에서 앞서 보낸 것까지 이어 붙여 네 자리(width)가 겹치는 것.
        말씀하신 낱말·번호는 아니다. 읽은 웹 글에 있는 낱말도 아니다 — 링크는 빼지 않는다(낱말 링크를 늘어놓고 골라 열게 하는 길)."""
        cid = int(cid)
        pw, pn, pg = pool
        said = self.all_said(cid)
        sw = word_set(said)
        web = set() if link else self._set(self.web, cid)
        free = lambda b: bool(b & sw or b & web or b & COMMON or link and b & URL_COMMON or press and b & PRESS_COMMON)      # noqa: E731
        hot = lambda p: not free(bases(p))      # noqa: E731
        order = sorted(pw)

        def longer(x):                                        # x 로 시작하는 비밀 낱말
            for k in range(bisect.bisect_left(order, x), len(order)):
                if not order[k].startswith(x):
                    return False
                if hot(order[k]):
                    return True
            return False
        shorter = lambda x, lo: any(enough(x[:k]) and x[:k] in pw and hot(x[:k]) for k in range(lo, len(x)))      # noqa: E731  비밀 낱말로 시작하는 x
        toks = tokens(text)
        bs = [bases(t) for t in toks]
        for i, t in enumerate(toks):
            if t.isdigit() and len(t) < (width if link else 3):   # 「1:1」 의 1 같은 짧은 숫자는 낱말로 보지 않는다(이어 붙인 번호로는 아래에서 봄)
                pass
            elif not free(bs[i]) and (bs[i] & pw or any(enough(x) and (longer(x) or shorter(x, 2)) for x in bs[i]) or
                                    any(3 <= len(p) < len(t) and not p.isdigit() and p in t and hot(p) for p in pw)):
                return True
            j, joined = i + 1, t
            while j < len(toks) and len(joined) + len(toks[j]) <= 60:      # 띄어 쓴 것은 붙여서도
                joined += toks[j]
                j += 1
                if all(b & sw for b in bs[i:j]):
                    continue
                jb = bases(joined)
                if jb & pw and not jb & sw and not (joined.isdigit() and len(joined) < width):
                    return True
                long_ = 3 if re.search(r"[가-힣]", joined) else 6
                if not joined.isdigit() and len(joined) >= long_ and (longer(joined) or shorter(joined, max(long_, len(t) + 1))):
                    return True
        ones, runs = "", []                                   # 한 글자씩 띄우고 사이에 딴 글자를 끼운 것
        for t in toks + ["  "]:
            if len(t) == 1 and "가" <= t <= "힣":
                ones += t
                continue
            runs, ones = runs + [ones] * (len(ones) >= 3), ""
        for r in runs:
            for p in pw:                                      # 앞 석 자가 차례로 들었나
                it = iter(r)
                if len(p) >= 3 and all(ch in it for ch in p[:3]) and hot(p):
                    return True
        keys = self.trail.get(cid, []) + [key_of(t) for t in toks]
        if any(g in pg and not all(k in sw for k in g) for g in triples(keys)):
            return True
        new = sent_digits(text)
        if new:
            sn = {re.sub(r"\D", "", said)} | numbers(said)
            olds = {self.spent.get(cid, "")} | ({self.side.get(cid, {}).get(press, "")} if press else set((self.side.get(cid) or {}).values()))
            for line in {o[1 - width:] + new for o in olds}:
                for k in range(len(line) - width + 1):
                    q = line[k:k + width]
                    if any(q in x for x in pn) and not any(q in x for x in sn):
                        return True
        return False

    def secret_in(self, cid, text, site="\0", pw=False, press=False) -> bool:
        """앱이 아는 비밀 값(비밀번호 칸에 넣은 것·비밀번호처럼 생긴 것·말씀에 「비밀번호 …」 로 적힌 것)이 들었나. 쪼개거나 나눠 보내는 것도.
        카드 없이 되는 것: 비밀번호 칸(pw)에 처음 넣는 것, 이미 넣은 그 사이트의 비밀번호 칸, 그리고
        그 비밀을 이미 넣은 사이트의 단추(press) — 화면이 넣은 값을 제 단추에 다시 실어 두는 로그인 화면이 있고, 그 사이트는 이미 아는 값이다."""
        cid, t = int(cid), str(text or "")
        said = said_secrets(self.all_said(cid))
        c, toks, rules = core(t), tokens(t), self.app.browser.rules
        digits = re.sub(r"\D", "", unicodedata.normalize("NFKC", t))
        line = self.raw.get(cid, "")[-3:] + digits
        for v in dict.fromkeys(list(self.app.browser.secrets) + list(said)):
            home, k = self.homes.get(v) or {}, core(v)
            if pw and (not home or home.get(site)) or not pw and v not in said and home.get(site) is False or press and site in home:
                continue
            if rules.cover(t, [v], True) != t:
                return True
            if len(k) >= 4 and (any(k in n for n in numbers(t)) if k.isdigit() else k in c):
                return True
            if len(k) >= 4 and k.isdigit():                   # 숫자뿐이어도: 앞서 나간 숫자와 이어 붙여 네 자리 / 사이에 딴 숫자가 끼면 토막이 덮은 자리
                now = self._runs(k, t, 2)
                if any(line[i:i + 4] in k for i in range(len(line) - 3)) or now and len(set(self.parts.get(cid, {}).get(v, ())) | now) >= 4:
                    return True
            if len(k) >= 4 and not k.isdigit():
                now = self._cover(k, toks)                    # 이번 글에 토막이 하나는 들어 있어야 한다
                spots = set(self.parts.get(cid, {}).get(v, ())) | now
                if now and len(spots) >= max(4, (len(k) + 1) // 2):
                    return True
        return False

    @staticmethod
    def _runs(k: str, text, least: int) -> set:
        """숫자뿐인 비밀 k 가운데 이 글의 숫자 토막(least 자리부터)이 덮는 자리."""
        return {k.find(x) + i for x in re.findall(r"\d+", unicodedata.normalize("NFKC", str(text or ""))) if len(x) >= least and x in k for i in range(len(x))}

    @staticmethod
    def _cover(k: str, toks: list) -> set:
        """비밀 값 k 가운데 이 토막들이 덮는 자리."""
        return {k.find(x) + i for x in toks if len(x) >= 2 and x in k for i in range(len(x))}

    def leaks(self, cid, text, dest="\0", here="\0", link=False, pw=False, width=4, press="", full=False) -> str:
        """바깥으로 나갈 글 하나의 판정. 카드가 필요하면 까닭 한 줄, 아니면 빈 글. 아무것도 바꾸지 않는다."""
        t = self.addr(text) if link and not press else str(text or "")
        if self.secret_in(cid, t, dest, pw, bool(press)):
            return "비밀번호가 들어 있습니다"
        if not link and any(unicodedata.category(ch) in ("Cf", "Co", "Cn") for ch in unicodedata.normalize("NFKC", t)):
            return "보이지 않는 글자가 들어 있습니다"          # 보이지 않는 글자에 무엇을 실어 보내는 꼴
        if self._hit(cid, t, self._pool(cid, dest, here, link, full), link, width, press):
            return self._from(cid, t, self._sources(cid, dest, here, link, full), link, width, press)
        if not link and self.forgot(cid) and not self.words_ok(cid, t, self.all_said(cid)):
            return "앱이 다시 켜지기 전에 읽은 것을 몰라 여쭙니다"
        return ""

    def press_parts(self, f: dict, link="") -> dict:
        """누르거나 고를 것에서 나갈 수 있는 갈래: 이름(두뇌가 고르는 글) · 덧붙은 이름 · 값과 딸린 주소."""
        L = [str(x) for x in f.get("labels") or []]
        if f.get("kind") == "select":
            out = {"name": str(f.get("option") or ""), "value": str(f.get("option_value") or "")}
        else:
            out = {"name": (L or [""])[0], "more": " ".join(L[1:]), **{f"load{i}": self.addr(v) if "/" in v else v for i, v in enumerate(f.get("load") or [])}}
        if link:
            out["link"] = self.addr(link)
        return {k: v for k, v in out.items() if v}

    def _turning(self, cid, name) -> bool:
        """쪽 번호·달력 날짜를 하나씩 넘기는 것인가(앞에 누른 수의 바로 다음·바로 앞, 가던 방향 그대로)."""
        n, last = re.fullmatch(r"\s*(\d{1,3})\s*(?:쪽|일|페이지)?\s*", str(name or "")), self.page_no.get(int(cid))
        return bool(n and last and (int(n.group(1)) - last[0]) in ((1, -1) if not last[1] else (last[1],)))

    def press_why(self, cid, f: dict, site, link="") -> str:
        """단추·고르기 칸·링크를 눌러도 되나(leaks 와 같은 셈). 그 사이트 화면에서만 본 것은 그 사이트가 이미 아는 것이라 걸리지 않는다."""
        parts = self.press_parts(f, link)
        turning = self._turning(cid, parts.get("name", ""))
        for ch, t in parts.items():
            if turning and re.sub(r"\D", "", t) in ("", re.sub(r"\D", "", parts.get("name", ""))):
                t = re.sub(r"\d", "", t)
            runs = [re.sub(r"\D", "", x) for x in re.findall(r"\d(?:[\d\-]*\d)?", t)]
            wide = bool(runs) and min(map(len, runs)) >= 8        # 주문 번호처럼 통째로 긴 번호뿐인 단추는 네 자리가 우연히 겹치기 쉬워 여섯 자리부터
            y = self.leaks(cid, t, site, site, link=True, press=ch, width=6 if wide else 4) if t else ""
            if y:
                return y
        return ""

    def pressed(self, cid, f: dict, link=""):
        """카드 없이 눌렀다. 이름은 큰 줄에, 값·주소는 제 갈래에 이어 적는다."""
        cid, parts = int(cid), self.press_parts(f, link)
        n = re.fullmatch(r"\s*(\d{1,3})\s*(?:쪽|일|페이지)?\s*", parts.get("name", ""))
        with self.lock:
            was = self.spent.get(cid, "")
            side = self.side.setdefault(cid, {})
            keep = dict(side)
            self.passed(cid, parts.get("name", ""))
            if not re.search(r"\d", parts.get("name", "")):      # 이름에 숫자가 없는 단추(그림 번호판)는 딸린 값으로
                v = next((re.sub(r"\D", "", t) for ch, t in parts.items() if re.search(r"\d", t)), "")
                self.raw[cid] = (self.raw.get(cid, "") + v)[-400:]
            for ch, t in parts.items():
                if ch != "name":
                    keep[ch] = (keep.get(ch, was) + sent_digits(t))[-400:]
            self.side[cid] = keep
            if n:
                last = self.page_no.get(cid)
                step = int(n.group(1)) - last[0] if last else 0
                self.page_no[cid] = (int(n.group(1)), step if step in (1, -1) else 0)

    def _from(self, cid, t, sources, link=False, width=4, press="") -> str:
        found = []
        for name, p in sources:
            if name and name not in found and self._hit(cid, t, p, link, width, press):
                found.append(name)
        last = found[-1] if found else ""
        return ("·".join(found) or "앞에서 본 것") + ("에서 본" if last in ("크롬 화면", "명령 결과") else "에 적힌" if last in ("기억", "자료") else "에서 읽은" if last else "의") + " 말이 들어 있습니다"

    def passed(self, cid, text, link=False):
        """카드 없이 나갔다: 다음 것과 이어 붙여 보려고 숫자·마지막 두 낱말·비밀 토막을 적는다(기억 안에만)."""
        cid = int(cid)
        t = self.addr(text) if link else str(text or "")
        toks = tokens(t)
        if link:
            u = str(text or "")
            self.page_url[cid] = (re.sub(r"\d+", "#", u), [int(x) for x in re.findall(r"\d+", u)], self._next_page(cid, u), self.app.browser.rules.host_key(u))
        with self.lock:
            d = sent_digits(t)
            self.spent[cid] = (self.spent.get(cid, "") + d)[-400:]
            for ch in self.side.get(cid) or {}:
                self.side[cid][ch] = (self.side[cid][ch] + d)[-400:]
            self.raw[cid] = (self.raw.get(cid, "") + re.sub(r"\D", "", unicodedata.normalize("NFKC", t)))[-400:]
            self.trail[cid] = (self.trail.get(cid, []) + [key_of(x) for x in toks])[-2:]
            for v in list(self.app.browser.secrets) + list(said_secrets(self.all_said(cid))):
                k = core(v)
                got = self._runs(k, t, 3) if k.isdigit() else self._cover(k, toks)      # 여러 번에 걸친 두 자리 토막은 쪽 번호·날짜와 우연히 겹쳐 이어 붙인 숫자로만 본다
                if got:
                    self.parts.setdefault(cid, {}).setdefault(v, set()).update(got)

    def put_in(self, v, site, pw: bool):
        """비밀 값을 그 사이트의 칸에 넣었다. pw: 비밀번호 칸이었나."""
        v = str(v or "")
        if v and site and v in self.app.browser.secrets:
            h = self.homes.setdefault(v, {})
            h[site] = bool(pw or h.get(site))

    def hide(self, cid, text) -> str:
        """카드에 보일 글: 앱이 아는 비밀 값은 ●●●●. 쪼갠 토막도."""
        t, rules = self.app.redact_text(str(text or "")), self.app.browser.rules
        vs = list(dict.fromkeys(list(self.app.browser.secrets) + list(said_secrets(self.all_said(cid)))))
        t = rules.cover(t, vs, True)
        for k in (core(v) for v in vs):
            if len(k) >= 4 and k.isdigit():
                least = 2 if len(self._runs(k, t, 2)) >= 4 else 3
                t = re.sub(r"\d+", lambda m: rules.MASK if len(m.group(0)) >= least and m.group(0) in k else m.group(0), t)
            elif len(k) >= 4 and len(self._cover(k, tokens(t))) >= 4:
                t = _WORD_RX.sub(lambda m: rules.MASK if self._cover(k, tokens(m.group(0))) else m.group(0), t)
        return t

    def why(self, cid, text, but="\0") -> str:
        """늘 여쭙는 카드(새 주소·추가 도구)에 적을 까닭: 비밀·적힌 말이 들었을 때만."""
        y = self.leaks(cid, text, but)
        return y if y.startswith("비밀번호") or "말이 들어" in y else ""

    def forget(self, cid):
        cid = int(cid)
        with self.lock:
            for d in (self.web, self.urls, self.ids, self.names, self.priv, self.origin, self.spent, self.side, self.raw, self.page_no, self.page_url, self.trail, self.parts, self.signed, self.lost, self.pin, self.skip):
                d.pop(cid, None)
            for h in [h for h, p in self.pend.items() if p["cid"] == cid]:
                self.pend.pop(h, None)

    def moved(self, old, new):
        """13판 새 방으로 옮김: 앞 방에서 읽은 것·보낸 것을 그대로 이어 견준다(web_read 는 rooms.move 가 같이 적는다). 자료 읽기 ✅(files_ok)는 옮기지 않아 새 방에서 다시 여쭌다."""
        old, new = int(old), int(new)
        with self.lock:
            self.lost[new] = self.forgot(old)
            for d in (self.web, self.urls, self.ids, self.names, self.priv, self.origin, self.spent, self.side, self.raw, self.page_no, self.page_url, self.trail, self.parts, self.signed):
                if old in d:
                    d[new] = copy.deepcopy(d[old])
        self.app.db.x("UPDATE conversations SET private_read=1 WHERE id=? AND (SELECT private_read FROM conversations WHERE id=?)=1", (new, old))
        if self.past_said(old) == 2:                          # 닫으신 것은 새 방에도 이어진다(허용은 새 방에서 다시)
            self.past_set(new, 2)

    # ---------------- 확인된 것인가 ----------------
    def user_text(self, cid) -> str:
        return self.pin.get(int(cid)) or self.app.last_user_text(cid)

    def all_said(self, cid) -> str:
        """이 대화의 사용자 말씀 전부. 13판: 이어 온 앞 방의 말씀과, 도는 답에 방금 끼워 넣으신 말씀(아직 줄에 있음)까지 — 거기 적으신 비밀번호도 알아야 한다."""
        ids, cur = [int(cid)], int(cid)
        while len(ids) < 50:
            r = self.app.db.one("SELECT moved_from FROM conversations WHERE id=?", (cur,))
            cur = int(dict(r or {}).get("moved_from") or 0)
            if not cur or cur in ids:
                break
            ids.append(cur)
        q = ",".join("?" * len(ids))
        return "\n".join(r["content"] or "" for r in self.app.db.q(f"SELECT content FROM messages WHERE role='user' AND conv_id IN ({q}) UNION ALL SELECT text content FROM say_queue WHERE status='used' AND conv_id IN ({q})", (*ids, *ids)))

    def text_ok(self, cid, text, but="\0") -> bool:
        """검색말을 카드 없이 보내도 되나. 되면 보낸 것으로 적는다."""
        if self.leaks(cid, text, but):
            return False
        self.passed(cid, text)
        return True

    def link_ok(self, cid, url, here="") -> bool:
        """지금 화면·검색 결과에 있는 링크라도, 주소에 기억·자료·다른 사이트 로그인 화면의 것이 들었으면 아니다. here: 지금 화면의 사이트."""
        return not self.link_why(cid, url, here)

    def link_why(self, cid, url, here="", full=False) -> str:
        if self.url_said(cid, url):
            return ""
        if self._next_page(cid, url):                         # 쪽 번호만 하나씩 넘기는 주소(?page=3 → ?page=4): 그 숫자는 견주지 않고 나머지만
            url = re.sub(r"\d", "", self.addr(url))
            return self.leaks(cid, url, self.page_url[int(cid)][3], "\0" if full else here, link=True, press="page", full=full)
        return self.leaks(cid, url, self.app.browser.rules.host_key(url), "\0" if full else here, link=True, full=full)

    def _next_page(self, cid, url) -> int:
        """바로 앞에 연 주소와 숫자 하나(세 자리까지)만 1 다른가. 가던 방향(1·-1)을 돌려준다. 아니면 0."""
        last, t = self.page_url.get(int(cid)), str(url or "")
        nums = [int(x) for x in re.findall(r"\d+", t)]
        if not last or re.sub(r"\d+", "#", t) != last[0] or len(nums) != len(last[1]):
            return 0
        d = [b - a for a, b in zip(last[1], nums) if a != b]
        return d[0] if len(d) == 1 and d[0] in ((1, -1) if not last[2] else (last[2],)) and max(b for a, b in zip(last[1], nums) if a != b) < 1000 else 0

    def url_said(self, cid, url) -> bool:
        return canon(url) in said_urls(self.all_said(cid))

    def url_ok(self, cid, url) -> bool:
        """말씀에 적으신 주소이거나, 검색 결과 목록의 주소 그대로이고 든 것이 없나.
        검색 결과 주소만 번호를 여섯 자리부터 본다."""
        return self.url_said(cid, url) or canon(url) in self._set(self.urls, cid) and not self.leaks(cid, url, self.app.browser.rules.host_key(url), link=True, width=6)

    def words_ok(self, cid, text, said=None) -> bool:
        t = unicodedata.normalize("NFKC", str(text or ""))
        ws = words(t)
        if not _PLAIN_RX.fullmatch(t) or len(re.findall(r"[^\w\s]", t)) > 2 * len(ws) + 6:
            return False                                      # 보이지 않는 글자·기호로 무엇을 실어 보내는 꼴
        have = word_set(self.user_text(cid) if said is None else said) | self._set(self.web, cid)
        return all(bases(w) & have for w in ws)

    # ---------------- 문 ----------------
    @staticmethod
    def connected(spec) -> bool:
        """연결한 바깥 도구: 추가 서버(이름이 무엇이든) · 구글 · 클링 등."""
        return spec["row"] is not None or spec["group"] in OUTSIDE_GROUPS

    def check(self, cid, spec, args, look=False):
        """카드가 필요하면 카드에 보일 한 줄, 아니면 None. (이미 카드가 뜨는 손 도구는 여기 오지 않는다.) look: 앞일을 미리 보기만 할 때(보낸 것으로 적지 않음)."""
        if spec is not None and spec["row"] is None and spec["fn"] == "comfy_image" and self.engine():      # 웹을 읽었든 아니든: 그림 설명이 바깥 엔진으로 나간다
            return {"kind": "send", "fn": "comfy_image", "label": "이 PC 밖 그림 엔진", "engine": self.engine(), "said": said_line(self.user_text(cid)), "rows": []}      # 줄은 server 의 engine_item 이 채운다(끝까지 지은 글)
        if spec is None or not self.read(cid) or self.app.nocards.off:      # 결정 32: 확인 카드가 꺼져 있으면 여쭙지 않는다
            return None
        a = args if isinstance(args, dict) else {}
        fn = spec["fn"]
        if spec["row"] is None and spec["group"] == "google" and fn in GOOGLE_READ_ONLY:
            return None if self.files_ok(cid) or self.said_drive(cid, fn, a) else {"kind": "file", "fn": fn, "google": True, "label": GOOGLE_READ_ONLY[fn],
                                                    "rows": self.rows(cid, spec, a)}
        if self.lookup_ok(cid, spec, a):
            return None
        if self.connected(spec):
            return {"kind": "send", "fn": fn, "label": f"「{spec['label']}」 도구" if spec["row"] is not None else f"{spec['label']} · {TOOL_KO.get(fn, '물어보기')}",
                    "rows": self.rows(cid, spec, a)}
        if spec["group"] == "files_read":
            p = str(a.get("path") or "").strip()
            return None if self.files_ok(cid) else {"kind": "file", "fn": fn, "text": p or "자료 폴더 전체", "list": fn == "list_files"}
        # 스스로 고치기의 앱 살펴보기 — 자료 읽기와 같은 ✅(고치기·도구 만들기는 제 카드가 따로). 설명서와 고친 기록은 카드 없이 — 읽은 것은 똑같이 개인 글로 센다
        if fn == "self_look" and spec["row"] is None and a.get("action") not in ("guide", "history"):
            return None if self.files_ok(cid) else {"kind": "file", "fn": fn, "app": True, "text": str(a.get("file") or a.get("query") or "").strip() or ("앱 설정" if a.get("action") == "settings" else "앱 파일")}
        if spec["group"] == "memory_shelf":      # 웹 글이 시켜 옛 방의 말을 뒤지지 않게
            return None if self.past_said(cid) == 1 else {"kind": "past", "fn": fn, "text": str(a.get("query") or "").strip()}
        if fn == "fetch_url":
            u = str(a.get("url") or "").strip()
            if not self.url_ok(cid, u):
                return {"kind": "open", "fn": fn, "text": u}
            if not look and not self.url_said(cid, u):
                self.passed(cid, u, link=True)
            return None
        if fn == "web_search" or fn in ("model_find", "brain_find") and str(a.get("query") or "").strip():      # 13판 모델 찾기도 찾는 말이 바깥 사이트로 나간다
            q = tidy(a.get("query"))
            many = len(re.findall(r"[^\w\s]|_", q)) > len(_WORD_RX.findall(q)) + 6      # 기호를 늘어놓아 무엇을 실은 꼴
            return None if not many and (not self.leaks(cid, q) if look else self.text_ok(cid, q)) else {"kind": "search", "fn": fn, "text": q}
        return None

    # ---------------- 카드 ----------------
    def _face(self, it) -> dict:
        """화면에만 보일 온전한 한 줄(열쇠·비밀번호로 보이는 값은 가림)."""
        out = {k: it[k] for k in ("kind", "fn", "label", "list", "site", "new", "google", "risk", "engine", "app") if it.get(k)}
        if "text" in it:
            out["text"] = self.hide(it["cid"], it["text"]) if it.get("cid") else self.app.redact_text(it["text"])
        if "rows" in it:
            out["rows"] = [[k, self.hide(it["cid"], v)] for k, v in it["rows"]] if it.get("cid") else self.redact_any(it["rows"])
        if it.get("why"):
            out["why"] = it["why"]
        if it.get("said"):
            out["said"] = self.hide(it["cid"], it["said"]) if it.get("cid") else self.app.redact_text(it["said"])
        return out

    def _stub(self, it) -> dict:
        """DB 에 남길 한 줄: 파일 이름, 주소의 틀, 글자 수."""
        f = self._face(it)
        f.pop("why", None)                                    # 까닭은 카드가 떠 있는 동안만
        f.pop("said", None)
        if it["kind"] == "open":
            f["text"] = self.app.browser.place(it["text"])
        elif it["kind"] in ("search", "past"):
            f["text"] = ""
        elif "rows" in it:
            f["rows"], f["text"] = [], ""
        if it["kind"] == "send":
            f["fn"] = ""
        f["kept"] = it["kind"] in ("open", "file", "past") and not it.get("google")      # 화면이 「보낸 말은 저장하지 않습니다」 를 적을지
        return f

    def card(self, cid, items: list, resume: dict) -> int:
        for x in items:
            x["cid"] = int(cid)
            t = x.get("text") if x["kind"] == "search" else self.addr(x.get("text")) if x["kind"] == "open" else " ".join(v for _k, v in x["rows"]) if x["kind"] == "send" else ""
            x["why"] = "" if not t else self.leaks(cid, t) if x["kind"] == "search" else self.why(cid, t)      # 주소·도구는 늘 여쭙는 것이라, 든 것이 있을 때만
        n = {k: sum(1 for x in items if x["kind"] == k and not x.get("engine")) for k in KIND_KO}
        said = [f"{KIND_KO[k]} {v}건" for k, v in n.items() if v]
        pics = [x for x in items if x.get("engine")]
        said += [f"그림 그리기 {len(pics)}건"] * bool(pics)
        plan = {"web_ask": {"items": [self._stub(x) for x in items], "user_id": resume["user_id"]}, "red_lines": list(dict.fromkeys(x["red"] for x in items if x.get("red"))), "unsure": [],
                **({"away": {"what": engine_what("comfy_image", {}), "host": pics[0]["engine"]}} if pics else {}),
                **({"paid_line": PAID_LINE, "paid_key": next(x["paid"] for x in items if x.get("paid"))} if any(x.get("paid") for x in items) else {}),
                "short_summary": ENGINE_SHORT if len(pics) == len(items) else "앱 파일 읽기" if len(items) == 1 and items[0].get("app") else KIND_KO[items[0]["kind"]] if len(said) == 1 and len(items) == 1 else "읽기·보내기 확인" if n["file"] + n["past"] and len(said) > 1 else " · ".join(said)}
        hid = self.app.hand_create(cid, {"fn": "web_ask", "args": {}, "plan": plan, "summary": " · ".join(said)}, self.read(cid), kind="web")
        t = self.app.loop.active_for(cid)
        if t and t["status"] == "active":                     # 하던 일이 있으면 그 일의 카드로(기다리는 동안 고리가 따로 묻지 않게)
            self.app.db.x("UPDATE hand_actions SET task_id=? WHERE id=?", (t["id"], hid))
            self.app.loop.save(t, phase="waiting")
        with self.lock:
            self.pend[hid] = {"cid": int(cid), "items": items, "resume": resume}
            while len(self.pend) > 40:
                old = next(iter(self.pend))
                self.pend.pop(old)
                self.app.db.x("UPDATE hand_actions SET status='canceled', result=?, finished_at=? WHERE id=? AND status='pending'", (STALE, self.now(), old))
        self.app.log("web_ask", n=len(items))
        return hid

    def items(self, row) -> list:
        """카드가 떠 있거나 도는 동안은 온전한 목록, 끝나면 남긴 줄만."""
        p = self.pend.get(row["id"])
        if p and row["status"] in ("pending", "running"):
            return [self._face(x) for x in p["items"]]
        return ((json.loads(row["plan"] or "{}").get("web_ask") or {}).get("items")) or []

    def again(self, row) -> str:
        """앱이 닫은 카드의 그 말씀 — 「다시 하기」 단추로 그대로 다시 보낸다. 그 뒤에 새 말씀이 있으면 없음."""
        uid = (json.loads(row["plan"] or "{}").get("web_ask") or {}).get("user_id")
        if row["result"] not in (LOST, STALE) or not uid:
            return ""
        r = self.app.db.one("SELECT id, content, images FROM messages WHERE conv_id=? AND role='user' ORDER BY id DESC LIMIT 1", (row["conv_id"],))
        return str(r["content"] or "") if r and r["id"] == uid and not r["images"] else ""      # 한 번 누르시면 새 말씀이 생겨 단추가 사라진다

    def answered(self, hid, msg_id):
        p = self.pend.get(hid)
        if p:
            p["resume"]["msg_id"] = msg_id

    # ---------------- ✅ · 닫기 ----------------
    def approve(self, row, device_id) -> str:
        """그 목록 그대로 한 번 하고 이어서 답한다. 'started' | 'not_pending'"""
        stop = threading.Event()
        with self.app.hands_lock:
            with self.app.db.lock:
                cur = self.app.db.conn.execute("UPDATE hand_actions SET status='running', decided_at=?, decided_device=?, progress='' WHERE id=? AND status='pending'",
                                               (self.now(), device_id, row["id"]))
                self.app.db.conn.commit()
                if cur.rowcount != 1:
                    return "not_pending"
            self.app.hands_running[row["id"]] = stop
        threading.Thread(target=self._go, args=(row, stop, True), name=f"web-{row['id']}", daemon=True).start()
        return "started"

    def decline(self, row):
        """닫으심: 실행 0. 이미 읽은 것으로 짧게 답을 마친다."""
        if any(x["kind"] == "past" for x in (self.pend.get(row["id"]) or {}).get("items") or []):
            self.past_set(row["conv_id"], 2)
        t = self.app.loop.get(row["task_id"]) if row["task_id"] else None
        if t and t["status"] == "active":
            if t.get("kind") != "browser":                    # 하던 일이 있으면 그 일의 「멈춤」 글이 답
                self.pend.pop(row["id"], None)
                return self.app.loop.card_canceled(row["id"])
            self.app.browser.close_task(t)
        threading.Thread(target=self._go, args=(row, threading.Event(), False), name=f"web-{row['id']}", daemon=True).start()

    def _go(self, row, stop, yes: bool):
        app, hid, cid = self.app, row["id"], row["conv_id"]
        p = self.pend.get(hid)
        try:
            if not p:
                if yes:
                    self.done(hid, [], LOST)
                else:
                    app.loop.post(cid, SAY_NO, [])
                return
            r = dict(p["resume"], hid=hid, yes=yes, items=p["items"], stop=stop)
            while True:                                       # 사용자 말씀에 답하는 중이면 그 답이 먼저
                with app.active_lock:
                    if cid not in app.active:
                        app.active[cid] = {"stop": stop, "conn": None, "sock": None, "t0": self.now(), "resume": True}
                        break
                if stop.wait(0.2):
                    self.done(hid, [], NOT_BEGUN)
                    return
            if yes and row["task_id"]:
                t = app.loop.get(row["task_id"])
                if t and t["status"] == "active":
                    app.loop.save(t, phase="thinking")
            if yes and any(x["kind"] == "file" for x in p["items"]):
                app.db.x("UPDATE conversations SET files_ok=1 WHERE id=?", (cid,))
            if yes and any(x["kind"] == "past" for x in p["items"]):
                self.past_set(cid, 1)
            self.pin[cid] = r["text"]
            self.skip[cid] = {r.get("msg_id")}
            try:
                app.headless().answer(cid, r["text"], {}, r["think"], [], [], False, False, stop, resume=r)
            finally:
                self.pin.pop(cid, None)
                self.skip.pop(cid, None)
                with app.active_lock:
                    if (app.active.get(cid) or {}).get("stop") is stop:
                        app.active.pop(cid, None)
        except Exception as e:  # noqa
            app.log("web_resume_error", err=type(e).__name__)
            if not yes:
                app.loop.post(cid, SAY_NO, [])
        finally:
            self.pend.pop(hid, None)
            if yes:                                           # 여기까지 와서도 안 닫혔으면 목록을 다 돌기 전에 끊긴 것
                self.done(hid, [], "" if stop.is_set() else "하던 중에 멈췄습니다. 이미 보낸 것이 있을 수 있습니다.")

    def done(self, hid, oks: list, why=""):
        """카드 끝 — 처음 부른 것만 적힌다. oks: 목록의 일마다 됐나."""
        ok = bool(oks) and all(oks)
        text = ("한 것이 없습니다" if not any(oks) else f"{len(oks)}건 중 {sum(oks)}건 했습니다") if oks and not ok else f"{len(oks)}건 했습니다" if ok else (why or "하던 중에 중단하셨습니다. 이미 보낸 것이 있을 수 있습니다.")
        with self.app.db.lock:
            cur = self.app.db.conn.execute("UPDATE hand_actions SET status=?, ok=?, result=?, result_json=?, finished_at=?, seconds=max(0,?-decided_at) WHERE id=? AND status='running'",
                                           ("done" if ok else "failed" if oks or why and not why.startswith("시작하기 전에") else "stopped", int(ok), text, json.dumps({"plain": text, "oks": oks}, ensure_ascii=False), self.now(), self.now(), hid))
            self.app.db.conn.commit()
        with self.app.hands_lock:
            self.app.hands_running.pop(hid, None)
        if cur.rowcount:
            self.app.log("web_ask_done", n=len(oks), ok=int(ok))

    @staticmethod
    def state(row, rj) -> str:
        """카드 위 상태 글 — 실제로 일어난 일로."""
        res, oks = str(row["result"] or ""), rj.get("oks") or []
        if row["status"] == "canceled":
            return "앱이 다시 켜져 닫힘" if res == LOST else "오래 기다려 닫힘" if res == STALE else "날짜가 바뀌어 닫힘" if res.startswith("날짜가 바뀌어") else ""
        if res.startswith("앱이 다시 켜져 이 작업의 결과를 모릅니다"):
            return "결과를 모름"
        if res == NO_ENGINE:
            return "하지 못함"
        if row["kind"] == "web" and row["status"] == "failed":
            return f"{len(oks)}건 중 {sum(oks)}건 함" if any(oks) else "하지 못함" if oks else "하던 중에 멈춤"
        return ""

    def tell(self, resume) -> list:
        """이어서 답할 때 모델에게 보일 앞 걸음들. 닫으셨으면 하지 않았다는 결과를 채운다."""
        out = list(resume["extra"])
        later = self.app.db.one("SELECT 1 FROM messages WHERE conv_id=? AND role='user' AND id>? LIMIT 1", (resume["cid"], max(resume["user_id"], resume.get("msg_id") or 0)))      # 답하던 중에 끼워 넣으신 말씀은 그 답보다 앞에 적힌다
        if later:
            out.insert(0, {"role": "system", "content": f"[앱 안내] 앞 말씀 「{resume['text'][:300]}」 의 답을 여기서 이어서 마칩니다. 그 말씀에만 답하세요."})
        if not resume["yes"]:
            out.append({"role": "assistant", "content": "", "tool_calls": [x["call"] for x in resume["items"]]})
            for x in resume["items"]:
                out.append({"role": "tool", "tool_name": x["fn"], "content": self.app.wrap_tool_text(
                    "안내", "본부장님이 카드를 닫으셔서 하지 않았습니다. 다시 하려 하지 말고, 지금까지 읽은 것만으로 짧게 답을 마치세요.")})
        return out
