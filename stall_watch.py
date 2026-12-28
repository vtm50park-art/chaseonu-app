# -*- coding: utf-8 -*-
"""끝까지 하기 지킴이(⑫) — 화면이 꺼져 있어도 돈다. 같은 단계에서 finish.stall_sec(기본 180초) 동안 나아가지 않은 일을 스스로 깨운다.

지키는 선: ✅ 를 기다리는 카드가 있으면 깨우지 않는다 · 사용자이 취소·멈춤 하신 일(멈춘 답의 일은 finish_loop.halt 가 닫는다), 같은 까닭으로 두 번 실패해 여쭌 일은 깨우지 않는다 ·
한 일에서 깨우기는 finish.max_wakes(기본 3)번까지 — 넘으면 멈춘 채 까닭을 보인다 · 새 일을 만들지 않는다(이미 시키신 일만) ·
앱이 다시 켜져 닫힌 웹 카드의 일은 깨우지 않는다(켜질 때 web_gate 가 그 일을 맺는다 — 「다시 하기」 로만 잇는다).
"""
import json
import re
import time

OWN = ("nostep", "engine", "restart")        # 앱·두뇌 쪽 사정으로 멈춘 것만 스스로 이어 간다
FRESH = 3600                                  # 멈춘 지 이만큼 + stall_sec 가 지난 옛 일은 깨우지 않는다

# 도구로 할 일을 「하겠습니다」 라고만 하고 끝낸 답
_PROMISE = re.compile(r"(?:확인|검색|조사|정리|실행|진행|처리|시도|비교|계속|설치|복사|이동|저장|찾아|읽어|열어|옮겨|살펴|알아|돌려|이어서?)[가-힣 ]{0,10}(?:하겠습니다|보겠습니다|할게요|볼게요|하겠어요|나가겠습니다|가겠습니다)\s*[.!~…]*$")
_NOT = re.compile(r"\?|주시면|말씀해|알려\s*주세|눌러|기다리겠|필요하시|언제든|원하시|✅|승인|나중에|다음에")
NUDGE = ("[앱 안내 — 본부장님 말씀 아님] 방금 「…하겠습니다」 라고만 하고 도구를 부르지 않았습니다. 본부장님이 이번에 부탁하신 일이 아직 남았으면 지금 그 도구를 부르세요. "
         "이미 끝났거나 부탁하신 일이 아니면 아무 도구도 부르지 마세요. 부탁받지 않은 새 일은 시작하지 않습니다.")


def promised(text: str) -> bool:
    last = next((x.strip() for x in reversed(re.split(r"(?<=[.!?…])\s+|\n+", str(text or "").strip())) if x.strip()), "")
    return bool(_PROMISE.search(last)) and not _NOT.search(last)


_ASK = re.compile(r"(?:해|줘|주세요|봐|써|줄래|주실|부탁|하자|할까|시작|계속|진행|이어서|마저|정리|확인|찾|읽|옮|열어|돌려|\?)")
_YES = re.compile(r"^(?:응|어|네|예|그래|좋아|오케이|ㅇㅋ|ㅇㅇ|ok)(?:요)?[\s,.!~]*(?:그렇게)?[\s.!~]*$", re.I)


def asked(text: str) -> bool:
    """사용자 말씀에 부탁이 들어 있는가. 「고마워 수고했어」 뒤에 두뇌가 새 일을 벌이려 해도 앱이 부추기지 않는다."""
    t = re.sub(r"(?:고마워|고맙|감사|수고|고생)[가-힣]*|잘\s*했[가-힣]*", "", str(text or "")).strip()
    return bool(_ASK.search(t) or _YES.match(t))


