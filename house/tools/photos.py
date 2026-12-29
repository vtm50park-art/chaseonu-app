#!/usr/bin/env python3
"""실사 사진을 화면에 쓸 작은 벌로 줄인다. 원본은 저장소에 넣지 않는다.

  python3 house/tools/photos.py <원본 폴더>            이름_w.png(가로) · 이름_m.jpg(세로) 를 모두
  python3 house/tools/photos.py <원본 폴더> --only lobby

만드는 것: house/static/photos/<이름>_<w|m>_<폭>.<지문>.avif|webp 와 목록 photos.js
목록에는 비율·폭·지문과 1KB 안의 흐린 미리 그림이 들어간다. PIL 과 ffmpeg(libsvtav1)를 쓴다."""
import base64, hashlib, io, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "static", "photos")
WIDTHS = {"w": (640, 1080, 1672), "m": (640, 1080)}      # 원본보다 크게는 만들지 않는다
# 첫 화면 기준: PC 는 250KB, 휴대폰은 120KB 를 넘지 않게 질을 낮춰 간다.
CAP = {("w", 640): 45, ("w", 1080): 110, ("w", 1672): 230, ("m", 640): 55, ("m", 1080): 115}
HEAD = "// house/tools/photos.py 가 쓴다. 손으로 고치지 않는다.\nwindow.HOUSE_PHOTOS = "


def bake(im, fmt, q):
    """AVIF 는 10비트로 굽고 옅은 필름 결을 얹는다(어두운 벽에 띠가 지지 않게. 결은 받은 쪽에서 그려져 무게가 거의 늘지 않는다)."""
    b = io.BytesIO()
    if fmt == "webp":
        im.save(b, "WEBP", quality=q, method=6)
        return b.getvalue()
    with tempfile.TemporaryDirectory() as d:
        a, z = os.path.join(d, "a.png"), os.path.join(d, "z.avif")
        im.crop((0, 0, im.width // 2 * 2, im.height // 2 * 2)).save(a)
        go = [shutil.which("ffmpeg") or "ffmpeg", "-loglevel", "error", "-i", a, "-vf", "scale=out_color_matrix=bt709:out_range=pc,format=yuv420p10le", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "iec61966-2-1", "-color_range", "pc", "-frames:v", "1"]
        subprocess.run(go + ["-c:v", "libsvtav1", "-preset", "3", "-crf", str(int(66 - q * .62)), "-svtav1-params", "tune=0:film-grain=5:film-grain-denoise=0", z], check=True, env=dict(os.environ, SVT_LOG="1"))
        return open(z, "rb").read()


def under(im, fmt, cap):
    qs = (80, 73, 66, 60, 54, 48, 42, 36, 30) if fmt == "avif" else (82, 76, 70, 62, 54, 46, 38)
    for q in qs:
        b = bake(im, fmt, q)
        if len(b) <= cap * 1024 * (1 if fmt == "avif" else 1.45):
            break
    return b, q


def main():
    from PIL import Image, ImageOps
    src = next((a for a in sys.argv[1:] if not a.startswith("--")), "")
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else ""
    if not os.path.isdir(src):
        sys.exit(__doc__)
    os.makedirs(OUT, exist_ok=True)
    book = os.path.join(OUT, "photos.js")
    had = json.loads(open(book, encoding="utf-8").read().split("= ", 1)[1].rstrip(";\n")) if os.path.exists(book) else {}
    for f in sorted(os.listdir(src)):
        m = re.fullmatch(r"([a-z][a-z0-9\-]*)_([wm])\.(png|jpe?g|webp|avif|tiff?)", f, re.I)
        if not m or (only and m.group(1) != only):
            continue
        name, side = m.group(1), m.group(2)
        im = ImageOps.exif_transpose(Image.open(os.path.join(src, f))).convert("RGB")
        ws = [w for w in WIDTHS[side] if w < im.width * .97][:4]
        ws.append(min(im.width, next((w for w in WIDTHS[side] if w not in ws), im.width)))
        row, new = {"r": round(im.width / im.height, 4), "s": {}}, set()
        for w in ws:
            k = im if w == im.width else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
            cap = CAP[(side, min((x for x in WIDTHS[side] if x >= w), default=WIDTHS[side][-1]))]
            for fmt in ("avif", "webp"):
                b, q = under(k, fmt, cap)
                h = "a" + hashlib.sha256(b).hexdigest()[:7]      # 글자가 하나는 들어야 서버가 지문으로 알아본다
                n = f"{name}_{side}_{w}.{h}.{fmt}"
                open(os.path.join(OUT, n), "wb").write(b)
                new.add(n)
                row["s"].setdefault(str(w), {})[fmt] = h
                print(f"{n}  {len(b) // 1024} KB  질 {q}")
        tiny = im.copy()
        tiny.thumbnail((32, 32), Image.LANCZOS)
        row["b"] = "data:image/webp;base64," + base64.b64encode(bake(tiny, "webp", 40)).decode()
        for old in os.listdir(OUT):      # 앞서 구운 같은 자리의 옛 그림만 치운다
            if old.startswith(f"{name}_{side}_") and old not in new:
                os.remove(os.path.join(OUT, old))
        had.setdefault(name, {})[side] = row
    open(book, "w", encoding="utf-8").write(HEAD + json.dumps(had, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"목록 {len(had)}곳 · {os.path.getsize(book) // 1024} KB")


if __name__ == "__main__":
    main()
