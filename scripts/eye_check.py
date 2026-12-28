#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""51판 — 지금 두뇌가 크롬 화면 그림을 볼 수 있는지 재기(읽기 전용, 1분 안쪽으로 어림).

  py -3 <앱 폴더>\\scripts\\eye_check.py

- 앱이 지어낸 그림(빨간 네모 하나) 두 장만 보낸다. 대화·기억·기록·화면은 열지 않는다(CS-PRIV-01).
- config.json 에서는 올라마 주소 · 두뇌 · num_ctx · generation 숫자만 읽는다. 아무것도 쓰거나 바꾸지 않는다.
"""
import http.client
import json
import sys
import time
import urllib.parse
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
import screen_eye  # noqa: E402


class Mini:
    def __init__(self, c):
        u = urllib.parse.urlsplit(str(c.get("ollama_url") or "http://127.0.0.1:11434"))
        self.cfg = {"model": str(c.get("model") or "")}
        self.up_base, self.up_host = u.path.rstrip("/"), u.hostname or "127.0.0.1"
        self.upstream_conn = lambda: http.client.HTTPConnection(self.up_host, u.port or 80, timeout=120)
        g = {k: v for k, v in (c.get("generation") or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "num_predict_once"}
        self.gen_options = lambda _s: dict(g, num_ctx=int(c.get("num_ctx") or 16384))
        kv = {}
        self.db = type("D", (), {"get": lambda _s, k: kv.get(k), "set": lambda _s, k, v: kv.__setitem__(k, v)})()
        self.log = lambda *_a, **_k: None


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    e = screen_eye.ScreenEye(Mini(json.loads((APP / "config.json").read_text(encoding="utf-8-sig"))), time.time)
    t0, st = time.time(), e.state()
    if st["see"]:
        print({"px": "봅니다. 자리를 그림의 점으로 말하고, 두 번 다 맞혔습니다", "1000": "봅니다. 자리를 0~1000 비율로 말하고, 두 번 다 맞혔습니다(앱이 알아서 바꿉니다)",
               "off": "그림은 보지만 자리를 틀리게 말합니다. 마우스로 그림판을 다루는 일은 자주 빗나갈 수 있습니다"}[st["unit"]])
    else:
        print({"blind": "보지 못합니다", "far": "두뇌가 이 PC 밖에서 돌아 그림을 보내지 않습니다", "unknown": "두뇌가 대답하지 않아 재지 못했습니다"}[st["why"]])
        if st["why"] == "blind":
            print("이 PC 에 있는, 그림을 보는 두뇌:", " · ".join(e.others()) or "없음")
    print(f"걸린 시간 {time.time() - t0:.0f}초")


if __name__ == "__main__":
    main()
