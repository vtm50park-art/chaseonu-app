# -*- coding: utf-8 -*-
"""멈춘 까닭 여덟 갈래. 화면에는 까닭 하나와 할 일 하나."""
from __future__ import annotations

import json
import re

import kids

KINDS = {"model": "모델 맞음", "file": "파일 모자람", "node": "노드 모자람", "engine": "엔진 이음", "memory": "그래픽 메모리", "flow": "작업 틀", "guard": "보호", "etc": "그 밖"}
FIX = {"model": "맞는 모델로 바꾸거나 그 LoRA 를 빼면 됩니다", "file": "창고에서 그 파일을 받으면 됩니다", "node": "그림 엔진 준비에서 그 부품을 넣으면 됩니다", "engine": "다시 누르면 엔진부터 켭니다", "memory": "품질을 한 단계 낮추거나 더 작은 판(Q8 · fp8 · Q6)을 고르면 됩니다",
       "flow": "프리셋을 원래 것으로 되돌리면 됩니다", "guard": "", "etc": "다시 눌러 보면 됩니다"}


class Why(Exception):
    def __init__(self, code, text, fix=None, what=()):
        super().__init__(text)
        self.code, self.text, self.fix, self.what = code, text, FIX[code] if fix is None else fix, list(what)

    def view(self) -> dict:
        return {"kind": KINDS[self.code], "code": self.code, "text": self.text, "fix": self.fix, "what": self.what}


class Stop(Exception):
    """주인이 멈춤."""


def guard() -> Why:
    return Why("guard", kids.SAY, "")


def of(e) -> Why:
    """무엇이 던져졌든 여덟 갈래 하나로."""
    from . import graph, guard as gd
    if isinstance(e, Why):
        return e
    if isinstance(e, gd.No):
        return guard()
    if isinstance(e, graph.Need):
        t = str(e)
        return Why("file" if "파일이 아직 없습니다" in t or "나머지 하나" in t else "model", t)
    if isinstance(e, ValueError) and "가" <= str(e)[:1] <= "힣":
        return Why("flow", str(e), "")
    if isinstance(e, (ConnectionError, TimeoutError)):
        return Why("engine", "그림 엔진과 이어지지 않습니다")
    return Why("etc", f"도는 중에 멈췄습니다({type(e).__name__})")


def ran(text, node="") -> Why:
    """엔진이 돌다가 낸 오류."""
    low, at = str(text).lower(), f"「{node}」 단계에서 " if node else ""
    if re.search(r"out of memory|outofmemory|allocat|not enough memory|hip.*memory|device lost|device.removed|0x8007000e", low):
        return Why("memory", at + "그래픽 메모리가 모자라 멈췄습니다")
    if re.search(r"no such file|file.*not found|filenotfound|header too small|deserializing header|incomplete metadata|corrupt", low):
        return Why("file", at + "모델 파일이 없거나 온전하지 않아 멈췄습니다", "창고에서 그 파일을 다시 받으면 됩니다")
    if re.search(r"size mismatch|shape|could not detect model type|missing key|unexpected key|invalid tokenizer|mat1 and mat2|not a valid|clip input is invalid|expected.*channels|has no attribute", low):
        return Why("model", at + "모델끼리 서로 맞지 않아 멈췄습니다")
    if re.search(r"cuda|no kernel image|not compiled with|hip error|rocm|directml|privateuseone", low):
        return Why("node", at + "이 부품이 이 그래픽카드에서 돌지 않아 멈췄습니다", "그 단계를 끄면 됩니다")
    return Why("etc", at + "멈췄습니다: " + re.sub(r"\s+", " ", str(text))[:160])


def refused(body: bytes, code: int, wf: dict) -> Why:
    """엔진이 그래프를 받지 않고 돌려준 것."""
    try:
        o = json.loads(body)
    except ValueError:
        return Why("engine", f"그림 엔진이 답을 제대로 주지 않았습니다(상태 {code})")
    err, files = o.get("error") or {}, []
    if not isinstance(err, dict):
        return Why("flow", "그림 엔진이 작업 틀을 받지 않았습니다: " + str(err)[:160])
    msg = f"{err.get('message')} {err.get('details')}"
    if "missing_node" in str(err.get("type")) or "does not exist" in msg:
        m = re.search(r"[Nn]ode '?([\w. ()+-]+?)'? (?:does not exist|not found)", msg)
        c = (err.get("extra_info") or {}).get("class_type") or (m.group(1) if m else "")
        return Why("node", f"그림 엔진에 「{c or '필요한'}」 부품이 없어 멈췄습니다", what=[c] if c else [])
    for k, n in (o.get("node_errors") or {}).items():
        for x in n.get("errors") or []:
            extra = x.get("extra_info") or {}
            v = str(extra.get("received_value") or "")
            if x.get("type") == "value_not_in_list" and re.search(r"(?i)\.(safetensors|gguf|sft|ckpt|pth?|bin)$", v):
                files.append(v)
            elif x.get("type"):
                return Why("flow", f"「{n.get('class_type') or k}」 단계의 {extra.get('input_name') or '칸'} 값이 맞지 않아 멈췄습니다")
    if files:
        files = list(dict.fromkeys(files))
        return Why("file", "그림 엔진에서 보이지 않는 파일이 있어 멈췄습니다: " + ", ".join(files), what=files)
    return Why("flow", "그림 엔진이 작업 틀을 받지 않았습니다: " + str(err.get("message") or "")[:160])
