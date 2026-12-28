#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""51판 「자리로 다루기」: 크롬 손(browser_hands.Browser)에 섞는 것 — 마우스 자리 누르기·끌기·바퀴, 글쇠, 파일 올리기, 두뇌에게 보일 화면 그림(eye), 계산.

- 번호 목록에 안 잡히는 것(웹 포토샵 같은 canvas 그림판)을 사람처럼 자리로 다룬다. 보고 → 하고 → 다시 본다.
- 자리(x, y)는 마지막으로 보여 준 그림의 점 자리(_unit "1000" 이면 0~1000 비율). 그림을 준 뒤 창 크기·확대·스크롤·주소가 달라졌으면 누르지 않고 다시 본다.
- 새 동작도 모두 start_act → _fire → _after 를 지난다(요청 붙잡기·「사람이 만짐」 판정이 거기 걸려 있다).
- 마우스·글쇠는 크롬에 바로 보낸다(Input.*). Playwright 의 page.mouse 는 화면이 얼면 끝없이 기다린다 — 여기는 한 번마다 때를 정해 놓고 보낸다.
- 누른 단추·글쇠는 오류·취소가 나도 반드시 뗀다. 파일 고르기 창 듣기는 크롬 손이 움직이는 동안만 켠다.
- 화면 그림(eye)은 디스크에 쓰지 않는다. 비밀번호 칸은 가리고, 이미 넣은 비밀번호가 글로 보이는 화면은 주지 않는다.
"""
from __future__ import annotations

import ast
import base64
import decimal
import hashlib
import json
import math
import os
import re
import sys
import time

import _mcp_base as base
import browser_rules as rules

EYE_MAX = 1280             # 그림의 긴 변
EYE_Q = 65
POINT_FNS = ("browser_mouse", "browser_keys", "browser_upload")
CHOOSE_FNS = POINT_FNS + ("browser_click",)      # 이 동작이 도는 동안만 파일 고르기 창을 듣는다
CHOOSER_SAY = "파일 고르는 창이 열렸습니다. browser_upload(files) 로 올리세요."
STALE_SAY = "화면이 바뀌어 다시 봤습니다. 새 그림에서 자리를 고르세요. 방금 시킨 동작은 하지 않았습니다."
DRAG_SEC = 40              # 끌기 한 번의 끝

STATE_JS = "()=>[innerWidth,innerHeight,devicePixelRatio,Math.round(scrollX),Math.round(scrollY)]"
# 안쪽에서 넘어가는 칸들이 지금 얼마나 넘어가 있나(자리를 믿어도 되는지 견주려고)
SCROLLS_JS = r"""()=>{const m=new Map();let n=0;const w=r=>{for(const e of r.querySelectorAll('*')){if(n++>12000)return;if(e.scrollTop||e.scrollLeft)m.set(e,[e.scrollTop,e.scrollLeft]);if(e.shadowRoot)w(e.shadowRoot);}};
w(document);return{m,x:scrollX,y:scrollY};}"""
MOVED_JS = r"""(s,a)=>{if(Math.abs(s.x-scrollX)>2||Math.abs(s.y-scrollY)>2)return true;let e=document.elementFromPoint(a[0],a[1]);while(e&&e.shadowRoot){const q=e.shadowRoot.elementFromPoint(a[0],a[1]);if(!q||q===e)break;e=q;}
for(let i=0;e&&i<80;i++){if(e!==document.documentElement&&e!==document.body){const o=s.m.get(e)||[0,0];if(Math.abs(o[0]-e.scrollTop)>2||Math.abs(o[1]-e.scrollLeft)>2)return true;}e=e.parentElement||(e.getRootNode&&e.getRootNode().host)||null;}return false;}"""
DEEP_JS = r"""(a)=>{let e=document.elementFromPoint(a[0],a[1]);while(e&&e.shadowRoot){const q=e.shadowRoot.elementFromPoint(a[0],a[1]);if(!q||q===e)break;e=q;}return e;}"""
FOCUS_JS = r"""()=>{let e=document.activeElement;while(e&&e.shadowRoot&&e.shadowRoot.activeElement)e=e.shadowRoot.activeElement;return e;}"""
INNER_JS = "e=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);return[r.left+e.clientLeft+parseFloat(c.paddingLeft||0),r.top+e.clientTop+parseFloat(c.paddingTop||0)];}"
CANVAS_JS = r"""()=>{const o=[];let n=0;const w=r=>{for(const e of r.querySelectorAll('*')){if(n++>20000)return;if(e.shadowRoot)w(e.shadowRoot);const t=e.tagName.toLowerCase();if(t!=='canvas'&&t!=='svg')continue;
const b=e.getBoundingClientRect();if(b.width<(t==='svg'?240:60)||b.height<(t==='svg'?160:60))continue;const c=getComputedStyle(e);if(c.visibility!=='visible'||c.display==='none'||c.opacity==='0')continue;
const x0=Math.max(0,b.left),y0=Math.max(0,b.top),x1=Math.min(innerWidth,b.right),y1=Math.min(innerHeight,b.bottom);if(x1-x0<20||y1-y0<20)continue;o.push([x0,y0,x1,y1]);}};w(document);return o;}"""
DROP_OK_JS = "()=>{const s={n:0,ok:false};for(const k of['dragenter','dragover'])addEventListener(k,e=>{s.n++;setTimeout(()=>{s.ok=s.ok||e.defaultPrevented;},0);},{capture:true,once:true});return s;}"

# ---------------------------------------------------------------- 글쇠
MODS = {"alt": ("Alt", "AltLeft", 18, 1), "ctrl": ("Control", "ControlLeft", 17, 2), "meta": ("Meta", "MetaLeft", 91, 4), "shift": ("Shift", "ShiftLeft", 16, 8)}
MOD_NAME = {"ctrl": "ctrl", "control": "ctrl", "controlleft": "ctrl", "controlright": "ctrl", "ctl": "ctrl", "컨트롤": "ctrl", "콘트롤": "ctrl", "alt": "alt", "option": "alt", "opt": "alt", "altleft": "alt", "altright": "alt", "알트": "alt", "옵션": "alt",
            "shift": "shift", "shiftleft": "shift", "shiftright": "shift", "시프트": "shift", "쉬프트": "shift", "win": "meta", "windows": "meta", "super": "meta", "meta": "meta",
            **{k: "meta" if sys.platform == "darwin" else "ctrl" for k in ("cmd", "command", "커맨드", "controlormeta", "⌘")}}      # 윈도우 크롬에서 Cmd+Z 라고 하면 Ctrl+Z 를 뜻한 것
NAMED = {"enter": ("Enter", "Enter", 13, "\r"), "esc": ("Escape", "Escape", 27, ""), "tab": ("Tab", "Tab", 9, ""), "space": (" ", "Space", 32, " "), "backspace": ("Backspace", "Backspace", 8, ""), "delete": ("Delete", "Delete", 46, ""),
         "insert": ("Insert", "Insert", 45, ""), "home": ("Home", "Home", 36, ""), "end": ("End", "End", 35, ""), "pageup": ("PageUp", "PageUp", 33, ""), "pagedown": ("PageDown", "PageDown", 34, ""),
         "left": ("ArrowLeft", "ArrowLeft", 37, ""), "up": ("ArrowUp", "ArrowUp", 38, ""), "right": ("ArrowRight", "ArrowRight", 39, ""), "down": ("ArrowDown", "ArrowDown", 40, ""),
         **{f"f{i}": (f"F{i}", f"F{i}", 111 + i, "") for i in range(1, 13)}}
ALIAS = {"return": "enter", "엔터": "enter", "escape": "esc", "이에스씨": "esc", "탭": "tab", "spacebar": "space", "스페이스": "space", "스페이스바": "space", "백스페이스": "backspace", "del": "delete", "딜리트": "delete", "ins": "insert", "홈": "home", "엔드": "end",
         "pgup": "pageup", "pgdn": "pagedown", "pgdown": "pagedown", "arrowleft": "left", "arrowright": "right", "arrowup": "up", "arrowdown": "down", "leftarrow": "left", "rightarrow": "right", "uparrow": "up", "downarrow": "down", **{f"numpad{i}": str(i) for i in range(10)}, "왼쪽": "left", "오른쪽": "right", "위": "up", "아래": "down", "plus": "+", "minus": "-", "comma": ","}
_PUNCT = {";:": ("Semicolon", 186), "=+": ("Equal", 187), ",<": ("Comma", 188), "-_": ("Minus", 189), ".>": ("Period", 190), "/?": ("Slash", 191), "`~": ("Backquote", 192), "[{": ("BracketLeft", 219), "\\|": ("Backslash", 220),
          "]}": ("BracketRight", 221), "'\"": ("Quote", 222), "1!": ("Digit1", 49), "2@": ("Digit2", 50), "3#": ("Digit3", 51), "4$": ("Digit4", 52), "5%": ("Digit5", 53), "6^": ("Digit6", 54), "7&": ("Digit7", 55), "8*": ("Digit8", 56), "9(": ("Digit9", 57), "0)": ("Digit0", 48)}


def rules_eul(t: str) -> str:
    """받침에 맞는 「을/를」. 한글로 끝나지 않으면 「을(를)」 대신 빈칸 없이 「를」."""
    c = str(t or "")[-1:]
    return "을" if "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else "를"


def one_key(ch: str):
    """글자 하나 → (key, code, vk, text). 자판에 없는 글자면 None."""
    if ch == " ":
        return NAMED["space"]
    if ch.isascii() and ch.isalpha():
        return ch, "Key" + ch.upper(), ord(ch.upper()), ch
    for pair, (code, vk) in _PUNCT.items():
        if ch in pair:
            return ch, code, vk, ch
    return None


def read_combo(s: str) -> tuple:
    """「Ctrl+Shift+Z」 → (누르고 있을 것 [ctrl, shift], 글쇠 | None, 보일 이름). 모르는 이름이면 ValueError."""
    t = str(s).strip()
    parts = ["+"] if t == "+" else [p.strip() for p in re.sub(r"\+\s*\+$", "+plus", t).split("+")]
    mods, key = [], None
    if len(parts) == 1 and "-" in t[1:] and len(t) > 2:          # Ctrl-Z 꼴
        q = [p.strip() for p in t.split("-")]
        parts = q if q[0].lower() in MOD_NAME else parts
    for i, p in enumerate(parts):
        low = p.lower().replace(" ", "").replace("_", "") or p.lower()
        if low in MOD_NAME:
            if MOD_NAME[low] not in mods:
                mods.append(MOD_NAME[low])
            continue
        if i != len(parts) - 1 or not low:
            raise ValueError(s)
        low = ALIAS.get(low, low)
        key = NAMED.get(low) or (one_key(low) if len(low) == 1 else None)
        if key is None:
            raise ValueError(s)
    if key is not None and "shift" in mods and len(key[0]) == 1 and key[0] != " ":
        up = key[0].upper() if key[0].isalpha() else next((p[1] for p in _PUNCT if p[0] == key[0]), key[0])
        key = (up, key[1], key[2], up)
    name = "+".join([{"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "meta": "Win"}[m] for m in mods] + ([("Space" if key[0] == " " else key[0].upper() if len(key[0]) == 1 else key[0])] if key else []))
    return mods, key, name


def read_keys(v) -> list:
    if isinstance(v, str) and v.strip()[:1] == "[" and len(v.strip()) > 1:
        try:
            v = json.loads(v)
        except ValueError:
            pass
    xs = v if isinstance(v, (list, tuple)) else re.split(r"(?<!\+)(?<!^)\s*,\s*(?=\S)|\s*\n\s*", str(v or "").strip())
    out, hold = [], []
    for x in (str(x).strip() for x in xs):                   # ["Ctrl", "Z"] · "ctrl, z" 는 따로가 아니라 함께 누르는 것
        if x and x.lower().replace(" ", "") in MOD_NAME:
            hold.append(x)
        elif x:
            out.append("+".join(hold + [x]))
            hold = []
    return out + (["+".join(hold)] if hold else [])


# ---------------------------------------------------------------- 계산(ast 로만)
_CTX = decimal.Context(prec=60, rounding=decimal.ROUND_HALF_UP, Emax=1500, Emin=-1500)
_FNS = ("round", "min", "max", "sum", "abs", "sqrt", "floor", "ceil", "avg")


class CalcError(ValueError):
    pass


def calc(expr) -> decimal.Decimal:
    """사칙연산·괄호·거듭제곱·%·몇 가지 함수만. 이름·글·속성은 모두 거절."""
    s = str(expr or "").strip().rstrip("=").strip()
    if not s:
        raise CalcError("계산할 식(expr)이 없습니다.")
    if len(s) > 1000:
        raise CalcError("식이 너무 깁니다. 나눠서 계산하세요.")
    for a, b in (("×", "*"), ("÷", "/"), ("−", "-"), ("–", "-"), ("·", "*"), ("^", "**"), ("（", "("), ("）", ")"), ("√", "sqrt"), ("₩", "")):
        s = s.replace(a, b)
    s = re.sub(r"(?<=[\d)])\s*(원|개|명|건|px|점)", "", s)
    if not re.search(r"[A-Za-z_\[]", s):                          # 1,234,567 의 쉼표. 함수 안의 쉼표는 값을 나누는 것일 수 있어 그대로 둔다
        s = re.sub(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])", lambda m: m[0].replace(",", ""), s)
    elif re.search(r"(?<![\d.,])\d{1,3},\d{3}(?!\d)", s):         # sum(1,200, 3,400): 한 수인지 두 수인지 알 수 없다 — 틀린 답 대신 되묻는다
        raise CalcError("함수 안의 「1,200」 은 한 수인지 두 수인지 알 수 없습니다. 천 단위 쉼표는 빼고, 값 사이는 쉼표와 빈칸으로 적으세요(예: sum(1200, 3400)).")
    if any(m[1] != "1" for m in re.finditer(r"([\d.]+|\))\s*[+\-]\s*[\d.]+\s*%\s*(?=$|[)+\-](?!\s*\d+\s*%))", s)):      # 1+10% 는 어느 쪽으로 읽어도 같다
        raise CalcError("「+10%」 는 두 가지로 읽힙니다. 10% 를 더하는 것이면 *1.1, 빼는 것이면 *0.9 로 적으세요.")
    s = re.sub(r"%(?=\s*($|[)+\-*/,\]]))", "/100", s)              # 뒤에 수가 없으면 퍼센트, 있으면 나머지
    try:
        tree = ast.parse(re.sub(r"(?<![\d.])0+(?=\d)", "", s.strip()), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise CalcError("식을 읽지 못했습니다. 숫자와 + - * / % ** 괄호, " + "·".join(_FNS) + " 만 됩니다.")
    src = re.sub(r"(?<![\d.])0+(?=\d)", "", s.strip())
    D, left = decimal.Decimal, [400]

    def ev(n):
        left[0] -= 1
        if left[0] < 0:
            raise CalcError("식이 너무 깁니다. 나눠서 계산하세요.")
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return _CTX.create_decimal(D((ast.get_source_segment(src, n) or repr(n.value)).replace("_", "")))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = ev(n.operand)
            return _CTX.minus(v) if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow):
                if abs(b) > 1000:
                    raise CalcError("거듭제곱이 너무 큽니다(1000 까지).")
                return _CTX.power(a, b)
            f = {ast.Add: _CTX.add, ast.Sub: _CTX.subtract, ast.Mult: _CTX.multiply, ast.Div: _CTX.divide}.get(type(n.op))
            if f:
                return f(a, b)
            if isinstance(n.op, (ast.FloorDiv, ast.Mod)):
                q = _CTX.divide(a, b).to_integral_value(decimal.ROUND_FLOOR)
                return q if isinstance(n.op, ast.FloorDiv) else _CTX.subtract(a, _CTX.multiply(q, b))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FNS and not n.keywords:
            f, xs = n.func.id, []
            for x in n.args:
                xs += [ev(y) for y in x.elts] if isinstance(x, (ast.List, ast.Tuple)) else [ev(x)]
            if not xs or f in ("abs", "sqrt", "floor", "ceil") and len(xs) != 1 or f == "round" and len(xs) > 2:
                raise CalcError(f"{f} 에 넣은 값의 수가 맞지 않습니다.")
            if f == "round":
                k = int(xs[1]) if len(xs) > 1 else 0
                if abs(k) > 30:
                    raise CalcError("round 의 자릿수가 너무 큽니다.")
                p = _CTX.scaleb(D(1), k)
                return _CTX.divide(_CTX.multiply(xs[0], p).to_integral_value(decimal.ROUND_HALF_UP), p)
            if f in ("min", "max"):
                return min(xs) if f == "min" else max(xs)
            if f in ("sum", "avg"):
                t = D(0)
                for x in xs:
                    t = _CTX.add(t, x)
                return t if f == "sum" else _CTX.divide(t, D(len(xs)))
            return {"abs": lambda v: _CTX.abs(v), "sqrt": _CTX.sqrt, "floor": lambda v: v.to_integral_value(decimal.ROUND_FLOOR), "ceil": lambda v: v.to_integral_value(decimal.ROUND_CEILING)}[f](xs[0])
        raise CalcError("숫자와 + - * / % ** 괄호, " + "·".join(_FNS) + " 만 됩니다.")
    try:
        v = ev(tree)
    except (decimal.DivisionByZero, ZeroDivisionError):
        raise CalcError("0 으로 나눌 수 없습니다.")
    except decimal.InvalidOperation:
        raise CalcError("0 으로 나누었거나 셈할 수 없는 식입니다(음수의 제곱근 등).")
    except (decimal.Overflow, RecursionError, OverflowError):
        raise CalcError("수가 너무 큽니다.")
    if not v.is_finite():
        raise CalcError("수가 너무 큽니다.")
    return v


def show_num(v: decimal.Decimal) -> str:
    """소수 오차가 안 보이게: 정수는 그대로, 소수는 열두 자리까지(아주 작은 수는 유효 열두 자리)."""
    if v == 0:
        return "0"
    if abs(v) >= decimal.Decimal("1e60"):
        return format(decimal.Context(prec=15).plus(v), "E")
    r = v.quantize(decimal.Decimal("1e-12"), context=decimal.Context(prec=90, rounding=decimal.ROUND_HALF_UP)) if abs(v) >= decimal.Decimal("1e-6") else decimal.Context(prec=12).plus(v)
    t = format(r, "f")
    return (t.rstrip("0").rstrip(".") if "." in t else t) or "0"


def t_calc(args, _ctx=None):
    e = str(args.get("expr") or args.get("text") or "").strip()
    try:
        v = show_num(calc(e))
    except CalcError as x:
        raise base.ToolError(str(x), "0 으로는 나눌 수 없어 계산하지 못했습니다" if "0 으로" in str(x) else "수가 너무 커서 계산하지 못했습니다" if "너무" in str(x) else "식을 읽지 못해 계산하지 못했습니다", {"misuse": "두 가지" in str(x) or "두 수인지" in str(x)})
    i, _, f = v.partition(".")
    big = f"{int(i):,}" + ("." + f if f else "") if re.fullmatch(r"-?\d+", i) and len(i.lstrip("-")) > 3 else ""
    return {"text": f"{e} = {v}" + (f" ({big})" if big else ""), "structured": {"summary": f"계산: {big or v}"[:78], "value": v}}


# ---------------------------------------------------------------- 그림
def jpeg_size(b: bytes) -> tuple:
    i = 2
    while i + 9 < len(b):
        m, k = b[i + 1], int.from_bytes(b[i + 2:i + 4], "big")
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        i += 2 + k
    return 0, 0


def _num(v):
    if isinstance(v, bool):
        return None
    try:
        f = float(str(v).strip()) if not isinstance(v, (int, float)) else float(v)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _late(e) -> bool:
    return type(e).__name__ == "TimeoutError" or "imeout" in str(e)[:200]


class Points:
    """Browser 에 섞는다(혼자서는 못 쓴다)."""

    def init_points(self, lib: str):
        self.want_eye = False       # 앱이 이번 부름에서 화면 그림을 달라고 했나
        self.unit = ""              # "1000" 이면 자리를 0~1000 비율로
        self.eye = None             # 마지막으로 준 그림 {page, url, state, w, h, vw, vh, maps}
        self.stale_now = self.stale_before = False      # 이번 동작이 / 바로 앞 동작이 「화면이 바뀌어 다시 봄」 이었나. 바로 앞이 그랬으면 이번에는 그냥 한다(스스로 끝없이 바뀌는 화면). 그 사이 다른 동작을 했으면 처음부터
        self.cut = False            # 바로 앞 끌기가 도중에 멈췄나
        self.mix_fp = False         # 이번 화면 지문에 그림까지 섞나(새 도구만)
        self.chooser = None         # 뜬 파일 고르기 창 (탭, 창, 주소)
        self.hears = None           # 고르기 창을 듣고 있는 (탭, 함수)
        self.uploading = False
        self.froze = False          # 방금 보낸 것의 답이 늦었나
        self.old_ways: list = []    # 화면이 얼어 못 닫은 통로
        self.EYE_JS = "(arg)=>{" + lib + r"""
