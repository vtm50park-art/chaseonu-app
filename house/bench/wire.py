# -*- coding: utf-8 -*-
"""집에 붙이는 자리(CONTRACT.md 「방 붙이기」). 만드는 법 책장도 여기서 함께 붙는다. 자세한 것은 WIRE.md."""
from __future__ import annotations

import json
import os
import re

import conf
import methods
from sites import Say

from . import desk as D
from . import shots as SH
from .room import Outside, Room


def tell_desk(room, i) -> str:
    """두뇌가 읽을 작업의 지금 모습."""
    d, h = room.desk.get(i), room.desk.head(i)
    rows, fps = [], d["fps"]
    for n, x in enumerate(D.lay(d), 1):
        c = x["clip"]
        rows.append(f"{n}번 [{c['id']}] {x['start'] / fps:.2f}~{(x['start'] + x['n']) / fps:.2f}초 {c['name']}" + (f" · 전환 {c['trans']['kind']}" if c.get("trans") else "") + (f" · {c['speed']}배" if (c.get("speed") or 1) != 1 else "") + (f" · {(c.get('from') or {}).get('tool')}" if c.get("from") else ""))
    for k, ko in (("overlay", "겹치기"), ("text", "글"), ("audio", "소리")):
        rows += [f"{ko} [{c['id']}] {c['at']:.2f}~{c['at'] + D.length(c):.2f}초 {c.get('text') or c.get('name')}" + (f" · {c['role']}" if c.get("role") else "") + (f" · 장면 {(c.get('from') or {}).get('scene')}" if (c.get("from") or {}).get("tool") == "motion" else "") for c in D.track(d, k)]
    return f"작업 「{d['name']}」({i}) {d['size'][0]}×{d['size'][1]} {fps}fps, {D.total(d):.2f}초, 되돌리기 {h['now']}걸음\n" + ("\n".join(rows) or "아직 비어 있다")


