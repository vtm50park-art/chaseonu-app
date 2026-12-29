# -*- coding: utf-8 -*-
"""화면의 말 ↔ 엔진의 말. 화면이 보내는 칸(fix · refs.role · cuts.prompt · ratio custom …)을 엔진 요청으로, 결과와 프리셋을 화면 꼴로 바꾼다."""
from __future__ import annotations

from . import plan, shot

TOP = {"face": 0.42, "hands": 0.6}
WANT = {"image": ("그림 모델", "photorealistic SDXL"), "video": ("영상 모델", "Wan2.2 I2V")}


def strength(k, denoise) -> float:
    """다시 그리는 정도(denoise) → 화면 막대(0.05~1)."""
    return round(max(0.05, min(1.0, ((denoise or 0.3) - 0.14) / (TOP[k] - 0.14))), 2)


def fix_out(p) -> dict:
    return {k: strength(k, s.get("denoise")) for k in ("face", "hands") for s in [(p.get("stages") or {}).get(k) or {}] if s.get("on") in plan.Q}


def shot_out(sh, w=0, h=0) -> dict:
    sh = {k: v for k, v in (sh or {}).items() if v}
    r = sh.get("ratio")
    if r and r not in shot.RATIO:      # 사진 크기를 직접 적은 것
        a, b = shot.ratio_of(r)
        k = 1 if min(a, b) >= 64 else 1024 / max(a, b)
        sh.update(ratio="custom", w=int(w or a * k), h=int(h or b * k))
    return sh


def loras_in(rows) -> list:
    return [{**{k: x[k] for k in ("id", "key", "name", "clip", "words") if x.get(k) is not None}, "strength": x.get("strength", x.get("model", 0.8))} for x in rows or [] if isinstance(x, dict)]


def loras_out(rows, shelf) -> list:
    """프리셋에 적힌 LoRA → 지금 서가의 번호로."""
    out = []
    for x in rows or []:
        y = shelf.get(x.get("key")) or next((v for v in shelf.values() if v["id"] == x.get("id") or v["name"] == x.get("name")), {})
        out.append({"id": y.get("id") or x.get("id") or "", "name": x.get("name") or y.get("name") or "", "model": x.get("strength", x.get("model", 0.8)), **({"clip": x["clip"]} if x.get("clip") is not None else {}), "words": x.get("words") or []})
    return out


def cuts_out(p, still) -> list:
    """컷 표 한 줄씩. 비어 있는 구도 · 렌즈 · 빛은 첫 사진 프리셋의 것."""
    base = {k: v for k, v in (still.get("shot") or {}).items() if k in ("framing", "lens", "light")}
    rows = p.get("cuts") or [{}]
    return [{"prompt": c.get("text") or "", "seconds": c.get("seconds") or p.get("seconds") or 5, "motion": c.get("motion") or p.get("motion") or "subtle", "camera": c.get("camera") or p.get("camera") or "still", "sound": c.get("sound") or "none", "tool": c.get("tool") or "local", **base, **{k: c[k] for k in ("framing", "lens", "light") if c.get(k)}} for c in rows]


def cuts_in(rows) -> list:
    return [{**{k: v for k, v in c.items() if k in ("seconds", "motion", "camera", "sound", "tool", "framing", "facing", "angle", "lens", "light", "seed", "from") and v not in (None, "")}, "text": str(c.get("text") or c.get("prompt") or "")} for c in rows or [] if isinstance(c, dict)]


def request(s, b) -> dict:
    """화면이 보낸 몸통 → 엔진 요청."""
    r = {k: v for k, v in (b or {}).items() if v is not None and k not in ("again", "for")}
    if (b or {}).get("for") == "video":
        r["_side"] = "video"
    sh = dict(r.get("shot") or {})
    if sh.get("ratio") == "custom":
        w, h = int(sh.get("w") or 1024), int(sh.get("h") or 1280)
        sh["ratio"] = f"{w}:{h}"
        if r.get("_side") != "video":
            r.update(width=w, height=h)
    if r.get("_side") == "video":      # 영상 탭에는 비율만 있다. 구도 · 렌즈 · 빛은 컷마다
        sh = {k: v for k, v in sh.items() if k == "ratio"}
    if "shot" in r:
        r["shot"] = {k: v for k, v in sh.items() if k not in ("w", "h")}
    if "loras" in r:
        r["loras"] = loras_in(r["loras"])
    if "refs" in r:
        r["refs"] = [{"file": x.get("file") or x.get("id") or x.get("url"), "kind": x.get("kind") or x.get("role") or "face", **({"strength": x["strength"]} if x.get("strength") else {})} for x in r["refs"] or [] if isinstance(x, dict)]
    if "cuts" in r:
        r["cuts"] = cuts_in(r["cuts"])
    if isinstance(r.get("image"), dict):
        r["image"] = r["image"].get("id") or r["image"].get("url")
    if "fix" in r:      # 화면은 켠 것만 보낸다: 없는 칸 = 끔. 프리셋 값 그대로면 프리셋의 품질 규칙(빠르게에서는 쉼)을 따른다
        first = {}
        if r.get("preset"):
            try:
                first = fix_out(s.presets.get(s.presets.find(r["preset"])))
            except ValueError:
                pass
        got = r["fix"] or {}
        r["fix"] = {k: v for k, v in ((k, got.get(k) or 0) for k in TOP) if not (v and abs(float(v) - first.get(k, -1)) < 0.026)}
    if r.get("model"):      # 다른 쪽(사진 ↔ 영상)에서 고른 모델은 이쪽에서 쓰지 않는다
        x = next((x for x in s.kit.shelf() if r["model"] in (x["id"], x["key"], x["name"])), None)
        if x and x["kind"] != ("video" if r.get("_side") == "video" else "image"):
            r.pop("model")
    return r


def settings(S, req) -> dict:
    """그때의 설정을 화면이 그대로 다시 얹을 수 있게."""
    out = {"for": "video" if S.get("movie") else "image", "preset": S["preset"], "prompt": S["said"], "quality": S["quality"], "seed": S["seed"], "shot": shot_out(S["shot"], *(S["out"] if S.get("out") and req.get("width") else (0, 0))), "loras": [{"id": x["id"], "name": x["name"], "model": x["model"], **({"clip": x["clip"]} if x["clip"] else {}), "words": x.get("words") or []} for x in S["loras"]]}
    if S.get("movie"):
        seen, cuts = set(), []
        for c in S["cuts"]:
            if c["of"] not in seen:
                seen.add(c["of"])
                cuts.append({"prompt": c["said"], "seconds": round(sum(x["seconds"] for x in S["cuts"] if x["of"] == c["of"]) * 2) / 2 or .5, "motion": c["motion"] or "subtle", "camera": c["camera"] or "still", "sound": c["sound"] or "none", "tool": c["tool"] or "local", **{k: c[k] for k in ("framing", "lens", "light") if c.get(k)}})
        out["cuts"] = cuts
    else:
        out["fix"] = {k: strength(k, S[k]["denoise"]) for k in TOP if S.get(k)}
    return out


def needs(names) -> list:
    """모자란 것 → {label, q}. q 는 창고에서 찾을 말."""
    return [{"label": x, "q": next((q for t, q in WANT.values() if t == x), x.split(" ", 1)[-1])} for x in names]
