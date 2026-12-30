# -*- coding: utf-8 -*-
"""촬영 설정 — 구도 · 방향 · 각도 · 렌즈 · 빛 · 비율. 고르거나 말로. 전신이면 신발까지 들어오게 거리·비율·말을 함께 바꾸고, 자세 그림도 여기서 그린다."""
from __future__ import annotations

import math
import re
import struct
import zlib

import conf

image_flow = conf.old("image_flow")

# 이름 → (화면 글, 문장으로 읽는 모델에게, 낱말로 읽는 모델에게)
FRAMING = {
    "full": ("전신", "Full-length shot from head to toe: the whole body and both shoes are inside the frame, with clear space above the head and below the soles. The camera stands about five metres away", "(full body:1.3), (shoes visible:1.2), standing, wide shot, whole figure, space around subject"),
    "knee": ("무릎 위", "Three-quarter length shot, framed from just above the knees to above the head, camera about three metres away", "cowboy shot, three-quarter length, from knees up"),
    "half": ("상반신", "Waist-up shot, both hands may be seen, camera about two metres away", "upper body, waist up"),
    "close": ("클로즈업", "Close-up of the face and shoulders", "close-up portrait, face and shoulders"),
    "detail": ("부분 확대", "Tight detail shot of the material and stitching, no face in the frame", "macro detail, close-up of fabric, no face"),
}
FACING = {"front": ("정면", "facing the camera", "facing viewer, front view"), "side": ("측면", "seen in profile from the side", "side view, profile"), "back": ("후면", "seen from behind, back to the camera", "from behind, back view"),
          "45": ("45도", "body turned forty-five degrees to the camera", "three-quarter view, body turned 45 degrees")}
ANGLE = {"eye": ("아이레벨", "camera at eye level", "eye level"), "low": ("로우앵글", "low camera at hip height looking slightly up, legs look long but true to life", "low angle"), "high": ("하이앵글", "camera above eye level looking down", "high angle")}
LENS = {
    "24": ("24mm", "24mm wide-angle lens, deep focus, the place around the subject is readable, gentle wide perspective", "24mm lens, wide angle, deep focus"),
    "35": ("35mm", "35mm lens, natural reportage perspective, background still readable", "35mm lens, natural perspective"),
    "50": ("50mm", "50mm lens, true-to-eye proportions, moderate depth of field", "50mm lens"),
    "85": ("85mm", "85mm portrait lens at f/2, soft falloff behind the subject, focus on the near eye", "85mm lens, f2, shallow depth of field, bokeh"),
    "135": ("135mm", "135mm telephoto lens at f/2.8, compressed background, creamy separation", "135mm lens, telephoto compression, bokeh"),
}
LIGHT = {
    "natural": ("자연광", "soft natural daylight from one side, believable shadows", "soft natural light, daylight"), "studio": ("스튜디오", "one large softbox as key light and a weak fill, seamless backdrop, gentle shadow edge", "studio lighting, softbox, seamless background"),
    "back": ("역광", "backlight from a low sun rimming hair and shoulders, face lit by bounce, slight veil of flare", "backlighting, rim light, lens flare"), "night": ("야간", "night, mixed street light and shop windows, high ISO, deep but open shadows", "night, street lights, high iso"),
    "cinema": ("시네마틱", "motivated cinematic light, a single practical source, soft contrast, controlled dark side", "cinematic lighting, motivated light, low key"),
}
RATIO = {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1), "4:5": (4, 5), "2:3": (2, 3), "3:2": (3, 2), "3:4": (3, 4), "21:9": (21, 9)}
TABLES = {"framing": FRAMING, "facing": FACING, "angle": ANGLE, "lens": LENS, "light": LIGHT}
LABEL = {"framing": "구도", "facing": "방향", "angle": "각도", "lens": "렌즈", "light": "빛", "ratio": "비율"}
BEST_RATIO = {"full": "9:16", "knee": "2:3", "half": "4:5", "close": "4:5", "detail": "1:1"}
BEST_LENS = {"full": "50", "knee": "50", "half": "85", "close": "85", "detail": "85"}

