# -*- coding: utf-8 -*-
"""「스스로 키우기」 찾기 — 허깅페이스 공개 API 로 두뇌·그림·영상 모델을 찾아 표로 만든다. 읽기만 하고 아무것도 받지 않는다.

- 첫 칸은 「허가 조건」: 한국에서 써도 되나 · 상업 사용 → 허가서로는 됩니다 / 된다고 적혀 있음 / 모름 / 안 됩니다.
  초록 「허가서로는 됩니다」 는 함께 든 허가 글이 앱에 넣어 둔 표준 원문(licence_text)과 똑같고, 남는 글도 다른 약관도 없고, 바탕 모델(base_model)도 모두 그럴 때만.
  허가 글이 없고 열린 이름표만 있으면 「된다고 적혀 있음」. 막는 문장을 못 찾은 것은 허락이 아니라 「모름」 이다. 문장 찾기(judge)는 「안 됩니다」 를 말할 때만 쓴다.
- 특정 모델을 적어 두거나 권하지 않는다. 차례는 사이트가 준 「받은 수」 차례 그대로.
- 접속은 web_search.Fetcher(내부망 거부·IP 고정), 그림·영상 저장소 읽기는 model_find 것을 그대로 쓴다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import struct
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait

import licence_text
import model_find as mf
import video_flow as vf
from web_search import Fetcher, html_to_text, origin_of

GB = 1024 ** 3
SHOW, LOOK = 5, 8                    # 표에 보이는 수 · 자세히 살펴보는 수
OS_ROOM = 8 * GB                     # 윈도우와 다른 프로그램 몫
DEPTH = 3                            # 바탕 모델을 따라 올라가는 층
KINDS = {"brain": "두뇌", "image": "그림 모델", "video": "영상 모델"}
YES, SAID, NO, UNK = "허가서로는 됩니다", "된다고 적혀 있음(허가서 글은 없음)", "안 됩니다", "모름"
NO_BASE = "바탕 모델 칸이 비어 있어 그쪽 허가는 보지 못했습니다"
RID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
QUANT = re.compile(r"(?<![A-Za-z0-9])((?:UD-)?(?:IQ\d(?:_[A-Z0-9]+)*|Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32))(?![A-Za-z0-9])", re.I)
SIDE = re.compile(r"mmproj|imatrix|dflash|draft|(^|/)mtp/", re.I)      # 본체가 아닌 곁 파일
QUICK = re.compile(r"distill|lightning|turbo|schnell|lightx|\d+[-_ ]?steps?\b|hyper", re.I)      # 적은 단계용으로 줄인 것
EXTRA = re.compile(r"(^|\.)(scaled_fp8|scale_weight|scale_input|weight_scale|input_scale|comfy_quant|scale_shift)$")      # 줄인 판이 덧붙이는 칸 — 있어도 같은 뼈대
FLOW_YES, FLOW_NO, FLOW_UNK = "맞음", "이 앱에 맞는 흐름이 아직 없음", "모름(파일 머리를 읽지 못함)"
SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)

# ---------------------------------------------------------------- 허가 조건
OPEN = {"apache-2.0", "mit", "mit-0", "bsd", "bsd-2-clause", "bsd-3-clause", "bsd-3-clause-clear", "isc", "zlib", "unlicense", "cc0-1.0", "cc-by-4.0", "cc-by-3.0", "cc-by-2.0", "bsl-1.0"}
LIC_FILE = re.compile(r"(^|/)[^/]*(licen[cs]e|copying)[^/]*$", re.I)
_KOREA = re.compile(r"\bkorea\b|\bkorean\s+(territor|market|users?|residents?|entit|persons?|compan)|대한민국|한국(?!어)", re.I)
_REGION = re.compile(r"territor(y|ies)|european union|\bEU\b|united kingdom|jurisdictions?|countr(y|ies)|regions?|지역|국가", re.I)
_EXCL = re.compile(r"exclud|exclusi(on|ve)\s+of|(not|n't)\s+(\w+\s+){0,3}(appl|include|licen|permit|grant|available|offer|use|authori)|other than|except|outside(\s+of)?\b|prohibit|restricted|제외|불가|금지", re.I)
_NC = re.compile(r"non[- ]?commercial|(not|no|never|without)\s+(\w+\s+){0,8}commercial|commercial\s+(use|purposes?|exploitation)\s+(\w+\s+){0,4}(not|prohibited|forbidden|requires?)|research\s+(purposes?\s+)?only|비상업|상업(적)?\s*(이용|사용)\S*\s*(금지|불가|할\s*수\s*없)", re.I)
_COND = re.compile(r"paid licen[cs]e|revenue|in excess of|exceed(s|ing)?\b|매출", re.I)      # 조건이 붙은 상업 문장(예: 매출이 얼마를 넘으면 유료) — 안 된다고도 된다고도 적지 않는다
# 준거법·관할 문장(「대한민국 법률에 따라 … 제외한다」)은 지역을 뺀 것이 아니다. 단, 쓰지 못한다는 말이 같이 있으면 지역 제외로 본다
_LAW = re.compile(r"govern(ed|ing)|\bconvention\b|laws?\s+of|choice[- ]of[- ]law|conflicts?\s+of\s+laws?|courts?\b|준거법|법률에\s*따|법원|관할|국제사법", re.I)
_USE = re.compile(r"(not|n't)\s+(\w+\s+){0,4}(apply|available|licensed|permitted|used?|offered|provided)\s+(\w+\s+){0,3}in\s+(the\s+)?(republic\s+of\s+|south\s+)?korea|(대한민국|한국)에서(는)?\s*(\S+\s+){0,2}(사용할|쓸|이용할)\s*수\s*없", re.I)      # 준거법 얘기와 한 문장이면 「한국에서 쓰지 못한다」 고 바로 이어 적은 것만
# 허가 글 말고 따로 든 약관: 이름으로 알 수 있는 것(OTHER)은 있기만 해도 초록이 없고, 그 밖의 글 파일(WRITING)은 읽어서 허가 얘기가 있거나 못 읽으면 초록이 없다
OTHER = re.compile(r"terms|polic(y|ies)|agreement|eula|notice|legal|restrict|condition|disclaimer|약관|허가|라이선스|许可|協議|协议", re.I)
WRITING = re.compile(r"(^[^/.]+|(^|/)[^/]+\.(md|markdown|txt|pdf|html?|rst|docx?|rtf|odt|hwpx?|tex))$", re.I)
PLAIN = re.compile(r"(^|/)(readme[^/]*|(merges|vocab|tokens?|requirements|imatrix[\w.-]*|calibration[\w.-]*|added_tokens|special_tokens|versions?)(\.txt)?|[^/]*(sha\d*sums?|md5(sums?)?|crc32|checksums?|quant_summary|tensor_types|allocation)[^/]*|\.git\w+|makefile|dockerfile)$", re.I)
PAPER = re.compile(r"(paper|report)[^/]*\.pdf$", re.I)      # 논문 — 읽을 수 없는 꼴이지만 약관이 아니다
DATA = re.compile(r"\.(gguf|safetensors|bin|pt|pth|onnx|ckpt|npz|npy|png|jpe?g|webp|gif|svg|mp4|wav|mp3|py|jinja|imatrix|dat|model|spm|msgpack|h5|parquet|csv)$", re.I)
README = re.compile(r"(^|/)readme[^/]*$", re.I)
# README 에서 허가·지역·상업 얘기로 보는 낱말. 「모름」 쪽 근거로만 쓴다(여기 걸리지 않았다고 초록이 되지 않는다)
_TALK = re.compile(r"licen[cs]|lizenz|non-?commerc|commercial(ly)?\s+(and\s+\w+\s+|or\s+\w+\s+)?(us|purpose|applic|exploit|deploy|product|entit|organi|licen|right|distribut)|commercialis|commercializ|comercial|territor|\bcountr(y|ies)\b|jurisdict|korea(?!n)|south korean|corée|european union|\bEU\b|sanction|embargo|prohibit|(may|must|shall)\s*not\s+(be\s+)?(us|access|download)|not\s+(be\s+)?(allowed|permitted|distribut|deploy|sell|sold|redistribut|resell|for sale)|research\s+(purposes?|use|only)|non-?profit\s+(us|purpose|only|organi)|acceptable use|terms (of|and)|use policy|royalt|revenue|monetiz|personal use|academic (use|purposes?)|evaluation (use|purposes?|only)|许可|許可|商用|商业|ライセンス|韩国|韓国|한국(?!어)|대한민국|상업|허가|라이선스|라이센스|약관", re.I)
_LNAME = re.compile(r"(the\s+)?(apache([- ]?(software\s+)?licen[cs]e)?[,\s-]*(version|v)?[\s-]*2(\.0)?(\s+licen[cs]e)?|mit(\s+licen[cs]e)?|bsd[- ][23][- ]clause(\s+licen[cs]e)?|cc[- ]by[- ]4\.0|cc0([- ]1\.0)?)(?![\w-])", re.I)
_SMALL = set("this these the a an model models weights weight code and all of our is are was been be released release licensed license licence licenses under see file files for details detail full text more in with same as original base upstream from it its by please refer to check which has have follows follow inherits inherited repository repo quantized quantization quantizations quant quants gguf ggufs version versions source open open-source open-weight distributed available published provided here link information name main fine-tuned fine-tune finetuned derivative derived series family both also permissive included upstream inheriting inherit inherits inherited retained credits governed based on section".split())
HOME = re.compile(r"https?://(www\.)?(apache\.org/licenses/LICENSE-2\.0(\.txt|\.html)?|opensource\.org/licen[cs]es?/(mit|apache-2\.0)(-license)?(\.php)?|choosealicense\.com/licenses/(mit|apache-2\.0)|spdx\.org/licenses/(MIT|Apache-2\.0)(\.html)?)/?", re.I)
BASES, DOCS = 24, 8              # 한 저장소에서 따라가 보는 바탕 · 읽는 허가 글. 넘치면 「모름」
_ONLY = re.compile(r"non[- ]?commercial\s+(\w+\s+){0,3}only|only\s+(\w+\s+){0,4}non[- ]?commercial|research\s+(purposes?\s+)?only|비상업", re.I)      # 조건 없이 비상업만
_NC_OK = re.compile(r"(?<!non-)(?<!non)(?<!non )commercial\s*(use|purposes?)?\s*(,|and|or|/|as well as)\s*(\w+\s+){0,2}non[- ]?commercial|non[- ]?commercial\s*(use|purposes?)?\s*(,|and|or|/)\s*commercial|not\s+limited\s+to[^.]{0,60}commercial|(?<!non-)(?<!non)(?<!non )commercial\s+(use|purposes?)\s+(is|are)\s+(?!not\b)(\w+\s+)?(allowed|permitted|granted)(?!\s+only)", re.I)


def sentences(text: str) -> list:
    t = re.sub(r"[ \t]*\n[ \t]*(?=\S)", " ", re.sub(r"\r", "", str(text or "")))
    return [s for s in (re.sub(r"[\s#*_>`]+", " ", x).strip() for x in re.split(r"(?<=[.;:!?])\s+|\n+", t)) if len(s) > 8]


def _one(s: str, rx) -> str:
    """원문 한 줄. 길면 걸린 낱말 둘레만."""
    s = mf._name(s, 100000)
    if len(s) <= 220:
        return s
    m = rx.search(s)
    a = max(0, (m.start() if m else 0) - 90)
    return ("…" if a else "") + s[a:a + 200].strip() + ("…" if a + 200 < len(s) else "")


def judge(lic: str, text: str | None) -> dict:
    """허가서 하나 → {korea, commerce, lines: [원문 한 줄], read}. text None = 읽지 못함."""
    lic = str(lic or "").strip().lower()
    out = {"korea": UNK, "commerce": UNK, "lines": [], "ko": [], "read": text is not None}
    if lic in OPEN and text is None:
        return dict(out, korea=SAID, commerce=SAID)
    if re.search(r"(^|-)nc(-|$)|non-?commercial", lic):
        out["commerce"] = NO
        out["ko"].append(f"허가서 이름({mf._name(lic, 40)})에 상업 사용을 막는 표시가 있습니다")
    part, mean, cond = None, None, None
    every = sentences(text or "")
    paid = next((s for s in every if _COND.search(s) and re.search(r"commercial|licen[cs]e|상업", s, re.I) and re.search(r"paid|revenue|매출", s, re.I)), None)      # 매출·유료 조건이 있는 허가서는 「안 된다」 고 잘라 말할 수 없다
    lead = ""
    for s in every:
        # 「다음 나라에서는 쓸 수 없다: 대한민국; …」 처럼 앞 문장이 막고 뒤에 나라를 늘어놓은 꼴
        listed = bool(lead and _KOREA.search(s) and not _LAW.search(s))
        lead = s if s.endswith(":") and _EXCL.search(s) and _REGION.search(s) else lead if s.endswith((";", ",")) or re.match(r"[-•*\d(]", s) else ""
        if out["korea"] != NO and (listed or _KOREA.search(s) and _EXCL.search(s) and (not _LAW.search(s) or _USE.search(s))):
            out["korea"] = NO
            out["lines"].append(_one(s, _KOREA))
            out["ko"].append("허가서에 한국을 뺀다는 문장이 있습니다")
        elif part is None and _REGION.search(s) and re.search(r"exclud|outside|does not apply|not (include|available|permitted)", s, re.I) and re.search(r"european union|\bEU\b|united kingdom|territor", s, re.I):
            part = _one(s, _REGION)
        if out["commerce"] != NO and _NC.search(s) and not _NC_OK.search(s):
            if _COND.search(s) or paid and not _ONLY.search(s):
                cond = cond or _one(paid or s, _COND)
                continue
            if re.search(r"shall mean|\bmeans\b|정의", s):        # 낱말 풀이보다 실제로 막는 문장을 보인다
                mean = mean or _one(s, _NC)
                continue
            out["commerce"] = NO
            out["lines"].append(_one(s, _NC))
            out["ko"].append("허가서에 상업 사용을 막는 문장이 있습니다")
    if cond and out["commerce"] != NO:            # 원문을 보이고 「모름」 으로 둔다
        out["lines"].append(cond)
        out["ko"].append("허가서에 상업 사용 조건(매출·유료)이 붙어 있습니다")
    elif mean and out["commerce"] != NO:
        out["commerce"] = NO
        out["lines"].append(mean)
        out["ko"].append("허가서에 상업 사용을 막는 문장이 있습니다")
    if part and out["korea"] != NO:             # 다른 지역을 뺀 문장 — 한국이 들어가는지는 사람이 봐야 한다
        out["lines"].append(part)
        out["ko"].append("허가서에 일부 지역을 뺀 문장이 있습니다. 한국도 빠지는지는 확인하지 못했습니다")
    if not out["ko"]:
        out["ko"].append("허가서를 읽었지만 된다거나 안 된다는 문장을 찾지 못했습니다" if out["read"] else "허가서가 없거나 읽지 못했습니다")
    return out


def worst(a: str, b: str) -> str:
    return next(x for x in (NO, UNK, SAID, YES) if x in (a, b))


def cant(s: dict) -> bool:
    return bool({UNK, NO} & {s["korea"], s["commerce"]})


HF_PAGE = re.compile(r"(?:huggingface\.co|hf\.co)/(?!(?:datasets|spaces|docs|papers|blog|collections|models|join|login|settings|organizations|enterprise|tasks|posts|learn|chat|new|api|pricing|terms-of-service|doc|exbert|front|course|assets|avatars)/)([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*[A-Za-z0-9])", re.I)
FROM = re.compile(r"\b(?:quanti[sz]\w*|convert\w*|deriv\w*|based|fine-?tun\w*|distill\w*|merge\w*|gguf\w*|version|made|built|base(?:\s+model)?)\W+(?:\w+\W+){0,4}?(?:from|of|on|is|:)\W*([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*[A-Za-z0-9])", re.I)


def others(text: str, rid: str) -> list:
    """소개 글에 적힌 다른 저장소 이름. 자기 저장소는 뺀다."""
    return [x for x in dict.fromkeys(HF_PAGE.findall(text) + FROM.findall(re.sub(r"[`*_\[\]]", "", text))) if x.lower() != rid.lower()]


def spare(text: str) -> str:
    """표준 원문에 없는 글 한 줄(화면에 보일 것). 읽을 수 없는 꼴이면 ""."""
    t = licence_text.left(text)
    return "" if "\x00" in t or t.count("\ufffd") > 3 or t.startswith("%PDF") else mf._name(t, 400)[:200].strip() + ("…" if len(t) > 200 else "")


def inside(text: str) -> dict | None:
    """모델 안에 든 허가서 글: 표준 원문 그대로면 None(더 볼 것 없음), 아니면 막는 문장이나 남는 글."""
    if licence_text.same(text) or text.strip().lower() in OPEN:
        return None
    j = judge("other", text)
    if NO not in (j["korea"], j["commerce"]):
        j.update(lines=j["lines"] or [x for x in [spare(text)] if x], ko=["허가서가 표준 원문과 달라 확인하지 못했습니다"])
    return j


def readme_talk(text: str, own: list) -> str:
    """README 의 허가·지역·상업 얘기 한 줄. 「이 모델은 아파치 2.0 허가서로 냈습니다」 같은 이름표 되풀이는 뺀다. own: 저장소·바탕 이름의 낱말."""
    t = re.sub(r"\A\ufeff?\s*---\n.*?\n---\s*(\n|$)", "", text.replace("\r", ""), count=1, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)|<img\b[^>]*>|</?[a-zA-Z][^<>]*>", " ", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    for ln in t.split("\n"):
        for s in sentences(ln) or [ln.strip()]:
            if not _TALK.search(s):
                continue
            rest = _LNAME.sub(" ", s)
            ws = [w.strip(".,:;!()[]*_`#>|\"'’-").lower() for w in rest.split()]
            if len(ws) <= 40 and all(not re.search(r"[^\W\d_]", w) or re.sub(r"['’]s$", "", w) in own or w in _SMALL or w in own for w in ws):
                continue
            return _one(s, _TALK)
    return ""


# ---------------------------------------------------------------- 이 컴퓨터
def total_memory() -> int:
    try:
        if os.name == "nt":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "avail", "tp", "ap", "tv", "av", "ae")]
            m = M()
            m.len = ctypes.sizeof(M)
            return int(m.total) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else 0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError, AttributeError):
        return 0


def image_room(comfy_dir: str) -> int:
    """그림 엔진이 켜질 때 쓸 자리 어림: 깔린 것 가운데 가장 큰 본체 + 가장 큰 글 인코더."""
    def big(*names):
        n = 0
        for d in names:
            for r, _d, fs in os.walk(os.path.join(comfy_dir, "models", d)):
                for f in fs:
                    if f.lower().endswith(mf.EXTS):
                        try:
                            n = max(n, os.path.getsize(os.path.join(r, f)))
                        except OSError:
                            pass
        return n
    return big("checkpoints", "diffusion_models", "unet") + big("text_encoders", "clip") if comfy_dir and os.path.isdir(comfy_dir) else 0


def free_disk(path: str) -> int:
    p = os.path.abspath(path or ".")
    while not os.path.isdir(p) and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return 0


def big(n) -> str:
    return mf.size_text(n) if n else "모름"


def ctx_text(n) -> str:
    return UNK if not n else f"약 {n / 10000:.0f}만" if n >= 100000 else f"약 {n / 10000:.1f}만".replace(".0만", "만") if n >= 10000 else f"{n:,}"


# ---------------------------------------------------------------- 찾기
class Finder:
    def __init__(self, base: str, timeout=12.0, memory=0, comfy_dir="", image_gb=0.0, disk_dir="", limit=24.0):
        self.base = str(base or "https://huggingface.co").rstrip("/")
        u = urllib.parse.urlsplit(self.base)
        # 진짜 사이트에는 예외를 주지 않는다(내부망 검사·IP 고정 그대로). 설정에 다른 주소를 적은 때(시험)만 그 출처 하나를 연다
        self.comfy_dir, self.heads, self.hlock = comfy_dir, {}, threading.Lock()
        self.f = Fetcher("https://invalid.invalid/" if (u.hostname or "") == "huggingface.co" else self.base, timeout)
        self.own = origin_of(u)
        self.limit, self.memory = limit, int(memory) or total_memory()
        self.image = int(image_gb * GB) if image_gb else image_room(comfy_dir)
        self.disk = free_disk(disk_dir)
        self.lic: dict = {}
        self.solo: dict = {}
        self.infos: dict = {}
        self.mdisk = free_disk(os.path.join(comfy_dir, "models")) if comfy_dir else 0      # 그림·영상은 그림 엔진 폴더의 디스크에 받는다
        self.skip, self.cap = set(), 0       # 「다른 것」: 이미 보인 저장소 · 「더 작은 것」: 이 크기까지
        self.t0 = time.time()

    def room(self) -> int:
        return max(0, self.memory - OS_ROOM - self.image) if self.memory else 0

    def get(self, path: str, loose=False):
        """(상태 또는 0, 본문 글). 끝까지 받지 못했거나 끝까지인지 알 수 없는 글은 읽지 못한 것으로 친다. loose: 끊기면 모양이 깨져 저절로 드러나는 것(JSON)."""
        try:
            _u, st, ct, b = self.f.get(path if re.match(r"https?://", path) else self.base + path)
            if st != 200:
                return st, ""
            if b.cut and not (loose and b.cut == "open"):
                return 206, ""
            return st, html_to_text(b, ct)[1] if "html" in ct else b.decode("utf-8", "replace")
        except Exception:  # noqa — 막힌 주소·끊김·http.client 의 여러 오류
            return 0, ""

    def json(self, path: str):
        st, t = self.get(path, True)
        try:
            return st, json.loads(t) if st == 200 else None
        except ValueError:
            return 0, None

    # ---------- 허가 조건
    def info(self, rid: str):
        st, o = self.json(f"/api/models/{rid}?blobs=true")
        self.infos[rid] = o if st == 200 and isinstance(o, dict) else None
        return self.infos[rid]

    def licence(self, rid: str) -> dict:
        """저장소와 그 바탕 모델들의 허가 조건을 모은 것 {korea, commerce, name, lines, ko, why}. 이번에 제대로 읽은 저장소 정보로만 본다(목록의 이름표로는 보지 않는다).
        바탕 = 바탕 모델 칸 + 소개 글에 적힌 다른 저장소. 바탕의 바탕도 같다. 보지 않고 남은 것이 하나라도 있으면 「모름」."""
        if rid in self.lic:
            return self.lic[rid]
        r, bases, told = self.alone(rid, 0)
        seen, names, extra = {rid.lower()}, [], []
        todo = [(b, 1, False) for b in bases] + [(b, 1, True) for b in told]
        while todo:
            if NO == r["korea"] == r["commerce"]:
                break                                 # 더 나빠질 것이 없다
            if UNK == r["korea"] == r["commerce"]:    # 이미 「모름」 — 소개 글에만 적힌 것은 결과를 바꾸지 못한다
                todo = [x for x in todo if not x[2]]
                if not todo:
                    break
            todo.sort(key=lambda x: x[2])             # 칸에 적힌 바탕을 먼저 — 소개 글에만 적힌 것은 바탕이 아닐 수도 있어 「안 됩니다」 대신 「모름」 까지만
            b, deep, soft = todo.pop(0)
            if b.lower() in seen:
                continue
            seen.add(b.lower())
            ahead = [x for x, d, _s in todo[:6] if x not in self.solo and RID.fullmatch(x) and d <= DEPTH]
            if ahead and b not in self.solo and time.time() - self.t0 < self.limit:      # 뒤따를 것까지 한꺼번에 읽어 둔다(하나씩 읽으면 표가 늦게 뜬다)
                with ThreadPoolExecutor(6) as ex:
                    list(ex.map(lambda x: self.alone(x, 1), dict.fromkeys(ahead + ([b] if RID.fullmatch(b) and deep <= DEPTH else []))))
            if not RID.fullmatch(b) or deep > DEPTH or len(seen) > BASES + 1 or time.time() - self.t0 > self.limit:
                s, more, tell = {"korea": UNK, "commerce": UNK, "lines": [], "ko": ["바탕이 된 모델의 허가서를 다 확인하지는 못했습니다"], "why": [f"바탕 모델 {mf._name(b)}: 허가서를 확인하지 못함"]}, [], []
            else:
                s, more, tell = self.alone(b, deep)
            if soft and cant(s):
                s = {"korea": UNK, "commerce": UNK, "lines": [f"소개 글에 적힌 다른 저장소: {mf._name(b, 120)}"], "ko": ["소개 글에 다른 저장소가 적혀 있는데 바탕으로 삼은 것인지, 그 허가가 어떤지 확인하지 못했습니다"], "why": s["why"]}
            (extra if soft else names).append(mf._name(b, 60))
            todo += [(x, deep + 1, soft) for x in more] + [(x, deep + 1, True) for x in tell]
            r.update(korea=worst(r["korea"], s["korea"]), commerce=worst(r["commerce"], s["commerce"]), lines=r["lines"] + s["lines"], ko=list(dict.fromkeys(r["ko"] + s["ko"])), why=r["why"] + s["why"])
        r["lines"] = list(dict.fromkeys(r["lines"]))
        got, few = {r["korea"], r["commerce"]}, lambda v: ", ".join(v[:3]) + (f" 외 {len(v) - 3}곳" if len(v) > 3 else "")
        who = f"바탕 모델 {few(names)}" + (f", 소개 글에 적힌 {few(extra)}" if extra else "") if names else f"소개 글에 적힌 {few(extra)}"
        if got == {YES}:
            r["ko"] = ["허가서 글이 표준 원문과 같은 것만 확인했습니다. 소개 글의 조건까지 다 본 것은 아니니 고객 일에 쓰시기 전에 원래 사이트에서 확인해 주세요", f"{who} 의 허가서 글도 표준 원문과 같습니다" if names or extra else NO_BASE]
        elif got == {SAID}:
            r["ko"] = ["올린 사람이 적은 이름표만 보고 적은 것입니다", f"{who} 의 이름표나 허가서 글까지 읽었습니다" if names or extra else NO_BASE]
        else:                                         # 막는 까닭을 먼저
            r["ko"] = sorted(r["ko"], key=lambda x: not re.search(r"뺀다는|막는 (문장|표시)이", x))
        self.lic[rid] = r
        return r

    def alone(self, rid, depth) -> tuple:
        """(저장소 하나만의 허가 조건, 바탕 모델 칸, 소개 글에 적힌 다른 저장소). 여러 후보가 같은 바탕을 쓰므로 바탕은 한 번만 읽는다."""
        if depth and rid in self.solo:
            r, bases, told = self.solo[rid]
            return dict(r), bases, told
        o = self.infos[rid] if rid in self.infos else self.info(rid)
        if o is None or not isinstance(o.get("siblings"), list):
            return {"korea": UNK, "commerce": UNK, "name": "", "lines": [], "ko": [("바탕이 된 모델의 " if depth else "") + "허가서를 읽지 못했습니다"], "why": [f"{rid}: 읽지 못함"]}, [], []
        card = o.get("cardData") if isinstance(o.get("cardData"), dict) else {}
        cb = card.get("base_model")
        bases = [str(x) for x in (cb if isinstance(cb, list) else [cb]) if x] + [t.split(":")[-1] for t in mf._tags(o) if t.startswith("base_model:")]
        bases = [b for b in dict.fromkeys(bases) if b != rid]
        r = self.terms(rid, o, card, depth, [rid, *bases])
        got = (r, bases, r.pop("others"))
        if depth:
            self.solo[rid] = got
        return dict(r), bases, got[2]

    def terms(self, rid, o, card, depth, own) -> dict:
        """그 저장소 하나의 허가 조건. 초록은 「확인된 표준 원문 그대로」 하나뿐이고, 하나라도 걸리면 「모름」, 막는 문장이 확실하면 「안 됩니다」."""
        raw = card.get("license")
        ids = [str(x).strip().lower() for x in (raw if isinstance(raw, list) else [raw]) if x] + [t[8:].strip().lower() for t in mf._tags(o) if t.startswith("license:")]
        ids = list(dict.fromkeys(ids))
        named = str(card.get("license_name") or "").strip()
        if named and named.lower() not in OPEN:
            ids.append(named.lower())                 # 이름표는 열려 있어도 따로 지은 이름이 있으면 그 글을 봐야 한다
        is_open = bool(ids) and all(x in OPEN for x in ids)
        docs, all_read = self.docs(rid, o, card, not is_open)
        out = {"korea": YES, "commerce": YES, "lines": [], "ko": []}

        def add(j):
            for k in ("korea", "commerce"):
                out[k] = worst(out[k], j[k])
            out["lines"] += [x for x in j["lines"] if x not in out["lines"]]
            out["ko"] += [x for x in j["ko"] if x not in out["ko"]]

        def unk(why, line=""):
            add({"korea": UNK, "commerce": UNK, "lines": [line] if line else [], "ko": [why]})
        if not is_open:
            for x in ids or [""]:
                add(judge("other" if x in OPEN else x, "\n\n".join(t for _n, t in docs) if docs else None))
        elif docs:
            wiped = list(dict.fromkeys(x for _n, t in docs for x in licence_text.wiped(t)))
            for n, t in docs:
                if not licence_text.same(t):
                    j = judge("other", t)
                    if NO in (j["korea"], j["commerce"]) or j["lines"]:
                        add(j)
                    unk("함께 든 허가서 글이 표준 원문과 달라 확인하지 못했습니다", "" if j["lines"] else spare(t))
            kinds = {licence_text.same(t) for _n, t in docs} - {""}
            if set(ids) != kinds:
                unk("허가서 이름표와 함께 든 허가 글이 서로 달라 확인하지 못했습니다")
        elif all_read:
            add({"korea": SAID, "commerce": SAID, "lines": [], "ko": []})
            if len(ids) > 1:
                unk("허가서 이름표가 여럿이라 어느 것인지 확인하지 못했습니다")
        if not all_read:
            add({"korea": UNK, "commerce": UNK, "lines": [], "ko": ["함께 든 허가 글을 다 읽지는 못했습니다"] if docs else ["허가서가 있다고 적어 둔 곳을 읽지 못했습니다"] if is_open else []})
        names = [s["rfilename"] for s in o["siblings"] if isinstance(s, dict) and isinstance(s.get("rfilename"), str)]
        named_so = [n for n in names if not LIC_FILE.search(n) and not README.search(n) and not DATA.search(n) and OTHER.search(n.rsplit("/", 1)[-1])]
        for n in named_so[:DOCS]:                     # 따로 든 약관: 막는 문장이 확실하면 「안 됩니다」, 아니면 「모름」
            t = self.read(f"/{rid}/resolve/main/" + urllib.parse.quote(n))
            j = judge("other", t) if t else None
            if j and (NO in (j["korea"], j["commerce"]) or j["lines"]):
                add(j)
            unk(f"다른 약관 파일({mf._name(n.rsplit('/', 1)[-1], 40)})이 따로 들어 있습니다", "" if not t or j["lines"] or "\x00" in t or t.startswith("%PDF") else mf._name(re.sub(r"\s+", " ", t[:2000]), 400)[:160])
        for k, x in card.items():
            if re.match(r"licen[cs]e_(?!name$|link$)", str(k), re.I) and x:
                unk("허가 이름표 옆에 따로 적은 조건이 있습니다", mf._name(f"{k}: {x}", 400)[:160])
        found = []
        if any(k.startswith("extra_gated") for k in card):
            unk("받기 전에 동의할 조건이 따로 적혀 있습니다", mf._name(str(card.get("extra_gated_prompt") or ""), 400)[:160])
        if out["korea"] in (YES, SAID) or out["commerce"] in (YES, SAID):      # README 는 「모름」 쪽 근거로만
            own_w = {w for x in own for w in [x.lower(), *re.split(r"/", x.lower()), *re.split(r"[/_\s-]+", x.lower())] if w}
            plain = [n for n in names if WRITING.search(n) and n not in named_so and not LIC_FILE.search(n) and not README.search(n) and not PLAIN.search(n) and not PAPER.search(n) and not DATA.search(n)]
            rd = [n for n in names if README.search(n)]
            for n in rd + plain:
                t = self.read(f"/{rid}/resolve/main/" + urllib.parse.quote(n)) if n not in plain[DOCS:] and n not in rd[DOCS:] else None
                line = readme_talk(t, own_w) if t and not t.startswith("%PDF") else ""
                side = re.search(r"\A\ufeff?\s*---\n.*?^(licen[cs]e_(?!name\b|link\b)\w+\s*:.*?)$.*?\n---", (t or "").replace("\r", ""), re.S | re.M | re.I) if README.search(n) else None
                line = line or (mf._name(side[1], 200) if side else "")
                found += others(t or "", rid) if README.search(n) else []
                what = "모델 소개 글" if README.search(n) else f"함께 든 글({mf._name(n.rsplit('/', 1)[-1], 40)})"
                if line:
                    unk(what + "에 따로 적은 허가 얘기가 있습니다", line)
                elif t is None or t.startswith("%PDF"):
                    unk(what + "을 읽지 못했습니다")
                if UNK == out["korea"] == out["commerce"]:
                    break
        if is_open and docs and wiped:                # 견줄 때 지운 저작권 줄도 사람이 볼 수 있게 그대로
            out["lines"].append("견줄 때 뺀 저작권 줄: " + mf._name(" / ".join(wiped), 100000)[:900])
        pre = "바탕이 된 모델의 " if depth else ""
        state = worst(out["korea"], out["commerce"])
        why = f"{'바탕 모델 ' if depth else ''}{rid}: " + {YES: "허가서 글이 표준 원문과 같음", SAID: "허가서 글 없이 이름표만 있음", NO: "막는 문장이나 표시가 있음"}.get(state, "허가서를 읽었지만 확인하지 못함" if docs else "허가서가 없거나 읽지 못함")
        return {"korea": out["korea"], "commerce": out["commerce"], "name": mf._name(named or " + ".join(ids), 40), "others": list(dict.fromkeys(found)), "lines": [(f"[바탕 모델 {rid}] " if depth else "") + x for x in out["lines"]], "ko": [x if x.startswith("바탕") else pre + x for x in out["ko"]], "why": [why]}

    def read(self, path: str) -> str | None:
        """글 파일 하나. 못 읽었거나 잘렸으면 None(빈 파일은 "")."""
        if time.time() - self.t0 > self.limit:
            return None
        st, t = self.get(path)
        return t if st == 200 else None

    def docs(self, rid, o, card, need) -> tuple:
        """([(이름, 글)], 다 읽었나). need: 열린 이름표가 아니라 글이 꼭 있어야 하는 저장소."""
        names = [s["rfilename"] for s in o["siblings"] if isinstance(s, dict) and isinstance(s.get("rfilename"), str) and LIC_FILE.search(s["rfilename"])]
        names.sort(key=lambda n: (n.count("/"), len(n)))
        urls = [(n, f"/{rid}/resolve/main/" + urllib.parse.quote(n)) for n in names]
        link = str(card.get("license_link") or "").strip()
        if HOME.fullmatch(link):
            link = ""                                 # 허가서를 만든 곳의 원문 주소 — 이름표를 되풀이한 것
        if re.match(r"https?://", link):
            u = urllib.parse.urlsplit(link)
            if (u.hostname or "").endswith("huggingface.co"):
                link = u.path.replace("/blob/", "/resolve/")
            urls.append(("license_link", link))
        elif link and re.fullmatch(r"[\w./ -]{1,120}", link) and ".." not in link:
            urls.append(("license_link", f"/{rid}/resolve/main/" + urllib.parse.quote(link)))
        elif link:
            return [], False
        if not urls and need:
            urls = [("LICENSE", f"/{rid}/resolve/main/LICENSE")]
        got, ok, done = [], len(urls) <= DOCS, set()
        for n, x in urls[:DOCS]:
            if x in done:
                continue
            done.add(x)
            t = self.read(x)
            if t and t.strip():
                got.append((n, t))
            else:
                ok = False
        return got, ok

    # ---------- 한 줄
    def quants(self, o) -> list:
        """[{q, size, shard}] 큰 것부터. 같은 판 이름이 여럿이면 이름이 가장 짧은 파일."""
        by = {}
        for s in o.get("siblings") or []:
            n = s.get("rfilename") if isinstance(s, dict) else None
            if not isinstance(n, str) or not n.lower().endswith(".gguf") or SIDE.search(n):
                continue
            m = QUANT.findall(n.rsplit("/", 1)[-1]) or QUANT.findall(n)
            if not m:
                continue
            size = mf._int(s.get("size")) or mf._int((s.get("lfs") or {}).get("size") if isinstance(s.get("lfs"), dict) else None) or 0
            sh = SHARD.search(n)
            g = by.setdefault(m[-1].upper(), {})
            k = SHARD.sub("", n) if sh else n
            e = g.setdefault(k, {"q": m[-1], "size": 0, "shard": bool(sh)})
            e["size"] += size
        top = max((e["size"] for g in by.values() for e in g.values()), default=0)      # 본체에 견주어 아주 작은 것(8% 밑)은 곁 파일이다 — 실제 저장소에서 66MB 짜리 「F16」 이 나옴
        by = [{k: e for k, e in g.items() if e["size"] >= top * 0.08} for g in by.values()]
        out = [min(g.items(), key=lambda kv: (kv[1]["shard"], len(kv[0])))[1] for g in by if g]
        return sorted(out, key=lambda e: -e["size"])

    @staticmethod
    def need(size) -> int:
        return int(size * 1.1) + 2 * GB if size else 0

    def fit(self, size, media=False) -> tuple:
        """(올라가나, 글). media: 그림·영상은 그림 엔진이 쓰는 것이라 그 자리를 따로 빼지 않는다."""
        if not size or not self.memory:
            return None, UNK
        n = self.need(size)
        if media:
            return (True, "올라갈 듯(크기로 어림)") if n <= self.memory - OS_ROOM else (False, f"안 올라갈 듯({big(n - self.memory + OS_ROOM)} 모자람, 크기로 어림)")
        if n <= self.room():
            return True, "올라갈 듯(크기로 어림)"
        if n <= self.memory - OS_ROOM:
            return False, "두뇌만 켜면 올라갈 듯(그림 엔진과 같이는 어려움, 크기로 어림)"
        return False, f"안 올라갈 듯({big(n - self.memory + OS_ROOM)} 모자람, 크기로 어림)"

    def base_row(self, rid, o, size, media=False, biggest=0) -> dict:
        lic = self.licence(rid)
        ok, t = self.fit(biggest or size, media)
        return {"id": rid, "name": mf._name(rid, 90), "page": f"{self.base}/{rid}", "licence": lic, "size": size, "size_text": big(size), "fits": ok, "fit_text": t,
                "disk": self.mdisk if media else self.disk, "disk_short": max(0, size - (self.mdisk if media else self.disk)) if size and (self.mdisk if media else self.disk) else 0, "downloads_text": mf.count_text(mf._int(o.get("downloads"))),
                "date": str(o.get("createdAt") or "")[:10] if re.match(r"\d{4}-\d\d-\d\d", str(o.get("createdAt") or "")) else UNK, "gated": o.get("gated") not in (None, False, "false", ""), "notes": []}

    def brain_row(self, o: dict, want="") -> dict | None:
        rid = str(o.get("id") or o.get("modelId") or "")
        qs = self.quants(o)
        if not RID.fullmatch(rid) or not qs and o.get("siblings"):
            return None
        pool = [q for q in qs if not q["shard"]] or qs
        small = [q for q in pool if not re.search(r"F16|F32", q["q"], re.I)] or pool
        q = next((x for x in qs if want and x["q"].lower() == want.lower()), None) or next((x for x in small if self.fit(x["size"])[0] and (not self.cap or x["size"] <= self.cap)), None) or (small[-1] if small else None)
        r = self.base_row(rid, o, q["size"] if q else 0)
        g = o.get("gguf") if isinstance(o.get("gguf"), dict) else {}
        tpl, files = str(g.get("chat_template") or ""), o.get("siblings")
        eye = any(isinstance(s, dict) and "mmproj" in str(s.get("rfilename")).lower() for s in files or [])
        r.update(kind="brain", quant=q["q"] if q else "", pull=f"hf.co/{rid}" + (f":{q['q']}" if q else ""), ctx=mf._int(g.get("context_length")) or 0,
                 ctx_text=ctx_text(mf._int(g.get("context_length"))), vision=UNK if not files else "읽는다고 적혀 있음" if eye else "읽는다는 표시 없음", tools=UNK if not tpl else "쓴다고 적혀 있음" if re.search(r"\btools\b", tpl) else "쓴다는 표시 없음",
                 others=[f"{x['q']} {big(x['size'])}" for x in qs if x is not q][:4], sizes=[f"{x['q']} {big(x['size'])}" for x in qs],
                 no_such=want if want and qs and not any(x["q"].lower() == want.lower() for x in qs) else "")
        if q and q["shard"]:
            r["notes"].append("여러 조각으로 나뉜 파일이라 두뇌 엔진이 못 받을 수 있습니다")
        return r

    # ---------- 영상: 앱이 가진 흐름에 파일만 바꿔 끼우면 도는가
    def part(self, url: str, a: int, b: int) -> bytes:
        """파일의 앞 조각만. 옮겨 가는 주소마다 같은 검사(web_search.Fetcher.check)를 거친다."""
        cur = url if re.match(r"https?://", url) else self.base + url
        for _ in range(5):
            u, pinned = self.f.check(cur)
            c = self.f._conn(u, pinned)
            try:
                c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers={"User-Agent": "chaseonu-app", "Range": f"bytes={a}-{b}"})
                r = c.getresponse()
                if r.status in (301, 302, 303, 307, 308):
                    cur = urllib.parse.urljoin(cur, r.getheader("Location") or "")
                    continue
                if r.status == 200 and a:                 # 조각을 모르는 곳 — 앞에서부터 그만큼만 읽고 끊는다
                    r.read(a)
                return r.read(b - a + 1) if r.status in (200, 206) else b""
            finally:
                c.close()
        return b""

    def head(self, where: str) -> dict | None:
        """safetensors 머리(칸 이름 → 모양). where: 이 컴퓨터의 파일 경로 또는 주소. 못 읽으면 None."""
        with self.hlock:
            if where in self.heads:
                return self.heads[where]
        try:
            if os.path.isfile(where):
                with open(where, "rb") as f:
                    n = struct.unpack("<Q", f.read(8))[0]
                    raw = f.read(n) if n < 32 << 20 else b""
            else:
                first = self.part(where, 0, 7)
                n = struct.unpack("<Q", first)[0]
                raw = self.part(where, 8, 7 + n) if n < 32 << 20 else b""
            o = json.loads(raw.decode("utf-8"))
            h = {re.sub(r"^(model\.)?(diffusion_model\.)?", "", k): tuple(v.get("shape") or ()) for k, v in o.items() if k != "__metadata__" and isinstance(v, dict)}
        except Exception:  # noqa — 막힘·끊김·safetensors 가 아님
            h = None
        with self.hlock:
            self.heads[where] = h or None
        return h or None

    def flows(self) -> list:
        """앱이 가진 영상 흐름에서 바꿔 끼울 수 있는 자리: [{set, mode, label, keys: [(열쇠, 지금 파일)]}] — 모두 video_models.json 에서."""
        out = []
        for name in vf.models()["sets"]:
            keys = [m for m in vf.set_files(name) if m["folder"] == "diffusion_models"]
            mode = next((k for k, v in vf.MODES.items() if v["set"] == name and v["steps"] >= 20), "")
            if keys and mode:
                out.append({"set": name, "mode": mode, "label": vf.MODES[mode]["label"], "files": keys})
        return out

    def ref(self, m: dict) -> dict | None:
        p = os.path.join(self.comfy_dir, "models", m["folder"], vf.base_name(m["path"])) if self.comfy_dir else ""
        return self.head(p if p and os.path.isfile(p) else f"/{m['repo']}/resolve/{m['revision']}/" + urllib.parse.quote(m["path"]))

    def swap(self, rid: str, o: dict) -> tuple:
        """(맞음 | 없음 | 모름, {set, mode, files: [{key, url, name, bytes, sha256}], quick} | None). 이름이 아니라 파일 머리의 칸 이름과 모양이 지금 모델과 모두 같을 때만 「맞음」."""
        got = []
        for s in o.get("siblings") or []:
            n, lfs = s.get("rfilename") if isinstance(s, dict) else None, s.get("lfs") if isinstance(s, dict) and isinstance(s.get("lfs"), dict) else {}
            size = mf._int(s.get("size")) or mf._int(lfs.get("size")) or 0 if isinstance(s, dict) else 0
            if isinstance(n, str) and n.lower().endswith(".safetensors") and size and not mf.PART_DIR.search(n) and not mf.PART_NAME.search(n.rsplit("/", 1)[-1]) and not mf.SHARD_RX.search(n) and not mf.LORA_RX.search(n):
                got.append({"path": n, "bytes": size, "sha256": str(lfs.get("sha256") or "").lower()})
        unk = False
        for fl in self.flows():
            top = max(m["bytes"] for m in fl["files"])
            pinned = {m["sha256"] for m in fl["files"]} | {vf.base_name(m["path"]).lower() for m in fl["files"]}
            near = [f for f in got if top * 0.2 < f["bytes"] < top * 2.2 and f["sha256"] not in pinned and f["path"].rsplit("/", 1)[-1].lower() not in pinned]
            if len(fl["files"]) == 1:
                sets = [[f] for f in near if not re.search(r"high|low", f["path"], re.I)]
            else:                                     # 앞 절반·뒤 절반을 맡는 짝
                flat = lambda p: re.sub(r"high|low", "*", p.lower())      # noqa: E731
                sets = [[h, l] for h in near if "high" in h["path"].lower() for l in near if "low" in l["path"].lower() and flat(l["path"]) == flat(h["path"])]
            sets.sort(key=lambda s: (bool(QUICK.search(rid + s[0]["path"])), not self.fit(max(f["bytes"] for f in s), True)[0], -s[0]["bytes"]))
            for s in sets[:3]:
                bad = None
                for m, f in zip(fl["files"], s):
                    a, b = self.ref(m), self.head(f"/{rid}/resolve/main/" + urllib.parse.quote(f["path"]))
                    if a is None or b is None:
                        bad = unk = True
                        break
                    if any(b.get(k) != v for k, v in a.items() if not EXTRA.search(k)) or any(k not in a and not EXTRA.search(k) for k in b):
                        bad = True
                        break
                if not bad:
                    who = re.sub(r"[^A-Za-z0-9._-]", "_", rid.split("/")[-1])[:50]
                    return FLOW_YES, {"set": fl["set"], "mode": fl["mode"], "label": fl["label"], "quick": bool(QUICK.search(rid + s[0]["path"])), "files": [
                        {"key": m["key"], "url": f"{self.base}/{rid}/resolve/main/" + urllib.parse.quote(f["path"]), "name": (who + "__" + re.sub(r"[/\\]", "_", f["path"]))[-110:].lstrip("._-"), "bytes": f["bytes"], "sha256": f["sha256"]} for m, f in zip(fl["files"], s)]}
        return (FLOW_UNK if unk else FLOW_NO), None

    def roots(self) -> list:
        """앱이 쓰는 영상 모델의 바탕 저장소들 — 그 모델을 고친 판이 흐름에 맞을 가능성이 크다."""
        out = []
        for fl in self.flows():
            m = fl["files"][0]
            card = (self.info(m["repo"]) or {}).get("cardData") or {}
            cb = card.get("base_model")
            flat = re.sub(r"[\W_]+", "", vf.base_name(m["path"]).lower())

            def close(b):
                ts = [re.sub(r"\W+", "", x) for x in re.split(r"[-_]", b.split("/")[-1].lower())]
                ts = [re.sub(r"^a(?=\d+b$)", "", x) for x in ts if x]
                return sum(x in flat for x in ts) / max(1, len(ts))
            bs = [str(b) for b in (cb if isinstance(cb, list) else [cb]) if b and RID.fullmatch(str(b))]
            if bs:
                out.append(max(bs, key=close))
        return list(dict.fromkeys(out))

    def video_rows(self, lst: list, q: str) -> list:
        """영상 후보: 찾은 것 + 지금 모델을 고친 판들. 흐름에 맞는 것이 먼저, 그 안에서는 받은 수 차례."""
        ex = ThreadPoolExecutor(LOOK)
        try:
            if not RID.fullmatch(q):
                for b in list(ex.map(lambda b: self.json("/api/models?" + urllib.parse.urlencode([("filter", "base_model:" + b)] + ([("search", q)] if q else []) + [("sort", "downloads"), ("direction", "-1"), ("limit", "30")]))[1], self.roots())):
                    lst = lst + [o for o in b or [] if isinstance(o, dict) and RID.fullmatch(str(o.get("id") or "")) and "lora" not in mf._tags(o) and not mf.LORA_RX.search(str(o["id"])) and not mf.CHILD_RX.search(str(o["id"]))][:12]
            seen = {}
            for o in lst:
                if o["id"] not in self.skip:
                    seen.setdefault(o["id"], o)

            def look(o):
                d = dict(o, **(self.info(o["id"]) or {}))
                return d, *self.swap(o["id"], d)
            jobs = [ex.submit(look, o) for o in seen.values()]
            wait(jobs, timeout=self.limit)
            got = [j.result(0) for j in jobs if j.done() and j.exception() is None]
            got.sort(key=lambda x: ({FLOW_YES: 0, FLOW_UNK: 1, FLOW_NO: 2}[x[1]], -(mf._int(x[0].get("downloads")) or 0)))
            out = []
            for d, flow, sw in got[:SHOW]:
                r = self.video_row(d, flow, sw, q)
                if r:
                    out.append(r)
            return out
        finally:
            ex.shutdown(wait=False, cancel_futures=True)

    def video_row(self, o, flow, sw, q=""):
        rid = str(o["id"])
        fs = sw["files"] if sw else []
        h, why = (None, "") if sw else mf.hf_row(o, {}, "video", q, [], self.base)
        r = self.base_row(rid, o, sum(f["bytes"] for f in fs) or (h or {}).get("size") or 0, True, max((f["bytes"] for f in fs), default=0))
        r.update(kind="video", quant=" + ".join(urllib.parse.unquote(f["url"].rsplit("/", 1)[-1]) for f in fs) or (h or {}).get("filename") or "", pull=rid, ctx=0, ctx_text="해당 없음", vision="해당 없음", tools="해당 없음", others=[],
                 file=None, flow=flow, swap=sw)
        if sw and sw["quick"]:
            r["notes"].append("빨리 뽑으려고 줄인 모델이라 이 앱의 방식으로는 그림이 덜 나올 수 있습니다")
        return r

    def media_row(self, o: dict, kind: str, query: str) -> dict | None:
        if kind == "video":
            return self.video_row(o, *self.swap(str(o.get("id")), o), query)
        rid = str(o.get("id") or o.get("modelId") or "")
        h, why = mf.hf_row(o, {}, kind, query, [], self.base)
        if h is None and why == "종류가 다름" or not RID.fullmatch(rid):
            return None
        r = self.base_row(rid, o, (h or {}).get("size") or 0, True)
        r.update(kind=kind, quant=(h or {}).get("filename") or "", pull=rid, ctx=0, ctx_text="해당 없음", vision="해당 없음", tools="해당 없음", others=[],
                 file={k: h.get(k) for k in ("url", "folder", "filename", "sha256", "size")} if h else None)
        r["notes"] += (h or {}).get("notes") or ([why] if why else [])
        return r

    def row(self, o, kind, query="", want=""):
        r = self.brain_row(o, want) if kind == "brain" else self.media_row(o, kind, query)
        self.say(r)
        return r

    def say(self, r):
        """알릴 것(동의·디스크)을 붙인다."""
        if r and r["gated"]:
            r["notes"].insert(0, "만든 곳의 동의를 받아야 내려받을 수 있는 모델")
        if r and r["disk_short"]:
            r["notes"].insert(0, f"디스크가 {big(r['disk_short'])} 모자랍니다(남은 공간 {big(r['disk'])})")

    def path(self, kind, q, limit=30):
        a = [("search", q)] if q else []
        a += [("filter", "gguf")] if kind == "brain" else [] if q else [("pipeline_tag", "text-to-image" if kind == "image" else "text-to-video")]
        return "/api/models?" + urllib.parse.urlencode(a + [("sort", "downloads"), ("direction", "-1"), ("limit", str(limit))])

    def one(self, model: str, kind="brain") -> dict:
        """이름 하나(비교 카드용). 저장소를 못 읽으면 row None."""
        self.t0 = time.time()
        m = re.fullmatch(r"(?:https?://)?(?:hf\.co/|huggingface\.co/)?(" + RID.pattern + r")(?::([A-Za-z0-9._-]+))?", model or "")
        o = self.info(m.group(1)) if m else None
        return {"row": self.row(o, kind, "", m.group(2) or "") if o else None, **self.place()}

    def place(self) -> dict:
        return {"memory": self.memory, "image_room": self.image, "room": self.room(), "disk": self.disk}

    def find(self, kind: str, query: str) -> dict:
        self.t0 = time.time()
        kind = kind if kind in KINDS else "brain"
        q = mf.clean_query(query)
        if kind == "brain":
            q = re.sub(r"\s+", " ", re.sub(r"두뇌|언어|LLM|올라마|요즘|최신|좋은|새로운|새|추천", " ", q, flags=re.I)).strip()
        out = {"kind": kind, "query": q, "rows": [], "status": 200, **self.place()}
        if mf.CHILD_RX.search(q):
            return out
        ex = ThreadPoolExecutor(LOOK)
        try:
            if RID.fullmatch(q):
                o = self.info(q)
                lst = [o] if o else []
                full = True
            else:
                st, lst = self.json(self.path(kind, q))
                out["status"], full = st, False
                lst = [o for o in lst or [] if isinstance(o, dict) and RID.fullmatch(str(o.get("id") or "")) and not mf.CHILD_RX.search(str(o["id"])) and o.get("private") is not True and
                       (mf.hf_kind(o) == kind if kind != "brain" else not re.search(r"embedding|similarity|classification|speech|audio|text-to-(image|video)|image-to-(image|video)|feature|ranking", str(o.get("pipeline_tag") or ""))) and str(o["id"]) not in self.skip][:LOOK]

            if kind == "video":
                out["rows"] = [r for r in self.video_rows(lst, q) if not self.say(r)]
                lst = []

            def work(o):
                return self.row(o if full else dict(o, **(self.info(o["id"]) or {})), kind, q)
            jobs = [ex.submit(work, o) for o in lst]
            wait(jobs, timeout=max(1.0, self.limit + 6))
            for j in jobs:                            # 사이트가 준 차례(받은 수) 그대로
                try:
                    r = j.result(0) if j.done() else None
                except Exception:  # noqa — 저장소 하나의 모양이 깨짐
                    r = None
                if r:
                    out["rows"].append(r)
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        if self.cap:                                  # 더 작은 것을 찾으신 때: 그 크기까지만
            out["rows"] = [r for r in out["rows"] if 0 < r["size"] <= self.cap]
        out["rows"] = out["rows"][:SHOW]
        for i, r in enumerate(out["rows"], 1):
            r["n"] = i
        return out


def place_line(d: dict) -> str:
    if not d.get("memory"):
        return "이 컴퓨터 메모리를 읽지 못해 올라가는지는 모릅니다."
    if d.get("kind") in ("image", "video"):
        return f"이 컴퓨터 메모리 {d['memory'] / GB:.0f}GB 에서 윈도우 몫 {OS_ROOM // GB}GB를 뺀 {big(d['memory'] - OS_ROOM)} 로 어림했습니다."
    return f"이 컴퓨터 메모리 {d['memory'] / GB:.0f}GB 에서 윈도우 몫 {OS_ROOM // GB}GB" + (f"와 그림 엔진 자리 {big(d['image_room'])}" if d.get("image_room") else "") + f"를 뺀 {big(d['room'])} 로 어림했습니다."


def lic_text(l: dict) -> str:
    return f"한국 {l['korea']} · 상업 {l['commerce']}"


def table_text(d: dict) -> str:
    """두뇌가 읽을 글(표는 화면에 이미 떠 있다)."""
    if not d["rows"]:
        return "허깅페이스가 대답하지 않아 찾지 못했습니다." if d.get("status") != 200 else (f"「{d['query']}」 이름으로는 찾지 못했습니다." if d.get("query") else "조건에 맞는 것을 찾지 못했습니다.") + " 짧은 영어 이름으로 다시 찾거나, 못 찾았다고 말씀드리세요."
    out = [f"{KINDS[d['kind']]} 후보 {len(d['rows'])}개({'앱의 흐름에 맞는 것 먼저' if d['kind'] == 'video' else '최근 많이 받은 차례'}). " + place_line(d) + " 아직 아무것도 받지 않았습니다."]
    for r in d["rows"]:
        out.append(f"{r['n']}번 {r['pull']} | 허가: {lic_text(r['licence'])}({r['licence']['name'] or '허가서 이름 없음'}) | {r['quant'] or '판 모름'} {r['size_text']} | {r['fit_text']}" +
                   (f" | 기억 {r['ctx_text']} · 사진 {r['vision']} · 도구 {r['tools']}" if d["kind"] == "brain" else f" | 앱의 흐름: {r['flow']}" if r.get("flow") else "") + f" | 받은 수 {r['downloads_text']} | {r['date']}")
        if r["licence"]["lines"]:
            out.append("  허가서 원문: " + r["licence"]["lines"][0])
    out.append("허가 칸은 허가서 글이나 이름표만 본 것입니다. 소개 글의 조건까지 다 본 것은 아니니, 허가를 말씀드릴 때는 고객 일에 쓰시기 전에 원래 사이트에서 확인하시라고 꼭 함께 말씀드리세요.")
    out.append("이 표는 본부장님 화면에 이미 떠 있으니 다시 쓰지 마세요. 줄마다 비교 단추가 있습니다. 어느 것을 비교해 볼지 한 줄로 여쭈세요. 도구 이름은 말하지 마세요." if d["kind"] != "video" else
               "이 표는 본부장님 화면에 이미 떠 있으니 다시 쓰지 마세요. 시험해 보라고 하셨으면 흐름이 「맞음」 인 것 하나로 바로 brain_compare(kind=video) 를 부르세요. 「맞음」 이 없으면 지금 시험할 수 있는 것이 없다고 그대로 말씀드리세요. 도구 이름은 말하지 마세요.")
    return "\n".join(out)
