# -*- coding: utf-8 -*-
"""계획 — 프리셋 · 말 · 고른 것 · 끼운 모델 · 이 PC 의 메모리를 모아 단계와 값을 정한다. 화면의 어림(plan)과 실제 만들기(make)가 같은 계획을 쓴다."""
from __future__ import annotations

import re
import secrets

import flows
import heads

from . import families, guard, lora, shot, video, why

GB = 1024 ** 3
Q = {"fast": 0, "standard": 1, "master": 2}
Q_KO = {"fast": "FAST", "standard": "STANDARD", "master": "MASTER"}
STAGE = {"still": "첫 사진 만들기", "control": "자세 잡기", "base": "바탕 그리기", "refine": "크게 다시 다듬기", "face": "얼굴 다듬기", "hands": "손 다듬기", "upscale": "확대", "finish": "색과 질감", "clip": "컷 만들기", "smooth": "프레임 사이 채우기", "enlarge": "영상 확대",
         "steady": "떨림·색 맞추기", "grain": "그레인", "join": "컷 잇기", "graph": "가져온 작업 틀"}
KO = re.compile(r"[가-힣]")
_AGE = re.compile(r"(?i)(?<![a-z])(adult|mature|elderly|old(?:er)?\s+(?:man|woman)|\d{2}[\s-]*years?[\s-]*old|in\s+(?:his|her|their)\s+(?:twenties|thirties|forties|fifties|sixties))(?![a-z])")


def level(v) -> str:
    v = str(v or "standard").lower()
    if v not in Q:
        raise ValueError("품질은 FAST · STANDARD · MASTER 셋입니다")
    return v


def on(stage, q) -> bool:
    return bool(stage) and Q.get(stage.get("on"), 9) <= Q[q]


def num(v, lo, hi, d):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- 모델과 LoRA 고르기
def pick_model(kit, want, kind, person=True) -> dict:
    """쓸 모델 하나. 말씀하신 것 → 자리에 끼운 것 → 가진 것 가운데 하나."""
    xs = [x for x in kit.shelf() if x["kind"] == kind]
    if want:
        w = str(want).lower()
        hit = [x for x in xs if w in (x["id"], x["key"].lower(), x["name"].lower())] or [x for x in xs if w in x["name"].lower() or w in x["key"].lower()]
        if not hit:
            raise why.Why("file", f"「{want}」 모델이 이 PC 에 없습니다", what=[str(want)])
        return hit[0]
    now = kit.slots()
    slots = ("video",) if kind == "video" else ("image_person", "image_real", "image_art") if person else ("image_real", "image_person", "image_art")
    for s in slots:
        x = next((x for x in xs if now.get(s) and x["key"] == now[s]), None)
        if x:
            return x
    ready = [x for x in xs if (kind == "video" and x["base"] in video.VIDEO_FAMS) or families.ready(x["base"])]
    if not ready:
        raise why.Why("file", "영상 모델이 아직 없습니다" if kind == "video" else "그림 모델이 아직 없습니다", "창고에서 하나 받아 끼우면 됩니다")
    return ready[0]


def pick_loras(kit, want, family, r, preset) -> tuple:
    """(거는 LoRA 줄, 켜는 말, 알릴 말). want: None = 자리에 끼운 것 가운데 맞는 것, 목록 = 그대로."""
    shelf = [x for x in kit.shelf() if x["kind"] == "lora"]
    asked = want is not None
    rows, out, words, notes = want if asked else [dict(x, _slot=1) for x in kit.slots().get("loras") or []] or preset.get("loras") or [], [], [], []
    for y in rows:
        y = y if isinstance(y, dict) else {"name": str(y)}
        w = str(y.get("id") or y.get("key") or y.get("name") or "").lower()
        x = next((x for x in shelf if w in (x["id"], x["key"].lower(), x["name"].lower())), None) or next((x for x in shelf if w and w in x["name"].lower()), None)
        if not x:
            if asked:
                raise why.Why("file", f"「{y.get('name') or w}」 LoRA 가 이 PC 에 없습니다", what=[y.get("name") or w])
            continue
        guard.model(x["name"], x["path"], x["trigger"])
        fit = heads.fits(x["base"], family)
        if fit is False:
            if asked:
                raise why.Why("model", f"「{x['name']}」 LoRA 는 {x['base']} 용이라 {family} 모델과 맞지 않습니다")
            notes.append(f"끼워 둔 LoRA 「{x['name']}」 는 {x['base']} 용이라 이번에는 걸지 않습니다")
            continue
        if fit is None:
            notes.append(f"「{x['name']}」 는 어느 모델용인지 알 수 없어 그대로 걸어 봅니다")
        m = num(y.get("strength", y.get("model")), -2, 2, 0.8)
        k, has = lora.kind(x), lora.inside(x["path"])["clip"]
        c = num(y.get("clip"), -2, 2, m) if r.get("lora_clip") and has is not False else 0.0
        out.append({"file": x["key"].split("/", 1)[1], "name": x["name"], "id": x["id"], "key": x["key"], "model": round(m, 3), "clip": round(c, 3), "kind": k, "path": x["path"], "size": x["size"]})
        ws = [] if y.get("words", True) is False else y["words"] if isinstance(y.get("words"), list) else lora.words(x)
        out[-1]["words"] = [str(t)[:60] for t in ws]
        guard.texts(*out[-1]["words"])
        words += out[-1]["words"]
    notes += lora.clash(out)
    return out, list(dict.fromkeys(words)), notes


# ---------------------------------------------------------------- 글
def compose(p, sh, prompt, words, tags) -> str:
    """모델에게 줄 글. 구도가 맨 앞, 그다음 주인의 말. 멀리서 찍을 때는 피부 이야기를 줄인다(긴 피부 묘사는 얼굴로 다가가게 만든다)."""
    near = sh.get("framing") in ("half", "close", "detail", None)
    t, who = p.get("text") or {}, p.get("kind") != "product"
    cam = shot.words(sh, tags)
    adult = who and not _AGE.search(prompt)
    if tags:
        ps = [cam[0] if cam else "", "adult" if adult else "", prompt, p.get("tags"), *cam[1:], *words]
        return ", ".join(x.strip().strip(",") for x in ps if x and x.strip())
    ps = [cam[0] if cam else "", ("An adult subject. " if adult else "") + prompt, t.get("scene"), t.get("near" if near else "far"), "; ".join(cam[1:]), ", ".join(words)]
    return " ".join(x.strip().rstrip(".") + "." for x in ps if x and x.strip())