_KO = {
    "framing": (("full", r"전신|머리부터\s*(?:발|신발)|발끝까지|full[\s-]*(?:body|length)|head[\s-]*to[\s-]*toe"), ("knee", r"무릎\s*위|니샷|three[\s-]*quarter\s*length|cowboy\s*shot"), ("half", r"상반신|허리\s*위|바스트|waist[\s-]*up|upper\s*body"),
                ("close", r"클로즈\s*업|얼굴만|얼굴\s*(?:위주|크게)|close[\s-]*up"), ("detail", r"디테일\s*(?:컷|샷)|접사|원단\s*(?:확대|가까)|macro")),
    "facing": (("45", r"45\s*도|반측면|사선\s*(?:방향|으로)|45\s*degree"), ("side", r"측면|옆모습|옆에서|프로필\s*(?:샷|컷)|side\s*view|in\s*profile"), ("back", r"후면|뒷모습|뒤에서|등을?\s*돌|from\s*behind|back\s*view"), ("front", r"정면|앞모습|front\s*view|facing\s*(?:the\s*)?camera")),
    "angle": (("low", r"로우\s*앵글|아래에서|낮은\s*(?:각도|앵글)|low\s*angle"), ("high", r"하이\s*앵글|위에서\s*(?:내려|찍)|높은\s*(?:각도|앵글)|high\s*angle"), ("eye", r"아이\s*레벨|눈높이|eye[\s-]*level")),
    "lens": tuple((k, rf"(?<!\d){k}\s*(?:mm|밀리)") for k in LENS),
    "light": (("back", r"역광|back\s*lit|backlight"), ("night", r"야간|밤거리|한밤|네온|at\s*night"), ("studio", r"스튜디오|studio\s*light"), ("cinema", r"시네마틱|영화\s*(?:같|조명|처럼)|cinematic"), ("natural", r"자연광|햇살|햇빛|natural\s*light|daylight")),
}
_NO = r"(?:\s*(?:은|는|이|가|을|를|으로|로)?\s*(?:말고|빼고|아니|없이|금지|싫))"


def hear(text) -> dict:
    """말 → 촬영 설정. 분명히 들은 것만, 「말고」 가 붙은 것은 뺀다."""
    t, out = str(text or ""), {}
    for k, rows in _KO.items():
        for v, rx in rows:
            m = re.search("(?i)(?:" + rx + ")", t)
            if m and not re.match(_NO, t[m.end():]):
                out[k] = v
                break
    m = re.search(r"(?<!\d)(\d{1,2})\s*[:대]\s*(\d{1,2})(?!\d)", t)
    if m and int(m.group(1)) and int(m.group(2)) and 0.3 <= int(m.group(1)) / int(m.group(2)) <= 3.2:
        out["ratio"] = f"{int(m.group(1))}:{int(m.group(2))}"
    elif re.search(r"정사각", t):
        out["ratio"] = "1:1"
    elif image_flow.ratios_in(t)[1]:      # 미드폼용 · 숏폼용 · SNS용
        out["ratio"] = image_flow.ratios_in(t)[1][0]
    elif re.search(r"세로로|쇼츠|릴스|세로\s*(?:사진|화면|비율)", t):
        out["ratio"] = "9:16"
    elif re.search(r"가로로|와이드\s*화면|가로\s*(?:사진|화면|비율)", t):
        out["ratio"] = "16:9"
    if re.search(r"(?i)빨리|시안|초안|대충|(?<![a-z])fast(?![a-z])", t):
        out["quality"] = "fast"
    elif re.search(r"(?i)납품|최고\s*(?:품질|화질)|마스터|상업용|(?<![a-z])master(?![a-z])", t):
        out["quality"] = "master"
    return out


def ratio_of(v):
    if v in RATIO:
        return RATIO[v]
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[:x×/]\s*(\d+(?:\.\d+)?)\s*", str(v or ""))
    a = (float(m.group(1)), float(m.group(2))) if m else (0, 0)
    if not (a[0] and a[1] and 0.25 <= a[0] / a[1] <= 4):
        raise ValueError("비율은 9:16 꼴로 1:4 에서 4:1 사이로 적으면 됩니다")
    return a


def settle(preset: dict, chosen: dict, heard: dict) -> dict:
    """프리셋 → 말 → 고른 것 차례로 덮는다. 구도를 바꿨는데 비율·렌즈를 따로 말하지 않았으면 그 구도에 맞는 것으로."""
    out = {k: v for k, v in (preset or {}).items() if v}
    new = {k: v for k, v in {**heard, **{k: v for k, v in (chosen or {}).items() if v not in ("", None)}}.items() if k in TABLES or k == "ratio"}
    for k, v in new.items():
        if k in TABLES and str(v) not in TABLES[k]:
            raise ValueError(f"{LABEL[k]}에서 고를 수 있는 것: " + " · ".join(x[0] for x in TABLES[k].values()))
    if new.get("framing") and new["framing"] != out.get("framing"):
        for k, best in (("ratio", BEST_RATIO), ("lens", BEST_LENS)):
            if k not in new:
                out[k] = best[new["framing"]]
    out.update({k: str(v) for k, v in new.items()})
    out.setdefault("ratio", BEST_RATIO.get(out.get("framing"), "4:5"))
    ratio_of(out["ratio"])
    return out


def full_ratio(r):
    """전신인데 가로로 넓으면 사람이 작아지고, 정사각이면 신발이 잘리기 쉽다 — 알려 줄 말."""
    return "" if r[0] / r[1] <= 0.8 else "전신에는 세로 비율(9:16 · 2:3)이 맞습니다. 이 비율이면 사람이 작게 나옵니다"


def words(shot, tags: bool) -> list:
    """모델에게 줄 촬영 말. 구도가 맨 앞(전신이 얼굴로 좁아지지 않게)."""
    i = 2 if tags else 1
    return [TABLES[k][shot[k]][i] for k in ("framing", "facing", "angle", "lens", "light") if shot.get(k) in TABLES[k]]


