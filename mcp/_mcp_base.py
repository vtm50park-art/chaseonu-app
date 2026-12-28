# -*- coding: utf-8 -*-
"""차선우 앱 내장 MCP 서버 공용 틀 — 표준 MCP 규격 JSON-RPC 2.0 over stdio (줄마다 JSON 하나).

- 파이썬 표준 라이브러리만.
- initialize → notifications/initialized → tools/list → tools/call 과 ping 을 받는다.
- 표준출력에는 JSON-RPC 응답만 쓴다. 오류 출력(stderr)에도 사용자 글·도구 결과 글을 쓰지 않는다.
"""
from __future__ import annotations

import json
import os
import sys

PROTOCOL_VERSION = "2025-06-18"
RESULT_MAX_CHARS = 4000


class ToolError(Exception):
    """도구가 정중히 거절·실패를 알릴 때. 메시지는 사용자에게 보이는 짧은 한국어."""

    def __init__(self, message: str, summary: str | None = None, extra: dict | None = None):
        super().__init__(message)
        self.summary = summary or message
        self.extra = extra or {}    # 7판: 구조화 결과에 덧붙일 칸(예: 모델 받기 막힘 이유·모델 페이지 주소)


def clip(text: str, n: int = RESULT_MAX_CHARS) -> str:
    text = text or ""
    if len(text) <= n:
        return text
    return text[: max(0, n - 12)] + "\n…(뒷부분 생략)"


def is_secret_place(path: str, places) -> bool:
    """로그인 열쇠가 든 폴더·파일인가(바로가기를 따라간 실제 자리로 본다)."""
    rp = os.path.normcase(os.path.realpath(path))
    spots = [os.path.normcase(os.path.realpath(p)) for p in places or () if p]
    if any(rp == s or rp.startswith(s.rstrip(os.sep) + os.sep) for s in spots):
        return True
    try:                                          # 이름이 둘인 파일(하드 링크)이나 다른 꼴의 경로(\\\\?\\ · localhost)로 돌아와도 같은 파일이면
        st = os.stat(rp)
        for s in spots:
            for f in [s] + ([os.path.join(s, n) for n in os.listdir(s)] if os.path.isdir(s) else []):
                x = os.stat(f)
                if st.st_ino and (x.st_dev, x.st_ino) == (st.st_dev, st.st_ino):
                    return True
        return False
    except OSError:
        return False


def serve(name: str, version: str, tools: list[dict], handlers: dict):
    """tools: MCP tool 정의 목록(name·description·inputSchema). handlers: 이름 → fn(arguments) -> dict.
    fn 은 {"text": str, "structured": dict|None} 를 돌려준다."""
    inp = sys.stdin.buffer
    out = sys.stdout.buffer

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
        if not isinstance(msg, dict):
            continue
        mid = msg.get("id")
        method = msg.get("method")
        if mid is None:
            continue  # 알림(notifications/*)은 답하지 않는다
        try:
            if method == "initialize":
                res = {"protocolVersion": PROTOCOL_VERSION,
                       "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": name, "version": version}}
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": tools}
            elif method == "tools/call":
                params = msg.get("params") or {}
                tname = params.get("name")
                args = params.get("arguments") or {}
                if tname not in handlers:
                    send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "unknown tool"}})
                    continue
                if not isinstance(args, dict):
                    args = {}
                try:
                    r = handlers[tname](args)
                    res = {"content": [{"type": "text", "text": clip(r.get("text", ""))}], "isError": False}
                    if r.get("structured") is not None:
                        res["structuredContent"] = r["structured"]
                except ToolError as e:
                    res = {"content": [{"type": "text", "text": str(e)}], "isError": True,
                           "structuredContent": dict(e.extra, summary=e.summary)}
                except Exception as e:  # noqa — 오류 종류만
                    res = {"content": [{"type": "text", "text": "도구 안에서 오류가 났습니다 (" + type(e).__name__ + ")"}],
                           "isError": True, "structuredContent": {"summary": "도구 오류"}}
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
                continue
            send({"jsonrpc": "2.0", "id": mid, "result": res})
        except Exception as e:  # noqa
            try:
                sys.stderr.write("mcp_error " + type(e).__name__ + "\n")
            except Exception:
                pass
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": "internal error"}})



