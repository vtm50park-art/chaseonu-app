# -*- coding: utf-8 -*-
"""가져온 작업 틀 살피기 — 이 엔진에 없는 부품, 코드를 돌리거나 바깥과 이어지는 부품, 폴더 밖을 건드리는 값. 살피기만 하고 돌리지 않는다."""
from __future__ import annotations

import hashlib
import json
import re

import flows

from . import guard

_RUN = re.compile(r"(?i)exec|eval|python|(?<![a-z])script|shell|command|subprocess|(?<![a-z])cmd(?![a-z])|run[\W_]*code|custom[\W_]*code|lambda|javascript|(?<![a-z])js(?![a-z])|pip(?![a-z])|install")
_NET = re.compile(r"(?i)download|(?<![a-z])url(?![a-z])|http|webhook|api[\W_]*(?:key|call|request)|ftp|upload|discord|telegram|openai|gemini|claude|civitai|huggingface|remote|s3(?![a-z0-9])")
_TEXT = re.compile(r"(?i)__import__|import\s+(?:os|sys|subprocess|socket|shutil|requests|urllib)|subprocess\.|os\.(?:system|popen|remove)|eval\s*\(|exec\s*\(|powershell|cmd\.exe|curl\s+-|wget\s")
_FILE = re.compile(r"(?i)^(?:[a-z]:[\\/]|\\\\|/)|(?:^|[\\/])\.\.(?:[\\/]|$)")


def _models(wf) -> list:
    """작업 틀이 부르는 모델 파일 이름."""
    return sorted({v.replace("\\", "/") for n in wf.values() for v in n["inputs"].values() if isinstance(v, str) and re.search(r"(?i)\.(safetensors|gguf|ckpt|pth?|sft|onnx)$", v)})


def check(o, info) -> dict:
    """{wf, unknown:[없는 부품], risky:[{node,why}], models:[파일], ok, hash}. info = 엔진의 /object_info(꺼져 있으면 빈 것)."""
    wf, lost = flows.to_api(o, info)
    if not wf and not lost:
        raise ValueError("작업 틀이 아닙니다")
    guard.graph(wf)
    risky = []
    for n in wf.values():
        c = n["class_type"]
        core = str((info.get(c) or {}).get("python_module") or "").startswith(("nodes", "comfy_extras"))
        if not core and _RUN.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", c)):
            risky.append({"node": c, "why": "코드를 돌리는 부품"})
        elif not core and _NET.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", c)):
            risky.append({"node": c, "why": "바깥과 이어지는 부품"})
        for v in n["inputs"].values():
            if isinstance(v, str) and _TEXT.search(v):
                risky.append({"node": c, "why": "값에 코드가 들어 있음"})
            elif isinstance(v, str) and len(v) < 400 and _FILE.search(v) and not v.startswith("//"):
                risky.append({"node": c, "why": "폴더 밖의 파일을 가리킴"})
    seen, out = set(), []
    for x in risky:
        if (x["node"], x["why"]) not in seen:
            seen.add((x["node"], x["why"]))
            out.append(x)
    return {"wf": wf, "unknown": lost, "risky": out, "models": _models(wf), "ok": not lost and not out, "looked": bool(info), "hash": mark(wf)}


def mark(wf) -> str:
    return hashlib.sha256(json.dumps(wf, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
