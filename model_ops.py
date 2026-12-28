#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""두뇌 모델 갈아 끼우기(brain_model) · 그림 엔진 설치(comfy_install) — 사용자 ✅ 카드 한 장 뒤 앱이 끝까지 한다.

- brain_model pull_and_switch: 올라마 켜기 → /api/pull(끊기면 다시 불러 이어 받기) → 한 줄 시험 대화(도구 쓰기 포함) →
  되면 설정 model 을 바꿔 바로 적용·저장(앱 재시작 없음). 안 되면 옛 모델 그대로. switch_back = 바로 전 모델로.
- comfy_install: 찾기 → 공식 릴리스에서 그래픽 카드에 맞는 휴대판 받기(지문 대조) → 풀기 → 런타임 파일(msvcp140.dll 등) 채우기 →
  설정 연결 → 켜기 → (있으면) 모델 받기 → 시험 그림. 단계마다 이미 되어 있으면 건너뛴다. 막히면 다른 방법으로 한 번 더.
- 로그에는 도구 이름·단계 이름·성공 여부·걸린 초만(모델 이름·주소·글 없음).
"""
from __future__ import annotations

import glob
import http.client
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "mcp"))
import brain_find  # noqa: E402,F401 — self_grow 가 쓴다(찾는 것은 도구 프로세스, 여기서는 글 만들기·허가서 읽기만)
import model_fetch as mfetch  # noqa: E402
from web_search import Blocked, Fetcher, origin_of  # noqa: E402
sys.path.pop(0)

sys.path.insert(0, _HERE)
import self_grow  # noqa: E402 — 스스로 키우기(찾기 표 · 나란히 재기)
sys.path.pop(0)

FNS = {"brain_model", "comfy_install"} | self_grow.FNS
READ_FNS = self_grow.READ                                    # 카드 없이 읽기만 하는 도구
LABEL = {"brain_model": "두뇌 모델", "comfy_install": "그림 엔진 설치", **self_grow.LABEL}
ARG_KEYS = {"brain_model": ("action", "model", "kind"), "comfy_install": ("models",), **self_grow.ARG_KEYS}
NOTE = ("[모델·엔진] 두뇌 바꾸기는 brain_model(pull_and_switch, model), 그림 엔진 깔기·연결은 comfy_install, 그림 모델 하나 받기는 comfy_setup download_model. "
        "✅ 카드 한 장으로 받기·연결·시험까지 앱이 끝까지 하고 끊기면 이어 받으니 되묻지 않는다. "
        "동의가 필요한 모델은 다른 사본을 찾지 말고 모델 페이지와 「모델 사이트 열쇠」를 안내한다.")
DEFAULT_TOOLS = {
    "model_alternates": [],                # 다음 받는 곳: [{"url": 원래 주소, "alternates": [주소 | {"url", "sha256"}]}] — 배포자가 공개로 올린 것만
    "download_retry_wait_sec": 2,          # 끊긴 뒤 첫 기다림(두 배씩 최대 60초)
    "download_retry_tries": 20,            # 새로 받은 것 없이 이만큼 이어서 실패하면 멈춤(받은 데까지는 남김)
    "disk_margin_gb": 2,                   # 받은 뒤에도 남겨 둘 공간
    "comfy_install_root": "C:/chaseonu",   # 그림 엔진을 까는 곳
    "comfy_gpu": "auto",                   # auto | amd | nvidia | intel
    "comfy_release_api": "https://api.github.com/repos/Comfy-Org/ComfyUI/releases/latest",
    "comfy_release_latest": "https://github.com/Comfy-Org/ComfyUI/releases/latest/download/",   # 위 목록이 안 열릴 때(이름은 같음)
    "extract_command": [],                 # 비우면 윈도우 기본 tar({{ARCHIVE}}·{{DIR}})
    "sevenzip_url": "https://github.com/ip7z/7zip/releases/latest/download/7zr.exe",             # tar 가 못 풀 때(7-Zip 공식)
    "vc_dll_dir": "",                      # 비우면 윈도우 System32
    "brain_test_timeout_sec": 900,         # 큰 모델은 첫 답까지 몇 분 걸림
    **self_grow.DEFAULT_TOOLS,
}
VC_DLLS = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll", "vcomp140.dll")
VC_REDIST = "https://aka.ms/vc14/vc_redist.x64.exe"      # 마이크로소프트 공식(ComfyUI 휴대판 bat 안내와 같은 주소)
PORTABLE = "ComfyUI_windows_portable"
UNPACK_BYTES = 7 * mfetch.GB                             # 12/22 실측: v0.49.0 AMD 판 1.6GB → 풀면 5.9GB(7만 6천 파일)
REGISTRIES = {"hf.co", "huggingface.co", "ollama.com", "registry.ollama.ai"}
MODEL_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*){0,3}(?::[A-Za-z0-9][A-Za-z0-9._-]{0,80})?$")
_cfg_lock = threading.Lock()


class Stopped(Exception):
    pass


class StepFail(Exception):
    pass


# ---------------------------------------------------------------- 공통
def read_only(fn, args) -> bool:
    """두뇌 목록·상태 보기는 바꾸는 것이 없으니 카드 없이 바로 답한다."""
    return fn == "brain_model" and isinstance(args, dict) and args.get("action") in ("list", "status")


def overhead(est, tools_payload, system_extra: str) -> int:
    """이 안내와 도구 2개의 몫만큼 자리를 더 준다 — 앞 대화가 덜 들어가지 않게(9,011 + 약 800 < num_ctx 16,384)."""
    n = est(NOTE) + 1 if NOTE in (system_extra or "") else 0
    return n + sum(est(json.dumps(t, ensure_ascii=False)) + 2 for t in tools_payload or [] if (t.get("function") or {}).get("name") in FNS | READ_FNS)


def background(fn, args) -> bool:
    """오래 받는 일 — 도는 동안 다른 손 카드를 막지 않는다."""
    return fn in ("brain_model", "brain_compare") or (fn == "comfy_setup" and isinstance(args, dict) and args.get("action") in ("download_model", "download_models", "download_video_models"))


def busy(running: dict, fn: str, args) -> bool:
    """running: 카드 번호 → (도구, 인자). 받는 중인 모델이 있어도 다른 손은 쓸 수 있게(같은 종류·설치와는 겹치지 않게)."""
    if not running:
        return False
    if fn == "comfy_install" or any(f == "comfy_install" for f, _a in running.values()):
        return True
    running = {k: v for k, v in running.items() if v[0] != "comfy_video"}      # 12판: 영상은 ComfyUI 줄에서 차례를 기다린다 — 다른 손도, 다음 영상도 막지 않는다
    if fn == "comfy_video" or not running:
        return False
    if background(fn, args):
        same = {"brain_model", "brain_compare"} if fn in ("brain_model", "brain_compare") else {fn}      # 두뇌를 재는 동안 두뇌를 바꾸지 않게
        return any(f in same and background(f, a) for f, a in running.values())
    return any(not background(f, a) for f, a in running.values())


def save_config(app, changes: dict) -> bool:
    """config.json 의 그 칸만 바꿔 저장(바꿔치기). 다른 칸·모르는 칸은 그대로."""
    p = str(app.cfg.get("_config_path") or "")
    tmp = p + ".tmp"
    with _cfg_lock:
        try:
            cur = {}
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8-sig") as f:
                    cur = json.load(f)
            for k, v in changes.items():
                if isinstance(v, dict) and isinstance(cur.get(k), dict):
                    cur[k].update(v)
                else:
                    cur[k] = v
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=2)
            mfetch.replace_file(tmp, p)
            return True
        except (OSError, ValueError):
            try:
                os.remove(tmp)
            except OSError:
                pass
            app.log("config_save", ok=0)
            return False


class Ctx:
    """model_fetch 가 쓰는 진행 알림·중단 꼴."""

    def __init__(self, stop, progress):
        self.cancelled, self._p = stop, progress

    def progress(self, n, total=None, message="", **extra):
        self._p(dict({"progress": n, "total": total, "message": message}, **extra))


def _watch(sock, stop, done):
    def w():
        while not done.wait(0.2):
            if stop.is_set():
                try:
                    sock.shutdown(2)
                except Exception:  # noqa
                    pass
                return
    if sock is not None:
        threading.Thread(target=w, daemon=True).start()


class Ollama:
    def __init__(self, app, stop, progress):
        u = urllib.parse.urlsplit(str(app.cfg["ollama_url"]))
        self.https, self.host = u.scheme == "https", u.hostname or "127.0.0.1"
        self.port, self.base = u.port or (443 if self.https else 80), (u.path or "").rstrip("/")
        self.app, self.stop, self.progress = app, stop, progress

    def open(self, method, path, body, timeout, done):
        C = http.client.HTTPSConnection if self.https else http.client.HTTPConnection
        c = C(self.host, self.port, timeout=timeout)
        c.request(method, self.base + path, json.dumps(body).encode("utf-8") if body is not None else None,
                  {"Content-Type": "application/json"})
        _watch(c.sock, self.stop, done)
        return c, c.getresponse()

    def call(self, method, path, body=None, timeout=10.0, tick=None):
        """(상태, JSON). 연결이 안 되면 (0, {})."""
        done = threading.Event()
        if tick:
            def t():
                t0 = time.time()
                while not done.wait(0.7):
                    tick(int(time.time() - t0))
            threading.Thread(target=t, daemon=True).start()
        c = None
        try:
            c, r = self.open(method, path, body, timeout, done)
            raw = r.read(8 << 20)
            try:
                return r.status, json.loads(raw.decode("utf-8") or "{}")
            except ValueError:
                return r.status, {}
        except (OSError, http.client.HTTPException, ValueError):
            if self.stop.is_set():
                raise Stopped()
            return 0, {}
        finally:
            done.set()
            if c is not None:
                c.close()

    def names(self):
        _s, o = self.call("GET", "/api/tags")
        return [str(m.get("name") or "") for m in o.get("models") or [] if isinstance(m, dict)]


def has_model(names, model) -> bool:
    return model in names or (":" not in model.rsplit("/", 1)[-1] and model + ":latest" in names)


# ---------------------------------------------------------------- 카드
def norm_model(v) -> str:
    m = str(v or "").strip().strip("`'\"")
    m = re.sub(r"(?i)^ollama\s+(pull|run)\s+", "", m)
    m = re.sub(r"(?i)^https?://(www\.)?", "", m).rstrip("/")
    m = re.sub(r"(?i)^huggingface\.co/", "hf.co/", m)
    m = re.sub(r"(?i)^ollama\.com/library/", "", m)
    m = re.sub(r"(?i)^ollama\.com/", "", m)
    return m


def prepare(app, fn: str, args: dict):
    """hand_prepare 와 같은 꼴 (거절 글 | None, 이유, 카드 정보)."""
    t = app.cfg["tools"]
    if fn in self_grow.FNS:
        return self_grow.prepare(app, args)
    if fn == "brain_model":
        act = str(args.get("action") or ("pull_and_switch" if args.get("model") else ""))
        if args.get("kind") == "video":
            return self_grow.prepare_video_switch(app, act, str(args.get("model") or ""))
        now_m, now_n = str(app.cfg["model"]), int(app.cfg["num_ctx"])      # 두뇌 바꾸기는 모델 + 기억 길이 한 벌
        ctx = now_n
        if act == "switch_back":
            model, ctx = self_grow.before(app)              # 바꾸신 차례를 쌓아 두어, 여러 번 되돌리면 처음 두뇌까지 간다
            if not model:
                return "되돌릴 옛 두뇌가 없습니다. 지금 두뇌가 처음 쓰시던 두뇌입니다. 그대로 쓰시면 됩니다.", "no_prev", None
            ctx = ctx or now_n                              # 옛 기록에 없으면 지금 값
            short, line = "옛 두뇌로 되돌리기", "순서: 있는지 확인(없으면 받기) → 시험 대화 → 바꾸기"
        elif act == "pull_and_switch":
            model = norm_model(args.get("model"))
            if not model:
                return self_grow.Say("어느 두뇌인지 이름이 필요합니다. 「요즘 좋은 두뇌 찾아 줘」 라고 말씀해 주시면 표로 보여 드리겠습니다.", "model 에 올라마 이름 또는 hf.co/소유자/저장소:판 을 넣으세요. 모르면 brain_find 로 찾으세요."), "bad_args", None
            seg = model.split("/")
            if not MODEL_RX.match(model) or ".." in model or \
                    (len(seg) >= 2 and ("." in seg[0] or ":" in seg[0]) and seg[0].lower() not in REGISTRIES):
                return self_grow.Say("그 이름으로는 받을 수 없습니다. 「요즘 좋은 두뇌 찾아 줘」 라고 말씀해 주시면 표로 보여 드리겠습니다.", "모델 이름이 맞지 않습니다(올라마 이름 또는 hf.co/소유자/저장소:판)."), "bad_args", None
            ctx = int(self_grow.jdb(app, "brain_last_ctx").get(model) or 0) or self_grow.measured_ctx(app, model) or now_n      # 그 두뇌로 마지막에 쓰던 값 → 재 본 값 → 지금 값
            short, line = "두뇌 바꾸기", "순서: 받기 → 시험 대화 → 바꾸기. 안 되면 지금 두뇌 그대로"
        else:
            return self_grow.Say("무엇을 하실지 알아듣지 못했습니다. 「요즘 좋은 두뇌 찾아 줘」 또는 「옛 두뇌로 돌려 줘」 라고 말씀해 주세요.", "action 은 pull_and_switch · switch_back · list · status 중 하나입니다."), "bad_args", None
        return None, None, {"fn": fn, "args": {"action": act, "model": model, "num_ctx": ctx, "from": [now_m, now_n]}, "danger": 0, "summary": f"{model} 옛 두뇌로 되돌리기" if act == "switch_back" else f"{model} 받아서 두뇌로 쓰기",
                            "plan": {"short_summary": short, "text_line": line + (". 되돌리시려면 「옛 두뇌로 돌려 줘」 라고 말씀해 주세요" if act == "pull_and_switch" else ""),
                                     "size_rows": [["지금 두뇌", now_m], ["되돌릴 두뇌" if act == "switch_back" else "새 두뇌", model], ["기억하는 양", self_grow.ctx_ko(now_n, ctx)]] + (self_grow.lic_line(self_grow.known_lic(app, model)) if act == "pull_and_switch" else []),
                                     "rows": [["지금 두뇌", now_m], ["되돌릴 두뇌" if act == "switch_back" else "새 두뇌", model],
                                              ["기억하는 양", self_grow.ctx_ko(now_n, ctx)]]}}
    models = []
    for m in args.get("models") if isinstance(args.get("models"), list) else []:
        if isinstance(m, dict) and str(m.get("url") or "").strip():
            models.append({k: str(m[k])[:1000] for k in ("url", "kind", "filename") if m.get(k)})
    models = models[:12]
    root = str(t.get("comfy_install_root") or "")
    found = find_install(t)
    if not found and not os.path.isabs(root):
        return "이 컴퓨터에는 그림 엔진을 깔 폴더(" + root + ")를 쓸 수 없습니다 — 설정 comfy_install_root 를 확인해 주세요.", "bad_root", None
    line = ("순서: 이미 있는 엔진 연결 → 켜기" if found else "순서: 공식 휴대판 받기 → 풀기 → 연결 → 켜기") + \
        (f" → 모델 {len(models)}개 받기" if models else "") + " → 시험 그림"
    where = found or os.path.join(root, PORTABLE)
    return None, None, {"fn": fn, "args": {"models": models}, "danger": 0,
                        "summary": "그림 엔진 연결하고 시험 그림까지" if found else "그림 엔진 받아 깔고 시험 그림까지",
                        "plan": {"short_summary": "그림 엔진 연결" if found else "그림 엔진 설치", "target_line": "위치: " + where, "text_line": line,
                                 "rows": [["위치", where], ["받는 곳", "ComfyUI 공식 깃허브 릴리스" if not found else "받지 않음(이미 있음)"]] +
                                 [["모델", m["url"]] for m in models]}}


def run(app, fn: str, args: dict, stop, progress) -> dict:
    """✅ 뒤 실행. hub.run_hand 와 같은 꼴의 결과."""
    t0 = time.time()
    steps = Steps(progress)
    res = {"ok": False, "text": "", "summary": "", "sc": {}, "err": None, "stopped": False}
    try:
        head, extra = (self_grow.run if fn in self_grow.FNS else run_brain if fn == "brain_model" else run_install)(app, args, stop, steps)
        res.update(ok=True, summary="끝남")
    except (Stopped, mfetch.FetchStop) as e:
        if isinstance(e, Stopped) or e.code == "cancelled" or stop.is_set():
            head, extra = "본부장님이 중단했습니다.", {}
            res.update(stopped=True, summary="중단함", err="stopped")
        else:
            head, extra = e.msg, {}
            res.update(summary=e.msg, err="fetch")
            steps.fail(e.msg)
    except StepFail as e:
        head, extra = str(e.args[0]), (e.args[1] if len(e.args) > 1 else {})
        res.update(summary=head, err="step")
    res["summary"] = res["summary"][:200]
    res["text"] = head + "\n" + "\n".join(f"· {n} — {v}" for n, v in steps.done)
    if not res["ok"] and not res["stopped"] and fn in ("brain_model", "brain_compare"):
        extra = dict(extra, next=extra.get("next") or self_grow.next_say(head, fn, args))      # 막힌 뒤에는 늘 다음에 하실 말 한 줄
        head += "\n" + extra["next"]
    if res["stopped"] and fn in ("brain_model", "brain_compare"):
        extra = {"next": self_grow.stop_say(fn, args)}
        head += "\n" + extra["next"]
    res["text"] = head + "\n" + "\n".join(f"· {n} — {v}" for n, v in steps.done)
    res["sc"] = dict(extra, steps=[{"name": n, "note": v} for n, v in steps.done])
    res["seconds"] = round(time.time() - t0, 1)
    app.log("model_ops", fn=fn, ok=int(res["ok"]), steps=len(steps.done), sec=res["seconds"])
    return res


class Steps:
    def __init__(self, progress):
        self.done, self.progress, self.now = [], progress, ""

    def start(self, name):
        self.now = name
        self.say(name + " 중")

    def say(self, msg):
        self.progress({"progress": None, "total": None, "message": msg})

    def ok(self, note, name=None):
        self.done.append((name or self.now, note))
        self.now = ""

    def fail(self, note):
        if self.now:
            self.ok("못 함: " + note)


# ---------------------------------------------------------------- 두뇌
def _ollama_folder():
    return os.environ.get("OLLAMA_MODELS") or os.path.join(os.path.expanduser("~"), ".ollama", "models")


def pull(app, ol: Ollama, model: str, steps: Steps) -> dict:
    """/api/pull. 끊기면 다시 부른다(올라마가 받은 데서 이어 감)."""
    t = app.cfg["tools"]
    wait0, tries = float(t.get("download_retry_wait_sec", 2)), int(t.get("download_retry_tries", 20))
    margin = float(t.get("disk_margin_gb", 2)) * mfetch.GB
    local = ol.host in ("127.0.0.1", "localhost", "::1")
    parts, best, misses, again = {}, 0, 0, 0
    win = []
    while True:
        done = threading.Event()
        c, err, moved = None, "", False
        try:
            c, r = ol.open("POST", "/api/pull", {"model": model, "name": model, "stream": True}, 900, done)
            if r.status != 200:
                try:
                    err = str(json.loads(r.read(65536).decode("utf-8")).get("error") or "")
                except ValueError:
                    err = ""
                err = err or f"상태 {r.status}"
            while not err:
                line = r.readline()
                if not line:
                    err = "끊김"
                    break
                try:
                    o = json.loads(line.decode("utf-8"))
                except ValueError:
                    continue
                if o.get("error"):
                    err = str(o["error"])
                    break
                if o.get("status") == "success":
                    return {"bytes": sum(v[1] for v in parts.values()), "again": again}
                if o.get("digest") and o.get("total"):
                    new = o["digest"] not in parts
                    parts[o["digest"]] = (int(o.get("completed") or 0), int(o["total"]))
                    got, tot = sum(v[0] for v in parts.values()), sum(v[1] for v in parts.values())
                    if new and local:
                        free, need = mfetch.free_bytes(_ollama_folder()), tot - got + margin
                        if need > free:
                            raise StepFail(f"저장 공간이 {mfetch.gb(need - free)} 모자라 받지 않았습니다(받을 것 {mfetch.gb(tot - got)}, "
                                           f"남은 공간 {mfetch.gb(free)}). 두뇌는 그대로입니다.")
                    if got > best:
                        best, moved = got, True
                    n = time.time()
                    if not win or n - win[-1][0] >= 0.25:
                        win.append((n, got))
                        win[:] = [w for w in win if n - w[0] <= 12] or win[-1:]
                    sp = (got - win[0][1]) / max(0.05, n - win[0][0]) if len(win) > 1 else 0
                    ol.progress(dict({"progress": got, "total": tot, "message": "모델 받는 중", "dl": 1},
                                     **({"speed": int(sp), "eta": int((tot - got) / sp)} if sp > 1 else {})))
                elif o.get("status"):
                    s = str(o["status"])
                    ol.progress({"progress": None, "total": None,
                                 "message": "받은 파일 확인 중" if "verif" in s else ("모델 정리 중" if "writ" in s or "remov" in s else "모델 찾는 중")})
        except (OSError, http.client.HTTPException, ValueError) as e:
            err = "끊김"
        finally:
            done.set()
            if c is not None:
                c.close()
        if ol.stop.is_set():
            raise Stopped()
        low = err.lower()
        # 인터넷이 잠깐 끊긴 글(주소·포트 숫자, no such host 가 섞여 있음)을 먼저 걸러 아래에서 다시 잇는다
        net = err == "끊김" or re.search(r"dial tcp|lookup |read tcp|write tcp|wsarecv|wsasend|forcibly closed|connection (reset|refused)|\beof\b|"
                                       r"time ?out|timed out|no such host|tls handshake|network is unreachable|\b(429|50[0234])\b", low)
        if net:
            low = ""
        if re.search(r"\b(401|403)\b|gated|unauthori[sz]ed|restricted|access to model", low):
            page = ("https://huggingface.co/" + "/".join(model.split(":")[0].split("/")[1:3])) if model.startswith("hf.co/") else ""
            raise StepFail("동의나 열쇠가 필요한 모델이라 받지 못했습니다. 두뇌는 그대로입니다.",
                           {"block": {"why": "gated", "status": 0, "page": page, "url_key": "", "site": "hf",
                                      "line": "모델 페이지에서 사용 동의를 누르고, 허깅페이스 설정의 SSH 열쇠에 올라마 열쇠(사용자 폴더 .ollama 의 id_ed25519.pub)를 넣어 주세요"}})
        if re.search(r"file does not exist|not found|manifest unknown|invalid model|no such (?:model|manifest|repo)|does not contain|not a gguf|상태 40[04]", low):
            raise StepFail("그 이름의 모델을 찾지 못했습니다. 두뇌는 그대로입니다.")
        if re.search(r"no space|not enough space|disk", low):
            raise StepFail("저장 공간이 모자라 받지 못했습니다. 두뇌는 그대로입니다.")
        if re.search(r"newer version|상태 412", low):
            raise StepFail("이 모델은 새 판 올라마가 필요합니다 — 올라마를 업데이트한 뒤 다시 불러 주세요. 두뇌는 그대로입니다.")
        misses = 1 if moved else misses + 1
        again += 1
        if misses >= (tries if best else min(tries, 5)):
            raise StepFail(("모델을 끝까지 받지 못했습니다(받은 데까지는 남아 있어 다시 부르시면 이어 받습니다)." if best else
                            "모델 받는 곳에 이어지지 않습니다 — 인터넷 연결을 확인하고 다시 불러 주세요.") + " 두뇌는 그대로입니다.")
        t0 = time.time()
        while time.time() - t0 < min(60.0, wait0 * 2 ** min(misses - 1, 5)):
            if ol.stop.is_set():
                raise Stopped()
            ol.progress({"progress": best or None, "total": sum(v[1] for v in parts.values()) or None, "message": "연결이 끊겨 다시 잇는 중", "dl": 1})
            time.sleep(0.2)
        if not ol.app.engines.ollama_up():
            ol.app.engines.ensure_ollama(attempts=1)


def try_chat(app, ol: Ollama, model: str, steps: Steps, ctx: int = 0):
    """한 줄 시험 대화 — 앱이 실제로 보내는 꼴(대화 길이·도구 목록 포함)로. 돌려줌 (됐는지, 이유 한 줄, 걸린 초)."""
    body = {"model": model, "stream": False, "think": False, "messages": [{"role": "user", "content": "준비됐으면 「네」라고만 답해 주세요."}],
            "tools": [{"type": "function", "function": {"name": "noop", "description": "쓰지 않음", "parameters": {"type": "object", "properties": {}}}}],
            "options": {"num_ctx": int(ctx or app.cfg["num_ctx"]), "num_predict": 64}}
    t0 = time.time()
    st, o = ol.call("POST", "/api/chat", body, float(app.cfg["tools"].get("brain_test_timeout_sec", 900)),
                    tick=lambda s: steps.say(f"시험 대화 중 {s}초"))
    sec = round(time.time() - t0, 1)
    m = o.get("message") if isinstance(o.get("message"), dict) else {}
    if st == 200 and not o.get("error") and (str(m.get("content") or "").strip() or m.get("tool_calls") or str(m.get("thinking") or "").strip()):
        return True, "", sec
    e = str(o.get("error") or "").lower()
    why = ("도구를 쓰지 못하는 모델이라 차선우가 손을 쓸 수 없음" if "support tools" in e else
           "메모리가 모자라 켜지지 않음" if re.search(r"memory|vram", e) else
           "엔진이 대답하지 않음" if not st else "답이 비어 있음" if st == 200 else f"엔진 오류(상태 {st})")
    return False, why, sec


def run_brain(app, args, stop, steps: Steps):
    if args.get("kind") == "video":
        return self_grow.switch_video(app, args, stop, steps)
    model, old = str(args.get("model") or ""), str(app.cfg["model"])
    old_n = int(app.cfg["num_ctx"])
    ctx = int(args.get("num_ctx") or old_n)
    if args.get("from") and list(args["from"]) != [old, old_n]:      # 카드를 띄운 뒤 두뇌가 바뀌었다 — 카드에 적힌 것과 다르니 하지 않고 새 카드로 여쭌다
        raise StepFail("카드를 띄운 뒤에 두뇌가 바뀌어 이 카드로는 바꾸지 않았습니다. 두뇌는 그대로입니다.", {"fresh": 1, "next": "다음: 지금 두뇌가 어떤지 바로 아래에 이어서 적어 드립니다."})
    ol = Ollama(app, stop, steps.progress)
    steps.start("두뇌 엔진 켜기")
    e = app.engines.ensure_ollama(on_wait=lambda s: steps.say(f"두뇌 엔진 켜는 중 {s}초") or stop.is_set())
    if stop.is_set():
        raise Stopped()
    if not e["ok"]:
        steps.fail("응답 없음")
        raise StepFail("두뇌 엔진(올라마)이 켜지지 않습니다 — 올라마가 깔려 있는지 확인해 주세요. 두뇌는 그대로입니다.")
    steps.ok("켜짐" if e["started"] else "이미 켜져 있음")
    steps.start("모델 받기")
    if has_model(ol.names(), model):
        steps.ok("이미 있음(건너뜀)")
    else:
        try:
            r = pull(app, ol, model, steps)
        except StepFail as x:
            steps.fail(re.split(r"\.(?!\d)", str(x.args[0]))[0])
            raise
        steps.ok(f"{mfetch.gb(r['bytes'])}" + (f" · {r['again']}번 끊겨 이어 받음" if r["again"] else ""))
    steps.start("시험 대화")
    ok, why, sec = try_chat(app, ol, model, steps, ctx)          # 새 기억 길이 그대로 켜지는지까지
    if not ok and "도구" not in why:
        if old != model:                    # 다른 방법: 옛 모델을 메모리에서 내리고 한 번 더
            ol.call("POST", "/api/generate", {"model": old, "keep_alive": 0}, 30)
        ok, why, sec = try_chat(app, ol, model, steps, ctx)
    if stop.is_set():
        raise Stopped()
    if not ok:
        steps.fail(why)
        raise StepFail(f"새 모델이 시험 대화를 통과하지 못해 바꾸지 않았습니다({why}). 두뇌는 그대로입니다.")
    steps.ok(f"답함 · {sec}초")
    if model == old and ctx == old_n:
        return "지금 두뇌가 준비됐습니다.", {}
    steps.start("바꾸기")
    app.cfg["model"], app.cfg["num_ctx"] = model, ctx
    with app.vision_lock:
        app.vision_cache = (0.0, None)
    app.db.set("brain_prev_model", old)
    app.db.set("brain_prev_num_ctx", old_n)
    self_grow.moved(app, old, old_n, args.get("action") == "switch_back", model, ctx)
    saved = save_config(app, dict({"model": model}, **({"num_ctx": ctx} if ctx != old_n else {})))
    steps.ok("바로 적용함" + (f" · 기억하는 양 {self_grow.ctx_ko(old_n, ctx)}" if ctx != old_n else "") + (" · 설정 저장함" if saved else " · 설정 파일에는 저장하지 못함(앱을 다시 켜면 옛 두뇌)"))
    if args.get("action") == "switch_back":
        return "옛 두뇌로 되돌렸습니다. 다음 말씀부터 그 두뇌가 답합니다.", {}
    return "두뇌를 바꿨습니다. 다음 말씀부터 새 두뇌가 답합니다.", {}


# ---------------------------------------------------------------- 그림 엔진
def usable(d) -> bool:
    from_root = os.path.dirname(os.path.abspath(d))
    return os.path.isfile(os.path.join(d, "main.py")) and any(
        os.path.isfile(os.path.join(r, "python_embeded", x)) for r in (from_root, d) for x in ("python.exe", "python"))


def find_install(t) -> str:
    """켤 수 있는 ComfyUI 폴더(main.py + python_embeded, 또는 설정에 켜는 명령이 있는 폴더). 모델이 많은 쪽 먼저."""
    import engines
    root = str(t.get("comfy_install_root") or "")
    conf = str(t.get("comfy_dir") or "")
    cand = [conf, os.path.join(root, PORTABLE, "ComfyUI"), *engines.COMFY_CANDIDATES]
    if os.path.isabs(root):
        for pat in ("*/ComfyUI", "*/" + PORTABLE + "/ComfyUI"):
            cand += sorted(glob.glob(os.path.join(root, pat)))[:20]
    ok = []
    for c in cand:
        if c and os.path.isabs(c) and c not in ok and not half_installed(root, c) and (usable(c) or (c == conf and t.get("comfy_start_command") and
                                                                     os.path.isfile(os.path.join(c, "main.py")))):
            ok.append(c)
    return max(ok, key=engines.count_models) if ok else ""


# 앱이 깐 엔진의 흔적: 완료 표시(엔진 폴더 안 MARK) · 기록(downloads 안 STATE — 앱이 받은 압축·앱이 만든 폴더 이름)
MARK, STATE = ".chaseonu-install.json", "chaseonu-engine.json"


def load_state(root) -> dict:
    try:
        with open(os.path.join(root, "downloads", STATE), "r", encoding="utf-8") as f:
            o = json.load(f)
        return o if isinstance(o, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(root, st):
    d = os.path.join(root, "downloads")
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, STATE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    mfetch.replace_file(tmp, os.path.join(d, STATE))


def _same(a, b) -> bool:
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def half_installed(root, comfy_dir) -> bool:
    """앱이 만든 폴더인데 완료 표시가 없음 = 덜 풀림. 사용자이 직접 깐 엔진(앱 기록에 없음)은 언제나 False — 건드리지 않는다."""
    if not os.path.isabs(str(root or "")):
        return False
    top = os.path.dirname(os.path.abspath(comfy_dir))
    return _same(load_state(root).get("dest"), top) and not os.path.isfile(os.path.join(top, MARK))


def running_dir(app) -> str:
    """이미 떠 있는 그림 엔진이 알려 주는 자기 폴더(system_stats 의 argv)."""
    try:
        import engines
        st, b = engines._get(app.engines.comfy_url() + "/system_stats", 5)
        o = json.loads(b.decode("utf-8") or "{}") if st == 200 else {}
        p = str(((o.get("system") or {}).get("argv") or [""])[0])
        return os.path.dirname(p) if os.path.isabs(p) and os.path.isfile(p) else ""
    except Exception:  # noqa
        return ""


def gpu_vendor(t) -> str:
    v = str(t.get("comfy_gpu") or "auto").lower()
    if v in ("amd", "nvidia", "intel"):
        return v
    names = ""
    if os.name == "nt":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}")
            for i in range(12):
                try:
                    with winreg.OpenKey(k, f"{i:04d}") as s:
                        names += " " + str(winreg.QueryValueEx(s, "DriverDesc")[0]).lower()
                except OSError:
                    continue
        except OSError:
            pass
    return "nvidia" if "nvidia" in names else ("intel" if "intel" in names and not re.search(r"amd|radeon", names) else "amd")


class Net:
    """그림 엔진 받기의 연결: https 만 · 내부망 거부(시험용 출처 download_allow_origin 만 예외)."""

    def __init__(self, t):
        allows = [x.strip() for x in str(t.get("download_allow_origin") or "").split(",") if x.strip()]
        self.allow = {origin_of(urllib.parse.urlsplit(x)) for x in allows}
        self.f = Fetcher("https://invalid.invalid/", 30)

    def connect(self, url):
        u = urllib.parse.urlsplit(url)
        if u.scheme in ("http", "https") and origin_of(u) in self.allow and not (u.username or u.password):
            return u, self.f._conn(u, None)
        u, pinned = self.f.check(url)
        if u.scheme != "https":
            raise Blocked("https_only")
        return u, self.f._conn(u, pinned)

    def json(self, url):
        cur = url
        for _ in range(5):
            u, c = self.connect(cur)
            try:
                c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""),
                          headers={"User-Agent": "chaseonu-app", "Accept": "application/vnd.github+json"})
                r = c.getresponse()
                if r.status in (301, 302, 307, 308):
                    cur = urllib.parse.urljoin(cur, r.getheader("Location") or "")
                    continue
                return json.loads(r.read(8 << 20).decode("utf-8")) if r.status == 200 else {}
            finally:
                c.close()
        return {}


def pick_asset(t, net) -> dict:
    """공식 최신 릴리스에서 이 PC 그래픽 카드용 휴대판. 목록이 안 열리면 같은 이름의 「최신」 주소(지문 없이)."""
    name = f"{PORTABLE}_{gpu_vendor(t)}.7z"
    for _ in range(2):
        try:
            rel = net.json(str(t.get("comfy_release_api") or ""))
            for a in rel.get("assets") or []:
                if str(a.get("name") or "") == name:
                    dg = str(a.get("digest") or "")
                    return {"name": name, "url": str(a.get("browser_download_url") or ""), "tag": str(rel.get("tag_name") or ""),
                            "sha256": dg[7:].lower() if dg.lower().startswith("sha256:") else ""}
        except (Blocked, OSError, http.client.HTTPException, ValueError):
            pass
        time.sleep(0.5)
    return {"name": name, "url": str(t.get("comfy_release_latest") or "").rstrip("/") + "/" + name, "tag": "최신", "sha256": ""}


def _spawn_wait(cmd, stop, tick) -> int:
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    except OSError:
        return -1
    t0 = time.time()
    while p.poll() is None:
        if stop.is_set():
            p.kill()
            p.wait(10)
            raise Stopped()
        tick(int(time.time() - t0))
        time.sleep(0.3)
    return p.returncode


def _capture(cmd, stop) -> tuple:
    """(종료 코드, 출력 글). 압축 목록 읽기용."""
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    with tempfile.TemporaryFile() as f:
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.DEVNULL, **kw)
        except OSError:
            return -1, ""
        while p.poll() is None:
            if stop.is_set():
                p.kill()
                p.wait(10)
                raise Stopped()
            time.sleep(0.1)
        f.seek(0)
        return p.returncode, f.read().decode("utf-8", "replace")


def archive_list(archive, tar_exe, seven, stop):
    """압축 목록의 (파일 수, 크기 합). 못 읽거나 목록이 도중에 끊기면 None."""
    rc, out = _capture([tar_exe, "-tvf", archive], stop)
    if rc == 0:
        # bsdtar: -rw-r--r--  0 0  0  123 Dec 22 …   ·   GNU tar: -rw-r--r-- a/b 123 2026-…
        rx = re.compile(r"^-\S*\s+(?:\d+\s+\S+\s+\S+|\S+/\S+)\s+(\d+)\s")
        rows = [ln for ln in out.splitlines() if ln[:1] in ("-", "h")]
        sz = [rx.match(ln) for ln in rows]
        if rows and all(sz):
            return len(sz), sum(int(m.group(1)) for m in sz)
    try:
        rc, out = _capture([seven(), "l", "-slt", archive], stop)
    except mfetch.FetchStop as e:
        if e.code == "cancelled":
            raise
        return None
    if rc == 0 and "----------" in out:
        n = tot = 0
        for blk in re.split(r"\r?\n\r?\n", out.split("----------", 1)[1]):
            f = dict(ln.split(" = ", 1) for ln in blk.splitlines() if " = " in ln)
            if f.get("Path") and not (f.get("Attributes") or "").startswith("D") and f.get("Folder") != "+":
                n, tot = n + 1, tot + int(f.get("Size") or 0)
        return (n, tot) if n else None
    return None


def disk_list(d) -> tuple:
    n = tot = 0
    for r, _d, fs in os.walk(d):
        for f in fs:
            p = os.path.join(r, f)
            if not os.path.islink(p):
                n, tot = n + 1, tot + os.path.getsize(p)
    return n, tot


def unpack(t, net, archive, root, stop, steps, fetch, tag="") -> tuple:
    """풀어서 <root>/ComfyUI_windows_portable 로. 종료 코드 0 + 압축 목록과 파일 수·크기가 같을 때만 성공. 이번에 만든 무작위 임시 폴더에 풀고,
    완료 표시를 넣은 뒤 이름을 바꾼다. 돌려줌 (푼 방법, 옆으로 옮긴 옛 폴더)."""
    dest = os.path.join(root, PORTABLE)
    sysroot = os.environ.get("SystemRoot") or "C:\\Windows"
    tar_exe = os.path.join(sysroot, "System32", "tar.exe") if os.name == "nt" else "tar"
    tar = [str(x) for x in (t.get("extract_command") or [])] or [tar_exe, "-xf", "{{ARCHIVE}}", "-C", "{{DIR}}"]

    def seven():
        for p in (os.path.join(os.environ.get(k) or "", "7-Zip", "7z.exe") for k in ("ProgramFiles", "ProgramFiles(x86)")):
            if os.path.isfile(p):
                return p
        p = os.path.join(root, "downloads", "7zr.exe")
        if not os.path.isfile(p):
            fetch(str(t.get("sevenzip_url") or ""), p, "", "압축 풀기 도구 받는 중")
        if os.name != "nt":
            os.chmod(p, 0o755)
        return p
    steps.say("압축 목록 확인 중")
    want = archive_list(archive, tar_exe, seven, stop)
    if not want:
        raise StepFail("받은 압축의 목록을 끝까지 읽지 못했습니다(압축이 상했거나 덜 받아짐). 압축은 남겨 두었습니다 — 다시 부르시면 새로 확인합니다.", {"broken": True})
    free = mfetch.free_bytes(root)
    if want[1] + mfetch.GB // 2 > free:
        raise StepFail(f"풀 자리가 {mfetch.gb(want[1] + mfetch.GB // 2 - free)} 모자랍니다. 압축은 남겨 두었습니다 — 비운 뒤 다시 부르시면 이어 갑니다.")
    ways = [("윈도우 기본 풀기", lambda: tar), ("7-Zip", lambda: [seven(), "x", "-y", "-o{{DIR}}", "{{ARCHIVE}}"])]
    why = []
    for nm, mk in ways:
        tmp = tempfile.mkdtemp(prefix="_cs", dir=root)      # 짧은 무작위 이름(윈도우 긴 경로 대비) — 지우는 것은 언제나 이 폴더뿐
        try:
            cmd = [c.replace("{{ARCHIVE}}", archive).replace("{{DIR}}", tmp) for c in mk()]
            rc = _spawn_wait(cmd, stop, lambda s: steps.say(f"압축 푸는 중 {s}초"))
            got = disk_list(tmp)
            top = os.path.join(tmp, PORTABLE)
            if rc != 0 or got != want or not usable(os.path.join(top, "ComfyUI")):
                why.append(f"{nm}: " + (f"파일 {want[0]:,}개 중 {got[0]:,}개만 온전함" if got != want and got[0] < want[0] else
                                        "크기가 목록과 다름" if got != want else f"도중에 실패(종료 코드 {rc})" if rc else "엔진 파일이 없음"))
                continue
            with open(os.path.join(top, MARK), "w", encoding="utf-8") as f:
                json.dump({"complete": True, "tag": tag, "files": want[0], "bytes": want[1]}, f)
            old = ""
            if os.path.lexists(dest):          # 쓰지 못하는 옛 폴더는 지우지 않고 옆으로
                old = dest + time.strftime(".old-%Y%m%d%H%M%S")
                os.rename(dest, old)
            save_state(root, dict(load_state(root), dest=dest))
            mfetch.rename_new(top, dest) if os.name == "nt" else os.rename(top, dest)
            return nm, old
        except mfetch.FetchStop as e:
            if e.code == "cancelled":
                raise
            why.append(f"{nm}: 도구를 받지 못함")
        except OSError as e:
            why.append(f"{nm}: 파일을 쓰지 못함({type(e).__name__})")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    raise StepFail("압축이 끝까지 풀리지 않았습니다 — " + " · ".join(why) + ". 압축은 남겨 두었습니다. 백신이나 저장 공간을 확인하고 다시 불러 주세요.")


def adopt_models(old, comfy_dir) -> tuple:
    """옆으로 옮긴 옛 엔진의 모델을 새 엔진에서도 쓰게(하드 링크 — 자리를 더 안 쓰고 옛 파일은 그대로). (연결한 수, 못 한 수)."""
    src, n, bad = os.path.join(old, "ComfyUI", "models"), 0, 0
    import engines
    for r, _d, fs in os.walk(src):
        for f in fs:
            if not f.lower().endswith(engines.MODEL_EXT):
                continue
            to = os.path.join(comfy_dir, "models", os.path.relpath(os.path.join(r, f), src))
            try:
                if not os.path.lexists(to):
                    os.makedirs(os.path.dirname(to), exist_ok=True)
                    os.link(os.path.join(r, f), to)
                n += 1
            except OSError:
                bad += 1
    return n, bad


def fill_dlls(t, comfy_dir) -> tuple:
    """msvcp140.dll 등이 엔진 파이썬 폴더에 없으면 윈도우 System32 에서 복사(12/22 M5 실측 해결법). (복사한 것, 꼭 필요한데 없는 것)."""
    import engines
    py = engines.portable_python(comfy_dir)
    if not py:
        return [], []
    d = os.path.dirname(py)
    src = str(t.get("vc_dll_dir") or "") or os.path.join(os.environ.get("SystemRoot") or "C:\\Windows", "System32")
    copied, missing = [], []
    for n in VC_DLLS:
        if os.path.isfile(os.path.join(d, n)):
            continue
        if os.path.isfile(os.path.join(src, n)):
            try:
                shutil.copy2(os.path.join(src, n), os.path.join(d, n))
                copied.append(n)
                continue
            except OSError:
                pass
        if n == VC_DLLS[0]:
            missing.append(n)
    return copied, missing


def start_comfy(app, t, comfy_dir, stop, steps, missing) -> str:
    """켜기. 안 되면 원인을 보고 다른 방법으로 한 번 더. 돌려줌 적을 말."""
    def w(s):
        steps.say(f"그림 엔진 켜는 중 {s}초")
        return stop.is_set()          # True 면 기다리지 않고 그만둠
    e = app.engines.ensure_comfy(attempts=1, on_wait=w)
    if e["ok"]:
        return "켜짐" if e["started"] else "이미 켜져 있음"
    if stop.is_set():
        raise Stopped()
    tail = ""
    try:
        with open(os.path.join(str(app.cfg["data_dir"]), "engine_comfy.out.log"), "rb") as f:
            f.seek(max(0, os.path.getsize(f.name) - 6000))
            tail = f.read().decode("utf-8", "replace").lower()
    except OSError:
        pass
    # 다른 방법: 런타임 파일 다시 채우고, 엔진 폴더를 PATH 앞에 넣어 한 번 더
    fill_dlls(t, comfy_dir)
    import engines
    d = os.path.dirname(engines.portable_python(comfy_dir) or os.path.join(comfy_dir, "x"))
    app.engines.extra_path = [d, os.path.join(d, "Scripts")]
    e = app.engines.ensure_comfy(attempts=1, on_wait=w)
    if e["ok"]:
        return "켜짐(두 번째 방법)"
    if stop.is_set():
        raise Stopped()
    dll = bool(missing) or bool(re.search(r"winerror 126|winerror 1114|msvcp140|c10\.dll|\.dll\"? or one of its dependencies", tail))
    why = ("윈도우 실행 파일(msvcp140.dll 등)이 없음" if dll else
           "그래픽 드라이버를 쓰지 못함" if re.search(r"hip|rocm|cuda|no gpu|driver", tail) else
           "메모리 부족" if "out of memory" in tail or "memoryerror" in tail else "켜는 명령이 응답하지 않음")
    raise StepFail(f"그림 엔진이 켜지지 않습니다 — {why}.",
                   {"block": {"why": "vc", "page": VC_REDIST, "line": "마이크로소프트 공식 실행 파일 묶음을 한 번 설치한 뒤 다시 불러 주세요", "button": "공식 설치 파일 받기"}} if dll else {})


def ensure_workflow(t, comfy_dir) -> str:
    """기본 그림 틀이 없으면 받아 둔 체크포인트로 만든다(있으면 건드리지 않음)."""
    p = str(t.get("comfy_workflow") or "")
    if not p or os.path.isfile(p):
        return ""
    d = os.path.join(comfy_dir, "models", "checkpoints")
    names = sorted(os.path.relpath(os.path.join(r, f), d) for r, _d, fs in os.walk(d) for f in fs
                   if f.lower().endswith((".safetensors", ".ckpt"))) if os.path.isdir(d) else []
    if not names:
        return ""
    try:
        with open(os.path.join(_HERE, "mcp", "comfy_workflow.example.json"), "r", encoding="utf-8") as f:
            wf = json.load(f)
        for n in wf.values():
            if n.get("class_type") == "CheckpointLoaderSimple":
                n["inputs"]["ckpt_name"] = names[0]
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(wf, f, ensure_ascii=False, indent=2)
        return names[0]
    except (OSError, ValueError):
        return ""


def test_image(app, stop) -> tuple:
    if app.engines.outside():
        return [], "그림 엔진이 이 PC 밖에 있어 시험 그림은 그리지 않았습니다"
    spec = {"row": None, "group": "comfy_image", "mcp_name": "comfy_image", "fn": "comfy_image", "server": "builtin:comfy_image"}
    r = {}
    for a in ({"prompt": "a small potted plant on a wooden desk, soft morning window light", "subject": "product"},
              {"prompt": "portrait of an office worker in a navy suit, soft window light", "subject": "person"}):
        r = app.hub.run(spec, a, stop)
        if stop.is_set():
            raise Stopped()
        if r["ok"] and (r.get("sc") or {}).get("images"):
            return [str(x) for x in r["sc"]["images"]], ""
    return [], str(r.get("summary") or "그림이 나오지 않음")


def run_install(app, args, stop, steps: Steps):
    import engines
    t = app.cfg["tools"]
    root = os.path.abspath(str(t.get("comfy_install_root") or "."))
    net = Net(t)
    ctx = Ctx(stop, steps.progress)

    def fetch(url, target, sha, label, room=0):
        m = mfetch.ModelFetch(net.connect, Blocked, retry_wait=float(t.get("download_retry_wait_sec", 2)),
                              tries=int(t.get("download_retry_tries", 20)),
                              margin_bytes=float(t.get("disk_margin_gb", 2)) * mfetch.GB + room, sha_origin=lambda s, u: False)
        return m.run([{"url": url, "url_key": os.path.basename(target) + ":" + (sha or url), "sha256": sha}],
                     os.path.dirname(target), target, ctx, label)
    # 1) 찾기
    steps.start("이미 있는지 보기")
    up = app.engines.comfy_up()
    comfy_dir = (running_dir(app) if up else "") or find_install(t)
    if comfy_dir or up:
        steps.ok("있음 — 다시 깔지 않고 연결만" if comfy_dir else "이미 켜져 있는 엔진에 연결만")
    else:
        steps.ok("없음")
        # 2) 받기
        steps.start("그림 엔진 받기")
        steps.say("공식 릴리스 확인 중")
        a = pick_asset(t, net)
        # 앱이 받은 압축은 무작위 이름으로 두고 기록에 적는다 — 이어 받기·다시 풀기·지우기는 기록에 있는 것만
        sf = load_state(root)
        archive = str(sf.get("archive") or "")
        mine = bool(archive) and _same(os.path.dirname(archive), os.path.join(root, "downloads"))
        if mine and (sf.get("sha256") != a["sha256"] or sf.get("url") != a["url"] or sf.get("broken")):
            for x in (archive, archive + ".part", archive + ".part.json"):      # 옛 판이거나 목록을 못 읽은 것 — 새로 받는다
                if os.path.isfile(x):
                    os.remove(x)
            mine = False
        if not mine:
            stem, ext = os.path.splitext(a["name"])
            archive = os.path.join(root, "downloads", f"{stem}-{secrets.token_hex(4)}{ext}")
            sf = dict({k: v for k, v in sf.items() if k == "dest"}, archive=archive, sha256=a["sha256"], url=a["url"])
            save_state(root, sf)
        if os.path.isfile(archive) and (not a["sha256"] or mfetch.sha256_file(archive, stop) == a["sha256"]):
            steps.ok("받아 둔 파일 있음(건너뜀)")
        else:
            if os.path.isfile(archive):
                os.remove(archive)              # 앱이 받은 것인데 지문이 달라짐
            r = fetch(a["url"], archive, a["sha256"], "그림 엔진 받는 중", UNPACK_BYTES if os.name == "nt" else 0)
            steps.ok(f"{a['tag']} · {mfetch.gb(r['bytes'])}" + (f" · {r['resumed']}번 이어 받음" if r["resumed"] else "") +
                     (" · 지문 확인함" if a["sha256"] else ""))
        # 3) 풀기
        steps.start("압축 풀기")
        try:
            how, old = unpack(t, net, archive, root, stop, steps, fetch, a["tag"])
        except StepFail as e:
            if len(e.args) > 1 and e.args[1].get("broken") and not a["sha256"]:
                save_state(root, dict(load_state(root), broken=True))      # 지문을 몰라 상했는지 알 수 없음 → 다음에는 새로 받는다
            steps.fail("끝까지 풀리지 않음")
            raise StepFail(e.args[0])
        comfy_dir = os.path.join(root, PORTABLE, "ComfyUI")
        steps.ok(how)
        if old:
            n, bad = adopt_models(old, comfy_dir)
            if n or bad:
                steps.ok(f"{n}개 새 엔진에 연결함" + (f" · {bad}개는 못 함" if bad else "") + " · 옛 폴더는 그대로 둠: " + os.path.basename(old), "쓰던 모델")
            else:
                steps.ok("쓸 수 없어 옆에 그대로 둠: " + os.path.basename(old), "옛 폴더")
        try:
            os.remove(archive)                  # 다 풀었으니 1.6GB 비움
        except OSError:
            pass
        save_state(root, {"dest": os.path.join(root, PORTABLE)})
    # 4) 런타임 파일
    missing = []
    if comfy_dir and not up:
        steps.start("실행 파일 채우기")
        copied, missing = fill_dlls(t, comfy_dir)
        steps.ok(("복사함: " + ", ".join(copied)) if copied else ("윈도우에 없는 파일: " + ", ".join(missing) if missing else "이미 다 있음(건너뜀)"))
    # 5) 연결
    if comfy_dir:
        steps.start("설정 연결")
        if os.path.normcase(os.path.abspath(str(t.get("comfy_dir") or "."))) == os.path.normcase(os.path.abspath(comfy_dir)) and \
                str(app.cfg.get("_comfy_dir_configured") or "") == str(t.get("comfy_dir")):
            steps.ok("이미 연결됨(건너뜀)")
        else:
            t["comfy_dir"] = comfy_dir
            app.cfg["_comfy_dir_configured"] = comfy_dir
            steps.ok("저장함" if save_config(app, {"tools": {"comfy_dir": comfy_dir.replace("\\", "/")}}) else "이번에만 적용(설정 파일에 저장하지 못함)")
    # 6) 켜기
    steps.start("켜기")
    try:
        steps.ok(start_comfy(app, t, comfy_dir, stop, steps, missing))
    except StepFail as e:
        steps.fail(str(e.args[0]).split("— ")[-1].rstrip("."))
        raise
    # 7) 모델
    block, bad = None, 0
    for i, m in enumerate(args.get("models") or [], 1):
        nm = m.get("filename") or urllib.parse.unquote(urllib.parse.urlsplit(m["url"]).path.rstrip("/").rsplit("/", 1)[-1])
        steps.start(f"모델 {i} {nm}")
        r = app.hub.run_hand("comfy_setup", dict({"action": "download_model"}, **m), stop, steps.progress)
        if stop.is_set():
            raise Stopped()
        b = (r.get("sc") or {}).get("block")
        if r["ok"]:
            steps.ok("받음 · " + str(r["sc"].get("size_text") or ""))
        elif r["summary"] == "이미 있음":
            steps.ok("이미 있음(건너뜀)")
        elif isinstance(b, dict):
            bad += 1
            block = block or dict(b, line="모델 페이지에서 사용 동의를 누르고, 설정의 「모델 사이트 열쇠」에 본부장님 열쇠를 넣어 주세요")
            steps.ok("동의·열쇠가 필요해 넘어감 — " + str(b.get("page") or "모델 페이지 확인"))
        else:
            bad += 1
            steps.ok("받지 못함: " + r["summary"])
    # 8) 시험 그림
    steps.start("시험 그림")
    images = []
    extra = {"block": block} if block else {}
    if comfy_dir and engines.count_models(comfy_dir) == 0:
        steps.ok("모델이 아직 없어 건너뜀")
        return "그림 엔진이 켜졌습니다. 이제 모델만 받으면 됩니다.", extra
    if comfy_dir:
        ensure_workflow(t, comfy_dir)
    images, why = test_image(app, stop)
    steps.ok(f"{len(images)}장 나옴" if images else "그리지 못함: " + why)
    if images:
        extra["images"] = images
        return "그림 엔진이 연결됐고 시험 그림이 나왔습니다." + (f" 모델 {bad}개는 아래를 봐 주세요." if bad else ""), extra
    return "그림 엔진은 켜졌지만 시험 그림은 나오지 않았습니다. 모델이나 그림 틀을 확인해야 합니다.", extra


self_grow.ops = sys.modules.get(__name__)
