#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 comfy_hands — 4판 「손」 도구: comfy_setup(모델 내려받기·워크플로 저장·커스텀 노드 설치) ·
comfy_edit(첨부 사진을 넣어 고치는 그림 — img2img·inpaint·얼굴 유지 워크플로).

사용: python comfy_hands.py --comfy-url http://127.0.0.1:8188 --comfy-dir "C:\\VTM\\ComfyUI"
        --workflows-dir "C:\\VTM\\chaseonu\\워크플로" --edit-workflow "C:\\VTM\\chaseonu\\워크플로\\edit.json"
        --images-dir "C:\\VTM\\chaseonu\\그림" --attach-root "<data_dir>\\attachments"
        [--size-hosts huggingface.co,civitai.com] [--download-allow-origin ""] [--max-download-gb 2000]
        [--download-timeout 7200] [--git-json '["git"]'] [--edit-timeout 300]

- 이 서버도 부르면 바로 실행한다. ✅ 전에는 앱(server.py)이 부르지 않는다.
  예외: 인자 이름 _plan=true 는 아무것도 바꾸지 않는 「카드용 미리 보기」(저장 경로·이미 있는지·크기)다.
  크기 확인(HEAD)은 --size-hosts 에 적힌 이름난 모델 저장소에만 보낸다 — ✅ 전에는 모르는 곳으로 요청을 내보내지 않게.
- 내려받기: https 만(시험용 --download-allow-origin 출처 하나만 예외). 이 컴퓨터·내부망 주소 거부(리다이렉트마다 다시 검사).
  받는 중에는 <파일>.part 에 쓰고, 다 받으면 이름을 바꾼다. 끊기면 .part 를 두고 이어 받는다(model_fetch.py). 중단이면 .part 를 지운다.
  이미 있는 파일은 덮지 않는다. 설정 model_alternates 가 있으면 2번 막힐 때 다음 받는 곳으로(동의 필요 모델은 제외, 열쇠 안 보냄).
- 7판 「모델 받기」: 허깅페이스·Civitai 접근 열쇠(토큰)는 --keys-file(앱 data\\connectors\\model_sites.json)에서 부를 때마다 읽는다.
  허깅페이스 = Authorization: Bearer <열쇠>, Civitai = Authorization: Bearer <열쇠>(공식 방식, 주소에 열쇠를 붙이지 않음 — 주소가 로그에 남지 않게).
  열쇠는 그 사이트 출처(처음 주소와 같은 scheme·host·port)에만 보낸다. 리다이렉트로 다른 호스트(CDN)로 넘어가면 열쇠 없이 받는다.
  401·403 이면 받지 않고 이유를 구조화 결과(block: why=gated|key_missing|key_bad|auth, page, url_key)로 돌려준다.
  열쇠 원문은 결과 글·구조화 결과·진행 알림·오류 글 어디에도 넣지 않는다.
  주소 꼴: 허깅페이스 resolve·blob 주소 · 「소유자/저장소/파일」 · repo+filename · Civitai api/download/models/<버전> ·
  models/<번호>?modelVersionId=<버전>. 종류(kind)를 비우면 파일 이름으로 고른다.
- 13판 model_find: 위 두 사이트의 공개 API 로 찾아 후보 3개를 돌려준다(읽기만 — 카드 없음, 크롬 없음). 고르는 규칙은 model_find.py.
  번호를 고르시면 앱이 download_model 을 그대로 부른다. 그때 앱만 넣는 칸 _pick = {size·sha256(찾을 때 사이트가 알려 준 값), auto(폴더를 앱이 고름)}.
- 커스텀 노드: https git 주소를 custom_nodes/<저장소 이름> 에 git clone --depth 1. 이미 있으면 거부.
- comfy_edit: 고치는 그림 워크플로(--edit-workflow)는 앱(auto_prep)이 스스로 만든다(7판). 없으면 「틀 없음」 오류. 사진은 앱이 고른 첨부 파일(_image)만,
  첨부 폴더 안 파일만 받는다. 워크플로 자리 표시자: 글 안 {{PROMPT}} · 값이 통째로 "{{IMAGE}}"(올린 사진 이름) ·
  "{{STRENGTH}}"(강도 숫자) · "{{SEED}}"(무작위).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402
import lora_info  # noqa: E402  11판 LoRA 기반 모델
import model_fetch  # noqa: E402  끊겨도 이어 받기
import model_check  # noqa: E402  13판 받기 전 점검
import child_mark  # noqa: E402  결정 35 아동 표시가 든 파일은 쓰지 않음
import model_find as finder  # noqa: E402  13판 모델 찾기(고르기만 — 받기는 여기 download 하나)
import video_flow  # noqa: E402  12판 영상 모델 표
from web_search import Fetcher, Blocked, UA, origin_of  # noqa: E402
from comfy_image import Comfy, Shelf, safe_comfy_name, sniff_ext, MAX_IMAGE_BYTES  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engines import portable_python  # noqa: E402  8판: 글자 인식 파이썬 = ComfyUI 휴대판 파이썬(비우면)

KINDS = ("checkpoints", "loras", "upscale_models", "vae", "controlnet", "clip_vision", "ipadapter", "embeddings",
         "clip", "unet", "diffusion_models", "text_encoders", "insightface", "instantid", "facerestore_models",
         "sams", "ultralytics", "frame_interpolation")
MODEL_EXT = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".onnx", ".gguf", ".sft")
NAME_RX = re.compile(r"^[0-9A-Za-z가-힣._ ()+-]{1,120}$")
RESERVED_RX = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9]|lpt[0-9])\s*(\.|$)")      # 윈도우가 장치 이름으로 쓰는 말
WF_NAME_RX = re.compile(r"^[0-9A-Za-z가-힣_ -]{1,60}$")
GIT_RX = re.compile(r"^https://[A-Za-z0-9.-]+(:\d+)?/[A-Za-z0-9._~/-]+$")


class Cancelled(Exception):
    pass


SITE_LABEL = {"hf": "허깅페이스", "civitai": "Civitai"}


def mask_key(k) -> str:
    """화면용 가림: 앞 3자 + •••• + 끝 4자(예: hf_••••abcd). 너무 짧으면 끝 2자만."""
    k = str(k or "")
    if not k:
        return ""
    if len(k) < 10:
        return "••••" + k[-2:]
    return ("hf_" if k.startswith("hf_") else "") + "••••" + k[-4:]     # 7판 r1: 끝 4자만(hf_ 는 모두 같은 머리글)


def guess_kind(name: str) -> str:
    """종류를 비웠을 때 파일 이름으로 고른다(짐작이 맞지 않으면 모델이 kind 를 넣으면 된다)."""
    n = (name or "").lower()
    if "lora" in n or "lycoris" in n:
        return "loras"
    if re.search(r"(^|[^a-z])vae([^a-z]|$)", n) or n.startswith("ae."):
        return "vae"
    if re.search(r"esrgan|upscal|[^a-z]x[248][^0-9]|4x|2x", n):
        return "upscale_models"
    if re.search(r"t5xxl|umt5|clip_l|clip_g|text_?encoder|mistral|qwen.*(vl|text)|llava", n):
        return "text_encoders"
    if re.search(r"controlnet|control_", n):
        return "controlnet"
    if re.search(r"flux|unet|dit|wan2|hunyuan|ltx|sd3|qwen.?image", n) and not re.search(r"ckpt|checkpoint", n):
        return "diffusion_models"
    return "checkpoints"


def kill_tree(proc):
    try:
        if proc.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15)
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
    except Exception:
        pass


def human(n):
    if n is None:
        return "알 수 없음"
    for unit, k in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= k:
            return f"{n / k:.1f}{unit}"
    return f"{n}B"


