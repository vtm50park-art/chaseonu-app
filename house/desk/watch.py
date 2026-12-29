# -*- coding: utf-8 -*-
"""영상과 소리 — 링크에서 가져오기(yt-dlp) · 자막 읽기 · 받아쓰기 · 장면 가르기 · 장면 그림. 두뇌를 부르지 않는 손일만 여기 있다."""
from __future__ import annotations

import html
import importlib.util
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from .common import AUD, IMG, VID, FF, Halt, Say, clock, flat, lines, run

PIP_YT = "pip install -U yt-dlp"
PIP_HEAR = "pip install faster-whisper"
_LOGIN = re.compile(r"(?i)sign in|log ?in|login|cookies|private|confirm you.re not a bot|age[- ]restricted|members[- ]only|rate-?limit|registered users|account")
_GONE = re.compile(r"(?i)unavailable|removed|404|not exist|no longer")


class NeedLogin(Exception):
    """로그인해야 보이는 영상 — 주인의 크롬에서 보는 길로 넘긴다."""


class Tools:
    def __init__(self, ff: FF, python="", yt="", whisper="", whisper_model="", model="large-v3-turbo", models_dir=""):
        """yt · whisper = 프로그램 자리(비우면 찾는다). whisper_model = whisper.cpp 의 ggml 파일."""
        self.ff, self.py, self.yt_, self.wh, self.wh_model, self.model, self.models_dir = ff, python or sys.executable, yt, whisper, whisper_model, model, models_dir

    # ---------------------------------------------------------------- 가져오기
    def yt(self) -> list:
        exe = self.yt_ or shutil.which("yt-dlp")
        if exe:
            return exe if isinstance(exe, list) else [exe]
        if self._has("yt_dlp"):
            return [self.py, "-m", "yt_dlp"]
        raise Say(f"영상 링크를 여는 yt-dlp 가 아직 없어 여기서 멈췄습니다. 명령 한 줄이면 됩니다: {PIP_YT}")

    def _has(self, mod) -> bool:
        if os.path.abspath(self.py) == os.path.abspath(sys.executable):
            return importlib.util.find_spec(mod) is not None
        return run([self.py, "-c", f"import importlib.util as u,sys;sys.exit(0 if u.find_spec('{mod}') else 1)"], None, 30)[0] == 0

    def _yt(self, args, url, stop, tell=None, timeout=3600) -> str:
        cmd = [*self.yt(), "--no-playlist", "--no-warnings", "--no-progress" if not tell else "--newline", "--socket-timeout", "20", *(["--ffmpeg-location", self.ff.exe] if self.ff.exe else []), *args, "--", url]
        out, g = [], lines(cmd, stop, timeout, env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
        while True:
            try:
                x = next(g)
                m = re.search(r"\[download\]\s+([\d.]+)%", x)
                if m and tell:
                    tell(float(m.group(1)))
                elif not m:
                    out.append(x)
            except StopIteration as e:
                code, err = e.value
                break
        if code:
            if _LOGIN.search(err):
                raise NeedLogin()
            if _GONE.search(err):
                raise Say("이 영상은 지워졌거나 주소가 바뀌어 여는 데서 멈췄습니다. 주소를 다시 보내 주시면 봅니다")
            raise Say(f"이 링크의 영상을 가져오는 데서 멈췄습니다. 주소를 다시 확인하거나, yt-dlp 를 새것으로 바꾸면 열리는 때가 많습니다: {PIP_YT}")
        return "\n".join(out)

    def fetch(self, url, folder, stop, tell) -> dict:
        """{title, about, by, sec, lang, says:[[때, 끝, 글]], path, tags}. 자막을 먼저 받고, 영상은 보기 좋을 만큼만 작게 받는다."""
        url = str(url).strip()
        if not re.match(r"(?i)https?://[^\s]+$", url):
            raise Say("주소를 http 로 시작하게 그대로 붙이면 봅니다")
        os.makedirs(folder, exist_ok=True)
        path = urllib.parse.urlsplit(url).path.lower()
        if path.endswith(VID + AUD + IMG):
            p = self.direct(url, folder, stop, tell)
            return {"title": urllib.parse.unquote(os.path.basename(urllib.parse.urlsplit(url).path)), "about": "", "by": "", "sec": 0, "lang": "", "says": [], "path": p, "tags": []}
        tell("영상 정보를 읽는 중")
        raw = self._yt(["-J", "--skip-download"], url, stop, None, 180)
        try:
            i = json.loads(raw[raw.index("{"):])
        except ValueError:
            raise Say("이 링크에서 영상을 찾는 데서 멈췄습니다. 영상이 열리는 주소를 그대로 붙이면 봅니다") from None
        if i.get("_type") == "playlist" and i.get("entries"):
            i = next((e for e in i["entries"] if e), i)
        out = {"title": flat(i.get("title"), 200), "about": str(i.get("description") or "")[:6000], "by": flat(i.get("uploader") or i.get("channel"), 80), "sec": float(i.get("duration") or 0), "lang": str(i.get("language") or ""),
               "says": [], "path": "", "tags": [str(t)[:40] for t in (i.get("tags") or [])[:30]]}
        out["check"] = "\n".join([out["title"], out["about"], " ".join(out["tags"])])
        lang, auto = pick_sub(i)
        if lang:
            tell("자막을 받는 중")
            try:
                self._yt(["--skip-download", "--write-auto-subs" if auto else "--write-subs", "--sub-langs", re.escape(lang), "--sub-format", "vtt/srt/best", "-o", os.path.join(folder, "sub.%(ext)s")], url, stop, None, 180)
                got = sorted(n for n in os.listdir(folder) if n.startswith("sub.") and n.endswith((".vtt", ".srt")))
                if got:
                    with open(os.path.join(folder, got[0]), encoding="utf-8", errors="replace") as f:
                        out["says"] = subs(f.read())
            except (Say, NeedLogin, TimeoutError):      # 자막만 못 받은 것. 받아쓰기로 간다
                pass
        h = 720 if out["sec"] < 1200 else 480 if out["sec"] < 3600 else 360
        tell("영상을 받는 중")
        self._yt(["-f", f"bv*[height<={h}][vcodec^=avc]+ba/bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b", "--merge-output-format", "mp4/mkv", "-o", os.path.join(folder, "film.%(ext)s")], url, stop, lambda p: tell(f"영상을 받는 중 {p:.0f}%"))
        got = [n for n in os.listdir(folder) if n.startswith("film.") and not n.endswith((".part", ".ytdl"))]
        out["path"] = os.path.join(folder, max(got, key=lambda n: os.path.getsize(os.path.join(folder, n)))) if got else ""
        return out

    def direct(self, url, folder, stop, tell) -> str:
        """영상 파일 주소를 그대로."""
        ext = os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower()
        p = os.path.join(folder, "film" + ext)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 chaseonu-house"}), timeout=60) as r, open(p, "wb") as f:
                total, got, at = int(r.headers.get("Content-Length") or 0), 0, 0.0
                while True:
                    if stop.is_set():
                        raise Halt()
                    b = r.read(1 << 18)
                    if not b:
                        break
                    f.write(b)
                    got += len(b)
                    if time.time() - at > 0.5:
                        at = time.time()
                        tell(f"받는 중 {got * 100 // total}%" if total else f"받는 중 {got >> 20}MB")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise NeedLogin() from None
            raise Say("그 주소에 영상이 없어 받는 데서 멈췄습니다. 주소를 다시 확인해 보내 주시면 봅니다") from None
        except (OSError, ValueError):
            raise Say("그 주소에서 받는 데서 멈췄습니다. 인터넷이나 주소를 본 뒤 다시 누르면 됩니다") from None
        return p

    # ---------------------------------------------------------------- 받아쓰기
    def hear(self, path, folder, stop, tell, lang="", sec=0.0) -> tuple:
        """([[때, 끝, 글], …], 남길 말). whisper.cpp 가 있으면 그것(그래픽 카드 Vulkan 판이면 빠르다), 아니면 faster-whisper(CPU)."""
        wav = os.path.join(folder, "hear.wav")
        run([self.ff.need(), "-v", "error", "-y", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav], stop, 1800)
        if not os.path.isfile(wav) or os.path.getsize(wav) < 8000:
            return [], "말소리가 없습니다"
        out, last = [], 0.0
        exe = self.wh or shutil.which("whisper-cli") or ""
        if exe and self.wh_model and os.path.isfile(self.wh_model):
            for x in lines([exe, "-m", self.wh_model, "-f", wav, "-l", lang or "auto", "-t", str(max(2, (os.cpu_count() or 4) // 2))], stop):
                m = re.match(r"\[(\d+):(\d+):([\d.]+) --> (\d+):(\d+):([\d.]+)\]\s*(.*)", x)
                if m:
                    g = m.groups()
                    a, b = (int(g[k]) * 3600 + int(g[k + 1]) * 60 + float(g[k + 2]) for k in (0, 3))
                    out.append([a, b, g[6].strip()])
                    if time.time() - last > 0.5:
                        last = time.time()
                        tell(f"받아쓰는 중 {clock(b)}" + (f" / {clock(sec)}" if sec else ""))
            return clean(out), ""
        code, g = 0, lines([self.py, "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)), "hear_child.py"), wav, self.model, self.models_dir, lang], stop)
        while True:
            try:
                o = json.loads(next(g))
            except StopIteration as e:
                code = e.value[0]
                break
            except ValueError:
                continue
            if o.get("error") == "none":
                return [], f"받아쓰기 도구가 아직 없어 말소리는 빠졌습니다. 명령 한 줄이면 됩니다: {PIP_HEAR}"
            if o.get("error"):
                return [], "받아쓰기 모델을 받는 데서 멈춰 말소리는 빠졌습니다. 인터넷이 될 때 다시 누르면 한 번만 받습니다"
            if "text" in o:
                out.append([o["at"], o["to"], o["text"]])
                if time.time() - last > 0.5:
                    last = time.time()
                    tell(f"받아쓰는 중 {clock(o['to'])}" + (f" / {clock(sec)}" if sec else ""))
        return clean(out), f"받아쓰기가 도중에 멈춰 말소리는 {'앞부분만 들었습니다' if out else '빠졌습니다'}. 새로 깔면 되는 때가 많습니다: {PIP_HEAR}" if code else ""

    # ---------------------------------------------------------------- 장면
    def cuts(self, path, sec, stop, tell) -> list:
        """[[시작, 끝], …]. 앞 장과 확 달라지는 곳에서 나눈다."""
        marks, last, tail = [], 0.0, []
        g = lines([self.ff.need(), "-hide_banner", "-nostats", "-i", path, "-an", "-sn", "-vf", "scale=256:-2,select='gte(scene,0.08)',metadata=print:file=-", "-progress", "pipe:2", "-f", "null", "-"], stop, err=True)
        at = 0.0
        for x in g:
            m = re.search(r"pts_time:([\d.]+)", x)
            if m:
                at = float(m.group(1))
            m = re.search(r"scene_score=([\d.]+)", x)
            if m:
                tail.append((at, float(m.group(1))))
            m = re.match(r"out_time_us=(\d+)", x)
            if m and sec and time.time() - last > 0.5:
                last = time.time()
                tell(f"장면을 나누는 중 {clock(int(m.group(1)) / 1e6)} / {clock(sec)}")
        # 흔들리거나 빠른 화면은 점수가 줄곧 높다. 둘레보다 두드러지게 튄 곳만 컷으로 본다
        for i, (t, s) in enumerate(tail):
            near = sorted([v for u, v in tail[max(0, i - 20):i + 21] if u != t and abs(u - t) < 0.6])
            calm = max(0.02, near[len(near) - 12] if len(near) > 11 else 0.0, near[-6] * 0.7 if len(near) > 5 else 0.0)      # 둘레가 늘 이만큼은 움직인다
            if s >= 0.12 and s > (2.2 if s >= 0.3 else 6) * calm and t > 0.2 and (not marks or t - marks[-1] > 0.25):
                marks.append(t)
        edge = [0.0, *[m for m in marks if not sec or m < sec - 0.15], sec or (marks[-1] + 1 if marks else 1.0)]
        return [[round(a, 2), round(b, 2)] for a, b in zip(edge, edge[1:])]

    def strip(self, path, a, b, out, stop, width=1200) -> bool:
        """한 컷의 앞 · 가운데 · 뒤 세 장을 나란히(카메라가 어떻게 움직였는지 보이게). 짧은 컷은 한 장."""
        n = b - a
        at = [a + n * k for k in (0.12, 0.5, 0.88)] if n >= 0.6 else [a + n / 2]
        w = width // len(at)
        cmd = [self.ff.need(), "-v", "error", "-y"]
        for t in at:
            cmd += ["-ss", f"{t:.3f}", "-i", path]
        f = "".join(f"[{i}:v]trim=end_frame=1,scale={w}:{w}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[v{i}];" for i in range(len(at)))
        f += "".join(f"[v{i}]" for i in range(len(at))) + f"hstack=inputs={len(at)}[o]" if len(at) > 1 else "[v0]null[o]"
        c, _o, _e = run([*cmd, "-filter_complex", f, "-map", "[o]", "-frames:v", "1", "-q:v", "4", out], stop, 120)
        return c == 0 and os.path.isfile(out) and os.path.getsize(out) > 0

    def loud(self, path, stop) -> str:
        """소리의 세기와 비는 곳(두뇌에게 줄 한 줄)."""
        _c, _o, e = run([self.ff.need(), "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "silencedetect=n=-38dB:d=0.5,volumedetect", "-f", "null", "-"], stop, 1800)
        v, s = re.search(r"mean_volume: (-?[\d.]+)", e), re.findall(r"silence_duration: ([\d.]+)", e)
        return (f"평균 세기 {v.group(1)}dB" if v else "") + (f" · 0.5초 넘게 빈 곳 {len(s)}군데({sum(map(float, s)):.0f}초)" if s else " · 빈 곳 없음" if v else "")


def pick_sub(i) -> tuple:
    """(말, 저절로 만든 것인가). 사람이 단 자막 먼저, 그다음 원래 말의 자동 자막. 기계가 옮긴 자막은 고르지 않는다."""
    hand = {k: v for k, v in (i.get("subtitles") or {}).items() if k != "live_chat"}
    auto, orig = i.get("automatic_captions") or {}, str(i.get("language") or "").split("-")[0]
    for want in [w for w in ("ko", orig, "en") if w]:
        k = next((k for k in hand if k.split("-")[0] == want), "")
        if k:
            return k, False
    if hand:
        return next(iter(hand)), False
    for k in [x for x in auto if x.endswith("-orig")] + ([orig] if orig in auto else []) + ([] if orig else [k for k in ("ko", "en") if k in auto]):
        return k, True
    return "", False


def subs(t) -> list:
    """VTT · SRT → [[때, 끝, 글], …]. 자동 자막의 두 줄씩 밀려 올라가는 겹침을 없앤다."""
    out = []
    ts = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
    for b in re.split(r"\n\s*\n", t.replace("\r\n", "\n")):
        m = re.search(ts + r"\s*-->\s*" + ts + r"[^\n]*\n?(.*)", b, re.S)
        if not m:
            continue
        g = m.groups()
        a, z = (int(g[k] or 0) * 3600 + int(g[k + 1]) * 60 + int(g[k + 2]) + int(g[k + 3].ljust(3, "0")) / 1000 for k in (0, 4))
        ls = [flat(html.unescape(re.sub(r"<[^>]*>|\{\\[^}]*\}", "", x))) for x in g[8].split("\n")]
        out.append([a, z, [x for x in ls if x]])
    says, seen = [], []
    for a, z, ls in out:
        new = [x for x in ls if x not in seen]
        seen = ls or seen
        if new:
            says.append([round(a, 2), round(z, 2), " ".join(new)])
    return clean(says)


def clean(says) -> list:
    """같은 말이 줄줄이 되풀이된 것(받아쓰기의 헛소리)은 한 번만."""
    out = []
    for a, z, t in says:
        t = flat(t)
        if not t:
            continue
        if out and out[-1][2] == t:
            out[-1][1] = z
            continue
        out.append([a, z, t])
    return out


def said(says, a, b) -> str:
    return flat(" ".join(t for x, z, t in says if x < b and z > a), 400)


def chrome_way(hand, sec=40):
    """주인의 전용 크롬에서 보는 길. 그 영상을 열고 도는 동안 화면을 띄엄띄엄 찍는다. 로그인은 주인이 그 크롬에서 한 번 해 두면 되고, 사람인지 묻는 자리는 크롬 손이 주인께 띄운다.
    hand(이름, 칸, turn, tell) = 크롬 손(chrome_hand.Hand.run). 돌려주는 함수(url, stop, tell) → {title, text, shots:[(때, 파일)]} 또는 None(로그인 화면이거나 열리지 않음)."""
    def go(url, stop, tell):
        turn, shots, text, t0 = {"cid": "보기", "stop": stop, "text": "", "images": [], "tell": tell}, [], "", 0.0
        try:
            hand("open", {"url": url}, turn, tell)
            t0 = time.time()
            while time.time() - t0 < sec and not stop.is_set():
                at, r = time.time() - t0, hand("look", {"picture": True}, turn, tell)
                m = re.search(r"\[화면\] ([^\n]*)", r["text"])
                if m and re.search(r"(?i)/(?:accounts/)?(?:log-?in|sign-?in)\b", m.group(1)):
                    return None
                text = max(text, r["text"], key=len)
                shots += [(round(at, 1), f["path"]) for f in (r.get("files") or [])[:1]]
                tell(f"크롬에서 보는 중 {clock(at)}")
                stop.wait(max(0.0, 3 - (time.time() - t0 - at)))
        except Say:
            if not shots:
                return None
        m = re.search(r"\[화면\] (.*?) · ", text)
        body = text.split("\n글:\n", 1)[-1] if "\n글:\n" in text else ""
        return {"title": m.group(1) if m else "", "text": body[:8000], "shots": shots} if shots else None
    return go
