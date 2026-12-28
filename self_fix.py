# -*- coding: utf-8 -*-
"""스스로 고치기 — 사용자 「이거 이렇게 바꿔」 한마디로 차선우가 자기 앱을 고친다(self_fix) · 새 도구를 만들어 붙인다(self_tool).

✅ 카드 한 장 뒤 순서(run_fix):
  백업(지금 판 통째 + 설정) → 사본에 고침 적용 → 자기 시험(백업 속 self_test.py) → 진짜 앱에 바꿔 끼움(중간에 막히면 전부 되돌림)
  → 화면 글·모양만 바뀌었으면 끝, 파이썬·설정이 바뀌었으면 하던 일이 끝나기를 기다려 다시 켬(백업 속 self_restart.py 가 지켜보다 안 켜지면 되돌림).
살펴보기(self_look)는 mcp/self_hands.py, 만든 도구를 돌리는 것은 mcp/my_tools.py.
로그에는 일 이름·번호·성공 여부·초만(고친 글·파일 이름·설정 값 없음).
"""
from __future__ import annotations

import bisect
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_HERE, os.path.join(_HERE, "mcp")]
import key_scan  # noqa: E402
import my_tools as mt  # noqa: E402
import self_hands as sh  # noqa: E402
import self_restart as sr  # noqa: E402
import self_say as say  # noqa: E402
import self_update as up  # noqa: E402
from self_say import diff_lines, show  # noqa: E402
del sys.path[:2]

FNS = {"self_fix", "self_tool", "my_tool"}
LABEL = {"self_fix": "앱 고치기", "self_tool": "도구 만들기", "my_tool": "직접 만든 도구"}
GROUP = {"self_fix": "self_hands", "self_tool": "self_hands", "my_tool": "my_tools"}
ARG_KEYS = {"self_fix": ("action", "title", "changes", "settings", "number", "how"),
            "self_tool": ("action", "name", "description", "params", "code", "try_args", "needs_card"), "my_tool": ("name", "args")}
BUILTIN = {"self_hands": {"label": "스스로 고치기", "busy": "앱 살펴보는 중", "script": "self_hands.py", "fns": ("self_look", "self_fix", "self_tool"), "hand": True},
           "my_tools": {"label": "직접 만든 도구", "busy": "만든 도구 쓰는 중", "script": "my_tools.py", "fns": (), "hand": True}}
NOTE = ("[스스로 고치기] 이 앱의 글·단추·색·설정·동작을 바꿔 달라고 하시면 못 한다고 하지 말고 self_look guide(설명서) · find → read 로 본 뒤 self_fix 를 부른다. "
        "없는 기능은 self_tool 로 만든다. 새 판(최신 판)을 깔아 달라고 하시면 self_fix action=update(깃허브에서 받아 깐다, 대화·설정·고치신 코드는 그대로). 화면·동작·도구 연결·앱 구조(server.py 포함)까지 모두 스스로 고칠 수 있다. "
        "「구조는 못 바꾼다」·「누가 짜 놓은 틀이라 안 된다」 고 말하지 않는다. 해 보지 않고 못 한다고 하지 않는다. 막히면 다른 길로 한 번 더 해 보고, 무엇을 해 봤고 어디서 막혔는지 사실대로 말한다.")
FACE_LINES, MAX_TEXT = 20, 400_000
TEST_MAX = 900      # 미리 시험의 시간 상한(초). 큰 모델이 올라가 있는 PC 에서 145초까지 걸린 적이 있다
# 「누르셔야만 돈다·들어오신 분만 본다」 를 맡은 함수와 낱말. 넓게 잡는다(걸려도 빨간 줄 한 줄일 뿐)
GATE_FNS = {"can_approve", "get_hand", "api_hand_approve", "hand_start", "_hand_run", "hand_create", "hand_prepare", "hand_reds", "read_only", "v5_needs_card", "auth", "check_csrf", "dispatch", "route",
            "is_local", "current_session", "current_device", "new_device", "new_session", "api_login", "api_setup", "api_device_approve", "api_password", "verify_password", "hash_password",
            "lock_bucket", "lock_until", "count_failure", "require_admin", "make_cards", "make_batch", "create_card", "card_public", "redact_text", "approve"}
GATE_RX = re.compile(r"can_approve|HAND_FNS|read_only|needs_card|hand_start|hand_create|_hand_run|check_csrf|is_local|PROXY_HEADERS|LOCAL_HOSTNAMES|ROUTES|pw_hash|verify_password|self\.auth|"
                     r"REMOTE_GENERATE|REMOTE_GROUPS|PAID_LOCK|approved|unauthorized|/approve|handApprove|cs_sess|cs_dev|device_status|\"pending\"|'pending'|trust_local|setup_local|lock_after")
GATE_FILES = {"web_gate.py", "no_cards.py", "paid_gate.py", "cuts_job.py", "paid_words.py", "browser_site.py", "mcp/browser_rules.py", "mcp/browser_requests.py", "mcp/_guard.py", "mcp/model_find.py", "mcp/comfy_hands.py"}
SELF_FILES = {"self_fix.py", "self_test.py", "self_restart.py", "self_say.py", "mcp/self_hands.py", "mcp/my_tools.py", "되돌리기.ps1", "start.ps1"}
GATE_SET = {"trust_local_approval", "confirm_cards", "setup_local_only", "lock_after_failures", "lock_minutes", "session_days", "cookie_secure", "protected_paths", "tools.browser_act", "google.allow_send", "google.allow_delete"}
NET_SET = {"port", "admin_port", "ollama_url", "tools.comfy_url"}
WATCHING = "다시 켰습니다. 30초쯤 잘 도는지 보고 있습니다. 그동안 말씀하셔도 됩니다. 문제가 있으면 저절로 전으로 돌아갑니다."
MASK_RX = re.compile(r"[•●]{4}[A-Za-z0-9_\-]{0,4}")
RESERVED = {"con", "prn", "aux", "nul"} | {x + str(i) for x in ("com", "lpt") for i in range(10)}


class Bad(Exception):
    """카드를 띄우지 않고 두뇌에게 돌려줄 한 마디. boss = 화면에 보일 사용자께 하는 말(없으면 BOSS_TOLD)."""

    def __init__(self, msg, boss=None):
        super().__init__(msg)
        self.boss = boss


class Refused(str):
    """hand_prepare 가 돌려주는 거절 글(두뇌용). boss 는 화면용."""
    boss = ""


BOSS_TOLD = {"self_fix": "고칠 내용을 정확히 정하지 못해 카드를 만들지 않았습니다. 앱은 그대로입니다.", "self_tool": "도구를 아직 만들지 못했습니다. 앱은 그대로입니다.", "my_tool": "만든 도구를 쓰지 못했습니다. 아무것도 돌지 않았습니다."}
NO_SPOT = "고칠 자리를 정확히 찾지 못해 카드를 만들지 않았습니다. 앱은 그대로입니다."
NO_KEY = "열쇠·비밀번호가 든 글이라 카드를 만들지 않았습니다. 열쇠는 설정 화면에서 넣어 주세요."


# ================================================================ 글 바꾸기
class Doc:
    """파일 하나. 줄바꿈(CRLF·LF 섞인 것도)과 BOM 은 손대지 않은 자리에서 글자 하나까지 그대로."""

    def __init__(self, raw: bytes):
        self.bom = raw[:3] == b"\xef\xbb\xbf"
        self.set(raw[3 if self.bom else 0:].decode("utf-8"))

    def set(self, raw: str):
        self.raw = raw
        self.crs, n = [], 0
        for m in re.finditer("\r\n", raw):
            self.crs.append(m.start() - n)       # 고른 글(\n 만)에서 이 줄바꿈의 자리
            n += 1
        self.text = raw.replace("\r\n", "\n")

    def at(self, i: int) -> int:
        return i + bisect.bisect_left(self.crs, i)

    def replace(self, spots: list, old_len: int, new: str):
        nl = "\r\n" if len(self.crs) * 2 > self.text.count("\n") else "\n"
        raw = self.raw
        for i in reversed(spots):
            raw = raw[:self.at(i)] + new.replace("\n", nl) + raw[self.at(i + old_len):]
        self.set(raw)

    def bytes(self) -> bytes:
        return (b"\xef\xbb\xbf" if self.bom else b"") + self.raw.encode("utf-8")


def spots(text: str, old: str) -> list:
    out, i = [], text.find(old)
    while i >= 0 and len(out) < 2000:
        out.append(i)
        i = text.find(old, i + len(old))
    return out


def line_of(text: str, i: int) -> int:
    return text.count("\n", 0, i) + 1


def similar(text: str, old: str) -> str:
    """가장 비슷한 줄 몇 개(모델이 글자를 맞춰 다시 부르게)."""
    want = max((x.strip() for x in old.split("\n")), key=len)
    lines, best, letters = text.split("\n"), [], Counter(want[:300])
    if not want:
        return ""
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(want[:300])
    n = len(want[:300])
    for i, ln in enumerate(lines):
        t = ln.strip()[:600]
        floor = best[-1][0] if len(best) == 3 else 0.5
        if sum((letters & Counter(t)).values()) <= floor * n:      # 글자 수만으로 안 되는 줄은 건너뛴다
            continue
        sm.set_seq1(t)
        r = sum(b.size for b in sm.get_matching_blocks() if b.size > 1) / n - min(0.1, max(0, len(t) - n) / 6000)
        if r > floor:
            best = sorted(best + [(r, i)], reverse=True)[:3]
    if not best:
        return ""
    return " 비슷한 줄: " + " / ".join(f"{i + 1}줄 「{lines[i].strip()[:260]}」" for _r, i in best)


def as_obj(v, kind):
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None
    return v if isinstance(v, kind) else None