class StallWatch:
    def __init__(self, app):
        self.app = app
        self.seen: dict = {}                  # 카드 번호 → (진행 글, 그 글을 처음 본 시각)
        with app.db.lock:
            c = app.db.conn
            cols = {r[1] for r in c.execute("PRAGMA table_info(tasks)")}
            if "wakes" not in cols:
                c.execute("ALTER TABLE tasks ADD COLUMN wakes INTEGER NOT NULL DEFAULT 0")
            if "wake_note" not in cols:
                c.execute("ALTER TABLE tasks ADD COLUMN wake_note TEXT NOT NULL DEFAULT ''")
            c.commit()

    def cfg(self):
        f = self.app.cfg.get("finish") or {}
        try:
            return max(1.0, float(f.get("stall_sec", 180))), max(0, int(f.get("max_wakes", 3)))
        except (TypeError, ValueError):
            return 180.0, 3

    def quiet_for(self, row) -> int:
        """도는 카드가 새 소식 없이 지난 초(진행 글이 있는 카드만)."""
        if not row["progress"]:
            return 0
        k = (row["progress"], self.seen.get(row["id"], ("", 0))[1])
        if self.seen.get(row["id"], ("",))[0] != row["progress"]:
            self.seen[row["id"]] = (row["progress"], time.time())
            return 0
        return int(time.time() - k[1])

    def tick(self):
        app, now = self.app, int(time.time())
        stall, most = self.cfg()
        live = {r["id"]: r for r in app.db.q("SELECT id, progress FROM hand_actions WHERE status='running'")}
        self.seen = {k: v for k, v in self.seen.items() if k in live}
        for r in live.values():
            self.quiet_for(r)
        for t in app.db.q("SELECT * FROM tasks WHERE status IN ('active','blocked') AND updated_at<=? AND updated_at>=? ORDER BY id DESC LIMIT 20", (now - int(stall), now - FRESH - int(stall))):
            t = dict(t)
            cid = t["conv_id"]
            newest = app.db.one("SELECT id FROM tasks WHERE conv_id=? ORDER BY id DESC LIMIT 1", (cid,))
            if newest["id"] != t["id"]:
                continue
            with app.active_lock:
                if cid in app.active:
                    continue
            if app.db.one("SELECT 1 FROM hand_actions WHERE conv_id=? AND status IN ('pending','running') LIMIT 1", (cid,)):
                continue                       # ✅ 를 기다리는 중이거나 카드가 도는 중
            if t["status"] == "blocked":
                b = json.loads(t["blocked"] or "{}")
                why = str(b.get("reason") or ("restart" if "다시 켜져" in str(b.get("why")) else ""))
                if not why.startswith(OWN):
                    continue
                if app.db.one("SELECT 1 FROM messages WHERE conv_id=? AND role='user' AND created_at>? LIMIT 1", (cid, t["updated_at"])):
                    continue                   # 그 뒤에 다른 말씀을 하셨다
                spot = str(b.get("why") or "")
            else:
                spot = "다음 걸음을 묻다가 답이 끊겼습니다"
                if app.loop.alive(t["id"]):    # 두뇌가 오래 걸리는 것일 수 있다 — 엔진이 살아 있으면 세 배까지 기다린다
                    if now - t["updated_at"] < stall * 3 and app.engines.ollama_up():
                        continue
                    app.loop.cut(t["id"])      # 묻던 연결만 끊는다 → 고리가 엔진을 살펴보고 같은 차례를 다시 묻는다
                    app.loop.save(t, wakes=t["wakes"] + 1, wake_note=spot)
                    app.log("task_cut", task=t["id"])
                    continue
            if t["wakes"] >= most:
                if t["status"] == "active":
                    app.loop.block(t, "nostep", None, extra_tried=[f"앱이 {t['wakes']}번 스스로 깨워 다시 물음 — 다음 걸음이 나오지 않음"])
                continue
            self.wake(t, spot, stall)

    def wake(self, t, spot, stall):
        app = self.app
        steps = json.loads(t["steps"] or "[]")
        cur = steps[t["step_idx"]] if steps and 0 <= t["step_idx"] < len(steps) else t["goal"]
        app.loop.save(t, status="active", phase="thinking", blocked={}, nudges=0, wakes=t["wakes"] + 1, wake_note=spot[:200], finished_at=None)
        app.log("task_wake", task=t["id"], n=t["wakes"])
        app.loop.kick(t, f"{int(stall)}초 넘게 나아가지 않아 앱이 다시 깨웠습니다(이번이 {t['wakes']}번째). 멈춘 지점: 「{cur}」. 까닭: {spot}. "
                         "같은 방식을 되풀이하지 말고 다른 길로 이 단계의 다음 걸음을 도구로 부르세요. 시키신 일 밖의 새 일은 하지 않습니다.")
