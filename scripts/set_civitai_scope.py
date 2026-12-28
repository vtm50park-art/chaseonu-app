#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""설정 한 칸만 바꾼다: tools.civitai_nsfw = "true". 미성년으로 표시된 것은 이 값과 상관없이 늘 빠진다.

  python set_civitai_scope.py <config.json 경로>
다른 칸은 값이 그대로인지 견준 뒤에만 바꿔 쓴다. 설정 값은 화면에 찍지 않는다(열쇠가 들어 있을 수 있음)."""
import json
import os
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    if len(sys.argv) != 2:
        print("멈춤: 설정 파일 경로를 하나 적어 주세요")
        return 1
    p = os.path.realpath(sys.argv[1])                     # 바로가기면 진짜 파일을 고친다
    try:
        raw = open(p, "rb").read()
        o = json.loads(raw.decode("utf-8-sig"))
        assert isinstance(o, dict) and isinstance(o.get("tools", {}), dict)
    except Exception as e:  # noqa
        print(f"멈춤: 설정 파일을 읽지 못해 그대로 두었습니다({type(e).__name__})")
        return 1
    if o.get("tools", {}).get("civitai_nsfw") == "true":
        print("설정: 성인 등급 찾기가 이미 켜져 있습니다 · 다른 것 0개")
        return 0
    old = json.loads(json.dumps(o))
    o.setdefault("tools", {})["civitai_nsfw"] = "true"
    try:
        out = json.dumps(o, ensure_ascii=False, indent=2).encode("utf-8")
    except UnicodeEncodeError:
        out = json.dumps(o, indent=2).encode("ascii")
    new = json.loads(out)
    new["tools"].pop("civitai_nsfw")
    old.setdefault("tools", {}).pop("civitai_nsfw", None)
    if new != old:
        print("멈춤: 다른 칸이 달라질 뻔해 그대로 두었습니다")
        return 1
    with open(p + ".tmp", "wb") as f:
        shutil.copymode(p, p + ".tmp")
        f.write(out)
    os.replace(p + ".tmp", p)
    print("설정: 성인 등급 찾기를 켰습니다 · 다른 것 0개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
