# -*- coding: utf-8 -*-
"""13판 「모델 찾아 받기」 — Civitai·허깅페이스 공개 API 로 찾아 후보 3개를 고른다. 크롬을 쓰지 않고, 아무것도 받지 않는다.

- 부르는 쪽(comfy_hands.py)이 get(사이트, 경로) → (상태, 객체) 를 준다. 사이트 주소·열쇠·주소 검사는 그쪽 것 하나만 쓴다(여기에는 주소도 열쇠도 없다).
- 받기는 여기서 하지 않는다. 후보마다 기존 「모델 받기」(comfy_setup download_model)에 그대로 넘길 주소·폴더·파일 이름만 만든다.
- 차례: 지금 깔린 그림·영상 모델과 계열이 맞는 것(lora_info.fits) → 모르는 것 → 안 맞는 것. 그 안에서는 찾는 말이 이름에 많이 든 것 → 많이 받은 것.
- 허깅페이스는 저장소 단위라 받을 파일 하나를 정한다. 조각난 것(…-00001-of-00003)·부품뿐인 것·정할 수 없는 것은 뺀다.
- .ckpt·.pt 같은 피클 꼴은 safetensors·gguf 가 있으면 고르지 않고, 없으면 그 사실을 적는다.
응답 모양 근거: Civitai REST API v1(/api/v1/models) · Hugging Face Hub API(/api/models?search=…&full=true, /api/models/<저장소>?blobs=true).
"""
from __future__ import annotations

import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait

import lora_info

UNKNOWN = lora_info.UNKNOWN
KINDS = ("auto", "image", "lora", "video")
KIND_LABEL = {"lora": "LoRA", "image": "그림 모델", "video": "영상 모델"}
SITE_LABEL = {"hf": "허깅페이스", "civitai": "Civitai"}
SHOW = 3                             # 표에 보이는 후보 수
FIT_CAP = 24 * 1024 ** 3             # 같은 모델이 크기별로 여럿이면 이 안에서 가장 큰 것
VIDEO_FAMS = {"Wan", "LTX"}
WHOLE_FAMS = {"SDXL 계열", "SD 1.5", "SD 2", "SD 3"}      # 보통 한 파일(checkpoints)로 나누는 계열. 나머지는 본체만(diffusion_models)
VIDEO_RX = re.compile(r"(?<![a-z])(wan(?![a-z])|ltx|hunyuan[\W_]*video|cogvideo|mochi|video|t2v|i2v|animatediff)", re.I)
LORA_RX = re.compile(r"(?<![a-z])(lora|locon|lycoris|dora)(?![a-z])", re.I)
EXTS = (".safetensors", ".sft", ".gguf", ".ckpt", ".pt", ".pth", ".bin")
SAFE_EXT = (".safetensors", ".sft", ".gguf")
SHARD_RX = re.compile(r"-\d{5}-of-\d{5}\.")
PART_DIR = re.compile(r"(^|/)(text_encoders?(_\d)?|clip(_vision)?|vae|tokenizer(_\d)?|scheduler|controlnets?|image_encoder|feature_extractor|safety_checker|optimizer)/", re.I)
PART_NAME = re.compile(r"(^|[^a-z])(vae|t5xxl|umt5|clip_[lg]|clip-vision|text_?encoder|mmproj|optimizer|scheduler|random_states|training_args|upscaler|embeddings?)([^a-z]|$)|^ae\.|^model\.fp16\.", re.I)
DIFFUSERS = re.compile(r"(^|/)(diffusion_pytorch_model|pytorch_model|model)\.[a-z0-9.]+$", re.I)
SIZE_TAG = re.compile(r"[\W_]*(?<![a-z0-9])(fp\d{1,2}(_?e\d+m\d+(fn)?)?(_scaled)?|bf16|nf4|nvfp4|int[48]|iq\d(_[a-z0-9]+)*|q\d+(_[a-z0-9]+)*|f16|f32|bf8|pruned|emaonly|mixed|full)(?![a-z0-9])", re.I)


class _Child:
    """아동 낱말 거르개. 결정 38: 붙여 쓴 이름(○○Mix 처럼 대문자로 이은 것)도 나눠서 한 번 더 본다. 보는 낱말은 그대로."""
    rx = re.compile(r"(?<![a-z])(loli(con)?|shota(con)?|toddler|child[\W_]*porn)(?![a-z])", re.I)

    def search(self, text, *_):
        t = str(text or "")
        return self.rx.search(t) or self.rx.search(split_name(re.sub(r"[/\\:?&=%+,()\[\]]+", " ", t)))


CHILD_RX = _Child()

# 모델 이름의 영어 → 부르시는 한글. 이름 표는 여기 한 벌이다 — 찾아 받기(english)와 모델 칸(slot_pick)이 같이 쓴다. 여기 없는 이름은 소리로 맞춘다(sound)
NAME_KO = {
    "flux": ("플럭스", "플락스"), "z-image": ("제트이미지", "지이미지"), "qwen": ("큐웬", "쿠엔"), "krea": ("크레아",), "hidream": ("하이드림",), "chroma": ("크로마",), "lumina": ("루미나",),
    "sdxl": ("에스디엑스엘",), "sd": ("에스디",), "ltx": ("엘티엑스",), "hunyuan": ("훈위안", "훈위엔"), "stable diffusion": ("스테이블디퓨전",),
    "klein": ("클라인",), "schnell": ("슈넬",), "turbo": ("터보",), "dev": ("데브",),
    "juggernaut": ("저거넛", "저거너트", "저그넛", "저거노트"), "dreamshaper": ("드림셰이퍼", "드림쉐이퍼"), "realvis": ("리얼비스", "리얼비즈"), "illustrious": ("일러스트리어스",), "pony": ("포니",), "animagine": ("애니마진",), "noobai": ("누브에이아이", "눕에이아이"),
}
NEAR_KO = {"z": ("제트",), "wan": ("완",), "xl": ("엑스엘",)}      # 짧거나 다른 뜻도 있어 뒤의 숫자 · 이름과 함께일 때만 이름인 것 — 찾는 말(english)에는 쓰지 않는다
# 이름이 아니라 그림체 · 소재 → 사이트에서 찾히는 영어
STYLE_KO = (("애니메이션", "anime"), ("애니", "anime"), ("지브리", "ghibli"), ("실사", "realistic"), ("한국인", "korean"), ("한국", "korean"), ("수채화", "watercolor"),
            ("픽셀아트", "pixel art"), ("픽셀", "pixel"), ("필름", "film"), ("인물", "portrait"), ("피부", "skin"), ("시네마틱", "cinematic"), ("영화", "cinematic"), ("스타일", "style"), ("화풍", "style"))
