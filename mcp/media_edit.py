#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 media_edit — 메인 PC FFmpeg 로 「정해진 편집만」(0원). 새 편집 도구는 들이지 않는다.

사용: python media_edit.py --out-dir "C:\\VTM\\chaseonu\\손\\편집" --allow-dir <입력 허용 폴더> [--allow-dir ...]
                         [--ffmpeg C:\\...\\ffmpeg.exe] [--ffprobe ...] [--timeout 600]

작업(op): video_trim · video_concat · video_resize · video_audio · audio_loudnorm · video_subtitles · video_speed ·
          video_snapshot · image_crop · image_resize · image_convert · image_concat
- 각 도구는 mode="plan"(기본) 이면 실행하지 않고 「카드용 요약」(입력·할 일 한 줄·출력 이름·명령 원문·plan_id)만 돌려준다.
  mode="run" + 같은 인자 + plan 이 준 output_name·plan_id 일 때만 실제로 돈다(✅ 카드 뒤 서버가 부름).
- 입력은 허용 폴더 안 파일만(링크·폴더 밖 거부). 출력은 편집 폴더에 늘 새 이름(ed_날짜_시각_무작위.확장자),
  ffmpeg -n(덮어쓰기 금지) — 원본은 절대 덮어쓰지 않는다.
- ffmpeg 가 없으면 need_install 구조 데이터 — 앱(auto_prep, 7판)이 이걸 받고 스스로 깐다.
- 로그·오류 출력에 파일 내용·자막 글을 쓰지 않는다.
- 5판 B: result_download — 클링·탑뷰 결과 주소(서버가 이번 답의 결과 글에 그대로 있던 주소인지 먼저 확인)를 편집 폴더로
  내려받기(크레딧 0, ✅ 뒤에만). https 만(시험은 --allow-local-http 로 127.0.0.1 만), 사설망 주소 거부, 크기 상한.
- --deny-dir: 허용 폴더 안이어도 막는 곳(토큰 폴더 data/connectors 등).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
SUB_EXT = {".srt", ".ass", ".vtt"}
OUT_NAME_RX = re.compile(r"^ed_\d{8}_\d{6}_[0-9a-f]{8}\.(mp4|m4a|mp3|wav|png|jpg|webp)$")

PRESETS = {   # 비율 이름 → (가로, 세로)
    "9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080),
    "2k_9:16": (1440, 2560), "2k_16:9": (2560, 1440),
}

INSTALL_INFO = {
    "need_install": True,
    "message": "이 PC 에 FFmpeg 가 없습니다(앱이 스스로 받아 깝니다).",
    "official": [
        {"title": "FFmpeg 공식 내려받기 안내(윈도우 빌드 연결)", "url": "https://ffmpeg.org/download.html"},
        {"title": "윈도우 빌드(공식 안내에 연결된 gyan.dev)", "url": "https://www.gyan.dev/ffmpeg/builds/"},
    ],
    "package": "ffmpeg-release-essentials.zip",
    "size_note": "약 80~100MB(추정 — 내려받는 화면의 숫자를 따름)",
    "install_path": "C:\\VTM\\tools\\ffmpeg\\bin\\ffmpeg.exe",
    "steps": ["공식 안내 주소에서 release essentials zip 내려받기", "C:\\VTM\\tools\\ffmpeg 에 풀기",
              "config tools.ffmpeg 에 bin\\ffmpeg.exe 경로 적기(또는 PATH)", "차선우 앱 다시 시작"],
}

MODE_PROP = {"mode": {"type": "string", "enum": ["plan", "run"],
                      "description": "plan=카드용 요약만(기본), run=✅ 뒤 실행"},
             "output_name": {"type": "string", "description": "run 때 plan 이 준 출력 이름"},
             "plan_id": {"type": "string", "description": "run 때 plan 이 준 확인 값"}}


def _schema(props: dict, required: list) -> dict:
    p = dict(props)
    p.update(MODE_PROP)
    return {"type": "object", "properties": p, "required": required}


