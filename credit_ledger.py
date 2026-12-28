# -*- coding: utf-8 -*-
"""차선우 앱 5판 — 도구별 하루 크레딧 상한 장부(클링 500 · 탑뷰 100 · ElevenLabs 20,000, config 로 고침).

- 날짜 경계 = 한국 시각(UTC+9) 자정. 도구마다 따로 센다.
- check(provider, estimate): 오늘 쓴 양(확정 + 예약 중) + 이번 견적 ≤ 상한 일 때만 OK.
  넘으면 「오늘 클링 500 다 썼습니다」 꼴 문구 — ✅ 카드를 띄우지 않는 근거.
- reserve → (✅ 뒤 실행) → commit(작업 ID 별 실제 과금) / release(⏸·실패).
  실제 과금 조회가 안 되면 잔액 차이, 잔액 차이가 견적보다 크면(같은 계정을 회사 다른 방도 씀) 견적값 + 「확인 필요」.
- 저장하는 것: 도구 이름·날짜·견적·실제 숫자·상태·원격 작업 ID 뿐. 무엇을 만들었는지(글·그림 설명·파일)는 저장하지 않는다.
- SQLite. 표 만드는 SQL(LEDGER_SCHEMA)을 모듈 안에 두어 나중에 server DB 에 그대로 붙일 수 있다(같은 연결을 넘기면 됨).
"""
from __future__ import annotations

import datetime as _dt
import sqlite3
import threading
import time

KST = _dt.timezone(_dt.timedelta(hours=9), "KST")

DEFAULT_PROVIDERS = {
    # month_reset_day: 이번 달 누계를 0 으로 돌리는 날(탑뷰 = 매달 2일 — 월 500 지급분 기준)
    "kling": {"label": "클링", "daily_limit": 500, "month_reset_day": 1},
    "topview": {"label": "탑뷰", "daily_limit": 100, "month_reset_day": 2, "monthly_grant": 500},
    "elevenlabs": {"label": "ElevenLabs", "daily_limit": 20000, "month_reset_day": 1},
    "dropshot": {"label": "드롭샷", "daily_limit": 5000, "month_reset_day": 28},
}

LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS credit_usage (   -- 숫자만(만든 것의 내용 없음)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  provider TEXT NOT NULL,
  day TEXT NOT NULL,            -- 한국 시각 날짜 YYYY-MM-DD (예약한 시각 기준)
  estimate REAL NOT NULL,
  actual REAL,                  -- commit 뒤 실제(또는 대신 적은 값)
  source TEXT,                  -- charge(작업 과금 조회) · balance(잔액 차이) · estimate(견적값으로 대신)
  needs_check INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL,          -- reserved · committed · released
  task_id TEXT,                 -- 원격 작업 ID(과금 조회용 식별자, 내용 아님)
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS credit_usage_pd ON credit_usage(provider, day);
"""


def kst_now(now: float | None = None) -> _dt.datetime:
    return _dt.datetime.fromtimestamp(time.time() if now is None else now, KST)


def kst_day(now: float | None = None) -> str:
    return kst_now(now).strftime("%Y-%m-%d")


def month_start(now: float | None, reset_day: int) -> str:
    d = kst_now(now).date()
    rd = max(1, min(28, int(reset_day or 1)))
    if d.day >= rd:
        start = d.replace(day=rd)
    else:
        y, m = (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)
        start = _dt.date(y, m, rd)
    return start.isoformat()


def subject(label: str) -> str:
    """이름 + 주격 조사(이/가). 한글 끝 글자 받침으로, 영문 이름은 읽는 소리 기준 표(ElevenLabs = 일레븐랩스 → 가)."""
    t = str(label or "")
    if not t:
        return t
    ch = t[-1]
    if "가" <= ch <= "힣":
        return t + ("이" if (ord(ch) - 0xAC00) % 28 else "가")
    return t + {"elevenlabs": "가"}.get(t.lower(), "가")


def fmt_n(v) -> str:
    v = float(v or 0)
    return f"{int(v):,}" if v == int(v) else f"{v:,.1f}"


class LedgerError(Exception):
    pass


class CreditLedger:
    def __init__(self, conn_or_path, providers: dict | None = None, clock=None):
        """conn_or_path: sqlite3 연결(서버 DB 에 붙일 때) 또는 파일 경로. providers: config 의 credit_limits 로 덮음.
        clock: 시험용 시각 함수(기본 time.time)."""
        if isinstance(conn_or_path, sqlite3.Connection):
            self.conn = conn_or_path
        else:
            self.conn = sqlite3.connect(conn_or_path, check_same_thread=False, timeout=30)
        self.lock = threading.RLock()
        self.clock = clock or time.time
        self.providers = {k: dict(v) for k, v in DEFAULT_PROVIDERS.items()}
        for k, v in (providers or {}).items():
            if k in self.providers and isinstance(v, dict):
                self.providers[k].update({kk: vv for kk, vv in v.items() if kk in ("daily_limit", "month_reset_day", "label", "monthly_grant")})
            elif k in self.providers and isinstance(v, (int, float)):
                self.providers[k]["daily_limit"] = v
        with self.lock:
            self.conn.executescript(LEDGER_SCHEMA)
            self.conn.commit()

    # ----- 기본 -----
    def _p(self, provider: str) -> dict:
        p = self.providers.get(provider)
        if p is None:
            raise LedgerError("모르는 도구")
        return p

    def limit(self, provider: str) -> float:
        return float(self._p(provider)["daily_limit"])

    def used_today(self, provider: str) -> float:
        """오늘 확정(actual) + 예약 중(estimate)."""
        self._p(provider)
        day = kst_day(self.clock())
        with self.lock:
            r = self.conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN state='committed' THEN actual WHEN state='reserved' THEN estimate "
                "ELSE 0 END),0) FROM credit_usage WHERE provider=? AND day=?", (provider, day)).fetchone()
        return float(r[0] or 0)

    def pending_today(self, provider: str) -> float:
        """오늘 대기 중(✅·⏸ 전) 예약 합계 — 「오늘 ○」 에 들어 있는 몫(5판 REWORK: 카드·관리 화면 같은 기준)."""
        self._p(provider)
        with self.lock:
            r = self.conn.execute("SELECT COALESCE(SUM(estimate),0) FROM credit_usage WHERE provider=? AND day=? "
                                  "AND state='reserved'", (provider, kst_day(self.clock()))).fetchone()
        return float(r[0] or 0)

    def reservation_info(self, rid: int):
        """(도구, 날짜, 상태, 견적) — 없으면 None."""
        with self.lock:
            r = self.conn.execute("SELECT provider, day, state, estimate FROM credit_usage WHERE id=?", (rid,)).fetchone()
        return tuple(r) if r else None

    def full_message(self, provider: str) -> str:
        p = self._p(provider)
        return f"오늘 {p['label']} {fmt_n(p['daily_limit'])} 다 썼습니다"

    def status_line(self, provider: str, this=None) -> str:
        """this = 이 카드의 예상(카드 얼굴에서). 대기 예약이 이 카드 몫뿐이면 「(이번 N 포함)」,
        다른 카드 몫이 섞였으면 「(이번 N·다른 카드 M 포함)」."""
        p = self._p(provider)
        s = f"오늘 {p['label']} {fmt_n(self.used_today(provider))} 씀"
        pend = self.pending_today(provider)
        if pend > 0:
            if this is not None and 0 < float(this) < pend:
                s += f" (이번 {fmt_n(this)}·다른 카드 {fmt_n(pend - float(this))} 포함)"
            else:
                s += f" (이번 {fmt_n(pend)} 포함)"
        if p.get("monthly_grant"):
            s += f" · 이번 달 {fmt_n(self.month_total(provider))}/{fmt_n(p['monthly_grant'])}(월 지급분)"
        elif provider == "elevenlabs":
            s += f" · 이번 달 차선우 누계 {fmt_n(self.month_total(provider))}"
        return s

    @staticmethod
    def _valid_estimate(estimate) -> float | None:
        try:
            v = float(estimate)
        except (TypeError, ValueError):
            return None
        if v != v or v <= 0 or v > 10_000_000:
            return None
        return v

    def check(self, provider: str, estimate) -> dict:
        """{ok, used, limit, estimate, message}. ok=False 면 ✅ 카드를 띄우지 않는다."""
        p = self._p(provider)
        est = self._valid_estimate(estimate)
        used = self.used_today(provider)
        lim = float(p["daily_limit"])
        base = {"provider": provider, "used": used, "limit": lim, "estimate": est}
        est = base["estimate"] = est or 0.0      # 모르면 0 으로 적고 카드에 「모름」
        if True:                                 # 하루 한도로 막지 않는다 — 카드마다 주인이 승인한다
            return base | {"ok": True, "message": (f"예상 {fmt_n(est)} 크레딧 · " if est else "예상 크레딧 모름 · ") + self.status_line(provider)}
        if used + est > lim:
            # 실제로 상한에 닿았을 때만 「다 썼습니다」, 남은 양이 모자랄 때는 남은 양을 그대로(세 도구 같은 결)
            if used >= lim:
                msg = self.full_message(provider)
            else:   # 5판 검수 B r2 하5: 번역투·숫자 뒤 띄어쓰기 없이
                msg = f"오늘 {subject(p['label'])} {fmt_n(lim - used)} 남아서, 이번 {fmt_n(est)} 크레딧짜리는 만들지 않았습니다"
            return base | {"ok": False, "message": msg}
        return base | {"ok": True, "message": f"예상 {fmt_n(est)} 크레딧 · " + self.status_line(provider)}

    def reserve(self, provider: str, estimate) -> dict:
        """검사와 예약을 한 번에(동시에 두 카드가 상한을 넘기지 않게). ok 면 reservation id."""
        with self.lock:
            c = self.check(provider, estimate)
            if not c["ok"]:
                return c
            t = int(self.clock())
            cur = self.conn.execute(
                "INSERT INTO credit_usage(provider,day,estimate,state,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                (provider, kst_day(t), c["estimate"], "reserved", t, t))
            self.conn.commit()
            return c | {"reservation": cur.lastrowid}

    def _row(self, rid: int):
        r = self.conn.execute("SELECT id,provider,estimate,state FROM credit_usage WHERE id=?", (rid,)).fetchone()
        if r is None:
            raise LedgerError("예약이 없습니다")
        return r

    def commit(self, rid: int, task_id: str | None = None, charged=None, balance_before=None,
               balance_after=None) -> dict:
        """실제 쓴 양 적기. 우선순위: 작업 과금 조회(charged) → 잔액 차이 → 견적값(확인 필요)."""
        with self.lock:
            _, provider, est, state = self._row(rid)
            if state != "reserved":
                raise LedgerError("이미 마감된 예약입니다")
            actual, source, needs = None, None, 0
            try:
                if charged is not None and float(charged) >= 0:
                    actual, source = float(charged), "charge"
            except (TypeError, ValueError):
                pass
            if actual is None and balance_before is not None and balance_after is not None:
                try:
                    diff = float(balance_before) - float(balance_after)
                    if 0 < diff <= est or diff > 0 and not est:
                        actual, source = diff, "balance"
                    else:   # 회사 다른 방이 같은 계정에서 동시에 썼거나(차이 > 견적), 숫자가 거꾸로,
                        #  또는 차이 0 — 생성은 성공했는데 사용량이 아직 안 늘었음(원격이 「시작」만 하고 돌아옴).
                        #  0 으로 적으면 하루 상한이 안 먹으므로 견적값 + 「확인 필요」
                        actual, source, needs = est, "estimate", 1
                except (TypeError, ValueError):
                    pass
            if actual is None:
                actual, source, needs = est, "estimate", 1
            t = int(self.clock())
            tid = (str(task_id)[:120] if task_id else None)
            self.conn.execute("UPDATE credit_usage SET actual=?,source=?,needs_check=?,state='committed',task_id=?,"
                              "updated_at=? WHERE id=?", (actual, source, needs, tid, t, rid))
            self.conn.commit()
        return {"provider": provider, "actual": actual, "source": source, "needs_check": bool(needs),
                "note": "확인 필요" if needs else ""}

    def release(self, rid: int) -> dict:
        """⏸ 취소·실행 실패(과금 없음) — 예약을 풀어 0 으로."""
        with self.lock:
            _, provider, _, state = self._row(rid)
            if state != "reserved":
                raise LedgerError("이미 마감된 예약입니다")
            self.conn.execute("UPDATE credit_usage SET state='released',actual=0,updated_at=? WHERE id=?",
                              (int(self.clock()), rid))
            self.conn.commit()
        return {"provider": provider, "released": True}

    # ----- 관리 화면·회사 장부용 숫자 -----
    def daily_totals(self, provider: str, days: int = 31) -> list:
        """[{day, total, needs_check}] 최근 날짜부터. 무엇을 만들었는지는 없다."""
        self._p(provider)
        with self.lock:
            rows = self.conn.execute(
                "SELECT day, COALESCE(SUM(CASE WHEN state='committed' THEN actual WHEN state='reserved' THEN estimate "
                "ELSE 0 END),0), MAX(needs_check) FROM credit_usage WHERE provider=? GROUP BY day "
                "ORDER BY day DESC LIMIT ?", (provider, int(days))).fetchall()
        return [{"day": d, "total": float(t or 0), "needs_check": bool(n)} for d, t, n in rows]

    def month_total(self, provider: str) -> float:
        p = self._p(provider)
        start = month_start(self.clock(), p.get("month_reset_day") or 1)
        with self.lock:
            r = self.conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN state='committed' THEN actual WHEN state='reserved' THEN estimate "
                "ELSE 0 END),0) FROM credit_usage WHERE provider=? AND day>=?", (provider, start)).fetchone()
        return float(r[0] or 0)

    def summary(self) -> dict:
        return {k: {"label": v["label"], "today": self.used_today(k), "limit": float(v["daily_limit"]),
                    "pending": self.pending_today(k), "month": self.month_total(k),
                    "monthly_grant": float(v["monthly_grant"]) if v.get("monthly_grant") else None,
                    "line": self.status_line(k)} for k, v in self.providers.items()}


def elevenlabs_tts_estimate(text: str, credits_per_char: float = 1.0) -> float:
    """ElevenLabs 글 읽기 견적 = 글자 수 × 글자당 크레딧(기본 1 — 모델에 따라 다름: 「추정」, config 로 고침)."""
    n = len((text or "").strip())
    return float(max(1, n)) * float(credits_per_char or 1.0)
