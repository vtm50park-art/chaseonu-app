# -*- coding: utf-8 -*-
"""사이트 — 허깅페이스·씨비타이에 묻기: 찾기 · 자세히 · 주소 읽기 · 무엇을 받을지 정하기 · 받기 전에 미리 보기 · 같은 파일을 다른 곳에서 찾기.

내려받기 본체는 mcp/model_fetch.py, 파일 고르기·미성년 거르기는 mcp/model_find.py · child_mark.py, 파일 속 읽기는 lora_info.py · model_slot.py 를 그대로 쓴다.
사람 손이 필요한지(로그인 · 동의 · 열쇠 · 디스크)는 받기 전에 먼저 본다. 열쇠는 그 사이트 주소에만 보낸다.
"""
from __future__ import annotations

import base64
import http.client
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import conf
import heads
import kids

mf, find, li, mark, ms = conf.old("model_fetch"), conf.old("model_find"), conf.old("lora_info"), conf.old("child_mark"), conf.old("model_slot")
GB = 1024 ** 3
DIR = {"image": "checkpoints", "video": "diffusion_models", "lora": "loras", "vae": "vae", "text_encoder": "text_encoders", "upscale": "upscale_models", "controlnet": "controlnet", "embedding": "embeddings"}
KIND_OF_DIR = {"checkpoints": "image", "diffusion_models": "image", "unet": "image", "loras": "lora", "vae": "vae", "text_encoders": "text_encoder", "clip": "text_encoder", "upscale_models": "upscale", "controlnet": "controlnet", "embeddings": "embedding"}
CIVITAI = {"image": ["Checkpoint"], "video": ["Checkpoint"], "lora": ["LORA", "LoCon", "DoRA"], "vae": ["VAE"], "upscale": ["Upscaler"], "controlnet": ["Controlnet"], "embedding": ["TextualInversion"], "workflow": ["Workflows"]}
KIND_OF_CIVITAI = {t.lower(): k for k, ts in CIVITAI.items() if k != "video" for t in ts}
QUANT = re.compile(r"(?i)(?<![a-z0-9])(ud-)?(iq\d\w*|q\d\w*|bf16|f16|f32|fp16|mxfp4\w*)(?=[.\-_]|$)")
NOT_BODY = re.compile(r"(?i)mmproj|imatrix|(^|/)mtp[/-]|draft|(?<![a-z])(patch|lora|adapter|vocab)(?![a-z])")
class Say(Exception):
    """하지 못한 까닭 한 줄(본부장님과 두뇌에게 그대로 보인다)."""


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def pc_memory(cfg) -> int:
    """켤 때 잰 이 PC 메모리. 그래픽 몫을 따로 떼어 둔 통합 메모리 PC 는 store.memory_gb 에 전체 크기를 적으면 그 값을 쓴다."""
    g = float((cfg.get("store") or {}).get("memory_gb") or 0)
    return int(g * GB) if g else conf.old("brain_find").total_memory()


class _SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        n = super().redirect_request(req, fp, code, msg, headers, newurl)
        if n is not None and urllib.parse.urlsplit(newurl).netloc.lower() != urllib.parse.urlsplit(req.full_url).netloc.lower():
            n.headers.pop("Authorization", None)      # 다른 주소로 넘어가면 열쇠를 뺀다
        return n


class Blocked(Exception):
    pass


class _Ctx:
    def __init__(self, tell):
        self.cancelled, self.pause, self.tell = threading.Event(), False, tell

    speed = None

    def progress(self, n, total=None, message="", speed=None, eta=None, **_k):
        self.speed = speed
        self.tell(n, total, message, speed, eta)


class _Fetch(mf.ModelFetch):
    """멈춤(pause)이면 받던 조각을 지우지 않고 그대로 둔다."""

    slow_at = last_cut = 0.0

    def _cancel_check(self):
        sp, t = getattr(self.ctx, "speed", None), time.time()
        if sp is None or sp > 60_000 or t - self.t0 < 30:
            self.slow_at = t
        elif t - self.slow_at > 45 and t - self.last_cut > 180:      # 아주 느려졌으면 끊고 새로 잇는다(처음 주소부터라 만료된 주소도 새것이 된다)
            self.last_cut = self.slow_at = t
            raise mf._Retry("slow", wait=0, count=False)
        if self.ctx.cancelled.is_set() and self.ctx.pause:
            raise mf.FetchStop("paused", "멈춤")
        super()._cancel_check()

    def drop(self, target):
        if not self.ctx.pause:
            super().drop(target)


