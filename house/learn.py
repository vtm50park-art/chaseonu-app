# -*- coding: utf-8 -*-
"""가르치기 — 본부장님이 가르친 것 · 스스로 배운 것 · 자료 폴더. 말씀마다 관련 있는 것만 찾아 말씀 뒤에 짧게 붙인다.

찾기는 이 PC 의 SQLite 글자 두 개씩 맞추기(FTS5)로만 한다. 두뇌를 따로 부르지 않아 몇 ms 면 끝난다.
"""
from __future__ import annotations

import os
import re
import threading

import conf
import kids
import store

KINDS = {"taste": "취향", "way": "일하는 법", "remember": "기억할 것", "folder": "자료", "steps": "하는 순서"}
SOURCES = {"owner": "가르쳐 주신 것", "self": "스스로 배운 것"}
_WORD = re.compile(r"[가-힣]+|[a-z0-9]+")
_TEXTY = {".txt", ".md", ".csv", ".json", ".html", ".htm", ".log", ".yaml", ".yml", ".srt", ".py", ".js", ".ini"}
_OFFICE = {".docx", ".pptx", ".xlsx", ".hwpx"}
_STOP = {"해줘", "주세요", "그리고", "이거", "그거", "저거", "오늘", "지금", "한번", "어떻게", "무엇", "있어", "없어", "하는", "해서", "the", "and", "for"}


def grams(t: str) -> list:
    """한글은 두 글자씩, 영어·숫자는 낱말째."""
    out = []
    for w in _WORD.findall(str(t).lower()):
        if w in _STOP:
            continue
        out += [w] if not "가" <= w[0] <= "힣" or len(w) < 3 else [w[i:i + 2] for i in range(len(w) - 1)]
    return [g for g in out if len(g) > 1 or g.isdigit()]


