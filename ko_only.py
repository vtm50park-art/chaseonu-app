#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""10판 한국어 거름 — 답에 중국어가 섞이면 한자만 빼서 「, 。」 만 남기지 않고, 그 문장을 통째로 뺀다.

뿌리(9판까지): server.strip_hanja 가 스트림 조각마다 따로 불렸다. 조각이 「中文」「，」「中」「。」 로 나뉘면 한자 조각은 빈 글이 되고,
한자가 없는 부호 조각은 그대로 지나가 부호만 남은 줄이 됐다. 조각이 안 나뉘어도 문장 뼈대(파일 이름·영어)만 남았다.

여기서는 조각이 아니라 문장·줄로 판정한다(KoFilter).
- 한자가 하나도 없던 답은 글자 하나 안 바꾼다(이모지·가나·영어·코드·표·「---」·빈 줄). 전각 부호·숫자·영문(，。（）～１Ａ)만 보통 글자로 바꾼다.
  「」 는 앱 말투에 쓰는 한국어 따옴표라 그대로 둔다.
- 괄호 속 한자 병기 「학교(學校)」 는 병기만 뺀다. 그 밖에 한자가 든 문장은 조각을 남기지 않고 문장째 뺀다(lost) → 부르는 쪽이 한 번만 다시 받는다.
- 다 빠진 줄은 줄바꿈까지 없앤다. 한자가 섞인 답에서 부호뿐인 줄(——·……·~·---)은 앞뒤 줄이 다 살아남았을 때만 남긴다.
- 코드 블록·`한 줄 코드`·C:\\ 경로·주소 안은 건드리지 않는다(코드 속 중국어 설명 주석만 뺀다).
- 흘려 보내기: 한글이 나온 문장은 글자마다 바로 내보낸다. 아직 한글이 없는 문장(영어·부호로 시작)은 문장이 끝나거나 한글이 나올 때까지,
  부호뿐인 줄은 다음 줄이 살아남는 것을 볼 때까지 쥐고 있는다. 그래서 부호만 남은 줄은 한순간도 화면에 안 나간다.
