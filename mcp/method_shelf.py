#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 method_shelf — 공법 책장(우리 스킬)에서 맞는 공법을 찾고 읽는다. 읽기 전용, 바깥 연결 없음.

사용: python method_shelf.py [--skills-dir <앱 폴더>/skills] [--max-chars 4000]
앱 안에서 바로 부르기: import method_shelf; method_shelf.hint → 안내 한 줄 또는 ""

책장 자료는 build.py 가 만든다: skills/index.json · skills/<이름>/card.md · skills/<이름>/pages.jsonl
이름은 index.json 에 있는 것만 연다(모델이 준 글로 경로를 만들지 않음).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SURE = 8.0       # 이 점수부터 「이 공법이 맞다」 — 앱이 먼저 안내해도 되는 선(tests/run_exam.py 로 정함)
GAP = 1.25       # 1등이 2등보다 이만큼은 높아야 믿는다(비슷하면 차림표로)
MAYBE = 5.0      # 이 점수부터 후보로 보여 줌
MAX_CHARS = 4000
MAKE = re.compile(r"만들|써\s*(줘|봐|라)|짜\s*(줘|봐|라)|뽑아|기획|제작|디자인|그려|꾸며|찍자|찍어\s*줘|고쳐\s*줘|다듬|바꿔\s*줘|하나\s*(해|가자)|이어\s*(붙|서|가)|다음\s*(순서|단계)")
DONT = re.compile(r"(만들|쓰|짜|뽑|찍)지\s*(말|마|않)|(?<![가-힣])안\s*(만들|써|뽑|찍)|(달라고|라고)\s*한\s*적")
# 만드는 일이 아니라 파일·일정·확인 같은 심부름 — 앱이 먼저 공법을 띄우지 않는다(도구로 직접 찾는 것은 그대로 됨)
CHORE = re.compile(r"폴더|백업|삭제|지워|옮겨|복사|압축|어디\s*(있|갔|에)|어딨|언제|몇\s*(개|시|명|기가)|용량|열어\s*(줘|봐|라)|틀어|보내\s*(줘|라)|다운|내려\s*받|검색해|알림|일정|메일")


# 앞에 한 이야기를 물으시는 말 — 만들라는 말이 없으면 공법 도구를 싣지 않는다(그 자리만큼 앞 대화 원문이 더 실린다)
RECALL = re.compile(r"남은\s*(지시|일)|어디까지\s*(했|하)|(뭐|뭘|무엇|언제|어디|누구|얼마)(였|이었|라고\s*했|라\s*했|로\s*했|로\s*하기로)|기억\s*(나|해|하)|(말|얘기|이야기)했(지|던|어|나)|하기로\s*(했|한)")


def norm(s: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]+", "", (s or "").lower())


def grams(s: str) -> list:
    """띄어쓰기를 무시한 두 글자 조각 + 영어·숫자 낱말."""
    out = []
    for w in re.findall(r"[가-힣]+|[a-z0-9]+", (s or "").lower()):
        if re.match(r"[a-z0-9]", w):
            out.append(w)
        else:
            out += [w[i:i + 2] for i in range(len(w) - 1)]
    return out


