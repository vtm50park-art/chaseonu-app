# -*- coding: utf-8 -*-
"""보관함 · 보기 · 긴 글 시험이 함께 쓰는 것: 가짜 두뇌, 손으로 지은 문서들. 이 파일에는 시험이 없다."""
from __future__ import annotations

import importlib.util
import os
import secrets
import sys
import threading
import unittest
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.dirname(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)
import conf  # noqa: E402,F401
import desk  # noqa: E402
from desk import common  # noqa: E402

PDF = importlib.util.find_spec("pypdfium2") is not None
need_pdf = unittest.skipUnless(PDF, "pypdfium2 가 없음")
BAD = "minor, nsfw"      # 정해진 낱말 둘을 이어 붙인 것(문장이 아니다)


class FakeMind:
    """say · see · vec 를 가진 가짜. talk(messages) → 글 또는 토막 목록, look(그림들, 물음) → 글."""

    def __init__(self, talk=None, look=None, ctx=8192):
        self.talk, self.look, self.ctx, self.asked, self.seen, self.off, self.eye, self.model, self.vecs = talk or (lambda m: "네"), look, ctx, [], [], False, "눈", "", None
        self.lock, self.is_busy = threading.Lock(), False

    def busy(self):
        return self.is_busy

    def eyes(self):
        return self.eye if self.look else ""

    def rested(self):
        pass

    def say(self, messages, stop, on=None, n=1200, whole=True, back=False, model="", hot=None):
        with self.lock:
            self.asked.append((messages, n))
        if stop.is_set():
            if whole:
                raise common.Halt()
            return {"text": "", "why": "halt"}
        r = self.talk(messages)
        why = "stop"
        if isinstance(r, tuple):
            r, why = r
        text = ""
        for x in [r[i:i + 7] for i in range(0, len(r), 7)] if isinstance(r, str) else r:
            if stop.is_set():
                if whole:
                    raise common.Halt()
                return {"text": text, "why": "halt"}
            text += x
            if on:
                on(x)
        return {"text": text, "why": why}

    def see(self, pictures, ask, stop, n=1200, back=False):
        if stop.is_set():
            raise common.Halt()
        self.seen.append((len(pictures), ask, [len(p) for p in pictures]))
        return self.look(pictures, ask) if self.look else ""

    def vec_model(self):
        return self.model

    def vec(self, texts, timeout=60):
        return [self.vecs(t) for t in texts] if self.vecs else None


class Files:
    def __init__(self):
        self.by = {}

    def add(self, path, title=""):
        n = next((k for k, v in self.by.items() if v["path"] == os.path.realpath(path)), None) or secrets.token_hex(6) + os.path.splitext(path)[1]
        self.by[n] = {"id": n, "name": title or os.path.basename(path), "kind": common.kind_of(path), "url": "/media/" + n, "path": os.path.realpath(path)}
        return self.by[n]

    def get(self, n):
        return self.by.get(str(n))


def make(folder, mind, **kw):
    """집 없이 이 방만."""
    out = []
    d = desk.Desk(os.path.join(folder, "data"), os.path.join(folder, "보관함"), mind, Files(), lambda ev, data: out.append((ev, data)), lambda *a, **k: None, **kw)
    d.out = out
    return d


# ---------------------------------------------------------------- 문서 짓기
def pdf(path, pages):
    """pages = [글 | ("그림", 글자수) | [[칸, 칸], …]]. 글은 한국어도 된다(PDF 가 정해 둔 한글 글꼴 이름)."""
    objs = ["<</Type/Catalog/Pages 2 0 R>>", None, "<</Type/Font/Subtype/Type0/BaseFont/HYSMyeongJo-Medium/Encoding/UniKS-UCS2-H/DescendantFonts[4 0 R]>>",
            "<</Type/Font/Subtype/CIDFontType0/BaseFont/HYSMyeongJo-Medium/CIDSystemInfo<</Registry(Adobe)/Ordering(Korea1)/Supplement 1>>/DW 1000/FontDescriptor 5 0 R>>",
            "<</Type/FontDescriptor/FontName/HYSMyeongJo-Medium/Flags 6/FontBBox[0 -200 1000 900]/ItalicAngle 0/Ascent 800/Descent -200/CapHeight 700/StemV 80>>"]
    kids = []
    hx = lambda t: "<" + t.encode("utf-16-be").hex() + ">"      # noqa: E731
    for p in pages:
        if isinstance(p, tuple):
            w = h = 60
            raw = bytes(0 if (a // 6 + b // 4) % 3 == 0 else 255 for a in range(h) for b in range(w) for _ in range(3))
            z = zlib.compress(raw)
            objs.append((f"<</Type/XObject/Subtype/Image/Width {w}/Height {h}/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/FlateDecode/Length {len(z)}>>", z))
            img, s, res = len(objs), "q 400 0 0 600 60 120 cm /I Do Q", ""
            res = f"/XObject<</I {img} 0 R>>"
        else:
            s, res = "BT /F 11 Tf ", "/Font<</F 3 0 R>>"
            y = 780
            for line in p.split("\n") if isinstance(p, str) else p:
                if isinstance(line, str):
                    s += f"1 0 0 1 60 {y} Tm {hx(line)} Tj "
                else:
                    for k, c in enumerate(line):
                        s += f"1 0 0 1 {60 + k * 150} {y} Tm {hx(c)} Tj "
                y -= 18
            s += "ET"
        b = zlib.compress(s.encode())
        objs.append((f"<</Filter/FlateDecode/Length {len(b)}>>", b))
        objs.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<<{res}>>/Contents {len(objs)} 0 R>>")
        kids.append(len(objs))
    objs[1] = f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(f'{k} 0 R' for k in kids)}]>>"
    out, at = b"%PDF-1.5\n", []
    for i, o in enumerate(objs):
        at.append(len(out))
        out += f"{i + 1} 0 obj\n".encode() + (o.encode() if isinstance(o, str) else o[0].encode() + b"\nstream\n" + o[1] + b"\nendstream") + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010d} 00000 n \n".encode() for a in at) + f"trailer\n<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF".encode()
    with open(path, "wb") as f:
        f.write(out)
    return path


