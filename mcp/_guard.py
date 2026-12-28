# -*- coding: utf-8 -*-
"""손 도구 공용 — 카드 표시용 읽기만: 경로 정리 · pc_run 명령 읽기 · 카드 굵은 줄 쉬운 한국어 한 줄 · 지움 표시.


- 이 파일은 더 이상 아무것도 막지 않는다. 「여기는 손댈 수 없습니다」 거부는 없앴다. 남는 안전선은 사용자 ✅ 하나다.
- server.py 가 이 파일로 카드 빨간 줄만 붙인다:
  path_protected · command_protected · analyze_command(...)["touches"] — 경로·명령 글이 회사 운영 폴더(config
  protected_paths)나 차선우 앱 폴더·data·설정·연결 폴더를 가리키면 True → 빨간 줄(막지 않음). 판정은 단순하게
  (경로 글자 포함 · 풀어 본 경로가 그 안인지)만 본다.
- analyze_command 의 unsure(모르는 변수·이어 붙이기·Invoke-Expression·스크립트·파이프로 받아 지우기 등)는
  빨간 줄 「경로를 다 읽지 못했습니다」용이다.
- describe_command(카드 굵은 줄) · looks_delete(「지움」 표시) · resolve(실제 쓸 경로)는 그대로 쓴다.
- 경로 정리는 윈도 규칙(앞붙임 \\\\?\\ · 관리 공유 · 끝 점/공백 · ADS 꼬리 · . ..)으로 글자만 정리한다.
- 예전(4판·5판)의 와일드카드·윗 폴더 통째 지우기·FileSystem::·풀 수 없는 식·파이프 보수 규칙으로 막던 코드는 뺐다
  (0c54646 · ec31873 · 989bc1c · f3b9292 의 막는 쪽).
"""
from __future__ import annotations

import os
import re

_DRIVE = re.compile(r"^[A-Za-z]:")
# PowerShell 공급자 앞붙임(FileSystem::C:\… · Microsoft.PowerShell.Core\FileSystem::C:\…) — 떼고 본다
_PROVIDER_RX = re.compile(r"(?i)(?:microsoft\.powershell\.core[\\/])?filesystem::")
# cmd 식 환경변수 %NAME%
_PCT_RX = re.compile(r"%([A-Za-z_][\w()]*)%")
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "[::1]", "0:0:0:0:0:0:0:1", ".")
_DELETE_RX = re.compile(
    r"(?<![\w-])(remove-item|rm|del|erase|rd|rmdir|ri|clear-content|clear-item|remove-itemproperty|"
    r"format-volume|clear-disk|clear-recyclebin|cipher\s+/w)(?![\w-])|\[io\.file\]::delete|"
    r"\[system\.io\.file\]::delete|\[io\.directory\]::delete|\[system\.io\.directory\]::delete|\.delete\(",
    re.I)
# 카드 굵은 줄을 접을 때 숨기지 않는 일(쓰기·지우기·옮기기·내려받기·설치·끄기)
_RISKY = {"remove-item", "rm", "del", "erase", "ri", "rd", "rmdir", "copy-item", "cp", "copy", "cpi", "move-item", "mv",
          "move", "mi", "rename-item", "ren", "rni", "set-content", "sc", "add-content", "ac", "out-file", "new-item",
          "ni", "mkdir", "md", "invoke-webrequest", "iwr", "curl", "wget", "invoke-restmethod", "irm", "git", "pip",
          "pip3", "pip.exe", "python", "py", "python.exe", "stop-process", "kill", "spps", "taskkill"}
_ADS_RX = re.compile(r"(?<=[^\\/:]):(?:[^:\\/]*):\$(?:DATA|INDEX_ALLOCATION|BITMAP|ATTRIBUTE_LIST|EA|EA_INFORMATION|"
                     r"FILE_NAME|OBJECT_ID|REPARSE_POINT|SECURITY_DESCRIPTOR|STANDARD_INFORMATION|"
                     r"LOGGED_UTILITY_STREAM|VOLUME_INFORMATION|VOLUME_NAME)(?=[\\/]|$)", re.I)
