# -*- coding: utf-8 -*-
"""작업용 깃허브·버셀(㉓) — 차선우가 만든 결과물을 사용자이 정하신 작업용 계정에만 올린다. 백업(㉔)도 이 깃허브 길을 쓴다.

지키는 선
- 열쇠는 data/connectors/work_sites.json 에만. 화면·기록·카드·두뇌 글에는 끝 4자만. 넣는 자리는 메인 PC 화면(8091)뿐.
- 열쇠는 그 사이트의 API 주소(api.github.com · api.vercel.com)에만 보낸다. 다른 주소로 넘기는 응답(리다이렉트)은 따라가지 않는다.
- 회사 저장소(주인 vtm50park-art · 이름 brain)는 주소를 어떻게 적어도 거부한다.
- 올리기·배포는 매번 ✅. 강제 덮어쓰기·저장소 만들기·지우기·공개 바꾸기는 만들지 않았다.
주소·칸 이름은 GitHub REST(2022-11-28)·Vercel REST 문서대로다. 실제 사이트에는 아직 한 번도 부르지 않았다.
"""
import base64
import hashlib
import http.client
import json
import os
import re
import ssl
import threading
import time
import urllib.parse

import key_scan
from key_scan import KEY_RX, SKIP_FILE, Look  # noqa: F401 — 다른 파일이 여기서 가져다 쓴다

FNS = {"work_upload", "work_deploy"}
LABEL = {"work_upload": "깃허브에 올리기", "work_deploy": "버셀에 배포하기"}
ARG_KEYS = {"work_upload": ("repo", "folder", "to", "message"), "work_deploy": ("folder", "name")}
API = {"github": "https://api.github.com", "vercel": "https://api.vercel.com"}
SITE_KO = {"github": "깃허브", "vercel": "버셀"}
OURS_OWNER, OURS_NAME = "vtm50park-art", "brain"
REFUSE_OURS = "회사 저장소에는 올리지 않습니다. 작업용 계정의 저장소를 적어 주세요."
MAX_FILES, MAX_FILE, MAX_ALL = 400, 25 * 1024 * 1024, 100 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".vercel", ".next", ".cache"}

# 열쇠·비밀번호처럼 보이는 줄
SECRET_RX = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|vc[pkair]_[A-Za-z0-9]{16,}|hf_[A-Za-z0-9]{12,}|(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}|sb[ps]_[A-Za-z0-9_\-]{16,}|sk_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{12,}|AIza[0-9A-Za-z_\-]{20,}"
    r"|xox[abprs]-[A-Za-z0-9\-]{10,}|GOCSPX-[A-Za-z0-9_\-]{10,}|ya29\.[A-Za-z0-9_\-]{10,}|(?<![A-Za-z0-9_\-])eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY)"
    r"|(?i:(?:비밀\s*번호|비번|패스\s*워드|암호|인증\s*번호|접근\s*열쇠|열쇠\s*값|주민\s*(?:등록\s*)?번호|계좌\s*번호|카드\s*번호|\bpassword|\bpasswd|\bpw\b|\bpwd\b|\bsecret\b|\btoken\b|api[_\s\-]*key|access[_\s\-]*key|\bbearer\b)\s*(?:은|는|이|가|을|를|:|=|\"|'|\s){1,4}\s*[\"'「]?(?=[^\s]{0,64}[A-Za-z0-9!@#$%^&*])[A-Za-z0-9!@#$%^&*_+=./\-]{4,})"
    r"|\b\d{6}-[1-4]\d{6}\b|\b\d{4}[ \-]\d{4}[ \-]\d{4}[ \-]\d{4}\b")
_LONG = re.compile(r"(?<![A-Za-z0-9/+_\-])[A-Za-z0-9+_\-]{32,}(?![A-Za-z0-9/+_\-])")


# 백업에서 더 빼는 것: 계좌·전화번호·메일 주소(날짜는 아니다)
_CONTACT = re.compile(r"(?<!\d)(?:\+82[ \-]?)?0?1[016789][ .\-]?\d{3,4}[ .\-]?\d{4}(?!\d)|(?<!\d)0(?:2|[3-6]\d|70|80)[ .\-)]\s?\d{3,4}[ .\-]\d{4}(?!\d)"
                      r"|(?<![\d\-])(?!(?:19|20)\d\d-\d{1,2}-\d{1,2}(?![\d\-]))\d{2,6}-\d{2,8}-\d{2,8}(?:-\d{1,6})?(?![\d\-])|(?:계좌|통장|입금)[^\n]{0,24}?\d[\d \-]{7,}|[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}\.[A-Za-z0-9\-]+")


def private_line(t: str) -> bool:
    """백업에 올리지 않을 줄: 열쇠·비밀번호 꼴에 더해 계좌·전화번호·메일 주소."""
    return looks_secret(t) or bool(_CONTACT.search(str(t or "")))