def zipped(path, parts):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in parts.items():
            z.writestr(k, v)
    return path


def png(n=1, w=64, h=64) -> bytes:
    from desk import pdf_child
    return pdf_child.png(w, h, [bytes(((x * n) % 256, (y * n) % 256, (n * 37) % 256)[k] for x in range(w) for k in range(3)) for y in range(h)])


RN = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
RELS = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'


def docx(path):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" ' + RN
    p = lambda t, st="": f'<w:p><w:pPr>{st}</w:pPr><w:r><w:t>{t}</w:t></w:r></w:p>'      # noqa: E731
    c = lambda t: f"<w:tc>{p(t)}</w:tc>"      # noqa: E731
    return zipped(path, {"word/document.xml": f'<w:document {w}><w:body>{p("계약의 목적", "<w:pStyle w:val=%sHeading1%s/>" % (chr(34), chr(34)))}{p("첫 쪽의 글")}'
                         f'<w:tbl><w:tr>{c("품목")}{c("값")}</w:tr><w:tr>{c("의자")}{c("42000")}</w:tr></w:tbl><w:p><w:r><w:br w:type="page"/><w:t>둘째 쪽의 글</w:t></w:r></w:p>'
                         f'<w:p><mc:AlternateContent><mc:Choice><w:r><w:t>글상자</w:t></w:r></mc:Choice><mc:Fallback><w:r><w:t>글상자</w:t></w:r></mc:Fallback></mc:AlternateContent><w:r><a:blip r:embed="rId9"/></w:r></w:p></w:body></w:document>',
                         "word/_rels/document.xml.rels": RELS % '<Relationship Id="rId9" Target="media/image1.png"/>', "word/media/image1.png": png(3, 90, 90),
                         "word/footnotes.xml": f'<w:footnotes {w}><w:footnote>{p("각주 한 줄")}</w:footnote></w:footnotes>'})


def pptx(path):
    n = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' + RN
    s = lambda t, ph="": f'<p:sp><p:nvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:txBody></p:sp>'      # noqa: E731
    return zipped(path, {"ppt/presentation.xml": f'<p:presentation {n}><p:sldIdLst><p:sldId r:id="b"/><p:sldId r:id="a"/></p:sldIdLst></p:presentation>',      # 차례가 파일 번호와 다르다
                         "ppt/_rels/presentation.xml.rels": RELS % '<Relationship Id="a" Target="slides/slide1.xml"/><Relationship Id="b" Target="slides/slide2.xml"/>',
                         "ppt/slides/slide1.xml": f'<p:sld {n}>{s("뒤에 나올 장")}</p:sld>', "ppt/slides/slide2.xml": f'<p:sld {n}>{s("맨 앞 장")}<a:tbl><a:tr><a:tc><a:p><a:r><a:t>봄</a:t></a:r></a:p></a:tc><a:tc><a:p><a:r><a:t>120</a:t></a:r></a:p></a:tc></a:tr></a:tbl></p:sld>',
                         "ppt/slides/_rels/slide2.xml.rels": RELS % '<Relationship Id="n" Target="../notesSlides/notesSlide1.xml"/>',
                         "ppt/notesSlides/notesSlide1.xml": f'<p:notes {n}>{s("천천히 말하기", "<p:ph type=%sbody%s/>" % (chr(34), chr(34)))}</p:notes>'})


def xlsx(path, big=0):
    n = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' + RN
    rows = '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row><row r="2"><c r="A2" s="1"><v>46384</v></c><c r="C2"><v>1250000</v></c></row><row r="3"><c r="A3" t="inlineStr"><is><t>합계</t></is></c><c r="C3"><f>SUM(C2)</f><v>0.1</v></c></row>'
    rows += "".join(f'<row r="{k}"><c r="A{k}"><v>{k}</v></c></row>' for k in range(4, 4 + big))
    return zipped(path, {"xl/workbook.xml": f'<workbook {n}><sheets><sheet name="매출" r:id="r1"/></sheets></workbook>', "xl/_rels/workbook.xml.rels": RELS % '<Relationship Id="r1" Target="worksheets/sheet1.xml"/>',
                         "xl/sharedStrings.xml": f'<sst {n}><si><t>날짜</t></si><si><r><t>금</t></r><r><t>액</t></r><rPh><t>x</t></rPh></si></sst>', "xl/styles.xml": f'<styleSheet {n}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
                         "xl/worksheets/sheet1.xml": f'<worksheet {n}><sheetData>{rows}</sheetData></worksheet>'})


def hwpx(path):
    n = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"'
    p = lambda t, more="", at="": f'<hp:p {at}><hp:run><hp:t>{t}</hp:t>{more}</hp:run></hp:p>'      # noqa: E731
    c = lambda t: f"<hp:tc><hp:subList>{p(t)}</hp:subList></hp:tc>"      # noqa: E731
    return zipped(path, {"mimetype": "application/hwp+zip", "Contents/section0.xml": f'<hs:sec {n}>{p("공고 제목")}{p("", f"<hp:tbl><hp:tr>{c(chr(44592) + chr(44036))}{c(chr(54620) + chr(45804))}</hp:tr></hp:tbl>")}{p("둘째 쪽 첫 줄", "", "pageBreak=%s1%s" % (chr(34), chr(34)))}</hs:sec>'})
