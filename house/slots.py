# -*- coding: utf-8 -*-
"""자리 — 지금 무엇을 끼워 두었나(두뇌 · 보는 눈 · 그림 · LoRA · 영상 · 확대 · 목소리)와 한 벌. 끼우면 다음 답·그림부터 바로 그 모델이다."""
from __future__ import annotations

import json

import store

NAMES = {"brain": "두뇌", "eye": "보는 눈", "image_real": "그림(실사)", "image_art": "그림(그림체)", "image_person": "그림(인물)", "loras": "LoRA", "video": "영상", "upscale": "확대", "voice": "목소리"}
FITS = {"brain": ("brain", "eye"), "image": ("image_real", "image_art", "image_person"), "lora": ("loras",), "video": ("video",), "upscale": ("upscale",)}
KIND_KO = {"brain": "두뇌", "image": "그림 모델", "video": "영상 모델", "lora": "LoRA", "vae": "VAE", "text_encoder": "글 인코더", "upscale": "확대", "controlnet": "ControlNet", "embedding": "임베딩", "workflow": "워크플로"}


class Slots:
    def __init__(self, cfg, db, engine, emit):
        self.cfg, self.db, self.engine, self.emit = cfg, db, engine, emit
        self.on_change = lambda s, old: None
        if self.now().get("brain"):
            cfg["model"] = self.now()["brain"]

    def now(self) -> dict:
        v = self.db.getj("slots", {}) or {}
        out = {k: v.get(k) or ([] if k == "loras" else "") for k in NAMES}
        out["brain"] = out["brain"] or self.cfg["model"]
        return out

    def put(self, new: dict, keep_old=True) -> dict:
        old = self.now()
        cur = dict(old, **{k: v for k, v in new.items() if k in NAMES})
        if cur == old:
            return cur
        if keep_old:
            back = (self.db.getj("slots_back", []) or [])[-29:]
            self.db.setj("slots_back", back + [old])
        self.db.setj("slots", cur)
        if cur["brain"] != old["brain"]:
            self.cfg["model"] = cur["brain"]
            import engine as en
            en.soon(self._unload, old["brain"])
        self.on_change(cur, old)
        self.emit("slots", {"slots": cur})
        return cur

    def _unload(self, model):
        try:
            if self.engine.both_fit(model, self.now()["brain"]):
                return
            self.engine.ollama("/api/generate", "POST", {"model": model, "keep_alive": 0}, 60)
        except Exception:  # noqa
            pass

    def undo(self) -> dict | None:
        back = self.db.getj("slots_back", []) or []
        if not back:
            return None
        self.db.setj("slots_back", back[:-1])
        return self.put(back[-1], keep_old=False)

    def use(self, item: dict, slot="", strength=None, off=False) -> tuple:
        """가진 모델 하나를 자리에. (됐나, 한 줄)."""
        fits = FITS.get(item["kind"], ())
        slot = {"lora": "loras", "image": ""}.get(slot, slot) or (fits[0] if fits else "")
        if off:
            cur = self.now()
            hit = {k: "" for k in NAMES if k != "loras" and cur[k] == item["key"] and k != "brain"}
            if any(x["key"] == item["key"] for x in cur["loras"]):
                hit["loras"] = [x for x in cur["loras"] if x["key"] != item["key"]]
            if not hit:
                return False, "끼워 둔 자리가 없습니다"
            self.put(hit)
            return True, f"「{item['name']}」 을 뺐습니다"
        if not fits:
            return False, f"{KIND_KO.get(item['kind'], '이 파일')}은(는) 따로 끼우지 않습니다. 맞는 모델을 쓰면 저절로 같이 쓰입니다"
        if slot not in fits:
            return False, f"{KIND_KO[item['kind']]}은(는) 「{NAMES.get(slot, slot)}」 자리에 맞지 않습니다"
        if slot == "loras":
            cur = [x for x in self.now()["loras"] if x["key"] != item["key"]]
            w = max(-2.0, min(2.0, float(strength if strength is not None else 0.8)))
            self.put({"loras": cur + [{"key": item["key"], "name": item["name"], "strength": w, "trigger": item.get("trigger") or ""}]})
            return True, f"LoRA 「{item['name']}」 세기 {w:g} 로 걸었습니다"
        self.put({slot: item["key"]})
        return True, f"「{NAMES[slot]}」 자리에 「{item['name']}」 을 끼웠습니다. 다음부터 바로 씁니다"

    def drop(self, key):
        """창고에서 빠진 모델을 자리에서도 뺀다."""
        cur = self.now()
        new = {k: "" for k in NAMES if k not in ("loras", "brain") and cur[k] == key}
        if any(x["key"] == key for x in cur["loras"]):
            new["loras"] = [x for x in cur["loras"] if x["key"] != key]
        if new:
            self.put(new)

    # ---------------------------------------------------------------- 한 벌
    def sets(self) -> list:
        now = self.now()
        rows = [(r["id"], r["name"], json.loads(r["value"])) for r in self.db.q("SELECT * FROM saved WHERE kind='set' ORDER BY id")]
        return [{"id": i, "name": n, "slots": v, "on": v == now} for i, n, v in rows]

    def save(self, name, slots=None) -> int:
        return self.db.x("INSERT INTO saved(kind,name,value,created_at) VALUES('set',?,?,?)", (str(name or "한 벌")[:60], json.dumps(dict(self.now(), **(slots or {})), ensure_ascii=False), store.now()))

    def wear(self, i) -> dict | None:
        if str(i) in ("prev", "back", "undo"):
            return self.undo()
        r = self.db.one("SELECT value FROM saved WHERE kind='set' AND id=?", (i,))
        return self.put(json.loads(r["value"])) if r else None