def looks_secret(t: str) -> bool:
    """열쇠·비밀번호처럼 보이는가. 모르면 그렇다고 본다(백업에서 한 줄 빠지는 쪽이 새는 것보다 낫다)."""
    t = str(t or "")
    if SECRET_RX.search(t):
        return True
    return any(re.search(r"\d", m) and re.search(r"[A-Za-z]", m) for m in _LONG.findall(t) if not re.fullmatch(r"[0-9a-f]{32,64}", m) or re.search(r"(?i)key|token|토큰|열쇠|비밀|비번|암호", t))


class SiteError(Exception):
    pass


def repo_of(raw) -> str:
    """저장소를 어떻게 적어도 「주인/이름」 하나로. 깃허브 저장소로 읽을 수 없으면 SiteError, 회사 저장소면 SiteError(REFUSE_OURS)."""
    t = str(raw or "").strip().strip("<>\"'")
    for _ in range(3):                                    # %62rain 처럼 감춘 글자
        u = urllib.parse.unquote(t)
        if u == t:
            break
        t = u
    t = t.replace("\\", "/")
    m = re.match(r"(?i)^(?:git\+)?(?:(?:https?|ssh|git)://)?(?:[^/@\s]+@)?(?:www\.|api\.|raw\.|codeload\.|ssh\.)?(github\.com|githubusercontent\.com|raw\.githubusercontent\.com)(?::\d+)?[:/]+(.+)$", t)
    if m:
        t = m.group(2)
        t = re.sub(r"(?i)^repos/", "", t)
    elif re.search(r"://|@|^[^/]*\.[a-z]{2,}/.*/", t, re.I):
        raise SiteError("깃허브 저장소 주소가 아닙니다. 「계정/저장소」 로 적어 주세요.")
    t = re.split(r"[?#]", t)[0]
    parts = [x for x in t.split("/") if x not in ("", ".")]
    if len(parts) < 2 or ".." in parts:
        raise SiteError("저장소는 「계정/저장소」 로 적어 주세요.")
    owner, name = parts[0].strip(), parts[1].strip()
    while name.lower().endswith(".git"):
        name = name[:-4]
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9\-]{0,38})", owner) or not re.fullmatch(r"[A-Za-z0-9._\-]{1,100}", name) or name in (".", ".."):
        raise SiteError("저장소 이름을 읽지 못했습니다. 「계정/저장소」 로 적어 주세요.")
    if ours(owner, name):
        raise SiteError(REFUSE_OURS)
    return f"{owner}/{name}"


def ours(owner: str, name: str) -> bool:
    return str(owner).strip().lower() == OURS_OWNER or str(name).strip().lower().rstrip(".") == OURS_NAME


# ---------------- 회사 저장소를 받아 둔 폴더인가 ----------------
NO_ORIGIN = "깃 작업 사본인데 어느 저장소 것인지 읽지 못해 올리지 않습니다"


def _git_conf(path: str, depth=0) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        t = f.read()
    for p in re.findall(r"(?im)^\s*path\s*=\s*\"?([^\"\r\n]+)", t) if depth < 3 and re.search(r"(?im)^\s*\[include", t) else []:
        q = os.path.expanduser(p.strip())
        q = q if os.path.isabs(q) else os.path.join(os.path.dirname(path), q)
        if os.path.isfile(q):
            t += "\n" + _git_conf(q, depth + 1)
    return t