class Learn:
    def __init__(self, db, emit, log):
        self.db, self.emit, self.log, self.lock = db, emit, log, threading.Lock()
        self.way = None      # 보고 따라 하기 방(follow)이 붙으면: 녹화와 하는 순서를 맡는다

    # grams.rowid: 배운 것 = id × 2, 자료 조각 = id × 2 + 1
    def _index(self, rowid, text):
        self.db.x("DELETE FROM grams WHERE rowid=?", (rowid,))
        self.db.x("INSERT INTO grams(rowid,g) VALUES(?,?)", (rowid, " ".join(grams(text))))

    def list(self) -> list:
        n = {r["learn_id"]: r["f"] for r in self.db.q("SELECT learn_id, COUNT(DISTINCT path) f FROM pieces GROUP BY learn_id")}
        return [{"id": r["id"], "kind": r["kind"], "label": KINDS.get(r["kind"], r["kind"]), "text": r["text"], "source": r["source"], "from": SOURCES.get(r["source"], r["source"]), "path": r["path"], "state": r["state"],
                 "files": n.get(r["id"], 0), "time": r["created_at"]} for r in self.db.q("SELECT * FROM learned ORDER BY id DESC")]

    def add(self, text="", kind="remember", source="owner", path="") -> dict:
        text, path, kind = str(text or "").strip()[:8000 if kind == "steps" else 4000], str(path or "").strip().strip('"'), kind if kind in KINDS else "remember"
        if self.way and (kind == "steps" or path and self.way.film(path)):
            return self._way(text, path, source)
        kind = "way" if kind == "steps" else kind
        if path:
            if not os.path.exists(path):
                raise ValueError("그 자리에 폴더나 파일이 없습니다")
            kind, path = "folder", os.path.abspath(path)
            old = self.db.one("SELECT id FROM learned WHERE path=?", (path,))
        else:
            if not text:
                raise ValueError("가르칠 말을 적어 주세요")
            if kids.sexual_minor(text, 80):
                raise ValueError(kids.SAY)
            old = self.db.one("SELECT id FROM learned WHERE text=? AND path=''", (text,))
        i = old["id"] if old else self.db.x("INSERT INTO learned(kind,text,source,path,created_at) VALUES(?,?,?,?,?)", (kind, text or os.path.basename(path), source if source in SOURCES else "owner", path, store.now()))
        if path:
            self._state(i, "읽는 중")
            threading.Thread(target=self._read, args=(i, path), daemon=True).start()
        else:
            self._index(i * 2, text)
        self.emit("learned", {})
        return next(x for x in self.list() if x["id"] == i)

    def _way(self, text, path, source) -> dict:
        if path and not os.path.isfile(path):
            raise ValueError("그 자리에 녹화 파일이 없습니다")
        text = self.way.hide(text or os.path.basename(path))
        if not text:
            raise ValueError("하는 순서를 적거나 녹화를 넣어 주세요")
        if kids.sexual_minor(text, 80):
            raise ValueError(kids.SAY)
        old = self.db.one("SELECT id FROM learned WHERE kind='steps' AND text=?", (text,))
        i = old["id"] if old else self.db.x("INSERT INTO learned(kind,text,source,path,created_at) VALUES('steps',?,?,'',?)", (text, source if source in SOURCES else "owner", store.now()))
        self.way.take(i, text, os.path.abspath(path) if path else "")
        return next(x for x in self.list() if x["id"] == i)

    def set(self, i, text=None, state=None, words=""):
        """보고 따라 하기 방이 적는 자리. words = 말씀과 견줄 글(이름과 언제 쓰는지)."""
        if text is not None:
            self.db.x("UPDATE learned SET text=? WHERE id=?", (text, i))
            if self.db.one("SELECT 1 FROM learned WHERE id=?", (i,)):
                self._index(i * 2, words or text)
        if state is not None:
            self._state(i, state)
        self.emit("learned", {})

    def edit(self, i, new: dict) -> dict | None:
        r = self.db.one("SELECT * FROM learned WHERE id=?", (i,))
        if not r:
            return None
        if r["kind"] == "steps" and self.way:
            text = self.way.hide(str(new.get("text") or r["text"]).strip()[:8000])
            if kids.sexual_minor(text, 80):
                raise ValueError(kids.SAY)
            self.db.x("UPDATE learned SET text=? WHERE id=?", (text, i))
            self.way.take(i, text)
            return next(x for x in self.list() if x["id"] == i)
        text, kind = str(new.get("text") or r["text"]).strip()[:4000], new.get("kind") if new.get("kind") in KINDS and not r["path"] else r["kind"]
        self.db.x("UPDATE learned SET text=?, kind=? WHERE id=?", (text, kind, i))
        if not r["path"]:
            self._index(i * 2, text)
        elif new.get("again"):
            self._state(i, "읽는 중")
            threading.Thread(target=self._read, args=(i, r["path"]), daemon=True).start()
        self.emit("learned", {})
        return next(x for x in self.list() if x["id"] == i)

    def forget(self, i) -> bool:
        i = int(i)
        for p in self.db.q("SELECT id FROM pieces WHERE learn_id=?", (i,)):
            self.db.x("DELETE FROM grams WHERE rowid=?", (p["id"] * 2 + 1,))
        self.db.x("DELETE FROM pieces WHERE learn_id=?", (i,))
        self.db.x("DELETE FROM grams WHERE rowid=?", (i * 2,))
        ok = bool(self.db.x("DELETE FROM learned WHERE id=?", (i,)))
        self.emit("learned", {})
        return ok

    def match(self, word) -> list:
        w = str(word or "").strip()
        return [x for x in self.list() if str(x["id"]) == w or w and w in x["text"]]

    # ---------------------------------------------------------------- 자료 폴더
    def _state(self, i, s):
        self.db.x("UPDATE learned SET state=? WHERE id=?", (s, i))

    def _text(self, p) -> str:
        ext, fr = os.path.splitext(p)[1].lower(), conf.old("files_read")
        if os.path.getsize(p) > 60 << 20 or ext not in _TEXTY | _OFFICE | {".pdf"}:
            return ""
        with open(p, "rb") as f:
            raw = f.read()
        t = fr.pdf_text(raw) if ext == ".pdf" else fr.office_text(raw, ext) if ext in _OFFICE else "" if fr.is_binary(raw) else fr.decode_text(raw)
        return re.sub(r"(?s)<(script|style)\b.*?</\1>|<[^>]{1,400}>", " ", t) if ext in (".html", ".htm") else t

    def _read(self, i, path):
        """바뀐 파일만 다시 읽는다. 뒤에서 돈다."""
        with self.lock:
            files = [path] if os.path.isfile(path) else [os.path.join(r, n) for r, ds, ns in os.walk(path) if not ds.sort() for n in sorted(ns) if not n.startswith((".", "~$"))][:5000]
            have, n = {r["path"]: r["mark"] for r in self.db.q("SELECT DISTINCT path, mark FROM pieces WHERE learn_id=?", (i,))}, 0
            for p in [x for x in have if x not in files]:
                self._drop(i, p)
            for p in files:
                try:
                    st = os.stat(p)
                    mark = f"{st.st_size}:{st.st_mtime_ns}"
                    if have.get(p) == mark:
                        n += 1
                        continue
                    t = re.sub(r"[ \t]+", " ", self._text(p)).strip()
                    if not t:
                        continue
                    self._drop(i, p)
                    if not self.db.one("SELECT id FROM learned WHERE id=?", (i,)):
                        return
                    for k in range(0, min(len(t), 2_000_000), 700):
                        piece = t[max(0, k - 100):k + 700]
                        self._index(self.db.x("INSERT INTO pieces(learn_id,path,mark,text) VALUES(?,?,?,?)", (i, p, mark, piece)) * 2 + 1, os.path.basename(p) + " " + piece)
                    n += 1
                except Exception as e:  # noqa — 한 파일이 안 읽혀도 나머지는 읽는다
                    self.log("learn_skip", err=type(e).__name__)
            self._state(i, f"파일 {n}개 읽음" if n else "읽을 글이 든 파일이 없습니다")
            self.emit("learned", {})

    def _drop(self, i, p):
        for r in self.db.q("SELECT id FROM pieces WHERE learn_id=? AND path=?", (i, p)):
            self.db.x("DELETE FROM grams WHERE rowid=?", (r["id"] * 2 + 1,))
        self.db.x("DELETE FROM pieces WHERE learn_id=? AND path=?", (i, p))

    # ---------------------------------------------------------------- 말씀에 붙일 것
    def near(self, text, room=1100) -> str:
        """이 말씀과 관련 있는 것만 짧게(없으면 빈 글)."""
        g = list(dict.fromkeys(grams(str(text)[:1500])))[:60]
        if not g:
            return ""
        hit = self.db.q("SELECT rowid AS i, bm25(grams) AS s, g FROM grams WHERE grams MATCH ? ORDER BY s LIMIT 24", (" OR ".join(f'"{x}"' for x in g),))
        want, out, used, docs = set(g), [], 0, 0
        for r in hit:
            same = len(want & set(r["g"].split()))
            if same < min(2, len(want)):      # 두 글자 하나만 우연히 겹친 것은 뺀다
                continue
            if r["i"] % 2:
                p = self.db.one("SELECT * FROM pieces WHERE id=?", (r["i"] // 2,))
                if not p or docs >= 2 or same < len(want) * 0.4:
                    continue
                docs += 1
                line = f"- (자료 {os.path.basename(p['path'])}) " + re.sub(r"\s+", " ", p["text"])[:450]
            else:
                p = self.db.one("SELECT * FROM learned WHERE id=?", (r["i"] // 2,))
                if not p:
                    continue
                line = self.way.hint(p) if p["kind"] == "steps" and self.way else "- " + re.sub(r"\s+", " ", p["text"])[:300]
                if not line:
                    continue
            if used + len(line) > room:
                continue
            out.append(line)
            used += len(line)
        return "\n".join(out)
