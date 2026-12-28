# -*- coding: utf-8 -*-
"""사용자 메모장(⑮) · 맞춤 파일(⑧) — 앱 코드가 아니라 data 폴더의 「맞춤」 안에만 둔다. 새 판을 바꿔 끼워도 손대지 않는다.

- data/맞춤/메모장.json : 사용자이 고쳐 주신 말. [메모장에 적기] 를 누르시거나 「메모해」 라고 하실 때만 말씀 그대로 적는다(두뇌가 지어 적지 못한다). 화면에서 보고 지우실 수 있다.
- data/맞춤/맞춤.json   : 직접 바꾸신 성격 문장 · 도구 켜고 끄기 · 숫자 설정(방 옮기는 길이 등).
기록(log)에는 몇 줄인지만 남기고 글은 남기지 않는다.
"""
import json
import os
import re
import secrets
import threading
import time

DIR = "맞춤"
WHERE = ("[메모장·새 방] 본부장님이 고쳐 주신 말은 [메모장에 적기] 를 누르시거나 「메모해」 라고 하실 때만 앱이 data/맞춤/메모장.json 에 적는다. 답하기 전과 새 방을 시작할 때 "
         "① 본부장 메모장 ② 인수인계 메모 ③ 차선우 기억 차례로 먼저 읽는다. 방이 바뀌어도 남은 지시는 [본부장 지시 장부] 에, 나누신 말은 [앞 대화 원문] 에 있으니 다시 설명해 달라고 하지 않는다. 끝냄은 앱과 본부장님만 적는다.")
HEAD = "[본부장 메모장 — 본부장님이 고쳐 주신 말. 맨 먼저 읽고 그대로 지킨다. 같은 말씀을 두 번 하시지 않게 한다]"
MAX_LINES, MAX_CHARS = 80, 200
SHOW_ASK, MAX_ASK = 3, 30          # 단추는 셋까지 바로, 나머지는 「외 ○개 더」 로 펼친다

# ---- 적을 말씀 고르기 ----
# 앱은 규칙인지 한 번 시키신 일인지 가르지 않는다. 단서가 보이면 언제나 [메모장에 적기] 단추를 두고, 누르실 때만 적는다. 단추는 아무것도 막지 않는다.
# 저절로 적는 것은 사용자이 「메모해」 라고 하신 말씀뿐이다.
_CUE = re.compile(r"앞으로|(?:다음|이제|지금)부터|다음에[는]?|다음엔|이제는|이젠|항상|언제나|매번|(?<![가-힣])늘(?![가-힣])|절대|무조건|자꾸|제발|지\s*(?:좀\s*)?(?:마|말)(?![가-힣]*(?:음|씀))|이?라고\s*(?:불러|부르|하면|말하면)")
_THIS = re.compile(r"이렇게|그렇게|이런\s*식|그런\s*식|저렇게|그러지|이러지")
# 「메모해」 규칙 — 부탁 꼴을 모으지 않는다. 아는 것은 아래 _ASK 하나뿐이고, 나머지는 모두 안전망이 받는다.
#   ① 말씀 전체가 정확히 「부탁 말 + 끊김 + 글」 이거나 「글 + 끊김(또는 …라고) + 부탁 말」 이면 바로 적는다.
#   한 줄 한도(200자)를 넘으면 쪼개지도 자르지도 않고 까닭만 말한다.
#   ② 「메모」 나 「기억해」 가 든 그 밖의 말씀은 통째로 단추 하나. 부탁 말을 떼려 하지 않으므로 말꼬리만 남는 일도, 표시 없이 지나가는 일도 없다.
_WORD = re.compile(r"메모(?!리|지)|기억\s?해")      # 메모리·메모지는 다른 낱말
_ASK = r"(?:(?:이거|꼭)\s+)*(?:메모\s?해|메모장에\s*(?:적어|써|넣어))(?:\s*(?:줘요?|둬요?|놔요?|주세요|두세요))?"
_FIRST = re.compile(rf"{_ASK}[ \t]*(?:[.!~…,，:：]+|\n)\s*([^\n]+)")
_LAST = re.compile(rf"(?:([^\n]*?(?:[.!~…]|라고))|([^\n]+?)(?:[ \t]*[,，:：]|\n))\s*{_ASK}\s*[.!~]*")
_ONLY = re.compile(rf"{_ASK}\s*[.!~]*")
_HANDLE = re.compile(r"(?:요약|번역|교정|검토|답장|회신|맞춤법)\S*\s*(?:해|좀|부탁|봐)|(?im:^\s*(?:보낸\s*사람|받는\s*사람|제목|발신|수신|from|to|subject)\s*[:：])")
_PASTED = re.compile(r"요약|번역|교정|검토|답장|회신|맞춤법|(?:이거|이\s*(?:글|메일|문자|공지|문서|내용)|아래|다음)[^\n]{0,12}(?:봐|읽어|보고|어때|고쳐|다듬|정리)|(?im:^\s*(?:보낸\s*사람|받는\s*사람|제목|발신|수신|from|to|subject)\s*[:：])")


