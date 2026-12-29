#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""8판 엔진 스스로 켜기(덧붙임 1·2) — 「엔진을 켠 뒤 이어서 할까요」 묻지 않고, 안 떠 있으면 앱이 켜고 응답을 기다린 뒤 이어 간다.

- 차선우 모델 엔진(올라마): GET /api/version 이 안 되면 설정 ollama_start_command(비우면 ["ollama", "serve"])를 띄우고
  최대 ollama_start_wait_sec(기본 90초) 기다린다. 같은 이유로 2번 못 켜면 그때만 멈춤(부르는 쪽이 멈춤 카드).
- 그림 엔진(ComfyUI, 언제나 --disable-auto-launch = 그래프 창 안 뜸): GET /system_stats 가 안 되면 comfy_start_command(비우면 ComfyUI 폴더 옆 python_embeded 로
  main.py)를 띄운다. 켤 때는 언제나 --reserve-vram 4(설정 comfy_reserve_vram). 최대 comfy_start_wait_sec(기본 240초).
  앱이 켠 8188 이 GGUF 노드(ComfyUI-GGUF) 설치 전에 켜진 것이면(노드 폴더는 있는데 UnetLoaderGGUF 가 안 보임) 다시 켠다.
  앱이 켜지 않은 ComfyUI 는 끄지 않는다.
- ComfyUI 폴더 자동 찾기: 설정값 · C:/VTM/chaseonu/ComfyUI_windows_portable/ComfyUI · C:/VTM/ComfyUI 중
  models 안에 실제 모델 파일이 가장 많은 곳(모델이 있는 쪽 하나로 맞춤).
로그에는 시각·엔진 이름·성공 여부·걸린 초만.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

import comfy_swap

COMFY_CANDIDATES = ("C:/VTM/chaseonu/ComfyUI_windows_portable/ComfyUI", "C:/VTM/ComfyUI",
                    "C:/VTM/chaseonu/ComfyUI", "C:/ComfyUI_windows_portable/ComfyUI",
                    # 사용자 개인 PC(M5): 앱이 C:/chaseonu/app 에 있는 자리
                    "C:/chaseonu/comfy/ComfyUI_windows_portable/ComfyUI",
                    "C:/chaseonu/ComfyUI_windows_portable/ComfyUI", "C:/chaseonu/ComfyUI",
                    "C:/chaseonu/app/ComfyUI_windows_portable/ComfyUI")
MODEL_EXT = (".safetensors", ".gguf", ".ckpt", ".pt", ".pth", ".sft", ".bin", ".onnx")
MODEL_SUBDIRS = ("diffusion_models", "unet", "checkpoints", "loras", "text_encoders", "clip", "vae", "frame_interpolation")
GGUF_NODE = "UnetLoaderGGUF"


def count_models(comfy_dir: str) -> int:
    n = 0
    for sub in MODEL_SUBDIRS:
        d = os.path.join(comfy_dir, "models", sub)
        if not os.path.isdir(d):
            continue
        for _root, _dirs, files in os.walk(d):
            n += sum(1 for f in files if f.lower().endswith(MODEL_EXT))
    return n


def find_comfy_dir(configured: str = "", extra=(), *, prefer_runnable=False) -> tuple:
    """(고른 폴더, 후보별 모델 수 dict). 모델이 있는 쪽 하나. 다 0 이면 설정값 그대로."""
    seen, scores = [], {}
    for c in [configured, *extra, *COMFY_CANDIDATES]:
        if not c:
            continue
        k = os.path.normcase(os.path.abspath(c))
        if k in seen:
            continue
        seen.append(k)
        if os.path.isdir(os.path.join(c, "models")) or os.path.isfile(os.path.join(c, "main.py")):
            scores[c] = count_models(c)
    if prefer_runnable:
        ready = [c for c in scores if os.path.isfile(os.path.join(c, "main.py")) and portable_python(c)]
        if ready:
            return max(ready, key=scores.get), scores
    best = max(scores.items(), key=lambda kv: kv[1], default=(configured, 0))
    if best[1] <= 0:
        # 모델은 아직 없어도, 설정한 폴더가 이 PC 에 아예 없고 깔린 엔진이 있으면 그 엔진
        here = [c for c in scores if c != configured and portable_python(c)]
        return (here[0] if here and configured not in scores else configured), scores
    return best[0], scores