ALIAS = tuple((k, en) for en, ks in NAME_KO.items() for k in ks if k not in NEAR_KO.get(en, ())) + STYLE_KO + (("시비타이", ""), ("씨비타이", ""), ("허깅페이스", ""), ("허깅", ""))


def called(en: str) -> str:
    """영어 이름 하나를 부르시는 말 모두(정규식 조각). 띄어 쓰셔도 된다."""
    ks = dict.fromkeys(NAME_KO.get(en, ()) + NEAR_KO.get(en, ()))
    return "(?:" + "|".join([r"\s*".join(k) for k in sorted(ks, key=len, reverse=True)] + [re.escape(en)]) + ")"


# ---- 소리: 한글로 부르신 이름과 영어 파일 이름을 닿소리 뼈대로 견준다(「리얼비스」 = realvis = L-L-P-S)
_HEAD_S = ("K", "K", "N", "T", "T", "L", "M", "P", "P", "S", "S", "", "S", "S", "S", "K", "T", "P", "H")
_FOOT_S = ("", "K", "K", "KS", "N", "N", "N", "T", "L", "LK", "LM", "LP", "LS", "LT", "LP", "L", "M", "P", "P", "T", "T", "N", "T", "T", "K", "T", "P", "")
_LETTER = {"엑스엘": "xl", "에이아이": "ai"}
_EN_S = ((r"tion", ("SN",)), (r"ght", ("T",)), (r"(?<![a-z])gh", ("K",)), (r"gh", ("",)), (r"sch|sh", ("S",)), (r"ch(?=[lr])", ("K",)), (r"ch", ("K", "S")), (r"ph", ("P",)), (r"th", ("S", "T")), (r"ck|q", ("K",)), (r"ng(?![aeiouy])", ("N",)), (r"w|y", ("|",)), (r"(?<![a-z])x", ("S",)), (r"x", ("KS",)),
         (r"c(?=[eiy])", ("S",)), (r"g+(?=[eiy])", ("K", "S")), (r"[ck]|g", ("K",)), (r"[td]", ("T",)), (r"[szj]", ("S",)), (r"[bpfv]", ("P",)), (r"l", ("L",)), (r"r(?=[aeiouy])", ("L",)), (r"r", ("",)), (r"m", ("M",)), (r"n", ("N",)), (r"h", ("H",)), (r".", ("|",)))
_EN_S = tuple((re.compile(p), v) for p, v in _EN_S)


def _bone(x: str) -> str:
    return re.sub(r"(.)\1+", r"\1", x).replace("|", "")      # 붙은 같은 소리는 하나, 사이에 홀소리가 있으면 둘