def pasted(t: str) -> bool:
    """여러 줄이면서 남의 글을 다뤄 달라는 말씀인가(인수인계 메모에 표를 달 때)."""
    return "\n" in str(t or "").strip() and bool(_PASTED.search(str(t)))


_SENT = re.compile(r"(?<=[.!?~…])\s+|\n+")


def clean(t: str) -> str:
    return re.sub(r"\s+", " ", str(t or "")).strip().strip("-·• ").strip()


def key(t: str) -> str:
    return re.sub(r"[\s.!?~…,「」\"'“”]+", "", str(t or "")).lower()


def cue(s: str) -> bool:
    """늘 지키라는 말씀일 수 있는 단서가 있는가(앞으로 · 다음부터 · 항상 · …하지 마 · …할 때 · ○○라고 하면). 뜻은 가르지 않는다."""
    if _CUE.search(s):
        return True
    return any((ord(m.group(1)) - 0xAC00) % 28 == 8 for m in re.finditer(r"([가-힣])\s?(?:때(?:는|마다|엔|에는)?|땐)(?=\s)", s))      # 「이름 부를 때」 — ㄹ 받침 뒤의 「때」


def told(t: str) -> str:
    """① 바로 적을 글(하신 말 그대로), 아니면 ""."""
    t = plain(t)
    m = _FIRST.fullmatch(t) or _LAST.fullmatch(t)
    s = clean(next((x for x in m.groups() if x), "")) if m else ""
    if len(s) > MAX_CHARS or len(s.split()) < 2 or len(key(s)) < 4 or s.endswith("?") or _WORD.search(s) or _HANDLE.search(t):
        return ""
    return s


def with_answer(s: str, prev: str) -> str:
    """「그렇게 하지 마」 처럼 무엇을 두고 하신 말씀인지 없으면 바로 앞 답을 같이 적는다."""
    p = clean(prev)
    return f"{s} (바로 앞 답 「{p[:60]}{'…' if len(p) > 60 else ''}」 를 두고 하신 말씀)" if p and _THIS.search(s) and len(key(s)) < 24 else s if len(s) <= MAX_CHARS else s[:MAX_CHARS - 1] + "…"


def plain(t: str) -> str:
    t = re.sub(r"```.*?(?:```|$)", "\n", str(t or ""), flags=re.S)      # 붙여 넣은 코드 칸은 듣지 않는다
    return "\n".join(" ".join(x.split()) for x in t.split("\n") if x.strip())      # 빈칸이 아주 길어도 느려지지 않게 줄마다 하나로


def asked(t: str) -> bool:
    return bool(_WORD.search(plain(t)))


