#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 my_tools — 차선우가 직접 만든 도구(<data_dir>/my_tools/<이름>.py + <이름>.json)를 돌린다.

도구 한 번 = 따로 띄운 프로세스 하나. 멈추면 60초에 끊고, 죽어도 이 서버·앱·다른 도구는 그대로다.
✅ 없이 도는 것은 코드 전체가 아래 좁은 허용 목록(NODES·BUILTINS·MODULES·METHODS) 안에 있는 도구뿐이다(risky 가 "" 일 때만).
목록에 없는 것이 하나라도 있으면 막지 않고 「쓸 때마다 여쭙는」 도구가 된다. 돌리기 직전에 실제로 돌 코드를 다시 판정한다.
따로 프로세스·시간 상한·메모리 상한·환경값 비우기는 고장을 가두려는 것이지, 위험한 코드를 안전하게 만드는 근거가 아니다.

사용: python my_tools.py --dir <my_tools> --work-dir <작업 폴더>            서버
      python my_tools.py --child <파일> [--pure]   (넣는 값은 표준 입력 JSON)  도구 한 번
"""
from __future__ import annotations

import argparse
import ast
import builtins
import json
import os
import subprocess
import sys
import threading

TIMEOUT = 60.0
CALC = "calc:"
MARK = "\x02CHASEONU-RESULT\x03"
MEMORY = 1024 * 1024 * 1024          # ✅ 없이 도는 도구가 쓸 수 있는 메모리
# ---------------------------------------------------------------- 「계산만」 허용 목록. 여기 없는 것은 모두 ✅ 를 받는다
NODES = {"Module", "Expr", "Assign", "AugAssign", "FunctionDef", "arguments", "arg", "Return", "If", "For", "While", "Break", "Continue", "Pass", "Import", "ImportFrom", "alias",
         "BoolOp", "And", "Or", "BinOp", "Add", "Sub", "Mult", "Div", "FloorDiv", "Mod", "Pow", "BitAnd", "BitOr", "BitXor", "LShift", "RShift", "UnaryOp", "Not", "USub", "UAdd", "Invert",
         "Compare", "Eq", "NotEq", "Lt", "LtE", "Gt", "GtE", "Is", "IsNot", "In", "NotIn", "Call", "keyword", "Starred", "IfExp", "Attribute", "Subscript", "Slice", "Name", "Load", "Store",
         "Constant", "List", "Tuple", "Dict", "Set", "ListComp", "SetComp", "DictComp", "GeneratorExp", "comprehension", "JoinedStr", "FormattedValue"}
BUILTINS = {"len", "sum", "min", "max", "abs", "round", "int", "float", "str", "bool", "sorted", "reversed", "range", "enumerate", "zip", "list", "dict", "set", "tuple", "any", "all", "divmod", "pow",
            "map", "filter", "isinstance", "chr", "ord"}
MODULES = {
    "math": {"sqrt", "floor", "ceil", "trunc", "log", "log10", "log2", "exp", "pow", "fabs", "hypot", "fmod", "gcd", "lcm", "factorial", "comb", "perm", "prod", "fsum", "isqrt", "dist", "isclose", "isnan",
             "isinf", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "radians", "degrees", "pi", "e", "inf", "nan"},
    "datetime": {"date", "datetime", "timedelta"},
    "statistics": {"mean", "fmean", "median", "mode", "stdev", "pstdev", "variance", "pvariance"},
    "decimal": {"Decimal", "ROUND_HALF_UP", "ROUND_DOWN", "ROUND_UP"},
    "fractions": {"Fraction"},
    "calendar": {"monthrange", "isleap"}}
METHODS = {"year", "month", "day", "hour", "minute", "second", "days", "seconds", "total_seconds", "isoformat", "fromisoformat", "today", "now", "date", "weekday", "isoweekday", "isocalendar", "strftime",
           "strptime", "toordinal", "fromordinal", "replace", "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines", "join", "lower", "upper", "title", "startswith", "endswith", "find", "rfind", "count",
           "index", "isdigit", "isalpha", "isalnum", "isdecimal", "isnumeric", "zfill", "ljust", "rjust", "center", "removeprefix", "removesuffix", "partition", "append", "extend", "insert", "pop", "remove",
           "sort", "reverse", "copy", "clear", "get", "items", "keys", "values", "update", "setdefault", "add", "union", "intersection", "difference", "discard", "quantize", "numerator", "denominator", "is_integer"}
_ALL_BUILTINS = set(dir(builtins))


def risky(code: str) -> str:
    """코드 전체가 「계산만」 허용 목록 안이면 "". 아니면 목록 밖의 첫 것(이때는 언제나 ✅ 를 받는다). 모르는 것은 목록 밖이다."""
    try:
        nodes = list(ast.walk(ast.parse(code)))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return "읽을 수 없는 코드"
    mods, names = {}, set()
    for n in nodes:                                  # 이름이 어디서 왔는지부터
        got = []
        if type(n).__name__ not in NODES:
            return type(n).__name__
        if isinstance(n, ast.Import):
            for x in n.names:
                if x.name not in MODULES:
                    return x.name
                mods[x.asname or x.name] = x.name
                got.append(x.asname or x.name)
        elif isinstance(n, ast.ImportFrom):
            if n.level or n.module not in MODULES:
                return n.module or "import"
            for x in n.names:
                if x.name not in MODULES[n.module]:
                    return f"{n.module}.{x.name}"
                got.append(x.asname or x.name)
        elif isinstance(n, ast.FunctionDef):
            if n.decorator_list or n.returns or getattr(n, "type_params", None) or n.type_comment:
                return "decorator·annotation"
            got.append(n.name)
        elif isinstance(n, ast.arg):
            if n.annotation or n.type_comment:
                return "annotation"
            got.append(n.arg)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            got.append(n.id)
        for x in got:
            if x.startswith("_") and x != "_" or x in _ALL_BUILTINS:
                return x                             # 내장 이름을 덮어쓰면 어느 쪽인지 알 수 없다
        names |= set(got)
    for n in nodes:
        if isinstance(n, ast.Name):
            if isinstance(n.ctx, ast.Store) and n.id in mods or isinstance(n.ctx, ast.Load) and n.id not in names and n.id not in BUILTINS:
                return n.id
        elif isinstance(n, ast.Attribute):
            if not isinstance(n.ctx, ast.Load):
                return n.attr
            if n.attr not in (MODULES[mods[n.value.id]] if isinstance(n.value, ast.Name) and n.value.id in mods else METHODS):
                return n.attr
        elif isinstance(n, ast.keyword) and (n.arg is None or n.arg.startswith("_")):
            return n.arg or "**"
        elif isinstance(n, ast.Constant) and not (n.value is None or type(n.value) in (str, int, float, bool)):
            return type(n.value).__name__
        elif isinstance(n, (ast.FunctionDef, ast.arg)) and (getattr(n, "name", None) or getattr(n, "arg", None)) in mods:
            return "이름 겹침"
    return ""


def fence():
    """✅ 없이 도는 도구의 메모리 상한(고장 난 계산이 컴퓨터를 붙잡지 않게). 못 걸면 그냥 돈다 — 시간 상한은 부모가 따로 끊는다."""
    try:
        if os.name != "nt":
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
            return
        import ctypes

        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", ctypes.c_uint32), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", ctypes.c_uint32), ("f", ctypes.c_size_t), ("g", ctypes.c_uint32),
                        ("h", ctypes.c_uint32)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process", ctypes.c_size_t), ("job", ctypes.c_size_t), ("p1", ctypes.c_size_t), ("p2", ctypes.c_size_t)]
        k = ctypes.windll.kernel32
        k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = ctypes.c_void_p
        job, x = k.CreateJobObjectW(None, None), Extended()
        x.basic.flags, x.process = 0x100, MEMORY     # JOB_OBJECT_LIMIT_PROCESS_MEMORY
        k.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(x), ctypes.sizeof(x))
        k.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(k.GetCurrentProcess()))
    except Exception:  # noqa
        pass


def child(path: str, pure: bool) -> int:
    import contextlib
    import io
    raw = sys.stdin.buffer.read()
    args = json.loads(raw.decode("utf-8") or "{}")
    with open(path, "r", encoding="utf-8") as f:
        code = f.read()
    said, out = io.StringIO(), {"ok": False}
    real = sys.stdout.buffer
    with contextlib.redirect_stdout(said):
        try:
            co = compile(code, "<직접 만든 도구>", "exec")
            if pure and risky(code):                 # 돌릴 바로 그 글자로 다시 판정한다
                raise PermissionError("계산만 하는 도구가 아니라서 ✅ 없이 돌리지 않았습니다")
            ns = {"__name__": "my_tool", "__builtins__": __builtins__}
            if pure:
                ns["__builtins__"] = dict({k: getattr(builtins, k) for k in BUILTINS}, __import__=__import__)
                fence()
            exec(co, ns)
            fn = ns.get("run")
            if not callable(fn):
                raise NameError("run(args) 함수가 없습니다")
            r = fn(args if isinstance(args, dict) else {})
            if r is None:
                r = said.getvalue().strip()
                if not r:
                    raise ValueError("돌려준 글이 없습니다(return 으로 글이나 dict 를 돌려주세요)")
            out = {"ok": True, "text": r if isinstance(r, str) else json.dumps(r, ensure_ascii=False, default=str)}
        except BaseException as e:  # noqa — 도구가 부른 sys.exit 도
            import traceback
            ln = [x.lineno for x in traceback.extract_tb(e.__traceback__) if x.filename == "<직접 만든 도구>"]
            if isinstance(e, SyntaxError):
                ln = [e.lineno]
            out = {"ok": False, "text": f"{type(e).__name__}: {str(e)[:300]}" + (f" ({ln[-1]}번째 줄)" if ln and ln[-1] else "")}
    out["text"] = str(out["text"])[:200000]
    real.write((MARK + json.dumps(out, ensure_ascii=False) + "\n").encode("utf-8", "replace"))
    real.flush()
    os._exit(0)


def run_once(path: str, args: dict, pure: bool, work: str, stop=None, timeout: float = TIMEOUT) -> dict:
    """도구 한 번. {ok, text}. 시간이 넘거나 중단하면 그 프로세스(와 그 밑)만 끈다."""
    kw = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
    try:
        os.makedirs(work, exist_ok=True)
    except OSError:
        work = os.path.dirname(path)
    p = subprocess.Popen([sys.executable, "-P", "-X", "utf8", os.path.abspath(__file__), "--child", path] + (["--pure"] if pure else []),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=work,
                         env={k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "LD_LIBRARY_PATH")} if pure else None, **kw)
    box = {}

    def talk():
        try:
            box["out"] = p.communicate(json.dumps(args, ensure_ascii=False).encode("utf-8"))[0]
        except (OSError, ValueError):
            box["out"] = b""
    th = threading.Thread(target=talk, daemon=True)
    th.start()
    waited = 0.0
    while th.is_alive() and waited < timeout and not (stop is not None and stop.is_set()):
        th.join(0.1)
        waited += 0.1
    if th.is_alive():
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, creationflags=0x08000000)
            else:
                os.killpg(p.pid, 9)
        except (OSError, subprocess.SubprocessError):
            p.kill()
        th.join(5)
        return {"ok": False, "text": "본부장님이 중단했습니다." if stop is not None and stop.is_set() else f"{int(timeout)}초 안에 끝나지 않아 멈췄습니다."}
    t = (box.get("out") or b"").decode("utf-8", "replace")
    if MARK not in t:
        return {"ok": False, "text": f"도구가 결과 없이 꺼졌습니다(끝 번호 {p.returncode})."}
    return json.loads(t.rsplit(MARK, 1)[1])


def meta(folder: str, name: str):
    try:
        with open(os.path.join(folder, name + ".json"), "r", encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) and os.path.isfile(os.path.join(folder, name + ".py")) else None
    except (OSError, ValueError):
        return None


def names(folder: str) -> list:
    try:
        return sorted(n[:-5] for n in os.listdir(folder) if n.endswith(".json") and meta(folder, n[:-5]))
    except OSError:
        return []


def veil(t: str) -> str:
    """도구가 내놓은 글의 열쇠 꼴을 끝 4자만 남기고 가린다(두뇌와 카드에 원문이 가지 않게)."""
    up = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.append(up)
    try:
        from key_scan import KEY_RX
    finally:
        sys.path.remove(up)
    return KEY_RX.sub(lambda m: "••••" + m.group(0)[-4:], t)


class Live(dict):
    """부를 때마다 폴더를 본다 — 새 도구를 붙여도 이 서버를 다시 띄우지 않게."""

    def __init__(self, a):
        super().__init__()
        self.a = a

    def __contains__(self, name):
        return bool(meta(self.a.dir, str(name).removeprefix(CALC)))

    def __getitem__(self, name):
        """이름 앞에 calc: 이 붙은 것은 ✅ 없이 부른 것 — 이때는 허용 목록 안의 코드만 돈다."""
        import _mcp_base as base
        pure, name = name.startswith(CALC), name.removeprefix(CALC)

        def go(args, ctx):
            r = run_once(os.path.join(self.a.dir, name + ".py"), args, pure, self.a.work_dir, ctx.cancelled)
            r["text"] = veil(r["text"])
            if not r["ok"]:
                raise base.ToolError(r["text"], r["text"][:60])
            return {"text": r["text"], "structured": {"summary": "끝남"}}
        return go


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="")
    ap.add_argument("--work-dir", default="")
    ap.add_argument("--child", default="")
    ap.add_argument("--pure", action="store_true")
    a = ap.parse_args()
    if a.child:
        return child(a.child, a.pure)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _mcp_base as base
    tools = [{"name": n, "description": str(meta(a.dir, n).get("description") or ""), "inputSchema": meta(a.dir, n).get("params") or {"type": "object"}} for n in names(a.dir)]
    base.serve_threaded("chaseonu-my-tools", "1.0", tools, Live(a))


if __name__ == "__main__":
    main()