def attach(app) -> dict:
    book = methods.Methods(str(app.cfg.get("skills_dir") or os.path.join(conf.ROOT, "skills")))
    app.methods = book
    room = app.bench = Room(app, book)
    learn = app.learn
    if not getattr(app, "METHODS_IN", False):      # 말씀 바로 뒤(대화의 맨 끝)에 붙으므로 두뇌가 간직한 앞부분은 그대로다
        near = learn.near

        def with_methods(text, *a, **k):
            return "\n".join(x for x in (near(text, *a, **k), book.for_task(text, sure=False)) if x)
        learn.near = with_methods
    st = room.studio()
    if st is not None and getattr(st, "outside", None) is None:
        st.outside = Outside(room)

    # ---------------------------------------------------------------- 화면 길
    def web(w, how, rest, q, b):
        b, a, k = b if isinstance(b, dict) else {}, rest[0] if rest else "", rest[1] if len(rest) > 1 else ""
        if not rest:
            if how == "POST":
                return room.view(room.desk.new(b.get("name") or "", b.get("size") or "세로", b.get("fps") or 30))
            return room.desk.list()
        if a == "bin":
            return room.bin(str(q.get("q") or ""))
        if a == "motion":
            return motion(w, how, rest[1:], q, b)
        if a == "shots":
            return table(how, rest[1:], b)
        if a == "methods":
            if how == "POST":
                book.load()
            return book.public()
        if not k:
            if how == "DELETE":
                room.desk.drop(a)
                return {"ok": True}
            if how == "PATCH":
                room.desk.do(a, dict(b, op="set"))
            return room.view(a)
        if k == "jobs":
            if len(rest) > 3 and rest[3] == "stop" and how == "POST":
                return {"ok": room.stop(rest[2])}
            return [room.pub(j) for j in room.jobs.values() if j["bench"] == a]
        if how != "POST":
            return None
        if k == "do":
            r = room.do(a, b)
            return {"doc": room.view(a, r["doc"]), "clips": r["clips"], **({"say": r["say"]} if r.get("say") else {})}
        if k in ("undo", "redo"):
            room.desk.step(a, -1 if k == "undo" else 1)
            room.emit({"bench": a, "changed": True})
            return room.view(a)
        if k in ("preview", "export"):
            return {"job": room.pub(room.film(a, k, str(b.get("preset") or ""), str(b.get("codec") or "")))}
        if k == "remake":
            return {"job": room.pub(room.redo(a, b.get("clips") or [], str(b.get("tool") or ""), str(b.get("prompt") or ""), model=str(b.get("model") or ""), refs=b.get("refs")))}
        return None

    def motion(w, how, rest, q, b):
        if not rest:
            if how == "POST":      # 새 장면 저장
                s = room.save_scene(b)
                return {"ok": True, "id": s["id"], "name": s["name"]}
            return room.scenes()
        s = room.motion.scene(rest[0])
        if len(rest) > 1 and rest[1] == "play":
            if s["mine"]:      # 새로 지은 장면의 코드는 우리 화면 안에서 돌리지 않고 찍은 영상으로만 보인다
                raise Say("새로 지은 장면은 찍은 영상으로 보입니다")
            try:
                v = json.loads(q.get("v") or "{}")
            except ValueError:
                v = {}
            p = room.motion.values(s, v if isinstance(v, dict) else {})
            for n in [n for n in p if n.startswith("image")]:
                try:
                    p[n] = room.media(room.file(p[n])) if p[n] else ""
                except Say:
                    p[n] = ""
            return w.play(room.motion.page(s, p, D.num(q.get("sec"), 0.2, 120, s["sec"]), None, None, {}, live="/static/fonts/"))
        return None

    def table(how, rest, b):
        S = room.shots
        if not rest:
            if how != "POST":
                return S.list()
            o = b if b.get("shots") else S.draft(b.get("brief"), b.get("sec") or 0)
            return S.view(S.new(o["shots"], str(b.get("brief") or ""), str(b.get("name") or o.get("name") or ""), str(b.get("ratio") or o.get("ratio") or "9:16"), str(b.get("bench") or "")))
        t = S.get(rest[0])
        k = rest[1] if len(rest) > 1 else ""
        if how == "POST" and k == "make":
            return {"job": room.pub(room.run_table(t, only=[int(n) for n in b.get("only") or []]))}
        if how == "POST" and k == "stop":
            if rest[0] in S.live:
                S.live[rest[0]]["stop"].set()
            return {"ok": True}
        return S.view(t)

    # ---------------------------------------------------------------- 두뇌의 손
    def tools(add, obj):
        T, N, B = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
        many = {"type": "array", "items": {"type": "object"}}

        def pick(a):
            """작업을 안 적었으면 지금 하던 것."""
            i = str(a.get("bench") or "")
            ls = room.desk.list()
            if i and not re.fullmatch(r"b[0-9a-f]{8}", i):
                i = next((x["id"] for x in ls if i in x["name"]), "")
            i = i or (ls[0]["id"] if ls else room.desk.new())
            room.desk.head(i)
            return i

        def put(name, label, desc, schema, fn):
            add(name, label, desc, schema, fn, group="bench")

        def new(a, turn):
            i = room.desk.new(a.get("name") or "", a.get("size") or "세로", a.get("fps") or 30)
            room.emit({"bench": i, "changed": True})
            return {"text": f"작업을 열었다: {i}. 이제 bench_add 로 컷을 놓는다.", "summary": "새 작업", "see": "bench"}
        put("bench_new", "작업대 열기", "영상 편집 작업을 새로 연다. size: 세로 · 가로 · 정사각 · [너비, 높이]", obj([], name=T, size=T, fps=N), new)

        def put_in(a, turn):
            i = pick(a)
            fs = a.get("files") or ([a["file"]] if a.get("file") else [])
            fs = fs or [p for p in turn.get("images") or []][-1:]
            ops = [dict({k: v for k, v in a.items() if k in ("track", "index", "at", "role", "trans", "vol", "full", "x", "y", "w", "in", "out", "len") and v is not None}, op="add", path=f) for f in fs]
            if a.get("index") and len(ops) > 1:
                for n, o in enumerate(ops):
                    o["index"] = a["index"] + n
            r = room.do(i, {"ops": ops}) if ops else None
            return {"ok": bool(ops), "text": ("놓은 것: " + ", ".join(r["clips"]) + "\n" if ops else "놓을 파일을 files 에 적는다. 재료함: " + "; ".join(f"{x['name']} = {x['id']}" for x in room.bin(str(a.get("find") or ""))[:20]) + "\n") + tell_desk(room, i), "summary": f"{len(ops)}개 놓음", "see": "bench"}
        put("bench_add", "작업대에 놓기", "컷 · 그림 · 소리를 작업대에 놓는다. files 는 파일 번호나 경로, 비우고 find 만 적으면 재료함에서 찾아 준다. track: video(기본) overlay audio", obj([], bench=T, files={"type": "array", "items": T}, find=T, track=T, index=N, at=N, role={"type": "string", "enum": ["music", "voice", "sfx"]}, trans=T, len=N), put_in)

        def edit(a, turn):
            i, say = pick(a), ""
            if a.get("undo"):
                n = int(D.num(a["undo"], -200, 200, 1)) if not isinstance(a["undo"], bool) else 1
                for _ in range(abs(n)):
                    if not room.desk.step(i, -1 if n > 0 else 1):
                        break
                room.emit({"bench": i, "changed": True})
            elif a.get("ops"):
                r = room.do(i, {"ops": a["ops"]}, tell=lambda *_: None, stop=turn.get("stop"))
                say = str(r.get("say") or "")
            return {"text": (say + "\n" if say else "") + tell_desk(room, i), "summary": say or "작업대 고침", "see": "bench"}
        put("bench_edit", "작업대 고치기", "편집. ops 를 비우면 지금 모습만 읽는다. clip 은 번호(「2」)나 id. ops 의 한 줄: {op:trim,clip,in,out|head,tail} {op:split,clip,at} {op:move,clip,index|at} {op:drop,clip} {op:speed,clip,speed} {op:trans,clip,kind:cut|dissolve|fade|left|right|up|down,sec} {op:fit,clip,fit:whole|fill} "
            "{op:text,text,at,len,style:자막|제목|강조|작게,where:auto|top|center|bottom,clip} {op:edit,clip,text,…} {op:volume,clip,vol} {op:fade,clip,in,out} {op:duck,db} {op:look,clip,…,match} {op:grain,amount} {op:set,name,size,fps,loud} {op:beat,what:cuts|text|all,every} = 음악 박자에 붙이기 {op:match,clip} = 노래에 입 맞추기. undo: 되돌릴 걸음 수(앞으로는 음수)", obj([], bench=T, ops=many, undo=N), edit)

        def redo(a, turn):
            i = pick(a)
            j = room.redo(i, a.get("clips") or [], a.get("tool") or "", a.get("prompt") or "", turn.get("cid") or 0, a.get("model") or "", a.get("refs"))
            return {"text": f"{len(a['clips'])}컷을 다시 만들기 시작했다(일 {j['id']}). 다 되면 그 자리에 저절로 끼워진다. 크레딧이 드는 도구면 카드가 한 장 뜬다. 기다리지 말고 답해도 된다.", "summary": "컷 다시 만드는 중", "see": "bench"}
        put("bench_redo_clip", "컷 다시 만들기", "작업대의 컷만 새로 만들어 같은 자리에 바꿔 끼운다. tool: local kling dropshot topview, prompt 를 비우면 앞의 글 그대로", obj(["clips"], bench=T, clips={"type": "array", "items": T}, tool=T, prompt=T, model=T, refs={"type": "array", "items": T}), redo)

        def export(a, turn):
            i = pick(a)
            j = room.film(i, "preview" if a.get("preview") else "export", a.get("size") or "", a.get("codec") or "")
            while j["state"] in ("queue", "run"):
                turn["tell"](f"{j.get('say') or '차례 기다림'} {round(j['progress'] * 100)}%") if turn.get("tell") else None
                if turn["stop"].wait(0.3):
                    room.stop(j["id"])
                    return {"ok": False, "text": "멈췄다. 다시 내보내면 다 된 조각부터 이어진다.", "summary": "멈춤"}
            if j["state"] != "done":
                return {"ok": False, "text": (j.get("why") or {}).get("text") or "멈췄다", "summary": "내보내기 멈춤"}
            f = app.files.add(j["path"], j["name"])
            return {"text": f"내보냈다: {j['path']} · {j['wh'][0]}×{j['wh'][1]} · {j['sec']}초 · {j['size'] / 1e6:.1f}MB", "summary": j["name"], "media": [f["url"]], "files": [f], "see": "bench"}
        put("bench_export", "내보내기", "작업을 완성본 영상으로. size: 세로(1440×2560) 가로 정사각, 비우면 작업 크기. preview=true 는 작은 미리보기", obj([], bench=T, size=T, codec={"type": "string", "enum": ["h264", "hevc"]}, preview=B), export)

        def shoot(a, turn):
            if a.get("table"):
                t = room.shots.get(a["table"])
            elif not a.get("shots"):
                laws = book.for_task(a.get("brief") or turn.get("text") or "")
                return {"text": "컷 표를 짜서 shots 에 넣어 다시 부른다. 컷의 칸: " + " / ".join(f"{k}={v}" for k, v in SH.SAY_COLS.items()) + " / kind=video|image|voice|music|sfx / tool=말씀에서 도구를 정했을 때만 / refs=[참고 그림 번호]. 같은 사람과 장소는 컷마다 같은 문장으로." + ("\n" + laws if laws else ""), "summary": "컷 표 짜는 법"}
            else:
                t = room.shots.new(a["shots"], a.get("brief") or turn.get("text") or "", a.get("name") or "", a.get("ratio") or "9:16", pick(a) if a.get("bench") else "", turn.get("cid") or 0)
            rows = "\n".join(f"{s['n']}. {s['sec']}초 [{SH.O.NAME[s['tool']]}] {s.get('scene') or s['prompt'][:80]}" for s in t["shots"])
            if a.get("make") is False:
                return {"text": f"컷 표 {t['id']}(아직 만들지 않음)\n{rows}\n만들려면 table={t['id']} 로 다시 부른다.", "summary": f"컷 {len(t['shots'])}개", "see": "bench"}
            room.run_table(t, only=[int(n) for n in a.get("only") or []])
            check = book.check(t["brief"])
            return {"text": f"컷 표 {t['id']} 를 만들기 시작했다. 되는 대로 작업대({t['bench']})에 차례대로 놓인다. 크레딧이 드는 컷은 카드 한 장으로 여쭙는다. 기다리지 말고 답해도 된다.\n{rows}" + ("\n다 되면 볼 것: " + " / ".join(check[:6]) if check else ""), "summary": f"컷 {len(t['shots'])}개 만드는 중", "see": "bench"}
        put("bench_shots", "컷 표로 만들기", "말씀 한 줄을 컷 표로 나눠 컷마다 만들고 작업대에 차례대로 놓는다. shots 를 비우고 부르면 이 일에 맞는 만드는 법과 칸을 알려 준다. make=false 면 표만, table 은 앞의 표, only 는 만들 컷 번호", obj([], brief=T, name=T, ratio=T, shots=many, bench=T, make=B, table=T, only={"type": "array", "items": N}), shoot)

        def move(a, turn):
            i = pick(a)
            if a.get("code"):
                s = room.save_scene(dict(a, id=a.get("scene")))
                a = dict(a, scene=s["id"])
            if not a.get("scene") and not a.get("clip"):
                return {"text": "장면: " + " · ".join(f"{s['id']}({s['name']}: {s.get('say') or s['kind']})" for s in room.motion.scenes().values()), "summary": "장면 목록"}
            r = room.do(i, dict({k: v for k, v in a.items() if k in ("scene", "clip", "values", "at", "sec", "beat", "behind", "words") and v is not None}, op="motion"), tell=lambda *_: None, stop=turn.get("stop"))
            c = room.desk.find(r["doc"], r["clips"][0], "overlay")[3]
            png = c["path"][:-4] + ".png"
            f = app.files.add(png, c["name"]) if os.path.isfile(png) else None
            return {"text": (r["say"] + "\n" if r.get("say") else "") + f"놓았다: [{c['id']}] {c['from']['name']} {c['at']:.2f}~{c['at'] + D.length(c):.2f}초\n값: " + json.dumps(c["from"]["values"], ensure_ascii=False), "summary": c["from"]["name"], "media": [f["url"]] if f else [], "see": "bench"}
        vals = {"type": "object", "description": "text sub color(금색 같은 말도 됨) color2 ink bg font weight x y(0~1) scale speed, 장면마다 rows points value unit image 등"}
        put("motion_make", "움직이는 글자 만들기", "제목 · 이름표 · 숫자 · 도표 · 전환 같은 모션 그래픽을 만들어 작업대 겹치기에 놓는다. scene 을 비우면 장면 목록. at 초, clip 을 적으면 그 컷에 맞춘다. beat=true 음악 박자에, behind=true 사람 뒤로. 새 장면은 code 에: (root,p,K,beat)=>{…;return (t,v,sec)=>{…}} 또는 HTML",
            obj([], bench=T, scene=T, values=vals, at=N, sec=N, clip=T, beat=B, behind=B, code=T, name=T, kind=T, say=T), move)
        put("motion_edit", "움직이는 글자 고치기", "놓인 모션 그래픽의 글 · 색 · 크기 · 자리 · 빠르기 · 길이 · 장면을 바꾼다. 바꿀 값만 values 에", obj(["clip"], bench=T, clip=T, values=vals, scene=T, at=N, sec=N, beat=B), move)
    return {"routes": {"bench": web}, "tools": tools, "close": room.close}