def sound(name: str) -> set:
    """이름 하나의 닿소리 뼈대들(영어는 읽는 법이 여럿일 수 있다). 숫자와 기호는 보지 않는다."""
    t = str(name or "").lower()
    for ko, en in _LETTER.items():
        t = t.replace(ko, en)
    out = {""}
    for w in re.findall(r"[가-힣]+|[a-z]+", t):
        if w[0] >= "가":
            got = {"".join(_HEAD_S[(ord(c) - 44032) // 588] + "|" + _FOOT_S[(ord(c) - 44032) % 28] for c in w)}
        else:
            got, i = {""}, 0
            while i < len(w):
                m, v = next((m, v) for p, v in _EN_S for m in (p.match(w, i),) if m)
                got, i = {g + x for g in got for x in v}, m.end()
                got = set(sorted(got)[:16])
        out = set(sorted(a + b for a in out for b in got)[:32])
    return {_bone(x) for x in out}


_DROP = re.compile(r"체크\s*포인트|최신\s*판|체크포인트|로라|loras?(?![a-z])|모델|파일|링크|영상용|영상|비디오|동영상|그림용|그림|이미지용|이미지|최신|좋은|괜찮은|추천|하나|한\s*개|두\s*개|세\s*개|\d+\s*개|나머지|전부|다시|다른|"
                   r"찾아서?|찾고|찾|구해|받아서?|받고|받을래|받자|받|다운로드|다운\s*로드|다운|내려|깔아|설치해?|골라서?|알아서|"
                   r"civitai|hugging\s*face|차선우|특보|이거|그거|저거|거기서?|에서|으로|용(?=\s|$)", re.I)
_POINT = re.compile(r"(?:^|(?<=\s))(그|이|저|그런|이런|저런|어떤|아까|방금|말한|말씀하신|제일|가장|빨리|지금|바로|당장|제발|좀|그냥|일단|얼른|것|거|걸|건|게)(?=\s|$)")      # 가리키는 말 — 이름이 아니다
_TAIL = re.compile(r"(?<=[A-Za-z0-9가-힣])(을|를|은|는|이|가|도|로|랑|이랑|하고|좀|에)(?=\s|$)")
_ENDING = re.compile(r"(?:^|\s)(해\s*)?(줘요?|주세요|줄래|주라|봐줘?|봐|줘봐|해라|해|좀|도|을|를|에|로|랑|용|아|어|야|와|서|고|세요|바랍니다|부탁해?|돼\??|있어\??|있나\??|뭐)(?=\s|$|[.!?~])")


def words_of(text: str) -> str:
    """부탁한 말에서 찾을 이름만. 「플럭스 실사 로라 받아 줘」 → 「flux realistic」. 남는 이름이 없으면 빈 글."""
    t = re.sub(r"https?://\S+", " ", str(text or ""))
    t = _DROP.sub(" ", t)
    t = _POINT.sub(" ", t)
    t = _TAIL.sub("", re.sub(r"\s+", " ", t))
    for _ in range(3):
        t = re.sub(r"\s+", " ", _ENDING.sub(" ", t))
    t = english(t)
    t = re.sub(r"\s+", " ", re.sub(r"[^\w.+#가-힣 -]", " ", t)).strip(" .-")[:80]
    return t if len(re.sub(r"[\W_]+", "", t)) >= 2 else ""


# 「○○ 받아」 의 ○○ 가 그림·영상 모델 이름인가 — 아는 이름과 모델 이름 꼴만(모르는 이름은 걸지 않는다: 메일·파일·전화도 「받아」 라서)
_GET = re.compile(r"(?:^|\s|(?<=[\w.]))(?:다운\s*로드|다운|내려\s*받아|깔아|설치|구해|가져와|받아(?!\s*(?:적|쓰|써|치|들|먹|넘기|넘겨|칠|읽|본|온|왔|낸|내))|받자|받을래|받고\s*싶)")
_OTHER = re.compile(r"메일|전화|통화|연락|문자|카톡|답장|회신|서류|문서|계약|견적|영수증|계산서|명세서|보고|자료|원고|기획|결재|승인|확인|서명|사인|입금|송금|돈|비용|택배|배송|선물|주문|예약|신청|접수|번호|명함|의견|피드백|녹음|녹취|메모|사진|"
                    r"강의|수업|신곡|앨범|티켓|초대|가격|상담|리뷰|교육|코칭|이용권|도움|허락|결과")
_STYLED = re.compile(r"[가-힣A-Za-z]{2,}\s*(스타일|화풍|그림체)")
_LOOKS = re.compile(r"(?<![a-z])(sd ?xl|sd ?[123](\.\d)?|sd|flux|wan|ltx|lora|qwen|z[- ]?image|zit|pony|illustrious|noobai|chroma|hidream|hunyuan|kontext|krea|dreamshaper|juggernaut|animagine|animatediff|controlnet|ip[- ]?adapter|gguf)(?![a-z])(?!\s*카드)|"
                    r"[a-z]{3,}(xl|vis|mix|diffusion)(?![a-z])|[a-z]+[-_ ]?(turbo|dev|schnell|fp16|fp8)(?![a-z])", re.I)


def names_model(text: str) -> bool:
    """「모델·로라」 라는 낱말 없이 모델 이름만 대고 받아 달라는 말인가(「플럭스 받아」·「wan 2.2 받아 줘」·「지브리 스타일 받아 줘」)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t or len(t) > 60 or not _GET.search(t) or _OTHER.search(t):
        return False
    e = english(t)
    return bool(_LOOKS.search(e) or lora_info.family_of_text(e) or _STYLED.search(t))


def english(t: str) -> str:
    for ko, en in ALIAS:
        t = re.sub(r"\s*".join(ko), " " + en + " ", t)
    return re.sub(r"\s+", " ", t).strip()


def kind_of(kind, query: str) -> str:
    k = str(kind or "").strip().lower()
    if k in ("lora", "loras"):
        return "lora"
    if k in ("image", "video"):
        return k
    if LORA_RX.search(query) or "로라" in query:
        return "lora"
    return "video" if VIDEO_RX.search(query) or "영상" in query else "auto"


_ASKING = re.compile(r"[가-힣]")


def clean_query(q: str) -> str:
    """사이트에 보낼 이름만. 결정 38: 두뇌가 말씀을 통째로 넘겨도(「씨비타이에서 ○○ 받아 줘」) 이름이 아닌 말은 보내지 않는다."""
    q = re.sub(r"(?i)\b(site|from|on)\s*:\s*\S+", " ", str(q or ""))
    if _ASKING.search(q) and re.search(r"[A-Za-z]{2}", q):      # 영어 이름에 한국말이 섞임 → 사이트 이름·부탁하는 말을 뺀 이름
        q = words_of(re.sub(r"(시비타이|씨비타이|허깅\s*페이스|허깅)\s*(에서|에|의|로)?(?=\s|$)", " ", q)) or q
    if len(q.split()) > 1:                       # 사이트 이름은 찾는 말이 아니다
        q = re.sub(r"(?i)(?<![\w-])(civitai(\.(com|red|green))?|hugging\s*face(\.co)?)(?![\w-])", " ", q)
    q = english(re.sub(r"[\x00-\x1f]", " ", str(q or "")))
    q = re.sub(r"로라|(?<![a-z])loras?(?![a-z])|모델", " ", q, flags=re.I) if len(q.split()) > 1 else q
    return re.sub(r"\s+", " ", q).strip()[:80]


# ---------------------------------------------------------------- 공통
def _name(s, n=60) -> str:
    """남이 지은 이름 — 줄바꿈·꺾쇠를 빼고 짧게(화면과 두뇌에 그대로 가는 글이라)."""
    t = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f<>\[\]`|]", " ", str(s or ""))).strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e18 else None


def _id(v) -> int:
    """번호 칸 — 양의 정수(또는 숫자 글)가 아니면 0."""
    return int(v) if isinstance(v, int) and not isinstance(v, bool) and v > 0 or isinstance(v, str) and re.fullmatch(r"[1-9]\d{0,17}", v) else 0


def size_text(n) -> str:
    if not n:
        return "모름"
    return f"{n / 1024 ** 3:.1f}GB" if n >= 1024 ** 3 / 10 else f"{max(1, round(n / 1024 ** 2))}MB"


def count_text(n) -> str:
    if n is None:
        return "모름"
    return f"{n:,}" if n < 10000 else f"{n / 10000:.1f}".rstrip("0").rstrip(".") + "만"


def fit_all(base: str, have: list):
    """깔린 계열들과 견줌(lora_info.fits): 하나라도 맞으면 True · 모두 안 맞으면 False · 그 밖은 None(모름)."""
    got = [lora_info.fits(base, h) for h in have]
    if any(g is True for g in got):
        return True
    return False if got and all(g is False for g in got) else None


def folder_of(kind: str, fam: str, fname: str, path: str = "") -> str:
    if kind == "lora":
        return "loras"
    if str(fname).lower().endswith(".gguf"):
        return "diffusion_models"
    if re.search(r"(^|/)checkpoints?/", path, re.I) or re.search(r"aio|all[\W_]*in[\W_]*one|checkpoint|ckpt", fname, re.I):
        return "checkpoints"
    if re.search(r"(^|/)(diffusion_models|unet|transformer)/", path, re.I):
        return "diffusion_models"
    return "checkpoints" if not fam or fam in WHOLE_FAMS else "diffusion_models"


def _row(site, name, kind, fam, base_raw, have, fname, path, size, down, rating, url, page, sha, **kw) -> dict:
    base = fam or UNKNOWN
    return dict({"site": site, "site_label": SITE_LABEL[site], "name": _name(name), "kind": kind, "kind_label": KIND_LABEL[kind], "folder": folder_of(kind, fam, fname, path),
                 "base": base, "base_raw": _name(base_raw, 40), "fits": fit_all(base, have), "size": size, "size_text": size_text(size), "downloads": down,
                 "downloads_text": count_text(down), "rating_text": rating or "없음", "url": url, "page": page, "filename": str(fname) if len(str(fname)) <= 120 else "", "ext": next((x for x in EXTS if str(fname).lower().endswith(x)), ".safetensors"), "sha256": sha,
                 "pickle": not str(fname).lower().endswith(SAFE_EXT), "gated": False, "notes": []}, **kw)


# ---------------------------------------------------------------- Civitai
CIVITAI_TYPES = {"LORA": "lora", "LoCon": "lora", "DoRA": "lora", "Checkpoint": "image"}


def civitai_path(query: str, kind: str, scope: str = "") -> str:
    """scope = 콘텐츠 등급 범위(공식 파라미터 nsfw 의 값, 설정 tools.civitai_nsfw). 비우면 보내지 않아 사이트 기본값대로."""
    types = [("types", t) for t in CIVITAI_TYPES if kind == "auto" or (CIVITAI_TYPES[t] == "lora") == (kind == "lora")]
    return "/api/v1/models?" + urllib.parse.urlencode([("query", query), ("limit", "30")] + types + ([("nsfw", scope)] if re.fullmatch(r"[A-Za-z0-9]{1,12}", scope) else []))


def _civitai_file(ver: dict):
    """그 버전에서 받을 파일 하나: safetensors·gguf 먼저, 없으면 피클. 사이트 검사에서 위험하다고 나온 것은 뺀다."""
    good, bad = [], []
    for f in ver.get("files") or []:
        if not isinstance(f, dict) or f.get("type") not in ("Model", "Pruned Model", None):
            continue
        nm = str(f.get("name") or "")
        if not nm.lower().endswith(EXTS) or "Danger" in (f.get("virusScanResult"), f.get("pickleScanResult")):
            continue
        (good if nm.lower().endswith(SAFE_EXT) else bad).append(f)
    fs = good or bad
    return next((f for f in fs if f.get("primary") is True), fs[0] if fs else None)


def minor(it: dict) -> bool:
    """사이트가 미성년으로 표시한 것 — 검색 범위를 무엇으로 두든 늘 뺀다."""
    for o in [it] + [v for v in it.get("modelVersions") or [] if isinstance(v, dict)]:
        if any(o.get(k) not in (None, False, 0, "", "false") for k in ("minor", "minors", "isMinor", "hasMinor")):
            return True
    return False


def next_page(o) -> str:
    """다음 쪽 표시(metadata.nextCursor). 빈 쪽이어도 이것이 있으면 뒤에 더 있다(사이트 공식 안내)."""
    c = (o.get("metadata") or {}).get("nextCursor") if isinstance(o, dict) and isinstance(o.get("metadata"), dict) else None
    return str(c) if isinstance(c, (str, int)) and not isinstance(c, bool) and re.fullmatch(r"[\w|.:%+=-]{1,120}", str(c)) else ""


_COMMON = re.compile(r"(?i)^(sd|sdxl|xl|pony|flux|illustrious|il|noob(ai)?|zit?|wan|qwen|v?\d+(\.\d+)*|v|ver|version|model|checkpoint|lora|style|realistic|the|for|of|and|by)$")


# 붙여 쓴 이름을 나눌 자리: 대문자 앞(RealVis) · 이음표(Realbooru-XL) · 끝에 붙은 계열·판(RealbooruXL · fooV9)
_GLUE = re.compile(r"[-_.]+|(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_TAILED = re.compile(r"(?i)^([a-z]{3,}?)((?:sd)?xl|pony|flux|v\d+(?:\.\d+)*|\d+(?:\.\d+)*)$")
# 모델 이름에 흔히 붙는 조각 — 이름이 하나도 안 나올 때 마지막으로 이 조각으로 찾는다
_PIECES = ("booru", "vision", "vis", "mix", "merge", "dream", "photo", "anime", "toon", "real", "diffusion", "portrait", "skin", "cinema")


def split_name(q: str) -> str:
    """붙여 쓴 이름을 띄어 쓴 꼴로: RealbooruXL · Realbooru_XL → Realbooru XL. 나눌 데가 없으면 그대로."""
    out = []
    for x in q.split():
        for y in _GLUE.sub(" ", x).split() if not re.fullmatch(r"v?\d+(\.\d+)+", x, re.I) else [x]:
            m = _TAILED.match(y)
            out += [m.group(1), m.group(2)] if m and not _COMMON.match(y) else [y]
    return " ".join(out)


def looser(q: str) -> list:
    """이름 그대로 0개일 때 다시 물을 말(가까운 것부터): 띄어 쓴 꼴 → 계열·판 번호 같은 흔한 말을 뺀 것 → 가장 긴 낱말 하나. 흔한 말뿐이면 없음."""
    apart = split_name(q)
    w = [x for x in apart.split() if not _COMMON.match(x)]
    out = [apart] + ([" ".join(w), max(w, key=len)] if w else [])
    return [x for x in dict.fromkeys(out) if x != q and (w or x != apart) and x.lower() != "real" and len(re.sub(r"[\W_]+", "", x)) >= 3]


def piece(q: str) -> list:
    """그래도 없을 때 마지막 한 번: 가장 긴 낱말 속의 흔한 조각(Realbooru → booru)."""
    w = max((x.lower() for x in split_name(q).split() if not _COMMON.match(x)), key=len, default="")
    return [p for p in _PIECES if len(p) >= 4 and p in w and len(w) >= len(p) + 3][:1]


def civitai_rows(o, kind: str, have: list, base_url: str) -> list:
    """항목 하나의 모양이 깨져 있으면 그 항목만 버린다."""
    items, out = o.get("items") if isinstance(o, dict) else None, []
    for it in items if isinstance(items, list) else []:
        try:
            r = _civitai_row(it, kind, have, base_url)
        except Exception:  # noqa — 남이 준 모양이라 무엇이 올지 모른다
            r = None
        if r:
            out.append(r)
    return out


def _civitai_row(it, kind: str, have: list, base_url: str):
    if not isinstance(it, dict) or it.get("mode") or minor(it) or CHILD_RX.search(" ".join([str(it.get("name"))] + [str(t) for t in it.get("tags") or []])):
        return None
    it = dict(it, modelVersions=[v for v in it.get("modelVersions") or [] if isinstance(v, dict) and not CHILD_RX.search(" ".join([str(v.get("name"))] + [str(f.get("name")) for f in v.get("files") or [] if isinstance(f, dict)]))])
    k = CIVITAI_TYPES.get(str(it.get("type") or ""))
    vers = [v for v in it.get("modelVersions") or [] if isinstance(v, dict) and _id(v.get("id")) and _civitai_file(v)]
    if not k or not vers or not _id(it.get("id")):
        return None
    # 버전마다 바탕 모델이 다르다 — 깔린 것과 맞는 버전이 있으면 그것을(그 안에서는 맨 앞 = 가장 새것), 돈 내고 먼저 받는 판은 뒤로
    rank = {True: 0, None: 1, False: 2}
    ver = min(vers, key=lambda v: (v.get("availability") == "EarlyAccess", rank[fit_all(lora_info.family_of_text(v.get("baseModel")) or UNKNOWN, have)]))
    f = _civitai_file(ver)
    raw = str(ver.get("baseModel") or "")
    fam = lora_info.family_of_text(raw)
    if k == "image" and (fam in VIDEO_FAMS or VIDEO_RX.search(raw)):
        k = "video"
    if kind != "auto" and k != kind:
        return None
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(str(f.get("downloadUrl") or "")).query))
    q = {x: y for x, y in q.items() if x in ("type", "format", "size", "fp")}
    st, vs = (x if isinstance(x, dict) else {} for x in (it.get("stats"), ver.get("stats")))
    up, down_, star = _int(st.get("thumbsUpCount")), _int(st.get("thumbsDownCount")) or 0, st.get("rating")
    rating = f"★{star:.1f} ({count_text(_int(st.get('ratingCount')))}명)" if isinstance(star, (int, float)) and star > 0 and st.get("ratingCount") else \
        f"좋아요 {count_text(up)}" + (f" ({round(up * 100 / (up + down_))}%)" if up + down_ else "") if up else ""
    kb = f.get("sizeKB")
    sha = str((f.get("hashes") or {}).get("SHA256") or "").lower() if isinstance(f.get("hashes"), dict) else ""
    nm = str(it.get("name") or "") + (" · " + str(ver["name"]) if ver.get("name") else "")
    r = _row("civitai", nm, k, fam, raw, have, str(f["name"]), "", _int(kb * 1024) or None if isinstance(kb, (int, float)) else None,
             _int(st.get("downloadCount")) if st.get("downloadCount") is not None else _int(vs.get("downloadCount")), rating,
             f"{base_url}/api/download/models/{_id(ver['id'])}" + ("?" + urllib.parse.urlencode(q) if q else ""),
             f"{base_url}/models/{_id(it.get('id'))}?modelVersionId={_id(ver['id'])}", sha if re.fullmatch(r"[0-9a-f]{64}", sha) else "")
    if ver.get("availability") == "EarlyAccess":
        r["notes"].append("먼저 받기(유료) 기간이라 막힐 수 있습니다")
    return r


# ---------------------------------------------------------------- 허깅페이스
def hf_path(query: str, kind: str) -> str:
    q = [("search", query), ("limit", "30"), ("sort", "downloads"), ("direction", "-1"), ("full", "true")]
    return "/api/models?" + urllib.parse.urlencode(q + ([("filter", "lora")] if kind == "lora" else []))


def _tags(o) -> list:
    t = o.get("tags")
    return [x for x in t if isinstance(x, str)] if isinstance(t, list) else []


def hf_kind(o: dict) -> str:
    """저장소가 무엇인가: lora·image·video, 그림·영상 모델이 아니면(글 두뇌 등) 빈 글."""
    rid, tags, pipe = str(o.get("id") or o.get("modelId") or ""), _tags(o), str(o.get("pipeline_tag") or "")
    if pipe and not re.search(r"image|video", pipe) or re.search(r"image-text-to-text|image-to-text|image-classification|image-segmentation|image-feature|video-classification|video-text", pipe):
        return ""
    fam = lora_info.family_of_text(rid.split("/")[-1])
    if "lora" in tags or any(t.startswith("base_model:adapter:") for t in tags) or LORA_RX.search(rid):
        return "lora"
    if "video" in pipe or fam in VIDEO_FAMS:
        return "video"
    return "image" if pipe or fam or any(t in tags for t in ("diffusers", "comfyui", "stable-diffusion", "diffusion-single-file")) else ""


def pick_file(files: list, rid: str, query: str, kind: str) -> tuple:
    """저장소 파일 목록 [{path, size, sha}] 에서 받을 하나 → (파일 | None, 알릴 말 또는 뺀 까닭)."""
    main = [f for f in files if f["path"].lower().endswith(EXTS)]
    if not main:
        return None, "모델 파일 없음"
    whole = [f for f in main if not SHARD_RX.search(f["path"])]
    if not whole:
        return None, "여러 조각으로 나뉨"
    body = [f for f in whole if not PART_DIR.search(f["path"]) and not PART_NAME.search(f["path"].rsplit("/", 1)[-1]) and not (kind != "lora" and DIFFUSERS.search(f["path"]))]
    if not body:
        return None, "한 파일로 된 본체 없음"
    body = [f for f in body if f["path"].lower().endswith(SAFE_EXT)] or body

    def stem(f):
        return re.sub(r"[\W_]+", "", SIZE_TAG.sub("", re.sub(r"\.\w+$", "", f["path"].rsplit("/", 1)[-1]).lower())) or "-"
    stems = {}
    for f in body:
        stems.setdefault(stem(f), []).append(f)
    if len(stems) > 1:                                 # 이름이 다른 모델이 여럿 — 찾는 말이나 저장소 이름과 맞는 하나가 있을 때만
        def flat(s):
            return re.sub(r"[\W_]+", "", s.lower())
        toks = [flat(x) for x in query.split() if len(flat(x)) > 1]
        hit = [s for s in stems if toks and all(t in s for t in toks)]
        same = [s for s in stems if s == flat(rid.split("/")[-1]) or s in flat(rid.split("/")[-1]) and len(s) > 5]
        if len(hit) == 1:
            stems = {hit[0]: stems[hit[0]]}
        elif len(same) == 1:
            stems = {same[0]: stems[same[0]]}
        else:
            return None, "파일이 여럿이라 하나로 정하지 못함"
    fs = next(iter(stems.values()))
    if len(fs) == 1:
        return fs[0], ""
    small = [f for f in fs if f["size"] and f["size"] <= FIT_CAP]
    if small:
        return max(small, key=lambda f: f["size"]), f"크기가 다른 파일 {len(fs)}개 가운데 24GB 안에서 가장 큰 것"
    known = [f for f in fs if f["size"]]
    return (min(known, key=lambda f: f["size"]), f"크기가 다른 파일 {len(fs)}개 가운데 가장 작은 것") if known else (None, "파일이 여럿인데 크기를 몰라 정하지 못함")


def smaller(files: list, f: dict) -> list:
    """같은 모델의 더 작은 판(크기만 다른 파일) — 공간이 모자랄 때 대신 권할 것. 큰 것부터 둘."""
    def stem(p):
        return re.sub(r"[\W_]+", "", SIZE_TAG.sub("", re.sub(r"\.\w+$", "", p.rsplit("/", 1)[-1]).lower()))
    s = [x for x in files if x is not f and x["size"] and f["size"] and x["size"] < f["size"] * 0.9 and x["path"].lower().endswith(SAFE_EXT) and not PART_DIR.search(x["path"]) and not SHARD_RX.search(x["path"])
         and stem(x["path"]) == stem(f["path"])]
    return sorted(s, key=lambda x: -x["size"])[:2]


def hf_row(o: dict, info: dict, kind: str, query: str, have: list, base_url: str) -> tuple:
    """(후보 | None, 뺀 까닭). info = 저장소 하나의 자세한 정보(blobs=true)."""
    d = dict(o, **{k: v for k, v in info.items() if v is not None})
    rid = str(d.get("id") or d.get("modelId") or "")
    k = hf_kind(d)
    if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", rid) or not k or kind != "auto" and k != kind or d.get("private") is True or d.get("disabled") is True:
        return None, "종류가 다름"
    files = []
    for s in d.get("siblings") or []:
        if isinstance(s, dict) and isinstance(s.get("rfilename"), str):
            lfs = s.get("lfs") if isinstance(s.get("lfs"), dict) else {}
            files.append({"path": s["rfilename"], "size": _int(s.get("size")) or _int(lfs.get("size")), "sha": str(lfs.get("sha256") or "").lower()})
    f, why = pick_file(files, rid, query, k)
    if f is None:
        return None, why
    card = d.get("cardData") if isinstance(d.get("cardData"), dict) else {}
    cb = card.get("base_model")
    bases = [x.split(":")[-1] for x in _tags(d) if x.startswith("base_model:")] + ([str(x) for x in cb] if isinstance(cb, list) else [str(cb)] if cb else [])
    names = [f["path"].rsplit("/", 1)[-1], rid.split("/")[-1]]
    fam, raw = "", ""
    for x in (bases + names if k == "lora" else names + bases):
        fam = lora_info.family_of_text(x.split("/")[-1])
        if fam:
            raw = x
            break
    likes = _int(d.get("likes"))
    r = _row("hf", rid, k, fam, raw or (bases[0] if bases else ""), have, names[0], f["path"], f["size"], _int(d.get("downloads")), f"좋아요 {count_text(likes)}" if likes else "",
             f"{base_url}/{rid}/resolve/main/" + "/".join(urllib.parse.quote(x) for x in f["path"].split("/")), f"{base_url}/{rid}", f["sha"] if re.fullmatch(r"[0-9a-f]{64}", f["sha"]) else "",
             gated=d.get("gated") not in (None, False, "false", ""))
    if why:
        r["notes"].append(why)
    r["smaller"] = [{"filename": x["path"].rsplit("/", 1)[-1], "url": f"{base_url}/{rid}/resolve/main/" + "/".join(urllib.parse.quote(y) for y in x["path"].split("/")), "size": x["size"], "size_text": size_text(x["size"]),
                     "sha256": x["sha"] if re.fullmatch(r"[0-9a-f]{64}", x["sha"]) else "", "folder": folder_of(k, fam, x["path"].rsplit("/", 1)[-1], x["path"])} for x in smaller(files, f)]
    return r, ""


# ---------------------------------------------------------------- 찾기
def search(query: str, kind: str, have: list, get, bases: dict, keys: dict, limit_sec: float = 24.0, scope: str = "", drop=None, seen_as=None) -> dict:
    """get(사이트, 경로) → (상태 또는 0, 객체). bases: 사이트 → 기준 주소. keys: 사이트 → 열쇠가 있나.
    돌려줌 {rows: 표에 보일 것(최대 3), seen: 살펴본 수, blocked: {사이트: 401·403}, down: [대답 없는 사이트], dropped: {까닭: 수}}"""
    kind, q, t0 = kind_of(kind, query), clean_query(query), time.time()
    rows, blocked, down, dropped, said, state = [], {}, [], {}, {}, {}
    ex = ThreadPoolExecutor(8)
    trace, loose, other_kind = [], "", False      # trace: 사이트에 무엇을 물어 무엇을 받았나(상태·줄 수 · 결정 38: 보낸 주소와 받은 몸 — 열쇠 없음)
    left = lambda: limit_sec * 0.75 - (time.time() - t0)      # noqa: E731

    def ask(site, path) -> tuple:
        """한 번 묻기. 바쁘다(429·5xx)·대답 없음이면 2초 쉬고 한 번 더."""
        for i in (0, 1):
            st, o = get(site, path)
            n = len(o.get("items") or []) if isinstance(o, dict) and isinstance(o.get("items"), list) else len(o) if isinstance(o, list) else 0
            trace.append({"site": site, "status": st, "got": n, **({"no_key": 1} if isinstance(o, dict) and o.get("_no_key") else {}), **(seen_as(site, path, st, o, n) if seen_as else {})})
            if i or not (st in (0, 429) or st >= 500) or left() < 4:
                break
            time.sleep(2)
        return st, o

    def civitai(word, kind=kind) -> tuple:
        """빈 쪽이면 다음 쪽까지(많아야 두 번 더) — 걸러지고 난 뒤 쓸 줄이 하나도 없을 때도."""
        path = civitai_path(word, kind, scope)
        st, o = ask("civitai", path)
        for _ in range(2):
            c = next_page(o) if st == 200 else ""
            if not c or left() < 3 or civitai_rows(o, kind, have, bases["civitai"]):
                break
            s2, o2 = ask("civitai", path + "&" + urllib.parse.urlencode({"cursor": c}))
            if s2 != 200:
                break
            o = o2
        return st, o

    def usable(lst, kind) -> list:
        """허깅페이스 목록에서 표에 올릴 수 있는 것(글 두뇌·종류가 다른 것·아동 표시는 뺀다)."""
        return [o for o in lst if isinstance(o, dict) and isinstance(o.get("id") or o.get("modelId"), str) and re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", str(o.get("id") or o.get("modelId") or "")) and not CHILD_RX.search(" ".join([str(o.get("id") or o.get("modelId"))] + _tags(o)))
                and hf_kind(o) and kind in ("auto", hf_kind(o))]

    def details(lst, kind, asked) -> list:
        """허깅페이스 저장소마다 받을 파일 하나를 정한 줄들(못 정한 까닭은 dropped 에)."""
        out, lst = [], usable(lst, kind)[:10]
        more = {ex.submit(get, "hf", "/api/models/" + str(o.get("id") or o.get("modelId")) + "?blobs=true"): o for o in lst}
        wait(more, timeout=max(1.0, limit_sec - (time.time() - t0)))
        for j, o in more.items():
            try:
                st, info = j.result(0) if j.done() else (0, None)
            except Exception:  # noqa
                st, info = 0, None
            try:
                r, why = hf_row(o, info if st == 200 and isinstance(info, dict) else {}, kind, asked, have, bases["hf"])
            except Exception:  # noqa — 이 저장소 하나의 모양이 깨져 있음. 나머지는 그대로
                r, why = None, "정보 모양이 이상함"
            if r:
                out.append(r)
            else:
                dropped[why] = dropped.get(why, 0) + 1
        return out

    try:
        if CHILD_RX.search(query) or CHILD_RX.search(q):      # 아동 낱말로는 사이트에 묻지도 않는다
            return {"query": q, "loose": "", "other_kind": False, "trace": [], "kind": kind, "rows": [], "seen": 0, "blocked": {}, "down": [], "dropped": {}, "said": {}, "down_text": [], "child": True}
        jobs = {ex.submit(civitai, q): "civitai", ex.submit(ask, "hf", hf_path(q, kind)): "hf"}
        wait(jobs, timeout=limit_sec * 0.75)
        got = {}
        for j, site in jobs.items():
            try:
                got[site] = j.result(0) if j.done() else (0, None)
            except Exception:  # noqa — 한 사이트가 안 되면 다른 사이트 것만으로
                got[site] = (0, None)
            st = got[site][0]
            if st != 200 and isinstance(got[site][1], dict) and got[site][1].get("_said"):
                said[site] = got[site][1]["_said"]
            if st in (401, 403):
                blocked[site] = st
            elif st != 200:
                down.append(site)
                state[site] = st
        if got["civitai"][0] == 200:
            rows += civitai_rows(got["civitai"][1], kind, have, bases["civitai"])
        rows += details(got["hf"][1] if got["hf"][0] == 200 and isinstance(got["hf"][1], list) else [], kind, q)
        near = [(w_, k_) for k_ in dict.fromkeys((kind, "auto")) for w_ in ([] if k_ == kind else [q]) + looser(q)] + [(w_, "auto") for w_ in piece(q)]      # 결정 38: 그 종류로 하나도 없으면 종류를 가리지 않고도(두뇌가 종류를 잘못 적었을 때)
        for word, kd in near if not rows and any(got[s][0] == 200 for s in got) else []:      # 결정 36: 표에 올릴 것이 하나도 없으면 되묻지 않고 비슷한 것을 찾는다
            if left() < 3:
                break
            jobs = {ex.submit(f_, *a_): s for s, f_, a_ in (("civitai", civitai, (word, kd)), ("hf", ask, ("hf", hf_path(word, kd)))) if got[s][0] == 200}
            wait(jobs, timeout=max(1.0, left()))
            for j, site in jobs.items():
                try:
                    st, o = j.result(0) if j.done() else (0, None)
                except Exception:  # noqa
                    st, o = 0, None
                if st == 200 and site == "civitai":
                    rows += civitai_rows(o, kd, have, bases["civitai"])
                elif st == 200 and isinstance(o, list):
                    rows += details(o, kd, word)
            if rows:
                other_kind, loose = kd != kind, word if word != q else ""
                break
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    toks = [re.sub(r"[\W_]+", "", x.lower()) for x in q.split()]

    def rel(r):
        t = re.sub(r"[\W_]+", "", (r["name"] + r["filename"] + r["base"] + r["base_raw"]).lower())
        return sum(1 for x in toks if x and x in t)
    whole = "".join(toks)
    named = (lambda r: len(whole) >= 6 and whole in re.sub(r"[\W_]+", "", (r["name"] + " " + r["filename"]).lower()))      # 이름을 콕 집어 말씀하신 것이 계열이 다르다고 표 밖으로 밀리지 않게
    rows.sort(key=lambda r: (not named(r), {True: 0, None: 1, False: 2}[r["fits"]], -rel(r), -(r["downloads"] or 0)))
    if drop:                                 # 「다른 후보」: 이미 받았거나 안 된 것은 뺀다
        rows = [r for r in rows if not drop(r)]
    seen = len(rows)
    rows = rows[:SHOW]
    for i, r in enumerate(rows, 1):
        r["n"] = i
        r["fit_text"] = {True: "지금 모델과 맞음", False: "지금 모델과 안 맞음", None: "맞는지 모릅니다"}[r["fits"]]
        if r["pickle"]:
            r["notes"].insert(0, r["ext"] + " 꼴만 있음 — safetensors 없음")
        if r["gated"]:
            r["notes"].insert(0, "배포자 동의가 필요한 모델")
    return {"query": q, "loose": loose if rows else "", "other_kind": bool(rows and other_kind), "asked_kind": kind, "trace": trace[:24], "kind": kind, "rows": rows, "seen": seen, "blocked": blocked, "down": down, "dropped": dropped, "said": said, "down_text": [down_text(s, state[s]) for s in down]}


_SCOPE = re.compile(r"account settings|content level|browsing|mature|nsfw|explicit|age[ -]?(verif|restrict|gate)|region|country|jurisdiction|polic(y|ies)|terms of|not available in|not permitted", re.I)
_KEYISH = re.compile(r"unauthori[sz]ed|api[ _-]?key|token|credential|log(ged)? ?in|sign ?in|authenticat", re.I)


def about_scope(said) -> bool:
    """사이트가 한 말이 열쇠 문제가 아니라 계정이 보는 범위·정책 이야기인가."""
    return bool(_SCOPE.search(str(said or ""))) and not _KEYISH.search(str(said or ""))


def down_text(site: str, st: int) -> str:
    lb = SITE_LABEL[site]
    return f"{lb} 가 지금은 너무 자주 물었다고 해서 빠졌습니다. 잠시 뒤 다시 찾아 주세요" if st == 429 else f"{lb} 쪽 고장(상태 {st})이라 빠졌습니다" if st >= 500 else f"{lb} 가 찾기를 받지 않아(상태 {st}) 빠졌습니다" if st else \
        f"{lb} 가 대답하지 않아 빠졌습니다"


def table_text(res: dict, have: list) -> str:
    """두뇌에게 줄 글(표는 화면에 이미 떠 있다)."""
    out = [f"「{res['query']}」 후보 {len(res['rows'])}개(지금 깔린 모델 계열: {', '.join(have) or UNKNOWN}). 아직 아무것도 받지 않았습니다."]
    if res.get("loose"):
        out.insert(0, f"「{res['query']}」 이름 그대로는 없어서 「{res['loose']}」 로 찾은 비슷한 것입니다.")
    if res.get("other_kind"):
        out.insert(0, "말씀하신 종류로는 없어서 종류를 가리지 않고 찾은 것입니다. 종류가 다르다는 것을 한 줄로 말씀드리세요.")
    for r in res["rows"]:
        out.append(f"{r['n']}번 {r['name']} | {r['site_label']} | {r['kind_label']} | 바탕 {r['base']} ({r['fit_text']}) | {r['size_text']} | 받은 수 {r['downloads_text']} | {r['rating_text']}" +
                   (" | " + " · ".join(r["notes"]) if r["notes"] else ""))
    out.append("이 표는 본부장님 화면에 번호 단추와 함께 이미 떠 있습니다. 표를 다시 쓰지 마세요. 본부장님 말씀이 받아 달라는 뜻이면 pick 에 번호를 적어 지금 바로 받고, 찾아만 달라는 뜻이면 표에서 고르시면 된다고 한 줄로만 말씀드리세요.")
    return "\n".join(out)