const els=[],info=[];let n=0;const w=r=>{for(const e of r.querySelectorAll('*')){if(n++>20000)return;if(e.shadowRoot)w(e.shadowRoot);if(!isText(e)||!vis(e))continue;const b=e.getBoundingClientRect();if(b.bottom<0||b.top>innerHeight||b.right<0||b.left>innerWidth)continue;
  els.push(e);info.push([sens(e)||n>20000,arg.vals?String(e.isContentEditable?'':e.value||'').slice(0,2000):'']);}};w(document);return{els,info,all:n>20000,text:arg.vals&&document.body?document.body.innerText.slice(0,200000):''};}"""
        self.COVER_JS = r"""(o,ix)=>{const h=document.createElement('div');h.style.cssText='position:fixed;inset:0;width:auto;height:auto;margin:0;padding:0;border:0;background:none;pointer-events:none;z-index:2147483647;overflow:hidden';const s=h.attachShadow({mode:'closed'});
for(const i of ix){const b=o.els[i].getBoundingClientRect(),d=document.createElement('div');d.style.cssText=`position:absolute;background:#3A3F4B;left:${b.left-1}px;top:${b.top-1}px;width:${b.width+2}px;height:${b.height+2}px`;s.append(d);}
document.documentElement.append(h);try{h.popover='manual';h.showPopover();}catch(x){}return h;}"""
        self.POINT_JS = "(e,arg)=>{" + lib + r"""