class Sites:
    def __init__(self, cfg, db, eng, slots, emit, log, mask):
        self.cfg, self.db, self.eng, self.slots, self.emit, self.log, self.mask = cfg, db, eng, slots, emit, log, mask
        s = cfg["store"]
        self.base = {"hf": s["hf_base"].rstrip("/"), "civitai": s["civitai_base"].rstrip("/")}
        self.http_ok = [str(x).rstrip("/").lower() for x in s.get("allow_http") or []]
        self.memory = pc_memory(cfg)
        self.gate_, self.lock = threading.Semaphore(max(1, int(s.get("parallel") or 4))), threading.RLock()
        self.eng.memory = self.memory
        self.closing, self.placed = False, lambda p: None      # placed: 표시를 확인하고 받은 파일이라고 미성년 거르개 장부에 알림
        self.live = {}      # 작업 번호 → 화면에 보일 지금 모습 + ctx
        find.FIT_CAP = max(find.FIT_CAP, int(self.memory * 0.45))      # 「같은 모델의 여러 크기」 가운데 고를 때 이 PC 에 맞춘 상한(이 프로세스 안에서만)

    # ---------------------------------------------------------------- 자리들
    @property
    def models(self) -> str:
        return os.path.join(self.cfg["tools"]["comfy_dir"], "models")

    def fits(self, size, kind) -> tuple:
        """(좋음·빠듯·큼, 까닭). 크다고 막지 않는다."""
        if not size:
            return "", "크기는 사이트에 적혀 있지 않습니다"
        m, n = self.memory or 1, size * (1.12 if kind == "brain" else 1.0)
        free = mf.free_bytes(self.cfg["data_dir"] if kind == "brain" else self.models)
        disk = f" · 디스크 {mf.gb(size + 2 * GB - free)} 모자람" if size + 2 * GB > free else ""
        pc = f"이 PC 메모리 {m / GB:.0f}GB"
        if n <= m * 0.45:
            return ("좋음" if not disk else "빠듯"), f"{pc} 에 넉넉합니다{disk}"
        if n <= m * 0.8:
            return "빠듯", f"{pc} 의 {n / m * 100:.0f}% 를 씁니다. 다른 모델과 함께 켜면 느려질 수 있습니다{disk}"
        return "큼", f"{pc} 보다 크거나 거의 다 씁니다. 받을 수는 있지만 안 켜지거나 아주 느릴 수 있습니다{disk}"

    # ---------------------------------------------------------------- 열쇠
    def keys(self) -> dict:
        try:
            with open(self.cfg["keys_file"], encoding="utf-8") as f:
                o = json.load(f)
            return {k: str(o.get(k) or "") for k in ("hf", "civitai")}
        except (OSError, ValueError):
            return {"hf": "", "civitai": ""}

    def put_keys(self, new: dict):
        oa = conf.old("oauth_remote")
        ks = self.keys()
        for k in ("hf", "civitai"):
            if k in new:
                v = str(new[k] or "").strip()
                if v and (len(v) > 400 or re.search(r"\s", v)):
                    raise Say("열쇠 모양이 맞지 않습니다")
                ks[k] = v
        oa.TokenStore(self.cfg["data_dir"]).save("model_keys", ks)
        self.mask.refresh()
        self.wake.set()

    def have_keys(self) -> dict:
        return {k: bool(v) for k, v in self.keys().items()}

    def _site_of_host(self, u) -> str:
        org = f"{u.scheme}://{u.netloc}".lower()
        if org == self.base["hf"].lower():
            return "hf"
        if org == self.base["civitai"].lower() or org in ("https://civitai.com", "https://www.civitai.com", "https://civitai.red", "https://civitai.green"):
            return "civitai"
        return ""

    def _headers(self, src, u) -> tuple:
        """열쇠는 그 사이트의 주소로 바로 갈 때만. 넘겨받은 다른 주소(CDN 등)에는 보내지 않는다."""
        k = self.keys().get(self._site_of_host(u)) if self._site_of_host(u) else ""
        return ({"Authorization": "Bearer " + k}, True) if k else ({}, False)

    # ---------------------------------------------------------------- 사이트에 묻기
    def api(self, site, path, timeout=30) -> tuple:
        """(객체, 응답 머리글). 못 받으면 Say(까닭)."""
        url = path if path.startswith("http") else self.base[site] + path
        u = urllib.parse.urlsplit(url)
        if self._site_of_host(u) != site:
            raise Say("다른 곳의 주소입니다. 허깅페이스나 씨비타이 주소를 넣으면 됩니다")
        op, lab = urllib.request.build_opener(_SameHost), find.SITE_LABEL[site]
        for i in range(3):
            try:
                with op.open(urllib.request.Request(url, headers=dict({"User-Agent": "chaseonu-house", "Accept": "application/json"}, **self._headers(None, u)[0])), timeout=timeout) as r:
                    return json.loads(r.read(64 << 20).decode("utf-8")), r.headers
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and i < 2:
                    time.sleep(1.5 * (i + 1))
                    continue
                raise Say({401: f"{lab} 에서 멈췄습니다. 화면의 「열쇠」 에 그 사이트 열쇠를 넣으면 됩니다", 403: f"{lab} 에서 멈췄습니다. 모델 페이지에서 동의 단추를 누르고 열쇠를 넣으면 됩니다", 404: f"{lab} 에 그 이름이 없습니다. 주소를 붙여 넣으면 바로 찾습니다", 429: f"{lab} 가 잠시 쉬라고 합니다. 1분 뒤에 다시 누르면 됩니다"}
                          .get(e.code, f"{lab} 에서 멈췄습니다(상태 {e.code}). 잠시 뒤 다시 누르면 됩니다")) from None
            except (OSError, ValueError, http.client.HTTPException) as e:
                if i == 2:
                    raise Say(f"{lab} 에 이어지다 멈췄습니다({type(e).__name__}). 인터넷을 보신 뒤 다시 누르면 됩니다") from None
                time.sleep(1.0)
        raise Say(lab + " 에서 멈췄습니다. 잠시 뒤 다시 누르면 됩니다")

    def search(self, site="all", q="", kind="", sort="", cursor="") -> dict:
        if kids.model_text(q):
            return {"items": [], "cursor": ""}
        try:
            cur = json.loads(base64.urlsafe_b64decode(cursor.encode())) if cursor else {}
        except (ValueError, TypeError):
            cur = {}
        q = find.clean_query(q) if q else ""
        sites = [s for s in ("hf", "civitai") if site in ("", "all", s) and (not cursor or cur.get(s)) and not (s == "civitai" and kind in ("brain", "text_encoder"))]
        got, notes = {}, []

        def one(s):
            try:
                got[s] = (self._find_hf if s == "hf" else self._find_civitai)(q, kind, sort, cur.get(s) or "")
            except Say as e:
                notes.append(str(e))
        ts = [threading.Thread(target=one, args=(s,)) for s in sites]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        rows = [got[s][0] for s in sites if s in got]
        items = [x for i in range(max(map(len, rows), default=0)) for r in rows for x in r[i:i + 1]]
        have = self._have_refs()
        for x in items:
            x["have"] = (x["site"] + ":" + x["ref"].split("@")[0]).lower() in have
        nxt = {s: got[s][1] for s in got if got[s][1]}
        return {"items": items, "cursor": base64.urlsafe_b64encode(json.dumps(nxt).encode()).decode() if nxt else "", **({"note": " · ".join(notes)} if notes else {})}

    def _have_refs(self) -> set:
        out = {(m.get("site", "") + ":" + str(m.get("ref") or "").split("@")[0]).lower() for m in (json.loads(r["meta"]) for r in self.db.q("SELECT meta FROM shelf"))}
        for b in self.eng.brains():
            if b["name"].startswith("hf.co/"):
                out.add("hf:" + b["name"][6:].split(":")[0].lower())
        return out

    def _find_hf(self, q, kind, sort, cur) -> tuple:
        f = {"brain": [("filter", "gguf")], "lora": [("filter", "lora")], "image": [("pipeline_tag", "text-to-image")], "video": [("filter", "image-to-video")]}.get(kind, [])
        word = {"vae": "vae", "upscale": "upscaler", "controlnet": "controlnet", "text_encoder": "text encoder", "workflow": "comfyui workflow", "embedding": "embedding"}.get(kind, "")
        by = {"new": "lastModified", "likes": "likes", "trend": "trendingScore", "downloads": "downloads"}.get(sort, "downloads" if q or kind else "trendingScore")
        path = cur or "/api/models?" + urllib.parse.urlencode([("search", (q + " " + word).strip()), ("limit", "30"), ("sort", by), ("direction", "-1"), ("full", "true"), ("cardData", "true"), *f])
        lst, hd = self.api("hf", path)
        out = []
        for o in lst if isinstance(lst, list) else []:
            rid = str(o.get("id") or o.get("modelId") or "")
            tags = find._tags(o)
            if not re.fullmatch(r"[\w.\-]+/[\w.\-]+", rid) or o.get("private") is True or kids.model_text(rid, *tags):
                continue
            k = self._hf_kind(o, kind)
            if kind and k != kind and kind in ("brain", "lora", "image", "video"):
                continue
            card = o.get("cardData") if isinstance(o.get("cardData"), dict) else {}
            base = next((t.split(":")[-1] for t in tags if t.startswith("base_model:")), "")
            out.append({"site": "hf", "ref": rid, "name": rid.split("/")[1], "by": rid.split("/")[0], "kind": k, "base": ("" if k == "brain" else li.family_of_text(base.split("/")[-1]) or li.family_of_text(rid.split("/")[1])) or base.split("/")[-1][:40],
                        "size": None, "downloads": _int(o.get("downloads")) or 0, "likes": _int(o.get("likes")) or 0,
                        "thumb": card.get("thumbnail") if str(card.get("thumbnail") or "").startswith("https://") else f"https://cdn-thumbnails.huggingface.co/social-thumbnails/models/{rid}.png",
                        "licence": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""), "url": f"{self.base['hf']}/{rid}", "gated": o.get("gated") not in (None, False, "false", "")})
        m = re.search(r"<([^>]+)>;\s*rel=\"next\"", hd.get("Link") or "")
        return out, m.group(1) if m else ""

    @staticmethod
    def _hf_kind(o, want="") -> str:
        rid, tags, pipe = str(o.get("id") or ""), find._tags(o), str(o.get("pipeline_tag") or "")
        name = rid.split("/")[-1]
        for k, rx in (("controlnet", r"(?i)control[\W_]*net"), ("upscale", r"(?i)upscal|esrgan|(?<![a-z])[24]x(?![a-z])|seedvr"), ("vae", r"(?i)(?<![a-z])vae(?![a-z])"), ("text_encoder", r"(?i)text[\W_]*encoder|t5[\W_]*xxl")):
            if re.search(rx, name) and not pipe.startswith("text-gen"):
                return k
        got = find.hf_kind(o)
        if "gguf" in tags and (not got or pipe in ("text-generation", "image-text-to-text")):
            return "brain"
        return got or (want if want not in ("brain", "image", "video", "lora") else "") or "other"

    def _find_civitai(self, q, kind, sort, cur) -> tuple:
        p = [("limit", "30")] + [("types", t) for t in CIVITAI.get(kind, [])] + ([("query", q)] if q else []) + ([("cursor", cur)] if cur else [])
        p.append(("sort", {"new": "Newest", "likes": "Highest Rated"}.get(sort, "Most Downloaded")))
        if self.cfg["tools"].get("civitai_nsfw"):
            p.append(("nsfw", str(self.cfg["tools"]["civitai_nsfw"])))
        o, _h = self.api("civitai", "/api/v1/models?" + urllib.parse.urlencode(p))
        out = []
        for it in o.get("items") or []:
            r = self._civitai_row(it)
            if r and (kind != "video" or r["kind"] == "video") and (kind != "image" or r["kind"] == "image"):
                out.append(r)
        return out, find.next_page(o)

    def _civitai_bad(self, it) -> bool:
        """사이트의 표시 · 이름 · 태그는 도구 모듈과 같은 낱말로, 설명과 예시 그림 글은 성적으로 다루는 것만."""
        vs = [v for v in it.get("modelVersions") or [] if isinstance(v, dict)]
        if find.minor(it) or kids.model_text(it.get("name"), *(it.get("tags") or []), *(v.get("name") for v in vs), *(w for v in vs for w in v.get("trainedWords") or [])):
            return True
        said = [re.sub(r"<[^>]+>", " ", str(o.get("description") or "")) for o in (it, *vs)]
        return any(kids.sexual_minor(t, 80) for t in said) or any(kids.sexual_minor(self._pic_text(i)) for v in vs for i in v.get("images") or [])

    @staticmethod
    def _pic_text(i) -> str:
        m = i.get("meta") if isinstance(i, dict) else None
        return str((m or {}).get("prompt") or "") if isinstance(m, dict) else ""

    def _pics(self, v) -> list:
        """보일 예시 그림(표시가 있거나 그림 글에 그런 말이 든 것은 뺀다)."""
        return [i for i in v.get("images") or [] if isinstance(i, dict) and i.get("url") and not i.get("minor") and not kids.model_text(self._pic_text(i)) and not kids.sexual_minor(self._pic_text(i))]

    def _civitai_row(self, it):
        if not isinstance(it, dict) or self._civitai_bad(it):
            return None
        vs = [v for v in it.get("modelVersions") or [] if isinstance(v, dict) and v.get("files")]
        if not vs:
            return None
        v, st = vs[0], it.get("stats") or {}
        k, raw = KIND_OF_CIVITAI.get(str(it.get("type") or "").lower(), "other"), str(v.get("baseModel") or "")
        if k == "image" and (li.family_of_text(raw) in find.VIDEO_FAMS or find.VIDEO_RX.search(raw)):
            k = "video"
        f = find._civitai_file(v) or (v["files"][0] if v["files"] else {})
        lic = it.get("allowCommercialUse")
        return {"site": "civitai", "ref": str(it.get("id")), "name": find._name(it.get("name"), 90), "by": str((it.get("creator") or {}).get("username") or ""), "kind": k, "base": raw, "size": _int((f.get("sizeKB") or 0) * 1024),
                "downloads": _int(st.get("downloadCount")) or 0, "likes": _int(st.get("thumbsUpCount")) or 0, "thumb": next((i["url"] for i in self._pics(v) if i.get("type") != "video"), ""),
                "licence": ("상업 " + (", ".join(lic) if isinstance(lic, list) else str(lic))) if lic else "", "url": f"{self.base['civitai']}/models/{it.get('id')}", "gated": False}

    # ---------------------------------------------------------------- 하나 자세히
    def item(self, site, ref) -> dict:
        site, ref, file = self.parse(site, ref)
        if kids.model_text(ref, file):
            raise Say(kids.SAY)
        if site not in ("hf", "civitai"):
            raise Say("그 주소는 「받기」 를 누르면 됩니다")
        x = self._item_civitai(ref) if site == "civitai" else self._item_hf(ref)
        try:      # 안 고르셨을 때 받을 파일
            sp = self._spec_civitai(ref, file, x) if site == "civitai" else self._spec_hf(ref, file, "", x)
            for f in x["files"]:
                f["pick"] = f["file"] == sp.get("pick")
        except Say:
            pass
        x["have"] = (site + ":" + ref.split("@")[0]).lower() in self._have_refs()
        return {k: v for k, v in x.items() if not k.startswith("_")}

    def check(self, site, ref, file="") -> dict:
        """받기 전에 먼저 보기: 사람 손이 필요한 일이 있으면 하나만 알려 준다."""
        spec = self.plan(site, ref, file)
        need = self.gate(spec)
        return {"ok": not need, "need": need, "name": spec["name"], "size": spec["size"], "kind": spec["kind"], "family": spec.get("family") or "", "folder": (spec.get("files") or [{}])[0].get("folder") or ""}

    def _item_hf(self, ref) -> dict:
        rid, _, rev = ref.partition("@")
        o, _h = self.api("hf", f"/api/models/{rid}" + (f"/revision/{urllib.parse.quote(rev, safe='')}" if rev else "") + "?blobs=true")
        tags = find._tags(o)
        if kids.model_text(rid, *tags):
            raise Say(kids.SAY_MODEL)
        kind = self._hf_kind(o)
        card = o.get("cardData") if isinstance(o.get("cardData"), dict) else {}
        rows, shards = [], {}
        for s in o.get("siblings") or []:
            p = str(s.get("rfilename") or "")
            if not (p.lower().endswith(find.EXTS) or kind == "other" and p.lower().endswith(".json") and "workflow" in p.lower()) or kids.model_text(p):
                continue
            lfs = s.get("lfs") if isinstance(s.get("lfs"), dict) else {}
            r = {"path": p, "size": _int(s.get("size")) or _int(lfs.get("size")), "sha": str(lfs.get("sha256") or lfs.get("oid") or "").lower()}
            m = find.SHARD_RX.search(p)
            if m:
                shards.setdefault(p[:m.start()], []).append(r)
            else:
                rows.append(dict(r, parts=[r]))
        for ps in shards.values():
            rows.append({"path": ps[0]["path"], "size": sum(x["size"] or 0 for x in ps) or None, "sha": "", "parts": ps})
        files = [self._file(f["path"], f["size"], kind, parts=len(f["parts"])) for f in rows]
        likes = _int(o.get("likes")) or 0
        base = next((t.split(":")[-1] for t in tags if t.startswith("base_model:")), "")
        return {"site": "hf", "ref": ref, "name": rid.split("/")[1], "by": rid.split("/")[0], "kind": kind, "base": ("" if kind == "brain" else li.family_of_text(base.split("/")[-1]) or li.family_of_text(rid.split("/")[1])) or base.split("/")[-1][:40], "licence": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""),
                "url": f"{self.base['hf']}/{rid}", "downloads": _int(o.get("downloads")) or 0, "likes": likes, "gated": o.get("gated") not in (None, False, "false", ""), "trigger": str(card.get("instance_prompt") or ""),
                "thumb": f"https://cdn-thumbnails.huggingface.co/social-thumbnails/models/{rid}.png",
                "images": [{"url": x} for x in dict.fromkeys(f"{self.base['hf']}/{rid}/resolve/main/{urllib.parse.quote(str(s.get('rfilename')))}" for s in o.get("siblings") or [] if re.search(r"(?i)\.(png|jpe?g|webp)$", str(s.get("rfilename"))))][:12],
                "desc": self._readme(rid), "versions": [], "files": sorted(files, key=lambda f: f["size"] or 0), "settings": {}, "_rows": rows, "_sha": str(o.get("sha") or "")}

    def _file(self, path, size, kind, parts=1, **more) -> dict:
        fit, why = self.fits(size, kind)
        out = dict({"file": path, "size": size, "fits": fit, "why": why}, **({"parts": parts} if parts > 1 else {}), **more)
        if kind == "brain":
            sp = self.speed(path, size, more.get("total"))
            if sp:
                out.update(speed=sp, why=f"초당 약 {sp['chars']}자(추정) · {why}")
        return out

    def speed(self, name, size, total=None, active=None) -> dict | None:
        """두뇌가 이 PC 에서 낼 속도 어림 = 메모리 대역폭 ÷ 한 토큰에 읽는 양. MoE 는 켜지는 몫만 읽는다(이름의 35B-A3B 처럼 적힌 크기로)."""
        if not size:
            return None
        n = str(name)
        m = re.search(r"(?i)(?<![a-z0-9.])(\d+(?:\.\d+)?)b[-_]a(\d+(?:\.\d+)?)b", n)
        whole, act = (float(m.group(1)), float(m.group(2))) if m else (0, 0)
        for rx, w, a in ((r"gpt[-_]?oss[-_]?20b", 21, 3.6), (r"gpt[-_]?oss[-_]?120b", 117, 5.1), (r"mixtral[-_]?8x7b", 46.7, 12.9), (r"glm[-_]?4[._]?[567][-_]?air", 106, 12), (r"qwen3[-_]?next", 80, 3)):
            if not m and re.search("(?i)" + rx, n):
                whole, act = w, a
        share = min(1.0, act / whole * 1.35) if act and whole else 1.0
        tps = float(self.cfg["store"].get("memory_gbps") or 100) * 1e9 * (0.62 if share == 1 else 0.5) / (size * share)
        return {"tps": round(min(tps, 200), 1), "chars": int(round(min(tps, 200) * 1.3, -1) or round(tps * 1.3)), "guess": True, "moe": share < 1}

    def _item_civitai(self, ref) -> dict:
        mid, _, vid = ref.partition("@")
        if not mid:
            v, _h = self.api("civitai", f"/api/v1/model-versions/{vid}")
            mid = str(v.get("modelId") or "")
        o, _h = self.api("civitai", f"/api/v1/models/{mid}")
        if self._civitai_bad(o):
            raise Say(kids.SAY_MODEL)
        row = self._civitai_row(o)
        if not row:
            raise Say("이 페이지에는 받을 파일이 없습니다. 다른 판이나 다른 모델을 고르면 됩니다")
        vs, set_ = [], {}
        for v in o.get("modelVersions") or []:
            fs = [self._file(str(f.get("name")), _int((f.get("sizeKB") or 0) * 1024), row["kind"], id=f.get("id"), url=str(f.get("downloadUrl") or ""), sha=str((f.get("hashes") or {}).get("SHA256") or "").lower(), primary=f.get("primary") is True)
                  for f in v.get("files") or [] if isinstance(f, dict) and not kids.model_text(f.get("name")) and "Danger" not in (f.get("virusScanResult"), f.get("pickleScanResult"))]
            ims = self._pics(v)
            vs.append({"id": str(v.get("id")), "name": str(v.get("name") or ""), "base": str(v.get("baseModel") or ""), "trigger": ", ".join(str(w) for w in v.get("trainedWords") or [])[:300], "early": v.get("availability") == "EarlyAccess",
                       "files": fs, "images": [{"url": i["url"], "kind": i.get("type") or "image"} for i in ims][:12]})
            meta = next((i["meta"] for i in ims if isinstance(i.get("meta"), dict)), None)
            if meta and not set_:
                set_ = {k: meta[k] for k in ("steps", "cfgScale", "sampler", "Size", "clipSkip", "seed") if k in meta}
        vs = [v for v in vs if v["files"]]
        pick = next((v for v in vs if v["id"] == vid), None) or next((v for v in vs if not v["early"]), vs[0] if vs else None)
        if not pick:
            raise Say("이 페이지에는 받을 파일이 없습니다. 다른 판이나 다른 모델을 고르면 됩니다")
        return dict(row, ref=f"{mid}@{pick['id']}", base=pick["base"], trigger=pick["trigger"], images=pick["images"], versions=vs, files=pick["files"], settings=set_)

    # ---------------------------------------------------------------- 받을 것 정하기
    def parse(self, site, ref) -> tuple:
        """주소를 그대로 붙여 넣어도 된다. (사이트, ref, 파일)."""
        ref = str(ref or "").strip()
        if not re.match(r"(?i)https?://|(?:www\.)?(?:huggingface\.co|hf\.co|civitai\.(?:com|red|green)|ollama\.com)/", ref):
            return ("ollama" if site in ("ollama", "brain") else site or ("civitai" if re.fullmatch(r"\d+(@\d+)?", ref) else "hf")), ref, ""
        u = urllib.parse.urlsplit(ref if "://" in ref else "https://" + ref)
        ps, q = [urllib.parse.unquote(p) for p in u.path.split("/") if p], dict(urllib.parse.parse_qsl(u.query))
        s = self._site_of_host(u) or ("hf" if u.hostname in ("huggingface.co", "www.huggingface.co", "hf.co") else "ollama" if u.hostname in ("ollama.com", "www.ollama.com") else "")
        if s == "hf" and len(ps) >= 2:
            if len(ps) > 4 and ps[2] in ("resolve", "blob", "raw", "tree"):
                return s, "/".join(ps[:2]) + ("" if ps[3] == "main" else "@" + ps[3]), "/".join(ps[4:]) if ps[2] != "tree" else ""
            return s, "/".join(ps[:2]), ""
        if s == "civitai" and "models" in ps:
            i = ps.index("models")
            if i + 1 < len(ps) and ps[i + 1].isdigit():
                return s, ("@" + ps[i + 1]) if "download" in ps else ps[i + 1] + ("@" + q["modelVersionId"] if q.get("modelVersionId", "").isdigit() else ""), ""
        if s == "ollama" and ps:
            return s, "/".join(ps[1:] if ps[0] == "library" else ps), ""
        return "url", urllib.parse.urlunsplit(u), ""

    def plan(self, site="", ref="", file="", kind="") -> dict:
        """무엇을 받을지(파일 · 주소 · 지문 · 자리)."""
        site, ref, f0 = self.parse(site, ref)
        file = str(file or f0 or "")
        if kids.model_text(ref, file):
            raise Say(kids.SAY)
        if site == "ollama":
            if not re.fullmatch(r"[\w./:\-]{1,200}", ref):
                raise Say("두뇌 이름을 읽지 못했습니다. 「이름:크기」 꼴로 적으면 됩니다")
            spec = {"way": "pull", "model": ref, "name": ref, "kind": "brain", "size": 0}
        elif site == "url":
            name = os.path.basename(urllib.parse.unquote(urllib.parse.urlsplit(ref).path))
            if not name.lower().endswith(find.EXTS):
                raise Say("주소가 모델 파일로 끝나야 합니다. 파일의 내려받기 주소를 붙여 넣으면 됩니다")
            k = kind if kind in DIR or kind == "brain" else "lora" if find.LORA_RX.search(name) else "image"
            spec = {"way": "file", "name": name, "kind": k, "size": 0, "files": [{"url": ref, "name": name, "folder": "" if k == "brain" else DIR[k], "size": 0, "sha": "", "site": ""}]}
        elif site == "hf":
            spec = self._spec_hf(ref, file, kind)
        elif site == "civitai":
            spec = self._spec_civitai(ref, file)
        else:
            raise Say("허깅페이스나 씨비타이의 이름, 또는 주소를 적으면 됩니다")
        return dict(spec, site=site, at=0, extra=spec.get("extra") or {})

    def _spec_hf(self, ref, file, kind, it=None) -> dict:
        it = it or self._item_hf(ref)
        rid, rev, rows = ref.split("@")[0], (ref.split("@") + ["main"])[1], it["_rows"]
        k = kind or it["kind"]
        if file:
            row = next((r for r in rows if r["path"] == file or any(p["path"] == file for p in r["parts"])), None) or next((r for r in rows if r["path"].rsplit("/", 1)[-1].lower() == file.rsplit("/", 1)[-1].lower()), None)
            if not row:
                raise Say("그 이름의 파일이 이 저장소에 없습니다. 파일 목록에서 고르면 됩니다")
        elif k == "brain":
            row = self.best_brain(rows)
        else:
            got, why = find.pick_file([{k_: r[k_] for k_ in ("path", "size", "sha")} for r in rows if len(r["parts"]) == 1], rid, "", "lora" if k == "lora" else "image")
            row = next((r for r in rows if got and r["path"] == got["path"]), None) or (rows[0] if len(rows) == 1 else None)
            if not row:
                raise Say(f"파일이 여럿이라 하나를 골라 주셔야 합니다({why}): " + ", ".join(r["path"] for r in rows[:12]))
        name = row["path"].rsplit("/", 1)[-1]
        if name.lower().endswith(".gguf") and (k == "brain" or it["kind"] == "brain"):
            tag = name if len(row["parts"]) == 1 else (QUANT.search(name) or [name])[0]
            spec = {"way": "pull", "model": f"hf.co/{rid}:{tag}", "name": f"{it['name']} · {(QUANT.search(name) or [name])[0]}", "kind": "brain", "size": row["size"] or 0}
            if it["gated"] or self.base["hf"] != "https://huggingface.co" or rev != "main":      # 올라마가 스스로 받을 수 없는 곳 → 이 집이 받아서 넣어 준다
                spec.update(way="file")
        else:
            spec = {"way": "file", "name": it["name"] if len(rows) == 1 else f"{it['name']} · {name}", "kind": k if k in DIR else "image", "size": row["size"] or 0}
        if spec["way"] == "file" or spec["kind"] == "brain":
            fam = li.family_of_text(name) or li.family_of_text(it["name"]) or it["base"]
            spec["files"] = [{"url": f"{self.base['hf']}/{rid}/resolve/{urllib.parse.quote(rev)}/" + urllib.parse.quote(p["path"]), "name": p["path"].rsplit("/", 1)[-1], "folder": "" if spec["kind"] == "brain" else self.folder(spec["kind"], fam, p["path"]),
                              "size": p["size"] or 0, "sha": p["sha"] if mf.SHA_RX.match(p["sha"]) else "", "site": "hf"} for p in (row["parts"] + self._mate(row, rows))]
            if len(spec["files"]) > 1 and len(row["parts"]) == 1:
                spec["size"] = sum(f["size"] for f in spec["files"])
        spec["pick"] = row["path"]
        spec["extra"] = {"ref": rid, "thumb": it["thumb"], "trigger": it["trigger"], "base": it["base"], "licence": it["licence"], "url": it["url"]}
        return spec

    def best_brain(self, rows) -> dict:
        """빠르기가 먼저다: 4비트가 넘는 판 가운데 초당 25토큰이 나오는 가장 큰 판, 없으면 4비트 판 가운데 가장 작은 것."""
        body = [r for r in rows if r["path"].lower().endswith(".gguf") and not NOT_BODY.search(r["path"]) and r["size"]]
        if not body:
            raise Say("이 저장소에는 두뇌로 쓸 GGUF 파일이 없습니다. 이름 뒤에 GGUF 를 붙여 찾으면 됩니다")
        mid = sorted(r["size"] for r in body)[len(body) // 2]
        body = [r for r in body if r["size"] > mid * 0.3]      # 덧붙이는 조각 파일은 뺀다
        name = lambda r: r["path"].rsplit("/", 1)[-1]      # noqa: E731
        body = [r for r in body if not re.search(r"(?i)(?<![a-z0-9])(bf16|f16|f32|fp16)(?=[.\-_]|$)", name(r))] or body
        four = [r for r in body if re.search(r"(?i)(?<![a-z0-9])(iq|q|int|mxfp)[4-8]", name(r))] or body
        room = [r for r in four if r["size"] * 1.12 <= self.memory * 0.8] or [min(four, key=lambda r: r["size"])]
        fast = [r for r in room if self.speed(r["path"], r["size"])["tps"] >= 25]
        return max(fast, key=lambda r: r["size"]) if fast else min(room, key=lambda r: r["size"])

    @staticmethod
    def _mate(row, rows) -> list:
        """두 파일이 한 벌인 것(Wan 2.2 의 높은·낮은 잡음)의 나머지 하나."""
        m = re.search(r"(?i)(?<![a-z])(high|low)(?=[-_ ]?(?:noise|lighting|model))", row["path"])
        if not m:
            return []
        w = m.group(1)
        other = {"high": "low", "low": "high", "High": "Low", "Low": "High", "HIGH": "LOW", "LOW": "HIGH"}.get(w, "low" if w.lower() == "high" else "high")
        q = row["path"][:m.start()] + other + row["path"][m.end():]
        return [x for x in rows if x["path"] == q and len(x["parts"]) == 1][:1]

    def _readme(self, rid) -> str:
        """모델 페이지의 소개 글. 못 읽어도 자세히 보기는 된다."""
        try:
            with urllib.request.build_opener(_SameHost).open(urllib.request.Request(f"{self.base['hf']}/{rid}/raw/main/README.md", headers={"User-Agent": "chaseonu-house"}), timeout=8) as r:
                t = r.read(200000).decode("utf-8", "replace")
        except (OSError, ValueError, http.client.HTTPException):
            return ""
        t = re.sub(r"(?s)^---\n.*?\n---\n|<!--.*?-->|<[^>]+>|!\[[^\]]*\]\([^)]*\)", "", t).strip()
        if kids.sexual_minor(t, 80):
            raise Say(kids.SAY)
        return t[:6000]

    def folder(self, kind, fam, path) -> str:
        """머리를 못 읽었을 때만 쓰는 이름 어림."""
        name = path.rsplit("/", 1)[-1]
        for rx, d in ((r"(?i)(^|/)vae/|(?<![a-z])vae(?![a-z])|^ae\.", "vae"), (r"(?i)(^|/)(text_encoders?|clip)/|t5[\W_]*xxl|^clip_[lg]", "text_encoders"), (r"(?i)(^|/)controlnet|control[\W_]*net", "controlnet"), (r"(?i)(^|/)loras?/", "loras")):
            if kind in ("image", "video", "vae", "text_encoder", "controlnet") and re.search(rx, path if "/" in rx else name):
                return d
        if kind in ("image", "video"):
            return find.folder_of("image", fam, name, path)
        return DIR.get(kind, "checkpoints")

    # ---------------------------------------------------------------- 받기 전에 먼저 보기
    def _range(self, url, site, a, b) -> tuple:
        """그 주소의 a~b 바이트만. (상태, 바이트, 응답 머리글, 열쇠를 보냈나). 다른 주소로 넘어가면 열쇠는 뺀다."""
        cur, keyed = url, False
        for _ in range(8):
            u, c = self._connect(cur)
            try:
                hk, sent = self._headers({"site": site}, u)
                keyed = keyed or sent
                c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers=dict({"User-Agent": "chaseonu-house", "Accept-Encoding": "identity", "Range": f"bytes={a}-{b}"}, **hk))
                r = c.getresponse()
                if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                    cur = urllib.parse.urljoin(cur, r.getheader("Location"))
                    continue
                if r.status == 200 and a:
                    return 416, b"", r, keyed
                return r.status, r.read(b - a + 1), r, keyed
            finally:
                c.close()
        return 508, b"", None, keyed

    def peek(self, url, site="") -> dict:
        """파일 앞부분만 읽어 본다: {code: ""|key|agree|gone|page|net, tell, bad}. code 가 빈 글이면 바로 받을 수 있다."""
        try:
            st, b, r, keyed = self._range(url, site, 0, 262143)
            if st in (401, 403):
                low = (b.decode("utf-8", "replace") + str(r.getheader("X-Error-Code")) + str(r.getheader("X-Error-Message"))).lower()
                paid = "early access" in low or "purchase" in low
                return {"code": "early" if paid else "agree" if keyed or st == 403 and self.keys().get(site) else "key", "gated": bool(re.search(r"gated|restricted|authorized list|accept the conditions", low))}
            if st in (404, 410):
                return {"code": "gone"}
            if st not in (200, 206):
                return {"code": "net"}
            if li.page_of(b, url, r.getheader("Content-Type") or ""):
                return {"code": "agree" if keyed else "key"}
            if b[:4] == b"GGUF":
                h, i = heads.parse(b)
                if not (i.get("general.architecture") and (h or any(k.endswith(".context_length") for k in i))):
                    b += self._range(url, site, len(b), (8 << 20) - 1)[1]
                    h, i = heads.parse(b)
            else:
                n = int.from_bytes(b[:8], "little")
                if 2 <= n <= li.MAX_HEAD and b[8:9] == b"{" and n + 8 > len(b):
                    b += self._range(url, site, len(b), n + 7)[1]
                h, i = heads.parse(b)
            return {"code": "", "tell": heads.tell(h, i) if h or i else None, "bad": bool(h and mark.told(h.get("__metadata__")))}
        except Blocked:
            return {"code": "net"}
        except (OSError, http.client.HTTPException, ValueError) as e:
            return {"code": "net", "err": type(e).__name__}

    def gate(self, spec) -> dict | None:
        """받기 전에 볼 것 셋: 동의 · 열쇠 · 디스크. 사람 손이 필요하면 할 일 하나 {do, label, url, what}. 파일 머리로 종류와 자리도 여기서 정한다."""
        fs, site = spec.get("files") or [], spec.get("site")
        page = (spec.get("extra") or {}).get("url") or ""
        for k, f in enumerate(fs):
            p = self.peek(f["url"], f["site"])
            if p.get("bad"):
                raise Say(kids.SAY)
            if p["code"] == "key":
                u = {"hf": self.base["hf"] + "/settings/tokens", "civitai": self.base["civitai"] + "/user/account"}.get(f["site"], f["url"])
                return {"what": "key", "site": f["site"], "do": f"{find.SITE_LABEL.get(f['site'], '이 사이트')} 열쇠를 한 번 넣으면 저절로 받기 시작합니다", "label": "열쇠 만들러 가기", "url": u}
            if p["code"] == "agree":
                return {"what": "agree", "site": f["site"], "do": "모델 페이지에서 동의 단추를 한 번 누르면 저절로 받기 시작합니다", "label": "동의하러 가기", "url": page or f["url"]}
            if p["code"] == "early":
                return {"what": "agree", "site": f["site"], "do": "먼저 공개된 사람에게만 여는 판입니다. 페이지에서 여시거나 다른 판을 고르면 됩니다", "label": "페이지 열기", "url": page or f["url"]}
            t = p.get("tell")
            if t and t["known"]:
                f["kind"], f["family"] = t["kind"], t["family"]
                f["folder"] = "" if t["kind"] == "brain" else t["folder"] or f["folder"]
                if not k:
                    spec.update(kind=t["kind"], family=t["family"])
            if len(fs) > 6:      # 여러 조각으로 나뉜 한 파일은 첫 조각만 본다
                break
        size = sum(f["size"] or 0 for f in fs) or spec.get("size") or 0
        if fs and size:
            here = sum(self._got(f) for f in fs)
            free = mf.free_bytes(self.models if fs[0]["folder"] else self.cfg["data_dir"])
            short = size - here + int(float(self.cfg["tools"].get("disk_margin_gb", 2)) * GB) - free
            if short > 0:
                return {"what": "disk", "site": site or "", "do": f"디스크를 {mf.gb(short)} 비우면 저절로 받기 시작합니다", "label": "", "url": ""}
        return None

    def _got(self, f) -> int:
        p = self._target(f)
        for x in (p, p + ".part"):
            if os.path.isfile(x):
                return os.path.getsize(x)
        return 0

    def elsewhere(self, f) -> list:
        """지문이 같은 파일을 다른 저장소에서 찾는다(원래 곳에 없거나 막혔을 때)."""
        out, sha = [], str(f.get("sha") or "").lower()
        if not mf.SHA_RX.match(sha):
            return out
        try:
            v, _h = self.api("civitai", "/api/v1/model-versions/by-hash/" + sha)
            if not self._civitai_bad(dict(v.get("model") or {}, modelVersions=[v])):
                out += [{"url": x["downloadUrl"], "site": "civitai"} for x in v.get("files") or [] if str((x.get("hashes") or {}).get("SHA256") or "").lower() == sha and x.get("downloadUrl")]
        except (Say, AttributeError):
            pass
        try:
            stem = re.sub(r"[_\-.]+", " ", ms.stem(f["name"]))
            for q in dict.fromkeys((ms.stem(f["name"]), " ".join(stem.split()[:3]))):
                lst, _h = self.api("hf", "/api/models?" + urllib.parse.urlencode({"search": q, "limit": 8, "sort": "downloads"}))
                for o in lst if isinstance(lst, list) else []:
                    rid = str(o.get("id") or "")
                    if not rid or f"/{rid}/" in f["url"] or kids.model_text(rid) or len(out) > 3:
                        continue
                    d, _h = self.api("hf", f"/api/models/{rid}?blobs=true")
                    out += [{"url": f"{self.base['hf']}/{rid}/resolve/main/" + urllib.parse.quote(s["rfilename"]), "site": "hf"} for s in d.get("siblings") or [] if str((s.get("lfs") or {}).get("sha256") or "").lower() == sha]
                if out:
                    break
        except Say:
            pass
        return [x for x in out if x["url"] != f["url"]]

    def _spec_civitai(self, ref, file, it=None) -> dict:
        it = it or self._item_civitai(ref)
        fs = it["files"]
        f = next((x for x in fs if x["file"] == file or str(x["id"]) == file), None) if file else None
        if file and not f:
            raise Say("그 이름의 파일이 이 판에 없습니다. 파일 목록에서 고르면 됩니다")
        if not f:
            v = {"files": [{"name": x["file"], "type": "Model", "primary": x["primary"], "id": x["id"]} for x in fs]}
            got = find._civitai_file(v)
            f = next((x for x in fs if got and x["id"] == got["id"]), fs[0])
        name, vid = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "_", f["file"]), it["ref"].split("@")[1]
        gg = name.lower().endswith(".gguf")
        k = it["kind"] if it["kind"] in DIR or it["kind"] == "workflow" else "image"
        fam = li.family_of_text(it["base"])
        url = f["url"] if self._site_of_host(urllib.parse.urlsplit(f["url"])) == "civitai" else f"{self.base['civitai']}/api/download/models/{vid}"
        two = self._mate({"path": f["file"]}, [dict(x, path=x["file"], parts=[1]) for x in fs])
        more = [{"url": x["url"], "name": re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "_", x["file"]), "folder": "diffusion_models", "size": x["size"] or 0, "sha": x["sha"] if mf.SHA_RX.match(x["sha"]) else "", "site": "civitai"} for x in two]
        return {"way": "file", "name": it["name"], "kind": k, "size": (f["size"] or 0) + sum(x["size"] for x in more), "pick": f["file"],
                "files": [{"url": url, "name": name, "folder": "" if k == "workflow" else "diffusion_models" if gg else self.folder(k, fam, name), "size": f["size"] or 0, "sha": f["sha"] if mf.SHA_RX.match(f["sha"]) else "", "site": "civitai"}] + more,
                "extra": {"ref": it["ref"], "thumb": it["thumb"], "trigger": it["trigger"], "base": it["base"], "licence": it["licence"], "url": it["url"]}}
    # ---------------------------------------------------------------- 이어지기
    def _connect(self, url) -> tuple:
        u = urllib.parse.urlsplit(url)
        if u.username or u.password or not u.hostname or u.scheme != "https" and f"{u.scheme}://{u.netloc}".lower() not in self.http_ok:
            raise Blocked("https_only")
        if u.scheme == "http":
            return u, http.client.HTTPConnection(u.hostname, u.port or 80, timeout=60)
        proxy = urllib.request.getproxies().get("https")
        if proxy and not urllib.request.proxy_bypass(u.hostname):
            p = urllib.parse.urlsplit(proxy)
            c = http.client.HTTPSConnection(p.hostname, p.port, timeout=60, context=ssl.create_default_context())
            c.set_tunnel(u.hostname, u.port or 443)
            return u, c
        return u, http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=60, context=ssl.create_default_context())

    @staticmethod
    def _denied(status, r, src, sent) -> tuple:
        try:
            low = (r.read(8192).decode("utf-8", "replace") + " " + str(r.getheader("X-Error-Code")) + " " + str(r.getheader("X-Error-Message"))).lower()
        except Exception:  # noqa
            low = ""
        lab = find.SITE_LABEL.get(src.get("site"), "이 사이트")
        if src.get("site") == "hf" and re.search(r"gated|restricted|authorized list|accept the conditions", low):
            return mf.FetchStop("gated", f"{lab} 에서 사용 동의가 필요한 모델입니다. 모델 페이지에서 동의 단추를 한 번 누르고, 열쇠를 넣은 뒤 이어받기를 눌러 주세요"), True
        return mf.FetchStop("key", f"{lab} 열쇠가 " + ("맞지 않습니다. 새로 넣어 주세요" if sent else "필요합니다. 화면의 「열쇠」 에 넣은 뒤 이어받기를 눌러 주세요") + f"(상태 {status})"), True

    @staticmethod
    def _page(first, r, cur, src, keyed):
        got = li.page_of(first, cur, r.getheader("Content-Type") or "")
        return mf.FetchStop("page", "모델 대신 " + ("로그인 화면" if got == "login" else "안내 화면") + "이 왔습니다. 열쇠나 주소를 확인해 주세요") if got else None
