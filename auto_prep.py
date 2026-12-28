#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""7판 스스로 준비.

앱이 켜질 때(그리고 그 일을 부를 때 한 번 더) 필요한 준비를 스스로 끝낸다 — 카드·안내 없이.

1) 사진 고치기 틀(comfy_edit_workflow, 기본 C:/VTM/chaseonu/워크플로/edit.json)
   - 없으면 앱이 만든다: LoadImage → VAEEncode → KSampler(denoise {{STRENGTH}}, 기본 0.5) → VAEDecode → SaveImage,
     자리 표시자 {{PROMPT}}·"{{IMAGE}}"·"{{SEED}}".
   - 바탕 고르기 순서: ① Flux 바탕 그림 틀(UNET 로더에 flux 가 들어간 틀)이 있고 denoise 를 받을 수 있으면 그 틀에서
     (7판 Flux 2 Dev 흐름은 SplitSigmasDenoise 를 끼워 고치는 강도를 받게 한다) ② 실사 체크포인트 RealVisXL(models/checkpoints 안 이름에 realvis) ③ 설정의 실사 틀·기본 그림 틀 ④ 아무 체크포인트.
   - 앱이 만든 틀 옆에는 <edit.json>.auto 표시 파일을 둔다. 표시 파일이 있는 틀만 앱이 바꿔 끼운다
     (Flux 2 바탕이 깔리면 다음 시작·다음 사진 고치기 때 그쪽으로). 사용자·차선우가 직접 저장한 틀(표시 없음)은 건드리지 않는다.
2) FFmpeg(편집 도구) — 윈도우에서 없으면 공식 안내에 연결된 윈도우 빌드를 C:/VTM/tools/ffmpeg 에 받아 풀고 경로를 잡는다(0원).

