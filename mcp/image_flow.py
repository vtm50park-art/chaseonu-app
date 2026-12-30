# -*- coding: utf-8 -*-
"""11판 그림 흐름 손보기 — 흐름 파일이 무엇이든(Z-Image·Flux 2·SDXL …) 화면 비율·LoRA·글 칸·시드를 맞춘다. 네트워크·파일 안 씀.

- 비율 6종 표(64 의 배수, 약 1메가픽셀). SDXL·Flux·Z-Image 가 두루 쓰는 크기라 모델을 가리지 않고 하나로 고정한다.
- 잠재 크기 칸 = 이름에 Empty…Latent 가 든 노드 + 뽑기 노드의 latent_image 가 가리키는 노드(width·height 칸이 있을 때).
  width·height 가 숫자가 아니라 다른 노드(PrimitiveInt·ResolutionSelector 등)에서 오는 줄이어도 그 자리에 숫자를 바로 넣는다.
  Flux2Scheduler·ModelSamplingFlux 는 같은 크기로, LatentUpscale·ImageScale·CLIPTextEncodeSDXL 은 원래 배율을 지켜 같이 바꾼다.
- 못 찾으면 막지 않고 False 를 돌려준다(부른 쪽이 원래 크기로 그리고 사실대로 적음).
"""
from __future__ import annotations

import math
import re

RATIOS = ("9:16", "16:9", "3:4", "4:3", "1:1", "21:9")
SIZES = {"1:1": (1024, 1024), "3:4": (896, 1152), "4:3": (1152, 896), "9:16": (768, 1344), "16:9": (1344, 768), "21:9": (1536, 640)}
# 원래 흐름이 512 급(SD 1.5)·2048 급이면 그 급을 지킨다(그 밖은 모두 위 1메가픽셀 표)
SIZES_HALF = {"1:1": (512, 512), "3:4": (448, 576), "4:3": (576, 448), "9:16": (384, 704), "16:9": (704, 384), "21:9": (768, 320)}
SIZES_2K = {k: (w * 2, h * 2) for k, (w, h) in SIZES.items()}
TRUST = ("9:16", "16:9", "3:4", "4:3", "21:9")      # 그림 턴이면 믿는 숫자(1:1 은 다른 뜻이 흔해 빠짐)
NEAR = {"2:3": "3:4", "3:2": "4:3", "4:5": "3:4", "5:4": "4:3", "9:21": "9:16", "1:2": "9:16", "2:1": "16:9", "9:18": "9:16", "18:9": "16:9", "16:10": "16:9",
        "10:16": "9:16", "7:9": "3:4", "9:7": "4:3", "5:7": "3:4", "7:5": "4:3", "21:10": "21:9"}
TALL, WIDE = ("9:16", "3:4"), ("16:9", "4:3", "21:9")