# ---------------------------------------------------------------------------
# 4판 손 도구용: 오래 걸리는 호출(진행률·중단)을 받는 틀
# ---------------------------------------------------------------------------
class CallCtx:
    """손 도구 한 번 호출의 진행 알림·중단 신호.
    - progress(n, total, message): MCP 표준 notifications/progress (요청 _meta.progressToken 이 있을 때만)
    - cancelled: 앱이 notifications/cancelled 를 보내면 켜지는 threading.Event"""

    def __init__(self, send, token):
        import threading as _t
        self._send = send
        self._token = token
        self.cancelled = _t.Event()

    def progress(self, n, total=None, message="", **extra):
        if self._token is None:
            return
        p = {"progressToken": self._token, "progress": n}
        for k, v in extra.items():          # 7판: 모델 받기 속도(speed, 초당 바이트) 같은 덧칸
            if isinstance(v, (int, float)) or k == "job":      # job: 12판 엔진 작업 번호(앱이 다시 켜져도 이어 보게 — JSON 글)
                p[k] = v
        if total is not None:
            p["total"] = total
        if message:
            p["message"] = str(message)[:120]
        try:
            self._send({"jsonrpc": "2.0", "method": "notifications/progress", "params": p})
        except Exception:
            pass


def serve_threaded(name: str, version: str, tools: list[dict], handlers: dict, max_chars: int = RESULT_MAX_CHARS):
    """serve() 와 같은 규격. 다른 점: tools/call 을 따로 실(thread)에서 돌려, 도는 동안에도
    notifications/cancelled 를 받아 ctx.cancelled 를 켠다. handlers: 이름 → fn(arguments, ctx) -> dict
    {"text": str, "structured": dict|None, "is_error": bool}. 결과 글은 max_chars 에서 자른다."""
    import threading as _t
    inp = sys.stdin.buffer
    out = sys.stdout.buffer
    wlock = _t.Lock()
    running: dict = {}
    rlock = _t.Lock()

    def send(obj):
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        with wlock:
            out.write(data)
            out.flush()

    def run_call(mid, tname, args, ctx):
        try:
            r = handlers[tname](args, ctx)
            res = {"content": [{"type": "text", "text": clip(r.get("text", ""), max_chars)}],
                   "isError": bool(r.get("is_error"))}
            if r.get("structured") is not None:
                res["structuredContent"] = r["structured"]
        except ToolError as e:
            res = {"content": [{"type": "text", "text": str(e)}], "isError": True,
                   "structuredContent": dict(e.extra, summary=e.summary)}
        except Exception as e:  # noqa — 오류 종류만
            res = {"content": [{"type": "text", "text": "도구 안에서 오류가 났습니다 (" + type(e).__name__ + ")"}],
                   "isError": True, "structuredContent": {"summary": "도구 오류"}}
        finally:
            with rlock:
                running.pop(mid, None)
        send({"jsonrpc": "2.0", "id": mid, "result": res})

    while True:
        line = inp.readline()
        if not line:
            for c in list(running.values()):
                c.eof = True                  # 사용자이 누르신 중단이 아니라 앱이 꺼진 것 — 12판 영상은 엔진 작업을 그대로 둔다
                c.cancelled.set()
            return
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except Exception:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        if not isinstance(msg, dict):
            continue
        mid = msg.get("id")
        method = msg.get("method")
        if mid is None:
            if method == "notifications/cancelled":
                rid = (msg.get("params") or {}).get("requestId")
                with rlock:
                    c = running.get(rid)
                if c is not None:
                    c.cancelled.set()
            continue
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": name, "version": version}}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": tools}})
        elif method == "tools/call":
            params = msg.get("params") or {}
            tname = params.get("name")
            args = params.get("arguments") or {}
            if tname not in handlers:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "unknown tool"}})
                continue
            if not isinstance(args, dict):
                args = {}
            token = ((params.get("_meta") or {}) if isinstance(params.get("_meta"), dict) else {}).get("progressToken")
            ctx = CallCtx(send, token)
            with rlock:
                running[mid] = ctx
            _t.Thread(target=run_call, args=(mid, tname, args, ctx), daemon=True).start()
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
