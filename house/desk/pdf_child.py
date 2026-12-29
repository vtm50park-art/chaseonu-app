# -*- coding: utf-8 -*-
"""PDF 한 권을 읽는 자식 프로그램. 깨진 PDF 가 이 프로그램을 넘어뜨려도 집은 그대로 있다.

python pdf_child.py text <파일> [처음 끝]         쪽마다 한 줄 JSON {n, of, text, pics, w, h}
python pdf_child.py png <파일> <폴더> <너비> 쪽…   쪽을 그림으로. 한 줄 JSON {n, png}
pypdfium2 5.x (Apache-2.0 / BSD-3-Clause, PDFium 은 BSD-3-Clause).
"""
import json
import os
import re
import struct
import sys
import zlib


def put(o):
    sys.stdout.buffer.write((json.dumps(o, ensure_ascii=False) + "\n").encode("utf-8", "replace"))
    sys.stdout.buffer.flush()


def png(w, h, rows) -> bytes:
    def part(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows), 3)) + part(b"IEND", b"")


def layout(tp) -> str:
    """글 조각의 자리로 줄과 표를 되살린다. 표 = 넓게 벌어진 칸이 둘 넘는 줄이 두 줄 넘게 이어지는 곳. 표가 아니면 PDF 가 준 차례 그대로."""
    plain = tp.get_text_bounded().replace("\r\n", "\n").replace("\ufffe", "").replace("\x00", "")
    n = tp.count_rects()
    if not 6 <= n <= 4000:
        return plain
    bits = []
    for i in range(n):
        x0, y0, x1, y1 = tp.get_rect(i)
        t = tp.get_text_bounded(x0, y0, x1, y1).strip()
        if t:
            bits.append((x0, (y0 + y1) / 2, x1, max(4.0, y1 - y0), re.sub(r"\s+", " ", t)))
    bits.sort(key=lambda b: (-b[1], b[0]))
    rows = []
    for b in bits:
        if rows and abs(rows[-1][0][1] - b[1]) < 0.55 * max(b[3], rows[-1][0][3]):
            rows[-1].append(b)
        else:
            rows.append([b])
    cells = []
    for r in rows:
        r.sort()
        c = [[r[0][0], r[0][2], r[0][4]]]
        for b in r[1:]:
            if b[0] - c[-1][1] > 1.1 * b[3]:
                c.append([b[0], b[2], b[4]])
            else:
                c[-1][1], c[-1][2] = b[2], c[-1][2] + (" " if b[0] - c[-1][1] > 0.15 * b[3] else "") + b[4]
        cells.append(c)
    out, i = [], 0
    while i < len(cells):
        j = i
        while j < len(cells) and len(cells[j]) >= 2 and (j == i or sum(any(abs(a[0] - b[0]) < 14 or abs(a[1] - b[1]) < 14 for b in cells[i]) for a in cells[j]) >= 2):
            j += 1
        if j - i >= 2 and any(len(c) >= 3 for c in cells[i:j]) or j - i >= 3:
            out.append(cells[i:j])
            i = j
        else:
            i += 1
    if not out:
        return plain
    # 단이 둘인 책을 표로 잘못 읽지 않게: 칸의 글이 길면 표가 아니다
    good = [t for t in out if sum(len(c[2]) for r in t for c in r) / sum(len(r) for r in t) < (24 if any(len(r) > 2 for r in t) else 12)]
    if not good:
        return plain
    return plain + "".join("\n[표]\n" + "\n".join(" | ".join(c[2] for c in r) for r in t) for t in good)


def main():
    what, path = sys.argv[1], sys.argv[2]
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
    except ImportError:
        put({"error": "none"})
        return
    try:
        d = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        put({"error": "password" if "assword" in str(e) else "broken"})
        return
    of = len(d)
    if what == "text":
        a, b = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (1, of)
        for n in range(max(1, a), min(of, b) + 1):
            try:
                p = d[n - 1]
                w, h = p.get_size()
                tp, big = p.get_textpage(), 0.0
                t = layout(tp)
                for o in p.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
                    x0, y0, x1, y1 = o.get_bounds() if hasattr(o, "get_bounds") else o.get_pos()
                    big = max(big, abs((x1 - x0) * (y1 - y0)) / max(1.0, w * h))
                put({"n": n, "of": of, "text": t, "pics": round(big, 3), "w": round(w), "h": round(h)})
                tp.close()
                p.close()
            except Exception:  # noqa — 한 쪽이 깨져도 나머지는 읽는다
                put({"n": n, "of": of, "text": "", "pics": 1, "w": 0, "h": 0})
        return
    folder, width = sys.argv[3], int(sys.argv[4])
    for n in map(int, sys.argv[5:]):
        try:
            p = d[n - 1]
            w, h = p.get_size()
            m = p.render(scale=min(width / max(1.0, w), 6000 / max(1.0, h)), rev_byteorder=True, prefer_bgrx=False)
            buf, k = bytes(m.buffer), m.n_channels
            if k == 1:
                rows = [bytes(x for v in buf[y * m.stride:y * m.stride + m.width] for x in (v, v, v)) for y in range(m.height)]
            elif k == 4:
                rows = []
                for y in range(m.height):
                    r = buf[y * m.stride:y * m.stride + m.width * 4]
                    o = bytearray(m.width * 3)
                    o[0::3], o[1::3], o[2::3] = r[0::4], r[1::4], r[2::4]
                    rows.append(bytes(o))
            else:
                rows = [buf[y * m.stride:y * m.stride + m.width * 3] for y in range(m.height)]
            f = os.path.join(folder, f"p{n}.png")
            with open(f, "wb") as o:
                o.write(png(m.width, m.height, rows))
            put({"n": n, "png": f})
            m.close()
            p.close()
        except Exception:  # noqa
            put({"n": n, "png": ""})


if __name__ == "__main__":
    main()
