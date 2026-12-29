# -*- coding: utf-8 -*-
"""두뇌와 보는 눈에게 묻는 길(올라마). 이 방의 일은 대화보다 뒤다: 말씀이 오면 하던 생성을 바로 끊고 비켰다가, 대화가 끝나면 이어 한다.

한 번에 하나만 묻는다. 주인이 시킨 일(보기 · 읽기 · 쓰기)이 혼자 하는 정리(이름표)보다 먼저다.
"""
from __future__ import annotations

import base64
import http.client
import json
import threading
import time
import urllib.parse
import urllib.request

from brain import Split, runaway

from .common import Halt, Say


class Mind:
    """say(messages, …) · see(그림들, 물음) · vec(글들). 시험에서는 이 셋을 가진 아무 것이나 넣으면 된다."""

    def __init__(self, url, brain, eye, sees, ctx, options=None, busy=None, rest=None, start=None, log=None, keep=-1):
        """brain() · eye() = 지금 끼운 모델 이름, sees(model) = 그림을 볼 줄 아나, busy() = 대화 중인가, rest() = 다 쓰고 대화 앞부분을 다시 데우기, start() = 올라마 켜기"""
        self.url, self.brain, self.eye, self.sees, self.ctx, self.options = url.rstrip("/"), brain, eye, sees, int(ctx), options or {}
        self.busy, self.rest, self.start, self.log, self.keep = busy or (lambda: False), rest or (lambda: None), start or (lambda: None), log or (lambda *a, **k: None), keep
        self.cv, self.now, self.line, self.used, self.off, self.vecs = threading.Condition(), False, 0, 0.0, False, ("", 0.0)

    # ---------------------------------------------------------------- 차례
    def _take(self, stop, back):
        """차례를 얻을 때까지 기다린다. back = 혼자 하는 정리."""
        with self.cv:
            if not back:
                self.line += 1
            try:
                while self.now or self.busy() or back and self.line:
                    if stop.is_set() or self.off:
                        raise Halt()
                    self.cv.wait(0.1)
                if stop.is_set() or self.off:
                    raise Halt()
                self.now = True
            finally:
                if not back:
                    self.line -= 1

    def _give(self):
        with self.cv:
            self.now, self.used = False, time.time()
            self.cv.notify_all()

    def rested(self):
        """다 쓴 뒤 대화의 앞부분을 다시 읽혀 둔다(첫 글자가 늦지 않게). 쓴 적이 없으면 아무것도 하지 않는다."""
        with self.cv:
            if not self.used or self.now or self.line:
                return
            self.used = 0.0
        self.rest()

    # ---------------------------------------------------------------- 묻기
    def say(self, messages, stop, on=None, n=1200, whole=True, back=False, model="", hot=None) -> dict:
        """{text, why}. why: stop 다 씀 · length 길이 · yield 말씀이 와서 비킴 · halt 멈춤 · down 끊김 · loop 같은 말 되풀이.
        whole=True 면 비켰다가 처음부터 다시 물어 온전한 답만 준다. False 면 쓴 데까지 돌려준다."""
        broke = 0
        while True:
            self._take(stop, back)
            try:
                r = self._ask(model or self.brain(), messages, stop, on, n, hot, back)
            finally:
                self._give()
            if not whole:
                return r
            if r["why"] == "halt":
                raise Halt()
            if r["why"] == "yield":
                continue
            if r["why"] == "down":
                broke += 1
                if broke > 2:
                    raise Say("두뇌 엔진(올라마)과의 연결이 끊겼습니다. 올라마를 켜신 뒤 다시 누르면 하던 데서 이어집니다")
                self.start()
                stop.wait(1)
                continue
            return r

    def see(self, pictures, ask, stop, n=1200, back=False) -> str:
        """그림(bytes)들을 보는 눈에게. 눈이 없으면 빈 글."""
        m = self.eyes()
        if not m:
            return ""
        return self.say([{"role": "user", "content": ask, "images": [base64.b64encode(p).decode() for p in pictures]}], stop, None, n, True, back, m)["text"]

    def eyes(self) -> str:
        """그림을 보는 모델: 보는 눈 자리 → 두뇌가 볼 줄 알면 두뇌."""
        b = self.brain()
        return self.eye() or (b if self.sees(b) else "")

    def _ask(self, model, messages, stop, on, n, hot, back) -> dict:
        u = urllib.parse.urlsplit(self.url)
        opt = dict(self.options, num_ctx=self.ctx, num_predict=int(n), **({} if hot is None else {"temperature": hot}))
        body = {"model": model, "messages": messages, "stream": True, "think": False, "keep_alive": self.keep, "options": opt}
        for _ in range(2):
            C = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
            c = C(u.hostname, u.port or (443 if u.scheme == "https" else 80), timeout=3600)
            text, why, sp, seen, end, cut = "", "down", Split(), 0, threading.Event(), [""]
            try:
                c.request("POST", u.path.rstrip("/") + "/api/chat", json.dumps(body, ensure_ascii=False).encode("utf-8"), {"Content-Type": "application/json"})

                def watch(sock=c.sock):
                    while not end.wait(0.03):
                        cut[0] = "halt" if stop.is_set() or self.off else "yield" if self.busy() or back and self.line else ""
                        if cut[0]:
                            try:
                                sock.shutdown(2)
                            except OSError:
                                pass
                            return
                threading.Thread(target=watch, daemon=True).start()
                r = c.getresponse()
                if r.status != 200:
                    low = r.read(4000).decode("utf-8", "replace").lower()
                    if "think" in low and "think" in body:      # 생각 칸을 모르는 모델
                        body.pop("think")
                        continue
                    raise Say(why_not(r.status, low, model))
                while not cut[0]:
                    line = r.readline()
                    if not line:
                        break
                    if not line.strip():
                        continue
                    o = json.loads(line)
                    if o.get("error"):
                        raise Say(why_not(500, str(o["error"]).lower(), model))
                    for kind, t in sp.feed((o.get("message") or {}).get("content") or "", bool(o.get("done"))):
                        if kind == "text":
                            text += t
                            seen += len(t)
                            if on:
                                on(t)
                    if seen > 40:
                        seen = 0
                        if runaway(text):
                            return {"text": text, "why": "loop"}
                    if o.get("done"):
                        why = "length" if o.get("done_reason") == "length" else "stop"
                        break
            except (OSError, ValueError, http.client.HTTPException):
                pass
            finally:
                end.set()
                c.close()
            return {"text": text, "why": why if why != "down" else cut[0] or "down"}
        raise Say(f"「{model}」 두뇌가 답하는 데서 멈췄습니다. 창고에서 다른 두뇌를 끼우면 이어집니다")

    # ---------------------------------------------------------------- 뜻(임베딩). 모델이 있으면만
    def vec_model(self) -> str:
        if time.time() - self.vecs[1] > 120:
            try:
                got = [m.get("name") or "" for m in self._get("/api/tags", None, 3).get("models") or []]
            except Exception:  # noqa
                got = []
            self.vecs = (next((m for k in ("qwen3-embedding", "bge-m3", "embeddinggemma", "embed", "bge") for m in got if k in m.lower()), ""), time.time())
        return self.vecs[0]

    def vec(self, texts, timeout=60) -> list | None:
        m = self.vec_model()
        if not m or self.busy():
            return None
        try:
            return self._get("/api/embed", {"model": m, "input": [str(t)[:4000] for t in texts], "truncate": True}, timeout).get("embeddings")
        except Exception:  # noqa — 없어도 글자로 찾는다
            return None

    def _get(self, path, body, timeout):
        r = urllib.request.Request(self.url + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=timeout) as f:
            return json.loads(f.read())


def why_not(status, low, model) -> str:
    if "memory" in low:
        return "메모리가 모자라 두뇌를 켜는 데서 멈췄습니다. 그림이나 영상이 끝난 뒤 다시 누르면 이어집니다"
    if status == 404 or "not found" in low:
        return f"「{model}」 두뇌가 아직 이 PC 에 없습니다. 창고에서 받으면 이어집니다"
    return "두뇌 엔진이 답하는 데서 멈췄습니다. 다시 누르면 하던 데서 이어집니다"
