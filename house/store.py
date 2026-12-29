# -*- coding: utf-8 -*-
"""저장소 — SQLite 하나(대화 · 글 · 설정 · 크레딧 카드 · 받는 중 목록 · 가진 모델 이름표 · 꾸밈)와 옛 대화 옮겨오기.

conversations · messages 의 칸 이름은 지난 대화 찾기 도구(mcp/memory_shelf.py)가 그대로 읽을 수 있게 옛것과 같다.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS conversations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, old_id INTEGER UNIQUE,
  trim TEXT NOT NULL DEFAULT '{}');         -- 두뇌에게 보낼 때 어디부터 싣고 어디까지 줄였나
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL DEFAULT '', thinking TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'done',      -- run | done | stopped | error
  created_at INTEGER NOT NULL,
  files TEXT NOT NULL DEFAULT '[]',         -- [{name,kind,url,path}]
  tools TEXT NOT NULL DEFAULT '[]',         -- 화면에 보일 도구 줄
  steps TEXT NOT NULL DEFAULT '[]',         -- 두뇌에게 다시 줄 원래 주고받음(도구 부르기·결과)
  extra TEXT NOT NULL DEFAULT '',           -- 말씀 뒤에 붙여 두뇌에게 준 것(때 · 관련해 배운 것). 한 번 적으면 그대로라 앞부분 재사용이 깨지지 않는다
  error TEXT NOT NULL DEFAULT '', skip INTEGER NOT NULL DEFAULT 0, old_id INTEGER UNIQUE);
CREATE INDEX IF NOT EXISTS messages_conv ON messages(conv_id, id);
CREATE TABLE IF NOT EXISTS files (name TEXT PRIMARY KEY, path TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS files_path ON files(path);
CREATE TABLE IF NOT EXISTS cards (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id INTEGER NOT NULL, service TEXT NOT NULL, what TEXT NOT NULL, estimate TEXT NOT NULL, state TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, state TEXT NOT NULL, spec TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shelf (id TEXT PRIMARY KEY, meta TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trash (id TEXT PRIMARY KEY, meta TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS learned (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL, path TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS pieces (id INTEGER PRIMARY KEY AUTOINCREMENT, learn_id INTEGER NOT NULL, path TEXT NOT NULL, mark TEXT NOT NULL, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS pieces_learn ON pieces(learn_id, path);
CREATE VIRTUAL TABLE IF NOT EXISTS grams USING fts5(g, tokenize="unicode61 remove_diacritics 0");
CREATE TABLE IF NOT EXISTS saved (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL, created_at INTEGER NOT NULL);
"""


def now() -> int:
    return int(time.time())


