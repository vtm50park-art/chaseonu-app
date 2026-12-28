#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""17판 「여러 컷 영상」 — 한 부탁으로 그림 → 컷 여러 개 → 자르기 → 잇기 → 소리 → 결과 하나까지 끊기지 않게.

이어 붙일 영상(광고·뮤비·이야기, 「컷 4개로」, 컷과 잇기가 적힌 단계)일 때만 「일」 하나를 열어 컷마다 차례로 뽑는다.

- 일 = 6판의 tasks 한 줄(kind='cuts') + cuts 표 한 줄(시키신 말씀·시각). 카드(hand_actions.task_id)가 끝날 때마다 앱이 두뇌를 깨운다.
- 깨우기는 보통 답과 같은 길(Handler.answer)이라 9판 웹 카드 · 결정 13 바깥 엔진 카드 · 한국어 거름이 그대로 걸린다.
- 컷 수·시간에는 상한이 없다(결정 40 — 말씀하신 수만큼). 되풀이만 막는다: 말씀하신 수를 다 뽑은 뒤 두뇌가 더 부르는 컷 · 두뇌에게 묻는 차례 · 연달아 실패 3번. 닿으면 까닭을 적고 멈춘다.
- 멈춤 하나(답의 멈춤 · 카드의 중단 · 「멈춰」)면 도는 컷·기다리는 카드·일이 모두 멈추고, 멈춘 일은 스스로 다시 깨지 않는다(결정 14).
- 시작 카드: 일마다 ✅ 한 장. 어떤 길로 열렸든 ✅ 전에는 그림·영상·편집 0. ✅ 뒤에는 카드에 적힌 일 — 그 컷 수 · 그 편집 · 이 일이 만든 파일과 카드에 적힌 파일 —
  만 묻지 않고 하고, 벗어나면(컷 더 · 다른 편집 · 다른 파일 · 돈 · 바깥 엔진 · 웹 읽은 대화의 편집) 그때마다 다시 ✅. 멈추시면 허락도 끝난다.
- 완료 줄은 앱 기록과 파일로만 쓴다(실제로 이은 컷 수·길이·빠진 것). 부탁과 다르면 완료가 아니라 「모자란 채 멈춤」 이다.
로그에는 번호·갯수만(말씀·파일 이름 없음).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

import cuts_words as words
import stall_watch
import video_speed

wants = words.wants
STOP_RX = words.STOP_RX

KIND = "cuts"
GROUPS = {"comfy_image", "comfy_video", "media_edit"}
ROUNDS = 40                 # 한 일에서 두뇌에게 묻는 차례(컷이 FREE_CUTS 보다 많으면 많은 만큼 두 번씩 더)
FREE_CUTS = 8               # 컷 수를 말씀하지 않으셨을 때 두뇌가 되풀이해 부를 수 있는 수. 말씀하신 수가 더 많으면 그 수
IDLE = 3                    # 나아간 것 없이 끝난 차례가 이만큼이면 멈춘다
MAKE_OPS = ("video_concat", "video_trim", "video_resize", "video_audio", "audio_loudnorm", "video_subtitles", "video_speed")
ED_VIDEO_RX = re.compile(r"^ed_\d{8}_\d{6}_[0-9a-f]{8}\.mp4$")
ED_IMAGE_RX = re.compile(r"^ed_\d{8}_\d{6}_[0-9a-f]{8}\.(?:png|jpg|webp)$")

_N = rf"(?:(?!0*1(?!\d)|한|하나){words._N}|여러|몇)"
# 두뇌가 연 단계: 컷이 둘 넘고 잇는 단계가 있을 때만 여러 컷 일로 본다
_STEP_CUT_RX = re.compile(r"(?:컷|장면|씬)\s*\d|\d\s*(?:번|번째)?\s*(?:컷|장면|씬)|(?:첫|두|세|네|다섯)\s*(?:번째\s*)?(?:컷|장면|씬)")
_STEP_MANY_RX = re.compile(rf"{_N}\s*(?:개\s*)?(?:컷|장면|씬)|(?:컷|장면|씬)\s*(?:영상\s*)?{_N}\s*개|컷마다|컷별")
_STEP_JOIN_RX = re.compile(r"이어\s*붙|잇기|잇는|합치|합쳐|연결")
STEP_FINISH_RX = re.compile(r"(?i)업\s*스케일|고화질|선명|보간|부드럽|2k|4k|1440|60\s*fps")
FIX = "\n고쳐 말씀하심: "
PERMIT = "cuts_permit"                       # 시작 카드의 도구 이름
DOING = {"video_trim": "컷 자르는 중", "video_concat": "컷 이어 붙이는 중", "audio_loudnorm": "소리 맞추는 중", "video_audio": "소리 넣는 중", "video_subtitles": "자막 넣는 중", "video_speed": "빠르기 바꾸는 중", "video_resize": "크기 바꾸는 중", "video_snapshot": "장면 뜨는 중"}
BASE_OPS = {"video_trim": "자르기", "video_concat": "이어 붙이기", "video_snapshot": "", "audio_loudnorm": "소리 맞추기", "video_audio": ""}
MORE_OPS = (("video_subtitles", "자막", re.compile(r"자막")), ("video_speed", "빠르기 바꾸기", re.compile(r"속도|배속|빠르기|느리게")), ("video_resize", "크기 바꾸기", re.compile(r"크기|비율\s*(?:바꾸|맞추)|리사이즈")))
EXTRA_KO = {"video_subtitles": "자막 넣기", "video_speed": "빠르기 바꾸기", "video_resize": "크기 바꾸기", "upscale": "크게 다듬기(업스케일)"}
# 결정 41 길 1: 말씀을 읽어 가르지 않고 시작 카드와 완료 줄에 늘 적는 셋(나머지 덧일은 들어갔을 때만 적는다)
TOLD_KO = {"video_subtitles": "자막", "video_audio": "음악·소리 파일", "upscale": "업스케일"}
WAIT_SAY = "시작 카드를 띄웠습니다. ✅ 를 누르시면 만들기 시작합니다."
CANCEL_SAY = "영상은 뽑지 않았습니다. 떠 있는 카드의 영상이면 「시작」 을, 다른 영상이면 그 카드를 먼저 「취소」 해 주세요."
OTHER_SAY = "앞에 부탁하신 영상의 시작 카드가 떠 있어 새로 시작하지 않았습니다. 다른 영상을 만드시려면 그 카드를 먼저 「취소」 해 주세요."
PRESS_SAY = "시작은 카드의 「시작」 을 눌러 주세요. 누르시기 전에는 아무것도 만들지 않습니다."

NOTE = ("[여러 컷 영상] 이 부탁은 컷 여러 개를 이 PC 에서 뽑아 이어 붙여 영상 하나로 드리는 일이다(0원). 차례: "
        "① 가장 먼저 task_steps 로 목표와 단계를 적는다(그림 → 컷 N개 뽑기 → 자르기 → 잇기 → 소리 — 컷 수를 꼭 적는다). 그러면 앱이 본부장님께 시작 카드 한 장을 띄운다. ✅ 를 누르시기 전에는 아무 도구도 돌지 않으니 답을 한 줄로 끝낸다. ✅ 뒤에는 앱이 알려 준다. "
        "② comfy_image 로 컷마다 쓸 첫 그림을 먼저 그린다(영상이 도는 동안에는 그림이 오래 기다린다). "
        "③ comfy_video 를 컷마다 한 번씩 부른다 — image 에 그 컷의 그림 파일 이름, seconds 에 컷 길이(최대 10초, 다 더해 부탁하신 길이가 되게). 앞 컷의 끝에서 이어 갈 컷은 앞 컷이 나온 뒤 image 에 그 영상 파일 이름을 적으면 앱이 마지막 장면을 떠서 쓴다. "
        "④ 컷이 다 나오면 media_edit 의 video_trim(start,end) · video_concat(inputs 에 파일 이름을 차례대로) · audio_loudnorm. 업스케일은 부탁하셨거나 단계에 적혀 있을 때만 comfy_video 의 video 에 이은 파일 이름과 finish=true. "
        "⑤ 결과가 하나로 나오면 task_done. 이 일의 컷과 편집은 부르면 바로 시작하고, 끝나면 앱이 실제 결과와 파일 이름을 알려 준다. 기다리지 말고 답을 한 줄로 끝낸다. "
        "파일 이름은 앱이 알려 준 것만 쓴다. 나오지 않은 것을 나왔다고 말하지 않는다.")
SHORT = "[여러 컷 영상] 컷 여러 개를 이어 영상 하나로 드리는 부탁이다. task_steps 로 목표와 단계(컷 수)를 적고 한 줄로 답한다. 앱이 시작 카드를 띄운다."      # 말씀이 길어 자리가 없을 때의 첫 답
TOOLS = [
    {"type": "function", "function": {"name": "task_steps", "description": "여러 컷 영상 일의 목표와 단계를 적는다. 단계가 넘어가면 current 로 다시 부른다. 실행되는 것은 없다.", "parameters": {"type": "object", "properties": {
        "goal": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}, "description": "쉬운 한국어 3~8개"}, "current": {"type": "integer", "description": "지금 단계 번호(1부터)"}}, "required": ["goal", "steps"]}}},
    {"type": "function", "function": {"name": "task_done", "description": "이어 붙인 영상 하나가 실제로 나왔을 때만 부른다. 앱이 그 파일을 열어 보고 맞을 때만 완료로 적는다.", "parameters": {"type": "object", "properties": {
        "summary": {"type": "string", "description": "무엇을 만들었는지 한 줄"}}, "required": ["summary"]}}},
    {"type": "function", "function": {"name": "task_stuck", "description": "다시 뽑거나 그 컷을 빼는 길까지 해 봐도 안 될 때만. why = 까닭, need = 여쭐 것 하나.", "parameters": {"type": "object", "properties": {
        "why": {"type": "string"}, "need": {"type": "string"}, "button": {"type": "string"}}, "required": ["why", "need"]}}},
]


def steps_mean_cuts(text: str, steps: list) -> bool:
    """두뇌가 연 단계가 여러 컷 일인가: 컷 단계가 둘 넘고 잇는 단계가 있고, 말씀에도 근거가 있을 때만(두뇌 혼자 늘린 컷은 아니다)."""
    return words.grounds(text) and steps_are_cuts(steps)


def steps_are_cuts(steps: list) -> bool:
    ss = [str(s) for s in steps or []]
    return any(_STEP_JOIN_RX.search(s) for s in ss) and (sum(1 for s in ss if _STEP_CUT_RX.search(s)) >= 2 or any(_STEP_MANY_RX.search(s) for s in ss))


def steps_n(steps: list) -> int:
    """단계에 적힌 컷 수(모르면 0)."""
    ss = [str(s) for s in steps or []]
    ns = [words.split_n(s) for s in ss if _STEP_MANY_RX.search(s)]
    return max([n for n in ns if n > 1] + [0]) or (k if (k := sum(1 for s in ss if _STEP_CUT_RX.search(s))) > 1 else 0)


def clock(v) -> str:
    return (f"{int(v // 60)}분" + (f" {v % 60:g}초" if v % 60 else "")) if v >= 60 else f"{v:g}초"