def negative(r, p, sh, more, tags) -> str:
    ps = [r["negative"], p.get("avoid"), "cropped feet, cropped head, out of frame" if sh.get("framing") == "full" else "", more]
    return ", ".join(x.strip().strip(",") for x in ps if x and str(x).strip())


def say_in_english(kit, prompt, family) -> tuple:
    """한국어를 바로 알아듣지 못하는 모델이면 두뇌가 영어로 옮긴다. (글, 알릴 말)"""
    if not KO.search(prompt) or family in ("Qwen-Image", "Z-Image", "Flux 2 Dev", "Flux 2", "Flux 2 Klein"):
        return prompt, ""
    t = kit.english(prompt)
    if t:
        guard.texts(t)
        return t, ""
    return prompt, "이 모델은 영어를 더 잘 알아듣습니다. 두뇌가 쉬고 있어 말씀 그대로 넣었습니다"


# ---------------------------------------------------------------- 메모리
def weigh(kit, S, w, h, frames=1) -> dict:
    """단계별로 드는 그래픽 메모리(GB) 어림: 글 해석 · 그리기 · 그림 풀기. 파일 크기는 실제 값, 작업 메모리는 엔진의 셈법을 따른 어림."""
    m, r, p = S["model"], S["row"], S["parts"]
    body = max(kit.size(m["folder"], m["name"]), S.get("mate") and kit.size(m["folder"], S["mate"]) or 0) or m.get("size") or 0
    te = sum(kit.size("text_encoders", n) or kit.size("clip", n) for k, n in p.items() if n and "vae" not in k and k != "ae") if not (m["folder"] == "checkpoints" and m.get("whole")) else 0
    va = sum(kit.size("vae", n) for k, n in p.items() if n and ("vae" in k or k == "ae"))
    lo = sum(x.get("size") or 0 for x in S.get("loras") or [])
    mp = w * h / families.MP
    draw = body / GB + lo / GB * 0.3 + 0.8 + r["act"] * mp * (frames if frames > 1 else 1) * (1.5 if S["cfg"] > 1 and frames == 1 else 1)
    tiled = S.get("tile") or w * h > S.get("tile_over", 1.7e6) or frames > 1
    out = va / GB + ((1.6 if S.get("tile") == "small" else 2.6) if tiled else 0.6 + 8.7 * mp)
    return {"text": round(0.0 if S.get("te_cpu") else te / GB + 0.6, 1), "draw": round(draw, 1), "decode": round(out, 1), "peak": round(max(0.0 if S.get("te_cpu") else te / GB + 0.6, draw, out), 1)}


def room(kit) -> dict:
    m = kit.memory()
    return dict(m, free=round(max(2.0, m["total"] - m["chat"] - kit.keep_gb), 1))


def lighten(S, step) -> bool:
    """한 걸음 가볍게. 바꿀 것이 없으면 False. 차례: 그림을 조각내 풀기 → 글 해석을 일반 메모리에서 → 크기 줄이기."""
    if step == 0 and not S.get("tile"):
        S["tile"] = "small"
        return True
    if step == 1 and S["row"].get("clip") and S["row"]["clip"][0] in ("CLIPLoader", "DualCLIPLoader") and not S.get("te_cpu") and S["model"]["folder"] != "checkpoints":
        S["te_cpu"] = True
        return True
    if step == 2:
        st, k = S["row"]["step"], 0.8
        w, h = round(S["width"] * k / st) * st, round(S["height"] * k / st) * st
        if w * h < 380 * 380:
            return False
        S["width"], S["height"] = w, h
        return True
    return False


def squeeze(kit, S, frames=1) -> tuple:
    """있는 메모리에 들어가게. (어림, 자리, 알릴 말). 모델만으로도 넘치면 Why(메모리)."""
    space, notes = room(kit), []
    w = weigh(kit, S, S["width"], S["height"], frames)
    for step, say in ((0, "그림을 조각내어 풉니다"), (1, "글 해석은 일반 메모리에서 합니다"), (2, "크기를 한 단계 줄였습니다"), (2, ""), (2, "")):
        if w["peak"] <= space["free"]:
            break
        if lighten(S, step):
            notes.append(say)
            w = weigh(kit, S, S["width"], S["height"], frames)
    if w["peak"] > space["free"] * 1.6:      # 조금 넘치는 것은 엔진이 나눠 올린다. 크게 넘치면 시작하지 않는다
        raise why.Why("memory", f"이 모델에는 그래픽 메모리가 약 {w['peak']:.0f}GB 필요한데 지금 쓸 수 있는 것은 {space['free']:.0f}GB 입니다", "더 작은 판(Q8 · fp8 · Q6)을 고르거나 대화 두뇌를 작은 것으로 바꾸면 됩니다")
    if w["peak"] > space["free"]:
        notes.append("메모리가 빠듯해 모델을 나눠 올립니다. 평소보다 오래 걸립니다")
    return w, space, [n for n in notes if n]


# ---------------------------------------------------------------- 사진 계획
def fix_of(req, heard, st, q, name) -> dict:
    """얼굴·손 보정: 프리셋 값 위에 주인이 고른 세기(0 = 끔, 0.05~1)."""
    s, v = dict(st.get(name) or {"on": "never"}), {**(heard or {}), **(req.get("fix") or {})}.get(name)
    if v is None or v == "":
        return dict(s, run=on(s, q))
    if v is False or v in (0, "off"):
        return dict(s, run=False)
    top = 0.42 if name == "face" else 0.6
    d = s.get("denoise") or (0.28 if name == "face" else 0.4)
    if v is not True and v != "on":
        d = min(top, 0.14 + (top - 0.14) * num(v, 0.05, 1, 0.5))
    return dict(s, run=True, denoise=round(d, 3), pad=s.get("pad") or 0.55, most=s.get("most") or 2)


