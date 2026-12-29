# -*- coding: utf-8 -*-
"""보관함 · 보기와 읽기 · 긴 글. 약속은 ../DESK_SPEC.md, 붙이는 법은 WIRE.md.

    desk/wire.py attach(app)      집에 붙이기
    d.routes(how, p, q, body)     /api/archive · /api/shelves · /api/look(보기) · /api/books. 이 방 길이 아니면 None
    d.tools()                     두뇌 도구 watch · read_doc · archive_find · book (home.py 와 같은 꼴)
"""
from __future__ import annotations

import json
import os
import threading
import time

from . import archive, books, export, look, watch
from .common import DB, FF, SAY, Halt, Say, bad, clock, fence, flat, kind_of, me
from .mind import Mind

NOTES = "CREATE TABLE IF NOT EXISTS notes (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
S, N, B = {"type": "string"}, {"type": "number"}, {"type": "boolean"}


def _obj(req=(), **p) -> dict:
    return {"type": "object", "properties": p, "required": list(req)}


class Desk:
    def __init__(self, data_dir, root, mind, files, emit, log, ffmpeg="", house=None, python="", whisper="", whisper_model="", hear_model="large-v3-turbo", ytdlp="", chrome=None, chrome_exe="", skip=(), idle=20.0, wake=None, wait=90.0):
        """data_dir = 저장소와 작은 그림 자리 · root = 보관함 폴더 · mind = 두뇌와 눈 · files = 집의 파일 장부 · emit(이름, 값) = 전체 흐름"""
        self.dir, self.mind, self.files, self.wait_sec, self.root, self.house = os.path.join(data_dir, "desk"), mind, files, wait, root, house
        self.db = DB(os.path.join(self.dir, "desk.db"), NOTES + archive.SCHEMA + look.SCHEMA + books.SCHEMA)
        ff = FF(ffmpeg)
        self.ears = watch.Tools(ff, python, ytdlp, whisper, whisper_model, hear_model, os.path.join(data_dir, "models", "whisper"))
        self.archive = archive.Archive(self.db, mind, ff, files, emit, log, root, os.path.join(self.dir, "tmp"), house, [self.dir, *skip], idle)
        self.look = look.Look(self.db, mind, self.ears, files, emit, log, self.dir, python, chrome, lambda p, t: self.archive.told(p, t))
        self.books = books.Books(self.db, mind, emit, log, lambda b, cs, fmt: self._export(b, cs, fmt, chrome_exe), wake)
        self.waiting, self.lock = set(), threading.Lock()

    def start(self):
        self.archive.start()
        self.look.start()

    def close(self):
        self.mind.off = True
        self.archive.close()
        self.look.close()
        self.books.close()
        for j in list(self.look.live.values()):
            j["end"].wait(3)
        self.db.close()

    def _export(self, b, cs, fmt, exe) -> dict:
        d = os.path.join(self.dir, "out")
        p = export.write(b, cs, fmt, d, exe)
        x = self.archive.add(p, title=b["title"], tool="긴 글", tags=[fmt, "내보낸 책"], work=b["title"])
        return {"ok": True, "file": {k: v for k, v in self.files.add(p).items() if k != "path"}, "archive": x["id"]}

    # ---------------------------------------------------------------- 길
    def routes(self, how, p, q, body=dict):
        """p = /api/ 뒤를 나눈 것, body() = 몸통을 읽는 함수(이 방 길일 때만 부른다). 이 방 길이 아니면 None, 없는 것이면 {"ok": False} 가 아니라 None 이라 집이 404 를 준다."""
        p = ["look", *p[1:]] if p and p[0] == "see" else list(p)      # /api/see = /api/look 의 보기 쪽
        f = {"archive": self._archive, "shelves": self._shelves, "books": self._books, "look": self._look}.get(p[0] if p else "")
        if not f or p[0] == "look" and len(p) == 1 and how != "POST":      # GET·PUT /api/look 은 꾸밈
            return None
        if p[1:] == [""]:
            p = p[:1]
        if any(not x.isdigit() for x in p[1:2]) and not (p[0] == "look" and p[1] in ("jobs", "page")):
            return None
        return f(how, p[1:], q, body() if how in ("POST", "PUT", "PATCH", "DELETE") else {})

    def _archive(self, how, p, q, b):
        a = self.archive
        if not p:
            return a.find(q.get("q") or "", q.get("kind") or "", q.get("day") or "", q.get("tag") or "", q.get("tool") or "", q.get("cursor") or "", max(1, min(200, int(q["n"]) if (q.get("n") or "").isdigit() else 40)), q.get("shelf") if (q.get("shelf") or "").isdigit() else "", "trash" in q) if how == "GET" else None
        w = p[1] if len(p) > 1 else ""
        if how == "POST" and w in ("open", "trash", "restore"):
            ok = a.open(p[0]) if w == "open" else a.trash(p[0], w == "restore")
            return {"ok": ok} if ok or a.get(p[0]) else None
        if w:
            return None
        if how == "PATCH":
            x = a.patch(p[0], b)
            return x and {"ok": True, "item": x}
        return a.get(p[0]) if how == "GET" else None

    def _shelves(self, how, p, q, b):
        if how == "POST":
            return self.archive.shelf(dict(b, id=p[0]) if p else b)
        return self.archive.shelves() if not p else self.archive.find(shelf=p[0], cursor=q.get("cursor") or "")

    def _look(self, how, p, q, b):
        k = self.look
        if not p:
            fs = b.get("files") if isinstance(b.get("files"), list) else [b["file"]] if b.get("file") else []
            j = k.add(b.get("url") or "", fs, b.get("ask") or "")
            return {"ok": True, "job": j["id"], "item": j}
        if p[0] == "jobs":
            return k.list()
        if p[0] == "page":
            f = self.files.get(str(q.get("file") or "").rsplit("/", 1)[-1])
            return k.page(f["path"], int(q["n"]) if str(q.get("n") or "").isdigit() else 1) if f and os.path.isfile(f["path"]) else None
        if len(p) > 1:
            return {"ok": k.do(p[0], p[1])} if how == "POST" and p[1] in ("stop", "again") else None
        j = k.get(p[0]) if how == "GET" else None
        if how == "GET" and not j:
            raise Say("그 번호의 보기가 없습니다. 목록에서 다시 고르면 됩니다")
        return j

    def _books(self, how, p, q, b):
        k = self.books
        if not p:
            return {"ok": True, "book": k.make(b)} if how == "POST" else k.list()
        i, w = p[0], p[1] if len(p) > 1 else ""
        if w == "restore" and how == "POST":
            return {"ok": k.restore(i)}
        if not k.row(i):
            return None
        if not w:
            return {"ok": True, "book": k.patch(i, b)} if how in ("PATCH", "PUT") else {"ok": k.drop(i)} if how == "DELETE" else k.get(i) if how == "GET" else None
        if w == "write" and how == "POST":
            return k.write(i, b)
        if w == "stop" and how == "POST":
            return {"ok": k.stop(i)}
        if w == "export" and how == "POST":
            return k.export(i, b.get("fmt"))
        if w == "check":
            return k.write(i, dict(b, part="check")) if how == "POST" else k.checked(i)
        if w == "chapters":
            if len(p) == 2:
                if how != "POST":
                    return k.get(i)["chapters"]
                n = [{"id": c["id"]} for c in k.chapters(i)]
                at = max(0, min(len(n), int(b["at"]) - 1)) if str(b.get("at") or "").isdigit() else len(n)
                return {"ok": True, "book": k.patch(i, {"chapters": n[:at] + [{"title": str(b.get("title") or ""), "plan": str(b.get("plan") or "")}] + n[at:]})}
            c = p[2]
            if not c.isdigit() or not k.chapter(i, c):
                return None
            x = p[3] if len(p) > 3 else ""
            if x == "versions":
                if how == "POST":
                    r = k.back(i, c, b["id"]) if str(b.get("id") or "").isdigit() else None
                    return r and {"ok": True, "chapter": r}
                return k.version(i, c, p[4]) if len(p) > 4 and p[4].isdigit() else k.versions(i, c)
            if x == "cuts" and how == "POST":
                return dict(k.cuts(i, c, b.get("ask") or ""), ok=True)
            if x:
                return None
            if how in ("PUT", "PATCH"):
                return {"ok": True, "chapter": k.put(i, c, b)}
            return {"ok": k.drop_chapter(i, c)} if how == "DELETE" else k.read(i, c)
        return None

    # ---------------------------------------------------------------- 두뇌 도구
    def _hold(self, cid):
        """이 대화의 두뇌는 이 도구를 기다리는 중이라, 그 두뇌를 우리가 써도 된다."""
        desk = self

        class Hold:
            def __enter__(self):
                with desk.lock:
                    desk.waiting.add(cid)

            def __exit__(self, *a):
                with desk.lock:
                    desk.waiting.discard(cid)
        return Hold()

    def busy(self, live) -> bool:
        """대화 중인가. 우리 도구를 기다리는 대화는 빼고 본다."""
        with self.lock:
            return any(c not in self.waiting for c in list(live))

    def _path(self, name, turn) -> str:
        n = str(name or "").strip().strip('"')
        f = self.files.get(n.rsplit("/", 1)[-1]) if n else None
        if f:
            return f["path"]
        if n and os.path.isfile(n):
            return n
        r = self.db.one("SELECT path FROM items WHERE id=?", (int(n),)) if n.isdigit() else None
        if r and os.path.isfile(r["path"]):
            return r["path"]
        got = self._named(os.path.basename(n.replace("\\", "/")), turn) if n else []
        if got:
            if len(got) > 1 and isinstance(turn, dict):
                turn["said"] = f"「{n}」 이름이 {len(got)}개라 가장 최근 것({got[0][0]})을 열었다. 답할 때 이 이름을 말한다"
            return got[0][1]
        raise Say("그 파일을 찾는 데서 멈췄습니다. 전체 경로나 보관함 번호를 적으면 엽니다")

    def _named(self, name, turn) -> list:
        """이름만으로 찾기: 이 대화에 붙인 것 → 보관함(제목과 넣을 때의 이름). 새것부터 [(이름, 자리)]."""
        stem, ext = os.path.splitext(name.lower())
        same = lambda x, path="": str(x or "").lower() in (name.lower(), stem) and (not ext or str(x).lower().endswith(ext) or path.lower().endswith(ext)) or not ext and os.path.splitext(str(x or "").lower())[0] == stem      # noqa: E731
        rows = self.house.q("SELECT files FROM messages WHERE conv_id=? ORDER BY id DESC", (turn.get("cid") or 0,)) if self.house and isinstance(turn, dict) else []
        out = [(f["name"], f["path"], 0) for r in rows for f in reversed(json.loads(r["files"] or "[]")) if f.get("path") and same(f.get("name"), f["path"])]
        if not any(os.path.isfile(x[1]) for x in out):
            out = [(r["title"], r["path"], r["at"]) for r in self.db.q("SELECT title, path, at FROM items WHERE gone=0 AND hide=0") if same(r["title"], r["path"]) or same(os.path.basename(r["path"]))]
            out += [(r["title"], r["path"], r["created_at"]) for r in (self.house.q("SELECT * FROM files") if self.house else []) if same(r["title"], r["path"]) and not self.archive.inner(r["path"])]
            out.sort(key=lambda x: -x[2])
        got = {}
        for n, p, at in out:
            if os.path.isfile(p):      # 보관함의 사본은 같은 것 하나로
                got.setdefault((os.path.getsize(p), kind_of(p)), (n + (time.strftime(" · %m월 %d일 %H:%M", time.localtime(at)) if at else ""), p))
        return list(got.values())

    def tools(self) -> dict:
        out = {}

        def add(name, label, desc, schema, run):
            def go(a, turn):
                try:
                    turn = dict(turn)
                    r = run(a, turn)
                    return dict(r, text=turn["said"] + "\n" + r["text"]) if turn.get("said") and r.get("text") else r
                except Say as e:
                    return {"ok": False, "text": str(e), "summary": flat(e, 120)}
            out[name] = {"label": label, "desc": desc, "schema": schema, "run": go}

        def told(j):
            at = j.get("at") or {}
            where = f" ({clock(at['n']) if at.get('unit') == '초' else at.get('n')}/{clock(at['total']) if at.get('unit') == '초' else str(at.get('total')) + str(at.get('unit') or '')})" if at.get("total") else ""
            if j["state"] == "done":
                say = "본 것 · 들은 것이다. 여기에 있는 것만으로 시각을 달아 답한다.\n" + fence(j["title"], j["text"])
                return {"text": say, "summary": f"{flat(j['title'], 60)} · 다 봄", "media": [c["pic"] for c in j["cuts"] if c.get("pic")][:8]}
            if j["state"] == "need":
                return {"ok": False, "text": me("본부장님이") + f" 한 번 해 주실 일이 있다: {j['need']['do']} 주소: {j['need']['url']} 이 말을 그대로 전한다. 마친 뒤 watch 에 job={j['id']} 를 넣으면 이어 본다.", "summary": j["need"]["do"]}
            if j["state"] in ("wait", "run"):
                return {"text": f"아직 보는 중이다{where}: {j['note']}. 뒤에서 이어 보고 화면에 보인다. 기다리지 말고 답해도 된다. 결과는 나중에 watch 에 job={j['id']} 로 읽는다.", "summary": f"보는 중{where}"}
            return {"ok": False, "text": j["error"] or j["note"], "summary": j["error"] or j["note"]}

        def see(a, turn):
            k = self.look
            if a.get("job"):
                j = k.get(a["job"])
                if not j:
                    return {"ok": False, "text": "그 번호의 보기가 없다"}
                if j["state"] in ("need", "stop", "fail"):
                    k.do(j["id"], "again")
            else:
                urls, fs = str(a.get("url") or "").strip(), [self._path(x, turn) for x in (a.get("files") or ([a["file"]] if a.get("file") else []))]
                if urls and not urls.lower().startswith("http"):
                    fs, urls = [self._path(urls, turn)], ""
                if not urls and not fs:
                    fs = [p for p in turn.get("images") or [] if os.path.isfile(p)][-8:]
                j = k.add(urls, fs, a.get("ask") or "", plain=True)
            turn.get("mark", int)(j["id"])
            with self._hold(turn.get("cid")):
                return told(k.wait(j["id"], turn["stop"], self.wait_sec, turn.get("tell")))
        add("watch", "보고 듣기", "영상 링크(유튜브 · 쇼츠 · 인스타 · 틱톡 · 영상 주소)나 영상 · 소리 · 사진 파일을 끝까지 보고 듣는다. 컷 길이 · 카메라 · 빛 · 색 · 말이 시각과 함께 온다. ask 는 무엇을 볼지. 오래 걸리면 job 번호를 주고, 그 번호로 나중에 결과를 읽는다",
            _obj(url=S, file=S, files={"type": "array", "items": S}, ask=S, job=N), see)

        def read(a, turn):
            path = self._path(a.get("file"), turn)
            if kind_of(path) in ("image", "video", "audio"):
                return see({"file": path, "ask": a.get("ask")}, turn)
            if bad(a.get("ask"), os.path.basename(path)):
                return {"ok": False, "text": SAY}
            whole = a.get("all") or a.get("ask") and look.ALL.search(str(a["ask"])) and not a.get("pages")
            with self._hold(turn.get("cid")):
                if whole:
                    j = self.look.add("", [path], a.get("ask") or "", plain=True)
                    turn.get("mark", int)(j["id"])
                    return told(self.look.wait(j["id"], turn["stop"], self.wait_sec, turn.get("tell")))
                j = {"id": 0, "stop": turn["stop"], "src": {}, "ask": "", "kind": "doc", "title": os.path.basename(path), "state": "run", "body": {"text": "", "at": None, "note": ""}, "told": 0.0, "dir": os.path.join(self.dir, "look", f"t{threading.get_ident()}")}
                try:
                    t = self.look.read(path, str(a.get("pages") or ""), str(a.get("ask") or ""), j)
                except Halt:
                    return {"ok": False, "text": me("본부장님이 멈췄습니다."), "summary": "멈춤"}
                finally:
                    look.drop(j["dir"])
            return {"text": t + "\n답할 때 근거가 된 쪽 번호를 (12쪽) 처럼 단다.", "summary": f"{os.path.basename(path)} 읽음"}
        add("read_doc", "문서 읽기", "PDF(스캔도) · 워드 · 엑셀 · 파워포인트 · 한글 hwpx · 글 파일을 쪽 번호와 함께 읽는다. file 은 경로나 붙인 파일. 몇백 쪽이면 ask 에 물음을 적으면 맞는 쪽을 찾아 오고, pages 에 「12-15」 를 적으면 그 쪽을 준다. 전체 정리는 all=true",
            _obj(["file"], file=S, ask=S, pages=S, all=B), read)

        def find(a, turn):
            r = self.archive.find(a.get("words") or "", a.get("kind") or "", a.get("day") or "", n=12)["items"]
            rows = [f"- {x['id']}번 {x['title']} | {archive.FOLDER[x['kind']]}{'(받은 것)' if x['from'] == 'got' else ''} | {time.strftime('%Y-%m-%d %H:%M', time.localtime(x['time']))} | {x['line'] or ' '.join(x['tags'][:6])} | {self.db.one('SELECT path FROM items WHERE id=?', (x['id'],))['path']}" for x in r]
            return {"text": "\n".join(rows) or "보관함에 그런 것이 없다. 다른 말로 한 번 더 찾아본다", "summary": f"{len(r)}개 찾음", "media": [x["url"] for x in r if x["url"] and x["kind"] in ("image", "video", "audio")], "files": [{"path": self.archive.get(x["id"])["path"], "kind": x["kind"]} for x in r[:4]], "ok": bool(r)}
        add("archive_find", "보관함 찾기", "이 집에서 만들었거나 받은 사진 · 영상 · 소리 · 글 · 문서를 말로 찾는다. 「지난주에 만든 빨간 드레스 런웨이 영상」 처럼 때와 종류를 그대로 적어도 된다", _obj(["words"], words=S, kind={"type": "string", "enum": ["image", "video", "audio", "text", "doc", "got"]}, day=S), find)

        def book(a, turn):
            k, do = self.books, a.get("do") or "list"
            if do == "list":
                return {"text": "\n".join(f"- {b['id']}번 「{b['title']}」 {b['label']} · {b['chapters']}장 · {b['words']:,}자" + (" · 쓰는 중" if b["busy"] else "") for b in k.list()) or "아직 작품이 없다", "summary": "작품 목록"}
            if do == "new":
                b = k.make({x: a[x] for x in ("title", "kind", "bible", "outline", "style", "words") if a.get(x)})
                return {"text": f"{b['id']}번 작품 「{b['title']}」 을 만들었다", "summary": b["title"]}
            i = int(a.get("id") or (k.list() or [{"id": 0}])[0]["id"])
            b = k.get(i)
            if not b:
                return {"ok": False, "text": "그 번호의 작품이 없다"}
            c = next((x for n, x in enumerate(b["chapters"]) if str(n + 1) == str(a.get("chapter") or "")), None)
            if do == "show":
                if c:
                    r = k.read(i, c["id"])
                    return {"text": f"{r['title']} · {r['words']:,}자\n장면표: {r['plan']}\n" + fence(r["title"] or "본문", r["text"][-9000:]), "summary": r["title"] or "본문"}
                return {"text": f"「{b['title']}」\n설정집:\n{books.bible_text(b['bible'], '', 3000)}\n줄거리:\n{b['outline'][:3000]}\n" + "\n".join(f"{n + 1}장 {x['title']} · {x['words']:,}자 · {x['sum'][:120] or x['plan'][:120]}" for n, x in enumerate(b["chapters"])), "summary": b["title"]}
            if do == "set":
                k.patch(i, {x: a[x] for x in ("title", "bible", "outline", "style", "words") if a.get(x)})
                return {"text": "적어 두었다", "summary": "고침"}
            if do == "stop":
                return {"text": "멈췄다. 쓴 데까지 남아 있다" if k.stop(i) else "지금 쓰는 중인 것이 없다"}
            if do == "export":
                r = k.export(i, a.get("fmt") or "docx")
                return {"text": f"내보냈다: {r['file']['name']}", "summary": r["file"]["name"], "media": [r["file"]["url"]]}
            r = k.write(i, {"part": a.get("part") or "body", "chapter": c["id"] if c else "next", "ask": a.get("ask") or "", "words": a.get("words") if not a.get("title") else None})
            return {"text": "쓰기 시작했다. 이 답이 끝나면 뒤에서 이어 쓰고, 글은 「긴 글」 화면에 바로 보인다. 짧게만 답한다.", "summary": {"body": "이어 쓰기", "again": "새로 쓰기", "bible": "설정집", "outline": "줄거리", "plan": "장면표", "check": "앞뒤 맞춤"}.get(r["part"], "쓰기")}
        add("book", "긴 글", "소설 · 대본 · 책처럼 긴 글을 짓고 이어 쓴다. do: list · new(title, bible, outline, style) · show(id, chapter) · set · write(part: body 본문 이어 쓰기, bible 설정집, outline 줄거리, plan 장면표, again 이 장 새로, check 앞뒤 맞춤) · stop · export(fmt). chapter 는 몇 번째 장",
            _obj(["do"], do={"type": "string", "enum": ["list", "new", "show", "set", "write", "stop", "export"]}, id=N, title=S, kind={"type": "string", "enum": list(books.KINDS)}, chapter=N, part={"type": "string", "enum": ["body", "again", "bible", "outline", "plan", "check"]}, ask=S, bible=S, outline=S, style=S, words=N,
                 fmt={"type": "string", "enum": list(export.FMT)}), book)
        return out
