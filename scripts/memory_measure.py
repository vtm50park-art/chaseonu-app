#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""방 옮김 · 한글 실제 토큰 · 첫 글자까지 걸리는 시간 재기 — 메인 PC(M5)에서 한 번 돌리는 읽기 전용 대본.

  py -3 C:\\chaseonu\\app\\scripts\\memory_measure.py                 (앱 폴더의 config.json 을 읽는다)
  … --only log,token,first   --sizes 3000,8000,15000,30000   --log <기록 파일>

하는 일: ① 앱 기록에서 방 옮김(번수·까닭·크기)과 두뇌가 알려 준 토큰 숫자만 뽑기 ② 시험용으로 지어낸 글을 올라마(이 PC 안)에만 보내 한글 한 글자가 몇 토큰인지 재기 ③ 글 길이마다 첫 글자까지 몇 초인지 재기
하지 않는 일: 대화·장부·data 폴더를 열지 않는다 · 대화 글을 읽거나 찍지 않는다(허용한 숫자 칸만) · 파일을 만들지 않는다 · 설정과 모델 길이(num_ctx)를 바꾸지 않는다 · 인터넷에 나가지 않는다. 표준 라이브러리만.
"""
import argparse
import http.client
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

NUM = ("auto", "size", "limit", "orders", "prompt", "answer", "img", "model_ctx", "num_ctx", "est", "new", "left")
WORDS = "바다 하늘 산책 겨울 도시 기차 우산 커피 음악 영화 편지 노을 새벽 시장 가게 골목 사진 글씨 색깔 여백".split()
KINDS = {
    "한글 대화": lambda n: made(n, lambda i: f"{WORDS[i % 20]} 이야기는 {WORDS[(i * 7) % 20]} 쪽과 결이 비슷해서 그대로 두었습니다. "),
    "숫자·기호 표": lambda n: made(n, lambda i: f"{i:03d},{i * 7919 % 100000}-{i % 97}/{i + 1}; "),
    "영문": lambda n: made(n, lambda i: f"the {['river', 'window', 'station', 'letter'][i % 4]} stays quiet in the morning. "),
}


def made(n, f):
    out, i, k = [], 0, 0
    while k < n:
        out.append(f(i))
        k += len(out[-1])
        i += 1
    return "".join(out)[:n]


def est(t):
    return (len(t.encode("utf-8")) + 1) // 2


def head(t):
    print(f"\n== {t} ==", flush=True)


def read_log(cfg, app_dir, extra):
    head("① 앱 기록(숫자만)")
    c = [Path(extra)] if extra else ([Path(str(cfg["log_file"]))] if cfg.get("log_file") else []) + [d / n for d in (app_dir.parent / "logs", app_dir / "logs") for n in ("chaseonu-app.out.log.1", "chaseonu-app.out.log")]
    files = [p for p in dict.fromkeys(c) if p.is_file()]
    if not files:
        return print("기록 파일을 찾지 못했습니다. --log <파일> 로 알려 주세요.")
    moves, brain, starts, full, days = [], [], 0, 0, set()
    for p in files:
        with open(p, encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d|-(?= ))\S* (\w+)", ln[:80])      # 56판부터 시각은 켜짐·꺼짐·오류 줄에만(나머지는 「-」)
                if not m:
                    continue
                kv = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)\b", ln[:600]) if k in NUM}
                if m.group(1) != "-":
                    days.add(m.group(1)[:10])
                if m.group(2) == "room_move":
                    moves.append((m.group(1), kv))
                elif m.group(2) == "brain" and kv.get("prompt"):
                    brain.append(kv["prompt"])
                elif m.group(2) == "room_ctx":
                    starts += 1
                elif m.group(2) == "room_full":
                    full += 1
    a = [k for _t, k in moves if k.get("auto")]
    print(f"날 수(켜짐·꺼짐·오류 줄로 셈) {len(days)} · 방 옮김 {len(moves)}번(저절로 {len(a)} · 손으로 {len(moves) - len(a)}) · 맥락 길이를 다시 잰 번수(켜질 때마다 한 번쯤) {starts} · 맥락이 꽉 찬 요청 {full}")
    print("때 | 저절로 | 그때 크기(어림) | 한도")
    for t, k in moves[-30:]:
        print(f"{t} | {k.get('auto', '모름')} | {k.get('size', '모름')} | {k.get('limit', '모름')}")
    if brain:
        s = sorted(brain)
        print(f"두뇌가 읽은 실제 토큰: {len(s)}번 · 가운데 {s[len(s) // 2]:,} · 가장 큰 값 {s[-1]:,} (num_ctx {int(cfg.get('num_ctx') or 16384):,})")


class Ollama:
    def __init__(self, cfg):
        u = urllib.parse.urlparse(cfg.get("ollama_url") or "http://127.0.0.1:11434")
        if u.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise SystemExit("올라마가 이 PC 안에 있지 않아 재지 않습니다.")
        if not cfg.get("model"):
            raise SystemExit("config.json 에 model 이 없습니다. --model 로 알려 주세요.")
        self.at, self.model, self.ctx = (u.hostname, u.port or 11434), cfg["model"], int(cfg.get("num_ctx") or 16384)

    def ask(self, text):
        """(읽은 토큰, 첫 글자까지 초, 올라마가 잰 읽기 초)"""
        c = http.client.HTTPConnection(*self.at, timeout=900)
        t0, first = time.time(), None
        try:
            c.request("POST", "/api/chat", json.dumps({"model": self.model, "messages": [{"role": "user", "content": text}], "stream": True, "think": False, "options": {"num_ctx": self.ctx, "num_predict": 4}}).encode("utf-8"), {"Content-Type": "application/json"})
            r = c.getresponse()
            if r.status != 200:
                return None, None, None
            for ln in r:
                o = json.loads(ln)
                if first is None and (o.get("message") or {}).get("content"):
                    first = time.time() - t0
                if o.get("done"):
                    return o.get("prompt_eval_count"), round(first or time.time() - t0, 1), round((o.get("prompt_eval_duration") or 0) / 1e9, 1)
        finally:
            c.close()
        return None, None, None


def tokens(ol):
    head("② 한 글자가 몇 토큰인가(지어낸 글)")
    base = ol.ask("가")[0] or 0
    print("갈래 | 글자 | 앱의 어림 | 실제 토큰 | 글자당 | 실제÷어림")
    worst = 0
    for k, f in KINDS.items():
        t = f"{time.time_ns()} " + f(3000)              # 앞부분을 기억해 둔 것과 섞이지 않게 첫머리를 매번 다르게
        n = ol.ask(t)[0]
        if not n:
            print(f"{k} | {len(t)} | {est(t)} | 모름 | 모름 | 모름")
            continue
        n -= max(0, base - 1)
        worst = max(worst, n / est(t))
        print(f"{k} | {len(t)} | {est(t)} | {n} | {n / len(t):.2f} | {n / est(t):.2f}")
    print("뜻: 「실제÷어림」 이 1 보다 작으면 앱이 실제보다 크게 세고 있는 것이고, 앱은 다섯 번 재 본 뒤 스스로 맞춥니다. 1 보다 크면 그 갈래는 앱이 작게 세는 글입니다." if worst else "올라마가 숫자를 알려 주지 않아 재지 못했습니다.")


def first(ol, sizes):
    head(f"③ 글 길이마다 첫 글자까지(num_ctx {ol.ctx:,})")
    print("글자 | 실제 토큰 | 첫 글자까지 초 | 그중 읽기 초 | 1초에 읽는 토큰")
    for n in sizes:
        t = f"{time.time_ns()} " + KINDS["한글 대화"](n)
        if est(t) * 1.0 > ol.ctx * 1.4:
            print(f"{n} | num_ctx 를 넘을 수 있어 건너뜀")
            continue
        k, a, b = ol.ask(t)
        print(f"{n} | {k or '모름'} | {a if a is not None else '모름'} | {b or '모름'} | {int(k / b) if k and b else '모름'}")
    print("뜻: 앞 대화 원문의 설정 상한은 room.past_max(기본 16000, 한글 약 10,600자)입니다. 10,600자 줄의 초가 너무 길면 그 값을 줄이면 됩니다.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    app = Path(__file__).resolve().parent.parent
    p = argparse.ArgumentParser()
    p.add_argument("--config", default=str(app / "config.json"))
    p.add_argument("--only", default="log,token,first")
    p.add_argument("--sizes", default="1500,5000,10600,16000")
    p.add_argument("--log", default="")
    p.add_argument("--model", default="")
    a = p.parse_args()
    try:
        cfg = json.loads(Path(a.config).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        print("config.json 을 읽지 못해 기본값으로 봅니다.")
        cfg = {}
    if a.model:
        cfg["model"] = a.model
    only = a.only.split(",")
    if "log" in only:
        read_log(cfg, app, a.log)
    if "token" in only or "first" in only:
        ol = Ollama(cfg)
        try:
            if "token" in only:
                tokens(ol)
            if "first" in only:
                first(ol, [int(x) for x in a.sizes.split(",") if x.strip().isdigit()])
        except (OSError, ValueError, http.client.HTTPException) as e:
            print(f"올라마에 물어보지 못했습니다({type(e).__name__}).")


if __name__ == "__main__":
    main()