def read(text: str, prev: str = "", said: str = "") -> tuple:
    """말씀 한 마디 → (바로 적을 말들, 단추를 둘 말들). prev = 바로 앞 답, said = 바로 앞 말씀."""
    t = plain(text)
    w = told(t)
    if w:
        return [with_answer(w, prev)], []
    if _ONLY.fullmatch(t):                   # 「메모해 줘」 뿐 → 바로 앞 말씀(그것도 메모 부탁이면 거기서 적을 글)
        b = plain(said)
        b = told(b) or (" ".join(clean(x) for x in _SENT.split(b) if not _WORD.search(x)) if _WORD.search(b) else clean(b))
        return [], [b] if len(key(b)) >= 2 else []
    if _WORD.search(t):                      # ② 안전망: 말씀을 통째로 하나(길어도 쪼개거나 자르지 않는다 — 한도를 넘는지는 hear 가 본다)
        s = clean(t)
        return [], [s if len(s) > MAX_CHARS else with_answer(s, prev)]
    ask = []
    for s in (clean(x) for x in _SENT.split(t)):      # 단서가 든 문장마다 단추
        if len(key(s)) >= 4 and cue(s):
            s = with_answer(s, prev)
            if s not in ask:
                ask.append(s)
    return [], ask


def write_json(path: str, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + "." + secrets.token_hex(3) + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_json(path: str, bad=None):
    """없으면 None. 깨졌으면 지우지 않고 옆에 「.깨짐-시각」 으로 남긴 뒤 None."""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        try:
            os.replace(path, path + ".깨짐-" + time.strftime("%m%d-%H%M%S"))
        except OSError:
            pass
        if bad:
            bad()
        return None


class Memo:
    pasted = staticmethod(pasted)

    def __init__(self, app, looks_secret):
        self.app, self.looks_secret = app, looks_secret
        self.dir = os.path.join(os.path.abspath(app.cfg["data_dir"]), DIR)
        self.path = os.path.join(self.dir, "메모장.json")
        self.lock = threading.RLock()

    def lines(self) -> list:
        with self.lock:
            o = read_json(self.path, lambda: self.app.log("memo_broken"))
        rows = o.get("줄") if isinstance(o, dict) else None
        return [{"id": str(r["id"]), "text": str(r["글"]), "at": int(r.get("때") or 0)} for r in rows or [] if isinstance(r, dict) and r.get("id") and str(r.get("글") or "").strip()]

    def _save(self, rows):
        write_json(self.path, {"설명": "본부장님이 고쳐 주신 말. 차선우가 답하기 전과 새 방에서 맨 먼저 읽습니다. 지우시려면 앱 설정의 「본부장 메모장」 에서 지우셔도 됩니다.",
                               "줄": [{"id": r["id"], "글": r["text"], "때": r["at"]} for r in rows]})
        self.app.log("memo", n=len(rows))

    @staticmethod
    def too_short(text: str) -> bool:
        return len(clean(text)) < 2

    def may(self, text: str) -> bool:
        """적어도 되는 글인가: 열쇠·비밀번호 꼴이거나(가린 조각만 남은 것도) 크롬 손이 어느 칸에 넣은 값이 들었으면 단추로도, 손으로도 적지 않는다(README 16절)."""
        t = str(text or "")
        return not ("••••" in t or "●●●●" in t or self.app.redact_text(t) != t or self.looks_secret(clean(t)) or self.app.browser.blank(t) != t)

    def add(self, text: str):
        """한 줄 적기. 돌려줌 (줄, 새로 적었나). 두 글자가 안 되거나 적으면 안 되는 글이면 적지 않는다(None)."""
        t = clean(text)[:MAX_CHARS]
        if self.too_short(t) or not self.may(text):
            return None, False
        with self.lock:
            rows = self.lines()
            for r in rows:
                if key(r["text"]) == key(t):
                    return r, False
            r = {"id": secrets.token_hex(4), "text": t, "at": int(time.time())}
            self._save((rows + [r])[-MAX_LINES:])
            return r, True

    def scrub(self, redact):
        """비밀번호 칸에 넣은 값이 메모장이나 인수인계 메모에 이미 적혀 있으면 그 자리를 가린다."""
        try:
            with self.lock:
                rows = self.lines()
                new = [dict(r, text=redact(r["text"])) for r in rows]
                if new != rows:
                    self._save(new)
            d = os.path.join(self.dir, "인수인계")
            for n in os.listdir(d) if os.path.isdir(d) else []:
                p = os.path.join(d, n)
                with open(p, "r", encoding="utf-8", errors="replace", newline="") as f:
                    old = f.read()
                if n.endswith(".md") and redact(old) != old:
                    with open(p + ".새", "w", encoding="utf-8", newline="") as f:
                        f.write(redact(old))
                    os.replace(p + ".새", p)
        except OSError as e:
            self.app.log("memo_scrub_error", err=type(e).__name__)

    def drop(self, rid: str) -> bool:
        with self.lock:
            rows = self.lines()
            left = [r for r in rows if r["id"] != rid]
            if len(left) == len(rows):
                return False
            self._save(left)
            return True

    def hear(self, text: str, prev: str = "", said: str = "") -> list:
        """사용자 말씀 한 마디 → 화면에 붙일 표시들. 「메모해」 는 그 자리에서 적고, 단서가 있는 말씀에는 단추(적힐 글을 곁에)만."""
        out = []
        sure, ask = read(text, prev, said)
        if any(len(s) > MAX_CHARS for s in ask):
            return [{"type": "notice", "text": "길어서 한 줄에 다 못 적습니다. 설정의 본부장 메모장에 나눠 적어 주세요."}]
        for s in sure:
            r, new = self.add(s)
            if r:                           # 이미 적힌 말씀이면 그 줄을 보인다
                out.append({"type": "memo", "id": r["id"], "text": r["text"]})
            else:                 # 「메모해」 라고 하셨는데 적지 않은 것은 말씀드린다
                out.append({"type": "notice", "text": "열쇠·비밀번호처럼 보이거나 크롬 칸에 넣은 값이라 메모장에 적지 않았습니다."})
        have = {key(r["text"]) for r in self.lines()} if ask else set()
        full, ask = ask, [s[:MAX_CHARS] for s in ask if key(s) not in have and self.may(s)]
        out += [{"type": "memo_ask", "text": s} for s in ask[:SHOW_ASK]]
        if ask[SHOW_ASK:]:
            out.append({"type": "memo_more", "texts": ask[SHOW_ASK:MAX_ASK]})
        if ask[MAX_ASK:]:
            out.append({"type": "memo_rest", "n": len(ask) - MAX_ASK})
        if not out and asked(text):         # 메모를 부탁하셨는데 단추도 없으면 까닭을 말씀드린다
            had = [r for r in self.lines() if key(r["text"]) in [key(s) for s in full]]
            out += [{"type": "memo", "id": r["id"], "text": r["text"]} for r in had[:1]] or [{"type": "notice", "text": "열쇠·비밀번호처럼 보이거나 크롬 칸에 넣은 값이라 메모장에 적지 않았습니다." if full else "무엇을 적을지 함께 말씀해 주세요. 예: 메모해: 답은 짧게"}]
        return out

    def block(self, cap: int, est) -> str:
        """두뇌에게 줄 메모장 글(새 것이 먼저 들어가게, cap 안에서)."""
        rows, out, used = self.lines(), [], est(HEAD)
        for r in reversed(rows):
            n = est("- " + r["text"]) + 1
            if used + n > cap:
                break
            out.append("- " + r["text"])
            used += n
        return HEAD + "\n" + "\n".join(reversed(out)) if out else ""

    def markdown(self) -> str:
        return "# 본부장 메모장\n\n" + "\n".join("- " + r["text"] for r in self.lines()) + "\n"


# 맞춤.json 의 「설정」 에 둘 수 있는 숫자(이름 → 가장 작은 값, 가장 큰 값). True/False 는 bool
SETTINGS = {"room.ratio": (0.2, 0.9), "room.auto": bool, "finish.stall_sec": (30, 3600), "finish.max_wakes": (0, 10),
            "generation.repeat_penalty": (0.5, 2.0), "generation.frequency_penalty": (-2.0, 2.0), "generation.presence_penalty": (-2.0, 2.0), "generation.temperature": (0.0, 2.0),
            "generation.top_p": (0.05, 1.0), "generation.top_k": (1, 500)}


def valid(name: str, v):
    lim = SETTINGS.get(name)
    if lim is bool:
        return isinstance(v, bool)
    return bool(lim) and isinstance(v, (int, float)) and not isinstance(v, bool) and lim[0] <= v <= lim[1]


class Custom:
    """사용자이 직접 바꾸신 맞춤. DB 는 지금 쓰는 값이고, 이 파일은 판이 바뀌어도 남는 원본이다."""

    def __init__(self, app, default_persona: str, old_defaults):
        self.app, self.default, self.old = app, default_persona, old_defaults
        self.path = os.path.join(os.path.abspath(app.cfg["data_dir"]), DIR, "맞춤.json")
        self.lock = threading.RLock()

    def _sig(self, o) -> str:
        return json.dumps(o, ensure_ascii=False, sort_keys=True)

    def load(self):
        """앱이 켜질 때: 파일을 손으로 고치셨거나(앱이 마지막에 쓴 것과 다름) 대화 기록 파일에 그 값이 없으면 파일대로. 그 뒤 지금 값으로 맞춰 둔다."""
        app = self.app
        with self.lock:
            o = read_json(self.path, lambda: app.log("custom_broken"))
            if isinstance(o, dict):
                hand = self._sig(o) != app.db.get("custom_sig", "")
                p = o.get("성격")
                p = self.default if p in self.old else p      # 옛 기본 글이 파일에 남아 있어도 새 기본 글로
                if isinstance(p, str) and p.strip() and (hand or app.db.get("persona") in (None, self.default) or app.db.get("persona") in self.old):
                    app.db.set("persona", p[:20000])
                for k, v in (o.get("도구") if isinstance(o.get("도구"), dict) else {}).items():
                    if isinstance(v, bool) and isinstance(k, str) and (hand or not app.db.one("SELECT 1 FROM tool_settings WHERE name=?", (k,))):
                        app.db.x("INSERT INTO tool_settings(name,enabled) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled", (k[:80], int(v)))
                for k, v in (o.get("설정") if isinstance(o.get("설정"), dict) else {}).items():
                    if valid(k, v):
                        self._apply(k, v)
            self.keep()

    def _apply(self, k, v):
        a, b = k.split(".")
        self.app.cfg[a] = dict(self.app.cfg.get(a) or {}, **{b: v})

    def settings(self) -> dict:
        o = read_json(self.path) if os.path.exists(self.path) else None
        s = o.get("설정") if isinstance(o, dict) else None
        return dict(s) if isinstance(s, dict) else {}

    def put(self, name: str, v) -> bool:
        if not valid(name, v):
            return False
        with self.lock:
            self._apply(name, v)
            self.keep({name: v})
        return True

    def keep(self, change: dict | None = None):
        """지금 맞춤을 파일에. 바꾸신 것이 하나도 없으면 파일을 만들지 않는다. 모르는 칸은 그대로 남긴다."""
        app = self.app
        with self.lock:
            o = read_json(self.path) if os.path.exists(self.path) else None
            o = dict(o) if isinstance(o, dict) else {}
            p = app.db.get("persona")
            if p and p != self.default and p not in self.old:
                o["성격"] = p
            else:
                o.pop("성격", None)
            tools = {r["name"]: bool(r["enabled"]) for r in app.db.q("SELECT name, enabled FROM tool_settings ORDER BY name")}
            if tools:
                o["도구"] = tools
            if change:
                o["설정"] = dict(o.get("설정") if isinstance(o.get("설정"), dict) else {}, **change)
            if not any(k in o for k in ("성격", "도구", "설정")) and not os.path.exists(self.path):
                return
            if self._sig(o) != app.db.get("custom_sig", "") or not os.path.exists(self.path):
                write_json(self.path, o)
                app.db.set("custom_sig", self._sig(o))
                app.log("custom_saved", tools=len(tools), persona=int("성격" in o))