# ---------------------------------------------------------------- 비율 말 알아듣기
# 이 규칙은 그림을 그리는 턴에서만 쓴다. 그때는 말씀에 든 비율 숫자(9:16·16:9·3:4·4:3·21:9, 9/16, 1080x1920)를 믿고 모델이 고른 값을 덮는다.
# 빼는 것은 숫자에 바로 붙은 꼴뿐: 앞에 붙은 시각·성경 이름·점수, 뒤에 붙은 승패 말·「…에」(시각). 1:1 만은 「1:1 로 그려」「1:1 비율」 처럼 분명할 때만.
_KO = r"(?<![가-힣])"
_PAIR = re.compile(r"(?<![\d.:/])(\d{1,2})\s*(:|：|∶|대|[xX×]|/)\s*(\d{1,2})(?![\d.:/]|\s*(?:cm|센치|분기|장|명|개|번|층))")
_PIXEL = re.compile(r"(?<![\d.])(\d{3,4})\s*(?:[xX×*]|대)\s*(\d{3,4})(?!\d)")
_WH = re.compile(r"가로\s*(?:가\s*)?(\d{1,2})\s*,?\s*세로\s*(?:가\s*)?(\d{1,2})|세로\s*(?:가\s*)?(\d{1,2})\s*,?\s*가로\s*(?:가\s*)?(\d{1,2})")
_NOT = re.compile(r"^\s*(?:비율|화면|사이즈|크기|형|사진|그림)?\s*(?:로|으로|는|은|이|가)?\s*(?:말고|말구|아니|아닌|빼고|싫)")
_NAMED = re.compile(r"^\s*(?:의\s*)?(?:비율|사이즈|크기|화면|규격)")
_DO = r"(?:넓게|길게|크게|꽉\s*차게|한\s*장|두\s*장|\d\s*장|[세네넉]\s*장|하나|다시|바꿔|바꾸|변경|그려|그리|그린|뽑아|뽑|만들어|띄워|보내|부탁|해\s*(?:줘|주|봐|라)|가\s*(?:줘|자)|해$)"
_TO_DRAW = re.compile(r"^\s*(?:으?로)(?:만|도|요)?\s*(?:$|[.,!?~]|" + _DO + ")")
_VERB = re.compile(r"^\s*(?:으?로)\s*(?:\S+\s+)?(?:그려|그리|그린|뽑아|띄워)")
_BARE = re.compile(r"^\s*(?:$|[.,!?~]|(?:그림|사진|이미지|세로|가로|이랑|랑|와|과|하고|에서|한\s*장|두\s*장|\d\s*장|하나|둘|씩|다시|도)(?![가-힣]{3}))")
_BEFORE = re.compile(r"(?:오전|오후|아침|저녁|새벽|밤|낮|정오|시계|시각|시간|스코어|점수|"
                     r"(?:창세기|출애굽기|레위기|민수기|신명기|여호수아|사사기|룻기|사무엘[상하]?|열왕기[상하]?|역대[상하]?|욥기|시편|잠언|전도서|아가|이사야|예레미야|에스겔|다니엘|호세아|"
                     r"마태|마가|누가|요한(?:일서|이서|삼서|계시록)?|사도행전|로마서|고린도[전후]서|갈라디아서|에베소서|빌립보서|골로새서|데살로니가[전후]서|디모데[전후]서|디도서|빌레몬서|"
                     r"히브리서|야고보서|베드로[전후]서|유다서|계시록)(?:복음)?(?:서)?)\s*$")
_AFTER = re.compile(r"^\s*(?:(?:으?로)?\s*(?:아깝게\s*|겨우\s*|크게\s*|또\s*)?(?:이기|이겼|이긴|졌|진\s|지고|비겼|비긴|역전|승리|패배|무승부)|에(?!\s*(?:맞|딱|서)))")
_NOISE = re.compile(r"섞|배합|희석|과외|상담|대화|문의|미팅|면담|레슨|수업|경쟁|매칭|맞춤|격자|환율")      # 1:1 과 짐작 비율(2:3 등)에만
# 「미드폼용 · 숏폼용 · SNS용」 처럼 쓸 곳만 말씀하셔도 비율이 정해진다
_USE = r"\s*(?:용|비율|사이즈|크기|규격|에\s*(?:올|쓸|넣)|으?로\s*(?:쓸|올릴))"
_STRONG = (("16:9", re.compile(r"(?:미드\s*폼|롱\s*폼|유튜브\s*(?:영상|본편)?|(?<![가-힣])(?:TV|티비|발표|피피티|(?i:ppt)))" + _USE + r"|유튜브\s*썸네일|썸네일\s*용")),
           ("1:1", re.compile(r"(?:(?i:sns)|에스엔에스|인스타(?:그램)?(?:\s*피드)?|카드\s*뉴스|프로필\s*사진)" + _USE)),
           ("9:16", re.compile(r"(?:(?:숏|쇼트|숏트)\s*폼|(?:인스타(?:그램)?\s*)?(?:스토리|릴스)|휴대폰\s*배경\s*화면|핸드폰\s*배경\s*화면)" + _USE)),
           ("1:1", re.compile(r"(?:정사각|정방)(?:형)?\s*(?=$|[.,!?~]|으?로(?![가-힣])|비율|사이즈|크기|화면|그림|사진|이미지|한\s*장|하나)|(?i:\bsquare\s+(?:image|format|ratio|frame)\b)")),
           ("9:16", re.compile(_KO + r"(?:유튜브\s*)?(?:쇼츠|숏츠|숏폼|릴스|틱톡|인스타\s*스토리)\s*(?:용|비율|사이즈|크기|화면|규격|버전|배경|표지|커버|만들|에\s*(?:올|쓸|넣)|으?로\s*(?:$|[.,!?~]|" + _DO + r")|$|[,.!~])|"
                               r"(?i:youtube\s*shorts|\bvertical\s+(?:image|video|photo|format|ratio)\b)")),
           ("21:9", re.compile(_KO + r"영화\s*(?:(?:화면|스크린)\s*)?(?:비율|사이즈|크기)|" + _KO + r"영화\s*(?:용\s*(?:$|[.,!?~]|으로)|로\s*(?:그려|뽑아))|" + _KO + r"영화\s*화면(?:으로|처럼|같이)|시네마스코프|울트라\s*와이드|(?i:cinemascope|ultra[- ]?wide)")))