못 하면 「해 본 것 2가지 + 사용자이 하실 것 하나」를 돌려준다.
"""
from __future__ import annotations

import glob
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import zipfile

AUTO_SUFFIX = ".auto"
EMPTY_LATENT_RX = re.compile(r"^Empty.*Latent", re.I)
UNET_CLASSES = ("UNETLoader", "UnetLoaderGGUF", "UNETLoaderGGUF", "DiffusionModelLoader")


# ---------------------------------------------------------------- 사진 고치기 틀
def _load_wf(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            wf = json.load(f)
    except Exception:
        return None
    if isinstance(wf, dict) and isinstance(wf.get("prompt"), dict):
        wf = wf["prompt"]
    if not isinstance(wf, dict) or not wf or not all(isinstance(v, dict) and "class_type" in v for v in wf.values()):
        return None
    return wf


def _is_flux(wf):
    for n in wf.values():
        if n.get("class_type") in UNET_CLASSES or "unet_name" in (n.get("inputs") or {}):
            name = str((n.get("inputs") or {}).get("unet_name") or "")
            if "flux" in name.lower():
                return True
    return False


def _has_prompt(wf):
    return "{{PROMPT}}" in json.dumps(wf, ensure_ascii=False)


def derive_edit(src):
    """글→그림 틀을 사진 고치기 틀로 바꾼다. 못 바꾸면 (None, 이유)."""
    wf = json.loads(json.dumps(src))
    if not _has_prompt(wf):
        return None, "그림 설명 자리({{PROMPT}})가 없는 틀"
    lat = [k for k, n in wf.items() if EMPTY_LATENT_RX.match(str(n.get("class_type") or ""))]
    if len(lat) != 1:
        return None, "빈 바탕(Empty…Latent) 칸이 하나가 아닌 틀"
    lat = lat[0]
    vae = None
    for n in wf.values():
        if n.get("class_type") == "VAEDecode" and isinstance((n.get("inputs") or {}).get("vae"), list):
            vae = n["inputs"]["vae"]
            break
    if vae is None:
        return None, "VAE 디코드 칸이 없는 틀"
    # 빈 바탕을 가리키는 연결은 0번 출구만이어야 바꿔 끼울 수 있다
    for n in wf.values():
        for v in (n.get("inputs") or {}).values():
            if isinstance(v, list) and len(v) == 2 and str(v[0]) == lat and v[1] != 0:
                return None, "빈 바탕 칸의 다른 출구를 쓰는 틀"
    den = [n for n in wf.values() if "denoise" in (n.get("inputs") or {})]
    # Flux 2 처럼 스케줄러에 denoise 칸이 없으면, 샘플러의 sigmas 앞에 SplitSigmasDenoise 를 끼워 아래쪽(1번 출구)만 쓴다
    sig = [n for n in wf.values() if isinstance((n.get("inputs") or {}).get("sigmas"), list)
           and str(n.get("class_type") or "").startswith("SamplerCustom")]
    if not den and len(sig) != 1:
        return None, "고치는 강도(denoise)를 받는 칸이 없는 틀"
    ids = [int(k) for k in wf if str(k).isdigit()]
    nxt = (max(ids) if ids else 0) + 1
    li, enc = str(nxt), str(nxt + 1)
    if not den:
        sp = str(nxt + 2)
        wf[sp] = {"class_type": "SplitSigmasDenoise", "inputs": {"sigmas": sig[0]["inputs"]["sigmas"], "denoise": 0.5}}
        sig[0]["inputs"]["sigmas"] = [sp, 1]
        den = [wf[sp]]
    del wf[lat]
    for n in wf.values():
        inp = n.get("inputs") or {}
        for k, v in list(inp.items()):
            if isinstance(v, list) and len(v) == 2 and str(v[0]) == lat:
                inp[k] = [enc, 0]
    wf[li] = {"class_type": "LoadImage", "inputs": {"image": "{{IMAGE}}"}}
    wf[enc] = {"class_type": "VAEEncode", "inputs": {"pixels": [li, 0], "vae": vae}}
    for n in den:
        n["inputs"]["denoise"] = "{{STRENGTH}}"
    for n in wf.values():
        inp = n.get("inputs") or {}
        for k in ("seed", "noise_seed"):
            if isinstance(inp.get(k), int):
                inp[k] = "{{SEED}}"
        if n.get("class_type") == "SaveImage":
            inp["filename_prefix"] = "cs_edit"
    return wf, ""


def build_edit(ckpt):
    """체크포인트 하나로 사진 고치기 틀을 처음부터 만든다(RealVisXL 기준 값)."""
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}", "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {
            "text": "(worst quality, low quality, illustration, 3d, 2d, painting, cartoons, sketch), "
                    "deformed, extra fingers, watermark, text", "clip": ["1", 1]}},
        "4": {"class_type": "LoadImage", "inputs": {"image": "{{IMAGE}}"}},
        "5": {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["1", 2]}},
        "6": {"class_type": "KSampler", "inputs": {
            "seed": "{{SEED}}", "steps": 30, "cfg": 5.0, "sampler_name": "dpmpp_2m_sde", "scheduler": "karras",
            "denoise": "{{STRENGTH}}", "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
            "latent_image": ["5", 0]}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"filename_prefix": "cs_edit", "images": ["7", 0]}},
    }


def list_checkpoints(comfy_dir, comfy_url, timeout=3.0):
    """ComfyUI 체크포인트 이름 목록: 폴더를 먼저 보고, 없으면 ComfyUI 에 물어본다."""
    names = []
    d = os.path.join(comfy_dir or "", "models", "checkpoints")
    if comfy_dir and os.path.isdir(d):
        for root, _dirs, files in os.walk(d):
            for f in files:
                if f.lower().endswith((".safetensors", ".ckpt", ".sft", ".gguf")):
                    names.append(os.path.relpath(os.path.join(root, f), d).replace(os.sep, "/"))
    if not names and comfy_url:
        try:
            u = comfy_url.rstrip("/") + "/models/checkpoints"
            if urllib.parse.urlparse(u).scheme in ("http", "https"):
                with urllib.request.urlopen(u, timeout=timeout) as r:   # noqa: S310 (설정의 ComfyUI 주소 하나)
                    o = json.loads(r.read(1 << 20).decode("utf-8") or "[]")
                if isinstance(o, list):
                    names = [str(x) for x in o if isinstance(x, str)]
        except Exception:
            pass
    return sorted(names)


MCP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp")


def _load_flux2_pick():
    """7판 r2: Flux 2 고르기 규칙은 mcp/flux2_pick.py 하나 — 그림 도구와 사진 고치기 틀이 같은 함수를 쓴다."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("chaseonu_flux2_pick", os.path.join(MCP_DIR, "flux2_pick.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_F2 = _load_flux2_pick()
