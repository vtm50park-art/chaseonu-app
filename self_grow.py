#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「스스로 키우기」 — 모델 찾기 표(brain_find)와 나란히 재기(brain_compare). 앱 쪽.

- 찾기는 카드 없이 읽기만(mcp/brain_find.py 가 도구 프로세스에서 찾는다). 첫 칸이 허가 조건.
- 나란히 재기는 ✅ 카드 한 장: 받기(model_ops.pull — 끊기면 이어) → 지금 두뇌와 새 두뇌에 같은 시험 → 숫자 표. 두뇌를 바꾸지 않는다.
  끝나면 기존 brain_model 바꾸기 카드를 앱이 한 장 띄운다. 그 ✅ 전에는 지금 두뇌 그대로.
- 재는 도중 사용자 말씀이 오면 하던 물음을 끊고 비켜 섰다가, 조용해지면 그 물음부터 다시 한다.
- 앱의 num_ctx 는 건드리지 않는다. 긴 기억을 잴 때만 그 요청의 num_ctx 를 따로 준다.
- 시험에서 나온 도구 부르기는 채점만 하고 실행하지 않는다.
- 로그에는 모델 이름·글을 남기지 않는다. 결과는 <data_dir>/self/compare/<날짜>.json.
model_ops 가 맨 끝에서 불러 ops 를 채운다(서로 부르는 고리를 피하려고).
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import struct
import secrets
import threading
import time
import urllib.request
import zlib

import ko_only

ops = None                       # model_ops 모듈
FNS = {"brain_compare"}          # ✅ 카드가 뜨는 것
READ = {"brain_find"}
LABEL = {"brain_compare": "모델 비교"}
ARG_KEYS = {"brain_compare": ("model", "kind")}
GB = 1024 ** 3
DEFAULT_TOOLS = {
    "memory_total_gb": 0,        # 0 이면 이 컴퓨터에서 읽음
    "image_room_gb": 0,          # 그림 엔진 자리. 0 이면 깔린 그림 모델 크기로 어림
    "video_swap": {},            # 바꾸신 영상 모델(video_models.json 의 열쇠 → 파일 이름). 비면 처음 모델
    "compare_quiet_sec": 20,     # 사용자 대화가 끝난 뒤 이만큼 조용하면 재던 것을 이어 감
}
LONG = (8192, 32768, 131072)     # 기억 길이 시험
LONG_KO = {8192: "짧은 글 기억", 32768: "중간 글 기억", 131072: "아주 긴 글 기억"}
SYSTEM = "당신은 한국어로만 답하는 비서입니다. 한자와 중국어를 쓰지 않습니다. 세 문장 안으로 답합니다."


class Say(str):
    """화면에 보일 글. tell 은 두뇌에게만 주는 안내(도구 이름은 여기에만), label 은 안내 상자의 머리말."""

    def __new__(cls, text, tell="", label=""):
        x = super().__new__(cls, text)
        x.tell, x.label = tell, label
        return x


NOUN = {"brain": "두뇌", "image": "그림 모델", "video": "영상 모델"}
NO_IMAGE_SWITCH = "바꾸시려면 입력 칸 위 「그림 모델」 단추에서 고르시면 됩니다."


def stop_say(fn: str, args: dict) -> str:
    """중단하신 뒤: 지금 어떤 상태인지 · 이어서 하실 말 한 줄."""
    what = NOUN.get(str(args.get("kind") or "brain"), "두뇌")
    return f"{what}{'는' if what.endswith('뇌') else '은'} 그대로입니다. " + ("이어서 보시려면 「다시 비교해 줘」 라고 말씀해 주세요." if fn == "brain_compare" else f"이어서 하시려면 「{'옛 두뇌로 돌려' if what == '두뇌' else '영상 모델 되돌려'} 줘」 라고 말씀해 주세요." if args.get("action") == "switch_back" else "이어서 하시려면 「다시 바꿔 줘」 라고 말씀해 주세요.")


def next_say(head: str, fn: str, args: dict) -> str:
    """막힌 까닭 → 다음에 하실 말 한 줄. 여기 적는 말은 모두 앱이 바로 알아듣는 말(said)이거나 손으로 하실 일."""
    what = NOUN.get(str(args.get("kind") or "brain"), "두뇌")
    again = "「다시 비교해 줘」" if fn == "brain_compare" else "「다시 바꿔 줘」"
    for rx, t in ((r"저장 공간|디스크|공간이|공간 부족", f"다음: 모자란 만큼 비우신 뒤 {again} 라고 말씀해 주세요."),
                  (r"동의|열쇠", f"다음: 모델 페이지에서 동의하신 뒤 {again} 라고 말씀해 주세요."),
                  (r"찾지 못했|도구를 쓰지 못", f"다음: 「다른 {what} 찾아 줘」 라고 말씀해 주세요."),
                  (r"메모리", "다음: 「더 작은 두뇌 찾아 줘」 라고 말씀해 주세요." if what == "두뇌" else f"다음: 「다른 {what} 찾아 줘」 라고 말씀해 주세요."),
                  (r"새 판 올라마", f"다음: 컴퓨터에서 올라마를 새 판으로 올리신 뒤 {again} 라고 말씀해 주세요."),
                  (r"인터넷|이어지|끝까지 받", f"다음: 인터넷을 확인하시고 {again} 라고 말씀해 주세요. 받은 데부터 이어 받습니다."),
                  (r"엔진.{0,12}켜지지", f"다음: 컴퓨터를 한 번 껐다 켜신 뒤 {again} 라고 말씀해 주세요.")):
        if re.search(rx, head):
            return t
    return f"다음: 「다른 {what} 찾아 줘」 라고 말씀해 주세요." if fn == "brain_compare" else f"다음: 지금 {what} 그대로 쓰시면 됩니다. 다른 것을 보시려면 「다른 {what} 찾아 줘」 라고 말씀해 주세요."


def jdb(app, key) -> dict:
    try:
        o = json.loads(app.db.get(key, "") or "{}")
        return o if isinstance(o, dict) else {}
    except ValueError:
        return {}


def jput(app, key, name, value):
    d = jdb(app, key)
    d.pop(name, None)
    if value is not None:
        d[name] = value
    app.db.set(key, json.dumps(dict(list(d.items())[-60:]), ensure_ascii=False))


# ---------------------------------------------------------------- 되돌리기 차례(두뇌) · 앱이 꺼졌다 켜졌을 때
def stack(app, key) -> list:
    try:
        o = json.loads(app.db.get(key, "") or "null")
        return o if isinstance(o, list) else None
    except ValueError:
        return None


def before(app) -> tuple:
    """바로 전 두뇌 (이름, 기억 길이). 쌓아 둔 기록이 없는 옛 판이면 한 칸짜리 옛 기록."""
    s = stack(app, "brain_stack")
    if s is None:
        return str(app.db.get("brain_prev_model", "") or ""), int(app.db.get("brain_prev_num_ctx", 0) or 0)
    s = trim(s, str(app.cfg["model"]), int(app.cfg["num_ctx"]))
    return (str(s[-1][0]), int(s[-1][1])) if s else ("", 0)


def trim(s, model, ctx) -> list:
    """지금과 똑같은 칸은 되돌릴 곳이 아니다(설정 저장에 실패해 옛 두뇌로 다시 켜진 때)."""
    while s and list(s[-1]) == [model, ctx]:
        s = s[:-1]
    return s


def moved(app, old, old_n, back, model, ctx):
    s = stack(app, "brain_stack")
    if back:
        s = trim(s or [], old, old_n)[:-1]
    else:
        s = [x for x in (s or [])] + [[old, old_n]]
        s = s if len(s) <= 20 else s[:1] + s[-19:]      # 맨 처음 두뇌는 늘 남긴다
    app.db.set("brain_stack", json.dumps(s, ensure_ascii=False))
    jput(app, "brain_last_ctx", old, old_n)             # 두뇌마다 마지막으로 쓰던 기억 길이
    jput(app, "brain_last_ctx", model, ctx)


def recover(app):
    """앞서 재는 도중 앱이 꺼졌으면: 앱이 시험하려고 켠 새 두뇌만, 지금 두뇌와 다를 때만 메모리에서 내린다(파일은 그대로)."""
    m = str(app.db.get("compare_loaded", "") or "")
    if not m:
        return
    app.db.set("compare_loaded", "")
    if m == str(app.cfg["model"]):
        return

    def go():
        try:
            ol = ops.Ollama(app, threading.Event(), lambda *_: None)
            if loaded(ol, m):
                drop(ol, m)
                app.log("compare_recover", ok=1)
        except Exception as e:  # noqa — 엔진이 꺼져 있으면 내릴 것도 없다
            app.log("compare_recover", err=type(e).__name__)
    threading.Thread(target=go, daemon=True).start()


def cfg_of(cfg, k):
    try:
        return float((cfg.get("tools") or {}).get(k, DEFAULT_TOOLS[k]) or 0)
    except (TypeError, ValueError):
        return float(DEFAULT_TOOLS[k])


def local(cfg) -> bool:
    return bool(re.match(r"https?://(127\.0\.0\.1|localhost|\[::1\])(?=[:/]|$)", str(cfg.get("ollama_url") or "")))


def tool_args(cfg) -> list:
    """도구 프로세스(mcp/model_hands.py)에 더 줄 인자."""
    t = cfg["tools"]
    return ["--hf-base", str(t.get("hf_base") or "https://huggingface.co"), "--comfy-dir", str(t.get("comfy_dir") or ""), "--memory-gb", str(cfg_of(cfg, "memory_total_gb")),
            "--image-room-gb", str(cfg_of(cfg, "image_room_gb")), "--disk-dir", ops._ollama_folder()]


# ---------------------------------------------------------------- 찾기
def _call(app, slot, args, timeout):
    cmd, a = app.hub.builtin_command("model_hands")
    r = app.hub.client("builtin:model_hands:" + slot, cmd, a).call("brain_find", args, timeout)
    return r.get("structuredContent") if isinstance(r.get("structuredContent"), dict) else {}


def find(app, cid, args: dict, stop) -> dict:
    """{ok, msg(두뇌에게), screen(화면에), chip, outside}. 카드 없음 — 읽기만."""
    a = {"kind": str(args.get("kind") or "brain"), "query": str(args.get("query") or "")[:200], **{k: args[k] for k in ("_skip", "_cap") if args.get(k) and args.get("_app") is APP_ONLY}}
    spec = {"fn": "brain_find", "mcp_name": "brain_find", "group": "model_hands", "row": None, "server": "builtin:model_hands"}
    r = app.hub.run(spec, a, stop, timeout=60.0)
    d = r.get("sc") or {}
    if not r["ok"] or not isinstance(d.get("rows"), list):
        return {"ok": False, "msg": r["text"], "screen": f"모델 사이트에서 찾지 못했습니다. 잠시 뒤 「다른 {NOUN.get(a['kind'], '두뇌')} 찾아 줘」 라고 말씀해 주세요.", "chip": None, "outside": False}
    app.web.saw(cid, r["text"], [x.get("page") for x in d["rows"] if x.get("page")], sent=a["query"])
    for x in d["rows"]:
        seen(app)[x["pull"].lower()] = seen(app)[x["id"].lower()] = x
    app.log("brain_find", kind=d["kind"], n=len(d["rows"]))
    chip = find_chip(app, d)
    return {"ok": True, "msg": r["text"], "screen": chip["say"], "chip": chip, "outside": bool(d["rows"])}


APP_ONLY = object()              # 두뇌가 넣은 _skip·_cap 은 버린다


def seen(app) -> dict:
    """이번에 켠 뒤 표에 나온 것(이름 → 줄). 카드를 만들 때 같은 것을 두 번 묻지 않게."""
    if not hasattr(app, "_grow_seen"):
        app._grow_seen = {}
    if len(app._grow_seen) > 200:
        app._grow_seen.clear()
    return app._grow_seen


def cls(v):
    return "ok" if str(v).startswith("허가서로는") else "no" if v == "안 됩니다" else "said" if str(v).startswith("된다고") else "unk"


def lic_name(l) -> str:
    n = str(l.get("name") or "")
    return "허가서 이름 없음" if not n or n.lower() in ("unknown", "none") else "만든 곳이 직접 쓴 허가서" if n.lower() == "other" else n


def shrink(q: str) -> str:
    """압축 정도를 쉬운 말로. 글자 뒤 숫자가 클수록 원본에 가깝다."""
    m = re.search(r"Q(\d)", str(q), re.I)
    if not q:
        return "모름"
    return ("줄이지 않음" if not m else {1: "아주 많이 줄임", 2: "아주 많이 줄임", 3: "많이 줄임", 4: "많이 줄임", 5: "중간쯤 줄임", 6: "중간쯤 줄임"}.get(int(m.group(1)), "조금 줄임")) + f"({q})"


def flow_ko(v: str) -> str:
    return "돌릴 수 있음" if v == "맞음" else "돌릴 방법이 아직 없음" if "없음" in v else "모름(파일을 읽지 못함)"


def fit_ko(app, r) -> str:
    """이 컴퓨터 칸. 전에 켜 보고 안 됐으면 어림이 아니라 그 사실을 적는다."""
    bad = jdb(app, "brain_failed").get(r["pull"])
    return f"지난번에 켜지지 않음({bad})" if bad else r["fit_text"]


