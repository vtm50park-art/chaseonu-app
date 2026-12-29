# -*- coding: utf-8 -*-
"""보관함 — 만든 것과 받은 것이 저절로 자리를 찾는다.

- 파일은 보관함/사진|영상|소리|글|문서|받은 것/2026-12/날짜_제목_번호 에 놓인다. 원본과 같은 드라이브면 한 몸(하드 링크)이라 자리를 더 쓰지 않고, 아니면 베낀다. 원래 자리의 파일은 건드리지 않는다.
- 같은 파일(지문이 같은 것)은 한 번만.
- 들어올 때 프롬프트 · 말씀 · 파일 이름으로 바로 찾을 수 있고, 한가할 때 보는 눈이 제목 · 한 줄 설명 · 이름표를 붙인다. 말씀이 오면 바로 비킨다.
- 찾기: 글자 두 개씩(FTS5) + 「지난주」「영상」「받은」 같은 말 알아듣기 + 뜻 모델이 있으면 뜻으로도.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from array import array

from .common import IMG, SAY, Halt, Say, bad, fence, flat, free_name, grams, guard, js, kind_of, now, read_json, run

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT, sha TEXT NOT NULL UNIQUE, src TEXT NOT NULL DEFAULT '', path TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, line TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]',
  tool TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', prompt TEXT NOT NULL DEFAULT '', talk TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL DEFAULT 'made', conv INTEGER NOT NULL DEFAULT 0,
  size INTEGER NOT NULL DEFAULT 0, thumb TEXT NOT NULL DEFAULT '', named INTEGER NOT NULL DEFAULT 0, hand INTEGER NOT NULL DEFAULT 0, gone INTEGER NOT NULL DEFAULT 0, hide INTEGER NOT NULL DEFAULT 0, vec BLOB, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS items_at ON items(gone, hide, at DESC, id DESC);
CREATE INDEX IF NOT EXISTS items_named ON items(named, gone);
CREATE VIRTUAL TABLE IF NOT EXISTS item_words USING fts5(title, tags, body, tokenize="unicode61 remove_diacritics 0");
CREATE TABLE IF NOT EXISTS shelves (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, hand INTEGER NOT NULL DEFAULT 0, UNIQUE(name, kind));
CREATE TABLE IF NOT EXISTS shelf_items (shelf INTEGER NOT NULL, item INTEGER NOT NULL, PRIMARY KEY(shelf, item)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS shelf_items_item ON shelf_items(item);
"""
FOLDER = {"image": "사진", "video": "영상", "audio": "소리", "text": "글", "doc": "문서", "file": "문서"}
KIND_WORD = [("video", r"영상|동영상|비디오|뮤비|클립|쇼츠|릴스"), ("image", r"사진|그림|이미지|화보|스틸|썸네일|포스터"), ("audio", r"소리|음악|노래|음원|목소리|녹음|효과음"), ("text", r"글|원고|소설|대본|가사"), ("doc", r"문서|서류|pdf|피디에프|엑셀|워드|피피티|한글\s*파일")]
SHELF_KO = {"work": "작업", "who": "인물", "scene": "장면", "hand": "내 책꽂이"}
_FILL = re.compile(r"(?<![가-힣])(?:찾아\s*(?:줘|주세요|줄래|봐|보자)?|보여\s*(?:줘|주세요|줄래)?|꺼내\s*(?:줘|주세요)?|어디\s*(?:있어|있지|갔어|뒀어)?|있(?:어|나|지|던|는)\S*|좀|그때|그거|저번에|전에|예전에|만들었던|만들어\s*둔|만든|만들던|그린|그렸던|뽑은|뽑았던|찍은|나오는|나온|들어간|관련(?:된)?|파일|거|것)(?![가-힣])")
_SKIP = {"desk", "thumbs", "small"}
NAME_ASK = """보관함에 넣을 것이다. 아래 자료와 그림을 보고 JSON 하나만 답한다.
{"title":"알아보기 쉬운 제목(한국어 4~18자)","line":"무엇인지 한 줄(60자까지)","tags":["찾을 때 쓸 낱말 4~10개: 옷 · 색 · 곳 · 물건 · 분위기 · 빛"],"who":["자료에 이름이 적힌 인물"],"scene":"장면을 묶을 짧은 이름(예: 밤 골목)"}"""


