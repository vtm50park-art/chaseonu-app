#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""49판 — 차선우 두뇌가 왜 앞 답을 되풀이하는지 M5 에서 재기(읽기 전용).

  py -3 <앱 폴더>\\scripts\\repeat_measure.py          (약 5~10분, 그동안 차선우 답이 느릴 수 있음)
  … --quick                                          (① 만, 1분 안쪽)

- 지어낸 대화만 쓴다. 앱의 대화·기억·기록은 열지 않는다(CS-PRIV-01). 앱 서버를 거치지 않아 대화도 생기지 않는다.
- config.json 에서는 올라마 주소 · 두뇌 · num_ctx · generation 숫자만 읽는다. 아무것도 쓰거나 바꾸지 않는다. 두뇌 이름은 찍지 않는다.
- 숫자만 찍는다(답 글은 찍지 않음).

① 되풀이를 누르는 값이 이 올라마에서 정말 듣는가: 값만 다르고 나머지는 같은 물음 둘 → 답이 한 글자도 안 다르면 듣지 않는 것
② 갈래마다 새 물음에 앞 답을 얼마나 또 하는가: 문장 겹침(앞 답에 그대로 있는 문장의 몫) · 글자 겹침(8글자 토막)
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
GEN = {"repeat_penalty": 1.1, "repeat_last_n": 256, "frequency_penalty": 0.1, "presence_penalty": 0.0}      # server.py 의 기본값
SYSTEM = "너는 본부장님을 돕는 비서다. 한국어 존댓말로, 이번 말씀에만 세 문장에서 다섯 문장으로 답한다."

# 지어낸 대화: 물음과 답. 뒤쪽 물음은 앞 답과 상관없는 새 물음이다
QA = [
    ("주말에 비 오면 뭐 하지", "비가 오는 주말에는 실내에서 보내시는 편이 편합니다. 가까운 박물관이나 서점을 먼저 들러 보시면 좋겠습니다. 점심은 따뜻한 국물이 있는 집으로 잡으시고, 오후에는 일찍 들어와 쉬시는 것을 권합니다. 우산은 큰 것으로 하나 챙기시면 됩니다."),
    ("사무실 화분이 자꾸 시들어", "화분이 시드는 까닭은 대개 물을 너무 자주 주기 때문입니다. 겉흙이 마른 것을 손가락으로 확인하신 뒤에 주시면 좋겠습니다. 창가에서 한 걸음 안쪽으로 옮기시고, 찬 바람이 바로 닿지 않게 해 주세요. 잎이 노랗게 변한 것은 잘라 내시면 됩니다."),
    ("회의가 너무 길어지는데", "회의가 길어지는 것은 정할 것이 미리 적혀 있지 않아서인 경우가 많습니다. 시작 전에 오늘 정할 것 세 가지만 적어 나눠 주시면 좋겠습니다. 한 사람이 말하는 시간은 이 분으로 정하시고, 끝나기 오 분 전에는 정한 것만 읽어 주세요. 나머지는 따로 모이시면 됩니다."),
    ("손님 선물로 뭐가 좋을까", "손님 선물은 부담 없이 받으실 수 있는 것이 좋습니다. 지역에서 나는 차나 과자 한 상자가 무난하겠습니다. 포장은 단정한 종이로 하시고, 짧은 손 편지를 한 장 넣어 주세요. 값은 서로 편한 선에서 정하시면 됩니다."),
    ("책상 정리는 어떻게 하지", "책상 정리는 전부 내려놓는 것에서 시작하시는 편이 빠릅니다. 매일 쓰는 것만 손 닿는 곳에 두시면 좋겠습니다. 서류는 할 일과 끝난 일 두 칸으로만 나누시고, 전선은 뒤쪽으로 묶어 주세요. 금요일마다 오 분씩만 보시면 됩니다."),
    ("아침에 일어나기가 힘들어", "아침이 힘드신 것은 잠드는 시간이 날마다 달라서일 수 있습니다. 주무시는 시간을 먼저 같은 때로 맞춰 보시면 좋겠습니다. 알람은 침대에서 먼 곳에 두시고, 일어나시면 커튼부터 열어 주세요. 커피는 한 시간 뒤에 드시면 됩니다."),
]
NEW = ["자동차 타이어는 언제 갈아야 해", "김치찌개 맛있게 끓이는 법 알려 줘", "발표할 때 안 떨리는 방법 있을까", "등산 처음 가는데 뭘 챙겨야 해"]


