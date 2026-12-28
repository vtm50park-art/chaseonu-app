#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""스스로 고치기 — 백업 · 되돌리기 · 다시 켜기 도우미. 앱의 다른 파일을 하나도 부르지 않는다(앱이 망가져도 돌아야 하므로).

앱(self_fix.py)은 이 파일의 함수로 백업하고 되돌린다. 다시 켤 때는 **고치기 전 백업 속의 이 파일**을 따로 띄운다:
  --go          옛 앱이 꺼지기를 기다렸다가 새 판을 켜고 지켜본다. 40초 안에 대답이 없거나 켜진 뒤 곧 꺼지면 백업으로 되돌리고 옛 판을 켠다
  --resume      start.ps1 이 부른다: 다시 켜다 만 일이 남아 있으면 마저 한다(없으면 끝 번호 3)
  --undo-last   되돌리기.ps1 이 부른다: 앱·두뇌 없이 마지막 고침을 되돌리고 켠다
  --undo-first  되돌리기.ps1 -First: 남아 있는 가장 오래된 백업(처음 판) 전체로 되돌린다

자리(<data_dir>/self): backup/<번호>/{app/…, config.json, meta.json} · history.json · app.json(지금 도는 앱) · restart.json(다시 켜기) · restart.hb
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

KEEP = 10                      # 최근 백업 수(「처음 판」 1개는 따로 계속 남긴다)
UP_WAIT, STEADY, WATCH = 40, 5, 30      # 켜질 때까지 · 「켜짐」 으로 보기까지 · 켠 뒤 모두 지켜보는 초(그 뒤에야 끝났다고 말한다)
BIG = 30 * 1024 * 1024         # 이보다 큰 파일은 앱 파일이 아니다(백업하지 않음)
SKIP_TOP = {"tests", ".git", "data", "logs", "browser-profile", "browser-shots"}
SKIP_RX = re.compile(r"(?i)\.(db|db-wal|db-shm|log|pyc|part|tmp|selftmp)$")
MISSING = ""                   # 파일이 없음을 뜻하는 지문


class Conflict(Exception):
    """고친 뒤에 그 파일이 다른 길로 또 바뀌었다(새 판을 깔았다 등)."""


class Gone(LookupError):
    """되돌릴 고침은 있는데 오래되어 백업이 지워졌다. title = 그 고침의 제목."""

    def __init__(self, n, title):
        super().__init__(f"{n}번은 오래되어 백업이 지워졌습니다.")
        self.n, self.title = n, title


# ---------------------------------------------------------------- 작은 것들
def self_dir(data):
    return os.path.join(str(data), "self")


def read_json(p, default=None):
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def replace_file(src, dst):
    """바꿔치기(윈도우에서 백신·편집기가 잠깐 잡고 있으면 몇 번 더)."""
    for i in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == 7:
                raise
            time.sleep(0.25 * (i + 1))


