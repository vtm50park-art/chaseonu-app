# -*- coding: utf-8 -*-
"""컷 표: 말씀 한 줄 → 컷마다 구도 · 길이 · 도구 → 만들기 → 재료함 → 작업대에 차례대로.

컷 하나의 길: wait → (유료면 card) → make → fetch(바깥에서 만드는 중) → done · fail · no · stop
- 크레딧이 드는 컷이 여럿이어도 승인 카드는 하나. 승인받은 그 컷의 그 도구에만, 딱 한 번씩 쓴다.
- 바깥에 맡긴 번호(ticket)를 적어 두어서, 집이 꺼졌다 켜져도 새로 만들지 않고 받아 오기만 한다.
- 안 된 컷을 저절로 다시 만들지 않는다. 까닭을 적어 두고 나머지는 이어 간다.
"""
from __future__ import annotations

import concurrent.futures as cf
import copy
import json
import os
import re
import secrets
import threading
import time

import credit
import eyes
import kids
from sites import Say

from . import desk as D
from . import outside as O

COLS = ("n", "sec", "scene", "size", "angle", "lens", "move", "light", "sound", "line", "prompt", "negative", "kind", "tool", "model", "refs", "voice", "args", "text")
SAY_COLS = {"scene": "무슨 일이 벌어지나(한 줄)", "size": "구도: 전신·무릎 위·상반신·클로즈업·손·소품", "angle": "높이와 방향", "lens": "렌즈 mm", "move": "카메라 움직임", "light": "빛", "sound": "현장음", "line": "사람이 하는 말(없으면 빈칸)", "sec": "길이 초", "prompt": "영어 프롬프트", "text": "화면에 넣을 글(없으면 빈칸)"}
ASK = """다음 말씀을 영상 컷 표로 짠다. 표만 JSON 으로 답한다: {{"name":"작업 이름","ratio":"9:16","shots":[{{"sec":4,"scene":"","size":"","angle":"","lens":"35mm","move":"","light":"","sound":"","line":"","prompt":"","text":"","tool":""}}]}}
칸: {cols}
- prompt 는 영어로, 그 컷만 보고도 만들 수 있게(누가 · 무엇을 · 어디서 · 구도 · 렌즈 · 카메라 움직임 · 빛 · 질감). 같은 사람과 장소는 컷마다 같은 문장으로 적는다.
- 옆 컷과 구도나 카메라 움직임이 달라지게. 길이는 모두 더해 {sec}초쯤.
- tool 은 말씀에서 그 컷의 도구를 정했을 때만 kling · dropshot · topview, 아니면 빈칸.
{laws}
말씀: {brief}"""


class Pass:
    """승인받은 묶음의 표. hands 가 카드를 띄우려 할 때 이 표에 있는 부르기면 한 번만 그냥 지나간다. 표에 없으면 늘 하던 대로 카드가 뜬다."""

    def __init__(self, cards):
        self.cards, self.left, self.lock = cards, 0, threading.Lock()

    def ask(self, *a):
        with self.lock:
            if self.left > 0:
                self.left -= 1
                return True
        return self.cards.ask(*a)


def one(s, n, ratio) -> dict:
    """두뇌나 화면이 준 컷 하나를 고르게."""
    s = {k: s[k] for k in COLS if isinstance(s, dict) and s.get(k) not in (None, "")}
    s = {k: v if k in ("args", "refs", "sec", "n") else str(v)[:4000] for k, v in s.items()}
    out = dict(s, n=n, sec=D.num(s.get("sec"), 0.5, 60, 4.0), kind=s.get("kind") if s.get("kind") in ("video", "image", "voice", "sfx", "music") else "video", tool=s.get("tool") if s.get("tool") in O.NAME else "", ratio=ratio, state="wait")
    out["refs"] = [str(r) for r in s.get("refs") or []][:8] if isinstance(s.get("refs"), list) else []
    out["prompt"] = s.get("prompt") or s.get("scene") or s.get("line") or ""
    if not out["prompt"]:
        raise Say(f"{n}번 컷에 무엇을 찍을지 적으면 됩니다")
    D.guard(*[json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in out.items() if k not in ("negative", "state")])
    return out


