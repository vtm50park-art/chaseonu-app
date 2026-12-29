# -*- coding: utf-8 -*-
"""그리기 — 엔진용 작업 틀 하나를 ComfyUI 에 넣고, 나온 그림·영상을 폴더에 담는다. 멈추면 어디서 왜 멈췄는지 쉬운 말로."""
from __future__ import annotations

import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

import eyes
import flows
import kids
from engine import ask

PIC, MOV = (".png", ".jpg", ".jpeg", ".webp"), (".mp4", ".webm", ".mov", ".mkv", ".gif")
FILE_IN = re.compile(r"(?i)\.(safetensors|gguf|sft|ckpt|pth?)$")


class Halt(Exception):
    """틀이 돌다 멈춤. code: node(부품 없음) · file(파일 없음) · memory · shape(모델과 틀이 안 맞음) · off · stop · etc."""

    def __init__(self, code, say, what=()):
        super().__init__(say)
        self.code, self.say, self.what = code, say, list(what)


def _why(text, node="") -> Halt:
    low = str(text).lower()
    at = f"「{node}」 단계에서 " if node else ""
    if re.search(r"out of memory|outofmemory|allocat|not enough memory", low):
        return Halt("memory", at + "메모리가 모자라 멈췄습니다. 더 작은 판(fp8 · Q8 · Q6)을 고르거나 다른 두뇌를 내리면 됩니다")
    if re.search(r"size mismatch|shape|could not detect model type|unexpected|missing key|invalid tokenizer|not a valid|mat1 and mat2", low):
        return Halt("shape", at + "모델과 작업 틀이 서로 맞지 않아 멈췄습니다. 종류를 직접 골라 끼우면 됩니다")
    if re.search(r"no such file|not found|filenotfound", low):
        return Halt("file", at + "파일을 찾다가 멈췄습니다. 창고에서 다시 받으면 됩니다")
    return Halt("etc", at + "멈췄습니다: " + re.sub(r"\s+", " ", str(text))[:160])


