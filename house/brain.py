# -*- coding: utf-8 -*-
"""두뇌 — 올라마 /api/chat 스트림. 말씀 → 두뇌 → 도구 → 결과 → 답. 두뇌가 도구 없이 답할 때까지 돈다(횟수 제한 없음).

빠르기: 두뇌에 보내는 앞부분(성격 · 도구 목록 · 지난 말)은 늘 같은 차례와 글자다. 바뀌는 것(때 · 관련해 배운 것)은 말씀 뒤에 붙이고 그대로 적어 둔다.
올라마가 앞부분을 다시 읽지 않아 첫 글자가 빨리 나온다. 두뇌를 따로 부르는 일은 켤 때 앞부분을 미리 읽히는 것 하나뿐이고, 말씀이 오면 바로 비킨다.

답은 나오는 대로 그대로 내보낸다. 생성을 끊는 것은 셋뿐: 본부장님의 「멈춤」, 연결 끊김, 똑같은 토막이 12번 넘게 이어질 때(그 생성만).
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from toolbox import OPEN_TOOL, USE_TOOL, tokens

REPEAT = 12


class Down(Exception):
    """두뇌 엔진이 끊겼다."""


class Bad(Exception):
    """두뇌 엔진이 하지 못한 까닭(쉬운 말)."""


def runaway(t: str) -> bool:
    """끝이 똑같은 토막 12번 넘게인가. 짧은 부호 줄(---, ㅋㅋㅋ)은 아주 길 때만."""
    t = t[-6000:]
    n = len(t)
    for p in range(1, 401):
        need = p * (REPEAT + 1)
        if need > n:
            break
        if t[n - p:] == t[n - 2 * p:n - p] and t[n - need:n - p] == t[n - need + p:]:
            unit = t[n - p:]
            if p >= 4 and len(set(re.findall(r"\w", unit))) >= 3 or n >= 600 and t[n - 600:n - p] == t[n - 600 + p:]:
                return True
    return False


class Split:
    """본문에 섞여 나온 <think>…</think> 와 <tool_call>…</tool_call> 을 가려 받는다. 도구 부르기로 읽히지 않으면 그대로 내보낸다."""

    MARKS = ("<think>", "</think>", "<tool_call>", "<function=")

    def __init__(self):
        self.buf, self.mode, self.calls = "", "text", []

    def _call_end(self) -> int:
        close = "</tool_call>" if self.buf.startswith("<tool_call>") else "</function>"
        i = self.buf.find(close)
        return i + len(close) if i >= 0 else -1

    def feed(self, t, end=False) -> list:
        self.buf += t
        out = []
        while True:
            if self.mode == "call":
                i = self._call_end()
                if i < 0 and not end:
                    return out
                i = len(self.buf) if i < 0 else i
                raw, self.buf, self.mode = self.buf[:i], self.buf[i:], "text"
                got = read_calls(raw)
                self.calls += got
                if raw and not got:
                    out.append(("text", raw))
                if end and not self.buf:
                    return out
                continue
            marks = ("</think>",) if self.mode == "think" else self.MARKS
            hit = min(((self.buf.find(m), m) for m in marks if m in self.buf), default=None)
            if hit:
                i, m = hit
                if self.buf[:i]:
                    out.append((self.mode, self.buf[:i]))
                if m in ("<think>", "</think>"):
                    self.buf, self.mode = self.buf[i + len(m):], "think" if m == "<think>" else "text"
                else:
                    self.buf, self.mode = self.buf[i:], "call"
                continue
            keep = 0 if end else max((k for m in marks for k in range(1, len(m)) if self.buf.endswith(m[:k])), default=0)
            give, self.buf = self.buf[:len(self.buf) - keep], self.buf[len(self.buf) - keep:]
            if give:
                out.append((self.mode, give))
            return out


def _args(a) -> dict:
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except ValueError:
            a = {}
    return a if isinstance(a, dict) else {}


def read_calls(raw: str) -> list:
    """글로 흘린 도구 부르기 → [{name, arguments}]. JSON 꼴과 <function=이름><parameter=칸> 꼴."""
    out = []
    for m in re.finditer(r"<function=([\w.\-]+)>(.*?)(?:</function>|$)", raw, re.S):
        a = {}
        for p in re.finditer(r"<parameter=([\w.\-]+)>\n?(.*?)\n?</parameter>", m.group(2), re.S):
            try:
                a[p.group(1)] = json.loads(p.group(2))
            except ValueError:
                a[p.group(1)] = p.group(2)
        out.append({"name": m.group(1), "arguments": a})
    if out:
        return out
    body = re.sub(r"</?tool_call>|```(?:json)?", " ", raw)
    dec, i = json.JSONDecoder(), 0
    while True:
        j = min((k for k in (body.find("{", i), body.find("[", i)) if k >= 0), default=-1)
        if j < 0:
            return out
        try:
            o, i = dec.raw_decode(body, j)
        except ValueError:
            return out
        for x in o if isinstance(o, list) else [o]:
            f = x.get("function") if isinstance(x, dict) and isinstance(x.get("function"), dict) else x
            if isinstance(f, dict) and isinstance(f.get("name"), str):
                out.append({"name": f["name"], "arguments": _args(f.get("arguments", f.get("parameters", {})))})


def clip(t: str, n: int) -> str:
    return t if len(t) <= n else t[:int(n * 0.7)] + "\n…(가운데 생략)…\n" + t[-int(n * 0.25):]


def size(m) -> int:
    return tokens(m.get("content") or "") + sum(tokens(c) for c in m.get("tool_calls") or []) + 1200 * len(m.get("images") or [])


def squeeze(m, n) -> dict:
    """줄인 꼴(도구 결과는 n 자로, 사진은 뺀다). 같은 글이면 늘 같은 꼴이 나온다."""
    m = {k: v for k, v in m.items() if k != "images"}
    return dict(m, content=clip(m["content"], n)) if m.get("role") == "tool" else m


def fit(system: str, old: list, now: list, room: int, st: dict) -> list:
    """문맥에 맞추기. old: [(글 번호, [msg…]), …] 지난 말들, now: 이번 말씀에서 오간 것, st: 어디까지 줄였나(대화마다 간직).
    넘칠 때만 한 번에 넉넉히(6할까지) 줄이고 그 자리를 적어 둔다 — 다음 번에도 앞부분이 같아서 두뇌가 다시 읽지 않는다.
    차례: 옛 도구 결과·사진 줄이기 → 이번 말씀의 앞쪽 도구 결과 → 가장 오래된 말부터 빼기 → 마지막 결과 줄이기. 최근 대화 글은 온전히."""
    room -= tokens(system)
    last = max((i for i, m in enumerate(now) if m.get("tool_calls")), default=0)

    def made():
        o = [[squeeze(m, 300) for m in ms] if i <= st.get("short", 0) else ms for i, ms in old if i >= st.get("from", 0)]
        n = [squeeze(m, 400) if 0 < i < st.get("now", 0) else m for i, m in enumerate(now) if not 0 < i < st.get("drop", 0)]
        return o, n, sum(size(m) for ms in o for m in ms) + sum(map(size, n))
    o, n, total = made()
    if total > room:
        goal = room * 0.6
        if old:
            st["short"] = old[-1][0]
            o, n, total = made()
        if total > goal and last:
            st["now"] = last
            o, n, total = made()
        for i, _ms in old:
            if total <= goal:
                break
            if i >= st.get("from", 0):
                st["from"] = i + 1
                o, n, total = made()
        for i in range(max(2, st.get("drop", 0) + 1), last + 1):      # 아주 긴 일: 이번 말씀의 앞쪽 주고받음(말씀과 마지막 주고받음은 남긴다)
            if total <= goal:
                break
            if now[i].get("role") == "assistant":
                st["drop"] = i
                o, n, total = made()
        if total > room:
            ts = [i for i, m in enumerate(n) if m.get("role") == "tool"]
            for i in ts:
                n[i] = squeeze(n[i], max(400, int(room * 1.6 / len(ts))))
            if n and n[0].get("role") == "user" and len(n[0]["content"]) > 4000 and sum(map(size, n)) > room:
                n[0] = dict(n[0], content=clip(n[0]["content"], max(2000, int(room * 1.8))))
    out = [m for ms in o for m in ms] + n
    if st.get("from") and old and out:
        out[0] = dict(out[0], content="(앞 대화는 길어서 여기 싣지 않았다. 필요하면 memory_find 로 찾는다.)\n\n" + out[0]["content"])
    return [{"role": "system", "content": system}] + out


class Brain:
    def __init__(self, cfg, eng, box, hands, slots, log, mask):
        self.cfg, self.eng, self.box, self.hands, self.slots, self.log, self.mask = cfg, eng, box, hands, slots, log, mask
        self.no_think, self.no_tools, self.ratio = set(), set(), 1.0
        self.warming, self.lock = threading.Event(), threading.Lock()

    # ---------------------------------------------------------------- 앞부분 미리 읽히기
    def warm(self, system):
        """두뇌를 메모리에 올리고 앞부분(성격·도구 목록)을 미리 읽혀 둔다. 말씀이 오면 바로 끊고 비킨다."""
        def go():
            with self.lock:
                stop = self.warming = threading.Event()
            model = self.slots.now()["brain"]
            tools, _show = self.box.pack(self.box.specs())
            t0 = time.time()
            try:
                got = self._stream(model, [{"role": "system", "content": system}, {"role": "user", "content": "."}], tools, stop, lambda k, t: None, 1)
                if not stop.is_set() and not got["down"]:
                    self.log("brain_warm", sec=round(time.time() - t0, 1), tokens=got["stat"].get("prompt_eval_count"))
            except Bad as e:
                if str(e) == "_again":
                    self.warm(system)
        threading.Thread(target=go, daemon=True).start()

    # ---------------------------------------------------------------- 올라마 스트림
    def _stream(self, model, messages, tools, stop, on, room_out) -> dict:
        """한 번 생성. on('text'|'think', 글). {text, think, calls, cut, why, down}."""
        u = urllib.parse.urlsplit(self.cfg["ollama_url"])
        body = {"model": model, "messages": messages, "stream": True, "keep_alive": self.cfg.get("keep_alive", -1),
                "options": dict(self.cfg.get("generation") or {}, num_ctx=int(self.cfg["num_ctx"]), num_predict=room_out)}
        if tools and model not in self.no_tools:
            body["tools"] = tools
        if self.cfg.get("think", True) and model not in self.no_think:
            body["think"] = True
        C = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        c, done = C(u.hostname, u.port or (443 if u.scheme == "https" else 80), timeout=3600), threading.Event()
        got = {"text": "", "think": "", "calls": [], "cut": False, "why": "", "down": False, "stat": {}, "first": 0.0}
        sp, seen, hold = Split(), 0, [""]

        def give(kind, t):
            nonlocal seen
            if kind == "text" and hold is not None and hold[0] is not None:      # 답 첫머리가 {"name": … 이면 도구 부르기인지 볼 때까지 붙든다
                hold[0] += t
                h = re.sub(r"^\s*(?:```(?:json)?\s*)?", "", hold[0])
                if not h or '{"name"'.startswith(re.sub(r"\s", "", h)[:7]) and len(h) < 8 or re.match(r"\{\s*\"name\"\s*:", h):
                    return
                t, hold[0] = hold[0], None
            got["first"] = got["first"] or time.perf_counter()
            got[kind] += t
            on(kind, t)
            seen += len(t)
            if seen >= 24:
                seen = 0
                got["cut"] = got["cut"] or runaway(got[kind][-6000:])
        got["sent"] = time.perf_counter()
        try:
            c.request("POST", u.path.rstrip("/") + "/api/chat", json.dumps(body, ensure_ascii=False).encode("utf-8"), {"Content-Type": "application/json"})

            def watch(sock=c.sock):
                while not done.wait(0.05):
                    if stop.is_set() or got["cut"]:
                        try:
                            sock.shutdown(2)
                        except OSError:
                            pass
                        return
            threading.Thread(target=watch, daemon=True).start()
            r = c.getresponse()
            if r.status != 200:
                raise Bad(self._why(r.status, r.read(4000).decode("utf-8", "replace"), model))
            while not got["cut"] and not stop.is_set():
                line = r.readline()
                if not line:
                    got["down"] = not (stop.is_set() or got["cut"])
                    break
                if not line.strip():
                    continue
                o = json.loads(line)
                if o.get("error"):
                    raise Bad(self._why(500, str(o["error"]), model))
                m = o.get("message") or {}
                if m.get("thinking"):
                    give("think", m["thinking"])
                if m.get("content"):
                    for kind, t in sp.feed(m["content"]):
                        give(kind, t)
                for x in m.get("tool_calls") or []:
                    f = x.get("function") or {}
                    got["calls"].append({"name": str(f.get("name") or ""), "arguments": _args(f.get("arguments"))})
                if o.get("done"):
                    got["why"], n = o.get("done_reason") or "", o.get("prompt_eval_count")
                    got["stat"] = {k: o.get(k) for k in ("prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration", "load_duration")}
                    guess = sum(map(size, messages)) + (tokens(tools) if tools else 0)
                    if isinstance(n, int) and n > max(500, guess * 0.6) and not any(x.get("images") for x in messages):      # 어림이 실제와 얼마나 다른지 배워 둔다(다시 읽지 않은 앞부분을 뺀 수면 건너뛴다)
                        self.ratio = max(0.7, min(1.8, 0.5 * self.ratio + 0.5 * n / max(1, guess)))
                    break
        except (OSError, ValueError, http.client.HTTPException):
            got["down"] = not (stop.is_set() or got["cut"])
        finally:
            done.set()
            c.close()
        if not got["cut"]:
            for kind, t in sp.feed("", end=True):
                give(kind, t)
        got["calls"] += sp.calls
        if hold[0]:
            calls = read_calls(hold[0]) if not got["down"] else []
            if calls:
                got["calls"] += calls
            else:
                got["text"] += hold[0]
                on("text", hold[0])
        return got

    def _why(self, status, raw, model) -> str:
        low = raw.lower()
        if "think" in low and "support" in low and model not in self.no_think:
            self.no_think.add(model)
            return "_again"
        if "tools" in low and "support" in low and model not in self.no_tools:
            self.no_tools.add(model)
            return "_again"
        if "memory" in low:
            return "메모리가 모자라 두뇌를 켜다가 멈췄습니다. 그림·영상을 만드는 중이면 끝난 뒤 다시 말씀해 주시거나, 창고에서 더 작은 두뇌를 끼워 주세요."
        if status == 404 or "not found" in low:
            return f"「{model}」 두뇌가 아직 이 PC 에 없습니다. 창고에서 받거나 다른 두뇌를 끼워 주세요."
        if "context" in low and ("exceed" in low or "length" in low):
            return "이야기가 길어 두뇌가 읽다가 멈췄습니다. 새 대화에서 이으면 됩니다."
        return "두뇌 엔진이 답하다 멈췄습니다: " + self.mask(re.sub(r"\s+", " ", raw))[:200]

    def _eyes(self, model, msgs) -> list:
        """사진: 두뇌가 볼 줄 알면 그대로, 모르면 「보는 눈」 자리의 모델이 대신 보고 글로 적어 준다."""
        if not any(m.get("images") for m in msgs) or self.eng.can(model, "vision") is not False:
            return msgs
        eye, out = self.slots.now()["eye"], []
        for m in msgs:
            if m.get("images"):
                say = "(지금 두뇌는 글만 읽는다. 「보는 눈」 자리에 사진 보는 모델을 끼우면 사진을 본다.)"
                if eye:
                    key = "eye:" + hashlib.sha1("".join(m["images"]).encode()).hexdigest()
                    say = self.box.db.get(key) or ""
                    if say:
                        m = dict({k: v for k, v in m.items() if k != "images"}, content=m["content"] + "\n" + say)
                        out.append(m)
                        continue
                    try:
                        r = self.eng.ollama("/api/chat", "POST", {"model": eye, "stream": False, "messages": [{"role": "user", "content": "이 사진에 보이는 것을 빠짐없이 한국어로 적어 주세요. 글자가 있으면 그대로 옮겨 적으세요.\n" + m["content"][:500], "images": m["images"]}],
                                                              "options": {"num_ctx": 8192}}, 1800)
                        say = "[사진에 보이는 것]\n" + str((r.get("message") or {}).get("content") or "")[:4000]
                        self.box.db.set(key, say)      # 같은 사진은 다시 묻지 않는다(지난 말의 글자도 그대로 남는다)
                    except Exception:  # noqa
                        say = "(사진 보는 모델이 답하다 멈췄다.)"
                m = dict({k: v for k, v in m.items() if k != "images"}, content=m["content"] + "\n" + say)
            out.append(m)
        return out

    # ---------------------------------------------------------------- 말씀 하나
    def turn(self, turn: dict, system: str, old: list, first: dict, ui) -> list:
        """끝까지 하고 이번에 오간 것(steps)을 돌려준다. ui: say(kind, 글) · tool(줄) · note(글) · save(steps). 실패하면 Bad."""
        stop, steps, empty, broke, gap = turn["stop"], [], 0, 0, False
        self.warming.set()      # 미리 읽히던 것은 비킨다
        sp, st = turn["speed"], turn["trim"]
        model, pool = self.slots.now()["brain"], ThreadPoolExecutor(8)
        old = [(i, self._eyes(model, x)) for i, x in old]
        first = self._eyes(model, [first])[0]

        def on(kind, t):
            nonlocal gap
            if kind == "text" and gap and t.strip():      # 도구 앞의 글과 뒤의 글 사이 한 줄
                gap = False
                ui.say("text", "\n\n")
            ui.say(kind, t)

        def save():      # 그림은 저장하지 않는다(파일로 남아 있다)
            ui.save([{k: v for k, v in m.items() if k != "images"} for m in steps])

        def talk(t):      # 이어 쓴 글은 바로 앞 글에 붙인다
            if steps and steps[-1]["role"] == "assistant" and not steps[-1].get("tool_calls"):
                steps[-1] = {"role": "assistant", "content": steps[-1]["content"] + t}
            else:
                steps.append({"role": "assistant", "content": t})
            save()
        try:
            while not stop.is_set():
                model, ctx = self.slots.now()["brain"], int(self.cfg["num_ctx"])
                specs = self.box.specs()
                tools, show = self.box.pack(specs)
                answer = max(1024, min(6144, ctx // 4))
                msgs = fit(system, old, [first, *steps], max(800, int((ctx - answer) / self.ratio) - tokens(tools)), st)
                left = ctx - int((sum(map(size, msgs)) + tokens(tools)) * self.ratio) - 64
                try:
                    got = self._stream(model, msgs, tools, stop, on, max(answer, left))
                except Bad as e:
                    if str(e) == "_again":
                        continue
                    raise
                q = got["stat"]
                sp["tokens"] = sp.get("tokens", 0) + (q.get("eval_count") or 0)
                sp["ns"] = sp.get("ns", 0) + (q.get("eval_duration") or 0)
                sp.setdefault("house_ms", round((got["sent"] - turn["at"]) * 1000, 1))      # 말씀을 받아 두뇌에 넘기기까지 이 집이 쓴 시간
                if got["first"]:
                    sp.setdefault("first_ms", round((got["first"] - turn["at"]) * 1000))
                    sp.setdefault("read", q.get("prompt_eval_count") or 0)
                if stop.is_set():
                    if got["text"]:
                        talk(got["text"])
                    break
                calls = [c for c in got["calls"] if c["name"]]
                if got["down"] and not calls:
                    broke += 1
                    if got["text"].strip():      # 하던 말은 남기고 그 뒤를 이어서
                        talk(got["text"])
                    if broke > 1:
                        raise Bad("두뇌 엔진(올라마)과의 연결이 끊겼습니다. 한 번 다시 이어 보았지만 또 멈췄습니다. 올라마를 켜신 뒤 다시 말씀해 주시면 됩니다.")
                    self.log("brain_down", again=1)
                    ui.note("두뇌 엔진이 끊겨 다시 잇는 중")
                    self.eng.start_ollama()
                    continue
                if not calls:
                    if not got["text"].strip() and not got["cut"] and not (steps and steps[-1]["role"] == "assistant" and steps[-1]["content"].strip()):
                        if empty:
                            raise Bad("두뇌가 빈 답을 냈습니다. 한 번 더 불러 보았지만 같았습니다. 다시 말씀해 주시거나 다른 두뇌를 끼워 주세요.")
                        empty = 1
                        continue
                    talk(got["text"])
                    if got["why"] == "length" and got["text"].strip():      # 길이에 걸려 잘린 답은 이어서
                        continue
                    break
                empty = broke = 0
                steps.append({"role": "assistant", "content": got["text"], "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls]})
                gap = gap or bool(got["text"].strip())
                save()
                res = list(pool.map(lambda c: self._call(c, specs, turn, ui), calls))
                steps += [{"role": "tool", "tool_name": c["name"], "content": r["text"]} for c, r in zip(calls, res)]
                see = [b for r in res for b in map(photo, r.get("see") or []) if b][:4]
                if see:      # 도구가 보여 주는 그림(크롬 화면). 최근 것만 그림으로 들고 있는다
                    for m in [m for m in steps if m.get("images")][:-2]:
                        m.pop("images")
                    steps += self._eyes(model, [{"role": "user", "content": "[화면 그림]", "images": see}])
                save()
        finally:
            pool.shutdown(wait=False)
        return [{k: v for k, v in m.items() if k != "images"} for m in steps]

    def _call(self, c, specs, turn, ui) -> dict:
        n, args = c["name"], c["arguments"]
        if n == OPEN_TOOL:
            g = str(args.get("group") or "")
            show = [json.dumps(s["tool"]["function"], ensure_ascii=False) for s in specs.values() if s["group"] == g]
            return {"text": "use_tool 의 name 과 args 에 넣어 부른다.\n" + "\n".join(show) if show else "그 묶음에는 지금 켜진 도구가 없다"}
        if n == USE_TOOL:
            n = str(args.get("name") or "")
            args = _args(args.get("args")) or {k: v for k, v in args.items() if k not in ("name", "args")}
        s = specs.get(n) or next((v for k, v in specs.items() if k.lower() == n.lower() or v["name"] == n), None)
        if not s:
            return {"text": f"「{n}」 이라는 도구는 없다. 있는 도구: " + ", ".join(list(specs)[:80])}
        row = ui.tool({"name": n, "label": s["label"], "state": "start", "summary": "", "media": []})
        r = self.hands.run(s, args, dict(turn, mark=lambda i: row(look=i)), lambda t: row(state="start", summary=self.mask(t)))
        row(state="done" if r["ok"] else "fail", summary=r["summary"], media=r["media"], **({"models": r["models"]} if r.get("models") else {}))
        fs = r.get("files") or []
        turn["images"] += [f["path"] for f in fs if f.get("path") and f.get("kind") == "image"]
        extra = "\n[파일] " + ", ".join(f["path"] or f["url"] for f in fs[:12]) if fs else ""
        return {"text": ("" if r["ok"] else "[안 됨] ") + clip(r["text"], 16000) + extra, "see": r.get("see")}


# -------------------------------------------------------------------- 저장된 글 → 두뇌에게
def photo(path) -> str | None:
    try:
        if os.path.getsize(path) > 30 << 20:
            return None
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except OSError:
        return None


def user_msg(text, files, left=8, extra="") -> tuple:
    m, ims = {"role": "user", "content": text}, []
    if files:
        m["content"] += "\n[붙인 파일] " + ", ".join(f"{f['name']} ({f.get('path') or ''})" for f in files)
    for f in files:
        if f.get("kind") == "image" and left > 0 and f.get("path"):
            b = photo(f["path"])
            if b:
                ims.append(b)
                left -= 1
    m["content"] += extra
    if ims:
        m["images"] = ims
    return m, left


def history(rows) -> list:
    """[(글 번호, [msg…]), …]. 사진은 최근 8장까지 그림으로, 그 앞은 파일 자리만."""
    out, left = [], 8
    for r in reversed(rows):
        if r["skip"]:
            continue
        if r["role"] == "user":
            m, left = user_msg(r["content"], json.loads(r["files"] or "[]"), left, r["extra"])
            out.append((r["id"], [m]))
            continue
        steps = json.loads(r["steps"] or "[]") or ([{"role": "assistant", "content": r["content"]}] if r["content"] else [])
        if steps and steps[-1].get("tool_calls"):      # 부르기만 하고 결과가 없는 끝은 뺀다
            steps = steps[:-1]
        if steps and steps[-1]["role"] == "tool":
            steps = steps + [{"role": "assistant", "content": "(여기까지 하고 멈췄다)"}]
        if steps:
            out.append((r["id"], steps))
    return out[::-1]


def stamp(at=None) -> str:
    t = time.localtime(at)
    return f"{t.tm_year}년 {t.tm_mon}월 {t.tm_mday}일 {'월화수목금토일'[t.tm_wday]}요일 {t.tm_hour:02d}시 {t.tm_min:02d}분"