def hear_fix(text) -> dict:
    out = {}
    for k, rx in (("face", "얼굴"), ("hands", "손(?!님|수|톱)")):
        if re.search(rx + r"(?:은|는|을|를)?\s*(?:그대로|건드리지|손대지|고치지|보정\s*(?:하지|빼|없이))", str(text or "")):
            out[k] = 0
        elif re.search(rx + r"(?:은|는|을|를|도)?\s*(?:꼭\s*)?(?:고쳐|다듬|보정|제대로)", str(text or "")):
            out[k] = 0.5
    return out


def image(kit, presets, req, methods=None) -> dict:
    """요청 → 계획 하나(S). 만들지는 않는다."""
    p = presets.get(presets.find(req["preset"]) if req.get("preset") else "01-premium-realism", req.get("version"))
    if p.get("for") == "video":
        raise ValueError("영상 프리셋입니다. 영상 만들기에서 고르면 됩니다")
    said = str(req.get("prompt") or p.get("prompt") or "").strip()
    refs = req.get("refs") or []
    guard.texts(said, *presets_words(p), *[f"{x.get('name') or ''} {x.get('file') or ''}" for x in refs if isinstance(x, dict)])
    guard.texts(req.get("negative"), p.get("negative"), p.get("avoid"))
    heard = shot.hear(said)
    q = level(req.get("quality") or heard.get("quality") or p.get("quality"))
    sh = shot.settle(p.get("shot"), req.get("shot"), heard)
    x = pick_model(kit, req.get("model") or _still_here(kit, p), "image", p.get("kind") != "product")
    guard.model(x["name"], x["path"], x["trigger"])
    e = kit.entry(x)
    if not families.ready(e["family"]):
        raise why.Why("model", f"「{x['name']}」 의 계열({e['family'] or '모름'})은 아직 사진관의 작업 틀이 없습니다", "그림 모델을 바꾸거나 「내 모델」 에서 종류를 직접 고르면 됩니다")
    r = families.row(e)
    m = (methods or {}).get("image") or {}
    tune = {**((m.get("families") or {}).get(e["family"]) or {}), **((p.get("tune") or {}).get(e["family"]) or {}), **(((m.get("presets") or {}).get(p["id"]) or {}).get(e["family"]) or {}), **{k: v for k, v in (req.get("expert") or {}).items() if v not in ("", None)}}
    S = {"row": r, "model": {"name": e["name"], "folder": e["folder"], "whole": e["whole"], "key": x["key"], "id": x["id"], "title": x["name"], "size": x["size"], "path": x["path"]}, "family": e["family"], "preset": p["id"], "preset_name": p["name"], "quality": q, "shot": sh, "kind": p.get("kind") or "person"}
    # 값: 계열 표 → 책장(methods) → 프리셋 → 직접 고른 것
    lock = r["kind"] in ("빠른 판", "turbo", "schnell") or r["scheduler"] == "flux2"
    S["steps"] = int(num(tune.get("steps"), 1, 150, max(1, round(r["steps"][Q[q]] * (1 if lock and "steps_x" in tune and r["kind"] else num(tune.get("steps_x"), 0.5, 2, 1))))))
    S["cfg"] = num(tune.get("cfg"), 1, 20, r["cfg"]) if r["cfg"] > 1 else 1.0
    S["guidance"] = num(tune.get("guidance"), 0, 20, r["guidance"]) * (1.4 if r["kind"] == "krea" and "guidance" not in (req.get("expert") or {}) and tune.get("guidance") else 1) if r["guidance"] else 0
    S["sampler"], S["scheduler"] = (r["sampler"], r["scheduler"]) if lock and not (req.get("expert") or {}).get("sampler") else (tune.get("sampler") or r["sampler"], tune.get("scheduler") or r["scheduler"])
    S["loras"], words, notes = pick_loras(kit, req.get("loras"), e["family"], r, p)
    tags = r["words"] == "tags"
    text, n = say_in_english(kit, said, e["family"])
    notes += [n] if n else []
    S["said"], S["subject"] = said, text
    S["positive"] = compose(p, sh, text or ("a product" if p.get("kind") == "product" else "a person"), words, tags)
    S["negative"] = negative(r, p, sh, req.get("negative") or p.get("negative"), tags) if S["cfg"] > 1 else ""
    if (req.get("negative") or "") and S["cfg"] <= 1:
        notes.append("이 모델은 뺄 말을 쓰지 않습니다. 원하는 모습을 말로 적으면 됩니다")
    guard.texts(S["positive"])
    guard.texts(S["negative"])
    if req.get("seed") in (None, "") and p.get("seed") is not None:
        req = dict(req, seed=p["seed"])
    S["seed"] = int(req["seed"]) & (1 << 53) - 1 if str(req.get("seed") if req.get("seed") is not None else "").strip().lstrip("-").isdigit() and int(req["seed"]) >= 0 else secrets.randbelow(1 << 48)
    # 크기
    ratio = shot.ratio_of(sh["ratio"])
    want = (int(req["width"]), int(req["height"])) if req.get("width") and req.get("height") else None
    if want:
        if not (256 <= min(want) and max(want) <= 8192):
            raise ValueError("크기는 한 변이 256 에서 8192 사이로 적으면 됩니다")
        ratio = want
        sh["ratio"] = f"{want[0]}:{want[1]}"
        shot.ratio_of(sh["ratio"])
    area = r["area"] * (0.72 if q == "fast" and r["area"] >= families.MP else 1)
    S["width"], S["height"] = families.size(r, ratio, area)
    if sh.get("framing") == "full" and shot.full_ratio(ratio):
        notes.append(shot.full_ratio(ratio))
    S["parts"] = needs(kit, S)
    # 단계
    st, stages = p.get("stages") or {}, []
    _refs(kit, S, refs, notes)
    pose = p.get("pose") or {}
    if not S.get("control_ref") and sh.get("framing") in ("full", "knee") and S["kind"] == "person" and req.get("pose") is not False:
        c = families.control_file(r, kit.have, "pose")
        if c and (pose.get("strength") or sh["framing"] == "full"):
            S["control"] = dict(c, what="pose", image="", strength=round(num(pose.get("strength"), 0, 1, 0.5), 2), until=0.55, walk=bool(pose.get("walk")), draw=True)
    if S.get("control"):
        stages.append("control")
    stages.append("base")
    w, h = S["width"], S["height"]
    mem, space, more = squeeze(kit, S)
    notes += more
    f = st.get("refine") or {}
    if on(f, q):
        big = min(S["width"] * S["height"] * f.get("scale", 1.4) ** 2, r["top"] * 1.5)
        rw, rh = families.size(dict(r, top=big), (S["width"], S["height"]), big)
        if rw * rh > S["width"] * S["height"] * 1.1:
            heavy = weigh(kit, S, rw, rh)["peak"] > space["free"] and big > r["area"]
            if heavy:
                notes.append("메모리가 빠듯해 크게 다시 다듬기를 건너뜁니다")
            else:
                S["refine"] = {"width": rw, "height": rh, "denoise": num(r["refine"][1] * f.get("denoise", .28) / .28, .1, .6, .3), "steps": max(3, round(S["steps"] * (0.75 if S["steps"] <= 10 else 0.6)))}
                stages.append("refine")
                w, h = rw, rh
    hf = hear_fix(said)
    if S["kind"] == "person":
        for k in ("face", "hands"):
            v = fix_of(req, hf, st, q, k)
            if v["run"]:
                S[k] = {"denoise": v["denoise"], "pad": v["pad"], "most": int(v["most"]), "steps": max(4, round(S["steps"] * (0.8 if S["steps"] <= 10 else 0.6)))}
                stages.append(k)
    u, scale = st.get("upscale") or {}, 0
    if want and want != (w, h):      # 적으신 크기 그대로. 조금 다르면 맞추기만, 크면 확대 모델로
        S["upscale"] = {"width": want[0], "height": want[1], "mix": u.get("mix", .55) if want[0] * want[1] > w * h * 1.1 else 0}
    elif on(u, q) or num(req.get("upscale"), 0, 4, 0) > 1:
        scale = num(req.get("upscale"), 0, 4, 0) or u.get("scale", 2)
        k = min(scale, 6144 / max(w, h))
        S["upscale"] = {"width": round(w * k / 8) * 8, "height": round(h * k / 8) * 8, "mix": u.get("mix", .55)}
    if S.get("upscale"):
        S["upscale"]["model"] = upscaler(kit) if S["upscale"]["mix"] else ""
        if S["upscale"]["mix"] and not S["upscale"]["model"]:
            notes.append("확대 모델이 없어 부드럽게 늘리기만 합니다. 창고에서 확대 모델을 받으면 결이 살아납니다")
        stages.append("upscale")
        w, h = S["upscale"]["width"], S["upscale"]["height"]
    fin = {**(st.get("finish") or {}), **(req.get("finish") or {})}
    if on(fin, q) and any(fin.get(k) for k in ("soft", "grain", "bloom", "warmth")) or fin.get("contrast") not in (None, 1, 1.0):
        S["finish"] = {k: num(fin.get(k), -1, 3, 0) for k in ("soft", "contrast", "saturation", "warmth", "bloom", "grain", "grain_size") if k in fin}
        stages.append("finish")
    S.update(stages=stages, out=[w, h], notes=[n for n in dict.fromkeys(notes) if n], count=int(num(req.get("count"), 1, 8, 1)), memory=mem, room=space, want_loras=want_kinds(p, S))
    S["seconds"] = guess(kit, S)
    return S