_THING = r"(?:\s*(?:비율|사이즈|크기|화면|사진|그림|이미지|형|샷|컷|버전|배경|영상|포스터|한\s*장|하나|다시|수정|배너)|\s*[.,!?~]|\s*$|로(?:만|도|요)?\s*(?:$|[.,!?~]|" + _DO + "))"
# 「세로 여자 사진」「세로로 여자 그려 줘」 — 사이에 낱말이 껴도 그림 말로 이어지면. 줄무늬·세로로 정리·세로로 선 것은 아님
_NOTDIR = r"(?!줄|무늬|획|선(?!명)|결(?!과)|쓰기|세로|가로|정리|나열|배열|읽|쓰|누|눕|서\s|서서|선\s|긴|그어|갈라|놓|걸|접|자른|잘린|늘어|세워|난\s|된\s|찢)"
_PICT = r"(?:사진|그림|이미지|샷|컷|포스터|배경|한\s*장|그려|뽑아|띄워|만들어)"
_FARTHER = r"\s+" + _NOTDIR + r"(?:[^\s,.!?]+\s+){0,4}?" + _PICT + r"|로\s+" + _NOTDIR + r"(?:[^\s,.!?]+\s+){0,4}?" + _PICT
_WEAK = (("9:16", re.compile(_KO + r"(?<!가로 )세로(?:" + _THING + "|" + _FARTHER + ")")),
         ("16:9", re.compile(_KO + r"가로(?:" + _THING + "|" + _FARTHER + ")|" + _KO + r"와이드\s*(?:비율|화면|샷|컷|로\s*(?:$|[.,!?~]|" + _DO + r"))|(?i:\bwidescreen\b)")))
# 비율 같아 보이지만 다른 뜻일 수도 있는 말 → 모델이 칸을 비웠을 때만
_SOFT = (("9:16", re.compile(_KO + r"(?<!가로 )세로로(?!\s*(?:줄|누|눕|서|선|긴|그어|갈라|놓|걸|접|자|늘어|세워|난|된|찢))|" + _KO + r"(?:쇼츠|숏츠)로")),
         ("16:9", re.compile(_KO + r"가로로(?!\s*(?:줄|누|눕|긴|그어|갈라|놓|걸|접|자|늘어|난|된|찢))")),
         ("21:9", re.compile(_KO + r"영화\s*(?:처럼|같은|같이|느낌|스타일|장면|톤|풍)|시네마틱")))


def norm_ratio(v) -> str:
    """「9:16」「9：16」「9대16」「4:5」「1080x1920」 → 여섯 가지 중 하나. 모르면 빈 글."""
    t = str(v or "")
    m = _PIXEL.search(t)
    if m:
        r = int(m.group(1)) / max(1, int(m.group(2)))
        k = min(SIZES, key=lambda x: abs(math.log(r * int(x.split(":")[1]) / int(x.split(":")[0]))))
        return k if abs(math.log(r * int(k.split(":")[1]) / int(k.split(":")[0]))) < 0.08 else ""
    m = _PAIR.search(t)
    if not m:
        return ""
    k = f"{int(m.group(1))}:{int(m.group(3))}"
    return k if k in SIZES else NEAR.get(k, "")


def _said(rx, text):
    return [m for m in rx.finditer(text) if not _NOT.match(text[m.end():])]


