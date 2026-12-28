#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 pc_hands — 4판 「손」 도구: pc_run(PowerShell 명령 1개) · pc_write_file(파일 쓰기·덮어쓰기).

사용: python pc_hands.py --work-dir "C:\\VTM\\chaseonu\\손" --shell-json '[...]'
                        [--timeout 600] [--max-chars 8000]

- 이 서버는 부르면 바로 실행한다. 「실행 전 카드 → 사용자 ✅ → 실행」 은 앱(server.py)이 지킨다 —
  앱은 ✅ 를 받은 뒤에만 이 서버에 tools/call 을 보낸다.
- (CS-FREE-01) 경로 때문에 거부하지 않는다. 회사 운영 폴더·앱 폴더는 앱이 카드에 빨간 줄로만 알린다.
  예전 --protected-json 인자는 받기만 하고 쓰지 않는다(옛 시작 명령이 깨지지 않게).
- 실행기(--shell-json)는 바꿔 끼울 수 있다. 기본은 PowerShell(-EncodedCommand, 글자 깨짐 없게 UTF-8 출력).
  시험(리눅스)에서는 ["/bin/sh", "-c", "{{COMMAND}}"] 같은 대역을 넣는다.
- 시간 상한(--timeout, 기본 600초)을 넘거나 앱이 중단(notifications/cancelled)을 보내면 프로세스 나무째 끈다.
- 출력은 앞 --max-chars(기본 8천) 자만 돌려준다. 오류 출력(stderr)도 같이 받는다.
- 이 서버의 오류 출력에는 명령·출력 글을 쓰지 않는다(앱도 버림).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402
import _guard as guard  # noqa: E402
import ps_text  # noqa: E402

PS_PREFIX = ("$ProgressPreference='SilentlyContinue'; "
             "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; $OutputEncoding=[System.Text.Encoding]::UTF8\n")
# 6판: -OutputFormat Text — 오류가 「#< CLIXML」 XML 묶음이 아니라 글자로 오게(결과 칸 글자 깨짐 원인)
DEFAULT_SHELL = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-OutputFormat", "Text", "-EncodedCommand", "{{COMMAND_B64}}"]
WRITE_MAX_BYTES = 5 * 1024 * 1024


def build_argv(shell: list, command: str) -> list:
    out = []
    for a in shell:
        if a == "{{COMMAND_B64}}":
            out.append(base64.b64encode((PS_PREFIX + command).encode("utf-16-le")).decode("ascii"))
        else:
            out.append(a.replace("{{COMMAND}}", command) if "{{COMMAND}}" in a else a)
    return out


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


def decode(b: bytes) -> str:
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        if os.name == "nt":
            try:
                return b.decode("cp949")
            except UnicodeDecodeError:
                pass
        return b.decode("utf-8", "replace")


def where_now(cwd: str, shell: list) -> dict:
    """6판 0절: 이 명령을 실제로 돌린 컴퓨터·사용자·작업 폴더·셸(모델이 쓰는 글이 아니라 이 프로세스의 실제 값).
    명령 프로세스는 이 서버 프로세스의 자식이라 같은 계정·같은 환경 변수로 뜬다(pc_run 마다 새 프로세스)."""
    import getpass
    import platform
    comp = os.environ.get("COMPUTERNAME") or platform.node() or "?"
    try:
        user = os.environ.get("USERNAME") or getpass.getuser()
    except Exception:  # noqa
        user = "?"
    dom = os.environ.get("USERDOMAIN") or ""
    sh = os.path.basename(shell[0]) if shell else "?"
    return {"computer": comp, "user": (dom + "\\" + user) if dom and dom.upper() != comp.upper() else user,
            "cwd": os.path.abspath(cwd), "shell": sh, "pid_parent": os.getpid()}