def _still_here(kit, p) -> str:
    """프리셋에 적어 둔 모델이 아직 있으면 그것."""
    ks = {x["key"] for x in kit.shelf()}
    return next((k for k in (p.get("model"), ((p.get("exact") or {}).get("model") or {}).get("key")) if k and k in ks), "")


def presets_words(p) -> list:
    from . import presets
    return presets.words_of(p)


def want_kinds(p, S) -> list:
    """프리셋이 권하는 LoRA 갈래 가운데 아직 걸지 않은 것."""
    have = {x["kind"] for x in S["loras"]}
    return [{"kind": k, "label": lora.KINDS[k], "strength": v} for k, v in p.get("lora_kinds") or [] if k not in have]


def upscaler(kit) -> str:
    ns = [n for n in kit.have("upscale_models")]
    now = (kit.slots().get("upscale") or "").split("/", 1)[-1]
    if now in ns:
        return now
    best = [n for n in ns if re.search(r"(?i)ultrasharp|realesr|nomos|siax|remacri|4x", n)]
    return sorted(best or ns)[0] if ns else ""


def needs(kit, S) -> dict:
    """같이 있어야 하는 파일 {짝: 이름}. 모자라면 Why(파일)."""
    r, m = S["row"], S["model"]
    if m["folder"] == "checkpoints" and m["whole"]:
        return {}
    if not r["clip"] or not r["vae"]:
        raise why.Why("model", "이 계열은 글 해석까지 든 한 파일짜리가 맞습니다")
    ps = {k: flows.part_name(k, kit.have) for k in [*r["clip"][2], r["vae"]]}
    lost = [k for k, v in ps.items() if not v]
    if lost:
        raise why.Why("file", "같이 있어야 하는 파일이 없습니다: " + ", ".join(flows.PARTS[k][4] for k in lost), "「내 모델」 에서 이 모델을 다시 끼우면 모자란 짝을 스스로 받습니다", lost)
    return ps


REF_KIND = {"person": "인물", "face": "인물", "cloth": "옷", "mood": "분위기", "pose": "자세", "depth": "깊이", "canny": "윤곽"}