def portable_python(comfy_dir: str) -> str:
    """ComfyUI 휴대판의 python_embeded\\python.exe(ComfyUI 폴더의 윗 폴더). 없으면 ''."""
    for root in (os.path.dirname(os.path.abspath(comfy_dir)), os.path.abspath(comfy_dir)):
        for exe in ("python.exe", "python"):
            p = os.path.join(root, "python_embeded", exe)
            if os.path.isfile(p):
                return p
    return ""


def with_reserve(cmd: list, gb) -> list:
    cmd = list(cmd)
    if "--reserve-vram" in cmd:
        i = cmd.index("--reserve-vram")
        if i + 1 < len(cmd):
            cmd[i + 1] = str(gb)
        return cmd
    return cmd + ["--reserve-vram", str(gb)]


def _get(url: str, timeout: float = 3.0):
    """(상태, 본문). 연결이 안 되면 (None, b""). 404 같은 HTTP 답도 「엔진이 떠 있음」으로 본다(상태 그대로 돌려줌)."""
    import urllib.error
    try:
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            return None, b""
        with urllib.request.urlopen(url, timeout=timeout) as r:   # noqa: S310 (설정의 로컬 엔진 주소 하나)
            return r.status, r.read(4 << 20)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception:  # noqa
        return None, b""


