# -*- coding: utf-8 -*-
"""화면 글: 한 줄에 맞춤 · 얼굴 피하는 자리 · 자막 파일(ASS). 글꼴은 bench/fonts/BenchGothic.ttf(집 화면의 프리텐다드를 한 파일로 합친 것, SIL OFL)."""
from __future__ import annotations

import os
import re
import struct

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
FONT, FAMILY = os.path.join(FONT_DIR, "BenchGothic.ttf"), "Bench Gothic"
WIDE = 0.88      # 화면 너비에서 글이 쓰는 몫
STYLES = {      # 크기 = 짧은 변에 대한 글자 크기, 테두리도 같은 자
    "자막": dict(size=0.058, line=0.0052, shadow=0.0016, color="FFFFFF", edge="101010", spots=("bottom", "lower", "top")),
    "제목": dict(size=0.115, line=0.006, shadow=0.004, color="FFFFFF", edge="101010", spots=("top", "lower", "bottom")),
    "강조": dict(size=0.084, line=0.0068, shadow=0.002, color="FFE14A", edge="101010", spots=("lower", "bottom", "top")),
    "작게": dict(size=0.036, line=0.003, shadow=0.001, color="F2F2F2", edge="101010", spots=("bottom", "top", "lower")),
}
SPOTS = {"bottom": 0.80, "lower": 0.66, "top": 0.15, "center": 0.50}      # 글 가운데가 놓이는 높이


class Font:
    """글자 너비만 읽는다(cmap · hmtx)."""

    def __init__(self, path=FONT):
        with open(path, "rb") as f:
            b = f.read()
        n = struct.unpack(">H", b[4:6])[0]
        t = {b[12 + 16 * i:16 + 16 * i].decode("latin1"): struct.unpack(">II", b[20 + 16 * i:28 + 16 * i]) for i in range(n)}
        head, hhea, os2 = (t[k][0] for k in ("head", "hhea", "OS/2"))
        self.upem = struct.unpack(">H", b[head + 18:head + 20])[0]
        count = struct.unpack(">H", b[hhea + 34:hhea + 36])[0]
        up, down = struct.unpack(">HH", b[os2 + 74:os2 + 78])
        self.line = (up + down) / self.upem      # ASS 글자 크기는 줄 높이라 이만큼 곱해 준다
        self.adv = struct.unpack(f">{count * 2}H", b[t["hmtx"][0]:t["hmtx"][0] + 4 * count])[::2]
        self.map = {}
        c = t["cmap"][0]
        for i in range(struct.unpack(">H", b[c + 2:c + 4])[0]):
            o = c + struct.unpack(">I", b[c + 8 + 8 * i:c + 12 + 8 * i])[0]
            fmt = struct.unpack(">H", b[o:o + 2])[0]
            if fmt == 12:
                for k in range(struct.unpack(">I", b[o + 12:o + 16])[0]):
                    a, z, g = struct.unpack(">III", b[o + 16 + 12 * k:o + 28 + 12 * k])
                    self.map.update(zip(range(a, z + 1), range(g, g + z - a + 1)))
            elif fmt == 4:
                s = struct.unpack(">H", b[o + 6:o + 8])[0] // 2
                g4 = lambda at: struct.unpack(f">{s}H", b[o + at:o + at + 2 * s])      # noqa: E731
                ends, starts, deltas, offs = g4(14), g4(16 + 2 * s), g4(16 + 4 * s), g4(16 + 6 * s)
                for k in range(s):
                    for ch in range(starts[k], min(ends[k], 0xFFFE) + 1):
                        if offs[k]:
                            at = o + 16 + 6 * s + 2 * k + offs[k] + 2 * (ch - starts[k])
                            g = struct.unpack(">H", b[at:at + 2])[0]
                            g = (g + deltas[k]) & 0xFFFF if g else 0
                        else:
                            g = (ch + deltas[k]) & 0xFFFF
                        if g:
                            self.map.setdefault(ch, g)

    def width(self, text) -> float:
        """글자 크기 1 일 때의 너비."""
        w = 0
        for ch in text:
            g = self.map.get(ord(ch))
            w += self.adv[min(g, len(self.adv) - 1)] if g is not None else self.upem
        return w / self.upem


_font = None


def font() -> Font:
    global _font
    _font = _font or Font()
    return _font


def clean(t) -> str:
    return re.sub(r"\s+", " ", str(t or "")).strip()


