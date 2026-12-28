# -*- coding: utf-8 -*-
"""56판 — 구도 말씀을 그리는 길마다 넘기고, 나온 그림이 정말 전신인지 재 본다.

- 이어 가기: 한번 「전신」 이라고 하시면 다른 구도를 말씀하실 때까지. 따로 적어 두지 않고 이미 있는 이 대화의 말씀에서 그때그때 셈한다(껐다 켜도, 대화가 길어 두뇌에게 가는 앞말이 줄어도 같다). 새 대화는 잇지 않는다.
- 재기: ① 그림 엔진에 이미 있는 찾기 부품(사람 상자 · 얼굴 크기) ② 그래도 모르면 지금 두뇌가 그림을 볼 수 있을 때 두뇌에게 머리와 발이 보이는지. 둘 다 없으면 재지 못했다고 남긴다. 새로 받지 않고 막지도 않는다.
- 말씀 글도 그림 내용도 기록에 남기지 않는다(됨 · 안 됨 숫자만).
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp"))
import comfy_image as ci  # noqa: E402
import image_flow  # noqa: E402
import shot  # noqa: E402

TWICE = "두 번 그렸는데 전신이 다 들어오지 않았습니다. 그림은 둘 다 남겨 두었습니다."
ONCE = "그림을 재 보니 전신이 다 들어오지 않았습니다."
SECOND = "첫 그림은 전신이 다 들어오지 않아 한 번 더 그렸습니다. 새 그림에는 머리부터 발끝까지 들어왔습니다."
UNSURE = "첫 그림은 전신이 다 들어오지 않아 한 번 더 그렸습니다. 새 그림이 전신인지는 재지 못했습니다."
BLIND = "전신이 다 들어왔는지는 앱이 재지 못했습니다. 그림은 그대로 드립니다."
ASK = "그림에서 가장 크게 보이는 사람을 보라. 머리 꼭대기가 그림 안에 보이는지, 두 발이 발끝까지 그림 안에 보이는지 {\"head\": true 또는 false, \"feet\": true 또는 false} 꼴로만 답하라. 옷에 가려도 바닥에 닿은 신발이 보이면 true 다. 그림이 안 보이면 {}"
# 그림을 새로 만드는 연결 도구. 영상 · 견적 · 조회 · 크게 하기는 아니다
_MAKER = re.compile(r"(?i)(?:text|image|photo|img)_?to_?image|(?:generate|create|make|draw|render|submit)\w*(?:image|photo|picture)|(?:image|photo|picture)_?(?:generat\w*|creat\w*)")
_NOT_MAKER = re.compile(r"(?i)video|estimate|quote|query|list|upscale|enhance|background|remove|upload|config|crop|look|show|status|capabilit")
_RATIO_KEY = re.compile(r"(?i)^(?:image_?)?(?:aspect_?ratio|ratio)$")


def _slots(args, rx) -> list:
    """인자 속에서 그 이름의 칸 [(담은 것, 열쇠)] — 바로 아래, 한 겹 안, [{name, value}] 목록까지."""
    out = []
    for box in [args] + [v for v in args.values() if isinstance(v, dict)]:
        out += [(box, k) for k in box if isinstance(k, str) and rx.search(k)]
    for v in args.values():
        for it in v if isinstance(v, list) else ():
            if isinstance(it, dict) and "value" in it and rx.search(str(it.get("name") or "")):
                out.append((it, "value"))
    return out


class FullLook:
    def __init__(self, app):
        self.app = app

    # ---------------- 이어 가기 ----------------
    def kept(self, cid) -> tuple:
        """이번 말씀 앞까지에서 이어 갈 (구도 이름, 말씀하신 비율)."""
        app, now = self.app, getattr(self.app.saying, "now", None)
        try:
            top = now[1] if now and now[0] == int(cid) and now[1] else (app.db.one("SELECT MAX(id) i FROM messages WHERE conv_id=? AND role='user'", (int(cid),)) or {"i": 0})["i"]
            ids = app.rooms.chain(cid)      # 길어져 새 방으로 옮긴 같은 대화까지. 새로 여신 대화는 들지 않는다
            rows = app.db.q(f"SELECT content FROM messages WHERE role='user' AND content<>'' AND conv_id IN ({','.join('?' * len(ids))}) AND id<? ORDER BY id DESC LIMIT 1500", (*ids, int(top or 0)))
        except Exception as e:  # noqa
            app.log("shot_keep_error", err=type(e).__name__)
            return "", ""
        return shot.carry([r["content"] for r in reversed(rows)], image_flow.told)

    def args(self, cid, text, extra, opts) -> dict:
        """그림 도구에 더 넣을 칸: 이어 갈 구도(_keep)와 사용자이 말씀하신(또는 여러 컷 카드에 적힌) 비율(_ratio)."""
        long_ = {"_say": str(text)[:4000]} if len(str(text or "")) > 600 else {}      # 긴 말씀의 끝에 하신 구도도 읽게
        if self.app.cuts.here(cid):      # 여러 컷 일은 카드에 적힌 모양 · 그 일의 말씀대로
            return dict(long_, **({"_ratio": opts["aspect_ratio"]} if opts.get("aspect_ratio") else {}))
        keep, shape = self.kept(cid)
        on = shot.kept(text, keep)
        if not on:
            return long_
        out = dict(long_, _keep=keep)
        if shape and on[0][0] == keep:      # 「더 가까이」 로 크기가 바뀌면 앞 비율은 잇지 않는다
            out["_ratio"] = shape
            if not image_flow.told(text):
                out["aspect_ratio"] = shape
        return out

    # ---------------- 연결 도구 ----------------
    def tool(self, cid, text, spec, args):
        """연결한 그림 도구에 넣을 글과 비율에도 말씀하신 구도를. 그림 도구가 아니거나 구도 말씀이 없으면 그대로."""
        if spec is None or not isinstance(args, dict) or spec["row"] is None and spec["group"] not in ("kling", "topview", "elevenlabs"):
            return args
        name = str(spec.get("mcp_name") or spec["fn"])
        flat = json.dumps([v for k, v in args.items() if re.search(r"(?i)type|mode|kind|tool", k)], ensure_ascii=False)
        if _NOT_MAKER.search(name) or not (_MAKER.search(name) or re.search(r"(?i)submit|generate|create", name) and re.search(r"(?i)image|photo", flat) and not re.search(r"(?i)video", flat)):
            return args
        args = json.loads(json.dumps(args, ensure_ascii=False))
        found = [(b, k) for b, k in _slots(args, re.compile(r"(?i)^(?:prompt|image_?prompt|description)$")) if isinstance(b[k], str) and b[k].strip()]
        if not found:
            return args
        box, key = found[0]
        prompt = box[key]
        person = not ci.NOT_BODY.search(text + " " + prompt) and (ci.is_person(prompt) or ci.is_person(text))
        keep = "" if re.search(r"(?i)(?:image|photo|img)_?to_?image|edit", name) else self.kept(cid)[0]      # 넣으신 그림을 고치는 도구에는 이번 말씀만
        new = shot.for_video(prompt, text, person, keep)
        if shot.frame_in(text) == "full" or person and [k for k, _x in shot.kept(text, keep)] == ["full"]:
            if not image_flow.told(text):
                want, props = "9:16", ((spec.get("schema") or {}).get("properties") or {})
                at = [(b, k) for b, k in _slots(args, _RATIO_KEY)] or [(args, k) for k in props if _RATIO_KEY.search(k)][:1]
                can = [(b, k) for b, k in at if want in ((props.get(k) or {}).get("enum") or [want])]
                for b, k in can:
                    b[k] = want
                if not can and "9:16" not in new:      # 비율 칸이 없는 도구 — 글로 적는다
                    new += ("" if new.endswith(".") else ".") + " Vertical 9:16 frame."
        box[key] = new
        return args

    # ---------------- 재기 ----------------
    def look(self, name, adult=True) -> tuple:
        """그림 이름 하나 → (전신이 다 들어왔나 True · False · None, 무엇으로)."""
        app, ok, how = self.app, None, ""
        if not app.video.running():      # 영상이 도는 동안 엔진에 줄을 세우지 않는다
            try:
                sc = app.hub.builtin_client("comfy_image").call("comfy_image", {"_look": name, "_adult": bool(adult)}, 60.0).get("structuredContent") or {}
                ok, how = sc.get("whole") if sc.get("whole") in (True, False) else None, str(sc.get("how") or "")
            except Exception as e:  # noqa
                app.log("whole_look_error", err=type(e).__name__)
        if ok is None:
            ok, how = self.eye(name), "brain"
        app.log("whole_look", ok={True: 1, False: 0}.get(ok, -1), how=how if ok is not None else "-")
        return ok, how if ok is not None else ""

    def eye(self, name):
        """지금 두뇌가 그림을 보면(이 PC · 집 안에서만) 머리와 발이 보이는지 묻는다. 못 보면 None."""
        app, p = self.app, self.app.hub.image_path(name)
        try:
            if not p or not app.eye.state()["see"]:
                return None
            with open(p, "rb") as f:
                b = base64.b64encode(f.read()).decode("ascii")
            r = app.eye._post("/api/chat", {"model": str(app.cfg["model"]), "messages": [{"role": "user", "content": ASK, "images": [b]}], "stream": False, "think": False,
                                            "options": dict(app.gen_options(False), temperature=0, num_predict=200)}, 60)
            t = re.sub(r"<think>.*?</think>", "", str(((r or {}).get("message") or {}).get("content") or ""), flags=re.S)
            head, feet = (re.search(rf"[\"']?{k}[\"']?\s*[:=]\s*(true|false)", t, re.I) for k in ("head", "feet"))
            return None if not feet or not head else head.group(1).lower() == feet.group(1).lower() == "true"
        except Exception as e:  # noqa
            app.log("whole_eye_error", err=type(e).__name__)
            return None

    def blind_said(self, cid) -> bool:
        """재지 못했다는 줄을 이 대화에서 이미 보여 드렸나."""
        return bool(self.app.db.one("SELECT 1 FROM messages WHERE conv_id=? AND role='assistant' AND tools LIKE ? LIMIT 1", (int(cid), "%" + BLIND[:20] + "%")))
