# -*- coding: utf-8 -*-
"""56판 — 나온 그림에 사람이 머리부터 발끝까지 들어왔나 재기(사람 상자의 높이와 발 위치).

- 이 PC 의 ComfyUI 에 이미 있는 것만 쓴다: Impact Pack 「BboxDetectorCombined_v2」 · Subpack 「UltralyticsDetectorProvider」 와 폴더에 있는 찾기 모델. 아무것도 내려받지 않는다.
  사람 찾기 모델(이름에 person)이 있으면 사람 상자로, 없으면 얼굴 찾기 모델(얼굴 다듬기에 쓰던 것)로 얼굴 상자를 재어 발이 들어올 자리가 있는지 어림한다.
- 그림은 ComfyUI 의 잠깐 폴더(temp)에만 올린다. 찾은 자리는 작은 흑백 그림으로 받아 여기서 상자로 바꾼다.
- 못 재면 못 쟀다고(None) 돌려준다. 막지 않는다.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import struct
import time
import urllib.parse
import uuid
import zlib

WIDE = 192                   # 상자를 재는 작은 그림의 가로(점)
BLURB = {"person": "사람 상자", "face": "얼굴 크기로 어림"}


def png_gray(b: bytes) -> tuple:
    """8비트 PNG → (가로, 세로, 줄마다 첫 칸 밝기). 모르는 꼴이면 ValueError."""
    if not b.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("png")
    at, data, head = 8, b"", None
    while at + 8 <= len(b):
        n, tag = struct.unpack(">I4s", b[at:at + 8])
        body = b[at + 8:at + 8 + n]
        if tag == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            data += body
        at += 12 + n
    w, h, depth, color, _c, _f, lace = head or (0,) * 7
    step = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
    if depth != 8 or not step or lace or not 0 < w * h <= 4_000_000:
        raise ValueError("png")
    raw, line, old, rows = zlib.decompress(data), w * step, bytearray(w * step), []
    for y in range(h):
        p = y * (line + 1)
        kind, cur = raw[p], bytearray(raw[p + 1:p + 1 + line])
        for i in range(line) if kind else ():
            a, u, c = cur[i - step] if i >= step else 0, old[i], old[i - step] if i >= step else 0
            if kind == 1:
                v = a
            elif kind == 2:
                v = u
            elif kind == 3:
                v = (a + u) // 2
            else:
                q = a + u - c
                pa, pb, pc = abs(q - a), abs(q - u), abs(q - c)
                v = a if pa <= pb and pa <= pc else u if pb <= pc else c
            cur[i] = (cur[i] + v) & 255
        rows.append(bytes(cur[::step]))
        old = cur
    return w, h, rows


def boxes(b: bytes) -> list:
    """흰 자리들의 상자 [(왼쪽, 위, 오른쪽, 아래)] — 0~1 비율, 키가 큰 것부터."""
    w, h, rows = png_gray(b)
    seen, out = [bytearray(w) for _ in range(h)], []
    for y in range(h):
        for x in range(w):
            if rows[y][x] < 128 or seen[y][x]:
                continue
            seen[y][x], todo, x1, y1, x2, y2, n = 1, [(x, y)], x, y, x, y, 0
            while todo:
                a, c = todo.pop()
                n, x1, y1, x2, y2 = n + 1, min(x1, a), min(y1, c), max(x2, a), max(y2, c)
                for i, j in ((a + 1, c), (a - 1, c), (a, c + 1), (a, c - 1)):
                    if 0 <= i < w and 0 <= j < h and not seen[j][i] and rows[j][i] >= 128:
                        seen[j][i] = 1
                        todo.append((i, j))
            if n >= 9:
                out.append((x1 / w, y1 / h, (x2 + 1) / w, (y2 + 1) / h))
    return sorted(out, key=lambda q: q[1] - q[3])


def whole(size, people=(), faces=(), adult=True) -> tuple:
    """(다 들어왔나 True · False · None 모름, 무엇으로). size = 그림의 (가로, 세로), 상자는 0~1 비율.
    사람 상자: 아래가 그림 끝에 닿으면 발이 잘린 것. 닿지 않아도 얼굴 다섯 배 반이 안 되는 키면 다리가 없는 것.
    얼굴만 알 때(어른): 턱 아래로 얼굴 여덟 배 반이 남으면 발까지 들어올 자리, 여섯 배 반이 안 되면 모자란 자리, 그 사이는 모름."""
    w, h = size
    if people:
        x1, top, x2, low = max(people, key=lambda q: q[3] - q[1])
        tall = (low - top) * h
        face = max((q[3] - q[1] for q in faces if x1 <= (q[0] + q[2]) / 2 <= x2 and top <= (q[1] + q[3]) / 2 <= low), default=0) * h
        if low >= 0.993:
            return False, "person"
        if face and adult and tall / face < 5.5:
            return False, "person"
        if top <= 0.002 and not face:      # 머리가 위로 잘림(뒷모습은 얼굴이 없어도 머리 위가 비어 있다)
            return False, "person"
        if face and tall / face >= 6.5 or tall / max(1.0, (x2 - x1) * w) >= 2.2:
            return True, "person"
        return None, "person"
    if faces and adult:
        q = max(faces, key=lambda q: q[3] - q[1])
        room = (1 - q[3]) / max(0.001, q[3] - q[1])
        return (True if room >= 8.5 else False if room < 6.5 else None), "face"
    return None, ""


def flow(name: str, small: tuple, person: str, face: str) -> dict:
    """찾기 흐름(ComfyUI API 꼴). 노드 1p·1f 가 흑백 자리 그림을 내놓는다."""
    wf = {"1": {"class_type": "LoadImage", "inputs": {"image": name + " [temp]"}}}
    for k, model in (("p", person), ("f", face)):
        if model:
            wf["2" + k] = {"class_type": "UltralyticsDetectorProvider", "inputs": {"model_name": model}}
            wf["3" + k] = {"class_type": "BboxDetectorCombined_v2", "inputs": {"bbox_detector": ["2" + k, 0], "image": ["1", 0], "threshold": 0.5, "dilation": 0}}
            wf["4" + k] = {"class_type": "MaskToImage", "inputs": {"mask": ["3" + k, 0]}}
            wf["5" + k] = {"class_type": "ImageScale", "inputs": {"image": ["4" + k, 0], "upscale_method": "nearest-exact", "width": small[0], "height": small[1], "crop": "disabled"}}
            wf["6" + k] = {"class_type": "PreviewImage", "inputs": {"images": ["5" + k, 0]}}
    return wf


def finders(model_list) -> tuple:
    """폴더에 이미 있는 (사람 찾기, 얼굴 찾기) 모델 이름. 없으면 빈 글."""
    slash = lambda d: [str(n).replace("\\", "/") for n in model_list(d)]      # noqa: E731
    names = ["segm/" + n for n in slash("ultralytics_segm")] + ["bbox/" + n for n in slash("ultralytics_bbox")] + [n for n in slash("ultralytics") if n.startswith(("segm/", "bbox/"))]
    return next((n for n in names if re.search(r"(?i)person", n)), ""), next((n for n in names if n.startswith("bbox/") and re.search(r"(?i)face", n)), "")


def size_of(b: bytes) -> tuple:
    """PNG · JPEG · WEBP(손실) 머리에서 (가로, 세로). 모르면 (0, 0)."""
    if b.startswith(b"\x89PNG"):
        return struct.unpack(">II", b[16:24])
    if b[:2] == b"\xff\xd8":
        at = 2
        while at + 9 < len(b) and b[at] == 255:
            if 0xC0 <= b[at + 1] <= 0xCF and b[at + 1] not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", b[at + 5:at + 9])
                return w, h
            at += 2 + struct.unpack(">H", b[at + 2:at + 4])[0]
    if b[8:16] == b"WEBPVP8 ":
        w, h = struct.unpack("<HH", b[26:30])
        return w & 0x3FFF, h & 0x3FFF
    return 0, 0


def _upload(comfy, name, data) -> str:
    edge = "cs" + uuid.uuid4().hex
    body = b"".join(f"--{edge}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in (("type", "temp"), ("overwrite", "true")))
    body += f"--{edge}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode() + data + f"\r\n--{edge}--\r\n".encode()
    c = (http.client.HTTPSConnection if comfy.https else http.client.HTTPConnection)(comfy.host, comfy.port, timeout=comfy.timeout)
    try:
        c.request("POST", comfy.base + "/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={edge}"})
        r = c.getresponse()
        raw = r.read(1 << 20)
        return str(json.loads(raw.decode("utf-8")).get("name") or "") if r.status == 200 else ""
    finally:
        c.close()


def look(comfy, model_list, has_node, path, adult=True, wait=40.0) -> tuple:
    """그림 파일 하나 → (다 들어왔나, 무엇으로). 부품이 없거나 엔진이 대답하지 않으면 (None, "")."""
    person, face = finders(model_list)
    if not person and not face or not all(has_node(n) for n in ("UltralyticsDetectorProvider", "BboxDetectorCombined_v2")):
        return None, ""
    try:
        with open(path, "rb") as f:
            data = f.read()
        w, h = size_of(data)
        if not w or not h:
            return None, ""
        up = _upload(comfy, "cs_look_" + uuid.uuid4().hex[:12] + os.path.splitext(path)[1].lower(), data)
        if not re.fullmatch(r"[\w.() -]{1,120}", up):
            return None, ""
        st, raw = comfy.req("POST", "/prompt", {"prompt": flow(up, (WIDE, max(16, round(WIDE * h / w))), person, face), "client_id": uuid.uuid4().hex})
        pid = str(json.loads(raw.decode("utf-8")).get("prompt_id") or "") if st == 200 else ""
        if not re.fullmatch(r"[A-Za-z0-9-]{1,80}", pid):
            return None, ""
        end, outs = time.time() + wait, None
        while time.time() < end and outs is None:
            st, raw = comfy.req("GET", "/history/" + pid)
            job = (json.loads(raw.decode("utf-8") or "{}").get(pid) or {}) if st == 200 else {}
            if (job.get("status") or {}).get("status_str") == "error":
                return None, ""
            outs = job.get("outputs") or None
            if outs is None:
                time.sleep(0.3)
        got = {}
        for k in "pf":
            for im in ((outs or {}).get("6" + k) or {}).get("images") or []:
                st, raw = comfy.req("GET", "/view?" + urllib.parse.urlencode({"filename": im.get("filename"), "subfolder": im.get("subfolder", ""), "type": im.get("type", "temp")}))
                got[k] = boxes(raw) if st == 200 else []
        return whole((w, h), got.get("p") or (), got.get("f") or (), adult)
    except (OSError, ValueError, KeyError, TypeError, IndexError, struct.error, zlib.error, http.client.HTTPException):
        return None, ""
