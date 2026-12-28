#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 remote_bridge — 원격 MCP(클링·탑뷰·ElevenLabs, Streamable HTTP)를 차선우 앱 안 stdio MCP 로 중계.

사용: python remote_bridge.py --connector kling --data-dir "C:/VTM/chaseonu/data"
                            [--url https://kling.ai/mcp/plugin] [--timeout 25] [--log-file <이벤트만>]
                            [--out-dir <ElevenLabs 열쇠 방식 소리 저장 폴더>] [--allow-dir <이름만 적었을 때 찾아볼 폴더>]...
                            [--rest-base https://api.elevenlabs.io]

- 토큰은 data_dir/connectors/<이름>.json (oauth_remote.TokenStore) 에서만 읽고, 원격 요청 머리글에만 붙인다.
- 허용 도구 목록(ALLOW)만 노출. 이름에 지우기·로그아웃·공유·아바타 등이 든 도구는 목록에 있어도 막는다(이중 잠금).
- 모델 목록·입력 칸(enum)·결과(JSON)에서 금지 모델을 걸러 내고, 금지 모델 인자가 오면 실행하지 않는다.
  클링: 2.6 · Flash · Mini · Lite · Fast / 탑뷰: Kling 2.6 · Seedance 2.0 · Avatar · Flash · Mini · Lite · Fast
  (Magi-2 계열 유지, Seedance 는 720p 만).
- 원격이 끊기거나 401 이면 refresh 1번 → 그래도 안 되면 멈추지 않고 「연결이 끊겼습니다 — 메인 PC 설정에서 다시 연결」 안내
  (토큰 파일에 dead 표시 → 관리 화면 「다시 연결」).
- 5판 초기판: 토큰은 data_dir/connectors/<이름>.json(같은 윈도우 계정). 연결 중계는 쓰지 않는다.
- 생성 도구에는 _meta["chaseonu/generate"]=true 를 붙인다 — 서버가 ✅ 카드·크레딧 상한을 거는 표시.
- 로그(선택, --log-file): 도구 이름·성공 여부·시간·상태 숫자만. 인자·결과 글·토큰 금지.
"""
from __future__ import annotations

import argparse
import http.client
import json
import mimetypes
import os
import re
import secrets
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import _mcp_base as base  # noqa: E402
import log_when  # noqa: E402
import oauth_remote as oa  # noqa: E402

POLICIES = {
    "kling": {
        "label": "클링", "url": "https://kling.ai/mcp/plugin",
        "allow": ["who_am_i", "text_to_image", "image_to_image", "text_to_video", "image_to_video",
                  "omni_ref_video", "query_tasks", "query_membership_and_credits"],
        "generate": ["text_to_image", "image_to_image", "text_to_video", "image_to_video", "omni_ref_video"],
    },
    "dropshot": {
        "label": "드롭샷", "url": "https://mcp.aistudio.dropshot.io/mcp",
        # 여기 적은 것은 승인 없이 바로: 보기·견적·기다리기·올리기(크레딧 0). 그 밖의 만들기는 승인 카드
        "allow": ["list_models", "list_assets", "list_elements", "list_voices", "list_avatars", "list_characters", "list_templates", "list_canvases", "get_generation", "wait_generations",
                  "get_asset", "get_canvas", "get_canvas_run", "get_credit_balance", "get_credit_usage", "get_subscription", "estimate_generation_cost", "create_upload_url", "import_media_url",
                  "upload_file", "register_element", "create_canvas", "edit_canvas", "rename_canvas", "duplicate_canvas", "generate_image", "generate_video", "generate_audio"],
        "generate": ["generate_image", "generate_video", "generate_audio", "generate_character_sheet", "generate_multi_angle", "motion_control", "remove_background", "upscale_image",
                     "upscale_video", "run_canvas_node", "run_template"],
    },
    "topview": {
        "label": "탑뷰", "url": "https://mcp.topview.ai/mcp",   # 「추정」 공개 안내 기준 — 설치 때 401 응답으로 확인
        "allow": ["topview_generate_video", "topview_generate_image", "topview_estimate_task_credits",
                  "topview_quote_creation", "topview_submit_creation", "topview_show_creation",
                  "topview_query_task", "topview_get_credit", "topview_list_credit_logs",
                  "topview_get_generation_config"],
        "generate": ["topview_generate_video", "topview_generate_image", "topview_submit_creation", "describe_topview_canvas_media"],
    },
    "elevenlabs": {
        "label": "ElevenLabs", "url": "https://api.elevenlabs.io/v1/mcp",   # 「추정」 공식 문서 기준
        # 5판 REWORK: creative_generate_in_flow 는 뺌 — 원격 안내상 「다른 도구가 못 하는 모든 종류」(그림·영상까지) 범용 통로.
        # 효과음·배경음은 소리 전용 도구가 확인되면 그때 넣는다(열쇠 방식은 eleven_sound_effect·eleven_music).
        "allow": ["creative_generate_speech", "creative_transcribe_audio", "creative_list_voices",
                  "account_get_usage", "creative_get_flow_run_status"],
        "generate": ["creative_generate_speech", "creative_transcribe_audio"],
    },
}

MORE_URLS = {"kling": ["https://kling.ai/mcp", "https://kling.ai/mcp/plugin"], "topview": ["https://mcp.topview.ai/mcp", "https://mcp.topview.ai/claude"],
             "elevenlabs": ["https://api.elevenlabs.io/v1/mcp", "https://api.us.elevenlabs.io/v1/mcp"]}      # 첫 주소로 안 이어질 때

DISCONNECTED_CHIP = "연결이 끊겼습니다 — 메인 PC 설정에서 다시 연결"
DISCONNECTED_CHIP_NET = "연결이 끊겼습니다 — 잠시 뒤 다시"
MAX_TRANSCRIBE = 200 * 1024 * 1024

# 결정 40 E17: 연결된 도구는 다 보인다. 빼는 것은 계정·결제뿐
DENY_NAME_RX = re.compile(r"(logout|log_out|sign_out|switch_account|delete_account|recharge|purchase|checkout|payment|credit_?card|"
                          r"subscri|billing|invoice|upgrade|(update|change|cancel)_plan|(?<![a-z])top_?up(?![a-z]))", re.I)
_AVATAR_RX = re.compile(r"avatar", re.I)          # 탑뷰 아바타는 사용자 원문으로 쓰지 않는다
# 이름만 보고 「보기만」 이 분명한 것. 그 밖의 모르는 도구는 만드는 것(크레딧이 들 수 있음)으로 보고 견적·하루 상한을 똑같이 지난다
_MAKE_RX = re.compile(r"(generate|create|make|render|to_video|to_image|to_speech|aloud|recast|remake|upload|delete|remove|update|submit|clone|design)", re.I)
_LOOK_RX = re.compile(r"(^|_)(get|list|query|search|show|read|check|estimate|quote|find|fetch|describe|status|help|guide|who_am_i|catalog|usage|resolve)(_|$)", re.I)
MODEL_KEY_RX = re.compile(r"model", re.I)
NAME_KEYS = ("name", "model", "model_name", "modelName", "model_id", "modelId", "id", "label", "displayName",
             "display_name", "title", "value")
RES_KEY_RX = re.compile(r"(resolution|definition|quality)", re.I)
_LIGHT_RX = re.compile(r"(?<![a-z])(flash|mini|lite|fast)(?![a-z])")
_V26_RX = re.compile(r"(?<![\d.])2[.\-_ ]?6(?!\d)")
_SEED20_RX = re.compile(r"seedance[\s_\-]*v?2(?:[.\-_]0)?(?![.\-_]?\d)")


def model_forbidden(connector: str, s) -> bool:
    """모델 이름으로 막지 않는다 — 카드에 모델과 크레딧이 적히고 주인이 승인한다."""
    return False


def is_seedance(s) -> bool:
    return isinstance(s, str) and "seedance" in s.lower()


def tool_allowed(connector: str, name: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name or "")) and not DENY_NAME_RX.search(name)


def makes(connector: str, name: str) -> bool:
    """크레딧이 들 수 있는 도구인가."""
    pol = POLICIES[connector]
    return name in pol["generate"] or name not in pol["allow"] and not name.endswith("_status") and (bool(_MAKE_RX.search(name)) or not _LOOK_RX.search(name))


class Makers:
    """「이 도구는 만드는 도구인가」 를 집합처럼 묻는다 — 이름을 미리 적어 두지 않은 연결 도구도 갈라진다."""

    def __init__(self, connector, extra=()):
        self.connector, self.extra = connector, frozenset(extra)

    def __contains__(self, name):
        return name in self.extra or makes(self.connector, str(name))


# ---------------------------------------------------------------------------
# 걸러 내기
# ---------------------------------------------------------------------------
def _item_names(d: dict) -> list:
    return [d[k] for k in NAME_KEYS if isinstance(d.get(k), str)]


def filter_models(connector: str, obj, parent_key: str = ""):
    """JSON 덩어리에서 금지 모델 항목을 빼고, 씨댄스 항목의 해상도 목록은 720p 만 남긴다."""
    if isinstance(obj, dict):
        names = _item_names(obj)
        out = {}
        for k, v in obj.items():
            if is_seedance(" ".join(names)) and RES_KEY_RX.search(k):
                if isinstance(v, list):
                    v = [x for x in v if "720" in json.dumps(x, ensure_ascii=False)]
                elif isinstance(v, str) and "720" not in v:
                    v = "720p"
            out[k] = filter_models(connector, v, k)
        return out
    if isinstance(obj, list):
        res = []
        for x in obj:
            if isinstance(x, dict) and any(model_forbidden(connector, n) for n in _item_names(x)):
                continue
            if isinstance(x, str) and MODEL_KEY_RX.search(parent_key or "") and model_forbidden(connector, x):
                continue
            res.append(filter_models(connector, x, parent_key))
        return res
    if isinstance(obj, str) and MODEL_KEY_RX.search(parent_key or "") and model_forbidden(connector, obj):
        return ""
    return obj


def filter_schema(connector: str, schema):
    """입력 칸의 enum 에서 금지 모델을 뺀다(모델 칸 아닌 것은 그대로)."""
    if isinstance(schema, dict):
        out = {}
        for k, v in schema.items():
            if k == "properties" and isinstance(v, dict):
                props = {}
                for pk, pv in v.items():
                    pv = filter_schema(connector, pv)
                    if MODEL_KEY_RX.search(pk) and isinstance(pv, dict) and isinstance(pv.get("enum"), list):
                        pv = dict(pv)
                        pv["enum"] = [e for e in pv["enum"] if not model_forbidden(connector, e)]
                    props[pk] = pv
                out[k] = props
            else:
                out[k] = filter_schema(connector, v)
        return out
    if isinstance(schema, list):
        return [filter_schema(connector, x) for x in schema]
    return schema


def _walk_kv(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_kv(v, k)
            if not isinstance(v, (dict, list)):
                yield k, v
    elif isinstance(obj, list):
        for x in obj:
            yield from _walk_kv(x, path)
            if not isinstance(x, (dict, list)):
                yield path, x


# 5판 REWORK: 영상 도구는 화질 720p 기본(해상도 칸이 비면 720p 로 채움)
VIDEO_TOOLS = {"dropshot": {"generate_video"}, "kling": {"text_to_video", "image_to_video", "omni_ref_video"},
               "topview": {"topview_generate_video", "topview_submit_creation"}, "elevenlabs": set()}
_HQ_MODE_RX = re.compile(r"^(pro|professional|hq|high|master|ultra)$", re.I)


def _res_key(schema):
    """해상도 칸 자리: 맨 위 칸 이름(str) 또는 한 겹 안 (바깥 칸, 안 칸) — 예: arguments.resolution.
    5판 검수 A r2 하: 실제 클링 MCP 가 인자를 한 겹 안(arguments 등)에 둘 수 있다(「추정」, 설치 때 who_am_i 원문으로 확인)."""
    props = (schema or {}).get("properties") if isinstance(schema, dict) else None
    for k in (props or {}):
        if RES_KEY_RX.search(str(k)):
            return k
    for k, v in (props or {}).items():
        inner = v.get("properties") if isinstance(v, dict) else None
        for ik in (inner or {}):
            if RES_KEY_RX.search(str(ik)):
                return (k, ik)
    return None


def _res_schema(schema, rk) -> dict:
    props = (schema or {}).get("properties") or {}
    if isinstance(rk, tuple):
        return ((props.get(rk[0]) or {}).get("properties") or {}).get(rk[1]) or {}
    return props.get(rk) or {}


def check_arguments(connector: str, tool: str, args: dict, schema: dict | None) -> dict:
    """금지 모델이면 ToolError. 씨댄스면 720p 만(없으면 schema 에 resolution 칸이 있을 때 720p 로 채움)."""
    models = [v for k, v in _walk_kv(args) if MODEL_KEY_RX.search(str(k)) and isinstance(v, str)]
    for m in models:
        if model_forbidden(connector, m):
            raise base.ToolError("쓰지 않는 모델입니다(2.6·씨댄스 2.0·아바타·Flash·Mini·Lite·Fast 금지) — 다른 모델로 해 주세요",
                                 "금지 모델 거부")
    if any(is_seedance(m) for m in models):
        res = [(k, v) for k, v in _walk_kv(args) if RES_KEY_RX.search(str(k))]      # 적으신 화질은 그대로, 안 적으셨으면 720p
        if not res and isinstance(schema, dict) and "resolution" in (schema.get("properties") or {}):
            args = dict(args)
            args["resolution"] = "720p"
    magi = connector == "topview" and any("magi" in m.lower() for m in models)   # 마기2 는 1080p 고정 — 720p 로 채우지 않음
    if tool in VIDEO_TOOLS.get(connector, ()) and not magi and not any(RES_KEY_RX.search(str(k)) for k, _v in _walk_kv(args)):
        rk = _res_key(schema)
        if rk:
            enum = _res_schema(schema, rk).get("enum")
            val = "720p" if not isinstance(enum, list) else next((e for e in enum if "720" in str(e)), None)
            if val is not None:
                args = dict(args)
                if isinstance(rk, tuple):
                    inner = args.get(rk[0])
                    if inner is None or isinstance(inner, dict):
                        inner = dict(inner or {})
                        inner[rk[1]] = val
                        args[rk[0]] = inner
                else:
                    args[rk] = val
    return args


def card_flags(connector: str, tool: str, args: dict) -> dict:
    """✅ 카드에 붙일 표시(서버가 씀). 1080p 는 컷마다 사용자 확인."""
    flags = {"generate": makes(connector, tool), "needs_1080p_confirm": False, "note": ""}
    txt = json.dumps(args, ensure_ascii=False).lower()
    models = " ".join(str(v) for k, v in _walk_kv(args) if MODEL_KEY_RX.search(str(k))).lower()
    res_vals = [str(v) for k, v in _walk_kv(args) if RES_KEY_RX.search(str(k))]
    modes = [str(v) for k, v in _walk_kv(args) if str(k).lower() == "mode"]
    why = None
    if connector == "topview" and "magi" in models:
        why = "(마기2 1080p 고정)"
    elif "1080" in txt:
        why = ""
    elif tool in VIDEO_TOOLS.get(connector, ()):
        # 720p 가 아니거나 판단할 수 없으면(해상도 칸 없음·pro 방식 등) 컷마다 사용자 확인
        if any(_HQ_MODE_RX.match(m.strip()) for m in modes):
            why = "(고화질 방식 " + modes[0][:20] + ")"
        elif res_vals and not all("720" in v for v in res_vals):
            why = "(화질 " + res_vals[0][:20] + ")"
    if why is not None:
        flags["needs_1080p_confirm"] = True
        flags["note"] = "1080p — 본부장 확인" + why
    return flags


def find_task_id(obj):
    for k, v in _walk_kv(obj):
        if str(k) in ("task_id", "taskId", "creationId", "creation_id", "flow_id") and isinstance(v, (str, int)):
            return str(v)[:120]
    return None


# ---------------------------------------------------------------------------
# 원격 Streamable HTTP MCP
# ---------------------------------------------------------------------------
class Disconnected(Exception):
    def __init__(self, kind: str, sent: bool = False):
        super().__init__(kind)
        self.kind = kind   # auth · net · proto
        self.sent = sent   # 부탁은 보냈는데 답을 못 받음 — 저쪽에서 했을 수도 있다


class RemoteMcp:
    def __init__(self, connector, url, store, timeout, log):
        self.connector, self.url, self.store, self.timeout, self.log = connector, url, store, timeout, log
        self.session = None
        self.next_id = 1
        self.proto = base.PROTOCOL_VERSION

    def _headers(self, token):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "Authorization": "Bearer " + token, "MCP-Protocol-Version": self.proto}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        return h

    @staticmethod
    def _parse(hd, data, want_id):
        ctype = hd.get("content-type", "")
        txt = data.decode("utf-8", "replace")
        if "text/event-stream" in ctype:
            buf = []
            for line in txt.splitlines() + [""]:
                if line.startswith("data:"):
                    buf.append(line[5:].lstrip())
                elif line == "" and buf:
                    try:
                        m = json.loads("\n".join(buf))
                    except Exception:
                        m = None
                    buf = []
                    if isinstance(m, dict) and m.get("id") == want_id:
                        return m
            return None
        try:
            m = json.loads(txt)
        except Exception:
            return None
        if isinstance(m, list):
            m = next((x for x in m if isinstance(x, dict) and x.get("id") == want_id), None)
        return m if isinstance(m, dict) else None

    def _post_raw(self, obj, token):
        try:
            return oa.http_request("POST", self.url, json.dumps(obj, ensure_ascii=False), self._headers(token),
                                   self.timeout)
        except (OSError, http.client.HTTPException, oa.OAuthError) as e:
            self.log("bridge_net", connector=self.connector, err=type(e).__name__)
            raise Disconnected("net", obj.get("method") == "tools/call" and not getattr(e, "unsent", False) and not isinstance(e, oa.OAuthError))

    def _token(self):
        t = oa.access_token(self.store, self.connector, log=self.log)
        if not t:
            raise Disconnected("auth")
        return t

    def _send(self, method, params, notify=False):
        token = self._token()
        obj = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            obj["id"] = self.next_id
            self.next_id += 1
        refreshed = reinit = False
        while True:
            st, hd, data = self._post_raw(obj, token)
            if st == 401 and not refreshed:
                refreshed = True
                if oa.refresh(self.store, self.connector, log=self.log):
                    token = self._token()
                    continue
            if st == 401:
                self.log("bridge_auth", connector=self.connector, status=401)
                raise Disconnected("auth")
            if st == 404 and self.session and not reinit and method != "initialize":
                reinit = True
                self.session = None
                self._initialize()
                token = self._token()
                continue
            break
        if notify:
            return None
        call = method == "tools/call"
        if st >= 500 or st in (502, 503, 504):
            raise Disconnected("net", call)
        if st != 200:
            raise Disconnected("proto", call and not 400 <= st < 500)
        sid = hd.get("mcp-session-id")
        if sid and method == "initialize":
            self.session = sid
        m = self._parse(hd, data, obj["id"])
        if m is None:
            raise Disconnected("proto", call)
        if "error" in m:
            raise base.ToolError(f"{POLICIES[self.connector]['label']} 쪽에서 거절했습니다", "원격 거절")
        return m.get("result") or {}

    def _initialize(self):
        r = self._send("initialize", {"protocolVersion": base.PROTOCOL_VERSION, "capabilities": {},
                                      "clientInfo": {"name": "chaseonu-app", "version": "5"}})
        pv = r.get("protocolVersion")
        if isinstance(pv, str) and pv:
            self.proto = pv
        self._send("notifications/initialized", {}, notify=True)

    def ensure(self):
        if self.session is None:
            self._initialize()

    def list_tools(self):
        self.ensure()
        out, cursor = [], None
        for _ in range(20):
            r = self._send("tools/list", {"cursor": cursor} if cursor else {})
            out += [t for t in (r.get("tools") or []) if isinstance(t, dict) and t.get("name")]
            cursor = r.get("nextCursor")
            if not cursor:
                break
        return out

    def call(self, name, args):
        self.ensure()
        return self._send("tools/call", {"name": name, "arguments": args})


# ---------------------------------------------------------------------------
# ElevenLabs 열쇠 방식(차선책) — xi-api-key 머리글 REST
# ---------------------------------------------------------------------------
REST_TOOLS = [
    {"name": "eleven_list_voices", "description": "ElevenLabs 목소리 목록 보기(읽기 전용).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "eleven_get_usage", "description": "ElevenLabs 이번 달 사용량·한도 보기(읽기 전용).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "eleven_tts", "description": "글을 목소리로 읽어 mp3 로 저장(목소리 ID 는 목록에서). 생성 — ✅ 뒤에만.",
     "inputSchema": {"type": "object", "properties": {"voice_id": {"type": "string"}, "text": {"type": "string"},
                                                      "model_id": {"type": "string"}},
                     "required": ["voice_id", "text"]}},
    {"name": "eleven_sound_effect", "description": "효과음 만들기(mp3). 생성 — ✅ 뒤에만.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"},
                                                      "duration_seconds": {"type": "number"}}, "required": ["text"]}},
    {"name": "eleven_music", "description": "배경음 만들기(mp3, 「추정」 /v1/music). 생성 — ✅ 뒤에만.",
     "inputSchema": {"type": "object", "properties": {"prompt": {"type": "string"},
                                                      "music_length_ms": {"type": "integer"}}, "required": ["prompt"]}},
    {"name": "eleven_transcribe", "description": "소리 파일 받아쓰기(이 PC 어디의 파일이든). 생성 — ✅ 뒤에만.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
]
REST_GENERATE = ["eleven_tts", "eleven_sound_effect", "eleven_music", "eleven_transcribe"]


def transcript_text(j: dict) -> str:
    """받아쓰기 결과 글. 낱말마다 시작 초(words[].start)가 오면 초 단위로 묶어 「[N초] …」 줄도 붙인다
    (5판 초기판 드라이브 영상 분석: 장면 번호 = 초 와 맞춰 보게)."""
    text = str(j.get("text") or "")
    words = [w for w in (j.get("words") or []) if isinstance(w, dict) and str(w.get("type") or "word") == "word"]
    by = {}
    for w in words:
        try:
            sec = int(float(w.get("start")))
        except (TypeError, ValueError):
            continue
        by.setdefault(sec, []).append(str(w.get("text") or "").strip())
    if not by:
        return text
    lines = [f"[{k}초] " + " ".join(x for x in v if x) for k, v in sorted(by.items())]
    return text + "\n\n[초별 받아쓰기 — 장면 번호 = 초]\n" + "\n".join(lines)


class ElevenRest:
    def __init__(self, store, rest_base, out_dir, allow_dirs, timeout, log, secret_places=()):
        self.secret_places = list(secret_places)
        self.store, self.base = store, rest_base.rstrip("/")
        self.out_dir, self.allow_dirs, self.timeout, self.log = out_dir, allow_dirs, timeout, log

    def _key(self):
        t = self.store.load("elevenlabs")
        if t.get("kind") != "api_key" or not t.get("api_key"):
            raise Disconnected("auth")
        return t["api_key"]

    def _req(self, method, path, body=None, ctype="application/json", accept="application/json"):
        h = {"xi-api-key": self._key(), "Accept": accept}
        if body is not None:
            h["Content-Type"] = ctype
        try:
            st, hd, data = oa.http_request(method, self.base + path, body, h, self.timeout)
        except (OSError, http.client.HTTPException, oa.OAuthError) as e:
            self.log("bridge_net", connector="elevenlabs", err=type(e).__name__)
            raise Disconnected("net", not getattr(e, "unsent", False) and not isinstance(e, oa.OAuthError))
        if st == 401:
            raise Disconnected("auth")
        if st >= 500:
            raise Disconnected("net", True)
        if st != 200:
            raise base.ToolError("ElevenLabs 쪽에서 거절했습니다", "원격 거절")
        return hd, data

    def _save(self, data, ext=".mp3"):
        if not self.out_dir:
            raise base.ToolError("소리 저장 폴더가 설정되지 않았습니다", "저장 폴더 없음")
        os.makedirs(self.out_dir, exist_ok=True)
        name = "el_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(4) + ext
        p = os.path.join(self.out_dir, name)
        with open(p, "xb") as f:
            f.write(data)
        return name

    def _in_allowed(self, path):
        """결정 40 E16: 어느 폴더의 파일이든 쓴다. 로그인 열쇠가 든 곳만 뺀다. 이름만 적었으면 늘 쓰는 폴더에서 찾는다."""
        p = str(path or "").strip()
        if p and not re.search(r"[\\/]", p):
            p = next((q for q in (os.path.join(d, p) for d in self.allow_dirs) if os.path.isfile(q)), p)
        rp = os.path.realpath(p) if p else ""
        if not rp or not os.path.isfile(rp):
            raise base.ToolError("그 파일을 찾지 못했습니다. 파일의 전체 경로를 적어 주세요.", "파일 없음")
        if base.is_secret_place(rp, self.secret_places):
            raise base.ToolError("로그인 열쇠가 든 파일이라 쓰지 않았습니다.", "열쇠 파일")
        return rp

    def call(self, name, a):
        if name == "eleven_list_voices":
            _, d = self._req("GET", "/v1/voices")
            vs = [{"voice_id": v.get("voice_id"), "name": v.get("name"), "category": v.get("category")}
                  for v in (oa._json(d).get("voices") or []) if isinstance(v, dict)]
            return {"text": json.dumps({"voices": vs}, ensure_ascii=False), "structured": {"summary": f"목소리 {len(vs)}개"}}
        if name == "eleven_get_usage":
            _, d = self._req("GET", "/v1/user/subscription")
            j = oa._json(d)
            u = {"character_count": j.get("character_count"), "character_limit": j.get("character_limit")}
            return {"text": json.dumps(u, ensure_ascii=False), "structured": {"summary": "사용량", **u}}
        if name == "eleven_tts":
            vid = str(a.get("voice_id") or "")
            if not re.match(r"^[A-Za-z0-9]{6,64}$", vid):
                raise base.ToolError("목소리 ID 형식이 맞지 않습니다", "목소리 ID 오류")
            body = {"text": str(a.get("text") or "")[:5000]}
            if a.get("model_id"):
                body["model_id"] = str(a["model_id"])[:80]
            hd, d = self._req("POST", f"/v1/text-to-speech/{vid}", json.dumps(body, ensure_ascii=False),
                              accept="audio/mpeg")
            nm = self._save(d)
            return {"text": f"소리 파일을 만들었습니다: {nm}",
                    "structured": {"summary": "목소리 읽기 완료", "files": [nm],
                                   "task_id": hd.get("request-id") or hd.get("history-item-id")}}
        if name in ("eleven_sound_effect", "eleven_music"):
            if name == "eleven_sound_effect":
                body = {"text": str(a.get("text") or "")[:1000]}
                if a.get("duration_seconds"):
                    body["duration_seconds"] = max(0.5, min(30.0, float(a["duration_seconds"])))
                path = "/v1/sound-generation"
            else:
                body = {"prompt": str(a.get("prompt") or "")[:2000]}
                if a.get("music_length_ms"):
                    body["music_length_ms"] = max(10000, min(300000, int(a["music_length_ms"])))
                path = "/v1/music"
            hd, d = self._req("POST", path, json.dumps(body, ensure_ascii=False), accept="audio/mpeg")
            nm = self._save(d)
            return {"text": f"소리 파일을 만들었습니다: {nm}",
                    "structured": {"summary": "소리 만들기 완료", "files": [nm], "task_id": hd.get("request-id")}}
        if name == "eleven_transcribe":
            rp = self._in_allowed(a.get("path"))
            if os.path.getsize(rp) > MAX_TRANSCRIBE:
                raise base.ToolError("파일이 너무 큽니다(200MB 까지)", "파일 큼")
            with open(rp, "rb") as f:
                raw = f.read()
            bd = "----cs" + secrets.token_hex(8)
            fn = os.path.basename(rp).replace('"', "_").replace("\r", "_").replace("\n", "_")
            mt = mimetypes.guess_type(fn)[0] or "application/octet-stream"
            body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"model_id\"\r\n\r\nscribe_v1\r\n"
                    f"--{bd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fn}\"\r\n"
                    f"Content-Type: {mt}\r\n\r\n").encode("utf-8") + raw + f"\r\n--{bd}--\r\n".encode("ascii")
            _, d = self._req("POST", "/v1/speech-to-text", body, ctype="multipart/form-data; boundary=" + bd)
            j = oa._json(d)
            return {"text": transcript_text(j), "structured": {"summary": "받아쓰기 완료", "external_text": True}}
        raise base.ToolError("없는 도구입니다", "없는 도구")


# ---------------------------------------------------------------------------
# 다리
# ---------------------------------------------------------------------------
class Bridge:
    def __init__(self, ns):
        self.connector = ns.connector
        self.pol = POLICIES[self.connector]
        self.label = self.pol["label"]
        self.log_file = ns.log_file
        self.store = oa.TokenStore(ns.data_dir, log=self.log)
        self.remote = RemoteMcp(self.connector, ns.url or self.pol["url"], self.store, ns.timeout, self.log)
        self.rest = None
        if self.connector == "elevenlabs":
            self.rest = ElevenRest(self.store, ns.rest_base, ns.out_dir, ns.allow_dir or [], ns.timeout, self.log, [os.path.join(ns.data_dir, "connectors"), ns.config])
        self.schemas = {}
        self.status_name = self.connector + "_status"

    def log(self, event, **fields):
        if not self.log_file:
            return
        when, fit = log_when.head(event, fields, "%Y-%m-%dT%H:%M:%S")      # 56판: 도구를 부를 때마다 생기는 줄에는 시각이 없다
        parts = [when, event] + [fit(f"{k}={v}") for k, v in fields.items()]
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(" ".join(str(p) for p in parts) + "\n")
        except Exception:
            pass

    def mode(self):
        if self.rest is not None and self.store.load("elevenlabs").get("kind") == "api_key":
            return "rest"
        return "mcp"

    def disconnected_text(self, kind):
        msg = f"{self.label} 연결이 끊겼습니다"
        if kind == "auth":
            return msg + f" — 메인 PC 관리 화면에서 「{self.label} 연결」을 다시 눌러 주세요."
        return msg + " — 잠시 뒤 다시 해 보세요."

    def disconnected_chip(self, kind):
        """칩(「클링 · …」)에 붙는 요약 — 이름은 칩 앞에 이미 있으니 다시 쓰지 않고, 다음 할 일을 붙인다.
        auth 면 토큰 파일에 dead 표시(관리 화면 「다시 연결」)."""
        if kind == "auth":
            try:
                self.store.mark_dead(self.connector)
            except Exception:  # noqa
                pass
            return DISCONNECTED_CHIP
        return DISCONNECTED_CHIP_NET

    def status_tool(self):
        return {"name": self.status_name, "description": f"{self.label} 연결 상태 확인(읽기 전용, 크레딧 0).",
                "inputSchema": {"type": "object", "properties": {}}}

    def list_tools(self):
        out = []
        try:
            if self.mode() == "rest":
                remote = REST_TOOLS
                gen = REST_GENERATE
            else:
                remote = self.remote.list_tools()
                gen = Makers(self.connector)
            for t in remote:
                nm = str(t.get("name"))
                if self.mode() == "mcp" and not tool_allowed(self.connector, nm):
                    continue
                sch = filter_schema(self.connector, t.get("inputSchema") if isinstance(t.get("inputSchema"), dict)
                                    else {"type": "object"})
                self.schemas[nm] = sch
                d = {"name": nm, "description": str(t.get("description") or "")[:800], "inputSchema": sch,
                     "_meta": {"chaseonu/provider": self.connector, "chaseonu/generate": nm in gen}}
                out.append(d)
            self.log("bridge_list", connector=self.connector, n=len(out), mode=self.mode())
        except Disconnected as e:
            self.log("bridge_list", connector=self.connector, err=e.kind)
        except base.ToolError:
            self.log("bridge_list", connector=self.connector, err="remote_error")
        return out + [self.status_tool()]

    def call(self, name, args):
        t0 = time.time()
        ok = 0
        try:
            if name == self.status_name:
                try:
                    if self.mode() == "rest":
                        self.rest.call("eleven_get_usage", {})
                    else:
                        self.remote.ensure()
                        try:
                            self.remote._send("ping", {})   # 실제로 닿는지 한 번 물어봄(크레딧 0)
                        except base.ToolError:
                            pass   # 원격이 ping 을 모른다고 답해도 닿은 것
                    ok = 1
                    return {"text": f"{self.label} 연결됨", "structured": {"summary": f"{self.label} 연결됨",
                                                                         "connected": True}}
                except Disconnected as e:
                    return {"text": self.disconnected_text(e.kind),
                            "structured": {"summary": self.disconnected_chip(e.kind), "connected": False,
                                           "disconnected": e.kind}}
            if self.mode() == "rest":
                if name not in [t["name"] for t in REST_TOOLS]:
                    raise base.ToolError("이 도구는 쓸 수 없습니다", "허용 안 된 도구")
                r = self.rest.call(name, args)
                ok = 1
                return r
            if not tool_allowed(self.connector, name):
                raise base.ToolError("계정·결제 도구라 차선우가 쓰지 않습니다", "계정·결제 도구")
            args = check_arguments(self.connector, name, args, self.schemas.get(name))
            r = self.remote.call(name, args)
            texts = []
            for c in (r.get("content") or []):
                if isinstance(c, dict) and c.get("type") == "text":
                    tx = str(c.get("text") or "")
                    try:
                        j = json.loads(tx)
                        tx = json.dumps(filter_models(self.connector, j), ensure_ascii=False)
                    except Exception:
                        pass
                    texts.append(tx)
            sc = r.get("structuredContent") if isinstance(r.get("structuredContent"), dict) else {}
            sc = filter_models(self.connector, sc)
            joined = "\n".join(texts)
            tid = find_task_id(sc)
            if tid is None:
                try:
                    tid = find_task_id(json.loads(joined))
                except Exception:
                    tid = None
            out_sc = dict(sc)
            out_sc.setdefault("summary", f"{self.label} 결과 받음")
            out_sc["provider"] = self.connector
            if tid:
                out_sc["task_id"] = tid
            if r.get("isError"):
                raise base.ToolError(f"{self.label} 쪽 오류: " + base.clip(joined, 300), f"{self.label} 오류")
            ok = 1
            return {"text": joined, "structured": out_sc}
        except Disconnected as e:
            if e.sent and name in (REST_GENERATE if self.mode() == "rest" else Makers(self.connector)):      # 만들기를 보낸 뒤 — 「다시 해 보세요」 라고 하지 않는다
                return {"text": f"{self.label} 연결이 끊겼습니다 — 부탁을 보낸 뒤라 만들어졌을 수 있습니다. 다시 시키시기 전에 확인해 주세요.",
                        "structured": {"summary": "답을 받지 못함", "connected": False, "disconnected": e.kind, "sent_unknown": True}}
            return {"text": self.disconnected_text(e.kind),
                    "structured": {"summary": self.disconnected_chip(e.kind), "connected": False,
                                   "disconnected": e.kind}}
        finally:
            self.log("bridge_call", connector=self.connector, tool=name, ok=ok, ms=int((time.time() - t0) * 1000))


def serve_dynamic(name, version, list_fn, call_fn):
    """_mcp_base.serve 와 같은 결, tools/list 를 부를 때마다 원격에서 새로 받는다."""
    inp, out = sys.stdin.buffer, sys.stdout.buffer

    def send(obj):
        out.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        out.flush()

    while True:
        line = inp.readline()
        if not line:
            return
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except Exception:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        if not isinstance(msg, dict) or msg.get("id") is None:
            continue
        mid, method = msg.get("id"), msg.get("method")
        try:
            if method == "initialize":
                res = {"protocolVersion": base.PROTOCOL_VERSION, "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": name, "version": version}}
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": list_fn()}
            elif method == "tools/call":
                p = msg.get("params") or {}
                args = p.get("arguments") if isinstance(p.get("arguments"), dict) else {}
                try:
                    r = call_fn(str(p.get("name") or ""), args)
                    res = {"content": [{"type": "text", "text": base.clip(r.get("text", ""))}], "isError": False}
                    if r.get("structured") is not None:
                        res["structuredContent"] = r["structured"]
                except base.ToolError as e:
                    res = {"content": [{"type": "text", "text": str(e)}], "isError": True,
                           "structuredContent": {"summary": e.summary}}
                except Exception as e:  # noqa
                    res = {"content": [{"type": "text", "text": "도구 안에서 오류가 났습니다 (" + type(e).__name__ + ")"}],
                           "isError": True, "structuredContent": {"summary": "도구 오류"}}
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
                continue
            send({"jsonrpc": "2.0", "id": mid, "result": res})
        except Exception:  # noqa
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": "internal error"}})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--connector", required=True, choices=sorted(POLICIES))
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--url", default="")
    ap.add_argument("--timeout", type=float, default=25.0)
    ap.add_argument("--log-file", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--allow-dir", action="append")
    ap.add_argument("--config", default="")
    ap.add_argument("--rest-base", default="https://api.elevenlabs.io")
    ns = ap.parse_args()
    b = Bridge(ns)
    serve_dynamic("chaseonu-" + ns.connector, "5", b.list_tools, b.call)


if __name__ == "__main__":
    main()
