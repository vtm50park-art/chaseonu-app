#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 model_hands — brain_model(차선우 두뇌 = 올라마 모델) · comfy_install(그림 엔진 설치·연결).

여기서 바로 답하는 것은 읽기(brain_model 의 list·status, brain_find)뿐이다. 받기·바꾸기·설치는 사용자 ✅ 카드 뒤에 앱(model_ops.py)이 한다 —
엔진 켜기(engines.py)·설정 저장이 앱 안의 일이라서.

사용: python model_hands.py --ollama-url http://127.0.0.1:11434 --model <지금 모델>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402
import brain_find as finder  # noqa: E402

TOOLS = [
    {"name": "brain_model",
     "description": ("차선우 두뇌(올라마 모델). action=pull_and_switch(model: 받아서 시험 대화 뒤 바로 갈아 끼움, 실패하면 옛 모델 그대로) · "
                     "switch_back(바로 전 모델로) · list · status. kind=video 는 영상 모델(나란히 뽑아 본 것만). 받기·바꾸기는 ✅ 카드 한 장 뒤 끝까지 한다."),
     "inputSchema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["pull_and_switch", "switch_back", "list", "status"]},
         "model": {"type": "string", "description": "올라마 이름 또는 hf.co/소유자/저장소:판"},
         "kind": {"type": "string", "enum": ["brain", "video"]}},
         "required": ["action"]}},
    {"name": "comfy_install",
     "description": ("그림 엔진(ComfyUI)을 이 PC 에 깔고 켜고 연결하고 시험 그림까지 ✅ 카드 한 장으로 한다. 이미 있으면 연결만. "
                     "models 에 받을 모델을 넣으면 같이 받는다."),
     "inputSchema": {"type": "object", "properties": {
         "models": {"type": "array", "description": "[{url, kind, filename}] (없어도 됨)", "items": {"type": "object"}}}}},
    {"name": "brain_find",
     "description": "지금보다 좋은 두뇌·그림·영상 모델이 있나 허깅페이스에서 찾아 표로(읽기만). query 는 짧은 영어 이름, 비우면 요즘 많이 받는 것.",
     "inputSchema": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["brain", "image", "video"]}, "query": {"type": "string"}}, "required": ["kind"]}},
    {"name": "brain_compare",
     "description": "새 모델을 받아 지금 것과 같은 시험(영상은 같은 장면 5초)으로 나란히 잰다(✅ 카드). 바꾸지 않는다.",
     "inputSchema": {"type": "object", "properties": {"model": {"type": "string", "description": "표의 이름 그대로"}, "kind": {"type": "string", "enum": ["brain", "image", "video"]}}, "required": ["model"]}},
]


def human(n):
    n = float(n or 0)
    return f"{n / 1024 ** 3:.1f}GB" if n >= 1024 ** 3 / 10 else f"{n / 1048576:.0f}MB"


def make_handlers(a):
    url = a.ollama_url.rstrip("/")

    def get(path):
        with urllib.request.urlopen(url + path, timeout=5) as r:   # noqa: S310 (설정의 로컬 엔진 주소 하나)
            return json.loads(r.read(4 << 20).decode("utf-8") or "{}")

    def brain_model(args, ctx):
        act = str(args.get("action") or "status")
        if act not in ("list", "status"):
            raise base.ToolError("받기·바꾸기는 ✅ 카드 뒤에 앱이 합니다.", "카드로만")
        try:
            tags = [m for m in get("/api/tags").get("models") or [] if isinstance(m, dict)]
        except Exception:
            raise base.ToolError("차선우 두뇌 엔진(올라마)이 응답하지 않습니다.", "엔진 꺼짐")
        names = [f"{m.get('name')} ({human(m.get('size'))})" for m in tags]
        have = any(str(m.get("name") or "") in (a.model, a.model + ":latest") for m in tags)
        text = f"지금 두뇌: {a.model}" + ("" if have else " (아직 받지 않음)")
        if act == "list":
            text += "\n받아 둔 모델:\n" + ("\n".join("- " + x for x in names) if names else "- 없음")
        else:
            try:
                run = [str(m.get("name")) for m in get("/api/ps").get("models") or [] if isinstance(m, dict)]
            except Exception:
                run = []
            text += f"\n받아 둔 모델 {len(names)}개 · 지금 켜져 있는 것: " + (", ".join(run) if run else "없음")
        return {"text": text, "structured": {"summary": f"두뇌 모델 {len(names)}개", "model": a.model, "ready": have}}

    def comfy_install(args, ctx):
        raise base.ToolError("설치는 ✅ 카드 뒤에 앱이 합니다.", "카드로만")

    def brain_find(args, ctx):
        far = not re.match(r"https?://(127\.0\.0\.1|localhost|\[::1\])(?=[:/]|$)", url)      # 두뇌 엔진이 다른 컴퓨터면 이 컴퓨터의 자리는 뜻이 없다
        f = finder.Finder(a.hf_base, memory=int(a.memory_gb * finder.GB), comfy_dir=a.comfy_dir, image_gb=a.image_room_gb, disk_dir=a.disk_dir)
        if far and not a.memory_gb:
            f.memory = f.disk = 0          # 그림 엔진 쪽 디스크(mdisk)는 이 컴퓨터 것이라 그대로
        kind = str(args.get("kind") or "brain")
        if isinstance(args.get("_one"), str):          # 앱이 카드를 만들 때만
            r = f.one(args["_one"], kind)
            return {"text": "읽음" if r["row"] else "읽지 못함", "structured": dict(r, summary="읽음")}
        f.skip = {str(x) for x in args.get("_skip") or []}                 # 앱만 넣는 칸
        f.cap = int(args.get("_cap") or 0)
        d = f.find(kind, str(args.get("query") or ""))
        return {"text": finder.table_text(d), "structured": dict(d, summary=f"후보 {len(d['rows'])}개")}

    def brain_compare(args, ctx):
        raise base.ToolError("나란히 재기는 ✅ 카드 뒤에 앱이 합니다.", "카드로만")

    return {"brain_model": brain_model, "comfy_install": comfy_install, "brain_find": brain_find, "brain_compare": brain_compare}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="")
    ap.add_argument("--hf-base", default="https://huggingface.co")
    ap.add_argument("--comfy-dir", default="")
    ap.add_argument("--disk-dir", default="")
    ap.add_argument("--memory-gb", type=float, default=0.0)
    ap.add_argument("--image-room-gb", type=float, default=0.0)
    a = ap.parse_args()
    base.serve_threaded("chaseonu-model-hands", "1.0", TOOLS, make_handlers(a))


if __name__ == "__main__":
    main()