def plain_strength(v) -> str:
    """바꾸는 정도를 쉬운 말로(숫자·「강도」 없이)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = 0.5
    return "조금 바꿈" if v <= 0.35 else ("보통으로 바꿈" if v <= 0.6 else "많이 바꿈")


def plain_err(msg: str) -> str:
    """내려받기 오류 글 → 쉬운 말(상태 번호·사이트 이름 없이)."""
    m = str(msg or "")
    if "404" in m:
        return "받을 곳에 파일이 없음"
    if any(c in m for c in ("401", "403")) or "열쇠" in m or "로그인" in m or "동의" in m:
        return "받을 곳이 막혀 있음"
    if "끊" in m:
        return "받는 중에 연결이 끊김"
    if "지문" in m:
        return "받은 파일이 원래 파일과 다름"
    return "받지 못함"


def png_gray(data: bytes):
    """표준 라이브러리만으로 PNG(8비트·겹침 없음) → (가로, 세로, 밝기 줄 목록). 못 읽으면 None."""
    import struct
    import zlib
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    pos, idat, hdr = 8, b"", None
    while pos + 8 <= len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            break
        pos += 12 + ln
    if not hdr:
        return None
    w, h, depth, ctype, _c, _f, inter = hdr
    ch = {0: 1, 2: 3, 4: 2, 6: 4}.get(ctype)
    if depth != 8 or not ch or inter or w * h > 40_000_000:
        return None
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        return None
    stride = w * ch
    rows, prev, i = [], bytearray(stride), 0
    for _y in range(h):
        if i + 1 + stride > len(raw):
            return None
        ft, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a_ = line[x - ch] if x >= ch else 0
            b_ = prev[x]
            c_ = prev[x - ch] if x >= ch else 0
            if ft == 1:
                line[x] = (line[x] + a_) & 255
            elif ft == 2:
                line[x] = (line[x] + b_) & 255
            elif ft == 3:
                line[x] = (line[x] + ((a_ + b_) >> 1)) & 255
            elif ft == 4:
                p_ = a_ + b_ - c_
                pa, pb, pc = abs(p_ - a_), abs(p_ - b_), abs(p_ - c_)
                line[x] = (line[x] + (a_ if pa <= pb and pa <= pc else (b_ if pb <= pc else c_))) & 255
        prev = line
        if ch >= 3:
            rows.append([(line[k] * 299 + line[k + 1] * 587 + line[k + 2] * 114) // 1000 for k in range(0, stride, ch)])
        else:
            rows.append([line[k] for k in range(0, stride, ch)])
    return w, h, rows


def no_text_trace(data: bytes) -> bool:
    """가벼운 글자 흔적 검사(글자 인식 모델이 아직 없을 때): 이웃 화소 밝기 차가 24 넘는 곳(획의 가장자리)이 하나도 없으면
    「글자 없음이 확실」. 그 밖(사진·JPEG·큰 그림)은 모두 「애매」 — 글자 인식 모델을 받아서 본다."""
    if len(data) > 8 * 1024 * 1024:
        return False
    g = png_gray(data)
    if not g:
        return False
    w, h, rows = g
    if w * h > 4_000_000:
        return False
    for y in range(h):
        r = rows[y]
        for x in range(w):
            v = r[x]
            if (x + 1 < w and abs(v - r[x + 1]) > 24) or (y + 1 < h and abs(v - rows[y + 1][x]) > 24):
                return False
    return True


def make_handlers(a):
    # 시험용 예외 출처(가짜 서버) — 쉼표로 여러 개(7판: 가짜 허깅페이스 + 가짜 CDN). 실제 설정은 비어 있음
    allows = [x.strip() for x in (a.download_allow_origin or "").split(",") if x.strip()]
    allow_origins = {origin_of(urllib.parse.urlsplit(x)) for x in allows}
    allow_origin = origin_of(urllib.parse.urlsplit(allows[0])) if allows else None
    fetch = Fetcher(allows[0] if allows else "https://invalid.invalid/", 30)
    head_fetch = Fetcher(allows[0] if allows else "https://invalid.invalid/", 6)   # 카드용 크기 확인은 짧게
    sites = {"hf": (a.hf_base or "https://huggingface.co").rstrip("/"),
             "civitai": (a.civitai_base or "https://civitai.com").rstrip("/")}

    def read_keys() -> dict:
        """모델 사이트 열쇠(부를 때마다 파일에서). 없거나 깨졌으면 빈 값 — 열쇠 원문은 이 함수 밖으로 글로 나가지 않는다."""
        try:
            with open(a.keys_file, "r", encoding="utf-8") as f:
                o = json.load(f)
            return {k: str(o.get(k) or "") for k in ("hf", "civitai") if isinstance(o, dict)}
        except Exception:
            return {}
    size_hosts = {h.strip().lower() for h in (a.size_hosts or "").split(",") if h.strip()}
    max_bytes = int(float(a.max_download_gb) * 1024 ** 3)
    git_cmd = json.loads(a.git_json) if a.git_json else ["git"]
    comfy = Comfy(a.comfy_url, 30)
    shelf = Shelf(Comfy(a.comfy_url, 5), a.comfy_dir)
    find_fetch = Fetcher(allows[0] if allows else "https://invalid.invalid/", 9)      # 13판 찾기: 사이트 하나가 느려도 오래 붙잡히지 않게

    def check_url(url: str):
        try:
            u0 = urllib.parse.urlsplit(url.strip())
            if u0.scheme in ("http", "https") and origin_of(u0) in allow_origins and not (u0.username or u0.password):
                return u0, None
        except ValueError:
            raise Blocked("bad_url")
        u, pinned = fetch.check(url)
        org = origin_of(u)
        if u.scheme != "https" and org not in allow_origins:
            raise Blocked("https_only")
        return u, pinned

    def site_of(url: str):
        """(사이트 이름, 사이트 기준 주소 뒤 경로) — 허깅페이스·Civitai 가 아니면 ("", "")."""
        m = re.match(r"^(https?://[^/?#]+)(.*)$", url, re.I | re.S)      # 사이트 이름은 대소문자를 가리지 않는다
        if m:
            url = m.group(1).lower() + m.group(2)
        for k, b in sites.items():
            if url.startswith(b + "/"):
                return k, url[len(b) + 1:]
        if url.startswith("https://hf.co/") and sites["hf"] == "https://huggingface.co":
            return "hf", url[len("https://hf.co/"):]
        m = re.match(r"^https://(?:www\.)?civitai\.(?:com|red|green)/", url)      # 성인 등급 화면(civitai.red)도 같은 계정·같은 열쇠 — 받는 주소는 civitai.com 하나로
        if m:
            return "civitai", url[m.end():]
        return "", ""

    def resolve(args) -> dict:
        """모델 주소(또는 허깅페이스 저장소/파일 이름)를 실제 내려받기 주소로. 네트워크 안 씀."""
        raw = str(args.get("url") or "").strip()
        repo = str(args.get("repo") or "").strip().strip("/")
        fname = str(args.get("filename") or "").strip()
        if not raw and repo and fname:
            raw = repo + "/" + fname
        if not raw:
            raise base.ToolError("내려받을 주소가 비어 있습니다.", "주소 없음")
        if not re.match(r"^[a-z]+://", raw, re.I):
            # 「소유자/저장소/파일」 또는 「소유자/저장소/resolve/main/파일」 → 허깅페이스 주소
            if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/[^\s?#]+", raw):
                raise base.ToolError("모델 주소는 https 주소 또는 「소유자/저장소/파일 이름」 꼴이어야 합니다.", "주소 오류")
            raw = sites["hf"] + "/" + raw
        site, rest = site_of(raw)
        page, name = "", ""
        if site == "hf":
            path, _q, query = rest.partition("?")
            seg = [urllib.parse.unquote(x) for x in path.split("/") if x]
            if len(seg) < 3:
                raise base.ToolError("허깅페이스 주소에 파일 이름이 없습니다(소유자/저장소/파일).", "주소 오류")
            owner, rname = seg[0], seg[1]
            if seg[2] in ("resolve", "blob", "raw") and len(seg) >= 5:
                rev, fpath = seg[3], seg[4:]
            else:
                rev, fpath = "main", seg[2:]
            if any(x in ("", ".", "..") for x in fpath):
                raise base.ToolError("허깅페이스 주소의 파일 경로가 안전하지 않습니다.", "주소 오류")
            url = sites["hf"] + "/" + "/".join(urllib.parse.quote(x) for x in (owner, rname, "resolve", rev, *fpath))
            page = sites["hf"] + "/" + owner + "/" + rname
            name = fpath[-1]
            key = "hf:" + "/".join((owner.lower(), rname.lower(), rev, *fpath))   # 소유자·저장소 대소문자는 같은 주소
        elif site == "civitai":
            path, _q, query = rest.partition("?")
            qd = dict(urllib.parse.parse_qsl(query))
            m1 = re.fullmatch(r"api/download/models/(\d+)/?", path)
            m2 = re.fullmatch(r"models/(\d+)(?:/[^/]*)?/?", path)
            if m1:
                vid = m1.group(1)
                page = sites["civitai"] + "/models?modelVersionId=" + vid
            elif m2 and (qd.get("modelVersionId") or "").isdigit():
                vid = qd["modelVersionId"]
                page = sites["civitai"] + "/models/" + m2.group(1) + "?modelVersionId=" + vid
            else:
                raise base.ToolError("Civitai 는 내려받기 주소(api/download/models/번호)나 modelVersionId 가 붙은 모델 주소를 주세요.",
                                     "주소 오류")
            keep = {k: v for k, v in qd.items() if k in ("type", "format", "size", "fp")}
            url = sites["civitai"] + "/api/download/models/" + vid + ("?" + urllib.parse.urlencode(keep) if keep else "")
            key = "civitai:" + vid + ("?" + urllib.parse.urlencode(sorted(keep.items())) if keep else "")
        else:
            url = raw
            name = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
            key = "url:" + url.split("#", 1)[0]
        return {"url": url, "site": site, "page": page, "name": fname or name, "url_key": key[:400]}

    def auth_headers(site, site_origin, u):
        """열쇠는 그 사이트의 출처(처음 주소)에만. 다른 호스트(리다이렉트로 넘어간 CDN)에는 보내지 않는다."""
        if not site or origin_of(u) != site_origin:
            return {}, False
        k = read_keys().get(site) or ""
        if not k:
            return {}, False
        return {"Authorization": "Bearer " + k}, True

    def blocked_error(st, r, site, page, url_key, sent_key):
        body = b""
        try:
            body = r.read(8192)
        except Exception:
            pass
        code = (r.getheader("X-Error-Code") or "").lower()
        msg = (r.getheader("X-Error-Message") or "").lower()
        low = body.decode("utf-8", "replace").lower() + " " + msg
        gated = site == "hf" and ("gated" in code or "gated" in low or "restricted" in low or "authorized list" in low
                                  or "accept the conditions" in low)
        if gated:
            raise base.ToolError(f"동의가 필요한 모델입니다(상태 {st}) — 허깅페이스 모델 페이지에서 사용 동의 버튼을 한 번 눌러 주세요: {page}" +
                                 ("" if sent_key else " · 그다음 설정의 「모델 사이트 열쇠」에 본부장님 열쇠를 넣어 주세요."),
                                 "동의 필요", {"block": {"why": "gated", "status": st, "page": page, "url_key": url_key,
                                                        "site": site}})
        if site:
            why = "key_bad" if sent_key else "key_missing"
            line = (f"{SITE_LABEL[site]} 열쇠가 맞지 않습니다(상태 {st}) — 설정에서 다시 넣어 주세요." if sent_key
                    else f"{SITE_LABEL[site]} 열쇠가 없습니다(상태 {st}) — 설정에서 넣어 주세요.")
            raise base.ToolError(line,
                                 "열쇠 필요", {"block": {"why": why, "status": st, "page": page, "url_key": url_key,
                                                        "site": site}})
        raise base.ToolError(f"이 주소는 로그인이 필요해 받지 못했습니다(상태 {st}).", "로그인 필요",
                             {"block": {"why": "auth", "status": st, "page": page, "url_key": url_key, "site": ""}})

    def page_error(login, site, page, url_key, sent_key):
        """모델 대신 웹 화면이 왔을 때: 로그인 페이지면 열쇠 안내, 아니면 사실대로."""
        lb = SITE_LABEL.get(site)
        if not login:      # 점검·없는 페이지일 수 있어 열쇠 막힘으로 세지 않는다 — 그냥 다시 받을 수 있다
            return base.ToolError("받을 곳이 준 것은 모델 파일이 아닙니다(안내 페이지가 왔습니다). 잠시 뒤 다시 해 보시고, 계속 같으면 주소를 확인해 주세요.", "모델이 아닌 안내 페이지")
        if not lb:
            return base.ToolError("로그인 필요 — 모델 대신 로그인 페이지가 왔습니다.", "로그인 필요", {"block": {"why": "auth", "status": 200, "page": page, "url_key": url_key, "site": ""}})
        return base.ToolError(f"로그인 필요 — 모델 대신 {lb} 로그인 페이지가 왔습니다. " + (f"설정에 넣어 두신 {lb} 열쇠를 새것으로 바꿔 주세요." if sent_key else f"설정에 {lb} 열쇠를 넣으시면 받아 드립니다."),
                              "열쇠 필요", {"block": {"why": "key_bad" if sent_key else "key_missing", "status": 200, "page": page, "url_key": url_key, "site": site}})

    def disposition_name(r):
        cd = r.getheader("Content-Disposition") or ""
        m = re.search(r"filename\*=UTF-8''([^;]+)", cd, re.I) or re.search(r'filename="?([^";]+)"?', cd, re.I)
        return urllib.parse.unquote(m.group(1)).strip() if m else ""

    # ---------- 내려받기 ----------
    def safe_name(name):
        return bool(name) and NAME_RX.match(name) and not name.startswith(".") and ".." not in name and not RESERVED_RX.match(name) \
            and name.lower().endswith(MODEL_EXT)

    def model_target(args):
        src = resolve(args)
        url, name = src["url"], src["name"]
        kind = str(args.get("kind") or "").strip() or (guess_kind(name) if name else "checkpoints")
        if kind not in KINDS:
            raise base.ToolError("모델 종류가 맞지 않습니다(" + ", ".join(KINDS[:6]) + " 등).", "종류 오류")
        if name and not safe_name(name):
            raise base.ToolError("저장할 파일 이름이 안전하지 않거나 모델 파일이 아닙니다(" + " ".join(MODEL_EXT) + ").",
                                 "파일 이름 오류")
        if not name and src["site"] != "civitai":
            raise base.ToolError("주소에 파일 이름이 없습니다 — filename 을 넣어 주세요.", "파일 이름 오류")
        try:
            check_url(url)
        except Blocked:
            raise base.ToolError("내려받을 수 없는 주소입니다(https 만 · 이 컴퓨터·내부망 주소 안 됨).", "주소 거부")
        folder = os.path.join(a.comfy_dir, "models", kind)
        return dict(src, kind=kind, name=name, folder=folder, target=os.path.join(folder, name) if name else "")

    def head_size(url, site="", stop=None):
        cur = url
        site_origin = origin_of(urllib.parse.urlsplit(url))
        t0 = time.time()
        for _ in range(6):
            if time.time() - t0 > 5:      # 크기는 카드에 적는 참고값 — 느리면 「받기 시작하면 표시」로 두고 카드를 띄운다(미리 보기 상한 12초)
                return None
            u, pinned = check_url(cur)
            host = (u.hostname or "").lower()
            if not (host in size_hosts or any(host.endswith("." + h) for h in size_hosts) or origin_of(u) in allow_origins):
                return None
            conn = head_fetch._conn(u, pinned)
            try:
                path = (u.path or "/") + ("?" + u.query if u.query else "")
                hk, _sent = auth_headers(site, site_origin, u)
                conn.request("HEAD", path, headers=dict({"User-Agent": UA}, **hk))
                r = conn.getresponse()
                r.read(0)
                if stop is not None and site and origin_of(u) == site_origin and not (r.status in (401, 403) and stop.get("alt") and (r.getheader("X-Error-Code") or "").lower() != "gatedrepo") and r.status in (401, 403, 404, 410):      # 13판: 막힐 것을 카드 전에 안다
                    try:
                        if r.status in (404, 410):
                            raise base.ToolError("받을 곳에 그 파일이 없습니다. 주소를 다시 봐 주세요.", "", {"block": {"why": "gone"}})
                        blocked_error(r.status, r, site, stop.get("page") or "", "", _sent)
                    except base.ToolError as e:
                        stop.update(text=str(e), why=(e.extra.get("block") or {}).get("why") or "auth")
                    return None
                linked = r.getheader("X-Linked-Size")
                if linked and linked.isdigit():
                    return int(linked)
                if r.status in (301, 302, 303, 307, 308):
                    cur = urllib.parse.urljoin(cur, r.getheader("Location") or "")
                    continue
                cl = r.getheader("Content-Length")
                return int(cl) if r.status == 200 and cl and cl.isdigit() else None
            finally:
                conn.close()
        return None

    try:
        alt_conf = json.loads(a.alternates) if a.alternates else []
    except ValueError:
        alt_conf = []

    def alternates(url_key) -> list:
        """설정(tools.model_alternates)에 적어 둔 「다음 받는 곳」 — [{url, alternates:[주소 | {url, sha256}]}]. 열쇠는 보내지 않는다(공개된 곳만)."""
        out = []
        for it in alt_conf if isinstance(alt_conf, list) else []:
            try:
                if not isinstance(it, dict) or resolve({"url": it.get("url")})["url_key"] != url_key:
                    continue
            except base.ToolError:
                continue
            for x in (it.get("alternates") or [])[:5]:
                x = x if isinstance(x, dict) else {"url": x}
                try:
                    src = resolve({"url": x.get("url")})
                    check_url(src["url"])
                except (base.ToolError, Blocked):
                    continue
                out.append(dict(src, sha256=str(x.get("sha256") or ""), keyless=True))
        return out

    def download(m, ctx):
        """m = model_target 결과. 돌려줌 (받은 바이트, 걸린 초, 저장 경로). 끊기면 이어 받고, 2번 막히면 설정의 다음 받는 곳으로(model_fetch)."""
        if m["target"] and os.path.exists(m["target"]):
            raise base.ToolError("같은 이름의 모델이 이미 있습니다(덮어쓰지 않음).", "이미 있음")

        def connect(url):
            u, pinned = check_url(url)
            return u, fetch._conn(u, pinned)

        def headers(src, u):
            return ({}, False) if src.get("keyless") else auth_headers(src["site"], origin_of(urllib.parse.urlsplit(src["url"])), u)

        def denied(st, r, src, sent):
            try:
                blocked_error(st, r, src["site"], src["page"], src["url_key"], sent)
            except base.ToolError as e:
                return e, (e.extra.get("block") or {}).get("why") == "gated"

        def name_of(r):
            nm = disposition_name(r)
            return nm if safe_name(nm) else ""

        def public(src):
            """허깅페이스 저장소 정보(열쇠 없이)가 「동의 필요 없음」이라고 분명히 말하면 True, 동의 필요·비공개면 False, 못 물어봤거나 모르면 None."""
            if src["site"] != "hf":
                return None
            repo = src["page"][len(sites["hf"]) + 1:]
            try:
                u, conn = connect(sites["hf"] + "/api/models/" + repo)
                try:
                    conn.request("GET", u.path, headers={"User-Agent": UA})
                    q = conn.getresponse()
                    o = json.loads(q.read(2 << 20).decode("utf-8")) if q.status == 200 else {}
                    if not isinstance(o, dict) or "gated" not in o:
                        return None
                    return o["gated"] is False and not o.get("private")
                finally:
                    conn.close()
            except Exception:  # noqa
                return None
        def page(first, r, url, src, sent):
            if finder.CHILD_RX.search(urllib.parse.unquote(f"{disposition_name(r) or ''} {url}")):      # 넘겨받은 주소·사이트가 준 파일 이름까지(결정 33)
                return base.ToolError("미성년으로 표시된 모델이라 받지 않습니다.", "받지 않음")
            w = lora_info.page_of(first, url, r.getheader("Content-Type") or "")
            return page_error(w == "login", src["site"], src["page"], src["url_key"], sent) if w else None
        mf = model_fetch.ModelFetch(connect, Blocked, headers, denied, max_bytes, a.retry_wait, a.retry_tries,
                                    float(a.disk_margin_gb) * 1024 ** 3, a.download_timeout, name_of,
                                    lambda src, u: src["site"] == "hf" and origin_of(u) == origin_of(urllib.parse.urlsplit(src["url"])), public, page)
        if m.get("way") is not None:                 # 13판: 길을 나눠 해 볼 때는 한 길에서 오래 붙들고 있지 않는다(그 사이 받은 데까지는 남는다)
            mf.tries = min(mf.tries, 6)
        try:
            r = mf.run([m] + (alternates(m["url_key"]) if m.get("way") in (None, 2) else []), m["folder"], m["target"], ctx, quick=bool(m.get("quick")))
        except model_fetch.FetchStop as e:
            if e.code == "cancelled":
                raise Cancelled()
            summ = {"disk": "공간 부족", "too_big": "너무 큼", "addr": "주소 거부", "name": "파일 이름 오류", "exists": "이미 있음",
                    "http": "내려받기 실패", "broken": "연결 끊김", "hash": "지문 불일치", "file": "파일 쓰기 실패", "redirect": "주소 오류"}
            raise base.ToolError(e.msg, summ.get(e.code, "내려받기 실패"), {"http": e.extra.get("status")} if e.extra.get("status") else None)
        m["_got"] = r
        return r["bytes"], r["seconds"], r["target"]

    def lora_note(m, target) -> dict:
        """11판: 받은 LoRA 옆에 사이트가 알려 준 기반 모델·부름말을 적어 둔다(<이름>.chaseonu.json). 못 물어보면 그냥 넘어간다 — 받기는 이미 끝났다."""
        note = {"from": m["page"]}
        try:
            if m["site"] == "civitai":
                path = "/api/v1/model-versions/" + re.search(r"/download/models/(\d+)", m["url"]).group(1)
            elif m["site"] == "hf":
                path = "/api/models/" + m["page"][len(sites["hf"]) + 1:]
            else:
                path = ""
            if path:
                u, pinned = check_url(sites[m["site"]] + path)
                conn = head_fetch._conn(u, pinned)
                try:
                    hk, _sent = auth_headers(m["site"], origin_of(u), u)
                    conn.request("GET", u.path, headers=dict({"User-Agent": UA}, **hk))
                    r = conn.getresponse()
                    o = json.loads(r.read(2 << 20).decode("utf-8")) if r.status == 200 else {}
                finally:
                    conn.close()
                if isinstance(o, dict):
                    card = o.get("cardData") if isinstance(o.get("cardData"), dict) else {}
                    b = o.get("baseModel") or card.get("base_model") or ""
                    note["base"] = str(b[0] if isinstance(b, list) and b else b)[:120]
                    w = o.get("trainedWords") or card.get("instance_prompt") or []
                    note["words"] = [str(x)[:60] for x in (w if isinstance(w, list) else [w]) if str(x).strip()][:5]
        except Exception:  # noqa
            pass
        if note.get("base") or note.get("words"):
            try:
                with open(os.path.splitext(target)[0] + lora_info.NOTE_EXT, "x", encoding="utf-8") as f:
                    json.dump(note, f, ensure_ascii=False)
            except OSError:
                pass
        return lora_info.inspect(os.path.basename(target), target)

    # ---------- 13판 모델 찾기 ----------
    def site_get(site, path):
        """열쇠를 붙여 물었는데 열쇠 탓에 막히면(401·403) 열쇠 없이 한 번 더 — 틀린·막힌 열쇠가 누구나 보는 목록까지 막지 않게(결정 36). 그래도 안 되면 처음 답 그대로."""
        st, o = site_ask(site, path)
        if st in (401, 403) and read_keys().get(site) and not (isinstance(o, dict) and finder.about_scope(o.get("_said"))):
            s2, o2 = site_ask(site, path, key=False)
            if s2 == 200:
                if isinstance(o2, dict):
                    o2["_no_key"] = True
                return s2, o2
        return st, o

    bodies: dict = {}

    def seen_as(site, path, st, o, n) -> dict:
        """찾기 한 번의 기록: 보낸 주소(열쇠는 머리글로만 가서 주소에 없고, 있어도 가린다)와 받은 몸. 줄이 있으면 모델 이름 대신 칸 이름만."""
        size, head = bodies.pop((site, path), [0, ""])
        url = re.sub(r"(?i)([?&](?:token|key|api_?key|access_token)=)[^&]*", r"\1(가림)", sites[site] + path)
        first = (o.get("items") if isinstance(o, dict) else o) if n else None
        return {"url": url[:400], "bytes": size, **({"cols": sorted(map(str, first[0]))[:30] if isinstance(first[0], dict) else []} if n and first else {"head": re.sub(r"(?i)(bearer\s+|(?:api_?key|token)\W{1,4})[\w.-]{12,}", r"\1(가림)", head)})}

    def site_ask(site, path, key=True):
        """사이트 공개 API 한 번(GET). 열쇠는 그 사이트 출처에만. 옮겨 간 저장소(307)는 같은 출처 안에서만 따라간다. 돌려줌 (상태 | 0, 객체)."""
        cur = sites[site] + path
        home = origin_of(urllib.parse.urlsplit(sites[site]))
        try:
            for _ in range(3):
                u, pinned = check_url(cur)
                if origin_of(u) != home:
                    return 0, None
                conn = find_fetch._conn(u, pinned)
                try:
                    hk = auth_headers(site, home, u)[0] if key else {}
                    conn.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers=dict({"User-Agent": UA, "Accept": "application/json"}, **hk))
                    r = conn.getresponse()
                    if r.status in (301, 302, 303, 307, 308):
                        cur = urllib.parse.urljoin(cur, r.getheader("Location") or "")
                        continue
                    raw = r.read(24 << 20 if r.status == 200 else 4096).decode("utf-8", "replace")
                    bodies[(site, path)] = [len(raw), raw[:300]]      # 결정 38 ①(라): 0줄일 때 까닭을 가르게 몸 길이와 첫 300자
                    if r.status == 200:
                        return 200, json.loads(raw)
                    return r.status, {"_said": said_by(raw)}
                finally:
                    conn.close()
        except Exception:  # noqa — 끊김·시간 초과·JSON 아님
            pass
        return 0, None

    def said_by(raw) -> str:
        """사이트가 막으면서 한 말 그대로(짧게)."""
        try:
            o = json.loads(raw)
            for k in ("message", "error", "detail"):
                v = o.get(k) if isinstance(o, dict) else None
                v = v.get("message") if isinstance(v, dict) else v
                if isinstance(v, str) and v.strip():
                    return re.sub(r"\s+", " ", v).strip()[:160]
        except ValueError:
            pass
        return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", raw)).strip()[:160]

    def check(args) -> dict:
        """받기 전 점검(덧붙임 ⑨): 이름·이미 있음 → 주소 열림·열쇠·동의 → 형식 → 크기 → 디스크 → LoRA 계열. 아무것도 저장하지 않는다.
        돌려줌 {ok, why, text, …}. 계열을 모르거나 크기를 안 알려 주는 것은 막지 않고 사실대로 적는다."""
        try:
            m = model_target(args)
        except base.ToolError as e:
            return {"ok": False, "why": "bad", "text": str(e)}
        hint = args.get("_pick") if isinstance(args.get("_pick"), dict) else {}
        out = {"ok": True, "why": "", "text": "", "size": hint.get("size"), "kind": m["kind"], "page": m["page"], "site": m["site"], "base": str(hint.get("base") or ""), "notes": []}
        stop = lambda why, text, **kw: dict(out, ok=False, why=why, text=text, **kw)      # noqa: E731
        if m["target"] and os.path.exists(m["target"]):
            return stop("have", "이미 받아 두었습니다.", target=m["target"])
        if moved_to(m):
            return stop("have", "이미 받아 두었습니다.", target=moved_to(m))
        home = origin_of(urllib.parse.urlsplit(m["url"]))

        def conn_to(url):
            u, pinned = check_url(url)
            return u, find_fetch._conn(u, pinned)

        def heads(u):
            hk, sent = auth_headers(m["site"], home, u)
            return dict({"User-Agent": UA}, **hk), sent
        try:
            p = model_check.probe(conn_to, heads, m["url"], m["name"])
        except model_check.Hop as e:
            if e.hop:                                    # 사이트는 열어 줬는데 넘겨받은 파일 주소가 막음 — 열쇠 문제가 아니다
                return stop("net", f"받을 곳이 파일을 내주지 않습니다(상태 {e.status}).")
            try:
                blocked_error(e.status, e.resp, m["site"], m["page"], m["url_key"], e.sent)
            except base.ToolError as x:
                why = (x.extra.get("block") or {}).get("why") or "auth"
                if why != "gated" and alternates(m["url_key"]):      # 설정에 적힌 공개 사본이 있다 — 받을 때 model_fetch 가 동의 필요 없음을 확인하고 넘어간다
                    return dict(out, notes=["원래 주소가 막혀 있어 설정에 적힌 다른 주소에서 받습니다"], free=model_fetch.free_bytes(m["folder"]))
                lb = SITE_LABEL.get(m["site"], "그 사이트")
                return stop(why, {"gated": "배포자 동의가 필요한 모델입니다.", "key_missing": f"로그인이 필요한 모델이라 {lb} 열쇠가 필요합니다.", "key_bad": f"저장된 {lb} 열쇠가 맞지 않습니다."}.get(why, "로그인이 필요한 주소입니다."))
        except Blocked:
            return stop("bad", "내려받을 수 없는 주소로 넘겨 받지 않습니다.")
        except Exception:  # noqa — 끊김·시간 초과
            return stop("net", "받을 곳이 대답하지 않습니다.")
        if p["status"] in (404, 410):
            return stop("gone", "받을 곳에 그 파일이 없습니다.")
        if p["status"] not in (200, 206):
            return stop("net", f"받을 곳이 파일을 내주지 않습니다(상태 {p['status']}).")
        name = m["name"].lower()
        if p["form"] == "page":
            e = page_error(p.get("login"), m["site"], m["page"], m["url_key"], p.get("sent"))
            return stop(((e.extra or {}).get("block") or {}).get("why") or "form", str(e))
        if name.endswith((".safetensors", ".sft")) and p["form"] != "safetensors" or name.endswith(".gguf") and p["form"] != "gguf":
            return stop("form", "그 주소에 있는 것은 모델 파일이 아닙니다(이름과 속이 다릅니다).")
        size = p["size"] or hint.get("size")
        out["size"] = size
        kind = model_check.folder(m["kind"], p["head"])
        if kind != m["kind"]:
            out["kind"] = kind
            if m["name"] and os.path.exists(os.path.join(a.comfy_dir, "models", kind, m["name"])):
                return stop("have", "이미 받아 두었습니다.", target=os.path.join(a.comfy_dir, "models", kind, m["name"]))
        if p["head"]:
            fam = lora_info.family_of_keys(p["head"])
            if fam:
                out["base"] = fam
        if size and size > max_bytes:
            return stop("too_big", f"파일이 {human(size)} 라 한 번에 받는 한도({human(max_bytes)})를 넘습니다.")
        free = model_fetch.free_bytes(m["folder"])
        out["part"] = min(size or 0, model_fetch.part_bytes(m["folder"], m["url_key"]))
        need = (size or 0) - out["part"] + int(float(a.disk_margin_gb) * 1024 ** 3)
        out["free"], out["margin"] = free, int(float(a.disk_margin_gb) * 1024 ** 3)
        if size and need > free:
            return stop("disk", f"{human(need - free)} 를 비워야 받을 수 있습니다(파일 {human(size)}, 남은 공간 {human(free)}).", short=need - free)
        if not size:
            out["notes"].append("받을 곳이 크기를 알려 주지 않아 공간은 미리 확인하지 못했습니다")
        if child_marked(m):                                          # 카드를 누르신 뒤에야 안 된다고 하지 않게 먼저 본다
            return stop("minor", "미성년으로 표시된 모델이라 받지 않습니다.")
        if m.get("unsure"):                                          # 결정 33: 못 읽어도 받는다. 사실만 적는다
            out["notes"].append(UNSURE)
        have = families() + [str(x) for x in args.get("_also") or []]
        out["fits"] = finder.fit_all(out["base"] or lora_info.UNKNOWN, have)
        out["have"] = have
        if kind == "loras" and out["fits"] is False and args.get("_force") is not True:
            return stop("unfit", f"{out['base'].replace(' 계열', '')} 그림 모델이 있어야 쓰는 LoRA입니다. 지금은 {', '.join(have)}만 있어 이것만 받아도 쓸 수 없습니다.")
        if out["fits"] is None:
            out["notes"].append("어느 모델용인지는 모릅니다" if kind == "loras" else "모델 계열은 모릅니다")
        elif out["fits"] is False:
            out["notes"].append("깔린 것과 다른 계열의 새 모델입니다" if kind != "loras" else "지금 깔린 모델에는 맞지 않습니다")
        return out

    def families() -> list:
        """지금 이 PC 에 깔린 그림·영상 모델의 계열(이름으로, 모르면 파일 머리로)."""
        out = []
        for folder in ("diffusion_models", "checkpoints", "unet"):
            for n in shelf.model_list(folder)[:60]:
                p = shelf.model_file(folder, n)
                fam = lora_info.family_of_text(re.split(r"[\\/]", n)[-1]) or (lora_info.inspect(n, p)["base"] if p else "")
                if fam and fam != lora_info.UNKNOWN and fam not in out:
                    out.append(fam)
        return out

    def model_find(args, ctx):
        q = str(args.get("query") or "").strip()
        if not finder.clean_query(q):
            raise base.ToolError("찾을 모델 이름을 query 에 적어 주세요(영어가 잘 찾힙니다).", "찾는 말 없음")
        have, keys = families(), read_keys()
        res = finder.search(q, args.get("kind"), have, site_get, sites, {k: bool(v) for k, v in keys.items()}, scope=str(a.civitai_nsfw or ""), seen_as=seen_as,
                            drop=(lambda r: r["url"] in args["_skip"] or bool(r["filename"]) and safe_name(r["filename"]) and os.path.isfile(os.path.join(a.comfy_dir, "models", r["folder"], r["filename"]))) if isinstance(args.get("_skip"), list) else None)
        for r in res["rows"]:                       # 주소 지문 = 받을 때 쓰는 주소 열쇠의 지문 · 받을 폴더의 남은 공간과 이미 있는지
            m = resolve({"url": r["url"]})
            r["print"] = model_fetch.key_hash(m["url_key"])[:8]
            r["smaller"] = [x for x in r.get("smaller") or [] if safe_name(x["filename"])]
            if not safe_name(r["filename"]):            # 그대로는 저장할 수 없는 이름 — 받을 때 묻지 않게 여기서 안전한 이름을 정해 둔다
                r["filename"] = f"{r['site']}_{r['print']}{r['ext']}"
                r["notes"].append(f"파일 이름은 {r['filename']} 로 저장합니다")
            d = os.path.join(a.comfy_dir, "models", r["folder"])
            r["have"] = bool(r["filename"]) and os.path.isfile(os.path.join(d, r["filename"]))
            if r["have"]:
                r["notes"].insert(0, "이미 받아 두었습니다")
            short = max(0, r["size"] - min(r["size"], model_fetch.part_bytes(d, m["url_key"])) + int(float(a.disk_margin_gb) * 1024 ** 3) - model_fetch.free_bytes(d)) if r["size"] else 0
            if short and not r["have"]:
                r["notes"].append(f"디스크 {human(short)} 모자람")
        n = len(res["rows"])
        down = [finder.SITE_LABEL[s] for s in res["down"]]
        if not n and len(down) + len(res["blocked"]) == 2:
            line = "모델 사이트 두 곳이 모두 대답하지 않았습니다. 잠시 뒤 다시 찾아 주세요." if not any("너무 자주" in x for x in res["down_text"]) else ". ".join(res["down_text"]).replace(". 잠시 뒤 다시 찾아 주세요", "") + ". 잠시 뒤 다시 찾아 주세요."
        elif not n and (down or res["blocked"]):
            why_ = [f"{finder.SITE_LABEL[s]} " + ("가 계정 설정이나 정책 때문에 보여 주지 않아" if finder.about_scope(res["said"].get(s)) else "열쇠가 맞지 않아" if keys.get(s) else "열쇠가 없어") for s in res["blocked"]] + [f"{x} 가 지금 제대로 대답하지 않아" for x in down]
            line = " · ".join(why_) + f" 「{res['query']}」 을 다 찾지 못했습니다."
        elif res.get("child"):
            line = "미성년과 관련된 이름이라 찾지 않았습니다."
        elif not n:
            line = f"「{res['query']}」 로는 찾은 모델이 없습니다. 영어 이름이나 더 짧은 말로 다시 찾아 주세요."
        else:
            line = ""
        res.update(scope=str(a.civitai_nsfw or ""), have=have, down=down, key_bad=[s for s in ("civitai", "hf") if keys.get(s) and (s in res["blocked"] or any(x["site"] == s and x.get("no_key") for x in res["trace"]))], line=line,
                   summary=f"후보 {n}개" if n else "찾은 것 없음", external_text=True)
        return {"text": finder.table_text(res, have) if n else line, "structured": res}

    moved_file = os.path.join(a.comfy_dir, "models", ".chaseonu_moved.json")      # 주소 지문 → 옮겨 둔 자리(같은 것을 또 받지 않게)

    def moved_to(m) -> str:
        try:
            with open(moved_file, encoding="utf-8") as f:
                p = os.path.join(a.comfy_dir, "models", *json.load(f)[model_fetch.key_hash(m["url_key"])])
            return p if os.path.isfile(p) else ""
        except (OSError, ValueError, KeyError, TypeError):
            return ""

    def note_moved(m, folder, name):
        try:
            with open(moved_file, encoding="utf-8") as f:
                o = json.load(f)
        except (OSError, ValueError):
            o = {}
        o = o if isinstance(o, dict) else {}
        o[model_fetch.key_hash(m["url_key"])] = [folder, name]
        try:
            with open(moved_file + ".tmp", "w", encoding="utf-8") as f:
                json.dump(o, f, ensure_ascii=False)
            os.replace(moved_file + ".tmp", moved_file)
        except OSError:
            pass

    UNSURE = "미성년 표시는 확인하지 못했습니다"

    def hf_tagged(page) -> bool:
        """허깅페이스 저장소의 이름·태그에 아동 낱말이 있나. 못 읽으면 아니라고 본다(막지 않는다)."""
        seg = [x for x in urllib.parse.unquote(site_of(str(page or ""))[1]).split("?")[0].split("/") if x][:2]
        if len(seg) != 2 or not all(re.fullmatch(r"[A-Za-z0-9._-]+", x) for x in seg):
            return False
        st, o = site_get("hf", "/api/models/" + "/".join(seg))
        o = o if st == 200 and isinstance(o, dict) else {}
        tags = o.get("tags") if isinstance(o.get("tags"), list) else []
        return bool(finder.CHILD_RX.search(" ".join(map(str, seg + tags))))

    def child_marked(m) -> bool:
        """찾기 표의 미성년 거르개(model_find)를 주소로 바로 받는 길에도 똑같이. 보는 것은 정해진 아동 낱말(CHILD_RX)과 사이트의 미성년 표시뿐.
        표시를 못 읽었거나 표시가 없는 사이트면 m["unsure"] — 막지 않는다(결정 33)."""
        m["unsure"] = True
        txt, o = " ".join(str(m.get(k) or "") for k in ("name", "page", "url")), None
        if m["site"] == "hf" and hf_tagged(m["page"]):               # 결정 33 ④: 주소로 바로 받을 때도 저장소의 태그를 본다
            return True
        if m["site"] == "civitai":
            st, o = site_get("civitai", "/api/v1/model-versions/" + re.search(r"/download/models/(\d+)", m["url"]).group(1))
            o = o if st == 200 and isinstance(o, dict) else {}
            md = o.get("model") if isinstance(o.get("model"), dict) else {}
            if finder.minor(o) or finder.minor(md):
                return True
            words = [o.get("name"), md.get("name"), *(o.get("trainedWords") or []), *(f.get("name") for f in o.get("files") or [] if isinstance(f, dict))]
            mid = str(o.get("modelId") or "")
            st, it = site_get("civitai", "/api/v1/models/" + mid) if mid.isdigit() else (0, None)      # 표시와 태그는 버전이 아니라 모델에 있다
            m["unsure"] = st != 200 or not isinstance(it, dict) or it.get("minor") is None      # 답은 왔는데 표시 칸이 없는 것도 못 읽은 것
            if not m["unsure"]:
                if finder.minor(it):
                    return True
                words += [it.get("name"), *(it.get("tags") or [])]
            txt += " " + " ".join(str(x) for x in words)
        return bool(finder.CHILD_RX.search(urllib.parse.unquote(txt)))

    def settle_folder(m, target) -> tuple:
        """받은 파일의 머리를 읽어 맞는 폴더로(이름·크기·두뇌가 고른 종류보다 파일 속이 먼저). 돌려줌 (경로, 알릴 말)."""
        if not target.lower().endswith((".safetensors", ".sft")):
            return target, ""
        head = lora_info.read_header(target)
        if not head:
            return target, " · 받은 파일의 머리글을 읽지 못했습니다(모델 파일이 아닐 수 있습니다)"
        want = model_check.folder(m["kind"], head)
        if want == m["kind"]:
            return target, ""
        new = os.path.join(a.comfy_dir, "models", want, os.path.basename(target))
        try:
            os.makedirs(os.path.dirname(new), exist_ok=True)
            model_fetch.rename_new(target, new)
        except OSError:
            return target, f" · {want} 폴더에 두어야 하는 파일인데 옮기지 못했습니다"
        m["kind"] = want
        if not lora_info.folder_of(head):
            return new, f" · 처음 보는 모양이라 {want} 폴더에 두었습니다"
        what = {"embeddings": "임베딩이라", "checkpoints": "한 파일로 된 모델이라", "diffusion_models": "본체만 든 모델이라", "loras": "LoRA라", "vae": "VAE라", "controlnet": "ControlNet이라", "text_encoders": "글 인코더라"}[want]
        return new, f" · 열어 보니 {what} {want} 폴더에 두었습니다"

    def engine_sees(kind, name):
        """받은 뒤 그림 엔진에 목록을 다시 묻는다(ComfyUI 는 물을 때 폴더를 다시 읽는다). True 보임 · False 안 보임 · None 엔진이 꺼져 있거나 모름."""
        try:
            st, raw = Comfy(a.comfy_url, 5).req("GET", "/models/" + kind)
            o = json.loads(raw.decode("utf-8")) if st == 200 else None
            return any(re.split(r"[\\/]", str(x))[-1] == name for x in o) if isinstance(o, list) else None
        except Exception:  # noqa
            return None

    # ---------- 워크플로 ----------
    def workflow_target(args):
        wf = args.get("workflow")
        if isinstance(wf, str):
            try:
                wf = json.loads(wf)
            except Exception:
                raise base.ToolError("워크플로가 JSON 이 아닙니다.", "JSON 오류")
        if not isinstance(wf, dict) or not wf:
            raise base.ToolError("워크플로가 비어 있거나 JSON 객체가 아닙니다.", "JSON 오류")
        data = json.dumps(wf, ensure_ascii=False, indent=2).encode("utf-8")
        if len(data) > 2 * 1024 * 1024:
            raise base.ToolError("워크플로가 너무 큽니다(2MB 까지).", "너무 큼")
        if args.get("for_edit") is True:
            return a.edit_workflow, data, wf
        name = str(args.get("name") or "").strip()
        if not WF_NAME_RX.match(name):
            raise base.ToolError("워크플로 이름은 글자·숫자·_ - 공백 60자까지입니다.", "이름 오류")
        return os.path.join(a.workflows_dir, name + ".json"), data, wf

    # ---------- 커스텀 노드 ----------
    def node_target(args):
        url = str(args.get("git_url") or "").strip()
        if not GIT_RX.match(url) or ".." in url:
            raise base.ToolError("git 주소는 https://호스트/소유자/저장소 모양만 받습니다.", "주소 오류")
        try:
            check_url(url)
        except Blocked:
            raise base.ToolError("설치할 수 없는 주소입니다(이 컴퓨터·내부망 주소 안 됨).", "주소 거부")
        repo = url.rstrip("/").rsplit("/", 1)[-1]
        if repo.endswith(".git"):
            repo = repo[:-4]
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", repo) or repo.startswith("."):
            raise base.ToolError("저장소 이름이 안전하지 않습니다.", "이름 오류")
        return url, os.path.join(a.comfy_dir, "custom_nodes", repo)

    def git_clone(url, target, ctx):
        if os.path.exists(target):
            raise base.ToolError("같은 이름의 커스텀 노드 폴더가 이미 있습니다.", "이미 있음")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        kw = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        t0 = time.time()
        try:
            proc = subprocess.Popen(git_cmd + ["clone", "--depth", "1", "--", url, target], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        except OSError:
            raise base.ToolError("git 을 띄우지 못했습니다(git 설치 확인).", "git 없음")
        while proc.poll() is None:
            if ctx.cancelled.is_set():
                kill_tree(proc)
                raise base.ToolError("본부장님이 중단했습니다.", "중단함")
            if time.time() - t0 > 600:
                kill_tree(proc)
                raise base.ToolError("설치 시간 상한(10분)에 닿아 멈췄습니다.", "시간 상한")
            ctx.progress(int(time.time() - t0), 600, "받는 중")
            time.sleep(0.2)
        out = (proc.stdout.read() or b"")[:4000].decode("utf-8", "replace")
        if proc.returncode != 0:
            raise base.ToolError("git clone 이 실패했습니다(종료 코드 " + str(proc.returncode) + ").\n" + out, "설치 실패")
        return round(time.time() - t0, 1), out

    # ---------- 12판 영상 모델 묶음 받기(video_models.json 의 고정된 판·지문 그대로) ----------
    def video_rows(args) -> tuple:
        """(고른 묶음들, [{이름, 폴더, 크기, 저장 자리, 상태}]) — 이미 있는 것은 건너뛴다. 크기가 다르면 덮지 않고 알린다."""
        sets = video_flow.norm_sets(args.get("sets"))
        if not sets:
            raise base.ToolError("어느 묶음인지 sets 에 적어 주세요(best 화질용 · fast 빠른 시험용 · finish 마무리).", "묶음 없음")
        rows = []
        for s_ in sets:
            for m in video_flow.set_files(s_):
                name = video_flow.base_name(m["path"])
                t = os.path.join(a.comfy_dir, "models", m["folder"], name)
                there = os.path.getsize(t) if os.path.isfile(t) else None
                part = 0
                if there is None and os.path.isfile(t + ".part"):
                    part = min(os.path.getsize(t + ".part"), m["bytes"])
                rows.append(dict(m, name=name, target=t, part=part, state="have" if there == m["bytes"] else "other" if there is not None else "get"))
        return sets, rows

    def video_models(args, ctx, plan):
        sets, rows = video_rows(args)
        todo = [r for r in rows if r["state"] == "get"]
        need = sum(r["bytes"] - r["part"] for r in todo)
        root = os.path.join(a.comfy_dir, "models")
        free = model_fetch.free_bytes(root)
        short = max(0, need + int(float(a.disk_margin_gb) * 1024 ** 3) - free)
        other = [r["name"] for r in rows if r["state"] == "other"]
        if plan:
            choices, keep = [], [x for x in sets if x == "finish"]      # 두 묶음이 다 없으면 카드에서 고르게: 빠른 시험용 · 화질용 · 둘 다
            for pick in (["fast"], ["best"], ["fast", "best"]) if set(sets) != {"finish"} else ():
                rs = video_rows({"sets": pick + keep})[1]
                n = sum(r["bytes"] - r["part"] for r in rs if r["state"] == "get")
                choices.append({"sets": ",".join(video_flow.norm_sets(pick + keep)), "pick": pick, "need": n, "short": max(0, n + int(float(a.disk_margin_gb) * 1024 ** 3) - free)})
            if not all(c["need"] for c in choices[:2]) or any(r["state"] == "other" for r in video_rows({"sets": ["fast", "best"]})[1]):
                choices = []
            return {"text": "미리 보기", "structured": {
                "action": "download_video_models", "sets": sets, "labels": [video_flow.models()["sets"][x] for x in sets], "folder": root, "need": need, "free": free, "disk_short": short, "choices": choices,
                "files": [{k: r[k] for k in ("name", "folder", "bytes", "set", "state", "part")} for r in rows], "other": other, "exists": not todo and not other, "target": root}}
        if other:
            raise base.ToolError("같은 이름인데 크기가 다른 파일이 있어 덮지 않고 멈췄습니다: " + ", ".join(other) + " — 파일 이름을 바꿔 두시면 새로 받습니다.", "크기가 다른 파일")
        if short:
            raise base.ToolError(f"디스크가 모자라 받지 않았습니다. {-(-short // 1024 ** 3)}GB 더 비우시면 됩니다(받을 것 {human(need)}, 남은 공간 {human(free)}). 비우신 뒤 다시 말씀해 주세요.", f"{-(-short // 1024 ** 3)}GB 더 비우시면 됩니다")
        t0, done, got, total = time.time(), 0, [], sum(r["bytes"] for r in todo)

        class Part:                                     # 파일마다의 진행을 묶음 전체 몫으로
            cancelled = ctx.cancelled

            @staticmethod
            def progress(n, tot=None, message="", **x):
                left = {"eta": int((total - done - (n or 0)) / x["speed"])} if x.get("speed", 0) > 1 else {}
                ctx.progress(done + (n or 0), total, f"{i}/{len(todo)} {message}", **dict({k: v for k, v in x.items() if k != "eta"}, **left))
        for i, r in enumerate(todo, 1):
            m = model_target({"url": f"{sites['hf']}/{r['repo']}/resolve/{r['revision']}/{r['path']}", "kind": r["folder"], "filename": r["name"]})
            m["sha256"] = r["sha256"]
            n, _secs, _t = download(m, Part)
            if n != r["bytes"]:                         # 지문까지 맞으면 있을 수 없는 일이지만 표와 다르면 사실대로
                raise base.ToolError(f"{r['name']} 의 크기가 표와 다릅니다({n:,} ≠ {r['bytes']:,}).", "크기 불일치")
            got.append(r["name"])
            done += r["bytes"]
        skip = len(rows) - len(todo)
        secs = round(time.time() - t0, 1)
        return {"text": f"영상 모델 {len(got)}개를 받았습니다({human(total)}, {secs}초 · 지문 모두 확인함" + (f" · 이미 있던 {skip}개는 건너뜀" if skip else "") + ").\n" +
                        "\n".join("· " + x for x in got),
                "structured": {"summary": f"다 받음 · {human(total)}", "target": root, "bytes": total, "seconds": secs, "kind": f"영상 모델 {len(got)}개", "size_text": human(total),
                               "files": got, "sets": sets}}

    def comfy_setup(args, ctx):
        action = str(args.get("action") or "").strip()
        plan = args.get("_plan") is True
        if action == "download_video_models":
            return video_models(args, ctx, plan)
        if action == "download_model" and args.get("_check") is True:
            c = check(args)
            return {"text": c["text"] or "받을 수 있습니다.", "structured": c}
        if action == "download_model" and re.fullmatch(r"[0-9a-f]{64}", str(args.get("_sha") or "")):      # 결정 35: 명령으로 들어온 파일의 지문 → 사이트의 미성년 표시·이름·태그
            st, o = site_get("civitai", "/api/v1/model-versions/by-hash/" + str(args["_sha"]))
            if st != 200 or not isinstance(o, dict) or not str(o.get("id") or "").isdigit():
                return {"text": "", "structured": {"child": False, "unsure": True, "asked": st == 404}}      # 404 = 물었고, 사이트가 모르는 파일
            m = resolve({"url": f"{sites['civitai']}/api/download/models/{o['id']}"})
            return {"text": "", "structured": {"child": child_marked(m), "unsure": bool(m.get("unsure")), "asked": True}}
        if action == "download_model" and args.get("_child") is True:      # 결정 33: 크롬 손이 모델 파일을 받기 전에 묻는 것
            site_, rest_ = site_of(str(args.get("url") or ""))
            if site_ == "hf" and len([x for x in rest_.split("?")[0].split("/") if x]) < 3:      # 저장소 통째(git clone 등)
                return {"text": "", "structured": {"child": hf_tagged(str(args["url"])), "unsure": True}}
            page_ = re.search(r"/models/(\d+)", site_of(str(args.get("url") or ""))[1] and "/" + site_of(str(args.get("url") or ""))[1])
            if page_ and "modelVersionId=" not in str(args["url"]) and "/api/" not in str(args["url"]):      # 버전 번호가 없는 모델 화면: 모델의 표시·이름·태그로
                st, it = site_get("civitai", "/api/v1/models/" + page_.group(1))
                it = it if st == 200 and isinstance(it, dict) else {}
                return {"text": "", "structured": {"child": finder.minor(it) or bool(finder.CHILD_RX.search(" ".join(map(str, [it.get("name"), *(it.get("tags") or [])])))), "unsure": it.get("minor") is None}}
            m = resolve(args)
            return {"text": "", "structured": {"child": child_marked(m), "unsure": bool(m.get("unsure"))}}
        if action == "download_model" and isinstance(args.get("_seen"), list):
            return {"text": "", "structured": {"seen": engine_sees(str(args["_seen"][0]), str(args["_seen"][1]))}}
        if action == "download_model":
            m = model_target(args)
            if isinstance(args.get("_way"), int):
                m["way"] = args["_way"]
            hint = args.get("_pick") if isinstance(args.get("_pick"), dict) else {}      # 13판: 찾기 표에서 고르신 것(앱만 넣는 칸)
            if re.fullmatch(r"[0-9a-f]{64}", str(hint.get("sha256") or "")):
                m["sha256"] = hint["sha256"]
            if plan:
                keys = read_keys()
                blocked = m["url_key"] in [str(x) for x in (args.get("_blocked") or [])]
                size, stopped = None, {"page": m["page"], "alt": bool(alternates(m["url_key"]))}
                if not blocked:      # 같은 주소가 2번 막힌 것이면 크기 확인 요청도 보내지 않는다
                    try:
                        size = head_size(m["url"], m["site"], stopped)
                    except Exception:
                        size = None
                    if size is None and isinstance(hint.get("size"), int) and hint["size"] > 0:
                        size = hint["size"]
                if size and size > max_bytes and not stopped.get("why"):
                    stopped.update(why="too_big", text=f"파일이 {human(size)} 라 한 번에 받는 한도({human(max_bytes)})를 넘습니다. 설정의 comfy_max_download_gb 를 올리시면 받을 수 있습니다.")
                return {"text": "미리 보기", "structured": {
                    # 7판 r1: 이름을 아직 모르면(Civitai) 주소 끝 이름을 보인다 — 받을 때 사이트가 준 이름으로 저장
                    "action": action, "url": m["url"], "kind": m["kind"],
                    "filename": m["name"] or urllib.parse.unquote(urllib.parse.urlsplit(m["url"]).path.rstrip("/").rsplit("/", 1)[-1]),
                    "name_known": bool(m["name"]),
                    "stop": stopped if stopped.get("why") else None,
                    "disk_short": max(0, size - min(size, model_fetch.part_bytes(m["folder"], m["url_key"])) + int(float(a.disk_margin_gb) * 1024 ** 3) - model_fetch.free_bytes(m["folder"])) if size else 0,
                    "target": m["target"] or m["folder"],
                    "folder": m["folder"], "exists": bool(m["target"]) and os.path.exists(m["target"]), "size": size,
                    "site": m["site"], "page": m["page"], "url_key": m["url_key"], "blocked": blocked,
                    "key_set": bool(keys.get(m["site"])) if m["site"] else False,
                    "key_mask": mask_key(keys.get(m["site"])) if m["site"] else ""}}
            if ctx.cancelled.is_set():
                raise Cancelled()
            if moved_to(m):
                raise base.ToolError("이미 받아 둔 파일입니다: " + moved_to(m), "이미 있음")
            if child_marked(m):
                raise base.ToolError("미성년으로 표시된 모델이라 받지 않습니다.", "받지 않음")
            n, secs, target = download(m, ctx)
            g = m.get("_got") or {}
            how = (" · 첫 주소가 막혀 다음 받는 곳에서 받음" if g.get("switched") else "") + \
                (f" · {g['resumed']}번 이어 받음" if g.get("resumed") else "") + (" · 지문 확인함" if g.get("sha256") else "") + \
                (" · 받는 곳이 크기를 알려 주지 않아 크기를 확인하지 못했습니다" if g.get("unsized") else "")
            target, moved = settle_folder(m, target)
            how += moved + (f" · {UNSURE}" if m.get("unsure") else "")
            note_moved(m, m["kind"], os.path.basename(target))      # 옮겼든 처음부터 제자리든 적어 둔다 — 다음에 종류를 다르게 말해도 또 받지 않게
            fam = {}
            seen = engine_sees(m["kind"], os.path.basename(target))
            how += {True: " · 그림 엔진 목록에 보입니다", False: " · 그림 엔진 목록에는 아직 안 보입니다", None: ""}[seen]
            if m["kind"] == "loras":
                li = lora_note(m, target)
                fam = {"base": li["base"], "fits": finder.fit_all(li["base"], families())}
                how += f" · 기반 모델 {li['base']}" + (" · 부름말 " + ", ".join(li["words"]) if li["words"] else "")
            elif m["kind"] in ("checkpoints", "diffusion_models", "unet"):
                b_ = lora_info.inspect(os.path.basename(target), target)["base"]
                if b_ != lora_info.UNKNOWN:
                    fam, how = {"base": b_}, how + f" · {b_.replace(' 계열', '')} 그림 모델" * (b_ not in ("Wan", "LTX"))
            return {"text": f"모델을 받았습니다: {target} ({human(n)}, {secs}초{how})",
                    "structured": {"summary": f"다 받음 · {human(n)}", "target": target, "bytes": n, "seconds": secs,
                                   "kind": m["kind"], "size_text": human(n), "url_key": m["url_key"], "listed": seen, **fam}}
        if action == "save_workflow":
            target, data, wf = workflow_target(args)
            if plan:
                return {"text": "미리 보기", "structured": {
                    "action": action, "target": target, "exists": os.path.exists(target), "bytes": len(data),
                    "nodes": len(wf), "for_edit": args.get("for_edit") is True,
                    "preview": data[:1200].decode("utf-8", "ignore")}}
            os.makedirs(os.path.dirname(target), exist_ok=True)
            tmp = target + ".cs-" + secrets.token_hex(4) + ".tmp"
            try:
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, target)
                if args.get("for_edit") is True and os.path.isfile(target + ".auto"):
                    os.remove(target + ".auto")   # 7판: 직접 저장한 틀은 앱이 다시 바꿔 끼우지 않게 「앱이 만든 틀」 표시를 뗀다
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
            return {"text": f"워크플로를 저장했습니다: {target}",
                    "structured": {"summary": "워크플로 저장함", "target": target, "bytes": len(data)}}
        if action == "install_node":
            url, target = node_target(args)
            if plan:
                return {"text": "미리 보기", "structured": {"action": action, "git_url": url, "target": target,
                                                       "exists": os.path.exists(target)}}
            secs, out = git_clone(url, target, ctx)
            return {"text": f"커스텀 노드를 깔았습니다: {target} ({secs}초)\n{out}".strip(),
                    "structured": {"summary": "노드 설치함", "target": target, "seconds": secs}}
        raise base.ToolError("action 은 download_model · download_video_models · save_workflow · install_node 중 하나입니다.", "action 오류")

    # ---------- 고치는 그림 ----------
    def fill(obj, prompt, image, strength):
        if isinstance(obj, dict):
            return {k: fill(v, prompt, image, strength) for k, v in obj.items()}
        if isinstance(obj, list):
            return [fill(v, prompt, image, strength) for v in obj]
        if isinstance(obj, str):
            if obj == "{{SEED}}":
                return secrets.randbelow(2 ** 31)
            if obj == "{{STRENGTH}}":
                return strength
            if obj == "{{IMAGE}}":
                return image
            return obj.replace("{{PROMPT}}", prompt)
        return obj

    def upload(path):
        with open(path, "rb") as f:
            data = f.read()
        ext = sniff_ext(data)
        if not ext:
            raise base.ToolError("사진 파일이 그림이 아닙니다.", "사진 오류")
        boundary = "----cs" + uuid.uuid4().hex
        fname = "cs_edit_" + secrets.token_hex(6) + ext
        ctype = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}[ext]
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{fname}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n").encode() + data + \
               (f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\ninput\r\n--{boundary}--\r\n").encode()
        import http.client
        C = http.client.HTTPSConnection if comfy.https else http.client.HTTPConnection
        c = C(comfy.host, comfy.port, timeout=30)
        try:
            c.request("POST", comfy.base + "/upload/image", body,
                      {"Content-Type": "multipart/form-data; boundary=" + boundary})
            r = c.getresponse()
            raw = r.read(65536)
        finally:
            c.close()
        if r.status != 200:
            raise base.ToolError(f"ComfyUI 가 사진을 받지 않았습니다(상태 {r.status}).", "사진 올리기 실패")
        o = json.loads(raw.decode("utf-8") or "{}")
        name, sub = o.get("name"), o.get("subfolder") or ""
        if not safe_comfy_name(name) or not safe_comfy_name(sub, allow_empty=True):
            raise base.ToolError("ComfyUI 가 준 파일 이름이 안전하지 않습니다.", "안전하지 않은 이름")
        return (sub + "/" + name) if sub else name

    # ---------- 8판 글자 지키기(text_guard.py 를 글자 인식 파이썬으로 따로 돌림) ----------
    TG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "text_guard.py")
    ocr_models = a.ocr_models or os.path.join(a.comfy_dir, "models", "ocr")

    def ocr_python() -> list:
        if a.ocr_python:
            try:
                v = json.loads(a.ocr_python)
                if isinstance(v, list) and v:
                    return [str(x) for x in v]
            except ValueError:
                return [a.ocr_python]
        pp = portable_python(a.comfy_dir)
        return [pp] if pp else [sys.executable]

    def tg(cmd, extra, ctx, timeout=900):
        """text_guard 한 번. 돌려줌 마지막 JSON 줄(dict). 중단·시간 상한이면 ToolError."""
        env = dict(os.environ, PYTHONIOENCODING="utf-8", CHASEONU_OCR_SITE=a.ocr_site or "")
        if a.browser:
            env["CHASEONU_BROWSER"] = a.browser
        kw = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        try:
            proc = subprocess.Popen(ocr_python() + [TG, cmd, "--models", ocr_models] + extra, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, **kw)
        except OSError as e:
            return {"ok": False, "why": "no_python", "error": type(e).__name__}
        t0 = time.time()
        while proc.poll() is None:
            if ctx.cancelled.is_set():
                kill_tree(proc)
                raise Cancelled()
            if time.time() - t0 > timeout:
                kill_tree(proc)
                return {"ok": False, "why": "timeout", "error": "글자 인식이 시간 상한에 닿음"}
            time.sleep(0.2)
        raw = (proc.stdout.read() or b"").decode("utf-8", "replace")
        js = [ln for ln in raw.splitlines() if ln.strip().startswith("{")]
        try:
            return json.loads(js[-1]) if js else {"ok": False, "why": "no_output", "error": "글자 인식 프로그램이 결과를 내지 않음"}
        except ValueError:
            return {"ok": False, "why": "no_output", "error": "글자 인식 결과를 읽지 못함"}

    def fetch_ocr_file(f, ctx, folder):
        """「모델 받기」와 같은 내려받기(https 만·내부망 거부·.part·열쇠는 그 사이트에만)로 받아 zip 이면 푼다."""
        src = resolve({"url": f["url"]})
        name = urllib.parse.unquote(urllib.parse.urlsplit(src["url"]).path.rsplit("/", 1)[-1])
        if not re.fullmatch(r"[0-9A-Za-z._-]{1,80}", name) or not name.lower().endswith((".zip", ".pth")):
            raise base.ToolError("글자 인식 모델 주소의 파일 이름이 이상합니다.", "주소 오류")
        try:
            check_url(src["url"])
        except Blocked:
            raise base.ToolError("내려받을 수 없는 주소입니다.", "주소 거부")
        os.makedirs(folder, exist_ok=True)
        m = dict(src, kind="ocr", name=name, folder=folder, target=os.path.join(folder, name), quick=True)
        if os.path.exists(m["target"]):
            os.remove(m["target"])     # 덜 받은·깨진 옛 파일(아래 검사에서 맞지 않아 다시 받는 경우)
        download(m, ctx)
        got = []
        if name.lower().endswith(".zip"):
            import zipfile
            with zipfile.ZipFile(m["target"]) as z:
                for nm in z.namelist():
                    base_nm = os.path.basename(nm)
                    if not base_nm.lower().endswith(".pth") or not re.fullmatch(r"[0-9A-Za-z._-]{1,80}", base_nm):
                        continue
                    with z.open(nm) as src_f, open(os.path.join(folder, base_nm + ".part"), "wb") as dst:
                        while True:
                            b = src_f.read(1 << 20)
                            if not b:
                                break
                            dst.write(b)
                    os.replace(os.path.join(folder, base_nm + ".part"), os.path.join(folder, base_nm))
                    got.append(base_nm)
            os.remove(m["target"])
        else:
            got.append(name)
        return got

    def sha256_of(path):
        import hashlib
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    break
                h.update(b)
        return h.hexdigest()

    def ko_only(t):
        """화면에 나가는 「해 본 것」 글은 한국어만: 영문·코드가 든 괄호 덩어리와 남은 영문 낱말을 걷는다."""
        t = re.sub(r"\([^()]*[A-Za-z][^()]*\)", "", str(t))
        t = re.sub(r"[A-Za-z_][A-Za-z0-9_.:/-]*", "", t)
        return re.sub(r"\s{2,}", " ", t).strip()

    def ensure_ocr(ctx):
        ok, tried, why = _ensure_ocr(ctx)
        return ok, [ko_only(x) for x in tried], why

    def _ensure_ocr(ctx):
        """글자 인식 준비(✅ 받은 이 카드 안에서 스스로). 돌려줌 (ok, 해 본 것 목록, 마지막 이유)."""
        p = tg("probe", [], ctx, 120)
        if p.get("ok"):
            return True, [], ""
        why0 = {"no_package": "글자 인식 프로그램이 없음", "no_imaging": "그림 계산 꾸러미가 없음",
                "no_python": "글자 인식 파이썬을 띄우지 못함", "no_model": "글자 인식 모델 파일이 없음"}.get(p.get("why"), "글자 인식을 띄우지 못함")
        tried = ["글자 인식 확인 — " + why0]
        # 설치·내려받기는 이 컴퓨터에서 절대 경로인 곳에만(윈도우 메인 PC 설정 「C:/…」 이 다른 컴퓨터에서 상대 경로로 풀려
        #  앱 폴더 안에 엉뚱한 「C:」 폴더가 생기지 않게)
        if p.get("why") in ("no_package", "no_imaging") and a.ocr_pip and not os.path.isabs(a.ocr_site or ""):
            tried.append("글자 인식 프로그램 설치 — 이 컴퓨터에서는 설치 폴더를 쓸 수 없어 설치하지 않음")
        if p.get("why") in ("no_package", "no_imaging") and a.ocr_pip and os.path.isabs(a.ocr_site or ""):
            ctx.progress(0, None, "글자 인식 준비(설치)")
            try:
                spec = json.loads(a.ocr_pip)
            except ValueError:
                spec = []
            if isinstance(spec, list) and spec and a.ocr_site:
                try:
                    r = subprocess.run(ocr_python() + ["-m", "pip", "install", "--disable-pip-version-check", "--no-deps",
                                                       "--upgrade", "--target", a.ocr_site] + [str(x) for x in spec],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
                    tried.append("글자 인식 프로그램 설치(그림 엔진 파이썬 옆 따로 폴더) — " +
                                 ("끝남" if r.returncode == 0 else f"실패(종료 코드 {r.returncode})"))
                except (OSError, subprocess.TimeoutExpired) as e:
                    tried.append("글자 인식 프로그램 설치 — 설치 프로그램 오류")
                p = tg("probe", [], ctx, 120)
                if p.get("ok"):
                    return True, tried, ""
        if p.get("why") != "no_model":
            return False, tried[-2:], p.get("why") or "ocr"
        try:
            ways = json.loads(a.ocr_sources) if a.ocr_sources else []
        except ValueError:
            ways = []
        folder = os.path.join(ocr_models, "easyocr")
        if not os.path.isabs(folder):
            tried.append("글자 인식 모델 받기 — 이 컴퓨터에서는 모델 폴더를 쓸 수 없어 받지 않음")
            return False, tried[-2:], "no_model"
        for way in ways[:2]:
            label = str(way.get("label") or "글자 인식 모델 받기")
            try:
                ctx.progress(0, None, "글자 인식 모델 받는 중")
                for f in way.get("files") or []:
                    want = str(f.get("file") or "")
                    if want and os.path.isfile(os.path.join(folder, want)) and \
                            (not f.get("sha256") or sha256_of(os.path.join(folder, want)) == f["sha256"]):
                        continue
                    fetch_ocr_file(f, ctx, folder)
                    if want and f.get("sha256") and sha256_of(os.path.join(folder, want)) != f["sha256"]:
                        os.remove(os.path.join(folder, want))
                        raise base.ToolError("받은 파일의 지문이 맞지 않음", "지문 불일치")
                p = tg("probe", [], ctx, 120)
                if p.get("ok"):
                    tried.append(label + " — 받음")
                    return True, tried, ""
                tried.append(label + f" — 받았지만 아직 모델 파일 {len(p.get('missing') or [1])}개가 없음")
            except base.ToolError as e:
                tried.append(label + " — " + plain_err(e.args[0] if e.args else ""))
            except (OSError, ValueError):
                tried.append(label + " — 받는 중 연결·파일 오류")
        if not ways:
            tried.append("글자 인식 모델 받기 — 받을 곳이 설정에 비어 있음")
        return False, tried[-2:], "no_model"

    ORD = {"첫": 1, "한": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8}

    def ordinal_line(phrase, lines):
        """「두 번째 카드 제목」·「세 번째 줄」 → 줄 번호(0부터). 제목 = 글자 높이가 가장 큰 줄들(위→아래, 같은 높이면 왼→오)."""
        m = re.search(r"(첫|한|두|둘|세|셋|네|넷|다섯|여섯|일곱|여덟|\d+)\s*(?:번째|번\s*째)", phrase or "")
        if not m:
            return None
        n = ORD.get(m.group(1)) or (int(m.group(1)) if m.group(1).isdigit() else 0)
        if n < 1 or not lines:
            return None
        hs = [ln["box"][3] - ln["box"][1] for ln in lines]
        if re.search(r"제목|큰\s*글", phrase):
            top = max(hs)
            cand = [i for i, h in enumerate(hs) if h >= 0.85 * top]
        else:
            cand = list(range(len(lines)))
        # 읽는 차례: 같은 높이 띠(세로로 겹침)면 왼→오, 아니면 위→아래
        cand.sort(key=lambda i: (round(lines[i]["box"][1] / max(1, hs[i])), lines[i]["box"][0]))
        return cand[n - 1] if n <= len(cand) else None

    def resolve_replace(items, lines):
        """[{from|line, to}] → [{line(0부터), to}]. from = 사진 글자(같거나 가장 비슷한 줄) · 「n 번째 (카드 제목|줄)」 · 줄 일부
        (일부면 그 줄 글자 안에서만 바꿔 줄 전체를 다시 얹음 — 인식이 확실한 줄만)."""
        import difflib
        outr, miss = [], []
        norm = lambda x: re.sub(r"\s+", "", str(x or ""))  # noqa: E731
        for it in items or []:
            if not isinstance(it, dict) or not str(it.get("to") or "").strip():
                continue
            to = str(it["to"]).strip()[:80]
            idx, new_text = None, to
            if isinstance(it.get("line"), int) and 1 <= it["line"] <= len(lines):
                idx = it["line"] - 1
            elif str(it.get("from") or "").strip():
                f = norm(it["from"])
                best = (0.0, None)
                for i, ln in enumerate(lines):
                    t = norm(ln.get("text"))
                    r = 1.0 if f == t else difflib.SequenceMatcher(None, f, t).ratio()
                    if r > best[0]:
                        best = (r, i)
                if best[1] is not None and best[0] >= 0.6:
                    idx = best[1]
                else:
                    idx = ordinal_line(str(it["from"]), lines)
                    if idx is None:   # 줄 일부(「가격 12,900원」 → 「9,900원」): 인식이 확실한 줄에서만
                        for i, ln in enumerate(lines):
                            t = str(ln.get("text") or "")
                            if len(f) >= 2 and f in norm(t) and ln.get("sure"):
                                frm_raw = str(it["from"]).strip()
                                if frm_raw in t:
                                    idx, new_text = i, t.replace(frm_raw, to, 1)
                                    break
            if idx is None:
                miss.append(str(it.get("from") or it.get("line") or ""))
            elif all(o["line"] != idx for o in outr):
                outr.append({"line": idx, "to": new_text})
        return outr, miss

    def inject_mask(wf, mask_name):
        """VAEEncode → 샘플러 사이에 SetLatentNoiseMask(흰색만 다시 그림). 끼웠으면 True."""
        enc = [k for k, n in wf.items() if isinstance(n, dict) and n.get("class_type") == "VAEEncode"]
        if len(enc) != 1:
            return False
        enc = enc[0]
        ids = [int(k) for k in wf if str(k).isdigit()]
        nxt = (max(ids) if ids else 0) + 100
        lm, sl = str(nxt), str(nxt + 1)
        hit = False
        for k, n in wf.items():
            inp = (n or {}).get("inputs") or {}
            for kk, v in list(inp.items()):
                if kk in ("latent_image", "samples", "latent") and isinstance(v, list) and len(v) == 2 and str(v[0]) == enc \
                        and n.get("class_type") != "VAEDecode":
                    inp[kk] = [sl, 0]
                    hit = True
        if not hit:
            return False
        wf[lm] = {"class_type": "LoadImageMask", "inputs": {"image": mask_name, "channel": "red"}}
        wf[sl] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": [enc, 0], "mask": [lm, 0]}}
        return True

    def run_engine(img, prompt, strength, ctx, mask_path=None):
        """그림 엔진으로 고쳐 그리기 → (바이트, 덮개 끼움 여부)."""
        with open(a.edit_workflow, "r", encoding="utf-8") as f:
            wf = json.load(f)
        if isinstance(wf, dict) and isinstance(wf.get("prompt"), dict):
            wf = wf["prompt"]
        masked = False
        try:
            uploaded = upload(img)
            ctx.progress(1, 3, "사진 올림")
            wf = fill(wf, prompt, uploaded, strength)
            if mask_path:
                masked = inject_mask(wf, upload(mask_path))
            if shelf.banned(wf):
                raise base.ToolError(child_mark.SAY, "쓰지 않음")
            st, raw = comfy.req("POST", "/prompt", {"prompt": wf, "client_id": uuid.uuid4().hex})
        except OSError:
            raise base.ToolError("ComfyUI 에 닿지 않습니다(켜져 있는지 확인).", "ComfyUI 연결 실패")
        if st != 200:
            raise base.ToolError(f"ComfyUI 가 요청을 받지 않았습니다(상태 {st}).", "ComfyUI 거절")
        pid = str(json.loads(raw.decode("utf-8")).get("prompt_id") or "")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,80}", pid):
            raise base.ToolError("ComfyUI 응답이 이상합니다.", "ComfyUI 응답 오류")
        t0 = time.time()
        found = None
        while time.time() - t0 < a.edit_timeout:
            if ctx.cancelled.is_set():
                raise base.ToolError("본부장님이 중단했습니다.", "중단함")
            try:
                st, raw = comfy.req("GET", "/history/" + pid)
            except OSError:
                raise base.ToolError("ComfyUI 연결이 끊겼습니다.", "ComfyUI 연결 실패")
            if st == 200:
                h = json.loads(raw.decode("utf-8") or "{}").get(pid) or {}
                for node in (h.get("outputs") or {}).values():
                    for im in node.get("images") or []:
                        found = im
                        break
                    if found:
                        break
                if found:
                    break
                if (h.get("status") or {}).get("status_str") == "error":
                    raise base.ToolError("ComfyUI 에서 고치는 그림이 실패했습니다.", "그림 실패")
            ctx.progress(2, 3, f"그리는 중 {int(time.time() - t0)}초")
            time.sleep(0.5)
        if not found:
            raise base.ToolError("그림이 제시간에 나오지 않았습니다.", "시간 초과")
        fn, sub, typ = found.get("filename"), found.get("subfolder", ""), found.get("type", "output")
        if not safe_comfy_name(fn) or not safe_comfy_name(sub, allow_empty=True) or typ not in ("output", "temp"):
            raise base.ToolError("ComfyUI 가 준 파일 이름이 안전하지 않아 받지 않았습니다.", "안전하지 않은 이름")
        st, data = comfy.req("GET", "/view?" + urllib.parse.urlencode({"filename": fn, "subfolder": sub, "type": typ}))
        if st != 200 or len(data) > MAX_IMAGE_BYTES or not sniff_ext(data):
            raise base.ToolError("그림 파일을 받지 못했습니다.", "그림 받기 실패")
        return data, masked

    def save_out(data):
        out_real = os.path.realpath(a.images_dir)
        os.makedirs(out_real, exist_ok=True)
        name = "cs_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(4) + sniff_ext(data)
        fd = os.open(os.path.join(out_real, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return name

    def comfy_edit(args, ctx):
        replace_in = args.get("replace_text") if isinstance(args.get("replace_text"), list) else []
        text_only = bool(replace_in) and not str(args.get("prompt") or "").strip()
        if not text_only and not os.path.isfile(a.edit_workflow):
            raise base.ToolError("사진 고치기 틀 파일이 없습니다(앱이 켜질 때·고치기 전에 스스로 만듭니다 — 만들지 못한 이유는 앱 카드에).",
                                 "사진 고치기 틀 없음")
        prompt = str(args.get("prompt") or "").strip()[:2000]
        if not prompt and not text_only:
            raise base.ToolError("고칠 내용(프롬프트)이 비어 있습니다.", "설명 없음")
        try:
            strength = float(args.get("strength", 0.5))
        except (TypeError, ValueError):
            strength = 0.5
        strength = round(min(1.0, max(0.05, strength)), 2)
        img = str(args.get("_image") or "")
        root = os.path.realpath(a.attach_root)
        if not img or not os.path.isfile(img) or not os.path.realpath(img).startswith(root + os.sep):
            raise base.ToolError("고칠 사진이 없습니다 — 사진을 먼저 넣어 주세요.", "사진 없음")
        if not a.text_guard:
            # 9판: 「사진 글자 지키기」 스위치가 꺼짐(기본) — 7판처럼 그대로 고쳐 그린다(글자 찾기·붙이기·글자 바꾸기 없음)
            if not prompt:
                raise base.ToolError("고칠 내용(프롬프트)이 비어 있습니다.", "설명 없음")
            data, _m = run_engine(img, prompt, strength, ctx, None)
            name = save_out(data)
            return {"text": f"사진을 고친 그림 1장을 그림 폴더에 저장했습니다(파일 {name}, {plain_strength(strength)}).",
                    "structured": {"summary": f"고친 그림 1장 · {plain_strength(strength)}", "images": [name]}}
        # 8판 ① 그리기 전에 글자 찾기 — 인식이 안 되면 스스로 준비, 2가지 길이 다 막히면 내보내지 않고 멈춤
        ctx.progress(0, 3, "글자 찾는 중")
        # 8판 r1: 글자 인식 모델이 아직 없을 때 — 단색처럼 글자 흔적이 전혀 없는 사진은 가벼운 검사로 「글자 없음」이 확실하면
        #  7판처럼 고쳐 그리고, 결과도 같은 검사로 새 글자 흔적이 없을 때만 내보낸다. 애매하면 모델을 받는다(2번 막히면 멈춤)
        with open(img, "rb") as f:
            img_bytes = f.read()
        p0 = tg("probe", [], ctx, 120)
        if not p0.get("ok") and not text_only and no_text_trace(img_bytes):
            data, _m = run_engine(img, prompt, strength, ctx, None)
            if no_text_trace(data):
                name = save_out(data)
                return {"text": f"사진을 고친 그림 1장을 그림 폴더에 저장했습니다(파일 {name}, {plain_strength(strength)}).",
                        "structured": {"summary": f"고친 그림 1장 · {plain_strength(strength)}", "images": [name],
                                       "text_guard": {"state": "no_text", "lines": 0, "path": "v7_light",
                                                      "line": "글자 없는 사진이라 그대로 고쳐 그렸어요"}}}
        ok, tried, why = ensure_ocr(ctx)
        if not ok:
            raise base.ToolError("글자가 든 사진이라 지금은 고쳐 그리지 않았어요 — 글자 인식을 준비하지 못했습니다(그림 결과를 내보내지 않음).",
                                 "글자 인식 준비 못 함", {"block": {"why": "ocr_" + (why or "missing"), "tried": tried[-2:]},
                                                      "text_guard": {"state": "unavailable"}})
        td = tempfile.mkdtemp(prefix="cs-edit-")
        try:
            det = tg("detect", ["--image", img], ctx)
            if not det.get("ok"):
                raise base.ToolError("글자가 든 사진이라 지금은 고쳐 그리지 않았어요 — 글자 찾기가 실패했습니다(그림 결과를 내보내지 않음).",
                                     "글자 찾기 실패", {"block": {"why": "ocr_detect", "tried": [
                                         "글자 인식 준비 — 됨", "글자 찾기 — 글자 인식 프로그램이 오류로 끝남"]},
                                         "text_guard": {"state": "failed"}})
            lines = det.get("lines") or []
            replace, miss = resolve_replace(replace_in, lines)
            if replace_in and not replace and text_only:
                raise base.ToolError("바꿀 글자 줄을 사진에서 찾지 못했습니다 — 찾은 줄: " +
                                     " / ".join(l_["text"] for l_ in lines[:12]) if lines else "사진에서 글자를 찾지 못해 바꿀 줄이 없습니다.",
                                     "바꿀 줄 없음")
            lines_p = os.path.join(td, "lines.json")
            with open(lines_p, "w", encoding="utf-8") as f:
                json.dump(lines, f, ensure_ascii=False)
            masked = False
            if text_only:
                ctx.progress(2, 3, "글자 바꾸는 중(그림 엔진 안 씀)")
                edited = img
            else:
                mask_p = None
                if lines:
                    mask_p = os.path.join(td, "mask.png")
                    mk = tg("mask", ["--image", img, "--lines", lines_p, "--out", mask_p], ctx, 300)
                    if not mk.get("ok"):
                        mask_p = None
                data, masked = run_engine(img, prompt, strength, ctx, mask_p)
                edited = os.path.join(td, "edited" + sniff_ext(data))
                with open(edited, "wb") as f:
                    f.write(data)
                if not lines:
                    # 글자 없는 사진 — 7판과 같은 길로 고쳐 그린 뒤, 외계어 검사만 더한다(엔진이 새로 그린 글자는 원본으로 되돌림,
                    #  그래도 남으면 내보내지 않음). 글자가 없으니 지킬 칸은 없음
                    none_p = os.path.join(td, "none.json")
                    with open(none_p, "w", encoding="utf-8") as f:
                        json.dump([], f)
                    outp = os.path.join(td, "out.png")
                    fin = tg("finish", ["--orig", img, "--edited", edited, "--lines", none_p, "--out", outp], ctx)
                    if not fin.get("ok") or not os.path.isfile(outp):
                        raise base.ToolError("고친 그림에 원본에 없던 글자 모양이 남아 내보내지 않았습니다.", "외계어 남음",
                                             {"text_guard": {"state": "failed", "why": fin.get("why")}})
                    with open(outp, "rb") as f:
                        name = save_out(f.read())
                    ra = int(fin.get("restored_alien") or 0)
                    gl = (f"엔진이 새로 그린 글자 모양 {ra}곳은 원본으로 되돌렸어요" if ra else "글자 없는 사진이라 그대로 고쳐 그렸어요")
                    return {"text": f"사진을 고친 그림 1장을 그림 폴더에 저장했습니다(파일 {name}, {plain_strength(strength)}). {gl}.",
                            "structured": {"summary": f"고친 그림 1장 · {plain_strength(strength)}", "images": [name],
                                           "text_guard": {"state": "no_text", "lines": 0, "path": "v7+postcheck",
                                                          "restored_alien": ra, "alien_boxes": (fin.get("alien_boxes") or [])[:60],
                                                          "line": gl, "ignored": len(det.get("ignored") or [])}}}
            rep_p = os.path.join(td, "replace.json")
            with open(rep_p, "w", encoding="utf-8") as f:
                json.dump(replace, f, ensure_ascii=False)
            outp = os.path.join(td, "out.png")
            ctx.progress(3, 3, "글자 칸 붙이는 중")
            fin = tg("finish", ["--orig", img, "--edited", edited, "--lines", lines_p, "--out", outp, "--replace", rep_p,
                                "--browser", a.browser or ""], ctx)
            if not fin.get("ok") or not os.path.isfile(outp):
                raise base.ToolError("글자 칸을 원본 그대로 붙이지 못해 고친 그림을 내보내지 않았습니다" +
                                     (" — 고친 그림에 원본에 없던 글자 모양이 남음." if fin.get("why") == "alien_text" else "."),
                                     "글자 칸 붙이기 실패",
                                     {"text_guard": {"state": "failed", "why": fin.get("why")}})
            with open(outp, "rb") as f:
                data = f.read()
            name = save_out(data)
            # 「○줄 지켰어요」는 마지막에 실제 픽셀 차이 0 을 확인한 줄 수로만
            n_keep, n_new = int(fin.get("kept_verified") or 0), len(fin.get("replaced") or [])
            if n_keep != len(fin.get("kept") or []):
                raise base.ToolError("지켜야 할 글자 칸 중 원본과 달라진 줄이 있어 고친 그림을 내보내지 않았습니다.", "글자 칸 확인 실패",
                                     {"text_guard": {"state": "failed", "why": "verify"}})
            line = (f"글자 {n_new}줄은 새로 얹었어요" + (f" · 나머지 {n_keep}줄은 원본 그대로 지켰어요" if n_keep else "")) if n_new \
                else f"글자 {n_keep}줄은 원본 그대로 지켰어요"
            tgi = {"state": "replaced" if n_new else "kept", "lines": len(lines), "kept": n_keep, "replaced": n_new,
                   "line": line, "masked": masked, "text_only": text_only, "renderer": fin.get("renderer") or "",
                   "restored_alien": fin.get("restored_alien") or 0, "alien_boxes": (fin.get("alien_boxes") or [])[:40], "miss": miss,
                   "new_texts": [r_["to"] for r_ in fin.get("replaced") or []]}
            return {"text": f"사진을 고친 그림 1장을 그림 폴더에 저장했습니다(파일 {name}" +
                            ("" if text_only else f", {plain_strength(strength)}") + f"). {line}.",
                    "structured": {"summary": ("글자만 바꾼 그림 1장" if text_only else f"고친 그림 1장 · {plain_strength(strength)}"),
                                   "images": [name], "text_guard": tgi}}
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def wrap(fn):
        def go(args, ctx):
            try:
                return fn(args, ctx)
            except Cancelled:
                raise base.ToolError("본부장님이 중단했습니다.", "중단함")
        return go

    return {"model_find": wrap(model_find), "comfy_setup": wrap(comfy_setup), "comfy_edit": wrap(comfy_edit)}


TOOLS = [
    {"name": "model_find",
     "description": ("그림 모델·LoRA·영상 모델을 Civitai·허깅페이스에서 찾아 후보 3개를 화면에 표로 띄운다. 「○○ 받아」「로라 찾아 줘」 같은 말이면 이것부터 부른다 — "
                     "받아 달라고 하셨으면 가장 맞는 번호를 pick 으로 바로 받고, 찾기만이면 고르시게 한다."),
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "찾을 이름(영어로 짧게, 예: z-image korean)"},
         "kind": {"type": "string", "enum": list(finder.KINDS)},
         "pick": {"type": "integer", "description": "이미 뜬 표에서 받을 번호(찾기 대신)"}}}},
    {"name": "comfy_setup",
     "description": ("메인 PC 의 ComfyUI 를 준비한다. 본부장님 ✅ 뒤에만 한다. "
                     "action=download_model(url 또는 repo+filename · kind: 체크포인트·LoRA·업스케일러 등 모델 내려받기 — "
                     "로그인이 필요한 허깅페이스·Civitai 모델도 설정의 모델 사이트 열쇠로 받는다. LoRA 는 kind=loras, 여러 개면 여러 번 부른다. "
                     "아이 관련만 빼고 무엇이든 받는다) · download_video_models(sets: 영상 만들기 모델 묶음) · "
                     "save_workflow(name·workflow JSON) · "
                     "install_node(git_url: 커스텀 노드 git clone)."),
     "inputSchema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["download_model", "download_video_models", "save_workflow", "install_node"]},
         "summary": {"type": "string", "description": "본부장님 카드에 보일 쉬운 한국어 한 줄(무엇을·어디에)"},
         "url": {"type": "string", "description": ("모델 주소(https) — 허깅페이스 파일 주소나 「소유자/저장소/파일 이름」, "
                                                    "Civitai 내려받기 주소나 modelVersionId 가 붙은 모델 주소")},
         "repo": {"type": "string", "description": "허깅페이스 저장소(소유자/저장소)"},
         "kind": {"type": "string", "enum": list(KINDS), "description": "모델 종류(저장 폴더, 비우면 파일 이름으로 고름)"},
         "filename": {"type": "string", "description": "저장할 파일 이름(비우면 주소 끝 이름)"},
         "sets": {"type": "string", "enum": ["best", "fast", "finish", "all"]},
         "name": {"type": "string", "description": "워크플로 이름"},
         "workflow": {"type": "object", "description": "ComfyUI API 형식 워크플로 JSON"},
         "for_edit": {"type": "boolean", "description": "사진 고치기(comfy_edit)용 워크플로면 true"},
         "git_url": {"type": "string", "description": "커스텀 노드 git 주소(https)"}},
         "required": ["action"]}},
    {"name": "comfy_edit",
     "description": ("본부장님이 대화에 넣은 사진을 고치는 그림(img2img·inpaint·얼굴 유지)으로 다시 그린다. "
                     "사진은 앱이 이 대화의 마지막 사진으로 고른다. "
                     "본부장님 ✅ 뒤에만 그린다."),
     "inputSchema": {"type": "object", "properties": {
         "prompt": {"type": "string", "description": "고칠 내용(영어가 잘 됨)"},
         "summary": {"type": "string", "description": "본부장님 카드에 보일 쉬운 한국어 한 줄(무엇을·어디에)"},
         "strength": {"type": "number", "description": "바꾸는 강도 0.05~1(낮을수록 원본 유지)"},
         "replace_text": {"type": "array", "description": "글자 바꿀 때만 [{from,to}]"}},
         "required": ["prompt"]}},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--comfy-url", default="http://127.0.0.1:8188")
    ap.add_argument("--comfy-dir", required=True)
    ap.add_argument("--workflows-dir", required=True)
    ap.add_argument("--edit-workflow", required=True)
    ap.add_argument("--images-dir", required=True)
    ap.add_argument("--attach-root", required=True)
    ap.add_argument("--size-hosts", default="huggingface.co,civitai.com")
    ap.add_argument("--download-allow-origin", default="")
    ap.add_argument("--max-download-gb", type=float, default=2000)
    ap.add_argument("--download-timeout", type=float, default=7200)
    ap.add_argument("--alternates", default="")                   # 다음 받는 곳(JSON — tools.model_alternates)
    ap.add_argument("--retry-wait", type=float, default=2.0)      # 끊긴 뒤 첫 기다림(초, 두 배씩 최대 60)
    ap.add_argument("--retry-tries", type=int, default=20)        # 새로 받은 것 없이 이만큼 이어서 실패하면 멈춤
    ap.add_argument("--disk-margin-gb", type=float, default=2.0)
    ap.add_argument("--edit-timeout", type=float, default=300)
    ap.add_argument("--git-json", default="")
    ap.add_argument("--keys-file", default="")                    # 7판: 모델 사이트 열쇠 파일(앱 data\connectors)
    ap.add_argument("--hf-base", default="https://huggingface.co")
    ap.add_argument("--civitai-base", default="https://civitai.com")
    ap.add_argument("--civitai-nsfw", default="")                # 13판: 검색 범위 값(사이트 공식 파라미터 nsfw). 비우면 안 보냄 = 사이트 기본값
    # 8판 글자 지키기
    ap.add_argument("--ocr-python", default="")                   # JSON 목록 또는 경로(비우면 ComfyUI 휴대판 파이썬)
    ap.add_argument("--ocr-models", default="")                   # 비우면 <ComfyUI>\\models\\ocr
    ap.add_argument("--ocr-sources", default="")                  # 글자 인식 모델 받을 곳(길 2가지, JSON)
    ap.add_argument("--ocr-pip", default="")                      # 없을 때 따로 폴더에 깔 패키지(JSON 목록)
    ap.add_argument("--ocr-site", default="")                     # 그 따로 폴더
    ap.add_argument("--browser", default="")                      # HTML→PNG 렌더 브라우저(비우면 엣지·크롬 찾기)
    ap.add_argument("--text-guard", type=int, default=0)          # 9판: 8판 글자 지키기 스위치(기본 꺼짐)
    a = ap.parse_args()
    base.serve_threaded("chaseonu-comfy-hands", "4.0", TOOLS, make_handlers(a), max_chars=8000)


if __name__ == "__main__":
    main()
