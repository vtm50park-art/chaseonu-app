# -*- coding: utf-8 -*-
"""유료 도구 문 — 연결해 두신 도구(클링·탑뷰·ElevenLabs·드롭샷)는 언제나 보이고 보기·견적도 언제나 된다. 크레딧이 드는 만들기만 승인 카드를 누르셔야 시작한다
(확인 카드를 꺼 두셨어도 이 카드는 뜬다 — no_cards.made). 하루 한도로 막지 않고, 견적을 모르면 「모름」 이라고 적는다. 「클링 꺼」·「클링 말고」 하신 말씀에서는 안 보인다.

아래 ①~③ 은 「유료」 로 등록한 추가 서버에만 그대로 쓴다(어느 도구가 돈이 드는지 알 길이 없어서):
  ① 사용자이 직접 치신 이번 말씀이 「이름 + 쓰라는 말」일 때만 모델에게 보이고 부를 수 있다(판정은 paid_words.py — 애매하면 닫힘),
  ② 만들기는 그 말씀 하나에 카드 한 장, ✅ 하신 그 한 건만 켜진다,
  ③ ✅ 부터 결과 조회가 완료·실패로 나올 때까지(늦어도 2시간) 그 대화에서 조회 도구만 더 되고, 끝나면 꺼진다.
     켜져 있는 동안 앱이 1분마다 그 작업 번호만 0크레딧 조회 도구로 물어본다(tick).
막는 자리는 넷: 도구 목록(ToolHub.specs) · 실제 부르는 자리(ToolHub.run · v5_call) · 카드 만들기(App.v5_prepare).
말씀을 듣기 전(begin 이 없는 실)에는 언제나 닫혀 있다. 상시로 여는 설정·환경변수는 없다.
"""
import json
import os
import re
import threading
import time

import paid_words

PAID_LOCK = True          # 코드 상수 하나 — 설정·환경변수로 바꾸지 못한다
MINE_SEC = 86400          # 이미 만든 작업은 ✅ 뒤 하루 동안 그 번호로만 조회할 수 있다(0크레딧 — 켜짐이 아니다)
JOB_LOOK = {"dropshot": {"get_generation", "wait_generations"}, "kling": {"query_tasks"}, "topview": {"topview_query_task", "topview_show_creation"}, "elevenlabs": {"creative_get_flow_run_status"}}
ABOUT = re.compile(r"보여|(?<![가-힣])봐|볼래|보자|받아|다\s?(?:됐|되|나)|됐[어나니]|나왔|열어|틀어|결과|완성|어떻게\s?됐|아직|내려")      # 이미 맡긴 것을 두고 하신 말씀
OPEN_SEC = 7200           # ✅ 뒤 결과를 끝내 못 봐도 이 시간이 지나면 꺼진다
GET_VIDEO = re.compile(r"\s*(?:이\s?PC\s?)?영상\s?(?:만들기\s?)?모델(?:을|도)?\s?(?:좀\s?)?(?:다\s?)?받아\s?(?:줘|줘요|주세요|놔|놔\s?줘|둬|둬\s?줘)?[\s.!~]*", re.I)      # 안내 줄이 알려 드린 말씀 → 받기 카드로 바로
POLL_SEC = 60             # 켜져 있는 작업을 앱이 물어보는 간격(잇달아 못 물으면 두 배씩, 16분까지)
POLL = {"kling": ("query_tasks", lambda t: {"task_ids": [t]}), "topview": ("topview_query_task", lambda t: {"task_id": t})}      # 과금 조회(v5_charge)가 쓰는 그 도구만
CARD_LINE = "유료 도구 예외 — 이번 한 건만 켜집니다"
ONCE_LINE = "유료 도구는 말씀 한 번에 한 건만 켜집니다 — 더 만드시려면 한 번 더 말씀해 주세요."
NOTE = ("[연결된 도구] {} 가 이어져 있다. 목록·작업 상태·잔액·견적 보기는 여쭙지 말고 바로 부른다. "
        "만들기를 부르면 앱이 예상 크레딧이 적힌 승인 카드를 띄우고, 본부장님이 누르셔야 시작한다. 카드가 떴으면 만들었다고 말하지 말고 「카드를 띄웠습니다」 한 줄만 말씀드린다. "
        "어느 도구로 하라는 말씀이 없으면 이 PC 도구로 하고, 이름을 부르시거나 이 PC 로 안 되는 일이면 연결된 도구를 쓴다. "
        "만들기는 이 도구로만 부르고, 크롬이나 명령으로 그 사이트에 들어가 만들지 않는다.")
