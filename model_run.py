# -*- coding: utf-8 -*-
"""13판 고르신 모델 받기를 끝까지(덧붙임 ⑩⑪⑱⑲) — ✅ 한 번 뒤: 받기 → 맞는 폴더 → 그림 엔진 목록(필요하면 엔진 켜기·다시 켜기) → 한 번 써 보기.

- 여러 개는 줄 세워 하나씩. 진행 카드 하나에 「3개 중 2개 끝 · 1개 실패(이유)」. 카드에 적힌 파일만 받는다.
- 받다가 막히면 바로 그 파일로만 길 두 가지를 더: 연결을 새로 맺어 이어 받기 → 설정(tools.model_alternates)에 적힌 공개 사본 또는 쉬었다 이어 받기.
  동의·열쇠로 막힌 것은 다른 길로 돌아가지 않는다. 다른 파일로 바꾸는 것은 새 ✅ — 그래서 다 막히면 같은 이름의 다른 후보를 저절로 찾아 카드에 접어 두기까지만 한다(표를 저절로 펼치지 않는다).
- 내려받는 코드는 여기 없다(기존 comfy_setup download_model 을 부른다).
"""
from __future__ import annotations

import json
import os
import time

KIND = {"loras": "LoRA", "checkpoints": "그림 모델", "diffusion_models": "그림 모델", "unet": "그림 모델", "vae": "VAE", "text_encoders": "글 인코더", "clip": "글 인코더",
        "upscale_models": "업스케일 모델", "controlnet": "ControlNet", "embeddings": "임베딩"}
FINAL = {"받지 않음", "공간 부족", "너무 큼", "주소 거부", "파일 이름 오류", "이미 있음", "파일 쓰기 실패", "주소 오류", "종류 오류", "중단함"}      # 다시 해도 같은 까닭
WAYS = ("원래 주소에서 받기", "연결을 새로 맺어 이어 받기", "공개된 같은 파일이 있는 다른 주소까지 해 보기")
WAY_REST = "쉬었다가 한 번 더 이어 받기"
TRY_PROMPT = "a red apple on a wooden table, soft daylight"


def _gb(n) -> str:
    return "" if not n else f"{n / 1024 ** 3:.1f}GB" if n >= 1024 ** 3 / 10 else f"{n / 1024 ** 2:.1f}MB" if n >= 1024 ** 2 / 10 else f"{max(1, round(n / 1024))}KB"


