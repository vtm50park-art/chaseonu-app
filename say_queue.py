# -*- coding: utf-8 -*-
"""일하는 중에도 말씀 받기(㉒) — 보낸 말은 대화 기록 파일(DB)에 줄을 서고, 지금 일이 끝나면 차례로 이어 받는다.

상태: wait(차례 기다림) · now(지금 보내기 — 다음 단계 전에 끼워 넣음) · used(이번 답에 끼워 넣음, 답이 저장되면 지움) · held(앱이 껐다 켜짐 — 누르셔야 보냄)
      · film(결정 40 E9: 앞 여러 컷 영상이 끝나면 wait 로 바뀌어 이어서 만든다)
「지금 보내기」 는 두뇌에게 말을 전할 뿐 ✅ 를 대신하지 않는다(카드 승인은 카드의 단추로만).
"""
import threading
import time

MAX_WAIT = 20
MID = "[방금 들어온 본부장님 말씀 — 지금 하는 일에 바로 반영한다. 이미 반영했으면 되풀이하지 않는다. 이 말은 카드의 ✅ 를 대신하지 않는다]\n"


class SayQueue:
    def __init__(self, app):
        self.app = app
        self.quiet = None                    # 화면 없이 답을 만드는 처리기(make_handler 가 넣는다)
        self.idle: dict = {}                 # 방 번호 → 조용해진 시각
        with app.db.lock:
            c = app.db.conn
            c.execute("CREATE TABLE IF NOT EXISTS say_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id INTEGER NOT NULL, text TEXT NOT NULL, think INTEGER NOT NULL DEFAULT 0, "
                      "force_image INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'wait', device_id INTEGER, created_at INTEGER NOT NULL)")
            if "src_id" not in {r[1] for r in c.execute("PRAGMA table_info(say_queue)")}:
                c.execute("ALTER TABLE say_queue ADD COLUMN src_id INTEGER")      # 줄 세운 영상: 처음 부탁하신 말씀(넣으신 사진이 거기 있다)
            c.execute("UPDATE say_queue SET status='held' WHERE status<>'film'")      # 껐다 켠 뒤 옛 말씀을 말없이 돌리지 않는다 — 화면에 남겨 두고 누르시면 보낸다
            c.commit()

    def rows(self, cid) -> list:
        return [dict(r) for r in self.app.db.q("SELECT id, text, status, created_at FROM say_queue WHERE conv_id=? AND status IN ('wait','now','held','film') "
                                               "ORDER BY CASE status WHEN 'now' THEN 0 ELSE 1 END, id", (int(cid),))]

    def add(self, cid, text, think, force_image, device_id) -> int | None:
        if len(self.rows(cid)) >= MAX_WAIT:
            return None
        return self.app.db.x("INSERT INTO say_queue(conv_id,text,think,force_image,device_id,created_at) VALUES(?,?,?,?,?,?)",
                             (int(cid), text, int(think), int(force_image), device_id, int(time.time())))

    def add_film(self, cid, text, think, device_id, src_id=None) -> int:
        """앞 영상 다음에 만들 여러 컷 영상 부탁을 줄 세운다. 돌려줌: 몇 번째인가(0 = 자리가 없음)."""
        if len(self.rows(cid)) >= MAX_WAIT:
            return 0
        self.app.db.x("INSERT INTO say_queue(conv_id,text,think,status,device_id,created_at,src_id) VALUES(?,?,?,'film',?,?,?)", (int(cid), text, int(think or 0), device_id, int(time.time()), src_id))
        return sum(r["status"] == "film" for r in self.rows(cid))

    def films(self):
        """앞 영상이 끝난 방의 다음 영상 하나를 차례로 올린다. 멈추셨거나 막혀 선 방이면 스스로 시작하지 않고 누르시게 둔다."""
        for r in self.app.db.q("SELECT MIN(id) id, conv_id FROM say_queue WHERE status='film' GROUP BY conv_id"):
            t = self.app.cuts.last(r["conv_id"])
            if t and t["status"] == "active" or self.app.db.one("SELECT 1 FROM say_queue WHERE conv_id=? AND status IN ('wait','now')", (r["conv_id"],)):
                continue
            self._to(r["id"], ("film",), "wait" if not t or t["status"] == "done" else "held")

    def _to(self, qid, frm, to) -> bool:
        db = self.app.db
        with db.lock:
            n = db.conn.execute(f"UPDATE say_queue SET status=? WHERE id=? AND status IN ({','.join('?' * len(frm))})", (to, int(qid), *frm)).rowcount
            db.conn.commit()
        return n == 1

    def drop(self, qid) -> bool:
        db = self.app.db
        with db.lock:
            n = db.conn.execute("DELETE FROM say_queue WHERE id=? AND status IN ('wait','now','held','film')", (int(qid),)).rowcount
            db.conn.commit()
        return n == 1

    def claim(self, qid):
        """보낼 차례 → 줄에서 꺼낸다(두 화면이 같이 눌러도 한 번만)."""
        db = self.app.db
        with db.lock:
            r = db.conn.execute("SELECT * FROM say_queue WHERE id=? AND status IN ('wait','now','held')", (int(qid),)).fetchone()
            if r:
                db.conn.execute("DELETE FROM say_queue WHERE id=?", (int(qid),))
                db.conn.commit()
        return dict(r) if r else None

    def put_back(self, r):
        self.app.db.x("INSERT OR IGNORE INTO say_queue(id,conv_id,text,think,force_image,status,device_id,created_at,src_id) VALUES(?,?,?,?,?,'wait',?,?,?)",
                      (r["id"], r["conv_id"], r["text"], r["think"], r["force_image"], r["device_id"], r["created_at"], r["src_id"]))

    def press_now(self, qid) -> str:
        """「지금 보내기」 → insert(도는 일에 끼워 넣음) · send(도는 일이 없으니 바로 보냄) · gone"""
        app = self.app
        r = app.db.one("SELECT * FROM say_queue WHERE id=? AND status IN ('wait','now','held')", (int(qid),))
        if not r:
            return "gone"
        if self.can_insert(r["conv_id"]):
            return "insert" if self._to(qid, ("wait", "now", "held"), "now") else "gone"
        return "send"

    def can_insert(self, cid) -> bool:
        app = self.app
        with app.active_lock:
            a = app.active.get(cid)
            if a and not a["stop"].is_set():
                return True
        t = app.db.one("SELECT id FROM tasks WHERE conv_id=? AND status='active' ORDER BY id DESC LIMIT 1", (cid,))
        return bool(t and app.loop.alive(t["id"]))

    def take_now(self, cid) -> list:
        """도는 답이 다음 단계 전에 부른다 → 끼워 넣을 말씀들(used 로 바꿔 둠)."""
        return [r for r in self.rows(cid) if r["status"] == "now" and self._to(r["id"], ("now",), "used")]

    def settle(self, cid, rows, save: bool):
        """그 답이 끝남: save 면 사용자 말씀으로 대화에 남기고 줄에서 뺀다. 반영되지 못했으면 다시 줄로."""
        app = self.app
        for r in rows:
            if save:
                app.db.x("INSERT INTO messages(conv_id,role,content,created_at) VALUES(?,?,?,?)", (int(cid), "user", r["text"], r["created_at"]))
                app.db.x("DELETE FROM say_queue WHERE id=?", (r["id"],))
            else:
                self._to(r["id"], ("used",), "wait")

    def into_task(self, cid):
        """끝까지 하기 고리가 다음 걸음을 묻기 전 — 「지금 보내기」 말씀을 대화에 넣는다(바로 뒤의 build_context 가 읽는다)."""
        rows, late = self.take_now(cid), []
        for r in rows:
            if getattr(self.app, "paid", None):      # 결정 26: 「클링 꺼」(앱의 일부만 띄우는 곳에는 이 문이 없다)
                self.app.paid.aside(r["text"])
            u = self.app.db.one("SELECT content FROM messages WHERE conv_id=? AND role='user' AND content<>'' ORDER BY id DESC LIMIT 1", (int(cid),))
            chips = self.app.memo.hear(r["text"], "", u["content"] if u else "")
            if chips:                            # 고리가 도는 중에 하신 말씀에도 단추가 빠지지 않게
                late.append(chips)
        self.settle(cid, rows, True)
        for chips in late:
            self.app.loop.post(cid, "", chips)
        return len(rows)

    # ---------------- 차례가 오면 보내기 ----------------
    def busy(self, cid) -> bool:
        app = self.app
        with app.active_lock:
            if cid in app.active:
                return True
        t = app.db.one("SELECT id, phase FROM tasks WHERE conv_id=? AND status='active' ORDER BY id DESC LIMIT 1", (cid,))
        if t and (app.loop.alive(t["id"]) or t["phase"] == "thinking"):
            return True
        # 도는 카드(영상·모델 받기는 뒤에서 오래 도는 일이라 기다리지 않는다 — 그동안에도 대화가 된다)
        return bool(app.db.one("SELECT 1 FROM hand_actions WHERE conv_id=? AND status='running' AND fn<>'comfy_video' AND NOT (fn='comfy_setup' AND args LIKE '%download%') LIMIT 1", (cid,)))

    def next(self, cid):
        return next((r for r in self.rows(cid) if r["status"] in ("now", "wait")), None)

    def tick(self):
        """화면이 스스로 이어 보내지 않으면(닫혀 있음) 3초 뒤 앱이 차례로 보낸다."""
        self.films()
        db, t = self.app.db, time.time()
        convs = [r["conv_id"] for r in db.q("SELECT DISTINCT conv_id FROM say_queue WHERE status IN ('wait','now')")]
        self.idle = {k: v for k, v in self.idle.items() if k in convs}
        for cid in convs:
            if self.busy(cid):
                self.idle.pop(cid, None)
                continue
            if t - self.idle.setdefault(cid, t) < 3 or self.quiet is None:
                continue
            q = self.next(cid)
            if not q:
                continue
            d = db.one("SELECT d.id FROM say_queue s JOIN devices d ON d.id=s.device_id WHERE s.id=? AND d.status='approved'", (q["id"],))
            if not d or not db.one("SELECT 1 FROM conversations WHERE id=?", (cid,)):
                self._to(q["id"], ("wait", "now"), "held")
                continue
            self.idle.pop(cid, None)
            threading.Thread(target=self.quiet, args=(cid, q["id"], d["id"]), name=f"say-{q['id']}", daemon=True).start()