def git_origin(folder: str):
    """이 폴더가 깃 사본이면 원격을 읽어 본다. 회사 것이거나 읽을 수 없으면 SiteError. 깃 사본이 아니면 그냥 돌아온다."""
    dot = os.path.join(folder, ".git")
    if not os.path.lexists(dot):
        try:                                             # (알맹이만 받아 둔 bare 사본도 본다 — HEAD 의 글까지 깃 꼴일 때만)
            with open(os.path.join(folder, "HEAD"), "r", encoding="utf-8", errors="replace") as f:
                bare = re.match(r"ref: \S+\s*$|[0-9a-f]{40,64}\s*$", f.read(300))
        except OSError:
            bare = None
        if not (bare and os.path.isdir(os.path.join(folder, "objects")) and (os.path.isfile(os.path.join(folder, "config")) or os.path.isdir(os.path.join(folder, "refs")))):
            return
        dot = folder
    name = os.path.basename(folder) or folder
    try:
        for _ in range(4):                               # 워크트리·하위 저장소: .git 이 다른 곳을 가리키는 글 파일
            if os.path.isdir(dot):
                break
            with open(dot, "r", encoding="utf-8", errors="replace") as f:
                m = re.match(r"\s*gitdir:\s*(.+)", f.read(4096))
            if not m:
                raise OSError()
            p = m.group(1).strip()
            p = p if os.path.isabs(p) or re.match(r"^[A-Za-z]:[\\/]", p) else os.path.join(os.path.dirname(dot), p)
            if ours_in(p):
                raise SiteError(f"회사 저장소를 받아 둔 폴더라 올리지 않습니다: {name}")
            dot = p
        common = os.path.join(dot, "commondir")
        if os.path.isfile(common):
            with open(common, "r", encoding="utf-8") as f:
                dot = os.path.normpath(os.path.join(dot, f.read().strip()))
        t = _git_conf(os.path.join(dot, "config"))
    except SiteError:
        raise
    except OSError:
        raise SiteError(f"{NO_ORIGIN}: {name}")
    for f, only in (("FETCH_HEAD", ""), (os.path.join("logs", "HEAD"), "clone: from")):      # 원격을 지운 사본도 받아 온 곳은 여기 남는다
        try:
            with open(os.path.join(dot, f), "r", encoding="utf-8", errors="replace") as x:
                t += "\n" + "\n".join("# " + y for y in x.read(65536).splitlines() if only in y)
        except OSError:
            pass
    glob = ""
    for home in (os.path.expanduser("~/.gitconfig"), os.path.expanduser("~/.config/git/config")):      # 줄여 적기(insteadOf)는 사용자 설정에도 있다
        try:
            g = _git_conf(home)
        except OSError:
            continue
        glob += "\n" + "\n".join(re.findall(r"(?ims)^\s*\[url\s[^\]]*\][^\[]*", g))
    if ours_in(t):
        raise SiteError(f"회사 저장소를 받아 둔 폴더라 올리지 않습니다: {name}")
    subs = [(x.strip(), m.group(1)) for m in re.finditer(r"(?ims)^\s*\[url\s+\"([^\"]+)\"\s*\]([^\[]*)", t + glob) for x in re.findall(r"(?im)^\s*(?:push)?insteadof\s*=\s*\"?([^\"\r\n]+)", m.group(2))]
    for u in re.findall(r"(?im)^\s*(?:push)?url\s*=\s*\"?([^\"\r\n]+)", t):
        u = u.strip()
        full = [b + u[len(a):] for a, b in subs if a and u.startswith(a)] or [u]
        for x in full:
            host = re.match(r"(?i)^(?:[a-z+]+://)?(?:[^/@\s]+@)?([^/:\s]+)(?::\d+)?[:/]", x)
            if ours_in(x):
                raise SiteError(f"회사 저장소를 받아 둔 폴더라 올리지 않습니다: {name}")
            if re.match(r"^[A-Za-z]:[\\/]|^[/\\.~]", x) or x.lower().startswith("file:"):
                raise SiteError(f"깃 원격이 이 PC 안의 다른 폴더라 어느 저장소 것인지 확인할 수 없어 올리지 않습니다: {name}")
            if not host or "." not in host.group(1):
                raise SiteError(f"깃 원격 주소가 이 PC 만 아는 줄임 이름(ssh 별명)이라 어느 저장소 것인지 확인할 수 없어 올리지 않습니다: {name}")
            try:
                repo_of(x)
            except SiteError as e:
                if str(e) == REFUSE_OURS:
                    raise SiteError(f"회사 저장소를 받아 둔 폴더라 올리지 않습니다: {name}")


def ours_in(t: str) -> bool:
    """이 글(주소·경로·깃 설정)에 회사 계정 이름이나 회사 저장소 「brain」 의 사본 자리가 보이는가."""
    s = str(t or "")
    for _ in range(3):
        s = urllib.parse.unquote(s)
    s = s.replace("\\", "/").lower()
    return OURS_OWNER in s or bool(re.search(r"/brain(?:\.git)?/(?:\.git/)?(?:worktrees|modules)/|/brain(?:\.git)?/\.git\b", s))


class ScopeChanged(SiteError):
    """카드에 보여 드린 공개 범위와 지금이 다르다."""


def scope(o: dict) -> str:
    return "private" if o.get("private") is True and str(o.get("visibility") or "private") == "private" else "public"