# 파이프로 받아 지우기·쓰기·옮기기 — 카드에 빨간 줄 「경로를 다 읽지 못했습니다」(표시만, 막지 않음)
_PIPE_SINK = {"remove-item", "rm", "del", "erase", "rd", "rmdir", "ri", "move-item", "mv", "move", "mi",
              "rename-item", "ren", "rni", "copy-item", "cp", "copy", "cpi", "clear-content", "clc", "clear-item", "cli",
              "set-content", "sc", "add-content", "ac", "out-file", "tee-object", "tee", "set-itemproperty", "sp",
              "new-item", "ni", "remove-itemproperty", "rp"}
_LOCATION = {"cd", "set-location", "sl", "chdir", "push-location", "pushd"}
_POPLOC = {"pop-location", "popd"}
# 끝까지 읽을 수 없는 것(카드는 띄우되 빨간 줄)
_OPAQUE_WORDS = {"invoke-expression", "iex", "invoke-command", "icm", "join-path", "start-job", "-encodedcommand",
                 "-enc", "-ec", "frombase64string", "cmd", "cmd.exe", "wsl", "wsl.exe", "bash", "bash.exe",
                 "foreach-object", "%", "start-process", "saps"}
_OPAQUE_RX = re.compile(r"\[scriptblock\]|scriptblock\]::create|\$\(|\[char\]|-join\b|\.replace\(|"
                        r"\[io\.path\]|\[system\.io\.path\]|-replace\b|`", re.I)
_SCRIPT_EXT = (".ps1", ".bat", ".cmd", ".py", ".js", ".vbs", ".psm1", ".exe")
# 값을 받는 인자(그 다음 낱말은 경로가 아님)
_VALUE_PARAMS = {"-itemtype", "-type", "-value", "-encoding", "-erroraction", "-ea", "-filter", "-include", "-exclude",
                 "-depth", "-first", "-last", "-delimiter", "-method", "-headers", "-body", "-name", "-newname",
                 "-id", "-processname", "-seconds", "-milliseconds", "-s", "-ms", "-timeoutsec", "-useragent"}
_NONPATH_VARS = {"true", "false", "null", "_", "psitem", "args", "lastexitcode", "error", "input", "matches",
                 "i", "n", "x", "item"}
_ENV_KEYS = {"env:userprofile": "USERPROFILE", "home": "USERPROFILE", "env:home": "USERPROFILE",
             "env:appdata": "APPDATA", "env:localappdata": "LOCALAPPDATA", "env:temp": "TEMP", "env:tmp": "TMP",
             "env:programdata": "ProgramData", "env:programfiles": "ProgramFiles", "env:systemroot": "SystemRoot",
             "env:windir": "windir", "env:public": "PUBLIC", "env:username": "USERNAME",
             "env:homedrive": "HOMEDRIVE", "env:homepath": "HOMEPATH", "env:onedrive": "OneDrive"}


# ---------------------------------------------------------------------------
# 경로 정리
# ---------------------------------------------------------------------------
def _local_host(h: str) -> bool:
    """관리 공유 이름이 이 컴퓨터를 가리키는지(표시용). 막는 판단은 이름과 상관없이 한다."""
    h = (h or "").lower().strip("[]")
    if h in _LOCAL_HOSTS or h in {x.lower() for x in (os.environ.get("COMPUTERNAME", ""), _hostname()) if x}:
        return True
    try:
        import ipaddress
        import socket as _s
        return ipaddress.ip_address(_s.inet_ntoa(_s.inet_aton(h))).is_loopback
    except (OSError, ValueError):
        return False


def _hostname() -> str:
    try:
        import socket as _s
        return _s.gethostname()
    except OSError:
        return ""


