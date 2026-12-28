#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""사진 여러 장 · 답 끊김 재기 — 메인 PC(M5)에서 한 번 돌리는 읽기 전용 대본.

  py -3 C:\\chaseonu\\app\\scripts\\photo_measure.py                     (앱 폴더의 config.json 을 읽는다)
  … --url https://<휴대폰에서 여는 주소>                              접속 길의 요청 크기 상한도 잰다(로그인 없이 빈 자료만 보내 401 이 오는지 본다)
  … --ctx 16384,24576,32768  --rounds 2  --only log,url,photo,ctx

하는 일: ① 앱 기록에서 사진 보낸 요청의 숫자만 뽑기 ② 시험용으로 지어낸 그림을 올라마(이 PC 안)에만 보내 토큰·초 재기 ③ num_ctx 마다 첫 글자·초당 글자·그래픽 메모리 밖으로 넘친 양.
하지 않는 일: 설정·대화·data 폴더를 바꾸지 않는다 · 대화 글을 읽거나 찍지 않는다(허용한 숫자 칸만) · 파일을 만들지 않는다 · 올라마를 다시 켜지 않는다.
③ 은 두뇌를 다른 길이로 다시 올리므로 몇 분 걸리고 그동안 차선우 답이 느리다. 끝나면 원래 길이로 다시 올려 둔다. 표준 라이브러리만."""
import argparse
import base64
import http.client
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.parse
import zlib
from pathlib import Path

NUM = ("status", "ms", "img_n", "img_bytes", "img_up", "out", "in_chars", "ctx_est", "out_chars", "gen_ms", "read_n", "read_ms", "quiet_ms", "lost")
WORD = ("img_reject", "err", "result")          # 앱이 정한 코드 낱말만


def head(t):
    print(f"\n== {t} ==", flush=True)


def table(cols, rows):
    print(" | ".join(cols))
    for r in rows:
        print(" | ".join("모름" if x is None else str(x) for x in r))
    sys.stdout.flush()


# ---------------------------------------------------------------- ① 앱 기록
def logs(cfg, app_dir):
    f = str(cfg.get("log_file") or "")
    c = [Path(f)] if f else []
    for d in (app_dir.parent / "logs", app_dir / "logs"):
        c += [d / "chaseonu-app.out.log.1", d / "chaseonu-app.out.log"]
    return [p for p in c if p.is_file()]


def read_log(cfg, app_dir, extra):
    head("① 앱 기록 — 사진 보낸 요청(숫자만)")
    files = ([Path(extra)] if extra else []) or logs(cfg, app_dir)
    if not files:
        return print("기록 파일을 찾지 못했습니다. --log <파일> 로 알려 주세요.")
    rows, brain, codes, by = [], [], {}, {}
    for p in files:
        print(f"파일: {p.name} · {p.stat().st_size:,}바이트")
        with open(p, encoding="utf-8", errors="replace") as f:
            for ln in f:
                kv = {k: v for k, v in re.findall(r"(\w+)=([\w.\-/{}]+)", ln[:2000]) if k in NUM + WORD + ("path", "m", "what", "img", "prompt", "answer", "why")}
                when = (re.search(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d)?|\d\d:\d\d:\d\d", ln[:40]) or [""])[0]
                if re.search(r"\breq\b", ln[:60]) and kv.get("path") in ("/api/chat", "/api/photos") and kv.get("m") == "POST":
                    st = kv.get("status", "?")
                    codes[(kv["path"], st)] = codes.get((kv["path"], st), 0) + 1
                    if kv.get("img_n") or kv.get("img_reject") or st == "413":
                        n = kv.get("img_n", "-")
                        g = by.setdefault(n, {"요청": 0, "200": 0, "멈춤으로_끝남": 0, "화면_끊김": 0, "KB": []})
                        g["요청"] += 1
                        g["200"] += st == "200"
                        g["멈춤으로_끝남"] += kv.get("result") == "stopped"
                        g["화면_끊김"] += kv.get("lost") == "1"
                        if kv.get("img_bytes", "").isdigit():
                            g["KB"].append(int(kv["img_bytes"]) // 1024)
                        rows.append([when, n, st, kv.get("img_reject", "-"), kv.get("err", "-"), int(kv.get("img_bytes") or 0) // 1024, kv.get("ms"), kv.get("result", "-"), kv.get("out_chars", "-"), kv.get("ctx_est", "-"), kv.get("quiet_ms", "-"), kv.get("lost", "-")])
                elif re.search(r"\bbrain\b", ln[:60]) and kv.get("what"):
                    brain.append([when, kv["what"], kv.get("img"), kv.get("prompt"), kv.get("answer"), kv.get("why", "-")])
    print("응답 코드(전체): " + (" · ".join(f"{p} {s}={n}" for (p, s), n in sorted(codes.items())) or "없음"))
    table(["장수", "요청", "200", "멈춤으로 끝남", "화면 끊김(14판부터)", "사진 KB 가장 큰 값"], [[n, g["요청"], g["200"], g["멈춤으로_끝남"], g["화면_끊김"], max(g["KB"] or [0])] for n, g in sorted(by.items())])
    print("마지막 30건")
    table(["때", "장수", "응답", "거부", "오류", "KB", "ms", "끝", "답 글자", "길이 어림", "가장 긴 무소식 ms", "끊김"], rows[-30:])
    if brain:
        print("두뇌가 알려 준 진짜 토큰(14판부터, 마지막 30건)")
        table(["때", "무엇", "사진", "읽은 토큰", "쓴 토큰", "끝난 까닭"], brain[-30:])
    print("※ 접속 길(터널)이 막은 413·끊은 요청은 앱에 닿지 않아 여기에 없습니다. 13판까지는 화면이 끊긴 것도 「멈춤으로 끝남」 으로 적혔습니다.")


# ---------------------------------------------------------------- 접속 길
def knock(url, kb):
    """빈 자료 kb 를 로그인 없이 보낸다. 돌려줌: '앱'(앱이 다 받고 401) · '크기'(길이 413) · '끊김' · 응답 번호, 초."""
    u = urllib.parse.urlparse(url)
    c = (http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection)(u.hostname, u.port, timeout=90)
    t, r = time.time(), None
    try:
        c.putrequest("POST", "/api/photos")
        for k, v in (("Content-Type", "application/json"), ("X-Chaseonu", "1"), ("Content-Length", str(kb * 1024))):
            c.putheader(k, v)
        c.endheaders()
        sent = True
        try:
            for _ in range(kb // 64 + 1):
                n = min(65536, kb * 1024 - _ * 65536)
                if n > 0:
                    c.send(b"0" * n)
        except OSError:
            sent = False                      # 다 보내기 전에 닫힘 — 그래도 먼저 온 대답이 있으면 읽는다
        r = c.getresponse()
        app = False
        if "json" in (r.getheader("Content-Type") or ""):
            app = "error" in (json.loads(r.read(4096) or b"{}") or {})
        got = "크기" if r.status == 413 and not app else "앱" if app and r.status == 401 and sent else "일찍" if app else str(r.status)
    except (OSError, ValueError, http.client.HTTPException):
        got = str(r.status) if r else "끊김"
    finally:
        c.close()
    return got, round(time.time() - t, 1)


def try_url(url, here):
    head("① 접속 길의 요청 크기 상한(빈 자료, 로그인 없음)")
    names = []
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"] if os.name == "nt" else ["ps", "-eo", "comm"], capture_output=True, text=True, timeout=20).stdout.lower()
        names = [n for n in ("cloudflared", "ngrok", "tailscale", "frpc", "caddy", "nginx", "zerotier", "bore", "localtonet", "playit") if n in out]
    except Exception:  # noqa
        pass
    print("도는 터널·되받이 프로그램: " + (", ".join(names) or "아는 이름 없음"))
    if not url:
        return print("--url 이 없어 재지 않았습니다.")
    rows, reach, blocked = [], 0, None
    for kb in (100, 900, 1100, 2100, 4000, 4200, 5300, 8400, 10500, 21000):
        (a, _s), (b, sec) = knock(here, kb), knock(url, kb)      # 앱에 바로 보낸 것과 견준다
        if b == "앱":
            why, reach = "앱까지 닿음", kb
        elif b == "크기":
            why, blocked = "접속 길이 크기로 막음", blocked or kb
        elif a == "앱" and b == "끊김":
            why, blocked = "접속 길에서 끊김(앱에 바로 보내면 다 받음)", blocked or kb
        else:                                 # 앱이 다 받기 전에 거절했거나(옛 판) 앱이 꺼져 있거나 다른 까닭 — 지어내지 않는다
            why = "모름"
        rows.append([kb, a, b, why, sec])
    table(["요청 KB", "앱에 바로", "접속 길로", "뜻", "초"], rows)
    if blocked and blocked > reach:
        print(f"접속 길 상한: {reach:,}KB 는 닿고 {blocked:,}KB 는 막힘")
    elif reach == rows[-1][0]:
        print(f"접속 길 상한: {reach:,}KB 까지 없음")
    else:
        print("접속 길 상한: 모름(앱이 켜져 있고 14판 뒤의 판인지 보세요)")


# ---------------------------------------------------------------- 올라마
def picture(w, h, seed):
    """지어낸 그림(대화 화면 꼴의 네모와 줄) PNG."""
    rnd = random.Random(seed)
    boxes = [(rnd.randrange(w), rnd.randrange(h), rnd.randint(20, w // 2), rnd.randint(8, 60), rnd.randrange(40, 250)) for _ in range(60)]
    raw = bytearray()
    for y in range(h):
        row = bytearray([24]) * w
        for x0, y0, bw, bh, v in boxes:
            if y0 <= y < y0 + bh:
                e = min(w, x0 + bw)
                row[x0:e] = bytes([v]) * (e - x0)
        raw += b"\0" + row
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + ch(b"IDAT", zlib.compress(bytes(raw), 6)) + ch(b"IEND", b"")).decode()


class Ollama:
    def __init__(self, cfg):
        u = urllib.parse.urlparse(cfg.get("ollama_url") or "http://127.0.0.1:11434")
        if u.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise SystemExit("올라마가 이 PC 안에 있지 않아 재지 않습니다.")
        self.host, self.port, self.model, self.gen = u.hostname, u.port or 11434, cfg.get("model") or "hf.co/huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF:UD-IQ4_XS", {k: v for k, v in (cfg.get("generation") or {}).items() if isinstance(v, (int, float)) and k != "num_predict_once"}

    def get(self, path):
        c = http.client.HTTPConnection(self.host, self.port, timeout=20)
        try:
            c.request("GET", path)
            r = c.getresponse()
            return json.loads(r.read() or b"{}") if r.status == 200 else None
        except (OSError, ValueError, http.client.HTTPException):
            return None
        finally:
            c.close()

    def ask(self, ctx, pics, text, most=160):
        m = {"role": "user", "content": f"[시험 {random.randrange(10 ** 9)}] " + text}      # 앞 요청의 저장분을 다시 쓰지 않게 매번 다른 첫 줄
        if pics:
            m["images"] = pics
        body = {"model": self.model, "messages": [m], "stream": True, "think": False, "options": dict(self.gen, num_ctx=ctx, num_predict=most)}
        c = http.client.HTTPConnection(self.host, self.port, timeout=900)
        t0, first, last = time.time(), None, {}
        try:
            c.request("POST", "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
            r = c.getresponse()
            if r.status != 200:
                return {"err": f"http_{r.status}"}
            for ln in r:
                o = json.loads(ln) if ln.strip() else {}
                if first is None and ((o.get("message") or {}).get("content") or (o.get("message") or {}).get("thinking")):
                    first = time.time() - t0
                if o.get("done"):
                    last = o
        except (OSError, ValueError, http.client.HTTPException) as e:
            return {"err": type(e).__name__}
        finally:
            c.close()
        ev, ed = last.get("eval_count"), last.get("eval_duration")
        sec = ed / 1e9 if ed else (time.time() - t0 - first if first else None)
        return {"first": round(first, 1) if first else None, "prompt": last.get("prompt_eval_count"), "answer": ev, "why": last.get("done_reason"), "speed": round(ev / sec, 1) if ev and sec else None,
                "load": round(last["load_duration"] / 1e9, 1) if last.get("load_duration") else None}

    def ps(self):
        o = self.get("/api/ps")
        m = next((x for x in (o or {}).get("models") or [] if self.model in (x.get("name"), x.get("model"))), None)
        return m or {}


def gb(v):
    return None if v is None else round(v / 1024 ** 3, 2)


def card():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        return subprocess.run([exe, "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout.strip().splitlines()[0]
    except Exception:  # noqa
        return None


def env_now(name):
    """지금 값만 읽는다: 이 창 · 윈도우 사용자/컴퓨터 환경변수."""
    out = {"이 창": os.environ.get(name)}
    if os.name == "nt":
        import winreg
        for t, root, path in (("사용자", winreg.HKEY_CURRENT_USER, "Environment"), ("컴퓨터", winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(root, path) as k:
                    out[t] = winreg.QueryValueEx(k, name)[0]
            except OSError:
                out[t] = None
    return " · ".join(f"{k}={v or '안 정함'}" for k, v in out.items())


def brain(cfg, a, only):
    o = Ollama(cfg)
    head("올라마 지금 값(바꾸지 않음)")
    v = o.get("/api/version")
    if not v:
        return print("올라마가 대답하지 않아 재지 못했습니다.")
    print(f"판 {v.get('version')} · 앱 num_ctx {cfg.get('num_ctx')} · 그래픽카드 {card() or '모름(nvidia-smi 없음)'}")
    for k in ("OLLAMA_KV_CACHE_TYPE", "OLLAMA_FLASH_ATTENTION", "OLLAMA_NUM_PARALLEL", "OLLAMA_CONTEXT_LENGTH"):
        print(f"{k}: {env_now(k)}")
    ctx0 = int(cfg.get("num_ctx") or 16384)
    if "photo" in only:
        head(f"⑦⑧ 사진 장수별 진짜 토큰(num_ctx {ctx0}, 지어낸 그림)")
        base = o.ask(ctx0, [], "한 낱말로 답해 줘.", 8)
        rows = []
        for name, (w, h) in (("원본 738×1600", (738, 1600)), ("모델용 517×1120", (517, 1120)), ("원본 1600×1200", (1600, 1200)), ("모델용 1120×840", (1120, 840))):
            for n in (1, 2, 3, 4):
                r = o.ask(ctx0, [picture(w, h, n * 100 + w + i) for i in range(n)], "이 사진들에 보이는 것을 세 문장으로 적어 줘.")
                p = r.get("prompt")
                rows.append([name, n, p, round((p - base["prompt"]) / n) if p and base.get("prompt") else None, ctx0 - p if p else None, r.get("answer"), r.get("why") or r.get("err"), r.get("first"), r.get("speed")])
        table(["크기", "장수", "읽은 토큰", "한 장 토큰", "답에 남는 자리", "쓴 토큰", "끝난 까닭", "첫 글자 초", "초당 토큰"], rows)
        print("※ 앱은 여기에 성격·기억·앞 대화·도구 설명을 더 싣습니다(기록의 「길이 어림」).")
    if "ctx" in only:
        head("⑨ num_ctx 마다(사진 2장 모델용 크기 + 긴 글)")
        rows, best = [], None
        long = "아래 글을 읽고 세 문장으로 답해 줘. " + " ".join(f"{i}번째 줄에는 지어낸 이야기가 적혀 있다." for i in range(int(ctx0 * 0.3 / 14)))
        for ctx in [int(x) for x in a.ctx.split(",") if x.strip()]:
            for k in range(a.rounds):
                r = o.ask(ctx, [picture(517, 1120, ctx + k), picture(517, 1120, ctx + k + 7)], long)
                m = o.ps()
                size, vram = m.get("size"), m.get("size_vram")
                over = size - vram if size is not None and vram is not None else None
                rows.append([ctx, "첫 번(올리는 시간 포함)" if k == 0 else f"{k + 1}번째", r.get("prompt"), r.get("first"), r.get("load"), r.get("speed"), r.get("why") or r.get("err"), gb(size), gb(vram), gb(over), card()])
                if k == a.rounds - 1 and over == 0 and r.get("first") and r["first"] - (r.get("load") or 0) <= 10:
                    best = max(best or 0, ctx)
        table(["num_ctx", "차례", "읽은 토큰", "첫 글자 초", "그중 올리는 초", "초당 토큰", "끝난 까닭", "전체 GB", "그래픽 GB", "밖으로 넘친 GB", "그래픽카드"], rows)
        print(f"넘침 0 · 첫 글자 10초 이내인 가장 큰 값: {best or '없음(또는 재지 못함)'}")
        print("KV 캐시 종류는 올라마를 다시 켜야 바뀝니다. 바꿔 재려면: 올라마 끄기 → 환경변수 OLLAMA_FLASH_ATTENTION=1, OLLAMA_KV_CACHE_TYPE=q8_0(또는 q4_0) → 올라마 켜기 → 이 대본을 --only ctx 로 다시. 되돌리기 = 두 값을 지우고 다시 켜기.")
        r = o.ask(ctx0, [], "한 낱말로 답해 줘.", 4)
        print(f"원래 길이({ctx0})로 다시 올려 둠: {r.get('err') or '됨'}")


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    app_dir = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description="사진 여러 장 · 답 끊김 재기(읽기 전용)")
    ap.add_argument("--config", default=str(app_dir / "config.json"))
    ap.add_argument("--log", default="")
    ap.add_argument("--url", default="")
    ap.add_argument("--ctx", default="16384,24576,32768")
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--only", default="log,url,photo,ctx")
    a = ap.parse_args()
    with open(a.config, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    only = a.only.split(",")
    if "log" in only:
        read_log(cfg, app_dir, a.log)
    if "url" in only:
        try_url(a.url, f"http://127.0.0.1:{int(cfg.get('port') or 8090)}")
    if "photo" in only or "ctx" in only:
        brain(cfg, a, only)
    print("\n끝. 바꾼 것 없음.")


if __name__ == "__main__":
    main()