class DB:
    def __init__(self, path: str):
        self.path, self.lock = path, threading.RLock()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.con = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.con.row_factory = sqlite3.Row
        with self.lock:
            self.con.execute("PRAGMA journal_mode=WAL")
            self.con.execute("PRAGMA synchronous=NORMAL")
            self.con.executescript(SCHEMA)
            self.con.commit()

    def x(self, sql, args=()):
        with self.lock:
            c = self.con.execute(sql, args)
            self.con.commit()
            return c.lastrowid if sql.lstrip()[:6].upper() == "INSERT" else c.rowcount

    def q(self, sql, args=()) -> list:
        with self.lock:
            return self.con.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        with self.lock:
            return self.con.execute(sql, args).fetchone()

    def get(self, key, default=None):
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return r["value"] if r else default

    def set(self, key, value):
        self.x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def getj(self, key, default=None):
        try:
            v = self.get(key)
            return default if v is None else json.loads(v)
        except ValueError:
            return default

    def setj(self, key, value):
        self.set(key, json.dumps(value, ensure_ascii=False))

    def close(self):
        with self.lock:
            self.con.close()

    # ---------------------------------------------------------------- 대화
    def new_conv(self, title="") -> int:
        t = now()
        return self.x("INSERT INTO conversations(title,created_at,updated_at) VALUES(?,?,?)", (title, t, t))

    def conv(self, cid):
        return self.one("SELECT * FROM conversations WHERE id=?", (cid,))

    def convs(self) -> list:
        return [{"id": r["id"], "title": r["title"] or "새 대화", "updated": r["updated_at"]} for r in self.q("SELECT * FROM conversations ORDER BY updated_at DESC, id DESC")]

    def drop_conv(self, cid):
        with self.lock:
            self.con.execute("DELETE FROM messages WHERE conv_id=?", (cid,))
            self.con.execute("DELETE FROM cards WHERE conv_id=?", (cid,))
            r = self.con.execute("SELECT old_id FROM conversations WHERE id=?", (cid,)).fetchone()
            if r and r["old_id"] is not None:      # 옮겨 온 방을 지우면 다시 옮길 때 되살아나지 않게
                self.con.execute("INSERT INTO settings(key,value) VALUES('import_gone',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps((self.getj("import_gone", []) or []) + [r["old_id"]]),))
            self.con.execute("DELETE FROM conversations WHERE id=?", (cid,))
            self.con.commit()

    def add(self, cid, role, text="", files=(), status="done", skip=0) -> int:
        t = now()
        mid = self.x("INSERT INTO messages(conv_id,role,content,files,status,created_at,skip) VALUES(?,?,?,?,?,?,?)",
                     (cid, role, text, json.dumps(list(files), ensure_ascii=False), status, t, skip))
        self.x("UPDATE conversations SET updated_at=? WHERE id=?", (t, cid))
        return mid

    def save(self, mid, **kv):
        kv = {k: json.dumps(v, ensure_ascii=False) if k in ("files", "tools", "steps") else v for k, v in kv.items()}
        self.x("UPDATE messages SET " + ",".join(k + "=?" for k in kv) + " WHERE id=?", (*kv.values(), mid))

    def msgs(self, cid) -> list:
        return self.q("SELECT * FROM messages WHERE conv_id=? ORDER BY id", (cid,))


def public(r) -> dict:
    """화면에 줄 글 한 줄(M)."""
    return {"id": r["id"], "role": r["role"], "text": r["content"], "think": r["thinking"], "time": r["created_at"], "status": r["status"], "error": r["error"],
            "files": [{k: f.get(k) for k in ("name", "kind", "url")} for f in json.loads(r["files"] or "[]")], "tools": json.loads(r["tools"] or "[]")}


def import_old(db: DB, folder: str) -> dict:
    """옛 data 폴더의 대화방과 글을 새 저장소로. 옛 것은 읽기 전용으로만 연다. 두 번 돌려도 겹치지 않는다(old_id). 돌려주는 것은 개수뿐."""
    names = [n for n in (sorted(os.listdir(folder)) if os.path.isdir(folder) else []) if n.lower().endswith((".db", ".sqlite", ".sqlite3"))]
    done = {"rooms": 0, "messages": 0, "already": 0}
    for n in names:
        src = sqlite3.connect(Path(os.path.join(folder, n)).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        src.row_factory = sqlite3.Row
        try:
            src.execute("PRAGMA query_only=ON")
            have = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"conversations", "messages"} <= have:
                continue
            cols = {r[1] for r in src.execute("PRAGMA table_info(messages)")}
            with db.lock:
                rooms = {r["old_id"]: r["id"] for r in db.q("SELECT id, old_id FROM conversations WHERE old_id IS NOT NULL")}
                seen = {r["old_id"] for r in db.q("SELECT old_id FROM messages WHERE old_id IS NOT NULL")}
                gone = set(db.getj("import_gone", []) or [])
                try:
                    for c in src.execute("SELECT * FROM conversations ORDER BY id"):
                        if c["id"] not in rooms and c["id"] not in gone:
                            cur = db.con.execute("INSERT INTO conversations(title,created_at,updated_at,old_id) VALUES(?,?,?,?)", (c["title"], c["created_at"], c["updated_at"], c["id"]))
                            rooms[c["id"]] = cur.lastrowid
                            done["rooms"] += 1
                    for m in src.execute("SELECT * FROM messages ORDER BY id"):
                        if m["id"] in seen:
                            done["already"] += 1
                            continue
                        if m["conv_id"] not in rooms:
                            continue
                        db.con.execute("INSERT INTO messages(conv_id,role,content,thinking,status,created_at,old_id) VALUES(?,?,?,?,?,?,?)",
                                       (rooms[m["conv_id"]], "user" if m["role"] == "user" else "assistant", m["content"], (m["thinking"] if "thinking" in cols else "") or "", "done", m["created_at"], m["id"]))
                        done["messages"] += 1
                    db.con.commit()
                except Exception:
                    db.con.rollback()
                    raise
        finally:
            src.close()
        break
    return done