def ratios_in(text: str) -> tuple:
    """사용자 말에 든 비율 (분명한 숫자, 뜻이 하나인 말, 세로·가로, 짐작). 「말고」 가 붙은 것은 뺀다."""
    t = str(text or "")
    nums, soft = [], []
    for m in _said(_PAIR, t):
        r, sep, rest = norm_ratio(m.group(0)), m.group(2), t[m.end():]
        if not r:
            continue
        k = m.group(1).lstrip("0") + ":" + m.group(3).lstrip("0")
        if _NAMED.match(rest) or (sep != "/" and _VERB.match(rest)):
            nums.append(r)
        elif _BEFORE.search(t[:m.start()]) or _AFTER.match(rest):
            continue
        elif k in TRUST:
            if sep in ":：∶대" or _TO_DRAW.match(rest) or (sep == "/" and k in ("9:16", "16:9", "21:9") and not re.match(r"\s*(?:일|생일|까지|행사|날|자\s)", rest)):
                nums.append(r)
        elif sep == "/" or _NOISE.search(re.split(r"[,.!?\n]", rest)[0][:12]) or (sep not in ":：∶" and not _TO_DRAW.match(rest)):
            continue
        elif _TO_DRAW.match(rest) or _BARE.match(rest):
            nums.append(r)
        else:
            soft.append(r)
    for m in _said(_PIXEL, t):
        r = norm_ratio(m.group(0))
        if r:
            nums.append(r)
    for m in _WH.finditer(t):
        w, h = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        r = norm_ratio(f"{w}:{h}")
        if r:
            nums.append(r)
    strong = [r for r, rx in _STRONG if _said(rx, t)]
    weak = [r for r, rx in _WEAK if _said(rx, t)]
    return nums, strong, weak, soft + [r for r, rx in _SOFT if _said(rx, t)]


def pick_ratio(text: str, arg, before: str = "") -> str:
    """쓸 비율. 분명히 말씀하신 비율 > 모델이 고른 값 > 비율 같아 보이는 말 > 바로 앞 그림(다시 그리기) > 빈 글(그림 도구가 사람 3:4 · 그 밖 1:1)."""
    a = norm_ratio(arg)
    nums, strong, weak, soft = ratios_in(text)
    if a and a in nums + strong:              # 「9:16 이랑 16:9 하나씩」 — 부를 때마다 다른 값
        return a
    if nums:
        return nums[-1]
    if strong and not (strong == ["21:9"] and weak and weak[-1] in TALL):
        return strong[0]
    if weak:                                   # 「세로로」 — 모델이 3:4 를 골랐으면 그것도 세로다
        side = TALL if weak[-1] in TALL else WIDE
        return a if a in side else weak[-1]
    return a or (soft[0] if soft else before)


_FILL = re.compile(r"비율|사이즈|크기|화면|버전|이번엔|이번에는|그럼|그러면|좀|다시|한\s*번|더|한\s*장|하나|바꿔|바꾸|변경|그려|뽑아|만들어|띄워|보내|부탁(?:해|드려)?|해\s*(?:줘|주세요|봐)|줘|주세요|주라|요|"
                   r"으?로|도|만|[\s.,!?~]")


def only_ratio(text: str) -> bool:
    """말이 비율뿐인 짧은 부탁인가(「9:16」「세로로」「16:9 로 다시」) — 바로 앞이 그림일 때 그림 부탁으로 본다."""
    t = str(text or "").strip()
    if not t or len(t) > 30 or "?" in t or "？" in t or not any(ratios_in(t)[:3]):      # 「4:3?」 은 물음이다
        return False
    t = _PIXEL.sub("", _PAIR.sub("", t))
    t = re.sub(r"(?:유튜브\s*)?(?:쇼츠|숏츠|숏폼|릴스)(?:용)?|세로(?:형)?|가로(?:형)?|정사각(?:형)?|영화(?=\s*(?:화면\s*)?비율)|말고", "", t)
    return not _FILL.sub("", t)


# ---------------------------------------------------------------- 흐름 읽기
def _nodes(wf):
    return {str(k): n for k, n in wf.items() if isinstance(n, dict) and isinstance(n.get("inputs"), dict)}


