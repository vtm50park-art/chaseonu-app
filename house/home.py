# -*- coding: utf-8 -*-
"""집 안 도구 — 두뇌가 말로 창고·자리·인테리어·자기 자신(성격·기억·도구)을 다룬다. 화면의 단추와 같은 함수를 부른다."""
from __future__ import annotations

import json
import os
import re

import conf
import kids
from slots import FITS, KIND_KO, NAMES
from sites import CIVITAI, Say

S, N, B, O = {"type": "string"}, {"type": "number"}, {"type": "boolean"}, {"type": "object"}


def _obj(req=(), **p) -> dict:
    return {"type": "object", "properties": p, "required": list(req)}


def gb(n) -> str:
    return f"{n / 1024 ** 3:.1f}GB" if n and n > 1 << 29 else f"{(n or 0) / 1048576:.0f}MB" if n else "크기 모름"


class MyTools:
    """직접 만든 도구: <my_tools_dir>/<이름>.py(run(args) 함수) + <이름>.json(설명·칸)."""

    def __init__(self, cfg):
        self.dir, self.mt = cfg["my_tools_dir"], conf.old("my_tools")

    def list(self) -> list:
        out = []
        for n in self.mt.names(self.dir):
            m = self.mt.meta(self.dir, n) or {}
            with open(os.path.join(self.dir, n + ".py"), encoding="utf-8") as f:
                out.append({"name": n, "description": m.get("description") or "", "params": m.get("params") or {}, "code": f.read()})
        return out

    def put(self, name, description, code, params=None) -> str:
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", str(name or "")):
            raise Say("도구 이름은 영어 소문자·숫자·_ 로 지어 주세요")
        if kids.sexual_minor(f"{description}\n{code}", 80):
            raise Say(kids.SAY)
        try:
            compile(str(code), name, "exec")
        except SyntaxError as e:
            raise Say(f"코드가 맞지 않습니다: {e.lineno}번째 줄 {e.msg}") from None
        if not re.search(r"(?m)^(?:async\s+)?def\s+run\s*\(", str(code)):
            raise Say("run(args) 함수가 있어야 합니다. args 는 dict, 돌려주는 것은 글이나 dict")
        p = params if isinstance(params, dict) and params.get("type") == "object" else {"type": "object", "properties": params if isinstance(params, dict) else {}}
        os.makedirs(self.dir, exist_ok=True)
        for ext, body in ((".py", str(code)), (".json", json.dumps({"description": str(description or name)[:500], "params": p}, ensure_ascii=False, indent=1))):
            tmp = os.path.join(self.dir, name + ext + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(tmp, os.path.join(self.dir, name + ext))
        return f"도구 「{name}」 를 만들었습니다. 바로 쓸 수 있습니다"

    def drop(self, name) -> bool:
        """지우지 않고 이름 뒤에 .off 를 붙여 둔다."""
        if name not in self.mt.names(self.dir):
            return False
        for ext in (".json", ".py"):
            if os.path.isfile(os.path.join(self.dir, name + ext)):
                os.replace(os.path.join(self.dir, name + ext), os.path.join(self.dir, name + ext + ".off"))
        return True


def tools(app) -> dict:
    shop, slots, look = app.shop, app.slots, app.look
    out = {}

    def add(name, label, desc, schema, run, group="home"):
        out[name] = {"label": label, "desc": desc, "schema": schema, "run": run, "group": group}

    def search(a, turn):
        r = shop.search(a.get("site") or "all", a.get("query") or "", a.get("kind") or "", a.get("sort") or "", "")
        rows = [f"- {x['name']} | site={x['site']} ref={x['ref']} | {KIND_KO.get(x['kind'], x['kind'])} | {x['base'] or '-'} | {gb(x['size'])} | 받은 수 {x['downloads']:,}" + (" | 이미 있음" if x["have"] else "") + (" | 동의 필요" if x.get("gated") else "")
                for x in r["items"][:12]]
        return {"text": ("\n".join(rows) or "찾은 것이 없습니다") + (f"\n({r['note']})" if r.get("note") else ""), "summary": f"{len(r['items'])}개 찾음", "ok": bool(rows),
                "models": [{k: x.get(k) for k in ("name", "site", "ref", "kind", "thumb", "base", "size", "have", "downloads", "likes", "by")} for x in r["items"][:12]]}
    add("store_search", "창고 찾기", "허깅페이스·씨비타이에서 모델을 찾는다. query 는 영어 이름이 잘 찾힌다", _obj(["query"], query=S, site={"type": "string", "enum": ["all", "hf", "civitai"]}, kind={"type": "string", "enum": ["brain", *CIVITAI]},
        sort={"type": "string", "enum": ["downloads", "likes", "new", "trend"]}), search)

    def item(a, turn):
        x = shop.item(a.get("site") or "", a.get("ref") or "")
        fs = "\n".join(f"- {f['file']} {gb(f['size'])} {f['fits']}" for f in x["files"][:30])
        return {"text": f"{x['name']} · {KIND_KO.get(x['kind'], x['kind'])} · 바탕 {x['base']} · 부름말 {x['trigger'] or '-'} · 허가 {x['licence'] or '-'} · 추천 {x['settings'] or '-'}\n{fs}", "summary": x["name"]}
    add("store_item", "창고 보기", "모델 하나의 파일 목록·부름말·추천 설정", _obj(["ref"], site=S, ref=S), item)

    def get(a, turn):
        r = shop.get(a.get("site") or "", a.get("ref") or a.get("url") or "", a.get("file") or "", a.get("use", True), a.get("kind") or "")
        j, need = r["job"], r.get("need")
        if need:
            return {"text": conf.me("받기 전에 본부장님이") + f" 한 번 해 주실 일이 있다: {need['do']}. 주소: {need['url'] or '-'}. 마치면 저절로 받는다. 이 말을 그대로 전한다.", "summary": need["do"]}
        return {"text": f"받기를 시작했다(받기 {j['id']}번 「{j['name']}」, {gb(j['total'])}). 뒤에서 돌고, 끝나면 " + ("저절로 끼워진다." if j["use"] else "창고에 놓인다.") + " 기다리지 말고 답해도 된다.", "summary": f"「{j['name']}」 받는 중"}
    add("store_get", "창고 받기", "모델 받기를 시작한다(뒤에서 돈다). ref 는 찾기의 ref 나 주소. file 을 비우면 이 PC 에 맞는 것. use=true 면 받은 뒤 바로 끼운다",
        _obj(["ref"], site=S, ref=S, file=S, use=B, kind=S), get)

    def jobs(a, turn):
        if a.get("id") and a.get("do"):
            return {"text": "했습니다" if shop.do(int(a["id"]), a["do"]) else "그 번호의 받기가 없습니다"}
        st = {"wait": "차례 기다림", "run": "받는 중", "pause": "멈춤", "done": "다 받음", "fail": "실패"}
        return {"text": "\n".join(f"- {j['id']}번 {j['name']} {st.get(j['state'], j['state'])} {gb(j['got'])}/{gb(j['total'])} {j['error'] or j['note']}" for j in shop.jobs()[:20]) or "받는 것이 없습니다", "summary": "받기 목록"}
    add("store_jobs", "받기 목록", "받는 중인 것 보기. id 와 do 로 멈춤·이어받기·취소", _obj(id=N, do={"type": "string", "enum": ["pause", "resume", "cancel"]}), jobs)

    def shelf(a, turn):
        xs = [x for x in shop.public() if not a.get("kind") or x["kind"] == a["kind"]]
        now, want = slots.now(), [str(w).strip().lower() for w in a.get("show") or [] if str(w).strip()]
        cards = [x for x in xs if x["kind"] in ("image", "video", "lora") and "lightning" not in x["name"].lower() and (not want or any(w == x["id"] or w in x["name"].lower() for w in want))]
        return {"models": [{k: x.get(k) for k in ("id", "key", "name", "kind", "thumb", "base", "size", "used_by", "trigger", "fits")} | {"mine": True} for x in cards[:24]] if "show" in a else [], "text": "지금 끼운 것: " + ", ".join(f"{NAMES[k]}={v if k != 'loras' else [(x['name'], x['strength']) for x in v]}" for k, v in now.items() if v) + "\n" +
                "\n".join(f"- {x['id']} {x['name']} | {KIND_KO.get(x['kind'], x['kind'])} | {x['base'] or '-'} | {gb(x['size'])}" + (f" | 부름말 {x['trigger']}" if x["trigger"] else "") + (" | 끼움" if x["used_by"] else "") for x in xs[:80]), "summary": f"가진 모델 {len(xs)}개"}
    add("shelf_list", "가진 모델", "가진 모델과 지금 끼운 것. 본부장님과 무엇을 끼울지 의논하거나 보여 달라 하시면 show 에 보여 드릴 모델 이름들을 넣는다(빈 목록이면 모두). 사진 카드로 뜨고 본부장님이 눌러 바로 끼우실 수 있다", _obj(kind=S, show={"type": "array", "items": S}), shelf)

    def sample(a, turn):
        xs = [shop.pick(a["model"])] if a.get("model") else [x for x in shop.shelf(False) if x["kind"] == "image" and not x["thumb"] and "edit" not in x["name"].lower()]
        if any(x["kind"] != "image" for x in xs):
            return {"ok": False, "text": "견본은 그림 모델만 그릴 수 있습니다"}
        bad, tell = [], turn.get("tell") or (lambda t: None)
        for i, x in enumerate(xs[:12]):
            tell(f"{x['name']} 견본 그리는 중 ({i + 1}/{len(xs[:12])})")
            why = app.hands.sample(x, turn, lambda t: None)
            if why:
                bad.append(f"{x['name']}: {why}")
        ids, n = {x["id"] for x in xs[:12]}, len(xs[:12]) - len(bad)
        return {"ok": n > 0 or not xs, "text": (f"견본 {n}장을 그려 표지로 걸었습니다" if xs else "표지가 없는 그림 모델이 없습니다") + ("\n안 된 것: " + "; ".join(bad) if bad else ""), "summary": f"견본 {n}장",
                "models": [{k: x.get(k) for k in ("id", "key", "name", "kind", "thumb", "base", "size", "used_by", "trigger", "fits")} | {"mine": True} for x in shop.public() if x["id"] in ids]}
    add("shelf_sample", "견본 그리기", "사진이 없는 그림 모델마다 같은 장면으로 견본 한 장씩 그려 표지로 건다. model 을 적으면 그 모델만 새로 그린다", _obj(model=S), sample)

    def use(a, turn):
        if a.get("back"):
            return {"ok": slots.undo() is not None, "text": "바로 전에 끼워 두었던 것으로 되돌렸습니다"}
        ok, say, _job = shop.use(a.get("model") or "", a.get("slot") or "", a.get("strength"), a.get("off") is True, a.get("with") or "", {"kind": a.get("kind") or "", "family": a.get("family") or ""} if a.get("kind") or a.get("family") else None)
        return {"ok": ok, "text": say + (". 끝나면 저절로 끼워지고, 안 되면 앞 모델이 그대로 있다" if _job else "")}
    add("shelf_use", "모델 끼우기", "가진 모델을 자리에 끼운다(이름이나 id). LoRA 는 여러 장, strength 는 세기. off=true 면 뺀다. back=true 면 바로 전으로. 종류를 못 가린 모델은 kind·family 를 적어 끼운다. LoRA 가 안 맞으면 with 에 맞는 모델",
        _obj(model=S, slot={"type": "string", "enum": [s for ss in FITS.values() for s in ss]}, strength=N, off=B, back=B, kind=S, family=S, **{"with": S}), use)
    add("shelf_remove", "모델 빼기", "가진 모델을 휴지통 자리로. restore=true 면 되돌린다", _obj(["model"], model=S, restore=B), lambda a, t: shop.restore(a.get("model")) if a.get("restore") else shop.remove(a.get("model")))

    def sets(a, turn):
        if a.get("save"):
            slots.save(a["save"])
            return "지금 끼운 것들을 「" + str(a["save"]) + "」 한 벌로 저장했습니다"
        hit = next((s for s in slots.sets() if s["name"] == a.get("wear") or str(s["id"]) == str(a.get("wear"))), None)
        if a.get("wear"):
            return {"ok": bool(hit and slots.wear(hit["id"])), "text": f"「{hit['name']}」 한 벌로 갈아입었습니다" if hit else "그 이름의 한 벌이 없습니다"}
        return "\n".join(f"- {s['name']}" + (" (지금)" if s.get("on") else "") for s in slots.sets()) or "저장한 한 벌이 없습니다"
    add("shelf_sets", "한 벌", "끼운 모델 한 벌을 이름 붙여 저장(save)하거나 갈아입는다(wear). 비우면 목록", _obj(save=S, wear=S), sets)

    add("look_get", "방 꾸밈 보기", "지금 화면 꾸밈", _obj(), lambda a, t: json.dumps(dict(look.now(), saved=[x["name"] for x in look.saved()]), ensure_ascii=False))

    def look_set(a, turn):
        if a.get("back"):
            return {"ok": look.wear("prev") is not None, "text": "바로 전 꾸밈으로 되돌렸습니다"}
        if a.get("wear"):
            hit = next((x for x in look.saved() if x["name"] == a["wear"]), None)
            return {"ok": bool(hit and look.wear(hit["id"])), "text": "저장해 둔 꾸밈으로 바꿨습니다" if hit else "그 이름의 꾸밈이 없습니다"}
        v = look.put({k: a[k] for k in a if k not in ("save", "back", "wear")})
        if a.get("save"):
            look.save(a["save"])
        return "꾸밈을 바꿨습니다. 지금: " + json.dumps({k: v[k] for k in v if k != "css" and v[k] not in ("", None)}, ensure_ascii=False)
    add("look_set", "방 꾸미기", "화면 꾸밈을 바꾼다. 바꿀 칸만 넣는다. theme: lobby 로비 day 한낮 drive 밤길 gallery 화랑 garden 온실 theatre 극장 drafting 설계실. bg.kind: scene image video color none. bg.url 은 그린 그림의 파일 이름이나 경로. save=이름으로 저장, wear=저장한 꾸밈, back=바로 전으로",
        _obj(theme=S, accent=S, bg=_obj(kind=S, url=S, dim=N, blur=N), font=S, scale=N, density=S, radius=N, motion=B, name=S, avatar=S, face={"type": "string", "enum": ["small", "hide", "big"]}, greeting=S, layout=S, css=S, save=S, wear=S, back=B), look_set)

    def me(a, turn):
        done = []
        if isinstance(a.get("persona"), str):
            app.set_settings({"persona": a["persona"]})
            done.append("성격 글")
        who = {k: a[k] for k in ("name", "call_me", "tone", "traits", "about") if isinstance(a.get(k), str)}
        if who:
            app.set_hello(who)
            done.append("이름과 말투")
        if isinstance(a.get("tools"), dict):
            app.set_settings({"tools": a["tools"]})
            done.append("도구 묶음")
        if done:
            return ", ".join(done) + " 바꿨습니다"
        return f"[나]\n{json.dumps(app.hello(), ensure_ascii=False)}\n\n[성격 글]\n{app.persona()}\n\n[도구 묶음]\n" + "\n".join(f"- {t['id']} {t['label']} {'켜짐' if t['on'] else '꺼짐'}" for t in app.box.public())
    add("self_set", "나를 바꾸기", "내 이름(name)·본부장님을 부르는 말(call_me)·말투(tone)·성격(traits)·본부장님 이야기(about)·성격 글(persona)·도구 묶음(tools {id:true/false})을 보고 바꾼다. 비우면 보기",
        _obj(name=S, call_me=S, tone=S, traits=S, about=S, persona=S, tools=O), me)

    def learn(a, turn):
        x = app.learn.add(a.get("text") or "", a.get("kind") or "remember", "self" if a.get("by_me") else "owner", a.get("folder") or "")
        return {"text": f"{x['id']}번으로 적어 두었습니다: {x['text'][:200]}" + (" (뒤에서 읽는 중)" if x["path"] else ""), "summary": x["text"][:80]}
    add("learn_add", "배우기", "본부장님이 가르쳐 주신 것을 오래 간직한다. kind: taste 취향 · way 일하는 법 · remember 기억할 것. 자료 폴더는 folder 에 경로. 시키지 않았는데 스스로 알게 된 것이면 by_me=true",
        _obj(text=S, kind={"type": "string", "enum": ["taste", "way", "remember"]}, folder=S, by_me=B), learn)
    add("learn_list", "배운 것 보기", "가르쳐 주신 것과 스스로 배운 것. word 로 찾기", _obj(word=S), lambda a, t: "\n".join(f"- {x['id']}번 [{x['label']}·{x['from']}] {x['text'][:200]}" + (f" ({x['path']} · {x['state']})" if x["path"] else "")
        for x in (app.learn.match(a["word"]) if a.get("word") else app.learn.list())[:60]) or "아직 배운 것이 없습니다")

    def forget(a, turn):
        hit = app.learn.match(a.get("id") or a.get("word"))
        if len(hit) != 1:
            return {"ok": False, "text": "번호로 하나를 골라 주세요: " + (", ".join(f"{x['id']}번 {x['text'][:40]}" for x in hit[:10]) or "맞는 것이 없습니다")}
        app.learn.forget(hit[0]["id"])
        return f"「{hit[0]['text'][:80]}」 을 잊었습니다"
    add("learn_forget", "잊기", "배운 것 하나를 지운다", _obj(id=N, word=S), forget)

    def connect(a, turn):
        r = app.connect(a.get("service") or "", "")
        return {"text": conf.me("본부장님이") + f" 이 주소를 눌러 로그인하면 이어진다. 주소를 그대로 전한다: {r['url']}" if r.get("url") else r["text"], "summary": "로그인 주소를 만들었습니다"}
    add("connect_service", "바깥 서비스 잇기", "클링·탑뷰·드롭샷·일레븐랩스·구글에 로그인할 주소를 만든다", _obj(["service"], service={"type": "string", "enum": ["kling", "topview", "dropshot", "elevenlabs", "google"]}), connect)

    def make(a, turn):
        if a.get("off"):
            return {"text": "그 도구를 치웠습니다"} if app.mine.drop(a.get("name")) else {"ok": False, "text": "그 이름의 도구가 없습니다"}
        return app.mine.put(a.get("name"), a.get("description"), a.get("code") or "", a.get("params"))
    add("tool_make", "도구 만들기", "내가 쓸 새 도구를 파이썬으로 만든다. code 에 def run(args): … return 글. params 는 {칸:{type,description}}. off=true 면 치운다",
        _obj(["name"], name=S, description=S, code=S, params=O, off=B), make)
    app.more_tools(add, _obj)
    return out
