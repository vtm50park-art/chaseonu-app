# -*- coding: utf-8 -*-
"""작업 파일 → 영상. 컷 조각 → 이은 그림 → 소리 → 마무리, 네 걸음마다 만든 것을 간직해 바뀐 것만 다시 만든다.

그림의 시간은 모두 장(frame) 수로 센다. 소리는 컷을 이은 뒤 붙이지 않고 처음부터 「몇 초에 놓이나」로 따로 섞어서, 전환과 속도가 섞여도 입과 소리가 밀리지 않는다.
"""
from __future__ import annotations

import array
import hashlib
import json
import math
import os
import re
import struct

from sites import Say

from . import desk as D
from . import text as T
from .ff import FF

V = "2"      # 만드는 법이 바뀌면 올린다(옛 조각을 쓰지 않게)
PRESETS = {"세로 2K": (1440, 2560), "가로 2K": (2560, 1440), "정사각 2K": (1440, 1440), "4:5 2K": (1440, 1800), "그대로": None}
PUT = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
TAG = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def f(x) -> str:
    return f"{x:.6f}".rstrip("0").rstrip(".") or "0"


class Render:
    def __init__(self, cfg, folder, ff: FF):
        self.dir, self.ff, self.keep_gb, self.memo, self.made = folder, ff, float((cfg.get("bench") or {}).get("cache_gb") or 20), {}, 0
        self.fine = lambda c, W, H, fps, stop: c["path"]      # 모션은 내보낼 크기로 또렷하게 다시 찍은 파일을 준다(bench 가 채운다)
        os.makedirs(folder, exist_ok=True)

    # ---------------------------------------------------------------- 조각 간직
    def _file(self, kind, ext, *what) -> tuple:
        h = hashlib.sha1(json.dumps([V, kind, *what], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]
        p = os.path.join(self.dir, f"{kind}_{h}{ext}")
        if os.path.isfile(p):
            os.utime(p)
            return p, True
        self.made += 1
        return p, False

    @staticmethod
    def mark(path) -> list:
        s = os.stat(path)
        return [os.path.realpath(path), s.st_mtime_ns, s.st_size]

    def sweep(self):
        """오래 안 쓴 조각부터 덜어 낸다."""
        fs = [(e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(self.dir) if e.is_file() and re.match(r"(seg|body|pic|mix|bus|low|mo)_", e.name)]
        over = sum(x[1] for x in fs) - self.keep_gb * 1024 ** 3
        for _t, n, p in sorted(fs):
            if over <= 0:
                break
            try:
                os.remove(p)
                over -= n
            except OSError:
                pass

    # ---------------------------------------------------------------- 색
    def tint(self, c) -> list:
        """그 컷에서 다섯 장면의 빨강 · 초록 · 파랑 평균과 퍼짐."""
        key = json.dumps([self.mark(c["path"]), c["in"], c["out"]])
        if key not in self.memo:
            sec = max(0.04, c["out"] - c["in"])
            src = ["-i", c["path"]] if c["kind"] == "image" else ["-ss", f(c["in"]), "-t", f(sec), "-i", c["path"]]
            b = self.ff.raw([*src, "-vf", ("" if c["kind"] == "image" else f"fps={f(max(0.5, 5 / sec))},") + "scale=48:48", "-frames:v", "5", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
            out = []
            for k in range(3):
                x = b[k::3]
                m = sum(x) / max(1, len(x))
                out += [m, math.sqrt(sum((v - m) ** 2 for v in x) / max(1, len(x)))]
            self.memo[key] = [round(v, 2) for v in out]
        return self.memo[key]

    def look(self, doc, c) -> str:
        out, lk = [], c.get("look")
        ref = next((x for x in D.track(doc, "video") if x["id"] == c.get("match")), None)
        if ref:
            a, b, rules = self.tint(c), self.tint(ref), []
            for k, n in enumerate("rgb"):
                g = 1 + 0.85 * (max(0.75, min(1.33, b[2 * k + 1] / max(4.0, a[2 * k + 1]))) - 1)
                o = 0.85 * (b[2 * k] - a[2 * k]) - (g - 1) * a[2 * k]
                rules.append(f"{n}='clip(val*{g:.4f}{o:+.2f},0,255)'")
            out.append("format=gbrp,lutrgb=" + ":".join(rules))
            lk = lk or ref.get("look")
        if lk:
            w = float(lk.get("warm") or 0) * 0.35
            if w:
                out.append(f"colorbalance=rm={w:.3f}:bm={-w:.3f}:rh={w / 2:.3f}:bh={-w / 2:.3f}")
            out.append(f"eq=brightness={f(lk.get('bright', 0))}:contrast={f(lk.get('contrast', 1))}:saturation={f(lk.get('sat', 1))}")
        return ",".join(out)

    # ---------------------------------------------------------------- 1 컷 조각
    def seg(self, doc, x, W, H, stop) -> str:
        c, n, fps = x["clip"], x["n"], doc["fps"]
        look = self.look(doc, c)
        p, have = self._file("seg", ".mp4", self.mark(c["path"]), [c.get(k) for k in ("in", "out", "speed", "fit", "cx", "cy", "pad", "fade_in", "fade_out")], look, W, H, fps, n)
        if have:
            return p
        if c.get("fit") != "fill":
            size = f"scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x{c.get('pad') or '000000'}"
        else:
            size = f"scale={W}:{H}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,crop={W}:{H}:(iw-ow)*{f(c.get('cx', 0.5))}:(ih-oh)*{f(c.get('cy', 0.5))}"
        fades = [f"fade=t=in:st=0:d={f(c['fade_in'])}"] if c.get("fade_in") else []
        fades += [f"fade=t=out:st={f(max(0, n / fps - c['fade_out']))}:d={f(c['fade_out'])}"] if c.get("fade_out") else []
        src = ["-loop", "1", "-framerate", str(fps), "-i", c["path"]] if c["kind"] == "image" else ["-ss", f(c["in"]), "-t", f(c["out"] - c["in"] + 1 / fps), "-i", c["path"]]
        vf = ",".join(z for z in (f"setpts=(PTS-STARTPTS)/{f(c.get('speed') or 1)}", f"fps={fps}", look, size, "setsar=1", *fades, PUT, "tpad=stop=-1:stop_mode=clone") if z)
        return self.ff.run([*src, "-map", "0:v:0", "-an", "-sn", "-vf", vf, "-frames:v", str(n), *self._mid(fps)], p, stop=stop)

    @staticmethod
    def _mid(fps) -> list:
        return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "9", "-g", str(fps), "-bf", "0", "-video_track_timescale", str(fps * 512), *TAG]

    # ---------------------------------------------------------------- 2 이은 그림
    def body(self, doc, segs, rows, W, H, frames, stop) -> str:
        fps = doc["fps"]
        p, have = self._file("body", ".mp4", [os.path.basename(s) for s in segs], [(x["over"], (x["clip"].get("trans") or {}).get("kind")) for x in rows], W, H, fps, frames)
        if have:
            return p
        if not segs:
            return self.ff.run(["-f", "lavfi", "-i", f"color=black:s={W}x{H}:r={fps}", "-frames:v", str(frames), "-vf", PUT, *self._mid(fps)], p, stop=stop)
        if not any(x["over"] for x in rows):
            lst = p + ".txt"
            with open(lst, "w", encoding="utf-8") as h:
                h.write("".join(f"file '{os.path.basename(s)}'\n" for s in segs))
            try:
                return self.ff.run(["-f", "concat", "-safe", "0", "-i", os.path.basename(lst), "-map", "0:v", "-c", "copy", "-video_track_timescale", str(fps * 512)], p, cwd=self.dir, stop=stop)
            finally:
                os.remove(lst)
        g, at, run = [f"[{i}:v]settb=1/{fps},setpts=N[s{i}]" for i in range(len(segs))], rows[0]["n"], ["s0"]
        for i, x in enumerate(rows[1:], 1):      # 그냥 컷은 모아서 한 번에 잇고, 전환이 나오면 거기서 겹친다
            if not x["over"]:
                run.append(f"s{i}")
                at += x["n"]
                continue
            if len(run) > 1:
                g.append("".join(f"[{r}]" for r in run) + f"concat=n={len(run)}:v=1:a=0,settb=1/{fps},setpts=N[j{i}]")
                run = [f"j{i}"]
            kind = D.TRANS[x["clip"]["trans"]["kind"]]
            g.append(f"[{run[0]}][s{i}]xfade=transition={kind}:duration={f(x['over'] / fps)}:offset={f((at - x['over']) / fps)},settb=1/{fps},setpts=N[x{i}]")
            at += x["n"] - x["over"]
            run = [f"x{i}"]
        if len(run) > 1:
            g.append("".join(f"[{r}]" for r in run) + f"concat=n={len(run)}:v=1:a=0,settb=1/{fps},setpts=N[end]")
            run = ["end"]
        g.append(f"[{run[0]}]tpad=stop=-1:stop_mode=clone,{PUT}[v]")
        return self._graph([a for s in segs for a in ("-i", os.path.basename(s))], g, ["-map", "[v]", "-frames:v", str(frames), *self._mid(fps)], p, stop)

    def _graph(self, ins, g, outs, p, stop) -> str:
        s = p + ".graph"
        with open(s, "w", encoding="utf-8") as h:
            h.write(";\n".join(g))
        try:
            return self.ff.run([*ins, "-filter_complex_script", os.path.basename(s), *outs], p, cwd=self.dir, stop=stop)
        finally:
            os.remove(s)

    def picture(self, doc, body, W, H, frames, stop) -> str:
        """겹치기를 얹은 그림(겹치기가 없으면 이은 그림 그대로)."""
        fps, cs = doc["fps"], [c for c in D.track(doc, "overlay") if c["at"] * doc["fps"] < frames]
        if not cs:
            return body
        cs = [dict(c, path=self.fine(c, W, H, fps, stop)) for c in cs]
        looks = [self.look(doc, c) for c in cs]
        p, have = self._file("pic", ".mp4", os.path.basename(body), [[self.mark(c["path"]), {k: v for k, v in c.items() if k not in ("id", "name", "from", "path", "vol", "mute")}] for c in cs], looks)
        if have:
            return p
        ins, g, cur = ["-i", os.path.basename(body)], [], "0:v"
        for i, c in enumerate(cs, 1):
            sec, at = D.length(c), round(c["at"] * fps) / fps
            ins += ["-loop", "1", "-framerate", str(fps), "-t", f(sec), "-i", c["path"]] if c["kind"] == "image" else ["-ss", f(c["in"]), "-t", f(c["out"] - c["in"]), "-i", c["path"]]
            box = c.get("box") or "full"
            if box == "full":
                size, x, y = f"scale={W}:{H}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,crop={W}:{H}:(iw-ow)*{f(c.get('cx', 0.5))}:(ih-oh)*{f(c.get('cy', 0.5))}", "0", "0"
                if c.get("fit") != "fill":
                    size, x, y = f"scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos", "(W-w)/2", "(H-h)/2"
            else:
                size, x, y = f"scale={max(2, round(W * box['w'] / 2) * 2)}:-2:flags=lanczos", f"W*{f(box['x'])}-w/2", f"H*{f(box['y'])}-h/2"
            chain = [f"setpts=(PTS-STARTPTS)/{f(c.get('speed') or 1)}", f"fps={fps}", size, "setsar=1", looks[i - 1], "scale=out_color_matrix=bt709:out_range=tv,format=yuva420p"]
            chain += [f"fade=t=in:st=0:d={f(c['fade_in'])}:alpha=1"] if c.get("fade_in") else []
            chain += [f"fade=t=out:st={f(max(0, sec - c['fade_out']))}:d={f(c['fade_out'])}:alpha=1"] if c.get("fade_out") else []
            chain += [f"colorchannelmixer=aa={f(c['opacity'])}"] if c.get("opacity") is not None else []
            g.append(f"[{i}:v]" + ",".join(z for z in chain if z) + f",setpts=PTS+{f(at)}/TB[o{i}]")
            half = 0.5 / fps
            g.append(f"[{cur}][o{i}]overlay=x='{x}':y='{y}':eof_action=repeat:enable='between(t,{f(max(0, at - half))},{f(at + sec - half)})'[p{i}]")
            cur = f"p{i}"
        g.append(f"[{cur}]{PUT}[v]")
        return self._graph(ins, g, ["-map", "[v]", "-frames:v", str(frames), *self._mid(fps)], p, stop)

    # ---------------------------------------------------------------- 3 소리
    def sounds(self, doc, rows, sec) -> list:
        """[{path, in, out, speed, at, len, vol, fin, fout, bus}]"""
        fps, out = doc["fps"], []
        for i, x in enumerate(rows):
            c = x["clip"]
            if c.get("sound") and not c.get("mute"):
                nxt = rows[i + 1]["over"] / fps if i + 1 < len(rows) else 0
                out.append(dict(c, at=x["start"] / fps, len=x["n"] / fps, fin=max(x["over"] / fps, c.get("fade_in") or 0, 0.006), fout=max(nxt, c.get("fade_out") or 0, 0.006), bus="v"))
        for c in D.track(doc, "overlay") + D.track(doc, "audio"):
            if c.get("sound") and not c.get("mute") and c["at"] < sec:
                out.append(dict(c, len=min(D.length(c), sec - c["at"]), fin=max(0.006, c.get("fade_in") or 0), fout=max(0.006, c.get("fade_out") or 0), bus="m" if c.get("role") == "music" else "v"))
        return [{k: c.get(k) for k in ("path", "in", "out", "speed", "at", "len", "vol", "fin", "fout", "bus")} for c in out if c["len"] > 0.02]

    def _bus(self, cs, sec, stop) -> str:
        p, have = self._file("bus", ".wav", [[self.mark(c["path"]), dict(c, path="")] for c in cs], sec)
        if have:
            return p
        ins, g = [], []
        for i, c in enumerate(cs):
            ins += ["-ss", f(c["in"]), "-t", f(c["out"] - c["in"]), "-i", c["path"]]
            v, tempo = c.get("speed") or 1, []
            while v > 2:
                tempo, v = tempo + ["atempo=2"], v / 2
            while v < 0.5:
                tempo, v = tempo + ["atempo=0.5"], v / 0.5
            tempo += [f"atempo={f(v)}"] if v != 1 else []
            g.append(f"[{i}:a:0]" + ",".join(["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", "asetpts=N/SR/TB", *tempo, "apad", f"atrim=end={f(c['len'])}", f"afade=t=in:st=0:d={f(min(c['fin'], c['len']))}",
                                             f"afade=t=out:st={f(max(0, c['len'] - c['fout']))}:d={f(min(c['fout'], c['len']))}", f"volume={f(c.get('vol') or 0)}dB", f"adelay={round(c['at'] * 48000)}S:all=1"]) + f"[a{i}]")
        g.append("".join(f"[a{i}]" for i in range(len(cs))) + (f"amix=inputs={len(cs)}:duration=longest:normalize=0," if len(cs) > 1 else "") + f"apad,atrim=end={f(sec)}[a]")
        return self._graph(ins, g, ["-map", "[a]", "-c:a", "pcm_f32le", "-ar", "48000"], p, stop)

    def dip(self, voice, db, sec) -> bytes:
        """말소리가 있는 동안 1 → 낮춘 값으로 부드럽게 내려갔다 오는 곡선(초당 200칸)을 소리 파일로."""
        a = array.array("h", self.ff.raw(["-i", voice, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]))
        n = 160      # 0.02초
        lv = [math.sqrt(sum(v * v for v in a[i:i + n]) / n) for i in range(0, len(a) - n + 1, n)]
        gate = max(32768 * 10 ** (-42 / 20), max(lv, default=0) * 10 ** (-28 / 20))
        low, out, g, hold = 10 ** (-db / 20), [], 1.0, 0
        for i in range(round(sec * 50) + 1):
            on = any(v > gate for v in lv[i:i + 6])      # 말이 나오기 0.1초 앞에서 내려가기 시작
            hold = 18 if on else hold - 1
            want = low if hold > 0 else 1.0
            step = (1 - low) / (6 if want < g else 25)      # 내려갈 때 0.12초, 올라올 때 0.5초
            new = max(want, g - step) if want < g else min(want, g + step)
            out += [g + (new - g) * k / 4 for k in range(4)]
            g = new
        return wav(out, 200)

    def loud(self, path) -> tuple:
        """(크기 LUFS, 꼭대기 dBTP)."""
        s = self.ff.said(["-i", path, "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"])
        a, b = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", s), re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", s)
        return (float(a[-1]) if a else -70.0), (float(b[-1]) if b else -70.0)

    def mix(self, doc, rows, sec, stop) -> str:
        """섞은 소리(소리가 하나도 없으면 빈 글)."""
        cs = self.sounds(doc, rows, sec)
        if not cs:
            return ""
        p, have = self._file("mix", ".wav", [[self.mark(c["path"]), dict(c, path="")] for c in cs], sec, doc.get("duck"), doc.get("loud"))
        if have:
            return p
        voice, music = ([c for c in cs if c["bus"] == b] for b in "vm")
        voice, music = voice and self._bus(voice, sec, stop), music and self._bus(music, sec, stop)
        raw, goal = voice or music, float(doc.get("loud") or -14)
        if voice and music:
            raw, dip = p + ".raw.wav", p + ".dip.wav"
            db = float(doc.get("duck") or 0)
            with open(dip, "wb") as h:
                h.write(self.dip(voice, db, sec))
            g = [f"[2:a]aresample=48000,pan=stereo|c0=c0|c1=c0,apad,atrim=end={f(sec)}[d]", "[1:a][d]amultiply[m]", f"[0:a][m]amix=inputs=2:normalize=0:duration=longest,atrim=end={f(sec)}[a]"]
            try:
                self._graph(["-i", voice, "-i", music, "-i", dip], g, ["-map", "[a]", "-c:a", "pcm_f32le"], raw, stop)
            finally:
                os.remove(dip)
        try:
            now, _top = self.loud(raw)
            gain = min(30.0, goal - now) if now > -60 else 0.0
            for _ in range(3):      # 꼭대기를 눌러 줄어든 만큼 다시 올린다
                self.ff.run(["-i", raw, "-af", f"volume={f(gain)}dB,alimiter=limit=0.82:attack=4:release=60:level=disabled,atrim=end={f(sec)}", "-c:a", "pcm_f32le", "-ar", "48000"], p, stop=stop)
                off = goal - self.loud(p)[0]
                if now <= -60 or abs(off) <= 0.3 or gain + off > 34:
                    break
                gain += off
        finally:
            if raw == p + ".raw.wav":
                os.remove(raw)
        return p

    # ---------------------------------------------------------------- 4 글자리
    def titles(self, doc, pic, W, H, sec) -> list:
        cs = [c for c in D.track(doc, "text") if c["at"] < sec]
        if not cs:
            return []
        frames, w, h = [], 96, max(2, round(96 * H / W / 2) * 2)
        if any((c.get("where") or "auto") == "auto" and "y" not in c for c in cs):
            p, have = self._file("low", ".rgb", os.path.basename(pic))
            if not have:
                self.ff.run(["-i", pic, "-vf", f"fps=2,scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24"], p)
            with open(p, "rb") as x:
                b = x.read()
            frames = [b[i:i + w * h * 3] for i in range(0, len(b) - w * h * 3 + 1, w * h * 3)]
        out, last, taken = [], "", []
        for c in cs:
            rows, st = T.pieces(c, W, H), T.STYLES.get(c.get("style"), T.STYLES["자막"])
            if not rows:
                continue
            where, tall, end = c.get("where") or "auto", rows[0]["size"] * 1.25 / H, c["at"] + c["len"]
            if "y" in c:
                y = c["y"]
            else:
                if where == "auto":
                    a = int(c["at"] * 2)
                    look = frames[a:max(a + 1, int(end * 2) + 1)] or frames[-1:]
                    free = [s for s in st["spots"] if not any(p < end and c["at"] < q and abs(yy - T.SPOTS[s]) < (tt + tall) / 2 for p, q, yy, tt in taken)]      # 같은 때 떠 있는 다른 글과 겹치지 않게
                    where = T.spot(look[::max(1, len(look) // 6)], w, h, tall, free or st["spots"], last)
                last, y = where, T.SPOTS[where]
            taken.append((c["at"], end, y, tall))
            half = max(T.font().width(r["text"]) * r["size"] for r in rows) / W / 2
            x = min(max(c.get("x", 0.5), half + 0.02), 1 - half - 0.02) if half < 0.48 else 0.5      # 옆으로 옮겨도 화면 밖으로 나가지 않게
            out += [dict(r, x=x, y=y, style=c.get("style"), color=c.get("color"), where=where, id=c["id"], len=min(r["len"], sec - r["at"])) for r in rows if r["at"] < sec]
        return out

    # ---------------------------------------------------------------- 다 함께
    def go(self, doc, out, size=None, small=False, codec="h264", tell=lambda p, s: None, stop=None) -> dict:
        W, H = size or doc["size"]
        if small:
            k = min(1.0, 540 / min(W, H))
            W, H = (max(2, round(v * k / 2) * 2) for v in (W, H))
        fps, rows = doc["fps"], D.lay(doc)
        frames = max(1, rows[-1]["start"] + rows[-1]["n"] if rows else round(D.total(doc) * fps))
        if not rows and not any(D.track(doc, k) for k in D.KINDS):
            raise Say("작업대가 비어 있습니다. 재료함에서 컷을 놓으면 바로 만들어집니다")
        sec, made, segs = frames / fps, self.made, []
        for i, x in enumerate(rows):
            tell(0.45 * i / len(rows), f"컷 {i + 1}/{len(rows)}")
            segs.append(self.seg(doc, x, W, H, stop))
        tell(0.45, "잇는 중")
        body = self.body(doc, segs, rows, W, H, frames, stop)
        pic = self.picture(doc, body, W, H, frames, stop)
        tell(0.55, "소리 섞는 중")
        mix = self.mix(doc, rows, sec, stop)
        tell(0.62, "글 자리 보는 중")
        words = self.titles(doc, pic, W, H, sec)
        g, ass = [], ""
        if doc.get("grain"):
            g.append(f"noise=c0s={max(1, round(16 * doc['grain']))}:c0f=t+u")
        if words:
            ass = os.path.join(self.dir, f"t{os.getpid()}_{id(words)}.ass")
            with open(ass, "w", encoding="utf-8") as h:
                h.write(T.ass(words, W, H))
            fonts = os.path.join(self.dir, "fonts")      # 드라이브 이름의 「:」 이 필터 글을 깨지 않게 곁에 베껴 두고 짧은 이름으로 부른다
            to = os.path.join(fonts, "BenchGothic.ttf")
            if not os.path.isfile(to) or os.path.getsize(to) != os.path.getsize(T.FONT):
                os.makedirs(fonts, exist_ok=True)
                with open(T.FONT, "rb") as a, open(to, "wb") as b:
                    b.write(a.read())
            g.append(f"ass=filename={os.path.basename(ass)}:fontsdir=fonts")
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "25"] if small else ["-c:v", "libx265", "-preset", "medium", "-crf", "20", "-tag:v", "hvc1", "-x265-params", "log-level=error"] if codec == "hevc" else \
            ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-profile:v", "high", "-maxrate", "48M", "-bufsize", "96M"]
        try:
            self.ff.run(["-i", os.path.basename(pic), *(["-i", os.path.basename(mix)] if mix else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]), "-map", "0:v", "-map", "1:a", "-vf", ",".join([*g, "format=yuv420p"]), "-frames:v", str(frames), "-t", f(sec), *enc,
                         "-r", str(fps), *TAG, "-c:a", "aac", "-b:a", "160k" if small else "320k", "-movflags", "+faststart"], out, cwd=self.dir, sec=sec, tell=lambda v: tell(0.65 + 0.35 * v, "마무리하는 중"), stop=stop)
        finally:
            if ass:
                os.remove(ass)
        self.sweep()
        return {"path": out, "sec": round(sec, 3), "size": [W, H], "words": [{k: r[k] for k in ("id", "text", "at", "len", "where", "x", "y", "size")} for r in words], "made": self.made - made}


def wav(samples, rate) -> bytes:
    """0~1 값들을 한 줄 소리 파일로(32비트 실수)."""
    b = struct.pack(f"<{len(samples)}f", *samples)
    return b"RIFF" + struct.pack("<I", 36 + len(b)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 3, 1, rate, rate * 4, 4, 32) + b"data" + struct.pack("<I", len(b)) + b