def _is_link(v):
    return isinstance(v, list) and len(v) == 2 and not isinstance(v[0], (list, dict)) and isinstance(v[1], int) and not isinstance(v[1], bool)


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _resolve_num(ns, v, side):
    """숫자 또는 숫자를 주는 노드(value·int·number …)에서 온 숫자. 모르면 None."""
    for _ in range(8):
        if _num(v) is not None:
            return v
        if not _is_link(v) or str(v[0]) not in ns:
            return None
        src, inp = ns[str(v[0])], ns[str(v[0])]["inputs"]
        if "aspect_ratio" in inp and _num(inp.get("megapixels")) is not None:      # ResolutionSelector: 메가픽셀만 알면 급을 안다
            return math.sqrt(float(inp["megapixels"])) * 1024
        v = next((inp[k] for k in ("value", side, "int", "number", "Number", "INT") if k in inp), None)
        if v is None:
            nums = [x for x in src["inputs"].values() if _num(x) is not None]
            v = nums[0] if len(nums) == 1 else None
    return None


def samplers(wf) -> list:
    """뽑기 노드 — (번호, 노드). KSampler 류는 model·positive 를 바로, SamplerCustomAdvanced 는 guider 를 통해 갖는다."""
    return [(k, n) for k, n in _nodes(wf).items() if "latent_image" in n["inputs"]]


def _guide(ns, n):
    g = n["inputs"].get("guider")
    return ns.get(str(g[0]), n) if _is_link(g) else n


_LATENT_RX = re.compile(r"(?i)empty.*latent|latent.*empty")
_SAME = ("Flux2Scheduler", "ModelSamplingFlux")
_SCALED = ("LatentUpscale", "ImageScale", "CLIPTextEncodeSDXL")


def latent_nodes(wf) -> list:
    ns = _nodes(wf)
    out = [k for k, n in ns.items() if _LATENT_RX.search(str(n.get("class_type") or "")) and "width" in n["inputs"] and "height" in n["inputs"]]
    for _k, n in samplers(wf):
        v = n["inputs"].get("latent_image")
        k = str(v[0]) if _is_link(v) else ""
        if k in ns and k not in out and "width" in ns[k]["inputs"] and "height" in ns[k]["inputs"] and \
                not any(x in ns[k]["inputs"] for x in ("samples", "pixels", "image")):
            out.append(k)
    return out


def set_size(wf, ratio: str):
    """흐름의 잠재 크기를 ratio 로. 돌려줌 (가로, 세로) — 크기 칸을 못 찾으면 None(흐름은 그대로)."""
    ns, keys = _nodes(wf), latent_nodes(wf)
    if not keys or ratio not in SIZES:
        return None
    first = ns[keys[0]]["inputs"]
    ow, oh = _resolve_num(ns, first["width"], "width"), _resolve_num(ns, first["height"], "height")
    side = math.sqrt(ow * oh) if ow and oh and ow > 0 and oh > 0 else 1024
    table = SIZES_HALF if side <= 640 else SIZES_2K if side >= 1800 else SIZES
    w, h = table[ratio]
    for n in ns.values():
        inp, cls = n["inputs"], str(n.get("class_type") or "")
        if cls not in _SCALED or not ow or not oh:
            continue
        for a, b in (("width", "height"), ("target_width", "target_height")):      # 원래 크기의 몇 배였는지 그대로
            va, vb = _resolve_num(ns, inp.get(a), "width"), _resolve_num(ns, inp.get(b), "height")
            if va and vb and va > 0 and vb > 0:
                k = math.sqrt((va * vb) / (ow * oh))
                inp[a], inp[b] = int(round(w * k / 8)) * 8, int(round(h * k / 8)) * 8
    for n in ns.values():
        if str(n.get("class_type") or "") in _SAME and "width" in n["inputs"] and "height" in n["inputs"]:
            n["inputs"].update(width=w, height=h)
    for k in keys:
        ns[k]["inputs"].update(width=w, height=h)
    return w, h


# ---------------------------------------------------------------- 글 칸 · 시드(자리 표시자가 없는 흐름)
_TEXT_KEYS = ("text", "clip_l", "t5xxl", "text_g", "text_l", "prompt", "value", "string", "text_positive")