def halves(t) -> tuple:
    """가운데에 가장 가까운 끊을 자리(문장부호 뒤가 먼저, 다음은 띄어쓰기)에서 둘로."""
    f, whole = font(), font().width(t)
    best = min(((abs(f.width(t[:m.start()]) - whole / 2) - (whole * 0.12 if re.search(r"[,.!?…]$", t[:m.start()]) else 0), m.start()) for m in re.finditer(r" ", t)), default=None)
    i = best[1] if best else max(1, len(t) // 2)
    return t[:i].strip(), t[i:].strip()


def one_line(text, base, room) -> list:
    """[(글, 글자 크기)]. 한 줄에 들게 줄이고, 원래 크기의 7할 아래로 내려가야 하면 차례로 보일 토막으로 나눈다."""
    t = clean(text)
    if not t:
        return []
    size = min(base, room / max(0.01, font().width(t)))
    if size >= base * 0.7 or len(t) < 4:
        return [(t, size)]
    a, b = halves(t)
    return one_line(a, base, room) + one_line(b, base, room)


def pieces(clip, w, h) -> list:
    """글 클립 하나 → [{at, len, text, size}]. 토막마다 글자 수만큼 시간을 나눠 갖는다."""
    st = STYLES.get(clip.get("style"), STYLES["자막"])
    rows = one_line(clip["text"], st["size"] * min(w, h) * float(clip.get("scale") or 1), w * WIDE)
    total, at, out = sum(max(2, len(t)) for t, _s in rows) or 1, float(clip["at"]), []
    small = min((s for _t, s in rows), default=0)      # 한 말의 토막들은 크기가 같아야 보기 편하다
    for t, _s in rows:
        n = float(clip["len"]) * max(2, len(t)) / total
        out.append({"at": at, "len": n, "text": t, "size": small})
        at += n
    return out


# ---------------------------------------------------------------- 얼굴 피하는 자리
def busy(rgb, w, h, box) -> float:
    """작은 장면(rgb24)에서 칸 안의 살빛과 어수선함. 0 = 비어 있음."""
    x0, x1, y0, y1 = int(box[0] * w), int(box[1] * w), int(box[2] * h), int(box[3] * h)
    skin = edge = n = 0
    for y in range(max(0, y0), min(h, y1)):
        last = None
        for x in range(max(0, x0), min(w, x1)):
            i = 3 * (y * w + x)
            r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            cb, cr = 128 + 0.564 * (b - lum), 128 + 0.713 * (r - lum)
            skin += lum > 45 and 80 <= cb <= 128 and 136 <= cr <= 175
            if last is not None:
                edge += abs(lum - last)
            last = lum
            n += 1
    return 0.0 if not n else 3.0 * skin / n + edge / n / 60


def spot(frames, w, h, height, order, last="") -> str:
    """frames: 이 글이 떠 있는 동안의 작은 장면들. 앞 글과 같은 자리면 조금 봐준다(자막이 튀지 않게)."""
    if not frames:
        return order[0]
    best = None
    for k, name in enumerate(order):
        y = SPOTS[name]
        s = max(busy(f, w, h, (0.12, 0.88, y - height / 2 - 0.01, y + height / 2 + 0.01)) for f in frames)
        s += 0.12 * k - (0.15 if name == last else 0)
        if best is None or s < best[0]:
            best = (s, name)
    return best[1]


# ---------------------------------------------------------------- 자막 파일
def _t(s) -> str:
    c = max(0, round(s * 100))
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def _bgr(hexa) -> str:
    v = re.sub(r"[^0-9A-Fa-f]", "", str(hexa or "")).upper()
    v = v if len(v) == 6 else "FFFFFF"
    return f"&H{v[4:6]}{v[2:4]}{v[0:2]}&"


def ass(rows, w, h) -> str:
    """rows: [{at, len, text, size, style, color, x, y}] x·y 는 0~1(글 가운데)."""
    out = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "", "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
           f"Style: D,{FAMILY},40,&H00FFFFFF,&H00FFFFFF,&H00101010,&H78000000,0,0,0,0,100,100,0,0,1,2,1,5,0,0,0,1", "", "[Events]",
           "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    unit = min(w, h)
    for r in rows:
        st = STYLES.get(r.get("style"), STYLES["자막"])
        body = r["text"].replace("\\", "＼").replace("{", "｛").replace("}", "｝")
        fade = min(120, int(r["len"] * 250))
        tag = (f"{{\\an5\\pos({r['x'] * w:.1f},{r['y'] * h:.1f})\\fs{r['size'] * font().line:.2f}\\bord{st['line'] * unit:.2f}\\shad{st['shadow'] * unit:.2f}"
               f"\\1c{_bgr(r.get('color') or st['color'])}\\3c{_bgr(st['edge'])}\\fad({fade},{fade})}}")
        out.append(f"Dialogue: 0,{_t(r['at'])},{_t(r['at'] + r['len'])},D,,0,0,0,,{tag}{body}")
    return "\n".join(out) + "\n"
