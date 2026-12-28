# -*- coding: utf-8 -*-
"""지울 줄 견주기(9판 r13) — 카드를 띄운 줄이 지금도 그 줄인가. 브라우저 없이 도는 규칙만.

표·목록 전부가 칸마다 [글, 칸 이름, 고른 줄인가] 로 온다. 글자 하나라도 다르면 다른 줄이다. 봐주는 것은 저절로 이어서 바뀌는 것을 실제로 본 숫자뿐:
① 시간: 「12:33」 「12분 33초」 「12초 전」 — 볼 때마다 그 사이 흐른 시간만큼만 바뀐 것.
② 세는 수: 바로 앞 말(또는 칸 이름)이 재고·조회 같은 말이고, 비슷한 폭으로 여러 번 바뀐 것.
이어지지 않으면(거꾸로 감 · 조회 수가 줄어듦 · 훌쩍 뜀 · 줄이 없어졌다 나타남) 그 자리에 다른 줄이 온 것으로 보고 새 카드.
버튼에 실린 번호도 줄에 적힌 번호도 근거로 쓰지 않는다."""
import json
import re

SLACK = 10          # 표를 몇 초마다 다시 그려 시간이 한꺼번에 뛰는 몫(초)
UNIT = {"일": 86400, "시간": 3600, "분": 60, "초": 1, "h": 3600, "m": 60, "s": 1}
TALLY = r"(?:현재|실시간)?\s*(?:재고|조회|방문|방문자|접속|접속자|클릭|노출|재생|시청|시청자|좋아요|찜|stock|views?|hits?|online)\s*수?"      # 버튼이 든 줄에서만 쓴다
TALLY_BEFORE = re.compile(r"(?:^|[\s(\[·|/,])" + TALLY + r"\s*[:：]?\s*$", re.I)
TALLY_CELL = re.compile(TALLY + r"\s*[:：]?", re.I)
TALLY_AFTER = re.compile(r"\s*(?:개|회)?(?=$|[\s)\]·|/,.])(?!\s*(?:원|만|천|억|달러|%|[$₩€]))")      # 금액·번호가 이어지면 세는 수가 아님
TOKEN = re.compile(r"""
  (?P<clock>(?<![\d:.\-/A-Za-z])\d{1,3}:[0-5]\d(?::[0-5]\d)?(?![\d:\-/A-Za-z]))
 |(?P<just>방금\s*전)
 |(?P<span>(?<![\d.,:\-/A-Za-z])(?:\d{1,4}\s*일\s*)?(?:\d{1,4}\s*시간\s*)?(?:\d{1,4}\s*분(?!의)\s*)?(?:\d{1,5}\s*초)?(?<=[간분초일])(?![가-힣]*\d))
 |(?P<ago>(?<![\d.,:\-/A-Za-z])\d{1,4}\s*(?:s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?)(?=\s+ago\b))
 |(?P<num>\d[\d,]*(?:\.\d+)?)""", re.X | re.I)
PAGE_ID = re.compile(r"(?:#|번호|no\.?|(?<!새)(?<!새 )주문)\s*[:：]?\s*$", re.I)      # 번호: 세는 수가 아님
PAGE_BEFORE = re.compile(r"(?:접속|방문|조회|동시|알림|새\s*\S{0,6}|읽지\s*않은\s*\S*|안\s*읽은\s*\S*|온라인|로그인|매출|대기|실시간|총|전체|누적|오늘\s*\S{0,6}|저장\S*|notifications?|unread|online|visitors?)\s*(?:수|건수)?\s*[:：(]?\s*$", re.I)
PAGE_AFTER = re.compile(r"\s*(?:건|명)(?=$|[\s)\]·|/,.])")
UP, DOWN = re.compile(r"\s*(?:전(?![가-힣])|경과|지남|째|ago\b)"), re.compile(r"\s*(?:후(?![가-힣])|뒤(?![가-힣])|남음|남았|left\b)")
BOTH = re.compile(r"재고|접속|시청|찜|stock|online|방문자", re.I)      # 줄기도 하는 수. 그 밖(조회·방문·좋아요 …)은 늘기만
LEFT = re.compile(r"(?:남은\s*(?:시간)?|마감까지)\s*[:：]?\s*$")


def _secs(kind, s):
    """(초로 고친 값, 눈금)"""
    if kind == "just":
        return 0, 60
    if kind == "clock":
        v = 0
        for x in s.split(":"):
            v = v * 60 + int(x)
        return v, 1
    v, g = 0, 0
    for n, u in re.findall(r"(\d+)\s*(일|시간|분|초|[hms])", s.lower()):
        v, g = v + int(n) * UNIT[u], UNIT[u]
    return v, g