def full_prompt(s) -> str:
    """프롬프트에 빠진 촬영 말만 덧붙인다."""
    p = s["prompt"].strip().rstrip(".")
    low = p.lower()
    more = [f"{s['lens']} lens" if s.get("lens") and s["lens"].lower().replace("mm", "") not in low else ""] + [s[k] for k in ("size", "angle", "move", "light") if s.get(k) and s[k].lower() not in low]
    say = f'The person says in Korean: "{s["line"]}"' if s.get("line") and s["line"] not in p and s["kind"] == "video" else ""
    return ". ".join([p, *[m for m in more if m], *([say] if say else []), *[x for x in s.get("add") or [] if x.lower() not in low]]) + "."


def read_table(text) -> dict:
    """두뇌 답에서 컷 표를."""
    t, dec = re.sub(r"```(?:json)?", " ", str(text or "")), json.JSONDecoder()
    for m in re.finditer(r"[{\[]", t):
        try:
            o, _ = dec.raw_decode(t, m.start())
        except ValueError:
            continue
        if isinstance(o, list) and o and isinstance(o[0], dict):
            return {"shots": o}
        if isinstance(o, dict) and isinstance(o.get("shots"), list) and o["shots"]:
            return o
    raise Say("컷 표를 짜다가 멈췄습니다. 한 번 더 말씀해 주시면 됩니다")