def make_handlers(work_dir: str, shell: list, timeout0: float, max_chars: int):

    def pc_run(args, ctx):
        command = args.get("command")
        if not isinstance(command, str) or not command.strip():
            raise base.ToolError("실행할 명령이 비어 있습니다.", "명령 없음")
        if len(command) > 8000 or "\x00" in command:
            raise base.ToolError("명령이 너무 깁니다(8천 자까지).", "명령 너무 김")
        cwd_arg = args.get("cwd")
        cwd = guard.resolve(cwd_arg, work_dir) if isinstance(cwd_arg, str) and cwd_arg.strip() else work_dir
        os.makedirs(cwd, exist_ok=True)
        kw = {}
        limit = args.get("_timeout")           # 앱만 넣는 칸(결정 35): 모델을 받는 명령은 큰 파일이 10분에 끊기지 않게
        timeout = max(timeout0, float(limit)) if isinstance(limit, (int, float)) and not isinstance(limit, bool) else timeout0
        card = args.get("_card")
        env = dict(os.environ)
        if isinstance(card, (int, str)) and str(card).isdigit():
            env["CHASEONU_CARD"] = str(card)       # 6판: 어느 카드의 ✅ 로 돈 명령인지(시험 가짜 셸 기록용)
        else:
            env.pop("CHASEONU_CARD", None)
        kw["env"] = env
        if os.name == "nt":
            kw["creationflags"] = 0x08000000 | 0x00000200   # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True                    # 끌 때 프로세스 나무째(killpg)
        t0 = time.time()
        try:
            proc = subprocess.Popen(build_argv(shell, command), cwd=cwd, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        except OSError as e:
            raise base.ToolError("실행기를 띄우지 못했습니다(" + type(e).__name__ + ").", "실행기 없음")
        keep = max_chars * 4
        buf = bytearray()
        seen = [0]

        def reader():
            try:
                while True:
                    chunk = proc.stdout.read1(65536) if hasattr(proc.stdout, "read1") else proc.stdout.read(65536)
                    if not chunk:
                        break
                    seen[0] += len(chunk)
                    if len(buf) < keep:
                        buf.extend(chunk[: keep - len(buf)])
            except Exception:
                pass
        rt = threading.Thread(target=reader, daemon=True)
        rt.start()
        timed_out = canceled = False
        last = 0.0
        while proc.poll() is None:
            el = time.time() - t0
            if ctx.cancelled.is_set():
                canceled = True
                kill_tree(proc)
                break
            if el > timeout:
                timed_out = True
                kill_tree(proc)
                break
            if el - last >= 1.0:
                last = el
                ctx.progress(int(el), int(timeout), "실행 중")
            time.sleep(0.1)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
        rt.join(timeout=3)
        secs = round(time.time() - t0, 1)
        out = decode(bytes(buf))
        truncated = len(out) > max_chars or seen[0] > keep
        out = out[:max_chars]
        code = proc.returncode
        if timed_out:
            cap = f"{int(timeout // 60)}분" if timeout >= 60 else f"{int(timeout)}초"
            head = f"시간 상한({cap})에 닿아 멈췄습니다 · {secs}초"
            summary = "시간 상한으로 멈춤"
        elif canceled:
            head = f"본부장님이 중단했습니다 · {secs}초"
            summary = ""
        else:
            head = f"종료 코드 {code} · {secs}초"
            summary = "성공" if code == 0 else f"실패(종료 코드 {code})"
        cl = ps_text.clean(out)
        return {"text": head + "\n" + (out if out else "(출력 없음)") + ("\n…(뒷부분 생략)" if truncated else ""),
                "is_error": bool(timed_out or canceled or code != 0),
                "structured": {"summary": summary, "exit_code": code, "seconds": secs, "timed_out": timed_out,
                               "canceled": canceled, "output": out, "truncated": truncated,
                               # 6판: 정리한 글(_x000D_·CLIXML 풀기) · 오류 한 줄 · 실제 실행 위치 — 전부 프로세스 출력에서만
                               "output_clean": cl["text"], "error_line": cl["error_line"], "had_clixml": cl["had_clixml"],
                               "where": where_now(cwd, shell), "source": "process"}}

    def pc_write_file(args, ctx):
        path = args.get("path")
        content = args.get("content")
        if not isinstance(path, str) or not path.strip() or "\x00" in path:
            raise base.ToolError("파일 경로가 비어 있습니다.", "경로 없음")
        if not isinstance(content, str):
            raise base.ToolError("파일 내용이 글자가 아닙니다.", "내용 오류")
        data = content.encode("utf-8")
        if len(data) > WRITE_MAX_BYTES:
            raise base.ToolError("파일이 너무 큽니다(5MB 까지).", "너무 큼")
        target = guard.resolve(path, work_dir)
        if os.path.isdir(target):
            raise base.ToolError("그 경로는 폴더입니다.", "폴더임")
        existed = os.path.exists(target)
        parent = os.path.dirname(target)
        os.makedirs(parent, exist_ok=True)
        tmp = os.path.join(parent, "." + os.path.basename(target) + ".cs-" + secrets.token_hex(4) + ".tmp")
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        verb = "덮어썼습니다" if existed else "만들었습니다"
        return {"text": f"파일을 {verb}: {target} ({len(data)}바이트)",
                "structured": {"summary": ("덮어씀" if existed else "새로 씀") + f" · {len(data)}바이트",
                               "path": target, "bytes": len(data), "overwrote": existed}}

    return {"pc_run": pc_run, "pc_write_file": pc_write_file}


TOOLS = [
    {"name": "pc_run",
     "description": ("메인 PC 에서 PowerShell 명령 1개를 실행한다. 본부장님 ✅ 뒤에만 실행된다. "
                     "작업 폴더 기본은 손 폴더, 시간 상한 10분, "
                     "출력은 앞 8천 자. 파일 지우기는 이 도구로만 한다."),
     "inputSchema": {"type": "object", "properties": {
         "command": {"type": "string", "description": "PowerShell 명령 1개(여러 줄 가능)"},
         "summary": {"type": "string", "description": "본부장님 카드에 보일 쉬운 한국어 한 줄(무엇을·어디에)"},
         "cwd": {"type": "string", "description": "작업 폴더(비우면 손 폴더)"}}, "required": ["command"]}},
    {"name": "pc_write_file",
     "description": ("메인 PC 에 글 파일 하나를 쓰거나 덮어쓴다(UTF-8). 본부장님 ✅ 뒤에만 쓴다. "
                     "상대 경로는 손 폴더 기준. 지우기는 pc_run."),
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string", "description": "파일 경로(상대면 손 폴더 기준)"},
         "summary": {"type": "string", "description": "본부장님 카드에 보일 쉬운 한국어 한 줄(무엇을·어디에)"},
         "content": {"type": "string", "description": "파일 내용"}}, "required": ["path", "content"]}},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--shell-json", default="")
    ap.add_argument("--protected-json", default="[]")   # 받기만 함(CS-FREE-01 — 막지 않음)
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("--max-chars", type=int, default=8000)
    a = ap.parse_args()
    shell = json.loads(a.shell_json) if a.shell_json else DEFAULT_SHELL
    if not isinstance(shell, list) or not shell or not all(isinstance(x, str) for x in shell):
        shell = DEFAULT_SHELL
    base.serve_threaded("chaseonu-pc-hands", "4.0", TOOLS,
                        make_handlers(a.work_dir, shell, a.timeout, a.max_chars), max_chars=a.max_chars + 200)


if __name__ == "__main__":
    main()
