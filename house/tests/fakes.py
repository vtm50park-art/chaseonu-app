# -*- coding: utf-8 -*-
"""시험용 가짜: 올라마(스트림 · 도구 부르기 · 끊김) · ComfyUI · 허깅페이스 · 씨비타이(끊김 · 이어받기 · 지문 · 다른 주소로 넘기기)."""
from __future__ import annotations

import hashlib
import json
import re
import struct
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def st(keys: dict, meta=None, body=b"") -> bytes:
    """칸 이름 → 크기로 만든 작은 safetensors."""
    h = {k: {"dtype": "F16", "shape": list(v), "data_offsets": [0, 0]} for k, v in keys.items()}
    if meta:
        h["__metadata__"] = meta
    j = json.dumps(h).encode()
    return struct.pack("<Q", len(j)) + j + body


def gguf(arch, tensors=(), **kv) -> bytes:
    s = lambda t: struct.pack("<Q", len(t.encode())) + t.encode()      # noqa: E731
    info = {"general.architecture": arch, **kv}
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(info))
    for k, v in info.items():
        out += s(k) + (struct.pack("<I", 8) + s(v) if isinstance(v, str) else struct.pack("<IQ", 10, v))
    for n, dims in tensors:
        out += s(n) + struct.pack("<I", len(dims)) + b"".join(struct.pack("<Q", d) for d in dims) + struct.pack("<IQ", 0, 0)
    return out


SDXL = {"model.diffusion_model.input_blocks.4.1.transformer_blocks.0.attn2.to_k.weight": (640, 2048), "conditioner.embedders.1.model.ln_final.weight": (1280,), "first_stage_model.decoder.conv_in.weight": (512, 4, 3, 3)}
ZIMG = {"layers.0.attention.qkv.weight": (11520, 3840), "layers.0.feed_forward.w1.weight": (10240, 3840), "cap_embedder.1.weight": (3840, 2560)}
LORA_XL = {"lora_unet_input_blocks_4_1_transformer_blocks_0_attn2_to_k.lora_down.weight": (16, 2048), "lora_unet_input_blocks_4_1_transformer_blocks_0_attn2_to_k.lora_up.weight": (640, 16)}


class Web(BaseHTTPRequestHandler):
    protocol_version, box = "HTTP/1.1", None

    def log_message(self, *a):
        pass

    def out(self, o, code=200, more=()):
        b = o if isinstance(o, bytes) else json.dumps(o).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        for k, v in more:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def read(self) -> bytes:
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            out = b""
            while True:
                n = int(self.rfile.readline().split(b";")[0], 16)
                out += self.rfile.read(n)
                self.rfile.readline()
                if not n:
                    return out
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def go(self):
        try:
            self.box.hit(self, urllib.parse.urlsplit(self.path))
        except (BrokenPipeError, ConnectionError):
            self.close_connection = True

    do_GET = do_POST = do_HEAD = do_DELETE = go