class Cuts:
    def __init__(self, app, now, editor):
        self.app, self.now, self.make_editor = app, now, editor
        self.lock = threading.RLock()
        self.cur: dict = {}            # 대화 번호 → (지금 이 일로 답하는 중인 일 번호, 그 답의 멈춤 손잡이)
        self.blocked: set = set()      # 카드가 떠 있어 영상을 막은 답(그 답의 「만들고 있습니다」 를 바로잡으려고)
        self.edit: dict = {}           # 카드 값을 고치신 말씀에 답하는 중: 대화 번호 → (일 번호, 그 답의 멈춤 손잡이, 고치기 전 카드의 값). 새 카드는 그 답 끝에 뜬다
        self.said_stop: set = set()    # 「멈춰」 로 방금 멈춘 대화
        self._seen: dict = {}          # 파일 이름 → 재어 본 값
        with app.db.lock:
            app.db.conn.execute("CREATE TABLE IF NOT EXISTS cuts (task_id INTEGER PRIMARY KEY, conv_id INTEGER NOT NULL, text TEXT NOT NULL, user_id INTEGER NOT NULL, device_id INTEGER, "
                                "think INTEGER NOT NULL DEFAULT 0, t0 INTEGER NOT NULL, told TEXT NOT NULL DEFAULT '[]', asked INTEGER NOT NULL DEFAULT 0, permit TEXT NOT NULL DEFAULT '', spec TEXT NOT NULL DEFAULT '{}')")
            have = {r[1] for r in app.db.conn.execute("PRAGMA table_info(cuts)")}
            for k, v in (("permit", "''"), ("spec", "'{}'"), ("pics", "'[]'"), ("over", "'{}'")):      # permit: '' 아직 · 'ok' ✅ 받음(그 일에만)
                if k not in have:
                    app.db.conn.execute(f"ALTER TABLE cuts ADD COLUMN {k} TEXT NOT NULL DEFAULT {v}")
            app.db.conn.commit()

    # ---------------- 설정·읽기 ----------------
    def cap(self, k: str, d: float) -> float:
        try:
            return max(1.0, float((self.app.cfg.get("video") or {}).get(k, d)))
        except (TypeError, ValueError):
            return d

    @property
    def fixed_cuts(self) -> int:
        """설정 video.max_cuts 에 숫자를 적어 두셨을 때만 그 수(0 = 상한 없음)."""
        return int(self.cap("max_cuts", 0)) if (self.app.cfg.get("video") or {}).get("max_cuts") else 0

    def enough(self, tid) -> int:
        """이 일에서 뽑을 컷 수 — 넘게 부르면 되풀이로 본다."""
        return self.fixed_cuts or max(FREE_CUTS, int((self.spec(tid) if tid and self.job(tid) else {}).get("n") or 0))

    def job(self, tid):
        r = self.app.db.one("SELECT * FROM cuts WHERE task_id=?", (int(tid or 0),))
        return dict(r) if r else None

    def here(self, cid):
        """이 대화가 지금 이 일로 답하는 중이면 그 일 번호."""
        return (self.cur.get(int(cid)) or (None,))[0] if cid else None

    def enter(self, cid, tid):
        """지금 도는 답이 이 일의 답이다. 그 답의 멈춤 손잡이를 같이 적어, 늦게 정리되는 앞 답이 뒤 답의 자리를 지우거나 멈추지 않게 한다."""
        self.cur[int(cid)] = (tid, (self.app.active.get(int(cid)) or {}).get("stop"))

    def holds(self, cid, stop) -> bool:
        """이 일의 자리가 아직 그 답의 것인가."""
        return int(cid) in self.cur and self.cur[int(cid)][1] is stop

    def need(self, cid) -> set:
        return GROUPS if self.here(cid) else set()

    def note(self, cid) -> str:
        return "\n" + NOTE + (f" 컷은 {self.fixed_cuts}개까지." if self.fixed_cuts else "") if self.here(cid) else ""

    def last(self, cid):
        r = self.app.db.one("SELECT * FROM tasks WHERE conv_id=? AND kind=? ORDER BY id DESC LIMIT 1", (int(cid), KIND))
        return dict(r) if r else None

    def cards(self, tid) -> list:
        return self.app.db.q("SELECT * FROM hand_actions WHERE task_id=? ORDER BY id", (int(tid),))

    def order(self, tid) -> tuple:
        """자리가 모자랄 때 먼저 실을 차례 — 지금 쓸 도구부터: 아직 나온 컷이 없으면 그림, 컷이 모자라거나 도는 중이면 영상, 다 나왔으면 잇기(편집)."""
        done = sum(self.is_cut(r) and r["status"] == "done" for r in self.cards(tid))
        if not done:
            return "comfy_image", "comfy_video", "media_edit"
        return ("comfy_video", "media_edit", "comfy_image") if done < int(self.spec(tid).get("n") or 1) or self.open_n(tid) else ("media_edit", "comfy_video", "comfy_image")

    def made_any(self, tid) -> bool:
        """그림이든 컷이든 하나라도 시작했나(그 뒤에는 공법 책장이 자리를 차지하지 않는다)."""
        return bool(self.pictures(tid)) or any(r["fn"] == "comfy_video" for r in self.cards(tid))

    @staticmethod
    def is_cut(r) -> bool:
        a = json.loads(r["args"] or "{}")
        return r["fn"] == "comfy_video" and not a.get("video") and not a.get("joined")

    def open_n(self, tid) -> int:
        return self.app.db.one("SELECT COUNT(*) n FROM hand_actions WHERE task_id=? AND status IN ('pending','running')", (int(tid),))["n"]

    def pictures(self, tid) -> list:
        """이 일의 답에서 그린 그림 이름(그린 차례). drew() 가 적은 것만 — 같은 대화에서 따로 부탁하신 그림은 이 일의 것이 아니다."""
        return [n for n in json.loads((self.job(tid) or {}).get("pics") or "[]") if self.app.hub.image_path(n)]

    def drew(self, cid, images):
        """이 일에서 막 그린 그림을 바로 적어 둔다."""
        tid = self.here(cid)
        if tid and images:
            old = json.loads(self.job(tid)["pics"] or "[]")
            self.app.db.x("UPDATE cuts SET pics=? WHERE task_id=?", (json.dumps(list(dict.fromkeys(old + [str(u).rsplit("/", 1)[-1] for u in images]))[-max(40, 3 * self.enough(tid)):]), tid))

    def file(self, name) -> str:
        """앱이 만든 영상 이름 → 경로(영상 폴더의 cv_ · 편집 폴더의 ed_)."""
        if ED_VIDEO_RX.match(str(name or "")):
            p = os.path.join(self.app.cfg["media_edit"]["out_dir"], name)
            return p if os.path.isfile(p) and not os.path.islink(p) else ""
        return self.app.video.path(name) or ""

    def look(self, name) -> dict:
        """영상 하나를 재 본다: 초 · 크기 · fps · 소리."""
        p = self.file(name)
        if not p:
            return {}
        if name not in self._seen:
            self._seen[name] = self.make_editor().probe(p)
        return self._seen[name]

    @staticmethod
    def is_edit_image(name) -> bool:
        return bool(ED_IMAGE_RX.match(str(name or "")))

    def step_finish(self, cid) -> bool:
        """이번 말씀으로 연 일의 단계에 업스케일이 적혀 있는가(말씀에 그 낱말이 없어도 하게)."""
        t = self.app.loop.get(self.here(cid)) if self.here(cid) else self.app.loop.active_for(cid)
        if not t or not self.here(cid) and t["started_at"] < self._asked_at(cid):
            return False
        return any(STEP_FINISH_RX.search(s) for s in json.loads(t["steps"] or "[]"))

    def _asked_at(self, cid) -> int:
        r = self.app.db.one("SELECT created_at FROM messages WHERE conv_id=? AND role='user' ORDER BY id DESC LIMIT 1", (int(cid),))
        return int(r["created_at"]) if r else 0

    def size_line(self, name) -> str:
        i = self.look(name)
        if not i.get("has_video"):
            return "파일이 깨졌습니다"
        fps = i.get("fps") or 0
        return f"{i.get('duration') or 0:.1f}초 · {i.get('width')}×{i.get('height')}" + (f" · {fps:.4g}fps" if fps else "") + (" · 소리 있음" if i.get("has_audio") else " · 소리 없음")

    # ---------------- 일 열기·닫기(답 하나의 앞뒤) ----------------
    def begin(self, cid, text, user_id, device, think, resume, specs) -> list:
        """답을 시작할 때. 이 답이 여러 컷 일이면 일을 열거나 이어 받는다. 돌려줌: 두뇌에게 먼저 보일 글(없으면 빈 목록)."""
        cid = int(cid)
        if "comfy_video" not in specs:
            return []
        if resume:                                  # 앱이 깨운 답 · 9판 카드 뒤에 이어지는 답
            t = self.last(cid)
            j = self.job(t["id"]) if t and t["status"] == "active" else None
            if j and j["user_id"] == resume["user_id"]:
                self.enter(cid, t["id"])
            return []
        t = self.last(cid)
        if t and t["status"] == "active" and self.pending(t["id"]):      # 시작 카드가 떠 있을 때
            got = self.fixes(t["id"], text)
            if got:      # 「컷 5개로 해 줘」 「20초로」 — 카드에 적힌 값을 고치신 것: 옛 카드를 닫고, 이 답 끝에 새 카드로
                j = self.job(t["id"])
                self.edit[cid] = (t["id"], self.app.active[cid].get("stop"), self.read(t["id"]))
                over = dict(json.loads(j["over"] or "{}"), **{k: v for k, v in got.items() if k in ("n", "sec", "ratio")})
                self.close_card(t["id"], "바꿔 말씀하셔서 새 카드로 다시 여쭙니다.")
                self.app.db.x("UPDATE cuts SET text=?, over=? WHERE task_id=?", ((j["text"] + FIX + text)[-4000:], json.dumps(over), t["id"]))
                self.app.loop.save(t, phase="thinking")
                return [{"role": "system", "content": f"[앱 안내(본부장님 말씀 아님)] 본부장님이 떠 있던 영상 시작 카드를 보시고 「{text[:200]}」 라고 고쳐 말씀하셨습니다. 이 답 끝에 앱이 새 카드와 바뀐 값을 붙입니다. 영상은 만들지 말고 알겠다고 한 줄로만 답하세요. 다른 부탁이 함께 있으면 그것만 하세요."}]
            return []                               # 그 밖의 말씀은 보통 답으로. 카드는 앱이 닫지 않는다(취소 · 멈춰 · 시작 · 값 고침에만 닫힌다)
        if t and t["status"] in ("blocked", "stopped", "active") and self.now() - int(t["updated_at"] or 0) < 7 * 86400 and self._goes_on(t, text):
            self.app.db.x("UPDATE cuts SET t0=?, asked=0" + (", permit=''" if t["status"] == "stopped" else "") + " WHERE task_id=?", (self.now(), t["id"]))      # 멈추신 일은 허락도 끝났다 — 새 카드로 다시 여쭙는다
            self.app.loop.save(t, status="active", phase="thinking" if not self.open_n(t["id"]) else "waiting", blocked={}, nudges=0, rounds=0, finished_at=None)
            self.enter(cid, t["id"])
            return [{"role": "system", "content": self.tell(t["id"], ["본부장님이 이 일을 이어서 하라고 하셨습니다."])}]
        if wants(text) and "media_edit" in specs:
            self.enter(cid, self._open(cid, text, user_id, device, think))
        return []

    @staticmethod
    def notices(text, specs) -> list:
        """「편집」 이 꺼져 있으면 이을 수 없으니 몇십 분 뽑기 전에 먼저 말한다."""
        off = "comfy_video" in specs and "media_edit" not in specs and wants(text)
        return [{"type": "notice", "text": "「편집」 이 꺼져 있어 컷을 이어 붙일 수 없습니다. 컷은 이어지지 않고 따로따로 나옵니다. 메인 PC 화면의 도구 설정에서 「편집」 을 켜신 뒤 다시 말씀해 주세요."}] if off else []

    def _goes_on(self, t, text) -> bool:
        s = str(text or "").strip()
        say = str(((json.loads(t["blocked"] or "{}")).get("button") or {}).get("say") or "")
        if t["status"] == "active":                 # 도는 중에 「두 번째 컷은 밝게」
            return bool(re.search(r"컷|장면|이어\s*붙", s)) and not wants(s)
        newest = self.app.db.one("SELECT id FROM tasks WHERE conv_id=? ORDER BY id DESC LIMIT 1", (t["conv_id"],))["id"]
        return newest == t["id"] and (bool(say) and s == say or bool(words.GO_RX.match(s)))

    def _open(self, cid, text, user_id, device, think) -> int:
        n, goal = self.now(), re.sub(r"\s+", " ", text).strip()[:160]
        tid = self.app.db.x("INSERT INTO tasks(conv_id,goal,steps,status,phase,kind,started_at,updated_at) VALUES(?,?,'[]','active','thinking',?,?,?)", (cid, goal, KIND, n, n))
        self.app.db.x("INSERT INTO cuts(task_id,conv_id,text,user_id,device_id,think,t0) VALUES(?,?,?,?,?,?,?)", (tid, cid, text[:4000], user_id, device, int(bool(think)), n))
        self.app.db.x("UPDATE tasks SET say_id=? WHERE id=?", (user_id, tid))
        self.app.log("cuts_open", task=tid)
        return tid

    def took(self, cid, task, device, think):
        """두뇌가 방금 연 일이 여러 컷 일인가."""
        if task.get("kind") or self.here(cid) or self.waiting(cid):
            return
        u = self.app.db.one("SELECT id, content FROM messages WHERE conv_id=? AND role='user' ORDER BY id DESC LIMIT 1", (cid,))
        if u and steps_mean_cuts(u["content"], json.loads(task["steps"] or "[]")) and self.app.hub.enabled("comfy_video") and self.app.hub.enabled("media_edit"):
            self.app.db.x("UPDATE tasks SET kind=? WHERE id=?", (KIND, task["id"]))
            self.app.db.x("INSERT OR REPLACE INTO cuts(task_id,conv_id,text,user_id,device_id,think,t0) VALUES(?,?,?,?,?,?,?)",
                          (task["id"], cid, u["content"][:4000], u["id"], device, int(bool(think)), self.now()))
            task["kind"] = KIND
            self.enter(int(cid), task["id"])
            self.app.log("cuts_open", task=task["id"], by_steps=1)

    def no_steps(self, cid, steps) -> bool:
        """카드가 떠 있는 대화의 다른 답에서 두뇌가 그 영상의 단계를 또 적나(따로 열면 일이 둘이 된다)."""
        if self.here(cid) or not self.waiting(cid):
            return False
        return steps_are_cuts(steps)

    def going(self, cid, said) -> bool:
        """이 답 뒤에도 앱이 이어 갈 일인가. 카드·단계가 하나도 없고 두뇌가 되물은 답이면 아니다."""
        tid = self.here(cid)
        t = self.app.loop.get(tid) if tid else None
        return bool(t) and bool(t["status"] != "active" or t["rounds"] or t["steps"] != "[]" or self.cards(tid) or self.pictures(tid) or stall_watch.promised(said) or not words.ASKING_RX.search(said))

    def leave(self, cid, stop, said=None):
        """답이 끝났다. (고친 카드를 못 띄우고 끝난 답이면 일꾼이 띄운다.) said 를 주면 고리를 돌리기 바로 앞 — 이어 갈 것이 없는 답이면 일을 열지 않은 것으로 하고, 있으면 그대로 둔다."""
        if said is None:
            self.blocked.discard(int(cid))
        if said is None and int(cid) in self.edit and self.edit[int(cid)][1] is stop:
            self.poke(self.edit.pop(int(cid))[0])
        if not self.holds(cid, stop):
            return
        tid = self.here(cid)
        if said is not None and tid and not self.going(cid, said):
            self.app.db.x("DELETE FROM tasks WHERE id=?", (tid,))
            self.app.db.x("DELETE FROM cuts WHERE task_id=?", (tid,))
        elif said is not None:
            return
        self.cur.pop(int(cid), None)

    # ---------------- 사용자 말씀으로 멈추기 ----------------
    def hear_stop(self, cid, text):
        """답이 도는 중이어도 「멈춰」 는 바로 듣는다."""
        t = self.last(cid) if cid and words.stops(text) else None
        if t and t["status"] == "active":
            self.stop(t["id"])
            self.said_stop.add(int(cid))

    def said(self, cid, text, uid=None) -> dict | None:
        """두뇌에게 묻지 않고 앱이 답할 말씀: 방금 멈춤 · 앞 일이 도는 중에 하신 새 여러 컷 부탁."""
        just = int(cid) in self.said_stop
        self.said_stop.discard(int(cid))
        if just and words.stops(text):
            t = self.last(cid)
            n = sum(1 for r in self.cards(t["id"]) if self.is_cut(r) and r["status"] == "done") if t else 0
            return {"text": self.stop_line(n), "chips": []}
        t = self.last(cid)
        if self.waiting(cid):
            if words.OK_RX.match(words.own(text)) and (words.GO_WORD_RX.search(text) or self.just_asked(cid)):      # 말로 하신 허락은 ✅ 로 치지 않는다
                return {"text": PRESS_SAY, "chips": []}
            if wants(text) and not self.fixes(t["id"], text) and words.same_thing(text, self.job(t["id"])["text"]):
                return {"text": PRESS_SAY, "chips": []}
            if wants(text) and not self.fixes(t["id"], text):
                return {"text": OTHER_SAY, "chips": []}
        if t and t["status"] == "active" and not self.pending(t["id"]) and wants(text):
            if words.same_thing(text, self.job(t["id"])["text"]) and re.sub(r"\s+", " ", text).strip() == re.sub(r"\s+", " ", self.job(t["id"])["text"].split(FIX)[0]).strip():
                return {"text": "그 영상은 지금 만드는 중입니다. 나오면 바로 보여 드리겠습니다.", "chips": []}
            think, device = self.app.nocards.asker.get(int(cid)) or (False, None)
            n = self.app.says.add_film(cid, text, think, device, uid)      # 결정 40 E9: 거절하지 않고 줄 세운다
            return {"text": (f"앞 영상 다음 {n}번째로 줄 세웠습니다. " if n > 1 else "앞 영상 다음 차례로 줄 세웠습니다. ") + "앞 영상이 끝나면 다시 말씀하지 않으셔도 이어서 만듭니다." if n else "줄 선 말씀이 너무 많아 더 세우지 못했습니다. 입력칸 위 목록에서 하나를 지우신 뒤 다시 말씀해 주세요.", "chips": []}
        return None

    @staticmethod
    def stop_line(n) -> str:
        return "멈췄습니다. 뽑던 컷과 남은 단계를 모두 멈췄습니다." + (f" 이미 나온 컷 {n}개는 그대로 있습니다." if n else "") + " 이어 하시려면 「이어서 해 줘」 라고 말씀해 주세요."

    def stop(self, tid, say=False):
        """멈춤 하나에 전부: 일 · 도는 컷 · 기다리는 카드 · 두뇌에게 묻던 답."""
        app = self.app
        t = app.loop.get(tid)
        if not t:
            return
        n = self.now()
        with self.lock:
            # 이 멈춤이 닫는 카드는 지금 있는 것까지. 표시를 남겨, 늦게 끝난 컷이 「이어서」 하신 뒤의 새 카드·새 답을 또 멈추지 않게 한다
            t, old = app.loop.get(tid), self.cards(tid)
            for r in old:
                app.db.x("UPDATE hand_actions SET plan=json_set(plan,'$.cuts_stopped',1) WHERE id=?", (r["id"],))
            first = t["status"] == "active"
            if t["status"] in ("active", "blocked"):
                app.db.x("UPDATE tasks SET status='stopped', phase='', updated_at=?, finished_at=? WHERE id=?", (n, n, tid))
                app.db.x("UPDATE cuts SET permit='' WHERE task_id=?", (tid,))      # 멈춤 = 허락도 끝
        for r in old:
            if r["status"] == "pending":
                app.db.x("UPDATE hand_actions SET status='canceled', result='일을 멈춰 닫았습니다. 아무것도 하지 않았습니다.', finished_at=? WHERE id=? AND status='pending'", (n, r["id"]))
                app.v5_release(json.loads(r["plan"] or "{}"))
            elif r["status"] == "running":
                ev = app.hands_running.get(r["id"])
                if ev is not None:
                    ev.set()
        if self.here(t["conv_id"]) == tid:
            a = app.active.get(t["conv_id"]) or {}
            if a.get("stop") is not None:
                a["stop"].set()
            c = app.loop.conns.get(t["conv_id"])
            for s in (a.get("sock"), c.sock if c is not None else None):
                try:
                    if s is not None:
                        s.shutdown(2)
                except OSError:
                    pass
        if first:
            app.log("cuts_stop", task=tid)
            if say:
                app.loop.post(t["conv_id"], self.stop_line(sum(1 for r in self.cards(tid) if self.is_cut(r) and r["status"] == "done")), [])

    # ---------------- 카드 ----------------
    def refuse(self, cid, run: dict) -> str:
        """이 카드를 띄우면 안 되는 까닭(없으면 빈 글): 이미 있는 똑같은 컷·업스케일 · 한 일의 상한."""
        rs = [(r, json.loads(r["args"] or "{}")) for r in self.cards(self.here(cid)) if r["fn"] == "comfy_video"]
        up = "video" in run
        keys = ("mode", "ratio", "seconds", "prompt")
        pic = lambda a: a.get("scene_of") or a.get("image") or ""      # noqa: E731
        same = lambda a: (a.get("src") or a.get("video")) == (run.get("src") or run["video"]) if up else pic(a) == pic(run) and all((a.get(k) or "") == (run.get(k) or "") for k in keys)      # noqa: E731
        live = [(r, a) for r, a in rs if r["status"] in ("done", "running", "pending") and not a.get("joined") and bool(a.get("video")) == up]
        for r, a in live:
            if same(a):
                made = [v["name"] for v in json.loads(r["result_json"] or "{}").get("videos") or []]
                return f"똑같은 {'업스케일' if up else '컷'}이 카드 {r['id']} 에 이미 있어 새로 하지 않았습니다" + (f"(파일 {made[0]})" if made else "(아직 끝나지 않음)") + ". 다음 걸음으로 넘어가세요."
        if any(r["status"] == "pending" for r, _a in live):
            return "앞 카드의 ✅ 를 기다리는 중이라 더 띄우지 않았습니다. 답을 짧게 끝내세요."
        n = self.enough(self.here(cid))
        if len(live) >= n + up or len(rs) >= n * 2:
            return f"이 일의 컷 {n}개를 다 불렀습니다. 지금까지 나온 컷으로 이어 붙이세요."
        return ""

    # ---------------- 시작 카드(결정 24): 이 일의 문은 이 ✅ 하나 ----------------
    words = words

    def is_job(self, tid) -> bool:
        return bool(tid and self.job(tid))

    def pending(self, tid):
        """떠 있는 시작 카드 번호(없으면 0)."""
        r = self.app.db.one("SELECT id FROM hand_actions WHERE task_id=? AND fn=? AND status='pending' ORDER BY id DESC LIMIT 1", (int(tid), PERMIT))
        return r["id"] if r else 0

    def just_asked(self, cid) -> bool:
        """바로 앞 답이 그 시작 카드를 띄우거나 그 카드를 말한 답인가 — 그때의 「응」 은 카드에 하신 말씀이다."""
        r = self.app.db.one("SELECT content, tools FROM messages WHERE conv_id=? AND role='assistant' ORDER BY id DESC LIMIT 1", (int(cid),))
        return bool(r and (f'"hand_id": {self.pending(self.last(cid)["id"])}' in (r["tools"] or "") or r["content"] in (PRESS_SAY, WAIT_SAY, OTHER_SAY) or CANCEL_SAY in (r["tools"] or "") or "실제 카드: " in (r["tools"] or "")))

    def waiting(self, cid) -> bool:
        """이 대화에 시작 카드가 떠 있나. 떠 있는 동안에는 이 일의 답이 아니어도 이 PC 의 영상은 뽑지 않는다."""
        t = self.last(cid) if cid else None
        return bool(t and t["status"] == "active" and (self.pending(t["id"]) or self.edit.get(int(cid), (0,))[0] == t["id"]))

    def allowed(self, tid) -> bool:
        j = self.job(tid)
        return bool(j and j["permit"] == "ok")

    def spec(self, tid) -> dict:
        return json.loads((self.job(tid) or {}).get("spec") or "{}")

    def fixes(self, tid, text) -> dict:
        """떠 있는 카드에서 바뀌는 값 {n, sec, ratio, say}(없으면 빈 것). 새로 부탁하는 꼴이면 앞 부탁과 같은 영상일 때만. 지금 값과 같거나 터무니없이 길어지면 고침이 아니다."""
        before, now_ = self.job(tid)["text"], self.spec(tid)
        got = words.fixed(text, before)
        if not got and wants(text) and words.same_thing(text, before):
            got = {"n": max(0, words.split_n(text)), "sec": words.times(text)["total"], "ratio": words.ratio(text), "say": int(bool(words.extras(text) - set(now_["must"])))}
        if got.get("more"):
            got["n"] = now_["n"] + got.pop("more")
            if got["n"] < 2:
                return {}
        sec, was = got.get("sec") or 0, now_["sec"] or 0
        if sec and (was and sec > was * 4 or abs(sec - was) > 180):      # 「시간 10분으로」 — 영상 이야기가 아닐 수 있다
            return {}
        return {k: v for k, v in got.items() if v and (k == "say" or v != now_.get(k))}

    @staticmethod
    def values(s) -> list:
        """카드 값의 짧은 말들: 컷 · 길이 · 모양 · 덧일."""
        sec = s.get("sec") or 0
        shape = {"9:16": "세로", "16:9": "가로", "1:1": "정사각", "3:4": "세로 3:4", "4:3": "가로 4:3", "21:9": "가로 21:9"}
        return [f"컷 {s['n']}개", clock(sec) if sec else "길이 정하지 않음", shape.get(s["ratio"], s["ratio"])]

    def whole(self, s) -> str:
        """지금 카드의 값 전부 한 줄."""
        return " · ".join(self.values(s) + [EXTRA_KO[o] for o in s["must"]] + [EXTRA_KO[o] + " 안 함" for o in s["no"]])

    def tail(self, cid, text, said, chips, skip=None) -> list:
        """답 끝에 앱이 붙일 칩: 카드가 실제로 어떤지 알림 한 줄(+ 고치셨으면 새 카드). 두뇌가 「바꿨습니다」 라고 해도 사실은 이 줄이 말한다. 늘 지금 값 전부를 적어, 놓친 고침이 보이게 한다."""
        cid = int(cid)
        line = lambda s, why: {"type": "notice", "text": f"실제 카드: {self.whole(s)} ({why})"}      # noqa: E731
        tid, _stop, old = self.edit.pop(cid, (0, None, None))
        if tid:
            card = self.ask(cid, tid)
            if not card:
                return []
            new = self.spec(tid)
            diff = [f"{x} → {y[2:] if y.startswith('컷 ') else y}" for x, y in zip(self.values(old), self.values(new)) if x != y]
            diff += [EXTRA_KO[o] + " 더함" for o in new["must"] if o not in old["must"]] + [EXTRA_KO[o] + (" 뺌" if o in old["must"] else " 안 함") for o in new["no"] if o not in old["no"]]
            return [line(new, " · ".join(diff) or "부탁 줄에 말씀만 더함")] + card
        if skip or self.here(cid) or not self.waiting(cid) or not (words.CARD_RX.search(words.own(text)) or words.CHANGED_SAY_RX.search(said)):
            return []
        if words.vm.asks_video(text) and any(c.get("text") == CANCEL_SAY for c in chips):      # 다른 영상을 부탁하신 답 — 「취소해 주세요」 한 줄이면 된다
            return []
        return [line(self.spec(self.last(cid)["id"]), "바뀌지 않음")]

    def ours(self, cid) -> bool:
        """지금 답이 이 일의 답이거나 카드 값을 고치신 말씀의 답인가. 막힌 부름은 이때만 센다 — 카드가 떠 있거나 컷을 뽑는 동안 시키신 다른 일을 중간에 끊지 않게."""
        return bool(self.here(cid)) or int(cid or 0) in self.edit

    def close_card(self, tid, why):
        for r in self.cards(tid):
            if r["fn"] == PERMIT and r["status"] == "pending":
                self.app.db.x("UPDATE hand_actions SET status='canceled', result=?, finished_at=? WHERE id=? AND status='pending'", (why, self.now(), r["id"]))

    def read(self, tid) -> dict:
        """카드에 적을 값: 말씀에서 읽은 것이 먼저, 컷 수는 말씀에 없으면 두뇌의 단계에서. 못 가르면 모름(0·빈 글)."""
        j, t = self.job(tid), self.app.loop.get(tid)
        steps = json.loads(t["steps"] or "[]")
        said = j["text"].split(FIX)                 # 처음 말씀과, 카드를 보고 고쳐 하신 말씀들
        n = words.split_n(said[0])
        tm, shape = words.times(said[0]), words.ratio(said[0])
        f = json.loads(j["over"] or "{}")           # 카드를 보고 고쳐 하신 값이 먼저(나중 것이 이긴다)
        n, shape = f.get("n", n), f.get("ratio", shape)
        tm = {"total": f["sec"], "each": 0.0} if f.get("sec") else tm
        sec, each, who = tm["total"], tm["each"], "말씀"
        if n < 1:
            n, who = (round(sec / each), "말씀") if sec and each else (steps_n(steps), "단계")
        if n < 1:
            n, who = min(5, max(3, round(sec / 5))) if sec else 4, "앱"
        full = min(max(1, n), self.fixed_cuts or max(1, n))
        # 덧일: must = 해 달라고 분명히 시키신 것(카드에 적고, 안 하면 빠진 것) · 두뇌의 단계에만 있는 것은 「필요하면」 으로 적고 빠져도 어긋남이 아니다
        no, must = set(), set()
        for x in said:
            no = (no | words.refused(x)) - words.extras(x)
            must = (must | words.extras(x)) - words.refused(x)
        maybe = {o for o, _k, rx in MORE_OPS if any(rx.search(x) for x in steps)} | ({"upscale"} if any(STEP_FINISH_RX.search(x) for x in steps) else set())
        maybe -= no | must
        return {"n": full, "asked_n": n, "who": who, "sec": sec, "each": each, "ratio": shape or self.shape_of(j), "ratio_said": bool(shape), "ops": list(BASE_OPS) + [o for o, _k, _rx in MORE_OPS if o in must | maybe],
                "up": "upscale" in must | maybe, "must": sorted(must), "maybe": sorted(maybe), "no": sorted(no),
                "files": self.given(j)}

    def shape_of(self, j) -> str:
        """모양을 말씀하지 않으셨을 때 앱이 정하는 것: 주신 그림이 있으면 그 모양, 없으면 세로 9:16. 카드에 적고, 그림과 컷을 모두 이 모양으로 뽑는다."""
        import video_flow
        for f in self.given(j):
            p = "" if f.startswith("video:") else self.app.video.real_image(j["conv_id"], f)
            w, h = self.app.video.size_of(p) if p else (0, 0)
            if w and h:
                return video_flow.nearest(w, h)
        return "9:16"

    def shape(self, cid, args: dict) -> dict:
        """이 일에서 그리는 그림은 카드에 적힌 모양으로."""
        want = self.spec(self.here(cid)).get("ratio") if self.here(cid) else ""
        return dict(args, aspect_ratio=want) if want and isinstance(args, dict) else args

    def cut_text(self, cid, text) -> str:
        """컷 하나를 뽑을 때 앱이 읽을 말씀: 완성본 길이는 빼고, 카드에 적힌 모양을 붙인다."""
        want = self.spec(self.here(cid)).get("ratio") or ""
        return words.cut_text(text) + (f" {want} 비율" if want and not words.ratio(text) else "")

    def given(self, j) -> list:
        """부탁하실 때 가리키신 파일: 그 말씀에 넣으신 사진·영상, 「이 그림·방금 그 사진」 이면 바로 앞 그림 한 장."""
        app = self.app
        m = app.db.one("SELECT id, images, say_id FROM messages WHERE id=?", (j["user_id"],))
        out = ["attach:" + n for n in app.msg_images(m["images"])] + ["video:" + v["n"] for v in app.msg_videos(m["images"]) if v.get("n")] if m else []
        if not out and re.search(r"(?:이|그|방금|아까|앞)\s*(?:그린\s*|뽑은\s*|보낸\s*)?(?:그림|사진|이미지|거|것)", words.own(j["text"])):
            n, _why = app.video.first_image(j["conv_id"], "last", "", [], upto=(m and m["say_id"]) or j["user_id"])      # 줄 서 있던 부탁이면 그 말씀을 하신 때의 「이 그림」
            out = [n] if n else []
        return out

    def ask(self, cid, tid=None) -> list:
        """시작 카드가 아직 없으면 한 장 띄운다. 돌려줌: 화면에 붙일 칩."""
        app, tid = self.app, tid or self.here(cid)
        t = app.loop.get(tid) if tid else None
        if not t or t["status"] != "active" or self.allowed(tid) or self.pending(tid):
            return []
        s, j = self.read(tid), self.job(tid)
        web, away = self.from_web(cid), app.engines.outside()
        n, sec = s["n"], s["sec"]
        made = sum(1 for r in self.cards(tid) if self.is_cut(r) and r["status"] == "done")      # 「이어서」 — 먼저 나온 컷은 그대로 쓴다
        more = max(0, n - made)
        work = ([f"컷 {more}개 {'더 ' if made else ''}뽑기"] if more else []) + ["이어 붙이기"] + [EXTRA_KO[o] for o in EXTRA_KO if o in s["must"]]
        one = video_speed.guess(app, "best", min(10.0, s["each"] or (sec / n if sec else 5)))
        shapes = {"9:16": "세로 9:16", "16:9": "가로 16:9", "1:1": "정사각 1:1", "3:4": "세로 3:4", "4:3": "가로 4:3", "21:9": "가로 21:9"}
        kinds = [("사진", sum(f.startswith("attach:") for f in s["files"])), ("영상", sum(f.startswith("video:") for f in s["files"])), ("앞에서 그린 그림", sum(f.startswith("cs_") for f in s["files"]))]
        mine = " · ".join((f"넣으신 {k} {c}개" if k != "앞에서 그린 그림" else f"{k} {c}장") for k, c in kinds if c)
        rows = [["부탁", " / ".join(re.sub(r"\s+", " ", x).strip() for x in j["text"].split(FIX) if x.strip())[:160]],
                ["컷", f"{n}개" + (f" — 나온 {made}개는 그대로 쓰고 {more}개만 더" if made else f"(말씀은 {s['asked_n']}개 — 설정에 {self.fixed_cuts}개까지로 적혀 있음)" if s["asked_n"] > n else "" if s["who"] == "말씀" else " — 차선우가 정함") + (" · 컷이 많아 오래 걸립니다" if n > FREE_CUTS else "")],
                ["길이", (f"{clock(sec)}" + (f"(한 컷에 10초까지라 {clock(n * 10.0)}를 넘기지 못합니다)" if sec > n * 10 else "")) if sec else "정하지 않음"],
                ["모양", shapes.get(s["ratio"], s["ratio"]) + ("" if s["ratio_said"] else " — 차선우가 정함")],
                ["걸리는 시간", f"컷 뽑는 데 약 {max(1, round(one * more / 60))}분(이 PC 에서 앞서 잰 것으로 어림)" if one and more else "컷마다 몇 분씩, 모두 몇십 분 걸릴 수 있습니다" if more else "이어 붙이기만 남아 몇 분이면 됩니다"],
                ["하는 일", " → ".join(work) + " · 필요하면 첫 그림 그리기·자르기·소리 맞추기" + "".join("·" + EXTRA_KO[o] for o in EXTRA_KO if o in s["maybe"])],
                ["넣는 것", self.plan_say(s)],
                ["쓰는 파일", (mine + "와 " if mine else "") + "이 일에서 새로 만드는 그림·영상만"],
                ["저장", "늘 새 파일로 · 원본은 그대로"], ["비용", "0원 · 이 PC 안에서" if not away else f"0원 · 그림 엔진은 {away}"]]
        rows.append(["다시 여쭐 때", "여기 없는 컷·편집·파일, 돈 드는 일" + (" · 바깥 엔진으로 보내는 그림과 컷마다" if away else ", 바깥 엔진") + (" · 웹을 읽은 대화라 편집마다" if web else "")])
        hid = app.hand_create(cid, {"fn": PERMIT, "args": {}, "danger": 0, "summary": f"컷 {n}개를 뽑아 영상 하나로 잇기", "plan": {"short_summary": "여러 컷 영상 만들기", "size_rows": rows, "ok_label": "시작"}}, False)
        app.db.x("UPDATE hand_actions SET task_id=? WHERE id=?", (tid, hid))
        app.db.x("UPDATE cuts SET spec=? WHERE task_id=?", (json.dumps(s, ensure_ascii=False), tid))
        app.loop.save(t, phase="waiting")
        app.log("cuts_ask", task=tid, n=n)
        return [{"type": "hand", "hand_id": hid}]

    def gate(self, cid, fn="") -> str:
        """✅ 전이면 두뇌에게 할 말(이 일의 답이면 아무 도구도 돌리지 않는다). ✅ 를 받은 일이면 빈 글.
        카드가 떠 있는 대화의 다른 답에서 막는 것은 이 PC 의 영상 만들기 하나뿐이다."""
        tid = self.here(cid)
        if not tid and fn == "comfy_video" and self.waiting(cid):
            self.blocked.add(int(cid))
            return "이 대화에는 앞 영상의 시작 카드가 떠 있어 영상을 뽑지 않았습니다. 본부장님께 한 줄로만 말씀드리세요: 그 영상이면 카드의 「시작」 을, 다른 영상이면 그 카드를 먼저 「취소」 해 주시라고. 다른 부탁은 그대로 하세요."
        if not tid or self.allowed(tid):
            return ""
        return "본부장님께 시작 카드 한 장을 띄웠습니다. ✅ 를 누르시기 전에는 그림도 영상도 편집도 하지 않습니다(이 부름은 돌리지 않았습니다). 시작했다고 말하지 말고, 카드를 봐 주시면 된다고 한 줄로만 말하고 답을 끝내세요. ✅ 뒤에는 앱이 알려 드립니다."

    def approve(self, row, device_id) -> bool:
        """시작 카드의 ✅ — 이 일 하나에만 듣는다."""
        db, n = self.app.db, self.now()
        with db.lock:
            cur = db.conn.execute("UPDATE hand_actions SET status='done', ok=1, seconds=0, result='시작했습니다. 이 일은 끝까지 다시 묻지 않고 갑니다.', result_json=?, decided_at=?, decided_device=?, finished_at=? WHERE id=? AND status='pending' "
                                  "AND EXISTS (SELECT 1 FROM tasks WHERE tasks.id=hand_actions.task_id AND tasks.status='active')",
                                  (json.dumps({"plain": "시작했습니다"}, ensure_ascii=False), n, device_id, n, row["id"]))
            if cur.rowcount == 1:
                db.conn.execute("UPDATE cuts SET permit='ok', t0=?, device_id=? WHERE task_id=?", (n, device_id, row["task_id"]))
            db.conn.commit()
        if cur.rowcount != 1:
            return False
        self.app.loop.save(self.app.loop.get(row["task_id"]), phase="thinking")
        self.poke(row["task_id"])
        return True

    def declined(self, row):
        """시작 카드를 닫으심: 아무것도 하지 않고 일을 접는다."""
        self.stop(row["task_id"])
        self.app.loop.post(row["conv_id"], "시작하지 않았습니다. 만든 것은 없습니다.", [])

    def from_web(self, cid) -> bool:
        return bool(self.app.web.read(cid) or self.app.db.one("SELECT outside_read v FROM conversations WHERE id=?", (int(cid),))["v"])

    def mine(self, tid) -> set:
        """이 일의 파일(실제 경로): 앱 기록에 이 일이 만든 것으로 적힌 것과 시작 카드에 적힌 것. 폴더에 있다고 되는 것이 아니다."""
        app, j, out = self.app, self.job(tid), set()
        ed = app.cfg["media_edit"]["out_dir"]
        names = []
        for r in self.cards(tid):
            a = json.loads(r["args"] or "{}")
            if r["status"] == "done":
                names += [v.get("name") for v in json.loads(r["result_json"] or "{}").get("videos") or []] + ([a["output_name"]] if a.get("output_name") else [])
                names.append(str(a.get("image") or ""))      # 앞 컷에서 뜬 장면(edit:)이나 다시 ✅ 받은 그림
        for n in names + self.pictures(tid):
            n = str(n or "")
            p = os.path.join(ed, n[5:] if n.startswith("edit:") else n) if n.startswith(("ed_", "edit:")) else app.video.path(n) or app.hub.image_path(n) or ""
            if p and os.path.isfile(p):
                out.add(os.path.realpath(p))
        for f in self.spec(tid).get("files") or []:
            k, _, n = f.rpartition(":")
            p = app.attachment_path(j["conv_id"], n) if k == "attach" else app.video_path(j["conv_id"], n) if k == "video" else app.hub.image_path(f)
            if p:
                out.add(os.path.realpath(p))
        return out

    def beyond(self, cid, run: dict) -> str:
        """시작 카드에 없던 영상 일이면 다시 여쭐 까닭(없으면 빈 글)."""
        tid = self.here(cid)
        s = self.spec(tid)
        if "video" in run:
            if not s.get("up"):
                return "업스케일은 시작 카드에 없었습니다"
            p = self.file(run.get("src") or run["video"])
            return "" if p and os.path.realpath(p) in self.mine(tid) else "이 일에서 만들지 않은 영상을 다듬습니다"
        if run.get("image"):
            p = self.app.video.real_image(cid, run["image"])
            src = self.file(run.get("scene_of") or "")      # 앞 컷의 마지막 장면이면 그 컷이 이 일의 것인가
            if not p or not {os.path.realpath(x) for x in (p, src) if x} & self.mine(tid):
                return "시작 카드에 없던 그림을 씁니다"
        live = sum(1 for r in self.cards(tid) if self.is_cut(r) and r["status"] in ("done", "running", "pending"))
        return f"시작 카드의 컷 {s.get('n')}개보다 많아집니다({live + 1}번째 컷)" if live >= int(s.get("n") or 0) else ""

    def attach(self, cid, hid):
        tid = self.here(cid)
        if tid:
            self.app.db.x("UPDATE hand_actions SET task_id=? WHERE id=?", (tid, hid))
            t = self.app.loop.get(tid)
            if t["status"] == "active":
                self.app.loop.save(t, phase="waiting")

    def still(self, cid, hid):
        """카드를 막 시작했는데 그 사이 멈추셨으면 바로 멈춘다."""
        t = self.app.loop.get(self.here(cid) or 0)
        if t and t["status"] != "active":
            ev = self.app.hands_running.get(hid)
            if ev is not None:
                ev.set()

    def not_all_out(self, cid, args) -> str:
        """컷이 아직 도는데 잇기부터 부르면 몇 컷 빠진 영상이 된다 — 다 나온 뒤에 이으라는 말(두뇌에게). 다 나왔으면 빈 글."""
        tid = self.here(cid)
        n = sum(self.is_cut(r) and r["status"] in ("running", "pending") for r in self.cards(tid)) if tid and (args or {}).get("op") == "video_concat" else 0
        return f"아직 뽑고 있는 컷이 {n}개 있어 잇기를 시작하지 않았습니다. 컷이 다 나오면 앱이 파일 이름을 모두 알려 드립니다. 그때 이으세요. 지금은 한 줄로 답을 끝내세요." if n else ""

    def card(self, cid, hid, spec, info, device) -> str:
        """이 일의 답에서 뜬 손 카드. 앱이 만든 파일만 다루는 편집이면 바로 시작하고 두뇌에게 할 말을 돌려준다. 아니면 빈 글(전처럼 ✅)."""
        if not self.here(cid):
            return ""
        self.attach(cid, hid)
        self.app.db.x("UPDATE hand_actions SET plan=json_set(plan,'$.cuts_card',1) WHERE id=?", (hid,))
        if info["fn"] == "audio_loudnorm":
            self.app.db.x("UPDATE hand_actions SET plan=json_set(plan,'$.v5.label','소리 맞추기') WHERE id=?", (hid,))
        if not self._own_edit(cid, spec, info):
            return ""
        plan = dict(info.get("plan") or {}, cuts_auto=1)
        self.app.db.x("UPDATE hand_actions SET plan=json_set(plan,'$.cuts_auto',1) WHERE id=?", (hid,))
        self.fire(hid, device)
        out = ((plan.get("v5") or {}).get("card") or {}).get("output_name") or ""
        return (f"편집을 바로 시작했습니다(카드 {hid}, 0원 · 새 파일로 · 원본 그대로). 끝나면 앱이 결과를 알려 드립니다." + (f" 나올 파일 이름은 {out} 입니다 — 다 되기 전에는 쓰지 마세요." if out else "")
                + " 다 됐다고 말하지 말고 답을 짧게 끝내세요.")

    def _own_edit(self, cid, spec, info) -> bool:
        """시작 카드의 ✅ 안에 드는 편집인가: 카드에 적힌 편집이고, 입력이 모두 이 일이 만든 파일이거나 카드에 적힌 파일일 때만. 웹을 읽은 대화면 아니다(9판 카드 그대로)."""
        tid = self.here(cid)
        if spec["group"] != "media_edit" or info.get("danger") or not self.allowed(tid) or info["fn"] not in self.spec(tid).get("ops", ()) or self.from_web(cid):
            return False
        if sum(1 for r in self.cards(tid) if r["fn"].startswith(("video_", "audio_", "image_"))) > self.enough(tid) * 3:      # 같은 편집을 끝없이 되풀이하지 않게
            return False
        a = info["args"]
        ins = [a.get(k) for k in ("input", "audio", "subtitles") if a.get(k)] + list(a.get("inputs") or [])
        mine = self.mine(tid)
        return bool(ins) and all(not os.path.islink(str(p)) and os.path.realpath(str(p)) in mine for p in ins)

    def fire(self, hid, device):
        """카드를 스스로 시작한다. 다른 손이 돌고 있으면 비는 대로."""
        def go():
            while True:
                r = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,))
                t = self.app.loop.get(r["task_id"] or 0) if r else None
                if not r or r["status"] != "pending" or not t or t["status"] != "active" or not self.allowed(t["id"]) or self.from_web(t["conv_id"]):
                    return
                if self.app.hand_start(r, device) != "busy":
                    t = self.app.loop.get(r["task_id"])
                    ev = self.app.hands_running.get(hid)
                    if t["status"] != "active" and ev is not None:
                        ev.set()
                    return
                time.sleep(0.5)
        threading.Thread(target=go, name=f"cuts-fire-{hid}", daemon=True).start()

    # ---------------- 카드가 끝난 뒤 → 두뇌 깨우기 ----------------
    def after(self, row):
        if self.app.video.closing:                  # 앱이 꺼지는 중 — 다시 켜지면 잇는다
            return
        t = self.app.loop.get(row["task_id"])
        if not t or t["status"] != "active":
            return
        if row["status"] == "stopped":              # 카드의 「중단」 = 이 일 전부 멈춤
            r = self.app.db.one("SELECT plan FROM hand_actions WHERE id=?", (row["id"],))
            if json.loads(r["plan"] or "{}").get("cuts_stopped"):      # 앞 멈춤이 이미 멈춘 컷이 이제 끝난 것 — 그 뒤에 다시 여신 일은 건드리지 않는다
                return self.poke(t["id"])
            return self.stop(t["id"], say=True)
        log = json.loads(t["log"] or "[]")
        what = self.app.db.one("SELECT summary FROM hand_actions WHERE id=?", (row["id"],))["summary"]
        what = "컷 뽑기" if self.is_cut(self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (row["id"],))) else "크게 다듬기" if row["fn"] == "comfy_video" else BASE_OPS.get(row["fn"]) or what
        log.append({"card": row["id"], "cmd": what, "step": row["fn"], "way": row["fn"] + ("" if row["status"] == "done" else ":x"), "ok": row["status"] == "done", "readonly": False,
                    "reason": "" if row["status"] == "done" else "canceled" if row["status"] == "canceled" else "err:" + self.cause(row)})
        self.app.loop.save(t, log=log[-60:])
        self.poke(t["id"])

    @staticmethod
    def cause(row) -> str:
        ls = [x.strip() for x in str(row["result"] or "").split("\n") if x.strip()]
        return (ls[0] if ls else "까닭 모름")[:160]

    def brief(self, row) -> str:
        """까닭의 첫 문장만(다음에 하실 말 안내는 뺀다)."""
        return re.split(r"(?<=[.!?])\s|「", self.cause(row))[0].strip(" .")

    def poke(self, tid):
        """이 일의 일꾼을 깨운다(일마다 하나)."""
        with self.lock:
            th = self.app.loop.threads.get(tid)
            if th and th.is_alive():
                return
            th = threading.Thread(target=self._work, args=(tid,), name=f"task-{tid}-cuts", daemon=True)
            self.app.loop.threads[tid] = th
            th.start()

    def mark(self, tid) -> tuple:
        return len(self.cards(tid)), len(self.pictures(tid))

    def _work(self, tid):
        app, lp, idle, bad, me = self.app, self.app.loop, 0, 0, threading.current_thread()
        try:
            while True:
                with self.lock:                     # 카드가 아직 돌면 물러난다 — 그 카드가 끝나면 다시 깨운다
                    t = lp.get(tid)
                    if not t or t["status"] != "active" or app.video.closing:
                        lp.threads.pop(tid, None)
                        return
                    if self.open_n(tid):
                        if t["phase"] != "waiting":
                            lp.save(t, phase="waiting")
                        lp.threads.pop(tid, None)
                        return
                if not self.allowed(tid):           # ✅ 전 — 카드가 없으면(앱이 꺼졌다 켜진 틈) 띄우고 물러난다
                    with self.lock:
                        lp.threads.pop(tid, None)
                    if self.edit.get(int(t["conv_id"]), (0,))[0] == tid:      # 고치신 말씀에 답하는 중 — 그 답 끝에 뜬다
                        return
                    chips = self.ask(t["conv_id"], tid)
                    if chips:
                        lp.post(t["conv_id"], WAIT_SAY, chips)
                    return
                if self.over(t):
                    return
                if idle >= 2:                       # 두뇌가 말로만 끝냈지만 결과는 실제로 있다 → 앱이 보고 맺는다
                    a = {}
                    if self.verify(t, a)[0]:
                        return self.close(t, a)
                if idle >= IDLE:                    # 이미 세 번 다시 물었다 — 지킴이가 또 깨우지 않는 까닭으로 멈춘다
                    return lp.block(t, "stuck", None, app_says={"why": "세 번 다시 물어도 두뇌가 다음 걸음을 정하지 못했습니다", "need": "이어서 할까요", "button": "이어서 해 줘"})
                lp.save(t, phase="thinking", rounds=t["rounds"] + 1)
                was = self.mark(tid)
                note = [] if not idle else ["앞 차례에 나아간 것이 없습니다. 말로만 답하지 말고 남은 단계의 도구를 지금 부르세요. 다 끝났으면 task_done, 도저히 안 되면 task_stuck."]
                ok = self.turn(t, note)
                if not ok:
                    bad += 1
                    if bad >= 2:
                        t = lp.get(tid)
                        return lp.block(t, "engine", None) if t["status"] == "active" else None
                    continue
                bad = 0
                idle = 0 if self.mark(tid) != was else idle + 1
        except Exception as e:  # noqa
            app.log("task_error", task=tid, err=type(e).__name__)
            t = lp.get(tid)
            if t and t["status"] == "active":
                lp.block(t, "nostep", None)
        finally:
            with self.lock:
                if lp.threads.get(tid) is me:
                    lp.threads.pop(tid, None)

    def over(self, t) -> bool:
        """더 가면 안 되는 일인가 — 까닭을 적고 멈춘다(스스로 다시 깨지 않는 까닭으로)."""
        j, cards, lp = self.job(t["id"]), self.cards(t["id"]), self.app.loop
        told = set(json.loads(j["told"] or "[]"))
        shut = [r for r in cards if r["status"] == "canceled" and r["id"] not in told and r["fn"] != PERMIT]
        ended = [r for r in cards if r["fn"] == "comfy_video" and r["status"] in ("done", "failed")]
        fresh = ended[-3:]
        if shut:
            self.app.db.x("UPDATE cuts SET told=? WHERE task_id=?", (json.dumps(sorted(told | {r["id"] for r in shut})), t["id"]))
            lp.block(t, "canceled", shut[-1])
        elif len(fresh) == 3 and all(r["status"] == "failed" and r["decided_at"] and r["decided_at"] >= j["t0"] for r in fresh):
            lp.block(t, "stuck", fresh[-1], app_says={"why": f"컷 뽑기가 {sum(r['status'] == 'failed' for r in cards if self.is_cut(r))}번 실패했습니다. " + self.brief(fresh[-1]), "need": "메인 PC 에서 게임·영상 편집처럼 무거운 프로그램을 끄신 뒤 이어서 할까요" if "메모리" in self.cause(fresh[-1]) else "메인 PC 를 한 번 다시 켜신 뒤 이어서 할까요", "button": "이어서 해 줘"})
        elif t["rounds"] >= (top := ROUNDS + 2 * (self.enough(t["id"]) - FREE_CUTS if self.enough(t["id"]) > FREE_CUTS else 0)):
            lp.block(t, "stuck", None, app_says={"why": f"두뇌에게 {top}번 물었는데도 끝나지 않아 멈췄습니다", "need": "이어서 할까요", "button": "이어서 해 줘"})
        else:
            return False
        return True

    def turn(self, t, extra) -> bool:
        """두뇌에게 다음 걸음을 묻는다 — 보통 답과 같은 길로, 화면 연결 없이. 돌려줌: 두뇌가 답했는가."""
        app, cid, tid, stop = self.app, t["conv_id"], t["id"], threading.Event()
        j = self.job(tid)
        while True:                                 # 사용자 말씀에 답하는 중이면 그 답이 먼저
            with app.active_lock:
                if cid not in app.active and hasattr(app, "headless"):
                    app.active[cid] = {"stop": stop, "conn": None, "sock": None, "t0": self.now(), "resume": True}
                    self.enter(cid, tid)             # 여기서부터는 「멈춤」 이 이 답에도 닿는다
                    break
            if (app.loop.get(tid) or {}).get("status") != "active":
                return True
            time.sleep(0.2)
        try:
            if app.loop.get(tid)["status"] != "active":      # 기다리는 사이 멈추셨다
                return True
            if self.open_n(tid):                    # 기다리는 사이 새 카드가 떴다
                return True
            top = app.db.one("SELECT MAX(id) m FROM messages WHERE conv_id=?", (cid,))["m"] or 0
            app.web.pin[cid] = j["text"]
            app.headless().answer(cid, j["text"], {}, bool(j["think"]), [], [], False, False, stop, resume={
                "cid": cid, "text": j["text"], "user_id": j["user_id"], "think": bool(j["think"]), "device": j["device_id"], "extra": [{"role": "system", "content": self.tell(tid, extra)}],
                "opened": set(), "used_groups": set(GROUPS), "remote_urls": set(), "used_by_server": {}, "same_way": {}, "round_frames": [], "start_groups": None, "bro_steps": 0,
                "files_text_in": False, "items": [], "yes": True, "hid": 0})
            return not app.db.one("SELECT 1 FROM messages WHERE conv_id=? AND id>? AND role='assistant' AND status='error' LIMIT 1", (cid, top))
        finally:
            app.web.pin.pop(cid, None)
            if self.holds(cid, stop):
                self.cur.pop(cid, None)
            with app.active_lock:
                if (app.active.get(cid) or {}).get("stop") is stop:
                    app.active.pop(cid, None)

    def tell(self, tid, extra=()) -> str:
        """두뇌에게 보이는 지금까지의 사실(전부 앱 기록·파일에서)."""
        t, j = self.app.loop.get(tid), self.job(tid)
        told, steps = set(json.loads(j["told"] or "[]")), json.loads(t["steps"] or "[]")
        cards = [r for r in self.cards(tid) if r["status"] not in ("pending", "running") and r["fn"] != PERMIT]
        sp = self.spec(tid) if self.allowed(tid) else self.read(tid)
        L = ["[여러 컷 영상 — 앱 안내(본부장님 말씀 아님). 아래는 앱이 실제 파일과 카드에서 옮긴 것]", f"부탁하신 말씀: {j['text'][:300]}"]
        if self.allowed(tid):
            L.append(f"시작 카드에 ✅ 를 받았습니다: 컷 {sp['n']}개 · 길이 " + (f"{sp['sec']:g}초" if sp["sec"] else "정하지 않음") + f" · 모양 {sp['ratio'] or '정하지 않음'} · 편집은 {', '.join(v for k, v in BASE_OPS.items() if v)}. 이 안의 일은 부르면 바로 돕니다. 컷을 더 뽑거나 다른 파일을 쓰면 카드로 다시 여쭙니다.")
        else:
            L.append(self.gate(tid and t["conv_id"]) or "시작 카드의 ✅ 를 아직 받지 않았습니다. 아무것도 만들지 않습니다.")
        if sp["sec"]:
            L.append(f"완성본 길이는 {sp['sec']:g}초 — 이을 컷들의 길이를 더해 여기에 맞춘다(넘치면 video_trim)." + (f" 컷 하나는 {sp['each']:g}초." if sp["each"] else ""))
        if steps:
            L.append("단계: " + " / ".join(f"{i}. {s}" for i, s in enumerate(steps, 1)) + f" · 지금 {t['step_idx'] + 1}번")
        pics = self.pictures(tid)
        if pics:
            L.append("그린 그림(차례대로): " + ", ".join(pics[-max(12, sp["n"]):]))
        for r in [x for i, x in enumerate(cards) if i >= len(cards) - 24 or x["status"] == "done" and self.is_cut(x)]:      # 나온 컷은 몇 개든 모두 알린다 — 빠지면 이을 수 없다
            a, rj = json.loads(r["args"] or "{}"), json.loads(r["result_json"] or "{}")
            new = "★방금 " if r["id"] not in told else ""
            if r["status"] != "done":
                L.append(f"- {new}카드 {r['id']} {'컷' if self.is_cut(r) else r['summary']} 실패: {self.cause(r)}")
            elif r["fn"] == "comfy_video":
                for v in (rj.get("videos") or [])[:1]:
                    L.append(f"- {new}카드 {r['id']} {'컷' if self.is_cut(r) else '마무리'} 나옴: {v['name']} · {self.size_line(v['name'])}" + (f" · 첫 그림 {a['image'].split(':')[-1]}" if a.get("image") else ""))
            elif a.get("output_name"):
                n = a["output_name"]
                L.append(f"- {new}카드 {r['id']} {r['summary']} 끝: {n}" + (f" · {self.size_line(n)}" if ED_VIDEO_RX.match(n) else ""))
            else:
                L.append(f"- {new}카드 {r['id']} {r['summary']} 끝")
        if any(r["status"] == "failed" for r in cards if r["id"] not in told):
            L.append("실패한 것은 한 번 다시 하거나(그림·문장을 바꿔), 그래도 안 되면 그 컷을 빼고 이어 붙이고 빠졌다고 말씀드리세요.")
        self.app.db.x("UPDATE cuts SET told=? WHERE task_id=?", (json.dumps(sorted(told | {r["id"] for r in cards})), tid))
        L += list(extra)
        L.append("남은 단계의 다음 걸음을 도구로 부르세요. 파일 이름은 위에 적힌 것만 쓰세요.")
        return "\n".join(L)

    # ---------------- 끝났는지 보기 ----------------
    def final(self, tid, start=None) -> tuple:
        """이어 붙인 뒤 이어진 마지막 결과 (카드, 파일 이름). 아직 잇지 않았으면 (None, ''). start = 이을 것이 없는 컷 하나짜리 일의 그 컷 (카드, 파일 이름)."""
        row, name = start or (None, "")
        same = {name} if name else set()             # 같은 파일의 다른 이름(멈출 때 화면에 붙인 cv_ 사본)
        for r in self.cards(tid):
            if r["status"] != "done" or start and r["id"] <= start[0]["id"]:
                continue
            a, vs = json.loads(r["args"] or "{}"), json.loads(r["result_json"] or "{}").get("videos") or []
            src, new = os.path.basename(str(a.get("input") or a.get("src") or a.get("video") or "")), ""
            if a.get("joined"):
                same |= {v["name"] for v in vs} if a["joined"] in same else set()
            elif r["fn"] == "video_concat" or r["fn"] in MAKE_OPS and src in same:
                new = str(a.get("output_name") or "")
            elif r["fn"] == "comfy_video" and src in same and vs:
                new = vs[0]["name"]
            if new:
                row, name, same = r, new, {new}
        return row, name

    def origin(self, tid) -> dict:
        """파일 이름 → 그 안에 든 컷 카드들(자르고 이은 것을 앱 기록으로 거슬러 간다)."""
        out: dict = {}
        for r in self.cards(tid):
            if r["status"] != "done":
                continue
            a, vs = json.loads(r["args"] or "{}"), json.loads(r["result_json"] or "{}").get("videos") or []
            if self.is_cut(r):
                out.update({v["name"]: {r["id"]} for v in vs})
            elif a.get("joined"):                    # 멈출 때 화면에 붙인 사본은 그 파일 그대로
                out.update({v["name"]: out.get(a["joined"], set()) for v in vs})
            elif r["fn"] == "comfy_video":
                got = out.get(a.get("src") or a.get("video"), set())
                out.update({v["name"]: got for v in vs})
            elif a.get("output_name"):
                ins = [a.get("input")] + list(a.get("inputs") or [])
                out[a["output_name"]] = set().union(*[out.get(os.path.basename(str(x or "")), set()) for x in ins])
        return out

    def inside(self, tid, name) -> dict:
        """완성본 파일이 실제로 거친 덧일 {일: 모든 컷에 들었나}. 이 일에서 돌린 적이 있어도 완성본에 이어지지 않았으면 세지 않는다."""
        out: dict = {}
        for r in self.cards(tid):
            if r["status"] != "done":
                continue
            a, vs = json.loads(r["args"] or "{}"), json.loads(r["result_json"] or "{}").get("videos") or []
            if a.get("joined"):
                out.update({v["name"]: out.get(a["joined"], {}) for v in vs})
            elif r["fn"] == "comfy_video":
                src = a.get("src") or a.get("video")
                got = out.get(os.path.basename(str(src or "")), {})
                out.update({v["name"]: dict(got, **({"upscale": True} if src or self.enlarged(a, v) else {})) for v in vs})
            elif a.get("output_name"):
                ins = [out.get(os.path.basename(str(x)), {}) for x in [a.get("input")] + list(a.get("inputs") or []) if x]
                got = {o: all(i.get(o) for i in ins) for o in set().union(*ins)}
                out[a["output_name"]] = dict(got, **({r["fn"]: True} if r["fn"] in TOLD_KO or r["fn"] in EXTRA_KO else {}))
        return out.get(name, {})

    @staticmethod
    def enlarged(a, v) -> bool:
        """뽑으면서 다듬기까지 된 파일인가 — 그 종류·비율이 원래 뽑는 폭보다 뚜렷이 크면(다듬으면 2배). 다듬기가 안 됐으면 원래 폭 그대로다."""
        import video_flow
        if a.get("finish") is not True:
            return False
        kind = next((m for m in video_flow.MODES.values() if m["label"] == v.get("label")), None) or video_flow.MODES.get(a.get("mode")) or video_flow.MODES["best"]
        return (v.get("w") or 0) > 1.5 * (kind["sizes"].get(a.get("ratio")) or kind["sizes"]["16:9"])[0]

    @staticmethod
    def plan_say(s) -> str:
        """시작 카드의 「넣는 것」 — 카드에 적힌 값 그대로. 음악은 시작할 때 앱이 알 수 없어 정하지 않음으로 적는다."""
        def one(o, yes, no):
            return yes if o in s["must"] else f"{TOLD_KO[o]}은 필요하면" if o in s["maybe"] else no
        return " · ".join([one("video_subtitles", "자막 넣음", "자막 없음"), one("upscale", "업스케일 함", "업스케일 안 함"), "음악·소리 파일은 정하지 않음"])

    @staticmethod
    def record(f, skip=()) -> list:
        """완성본에 들어간 것·안 들어간 것(앱 기록만). 말씀에 있었는지는 가르지 않는다."""
        have = f["inside"]
        yes = [k + ("" if have[o] else "(일부 컷에만)") for o, k in {**TOLD_KO, "video_speed": "빠르기 바꾸기", "video_resize": "크기 바꾸기"}.items() if o in have]
        no = [k for o, k in TOLD_KO.items() if o not in have and k not in skip]
        return [f"들어간 것: {', '.join(yes)}"] * bool(yes) + [f"{'그 밖에 ' if skip else ''}안 들어간 것: {', '.join(no)}"] * bool(no)

    def facts(self, tid) -> dict:
        """완성본에 대해 앱이 아는 사실: 이은 컷 수 · 실제 길이 · 빠진 것."""
        s, cuts = self.spec(tid), [r for r in self.cards(tid) if self.is_cut(r)]
        made = [r for r in cuts if r["status"] == "done"]
        row, name = self.final(tid)
        joined = bool(row)
        if not row and made:
            row = made[-1]
            name = (json.loads(row["result_json"] or "{}").get("videos") or [{}])[0].get("name") or ""
            row, name = self.final(tid, (row, name))      # 컷 하나짜리도 그 컷에 한 편집·업스케일까지 따라간다
        self._seen.pop(name, None)
        i = self.look(name) if name else {}
        used = self.origin(tid).get(name, set())
        n, sec, want = int(s.get("n") or 1), float(i.get("duration") or 0), float(s.get("sec") or 0)
        gaps = []
        left = [r for r in made if r["id"] not in used]
        bad = [r for r in cuts if r["status"] == "failed"]
        if len(used) < n:
            gaps.append(f"컷 {n - len(used)}개" + (f"(나왔지만 잇지 않은 컷 {len(left)}개)" if left else "") + (f"({self.brief(bad[-1])})" if bad and not left else ""))
        if want and (want - sec > max(0.6, want * 0.1) or sec - want > max(1.0, want * 0.1)):
            gaps.append(f"길이 {max(1, round(want - sec))}초" if sec < want else f"길이가 {max(1, round(sec - want))}초 넘침")
        # 카드에 적은 일을 앱 기록과 하나씩 견준다
        did = self.inside(tid, name)
        gaps += [{"upscale": "업스케일", "video_subtitles": "자막"}.get(o, EXTRA_KO[o]) for o in EXTRA_KO if o in s.get("must", ()) and o not in did]
        gaps += [{"upscale": "업스케일", "video_subtitles": "자막"}.get(o, EXTRA_KO[o]) + " 없이라고 하셨는데 들어감" for o in s.get("no", ()) if o in did]
        a, _, b = str(s.get("ratio") or "").partition(":")
        if b and i.get("width") and i.get("height") and abs(i["width"] / i["height"] - float(a) / float(b)) > 0.06 * float(a) / float(b) and "video_resize" not in s.get("ops", ()):
            gaps.append(f"모양이 {s['ratio']} 아님")
        return {"row": row, "name": name, "ok": bool(i.get("has_video") and sec), "joined": joined, "used": len(used), "n": n, "sec": sec, "want": want, "gaps": gaps, "inside": did, "made": len(made), "left": len(left)}

    def line(self, f) -> str:
        """완료·멈춤 줄. 두뇌의 요약은 싣지 않는다 — 앱 기록과 파일에서 잰 것만."""
        n, tail = round(f["sec"]), " · 소리 있음" if self.look(f["name"]).get("has_audio") else " · 소리 없음"
        ask = f"(부탁 {f['want']:g}초)" if f["want"] else ""
        if not f["gaps"]:
            return (f"컷 {f['used']}개를 이어 {n}초 영상으로 완성했습니다" if f["joined"] else f"컷 하나로 {n}초 영상을 완성했습니다") + ask + tail
        head = f"{f['n']}컷 중 {f['used']}컷만 이었습니다" if f["joined"] and f["used"] < f["n"] else f"컷 {f['used']}개를 이었습니다" if f["joined"] else "컷 1개뿐이고 이어 붙이지 않았습니다"
        return head + f" · {n}초" + ask + " — 빠진 것: " + ", ".join(f["gaps"])

    # ---------------- 위 띠: 두뇌가 적은 단계가 아니라 지금 실제로 도는 것 ----------------
    def count(self, tid) -> tuple:
        """(나온 컷 수, 이 일의 컷 수)."""
        cuts = [r["status"] for r in self.cards(tid) if self.is_cut(r)]
        done = cuts.count("done")
        return done, max(int(self.spec(tid).get("n") or 0), done + cuts.count("running") + cuts.count("pending"), 1)

    def place(self, cid) -> str:
        """막 띄울 컷 카드의 「2/4」."""
        rs = [r["status"] for r in self.cards(self.here(cid)) if self.is_cut(r)]
        k = sum(x in ("done", "running", "pending") for x in rs) + 1
        return f"{k}/{max(k, int(self.spec(self.here(cid)).get('n') or 0))}"

    def doing(self, t, card=None) -> str:
        """띠의 한 줄."""
        r = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (card,)) if card else None
        done, n = self.count(t["id"])
        if r and r["status"] == "running":
            if self.is_cut(r):
                live = [x["id"] for x in self.cards(t["id"]) if self.is_cut(x) and x["status"] in ("done", "running", "pending")]
                return f"컷 {n}개 중 {live.index(r['id']) + 1}개째 뽑는 중"
            return "완성본 크게 다듬는 중" if r["fn"] == "comfy_video" else DOING.get(r["fn"], r["summary"][:22])
        if not self.allowed(t["id"]):
            return "여러 컷 영상 만들기"
        return f"컷 {n}개 중 {done}개 나옴 · 다음 할 일 정하는 중" if done else "첫 그림 준비하는 중"

    def verify(self, t, a) -> tuple:
        """이제 맺어도 되나: 파일이 실제로 있고 열려야 한다. 모자란 것이 있으면 한 번은 되돌려 보내고, 그래도면 모자란 채로 맺는다(완료라고 적지 않는다)."""
        tid = t["id"]
        if self.open_n(tid):
            return False, "아직 도는 카드가 있습니다. 끝나면 앱이 알려 드립니다. 답을 짧게 끝내세요."
        f = self.facts(tid)
        if not f["made"]:
            return False, "나온 컷이 아직 하나도 없습니다."
        if not f["joined"] and f["made"] > 1:
            return False, f"컷 {f['made']}개를 아직 잇지 않았습니다. media_edit 의 video_concat 으로 이어 붙이세요."
        if not f["ok"]:
            return False, "이어 붙인 파일이 깨졌습니다. 다시 이어 붙이세요."
        if f["gaps"] and not self.job(tid)["asked"] & 4:
            self.app.db.x("UPDATE cuts SET asked=asked|4 WHERE task_id=?", (tid,))
            return False, f"아직 부탁과 다릅니다: {self.line(f)}. 채울 수 있으면 컷을 더 뽑거나 다시 이으세요. 더 할 수 없으면 task_done 을 한 번 더 부르세요(앱이 모자란 채로 적습니다)."
        a.update(check_card=f["row"]["id"], _facts=f)
        return True, ""

    def close(self, t, a):
        """일을 맺는다(finish_loop.finish 가 부른다). 부탁대로면 완료, 모자라면 무엇이 빠졌는지 적고 멈춤."""
        f, lp = a["_facts"], self.app.loop
        if f["gaps"]:
            self.show(t, f)
            return lp.block(t, "stuck", None, app_says={"why": ". ".join([self.line(f)] + self.record(f, f["gaps"])), "need": "이대로 쓰실지, 빠진 것을 채울지 알려 주세요", "button": "이어서 해 줘"})
        line = "\n".join([f"완료 — {self.line(f)}"] + self.record(f))
        lp.save(t, status="done", phase="", done_line=line, finished_at=self.now())
        lp.post(t["conv_id"], line, [{"type": "task_done", "task_id": t["id"]}])
        self.show(t, f)                             # 완성본이 맨 아래에 — 열자마자 보이게
        self.app.log("task_done", task=t["id"])

    def closed(self, t) -> str:
        """task_done 뒤 두뇌에게 할 말(여러 컷 일이 아니면 빈 글)."""
        if t.get("kind") != KIND:
            return ""
        f = self.facts(t["id"])
        return ("완료로 적었습니다" if not f["gaps"] else "모자란 것이 있어 완료로 적지 않았습니다") + f": {'. '.join([self.line(f)] + self.record(f, f['gaps']))}. 이 사실과 다른 말을 하지 말고 한 줄로 답을 끝내세요."

    def fix_say(self, cid, said):
        """이 일의 답에 「시작했습니다 · 완성됐습니다」 가 사실과 다르게 들어 있으면 그 문장을 빼고 앱이 아는 사실로 바로잡는다. 고칠 것이 없으면 None."""
        tid = self.here(cid)
        press, hit = not tid and self.waiting(cid), int(cid) in self.blocked      # 카드가 떠 있는 대화에서 하신 다른 말씀의 답
        self.blocked.discard(int(cid))
        if press:
            tid = self.last(cid)["id"]
        t = self.app.loop.get(tid) if tid else None
        if not t or t["status"] not in ("active", "blocked"):
            return None
        wait = not self.allowed(tid)
        rows = self.cards(tid)
        cuts = [r for r in rows if self.is_cut(r)]
        done, run = sum(r["status"] == "done" for r in cuts), sum(r["status"] == "running" for r in cuts)

        def wrong(x):
            if re.search(r"그림|사진", x) and not re.search(r"영상|광고|뮤비", x):
                return False
            if press and not hit and not re.search(r"영상|광고|뮤비|컷", x):      # 자료 정리·검색이 끝났다는 말은 그대로 둔다
                return False
            return bool(words.FULL_SAY_RX.search(x) or words.DONE_SAY_RX.search(x) and not re.search(r"컷\s*\d+\s*개", x)) or wait and bool(words.BEGUN_SAY_RX.search(x))
        xs = re.split(r"(?<=[.!?。…])\s+|\n+", str(said or "").strip())
        keep = [x for x in xs if x.strip() and not wrong(x)]
        if len(keep) == len([x for x in xs if x.strip()]):
            return None
        if t["status"] == "blocked":
            f = self.facts(tid)
            fact = self.line(f) + "." if f["name"] and f["ok"] else "아직 완성되지 않았습니다."
        elif wait:
            fact = PRESS_SAY if press else WAIT_SAY
        elif run:
            fact = f"아직 완성되지 않았습니다. 나온 컷 {done}개, 뽑는 중이거나 차례를 기다리는 컷 {run}개입니다."
        else:
            fact = f"아직 완성되지 않았습니다. 나온 컷은 {done}개이고 남은 단계를 이어서 합니다." if not self.final(tid)[0] else "이어 붙이기는 끝났고 남은 단계를 마저 합니다."
        self.app.log("cuts_say_fix", task=tid)
        return " ".join(keep + [fact])

    # ---------------- 컷 차례(엔진에는 하나씩 넣는다) ----------------
    def my_turn(self, row, stop, progress):
        """같은 일의 앞 컷이 끝날 때까지 기다린다. 돌려줌: 시작하면 안 되는 까닭(없으면 빈 글)."""
        tid = row["task_id"]
        t = self.app.loop.get(tid or 0)
        if not t or t["kind"] != KIND:
            return ""
        while not stop.is_set():
            if self.app.loop.get(tid)["status"] != "active":
                return "일을 멈춰 뽑지 않았습니다."
            if not self.app.db.one("SELECT 1 FROM hand_actions WHERE task_id=? AND fn='comfy_video' AND status='running' AND id<? LIMIT 1", (tid, row["id"])):
                break
            progress({"progress": 0, "total": None, "message": "앞 컷이 끝나기를 기다리는 중"})
            stop.wait(0.5)
        return ""

    def stuck_ok(self, t) -> tuple:
        if any(r["status"] == "failed" for r in self.cards(t["id"])):
            return True, ""
        j = self.job(t["id"])
        self.app.db.x("UPDATE cuts SET asked=asked|2 WHERE task_id=?", (t["id"],))
        return (True, "") if j["asked"] & 2 else (False, "아직 실패한 것이 없습니다. 남은 단계의 도구를 부르세요.")

    def show(self, t, f):
        """결과를 대화에서 바로 재생되게 — 영상 폴더에 cv_ 이름으로 두고 영상 결과 한 장을 붙인다. 모자란 채면 「완성본」 이라 하지 않는다."""
        name, label = f["name"], "완성본" if not f["gaps"] else "지금까지 만든 것"
        if not ED_VIDEO_RX.match(name) or not f["ok"]:
            return
        cv, i, n = self.app.video.adopt(name), self.look(name), self.now()
        if not cv:
            return
        v = {"name": cv, "w": i.get("width"), "h": i.get("height"), "dur": i.get("duration"), "fps": round(i.get("fps") or 0, 3), "size": os.path.getsize(self.file(name)), "label": label, "took": None}
        line = f"{label} {i.get('duration') or 0:.1f}초 영상 · {i.get('width')}×{i.get('height')}"
        hid = self.app.db.x("INSERT INTO hand_actions(conv_id,kind,fn,args,plan,summary,status,ok,result,result_json,created_at,decided_at,finished_at,seconds,task_id) VALUES(?,'action','comfy_video',?,?,?,'done',1,?,?,?,?,?,0,?)",
                            (t["conv_id"], json.dumps({"joined": name}), json.dumps({"short_summary": label, "rows": []}, ensure_ascii=False), label, line + "\n영상 폴더에 저장했습니다.",
                             json.dumps({"summary": line, "plain": line, "videos": [v]}, ensure_ascii=False), n, n, n, t["id"]))
        self.app.db.x("INSERT INTO messages(conv_id,role,content,status,created_at,tools) VALUES(?,?,?,?,?,?)", (t["conv_id"], "assistant", "", "done", n, json.dumps([{"type": "hand_result", "hand_id": hid}])))

    # ---------------- 앱을 다시 켰을 때 ----------------
    def resume(self):
        """켜질 때 한 번: 끊긴 여러 컷 일을 그 자리에서 잇는다. 멈추신 일(stopped)·까닭이 있어 멈춘 일은 건드리지 않는다."""
        for t in self.app.db.q("SELECT * FROM tasks WHERE kind=? AND status IN ('active','blocked') ORDER BY id", (KIND,)):
            t = dict(t)
            if t["status"] == "blocked":
                b = json.loads(t["blocked"] or "{}")
                if b.get("reason") or "앱이 다시 켜져" not in str(b.get("why")):
                    continue
                self.app.loop.save(t, status="active", phase="thinking", blocked={}, nudges=0, finished_at=None)
            for r in self.cards(t["id"]):
                if r["status"] == "pending" and json.loads(r["plan"] or "{}").get("cuts_auto"):
                    self.fire(r["id"], (self.job(t["id"]) or {}).get("device_id"))
            self.app.log("cuts_resume", task=t["id"])
            self.poke(t["id"])                      # 도는 컷이 있으면 일꾼은 물러나고, 그 컷이 끝나면 다시 깬다