class Runner:
    def __init__(self, cfg, log):
        self.cfg, self.log = cfg, log

    @property
    def url(self):
        return str(self.cfg["tools"]["comfy_url"]).rstrip("/")

    def info(self) -> dict:
        try:
            return ask(self.url + "/object_info", timeout=60)
        except Exception:  # noqa
            return {}

    def upload(self, path) -> str:
        """첫 그림을 엔진의 입력 폴더로."""
        b = "house" + secrets.token_hex(8)
        with open(path, "rb") as f:
            raw = f.read()
        n = "house_" + secrets.token_hex(6) + os.path.splitext(path)[1].lower()
        body = (f'--{b}\r\nContent-Disposition: form-data; name="image"; filename="{n}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode() + raw + f"\r\n--{b}--\r\n".encode()
        req = urllib.request.Request(self.url + "/upload/image", body, {"Content-Type": "multipart/form-data; boundary=" + b})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60) as r:
            o = json.loads(r.read())
        return (o["subfolder"] + "/" if o.get("subfolder") else "") + o["name"]

    def run(self, wf, stop, say=lambda t: None, limit=0.0) -> list:
        """돌려줌: 담은 파일 경로들. 안 되면 Halt."""
        words = "\n".join(v for n in wf.values() if n["class_type"].startswith("CLIPTextEncode") for v in n["inputs"].values() if isinstance(v, str) and v != flows.ms.NEG)
        if kids.sexual_minor(words):
            raise Halt("no", kids.SAY)
        try:
            o = ask(self.url + "/prompt", "POST", {"prompt": wf, "client_id": secrets.token_hex(16)}, 60)
        except urllib.error.HTTPError as e:
            raise self._refused(e, wf) from None
        except OSError:
            raise Halt("off", "그림 엔진이 꺼져 있어 멈췄습니다. 다시 누르면 엔진부터 켭니다") from None
        pid, t0, seen = str(o.get("prompt_id") or ""), time.time(), 0
        while True:
            if stop.is_set() or limit and time.time() - t0 > limit:
                for path, body in (("/queue", {"delete": [pid]}), ("/interrupt", {"prompt_id": pid})):
                    try:
                        ask(self.url + path, "POST", body, 10)
                    except Exception:  # noqa
                        pass
                raise Halt("stop", "멈췄습니다" if stop.is_set() else "오래 걸려 여기서 멈췄습니다. 더 작은 판을 고르면 됩니다")
            try:
                h = (ask(self.url + "/history/" + pid, timeout=30) or {}).get(pid)
                seen = 0
            except Exception:  # noqa
                h, seen = None, seen + 1
                if seen > 20:
                    raise Halt("off", "그림 엔진이 도는 중에 꺼졌습니다. 대개 메모리가 모자랄 때입니다. 더 작은 판을 고르면 됩니다") from None
            if h:
                st = h.get("status") or {}
                bad = next((m[1] for m in st.get("messages") or [] if isinstance(m, list) and m and m[0] == "execution_error"), None)
                if bad or st.get("status_str") == "error":
                    raise _why((bad or {}).get("exception_message") or "", (bad or {}).get("node_type") or "")
                files = [x for n in (h.get("outputs") or {}).values() for v in n.values() if isinstance(v, list) for x in v if isinstance(x, dict) and x.get("filename")]
                if files or st.get("completed"):
                    out = [p for p in map(self._save, [x for x in files if x.get("type") != "temp"] or files) if p]
                    if not out:
                        raise Halt("etc", "돌기는 했는데 나온 파일이 없습니다. 작업 틀의 저장 단계를 보면 됩니다")
                    no = next((x for x in (eyes.output(p, words) for p in out) if x), "")
                    if no:
                        for p in out:
                            os.remove(p)
                        eyes.wipe_named(self.cfg, files)
                        raise Halt("no", no)
                    return out
            say(f"그리는 중 {int(time.time() - t0)}초")
            stop.wait(0.5)

    def _refused(self, e, wf) -> Halt:
        try:
            o = json.loads(e.read(1 << 20))
        except (ValueError, OSError):
            return Halt("etc", f"그림 엔진이 틀을 받다가 멈췄습니다(상태 {e.code})")
        err, files = o.get("error") or {}, []
        if "missing_node" in str(err.get("type")) or "does not exist" in str(err.get("message")):
            n = re.search(r"[Nn]ode '?([\w. ]+)'? (?:does not exist|not found)", str(err.get("message")) + " " + str(err.get("details")))
            c = (err.get("extra_info") or {}).get("class_type") or (n.group(1) if n else "")
            return Halt("node", f"그림 엔진에 「{c or '필요한'}」 부품이 없어 멈췄습니다", [c] if c else [])
        for k, n in (o.get("node_errors") or {}).items():
            for x in n.get("errors") or []:
                v = str((x.get("extra_info") or {}).get("received_value") or "") or next((str(v) for v in (wf.get(k) or {}).get("inputs", {}).values() if isinstance(v, str) and v in str(x.get("details"))), "")
                if x.get("type") == "value_not_in_list" and FILE_IN.search(v):
                    files.append(v)
                elif x.get("type"):
                    return Halt("shape", f"「{n.get('class_type') or k}」 단계의 {(x.get('extra_info') or {}).get('input_name') or '칸'} 값이 맞지 않아 멈췄습니다: {str(x.get('details') or x.get('message'))[:120]}")
        if files:
            return Halt("file", "작업 틀이 부르는 파일이 없어 멈췄습니다: " + ", ".join(dict.fromkeys(files)), files)
        return Halt("etc", "그림 엔진이 틀을 받다가 멈췄습니다: " + str(err.get("message") or "")[:160])

    def _save(self, x) -> str:
        ext = os.path.splitext(str(x["filename"]))[1].lower()
        if ext not in PIC + MOV:
            return ""
        t = self.cfg["tools"]
        d = t["videos_dir"] if ext in MOV else t["images_dir"]
        p = os.path.join(d, ("cv_" if ext in MOV else "cs_") + time.strftime("%Y%m%d_%H%M%S_") + secrets.token_hex(4) + ext)
        q = urllib.parse.urlencode({k: x.get(k) or "" for k in ("filename", "subfolder", "type")})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(self.url + "/view?" + q, timeout=600) as r, open(p, "xb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    return p
                f.write(b)