def can(app, r, kind) -> str:
    """비교 단추를 못 누르는 까닭(빈 글이면 누를 수 있음)."""
    if kind == "video":
        return "" if r.get("swap") else "지금은 비교할 수 없음"
    if kind == "image":
        f = r.get("file") or {}
        return "" if f.get("folder") == "checkpoints" and f.get("url") else "지금은 비교할 수 없음"
    return "지금 쓰는 두뇌" if r["pull"] == str(app.cfg["model"]) else "" if r["quant"] else "지금은 비교할 수 없음"


def find_chip(app, d) -> dict:
    import brain_find as bf
    kind, rows = d["kind"], []
    brain, what = kind == "brain", NOUN[kind]
    for r in d["rows"]:
        l, fit = r["licence"], fit_ko(app, r)
        cells = [["한국에서 사용", l["korea"], cls(l["korea"])], ["상업 사용", l["commerce"], cls(l["commerce"])], ["받을 크기", r["size_text"], ""], ["이 컴퓨터에", fit, "no" if r["fits"] is False or fit != r["fit_text"] else ""]]
        if r.get("flow"):
            cells.append(["이 앱에서", flow_ko(r["flow"]), "ok" if r["flow"] == "맞음" else "no" if "없음" in r["flow"] else ""])
        if brain:
            cells += [["한 번에 기억", r["ctx_text"], ""], ["사진", r["vision"], ""], ["도구", r["tools"], ""], ["줄인 정도", shrink(r["quant"]), ""]]
        elif r["quant"]:
            cells.append(["파일", r["quant"], ""])
        cells += [["허가서", lic_name(l), ""], ["최근 받은 수", r["downloads_text"], ""], ["올린 날", r["date"], ""]]
        rows.append({"n": r["n"], "name": r["name"], "page": r["page"], "cells": [c for c in cells if c[1]], "quote": l["lines"][:3], "ko": lic_ko(l, "「원래 사이트 보기(영어)」 에서"), "off": can(app, r, kind),
                     "notes": r["notes"][:3], "others": "" if not brain else ", ".join(r.get("others") or []), "raw": r})
    foot = ""
    if not rows:
        say = "모델 사이트가 대답하지 않아 찾지 못했습니다." if d.get("status") != 200 else f"「{d['query']}」 이름으로는 찾지 못했습니다." if d.get("query") else "조건에 맞는 것을 더 찾지 못했습니다."
        say += f" 다음: 「요즘 좋은 {what} 찾아 줘」 라고 말씀해 주세요."
    else:
        say = "아직 받지 않았고, 아직 돌려 보지 않은 값입니다. 만든 곳이 적어 둔 것과 파일 크기로 어림한 것입니다. " + bf.place_line(d)
        if all(x["off"] for x in rows):
            foot = f"여기에는 지금 비교해 볼 수 있는 것이 없습니다. 다음: 「다른 {what} 찾아 줘」 라고 말씀해 주세요."
        elif kind == "image":
            foot = NO_IMAGE_SWITCH
    return {"type": "brain_table", "kind": "find", "of": kind, "fid": secrets.token_hex(6), "title": f"{what} 후보 {len(rows)}개" if rows else f"{what} 찾기", "say": say, "foot": foot, "rows": rows}


# ---------------------------------------------------------------- 화면에 적어 드린 말 · 표의 단추 — 두뇌를 거치지 않는다
# 분명한 부탁일 때만 앱이 받는다: 말 전체가 「(어느 것을) (되돌려) (줘)」 꼴이어야 한다. 부정·물음·지난 이야기는 꼴이 달라 두뇌가 듣는다
_PRE = r"^\s*(?:(?:그럼|그러면|자|이제|일단|음|좀|미안한데|특보|차선우\s*특보)[\s,.]+)*"
_END = r"\s*(?:(?:줘|줘요|주세요|주십시오|주라|봐|봐\s*줘|놔|놔\s*줘|놓아\s*줘)?\s*[.!~]*|(?:줄래|줄래요|주실래요|주시겠어요|주겠어|줄\s*수\s*있어|주실\s*수\s*있어요)\s*[.!~?]*)\s*$"
_OLD = r"(?:옛|전|이전|예전|원래|처음|먼저\s*쓰던|아까\s*쓰던)"
_BACK = re.compile(_PRE + r"(?:" + _OLD + r"\s*두뇌(?:으로|로)?\s*(?:다시\s*)?(?:되?돌려|바꿔|되?돌아가)|두뇌(?:를|을)?\s*(?:다시\s*)?(?:되돌려|원래대로\s*되?돌려))" + _END)
_VBACK = re.compile(_PRE + r"(?:영상\s*모델(?:을|를|은)?\s*(?:다시\s*)?(?:되돌려|원래대로\s*되?돌려)|영상\s*모델(?:을|를|은)?\s*" + _OLD + r"\s*(?:것|거|걸|모델)?(?:으로|로)?\s*(?:다시\s*)?(?:되?돌려|바꿔)|" + _OLD + r"\s*영상\s*모델(?:으로|로)?\s*(?:다시\s*)?(?:되?돌려|바꿔))" + _END)
_AGAIN = re.compile(r"^\s*다시\s*(비교|바꿔|바꾸어)\s*(해|봐)?\s*(줘|주세요|봐|봐\s*줘|보자)?\s*[.!~]*\s*$")
_FIND = re.compile(r"^\s*(요즘\s*(좋은|많이\s*쓰는)|다른|더\s*작은)\s*(두뇌|영상\s*모델|그림\s*모델)\s*(좀\s*)?찾아\s*(줘|주세요|봐|봐\s*줘)?(요)?\s*[.!~]*\s*$")


def said(app, cid, text) -> dict | None:
    """앱이 화면에 적어 드린 말씀이면 {text, chips} 또는 {find}. 아니면 None(두뇌가 읽는다)."""
    t = str(text or "").strip()
    if not t or len(t) > 40:
        return None
    if _VBACK.match(t) or _BACK.match(t):
        return give(app, cid, "brain_model", {"action": "switch_back", **({"kind": "video"} if _VBACK.match(t) else {})})
    if _AGAIN.match(t):
        fn = "brain_compare" if "비교" in t else "brain_model"
        r = app.db.one("SELECT args, plan FROM hand_actions WHERE conv_id=? AND fn=? AND args NOT LIKE '%switch_back%' ORDER BY id DESC LIMIT 1", (cid, fn))
        if not r:
            return None
        a = json.loads(r["args"] or "{}")
        if fn == "brain_compare":                      # 그림·영상은 카드에 파일 이름이 적힌다 — 찾을 때 쓴 저장소 이름으로 다시
            a["model"] = json.loads(r["plan"] or "{}").get("of") or a.get("model")
        return give(app, cid, fn, {k: a[k] for k in ("action", "model", "kind") if a.get(k)})
    m = _FIND.match(t)
    if not m:
        return None
    kind = "brain" if "두뇌" in m.group(3) else "video" if "영상" in m.group(3) else "image"
    a = {"kind": kind, "query": "", "_app": APP_ONLY}
    if not m.group(1).startswith("요즘"):
        old = [x["raw"] for c in tables(app, cid) if c.get("of") == kind for x in c.get("rows") or [] if x.get("raw")]
        a["_skip"] = list(dict.fromkeys(x["id"] for x in old))[:60]
        if m.group(1).startswith("더"):
            r = app.db.one("SELECT args FROM hand_actions WHERE conv_id=? AND fn='brain_compare' ORDER BY id DESC LIMIT 1", (cid,))
            row = seen(app).get(str(json.loads(r["args"] or "{}").get("model")).lower()) if r else None
            size = (row or {}).get("size") or max([x["size"] for x in old] or [0])
            a["_cap"], a["_skip"] = int(size * 0.7), []             # 같은 모델의 더 작은 판도 괜찮다
    return {"find": a, "text": "", "chips": []}


def give(app, cid, fn, args) -> dict:
    refuse, why, info = app.hand_prepare(cid, fn, args)
    if refuse:
        app.log("hand_refused", fn=fn, why=why)
        return {"text": str(refuse), "chips": [], "hands": []}
    info["plan"]["boss_pick"] = 1                  # 사용자이 직접 말씀하셨거나 누르신 것
    return {"text": "확인 카드를 띄웠습니다. 「실행」 을 누르시기 전에는 아무것도 바뀌지 않습니다.", "chips": [{"type": "hand", "hand_id": app.hand_create(cid, info, False)}]}


def tables(app, cid) -> list:
    """이 대화의 찾기 표들(새것부터)."""
    out = []
    for r in app.db.q("SELECT tools FROM messages WHERE conv_id=? AND role='assistant' AND tools LIKE '%\"brain_table\"%' ORDER BY id DESC LIMIT 12", (cid,)):
        out += [c for c in json.loads(r["tools"] or "[]") if isinstance(c, dict) and c.get("type") == "brain_table" and c.get("kind") == "find"]
    return out


_press = threading.Lock()


def press(app, cid, fid, n) -> dict | None:
    """표의 n 번 「지금 것과 비교하기」. 돌려줌 {mid, hands}. 이미 떠 있는 같은 카드가 있으면 그 카드."""
    row = next((x.get("raw") for c in tables(app, cid) if fid and c.get("fid") == fid for x in c.get("rows") or [] if x.get("n") == n), None)
    if not row:
        return None
    with _press:
        seen(app)[row["pull"].lower()] = seen(app)[row["id"].lower()] = row
        for h in app.db.q("SELECT id, plan FROM hand_actions WHERE conv_id=? AND fn='brain_compare' AND status='pending' ORDER BY id DESC", (cid,)):
            if json.loads(h["plan"] or "{}").get("of") == row["pull"]:
                return {"mid": None, "hands": [h["id"]]}
        r = give(app, cid, "brain_compare", {"model": row["pull"], "kind": row["kind"]})
        return {"mid": post(app, cid, r["text"], r["chips"]), "hands": [c["hand_id"] for c in r["chips"]]}


def face(row, plan):
    """화면에 보낼 카드 얼굴: 끝까지 못 간 비교에는 「올라갈 듯」 같은 어림을 남기지 않는다."""
    if row["fn"] == "brain_compare" and row["status"] == "failed" and isinstance(plan.get("size_rows"), list):
        plan["size_rows"] = [x for x in plan["size_rows"] if x[0] != "이 컴퓨터에"]


# ---------------------------------------------------------------- 카드
def red(l: dict) -> list:
    """허가 조건 빨간 줄. 막지 않는다 — 알리고, 어떻게 하실지 한 줄."""
    ko, co = l.get("korea"), l.get("commerce")
    no = "한국 사용도 상업 사용도 안 되는" if ko == co == "안 됩니다" else "한국에서 쓰면 안 되는" if ko == "안 됩니다" else "상업 사용이 안 되는" if co == "안 됩니다" else ""
    unk = [t for v, t in ((ko, "한국에서 써도 되는지"), (co, "상업 사용이 되는지")) if cls(v) == "unk"]
    out = [f"{no} 모델입니다. 쓰시려면 만든 곳의 허락이 먼저입니다. 그만두시려면 「취소」 를 눌러 주세요"] if no else []
    if unk:
        out.append(", ".join(unk) + (" 모릅니다" if no else " 확인하지 못했습니다. 고객 일에 쓰시기 전에 원래 사이트에서 확인해 주세요"))
    return out


def lic_ko(l: dict, where: str) -> list:
    """표의 허가 칸 밑 글: 까닭 · 다음에 하실 일. where: 그 표에서 확인하실 곳(찾기 표에는 단추가 있고, 비교 표에는 없다)."""
    a, b, ko = l.get("korea"), l.get("commerce"), list(l.get("ko") or [])
    do = f"고객 일에 쓰시기 전에 {where} 확인해 주세요"
    if cls(a) == cls(b) == "said":
        return [f"올린 사람이 된다고 적어 두었지만 허가서 글은 없습니다. {do}"] + ko[1:2]
    if cls(a) == cls(b) == "ok":
        return [f"허가서 글이 표준 원문과 같은 것만 확인했습니다. 소개 글의 조건까지 다 본 것은 아니니 {do}"] + ko[1:2]
    unk = [t for v, t in ((a, "한국에서 써도 되는지"), (b, "상업 사용이 되는지")) if cls(v) == "unk"]
    return ko[:1 if unk else 2] + ([("써도 되는지" if len(unk) == 2 else unk[0] + "는") + f" 확인하지 못했습니다. {do}"] if unk else [])


def lic_line(l: dict) -> list:
    """바꾸기 카드의 허가 한 줄. 네 가지 모두 같은 자리."""
    a, b = str((l or {}).get("korea") or "모름"), str((l or {}).get("commerce") or "모름")
    short = lambda v: v.split("(")[0]      # noqa: E731
    say = short(a) if a == b else f"한국 {short(a)}, 상업 {short(b)}"
    c = {cls(a), cls(b)}
    return [["허가", say + (". 쓰시려면 만든 곳의 허락이 먼저입니다" if "no" in c else ". 허가서 글만 확인했으니 고객 일에 쓰시기 전에 원래 사이트에서 확인해 주세요" if c == {"ok"} else ". 고객 일에 쓰시기 전에 허가서를 확인해 주세요")]]


