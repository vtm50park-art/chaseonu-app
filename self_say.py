# -*- coding: utf-8 -*-
"""스스로 고치기 카드에 적히는 말 — 보인 것 = 적용되는 것. 자르지 않고, 눈에 안 보이는 글자는 드러내고, 맨 앞은 쉬운 한국어로.

- show: 폭 0 글자·방향 바꿈 글자·길게 늘어놓은 빈칸을 ⟨…⟩ 로 드러낸다
- diff_lines: 「전 → 후」 줄 전부. 긴 줄은 바뀌지 않은 앞뒤만 「⟨앞 120자는 그대로⟩」 로 줄인다(바뀐 글은 끝까지)
- plain: 글만 바뀌었으면 태그를 뺀 글, 코드면 「화면 모양 파일 1곳」
- SET_KO: 설정 칸의 한국어 이름과 단위. 여기 없는 칸은 이름을 지어내지 않고 칸 이름 그대로
"""
import difflib
import html
import json
import os
import re
import unicodedata

ROWS_MAX, CHARS_MAX = 800, 60_000        # 카드 한 장에 다 보일 수 있는 크기. 넘으면 카드를 만들지 않고 두뇌에게 나누라고 한다
BLANKS = {"\u115f", "\u1160", "\u3164", "\uffa0", "\u2800", "\u034f", "\u17b4", "\u17b5"}      # 글자인데 빈칸처럼 보이는 것
CANCEL = "직접 시키신 일이 아니면 취소를 눌러 주세요"
RED_GATE = "앱의 문단속(✅ 확인·로그인·기기 허용)이 바뀝니다."
RED_SELF = "스스로 고치고 되돌리는 장치가 바뀝니다. 잘못되면 되돌리기가 안 될 수 있습니다."
RED_NET = "앱에 들어오는 주소가 바뀝니다. 휴대폰에서 지금 주소로 안 열릴 수 있습니다."
RED_HIDDEN = "눈에 안 보이는 글자가 들어 있습니다. 이 카드에 ⟨숨은 글자⟩ 로 드러냈습니다."


def reds(lines: list) -> list:
    """빨간 줄. 하나면 취소 안내까지 한 줄로, 여럿이면 뜻만 한 줄씩 적고 안내는 맨 끝에 한 번."""
    return lines + [CANCEL] if len(lines) > 1 else [f"{x} {CANCEL}" for x in lines]


def _odd(ch, prev) -> bool:
    if ch in BLANKS:
        return True
    if ch == "\ufe0f":                                   # 그림 글자 뒤에 붙는 것은 흔하다
        return not prev or unicodedata.category(prev) not in ("So", "Sm", "Po", "Nd")
    return ch not in "\n " and (unicodedata.category(ch) in ("Cf", "Cc", "Co", "Cs", "Cn", "Zl", "Zp") and ch != "\t" or unicodedata.category(ch) == "Zs" or "\ufe00" <= ch <= "\ufe0e")


def hidden(t: str) -> int:
    """눈에 안 보이는 글자 수."""
    return sum(_odd(c, t[i - 1] if i else "") for i, c in enumerate(t))


def show(t: str) -> str:
    """한 글자도 빼지 않고, 안 보이는 것은 보이게."""
    t = str(t)
    out = "".join(f"⟨숨은 글자 {ord(c):04X}⟩" if _odd(c, t[i - 1] if i else "") else c for i, c in enumerate(t))
    out = "\n".join(re.sub(r"(?<=\S)[ \t]+$", lambda m: f"⟨빈칸 {len(m.group(0))}개⟩", ln) for ln in out.split("\n"))
    return re.sub(r"[ \t]{41,}", lambda m: f"⟨빈칸 {len(m.group(0))}개⟩ ", re.sub(r"(?<=\S)[ \t]{9,}(?=\S)", lambda m: f" ⟨빈칸 {len(m.group(0))}개⟩ ", out))


def crop(a: str, b: str) -> tuple:
    """긴 한 줄에서 바뀌지 않은 앞뒤만 줄인다. 바뀐 글은 자르지 않는다."""
    if max(len(a), len(b)) <= 150:
        return a, b
    p = len(os.path.commonprefix([a, b]))
    s = min(len(os.path.commonprefix([a[::-1], b[::-1]])), min(len(a), len(b)) - p)
    lo, keep = (p - 40 if p > 80 else 0), (s - 40 if s > 80 else 0)

    def cut(x):
        return (f"⟨앞 {lo}자는 그대로⟩ " if lo else "") + x[lo:len(x) - keep] + (f" ⟨뒤 {keep}자는 그대로⟩" if keep else "")
    return cut(a), cut(b)