def _put_text(ns, key, mark, seen):
    n = ns.get(str(key))
    if n is None or str(key) in seen:
        return False
    seen.add(str(key))
    ok = False
    for k in _TEXT_KEYS:
        v = n["inputs"].get(k)
        if isinstance(v, str):
            n["inputs"][k], ok = mark, True
        elif _is_link(v):
            ok = _put_text(ns, v[0], mark, seen) or ok
    if ok:
        return True
    return any(_put_text(ns, v[0], mark, seen) for k, v in n["inputs"].items() if _is_link(v) and k in ("conditioning", "positive", "conditioning_1", "conditioning_to"))


def ensure_prompt_slot(wf, mark: str) -> bool:
    """그림 설명 자리({{PROMPT}})가 하나도 없는 흐름이면 뽑기 노드의 positive 를 거슬러 올라간 글 칸에 자리를 만든다. 돌려줌: 자리가 있는가."""
    def has(o):
        return mark in o if isinstance(o, str) else any(has(x) for x in (o.values() if isinstance(o, dict) else o)) if isinstance(o, (dict, list)) else False
    if has(wf):
        return True
    ns, ok = _nodes(wf), False
    for _k, n in samplers(wf):
        g = _guide(ns, n)["inputs"]
        v = g.get("positive") or g.get("conditioning")
        if _is_link(v):
            ok = _put_text(ns, v[0], mark, set()) or ok
    return ok


def ensure_seed_slot(wf) -> None:
    """시드가 숫자로 박힌 흐름(내보낸 그대로)이면 매번 같은 얼굴이 나온다 → 무작위 자리({{SEED}})로."""
    ns = _nodes(wf)
    if any(v == "{{SEED}}" for n in ns.values() for v in n["inputs"].values()):
        return
    for n in ns.values():
        for k in ("seed", "noise_seed"):
            v = n["inputs"].get(k)
            if _num(v) is not None:
                n["inputs"][k] = "{{SEED}}"
            elif _is_link(v) and str(v[0]) in ns:
                src = ns[str(v[0])]["inputs"]
                sk = next((x for x in ("value", "seed", "noise_seed", "int") if _num(src.get(x)) is not None), None)
                if sk:
                    src[sk] = "{{SEED}}"


# ---------------------------------------------------------------- LoRA 이어 붙이기
def model_loader(wf):
    """뽑기 노드의 model 줄을 거슬러 올라간 맨 끝 노드(모델 여는 노드) 번호. 못 찾으면 None."""
    ns, first = _nodes(wf), latent_nodes(wf)
    found = []
    for _k, n in samplers(wf):
        cur, seen = _guide(ns, n), set()
        v = cur["inputs"].get("model")
        last = None
        while _is_link(v) and str(v[0]) in ns and str(v[0]) not in seen:
            last = str(v[0])
            seen.add(last)
            v = ns[last]["inputs"].get("model")
        if last and re.search(r"(?i)loader", str(ns[last].get("class_type") or "")) and not re.search(r"(?i)nunchaku", str(ns[last]["class_type"])):
            src, nm = n["inputs"].get("latent_image"), " ".join(str(x) for x in ns[last]["inputs"].values())
            # 기본 + 정제(refiner) 두 모델이면 빈 잠재에서 시작하는 뽑기 = 기본 모델 쪽에 건다
            found.append((bool(re.search(r"(?i)refiner", nm)), not (_is_link(src) and str(src[0]) in first), last))
    if found:
        return min(found, key=lambda x: x[:2])[2]
    un = [k for k, n in ns.items() if n.get("class_type") in ("UNETLoader", "UnetLoaderGGUF", "CheckpointLoaderSimple")]
    return un[0] if len(un) == 1 else None


def model_name(wf) -> str:
    """지금 흐름이 여는 그림 모델 파일 이름(없으면 빈 글)."""
    k = model_loader(wf)
    inp = _nodes(wf).get(k, {}).get("inputs", {}) if k else {}
    return next((str(inp[x]) for x in ("unet_name", "ckpt_name", "model_name", "gguf_name") if isinstance(inp.get(x), str)), "")