class Http:
    """한 사이트의 API 주소에만 말하는 연결. 리다이렉트를 따라가지 않는다."""

    def __init__(self, site: str, token: str, base: str = "", timeout=30):
        u = urllib.parse.urlsplit(base or API[site])
        if (u.scheme, u.hostname) != ("https", urllib.parse.urlsplit(API[site]).hostname) and u.hostname not in ("127.0.0.1", "localhost"):
            raise SiteError("열쇠를 보낼 수 없는 주소입니다.")      # 시험용 가짜 서버(이 컴퓨터 자신)만 예외
        self.site, self.token, self.u, self.timeout = site, token, u, timeout

    def call(self, method, path, body=None, headers=None, raw=None, ok=(200, 201)):
        if not path.startswith("/") or "://" in path or "\r" in path or "\n" in path:
            raise SiteError("주소가 잘못되었습니다.")
        c = http.client.HTTPSConnection(self.u.hostname, self.u.port or 443, timeout=self.timeout, context=ssl.create_default_context()) if self.u.scheme == "https" \
            else http.client.HTTPConnection(self.u.hostname, self.u.port, timeout=self.timeout)
        h = {"Authorization": "Bearer " + self.token, "User-Agent": "chaseonu-app", "Accept": "application/vnd.github+json" if self.site == "github" else "application/json"}
        if self.site == "github":
            h["X-GitHub-Api-Version"] = "2022-11-28"
        data = raw
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        try:
            c.request(method, path, data, h)
            r = c.getresponse()
            txt = r.read(16 * 1024 * 1024)
        except (OSError, http.client.HTTPException) as e:
            raise SiteError(f"{SITE_KO[self.site]}에 닿지 못했습니다({type(e).__name__}). 인터넷을 확인하신 뒤 다시 해 주세요.")
        finally:
            c.close()
        try:
            o = json.loads(txt.decode("utf-8")) if txt else {}
        except ValueError:
            o = {}
        if r.status in ok:
            return r.status, o
        if 300 <= r.status < 400:
            raise SiteError("그 저장소는 다른 주소로 옮겨져 있어 올리지 않았습니다. 지금 주소를 적어 주세요.")
        if r.status == 401:
            raise SiteError(f"{SITE_KO[self.site]} 열쇠가 맞지 않습니다 — 메인 PC 화면 설정의 「작업용 깃허브·버셀」 에 새 열쇠를 넣어 주세요.")
        e = SiteError(f"{SITE_KO[self.site]}가 거절했습니다({r.status}). " + ("열쇠에 쓰기 권한이 있는지 확인해 주세요." if r.status == 403 else ""))
        e.status = r.status
        raise e


def github_repo(h: Http, repo: str, must_private=False) -> dict:
    """올리기 직전에 저장소를 API 로 본다: 진짜 이름이 적은 것과 같은가 · 회사 것이 아닌가 · (백업이면) 비공개인가."""
    try:
        _s, o = h.call("GET", "/repos/" + repo)
    except SiteError as e:
        if getattr(e, "status", 0) == 404:
            raise SiteError("그 저장소가 없거나 넣으신 열쇠로는 볼 수 없습니다.")
        raise
    full = str(o.get("full_name") or "")
    own = str((o.get("owner") or {}).get("login") or full.split("/")[0])
    chain = [full] + [str((o.get(k) or {}).get("full_name") or "") for k in ("parent", "source")]
    if ours(own, full.split("/")[-1]) or any(ours(*x.split("/", 1)) for x in chain if "/" in x):
        raise SiteError(REFUSE_OURS)
    if full.lower() != repo.lower():
        raise SiteError("적으신 저장소와 깃허브가 알려 준 저장소가 달라 올리지 않았습니다.")
    if must_private and not (o.get("private") is True and str(o.get("visibility") or "private") == "private"):
        raise SiteError("그 저장소가 비공개인지 확인되지 않아 올리지 않았습니다. 비공개 저장소만 씁니다.")
    if (o.get("permissions") or {}).get("push") is False:
        raise SiteError("넣으신 열쇠에는 그 저장소에 쓰는 권한이 없습니다.")
    if o.get("archived"):
        raise SiteError("보관 처리된 저장소라 올릴 수 없습니다.")
    return o


def github_put(h: Http, repo: str, files: dict, message: str, must_private=False, step=None, stop=None, shown="") -> dict:
    """files {저장소 안 자리: 바이트} 를 커밋 하나로. 있던 파일은 새 커밋으로 덮고(지난 것은 기록에 남음) 다른 파일은 건드리지 않는다. 강제 덮어쓰기 없음."""
    def same_scope(o_):
        if shown and scope(o_) != shown:
            raise ScopeChanged("카드에 보여 드린 뒤 저장소가 " + ("공개로" if shown == "private" else "비공개로") + " 바뀌어 올리지 않았습니다.")
        return o_
    o = same_scope(github_repo(h, repo, must_private))
    br = str(o.get("default_branch") or "main")
    if not re.fullmatch(r"[A-Za-z0-9._/\-]{1,200}", br):
        raise SiteError("저장소의 가지 이름을 읽지 못했습니다.")
    ref = f"/repos/{repo}/git/ref/heads/{br}"

    def head():
        try:
            return h.call("GET", ref)[1]["object"]["sha"]
        except SiteError as e:
            if getattr(e, "status", 0) in (404, 409):
                return None
            raise
    items = sorted(files.items())
    if head() is None:                                    # 빈 저장소: 첫 파일 하나로 가지를 만든다
        p, b = items[0]
        h.call("PUT", f"/repos/{repo}/contents/{urllib.parse.quote(p)}", {"message": message, "content": base64.b64encode(b).decode("ascii"), "branch": br})
    tree = []
    for i, (p, b) in enumerate(items, 1):
        if stop is not None and stop.is_set():
            raise SiteError("중단했습니다. 저장소에는 반영되지 않았습니다.")
        if step:
            step(i, len(items), "올리는 중")
        tree.append({"path": p, "mode": "100644", "type": "blob", "sha": h.call("POST", f"/repos/{repo}/git/blobs", {"content": base64.b64encode(b).decode("ascii"), "encoding": "base64"})[1]["sha"]})
    for turn in (1, 2):                                   # 그 사이 다른 커밋이 들어왔으면 그 위에 한 번만 다시(덮어쓰지 않는다)
        base = head()
        if not base:
            raise SiteError("저장소의 가지를 찾지 못해 올리지 않았습니다.")
        bt = h.call("GET", f"/repos/{repo}/git/commits/{base}")[1]["tree"]["sha"]
        t = h.call("POST", f"/repos/{repo}/git/trees", {"base_tree": bt, "tree": tree})[1]["sha"]
        if t == bt:
            return {"commit": base, "same": True, "url": f"https://github.com/{repo}", "private": o.get("private") is True}
        cm = h.call("POST", f"/repos/{repo}/git/commits", {"message": message, "tree": t, "parents": [base]})[1]["sha"]
        same_scope(github_repo(h, repo, must_private))    # 반영 직전에 한 번 더
        try:
            h.call("PATCH", f"/repos/{repo}/git/refs/heads/{br}", {"sha": cm, "force": False})
            return {"commit": cm, "same": False, "url": f"https://github.com/{repo}", "private": o.get("private") is True}
        except SiteError as e:
            if getattr(e, "status", 0) != 422 or turn == 2:
                raise
    raise SiteError("올리지 못했습니다.")