def _refs(kit, S, refs, notes):
    """참고 그림: 인물(같은 사람) · 자세 · 깊이 · 윤곽."""
    who, nodes = [], kit.engine.nodes()
    for x in refs:
        x = x if isinstance(x, dict) else {"file": x}
        k, path = str(x.get("kind") or "person"), kit.file(x.get("file") or x.get("id") or x.get("url"))
        if k not in REF_KIND:
            raise ValueError("참고 그림의 쓰임은 " + " · ".join(dict.fromkeys(REF_KIND.values())) + " 가운데 하나입니다")
        if not path:
            raise why.Why("file", "참고 그림을 찾을 수 없습니다", "그림을 다시 붙이면 됩니다")
        if k in ("person", "face", "cloth", "mood"):
            who.append(("face" if k == "person" else k, path))
            continue
        c = families.control_file(S["row"], kit.have, k)
        if not c:
            notes.append(f"이 모델에는 {REF_KIND[k]}를 잡아 줄 파일이 없어 말로만 맞춥니다")
            continue
        d = mapper(kit, k, nodes)
        if not d:
            notes.append(f"참고 사진에서 {REF_KIND[k]}를 뽑아 줄 부품이 없어 말로만 맞춥니다")
            continue
        S["control"] = dict(c, what=k, image="", strength=num(x.get("strength"), 0, 1.5, 0.65), until=0.7, map=d, path=path)
        S["control_ref"] = True
    if who:
        who.sort(key=lambda x: ("face", "cloth", "mood").index(x[0]))
        w = families.ref_file(S["row"], kit.have)
        if not w:
            notes.append("이 모델은 참고 그림을 읽지 못합니다. Flux 2 · Kontext · Qwen-Image-Edit 를 끼우면 같은 사람 · 같은 옷으로 만듭니다")
            return
        if w["way"] == "photomaker" and any(k != "face" for k, _p in who):
            notes.append("이 모델은 참고 그림에서 얼굴만 읽습니다. 옷과 분위기는 말로 맞춥니다")
            who = [x for x in who if x[0] == "face"]
        if who:
            S["person"] = dict(w, paths=[p for _k, p in who[:3]], images=[])
            if w["way"] in ("latent", "kontext", "qwen_edit"):      # 어느 그림에서 무엇을 가져올지 말로도 적는다
                say = {"face": "keep the exact face, hair and body of the person in image {}", "cloth": "dress the person in the exact outfit from image {}, same cut, fabric and colour", "mood": "take only the light, colour and mood from image {}"}
                S["positive"] = "; ".join(say[k].format(i + 1) for i, (k, _p) in enumerate(who[:3])).capitalize() + ". " + S["positive"]


def mapper(kit, k, nodes) -> dict | None:
    """참고 사진에서 자세·깊이·윤곽을 뽑는 길. 기본 부품 먼저, 없으면 있는 커스텀 부품."""
    find = lambda d, rx: next((n for n in sorted(kit.have(d)) if re.search(rx, n)), "")      # noqa: E731
    if k == "canny":
        return {"way": "canny"}
    if k == "depth":
        f = find("geometry_estimation", r"(?i)depth[\W_]*anything")
        if f and (not nodes or "LoadDA3Model" in nodes):
            return {"way": "da3", "file": f}
        return next(({"way": n} for n in ("DepthAnythingV2Preprocessor", "MiDaS-DepthMapPreprocessor") if n in nodes), None)
    f = find("checkpoints", r"(?i)sdpose")
    if f and (not nodes or "SDPoseKeypointExtractor" in nodes):
        return {"way": "sdpose", "file": f}
    return next(({"way": n} for n in ("DWPreprocessor", "OpenposePreprocessor") if n in nodes), None)


def finder(kit, what, nodes) -> dict | None:
    """얼굴·손을 찾는 길: SAM3(기본 부품) → 얼굴 찾기(기본 부품) → Impact Pack(깔려 있을 때만). 없으면 None(그때는 보는 두뇌에게 묻는다)."""
    find = lambda d, rx: next((n for n in sorted(kit.have(d)) if re.search(rx, n)), "")      # noqa: E731
    f = find("checkpoints", r"(?i)sam3")
    if f and "SAM3_Detect" in nodes:
        return {"way": "sam3", "file": f}
    f = find("detection", r"(?i)face")
    if what == "face" and f and "MediaPipeFaceLandmarker" in nodes:
        return {"way": "mediapipe", "file": f}
    if "UltralyticsDetectorProvider" in nodes and "BboxDetectorCombined_v2" in nodes:
        try:
            ns = nodes["UltralyticsDetectorProvider"]["input"]["required"]["model_name"][0]
        except (KeyError, IndexError, TypeError):
            ns = []
        n = next((n for n in ns if isinstance(n, str) and re.search(f"(?i){what}", n)), "")
        if n:
            return {"way": "impact", "file": n}
    return None


def guess(kit, S) -> int:
    """걸릴 초 어림. 이 PC 에서 잰 값이 있으면 그것으로."""
    sec = getattr(kit, "speeds", {}).get(S["family"] + "/" + S["row"]["kind"]) or S["row"]["sec"]
    x2, mp = 2 if S["cfg"] > 1 and S["row"]["sec"] == sec else 1, families.MP
    t = 25 + sec * S["steps"] * x2 * S["width"] * S["height"] / mp
    f = S.get("refine")
    t += sec * f["steps"] * x2 * f["width"] * f["height"] / mp + 6 if f else 0
    for k in ("face", "hands"):
        t += (sec * S[k]["steps"] * x2 * 0.75 + 5) * min(2, S[k]["most"]) + 8 if S.get(k) else 0
    t += 30 if S.get("upscale") else 0
    return round((t + (4 if S.get("finish") else 0)) * S.get("count", 1))


