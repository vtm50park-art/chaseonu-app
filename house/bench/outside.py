# -*- coding: utf-8 -*-
"""바깥 도구에 맞춰 적기: 컷 하나 → 그 서비스가 받는 꼴의 부르기, 참고 그림 올리기, 다 됐는지 묻기.

모델 이름과 값은 여기 적어 두지 않는다. 서비스가 그때그때 주는 차림표(크레딧이 들지 않는 조회)를 읽어 맞춘다:
클링 who_am_i · 드롭샷 list_models · 탑뷰 topview_get_generation_config. 칸 이름이 바뀌어도 되도록 비슷한 이름을 함께 본다.
"""
from __future__ import annotations

import http.client
import json
import mimetypes
import os
import re
import secrets
import time
import urllib.parse

from sites import Say

NAME = {"local": "이 PC", "kling": "클링", "dropshot": "드롭샷", "topview": "탑뷰", "elevenlabs": "일레븐랩스"}
LIGHT = re.compile(r"(?i)(?<![a-z])(flash|mini|lite|fast|turbo)(?![a-z])")
POLL = {"kling": ("query_tasks",), "dropshot": ("get_generation", "wait_generations"), "topview": ("topview_query_task", "topview_show_creation"), "elevenlabs": ("creative_get_flow_run_status",)}
FAIL = re.compile(r"(?i)\"?(?:status|state|task_?status)\"?\s*[:=]\s*\"?(fail\w*|error|rejected|cancel\w*|expired)")
WAIT = re.compile(r"(?i)\"?(?:status|state|task_?status)\"?\s*[:=]\s*\"?(submitted|pending|queue\w*|process\w*|running|in_progress|generating|created|waiting|init\w*)")
ID = re.compile(r"(?i)\"?(generation_?id|job_?id|task_?id|creation_?id|flow_?id)\"?\s*[:=]\s*\"?([\w\-:.]{4,128})")


def norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def data(res) -> dict:
    """도구 답에서 JSON 을."""
    sc = res.get("structuredContent")
    if isinstance(sc, dict) and len(sc) > 1:
        return sc
    for c in res.get("content") or []:
        try:
            o = json.loads(c.get("text") or "")
            if isinstance(o, dict):
                return o
        except ValueError:
            m = re.search(r"\{.*\}", c.get("text") or "", re.S)
            if m:
                try:
                    return json.loads(m.group(0))
                except ValueError:
                    pass
    return sc if isinstance(sc, dict) else {}


def near(want, options):
    """차림표에 있는 값 가운데 가장 가까운 것. 숫자는 모자라지 않게 위로."""
    if not options:
        return want
    if want in options or str(want) in map(str, options):
        return next(o for o in options if str(o) == str(want))
    n = lambda v: float(m.group(0)) if (m := re.search(r"\d+(\.\d+)?", str(v))) else None      # noqa: E731
    w = n(want)
    have = [(n(o), o) for o in options if n(o) is not None]
    if w is None or not have or ":" in str(want):
        return None
    up = [x for x in have if x[0] >= w]
    return min(up)[1] if up else max(have)[1]


def choose(models, want, likes, first="") -> dict:
    """models: [{id, names:[…], …}]. 부르신 이름 → 만드는 법이 권한 이름 → 서비스가 권한 것 → 맨 앞(가벼운 판은 뒤로)."""
    for w in [want, *likes]:
        k = norm(w)
        if not k:
            continue
        hit = [m for m in models if k in map(norm, m["names"])] or [m for m in models if any(k in norm(x) for x in m["names"])]
        hit = [m for m in hit if not LIGHT.search(m["id"])] or (hit if LIGHT.search(str(w)) else [])
        if hit:
            return hit[0]
        if w == want and want:
            raise Say(f"「{want}」 은 지금 그 서비스의 차림표에 없습니다. 있는 것: " + " · ".join(m["names"][0] for m in models[:12]))
    return next((m for m in models if m["id"] == first and not LIGHT.search(m["id"])), None) or next((m for m in models if not LIGHT.search(m["id"])), models[0])


