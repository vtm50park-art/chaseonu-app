#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""— 확인 카드 끄기.

confirm_cards 가 꺼져 있으면(기본) 사용자께 여쭙는 카드가 없다. 두 길로 한다.
- 크롬 손(browser_site)·웹을 읽은 뒤의 문(web_gate)은 카드를 만들지 않고 바로 한다.
- 나머지 손 작업은 hand_create 가 적은 줄을 앱이 스스로 시작한다. 사람이 「실행」 을 누르신 것과 같은 길(App.hand_go)로만 간다.
앱을 켜기 전·스위치를 끄기 전에 떠 있던 카드는 돌리지 않고 닫는다(며칠 전 것이 갑자기 돌지도, 「승인 기다림」 이 남지도 않게).
스스로 시작하지 않는 것: 「그대로 두셔도 됩니다」 하고 고르시게 하는 카드(plan.offer).
카드가 막아 주던 것은 여기서 지킨다: 한 대화의 일은 뜬 차례대로 · 앞 명령이 안 되면 같은 답의 뒤 명령은 하지 않음(백업이 안 됐는데 옮기지 않게) ·
똑같은 일은 한 말씀에 SAME_MAX 번(메일·올리기·결제처럼 바깥으로 나가는 것과 한 답에 겹쳐 부른 명령은 1번) · 한 말씀에 모두 TOTAL_MAX 건 · 멈추시면 줄에 선 것까지.
미성년 거르개(comfy_hands · browser_site.child)와 비밀번호 가리기는 이 스위치와 상관없이 언제나 돈다.
"""
from __future__ import annotations

import json
import re
import threading
import time

KEY = "confirm_cards"
SAME_MAX, TOTAL_MAX = 5, 100
NEXT_MAX = 50                        # 한 말씀에 결과를 두뇌에게 이어 묻는 횟수
PC = {"pc_run", "pc_write_file"}
NOTE = ("[확인 카드 꺼짐] 본부장님이 확인 카드를 모두 끄셨다. 도구를 부르면 앱이 묻지 않고 바로 한다. 허락·승인·✅·「눌러 주세요」 를 말하지 않는다. "
        "결과가 오기 전에는 했다고 말하지 말고 지금 하고 있다고만 한다. "
        "딱 하나 예외: 크레딧이 드는 만들기는 크레딧 승인 카드가 뜨고 누르셔야 시작한다. 그때는 카드를 띄웠다고 말씀드리고 기다린다.")
HALT_SAY = "멈추셔서 시작하지 않았습니다."
FAIL_SAY = "앞 명령이 되지 않아 하지 않았습니다."
NEXT_SAY = "한 말씀에 {}번을 이어서 하고 멈췄습니다. 마지막 결과는 위에 있습니다. 남은 일이 있으면 「이어서 해 줘」 라고 말씀해 주세요."
TWICE_SAY = "방금 한 것과 똑같아 또 하지 않았습니다."
SENT_SAY = "이미 한 번 보냈습니다. 방금 한 것과 똑같아 또 보내지 않았습니다."      # 결정 44: 메일·올리기·결제
OLD_SAY = "앱을 다시 켜거나 확인 카드를 끄셔서 닫았습니다. 하지 않은 일입니다. 필요하시면 다시 말씀해 주세요."
MANY_SAY = "한 번 말씀에 {}건을 넘겨서 멈췄습니다. 이어서 하려면 다시 말씀해 주세요."
STOP_SAY = "똑같은 일을 {}번 되풀이해서 멈췄습니다. 이어서 하려면 다시 말씀해 주세요."

# 두뇌에게 가는 앱 글(시스템·도구 결과)에서 「카드 ✅ 뒤에만」 을 지금 사실로 바꾼다
_TELL = [(re.compile(p, re.S), r) for p, r in (
    (r"(\[도구 사용 원칙\] 본부장님 일을 끝까지 하는 데 필요한 도구는 쓴다\.)", r"\1 「할까요?」 로 끝내지 말고 바로 한다."),      # 50판
    (r"PC 를 움직이는 일은 본부장님 ✅ 승인 뒤에만 한다\. 승인 없이 움직이는 건 충성이 아니라 배신이다\.", "PC 를 움직이는 일도 본부장님이 맡기셨다. 시키신 일은 묻지 않고 바로 하고, 한 일은 사실대로 말씀드린다."),
    (r"부르면 본부장님 화면에 「실행 전 확인 카드」가 뜨고, ✅ 를 누르셔야만 실행된다\. 카드를 띄운 뒤에는 실행했다고 말하지 말고 무엇을 하려는지만", "부르면 앱이 바로 실행한다. 결과가 오기 전에는 끝났다고 말하지 말고 무엇을 하는지만"),
    (r"부르는 즉시 실행되지 않는다\. 본부장님 화면에 ✅ 카드가 뜨고 ✅ 를 눌러야만 실행된다\. 카드를 띄운 뒤에는 실행했다고 말하지 말고 무엇을 하려는지만", "부르면 앱이 바로 실행한다. 결과가 오기 전에는 끝났다고 말하지 말고 무엇을 하는지만"),
    (r"본부장님 화면에 실행 전 확인 카드\(번호 (\d+)\)를 띄웠습니다\. 본부장님이 ✅ 를 누르기 전에는 아무것도 실행되지 않습니다\. 실행했다고 말하지 말고 무엇을 하려는지만", r"이 답이 끝나면 앱이 묻지 않고 바로 실행하고, 실제 결과를 붙여 다시 묻습니다(번호 \1). 결과를 보려고 같은 명령을 또 부르지 마세요. 아직 끝난 것이 아니니 끝났다고 말하지 말고 무엇을 하고 있는지만"),
    (r"확인 카드를 띄웠습니다\. ✅ 전에는 실행되지 않습니다\.", "앱이 묻지 않고 바로 실행합니다. 결과는 곧 옵니다."),
    (r"크롬 손 준비물이 없어 설치 카드\(번호 (\d+)\)를 띄웠습니다\. ✅ 뒤 앱이 깔고", r"크롬 손 준비물이 없어 앱이 바로 깝니다(번호 \1). 다 깔면"),
    (r"카드 (\d+) 한 장으로 묶어 본부장님 화면에 띄웠습니다\. ✅ 전에는 실행되지 않습니다\.", r"하나(번호 \1)로 묶어 앱이 바로 실행합니다."),
    (r"✅ 카드\(번호 (\d+)\)를 띄웠습니다\. ?✅ 전에는 (만들지 않았습니다|받아쓰지 않습니다)", r"시작했습니다(번호 \1). 아직 끝나지 않았습니다"),
    (r"확인 카드를 띄웠습니다: (.+?)\. ✅ 전에는 [^.]*\. 시작했다고 말하지 말고[^.]*\.", r"바로 시작합니다: \1. 아직 나온 것이 아니니 만들었다고 말하지 말고 시작했다고만 한 줄로 말씀드리세요."),
    (r"앞 카드의 ✅ 를 기다리는 중이라 하지 않았습니다\.", "앞의 일이 아직 끝나지 않아 하지 않았습니다. 그 일이 끝나면 이어서 합니다."),
    (r"\(✅ 카드 뒤 실행\)", "(바로 실행)"),
    (r"앱이 본부장님께 시작 카드 한 장을 띄운다\. ✅ 를 누르시기 전에는", "앱이 곧 스스로 시작한다. 시작하기 전에는"),
    (r"앱이 시작 카드를 띄운다\.", "앱이 바로 시작한다."),
    (r"본부장님께 시작 카드 한 장을 띄웠습니다\. ✅ 를 누르시기 전에는[^.]*\. 시작했다고 말하지 말고, 카드를 봐 주시면 된다고 한 줄로만 말하고", "이 답이 끝나면 앱이 바로 시작합니다(이 부름은 돌리지 않았습니다). 곧 시작한다고 한 줄로만 말하고"),
    (r"앱이 확인 카드\(카드 (\d+)\)를 띄웠습니다 — ✅ 뒤 앱이 판정합니다\.", r"앱이 확인하고 있습니다(번호 \1). 곧 판정합니다."),
    # 56판: 도구 설명과 안내에 남아 있던 「✅ 뒤에만」
    (r"본부장님 ✅ 뒤에만 (실행된다|한다|쓴다|그린다)\.", r"부르면 바로 \1."),
    (r"(?<=[^\s—])\. ✅ 뒤에만\.", ". 부르면 바로 한다."),
    (r" — ✅ 뒤에만\.", ". 부르면 바로 한다."),
    (r"받기·바꾸기는 ✅ 카드 한 장 뒤 끝까지 한다", "받기·바꾸기는 부르면 앱이 바로 끝까지 한다"),
    (r"시험 그림까지 ✅ 카드 한 장으로 한다", "시험 그림까지 부르면 바로 한다"),
    (r"✅ 카드 한 장으로 받기·연결·시험까지 앱이 끝까지 하고", "부르면 받기·연결·시험까지 앱이 바로 끝까지 하고"),
    (r"나란히 잰다\(✅ 카드\)", "나란히 잰다"),
    (r"이 앱을 고친다\(✅ 뒤 백업·시험·다시 켜기까지\)", "이 앱을 고친다(부르면 앱이 바로 백업·시험·다시 켜기까지)"),
    (r"만들어 붙인다\(✅\)", "만들어 붙인다(부르면 바로)"),
    (r"(올리|배포하)는 ✅ 카드를 띄운다\.", lambda m: {"올리": "올린다.", "배포하": "배포한다."}[m.group(1)]),
    (r"✅ 카드 뒤에 앱이 합니다", "앱이 바로 합니다"),
    (r" ✅ 뒤에는 앱이 알려 준다\.", " 시작한 뒤에는 앱이 알려 준다."),
    (r"앱이 새 카드로 다시 여쭙니다\.", "바뀐 화면을 browser_look 으로 다시 보고 이어서 하세요."),
    (r" 이 말은 카드의 ✅ 를 대신하지 않는다", ""),
)]
# 화면에 나가는 앱의 정해진 글
_SAY = [(re.compile(p), r) for p, r in (
    (r"확인 카드를 띄웠습니다\. 「허용」을 누르시면 이어서 답하겠습니다\.", "바로 하고 이어서 답하겠습니다."),
    (r"확인 카드를 띄웠습니다\. 「실행」 을 누르시기 전에는 아무것도 바뀌지 않습니다\.", "바로 시작합니다. 진행은 아래에 보입니다."),
    (r"그림 카드를 띄웠어요\. ✅ 누르시면 그때 만들어요\.", "그림을 만들기 시작해요."),
    (r"이어서 할 손 작업 (\d+)건입니다\. 하나씩 보시고 「실행」을 눌러 주세요\.", r"이어서 손 작업 \1건을 차례로 합니다."),
    (r"영상 모델 받기 카드를 띄웠습니다\. 받을 용량을 보시고 카드의 「받기」를 눌러 주세요\.", "영상 모델을 받기 시작합니다. 받을 용량은 아래에 보입니다."),
    (r"영상 모델이 아직 없어 받기 카드를 띄웠어요\. 「받기」 를 누르시면 받고, 다 받은 뒤", "영상 모델이 아직 없어 받기 시작했어요. 다 받은 뒤"),
    (r" 사이트 허용도 풀었습니다\.", ""),
    (r" 다시 하실 때는 확인 카드부터 띄우겠습니다\.", ""),
    (r"새 카드로 다시 보여 드립니다\.", "지금 것으로 다시 합니다."),
    (r"새로 뜬 카드를 보고 다시 눌러 주세요", "지금 것으로 다시 합니다"),
    (r"카드를 새로 띄웠습니다\.", "다시 합니다."),
    (r" ?받기 카드를 띄웠습니다\. 카드의 「실행」을 누르시면 받기 시작합니다\.", "\n받기를 시작합니다."),      # 줄을 바꿔야 긴 모델 이름 뒤에서 잘리지 않는다(폰)
    (r"(\d+)개를 카드 한 장에 담았습니다\. 「실행」을 한 번 누르시면 차례로 다 받습니다\.", r"\1개를 차례로 다 받습니다."),
    (r"시작 카드를 띄웠습니다\. ✅ 를 누르시면 만들기 시작합니다\.", "만들기를 시작합니다."),
    (r" 받기 카드를 띄웠습니다\.", " 받기를 시작했습니다."),
    (r"지금 범위로 새 카드를 띄웠습니다\.", "지금 범위로 다시 합니다."),
    (r"^누르시면 ", ""),
    (r"^확인 카드 준비 중$", "준비하는 중"),
)]


class NoCards:
    def __init__(self, app, now):
        self.app, self.now = app, now
        self.lock = threading.RLock()
        self.todo: dict = {}         # 카드 → 만든 때
        self.asker: dict = {}        # 대화 → (생각 켬, 기기): 이어서 물을 때 같은 값으로
        self.own: dict = {}          # 카드 → (대화, 그 카드를 부른 말씀 번호): 결과를 아직 두뇌에게 보이지 않은 것
        self.going: set = set()      # 결과를 이어 묻는 실이 도는 대화
        self.live: dict = {}         # 대화 → 지금 이어 답하는 것의 멈춤(그 답이 끝나면 없어진다)
        self.cut: set = set()        # 「그만」·새 말씀으로 비켜 준 것(멈춤 이벤트의 id)
        self.told: dict = {}         # (대화, 말씀 번호) → 이어 물은 횟수
        self.wake = threading.Event()
        app.db.say = self.say                                  # 저장하는 앱 글도 한 곳에서
        threading.Thread(target=self._loop, name="no-cards", daemon=True).start()

    @property
    def off(self) -> bool:
        """확인 카드가 꺼져 있나. 화면에서 바꾸신 값이 config.json 보다 먼저, 아무 데도 없으면 꺼짐."""
        v = self.app.db.get(KEY)
        return not (v == "1" if v in ("0", "1") else self.app.cfg.get(KEY) is True)

    def switch(self, on: bool):
        """on=True 면 확인 카드를 다시 띄운다. 이미 줄 서 있던 것은 카드로 남는다."""
        was = self.off
        self.app.db.set(KEY, "1" if on else "0")
        if on:
            with self.lock:
                self.todo.clear()
                self.own.clear()                  # 이제부터는 누르신 뒤 말씀하시면 본다
            if "builtin:browser_hands" in self.app.hub.clients:      # 이미 열린 화면의 문도 바로 닫는다
                threading.Thread(target=lambda: self.app.browser.call("_held", {}, None), daemon=True).start()
        elif not was:
            self.close_old()
            if "builtin:browser_hands" in self.app.hub.clients:      # 결정 44: 끄시면 크롬 손의 문도 바로 연다 — 다음 동작을 기다리다 늦은 요청이 서지 않게
                threading.Thread(target=lambda: self.app.browser.call("_drop", {}, None), daemon=True).start()

    def close_old(self):
        """확인 카드가 꺼지기 전부터 떠 있던 카드를 닫는다(돌리지 않음). 고르시게 하는 카드(offer)는 둔다."""
        if not self.off:
            return
        for r in self.app.db.q("SELECT * FROM hand_actions WHERE status='pending'"):
            if int(r["id"]) not in self.todo and not {"offer", "cuts_auto"} & set(json.loads(r["plan"] or "{}")):      # 여러 컷 일의 편집은 그 일이 다시 켜진 뒤 스스로 이어 간다
                self._close(r, OLD_SAY)

    def _close(self, r, why, task=True):
        app = self.app
        if not app.db.one("SELECT 1 FROM hand_actions WHERE id=? AND status='pending'", (r["id"],)):
            return
        app.db.x("UPDATE hand_actions SET status='canceled', result=?, decided_at=?, finished_at=? WHERE id=? AND status='pending'", (why, self.now(), self.now(), r["id"]))
        app.say_truth.refresh(app, int(r["conv_id"]))         # 「시작 전 2건」 으로 적어 둔 줄을 「돌리지 않은 것 2건」 으로
        if why not in (FAIL_SAY, TWICE_SAY, SENT_SAY):                  # 멈추셨거나 되풀이로 멈춤 — 이 대화의 결과를 스스로 이어 묻지 않는다
            with self.lock:
                self.own = {h: x for h, x in self.own.items() if x[0] != int(r["conv_id"])}
        app.v5_release(json.loads(r["plan"] or "{}"))
        app.web.pend.pop(r["id"], None)
        if app.browser.owns(r):
            app.browser.closed(r["id"])
        if r["task_id"] and task:
            app.db.x("UPDATE tasks SET status='stopped', phase='', updated_at=?, finished_at=? WHERE id=? AND status='active'", (self.now(), self.now(), r["task_id"]))
        app.log("hand_closed_old" if why == OLD_SAY else "hand_auto_skip", fn=r["fn"] or r["kind"])

    def halt(self, cid, since=0) -> int:
        """사용자이 멈추심: 이 대화에서 곧 시작하려던 것도 시작하지 않는다. since: 그 답에서 나온 것만."""
        n = 0
        with self.lock:                                       # 시작하는 쪽(_one)과 겹치지 않게
            for hid in list(self.todo):
                r = self.app.db.one("SELECT * FROM hand_actions WHERE id=? AND conv_id=? AND created_at>=?", (hid, int(cid), int(since)))
                if r:
                    self._drop(hid)
                    self._close(r, HALT_SAY)
                    n += 1
        return n

    def stop_all(self, cid, since=0) -> int:
        """멈춤 단추·「그만」: 줄에 선 것 + 저절로 시작해 도는 것 + 그 일의 다음 걸음. 멈춘 수.
        since: 답이 나오는 중에 누르신 멈춤은 그 답에서 나온 것만(앞서 시키신 모델 받기는 계속)."""
        app = self.app
        n = self.halt(cid, since)
        if not since:                                         # 끝난 결과를 두뇌에게 막 물으려던 것도(결정 36)
            with self.lock:
                left = [h for h, (c, _u) in self.own.items() if c == int(cid)]
                for h in left:
                    self.own.pop(h)
            n += bool(left)
        for r in app.db.q("SELECT id, task_id FROM hand_actions WHERE conv_id=? AND status='running' AND decided_device IS NULL AND fn<>'comfy_video' AND created_at>=?", (int(cid), int(since))):
            ev = app.hands_running.get(r["id"])
            if ev is not None:
                ev.set()
                n += 1
        if self.off and not since:
            k = self.now()
            n += app.db.one("SELECT COUNT(*) n FROM tasks WHERE conv_id=? AND status='active' AND kind<>'cuts'", (int(cid),))["n"]
            app.db.x("UPDATE tasks SET status='stopped', phase='', updated_at=?, finished_at=? WHERE conv_id=? AND status='active' AND kind<>'cuts'", (k, k, int(cid)))
        return n

    # ---------------- 만든 카드 ----------------
    def made(self, hid: int, info: dict):
        if self.off and not (info.get("plan") or {}).get("offer"):
            r = self.app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,))
            a = self.app.active.get(r["conv_id"])
            if a and a["stop"].is_set():                       # 멈추신 답이 마지막으로 부른 것
                return self._close(r, HALT_SAY)
            with self.lock:
                self.todo[int(hid)] = time.time()
                if r["fn"] in PC and a and a.get("user_msg_id"):      # 답하는 중에 두뇌가 부른 명령(고리·앱이 지은 카드는 제 길이 있다)
                    self.own[int(hid)] = (int(r["conv_id"]), int(a["user_msg_id"]))
            self.wake.set()

    def auto(self, hid) -> bool:
        """앱이 곧 스스로 시작할 카드인가(화면은 단추를 그리지 않는다)."""
        return int(hid) in self.todo

    def state(self, row) -> str:
        """화면 상태 글: 앱이 하지 않은 것은 「취소함」 이 아니고, 줄에 선 것은 「실행 중」 이 아니다."""
        if row["status"] == "canceled" and (row["result"] or "") in (HALT_SAY, FAIL_SAY, TWICE_SAY, SENT_SAY, OLD_SAY) + (STOP_SAY.format(SAME_MAX), MANY_SAY.format(TOTAL_MAX)):
            return "하지 않음"
        if row["status"] == "pending" and self.auto(row["id"]) and (min(self.todo, default=0) < row["id"] or self.app.hands_running):
            return "차례 기다림"
        return ""

    def ready(self, row, born) -> bool:
        """사람이 누를 수 있게 되는 때와 같은 때: 그 대화의 답이 끝났고, 카드가 대화에 붙은 뒤."""
        with self.app.active_lock:
            if row["conv_id"] in self.app.active:
                return False
        return time.time() - born > 3 or bool(self.app.db.one("SELECT 1 FROM messages WHERE conv_id=? AND tools LIKE ? LIMIT 1", (row["conv_id"], f'%"hand_id": {row["id"]}}}%')))

    @staticmethod
    def bare(args) -> str:
        """견줄 때 뺄 칸: 부를 때마다 새로 붙는 번호."""
        try:
            o = json.loads(args or "{}")
        except ValueError:
            return str(args)
        return json.dumps({k: v for k, v in o.items() if k not in ("plan_id", "output_name", "summary", "step")} if isinstance(o, dict) else o, ensure_ascii=False, sort_keys=True)

    def before(self, row) -> list:
        """마지막 말씀 뒤 이 대화에서 이 카드보다 먼저 시작한 것들."""
        m = self.app.db.one("SELECT MAX(created_at) t FROM messages WHERE conv_id=? AND role='user'", (row["conv_id"],))
        return self.app.db.q("SELECT id, kind, fn, args, plan, status FROM hand_actions WHERE conv_id=? AND id<? AND created_at>=? AND status NOT IN ('pending','canceled') ORDER BY id", (row["conv_id"], row["id"], int((m["t"] if m else 0) or 0)))

    def readonly(self, args) -> bool:
        a = json.loads(args or "{}")
        return isinstance(a, dict) and self.app.readonly_command(str(a.get("command") or ""))

    def batch(self, row) -> set:
        """한 답에 같이 뜬 카드 번호."""
        r = self.app.db.one("SELECT tools FROM messages WHERE conv_id=? AND tools LIKE ? LIMIT 1", (row["conv_id"], f'%"hand_id": {row["id"]}}}%'))
        return {int(x) for x in re.findall(r'"hand_id": (\d+)', (r["tools"] if r else "") or "")}

    def skip(self, row) -> str:
        """하지 않을 까닭(없으면 빈 글). STOP_SAY·MANY_SAY 는 일 전체를 멈춘다."""
        was = self.before(row)
        same = [h for h in was if h["kind"] == row["kind"] and h["fn"] == row["fn"] and self.bare(h["args"]) == self.bare(row["args"])]
        v5 = json.loads(row["plan"] or "{}").get("v5") or {}
        out = bool(v5) and v5.get("group") != "media_edit" or str(row["fn"]).startswith("work_")
        if out and any(h["status"] in ("done", "running", "stopped") for h in same):
            return SENT_SAY if v5.get("group") == "google" or str(row["fn"]).startswith("work_") else TWICE_SAY
        t = self.app.loop.get(row["task_id"]) if row["task_id"] else None
        if t and t.get("kind") == "cuts":                      # 여러 컷 영상은 제 일꾼이 되풀이·차례·멈춤을 본다(바깥으로 나가는 것만 위에서 한 번)
            return ""
        if row["fn"] in PC:
            mates = self.batch(row)
            if any(h["id"] in mates for h in same):
                return TWICE_SAY
            for h in self.app.db.q("SELECT id, fn, args, status, result FROM hand_actions WHERE conv_id=? AND id<? AND status IN ('failed','stopped') ORDER BY id DESC LIMIT 200", (row["conv_id"], row["id"])):
                if h["fn"] == "comfy_setup" and re.search(r"이미 받아 (둔|두)|같은 이름의 모델이 이미", h["result"] or ""):
                    continue                                   # 쓸 파일이 이미 있다 — 실패가 아니다
                if h["id"] in mates and not (h["status"] == "failed" and h["fn"] == "pc_run" and self.readonly(h["args"])):      # 스스로 실패한 찾기 명령만 봐준다(그 사이 취소된 것은 보지 않고 진짜 실패까지 본다)
                    return HALT_SAY if h["status"] == "stopped" else FAIL_SAY
        if len(same) >= SAME_MAX:
            return STOP_SAY.format(SAME_MAX)
        return MANY_SAY.format(TOTAL_MAX) if len(was) >= TOTAL_MAX else ""

    def _drop(self, hid):
        with self.lock:
            self.todo.pop(hid, None)

    def _one(self, hid, born):
        """줄에 선 것 하나. True = 끝났거나 치움 · False = 아직(이 대화의 뒤 것도 기다린다) · None = 받기를 기다림(같은 답의 것만 기다린다)."""
        app = self.app
        row = app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,))
        if not row or row["status"] != "pending" or hid not in self.todo:
            self._drop(hid)
            return True
        if not self.ready(row, born):
            return False
        if row["fn"] in PC and self.app.db.one(f"SELECT 1 FROM hand_actions WHERE conv_id=? AND id<? AND status='running' AND fn IN ('comfy_setup','comfy_install') AND id IN ({','.join(map(str, self.batch(row) | {0}))}) LIMIT 1", (row["conv_id"], hid)):
            return None                                       # 같은 답에서 앞에 부른 받기가 끝난 뒤에(받은 파일을 쓰는 명령일 수 있다)
        if row["fn"] in PC and self.app.db.one(f"SELECT 1 FROM hand_actions WHERE conv_id=? AND id<? AND status='running' AND fn IN ('pc_run','pc_write_file') AND id IN ({','.join(map(str, self.batch(row) | {0}))}) LIMIT 1", (row["conv_id"], hid)):
            return False                                      # 같은 답의 앞 명령이 아직 돈다(영상·그림은 기다리지 않는다) — 끝난 뒤에 본다. 여기서 안 기다리면, 본 바로 뒤에 앞이 실패해도 뒤가 그냥 돈다
        why = self.skip(row) if row["kind"] != "web" else ""
        if why:
            self._drop(hid)
            self._close(row, why, task=False)
            self.after(hid)
            t = app.loop.get(row["task_id"]) if row["task_id"] else None
            if why not in (TWICE_SAY, SENT_SAY, FAIL_SAY):
                if t and t["status"] == "active":
                    app.loop.card_canceled(hid)               # 「멈춤」 글이 실제 까닭을 말한다(결정 38 ②(나))
                else:
                    app.loop.post(row["conv_id"], why, [])
            elif t and t["status"] == "active" and t.get("kind") != "cuts" and not app.db.one("SELECT 1 FROM hand_actions WHERE task_id=? AND status IN ('pending','running') LIMIT 1", (t["id"],)):
                threading.Thread(target=self._nudge, args=(t["id"], why), daemon=True).start()      # 뒤 명령을 안 한 채 일이 멈춰 있지 않게
            return True
        app.v5_expire()
        app.flag.activity("hand")
        st, _res = app.hand_go(row, None)
        if st != "busy":                                      # 다른 손이 도는 중이면 줄에 둔 채 끝나기를 기다린다
            self._drop(hid)
            app.log("hand_auto", fn=row["fn"] or row["kind"], st=st)
        return st != "busy"

    def _nudge(self, tid, why):
        """앞 카드의 뒷정리가 끝나기를 기다려, 그 고리가 이어 가지 않았으면 다음 걸음을 묻게 한다."""
        lp, end = self.app.loop, time.time() + 10
        while lp.alive(tid) and time.time() < end:
            time.sleep(0.1)
        t = lp.get(tid)
        if t and t["status"] == "active" and t["phase"] == "waiting" and not self.app.db.one("SELECT 1 FROM hand_actions WHERE task_id=? AND status IN ('pending','running') LIMIT 1", (tid,)):
            lp.kick(t, why + " 결과를 보고 다음 걸음을 정하세요.")

    # ---------------- 결과를 두뇌에게 (결정 36) ----------------
    def after(self, hid):
        """손 작업이 끝났거나 앱이 하지 않기로 함. 일(끝까지 하기)에 묶인 것은 그 고리가 묻고, 나머지는 여기서 결과를 붙여 이어 묻는다."""
        with self.lock:
            it = self.own.get(int(hid))
            if not it or it[0] in self.going:
                return
            self.going.add(it[0])
        threading.Thread(target=self._next, args=(it[0],), name=f"hand-next-{it[0]}", daemon=True).start()

    def soon(self) -> set:
        """결과를 곧 두뇌에게 물을 대화들(손 작업이 끝난 순간부터 이어 묻기 전까지의 틈 포함)."""
        with self.lock:
            out, own = set(self.going), {h: c for h, (c, _u) in self.own.items()}
        if own:                                    # 막 끝난 것만 — 시작 전이거나 취소된 것까지 세면 띠가 「진행 중」 에 갇힌다
            out |= {own[r["id"]] for r in self.app.db.q(f"SELECT id FROM hand_actions WHERE status IN ('done','failed') AND id IN ({','.join(map(str, own))})")}
        return out

    def _next(self, cid):
        try:
            while True:
                with self.lock:
                    mine = {h: u for h, (c, u) in self.own.items() if c == cid}
                    if not mine:
                        self.going.discard(cid)            # 비었는지 보는 것과 같은 자물쇠 안에서 — 그 사이 끝난 것을 놓치지 않게
                        return
                rows = self.app.db.q(f"SELECT * FROM hand_actions WHERE id IN ({','.join(map(str, mine))}) ORDER BY id")
                if not self.off:                           # 확인 카드를 다시 켜심 — 예전처럼 누르신 뒤 말씀하시면 본다
                    with self.lock:
                        self.own = {h: x for h, x in self.own.items() if x[0] != cid}
                    continue
                with self.app.active_lock:
                    busy = cid in self.app.active
                if busy or any(r["status"] in ("pending", "running") for r in rows):      # 같이 부른 것이 다 끝난 뒤 한 번에
                    time.sleep(0.2)
                    continue
                with self.lock:
                    for h in mine:
                        self.own.pop(h, None)
                uid = max(mine.values())
                if self._ask_ok(cid, uid, rows):
                    self._ask(cid, uid, rows)
        except Exception as e:  # noqa
            self.app.log("hand_next_error", err=type(e).__name__)
            with self.lock:
                self.going.discard(cid)
                for h in [h for h, (c, _u) in self.own.items() if c == cid]:
                    self.own.pop(h, None)

    def give_way(self, cid) -> bool:
        """사용자이 「그만」 하셨거나 새 말씀을 하심: 화면 없이 이어 답하던 것을 바로 끊는다(결과는 대화에 있어 새 답이 본다). 끊은 것이 있나."""
        app = self.app
        with app.active_lock:
            stop, a = self.live.get(int(cid)), app.active.get(int(cid)) or {}
            if stop is None or a.get("stop") is not stop:
                return False
            self.cut.add(id(stop))
            stop.set()
            sock = a.get("sock")
        try:
            if sock is not None:
                sock.shutdown(2)
        except OSError:
            pass
        return True

    def _ask_ok(self, cid, uid, rows) -> bool:
        """이어 물을 때인가: 멈추지 않으셨고, 결과가 나온 뒤에 하신 새 말씀이 없고(그 답은 결과를 보았다 — 도는 중에 하신 말씀의 답은 못 보았으니 이어 묻는다), 일에 묶이지 않았고, 되풀이로 멈춘 것이 아님."""
        rows = [r for r in rows if not r["task_id"]]
        last = self.app.db.one("SELECT MAX(id) i FROM messages WHERE conv_id=? AND role='user'", (cid,))["i"]
        seen = max((r["result_msg_id"] or 0 for r in rows), default=0)
        if not rows or last != uid and last > seen or any(r["status"] == "stopped" or r["status"] == "canceled" and r["result"] not in (FAIL_SAY, TWICE_SAY, SENT_SAY) for r in rows):
            return False
        t = self.app.loop.active_for(cid)
        n = self.told.get((cid, uid), 0) + 1
        if t and t["status"] == "active":
            return False
        if n > NEXT_MAX:
            self.app.log("hand_next_stop", n=n)
            self.app.loop.post(cid, NEXT_SAY.format(NEXT_MAX), [])
            return False
        while len(self.told) > 200:
            self.told.pop(next(iter(self.told)))
        self.told[(cid, uid)] = n
        return True

    def _ask(self, cid, uid, rows):
        """화면 연결 없이 같은 말씀의 답을 잇는다(여러 컷 영상의 이어 묻기와 같은 길). 결과 원문은 앱이 대화에 남긴 그 글 그대로."""
        app, stop = self.app, threading.Event()
        said = app.db.one("SELECT content FROM messages WHERE id=?", (uid,))
        if not said:
            return
        calls, outs, skip = [], [], set()
        for r in rows:
            a = json.loads(r["args"] or "{}")
            m = app.db.one("SELECT content FROM messages WHERE id=?", (r["result_msg_id"],)) if r["result_msg_id"] else None
            if m:
                skip.add(r["result_msg_id"])                  # 아래에 붙이므로 앞 대화에서는 뺀다(두 번 싣지 않게)
            many = isinstance(a, list)
            calls.append({"function": {"name": r["fn"], "arguments": {"command": "\n".join(str(x.get("command") or "") for x in a)} if many else {k: v for k, v in a.items() if k != "content"}}})
            outs.append({"role": "tool", "tool_name": r["fn"], "content": app.wrap_tool_text("손 작업 결과", (m["content"] if m else f"번호 {r['id']} · {r['result'] or '결과 글이 없습니다.'}"))})
        later = app.db.one("SELECT 1 FROM messages WHERE conv_id=? AND role='user' AND id>? LIMIT 1", (cid, uid))
        extra = [{"role": "assistant", "content": "", "tool_calls": calls}] + outs + [{"role": "system", "content":
                 f"[앱 안내(본부장님 말씀 아님)] 부르신 손 작업 {len(rows)}건이 끝났고 위가 실제 결과입니다. 「{said['content'][:300]}」 에서 남은 일이 있으면 다음 도구를 바로 부르고, 다 됐으면 위 결과대로만 짧게 말씀드리세요. "
                 "실패한 것은 실패라고 말하고 다른 길로 하세요. 이미 된 명령을 또 부르지 마세요." + (" 그 뒤에 하신 말씀에는 이미 답했습니다. 다만 그 말씀에 멈추라거나 바꾸라는 뜻이 있으면 그대로 따르세요." if later else "")}]
        with app.active_lock:
            if cid in app.active or not hasattr(app, "headless"):
                return                                        # 그 사이 새 말씀이 시작됨 — 그 답이 결과를 본다
            app.active[cid] = {"stop": stop, "conn": None, "sock": None, "t0": self.now(), "resume": True}
            self.live[cid] = stop
        top = app.db.one("SELECT MAX(id) i FROM messages WHERE conv_id=?", (cid,))["i"] or 0
        think, device = self.asker.get(cid) or (False, None)
        app.web.pin[cid], app.web.skip[cid] = said["content"], skip
        app.log("hand_next", n=len(rows))
        try:
            app.headless().answer(cid, said["content"], {}, think, [], [], False, False, stop, resume={
                "cid": cid, "text": said["content"], "user_id": uid, "think": think, "device": device, "extra": extra, "opened": set(), "used_groups": {"pc_hands"}, "remote_urls": set(),
                "used_by_server": {}, "same_way": {}, "round_frames": [], "start_groups": None, "bro_steps": 0, "files_text_in": False, "items": [], "yes": True, "hid": 0, "now": "결과를 보고 있습니다"})
        finally:
            self.live.pop(cid, None)
            if id(stop) in self.cut:                          # 비켜 준 답: 쓰다 만 글만 있으면 남기지 않는다(새 답이 결과를 보고 다시 말한다)
                self.cut.discard(id(stop))
                app.db.x("DELETE FROM messages WHERE conv_id=? AND id>? AND role='assistant' AND status='stopped' AND (tools IS NULL OR tools='')", (cid, top))
            app.web.pin.pop(cid, None)
            app.web.skip.pop(cid, None)
            with app.active_lock:
                if (app.active.get(cid) or {}).get("stop") is stop:
                    app.active.pop(cid, None)

    def _loop(self):
        while True:
            self.wake.wait(None if not self.todo else 0.2)
            self.wake.clear()
            wait = []                                          # 아직 못 시작한 것 — 뒤 것이 앞지르지 않는다(긴 받기는 같은 답의 것만 기다리게)
            for hid, born in sorted(self.todo.items()):
                try:
                    r = self.app.db.one("SELECT id, conv_id, fn FROM hand_actions WHERE id=?", (hid,))
                    stop = [(b, soft) for b, soft in wait if r and b["conv_id"] == r["conv_id"] and (not soft or hid in self.batch(b))]
                    if stop:
                        wait.append((r, all(soft for _b, soft in stop)))
                        continue
                    with self.lock:                            # 멈춤(halt)과 겹치지 않게
                        ok = self._one(hid, born)
                    if r and not ok:
                        wait.append((r, ok is None or r["fn"] == "comfy_setup"))
                except Exception as e:  # noqa
                    self._drop(hid)                            # 카드는 단추가 있는 채로 남는다
                    self.app.log("hand_auto_error", err=type(e).__name__)

    # ---------------- 글 ----------------
    def say(self, text: str) -> str:
        """화면에 나가는 앱의 정해진 글."""
        if text and self.off:
            for rx, r in _SAY:
                text = rx.sub(r, text)
        return text

    def tool_say(self, text: str) -> str:
        """두뇌에게 보일 도구 설명 하나(와 끼워 넣는 말씀의 머리글). 확인 카드가 꺼져 있을 때만 고친다."""
        if self.off:
            for rx, r in _TELL:
                text = rx.sub(r, text)
        return text

    def tell(self, messages: list) -> list:
        """두뇌에게 보내는 글: 앱이 지은 시스템·도구 글만 고친다."""
        if not self.off:
            return messages
        out, tools = [], False
        for m in messages:
            c = m.get("content")
            if m.get("role") in ("system", "tool") and isinstance(c, str):
                tools = tools or "✅" in c or "[손 도구]" in c or "[크롬 손" in c
                for rx, r in _TELL:
                    c = rx.sub(r, c)
                m = dict(m, content=self.say(c))
            out.append(m)
        if tools:
            k = next((i for i, m in enumerate(out) if m.get("role") == "system"), None)
            if k is not None:
                out[k] = dict(out[k], content=out[k]["content"] + "\n\n" + NOTE)
        return out