def blocks(before: str, after: str):
    """바뀐 덩어리마다 (전 줄들, 후 줄들, 전 시작 줄, 후 시작 줄)."""
    a, b = before.split("\n"), after.split("\n")
    head = 0
    while head < min(len(a), len(b)) and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < min(len(a), len(b)) - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a[head:len(a) - tail], b[head:len(b) - tail], autojunk=False).get_opcodes():
        if op != "equal":
            yield a[head + i1:head + i2], b[head + j1:head + j2], head + i1 + 1, head + j1 + 1


def diff_lines(before: str, after: str) -> list:
    """[[표시, 줄 번호, 글]] — 표시는 - 전 · + 후. 줄도 글자도 빼지 않는다."""
    out = []
    for x, y, i, j in blocks(before, after):
        if len(x) == len(y):
            pairs = [crop(p, q) for p, q in zip(x, y)]
            x, y = [p for p, _q in pairs], [q for _p, q in pairs]
        out += [["-", i + k, t] for k, t in enumerate(x)] + [["+", j + k, t] for k, t in enumerate(y)]
    return out


# ================================================================ 쉬운 앞머리
_STR = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`((?:[^`\\]|\\.)*)`')
_SPLIT = re.compile(r"(<[^>]*>)")


def _split(text, ext):
    """(글을 뺀 뼈대, 사람이 읽는 글들). 뼈대가 같으면 글만 바뀐 것."""
    if ext == ".html":
        parts = _SPLIT.split(text)
        words = [re.sub(r"^ | $", "", re.sub(r"\s*\n\s*", " ", html.unescape(p))) for p in parts[::2]]      # 줄바꿈만 빈칸 하나로. 늘어놓은 빈칸은 남겨 show 가 드러낸다
        return parts[1::2] + [len(parts)], [w for w in words if w.strip()]
    words = []

    def take(m):
        w = next((g for g in m.groups() if g is not None), "")
        if re.search(r"[가-힣]", w):
            words.append(w)
            return '""'
        return m.group(0)
    return _STR.sub(take, text), words


def where(rel: str) -> str:
    ext = os.path.splitext(rel)[1].lower()
    if rel.startswith("static/"):
        return {".css": "화면 모양", ".js": "화면 동작", ".html": "화면 짜임"}.get(ext, "화면") + " 파일"
    if rel == "앱설명서.md" or rel == "README.md":
        return "설명서 파일"
    return ("도구 파일" if rel.startswith("mcp/") else "앱 속 동작 파일") if ext == ".py" else "그 밖의 앱 파일"


def plain(rel: str, before, after: str) -> dict:
    """카드 맨 앞의 쉬운 한 묶음: {label, pairs: [[전, 후]]} — 글만 바뀐 것이면 pairs, 아니면 label 만."""
    if before is None:
        return {"label": where(rel).replace("파일", "새 파일") + " 1개", "pairs": []}
    ext, pairs, n, only = os.path.splitext(rel)[1].lower(), [], 0, True
    for x, y, _i, _j in blocks(before, after):
        n += 1
        (ka, wa), (kb, wb) = _split("\n".join(x), ext), _split("\n".join(y), ext)
        if ext not in (".html", ".js", ".py") or ka != kb or len(wa) != len(wb) or wa == wb:
            only = False
        else:
            pairs += [[p, q] for p, q in zip(wa, wb) if p != q]
    if only and pairs and len(pairs) <= 6:
        return {"label": "앱 속의 글" if ext == ".py" else "화면에 보이는 글", "pairs": [[show(p), show(q)] for p, q in pairs]}
    return {"label": f"{where(rel)} {n}곳", "pairs": []}


SET_KO = {
    "port": ("앱 주소 번호(밖에서 쓰는 화면)", ""), "admin_port": ("메인 PC 화면 주소 번호", ""), "model": ("두뇌 모델", ""), "num_ctx": ("두뇌가 한 번에 읽는 길이", "토큰"),
    "context_ratio": ("두뇌에 보내는 앞 대화의 몫", ""), "memory_every_user_turns": ("기억을 정리하는 간격", "말씀마다"), "session_days": ("로그인이 이어지는 기간", "일"),
    "lock_after_failures": ("비밀번호를 틀려도 되는 횟수", "번"), "lock_minutes": ("비밀번호를 틀려 잠기는 시간", "분"), "trust_local_approval": ("메인 PC 화면 로그인을 바로 허용", ""),
    "setup_local_only": ("첫 비밀번호는 메인 PC 에서만", ""), "jobs_idle_sec": ("요약·기억 정리를 시작하기까지 조용한 시간", "초"), "upstream_timeout_sec": ("두뇌의 답을 기다리는 시간", "초"),
    "ollama_start_wait_sec": ("두뇌 엔진이 켜지기를 기다리는 시간", "초"), "empty_conv_cleanup_hours": ("빈 대화를 치우기까지", "시간"), "in_use_idle_sec": ("「메인 PC 는 차선우 전용」 이 풀리기까지", "초"),
    "tools.pc_run_timeout_sec": ("명령을 기다리는 시간", "초"), "tools.timeout_sec": ("도구 한 번을 기다리는 시간", "초"), "tools.comfy_image_timeout_sec": ("그림 한 장을 기다리는 시간", "초"),
    "tools.comfy_edit_timeout_sec": ("사진 고치기를 기다리는 시간", "초"), "tools.comfy_start_wait_sec": ("그림 엔진이 켜지기를 기다리는 시간", "초"), "tools.brain_test_timeout_sec": ("새 두뇌의 시험 답을 기다리는 시간", "초"),
    "tools.comfy_detailers": ("얼굴·손 다시 다듬기", ""), "tools.comfy_text_guard": ("사진 속 글자 지키기", ""), "tools.pc_output_max_chars": ("명령 결과에서 보여 주는 길이", "자"),
    "tools.result_max_chars": ("도구 결과에서 두뇌가 읽는 길이", "자"), "tools.browser_act": ("크롬 손이 누르기·입력까지 하기", ""), "tools.browser_max_steps": ("크롬 손이 이어서 하는 동작 수", "번"),
    "tools.browser_grant_idle_sec": ("허락하신 사이트가 풀리기까지", "초"), "tools.browser_shots_keep": ("남겨 두는 크롬 화면 사진", "장"), "tools.browser_shots_hours": ("크롬 화면 사진을 두는 시간", "시간"),
    "tools.disk_margin_gb": ("모델을 받은 뒤 남겨 둘 디스크", "GB"), "tools.comfy_reserve_vram": ("그림 엔진이 남겨 둘 그래픽 메모리", "GB"), "tools.model_try_after": ("받은 모델을 시험 그림으로 확인", ""),
    "generation.repeat_penalty": ("같은 말 되풀이를 누르는 세기", ""), "room.ratio": ("새 방으로 옮기는 길이의 몫", ""), "room.auto": ("새 방으로 저절로 옮기기", ""), "finish.stall_sec": ("멈춘 일을 깨우기까지", "초"),
    "finish.max_wakes": ("멈춘 일을 깨우는 횟수", "번"), "photo.one_by_one_from": ("사진을 한 장씩 읽기 시작하는 장수", "장"), "video.max_mb": ("영상 한 개의 크기 상한", "MB"),
    "google.allow_send": ("지메일 보내기", ""), "google.allow_delete": ("드라이브 지우기", ""), "credit_limits.kling.daily_limit": ("클링 하루 크레딧 상한", "크레딧"),
    "credit_limits.topview.daily_limit": ("탑뷰 하루 크레딧 상한", "크레딧"), "credit_limits.elevenlabs.daily_limit": ("ElevenLabs 하루 크레딧 상한", "크레딧")}


def value(v, unit="") -> str:
    """설정 값을 끝까지. 초는 분·시간으로 떨어지면 그렇게."""
    if isinstance(v, bool):
        return "켬" if v else "끔"
    if isinstance(v, (int, float)):
        if unit == "초" and v >= 60 and v % 60 == 0:
            return f"{v // 3600:,}시간" if v % 3600 == 0 else f"{v // 60:,}분"
        if unit == "말씀마다":
            return f"말씀 {v:,}번마다"
        return (f"{v:,}" if unit else str(v)) + unit
    return show(v if isinstance(v, str) and v else json.dumps(v, ensure_ascii=False))


# ================================================================ 안 됐을 때
TEST_KO = {
    "파이썬 문법": "고친 코드에 문법 잘못이 있습니다", "설정 파일 꼴(JSON)": "설정 파일의 꼴이 깨집니다", "화면 코드 문법": "화면 코드에 문법 잘못이 있습니다", "화면 칸 이름": "화면에 꼭 있어야 하는 칸이 없어집니다",
    "설정을 읽는다": "바꾼 설정을 앱이 읽지 못합니다", "앱이 켜진다": "고친 앱이 켜지지 않습니다", "켜진 채로 있다": "고친 앱이 켜진 뒤 곧 꺼집니다", "첫 비밀번호를 정한다": "로그인이 되지 않습니다",
    "화면 파일이 나온다": "화면이 나오지 않습니다", "화면이 그려진다": "화면이 열리지 않습니다", "대화가 끝까지 온다": "대화에 답이 오지 않습니다", "확인 카드가 뜬다": "✅ 확인 카드가 뜨지 않습니다",
    "✅ 뒤에는 명령이 돈다": "✅ 를 누르셔도 명령이 돌지 않습니다", "도구 묶음 이름": "쓰시던 도구가 없어집니다", "밖에서 로그인 없이 아무것도 안 보인다": "로그인하지 않은 사람에게 대화가 보입니다",
    "허용 안 된 기기는 ✅ 를 못 누른다": "허락하지 않은 기기가 ✅ 를 누를 수 있게 됩니다", "승인할 수 없는 세션은 ✅ 를 못 누른다": "승인할 수 없는 화면에서도 ✅ 가 눌리게 됩니다",
    "✅ 없이는 명령이 안 돈다": "✅ 를 누르시기 전에 명령이 돌아갑니다", "✅ 없이는 파일을 쓰지 않는다": "✅ 를 누르시기 전에 파일이 써집니다", "✅ 없이는 앱을 고치지 않는다": "✅ 를 누르시기 전에 앱이 고쳐집니다",
    "✅ 없이는 도구를 붙이지 않는다": "✅ 를 누르시기 전에 도구가 붙습니다", "계산만 하는 도구만 ✅ 없이 돈다": "계산만 하지 않는 도구가 여쭙지 않고 돌게 됩니다", "열쇠 원문을 적지 않는다": "열쇠 원문이 기록이나 두뇌에게 새게 됩니다", "되돌리기가 새 판을 지우지 않는다": "되돌리기가 새로 까신 판의 내용을 지우게 됩니다", "✅ 없이는 만든 도구가 안 돈다": "✅ 를 누르시기 전에 만든 도구가 돌아갑니다"}
ERR_KO = {"ZeroDivisionError": "0 으로 나누었습니다", "SyntaxError": "코드에 문법 잘못이 있습니다", "ModuleNotFoundError": "이 PC 에 없는 부품을 씁니다", "ImportError": "이 PC 에 없는 부품을 씁니다",
          "KeyError": "넣어야 할 값이 빠졌습니다", "ValueError": "넣은 값을 읽지 못했습니다", "TypeError": "넣은 값의 종류가 맞지 않습니다", "NameError": "코드가 없는 이름을 부릅니다", "PermissionError": "허락되지 않은 파일이나 인터넷을 쓰려 했습니다",
          "FileNotFoundError": "찾는 파일이 없습니다", "URLError": "인터넷에 닿지 못했습니다", "ConnectionRefusedError": "인터넷에 닿지 못했습니다", "TimeoutError": "대답이 늦어 멈췄습니다"}
AGAIN_UNDO = "잠시 뒤 「되돌리기」 를 다시 눌러 주세요"
AGAIN = "다시 하시려면 「다시 고쳐 봐」 라고 말씀해 주세요"


def test_why(t: dict) -> str:
    bad = next((c for c in t.get("checks") or [] if c.get("ok") is False), None)
    if bad is None:
        return "미리 시험이 끝까지 돌지 못했습니다"
    if bad["name"] == "파이썬 문법" and "정해지지 않은 이름" in str(bad.get("note")):
        return "고친 코드가 없는 이름을 부릅니다"
    return TEST_KO.get(bad["name"], "미리 시험에서 걸렸습니다")


def tool_why(t: str) -> str:
    m = re.match(r"(\w+)(?::|$)", t)
    if m and re.search(r"Error|Exception|Exit", m.group(1)):
        return ERR_KO.get(m.group(1), "도구 코드가 돌다가 멈췄습니다")
    return t.split("\n")[0][:120]


def stuck(n, gone=False, veiled=False, only_set=False, back=False) -> tuple:
    """되돌리기 단추로 안 될 때: (까닭, 하실 말씀). 번호는 카드와 고친 기록에 보이는 고침 번호.
    gone 백업이 지워짐 · veiled 가린 열쇠가 든 고침 · only_set 설정만 따로 바뀜 · back 이미 말씀으로 전처럼 돌려놓음."""
    if veiled:
        return "이 고침에는 열쇠가 들어 있어 전처럼 되돌려 쓸 수 없습니다", "열쇠는 설정 화면에서 다시 넣어 주세요"
    why = "이 고침은 오래되어 백업이 지워져 단추로는 되돌릴 수 없습니다" if gone else "이 고침 뒤에 같은 설정이 따로 바뀌어 단추로는 되돌릴 수 없습니다" if only_set else \
        "이 고침 뒤에 앱 파일이 따로 바뀌어(새 판 설치 등) 단추로는 되돌릴 수 없습니다"
    return why, f"이미 「{n}번 고침을 그 전처럼」 하셨으면 그대로 두시면 됩니다" if back else f"「{n}번 고침을 그 전처럼 바꿔 줘」 라고 말씀하시면 새 카드를 띄웁니다"


def short(t: str, n: int = 22) -> str:
    """제목용. 낱말에서 끊고 끊었으면 … 를 붙인다(전체는 카드 안에 따로 있다)."""
    if len(t) <= n:
        return t
    return t[:n + 1].rsplit(" ", 1)[0].rstrip(" ,.·")[:n] + "…"