FLUX2_RX, TE_RX, VAE_RX = _F2.FLUX2_RX, _F2.TE_RX, _F2.VAE_RX


def list_models(comfy_dir, comfy_url, folder, timeout=3.0):
    names = []
    d = os.path.join(comfy_dir or "", "models", folder)
    if comfy_dir and os.path.isdir(d):
        for root, _dirs, files in os.walk(d):
            for f in files:
                if f.lower().endswith((".safetensors", ".ckpt", ".sft", ".gguf", ".pt")):
                    names.append(os.path.relpath(os.path.join(root, f), d).replace(os.sep, "/"))
    if not names and comfy_url:
        try:
            u = comfy_url.rstrip("/") + "/models/" + folder
            if urllib.parse.urlparse(u).scheme in ("http", "https"):
                with urllib.request.urlopen(u, timeout=timeout) as r:   # noqa: S310 (설정의 ComfyUI 주소 하나)
                    o = json.loads(r.read(1 << 20).decode("utf-8") or "[]")
                if isinstance(o, list):
                    names = [str(x) for x in o if isinstance(x, str)]
        except Exception:
            pass
    return sorted(names)


def flux2_source(t):
    """7판 Flux 2 Dev 흐름 틀(mcp/comfy_workflow.flux2_dev*.json)에 실제 모델 이름을 채운 것. 없으면 (None, 이유)."""
    cd, cu = str(t.get("comfy_dir") or ""), str(t.get("comfy_url") or "")
    dm = _F2.pick_unet(list_models(cd, cu, "diffusion_models"))
    if dm:
        te = _F2.pick_text_encoder(list_models(cd, cu, "text_encoders") + list_models(cd, cu, "clip"))
        vae = _F2.pick_vae(list_models(cd, cu, "vae"))
        if not te or not vae:
            return None, "", "Flux 2 Dev 본체는 있으나 글 인코더·Flux 2 VAE 가 안 보임(ae.safetensors 는 Flux 1 용이라 쓰지 않음)"
        tpl = "comfy_workflow.flux2_dev_gguf.json" if str(dm).lower().endswith(".gguf") else "comfy_workflow.flux2_dev.json"
        path, fills = os.path.join(MCP_DIR, tpl), {"{{UNET}}": dm, "{{CLIP}}": te, "{{VAE}}": vae}   # 8판 r1: .gguf 는 GGUF 로더
        name = dm
    else:
        ck = _F2.pick_unet(list_models(cd, cu, "checkpoints"))
        if not ck:
            return None, "", "Flux 2 Dev 모델이 안 깔림"
        path, fills = os.path.join(MCP_DIR, "comfy_workflow.flux2_dev_ckpt.json"), {"{{CKPT}}": ck}
        name = ck
    if not os.path.isfile(path):
        return None, "", "Flux 2 Dev 흐름 틀 파일이 없음"
    with open(path, "r", encoding="utf-8") as f:
        wf = {k: v for k, v in json.load(f).items() if not k.startswith("_")}

    def put(o):
        if isinstance(o, dict):
            return {k: put(v) for k, v in o.items()}
        if isinstance(o, list):
            return [put(v) for v in o]
        return fills.get(o, o) if isinstance(o, str) else o
    return put(wf), name, ""