def write_bytes(p, data: bytes):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".selftmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        replace_file(tmp, p)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def mask(t: str) -> str:
    """열쇠 꼴(key_scan.KEY_RX)을 끝 4자만 남기고 가린다. 이 파일은 앱이 망가져도 돌아야 하므로 key_scan 을 못 읽으면 길고 숫자 섞인 낱말을 가린다."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, here)
        try:
            from key_scan import KEY_RX as rx
        finally:
            sys.path.remove(here)
    except Exception:  # noqa
        rx = re.compile(r"(?<![\w/\\.-])(?=[A-Za-z_-]*\d)(?![0-9a-f]{40,64}\b)[A-Za-z0-9_-]{24,}")
    return rx.sub(lambda m: "••••" + m.group(0)[-4:], t)


def write_json(p, obj):
    """기록 파일은 모두 이 길로 — 열쇠 꼴은 원문으로 적히지 않는다."""
    write_bytes(p, mask(json.dumps(obj, ensure_ascii=False, indent=1)).encode("utf-8"))


def sha(p) -> str:
    try:
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except FileNotFoundError:
        return MISSING


def _under(p, root) -> bool:
    p, root = os.path.normcase(os.path.abspath(p)), os.path.normcase(os.path.abspath(root))
    return p == root or p.startswith(root.rstrip("\\/") + os.sep)


def app_files(app_dir, config="", skip=()) -> list:
    """앱 파일(상대 경로, / 로 적음). 시험·자료·그림·대화 폴더와 설정 파일은 뺀다."""
    out = []
    skip = [s for s in skip if s and not _under(app_dir, s)]
    for d, dirs, names in os.walk(app_dir):
        top = os.path.abspath(d) == os.path.abspath(app_dir)
        dirs[:] = sorted(x for x in dirs if x != "__pycache__" and not (top and x.lower() in SKIP_TOP) and not os.path.islink(os.path.join(d, x))
                         and not any(_under(os.path.join(d, x), s) for s in skip))
        for n in sorted(names):
            p = os.path.join(d, n)
            if SKIP_RX.search(n) or os.path.islink(p) or n == "config.json" and top or config and os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(config)):
                continue
            if any(_under(p, s) for s in skip):
                continue
            try:
                if os.path.getsize(p) > BIG:
                    continue
            except OSError:
                continue
            out.append(os.path.relpath(p, app_dir).replace(os.sep, "/"))
    return out


_seen: dict = {}                         # 파일 → (고친 때·크기, 지문) — 화면에 그릴 때만 쓴다. 판정은 언제나 새로 읽는다


def manifest(app_dir, config="", skip=(), quick=False) -> dict:
    """앱 전체의 {파일: 지문}."""
    out = {}
    for rel in app_files(app_dir, config, skip):
        p = os.path.join(app_dir, *rel.split("/"))
        if not quick:
            out[rel] = sha(p)
            continue
        try:
            st = os.stat(p)
        except OSError:
            continue
        mark = (st.st_mtime_ns, st.st_ctime_ns, st.st_size)
        if _seen.get(p, (None,))[0] != mark:
            _seen[p] = (mark, sha(p))
        out[rel] = _seen[p][1]
    return out


def digest(m: dict) -> str:
    """앱 전체의 지문 하나 — 고침과 고침 사이에 밖에서 무엇이든 바뀌었는지 보는 판 표시."""
    return hashlib.sha256(json.dumps(sorted(m.items()), ensure_ascii=False).encode("utf-8")).hexdigest()


def copy_app(app_dir, dst, files):
    for rel in files:
        t = os.path.join(dst, *rel.split("/"))
        os.makedirs(os.path.dirname(t), exist_ok=True)
        shutil.copyfile(os.path.join(app_dir, *rel.split("/")), t)


# ---------------------------------------------------------------- 백업 · 기록
def backups(data) -> list:
    """남아 있는 백업 번호(작은 것부터)."""
    try:
        return sorted(int(n) for n in os.listdir(os.path.join(self_dir(data), "backup")) if n.isdigit())
    except OSError:
        return []


def backup_dir(data, n):
    return os.path.join(self_dir(data), "backup", str(int(n)))


def history(data) -> list:
    h = read_json(os.path.join(self_dir(data), "history.json"), [])
    return h if isinstance(h, list) else []


def save_history(data, h):
    write_json(os.path.join(self_dir(data), "history.json"), h[-200:])


def mark(data, n, **kw):
    h = history(data)
    for e in h:
        if e.get("n") == n:
            e.update(kw)
    save_history(data, h)


def snapshot(data, app_dir, config, skip, title) -> int:
    """지금 판 통째로 백업(시험 폴더 뺌) + 설정 파일. 최근 KEEP 개와 가장 오래된 1개만 남긴다."""
    have = backups(data)
    n = max(have + [int(e.get("n") or 0) for e in history(data)] + [0]) + 1
    tmp = backup_dir(data, n) + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    files = app_files(app_dir, config, skip)
    copy_app(app_dir, os.path.join(tmp, "app"), files)
    if os.path.isfile(config):
        shutil.copyfile(config, os.path.join(tmp, "config.json"))
    write_json(os.path.join(tmp, "meta.json"), {"n": n, "title": title, "at": int(time.time()), "files": len(files)})
    for i in range(8):                       # 윈도우: 갓 쓴 폴더를 백신이 잡고 있으면 조금 뒤에
        try:
            os.rename(tmp, backup_dir(data, n))
            break
        except PermissionError:
            if i == 7:
                raise
            time.sleep(0.25 * (i + 1))
    for old in (have + [n])[1:-KEEP]:
        shutil.rmtree(backup_dir(data, old), ignore_errors=True)
    return n


def put_back(data, n, app_dir, files):
    """백업 n 에서 그 파일들만 되돌린다(백업에 없던 파일은 지운다). 지문까지 맞춰 본다."""
    src = os.path.join(backup_dir(data, n), "app")
    for rel in files:
        s, d = os.path.join(src, *rel.split("/")), os.path.join(app_dir, *rel.split("/"))
        if os.path.isfile(s):
            with open(s, "rb") as f:
                write_bytes(d, f.read())
        else:
            try:
                os.remove(d)
            except FileNotFoundError:
                pass
            p = os.path.dirname(d)
            while not _under(app_dir, p) and not os.path.isdir(os.path.join(src, os.path.relpath(p, app_dir))):
                try:
                    os.rmdir(p)              # 새로 만든 빈 폴더만
                except OSError:
                    break
                p = os.path.dirname(p)
        if sha(d) != sha(s):
            raise OSError("되돌린 파일의 지문이 다릅니다: " + rel)


def put_back_config(data, n, config):
    s = os.path.join(backup_dir(data, n), "config.json")
    if os.path.isfile(s) and sha(s) != sha(config):
        with open(s, "rb") as f:
            write_bytes(config, f.read())


def get_path(o, key):
    """점으로 이은 칸 이름 → (있음, 값)."""
    for k in key.split("."):
        if not isinstance(o, dict) or k not in o:
            return False, None
        o = o[k]
    return True, o


def set_config(config, changes: dict):
    """설정 파일의 그 칸만 바꾼다. changes: 칸 → (있음, 값). 없음이면 그 칸을 지운다. 다른 칸은 그대로."""
    raw = b""
    if os.path.exists(config):
        with open(config, "rb") as f:
            raw = f.read()
    cur = json.loads(raw.decode("utf-8-sig") or "{}")
    for key, (there, v) in changes.items():
        o, ks = cur, key.split(".")
        for k in ks[:-1]:
            if not isinstance(o.get(k), dict):
                o[k] = {}
            o = o[k]
        if there:
            o[ks[-1]] = v
        else:
            o.pop(ks[-1], None)
    write_bytes(config, (b"\xef\xbb\xbf" if raw[:3] == b"\xef\xbb\xbf" else b"") + json.dumps(cur, ensure_ascii=False, indent=2).encode("utf-8"))


def fp(v) -> str:
    """설정 값의 지문. 기록에는 값 대신 이것을 적는다(값은 백업의 설정 파일에만 있다)."""
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def slot(config, key) -> list:
    """설정 칸의 지금 상태 [적혀 있나, 값의 지문]."""
    there, v = get_path(read_json(config, {}) or {}, key)
    return [there, fp(v)]


def chain(data, h, n, now, config) -> tuple:
    """고침 n 의 직전부터 지금 디스크까지 앱이 한 일만으로 끊김 없이 이어지나 — (밖에서 바뀐 것 이름들, 설정 파일도 통째로 이어지나).
    앞 일의 「뒤 지문」 = 다음 일의 「직전 지문」 = … = 지금 지문. 앱 전체 지문으로 보므로 되돌릴 파일이 아니어도(새 판 설치) 끊긴다.
    기록에 지문이 없거나 모르겠으면 끊긴 것으로 본다."""
    ops = [e for e in h if e.get("n", 0) >= n and e.get("status") in ("applied", "undone", "rolled_back")]
    bad, whole, keys = [], True, {}
    last, conf = None, None
    for e in ops:
        if not e.get("pre") or not e.get("post"):
            return ["(예전 판에서 한 고침이라 확인할 수 없음)"], False
        back = e["status"] == "rolled_back"                  # 저절로 되돌아온 일은 한 일이 없는 것과 같다
        if last is not None and last["end"] != e["pre"]:
            bad += _between(data, last["e"], backup_dir(data, e["n"]))
        if conf is not None and conf != e.get("config_pre"):
            whole = False
        for k, v in (e.get("settings") or {}).items():
            if k in keys and keys[k] != [bool(v.get("had")), v.get("old_fp")]:
                bad.append("설정 " + k)
            keys[k] = [bool(v.get("had")), v.get("old_fp")] if back else v.get("new")
        last, conf = {"e": e, "end": e["pre"] if back else e["post"]}, e.get("config_pre") if back else e.get("config_post")
    if last is None or last["end"] != digest(now):
        bad += _between(data, last["e"], now) if last else ["(기록 없음)"]
    bad += ["설정 " + k for k, v in keys.items() if v != slot(config, k)]
    return list(dict.fromkeys(bad)), whole and conf == sha(config)


def _between(data, e, now) -> list:
    """일 e 가 끝난 뒤의 앱과 now(지금 지문들 또는 다음 백업) 사이에 달라진 파일. 못 견주면 그렇다고."""
    src = os.path.join(backup_dir(data, e["n"]), "app")
    if isinstance(now, str):
        now = manifest(os.path.join(now, "app"), quick=True) if os.path.isdir(os.path.join(now, "app")) else None
    if not os.path.isdir(src) or now is None:
        return ["(어느 파일인지 알 수 없음)"]
    was = manifest(src, quick=True)      # 이름을 알려 주는 데만 쓴다(판정은 위에서 지문으로 이미 났다)
    if e.get("status") != "rolled_back":
        for f, x in (e.get("after") or {}).items():
            was[f] = x
            if x == MISSING:
                was.pop(f)
    return sorted(f for f in set(was) | set(now) if was.get(f) != now.get(f)) or ["(어느 파일인지 알 수 없음)"]


def undo_plan(data, app_dir, config, n=None, skip=(), quick=False) -> dict:
    """무엇을 되돌리나. n 이 없으면 마지막 고침. n 뒤에 한 고침도 함께 되돌아간다. 단추 · 말 · 되돌리기 카드 · 되돌리기.ps1 이 모두 이 판정 하나를 쓴다.
    돌려줌 {n, title, files, config: whole|slots|"", slots, later: [제목], conflict: [밖에서 바뀐 것], restart, pre}. conflict 가 있으면 되돌리지 않는다."""
    h = history(data)
    live = [e for e in h if e.get("kind") == "fix" and e.get("status") == "applied"]
    if not live:
        raise LookupError("되돌릴 고침이 없습니다.")
    e = live[-1] if n is None else next((x for x in live if x["n"] == int(n)), None)
    if e is None:
        raise LookupError(f"{n}번은 되돌릴 수 있는 고침이 아닙니다. 되돌릴 수 있는 번호: " + ", ".join(str(x["n"]) for x in live[-8:]))
    if e["n"] not in backups(data):
        raise Gone(e["n"], e.get("title") or "")
    group = [x for x in live if x["n"] >= e["n"]]
    had, kept = any(x.get("settings") for x in group), read_json(os.path.join(backup_dir(data, e["n"]), "config.json"), {}) or {}
    slots = {k: get_path(kept, k) for x in group for k in x.get("settings") or {}}      # 전 값은 그 고침 직전 백업의 설정 파일에서(기록에는 지문뿐)
    conflict, whole = chain(data, h, e["n"], manifest(app_dir, config, skip, quick), config)
    return {"n": e["n"], "title": e.get("title") or "", "files": sorted({f for x in group for f in x.get("files") or []}), "group": [x["n"] for x in group], "later": [x.get("title") or "" for x in group[1:]],
            "config": "" if not had else "whole" if whole else "slots", "slots": slots, "conflict": conflict, "pre": e.get("pre") or "", "restart": any(x.get("restart") for x in group)}


def undo_apply(data, app_dir, config, p, whole=False, skip=()):
    """undo_plan 대로 되돌린다. whole: 그때의 앱 전체로(다른 길로 바뀐 파일이 있을 때 되돌리기.ps1 이 쓴다)."""
    if p["conflict"] and not whole:
        raise Conflict(", ".join(p["conflict"][:5]))
    files = p["files"]
    if whole:
        files = sorted(set(files) | set(app_files(os.path.join(backup_dir(data, p["n"]), "app"))))
    put_back(data, p["n"], app_dir, files)
    if not whole and digest(manifest(app_dir, config, skip)) != p["pre"]:
        raise OSError("되돌린 앱이 그 고침 직전과 다릅니다")      # 부른 쪽이 되돌리기 직전으로 물린다
    if p["config"] == "whole":
        put_back_config(data, p["n"], config)
    elif p["config"] == "slots":
        set_config(config, p["slots"])


def stand(app_dir, config, skip=()) -> dict:
    """일을 하기 직전·직후의 판 표시."""
    return {"app": digest(manifest(app_dir, config, skip)), "config": sha(config)}


def op_done(data, entry, app_dir, config, before: dict, skip=(), undone=()):
    """끝난 일 하나를 기록한다. before: 하기 직전의 stand(). 직전 지문과 직후 지문이 다음 일과 이어지는 사슬이 된다."""
    after = stand(app_dir, config, skip)
    entry.update(pre=before["app"], post=after["app"], config_pre=before["config"], config_post=after["config"],
                 after={f: sha(os.path.join(app_dir, *f.split("/"))) for f in entry.get("files") or []})
    for k, v in (entry.get("settings") or {}).items():
        v["new"] = slot(config, k)
    h = [e for e in history(data) if e.get("n") != entry["n"]]
    for e in h:
        if e.get("n") in undone:
            e["status"] = "undone"
    save_history(data, h + [entry])


def undone_settings(p, config) -> dict:
    """되돌리기 기록에 남길 설정 칸(되돌리기 직전 값)."""
    return {k: {"had": there, "old_fp": v} for k in p["slots"] for there, v in [slot(config, k)]}


def rollback(data, st):
    """다시 켜기에 실패한 일(고침이든 되돌리기든)을 그 일 바로 앞으로."""
    n = st["n"]
    put_back(data, n, st["app_dir"], st.get("files") or [])
    if st.get("config_touched"):
        put_back_config(data, n, st["config"])
    mark(data, n, status="rolled_back")
    for m in st.get("undone") or []:
        mark(data, m, status="applied")


# ---------------------------------------------------------------- 프로세스
def spawn_flags() -> dict:
    """창 없이, 부모가 꺼져도 남게."""
    if os.name == "nt":
        return {"creationflags": 0x08000000 | 0x00000200}      # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP(윈도우는 부모가 꺼져도 자식이 남는다)
    return {"start_new_session": True}


def spawn(cmd, **kw):
    f = spawn_flags()
    if os.name == "nt":
        try:                                  # 작업 스케줄러 같은 묶음(job) 안에서 켜졌으면 밖으로
            return subprocess.Popen(cmd, creationflags=f["creationflags"] | 0x01000000, **kw)
        except OSError:
            pass
    return subprocess.Popen(cmd, **f, **kw)


def alive(pid) -> bool:
    pid = int(pid or 0)
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)              # SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def ours(pid, word=b"server.py") -> bool:
    """적어 둔 번호가 아직 앱(파이썬)인가 — 컴퓨터를 다시 켠 뒤 같은 번호를 쓰는 남의 프로그램을 끄지 않게."""
    if not alive(pid):
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, int(pid))             # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        buf, n = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
        try:
            return bool(k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(n))) and os.path.basename(buf.value).lower().startswith("py")
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        with open(f"/proc/{int(pid)}/cmdline", "rb") as f:
            return word in f.read()
    except OSError:
        return True


def kill(pid):
    """그 번호의 프로세스(와 윈도우에서는 그 밑)만 끈다."""
    pid = int(pid or 0)
    if pid <= 0 or not alive(pid):
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, creationflags=0x08000000)
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def port_of(config) -> int:
    c = read_json(config, {}) or {}
    try:
        return int(os.environ.get("CHASEONU_PORT") or c.get("port") or 8090)
    except (TypeError, ValueError):
        return 8090


def answers(port, timeout=3.0) -> bool:
    """/api/state 가 200 인가."""
    c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
    try:
        c.request("GET", "/api/state")
        r = c.getresponse()
        return r.status == 200 and b"setup_done" in r.read(65536)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


def listening(port) -> bool:
    import socket
    s = socket.socket()
    s.settimeout(1)
    try:
        return s.connect_ex(("127.0.0.1", int(port))) == 0
    finally:
        s.close()


class Helper:
    pause = 8

    def __init__(self, data):
        self.data = os.path.abspath(data)
        self.dir = self_dir(self.data)
        self.sp = os.path.join(self.dir, "restart.json")
        self.st = read_json(self.sp, {}) or {}
        self.child, self.log_at = None, []

    def save(self, **kw):
        self.st.update(kw)
        write_json(self.sp, self.st)

    def beat(self):
        try:
            with open(os.path.join(self.dir, "restart.hb"), "w") as f:
                f.write(str(time.time()))
        except OSError:
            pass

    def logs(self):
        """start.ps1 과 같은 자리(앱 폴더 옆 logs). 없거나 못 쓰면 data/self."""
        side = os.path.join(os.path.dirname(os.path.abspath(self.st["app_dir"])), "logs")
        for d in ([side] if os.path.isdir(side) else []) + [self.dir]:
            try:
                return [open(os.path.join(d, "chaseonu-app." + k + ".log"), "ab") for k in ("out", "err")]
            except OSError:
                continue
        return [subprocess.DEVNULL, subprocess.DEVNULL]

    def launch(self):
        out, err = self.logs()
        self.log_at = [err.name, err.tell()] if hasattr(err, "name") else []
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        try:
            self.child = spawn(self.st["argv"], stdin=subprocess.DEVNULL, stdout=out, stderr=err, cwd=self.st.get("cwd") or self.st["app_dir"], env=env)
        finally:
            for f in (out, err):
                if hasattr(f, "close"):
                    f.close()
        self.save(new_pid=self.child.pid)

    def why_dead(self) -> str:
        """오류 기록의 마지막 줄에서 까닭 한 줄."""
        try:
            with open(self.log_at[0], "rb") as f:
                f.seek(self.log_at[1])
                t = f.read()[-20000:].decode("utf-8", "replace")
            m = [x.strip() for x in t.splitlines() if re.match(r"^[\w.]*(Error|Exception|Interrupt|Exit)\b", x)]
            return mask(m[-1])[:140] if m else ""
        except (OSError, IndexError):
            return ""

    def up(self, wait) -> str:
        """대답할 때까지. "" = 켜짐, 아니면 까닭."""
        t0, port = time.time(), port_of(self.st["config"])
        while time.time() - t0 < wait:
            self.beat()
            if self.child.poll() is not None:
                return "켜지다 꺼졌습니다" + (f" — {self.why_dead()}" if self.why_dead() else "")
            if answers(port, 2):
                return ""
            time.sleep(0.4)
        return f"{int(wait)}초 안에 대답이 없었습니다"

    def passed_on(self) -> bool:
        """지켜보는 사이 다음 고침·되돌리기가 이어받았거나 사용자이 앱을 닫으셨나 — 그때 앱이 꺼지는 것은 고장이 아니다."""
        s = read_json(self.sp, {}) or {}
        return bool(s) and (s.get("n") != self.st.get("n") or s.get("phase") == "closed")

    def steady(self, sec) -> str:
        t0, port, bad = time.time(), port_of(self.st["config"]), 0
        while time.time() - t0 < sec:
            if self.passed_on():
                return ""
            self.beat()
            if self.child.poll() is not None:
                if self.passed_on():
                    return ""
                return "켜진 뒤 곧 꺼졌습니다" + (f" — {self.why_dead()}" if self.why_dead() else "")
            bad = 0 if answers(port, 5) else bad + 1
            if bad >= 4:
                return "켜진 뒤 대답이 멈췄습니다"
            time.sleep(1)
        return ""

    def wait_old(self, pid, sec=30):
        t0 = time.time()
        while alive(pid) and time.time() - t0 < sec:
            self.beat()
            time.sleep(0.2)
        kill(pid)
        t0, port = time.time(), port_of(self.st["config"])
        old = int(self.st.get("old_port") or port)
        while (listening(old) or listening(port)) and time.time() - t0 < 15:
            self.beat()
            time.sleep(0.3)

    def go(self) -> int:
        st = self.st
        if not st.get("argv") or st.get("phase") not in ("waiting", "switching", "watching"):
            return 3
        self.save(phase="switching", helper_pid=os.getpid())
        self.beat()
        self.wait_old(st.get("old_pid"))
        self.launch()
        why = self.up(float(st.get("up_wait") or UP_WAIT)) or self.steady(STEADY)
        if not why:
            self.save(phase="watching", ended=int(time.time()), told=False)
            why = self.steady(WATCH - STEADY)
            if self.passed_on():
                return 0
            if not why:
                self.save(phase="ok", ended=int(time.time()), told=False)
                return 0
        self.save(phase="switching", told=False)
        kill(self.child.pid)
        self.wait_old(self.child.pid, 1)
        try:
            rollback(self.data, st)
        except OSError as e:
            print("되돌리기 실패:", type(e).__name__, flush=True)
            self.save(phase="failed", reason=why)
            return 1
        self.launch()
        bad = self.up(90)
        self.save(phase="failed" if bad else "rolled_back", reason=why, ended=int(time.time()), told=False)
        return 1 if bad else 0

    def resume(self) -> int:
        """start.ps1: 다시 켜다 만 일 마저 하기. 3 = 할 일 없음(평소대로 켜면 됨)."""
        st = self.st
        if st.get("phase") == "swapping":                    # 바꿔 끼우다 꺼짐 → 전으로 되돌리고 평소대로 켠다
            rollback(self.data, st)
            self.save(phase="rolled_back", reason="바꿔 끼우는 중에 컴퓨터나 앱이 꺼졌습니다", told=False)
            return 3
        if st.get("phase") not in ("waiting", "switching", "watching"):
            return 3
        try:
            fresh = time.time() - os.path.getmtime(os.path.join(self.dir, "restart.hb")) < 15 and alive(st.get("helper_pid"))
        except OSError:
            fresh = False
        if not fresh:
            self.save(old_pid=0)
            start_helper(self.data, st)
        t0 = time.time()
        while time.time() - t0 < 200:
            time.sleep(1)
            ph = (read_json(self.sp, {}) or {}).get("phase")
            if ph not in ("waiting", "switching"):
                print({"watching": "새 판으로 다시 켰습니다.", "ok": "새 판으로 다시 켰습니다.", "rolled_back": "새 판이 안 켜져 전으로 되돌렸습니다."}.get(ph, "켜지 못했습니다. 되돌리기.ps1 을 실행해 주세요."), flush=True)
                return 0 if ph in ("ok", "watching", "rolled_back") else 1
        return 1

    def undo(self, first=False) -> int:
        """되돌리기.ps1: 앱·두뇌 없이."""
        a = read_json(os.path.join(self.dir, "app.json"), {}) or {}
        if not a.get("argv") or not os.path.isdir(str(a.get("app_dir"))):
            print("앱이 켜진 적이 없어 되돌릴 자리를 모릅니다.", flush=True)
            return 1
        app_dir, config = a["app_dir"], a["config"]
        try:
            if first:
                have = backups(self.data)
                if not have:
                    raise LookupError("백업이 없습니다.")
                added = sorted({f for e in history(self.data) if e.get("status") == "applied" for f in e.get("files") or []})
                p = {"n": have[0], "title": "처음 판", "files": added, "config": "whole", "slots": {}, "conflict": ["(처음 판 전체)"],
                     "group": [e["n"] for e in history(self.data) if e.get("kind") == "fix" and e.get("status") == "applied"]}
            else:
                p = undo_plan(self.data, app_dir, config, skip=a.get("skip") or [])
        except LookupError as e:
            print(str(e), flush=True)
            return 1
        if p["conflict"]:                                    # 앱이 안 켜질 때의 마지막 길이라 막지는 않는다. 무엇이 사라지는지 먼저 알린다
            print(f"「{p['title']}」 때의 앱 전체로 되돌립니다. 그 뒤에 새 판을 설치하셨거나 파일을 따로 바꾸셨으면 그 내용도 옛 판으로 돌아갑니다." if first else
                  f"「{p['title']}」 뒤에 앱 파일이 따로 바뀌었습니다(새 판 설치 등). 그 고침 전의 앱 전체로 되돌리므로, 새 판의 내용은 옛 판으로 돌아갑니다.", flush=True)
            print(f"그만두시려면 지금 이 창을 닫아 주세요. {self.pause}초 뒤에 시작합니다. 되돌리기 직전의 앱도 보관해 둡니다.", flush=True)
            time.sleep(self.pause)
        helper = (read_json(self.sp, {}) or {})
        if ours(helper.get("helper_pid"), b"self_restart"):
            kill(helper.get("helper_pid"))                   # 다시 켜는 도우미가 되돌린 것을 또 만지지 않게
        for pid in (a.get("pid"), helper.get("new_pid")):
            if pid and ours(pid):
                kill(pid)
        self.st = {"argv": a["argv"], "cwd": a.get("cwd"), "app_dir": app_dir, "config": config, "old_port": a.get("port")}
        self.wait_old(0)
        n = snapshot(self.data, app_dir, config, a.get("skip") or [], "되돌리기 직전")
        whole, before, old = first or bool(p["conflict"]), stand(app_dir, config, a.get("skip") or []), undone_settings(p, config)
        undo_apply(self.data, app_dir, config, p, whole=whole)
        op_done(self.data, {"n": n, "at": int(time.time()), "kind": "undo", "status": "applied", "title": f"{p['n']}번 되돌리기", "files": p["files"],
                            "settings": old}, app_dir, config, before, a.get("skip") or [], undone=p["group"])
        print(f"되돌렸습니다: {p['title']}" + (" (그때의 앱 전체로)" if whole else ""), flush=True)
        self.launch()
        bad = self.up(60)
        self.save(phase="done", told=True)
        print("앱을 켜지 못했습니다: " + bad + "\n한 번 더 실행하시면 그 전 고침까지 되돌립니다." if bad else "앱을 다시 켰습니다.", flush=True)
        return 1 if bad else 0


def start_helper(data, st):
    """백업 속 도우미를 떼어 띄운다."""
    log = open(os.path.join(self_dir(data), "restart.log"), "ab")
    try:
        return spawn([st.get("python") or sys.executable, st["helper"], "--go", "--data", str(data)], stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=self_dir(data))
    finally:
        log.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    for f in ("--go", "--resume", "--undo-last", "--undo-first"):
        ap.add_argument(f, action="store_true")
    a = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    h = Helper(a.data)
    return h.go() if a.go else h.resume() if a.resume else h.undo(first=a.undo_first) if a.undo_last or a.undo_first else 2


if __name__ == "__main__":
    sys.exit(main())