class Engines:
    def __init__(self, cfg: dict, log=None):
        self.cfg = cfg
        self.log = log or (lambda *a, **k: None)
        self.lock = threading.Lock()
        self.procs: dict = {}          # 이름 -> (Popen, 켠 시각)
        self.extra_path: list = []     # 켤 때 PATH 앞에 넣을 폴더(그림 엔진 설치가 두 번째 방법으로 쓸 때만)
        self.busy = lambda: False      # 12판: 엔진이 영상을 뽑는 중인가(server 가 채움) — 그동안은 대답이 늦어도 껐다 켜지 않는다
        self.held = False              # 지금 그 까닭으로 기다리는 중
        self.history: dict = {"ollama": [], "comfy": []}   # 최근 켜기 시도 [(시각, 성공, 해 본 것)]

    # ---------------- 공통 ----------------
    def _spawn(self, name: str, cmd: list):
        logf = os.path.join(str(self.cfg.get("data_dir") or "."), f"engine_{name}.out.log")
        try:
            os.makedirs(os.path.dirname(os.path.abspath(logf)), exist_ok=True)
            fh = open(logf, "ab")
        except OSError:
            fh = subprocess.DEVNULL
        kw = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        if name == "comfy" and self.extra_path:
            kw["env"] = dict(os.environ, PATH=os.pathsep.join([*self.extra_path, os.environ.get("PATH", "")]))
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                             cwd=os.path.dirname(cmd[0]) if os.path.isabs(cmd[0]) and os.path.isfile(cmd[0]) else None, **kw)
        self.procs[name] = (p, time.time())
        return p

    def _kill(self, name: str):
        pt = self.procs.pop(name, None)
        if not pt:
            return
        p = pt[0]
        try:
            if p.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=20)
                else:
                    import signal
                    try:
                        os.killpg(p.pid, signal.SIGTERM)
                    except OSError:
                        p.terminate()
                p.wait(15)
        except Exception:  # noqa
            pass

    def started_by_app(self, name: str) -> bool:
        pt = self.procs.get(name)
        return bool(pt and pt[0].poll() is None)

    # ---------------- 올라마 ----------------
    def ollama_up(self) -> bool:
        st, _b = _get(str(self.cfg.get("ollama_url") or "").rstrip("/") + "/api/version", 3)
        return st is not None

    def ollama_cmd(self) -> list:
        c = self.cfg.get("ollama_start_command")
        if isinstance(c, list) and c:
            return [str(x) for x in c]
        return ["ollama", "serve"]

    def ensure_ollama(self, attempts: int = 2, on_wait=None) -> dict:
        """돌려줌 {ok, started, tried[...]} — tried 는 사람이 읽는 해 본 것(명령 원문 없이)."""
        if self.ollama_up():
            return {"ok": True, "started": False, "tried": []}
        wait = float(self.cfg.get("ollama_start_wait_sec", 90))
        tried, t0 = [], time.time()
        while not self.lock.acquire(timeout=0.3):                  # 다른 답이 켜는 중 — 기다리는 동안에도 「중단」 을 듣는다
            if on_wait and on_wait(int(time.time() - t0)) is True:
                return {"ok": False, "started": False, "tried": tried}
        try:
            for k in range(attempts):
                if on_wait and on_wait(0) is True:
                    return {"ok": False, "started": False, "tried": tried}
                if self.ollama_up():
                    return {"ok": True, "started": k > 0, "tried": tried}
                t0 = time.time()
                try:
                    self._kill("ollama")
                    self._spawn("ollama", self.ollama_cmd())
                except OSError as e:
                    tried.append(f"차선우 모델 엔진 켜기 {k + 1}번째 — 켜는 명령을 띄우지 못함")
                    continue
                while time.time() - t0 < wait:
                    if on_wait and on_wait(int(time.time() - t0)) is True:     # 사용자이 「중단」
                        return {"ok": False, "started": False, "tried": tried}
                    if self.ollama_up():
                        self.log("engine_start", engine="ollama", ok=1, sec=round(time.time() - t0, 1))
                        return {"ok": True, "started": True, "tried": tried}
                    time.sleep(0.5)
                tried.append(f"차선우 모델 엔진 켜기 {k + 1}번째 — {int(wait)}초 기다려도 응답 없음")
                self.log("engine_start", engine="ollama", ok=0, sec=round(time.time() - t0, 1))
        finally:
            self.lock.release()
        return {"ok": False, "started": False, "tried": tried}

    # ---------------- ComfyUI ----------------
    def comfy_url(self) -> str:
        return str((self.cfg.get("tools") or {}).get("comfy_url") or "http://127.0.0.1:8188").rstrip("/")

    def outside(self) -> str:
        """그림 엔진 주소가 이 PC 가 아니면 카드에 보일 「이름:포트」, 이 PC 면 빈 글.
        도구(comfy_image.Comfy)가 실제로 붙는 이름과 같은 방법으로 읽어 글자 그대로 견준다 — 비슷한 주소(127.0.0.1.…, localhost@…)는 바깥."""
        u = urllib.parse.urlsplit(self.comfy_url())
        h = u.hostname or "127.0.0.1"
        if h in ("127.0.0.1", "localhost", "::1"):
            return ""
        try:
            port = u.port or (443 if u.scheme == "https" else 80)
        except ValueError:
            port = "?"
        return f"[{h}]:{port}" if ":" in h else f"{h}:{port}"

    def spot(self) -> str:
        """✅ 가 붙는 자리: 방식·이름·포트·경로까지. 하나라도 바뀌면 다시 여쭌다(주소에 든 이름·비밀번호는 뺌)."""
        u = urllib.parse.urlsplit(self.comfy_url())
        return f"{u.scheme}://{self.outside()}{u.path}"

    def comfy_idle(self) -> bool:
        """도는 그림·기다리는 그림이 없다고 엔진이 답했을 때만 True(다시 켜면 남의 그림이 끊긴다)."""
        st, raw = _get(self.comfy_url() + "/queue", 5)
        try:
            q = json.loads(raw) if st == 200 else {}
        except ValueError:
            return False
        return q.get("queue_running") == [] and q.get("queue_pending") == []

    def comfy_up(self) -> bool:
        return self.comfy_status() == "ready"

    def comfy_status(self):
        """빈 포트와 다른 프로그램의 응답을 구분한다."""
        st, raw = _get(self.comfy_url() + "/system_stats", 3)
        if st is None:
            return "offline"
        if st == 200:
            try:
                obj = json.loads(raw)
                if isinstance(obj, dict) and isinstance(obj.get("system"), dict) and isinstance(obj.get("devices"), list):
                    return "ready"
            except (TypeError, ValueError):
                pass
        return f"ComfyUI 상태 응답 오류 (HTTP {st}) · 주소와 포트를 확인하세요"

    def run_image(self, submit, stop, need_gguf=False):
        result = self.ensure_comfy(need_gguf=need_gguf, attempts=1, on_wait=lambda _: stop.is_set())
        if result["ok"] and not stop.is_set():
            return submit()
        reason = "요청 중단" if stop.is_set() else self.failure_reason(result)
        return dict(ok=False, images=[], sources=[], summary=reason, text=reason, err="engine", sc={})

    @staticmethod
    def failure_reason(result):
        detail = (result.get("tried") or ["연결되지 않았습니다"])[-1]
        return f"ComfyUI에 생성을 요청하지 않았습니다. {detail} · engine_comfy.out.log 확인"

    def comfy_has_node(self, node: str) -> bool:
        st, b = _get(self.comfy_url() + "/object_info/" + node, 10)
        if st != 200:
            return False
        try:
            return node in json.loads(b.decode("utf-8") or "{}")
        except Exception:  # noqa
            return False

    def comfy_cmd(self) -> list:
        t = self.cfg.get("tools") or {}
        port = urllib.parse.urlsplit(self.comfy_url()).port or 8188
        c = t.get("comfy_start_command")
        if isinstance(c, list) and c:
            cmd = [str(x).replace("{{COMFY_DIR}}", str(t.get("comfy_dir") or "")).replace("{{PORT}}", str(port)) for x in c]
            cmd = comfy_swap.with_no_launch(cmd)       # 10판: 따로 적은 켜기 명령에도 그래프 창 안 뜨게(예전엔 빠져 있었음)
        else:
            d = str(t.get("comfy_dir") or "")
            py = portable_python(d)
            if not py:
                return []
            # 휴대판 안 run_amd_gpu.bat · run_nvidia_gpu.bat 과 같은 인자(12/22 v0.49.0 실물 확인: 둘 다 python -s main.py
            #  --windows-standalone-build). 그 인자가 켤 때마다 브라우저를 띄우므로 --disable-auto-launch 를 더한다
            cmd = [py, "-s", os.path.join(d, "main.py"), "--windows-standalone-build", "--disable-auto-launch",
                   "--listen", "127.0.0.1", "--port", str(port)]
        return with_reserve(cmd, (self.cfg.get("tools") or {}).get("comfy_reserve_vram", 4))

    def gguf_installed(self) -> bool:
        d = os.path.join(str((self.cfg.get("tools") or {}).get("comfy_dir") or ""), "custom_nodes")
        if not os.path.isdir(d):
            return False
        return any(n.lower().replace("_", "-") in ("comfyui-gguf",) for n in os.listdir(d))

    def wait_text(self, sec) -> str:
        return "지금 영상을 뽑는 중이라 기다립니다" if self.held else f"그림 엔진 켜는 중 {sec}초"

    def _comfy_dead(self) -> bool:
        """앱이 켠 엔진이 스스로 꺼졌는가(살아 있거나 누가 켰는지 모르면 False)."""
        pt = self.procs.get("comfy")
        return bool(pt and pt[0].poll() is not None)

    def _wait_busy(self, on_wait) -> str:
        """영상을 뽑는 중이라 대답이 늦은 것이면 끄지 않고 기다린다. up = 다시 대답함 · stop = 사용자이 중단 · 빈 글 = 뽑는 것이 없거나 엔진이 꺼짐(영상 쪽은 5분 무응답이면 그만 기다린다)."""
        t0 = time.time()
        try:
            while self.busy() and not self._comfy_dead():
                self.held = True
                if on_wait and on_wait(int(time.time() - t0)) is True:
                    return "stop"
                if self.comfy_up():
                    return "up"
                time.sleep(0.5)
            return ""
        finally:
            self.held = False

    def ensure_comfy(self, need_gguf: bool = False, attempts: int = 2, on_wait=None) -> dict:
        """돌려줌 {ok, started, restarted, tried[...]}."""
        t = self.cfg.get("tools") or {}
        restarted = False
        status = self.comfy_status()
        if status == "ready":
            # 앱이 켠 8188 이 GGUF 노드 설치 전에 켜진 것 → 다시 켬(앱이 켜지 않은 것은 그대로 둠)
            if need_gguf and not self.busy() and self.started_by_app("comfy") and self.gguf_installed() and not self.comfy_has_node(GGUF_NODE):
                with self.lock:
                    self._kill("comfy")
                restarted = True
                self.log("engine_restart", engine="comfy", why="gguf_after_start")
            else:
                return {"ok": True, "started": False, "restarted": False, "tried": []}
        if status not in ("offline", "ready") or self.outside():
            why = status if status != "offline" else "외부 ComfyUI 주소가 응답하지 않습니다"
            return dict(ok=False, started=False, restarted=False, tried=[why])
        w = self._wait_busy(on_wait)
        if w:
            return {"ok": w == "up", "started": False, "restarted": restarted, "tried": []}
        if not t.get("comfy_start_command") and not os.path.isfile(os.path.join(t.get("comfy_dir") or "", "main.py")):
            return dict(ok=False, started=False, restarted=restarted, tried=["ComfyUI 폴더에 main.py가 없습니다"])
        cmd = self.comfy_cmd()
        if not cmd:
            return {"ok": False, "started": False, "restarted": restarted,
                    "tried": ["그림 엔진 켜기 — 그림 엔진 폴더 옆 파이썬을 찾지 못함(설정의 그림 엔진 폴더 확인)"]}
        wait = float(t.get("comfy_start_wait_sec", 240))
        tried = []
        with self.lock:
            for k in range(attempts):
                status = self.comfy_status()
                if status == "ready":
                    return dict(ok=True, started=False, restarted=restarted, tried=tried)
                if status != "offline" or (on_wait and on_wait(0)):
                    return dict(ok=False, started=False, restarted=restarted, tried=[status if status != "offline" else "요청 중단"])
                t0 = time.time()
                try:
                    if not self.started_by_app("comfy"):
                        self._spawn("comfy", cmd)
                except OSError as e:
                    tried.append(f"그림 엔진 켜기 {k + 1}번째 — 켜는 명령을 띄우지 못함")
                    continue
                while time.time() - t0 < wait:
                    if on_wait and on_wait(int(time.time() - t0)) is True:     # 사용자이 「중단」
                        return {"ok": False, "started": False, "restarted": restarted, "tried": tried}
                    if self.comfy_up():
                        self.log("engine_start", engine="comfy", ok=1, sec=round(time.time() - t0, 1))
                        return {"ok": True, "started": True, "restarted": restarted, "tried": tried}
                    if self.procs.get("comfy") and self.procs["comfy"][0].poll() is not None:
                        break     # 켜자마자 꺼짐 — 남은 시간 기다리지 않고 다음 시도
                    time.sleep(0.5)
                tried.append(f"그림 엔진 켜기 {k + 1}번째 — " + ("켜지자마자 꺼짐" if self.procs.get("comfy") and
                                                         self.procs["comfy"][0].poll() is not None else f"{int(wait)}초 기다려도 응답 없음"))
                self.log("engine_start", engine="comfy", ok=0, sec=round(time.time() - t0, 1))
                if self.started_by_app("comfy"):
                    break  # 느리게 시작하는 엔진을 강제로 끄지 않는다
        return {"ok": False, "started": False, "restarted": restarted, "tried": tried}

    def stop_all(self):
        for n in list(self.procs):
            self._kill(n)


if __name__ == "__main__":   # 메인 PC 확인용: python engines.py <comfy_dir>
    d, sc = find_comfy_dir(sys.argv[1] if len(sys.argv) > 1 else "")
    print(json.dumps({"picked": d, "scores": sc, "python": portable_python(d)}, ensure_ascii=False, indent=1))