# ---------------------------------------------------------------- 영상 계획
def movie(kit, presets, req, methods=None) -> dict:
    """사진(또는 글) → 영상 계획. 컷마다 길이·움직임·카메라. 긴 것은 저절로 컷으로 나눈다."""
    p = presets.get(presets.find(req["preset"]), req.get("version")) if req.get("preset") else None
    if p is None or p.get("for") != "video":      # 사진 프리셋을 고르셨으면 그것으로 첫 사진을 만들고, 영상은 어울리는 것으로
        still = p["id"] if p else ""
        p = presets.get(next((i for i, x in presets.first.items() if x["for"] == "video" and x.get("still") == still), "v01-runway-walk" if not still else "v08-iphone"))
        p["still"] = still or p["still"]
    said = str(req.get("prompt") or p.get("prompt") or "").strip()
    guard.texts(said, *presets_words(p), *[json_words(c) for c in req.get("cuts") or []], req.get("image"))
    guard.texts(req.get("negative"), p.get("negative"), p.get("avoid"))
    heard, moves = shot.hear(said), video.hear(said)
    q = level(req.get("quality") or heard.get("quality") or p.get("quality"))
    far = [_tool(c) for c in req.get("cuts") or []]
    if far and all(far):
        return away(kit, p, req, q, said)
    x = pick_model(kit, req.get("model") or _still_here(kit, p), "video")
    guard.model(x["name"], x["path"], x["trigger"])
    e = kit.entry(x)
    way = video.which(e)[0]
    m = (methods or {}).get("video") or {}
    r = video.row(e, {**(m.get("families", {}).get(way) or {}), **((m.get("presets", {}).get(p["id"]) or {}).get(way) or {})})
    mate = kit.mate(e) if e["family"] == "Wan" and way == "wan22" else ""
    if mate == "?":
        raise why.Why("file", "두 파일이 한 벌인 모델입니다. 이름의 high · low 가 바뀐 나머지 하나가 없습니다")
    if mate and re.search(r"(?i)(?<![a-z])low", e["name"]):
        e["name"], mate = mate, e["name"]
    tune = {**((p.get("tune") or {}).get(way) or {}), **{k: v for k, v in (req.get("expert") or {}).items() if v not in ("", None)}}
    S = {"row": r, "way": way, "model": {"name": e["name"], "folder": e["folder"], "whole": e["whole"], "key": x["key"], "id": x["id"], "title": x["name"], "size": x["size"], "path": x["path"]}, "mate": mate, "family": e["family"], "preset": p["id"], "preset_name": p["name"], "quality": q, "kind": p.get("kind") or "person",
         "sampler": tune.get("sampler") or r["sampler"], "scheduler": r["scheduler"], "shift": num(tune.get("shift"), 0, 20, r["shift"]), "fps": r["fps"], "movie": True}
    S["steps"] = int(num(tune.get("steps"), 1, 100, max(1, round(r["steps"][Q[q]] * (1 if r["kind"] else num(tune.get("steps_x"), .5, 2, 1))))))
    S["cfg"] = num(tune.get("cfg"), 1, 20, r["cfg"]) if r["cfg"] > 1 else 1.0
    S["negative"] = ", ".join(t for t in (r["negative"], req.get("negative") or p.get("negative")) if t) if S["cfg"] > 1 else ""
    S["parts"] = video.parts(way, kit.have)
    lost = [k for k, v in S["parts"].items() if not v]
    if lost:
        raise why.Why("file", "같이 있어야 하는 파일이 없습니다: " + ", ".join(video.label(k) for k in lost), "「내 모델」 에서 이 모델을 다시 끼우면 모자란 짝을 스스로 받습니다", lost)
    S["loras"], words, notes = pick_loras(kit, req.get("loras"), e["family"], {}, p)
    text, n = say_in_english(kit, said, e["family"]) if e["family"] != "Wan" else (said, "")
    notes += [n] if n else []
    S["seed"] = int(req["seed"]) if str(req.get("seed") if req.get("seed") is not None else "").isdigit() else secrets.randbelow(1 << 48)
    # 첫 사진
    path = kit.file(req["image"]) if req.get("image") else ""
    if req.get("image") and not path:
        raise why.Why("file", "첫 사진을 찾을 수 없습니다", "사진을 다시 고르면 됩니다")
    end = kit.file(req["end"]) if req.get("end") else ""
    S["image"], S["end"], stages = path, end if way in ("wan21", "wan22") else "", []
    if end and not S["end"]:
        notes.append("이 영상 모델은 끝 장면을 정할 수 없어 첫 장면만 씁니다")
    if path and not r["i2v"]:
        raise why.Why("model", "이 영상 모델은 글로만 만드는 판(T2V)이라 사진에서 시작할 수 없습니다", "I2V 판을 끼우면 됩니다")
    if not path and (not r["t2v"] or q != "fast" and req.get("still") is not False and has_image(kit)):
        S["still"] = {"preset": p.get("still") or "01-premium-realism", "prompt": said or p.get("look") or "", "quality": "fast" if q == "fast" else "standard", "shot": {**(req.get("shot") or {}), **_cut_shot((req.get("cuts") or [{}])[0])}}
        if not has_image(kit):
            raise why.Why("file", "이 영상 모델은 첫 사진이 있어야 합니다", "사진을 하나 고르거나 그림 모델을 끼우면 됩니다")
        stages.append("still")
    # 비율과 크기
    ratio = (req.get("shot") or {}).get("ratio") or req.get("ratio") or heard.get("ratio") or ""
    if not ratio and path:
        from .run import dims
        w0, h0 = dims(path)
        ratio = f"{w0}:{h0}" if w0 and h0 else ""
    ratio = ratio or (p.get("shot") or {}).get("ratio") or "9:16"
    a, b = shot.ratio_of(ratio)
    S["shot"] = {"ratio": ratio}
    if S.get("still"):
        S["still"]["shot"].setdefault("ratio", ratio)
    S["width"], S["height"] = video.size(r, a / b, r["area"][Q[q]])
    # 컷
    cuts = req.get("cuts") or ([] if req.get("seconds") or req.get("motion") or moves.get("motion") else p.get("cuts")) or []
    if not cuts:
        sec, best = num(req.get("seconds"), 1, 60, p.get("seconds") or r["best"]), min(r["best"], (r["longest"] - 1) / r["fps"])
        k = max(1, -(-int(round(sec * 10)) // int(best * 10 + 5)))
        cuts = [{"seconds": sec / k} for _ in range(k)]
    if len(cuts) > 24:
        raise ValueError("컷은 스물넷까지 한 번에 만듭니다")
    S["cuts"], S["join"] = [], req.get("join") if req.get("join") in ("last", "still") else p.get("join") or "last"
    top, was, sounds = (r["longest"] - 1) / r["fps"], None, set()
    for i, c in enumerate(cuts):
        c = c if isinstance(c, dict) else {"text": str(c)}
        t0 = str(c.get("text") or c.get("prompt") or "")
        h, sc = video.hear(t0), _cut_shot(c)
        mo = c.get("motion") or req.get("motion") or h.get("motion") or moves.get("motion") or ("" if t0 else p.get("motion"))
        ca = c.get("camera") or req.get("camera") or h.get("camera") or moves.get("camera") or p.get("camera")
        _known(mo, ca)
        t = t0 if e["family"] == "Wan" or not t0 else say_in_english(kit, t0, e["family"])[0]
        first = i == 0 and (path or S.get("still"))
        see = "" if first or not sc or was == sc else "; ".join(shot.words(sc, False))      # 첫 사진이 이미 정한 구도는 되풀이하지 않는다
        was, tool = sc, _tool(c)
        if c.get("sound"):
            sounds.add(c["sound"])
        ear = {"room": "natural ambient sound of the place", "voice": "the person speaks clearly", "music": "soft background music"}.get(c.get("sound"), "") if r["sound"] else ""
        sec = num(c.get("seconds"), .5, 60, p.get("seconds") or r["best"])
        k = 1 if tool else max(1, -(-int(round(sec * 10)) // int(top * 10 + 5)))      # 모델이 한 번에 만드는 길이보다 길면 끝 장면에서 이어 만든다
        for j in range(k):
            n = video.frames(r, sec / k)
            pos = video.prompt(mo, ca, ". ".join(v for v in (see, text if not S.get("still") or i else "", t, ear) if v), bool(path or S.get("still")), p.get("look") or "")
            pos = (", ".join(words) + ". " if words else "") + pos
            guard.texts(pos)
            S["cuts"].append({"n": len(S["cuts"]) + 1, "of": i + 1, "seconds": round(sec if tool else n / r["fps"], 2), "length": n, "motion": mo, "camera": ca, "positive": pos, "said": t0, "tool": tool, "sound": c.get("sound") or "", "seed": int(c["seed"]) if str(c.get("seed") or "").isdigit() else S["seed"] + len(S["cuts"]),
                              "from": "last" if j else c.get("from") or (S["join"] if i else "first"), **sc})
    if any(c["tool"] for c in S["cuts"]):
        _price(kit, S)
    if sounds - {"none"} and not r["sound"] and not all(far or [""]):
        notes.append("이 영상 모델은 소리를 내지 않습니다. 소리는 작업대에서 얹으면 됩니다")
    guard.texts(S["negative"])
    longest = max(c["length"] for c in S["cuts"] if not c["tool"])
    row = dict(r, clip=("CLIPLoader",) if way != "ltxav" else None)
    mem, space, more = squeeze(kit, _as(S, row), longest)
    notes += more
    S["sound"] = bool(r["sound"] and (sounds != {"none"} if sounds else req.get("sound", True)))
    # 마무리
    st, w, h, fps = p.get("stages") or {}, S["width"], S["height"], r["fps"]
    tool = video.helpers(kit.have, kit.engine.nodes())
    stages.append("clip")
    z = st.get("smooth") or {}
    if on(z, q) and z.get("times", 1) > 1 and req.get("smooth") is not False:
        if tool["smooth"]:
            S["smooth"] = {"file": tool["smooth"], "times": int(z["times"])}
            fps *= int(z["times"])
            stages.append("smooth")
        else:
            notes.append("프레임 사이를 채우는 파일(FILM · RIFE)이 없어 건너뜁니다. 창고에서 받으면 움직임이 부드러워집니다")
    z = st.get("enlarge") or {}
    if on(z, q) or num(req.get("upscale"), 0, 4, 0) > 1:
        k = min(num(req.get("upscale"), 0, 4, 0) or z.get("scale", 1.5), 2560 / max(w, h))
        frames = longest * (fps / r["fps"])
        while k > 1.05 and w * h * k * k * frames * 12 * 3 / GB > 40:      # 장면을 모두 펼쳐 두는 일반 메모리 어림
            k -= 0.1
        if k > 1.05:
            S["enlarge"] = dict(tool["enlarge"], width=round(w * k / 16) * 16, height=round(h * k / 16) * 16, mix=z.get("mix", .5))
            w, h = S["enlarge"]["width"], S["enlarge"]["height"]
            stages.append("enlarge")
            if tool["enlarge"]["way"] == "plain":
                notes.append("영상 확대 모델이 없어 부드럽게 늘리기만 합니다")
    z = st.get("steady") or {}
    if on(z, q) and (tool["flow"] or len(S["cuts"]) > 1):
        S["steady"] = {"flow": tool["flow"], "strength": z.get("strength", .6), "color": z.get("color", .5)}
        stages.append("steady")
    f = {**(st.get("finish") or {}), **(req.get("finish") or {})}
    if on(f, q) and (f.get("grain") or f.get("bloom")):
        S["finish"] = {k: num(f.get(k), 0, 3, 0) for k in ("contrast", "saturation", "bloom", "grain", "grain_size") if k in f}
        stages.append("grain")
    if len(S["cuts"]) > 1:
        stages.append("join")
    S.update(stages=stages, out=[w, h], out_fps=fps, memory=mem, room=space, notes=[n for n in dict.fromkeys(notes) if n], total=round(sum(c["seconds"] for c in S["cuts"]), 2), said=said, want_loras=want_kinds(p, S), count=1)
    sec = getattr(kit, "speeds", {}).get("video/" + way) or r["sec"]
    S["seconds"] = round(sum(sec * (2 if S["cfg"] > 1 and sec == r["sec"] else 1) * S["steps"] * S["width"] * S["height"] / families.MP * c["length"] for c in S["cuts"] if not c["tool"]) + 150 * sum(bool(c["tool"]) for c in S["cuts"]) + 60 + (40 if S.get("still") else 0) + len(S["cuts"]) * 45 * sum(k in S for k in ("smooth", "enlarge", "steady", "finish")))
    return S


def _tool(c) -> str:
    t = str(c.get("tool") or "") if isinstance(c, dict) else ""
    return "" if t == "local" else t


def _known(mo, ca):
    for v, table, name in ((mo, video.MOTIONS, "움직임"), (ca, video.CAMERAS, "카메라")):
        if v and v not in table:
            raise ValueError(f"{name}에서 고를 수 있는 것: " + " · ".join(t[0] for t in table.values()))


def _cut_shot(c) -> dict:
    """컷 하나에 적은 구도 · 렌즈 · 빛."""
    return {k: str(c[k]) for k in ("framing", "facing", "angle", "lens", "light") if isinstance(c, dict) and str(c.get(k) or "") in shot.TABLES[k]}


def _price(kit, S):
    """바깥 도구로 만들 컷의 예상 크레딧. 이어 놓지 않은 도구면 까닭."""
    o = getattr(kit.studio, "outside", None)
    ids = {t["id"]: t["label"] for t in (o.tools() if o else [])}
    for c in S["cuts"]:
        if c["tool"] and c["tool"] not in ids:
            raise why.Why("engine", "그 바깥 도구는 아직 이어져 있지 않습니다", "설정의 「잇기」 에서 이으면 됩니다")
    S["credits"] = o.price([_out_cut(S, c) for c in S["cuts"] if c["tool"]])


def _out_cut(S, c) -> dict:
    """바깥 도구에게 넘기는 컷 하나."""
    return {"n": c["n"], "tool": c["tool"], "prompt": c["positive"], "seconds": c["seconds"], "ratio": S["shot"]["ratio"], "quality": S["quality"], "sound": c["sound"], "motion": c["motion"], "camera": c["camera"], "seed": c["seed"], "from_image": bool(S["image"] or S.get("still") or c["n"] > 1)}


def away(kit, p, req, q, said) -> dict:
    """모든 컷을 바깥 도구로 만드는 계획. 이 PC 의 영상 모델이 없어도 된다."""
    path = kit.file(req["image"]) if req.get("image") else ""
    if req.get("image") and not path:
        raise why.Why("file", "첫 사진을 찾을 수 없습니다", "사진을 다시 고르면 됩니다")
    ratio = (req.get("shot") or {}).get("ratio") or req.get("ratio") or (p.get("shot") or {}).get("ratio") or "9:16"
    a, b = shot.ratio_of(ratio)
    k = (1920 * 1080 / (a * b)) ** .5
    S = {"movie": True, "away": True, "row": {"kind": "", "fps": 24, "sound": True, "step": 16}, "way": "away", "family": "", "image": path, "end": "", "preset": p["id"], "preset_name": p["name"], "quality": q, "kind": p.get("kind") or "person", "shot": {"ratio": ratio}, "said": said, "loras": [], "parts": {}, "steps": 0, "cfg": 0, "sampler": "",
         "scheduler": "", "fps": 24, "out_fps": 24, "negative": "", "width": round(a * k / 2) * 2, "height": round(b * k / 2) * 2, "seed": int(req["seed"]) if str(req.get("seed") if req.get("seed") is not None else "").isdigit() else secrets.randbelow(1 << 31), "cuts": [], "join": req.get("join") if req.get("join") in ("last", "still") else p.get("join") or "last",
         "sound": True, "count": 1, "memory": {"peak": 0}, "room": room(kit), "want_loras": [], "notes": []}
    text = said
    for i, c in enumerate(req["cuts"][:24]):
        _known(c.get("motion"), c.get("camera"))
        t = str(c.get("text") or c.get("prompt") or "")
        pos = video.prompt(c.get("motion") or p.get("motion"), c.get("camera") or p.get("camera"), ". ".join(v for v in ("" if i == 0 and path else "; ".join(shot.words(_cut_shot(c), False)), text, t) if v), bool(path or i), p.get("look") or "")
        guard.texts(pos)
        S["cuts"].append({"n": i + 1, "of": i + 1, "seconds": num(c.get("seconds"), 1, 30, 5), "length": 0, "motion": c.get("motion"), "camera": c.get("camera"), "positive": pos, "said": t, "tool": _tool(c), "sound": c.get("sound") or "", "seed": S["seed"] + i, "from": S["join"] if i else "first", **_cut_shot(c)})
    _price(kit, S)
    names = {t["id"]: t["label"] for t in kit.studio.outside.tools()}
    S["model"] = {"key": "", "id": "", "title": " · ".join(dict.fromkeys(names[c["tool"]] for c in S["cuts"])), "size": 0, "path": "", "folder": "", "name": ""}
    S["stages"] = ["clip"] + (["join"] if len(S["cuts"]) > 1 else [])
    S.update(out=[S["width"], S["height"]], total=round(sum(c["seconds"] for c in S["cuts"]), 2), seconds=150 * len(S["cuts"]))
    return S


class _as(dict):
    """메모리를 가볍게 할 때 원래 계획(S)의 칸도 함께 바뀌게."""

    def __init__(self, S, row):
        super().__init__(S, row=row)
        self._s = S

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        if k != "row":
            self._s[k] = v


def json_words(c) -> str:
    return " ".join(str(c.get(k) or "") for k in ("text", "prompt")) if isinstance(c, dict) else str(c)


def has_image(kit) -> bool:
    return any(x["kind"] == "image" and families.ready(x["base"]) for x in kit.shelf())


def view(S) -> dict:
    """화면에 보일 어림."""
    out = {"width": S["out"][0], "height": S["out"][1], "base": [S["width"], S["height"]], "steps": S["steps"], "stages": [{"id": k, "label": STAGE[k]} for k in S["stages"]], "memory_gb": S["memory"]["peak"], "memory": {**S["memory"], **S["room"]}, "seconds": S["seconds"], "guess": True, "notes": S["notes"],
           "model": S["model"]["title"], "family": S["family"], "preset": S["preset"], "quality": S["quality"], "shot": S["shot"], "cfg": S["cfg"], "sampler": S["sampler"], "scheduler": S["scheduler"], "seed": S["seed"], "negative_used": bool(S["negative"]), "loras": [{k: x[k] for k in ("id", "name", "model", "clip", "kind")} for x in S["loras"]],
           "want_loras": S["want_loras"], "count": S["count"]}
    out.update(memory_total_gb=S["room"].get("total") or 0, credits=S.get("credits") or [])
    if S.get("guidance"):
        out["guidance"] = S["guidance"]
    if S.get("movie"):
        out.update(fps=S["out_fps"], total_seconds=S["total"], cuts=[{k: c[k] for k in ("n", "of", "seconds", "motion", "camera", "from", "seed", "tool")} for c in S["cuts"]], length=S["total"])
    return out
