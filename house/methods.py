# -*- coding: utf-8 -*-
"""만드는 법 책장: 켜질 때 한 번 읽어 두고, 말씀에서 일의 종류를 가려 그 일의 핵심만 짧게 꺼낸다.

책장은 이 저장소에 없다. 설정의 skills_dir(없으면 앱 폴더의 skills)에 주인이 놓는다. 꼴:
  index.json {version, items:[{name, label, line, kind, calls, wide, nots, first}]} · <이름>/card.md · <이름>/pages.jsonl
  <이름>/use.json(있으면) {tasks:[일의 종류], core:[한 줄…], order:[차례…], values:{video|image|voice|music|speech:{tools,models,res,max_sec,add,avoid,refs}}, check:[…]}
use.json 이 없는 옛 책장이면 card.md 의 「순서」 「꼭 지킬 것」 「끝났다고 말할 기준」 에서 꺼낸다. 책장이 없으면 모두 빈 값이고 집은 그대로 돈다.
"""
from __future__ import annotations

import json
import os
import re

import kids

# 일의 종류를 가리는 말. 앞에 있을수록 좁은 일
TASKS = (
    ("립싱크", r"립\s*싱크|입\s*모양|노래\s*부르는|따라\s*부르"), ("대사", r"대사|말하는\s*(영상|컷|장면)|발화|말소리"), ("숏드라마", r"숏\s*드라마|웹\s*드라마|드라마"), ("뮤비", r"뮤비|뮤직\s*비디오|\bMV\b"),
    ("키네틱", r"키네틱|모션\s*그래픽|움직이는\s*글|리릭|가사\s*영상|타이포"), ("상세", r"상세\s*페이지|상세\s*(만|짜|써|이미지)|제품\s*상세"), ("카드", r"카드\s*뉴스|캐러셀|인스타\s*카드"), ("썸네일", r"썸네일|섬네일|표지"),
    ("로고", r"로고|심볼|워드\s*마크"), ("시나리오", r"시나리오|대본|시놉시스|로그라인|이야기\s*(써|짜)|소설"), ("콘티", r"콘티|스토리\s*보드|컷\s*표|샷\s*리스트"), ("가사", r"가사|작사|후렴"), ("음악", r"작곡|수노|노래\s*만들|비트|배경\s*음악|브금"),
    ("소리", r"효과음|현장음|소리\s*(입|넣|다시)|더빙"), ("전신", r"전신|머리부터|발끝|런웨이|워킹|기럭지|등신"), ("얼굴", r"얼굴\s*(복원|뭉개|고정|시트|고쳐|보정)|캐릭터\s*시트|같은\s*(사람|얼굴)|인물\s*고정"), ("연기", r"연기|표정|감정"),
    ("광고", r"광고|홍보\s*영상|커머셜|브랜드\s*필름|\bCF\b"), ("설명", r"설명\s*(영상|쇼츠)|정보\s*(영상|쇼츠)|정리\s*쇼츠"), ("인터뷰", r"인터뷰|대담|Q\s*&\s*A"), ("쇼츠", r"쇼츠|릴스|숏폼|틱톡|세로\s*영상"), ("단편", r"단편|영화(?!관)|시네마|예고편"),
    ("애니", r"애니|만화|웹툰풍|그림체"), ("3D", r"3\s*D|쓰리\s*디|블렌더"), ("인테리어", r"인테리어|공간\s*색|벽지|가구\s*배치"), ("웹", r"웹\s*사이트|홈페이지|랜딩|웹\s*효과"),
    ("영상", r"영상|동영상|비디오|\d+\s*초\s*짜리|컷"), ("사진", r"사진|이미지|화보|그림|인물"))
