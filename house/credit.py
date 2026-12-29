# -*- coding: utf-8 -*-
"""크레딧 — 돈이 드는 원격 만들기만 승인 카드를 띄운다. 어느 도구가 만들기인지는 mcp/remote_bridge.py 의 POLICIES 규칙(makes)을 그대로 쓴다.
읽기·조회·견적과 이 PC 안의 그림·영상·명령에는 카드가 없다."""
from __future__ import annotations

import json
import re
import threading

import conf
import store

rb = conf.old("remote_bridge")


def paid(group: str, tool: str) -> bool:
    return group in rb.POLICIES and (rb.makes(group, tool) or group == "elevenlabs" and tool in rb.REST_GENERATE) and not (group == "elevenlabs" and tool in ("eleven_list_voices", "eleven_get_usage"))


def _number(o, keys):
    if isinstance(o, dict):
        for k in keys:
            v = o.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) or isinstance(v, str) and re.fullmatch(r"\d+(\.\d+)?", v.strip()):
                return float(v)
        o = list(o.values())
    for v in o if isinstance(o, list) else []:
        n = _number(v, keys)
        if n is not None:
            return n
    return None


def estimate(cfg, server, group, tool, args) -> str:
    """미리 알 수 있는 만큼만. 모르면 「모름」."""
    cc, n = cfg["connectors"], None
    try:
        if group == "kling":
            n = (cc.get("estimate_kling") or {}).get(tool) or None
        elif group == "elevenlabs" and tool in ("creative_generate_speech", "eleven_tts"):
            n = len(str(args.get("text") or "")) * float(cc["elevenlabs"].get("credits_per_char") or 1)
        elif group in ("dropshot", "topview"):
            if group == "dropshot":
                q = dict({k: v for k, v in args.items() if k in ("model", "options", "elements", "avatar", "character")}, type=tool.split("_")[1] + "-generation") \
                    if tool in ("generate_image", "generate_video", "generate_audio") else {"tool": tool, "tool_arguments": args}
                t = "estimate_generation_cost"
            elif tool == "topview_submit_creation":
                t, q = "topview_quote_creation", args
            else:
                t, q = "topview_estimate_task_credits", {k: v for k, v in args.items() if k in ("model", "resolution", "duration", "aspect_ratio", "count", "mode", "type", "task_type")}
            r = server._rpc("tools/call", {"name": t, "arguments": q}, limit=60)
            if not r.get("isError"):
                keys = ("creditCost", "totalCredits", "total_credits", "estimatedCredits", "credits", "credit", "cost", "total", "price", "estimate")
                n = _number(r.get("structuredContent"), keys)
                if n is None:
                    n = _number(json.loads((r.get("content") or [{}])[0].get("text") or "{}"), keys)
    except Exception:  # noqa — 견적을 못 받으면 모름
        n = None
    return f"약 {n:,.0f} 크레딧" if n else "모름"


# 크롬으로 누를 때 크레딧이 나갈 수 있는 곳
SITES = (("클링", r"(^|\.)(kling\.ai|klingai\.com)$"), ("탑뷰", r"(^|\.)topview\.ai$"), ("일레븐랩스", r"(^|\.)elevenlabs\.io$"), ("드롭샷", r"(^|\.)dropshot\.io$"), ("힉스필드", r"(^|\.)higgsfield\.ai$"), ("오픈아트", r"(^|\.)openart\.ai$"), ("수노", r"(^|\.)suno\.com$"), ("런웨이", r"(^|\.)runwayml\.com$"))
PRESS = re.compile(r"생성|만들기|만들어|제작|렌더|합성|업\s*스케일|연장|다시\s*(뽑|만들|생성)|구매|결제|충전|구독|업그레이드|크레딧|실행|"
                   r"\b(generat\w*|creat\w*|render\w*|upscal\w*|animat\w*|remix\w*|extend\w*|regenerat\w*|submit|run|buy|purchase|checkout|subscrib\w*|upgrade\w*|top\s?up|credits?|convert|dub)\b", re.I)


def press(host, names, link=False, enter=False) -> str:
    """크롬의 이 단추가 크레딧을 쓸 수 있으면 그 서비스 이름. 이름을 못 읽은 단추와 엔터도 그렇게 본다."""
    who = next((k for k, rx in SITES if re.search(rx, str(host or "").lower())), "")
    return who if who and (enter or PRESS.search(names) or not link and not re.search(r"[^\W\d_]", names)) else ""


class Cards:
    def __init__(self, db, emit):
        self.db, self.emit, self.wait = db, emit, {}
        db.x("UPDATE cards SET state='no' WHERE state='wait'")      # 꺼지기 전에 떠 있던 카드는 기다리는 일이 없다

    @staticmethod
    def public(r) -> dict:
        return {k: r[k] for k in ("id", "service", "what", "estimate", "state")}

    def open(self, cid) -> list:
        return [self.public(r) for r in self.db.q("SELECT * FROM cards WHERE conv_id=? AND state='wait' ORDER BY id", (cid,))]

    def ask(self, cid, service, what, est, stop) -> bool:
        i = self.db.x("INSERT INTO cards(conv_id,service,what,estimate,state,created_at) VALUES(?,?,?,?,?,?)", (cid, service, what, est, "wait", store.now()))
        ev = self.wait[i] = threading.Event()
        try:
            self.emit(cid, "credit", {"card": self.public(self.db.one("SELECT * FROM cards WHERE id=?", (i,)))})
            while not ev.wait(0.2):
                if stop.is_set():
                    self.answer(i, False)
            return self.db.one("SELECT state FROM cards WHERE id=?", (i,))["state"] == "ok"
        finally:
            self.wait.pop(i, None)

    def answer(self, i, ok) -> bool:
        if not self.db.x("UPDATE cards SET state=? WHERE id=? AND state='wait'", ("ok" if ok else "no", i)):
            return False
        r = self.db.one("SELECT * FROM cards WHERE id=?", (i,))
        self.emit(r["conv_id"], "credit", {"card": self.public(r)})
        if i in self.wait:
            self.wait[i].set()
        return True