def vercel_deploy(h: Http, name: str, files: dict, step=None, stop=None, wait=300) -> dict:
    rows = []
    for i, (p, b) in enumerate(sorted(files.items()), 1):
        if stop is not None and stop.is_set():
            raise SiteError("중단했습니다. 배포하지 않았습니다.")
        if step:
            step(i, len(files), "파일 올리는 중")
        sha = hashlib.sha1(b).hexdigest()
        h.call("POST", "/v2/files", raw=b, headers={"Content-Type": "application/octet-stream", "x-vercel-digest": sha, "Content-Length": str(len(b))})
        rows.append({"file": p, "sha": sha, "size": len(b)})
    _s, o = h.call("POST", "/v13/deployments", {"name": name, "files": rows, "projectSettings": {"framework": None}})
    did, state, end = str(o.get("id") or ""), str(o.get("readyState") or o.get("status") or ""), time.time() + wait
    while state in ("QUEUED", "BUILDING", "INITIALIZING", "") and did and time.time() < end and not (stop is not None and stop.is_set()):
        if step:
            step(None, None, "버셀이 준비하는 중")
        time.sleep(1.0)
        _s, o2 = h.call("GET", "/v13/deployments/" + urllib.parse.quote(did, safe=""))
        o.update(o2)
        state = str(o2.get("readyState") or o2.get("status") or "")
    if state in ("ERROR", "CANCELED"):
        raise SiteError("버셀이 배포를 마치지 못했습니다" + (f" — {str(o.get('errorMessage') or '')[:160]}" if o.get("errorMessage") else "") + ".")
    host = str(o.get("url") or "")
    if not re.fullmatch(r"[A-Za-z0-9.\-]+", host):
        raise SiteError("버셀이 주소를 알려 주지 않았습니다.")
    return {"url": "https://" + host, "id": did, "ready": state == "READY"}