class Shots:
    def __init__(self, bench):
        self.b, self.dir, self.lock, self.live, self.gpu = bench, os.path.join(bench.dir, "shots"), threading.RLock(), {}, threading.Lock()
        os.makedirs(self.dir, exist_ok=True)
        self.out = O.Outside(self._look)

    # ---------------------------------------------------------------- 적어 두기
    def _p(self, i) -> str:
        if not re.fullmatch(r"t[0-9a-f]{8}", str(i)):
            raise Say("그 컷 표가 없습니다")
        return os.path.join(self.dir, i + ".json")

    def get(self, i) -> dict:
        with self.lock:
            if i in self.live:
                return self.live[i]["t"]
            try:
                return D.Desk._read(self._p(i))
            except OSError:
                raise Say("그 컷 표가 없습니다") from None

    def save(self, t):
        with self.lock:
            D.Desk._write(self._p(t["id"]), t)
        self.b.emit({"bench": t["bench"], "shots": self.view(t)})

    @staticmethod
    def view(t) -> dict:
        return {k: t.get(k) for k in ("id", "bench", "name", "state", "ratio")} | {"shots": [{k: v for k, v in s.items() if k not in ("args", "ticket", "poll", "add", "path")} for s in t["shots"]]}

    def list(self) -> list:
        out = [D.Desk._read(os.path.join(self.dir, n)) for n in os.listdir(self.dir) if n.endswith(".json")]
        return [self.view(t) for t in sorted(out, key=lambda t: -t["at"])]

    # ---------------------------------------------------------------- 짜기
    def draft(self, brief, sec=0, think=None) -> dict:
        """말씀 한 줄을 두뇌에게 보내 컷 표로(화면에서 시작할 때). 대화에서는 두뇌가 바로 표를 넣어 부른다."""
        brief = str(brief or "").strip()
        if not brief:
            raise Say("어떤 영상인지 한 줄 적어 주세요")
        if kids.say_blocked(brief):
            raise Say(kids.SAY)
        m = re.search(r"(\d+)\s*(초|분)", brief)
        sec = sec or (int(m.group(1)) * (60 if m.group(2) == "분" else 1) if m else 20)
        laws = self.b.methods.for_task(brief) if self.b.methods else ""
        return read_table((think or self.b.think)(ASK.format(cols=" / ".join(f"{k}={v}" for k, v in SAY_COLS.items()), sec=sec, laws=laws and "만드는 법:\n" + laws + "\n", brief=brief)))

    def new(self, shots, brief="", name="", ratio="9:16", bench="", cid=0) -> dict:
        if not isinstance(shots, list) or not shots:
            raise Say("컷을 하나 이상 적으면 됩니다")
        ratio = ratio if re.fullmatch(r"\d{1,2}:\d{1,2}", str(ratio)) else "9:16"
        D.guard(name)
        if brief and kids.say_blocked(brief):
            raise Say(kids.SAY)
        rows = [one(s, i, ratio) for i, s in enumerate(shots[:60], 1)]
        laws = self.b.methods.fields(brief + " " + " ".join(str(s.get("scene") or "") for s in rows)) if self.b.methods else {}
        for s in rows:
            self.fit(s, laws)
        w, h = (int(x) for x in ratio.split(":"))
        bench = bench or self.b.desk.new(name or brief[:40], [w, h])
        t = {"id": "t" + secrets.token_hex(4), "bench": bench, "name": name or brief[:40], "ratio": ratio, "brief": brief, "cid": cid, "state": "ready", "at": time.time(), "shots": rows}
        self.save(t)
        return t

    def fit(self, s, laws):
        """만드는 법의 값을 컷에: 도구 · 모델 · 해상도 · 길이 · 덧붙일 말 · 뺄 말. 말씀에서 정한 것이 늘 먼저."""
        v = laws.get(s["kind"]) or {}
        if s.get("line") and laws.get("speech"):
            v = dict(v, **laws["speech"])
        s["res"] = str(v.get("res") or "720p")
        if v.get("max_sec"):
            s["sec"] = min(s["sec"], float(v["max_sec"]))
        s["add"], s["likes"] = list(v.get("add") or [])[:6], list(v.get("models") or [])
        if v.get("avoid") and not s.get("negative"):
            s["negative"] = ", ".join(v["avoid"])[:600]
        if not s["tool"]:
            s["tool"] = "elevenlabs" if s["kind"] in ("voice", "sfx", "music") else next((g for g in v.get("tools") or [] if g == "local" or self.b.connected(g)), "local")

    # ---------------------------------------------------------------- 돌리기
    def start(self, t, only=(), stop=None, tell=None, on_card=None) -> dict:
        """바로 돌아온다. {t, stop, done(Event)}"""
        with self.lock:
            if t["id"] in self.live:
                return self.live[t["id"]]
            run = self.live[t["id"]] = {"t": t, "stop": stop or threading.Event(), "done": threading.Event(), "tell": tell or (lambda *_: None), "on_card": on_card or (lambda c: None)}
        threading.Thread(target=self._run, args=(run, set(only)), daemon=True, name="shots-" + t["id"]).start()
        return run

    def resume(self):
        """꺼지기 전에 바깥에 맡겨 둔 컷은 받아 오기만 한다."""
        for n in os.listdir(self.dir):
            if not n.endswith(".json"):
                continue
            t = D.Desk._read(os.path.join(self.dir, n))
            late = [s for s in t["shots"] if s["state"] == "fetch" and s.get("ticket")]
            for s in t["shots"]:
                if s["state"] in ("make", "card"):
                    s.update(state="stop", why="집이 꺼지면서 멈췄습니다. 다시 누르면 됩니다")
            if late:
                self.start(t, [s["n"] for s in late])
            elif t["state"] == "run":
                t["state"] = "stop"
                self.save(t)

    def _turn(self, run) -> dict:
        t = run["t"]
        return {"cid": t.get("cid") or 0, "text": "", "stop": run["stop"], "images": [], "t0": time.time()}

    def _run(self, run, only):
        t, stop = run["t"], run["stop"]
        try:
            todo = [s for s in t["shots"] if (not only or s["n"] in only) and s["state"] not in ("done",)]
            t["state"] = "run"
            self.save(t)
            plans, paid = {}, []
            for s in todo:
                if s["state"] == "fetch" and s.get("ticket"):
                    continue
                try:
                    D.guard(full_prompt(s), s.get("line"), s.get("negative") and "")
                    if eyes.refs(full_prompt(s), [self.b.file(r) for r in s.get("refs") or []]):      # 참고 그림
                        raise Say(kids.SAY)
                    if s["tool"] != "local":
                        if not self.b.connected(s["tool"]):
                            raise Say(f"{O.NAME[s['tool']]} 을 이으면 이 컷이 만들어집니다. 「{O.NAME[s['tool']]} 이어 줘」라고 말씀하시면 됩니다")
                        q = plans[s["n"]] = self.out.plan(dict(s, prompt=full_prompt(s) if s["kind"] in ("video", "image") else s["prompt"], refs=[self.b.file(r) for r in s.get("refs") or []]))
                        D.guard(json.dumps(q["args"], ensure_ascii=False))
                        s["model"] = q["model"] or s.get("model") or ""
                        if credit.paid(q["service"], q["tool"]):
                            paid.append(s)
                except Exception as e:  # noqa
                    self._bad(t, s, e)
            ok = {s["n"] for s in todo if s["state"] != "fail"}
            if paid and not stop.is_set():
                if not self._card(run, paid, plans):
                    ok -= {s["n"] for s in paid}
            go = [s for s in todo if s["n"] in ok and s["state"] != "fail"]
            with cf.ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(lambda s: self._one(run, s, plans.get(s["n"])), go))
        except Exception as e:  # noqa
            self.b.log("shots_fail", err=type(e).__name__)
        finally:
            for s in t["shots"]:
                if s["state"] in ("make", "card") or stop.is_set() and s["state"] == "wait":
                    s["state"] = "stop"
            t["state"] = "stop" if stop.is_set() else "done" if all(s["state"] == "done" for s in t["shots"]) else "part"
            self.save(t)
            with self.lock:
                self.live.pop(t["id"], None)
            run["done"].set()

    def _card(self, run, paid, plans) -> bool:
        """크레딧이 드는 컷들을 카드 한 장에."""
        t, by, sum_, blur = run["t"], {}, 0.0, False
        for s in paid:
            s["state"] = "card"
            q = plans[s["n"]]
            by.setdefault(q["service"], []).append(s)
            e = self.b.estimate(q)
            m = re.search(r"[\d,.]+", e)
            s["credit"] = e
            sum_, blur = sum_ + (float(m.group(0).replace(",", "")) if m else 0), blur or not m
        self.save(t)
        who = " · ".join(O.NAME[g] for g in by)
        what = f"컷 {len(paid)}개 한 번에 만들기 — " + " / ".join(f"{O.NAME[g]} {', '.join(str(s['n']) + '번' for s in ss)}({ss[0].get('model') or '기본'})" for g, ss in by.items()) + " — " + " · ".join(f"{s['n']}. {(s.get('scene') or s['prompt'])[:40]}" for s in paid[:8])
        est = (f"약 {sum_:,.0f} 크레딧" + (" + 모르는 몫" if blur else "")) if sum_ else "모름"
        yes = self.b.ask_card(t.get("cid") or 0, who, what[:600], est, run["stop"], run["on_card"])
        for s in paid:
            s.update({"state": "wait", "yes": True} if yes else {"state": "no", "why": "이 크레딧은 쓰지 않기로 하셨습니다"})
        self.save(t)
        return yes

    def _bad(self, t, s, e):
        why = str(e) if type(e).__name__ in ("Say", "ValueError") and "가" <= str(e)[:1] <= "힣" or str(e)[:1] in "「그" and str(e) else f"만들다가 멈췄습니다({type(e).__name__})"
        s.update(state="fail", why=self.b.app.mask(why)[:300])
        self.save(t)

    def _one(self, run, s, q):
        t, stop = run["t"], run["stop"]
        if stop.is_set():
            return
        try:
            tell = lambda p: run["tell"](t, s, p)      # noqa: E731
            if s["state"] == "fetch" and s.get("ticket"):
                files = self._fetch(run, s, tell)
            elif q is None:
                with self.gpu:      # 그래픽 한 장이라 이 PC 컷은 차례로
                    if stop.is_set():
                        return
                    s["state"] = "make"
                    self.save(t)
                    files = self.b.local(dict(s, prompt=full_prompt(s), refs=[self.b.file(r) for r in s.get("refs") or []]), self._turn(run), tell)
            else:
                s["state"] = "make"
                self.save(t)
                r = self._call(run, q["service"], q["tool"], q["args"], tell, bool(s.pop("yes", False)))
                if not r["ok"]:
                    raise Say(r["text"][:300])
                files = [f for f in r.get("files") or [] if f.get("path")]
                if not files:
                    k = self.out.ticket(r["text"])
                    if not k:
                        raise Say(f"{O.NAME[q['service']]} 이 맡았다는 번호를 받지 못했습니다. 그 서비스 화면에서 결과를 확인하면 됩니다")
                    s.update(state="fetch", ticket=k, service=q["service"], poll=q.get("poll") or {})
                    self.save(t)
                    files = self._fetch(run, s, tell)
            if files:
                self._place(t, s, files)
        except Exception as e:  # noqa
            if stop.is_set() or type(e).__name__ in ("Stopped", "Halt"):
                s["state"] = "fetch" if s.get("ticket") else "stop"
                self.save(t)
            else:
                self._bad(t, s, e)

    # ---------------------------------------------------------------- 도구 부르기
    def _look(self, g, tool, args) -> dict:
        """크레딧이 들지 않는 조회와 올리기."""
        if credit.paid(g, tool) and tool not in ("file_upload", "create_upload_url", "ta_upload_credential", "ta_upload_check_file"):
            raise Say("이 길로는 조회만 합니다")
        return self.b.app.box.servers[g].call(tool, args)

    def _call(self, run, g, tool, args, tell, yes) -> dict:
        """늘 쓰는 손(hands)으로 부른다: 아이 지키는 줄 · 열쇠 가림 · 결과 가져오기가 그대로 걸린다."""
        h = copy.copy(self.b.app.hands)
        h.cards = Pass(self.b.app.cards)
        h.cards.left = 1 if yes else 0
        sp = next((x for x in self.b.app.box.specs().values() if x["group"] == g and x["name"] == tool), None) or {"group": g, "name": tool, "raw": {}}
        return h.run(sp, args, self._turn(run), tell)

    def _fetch(self, run, s, tell) -> list:
        """다 될 때까지 묻는다. 멈춰도 바깥의 일은 계속되므로 번호는 남긴다."""
        g, stop, t0, gap, miss = s["service"], run["stop"], time.time(), self.b.poll_sec, 0
        sp = next((x for n in O.POLL[g] for x in self.b.app.box.specs().values() if x["group"] == g and x["name"] == n), None)
        if not sp:
            raise Say(f"{O.NAME[g]} 에 다 됐는지 묻는 길을 찾지 못했습니다. 그 서비스 화면에서 받으면 됩니다")
        while time.time() - t0 < 3 * 3600:
            if stop.wait(gap):
                return []
            r = self._call(run, g, sp["name"], self.out.poll_args(sp, s["ticket"], s.get("poll") or {}), tell, False)
            files = [f for f in r.get("files") or [] if f.get("path") and (f["kind"] == "image") == (s["kind"] == "image")]
            low = r["text"].replace("\\\"", "\"")
            if files and not waiting(low):
                return files
            if failed(low):
                raise Say(f"{O.NAME[g]} 에서 이 컷을 만들지 못했다고 합니다: {re.sub(chr(10), ' ', low)[:160]}")
            miss = miss + 1 if not r["ok"] else 0
            if miss > 20:
                raise Say(f"{O.NAME[g]} 에 묻는 길이 끊겼습니다. 다시 누르면 받아 오기부터 이어집니다")
            tell(f"{O.NAME[g]} 에서 만드는 중 {int(time.time() - t0)}초")
            gap = min(gap * 1.3, 15)
        raise Say(f"{O.NAME[g]} 이 세 시간이 지나도 끝나지 않았습니다. 다시 누르면 받아 오기부터 이어집니다")

    # ---------------------------------------------------------------- 작업대에 놓기
    def _place(self, t, s, files):
        want = "image" if s["kind"] == "image" else "audio" if s["kind"] in ("voice", "sfx", "music") else "video"
        f = next((x for x in files if x["kind"] == want), files[0])
        frm = {k: v for k, v in {"tool": s["tool"], "model": s.get("model"), "prompt": s["prompt"], "seed": s.get("seed"), "table": t["id"], "n": s["n"], "scene": s.get("scene"), "line": s.get("line")}.items() if v not in (None, "")}
        with self.lock:
            if s.get("into"):      # 다시 만든 컷: 있던 자리에
                r = self.b.desk.do(t["bench"], {"op": "replace", "clip": s["into"], "path": f["path"], "from": frm, "name": s.get("scene") or f["name"]})
                s["clip"] = s["into"]
            else:
                doc, where = self.b.desk.get(t["bench"]), {x["clip"]: x["n"] for x in t["shots"] if x.get("clip")}
                if want == "audio":
                    ahead = [x for x in D.lay(doc) if where.get(x["clip"]["id"], 1e9) < s["n"]]
                    at = (ahead[-1]["start"] + ahead[-1]["n"]) / doc["fps"] if ahead and s["kind"] != "music" else 0
                    r = self.b.desk.do(t["bench"], {"op": "add", "path": f["path"], "at": at, "role": s["kind"], "from": frm, "name": s.get("scene") or s.get("line") or f["name"]})
                else:
                    i = next((k for k, c in enumerate(D.track(doc, "video"), 1) if where.get(c["id"], 0) > s["n"]), None)
                    ops = {"op": "add", "path": f["path"], "from": frm, "name": s.get("scene") or f["name"], "out": s["sec"], "len": s["sec"], **({"index": i} if i else {})}
                    r = self.b.desk.do(t["bench"], ops)
                    if s.get("text"):
                        self.b.desk.do(t["bench"], {"op": "text", "text": s["text"], "clip": r["clips"][0]})
                s["clip"] = r["clips"][0]
            s.update(state="done", url=f["url"], file=f["id"], sec=round(D.length(self.b.desk.find(r["doc"], s["clip"])[3]), 2))
            s.pop("why", None), s.pop("ticket", None)
        self.save(t)
        self.b.emit({"bench": t["bench"], "changed": True})
        self.b.emit({"bin": True})

    # ---------------------------------------------------------------- 컷 다시 만들기
    def redo(self, bench, clips, tool="", prompt="", model="", cid=0, **kw) -> dict:
        """고른 컷만 같은 자리에 새로. 도구나 프롬프트를 바꿀 수 있다."""
        doc, rows = self.b.desk.get(bench), []
        for n, w in enumerate(clips, 1):
            _k, _cs, _n, c = self.b.desk.find(doc, w, ("video", "overlay", "audio"))
            old = c.get("from") or {}
            g = tool or old.get("tool") or "local"
            g = g if g in O.NAME else "local"
            p = (prompt if prompt.strip() else "") or old.get("prompt") or c["name"]
            x = one({"sec": round(D.length(c), 2) or 4, "scene": old.get("scene") or c["name"], "line": old.get("line"), "prompt": p, "tool": g, "model": model or (old.get("model") if g == old.get("tool") else ""), "kind": "image" if c["kind"] == "image" else "voice" if c["kind"] == "audio" else "video", "refs": kw.get("refs") or []}, n, ratio_of(doc["size"]))
            self.fit(x, self.b.methods.fields(p) if self.b.methods else {})
            x["into"] = c["id"]
            rows.append(x)
        t = {"id": "t" + secrets.token_hex(4), "bench": bench, "name": "다시 만들기", "ratio": ratio_of(doc["size"]), "brief": "", "cid": cid, "state": "ready", "at": time.time(), "shots": rows}
        self.save(t)
        return t


def ratio_of(size) -> str:
    return min((("9:16", 9 / 16), ("16:9", 16 / 9), ("1:1", 1.0), ("4:5", 0.8), ("3:4", 0.75), ("21:9", 21 / 9)), key=lambda r: abs(r[1] - size[0] / size[1]))[0]


def waiting(t) -> bool:
    return bool(O.WAIT.search(t)) and not re.search(r"(?i)\"?(?:status|state)\"?\s*[:=]\s*\"?(succe\w*|complete\w*|done|finished)", t)


def failed(t) -> bool:
    return bool(O.FAIL.search(t))
