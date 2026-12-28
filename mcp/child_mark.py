#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""— 어떤 길로 받았든(명령·크롬·손으로 복사) 아동 표시가 든 모델 파일은 그림 엔진에 쓰지 않는다.

파일은 지우지도 옮기지도 않는다. 보는 것은 정해진 아동 낱말(model_find.CHILD_RX) 하나뿐 —
파일 이름과, safetensors 머리에 적힌 이름·태그. 명령으로 들어온 새 파일은 지문을 Civitai 에 물어 사이트의 미성년 표시·태그도 보고 장부(ComfyUI 폴더의 .chaseonu_no_use.json)에 적는다. 장부는 앱만 쓰고 도구들은 읽기만 한다. 교복·학생·댄스 같은 말로는 거르지 않는다(결정 32 덧붙임).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lora_info  # noqa: E402
import model_find  # noqa: E402

EXTS = model_find.EXTS
SAY = "미성년으로 표시된 모델이라 쓰지 않습니다."
TELLS = re.compile(r"(?i)^(?!.*(negative|sample|prompt)).*(tag|title|trigger|trained|dataset|keyword|(^|[._])name$|output_name)")      # 이름·태그 칸만. 시험 문구·빼라는 말 칸은 보지 않는다
EMB = re.compile(r"(?i)embedding:([^\s,()<>:]+)")
_seen: dict = {}


def marked(name: str, path: str = "") -> bool:
    """이름이나 파일 머리의 이름·태그에 아동 낱말이 있나, 또는 사이트의 미성년 표시가 장부에 있나. 머리를 못 읽으면 이름만 본다."""
    if model_find.CHILD_RX.search(str(name or "")):
        return True
    if not path:
        return False
    try:
        s = os.stat(path)
        bad = load(book_of(path))["bad"]
        if bad:
            shas = bad.get(_print(path, s))
            if shas and _once("sha", path, s, lambda: sha256(path)) in shas:      # 앞뒤가 같아도 가운데가 다르면 다른 파일이다
                return True
        return path.lower().endswith((".safetensors", ".sft")) and _once("head", path, s, lambda: told((lora_info.read_header(path) or {}).get("__metadata__")))
    except OSError:
        return False


def _once(what, path, s, get):
    key = (what, path, s.st_mtime_ns, s.st_size)
    if key not in _seen:
        _seen[key] = get()
    return _seen[key]


def _print(path, s=None) -> str:
    """옮기거나 이름을 바꿔도 같은 빠른 지문: 크기 + 앞뒤 1MB. 이것이 같을 때만 진짜 지문을 낸다."""
    s = s or os.stat(path)

    def get():
        h = hashlib.sha256(str(s.st_size).encode())
        with open(path, "rb") as f:
            h.update(f.read(1 << 20))
            f.seek(max(0, s.st_size - (1 << 20)))
            h.update(f.read(1 << 20))
        return h.hexdigest()
    return _once("quick", path, s, get)


def book_of(path) -> str:
    """그 파일(폴더)이 든 models 폴더의 장부 — models 바로 위(엔진이 모델 폴더로 읽지 않게)."""
    d = os.path.abspath(path)
    for _ in range(9):
        if os.path.basename(d).lower() == "models":
            return os.path.join(os.path.dirname(d), ".chaseonu_no_use.json")
        d = os.path.dirname(d)
    return ""


def load(book) -> dict:
    """{bad: {빠른 지문: [sha256]}, seen: {경로: [크기, 고친 때, 본 결과, 때]}, new: 장부가 아직 없음, broken: 못 읽음}"""
    try:
        s = os.stat(book)
        o = _once("book", book, s, lambda: json.loads(open(book, encoding="utf-8").read()))
        if isinstance(o, dict) and isinstance(o.get("bad"), dict) and isinstance(o.get("seen"), dict):
            return dict(o)
    except FileNotFoundError:
        return {"bad": {}, "seen": {}, "new": True}
    except (OSError, ValueError):
        pass
    return {"bad": {}, "seen": {}, "broken": bool(book)}


def save(book, o):
    with open(book + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"bad": o["bad"], "seen": o["seen"]}, f, ensure_ascii=False)
    os.replace(book + ".tmp", book)


def sha256(path, stop=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 << 20)
            if not b or stop is not None and stop.is_set():
                return h.hexdigest() if not b else ""
            h.update(b)


def listing(models_dir) -> dict:
    """models 폴더의 모델 파일 → [크기, 고친 때]. 다른 드라이브로 이은 폴더(링크·정션)도 따라가되 맴돌지 않는다."""
    out, been = {}, set()
    for root, dirs, files in os.walk(models_dir, followlinks=True) if models_dir and os.path.isdir(models_dir) else []:
        real = os.path.realpath(root)
        if real in been:
            dirs[:] = []
            continue
        been.add(real)
        for f in files:
            if f.lower().endswith(EXTS):
                try:
                    s = os.stat(os.path.join(root, f))
                    out[os.path.join(root, f)] = [s.st_size, s.st_mtime_ns]
                except OSError:
                    continue
    return out


def told(meta) -> bool:
    """파일 머리의 이름·태그에 아동 낱말이 있나."""
    return isinstance(meta, dict) and any(model_find.CHILD_RX.search(str(v)) for k, v in meta.items() if TELLS.search(str(k)))


def _texts(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, (list, dict)):
        for x in o.values() if isinstance(o, dict) else o:
            yield from _texts(x)


def in_flow(flow, find, ask=None) -> str:
    """엔진에 넣으려는 그림 틀이 쓰는 모델 중 표시된 것의 이름(없으면 빈 글). find(이름) → 이 PC 의 파일 경로들 · ask(이름) → 파일을 못 찾을 때 엔진이 말해 주는 머리."""
    for node in flow.values() if isinstance(flow, dict) else []:
        for t in _texts(node.get("inputs") if isinstance(node, dict) else None):
            for x in ([t] if t.lower().endswith(EXTS) else []) + EMB.findall(t):
                paths = find(x)
                if marked(x) or any(marked(x, p) for p in paths) or not paths and ask and told(ask(x)):
                    return re.split(r"[\\/]", x)[-1]
    return ""