# ================================================================ 앱 쪽
class SelfFix:
    def __init__(self, app, ops, now, app_dir, reserved=()):
        """ops: model_ops(단계 기록·중단 꼴·설정 잠금) · reserved: 이미 있는 도구 이름을 주는 함수."""
        self.app, self.ops, self.now, self.app_dir, self.reserved = app, ops, now, str(app_dir), reserved
        self.data = os.path.abspath(str(app.cfg["data_dir"]))
        self.dir, self.tools_dir = sr.self_dir(self.data), os.path.join(self.data, "my_tools")
        self.sp = os.path.join(self.dir, "restart.json")
        self.lock = threading.Lock()
        self._cache: dict = {}
        self.stop_server = None                  # main() 이 넣는다: 서버를 멈추는 함수들
        self.wait_say, self.wait_max, self.wait_hands = 8.0, 120.0, 600.0      # 다시 켜기: 이만큼 지나면 한마디 · 쓰던 답을 기다리는 끝 · 돌던 PC 일을 기다리는 끝

    # ---------------- 앱이 켜질 때 ----------------
    def config(self) -> str:
        return os.path.abspath(str(self.app.cfg.get("_config_path") or os.path.join(self.app_dir, "config.json")))

    def skip(self) -> list:
        """앱 폴더 안에 있어도 앱이 아닌 것(자료·그림·대화 …) — 백업하지 않는다."""
        c, t = self.app.cfg, self.app.cfg["tools"]
        ds = [c["data_dir"], c.get("in_use_flag"), c["media_edit"].get("out_dir"), c["connectors"]["elevenlabs"].get("audio_dir")] + list(c.get("protected_paths") or []) + \
             [t.get(k) for k in ("files_dir", "images_dir", "videos_dir", "pc_work_dir", "comfy_dir", "comfy_workflows_dir", "browser_profile_dir", "browser_shots_dir", "browser_download_dir", "ocr_site",
                                 "ocr_models", "comfy_install_root")]
        return [os.path.abspath(str(d)) for d in ds if d and str(d).strip()]

    def started(self, servers):
        """main() 이 포트를 연 뒤 한 번: 되돌리기.ps1 이 볼 자리를 적어 두고, 다시 켠 까닭이 있으면 그 대화에 한 마디."""
        self.stop_server = lambda: [s.shutdown() for s in servers]
        try:
            sr.write_json(os.path.join(self.dir, "app.json"), {
                "pid": os.getpid(), "port": servers[0].server_address[1], "app_dir": self.app_dir, "config": self.config(), "python": sys.executable,
                "argv": [sys.executable] + list(sys.orig_argv[1:]), "cwd": os.getcwd(), "skip": self.skip()})
        except OSError as e:
            self.app.log("self_state_error", err=type(e).__name__)
        try:
            self.scrub()
        except Exception as e:  # noqa — 못 가려도 앱은 켜진다(다음에 켤 때 다시)
            self.app.log("self_scrub_error", err=type(e).__name__)
        st = self.state()
        if st.get("phase") == "swapping":        # 바꿔 끼우다 꺼졌는데 start.ps1 을 거치지 않고 켜졌다 → 전으로 되돌리고 한 번 더 켠다
            try:
                sr.rollback(self.data, st)
                self.schedule(dict(st, op="undo"))
            except OSError as e:
                self.app.log("self_state_error", err=type(e).__name__)
        threading.Thread(target=self._base_first, name="self-base", daemon=True).start()
        if st.get("phase") != "swapping" and st and not st.get("told") and st.get("phase") not in (None, "done"):
            threading.Thread(target=self._tell, name="self-tell", daemon=True).start()

    def scrub(self):
        """앞 판이 적어 둔 기록에 열쇠 꼴이 원문으로 남아 있으면 가린다(한 번만)."""
        if self.app.db.get("self_scrubbed") == "1":
            return
        h = sr.history(self.data)
        for e in h:
            for c in e.get("changes") or []:
                if self.hide_any(c) != c:
                    c.update(self.hide_any(c), masked=True)
            for v in (e.get("settings") or {}).values():
                if "old" in v and "old_fp" not in v:
                    v.update(old=self.hide(json.dumps(v["old"], ensure_ascii=False)), old_fp=sr.fp(v["old"]))
                    v.pop("new", None)
            e["title"] = self.hide(e.get("title") or "")
        if h:
            sr.save_history(self.data, h)
        n = 0
        for r in self.app.db.q("SELECT id, args, plan, summary, result, result_json FROM hand_actions WHERE fn IN ('self_fix','self_tool','my_tool')"):
            new = [self.hide(r[k]) for k in ("args", "plan", "summary", "result", "result_json")]
            if new != [r[k] for k in ("args", "plan", "summary", "result", "result_json")]:
                n += 1
                self.app.db.x("UPDATE hand_actions SET args=?, plan=?, summary=?, result=?, result_json=? WHERE id=?", (*new, r["id"]))
        for x in mt.names(self.tools_dir):
            p = os.path.join(self.tools_dir, x + ".json")
            m = sr.read_json(p, {})
            if self.hide_any(m) != m:
                sr.write_json(p, self.hide_any(m))
        self.app.db.set("self_scrubbed", "1")
        self.app.log("self_scrub", n=n)

    def state(self) -> dict:
        return sr.read_json(self.sp, {}) or {}

    def waiting(self) -> bool:
        return self.state().get("phase") in ("waiting", "swapping", "switching", "watching")

    def closing(self):
        """앱을 정상으로 닫는 중 — 지켜보던 도우미가 고장으로 보고 되돌리지 않게."""
        st = self.state()
        if st.get("phase") == "watching":
            try:
                sr.write_json(self.sp, dict(st, phase="closed", told=False))
            except OSError:
                pass

    def _tell(self):
        """도우미가 결말을 적으면 대화와 카드에 옮긴다. 도우미가 죽었으면 켜져 있는 것 자체가 결말이다."""
        t0 = time.time()
        while True:
            st = self.state()
            ph = st.get("phase")
            if ph in ("ok", "closed", "rolled_back", "failed"):
                break
            try:
                quiet = time.time() - max(t0, os.path.getmtime(os.path.join(self.dir, "restart.hb")))
            except OSError:
                quiet = time.time() - t0
            if quiet > 25 and not sr.alive(st.get("helper_pid")) or time.time() - t0 > 300:
                ph = "ok"
                sr.write_json(self.sp, dict(st, phase="ok"))
                break
            time.sleep(0.5)
        st = self.state()
        good, undo, fresh = ph in ("ok", "closed"), st.get("op") == "undo", st.get("op") == "update"
        title = f"「{st.get('title')}」 " if st.get("title") else ""
        why = re.sub(r"\s+", " ", self.hide(st.get("reason") or "")).strip()
        if good:
            text = "새 판을 깔았습니다. 앱을 다시 켰고 잘 돌고 있습니다. 대화와 설정은 그대로입니다." if fresh else title + ("전으로 되돌렸습니다. 앱을 다시 켰고 잘 돌고 있습니다." if undo else "바꿨습니다. 앱을 다시 켰고 잘 돌고 있습니다.")
        else:
            who = "되돌린 앱이" if undo else "고친 앱이"
            ko = who + " 켜진 뒤 곧 멈췄습니다" if why.startswith("켜진 뒤") else who + " 켜지지 않았습니다" if not why or re.match(r"켜지다|\d+초", why) else why.split(" — ")[0]
            text = title + ("되돌리지 않았습니다. 앱은 되돌리기 전 그대로 잘 돌고 있습니다" if undo else "고치기 전으로 되돌렸습니다. 앱은 지금 전처럼 잘 돌고 있습니다") + f". 까닭: {ko}. {say.AGAIN_UNDO if undo else say.AGAIN}."
            if fresh:
                text = f"새 판이 제대로 켜지지 않아 전 판으로 되돌렸습니다. 앱은 지금 전처럼 잘 돌고 있고 대화도 그대로입니다. 까닭: {ko}. 저장소의 새 판을 고친 뒤 「새 판 깔아」 라고 다시 말씀해 주세요."
        if good and fresh and st.get("talk") and any(x < y for x, y in zip(self.talk_count(), st["talk"])):
            text = "새 판을 깔았는데 대화 수가 전보다 줄었습니다. 깔기 전 대화는 이 PC 에 따로 남겨 두었습니다. 끝난 카드의 「되돌리기」 를 눌러 전 판으로 돌아가 주세요."
        self._card(st.get("hid"), good, "다시 켜서 잘 도는 것을 확인함" if good else ko, undo, {} if good else {"ko": ko, "raw": why, "say": say.AGAIN_UNDO if undo else "저장소의 새 판을 고친 뒤 「새 판 깔아」 라고 다시 말씀해 주세요" if fresh else say.AGAIN})
        if st.get("cid") and self.app.db.one("SELECT 1 FROM conversations WHERE id=?", (st["cid"],)):
            self.app.loop.post(self.app.rooms.target(st["cid"]) or st["cid"], text, [])
        cur = self.state()
        if cur.get("phase") == st.get("phase"):
            sr.write_json(self.sp, dict(cur, told=True))
        self.app.log("self_restart", ok=int(good), n=st.get("n"))

    def _card(self, hid, good, note, undo=False, why=None):
        """「다시 켜는 중」 이던 카드에 결말을 적는다. 두뇌가 읽는 결과 글에는 원문 까닭도."""
        r = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,)) if hid else None
        if not r:
            return
        rj = json.loads(r["result_json"] or "{}")
        steps = [s for s in (rj.get("dl") or {}).get("steps") or [] if s.get("name") != "다시 켜기"] + [{"name": "다시 켜기", "note": note}]
        rj["dl"], rj["self"] = {"steps": steps}, dict(rj.get("self") or {}, settled=True)
        if good:
            head = ("전으로 되돌렸습니다." if undo else "바꿨습니다.") + " 앱을 다시 켰고 잘 돌고 있습니다."
        else:
            head = "되돌리지 않았습니다. 앱은 되돌리기 전 그대로 잘 돌고 있습니다." if undo else "고치기 전으로 되돌렸습니다. 앱은 지금 전처럼 잘 돌고 있습니다."
            rj["summary"], rj["why"] = head, why or {"ko": note, "raw": "", "say": say.AGAIN}
        res = head + "\n" + "\n".join(f"· {s['name']} — {s['note']}" for s in steps) + (f"\n자세히: {why['raw']}" if why and why.get("raw") else "")
        self.app.db.x("UPDATE hand_actions SET status=?, ok=?, result=?, result_json=?, seconds=?, finished_at=? WHERE id=?",
                      ("done" if good else "failed", int(good), res, json.dumps(rj, ensure_ascii=False), max(0, self.now() - int(r["decided_at"] or self.now())), self.now(), hid))
        if r["result_msg_id"]:
            m = self.app.db.one("SELECT content FROM messages WHERE id=?", (r["result_msg_id"],))
            if m:
                self.app.db.x("UPDATE messages SET content=? WHERE id=?", (m["content"].replace("[손 작업 결과 끝]", f"뒤이어 확인한 결말: {res}\n[손 작업 결과 끝]"), r["result_msg_id"]))

    # ---------------- 도구 목록 ----------------
    def command(self, group) -> list:
        if group == "my_tools":
            return ["--dir", self.tools_dir, "--work-dir", str(self.app.cfg["tools"].get("pc_work_dir") or self.tools_dir)]
        return ["--app-dir", self.app_dir, "--config", self.config(), "--data-dir", self.data] + [x for d in self.skip() for x in ("--skip", d)]

    def _code(self, name) -> tuple:
        """(코드, ✅ 가 필요한가) — 디스크의 코드가 ✅ 받은 것과 다르거나 계산이 아니면 언제나 ✅."""
        p = os.path.join(self.tools_dir, name + ".py")
        try:
            mark = (os.stat(p).st_mtime_ns, os.stat(os.path.join(self.tools_dir, name + ".json")).st_mtime_ns)
            if self._cache.get(name, (None,))[0] != mark:
                with open(p, "rb") as f:
                    b = f.read()
                m = mt.meta(self.tools_dir, name) or {}
                self._cache[name] = (mark, b.decode("utf-8", "replace"), m.get("needs_card") is not False or bool(mt.risky(b.decode("utf-8", "replace"))) or m.get("sha") != hashlib.sha256(b).hexdigest())
            return self._cache[name][1:]
        except OSError:
            return "", True

    def specs(self) -> dict:
        """만든 도구들 — 파일을 바로 읽으므로 앱을 다시 켜지 않아도 붙고 떨어진다."""
        out = {}
        for n in mt.names(self.tools_dir):
            m, ask = mt.meta(self.tools_dir, n) or {}, self._code(n)[1]
            d = str(m.get("description") or n)
            out[n] = {"fn": n, "mcp_name": n if ask else mt.CALC + n, "group": "my_tools", "label": m.get("title") or n, "busy": BUILTIN["my_tools"]["busy"], "server": "builtin:my_tools", "row": None,
                      "description": d[:300], "schema": m.get("params") or {"type": "object", "properties": {}}, "needs_card": ask,
                      "words": [w.lower() for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", d)[:20]]}
        return out

    @staticmethod
    def as_hand(spec, args):
        """✅ 가 필요한 만든 도구는 손 카드(my_tool) 한 장으로 바꿔 부른다."""
        if spec is not None and spec["group"] == "my_tools" and spec.get("needs_card"):
            return dict(spec, fn="my_tool"), {"name": spec["fn"], "args": args if isinstance(args, dict) else {}}
        return spec, args

    @staticmethod
    def overhead(est, tools_payload, note: str) -> int:
        """늘 실리는 이 설명의 몫만큼 자리를 더 준다 — 앞 대화가 덜 들어가지 않게. 만든 도구는 합쳐서 600 까지만."""
        fn = lambda t: (t.get("function") or {}).get("name")  # noqa: E731
        size = lambda t: est(json.dumps(t, ensure_ascii=False)) + 2  # noqa: E731
        return (est(NOTE) + 1 if NOTE in (note or "") else 0) + sum(size(t) for t in tools_payload or [] if fn(t) in BUILTIN["self_hands"]["fns"])

    # ---------------- 비밀 가리기 ----------------
    def hide(self, t: str) -> str:
        t = self.app.redact_text(str(t or ""))
        return key_scan.KEY_RX.sub(lambda m: "••••" + m.group(0)[-4:], t)

    def hide_any(self, o):
        """적어 두는 것(카드·기록·DB) 안의 글 모두."""
        if isinstance(o, str):
            return self.hide(o)
        if isinstance(o, dict):
            return {self.hide(k) if isinstance(k, str) else k: self.hide_any(v) for k, v in o.items()}
        return [self.hide_any(x) for x in o] if isinstance(o, list) else o

    def no_secret(self, *texts, old=""):
        """새로 써 넣을 글: 열쇠 원문도, 두뇌가 가려진 채로 본 글(••••abcd)도 앱에 들어가면 안 된다. old 에 이미 있던 가림 표시는 앱의 글이다."""
        for t in texts:
            if t and Counter(MASK_RX.findall(t)) - Counter(MASK_RX.findall(old)):
                raise Bad("가려진 글(••••)이 들어 있습니다. 가려진 것은 열쇠라 원문을 알 수 없으니 그대로 써 넣으면 안 됩니다. 그 줄은 빼고 고치거나, 열쇠는 본부장님이 설정 화면에서 넣으시게 안내하세요.", NO_KEY)
            if t and self.hide(t) != t:
                raise Bad("열쇠·비밀번호 원문이 들어 있습니다. 열쇠는 코드에 적지 말고 본부장님이 설정 화면에서 넣으시게 안내하세요.", NO_KEY)

    # ---------------- 고침 읽기 ----------------
    def rel(self, name) -> str:
        """앱 안의 파일 → 상대 경로. 밖이면 다른 도구로 안내."""
        n = str(name or "").strip().strip("\"'").replace("\\", "/")
        if not n:
            raise Bad("changes 의 file 이 비었습니다.")
        full = os.path.normpath(os.path.join(self.app_dir, n))
        if not sr._under(full, self.app_dir) or re.match(r"^[A-Za-z]:/", n) and os.name != "nt":
            raise Bad("이 앱 폴더 밖의 파일입니다. 그 파일은 pc_write_file 로 쓰세요.", "앱 밖의 파일이라 앱 고치기로는 바꾸지 않습니다. 앱은 그대로입니다.")
        if os.path.normcase(full) == os.path.normcase(self.config()):
            raise Bad("설정 파일은 changes 가 아니라 settings={칸: 값} 으로 바꾸세요. 칸 이름은 self_look settings 로 봅니다.")
        r = os.path.relpath(full, self.app_dir).replace(os.sep, "/")
        if not os.path.isfile(full):
            have = sr.app_files(self.app_dir, self.config(), self.skip())
            low = [f for f in have if f.lower() == r.lower()] or ([f for f in have if f.rsplit("/", 1)[-1].lower() == r.lower()] if "/" not in r else [])
            if len(low) == 1:
                r = low[0]
        top = r.split("/")[0].lower()
        if top in sr.SKIP_TOP or sr.SKIP_RX.search(r) or "__pycache__" in r or any(sr._under(os.path.join(self.app_dir, r), s) for s in self.skip() if not sr._under(self.app_dir, s)):
            raise Bad(f"{r} 는 앱이 도는 데 쓰는 파일이 아니라 이 도구로 고치지 않습니다.")
        if re.search(r'[<>:"|?*\x00-\x1f]', r) or any(p.split(".")[0].lower() in RESERVED or p != p.rstrip(" .") for p in r.split("/")):
            raise Bad("파일 이름에 쓸 수 없는 글자가 있습니다.")
        return r

    def work_out(self, args: dict) -> tuple:
        """고침 목록 → ({파일: (전 bytes|None, 후 bytes)}, 정리한 changes). 디스크는 건드리지 않는다."""
        ch = as_obj(args.get("changes"), (list, dict))
        ch = [ch] if isinstance(ch, dict) else ch or []
        if len(ch) > 40:
            raise Bad("한 번에 40곳까지입니다. 나눠서 부르세요.")
        out, clean = {}, []
        for i, c in enumerate(ch, 1):
            if not isinstance(c, dict):
                raise Bad("changes 는 [{file, old, new}] 꼴입니다.")
            r = self.rel(c.get("file"))
            full = os.path.join(self.app_dir, *r.split("/"))
            if r not in out:
                cur = None
                if os.path.exists(full):
                    with open(full, "rb") as f:
                        cur = f.read()
                out[r] = [cur, cur]
            before, now_ = out[r]
            if isinstance(c.get("content"), str) and not c.get("old"):
                if now_ is not None:
                    raise Bad(f"{r} 는 이미 있는 파일입니다. old·new 로 바뀌는 데만 적으세요.")
                body = c["content"].replace("\r\n", "\n")
                if r.lower().endswith(".ps1"):
                    body = "\ufeff" + body.lstrip("\ufeff")          # 파워셸 5.1 은 표시가 없으면 한글이 깨진다
                self.no_secret(body)
                out[r] = [before, body.encode("utf-8")]
                clean.append({"file": r, "content": body})
                continue
            old, new, was = c.get("old"), c.get("new"), c.get("at") if isinstance(c.get("at"), dict) else None
            if not isinstance(old, str) or not isinstance(new, str) or not old.strip():
                raise Bad(f"{i}번째 고침에 old(지금 글)와 new(바꿀 글)가 있어야 합니다.")
            if now_ is None:
                raise Bad(f"{r} 파일이 없습니다. self_look find 로 자리를 찾으세요. 새로 만들려면 content 로 적으세요.", NO_SPOT)
            try:
                d = Doc(now_)
            except UnicodeDecodeError:
                raise Bad(f"{r} 는 글로 된 파일이 아니라 고칠 수 없습니다.")
            old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
            if was:                              # 카드에 적힌 old 는 가린 글이다 → 그때의 자리에서 지금 글을 꺼내고, 지문이 같을 때만 쓴다
                at = [int(x) for x in was.get("spots") or []]
                got = {d.text[x:x + int(was.get("len") or 0)] for x in at}
                if len(got) != 1 or sr.fp(next(iter(got))) != was.get("fp"):
                    raise Bad(f"{r} 의 가려진 글이 있던 자리가 바뀌었습니다. 다시 살펴보고 부르세요.", NO_SPOT)
                old = got.pop()
            else:
                at = spots(d.text, old)
            if not at:
                for o2, n2 in self._loose(old, new):
                    at = spots(d.text, o2)
                    if at:
                        old, new = o2, n2
                        break
            if not at and MASK_RX.search(old):
                raise Bad(f"{r} 의 old 에 가려진 글(••••)이 있습니다. 가려진 자리는 열쇠라 원문과 맞지 않습니다. 그 줄을 빼고 앞뒤 글로 자리를 잡으세요.", NO_SPOT)
            if not at:
                raise Bad(f"{r} 에 old 와 똑같은 글이 없습니다. 글자 하나까지 맞춰 다시 부르세요." + similar(d.text, old), NO_SPOT)
            if len(at) > 1 and c.get("all") is not True:
                raise Bad(f"{r} 에 같은 글이 {len(at)}곳 있습니다({', '.join(str(line_of(d.text, x)) for x in at[:12])}번째 줄). old 를 앞뒤 줄까지 넓혀 한 곳만 맞게 하거나, 모두 바꾸려면 all=true.", NO_SPOT)
            if old == new:
                raise Bad(f"{i}번째 고침은 old 와 new 가 같습니다.")
            self.no_secret(new, old=old)
            d.replace(at, len(old), new)
            out[r] = [before, d.bytes()]
            veiled = self.hide(old)              # 열쇠 원문은 어디에도 적지 않는다: 가린 글 + 자리 + 지문
            clean.append(dict({"file": r, "old": veiled, "new": new}, **({"at": {"spots": at, "len": len(old), "fp": sr.fp(old)}, "masked": True} if veiled != old else {}), **({"all": True} if c.get("all") is True else {})))
        out = {r: (a, b) for r, (a, b) in out.items() if a != b}
        if sum(len(b) for _a, b in out.values() if _a is None) > MAX_TEXT:
            raise Bad("새 파일이 너무 큽니다.")
        return out, clean

    @staticmethod
    def _loose(old, new):
        """self_look 이 보여 준 꼴을 그대로 옮겨 온 것(「12| 」 앞머리 · 줄인 표시 …)만 벗겨 본다."""
        rx = re.compile(r"^\s*\d+\| ?", re.M)
        if all(rx.match(x) for x in old.split("\n") if x.strip()):
            old, new = rx.sub("", old), rx.sub("", new)
            yield old, new
        o, n = re.sub(r"^…|…$", "", old), re.sub(r"^…|…$", "", new)
        if o != old and o.strip():
            yield o, n
        if old != old.strip("\n"):
            yield old.strip("\n"), new.strip("\n")

    def settings_out(self, args: dict) -> dict:
        """설정 바꿈 → {칸: (전에 적혀 있었나, 전 값, 지금 쓰는 값, 새 값)}."""
        st = as_obj(args.get("settings"), dict) or {}
        flat = {}
        for k, v in st.items():
            flat.update(sh.flat({str(k): v}) if isinstance(v, dict) and v else {str(k): v})
        if len(flat) > 40:
            raise Bad("설정은 한 번에 40칸까지입니다.")
        have = sh.flat({k: v for k, v in self.app.cfg.items()})
        file_ = sr.read_json(self.config(), {}) or {}
        out = {}
        for k, v in flat.items():
            if k not in have:
                near = [x for x in have if x.rsplit(".", 1)[-1] == k] or difflib.get_close_matches(k, list(have), 4, 0.5)
                if len(near) == 1 and near[0].rsplit(".", 1)[-1] == k:
                    k = near[0]
                else:
                    raise Bad(f"설정에 「{k}」 칸이 없습니다." + (" 비슷한 칸: " + ", ".join(near[:6]) if near else " self_look settings 로 칸 이름을 보세요."))
            cur = have[k]
            if sh.secret_key(k):
                raise Bad(f"{k} 는 비밀 칸입니다. 본부장님이 설정 화면에서 직접 넣으셔야 합니다.", "열쇠·비밀번호 칸은 본부장님이 설정 화면에서 직접 넣으셔야 합니다.")
            if k == "data_dir":
                raise Bad("대화 저장 자리(data_dir)는 옮기는 일까지 있어야 해서 이 도구로 바꾸지 않습니다.", "대화를 저장하는 자리는 옮기는 일까지 있어야 해서 앱 고치기로는 바꾸지 않습니다. 앱은 그대로입니다.")
            v = self._typed(k, cur, v)
            self.no_secret(json.dumps(v, ensure_ascii=False))
            had, old = sr.get_path(file_, k)
            if v == cur and had:
                raise Bad(f"{k} 는 이미 그 값입니다.", f"{say.SET_KO.get(k, (k,))[0]}: 이미 그 값으로 되어 있습니다.")
            out[k] = (had, old, cur, v)
        return out

    @staticmethod
    def _typed(k, cur, v):
        """지금 값과 같은 종류로(두뇌가 "300" 처럼 글로 적어도)."""
        try:
            if isinstance(cur, bool):
                return v if isinstance(v, bool) else {"true": True, "켬": True, "1": True, "false": False, "끔": False, "0": False}[str(v).strip().lower()]
            if isinstance(cur, (int, float)):
                if isinstance(v, bool):
                    raise ValueError
                n = float(str(v).replace(",", "").strip()) if isinstance(v, str) else v
                n = float(n)
                if n != n or n in (float("inf"), float("-inf")):
                    raise ValueError
                return int(n) if n == int(n) else n
            if isinstance(cur, list):
                x = as_obj(v, list)
                if x is None:
                    raise ValueError
                return x
            if isinstance(cur, str):
                if isinstance(v, (dict, list)):
                    raise ValueError
                return str(v)
        except (KeyError, ValueError, TypeError):
            raise Bad(f"{k} 에 맞지 않는 값입니다. 지금 값: {json.dumps(cur, ensure_ascii=False)[:120]}")
        return v

    # ---------------- 빨간 줄 ----------------
    def reds(self, files: dict, clean: list, sets: dict) -> list:
        gate = bool(set(files) & GATE_FILES) or bool(set(sets) & GATE_SET)
        for c in clean:
            t = c.get("content") or c.get("old", "") + "\n" + c.get("new", "")
            if c["file"].endswith((".py", ".js", ".html")) and GATE_RX.search(t):
                gate = True
        for r, (a, b) in files.items():
            if gate or not r.endswith(".py") or a is None:
                continue
            x, y = a.decode("utf-8-sig", "replace"), b.decode("utf-8-sig", "replace")
            gate = self._in_gate(x, y) or self._by_gate(x, y)
        out = [say.RED_GATE] if gate else []
        out += [say.RED_SELF] if set(files) & SELF_FILES else []
        out += [say.RED_NET] if set(sets) & NET_SET else []
        out += [say.RED_HIDDEN] if self._odd_text(clean, sets) else []
        return say.reds(out)

    @staticmethod
    def _odd_text(clean, sets) -> bool:
        """새로 들어오는 글에 안 보이는 글자가 있나(전부터 있던 것은 세지 않는다)."""
        return any(say.hidden(c.get("content") or c.get("new", "")) > say.hidden(c.get("old", "")) for c in clean) or any(say.hidden(json.dumps(v[3], ensure_ascii=False)) for v in sets.values())

    @staticmethod
    def changed(a, b) -> tuple:
        """(바꾸기 전 코드에서 바뀐 줄 번호들, 새로 들어온 줄들의 글)."""
        x, y = a.replace("\r\n", "\n").split("\n"), b.replace("\r\n", "\n").split("\n")
        lines, new = set(), []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
            if op != "equal":
                lines |= set(range(i1 + 1, i2 + 1)) or {i1, i1 + 1}        # 끼워 넣기만 했으면 그 앞뒤 줄
                new += y[j1:j2]
        return lines, "\n".join(new)

    def gate_names(self) -> tuple:
        """지금 앱에서 문단속 모듈을 부르는 이름: (모듈 이름들, 객체가 달린 칸들). 낱말을 손으로 적지 않고 server.py 에서 읽는다 — 문이 늘거나 이름이 바뀌어도 따라간다."""
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py"), encoding="utf-8-sig") as f:
                src = f.read()
        except OSError:
            src = ""
        mods = set()
        for g in GATE_FILES:
            stem = g.rsplit("/", 1)[-1][:-3]
            mods |= {stem} | set(re.findall(rf"^(\w+) = _load_module\([^\n]*\"{stem}\.py\"", src, re.M)) | set(re.findall(rf"\bimport {stem} as (\w+)", src))
        return mods, set(re.findall(rf"\bself\.(\w+) = (?:{'|'.join(sorted(mods))})\.\w+\(", src)) | {"paid", "web", "browser"}

    def _by_gate(self, a, b) -> bool:
        """바뀐 줄이 문단속 모듈을 부르는 줄인가 — 그 줄, 그 답을 받아 둔 이름으로 가르는 if, 그 if 의 짧은 몸까지. 새로 들어온 글이 문을 부르거나 갈아 끼워도 걸린다."""
        import ast
        mods, slots = self.gate_names()
        lines, new = self.changed(a, b)
        if re.search(rf"\.(?:{'|'.join(sorted(slots))})\s*(?:\.|=[^=])|\b(?:{'|'.join(sorted(mods))})\.\w", re.sub(r"(?m)#.*$", "", new)):
            return True
        try:
            tree = ast.parse(a.replace("\r\n", "\n"))
        except (SyntaxError, ValueError):
            return True

        def calls(node):
            return any(isinstance(n, ast.Attribute) and (isinstance(n.value, ast.Attribute) and n.value.attr in slots or isinstance(n.value, ast.Name) and n.value.id in mods) for n in ast.walk(node))

        def span(node):
            return range(node.lineno, (node.end_lineno or node.lineno) + 1)
        hit = set()
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            told = set()
            for n in ast.walk(fn):
                if isinstance(n, (ast.Assign, ast.AugAssign, ast.Return, ast.Expr)) and n.value is not None and calls(n.value):
                    hit |= set(span(n))
                    if isinstance(n, ast.Assign):
                        told |= {t.id for t in n.targets if isinstance(t, ast.Name)}
            for n in ast.walk(fn):
                if isinstance(n, (ast.If, ast.While, ast.IfExp)):
                    if calls(n.test) or any(isinstance(m, ast.Name) and m.id in told for m in ast.walk(n.test)):
                        hit |= set(span(n.test))
                        if isinstance(n, ast.If) and n.body[-1].end_lineno - n.body[0].lineno < 8:
                            hit |= set(range(n.body[0].lineno, n.body[-1].end_lineno + 1))
        return bool(hit & lines)

    @staticmethod
    def _in_gate(a, b) -> bool:
        """바뀐 줄이 문지기 함수 안인가(바꾸기 전 코드에서)."""
        import ast
        try:
            tree = ast.parse(a.replace("\r\n", "\n"))
        except (SyntaxError, ValueError):
            return True
        lines, _new = SelfFix.changed(a, b)
        for f in ast.walk(tree):
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name in GATE_FNS and any(f.lineno <= n <= (f.end_lineno or f.lineno) for n in lines):
                return True
        return False

    # ---------------- 카드 ----------------
    def prepare(self, fn: str, args: dict):
        """hand_prepare 와 같은 꼴 (거절 글 | None, 이유, 카드 정보)."""
        try:
            info = {"self_fix": self._prep_fix, "self_tool": self._prep_tool, "my_tool": self._prep_call}[fn](args)
            info.update(fn=fn, danger=info.get("danger", 0))
            info["plan"]["unsure"] = info["plan"].get("red_lines") or []
            return None, None, info
        except Bad as e:
            r = Refused(self.hide(str(e)))
            r.boss = self.hide(e.boss or BOSS_TOLD[fn])
            return r, "bad_args", None

    @staticmethod
    def need_restart(files, sets) -> bool:
        return bool(sets) or any(r.endswith(".py") and not r.startswith("scripts/") for r in files)

    def _prep_fix(self, a):
        if self.waiting():
            raise Bad("앞의 고침으로 앱을 다시 켜고 지켜보는 중입니다. 1분쯤 뒤에 다시 부르세요.", "앞의 고침으로 앱을 다시 켜고 지켜보는 중입니다. 1분쯤 뒤에 다시 말씀해 주세요.")
        if a.get("action") == "undo":
            return self._prep_undo(a.get("number"))
        if a.get("action") == "update":
            return self._prep_update(a.get("how"))
        files, clean = self.work_out(a)
        sets = self.settings_out(a)
        if not files and not sets:
            raise Bad("바꿀 것이 없습니다. changes 또는 settings 를 적으세요.")
        title = re.sub(r"\s+", " ", show(self.hide(a.get("title") or ""))).strip()[:80] or "앱 고치기"
        face = []
        for r, (x, y) in files.items():
            b4, af = None if x is None else x.decode("utf-8-sig").replace("\r\n", "\n"), y.decode("utf-8-sig").replace("\r\n", "\n")
            rows = [z for z in diff_lines(b4 or "", af) if b4 is not None or z[0] == "+"]
            rows = [[s, n, show(self.hide(t))] for s, n, t in rows]
            face.append({"file": r, "new": b4 is None, "plain": say.plain(r, None if b4 is None else self.hide(b4), self.hide(af)), "rows": rows[:FACE_LINES], "all": rows[FACE_LINES:], "more": max(0, len(rows) - FACE_LINES)})
        rows_s = []
        for k, (had, _o, cur, v) in sets.items():
            ko, unit = say.SET_KO.get(k, ("", ""))
            rows_s.append({"key": k, "ko": ko, "before": self.hide(say.value(cur, unit)) + ("" if had else " (처음 값)"), "after": say.value(v, unit), "raw": [show(self.hide(json.dumps(x, ensure_ascii=False))) for x in (cur, v)]})
        self.fits(sum(len(f["rows"]) + len(f["all"]) for f in face) + 2 * len(rows_s), sum(len(z[2]) for f in face for z in f["rows"] + f["all"]) + sum(len(x) for q in rows_s for x in q["raw"]))
        again = self.need_restart(files, sets)
        plan = {"short_summary": say.short(title, 36), "red_lines": self.reds(files, clean, sets), "ok_label": "고치기",
                "text_line": "누르시면 백업하고 미리 시험해 본 뒤 바꿉니다. " + ("앱이 잠깐 꺼졌다 켜집니다." if again else "앱은 다시 켜지 않습니다."),
                "rows": [["되돌리기", f"끝난 카드의 「되돌리기」 단추로 전으로 돌아갑니다(최근 {sr.KEEP}번까지)"], ["다시 켜기", "함" if again else "안 함"]],
                "self": {"files": face, "settings": rows_s, "restart": again}}
        return {"args": dict({"action": "fix", "title": title, "changes": clean, "seen": self.seen_fix(files, sets)}, **({"settings": {k: v[3] for k, v in sets.items()}} if sets else {})), "summary": title, "plan": plan}

    @staticmethod
    def fits(rows: int, chars: int, how="고침을 나눠 self_fix 를 여러 번 부르세요(긴 새 파일은 앞부분만 content 로 만들고 나머지는 old·new 로 이어 붙이세요)"):
        """카드 한 장에 끝까지 보일 수 있나. 못 보일 크기면 카드를 만들지 않고 두뇌가 나누게 한다 — 안 보인 채 적용되는 글이 없게."""
        if rows > say.ROWS_MAX or chars > say.CHARS_MAX:
            raise Bad(f"한 카드에 다 보여 드릴 수 없는 크기입니다(지금 {rows:,}줄 · {chars:,}자, 한 장에 {say.ROWS_MAX}줄 · {say.CHARS_MAX // 10000}만 자까지). {how}. 본부장님께는 나눠서 하겠다고만 말씀드리세요.", "한 번에 다 보여 드리기에는 커서 나눠서 올려야 합니다. 앱은 그대로입니다.")

    # ---------------- 새 판 깔기 ----------------
    def said(self, cid, text):
        """「새 판 깔아」 는 두뇌를 거치지 않고 앱이 바로 알아듣는다."""
        if up.asked(text):
            return {"text": self.which(), "chips": []}
        how = up.said(text)
        if how is None:
            return None
        refuse, _why, info = self.prepare("self_fix", {"action": "update", "how": how})
        if refuse:
            return {"text": str(refuse.boss), "chips": []}
        info["plan"]["boss_pick"] = 1
        text = "새 판을 받아 깔겠습니다. 대화와 설정은 그대로 둡니다. 끝나면 알려 드립니다." if self.app.nocards.off else "새 판을 깔 준비가 됐습니다. 대화와 설정은 그대로 둡니다. 「실행」 을 눌러 주세요."
        return {"text": text, "chips": [{"type": "hand", "hand_id": self.app.hand_create(cid, info, False)}]}

    def which(self) -> str:
        """「새 판 깔렸어?」 — 말이 아니라 파일로 답한다: 저장소의 판과 지금 앱을 견준다."""
        if self.waiting():
            return "새 판을 끼우고 앱을 다시 켜는 중입니다. 다 되면 이 대화에 알려 드립니다."
        try:
            commit, new = up.unpack(up.fetch(str(self.app.cfg.get("self_update_repo") or up.REPO)))
            cur = up.read_all(self.app_dir, sr.app_files(self.app_dir, self.config(), self.skip()))
            got = up.plan(up.base_now(self.dir, sr.history(self.data))[1] or {}, cur, new, "")
        except (up.Stop, OSError) as e:
            return f"저장소와 견주지 못했습니다. 까닭: {getattr(e, 'ko', '파일을 읽지 못함')}. 앱은 지금 그대로 잘 돌고 있습니다."
        n = len(got["files"]) + len(got["clash"])
        name = f"(번호 {commit[:7]})" if commit else ""
        return f"네, 저장소의 가장 새 판{name}이 깔려 있습니다." if not n else f"아직 안 깔렸습니다. 저장소의 새 판{name}과 다른 파일이 {n}개 있습니다. 「새 판 깔아」 라고 말씀해 주시면 깔겠습니다."

    def only_said(self, cid, uid, asked, told):
        """두뇌가 새 판을 깔았다고 말했는데 앱이 깐 기록이 없으면 — 까신다는 말씀이었으면 앱이 바로 깔고, 아니면 사실만 적는다."""
        kind = up.only_said(asked, told)
        if not kind or self.waiting():
            return None
        if self.app.db.one("SELECT 1 FROM hand_actions WHERE conv_id=? AND fn='self_fix' AND args LIKE '%\"update\"%' AND (status IN ('pending','running') OR created_at>=(SELECT created_at FROM messages WHERE id=?))", (cid, uid)):
            return None
        if kind == "do":
            got = self.said(cid, "새 판 깔아")
            return dict(got, text="앱 기록: 앞의 답과 달리 새 판은 아직 깔리지 않았습니다. " + got["text"]) if got else None
        return {"text": "앱 기록: 이번에 새 판을 깐 일은 없습니다. 까시려면 「새 판 깔아」 라고 말씀해 주세요.", "chips": []}

    def _prep_update(self, how):
        how = how if how in ("theirs", "mine") else ""
        repo = str(self.app.cfg.get("self_update_repo") or up.REPO)
        more = {"theirs": [["겹친 곳", "새 판의 것으로"]], "mine": [["겹친 곳", "지금 앱의 것으로 남김"]]}.get(how, [])
        return {"args": dict({"action": "update"}, **({"how": how} if how else {})), "summary": "새 판 깔기",
                "plan": {"short_summary": "새 판 깔기", "ok_label": "깔기", "red_lines": [], "rows": [["받는 곳", f"github.com/{repo}"], ["그대로 두는 것", "대화 · 기억 · 만든 도구 · 설정 · 직접 고치신 코드"]] + more,
                         "text_line": "누르시면 새 판을 받아 백업하고 미리 시험해 본 뒤 깝니다. 앱이 잠깐 꺼졌다 켜집니다."}}

    def _base_first(self):
        """처음 켰을 때의 앱을 바탕으로 적어 둔다(다음 새 판에서 사용자가 고친 줄을 가려내려고)."""
        try:
            with self.lock:
                if not up._bases(self.dir):
                    mine = {}                    # 이미 앱 안에서 고치신 채로 남아 있는 파일은 바탕에 적지 않는다(새 판이 덮기 전에 여쭙게)
                    for e in sr.history(self.data):
                        if e.get("kind") == "fix" and e.get("status") == "applied":
                            mine.update(e.get("after") or {f: "" for f in e.get("files") or []})
                    names = [r for r in sr.app_files(self.app_dir, self.config(), self.skip()) if r.split("/")[0].lower() not in up.NOT_DIR
                             and not (r in mine and mine[r] in ("", sr.sha(os.path.join(self.app_dir, *r.split("/")))))]
                    up.base_add(self.dir, up.read_all(self.app_dir, names), 0)
        except Exception as e:  # noqa — 못 적어도 앱은 켜진다
            self.app.log("self_base_error", err=type(e).__name__)

    def talk_count(self) -> list:
        """대화가 그대로 이어지는지 볼 숫자(대화 수 · 말 수)뿐. 내용은 보지 않는다."""
        return [self.app.db.one(f"SELECT COUNT(*) c FROM {t}")["c"] for t in ("conversations", "messages")]

    def _keep_talk(self):
        """새 판을 깔기 바로 전의 대화 자료를 이 PC 안에 한 벌 남긴다(하나만)."""
        import sqlite3
        d = os.path.join(self.dir, "talk_before_update.db")
        src = next((r["file"] for r in self.app.db.q("PRAGMA database_list") if r["name"] == "main"), "")
        if not src:
            raise OSError("no_db")
        a, b = sqlite3.connect(src, timeout=30), sqlite3.connect(d + ".tmp")
        try:
            a.backup(b)
        finally:
            a.close()
            b.close()
        os.replace(d + ".tmp", d)

    def _run_update(self, a, row, stop, steps):
        fail, calm, how = self.ops.StepFail, "깔지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", a.get("how") or ""
        if self.waiting():
            raise fail("앱을 다시 켜는 중이라 하지 않았습니다. 다 켜진 뒤에 다시 말씀해 주세요.")
        try:
            steps.start("새 판 받기")
            commit, new = up.unpack(up.fetch(str(self.app.cfg.get("self_update_repo") or up.REPO)))
            for r in new:                        # 앱이 제 자료를 두는 자리에는 쓰지 않는다
                p = os.path.join(self.app_dir, *r.split("/"))
                if any(sr._under(p, s) for s in self.skip() if not sr._under(self.app_dir, s)) or os.path.normcase(os.path.abspath(p)) == os.path.normcase(self.config()):
                    raise up.Stop("새 판에 자료 폴더로 들어가는 파일이 있어 깔지 않았습니다", raw=r)
            steps.ok(f"파일 {len(new)}개 · {commit[:7] or '번호 모름'}")
            self._check(stop)
            steps.start("지금 앱과 맞춰 보기")
            cur = up.read_all(self.app_dir, sr.app_files(self.app_dir, self.config(), self.skip()))
            old_commit, base, base_n = up.base_now(self.dir, sr.history(self.data))
            got = up.plan(base or {}, cur, new, how)      # 바탕을 못 읽으면 다른 파일은 모두 여쭙는다(고치신 것을 말없이 덮지 않게)
            if got["clash"]:
                n = sum(k for _r, k in got["clash"])
                raise up.Stop(f"직접 고치신 곳과 새 판이 같은 자리를 바꿨습니다({n}곳)", "새 판의 것을 쓰시려면 「새 판으로 덮어」, 고치신 것을 남기시려면 「내 것 남기고 깔아」 라고 말씀해 주세요", " · ".join(f"{r} {k}곳" for r, k in got["clash"][:8]))
            files = got["files"]
            bad = up.guard(cur, dict(cur, **{r: y for r, (_x, y) in files.items()}))
            if bad:
                raise up.Stop("아이를 지키는 줄이 빠지거나 바뀐 판이라 깔 수 없습니다", "저장소에서 그 줄을 전처럼 되돌린 뒤 다시 말씀해 주세요", bad)
        except up.Stop as e:
            raise fail(calm, {"ko": e.ko, "raw": e.raw, "say": e.tell})
        note = " · ".join([f"바뀌는 파일 {len(files)}개"] + ([f"고치신 것과 합친 파일 {len(got['merged'])}개"] if got["merged"] else []) + ([f"고치신 그대로 둔 파일 {len(got['kept'])}개"] if got["kept"] else []))
        steps.ok(note)
        if not files:
            if commit != old_commit or base is None:
                up.base_add(self.dir, new, base_n, commit)      # 앞 판의 번호로: 그 판을 되돌리면 이 바탕도 함께 빠진다
            return "이미 새 판입니다. 바꿀 것이 없습니다.", {"self": {}}
        self._check(stop)
        steps.start("대화 보관")
        self._keep_talk()
        steps.ok("깔기 바로 전의 대화를 이 PC 에 한 벌 더 남김")
        return self._apply({"title": "새 판 깔기"}, files, {}, row, stop, steps, update=lambda n: up.base_add(self.dir, new, n, commit))

    def stuck(self, n, conflict=(), gone=False) -> dict:
        """되돌리기가 막혔을 때의 글 — 카드·말·단추·되돌리기 카드가 모두 이것 하나를 쓴다."""
        e = next((x for x in sr.history(self.data) if x.get("n") == n), {})
        sets = [c[3:] for c in conflict if c.startswith("설정 ")]
        veiled = bool(e.get("masked")) or any(c.get("masked") or MASK_RX.search(str(c.get("old") or "")) and self._veil(c) for c in e.get("changes") or [])
        ko, tell = say.stuck(n, gone, veiled, bool(sets) and len(sets) == len(conflict), not veiled and self._put_back_already(e))
        names = [f"{say.SET_KO[k][0]} ({k})" if k in say.SET_KO else k for k in sets] + [c for c in conflict if not c.startswith("설정 ")]
        what = "설정" if sets and len(sets) == len(conflict) else "파일과 설정" if sets else "파일"
        return {"text": f"{ko}. {tell}." if veiled else f"{ko}. 앱은 지금 그대로입니다. {tell}.", "names": names, "what": what,
                "why": {"ko": ko, "raw": f"따로 바뀐 {what}: " + ", ".join(names) if names else "", "say": tell}}

    @staticmethod
    def _veil(c) -> bool:
        """앞 판이 표시 없이 가려 둔 기록인가(앱 코드에 원래 있던 •••• 는 새 글에도 그대로 있다)."""
        return bool(Counter(MASK_RX.findall(str(c.get("old") or ""))) - Counter(MASK_RX.findall(str(c.get("new") or ""))))

    def _put_back_already(self, e) -> bool:
        """그 고침이 바꾼 글과 설정이 지금 모두 고치기 전 것인가."""
        ch, sets = e.get("changes") or [], e.get("settings") or {}
        if not ch and e.get("files") or not ch and not sets:
            return False                         # 글이 커서 적어 두지 않은 고침은 알 수 없다
        try:
            for c in ch:
                p = os.path.join(self.app_dir, *str(c["file"]).split("/"))
                if "old" not in c:
                    if os.path.exists(p):
                        return False
                    continue
                with open(p, "rb") as f:
                    t = Doc(f.read()).text
                if c["old"] not in t or c["new"].strip() and c["new"] not in c["old"] and c["new"] in t:
                    return False
        except (OSError, KeyError, UnicodeDecodeError):
            return False
        return all(sr.slot(self.config(), k) == [bool(v.get("had")), v.get("old_fp")] for k, v in sets.items())

    def _prep_undo(self, n):
        try:
            p = sr.undo_plan(self.data, self.app_dir, self.config(), None if n in (None, "") else int(n), self.skip())
        except sr.Gone as e:
            t = self.stuck(e.n, gone=True)["text"]
            raise Bad(t, t)
        except (LookupError, ValueError) as e:
            raise Bad(str(e), str(e)) if isinstance(e, LookupError) else Bad("number 는 고친 기록의 번호입니다.")
        if p["conflict"]:
            t = self.stuck(p["n"], p["conflict"])["text"]
            raise Bad(t, t)
        rows = [["되돌릴 고침", show(p["title"])]] + ([[f"함께 되돌아감 {len(p['later'])}가지", " · ".join(show(x) or "이름 없음" for x in p["later"])]] if p["later"] else [])
        raw = rows + [["바뀌는 파일", " · ".join(p["files"] + (["config.json(설정)"] if p["config"] else []))]] + [[k, show(self.hide(json.dumps(v, ensure_ascii=False))) if had else "처음 값으로"] for k, (had, v) in p["slots"].items()]
        self.fits(len(raw), sum(len(x[1]) for x in raw), "number 를 더 뒤 번호로 해서 나눠 되돌리세요")
        return {"args": {"action": "undo", "number": p["n"], "seen": self.seen_undo(p)}, "summary": f"되돌리기 — {show(p['title'])}",
                "plan": {"short_summary": "고친 것 되돌리기", "ok_label": "되돌리기", "rows": raw, "size_rows": rows, "red_lines": [],
                         "text_line": "고치기 바로 전으로 돌아갑니다. " + ("앱이 잠깐 꺼졌다 켜집니다." if p["restart"] else "앱은 다시 켜지 않습니다.")}}

    @staticmethod
    def params(v) -> dict:
        """모델이 적은 꼴(표준 스키마 · {이름: 설명} · {이름: 종류})을 표준 스키마로."""
        v = as_obj(v, dict) or {}
        if isinstance(v.get("properties"), dict):
            props, req = v["properties"], v.get("required")
        else:
            props, req = v, None
        out = {}
        for k, x in list(props.items())[:20]:
            if isinstance(x, dict):
                x = {kk: vv for kk, vv in x.items() if kk in ("type", "description", "enum", "items")}
            else:
                t = str(x).strip()
                x = {"type": t} if t in ("string", "number", "integer", "boolean", "array", "object") else {"type": "string", "description": t[:120]}
            x.setdefault("type", "string")
            out[str(k)[:40]] = x
        return {"type": "object", "properties": out, **({"required": [r for r in req if r in out]} if isinstance(req, list) else {})}

    def _prep_tool(self, a):
        name = str(a.get("name") or "").strip()
        if a.get("action") == "remove":
            m = mt.meta(self.tools_dir, name) if re.fullmatch(r"[a-z][a-z0-9_]{1,40}", name) else None
            if not m:
                raise Bad("그런 이름의 만든 도구가 없습니다. 지금 있는 것: " + (", ".join(mt.names(self.tools_dir)) or "없음"))
            return {"args": {"action": "remove", "name": name, "seen": self.seen_tool(name)}, "summary": f"만든 도구 「{m.get('title') or name}」 떼기",
                    "plan": {"short_summary": "만든 도구 떼기", "ok_label": "떼기", "red_lines": [], "size_rows": [["도구", f"{m.get('title') or name} ({name})"]], "rows": [],
                             "text_line": "파일은 지우지 않고 따로 치워 둡니다."}}
        name = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", name) or name in RESERVED:
            raise Bad("name 은 영어 소문자로 시작하는 2~41자여야 합니다(예: vat_calc).")
        if name in self.reserved():
            raise Bad(f"「{name}」 은 이미 앱에 있는 도구 이름입니다. 다른 이름으로 부르세요.")
        desc = re.sub(r"\s+", " ", show(self.hide(a.get("description") or ""))).strip()[:300]
        if not desc:
            raise Bad("description 에 무엇을 하는 도구인지 쉬운 한국어 한 줄을 적으세요.")
        code = str(a.get("code") or "").replace("\r\n", "\n")
        m = re.fullmatch(r"\s*```(?:python|py)?\n(.*?)\n?```\s*", code, re.S)
        code = (m.group(1) if m else code).rstrip() + "\n"
        self.fits(code.count("\n"), len(show(code)), "하는 일을 나눠 도구를 여러 개로 만드세요")
        try:
            tree = compile(code, "코드", "exec", 1024)       # 1024 = 읽기만(ast)
        except (SyntaxError, ValueError) as e:
            raise Bad(f"code {getattr(e, 'lineno', '?')}번째 줄에 문법 오류가 있습니다: {getattr(e, 'msg', e)}")
        if not any(getattr(x, "name", "") == "run" for x in tree.body):
            raise Bad("code 에 def run(args): 함수가 있어야 합니다.")
        self.no_secret(code)
        params, ta = self.params(a.get("params")), as_obj(a.get("try_args"), dict)
        if ta is None and params["properties"]:
            raise Bad("try_args 에 한 번 써 볼 값을 적으세요. 그 값으로 돌려 봐야 붙입니다.")
        self.no_secret(json.dumps(ta or {}, ensure_ascii=False), json.dumps(params, ensure_ascii=False))
        why = mt.risky(code)
        card = bool(why) or a.get("needs_card") is not False
        new = not mt.meta(self.tools_dir, name)
        title = say.short(desc)
        rows = [["하는 일", desc], ["쓸 때마다 여쭙나", "여쭙습니다" + (" (계산 말고 다른 일도 할 수 있음)" if why else "") if card else "여쭙지 않습니다 (계산만 하는 도구)"],
                ["써 볼 값", " · ".join(f"{show(k)} {say.value(v)}" for k, v in (ta or {}).items()) or "없음"]]
        takes = " · ".join(f"{show(k)}({show(x.get('description') or x.get('type') or '')})" for k, x in params["properties"].items()) or "없음"
        self.fits(0, len(show(code)) + sum(len(r[1]) for r in rows) + len(takes), "하는 일을 나눠 도구를 여러 개로 만드세요")
        return {"args": {"action": "add", "name": name, "description": desc, "params": params, "code": code, "try_args": ta or {}, "needs_card": card, "title": title, "seen": self.seen_tool(name)},
                "summary": ("새 도구 " if new else "도구 바꾸기 ") + f"「{title}」",
                "plan": {"short_summary": "새 도구 만들기" if new else "만든 도구 바꾸기", "ok_label": "만들기" if new else "바꾸기", "red_lines": say.reds([say.RED_HIDDEN]) if say.hidden(code) or say.hidden(json.dumps([ta, params], ensure_ascii=False)) else [],
                         "size_rows": rows, "rows": [["도구 이름", name], ["받는 값", takes], ["저장", os.path.join(self.tools_dir, name + ".py")]],
                         "text_line": "누르시면 한 번 써 보고, 되면 바로 붙입니다. 앱은 다시 켜지 않습니다.", "self": {"code": show(self.hide(code))}}}

    def _prep_call(self, a):
        name = str(a.get("name") or "")
        m = mt.meta(self.tools_dir, name) if re.fullmatch(r"[a-z][a-z0-9_]{1,40}", name) else None
        if not m:
            raise Bad("그런 이름의 만든 도구가 없습니다.")
        args = a.get("args") if isinstance(a.get("args"), dict) else {}
        self.no_secret(json.dumps(args, ensure_ascii=False))
        code = self._code(name)[0]
        rows = [[show(k), show(self.hide(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)))] for k, v in args.items()]
        self.fits(len(rows), sum(len(k) + len(v) for k, v in rows), "값을 나눠 여러 번 부르세요")
        return {"args": {"name": name, "args": args, "sha": hashlib.sha256(code.encode("utf-8")).hexdigest()}, "summary": f"만든 도구 「{m.get('title') or name}」 쓰기",
                "plan": {"short_summary": "만든 도구 쓰기", "ok_label": "쓰기", "red_lines": say.reds([say.RED_HIDDEN]) if say.hidden(json.dumps(args, ensure_ascii=False)) else [], "size_rows": [["도구", str(m.get("description") or name)]] + rows, "rows": [["도구 이름", name]],
                         "self": {"code": show(self.hide(code)), "fold": True}}}

    # ---------------- 카드에 보인 그때의 것인가 ----------------
    @staticmethod
    def seen_fix(files, sets) -> dict:
        return {"files": {r: hashlib.sha256(a).hexdigest() if a is not None else sr.MISSING for r, (a, _b) in files.items()},
                "settings": hashlib.sha256(json.dumps({k: v[:3] for k, v in sets.items()}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()}

    @staticmethod
    def seen_undo(p) -> dict:
        return {"group": p["group"], "files": p["files"], "restart": p["restart"]}

    def seen_tool(self, name) -> str:
        return sr.sha(os.path.join(self.tools_dir, name + ".py")) + sr.sha(os.path.join(self.tools_dir, name + ".json"))

    def show_again(self, fn, args, row):
        """카드가 뜬 뒤 ✅ 전에 대상이 바뀌었다 → 적용하지 않고, 지금 것으로 새 카드를 만들어 다시 보여 드린다."""
        a = {k: v for k, v in args.items() if k in ARG_KEYS[fn]}
        refuse, _why, info = self.prepare(fn, a)
        if refuse:
            return self.ops.StepFail("바꾸지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", {"ko": "카드를 띄운 뒤에 바뀌어 이 고침을 그대로 쓸 수 없습니다", "raw": refuse})
        hid = self.app.hand_create(row["conv_id"], info, bool(row["outside"]))
        self.app.db.x("INSERT INTO messages(conv_id,role,content,status,created_at,tools) VALUES(?,?,?,?,?,?)",
                      (row["conv_id"], "assistant", self.app.nocards.say("카드를 띄운 뒤에 바뀐 것이 있어 새 카드로 다시 보여 드립니다."), "done", self.now(), json.dumps([{"type": "hand", "hand_id": hid}])))
        return self.ops.StepFail("바꾸지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", {"ko": "카드를 띄운 뒤에 바뀐 것이 있습니다", "raw": "", "say": self.app.nocards.say("새로 뜬 카드를 보고 다시 눌러 주세요")})

    # ---------------- ✅ 뒤 ----------------
    def run(self, fn, args, row, stop, progress) -> dict:
        ops, t0 = self.ops, time.time()
        steps = ops.Steps(progress)
        res = {"ok": False, "text": "", "summary": "", "sc": {}, "err": None, "stopped": False}
        try:
            if fn == "my_tool":
                return self._run_call(args, stop, t0)
            with self.lock:
                head, extra = self._run_tool(args, row, stop, steps) if fn == "self_tool" else self._run_undo(args, row, stop, steps) if args.get("action") == "undo" else self._run_update(args, row, stop, steps) if args.get("action") == "update" else self._run_fix(args, row, stop, steps)
            res.update(ok=True, summary="끝남")
        except ops.Stopped:
            head, extra = "본부장님이 중단했습니다. 바뀐 것은 없습니다.", {}
            res.update(stopped=True, summary="중단함", err="stopped")
        except (ops.StepFail, Bad) as e:
            w = e.args[1] if len(e.args) > 1 and isinstance(e.args[1], dict) else {}
            head = self.hide(str(e.args[0]))
            steps.fail(w.get("ko") or "여기서 멈춤")
            res.update(summary=head, err="step")
            raw = self.hide(w.get("raw") or "")
            extra = {"why": {"ko": w.get("ko") or head, "raw": raw if raw != w.get("ko") else "", "say": w.get("say") or (say.AGAIN_UNDO if args.get("action") == "undo" else say.AGAIN if fn == "self_fix" else say.AGAIN.replace("고쳐", "만들어"))}} if w or fn != "my_tool" else {}
            head += (f"\n까닭: {w['ko']}" if w.get("ko") else "") + (f"\n자세히: {raw}" if raw else "") + (f"\n사용자께 그대로 말씀드릴 것: {w['say']}" if args.get("action") == "update" and w.get("say") else "")
        except (OSError, subprocess.SubprocessError, sr.Conflict) as e:
            head = "바꾸지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다."
            steps.fail("파일을 다루다 막혔습니다")
            extra = {"why": {"ko": "파일을 다루다 막혔습니다", "raw": type(e).__name__, "say": say.AGAIN_UNDO if args.get("action") == "undo" else say.AGAIN}}
            res.update(summary=head, err="io")
            head += f"\n까닭: 파일을 다루다 막혔습니다({type(e).__name__})"
        res["summary"] = res["summary"][:160]
        res["text"] = head + "\n" + "\n".join(f"· {n} — {v}" for n, v in steps.done)
        res["sc"] = dict(extra, steps=[{"name": n, "note": v} for n, v in steps.done])
        res["seconds"] = round(time.time() - t0, 1)
        self.app.log("self_fix", fn=fn, ok=int(res["ok"]), steps=len(steps.done), sec=res["seconds"])
        return res

    def _check(self, stop):
        if stop.is_set():
            raise self.ops.Stopped()

    def _run_fix(self, a, row, stop, steps):
        fail = self.ops.StepFail
        if self.waiting():
            raise fail("앞의 고침으로 앱을 다시 켜는 중이라 하지 않았습니다. 다 켜진 뒤에 다시 말씀해 주세요.")
        try:
            files, _c = self.work_out(a)
            sets = self.settings_out(a) if a.get("settings") else {}
        except Bad:                              # 그 자리의 글이나 설정이 이미 달라졌다
            raise self.show_again("self_fix", a, row)
        if self.seen_fix(files, sets) != a.get("seen"):
            raise self.show_again("self_fix", a, row)
        if not files and not sets:
            raise fail("그 사이 이미 바뀌어 있어 할 일이 없습니다.")
        return self._apply(a, files, sets, row, stop, steps)

    def _apply(self, a, files, sets, row, stop, steps, update=None):
        """백업 → 사본에서 미리 시험 → 바꿔 끼우기 → 다시 켜기. update: 새 판 깔기면 바탕을 적는 함수(고침 번호를 받는다)."""
        fail, no = self.ops.StepFail, ("깔지" if update else "바꾸지") + " 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다."
        steps.start("백업")
        n = sr.snapshot(self.data, self.app_dir, self.config(), self.skip(), a["title"])
        steps.ok(f"{n}번 고침 · 그 전의 앱을 보관함")
        self._check(stop)
        work = os.path.join(self.dir, "work", str(n))
        try:
            steps.start("미리 시험")
            bak = sr.backup_dir(self.data, n)
            shutil.rmtree(work, ignore_errors=True)
            shutil.copytree(os.path.join(bak, "app"), os.path.join(work, "app"))
            for r, (_x, y) in files.items():
                sr.write_bytes(os.path.join(work, "app", *r.split("/")), y)
            conf = os.path.join(work, "config.json")
            if os.path.isfile(os.path.join(bak, "config.json")):
                shutil.copyfile(os.path.join(bak, "config.json"), conf)
            else:
                sr.write_bytes(conf, b"{}")
            if sets:
                sr.set_config(conf, {k: (True, v[3]) for k, v in sets.items()})
            t = self._self_test(os.path.join(bak, "app"), os.path.join(work, "app"), conf, work, stop, steps, new_test=bool(update))
            if not t["ok"]:
                raise fail(no, {"ko": say.test_why(t), "raw": t["fail"]})
            unm = t.get("unmeasured") or []
            steps.ok(f"{sum(1 for c in t['checks'] if c['ok'])}가지 통과 · {t['seconds']}초" + (" · 못 잰 것: " + ", ".join(unm) if unm else ""))
            self._check(stop)
            steps.start("앱에 적용")
            again = self.need_restart(files, sets)
            st = {"phase": "swapping", "op": "update" if update else "fix", "n": n, "title": a["title"], "files": sorted(files), "config_touched": bool(sets), "app_dir": self.app_dir, "config": self.config(),
                  "cid": row["conv_id"], "hid": row["id"], "told": True, "at": int(time.time())}
            if update:
                st["talk"] = self.talk_count()
            before = sr.stand(self.app_dir, self.config(), self.skip())
            if before["app"] != sr.digest(sr.manifest(os.path.join(bak, "app"))):
                raise fail(no, {"ko": "미리 시험하는 사이 앱 파일이 따로 바뀌었습니다", "raw": ""})
            self._swap(st, files, sets)
            steps.ok(f"파일 {len(files)}개" * bool(files) + " · " * bool(files and sets) + f"설정 {len(sets)}가지" * bool(sets))
            sr.op_done(self.data, {"n": n, "at": int(time.time()), "kind": "fix", "status": "applied", "title": self.hide(a["title"]), "masked": any(c.get("masked") for c in a.get("changes") or []), "files": sorted(files), "restart": again, "hid": row["id"], "changes": self.hide_any([{k: v for k, v in c.items() if k != "at"} for c in a.get("changes") or []]) if len(json.dumps(a.get("changes"), ensure_ascii=False)) < 6000 else [],
                                   "test": {"passed": sum(1 for c in t["checks"] if c["ok"]), "seconds": t["seconds"], "unmeasured": unm, "checks": [c["name"] for c in t["checks"] if c["ok"]]},
                                   "settings": {k: {"had": v[0], "old": self.hide(json.dumps(v[1], ensure_ascii=False)), "old_fp": sr.fp(v[1])} for k, v in sets.items()}}, self.app_dir, self.config(), before, self.skip())
            if update:
                try:
                    update(n)
                except OSError as e:             # 바탕을 못 적으면 다음 새 판에서 여쭙는 곳이 늘 뿐이다
                    self.app.log("self_base_error", err=type(e).__name__)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return self._after(st, again, steps, "새 판을 깔았습니다. 대화와 설정은 그대로입니다." if update else "바꿨습니다.", {"n": n, "reload": any(r.startswith("static/") for r in files) and not again})

    def _after(self, st, again, steps, head, me):
        if again:
            steps.start("다시 켜기")
            steps.ok("기다리는 중")
            self.schedule(st)
            return "아직 끝나지 않았습니다. 앱을 다시 켜서 잘 도는지 본 뒤 알려 드립니다.", {"self": dict(me, restart=True, op=st["n"])}
        sr.write_json(self.sp, dict(st, phase="done", told=True))
        return head + (" 화면을 새로 고친 뒤 확인해 주세요." if me.get("reload") else ""), {"self": me}

    def _swap(self, st, files, sets):
        """진짜 앱에 바꿔 끼운다. 하나라도 막히면 전부 전으로."""
        sr.write_json(self.sp, st)
        try:
            for r, (x, y) in files.items():
                p = os.path.join(self.app_dir, *r.split("/"))
                if sr.sha(p) != (hashlib.sha256(x).hexdigest() if x is not None else sr.MISSING):
                    raise OSError("그 사이 바뀜")
                sr.write_bytes(p, y)
                if sr.sha(p) != hashlib.sha256(y).hexdigest():
                    raise OSError("지문이 다름")
            if sets:
                with self.ops._cfg_lock:
                    sr.set_config(self.config(), {k: (True, v[3]) for k, v in sets.items()})
        except Exception as e:  # noqa
            sr.put_back(self.data, st["n"], self.app_dir, st["files"])
            if sets:
                sr.put_back_config(self.data, st["n"], self.config())
            sr.write_json(self.sp, dict(st, phase="done", told=True))
            raise self.ops.StepFail("바꾸지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", {"ko": "바꿔 끼우다 막혀 모두 전으로 되돌렸습니다", "raw": type(e).__name__})

    def _self_test(self, old, new, conf, work, stop, steps, new_test=False) -> dict:
        """백업 속(고치기 전) 시험으로 사본을 잰다. 시간 상한 TEST_MAX 초. 새 판 깔기는 새 판과 함께 온 시험으로(옛 시험은 새 기능을 모른다)."""
        p = self.spawn([sys.executable, "-u", os.path.join(new if new_test else old, "self_test.py"), "--old", old, "--new", new, "--config", conf, "--work", work], cwd=work)
        got, t0 = {"last": "", "msg": "준비"}, time.time()

        def reader():
            for b in p.stdout:
                s = b.decode("utf-8", "replace").strip()
                if s.startswith("STEP "):
                    got["msg"] = s[5:]
                elif s.startswith("RESULT "):
                    got["last"] = s[7:]
        th = threading.Thread(target=reader, daemon=True)
        th.start()
        while th.is_alive() and time.time() - t0 < TEST_MAX and not stop.is_set():
            th.join(0.5)
            steps.say(f"{got['msg']} {int(time.time() - t0)}초")
        if p.poll() is None and (th.is_alive() or not got["last"]):
            self.kill_tree(p)
        self._check(stop)
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            self.kill_tree(p)
        try:
            return json.loads(got["last"])
        except ValueError:
            return {"ok": False, "fail": f"시험이 끝나지 않았습니다({TEST_MAX}초)" if time.time() - t0 >= TEST_MAX else "시험 프로그램이 결과 없이 꺼졌습니다", "checks": [], "seconds": round(time.time() - t0, 1)}

    @staticmethod
    def spawn(cmd, cwd):
        env = dict({k: v for k, v in os.environ.items() if not k.startswith("CHASEONU_")}, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=cwd, env=env, **sr.spawn_flags())

    @staticmethod
    def kill_tree(p):
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, creationflags=0x08000000)
        else:
            try:
                os.killpg(p.pid, 9)
            except OSError:
                p.kill()

    def _run_undo(self, a, row, stop, steps):
        fail = self.ops.StepFail
        if self.waiting():
            raise fail("앱을 다시 켜는 중이라 하지 않았습니다. 다 켜진 뒤에 다시 눌러 주세요.")
        try:
            p = sr.undo_plan(self.data, self.app_dir, self.config(), a.get("number"), self.skip())
        except sr.Gone as e:
            raise fail("되돌리지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", self.stuck(e.n, gone=True)["why"])
        except LookupError as e:
            raise fail("되돌리지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", {"ko": str(e).rstrip("."), "raw": "", "say": say.AGAIN_UNDO})
        if p["conflict"]:
            raise fail("되돌리지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", self.stuck(p["n"], p["conflict"])["why"])
        if self.seen_undo(p) != a.get("seen"):
            raise self.show_again("self_fix", a, row)
        steps.start("지금 판 백업")
        n = sr.snapshot(self.data, self.app_dir, self.config(), self.skip(), f"{p['n']}번 되돌리기 직전")
        steps.ok("되돌리기 직전의 앱을 보관함")
        if p["n"] not in sr.backups(self.data):
            raise fail("되돌리지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", self.stuck(p["n"], gone=True)["why"])
        steps.start("전으로 되돌리기")
        st = {"phase": "swapping", "op": "undo", "n": n, "title": p["title"], "files": p["files"], "config_touched": bool(p["config"]), "app_dir": self.app_dir, "config": self.config(),
              "cid": row["conv_id"], "hid": row["id"], "told": True, "undone": p["group"], "at": int(time.time())}
        before, old = sr.stand(self.app_dir, self.config(), self.skip()), sr.undone_settings(p, self.config())
        sr.write_json(self.sp, st)
        try:
            with self.ops._cfg_lock:
                sr.undo_apply(self.data, self.app_dir, self.config(), p, skip=self.skip())
        except Exception as e:  # noqa
            sr.put_back(self.data, n, self.app_dir, p["files"])
            sr.put_back_config(self.data, n, self.config())
            sr.write_json(self.sp, dict(st, phase="done"))
            raise fail("되돌리지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", {"ko": "되돌리다 막혀 그대로 두었습니다", "raw": type(e).__name__})
        steps.ok(f"파일 {len(p['files'])}개 · 전과 똑같은지 확인함" if p["files"] else "설정을 전 값으로")
        sr.op_done(self.data, {"n": n, "at": int(time.time()), "kind": "undo", "status": "applied", "title": f"{p['n']}번 되돌리기", "files": p["files"], "settings": old},
                   self.app_dir, self.config(), before, self.skip(), undone=p["group"])
        return self._after(st, p["restart"], steps, "전으로 되돌렸습니다.", {"undo_of": p["n"], "reload": any(r.startswith("static/") for r in p["files"]) and not p["restart"]})

    # ---------------- 다시 켜기 ----------------
    def schedule(self, st):
        st = dict(st, phase="waiting", told=False, helper=os.path.join(sr.backup_dir(self.data, st["n"]), "app", "self_restart.py"), python=sys.executable,
                  argv=[sys.executable] + list(sys.orig_argv[1:]), cwd=os.getcwd(), old_pid=os.getpid(), old_port=int(self.app.cfg["port"]))
        sr.write_json(self.sp, st)
        threading.Thread(target=self._go, args=(st,), name="self-restart", daemon=True).start()

    def idle(self) -> bool:
        a = self.app
        if a.active or set(a.hands_running) - set(a.video.jobs):      # 엔진에 넣어 둔 영상은 앱이 켜지면 이어 지켜본다(video_maker.resume)
            return False
        return not any(t.is_alive() for t in list(a.loop.threads.values()))

    def _wind_up(self, sec=15.0):
        """오래 안 끝나는 일을 「멈춤」 단추처럼 멈추고, 쓰던 답이 저장되기를 잠깐 기다린다."""
        a = self.app
        for cid, x in list(a.active.items()):
            x["stop"].set()
            a.loop.halt(cid, x["t0"])
            try:
                x["sock"].shutdown(2)
            except (AttributeError, KeyError, OSError):
                pass
        for hid, ev in list(a.hands_running.items()):
            if hid not in a.video.jobs:
                ev.set()
        t0 = time.time()
        while time.time() - t0 < sec and not self.idle():
            time.sleep(0.2)

    def _go(self, st):
        t0, calm, told = time.time(), 0.0, False
        while calm < 1.5:                        # 끝없이 기다리지 않는다: 쓰던 답은 wait_max, 돌던 PC 일은 wait_hands 까지
            time.sleep(0.3)
            calm = calm + 0.3 if self.idle() else 0.0
            most = self.wait_hands if set(self.app.hands_running) - set(self.app.video.jobs) else self.wait_max
            if not told and not calm and time.time() - t0 > self.wait_say:
                told = True
                self.app.loop.post(st["cid"], f"바꿀 준비는 끝났습니다. 지금 하던 일이 끝나는 대로 앱을 다시 켭니다. 안 끝나도 {max(1, round(most / 60))}분 안에는 켭니다.", [])
            if time.time() - t0 > most:
                self._wind_up()
                break
        cur = self.state()
        if cur.get("phase") != "waiting" or cur.get("n") != st["n"]:
            return
        try:
            if not callable(self.stop_server):
                raise OSError("no_server")
            sr.start_helper(self.data, st)
        except OSError as e:                     # 도우미가 안 뜨면 고친 것도 물린다(다시 켜지 못하는 판을 남기지 않게)
            self.app.log("self_restart_error", err=type(e).__name__)
            sr.rollback(self.data, st)
            sr.write_json(self.sp, dict(st, phase="done", told=True))
            self._card(st["hid"], False, "앱을 다시 켤 수 없었습니다")
            self.app.loop.post(st["cid"], f"고치기 전으로 되돌렸습니다. 앱은 지금 전처럼 잘 돌고 있습니다. 까닭: 앱을 다시 켤 수 없었습니다. {say.AGAIN}.", [])
            return
        self.app.log("self_restart_go", n=st["n"])
        self.stop_server()

    # ---------------- 만든 도구 ----------------
    def _run_tool(self, a, row, stop, steps):
        d, name = self.tools_dir, a["name"]
        aside = os.path.join(d, ".치워 둔 것", time.strftime("%Y%m%d-%H%M%S") + "-" + name)

        if self.seen_tool(name) != a.get("seen"):
            raise self.show_again("self_tool", a, row)

        def put_aside():
            if os.path.isfile(os.path.join(d, name + ".py")):
                os.makedirs(aside, exist_ok=True)
                for x in (".json", ".py"):
                    if os.path.isfile(os.path.join(d, name + x)):
                        sr.replace_file(os.path.join(d, name + x), os.path.join(aside, name + x))
        if a.get("action") == "remove":
            steps.start("도구 떼기")
            put_aside()
            steps.ok("뗐음")
            return "도구를 뗐습니다.", {}
        if a["name"] in self.reserved():
            raise self.ops.StepFail("그 사이 같은 이름의 도구가 생겨 붙이지 않았습니다.")
        code = a["code"].encode("utf-8")
        trial = os.path.join(self.dir, "work", "tool-" + name + ".py")
        steps.start("한 번 써 보기")
        sr.write_bytes(trial, code)
        try:
            r = mt.run_once(trial, a.get("try_args") or {}, not a["needs_card"], str(self.app.cfg["tools"].get("pc_work_dir") or d), stop)
        finally:
            try:
                os.remove(trial)
            except OSError:
                pass
        self._check(stop)
        if not r["ok"]:
            raise self.ops.StepFail("도구를 붙이지 않았습니다. 앱은 지금 그대로 잘 돌고 있습니다.", {"ko": "한 번 써 보니 " + say.tool_why(r["text"]), "raw": r["text"][:300]})
        steps.ok("나온 답: " + re.sub(r"\s+", " ", self.hide(r["text"])).strip()[:300])
        steps.start("붙이기")
        put_aside()
        sr.write_bytes(os.path.join(d, name + ".py"), code)
        sr.write_json(os.path.join(d, name + ".json"), {"name": name, "title": a.get("title") or name, "description": a["description"], "params": a["params"], "needs_card": a["needs_card"],
                                                         "sha": hashlib.sha256(code).hexdigest(), "at": int(time.time())})
        steps.ok("지금부터 쓸 수 있음" + (" · 쓸 때마다 여쭙니다" if a["needs_card"] else ""))
        return f"새 도구 「{a.get('title') or name}」 을 붙였습니다.", {}

    def client(self, name):
        """도구마다 따로 — 하나가 멈춰 있어도 다른 도구는 기다리지 않는다."""
        return self.app.hub.client("builtin:my_tools:" + name, *self.app.hub.builtin_command("my_tools"))

    def _run_call(self, a, stop, t0):
        name, res = a["name"], {"ok": False, "sc": {}, "err": None, "stopped": False}
        if hashlib.sha256(self._code(name)[0].encode("utf-8")).hexdigest() != a.get("sha"):
            res.update(text="카드를 띄운 뒤 도구가 바뀌어 돌리지 않았습니다. 다시 말씀해 주시면 새 카드로 여쭙겠습니다.", summary="도구가 바뀜", err="refused")
        else:
            try:
                r = self.client(name).call(name, a.get("args") or {}, mt.TIMEOUT + 15, stop, cancel_grace=8)
                text = "\n".join(str(x.get("text") or "") for x in r.get("content") or [] if isinstance(x, dict)).strip()
                ok = not r.get("isError")
                res.update(ok=ok, text=("성공" if ok else "실패") + "\n" + (text or "(빈 결과)"), summary="끝남" if ok else text[:120], err=None if ok else "tool_error")
            except Exception as e:  # noqa — 시간 넘김·죽음
                res.update(text="만든 도구가 대답하지 않았습니다.", summary="도구가 대답하지 않음", err=type(e).__name__)
        if stop.is_set():
            res.update(ok=False, stopped=True, text="본부장님이 중단했습니다.", summary="중단함")
        res["seconds"] = round(time.time() - t0, 1)
        return res

    # ---------------- 화면 ----------------
    def settling(self, row, rj) -> str:
        """바꿔 끼웠지만 아직 다시 켜서 확인하지 못한 카드면 지금 하는 일 한 줄, 아니면 ""."""
        me = rj.get("self") if isinstance(rj.get("self"), dict) else {}
        if row["fn"] != "self_fix" or row["status"] != "done" or not me.get("restart") or me.get("settled"):
            return ""
        st = self.state()
        if st.get("n") != me.get("op") or st.get("phase") == "done" or st.get("told") and not self.waiting():
            return ""
        return {"waiting": "하던 일이 끝나면 앱을 껐다 켭니다", "watching": WATCHING, "ok": WATCHING}.get(st.get("phase"), "앱을 다시 켜는 중")

    def band(self) -> str:
        """맨 위 띠에 적을 한 마디(스스로 고친 뒤 껐다 켜고 지켜보는 동안만)."""
        ph = self.state().get("phase")
        return "다시 켠 앱이 잘 도는지 확인하는 중" if ph == "watching" else "앱을 다시 켜는 중" if ph in ("waiting", "swapping", "switching") else ""

    def face(self, row, rj, out: dict) -> dict:
        """hand_public 의 끝: 되돌리기 단추에 쓸 것 · 안 된 까닭 · 다시 켜는 동안의 상태(「성공」 은 확인한 뒤에만)."""
        if row["fn"] not in FNS:
            return out
        now_ = self.settling(row, rj)
        if now_:
            return dict(out, status="running", ok=None, state_text="확인하는 중" if now_ == WATCHING else "다시 켜는 중", progress={"n": None, "total": None, "message": now_}, self={"settling": True})
        return dict(out, why=rj.get("why"), self=self.public(row, rj))

    def public(self, row, rj) -> dict | None:
        me = rj.get("self") if isinstance(rj.get("self"), dict) else None
        if row["fn"] != "self_fix" or not me or row["status"] != "done":
            return None
        out = {k: me[k] for k in ("n", "reload", "restart", "undo_of") if k in me}
        if me.get("n"):
            h = sr.history(self.data)
            e = next((x for x in h if x.get("n") == me["n"]), {})
            live = [x for x in h if x.get("kind") == "fix" and x.get("status") == "applied" and x["n"] > me["n"]]
            out.update(state=e.get("status") or "", can_undo=e.get("status") == "applied" and me["n"] in sr.backups(self.data) and not self.waiting(),
                       later=[str(x.get("title") or "이름 없음") for x in live][:2], later_n=len(live), restart=bool(e.get("restart")) or any(x.get("restart") for x in live))
            if e.get("status") == "applied" and not self.waiting():      # 단추로 안 되는 것을 미리 알면 단추 대신 다음 길을 적는다
                try:
                    gone, files = False, sr.undo_plan(self.data, self.app_dir, self.config(), me["n"], self.skip(), quick=True)["conflict"]
                except LookupError:
                    gone, files = True, []
                if gone or files:
                    t = self.stuck(me["n"], files, gone)
                    out.update(can_undo=False, stuck=t["text"], stuck_files=t["names"], stuck_what=t["what"])
        return out

    def undo_card(self, row, make) -> int:
        """「되돌리기」 단추 → 이미 누르신 카드 한 장(두뇌를 거치지 않는다). make: 카드 만들기."""
        me = json.loads(row["result_json"] or "{}").get("self") or {}
        refuse, _why, info = self.prepare("self_fix", {"action": "undo", "number": me.get("n") or -1})
        if refuse:
            raise LookupError(refuse)
        hid = make(row["conv_id"], info)
        self.app.db.x("INSERT INTO messages(conv_id,role,content,status,created_at,tools) VALUES(?,?,?,?,?,?)",
                      (row["conv_id"], "assistant", "", "done", self.now(), json.dumps([{"type": "hand", "hand_id": hid}])))
        return hid
