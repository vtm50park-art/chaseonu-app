# -*- coding: utf-8 -*-
"""올릴 파일에 열쇠가 들었는지 들여다보는 일(㉓). 앱과 떨어진 프로세스에서 돈다 — 큰 글·압축 폭탄이 와도 앱의 다른 요청은 멈추지 않는다.

두 갈래
- 분명한 것(앱에 저장된 열쇠 원문 · 크롬 손이 넣은 비밀번호 · 깃허브·버셀·허깅페이스·AWS·구글·슬랙·개인 열쇠 묶음의 꼴) → 올리지 않는다.
- 꼴만으로는 알 수 없는 것(「password = …」 처럼 값이 적힌 줄) → 파일과 줄 번호만 카드에 빨간 줄로. 값은 어디에도 적지 않는다.
  입력 칸·변수 이름·안내 문구처럼 값이 없는 것은 세지 않는다.
한도: 파일 전체를 합쳐 20초 · 압축 풀기 200MB. 넘긴 파일은 「안을 확인하지 못한 파일」. 다만 첫 갈래(분명한 것)를 모든 파일에서 다 보지 못했으면 올리지 않는다.
식은 모두 길이에 비례해서만 는다(되짚는 폭에 끝이 있다). 열쇠는 표준 입력으로만 받는다(명령 줄·파일에 남지 않게).
"""
import base64
import gzip
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import zipfile