def _sources(t):
    out = []
    for key in ("comfy_workflow_photo", "comfy_workflow"):
        p = str(t.get(key) or "")
        if p and os.path.isfile(p):
            out.append((key, p))
    wd = str(t.get("comfy_workflows_dir") or "")
    edit = os.path.realpath(str(t.get("comfy_edit_workflow") or ""))
    if wd and os.path.isdir(wd):
        for p in sorted(glob.glob(os.path.join(wd, "*.json"))):
            if os.path.realpath(p) != edit:
                out.append(("workflows_dir", p))
    return out


def plan_edit(t):
    """만들 틀을 고른다. 돌려줌 (wf, 바탕 설명, 해 본 것 목록)."""
    tried = []
    srcs = [(k, p, _load_wf(p)) for k, p in _sources(t)]
    srcs = [(k, p, w) for k, p, w in srcs if w]
    # ① Flux 바탕 — 7판 Flux 2 Dev 흐름(모델이 깔렸으면) 먼저, 그다음 폴더·설정의 Flux 틀
    try:
        fw, fname, fwhy = flux2_source(t)
    except Exception as e:  # noqa
        fw, fname, fwhy = None, "", type(e).__name__
    if fw:
        wf, why = derive_edit(fw)
        if wf:
            return wf, "flux2:" + fname, tried
        tried.append("Flux 2 Dev 흐름에서 만들기 — " + why)
    for k, p, w in srcs:
        if _is_flux(w):
            wf, why = derive_edit(w)
            if wf:
                return wf, "flux:" + os.path.basename(p), tried
            tried.append(f"Flux 바탕 틀 {os.path.basename(p)} 에서 만들기 — {why}")
    ckpts = list_checkpoints(str(t.get("comfy_dir") or ""), str(t.get("comfy_url") or ""))
    real = [c for c in ckpts if "realvis" in c.lower()]
    # ② RealVisXL — 그 체크포인트를 쓰는 기존 틀이 있으면 그 틀에서(설정값 그대로), 없으면 처음부터
    if real:
        for k, p, w in srcs:
            if "realvis" in json.dumps(w).lower():
                wf, why = derive_edit(w)
                if wf:
                    return wf, "ckpt:" + real[0] + " via " + os.path.basename(p), tried
        return build_edit(real[0]), "ckpt:" + real[0], tried
    tried.append("ComfyUI 체크포인트 폴더·목록에서 RealVisXL 찾기 — " + ("없음" if ckpts else "체크포인트가 하나도 안 보임"))
    # ③ 설정의 그림 틀
    for k, p, w in srcs:
        wf, why = derive_edit(w)
        if wf:
            return wf, "workflow:" + os.path.basename(p), tried
        tried.append(f"그림 틀 {os.path.basename(p)} 에서 만들기 — {why}")
    if not srcs:
        tried.append("설정의 그림 틀(기본·실사)에서 만들기 — 틀 파일이 없음")
    # ④ 아무 체크포인트
    if ckpts:
        return build_edit(ckpts[0]), "ckpt:" + ckpts[0], tried
    return None, "", tried


_EDIT_LOCK = threading.Lock()


def _vae_of(wf):
    try:
        return sorted(str(n["inputs"].get("vae_name")) for n in (wf or {}).values()
                      if isinstance(n, dict) and n.get("class_type") == "VAELoader")
    except Exception:  # noqa
        return []


