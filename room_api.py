# -*- coding: utf-8 -*-
"""13판 방·메모장·줄 선 말·작업용 열쇠·백업의 화면 주소(server.py 의 Handler 에 섞는다)와, 그 일들을 조용히 돌리는 실 둘."""
import email.message
import io
import threading
import time

ROUTES = [
    ("GET", r"/api/queue/(\d{1,18})", "api_queue_get", False),
    ("POST", r"/api/queue", "api_queue_add", False),
    ("POST", r"/api/queue/(\d{1,18})/now", "api_queue_now", False),
    ("DELETE", r"/api/queue/(\d{1,18})", "api_queue_drop", False),
    ("POST", r"/api/conversations/(\d{1,18})/move", "api_room_move", False),
    ("GET", r"/api/room", "api_room_get", False),
    ("GET", r"/api/room/(\d{1,18})", "api_room_get", False),
    ("PUT", r"/api/room", "api_room_put", False),
    ("GET", r"/api/memo", "api_memo_list", False),
    ("POST", r"/api/memo", "api_memo_add", False),
    ("DELETE", r"/api/memo/([0-9a-f]{4,16})", "api_memo_drop", False),
    ("GET", r"/api/orders", "api_orders_list", False),
    ("POST", r"/api/orders/(\d{1,18})", "api_orders_mark", False),
    ("POST", r"/api/orders/clear", "api_orders_clear", False),
    ("POST", r"/api/orders/undo", "api_orders_undo", False),
    ("DELETE", r"/api/orders/(\d{1,18})", "api_orders_drop", False),
]
ADMIN_ROUTES = [
    ("GET", r"/api/work-keys", "api_work_keys_get", False),
    ("PUT", r"/api/work-keys", "api_work_keys_put", False),
    ("PUT", r"/api/backup", "api_backup_put", False),
    ("POST", r"/api/backup/run", "api_backup_run", False),
]


def mixin(app, HTTPError, sites):
    class RoomApi:
        # ---------------- 줄 선 말(㉒) ----------------
        def api_queue_get(self, ctx, cid):
            self.send_json(200, {"queue": app.says.rows(cid)})

        def api_queue_add(self, ctx):
            b = self.read_json(256 * 1024)
            cid, text = self.conv_id_arg(b.get("conv_id")), app.redact_text(str(b.get("text") or ""))
            if not cid or not app.db.one("SELECT 1 FROM conversations WHERE id=?", (cid,)):
                raise HTTPError(404, "not_found")
            if not text.strip():
                raise HTTPError(400, "empty")
            if len(text) > 50000:
                raise HTTPError(413, "too_long")
            cid = app.rooms.target(cid) or cid
            app.cuts.hear_stop(cid, text)          # 17판: 줄에 선 「멈춰」 도 여러 컷 일은 차례를 기다리지 않고 바로 멈춘다
            with app.active_lock:
                busy_ = cid in app.active
            if busy_ and not b.get("force_image") and not app.cuts.here(cid) and app.stop_only(text):      # 결정 36: 답하는 중의 「그만」 한마디는 줄에 세우지 않는다 — 화면이 바로 멈춤을 부른다
                return self.send_json(200, {"stop_word": True, "conv_id": cid, "queue": app.says.rows(cid)})
            qid = app.says.add(cid, text, bool(b.get("think")), bool(b.get("force_image")), ctx[1]["id"])
            if qid is None:
                raise HTTPError(409, "queue_full")
            app.log("say_wait", n=len(app.says.rows(cid)))
            self.send_json(200, {"id": qid, "conv_id": cid, "queue": app.says.rows(cid)})

        def api_queue_now(self, ctx, qid):
            self.read_json()
            r = app.db.one("SELECT conv_id FROM say_queue WHERE id=?", (int(qid),))
            how = app.says.press_now(qid)
            if how == "gone":
                raise HTTPError(404, "not_found")
            app.log("say_now", how=how)
            self.send_json(200, {"how": how, "queue": app.says.rows(r["conv_id"])})

        def api_queue_drop(self, ctx, qid):
            r = app.db.one("SELECT conv_id FROM say_queue WHERE id=?", (int(qid),))
            if not r or not app.says.drop(qid):
                raise HTTPError(404, "not_found")
            self.send_json(200, {"ok": True, "queue": app.says.rows(r["conv_id"])})

        # ---------------- 새 방(⑦) ----------------
        def api_room_get(self, ctx, cid=None):
            self.send_json(200, dict(app.rooms.status(int(cid) if cid else None), memo_path=app.memo.path, custom_path=app.custom.path, memo_n=len(app.memo.lines())))

        def api_room_move(self, ctx, cid):
            self.read_json()
            r = app.rooms.move(int(cid))
            if not r["ok"]:
                raise HTTPError(409, "room_busy", {"message": r["why"]})
            self.send_json(200, {"id": r["id"]})

        def api_room_put(self, ctx):
            b = self.read_json()
            for k, name in (("ratio", "room.ratio"), ("auto", "room.auto")):
                if k in b and not app.custom.put(name, b[k]):
                    raise HTTPError(400, "bad_value")
            self.send_json(200, app.rooms.status())

        # ---------------- 사용자 메모장(⑮) ----------------
        def api_memo_list(self, ctx):
            self.send_json(200, {"lines": app.memo.lines(), "path": app.memo.path})

        def api_memo_add(self, ctx):
            text = self.read_json().get("text")
            if not isinstance(text, str):
                raise HTTPError(400, "memo_short")
            if app.memo.too_short(text):
                raise HTTPError(400, "memo_short")
            r, new = app.memo.add(text)
            if r is None:
                raise HTTPError(400, "memo_refused")
            self.send_json(200, {"line": r, "new": new, "lines": app.memo.lines()})

        def api_memo_drop(self, ctx, rid):
            if not app.memo.drop(rid):
                raise HTTPError(404, "not_found")
            self.send_json(200, {"ok": True, "lines": app.memo.lines()})

        # ---------------- 지시 장부(16판) ----------------
        def api_orders_list(self, ctx):
            self.send_json(200, {"orders": app.orders.public()})

        def api_orders_mark(self, ctx, oid):
            state = self.read_json().get("state")
            if state not in ("done", "open"):
                raise HTTPError(400, "bad_state")
            if not app.orders.mark(int(oid), state):
                raise HTTPError(404, "not_found")
            self.send_json(200, {"orders": app.orders.public()})

        def api_orders_clear(self, ctx):
            self.read_json()
            ids = app.orders.clear_unsure()
            self.send_json(200, {"ids": ids, "orders": app.orders.public()})

        def api_orders_undo(self, ctx):
            ids = self.read_json().get("ids")
            if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) and 0 < i < 2 ** 62 for i in ids):
                raise HTTPError(400, "bad_ids")
            back = app.orders.undo(ids[:5000])
            self.send_json(200, {"back": back, "orders": app.orders.public()})

        def api_orders_drop(self, ctx, oid):
            if not app.orders.drop(int(oid)):
                raise HTTPError(404, "not_found")
            self.send_json(200, {"orders": app.orders.public()})

        # ---------------- 작업용 열쇠(㉓)·백업(㉔) — 메인 PC 화면(8091)에서만 ----------------
        def api_work_keys_get(self, ctx):
            self.send_json(200, {"keys": app.work.public(), "backup": app.backup.public()})

        def api_work_keys_put(self, ctx):
            try:
                pub = app.work.save(self.read_json())
            except ValueError:
                raise HTTPError(400, "bad_key")
            self.send_json(200, {"ok": True, "keys": pub})

        def api_backup_put(self, ctx):
            b = self.read_json()
            if not isinstance(b.get("on"), bool):
                raise HTTPError(400, "on_bool")
            try:
                self.send_json(200, {"backup": app.backup.turn(b["on"], b.get("repo"))})
            except sites.SiteError as e:
                raise HTTPError(409, "backup_refused", {"message": str(e)})

        def api_backup_run(self, ctx):
            self.read_json()
            self.send_json(200, {"backup": app.backup.run()})
    return RoomApi