# ---------------------------------------------------------------- 자세 그림(OpenPose 꼴) — 전신이 프레임에 다 들어오게 뼈대를 직접 그린다
_LIMB = ((1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10), (1, 11), (11, 12), (12, 13), (1, 0), (0, 14), (14, 16), (0, 15), (15, 17))
_RGB = ((255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0), (0, 255, 0), (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255), (0, 0, 255), (85, 0, 255), (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85))
# 몸 길이를 1 로 본 관절 자리(가운데 = 0, 아래로 +). 머리 끝 0 · 발목 0.95 → 7.7등신 안팎
_BODY = {0: (0, .075), 1: (0, .175), 2: (-.115, .18), 3: (-.15, .33), 4: (-.155, .465), 5: (.115, .18), 6: (.15, .33), 7: (.155, .465), 8: (-.07, .47), 9: (-.075, .70), 10: (-.08, .925), 11: (.07, .47), 12: (.075, .70), 13: (.08, .925), 14: (-.018, .06), 15: (.018, .06), 16: (-.042, .07), 17: (.042, .07)}


def stance(framing, facing, walk=False) -> dict:
    p = dict(_BODY)
    if walk:      # 한 발 앞으로
        p.update({9: (-.055, .695), 10: (-.02, .93), 12: (.085, .69), 13: (.10, .86), 3: (-.16, .32), 4: (-.12, .45), 6: (.15, .33), 7: (.19, .46)})
    k = {"45": .72, "side": .22}.get(facing, 1.0)
    out = {i: (x * k, y) for i, (x, y) in p.items()}
    if facing == "back":
        out = {i: (-x, y) for i, (x, y) in out.items() if i not in (0, 14, 15)}
    elif facing == "side":
        out = {i: (x + (.03 if i in (0, 14, 15) else 0), y) for i, (x, y) in out.items() if i not in (15, 17)}
    elif facing == "45":
        out.pop(17, None)
    return out


def skeleton(w, h, shot, walk=False) -> bytes:
    """자세 그림 PNG. 전신: 머리 위 6% · 신발 아래 6% 를 비운다."""
    k = 512 / max(w, h)
    W, H = max(64, int(w * k)), max(64, int(h * k))
    f = shot.get("framing") or "full"
    top, tall = {"full": (.06, .88), "knee": (.07, 1.32), "half": (.08, 1.9), "close": (.12, 3.4)}.get(f, (.06, .88))
    tall = min(tall, .88 * W / H / .36) if f == "full" else tall      # 좁은 화면에서 팔이 잘리지 않게
    px = {i: (W / 2 + x * tall * H, (top + y * tall) * H) for i, (x, y) in stance(f, shot.get("facing") or "front", walk).items()}
    buf = bytearray(W * H * 3)

    def dot(x, y, c, r):
        for yy in range(max(0, int(y - r)), min(H, int(y + r) + 1)):
            for xx in range(max(0, int(x - r)), min(W, int(x + r) + 1)):
                if (xx - x) ** 2 + (yy - y) ** 2 <= r * r:
                    i = (yy * W + xx) * 3
                    buf[i:i + 3] = bytes(c)
    for n, (a, b) in enumerate(_LIMB):
        if a in px and b in px:
            (x0, y0), (x1, y1) = px[a], px[b]
            m = max(1, int(math.hypot(x1 - x0, y1 - y0) / 1.5))
            for j in range(m + 1):
                dot(x0 + (x1 - x0) * j / m, y0 + (y1 - y0) * j / m, [int(v * .6) for v in _RGB[n]], 2.6)
    for i, (x, y) in px.items():
        dot(x, y, _RGB[i], 3.2)
    raw = b"".join(b"\0" + bytes(buf[y * W * 3:(y + 1) * W * 3]) for y in range(H))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))      # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def cropped(shot, faces, w, h, eye=None) -> str:
    """만든 그림이 말한 구도인가. faces = 찾은 얼굴 자리, eye = 보는 두뇌의 답({"head","feet","only_face"}). 어긋나면 까닭, 맞거나 모르면 빈 글."""
    f = shot.get("framing")
    if f not in ("full", "knee"):
        return ""
    e = eye or {}
    if e.get("only_face") is True:
        return "얼굴만 크게 나왔습니다"
    if f == "full" and (e.get("feet") is False or e.get("head") is False):
        return "신발이 잘렸습니다" if e.get("feet") is False else "머리가 잘렸습니다"
    big = max((b[3] for b in faces or []), default=0) / max(1, h)
    if big > (.19 if f == "full" else .28):      # 서 있는 전신이면 얼굴 높이는 화면의 1/8 안팎
        return "얼굴이 너무 크게 나왔습니다"
    return ""


def proportions(faces, h, shot) -> float | None:
    """전신일 때 얼굴 높이로 본 등신 어림(얼굴 상자 → 머리 높이 1.35배, 몸은 화면의 88%)."""
    if shot.get("framing") != "full" or len(faces or []) != 1 or not faces[0][3]:
        return None
    return round(.88 * h / (faces[0][3] * 1.35), 1)