표준 라이브러리만 쓴다. 되돌리는 것(거부·막기)은 없다 — 글을 고를 뿐이다.
"""
from __future__ import annotations

import re

HAN = "\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\U00020000-\U0002EBEF"
HAN_RX = re.compile(f"[{HAN}]")
KOR_RX = re.compile("[가-힣ㄱ-ㆎ]")
WORD_RX = re.compile(r"[0-9A-Za-z가-힣ㄱ-ㆎ\u3040-\u30FF]")
FW = {"、": ",", "。": ".", "\u3000": " ", **{chr(c + 0xFEE0): chr(c) for c in range(0x21, 0x7F) if chr(c) not in "*_`|<>\\"}}      # 뒤의 것은 화면에서 표·굵게로 읽혀 그대로
FW_CLS = "".join(FW).replace("－", r"\－").replace("］", r"\］")
FW_RX = re.compile(f"[{FW_CLS}]")
STOP = "，、。．；：！？（）"                      # 경로·주소가 여기서 끝난다
NOTE = "일부 문장이 잘려 다시 물어봐 주세요."
NOTE_ALL = "답이 깨져서 나왔습니다. 다시 물어봐 주세요."
AGAIN = ("[앱 안내 — 본부장님 말씀 아님] 방금 답에 중국어가 섞여 버렸습니다. 같은 내용을 처음부터 끝까지 한국어로만 다시 쓰세요. "
         "한자·중국어 문장·중국어 부호(，。、)는 한 글자도 쓰지 마세요. 파일 이름·프로그램 이름은 영어 그대로 두세요.")
AGAIN_TOOLS = " 도구를 써야 하는 일이면 도구를 부르세요."
HOLD_MAX = 160                  # 한글 없이 이만큼 이어지면(영어 답 등) 기다리지 않고 내보낸다

_RULE = re.compile(r"^\s*([-*_]{3,}|\|[\s:|-]+\|)\s*$")
_FENCE = re.compile(r"^\s*```")
_PREFIX = re.compile(r"^\s*(?:(?:>|[-*+•]|\d+[.)]|#{1,6})\s+)*")
_SEP_ROW = re.compile(r"^\s*\|(\s*:?-+:?\s*\|)+\s*$")
_END = re.compile(rf"[。！？]+[」』\"'”’)）*]*\s*|[.!?…]+[」』\"'”’)）*]*(?:\s+|(?=[{HAN}])|$)")
# 이름 그대로 지킬 것: `코드` · 드라이브 경로 · 주소
_KEEP = re.compile(rf"`[^`\n]+`|[A-Za-z]:[\\/](?:[^\s\\/{STOP}\"'`]+[\\/])*[^\s\\/{STOP}\"'`]*|https?://[^\s{STOP}<>\"'`]+")
_PAIR = re.compile(rf"(?<=[0-9A-Za-z가-힣」』\"'”’*`])[ \t]*[(（]([^()（）\n]*[{HAN}][^()（）\n]*)[)）]")
_TITLE = (("本部長", "본부장"), ("本部长", "본부장"))


def _n(rx, s) -> int:
    return len(rx.findall(s))


def _split_keep(s: str) -> list:
    """[(글, 그대로 지킬 것인가)]. 경로·주소 뒤에 띄어쓰기 없이 중국어 문장이 붙은 것은 지키지 않는다(한자 12자 넘음)."""
    out, i = [], 0
    for m in _KEEP.finditer(s):
        han = _n(HAN_RX, m.group(0))
        if han > 12 or (han and m.group(0)[0] == "`" and not re.search(r"[A-Za-z0-9\\/._=$-]", m.group(0))):
            continue
        if m.start() > i:
            out.append((s[i:m.start()], False))
        out.append((m.group(0), True))
        i = m.end()
    if i < len(s):
        out.append((s[i:], False))
    return out


def loose_han(s: str) -> int:
    """지킬 이름 밖의 한자 수."""
    return sum(_n(HAN_RX, t) for t, k in _split_keep(s) if not k) if HAN_RX.search(s) else 0


def conv(s: str) -> str:
    """전각 부호·숫자·영문 → 보통 글자. 쉼표·마침표 뒤에 글자가 바로 붙어 있으면 한 칸 띄운다(숫자 사이는 붙임)."""
    if not FW_RX.search(s):
        return s
    parts = _split_keep(re.sub("～{2,}", "～", s))      # ~~ 는 화면에서 취소선으로 읽힌다
    out = []
    for i, (t, keep) in enumerate(parts):
        if keep:
            out.append(t)
            continue
        after = parts[i + 1][0][:1] if i + 1 < len(parts) else ""

        def sub(m):
            c = FW[m.group(0)]
            nx = t[m.end():m.end() + 1] or after
            pv = t[m.start() - 1:m.start()] if m.start() else ""
            if c not in ",.:;!?" or not nx or not (nx.isalnum() or nx in "`「『“‘\"'(（*") or (pv.isdigit() and nx.isdigit()):
                return c
            return c + " "
        out.append(FW_RX.sub(sub, t))
    return "".join(out)


def _unpair(s: str) -> str:
    """괄호 속 한자 병기 빼기: 학교(學校) → 학교 · 학교(學校, 배우는 곳) → 학교(배우는 곳). 한자와 한글이 한 덩어리면 그대로(그 문장이 빠진다)."""
    for a, b in _TITLE:
        s = s.replace(a, b)

    def sub(m):
        bits = [x.strip() for x in re.split(r"[,，、;；/·]", m.group(1))]
        left = [x for x in bits if x and not re.fullmatch(rf"[{HAN}\s。．.!！?？~～\-]+", x)]
        return m.group(0) if any(HAN_RX.search(x) for x in left) else "(" + ", ".join(left) + ")" if left else ""
    return _PAIR.sub(sub, s) if HAN_RX.search(s) else s


_LANG = r"(?:한자|중국어|중국\s*말|중문|간체|번체|일본어|일본\s*말|일어|일문)"
_ASKS = re.compile(_LANG + r"(?:로(?!\s*된)|\s*(?:단어|문장|인사|발음|표현|문법|뜻|번역|좀|가르|알려))|번역[^\n]{0,12}" + _LANG)


def wanted(said: str) -> bool:
    """사용자 말씀에 한자·중국어가 있거나 그 말로 쓰거나 뜻을 물으셨나 — 그 답은 거르지 않는다."""
    return bool(HAN_RX.search(str(said or "")) or _ASKS.search(str(said or "")))


class KoFilter:
    """글을 조각으로 넣으면(feed) 화면에 할 일 [("delta", 덧붙일 글) | ("reset", 이 답 글 전체)] 을 돌려준다. end() 로 닫는다.
    text = 지금까지의 최종 글(저장할 글) · han/kor = 한자·한글 수 · lost = 문장·줄이 빠졌나."""

    def __init__(self, free=False):
        self.free = free                # 거르지 않고 그대로 흘린다
        self.buf = self.done = self.pend = self.shown = ""
        self.cut = self.fence = self.table = self.bad_table = False
        self.han = self.kor = 0
        self.held: list = []            # 뒤를 봐야 정해지는 부호뿐인 줄
        self.lost = self.hole = False   # hole = 지금 코드 블록에서 중국어 줄이 빠졌나
        self.open = (0, 0, "")          # 코드 블록이 시작된 자리(앞·뒤)와 그 앞 빈 줄

    # ---------------- 문장·줄 ----------------
    @staticmethod
    def _cutup(body: str):
        """(끝난 문장들, 아직 안 끝난 문장)."""
        out, i = [], 0
        for m in _END.finditer(body):
            seg = body[i:m.end()]
            if not WORD_RX.search(seg) and not HAN_RX.search(seg):      # 부호뿐인 토막은 다음 문장에 붙인다
                continue
            out.append(seg)
            i = m.end()
        return out, body[i:]

    def _code(self, ln: str):
        """코드 블록 한 줄. 중국어 설명 주석만 빼고 코드는 글자 그대로."""
        if not HAN_RX.search(ln):
            return ln
        m = re.search(r"(?:^|(?<=\s))(?:#|//|--|::|REM\s|/\*|<!--|\*\s)", ln)
        if m and HAN_RX.search(ln[m.start():]):
            self.han, self.hole = self.han + _n(HAN_RX, ln[m.start():]), True
            ln = ln[:m.start()].rstrip()
        if HAN_RX.search(ln) and not re.search(r"[A-Za-z]", ln):      # 코드가 아니라 중국어 글
            self.han += _n(HAN_RX, ln)
            self.lost, self.hole, ln = True, True, ""
        return ln if ln.strip() else None

    def _line(self, ln: str):
        """끝난 줄 하나 → 내보낼 줄. None = 줄째 뺌."""
        if _FENCE.match(ln):
            self.fence, self.table = not self.fence, False
            return ln
        self.kor += _n(KOR_RX, ln)
        if self.fence:
            return self._code(ln)
        row = ln.lstrip().startswith("|")
        head, self.table = row and not self.table, row
        self.bad_table = self.bad_table and row
        if self.bad_table:                                      # 머리줄이 빠진 표는 표째
            self.han += loose_han(ln)
            return None
        h = loose_han(ln)
        self.han += h
        if not h:
            return conv(ln)
        ln = _unpair(ln)
        if row:
            if not loose_han(ln):
                return conv(ln)
            self.lost, self.bad_table = True, head
            return None
        pre = _PREFIX.match(ln).group(0)
        segs, rest = self._cutup(ln[len(pre):])
        left = [s for s in segs + ([rest] if rest else []) if not loose_han(s)]
        self.lost = self.lost or len(left) < len(segs) + bool(rest)
        out = conv("".join(left)).rstrip()
        if out.count("**") % 2:                                 # 굵게 표시의 한쪽만 남음
            out = out.replace("**", "")
        return pre + out.lstrip() if WORD_RX.search(out) else None

    def _peek(self, ln: str) -> str:
        """아직 안 끝난 줄에서 지금 보여도 되는 데까지."""
        if self.fence or re.match(r"\s*(\||`{1,3}$|$)", ln):
            return ""
        ln = _unpair(ln)
        pre = _PREFIX.match(ln).group(0)
        segs, rest = self._cutup(ln[len(pre):])
        out = conv("".join(s for s in segs if not loose_han(s)))
        m = HAN_RX.search(rest)
        head = rest[:m.start()] if m else rest
        if KOR_RX.search(head) or (not m and len(rest) >= HOLD_MAX):
            head = head.rstrip()
            while head and (head[-1] in FW or head[-1] in "([「『“‘`*"):      # 뒤 글자를 봐야 정해지는 부호는 한 글자 기다린다
                head = head[:-1].rstrip()
            out += conv(head)
        if not KOR_RX.search(out) and len(out) < HOLD_MAX:
            return ""
        return (pre + out).rstrip()

    # ---------------- 흐름 ----------------
    def _gap(self) -> str:
        """앞 줄과 새 줄 사이: 쥐고 있던 부호 줄 + 빈 줄. 사이에서 줄이 빠졌으면 부호 줄은 버리고 빈 줄은 하나까지."""
        if not self.cut:
            return "".join(self.held) + self.pend
        n = (self.pend + "".join(self.held)).count("\n")
        return "" if not self.done else ("\n\n" if n >= 2 else "\n")

    def _take(self, ln: str, nl: str):
        if not ln.strip() and not self.fence:
            self.pend += ln + nl
            return
        if not self.fence and not WORD_RX.search(ln) and not HAN_RX.search(ln) and not _SEP_ROW.match(ln) and not _FENCE.match(ln):
            if self.lost and not _RULE.match(ln):                 # 이미 깨진 답의 부호뿐인 줄은 버린다
                self.cut = True
                return
            self.held += [self.pend, conv(ln)]                    # 부호·이모지뿐인 줄
            self.pend = nl
            return
        was, at, gap = self.fence, len(self.done), self.pend
        out = self._line(ln)
        if was and not self.fence and self._empty_code():
            return
        if out is None:
            self.cut = True
            return
        self.done += self._gap() + out
        self.pend, self.cut, self.held = nl, False, []
        if self.fence and not was:
            self.open, self.hole = (at, len(self.done), gap), False

    def _empty_code(self) -> bool:
        """중국어가 빠져 비어 버린 코드 블록은 울타리째 뺀다."""
        at, inside, gap = self.open
        if not self.hole or self.done[inside:].strip():
            return False
        self.done, self.pend, self.cut, self.lost = self.done[:at], gap, True, True
        return True

    def broken(self) -> bool:
        """흐르는 중: 한자 때문에 문장이 빠지는 것이 확정됐나(문장이 끝났고 괄호·`코드` 가 닫혔다). 확정이면 뒤를 더 받을 까닭이 없다."""
        if self.lost or self.fence or not HAN_RX.search(self.buf) or re.match(r"\s*(\||```)", self.buf):
            return self.lost
        segs, rest = self._cutup(_unpair(self.buf))
        if segs and not rest and segs[-1][-1:] in ".!?…":        # 뒤에 글자가 더 붙을 수 있는 마침표(a.txt)
            segs.pop()
        t = "".join(segs)
        return t.count("`") % 2 == 0 and not re.search(r"[(（][^)）]*$", t) and any(loose_han(s) for s in segs)

    def stop_here(self):
        """확정된 자리에서 끊는다 — 아직 안 끝난 문장은 버린다."""
        self.buf = "".join(self._cutup(_unpair(self.buf))[0]) if not self.fence and not self.buf.lstrip().startswith("|") else ""

    def _ops(self, target: str, final: bool) -> list:
        if target == self.shown:
            return []
        if target.startswith(self.shown):
            t, self.shown = target[len(self.shown):], target
            return [("delta", t)]
        if not final:
            return []
        self.shown = target
        return [("reset", target)]

    def feed(self, piece: str) -> list:
        if self.free:
            self.done += piece or ""
            return self._ops(self.done, False)
        self.buf += piece or ""
        ops = []
        while "\n" in self.buf:
            ln, self.buf = self.buf.split("\n", 1)
            self._take(ln, "\n")
            ops += self._ops(self.done, True)
        p = "" if self.held else self._peek(self.buf)          # 부호뿐인 줄을 쥐고 있으면 이 줄이 살아남는 것을 보고 나서
        if p:
            ops += self._ops(self.done + self._gap() + p, False)
        return ops

    def end(self) -> list:
        if self.free:
            return self._ops(self.done, True)
        if self.buf:
            ln, self.buf = self.buf, ""
            self._take(ln, "")
        if self.fence and self.hole and not self._empty_code():       # 끊긴 코드 블록은 닫아 준다
            self.done += "\n```"
        if not self.han:                                        # 한자가 없던 답은 끝까지 그대로
            self.done += "".join(self.held) + self.pend
        elif not self.cut and not self.held:
            self.done += self.pend
        self.pend, self.held = "", []
        if self.lost and "```" not in self.done:                # 중국어가 나오기 전에 지나간 부호뿐인 줄도 깨진 답에는 남기지 않는다(「---」 가름줄은 빼고)
            self.done = re.sub(r"(?m)^[^\n]+(\n+|\Z)", lambda m: m.group(0) if WORD_RX.search(m.group(0)) or _RULE.match(m.group(0)) else "", self.done).rstrip("\n")
        return self._ops(self.done, True)

    @property
    def text(self) -> str:
        return self.done

    def garbled(self) -> bool:
        """이 답을 버리고 한 번 다시 받을 만큼 깨졌나 — 문장·줄이 하나라도 빠졌거나 남은 것이 없다. 글자 수로 재지 않는다."""
        return self.lost or bool(self.han) and not WORD_RX.search(self.done)


def run(text: str) -> KoFilter:
    f = KoFilter()
    f.feed(str(text or ""))
    f.end()
    return f


def clean(text: str) -> str:
    return run(text).text


def field(text, default: str = "") -> str:
    """한 줄짜리 칸(목표·단계·이유·버튼 글). 한자가 없으면 그대로, 다 빠지면 default."""
    t = str(text or "")
    if not HAN_RX.search(t):
        return t
    return clean(re.sub(r"\s+", " ", t)).strip() or default


def settle(first: str, second: KoFilter) -> str:
    """다시 받은 답까지 본 뒤의 글: 둘째 답(또 깨졌으면 남은 한국어, 없으면 첫 답의 것 + 끝에 한 줄 안내)."""
    t = second.text.strip("\n")
    if t.strip() and not second.garbled():
        return t
    return with_note(t if WORD_RX.search(t) else first)


def with_note(t: str) -> str:
    t = t.strip("\n").rstrip()
    return t + "\n\n" + NOTE if WORD_RX.search(t) else NOTE_ALL
