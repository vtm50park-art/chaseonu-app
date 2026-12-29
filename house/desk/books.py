# -*- coding: utf-8 -*-
"""긴 글 — 설정집 → 줄거리 → 장마다 장면표 → 본문 → 앞뒤 맞춤. 두뇌의 기억 길이를 넘는 작품도 끊김 없이 잇는다.

두뇌에게 주는 것은 늘 문맥 예산 안이다: 설정집에서 이번에 나올 인물과 규칙 · 줄거리 · 지난 장 요약(먼 장은 묶음 요약) · 바로 앞 원문.
본문은 1초마다 저장한다. 끊기면 마지막 온전한 문장에서 잇고, 두뇌가 앞 문장을 다시 적어도 겹친 데를 걷어 내어 이음매가 보이지 않는다.
"""
from __future__ import annotations

import collections
import difflib
import hashlib
import json
import re
import threading
import time

from .common import SAY, Halt, Say, bad_book, chunks, cut_to, fence, flat, guard, js, now, read_json, tokens, young

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'novel', bible TEXT NOT NULL DEFAULT '{}', outline TEXT NOT NULL DEFAULT '', style TEXT NOT NULL DEFAULT '',
  words INTEGER NOT NULL DEFAULT 5000, gone INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS chapters (id INTEGER PRIMARY KEY AUTOINCREMENT, book INTEGER NOT NULL, pos INTEGER NOT NULL, title TEXT NOT NULL DEFAULT '', plan TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'empty',
  words INTEGER NOT NULL DEFAULT 0, sum TEXT NOT NULL DEFAULT '', sum_of TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS chapters_book ON chapters(book, pos);
CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY AUTOINCREMENT, chapter INTEGER NOT NULL, text TEXT NOT NULL, why TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS versions_chapter ON versions(chapter, id);
CREATE TABLE IF NOT EXISTS arcs (book INTEGER NOT NULL, first INTEGER NOT NULL, mark TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(book, first));
"""
KINDS = {"novel": "소설", "script": "대본", "book": "책", "essay": "수필"}
BIBLE = {"people": "인물", "world": "세계", "rules": "규칙", "threads": "떡밥", "note": "그 밖"}
FORM = {"script": "대본 꼴로 쓴다: 장면 머리(#번호. 곳 - 때), 지문, 인물 이름과 대사.", "book": "읽는 이가 차근차근 따라오게 설명한다. 필요하면 작은 제목을 단다.", "essay": "글쓴이의 목소리로 담담하게 쓴다."}
WRITER = """긴 글을 이어 쓰는 작가다. {form}
- 본문만 쓴다. 인사 · 설명 · 장 번호 · 「이어서」 같은 말을 적지 않는다.
- 바로 앞 원문의 마지막 글자 다음부터 이어 쓴다. 앞 문장을 다시 적거나 줄여 말하지 않는다.
- 설정집의 이름 · 나이 · 말투 · 규칙을 지키고, 지난 장에서 있었던 일과 어긋나지 않는다.
- 설명보다 장면과 대사와 움직임으로 보인다. 같은 표현을 되풀이하지 않는다.
- 이 장의 장면표를 다 썼고 장이 자연스럽게 닫혔을 때만 맨 끝에 <끝> 이라고 적는다."""
END = re.compile(r"[<〈《]\s*끝\s*[>〉》]")
_STOPS = "다요죠까네지오라군걸데야.!?…”’」』\"'\n"
ARC = 8


class Books:
    def __init__(self, db, mind, emit, log, export=None, start=None):
        """export(작품, 장들, 꼴) → 파일 정보. start() = 올라마가 끊겼을 때 다시 켜기."""
        self.db, self.mind, self.emit, self.log, self.export_, self.live, self.lock, self.off = db, mind, emit, log, export, {}, threading.RLock(), False
        self.wake = start or (lambda: None)
        db.x("UPDATE chapters SET state='stopped' WHERE state='run'")

    def close(self):
        self.off = True
        ts = list(self.live.values())
        for t in ts:
            t["stop"].set()
        for t in ts:
            t["thread"].join(3)

    # ---------------------------------------------------------------- 작품
    def row(self, i):
        return self.db.one("SELECT * FROM books WHERE id=? AND gone=0", (int(i),))

    def chapters(self, i) -> list:
        return self.db.q("SELECT * FROM chapters WHERE book=? ORDER BY pos, id", (int(i),))

    def list(self) -> list:
        return [{"id": r["id"], "title": r["title"], "kind": r["kind"], "label": KINDS.get(r["kind"], r["kind"]), "chapters": r["c"], "words": r["w"] or 0, "time": r["updated_at"], "busy": r["id"] in self.live}
                for r in self.db.q("SELECT b.*, COUNT(c.id) c, SUM(c.words) w FROM books b LEFT JOIN chapters c ON c.book=b.id WHERE b.gone=0 GROUP BY b.id ORDER BY b.updated_at DESC, b.id DESC")]

    def get(self, i) -> dict | None:
        r = self.row(i)
        if not r:
            return None
        t = self.live.get(r["id"])
        return {"id": r["id"], "title": r["title"], "kind": r["kind"], "label": KINDS.get(r["kind"], r["kind"]), "bible": json.loads(r["bible"]), "outline": r["outline"], "style": r["style"], "words": r["words"], "time": r["updated_at"],
                "busy": {"chapter": t["chapter"], "part": t["part"], "note": t["note"]} if t else None,
                "chapters": [{"id": c["id"], "title": c["title"], "state": c["state"], "words": c["words"], "plan": c["plan"], "sum": c["sum"]} for c in self.chapters(r["id"])]}

    def make(self, b) -> dict:
        i = self.db.x("INSERT INTO books(title,kind,created_at,updated_at) VALUES(?,?,?,?)", (flat(b.get("title"), 120) or "새 작품", b.get("kind") if b.get("kind") in KINDS else "novel", now(), now()))
        try:
            return self.patch(i, dict({k: v for k, v in b.items() if k != "title"}, title=b.get("title") or "새 작품"))
        except Say:
            self.db.x("DELETE FROM books WHERE id=?", (i,))
            raise

    def patch(self, i, b) -> dict | None:
        """{title, kind, bible, outline, style, words, chapters:[{id?, title, plan}]}. 넣은 칸만 바꾼다. chapters 는 차례대로 전부(빠진 장은 그대로 뒤에 남는다)."""
        r = self.row(i)
        if not r:
            return None
        v = {}
        if "title" in b:
            v["title"] = flat(b["title"], 120) or r["title"]
        if b.get("kind") in KINDS:
            v["kind"] = b["kind"]
        if "bible" in b:
            v["bible"] = js(bible_of(b["bible"], json.loads(r["bible"])))
        for k in ("outline", "style"):
            if isinstance(b.get(k), str):
                v[k] = b[k][:200000]
        if str(b.get("words") or "").isdigit():
            v["words"] = max(300, min(60000, int(b["words"])))
        self._kids(json.loads(v.get("bible") or r["bible"]), v.get("title", ""), v.get("bible", ""), v.get("outline", ""), v.get("style", ""), *[f"{c.get('title') or ''}\n{c.get('plan') or ''}" for c in b.get("chapters") or [] if isinstance(c, dict)])
        if v:
            self.db.x("UPDATE books SET " + ",".join(k + "=?" for k in v) + ", updated_at=? WHERE id=?", (*v.values(), now(), r["id"]))
        if isinstance(b.get("chapters"), list):
            self._order(r["id"], b["chapters"])
        self.emit("book", {"id": r["id"], "changed": True})
        return self.get(i)

    def _order(self, i, want):
        have, pos = {c["id"]: c for c in self.chapters(i)}, 0
        for c in want:
            if not isinstance(c, dict):
                c = {"title": str(c)}
            pos += 1
            k = int(c["id"]) if str(c.get("id") or "").isdigit() else 0
            if k in have:
                o = have.pop(k)
                self.db.x("UPDATE chapters SET pos=?, title=?, plan=? WHERE id=?", (pos, flat(c["title"], 120) if isinstance(c.get("title"), str) else o["title"], c["plan"][:20000] if isinstance(c.get("plan"), str) else o["plan"], k))
            else:
                self.db.x("INSERT INTO chapters(book,pos,title,plan,updated_at) VALUES(?,?,?,?,?)", (i, pos, flat(c.get("title"), 120), str(c.get("plan") or "")[:20000], now()))
        for o in have.values():
            pos += 1
            self.db.x("UPDATE chapters SET pos=? WHERE id=?", (pos, o["id"]))

    def drop(self, i) -> bool:
        """목록에서 치운다. 글은 남아 있어 restore 로 되살린다."""
        self.stop(i)
        ok = bool(self.db.x("UPDATE books SET gone=1 WHERE id=? AND gone=0", (int(i),)))
        self.emit("book", {"id": int(i), "changed": True})
        return ok

    def restore(self, i) -> bool:
        return bool(self.db.x("UPDATE books SET gone=0 WHERE id=?", (int(i),)))

    @staticmethod
    def _kids(bible, *texts):
        names = young(bible.get("people") if isinstance(bible, dict) else str(bible))
        for t in texts:
            if t and bad_book(t, names):
                raise Say(SAY)

    # ---------------------------------------------------------------- 장
    def chapter(self, i, c):
        return self.db.one("SELECT * FROM chapters WHERE id=? AND book=?", (int(c), int(i)))

    def _writing(self, r) -> bool:
        t = self.live.get(r["book"])
        return bool(t and t["chapter"] == r["id"] and t["part"] in ("body", "again", "fix"))

    def read(self, i, c) -> dict | None:
        r = self.chapter(i, c)
        return {"id": r["id"], "title": r["title"], "plan": r["plan"], "text": r["text"], "state": r["state"], "words": r["words"], "sum": r["sum"], "time": r["updated_at"]} if r else None

    def put(self, i, c, b) -> dict | None:
        """손으로 고치기 {text, title, plan}. 앞 판은 남는다(10분 안에 이어 고친 것은 한 판)."""
        r, bk = self.chapter(i, c), self.row(i)
        if not r or not bk:
            return None
        if "text" in b and self._writing(r):
            raise Say("지금 이 장을 쓰는 중입니다. 멈춤을 누른 뒤 고치면 됩니다")
        self._kids(json.loads(bk["bible"]), str(b.get("text") or ""), f"{b.get('title') or ''}\n{b.get('plan') or ''}")
        if isinstance(b.get("text"), str) and b["text"] != r["text"]:
            v = self.db.one("SELECT * FROM versions WHERE chapter=? ORDER BY id DESC LIMIT 1", (r["id"],))
            if not (v and v["why"] == "손으로 고치기 전" and now() - v["at"] < 600):
                self._keep(r, "손으로 고치기 전")
            self._save(r["id"], b["text"], "done" if b["text"].strip() else "empty")
        if isinstance(b.get("title"), str) or isinstance(b.get("plan"), str):
            self.db.x("UPDATE chapters SET title=?, plan=? WHERE id=?", (flat(b.get("title", r["title"]), 120), str(b.get("plan", r["plan"]))[:20000], r["id"]))
        self.db.x("UPDATE books SET updated_at=? WHERE id=?", (now(), int(i)))
        return self.read(i, c)

    def drop_chapter(self, i, c) -> bool:
        r = self.chapter(i, c)
        if not r or self._writing(r):
            return False
        self._keep(r, "장을 빼기 전")
        return bool(self.db.x("UPDATE chapters SET book=-book WHERE id=?", (r["id"],)))      # 글은 남겨 둔다

    def _save(self, c, text, state):
        self.db.x("UPDATE chapters SET text=?, state=?, words=?, updated_at=? WHERE id=?", (text, state, len(text), now(), c))

    def _keep(self, r, why):
        if r["text"].strip():
            last = self.db.one("SELECT text FROM versions WHERE chapter=? ORDER BY id DESC LIMIT 1", (r["id"],))
            if not last or last["text"] != r["text"]:
                self.db.x("INSERT INTO versions(chapter,text,why,at) VALUES(?,?,?,?)", (r["id"], r["text"], why, now()))
                self.db.x("DELETE FROM versions WHERE chapter=? AND id NOT IN (SELECT id FROM versions WHERE chapter=? ORDER BY id DESC LIMIT 200)", (r["id"], r["id"]))

    def versions(self, i, c) -> list | None:
        return [{"id": v["id"], "why": v["why"], "time": v["at"], "words": len(v["text"]), "head": flat(v["text"], 80)} for v in self.db.q("SELECT * FROM versions WHERE chapter=? ORDER BY id DESC", (int(c),))] if self.chapter(i, c) else None

    def version(self, i, c, v) -> dict | None:
        r = self.db.one("SELECT * FROM versions WHERE id=? AND chapter=?", (int(v), int(c))) if self.chapter(i, c) else None
        return {"id": r["id"], "why": r["why"], "time": r["at"], "text": r["text"]} if r else None

    def back(self, i, c, v) -> dict | None:
        r, o = self.chapter(i, c), self.version(i, c, v)
        if not r or not o:
            return None
        if self._writing(r):
            raise Say("지금 이 장을 쓰는 중입니다. 멈춤을 누른 뒤 되돌리면 됩니다")
        self._keep(r, "되돌리기 전")
        self._save(r["id"], o["text"], "done")
        return self.read(i, c)

    # ---------------------------------------------------------------- 쓰기
    def write(self, i, b) -> dict:
        """{chapter, ask, part, words, from, to}. part: body 이어 쓰기(처음 값) · again 이 장을 새로 · fix 고른 곳만(from~to 글자 자리) · bible · outline · plan 장면표 · check 앞뒤 맞춤. 바로 돌아오고 글은 `book` 흐름으로."""
        r, part, ask = self.row(i), b.get("part") or "body", str(b.get("ask") or "").strip()[:8000]
        if not r:
            raise Say("그 작품을 찾는 데서 멈췄습니다. 목록에서 다시 고르면 됩니다")
        if part not in ("body", "again", "fix", "bible", "outline", "plan", "check"):
            raise Say("무엇을 쓸지 다시 골라 주시면 됩니다")
        self._kids(json.loads(r["bible"]), ask)
        c = None
        if part in ("body", "again", "fix", "plan"):
            cs = self.chapters(r["id"])
            want = b.get("chapter")
            c = next((x for x in cs if str(x["id"]) == str(want)), None)
            if want in (None, "", "next"):      # 쓰다 만 장, 다음은 빈 장, 그것도 없으면 새 장
                c = next((x for x in cs if x["state"] in ("stopped",)), None) or next((x for x in cs if not x["text"].strip()), None)
                if not c:
                    c = self.chapter(r["id"], self.db.x("INSERT INTO chapters(book,pos,title,updated_at) VALUES(?,?,?,?)", (r["id"], max([x["pos"] for x in cs], default=0) + 1, "", now())))
            if not c:
                raise Say("그 장을 찾는 데서 멈췄습니다. 목록에서 다시 고르면 됩니다")
        with self.lock:
            if r["id"] in self.live:
                raise Say("이 작품은 지금 쓰는 중입니다. 멈춤을 누르거나 끝난 뒤 다시 누르면 됩니다")
            t = {"book": r["id"], "chapter": c["id"] if c else None, "part": part, "ask": ask, "stop": threading.Event(), "note": "", "words": int(b["words"]) if str(b.get("words") or "").isdigit() else 0, "span": (b.get("from"), b.get("to")), "end": threading.Event()}
            t["thread"] = threading.Thread(target=self._run, args=(t,), daemon=True, name=f"book-{r['id']}")
            self.live[r["id"]] = t
        t["thread"].start()
        return {"ok": True, "chapter": t["chapter"], "part": part}

    def stop(self, i) -> bool:
        t = self.live.get(int(i))
        if t:
            t["stop"].set()
        return bool(t)

    def wait(self, i, sec=60) -> bool:
        t = self.live.get(int(i))
        return not t or t["end"].wait(sec)

    def _run(self, t):
        why, out = "", {}
        try:
            out = {"body": self._body, "again": self._body, "fix": self._fix, "bible": self._bible, "outline": self._outline, "plan": self._plan, "check": self._check}[t["part"]](t) or {}
        except Halt:
            pass
        except Say as e:
            why = str(e)
        except Exception as e:  # noqa
            self.log("book_fail", err=type(e).__name__)
            why = f"쓰다가 집 안에서 멈췄습니다({type(e).__name__}). 쓴 데까지 남아 있어 다시 누르면 이어 씁니다"
        if t["chapter"]:
            self.db.x("UPDATE chapters SET state='stopped' WHERE id=? AND state='run'", (t["chapter"],))
        self.db.x("UPDATE books SET updated_at=? WHERE id=?", (now(), t["book"]))
        with self.lock:
            self.live.pop(t["book"], None)
        c = self.db.one("SELECT state, words FROM chapters WHERE id=?", (t["chapter"],)) if t["chapter"] else None
        self.emit("book", dict({"id": t["book"], "chapter": t["chapter"], "part": t["part"], "state": "fail" if why else "stopped" if t["stop"].is_set() else "done", "text": why, "words": c["words"] if c else 0}, **out))
        t["end"].set()

    def _note(self, t, note):
        t["note"] = note
        self.emit("book", {"id": t["book"], "chapter": t["chapter"], "part": t["part"], "state": "run", "note": note})

    # ---------------------------------------------------------------- 문맥 예산
    def context(self, book, chapter, room, tail="", ask="") -> str:
        """이번에 줄 자료를 room 토큰 안에서. 바로 앞 원문은 따로 준다."""
        cs = self.chapters(book["id"])
        k = next((n for n, c in enumerate(cs) if chapter and c["id"] == chapter["id"]), len(cs))
        near = "\n".join((chapter["plan"] if chapter else "", chapter["title"] if chapter else "", ask, tail[-3000:]))
        out = [("설정집", bible_text(json.loads(book["bible"]), near, int(room * 0.34)))]
        out.append(("줄거리", cut_to(book["outline"], int(room * 0.16))))
        if book["style"]:
            out.append(("문체 본보기", "이 글의 결(문장 길이 · 말맛 · 시점)을 따른다. 내용은 가져오지 않는다.\n" + cut_to(book["style"], int(room * 0.12))))
        left = room - sum(tokens(t) + 14 for _n, t in out if t) - 60
        plan = "\n".join(f"{c['title'] or f'{n + 1}장'}: {flat(c['plan'], 160)}" for n, c in enumerate(cs) if k < n < k + 3 and (c["title"] or c["plan"]))
        if plan:
            plan = cut_to(plan, int(left * 0.15))
            left -= tokens(plan) + 14
        out.append(("지난 장", self._past(book, cs[:k], left)))
        if plan:
            out.append(("다음에 올 장(아직 쓰지 않는다)", plan))
        return "\n\n".join(f"[{n}]\n{t}" for n, t in out if t)

    def _past(self, book, cs, room) -> str:
        """지난 장 요약: 가까운 장은 온전히, 먼 장은 여덟 장씩 묶은 요약. 그래도 넘치면 먼 것부터 고르게 줄인다."""
        rows = [(n, c["title"], c["sum"]) for n, c in enumerate(cs) if c["sum"]]
        lines, used = [], 0
        while rows:
            n, title, s = rows[-1]
            x = f"{n + 1}장 {title}: {s}"
            if used + tokens(x) > room * 0.62 and lines:
                break
            lines.append(x)
            used += tokens(x)
            rows.pop()
        old = [f"{a['first'] + 1}~{a['first'] + ARC}장: {a['text']}" for a in self.db.q("SELECT * FROM arcs WHERE book=? ORDER BY first", (book["id"],)) if rows and a["first"] + ARC - 1 <= rows[-1][0]]
        done = len(old) * ARC
        old += [f"{n + 1}장 {t}: {s}" for n, t, s in rows if n >= done]
        left = room - used
        if old and sum(tokens(x) + 2 for x in old) > left:
            old = [cut_to(x, max(16, int(left / len(old)) - 4)) for x in old]
        text = "\n".join(old + lines[::-1])
        return text if tokens(text) <= room else cut_to(text, room, tail=True)

    def _sums(self, t, book, upto):
        """앞 장들의 요약이 빠졌거나 글이 바뀌었으면 새로 적는다. 여덟 장이 차면 묶음 요약."""
        cs = self.chapters(book["id"])[:upto]
        for n, c in enumerate(cs):
            mark = hashlib.sha1(c["text"].encode()).hexdigest()
            if c["text"].strip() and c["sum_of"] != mark:
                self._note(t, f"{n + 1}장을 되짚는 중")
                s = self._sum(t, c)
                self.db.x("UPDATE chapters SET sum=?, sum_of=? WHERE id=?", (s, mark, c["id"]))
        cs = self.chapters(book["id"])[:upto]
        for a in range(0, len(cs) - ARC - 3, ARC):
            part = cs[a:a + ARC]
            text = "\n".join(f"{a + n + 1}장 {c['title']}: {c['sum']}" for n, c in enumerate(part))
            mark, had = hashlib.sha1(text.encode()).hexdigest(), self.db.one("SELECT mark FROM arcs WHERE book=? AND first=?", (book["id"], a))
            if not had or had["mark"] != mark:
                self._note(t, f"{a + 1}~{a + ARC}장을 묶는 중")
                s = self._ask(t, "지난 이야기를 줄여 적는 사람이다.", f"{fence('장 요약', cut_to(text, int(self.mind.ctx * 0.6)))}\n\n여덟 장을 700자 안으로 묶는다. 뒤에 다시 쓰일 일 · 관계의 바뀜 · 풀리지 않은 떡밥 · 물건과 상처의 상태를 남긴다. 줄거리만 적는다.", 900)
                self.db.x("INSERT OR REPLACE INTO arcs(book,first,mark,text) VALUES(?,?,?,?)", (book["id"], a, mark, flat(s, 1200)))

    def _sum(self, t, c) -> str:
        ps = chunks([(c["title"] or "본문", c["text"])], int((self.mind.ctx - 1500) * 0.8))
        out = [self._ask(t, "이야기를 간추리는 사람이다.", f"{fence('장 본문', p[0][1])}\n\n이 부분을 500자 안으로 간추린다: 있었던 일 차례 · 인물의 마음과 관계가 바뀐 것 · 새로 나온 이름 · 물건 · 약속 · 떡밥 · 끝날 때 누가 어디에 있는지. 평가 없이 사실만.", 700) for p in ps]
        return flat(" ".join(out), 900 if len(out) == 1 else 1400)

    def _ask(self, t, who, ask, n, hot=0.3) -> str:
        r = self.mind.say([{"role": "system", "content": who + " 한국어로 답한다."}, {"role": "user", "content": ask}], t["stop"], None, n, hot=hot)
        return r["text"].strip()

    # ---------------------------------------------------------------- 본문
    def _body(self, t):
        book, stop = self.row(t["book"]), t["stop"]
        c = self.chapter(book["id"], t["chapter"])
        cs = self.chapters(book["id"])
        k = next(n for n, x in enumerate(cs) if x["id"] == c["id"])
        self._keep(c, "다시 쓰기 전" if t["part"] == "again" else "이어 쓰기 전")
        text = "" if t["part"] == "again" else c["text"]
        if t["part"] == "body" and c["state"] == "done" and text.strip():      # 다 쓴 장을 또 누르면 그만큼 더 이어 쓴다
            goal = len(text) + (t["words"] or max(1500, book["words"] // 2))
        else:
            goal = t["words"] if t["words"] > len(text) + 200 else max(book["words"], len(text) + 800)
        names, start = young(json.loads(book["bible"]).get("people")), len(text)
        self._save(c["id"], text, "run")
        self._sums(t, book, k)
        before = next((x["text"] for x in reversed(cs[:k]) if x["text"].strip()), "")
        self.emit("book", {"id": book["id"], "chapter": c["id"], "part": t["part"], "state": "run", "note": "쓰는 중", "at": len(text), "clear": t["part"] == "again"})
        broke = dry = 0
        while not stop.is_set():
            left = goal - len(text)
            say = self._messages(book, c, k, text, before, t["ask"], left, goal)
            head = Joint(text or before, first=not text)
            got = {"text": "", "at": time.time(), "out": 0, "bad": False, "end": False}

            def on(x):
                new = head.feed(x)
                if not new or got["end"]:
                    return
                got["text"] += new
                m = END.search(got["text"])
                if m:
                    got["text"], got["end"] = got["text"][:m.start()], True
                if bad_book((text + got["text"])[-600:], names):
                    got["bad"] = True
                    halt.set()
                    return
                hold = got["text"].rfind("<", max(0, len(got["text"]) - 6))      # 「<끝>」 이 반쯤 나온 것은 아직 보이지 않는다
                upto = len(got["text"]) if got["end"] or hold < 0 else hold
                if upto > got["out"] and (time.time() - got["at"] > 0.12 or got["end"]):
                    self.emit("book", {"id": book["id"], "chapter": c["id"], "delta": got["text"][got["out"]:upto], "at": len(text) + got["out"]})
                    got["out"] = upto
                    if time.time() - got.get("saved", 0) > 1:
                        got["saved"] = time.time()
                        self._save(c["id"], text + got["text"][:upto], "run")
                    got["at"] = time.time()
                if len(text) + len(got["text"]) > goal * 1.25 + 200 and got["text"][-1:] in _STOPS or got["end"]:
                    halt.set()
            halt = Either(stop)
            r = self.mind.say(say, halt, on, self._room_out(left), whole=False)
            on(head.rest())
            if got["bad"]:
                self._save(c["id"], text, "stopped")
                raise Say(SAY)
            new, over = got["text"], halt.own.is_set() and not stop.is_set()
            if r["why"] == "loop":
                new = unloop(new)
            if r["why"] in ("length", "yield", "down", "loop") or over and not got["end"]:
                new = whole(new)      # 반쯤 나온 문장은 버리고 온전한 문장에서 잇는다
            if got["end"]:
                new = new.rstrip()
            if stop.is_set():      # 멈춤은 쓴 데까지 그대로 남긴다
                text += got["text"]
                self._save(c["id"], text, "stopped")
                raise Halt()
            text += new
            self._save(c["id"], text, "run")
            self.emit("book", {"id": book["id"], "chapter": c["id"], "at": len(text), "trim": True, "words": len(text)})
            if r["why"] == "down":
                broke += 1
                if broke > 3:
                    raise Say("두뇌 엔진(올라마)과의 연결이 끊겨 여기서 멈췄습니다. 쓴 데까지 남아 있으니 올라마를 켜신 뒤 다시 누르면 이어 씁니다")
                self._note(t, "두뇌 엔진이 끊겨 다시 잇는 중")
                self.wake()
                stop.wait(min(5, broke))
                continue
            if r["why"] == "yield":
                self._note(t, "말씀이 먼저라 잠시 비켰습니다. 끝나면 이어 씁니다")
                continue
            dry = dry + 1 if len(new.strip()) < 30 else 0
            if dry >= 3:
                if len(text) - start < 30:
                    raise Say("두뇌가 빈 글을 내서 여기서 멈췄습니다. 다시 누르거나 다른 두뇌를 끼우면 이어 씁니다")
                break
            broke = 0
            if len(text) >= goal * 0.92 and (got["end"] or over or text[-1:] in _STOPS) or got["end"] and len(text) >= goal * 0.6:
                break
        if stop.is_set():
            raise Halt()
        text = text.rstrip() + "\n"
        self._save(c["id"], text, "done")
        self._sums(t, book, k + 1)
        return {"repeats": repeats(text)[:8]}

    def _room_out(self, left) -> int:
        """이번에 쓸 토큰. 문맥의 3할까지."""
        return int(max(400, min(self.mind.ctx * 0.3, left * 1.0 + 500)))

    def _messages(self, book, c, k, text, before, ask, left, goal) -> list:
        out = self._room_out(left)
        room = int((self.mind.ctx - out) * 0.88)
        sys = WRITER.format(form=FORM.get(book["kind"], "장면으로 보여 주는 소설 문장으로 쓴다."))
        often = repeats(text[-20000:])[:6]
        plan = cut_to(c["plan"], int(room * 0.12))
        tell = f"지금 쓰는 장: {k + 1}장 {c['title']}\n" + (f"이 장의 장면표:\n{plan}\n" if plan else "") + (f"이번에 특히: {cut_to(ask, int(room * 0.08))}\n" if ask else "") + \
            (f"자주 나온 표현이라 이번에는 다르게: {', '.join(x['text'] for x in often)}\n" if often else "") + f"이 장은 모두 {goal}자쯤, 지금까지 {len(text)}자. 앞으로 {max(200, left)}자쯤 더." + \
            (" 이제 장을 닫는 쪽으로 간다." if left < goal * 0.25 else "")
        room -= tokens(sys) + tokens(tell) + 120
        tail_room = max(600, int(room * 0.42))
        tail = cut_to(text if len(text) > 200 else before + "\n\n" + text if before else text, tail_room, tail=True)
        ctx = self.context(book, c, room - tokens(tail), tail, ask)
        now_ = f"\n\n[바로 앞 원문{'' if text else '(앞 장의 끝. 이제 새 장을 연다)'}]\n{tail}" if tail.strip() else "\n\n(작품의 첫 줄부터 쓴다)"
        return [{"role": "system", "content": sys}, {"role": "user", "content": ctx + now_ + "\n\n---\n" + tell + "\n바로 다음 글자부터 본문만 이어 쓴다."}]

    # ---------------------------------------------------------------- 고른 곳만
    def _fix(self, t):
        book, c = self.row(t["book"]), self.chapter(t["book"], t["chapter"])
        text = c["text"]
        try:
            a, b = max(0, int(t["span"][0])), min(len(text), int(t["span"][1]))
        except (TypeError, ValueError):
            raise Say("고칠 곳을 드래그해 고르면 그곳만 다시 씁니다") from None
        if b - a < 1:
            raise Say("고칠 곳을 드래그해 고르면 그곳만 다시 씁니다")
        self._note(t, "고른 곳을 다시 쓰는 중")
        old, room = text[a:b], int(self.mind.ctx * 0.6)
        if tokens(old) > self.mind.ctx * 0.3:
            raise Say("고른 곳이 길어 한 번에 담지 못했습니다. 반으로 나눠 고르면 다시 씁니다")
        around = room - tokens(old) * 2
        ctx = self.context(book, c, int(around * 0.5), text[max(0, a - 3000):b], t["ask"])
        q = f"{ctx}\n\n[앞 원문]\n{cut_to(text[:a], int(around * 0.25), True)}\n\n[고칠 곳]\n{old}\n\n[뒤 원문]\n{cut_to(text[b:], int(around * 0.15))}\n\n---\n[고칠 곳]만 새로 쓴다. 어떻게: {t['ask'] or '더 자연스럽고 생생하게'}\n앞뒤 원문과 자연스럽게 이어지게, 분량은 비슷하게({len(old)}자쯤). 고친 글만 적는다."
        r = self.mind.say([{"role": "system", "content": WRITER.format(form=FORM.get(book["kind"], ""))}, {"role": "user", "content": q}], t["stop"], None, int(tokens(old) * 1.8 + 400))
        new = END.sub("", r["text"]).strip()
        new = overlap(text[:a], new)
        k = tail_overlap(new, text[b:])
        new = new[:len(new) - k] if k else new
        if not new.strip():
            raise Say("두뇌가 빈 글을 내서 원문을 그대로 두었습니다. 다시 누르면 한 번 더 씁니다")
        new = old[:len(old) - len(old.lstrip())] + new.strip() + old[len(old.rstrip()):]
        self._kids(json.loads(book["bible"]), text[max(0, a - 300):a] + new + text[b:b + 300])
        self._keep(c, "고른 곳을 고치기 전")
        self._save(c["id"], text[:a] + new + text[b:], c["state"] if c["state"] != "run" else "done")
        return {"fixed": {"from": a, "to": a + len(new), "text": new}}

    # ---------------------------------------------------------------- 짜임
    def _bible(self, t):
        book, cur = self.row(t["book"]), {}
        cur = json.loads(book["bible"])
        self._note(t, "설정집을 짓는 중")
        o = read_json(self._ask(t, "이야기의 설정집을 짓는 작가다.", f"작품: {book['title']} ({KINDS.get(book['kind'])})\n지금 설정집:\n{cut_to(js(cur), int(self.mind.ctx * 0.3))}\n줄거리:\n{cut_to(book['outline'], int(self.mind.ctx * 0.15))}\n\n시킨 것: {t['ask'] or '비어 있는 칸을 채운다'}\n\n"
                                "이미 있는 것은 살리고 채운다. JSON 하나만 답한다:\n{\"people\":[{\"name\":\"\",\"age\":\"\",\"about\":\"바라는 것 · 약점 · 겉모습\",\"talk\":\"말투와 버릇말\"}],\"world\":\"때와 곳\",\"rules\":[\"이 세계에서 어기면 안 되는 것\"],\"threads\":[{\"text\":\"떡밥\",\"open\":true}]}", 3500, 0.7))
        if not isinstance(o, dict):
            raise Say("두뇌의 답을 설정집 꼴로 읽는 데서 멈췄습니다. 다시 누르면 한 번 더 짓습니다")
        new = bible_of(o, cur)
        self._kids(new, js(new))
        self.db.x("UPDATE books SET bible=? WHERE id=?", (js(new), book["id"]))

    def _outline(self, t):
        book = self.row(t["book"])
        self._note(t, "줄거리를 짜는 중")
        n = t["words"] if 0 < t["words"] < 400 else 0
        q = f"[설정집]\n{bible_text(json.loads(book['bible']), book['outline'] + t['ask'], int(self.mind.ctx * 0.35))}\n\n[지금 줄거리]\n{cut_to(book['outline'], int(self.mind.ctx * 0.2))}\n\n시킨 것: {t['ask'] or '처음부터 끝까지 줄거리를 짠다'}\n\n" + \
            (f"모두 {n}장. " if n else "장 수는 이야기에 맞게. ") + "JSON 하나만 답한다:\n{\"outline\":\"처음 · 가운데 · 끝을 800자쯤\",\"chapters\":[{\"title\":\"장 제목\",\"plan\":\"이 장에서 벌어지는 일 2~3문장\"}]}"
        o = read_json(self._ask(t, "긴 이야기의 뼈대를 세우는 작가다.", q, int(min(self.mind.ctx * 0.4, 6000)), 0.7))
        if not isinstance(o, dict) or not o.get("outline") and not o.get("chapters"):
            raise Say("두뇌의 답을 줄거리 꼴로 읽는 데서 멈췄습니다. 다시 누르면 한 번 더 짭니다")
        text, rows = str(o.get("outline") or book["outline"]), [c for c in o.get("chapters") or [] if isinstance(c, dict)]
        self._kids(json.loads(book["bible"]), text, *[f"{c.get('title')}\n{c.get('plan')}" for c in rows])
        self.db.x("UPDATE books SET outline=? WHERE id=?", (text, book["id"]))
        have = self.chapters(book["id"])      # 이미 글이 있는 장은 그대로, 빈 장만 새 뼈대로
        for k, c in enumerate(rows):
            if k < len(have):
                if not have[k]["text"].strip():
                    self.db.x("UPDATE chapters SET title=?, plan=? WHERE id=?", (flat(c.get("title"), 120), str(c.get("plan") or "")[:20000], have[k]["id"]))
            else:
                self.db.x("INSERT INTO chapters(book,pos,title,plan,updated_at) VALUES(?,?,?,?,?)", (book["id"], (have[-1]["pos"] if have else 0) + k - len(have) + 1, flat(c.get("title"), 120), str(c.get("plan") or "")[:20000], now()))

    def _plan(self, t):
        book, c = self.row(t["book"]), self.chapter(t["book"], t["chapter"])
        self._note(t, "장면표를 짜는 중")
        s = self._ask(t, "장마다 장면표를 짜는 작가다.", f"{self.context(book, c, int(self.mind.ctx * 0.6), '', t['ask'])}\n\n이 장: {c['title']}\n지금 적힌 것: {cut_to(c['plan'], 1500)}\n시킨 것: {t['ask'] or '이 장의 장면을 4~8개로 나눈다'}\n\n장면마다 한 줄: 번호. 곳과 때 — 누가 무엇을 바라고 무엇이 막는지 — 끝에 무엇이 달라지는지. 장면표만 적는다.", 1500, 0.6)
        if not s:
            raise Say("두뇌가 빈 답을 내서 여기서 멈췄습니다. 다시 누르면 한 번 더 짭니다")
        self._kids(json.loads(book["bible"]), s)
        self.db.x("UPDATE chapters SET plan=? WHERE id=?", (s, c["id"]))

    def _check(self, t):
        """앞뒤 맞춤: 장마다 설정집 · 지난 장과 견줘 어긋난 곳. 되풀이 표현은 세어서."""
        book, out = self.row(t["book"]), []
        cs = [c for c in self.chapters(book["id"]) if c["text"].strip()]
        self._sums(t, book, 10 ** 6)
        for n, c in enumerate(cs):
            self._note(t, f"앞뒤를 맞춰 보는 중 {n + 1}/{len(cs)}")
            room = int((self.mind.ctx - 1500) * 0.85)
            ctx = self.context(book, c, int(room * 0.4), c["text"], t["ask"])
            for p in chunks([("본문", c["text"])], int(room * 0.52)):
                o = read_json(self._ask(t, "원고의 앞뒤를 맞춰 보는 편집자다.", f"{ctx}\n\n{fence('이번 장', p[0][1])}\n\n이번 장에서 설정집이나 지난 장과 어긋나는 것만 찾는다(이름 · 나이 · 말투 · 때와 곳 · 물건 · 이미 있었던 일). {t['ask']}\nJSON 배열만: [{{\"where\":\"원문 그대로 20자\",\"why\":\"무엇과 어긋나는지\",\"how\":\"어떻게 고치면 되는지\"}}] 없으면 []", 1200))
                for x in o if isinstance(o, list) else []:
                    if isinstance(x, dict) and x.get("why"):
                        w = str(x.get("where") or "")
                        at = c["text"].find(w) if w else -1
                        out.append({"chapter": c["id"], "title": c["title"], "where": flat(w, 80), "why": flat(x["why"], 300), "how": flat(x.get("how"), 300), "from": at if at >= 0 else None, "to": at + len(w) if at >= 0 else None})
        rep = repeats("\n".join(c["text"] for c in cs))[:30]
        self.db.set(f"check:{book['id']}", {"time": now(), "found": out, "repeats": rep})
        return {"found": out, "repeats": rep}

    def checked(self, i) -> dict:
        return self.db.get(f"check:{int(i)}", {"time": 0, "found": [], "repeats": []})

    # ---------------------------------------------------------------- 그림 · 영상으로
    def cuts(self, i, c, ask="", stop=None) -> dict:
        """이 장을 컷 표로 {cuts:[{n, sec, shot, camera, light, color, what, say, prompt}]}. 작업대와 사진관이 그대로 받는 꼴."""
        book, r = self.row(i), self.chapter(i, c)
        if not book or not r or not (r["text"].strip() or r["plan"].strip()):
            raise Say("글이나 장면표가 있는 장을 고르면 컷 표로 바꿉니다")
        self._kids(json.loads(book["bible"]), ask)
        stop, room = stop or threading.Event(), int((self.mind.ctx - 3600) * 0.85)
        people = bible_text({"people": json.loads(book["bible"]).get("people")}, r["text"], int(room * 0.25))
        t = self.mind.say([{"role": "system", "content": "소설을 영상 컷으로 옮기는 감독이다."}, {"role": "user", "content": f"{people}\n\n{fence('장 본문', cut_to(r['text'] or r['plan'], int(room * 0.65)))}\n\n시킨 것: {ask or '가장 볼만한 장면을 8~14컷으로'}\n\nJSON 배열만: [{{\"sec\":3,\"shot\":\"샷 크기\",\"camera\":\"움직임\",\"light\":\"빛\",\"color\":\"색\",\"what\":\"보이는 일\",\"say\":\"대사\",\"prompt\":\"영어 그림 프롬프트. 인물의 겉모습을 매번 그대로 적는다\"}}]"}], stop, None, 3500, hot=0.5)["text"]
        o = [x for x in (read_json(t) or []) if isinstance(x, dict)]
        if not o:
            raise Say("두뇌의 답을 컷 표로 읽는 데서 멈췄습니다. 다시 누르면 한 번 더 나눕니다")
        out, at = [], 0.0
        for n, x in enumerate(o[:60]):
            try:
                sec = max(0.5, min(30.0, float(x.get("sec") or 3)))
            except (TypeError, ValueError):
                sec = 3.0
            row = dict({"n": n + 1, "start": round(at, 2), "end": round(at + sec, 2), "sec": sec}, **{k: flat(x.get(k), 1500) for k in ("shot", "camera", "light", "color", "what", "say", "prompt")})
            at += sec
            out.append(row)
        for x in out:
            guard(x["prompt"], x["what"], window=0)
        return {"title": f"{book['title']} · {r['title']}", "cuts": out}

    def export(self, i, fmt) -> dict:
        b = self.row(i)
        if not b:
            raise Say("그 작품을 찾는 데서 멈췄습니다. 목록에서 다시 고르면 됩니다")
        cs = [{"title": c["title"] or f"{n + 1}장", "text": c["text"]} for n, c in enumerate(self.chapters(i)) if c["text"].strip()]
        if not cs:
            raise Say("아직 쓴 글이 없습니다. 한 장이라도 쓰면 내보냅니다")
        return self.export_({"title": b["title"], "kind": b["kind"], "id": b["id"]}, cs, fmt)


# ---------------------------------------------------------------- 이음매
class Either:
    """주인의 멈춤이거나, 이쪽에서 그만 쓰게 한 것."""

    def __init__(self, stop):
        self.stop, self.own = stop, threading.Event()

    def is_set(self):
        return self.own.is_set() or self.stop.is_set()

    def set(self):
        self.own.set()

    def wait(self, sec):
        return self.stop.wait(sec)


class Joint:
    """새로 나온 글의 첫머리를 잠깐 붙들고, 앞 글과 겹친 데를 걷어 낸 뒤 흘린다."""

    HOLD = 420

    def __init__(self, tail, first=False):
        self.tail, self.buf, self.open, self.first = tail[-6000:], "", False, first

    def feed(self, t) -> str:
        if self.open:
            return t
        self.buf += t
        if len(self.buf) < self.HOLD and not END.search(self.buf):
            return ""
        return self.rest()

    def rest(self) -> str:
        if self.open:
            return ""
        self.open, t = True, re.sub(r"^\s*(?:```\w*\s*|\(?이어서\)?\s*[:.]?\s*\n|본문\s*[:：]\s*|\[[^\]\n]{1,30}\]\s*\n|(?:#+\s*)?제?\s*\d+\s*장[^\n]{0,40}\n+)+", "", self.buf)
        t = overlap(self.tail, t)
        if self.first:
            return t.lstrip()
        return joint(self.tail, t)


def joint(tail, t) -> str:
    """두 글 사이의 띄어쓰기와 줄."""
    if not t.strip() or not tail:
        return t
    if tail[-1].isspace():
        return t.lstrip() if tail.endswith("\n") else t.lstrip(" ")
    if t[0].isspace():
        return t
    if tail[-1] in ".!?…”’」』\"'":      # 문장이 끝난 뒤. 앞 글이 대사면 새 줄로
        return ("\n\n" if tail[-1] in "”」\"" or t[0] in "“「\"" else " ") + t
    return t


def _norm(t) -> tuple:
    """공백과 따옴표 모양을 뺀 글과 원래 자리."""
    out, at = [], []
    for i, ch in enumerate(t):
        if ch.isspace():
            continue
        out.append({"“": '"', "”": '"', "‘": "'", "’": "'", "…": "."}.get(ch, ch))
        at.append(i)
    return "".join(out), at


def overlap(tail, new) -> str:
    """new 의 첫머리가 tail 의 끝과 겹치거나 tail 을 다시 적은 것이면 그만큼 뗀다. 한두 글자만 다르게 다시 적은 것도 본다."""
    a, _ = _norm(tail[-6000:])
    b, at = _norm(new[:3000])
    if not a or not b:
        return new
    for n in range(min(len(a), len(b)), 5, -1):      # ① 끝과 처음이 똑같이 겹침
        if a.endswith(b[:n]):
            return new[at[n - 1] + 1:]
    if len(b) >= 16:      # ② 조금 앞에서부터 다시 적음: 첫 16자가 앞 글에 있으면 어디까지 같은지
        i = a.rfind(b[:16])
        if i >= 0:
            n = 16
            while n < len(b) and i + n < len(a) and a[i + n] == b[n]:
                n += 1
            if i + n >= len(a) - 2 or n >= 40:
                return new[at[n - 1] + 1:]
    m = re.match(r"\s*[^\n.!?…]{10,200}[.!?…]+[\"”’」』]?", new)      # ③ 마지막 문장을 조금 고쳐 다시 적음
    if m:
        last = re.findall(r"[^\n.!?…]{8,}[.!?…]+[\"”’」』]?", tail[-600:])[-2:]
        s, words = _norm(m.group(0))[0], lambda t: set(re.findall(r"[가-힣A-Za-z0-9]+", t))
        for x in last:
            y, a, b = _norm(x)[0], words(x), words(m.group(0))
            if (a <= b or b <= a) and difflib.SequenceMatcher(None, y, s, False).ratio() > 0.8:      # 낱말을 더하거나 뺀 것만. 낱말이 바뀐 문장은 새 문장이다
                return overlap(tail, new[m.end():]) if x is not last[-1] else new[m.end():]
    return new


def tail_overlap(new, after) -> int:
    """new 의 끝이 뒤 원문의 처음을 다시 적었으면 그 길이."""
    a, at = _norm(new)
    b, _ = _norm(after[:3000])
    for n in range(min(len(a), len(b)), 5, -1):
        if a.endswith(b[:n]):
            return len(new) - at[len(a) - n]
    return 0


def whole(t) -> str:
    """마지막 온전한 문장까지. 문장이 하나도 안 끝났으면 그대로 버린다."""
    m = None
    for m in re.finditer(r"[.!?…]+[\"”’」』)]*(?=\s|$)|[”」』](?=\s*\n|$)|\n", t):
        pass
    return t[:m.end()].rstrip(" ") if m else ""


def unloop(t) -> str:
    """끝에 똑같이 이어진 토막은 하나만 남긴다."""
    for p in range(1, 401):
        u = t[-p:]
        if len(t) > 3 * p and t[-2 * p:-p] == u and t[-3 * p:-2 * p] == u:
            while t.endswith(u + u):
                t = t[:-p]
            return t
    return t


def repeats(t, n=3) -> list:
    """유난히 자주 나온 표현 [{text, count}]. 낱말 셋씩 묶어 센다."""
    c = collections.Counter()
    for s in re.split(r"[.!?…\n\"“”「」]+", t):
        w = re.findall(r"[가-힣A-Za-z0-9]+", s)
        c.update(" ".join(w[i:i + n]) for i in range(len(w) - n + 1))
    need = max(3, len(t) // 12000 + 2)
    out, seen = [], set()
    for x, k in c.most_common(200):
        if k < need or len(x) < 7:
            continue
        ws = set(x.split())
        if any(len(ws & o) >= 2 for o in seen):      # 이어진 한 표현의 다른 토막
            continue
        seen.add(frozenset(ws))
        out.append({"text": x, "count": k})
    return out


# ---------------------------------------------------------------- 설정집
def bible_of(new, old=None) -> dict:
    """글이든 표든 받아 한 꼴로. 넣은 칸만 바꾼다."""
    out = dict(old or {})
    if isinstance(new, str):
        return dict(out, note=new[:100000])
    for k, v in (new or {}).items() if isinstance(new, dict) else []:
        k = next((e for e, ko in BIBLE.items() if k in (e, ko)), k)
        if k in ("people", "threads") and isinstance(v, list):
            v = [x if isinstance(x, dict) else {"name" if k == "people" else "text": str(x)} for x in v if x]
        out[str(k)[:40]] = v
    if len(js(out)) > 400000:
        raise Say("설정집이 아주 길어 담는 데서 멈췄습니다. 줄거리나 장면표로 나눠 적으면 됩니다")
    return out


def _lines(k, v) -> list:
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                if k == "threads" and x.get("open") is False:
                    continue
                name = str(x.get("name") or x.get("text") or "")
                out.append(name + "".join(f" · {b}" for a, b in ((a, b if isinstance(b, str) else js(b)) for a, b in x.items() if a not in ("name", "text", "open")) if b and b != '""'))
            else:
                out.append(str(x))
        return [x for x in out if x.strip()]
    return [x for x in (v if isinstance(v, str) else js(v)).split("\n") if x.strip()] if v else []


def bible_text(bible, near, room) -> str:
    """설정집에서 이번에 쓰일 것부터 room 토큰만큼. 이름이 가까운 글에 나온 인물이 먼저, 나머지 인물은 한 줄로."""
    out, left = [], room
    for k in [*BIBLE, *[x for x in bible if x not in BIBLE]]:
        ls = _lines(k, bible.get(k))
        if not ls:
            continue
        if k in ("people", "note"):
            hot = lambda x: any(w in near for w in re.findall(r"[가-힣A-Za-z]{2,}", x[:24])[:2])      # noqa: E731
            ls = sorted(ls, key=lambda x: not hot(x))
        share, used = left * (0.62 if k == "people" else 0.5), 0
        got = []
        for x in ls:
            n = tokens(x)
            if used + n > share:
                x = cut_to(x, min(40, max(0, int(share - used) - 4)))
                n = tokens(x) if x else 0
                if not x or used + n > share:
                    break
            got.append("- " + x)
            used += n + 2
        if got:
            out.append(f"{BIBLE.get(k, k)}:\n" + "\n".join(got))
            left -= used + 8
    return "\n".join(out)