class Archive:
    def __init__(self, db, mind, ff, files, emit, log, root, tmp, house=None, skip=(), idle=20.0):
        """house = 집의 대화 저장소(읽기만). skip = 넣지 않을 폴더들."""
        self.db, self.mind, self.ff, self.files, self.emit, self.log, self.root, self.tmp, self.house, self.idle = db, mind, ff, files, emit, log, root, tmp, house, idle
        self.inner = lambda p: False      # 집이 일하다 만든 것(중간 그림 · 견본)인가. wire.py 가 끼운다
        self.skip = [os.path.realpath(p) + os.sep for p in [root, tmp, *skip] if p]
        self.stop, self.lock, self.quiet, self.mat, self.mat_at = threading.Event(), threading.RLock(), time.time(), None, -1

    # ---------------------------------------------------------------- 뒤에서
    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="archive").start()

    def close(self):
        self.stop.set()

    def _loop(self):
        while not self.stop.wait(2):
            try:
                if self.mind.busy():
                    self.quiet = time.time()
                if self.house:
                    self.sweep()
                if time.time() - self.quiet > self.idle:
                    if not self.name_one():
                        self.mind.rested()
            except Halt:
                self.quiet = time.time()
            except Say:      # 두뇌가 아직 없거나 메모리가 모자람. 넣는 것과 찾는 것은 그대로 된다
                self.quiet = time.time() + 100
            except Exception as e:  # noqa
                self.log("archive_fail", err=type(e).__name__)
                self.stop.wait(20)

    def sweep(self, most=50) -> int:
        """집의 파일 장부(files)에 새로 적힌 것을 넣는다. 다른 방이 따로 부르지 않아도 모인다."""
        at = self.db.get("sweep", 0)
        rows = self.house.q("SELECT rowid AS i, * FROM files WHERE rowid>? ORDER BY rowid LIMIT ?", (at, most))
        for r in rows:
            p = r["path"]
            if os.path.isfile(p) and not any(os.path.realpath(p).startswith(s) for s in self.skip) and kind_of(p) != "file" and not self.inner(p):
                if abs(time.time() - os.path.getmtime(p)) < 1.0:      # 아직 적는 중일 수 있다
                    return 0
                try:
                    self.add(p, at=r["created_at"], **self._from(r))
                except Say:
                    pass
            self.db.set("sweep", r["i"])
            if self.stop.is_set():
                break
        return len(rows)

    def _from(self, r) -> dict:
        """어느 대화의 무슨 말씀에서 나온 것인가: 도구 · 프롬프트 · 말씀."""
        like = f"%/media/{r['name']}%"
        m = self.house.one("SELECT * FROM messages WHERE created_at BETWEEN ? AND ? AND (tools LIKE ? OR files LIKE ?) ORDER BY id DESC LIMIT 1", (r["created_at"] - 90000, r["created_at"] + 90000, like, like))
        if not m:
            return {"title": r["title"], "origin": "got" if "attachments" in r["path"].replace("\\", "/").split("/") else "made"}
        c = self.house.one("SELECT title FROM conversations WHERE id=?", (m["conv_id"],))
        work = c["title"] if c else ""
        if m["role"] == "user":
            return {"title": r["title"], "talk": m["content"][:2000], "origin": "got", "conv": m["conv_id"], "work": work}
        ask = self.house.one("SELECT content FROM messages WHERE conv_id=? AND id<? AND role='user' ORDER BY id DESC LIMIT 1", (m["conv_id"], m["id"]))
        tool = next((t for t in json.loads(m["tools"] or "[]") if "/media/" + r["name"] in (t.get("media") or [])), {})
        args = {}
        for s in json.loads(m["steps"] or "[]"):
            for x in s.get("tool_calls") or []:
                f = x.get("function") or {}
                a = f.get("arguments") if isinstance(f.get("arguments"), dict) else {}
                a = a.get("args") if f.get("name") == "use_tool" and isinstance(a.get("args"), dict) else a
                if tool.get("name") in (f.get("name"), (f.get("arguments") or {}).get("name") if isinstance(f.get("arguments"), dict) else None):
                    args = a
        return {"title": "", "tool": str(tool.get("label") or tool.get("name") or ""), "model": str(args.get("model") or ""), "prompt": str(args.get("prompt") or args.get("text") or args.get("script") or "")[:4000],
                "talk": (ask["content"] if ask else "")[:2000], "origin": "made", "conv": m["conv_id"], "work": work}

    # ---------------------------------------------------------------- 넣기
    def add(self, path, title="", tool="", model="", prompt="", talk="", origin="made", tags=(), body="", conv=0, work="", at=None) -> dict:
        """한 개 넣기. 같은 파일이 이미 있으면 그것을 돌려준다(이름표만 더한다)."""
        if not os.path.isfile(path):
            raise Say("그 자리에 파일이 없어 넣는 데서 멈췄습니다")
        guard(title, " ".join(map(str, tags)), window=0)
        guard(prompt, window=0)
        guard(body[:200000], talk)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(4 << 20), b""):
                h.update(b)
                if self.stop.is_set():
                    raise Halt()
        sha, at, kind = h.hexdigest(), int(at or now()), kind_of(path)
        with self.lock:
            r = self.db.one("SELECT * FROM items WHERE sha=?", (sha,))
            if r:
                if r["gone"]:
                    return self.public(r)
                more = [t for t in map(str, tags) if t not in json.loads(r["tags"])]
                if more or prompt and not r["prompt"] or talk and not r["talk"]:
                    self.db.x("UPDATE items SET tags=?, prompt=CASE WHEN prompt='' THEN ? ELSE prompt END, talk=CASE WHEN talk='' THEN ? ELSE talk END WHERE id=?", (js(json.loads(r["tags"]) + more), prompt[:4000], talk[:2000], r["id"]))
                    self._index(r["id"])
                return self.public(self.db.one("SELECT * FROM items WHERE id=?", (r["id"],)))
            name = flat(title, 80) or flat(re.sub(r"^\s*(?:에서|좀|그럼)\s*", "", talk), 24) or flat(prompt, 40) or os.path.splitext(os.path.basename(path))[0]
            i = self.db.x("INSERT INTO items(sha,src,path,kind,title,tags,tool,model,prompt,talk,body,origin,conv,size,at) VALUES(?,?,'',?,?,?,?,?,?,?,?,?,?,?,?)",
                          (sha, os.path.realpath(path), kind, name, js([str(t)[:40] for t in tags][:30]), tool[:80], model[:120], prompt[:4000], talk[:2000], body[:200000], origin, int(conv or 0), os.path.getsize(path), at))
        try:
            p = self._place(path, i, name, kind, origin, at)
            self.db.x("UPDATE items SET path=? WHERE id=?", (p, i))
        except OSError:
            self.db.x("DELETE FROM items WHERE id=?", (i,))
            raise Say("보관함 폴더에 놓는 데서 멈췄습니다. 디스크 자리를 본 뒤 다시 누르면 됩니다") from None
        if kind == "video" and self.ff.exe:
            t = os.path.join(self.tmp, "thumbs", f"{i}.jpg")
            os.makedirs(os.path.dirname(t), exist_ok=True)
            if self.ff.shot(p, 1.0, t, 640, self.stop) or self.ff.shot(p, 0, t, 640, self.stop):
                self.db.x("UPDATE items SET thumb=? WHERE id=?", (t, i))
        if work:
            self._shelve(i, work, "work")
        self._index(i)
        self.emit("archive", {"id": i})
        return self.public(self.db.one("SELECT * FROM items WHERE id=?", (i,)))

    def _place(self, path, i, name, kind, origin, at) -> str:
        d = os.path.join(self.root, "받은 것" if origin == "got" else FOLDER[kind], time.strftime("%Y-%m", time.localtime(at)))
        os.makedirs(d, exist_ok=True)
        p = free_name(d, f"{time.strftime('%Y-%m-%d', time.localtime(at))}_{flat(name, 40)}_{i}", os.path.splitext(path)[1].lower())
        try:
            os.link(path, p)
        except OSError:      # 다른 드라이브
            if shutil.disk_usage(d).free < os.path.getsize(path) + (1 << 30):
                raise
            shutil.copy2(path, p)
        return p

    def _index(self, i):
        r = self.db.one("SELECT * FROM items WHERE id=?", (i,))
        shelves = " ".join(x["name"] for x in self.db.q("SELECT s.name FROM shelves s JOIN shelf_items x ON x.shelf=s.id WHERE x.item=?", (i,)))
        self.db.many([("DELETE FROM item_words WHERE rowid=?", (i,)),
                      ("INSERT INTO item_words(rowid,title,tags,body) VALUES(?,?,?,?)", (i, " ".join(grams(r["title"] + " " + r["line"])), " ".join(grams(" ".join(json.loads(r["tags"])) + " " + shelves)),
                                                                                       " ".join(grams(" ".join((r["prompt"], r["talk"], r["tool"], r["model"], os.path.basename(r["src"]), r["body"][:60000]))))))])

    def told(self, path, text):
        """보기와 읽기에서 나온 글을 그 파일에 붙여 둔다(내용으로 찾히게)."""
        r = self.db.one("SELECT id FROM items WHERE src=? OR path=?", (os.path.realpath(path),) * 2)
        if r and text:
            self.db.x("UPDATE items SET body=? WHERE id=?", (text[:200000], r["id"]))
            self._index(r["id"])

    # ---------------------------------------------------------------- 이름 붙이기(한가할 때 하나씩)
    def name_one(self) -> bool:
        r = self.db.one("SELECT * FROM items WHERE named=0 AND gone=0 AND hide=0 ORDER BY id DESC LIMIT 1")
        if not r:
            return self._vecs()
        ims = []
        if self.mind.eyes():
            for p in ([r["path"]] if r["kind"] == "image" else [r["thumb"]] if r["thumb"] else []):
                b = self._small(p)
                ims += [b] if b else []
        facts = "\n".join(f"{k}: {flat(v, 1500)}" for k, v in (("종류", FOLDER[r["kind"]]), ("지금 이름", r["title"]), ("만들 때 쓴 글", r["prompt"]), ("그때 말씀", r["talk"]), ("속글", self._words(r))) if v)
        if not ims and not (r["prompt"] or r["talk"] or r["body"] or r["kind"] in ("text", "doc")):
            self.db.x("UPDATE items SET named=1 WHERE id=?", (r["id"],))
            return True
        msg = {"role": "user", "content": fence("보관할 것", facts) + "\n\n" + NAME_ASK}
        t = self.mind.see(ims, msg["content"], self.stop, 500, back=True) if ims else self.mind.say([msg], self.stop, None, 500, back=True, hot=0.2)["text"]
        o = read_json(t)
        if not isinstance(o, dict):
            o = {"line": flat(t, 60)} if ims else {}
        words = lambda v: [flat(x, 24) for x in (v if isinstance(v, list) else re.split(r"[,·]", str(v or ""))) if str(x).strip()][:12]      # noqa: E731
        tags, who, title, line, scene = words(o.get("tags")), words(o.get("who")), flat(o.get("title"), 40), flat(o.get("line"), 120), flat(o.get("scene"), 24)
        if bad(title, line, scene, " ".join(tags), " ".join(who), window=0):
            self.db.x("UPDATE items SET named=1, hide=1 WHERE id=?", (r["id"],))
            self.db.x("DELETE FROM item_words WHERE rowid=?", (r["id"],))
            return True
        r = self.db.one("SELECT * FROM items WHERE id=?", (r["id"],))      # 그 사이 손으로 고친 것이 먼저
        if r["hand"]:
            title = r["title"]
        mine = json.loads(r["tags"])
        self.db.x("UPDATE items SET named=1, title=?, line=?, tags=? WHERE id=?", (title or r["title"], line or r["line"], js(list(dict.fromkeys(mine + tags))[:30]), r["id"]))
        for w in who:
            self._shelve(r["id"], w, "who")
        if scene:
            self._shelve(r["id"], scene, "scene")
        if title and title != r["title"]:
            self._rename(r["id"])
        self._index(r["id"])
        self.emit("archive", {"id": r["id"]})
        return True

    def _words(self, r) -> str:
        if r["body"] or r["kind"] not in ("text",):
            return r["body"][:3000]
        try:
            with open(r["path"], "rb") as f:
                return f.read(9000).decode("utf-8", "ignore")
        except OSError:
            return ""

    def _small(self, p) -> bytes:
        """보는 눈에게 줄 작은 그림."""
        if not self.ff.exe:
            if os.path.getsize(p) > 4 << 20:
                return b""
            with open(p, "rb") as f:
                return f.read()
        t = os.path.join(self.tmp, "eye.jpg")
        os.makedirs(self.tmp, exist_ok=True)
        run([self.ff.exe, "-v", "error", "-y", "-i", p, "-frames:v", "1", "-vf", "scale='min(768,iw)':-2", "-q:v", "4", t], self.stop, 60)
        if not os.path.isfile(t):
            return b""
        with open(t, "rb") as f:
            b = f.read()
        os.remove(t)
        return b

    def _rename(self, i):
        """제목이 바뀌면 파일 이름도 따라간다. 쓰는 중이라 잠겨 있으면 그대로 둔다."""
        r = self.db.one("SELECT * FROM items WHERE id=?", (i,))
        p = free_name(os.path.dirname(r["path"]), f"{time.strftime('%Y-%m-%d', time.localtime(r['at']))}_{flat(r['title'], 40)}_{i}", os.path.splitext(r["path"])[1])
        try:
            if os.path.basename(p) != os.path.basename(r["path"]):
                os.rename(r["path"], p)
                self.db.x("UPDATE items SET path=? WHERE id=?", (p, i))
                self._moved(r["path"], p)
        except OSError:
            pass

    def _moved(self, old, new):
        f = getattr(self.files, "moved", None)
        if f:
            f(old, new)

    def _vecs(self) -> bool:
        """뜻 모델이 있으면 한가할 때 16개씩 뜻을 적어 둔다."""
        m = self.mind.vec_model()
        if not m:
            return False
        rs = self.db.q("SELECT * FROM items WHERE vec IS NULL AND named=1 AND gone=0 AND hide=0 ORDER BY id DESC LIMIT 16")
        if not rs:
            return False
        vs = self.mind.vec([f"{r['title']}. {r['line']} {' '.join(json.loads(r['tags']))} {flat(r['prompt'], 400)}" for r in rs])
        if not vs or len(vs) != len(rs):
            return False
        self.db.many([("UPDATE items SET vec=? WHERE id=?", (unit(v).tobytes(), r["id"])) for r, v in zip(rs, vs)])
        return True

    # ---------------------------------------------------------------- 찾기
    def find(self, q="", kind="", day="", tag="", tool="", cursor="", n=40, shelf="", gone=False) -> dict:
        """{items, cursor}. 말로 적은 것에서 때 · 종류 · 받은 것인지를 알아듣고 나머지 말로 찾는다."""
        q = str(q or "")[:500]
        if bad(q, tag, window=0):
            return {"items": [], "cursor": ""}
        ask = hear(q)
        where, args = ["i.gone=?", "i.hide=0"], [int(bool(gone))]
        kinds = [k for k in ([kind] if kind and kind != "got" else ask["kinds"]) if k]
        origin = "got" if kind == "got" or ask["got"] and not kind else ""
        if kinds:
            where.append("i.kind IN (%s)" % ",".join("?" * len(kinds)))
            args += kinds
        if origin:
            where.append("i.origin='got'")
        span = days(day) or ask["span"]
        if span:
            where.append("i.at>=? AND i.at<?")
            args += span
        if tag:
            where.append("EXISTS(SELECT 1 FROM json_each(i.tags) WHERE value=?)")
            args.append(tag)
        if tool:
            where.append("i.tool=?")
            args.append(tool)
        if shelf:
            where.append("i.id IN (SELECT item FROM shelf_items WHERE shelf=?)")
            args.append(int(shelf))
        at = int(cursor) if str(cursor).isdigit() else 0
        w = " AND ".join(where)
        want = list(dict.fromkeys(grams(ask["rest"])))[:40]
        if not want:
            rows = self.db.q(f"SELECT i.* FROM items i WHERE {w} ORDER BY i.at DESC, i.id DESC LIMIT ? OFFSET ?", (*args, n + 1, at))
            return {"items": [self.public(r) for r in rows[:n]], "cursor": str(at + n) if len(rows) > n else ""}
        rows = self.db.q(f"SELECT i.id, bm25(item_words, 6.0, 4.0, 1.0) s, item_words.title t, item_words.tags g, item_words.body b FROM item_words JOIN items i ON i.id=item_words.rowid WHERE item_words MATCH ? AND {w} ORDER BY s LIMIT 400",
                         (" OR ".join(f'"{x}"' for x in want), *args))
        score, words = {}, [set(grams(x)) for x in re.findall(r"[가-힣]+|[A-Za-z0-9]+", ask["rest"]) if grams(x)]
        for r in rows:
            have = set(r["t"].split()) | set(r["g"].split()) | set(r["b"].split())
            hit = sum(len(x & have) / len(x) for x in words) / max(1, len(words))      # 말한 낱말 가운데 얼마나 들었나
            if hit >= (0.34 if len(words) > 2 else 0.5):
                score[r["id"]] = hit + min(0.3, -r["s"] / 100)
        near = self._near(ask["rest"], w, args)
        for i, s in near:
            if s > 0.55:
                score[i] = score.get(i, 0) + (s - 0.4) * 1.2
        ids = sorted(score, key=lambda i: (-round(score[i], 3), -i))
        if ids and score[ids[0]] >= 0.95:      # 딱 맞는 것이 있으면 반도 안 맞는 것은 뺀다
            ids = [i for i in ids if score[i] >= 0.5]
        part = ids[at:at + n]
        got = {r["id"]: r for r in self.db.q("SELECT * FROM items WHERE id IN (%s)" % ",".join("?" * len(part)), part)} if part else {}
        return {"items": [self.public(got[i]) for i in part if i in got], "cursor": str(at + n) if len(ids) > at + n else ""}

    def _near(self, q, w, args) -> list:
        c = self.db.one("SELECT COUNT(*) c, COALESCE(MAX(id),0) m FROM items WHERE vec IS NOT NULL")
        v = self.mind.vec([q], 4) if c["c"] else None
        if not v:
            return []
        if self.mat_at != (c["c"], c["m"]):
            self.mat = {r["id"]: tuple(array("f", r["vec"])) for r in self.db.q("SELECT id, vec FROM items WHERE vec IS NOT NULL")}
            self.mat_at = (c["c"], c["m"])
        q, ok = tuple(unit(v[0])), {r["id"] for r in self.db.q(f"SELECT i.id FROM items i WHERE {w}", args)}
        got = [(i, dot(q, x)) for i, x in self.mat.items() if i in ok and len(x) == len(q)]
        return sorted(got, key=lambda x: -x[1])[:30]

    def public(self, r) -> dict:
        there = os.path.isfile(r["path"])
        url = self.files.add(r["path"], r["title"] + os.path.splitext(r["path"])[1])["url"] if there and not r["gone"] else ""
        return {"id": r["id"], "kind": r["kind"], "title": r["title"], "line": r["line"], "thumb": url if r["kind"] == "image" else self.files.add(r["thumb"])["url"] if r["thumb"] and os.path.isfile(r["thumb"]) else "", "url": url, "time": r["at"],
                "tags": json.loads(r["tags"]), "tool": r["tool"], "model": r["model"], "from": r["origin"], "size": r["size"], "named": bool(r["named"]), "here": there}

    def get(self, i) -> dict | None:
        r = self.db.one("SELECT * FROM items WHERE id=? AND hide=0", (int(i),))
        return dict(self.public(r), prompt=r["prompt"], talk=r["talk"], text=r["body"][:20000], path=r["path"], conv=r["conv"], trash=bool(r["gone"]),
                    shelves=[{"id": x["id"], "name": x["name"], "kind": x["kind"]} for x in self.db.q("SELECT s.* FROM shelves s JOIN shelf_items x ON x.shelf=s.id WHERE x.item=?", (r["id"],))]) if r else None

    # ---------------------------------------------------------------- 고치기
    def patch(self, i, new) -> dict | None:
        r = self.db.one("SELECT * FROM items WHERE id=? AND hide=0", (int(i),))
        if not r:
            return None
        title, line = flat(new.get("title") or r["title"], 80), flat(new["line"], 200) if isinstance(new.get("line"), str) else r["line"]
        tags = [flat(t, 40) for t in new["tags"] if str(t).strip()][:30] if isinstance(new.get("tags"), list) else json.loads(r["tags"])
        guard(title, line, " ".join(tags), window=0)
        self.db.x("UPDATE items SET title=?, line=?, tags=?, hand=1, vec=NULL WHERE id=?", (title, line, js(tags), r["id"]))
        if title != r["title"]:
            self._rename(r["id"])
        if isinstance(new.get("shelves"), list):
            keep = {int(s) for s in new["shelves"] if str(s).isdigit()}
            for s in keep:
                self.db.x("INSERT OR IGNORE INTO shelf_items(shelf,item) SELECT id,? FROM shelves WHERE id=?", (r["id"], s))
            for x in self.db.q("SELECT shelf FROM shelf_items WHERE item=?", (r["id"],)):
                if x["shelf"] not in keep:
                    self.db.x("DELETE FROM shelf_items WHERE shelf=? AND item=?", (x["shelf"], r["id"]))
        self._index(r["id"])
        self.emit("archive", {"id": r["id"]})
        return self.get(i)

    def trash(self, i, back=False) -> bool:
        """휴지통 자리로 옮기고, 되돌리면 제자리로. 지우지 않는다."""
        r = self.db.one("SELECT * FROM items WHERE id=?", (int(i),))
        if not r or bool(r["gone"]) != back:
            return False
        d = os.path.join(self.root, "휴지통") if not back else os.path.join(self.root, "받은 것" if r["origin"] == "got" else FOLDER[r["kind"]], time.strftime("%Y-%m", time.localtime(r["at"])))
        os.makedirs(d, exist_ok=True)
        s, e = os.path.splitext(os.path.basename(r["path"]))
        p = free_name(d, s, e)
        if os.path.isfile(r["path"]):
            try:
                os.replace(r["path"], p)
            except OSError:
                raise Say("다른 프로그램이 이 파일을 쓰고 있어 옮기는 데서 멈췄습니다. 그 창을 닫고 다시 누르면 됩니다") from None
            self._moved(r["path"], p)
        self.db.x("UPDATE items SET gone=?, path=? WHERE id=?", (int(not back), p, r["id"]))
        self.emit("archive", {"id": r["id"]})
        return True

    def open(self, i) -> bool:
        """그 파일이 든 폴더를 이 PC 화면에 연다."""
        r = self.db.one("SELECT path FROM items WHERE id=?", (int(i),))
        if not r or not os.path.exists(r["path"]):
            return False
        subprocess.Popen(["explorer", "/select,", os.path.normpath(r["path"])] if os.name == "nt" else ["xdg-open", os.path.dirname(r["path"])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True

    # ---------------------------------------------------------------- 책꽂이
    def _shelve(self, i, name, kind):
        name = flat(name, 40)
        if not name or bad(name, window=0):
            return
        self.db.x("INSERT OR IGNORE INTO shelves(name,kind) VALUES(?,?)", (name, kind))
        self.db.x("INSERT OR IGNORE INTO shelf_items(shelf,item) SELECT id,? FROM shelves WHERE name=? AND kind=?", (i, name, kind))

    def shelves(self) -> list:
        """저절로 묶인 것은 두 개부터 보인다. 손으로 만든 것은 비어 있어도 보인다."""
        out = []
        for r in self.db.q("SELECT s.*, COUNT(i.id) c, MAX(i.at) at, (SELECT i2.id FROM items i2 JOIN shelf_items x2 ON x2.item=i2.id WHERE x2.shelf=s.id AND i2.gone=0 AND i2.hide=0 ORDER BY i2.at DESC LIMIT 1) top FROM shelves s "
                           "LEFT JOIN shelf_items x ON x.shelf=s.id LEFT JOIN items i ON i.id=x.item AND i.gone=0 AND i.hide=0 GROUP BY s.id HAVING c>1 OR s.hand=1 ORDER BY at DESC"):
            top = self.db.one("SELECT * FROM items WHERE id=?", (r["top"],)) if r["top"] else None
            out.append({"id": r["id"], "name": r["name"], "kind": r["kind"], "label": SHELF_KO.get(r["kind"], ""), "count": r["c"], "time": r["at"], "thumb": self.public(top)["thumb"] if top else ""})
        return out

    def shelf(self, b) -> dict:
        """{name, items:[번호]} 새로 · {id, name?, add:[…], drop:[…], off:true} 고치기."""
        name = flat(b.get("name"), 40)
        guard(name, window=0)
        i = int(b["id"]) if str(b.get("id") or "").isdigit() else 0
        if not i:
            if not name:
                raise Say("책꽂이 이름을 적으면 됩니다")
            self.db.x("INSERT OR IGNORE INTO shelves(name,kind,hand) VALUES(?,'hand',1)", (name,))
            i = self.db.one("SELECT id FROM shelves WHERE name=? AND kind='hand'", (name,))["id"]
        elif b.get("off"):
            self.db.many([("DELETE FROM shelf_items WHERE shelf=?", (i,)), ("DELETE FROM shelves WHERE id=?", (i,))])
            return {"ok": True}
        elif name:
            self.db.x("UPDATE OR IGNORE shelves SET name=?, hand=1 WHERE id=?", (name, i))
        add, drop = [int(x) for x in [*(b.get("items") or []), *(b.get("add") or [])]], [int(x) for x in b.get("drop") or []]
        self.db.many([("INSERT OR IGNORE INTO shelf_items(shelf,item) VALUES(?,?)", (i, x)) for x in add] + [("DELETE FROM shelf_items WHERE shelf=? AND item=?", (i, x)) for x in drop])
        for x in {*add, *drop, *([r["item"] for r in self.db.q("SELECT item FROM shelf_items WHERE shelf=?", (i,))] if name else [])}:
            if self.db.one("SELECT 1 FROM items WHERE id=?", (x,)):
                self._index(x)
        self.emit("shelves", {})
        return {"ok": True, "id": i}


# ---------------------------------------------------------------- 말 알아듣기
def midnight(t) -> int:
    x = time.localtime(t)
    return int(time.mktime((x.tm_year, x.tm_mon, x.tm_mday, 0, 0, 0, 0, 0, -1)))


def month(y, m) -> int:
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return int(time.mktime((y, m, 1, 0, 0, 0, 0, 0, -1)))


def days(t, at=None) -> list | None:
    """「2026-12-03」 「2026-12」 「지난주」 … → [처음, 끝). 모르면 None."""
    s = hear(str(t or ""), at)["span"]
    m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})(?:-(\d{1,2}))?\s*", str(t or ""))
    if m and 1 <= int(m.group(2)) <= 12:
        y, mo = int(m.group(1)), int(m.group(2))
        if m.group(3):
            a = int(time.mktime((y, mo, int(m.group(3)), 0, 0, 0, 0, 0, -1)))
            return [a, midnight(a + 26 * 3600)]
        return [month(y, mo), month(y, mo + 1)]
    return s