def quiet_sender(app, Handler):
    """화면이 닫혀 있어도 줄 선 말을 차례로: 같은 api_chat 을 화면 없이 부른다(보낼 곳이 없으니 글은 대화에만 남는다)."""
    class Quiet(Handler):
        def __init__(self, body):
            self.command, self.path, self.headers = "POST", "/api/chat", email.message.Message()
            self.client_address, self.wfile, self.rfile = ("127.0.0.1", 0), io.BytesIO(), io.BytesIO()
            self._body = body
            self._start()

        def read_json(self, limit=0):
            return self._body

        def sse(self, obj):
            return True

        def send_response(self, *a, **k):
            pass
        send_header = end_headers = send_common_headers = send_response

        def send_json(self, status, obj):
            self.resp_status = status

    def go(cid, qid, device_id):
        d = app.db.one("SELECT * FROM devices WHERE id=?", (device_id,))
        try:
            Quiet({"conv_id": cid, "queue_id": qid}).api_chat((None, d))
            app.log("say_auto", ok=1)
        except Exception as e:  # noqa — 못 보냈으면 줄에 그대로 남아 있다(api_chat 이 되돌려 놓음)
            app.log("say_auto", ok=0, err=type(e).__name__)
    return go


def start(app):
    """실 둘: ① 줄 선 말(1초마다) · 멈춘 일 깨우기(finish.check_sec, 기본 5초마다) ② 방 길이(room.check_sec, 기본 3초마다) · 백업(5초마다 때가 됐는지 봄).
    방 길이 재기나 백업이 오래 걸려도 말씀 보내기는 늦지 않게 나눈다."""
    def loop(name, jobs):
        def go():
            last = {}
            while True:
                time.sleep(0.5)
                for k, every, fn in jobs:
                    if time.time() - last.get(k, 0) < every:
                        continue
                    last[k] = time.time()
                    try:
                        fn()
                    except Exception as e:  # noqa
                        app.log("room_tick", job=k, err=type(e).__name__)
        threading.Thread(target=go, name=name, daemon=True).start()
    f = app.cfg.get("finish") or {}
    loop("room-says", [("say", 1.0, app.says.tick), ("stall", float(f.get("check_sec", 5)), app.watch.tick)])
    loop("room-slow", [("room", float((app.cfg.get("room") or {}).get("check_sec", 3)), app.rooms.tick), ("backup", 5.0, app.backup.tick)])