def _clean(p: str, display: bool = False) -> str:
    """앞붙임·구분자·ADS 꼬리·끝 점/공백을 정리한 글자(대소문자는 그대로).
    display=True 면 다른 컴퓨터의 관리 공유(\\\\OTHERPC\\d$)를 이 컴퓨터 경로로 바꾸지 않는다(카드에 사실대로)."""
    s = str(p or "").strip().strip('"').strip("'").strip()
    s = _PROVIDER_RX.sub("", s, count=1) if _PROVIDER_RX.match(s) else s
    s = s.replace("/", "\\")
    low = s.lower()
    if low.startswith("\\\\?\\unc\\"):
        s = "\\\\" + s[8:]
    elif low.startswith("\\\\?\\") or low.startswith("\\\\.\\") or low.startswith("\\??\\"):
        s = s[4:]
    # \\?\GLOBALROOT\Device\HarddiskVolumeN\… · \\?\Volume{…}\… → 드라이브를 알 수 없어 C:\… 로 본다(설치 드라이브)
    m = re.match(r"^(globalroot\\device\\[^\\]+|volume\{[^}]*\})(\\|$)(.*)$", s, re.I)
    if m:
        s = "C:\\" + m.group(3)
    # 관리 공유 \\<아무 이름>\C$\… : 이 컴퓨터 이름·127.1·0x7f000001 같은 다른 표기를 다 가리기 어려우므로
    # 이름과 상관없이 C:\… 로 보고 검사한다(다른 컴퓨터 관리 공유가 막히는 쪽으로 틀림 — 안전한 쪽)
    m = re.match(r"^\\\\([^\\]+)\\([A-Za-z])\$(\\|$)(.*)$", s)
    if m and not (display and not _local_host(m.group(1))):
        s = m.group(2) + ":\\" + m.group(4)
    unc = s.startswith("\\\\")
    drive = ""
    if _DRIVE.match(s):
        drive, s = s[:2], s[2:]
    parts = s.split("\\")
    out = []
    for i, seg in enumerate(parts):
        if ":" in seg:                                    # name::$DATA · name:stream:$DATA → name
            seg = seg.split(":", 1)[0]
        seg = seg.rstrip(" .") if seg not in (".", "..") else seg
        out.append(seg)
    s = "\\".join(out)
    if unc:
        s = "\\\\" + s.lstrip("\\")
    return drive + s


def _home(env: dict | None) -> str:
    e = env or {}
    return e.get("USERPROFILE") or os.path.expanduser("~")


def is_abs(p: str) -> bool:
    s = str(p or "")
    return bool(_DRIVE.match(s)) or s.startswith(("/", "\\"))