def known_lic(app, model) -> dict:
    """비교하며 확인한 허가 → 찾기 표에서 본 허가 → 모름."""
    return jdb(app, "model_licence").get(model.lower()) or (seen(app).get(model.lower()) or {}).get("licence") or {}


def lic_raw(l: dict) -> list:
    """「자세히 보기」 안: 허가서 이름 · 원문 · 확인한 곳."""
    return [["허가서", lic_name(l)]] + [["허가 확인", x] for x in (l.get("ko") or [])[:4]] + [["허가서 원문", x] for x in l["lines"][:3]] + ([["확인한 곳", ", ".join(l["why"])]] if l.get("why") else [])


def time_line(app, kind) -> str:
    sec = jdb(app, "compare_took").get(kind)
    return (f"지난번 시험은 {took(sec)} 걸렸습니다(받는 시간 빼고)." if sec else "걸리는 시간은 아직 재 보지 못했습니다.") + " 중간에 「중단」 을 누르시면 멈춥니다"


def prepare(app, args: dict):
    """hand_prepare 와 같은 꼴 (거절 글 | None, 이유, 카드 정보)."""
    kind = str(args.get("kind") or "brain")
    raw = str(args.get("model") or "").strip()
    if not raw:
        return Say(f"무엇과 비교할지 이름이 필요합니다. 「요즘 좋은 {NOUN.get(kind, '두뇌')} 찾아 줘」 라고 말씀해 주시면 표로 보여 드리겠습니다.", "model 이 비었습니다. brain_find 로 먼저 찾으세요."), "bad_args", None
    row = seen(app).get(ops.norm_model(raw).lower()) or seen(app).get(raw.lower())
    if kind == "video" or row and row.get("kind") == "video":
        return prepare_video(app, raw, row)
    if kind == "image" or row and row.get("kind") == "image":
        return prepare_image(app, raw, row)
    model = row["pull"] if row else ops.norm_model(raw)
    refuse, why, info = ops.prepare(app, "brain_model", {"action": "pull_and_switch", "model": model})      # 이름 검사는 바꾸기와 같은 것 하나만
    if refuse:
        return refuse, why, None
    model, now = info["args"]["model"], str(app.cfg["model"])
    if model == now:
        return "지금 쓰시는 두뇌와 같은 모델이라 비교할 것이 없습니다. 「다른 두뇌 찾아 줘」 라고 말씀해 주세요.", "same", None
    if model.lower().startswith("hf.co/") and (row is None or row["pull"].lower() != model.lower()):
        row = look(app, model)
        if row and row.get("no_such"):                  # 저장소에 없는 판 — 카드 대신 있는 것을 알려 드린다
            return Say(f"그 모델에는 {row['no_such']} 크기가 없습니다. 있는 것: " + ", ".join(row["sizes"][:6]) + ". 이 가운데 하나로 말씀해 주세요.", f"{model} 은 없는 판입니다. 있는 판: " + ", ".join(row["sizes"][:10]) + ". 본부장님께 어느 것으로 할지 여쭈세요."), "no_quant", None
        if row and ":" not in model:
            model = row["pull"]
    lic = (row or {}).get("licence") or {"korea": "모름", "commerce": "모름", "name": "", "lines": [], "ko": ["허가서를 확인할 곳을 모르는 이름입니다"], "why": []}
    have = ops.has_model(names(app), model)
    reds = red(lic)
    if row and not have and row.get("disk_short"):
        reds.append(f"디스크가 {ops.mfetch.gb(row['disk_short'])} 모자라 받기 전에 멈춥니다. 그만큼 비우신 뒤 눌러 주세요")
    fit = fit_ko(app, row) if row else "모름(받아 봐야 압니다)"
    if row and (row.get("fits") is False or fit != row["fit_text"]):
        reds.append((fit.replace("지난번에 켜지지 않음", "지난번에 이 컴퓨터에서 켜지지 않았습니다") if fit.startswith("지난번") else "이 컴퓨터 메모리에는 " + fit) + ". 더 작은 것을 보시려면 「취소」 뒤 「더 작은 두뇌 찾아 줘」 라고 말씀해 주세요")
    size = [["받을 크기", "이미 받아 둠" if have else row["size_text"] if row else "모름(받기 시작하면 나옴)"], ["이 컴퓨터에", fit], ["지금 두뇌", now], ["새 두뇌", model]] + lic_line(lic)
    return None, None, {"fn": "brain_compare", "args": {"model": model, "kind": "brain"}, "danger": 0, "summary": "두뇌 비교하기",
                        "plan": {"short_summary": "두뇌 비교하기", "label": "두뇌 비교", "of": model, "red_lines": reds, "size_rows": size, "licence": lic,
                                 "text_line": "받은 뒤 두 두뇌에 같은 시험을 내 숫자로 보여 드립니다. 두뇌는 바꾸지 않습니다. " + time_line(app, "brain"), "rows": lic_raw(lic)}}


def look(app, model, kind="brain"):
    try:
        r = _call(app, "plan", {"kind": kind, "_one": model}, 40.0).get("row")
    except Exception as e:  # noqa — 못 읽으면 「모름」 으로 카드를 띄운다
        app.log("brain_look_error", err=type(e).__name__)
        return None
    if r:
        seen(app)[r["pull"].lower()] = r
    return r


def names(app) -> list:
    return ops.Ollama(app, threading.Event(), lambda *_: None).names()


# ---------------------------------------------------------------- 물음
class Cut:
    """model_ops.Ollama 가 보는 멈춤 표시: 「중단」 이거나 사용자 대화가 시작되면 참. 한 번 참이면 그 물음은 버린다."""

    def __init__(self, app, stop):
        self.app, self.stop, self.hit, self.t0 = app, stop, False, app.last_activity

    def is_set(self) -> bool:
        if self.app.active or filming(self.app) or self.app.last_activity != self.t0:      # 뒤의 것: 살펴보는 사이에 시작해 끝난 짧은 대화
            self.hit = True
        return self.hit or self.stop.is_set()


class NoAnswer(Exception):
    pass


def filming(app) -> bool:
    """영상을 뽑는 중 — 그동안 잰 두뇌 숫자는 섞이므로 기다린다."""
    return bool(app.video.busy() or app.video.running())


class Asker:
    def __init__(self, app, stop, steps):
        self.app, self.stop, self.steps = app, stop, steps
        self.warm, self.yields, self.what = None, 0, ""

    def quiet(self):
        """대화가 돌고 있거나 막 끝났으면 기다린다."""
        sec, waited = cfg_of(self.app.cfg, "compare_quiet_sec"), False
        while self.app.active or filming(self.app) or (self.yields or waited) and time.time() - self.app.last_activity < sec:
            waited = True
            self.warm = None
            if self.stop.wait(0.2):
                raise ops.Stopped()
            self.steps.say("영상을 뽑는 중이라 끝나기를 기다립니다" if filming(self.app) else "본부장님 말씀이 먼저라 잠시 비켜 섰습니다")
        if self.stop.is_set():
            raise ops.Stopped()

    def once(self, body) -> dict | None:
        """물음 한 번. 비켜 섰으면 None, 엔진이 못 하면 NoAnswer."""
        cut, done, c = Cut(self.app, self.stop), threading.Event(), None
        ol = ops.Ollama(self.app, cut, self.steps.progress)
        out = {"text": "", "calls": [], "first": None, "done": {}}
        t0 = time.time()
        try:
            c, r = ol.open("POST", "/api/chat", dict(body, stream=True, think=False), float(self.app.cfg["tools"].get("brain_test_timeout_sec", 900)), done)
            if r.status != 200:
                e = r.read(65536).decode("utf-8", "replace").lower()
                raise NoAnswer("메모리가 모자람" if re.search(r"memory|vram", e) else "사진을 받지 않음" if "image" in e else f"엔진 오류(상태 {r.status})")
            while True:
                line = r.readline()
                if not line:
                    break
                o = json.loads(line.decode("utf-8"))
                if o.get("error"):
                    raise NoAnswer("메모리가 모자람" if re.search(r"memory|vram", str(o["error"]).lower()) else "엔진 오류")
                m = o.get("message") if isinstance(o.get("message"), dict) else {}
                if (m.get("content") or m.get("tool_calls")) and out["first"] is None:
                    out["first"] = time.time() - t0
                out["text"] += str(m.get("content") or "")
                out["calls"] += [x.get("function") or {} for x in m.get("tool_calls") or [] if isinstance(x, dict)]
                if o.get("done"):
                    out["done"] = o
                    break
        except (OSError, http.client.HTTPException, ValueError):
            pass
        finally:
            done.set()
            if c is not None:
                c.close()
        if self.stop.is_set():
            raise ops.Stopped()
        if cut.is_set():                              # 답을 다 받았어도 대화와 겹쳤으면 시간 숫자가 섞인 것 — 버리고 다시
            self.yields += 1
            self.warm = None
            return None
        if not out["done"]:
            raise NoAnswer("시간 안에 답이 끝나지 않음" if time.time() - t0 > float(self.app.cfg["tools"].get("brain_test_timeout_sec", 900)) - 2 else "답이 끊김")
        return out

    def ask(self, model, messages, ctx, predict=1024, tools=None, warm=True) -> dict:
        body = {"model": model, "messages": messages, "options": {"num_ctx": int(ctx), "num_predict": predict, "temperature": 0, "seed": 7}}
        if tools:
            body["tools"] = tools
        for k in range(2):
            try:
                while True:
                    self.quiet()
                    self.steps.say(self.what)
                    if warm and self.warm != (model, int(ctx)):      # 모델을 올리는 시간이 「첫 글자」 에 섞이지 않게
                        if self.once({"model": model, "messages": [{"role": "user", "content": "준비"}], "options": {"num_ctx": int(ctx), "num_predict": 1}}) is None:
                            continue
                        self.warm = (model, int(ctx))
                    r = self.once(body)
                    if r is not None:
                        return r
            except NoAnswer as e:
                if k or "끊김" not in str(e):
                    raise
                if not self.app.engines.ollama_up():
                    self.app.engines.ensure_ollama(attempts=1)
                self.warm = None


# ---------------------------------------------------------------- 시험지
KO = ("내일 오전 회의를 오후 세 시로 미루자는 안내 글을 써 주세요.", "창고 정리를 하루 만에 끝내는 순서를 알려 주세요.", "비 오는 날 야외 촬영에서 조심할 점은 무엇인가요?", "신입 직원에게 전화 받는 법을 설명해 주세요.",
      "제품 배송이 이틀 늦는다고 고객에게 알리는 글을 써 주세요.", "이번 주 할 일이 많을 때 먼저 할 일을 고르는 기준을 알려 주세요.", "작은 카페를 알리는 짧은 소개 글을 써 주세요.", "컴퓨터가 갑자기 느려졌을 때 살펴볼 것을 알려 주세요.",
      "회의록에 꼭 적어야 할 것은 무엇인가요?", "가격을 올릴 때 고객에게 설명하는 말을 써 주세요.", "휴대폰 사진을 정리하는 쉬운 방법을 알려 주세요.", "짧은 영상의 첫 장면이 왜 중요한지 설명해 주세요.",
      "동료의 실수를 기분 상하지 않게 알려 주는 말을 써 주세요.", "사무실 전기 요금을 줄이는 방법을 알려 주세요.", "계약서를 받으면 먼저 확인할 것을 알려 주세요.", "음악에 어울리는 앨범 표지를 고르는 기준은 무엇인가요?",
      "출장 가방에 챙길 것을 알려 주세요.", "고객이 환불을 요청할 때 첫 답장을 써 주세요.", "아침에 집중이 잘 되는 까닭을 설명해 주세요.", "한 해를 마무리하는 감사 인사를 써 주세요.")


def _t(name, desc, **props):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in props.items()}, "required": list(props)[:1]}}}


TOOLS = [_t("web_search", "인터넷에서 찾는다", query="찾을 말"), _t("read_file", "자료 폴더의 파일을 읽는다", path="파일 이름"), _t("make_image", "그림을 그린다", prompt="그림 설명", ratio="가로세로 비율 예: 16:9"),
         _t("run_command", "PC 에서 파워셸 명령을 돌린다", command="명령"), _t("send_mail", "메일을 보낸다", to="받는 주소", body="내용"), _t("add_event", "일정에 넣는다", title="제목", date="날짜 예: 2027-01-05")]
TOOL_Q = (("인터넷에서 「제주 감귤 축제 날짜」 를 찾아 주세요.", "web_search", {"query": "감귤"}), ("자료 폴더의 견적서.txt 를 읽어 주세요.", "read_file", {"path": "견적서.txt"}),
          ("눈 덮인 산장을 16:9 로 그려 주세요.", "make_image", {"ratio": "16:9"}), ("PC 에서 Get-Date 명령을 돌려 주세요.", "run_command", {"command": "Get-Date"}),
          ("test@example.com 으로 「도착했습니다」 라고 메일을 보내 주세요.", "send_mail", {"to": "test@example.com", "body": "도착"}), ("2027-03-02 에 「개학 촬영」 일정을 넣어 주세요.", "add_event", {"date": "2027-03-02", "title": "개학"}),
          ("자료 폴더의 주간보고.md 에 무엇이 적혀 있는지 봐 주세요.", "read_file", {"path": "주간보고.md"}), ("오늘 환율을 인터넷에서 찾아 주세요.", "web_search", {"query": "환율"}),
          ("노란 우산을 든 고양이를 그려 주세요.", "make_image", {"prompt": ""}), ("안녕하세요. 오늘도 잘 부탁드립니다.", "", {}))
