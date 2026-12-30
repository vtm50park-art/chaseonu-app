# -*- coding: utf-8 -*-
"""손 — 두뇌가 부른 도구 하나를 실제로 돌린다. 도구마다 앱이 채워 줘야 하는 칸(첫 그림·끼운 모델 등)만 채우고, 결과는 그대로 돌려준다.

되묻는 카드는 없다. 예외는 둘: 크레딧이 드는 원격 만들기(credit.py), 미성년 지키는 줄(kids.py).
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import secrets
import shutil
import struct
import time
import urllib.parse
import urllib.request

import conf
import credit
import edit_flow
import eyes
import faces
import kids
import store
from sites import Say
from engine import progress_text
from toolbox import REMOTE, Gone, Stopped, house_say, text_of

IMG, VID, AUD = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"), (".mp4", ".webm", ".mov", ".mkv", ".m4v"), (".mp3", ".wav", ".m4a", ".ogg", ".flac")
_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|/)[^\"'<>|*?\r\n\t]{1,400}?\.(?:png|jpe?g|webp|gif|mp4|webm|mov|mp3|wav|m4a)(?![\w])", re.I)
_URL = re.compile(r"https://[^\s\"'<>)\]}\\]+?\.(?:png|jpe?g|webp|gif|mp4|webm|mov|mp3|wav|m4a)(?:\?[^\s\"'<>)\]}\\]*)?(?![\w])", re.I)
MAKES = {"comfy_image", "comfy_video", "comfy_edit"}
image_flow = conf.old("image_flow")
# 세 갈래: fast 빠르게(시안) · real 실사(보통, 가속 부품이 있으면 몇 걸음) · best 최고로(모든 걸음). 말씀이 단추보다 먼저다.
_PACE = (("best", re.compile(r"최고\s*(?:화질|품질|로)|공들여|천천히\s*(?:제대로|그려)|오래\s*걸려도|납품")), ("fast", re.compile(r"빨리|빠르게|얼른|급하게|급해|대충|초안|시안(?!\s*(?:색|블루))")), ("real", re.compile(r"실사|진짜\s*(?:사진|사람)처럼")))
_NOPE = re.compile(r"\s*(?:말고|아니|빼고)|\S{0,2}\s*(?:안|않|필요\s*없)")
_HAND = re.compile(r"(?i)\b(?:hands?|fingers?)\b|(?<![가-힣])(?:두\s?|양\s?|맨|왼|오른)?손(?!님|수건|톱|잡이|질|실|해|자|녀|주|쉽|쉬|색)")
_FOOT = re.compile(r"(?i)\b(?:full[- ]?body|head to toe|full[- ]?length|feet|foot|barefoot|toes?|sandals?|legs?|sitting|kneeling|yoga|dancing|lying)\b|전신"
                   r"|(?<![가-힣])(?:두\s?|양\s?|맨|왼|오른)?(?:발(?!표|코니|레|라드|랄|명|견|전|행|송|음|급|매|생|달|랜|끈|언|효|자국)|다리(?!미|를 놓))|신발|앉|누워|요가|(?<![가-힣])춤|포즈")      # 단발 · 금발 · 기다리다 · 맞춤은 몸이 아니다
_HAND_SAY = "each visible hand has five separate natural fingers"
_FOOT_SAY = "anatomically correct body, the left foot is on the left leg and the right foot on the right leg, big toes on the inner side, both feet turned the same way as the knees"


def limb_words(text: str) -> str:
    """손이나 발이 보이는 그림에만 붙이는 말. 말씀에 손이 없으면 손 이야기를 꺼내지 않는다(꺼내면 손을 들어 보인다)."""
    hand, foot = bool(_HAND.search(text)), bool(_FOOT.search(text))
    return ", ".join(([_FOOT_SAY] if foot else []) + ([_HAND_SAY] if hand else []))


LOOK_LIMBS = ("Look closely at the hands, legs and feet of the person in this image. hands: does every visible hand have five or fewer separate, naturally jointed fingers? feet: is every visible foot attached the natural way, "
              "with the big toe on the inner side and the toes pointing the way the knee points (not a left foot on the right leg, not turned backwards)? legs: is the number of arms and legs right? Use null when it is hidden or you are not sure. "
              'Answer with one JSON object only: {"hands": true or false or null, "feet": true or false or null, "legs": true or false or null}')
SAMPLE = "photo portrait of a Korean woman in her early thirties, waist up, beige knit sweater, standing by a cafe window, soft morning light, natural skin texture, calm smile"
LONG_SEC = 7 * 86400


def kind_of(name) -> str:
    e = os.path.splitext(str(name).split("?")[0])[1].lower()
    return "image" if e in IMG else "video" if e in VID else "audio" if e in AUD else "file"


def image_size(path) -> list:
    try:
        with open(path, "rb") as f:
            b = f.read(512 * 1024)
        if b[:8] == b"\x89PNG\r\n\x1a\n":
            return list(struct.unpack(">II", b[16:24]))
        if b[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(b):
                if b[i] != 0xFF:
                    i += 1
                    continue
                if b[i + 1] in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", b[i + 5:i + 9])
                    return [w, h]
                i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    except (OSError, struct.error, IndexError):
        pass
    return [0, 0]


class Files:
    """화면에 보일 파일 장부. /media/<이름> 은 여기 적힌 것만 내준다(주소로 다른 파일을 부를 수 없다)."""

    def __init__(self, db, cfg=None):
        self.db, t = db, os.path.realpath
        self.own = [t(conf.HOUSE) + os.sep, *([t(cfg["data_dir"]) + os.sep] if cfg else [])]
        self.given = t(cfg["attach_dir"]) + os.sep if cfg else ""

    def inner(self, path) -> bool:
        """집이 일하다 만든 것인가(중간 그림 · 섬네일 · 견본). 재료함과 보관함에는 넣지 않는다. 붙이신 파일과 결과물은 아니다."""
        p = os.path.realpath(path)
        return any(p.startswith(d) for d in self.own) and not (self.given and p.startswith(self.given))

    def add(self, path, title="") -> dict:
        p = os.path.realpath(path)
        r = self.db.one("SELECT * FROM files WHERE path=?", (p,))
        if not r:
            ext = os.path.splitext(p)[1].lower()
            n = secrets.token_hex(12) + (ext if re.fullmatch(r"\.[a-z0-9]{1,8}", ext) else "")
            self.db.x("INSERT INTO files(name,path,title,kind,created_at) VALUES(?,?,?,?,?)", (n, p, title or os.path.basename(p), kind_of(p), store.now()))
            r = self.db.one("SELECT * FROM files WHERE name=?", (n,))
        return {"id": r["name"], "name": r["title"], "kind": r["kind"], "url": "/media/" + r["name"], "path": r["path"]}

    def get(self, name) -> dict | None:
        r = self.db.one("SELECT * FROM files WHERE name=?", (str(name),))
        return {"id": r["name"], "name": r["title"], "kind": r["kind"], "url": "/media/" + r["name"], "path": r["path"]} if r else None


class Shut(Exception):
    """나온 그림이 걸려 담지도 보이지도 않는다. 글 = 화면에 갈 한 줄."""


class Hands:
    def __init__(self, cfg, db, box, eng, slots, shop, cards, files, log, mask, home):
        self.cfg, self.db, self.box, self.eng, self.slots, self.shop, self.cards, self.files, self.log, self.mask, self.home = cfg, db, box, eng, slots, shop, cards, files, log, mask, home
        self.picks, self.faces = conf.old("model_slot"), faces.Faces()
        try:      # 명령·크롬으로 받은 모델의 미성년 거르개 — 옛 앱의 것을 그대로(껍데기만 새로)
            self.models = conf.old("model_pick").ModelPick(self, kids.find, set(), conf.old("child_mark"))
        except Exception as e:  # noqa
            self.models = None
            log("model_pick_off", err=type(e).__name__)

    # model_pick 이 부르는 자리
    @property
    def hub(self):
        return self

    def builtin_command(self, group):
        return group, []

    def client(self, key, group, args):
        srv = self.box.servers[group]
        return type("C", (), {"call": staticmethod(lambda fn, a, timeout=None: srv.call(fn, a))})

    def hand_plan(self, fn, args, timeout=30):
        return self.box.servers["comfy_hands"].call(fn, args).get("structuredContent") or {}

    # ---------------------------------------------------------------- 부르기
    def run(self, spec, args, turn, tell) -> dict:
        """{ok, text(두뇌에게), summary(화면에), media:[주소]}. turn: {cid, text, stop, images:[경로]}"""
        t0 = time.time()
        try:
            args = args if isinstance(args, dict) else {}
            if spec.get("home"):
                r = self.home[spec["name"]]["run"](args, dict(turn, tell=tell))
                r = r if isinstance(r, dict) else {"text": str(r)}
                out = dict({"ok": True, "summary": "", "media": []}, **r)
            else:
                out = self._mcp(spec, {k: v for k, v in args.items() if not str(k).startswith("_")}, turn, tell)
        except Stopped:
            out = {"ok": False, "text": conf.me("본부장님이 멈췄습니다."), "summary": "멈춤", "media": []}
        except Gone:
            out = {"ok": False, "text": "도구가 도는 중에 꺼졌습니다. 다음에 부르면 다시 켜집니다. 방금 일이 됐는지는 확인해야 압니다.", "summary": "도구가 꺼짐", "media": []}
        except Exception as e:  # noqa
            say = str(e) if type(e).__name__ in ("Say", "ValueError") and "가" <= str(e)[:1] <= "힣" else f"도구가 도는 중에 멈췄습니다({type(e).__name__}: {str(e)[:200]})"
            out = {"ok": False, "text": say, "summary": say[:80], "media": []}
        out["text"], out["summary"] = self.mask(out["text"]), self.mask(re.sub(r"\s+", " ", str(out.get("summary") or out["text"]))[:200])
        self.log("tool", name=spec["name"], ok=int(out["ok"]), sec=round(time.time() - t0, 1))
        return out

    def _mcp(self, spec, args, turn, tell) -> dict:
        g, name, stop = spec["group"], spec["name"], turn["stop"]
        srv, say = self.box.servers[g], lambda p: tell(progress_text(p) if isinstance(p, dict) else str(p))
        paid = g in REMOTE and credit.paid(g, name)
        no = self._kids(g, name, args, turn, paid)
        if no:
            return {"ok": False, "text": no, "summary": no, "media": []}
        if paid:
            what = re.sub(r"\s+", " ", str(args.get("prompt") or args.get("text") or args.get("script") or ""))[:300]
            line = f"{name}" + (f" · {args.get('model')}" if args.get("model") else "") + (f" · {what}" if what else "")
            if not self.cards.ask(turn["cid"], self.box.labels.get(g, g), self.mask(line), credit.estimate(self.cfg, srv, g, name, args), stop):
                return {"ok": False, "text": conf.me("본부장님이 이 크레딧은 쓰지 말자고 하셨다. 다른 길로 한다."), "summary": "안 함", "media": []}
        fn = getattr(self, "_do_" + name, None) if g in ("comfy_image", "comfy_video", "comfy_hands", "model_hands", "pc_hands", "memory_shelf") else None
        if fn:
            res = fn(srv, args, turn, say)
        elif spec.get("two"):
            res = self._two(srv, name, args, stop, say)
        else:
            if name == "eleven_tts" and not args.get("voice_id"):
                args["voice_id"] = self.slots.now()["voice"]
            res = srv.call(name, args, stop, say)
            credit.heard(name, res) if g == "topview" else None
        if stop.is_set() and res.get("isError"):
            raise Stopped()
        sc = res.get("structuredContent") if isinstance(res.get("structuredContent"), dict) else {}
        text = house_say(g, text_of(res) or str(sc.get("summary") or "(결과 글 없음)"), bool(res.get("isError")))
        try:
            media = self._media(g, name, text, sc, turn.get("t0") or time.time(), kids.words_in(args) + "\n" + str(turn.get("text") or ""))
            drew = turn.pop("_drew", "")
            if drew and media and media[0].get("kind") == "image":      # 표지가 없던 모델은 처음 그린 그림이 표지가 된다
                self.shop.face(drew, media[0]["url"])
        except Shut as e:
            return {"ok": False, "text": str(e), "summary": str(e), "media": []}
        return {"ok": not res.get("isError"), "text": text, "summary": text if text == kids.SAY else house_say("comfy_hands", str(sc.get("summary") or text.split("\n")[0]), False), "media": [m["url"] for m in media], "files": media}

    def _two(self, srv, name, args, stop, say) -> dict:
        """계획(plan) → 실행(run) 두 걸음짜리 도구를 한 번에."""
        plan = srv.call(name, dict(args, mode="plan"), stop, say)
        sc = plan.get("structuredContent") or {}
        card = sc.get("card") if isinstance(sc.get("card"), dict) else sc
        pid = card.get("plan_id") or sc.get("plan_id")
        if plan.get("isError") or not pid:
            return plan
        return srv.call(name, dict(args, mode="run", plan_id=pid, **({"output_name": card["output_name"]} if card.get("output_name") else {})), stop, say)

    # ---------------------------------------------------------------- 미성년 지키는 줄
    @staticmethod
    def _words(a, turn) -> str:
        return kids.words_in(a) + "\n" + str(turn.get("text") or "")

    def _kids(self, g, name, args, turn, paid) -> str:
        words = kids.words_in(args)
        if name in MAKES or paid or g in REMOTE and not re.search(r"(?i)(^|_)(list|get|search|query|status)(_|$)", name) or g == "my_tools" or g in (x.get("id") for x in self.cfg.get("mcp_servers") or []):
            if kids.sexual_minor(words) or name in MAKES and (kids.model_text(words) or kids.sexual_minor(turn.get("text"), 80)):
                return kids.SAY
        elif name in ("pc_run", "pc_write_file", "comfy_setup", "gmail_send", "gmail_draft", "drive_upload") and kids.sexual_minor(words, 80):
            return kids.SAY
        if paid and re.search(r'(?i)"[^"]*(image|file|input|ref|url|video|element|avatar)[^"]*":', as_json(args)) and eyes.refs(self._words(args, turn), turn.get("images", [])[-6:]):      # 바깥에 올린 참고 그림: 이 대화에 붙인 사진으로 본다
            return kids.SAY
        if name == "pc_run" and self.models and self.models.child_cmd(str(args.get("command") or ""), args.get("cwd")):
            return kids.SAY_MODEL
        return ""

    def child_block(self, url, names=(), page="") -> str:
        u = urllib.parse.unquote(str(url or ""))
        path = urllib.parse.urlsplit(u).path.lower()

        def civ(x):
            return bool(re.match(r"(?i)https://(www\.)?civitai\.(com|red|green)/", x))
        ask = str(url or "") if civ(u) and "/api/download/models/" in path else str(page) if civ(str(page)) and re.search(r"/models/\d+", str(page)) else ""
        if not (ask or path.endswith(kids.find.EXTS) or civ(str(page))):
            return ""
        if kids.model_text(u, page, *names):
            return kids.SAY_MODEL
        if ask:
            try:
                if self.hand_plan("comfy_setup", {"action": "download_model", "url": ask, "_child": True}).get("child") is True:
                    return kids.SAY_MODEL
            except Exception:  # noqa — 표시를 못 읽은 것
                pass
        return ""

    def _look_new(self, stop) -> str:
        """그 사이 모델 폴더에 새로 들어온 파일을 본다(표시된 것은 그림·영상 도구가 쓰지 않는다)."""
        try:
            return self.models.mark_line(self.models.look_new(stop)) if self.models else ""
        except Exception:  # noqa
            return ""

    # ---------------------------------------------------------------- 도구마다
    def _do_pc_run(self, srv, a, turn, say):
        a.pop("summary", None)
        if self.models:
            try:
                self.models.saw()
            except Exception:  # noqa
                pass
        r = srv.call("pc_run", dict(a, _timeout=LONG_SEC), turn["stop"], say)
        if self.models and self.models.fetches(str(a.get("command") or ""), a.get("cwd")):
            line = self._look_new(turn["stop"])
            if line:
                r.setdefault("content", []).append({"type": "text", "text": line})
        return r

    def _engine_on(self, turn, say):
        why = self.eng.comfy(turn["stop"], say)
        if turn["stop"].is_set():
            raise Stopped()
        if why:
            raise RuntimeError(why)
        self._look_new(turn["stop"])

    def _loras(self, a) -> list:
        got = a.get("loras") if isinstance(a.get("loras"), list) and a["loras"] else None
        return got or [{"name": x["key"].split("/", 1)[1], "strength": x["strength"]} for x in self.slots.now()["loras"]]

    def _do_comfy_image(self, srv, a, turn, say):
        self._engine_on(turn, say)
        prompt, s, now = str(a.get("prompt") or ""), str(turn.get("text") or ""), self.slots.now()
        ci = conf.old("comfy_image")
        person = ci.is_person(prompt, a.get("subject"))
        job = self.picks.job_of(s, prompt, person)
        toon = job == "toon" or bool(self.picks._TOON.search(s + " " + prompt))
        pick = now["image_art"] if toon else now["image_person"] if person else now["image_real"]
        pick = pick or now["image_real"]
        said = self._named(a.pop("model", ""))      # 이번 한 번만 이 모델로(꽂아 둔 자리는 그대로)
        pick = said or pick
        want = image_flow.pick_ratio(s, a.get("aspect_ratio"))
        a["aspect_ratio"] = ci.ratio_for({"_say": s, "aspect_ratio": want}, prompt, person)
        pace = self.pace(s)
        if pace == "fast" and job != "toon" and not said:
            pick = self._quick() or pick
        words = [w for x in now["loras"] for w in [x.get("trigger")] if w and w.lower() not in prompt.lower()] if not a.get("loras") else []
        x = self._own(pick)
        face = self.faces.words(turn.get("cid"), prompt, s) if person and not toon and not now["loras"] and not a.get("loras") and self.cfg.get("vary_faces", True) else ""
        limb = limb_words(prompt + " " + s) if person else ""      # 손이나 발이 보이는 사람
        full = ", ".join([*words, prompt] + ([face] if face else []) + ([limb] if limb else []))

        def draw():
            if x:      # 옛 그림 도구에 틀이 없는 계열이거나 틀을 새로 가져온 모델
                return self._draw_own(x, dict(a, prompt=full), turn, say)
            call = dict(a, prompt=full, _say=s, loras=self._loras(a), _hurry={"fast": 4, "real": 8}.get(pace, 0))
            if pick:
                call["_pick"] = pick
            return srv.call("comfy_image", call, turn["stop"], say)
        r = draw()
        if limb and int(a.get("count") or 1) == 1 and self.cfg.get("limb_check", True) and not r.get("isError") and self._limbs(r, say) is False and not turn["stop"].is_set():
            say("손발을 바로잡아 다시 그리는 중")
            again = draw()
            if not again.get("isError"):
                r = again
        if not r.get("isError"):
            turn["_drew"] = x["key"] if x else str((r.get("structuredContent") or {}).get("model") or "")
        return r

    def _named(self, name) -> str:
        """가진 그림 모델의 이름 → 열쇠. 없는 이름이면 빈 글(꽂아 둔 것으로)."""
        if not name:
            return ""
        try:
            x = self.shop.pick(name)
        except Say:
            return ""
        return x["key"] if x["kind"] == "image" else ""

    def sample(self, m, turn, say) -> str:
        """이 그림 모델로 견본 한 장을 그려 표지로 건다. 잘 되면 빈 글, 아니면 까닭."""
        a = {"prompt": SAMPLE, "subject": "person", "aspect_ratio": "3:4", "model": m["id"]}
        t = dict(turn, text="", images=[], cid=0)
        r = self.run({"group": "comfy_image", "name": "comfy_image"}, a, t, say)
        turn["images"] = turn.get("images") or []
        if r["ok"] and r["media"]:
            self.shop.face(m["key"], r["media"][0], True)
            return ""
        if turn["stop"].is_set():
            raise Stopped()
        return r["summary"]

    def pace(self, said="") -> str:
        """이번 만들기의 갈래: 말씀 > 단추 > 실사."""
        for k, rx in _PACE:
            m = rx.search(str(said or ""))
            if m and not _NOPE.match(said[m.end():]):
                return k
        got = self.db.get("draw_pace")
        return got if got in ("fast", "real", "best") else "real"

    def _quick(self) -> str:
        """받아 둔 것 가운데 몇 걸음이면 그리는 모델(Z-Image Turbo). 없으면 빈 글(그림 도구가 고른다)."""
        import flows
        for x in self.shop.shelf(False):
            if x["kind"] == "image" and re.search(r"(?i)z[\W_]*image", x["key"]) and re.search(r"(?i)turbo", x["key"]):
                try:
                    if not flows.lacking(self.shop.entry(x), self.shop.have):
                        return x["key"]
                except Exception:  # noqa
                    continue
        return ""

    def _limbs(self, r, say) -> bool | None:
        """나온 사람 그림의 손발이 바른가. 보는 모델이 없거나 모르겠으면 None(그대로 둔다)."""
        n = next((i.get("name") if isinstance(i, dict) else i for i in (r.get("structuredContent") or {}).get("images") or []), "")
        p = os.path.join(self.cfg["tools"]["images_dir"], os.path.basename(str(n or "")))
        look = eyes.now
        m = look.model() if look else ""
        if not n or not m or not os.path.isfile(p):
            return None
        say("손과 발 살펴보는 중")
        try:
            with open(p, "rb") as f:
                b = base64.b64encode(f.read()).decode()
            o = self.eng.ollama("/api/chat", "POST", {"model": m, "stream": False, "think": False, "messages": [{"role": "user", "content": LOOK_LIMBS, "images": [b]}],
                                                      "options": {"temperature": 0, "num_predict": 120, "num_ctx": int(self.cfg["num_ctx"]) if m == self.slots.now()["brain"] else 8192}, "keep_alive": self.cfg.get("keep_alive", -1)}, 120)
            t = json.loads(re.search(r"(?s)\{.*\}", str((o.get("message") or {}).get("content") or "")).group(0))
            return not (t.get("hands") is False or t.get("feet") is False or t.get("legs") is False)
        except Exception:  # noqa — 못 봤으면 모르는 것
            return None

    def _own(self, key):
        """이 모델은 새 집의 틀로 그리나. 아니면 None(옛 도구가 그대로 그린다)."""
        if not key:
            return None
        x = next((y for y in self.shop.shelf(False) if y["key"] == key), None)
        return x if x and not self.shop.old_way(x) else None

    def _draw_own(self, x, a, turn, say) -> dict:
        import draw
        import flows
        try:
            wf, e = self.shop.flow_of(x), self.shop.entry(x)
            video, img = x["kind"] == "video", ""
            if flows.I in as_json(wf):
                p = self._first_image(a.get("image"), turn)
                if p and eyes.refs(self._words(a, turn), [p]):
                    raise draw.Halt("no", kids.SAY)
                if not p:
                    return {"isError": True, "content": [{"type": "text", "text": "이 모델은 첫 그림이 있어야 한다. comfy_image 로 한 장 그린 뒤 다시 부른다(그 그림이 첫 그림이 된다)."}]}
                img = self.shop.runner.upload(p)
            base = 512 if e["family"] == "SD 1.5" else 1024
            rw, rh = (int(v) for v in re.fullmatch(r"(\d+)\s*[:x/]\s*(\d+)", str(a.get("aspect_ratio") or a.get("ratio") or ("16:9" if video else "1:1"))).groups())
            area = 832 * 480 if video else base * base
            w = max(256, round((area * rw / rh) ** 0.5 / 32) * 32)
            size, fps, step = (w, max(256, round(area / w / 32) * 32)), {"LTX": 25, "Hunyuan 영상": 24, "Mochi": 24}.get(e["family"], 24 if e["sub"] == "5b" else 16), {"LTX": 8, "Mochi": 6}.get(e["family"], 4)
            length = max(1, round(float(a.get("seconds") or 5) * fps / step)) * step + 1 if video else None
            loras, out = [(l["name"], float(l.get("strength") or 0.8)) for l in self._loras(a)] if not video or a.get("loras") else [], []
            for _ in range(1 if video else max(1, min(4, int(a.get("count") or 1)))):
                out += self.shop.runner.run(flows.fill(wf, str(a.get("prompt") or ""), seed=secrets.randbelow(1 << 48), image=img, size=size, length=length, loras=loras), turn["stop"], say)
        except flows.Need as err:
            return {"isError": True, "content": [{"type": "text", "text": str(err)}]}
        except draw.Halt as err:
            if err.code == "stop":
                raise Stopped() from None
            return {"isError": True, "content": [{"type": "text", "text": err.say}]}
        except (AttributeError, ValueError):
            return {"isError": True, "content": [{"type": "text", "text": "비율은 16:9 꼴로, 길이는 초로 적는다."}]}
        names = [os.path.basename(p) for p in out]
        return {"content": [{"type": "text", "text": f"「{x['name']}」 로 {'영상' if video else '그림'} {len(out)}개를 만들었다: " + ", ".join(names)}],
                "structuredContent": {"summary": f"{x['name']} · {len(out)}개", ("videos" if video else "images"): [{"name": n} for n in names]}}

    def _first_image(self, name, turn) -> str:
        n = os.path.basename(str(name or "").strip())
        if n.lower() == "none":
            return ""
        t = self.cfg["tools"]
        if n and n.lower() != "last":
            f = self.files.get(n)
            for p in ([f["path"]] if f else []) + [str(name)] + [os.path.join(d, n) for d in (t["images_dir"], self.cfg["attach_dir"], self.cfg["media_edit"]["out_dir"])]:
                if os.path.isfile(p) and kind_of(p) == "image":
                    return p
        return next((p for p in reversed(turn["images"]) if os.path.isfile(p)), "")

    def _near(self, path, *roots) -> str:
        """그림 도구가 읽는 폴더 밖의 사진은 붙인 파일 폴더로 베껴 준다."""
        r = os.path.realpath(path)
        if any(r.startswith(os.path.realpath(d) + os.sep) for d in roots):
            return r
        q = os.path.join(self.cfg["attach_dir"], "first_" + secrets.token_hex(6) + os.path.splitext(r)[1].lower())
        shutil.copyfile(r, q)
        return os.path.realpath(q)

    def _do_comfy_video(self, srv, a, turn, say):
        self._engine_on(turn, say)
        self.eng.make_room(turn["stop"], say)
        try:
            return self._film(srv, a, turn, say)
        finally:      # 다 쓴 영상 모델을 내려 두뇌와 보는 눈에게 자리를 돌려준다
            self.eng.comfy_free()

    def _film(self, srv, a, turn, say):
        t, s, now, stop = self.cfg["tools"], str(turn.get("text") or ""), self.slots.now(), turn["stop"]
        if a.get("video"):
            v = os.path.basename(str(a["video"]))
            f = self.files.get(v)
            v = os.path.basename(f["path"]) if f else v
            if eyes.refs(self._words(a, turn), [os.path.join(t["videos_dir"], v)]):
                return {"isError": True, "content": [{"type": "text", "text": kids.SAY}]}
            if v.lower() == "last":
                v = max((n for n in os.listdir(t["videos_dir"]) if n.startswith("cv_")), key=lambda n: os.path.getmtime(os.path.join(t["videos_dir"], n)), default="")
            return srv.call("comfy_video", {"prompt": str(a.get("prompt") or ""), "video": v}, stop, say)
        x = self._own(now["video"])
        if x:
            return self._draw_own(x, a, turn, say)
        img = self._first_image(a.get("image"), turn)
        if eyes.refs(self._words(a, turn), [img]):
            return {"isError": True, "content": [{"type": "text", "text": kids.SAY}]}
        img = self._near(img, t["images_dir"], self.cfg["attach_dir"], self.cfg["media_edit"]["out_dir"]) if img else ""
        pick = {"_pick": now["video"]} if now["video"] else {}
        plan = srv.call("comfy_video", {"_plan": True, "_text": s, "_image": bool(img), "_image_wh": image_size(img) if img else [0, 0], "_video": False, "aspect_ratio": a.get("aspect_ratio"), "seconds": a.get("seconds"),
                                        "quality": a.get("quality"), "finish": a.get("finish") is True, **pick}, stop, say)
        p = plan.get("structuredContent") or {}
        if plan.get("isError") or not p.get("jobs"):
            return plan
        if p.get("need_image"):
            return {"isError": True, "content": [{"type": "text", "text": "이 영상 모델은 첫 그림이 있어야 합니다. comfy_image 로 한 장 그린 뒤 다시 부르세요(그 그림이 첫 그림이 됩니다)."}]}
        lack = [x for x in p.get("missing") or [] if x != "finish"]
        if lack:
            return {"isError": True, "content": [{"type": "text", "text": f"영상 모델이 아직 없습니다. comfy_setup(action=download_video_models, sets={lack[0]}) 로 받은 뒤 다시 부르세요."}]}
        out, text = None, list(p.get("notes") or [])
        for j in p["jobs"]:
            r = srv.call("comfy_video", {"mode": j["mode"], "ratio": j["ratio"], "seconds": j["seconds"], "prompt": str(a.get("prompt") or s), "_image": img, "finish": bool(p.get("finish")), "_full": self.pace(s) == "best", "loras": self._loras(a) if a.get("loras") else [], **pick}, stop, say)
            if r.get("isError"):
                return r
            text.append(text_of(r))
            if out:
                out["structuredContent"]["videos"] += (r.get("structuredContent") or {}).get("videos") or []
            else:
                out = r
        out["content"] = [{"type": "text", "text": "\n".join(text)}]
        return out

    def _do_comfy_edit(self, srv, a, turn, say):
        self._engine_on(turn, say)
        img = self._first_image(a.pop("image", ""), turn)
        if not img:
            return {"isError": True, "content": [{"type": "text", "text": "고칠 사진이 이 대화에 없습니다."}]}
        if eyes.refs(self._words(a, turn), [img]):
            return {"isError": True, "content": [{"type": "text", "text": kids.SAY}]}
        got = edit_flow.find(self.shop, self.slots.now()["image_real"] or "")
        if got:
            return self._edit_own(got, img, a, turn, say)
        prep = conf.old("auto_prep")
        r = prep.ensure_edit_workflow(self.cfg["tools"], self.log)
        if not r["ok"]:
            return {"isError": True, "content": [{"type": "text", "text": prep.edit_fail_text(r["tried"])}]}
        a.pop("summary", None)
        return srv.call("comfy_edit", dict(a, _image=self._near(img, self.cfg["attach_dir"])), turn["stop"], say)

    def _edit_own(self, got, img, a, turn, say) -> dict:
        """받아 둔 고치기 모델로. 말씀하신 것만 바뀌고 나머지는 그대로 남는다."""
        import draw
        import flows
        x, row = got
        try:
            wf = edit_flow.build(self.shop, x, row, [self.shop.runner.upload(img)], edit_flow.words(a.get("prompt")), image_size(img), hurry={"fast": 4, "real": 8}.get(self.pace(turn.get("text")), 0))
            out = self.shop.runner.run(wf, turn["stop"], lambda t: say(t.replace("그리는 중", "고치는 중")))
        except flows.Need as e:
            return {"isError": True, "content": [{"type": "text", "text": str(e)}]}
        except draw.Halt as e:
            if e.code == "stop":
                raise Stopped() from None
            return {"isError": True, "content": [{"type": "text", "text": e.say}]}
        n = [os.path.basename(p) for p in out]
        return {"content": [{"type": "text", "text": f"「{x['name']}」 로 사진을 고쳤다: " + ", ".join(n)}], "structuredContent": {"summary": "고친 그림 1장", "images": [{"name": i} for i in n]}}

    def _do_comfy_setup(self, srv, a, turn, say):
        a.pop("summary", None)
        return srv.call("comfy_setup", a, turn["stop"], say)

    def _do_model_find(self, srv, a, turn, say):
        if a.get("pick") and not a.get("query"):
            return {"isError": True, "content": [{"type": "text", "text": "받기는 store_get 에 표의 주소를 넣어 부르세요."}]}
        a.pop("pick", None)
        return srv.call("model_find", a, turn["stop"], say)

    def _do_brain_model(self, srv, a, turn, say):
        act = str(a.get("action") or "status")
        if act in ("list", "status"):
            r = srv.call("brain_model", a, turn["stop"], say)
            r["content"] = [{"type": "text", "text": f"지금 두뇌: {self.slots.now()['brain']}\n" + "\n".join(f"- {b['name']} ({b['size'] / 1024 ** 3:.1f}GB)" for b in self.eng.brains())}]
            return r
        if act == "switch_back":
            old = next((x["brain"] for x in reversed(self.db.getj("slots_back", []) or []) if x.get("brain") and x["brain"] != self.slots.now()["brain"]), "")
            ok, line = self.shop.use(old)[:2] if old else (False, "되돌릴 옛 두뇌가 없습니다")
        else:
            have = next((b["name"] for b in self.eng.brains() if b["name"].lower() == str(a.get("model") or "").lower()), "")
            if have:
                ok, line = self.shop.use(have)[:2]
            else:
                m = conf.old("model_ops").norm_model(a.get("model"))
                ref = m[6:].split(":") if m.startswith("hf.co/") else None
                j = (self.shop.get("hf", ref[0], next(iter(ref[1:]), "") if ref[1:] and ref[1].lower().endswith(".gguf") else "", True, "brain") if ref else self.shop.get("ollama", m, "", True))["job"]
                ok, line = True, f"「{j['name']}」 받기를 시작했습니다(받기 {j['id']}번). 다 받으면 시험해 보고 저절로 갈아 끼웁니다"
        return {"isError": not ok, "content": [{"type": "text", "text": line}]}

    def _do_comfy_install(self, srv, a, turn, say):
        r = self.eng.install(a, turn["stop"], say)
        self.box.reargs()
        return {"isError": not r["ok"], "content": [{"type": "text", "text": r["text"]}], "structuredContent": r["sc"]}

    def _do_brain_compare(self, srv, a, turn, say):
        """같은 물음 셋을 두 두뇌에게 물어 답과 걸린 시간을 나란히."""
        new, now = str(a.get("model") or ""), self.slots.now()["brain"]
        if a.get("kind") in ("image", "video"):
            return {"isError": True, "content": [{"type": "text", "text": "그림·영상 모델은 shelf_use 로 끼운 뒤 같은 설명으로 한 장씩 뽑아 견주세요."}]}
        if not any(b["name"] == new for b in self.eng.brains()):
            return {"isError": True, "content": [{"type": "text", "text": "먼저 store_get 으로 받아야 견줄 수 있습니다."}]}
        out = []
        for q in ("서울에서 부산까지 기차로 갈 때 챙길 것 세 가지를 짧게 적어 주세요.", "17 × 23 은 얼마인가요? 숫자만 적어 주세요.", "비 오는 저녁 골목을 두 문장으로 그려 주세요."):
            for m in (now, new):
                if turn["stop"].is_set():
                    raise Stopped()
                say(f"{m} 에게 묻는 중")
                t0 = time.time()
                r = self.eng.ollama("/api/chat", "POST", {"model": m, "stream": False, "messages": [{"role": "user", "content": q}], "options": {"num_predict": 300, "num_ctx": int(self.cfg["num_ctx"])}}, 1800)
                out.append(f"[{m}] {q}\n{(r.get('message') or {}).get('content', '').strip()[:600]}\n({time.time() - t0:.0f}초)")
        return {"content": [{"type": "text", "text": "\n\n".join(out)}], "structuredContent": {"summary": "두 두뇌를 나란히 재 봄"}}

    def _do_memory_find(self, srv, a, turn, say):
        return srv.call("memory_find", dict(a, here=turn["cid"], before=turn.get("mid")), turn["stop"], say)

    # ---------------------------------------------------------------- 결과의 그림·영상·소리
    def _media(self, g, name, text, sc, t0, words="") -> list:
        t, paths, out = self.cfg["tools"], [], []
        for d, key in ((t["images_dir"], "images"), (t["videos_dir"], "videos"), (self.cfg["connectors"]["elevenlabs"]["audio_dir"], "files")):
            for x in sc.get(key) or [] if isinstance(sc.get(key), list) else []:
                n = x.get("name") if isinstance(x, dict) else x
                if isinstance(n, str) and n:
                    paths.append(os.path.join(d, os.path.basename(n)))
        if sc.get("output_name"):
            paths.append(os.path.join(str(sc.get("output_dir") or self.cfg["media_edit"]["out_dir"]), os.path.basename(str(sc["output_name"]))))
        if isinstance(sc.get("path"), str):
            paths.append(sc["path"])
        if g in ("pc_hands", "my_tools", "google") or g in (x.get("id") for x in self.cfg.get("mcp_servers") or []):      # 이번에 새로 생긴 파일만
            for m in _PATH.finditer(text):
                try:
                    if os.path.getmtime(m.group(0)) >= t0 - 2:
                        paths.append(m.group(0))
                except OSError:
                    continue
        paths = [p for p in dict.fromkeys(paths) if os.path.isfile(p) and kind_of(p) != "file"][:24]
        for p in paths:      # 화면과 장부에 오르기 전에 본다
            no = eyes.output(p, words) if kind_of(p) != "audio" else ""
            if no:
                for q in paths if g != "pc_hands" else ():
                    eyes.wipe(self.cfg, q, t0)
                raise Shut(no)
        out += [self.files.add(p) for p in paths]
        if g in REMOTE and not re.search(r"(?i)list|config|options|template", name):
            for u in dict.fromkeys(m.group(0) for m in _URL.finditer(text.replace("\\/", "/"))):
                if len(out) < 12:
                    out.append(self._bring(u, words))
        return out


    def _bring(self, u, words="") -> dict:
        """바깥 서비스가 만든 그림·영상은 이 집 폴더로 가져와 건다(주소가 만료돼도 남는다). 못 가져오면 주소만."""
        name = re.sub(r"[^\w.\-]", "_", os.path.basename(urllib.parse.urlsplit(u).path))[-80:]
        d = os.path.join(self.cfg["attach_dir"], "바깥")
        p = os.path.join(d, secrets.token_hex(4) + "_" + name)
        try:
            os.makedirs(d, exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "chaseonu-house"}), timeout=60) as r, open(p, "xb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            no = eyes.output(p, words) if kind_of(p) in ("image", "video") else ""
            if no:
                os.remove(p)
                raise Shut(no)
            return self.files.add(p, name)
        except (OSError, ValueError):
            if os.path.isfile(p):
                os.remove(p)
            return {"url": u, "kind": kind_of(u), "name": name, "path": ""}


def mime(path) -> str:
    return {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".webp": "image/webp", ".avif": "image/avif", ".png": "image/png", ".jpg": "image/jpeg", ".mp4": "video/mp4", ".webm": "video/webm", ".woff2": "font/woff2", ".json": "application/json", ".md": "text/plain; charset=utf-8"}.get(
        os.path.splitext(path)[1].lower()) or mimetypes.guess_type(path)[0] or "application/octet-stream"


def as_json(o) -> str:
    return json.dumps(o, ensure_ascii=False)