def scan(text, label="", tally="") -> tuple:
    """글에서 저절로 돌 수 있는 숫자만 뺀 글과 그 숫자들. 남은 글자나 번호가 하나라도 다르면 다른 글이다.
    시간은 어디서나. 세는 수는 tally 가 row(버튼이 든 줄: 재고·조회 …)나 far(먼 띠: 「총 57건」 「오늘 매출 1,234,000원」 까지)일 때만."""
    toks, out, at = [], "", 0
    for m in TOKEN.finditer(text):
        k, s, pre, post = m.lastgroup, m.group(), text[:m.start()], text[m.end():]
        if not s.strip() or m.start() < at:
            continue
        tok = None
        if k == "num":
            named = tally and (TALLY_BEFORE.search(pre) or (None if pre.strip() else TALLY_CELL.fullmatch(label.strip())))
            if named and TALLY_AFTER.match(post) and len(s) <= 9 or tally == "far" and not PAGE_ID.search(pre) and not re.match(r"\s*[번호]", post) and (not re.fullmatch(r"\d{4,}", s) or re.match(r"\s*[건명원]", post)) and (PAGE_BEFORE.search(pre) or PAGE_AFTER.match(post) and len(s) <= 6):
                tok = {"kind": "num", "v": float(s.replace(",", "")), "g": 0, "way": 0, "up": bool(named) and not BOTH.search(named.group())}
        elif not (k == "span" and re.fullmatch(r"\d+\s*일\s*", s) and not UP.match(post)):      # 「22일」 은 날짜
            v, g = _secs(k, s)
            way = 1 if k in ("just", "ago") or UP.match(post) else -1 if DOWN.match(post) or LEFT.search(pre) else 0
            tok = {"kind": k, "v": v, "g": g, "way": way, "s": s}
        if tok:
            toks.append(tok)
            out, at = out + text[at:m.start()] + ("#" if k == "num" else "~" + (" 전" if k == "just" else " " if s[-1:].isspace() else "")), m.end()
    return re.sub(r"\s+", " ", out + text[at:]), toks


def ticked(a, b, el, n, far=False, nums=0) -> bool:
    """표 밖의 글 a 가 el 초 뒤 b 가 된 것이 시간이 흐른 것(먼 띠면 세는 수가 여러 번 바뀐 것도)뿐인가. n = 그 자리가 저절로 바뀌는 것을 본 횟수, nums = 그 가운데 세는 수가 바뀐 횟수."""
    (x, p), (y, q) = scan(a, tally="far" if far else ""), scan(b, tally="far" if far else "")
    if x != y or len(p) != len(q):
        return False
    for u, v in zip(p, q):
        d, g, way = v["v"] - u["v"], max(u["g"], v["g"]), u["way"] or v["way"]
        if d and u["kind"] == "num" and nums < 2 or d and u["kind"] != "num" and (g >= 3600 or d * way < 0 or abs(d) > el + SLACK + 3 + (g if g > 1 else 0) or not way and n < 2):
            return False
    return True


def read(x):
    """화면에서 읽은 줄(표 전부) → {raw 글 그대로, key 봐줄 수 있는 숫자만 뺀 글, toks 봐줄 수 있는 숫자들, at 같은 이름 버튼 가운데 차례}"""
    if not x:
        return None
    keys, toks, pics = [], {}, x.get("pics") or []
    for i, (text, label, mine) in enumerate(x["cells"]):
        key, ts = scan(text, label, "row" if mine else "")
        keys.append(key)
        toks.update({f"{i}.{j}": dict(t, mine=mine) for j, t in enumerate(ts)})
    ids = x.get("ids") or []
    raw = json.dumps([[c[0] for c in x["cells"]], ids, pics], ensure_ascii=False)
    return {"raw": raw, "key": [keys, ids, pics], "toks": toks,
            "at": x["at"], "lines": x.get("lines") or 0, "alike": x.get("alike")}


def _grown(a, b) -> bool:
    """b 가 a 그대로인가(봐줄 수 있는 숫자 말고). 표 끝에 줄이 더 붙은 것은 앞의 글이 모두 제자리라 그대로로 친다.
    다만 위에 똑같은 줄이 끼어들어 아래로 밀린 것과 가려지지 않으면(끝에서 견주어도 똑같음) 그대로가 아니다."""
    if len(a["key"][0]) < len(b["key"][0]) and all(q[len(q) - len(p):] == p for p, q in zip([a["key"][0][1:], *a["key"][1:]], b["key"])):
        return False
    return all(p == q[:len(p)] for p, q in zip(a["key"], b["key"])) and a["toks"].keys() <= b["toks"].keys()