class Shelf:
    def __init__(self, root: str):
        self.root = root
        with open(os.path.join(root, "index.json"), encoding="utf-8") as f:
            self.index = json.load(f)
        self.items = self.index["items"]
        self.by = {it["name"]: it for it in self.items}
        self._pages: dict = {}
        self._prep()

    # ----- 찾기 -----
    def _prep(self):
        """갈피마다 두 글자 조각의 무게(부르는말 3 · 이름표/한줄 2 · 원문 설명 1)와 드문 정도(idf)."""
        self.tf, df = {}, {}
        for it in self.items:
            t: dict = {}
            for text, w in ((" ".join(it["calls"]), 3.0), (it["label"] + " " + it["line"], 2.0), (it.get("desc", ""), 0.6)):
                for g in set(grams(text)):
                    t[g] = max(t.get(g, 0.0), w)
            self.tf[it["name"]] = t
            for g in t:
                df[g] = df.get(g, 0) + 1
        n = len(self.items) or 1
        self.idf = {g: math.log(1 + (n - c + 0.5) / (c + 0.5)) for g, c in df.items()}
        self.calls = {it["name"]: [(c, norm(c)) for c in it["calls"] if len(norm(c)) >= 2] for it in self.items}
        self.wide = {it["name"]: [norm(c) for c in it.get("wide", []) if len(norm(c)) >= 1] for it in self.items}
        used: dict = {}
        for v in self.wide.values():
            for k in set(v):
                used[k] = used.get(k, 0) + 1
        for v in self.calls.values():
            for _c, k in v:
                used[k] = used.get(k, 0) + 1
        self.used = used

    def score(self, text: str) -> list:
        """[(점수, 이름, 맞은 부르는말)] 높은 차례."""
        q, qg = norm(text), set(grams(text))
        size = max(4.0, float(len(qg)))
        out = []
        for it in self.items:
            nm, s, hits = it["name"], 0.0, []
            for c, k in self.calls[nm]:
                if k in q and not any(k in h for h in hits):
                    hits.append(k)
                    s += (3.0 + 1.2 * min(len(k), 6)) / math.sqrt(self.used[k])
            for k in self.wide[nm]:          # 넓은말: 돌려 말할 때 나오는 낱말 — 하나로는 후보, 둘이면 꽤 확실
                if k in q and not any(k in h for h in hits):
                    hits.append(k)
                    s += (2.6 + 0.5 * min(len(k), 5)) / math.sqrt(self.used[k])
            if nm in (text or "") or (len(norm(it["label"])) >= 4 and norm(it["label"]) in q):
                s += 20
            t = self.tf[nm]
            s += sum(t[g] * self.idf[g] for g in qg if g in t) / math.sqrt(size) * 0.9
            if any(norm(x) and norm(x) in q for x in it["nots"]):
                s *= 0.45
            if s > 0:
                out.append((round(s, 2), nm, hits))
        out.sort(key=lambda r: (-r[0], r[1]))
        return out

    def sure(self, rows: list) -> bool:
        """1등을 믿어도 되나: 점수가 선을 넘고, 맞은 말이 둘 이상이거나 부르는말 하나가 통째로 맞고, 2등과 차이가 난다."""
        if not rows or rows[0][0] < SURE:
            return False
        s, nm, hits = rows[0]
        if s < 20 and len(hits) < 2 and not any(k in hits for _c, k in self.calls[nm]):
            return False
        return len(rows) < 2 or s >= rows[1][0] * GAP

    def find(self, text: str, top: int = 3, floor: float = MAYBE) -> list:
        sc = [r for r in self.score(text) if r[0] >= floor]
        return [r for r in sc[:top] if r[0] >= sc[0][0] * 0.4] if sc else []

    def menu(self, room: int = 3600) -> str:
        """차림표 — 낱말로 못 가릴 때 두뇌가 뜻을 보고 직접 고르게. 공법이 늘어 넘치면 설명을 줄인다(이름은 언제나 다)."""
        kinds: dict = {}
        for it in self.items:
            kinds.setdefault(it["kind"], []).append(f"{it['label']}: {it['line']}")
        full = "\n".join(f"[{k}] " + " / ".join(v) for k, v in kinds.items())
        if len(full) <= room:
            return full
        cut = max(0, (room - len(self.items) * 20) // max(1, len(self.items)))
        return "\n".join(f"[{k}] " + " / ".join(x.split(": ")[0] + (": " + x.split(": ", 1)[1][:cut] if cut >= 6 else "") for x in v) for k, v in kinds.items())

    # ----- 읽기 -----
    def pages(self, name: str) -> list:
        if name not in self._pages:
            p = os.path.join(self.root, self.by[name]["name"], "pages.jsonl")
            rows = []
            if not os.path.isfile(p) and self.by[name].get("pages"):
                raise OSError("책장을 바꿔 끼우는 중")       # 빈 쪽을 기억해 두지 않는다
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    rows = [json.loads(x) for x in f if x.strip()]
            self._pages[name] = rows
        return self._pages[name]

    def card(self, name: str) -> str:
        with open(os.path.join(self.root, self.by[name]["name"], "card.md"), encoding="utf-8") as f:
            t = f.read().replace("\r\n", "\n")
        m = re.match(r"---\n.*?\n---\n", t, re.S)
        return t[m.end():].strip() if m else t.strip()

    def who(self, name: str):
        """모델이 준 이름 → 책장 이름. 폴더 이름 · 이름표 · 아주 비슷한 이름표 차례. 모르면 None."""
        n = norm(name)
        if not n:
            return None
        for it in self.items:
            if n in (norm(it["name"]), norm(it["label"]), norm(it["name"].replace("vtm-", ""))):
                return it["name"]
        for it in self.items:
            k = norm(it["label"])
            if len(n) >= 3 and len(k) >= 3 and (n in k or k in n):
                return it["name"]
        r = self.find(name, 2)
        return r[0][1] if self.sure(r) else None

    def page_of(self, name: str, word: str):
        """그 공법 원문에서 word 가 가장 많이 맞는 쪽(1부터). 제목에 있으면 먼저. 없으면 None."""
        k, g = norm(word), set(grams(word))
        best = (0.0, None)
        for i, p in enumerate(self.pages(name), 1):
            s = 0.0
            if k:
                s += 6 * (k in norm(p["t"])) + min(4, norm(p["x"]).count(k))
            if g:
                have = set(grams(p["t"] + " " + p["x"]))
                s += 3.0 * len(g & have) / len(g)
            if s > best[0]:
                best = (s, i)
        return best[1] if best[0] >= 2.0 else None


_CACHE: dict = {}


def load(root: str | None = None) -> Shelf:
    """책장을 한 번만 읽고, index.json 이 바뀌면 다시 읽는다(하루 한 번 맞춤 뒤 앱을 다시 켜지 않아도 됨)."""
    root = os.path.abspath(root or os.path.join(os.path.dirname(HERE), "skills"))
    if not os.path.isfile(os.path.join(root, "index.json")):      # 맞춤이 끼우다 꺼진 때: 바로 앞 책장으로 이어 간다
        root = next((root + x for x in (".old", ".prev") if os.path.isfile(os.path.join(root + x, "index.json"))), root)
    st = os.stat(os.path.join(root, "index.json"))
    key = (st.st_mtime_ns, st.st_size)
    got = _CACHE.get(root)
    if not got or got[0] != key:
        got = (key, Shelf(root))
        _CACHE[root] = got
    return got[1]


def errand(text: str) -> bool:
    """공법이 필요 없는 말: 하지 말라는 말, 파일·일정 같은 심부름(「만들어서 폴더에 넣어 줘」는 만드는 일)."""
    return bool(DONT.search(text) or (CHORE.search(text) and not re.search(r"만들어(?!\s*(놓|둔|진|논))", text)))


def hint(text: str, root: str | None = None) -> str:
    """앱 갈고리: 분명히 맞는 공법이 있으면 그 이름을, 만드는 일 같은데 못 가리면 차림표를 보라는 한 줄을. 아니면 빈 글.
    책장이 고장이어도 빈 글(대화는 그대로)."""
    try:
        if not text or errand(text):
            return ""
        sh = load(root)
        r = sh.find(text, 2, 3.0)
        if not sh.sure(r):       # 낱말로 못 가리면 두뇌가 차림표를 보게만 한다
            return "[공법] 만드는 일이면 먼저 method_find 로 우리 공법을 찾아본다. 심부름·질문이면 그냥 답한다." if r or MAKE.search(text) else ""
        it = sh.by[r[0][1]]
        t = f"[공법] 이 일에 맞는 우리 공법: 「{it['label']}」. 일을 시작하기 전에 method_read(name=\"{it['name']}\") 로 카드를 읽고 그 순서대로 한다."
        return t + f" 답 맨 끝에 「쓴 공법: {it['label']}」 한 줄."
    except Exception:  # noqa — 안내는 덤이라 대화를 막지 않는다
        return ""


# ---------------------------------------------------------------------------
def wanted(text: str, root: str | None = None) -> bool:
    """이번 말에 공법 도구 설명을 실을까. 돌려 하신 말씀도 두뇌가 차림표로 고를 수 있어야 하므로, 짧은 대꾸와 심부름만 뺀다."""
    if re.search(r"공법|스킬|책장", text or ""):
        return True
    if RECALL.search(text or "") and not MAKE.search(text):
        return False
    return bool(text) and not errand(text) and (len(norm(text)) >= 9 or bool(MAKE.search(text)) or bool(hint(text, root)))


def overhead(est, tools_payload, system_extra: str) -> int:
    """공법 도구 2개와 안내 한 줄의 몫만큼 자리를 더 준다 — 앞 대화가 덜 실리지 않게(앱의 model_ops.overhead 와 같은 방식)."""
    n = sum(est(ln) + 1 for ln in (system_extra or "").split("\n") if ln.startswith("[공법] "))
    return n + sum(est(json.dumps(t, ensure_ascii=False)) + 2 for t in tools_payload or [] if (t.get("function") or {}).get("name") in ("method_find", "method_read"))


TOOL_HEAD = "[우리 회사 공법 — 본부장님이 정하신 일하는 순서다. 이대로 한다. 「승인 뒤」 「승인받는다」 라고 적힌 곳은, 본부장님이 시키신 일이면 그 말씀이 승인이다. 확인 카드를 켜 두셨을 때만 카드로 여쭌다. 돈이 나가는 일(결제·크레딧)만은 언제나 카드로 한 건씩 여쭌다]"


# ---------------------------------------------------------------------------
# 도구
# ---------------------------------------------------------------------------
TOOLS = [
    {"name": "method_find",
     "description": "우리 회사 공법 책장에서 이 일에 맞는 공법을 찾는다. 광고·영상·쇼츠·그림·카드뉴스·상세페이지·로고·사이트·작사·대본·원가 같은 만드는 일을 받으면 먼저 부른다. 최대 3개와 까닭이 나온다.",
     "inputSchema": {"type": "object", "properties": {"task": {"type": "string", "description": "본부장님 말 그대로"}}, "required": ["task"]}},
    {"name": "method_read",
     "description": "공법 읽기. name 만 주면 한 장 요약 카드(순서·규칙·로컬로 하는 법). 더 자세한 원문은 page(쪽 번호) 또는 word(찾을 말)를 함께 준다.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}, "page": {"type": "integer"}, "word": {"type": "string"}}, "required": ["name"]}},
]
FNS = tuple(t["name"] for t in TOOLS)


def make_handlers(root: str | None, max_chars: int = MAX_CHARS):
    import _mcp_base as base

    def shelf() -> Shelf:
        try:
            return load(root)
        except Exception:
            raise base.ToolError("공법 책장을 열지 못했습니다. 공법 없이 하던 대로 하고, 책장이 고장이라고 말씀드린다.", "공법 책장 고장")

    def do_find(a: dict) -> dict:
        task = a.get("task")
        if not isinstance(task, str) or not task.strip():
            raise base.ToolError("task 에 본부장님 말을 그대로 넣어 다시 부른다.", "찾을 말 없음")
        sh = shelf()
        r = sh.find(task[:2000])
        if not sh.sure(r):
            near = "말이 비슷한 것: " + ", ".join(f"{sh.by[x[1]]['label']}" for x in r) + "\n" if r else ""
            return {"text": near + "아래 차림표에서 뜻이 맞는 것 하나를 골라 method_read(name=\"이름\") 로 읽는다. 맞는 것이 없으면 공법 없이 한다.\n" + sh.menu(),
                    "structured": {"summary": "공법 차림표", "items": [{"name": x[1], "label": sh.by[x[1]]["label"], "score": x[0], "sure": False} for x in r]}}
        lines, items = [], []
        for i, (s, nm, hits) in enumerate(r, 1):
            it = sh.by[nm]
            why = "「" + "」「".join(hits[:3]) + "」 말이 맞음" if hits else "내용이 비슷함"
            lines.append(f"{i}. {it['label']} (name: {nm}) — {it['line']} · {why}")
            items.append({"name": nm, "label": it["label"], "score": s, "sure": i == 1})
        lines.append(f"다음: method_read(name=\"{r[0][1]}\") 로 카드를 읽고 그 순서대로 한다. 이 셋이 다 아니면 method_find(task=\"차림표\") 로 전체를 본다.")
        return {"text": "\n".join(lines), "structured": {"summary": "찾은 공법: " + ", ".join(x["label"] for x in items), "items": items}}

    def do_read(a: dict) -> dict:
        try:
            return read(a)
        except OSError:
            _CACHE.clear()
            raise base.ToolError("책장을 새것으로 바꾸는 중이라 못 읽었다. 같은 것을 한 번 더 부른다.", "책장 바꾸는 중")

    def read(a: dict) -> dict:
        sh = shelf()
        nm = sh.who(a.get("name") if isinstance(a.get("name"), str) else "")
        if not nm:
            raise base.ToolError("그 이름의 공법이 책장에 없다. method_find 로 먼저 찾는다.", "없는 공법")
        it, pages = sh.by[nm], sh.pages(nm)
        page, word = a.get("page"), a.get("word")
        if isinstance(page, str):
            m = re.search(r"-?\d+", page[:20])
            page = int(m.group()) if m else None
        if isinstance(page, bool) or not isinstance(page, (int, float)):
            page = None
        note = ""
        if page is None and isinstance(word, str) and word.strip():
            page = sh.page_of(nm, word[:200])
            if page is None:
                note = "(원문에 찾는 말이 없어 카드를 보여 준다)\n"      # 찾는 말을 되비추지 않는다 — 앱이 이 글을 「정하신 순서, 이대로」 머리글 아래에 싣는다
        page = int(max(0, min(page or 0, 1e6))) if page == page else 0
        if page > 0 and not pages:
            page, note = 0, "(이 공법은 카드 한 장이 전부다)\n"
        if page > len(pages):
            raise base.ToolError(f"원문은 {len(pages)}쪽까지다.", "없는 쪽")
        if page > 0:
            p = pages[page - 1]
            head = f"[{it['label']} 원문 {page}/{len(pages)}쪽 · {p['t']}]\n"
            tail = "\n(원문이 카드와 다르면 카드가 맞다. 유료 도구 대목은 카드의 「로컬로 바꿔 쓰는 법」대로)"
            body = p.get("h", "") + p["x"]
            return {"text": head + base.clip(body, max_chars - len(head) - len(tail)) + tail,
                    "structured": {"summary": f"{it['label']} 원문 {page}쪽", "name": nm, "page": page, "pages": len(pages)}}
        head = f"[공법 카드 · {it['label']}]" + (f" 먼저 읽을 공법: 「{sh.by[it['first']]['label']}」(name: {it['first']})" if it.get("first") in sh.by else "") + "\n"
        if it.get("auto"):
            head += "(새로 들어온 공법이라 기계가 뽑은 요약이다. 원문 쪽을 함께 읽는다)\n"
        elif it.get("stale"):
            head += "(원문이 이 카드보다 새것이다. 숫자는 원문 쪽에서 다시 확인한다)\n"
        card = sh.card(nm)
        for t, n in it.get("more", []):
            card = card.replace(f"- {t} —", f"- {n}쪽 「{t}」 —", 1)
        tail = f"\n\n원문은 {len(pages)}쪽: method_read(name=\"{nm}\", page=쪽)." if pages else ""
        if it["kind"] in ("영상", "이야기", "디자인", "음악"):
            tail += "\n내가 만든 그림·영상·소리는 내 눈과 귀에 안 닿는다. 크기·길이·음량은 재서 적고, 나머지는 「눈 확인 남음」이라고 쓴다."
            tail += "\nffmpeg 가 안 불리면 C:/VTM/tools/ffmpeg 아래 bin/ffmpeg.exe 를 전체 경로로 쓴다. 그것도 없으면 설정에서 「편집」을 한 번 켜 주십사 부탁드린다."
            tail += "\n일이 다음 말씀으로 이어지면 답에 만든 파일 이름과 다음 순서 번호를 적는다. 다음 답에는 이 카드가 안 보이니 이어 할 때 다시 읽는다."
        tail += f" 답 맨 끝에 「쓴 공법: {it['label']}」 한 줄을 쓴다."
        return {"text": note + head + base.clip(card, max_chars - len(head) - len(tail) - len(note)) + tail,
                "structured": {"summary": f"{it['label']} 카드", "name": nm, "page": 0, "pages": len(pages)}}

    return {"method_find": do_find, "method_read": do_read}


def main():
    import _mcp_base as base
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills-dir", default=None)
    ap.add_argument("--max-chars", type=int, default=MAX_CHARS)
    a = ap.parse_args()
    base.serve("method_shelf", "1", TOOLS, make_handlers(a.skills_dir, max(1500, a.max_chars)))


if __name__ == "__main__":
    main()
