#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""끊겨도 이어 받는 내려받기(본체 하나 — comfy_hands 의 「모델 받기」와 model_ops 의 그림 엔진 받기가 같이 쓴다).

- 받는 동안 <파일>.part 에 쓰고 옆에 <파일>.part.json(전체 크기·ETag·지문·주소 지문)을 둔다. 주소 원문·열쇠는 적지 않는다.
- 연결이 끊기면 .part 를 두고 기다렸다가(2·4·8…최대 60초) Range 로 이어 받는다. 강한 ETag(없으면 Last-Modified)를 If-Range 로 보내고,
  답의 크기·표시가 다르거나 없으면(파일이 바뀌었을 수 있음) 처음부터. 지문도 표시도 없는 곳은 이어 받지 않는다 — 옛 앞부분과 새 뒷부분이 섞이지 않게.
- 새로 받은 양이 늘면 실패 횟수를 0 으로 되돌린다 → 느린 인터넷에서 몇 번을 끊겨도 앞으로 가는 한 멈추지 않는다.
- 받을 곳이 여럿이면 한 곳이 2번 막힐 때 다음 곳으로(그때까지 받은 것은 두고, 다음 곳 것은 따로 .alt.part 에). 넘어갈지는
  may_switch 하나가 정한다: 허깅페이스는 어떤 이유로 막혔든 「동의가 필요 없는 모델」임이 확인된 때만, 그 밖의 곳은 401·403 이 아닐 때만 — 배포자가 동의를 요구한 모델을 다른 곳의 사본으로 받는 길은 만들지 않는다(안내하고 끝).
