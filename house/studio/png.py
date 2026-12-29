# -*- coding: utf-8 -*-
"""PNG 를 표준 라이브러리로 읽어 본다 — 크기, 밝기 칸, 가림 자리, 전후 견주기, 같은 그림인지."""
from __future__ import annotations

import hashlib
import struct
import zlib

SIG = b"\x89PNG\r\n\x1a\n"


def chunks(b):
    at = 8
    while at + 12 <= len(b):
        n, t = struct.unpack(">I4s", b[at:at + 8])
        yield t, b[at + 8:at + 8 + n], b[at:at + 12 + n]
        at += 12 + n


def size(b) -> tuple:
    return struct.unpack(">II", b[16:24]) if b[:8] == SIG else (0, 0)


def clean(b) -> bytes:
    """그림에 딸린 글(작업 틀 · 프롬프트)을 뺀 깨끗한 파일. 만든 기록은 집이 따로 간직한다."""
    if b[:8] != SIG:
        return b
    return SIG + b"".join(raw for t, _d, raw in chunks(b) if t not in (b"tEXt", b"iTXt", b"zTXt", b"eXIf"))


def mark(b) -> str:
    """같은 그림이면 같은 지문."""
    return hashlib.sha256(clean(b)).hexdigest()


def gray(b) -> tuple:
    """(가로, 세로, 줄마다 밝기 bytearray). 8비트 · 겹쳐 읽기 없는 PNG 만."""
    w, h, depth, kind, _c, _f, lace = struct.unpack(">IIBBBBB", b[16:29])
    if depth != 8 or lace or kind not in (0, 2, 4, 6):
        raise ValueError("png")
    n = {0: 1, 2: 3, 4: 2, 6: 4}[kind]
    raw, st = zlib.decompress(b"".join(d for t, d, _r in chunks(b) if t == b"IDAT")), w * n
    prev, rows = bytearray(st), []
    for y in range(h):
        f, cur = raw[y * (st + 1)], bytearray(raw[y * (st + 1) + 1:(y + 1) * (st + 1)])
        if f == 1:
            for i in range(n, st):
                cur[i] = (cur[i] + cur[i - n]) & 255
        elif f == 2:
            for i in range(st):
                cur[i] = (cur[i] + prev[i]) & 255
        elif f == 3:
            for i in range(st):
                cur[i] = (cur[i] + ((cur[i - n] if i >= n else 0) + prev[i] >> 1)) & 255
        elif f == 4:
            for i in range(st):
                a, u, c = cur[i - n] if i >= n else 0, prev[i], prev[i - n] if i >= n else 0
                p = a + u - c
                pa, pb, pc = abs(p - a), abs(p - u), abs(p - c)
                cur[i] = (cur[i] + (a if pa <= pb and pa <= pc else u if pb <= pc else c)) & 255
        rows.append(cur if n == 1 else bytearray(cur[::n]) if n == 2 else bytearray((cur[i] * 77 + cur[i + 1] * 150 + cur[i + 2] * 29) >> 8 for i in range(0, st, n)))
        prev = cur
    return w, h, rows


def edges(rows) -> float:
    """잔결의 세기: 이웃과의 차이(라플라시안)의 평균. 매끈하게 밀리면 떨어지고, 과하게 또렷하면 오른다."""
    s = c = 0
    for y in range(1, len(rows) - 1):
        a, r, d = rows[y - 1], rows[y], rows[y + 1]
        for x in range(1, len(r) - 1):
            s += abs(4 * r[x] - r[x - 1] - r[x + 1] - a[x] - d[x])
            c += 1
    return s / max(1, c)


def compare(before: bytes, after: bytes) -> dict:
    """고치기 전후: diff = 평균 밝기 차(0~1) · same = 큰 생김새가 얼마나 같은가(-1~1) · texture = 잔결 비율(후/전)."""
    w, h, a = gray(before)
    w2, h2, b = gray(after)
    if (w, h) != (w2, h2):
        raise ValueError("size")
    k = max(1, min(w, h) // 24)      # 큰 생김새는 뭉뚱그려 본다
    small = lambda r: [sum(sum(r[y + j][x:x + k]) for j in range(k)) / (k * k) for y in range(0, h - k + 1, k) for x in range(0, w - k + 1, k)]      # noqa: E731
    p, q = small(a), small(b)
    mp, mq = sum(p) / len(p), sum(q) / len(q)
    up = sum((x - mp) * (y - mq) for x, y in zip(p, q))
    dn = (sum((x - mp) ** 2 for x in p) * sum((y - mq) ** 2 for y in q)) ** 0.5
    return {"diff": round(sum(abs(x - y) for x, y in zip(p, q)) / len(p) / 255, 4), "same": round(up / dn, 4) if dn > 1e-6 else 1.0, "texture": round(edges(b) / max(0.05, edges(a)), 3)}


def flat(b: bytes) -> bool:
    """그림이 한 색으로 비어 있나(검은 그림 · 회색 그림)."""
    _w, _h, r = gray(b)
    lo, hi = min(min(x) for x in r), max(max(x) for x in r)
    return hi - lo < 6


def blobs(b: bytes, floor=100) -> list:
    """가림 그림에서 떨어진 덩어리들의 자리 [(x,y,w,h)] (0~1 비율)."""
    w, h, r = gray(b)
    seen, out = [bytearray(w) for _ in range(h)], []
    for y in range(h):
        for x in range(w):
            if r[y][x] < floor or seen[y][x]:
                continue
            q, x0, y0, x1, y1, n = [(x, y)], x, y, x, y, 0
            seen[y][x] = 1
            while q:
                cx, cy = q.pop()
                n += 1
                x0, y0, x1, y1 = min(x0, cx), min(y0, cy), max(x1, cx), max(y1, cy)
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and r[ny][nx] >= floor and not seen[ny][nx]:
                        seen[ny][nx] = 1
                        q.append((nx, ny))
            if n >= 6:
                out.append((x0 / w, y0 / h, (x1 - x0 + 1) / w, (y1 - y0 + 1) / h))
    return out
