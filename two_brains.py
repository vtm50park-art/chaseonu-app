#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""16판 두 두뇌 — 뒤에서 하는 잡일만 작은 두뇌에게 맡긴다.

- 큰 두뇌 = config 의 model. 사용자께 보이는 답·생각·계획·코드·도구 부르기는 짧은 인사라도 전부 큰 두뇌다
  (답마다 말투·실력이 달라지지 않게). 자동으로 골라 쓰는 일은 하지 않는다.
- 작은 두뇌 = config 의 brains.small. 맡는 일은 부르는 자리로 정한다: 앞부분 요약·장기 기억(App._complete),
  그림·영상 설명 한 줄(make_image_prompt). 비어 있거나 지금 model 과 같으면 이 파일은 요청에 손대지 않는다.
- 요약·기억은 받아들이기 전에 살핀다(fair). 엉뚱한 답이 쌓아 둔 기억을 덮지 않게.
- 그림 설명은 사용자이 기다리시는 일이라, 작은 두뇌가 이미 메모리에 올라가 있을 때만 맡긴다.
- 작은 두뇌가 안 되면 그 일은 바로 큰 두뇌가 이어서 하고, REST_SEC 동안 작은 두뇌를 쉬게 한다.
- 작은 두뇌를 올리느라 큰 두뇌가 메모리에서 밀려났으면 앱을 다시 켤 때까지 작은 두뇌를 쓰지 않는다.
- 로그에는 사건만(모델 이름·글 없음).
"""
import collections
import datetime
import json
import re
import threading
import time

REST_SEC = 600          # 안 된 작은 두뇌를 쉬게 하는 시간
JOB_WAIT = 300          # 요약·기억: 작은 두뇌를 기다리는 상한(초). 넘으면 큰 두뇌로
LINE_WAIT = 6           # 그림 설명 한 줄: 사용자이 기다리신다. 앞뒤 /api/ps(PS_WAIT 씩)까지 더해 10초를 넘지 않게
PS_WAIT = 2
FILL = 0.78             # 어림이 이 비율을 넘는 글은 작은 두뇌에 보내지 않는다(server 의 hard_budget 과 같은 비율)
_THINK = re.compile(r"<think>.*?(?:</think>|\Z)", re.S)
_CLOSED = re.compile(r"<think>.*?</think>", re.S)
# 목록이 아니라 대꾸인 줄: 「알겠습니다」 「기억을 정리했습니다」
_NOD = re.compile(r"(?:네|예|넵)?(?:본부장님)?(?:(?:기억|요약|대화|내용|목록)[을를은는]?)*(?:모두|잘)?(?:네|예|넵|알겠|정리|요약|기억|확인|반영|완료)(?:습니다|하겠습니다|했습니다|되었습니다|됐습니다|했어요|완료|함|됨)?")
LOSE_MEMORY, LOSE_SUMMARY = 0.4, 0.7    # 작은 두뇌가 한 번에 빼도 되는 옛 줄의 몫(나머지 까닭은 fair)


def same_name(name) -> str:
    """이름 견주기용: 판이 없으면 올라마처럼 :latest."""
    n = str(name or "").strip().lower()
    return n if not n or ":" in n.rsplit("/", 1)[-1] else n + ":latest"


def when(text):
    """올라마 expires_at(소수 아홉 자리) → 초. 못 읽으면 None."""
    m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)$", str(text or ""))
    if not m or m.group(1) < "2000":
        return None
    try:
        return datetime.datetime.fromisoformat(m.group(1) + ("+00:00" if m.group(2) == "Z" else m.group(2))).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _marks(line: str) -> tuple:
    """줄의 (두 글자 묶음, 숫자) — 말끝·띄어쓰기가 달라져도 같은 사실인지 견주려고."""
    out = set()
    for w in re.findall(r"[^\W\d_]+", line.lower()):
        out |= {w[k:k + 2] for k in range(max(1, len(w) - 1))}
    return out, set(re.findall(r"\d+", line))


_BULLET = re.compile(r"(?:[-*+•·‣▪●○◦–—]|\d{1,3}[.)])\s+(?=\S)")
_FENCE = re.compile(r"(?:```|~~~)\w*")
# 목록이 아닌 줄 가운데 걷어도 되는 것: 「기억·요약·목록」 이라고 적은 제목이나 머리말, 「(총 11줄)」 「이상입니다」. 숫자가 든 줄·그 밖의 줄은 사실일 수 있어 걷지 않는다
_NAME = r"[^\d\n]{0,20}(?:기억|요약|목록|정리|내용)[^\d\n]{0,12}"
_TITLE = re.compile(rf"#{{1,6}}\s+{_NAME}|\*\*{_NAME}\*\*:?|\[{_NAME}\]|{_NAME}[:：]|\((?:총|모두|이상|끝)[^)]{{0,12}}\)|이상(?:입니다)?[.!]?|(?:끝|end)[.!]?", re.I)


def tidy(raw: str) -> str:
    """작은 두뇌가 쓴 목록을 「- 」 한 가지 꼴로. 별표·숫자·가운뎃점·긴 줄표 목록과 코드 울타리·제목·맺음말은 겉모양일 뿐이라 고쳐 쓴다.
    그 밖의 맨글이 섞여 있으면 "" — 새 사실이 거기 있을 수 있어 말없이 버리지 않고 큰 두뇌에게 맡긴다."""
    body = _CLOSED.sub("", raw or "")
    if "<think" in body or "</think" in body:
        return ""
    out = []
    for x in (x.strip() for x in body.splitlines()):
        m = _BULLET.match(x)
        if m:
            out.append("- " + x[m.end():])
        elif x and not _FENCE.fullmatch(x) and not _TITLE.fullmatch(x) and not _NOD.fullmatch(re.sub(r"[\W_]+", "", x)):
            return ""
    return "\n".join(out)


def fair(raw: str, new: str, old: str, lose: float) -> bool:
    """작은 두뇌의 요약·기억을 받아들여도 되나. raw = 두뇌가 쓴 그대로, new = 저장할 꼴로 다듬은 글, old = 지금 저장된 글.
    ① 생각 글이 닫히지 않았으면 아니다  ② 목록이 아니거나(tidy 가 다듬지 못함), 글자 없는 줄·대꾸가 있으면 아니다
    ③ 옛 줄 가운데 새 글 어디에도 남지 않은 것이 lose 몫(적어도 한 줄은 봐 준다)을 넘으면 아니다.
    줄 수로 재지 않는 까닭: 같은 사실 스무 줄을 한 줄로 줄인 것은 잘한 일이고, 서로 다른 사실 스무 줄이 한 줄이 된 것은 잃은 것이다.
    기억 0.4 = 30줄이 차 있으면 오래된 것부터 빼라고 시키므로 한 번에 열두 줄까지. 요약 0.7 = 10줄 안으로 다시 합치라고 시키므로 더 넉넉히.
    한 줄 = 하나뿐인 기억을 사용자이 바꿔 말씀하신 경우. 잘못 막아도 큰 두뇌가 그 일을 하므로 잃는 것은 없다."""
    lines = tidy(raw).splitlines()
    if not lines or not new.strip():
        return False
    for x in lines:
        t = re.sub(r"[\W_]+", "", x)
        if len(t) < 2 or _NOD.fullmatch(t):
            return False
    olds = [_marks(x) for x in dict.fromkeys(x.strip() for x in old.splitlines()) if re.search(r"\w", x)]
    words, nums = _marks(new)
    seen = collections.Counter(g for ws, _n in olds for g in ws)
    often = {g for g, n in seen.items() if n > max(2, len(olds) * 0.2)}     # 「사용자은 … 좋아하신다」 처럼 줄마다 있는 말로는 가르지 않는다
    lost = 0
    for ws, ns in olds:
        own = ws - often or ws
        lost += bool(own) and len(own & words) * 2 < len(own) or len(ns & nums) * 2 < len(ns)
    return lost <= max(1, len(olds) * lose)


class Brains:
    def __init__(self, app, est):
        self.app, self.est = app, est
        self.lock = threading.Lock()
        self.rest_until = 0.0       # 이때까지 쉼(time.monotonic)
        self.off = False            # 큰 두뇌를 밀어냈다 — 켜 있는 동안 안 씀

    # ---------------- 설정 ----------------
    def conf(self) -> dict:
        b = self.app.cfg.get("brains")
        return b if isinstance(b, dict) else {}

    def small(self) -> str:
        """맡길 작은 두뇌의 이름. 없거나, 큰 두뇌와 같거나, 이번에 끈 상태면 빈 글."""
        s = self.conf().get("small")
        s = s.strip() if isinstance(s, str) else ""
        return "" if self.off or same_name(s) == same_name(self.app.cfg["model"]) else s

    def small_ctx(self) -> int:
        v = self.conf().get("small_num_ctx")
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= v < 1e9
        return int(v) if ok else int(self.app.cfg["num_ctx"])

    def job_ctx(self) -> int:
        """요약 입력 크기의 기준. 작은 두뇌가 쉬는 동안에도 둘 중 작은 값 — 도중에 어느 쪽으로 넘어가도 들어간다."""
        big = int(self.app.cfg["num_ctx"])
        return min(big, self.small_ctx()) if self.small() else big

    # ---------------- 요청 고치기 (small 이 비면 그대로) ----------------
    def put(self, body: dict, small: str) -> dict:
        if small:
            body["model"] = small
            body["options"] = dict(body["options"], num_ctx=self.small_ctx())
        return body

    @staticmethod
    def wait(small: str, usual: float, most: float) -> float:
        return min(usual, most) if small else usual

    # ---------------- 맡기기 ----------------
    def run(self, ask, texts, given_up=(), cut=lambda: False, good=None, warm=False):
        """ask(작은 두뇌 이름 | "") 를 부른다. 작은 두뇌가 안 되면 ask("") 로 끝까지.
        good(글) = 받아들일 글(다듬은 것), 빈 글이면 실패다. warm 이면 작은 두뇌가 이미 올라가 있을 때만 맡긴다(처음 읽는 시간을 기다리지 않게).
        given_up = 사용자 말씀에 양보할 때 나는 예외, cut() = 지금 양보해야 하는지 — 둘 다 실패로 치지 않고 그대로 넘긴다."""
        small = self.small()
        if not small or time.monotonic() < self.rest_until or sum(self.est(t) + 8 for t in texts) > self.small_ctx() * FILL:
            return ask("")
        big = str(self.app.cfg["model"])
        before = self.loaded()
        if warm and same_name(small) not in (before or {}):
            return ask("")
        try:
            out = ask(small)
            if not _THINK.sub("", out or "").strip():
                why = "empty"
            else:
                kept = out if good is None else good(out)
                if kept:
                    return kept
                why = "odd"
        except given_up:
            raise
        except Exception as e:  # noqa
            if cut():
                raise
            why = type(e).__name__
        finally:
            self.check(big, before)         # 큰 두뇌를 다시 부르기 전에 본다
        self.rest_until = time.monotonic() + REST_SEC
        self.app.log("small_brain_rest", err=why, sec=REST_SEC)
        return ask("")

    # ---------------- 밀어내기 살피기 ----------------
    def loaded(self):
        """올라가 있는 모델 {이름: 스스로 내려갈 시각 | None}. 못 보면 None."""
        conn = None
        try:
            conn = self.app.upstream_conn()
            conn.timeout = PS_WAIT
            conn.request("GET", self.app.up_base + "/api/ps")
            r = conn.getresponse()
            raw = r.read(1 << 20)
            if r.status != 200:
                return None
            return {same_name(m.get("name") or m.get("model")): when(m.get("expires_at")) for m in json.loads(raw.decode("utf-8"))["models"]}
        except Exception:  # noqa
            return None
        finally:
            if conn is not None:
                conn.close()

    def check(self, big: str, before):
        """전에 있던 큰 두뇌가 사라졌으면 끈다. 오래 안 써 스스로 내려갔거나 두뇌를 바꾸는 중에 내린 것은 밀려난 것이 아니다."""
        key = same_name(big)
        if self.off or not before or key not in before:
            return
        after = self.loaded()
        if after is None or key in after or (before[key] is not None and time.time() >= before[key] - 1):
            return
        try:
            if str(self.app.cfg["model"]) != big or self.app.db.one("SELECT 1 FROM hand_actions WHERE fn='brain_model' AND status='running' LIMIT 1"):
                return
        except Exception:  # noqa
            return
        with self.lock:
            if self.off:
                return
            self.off = True
        self.app.log("small_brain_off", why="big_unloaded")
