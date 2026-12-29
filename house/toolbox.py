# -*- coding: utf-8 -*-
"""도구 상자 — 표준 MCP 서버(stdio)를 켜고, 목록을 받고, 부르고, 죽으면 다시 켠다. 부르는 데 시간 제한은 없다.

- Server: 프로세스 하나. 여러 부르기를 id 로 짝지어 나란히 돌린다. 진행 알림과 취소(notifications/cancelled)를 전한다.
- Toolbox: 묶음(내장 mcp/*.py + 설정의 mcp_servers + 집 안 도구)을 모아 두뇌에게 줄 목록을 만든다.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time

import conf
import kids

LABELS = {"web_search": "웹 검색", "files_read": "자료 읽기", "pc_hands": "PC 손", "comfy_image": "그림", "comfy_video": "영상", "comfy_hands": "그림 준비", "model_hands": "두뇌·엔진 준비",
          "media_edit": "편집", "browser_hands": "크롬 손", "memory_shelf": "지난 대화 찾기", "method_shelf": "공법 책장", "my_tools": "직접 만든 도구", "google": "구글",
          "kling": "클링", "topview": "탑뷰", "elevenlabs": "일레븐랩스", "dropshot": "드롭샷"}
REMOTE = ("kling", "topview", "elevenlabs", "dropshot")
WHAT = {"web_search": "인터넷 찾기·주소 읽기", "files_read": "이 PC 파일 읽기", "pc_hands": "명령 실행·파일 쓰기", "comfy_image": "이 PC 로 그림(0원)", "comfy_video": "이 PC 로 영상(0원)",
        "comfy_hands": "사진 고치기·그림 모델 받기·흐름 저장", "model_hands": "두뇌 찾기·그림 엔진 깔기", "media_edit": "영상·이미지·소리 편집", "browser_hands": "크롬으로 사이트 열고 누르기",
        "memory_shelf": "지난 대화 찾기", "method_shelf": "만드는 법 책장", "my_tools": "직접 만든 도구", "google": "드라이브·지메일·캘린더", "kling": "클링 그림·영상(크레딧)", "topview": "탑뷰 그림·영상(크레딧)",
        "elevenlabs": "목소리·소리(크레딧)", "dropshot": "드롭샷 그림·영상(크레딧)"}
WHAT["home"] = "창고 자세히·받기 목록·모델 빼기·한 벌·꾸밈 보기·배운 것 보기와 잊기·도구 만들기·바깥 서비스 잇기"
OPEN_TOOL, USE_TOOL = "open_tools", "use_tool"
# 처음부터 싣는 도구(자주 쓰는 것). 차례를 바꾸면 두뇌가 앞부분을 처음부터 다시 읽는다.
BASE = ("web_search", "fetch_url", "read_file", "list_files", "pc_run", "pc_write_file", "comfy_image", "comfy_edit", "comfy_video", "browser_open", "browser_look", "browser_click", "browser_type",
        "memory_find", "store_search", "store_get", "shelf_list", "shelf_use", "look_set", "self_set", "learn_add")
WAIT_START = 90.0


class Gone(Exception):
    """도구 프로세스가 꺼졌다."""


class Stopped(Exception):
    pass


def end_tree(p):
    try:
        if p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, creationflags=0x08000000)
            else:
                os.killpg(p.pid, signal.SIGKILL)
        p.wait(timeout=5)
    except Exception:  # noqa — 이미 꺼짐
        pass


class Server:
    def __init__(self, sid, command, args, env=None, log=None, cwd=None):
        self.sid, self.command, self.args, self.env, self.log, self.cwd = sid, command, list(args), dict(env or {}), log or (lambda *a, **k: None), cwd or conf.ROOT
        self.proc, self.tools, self.next_id = None, None, 0
        self.start_lock, self.lock, self.wait = threading.Lock(), threading.Lock(), {}

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def ensure(self):
        with self.start_lock:
            if self.alive():
                return
            self.tools = None
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", **self.env)
            kw = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
            self.proc = subprocess.Popen([self.command, *self.args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd=self.cwd, **kw)
            threading.Thread(target=self._read, args=(self.proc,), daemon=True, name="mcp-" + self.sid).start()
            try:
                self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "house", "version": "1"}}, limit=WAIT_START)
                self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            except Exception:
                end_tree(self.proc)
                raise
            self.log("tool_on", id=self.sid)

    def _read(self, p):
        try:
            for line in p.stdout:
                try:
                    o = json.loads(line.decode("utf-8"))
                except ValueError:
                    continue
                if not isinstance(o, dict):
                    continue
                if o.get("method") == "notifications/progress":
                    pr = o.get("params") or {}
                    w = self.wait.get(pr.get("progressToken"))
                    if w and w["progress"]:
                        try:
                            w["progress"](pr)
                        except Exception:  # noqa
                            pass
                elif "method" in o and "id" in o:      # 서버가 우리에게 묻는 것(ping 등)
                    self._send({"jsonrpc": "2.0", "id": o["id"], **({"result": {}} if o["method"] == "ping" else {"result": {"roots": []}} if o["method"] == "roots/list" else
                                                                     {"error": {"code": -32601, "message": "method not found"}})})
                elif "id" in o and o["id"] in self.wait:
                    w = self.wait[o["id"]]
                    w["resp"] = o
                    w["ev"].set()
        except (OSError, ValueError, Gone):
            pass
        with self.lock:
            for w in self.wait.values():
                if w["proc"] is p:
                    w["ev"].set()

    def _send(self, o):
        data = (json.dumps(o, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            with self.lock:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
        except (OSError, ValueError, AttributeError) as e:
            raise Gone() from e

    def _rpc(self, method, params, limit=None, stop=None, progress=None):
        with self.lock:
            self.next_id += 1
            i = self.next_id
            w = self.wait[i] = {"ev": threading.Event(), "resp": None, "proc": self.proc, "progress": progress}
        try:
            if progress:
                params = dict(params, _meta={"progressToken": i})
            self._send({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
            t0, told = time.time(), 0.0
            while not w["ev"].wait(0.1):
                if limit and time.time() - t0 > limit:
                    raise TimeoutError(method)
                if stop is not None and stop.is_set():
                    if not told:
                        told = time.time()
                        self._send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": i, "reason": "user"}})
                    elif time.time() - told > 8:      # 취소를 모르는 도구 — 혼자 도는 중이면 꺼서 멈춘다(다음에 다시 켜짐)
                        if len(self.wait) == 1:
                            self.close(0)
                        raise Stopped()
            if w["resp"] is None:
                raise Gone()
            if "error" in w["resp"]:
                raise RuntimeError(str((w["resp"]["error"] or {}).get("message") or "오류")[:200])
            return w["resp"].get("result") or {}
        finally:
            with self.lock:
                self.wait.pop(i, None)

    def list(self, fresh=False) -> list:
        self.ensure()
        if self.tools is None or fresh:
            out, cur = [], None
            for _ in range(50):
                r = self._rpc("tools/list", {"cursor": cur} if cur else {}, limit=WAIT_START)
                out += [t for t in r.get("tools") or [] if isinstance(t, dict) and t.get("name")]
                cur = r.get("nextCursor")
                if not cur:
                    break
            self.tools = out
        return self.tools

    def call(self, name, args, stop=None, progress=None) -> dict:
        self.ensure()
        return self._rpc("tools/call", {"name": name, "arguments": args}, stop=stop, progress=progress)

    def close(self, wait=3.0):
        p, self.proc, self.tools = self.proc, None, None
        if p is None:
            return
        try:
            p.stdin.close()
            p.wait(timeout=wait)
        except Exception:  # noqa
            pass
        end_tree(p)


# ---------------------------------------------------------------- 내장 도구를 켜는 인자
def builtin(cfg, db_path) -> dict:
    """{묶음 이름: [스크립트, 인자…]}. 옛 앱이 켜던 것과 같은 인자, 자리만 새 폴더."""
    t, cc, g, m, data = cfg["tools"], cfg["connectors"], cfg["google"], cfg["media_edit"], cfg["data_dir"]
    s, js, mc = str, lambda v: json.dumps(v, ensure_ascii=False), str(int(t.get("result_max_chars", 8000)))
    allow = lambda ds: [x for d in ds for x in ("--allow-dir", d)]      # noqa: E731
    memory = float((cfg.get("store") or {}).get("memory_gb") or 0)
    out = {
        "web_search": ["web_search.py", "--order", ",".join(t.get("search_order") or ["bing", "daum", "ddg"]), "--bing-base", t["search_bing_base"], "--daum-base", t["search_daum_base"], "--base", t["search_base"],
                       "--lite-base", t["search_lite_base"], "--timeout", s(float(t.get("timeout_sec", 30))), "--max-chars", mc],
        "files_read": ["files_read.py", "--root", t["files_dir"], "--max-chars", mc, "--keys-dir", os.path.join(data, "connectors")],
        "pc_hands": ["pc_hands.py", "--work-dir", t["pc_work_dir"], "--shell-json", js(t.get("pc_shell") or []), "--timeout", "600", "--max-chars", s(int(t.get("pc_output_max_chars", 8000)))],
        "comfy_image": ["comfy_image.py", "--comfy-url", t["comfy_url"], "--workflow", t["comfy_workflow"], "--out-dir", t["images_dir"], "--placeholder", t.get("comfy_placeholder") or "{{PROMPT}}",
                        "--timeout", s(float(t.get("comfy_image_timeout_sec", 7200))), "--http-timeout", "120", "--comfy-dir", t["comfy_dir"]],
        "comfy_video": ["comfy_video.py", "--comfy-url", t["comfy_url"], "--out-dir", t["videos_dir"], "--images-dir", t["images_dir"], "--attach-root", cfg["attach_dir"], "--edit-dir", m["out_dir"],
                        "--comfy-dir", t["comfy_dir"]],
        "comfy_hands": ["comfy_hands.py", "--comfy-url", t["comfy_url"], "--comfy-dir", t["comfy_dir"], "--workflows-dir", t["comfy_workflows_dir"], "--edit-workflow", t["comfy_edit_workflow"], "--images-dir", t["images_dir"],
                        "--attach-root", cfg["attach_dir"], "--size-hosts", s(t.get("size_check_hosts") or ""), "--download-allow-origin", s(t.get("download_allow_origin") or ""),
                        "--max-download-gb", s(float(t.get("comfy_max_download_gb", 2000))), "--download-timeout", s(float(t.get("comfy_download_timeout_sec", 604800))), "--edit-timeout", s(float(t.get("comfy_edit_timeout_sec", 7200))),
                        "--alternates", js(t.get("model_alternates") or []), "--retry-wait", s(float(t.get("download_retry_wait_sec", 2))), "--retry-tries", s(int(t.get("download_retry_tries", 20))),
                        "--disk-margin-gb", s(float(t.get("disk_margin_gb", 2))), "--git-json", js(t.get("git_command") or []), "--keys-file", cfg["keys_file"], "--hf-base", cfg["store"]["hf_base"],
                        "--civitai-base", cfg["store"]["civitai_base"], "--civitai-nsfw", s(t.get("civitai_nsfw") or ""), "--text-guard", "1" if t.get("comfy_text_guard") else "0"],
        "model_hands": ["model_hands.py", "--ollama-url", cfg["ollama_url"], "--model", cfg["model"], "--comfy-dir", t["comfy_dir"], "--disk-dir", data, "--memory-gb", s(memory)],
        "media_edit": ["media_edit.py", "--out-dir", m["out_dir"], "--ffmpeg", s(m.get("ffmpeg") or ""), "--timeout", s(float(m.get("timeout_sec", 21600))), "--download-max-mb", s(float(m.get("download_max_mb", 20000))),
                       "--any-input", "1", *allow(list(dict.fromkeys([*(m.get("allow_dirs") or []), m["out_dir"], t["videos_dir"], t["images_dir"], cfg["attach_dir"]])))],
        "browser_hands": ["browser_hands.py", "--profile-dir", t["browser_profile_dir"], "--profile-new", "1", "--shots-dir", t["browser_shots_dir"], "--download-dir", t["browser_download_dir"],
                          "--headless", "1" if t.get("browser_headless") is True else "0", "--sandbox", "0" if t.get("browser_sandbox") is False else "1", "--executable", s(t.get("browser_executable") or ""),
                          "--shots-keep", s(int(t.get("browser_shots_keep", 200))), "--shots-hours", s(float(t.get("browser_shots_hours", 72))), "--hold", "0", "--act", "1"],
        "memory_shelf": ["memory_shelf.py", "--db", db_path, "--max-chars", mc],
        "method_shelf": ["method_shelf.py", "--skills-dir", os.path.join(conf.ROOT, "skills"), "--max-chars", mc],
        "my_tools": ["my_tools.py", "--dir", cfg["my_tools_dir"], "--work-dir", t["pc_work_dir"]],
        "google": ["google_tools.py", "--data-dir", data, "--config", cfg["_config_path"], "--timeout", s(float(cc.get("timeout_sec", 120))), "--allow-send", "1" if g.get("allow_send") else "0",
                   "--allow-delete", "1" if g.get("allow_delete") else "0", "--download-root", cfg["attach_dir"], *allow(g.get("upload_dirs") or [])],
    }
    for k in REMOTE:
        out[k] = ["remote_bridge.py", "--connector", k, "--data-dir", data, "--url", s(cc[k].get("url") or ""), "--timeout", s(float(cc.get("timeout_sec", 120)))]
    out["elevenlabs"] += ["--out-dir", cc["elevenlabs"]["audio_dir"], "--rest-base", s(cc["elevenlabs"].get("rest_base") or "https://api.elevenlabs.io"), "--config", cfg["_config_path"], *allow([cfg["attach_dir"], cc["elevenlabs"]["audio_dir"]])]
    return out


# ---------------------------------------------------------------- 설명 다듬기(도구는 빼지 않는다)
_CARDY = re.compile(r"✅|카드|여쭙|되묻|말씀드린|summary")


def master(text) -> str:
    """도구 모듈이 쓰는 옛 부름말을 이 집 말로."""
    for a, b in (("본부장님께", "주인에게"), ("본부장님 ", "주인의 "), ("본부장님", "주인"), ("본부장", "주인"), ("차선우 전용 ", "이 집 전용 ")):
        text = text.replace(a, b)
    return text


def house_say(group, text, bad) -> str:
    """도구가 스스로 지은 말만 이 집 말로 바꾼다. 파일 · 웹 페이지 · 대화에서 읽어 온 글은 그대로 둔다."""
    if bad and re.search(r"미성년으로 표시된 (모델|파일)", text):
        return kids.SAY
    if bad or group in ("comfy_hands", "comfy_image", "comfy_video", "model_hands"):
        return master(text)
    lines = text.split("\n")
    if group in ("pc_hands", "method_shelf"):
        lines[0] = master(lines[0])
    elif group == "memory_shelf":
        lines = [re.sub(r"(^|」 |물으신 말 — )본부장님: ", r"\1주인: ", re.sub(r"(^|」 )차선우: ", r"\1나: ", x)) for x in lines]
        lines[0] = master(lines[0])
    elif group == "browser_hands":
        lines = [master(x) if re.match(r"\(|회사 구글|로그인 화면입니다|「사람인지|비밀번호를 넣는|사이트로 나가려던|확인창 ", x) else x for x in lines]
    return "\n".join(lines)


def short(text, n=130) -> str:
    """앞 문장 몇 개만. 옛 앱의 확인 카드 이야기는 이 집에 없으니 뺀다."""
    text = re.sub(r"[—·\-]?\s*(?:생성\s*—\s*)?(?:본부장님\s*)?✅[^.)]*\.?", "", str(text or ""))
    keep, size = [], 0
    for p in re.split(r"(?<=[.다])\s+|\n", re.sub(r"\s+", " ", str(text or "")).strip()):
        if p and not _CARDY.search(p):
            if size and size + len(p) > n:
                break
            keep.append(p)
            size += len(p)
    t = master(" ".join(keep) or re.sub(r"\s+", " ", str(text or "")))
    return t if len(t) <= n * 2 else t[:n * 2 - 1] + "…"


HIDE = {"mode_plan": ("mode", "plan_id", "output_name")}


def slim(schema, two_step=False, depth=0) -> dict:
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}
    out = {k: v for k, v in schema.items() if k in ("type", "enum", "required", "default") or k in ("anyOf", "oneOf") and depth < 3}
    if isinstance(schema.get("description"), str) and depth:
        d = short(schema["description"], 50)
        if d:
            out["description"] = d[:90]
    if isinstance(schema.get("properties"), dict):
        skip = set(HIDE["mode_plan"]) if two_step and depth == 0 else set()
        out["properties"] = {k: slim(v, depth=depth + 1) for k, v in schema["properties"].items() if k not in skip and not (depth == 0 and k == "summary" and "카드" in str((v or {}).get("description")))}
        if "required" in out:
            out["required"] = [r for r in out["required"] if r in out["properties"]]
    if isinstance(schema.get("items"), dict):
        out["items"] = slim(schema["items"], depth=depth + 1)
    if depth == 0:
        out.setdefault("type", "object")
        out.setdefault("properties", {})
    return out


def tokens(o) -> int:
    """글자 수로 어림한 토큰(한글 한 자 ≈ 0.8, 영어 네 자 ≈ 1)."""
    s = o if isinstance(o, str) else json.dumps(o, ensure_ascii=False)
    return int(len(s.encode("utf-8")) / 3.6) + 4


class Toolbox:
    def __init__(self, cfg, db, log, home=None):
        self.cfg, self.db, self.log, self.home = cfg, db, log, home or {}      # home: 집 안 도구 {이름: {spec, run}}
        self.lock, self.bad = threading.Lock(), {}
        py = cfg["tools"].get("python") or sys.executable
        self.servers, self.labels = {}, dict(LABELS)
        for k, a in builtin(cfg, db.path).items():
            self.servers[k] = Server(k, py, [os.path.join(conf.MCP, a[0]), *a[1:]], log=log)
        self.my_mark = None
        for x in cfg.get("mcp_servers") or []:
            sid = re.sub(r"[^A-Za-z0-9_-]", "_", str(x.get("id") or ""))[:40]
            if sid and x.get("command") and sid not in self.servers:
                self.servers[sid] = Server(sid, x["command"], [str(v) for v in x.get("args") or []], x.get("env"), log, x.get("cwd"))
                self.labels[sid] = str(x.get("label") or sid)

    def warm(self):
        for k in self.servers:
            if self.on(k):
                threading.Thread(target=self._warm, args=(k,), daemon=True).start()

    def _warm(self, k):
        try:
            self.servers[k].list()
            self.bad.pop(k, None)
        except Exception as e:  # noqa — 하나가 안 켜져도 나머지는 된다
            self.bad[k] = time.time()
            self.log("tool_off", id=k, err=type(e).__name__)

    def on(self, k) -> bool:
        v = (self.db.getj("tools_on", {}) or {}).get(k)
        return v if isinstance(v, bool) else k not in (self.cfg.get("off") or [])

    def turn(self, changes: dict):
        cur = self.db.getj("tools_on", {}) or {}
        cur.update({k: bool(v) for k, v in changes.items() if k in self.servers})
        self.db.setj("tools_on", cur)
        for k, v in changes.items():
            if k in self.servers:
                if v:
                    threading.Thread(target=self._warm, args=(k,), daemon=True).start()
                else:
                    self.servers[k].close(1)

    def restart(self, k):
        """연결이나 설정이 바뀐 묶음 하나만 껐다가 다시."""
        self.servers[k].close(1)
        if self.on(k):
            threading.Thread(target=self._warm, args=(k,), daemon=True).start()

    def reargs(self):
        """설정(그림 엔진 폴더 등)이 바뀐 뒤 켜는 인자를 새로."""
        for k, a in builtin(self.cfg, self.db.path).items():
            new = [os.path.join(conf.MCP, a[0]), *a[1:]]
            if self.servers[k].args != new:
                self.servers[k].args = new
                self.restart(k)

    def public(self) -> list:
        return [{"id": k, "label": self.labels.get(k, k), "on": self.on(k), "ok": s.alive() and s.tools is not None} for k, s in self.servers.items()]

    def _tools(self, k) -> list:
        s = self.servers[k]
        if k == "my_tools":      # 새로 만든 도구가 바로 보이게 폴더가 달라졌으면 다시 켠다
            d = self.cfg["my_tools_dir"]
            mark = sorted((n, os.stat(os.path.join(d, n)).st_mtime_ns) for n in os.listdir(d)) if os.path.isdir(d) else []
            if mark != self.my_mark:
                self.my_mark = mark
                self.bad.pop(k, None)
                s.close(1)
            if not mark:
                return []
        if s.tools is not None and s.alive():
            return s.tools if not (k in REMOTE and len(s.tools) <= 1) else s.list(True)
        if time.time() - self.bad.get(k, 0) < 60:
            return []
        try:
            got = s.list()
            self.bad.pop(k, None)
            return got
        except Exception as e:  # noqa
            self.bad[k] = time.time()
            self.log("tool_off", id=k, err=type(e).__name__)
            return []

    def specs(self) -> dict:
        """{두뇌가 부르는 이름: {server, name, group, label, tool(올라마 꼴), size, core}}"""
        out = {}
        for n, h in self.home.items():
            tool = {"type": "function", "function": {"name": n, "description": h["desc"], "parameters": h["schema"]}}
            out[n] = {"group": "home", "name": n, "label": h["label"], "tool": tool, "size": tokens(tool), "core": True}
        groups = [k for k in self.servers if self.on(k)]
        got = {}
        ts = [threading.Thread(target=lambda k=k: got.__setitem__(k, self._tools(k)), daemon=True) for k in groups]
        for t in ts:
            t.start()
        end = time.time() + 25
        for t in ts:
            t.join(max(0.0, end - time.time()))
        for k in groups:
            pol = conf.old("remote_bridge").POLICIES[k]["allow"] if k in REMOTE else None
            for t in list(got.get(k) or []):
                n = re.sub(r"[^A-Za-z0-9_.-]", "_", t["name"])[:60]
                if n in out:
                    n = (k + "__" + n)[:64]
                two = "plan_id" in ((t.get("inputSchema") or {}).get("properties") or {})
                tool = {"type": "function", "function": {"name": n, "description": short(t.get("description")), "parameters": slim(t.get("inputSchema"), two)}}
                out[n] = {"group": k, "name": t["name"], "label": self.labels.get(k, k), "tool": tool, "size": tokens(tool), "two": two, "core": pol is None or t["name"] in pol, "raw": t}
        return out

    def pack(self, specs: dict) -> tuple:
        """두뇌에게 늘 싣는 도구 목록과 이름들. 목록은 켜 둔 묶음이 같으면 글자 하나까지 같다(올라마의 앞부분 재사용이 깨지지 않게).
        자주 쓰는 것만 바로 싣고, 나머지는 open_tools 로 쓰는 법을 읽은 뒤 use_tool 로 부른다 — 목록은 그대로다."""
        show = [n for n in BASE if n in specs]
        on = [k for k in ["home", *self.servers] if (k == "home" or self.on(k)) and (k != "my_tools" or any(s["group"] == k for s in specs.values()))]
        more = [k for k in on if any(s["group"] == k and n not in show for n, s in specs.items()) or k in REMOTE or k == "google"]
        tools = [specs[n]["tool"] for n in show]
        if more:
            desc = "더 있는 도구의 쓰는 법을 읽는다. 묶음: " + "; ".join(f"{g}={WHAT.get(g) or self.labels.get(g, g)}" for g in more)
            tools += [{"type": "function", "function": {"name": OPEN_TOOL, "description": desc, "parameters": {"type": "object", "properties": {"group": {"type": "string", "enum": more}}, "required": ["group"]}}},
                      {"type": "function", "function": {"name": USE_TOOL, "description": "open_tools 로 읽은 도구를 부른다", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "args": {"type": "object"}}, "required": ["name", "args"]}}}]
        return tools, show

    def close(self):
        ts = [threading.Thread(target=s.close, args=(14 if k == "browser_hands" else 2,)) for k, s in self.servers.items() if s.proc]
        for t in ts:
            t.start()
        for t in ts:
            t.join(16)


def text_of(res: dict) -> str:
    return "\n".join(str(c.get("text") or "") if c.get("type") == "text" else f"[{c.get('type')}]" for c in res.get("content") or [] if isinstance(c, dict)).strip()