MOVIE = {"립싱크", "대사", "숏드라마", "뮤비", "전신", "얼굴", "연기", "광고", "설명", "인터뷰", "쇼츠", "단편", "애니", "영상", "콘티"}
MAKE = re.compile(r"만들|만드|써\s*(줘|봐|라|주)|짜\s*(줘|봐|라|주)|뽑아|기획|제작|디자인|그려|찍자|찍어|고쳐|다듬|바꿔|이어\s*붙|편집|생성|입혀|넣어|하나\s*(해|가자)|가자|해\s*(줘|봐|주)")
ERRAND = re.compile(r"폴더|백업|삭제|지워|옮겨|복사|압축|어디\s*(있|갔|에)|언제|용량|열어\s*(줘|봐|라)|받아\s*(줘|놔)|설치|깔아|몇\s*(개|시|기가)")
ASK = re.compile(r"(뭐야|뭐지|뭐였|무엇|왜|어때|알아\??|맞아\??|했어\??|됐어\??|인가\??|인가요|일까)\s*\??\s*$")


def size(text) -> int:
    """어림 토큰(한글 한 글자 = 1쯤, 영어 · 숫자는 네 글자에 하나)."""
    k = len(re.findall(r"[가-힣]", text))
    return k + (len(text) - k) // 4