def ensure_edit_workflow(t, log=None):
    """돌려줌 {"ok": bool, "made": bool, "base": str, "tried": [..]}. 사용자이 직접 둔 틀(표시 없음)은 그대로."""
    edit = str(t.get("comfy_edit_workflow") or "")
    if not edit:
        return {"ok": False, "made": False, "base": "", "tried": ["설정에 사진 고치기 틀 경로가 없음"]}
    mark = edit + AUTO_SUFFIX
    with _EDIT_LOCK:
        exists = os.path.isfile(edit)
        if exists and not os.path.isfile(mark):
            return {"ok": True, "made": False, "base": "user", "tried": []}
        old = ""
        if exists:
            try:
                with open(mark, "r", encoding="utf-8") as f:
                    old = str(json.load(f).get("base") or "")
            except Exception:
                old = ""
        wf, base, tried = plan_edit(t)
        if wf is None:
            if exists:   # 예전에 만든 틀이 있으면 그대로 쓴다
                return {"ok": True, "made": False, "base": old, "tried": tried}
            return {"ok": False, "made": False, "base": "", "tried": tried}
        if exists and base == old and _vae_of(_load_wf(edit)) == _vae_of(wf):
            return {"ok": True, "made": False, "base": base, "tried": []}
        # 7판 r2: 같은 바탕이어도 예전 규칙으로 잘못 고른 VAE(예: ae.safetensors)가 든 틀이면 다시 만든다
        if exists and old.startswith("flux") and not base.startswith("flux"):
            return {"ok": True, "made": False, "base": old, "tried": []}   # 한 번 Flux 로 바꿨으면 뒤로 돌리지 않음
        os.makedirs(os.path.dirname(os.path.abspath(edit)), exist_ok=True)
        data = json.dumps(wf, ensure_ascii=False, indent=2).encode("utf-8")
        tmp = edit + ".cs-" + secrets.token_hex(4) + ".tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, edit)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        with open(mark, "w", encoding="utf-8") as f:
            json.dump({"base": base, "made_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "note": "차선우 앱이 스스로 만든 사진 고치기 틀(이 파일을 지우면 앱이 더는 바꿔 끼우지 않음)"},
                      f, ensure_ascii=False)
        if log:
            log("auto_prep_edit", made=1, swapped=int(exists))      # 모델 파일 이름은 적지 않는다(결정 47 · OF-PC-05)
        return {"ok": True, "made": True, "base": base, "tried": tried}


def edit_fail_text(tried):
    two = (tried + ["(두 번째 길 없음)"])[:2] if tried else ["사진 고치기 틀 만들기", "(두 번째 길 없음)"]
    return ("사진 고치기 틀을 스스로 만들지 못했습니다. 해 본 것: ① " + two[0] + " ② " + two[1]
            + " — 본부장님이 하실 것 하나: 메인 PC 에서 ComfyUI 를 켜 주세요(켜지면 제가 바로 틀을 만들고 이어서 고칩니다).")


# ---------------------------------------------------------------- FFmpeg
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
FFMPEG_DIR = "C:/VTM/tools/ffmpeg"
_FF = {"state": "idle", "pct": 0, "error": "", "path": ""}
_FF_LOCK = threading.Lock()


def find_ffmpeg(configured="", root=FFMPEG_DIR):
    if configured and os.path.isfile(configured):
        return configured
    w = shutil.which(configured or "ffmpeg")
    if w:
        return w
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    hits = sorted(glob.glob(os.path.join(root, "**", "bin", exe), recursive=True))
    return hits[0] if hits else ""


def ffmpeg_status():
    with _FF_LOCK:
        return dict(_FF)


def _install_ffmpeg(cfg, log, url, root):
    part = os.path.join(root, "_ffmpeg.zip.part")
    try:
        os.makedirs(root, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:   # noqa: S310 (고정 https 주소)
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                got += len(b)
                if got > 400 * 1024 * 1024:
                    raise RuntimeError("너무 큼")
                with _FF_LOCK:
                    _FF["pct"] = int(got * 100 / total) if total else 0
        with zipfile.ZipFile(part) as z:
            for m in z.namelist():
                p = os.path.realpath(os.path.join(root, m))
                if not p.startswith(os.path.realpath(root) + os.sep):
                    raise RuntimeError("압축 안 경로가 안전하지 않음")
            z.extractall(root)
        exe = find_ffmpeg("", root)
        if not exe:
            raise RuntimeError("풀었지만 ffmpeg 실행 파일이 안 보임")
        if os.name != "nt":
            os.chmod(exe, 0o755)
        subprocess.run([exe, "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=True)
        cfg["media_edit"]["ffmpeg"] = exe     # 다음 편집 호출 때 새 경로로 편집 도구가 다시 뜬다
        with _FF_LOCK:
            _FF.update(state="done", pct=100, path=exe, error="")
        if log:
            log("auto_prep_ffmpeg", ok=1)
    except Exception as e:  # noqa
        with _FF_LOCK:
            _FF.update(state="failed", error=type(e).__name__ + ": " + str(e)[:200])
        if log:
            log("auto_prep_ffmpeg", ok=0, err=type(e).__name__)
    finally:
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass


def ensure_ffmpeg(cfg, log=None, url=FFMPEG_URL, root=FFMPEG_DIR, allow_download=None):
    """있으면 경로만 잡고, 없으면(윈도우) 뒤에서 받기 시작. 돌려줌 상태 dict."""
    me = cfg.get("media_edit") or {}
    found = find_ffmpeg(str(me.get("ffmpeg") or ""), root)
    if found:
        if not me.get("ffmpeg") or not os.path.isfile(str(me.get("ffmpeg"))):
            if not shutil.which(str(me.get("ffmpeg") or "ffmpeg")):
                me["ffmpeg"] = found
        with _FF_LOCK:
            _FF.update(state="done", pct=100, path=found)
        return ffmpeg_status()
    if allow_download is None:
        allow_download = os.name == "nt"
    with _FF_LOCK:
        if _FF["state"] == "running" or not allow_download:
            return dict(_FF)
        _FF.update(state="running", pct=0, error="")
    threading.Thread(target=_install_ffmpeg, args=(cfg, log, url, root), name="auto-ffmpeg", daemon=True).start()
    return ffmpeg_status()


# ---------------------------------------------------------------- 8판 그림 노드·탐지 모델(덧붙임 2)
_NODES = {"state": "idle", "done": [], "tried": []}
_NODES_LOCK = threading.Lock()


def _https_get(url, dest, allow_http_origin="", limit=1 << 30):
    """https 만(시험 출처 하나 예외). .part 에 받고 다 받으면 이름 바꿈."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" and not (allow_http_origin and url.startswith(allow_http_origin.rstrip("/") + "/")):
        raise RuntimeError("https 아님")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:   # noqa: S310 (설정의 고정 주소)
            got = 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                got += len(b)
                if got > limit:
                    raise RuntimeError("너무 큼")
                f.write(b)
        os.replace(part, dest)
    finally:
        if os.path.exists(part):
            os.remove(part)


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            blk = f.read(1 << 20)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


KO_NAME = {"comfyui-gguf": "가벼운 모델 읽기 노드", "comfyui-impact-pack": "얼굴 다듬기 노드", "comfyui-impact-subpack": "얼굴·손 찾기 노드",
           "face_yolov8m.pt": "얼굴 찾기 모델", "hand_yolov8s.pt": "손 찾기 모델"}


def ko(name):
    return KO_NAME.get(str(name).lower(), "그림 엔진 부품")


def _node_list(t):
    """설치할 노드 목록 [(이름, 주소, 커밋)] — 커밋 고정이 없는 것은 받지 않는다."""
    out = []
    for n in [t.get("comfy_gguf_node")] + list(t.get("comfy_detailer_nodes") or []):
        if isinstance(n, dict) and re.fullmatch(r"[0-9a-f]{40}", str(n.get("commit") or "")) and \
                str(n.get("url") or "").startswith("https://"):
            out.append((str(n["url"]).rstrip("/").rsplit("/", 1)[-1], str(n["url"]), str(n["commit"])))
    return out


def plan_image_nodes(cfg):
    """사람 사진 준비 카드에 보일 「할 일」(아무것도 바꾸지 않음). 돌려줌 {nodes:[...], models:[...], pip:bool}."""
    t = cfg.get("tools") or {}
    cd = str(t.get("comfy_dir") or "")
    cn = os.path.join(cd, "custom_nodes")
    have = {x.lower() for x in (os.listdir(cn) if os.path.isdir(cn) else [])}
    nodes = [(nm, url, c) for nm, url, c in _node_list(t) if nm.lower() not in have]
    if not t.get("comfy_detailers", True):
        nodes = [x for x in nodes if x[0].lower() == "comfyui-gguf"]
    bdir = os.path.join(cd, "models", "ultralytics", "bbox")
    models = [src for src in (t.get("comfy_detector_sources") or []) if t.get("comfy_detailers", True)
              and isinstance(src, dict) and not os.path.isfile(os.path.join(bdir, str(src.get("file") or "")))]
    return {"nodes": [{"name": nm, "ko": ko(nm), "commit": c[:12]} for nm, _u, c in nodes],
            "models": [{"file": m.get("file"), "ko": ko(m.get("file")), "sha256": str(m.get("sha256") or "")[:12]} for m in models]}


def ensure_image_nodes(cfg, log=None, allow=None, allow_http_origin="", progress=None):
    """8판 r1: 사람 사진 흐름 준비 — **사용자 ✅ 받은 「사람 사진 준비」 카드 안에서만** 부른다(앱 켤 때 안 부름).
    ① 노드(ComfyUI-GGUF · Impact Pack · Impact Subpack)는 설정에 적힌 **커밋으로 고정**해 받는다(고정 없는 것은 안 받음)
       — git init → fetch --depth 1 <커밋> → checkout → 받은 커밋이 맞는지 확인. 그 노드의 requirements 는 ComfyUI 파이썬에.
    ② 탐지 모델은 safetensors 가 있으면 그것, .pt 만 있으면 **sha256 지문이 설정에 있어야** 받고, 받은 뒤 지문이 다르면 버린다.
    돌려줌 {done[], tried[], restart_needed}."""
    t = cfg.get("tools") or {}
    cd = str(t.get("comfy_dir") or "")
    if allow is None:
        allow = os.path.isabs(cd)
    res = {"done": [], "tried": [], "restart_needed": False}
    if not allow or not cd or not os.path.isdir(cd):
        res["tried"].append("그림 엔진 폴더를 찾지 못해 준비하지 않음")
        return res
    git = list(t.get("git_command") or []) or ["git"]
    cn = os.path.join(cd, "custom_nodes")
    eng_py = ""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("chaseonu_engines_ap", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                                         "engines.py"))
        em = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(em)
        eng_py = em.portable_python(cd)
    except Exception:  # noqa
        eng_py = ""

    def run(args, timeout=900):
        return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)

    def clone_pinned(name, url, commit, extra_pip=None):
        target = os.path.join(cn, name)
        if os.path.isdir(target):
            return False
        os.makedirs(cn, exist_ok=True)
        # 받는 동안은 custom_nodes 밖 임시 폴더(ComfyUI 가 덜 받은 폴더를 노드로 읽지 않게), 실패하면 치움
        tmp = os.path.join(cd, ".chaseonu_tmp_" + name)
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            for step in (git + ["init", "-q", tmp], git + ["-C", tmp, "remote", "add", "origin", url],
                         git + ["-C", tmp, "fetch", "-q", "--depth", "1", "origin", commit],
                         git + ["-C", tmp, "checkout", "-q", "--detach", "FETCH_HEAD"]):
                if run(step).returncode != 0:
                    raise RuntimeError("받지 못함")
            head = run(git + ["-C", tmp, "rev-parse", "HEAD"]).stdout.decode("utf-8", "replace").strip()
            if head != commit:
                raise RuntimeError("받은 판이 고정한 판과 다름")
            os.replace(tmp, target)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        req = os.path.join(target, "requirements.txt")
        if eng_py and (os.path.isfile(req) or extra_pip):
            try:
                p = run([eng_py, "-s", "-m", "pip", "install", "--disable-pip-version-check"] +
                        (["-r", req] if os.path.isfile(req) else []) + list(extra_pip or []), 1800)
                if p.returncode != 0:
                    res["tried"].append(f"{ko(name)} 필요한 꾸러미 설치 — 오류로 끝남")
            except (OSError, subprocess.TimeoutExpired):
                res["tried"].append(f"{ko(name)} 필요한 꾸러미 설치 — 시간 초과 또는 실행 오류")
        return True

    plan = plan_image_nodes(cfg)
    want = {n["name"].lower() for n in plan["nodes"]}
    for i, (nm, url, commit) in enumerate(_node_list(t)):
        if nm.lower() not in want:
            continue
        if progress:
            progress(i, len(want) + len(plan["models"]), f"{ko(nm)} 받는 중")
        try:
            if clone_pinned(nm, url, commit, ["gguf"] if nm.lower() == "comfyui-gguf" else None):
                res["done"].append(f"{ko(nm)} 설치(판 고정)")
                res["restart_needed"] = True
        except Exception as e:  # noqa
            res["tried"].append(f"{ko(nm)} 설치 — {str(e)[:60]}")
    bdir = os.path.join(cd, "models", "ultralytics", "bbox")
    for src in t.get("comfy_detector_sources") or []:
        fn = str(src.get("file") or "")
        if fn not in {m["file"] for m in plan["models"]}:
            continue
        sha = str(src.get("sha256") or "").lower()
        if not re.fullmatch(r"[0-9A-Za-z._-]{1,80}\.(pt|safetensors)", fn):
            continue
        if fn.endswith(".pt") and not re.fullmatch(r"[0-9a-f]{64}", sha):
            res["tried"].append(f"{ko(fn)} — 지문이 설정에 없어 받지 않음")
            continue
        dest = os.path.join(bdir, fn)
        try:
            _https_get(str(src.get("url") or ""), dest + ".chk", allow_http_origin, 300 << 20)
            if sha and _sha256(dest + ".chk") != sha:
                os.remove(dest + ".chk")
                raise RuntimeError("받은 파일 지문이 다름")
            os.replace(dest + ".chk", dest)
            res["done"].append(f"{ko(fn)} 받기(지문 확인)")
        except Exception as e:  # noqa
            res["tried"].append(f"{ko(fn)} 받기 — {str(e)[:60]}")
    with _NODES_LOCK:
        _NODES.update(state="done", done=res["done"], tried=res["tried"])
    if log:
        log("prep_people", done=len(res["done"]), failed=len(res["tried"]))
    return res


def start(app):
    """앱 시작 때 한 번: 뒤에서 조용히 준비(ComfyUI 가 늦게 켜져도 몇 번 다시 본다)."""
    def run():
        t = app.cfg["tools"]
        try:
            if (app.cfg.get("media_edit") or {}).get("enabled"):
                ensure_ffmpeg(app.cfg, app.log)
        except Exception as e:  # noqa
            app.log("auto_prep_error", what="ffmpeg", err=type(e).__name__)
        # 8판 r1: 바깥 노드·모델 설치는 앱 켤 때 하지 않는다(✅ 받은 「사람 사진 준비」 카드 안에서만)
        if app.engines.outside():      # 결정 13: 엔진이 이 PC 밖이면 켤 때 묻지 않는다 — 사진 고치기 카드의 ✅ 뒤에 만든다
            return
        for i in range(10):
            try:
                r = ensure_edit_workflow(t, app.log)
                if r["ok"]:
                    break
            except Exception as e:  # noqa
                app.log("auto_prep_error", what="edit", err=type(e).__name__)
            time.sleep(30)
    threading.Thread(target=run, name="auto-prep", daemon=True).start()