class Fake:
    def __init__(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), type("W", (Web,), {"box": self}))
        self.srv.daemon_threads = True
        self.srv.handle_error = lambda *a: None
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class Ollama(Fake):
    """plan(body) → 토막 목록. 토막 = 글 | {"think":…} | {"call":(이름, 인자)} | "!끊김" | {"done":까닭} | {"wait":초}"""

    def __init__(self):
        self.models, self.asked, self.blobs, self.trash, self.pull_plan = {"brain-a:latest": 1000, "brain-b:latest": 2000}, [], {}, [], None
        self.plan = lambda b: ["안녕하세요"]
        self.eye, self.looked = {"people": 0, "youngest": None, "minor": "no", "skin": "none"}, 0      # 그림을 보여 주면 이렇게 본다(None 이면 엉뚱한 답)
        self.caps, self.at = ["completion", "tools", "thinking", "vision"], []
        super().__init__()

    def hit(self, w, u):
        p = u.path
        if p == "/api/version":
            return w.out({"version": "9"})
        if p == "/api/tags":
            return w.out({"models": [{"name": k, "size": v} for k, v in self.models.items()]})
        if p.startswith("/api/blobs/"):
            d = p.split("/")[-1]
            if w.command == "HEAD":
                return w.out(b"", 200 if d in self.blobs else 404)
            b = w.read()
            self.blobs[d] = b
            return w.out(b"", 201 if "sha256:" + hashlib.sha256(b).hexdigest() == d else 400)
        b = json.loads(w.read() or b"{}")
        if p == "/api/show":
            return w.out({"capabilities": self.caps})
        if p == "/api/create":
            self.models[b["model"] + ":latest"] = 3000
            return w.out({"status": "success"})
        if p == "/api/copy":
            self.models[b["destination"]] = self.models[b["source"]]
            return w.out({})
        if p == "/api/delete":
            self.models.pop(b["model"], None)
            return w.out({})
        if p == "/api/pull":
            return self.stream(w, self.pull_plan(b) if self.pull_plan else [{"status": "success"}], lambda x: x)
        if p == "/api/chat" and '"skin"' in b["messages"][0]["content"]:
            self.looked += 1
            return w.out({"message": {"role": "assistant", "content": json.dumps(self.eye) if self.eye else "글쎄요"}, "done": True})
        if p != "/api/chat" or not b.get("stream"):
            return w.out({"message": {"role": "assistant", "content": "네"}, "done": True})
        if (b.get("options") or {}).get("num_predict") == 1:
            return self.stream(w, [{"message": {"content": "."}, "done": True, "prompt_eval_count": 10}], lambda x: x)
        self.at.append(time.perf_counter())
        self.asked.append(b)
        self.stream(w, self.plan(b), self.shape)

    @staticmethod
    def shape(x):
        if isinstance(x, str):
            return {"message": {"role": "assistant", "content": x}, "done": False}
        if "think" in x:
            return {"message": {"role": "assistant", "content": "", "thinking": x["think"]}, "done": False}
        if "call" in x:
            return {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": x["call"][0], "arguments": x["call"][1]}}]}, "done": False}
        return x

    def stream(self, w, plan, shape):
        w.send_response(200)
        w.send_header("Transfer-Encoding", "chunked")
        w.end_headers()

        def put(o):
            b = (json.dumps(o, ensure_ascii=False) + "\n").encode()
            w.wfile.write(b"%x\r\n" % len(b) + b + b"\r\n")
        why = "stop"
        for x in plan:
            if x == "!끊김":
                w.close_connection = True
                w.connection.shutdown(2)
                return
            if isinstance(x, dict) and "wait" in x:
                time.sleep(x["wait"])
                continue
            if isinstance(x, dict) and "done" in x and isinstance(x["done"], str):
                why = x["done"]
                continue
            put(shape(x))
        put({"message": {"content": ""}, "done": True, "done_reason": why, "prompt_eval_count": 900, "prompt_eval_duration": 10 ** 8, "eval_count": 40, "eval_duration": 10 ** 9})
        w.wfile.write(b"0\r\n\r\n")


class Comfy(Fake):
    """작업 틀을 받아 이름·자리를 실제 엔진처럼 살핀다(files: 폴더 → 이름들을 주는 함수). bad(wf) → 오류 글이면 도는 중에 멈춘 것으로."""

    FOLD = {"ckpt_name": ("checkpoints",), "unet_name": ("diffusion_models", "unet"), "vae_name": ("vae",), "lora_name": ("loras",), "clip_name": ("text_encoders", "clip")}
    PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64

    def __init__(self, files=lambda d: []):
        self.files, self.got, self.jobs, self.lost, self.bad = files, [], {}, set(), lambda wf: ""
        super().__init__()

    def hit(self, w, u):
        p = u.path
        if p == "/system_stats":
            return w.out({"system": {"argv": ["main.py"]}, "devices": []})
        if p.startswith("/object_info"):
            return w.out({k: {"input": {"required": {}}} for k in ("CheckpointLoaderSimple", "UNETLoader", "LoraLoader", "SaveImage", "KSampler", "CLIPTextEncode", "VAEDecode", "EmptyLatentImage")})
        if p.startswith("/models/"):
            return w.out(self.files(p[8:]))
        if p == "/queue":
            w.read()
            return w.out({"queue_running": [], "queue_pending": []})
        if p == "/upload/image":
            w.read()
            return w.out({"name": "first.png", "subfolder": ""})
        if p == "/prompt":
            wf = json.loads(w.read())["prompt"]
            self.got.append(wf)
            errs = {}
            for k, n in wf.items():
                if n["class_type"] in self.lost:
                    return w.out({"error": {"type": "missing_node_type", "message": f"Node '{n['class_type']}' not found", "extra_info": {"class_type": n["class_type"]}}, "node_errors": {}}, 400)
                for i, v in n["inputs"].items():
                    d = self.FOLD.get(re.sub(r"\d$", "", i))
                    if d and v not in [x for y in d for x in self.files(y)]:
                        errs.setdefault(k, {"class_type": n["class_type"], "errors": []})["errors"].append({"type": "value_not_in_list", "message": "Value not in list", "details": f"{i}: '{v}' not in list", "extra_info": {"input_name": i, "received_value": v}})
            if errs:
                return w.out({"error": {"type": "prompt_outputs_failed_validation", "message": "Prompt outputs failed validation"}, "node_errors": errs}, 400)
            i = f"p{len(self.got)}"
            bad = self.bad(wf)
            self.jobs[i] = {"status": {"status_str": "error", "completed": False, "messages": [["execution_error", {"exception_message": bad, "node_type": "KSampler"}]]}, "outputs": {}} if bad else \
                {"status": {"status_str": "success", "completed": True, "messages": []}, "outputs": {"9": {"images": [{"filename": "a.mp4" if any("Video" in n["class_type"] and n["class_type"].startswith("Save") for n in wf.values()) else "a.png", "subfolder": "", "type": "output"}]}}}
            return w.out({"prompt_id": i})
        if p.startswith("/history/"):
            i = p.split("/")[-1]
            return w.out({i: self.jobs[i]} if i in self.jobs else {})
        if p == "/view":
            return w.out(self.PNG)
        w.out({}, 404)


class Sites(Fake):
    """허깅페이스와 씨비타이. 파일은 다른 주소(CDN)로 넘긴다. seen 에 받은 요청의 (자리, 열쇠, Range) 를 적는다."""

    def __init__(self):
        self.hf, self.civ, self.data, self.seen, self.cut, self.closed, self.gone, self.slow = {}, {}, {}, [], {}, {}, set(), 0
        super().__init__()
        self.other = Fake.__new__(Fake)      # 씨비타이는 다른 주소로
        self.other.hit = self.hit
        Fake.__init__(self.other)
        self.cdn = Fake.__new__(Fake)
        self.cdn.hit = self.give
        Fake.__init__(self.cdn)

    def close(self):
        super().close()
        self.other.close()
        self.cdn.close()

    def put_hf(self, rid, files, **more):
        self.hf[rid] = dict({"id": rid, "tags": [], "downloads": 5, "likes": 1, "gated": False}, **more, siblings=[{"rfilename": n, "size": len(b), "lfs": {"sha256": hashlib.sha256(b).hexdigest()}} for n, b in files.items()])
        for n, b in files.items():
            self.data[f"hf/{rid}/{n}"] = b

    def put_civ(self, mid, vid, name, data, kind="LORA", base="SDXL 1.0", **more):
        f = {"id": vid * 10, "name": name, "sizeKB": len(data) / 1024, "type": "Model", "primary": True, "downloadUrl": f"{self.other.url}/api/download/models/{vid}", "hashes": {"SHA256": hashlib.sha256(data).hexdigest().upper()}}
        self.civ[mid] = dict({"id": mid, "name": name.split(".")[0], "type": kind, "tags": [], "stats": {"downloadCount": 9}, "creator": {"username": "만든이"},
                              "modelVersions": [{"id": vid, "name": "v1", "baseModel": base, "trainedWords": ["magicword"], "files": [f], "images": more.pop("images", [])}]}, **more)
        self.data[f"civ/{vid}"] = data

    def hit(self, w, u):
        p, q, key = urllib.parse.unquote(u.path), dict(urllib.parse.parse_qsl(u.query)), w.headers.get("Authorization") or ""
        self.seen.append((p, key, w.headers.get("Range")))
        if p == "/api/models":
            s = (q.get("search") or "").lower().split()
            return w.out([{k: v for k, v in m.items() if k != "siblings"} for m in self.hf.values() if all(x in (m["id"] + " " + " ".join(f["rfilename"] for f in m["siblings"])).lower() for x in s)])
        if p.startswith("/api/models/"):
            m = self.hf.get(p[12:].split("/revision")[0])
            return w.out(m) if m else w.out({"error": "x"}, 404)
        if p == "/api/v1/models":
            s = (q.get("query") or "").lower()
            return w.out({"items": [m for m in self.civ.values() if s in m["name"].lower() and (not q.get("types") or m["type"] == q["types"])], "metadata": {}})
        if p.startswith("/api/v1/models/"):
            m = self.civ.get(int(p.split("/")[-1]))
            return w.out(m) if m else w.out({}, 404)
        if p.startswith("/api/v1/model-versions/by-hash/"):
            h = p.split("/")[-1].upper()
            for m in self.civ.values():
                for v in m["modelVersions"]:
                    if any(f["hashes"]["SHA256"] == h for f in v["files"]):
                        return w.out(dict(v, modelId=m["id"], model={"name": m["name"], "type": m["type"]}))
            return w.out({}, 404)
        if p.startswith("/api/v1/images"):
            return w.out({"items": getattr(self, "pics", [])})
        m = re.fullmatch(r"/([\w.\-]+/[\w.\-]+)/(?:resolve|raw)/main/(.+)", p)
        where = f"hf/{m.group(1)}/{m.group(2)}" if m else f"civ/{p.split('/')[-1]}" if p.startswith("/api/download/") else ""
        if where in self.closed and (self.closed[where] == "agree" or key != "Bearer " + self.closed[where]):
            agree = self.closed[where] == "agree"
            return w.out(b"Access to model is restricted and you are not in the authorized list" if agree else b'{"error":"Unauthorized"}', 403 if agree else 401, [("X-Error-Code", "GatedRepo")] if agree else [])
        if where not in self.data or where in self.gone:
            return w.out(b"not found", 404)
        w.out(b"", 302, [("Location", f"{self.cdn.url}/{urllib.parse.quote(where)}?sig={len(self.seen)}")])

    def give(self, w, u):
        p, rg = urllib.parse.unquote(u.path)[1:], w.headers.get("Range") or ""
        self.seen.append(("cdn/" + p, w.headers.get("Authorization") or "", rg))
        b = self.data[p]
        m = re.match(r"bytes=(\d+)-(\d*)", rg)
        a = int(m.group(1)) if m else 0
        z = min(len(b), int(m.group(2)) + 1) if m and m.group(2) else len(b)
        if a >= len(b):
            return w.out(b"", 416)
        w.send_response(206 if m else 200)
        w.send_header("Content-Length", str(z - a))
        w.send_header("ETag", '"' + hashlib.md5(b).hexdigest() + '"')
        if m:
            w.send_header("Content-Range", f"bytes {a}-{z - 1}/{len(b)}")
        w.end_headers()
        whole = not (m and m.group(2))
        if whole and self.cut.get(p, 0) > 0:      # 도중에 끊기
            self.cut[p] -= 1
            w.wfile.write(b[a:a + (z - a) // 2])
            w.wfile.flush()
            w.close_connection = True
            w.connection.shutdown(2)
            return
        for i in range(a, z, 65536):
            w.wfile.write(b[i:min(z, i + 65536)])
            if whole and self.slow:
                time.sleep(self.slow)
