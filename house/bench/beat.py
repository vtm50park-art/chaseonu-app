# -*- coding: utf-8 -*-
"""소리에서 박자 · 센 곳 · 소리 모양 · 같은 노래의 자리 찾기. ffmpeg 로 작은 소리만 뽑아 파이썬으로 센다(다른 꾸러미 없음)."""
from __future__ import annotations

import array
import math

RATE, HOP = 4000, 40      # 초당 100칸


def envelope(ff, path, sec=0, band="", start=0.0) -> list:
    """0.01초마다의 소리 세기(0~32768)."""
    a = array.array("h", ff.raw([*(["-ss", f"{start:.3f}"] if start else []), *(["-t", f"{sec:.3f}"] if sec else []), "-i", path, "-vn", "-af", (band + "," if band else "") + f"aresample={RATE}", "-ac", "1", "-f", "s16le", "-"]))
    return [math.sqrt(sum(v * v for v in a[i:i + HOP]) / HOP) for i in range(0, len(a) - HOP + 1, HOP)]


def rise(e) -> list:
    """세기가 갑자기 커진 만큼(로그). 앞 0.03초와 견준다."""
    g = [math.log10(1 + v) for v in e]
    return [max(0.0, g[i] - max(g[max(0, i - 3):i] or [g[i]])) for i in range(len(g))]


def find(ff, path, sec=0) -> dict:
    """{bpm, beats:[초], strong:[초], sure:0~1}. 낮은 소리(북)와 높은 소리(손뼉 · 심벌)를 따로 듣고 더한다."""
    low, high = rise(envelope(ff, path, sec, "lowpass=f=160")), rise(envelope(ff, path, sec, "highpass=f=1500"))
    n = min(len(low), len(high))
    on = [low[i] * 1.6 + high[i] for i in range(n)]
    if n < 200 or max(on, default=0) < 0.05:
        return {"bpm": 0, "beats": [], "strong": [], "sure": 0.0}
    near = []      # 둘레 평균보다 큰 만큼만
    run = [0.0]
    for v in on:
        run.append(run[-1] + v)
    for i in range(n):
        a, b = max(0, i - 50), min(n, i + 51)
        near.append(max(0.0, on[i] - (run[b] - run[a]) / (b - a)))
    use = near[:12000]
    power = sum(v * v for v in use) or 1
    best = (0, 0)
    score = {}
    for lag in range(30, 121):      # 분당 50 ~ 200
        score[lag] = sum(use[i] * use[i - lag] for i in range(lag, len(use)) if use[i]) / power
    for lag in range(30, 101):      # 분당 60 ~ 200, 사람이 발을 구르는 120 언저리를 조금 좋아한다
        s = (max(score[k] for k in (lag - 1, lag, lag + 1) if k in score) + 0.5 * score.get(lag * 2, 0)) * math.exp(-0.5 * (math.log2(6000 / lag / 120) / 0.9) ** 2)
        if s > best[0]:
            best = (s, lag)
    lag = best[1]
    # 칸 사이까지 맞추기: 여러 박자 뒤에서 가장 잘 맞는 길이와 첫 자리
    top = (0, float(lag), 0.0)
    peak = lambda t: max(near[max(0, round(t) - 2):round(t) + 3], default=0)      # noqa: E731
    for k in range(-20, 21):
        p = lag + k * 0.05
        for ph in range(0, lag, 2):
            m = int(min(n - 3 - ph, 6000) / p)
            s = sum(peak(ph + j * p) for j in range(m)) / max(1, m)
            if s > top[0]:
                top = (s, p, float(ph))
    _s, p, ph = top
    beats, t = [], ph
    while t < n:      # 조금씩 흔들리는 연주도 따라간다
        a = max(0, round(t) - 5)
        w = near[a:round(t) + 6]
        if w and max(w) > 0.25 * top[0]:
            t += 0.3 * (a + w.index(max(w)) - t)
        beats.append(round(t / 100, 3))
        t += p
    cut = sorted(near, reverse=True)[max(1, n // 60)]
    strong, last = [], -100
    for i in range(1, n - 1):
        if near[i] >= cut and near[i] >= near[i - 1] and near[i] >= near[i + 1] and i - last > 25:
            strong.append(round(i / 100, 2))
            last = i
    return {"bpm": round(6000 / p, 1), "beats": beats, "strong": strong, "sure": round(min(1.0, score.get(lag, 0) * 1.6), 2)}


def wave(ff, path, n=400) -> list:
    """줄에 그릴 소리 모양 0~1."""
    e = envelope(ff, path)
    if not e:
        return []
    k = max(1, len(e) / n)
    out = [max(e[int(i * k):max(int(i * k) + 1, int((i + 1) * k))]) for i in range(min(n, len(e)))]
    top = max(out) or 1
    return [round((v / top) ** 0.7, 2) for v in out]


def match(ff, part, song, sec=0) -> dict:
    """part(노래를 부르는 컷)의 소리가 song 의 몇 초에 놓이나. {at, sure, ranges:[[시작, 끝]…](part 의 초, 소리가 잘 맞는 곳)}"""
    a, b = rise(envelope(ff, part, sec)), rise(envelope(ff, song))
    best = (-1.0, 0)
    na = math.sqrt(sum(v * v for v in a)) or 1
    hot = [(i, v) for i, v in enumerate(a) if v > 0.02]
    for off in range(-len(a) // 2, max(1, len(b) - len(a) // 2)):
        s = sum(v * b[i + off] for i, v in hot if 0 <= i + off < len(b))
        if s > best[0]:
            best = (s, off)
    off = best[1]
    nb = math.sqrt(sum(v * v for v in b[max(0, off):off + len(a)])) or 1
    good, w = [], 100
    for i in range(0, max(1, len(a) - w // 2), 25):
        x, y = a[i:i + w], [b[k + off] if 0 <= k + off < len(b) else 0 for k in range(i, min(len(a), i + w))]
        c = sum(p * q for p, q in zip(x, y)) / (math.sqrt(sum(p * p for p in x) * sum(q * q for q in y)) or 1)
        if c > 0.6:
            s, e = i / 100, min(len(a), i + w) / 100
            if good and s <= good[-1][1]:
                good[-1][1] = e
            else:
                good.append([s, e])
    return {"at": off / 100, "sure": round(best[0] / na / nb, 2), "ranges": [r for r in good if r[1] - r[0] >= 0.8]}