class Outside:
    """ask(서비스, 도구, 인자) → 도구 답(크레딧이 들지 않는 조회만). 만들기는 여기서 부르지 않고 {tool, args} 로 돌려준다."""

    def __init__(self, ask):
        self.ask, self.memo, self.sent = ask, {}, {}

    def menu(self, g, tool, args) -> dict:
        key = json.dumps([g, tool, args], sort_keys=True)
        at, got = self.memo.get(key, (0, None))
        if got is None or time.time() - at > 1800:
            r = self.ask(g, tool, args)
            got = data(r)
            if r.get("isError") or not got:
                raise Say(f"{NAME[g]} 의 차림표를 읽지 못했습니다. 연결을 한 번 확인하면 됩니다")
            self.memo[key] = (time.time(), got)
        return got

    # ---------------------------------------------------------------- 컷 → 부르기
    def plan(self, s) -> dict:
        """{service, tool, args, model, note}. s: {tool, kind, prompt, sec, ratio, res, sound, model, likes, refs:[자리], args}"""
        g = s["tool"]
        if isinstance(s.get("args"), dict) and s["args"].get("tool"):      # 두뇌가 쓰는 법을 읽고 통째로 적어 준 것
            return {"service": g, "tool": s["args"]["tool"], "args": s["args"].get("args") or {}, "model": s.get("model") or ""}
        return getattr(self, "_" + g)(s)

    def _kling(self, s) -> dict:
        img, refs = s["kind"] == "image", s.get("refs") or []
        tool = ("image_to_image" if refs else "text_to_image") if img else "image_to_video" if refs else "text_to_video"
        t = (self.menu("kling", "who_am_i", {"tools": [tool]}).get("availableModels") or {}).get(tool) or {}
        ms = [{"id": m["model"], "names": [m["model"], *re.split(r"\s*,\s*", m.get("alias") or "")], "raw": m} for m in t.get("models") or [] if m.get("model")]
        if not ms:
            raise Say("클링의 차림표를 읽지 못했습니다. 연결을 한 번 확인하면 됩니다")
        fit = [m for m in ms if len(refs) <= len(m["raw"].get("inputs") or [])] or ms
        m = choose(fit, s.get("model"), s.get("likes") or [], t.get("defaultModel") or "")
        given = {"prompt": s["prompt"], "duration": s["sec"], "resolution": s.get("res"), "aspect_ratio": s.get("ratio"), "negative_prompt": s.get("negative"), "enable_audio": "true" if s.get("sound") else "false"}
        args = []
        for a in m["raw"].get("arguments") or []:
            v = given.get(a["name"])
            v = near(v, a.get("allowedValues")) if v is not None else None
            if v is not None and not (a["name"] == "aspect_ratio" and any(i["name"] == "first_image" for i in m["raw"].get("inputs") or [])):
                args.append({"name": a["name"], "value": str(int(v) if isinstance(v, float) and v.is_integer() else v)})
        ins = [{"name": i["name"], "inputType": "URL", "url": self.send("kling", p)} for i, p in zip(m["raw"].get("inputs") or [], refs)]
        return {"service": "kling", "tool": tool, "model": m["id"], "args": {"model": m["id"], "arguments": args, **({"inputs": ins} if ins else {})}}

    def _dropshot(self, s) -> dict:
        kind = "image" if s["kind"] == "image" else "video"
        ms = [{"id": m["name"], "names": [m.get("displayName") or m["name"], m["name"]], "raw": m} for m in self.menu("dropshot", "list_models", {"type": kind + "-generation"}).get("modelList") or []]
        if not ms:
            raise Say("드롭샷의 차림표를 읽지 못했습니다. 연결을 한 번 확인하면 됩니다")
        refs, room = s.get("refs") or [], lambda m: [o for o in m["raw"].get("optionList") or [] if o.get("mediaType") == "image"]
        m = choose([m for m in ms if not refs or room(m)] or ms, s.get("model"), s.get("likes") or [])
        o, given = {}, {"prompt": s["prompt"], "duration": s["sec"], "aspect_ratio": s.get("ratio"), "resolution": s.get("res"), "negative_prompt": s.get("negative"), "generate_audio": bool(s.get("sound"))}
        for x in m["raw"].get("optionList") or []:
            v = given.get(x["name"])
            if v is None:
                continue
            v = near(v, x.get("allowedValueList"))
            if x["name"] == "duration" and v is not None:
                v = max(float(x.get("min") or 0), min(float(x.get("max") or 1e9), float(v)))
                v = int(v) if v == int(v) else v
                v = str(v) if x.get("type") == "string" else v
            if v is not None:
                o[x["name"]] = v
        if refs:
            slot = sorted(room(m), key=lambda x: ("reference" not in x["name"] and "input" not in x["name"] if len(refs) > 1 else "start" not in x["name"] and "input" not in x["name"]))
            if slot:
                urls = [self.send("dropshot", p) for p in refs[:int(slot[0].get("maxItems") or (8 if slot[0].get("isArray") else 1))]]
                o[slot[0]["name"]] = urls if slot[0].get("isArray") else urls[0]
        return {"service": "dropshot", "tool": f"generate_{kind}", "model": m["id"], "args": {"model": m["id"], "options": o, "client_token": secrets.token_hex(16)}}

    def _topview(self, s) -> dict:
        refs, img = s.get("refs") or [], s["kind"] == "image"
        task = ("image_edit" if refs else "text_to_image") if img else "text_to_video" if not refs else "image_to_video" if len(refs) == 1 else "omni_reference"
        c = self.menu("topview", "topview_get_generation_config", {"req": {"type": "image" if img else "video", "taskType": task}})
        c = c.get("result") if isinstance(c.get("result"), dict) else c
        ms = [{"id": m["submitModel"], "names": [m.get("displayName") or m["submitModel"], m["submitModel"]], "raw": m} for m in c.get("models") or [] if m.get("submitModel")]
        if not ms:
            raise Say("탑뷰의 차림표를 읽지 못했습니다. 연결을 한 번 확인하면 됩니다")
        m = choose(ms, s.get("model"), s.get("likes") or [], (c.get("modelSelectionPolicy") or {}).get("preferredSubmitModel") or "")
        q, opts = dict(m["raw"].get("defaultSubmitParameters") or {}), m["raw"].get("submitParameterOptions") or {}
        for k, v in (("duration", s["sec"]), ("aspectRatio", s.get("ratio")), ("resolution", s.get("res"))):
            if k in q or k in opts:
                w = near(v, opts.get(k)) if v is not None else None
                if w is not None:
                    q[k] = int(w) if isinstance(w, float) else w
        q.update(taskType=task, model=m["id"], prompt=s["prompt"])
        if refs and task == "image_to_video":
            q["firstFrameFileId"] = self.send("topview", refs[0])
        elif refs:
            q["inputImages"] = [{"fileId": self.send("topview", p), "name": f"Image{i}"} for i, p in enumerate(refs[:8], 1)]
            miss = [f"<<<Image{i}>>>" for i in range(1, len(q["inputImages"]) + 1) if f"<<<Image{i}>>>" not in q["prompt"]]
            q["prompt"] = (" ".join(miss) + " " if miss else "") + q["prompt"]
        return {"service": "topview", "tool": "topview_generate_image" if img else "topview_generate_video", "model": m["id"], "args": {"req": q}, "poll": {"taskType": task}}

    def _elevenlabs(self, s) -> dict:
        if s["kind"] == "sfx":
            return {"service": "elevenlabs", "tool": "eleven_sound_effect", "model": "", "args": {"text": s["prompt"], "duration_seconds": s["sec"]}}
        if s["kind"] == "music":
            return {"service": "elevenlabs", "tool": "eleven_music", "model": "", "args": {"prompt": s["prompt"], "music_length_ms": int(max(10, s["sec"]) * 1000)}}
        return {"service": "elevenlabs", "tool": "eleven_tts", "model": s.get("model") or "", "args": {"text": s.get("line") or s["prompt"], **({"voice_id": s["voice"]} if s.get("voice") else {})}}

    # ---------------------------------------------------------------- 참고 그림 올리기(크레딧 0)
    def send(self, g, path) -> str:
        """이 PC 의 파일 → 그 서비스가 읽을 주소나 번호. 같은 파일은 한 번만(하루)."""
        if re.match(r"https://", str(path)):
            return path
        st = os.stat(path)
        key, kind, name = (g, path, st.st_mtime_ns), mimetypes.guess_type(path)[0] or "image/png", "ref_" + secrets.token_hex(4) + os.path.splitext(path)[1].lower()
        if key in self.sent and time.time() - self.sent[key][0] < 72000:
            return self.sent[key][1]
        with open(path, "rb") as f:
            b = f.read()
        if g == "kling":
            o = data(self.ask(g, "file_upload", {"filename": name, "contentType": kind, "size": len(b)}))
            url, ticket = _dig(o, "upload_url", "uploadUrl"), _dig(o, "ticket")
            bd = secrets.token_hex(12)
            body = (f'--{bd}\r\nContent-Disposition: form-data; name="ticket"\r\n\r\n{ticket}\r\n--{bd}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: {kind}\r\n\r\n').encode() + b + f"\r\n--{bd}--\r\n".encode()
            got = _put(url, body, f"multipart/form-data; boundary={bd}", "POST")
            m = re.search(rb'https?://[^"\\\s]+', got)
            out = m.group(0).decode() if m else ""
        elif g == "dropshot":
            o = data(self.ask(g, "create_upload_url", {"filename": name, "content_type": kind, "size_bytes": len(b)}))
            _put(_dig(o, "uploadUrl", "upload_url"), b, kind)
            out = _dig(o, "cdnUrl", "cdn_url")
        else:
            o = data(self.ask(g, "ta_upload_credential", {"format": os.path.splitext(name)[1][1:]}))
            _put(_dig(o, "uploadUrl", "upload_url"), b, kind)
            out = _dig(o, "fileId", "file_id")
            self.ask(g, "ta_upload_check_file", {"fileId": out})
        if not out:
            raise Say(f"참고 그림을 {NAME[g]} 에 올리다가 멈췄습니다. 다시 누르면 됩니다")
        self.sent[key] = (time.time(), out)
        return out

    # ---------------------------------------------------------------- 다 됐나
    @staticmethod
    def ticket(text) -> str:
        """만들기 답에서 기다릴 번호."""
        m = ID.search(str(text).replace("\\\"", "\""))
        return m.group(2) if m else ""

    def poll_args(self, spec, ticket, more) -> dict:
        """묻는 도구의 칸 이름에 맞춰 번호를 넣는다(한 겹 안에 있어도)."""
        sc = (spec.get("raw") or {}).get("inputSchema") or {}

        def fill(p):
            out = {}
            for k, v in (p or {}).items():
                if k == "req" and isinstance(v, dict):
                    out[k] = fill(v.get("properties"))
                elif re.search(r"(?i)(generation|job|task|creation|flow)_?ids?$", k) and not re.search(r"(?i)trace", k):
                    out[k] = [ticket] if (v or {}).get("type") == "array" else ticket
                elif k in more:
                    out[k] = more[k]
            return out
        return fill(sc.get("properties")) or {"task_id": ticket, **more}


def _dig(o, *keys):
    if isinstance(o, dict):
        for k in keys:
            if isinstance(o.get(k), str) and o[k]:
                return o[k]
        o = list(o.values())
    for v in o if isinstance(o, list) else []:
        got = _dig(v, *keys)
        if got:
            return got
    return ""


def _put(url, body, kind, how="PUT") -> bytes:
    u = urllib.parse.urlsplit(url or "")
    if u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"):
        raise Say("올릴 자리를 받지 못했습니다. 다시 누르면 됩니다")
    c = (http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection)(u.hostname, u.port, timeout=300)
    try:
        c.request(how, u.path + ("?" + u.query if u.query else ""), body, {"Content-Type": kind, "Content-Length": str(len(body))})
        r = c.getresponse()
        got = r.read(1 << 20)
        if r.status >= 300:
            raise Say(f"참고 그림을 올리다가 멈췄습니다({r.status}). 다시 누르면 됩니다")
        return got
    finally:
        c.close()