SECONDS, UNZIP_ALL, MAX_ENTRIES = 20, 200 * 1024 * 1024, 5000
# 올리지 않는 파일 이름(묶음 안에 있으면 그 묶음을 올리지 않는다)
SKIP_FILE = re.compile(r"(?i)^(?:\.env(?:\..*)?|.*\.(?:pem|key|p12|pfx|ppk|db|db-wal|db-shm|sqlite3?)|id_rsa.*|id_ed25519.*|credentials.*\.json|model_sites\.json|work_sites\.json|token.*\.json|\.netrc|\.npmrc)$")
_W = "[A-Za-z0-9_\\-]"
# (꼭 들어 있는 글자, 꼴) — 그 글자가 있을 때만 식을 돌린다
KEYS = [(p, r"%s[A-Za-z0-9]{16}" % p) for p in ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "vcp_", "vck_", "vca_", "vci_", "vcr_")] + [
    ("github_pat_", r"github_pat_[A-Za-z0-9_]{16}"), ("hf_", r"(?<![A-Za-z0-9])hf_(?:[A-Za-z0-9]{20}|(?=[A-Za-z]{0,11}[0-9])[A-Za-z0-9]{12})"), ("sk-", r"(?<![A-Za-z0-9])sk-(?=[A-Za-z_\-]{0,40}[0-9])%s{16}" % _W),
    ("sk_", r"(?<![A-Za-z0-9_])sk_(?:live_|test_)?(?=[A-Za-z]{0,30}[0-9])[A-Za-z0-9]{16}"), ("rk_live_", r"rk_live_[A-Za-z0-9]{16}"), ("whsec_", r"whsec_[A-Za-z0-9+/]{16}"),      # 일레븐랩스 · 스트라이프
    ("sbp_", r"sbp_%s{16}" % _W), ("sbs_", r"sbs_%s{16}" % _W), ("AKIA", r"(?<![A-Za-z0-9+/])AKIA[0-9A-Z]{16}(?![A-Za-z0-9+/=])"), ("AIza", r"(?<![A-Za-z0-9+/_\-])AIza%s{35}(?![A-Za-z0-9+/_=\-])" % _W), ("xox", r"xox[abprs]-[A-Za-z0-9\-]{10}"),
    ("GOCSPX-", r"GOCSPX-%s{10}" % _W), ("ya29.", r"ya29\.%s{10}" % _W), ("eyJ", r"(?<![A-Za-z0-9_\-])eyJ%s{10,2000}\.%s{10}" % (_W, _W)), ("-----BEGIN ", r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY")]
_KEYS_B = [(p.encode(), re.compile(x.encode())) for p, x in KEYS]
KEY_RX = re.compile("|".join(x + ("" if p[0] == "-" else r"[A-Za-z0-9_\-.]*[A-Za-z0-9_\-]" if p == "eyJ" else r"[A-Za-z0-9_\-]*") for p, x in KEYS))      # 가릴 때 쓰는 꼴(뒤에 이어진 것까지)
_SPLIT = [(b"ghp_", re.compile(rb"gh[pousr]_[A-Za-z0-9]{36}")), (b"github_pat_", re.compile(rb"github_pat_[A-Za-z0-9_]{50}")), (b"hf_", re.compile(rb"hf_[A-Za-z0-9]{30}"))]
_B64 = re.compile(rb"[A-Za-z0-9+/_\-]{24,4000}")
UNSEEN_EXT = (".7z", ".rar", ".pdf", ".xz", ".bz2", ".zst", ".cab", ".iso", ".dmg", ".exe", ".msi", ".tar")

# ---- 앱에 저장된 열쇠를 모으는 단 한 곳 ----
_OPEN = re.compile(r"(?i)^(?:kind|scopes?|resource|issuer|name|email|account|url|.*_(?:url|uri|endpoint|hint|at|id|type|name)|token_type|expires.*|connected.*|cleared.*|dead)$")      # 비밀이 아닌 칸
_SECRET_NAME = re.compile(r"(?i)token|key|secret|passw|code|verifier|cookie|credential")


def stored_secrets(folder: str) -> list:
    """data/connectors 안 모든 연결 파일(*.json)의 비밀값. 파일·칸 이름을 하나하나 적어 두지 않으므로 새 연결 도구가 생겨도 빠지지 않는다."""
    out = []

    def walk(v, name=""):
        if isinstance(v, dict):
            for k, x in v.items():
                if not (isinstance(x, str) and _OPEN.match(str(k))):
                    walk(x, str(k))
        elif isinstance(v, list):
            for x in v:
                walk(x, name)
        elif isinstance(v, str) and not re.search(r"\s", v) and not v.lower().startswith(("http://", "https://")):
            if len(v) >= (8 if _SECRET_NAME.search(name) or name in ("hf", "civitai", "github", "vercel") else 16) and v not in out:
                out.append(v)
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for n in names:
        if n.endswith(".json"):
            try:
                with open(os.path.join(folder, n), "r", encoding="utf-8") as f:
                    walk(json.load(f))
            except (OSError, ValueError):
                pass
    return out


def folder_mark(folder: str) -> tuple:
    """폴더의 연결 파일이 바뀌었는지 보는 표시."""
    try:
        with os.scandir(folder) as it:
            return tuple(sorted((e.name, e.stat().st_mtime_ns, e.stat().st_size) for e in it if e.name.endswith(".json")))
    except OSError:
        return ()


# ---- 값이 적힌 비밀번호 줄(꼴만으로는 모르는 것) ----
_PW = r"(?:비밀 ?번호|비번|패스 ?워드|암호|password|passwd|pwd|(?<![A-Za-z])pw)"
_KEYISH = r"(?:인증 ?번호|접근 ?열쇠|열쇠 ?값|토큰|secret(?:[_\-]?key)?|(?<![a-z])token|api[_ \-]?key|access[_ \-]?key(?:[_\-]?id)?)"
_NAME = rf"(?:(?P<pw>{_PW})|{_KEYISH})"
_WORDS = ("비밀번호", "비밀 번호", "비번", "패스워드", "패스 워드", "암호", "인증번호", "인증 번호", "접근열쇠", "접근 열쇠", "열쇠값", "열쇠 값", "토큰", "password", "passwd", "pwd", "pw", "secret", "token", "api", "access")
_VAL = r"(?-i:[^\s\"'`(){}<>;,\u0002\u0080-\uffff])"
_END = r"(?=[\s,;.<)|\]\"'`*」｜】\u0002]|$|[은는이가을를로이])"
_QUOTED = re.compile(r"(?i)" + _NAME + r"[\"'`]?[ \t]{0,4}(?::|=>|=|은|는)[ \t]{0,4}[\"'`「]([!-&(-_a-~]{4,80})[\"'`」]")
_PLAIN = re.compile(r"(?i)" + _NAME + r"[\"'`*_\u0002 \t]{0,6}(?::|=|은|는|이|가)[*_\u0002 \t]{0,12}(" + _VAL + r"{4,80})" + _END)      # 비밀번호: 값 · **비밀번호**: 값 · 비밀번호: <b>값</b>
_CELL = re.compile(r"(?i)" + _NAME + r"[\"'`*_\s]{0,8}(?:\u0002|(?<!\|)\|(?!\|)|｜)[\s\u0002|｜*_]{0,40}(" + _VAL + r"{4,80})" + _END)      # 표의 옆 칸
_SPACE = re.compile(r"(?i)" + _PW + r"[ \t]{1,4}[\"'`「]?((?-i:[A-Za-z0-9!@#$%^&]){8,40})(?=[\s,.<)|\"'`」]|$)")      # 이음표 없이 띄어 쓴 값
_BARE = re.compile(r"(?i)" + _NAME + r"=((?-i:[A-Za-z]){8,40})[ \t]*(?=[\r\n]|$)")      # 설정 파일 꼴 한 줄(글자뿐인 값)
_XML = re.compile(r"(?i)<" + _NAME + r"\b[^<>]{0,80}>([^<>\s]{4,80})</|type=[\"']?password\b[^<>]{0,300}\bvalue=[\"']([^\"'<>{}]{4,80})[\"']")
_CELL_TAG = re.compile(r"(?i)</?(?:td|th|dt|dd|label|span|strong|b|em|i|code)\b[^<>]{0,500}>")
_TAG = re.compile(r"</?[A-Za-z][^<>]{0,500}>")
_BEARER = re.compile(r"(?i)\bbearer[ \t]{1,3}[A-Za-z0-9._\-]{20}|(?<!\d)\d{6}-[1-4]\d{6}(?!\d)")
_RRN = re.compile(r"\d{6}-[1-4]\d{6}")
_CARD = re.compile(r"(?<!\d)(\d{4})[ \-](\d{4})[ \-](\d{4})[ \-](\d{4})(?!\d)")
_NOT_VALUE = re.compile(r"(?i)^(?:(?:new|current|your|my|the|old|confirm|enter|user|type|input|show|hide|forgot|reset|invalid|wrong|get|set|has|is|no|auth|csrf|access|refresh)?[_\-]?(?:password|passwd|pwd|pw|secret|token|key|apikey|api[_\-]key)s?(?:[_\-]?(?:here|input|field|label|error|hash|\d))?[:.?!*]*"
                        r"|text|string|number|boolean|object|null|none|undefined|true|false|required|optional|email|hidden|off|on|auto|submit|bearer|basic|function|async|await|this|self|\*+|x{3,}|•+|\.{3,}|_+|-+|[#.][A-Za-z][A-Za-z0-9_\-]*|(?:sha|md|bcrypt|argon|base|utf|aes|varchar|min|max)[\-_]?\d+.*"
                        r"|\d+(?:px|em|rem|vh|vw|ms|s|kb|mb|gb|%)|\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2})$"
                        r"|your[_\-]|[_\-]here\b|example|placeholder|change[_\-]?me|sample|dummy|<|>|\$\{|\{\{|%\(|process\.env|os\.environ|import\.meta|^https?:|^/|^\$|^@|^%|\.(?:value|get|length|current|target|env)\b")


def _value(m, v, t, end, cell=False) -> bool:
    """이름 뒤에 적힌 이것이 정말 값인가(변수·함수·안내 문구가 아닌가)."""
    v = v.rstrip("|]*｜.")
    if len(v) < 4 or re.search(r"[A-Za-z_]\.[A-Za-z_]|=|\[|\]|^[A-Za-z_]+$", v) or not re.search(r"[0-9!@#$%^&*]", v) or _NOT_VALUE.search(v):
        return False
    if re.match(r"[ \t]*(?:자|글자|개|회|일|분)", t[end:end + 4]):
        return False
    mixed = len(v) >= 6 and re.search(r"[A-Za-z]", v) and re.search(r"[0-9]", v)
    return bool(mixed) if cell or not m.group("pw") else True      # 토큰·열쇠 말 뒤의 숫자만 있는 값(길이 설정)과 표의 짧은 칸은 세지 않는다


def _lines(t: str, at) -> set:
    out, pos, line = set(), 0, 1
    for a in sorted(at):
        line += t.count("\n", pos, a)
        pos = a
        out.add(line)
    return out


def soft_lines(t: str) -> list:
    """값이 적힌 비밀번호로 보이는 줄 번호들(같은 줄은 한 번). 웹 페이지는 꼬리표를 걷어 낸 글로 본다(속성은 세지 않고, 줄 번호는 그대로)."""
    low = t.lower()
    if len(low) != len(t):                               # 소문자로 바꾸면 길이가 달라지는 글자(드묾)
        low = "".join(c.lower() if len(c.lower()) == 1 else c for c in t)

    def spots(s):                                        # 이름이 있는 자리에서만 식을 맞춰 본다
        got = set()
        for w in _WORDS:
            i = s.find(w)
            while i >= 0:
                got.add(i)
                i = s.find(w, i + len(w))
        return sorted(got)
    raw = spots(low)
    at = [m.start() for m in (_QUOTED.match(t, i) for i in raw) if m and not _NOT_VALUE.search(m.group(2)) and (m.group("pw") or not m.group(2).isdigit())]
    at += [m.start() for m in (_BARE.match(t, i) for i in raw) if m and not _NOT_VALUE.search(m.group(2)) and m.group(2).islower() and re.search(r"(?:^|[\s;&])[\w.\-]*$", t[max(0, m.start() - 60):m.start()])]
    if raw and "<" in t:
        at += [m.start() for m in _XML.finditer(t) if not _NOT_VALUE.search(m.group(2) or m.group(3))]
    if "bearer" in low or _RRN.search(t):
        at += [m.start() for m in _BEARER.finditer(t)]
    at += [m.start() for m in _CARD.finditer(t) if len(set("".join(m.groups()))) > 1 and m.group(1) != "1234"]
    out = _lines(t, at)
    if raw:
        tagged = _TAG.search(t)
        if tagged:
            keep = lambda c: lambda m: c + "\n" * m.group(0).count("\n")  # noqa: E731
            t = _TAG.sub(keep(" "), _CELL_TAG.sub(keep("\x02"), t.replace("\x02", " "))).replace("&nbsp;", " ")
            raw = spots(t.lower())
        more = []
        for i in raw:
            m = _PLAIN.match(t, i)
            if m and _value(m, m.group(2), t, m.end(2)):
                more.append(i)
                continue
            m = _CELL.match(t, i)
            if m and _value(m, m.group(2), t, m.end(2), True):
                more.append(i)
                continue
            m = _SPACE.match(t, i)
            if m and re.search(r"[A-Za-z]", m.group(1)) and re.search(r"[0-9]", m.group(1)) and not _NOT_VALUE.search(m.group(1)):
                more.append(i)
        out |= _lines(t, more)
    return sorted(out)


def _printable(t: str) -> bool:
    s = t[:20000]
    return bool(s) and sum(c.isprintable() or c in "\r\n\t\ufeff" for c in s) >= 0.9 * len(s) and s.count("\ufffd") < 0.05 * len(s)


def text_of(b: bytes) -> str:
    """글로 읽을 수 있으면 그 글(UTF-8 · UTF-16/32 는 BOM 이 있든 없든 · 윈도우 한글), 아니면 ""."""
    enc = next((e for m, e in ((b"\xff\xfe\0\0", "utf-32"), (b"\0\0\xfe\xff", "utf-32"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"), (b"\xef\xbb\xbf", "utf-8-sig")) if b.startswith(m)), None)
    zero = b"\0" in b[:65536]
    for e in ([enc] if enc else []) + (["utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"] if zero else ["utf-8", "cp949"]):
        if _printable(b[:80000].decode(e, "replace")):
            return b.decode(e, "replace")
    return ""


class Look:
    """파일들을 차례로 들여다본다. 한도(풀기·시간)는 모든 파일이 함께 쓴다. 다 볼 수 없었던 것은 unseen, 값이 적힌 비밀번호 줄은 soft 에."""

    def __init__(self, keys, short=(), end=None, skip=SKIP_FILE):
        self.keys = [k for k in keys if len(k) >= 8] + [k for k in short if len(k) >= 6]
        self.unseen, self.soft, self.left, self.entries = [], {}, UNZIP_ALL, MAX_ENTRIES
        self.end, self.skip = end or time.time() + SECONDS, skip      # skip = 올리지 않는 파일 이름(.env 등)
        self.raw = []
        for k in self.keys:                                  # 0 바이트를 걷어 낸 것에서 찾으므로 UTF-16·32 도 이 하나로
            self.raw.append(k.encode("utf-8"))
            for i in range(3):                               # base64 로 옮겨 적은 것(글자가 밀린 세 가지 꼴)
                e = base64.b64encode(b"\0" * i + k.encode())
                self.raw.append(e[4 if i else 0:-4] if len(e) > 16 else e)

    def shape(self, b: bytes) -> bool:
        for p, r in _KEYS_B:
            i, n = b.find(p), 0
            while i >= 0:
                if r.match(b, i):
                    return True
                n += 1
                if n > 20000:                                # 같은 글자가 끝없이 되풀이되는 파일: 나머지는 식 하나로 한 번에
                    if r.search(b, i + 1):
                        return True
                    break
                i = b.find(p, i + 1)
        return False

    def name(self, n: str) -> bool:
        return any(k in n for k in self.keys) or bool(KEY_RX.search(n))

    def quick(self, name: str, b: bytes) -> bool:
        """저장된 열쇠 원문과 분명한 열쇠 꼴만(UTF-16 까지)."""
        flat = b.replace(b"\0", b"") if b"\0" in b else b
        return self.name(name) or any(r in flat for r in self.raw) or self.shape(b) or flat is not b and self.shape(flat)

    def bad(self, name: str, b: bytes, depth=0, seen=False) -> bool:
        if not seen and self.quick(name, b):
            return True
        if time.time() > self.end:
            self._cannot(name)
            return False
        flat = b.replace(b"\0", b"") if b"\0" in b[:65536] else b
        text = text_of(b)
        if text:
            glued = flat.translate(None, b" \t\r\n'\"`+,\\")      # 여러 줄에 나눠 적은 열쇠
            if any(k.encode("utf-8") in glued for k in self.keys) or any(p in glued and r.search(glued) for p, r in _SPLIT):
                return True
            for i, m in enumerate(_B64.finditer(flat)):
                if i > 5000 or i % 500 == 0 and time.time() > self.end:
                    if i <= 5000:
                        self._cannot(name)
                    break
                s = m.group(0).replace(b"-", b"+").replace(b"_", b"/")
                if self.shape(base64.b64decode(s[:len(s) // 4 * 4] if len(s) % 4 == 1 else s + b"=" * (-len(s) % 4))):
                    return True
            rows = soft_lines(text) if time.time() <= self.end else []
            if rows:
                self.soft.setdefault(name.split("#")[0], []).extend(rows if not depth else [0] * len(rows))
        low = name.lower()
        if b[:2] == b"PK" or low.endswith(".zip"):
            return self._zip(name, b, depth)
        if b[:2] == b"\x1f\x8b":
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(b)) as g:
                    d = self._take(g, name, depth)
                return d is not None and self.bad(name + "#", d, depth + 1)
            except Exception:  # noqa — 깨졌거나 모르는 방식
                self._cannot(name)
        elif low.endswith(UNSEEN_EXT) or b[:6] == b"7z\xbc\xaf\x27\x1c" or b[:4] in (b"Rar!", b"%PDF") or b[257:262] == b"ustar":
            self._cannot(name)
        return False

    def _take(self, f, name, depth, most=None):
        """풀어 읽기: 남은 풀기 몫 안에서만. 넘으면 None 과 「확인 못 함」."""
        if depth >= 3 or self.left <= 0 or time.time() > self.end or most is not None and most > self.left:
            return self._cannot(name)
        out, n = [], 0
        while True:
            d = f.read(1 << 20)
            if not d:
                break
            n += len(d)
            self.left -= len(d)
            out.append(d)
            if self.left < 0 or time.time() > self.end:
                return self._cannot(name)
        return b"".join(out)

    def _zip(self, name, b, depth) -> bool:
        top = name.split("#")[0]
        try:
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                if self.quick("", z.comment):
                    return True
                for i in z.infolist():
                    self.entries -= 1
                    if self.entries < 0:
                        self._cannot(name)
                        break
                    if self.name(i.filename) or self.skip and not i.is_dir() and self.skip.match(i.filename.rsplit("/", 1)[-1]):
                        return True
                    if i.is_dir():
                        continue
                    if i.flag_bits & 1:
                        self._cannot(name)
                        continue
                    with z.open(i) as f:
                        d = self._take(f, name, depth, i.file_size)
                    if d is not None and self.bad(top + "#" + i.filename, d, depth + 1):
                        return True
        except Exception:  # noqa
            self._cannot(name)
        return False

    def _cannot(self, name):
        n = name.split("#")[0]
        if n not in self.unseen:
            self.unseen.append(n)


# ---------------- 떨어진 프로세스 ----------------
class ScanError(Exception):
    pass


def scan(data: dict, keys, short=(), quick=False, seconds=SECONDS) -> dict:
    """{자리: 바이트} 를 떨어진 프로세스에서 검사 → {"bad": 자리 또는 None, "name": 파일 이름에 있음, "unseen": [...], "soft": {자리: [줄 번호]}}."""
    names = sorted(data, key=lambda k: (len(data[k]), k))
    head = json.dumps({"keys": list(keys), "short": list(short), "quick": quick, "seconds": seconds, "files": [[n, len(data[n])] for n in names]}).encode("utf-8")
    env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "WINDIR", "LANG", "LC_ALL")}
    try:
        p = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        raise ScanError("start")
    over = threading.Event()

    def kill():
        over.set()
        p.kill()

    def feed():
        try:
            p.stdin.write(len(head).to_bytes(4, "big") + head)
            for n in names:
                p.stdin.write(data[n])
            p.stdin.close()
        except (OSError, ValueError):
            pass
    clock = threading.Timer(seconds, kill)
    clock.daemon = True
    w = threading.Thread(target=feed, daemon=True)
    clock.start()
    w.start()
    out, quick_done, done = {"bad": None, "name": False, "unseen": [], "soft": {}}, False, set()
    try:
        for line in p.stdout:
            try:
                r = json.loads(line)
            except ValueError:
                continue                                 # 끊긴 마지막 줄
            if "bad" in r:
                out.update(bad=names[r["bad"]], name=r["name"])
                break
            if "quick" in r:
                quick_done = True
            if "done" in r:
                n = names[r["done"]]
                done.add(n)
                if r["unseen"]:
                    out["unseen"].append(n)
                if r["soft"]:
                    out["soft"][n] = r["soft"]
    finally:
        clock.cancel()
        p.kill()
        p.wait()
        w.join(5)
        for f in (p.stdout, p.stdin):
            try:
                f.close()
            except (OSError, ValueError):
                pass
    if out["bad"] is None and not quick_done:             # 저장된 열쇠·분명한 열쇠를 모든 파일에서 다 확인하지 못했으면 통과시키지 않는다
        raise ScanError("time" if over.is_set() else "died")
    if out["bad"] is None and not quick:
        out["unseen"] += [n for n in names if n not in done]
    return out


def main():
    i, o = sys.stdin.buffer, sys.stdout.buffer

    def tell(**kw):
        o.write(json.dumps(kw).encode("ascii") + b"\n")
        o.flush()
    h = json.loads(i.read(int.from_bytes(i.read(4), "big")).decode("utf-8"))
    files = [(n, i.read(size)) for n, size in h["files"]]
    look = Look(h["keys"], h["short"], time.time() + h["seconds"])
    for k, (n, b) in enumerate(files):                    # 분명한 것부터 모든 파일에서
        if look.quick(n, b):
            return tell(bad=k, name=look.name(n))
    tell(quick=1)
    if h["quick"]:
        return
    for k, (n, b) in enumerate(files):                    # 작은 파일부터 안쪽까지
        if look.bad(n, b, seen=True):                     # 분명한 것은 위에서 이미 보았다
            return tell(bad=k, name=look.name(n))
        tell(done=k, unseen=n in look.unseen, soft=look.soft.get(n, [])[:1000])


if __name__ == "__main__":
    main()