TOOLS = [
    {"name": "video_trim", "description": "영상 자르기(시작·끝 초).",
     "inputSchema": _schema({"input": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"}},
                            ["input", "start", "end"])},
    {"name": "video_concat", "description": "영상 여러 개 이어 붙이기(첫 영상 크기에 맞춤, 2~60개, 소리 없는 것은 빈 소리로).",
     "inputSchema": _schema({"inputs": {"type": "array", "items": {"type": "string"}}}, ["inputs"])},
    {"name": "video_resize", "description": "영상 크기·비율 바꾸기(9:16·16:9·1:1·2k_9:16=1440×2560·2k_16:9=2560×1440, 맞춤 pad/crop).",
     "inputSchema": _schema({"input": {"type": "string"}, "preset": {"type": "string", "enum": list(PRESETS)},
                             "fit": {"type": "string", "enum": ["pad", "crop"]}}, ["input", "preset"])},
    {"name": "video_audio", "description": "영상에 소리 넣기(add=섞기)·바꾸기(replace).",
     "inputSchema": _schema({"input": {"type": "string"}, "audio": {"type": "string"},
                             "how": {"type": "string", "enum": ["add", "replace"]}}, ["input", "audio"])},
    {"name": "audio_loudnorm", "description": "음량 맞추기(-14 LUFS). 영상·소리 파일 모두.",
     "inputSchema": _schema({"input": {"type": "string"}}, ["input"])},
    {"name": "video_subtitles", "description": "자막 파일(srt·ass·vtt) 영상에 굽기.",
     "inputSchema": _schema({"input": {"type": "string"}, "subtitles": {"type": "string"}}, ["input", "subtitles"])},
    {"name": "video_speed", "description": "영상 속도 바꾸기(0.25~4배).",
     "inputSchema": _schema({"input": {"type": "string"}, "factor": {"type": "number"}}, ["input", "factor"])},
    {"name": "video_snapshot", "description": "영상 화면 한 장 캡처(초).",
     "inputSchema": _schema({"input": {"type": "string"}, "at": {"type": "number"}}, ["input", "at"])},
    {"name": "image_crop", "description": "이미지 자르기(x·y·가로·세로 픽셀).",
     "inputSchema": _schema({"input": {"type": "string"}, "x": {"type": "integer"}, "y": {"type": "integer"},
                             "width": {"type": "integer"}, "height": {"type": "integer"}},
                            ["input", "x", "y", "width", "height"])},
    {"name": "image_resize", "description": "이미지 크기 바꾸기(가로 또는 세로 하나만 주면 비율 유지).",
     "inputSchema": _schema({"input": {"type": "string"}, "width": {"type": "integer"}, "height": {"type": "integer"}},
                            ["input"])},
    {"name": "image_convert", "description": "이미지 형식 바꾸기(png·jpg·webp).",
     "inputSchema": _schema({"input": {"type": "string"}, "format": {"type": "string", "enum": ["png", "jpg", "webp"]}},
                            ["input", "format"])},
    {"name": "image_concat", "description": "이미지 여러 장 이어 붙이기(가로·세로, 2~12장).",
     "inputSchema": _schema({"inputs": {"type": "array", "items": {"type": "string"}},
                             "direction": {"type": "string", "enum": ["horizontal", "vertical"]}}, ["inputs"])},
    {"name": "result_download", "description": "클링·탑뷰가 준 결과 주소(영상·그림·소리)를 편집 폴더로 내려받기(크레딧 0). "
                                               "이번 답의 클링·탑뷰 결과 글에 그대로 있던 주소만.",
     "inputSchema": _schema({"url": {"type": "string"}}, ["url"])},
]
DL_EXT = {".mp4", ".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav", ".m4a"}
DL_CTYPE = {"video/mp4": ".mp4", "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
            "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mp4": ".m4a"}


class _PinnedHTTP(http.client.HTTPConnection):
    """검사한 IP 로만 접속(Host 머리글은 원래 이름)."""

    def __init__(self, host, port, ip, **kw):
        super().__init__(host, port, **kw)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    """검사한 IP 로만 접속하고, 인증서는 원래 이름(SNI·호스트 확인)으로 본다."""

    def __init__(self, host, port, ip, context=None, **kw):
        super().__init__(host, port, context=context, **kw)
        self._ip, self._ctx = ip, context or ssl.create_default_context()

    def connect(self):
        raw = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._ctx.wrap_socket(raw, server_hostname=self.host)


class Editor:
    def __init__(self, out_dir, allow_dirs, ffmpeg="", ffprobe="", timeout=600.0, deny_dirs=None,
                 download_max_mb=500.0, allow_local_http=False, any_input=False):
        self.any_input = bool(any_input)      # 결정 35: 바탕화면·다운로드 등 어느 폴더의 영상·그림이든 읽는다(결과는 언제나 out_dir, 원본은 그대로)
        self.out_dir = os.path.abspath(out_dir)
        self.allow_dirs = [os.path.realpath(d) for d in (allow_dirs or []) if d]
        self.deny_dirs = [os.path.realpath(d) for d in (deny_dirs or []) if d]
        self.download_max = int(float(download_max_mb) * 1024 * 1024)
        self.allow_local_http = bool(allow_local_http)
        self.ffmpeg = ffmpeg or shutil.which("ffmpeg") or ""
        if self.ffmpeg and not os.path.isfile(self.ffmpeg):
            self.ffmpeg = shutil.which(self.ffmpeg) or ""
        if ffprobe:
            self.ffprobe = ffprobe if os.path.isfile(ffprobe) else (shutil.which(ffprobe) or "")
        elif self.ffmpeg:
            cand = os.path.join(os.path.dirname(self.ffmpeg), "ffprobe" + (".exe" if os.name == "nt" else ""))
            self.ffprobe = cand if os.path.isfile(cand) else (shutil.which("ffprobe") or "")
        else:
            self.ffprobe = ""
        self.timeout = timeout

    # ----- 공용 -----
    def available(self) -> bool:
        return bool(self.ffmpeg) and os.path.isfile(self.ffmpeg)

    def need_install(self):
        if not self.available():
            return {"text": INSTALL_INFO["message"], "structured": dict(INSTALL_INFO, summary="FFmpeg 없음 — 앱이 스스로 깖")}
        return None

    def src(self, path, kinds) -> str:
        if not isinstance(path, str) or not path or "\x00" in path:
            raise base.ToolError("입력 파일 경로가 맞지 않습니다", "입력 경로 오류")
        if os.path.islink(path):
            raise base.ToolError("바로가기(링크) 파일은 쓰지 않습니다", "링크 거부")
        rp = os.path.realpath(path)
        if not self.any_input and not any(rp.startswith(d.rstrip(os.sep) + os.sep) for d in self.allow_dirs):
            raise base.ToolError("허용 폴더 안의 파일만 편집할 수 있습니다", "허용 폴더 밖")
        if any(rp == d or rp.startswith(d.rstrip(os.sep) + os.sep) for d in self.deny_dirs):
            raise base.ToolError("여기는 손댈 수 없습니다", "막힌 곳")
        if not os.path.isfile(rp):
            raise base.ToolError("입력 파일이 없습니다", "입력 없음")
        if os.path.splitext(rp)[1].lower() not in kinds:
            raise base.ToolError("이 작업에 맞지 않는 파일 형식입니다", "형식 오류")
        return rp

    def new_name(self, ext) -> str:
        return "ed_" + _dt.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(4) + ext

    def out_path(self, name) -> str:
        if not OUT_NAME_RX.match(name or ""):
            raise base.ToolError("출력 이름이 맞지 않습니다", "출력 이름 오류")
        os.makedirs(self.out_dir, exist_ok=True)
        p = os.path.join(self.out_dir, name)
        if os.path.exists(p):
            raise base.ToolError("같은 이름의 출력이 이미 있습니다(덮어쓰지 않음)", "출력 이미 있음")
        return p

    def probe(self, path) -> dict:
        if not self.ffprobe:
            return {}
        try:
            r = subprocess.run([self.ffprobe, "-v", "error", "-show_entries",
                                "format=duration:stream=codec_type,width,height,avg_frame_rate,r_frame_rate", "-of", "json", path],
                               capture_output=True, timeout=60)
            j = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
        except Exception:
            return {}
        out = {"duration": None, "width": None, "height": None, "has_audio": False, "has_video": False}
        rate = ""
        try:
            out["duration"] = round(float(j.get("format", {}).get("duration")), 3)
        except (TypeError, ValueError):
            pass
        for s in j.get("streams", []):
            if s.get("codec_type") == "video" and out["width"] is None:
                out["has_video"] = True
                out["width"], out["height"] = s.get("width"), s.get("height")
                rate = next((x for x in (str(s.get("avg_frame_rate") or ""), str(s.get("r_frame_rate") or "")) if 1 <= self.rate(x) <= 240), "")
            if s.get("codec_type") == "audio":
                out["has_audio"] = True
        if rate:                                      # 17판: 1초에 몇 장인지(원래 분수 그대로도 — 29.97 이 30 으로 뭉개지지 않게)
            out["fps"], out["rate"] = round(self.rate(rate), 3), rate
        return out

    @staticmethod
    def rate(x: str) -> float:
        a, _, b = str(x).partition("/")
        try:
            return float(a) / float(b or 1)
        except (ValueError, ZeroDivisionError):
            return 0.0

    @staticmethod
    def _sub_filter_path(p: str) -> str:
        s = p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        return "'" + s + "'"

    # ----- 계획 -----
    def build(self, op: str, a: dict, out_name: str | None = None) -> dict:
        """(입력 목록, 할 일 한 줄, 확장자, ffmpeg 인자(출력 자리 표시 {OUT})) — 실행 안 함."""
        V, A, I = VIDEO_EXT, AUDIO_EXT, IMAGE_EXT
        enc_v = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
        enc_a = ["-c:a", "aac", "-b:a", "192k"]
        if op == "video_trim":
            i = self.src(a.get("input"), V)
            s, e = float(a.get("start", -1)), float(a.get("end", -1))
            if s < 0 or e <= s or e - s > 6 * 3600:
                raise base.ToolError("시작·끝 초가 맞지 않습니다(끝 > 시작 ≥ 0)", "시간 오류")
            ins, line, ext = [i], f"{s:g}초 ~ {e:g}초 자르기", ".mp4"
            args = ["-i", i, "-ss", f"{s:g}", "-to", f"{e:g}"] + enc_v + enc_a
        elif op == "video_concat":
            lst = a.get("inputs")
            if not isinstance(lst, list) or not 2 <= len(lst) <= 60:
                raise base.ToolError("이어 붙일 영상은 한 번에 2~60개입니다. 더 많으면 나눠서 이은 뒤, 이은 것끼리 다시 이으세요", "개수 오류")
            ins = [self.src(x, V) for x in lst]
            pr = [self.probe(x) for x in ins]
            bad = [os.path.basename(x) for x, p in zip(ins, pr) if self.ffprobe and not p.get("has_video")]
            if bad:
                raise base.ToolError("파일이 깨졌습니다: " + ", ".join(bad) + " — 그 컷을 다시 뽑거나 빼고 이으세요", "깨진 파일")
            w, h = (pr[0].get("width") or 1920), (pr[0].get("height") or 1080)
            w, h = w - w % 2, h - h % 2               # 홀수 크기는 H.264 로 묶이지 않는다
            # 17판: 장면 속도는 컷들을 보고 — 모두 같으면 그대로, 다르면 가장 촘촘한 것(60 까지). 못 재면 30
            rates = sorted((p["fps"], p["rate"]) for p in pr if p.get("fps"))
            fps = ("60" if rates[-1][0] > 60 else rates[-1][1]) if rates else "30"
            mute = [k for k, p in enumerate(pr) if not p.get("has_audio")]
            audio = len(mute) < len(pr)               # 하나라도 소리가 있으면 살린다 — 소리 없는 컷에는 그 길이만큼 빈 소리
            if audio and any(not pr[k].get("duration") for k in mute):
                raise base.ToolError("소리 없는 영상의 길이를 재지 못해 소리를 맞춰 이을 수 없습니다", "길이 모름")
            fc, labels = [], []
            for k in range(len(ins)):
                if audio:
                    fc.append((f"anullsrc=r=48000:cl=stereo,atrim=0:{pr[k]['duration']:.3f}" if k in mute else f"[{k}:a:0]aresample=48000") + f",aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{k}]")
                fc.append(f"[{k}:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                          f"setsar=1,fps={fps},format=yuv420p,setpts=PTS-STARTPTS[v{k}]")
                labels.append(f"[v{k}]" + (f"[a{k}]" if audio else ""))
            fc.append("".join(labels) + f"concat=n={len(ins)}:v=1:a={1 if audio else 0}" + ("[v][a]" if audio else "[v]"))
            args = []
            for x in ins:
                args += ["-i", x]
            args += ["-filter_complex", ";".join(fc), "-map", "[v]"] + (["-map", "[a]"] if audio else []) + enc_v + \
                (enc_a if audio else [])
            line, ext = f"영상 {len(ins)}개 이어 붙이기({w}×{h} · {self.rate(fps):.4g}fps" + (", 소리 없음" if not audio else f", 소리 없는 {len(mute)}개에는 빈 소리" if mute else "") + \
                (", 비율이 다른 컷은 검은 여백" if any(p.get("width") and abs(p["width"] / p["height"] - w / h) > 0.02 for p in pr) else "") + ")", ".mp4"
        elif op == "video_resize":
            i = self.src(a.get("input"), V)
            pre = a.get("preset")
            if pre not in PRESETS:
                raise base.ToolError("비율은 9:16·16:9·1:1·2k_9:16·2k_16:9 중 하나입니다", "비율 오류")
            w, h = PRESETS[pre]
            fit = a.get("fit") or "pad"
            if fit == "crop":
                vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
            ins, line, ext = [i], f"{pre} {w}×{h} 로 바꾸기({'잘라 채움' if fit == 'crop' else '여백 채움'})", ".mp4"
            args = ["-i", i, "-vf", vf] + enc_v + ["-c:a", "copy"]
        elif op == "video_audio":
            i = self.src(a.get("input"), V)
            au = self.src(a.get("audio"), A | V)
            how = a.get("how") or "replace"
            ins = [i, au]
            if how == "add" and self.probe(i).get("has_audio"):
                args = ["-i", i, "-i", au, "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first[a]",
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy"] + enc_a
                line = "영상 소리에 새 소리 섞기"
            else:
                args = ["-i", i, "-i", au, "-map", "0:v", "-map", "1:a", "-c:v", "copy"] + enc_a + ["-shortest"]
                line = "영상 소리를 새 소리로 바꾸기" if how == "replace" else "소리 없는 영상에 소리 넣기"
            ext = ".mp4"
        elif op == "audio_loudnorm":
            i = self.src(a.get("input"), V | A)
            ins, line = [i], "음량 -14 LUFS 로 맞추기"
            if os.path.splitext(i)[1].lower() in V:
                args, ext = ["-i", i, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "copy"] + enc_a, ".mp4"
            else:
                args, ext = ["-i", i, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000"] + enc_a, ".m4a"
        elif op == "video_subtitles":
            i = self.src(a.get("input"), V)
            sb = self.src(a.get("subtitles"), SUB_EXT)
            ins, line, ext = [i, sb], "자막 파일 굽기", ".mp4"
            args = ["-i", i, "-vf", "subtitles=" + self._sub_filter_path(sb)] + enc_v + ["-c:a", "copy"]
        elif op == "video_speed":
            i = self.src(a.get("input"), V)
            f = float(a.get("factor") or 0)
            if not 0.25 <= f <= 4:
                raise base.ToolError("속도는 0.25~4배입니다", "속도 오류")
            at, r = [], f
            while r > 2.0:
                at.append("atempo=2.0")
                r /= 2.0
            while r < 0.5:
                at.append("atempo=0.5")
                r /= 0.5
            at.append(f"atempo={r:.6g}")
            has_a = self.probe(i).get("has_audio")
            ins, line, ext = [i], f"속도 {f:g}배", ".mp4"
            args = ["-i", i, "-vf", f"setpts=PTS/{f:g}"] + (["-af", ",".join(at)] + enc_a if has_a else ["-an"]) + enc_v
        elif op == "video_snapshot":
            i = self.src(a.get("input"), V)
            t = float(a.get("at", -1))
            if t < 0:
                raise base.ToolError("캡처할 초가 맞지 않습니다", "시간 오류")
            ins, line, ext = [i], f"{t:g}초 화면 한 장 캡처", ".png"
            args = ["-ss", f"{t:g}", "-i", i, "-frames:v", "1"]
            p = self.probe(i)
            if p.get("duration") and t > p["duration"] - 1.5 / (p.get("fps") or 24):      # 17판: 끝이나 그 너머면 마지막 장면(전에는 빈손으로 실패)
                line = "마지막 장면 한 장 캡처"
                args = ["-sseof", "-1", "-i", i, "-update", "1"]
        elif op == "image_crop":
            i = self.src(a.get("input"), I)
            x, y, w, h = (int(a.get(k, -1)) for k in ("x", "y", "width", "height"))
            if min(x, y) < 0 or w < 1 or h < 1 or w > 20000 or h > 20000:
                raise base.ToolError("자를 자리·크기가 맞지 않습니다", "자르기 오류")
            ext = os.path.splitext(i)[1].lower().replace(".jpeg", ".jpg")
            ext = ext if ext in (".png", ".jpg", ".webp") else ".png"
            ins, line = [i], f"({x},{y})에서 {w}×{h} 자르기"
            args = ["-i", i, "-vf", f"crop={w}:{h}:{x}:{y}", "-frames:v", "1"]
        elif op == "image_resize":
            i = self.src(a.get("input"), I)
            w, h = int(a.get("width") or -1), int(a.get("height") or -1)
            if (w < 1 and h < 1) or w > 20000 or h > 20000:
                raise base.ToolError("가로나 세로 중 하나는 주셔야 합니다", "크기 오류")
            ext = os.path.splitext(i)[1].lower().replace(".jpeg", ".jpg")
            ext = ext if ext in (".png", ".jpg", ".webp") else ".png"
            ins, line = [i], f"크기 {w if w > 0 else '비율'}×{h if h > 0 else '비율'} 로 바꾸기"
            args = ["-i", i, "-vf", f"scale={w if w > 0 else -1}:{h if h > 0 else -1}", "-frames:v", "1"]
        elif op == "image_convert":
            i = self.src(a.get("input"), I)
            fmt = a.get("format")
            if fmt not in ("png", "jpg", "webp"):
                raise base.ToolError("형식은 png·jpg·webp 중 하나입니다", "형식 오류")
            ins, line, ext = [i], f"{fmt} 형식으로 바꾸기", "." + fmt
            args = ["-i", i, "-frames:v", "1"] + (["-q:v", "2"] if fmt == "jpg" else [])
        elif op == "image_concat":
            lst = a.get("inputs")
            if not isinstance(lst, list) or not 2 <= len(lst) <= 12:
                raise base.ToolError("이어 붙일 이미지는 2~12장입니다", "개수 오류")
            ins = [self.src(x, I) for x in lst]
            d = a.get("direction") or "horizontal"
            first = self.probe(ins[0])
            if d == "vertical":
                W = first.get("width") or 1080
                sc = [f"[{k}:v]scale={W}:-2,format=rgba[i{k}]" for k in range(len(ins))]
                stack = "".join(f"[i{k}]" for k in range(len(ins))) + f"vstack=inputs={len(ins)}"
            else:
                H = first.get("height") or 1080
                sc = [f"[{k}:v]scale=-2:{H},format=rgba[i{k}]" for k in range(len(ins))]
                stack = "".join(f"[i{k}]" for k in range(len(ins))) + f"hstack=inputs={len(ins)}"
            args = []
            for x in ins:
                args += ["-i", x]
            args += ["-filter_complex", ";".join(sc) + ";" + stack, "-frames:v", "1"]
            ins, line, ext = ins, f"이미지 {len(ins)}장 {'세로' if d == 'vertical' else '가로'}로 이어 붙이기", ".png"
        else:
            raise base.ToolError("없는 편집입니다", "없는 편집")
        name = out_name or self.new_name(ext)
        if not name.endswith(ext):
            raise base.ToolError("출력 이름이 맞지 않습니다", "출력 이름 오류")
        return {"inputs": ins, "line": line, "ext": ext, "args": args, "output_name": name}

    @staticmethod
    def plan_id(op, a, out_name) -> str:
        keep = {k: v for k, v in a.items() if k not in ("mode", "output_name", "plan_id")}
        s = json.dumps([op, keep, out_name], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]

    def plan(self, op: str, a: dict) -> dict:
        """카드용 요약(실행 안 함)."""
        ni = self.need_install()
        if ni:
            return ni
        b = self.build(op, a)
        out_full = os.path.join(self.out_dir, b["output_name"])
        cmd = [os.path.basename(self.ffmpeg), "-hide_banner", "-n"] + b["args"] + [out_full]
        card = {"tool": op, "inputs": [os.path.basename(x) for x in b["inputs"]], "line": b["line"],
                "output_name": b["output_name"], "output_dir": self.out_dir,
                "plan_id": self.plan_id(op, a, b["output_name"]), "command": cmd}
        return {"text": f"[편집 계획] {', '.join(card['inputs'])} → {b['line']} → {b['output_name']}",
                "structured": {"summary": "편집 계획(✅ 뒤 실행)", "card": card, "needs_confirm": True}}

    def run(self, op: str, a: dict) -> dict:
        """✅ 뒤에만. plan 이 준 output_name·plan_id 가 같아야 한다."""
        ni = self.need_install()
        if ni:
            return ni
        out_name, pid = a.get("output_name"), a.get("plan_id")
        if not out_name or not pid or pid != self.plan_id(op, a, out_name):
            raise base.ToolError("확인한 계획과 다릅니다 — 다시 계획부터 해 주세요", "계획 불일치")
        b = self.build(op, a, out_name)
        out = self.out_path(out_name)
        for x in b["inputs"]:
            if os.path.realpath(x) == os.path.realpath(out):
                raise base.ToolError("원본에 덮어쓸 수 없습니다", "원본 덮어쓰기 거부")
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-n"] + b["args"] + [out]
        try:
            r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self.timeout,
                               **({"creationflags": 0x08000000} if os.name == "nt" else {}))
        except subprocess.TimeoutExpired:
            raise base.ToolError("편집 시간이 너무 오래 걸려 멈췄습니다", "편집 시간 초과")
        if r.returncode != 0 or not os.path.isfile(out):
            raise base.ToolError("편집에 실패했습니다(FFmpeg 오류)", "편집 실패")
        info = self.probe(out)
        info["bytes"] = os.path.getsize(out)
        return {"text": f"편집을 마쳤습니다: {out_name}",
                "structured": {"summary": "편집 완료", "output_name": out_name, "output_dir": self.out_dir,
                               "info": info}}

    # ----- 5판 B: 결과 내려받기(크레딧 0) -----
    def _check_url(self, url: str):
        if not isinstance(url, str) or len(url) > 2000 or any(c.isspace() for c in url):
            raise base.ToolError("주소가 맞지 않습니다", "주소 오류")
        u = urllib.parse.urlsplit(url)
        if u.username or u.password or not u.hostname:
            raise base.ToolError("주소가 맞지 않습니다", "주소 오류")
        local_ok = self.allow_local_http and u.scheme == "http" and u.hostname == "127.0.0.1"
        if u.scheme != "https" and not local_ok:
            raise base.ToolError("https 주소만 내려받습니다", "https 아님")
        ip0 = "127.0.0.1" if local_ok else None
        if not local_ok:
            try:
                infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
            except OSError:
                raise base.ToolError("주소에 닿지 않습니다", "주소 못 찾음")
            for inf in infos:
                ip = ipaddress.ip_address(inf[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                    raise base.ToolError("내부망 주소는 내려받지 않습니다", "내부망 거부")
            ip0 = infos[0][4][0]
        ext = os.path.splitext(u.path)[1].lower().replace(".jpeg", ".jpg")
        self._last_ip = ip0          # 5판 REWORK: 검사한 IP 로 바로 접속(주소를 다시 풀지 않음 — 다시 묶기 틈 없앰)
        return u, (ext if ext in DL_EXT else "")

    def download_plan(self, a: dict) -> dict:
        u, ext = self._check_url(a.get("url"))
        if not ext:
            raise base.ToolError("주소 끝에 파일 형식(mp4·png·jpg·webp·mp3·wav·m4a)이 없어 내려받지 않습니다", "형식 모름")
        name = a.get("output_name") or self.new_name(ext)
        card = {"tool": "result_download", "inputs": [u.hostname], "line": f"결과 내려받기({u.hostname}) — 크레딧 0",
                "output_name": name, "output_dir": self.out_dir, "url": a.get("url"),
                "max_mb": round(self.download_max / 1048576), "plan_id": self.plan_id("result_download", a, name)}
        return card

    def download_run(self, a: dict) -> dict:
        out_name, pid = a.get("output_name"), a.get("plan_id")
        if not out_name or not pid or pid != self.plan_id("result_download", a, out_name):
            raise base.ToolError("확인한 계획과 다릅니다 — 다시 계획부터 해 주세요", "계획 불일치")
        self.download_plan(a)
        out = self.out_path(out_name)
        part = out + ".part"
        url = a.get("url")
        t0 = time.time()
        for _hop in range(4):
            u, _ = self._check_url(url)
            port = u.port or (443 if u.scheme == "https" else 80)
            c = (_PinnedHTTPS(u.hostname, port, self._last_ip, timeout=60, context=ssl.create_default_context())
                 if u.scheme == "https" else _PinnedHTTP(u.hostname, port, self._last_ip, timeout=60))
            c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers={"User-Agent": "chaseonu-app/5"})
            r = c.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urllib.parse.urljoin(url, r.getheader("Location"))
                c.close()
                continue
            break
        else:
            raise base.ToolError("주소가 너무 여러 번 넘어갑니다", "넘김 많음")
        try:
            if r.status != 200:
                raise base.ToolError(f"내려받지 못했습니다(상태 {r.status})", "내려받기 실패")
            cl = r.getheader("Content-Length")
            if cl and cl.isdigit() and int(cl) > self.download_max:
                raise base.ToolError("파일이 너무 큽니다", "파일 큼")
            n = 0
            with open(part, "xb") as f:
                while True:
                    b = r.read(1024 * 256)
                    if not b:
                        break
                    n += len(b)
                    if n > self.download_max or time.time() - t0 > self.timeout:
                        raise base.ToolError("파일이 너무 크거나 오래 걸려 멈췄습니다", "내려받기 멈춤")
                    f.write(b)
            os.replace(part, out)
        finally:
            c.close()
            if os.path.exists(part):
                os.remove(part)   # 받다 만 조각(이 도구가 방금 만든 .part)만
        info = self.probe(out)
        info["bytes"] = os.path.getsize(out)
        return {"text": f"내려받았습니다: {out_name}",
                "structured": {"summary": "내려받기 완료", "output_name": out_name, "output_dir": self.out_dir,
                               "path": out, "info": info}}

    def handler(self, op):
        def fn(a):
            if op == "result_download":
                if a.get("mode") == "run":
                    return self.download_run(a)
                card = self.download_plan(a)
                return {"text": f"[내려받기 계획] {card['line']} → {card['output_name']}",
                        "structured": {"summary": "내려받기 계획(✅ 뒤 실행)", "card": card, "needs_confirm": True}}
            return self.run(op, a) if (a.get("mode") == "run") else self.plan(op, a)
        return fn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--allow-dir", action="append", required=True)
    ap.add_argument("--ffmpeg", default="")
    ap.add_argument("--ffprobe", default="")
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--deny-dir", action="append")
    ap.add_argument("--download-max-mb", type=float, default=500.0)
    ap.add_argument("--allow-local-http", choices=["0", "1"], default="0", help="시험 전용: http://127.0.0.1 내려받기 허용")
    ap.add_argument("--any-input", choices=["0", "1"], default="0")
    ns = ap.parse_args()
    ed = Editor(ns.out_dir, ns.allow_dir, ns.ffmpeg, ns.ffprobe, ns.timeout, ns.deny_dir or [], ns.download_max_mb,
                ns.allow_local_http == "1", ns.any_input == "1")
    base.serve("chaseonu-media-edit", "5", TOOLS, {t["name"]: ed.handler(t["name"]) for t in TOOLS})


if __name__ == "__main__":
    main()
