#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""시험을 파일별로 나눠 나란히 돌린다.

  python house/tests/run.py                 전부
  python house/tests/run.py chrome store    이름에 그 말이 든 파일만
  python house/tests/run.py chrome -n 10    같은 시험을 열 번 이어서(가끔 틀리는 것을 찾을 때)
  python house/tests/run.py -j 2            둘씩만 나란히(처음 값은 코어 수의 절반, 2~6)

크롬을 켜는 시험은 무거워 하나씩만 돈다. 틀린 파일만 끝에 까닭을 보여 준다."""
import argparse
import glob
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
HEAVY = ("chrome", "motion", "bench", "follow")


def one(path, turn, heavy):
    name = os.path.basename(path)[:-3]
    with heavy if any(h in name for h in HEAVY) else threading.Lock():
        t = time.time()
        r = subprocess.run([sys.executable, "-W", "ignore", "-m", "unittest", "discover", "-s", HERE, "-p", os.path.basename(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    n = next((x for x in reversed(r.stdout.splitlines()) if x.startswith("Ran ")), "시작하지 못함")
    print(f"{'됨  ' if r.returncode == 0 else '안 됨'} {name}{f' ({turn}번째)' if turn else ''} · {n} · {time.time() - t:.0f}초", flush=True)
    return r.returncode, name, r.stdout


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("words", nargs="*")
    p.add_argument("-n", type=int, default=1)
    p.add_argument("-j", type=int, default=max(2, min(6, (os.cpu_count() or 4) // 2)))
    a = p.parse_args()
    files = [f for f in sorted(glob.glob(os.path.join(HERE, "test_*.py")), key=os.path.getsize, reverse=True) if "def test" in open(f, encoding="utf-8").read() and (not a.words or any(w in os.path.basename(f) for w in a.words))]
    t, heavy = time.time(), threading.Lock()
    with ThreadPoolExecutor(a.j) as pool:
        out = [x.result() for x in [pool.submit(one, f, k if a.n > 1 else 0, heavy) for k in range(1, a.n + 1) for f in files]]
    bad = [x for x in out if x[0]]
    for _c, name, text in bad:
        print(f"\n===== {name}\n" + text[text.find("====="):][-6000:])
    print(f"\n{len(out) - len(bad)}/{len(out)} 파일 됨 · {time.time() - t:.0f}초")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