def hear(q, at=None) -> dict:
    """{rest 남은 말, kinds, got 받은 것인가, span [처음, 끝)}"""
    at = at or time.time()
    x, t0, D = time.localtime(at), midnight(at), 86400
    span, rest = None, q
    week = midnight(t0 - x.tm_wday * D + 3600)
    fixed = [(r"그저께|그제|엊그제", [midnight(t0 - 2 * D + 3600), midnight(t0 - D + 3600)]), (r"어제|어젯밤", [midnight(t0 - D + 3600), t0]), (r"오늘|아까|방금", [t0, t0 + 2 * D]), (r"지지난\s*주|저저번\s*주", [week - 14 * D, week - 7 * D]),
             (r"지난\s*주|저번\s*주", [week - 7 * D, week]), (r"이번\s*주", [week, week + 8 * D]), (r"지난\s*달|저번\s*달", [month(x.tm_year, x.tm_mon - 1), month(x.tm_year, x.tm_mon)]), (r"이번\s*달", [month(x.tm_year, x.tm_mon), month(x.tm_year, x.tm_mon + 1)]),
             (r"작년|지난\s*해", [month(x.tm_year - 1, 1), month(x.tm_year, 1)]), (r"올해", [month(x.tm_year, 1), month(x.tm_year + 1, 1)])]
    for rx, s in fixed:
        m = re.search(rf"(?<![가-힣])(?:{rx})(?:에|의|은)?", rest)
        if m:
            span, rest = s, rest[:m.start()] + " " + rest[m.end():]
            break
    if not span:
        m = re.search(r"(\d+)\s*(일|주일?|달|개월)\s*전(?:에|쯤|부터)*", rest)
        d = re.search(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월(?:\s*(\d{1,2})\s*일)?(?:에|쯤|날|달)*", rest)
        if m:
            n = int(m.group(1)) * {"일": 1, "주": 7, "주일": 7, "달": 30, "개월": 30}[m.group(2)]
            wide = 0 if m.group(2) == "일" else 4 if m.group(2)[0] == "주" else 15
            span, rest = [midnight(t0 - (n + wide) * D + 3600), midnight(t0 - (n - wide - 1) * D + 3600)], rest[:m.start()] + " " + rest[m.end():]
        elif d and 1 <= int(d.group(2)) <= 12:
            mo = int(d.group(2))
            y = int(d.group(1) or (x.tm_year if mo <= x.tm_mon else x.tm_year - 1))
            a = int(time.mktime((y, mo, int(d.group(3) or 1), 0, 0, 0, 0, 0, -1)))
            span, rest = [a, midnight(a + 26 * 3600)] if d.group(3) else [month(y, mo), month(y, mo + 1)], rest[:d.start()] + " " + rest[d.end():]
    got = bool(re.search(r"받은|올린|보내\s*준|붙인", rest))
    rest = re.sub(r"(?:받은|올린|보내\s*준|붙인)(?:\s*(?:것|거))?", " ", rest)
    kinds = []
    for k, rx in KIND_WORD:
        m = re.search(rf"(?i)(?<![가-힣])(?:{rx})(?=(?:을|를|들|만|은|는|이|가|좀|도|에서)?(?:\s|$|[,.?!]))", rest)
        if m:
            kinds.append(k)
            rest = rest[:m.start()] + " " + re.sub(r"^(?:을|를|들|만|은|는|이|가|좀|도)(?=\s|$)", "", rest[m.end():])
    rest = _FILL.sub(" ", " " + rest + " ") if re.search(r"\s", q.strip()) else rest
    rest = re.sub(r"(?<=[가-힣]{2})(?:에서|으로|을|를|은|는|이랑|하고|의|에)(?=\s)", "", rest + " ")
    return {"rest": flat(rest), "kinds": kinds, "got": got, "span": span}


def unit(v) -> array:
    n = sum(x * x for x in v) ** 0.5 or 1.0
    return array("f", (x / n for x in v))


try:
    from math import sumprod as dot
except ImportError:      # 3.11
    from operator import mul

    def dot(a, b):
        return sum(map(mul, a, b))
