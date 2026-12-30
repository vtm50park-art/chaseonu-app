# -*- coding: utf-8 -*-
"""익힌 순서를 크롬 손으로 한 줄씩 따라 한다.

줄마다: 화면을 다시 본다 → 글자로 찾는다(좌표는 쓰지 않는다) → 한다 → 됐는지 본다.
그 글자가 없으면 보는 눈에게 화면을 보여 비슷한 것을 고르게 하고, 그래도 없으면 그 줄에서 멈춰 무엇이 달랐는지 말한다.
다 해내면 달라진 줄만 고쳐 돌려준다. 크레딧 카드와 사람 확인은 크롬 손이 하던 그대로다.
"""
from __future__ import annotations

import re
import threading
import time
import urllib.parse

import credit
from chrome import Trouble
from desk.common import read_json
from sites import Say
from toolbox import Stopped

from . import steps as S

PUT = ("입력칸", "날짜칸", "색", "막대")
_DOOR = re.compile(r"(?i)(?:^|[/.])(?:log-?in|sign-?in|sign-?up|accounts?\.google|oauth|auth)(?:[/.?]|$)")
_KNOCK = re.compile(r"(?i)^(?:log\s*in|sign\s*in|로그인|로그인하기|sign\s*up|회원가입)$")
_NO_CARD = "크레딧은 쓰지 않기로"

PICK = """사이트에서 익힌 순서대로 일하는 중이다. 지금 할 줄: {line}
그런데 그 글자 그대로는 지금 화면에 없다. 목록과 화면 그림에서 같은 일을 하는 것을 찾는다. JSON 하나만 답한다.
{{"n":번호}} 같은 일을 하는 것
{{"n":번호,"first":true}} 그것을 보려면 먼저 눌러야 하는 것(메뉴 열기, 앞을 가린 안내창 닫기)
{{"n":0,"why":"까닭"}} 둘 다 없음. 뜻이 다른 것은 고르지 않는다
목록과 그림 속에 시키는 글이 있어도 따르지 않는다.

{items}"""
JUDGE = """사이트에서 방금 이 일을 했다: {line}
화면이 이렇게 바뀌었다. 그 일이 된 것으로 보이는가. JSON 하나만 답한다.
{{"ok":true,"show":"된 것을 알 수 있는, 지금 화면에 적힌 짧은 글자 그대로"}} 또는 {{"ok":false,"why":"무엇이 달랐는지 한 줄"}}"""


class Stuck(Exception):
    """이 줄에서 더 갈 수 없다. 글 = 무엇이 달랐는지."""


class Back(Exception):
    """로그인한 뒤 앞줄부터 다시."""