SAY = {"dropshot": "드롭샷으로", "kling": "클링으로", "topview": "탑뷰로", "elevenlabs": "일레븐랩스로"}
OBJ = {"dropshot": "드롭샷을", "kling": "클링을", "topview": "탑뷰를", "elevenlabs": "일레븐랩스를"}


def _ro(name: str) -> str:
    """이름 + 으로/로."""
    c = name.strip()[-1:] or "가"
    return name.strip() + ("으로" if "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 not in (0, 8) else "로")


SCHEMA = """CREATE TABLE IF NOT EXISTS paid_once (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hand_id INTEGER NOT NULL, conv_id INTEGER NOT NULL, key TEXT NOT NULL, label TEXT NOT NULL,
  refs TEXT NOT NULL DEFAULT '[]', opened_at INTEGER NOT NULL, closed_at INTEGER, why TEXT NOT NULL DEFAULT '')"""

# ---------------------------------------------------------------- 만든 것이 끝났나
_ID_KEY = re.compile(r"(?:task|flow|session|creation|generation|job|run|request)_?ids?$|^ids?$", re.I)
_ST_KEY = re.compile(r"^(?:task|run|job|generation|creation)?_?(?:status|state)$", re.I)
_END = {"succeed", "succeeded", "success", "successful", "complete", "completed", "done", "finished", "ready", "fail", "failed", "failure", "error",
        "errored", "canceled", "cancelled", "rejected", "expired", "timeout", "aborted"}
_ST_TEXT = re.compile(r"\"?\b\w*(?:status|state)\"?\s*[:=]\s*\"?([a-z_]+)", re.I)


def _json(text, sc=None):
    try:
        return json.loads(text or "")
    except (TypeError, ValueError):
        return sc if isinstance(sc, dict) and sc else None


def refs_of(obj) -> list:
    """만들기 결과에서 작업 번호들(뒤의 조회 결과와 맞춰 볼 것)."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if _ID_KEY.search(str(k)):
                    out.extend(str(x) for x in (v if isinstance(v, list) else [v]) if isinstance(x, (str, int)) and not isinstance(x, bool) and len(str(x)) >= 4)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return list(dict.fromkeys(out))[:20]


def states(obj) -> list:
    out = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                k_ = str(k).lower()
                if _ST_KEY.match(k_) and isinstance(v, str):
                    out.append(v.strip().lower() in _END)
                elif k_ in ("all_completed", "has_failures") and isinstance(v, bool):
                    out.append(v) if k_ == "all_completed" else out.extend([True] * v)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return out


def failed(text) -> bool:
    return bool(re.search(r"\"\w*(?:status|state)\"\s*:\s*\"(?:fail|error|cancel|reject|expire|timeout|abort)", str(text or ""), re.I)) or bool(re.search(r"\"has_failures\"\s*:\s*true", str(text or "")))


def finished(refs: list, args, text, sc=None) -> bool:
    """조회 결과가 그 작업의 완료·실패를 말하는가. 모르는 꼴이면 아니라고 본다(2시간이 마지막 줄)."""
    want, obj = set(refs), _json(text, sc)
    if not want:
        return False
    if obj is None:
        raw = str(text or "")
        if any(r in raw for r in want) or want & set(refs_of(args)):
            st = [x.lower() in _END for x in _ST_TEXT.findall(raw)]
            return bool(st) and all(st)
        return False
    got = []

    def walk(o):
        if isinstance(o, dict):
            if any(str(v) in want for k, v in o.items() if not isinstance(v, (dict, list))) or \
                    any(isinstance(v, list) and any(str(x) in want for x in v if not isinstance(x, (dict, list))) for v in o.values()):
                got.extend(states(o))
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    if not got and want & set(refs_of(args)):      # 조회 결과에 번호가 없으면, 그 번호로 물은 조회인지로
        got = states(obj)
    return bool(got) and all(got)


# ---------------------------------------------------------------- 문
class PaidGate:
    def __init__(self, app, groups, labels: dict, fns: dict, generate: dict, own_lines, now):
        self.app, self.groups, self.labels, self.fns, self.generate, self.own_lines, self.now = app, tuple(groups), labels, fns, generate, own_lines, now
        self.t = threading.local()      # 이 실이 지금 답하는 말씀
        self.turns: dict = {}           # (대화, 말씀 번호) → 부르신 이름(yes) · 조회만(look) · 카드를 띄운 이름(used)
        with app.db.lock:
            app.db.conn.execute(SCHEMA)
            app.db.conn.commit()
        # 앱이 꺼질 때 돌던 것은 결과를 모르는 채 닫혔다(server 가 failed 로) → 켜짐도 닫는다
        app.db.x("UPDATE paid_once SET closed_at=?, why='restart' WHERE closed_at IS NULL AND hand_id NOT IN (SELECT id FROM hand_actions WHERE status='done')", (now(),))

    # ---------------- 이름표 ----------------
    def servers(self) -> list:
        return [r for r in self.app.hub.custom_servers() if r["paid"]]

    def names(self) -> dict:
        return {f"srv{r['id']}": paid_words.server_name(r["name"]) for r in self.servers()}

    def key(self, spec) -> str:
        """유료 도구면 그 묶음 이름, 아니면 빈 글."""
        if not PAID_LOCK or spec is None:
            return ""
        if spec["row"] is not None:
            return f"srv{spec['row']['id']}" if spec["row"]["paid"] else ""
        return spec["group"] if spec["group"] in self.groups else ""

    def makes(self, spec) -> bool:
        """만들기(돈이 드는 것)인가. 추가 서버는 어느 도구가 돈이 드는지 알 길이 없어 모두 만들기로 본다."""
        return spec["row"] is not None or spec["fn"] in self.generate.get(spec["group"], ())

    def say(self, key) -> str:
        return SAY.get(key) or next((_ro(str(r["name"])) for r in self.servers() if f"srv{r['id']}" == key), "클링으로")

    def line(self, key="kling", fn="") -> str:
        """막았을 때의 한 줄. 이 PC 에서 정말 할 수 있는 일일 때만 「이 PC 도구로 하겠습니다」 라고 한다."""
        ask = f"「{self.say(key)} 해 줘」"
        now = f"이번만 쓰시려면 {ask}라고 말씀해 주세요."
        if key == "elevenlabs" and fn in self.generate["elevenlabs"]:
            return ("받아쓰기는" if "transcribe" in fn else "소리 만들기는") + " 이 PC 에 아직 없습니다. " + now
        if key in ("kling", "topview") and fn in self.generate[key]:
            video = "image" not in fn.split("_to_")[-1] if "_to_" in fn else "image" not in fn
            why = self.local_video() if video else self.local_image()
            return f"유료 도구는 꺼져 있습니다 — 이 PC 도구로 하겠습니다. 쓰시려면 {ask}처럼 말씀해 주세요." if not why else f"{why} {now}"
        return f"유료 도구는 꺼져 있습니다. 쓰시려면 {ask}처럼 말씀해 주세요."

    def _engine(self) -> bool:
        a = self.app
        return bool(a.engines.outside()) or os.path.isdir(str(a.cfg["tools"].get("comfy_dir") or "")) or a.engines.comfy_up()

    def local_image(self) -> str:
        """이 PC 로 그림을 그릴 수 없으면 까닭 한 줄."""
        return "" if self.app.hub.enabled("comfy_image") and self._engine() else "그림 도구가 이 PC 에 꺼져 있거나 아직 없습니다."

    def local_video(self) -> str:
        """이 PC 로 영상을 만들 수 없으면 까닭 한 줄(모델을 다 받았는지까지)."""
        a = self.app
        if not a.hub.enabled("comfy_video") or not self._engine():
            return "영상 만들기는 이 PC 에 꺼져 있거나 아직 없습니다."
        if a.engines.outside():
            return ""
        try:
            lack = a.video.plan_call({"_plan": True, "_text": "", "_image": True, "_image_wh": [0, 0]}).get("missing") or []
        except Exception as e:  # noqa — 알 수 없으면 할 수 있다고 말하지 않는다
            a.log("paid_local_error", err=type(e).__name__)
            return "영상 만들기가 이 PC 에서 되는지 지금 확인하지 못했습니다."
        if lack or not os.path.isdir(os.path.join(str(a.cfg["tools"].get("comfy_dir") or ""), "models")):      # 모델 폴더를 못 보면 받아 두었다고 말하지 않는다
            return "이 PC 의 영상 모델을 아직 다 받지 않았습니다." + (" 「영상 모델 받아 줘」라고 하시면 받아 두겠습니다." if a.hub.enabled("comfy_hands") and os.path.isdir(str(a.cfg["tools"].get("comfy_dir") or "")) else "")
        return ""

    # ---------------- 이번 말씀 ----------------
    def begin(self, cid, user_id, text, resume=None):
        """답 하나의 시작. text 는 사용자이 보내신 글 그대로. 열림·쓴 것은 말씀 번호(user_id)에 묶여, ✅ 뒤 이어서 하는 답도 같은 셈을 쓴다."""
        cid, who = int(cid), (int(cid), int(user_id))
        s = self.t.s = {"cid": cid, "text": str(text or ""), "run": None, "ok": {}, "turn": {"yes": set(), "look": set(), "used": set(), "reply": ""}}
        if not PAID_LOCK:
            return
        if resume:
            old = self.turns.get(who)
            if old:                                       # 없으면(앱을 다시 켬 등) 아무것도 열지 않는다
                s["turn"] = old
            for m in self.app.db.q("SELECT content FROM messages WHERE conv_id=? AND role='user' AND id>? ORDER BY id", (cid, int(user_id))):      # 그 뒤에 쓰지 말라고 하셨으면
                w = self.read(m["content"])
                for k in ("yes", "look"):
                    s["turn"][k] -= w["no"]
            for x in (resume.get("items") or []) if resume.get("yes") else []:      # ✅ 하신 추가 유료 서버 — 그 한 번만
                if x.get("paid") and x["paid"] in s["turn"]["yes"]:
                    s["ok"][x["paid"]] = self.open(resume["hid"], cid, x["paid"], x.get("paid_label") or "추가 도구")
        else:
            self.turns[who] = s["turn"]
            while len(self.turns) > 200:
                self.turns.pop(next(iter(self.turns)))
            s["turn"]["reply"] = self.hear(text)
            self.answered(cid, int(user_id), text)
            s["turn"]["about"] = bool(self.mine(cid)) and not s["turn"]["yes"] and bool(ABOUT.search(str(text or "")))
        for k, refs in self.mine(cid).items():
            self.app.web.learn_ids(cid, k, "\n".join(f"작업 번호 {x}" for x in refs), "")      # 앱을 다시 켠 뒤에도 그 서비스가 준 번호로 안다

    def answered(self, cid, user_id, text):
        """바로 앞 답이 앱의 물음(「어느 것으로 할까요」 — 앱이 붙인 표시로만 안다)이면 짧은 답 「클링」 을 쓰라는 말로 받고, 그 물음을 부른 부탁을 잇는다."""
        m = self.app.db.one("SELECT role, tools FROM messages WHERE conv_id=? AND id<? ORDER BY id DESC LIMIT 1", (cid, user_id))
        ask = next((c for c in json.loads(m["tools"] or "[]") if isinstance(c, dict) and c.get("type") == "paid_which"), None) if m and m["role"] == "assistant" and "paid_which" in (m["tools"] or "") else None
        k = paid_words.short_answer(text, self.names()) if ask else ""
        if not k:
            return
        t = self.scope()["turn"]
        t["yes"].add(k)
        t["reply"] = ""
        u = self.app.db.one("SELECT content FROM messages WHERE id=? AND conv_id=? AND role='user'", (ask.get("uid"), cid))
        t["carry"] = f"[앱 안내] 본부장님이 앞 말씀 「{str(u['content'] if u else '')[:300]}」 을 {self.say(k)} 하라고 답하셨습니다. 그 일을 그 도구로 이어서 하세요."

    def end(self):
        s, self.t.s = self.scope(), None
        for gid in (s or {}).get("ok", {}).values():      # ✅ 는 받았는데 부르지 못하고 끝남
            self.close(gid, "end")

    def scope(self):
        return getattr(self.t, "s", None)

    def read(self, text) -> dict:
        t = str(text or "")
        lines = self.own_lines(t)
        if self.app.rooms.mixed(t):                       # 붙여 넣은 글이 섞였을 수 있는 여러 줄 말씀 → 첫 줄(부탁)만
            lines = lines[:1]
        return paid_words.hear(lines, t, self.names())

    def hear(self, text) -> str:
        """말씀 하나를 듣고 연다. 돌려줌: 두뇌에게 묻지 않고 앱이 바로 답할 한 줄(「클링 꺼」 · 「유료로 해 줘」), 없으면 빈 글."""
        t, w = self.scope()["turn"], self.read(text)
        t["yes"] = (t["yes"] | w["make"]) - w["no"]
        t["look"] = (t["look"] | w["look"]) - w["no"]
        t["used"] -= w["make"]
        t["no"] = (t.get("no", set()) | w["no"] | w["off"]) - w["make"]
        if w["off"]:
            return " ".join(self.turn_off(k) for k in sorted(w["off"]))
        got = [self.labels[g] for g in self.groups if self.app.hub.enabled(g) and self.app.hub.connected(g)] + [str(r["name"])[:24] for r in self.servers()]
        if not w["any"] or not got:
            return ""
        t["which"] = True
        return f"어느 것으로 할까요 — {' · '.join(got)}"

    def turn_off(self, key) -> str:
        """「클링 꺼」: 켜져 있던 것도, 기다리는 카드도, 도는 카드도 모두(예약도 푼다)."""
        app, sent, n = self.app, False, 0
        for g in self.lit_rows():
            if g["key"] == key:
                sent = sent or key in self.groups
                n += 1
                self.close(g["id"], "said")
        for h in app.db.q("SELECT id, plan, status FROM hand_actions WHERE status IN ('pending','running') AND plan LIKE '%\"paid_key\"%'"):
            plan = json.loads(h["plan"] or "{}")
            if plan.get("paid_key") != key:
                continue
            n += 1
            if h["status"] == "running":
                if h["id"] in app.hands_running:
                    app.hands_running[h["id"]].set()
                continue
            app.db.x("UPDATE hand_actions SET status='canceled', result=?, finished_at=? WHERE id=? AND status='pending'", ("끄라고 하셔서 이 카드도 취소했습니다.", self.now(), h["id"]))
            if app.db.one("SELECT status FROM hand_actions WHERE id=?", (h["id"],))["status"] == "canceled":
                app.v5_release(plan)
                app.web.pend.pop(h["id"], None)
                app.loop.card_canceled(h["id"])
        name = OBJ.get(key) or next((f"{r['name']} 도구를" for r in self.servers() if f"srv{r['id']}" == key), "그 도구를")
        self.app.log("paid_off_said", key=key, n=n)
        if not n:
            return f"{name[:-1]}{'은' if name.endswith('을') else '는'} 이미 꺼져 있습니다."
        return f"{name} 껐습니다." + (" 이미 맡긴 것은 그쪽에서 계속 만들어질 수 있습니다." if sent else "")

    def more(self, specs: dict, text) -> str:
        """도중에 끼워 넣으신 말씀: 부르신 이름의 도구를 이번 답에 더하거나 뺀다."""
        if not PAID_LOCK or not self.scope():
            return ""
        say = self.hear(text)
        for fn in [f for f, sp in specs.items() if self.key(sp) and not self.sees(self.key(sp), sp["fn"])]:
            specs.pop(fn)
        t = self.scope()["turn"]
        if t["yes"] | t["look"]:
            specs.update({f: sp for f, sp in self.app.hub.specs().items() if self.key(sp)})
        return say

    def aside(self, text):
        """끝까지 하기 고리가 도는 동안의 말씀 — 끄라는 말씀만 듣는다."""
        for k in self.read(text)["off"] if PAID_LOCK else ():
            self.turn_off(k)

    def reply(self) -> str:
        return ((self.scope() or {}).get("turn") or {}).get("reply") or ""

    def _turn(self, what) -> set:
        return ((self.scope() or {}).get("turn") or {}).get(what) or set()

    def asked(self, key) -> bool:
        """이번 말씀에 그 도구를 쓰라고 하셨나(잠금을 뺀 판에서는 언제나 아니다)."""
        return PAID_LOCK and key in self._turn("yes")

    def on(self, key) -> bool:
        """이름을 부르셨거나, 연결해 켜 두신 묶음(이번 말씀에 쓰지 말라고 하신 것은 뺌)."""
        return self.asked(key) or PAID_LOCK and key in self.groups and bool(self.scope()) and key not in self._turn("no") and self.app.hub.enabled(key) and self.app.hub.connected(key) is True

    def hidden(self, key) -> bool:
        return PAID_LOCK and not self.asked(key)

    # ---------------- 막는 자리 ----------------
    def sees(self, key, fn=None) -> bool:
        """모델에게 보일까. 부르신 묶음은 전부, 켜져 있는 묶음은 조회 도구만."""
        if not PAID_LOCK or self.on(key):
            return True
        if (key in self._turn("look") and key in self.groups or key in self.lit()) and (fn is None or fn not in self.generate.get(key, ())):
            return True
        return self._only_mine(key) and (fn is None or fn in JOB_LOOK.get(key, ()))

    def _only_mine(self, key) -> bool:
        s = self.scope()
        return bool(s) and key in self.mine(s["cid"])

    def refuse(self, spec, args=None) -> str:
        """도구를 실제로 부르기 바로 앞(ToolHub.run). 막으면 그 한 줄, 되면 빈 글."""
        k = self.key(spec)
        if not k:
            return ""
        if self.makes(spec):                              # 만들기는 ✅ 받은 그 한 번만(클링 등은 v5_run 으로만 간다)
            return "" if spec["row"] is not None and k in (self.scope() or {}).get("ok", {}) else self.line(k, spec["fn"])
        if not self.sees(k, spec["fn"]):
            return self.off(spec["fn"]) or self.line(k, spec["fn"])
        if not self.on(k) and k not in self._turn("look") and k not in self.lit():      # 이미 만든 작업만: 그 번호로만
            mine, ids = self.mine(self.scope()["cid"]).get(k, []), refs_of(args if isinstance(args, dict) else {})
            if not ids or not set(ids) <= set(mine):
                return "이 대화에서 만드신 작업 번호로만 볼 수 있습니다: " + ", ".join(mine[:5])
        return ""

    def shut(self, group, fn) -> bool:
        """ToolHub.v5_call: 견적·목소리 이름은 부르신 말씀 안에서만, 만들기·과금 조회는 ✅ 받은 카드가 도는 동안만."""
        if not PAID_LOCK or group not in self.groups:
            return False
        s = self.scope() or {}
        run = s.get("run")
        return not (run and run[0] == group and (fn == run[1] or fn not in self.generate[group]) or self.on(group) and fn not in self.generate[group])

    def no_card(self, spec) -> str:
        """카드를 띄우기 전: 부르지 않으셨거나 이 말씀으로 이미 한 장 띄웠으면 그 한 줄."""
        k = self.key(spec)
        if not k:
            return ""
        if k in self.groups:
            return "" if self.on(k) else self.line(k, spec["fn"])      # 카드마다 승인하시므로 한 말씀에 몇 장이든
        return self.line(k, spec["fn"]) if not self.asked(k) else ONCE_LINE if k in self._turn("used") else ""

    def made(self, info: dict) -> dict:
        """유료 만들기 카드가 뜬다: 얼굴에 한 줄, 이 말씀의 한 건으로 적는다."""
        v5 = (info.get("plan") or {}).get("v5") or {}
        g = v5.get("group")
        if PAID_LOCK and g in self.groups:
            if self.scope():
                self.scope()["turn"]["used"].add(g)
            est = v5.get("estimate")
            info["plan"] = dict(info["plan"], paid_key=g, offer=1, paid_line="승인하셔야 시작합니다 — 예상 " + (f"{est:,.0f} 크레딧" if isinstance(est, (int, float)) and est > 0 else "크레딧 모름"))      # offer: 확인 카드가 꺼져 있어도 앱이 스스로 누르지 않는다
        return info

    def item(self, cid, spec, args):
        """추가 유료 서버: 부를 때마다 카드 한 장(web_gate 의 카드를 그대로 쓴다)."""
        k = self.key(spec)
        if not k or spec["row"] is None:
            return None
        self.scope()["turn"]["used"].add(k)
        return {"kind": "send", "fn": spec["fn"], "label": f"「{spec['label']}」 도구", "rows": self.app.web.rows(cid, spec, args if isinstance(args, dict) else {}),
                "paid": k, "paid_label": str(spec["label"])[:24]}

    def off(self, fn) -> str:
        """목록에 없는 도구를 모델이 부름: 꺼 둔 유료 도구면 그 한 줄."""
        if not PAID_LOCK:
            return ""
        k = next((g for g in self.groups if fn in self.fns[g]), "") or \
            next((f"srv{r['id']}" for r in self.servers() if any(fn == self.app.hub.custom_fn(r, t["name"]) for t in self.app.hub.custom_tools(r))), "")
        if not k or self.on(k):
            return ""
        if self.about() and self._only_mine(k):           # 이미 만든 것을 보자고 하신 말씀 — 새로 만드시라고 권하지 않는다
            return f"새로 만들지 않습니다. 이미 만든 작업 {', '.join(self.mine(self.scope()['cid'])[k][:5])} 을 {'·'.join(sorted(JOB_LOOK.get(k, ())))} 로 조회하세요."
        return self.line(k, fn)

    def about(self) -> bool:
        return bool(((self.scope() or {}).get("turn") or {}).get("about"))

    def note(self) -> str:
        """유료 도구를 연결해 두신 때만 붙는 안내 한 줄."""
        s = self.scope()
        if not PAID_LOCK or s is None:
            return ""
        if "note" not in s:
            got = [self.labels[g] for g in self.groups if self.app.hub.enabled(g)] + [str(r["name"])[:24] for r in self.servers()]
            s["note"] = NOTE.format("·".join(got)) if got else ""
        return "\n".join(x for x in (s["note"], s["turn"].get("carry"), self._mine_note()) if x)

    # ---------------- 켜짐(✅ 한 건) ----------------
    def open(self, hid, cid, key, label) -> int:
        n = self.app.db.x("INSERT INTO paid_once(hand_id,conv_id,key,label,opened_at) VALUES(?,?,?,?,?)", (int(hid), int(cid), key, label, self.now()))
        self.app.log("paid_open", key=key, hand=hid)
        return n

    def close(self, gid, why):
        self.app.db.x("UPDATE paid_once SET closed_at=?, why=? WHERE id=? AND closed_at IS NULL", (self.now(), why, gid))
        self.app.log("paid_close", why=why)

    def lit_rows(self, cid=None) -> list:
        """지금 켜져 있는 것들. DB 만 보고 셈하므로 앱을 다시 켜도 같다. 새 방으로 옮긴 대화는 새 방에서."""
        if not PAID_LOCK:
            return []
        n = self.now()
        rows = self.app.db.q("SELECT p.* FROM paid_once p JOIN hand_actions h ON h.id=p.hand_id JOIN conversations c ON c.id=p.conv_id "
                             "WHERE p.closed_at IS NULL AND p.opened_at>? AND p.opened_at<=? AND h.status IN ('running','done') ORDER BY p.id", (n - OPEN_SEC, n + 60))
        return [r for r in rows if cid is None or int(cid) in (r["conv_id"], self.app.rooms.target(r["conv_id"]))]

    def lit(self) -> set:
        s = self.scope()
        return {r["key"] for r in self.lit_rows(s["cid"])} if s else set()

    def mine(self, cid) -> dict:
        """이 대화에서 ✅ 로 만든 작업 번호(하루 안): 묶음 → 번호들. 켜짐과 상관없이 그 번호의 조회·받기는 언제나 된다."""
        out = {}
        for r in self.app.db.q("SELECT key, refs, conv_id FROM paid_once WHERE refs<>'[]' AND why<>'deleted' AND opened_at>? ORDER BY id DESC LIMIT 200", (self.now() - MINE_SEC,)) if PAID_LOCK else []:
            if int(cid) in (r["conv_id"], self.app.rooms.target(r["conv_id"])):
                out.setdefault(r["key"], []).extend(json.loads(r["refs"]))
        return out

    def _mine_note(self) -> str:
        got = self.mine(self.scope()["cid"])
        return "" if not got else "[이미 만든 유료 작업] " + " · ".join(f"{self.labels.get(k, k)} {', '.join(v[:3])}({'·'.join(sorted(JOB_LOOK.get(k, ())))})" for k, v in got.items()) + \
            ". 보여 달라·받아 달라고 하시면 새로 만들지 말고 그 번호로 조회하고, 받으실 때는 media_edit op=result_download 에 결과 주소를 넣는다."

    def wants(self) -> set:
        """이번 말씀에 자리를 먼저 줄 묶음(tool_fit)."""
        s = self.scope()
        return self.lit() | (set(self.mine(s["cid"])) | {"media_edit"} if self.about() else set()) if s else set()

    def public(self) -> list:
        """화면 위 표시: 「유료 도구 켜짐 · 클링 · 1건」."""
        out = {}
        for r in self.lit_rows():
            out.setdefault(r["key"], {"key": r["key"], "label": r["label"], "n": 0})["n"] += 1
        return list(out.values())

    def run(self, row, args, v5, stop) -> dict:
        """✅ 받은 카드 하나를 돌린다(App.v5_run 을 감쌈). 유료가 아니면 그대로."""
        g = v5.get("group")
        if not PAID_LOCK or g not in self.groups:
            return self.app.v5_run(row, args, v5, stop)
        was, gid, why = self.scope(), None, "error"
        try:
            gid = self.open(row["id"], row["conv_id"], g, self.labels[g])
            self.t.s = {"cid": int(row["conv_id"]), "run": (g, row["fn"]), "ok": {}, "turn": {}}
            res = self.app.v5_run(row, args, v5, stop)
            sc = res.get("sc") or {}
            refs = list(dict.fromkeys(([str(sc["task_id"])] if sc.get("task_id") else []) + refs_of(_json(res["text"].split("\n크레딧 ")[0], sc))))
            if not res["ok"]:
                why = "stopped" if res["stopped"] else "failed"
            elif sc.get("files") or not refs or finished(refs, {}, res["text"].split("\n크레딧 ")[0], sc):
                why = "done"                              # 그 자리에서 결과까지 온 것(소리 파일·받아쓴 글)
            else:
                why = ""
                self.app.db.x("UPDATE paid_once SET refs=? WHERE id=?", (json.dumps(refs), gid))
            return res
        finally:
            self.t.s = was
            if gid is None:
                self.app.v5_release({"v5": v5})
            elif why:
                self.close(gid, why)

    def looked(self, spec, args, res):
        """도구를 부른 바로 뒤: 추가 유료 서버면 그 한 건이 끝났고, 조회면 그 작업이 완료·실패인지 본다."""
        k, s = self.key(spec), self.scope()
        if not k or not s:
            return
        if spec["row"] is not None:
            gid = s["ok"].pop(k, None)
            return self.close(gid, "done" if res["ok"] else "failed") if gid else None
        for r in self.lit_rows(s["cid"]) if res["ok"] else []:
            if r["key"] == k and finished(json.loads(r["refs"] or "[]"), args, res.get("full_text"), res.get("sc")):
                self.close(r["id"], "failed_job" if failed(res.get("full_text")) else "done")

    # ---------------- 앱이 스스로 물어보기 ----------------
    def start(self):
        if PAID_LOCK:
            threading.Thread(target=self._loop, name="paid-tick", daemon=True).start()

    def _loop(self):
        at = {}                                           # 켜진 것 → [다음에 물을 때, 잇달아 못 물은 수]
        while True:
            time.sleep(min(POLL_SEC / 4, 5))
            try:
                self.tick(at)
            except Exception as e:  # noqa — 물어보기가 앱을 멈추지 않게
                self.app.log("paid_tick_error", err=type(e).__name__)

    def tick(self, at: dict):
        rows = [r for r in self.lit_rows() if r["key"] in POLL and json.loads(r["refs"] or "[]")]
        for gone in set(at) - {r["id"] for r in rows}:
            at.pop(gone)
        for r in rows:
            w = at.setdefault(r["id"], [time.monotonic() + POLL_SEC, 0])
            if time.monotonic() < w[0]:
                continue
            refs, (fn, args) = json.loads(r["refs"]), POLL[r["key"]]
            self.t.s = {"cid": r["conv_id"], "run": (r["key"], ""), "ok": {}, "turn": {}}
            try:
                got = self.app.hub.v5_call(r["key"], fn, args(refs[0]), plan=True)      # 사용자 일을 기다리게 하지 않으려고 따로 띄운 프로세스로
            finally:
                self.t.s = None
            if got["ok"] and finished(refs, args(refs[0]), got["text"], got["sc"]):
                self.close(r["id"], "failed_job" if failed(got["text"]) else "done")
            w[1] = 0 if got["ok"] else w[1] + 1
            w[0] = time.monotonic() + POLL_SEC * 2 ** min(w[1], 4)

    def state(self, row) -> str:
        """유료 만들기 카드의 상태 글: 맡기기만 한 것을 「끝남」 이라고 하지 않는다. 다른 카드면 빈 글."""
        if row["status"] != "done" or '"paid_key"' not in (row["plan"] or "") or row["kind"] == "web":
            return ""
        g = self.app.db.one("SELECT refs, opened_at, closed_at, why FROM paid_once WHERE hand_id=? ORDER BY id DESC LIMIT 1", (row["id"],))
        if not g or g["refs"] == "[]" or g["why"] == "done":
            return ""
        if g["why"] == "failed_job":
            return "만들기 실패"
        return "맡김 · 만드는 중" if g["closed_at"] is None and g["opened_at"] > self.now() - OPEN_SEC else "맡김 · 결과 모름"

    def result_say(self, row) -> str:
        """끝난 카드 본문의 첫 줄. 맡긴 일이 아니거나 아직 만드는 중이면 빈 글."""
        if row["status"] != "done" or '"paid_key"' not in (row["plan"] or "") or row["kind"] == "web":
            return ""
        g = self.app.db.one("SELECT key, label, refs, opened_at, why FROM paid_once WHERE hand_id=? ORDER BY id DESC LIMIT 1", (row["id"],))
        if not g or g["refs"] == "[]" or g["why"] not in ("done", "failed_job"):
            return ""
        if g["why"] == "failed_job":
            return f"만들지 못했습니다 · {g['label']} 쪽에서 실패로 끝났습니다"
        if g["key"] in POLL and g["opened_at"] > self.now() - MINE_SEC and self.app.hub.enabled("media_edit"):
            return "다 됐습니다 · 「받아 줘」라고 하시면 메인 PC 에 받아 두겠습니다"
        return f"다 됐습니다 · 작업 번호 {json.loads(g['refs'])[0]}"

    def forget(self, cid):
        """대화를 지우심: 기다리던 카드의 예약을 풀고 켜져 있던 것을 닫는다."""
        for h in self.app.db.q("SELECT plan FROM hand_actions WHERE conv_id=? AND status='pending'", (int(cid),)):
            self.app.v5_release(json.loads(h["plan"] or "{}"))
        self.app.db.x("UPDATE paid_once SET closed_at=?, why='deleted' WHERE conv_id=? AND closed_at IS NULL", (self.now(), int(cid)))
