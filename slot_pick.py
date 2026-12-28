# -*- coding: utf-8 -*-
"""결정 46 「그림 모델 · 영상 모델」 칸의 앱 쪽 — 고르신 것을 기억하고(다음에 여셔도), 말로 고르신 것을 알아듣고, 그림·영상 도구에 넘긴다.

- 고르기는 카드도 되물음도 없다. 누르시거나 말씀하시면 그다음 그림(영상)부터 바로 그 모델이다.
- 비워 두시면 「알아서」: 도구(mcp/model_slot.choose)가 폴더에 있는 것 가운데 그 부탁에 맞는 것을 고른다.
- 「기본으로 삼기」: 「기본 모델로」 라고 하시거나, 고르신 것을 못 쓰게 되었을 때 돌아갈 자리.
- 모델 이름은 로그에 적지 않는다(OF-PC-05).
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp"))
import comfy_image as ci  # noqa: E402
import lora_info  # noqa: E402
import model_slot as ms  # noqa: E402

KINDS = ("image", "video")
KO = {"image": "그림 모델", "video": "영상 모델"}
# 부르는 말 → 계열. 앞에 있는 것이 먼저(「플럭스 2 클라인」 은 Klein, 「플럭스 2」 는 Dev 부터). 앞에 다른 글자가 붙어 있으면 그 이름이 아니다(「강아지 이미지」 「타이완 2」)
_FL2 = r"(?:플럭스|flux)[\s._-]*(?:2|투)"
NAMES = (
    ("Flux 2 Klein", _FL2 + r"[\s._-]*(?:클라인|klein)|(?:플럭스|flux)[\s._-]*(?:클라인|klein)"),
    ("Flux 2 Dev", _FL2 + r"(?:[\s._-]*(?:데브|dev))?(?![\d])"),
    ("Flux 3", r"(?:플럭스|flux)[\s._-]*3"),
    ("Flux 1", r"(?:플럭스|flux)(?:[\s._-]*(?:1|원)(?![\d]))?(?:[\s._-]*(?:데브|dev|슈넬|schnell))?"),
    ("Z-Image", r"(?:z|제트)[\s._-]*(?:이미지|image)(?:[\s._-]*(?:터보|turbo))?"),
    ("Qwen-Image", r"(?:큐웬|qwen)(?:[\s._-]*(?:이미지|image))?"),
    ("SDXL 계열", r"sdxl|에스디\s*엑스엘"),
    ("SD 1.5", r"sd[\s._-]*1[\s._-]*5"),
    ("SD 3", r"sd[\s._-]*3(?:[\s._-]*5)?"),
    ("Chroma", r"크로마(?!\s*키)|chroma(?![a-z])"),
    ("Lumina 2", r"루미나[\s._-]*2|lumina[\s._-]*2"),
    ("Wan", r"(?:완|wan)[\s._-]*2(?:[\s._-]*[12])?(?!\d)"),
    ("LTX", r"엘티엑스|ltx(?:[\s._-]*2(?:[\s._-]*[0-9])?)?(?![a-z])"),
)
NAMES = tuple((f, re.compile("(?i)(?<![가-힣a-z0-9_])(?:" + rx + ")")) for f, rx in NAMES)
_TAIL = r"\s*(?:모델|거|것|버전)?\s*"
_RO = re.compile(_TAIL + r"(?:(?:으)?로(?![가-힣])|(?:을|를)?\s*(?:써서|쓰고|사용해서|사용해))")      # 「○○ 로」 「○○ 써서」 — 「로라」 는 아님
# 「○○ 써서」 — 글씨 이야기일 수도 있어 앱이 정하지 않고 차선우에게 넘긴다(결정 47). 두뇌를 거치지 않는 길에서만 앱이 듣는다
_BY = re.compile(_TAIL + r"(?:을|를)?\s*(?:써서|쓰고|사용해서|사용해)")
_NOT = re.compile(_TAIL + r"(?:은|는|이|가|을|를)?\s*(?:말고|말구|빼고|아니|아닌|싫|쓰지|안\s*쓰)|\s*(?:으)?로\s*(?:안\s|적어서|적은|적힌|적고|쓴|써\s*(?:있|진|놓|넣))|\s*(?:으)?로\s*(?:절대\s*)?[가-힣]{1,4}지\s*(?:는\s*)?(?:마|말)")
_PAST = re.compile(r"(?:으)?로\s*(?:그린|그렸|만든|만들었|뽑은|뽑았|한\s+(?!장|번|개|편)|했|된|쓴|썼)")
# ---- 결정 47: 헷갈리는 말은 앱이 끼어들지 않고 차선우가 이 도구로 고른다
TOOL = "model_slot"
_MAKE = r"그려|그리|뽑|만들|\d\s*장|[한두세네]\s*장"
_PICTURE = re.compile(r"그림|영상|이미지|비디오|사진|" + _MAKE)
_OTHER = re.compile(r"두뇌|언어\s*모델|번역|메일|답변|대답|말투|요약|회의록|견적|보고서|문서")      # 그림 이야기가 아닐 수 있는 말
_BRAIN = re.compile(r"(?:두뇌|언어)\s*(?:모델)?\s*(?:은|는|을|를|도)?\s*(?:\S+\s*말고\s*)?$")
_USE = re.compile(r"(?:으)?로(?![가-힣])|써(?![가-힣]*\s*(?:있|진))|쓰|사용|이용|활용|선택|적용|가지고|바꿔|바꾸|변경|골라|고르|끼워|꽂|돌려|켜서|모델은\s|(?:좋|낫|나)(?:겠|을)")
_DO = re.compile(r"그려|뽑아|만들어|바꿔|바꾸자|변경해|골라|돌려|써\s*(?:줘|봐|서|주)|쓰자|사용해")
_QUIZ = re.compile(r"[?？]\s*$|뭐|무엇|어때|어떤|차이|비교|설명|알려|받아|받을|다운|설치|지워|삭제")
_MODEL_WORD = re.compile(r"모델(?:로|을|를|은|는|도)?\s*(?:\S+\s+){0,3}?(?:바꿔|바꾸|돌려|골라|써|쓰|변경|알아서)")
_SWITCH = r"\s*(?:다시\s*)?(?:되?돌려|되?돌아|바꿔|바꾸|해\s*(?:줘|주|놔|둬)?|하자|가자|그려|뽑|만들|써)(?!\S*(?:지\s*(?:말|마|않)|면\s*안|기\s*싫))"
_BACK = re.compile(r"(?<![가-힣])(?:(?:바로\s*)?(?:앞|전|이전|직전|아까|방금|원래)(?:에|의)?(?:\s*(?:쓰던|쓴|그))?|쓰던)\s*(?:(?:그림|영상)\s*)?(?:모델로|걸로|것으로|거로)" + _SWITCH)
_AUTO = re.compile(r"(?:^|[,.]\s*|(?:그림|영상|이미지|비디오)\s*)모델(?:은|는|을|도)?\s*(?:네가|니가|특보가|차선우가)?\s*(?:알아서|자동으로|맡길|맡긴)(?=\s*(?:네가\s*)?(?:해|하|골라|고르|정|써|로|게|다|그려|$|[,.!]))(?!\s*\S*지\s*(?:말|마))")
_Q = r"[」』\"'”’]?"
# 이름에 바로 붙은 거절만 거절로 본다. 「○○로 너무 큰 고래」 「○○로 쓰지 않는 의자」 의 너무·않는은 그림 이야기다
_EVER = r"(?:(?:절대로?|다시는|이제|앞으로|더는|굳이)\s*)*"
_VERB = r"(?:하|그리|만들|뽑|바꾸|돌리|쓰)"
_REFUSE = re.compile(_Q + _TAIL + r"(?:"
                     r"(?:은|는|을|를)?\s*" + _EVER + r"(?:(?:쓰|사용하|이용하)지\s*(?:는\s*|도\s*)?(?:말|마(?![가-힣])|않(?:고|아|게))|쓰면\s*안|쓰기\s*싫|쓰고\s*싶지\s*않|안\s*(?:쓰(?!는)|써|쓸)|(?:사용\s*)?금지(?!된|\s*표지)|사용은?\s*(?:삼가|안)|말고(?!삐)|말구|빼고|대신(?!전)|그만|써서는\s*안|못\s*쓰(?!는))"
                     r"|(?:으)?로(?:는)?\s*" + _EVER + r"(?:" + _VERB + r"지\s*(?:는\s*|도\s*)?(?:말(?!리)|마(?![가-힣])|않(?:았으면|아|고\s))|" + _VERB + r"면\s*(?:안|느리|뭉개)|" + _VERB + r"기\s*(?:는\s*)?싫|" + _VERB + r"는\s*(?:건|거|것)\S?\s*(?:그만|별로|싫|하지)|안\s*(?:해도|바꿔도|그려도|했으면|그렸으면|하고)|(?:바꿀|할|그릴|만들|쓸)\s*(?:필요|생각)\S{0,2}\s*없|(?:하니까?|해\s*보니|했더니|그렸더니)\s*(?:\S+\s+){0,2}?(?:별로|이상|느리|뭉개|안\s*좋))"
                     r"|\s*(?:은|는|이|가)\s*(?:너무|별로|싫|그만|됐)|\s*(?:쓰는|사용하는)\s*(?:건|거|것)\S?\s*(?:그만|별로|싫|하지)|\s*(?:을|를)?\s*쓰면\s*(?:느|뭉개|이상)|\s*써\s*(?:봤는데|보니까?)\s*(?:\S+\s+){0,2}?(?:별로|이상|느리|뭉개|안\s*좋))")
_WAS = re.compile(_Q + _TAIL + r"(?:(?:으)?로|(?:을|를)?\s*(?:써서|쓰고|사용해서?|이용해서?))\s*(?:(?:방금|아까|어제)\s*)?(?:(?:그렸|만들었|뽑았)|(?:그린|그려\s*준|만든|만들어\s*준|뽑은|생성한|작업한|완성한)\s*(?:그\s*)?(?:(?:그림|영상|이미지)(?!처럼|\s*같)|(?:거|것)(?:을|를|은|는|이|가|도|야)?(?=[\s,.!?]|$)))")
_NOTE = "\n[앱 안내] 이 말씀으로 그림·영상 모델은 아직 바뀌지 않았다. "
NOTE_TOOL = _NOTE + "그 모델로 바꾸라거나 그 모델을 써서 만들라는 말씀이면 " + TOOL + " 도구를 먼저 부르고(그다음에 그린다), 도구가 바꿨다고 할 때만 바꿨다고 말씀드린다. 그림 속에 적을 글씨·제목이거나 다른 일이면 부르지 않는다."
NOTE_BUTTON = _NOTE + "모델을 바꾸라는 말씀이면 바꿨다고 하지 말고, 입력 칸의 「그림 모델」·「영상 모델」 단추에서 고르시거나 「그림 모델 ○○로 바꿔 줘」 라고 하시면 된다고 한 줄로 말씀드린다. 다른 일이면 이 안내는 무시한다."
SPEC = {"type": "function", "function": {"name": TOOL, "description": "본부장님이 말씀하신 그림·영상 모델로 바꾼다. 그 모델로 그리라는 말씀이면 그리기 전에 먼저 부른다. 그림 속 글씨·제목을 말씀하신 것이면 부르지 않는다.", "parameters": {
    "type": "object", "properties": {"kind": {"type": "string", "enum": ["image", "video"]},
                                     "do": {"type": "string", "enum": ["pick", "auto", "default", "previous"], "description": "pick 이름으로 · auto 알아서 · default 기본 모델 · previous 바로 앞 모델"},
                                     "model": {"type": "string", "description": "말씀하신 모델 이름 그대로(pick 일 때)"}}, "required": ["do"]}}}
_ASK = re.compile(r"[?？]\s*$|뭐|무엇|어때|어떤|왜(?![가-힣])|차이|비교|설명|알려|찾아|받아|받을|다운|설치|깔아|지워|삭제")
_BASE_DRAW = re.compile(r"(?:^|[,.!]\s*|(?:그림|영상)\s+)기본\s*(?:(?:그림|영상)\s*)?모델(?:으)?로(?![가-힣])")
_BASE_SET = re.compile(_TAIL + r"(?:을|를|이|가)?\s*(?:그냥\s*|앞으로\s*)?기본(?:\s*(?:그림|영상)?\s*모델)?(?:으)?로")
# 바꾸라는 말뿐인 문장 — 이름을 뺀 나머지가 모두 아래 낱말일 때만 두뇌 없이 바로 바꾼다. 다른 낱말이 하나라도 있으면 다른 일이다
_HEAD = r"(?:(?:이제(?:부터|는)?|이번(?:에는|엔|에)|다음(?:에는|엔|에)|오늘부터|앞으로(?:는)?|그럼|그러면|다음부터|지금부터|좀|그냥|본부장|차선우(?:야)?|특보)[\s,]*)*"
_WHAT = r"(?P<what>(?:그림|영상|이미지|비디오|동영상)\s*(?:모델)?|모델)?\s*(?:은|는|을|를|도)?\s*" + _HEAD
_GO = (r"(?:바꿔|바꾸자|바꿀게|변경해|해|하자|할게|써|쓰자|쓸게|고정해|설정해|정해|골라|돌려|가자|삼아|두자|부탁)?"
       r"(?:\s*(?:줘(?:요)?|주세요|주라|주시고|주고|줄래(?:요)?|주실래(?:요)?|봐|라|놔|놓고|놓자|줄\s*수\s*있(?:어|나|을까)(?:요)?|주시겠어(?:요)?|해(?:요)?|합니다|드려(?:요)?|드립니다))?(?:\s*(?:제발|고마워))?")
_END = r"\s*[.!~?？ㅎㅋ]*\s*$"
ONLY_NAME = re.compile("^" + _HEAD + _WHAT + "\x00" + _TAIL + r"(?:으)?로\s*(?:좀\s*)?" + _GO + _END)
ONLY_USE = re.compile("^" + _HEAD + _WHAT + "\x00" + _TAIL + r"(?:을|를)?\s*(?:좀\s*)?(?:써|쓰자|쓸게|사용해|골라|끼워|꽂아)(?:\s*(?:줘(?:요)?|주세요|줄래(?:요)?|봐|라))?" + _END)
ONLY_SETB = re.compile("^" + _HEAD + r"(?P<what>그림|영상|이미지|비디오|동영상)?\s*기본\s*(?:(?:그림|영상)\s*)?모델(?:은|을|를)?\s*" + _HEAD + "\x00" + _TAIL + r"(?:으)?로\s*(?:좀\s*)?" + _GO + _END)
_FRONT = re.compile("^" + _HEAD + _WHAT)
_OFF = re.compile(_TAIL + r"(?:은|는|이|을|를)?\s*(?:(?:으)?로\s*(?:하지|쓰지)\s*)?(?:말고|말구|빼고)[\s,]*$")


def _drop(front: str) -> str:
    """「그림 모델 플럭스 말고 △△로」 의 앞부분에서 「플럭스 말고」 만 뗀다. 앞이 (그림·영상 모델은) + 그림·영상 모델 이름 + 말고 꼴이 아니면 그대로(다른 일이다)."""
    at = _FRONT.match(front).end()
    for _f, rx in NAMES:
        m = rx.match(front, at)
        if m and _OFF.match(front, m.end()):
            return front[:at]
    return front


ONLY_BASE = re.compile("^" + _HEAD + _WHAT + "\x00" + _TAIL + r"(?:을|를)?\s*(?:앞으로\s*|그냥\s*)?기본(?:\s*(?:그림|영상)?\s*모델)?(?:으)?로\s*" + _GO + _END)
ONLY_GO = re.compile("^" + _HEAD + r"(?P<what>그림|영상|이미지|비디오|동영상)?\s*(?:은|는)?\s*기본\s*(?P<w2>그림|영상)?\s*모델(?:으)?로\s*(?:다시\s*)?" + _GO + _END)
ONLY_AUTO = re.compile("^" + _HEAD + r"(?P<what>그림|영상|이미지|비디오|동영상)?\s*모델(?:은|는|을|도)?\s*(?:네가|니가|특보가|차선우가)?\s*(?:알아서(?:로)?|맡길게|맡긴다)\s*(?:네가\s*)?" + _GO + _END)
ONLY_NOW = re.compile("^" + _HEAD + r"(?:지금|이)\s*(?P<what>그림|영상)?\s*모델(?:을|를)?\s*기본(?:으)?로\s*" + _GO + _END)
_WORDY = re.compile(r"(?i)(?:model|image|video|photo|real|final|best|new|big|safetensors|turbo|base|dev|klein|schnell|lightning|hd|xl|z|v|flux|wan|ltx|qwen|sdxl|sd|chroma|lumina|fp|bf|int|q|b|k)?[\d.]*[a-z]?")      # 이름만 듣고는 어느 파일인지 모를 낱말 — 계열 이름으로 찾는다


def first(calls) -> list:
    """그림보다 뒤에 온 첫 고르기만 맨 앞으로. 이미 앞에 있으면 두뇌가 정한 차례 그대로(「한 장은 ○○, 한 장은 △△」)."""
    fns = [c["function"]["name"] for c in calls]
    i = fns.index(TOOL) if TOOL in fns else 0
    return [calls[i]] + calls[:i] + calls[i + 1:] if i and any(f in ("comfy_image", "comfy_video") for f in fns[:i]) else calls


class Quick(ci.Comfy):
    """목록만 묻는 짧은 통로 — 엔진이 한 번 대답하지 않으면 더 기다리지 않고 폴더만 본다."""

    def req(self, *a, **k):
        if getattr(self, "dead", False):
            raise OSError("quiet")
        try:
            return super().req(*a, **k)
        except Exception:
            self.dead = True
            raise


_SORT = ((r"터보|turbo", "turbo"), (r"슈넬|schnell", "schnell"), (r"데브|dev", "dev"))


class SlotPick:
    def __init__(self, app):
        self.app, self.blind, self.done, self.offers = app, "", {}, {}

    # ---------------- 기억 ----------------
    def state(self, kind) -> dict:
        try:
            o = json.loads(self.app.db.get("model_slot_" + kind, "") or "{}")
        except ValueError:
            o = {}
        return {k: str(o.get(k) or "") for k in ("pick", "prev", "base", "label")}

    def put(self, kind, **kw) -> dict:
        s = self.state(kind)
        if "pick" in kw and kw["pick"] != s["pick"]:
            kw.setdefault("prev", s["pick"])
            kw.setdefault("label", "")
        s.update({k: str(v or "")[:300] for k, v in kw.items()})
        self.app.db.set("model_slot_" + kind, json.dumps(s, ensure_ascii=False))
        return s

    def shot(self, cid, text) -> str:
        """55a판: 샷 크기를 한 번 말씀하시면 다른 크기를 말씀하실 때까지 그 대화에서 이어 간다. 크기 이름만 적어 둔다(말씀은 적지 않는다)."""
        try:
            kept = json.loads(self.app.db.get("shot_keep", "") or "{}")
        except ValueError:
            kept = {}
        kept = kept if isinstance(kept, dict) else {}
        say, now = ci.shot.carry(str(text), str(kept.get(str(cid)) or ""))
        if now != str(kept.get(str(cid)) or ""):
            kept.pop(str(cid), None)
            if now:
                kept[str(cid)] = now
            self.app.db.set("shot_keep", json.dumps(dict(list(kept.items())[-200:])))
        return say

    def args(self, kind, text="", cid=None) -> dict:
        """그림·영상 도구에 넘길 칸. 고르신 것이 없으면 「알아서」 가 읽을 말씀만."""
        s = self.state(kind)
        if kind == "image" and text and cid is not None:
            text = self.shot(cid, text)
        out = {"_say": str(text)[:600]} if text and kind == "image" else {}
        if s["pick"]:
            out.update(_pick=s["pick"], _prev=s["prev"] if s["prev"] != s["pick"] else "")
            if not out["_prev"] and s["base"] != s["pick"]:
                out["_prev"] = s["base"]
        return out

    def fell(self, kind, sc, used=""):
        """고르신 모델이 못 그렸다 → 앞 모델로 돌아가 둔다(다음 그림도 또 실패하지 않게)."""
        bad = sc.get("slot_failed")
        s = self.state(kind)
        if bad and s["pick"] and s["pick"] == (used if kind == "image" else bad):      # 그리는 사이 새로 고르셨으면 손대지 않는다
            back = str(sc.get("slot") or "") if kind == "image" else self.args(kind).get("_prev") or ""
            self.app.db.set("model_slot_" + kind, json.dumps(dict(s, pick=back, prev="", label=""), ensure_ascii=False))

    def label(self, kind) -> str:
        s = self.state(kind)
        return s["label"] or ms.stem(s["pick"])      # 두 파일짜리 영상 모델은 목록과 같은 한 이름

    # ---------------- 목록 ----------------
    def rows(self, kind) -> tuple:
        """(폴더의 모델 줄들, 못 보는 까닭). 그림을 그리는 중에도 바로 보이게 도구를 거치지 않고 여기서 읽는다."""
        app = self.app
        t = app.cfg["tools"]
        if app.engines.outside():
            return [], "그림 엔진이 이 컴퓨터 밖에 있어 모델 폴더를 볼 수 없습니다"
        folder = str(t.get("comfy_dir") or "")
        shelf = ci.Shelf(Quick(app.engines.comfy_url(), 1.0), folder)
        got: dict = {}

        def names(d):
            if d not in got:
                got[d] = shelf.model_list(d)
                p = os.path.join(folder, "models", d)
                if folder and os.path.isdir(p):      # 엔진 목록이 옛것일 수 있어 폴더도 같이 — 방금 넣으신 파일도 바로 보이게
                    been = {x.replace("\\", "/").lower() for x in got[d]}
                    for root, _d, files in os.walk(p, followlinks=True):
                        for f in files:
                            n = os.path.relpath(os.path.join(root, f), p).replace(os.sep, "/")
                            if ms.FILE_RX.search(f) and n.lower() not in been and not ci.child_mark.marked(n, os.path.join(root, f)):
                                got[d] = got[d] + [n]
            return got[d]
        items = ms.rows(names, shelf.model_file, kind)
        return items, "" if items or folder and os.path.isdir(os.path.join(folder, "models")) else "그림 엔진 폴더를 찾지 못했습니다"

    def public(self, kind) -> dict:
        items, why = self.rows(kind)
        s = self.state(kind)
        gone = []
        if not why:
            for k in dict.fromkeys(x for x in (s["pick"], s["base"]) if x):
                if ms.find(items, k) is None and not ci.child_mark.marked(k) and not any(os.path.isfile(os.path.join(str(self.app.cfg["tools"].get("comfy_dir") or ""), "models", d, *k.split("/")[1:])) for d in ms.DIRS):
                    gone.append({"key": k, "label": ms.stem(k), "ask": f"{ms.stem(k)} 모델 찾아서 받아 줘"})
        cur, base = ms.find(items, s["pick"]), ms.find(items, s["base"])
        if cur and cur["label"] != s["label"]:
            s = self.put(kind, label=cur["label"])
        return {"kind": kind, "title": KO[kind], "pick": cur["key"] if cur else s["pick"], "pick_label": ms.stem(s["pick"]) if not cur and s["pick"] else cur["label"] if cur else "", "base": base["key"] if base else s["base"], "gone": gone, "why": why,
                "rows": [{"key": e["key"], "label": e["label"], "family": "" if e["family"] == lora_info.UNKNOWN else e["family"], "size": e["size"], "why": e["why"]} for e in items]}

    def light(self) -> dict:
        """단추에 적을 것만(폴더를 읽지 않음)."""
        return {k: {"pick": self.state(k)["pick"], "label": self.label(k)} for k in KINDS}

    # ---------------- 말로 고르기 ----------------
    @staticmethod
    def _by_file(items, text) -> list:
        """파일 이름으로 부르신 것 → [(줄, 시작, 끝)]. 이름 앞 낱말부터 이어 맞춘다(「Juggernaut XL 로」)."""
        out = []
        for e in items:
            w = [x for x in re.split(r"[\W_]+", e["label"]) if x]
            for n in range(len(w), 0, -1):
                got = "".join(w[:n]).lower()
                if len(got) < 4 or n < len(w) and all(_WORDY.fullmatch(x) for x in w[:n]):
                    break
                m = re.search(r"(?i)(?<![0-9a-z가-힣])" + r"[\W_]*".join(map(re.escape, w[:n])) + r"(?![0-9a-z])", text)
                if m:
                    out.append((e, m.start(), m.end(), len(got)))
                    break
        top = max((x[3] for x in out), default=0)
        return [x[:3] for x in out if x[3] == top]

    @staticmethod
    def _kind(what) -> str:
        return "video" if re.match(r"영상|비디오|동영상", what or "") else "image" if re.match(r"그림|이미지", what or "") else ""

    def _names(self, t, kinds) -> list:
        """말씀에 든 모델 이름들 → [(종류, 줄 또는 None, 계열, 시작, 끝)]. 폴더를 볼 수 없으면 빈 목록."""
        out = []
        for kind in kinds:
            fams = [(f, m) for f, rx in NAMES if (f in ms.VIDEO_FAMS) == (kind == "video") for m in rx.finditer(t)]
            if not fams and not re.search(r"[A-Za-z]{3}|모델", t):
                continue
            items, why = self.rows(kind)
            if why:
                self.blind = why
                continue
            files = self._by_file(items, t)
            out += [(kind, e, e["family"], a, b) for e, a, b in files]
            for f, m in fams:
                if any(a <= m.start() < b or m.start() <= a < m.end() for _k, _e, _f, a, b in out):
                    continue
                same = [e for e in items if e["family"] == f or f == "Flux 2 Dev" and e["family"] == "Flux 2"]
                if f == "Flux 1" and not same and not re.search(r"(?:1|원)", m.group(0)):      # 그냥 「플럭스」 — 폴더에 있는 플럭스로
                    same = [e for e in items if e["family"].startswith("Flux")]
                same.sort(key=lambda e: (not e["ready"], sum(1 for a_, b_ in _SORT if re.search(a_, m.group(0), re.I) and not re.search(b_, e["label"], re.I)), bool(ms._NOT_AUTO.search(e["label"])), not e["name"].lower().endswith(".gguf"), e["label"].lower()))
                out.append((kind, same[0] if same else None, f, m.start(), m.end()))
        return out

    def only(self, text) -> dict | None:
        """바꾸라는 말뿐인 문장인가 → {kind, do: pick·auto·base·setbase, row, family}. 다른 일이 섞였으면 None(두뇌에게)."""
        t, self.blind = str(text or "").strip(), ""
        if not t or len(t) > 60 or not re.search(r"모델|바꿔|바꾸자|변경|기본|(?:으)?로\s*(?:해|하자|써|쓰자|가자|고정|설정|부탁)", t) or re.search(r"차이|비교|어때|왜(?![가-힣])", t):
            return None
        for rx, do in ((ONLY_AUTO, "auto"), (ONLY_GO, "base"), (ONLY_NOW, "now")):
            m = rx.match(t)
            if m:
                g = m.groupdict()
                return {"kind": self._kind(g.get("what") or g.get("w2")) or "image", "do": do}
        if not re.search(r"[A-Za-z]{3}|플럭스|제트|z\s*이미지|큐웬|에스디|크로마|루미나|완\s*2|엘티엑스|sd", t, re.I):
            return None
        for kind, e, fam, a, b in self._names(t, KINDS):
            rest = _drop(t[:a]) + "\x00" + t[b:]      # 「○○ 말고 △△로 해 줘」
            m, do = ONLY_BASE.match(rest) or ONLY_SETB.match(rest), "setbase"
            if not m:
                m, do = ONLY_NAME.match(rest) or ONLY_USE.match(rest), "pick"
            if m and self._kind(m.group("what")) in ("", kind):
                return {"kind": kind, "do": do, "row": e, "family": fam}
        return {"kind": "image", "do": "blind"} if self.blind and any(ONLY_NAME.match(t[:m.start()] + "\x00" + t[m.end():]) for _f, rx in NAMES for m in rx.finditer(t)) else None

    def drawing(self, kind, text, direct=False) -> dict | None:
        """그림(영상)을 정말 만드는 차례에만: 말씀에 「○○ 로」 가 있으면 그 모델. direct = 두뇌를 거치지 않고 앱이 바로 만드는 길(「그림」 단추 · 「지금 만들기」) — 맡길 두뇌가 없으니 「써서」 도 앱이 듣는다."""
        t, self.blind = str(text or ""), ""
        if len(t) > 400:
            return None
        m = _BASE_DRAW.search(t)
        if m and not _REFUSE.match("로" + t[m.end():]):
            return {"kind": kind, "do": "base"}
        if _ASK.search(t) and not re.search(r"(?:으)?로\s*(?:\S+\s+){0,4}?(?:그려|뽑아|만들어|바꿔)", t):
            return None
        both = {(x[1] or {}).get("key") or x[2] for x in self._names(t, (kind,)) if _RO.match(t[x[4]:]) and not _NOT.match(t[x[4]:]) and not _REFUSE.match(t[x[4]:])}
        if len(both) > 1 and not direct:      # 「배경은 ○○로 사람은 △△로」 — 차선우가 정한다
            return None
        for k, e, fam, _a, b in self._names(t, (kind,)):
            if self._said(t, b) and not _REFUSE.match(t[b:]) and not _WAS.match(t[b:]) and (direct or not _BY.match(t[b:])) and (re.match(_TAIL + r"(?:으)?로", t[b:]) or not re.search(r"[가-힣]에(?:는|다|다가)?\s*$", t[:_a]) or re.search(r"(?:이번|다음)\s*(?:그림|작업|장면|장)?에(?:는)?\s*$", t[:_a])) and (any(rx.match(t[_a:]) for _f, rx in NAMES) or re.match(_TAIL + r"(?:으)?로", t[b:]) or _BASE_SET.match(t[b:])):      # 파일 이름 첫 낱말만으로는 「○○ 로」 일 때만
                return {"kind": k, "do": "setbase" if _BASE_SET.match(t[b:]) else "pick", "row": e, "family": fam}
        return None

    def _wanted(self, t, kinds) -> list:
        """말씀에 든 모델 이름들. 앱은 다시 재판하지 않는다 — 바로 뒤에 분명한 거절(쓰지 마 · 말고 · 대신 · 하면 안 돼)이 있거나, 전에 그린 그림 · 두뇌 모델 이야기인 것만 뺀다."""
        out = []
        for x in self._names(t, kinds):
            rest = t[x[4]:]
            if not (_NOT.match(rest) or _REFUSE.match(rest) or _WAS.match(rest) or _BRAIN.search(t[:x[3]]) or re.match(r"\s*[」』\"'”’]?\s*(?:이?라고|이?라는)", rest)):
                out.append(x)
        use = [x for x in out if _RO.match(t[x[4]:]) or _BY.match(t[x[4]:])]      # 「○○는 별로니까 △△ 써서」 — 쓰라고 하신 이름이 따로 있으면 그것만
        return use or out

    @staticmethod
    def _said(t, end) -> bool:
        """그 이름 뒤가 「…로」 · 「…써서」 인가. 「말고」 · 「로 그린 그림」 · 「로 하지 마」 는 아니다."""
        rest = t[end:]
        if _NOT.match(rest) or _PAST.match(re.sub(r"^" + _TAIL, "", rest)):
            return False
        return bool(_RO.match(rest) or _BASE_SET.match(rest))

    def take(self, got) -> dict:
        """들은 것을 기억해 둔다 → {text: 한 줄, ok, chips}."""
        kind, ko = got["kind"], KO[got["kind"]]
        if got["do"] == "blind":
            return {"text": self.blind + ".", "ok": False}
        if got["do"] == "now":
            s = self.state(kind)
            if not s["pick"]:
                return {"text": f"지금은 {ko}을 알아서 고르고 있습니다. 기본으로 삼으실 모델을 먼저 골라 주세요.", "ok": False}
            self.put(kind, base=s["pick"])
            return {"text": f"「{self.label(kind)}」 모델을 기본 {ko}로 삼았습니다.", "ok": True}
        if got["do"] == "auto":
            self.put(kind, pick="")
            return {"text": f"{ko}은 폴더에 있는 것 가운데 맞는 것으로 알아서 고르겠습니다.", "ok": True}
        if got["do"] == "base":
            b = self.state(kind)["base"]
            if not b:
                return {"text": f"기본으로 정해 두신 {ko}이 아직 없습니다. 「{ko}」 단추에서 고르신 뒤 「기본으로 삼기」 를 누르시면 됩니다.", "ok": False}
            self.put(kind, pick=b)
            return {"text": f"{ko}을 기본으로 정해 두신 「{lora_info.label(b, 40)}」 모델로 바꿨습니다.", "ok": True}
        e = got.get("row")
        if e is None:
            return {"text": f"{got['family']} {'영상' if kind == 'video' else '그림'} 모델이 폴더에 아직 없습니다. 「{got['family']} 모델 찾아서 받아 줘」 라고 하시면 찾아 드립니다.", "ok": False}
        self.put(kind, pick=e["key"], label=e["label"], **({"base": e["key"]} if got["do"] == "setbase" else {}))
        tail = f" {e['why']}. 안 되면 앞 모델로 합니다." if e["why"] else ""
        return {"text": ("이제 영상은" if kind == "video" else "이제 그림은") + f" 「{e['label']}」 모델로 " + ("뽑습니다." if kind == "video" else "그립니다.") + (" 기본으로도 삼았습니다." if got["do"] == "setbase" else "") + tail, "ok": True}

    def before_brain(self, text) -> dict | None:
        """바꾸라는 말뿐이면 두뇌를 거치지 않고 바로 바꾸고 한 줄."""
        got = self.only(text)
        return {"text": self.take(got)["text"], "chips": []} if got else None

    # ---------------- 차선우가 고르기(결정 47) ----------------
    @staticmethod
    def _about(t) -> bool:
        """그림·영상 모델을 쓰라거나 바꾸라는 말씀일 수 있나."""
        return bool(len(t) <= 400 and _USE.search(t) and (_PICTURE.search(t) or not _OTHER.search(t)) and (_DO.search(t) or not _QUIZ.search(t)))

    def offer(self, text) -> bool:
        """이 말씀에 도구를 실을까: 모델 이름이나 「모델 바꿔」 가 있는데 앱이 스스로 바꾸지 않는 말씀. 한 말씀에 한 번만 셈한다."""
        t = str(text or "")
        key = getattr(getattr(self.app, "saying", None), "now", None) or t
        if key not in self.offers:
            named = self._about(t) and (any(rx.search(t) for _f, rx in NAMES) or bool(_MODEL_WORD.search(t)) or bool(_BACK.search(t)) or bool(re.search(r"[A-Za-z]{4}", t)) and any(e for k in KINDS for e in self._names(t, (k,))))
            if len(self.offers) > 200:
                self.offers.clear()
            self.offers[key] = named and not (re.search(_MAKE, t) and (self.drawing("image", t) or self.drawing("video", t)))
            return self.offers[key]
        return self.offers.get(key, False)

    def by_tool(self, args, text) -> dict:
        """차선우가 부른 것 → {ok, text}. 사용자 말씀에 없는 모델로는 바꾸지 않는다."""
        t, a = str(text or ""), args if isinstance(args, dict) else {}
        do, want = str(a.get("do") or "pick"), str(a.get("model") or "").strip()[:120]
        kinds = (a["kind"],) if a.get("kind") in KINDS else ()
        no = lambda s: {"ok": False, "text": "모델을 바꾸지 않았다. " + s}      # noqa: E731
        if not self._about(t):
            return no("본부장님 말씀이 그림·영상 모델을 바꾸라는 말씀이 아니다. 하시던 일을 그대로 한다.")
        if do in ("auto", "default", "previous"):
            kind = (kinds or (self._kind((re.search(r"영상|비디오|동영상", t) or [""])[0]) or "image",))[0]
            if do == "previous" and _BACK.search(t):
                s = self.state(kind)
                if not s["pick"]:
                    return no("지금 고르신 모델이 없어 돌아갈 앞 모델도 없다.")
                self.put(kind, pick=s["prev"])
                n = self.label(kind)
                got = {"ok": True, "text": f"{KO[kind]}을 앞에 쓰시던 「{n}」 모델로 돌렸습니다." if n else f"{KO[kind]}은 앞에 쓰시던 대로 알아서 고르겠습니다."}
            elif do == "auto" and _AUTO.search(t) or do == "default" and re.search(_BASE_DRAW.pattern.replace("(?:으)?로(?![가-힣])", "(?:(?:으)?로" + _SWITCH + "|(?:을|를)?\\s*(?:써서|쓰고|써\\s*줘))"), t):
                got = self.take({"kind": kind, "do": "auto" if do == "auto" else "base"})
            else:
                return no("본부장님 말씀에 그런 말씀이 없다.")
            return self._moved(got, t)
        self.blind = ""
        said = self._wanted(t, KINDS)
        if self.blind:
            return no(self.blind + ".")
        named = self._names(want, kinds or KINDS) + self._names(want, tuple(k for k in KINDS if k not in kinds) if kinds else ())
        for _k, e, fam, _a, _b in named:
            hit = next((x for x in said if e and x[1] and x[1]["key"] == e["key"]), None) or next((x for x in said if x[2] == fam and fam != lora_info.UNKNOWN and not (x[1] and e and self._by_file([x[1]], t))), None) or next((x for x in said if fam.startswith("Flux") and x[2].startswith("Flux") and not re.search(r"\d|원|투", t[x[3]:x[4]])), None)      # 그냥 「플럭스」 라고 하신 것
            if hit:
                return self._moved(self.take({"kind": hit[0], "do": "pick", "row": hit[1], "family": hit[2]}), t)
        have = [e["label"] for k in kinds or ("image",) for e in self.rows(k)[0] if e["ready"]][:20]
        return no("본부장님 말씀에서 그 모델 이름을 찾지 못했다. 모델을 바꾸라는 말씀이 맞으면 어느 것인지 한 줄로 여쭌다." + (" 폴더에 있는 것: " + ", ".join(have) if have else ""))

    def _moved(self, got, text) -> dict:
        if got["ok"]:      # 바꾼 뒤에는 「아직 바뀌지 않았다」 고 알리지 않는다
            self.offers[getattr(getattr(self.app, "saying", None), "now", None) or text] = False
        return got

    def on_draw(self, kind, text, direct=False) -> str:
        """만들기 바로 전에 한 말씀에 한 번: 말로 고르신 모델을 기억해 둔다. 돌려줌: 못 바꿨을 때만 알릴 한 줄."""
        key = (kind, getattr(self.app.saying, "now", None) or text)
        if self.done.get(kind) == key:
            return ""
        self.done[kind] = key
        got = self.drawing(kind, text, direct)
        r = self.take(got) if got else {"ok": True}
        return "" if r["ok"] else r["text"]