class Watch:
    """카드 하나의 줄: 카드 때의 줄과, 만짐 없이 저절로 바뀐 숫자를 이어서 본 것."""

    def __init__(self):
        self.base = self.last = None
        self.t = 0.0
        self.seen = {}                             # 자리 → {n 바뀐 횟수, at 마지막으로 바뀐 때, hold 머문 시간들, steps 바뀐 폭들}
        self.broken, self.gone, self.alike = False, 0, False

    def start(self, row, t):
        """이 줄로 카드를 띄운다. 본 것은 이어 간다."""
        self.base, self.broken = row, False
        self.last, self.t = row, t
        self.alike = self.alike or bool(row and row["alike"])

    def follow(self, old):
        """만짐 없이 이어진 새 카드: 줄이 그대로면(숫자만 바뀜) 앞 카드가 끊김 없이 본 것을 이어받는다."""
        if old.last and self.last and old.last["raw"] == self.last["raw"]:
            self.seen = {k: dict(v, hold=list(v["hold"]), steps=list(v["steps"])) for k, v in old.seen.items()}

    def lost(self):
        """버튼이 화면에서 없어짐. 다시 나타나도 같은 줄인지 알 수 없다(한순간 「불러오는 중」 은 봐줌)."""
        self.gone += 1
        if self.gone >= 2:
            self._break()

    def _break(self):
        self.broken, self.seen = True, {}

    def see(self, row, t):
        a, el = self.last, t - self.t
        self.last, self.t, self.gone = row, t, 0
        if not a or not row:
            return
        if not _grown(a, row):
            return self._break()
        for k, x in a["toks"].items():
            y = row["toks"][k]
            if y["v"] == x["v"]:
                continue
            q = self.seen.get(k) or {"n": 0, "at": None, "hold": [], "steps": []}
            if not (self._num(q, x, y) if x["kind"] == "num" else self._time(q, x, y, t, el)):
                return self._break()
            q["steps"] = (q["steps"] + [y["v"] - x["v"]])[-60:]
            q["n"], q["at"] = q["n"] + 1, t
            self.seen[k] = q

    @staticmethod
    def _num(q, x, y) -> bool:
        """이어서 바뀐 수인가: 늘기만 하는 수가 줄지 않고, 폭이 앞의 것들과 비슷함."""
        d = y["v"] - x["v"]
        ds = [abs(v) for v in q["steps"] + [d]]
        return not (x["up"] and d < 0) and max(ds) <= 3 * min(ds) + 5

    @staticmethod
    def _time(q, x, y, t, el) -> bool:
        """흐른 시간인가: 한쪽으로만 가고, 머문 시간만큼 바뀜."""
        d, g = y["v"] - x["v"], max(x["g"], y["g"])
        way = x["way"] or y["way"] or (q["steps"][0] if q["steps"] else d)
        if g >= 3600 or d * way < 0 or x["way"] * y["way"] < 0:      # 한 시간 눈금은 한 칸이 너무 커서 봐주지 않는다
            return False
        loose = 1.5 + min(el, 3.5) + (g if g > 1 else 0)
        if q["at"] is None:                        # 처음 바뀜: 앞서 얼마나 머물렀는지 모름
            return abs(d) <= el + SLACK + loose
        hold = t - q["at"]
        if el > 4:                                 # 오래 못 본 사이: 다시 그리는 사이만큼 더
            loose += min(max(q["hold"] or [SLACK]), SLACK)
        ok = hold - loose <= abs(d) <= hold + loose
        q["hold"] = (q["hold"] + [hold])[-60:]
        return ok

    def same(self, row, t) -> bool:
        a = self.base
        if not a or not row:
            return a is None and row is None
        if self.broken or not _grown(a, row):
            return False
        return all(self._ok(self.seen.get(k), x, row["toks"][k]) for k, x in a["toks"].items() if x != row["toks"][k])

    def _ok(self, q, x, y) -> bool:
        """카드 뒤 바뀐 숫자를 봐줄 만큼 봤는가(이어졌는지는 see 가 이미 봄)."""
        if not q or x["kind"] == "num" and y["kind"] != "num":
            return False
        if x["kind"] == "num":
            ds = [abs(d) for d in q["steps"]]
            return q["n"] >= 2 and max(ds) <= 2 * min(ds) + 1 and len({d > 0 for d in q["steps"]}) == 1
        way = x["way"] or y["way"]
        if way and not x["mine"]:                 # 「○초 전」: 고른 줄이 아닌 다른 줄
            return True
        if q["n"] < 2 or not q["hold"]:            # 「12:33」 은 예약·접수 시각일 수도 있고, 고른 줄은 바뀐 한 번이 다른 줄로 바뀐 것일 수도 있다
            return False
        clock = sum(z.get("s") == y.get("s") for z in self.last["toks"].values()) > 1      # 줄마다 같은 시각 = 표를 다시 그린 때
        return abs(q["steps"][0]) <= max(q["hold"]) + 3 and (bool(way) or max(q["hold"]) <= (SLACK if clock else 3.5))