const b=up(e,a=>/^(A|BUTTON|SUMMARY|LABEL|INPUT|SELECT|TEXTAREA)$/.test(a.tagName)||/^(button|link|tab|menuitem|option|checkbox|radio|switch)$/.test((a.getAttribute&&a.getAttribute('role'))||'')||a.hasAttribute&&a.hasAttribute('onclick'));
const t=b&&T(b.innerText,200).length<=120?b:e,bare=t===e&&!b&&!isText(e)&&e.children.length>0,o=[],add=x=>{x=T(x,80);if(x&&!o.includes(x))o.push(x);};
if(!bare&&t.tagName!=='CANVAS'&&T(t.innerText,200).length<=120)for(const x of labels(t))add(x);else{add(t.getAttribute('aria-label'));add(t.getAttribute('title'));}
if(e.tagName==='CANVAS')add('그림판');
return{labels:o.slice(0,5),password:sens(e)||sens(t),search:isSearch(e),text:isText(e),multi:e.tagName==='TEXTAREA'||e.isContentEditable,file:e.tagName==='INPUT'&&e.type==='file',tag:e.tagName.toLowerCase()};}"""

    # ---------- 화면 그림 ----------
    def _photo(self, st) -> bytes:
        """지금 보이는 창 안쪽을 긴 변 1280 이하로(CSS 점보다 크게는 안 찍는다). 못 찍으면 빈 것."""
        c = self.ctx.new_cdp_session(self.page)
        try:
            z = float(self._send(c, "Page.getLayoutMetrics", {}, 1500)["cssVisualViewport"].get("zoom") or 1)
            k = min(1.0, EYE_MAX / max(st[0], st[1], 1))
            # clip 은 확대(Ctrl +)를 곱한 자리로 받는다. 그림 크기 = 창 크기 × 기기 배율 × scale
            r = self._send(c, "Page.captureScreenshot", {"format": "jpeg", "quality": EYE_Q, "clip": {"x": st[3] * z, "y": st[4] * z, "width": st[0] * z, "height": st[1] * z, "scale": k / (st[2] or 1)}}, 5000)
            return base64.b64decode(r["data"])
        except Exception as e:  # noqa
            self.froze = self.froze or _late(e)
            raise
        finally:
            self._bye(c)

    def _cover(self, seen) -> list | None:
        """비밀번호 칸 위에 잠깐 덮는다. 넣은 비밀번호가 글로 보이는 화면이면 None(그림을 주지 않는다)."""
        out = []
        try:
            for f in self.page.frames[:40]:
                try:
                    box = None
                    if f is not self.page.main_frame:
                        box = f.frame_element()
                        if not box.is_visible():
                            continue
                    h = f.evaluate_handle(self.EYE_JS, {"sk": self.pw_keys, "vals": bool(self.hidden)})
                    d = h.evaluate("o=>({info:o.info,all:o.all,text:o.text})")
                    if d["all"]:
                        raise ValueError("많음")
                except Exception:  # noqa — 못 읽은 안쪽 화면은 통째로 가린다. 바깥 화면을 못 읽으면 그림 없이
                    if f is self.page.main_frame or box is None:
                        self._uncover(out)
                        return None
                    out.append(box.evaluate_handle("e=>(" + self.COVER_JS + ")({els:[e]},[0])"))
                    seen.append("틀")
                    continue
                if self.hidden and self.hide(d["text"]) != d["text"]:
                    self._uncover(out)
                    return None
                ix = [i for i, (s, v) in enumerate(d["info"]) if s or v and self.hide(v) != v]
                if ix:
                    out.append(h.evaluate_handle(self.COVER_JS, ix))
                    seen.append(len(ix))
            if len(self.page.frames) > 40:
                self._uncover(out)
                return None
            if out:
                self.page.evaluate("()=>new Promise(r=>{requestAnimationFrame(()=>requestAnimationFrame(()=>r(1)));setTimeout(()=>r(0),300);})")
            return out
        except Exception:  # noqa
            self._uncover(out)
            return None

    @staticmethod
    def _uncover(hs):
        for h in hs:
            try:
                h.evaluate("h=>h.remove()")
                h.dispose()
            except Exception:  # noqa — 화면이 넘어가 이미 없음
                pass

    def _take_eye(self) -> tuple:
        """(그림, 그때의 창 상태). 못 찍으면 (b"", None)."""
        for _ in range(2):
            st = self.page.evaluate(STATE_JS)
            hs = self._cover([])
            if hs is None:
                return b"", None
            try:
                b = self._photo(st)
            finally:
                self._uncover(hs)
            if self.page.evaluate(STATE_JS) == st and jpeg_size(b)[0]:
                return b, st
        return b"", None

    def _forget_eye(self):
        x, self.eye = self.eye, None
        for _f, h in (x or {}).get("maps", {}).values():
            try:
                h.dispose()
            except Exception:  # noqa
                pass

    def _size(self, st) -> tuple:
        """자리를 읽는 틀의 크기(가로, 세로, 이름)."""
        if self.unit == "1000":
            return 1000, 1000, "비율"
        e = self.eye
        if e and e["page"] is self.page and e["state"][:3] == st[:3]:
            return e["w"], e["h"], "그림"
        return st[0], st[1], "창"

    def look_points(self, out: list, sc: dict):
        """look() 이 화면을 다 읽은 뒤: 그림(eye)·그림판 자리·새 도구의 지문. 무엇이 안 돼도 보기는 계속."""
        b = b""
        try:
            if self.want_eye:
                b, st = self._take_eye()
                self._forget_eye()
                if b:
                    w, h = jpeg_size(b)
                    maps = {}
                    for f in self.page.frames[:20]:
                        try:
                            maps[id(f)] = (f, f.evaluate_handle(SCROLLS_JS))
                        except Exception:  # noqa
                            pass
                    self.eye = {"page": self.page, "url": self.page.url, "state": st, "w": w, "h": h, "vw": st[0], "vh": st[1], "maps": maps, "words": self._words()}
                    sc["eye"] = {"b64": base64.b64encode(b).decode("ascii"), "w": w, "h": h, "vw": st[0], "vh": st[1]}
                else:
                    sc["eye_why"] = "화면 그림을 못 찍었거나 비밀번호가 보이는 화면"
            st = self.page.evaluate(STATE_JS)
            w, h, how = self._size(st)
            cs = self._canvases(st, w, h)
            if cs or self.want_eye or self.mix_fp:
                out.append(f"자리(x, y)는 {'화면 그림' if how == '그림' else '창' if how == '창' else '화면'} 기준 가로 0~{w}, 세로 0~{h}")
                out += [f"그림판 {i}: x {a[0]}~{a[2]}, y {a[1]}~{a[3]}" for i, a in enumerate(cs, 1)]
                sc["unit"], sc["canvases"] = {"w": w, "h": h, "how": how}, cs
            if self.mix_fp or cs and not self.view:            # 그림판이 있는 화면은 보기만 해도 그림까지 지문에 — 매번 달라지는 그림을 「같은 화면」 으로 세지 않게
                b = b or self._photo(st)
                sc["fp"] = hashlib.sha1(sc["fp"].encode() + b).hexdigest()[:12]
        except Exception:  # noqa — 그림이 없어도 일은 계속
            pass

    def _origin(self, f):
        """안쪽 화면의 왼쪽 위가 바깥 창의 어디인가."""
        x = y = 0.0
        while f is not self.page.main_frame:
            a = f.frame_element().evaluate(INNER_JS)
            x, y, f = x + a[0], y + a[1], f.parent_frame
        return x, y

    def _canvases(self, st, w, h) -> list:
        out = []
        for f in self.page.frames[:20]:
            try:
                if f is not self.page.main_frame and not f.frame_element().is_visible():
                    continue
                rs = f.evaluate(CANVAS_JS)
                x, y = self._origin(f) if rs else (0, 0)
            except Exception:  # noqa
                continue
            for r in rs:
                a, b, c, d = max(0, r[0] + x), max(0, r[1] + y), min(st[0], r[2] + x), min(st[1], r[3] + y)
                q = [round(a * w / st[0]), round(b * h / st[1]), round(c * w / st[0]), round(d * h / st[1])]
                if c - a >= 20 and d - b >= 20 and q not in out:      # 같은 자리에 겹친 층은 한 번만
                    out.append(q)
        return out[:12]

    # ---------- 자리 ----------
    def _spots(self, args, pts):
        """부른 자리들 → 창 안쪽 자리(CSS 점). 그림을 준 뒤 화면이 달라졌으면 None."""
        st, e = self.page.evaluate(STATE_JS), self.eye
        if e is not None and (e["page"] is not self.page or re.split(r"[?#]", e["url"])[0] != re.split(r"[?#]", self.page.url)[0] or e["state"] != st):
            return None
        if e is not None and e["url"] != self.page.url and e["words"] != self._words():      # 주소 끝(?·#)만 바뀐 것: 보이는 글까지 달라졌으면 다른 화면이다. 표시만 스스로 바꾸는 화면은 그대로 한다
            if not self.stale_before:
                return None
        w, h, how = self._size(st)
        out = []
        for x, y in pts:
            if not (0 <= x <= w and 0 <= y <= h):
                raise base.ToolError(f"그 자리({x:g}, {y:g})는 화면 밖입니다. x 는 0~{w}, y 는 0~{h} 안에서 고르세요. 화면 아래쪽은 browser_scroll 로 내려 보세요.", "화면 밖이라 누르지 못했습니다", {"misuse": True, "unit": {"w": w, "h": h, "how": how}})
            out.append((min(st[0] - 1, round(x * st[0] / w)), min(st[1] - 1, round(y * st[1] / h))))
        if e is not None and not self.stale_before:
            for f, x, y, _el in self._under(*out[0]):
                m = e["maps"].get(id(f))
                try:
                    moved = m is not None and m[1].evaluate(MOVED_JS, [x, y])
                except Exception:  # noqa — 안쪽 화면이 새로 열림
                    moved = True
                if moved:
                    return None
        return out

    def _words(self) -> str:
        try:
            return self.page.evaluate("()=>document.body?document.body.innerText.slice(0,100000):''")
        except Exception:  # noqa
            return ""

    def _stale(self):
        self.stale_now = True
        self._forget_eye()
        r = self.look(STALE_SAY, "화면이 바뀌어 누르기 전에 다시 봤습니다")
        r["structured"]["stale"] = True
        return r

    def _under(self, x, y) -> list:
        """그 자리에 있는 것까지의 길 [(화면, 그 안의 x, y, 요소)]."""
        f, out = self.page.main_frame, []
        for _ in range(8):
            try:
                el = f.evaluate_handle(DEEP_JS, [x, y]).as_element()
                out.append((f, x, y, el))
                g = el.content_frame() if el is not None else None
                if g is None:
                    break
                a = el.evaluate(INNER_JS)
            except Exception:  # noqa
                break
            f, x, y = g, x - a[0], y - a[1]
        return out

    def _focused(self):
        """지금 초점이 있는 (화면, 요소)."""
        f, el = self.page.main_frame, None
        for _ in range(8):
            try:
                el = f.evaluate_handle(FOCUS_JS).as_element()
                g = el.content_frame() if el is not None else None
            except Exception:  # noqa
                break
            if g is None:
                break
            f = g
        return f, el

    def _facts_at(self, el) -> dict:
        try:
            return el.evaluate(self.POINT_JS, {"sk": self.pw_keys})
        except Exception:  # noqa
            return {"labels": [], "password": False, "search": False, "text": False, "multi": False, "file": False, "tag": ""}

    @staticmethod
    def _pts(args, many=False) -> list:
        """x·y / points 를 너그럽게 읽는다."""
        v = args.get("points")
        if isinstance(v, dict):                    # {"start": …, "end": …}
            v = [v] if "x" in v else list(v.values())
        if isinstance(v, str):
            q = re.findall(r"-?\d+(?:\.\d+)?", v)
            v = [q[i:i + 2] for i in range(0, len(q) - 1, 2)]
        if isinstance(v, (list, tuple)) and v and all(_num(x) is not None for x in v):
            v = [v[i:i + 2] for i in range(0, len(v) - 1, 2)]
        out = []
        for p in v if isinstance(v, (list, tuple)) else []:
            p = re.findall(r"-?\d+(?:\.\d+)?", p) if isinstance(p, str) else p
            if isinstance(p, (list, tuple)) and len(p) == 4 and all(_num(q) is not None for q in p):      # [x1, y1, x2, y2]
                out.append((_num(p[0]), _num(p[1])))
                p = p[2:]
            p = [p.get("x"), p.get("y")] if isinstance(p, dict) else list(p) if isinstance(p, (list, tuple)) else []
            if len(p) < 2 or _num(p[0]) is None or _num(p[1]) is None:
                raise base.ToolError("points 는 [[x, y], [x, y]] 꼴의 숫자로 주세요.", "자리가 숫자가 아님", {"misuse": True})
            out.append((_num(p[0]), _num(p[1])))
        if len(out) > 400:
            raise base.ToolError("points 는 400개까지입니다. 나눠서 끄세요.", "점이 너무 많음", {"misuse": True})
        x, y = _num(args.get("x")), _num(args.get("y"))
        q = re.findall(r"-?\d+(?:\.\d+)?", args["x"]) if isinstance(args.get("x"), str) and args.get("y") is None else []
        if len(q) == 2:                            # x="300,300"
            x, y = float(q[0]), float(q[1])
        if x is not None and y is not None and (not many or len(out) < 2):
            out.insert(0, (x, y))
        elif (args.get("x") is not None or args.get("y") is not None) and (x is None or y is None):
            raise base.ToolError("x 와 y 를 둘 다 숫자로 주세요.", "자리가 숫자가 아님", {"misuse": True})
        return out

    # ---------- 크롬에 바로 보내기 ----------
    @staticmethod
    def _send(c, m, p, ms):
        try:
            return c.send(m, p, timeout=ms)
        except TypeError:                          # 때를 못 정하는 옛 판 묶음
            return c.send(m, p)

    def _bye(self, c):
        """통로를 닫는다. 답이 늦었던 통로는 화면이 풀릴 때까지 닫기도 기다리게 되므로 다음 동작 때 닫는다."""
        if self.froze:
            self.froze = False
            self.old_ways.append(c)
            return
        try:
            c.detach()
        except Exception:  # noqa
            pass

    def _sweep(self):
        """새 동작 앞: 얼었던 화면에 남겨 둔 통로를 닫는다(화면은 이미 대답하는 중)."""
        self._need_answer()
        self.froze = False
        while self.old_ways:
            self._bye(self.old_ways.pop())

    def _hold_keys(self, c, mods, down=True, bits=0) -> int:
        for m in mods if down else reversed(mods):
            k, code, vk, bit = MODS[m]
            bits = bits | bit if down else bits & ~bit
            self._put(c, "Input.dispatchKeyEvent", {"type": "rawKeyDown" if down else "keyUp", "key": k, "code": code, "windowsVirtualKeyCode": vk, "location": 1, "modifiers": bits})
        return bits

    def _put(self, c, m, p, ms=4000) -> bool:
        """하나 보냄. 화면이 얼어 답이 늦으면 False(보낸 것은 들어간다), 화면이 사라졌으면 False."""
        try:
            self._send(c, m, p, 600 if self.froze or self.held else ms)
            return True
        except Exception as e:  # noqa
            if _late(e):
                self.froze = True
            elif not self.page.is_closed():
                raise
            return False

    def _loose(self, c, ups):
        """누른 것을 뗀다: 무엇이 잘못됐든 끝까지."""
        for m, p in ups:
            try:
                self._send(c, m, p, 400 if self.froze else 1500)
            except Exception as e:  # noqa
                self.froze = self.froze or _late(e)

    def _mouse(self, act, pts, mods, extra_key=None, dx=0.0, dy=0.0):
        c = self.ctx.new_cdp_session(self.page)
        E, t_end = "Input.dispatchMouseEvent", time.time() + DRAG_SEC
        btn = "right" if act == "right" else "left"
        mask = {"left": 1, "right": 2}[btn]
        at, bits, down, drag, caught = pts[0], 0, False, None, []
        self.cut = False
        try:
            bits = self._hold_keys(c, mods)
            if extra_key:
                self._put(c, "Input.dispatchKeyEvent", {"type": "keyDown" if extra_key[3] and not bits & 7 else "rawKeyDown", "key": extra_key[0], "code": extra_key[1], "windowsVirtualKeyCode": extra_key[2], "modifiers": bits, **({"text": extra_key[3]} if extra_key[3] and not bits & 7 else {})})
            self._put(c, E, {"type": "mouseMoved", "x": at[0], "y": at[1], "modifiers": bits})
            if act == "wheel":
                self._put(c, E, {"type": "mouseWheel", "x": at[0], "y": at[1], "deltaX": dx, "deltaY": dy, "modifiers": bits})
                return
            if act == "move":
                return
            self.check_cancel()
            if act != "drag":
                for k in (1, 2) if act == "double" else (1,):
                    p = {"x": at[0], "y": at[1], "button": btn, "clickCount": k, "modifiers": bits}
                    down = True
                    self._put(c, E, dict(p, type="mousePressed", buttons=mask))
                    self._put(c, E, dict(p, type="mouseReleased", buttons=0))
                    down = False                   # 답이 늦어도 뗌은 이미 들어가 줄 서 있다
                    if self.page.is_closed() or self.held:
                        break
                return
            # 끌기: 화면이 스스로 「끌어 놓기」(HTML5)를 시작하면 진짜 창의 끌기로 넘어가지 않게 받아서 이어 준다
            c.on("Input.dragIntercepted", lambda e: caught.append(e.get("data")))
            self._put(c, "Input.setInterceptDrags", {"enabled": True})
            down = True
            self._put(c, E, {"type": "mousePressed", "x": at[0], "y": at[1], "button": btn, "buttons": mask, "clickCount": 1, "modifiers": bits})
            total = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) or 1
            step = max(6.0, total / 300)
            for a, b in zip(pts, pts[1:]):
                n = max(1 if len(pts) > 40 else 4, math.ceil(math.dist(a, b) / step))
                for i in range(1, n + 1):
                    self.check_cancel()
                    if time.time() > t_end:
                        raise base.ToolError("끌기가 너무 오래 걸려 중간에서 놓았습니다. browser_look 으로 다시 보세요.", "끌기가 오래 걸려 중간에서 놓았습니다")
                    if self.page.is_closed() or self.held:
                        self.cut = True            # 끝까지 못 끌었다 — 했다고 말하지 않게
                        return
                    at = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
                    if caught:
                        if drag is None:
                            drag = caught[0]
                            self._put(c, "Input.dispatchDragEvent", {"type": "dragEnter", "x": at[0], "y": at[1], "data": drag, "modifiers": bits})
                        self._put(c, "Input.dispatchDragEvent", {"type": "dragOver", "x": at[0], "y": at[1], "data": drag, "modifiers": bits})
                    else:
                        self._put(c, E, {"type": "mouseMoved", "x": at[0], "y": at[1], "button": btn, "buttons": mask, "modifiers": bits})
            self.page.wait_for_timeout(40)
            if caught:
                if drag is None:
                    drag = caught[0]
                    self._put(c, "Input.dispatchDragEvent", {"type": "dragEnter", "x": at[0], "y": at[1], "data": drag, "modifiers": bits})
                for _ in range(2):                 # 받을 곳이 정해지려면 그 자리에서 한 번 더
                    self._put(c, "Input.dispatchDragEvent", {"type": "dragOver", "x": at[0], "y": at[1], "data": drag, "modifiers": bits})
                self._put(c, "Input.dispatchDragEvent", {"type": "drop", "x": at[0], "y": at[1], "data": drag, "modifiers": bits})
                drag, down = None, False
                return
            self._put(c, E, {"type": "mouseReleased", "x": at[0], "y": at[1], "button": btn, "buttons": 0, "clickCount": 1, "modifiers": bits})
            down = False
        finally:
            ups = []
            if caught and drag is not None:
                ups.append(("Input.dispatchDragEvent", {"type": "dragCancel", "x": at[0], "y": at[1], "data": drag}))
            if down:
                ups.append((E, {"type": "mouseReleased", "x": at[0], "y": at[1], "button": btn, "buttons": 0, "clickCount": 1}))
            if extra_key:
                ups.append(("Input.dispatchKeyEvent", {"type": "keyUp", "key": extra_key[0], "code": extra_key[1], "windowsVirtualKeyCode": extra_key[2]}))
            for m in reversed(mods):
                ups.append(("Input.dispatchKeyEvent", {"type": "keyUp", "key": MODS[m][0], "code": MODS[m][1], "windowsVirtualKeyCode": MODS[m][2], "location": 1}))
            if act == "drag":
                ups.append(("Input.setInterceptDrags", {"enabled": False}))
            self._loose(c, ups)
            self._bye(c)

    def _press(self, combos) -> int:
        """글쇠 묶음을 차례로. 몇 개 쳤나."""
        c, n = self.ctx.new_cdp_session(self.page), 0
        K = "Input.dispatchKeyEvent"
        try:
            for mods, key, _name in combos:
                self.check_cancel()
                if self.held or self.page.is_closed():      # 앞 글쇠가 보내려던 것이 서 있으면 거기서 멈춘다
                    break
                on = []
                try:
                    bits = 0
                    for m in mods:
                        on.append((K, {"type": "keyUp", "key": MODS[m][0], "code": MODS[m][1], "windowsVirtualKeyCode": MODS[m][2], "location": 1}))
                        bits = self._hold_keys(c, [m], bits=bits)
                    if key:
                        k = {"key": key[0], "code": key[1], "windowsVirtualKeyCode": key[2], "modifiers": bits}
                        tx = key[3] if not bits & 7 else ""
                        on.append((K, dict(k, type="keyUp")))
                        self._put(c, K, dict(k, type="keyDown" if tx else "rawKeyDown", **({"text": tx, "unmodifiedText": tx} if tx else {})))
                finally:
                    self._loose(c, reversed(on))
                n += 1
                if not self.page.is_closed():
                    self.page.wait_for_timeout(25)
        finally:
            self._bye(c)
        return n

    def _typing(self, args) -> bool:
        out = []
        for x in read_keys(args.get("keys")):
            try:
                out.append(read_combo(x))
            except ValueError:
                return True                        # 못 읽는 것은 가리는 쪽으로
        return self._letters(out)

    @staticmethod
    def _letters(combos) -> bool:
        """글자를 치는 글쇠가 있나(Ctrl+Z · Esc · F2 처럼 값이 될 수 없는 것은 아님)."""
        return any(k and len(k[0]) == 1 and k[0] != " " and not set(m) & {"ctrl", "alt", "meta"} for m, k, _n in combos)

    def _write(self, text, multi) -> bool:
        """지금 초점 있는 곳에 글자를 하나씩. 자판에 없는 글자(한글 등)와 긴 글은 한꺼번에 넣는다. 줄바꿈은 엔터(보내기)로 눌리지 않게."""
        c = self.ctx.new_cdp_session(self.page)
        try:
            rest = re.sub(r"\r\n?", "\n", text)
            rest = rest if multi else rest.replace("\n", " ")
            for ch in re.findall(r"[\x20-\x7e]|[^\x20-\x7e]+", rest) if len(rest) <= 400 else [rest]:
                self.check_cancel()
                if self.held or self.page.is_closed():
                    return False                   # 끝까지 못 넣었다
                k = one_key(ch) if len(ch) == 1 else None
                if k is None:
                    self._put(c, "Input.insertText", {"text": ch})
                    continue
                p = {"key": k[0], "code": k[1], "windowsVirtualKeyCode": k[2]}
                try:
                    self._put(c, "Input.dispatchKeyEvent", dict(p, type="keyDown", text=ch, unmodifiedText=ch))
                finally:
                    self._loose(c, [("Input.dispatchKeyEvent", dict(p, type="keyUp"))])
            return True
        finally:
            self._bye(c)

    # ---------- 도구 ----------
    ACTS = {"move": "move", "hover": "move", "click": "click", "left": "click", "left_click": "click", "press": "click", "double": "double", "dblclick": "double", "double_click": "double", "doubleclick": "double", "right": "right", "right_click": "right", "rightclick": "right",
            "context": "right", "drag": "drag", "wheel": "wheel", "scroll": "wheel", "누르기": "click", "클릭": "click", "더블클릭": "double", "두번": "double", "오른쪽": "right", "우클릭": "right", "끌기": "drag", "드래그": "drag", "휠": "wheel", "바퀴": "wheel", "옮기기": "move", "이동": "move"}

    def _pw_screen(self) -> bool:
        """지금 화면에 비밀번호 칸이 보이나(못 읽으면 있는 것으로 본다)."""
        for f in self.page.frames[:20]:
            try:
                if f.evaluate("()=>[...document.querySelectorAll('input[type=password]')].some(e=>e.getClientRects().length)"):
                    return True
            except Exception:  # noqa
                return True
        return False

    def _keys_held(self, v):
        """누른 채 할 글쇠: (받침 글쇠들, 그 밖의 하나)."""
        mods, key, names = [], None, []
        for s in read_keys(v):
            if s.lower() in ("none", "null", "없음"):
                continue
            try:
                m, k, nm = read_combo(s)
            except ValueError:
                raise base.ToolError(f"「{s[:20]}」 은 모르는 글쇠입니다. Ctrl·Shift·Alt·Space 처럼 적으세요.", "모르는 글쇠", {"misuse": True})
            mods += [x for x in m if x not in mods]
            key = k or key
            names.append(nm)
        return mods, key, "+".join(names)

    def t_mouse(self, args):
        raw = str(args.get("action") or ("drag" if args.get("points") else "click")).strip().lower().replace(" ", "_").replace("-", "_")
        act = self.ACTS.get(raw)
        if act is None:
            raise base.ToolError("action 은 move·click·double·right·drag·wheel 가운데 하나입니다.", "모르는 동작", {"misuse": True})
        pts = self._pts(args, act == "drag")
        mods, key, held = self._keys_held(args.get("keys"))
        if act == "drag" and len(pts) < 2:
            raise base.ToolError("끌기에는 points 가 2개 이상 있어야 합니다: [[시작 x, y], [끝 x, y]].", "끌 자리가 모자람", {"misuse": True})
        if not pts and act != "wheel":
            raise base.ToolError("x, y 자리가 없습니다. 화면 그림이나 「그림판」 줄에서 자리를 고르세요.", "자리 없음", {"misuse": True})
        dx, dy = _num(args.get("dx")) or 0.0, _num({"down": 600, "up": -600, "아래": 600, "위": -600}.get(str(args.get("dy")).strip().lower(), args.get("dy")))
        if act == "wheel" and dy is None and args.get("dy") is not None:
            raise base.ToolError("dy 는 숫자로 주세요(아래로는 +, 위로는 -).", "휠을 얼마나 돌릴지 숫자가 아님", {"misuse": True})
        dy = (0.0 if dx else 600.0) if dy is None else dy
        self.begin(args)
        if self.held:
            return self._hold_first()
        self._sweep()
        if not pts:
            pts = [tuple(v / 2 for v in self._size(self.page.evaluate(STATE_JS))[:2])]
        at = self._spots(args, pts if act == "drag" else pts[:1])
        if at is None:
            return self._stale()
        path = self._under(*at[0])
        el = path[-1][3] if path else None
        name = self.hide(rules.norm((self._facts_at(el)["labels"] or [""])[0])[:30]) if el is not None else ""
        P = lambda p: f"({p[0]:g}, {p[1]:g})"      # noqa: E731
        spot = P(pts[0]) + (f" 「{name}」" if name else "")
        obj, on = (f"「{name}」" + rules_eul(name), f"「{name}」") if name else ("화면 한 곳을", "화면")      # 사용자께 보이는 줄에는 자리 숫자를 적지 않는다
        end = P(pts[-1])
        verb, face = {"move": (" 에 마우스 둠", f"{on} 위에 마우스를 두었습니다"), "click": (" 누름", f"{obj} 눌렀습니다"), "double": (" 두 번 누름", f"{obj} 두 번 눌렀습니다"),
                      "right": (" 오른쪽 단추로 누름", f"{obj} 마우스 오른쪽 단추로 눌렀습니다"), "drag": (f" 에서 {end} 로 끎", f"{on}에서 끌었습니다" if name else "화면에서 끌었습니다"),
                      "wheel": (" 에서 휠 돌림", f"{on} 위에서 휠을 돌렸습니다")}[act]
        pre = f"{held} 누른 채 " if held else ""
        self.check_cancel()
        self.start_act("browser_mouse", pre + {"move": f"{on} 위에 마우스 두기", "click": f"{on} 누르기", "double": f"{on} 두 번 누르기", "right": f"{on} 오른쪽 단추로 누르기", "drag": f"{on}에서 끌기", "wheel": f"{on} 위에서 휠 돌리기"}[act], args)
        self._fire(lambda: self._mouse(act, at, mods, key, dx, dy))
        self.mix_fp = True
        cut = act == "drag" and self.cut
        return self._after(f"{pre}{spot}{verb}." + (" 그러나 앞부분에서 멈췄고 끝까지 끌지 못했습니다. 화면을 보고 나머지를 다시 하세요." if cut else ""),
                           "끌다가 앞부분에서 멈췄습니다" if cut else f"{pre}{face}"[:78], 350 if act in ("wheel", "drag") else 250, {"partial": "끌기는 앞부분까지만 됐습니다"} if cut else None)

    def t_keys(self, args):
        text = args.get("text")
        text = "" if text is None else str(text)
        combos = []
        for s in read_keys(args.get("keys")):
            try:
                combos.append(read_combo(s))
            except ValueError:
                raise base.ToolError(f"「{s[:20]}」 은 모르는 글쇠입니다. Ctrl+Z · Shift+Alt+F · Enter · b 처럼 적으세요. 글자를 치려면 text 로 주세요.", "모르는 글쇠", {"misuse": True})
        if not combos and not text:
            raise base.ToolError("칠 글쇠(keys)나 글(text)이 없습니다.", "칠 것 없음", {"misuse": True})
        if len(combos) > 60:
            raise base.ToolError("글쇠는 한 번에 60개까지입니다.", "글쇠가 너무 많음", {"misuse": True})
        self.begin(args)
        if self.held:
            return self._hold_first()
        self._sweep()
        _f, el = self._focused()
        f = self._facts_at(el) if el is not None else self._facts_at(None)
        secret = bool(text) and (f["password"] or not f["search"] and rules.looks_secret(text))
        if secret:
            self.remember_secret(text)
        if text.strip():
            self.typed.append(text.strip())
        name = self.hide(rules.norm((f["labels"] or [""])[0])[:30]) if f["text"] else ""
        quiet, did = False, [rules.typed_note(name or "지금 자리", text, secret)] if text else []
        if combos:
            kind = "단축키" if any(x[0] for x in combos) else "키"
            quiet = self._letters(combos) and (f["password"] or self._pw_screen())      # 비밀번호 칸이 있는 화면에서는 초점이 어디든 무슨 글자를 쳤는지 적지 않는다
            did.append(f"글자 {len(combos)}개 누름" if quiet else (f"{kind} {combos[0][2]} 누름" if len(combos) == 1 else f"{kind} {len(combos)}개 누름"))
        self.check_cancel()
        self.start_act("browser_keys", (f"「{name}」 칸에 " if name else "") + ("글 치기" if text else did[-1].replace(" 누름", " 누르기")), args)
        n, whole = 0, True

        def go():
            nonlocal n, whole
            if text:
                whole = self._write(text, f["multi"])
            if combos:
                n = self._press(combos)
        self._fire(go)
        head = " · ".join(did) + (" (" + ", ".join(x[2] for x in combos)[:120] + ")" if len(combos) > 1 and not quiet else "") + "."
        if text and not f["text"]:
            head += " 글을 받는 칸에 초점이 없어 안 들어갔을 수 있습니다. 화면을 확인하세요."
        part = "글은 앞부분까지만 들어갔습니다" if not whole else f"키는 {len(combos)}개 가운데 {n}개까지만 눌렸습니다" if n < len(combos) else ""
        if part:
            head += f" 그러나 {part}. 화면을 보고 나머지를 이어서 하세요."
        self.mix_fp = True
        return self._after(head, part or " · ".join(did)[:78], 300, {"partial": part} if part else None)

    # ---------- 파일 올리기 ----------
    def _hear(self):
        """파일 고르기 창이 뜨는지 듣기 시작(크롬 손의 동작 바로 앞)."""
        p = self.page
        if self.hears is not None and self.hears[0] is p:
            return
        self._deaf()

        def on(fc):
            self.chooser = (p, fc, p.url)
            if not self.uploading and CHOOSER_SAY not in self.notes:
                self.notes.append(CHOOSER_SAY)
        p.on("filechooser", on)
        self.hears = (p, on)

    def _deaf(self):
        """그만 듣기 — 이제 사용자이 누르시면 파일 창이 그대로 뜬다."""
        x, self.hears = self.hears, None
        if x is not None:
            try:
                x[0].remove_listener("filechooser", x[1])
            except Exception:  # noqa — 닫힌 탭
                pass

    @staticmethod
    def _files(v) -> list:
        if isinstance(v, str):
            s = v.strip()
            try:
                v = json.loads(s) if s[:1] == "[" else [s]
            except ValueError:
                v = [s]
        fs = [str(x.get("path") or x.get("name") or "") if isinstance(x, dict) else str(x) for x in (v or [])]
        fs = [x.strip().strip('"') for x in fs if x.strip()]
        if not fs:
            raise base.ToolError("올릴 파일(files)이 없습니다.", "파일 없음")
        bad = [os.path.basename(x.replace("\\", "/")) or x for x in fs if not os.path.isfile(x)]
        if bad:
            raise base.ToolError("이런 파일이 없습니다: " + ", ".join(bad[:10]) + ". 아무것도 올리지 않았습니다.", "없는 파일: " + ", ".join(bad)[:60], {"missing": bad})
        return [os.path.abspath(x) for x in fs]

    def _live_chooser(self):
        x = self.chooser
        if x is None or x[0] is not self.page or x[0].is_closed() or x[2] != self.page.url:
            self.chooser = None
            return None
        return x[1]

    def _give(self, target, files, many):
        if len(files) > 1 and not many:
            raise base.ToolError("이 자리는 파일을 하나만 받습니다. 하나씩 올리세요.", "이 자리는 파일을 하나만 받아 올리지 못했습니다")
        self._fire(lambda: target.set_files(files, timeout=15000) if hasattr(target, "set_files") else target.set_input_files(files, timeout=15000))
        self.chooser = None

    def t_upload(self, args):
        files = self._files(args.get("files") or args.get("file"))
        names = [os.path.basename(x) for x in files]
        say = ", ".join(names)
        pts, drop = self._pts(args)[:1], args.get("drop") in (True, "true", 1)
        self.begin(args)
        if self.held:
            return self._hold_first()
        self._sweep()
        el = at = None
        if args.get("n") is not None:
            n, fr, el, o = self.find(args)
            f = self.facts(el, fr, known=o)
            self.expect(args, f)
            self.same_around(args, el, fr)
            if f["type"] != "file" or drop:
                el.scroll_into_view_if_needed(timeout=4000)
                b = el.bounding_box()
                if b is None:
                    raise base.ToolError(f"[{n}] 은 지금 화면에 보이지 않습니다.", "올리는 단추가 화면에 보이지 않습니다")
                at = (round(b["x"] + b["width"] / 2), round(b["y"] + b["height"] / 2))
        elif pts:
            q = self._spots(args, pts)
            if q is None:
                return self._stale()
            at = q[0]
        elif drop:
            st = self.page.evaluate(STATE_JS)
            at = (st[0] // 2, st[1] // 2)
        self.check_cancel()
        self.start_act("browser_upload", f"「{say[:50]}」 올리기", args)
        self.uploading = True
        try:
            ok = self._upload(files, el, at, drop, args.get("n") is not None)
        finally:
            self.uploading = False
        self.mix_fp = True
        if ok:
            return self._after(ok, "파일을 올렸습니다" if self.held or self.blocked else f"파일을 올렸습니다: {say}"[:78], 500, {"uploaded": names})
        r = self._after("파일을 넣지 못했습니다. 그 자리를 눌러도 파일 고르는 창이 뜨지 않았습니다. drop=true 로 끌어다 놓거나 다른 단추를 고르세요.", "파일 고르는 창이 뜨지 않아 올리지 못했습니다", 100)
        if not self.held:
            r["is_error"] = True
        return r

    def _upload(self, files, el, at, drop, by_n) -> str:
        say = ", ".join(os.path.basename(x) for x in files)
        if drop:
            self._drop_files(files, at)
            return f"파일을 그 자리에 끌어다 놓았습니다: {say}. 올라갔는지 화면에서 확인하세요."
        if at is None and el is not None:                 # 파일 칸 그대로
            self._give(el, files, el.evaluate("e=>e.multiple"))
            return f"파일을 넣었습니다: {say}."
        fc = self._live_chooser()
        if at is not None:
            old, self.chooser = fc, None
            for k in range(2 if by_n else 1):
                if k:                                     # 자리로 안 눌리는 단추(위를 덮은 것 등)는 요소로 한 번 더
                    try:
                        self._fire(lambda: el.click(timeout=3000, no_wait_after=True))
                    except Exception:  # noqa
                        pass
                else:
                    self._fire(lambda: self._mouse("click", [at], []))
                end = time.time() + (3 if k or not by_n else 2)
                while time.time() < end and self.chooser is None and not self.held and not self.page.is_closed():
                    self.check_cancel()
                    self.page.wait_for_timeout(80)
                if self.chooser or self.held or self.page.is_closed() or self.blocked:
                    break
            fc = self.chooser[1] if self.chooser else None if self.held else old
        if fc is not None:
            self._give(fc, files, fc.is_multiple())
            return f"파일을 넣었습니다: {say}."
        if at is None:
            got = []
            for f in self.page.frames[:20]:
                try:
                    got += f.query_selector_all("input[type=file]")
                except Exception:  # noqa
                    pass
            if len(got) == 1:
                self._give(got[0], files, got[0].evaluate("e=>e.multiple"))
                return f"파일을 넣었습니다: {say}."
            raise base.ToolError(("파일 칸이 여러 개입니다." if got else "이 화면에서 파일 칸을 찾지 못했습니다.") + " 올리는 단추의 번호(n)나 자리(x, y)를 함께 주세요. 끌어다 놓는 화면이면 drop=true.", "올릴 자리를 모름")
        return ""

    def _drop_files(self, files, at):
        """진짜 끌어다 놓기와 같은 사건(dragenter → dragover → drop)을 크롬이 내게 한다. 받지 않는 자리면 놓지 않는다(놓으면 크롬이 그 파일을 열어 버린다)."""
        path = self._under(*at)
        try:
            h = path[-1][0].evaluate_handle(DROP_OK_JS)
        except Exception:  # noqa
            h = None

        def go():
            c = self.ctx.new_cdp_session(self.page)
            E, p, done = "Input.dispatchDragEvent", {"x": at[0], "y": at[1], "data": {"items": [], "files": files, "dragOperationsMask": 1}}, False
            try:
                self._put(c, E, dict(p, type="dragEnter"))
                self._put(c, E, dict(p, type="dragOver"))
                self.page.wait_for_timeout(120)
                try:
                    ok = h.evaluate("s=>s.ok") if h is not None else False
                except Exception:  # noqa
                    ok = False
                if not ok:
                    raise base.ToolError("그 자리는 끌어다 놓은 파일을 받지 않습니다. 놓지 않았습니다. 올리는 칸의 자리를 고르거나 drop 없이 단추로 올리세요.", "그 자리는 끌어다 놓은 파일을 받지 않습니다")
                self._put(c, E, dict(p, type="dragOver"))
                done = True
                self._put(c, E, dict(p, type="drop"), 8000)
            finally:
                if not done:
                    self._loose(c, [(E, dict(p, type="dragCancel"))])
                self._bye(c)
        self._fire(go)

    # ---------- 앱이 미리 묻는 것 ----------
    def peek_point(self, args, fn):
        """창을 새로 띄우지 않고: 지금 화면의 사이트와 그 자리(글쇠면 초점 있는 곳)에 있는 것의 이름."""
        if self.ctx is None or not self._alive():
            raise base.ToolError("열린 크롬 창이 없습니다. browser_open 으로 먼저 여세요.", "열린 크롬 창이 없습니다", {"no_window": True})
        self.page.wait_for_timeout(1)
        if self.held:
            return {"text": "", "structured": dict(self.seen, held=self.waiting())}
        self._need_answer()
        fr, el = self.page.main_frame, None
        if fn == "browser_keys":
            fr, el = self._focused()
        elif fn == "browser_upload" and args.get("n") is not None:
            _n, fr, el, _o = self.find(args)
        else:
            try:
                pts = self._pts(args, args.get("action") == "drag")[:1]
                st = self.page.evaluate(STATE_JS)
                w, h, _how = self._size(st)
                if pts and 0 <= pts[0][0] <= w and 0 <= pts[0][1] <= h:
                    path = self._under(min(st[0] - 1, pts[0][0] * st[0] / w), min(st[1] - 1, pts[0][1] * st[1] / h))
                    fr, el = (path[-1][0], path[-1][3]) if path else (fr, None)
            except base.ToolError:                 # 자리가 이상하면 실제로 부를 때 알려 준다
                pass
        f = self._facts_at(el) if el is not None else {"labels": [], "password": False, "text": False}
        u = fr
        while u is not None and not rules.host_key(u.url):
            u = u.parent_frame
        host = rules.host_key(self.page.url)
        secret = f["password"] or bool(args.get("text")) and not f.get("search") and rules.looks_secret(str(args.get("text")))
        return {"text": "", "structured": {"host": host, "url": self.hide(self.page.url), "show_url": self.hide(rules.show_url(self.page.url)), "title": self.hide(rules.norm(self.page.title())[:80]),
                                           "company_google": rules.company_google(self.page.url, self.a.company_hosts), "n": None,
                                           "facts": {"host": host, "frame_host": rules.host_key(u.url) if u is not None else host, "kind": "point", "labels": [self.hide(x) for x in f["labels"]], "password": bool(f["password"]), "pw_screen": fn == "browser_keys" and self._typing(args) and (bool(f["password"]) or self._pw_screen()), "secret": bool(secret)}}}


# ---------------------------------------------------------------- 두뇌에게 보일 설명(짧게)
def tools(t, n):
    num, s = {"type": "number"}, {"type": "string"}
    return [
        t("browser_mouse", "화면 그림의 자리(x, y)를 마우스로 다룬다: 누르기·끌기·바퀴. 번호가 없는 그림판(캔버스)에. 끌기는 points 로 지나는 점들.",
          {"action": {"type": "string", "enum": ["move", "click", "double", "right", "drag", "wheel"]}, "x": num, "y": num, "points": {"type": "array", "items": {"type": "array", "items": num}}, "dy": num, "dx": num,
           "keys": {"type": "string", "description": "누른 채 할 글쇠"}}, ("action",)),
        t("browser_keys", "글쇠를 친다(keys: \"Ctrl+Z\", 쉼표로 여러 개). text 는 지금 초점 있는 곳에 글자로 친다(둘 다면 글 먼저).", {"keys": s, "text": s}),
        t("browser_upload", "사이트에 파일을 올린다. 올리는 단추·칸의 n 이나 x, y. 이미 뜬 고르기 창이면 files 만. 끌어다 놓는 곳이면 drop=true.",
          {"files": {"type": "array", "items": s}, "n": n, "x": num, "y": num, "drop": {"type": "boolean"}}, ("files",)),
        t("browser_calc", "계산기. 사칙연산·괄호·%·**, round·min·max·sum·abs·sqrt.", {"expr": s}, ("expr",)),
    ]