class WorkSites:
    SITES = ("github", "vercel")

    def __init__(self, app, mask):
        self.app, self.mask, self.lock, self.scan_lock = app, mask, threading.RLock(), threading.Lock()
        self.path = os.path.join(os.path.abspath(app.cfg["data_dir"]), "connectors", "work_sites.json")

    # ---------------- 열쇠 ----------------
    def raw(self) -> dict:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                o = json.load(f)
            return {k: str(o.get(k) or "") for k in self.SITES} if isinstance(o, dict) else {}
        except (OSError, ValueError):
            return {}

    def keys(self) -> list:
        return [v for v in self.raw().values() if len(v) >= 8]

    def public(self) -> dict:
        r = self.raw()
        return {k: {"set": bool(r.get(k)), "mask": self.mask(r.get(k))} for k in self.SITES}

    def save(self, body: dict) -> dict:
        with self.lock:
            r = {k: self.raw().get(k, "") for k in self.SITES}
            for k in self.SITES:
                if k not in body:
                    continue
                v = body[k]
                if not isinstance(v, str) or (v.strip() and (len(v.strip()) > 400 or len(v.strip()) < 8 or not re.fullmatch(r"[\x21-\x7e]+", v.strip()))):
                    raise ValueError("bad_key")
                r[k] = v.strip()
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(r, f)
            os.replace(tmp, self.path)
        self.app.log("work_keys", github=int(bool(r["github"])), vercel=int(bool(r["vercel"])))
        return self.public()

    def http(self, site: str) -> Http:
        k = self.raw().get(site)
        if not k:
            raise SiteError(f"작업용 {SITE_KO[site]} 열쇠가 없습니다 — 메인 PC 화면 설정의 「작업용 깃허브·버셀」 에 넣어 주세요.")
        return Http(site, k, str(self.app.cfg["tools"].get(f"work_{site}_api") or ""))

    # ---------------- 두뇌에게 보일 도구(열쇠를 넣으신 뒤에만) ----------------
    def specs(self) -> dict:
        r, out = self.raw(), {}
        S = lambda d, p, q: {"description": d, "schema": {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in p.items()}, "required": q}}  # noqa: E731
        if r.get("github"):
            out["work_upload"] = S("만든 결과물 폴더(또는 파일)를 본부장님의 작업용 깃허브 저장소에 올리는 ✅ 카드를 띄운다. 회사 저장소에는 올리지 않는다.",
                                   {"repo": "계정/저장소", "folder": "올릴 폴더나 파일 경로", "to": "저장소 안 폴더(비우면 맨 위)", "message": "무엇을 올리는지 한국어 한 줄"}, ["repo", "folder"])
        if r.get("vercel"):
            out["work_deploy"] = S("만든 웹 결과물 폴더(index.html 이 든)를 작업용 버셀에 배포하는 ✅ 카드를 띄운다. 끝나면 주소가 나온다.",
                                   {"folder": "배포할 폴더 경로", "name": "버셀 프로젝트 이름(영어 소문자·숫자·-)"}, ["folder", "name"])
        return {k: {"fn": k, "mcp_name": k, "group": "work_hands", "label": LABEL[k], "busy": "확인 카드 준비 중", "server": "builtin:work_hands", "row": None, "description": v["description"], "schema": v["schema"]} for k, v in out.items()}

    # ---------------- 올릴 파일 ----------------
    def gather(self, folder: str) -> tuple:
        """(기준 폴더, {자리: 전체 경로}, 뺀 것 이름들). 앱 폴더·data 폴더·회사 저장소 사본은 거부."""
        app = self.app
        if not isinstance(folder, str) or not folder.strip():
            raise SiteError("올릴 폴더를 적어 주세요.")
        p = folder.strip().strip("\"'")
        root = os.path.realpath(p if os.path.isabs(p) else os.path.join(app.cfg["tools"]["pc_work_dir"], p))
        if not os.path.exists(root):
            raise SiteError(f"그 폴더가 없습니다: {root}")
        for bad, nm in ((os.path.realpath(app.cfg["data_dir"]), "차선우 데이터 폴더"), (os.path.realpath(os.path.dirname(os.path.abspath(__file__))), "차선우 앱 폴더")):
            if os.path.commonpath([os.path.normcase(root), os.path.normcase(bad)]) in (os.path.normcase(bad), os.path.normcase(root)) if os.path.splitdrive(root)[0].lower() == os.path.splitdrive(bad)[0].lower() else False:
                raise SiteError(f"{nm}는 올리지 않습니다.")
        up = root if os.path.isdir(root) else os.path.dirname(root)
        while True:                                       # 회사 저장소를 받아 둔 폴더의 안쪽인가(맨 위까지)
            git_origin(up)
            if os.path.dirname(up) == up:
                break
            up = os.path.dirname(up)
        files, skipped, total = {}, [], 0
        if os.path.isfile(root):
            walk = [(os.path.dirname(root), [], [os.path.basename(root)])]
            base = os.path.dirname(root)
        else:
            walk, base = os.walk(root), root
        mine = None                                       # data 폴더 파일의 번호(하드링크 찾기 — 이름이 둘인 파일이 있을 때만 센다)
        for d, ds, fs in walk:
            if d != root and os.path.isdir(root):
                git_origin(d)                             # 안쪽 어디에 회사 저장소 사본이 있어도
            ds[:] = sorted(x for x in ds if x not in SKIP_DIRS and not os.path.islink(os.path.join(d, x)) and os.path.realpath(os.path.join(d, x)).startswith(os.path.realpath(d)))
            for n in sorted(fs):
                full = os.path.join(d, n)
                rel = os.path.relpath(full, base).replace(os.sep, "/")
                if os.path.islink(full) or SKIP_FILE.match(n):
                    skipped.append(rel)
                    continue
                st = os.stat(full)
                if st.st_nlink > 1:
                    if mine is None:
                        mine = {(s.st_dev, s.st_ino) for dd, _x, ff in os.walk(app.cfg["data_dir"]) for s in (os.stat(os.path.join(dd, f), follow_symlinks=False) for f in ff if os.path.exists(os.path.join(dd, f)))}
                    if (st.st_dev, st.st_ino) in mine:
                        raise SiteError(f"차선우 데이터 폴더의 파일과 이어진 파일이 있어 올리지 않습니다: {rel}")
                size = st.st_size
                total += size
                if size > MAX_FILE or total > MAX_ALL or len(files) >= MAX_FILES:
                    raise SiteError(f"한 번에 올릴 수 있는 크기를 넘습니다(파일 {MAX_FILES}개 · 한 파일 25MB · 모두 100MB 까지). 폴더를 나눠 주세요.")
                files[rel] = full
        return base, files, skipped

    def read(self, files: dict) -> dict:
        """내용을 읽는다(검사는 look 에서) → {자리: 바이트}."""
        out = {}
        for rel, full in files.items():
            with open(full, "rb") as f:
                b = f.read(MAX_FILE + 1)
            if len(b) > MAX_FILE:
                raise SiteError(f"파일 하나는 25MB 까지입니다: {rel}")
            out[rel] = b
        return out

    def look(self, data: dict, quick=False) -> dict:
        """떨어진 프로세스에서 열쇠 찾기. 분명한 열쇠가 있으면 SiteError, 아니면 {unseen, soft}. quick = 분명한 것만(✅ 뒤 — 내용은 카드 때와 같음을 확인한 다음)."""
        with self.scan_lock:                              # 큰 폴더 둘을 한꺼번에 들고 있지 않게 하나씩
            try:
                r = key_scan.scan(data, self.app._saved_keys(), list(getattr(getattr(self.app, "browser", None), "secrets", None) or []), quick)
            except key_scan.ScanError as e:
                if str(e) == "time":
                    raise SiteError("열쇠가 들었는지 20초 안에 다 확인하지 못해 올리지 않습니다. 폴더를 나눠 다시 올려 주세요.")
                raise SiteError("올릴 파일 안을 검사하지 못해 올리지 않습니다. 다시 말씀해 주세요.")
        if r["bad"]:
            raise SiteError("열쇠나 비밀번호처럼 보이는 글이 든 파일이 있어 올리지 않습니다" + ("(파일 이름에 있습니다)." if r["name"] else f": {r['bad']}"))
        return r

    @staticmethod
    def soft_line(soft: dict) -> str:
        """카드의 빨간 줄: 비밀번호처럼 보이는 글이 몇 곳인지 · 파일과 줄 번호(값은 적지 않는다)."""
        n = sum(len(v) for v in soft.values())
        rows = [k.rsplit("/", 1)[-1] + (f" {'·'.join(str(x) for x in v[:3])}" + (" 외" if len(v) > 3 else "") + "번째 줄" if v[0] else " (묶음 안)") for k, v in sorted(soft.items())]
        return f"진짜 비밀번호면 올리지 마세요 — 비밀번호처럼 보이는 글 적어도 {n}곳: " + ", ".join(rows[:2]) + (f" 외 파일 {len(rows) - 2}개" if len(rows) > 2 else "")

    @staticmethod
    def stamp(data: dict) -> str:
        return hashlib.sha256("\n".join(f"{k} {hashlib.sha256(v).hexdigest()}" for k, v in sorted(data.items())).encode()).hexdigest()

    # ---------------- 카드 ----------------
    def prepare(self, fn: str, args: dict) -> tuple:
        """→ (거절 글 | None, 이유, 카드 정보). 저장소·파일은 카드를 띄우기 전에 다 본다."""
        site = "github" if fn == "work_upload" else "vercel"
        shown = ""
        try:
            h = self.http(site)
            rows = []
            if fn == "work_upload":
                repo = repo_of(args.get("repo"))
                o = github_repo(h, repo)
                to = "/".join(x for x in str(args.get("to") or "").replace("\\", "/").split("/") if x not in ("", "."))
                if ".." in to.split("/") or (to and to.split("/")[0].lower() == ".git") or KEY_RX.search(to):
                    raise SiteError("저장소 안 폴더 이름이 잘못되었습니다.")
                shown = scope(o)
                msg = re.sub(r"\s+", " ", str(args.get("message") or "")).strip()[:120]
                msg = "차선우가 만든 결과물" if not msg or looks_secret(msg) or "••••" in msg else msg      # 커밋 말은 지울 수 없게 남는다 — 열쇠 꼴이면 쓰지 않는다
                rows = [["어디에", f"{repo}" + (f" 안 {to}" if to else "")], ["보이는 범위", "비공개 저장소" if shown == "private" else "공개 저장소 — 누구나 볼 수 있습니다"], ["남길 말", msg]]
                a = {"repo": repo, "to": to, "message": msg}
                head = "작업용 깃허브에 올리기"
            else:
                name = re.sub(r"[^a-z0-9\-]+", "-", str(args.get("name") or "").lower()).strip("-")[:60]
                if not name:
                    raise SiteError("버셀 프로젝트 이름을 영어 소문자로 적어 주세요.")
                rows = [["어디에", f"작업용 버셀 「{name}」"], ["보이는 범위", "주소를 아는 사람이 볼 수 있습니다(버셀 설정에 따름)"]]
                a, head = {"name": name}, "작업용 버셀에 배포하기"
            base, files, skipped = self.gather(args.get("folder"))
            if not files:
                raise SiteError("올릴 파일이 없습니다.")
            if fn == "work_deploy" and "index.html" not in files and "package.json" not in files:
                raise SiteError("배포할 폴더 맨 위에 index.html 이 없습니다.")
            data = self.read(files)
            seen = self.look(data)
            unseen = seen["unseen"]
        except SiteError as e:
            return str(e), "work_site", None
        n, size = len(data), sum(len(b) for b in data.values())
        rows += [["무엇을", f"파일 {n}개 · {size / 1048576:.1f}MB" if size >= 104858 else f"파일 {n}개 · {max(1, round(size / 1024))}KB"]] + ([["뺀 것", f"{len(skipped)}개 (열쇠·기록 파일 꼴)"]] if skipped else []) + ([["확인 못 함", f"안을 확인하지 못한 파일 {len(unseen)}개: " + ", ".join(unseen[:3]) + (" 외" if len(unseen) > 3 else "")]] if unseen else [])
        a.update(folder=os.path.join(base, next(iter(files))) if os.path.isfile(str(args.get("folder") or "")) else base)
        plan = {"short_summary": head, "size_rows": rows, "target_line": a["folder"], "files": sorted(data)[:200], "skipped": skipped[:50], "unseen": unseen[:50], "stamp": self.stamp(data), "scope": shown}
        red = ["공개 저장소입니다 — 올리면 누구나 볼 수 있습니다"] if shown == "public" else []
        if seen["soft"]:
            red.append(self.soft_line(seen["soft"]))
        if red:
            plan["red_lines"] = red
        return None, None, {"fn": fn, "args": a, "plan": plan, "danger": 0, "summary": head}

    def again(self, row, fn, args) -> bool:
        """공개 범위가 달라졌다 → 지금 범위를 적은 새 카드를 띄운다(✅ 는 다시 누르셔야 한다)."""
        refuse, _w, info = self.prepare(fn, args)
        if refuse or row is None:
            return False
        hid = self.app.hand_create(row["conv_id"], info, bool(row["outside"]))
        self.app.loop.post(row["conv_id"], "저장소의 공개 범위가 바뀌어 카드를 새로 띄웠습니다.", [{"type": "hand", "hand_id": hid}])
        return True

    def run(self, fn: str, args: dict, plan: dict, stop, progress, row=None) -> dict:
        t0 = time.time()
        res = {"ok": False, "text": "", "summary": "", "sc": {}, "err": None, "stopped": False}

        def step(n, tot, msg):
            progress({"progress": n, "total": tot, "message": msg})
        try:
            h = self.http("github" if fn == "work_upload" else "vercel")
            data = self.read(self.gather(args.get("folder"))[1])
            if self.stamp(data) != plan.get("stamp"):
                raise SiteError("카드를 띄운 뒤 파일이 바뀌어 올리지 않았습니다. 다시 말씀해 주시면 지금 파일로 카드를 새로 띄웁니다.")
            self.look(data, quick=True)                   # 그 사이 새로 넣으신 열쇠·비밀번호까지
            if fn == "work_upload":
                to = str(args.get("to") or "")
                r = github_put(h, repo_of(args.get("repo")), {(to + "/" if to else "") + k: v for k, v in data.items()}, args.get("message") or "차선우가 만든 결과물", step=step, stop=stop, shown=str(plan.get("scope") or ""))
                line = "이미 같은 내용이 올라가 있습니다" if r["same"] else f"파일 {len(data)}개를 올렸습니다"
                res.update(ok=True, text=f"{line}.\n저장소: {r['url']}\n커밋: {r['commit'][:7]}", summary=line)
            else:
                r = vercel_deploy(h, args.get("name"), data, step=step, stop=stop)
                line = "배포했습니다" if r["ready"] else "배포를 넘겼습니다(버셀이 아직 준비 중)"
                if not re.search(r"(?i)[a-z0-9]\.vercel\.app$", r["url"]):      # 버셀 주소가 아니면 누를 수 없게 글로만
                    r["url"] = r["url"].replace("https://", "", 1) + " (버셀 주소가 아니어서 열기 단추는 두지 않았습니다)"
                res.update(ok=True, text=f"{line}.\n주소: {r['url']}", summary=line, plain=f"{line} · {r['url']}")
        except ScopeChanged as e:
            new = self.again(row, fn, args)
            res.update(text=str(e) + (" 지금 범위로 새 카드를 띄웠습니다." if new else " 다시 말씀해 주시면 카드를 새로 띄웁니다."), summary="공개 범위가 바뀌어 멈춤", err="work_site")
        except SiteError as e:
            res.update(text=str(e), summary=str(e)[:60], err="work_site")
        except (OSError, KeyError, TypeError, ValueError) as e:
            res.update(text="올리다가 멈췄습니다. 다시 말씀해 주시면 처음부터 확인합니다.", summary="올리지 못함", err=type(e).__name__)
        res["stopped"] = stop.is_set() and not res["ok"]
        res["seconds"] = round(time.time() - t0, 1)
        return res