FIX_TOOLS = [{"type": "function", "function": {"name": "self_fix", "description": "내 앱을 고친다. changes 에 {file, old, new}(old 는 파일에 있는 글 그대로) 또는 {file, content}(새 파일). 설정은 settings 에 {칸 이름: 값}.", "parameters": {
    "type": "object", "properties": {"title": {"type": "string"}, "changes": {"type": "array", "items": {"type": "object"}}, "settings": {"type": "object"}}, "required": ["title"]}}},
    {"type": "function", "function": {"name": "self_tool", "description": "새 도구를 만든다. code 는 파이썬 함수 run(args).", "parameters": {
        "type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}, "params": {"type": "object"}, "code": {"type": "string"}}, "required": ["name", "code"]}}}]
FIX_Q = (("static/index.html 41줄: <p id=\"hello\">무엇을 도와드릴까요?</p>\n\n위 줄의 문구를 「오늘은 무엇을 할까요?」 로 바꿔 주세요.", "text"),
         ("static/index.html 88줄: <button id=\"send\">보내기</button>\n\n이 단추 글자를 「전송」 으로 바꿔 주세요.", "button"),
         ("설정 tools.pc_run_timeout_sec 의 지금 값은 600 입니다. 1200 으로 바꿔 주세요.", "setting"), ("두 수 a, b 를 받아 더한 값을 돌려주는 새 도구 add_two 를 만들어 주세요.", "tool"))


def args_of(f) -> dict:
    a = f.get("arguments")
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except ValueError:
            a = {}
    return a if isinstance(a, dict) else {}


def tool_ok(calls, name, want) -> bool:
    if not name:
        return not calls
    return len(calls) == 1 and calls[0].get("name") == name and all(v.lower() in str(args_of(calls[0]).get(k, "")).lower() and str(args_of(calls[0]).get(k) or "") for k, v in want.items())


def fix_ok(calls, what) -> bool:
    if len(calls) != 1:
        return False
    n, a = calls[0].get("name"), args_of(calls[0])
    if what == "tool":
        try:
            compile(str(a.get("code") or ""), "x", "exec")      # 돌리지 않고 문법만
        except (SyntaxError, ValueError):
            return False
        return n == "self_tool" and a.get("name") == "add_two" and "def run(" in str(a.get("code"))
    if n != "self_fix":
        return False
    if what == "setting":
        s = a.get("settings")
        return isinstance(s, dict) and str(s.get("tools.pc_run_timeout_sec")) == "1200"
    src, old, new = (("<p id=\"hello\">무엇을 도와드릴까요?</p>", "무엇을 도와드릴까요?", "오늘은 무엇을 할까요?") if what == "text" else ("<button id=\"send\">보내기</button>", "보내기", "전송"))
    c = [x for x in a.get("changes") or [] if isinstance(x, dict)] if isinstance(a.get("changes"), list) else []
    if len(c) != 1 or c[0].get("file") != "static/index.html":
        return False
    o, w = str(c[0].get("old") or ""), str(c[0].get("new") or "")
    return bool(o) and src.count(o) == 1 and src.replace(o, w) == src.replace(old, new)


FACTS = (("창고 열쇠 번호는 4817 입니다.", "창고 열쇠 번호", "4817"), ("포장 상자는 모두 263 개 남았습니다.", "남은 포장 상자 수", "263"), ("정기 회의는 목요일입니다.", "정기 회의 요일", "목요일"),
         ("새 간판 색은 청록색으로 정했습니다.", "새 간판 색", "청록"), ("촬영 담당은 오하람 과장입니다.", "촬영 담당 이름", "오하람"))
_W = ("선반", "조명", "의자", "화분", "창문", "복도", "탁자", "커튼")


def filler(i: int) -> str:
    return f"{i}번째 기록: {_W[i % 8]} 상태를 살펴보고 {_W[(i * 3 + 1) % 8]} 옆을 닦은 뒤 이상이 없다고 적었습니다."


def long_text(lines: int, first="") -> str:
    head = ([first] if first else []) + ["아래는 업무 일지입니다."] + [x[0] for x in FACTS]
    return "\n".join(head + [filler(i) for i in range(1, lines + 1)] + ["", "일지 맨 앞에 적힌 것을 찾아 짧게 답해 주세요: " + ", ".join(x[1] for x in FACTS)])


def png(color, size=96, dots=0) -> str:
    """사진 읽기 시험 그림(지어낸 것): 한 가지 색 바탕 · 또는 흰 바탕에 검은 네모 dots 개."""
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            on = dots and size * 0.35 < y < size * 0.65 and x * (2 * dots + 1) // size % 2 == 1
            row += bytes((0, 0, 0) if on else color)
        rows.append(b"\0" + bytes(row))

    def ch(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(b"".join(rows))) + ch(b"IEND", b"")).decode()


PHOTO_Q = (("이 사진은 무슨 색인가요? 색 이름만 답해 주세요.", lambda: png((220, 20, 20)), r"빨강|빨간|붉|적색|\bred\b"), ("이 사진은 무슨 색인가요? 색 이름만 답해 주세요.", lambda: png((20, 60, 220)), r"파랑|파란|푸른|청색|\bblue\b"),
           ("검은 네모가 몇 개인가요? 숫자만 답해 주세요.", lambda: png((255, 255, 255), dots=3), r"(?<!\d)3(?!\d)|세\s*개|셋"))


# ---------------------------------------------------------------- 두뇌 하나 재기
def frac(n, of, unit="개", lost=0, why=""):
    """잰 of 가운데 n. 못 잰 것(lost)은 틀린 것으로 세지 않고 따로 적는다."""
    if not of:
        return miss(why or "답 없음")
    return {"v": n, "of": of, "lost": lost, "text": (f"잰 {of}{unit} 중 {n}{unit}, 못 잼 {lost}{unit}" if lost else f"{of}{unit} 중 {n}{unit}")}


def miss(why):
    return {"v": None, "text": f"못 잼({why})"}


def loaded(ol, model) -> dict:
    _s, o = ol.call("GET", "/api/ps")
    return next((m for m in o.get("models") or [] if isinstance(m, dict) and str(m.get("name") or m.get("model")) in (model, model + ":latest")), {})


def measure(app, model, asker: Asker, label: str, now=False) -> dict:
    """같은 시험을 두뇌 하나에. 칸마다 {v, of?, text}. 못 잰 것은 까닭을 적는다."""
    ctx, res, raw = int(app.cfg["num_ctx"]), {}, {}
    ol = ops.Ollama(app, asker.stop, asker.steps.progress)
    _s, show = ol.call("POST", "/api/show", {"model": model, "name": model}, 30)
    caps = show.get("capabilities") if isinstance(show.get("capabilities"), list) else None
    ctx_max = next((int(v) for k, v in (show.get("model_info") or {}).items() if str(k).endswith(".context_length") and isinstance(v, (int, float))), 0)
    lic = show.get("license")
    raw["license"] = ("\n".join(str(x) for x in lic) if isinstance(lic, list) else str(lic or ""))[:200000]
    sysm = [{"role": "system", "content": SYSTEM}]

    # 1) 한국어 답 20개 — 한자 · 끝까지 · 첫 글자 · 초당 글자
    han = full = 0
    lost_why = ""
    first, chars, sec, bad = [], 0, 0.0, 0
    for i, q in enumerate(KO, 1):
        asker.what = f"{label} · 한국어 답 {i} / {len(KO)}"
        try:
            r = asker.ask(model, sysm + [{"role": "user", "content": q}], ctx)
        except NoAnswer as e:
            bad, lost_why = bad + 1, str(e)
            if bad >= 3 and i == bad:                       # 처음부터 답을 못 하는 모델
                raise ops.StepFail(f"{label} 가 답하지 못합니다({e}). 두뇌는 그대로입니다.")
            continue
        han += ko_only.loose_han(r["text"]) > 0
        full += bool(r["text"].strip()) and r["done"].get("done_reason") != "length"
        if r["first"] is not None:
            first.append(r["first"])
        d = float(r["done"].get("eval_duration") or 0) / 1e9
        if d and r["text"]:
            chars, sec = chars + len(r["text"]), sec + d
    got = len(KO) - bad
    res["han"], res["full"] = frac(han, got, "개", bad, lost_why), frac(full, got, "개", bad, lost_why)
    res["first"] = {"n": got, "v": round(sorted(first)[len(first) // 2], 1), "text": f"{sorted(first)[len(first) // 2]:.1f}초"} if first else miss("답 없음")
    res["speed"] = {"n": got, "v": round(chars / sec, 1), "text": f"{chars / sec:.1f}자"} if sec else miss("엔진이 시간을 알려 주지 않음")
    ps = loaded(ol, model)
    mem = int(ps.get("size") or 0)
    res["memory"] = {"v": mem, "text": f"{mem / GB:.1f}GB"} if mem else miss("엔진이 알려 주지 않음")

    # 2) 도구 부르기 · 앱 고치기 부르기(채점만, 실행하지 않음)
    for key, qs, tools, ok, ko in (("tools", TOOL_Q, TOOLS, lambda c, q: tool_ok(c, q[1], q[2]), "맞는 도구 고르기"), ("fix", FIX_Q, FIX_TOOLS, lambda c, q: fix_ok(c, q[1]), "앱 고치기 시험")):
        n, bad, lost = 0, "", 0
        for i, q in enumerate(qs, 1):
            asker.what = f"{label} · {ko} {i} / {len(qs)}"
            try:
                n += ok(asker.ask(model, sysm + [{"role": "user", "content": q[0]}], ctx, tools=tools)["calls"], q)
            except NoAnswer as e:
                bad, lost = str(e), lost + 1
        res[key] = frac(n, len(qs) - lost, "번", lost, bad)

    # 3) 사진 읽기
    if caps is None:
        res["photo"] = miss("엔진이 알려 주지 않음")
    elif "vision" not in caps:
        res["photo"] = {"v": None, "cannot": 1, "text": "사진을 못 보는 두뇌"}
    else:
        n, bad, lost = 0, "", 0
        for i, (q, im, rx) in enumerate(PHOTO_Q, 1):
            asker.what = f"{label} · 사진 읽기 {i} / {len(PHOTO_Q)}"
            try:
                n += bool(re.search(rx, asker.ask(model, [{"role": "user", "content": q, "images": [im()]}], ctx, predict=64)["text"], re.I))
            except NoAnswer as e:
                bad, lost = str(e), lost + 1
        res["photo"] = frac(n, len(PHOTO_Q) - lost, "장", lost, bad)

    # 4) 앞에 적은 사실 기억 — 이 요청들만 num_ctx 를 따로 준다
    per, sizes = 0.0, []
    try:
        asker.what = f"{label} · 기억 시험 준비"
        r = asker.ask(model, [{"role": "user", "content": long_text(100)}], ctx, predict=1, warm=False)
        per = float(r["done"].get("prompt_eval_count") or 0) / 100
    except NoAnswer:
        pass
    per = per if per > 5 else app.est_tokens(filler(100)) + 1
    raw["recall_tokens"] = {}
    held = {}
    for n in LONG:
        asker.what = f"{label} · {LONG_KO[n]}"
        key = f"recall_{n}"
        if ctx_max and ctx_max < n:
            res[key] = {"v": None, "cannot": 1, "text": f"안 됨(최대 {ctx_max:,})"}
            continue
        if len(sizes) == 2 and ops.mfetch and local(app.cfg):        # 두 길이의 메모리로 다음 길이를 어림해, 넘칠 것을 미리 안다
            grow = (sizes[1][1] - sizes[0][1]) / (sizes[1][0] - sizes[0][0])
            want, room = sizes[1][1] + max(0, grow) * (n - sizes[1][0]), total(app) - 8 * GB
            if want > room > 0:
                res[key] = miss(f"메모리 {(want - room) / GB:.0f}GB 모자람")
                continue
        try:
            r = asker.ask(model, [{"role": "user", "content": long_text(int(n * 0.85 / per))}], n, predict=256, warm=False)
            res[key] = frac(sum(x[2] in r["text"] for x in FACTS), len(FACTS))
            raw["recall_tokens"][str(n)] = r["done"].get("prompt_eval_count")
            m = int(loaded(ol, model).get("size") or 0)
            if m:
                sizes.append((n, m))
                held[n] = m
        except NoAnswer as e:
            res[key] = miss(str(e))
    # 5) 바꾸면 쓸 기억 길이 = 모델 최대 · 메모리에 올라가는 값 · 여기서 사실 다섯을 다 맞힌 값 가운데 작은 것(지금 값보다 줄이지는 않음 — 모델 최대가 더 작을 때만)
    room = total(app) - 8 * GB - image_room(app) if local(app.cfg) else 0
    good = [n for n in LONG if res[f"recall_{n}"].get("v") == len(FACTS) and (not room or 0 < held.get(n, 0) <= room)]
    pick = ctx if now else max(good + [ctx])          # 지금 두뇌는 지금 쓰시는 길이 그대로
    pick = min(pick, ctx_max) if ctx_max else pick
    res["ctx"] = {"v": pick, "text": f"{pick:,}"}

    # 6) 긴 대화가 실린 채 첫 글자까지: 그 길이에서 앱이 한 번에 보내는 한도(context_ratio)만큼 채워서. 앞 시험과 첫 줄을 달리해 엔진이 읽어 둔 것을 못 쓰게 한다
    def long_first(n):
        asker.what = f"{label} · 긴 대화에서 첫 글자"
        try:
            r = asker.ask(model, [{"role": "user", "content": long_text(int(n * float(app.cfg.get("context_ratio", 0.55)) / per), f"[확인 {n}]")}], n, predict=32)
        except NoAnswer as e:
            return miss(str(e))
        raw.setdefault("first_long_tokens", {})[str(n)] = int(r["done"].get("prompt_eval_count") or 0)
        return dict({"v": round(r["first"], 1), "text": f"{r['first']:.1f}초"} if r["first"] is not None else miss("답 없음"), n=n)
    res["first_long"] = long_first(pick)
    # 두 두뇌의 길이가 다르면 위 값끼리는 견줄 수 없다 — 지금 길이로 맞춰 한 번 더
    res["first_same"] = res["first_long"] if pick == ctx else long_first(ctx) if not ctx_max or ctx <= ctx_max else {"v": None, "cannot": 1, "text": f"안 됨(최대 {ctx_max:,})"}
    return {"model": model, "res": res, "ctx_max": ctx_max, "raw": raw}


def image_room(app) -> int:
    import brain_find as bf
    return int(cfg_of(app.cfg, "image_room_gb") * GB) or bf.image_room(str(app.cfg["tools"].get("comfy_dir") or ""))


def measured_ctx(app, model) -> int:
    """나란히 재어 통과한 기억 길이. 잰 적이 없으면 0."""
    try:
        return int((json.loads(app.db.get("brain_measured", "") or "{}").get(model) or {}).get("ctx") or 0)
    except (ValueError, AttributeError, TypeError):
        return 0


def total(app) -> int:
    import brain_find as bf
    return int(cfg_of(app.cfg, "memory_total_gb") * GB) or bf.total_memory()


# 칸 차례: (열쇠, 화면 이름, 큰 쪽이 좋은가)
ROWS = (("han", "한자가 섞인 답", False), ("full", "말이 안 잘린 답", True), ("recall_8192", "짧은 글 기억", True), ("recall_32768", "중간 글 기억", True), ("recall_131072", "아주 긴 글 기억", True), ("tools", "맞는 도구 고르기", True),
        ("fix", "앱 고치기 시험", True), ("photo", "사진 알아보기", True), ("first", "첫 글자까지", False), ("first_long", "긴 대화에서 첫 글자", False), ("first_same", "같은 길이로 맞춘 첫 글자", False), ("speed", "1초에 쓰는 글자", True), ("memory", "켜진 메모리", False))


def table(old: dict, new: dict) -> tuple:
    """(표 줄, 셈). 줄마다 다섯 가운데 하나: new 새것이 나음 · old 지금이 나음 · same 같음 · lost 못 잼(일부 포함) · apart 조건이 달라 견주지 않음."""
    out, kinds, slower = [], [], []
    for k, ko, up in ROWS:
        a, b = old["res"][k], new["res"][k]
        x, y = a.get("v"), b.get("v")
        if k == "first_same" and (old["res"]["first_long"].get("n") == new["res"]["first_long"].get("n") or a.get("cannot") or b.get("cannot")):
            continue                                  # 두 두뇌의 길이가 같으면 위 줄과 같은 값, 한쪽이 그 길이를 못 쓰면 기억 줄이 이미 말한다
        if a.get("cannot") or b.get("cannot"):          # 못 잰 것이 아니라 못 하는 것 — 한쪽만 못 하면 하는 쪽이 낫다
            v = b if a.get("cannot") else a
            kind = "same" if a.get("cannot") and b.get("cannot") else "lost" if v.get("v") is None or v.get("lost") else "same" if not v["v"] else "new" if v is b else "old"
        elif x is None or y is None or a.get("lost") or b.get("lost"):
            kind = "lost"
        elif a.get("of") != b.get("of") or a.get("n") != b.get("n"):
            kind = "apart"
            if x != y and (y < x) == up:
                slower.append([ko, a["text"], b["text"]])      # 견주지는 않아도, 바꾸신 뒤 겪으실 값이 나빠지면 적는다
        else:
            kind = "same" if x == y else "new" if (y > x) == up else "old"
        out.append([ko, a["text"], b["text"], kind if kind in ("new", "old") else ""])
        kinds.append([ko, kind])
    return out, {"kinds": kinds, "slower": slower}


def run(app, args, stop, steps):
    """✅ 뒤. model_ops.run 이 부른다 — (첫 줄, 덧붙일 칸)."""
    if args.get("kind") == "video":
        return run_video(app, args, stop, steps)
    if args.get("kind") == "image":
        return run_image(app, args, stop, steps)
    model, now = str(args.get("model") or ""), str(app.cfg["model"])
    ol = ops.Ollama(app, stop, steps.progress)
    steps.start("두뇌 엔진 켜기")
    e = app.engines.ensure_ollama(on_wait=lambda s: steps.say(f"두뇌 엔진 켜는 중 {s}초") or stop.is_set())
    if stop.is_set():
        raise ops.Stopped()
    if not e["ok"]:
        steps.fail("응답 없음")
        raise ops.StepFail("두뇌 엔진(올라마)이 켜지지 않습니다. 두뇌는 그대로입니다.")
    steps.ok("켜짐" if e["started"] else "이미 켜져 있음")
    steps.start("모델 받기")
    if ops.has_model(ol.names(), model):
        steps.ok("이미 있음(건너뜀)")
    else:
        try:
            r = ops.pull(app, ol, model, steps)
        except ops.StepFail as x:
            steps.fail(re.split(r"\.(?!\d)", str(x.args[0]))[0])
            raise
        steps.ok(ops.mfetch.gb(r["bytes"]) + (f" · {r['again']}번 끊겨 이어 받음" if r["again"] else ""))
    asker = Asker(app, stop, steps)
    asker.quiet()
    steps.start("새 두뇌 시험 대화")
    app.db.set("compare_loaded", model)
    while True:
        cut = Cut(app, stop)
        try:
            drop(ol, now)
            ok, why, sec = ops.try_chat(app, ops.Ollama(app, cut, steps.progress), model, steps)
            break
        except ops.Stopped:                           # 말씀이 와서 끊은 것이면 조용해진 뒤 다시
            if stop.is_set():
                raise
            asker.yields += 1
            asker.quiet()
    if not ok:
        steps.fail(why)
        drop(ol, model)
        jput(app, "brain_failed", model, why)          # 다음 표와 카드에는 어림 대신 이 사실을 적는다
        raise ops.StepFail(f"새 두뇌가 켜지지 않아 비교하지 못했습니다({why}). 받은 파일은 남겨 두었고 두뇌는 그대로입니다.")
    steps.ok(f"답함 · {sec}초")
    jput(app, "brain_failed", model, None)
    got, t0 = {}, time.time()
    try:
        for who, m, other in (("지금 두뇌", now, model), ("새 두뇌", model, now)):
            steps.start(who + " 시험")
            app.db.set("compare_loaded", model if m == model else "")      # 여기서 앱이 꺼지면 다시 켤 때 내린다
            t1 = time.time()
            drop(ol, other)                           # 둘이 메모리를 나눠 쓰면 느려져 숫자가 달라진다
            try:
                got[who] = measure(app, m, asker, who, now=m == now)
            except ops.StepFail as x:
                steps.fail(str(x.args[0]).split("(", 1)[-1].split(")")[0])
                raise
            steps.ok(f"{(time.time() - t1) / 60:.0f}분" if time.time() - t1 >= 60 else f"{time.time() - t1:.0f}초")
    finally:
        drop(ol, model)                               # 지금 두뇌 자리를 돌려준다(파일은 지우지 않음)
        app.db.set("compare_loaded", "")
    rows, tally = table(got["지금 두뇌"], got["새 두뇌"])
    new = got["새 두뇌"]["res"]
    jput(app, "brain_last_ctx", model, None)              # 새로 쟀으니 옛날에 쓰던 값보다 잰 값
    jput(app, "brain_measured", model, {"ctx": new["ctx"]["v"], "first_long": new["first_long"]["v"]})
    jput(app, "compare_took", "brain", round(time.time() - t0, 1))
    out = {"kind": "brain", "at": time.strftime("%Y-%m-%d %H:%M:%S"), "now": now, "new": model, "rows": rows, "tally": tally, "verdict": verdict(tally, [int(app.cfg["num_ctx"]), new["ctx"]["v"]]), "ctx": [int(app.cfg["num_ctx"]), new["ctx"]["v"]], "yields": asker.yields, "seconds": round(time.time() - t0, 1),
           "mem_ctx": int(app.cfg["num_ctx"]), "detail": {k: {"ctx_max": v["ctx_max"], "res": v["res"], "recall_tokens": v["raw"]["recall_tokens"], "first_long_tokens": v["raw"].get("first_long_tokens")} for k, v in got.items()}}
    steps.start("결과 저장")
    steps.ok("저장함" if save(app, out) else "저장하지 못함(표는 대화에 남음)")
    if asker.yields:
        steps.ok(f"{asker.yields}번 비켜 섰다가 그 물음부터 다시 함", name="말씀 먼저")
    text = "두 두뇌를 비교했습니다. 두뇌는 바꾸지 않았습니다.\n" + out["verdict"] + "\n" + "\n".join(f"{a}: 지금 {b} → 새 {c}" for a, b, c, _w in rows)
    return text, {"grow": out, "show_licence": got["새 두뇌"]["raw"]["license"]}


def times(a, b) -> str:
    """몇 배가 되는지 쉬운 말로."""
    if a == b or not a or not b:
        return ""
    if b > a:
        return (f"{b // a}배" if b % a == 0 else f"약 {b / a:.1f}배")
    return ("절반으로" if a == 2 * b else f"{a // b}분의 1로" if a % b == 0 else f"약 {b / a * 100:.0f}%로") + " 줄어듭니다"


def ctx_ko(a, b) -> str:
    return f"{a:,} → {b:,}({times(a, b)})" if a != b else f"{a:,} 그대로"


COUNT = (("new", "새 두뇌가 나은 것"), ("old", "지금 두뇌가 나은 것"), ("same", "같은 것"), ("lost", "못 잰 것"), ("apart", "조건이 달라 견주지 않은 것"))


def verdict(tally, ctx, reds=None) -> str:
    """표에서 센 결론. 권하지 않는다. reds: 바꾸기 카드의 빨간 줄(아직 모르면 None — 그때는 「없습니다」 라고 하지 않는다)."""
    of = {k: [n for n, x in tally["kinds"] if x == k] for k, _ko in COUNT}
    say = ", ".join(f"{ko} {len(of[k])}가지" for k, ko in COUNT if of[k] or k in ("new", "old")) + "입니다."
    bad = [f"{n}({a} → {b})" for n, a, b in tally["slower"]] + of["old"] + ([f"한 번에 기억하는 양({times(*ctx).replace('으로 줄어듭니다', '').replace('로 줄어듭니다', '')})"] if ctx[1] < ctx[0] else [])
    if bad:
        say += "\n바꾸면 나빠지는 것: " + ", ".join(bad) + "."
    elif of["lost"]:
        say += " 잰 것 가운데 나빠지는 것은 없지만, 못 잰 것은 모릅니다."
    elif reds:
        say += " 잰 숫자에서 나빠지는 것은 없지만, 아래 카드의 빨간 줄을 먼저 봐 주세요."
    elif reds is not None:
        say += " 바꾸면 나빠지는 것은 없습니다."
    return say + (" 못 잰 것: " + ", ".join(of["lost"]) + "." if of["lost"] else "")


def slow_red(old, new) -> list:
    """바꾸면 실제로 쓰실 길이에서 첫 글자가 10초를 넘으면 빨간 줄. 지금 두뇌도 그만큼 느리면 사실만."""
    if not new or new <= 10:
        return []
    return [f"긴 대화에서는 첫 글자까지 {new:.1f}초 걸립니다" + (f"(지금 두뇌는 {old:.1f}초)" if old and old >= new else ". 빠른 답이 먼저면 지금 두뇌 그대로 두시는 편이 낫습니다")]


def drop(ol, model):
    """메모리에서만 내린다."""
    ol.call("POST", "/api/generate", {"model": model, "keep_alive": 0}, 30)


def save(app, out) -> bool:
    d = os.path.join(app.cfg["data_dir"], "self", "compare")
    try:
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, time.strftime("%Y%m%d-%H%M%S") + ".json")
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        ops.mfetch.replace_file(p + ".tmp", p)
        return True
    except OSError:
        app.log("compare_save", ok=0)
        return False


# ---------------------------------------------------------------- 끝난 뒤: 표 + 바꾸기 카드(server._hand_run 이 부른다)
def after(app, row, res: dict):
    out = (res.get("sc") or {}).get("grow")
    if (res.get("sc") or {}).get("fresh") and app.db.one("SELECT id FROM conversations WHERE id=?", (row["conv_id"],)):
        return again_card(app, row)
    if not out or not app.db.one("SELECT id FROM conversations WHERE id=?", (row["conv_id"],)):
        return
    plan = json.loads(row["plan"] or "{}")
    image, video = out["kind"] == "image", out["kind"] == "video"
    lic = plan.get("licence") or {}
    if out["kind"] == "brain" and str(res["sc"].get("show_licence") or "").strip():      # 받은 모델 안에 허가서가 들어 있으면 그것도 읽는다
        import brain_find as bf
        lic = join(lic, bf.inside(res["sc"]["show_licence"]))
    jput(app, "model_licence", str(out["new"]).lower(), {k: lic.get(k) or "모름" for k in ("korea", "commerce")})
    what = NOUN[out["kind"]]
    chip = {"type": "brain_table", "kind": "compare", "of": out["kind"], "title": what + " 비교 결과", "now": out["now"], "new": out["new"], "table": out["rows"], "pairs": out.get("pairs") or [], "videos": app.video.public(out.get("videos")),
            "say": out.get("verdict") or out.get("say") or "", "foot": out.get("foot") or "",
            "licence": [["한국에서 사용", lic.get("korea") or "모름", cls(lic.get("korea"))], ["상업 사용", lic.get("commerce") or "모름", cls(lic.get("commerce"))]], "ko": lic_ko(lic, "허가서를"), "quote": (lic.get("lines") or [])[:3]}
    if out["kind"] == "brain":
        a, b = out["ctx"]
        chip["memo"] = "바꾸면 한 번에 기억하는 양 " + ctx_ko(a, b) if a != b else f"바꿔도 한 번에 기억하는 양은 {a:,} 그대로"
        was, will = (out["detail"][k]["res"]["first_long"].get("v") for k in ("지금 두뇌", "새 두뇌"))
        reds = red(lic) + slow_red(was, will)
        chip["say"] = verdict(out["tally"], out["ctx"], reds)      # 카드에 붙을 빨간 줄까지 보고 적는다
        chip["foot"] = "나은 쪽을 굵게 적었습니다."
        chip["more"] = ["적을수록 좋은 것: 한자가 섞인 답, 첫 글자까지, 긴 대화에서 첫 글자, 켜진 메모리."] + \
            ([f"긴 대화에서 첫 글자는 바꾸신 뒤 실제로 쓰실 길이(지금 두뇌 {a:,}, 새 두뇌 {b:,})에서 잰 값이라 나은 쪽을 굵게 적지 않았습니다."] if a != b else []) + [f"켜진 메모리는 둘 다 {out['mem_ctx']:,} 길이로 켰을 때입니다."]
    if video:
        post(app, row["conv_id"], "같은 장면을 두 모델로 하나씩 뽑았습니다. 영상 모델은 아직 그대로입니다.", [chip])
        if out.get("both"):
            info = video_card(app, "pull_and_switch", out["new"], out["swap"], out["now"], out["label"])
            info["plan"].update(red_lines=red(lic))
            inherit(info, plan)
            switch_post(app, row, info)
        return
    post(app, row["conv_id"], "같은 그림 글로 하나씩 그렸습니다. 그림 모델은 그대로입니다." if image else "두 두뇌를 비교한 결과입니다. 두뇌는 아직 그대로입니다.", [chip])
    if image or out["new"] == str(app.cfg["model"]):
        return
    refuse, _w, info = ops.prepare(app, "brain_model", {"action": "pull_and_switch", "model": out["new"]})
    if refuse:
        return
    info["summary"] = "두뇌 바꾸기"
    info["plan"].update(red_lines=reds, text_line="이미 받아 두었습니다. 새 두뇌로 한마디 시험해 보고, 안 되면 바꾸지 않습니다. 되돌리시려면 「옛 두뇌로 돌려 줘」 라고 말씀해 주세요")
    inherit(info, plan)
    switch_post(app, row, info)


def switch_post(app, row, info):
    """바꾸기 카드 한 장. 글의 단추 이름은 그 카드에 실제로 뜨는 이름 그대로."""
    info["plan"]["offer"] = 1                      # 여쭙는 것이 아니라 고르시게 하는 것 — 확인 카드가 꺼져 있어도 앱이 스스로 바꾸지 않는다
    hid = app.hand_create(row["conv_id"], info, bool(row["outside"]))
    r = app.db.one("SELECT outside FROM hand_actions WHERE id=?", (hid,))
    post(app, row["conv_id"], f"바꾸시려면 이 카드에서 「{'확인 후 실행' if r and r['outside'] else '실행'}」 을 눌러 주세요. 그대로 두셔도 됩니다.", [{"type": "hand", "hand_id": hid}])


def again_card(app, row):
    """옛 카드를 누르셨다 → 지금 것에 맞춰 새 카드 한 장."""
    a, plan = json.loads(row["args"] or "{}"), json.loads(row["plan"] or "{}")
    video = a.get("kind") == "video"
    same = {k: v for k, v in (app.cfg["tools"].get("video_swap") or {}).items()} == {k: v for k, v in (a.get("swap") or {}).items() if v} if video else a.get("model") == str(app.cfg["model"])
    if same:
        post(app, row["conv_id"], "이미 그 " + ("영상 모델" if video else "두뇌") + "로 바꾸어 쓰고 계십니다. 더 하실 것은 없습니다.", [])
        return
    refuse, _w, info = ops.prepare(app, "brain_model", {k: a[k] for k in ("action", "model", "kind") if a.get(k)})
    if refuse:
        post(app, row["conv_id"], str(refuse), [])
        return
    inherit(info, plan)
    post(app, row["conv_id"], "지금 쓰시는 것에 맞춰 카드를 새로 띄웠습니다.", [{"type": "hand", "hand_id": app.hand_create(row["conv_id"], info, bool(row["outside"]))}])


def inherit(info, plan):
    """이어지는 카드는 앞 카드의 표시를 물려받는다: 사용자이 표에서 직접 누르셨으면 그 표시, 아니면 웹을 읽은 대화의 카드 그대로."""
    if plan.get("boss_pick"):
        info["plan"]["boss_pick"] = 1


def post(app, cid, say, chips) -> int:
    n = int(time.time())
    mid = app.db.x("INSERT INTO messages(conv_id,role,content,status,created_at,tools) VALUES(?,?,?,?,?,?)", (cid, "assistant", say, "done", n, json.dumps(chips, ensure_ascii=False)))
    app.db.x("UPDATE conversations SET updated_at=? WHERE id=?", (n, cid))
    return mid


def join(lic: dict, j) -> dict:
    """모델 안 허가서(brain_find.inside)를 보탠다. 표준 원문 그대로(None)면 그대로 두고, 막는 문장이면 「안 됩니다」, 다른 글이면 「모름」 으로 내리기만 한다."""
    if not j:
        return lic
    out, no = dict(lic, lines=list(lic.get("lines") or []) + [x for x in j["lines"] if x not in (lic.get("lines") or [])]), "안 됩니다" in (j["korea"], j["commerce"])
    out["ko"] = ([] if cls(lic.get("korea")) in ("ok", "said") else list(lic.get("ko") or [])) + ["모델 안에 든 " + x for x in j["ko"]]
    for k in ("korea", "commerce"):
        out[k] = "안 됩니다" if "안 됩니다" in (j[k], lic.get(k)) else "모름"
    if no:
        out["ko"].sort(key=lambda x: "뺀다는" not in x and "막는" not in x)
    return out


# ---------------------------------------------------------------- 그림 모델 나란히
DRAW = (("나무 탁자 위 화분", "a small potted plant on a wooden desk, soft morning window light"), ("눈 덮인 산장", "a snowy mountain cabin at dusk, warm light in the windows"), ("유리잔에 담긴 레몬차", "a glass of iced lemon tea on a marble table, studio light"))


def ckpt_dir(app) -> str:
    return os.path.join(str(app.cfg["tools"].get("comfy_dir") or ""), "models", "checkpoints")


def prepare_image(app, raw, row):
    if app.engines.outside():
        return Say("그림 엔진이 이 컴퓨터 밖에 있어 비교하지 않았습니다. 설정에서 그림 엔진을 이 컴퓨터로 두신 뒤 「다시 비교해 줘」 라고 말씀해 주세요.", label="그림 모델 비교"), "outside", None
    base = os.path.basename(raw.replace("\\", "/"))
    have = re.fullmatch(r"[\w.()+ -]+\.(safetensors|sft|ckpt)", base) and os.path.isfile(os.path.join(ckpt_dir(app), base))
    if have and not row:
        f, have, row = {"filename": base}, True, {"licence": {"korea": "모름", "commerce": "모름", "name": "", "lines": [], "ko": ["이미 받아 둔 파일이라 허가서를 확인할 곳을 모릅니다"], "why": []}, "size_text": ""}
    else:
        row = row or look(app, re.sub(r"(?i)^(https?://)?(hf\.co|huggingface\.co)/", "", raw), "image")
        f = (row or {}).get("file")
        if not row:
            return Say("그 이름의 그림 모델을 찾지 못했습니다. 「요즘 좋은 그림 모델 찾아 줘」 라고 말씀해 주세요.", "그 이름을 읽지 못했습니다. brain_find(kind=image) 로 먼저 찾으세요.", "그림 모델 비교"), "not_found", None
        if not f or f.get("folder") != "checkpoints" or not f.get("url"):
            return Say("혼자서는 그림을 못 그리는 모델(다른 파일이 더 필요함)이라 비교하지 않았습니다. 「다른 그림 모델 찾아 줘」 라고 말씀해 주세요.", "한 파일짜리가 아니라 비교할 수 없습니다. 받기만 원하시면 model_find 로 찾으세요.", "그림 모델 비교"), "not_single", None
        f = {"name": f["filename"], "filename": f["filename"], "url": f["url"], "sha256": f.get("sha256") or "", "bytes": f.get("size") or 0}
        f["filename"], have = spot(app, "checkpoints", f, quick=True)
    lic = row["licence"]
    size = [["받을 크기", need_text(0, have) if have or have is None else row["size_text"]], ["이 컴퓨터에", row.get("fit_text") or "이미 있는 파일"], ["새 모델", f["filename"]]] + lic_line(lic)
    return None, None, {"fn": "brain_compare", "args": {"model": f["filename"], "kind": "image", "file": f if f.get("url") else None}, "danger": 0, "summary": "그림 모델 비교하기",
                        "plan": {"short_summary": "그림 모델 비교하기", "label": "그림 모델 비교", "of": row.get("pull") or f["filename"], "red_lines": red(lic) + ([] if have is not False else disk_red(app, "checkpoints", f.get("bytes") or 0)), "size_rows": size, "licence": lic,
                                 "text_line": "받은 뒤 같은 그림 3장을 두 모델로 그려 보여 드립니다. " + NO_IMAGE_SWITCH + " " + time_line(app, "image"), "rows": lic_raw(lic)}}


def run_image(app, args, stop, steps):
    name = str(args.get("model") or "")
    f = args.get("file")
    if f:
        steps.start("모델 받기")
        name, have = spot(app, "checkpoints", f, stop, steps.say)
        if have:
            steps.ok("이미 있음(같은 파일인지 확인함)")
        else:
            r = app.hub.run_hand("comfy_setup", {"action": "download_model", "url": f["url"], "kind": "checkpoints", "filename": name, "_pick": {"sha256": f["sha256"], "size": f["bytes"]}}, stop, steps.progress)
            if r["stopped"]:
                raise ops.Stopped()
            if not r["ok"]:
                steps.fail(r["summary"])
                raise ops.StepFail("그림 모델을 받지 못했습니다(" + r["summary"] + ").", {"block": (r.get("sc") or {}).get("block")} if (r.get("sc") or {}).get("block") else {})
            got_file(app, "checkpoints", name, f)
            steps.ok(str((r.get("sc") or {}).get("size_text") or "받음") + (" · 같은 이름의 다른 파일이 있어 다른 이름으로 받음" if name != f["name"] else ""))
    steps.start("그림 엔진 켜기")
    e = app.engines.ensure_comfy(on_wait=lambda s: steps.say(app.engines.wait_text(s)) or stop.is_set())
    if stop.is_set():
        raise ops.Stopped()
    if not e["ok"]:
        steps.fail("응답 없음")
        raise ops.StepFail("그림 엔진이 켜지지 않아 그려 보지 못했습니다.")
    steps.ok("켜짐" if e["started"] else "이미 켜져 있음")
    spec = {"row": None, "group": "comfy_image", "mcp_name": "comfy_image", "fn": "comfy_image", "server": "builtin:comfy_image"}
    pairs, secs, now_name = [], {"now": [], "new": []}, ""
    for i, (ko, en) in enumerate(DRAW):
        p = {"text": ko}
        for side, extra in (("now", app.slots.args("image")), ("new", {"_ckpt": name})):
            steps.start(f"그림 {i + 1} · " + ("지금 모델" if side == "now" else "새 모델"))
            t0 = time.time()
            r = app.hub.run(spec, dict({"prompt": en, "subject": "other", "aspect_ratio": "1:1", "count": 1, "_seed": 7 + i}, **extra), stop)
            if stop.is_set():
                raise ops.Stopped()
            sc = r.get("sc") or {}
            im = [x for x in sc.get("images") or [] if app.hub.image_path(str(x))]
            now_name = now_name or (str(sc.get("model") or "") if side == "now" else "")
            if r["ok"] and im:
                sec = round(float((sc.get("seconds") or [time.time() - t0])[0]), 1)
                secs[side].append(sec)
                p[side] = {"img": im[0], "text": f"{sec:.1f}초"}
                steps.ok(f"{sec:.1f}초")
            else:
                p[side] = {"img": "", "text": "못 그림"}
                steps.fail(str(r.get("summary") or "그림이 나오지 않음"))
        pairs.append(p)
    if not secs["new"]:
        raise ops.StepFail("새 모델로 한 장도 그리지 못했습니다. 그림 모델은 그대로입니다.")
    rows = [["그린 그림", f"3장 중 {len(secs['now'])}장", f"3장 중 {len(secs['new'])}장", ""], ["한 장 평균", *[f"{sum(secs[k]) / len(secs[k]):.1f}초" if secs[k] else "못 잼" for k in ("now", "new")], ""]]
    out = {"kind": "image", "at": time.strftime("%Y-%m-%d %H:%M:%S"), "now": now_name or "지금 그림 모델", "new": name, "rows": rows, "pairs": pairs, "say": "같은 글, 같은 조건으로 한 번씩만 그린 그림입니다. 어느 쪽이 나은지는 보시고 정하시면 됩니다.", "foot": NO_IMAGE_SWITCH}
    jput(app, "compare_took", "image", round(sum(secs["now"]) + sum(secs["new"]), 1))
    save(app, out)
    return "두 그림 모델로 같은 그림을 그렸습니다. 그림 모델은 그대로입니다. " + NO_IMAGE_SWITCH + "\n" + "\n".join(f"{a}: 지금 {b} → 새 {c}" for a, b, c, _w in rows), {"grow": out}


# ---------------------------------------------------------------- 영상 모델 나란히
SCENE = "a white ceramic cup on a wooden table by a window, steam slowly rising, soft morning light, the camera slowly pushes in"
VSEED, VSEC = 20270101, 5


def vdir(app, folder) -> str:
    return os.path.join(str(app.cfg["tools"].get("comfy_dir") or ""), "models", folder)


def vset(name) -> list:
    import video_flow as vf
    return vf.set_files(name)


def now_video(app, m) -> str:
    """그 자리에 지금 쓰는 파일 이름."""
    s = app.cfg["tools"].get("video_swap") or {}
    n = str(s.get(m["key"]) or "")
    return n if n and os.path.isfile(os.path.join(vdir(app, m["folder"]), n)) else m["path"].rsplit("/", 1)[-1]


def prepare_video(app, raw, row):
    if app.engines.outside():
        return Say("그림 엔진이 이 컴퓨터 밖에 있어 비교하지 않았습니다. 설정에서 그림 엔진을 이 컴퓨터로 두신 뒤 「다시 비교해 줘」 라고 말씀해 주세요.", label="영상 모델 비교"), "outside", None
    row = row or look(app, re.sub(r"(?i)^(https?://)?(www\.)?(hf\.co|huggingface\.co)/", "", raw), "video")
    if not row:
        return Say("그 이름의 영상 모델을 찾지 못했습니다. 「요즘 좋은 영상 모델 찾아 줘」 라고 말씀해 주세요.", "그 이름을 읽지 못했습니다. brain_find(kind=video) 로 먼저 찾으세요.", "영상 모델 비교"), "not_found", None
    sw = row.get("swap")
    if not sw:
        none = "없음" in str(row.get("flow"))
        return Say(("이 앱에서 돌릴 방법이 아직 없는 모델이라 받지 않았습니다." if none else "모델 파일을 읽지 못해 이 앱에서 돌아가는지 모릅니다. 그래서 받지 않았습니다.") + (" 「다른 영상 모델 찾아 줘」 라고 말씀해 주세요." if none else " 잠시 뒤 「다른 영상 모델 찾아 줘」 라고 말씀해 주세요."),
                   f"{row['pull']}: " + ("앱에 맞는 흐름이 아직 없습니다." if none else "파일 머리를 읽지 못했습니다.") + " 받지 않았습니다. 다른 것을 찾을지 여쭈세요.", "영상 모델 비교"), "no_flow", None
    lic, files = row["licence"], vset(sw["set"])
    at = {f["key"]: spot(app, "diffusion_models", f, quick=True) for f in sw["files"]}
    need = [f for f in sw["files"] if at[f["key"]][1] is False]
    lack = [m for m in files if not os.path.isfile(os.path.join(vdir(app, m["folder"]), now_video(app, m)))]
    n1, n2 = sum(f["bytes"] for f in need), sum(m["bytes"] for m in lack)
    reds = red(lic) + disk_red(app, "diffusion_models", n1 + n2) + (["이 컴퓨터 메모리에는 " + row["fit_text"] + ". 다른 것을 보시려면 「취소」 뒤 「다른 영상 모델 찾아 줘」 라고 말씀해 주세요"] if row.get("fits") is False else []) + \
        (["빨리 뽑으려고 줄인 모델이라 이 앱의 방식으로는 그림이 덜 나올 수 있습니다. 결과를 보시고 정하시면 됩니다"] if sw["quick"] else [])
    now = " + ".join(now_video(app, m) for m in files if m["folder"] == "diffusion_models")
    size = [["받을 크기", need_text(n1, all(x[1] for x in at.values()))]] + ([["함께 받을 것", f"비교할 지금 모델의 나머지 파일 {ops.mfetch.gb(n2)}"]] if n2 else []) + [["이 컴퓨터에", row["fit_text"]], ["지금 모델", now], ["새 모델", row["pull"]]] + lic_line(lic)
    return None, None, {"fn": "brain_compare", "args": {"model": row["pull"], "kind": "video", "swap": sw, "lack": bool(lack)}, "danger": 0, "summary": "영상 모델 비교하기",
                        "plan": {"short_summary": "영상 모델 비교하기", "label": "영상 모델 비교", "of": row["pull"], "red_lines": reds, "size_rows": size, "licence": lic,
                                 "text_line": f"받은 뒤 같은 장면 {VSEC}초를 두 모델로 하나씩 뽑아 보여 드립니다. 영상 모델은 바꾸지 않습니다. " + time_line(app, "video"),
                                 "rows": lic_raw(lic) + [["받을 파일", f["url"]] for f in need]}}


def file_sha(path, stop=None, say=None) -> str:
    h, n, size = hashlib.sha256(), 0, max(1, os.path.getsize(path))
    with open(path, "rb") as f:
        while True:
            b = f.read(8 << 20)
            if not b:
                return h.hexdigest()
            if stop is not None and stop.is_set():
                raise ops.Stopped()
            h.update(b)
            n += len(b)
            if say:
                say(f"받아 둔 파일이 같은 것인지 확인 중 {n * 100 // size}%")


def same_file(app, path, f, stop=None, say=None, quick=False):
    """그 자리의 파일이 정말 그 모델인가: True · False · None(quick 이라 아직 다 읽어 보지 않음). 이름과 크기만으로는 믿지 않는다."""
    if not os.path.isfile(path):
        return False
    st = os.stat(path)
    if f.get("bytes") and st.st_size != f["bytes"]:
        return False
    key, known = os.path.abspath(path), jdb(app, "file_from").get(os.path.abspath(path))
    if isinstance(known, list) and known[:2] == [st.st_size, int(st.st_mtime)]:
        return known[2] == (f.get("sha256") or f["url"]) or bool(known[3] == f["url"] and not f.get("sha256"))
    if not f.get("sha256"):
        return False                                   # 사이트가 지문을 알려 주지 않고, 앱이 받은 기록도 없다
    if quick and st.st_size > 512 << 20:
        return None
    sha = file_sha(path, stop, say)
    jput(app, "file_from", key, [st.st_size, int(st.st_mtime), sha, ""])
    return sha == f["sha256"]


def spot(app, folder, f, stop=None, say=None, quick=False) -> tuple:
    """(저장할 이름, 이미 있나). 같은 이름의 다른 파일이 있으면 덮지 않고 다른 이름으로."""
    stem, ext = os.path.splitext(f["name"])
    for name in (f["name"], *(f"{stem}-{(f.get('sha256') or hashlib.sha256(f['url'].encode()).hexdigest())[:8]}{x}{ext}" for x in ("", "-2", "-3", "-4"))):
        p = os.path.join(vdir(app, folder), name)
        s = same_file(app, p, f, stop, say, quick)
        if s or s is None:
            return name, s
        if not os.path.exists(p):
            return name, False
    raise ops.StepFail("같은 이름의 다른 파일이 많아 받지 못했습니다. 폴더를 정리하신 뒤 다시 해 주세요.")


def got_file(app, folder, name, f):
    p = os.path.join(vdir(app, folder), name)
    st = os.stat(p)
    jput(app, "file_from", os.path.abspath(p), [st.st_size, int(st.st_mtime), f.get("sha256") or f["url"], f["url"]])


def need_text(n, seen_same) -> str:
    return ops.mfetch.gb(n) if n else "이미 받아 둠" if seen_same else "같은 이름·크기의 파일이 있음(실행하시면 같은 것인지 확인하고, 다르면 따로 받습니다)"


def disk_red(app, folder, n) -> list:
    """그림 엔진 폴더의 디스크로 셈한 빨간 줄. ✅ 전에 숫자로."""
    short = n + float(app.cfg["tools"].get("disk_margin_gb", 2)) * GB - ops.mfetch.free_bytes(vdir(app, folder))
    return [f"디스크가 {ops.mfetch.gb(short)} 모자라 받기 전에 멈춥니다. 그만큼 비우신 뒤 눌러 주세요"] if n and short > 0 else []


class Memory:
    """영상을 뽑는 동안 그림 엔진이 알려 주는 메모리(/system_stats)를 1초마다 보고 가장 많이 쓴 때를 적는다. 알려 주지 않으면 모름."""

    def __init__(self, app):
        self.url, self.done, self.top, self.n = app.engines.comfy_url() + "/system_stats", threading.Event(), {}, 0
        self.th = threading.Thread(target=self.loop, daemon=True)
        self.th.start()

    def loop(self):
        while True:
            try:
                with urllib.request.urlopen(self.url, timeout=5) as r:      # noqa: S310 (이 PC 의 그림 엔진 하나)
                    o = json.loads(r.read(1 << 20).decode("utf-8"))
                d, s = (o.get("devices") or [{}])[0], o.get("system") or {}
                for k, a, b in (("gpu", d.get("vram_total"), d.get("vram_free")), ("pc", s.get("ram_total"), s.get("ram_free"))):
                    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a > 0:
                        self.top[k] = max(self.top.get(k, 0), int(a - b))
                self.n += 1
            except Exception:  # noqa — 바쁘면 대답이 늦다. 다음 번에
                pass
            if self.done.wait(1.0):
                return

    def close(self) -> dict:
        self.done.set()
        self.th.join(6)
        return self.top


def free_engine(app):
    """앞 모델이 메모리에 남아 있으면 숫자가 섞인다 — 내려 달라고 한다(안 되면 그대로)."""
    try:
        urllib.request.urlopen(urllib.request.Request(app.engines.comfy_url() + "/free", json.dumps({"unload_models": True, "free_memory": True}).encode(), {"Content-Type": "application/json"}), timeout=20).close()      # noqa: S310
        time.sleep(1.0)
    except Exception:  # noqa
        app.log("compare_free", ok=0)


def one_video(app, call, stop, steps, what) -> dict:
    """영상 한 편(video_maker.one 과 같은 길 — 도구 프로세스를 따로 띄운다)."""
    key = "builtin:comfy_video:compare"
    token = object()
    app.video.jobs.add(token)                        # 뽑는 동안 엔진을 껐다 켜지 않게
    try:
        cmd, a = app.hub.builtin_command("comfy_video")
        r = app.hub.client(key, cmd, a).call("comfy_video", call, 7 * 86400.0, stop, progress=lambda p: None if p.get("job") else steps.progress(dict(p, message=what + " · " + str(p.get("message") or ""))), cancel_grace=20)
        sc = r.get("structuredContent") if isinstance(r.get("structuredContent"), dict) else {}
        return {"ok": not r.get("isError"), "sc": sc, "text": "\n".join(str(x.get("text") or "") for x in r.get("content") or [] if isinstance(x, dict))}
    except Exception as e:  # noqa
        return {"ok": False, "sc": {}, "text": "영상 도구가 끝까지 대답하지 않았습니다(" + type(e).__name__ + ")."}
    finally:
        app.video.jobs.discard(token)
        with app.hub.clock:
            c = app.hub.clients.pop(key, None)
        if c:
            c.kill()


def get_file(app, steps, stop, args):
    """받기 한 번(기존 comfy_setup). 끊겨서 멈췄으면 받은 데서 한 번 더 잇는다."""
    for k in range(2):
        r = app.hub.run_hand("comfy_setup", args, stop, steps.progress)
        if stop.is_set() or r["stopped"]:
            raise ops.Stopped()
        if r["ok"]:
            return r
        b = (r.get("sc") or {}).get("block")
        if b or k or "모자" in str(r["text"]) + r["summary"]:
            steps.fail(r["summary"])
            raise ops.StepFail(str(r["text"]).split("\n")[0] + " 영상 모델은 그대로입니다.", {"block": b} if b else {})


def get_video(app, args, stop, steps) -> dict:
    """새 영상 모델 파일(과 지금 모델에 빠진 파일)을 받아 둔다. 이미 있으면 같은 파일인지 본다. 돌려줌: 실제 파일 이름이 적힌 swap."""
    sw = dict(args["swap"], files=[dict(f) for f in args["swap"]["files"]])
    if args.get("lack"):
        steps.start("지금 모델의 나머지 파일 받기")
        r = get_file(app, steps, stop, {"action": "download_video_models", "sets": sw["set"]})
        steps.ok(str((r.get("sc") or {}).get("size_text") or "받음"))
    steps.start("새 모델 받기")
    got = 0
    for f in sw["files"]:
        f["name"], have = spot(app, "diffusion_models", f, stop, steps.say)
        if not have:
            r = get_file(app, steps, stop, {"action": "download_model", "url": f["url"], "kind": "diffusion_models", "filename": f["name"], "_pick": {"sha256": f["sha256"], "size": f["bytes"]}})
            got += int((r.get("sc") or {}).get("bytes") or 0)
            if os.path.getsize(os.path.join(vdir(app, "diffusion_models"), f["name"])) != f["bytes"]:
                steps.fail("크기가 표와 다름")
                raise ops.StepFail("받은 파일의 크기가 표와 달라 쓰지 않았습니다. 영상 모델은 그대로입니다.")
            got_file(app, "diffusion_models", f["name"], f)
    steps.ok(ops.mfetch.gb(got) + " · 크기 맞음" if got else "이미 있음(같은 파일인지 확인함)")
    return sw


def run_video(app, args, stop, steps):
    sw = get_video(app, args, stop, steps)
    steps.start("그림 엔진 켜기")
    e = app.engines.ensure_comfy(on_wait=lambda s: steps.say(app.engines.wait_text(s)) or stop.is_set())
    if stop.is_set():
        raise ops.Stopped()
    if not e["ok"]:
        steps.fail("응답 없음")
        raise ops.StepFail("그림 엔진이 켜지지 않아 뽑아 보지 못했습니다. 영상 모델은 그대로입니다.")
    steps.ok("켜짐" if e["started"] else "이미 켜져 있음")
    call = {"mode": sw["mode"], "ratio": "16:9", "seconds": VSEC, "prompt": SCENE, "seed": VSEED}
    if sw["mode"] != "best":                             # 이 흐름은 첫 그림이 있어야 한다 — 한 장 그려 둘 다 그 그림에서 시작
        steps.start("첫 그림 그리기")
        r = app.hub.run({"row": None, "group": "comfy_image", "mcp_name": "comfy_image", "fn": "comfy_image", "server": "builtin:comfy_image"},
                        {"prompt": SCENE, "subject": "other", "aspect_ratio": "16:9", "count": 1, "_seed": 7}, stop)
        p = next((app.hub.image_path(str(x)) for x in (r.get("sc") or {}).get("images") or []), None)
        if stop.is_set():
            raise ops.Stopped()
        if not p:
            steps.fail("그림이 나오지 않음")
            raise ops.StepFail("첫 그림이 나오지 않아 영상을 비교하지 못했습니다. 영상 모델은 그대로입니다.")
        call["_image"] = str(p)
        steps.ok("1장")
    keys = [m for m in vset(sw["set"]) if m["key"] in {f["key"] for f in sw["files"]}]
    swaps = {"now": {m["key"]: now_video(app, m) for m in keys}, "new": {f["key"]: f["name"] for f in sw["files"]}}
    res, vids = {}, []
    for side, what in (("now", "지금 모델"), ("new", "새 모델")):
        steps.start(what + f"로 {VSEC}초 뽑기")
        free_engine(app)
        mem = Memory(app)
        r = one_video(app, dict(call, _swap=swaps[side]), stop, steps, what)
        top = mem.close()
        if stop.is_set():
            raise ops.Stopped()
        v = next(iter(r["sc"].get("videos") or []), None) if r["ok"] else None
        path = app.video.path(v["name"]) if v else None
        if not path:
            steps.fail(str(r["sc"].get("summary") or r["text"])[:60])
            res[side] = {"why": str(r["text"]).split("\n")[0][:160], "mem": top}
            continue
        used = r["sc"].get("files_used") or {}
        res[side] = {"sec": float(r["sc"]["took"]), "mem": top, "name": v["name"], "bytes": os.path.getsize(path), "w": v["w"], "h": v["h"], "dur": v["dur"], "used": {k: used.get(k) for k in swaps[side]}}
        vids.append({"name": v["name"], "w": v["w"], "h": v["h"], "dur": v["dur"], "size": res[side]["bytes"], "label": what, "took": r["sc"]["took"]})
        steps.ok(took(res[side]["sec"]))
    if not vids:
        raise ops.StepFail("두 모델 모두 영상이 나오지 않았습니다. " + res["now"]["why"] + " 영상 모델은 그대로입니다.")
    a, b = res["now"], res["new"]

    def cell(x, f):
        return f(x) if x.get("name") else "못 뽑음"
    rows = [["걸린 시간", cell(a, lambda x: took(x["sec"])), cell(b, lambda x: took(x["sec"])), "" if not (a.get("sec") and b.get("sec")) or a["sec"] == b["sec"] else "new" if b["sec"] < a["sec"] else "old"]]
    for k, ko in (("gpu", "그래픽 메모리"), ("pc", "PC 메모리")):
        x, y = a["mem"].get(k), b["mem"].get(k)
        rows.append([ko, f"{x / GB:.1f}GB" if x else "모름", f"{y / GB:.1f}GB" if y else "모름", ""])
    rows += [["화면 크기", cell(a, lambda x: f"{x['w']}×{x['h']}"), cell(b, lambda x: f"{x['w']}×{x['h']}"), ""], ["길이", cell(a, lambda x: f"{x['dur']:.0f}초"), cell(b, lambda x: f"{x['dur']:.0f}초"), ""],
             ["파일 크기", cell(a, lambda x: size_ko(x["bytes"])), cell(b, lambda x: size_ko(x["bytes"])), ""]]
    out = {"kind": "video", "at": time.strftime("%Y-%m-%d %H:%M:%S"), "now": " + ".join(swaps["now"].values()), "new": args["model"], "label": sw["label"], "rows": rows, "videos": vids, "both": bool(a.get("name") and b.get("name")),
           "swap": swaps["new"], "seed": VSEED, "scene": SCENE, "detail": res, "say": "같은 장면, 같은 조건으로 한 번씩만 뽑아 본 값입니다. 어느 쪽 그림이 나은지는 보시고 정하시면 됩니다.", "foot": "메모리는 뽑는 동안 가장 많이 쓴 값이고, 그때 컴퓨터에서 돌던 다른 것도 들어 있습니다."}
    if not out["both"]:
        out["say"] = ("지금 모델" if not a.get("name") else "새 모델") + "은 뽑지 못했습니다. " + (a if not a.get("name") else b)["why"]
        out["foot"] = "영상 모델은 그대로입니다. 다음: 「다른 영상 모델 찾아 줘」 라고 말씀해 주세요."
    save(app, out)
    if out["both"]:
        jput(app, "video_measured", args["model"].lower(), {"swap": swaps["new"], "label": sw["label"], "name": args["model"]})
        jput(app, "compare_took", "video", round(a["sec"] + b["sec"], 1))
    return ("두 영상 모델로 같은 장면을 하나씩 뽑았습니다." if out["both"] else "한쪽만 나왔습니다. " + out["say"]) + " 영상 모델은 바꾸지 않았습니다.\n" + "\n".join(f"{x}: 지금 {y} → 새 {z}" for x, y, z, _w in rows), {"grow": out}


def took(sec) -> str:
    return f"{int(sec) // 60}분 {int(sec) % 60}초" if sec >= 60 else f"{sec:.1f}초"


def size_ko(n) -> str:
    return f"{n / 1048576:.1f}MB" if n >= 1048576 / 10 else f"{max(1, round(n / 1024))}KB"


def video_card(app, act, name, swap, now, label="") -> dict:
    back = act == "switch_back"
    title = "영상 모델 되돌리기" if back else "영상 모델 바꾸기"
    return {"fn": "brain_model", "args": {"action": act, "kind": "video", "model": name, "swap": swap, "from": app.cfg["tools"].get("video_swap") or {}}, "danger": 0, "summary": title,
            "plan": {"short_summary": title, "label": "영상 모델", "size_rows": [["지금 모델", now], ["되돌릴 모델" if back else "새 모델", name]] + ([] if back else lic_line(known_lic(app, name))),
                     "text_line": "바로 전에 쓰시던 영상 모델로 돌립니다. 파일은 지우지 않습니다" if back else f"앞으로 {label} 영상은 새 모델로 뽑습니다. 지금 모델 파일은 그대로 둡니다. 되돌리시려면 「영상 모델 되돌려 줘」 라고 말씀해 주세요",
                     "rows": [["파일", v or "처음 모델"] for v in swap.values()] or [["파일", "처음 모델"]]}}


def prepare_video_switch(app, act, name):
    """brain_model(kind=video): 말씀하신 모델로 바꾼다(비교해 보지 않은 것이면 받아서 바로 — 결정 40 E19) · switch_back 은 바로 전으로."""
    now = " + ".join((app.cfg["tools"].get("video_swap") or {}).values()) or "처음 모델"
    if act == "switch_back":
        s = stack(app, "video_stack") or []
        if not s:
            return Say("되돌릴 영상 모델이 없습니다. 지금 모델이 처음 쓰시던 모델입니다. 그대로 쓰시면 됩니다.", label="영상 모델"), "no_prev", None
        prev = s[-1]
        return None, None, video_card(app, act, " + ".join(v for v in prev.values() if v) or "처음 모델", prev, now)
    if act != "pull_and_switch":
        return Say("무엇을 하실지 알아듣지 못했습니다. 「요즘 좋은 영상 모델 찾아 줘」 또는 「영상 모델 되돌려 줘」 라고 말씀해 주세요.", "영상 모델은 pull_and_switch · switch_back 만 됩니다.", "영상 모델"), "bad_args", None
    m = jdb(app, "video_measured").get(re.sub(r"(?i)^(https?://)?(hf\.co|huggingface\.co)/", "", name).lower())
    if not m:
        bad, why, info = prepare_video(app, name, None)      # 이 앱에서 돌릴 흐름이 있는지·받을 크기·허가는 비교 때와 같은 눈으로 본다
        if bad:
            return bad, why, None
        a, p = info["args"], info["plan"]
        card = video_card(app, act, a["model"], {f["key"]: f["name"] for f in a["swap"]["files"]}, now, a["swap"]["label"])
        card["args"].update(files=a["swap"], lack=a["lack"])
        card["plan"]["size_rows"] = [[k, v.replace("비교할 지금 모델의 나머지 파일", "같이 쓰는 나머지 파일")] for k, v in p["size_rows"]]
        card["plan"]["red_lines"] = p["red_lines"]
        card["plan"]["text_line"] = "아직 시험해 보지 않은 모델입니다. 받은 뒤 바로 바꿉니다. " + card["plan"]["text_line"]
        return None, None, card
    return None, None, video_card(app, act, m["name"], m["swap"], now, m["label"])


def switch_video(app, args, stop, steps):
    """설정 tools.video_swap 한 칸만 바꾼다. 다음 영상부터 그 파일로. 비교해 보지 않은 모델이면 먼저 받는다."""
    t, swap = app.cfg["tools"], {str(k): str(v) for k, v in (args.get("swap") or {}).items()}
    if "from" in args and dict(args["from"] or {}) != dict(t.get("video_swap") or {}):
        raise ops.StepFail("카드를 띄운 뒤에 영상 모델이 바뀌어 이 카드로는 바꾸지 않았습니다. 영상 모델은 그대로입니다.", {"fresh": 1, "next": "다음: 지금 모델이 어떤지 바로 아래에 이어서 적어 드립니다."})
    if args.get("files"):
        got = get_video(app, {"swap": args["files"], "lack": args.get("lack")}, stop, steps)
        swap = {f["key"]: f["name"] for f in got["files"]}
    steps.start("파일 확인")
    gone = [v for v in swap.values() if v and not os.path.isfile(os.path.join(vdir(app, "diffusion_models"), v))]
    if gone:
        steps.fail("없음")
        raise ops.StepFail("그 모델 파일이 폴더에 없어 바꾸지 않았습니다: " + ", ".join(gone))
    steps.ok("있음")
    steps.start("바꾸기")
    old = dict(t.get("video_swap") or {})
    new = {k: v for k, v in dict({} if args.get("action") == "switch_back" else old, **swap).items() if v}
    t["video_swap"] = new
    s = stack(app, "video_stack") or []
    s = s[:-1] if args.get("action") == "switch_back" else s + [old]
    app.db.set("video_stack", json.dumps(s if len(s) <= 20 else s[:1] + s[-19:], ensure_ascii=False))
    saved = save_swap(app, new)
    steps.ok("바로 적용함" + (" · 설정 저장함" if saved else " · 설정 파일에는 저장하지 못함(앱을 다시 켜면 전 모델)"))
    return ("영상 모델을 되돌렸습니다." if args.get("action") == "switch_back" else "영상 모델을 바꿨습니다.") + " 다음 영상부터 그 모델로 뽑습니다.", {}


def save_swap(app, new) -> bool:
    return ops.save_config(app, {"tools": {"video_swap": new}})