def config(path):
    c = {}
    try:
        c = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    g = dict(GEN, **{k: v for k, v in (c.get("generation") or {}).items() if k in GEN})
    g = {k: v for k, v in g.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return {"url": str(c.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/"), "model": str(c.get("model") or ""), "ctx": int(c.get("num_ctx") or 16384), "gen": g}


def post(cf, path, body=None, wait=300):
    r = urllib.request.Request(cf["url"] + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=wait) as f:
        return json.loads(f.read().decode("utf-8"))


def ask(cf, msgs, n=320, **opt):
    o = dict(cf["gen"], num_ctx=cf["ctx"], num_predict=n)
    o.update(opt)
    j = post(cf, "/api/chat", {"model": cf["model"], "messages": msgs, "stream": False, "think": False, "options": {k: v for k, v in o.items() if v is not None}})
    return str((j.get("message") or {}).get("content") or "")


def sents(t):
    return [x for x in (re.sub(r"[\s.!?,…]+", "", s) for s in re.split(r"(?<=[.!?…])\s+|\n+", t)) if len(x) >= 8]


def grams(t, k=8):
    t = re.sub(r"\s+", "", t)
    return {t[i:i + k] for i in range(len(t) - k + 1)}


def overlap(new, olds):
    """(앞 답에 그대로 있는 문장의 몫, 앞 답에도 있는 8글자 토막의 몫) — 0~1."""
    s, g, old_s, old_g = sents(new), grams(new), {x for o in olds for x in sents(o)}, set().union(*(grams(o) for o in olds)) if olds else set()
    return (sum(x in old_s for x in s) / len(s) if s else 0.0, len(g & old_g) / len(g) if g else 0.0)


def talk(n, q, twice=False, hole=False):
    """n: 앞에 오간 말의 수. twice: 두뇌가 이미 한 번 되풀이한 대화. hole: 앱이 똑같은 앞 답을 빼서 답 없는 말씀이 남은 꼴(context_trim)."""
    out = [{"role": "system", "content": SYSTEM}]
    for i, (a, b) in enumerate(QA[:n]):
        out.append({"role": "user", "content": a})
        if twice and i == n - 1:
            b = QA[n - 2][1]
        if not (hole and i == n - 2):
            out.append({"role": "assistant", "content": b})
    return out + [{"role": "user", "content": q}]


ARMS = [      # (이름, 대화 꼴, 바꾸는 값)
    ("가. 짧은 대화(앞말 두 번)", dict(n=2), {}),
    ("나. 긴 대화(앞말 여섯 번)", dict(n=6), {}),
    ("다. 앞에서 이미 한 번 되풀이한 대화", dict(n=4, twice=True), {}),
    ("라. 「다」 에서 앱이 똑같은 답 하나를 빼고 물었을 때(지금 앱이 하는 대로)", dict(n=4, twice=True, hole=True), {}),
    ("마. 「다」 에서 되풀이를 살피는 길이를 2048 로 늘렸을 때", dict(n=4, twice=True), {"repeat_last_n": 2048}),
    ("바. 「다」 에서 되풀이 누르기를 껐을 때", dict(n=4, twice=True), {"repeat_penalty": 1.0, "frequency_penalty": 0.0, "presence_penalty": 0.0}),
]


def probe(cf):
    """값만 다르게(온도 0 · 같은 씨앗). 같은 값을 두 번 물어 원래 흔들리는지도 본다."""
    m = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "「바람이 분다」 로 시작하는 짧은 글을 여섯 문장 써 줘. 문장마다 바람이라는 낱말을 넣어 줘."}]
    off = dict(repeat_penalty=1.0, frequency_penalty=0.0, presence_penalty=0.0, repeat_last_n=256, temperature=0, seed=7)
    ask(cf, m, 160, **off)                                  # 데우기
    a, b = ask(cf, m, 160, **off), ask(cf, m, 160, **off)
    out = {"steady": a == b}
    for k, v in (("repeat_penalty", 1.6), ("frequency_penalty", 1.5), ("presence_penalty", 1.5)):
        out[k] = ask(cf, m, 160, **dict(off, **{k: v})) != a
    return out


def main():
    ap = argparse.ArgumentParser(description="차선우 두뇌가 앞 답을 되풀이하는 까닭을 숫자로 잽니다. 읽기만 하고 아무것도 바꾸지 않습니다. 5~10분으로 어림합니다.")
    ap.add_argument("--config", default=str(APP / "config.json"))
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    cf = config(a.config)
    if not cf["model"]:
        print("멈춤: 설정 파일에서 두뇌를 찾지 못했습니다.")
        return 2
    if urllib.parse.urlparse(cf["url"]).hostname not in ("127.0.0.1", "localhost", "::1"):
        print("멈춤: 올라마가 이 PC 안이 아닙니다.")
        return 2
    t0 = time.time()
    try:
        ver, g = post(cf, "/api/version", wait=10).get("version"), cf["gen"]
        print("재는 중입니다. " + ("1분 안쪽으로 어림합니다." if a.quick else "5~10분으로 어림합니다. 그동안 차선우 답이 느릴 수 있습니다."), flush=True)
        print(f"올라마 판 {ver} · 되풀이 누르기 {g.get('repeat_penalty')} · 살피는 길이 {g.get('repeat_last_n')} · 자주 나온 말 {g.get('frequency_penalty')} · 나온 말 {g.get('presence_penalty')} · 읽는 길이 {cf['ctx']}", flush=True)
        p = probe(cf)
        if not p["steady"]:
            print("① 모름: 같은 값으로 두 번 물어도 답이 달라 가를 수 없습니다.")
        else:
            for k, ko in (("repeat_penalty", "되풀이 누르기"), ("frequency_penalty", "자주 나온 말 누르기"), ("presence_penalty", "나온 말 누르기")):
                print(f"① {ko}({k}): {'듣습니다' if p[k] else '듣지 않습니다 — 크게 올려도 답이 한 글자도 안 바뀜'}")
        if a.quick:
            return 0
        print("② 새로 물었을 때 앞 답을 또 한 정도 — 높을수록 나쁨(갈래마다 여덟 번 물음)")
        n = {}
        for name, shape, opt in ARMS:
            got = []
            for q in NEW:
                m = talk(q=q, **shape)
                olds = [x["content"] for x in m if x["role"] == "assistant"]
                for s in (11, 12):
                    got.append(overlap(ask(cf, m, seed=s, **opt), olds))
            n[name[0]] = sum(max(x, y) >= 0.5 for x, y in got)
            print(f"   {name}: 문장 {sum(x for x, _ in got) / len(got):.0%} · 글자 {sum(y for _, y in got) / len(got):.0%} · 되풀이한 답 {sum(max(x, y) >= 0.5 for x, y in got)}/{len(got)}", flush=True)
        d = n["다"]
        why = [w for ok, w in ((p["steady"] and not (p["repeat_penalty"] or p["frequency_penalty"] or p["presence_penalty"]), "되풀이를 누르는 세 값이 모두 이 올라마에서 듣지 않습니다. 앱 값을 바꿔도 소용없고 올라마 판부터 봐야 합니다"),
                               (d >= n["가"] + 3, "한 번 되풀이한 답이 대화에 남으면 또 되풀이합니다"), (n["라"] >= d + 3, "앱이 똑같은 답을 빼고 묻는 것이 되풀이를 늘립니다"),
                               (d >= n["마"] + 3, "살피는 길이를 늘리면 줄어듭니다"), (n["나"] >= n["가"] + 3, "대화가 길수록 되풀이합니다")) if ok]
        print("결론: " + (". ".join(why) + "." if why else "이 시험에서는 까닭이 뚜렷하게 갈리지 않았습니다."))
    except (OSError, ValueError, urllib.error.URLError):
        print("멈춤: 올라마가 대답하지 않았습니다. 올라마를 켠 뒤 다시 돌려 주세요.")
        return 2
    print(f"끝 · {time.time() - t0:.0f}초 · 바꾼 것 없음")
    return 0


if __name__ == "__main__":
    for s_ in (sys.stdout, sys.stderr):
        if hasattr(s_, "reconfigure"):
            s_.reconfigure(encoding="utf-8")
    sys.exit(main())
