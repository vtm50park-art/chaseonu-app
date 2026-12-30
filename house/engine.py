# -*- coding: utf-8 -*-
"""엔진 — 올라마·ComfyUI 켜기와 갈아 끼우기. 이미 있는 부품(engines.py · model_ops.py)을 얇은 껍데기로 불러 쓴다."""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request

import conf


def ask(url, method="GET", body=None, timeout=10.0):
    """이 PC 엔진에 한 번 묻기 → JSON. 프록시를 거치지 않는다."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data, {"Content-Type": "application/json"}, method=method)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
        raw = r.read(64 << 20)
        return json.loads(raw.decode("utf-8")) if raw.strip() else {}


class _Hub:
    """model_ops 가 부르는 두 가지(그림 한 장 시험 · 모델 받기)만."""

    def __init__(self, eng):
        self.e = eng

    def run(self, spec, args, stop, timeout=None):
        r = self.e.box.servers["comfy_image"].call("comfy_image", args, stop=stop)
        sc = r.get("structuredContent") or {}
        return {"ok": not r.get("isError"), "sc": sc, "summary": str(sc.get("summary") or ""), "text": ""}

    def run_hand(self, fn, args, stop, progress):
        r = self.e.box.servers["comfy_hands"].call(fn, args, stop=stop, progress=progress)
        sc = r.get("structuredContent") or {}
        return {"ok": not r.get("isError"), "sc": sc, "summary": str(sc.get("summary") or ""), "text": ""}


class Engine:
    def __init__(self, cfg, db, log):
        self.cfg, self.db, self.log, self.box = cfg, db, log, None
        self.engines = conf.old("engines").Engines(cfg, log)
        self.engines.busy = lambda: self.filming > 0
        self.filming, self.vision_lock, self.vision_cache, self.caps = 0, threading.Lock(), (0.0, None), {}
        self.hub, self.memory, self.seen_up, self.seen_pair = _Hub(self), 0, (0.0, False), (0.0, [])

    # ---------------------------------------------------------------- 올라마
    def ollama(self, path, method="GET", body=None, timeout=10.0):
        return ask(self.cfg["ollama_url"].rstrip("/") + path, method, body, timeout)

    def brains(self) -> list:
        try:
            return [{"name": m.get("name"), "size": m.get("size") or 0} for m in self.ollama("/api/tags", timeout=5).get("models") or [] if m.get("name") and not str(m["name"]).startswith("house-trash/")]
        except Exception:  # noqa
            return []

    def up(self) -> bool:
        try:
            self.ollama("/api/version", timeout=3)
            return True
        except Exception:  # noqa
            return False

    def ok(self) -> bool:
        """화면용: 3초 안에 물은 답이 있으면 그것(화면이 엔진을 기다리지 않게)."""
        if time.time() - self.seen_up[0] > 3:
            self.seen_up = (time.time(), self.up())
        return self.seen_up[1]

    def pair(self) -> list:
        """단추 하나로 오가는 두뇌: [깊은 것, 빠른 것] 가운데 이 PC 에 있는 것. 3초 안에 물은 답이 있으면 그것."""
        want = self.cfg.get("brain_pair") or []
        if time.time() - self.seen_pair[0] > 3:
            have = {x["name"] for x in self.brains()} if self.ok() else None
            self.seen_pair = (time.time(), [x for x in want if x in have] if have is not None else self.seen_pair[1])
        return self.seen_pair[1]

    def both_fit(self, a, b) -> bool:
        """두 두뇌를 함께 올려 두어도 넉넉한가 — 그러면 바꿔도 내리지 않아 오가는 데 기다림이 없다."""
        z = {x["name"]: x["size"] for x in self.brains()}
        return bool(self.memory and z.get(a) and z.get(b) and (z[a] + z[b]) * 1.15 <= self.memory * 0.5)

    def can(self, model, what) -> bool | None:
        """그 두뇌가 할 줄 아는 것(tools · vision · thinking). 모르면 None."""
        if model not in self.caps:
            try:
                self.caps[model] = self.ollama("/api/show", "POST", {"model": model}, 10).get("capabilities")
            except Exception:  # noqa
                return None
        c = self.caps.get(model)
        return None if not isinstance(c, list) else what in c

    def start_ollama(self) -> bool:
        return self.up() or bool(self.engines.ensure_ollama(attempts=1).get("ok"))

    def try_brain(self, model) -> str:
        """갈아 끼우기 전에 한마디 시켜 본다. 못 쓰면 까닭, 되면 빈 글."""
        try:
            r = self.ollama("/api/chat", "POST", {"model": model, "stream": False, "messages": [{"role": "user", "content": "「네」 라고만 답해 주세요."}],
                                                  "options": {"num_ctx": int(self.cfg["num_ctx"]), "num_predict": 16}}, float(self.cfg["tools"].get("brain_test_timeout_sec", 900)))
            return "" if r.get("message") else "대답이 비어 있습니다"
        except urllib.error.HTTPError as e:
            low = e.read(2000).decode("utf-8", "replace").lower()
            return "메모리가 모자라 켜지지 않습니다" if "memory" in low else "엔진이 이 모델을 켜지 못합니다"
        except Exception as e:  # noqa
            return "엔진에서 답이 오지 않습니다(" + type(e).__name__ + ")"

    # ---------------------------------------------------------------- 그림 엔진
    def comfy(self, stop, say) -> str:
        """그림 엔진이 꺼져 있으면 켠다. 못 켜면 까닭."""
        if self.engines.comfy_up():
            return ""
        r = self.engines.ensure_comfy(on_wait=lambda s: say(f"그림 엔진 켜는 중 {s}초") or stop.is_set())
        return "" if r.get("ok") else "그림 엔진(ComfyUI)이 켜지지 않습니다. " + " · ".join(r.get("tried") or [])

    def comfy_free(self):
        """그림 엔진이 붙들고 있는 모델을 내려놓게 한다. 못 해도 만들기는 이어 간다."""
        try:
            ask(self.cfg["tools"]["comfy_url"].rstrip("/") + "/free", "POST", {"unload_models": True, "free_memory": True}, 10)
        except Exception:  # noqa
            pass

    def make_room(self, stop, say) -> None:
        """영상은 모델만 수십 GB 다. 만들기 전에 두뇌와 앞서 쓴 그림 모델을 메모리에서 내린다. 두뇌는 다음 말에 저절로 다시 올라온다."""
        say("메모리 비우는 중")
        self.comfy_free()
        names, end = None, time.time() + 25
        while time.time() < end and not stop.is_set():
            try:
                left = [str(m.get("name") or m.get("model") or "") for m in self.ollama("/api/ps", timeout=5).get("models") or [] if isinstance(m, dict)]
                if not left:
                    break
                if names is None:
                    names = left
                    for n in left:
                        self.ollama("/api/generate", "POST", {"model": n, "keep_alive": 0}, 30)
            except Exception:  # noqa — 올라마가 꺼져 있으면 비울 것도 없다
                break
            stop.wait(0.5)
        self.log("make_room", n=len(names or []))

    def comfy_has(self, folder, name) -> bool | None:
        """그림 엔진의 목록에 그 파일이 보이나(엔진은 물을 때 폴더를 다시 읽는다 — 껐다 켤 필요가 없다)."""
        node = {"checkpoints": "CheckpointLoaderSimple", "diffusion_models": "UNETLoader", "loras": "LoraLoader", "vae": "VAELoader", "text_encoders": "CLIPLoader", "upscale_models": "UpscaleModelLoader",
                "controlnet": "ControlNetLoader"}.get(folder)
        if folder == "diffusion_models" and name.lower().endswith(".gguf"):
            node = "UnetLoaderGGUF"
        if not node:
            return None
        try:
            return os.path.basename(name).lower() in json.dumps(ask(self.engines.comfy_url() + "/object_info/" + node, timeout=15), ensure_ascii=False).lower()
        except Exception:  # noqa
            return None

    # ---------------------------------------------------------------- 두뇌·엔진 깔기(model_ops)
    def install(self, args, stop, say) -> dict:
        ops = conf.old("model_ops")
        why, _r, info = ops.prepare(self, "comfy_install", args)
        if why:
            return {"ok": False, "text": str(why), "sc": {}}
        r = ops.run(self, "comfy_install", info["args"], stop, lambda p: say(progress_text(p)))
        return {"ok": r["ok"], "text": r["text"], "sc": r.get("sc") or {}}

    def close(self):
        """이 집이 켠 엔진만 끈다."""
        self.engines.stop_all()


def progress_text(p) -> str:
    m, n, t = str(p.get("message") or ""), p.get("progress"), p.get("total")
    if isinstance(n, (int, float)) and isinstance(t, (int, float)) and t > 0:
        m = (m + f" {min(100, n * 100 / t):.0f}%").strip()
    if isinstance(p.get("eta"), (int, float)) and p["eta"] > 0:
        e = int(p["eta"])
        m += f" · 약 {e // 3600}시간 {e % 3600 // 60}분 남음" if e >= 3600 else f" · 약 {e // 60 or 1}분 남음"
    return m[:160]


def soon(fn, *a):
    threading.Thread(target=fn, args=a, daemon=True).start()


def stamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S")
