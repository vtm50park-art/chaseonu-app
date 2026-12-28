#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""10판 도우미 — 손 명령 안에서 「앱이 그림 엔진을 켜 줘」 라고 부탁하고 다 켜질 때까지 기다린다(comfy_swap.py 가 만든 폴더의 파일로).

사용: python comfy_on.py <폴더> on|show
끝값 0 = 켜졌음(또는 이미 켜져 있음) · 1 = 앱이 켜지 못함 → 부른 쪽이 원래 명령을 그대로 돌린다.
"""
import json
import os
import sys
import time


def main():
    d, what = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "on")
    key = f"{os.getpid()}{int(time.time() * 1000) % 1000000}"
    done = os.path.join(d, "done." + key)
    try:
        open(os.path.join(d, "want." + key), "w").close()
        while not os.path.exists(done):
            if time.time() - os.path.getmtime(os.path.join(d, "alive")) > 20:      # 앱이 없어짐
                return 1
            time.sleep(0.1)
        with open(done, encoding="utf-8") as f:
            r = json.load(f)
        if r["ok"] and what == "show":
            import webbrowser
            with open(os.path.join(d, "url"), encoding="utf-8") as f:
                webbrowser.open(f.read().strip())
        return 0 if r["ok"] else 1
    except (OSError, ValueError, KeyError):
        return 1


if __name__ == "__main__":
    sys.exit(main())
