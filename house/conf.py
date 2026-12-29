# -*- coding: utf-8 -*-
"""설정 읽기 · 기록(사건 이름과 숫자만) · 열쇠 가리기. 다른 모듈이 모두 이것만 믿는다."""
from __future__ import annotations

import copy
import importlib
import json
import os
import re
import sys
import threading
import time

HOUSE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HOUSE)
MCP = os.path.join(ROOT, "mcp")


def old(name: str):
    """이미 잘 만들어 둔 부품(mcp/ 와 저장소 맨 위의 작은 모듈)을 고치지 않고 불러 쓴다. server.py 는 부르지 않는다."""
    for p in (ROOT, MCP):
        if p not in sys.path:
            sys.path.append(p)
    return importlib.import_module(name)


def merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _lift(o, base):
    """「./」 로 시작하는 자리는 설정 파일이 있는 폴더 기준으로 푼다."""
    if isinstance(o, dict):
        return {k: _lift(v, base) for k, v in o.items()}
    if isinstance(o, list):
        return [_lift(v, base) for v in o]
    return os.path.normpath(os.path.join(base, o)) if isinstance(o, str) and o.startswith("./") else o


def load(path: str) -> dict:
    with open(os.path.join(HOUSE, "config.example.json"), encoding="utf-8") as f:
        first = json.load(f)
    mine = {}
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as f:
            mine = json.load(f)
    cfg = _lift(merge(first, mine), os.path.dirname(os.path.abspath(path or "config.json")))
    cfg["_config_path"] = os.path.abspath(path or os.path.join(HOUSE, "config.json"))
    t, d = cfg["tools"], cfg["data_dir"]
    cfg["attach_dir"] = cfg.get("attach_dir") or os.path.join(d, "attachments")
    cfg["my_tools_dir"] = cfg.get("my_tools_dir") or os.path.join(d, "my_tools")
    cfg["keys_file"] = os.path.join(d, "connectors", "model_keys.json")
    for p in (d, cfg["attach_dir"], cfg["my_tools_dir"], t["files_dir"], t["images_dir"], t["videos_dir"], t["pc_work_dir"],
              t["comfy_workflows_dir"], cfg["media_edit"]["out_dir"], cfg["connectors"]["elevenlabs"]["audio_dir"]):
        os.makedirs(p, exist_ok=True)
    return cfg


WHO = {"name": "차선우", "call_me": "본부장님"}      # 처음 이름과 부름말
call = dict(WHO)      # 지금 것(첫 만남이나 말로 바꾸면 여기가 바뀐다)
_TAIL = {"이": "가", "은": "는", "을": "를", "과": "와", "이라고": "라고", "으로": "로"}


def me(text: str) -> str:
    """이 집이 지은 말의 이름과 부름말을 지금 것으로."""
    if call == WHO:
        return text
    last = ord(call["call_me"][-1]) - 0xAC00
    bare = 0 <= last < 11172 and last % 28 == 0      # 받침이 없으면 토씨가 바뀐다
    text = re.sub(r"본부장님(이라고|으로|이|은|을|과)?(?![가-힣]*습니다)", lambda m: call["call_me"] + ((_TAIL[m.group(1)] if bare else m.group(1)) if m.group(1) else ""), text)
    return text.replace("차선우", call["name"])


_LABELED = re.compile(r"(?i)((?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password|passwd|bearer|authorization|비밀번호|토큰)[\"']?\s*[:=]\s*[\"']?(?:bearer\s+)?)([^\s\"',;}{]{6,})")
_BEARER = re.compile(r"(?i)\b(bearer\s+)([A-Za-z0-9._\-]{12,})")


class Mask:
    """도구 결과·오류 글·기록에서 열쇠를 가린다. 저장해 둔 열쇠 원문은 어떤 꼴로 나와도 가린다."""

    def __init__(self, folder: str):
        self.folder, self.at, self.known = folder, 0.0, []
        self.rx = old("key_scan").KEY_RX
        self.scan = old("key_scan").stored_secrets

    def refresh(self):
        self.at = 0.0

    def __call__(self, t):
        if isinstance(t, dict):
            return {k: self(v) for k, v in t.items()}
        if isinstance(t, list):
            return [self(v) for v in t]
        if not isinstance(t, str) or not t:
            return t
        if time.time() - self.at > 5:
            self.at = time.time()
            try:
                self.known = sorted((s for s in self.scan(self.folder) if isinstance(s, str) and len(s) >= 6), key=len, reverse=True)
            except Exception:  # noqa — 열쇠 폴더가 아직 없음
                self.known = []
        for s in self.known:
            if s in t:
                t = t.replace(s, "••••")
        t = self.rx.sub("••••", t)
        t = _BEARER.sub(r"\1••••", t)
        return _LABELED.sub(r"\1••••", t)


class Log:
    """기록 한 줄 = 때 + 사건 + 짧은 값. 대화 글·명령·주소는 넣지 않는다(부르는 쪽이 숫자와 이름만 준다)."""

    def __init__(self, path: str, mask=None):
        self.path, self.mask, self.lock = path, mask or (lambda t: t), threading.Lock()

    def __call__(self, event, **kv):
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(event) + "".join(f" {k}={str(v)[:80]}" for k, v in kv.items())
        with self.lock:
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                if os.path.exists(self.path) and os.path.getsize(self.path) > 5_000_000:
                    os.replace(self.path, self.path + ".1")
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(self.mask(re.sub(r"\s+", " ", line)) + "\n")
            except OSError:
                pass
