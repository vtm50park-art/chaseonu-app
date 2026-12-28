#!/usr/bin/env python3
"""앱 아이콘을 직접 그려 static/icons/ 에 만든다(개발용, 한 번만). Pillow + 프리텐다드 TTF 필요.
사용: python scripts/make_icons.py <PretendardVariable.ttf 경로>
      python scripts/make_icons.py --splash   (아이폰 시작 화면: 원본 face-512.png 를 확대 없이 원에 넣어 다시 굽는다)
어두운 바탕 + 은은한 금빛 테두리 + 「차」 한 글자. 글자는 가운데 안전 영역 안에 두어 마스크(동그라미)에도 잘리지 않는다."""
import hashlib
import re
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "static" / "icons"
BG_TOP, BG_BOT = (34, 41, 50), (16, 19, 23)
GOLD = (200, 171, 116)


def draw(size, font_path, maskable=False):
    S = size * 4  # 크게 그린 뒤 줄여 가장자리를 부드럽게
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        gd.line([(0, y), (S, y)], fill=tuple(int(BG_TOP[i] * (1 - t) + BG_BOT[i] * t) for i in range(3)) + (255,))
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    if maskable:
        md.rectangle([0, 0, S, S], fill=255)
    else:
        md.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=255)
    im.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(im)
    inset = int(S * (0.16 if maskable else 0.06))
    if not maskable:
        ov = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(ov).rounded_rectangle([inset, inset, S - 1 - inset, S - 1 - inset], radius=int(S * 0.17),
                                             outline=GOLD + (70,), width=max(2, S // 110))
        im = Image.alpha_composite(im, ov)
        d = ImageDraw.Draw(im)
    fs = int(S * (0.40 if maskable else 0.52))
    font = ImageFont.truetype(font_path, fs)
    try:
        font.set_variation_by_axes([700])
    except Exception:
        pass
    text = "차"
    bbox = d.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((S - w) / 2 - bbox[0], (S - h) / 2 - bbox[1]), text, font=font, fill=GOLD + (255,))
    return im.resize((size, size), Image.LANCZOS)


# 아이폰 시작 화면(apple-touch-startup-image). 화면의 .splash-face 와 같은 자리:
# 지름 104 CSS px · 가운데 정렬에서 margin-top -16vh → 원 중심 y = H/2 - 8vh. 바탕 = --bg #0B0F17.
SPLASH_BG = (11, 15, 23)
SPLASHES = [(750, 1334, 2), (1170, 2532, 3), (1179, 2556, 3), (1290, 2796, 3)]


def draw_splash(w, h, dpr, face):
    im = Image.new("RGB", (w, h), SPLASH_BG)
    d = round(104 * dpr)
    cx, cy = w / 2, h / 2 - 0.08 * h
    ss = 4  # 원 가장자리를 부드럽게: 크게 그린 마스크를 줄인다
    mask = Image.new("L", (d * ss, d * ss), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, d * ss - 1, d * ss - 1], fill=255)
    mask = mask.resize((d, d), Image.LANCZOS)
    # 원본 사진 그대로(확대·자르기 없음) 원 크기로만 줄인다
    im.paste(face.convert("RGB").resize((d, d), Image.LANCZOS), (round(cx - d / 2), round(cy - d / 2)), mask)
    return im


def splash():
    face = Image.open(OUT / "face-512.png")
    index = OUT.parent / "index.html"
    html = index.read_text(encoding="utf-8")
    for w, h, dpr in SPLASHES:
        im = draw_splash(w, h, dpr, face)
        tmp = OUT / f"_splash-{w}x{h}.png"
        im.save(tmp, optimize=True)
        tag = hashlib.sha256(tmp.read_bytes()).hexdigest()[:8]   # 내용 해시 이름(30일 캐시라 내용이 바뀌면 이름도 바뀜)
        name = f"splash-{w}x{h}-{tag}.png"
        tmp.replace(OUT / name)
        html = re.sub(rf"/icons/splash-{w}x{h}(-[0-9a-f]{{8}})?\.png", f"/icons/{name}", html)
        print("splash", name)
    index.write_text(html, encoding="utf-8")


def main():
    if sys.argv[1:] == ["--splash"]:
        # 5판부터 아이폰 시작 그림은 「앱 여는 장면」 첫 컷 — scripts/make_launch_art.js 가 굽는다(얼굴만 크게 나오던 옛 그림으로 되돌리지 않게)
        sys.exit("아이폰 시작 그림은 이제 node scripts/make_launch_art.js 로 굽습니다")
    fp = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    for s in (32, 180, 192, 512):
        draw(s, fp).save(OUT / f"icon-{s}.png", optimize=True)
    draw(512, fp, maskable=True).save(OUT / "icon-maskable-512.png", optimize=True)
    print("ok", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