def canon(path: str, base: str, env: dict | None = None, keep_case: bool = False) -> str:
    """윈도 규칙으로 절대 경로를 만든 뒤 소문자 · \\ 구분 · . .. 정리(글자만 — 파일을 열지 않음)."""
    s = _clean(path, display=keep_case)
    if s == "~" or s.startswith("~\\"):
        s = _clean(_home(env)) + s[1:]
    if not is_abs(s):
        if _DRIVE.match(s):                               # C:상대 (드라이브만 있고 \ 없음) → 그 드라이브 뿌리로 봄
            s = s[:2] + "\\" + s[2:]
        else:
            s = _clean(base).rstrip("\\") + "\\" + s
    elif s.startswith("\\") and not s.startswith("\\\\") and _DRIVE.match(_clean(base)):
        s = _clean(base)[:2] + s                          # \foo = 작업 폴더 드라이브의 \foo (리눅스 시험 경로 /tmp 는 그대로)
    unc = s.startswith("\\\\")
    drive = ""
    if _DRIVE.match(s):
        drive, s = s[:2], s[2:]
    stack = []
    for seg in s.split("\\"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if stack:
                stack.pop()
            continue
        stack.append(seg)
    head = "\\\\" if unc else (drive + "\\" if drive else "\\")
    out = (head + "\\".join(stack)).rstrip("\\") or head
    return out if keep_case else out.lower()


def norm(p) -> str:
    """예전 이름(README·server 가 씀): 절대 경로 글자 비교용 정리."""
    return canon(p, "\\") if is_abs(_clean(p)) else _clean(p).lower().rstrip("\\")


def resolve(path: str, work_dir: str) -> str:
    """실제로 쓸 절대 경로(운영체제 규칙). 정리 판단은 canon 이 하고, 이것은 실행용."""
    p = str(path or "").strip()
    if not is_abs(p):
        p = os.path.join(work_dir, p)
    if _DRIVE.match(p) and os.name != "nt":
        return p
    return os.path.normpath(os.path.abspath(p))


def _roots(protected, env=None) -> list:
    out = []
    for r in protected or []:
        if not isinstance(r, str) or not r.strip():
            continue
        if is_abs(_clean(r)):
            out.append(canon(r, "\\", env))
            try:
                rr = os.path.realpath(r)
                if rr:
                    c = canon(rr, "\\", env)
                    if c not in out:
                        out.append(c)
            except (OSError, ValueError):
                pass
        else:
            out.append(_clean(r).lower().rstrip("\\"))   # 조각 글자(예: \.claude) — 명령 글 검사용
    return [r for r in out if r]


_SHORT_RX = re.compile(r"^([^~\\]{1,6})~\d+(\.[^\\]*)?$")


def _seg_eq(cs: str, rs: str) -> bool:
    """폴더 이름 하나 비교. 8.3 짧은 이름(APP~1·CHASEO~1)은 앞 글자가 같으면 같은 것으로 본다(안전한 쪽)."""
    if cs == rs:
        return True
    m = _SHORT_RX.match(cs)
    return bool(m) and re.sub(r"[ .]", "", rs).startswith(m.group(1))


def _under(c: str, r: str) -> bool:
    if c == r or c.startswith(r + "\\"):
        return True
    if "~" not in c:
        return False
    cp, rp = c.split("\\"), r.split("\\")
    return len(cp) >= len(rp) and all(_seg_eq(a, b) for a, b in zip(cp, rp))


def _hit(cands, roots) -> bool:
    for r in roots:
        frag = not (r.startswith("\\") or _DRIVE.match(r))
        for c in cands:
            if (frag and r in c) or (not frag and _under(c, r)):
                return True
    return False


def path_protected(path: str, work_dir: str, protected, env: dict | None = None) -> bool:
    """path(상대면 work_dir 기준)가 protected 경로이거나 그 아래면 True(빨간 줄 표시용 — 막지 않음). 링크·정션은 실제 위치로도 본다."""
    cands = [canon(path, work_dir, env)]
    try:
        cands.append(canon(os.path.realpath(resolve(path, work_dir)), "\\", env))
    except (OSError, ValueError):
        pass
    return _hit(cands, _roots(protected, env))


def command_protected(command: str, protected) -> bool:
    """명령 글 안에 protected 경로 글자가 그대로 들어 있는지(정리한 글자 비교, 빨간 줄 표시용). analyze_command 의 한 부분."""
    c = _clean(_PROVIDER_RX.sub("", str(command or ""))).lower()
    c = re.sub(r"\\{2,}", r"\\", c)
    return any(r in c for r in _roots(protected))


def looks_delete(command: str) -> bool:
    return bool(_DELETE_RX.search(str(command or "")))


# ---------------------------------------------------------------------------
# pc_run 명령 읽기
# ---------------------------------------------------------------------------
def _split_statements(cmd: str) -> list:
    return [s for s, _p in _split_pipeline(cmd)]


def _split_pipeline(cmd: str) -> list:
    """[(문장, 앞 문장에서 파이프로 받는지)]"""
    out, cur, q, i = [], [], None, 0
    piped, flags = False, []
    while i < len(cmd):
        ch = cmd[i]
        if q:
            cur.append(ch)
            if ch == q:
                q = None
            i += 1
            continue
        if ch in "'\"":
            q = ch
            cur.append(ch)
        elif ch in ";\n\r|" or cmd.startswith("&&", i):
            out.append("".join(cur))
            flags.append(piped)
            cur = []
            is_pipe = ch == "|" and not cmd.startswith("||", i)
            if cmd.startswith("&&", i) or cmd.startswith("||", i):
                i += 1
            piped = is_pipe
        else:
            cur.append(ch)
        i += 1
    out.append("".join(cur))
    flags.append(piped)
    return [(s.strip(), f) for s, f in zip(out, flags) if s.strip()]


def _tokens(stmt: str) -> list:
    """(글자, 따옴표 종류) 목록. 따옴표 안 글자는 그대로, + 는 따로 낱말."""
    toks, cur, q, kind, i = [], [], None, "", 0
    while i < len(stmt):
        ch = stmt[i]
        if q:
            if ch == q:
                q = None
            else:
                cur.append(ch)
            i += 1
            continue
        if ch in "'\"":
            q = ch
            kind = kind or ch
        elif ch.isspace():
            if cur or kind:
                toks.append(("".join(cur), kind))
            cur, kind = [], ""
        elif ch == ">":
            # 띄어쓰기 없는 넘겨쓰기(x>a · x>>a · 2>a · *>a)도 낱말 가운데서 꺼낸다
            if cur and "".join(cur) in ("1", "2", "3", "4", "5", "6", "*"):
                cur = []
            if cur or kind:
                toks.append(("".join(cur), kind))
            cur, kind = [">"], ""
        elif ch in "+(){}," and not (ch == "," and cur and cur[-1] == "\\"):
            if cur or kind:
                toks.append(("".join(cur), kind))
            cur, kind = [], ""
            toks.append((ch, "op"))
        else:
            cur.append(ch)
        i += 1
    if cur or kind:
        toks.append(("".join(cur), kind))
    return toks


_VAR_RX = re.compile(r"\$(env:[A-Za-z_][\w]*|[A-Za-z_][\w]*)", re.I)


def _expand(text: str, kind: str, vars_: dict, env: dict, cwd: str):
    """변수를 풀어 (풀린 글자, 못 푼 변수 이름 | None). 작은따옴표 안은 그대로."""
    if kind == "'":
        return text, None
    bad = [None]

    def sub(m):
        name = m.group(1).lower()
        if name in vars_:
            v = vars_[name]
            if v is None:
                bad[0] = name
                return m.group(0)
            return v
        if name == "pwd":
            return cwd
        if name in _ENV_KEYS:
            v = (env or {}).get(_ENV_KEYS[name])
            if name in ("home", "env:userprofile", "env:home") and not v:
                v = _home(env)
            if v:
                return v
            bad[0] = name
            return m.group(0)
        if name.split(".")[0] in _NONPATH_VARS:
            return m.group(0)
        bad[0] = name
        return m.group(0)
    return _VAR_RX.sub(sub, text), bad[0]


def _path_like(t: str) -> bool:
    return bool(t) and not t.startswith("-") and not re.match(r"^[a-z][a-z0-9+.-]*://", t, re.I) \
        and not re.fullmatch(r"\d[\d.]*", t) and t not in ("op",)


def _pct_expand(text: str, env: dict):
    """cmd 식 %NAME% 를 풀어 (글자, 못 푼 이름 | None). 대소문자 무시."""
    bad = [None]
    low = {str(k).lower(): v for k, v in (env or {}).items()}

    def sub(m):
        n = m.group(1).lower()
        v = low.get(n)
        if not v and n in ("userprofile", "home"):
            v = _home(env)
        if v:
            return v
        bad[0] = "%" + m.group(1) + "%"
        return m.group(0)
    return _PCT_RX.sub(sub, text), bad[0]


def analyze_command(command: str, work_dir: str, protected, env: dict | None = None, cwd: str | None = None) -> dict:
    """{"touches": bool, "unsure": [이유], "steps": [(명령 이름, [(낱말, 풀린 절대 경로, 대소문자 그대로)], 위치, 위치 그대로)]}

    (CS-FREE-01) 막는 데 쓰지 않는다 — 카드 표시용 읽기만.
    touches = 명령 글에 protected 경로 글자가 들었거나(command_protected), 풀어 본 경로·cd 위치가 그 안이면 True(빨간 줄용).
    unsure  = 끝까지 못 읽은 이유(빨간 줄 「경로를 다 읽지 못했습니다」용)."""
    env = dict(env or {})
    roots = _roots(protected, env)
    res = {"touches": False, "unsure": [], "steps": []}
    loc = canon(cwd or work_dir, work_dir, env)
    loc_d = canon(cwd or work_dir, work_dir, env, True)
    stack = []
    vars_: dict = {}
    if roots and command_protected(command, protected):
        res["touches"] = True
    if _OPAQUE_RX.search(command):
        res["unsure"].append("풀 수 없는 식")
    for stmt, piped in _split_pipeline(command):
        stmt = re.sub(r"\$\{([A-Za-z_][\w]*(?::[A-Za-z_][\w]*)?)\}", r"$\1", stmt)   # ${env:X} → $env:X
        toks = _tokens(stmt)
        if not toks:
            continue
        # 변수 대입 $p = '…'
        m = re.match(r"^\$([A-Za-z_][\w]*)\s*=\s*(.*)$", stmt, re.S)
        if m:
            name = m.group(1).lower()
            rhs = _tokens(m.group(2))
            if len(rhs) == 1 and rhs[0][1] != "op":
                val, bad = _expand(rhs[0][0], rhs[0][1], vars_, env, loc)
                vars_[name] = None if bad else val
                if not bad and _path_like(val) and ("\\" in val or "/" in val) and _hit([canon(val, loc, env)], roots):
                    res["touches"] = True
            else:
                vars_[name] = None
                if any(t == "+" for t, _k in rhs):
                    res["unsure"].append("문자열 이어 붙이기")
            continue
        words = [(t, k) for t, k in toks if k != "op"]
        if any(t == "+" and k == "op" for t, k in toks):
            res["unsure"].append("문자열 이어 붙이기")
        name = words[0][0].lower() if words else ""
        if name.startswith("&") or name == ".":
            res["unsure"].append("다른 명령 불러 실행")
        for t, _k in words:
            if t.lower() in _OPAQUE_WORDS:
                res["unsure"].append("읽을 수 없는 실행(" + t + ")")
        if name.endswith(_SCRIPT_EXT) or (len(words) > 1 and name in ("python", "python.exe", "py", "node", "pwsh",
                                                                       "powershell", "powershell.exe", "pwsh.exe")
                                          and any(w[0].lower().endswith(_SCRIPT_EXT) or w[0] in ("-c", "-e", "-command")
                                                  for w in words[1:])):
            res["unsure"].append("스크립트 안은 읽지 않음")
        paths = []
        skip_next = False
        for idx, (t, k) in enumerate(words):
            raw = t
            if idx == 0 and not k:
                continue                                  # 명령 이름
            if skip_next:
                skip_next = False
                if not (name in ("new-item", "ni") and t.lower() and words[idx - 1][0].lower() == "-name"):
                    continue
            if not k and t.lower() in _VALUE_PARAMS:
                skip_next = True
                continue
            raw = re.sub(r"^(\d|\*)?>{1,2}", "", raw)    # > >> 2> 꺼냄
            mm = re.match(r"^-[A-Za-z]+:(.+)$", raw)    # -Path:값 · -LiteralPath:'값' = 띄어 쓴 것과 같게
            if mm:
                raw = mm.group(1)
            if not _path_like(raw):
                continue
            raw = _ADS_RX.sub("", raw)
            val, bad = _expand(raw, k, vars_, env, loc)
            if bad:
                res["unsure"].append("모르는 변수($" + bad + ")")
                continue
            if "%" in val:
                val, bad = _pct_expand(val, env)
                if bad:
                    res["unsure"].append("모르는 변수(" + bad + ")")
                    continue
            if re.search(r"(^|[\\/])[^\\/]*~\d", val):
                res["unsure"].append("짧은 이름(8.3)")
            c = canon(val, loc, env)
            if _hit([c], roots):
                res["touches"] = True
            paths.append((raw, c, canon(val, loc_d, env, True)))
        # 파이프로 받아 지우기·쓰기·옮기기는 받는 대상을 글로 다 읽을 수 없으므로 언제나 빨간 줄(표시만)
        if piped and name in _PIPE_SINK:
            res["unsure"].append("파이프로 받아 지우기·쓰기")
        res["steps"].append((name, paths, loc, loc_d))
        if name in _LOCATION:
            tgt = next(((c, d) for _t, c, d in paths), None)
            if tgt is not None:
                if name in ("push-location", "pushd"):
                    stack.append((loc, loc_d))
                loc, loc_d = tgt
        elif name in _POPLOC and stack:
            loc, loc_d = stack.pop()
    seen = []
    for u in res["unsure"]:
        if u not in seen:
            seen.append(u)
    res["unsure"] = seen
    return res


# ---------------------------------------------------------------------------
# 카드 굵은 줄: 쉬운 한국어 「무엇을·어디에」
# ---------------------------------------------------------------------------
UNREAD = "명령 실행 — 원문을 꼭 확인하세요"


def _where(d: str, work_c: str, home_c: str) -> str:
    """d = 대소문자 그대로인 절대 경로. 손 폴더·내 폴더 아래면 쉬운 말로."""
    c = d.lower()
    if c == work_c:
        return "손 폴더"
    if c.startswith(work_c + "\\"):
        return "손 폴더의 " + d[len(work_c) + 1:].replace("\\", "/")
    if home_c and c.startswith(home_c + "\\"):
        return "내 폴더의 " + d[len(home_c) + 1:].replace("\\", "/")
    if d.startswith("\\\\"):
        return "다른 컴퓨터 경로 " + d
    return d


def _host(url: str) -> str:
    m = re.match(r"^[a-z]+://([^/\s?#]+)", url, re.I)
    return m.group(1) if m else url


def describe_command(command: str, work_dir: str, env: dict | None = None, cwd: str | None = None) -> str | None:
    """흔한 명령을 쉬운 한국어 한 줄로. 못 풀면 None(→ UNREAD)."""
    env = dict(env or {})
    work_c = canon(work_dir, work_dir, env)
    home_c = canon(_home(env), "\\", env)
    a = analyze_command(command, work_dir, [], env, cwd)
    if any(u != "파이프로 받아 지우기·쓰기" for u in a["unsure"]):
        return None        # 파이프 보수 규칙의 빨간 줄은 붙지만 읽을 수 있는 말은 그대로 보여 준다
    parts, risk = [], []
    prev_d = None
    for (stmt, piped), (name, paths, loc, loc_d) in zip([(s, p) for s, p in _split_pipeline(command)
                                                        if not re.match(r"^\$[A-Za-z_]\w*\s*=", s)], a["steps"]):
        stmt = re.sub(r"\$\{([A-Za-z_][\w]*(?::[A-Za-z_][\w]*)?)\}", r"$\1", stmt)
        n0 = len(parts)
        words = [t for t, k in _tokens(stmt) if k != "op"]
        low = [w.lower() for w in words]
        flags = {w for w in low if w.startswith("-")}
        plain = [d for t, c, d in paths]
        W = lambda c: _where(c, work_c, home_c)   # noqa: E731
        redir = re.search(r"(>>?)\s*(\S+)\s*$", stmt)
        if name in _LOCATION or name in _POPLOC:
            continue
        up = prev_d if piped else None
        prev_d = plain[0] if plain else loc_d
        if name in ("get-childitem", "gci", "dir", "ls"):
            tgt = plain[0] if plain else loc_d
            parts.append(f"{W(tgt)} 파일 " + ("이름 보기" if "-name" in flags else "목록 보기"))
        elif name in ("remove-item", "rm", "del", "erase", "ri", "rd", "rmdir"):
            tail = " 폴더째 지우기" if ({"-recurse", "-r"} & flags or name in ("rd", "rmdir")) else " 지우기"
            if not plain and up:
                parts.append(f"{W(up)} 안의 항목" + tail)        # … | Remove-Item
            elif not plain:
                return None
            else:
                parts.append(", ".join(W(c) for c in plain[:3]) + tail)
        elif name in ("copy-item", "cp", "copy", "cpi", "move-item", "mv", "move", "mi"):
            if len(plain) < 2:
                return None
            verb = "복사하기" if name in ("copy-item", "cp", "copy", "cpi") else "옮기기"
            parts.append(f"{W(plain[0])} → {W(plain[1])} {verb}")
        elif name in ("rename-item", "ren", "rni"):
            if len(paths) < 2:
                return None
            parts.append(f"{W(plain[0])} 이름 바꾸기 → {words[-1]}")
        elif name in ("set-content", "sc", "add-content", "ac", "out-file"):
            if not plain:
                return None
            verb = "에 글 덧붙이기" if name in ("add-content", "ac") or "-append" in flags else "에 글 쓰기"
            parts.append(W(plain[0]) + verb)
        elif name in ("new-item", "ni", "mkdir", "md"):
            if not plain:
                return None
            kind = "폴더" if name in ("mkdir", "md") or "directory" in low else "파일"
            parts.append(f"{W(plain[0])} {kind} 만들기")
        elif name in ("get-content", "gc", "cat", "type"):
            if not plain:
                return None
            parts.append(W(plain[0]) + " 내용 읽기")
        elif name in ("test-path",):
            if not plain:
                return None
            parts.append(W(plain[0]) + " 있는지 확인")
        elif name in ("invoke-webrequest", "iwr", "curl", "wget", "invoke-restmethod", "irm"):
            url = next((w for w in words if re.match(r"^https?://", w, re.I)), None)
            if not url:
                return None
            out = None
            for i, w in enumerate(low):
                if w in ("-outfile", "-o") and i + 1 < len(words):
                    out = canon(words[i + 1], loc_d, env, True)
            parts.append(f"인터넷({_host(url)})에서 " + (f"내려받아 {W(out)}에 저장" if out else "글 받아 오기"))
        elif name == "git":
            if len(low) > 1 and low[1] == "clone":
                url = next((w for w in words[2:] if re.match(r"^https?://", w, re.I)), None)
                if not url:
                    return None
                repo = url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
                parts.append(f"git 저장소 {repo} 받아 오기")
            elif len(low) > 1 and low[1] in ("pull", "status", "log", "fetch"):
                parts.append({"pull": "git 저장소 새로 받기", "status": "git 상태 보기", "log": "git 기록 보기",
                              "fetch": "git 새 기록 확인"}[low[1]])
            else:
                return None
        elif name in ("pip", "pip3", "pip.exe") or (name in ("python", "py", "python.exe") and low[1:3] == ["-m", "pip"]):
            i = low.index("install") if "install" in low else -1
            if i < 0:
                return None
            pk = [w for w in words[i + 1:] if not w.startswith("-")]
            parts.append("파이썬 꾸러미 설치 — " + (" ".join(pk[:3]) if pk else "목록 파일"))
        elif name in ("echo", "write-output", "write-host"):
            if redir:
                c = canon(redir.group(2), loc_d, env, True)
                parts.append(W(c) + ("에 글 덧붙이기" if redir.group(1) == ">>" else "에 글 쓰기"))
            else:
                parts.append("글 한 줄 보여 주기")
        elif name in ("get-process", "ps", "gps", "tasklist"):
            parts.append("실행 중인 프로그램 보기")
        elif name in ("stop-process", "kill", "spps", "taskkill"):
            parts.append("프로그램 끄기 — " + " ".join(words[1:3]))
        elif name in ("sleep", "start-sleep"):
            parts.append("잠깐 기다리기")
        else:
            return None
        if redir and name not in ("echo", "write-output", "write-host"):
            parts[-1] += f" (결과를 {W(canon(redir.group(2), loc_d, env, True))}에 저장)"
        if len(parts) > n0:
            risk.append(name in _RISKY or bool(redir))
    if not parts:
        return None
    if len(parts) > 2:
        # 접을 때 쓰기·지우기·내려받기·설치는 숨기지 않는다(그 줄은 다 드러내고 나머지만 「외 N가지」)
        shown = [p for p, r in zip(parts, risk) if r][:4] or parts[:2]
        rest = len(parts) - len(shown)
        return " · ".join(shown) + (f" 외 {rest}가지" if rest else "")
    return " · ".join(parts)