def add_loras(wf, loras: list, loader=None) -> bool:
    """모델 여는 노드 바로 뒤에 LoraLoaderModelOnly 를 차례로 이어 붙인다. loras = [(파일 이름, 세기)]. 자리를 못 찾으면 False(흐름은 그대로).
    loader 를 주면 그 노드 뒤에(모델이 둘인 영상 흐름 — video_flow)."""
    un = loader or model_loader(wf)
    if un is None or not loras:
        return False
    ns = _nodes(wf)
    ids = [int(k) for k in wf if str(k).isdigit()]
    nid, prev, chain = (max(ids) if ids else 0) + 1, [un, 0], {}
    for name, strength in loras:
        chain[str(nid)] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": prev, "lora_name": name, "strength_model": float(strength)}}
        prev, nid = [str(nid), 0], nid + 1
    for n in ns.values():
        for k, v in list(n["inputs"].items()):
            if _is_link(v) and str(v[0]) == un and v[1] == 0:        # 0번 출구만 모델이다(체크포인트의 1·2번은 글·VAE)
                n["inputs"][k] = list(prev)
    wf.update(chain)
    return True


def ckpt_flow(ckpt: str, family: str, mark: str) -> dict:
    """한 파일 그림 모델(SDXL·SD 1.5·SD 2)로 그리는 기본 흐름 — LoRA 계열에 맞는 본체로 바꿔 그릴 때."""
    side = 512 if family == "SD 1.5" else 768 if family == "SD 2" else 1024
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": mark, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "lowres, blurry, deformed hands, watermark, text", "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": side, "height": side, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {"seed": "{{SEED}}", "steps": 28, "cfg": 6, "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": 1,
                                                   "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": "cs", "images": ["6", 0]}}}


def add_loras_clip(wf, loras: list) -> bool:
    """한 파일 모델 흐름(ckpt_flow): 모델과 글 인코더 양쪽에 거는 LoraLoader — SDXL·SD 1.5 LoRA 는 글 인코더 몫도 들어 있는 것이 많다."""
    ns, nid, m, c = _nodes(wf), max(int(k) for k in wf) + 1, ["1", 0], ["1", 1]
    chain = {}
    for name, st in loras:
        chain[str(nid)] = {"class_type": "LoraLoader", "inputs": {"model": m, "clip": c, "lora_name": name, "strength_model": float(st), "strength_clip": float(st)}}
        m, c, nid = [str(nid), 0], [str(nid), 1], nid + 1
    for n in ns.values():
        for k, v in list(n["inputs"].items()):
            if v == ["1", 0] or v == ["1", 1]:
                n["inputs"][k] = list(m if v[1] == 0 else c)
    wf.update(chain)
    return True


# 얼굴 참고 그림 칸(LoadImage → 참고 노드)은 나중에 여기에 붙인다 — 이번 판에는 없음.


# ---------------------------------------------------------------- 가속(Qwen-Image · Qwen-Image-Edit 의 Lightning LoRA)
def lightning(names, want=8, edit=False):
    """받아 둔 가속 LoRA 가운데 맞는 것 (파일 이름, 걸음 수). 바라는 걸음이 없으면 있는 것으로, 하나도 없으면 None."""
    got = []
    for n in names:
        b = str(n).replace("\\", "/").rsplit("/", 1)[-1]
        m = re.search(r"(?i)([48])[\W_]*steps?", b)
        if m and re.search(r"(?i)qwen", b) and re.search(r"(?i)lightning", b) and bool(re.search(r"(?i)edit", b)) == edit:
            got.append((int(m.group(1)) != want, b.lower().endswith("fp32.safetensors"), n, int(m.group(1))))
    return min(got)[2:] if got else None


def hurry_qwen(wf, names, want=8) -> int:
    """Qwen-Image 흐름에 가속 LoRA 를 걸고 걸음과 CFG 를 맞춘다. 돌려줌: 걸음 수(걸지 않았으면 0)."""
    if not re.search(r"(?i)qwen[\W_]*image", model_name(wf) or "") or re.search(r"(?i)edit|lightning", model_name(wf) or ""):
        return 0
    got = lightning(names, want)
    ks = [n for n in _nodes(wf).values() if n.get("class_type") == "KSampler" and isinstance(n["inputs"].get("steps"), (int, float))]
    if not got or not ks or not add_loras(wf, [(got[0], 1.0)]):
        return 0
    for n in ks:
        n["inputs"].update(steps=got[1], cfg=1.0)
    return got[1]
