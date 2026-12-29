# -*- coding: utf-8 -*-
"""프리셋 책장 — 처음부터 있는 것(presets/*.json, 읽기 전용)과 주인 것(자료 폴더, 고칠 때마다 새 판).

프리셋 하나 = 단계(다듬기·얼굴·손·확대·색과 질감)와 단계마다의 값 + 계열마다의 샘플링 값 + 촬영 설정 + 말 + 권하는 LoRA 갈래.
「이 설정 그대로 저장」 한 것에는 exact 가 더 붙는다: 모델과 지문 · LoRA · 단계마다의 그래프 · 글 · Seed · 노드와 엔진 판 · 미리보기.
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import threading
import time

from . import guard

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "presets")
KEYS = ("name", "say", "kind", "for", "quality", "text", "tags", "avoid", "shot", "tune", "stages", "lora_kinds", "pose", "loras", "prompt", "negative", "model", "seed", "still", "look", "motion", "camera", "seconds", "cuts", "join", "graph", "trusted", "exact")


def merge(a, b):
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def words_of(p) -> list:
    """프리셋 안의 글 전부(지키는 줄이 본다). 뺄 말은 따로."""
    return [json.dumps({k: v for k, v in p.items() if k not in ("avoid", "negative", "exact", "graph", "tune", "stages")}, ensure_ascii=False)]


class Presets:
    def __init__(self, root):
        self.root, self.lock = os.path.join(root, "presets"), threading.RLock()
        os.makedirs(self.root, exist_ok=True)
        self.first = {}
        for n in sorted(os.listdir(HERE)):
            if n.endswith(".json"):
                with open(os.path.join(HERE, n), encoding="utf-8") as f:
                    p = json.load(f)
                self.first[p["id"]] = p

    # ---------------------------------------------------------------- 읽기
    def _dir(self, i):
        if not re.fullmatch(r"my-[0-9a-f]{10}", str(i or "")):
            raise ValueError("그 프리셋이 없습니다")
        return os.path.join(self.root, i)

    def _vers(self, d) -> list:
        return sorted(int(n[:-5]) for n in os.listdir(d) if re.fullmatch(r"\d+\.json", n)) if os.path.isdir(d) else []

    def get(self, i, version=None) -> dict:
        if i in self.first:
            return dict(copy.deepcopy(self.first[i]), builtin=True, version=1)
        d = self._dir(i)
        vs = self._vers(d)
        v = int(version or (vs[-1] if vs else 0))
        if v not in vs:
            raise ValueError("그 프리셋이 없습니다" if not vs else "그 판이 없습니다")
        with open(os.path.join(d, f"{v}.json"), encoding="utf-8") as f:
            return dict(json.load(f), id=i, builtin=False, version=v)

    def ids(self) -> list:
        mine = [n for n in os.listdir(self.root) if re.fullmatch(r"my-[0-9a-f]{10}", n) and self._vers(os.path.join(self.root, n))]
        return [*self.first, *sorted(mine, key=lambda n: os.path.getmtime(os.path.join(self.root, n)), reverse=True)]

    def versions(self, i) -> list:
        if i in self.first:
            return []
        d = self._dir(i)
        return [{"version": v, "at": int(os.path.getmtime(os.path.join(d, f"{v}.json")))} for v in reversed(self._vers(d))]

    def find(self, name) -> str:
        """이름이나 번호로 하나."""
        w = re.sub(r"[\s_\-·&]+", "", str(name or "")).lower()
        rows = [(i, self.get(i)) for i in self.ids()]
        n = lambda s: re.sub(r"[\s_\-·&]+", "", str(s or "")).lower()      # noqa: E731
        hit = [i for i, p in rows if w in (n(i), n(p["name"]))] or [i for i, p in rows if w and (w in n(p["name"]) or w in n(p.get("say")) or n(i).startswith(w))]
        if not hit:
            raise ValueError("그 이름의 프리셋이 없습니다")
        return hit[0]

    # ---------------------------------------------------------------- 쓰기
    def _write(self, i, body) -> dict:
        guard.texts(*words_of(body))
        guard.texts(body.get("avoid"), body.get("negative"))
        with self.lock:
            d = self._dir(i)
            os.makedirs(d, exist_ok=True)
            v = (self._vers(d) or [0])[-1] + 1
            tmp = os.path.join(d, "new.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict({k: body[k] for k in KEYS if k in body}, v=1, base=body.get("base") or ""), f, ensure_ascii=False, indent=1)
            os.replace(tmp, os.path.join(d, f"{v}.json"))
            os.utime(d)
        return self.get(i)

    def new(self, body, name="") -> dict:
        b = {k: v for k, v in body.items() if k in KEYS}
        b["name"] = str(name or b.get("name") or "내 프리셋").strip()[:60] or "내 프리셋"
        b.setdefault("for", "image")
        b.setdefault("stages", {})
        b["base"] = body.get("base") or (body.get("id") if body.get("id") in self.first else "")
        return self._write("my-" + secrets.token_hex(5), b)

    def copy(self, i, name="") -> dict:
        p = self.get(i)
        return self.new(p, name or p["name"] + " 복사")

    def patch(self, i, new) -> dict:
        """고치기 = 새 판. 처음부터 있던 것을 고치면 주인 것으로 하나 떠서 고친다."""
        p = self.get(i)
        new = {k: v for k, v in (new or {}).items() if k in KEYS and k not in ("exact", "trusted")}
        if "name" in new:
            new["name"] = str(new["name"]).strip()[:60] or p["name"]
        b = merge(p, new)
        if new.keys() - {"name", "say"}:
            b.pop("exact", None) if "graph" in new else None
        if p["builtin"]:
            return self.new(b, new.get("name") or p["name"] + " (내 것)")
        return self._write(i, dict(b, base=p.get("base") or ""))

    def touch(self, i, fn):
        """판을 늘리지 않고 마지막 판의 곁가지(지문이 뒤늦게 나온 것 등)만 채운다."""
        with self.lock:
            p = self.get(i)
            fn(p)
            path = os.path.join(self._dir(i), f"{p['version']}.json")
            at = os.stat(path)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({k: v for k, v in p.items() if k not in ("id", "builtin", "version")}, f, ensure_ascii=False, indent=1)
            os.replace(path + ".tmp", path)
            os.utime(path, (at.st_atime, at.st_mtime))

    def restore(self, i, version) -> dict:
        p = self.get(i, version)
        return self._write(i, p)

    def drop(self, i) -> bool:
        """휴지통 자리로(지우지 않는다)."""
        if i in self.first:
            raise ValueError("처음부터 있던 프리셋은 그대로 둡니다. 복사한 것은 지울 수 있습니다")
        d = self._dir(i)
        if not os.path.isdir(d):
            return False
        t = os.path.join(self.root, "trash")
        os.makedirs(t, exist_ok=True)
        os.replace(d, os.path.join(t, f"{i}-{time.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2)}"))
        return True

    # ---------------------------------------------------------------- 내보내기 · 가져오기
    def export(self, i) -> dict:
        p = self.get(i)
        return {"studio_preset": 1, "name": p["name"], "made": time.strftime("%Y-%m-%d"), "preset": {k: v for k, v in p.items() if k in KEYS and k != "trusted"}}

    def take(self, o) -> dict:
        """내보낸 꾸러미 → 주인 것. 안에 든 그래프는 살핀 결과(check)와 함께 두고, 돌리는 것은 주인이 누를 때."""
        p = o.get("preset") if isinstance(o, dict) and isinstance(o.get("preset"), dict) else None
        if not p:
            raise ValueError("프리셋 꾸러미가 아닙니다")
        p = {k: v for k, v in p.items() if k in KEYS and k != "trusted"}
        for k in ("shot", "tune", "stages", "pose", "text"):
            if k in p and not isinstance(p[k], dict):
                raise ValueError("프리셋 꾸러미의 칸이 맞지 않습니다")
        return self.new(p, str(o.get("name") or p.get("name") or "가져온 프리셋"))