- 이미 있는 파일은 덮지 않는다(받는 사이 생긴 것도 이름을 바꾸기 직전에 다시 본다).
- 시작 전 남은 공간 확인 · 끝난 뒤 크기와 sha256 대조(지문을 아는 경우). 다르면 그 파일은 쓰지 않고 지운다.
- 중단을 누르면 .part 를 지운다. 그 밖의 실패는 .part 를 남겨 다음에 이어 받는다.
"""
from __future__ import annotations

import collections
import errno
import hashlib
import http.client
import json
import os
import re
import shutil
import threading
import time
import urllib.parse

GB = 1024 ** 3
SHA_RX = re.compile(r"^[0-9a-f]{64}$")


def gb(n) -> str:
    n = float(n or 0)
    return f"{n / GB:.1f}GB" if n >= GB / 10 else f"{n / 1048576:.1f}MB"


class FetchStop(Exception):
    """받기를 끝내는 이유. code: cancelled·disk·too_big·addr·name·exists·http·broken·hash·file·redirect"""

    def __init__(self, code: str, msg: str = "", **extra):
        super().__init__(msg or code)
        self.code, self.msg, self.extra = code, msg or code, extra


class _Retry(Exception):
    def __init__(self, why, wait=None, count=True):
        super().__init__(why)
        self.wait, self.count = wait, count


class _Denied(Exception):
    def __init__(self, err, gated):
        super().__init__("denied")
        self.err, self.gated = err, gated


class _Gone(Exception):
    def __init__(self, status):
        super().__init__(str(status))
        self.status = status


class _HashBad(Exception):
    pass


def key_hash(k: str) -> str:
    return hashlib.sha256(str(k or "").encode("utf-8")).hexdigest()[:24]


def free_bytes(folder: str) -> int:
    d = os.path.abspath(folder)
    while not os.path.isdir(d) and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return shutil.disk_usage(d).free


def part_bytes(folder: str, url_key: str) -> int:
    """같은 주소에서 받다 만 것이 이 폴더에 있으면 그 크기(이어 받을 때 다시 쓰지 않는 자리)."""
    keyh = key_hash(url_key)
    try:
        for n in os.listdir(folder):
            if n.endswith(".part.json") and not n.endswith(".alt.part.json"):
                with open(os.path.join(folder, n), encoding="utf-8") as f:
                    if json.load(f).get("key") == keyh:
                        return os.path.getsize(os.path.join(folder, n[:-5]))
    except (OSError, ValueError, AttributeError):
        pass
    return 0


def replace_file(src: str, dst: str):
    """바꿔치기(윈도우에서 백신이 잠깐 잡고 있으면 몇 번 더)."""
    for i in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == 7:
                raise
            time.sleep(0.5 * (i + 1))


def rename_new(src: str, dst: str):
    """이름 바꾸기 — 대상이 이미 있으면 덮지 않고 FileExistsError."""
    for i in range(8):
        try:
            if os.name == "nt":
                os.rename(src, dst)              # 윈도우는 대상이 있으면 스스로 거부한다
                return
            try:
                os.link(src, dst)
            except FileExistsError:
                raise
            except OSError:                      # 하드 링크가 안 되는 디스크
                if os.path.lexists(dst):
                    raise FileExistsError(dst)
                os.rename(src, dst)
                return
            os.remove(src)
            return
        except PermissionError:
            if i == 7:
                raise
            time.sleep(0.5 * (i + 1))


def sha256_file(path: str, cancelled=None, tick=None) -> str:
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while True:
            if cancelled is not None and cancelled.is_set():
                raise FetchStop("cancelled")
            b = f.read(4 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)
            n += len(b)
            if tick:
                tick(n)


class ModelFetch:
    """connect(url) → (urlsplit 결과, http 연결) — 주소 규칙(https 만·내부망 거부) 검사는 여기서 하고, 막히면 blocked_exc 를 던진다.
    headers(src, u) → (머리글 dict, 열쇠를 보냈는지) · denied(status, 응답, src, 열쇠를 보냈는지) → (올릴 오류, 동의 필요인지)"""

    def __init__(self, connect, blocked_exc, headers=None, denied=None, max_bytes=None, retry_wait=2.0, tries=20,
                 margin_bytes=2 * GB, stall_sec=7200.0, name_of=None, sha_origin=None, public=None, page=None):
        self.connect, self.blocked_exc = connect, blocked_exc
        self.headers = headers or (lambda src, u: ({}, False))
        self.denied = denied
        self.max_bytes, self.retry_wait, self.tries = max_bytes, float(retry_wait), max(1, int(tries))
        self.margin, self.stall = int(margin_bytes), float(stall_sec)
        self.name_of = name_of
        self.page = page      # page(첫 바이트, 응답, 마지막 주소, src, 열쇠를 보냈나) → 모델 대신 웹 화면이 왔으면 올릴 오류, 아니면 None
        self.public = public or (lambda src: None)      # 저장소 정보: True 동의 필요 없음 · False 동의 필요(또는 비공개) · None 모름
        self.sha_origin = sha_origin or (lambda src, u: src.get("site") == "hf")   # 지문 머리글(X-Linked-ETag)을 믿는 곳

    # ---------------- .part 와 그 옆 기록 (slot = 원래 곳은 target, 다른 곳은 target.alt) ----------------
    @staticmethod
    def _side(target):
        return target + ".part.json"

    @staticmethod
    def resumable(st) -> bool:
        return bool(st.get("sha256") or st.get("etag") or st.get("lm"))

    def _load(self, target):
        try:
            with open(self._side(target), "r", encoding="utf-8") as f:
                st = json.load(f)
            have = os.path.getsize(target + ".part")
        except (OSError, ValueError):
            return {}, 0
        if not isinstance(st, dict) or have <= 0 or (st.get("total") and have > st["total"]):
            return {}, 0
        return st, have

    def _save(self, target, st):
        with open(self._side(target), "w", encoding="utf-8") as f:
            json.dump(st, f)

    def drop(self, target):
        for p in (target + ".part", self._side(target)):
            try:
                os.remove(p)
            except OSError:
                pass

    def _find(self, folder, keyh):
        """파일 이름을 받을 때 알게 되는 곳: 전에 받다 만 것이 있으면 그 이름."""
        try:
            for n in os.listdir(folder):
                if n.endswith(".part.json") and not n.endswith(".alt.part.json"):
                    t = os.path.join(folder, n[:-10])
                    st, have = self._load(t)
                    if have and st.get("key") == keyh:
                        return t
        except OSError:
            pass
        return ""

    # ---------------- 다음 받는 곳으로 넘어가도 되는가 (넘어가는 모든 길이 여기 하나를 거친다) ----------------
    def may_switch(self, src, kind: str) -> bool:
        """kind: denied(401·403) · gone(404 등) · retry(끊김·429·5xx) · hash. 이미 다음 곳을 쓰는 중이면 그 뒤로는 자유."""
        self.why_stay = ""
        if self.idx:
            return True
        if src.get("site") != "hf":             # 동의가 필요한지 물어볼 데가 없는 곳 — 막는다고 말한 것(401·403)만 존중
            return kind != "denied"
        p = self.public(src)
        if p is True or (p is None and self.open_seen):
            return True
        page = str(src.get("page") or "")
        self.why_stay = (" 동의가 필요한 모델이라" if p is False else " 동의가 필요한 모델인지 확인하지 못해") + \
            " 다음 받는 곳으로 넘어가지 않았습니다 — 모델 페이지를 확인하고 다시 불러 주세요" + (": " + page if page else ".")
        return False

    # ---------------- 받기 ----------------
    def run(self, sources: list, folder: str, target: str, ctx, label: str = "모델 받는 중", quick: bool = False) -> dict:
        """sources: [{url, url_key, site?, sha256?, …}] 앞에서부터. 돌려줌 {bytes, seconds, target, sha256, source, switched, resumed}."""
        self.ctx, self.label, self.folder = ctx, label, folder
        self.t0, self.best = time.time(), 0
        self.resumed, self.restarted = 0, 0
        self.open_seen, self.why_stay, note = False, "", ""      # open_seen: 원래 곳이 열쇠 없이 이 파일을 실제로 내준 적 있음
        self.target = target
        first_err, idle = None, 0.0
        os.makedirs(folder, exist_ok=True)
        i = 0
        try:
            for i, src in enumerate(sources):
                more = i + 1 < len(sources)
                self.best = 0
                self.idx = i
                misses, bad = 0, 0
                while True:
                    before, at = self.best, time.time()
                    try:
                        r = self._once(src)
                        r.update(source=i, switched=i > 0, resumed=self.resumed, seconds=round(time.time() - self.t0, 1))
                        return r
                    except _Denied as e:
                        if i == 0 and (e.gated or not more or not self.may_switch(src, "denied")):
                            raise e.err            # 동의 필요이거나 아닌지 모름(열쇠 만료·오타 포함) — 다른 곳으로 돌아가지 않는다
                        if i == 0 or first_err is None:
                            first_err = e.err
                        misses += 1
                        if not more or misses >= 2 or e.gated:
                            break
                        self._wait(min(1.0, self.retry_wait), "막혀서 한 번 더 해 보는 중")
                    except _Gone as e:
                        first_err = first_err or FetchStop("http", f"내려받지 못했습니다(상태 {e.status}).", status=e.status)
                        if more and not self.may_switch(src, "gone"):
                            raise first_err
                        break
                    except _HashBad:
                        bad += 1
                        if bad >= 2:
                            if i:
                                note = " 다음 받는 곳의 파일은 지문이 달라 쓰지 않았습니다."
                            first_err = first_err or FetchStop(
                                "hash", "받은 파일의 지문이 원래 파일과 달라 쓰지 않았습니다(2번 받아 2번 다름).")
                            if more and not self.may_switch(src, "hash"):
                                raise first_err
                            break
                    except _Retry as e:
                        if self.best > before:
                            misses, idle = 0, 0.0
                        else:                      # PC 가 잠든 시간이 통째로 들어가지 않게 한 번에 10분까지만 센다
                            idle += min(600.0, time.time() - at)
                        if e.count:
                            misses += 1
                        if idle > self.stall:
                            raise FetchStop("broken", "오래 새로 받은 것이 없어 멈췄습니다")
                        # 한 번도 이어지지 않은 곳은 짧게, 받던 것은 길게 기다린다
                        lim = 2 if quick or (more and misses >= 2 and self.may_switch(src, "retry")) else \
                            (self.tries if self.best else min(self.tries, 5))
                        if misses >= lim:
                            why = str(e)
                            head = f"받을 곳이 응답하지 않습니다(상태 {why[7:]})" if why.startswith("status ") else "내려받기 연결이 끊겼습니다"
                            first_err = first_err or FetchStop("broken", head)
                            if more and not self.may_switch(src, "retry"):
                                raise first_err
                            break
                        w = e.wait if e.wait is not None else self.retry_wait * (2 ** min(max(misses, 1) - 1, 5))
                        self._wait(min(60.0, w), "연결이 끊겨 다시 잇는 중")
            raise first_err or FetchStop("broken", "내려받지 못했습니다.")
        except FetchStop as e:
            if e.code == "cancelled" and self.target:
                self.drop(self.target)
                self.drop(self.target + ".alt")
            elif e.code == "broken":
                e.msg = e.msg.rstrip(".") + self._kept()
            if e.code != "cancelled":
                e.msg += note + (self.why_stay if e is first_err else "")
            raise

    def _kept(self) -> str:
        """남은 .part 를 실제로 보고 적는 안내."""
        for slot in (self.target, self.target + ".alt") if self.target else ():
            st, have = self._load(slot)
            if have:
                return (" — 받은 데까지는 남겨 두었습니다. 다시 부르시면 이어 받습니다." if self.resumable(st) else
                        " — 이어 받을 수 없는 곳이라, 다시 부르시면 처음부터 받습니다.")
        return "."

    def _exists(self):
        raise FetchStop("exists", "같은 이름의 파일이 이미 있어 덮지 않았습니다: " + os.path.basename(self.target))

    def _cancel_check(self):
        if self.ctx.cancelled.is_set():
            raise FetchStop("cancelled", "본부장님이 중단했습니다.")

    def _wait(self, sec, msg):
        t0 = time.time()
        while time.time() - t0 < sec:
            self._cancel_check()
            self.ctx.progress(self.best, self.total or None, msg, dl=1)
            time.sleep(min(0.25, max(0.02, sec)))
        self._cancel_check()

    total = None

    def _once(self, src) -> dict:
        keyh = key_hash(src.get("url_key") or src["url"])
        if not self.target:
            self.target = self._find(self.folder, keyh)
            named = False
        else:
            named = True
        if self.target and os.path.lexists(self.target):
            self._exists()
        want = str(src.get("sha256") or "").lower()
        # 이어 받을 .part 고르기: 이 곳에서 받던 것이거나 지문이 같은 것만. 원래 곳의 .part 는 다음 곳이 실제로 다 줄 때까지 지우지 않는다
        self.slot, st, have = (self.target + (".alt" if self.idx else "")) if self.target else "", {}, 0
        for slot in ([self.target] if not self.idx else [self.target + ".alt", self.target]) if self.target else []:
            s_, h_ = self._load(slot)
            if not self.idx and h_ and s_.get("key") == keyh and s_.get("open"):
                self.open_seen = True
            if h_ > have and self.resumable(s_) and (s_.get("key") == keyh or (want and s_.get("sha256") == want)):
                self.slot, st, have = slot, s_, h_
        same_src = st.get("key") == keyh
        cur = src["url"]
        linked, keyed = "", False
        for _hop in range(8):
            self._cancel_check()
            try:
                u, conn = self.connect(cur)
            except self.blocked_exc as e:
                if str(e) == "dns":             # 인터넷이 잠깐 끊긴 것 — 기다렸다 다시
                    raise _Retry("dns")
                raise FetchStop("addr", "내려받을 수 없는 주소로 넘어갔습니다(내부망·https 아님).")
            done = threading.Event()
            try:
                hk, sent = self.headers(src, u)
                keyed = keyed or sent
                h = dict({"User-Agent": "chaseonu-app", "Accept": "*/*", "Accept-Encoding": "identity"}, **hk)
                if have:
                    h["Range"] = f"bytes={have}-"
                    if same_src and (st.get("etag") or st.get("lm")):
                        h["If-Range"] = st.get("etag") or st["lm"]
                path = (u.path or "/") + ("?" + u.query if u.query else "")
                try:
                    conn.request("GET", path, headers=h)
                    self._watch(conn.sock, done)
                    r = conn.getresponse()
                except (OSError, http.client.HTTPException) as e:
                    self._cancel_check()
                    raise _Retry(type(e).__name__)
                if self.sha_origin(src, u):
                    le = (r.getheader("X-Linked-ETag") or "").strip('"').lower()
                    if SHA_RX.match(le):
                        linked = le
                if r.status in (301, 302, 303, 307, 308):
                    loc = r.getheader("Location") or ""
                    if not loc:
                        raise FetchStop("redirect", "내려받기 주소가 이상합니다.")
                    cur = urllib.parse.urljoin(cur, loc)
                    continue
                if r.status in (401, 403):
                    err, gated = self.denied(r.status, r, src, sent) if self.denied else \
                        (FetchStop("http", f"내려받지 못했습니다(상태 {r.status}).", status=r.status), False)
                    raise _Denied(err, gated)
                if r.status in (408, 425, 429) or r.status >= 500:
                    ra = r.getheader("Retry-After") or ""
                    raise _Retry(f"status {r.status}", wait=float(ra) if ra.isdigit() else None)
                if r.status == 416 and have:
                    if st.get("total") and have == st["total"]:
                        return self._finish(st, have, want or linked or st.get("sha256") or "")
                    self.drop(self.slot)
                    raise _Retry("range", wait=0)
                if r.status not in (200, 206):
                    raise _Gone(r.status)
                first = b""
                if self.page and r.status == 200:      # 파일 자리에 쓰기 전에 본다 — 로그인 페이지가 모델 이름으로 저장되거나 받던 것을 덮지 않게
                    try:
                        first = r.read(256 * 1024)
                    except (OSError, http.client.HTTPException, ValueError) as e:
                        self._cancel_check()
                        raise _Retry(type(e).__name__)
                    bad = self.page(first, r, cur, src, keyed)
                    if bad:
                        raise _Denied(bad, False)
                if not self.idx and not keyed:       # 열쇠를 넣어 받은 것은 「동의 필요 없음」의 근거가 아니다
                    self.open_seen = True
                return self._body(src, r, st, have, want or linked, keyh, named, same_src, first)
            finally:
                done.set()
                try:
                    conn.close()
                except Exception:  # noqa
                    pass
        raise FetchStop("redirect", "리다이렉트가 너무 많습니다.")

    def _watch(self, sock, done):
        """「중단」을 누르면 멈춘 연결에서 기다리지 않고 바로 끊는다."""
        def w():
            while not done.wait(0.2):
                if self.ctx.cancelled.is_set():
                    try:
                        sock.shutdown(2)
                    except Exception:  # noqa
                        pass
                    return
        if sock is not None:
            threading.Thread(target=w, daemon=True).start()

    def _body(self, src, r, st, have, want, keyh, named, same_src, first=b"") -> dict:
        etag = r.getheader("ETag") or ""
        weak = etag if etag.startswith("W/") else ""
        etag = "" if weak else etag
        lm = r.getheader("Last-Modified") or ""
        cl = r.getheader("Content-Length") or ""
        length = int(cl) if cl.isdigit() else None
        if want and st.get("sha256") and st["sha256"] != want and have:
            self.drop(self.slot)                # 그 사이 원래 파일이 바뀜
            self.restarted += 1
            raise _Retry("changed", wait=0)
        if r.status == 206:
            m = re.match(r"bytes (\d+)-(\d+)/(\d+|\*)", r.getheader("Content-Range") or "")
            tot = int(m.group(3)) if m and m.group(3) != "*" else st.get("total")
            # 같은 파일의 뒷부분인가: 지문을 알면 끝에서 대조하고, 모르면 ETag(없으면 Last-Modified)가 받던 때와 똑같아야 한다
            same = bool(want or st.get("sha256")) if not (same_src and st.get("etag") and etag) else etag == st["etag"]
            if not same and not st.get("etag") and same_src:
                same = bool(lm) and lm == st.get("lm")
            if same_src and st.get("weak") and st["weak"] != weak and (weak or etag or not want):
                same = False                    # 약한 ETag 도 값이 달라졌으면 바뀐 파일
            if not have or not m or int(m.group(1)) != have or (st.get("total") and tot != st["total"]) or not same:
                self.drop(self.slot)            # 다른 파일의 뒷부분 — 섞지 않고 처음부터
                self.restarted += 1
                raise _Retry("changed", wait=0)
            total = tot
        else:
            if have:
                self.restarted += 1             # 서버가 Range 를 무시(또는 If-Range 로 바뀐 파일을 알림) → 처음부터
                if self.idx and self.slot == self.target:
                    self.slot = self.target + ".alt"     # 원래 곳의 .part 위에 쓰지 않는다
            have, total = 0, length
        if not named and not have and self.name_of:
            nm = self.name_of(r)
            if not nm:
                raise FetchStop("name", "받은 파일 이름이 안전하지 않거나 모델 파일이 아닙니다 — filename 을 넣어 주세요.")
            self.target = os.path.join(self.folder, nm)
            self.slot = self.target + (".alt" if self.idx else "")
            if os.path.lexists(self.target):
                self._exists()
        self.total = total
        if total and self.max_bytes and total > self.max_bytes:
            raise FetchStop("too_big", f"파일이 너무 큽니다({gb(total)} — 상한 {gb(self.max_bytes)}).")
        if total:
            free, need = free_bytes(self.folder), total - have + self.margin
            if need > free:
                raise FetchStop("disk", f"저장 공간이 {gb(need - free)} 모자랍니다(받을 것 {gb(total - have)} + 여유 {gb(self.margin)}, "
                                        f"남은 공간 {gb(free)}). 비운 뒤 다시 불러 주세요.", short=need - free)
        orig, base = st, st.get("base") if have else None
        st = {"key": keyh, "total": total, "weak": weak or (st.get("weak") if have else ""), "open": not self.idx and self.open_seen, "etag": etag or (st.get("etag") if have else ""), "lm": lm or (st.get("lm") if have else ""),
              "sha256": want or (st.get("sha256") if have else "") or ""}
        want = st["sha256"]
        part = self.slot + ".part"
        if have:
            self.resumed += 1
        got = have
        self.best = max(self.best, got)
        win = collections.deque([(time.time(), got)])
        last = 0.0
        self.ctx.progress(got, total, self.label, speed=0, dl=1)
        with open(part, "ab" if have else "wb") as f:
            if self.idx and self.slot == self.target:      # 원래 곳의 .part 뒤에 다음 곳 것을 잇는 중 — 기록은 원래 것, 어디까지가 원래 것인지(base) 남김
                self._save(self.slot, dict(orig, base=base or have))
            else:
                self._save(self.slot, dict(st, **({"base": base} if base else {})))
            while True:
                self._cancel_check()
                try:
                    chunk, first = first or r.read(256 * 1024), b""
                except (OSError, http.client.HTTPException, ValueError) as e:
                    self._cancel_check()
                    raise _Retry(type(e).__name__)
                if not chunk:
                    break
                try:
                    f.write(chunk)
                except OSError as e:
                    if e.errno == errno.ENOSPC:
                        raise FetchStop("disk", "저장 공간이 가득 찼습니다. 비운 뒤 다시 불러 주세요.", short=(total or 0) - got)
                    raise FetchStop("file", "파일을 쓰지 못했습니다(" + type(e).__name__ + ").")
                got += len(chunk)
                if got > self.best:
                    self.best = got
                if self.max_bytes and got > self.max_bytes:
                    raise FetchStop("too_big", "파일이 상한보다 커서 멈췄습니다.")
                t = time.time()
                if t - last >= 0.25:
                    last = t
                    win.append((t, got))
                    while len(win) > 2 and t - win[0][0] > 12:
                        win.popleft()
                    sp = (got - win[0][1]) / max(0.05, t - win[0][0])
                    self.ctx.progress(got, total, self.label, speed=int(sp), dl=1,
                                      **({"eta": int((total - got) / sp)} if total and sp > 1 else {}))
        self._cancel_check()
        if total and got != total:
            if got > total:
                self.drop(self.slot)
            raise _Retry("short")
        return self._finish(st, got, want)

    def _finish(self, st, got, want) -> dict:
        part = self.slot + ".part"
        if want:
            self.ctx.progress(got, got, "받은 파일 확인 중")
            if sha256_file(part, self.ctx.cancelled) != want:
                sd, _h = self._load(self.slot)
                if sd.get("base"):              # 뒤에 이은 것이 다른 파일 — 원래 곳에서 받은 데까지로 되돌린다
                    with open(part, "r+b") as f:
                        f.truncate(sd.pop("base"))
                    self._save(self.slot, sd)
                else:
                    self.drop(self.slot)
                raise _HashBad()
        try:
            rename_new(part, self.target)
        except FileExistsError:
            self._exists()
        except OSError as e:
            raise FetchStop("file", "받은 파일의 이름을 바꾸지 못했습니다(" + type(e).__name__ + ").")
        self.drop(self.target)
        self.drop(self.target + ".alt")
        self.ctx.progress(got, got, "다 받음", dl=1)
        return {"bytes": got, "target": self.target, "sha256": want, "unsized": not want and not st.get("total")}
