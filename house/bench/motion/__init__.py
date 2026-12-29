# -*- coding: utf-8 -*-
"""움직이는 글자와 그림(모션 그래픽). 장면 = 이름 · 기본 값 · 그리는 코드. 찍은 것은 투명 바탕 영상(ProRes 4444)이라 작업대의 겹치기 줄에 그대로 놓인다.

기본 장면은 scenes/, 두뇌나 주인이 새로 지은 장면은 자료 폴더의 motion/my/<이름>.json({name, kind, sec, say, p, code}).
code 는 둘 중 하나: ① (root, p, K, beat) => { 만들기; return (t, v, sec) => { 그 때의 모습 } }   ② HTML(CSS 움직임 · requestAnimationFrame 그대로 됨, {{text}} 처럼 칸을 채운다)
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import threading
import time

from sites import Say

from .. import desk as D
from .. import text as T
from ..ff import WIN, Halt, _drop
from . import film

HERE = os.path.dirname(os.path.abspath(__file__))
FIRST = {"color": "#FF5A36", "color2": "#4DA3FF", "ink": "#FFFFFF", "back": "#101216", "bg": "", "font": "", "weight": 0, "x": 0.5, "y": 0.5, "scale": 1.0, "speed": 1.0, "out": 0.35}
KO = {"금색": "#F2C14E", "골드": "#F2C14E", "은색": "#C9CED6", "빨강": "#FF3B30", "빨간색": "#FF3B30", "주황": "#FF8A1E", "주황색": "#FF8A1E", "노랑": "#FFE14A", "노란색": "#FFE14A", "초록": "#2ECC71", "초록색": "#2ECC71", "파랑": "#2F7BFF", "파란색": "#2F7BFF", "하늘색": "#59C3FF",
      "보라": "#9B5CFF", "보라색": "#9B5CFF", "분홍": "#FF6FA5", "분홍색": "#FF6FA5", "흰색": "#FFFFFF", "하양": "#FFFFFF", "검정": "#111111", "검은색": "#111111", "회색": "#8A9099", "gold": "#F2C14E", "silver": "#C9CED6", "red": "#FF3B30", "white": "#FFFFFF", "black": "#111111", "blue": "#2F7BFF", "green": "#2ECC71"}
RANGE = {"x": (0, 1), "y": (0, 1), "scale": (0.2, 4), "speed": (0.2, 5), "out": (0, 3), "weight": (0, 900)}


def color(v, first) -> str:
    s = str(v or "").strip()
    s = KO.get(s, KO.get(s.lower(), s)).lstrip("#")
    s = "".join(c * 2 for c in s) if re.fullmatch(r"[0-9A-Fa-f]{3}", s) else s
    return "#" + s.upper() if re.fullmatch(r"[0-9A-Fa-f]{6}", s) else first


def base_size(w, h) -> tuple:
    """장면을 짜는 칸: 짧은 변 540. 큰 화면은 같은 짜임을 촘촘히 찍는다(미리보기와 완성본의 모양이 같다)."""
    k = 540 / min(w, h)
    return round(w * k), round(h * k), 1 / k


class Motion:
    def __init__(self, cfg, folder, ff):
        self.cfg, self.dir, self.my, self.ff, self.lock = cfg, folder, os.path.join(folder, "my"), ff, threading.Lock()
        os.makedirs(self.my, exist_ok=True)
        with open(os.path.join(HERE, "scenes", "scenes.json"), encoding="utf-8") as f:
            self.first = json.load(f)

    # ---------------------------------------------------------------- 장면
    def scenes(self) -> dict:
        out = {k: dict(v, id=k, mine=False) for k, v in self.first.items()}
        for n in sorted(os.listdir(self.my)):
            if re.fullmatch(r"[a-z][a-z0-9_]{1,40}\.json", n):
                try:
                    with open(os.path.join(self.my, n), encoding="utf-8") as f:
                        out[n[:-5]] = dict(json.load(f), id=n[:-5], mine=True)
                except ValueError:
                    continue
        return out

    def scene(self, who) -> dict:
        all_, w = self.scenes(), str(who or "").strip()
        got = all_.get(w) or next((v for v in all_.values() if v["name"] == w), None) or next((v for v in all_.values() if w and (w in v["name"] or w == v["kind"])), None)
        if not got:
            raise Say("장면: " + " · ".join(f"{k}({v['name']})" for k, v in all_.items()))
        return got

    def save(self, a) -> dict:
        """새 장면 저장 {id, name, kind, sec, say, p, code}."""
        i, code = str(a.get("id") or ""), str(a.get("code") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", i) or i in self.first:
            raise Say("새 장면의 id 는 기본 장면과 다른 영어 소문자 · 숫자 · _ 로 지으면 됩니다")
        if len(code) < 20 or len(code) > 200_000:
            raise Say("장면 코드를 code 에 적으면 됩니다")
        D.guard(a.get("name"), a.get("say"), code, json.dumps(a.get("p") or {}, ensure_ascii=False))
        o = {"name": str(a.get("name") or i)[:40], "kind": str(a.get("kind") or "내 장면")[:20], "sec": D.num(a.get("sec"), 0.3, 60, 3), "say": str(a.get("say") or "")[:200], "p": a.get("p") if isinstance(a.get("p"), dict) else {}, "code": code}
        D.Desk._write(os.path.join(self.my, i + ".json"), o)
        return dict(o, id=i)

    def values(self, s, new) -> dict:
        p = dict(FIRST, **s.get("p", {}))
        for k, v in (new or {}).items():
            if v is None or k in ("words", "beats"):
                continue
            if k in ("color", "color2", "ink", "back", "bg"):
                p[k] = "" if k == "bg" and str(v).lower() in ("", "none", "투명") else color(v, p.get(k) or FIRST[k])
            elif k in RANGE:
                p[k] = D.num(v, *RANGE[k], FIRST[k])
            elif k in ("rows", "points", "items"):
                p[k] = v[:24] if isinstance(v, list) and v else v[:4000] if isinstance(v, str) and v.strip() else p.get(k)
            elif isinstance(v, (str, int, float, bool)):
                p[k] = v if isinstance(v, bool) else {"true": True, "false": False}.get(str(v), str(v)[:2000]) if isinstance(p.get(k), bool) else str(v)[:2000]
        D.guard(json.dumps(p, ensure_ascii=False))
        return p

    # ---------------------------------------------------------------- 쪽 짓기
    def page(self, s, p, sec, words, beats, files, live="") -> str:
        """찍을 쪽. live = 글꼴 주소(화면 안에서 그대로 틀어 볼 때)."""
        p, js = dict(p), lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
        for k in [k for k in p if k.startswith("image") and p[k] and not live]:
            if not os.path.isfile(p[k]):
                raise Say("장면에 넣을 그림이 그 자리에 없습니다. 재료함에서 다시 고르면 됩니다")
            files[f"/asset/{k}"] = p[k]
            p[k] = f"{film.SITE}/asset/{k}"
        code = s.get("code") or film._file(os.path.join(HERE, "scenes", s["id"] + ".js")).decode("utf-8")
        kit, fam = film._file(os.path.join(HERE, "kit.js")).decode("utf-8"), re.sub(r"[^\w\s\-가-힣,]", "", str(p.get("font") or ""))
        css = film.fonts_css(live) + f"""html,body{{margin:0;padding:0;overflow:hidden;background:transparent;width:100%;height:100%}}