class Methods:
    def __init__(self, folder):
        self.folder, self.items, self.why = folder, [], ""
        self.load()

    # ---------------------------------------------------------------- 읽기
    def load(self) -> int:
        out = []
        try:
            with open(os.path.join(self.folder, "index.json"), encoding="utf-8") as f:
                rows = json.load(f)["items"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.items, self.why = [], type(e).__name__
            return 0
        for r in rows:
            n = str(r.get("name") or "")
            if not re.fullmatch(r"[\w가-힣\-]{1,80}", n):
                continue
            u = self._use(n)
            tasks = u.get("tasks") or [t for t, rx in TASKS[:-2] if re.search(rx, " ".join(r.get("calls") or []), re.I)]
            out.append({"name": n, "label": str(r.get("label") or n), "kind": r.get("kind") or "", "calls": [str(c) for c in r.get("calls") or [] if len(str(c)) >= 2], "nots": [str(c) for c in r.get("nots") or []], "first": r.get("first") or "", "tasks": tasks, "base": bool(u.get("base")), **{k: u.get(k) or d for k, d in (("core", []), ("order", []), ("values", {}), ("check", []))}})
        self.items, self.why = out, ""
        return len(out)

    def _use(self, n) -> dict:
        try:
            with open(os.path.join(self.folder, n, "use.json"), encoding="utf-8") as f:
                o = json.load(f)
                return o if isinstance(o, dict) else {}
        except (OSError, ValueError):
            pass
        try:
            with open(os.path.join(self.folder, n, "card.md"), encoding="utf-8") as f:
                t = f.read()
        except OSError:
            return {}

        def part(h):
            m = re.search(rf"^##\s*{h}\s*$(.*?)(?=^##\s|\Z)", t, re.M | re.S)
            return [re.sub(r"^\s*(?:[-*]|\d+\.)\s*", "", x).replace("**", "").strip() for x in (m.group(1) if m else "").splitlines() if x.strip()]
        return {"order": part("순서"), "core": part("꼭 지킬 것"), "check": part("끝났다고 말할 기준")}

    # ---------------------------------------------------------------- 가리기
    @staticmethod
    def tasks(text) -> list:
        """이 말씀이 무슨 일인가(좁은 것부터)."""
        return [n for n, rx in TASKS if re.search(rx, str(text or ""), re.I)]

    def pick(self, text, most=3) -> list:
        """맞는 법을 좁은 것부터. 영상이면 바탕이 되는 법(base)을 끝에 함께."""
        t, low = self.tasks(text), re.sub(r"\s+", "", str(text or "").lower())
        rows = []
        for k, x in enumerate(self.items):
            if x["base"]:
                continue
            call = max((len(re.sub(r"\s+", "", c)) for c in x["calls"] if re.sub(r"\s+", "", c.lower()) in low), default=0)
            same = [t.index(n) for n in x["tasks"] if n in t]
            if not call and not same or any(re.sub(r"\s+", "", c.lower()) in low for c in x["nots"]) and not call:
                continue
            rows.append((-(call * 2 + (6 - min(same) if same else 0) + (3 if same and x["tasks"][0] == t[0] else 0)), k, x))
        rows.sort(key=lambda r: r[:2])
        got = [r[2] for r in rows if r[0] <= max(-2, rows[0][0] * 0.45)][:most] if rows else []
        base = [x for x in self.items if x["base"] and (MOVIE & set(t) or any(x["name"] == y["first"] for y in got))]
        return got[:most - len(base[:1])] + base[:1] if base else got

    # ---------------------------------------------------------------- 꺼내기
    def for_task(self, text, room=850, sure=True) -> str:
        """말씀 뒤에 붙일 짧은 글(없으면 빈 글). sure=False 는 만드는 일이 분명할 때(컷 표를 짤 때)가 아니라 대화일 때."""
        text = str(text or "")[:3000]
        if not self.items or kids.say_blocked(text) or not sure and (not MAKE.search(text) or ERRAND.search(text) or ASK.search(text.strip())):
            return ""
        xs = self.pick(text)
        if not xs:
            return ""
        out = ["[만드는 법 — " + " · ".join(x["label"] for x in xs) + "] 말씀이 늘 먼저다."]
        v, check = self._merge(xs), [c for x in xs for c in x["check"]]
        vals = self._say(v)
        tail = ([vals] if vals else []) + ["마지막에 볼 것: " + " / ".join(check[:6])] * bool(check)
        used, parts = size("\n".join(out + tail)), []
        for n, x in enumerate(xs):
            share = (room - used) * (0.6 if n == 0 and len(xs) > 1 else 1 / max(1, len(xs) - n))
            head, got = f"▸ {x['label']}", []
            lines = ([f"차례: " + " → ".join(x["order"][:9])] if x["order"] and (n == 0 or x["base"] and len(xs) == 1) else []) + ["- " + c for c in x["core"]]
            for ln in lines:
                if size("\n".join([head, *got, ln])) > share:
                    ln = ln[:0] if got else ln[:int(share * 1.1)]
                    if not ln:
                        continue
                got.append(ln)
            if got:
                parts.append("\n".join([head, *got]))
                used += size(parts[-1])
        return "\n".join(out + parts + tail)

    @staticmethod
    def _merge(xs) -> dict:
        """앞의 법이 이기고, 빈 칸만 뒤의 법으로. 덧붙일 말과 뺄 말은 모은다."""
        out = {}
        for x in xs:
            for kind, v in (x["values"] or {}).items():
                o = out.setdefault(kind, {})
                for k, w in v.items() if isinstance(v, dict) else ():
                    if k in ("add", "avoid"):
                        o[k] = list(dict.fromkeys([*o.get(k, []), *w]))
                    else:
                        o.setdefault(k, w)
        return out

    @staticmethod
    def _say(v) -> str:
        ko, out = {"video": "영상", "speech": "말하는 컷", "image": "그림", "voice": "목소리", "music": "음악"}, []
        for k, o in v.items():
            bits = [f(o[a]) for a, f in (("res", str), ("max_sec", lambda x: f"한 컷 {x}초까지"), ("models", lambda x: "모델 " + ", ".join(x[:3])), ("refs", lambda x: "참고 묶음 " + " → ".join(x))) if o.get(a)]
            if bits:
                out.append(f"{ko.get(k, k)}: " + " · ".join(bits))
        return "값: " + " | ".join(out) if out else ""

    def fields(self, text) -> dict:
        """컷 표가 바로 쓰는 값 {video:{tools,models,res,max_sec,add,avoid,refs}, speech:…, image:…}."""
        return self._merge(self.pick(text)) if self.items else {}

    def check(self, text) -> list:
        """다 만든 뒤 살필 것."""
        return [c for x in self.pick(text) for c in x["check"]]

    def public(self) -> dict:
        return {"n": len(self.items), "items": [{"name": x["name"], "label": x["label"], "kind": x["kind"], "tasks": x["tasks"]} for x in self.items]}
