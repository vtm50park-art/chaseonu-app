#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 comfy_video — 12판 「영상 만들기」. 이 PC 의 ComfyUI 로 그림 한 장(또는 글만)에서 짧은 영상을 뽑는다. 바깥 접속·크레딧 0.

사용: python comfy_video.py --comfy-url http://127.0.0.1:8188 --out-dir "C:\\VTM\\chaseonu\\영상" --images-dir "C:\\VTM\\chaseonu\\그림"
                          [--attach-root <data_dir>\\attachments] [--comfy-dir <ComfyUI>]

- 부르는 순서(앱 server.py): _plan=true 로 무엇을 어떻게 뽑을지·모자란 모델을 먼저 묻고(아무것도 안 바꿈), 그 답대로 다시 불러 만든다.
- 진행은 ComfyUI 가 알려 주는 것만 옮긴다: 웹소켓 progress_state(어느 노드가 몇 단계째) + /queue(앞에 기다리는 작업) + /history(끝났는지).
  몇 단계 중 몇 단계인지 받은 때만 막대를 채우고, 남은 시간은 이번에 실제로 걸린 단계 시간으로 셈해 언제나 (추정) 을 붙인다. 못 받으면 못 받았다고 적는다.
- 전체 시간으로 끊지 않는다. 엔진이 --lost-sec(5분) 동안 아예 대답하지 않거나 엔진이 이 작업을 잃어버렸을 때만 그만둔다.
- 「중단」 → 기다리는 줄에서 빼고(/queue delete) 도는 중이면 그 작업만 멈춘다(/interrupt prompt_id). 다른 그림 작업은 건드리지 않는다.
- 첫 그림은 앱이 고른 파일(_image)만, 그림 폴더·첨부 폴더 안의 진짜 파일만. 저장은 영상 폴더 안에 서버가 정한 이름(cv_…)으로만, 덮어쓰지 않음.
- 노드 이름·칸은 ComfyUI v0.49.0 원문 기준(tests/comfy_nodes_spec.json). 흐름 파일 3개 + 모델 표 1개(video_models.json).
"""
from __future__ import annotations

import argparse
import base64
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import struct
import sys
import threading
import time
import urllib.parse
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402
import image_flow  # noqa: E402
import video_flow as vf  # noqa: E402
import child_mark  # noqa: E402  결정 46: 아래 watch 가 쓰는데 빠져 있어, 막을 때 까닭 글 대신 오류로 끝나던 것
import model_slot  # noqa: E402  결정 46 영상 모델 칸
from comfy_image import Comfy, Shelf, lora_wants, safe_comfy_name  # noqa: E402

STOPPED = ("본부장님이 중단했습니다.", "중단함")
GONE = "엔진이 다시 켜졌거나 작업을 잃어버려 영상이 끝까지 나오지 않았습니다. 다시 말씀해 주시면 처음부터 만듭니다."
LOST = "영상을 이어 찾지 못했습니다. 다시 만들어 드릴까요?"


class Listen:
    """ComfyUI 웹소켓(/ws?clientId=…) 듣기 — progress_state 만 쓴다. 끊기면 스스로 다시 잇고, 안 되면 alive 가 False 로 남는다. 표준 라이브러리만."""

    def __init__(self, comfy: Comfy, client_id: str):
        self.comfy, self.cid = comfy, client_id
        self.nodes, self.alive, self.pid, self.error, self.closed = {}, False, "", "", False
        self.up = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self.closed:
            s = None
            try:
                s = self._open()
                self.alive = True
                self.up.set()
                self._read(s)
            except (OSError, ValueError, struct.error):
                pass
            finally:
                self.alive = False
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass
            time.sleep(1.0)

    def _open(self):
        s = socket.create_connection((self.comfy.host, self.comfy.port), timeout=10)
        if self.comfy.https:
            import ssl
            s = ssl.create_default_context().wrap_socket(s, server_hostname=self.comfy.host)
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET {self.comfy.base}/ws?clientId={self.cid} HTTP/1.1\r\nHost: {self.comfy.host}:{self.comfy.port}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.f = s.makefile("rb")
        if b" 101 " not in self.f.readline():
            raise OSError("ws")
        while self.f.readline().strip():
            pass
        s.settimeout(None)
        self.sock = s
        return s

    def _exact(self, n):
        b = self.f.read(n)
        if len(b) != n:
            raise OSError("ws closed")
        return b

    def _read(self, s):
        buf, kind = b"", 0
        while not self.closed:
            a, b = self._exact(2)
            n = b & 127
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            mask = self._exact(4) if b & 128 else b""
            data = self._exact(n)
            if mask:
                data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
            op = a & 15
            if op == 8:
                return
            if op == 9:                                   # ping → pong(보내는 쪽은 반드시 가림값을 쓴다)
                m = os.urandom(4)
                s.sendall(bytes([0x8A, 0x80 | len(data)]) + m + bytes(c ^ m[i % 4] for i, c in enumerate(data)))
                continue
            if op in (1, 2):
                kind, buf = op, b""
            if op in (0, 1, 2):
                buf += data
                if a & 128 and kind == 1:
                    self._take(buf)

    def _take(self, raw):
        try:
            o = json.loads(raw.decode("utf-8"))
        except ValueError:
            return
        d = o.get("data") if isinstance(o, dict) and isinstance(o.get("data"), dict) else {}
        if d.get("prompt_id") != self.pid:
            return
        if o.get("type") == "progress_state" and isinstance(d.get("nodes"), dict):
            self.nodes = d["nodes"]
        elif o.get("type") == "execution_error":
            self.error = str(d.get("node_type") or "") + ": " + str(d.get("exception_message") or "")

    def close(self):
        self.closed = True
        try:
            self.sock.shutdown(2)
        except (OSError, AttributeError):
            pass


def why_failed(hist: dict, heard: str, fast: bool = False) -> tuple:
    """(쉬운 까닭 + 다음에 하실 말씀, 짧은 까닭, 엔진이 적은 원문). 원문은 펼칠 때만 보인다. 까닭을 모르면 모른다고 한다."""
    msgs = [m for m in ((hist.get("status") or {}).get("messages") or []) if isinstance(m, list) and len(m) == 2]
    if any(m[0] == "execution_interrupted" for m in msgs):
        return "엔진 쪽에서 이 작업을 멈췄습니다. 다시 말씀해 주시면 처음부터 만듭니다.", "엔진에서 멈춤", ""
    for m in msgs:
        if m[0] == "execution_error" and isinstance(m[1], dict):
            heard = str(m[1].get("node_type") or "") + ": " + str(m[1].get("exception_message") or "")
    t = re.sub(r"\s+", " ", heard).strip()[:240]
    if re.search(r"(?i)out of memory|\boom\b|allocat", t):
        return "그래픽카드 메모리가 모자랐습니다. " + ("「짧게」 라고 말씀해 주시면 줄여서 다시 뽑습니다." if fast else "「짧게」 또는 「빠른 시험용으로」 라고 말씀해 주시면 줄여서 다시 뽑습니다."), "그래픽카드 메모리 부족", t
    nxt = "「다시 해 줘」 라고 말씀해 주세요." if fast else "「빠른 시험용으로 해 줘」 라고 말씀해 주세요."
    return ("엔진이 뽑다가 오류를 냈습니다. 왜 그런지는 아직 모릅니다. " if t else "엔진이 까닭을 적지 않아 왜 그런지 모릅니다. ") + nxt, "까닭을 모름", t


def make_handlers(comfy: Comfy, out_dir: str, images_dir: str, attach_root: str = "", comfy_dir: str = "", lost_sec: float = 300.0, tick: float = 1.0, edit_dir: str = ""):
    out_real = os.path.realpath(out_dir)
    roots = [os.path.realpath(x) for x in (images_dir, attach_root, edit_dir) if x]
    shelf = Shelf(comfy, comfy_dir)

    # ---------- 받아 둔 모델 ----------
    def have() -> tuple:
        """(폴더 → 이름들, 볼 수 있었는가). 엔진이 꺼져 있어도 폴더를 보고 안다."""
        folders = sorted({m["folder"] for m in vf.models()["files"]})
        out = {f: shelf.model_list(f) for f in folders}
        seen = any(out.values()) or bool(comfy_dir and os.path.isdir(os.path.join(comfy_dir, "models")))
        if comfy_dir and os.path.isdir(os.path.join(comfy_dir, "models")):      # 엔진 목록이 옛것일 수 있어 폴더도 같이 본다
            for f in folders:
                d = os.path.join(comfy_dir, "models", f)
                for root, _d, files in os.walk(d):
                    out[f] = out[f] + [x for x in (os.path.relpath(os.path.join(root, n), d) for n in files) if x not in out[f] and not x.endswith(".part")]
        return out, seen

    def slots() -> list:
        """폴더에 있는 영상 모델 전부(결정 46). 이름은 엔진 목록과 폴더 둘 다에서."""
        h = {d: shelf.model_list(d) for d in model_slot.DIRS}
        return model_slot.rows(lambda d: h[d], shelf.model_file, "video")

    def pick_of(args) -> tuple:
        """고르신 영상 모델 → (목록의 줄, 못 쓰는 까닭)."""
        if not args.get("_pick"):
            return None, ""
        e = model_slot.find(slots(), args["_pick"])
        if not e or not e["ready"]:
            return None, e["why"] if e else "폴더에 그 파일이 없습니다"
        no = joined(e)
        return (None, no) if no else (e, "")

    def joined(e) -> str:
        """다른 폴더에 있는 본체를 엔진이 읽는 폴더에도 보이게(결정 56 — 옮기시게 하지 않는다). 돌려줌: 못 했으면 까닭."""
        for src, n, home in e.get("links") or []:
            q = model_slot.where(shelf.model_file, src, n)
            no = child_mark.SAY.rstrip(".") if child_mark.marked(n, q) else model_slot.lend(os.path.join(comfy_dir, "models") if comfy_dir else "", q, n, home)
            if no:
                return f"「{model_slot.stem(n)}」 — {no}"
        return ""

    def slot_no(args, e, why) -> dict:
        """고르신 모델로 못 뽑는 까닭. 멈추지 않고 다른 모델로 뽑고 까닭을 적는다 — 「다른 모델로 뽑지 마」 라고 하셨을 때(_only)만 멈춘다."""
        return {"kind": "video", "key": args["_pick"], "label": e["label"] if e else model_slot.stem(args["_pick"]), "why": why, "need": [], "node": ""}

    def with_swap(files, miss, swap) -> tuple:
        return dict(files, **{k: v for k, v in swap.items()}), [m for m in miss if m["key"] not in swap]

    def other(name, taken=()):
        """「알아서」: 처음 정해 둔 파일이 없을 때 폴더에 있는 같은 흐름의 다른 모델."""
        return next((e for e in slots() if e["ready"] and e["set"] == name and e["key"] not in taken and e["label"] not in taken and not joined(e)), None)

    def set_keys(name):
        return [m["key"] for m in vf.set_files(name)]

    def missing(h, name) -> list:
        return vf.find_files(h, set_keys(name))[1]

    # ---------- 무엇을 뽑을지 ----------
    def plan(args) -> dict:
        text = str(args.get("_text") or "")
        h, seen = ({}, False) if args.get("_noask") else have()      # _noask: 엔진이 이 PC 밖 — ✅ 전에는 목록도 묻지 않는다
        lack = {s: missing(h, s) if seen else [] for s in ("best", "fast", "finish")}
        finish = args.get("finish") is True
        notes, jobs, swaps = [], [], {}
        if args.get("_video"):
            jobs.append({"mode": "finish", "label": "마무리"})
            return {"jobs": jobs, "missing": ["finish"] if lack["finish"] else [], "notes": notes, "need_image": False, "finish": True}
        image = bool(args.get("_image"))
        q = vf.pick_quality(text, args.get("quality"))
        mine, no = pick_of(args)
        was = slot_no(args, model_slot.find(slots(), args["_pick"]), no) if no else None
        if no and not args.get("_only"):
            notes.append(f"고르신 「{was['label'][:40]}」 영상 모델을 쓰지 못해 다른 모델로 뽑습니다. 까닭: {no}.")
        elif no:
            return {"jobs": [], "missing": [], "notes": [], "need_image": False, "finish": finish, "slot_no": was}
        for s_ in ("best", "fast"):           # 고르신 것(또는 폴더에 있는 다른 것)이 채우는 자리는 모자란 것이 아니다
            alt = mine if mine and mine["set"] == s_ else other(s_) if seen and lack[s_] else None
            if alt:
                lack[s_] = [m for m in lack[s_] if m["key"] not in alt["swap"]]
                swaps[s_] = alt
        if mine and q != "compare" and not vf.said_quality(text):      # 고르신 모델이 뽑는 쪽으로
            q = "best" if mine["set"] == "best" else "fast" if q == "fast" else "wan"
        if not q:                          # 말씀이 없으면 화질용 — 화질용 모델만 없고 차선책은 바로 되면 차선책(20단계)으로
            sec, _n = vf.pick_seconds(text, args.get("seconds"), "best")
            q = "wan" if lack["best"] and not lack["fast"] and image and sec <= vf.WAN_SEC else "best"
        modes = ["fast", "best"] if q == "compare" else [q]
        w, hh = (list(args.get("_image_wh") or []) + [0, 0])[:2]
        ratio = vf.pick_ratio(text, args.get("aspect_ratio"), vf.nearest(w, hh) if image else "")
        for m in modes:
            sec, note = vf.pick_seconds(text, args.get("seconds"), "best" if q == "compare" else m)
            if q == "compare" and sec > vf.WAN_SEC:      # 견주어 보시려면 길이가 같아야 한다
                sec, note = vf.WAN_SEC, f"빠른 시험용 모델은 원래 {vf.WAN_SEC}초까지라 둘 다 {vf.WAN_SEC}초로 뽑습니다."
            if note:
                notes.append(note)
            if m != "best" and sec > vf.WAN_SEC:
                if q != "compare":
                    m = "best"
                    notes.append(f"빠른 시험용 모델은 원래 {vf.WAN_SEC}초까지라 {vf.sec_text(sec)}초는 화질용으로 뽑습니다.")
            c = vf.MODES[m]
            size = c["sizes"][ratio]
            alt = swaps.get(c["set"])
            put_in = alt["label"] if alt else next((vf.base_name(vf.SWAP[k]) for k in set_keys(c["set"]) if k in vf.SWAP), "")
            jobs.append({"mode": m, "label": c["label"], "model": put_in or c["model"], "ratio": ratio, "seconds": sec, "size": list(size), "frames": vf.frames(m, sec), "fps": c["fps"],
                         "steps": c["steps"], **({"slot": alt["key"]} if alt else {})})
        need_image = not image and any(j["mode"] != "best" for j in jobs)
        miss = [s for s in ("best", "fast") if any(vf.MODES[j["mode"]]["set"] == s for j in jobs) and lack[s]]
        if finish and lack["finish"]:
            miss.append("finish")
        return {"jobs": jobs, "missing": miss, "notes": list(dict.fromkeys(notes)), "need_image": need_image, "finish": finish and not lack["finish"], **({"slot_was": was} if was else {})}

    # ---------- ComfyUI 와 이야기 ----------
    def ask(method, path, body=None):
        try:
            return comfy.req(method, path, body)
        except (OSError, http.client.HTTPException):
            return None, b""

    def upload(path, ctx) -> str:
        """그림·영상 한 개를 ComfyUI input 폴더로(/upload/image — 영상도 같은 문). 돌려줌: 흐름에 넣을 이름."""
        ext = os.path.splitext(path)[1].lower()
        name = "cs_" + secrets.token_hex(12) + (ext if re.fullmatch(r"\.[a-z0-9]{2,5}", ext) else ".png")
        bd = "----chaseonu" + secrets.token_hex(8)
        head = (f"--{bd}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\ninput\r\n--{bd}\r\nContent-Disposition: form-data; name=\"image\"; "
                f"filename=\"{name}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
        tail = f"\r\n--{bd}--\r\n".encode()
        C = http.client.HTTPSConnection if comfy.https else http.client.HTTPConnection
        c = C(comfy.host, comfy.port, timeout=120)
        try:
            c.putrequest("POST", comfy.base + "/upload/image")
            c.putheader("Content-Type", "multipart/form-data; boundary=" + bd)
            c.putheader("Content-Length", str(len(head) + os.path.getsize(path) + len(tail)))
            c.endheaders()
            c.send(head)
            with open(path, "rb") as f:
                shutil.copyfileobj(f, _Send(c, ctx), 1 << 20)
            c.send(tail)
            r = c.getresponse()
            raw = r.read(1 << 20)
            if r.status != 200:
                raise base.ToolError(f"첫 그림을 엔진에 넣지 못했습니다(상태 {r.status}).", "그림 넣기 실패")
            o = json.loads(raw.decode("utf-8"))
            sub = str(o.get("subfolder") or "")
            return (sub + "/" if sub else "") + str(o["name"])
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            raise base.ToolError("첫 그림을 엔진에 넣지 못했습니다(엔진 연결 실패).", "그림 넣기 실패")
        finally:
            c.close()

    def cancel(pid):
        """그 작업만 멈춘다: 기다리는 줄에서 빼고, 도는 중이면 끊는다. 멈춘 것을 보고 돌아온다(최대 8초)."""
        end = time.time() + 8
        while True:
            ask("POST", "/queue", {"delete": [pid]})
            ask("POST", "/interrupt", {"prompt_id": pid})
            st, raw = ask("GET", "/queue")
            try:
                q = json.loads(raw.decode("utf-8")) if st == 200 else {}
            except ValueError:
                q = {}
            if st == 200 and not any(x[1] == pid for k in ("queue_running", "queue_pending") for x in q.get(k) or []):
                return
            if time.time() > end:
                return
            time.sleep(0.5)

    def keep(ctx, job):
        """작업 번호를 앱에 맡긴다 — 앱이 다시 켜져도 이어 볼 수 있게."""
        ctx.progress(0, None, job["what"], job=json.dumps(job, ensure_ascii=False))

    def watch(wf, save_id, ctx, what="", old=None, fast=False, **more) -> dict:
        """흐름을 넣고 끝날 때까지 지켜본다. 돌려줌 {file, seconds}. seconds = 엔진이 이 작업을 잡은 뒤부터.
        old = 앱이 맡아 둔 작업(다시 켜진 뒤) — 새로 넣지 않고 그 작업을 줄·끝난 목록에서 찾아 이어 본다. more = 이어 볼 때 필요한 것."""
        job = old or dict(more, pid=str(uuid.uuid4()), cid=uuid.uuid4().hex, save=save_id, steps=vf.sampler_steps(wf), cls={k: n["class_type"] for k, n in wf.items()}, t_put=time.time(), t_run=None,
                          what=what or vf.FIRST)
        pid, save_id, what = job["pid"], job["save"], job["what"]
        ear = Listen(comfy, job["cid"])
        ear.pid = pid
        ear.up.wait(3)
        try:
            if not old:
                keep(ctx, job)                             # 넣기 전에 먼저 맡긴다(넣자마자 앱이 꺼져도 찾게)
                time.sleep(0.2)                            # 앱이 번호를 적을 틈 — 이 틈에 앱이 꺼지면 두 번 뽑히던 것
                if shelf.banned(wf):
                    raise base.ToolError(child_mark.SAY, "쓰지 않음")
                st, raw = ask("POST", "/prompt", {"prompt": wf, "client_id": job["cid"], "prompt_id": pid})
                if st is None:
                    raise base.ToolError("그림 엔진이 대답하지 않아 시작하지 못했습니다. 잠시 뒤 다시 말씀해 주세요.", "엔진 연결 실패")
                if st != 200:
                    raise refusal(raw)
                try:
                    pid = str(json.loads(raw.decode("utf-8")).get("prompt_id") or pid)
                except ValueError:
                    pass
                if pid != job["pid"]:
                    job["pid"] = pid
                    keep(ctx, job)
            ear.pid = pid
            total = sum(job["steps"].values())
            marks, lost_at, gone, seen = [], None, 0, {"rank": 0}
            while True:
                if ctx.cancelled.is_set():
                    if getattr(ctx, "eof", False):         # 앱이 꺼진 것 — 엔진은 계속 뽑게 두고 다시 켜지면 이어 본다
                        raise base.ToolError("앱이 꺼져 지켜보기를 멈췄습니다.", "앱이 꺼짐")
                    ctx.progress(0, None, "멈추는 중")
                    cancel(pid)
                    raise base.ToolError(*STOPPED)
                st, raw = ask("GET", "/history/" + pid)
                try:
                    h = json.loads(raw.decode("utf-8") or "{}").get(pid) if st == 200 else None
                except (ValueError, AttributeError):
                    h = None
                if h:
                    f = next((x for x in ((h.get("outputs") or {}).get(save_id) or {}).get("images") or [] if isinstance(x, dict)), None)
                    if f:
                        return {"file": f, "seconds": engine_sec(h) or time.time() - (job["t_run"] or job["t_put"])}
                    why, short, eng = why_failed(h, ear.error, fast)
                    raise base.ToolError(why, short, {"raw": eng})
                pos, running = None, False
                st, raw = ask("GET", "/queue") if st == 200 else (None, b"")
                if st == 200:
                    lost_at = None
                    try:
                        q = json.loads(raw.decode("utf-8"))
                        running = any(x[1] == pid for x in q.get("queue_running") or [])
                        ahead = sorted((x[0], x[1]) for x in q.get("queue_pending") or [])
                        pos = next((i for i, x in enumerate(ahead) if x[1] == pid), None)
                        if pos is not None:
                            pos += len(q.get("queue_running") or [])
                    except (ValueError, IndexError, TypeError):
                        running = True
                    gone = 0 if running or pos is not None else gone + 1
                    if gone >= 4:
                        raise base.ToolError(LOST if old else GONE, "이어 찾지 못함" if old else "작업이 사라짐")
                else:
                    lost_at = lost_at or time.time()
                    if time.time() - lost_at > lost_sec:
                        raise base.ToolError(f"그림 엔진이 {max(1, int(lost_sec // 60))}분 동안 대답하지 않아 그만 기다렸습니다. 다시 말씀해 주시면 엔진을 켜고 처음부터 만듭니다.", "엔진이 대답하지 않음")
                if running and job["t_run"] is None:
                    job["t_run"] = time.time()
                    keep(ctx, job)
                say(ctx, ear, job, total, pos, lost_at, marks, what, seen)
                t0 = time.time()
                while time.time() - t0 < tick and not ctx.cancelled.is_set():
                    time.sleep(0.1)
        finally:
            ear.close()

    def engine_sec(h):
        """엔진이 적어 둔 시작·끝 시각으로 잰 걸린 초(앱이 꺼져 있던 동안 끝났어도 맞게). 없으면 None."""
        at = {}
        for m in (h.get("status") or {}).get("messages") or []:
            if isinstance(m, list) and len(m) == 2 and isinstance(m[1], dict) and isinstance(m[1].get("timestamp"), (int, float)):
                at[m[0]] = m[1]["timestamp"]
        sec = (at.get("execution_success", 0) - at.get("execution_start", 0)) / 1000 if len(at) >= 2 and "execution_start" in at and "execution_success" in at else 0
        return sec if sec > 0 else None

    def say(ctx, ear, job, total, pos, lost_at, marks, what, seen):
        """지금 무엇을 하는지 한 줄 — 엔진이 알려 준 것만."""
        if lost_at:
            return ctx.progress(marks[-1][1] if marks else 0, total if marks else None, "엔진 대답을 기다리는 중")
        if pos:
            return ctx.progress(0, None, f"앞 작업 {pos}개가 끝나기를 기다리는 중")
        steps, cls = job["steps"], job["cls"]
        nodes = ear.nodes
        if not nodes:
            return ctx.progress(0, None, what if ear.alive else "만드는 중(몇 단계인지 읽지 못함)")
        num = lambda v: float(v) if isinstance(v, (int, float)) else 0.0  # noqa: E731
        done = 0
        for k, n in steps.items():
            s = nodes.get(k) or {}
            done += n if s.get("state") == "finished" else min(n, int(num(s.get("value")))) if s.get("state") == "running" and num(s.get("max")) >= 2 or n == 1 and s else 0
        now = time.time()
        if done and (not marks or done > marks[-1][1]):
            marks.append((now, done))
        run = [str(k) for k, s in nodes.items() if s.get("state") == "running" and str(k) in cls]
        st = vf.stage(cls[run[-1]]) if run else ""
        if st and vf.RANK[st] >= seen["rank"]:
            seen.update(rank=vf.RANK[st], st=st)
        st = seen.get("st", "")
        if total and st == "sample" and done < total:
            left = ""
            if len(marks) >= 2:                        # 첫 단계에는 모델 올리는 시간이 섞인다 → 둘째 단계부터 잰 속도로
                one = (marks[-1][0] - marks[0][0]) / (marks[-1][1] - marks[0][1])
                left = " · " + vf.left_text(max(0.0, one * (total - done) - (now - marks[-1][0])))
            return ctx.progress(done, total, f"뽑는 중 {done}/{total}단계{left}" if done else vf.FIRST)
        if st == "sample" and total and done >= total:      # 다 뽑고 다음 노드를 기다리는 틈 — 「준비 중」 으로 되돌아가 보이지 않게
            st = "decode"
        ctx.progress(done, total if done and total else None, vf.STAGE_TEXT.get(st) or what or "만드는 중")

    def refusal(raw):
        """엔진이 흐름을 돌려보냄 — 모르는 노드(엔진이 옛 판)·고를 수 없는 파일 이름. 원문은 펼칠 때만."""
        try:
            o = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            o = {}
        o = o if isinstance(o, dict) else {}
        e = o.get("error") if isinstance(o.get("error"), dict) else {}
        t = str(e.get("message") or "")
        for n in (o.get("node_errors") or {}).values() if isinstance(o.get("node_errors"), dict) else []:
            for x in (n.get("errors") or []) if isinstance(n, dict) else []:
                t += " " + str(n.get("class_type") or "") + " " + str(x.get("message") or "") + " " + str(x.get("details") or "")
        t = re.sub(r"\s+", " ", t).strip()[:300]
        old = e.get("type") == "missing_node_type"
        if old:
            return base.ToolError("그림 엔진이 옛 판이라 이 영상을 뽑지 못합니다. 그림 엔진을 새 판으로 올린 뒤 다시 말씀해 주세요.", "그림 엔진이 옛 판", {"raw": t})
        return base.ToolError("엔진이 이 영상을 받지 않아 시작하지 못했습니다. 왜 그런지는 아직 모릅니다. 「다시 해 줘」 라고 말씀해 주세요.", "까닭을 모름", {"raw": t})

    def fetch(f) -> tuple:
        """ComfyUI 가 만든 영상을 영상 폴더로. 돌려줌 (이름, 바이트)."""
        fn, sub, typ = f.get("filename"), f.get("subfolder", ""), f.get("type", "output")
        ext = os.path.splitext(str(fn))[1].lower()
        if not safe_comfy_name(fn) or not safe_comfy_name(sub, allow_empty=True) or typ not in ("output", "temp") or ext not in (".mp4", ".webm", ".mov", ".mkv"):
            raise base.ToolError("엔진이 준 파일 이름이 이상해 받지 않았습니다.", "파일 이름 오류")
        os.makedirs(out_real, exist_ok=True)
        name = "cv_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(4) + ext
        dst = os.path.join(out_real, name)
        C = http.client.HTTPSConnection if comfy.https else http.client.HTTPConnection
        c = C(comfy.host, comfy.port, timeout=120)
        n = 0
        try:
            c.request("GET", comfy.base + "/view?" + urllib.parse.urlencode({"filename": fn, "subfolder": sub, "type": typ}))
            r = c.getresponse()
            if r.status != 200:
                raise base.ToolError(f"만든 영상을 엔진에서 받지 못했습니다(상태 {r.status}).", "영상 받기 실패")
            with open(dst + ".part", "xb") as o:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    if not n and not (b[4:8] == b"ftyp" or b[:4] == b"\x1a\x45\xdf\xa3"):
                        raise base.ToolError("엔진이 준 파일이 영상이 아닙니다.", "영상 아님")
                    o.write(b)
                    n += len(b)
            if not n:
                raise base.ToolError("엔진이 준 영상이 비어 있습니다.", "영상 아님")
            os.rename(dst + ".part", dst)
            return name, n
        except (OSError, http.client.HTTPException):
            raise base.ToolError("만든 영상을 저장하지 못했습니다(엔진 연결 또는 저장 공간 확인).", "영상 받기 실패")
        finally:
            c.close()

    def inside(p) -> str:
        """그림 폴더·첨부 폴더 안의 진짜 파일만."""
        r = os.path.realpath(str(p or ""))
        return r if p and os.path.isfile(r) and not os.path.islink(p) and any(r.startswith(x + os.sep) for x in roots) else ""

    def finish_one(name, meta, ctx, old=None, **more) -> tuple:
        """영상 폴더의 영상 하나를 마무리(2배 크게 + 장면 사이 채우기). 돌려줌 (영상 기록, 걸린 초)."""
        src = os.path.join(out_real, name)
        if not vf.VIDEO_NAME_RX.match(name) or os.path.islink(src) or not os.path.isfile(src):
            raise base.ToolError("그 영상이 영상 폴더에 없습니다.", "영상 없음")
        if old:
            r = watch({}, "", ctx, old=old, fast=True)
        else:
            files, miss = vf.find_files(have()[0], set_keys("finish"))
            if miss:
                raise base.ToolError("마무리에 쓰는 모델을 아직 받지 않았습니다.", "모델 없음", {"missing": ["finish"]})
            ctx.progress(0, None, "마무리 준비 중")
            wf, info = vf.build_finish(files, upload(src, ctx), secrets.randbelow(2 ** 31))
            r = watch(wf, info["save"], ctx, "마무리 준비 중", fast=True, part="finish", **more)
        nm, size = fetch(r["file"])
        m = {k: meta.get(k) for k in ("w", "h", "dur", "fps")}
        return {"name": nm, "w": (m["w"] or 0) * 2 or None, "h": (m["h"] or 0) * 2 or None, "dur": m["dur"], "fps": (m["fps"] or 0) * 2 or None, "size": size, "from": name}, r["seconds"]

    def gguf_open(wf):
        """이름이 .gguf 면 여는 노드도 그것으로(UNETLoader 는 safetensors 만 연다)."""
        for n in wf.values():
            if n["class_type"] == "UNETLoader" and str(n["inputs"].get("unet_name") or "").lower().endswith(".gguf"):
                n.update(class_type="UnetLoaderGGUF", inputs={"unet_name": n["inputs"]["unet_name"]})

    def made_of(files) -> str:
        """무엇으로 뽑았나 — 실제로 넣은 본체 파일 이름(두 개짜리는 앞뒤를 뺀 한 이름)."""
        one = files.get("ltx_model") or files.get("wan_high") or ""
        hit = next((e for e in slots() if one and one in (e.get("swap") or {}).values()), None)
        return hit["label"] if hit else model_slot.stem(one)

    # ---------- 만들기 ----------
    def comfy_video(args, ctx):
        if args.get("_plan") is True:
            p = plan(args)
            return {"text": "미리 보기", "structured": p}
        old = args.get("_job") if isinstance(args.get("_job"), dict) else None
        if args.get("video"):
            v, sec = finish_one(str(args["video"]), args.get("_meta") if isinstance(args.get("_meta"), dict) else {}, ctx, old)
            v.update(label="마무리", took=round(sec, 1))
            line = (f"{vf.sec_text(v['dur'])}초 영상 " if v["dur"] else "영상 ") + f"마무리 {vf.took_text(sec)} 걸림"
            size = f" · {v['w']}×{v['h']}" if v["w"] else ""
            return {"text": f"{line}{size}\n2배로 크게 다듬고 장면 사이를 채워 새 파일로 저장했습니다(파일 {v['name']}). 원래 영상은 그대로입니다.",
                    "structured": {"summary": line, "plain": line + size, "videos": [v], "took": round(sec, 1)}}
        mode = str(args.get("mode") or "best")
        if mode not in vf.MODES:
            raise base.ToolError("영상 종류가 맞지 않습니다.", "인자 오류")
        c = vf.MODES[mode]
        shelf_now = have()[0]
        files, miss = vf.find_files(shelf_now, set_keys(c["set"]))
        if isinstance(args.get("_swap"), dict):      # 영상 모델 나란히 재기(앱만 넣는 칸): 이 한 편만 다른 파일로. 빈 이름이면 처음 모델로
            for m in vf.set_files(c["set"]):
                if m["key"] in args["_swap"]:
                    nm = vf.base_name(args["_swap"][m["key"]] or m["path"])
                    hit = next((x for x in shelf_now.get(m["folder"]) or [] if vf.base_name(x).lower() == nm.lower()), None)
                    if not hit:
                        raise base.ToolError("견줄 모델 파일이 그림 엔진 폴더에 없습니다.", "모델 없음")
                    files[m["key"]] = hit
                    miss = [x for x in miss if x["key"] != m["key"]]
        slot, was, no, plain_files, plain_miss = None, None, "", dict(files), list(miss)
        if args.get("_pick") and not old:                    # 결정 46: 고르신 영상 모델
            slot, no = pick_of(args)
            if no and args.get("_only"):
                raise base.ToolError(f"고르신 영상 모델로 뽑을 수 없어 뽑지 않았습니다. 까닭: {no}. 다른 모델로 바꿔 뽑지 않았습니다.", "고르신 모델로 뽑지 못함", {"slot_no": slot_no(args, model_slot.find(slots(), args["_pick"]), no)})
            slot = slot if slot and slot["set"] == c["set"] else None
        drop = [str(x) for x in args.get("_drop") or []]
        if (miss or drop and made_of(files) in drop) and not slot and not old:
            slot = other(c["set"], drop)
            if not slot and not miss:
                raise base.ToolError("폴더에 뽑을 수 있는 다른 영상 모델이 없어 뽑지 않았습니다.", "뽑을 수 있는 다른 모델이 없음")
        if slot:
            files, miss = with_swap(files, miss, slot["swap"])
        if miss and not old:
            raise base.ToolError(f"{c['label']} 영상 모델을 아직 다 받지 않았습니다. 다시 말씀해 주시면 받기 카드를 띄웁니다.", "모델 없음",
                                 {"missing": [c["set"]], "raw": "모자란 파일: " + ", ".join(vf.base_name(m["path"]) for m in miss)})
        ratio = str(args.get("ratio") or "16:9")
        ratio = ratio if ratio in vf.BIG else "16:9"
        sec = max(1.0, min(float(vf.MAX_SEC), float(args.get("seconds") or vf.DEFAULT_SEC)))
        img = "" if old else inside(args.get("_image"))
        if args.get("_image") and not img and not old:
            raise base.ToolError("첫 그림이 그림 폴더에 없습니다.", "그림 없음")
        if not img and mode != "best" and not old:
            raise base.ToolError("이 영상은 첫 그림이 있어야 합니다. 그림을 먼저 한 장 뽑아 주세요.", "그림 필요")
        prompt = str(args.get("prompt") or "").strip()[:4000]
        seed = int(args["seed"]) if isinstance(args.get("seed"), int) else secrets.randbelow(2 ** 31)
        on, off, notes = [], [], []
        if old:
            info, on, notes, wants = old["info"], old["on"], old["notes"], []
        else:
            ctx.progress(0, None, "첫 그림 넣는 중" if img else "준비 중")
            up_name = upload(img, ctx) if img else ""
            wf, info = vf.build(mode, files, prompt, ratio, sec, seed, up_name)
            gguf_open(wf)
            wants = lora_wants(args.get("loras"))
        if wants:
            def put(w_, ls):
                ok, more = vf.add_loras(w_, ls, mode)
                extra.extend(more)
                return ok
            extra: list = []
            on, off, notes = shelf.hang_loras(wf, wants, args.get("lora_force") is True, "LTX" if mode == "best" else "Wan", (), "영상", put)
            notes = [n for n, _full in notes] + extra
        mine, failed = {"info": info, "on": on, "notes": list(notes), "with": (old or {}).get("with") or ""}, ""
        if old and old.get("part") == "finish":              # 앱이 꺼졌을 때 이미 마무리 중이었다
            v, took = old["first"], old["took0"]
            name = v["name"]
        else:
            mine["slot"] = (old or {}).get("slot") or (slot["key"] if slot and args.get("_pick") else "")
            mine["with"] = (old or {}).get("with") or (slot["label"] if slot else made_of(files))
            try:
                r = watch({} if old else wf, info["save"], ctx, old=old, fast=mode == "fast", part="make", **mine)
            except base.ToolError as e:                      # 고르신 모델을 엔진이 못 돌림 → 까닭 한 줄과 함께 앞 모델로(「다른 모델로 뽑지 마」 라고 하셨을 때만 까닭만 말한다)
                if args.get("_only") and args.get("_pick") and slot and not old and e.summary in ("까닭을 모름", "그림 엔진이 옛 판") and not ctx.cancelled.is_set():
                    e.extra["slot_no"] = slot_no(args, slot, "그림 엔진이 이 모델을 돌리지 못했습니다")
                    said = re.sub("「(?:빠른 시험용으로|다시) 해 줘」 라고 말씀해 주세요[.]", "", str(e)).strip()
                    raise base.ToolError(f"고르신 「{slot['label'][:40]}」 영상 모델로 뽑지 못했습니다. {said} 다른 모델로 바꿔 뽑지 않았습니다. 「다른 모델로 뽑아 줘」 라고 하시면 다른 모델로 뽑습니다.", e.summary, e.extra)
                if args.get("_only") and args.get("_pick") and slot:
                    raise
                if old or not slot or e.summary not in ("까닭을 모름", "그래픽카드 메모리 부족", "그림 엔진이 옛 판") or ctx.cancelled.is_set():
                    if old and mine["slot"] and e.summary in ("까닭을 모름", "그래픽카드 메모리 부족", "그림 엔진이 옛 판"):
                        e.extra["slot_no"] = slot_no(dict(args, _pick=mine["slot"]), None, "그림 엔진이 이 모델을 돌리지 못했습니다")      # 이어 보던 것이 실패 — 칸 옆에 까닭을 남긴다
                    raise
                failed = slot["key"]
                nxt = model_slot.find(slots(), args.get("_prev")) if args.get("_prev") else None
                nxt = nxt if nxt and nxt["ready"] and nxt["set"] == c["set"] and nxt["key"] != slot["key"] and not joined(nxt) else None
                if plain_miss and not nxt:
                    nxt = other(c["set"], (slot["key"], slot["label"]))
                files, miss = with_swap(plain_files, plain_miss, nxt["swap"]) if nxt else (plain_files, plain_miss)
                if args.get("_pick"):
                    was = slot_no(args, slot, "그림 엔진이 이 모델을 돌리지 못했습니다" if e.summary == "까닭을 모름" else e.summary)
                    if miss:
                        e.extra["slot_no"] = was
                if miss:
                    raise
                wf, info = vf.build(mode, files, prompt, ratio, sec, seed, up_name)
                gguf_open(wf)
                if wants:
                    extra = []
                    on, off, more_ = shelf.hang_loras(wf, wants, args.get("lora_force") is True, "LTX" if mode == "best" else "Wan", (), "영상", put)
                    notes = [n for n, _full in more_] + extra
                mine.update(info=info, on=on, slot="", **{"with": nxt["label"] if nxt else made_of(files)})
                notes.insert(0, f"{'고르신 ' if args.get('_pick') else ''}「{slot['label'][:40]}」 영상 모델이 되지 않아 「{mine['with'][:40]}」 모델로 뽑았습니다. 까닭: {'그림 엔진이 이 모델을 돌리지 못했습니다' if e.summary == '까닭을 모름' else e.summary}.")
                mine["notes"] = list(notes)
                r = watch(wf, info["save"], ctx, fast=mode == "fast", part="make", **mine)
            old = None
            name, size = fetch(r["file"])
            took = r["seconds"]
            v = {"name": name, "w": info["width"], "h": info["height"], "dur": info["seconds"], "fps": info["fps"], "size": size}
        vids = [v]
        if args.get("finish") is True:
            try:
                v2, s2 = finish_one(name, v, ctx, old, first=v, took0=took, **mine)
                vids.insert(0, v2)
                took += s2
                notes.append(f"마무리까지 했습니다(크게 다듬기 + 장면 사이 채우기, 그중 {vf.took_text(s2)}). 마무리 전 영상도 남겨 두었습니다.")
            except base.ToolError as e:                # 마무리가 안 돼도 뽑은 영상은 잃지 않는다
                if getattr(ctx, "eof", False):
                    raise
                notes.append("영상은 나왔고 마무리는 하지 못했습니다 — " + str(e))
        for x in vids:
            x.update(label=c["label"], took=round(took, 1), made_with=mine["with"])
        line = f"{vf.sec_text(info['seconds'])}초 영상 {vf.took_text(took)} 걸림"
        what = f"{c['label']} · {ratio} {vids[0]['w']}×{vids[0]['h']} · {vids[0]['fps']}fps"
        lo = (" · LoRA " + ", ".join(o["name"] for o in on)) if on else ""
        return {"text": f"{line} · {what}{lo}\n영상 폴더에 저장했습니다(파일 {vids[0]['name']}). 화면에 바로 볼 수 있게 붙어 있습니다." + ("\n" + "\n".join(notes) if notes else ""),
                "structured": {"summary": line, "plain": f"{line} · {what}{lo}", "videos": vids, "notes": notes, "loras": on, "loras_off": off, "took": round(took, 1), "seed": seed,
                               "mode": mode, "made_with": mine["with"], "slot_failed": failed, "slot_was": was, "ratio": ratio, "frames": info["frames"], "steps": info["steps"], "files_used": files}}

    return {"comfy_video": comfy_video}


class _Send:
    """올리는 동안에도 「중단」 을 듣는다."""

    def __init__(self, conn, ctx):
        self.conn, self.ctx = conn, ctx

    def write(self, b):
        if self.ctx.cancelled.is_set():
            raise base.ToolError(*STOPPED)
        self.conn.send(b)
        return len(b)


TOOLS = [
    {"name": "comfy_video",
     "description": ("영상 만들기 — 이 PC 안에서 0원으로 5초(최대 10초) 영상을 뽑는다. 아이 관련만 빼고 무엇이든. 첫 그림은 바로 앞 그림이 기본이고, 다른 그림이면 image 에 그림 파일 이름. "
                     "prompt 에는 영어로 무엇이 어떻게 움직이는지와 카메라를 적는다. quality: best 화질용 · fast 빠른 시험용 · compare 둘을 나란히. "
                     "fast 는 그림이 꼭 있어야 하니 없으면 comfy_image 로 한 장 뽑은 뒤 부른다. 업스케일·부드럽게는 부탁하실 때만 finish=true. "
                     "오래 걸리니 시작했다고만 말씀드린다."),
     "inputSchema": {"type": "object", "properties": {
         "prompt": {"type": "string", "description": "움직임·카메라(영어)"},
         "image": {"type": "string", "description": "첫 그림 파일 이름. 글만으로면 none"},
         "aspect_ratio": {"type": "string", "enum": list(image_flow.RATIOS), "description": "말씀하셨을 때만"},
         "seconds": {"type": "number", "description": "길이(초), 말씀하셨을 때만"},
         "quality": {"type": "string", "enum": ["best", "fast", "compare"]},
         "loras": {"type": "array", "description": "걸 LoRA(3개까지)", "items": {"type": "object", "properties": {"name": {"type": "string"}, "strength": {"type": "number"}}}},
         "finish": {"type": "boolean", "description": "크게 다듬기 + 장면 사이 채우기"},
         "video": {"type": "string", "description": "이미 만든 영상을 마무리만 할 때 그 파일 이름(바로 앞 것이면 last)"}},
         "required": ["prompt"]}},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--comfy-url", default="http://127.0.0.1:8188")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--images-dir", required=True)
    ap.add_argument("--attach-root", default="")
    ap.add_argument("--edit-dir", default="")                     # 17판: 편집에서 뜬 장면(ed_)도 첫 그림으로
    ap.add_argument("--comfy-dir", default="")
    ap.add_argument("--lost-sec", type=float, default=300)       # 엔진이 이만큼 아예 대답하지 않으면 그만 기다림(만드는 시간 상한이 아님)
    ap.add_argument("--swap", default="{}")                      # 바꾸신 영상 모델(열쇠 → 파일 이름)
    a = ap.parse_args()
    try:
        vf.SWAP = {str(k): str(v) for k, v in json.loads(a.swap or "{}").items() if v and safe_comfy_name(vf.base_name(v))}
    except (ValueError, AttributeError):
        vf.SWAP = {}
    base.serve_threaded("chaseonu-comfy-video", "1.0", TOOLS,
                        make_handlers(Comfy(a.comfy_url, 30), a.out_dir, a.images_dir, a.attach_root, a.comfy_dir, a.lost_sec, edit_dir=a.edit_dir))


if __name__ == "__main__":
    main()