class Run:
    def __init__(self, app, hid, args, stop):
        self.app, self.hid, self.stop = app, hid, stop
        self.t = app.cfg["tools"]
        self.items = [dict(x) for x in (args.get("items") if args.get("action") == "download_models" else [args])]
        self.st = [{"name": x.get("name") or x.get("filename") or "모델", "state": "wait", "why": ""} for x in self.items]
        self.last = 0.0
        self.images, self.files = [], []

    # ---------------- 진행 ----------------
    def show(self, msg, n=None, total=None, force=True, **kw):
        if not force and time.time() - self.last < 0.3 and n != total:
            return
        self.last = time.time()
        k, i = len(self.items), next((j for j, s in enumerate(self.st) if s["state"] == "run"), 0)
        p = {"n": n if n is not None else 0, "total": total, "message": (f"{k}개 중 {i + 1}번째 · " if k > 1 else "") + msg}
        p.update({x: v for x, v in kw.items() if v is not None})
        if k > 1:
            p["items"] = self.st
        self.app.db.x("UPDATE hand_actions SET progress=? WHERE id=?", (json.dumps(p, ensure_ascii=False), self.hid))

    def head(self) -> str:
        ok, bad = sum(s["state"] == "ok" for s in self.st), [s for s in self.st if s["state"] in ("fail", "unsure")]
        return f"{len(self.st)}개 중 {ok}개 끝" + (f" · {len(bad)}개 실패({', '.join(dict.fromkeys(s['why'] for s in bad))})" if bad else "")

    # ---------------- 하나 ----------------
    def get(self, it, s) -> dict:
        """받기(길 셋까지). 돌려줌 마지막 결과."""
        a = {k: v for k, v in it.items() if k in ("url", "kind", "filename", "_pick")}
        a["action"] = "download_model"
        s["ways"], res = [], {}
        alts = bool(self.t.get("model_alternates"))
        for w in range(3):
            if w and res.get("summary") == "지문 불일치" and (w == 1 or not alts):      # 같은 곳에서 또 받아도 같다 — 공개 사본이 있을 때만 그리로
                continue
            alt = w == 2 and alts
            way = WAYS[w] if w < 2 or alt else WAY_REST
            if w:
                self.show(way, dl=1)
                if self.stop.wait(float(self.t.get("download_retry_wait_sec", 2)) * (2 if w == 1 else 1 if alt else 15)):
                    break

            def on(pr):
                msg = str(pr.get("message") or "받는 중")
                self.show(msg if not w or msg != "모델 받는 중" else way, pr.get("progress"), pr.get("total"), False, speed=pr.get("speed"), eta=pr.get("eta"), dl=1)
            res = self.app.hub.run_hand("comfy_setup", dict(a, _way=w), self.stop, on)
            if res["ok"] or res["stopped"]:
                return res
            s["ways"].append(f"{way} — {res['summary']}")
            if (res.get("sc") or {}).get("block") or res["summary"] in FINAL or (res.get("sc") or {}).get("http") in (400, 404, 410):
                break
        return res

    def listed(self, kind, name):
        r = self.app.models.ask({"action": "download_model", "_seen": [kind, name]}, 15)
        return r.get("seen") if isinstance(r, dict) else None

    def engine(self, kind, name, seen) -> tuple:
        """그림 엔진 목록에 보일 때까지: 꺼져 있으면 켜고, 켜져 있는데 안 보이면(앱이 켠 것일 때만) 다시 켠다. 돌려줌 (보이나, 한 줄)."""
        eng = self.app.engines
        if seen is True:
            return True, "그림 엔진 목록에 보임"
        if self.app.video.running():
            return seen, "영상을 뽑는 중이라 그림 엔진 목록은 확인하지 못했습니다"
        wait = lambda sec: self.show(f"그림 엔진 켜는 중 {sec}초") or self.stop.is_set()      # noqa: E731
        if seen is None and not eng.comfy_up():
            r = eng.ensure_comfy(on_wait=wait)
            if not r.get("ok"):
                return None, "그림 엔진이 꺼져 있고 켜지지 않아 목록은 확인하지 못했습니다"
            seen = self.listed(kind, name)
        if seen is not True and eng.started_by_app("comfy"):
            if not eng.comfy_idle():
                return seen, "다른 그림을 그리는 중이라 그림 엔진을 다시 켜지 않았습니다. 목록에는 아직 안 보입니다"
            self.show("그림 엔진 다시 켜는 중")
            with eng.lock:
                eng._kill("comfy")
            r = eng.ensure_comfy(on_wait=wait)
            seen = self.listed(kind, name) if r.get("ok") else None
        if seen is True:
            return True, "그림 엔진 목록에 보임"
        return seen, "그림 엔진 목록에 아직 안 보입니다" if seen is False else "그림 엔진 목록을 확인하지 못했습니다"

    def attempt(self, it, kind, name, sc=None) -> tuple:
        """한 번 써 보기: (True 됨 · False 안 됨 · None 해 볼 수 없음, 한 줄)."""
        if self.t.get("model_try_after") is False:
            return None, ""
        if self.app.engines.outside():
            return None, "그림 엔진이 이 PC 밖에 있어 시험 그림은 건너뛰었습니다"
        pick = dict(it.get("_pick") or {}, **{k: sc[k] for k in ("base", "fits") if k in (sc or {})})      # 받은 파일 속이 찾기 표보다 먼저
        if kind == "loras":
            if pick.get("fits") is not True or pick.get("base") in ("Wan", "LTX"):
                return None, "지금 그림 모델과 맞는 LoRA 가 아니라 시험 그림은 건너뛰었습니다"
            a = {"prompt": TRY_PROMPT, "subject": "other", "aspect_ratio": "1:1", "count": 1, "loras": [{"name": name, "strength": 0.8}]}
        elif kind == "checkpoints" and pick.get("base") not in ("Wan", "LTX"):
            a = {"prompt": TRY_PROMPT, "_try_ckpt": name}
        else:
            return None, "글 인코더와 VAE 를 함께 써야 하는 모델이라 시험 그림은 건너뛰었습니다" if kind in ("diffusion_models", "checkpoints") else ""
        self.show("시험 그림 한 장 그려 보는 중")
        spec = {"fn": "comfy_image", "mcp_name": "comfy_image", "group": "comfy_image", "row": None, "server": "builtin:comfy_image"}
        r = self.app.hub.run(spec, a, self.stop)
        sc = r.get("sc") or {}
        names = [n for n in sc.get("images") or [] if self.app.hub.image_path(str(n))]
        if r["ok"] and names and (kind != "loras" or sc.get("loras")):
            self.images += names[:1]
            next(x for x in self.st if x["state"] == "run")["img"] = names[0]      # 어느 모델로 그린 것인지
            return True, "시험 그림 나옴"
        if "워크플로" in str(sc.get("summary") or ""):
            return None, "기본 그림 흐름이 없어 시험 그림은 건너뛰었습니다"
        return False, "시험 그림이 나오지 않았습니다" + (f"({sc['summary']})" if sc.get("summary") and not r["ok"] else "")

    def one(self, i):
        it, s = self.items[i], self.st[i]
        s["state"] = "run"
        sc = {}
        if it.get("_only_check"):                    # 다시: 받기는 끝났고 확인만 남은 것
            sc = dict(it["_only_check"])
        else:
            self.show("받기 시작", 0, (it.get("_pick") or {}).get("size"), dl=1)
            r = self.get(it, s)
            sc = r.get("sc") or {}
            if r.get("stopped"):
                s.update(state="stop", why="중단함")
                return r
            if not r.get("ok"):
                b = sc.get("block") or {}
                s.update(state="fail", why={"gated": "동의 필요", "key_missing": "열쇠 필요", "key_bad": "열쇠가 맞지 않음", "auth": "로그인 필요"}.get(b.get("why")) or r.get("summary") or "받지 못함")
                return r
        kind, name = sc.get("kind") or it.get("kind"), os.path.basename(str(sc.get("target") or ""))
        s.update(got={k: sc.get(k) for k in ("target", "kind", "bytes", "size_text")}, line=f"{KIND.get(kind, kind)} · {sc.get('size_text') or ''}".strip(" ·"))
        self.files.append(sc)
        self.show("그림 엔진 목록 확인하는 중")
        seen, line = self.engine(kind, name, sc.get("listed") if "listed" in sc else self.listed(kind, name))
        s["engine"] = line
        ok, tl = self.attempt(it, kind, name, sc) if seen is True and not self.stop.is_set() else (None, "")
        s["tried"] = tl
        s["listed"] = seen
        if seen is False or ok is False:
            s.update(state="unsure", why=line if seen is False else tl)
        else:
            s.update(state="ok", why="")
        return {"ok": s["state"] == "ok", "summary": s["why"], "text": "", "sc": sc, "stopped": False}

    # ---------------- 전부 ----------------
    def run(self) -> dict:
        t0, last = time.time(), {}
        for i in range(len(self.items)):
            if self.stop.is_set():
                self.st[i].update(state="stop", why="중단함")
                continue
            last = self.one(i)
        many, s0 = len(self.items) > 1, self.st[0]
        ok = all(s["state"] == "ok" for s in self.st)
        lines = [self.head()] if many else []
        for s in self.st:
            t = {"ok": "끝", "unsure": "받기는 끝났고 확인이 안 됨", "fail": "못 받음", "stop": "중단함"}.get(s["state"], "안 함")
            bits = [x for x in (s.get("line"), s.get("engine"), s.get("tried") if s["state"] != "unsure" or s.get("tried") != s["why"] else "", s["why"] if s["state"] in ("unsure", "fail") else "") if x]
            lines.append((f"{s['name']} — " if many else "") + t + (" · " + " · ".join(dict.fromkeys(bits)) if bits else ""))
        bad = [s for s in self.st if s["state"] == "fail"]
        nxt = ""
        if bad and not many and not (last.get("sc") or {}).get("block"):
            nxt = self.next_line(last)
            lines = [last.get("text") or lines[0]] + [f"해 본 것 {j}: {w}" for j, w in enumerate(s0.get("ways") or [], 1)] + ([nxt] if nxt else [])
        elif not many and last.get("text") and not ok and (last.get("sc") or {}).get("block"):
            lines = [last["text"]]
        elif not many and s0["state"] == "stop":
            lines = [last.get("text") or "본부장님이 중단했습니다."]
        elif many and any(s.get("ways") for s in bad):
            lines += [f"{s['name']} 에서 해 본 것: " + " / ".join(s["ways"]) for s in bad if s.get("ways")]
        f = self.files[-1] if self.files else {}
        sc = {"images": self.images[:4], "dl": {"items": [{k: s.get(k) for k in ("name", "state", "why", "line", "engine", "tried", "img")} for s in self.st], "head": self.head() if many else "",
                                                 "target": f.get("target") if not many else "", "bytes": f.get("bytes"), "size_text": f.get("size_text"), "kind": KIND.get(f.get("kind"), f.get("kind")),
                                                 "listed": s0.get("listed"), "engine": s0.get("engine"), "tried": s0.get("tried"), "next": nxt, "again": any(s["state"] in ("fail", "unsure", "stop") for s in self.st)},
              "left": [dict(it, **({"_only_check": s["got"]} if s["state"] == "unsure" else {})) for it, s in zip(self.items, self.st) if s["state"] != "ok"]}
        if not many and (last.get("sc") or {}).get("block"):
            sc["block"] = last["sc"]["block"]
        stopped = any(s["state"] == "stop" for s in self.st)
        q = next((str((it.get("_pick") or {}).get("q") or "") for it, s in zip(self.items, self.st) if s["state"] == "fail" and s.get("ways") and len(s["ways"]) == 3), "")
        if q and not stopped:                       # 다 막혔다 — 묻지 않고 할 수 있는 다음 길(읽기만)까지 해 둔다
            self.show("같은 이름의 다른 후보 찾는 중")
            it = next(it for it in self.items if (it.get("_pick") or {}).get("q") == q)
            cid = self.app.db.one("SELECT conv_id FROM hand_actions WHERE id=?", (self.hid,))["conv_id"]
            found = self.app.models.others(cid, q, "lora" if it.get("kind") == "loras" else None, [x.get("url") for x in self.items], self.stop)
            sc["dl"]["found"], sc["dl"]["looked"] = found, f"같은 이름의 다른 후보 {len(found['rows'])}개를 찾아 두었습니다." if found else "다른 후보를 찾지 못했습니다."
            lines.append(sc["dl"]["looked"])
        return {"ok": ok, "text": "\n".join(x for x in lines if x), "summary": self.head() if many else ("" if ok else s0["why"]), "sc": sc, "err": None if ok else "tool_error", "stopped": stopped,
                "seconds": round(time.time() - t0, 1)}

    @staticmethod
    def next_line(last) -> str:
        s = last.get("summary") or ""
        if s == "공간 부족":
            return "다음에 할 것: 적힌 만큼 비우신 뒤 「다시 받기」를 눌러 주세요."
        if s in ("연결 끊김", "내려받기 실패") or not s:
            return "다음에 할 것: 받은 데까지 남겨 두었습니다. 「다시 받기」 를 누르시면 이어 받습니다."
        return "다음에 할 것: 「다시 받기」를 누르시면 이 파일부터 다시 해 봅니다."


def run(app, hid, args, stop) -> dict:
    return Run(app, hid, args, stop).run()