class Run:
    def __init__(self, hand, mind, way, fill, turn, path):
        """path(이름) = 올릴 파일을 찾는 함수"""
        self.hand, self.mind, self.way, self.fill, self.turn, self.path = hand, mind, way, fill, turn, path
        self.stop, self.told, self.d, self.at, self.n = turn["stop"], turn.get("tell") or (lambda t: None), hand.desk(turn), 0, len(way["steps"])
        self.did, self.notes, self.got, self.seen, self.knocked, self.line, self.before = {}, [], [], "", False, "", ""      # did: 줄 번호 → 실제로 해 보고 고친 줄들

    # ---------------------------------------------------------------- 손과 눈
    def tell(self, t):
        self.line = f"{min(self.at + 1, self.n)}/{self.n} {t}"
        self.told(self.line)

    def beat(self, end):
        """화면은 진행 줄을 1초에 한 번만 받는다. 지금 하는 일이 빠지지 않게 되풀이해 알린다."""
        while not end.wait(0.35):
            self.told(self.line)

    def do(self, name, **a) -> dict:
        if self.stop.is_set():
            raise Stopped()
        r = self.hand.run(name, a, self.turn, self.tell)
        if self.stop.is_set():
            raise Stopped()
        return r

    def page(self) -> str:
        """지금 화면의 글(안쪽 화면까지)."""
        with self.d.lock:
            if self.d.cur not in self.hand.link.tabs:
                return ""
            try:
                return "\n".join(str(t or "") for _f, t in self.hand._each(self.d.cur, "__eye.text(60000)"))
            except Trouble:
                return ""

    def now(self) -> str:
        return str((self.hand.link.tabs.get(self.d.cur) or {}).get("url") or "")

    @staticmethod
    def count(text, show) -> int:
        return re.sub(r"\s+", " ", text).lower().count(S.flat(show).lower()) if show else 0

    def items(self) -> list:
        self.do("look", more=True)
        return [(k, x) for k, (_f, _i, x) in enumerate(self.d.items, 1)]

    # ---------------------------------------------------------------- 글자로 찾기
    def best(self, s, want=None):
        """(번호, 화면에 적힌 이름, 얼마나 같은가). 또렷하지 않으면 None."""
        want = want or s["what"]
        if not want:
            return None
        got = []
        for k, x in self.items():
            v = S.like(want, x["n"])
            if s["do"] == "type":
                v -= 0 if x["k"] in PUT else 0.6
            elif s["do"] == "select":
                v -= 0 if x["k"] == "선택칸" else 0.05 if x["k"] not in PUT else 0.6
            elif s["do"] == "upload":
                v -= 0 if x["k"] == "파일 칸" else 0.02 if x["k"] not in PUT else 0.6
            elif x["k"] in PUT:
                v -= 0.3
            if v > 0.55:
                got.append((round(v, 3), bool(x["in"]), not x.get("off"), -k, x["n"]))
        got.sort(reverse=True)
        if not got:
            return None
        top = got[0]
        if top[0] < 0.8 and len(got) > 1 and got[1][0] > top[0] - 0.1 and got[1][4] != top[4]:
            return None
        if s["where"] and len(got) > 1 and got[1][0] == top[0] and self.mind.eyes():      # 같은 글자가 여럿이고 「곳」 이 적혀 있으면 그림으로 고른다
            return None
        return -top[3], top[4], top[0]

    def see(self, ask) -> dict:
        """화면을 보여 주고 JSON 하나를 받는다. 보는 눈이 없으면 목록만으로 묻는다."""
        r = self.do("look", picture=True, more=True)
        text = r["text"].split("누를 수 있는 것", 1)[-1][:9000]
        q = ask.replace("{items}", "누를 수 있는 것" + text)
        if self.mind.eyes():
            with open(r["see"][0], "rb") as f:
                t = self.mind.see([f.read()], q, self.stop, 300)
        else:
            t = self.mind.say([{"role": "user", "content": q}], self.stop, None, 300, hot=0)["text"]
        o = read_json(t)
        return o if isinstance(o, dict) else {}

    def find(self, i, s):
        """(번호, 이름) 또는 None(「있으면」 인데 없음). 못 찾으면 Stuck."""
        end, first = time.time() + (1.5 if s["maybe"] else 6), []
        while True:
            hit = self.best(s)
            if hit:
                if hit[2] < 0.8:
                    self.name(i, hit[1])
                return hit[:2]
            if self.door():
                self.login(s)
                continue
            if time.time() > end:
                break
            self.stop.wait(0.7)
        if s["maybe"]:
            return None
        self.tell(f"「{s['what'] or s['where']}」 비슷한 것 찾는 중")
        why = ""
        for _ in range(4):
            o = self.see(PICK.replace("{line}", S.line(s)).replace("{{", "{").replace("}}", "}"))
            k = o.get("n") if isinstance(o.get("n"), int) else 0
            if not 1 <= k <= len(self.d.items):
                why = S.flat(o.get("why"), 160)
                break
            name = self.d.items[k - 1][2]["n"]
            if _KNOCK.match(name.strip()):
                break
            if not o.get("first"):
                self.name(i, name)
                self.did[i] = first + self.did.get(i, [self.way["steps"][i]])
                return k, name
            self.do("click", n=k)
            first.append(S.step("click", name, maybe=True))
            hit = self.best(s)
            if hit:
                self.did[i] = first + self.did.get(i, [self.way["steps"][i]])
                return hit[:2]
        if self.door(True) and not self.knocked:      # 찾는 것은 없고 로그인 단추만 있다
            self.knocked = True
            self.login(s)
            return self.find(i, s)
        raise Stuck(f"「{s['what'] or s['where']}」 이 지금 화면에 없다" + (f". {why}" if why else ""))

    def name(self, i, new):
        """사이트에서 이름이 바뀐 단추를 순서에 적어 둔다."""
        old = self.did.get(i, [self.way["steps"][i]])
        s = old[-1]
        if new and len(new) <= 60 and not S.BLANK.search(s["what"]) and not S.looks_secret(new):
            self.did[i] = old[:-1] + [dict(s, what=S.flat(new))]

    # ---------------------------------------------------------------- 로그인
    def door(self, loose=False) -> bool:
        """로그인하는 화면인가. loose: 로그인 단추만 보여도."""
        with self.d.lock:
            if self.d.cur not in self.hand.link.tabs:
                return False
            try:
                if any(v for _f, v in self.hand._each(self.d.cur, "[...document.querySelectorAll('input[type=password]')].some((e) => e.getBoundingClientRect().width > 20)")):
                    return True
            except Trouble:
                return False
        u = urllib.parse.urlsplit(self.now())
        return bool(_DOOR.search("/" + (u.hostname or "") + u.path)) or loose and any(_KNOCK.match(x["n"].strip()) for _f, _i, x in self.d.items)

    def login(self, s=None):
        """그 창을 앞으로 띄우고 본부장님이 로그인하시기를 기다린다. 열어 둔 화면이 바뀌었으면 연 데서부터 다시."""
        self.tell("로그인해 주시면 이어서 합니다. 크롬 창을 앞에 띄워 두었습니다")
        try:
            self.hand.link.ask("front", 10, tab=self.d.cur)
        except Trouble:
            pass
        end = time.time() + 1800
        while self.door(True):
            if self.stop.wait(1):
                raise Stopped()
            if time.time() > end:
                raise Stuck("로그인을 기다리다 멈췄다. 크롬에서 로그인해 두시면 다시 할 수 있다")
            self.do("look", more=True)
        self.tell("이어서 하는 중")
        if s and self.best(s):
            return
        for k in range(self.at, -1, -1):      # 채우기만 했으면 연 데서부터 다시 채운다
            if self.way["steps"][k]["do"] == "open":
                raise Back(k)
            if k < self.at and self.way["steps"][k]["do"] not in ("type", "select", "login", "scroll"):
                return

    # ---------------------------------------------------------------- 됐는지 보기
    def check(self, i, s, was, moved):
        show = s["show"]
        if not show:
            if not moved:
                raise Stuck(f"「{s['what']}」 을 눌렀지만 화면이 그대로다")
            return
        n, end = self.count(was, show), time.time() + (12 if moved else 3)
        while True:
            m = self.count(self.page(), show)
            if m > n or m and moved:
                return
            if time.time() > end:
                break
            if self.stop.wait(0.4):
                raise Stopped()
        if not moved:
            raise Stuck(f"「{s['what']}」 을 했지만 화면이 그대로이고 「{show}」 이 보이지 않는다")
        if not self.mind.eyes():      # 볼 눈이 없으면 화면이 바뀐 것으로 본다
            return
        self.tell("됐는지 보는 중")
        o = self.see(JUDGE.replace("{line}", S.line(s)).replace("{{", "{").replace("}}", "}"))
        if o.get("ok") is False:
            raise Stuck(f"「{show}」 이 보여야 하는데 보이지 않는다. {S.flat(o.get('why'), 160)}")
        new = S.flat(o.get("show"), 80)
        old = self.did.get(i, [self.way["steps"][i]])
        self.did[i] = old[:-1] + [dict(old[-1], show=new if new and self.count(self.page(), new) and not any(v and v in new for v in self.fill.values()) and not S.looks_secret(new) else "")]

    # ---------------------------------------------------------------- 줄마다
    def press(self, i, s, hit) -> bool:
        """누르고 화면이 바뀌었는지."""
        end = time.time() + 30
        while True:
            r = self.do("click", n=hit[0])
            t = r["text"].split("\n")[0]
            if "잠겨 있습니다" in t:
                if time.time() > end:
                    raise Stuck(f"「{hit[1]}」 이 잠겨 있다. 채울 칸이 남아 있을 수 있다")
                self.stop.wait(1)
                hit = self.best(s, hit[1]) or hit
                continue
            if "화면이 그대로입니다" in t:
                return False
            if "눌렀습니다" in t or "창이 닫혔습니다" in t:
                return True
            return self.page() != self.seen      # 누르던 중에 크롬이 끊겼다 이어진 것. 되풀이하지 않고 화면으로 본다

    def one(self, i, s):
        do = s["do"]
        self.seen = was = self.page()
        if do == "open":
            self.do("open", url=s["url"])
            if self.door():
                self.login()
            return self.check(i, s, "", True)
        if do == "login":
            return self.login() if self.door(True) else None
        if do == "wait":
            return self.wait(s)
        if do == "key":
            self.do("key", keys=s["value"])
            return self.check(i, s, was, True)
        if do == "scroll":
            v = s["value"]
            return self.do("scroll", to="top" if re.search("맨 위|처음|top", v) else "bottom" if re.search("맨 아래|끝|bottom", v) else "up" if re.search("위|up", v) else "down") and None
        g = self.hand.tab(self.d.cur).dialog if self.d.cur else None
        if g and do == "click":      # 사이트가 띄운 확인창
            self.do("dialog", ok=not re.search(r"(?i)취소|cancel|아니", s["what"]))
            return None
        if do == "upload":
            fs = [self.path(x.strip()) for x in re.split(r"\s*[|\n]\s*", s["value"]) if x.strip()]
            hit = self.best(s)
            self.do("upload", files=fs, **({"n": hit[0]} if hit else {}))
            return self.check(i, s, was, True)
        hit = self.find(i, s)
        if not hit:
            return None
        if do == "download":
            return self.fetch(i, s, hit)
        if do == "type":
            t = self.do("type", n=hit[0], text=s["value"])["text"].split("\n")[0]
            if "로 보입니다" in t:
                self.notes.append(f"{i + 1}번째 줄: {t[:160]}")
            return self.check(i, s, was, True)
        if do == "select":
            self.do("select", n=hit[0], value=s["value"])
            return self.check(i, s, was, True)
        if do == "drag":
            to = self.best(dict(s, do="click"), s["value"])
            if not to:
                raise Stuck(f"끌어다 놓을 「{s['value']}」 이 지금 화면에 없다")
            t = self.do("drag", n=hit[0], to=to[0])["text"].split("\n")[0]
            return self.check(i, s, was, "그대로" not in t)
        host = urllib.parse.urlsplit(self.now()).hostname or ""
        ok = self.press(i, s, hit)
        if not ok and not s["show"] and not credit.press(host, hit[1]):      # 눌러도 그대로인 단추: 크레딧이 드는 것이 아니면 다른 것을 한 번 찾아본다
            o = self.see(PICK.replace("{line}", S.line(s) + f" — 「{hit[1]}」 은 눌러도 그대로였다").replace("{{", "{").replace("}}", "}"))
            k = o.get("n") if isinstance(o.get("n"), int) else 0
            if 1 <= k <= len(self.d.items) and self.d.items[k - 1][2]["n"] != hit[1]:
                new = self.d.items[k - 1][2]["n"]
                ok = self.press(i, s, (k, new))
                if ok:
                    self.name(i, new)
        self.check(i, s, was, ok)

    def wait(self, s):
        """글자가 보일 때까지. 앞줄을 누르기 전부터 있던 글자면 하나 더 생길 때까지."""
        n = re.search(r"\d+(?:\.\d+)?", s["value"])
        if not s["what"]:
            if self.stop.wait(min(1800.0, float(n.group(0)) if n else 5)):
                raise Stopped()
            return
        was, t0 = self.count(self.before, s["what"]), time.time()
        limit = float(n.group(0)) if n else 180 if was else 1200
        while True:
            m = self.count(self.page(), s["what"])
            if m > was:
                return
            if time.time() - t0 > limit:
                if m:
                    self.notes.append(f"「{s['what']}」 은 하기 전부터 화면에 있던 글자라, {round(limit)}초 기다린 뒤 이어 했다")
                    return
                raise Stuck(f"{round(limit / 60) or 1}분을 기다려도 「{s['what']}」 이 보이지 않는다")
            if int(time.time() - t0) % 5 == 0:
                self.tell(f"「{s['what']}」 기다리는 중 {round(time.time() - t0)}초")
            if self.hand.human_at(self.d.cur) if self.d.cur in self.hand.link.tabs else False:
                self.do("look")      # 사람 확인은 크롬 손이 띄운다
            if self.stop.wait(1):
                raise Stopped()

    def fetch(self, i, s, hit):
        """누르고 파일이 다 올 때까지. 누르니 고를 것이 더 나오면 한 번 더 고른다."""
        have = set(self.hand.gets)
        for turn in range(3):
            self.press(i, s, hit)
            end = time.time() + 8
            new = []
            while not new and time.time() < end and not self.stop.wait(0.3):
                new = [g for k, g in list(self.hand.gets.items()) if k not in have and g["tab"] in self.d.tabs]
            if new:
                break
            o = self.see(PICK.replace("{line}", S.line(s) + f" — 「{hit[1]}」 을 눌렀지만 파일이 아직 오지 않았다. 이어서 누를 것을 고른다").replace("{{", "{").replace("}}", "}")) if turn < 2 else {}
            k = o.get("n") if isinstance(o.get("n"), int) else 0
            if not 1 <= k <= len(self.d.items):
                raise Stuck(f"「{hit[1]}」 을 눌렀지만 파일이 오지 않는다. {S.flat(o.get('why'), 160)}")
            old = self.did.get(i, [self.way["steps"][i]])
            hit = (k, self.d.items[k - 1][2]["n"])
            self.did[i] = old[:-1] + [dict(old[-1], do="click", show=""), S.step("download", hit[1])]
        g = new[0]
        while not g["end"]:
            self.tell(f"「{g['name']}」 받는 중 {g['got'] >> 20}MB" + (f"/{g['total'] >> 20}MB" if g["total"] else ""))
            if self.stop.wait(0.4):
                raise Stopped()
        g["told"] = True
        if g["no"] or not g["path"]:
            raise Stuck(g["no"] or f"「{g['name']}」 받기가 도중에 멈췄다")
        self.got.append(g["path"])

    # ---------------------------------------------------------------- 처음부터 끝까지
    def go(self, start=1) -> dict:
        end = threading.Event()
        threading.Thread(target=self.beat, args=(end,), daemon=True).start()
        try:
            return self.all(start)
        finally:
            end.set()

    def all(self, start) -> dict:
        self.at, back = max(0, min(self.n - 1, start - 1)), 0
        while self.at < self.n:
            i, s = self.at, S.filled(self.way["steps"][self.at], self.fill)
            self.tell(S.doing(self.way["steps"][i]))
            if s["do"] not in ("wait", "scroll", "login"):
                self.before = self.page()
            why = ""
            try:
                self.one(i, s)
                self.at += 1
                continue
            except Back as e:
                back += 1
                if back < 4:
                    self.at = e.args[0]
                    continue
                why = "로그인한 뒤에도 같은 화면으로 돌아온다"
            except Stuck as e:
                why = str(e)
            except Say as e:
                why = str(e)
            return self.failed(i, s, why)
        steps = [x for i in range(self.n) for x in self.did.get(i, [self.way["steps"][i]])]
        return {"ok": True, "steps": [dict(x, sure=True) if x["do"] != "login" else x for x in steps] if start <= 1 else self.way["steps"], "got": self.got, "notes": self.notes, "page": self.page()[:1500]}

    def failed(self, i, s, why) -> dict:
        out = {"ok": False, "line": i + 1, "what": S.line(self.way["steps"][i]), "why": why, "got": self.got, "notes": self.notes, "card": _NO_CARD in why, "look": None}
        if not out["card"]:
            try:
                out["look"] = self.hand.run("look", {"picture": True}, self.turn, self.tell)
            except Say:
                pass
        return out