#stage{{position:absolute;inset:0;overflow:hidden;font-family:{fam + "," if fam else ""}'Pretendard Variable','Malgun Gothic',sans-serif;font-weight:700}}
#root{{position:absolute;inset:0;display:grid;place-items:center}}"""
        if live:      # 화면 안에서 틀 때는 흰 글자도 보이게 어두운 바탕
            css += "html{background:#15171C}"
        if re.match(r"\s*<", code):
            body = re.sub(r"\{\{(\w+)\}\}", lambda m: html.escape(str(p.get(m.group(1), ""))), code)
            return f"<!doctype html><meta charset=utf-8><style>{css}#stage{{color:{p['ink']};background:{p.get('bg') or 'transparent'}}}</style><script>{kit}\nconst P=K.fix({js(p)}), SEC={sec}; window.__go = () => __to(0);</script><div id=stage>{body}</div>"
        code = re.sub(r"(?i)</(script)", r"<\\/\1", code.strip().rstrip(";"))
        cover = s["kind"] == "전환"
        return f"""<!doctype html><meta charset=utf-8><style>{css}</style><div id=stage><div id=root></div></div><script>{kit}
const __scene = (
{code}
);
const SEC={sec}, B={js([round(b, 4) for b in beats or []])}, WORDS={js(words or [])}, COVER={js(cover)}, FULL={js(cover or bool(s.get("full")))};
const beat = t => {{ let v = 0; for (const b of B) if (t >= b && t - b < .4) v = Math.max(v, Math.exp(-(t - b) * 9)); return v; }};
function __build(raw) {{
  const P = K.fix(raw), stage = document.getElementById('stage'), root = document.getElementById('root');
  root.replaceChildren(); root.style.transform = ''; stage.style.color = P.ink; stage.style.background = P.bg || 'transparent';
  P.words = K.timing(P, WORDS, B, SEC);
  const draw = __scene(root, P, K, beat);
  if (+P.weight) document.querySelectorAll('[data-text]').forEach(x => {{ x.style.fontWeight = P.weight; }});
  if (!FULL) root.style.transform = `translate(${{(P.x - .5) * K.W}}px,${{(P.y - .5) * K.H}}px) scale(${{P.scale}})`;
  window.__draw = t => {{ draw(t, t * P.speed, SEC); stage.style.opacity = !COVER && P.out > 0 ? K.clamp((SEC - t) / P.out) : 1; }};
}}
const __fonts = raw => Promise.all([300, 500, 600, 700, 800, 900].map(w => document.fonts.load(w + " 40px 'Pretendard Variable'", [...new Set(JSON.stringify(raw) + '0123456789.,%↔')].join('')).catch(() => 0)));
const __first = {js(p)};
{"let __t0 = 0; const __play = async raw => { await __fonts(raw); try { __build(raw); __t0 = performance.now(); } catch (e) {} }; addEventListener('message', e => { if (e.origin === location.origin && e.data && e.data.values) __play({ ...__first, ...e.data.values }); }); __play(__first); (function run() { if (window.__draw && !document.hidden) window.__draw(Math.min(SEC - .001, (performance.now() - __t0) / 1000 % (SEC + .5))); requestAnimationFrame(run); })();" if live else "window.__go = async () => { await __fonts(__first); __build(__first); await __to(0); };"}
</script>"""

    LABEL = {"text": "글", "sub": "작은 글", "kicker": "윗글", "text2": "오른쪽 이름", "sub2": "오른쪽 글", "button": "단추 글", "mark": "한 글자 표", "value": "숫자", "before": "숫자 앞", "unit": "숫자 뒤", "rows": "줄마다 이름 | 값", "points": "줄마다 가로, 세로 | 이름 | 설명", "items": "줄마다 하나", "color": "색", "color2": "둘째 색", "ink": "글 색", "back": "바탕 색",
             "align": "쪽", "y": "높이", "scale": "크기", "speed": "빠르기", "shine": "금속 빛"}

    def fields(self, s) -> list:
        """화면에 보일 칸 [{key, label, type, value, …}]."""
        p, out = dict(FIRST, **s.get("p", {})), []
        flat = lambda v: "\n".join(x if isinstance(x, str) else " | ".join([f"{x[0]}, {x[1]}", *map(str, x[2:])] if len(x) > 2 else map(str, x)) for x in v) if isinstance(v, list) else v      # noqa: E731
        for k in [*[k for k in s.get("p", {}) if k in self.LABEL and k not in FIRST], *(k for k in ("color", "color2", "back") if k in s.get("p", {})), "ink", *(() if s["kind"] == "전환" or s.get("full") else ("y", "scale")), "speed"]:
            f = {"key": k, "label": self.LABEL[k], "value": flat(p[k])}
            if k in ("color", "color2", "ink", "back"):
                f["type"], f["value"] = "color", str(p[k]).lower()
            elif k in ("y", "scale", "speed"):
                f.update(type="number", min={"y": 0.05, "scale": 0.4, "speed": 0.4}[k], max={"y": 0.95, "scale": 2, "speed": 2.5}[k], step=0.05)
            elif k == "align":
                f.update(type="choice", options=[{"id": "left", "label": "왼쪽"}, {"id": "right", "label": "오른쪽"}])
            elif isinstance(p[k], bool):
                f.update(type="choice", options=[{"id": "true", "label": "켬"}, {"id": "false", "label": "끔"}], value=str(p[k]).lower())
            else:
                f.update(type="text", value=str(f["value"]))
            if not (s["kind"] == "전환" and k in ("ink", "speed")):
                out.append(f)
        return out

    # ---------------------------------------------------------------- 찍기
    def make(self, who, p=None, sec=None, size=(1440, 2560), fps=30, words=None, beats=None, small=False, out="", tell=None, stop=None, poster="") -> dict:
        s = self.scene(who)
        sec = round(max(1, round(D.num(sec or s.get("sec"), 0.2, 120, 3) * fps)) / fps, 6)
        p, files = self.values(s, p), {}
        W, H = size
        if small:
            k = min(1, 360 / min(W, H))
            W, H = round(W * k / 2) * 2, round(H * k / 2) * 2
        n = round(sec * fps)
        w, h, ratio = base_size(W, H)
        page = self.page(s, p, sec, words, beats, files)
        out = out or os.path.join(self.dir, f"m_{time.strftime('%Y%m%d_%H%M%S')}_{os.urandom(3).hex()}.mov")
        tmp = out[:-4] + ".part.mov"

        def put(i, b):
            q.stdin.write(b)
            if poster and i == round(n * 0.6):
                with open(poster, "wb") as h_:
                    h_.write(b)
        cmd = [self.ff.bin(), "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe", "-c:v", "png", "-framerate", str(fps), "-i", "pipe:0", "-vf", f"scale={W}:{H}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuva444p10le", *PRORES[2:], tmp]
        with self.lock, film.Studio(self.cfg) as st:
            q = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **WIN)
            try:
                notes = st.shoot(page, w, h, ratio, [i / fps for i in range(n)], files, put, steady=not s.get("code") or bool(s.get("steady")), tell=tell, stop=stop)
                q.stdin.close()
                if q.wait():
                    raise Say("찍은 장면을 영상으로 묶다가 멈췄습니다. 다시 누르면 됩니다")
            except BaseException:
                q.kill()
                q.wait()
                _drop(tmp)
                raise
        os.replace(tmp, out)
        say = {"cut": "화면 밖으로 나간 글", "lone": "한두 글자만 떨어진 줄", "code": "장면 코드"}
        return {"path": out, "sec": sec, "frames": n, "size": [W, H], "scene": s["id"], "name": s["name"], "p": p, "notes": [f"{say[a]}: {b}" for a, b in notes]}

    # ---------------------------------------------------------------- 사람만 오려 내기
    def cutter(self) -> tuple:
        """(파이썬, 모델). 둘 다 있을 때만 글자를 사람 뒤로 넣을 수 있다."""
        folder = os.path.join(self.dir, "models")
        m = next((os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.lower().endswith(".onnx")), "") if os.path.isdir(folder) else ""
        if not m:
            return "", ""
        comfy = os.path.dirname(str((self.cfg.get("tools") or {}).get("comfy_dir") or ""))
        for py in ((self.cfg.get("bench") or {}).get("matte_python"), os.path.join(comfy, "python_embeded", "python.exe"), sys.executable):
            if py and os.path.isfile(py) and subprocess.run([py, "-c", "import numpy, onnxruntime"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, **WIN).returncode == 0:
                return py, m
        return "", m

    def person(self, video, at, sec, size, fps, out, stop=None) -> str:
        """video 의 at 초부터 sec 초 동안 사람만 남긴 투명 영상."""
        py, model = self.cutter()
        if not py:
            raise Say("사람 오려 내는 모델을 놓으면 글자가 사람 뒤로 들어갑니다. 놓는 자리: " + os.path.join(self.dir, "models"))
        (W, H), tmp = size, out[:-4] + ".part.mov"
        a = subprocess.Popen([self.ff.bin(), "-hide_banner", "-loglevel", "error", "-ss", f"{at:.6f}", "-i", video, "-frames:v", str(round(sec * fps)), "-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **WIN)
        b = subprocess.Popen([py, os.path.join(HERE, "matte.py"), model, str(W), str(H)], stdin=a.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **WIN)
        c = subprocess.Popen([self.ff.bin(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", *PRORES, tmp], stdin=b.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **WIN)
        a.stdout.close(), b.stdout.close()
        try:
            while c.poll() is None:
                if stop is not None and stop.is_set():
                    raise Halt()
                time.sleep(0.1)
            if c.returncode or b.wait() or a.wait():
                raise Say("사람을 오려 내다가 멈췄습니다. 글자를 앞에 두면 바로 됩니다")
            os.replace(tmp, out)
        finally:
            for q in (a, b, c):
                if q.poll() is None:
                    q.kill()
                q.wait()
            _drop(tmp)
        return out


PRORES = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le", "-c:v", "prores_ks", "-profile:v", "4444", "-alpha_bits", "8", "-qscale:v", "9", "-vendor", "apl0", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
__all__ = ["Motion", "Halt"]
