# -*- coding: utf-8 -*-
"""문서 읽기 — PDF · 워드 · 엑셀 · 파워포인트 · 한글(hwpx) · 글 파일을 쪽 번호가 달린 글로.

open_doc(파일) → {kind, unit(쪽 · 장 · 시트 · 부분), pages:[{n, text, pics}]}. 글이 없는 쪽(스캔)과 그림은 보는 눈이 채운다(look.py).
PDF 는 자식 프로그램(pdf_child.py)이, 나머지는 표준 라이브러리(zip + xml)가 읽는다.
"""
from __future__ import annotations

import datetime
import json
import os
import posixpath
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

import conf

from .common import Say, lines

CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdf_child.py")
PIP_PDF = "pip install pypdfium2"
BIG = 400 << 20
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
PIC = re.compile(r"(?i)\.(png|jpe?g|bmp|gif|webp)$")


def _child(py, args, stop, on):
    g = lines([py or sys.executable, "-I", "-X", "utf8", CHILD, *map(str, args)], stop)
    for x in g:
        try:
            o = json.loads(x)
        except ValueError:
            continue
        if o.get("error") == "password":
            raise Say("비밀번호가 걸린 PDF 라 여는 데서 멈췄습니다. 비밀번호를 푼 사본을 올리면 읽습니다")
        if o.get("error") == "broken":
            raise Say("이 PDF 는 파일이 깨져 여는 데서 멈췄습니다. 원본을 다시 받아 올리면 읽습니다")
        if o.get("error") == "none":
            return False
        on(o)
    return True


def pdf(path, stop=None, tell=None, py="") -> dict:
    pages = []

    def on(o):
        pages.append({"n": o["n"], "text": o["text"].strip(), "pics": o["pics"]})
        if tell and (o["n"] % 10 == 0 or o["n"] == o["of"]):
            tell(o["n"], o["of"])
    if _child(py, ["text", path], stop, on):
        return {"kind": "pdf", "unit": "쪽", "pages": pages, "note": ""}
    # pypdfium2 가 아직 없으면 있는 도구로 글만(쪽 번호 없이)
    fr = conf.old("files_read")
    with open(path, "rb") as f:
        t = fr.pdf_text(f.read(BIG))
    if not fr.looks_readable(t):
        raise Say(f"PDF 를 쪽마다 읽는 꾸러미가 아직 없어 여기서 멈췄습니다. 명령 한 줄이면 됩니다: {PIP_PDF}")
    return {"kind": "pdf", "unit": "부분", "pages": parts(t), "note": f"쪽 번호와 그림까지 읽으려면 한 번 깔면 됩니다: {PIP_PDF}"}


def pdf_png(path, ns, folder, stop=None, py="", width=1400) -> dict:
    """쪽을 그림으로 {쪽: 파일}"""
    out = {}
    os.makedirs(folder, exist_ok=True)
    _child(py, ["png", path, folder, width, *ns], stop, lambda o: out.__setitem__(o["n"], o["png"]))
    return out


def parts(t, n=1800) -> list:
    """쪽이 없는 글을 문단 경계로 나눈다."""
    out, cur = [], ""
    for p in re.split(r"(?<=\n)", t):
        while len(p) > n * 2:
            p, rest = p[:n], p[n:]
            out.append(cur + p)
            cur, p = "", rest
        if cur and len(cur) + len(p) > n:
            out.append(cur)
            cur = ""
        cur += p
    if cur.strip():
        out.append(cur)
    return [{"n": i + 1, "text": x.strip(), "pics": 0} for i, x in enumerate(x for x in out if x.strip())]


# ---------------------------------------------------------------- zip + xml
class Zip:
    def __init__(self, path):
        try:
            self.z = zipfile.ZipFile(path)
            self.names = set(self.z.namelist())
        except (zipfile.BadZipFile, OSError):
            raise Say("이 문서는 파일이 깨졌거나 잠겨 있어 여는 데서 멈췄습니다. 비밀번호를 풀거나 다시 저장해 올리면 읽습니다") from None
        if sum(i.file_size for i in self.z.infolist() if i.filename.endswith((".xml", ".rels"))) > BIG:
            raise Say("이 문서는 속글이 아주 커서 여는 데서 멈췄습니다. 나눠 저장해 올리면 읽습니다")

    def xml(self, name):
        if name not in self.names:
            return None
        try:
            return ET.fromstring(self.z.read(name))
        except (ET.ParseError, zipfile.BadZipFile, RuntimeError):
            return None

    def rels(self, name) -> dict:
        d, b = posixpath.split(name)
        r = self.xml(f"{d}/_rels/{b}.rels")
        return {x.get("Id"): posixpath.normpath(posixpath.join(d, x.get("Target") or "")) if not (x.get("Target") or "").startswith("/") else x.get("Target")[1:]
                for x in (r if r is not None else []) if x.get("TargetMode") != "External"}

    def pic(self, name) -> bytes:
        return self.z.read(name) if name in self.names and PIC.search(name) and self.z.getinfo(name).file_size < 40 << 20 else b""


def tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def deep(e):
    """iter() 와 같되, 같은 글을 옛 워드용으로 한 번 더 적어 둔 갈래(Fallback)는 건너뛴다."""
    yield e
    for x in e:
        if tag(x) != "Fallback":
            yield from deep(x)


def table(rows) -> str:
    rows = [[re.sub(r"\s*\n\s*", " / ", c.strip()) for c in r] for r in rows]
    return "[표]\n" + "\n".join(" | ".join(r) for r in rows if any(r)) if any(any(r) for r in rows) else ""


def docx(path) -> dict:
    z = Zip(path)
    root, rel = z.xml("word/document.xml"), z.rels("word/document.xml")
    if root is None:
        raise Say("이 워드 파일에서는 본문을 찾는 데서 멈췄습니다. 워드에서 다시 저장해 올리면 읽습니다")
    pages, cur = [], {"out": [], "pics": []}

    def turn():
        nonlocal cur
        if cur["out"] or cur["pics"]:
            pages.append(cur)
            cur = {"out": [], "pics": []}

    def para(p, inside=False) -> str:
        t = ""
        for e in deep(p):
            k = tag(e)
            if e.tag == W + "t":
                t += e.text or ""
            elif e.tag == W + "tab":
                t += "\t"
            elif not inside and (k == "lastRenderedPageBreak" or e.tag == W + "br" and e.get(W + "type") == "page"):
                if t.strip():
                    cur["out"].append(t)
                    t = ""
                turn()
            elif e.tag == W + "br":
                t += "\n"
            elif k == "blip" and rel.get(e.get(R + "embed")):
                cur["pics"].append(rel[e.get(R + "embed")])
        st = p.find(f"{W}pPr/{W}pStyle")
        m = re.fullmatch(r"(?i)(?:heading|제목|)\s*(\d)", (st.get(W + "val") or "") if st is not None else "")
        return "#" * int(m.group(1)) + " " + t if m and t.strip() and m.group(1) != "0" else t

    def walk(body):
        for e in body:
            if e.tag == W + "p":
                t = para(e)
                if t.strip():
                    cur["out"].append(t)
            elif e.tag == W + "tbl":
                cur["out"].append(table([["\n".join(para(p, True) for p in c.iter(W + "p")) for c in r.findall(W + "tc")] for r in e.findall(W + "tr")]))
            elif tag(e) in ("sdt", "sdtContent", "ins", "smartTag"):
                walk(e)
    walk(root.find(W + "body") if root.find(W + "body") is not None else root)
    turn()
    for n in ("word/footnotes.xml", "word/endnotes.xml"):
        f = z.xml(n)
        t = "\n".join(x for x in ("".join(t.text or "" for t in p.iter(W + "t")) for p in f.iter(W + "p")) if x.strip()) if f is not None else ""
        if t:
            pages.append({"out": ["[각주]\n" + t], "pics": []})
    if len(pages) == 1 and sum(map(len, pages[0]["out"])) > 4000:      # 쪽 표시가 없는 파일
        ps = parts("\n".join(pages[0]["out"]))
        ps[0]["pics"] = pages[0]["pics"]
        return {"kind": "docx", "unit": "부분", "pages": ps, "zip": z}
    return {"kind": "docx", "unit": "쪽", "pages": [{"n": i + 1, "text": "\n".join(p["out"]), "pics": p["pics"]} for i, p in enumerate(pages)], "zip": z}


def pptx(path) -> dict:
    z, out = Zip(path), []
    root, rel = z.xml("ppt/presentation.xml"), z.rels("ppt/presentation.xml")
    names = [rel.get(e.get(R + "id")) for e in root.iter() if tag(e) == "sldId"] if root is not None else []
    names = [n for n in names if n in z.names] or sorted((n for n in z.names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
    words = lambda e: "\n".join(t for t in ("".join((x.text or "") if x.tag == A + "t" else "\n" if x.tag == A + "br" else "" for x in p.iter()) for p in e.iter(A + "p")) if t.strip())      # noqa: E731
    for i, n in enumerate(names):
        s, r, t, pics = z.xml(n), z.rels(n), [], []
        if s is None:
            continue
        for e in deep(s):
            k = tag(e)
            if k == "sp":
                t.append(words(e))
            elif k == "tbl":
                t.append(table([[words(c) for c in row.iter(A + "tc")] for row in e.iter(A + "tr")]))
            elif k == "blip" and r.get(e.get(R + "embed")):
                pics.append(r[e.get(R + "embed")])
        note = next((v for v in r.values() if "notesSlide" in v), "")
        nx = z.xml(note) if note else None
        body = [words(e) for e in nx.iter() if tag(e) == "sp" and any(tag(x) == "ph" and x.get("type") == "body" for x in e.iter())] if nx is not None else []
        if any(b.strip() for b in body):
            t.append("[발표자 노트]\n" + "\n".join(body))
        out.append({"n": i + 1, "text": "\n".join(x for x in t if x.strip()), "pics": pics})
    return {"kind": "pptx", "unit": "장", "pages": out, "zip": z}


def xlsx(path) -> dict:
    z, out = Zip(path), []
    wb, rel, sh, st = z.xml("xl/workbook.xml"), z.rels("xl/workbook.xml"), z.xml("xl/sharedStrings.xml"), z.xml("xl/styles.xml")
    words = ["".join(t.text or "" for r in e for t in ([r] if r.tag == S + "t" else r.iter(S + "t") if r.tag == S + "r" else [])) for e in sh] if sh is not None else []
    own = {int(e.get("numFmtId")): e.get("formatCode") or "" for e in (st.iter(S + "numFmt") if st is not None else [])}
    xfs = st.find(S + "cellXfs") if st is not None else None
    fmts = [int(e.get("numFmtId") or 0) for e in xfs] if xfs is not None else []

    def dated(s):
        f = fmts[s] if s < len(fmts) else 0
        return 14 <= f <= 22 or f in own and re.search(r"[ymdhs]", re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", own[f]), re.I)

    def cell(c) -> str:
        v, k = c.find(S + "v"), c.get("t")
        if k == "inlineStr":
            return "".join(t.text or "" for t in c.iter(S + "t"))
        if v is None or v.text is None:
            return ""
        if k == "s":
            return words[int(v.text)] if v.text.isdigit() and int(v.text) < len(words) else ""
        if k == "b":
            return "참" if v.text == "1" else "거짓"
        if k in ("str", "e"):
            return v.text
        try:
            f = float(v.text)
            if dated(int(c.get("s") or 0)) and 0 < f < 2958466:
                d = datetime.datetime(1899, 12, 30) + datetime.timedelta(days=f)
                return d.strftime("%Y-%m-%d") if f == int(f) else d.strftime("%Y-%m-%d %H:%M")
            return str(int(f)) if f == int(f) and abs(f) < 1e15 else f"{f:.10g}"
        except (ValueError, OverflowError):
            return v.text
    sheets = [(e.get("name") or "", rel.get(e.get(R + "id"))) for e in wb.iter(S + "sheet")] if wb is not None else []
    n = 0
    for name, part in sheets:
        root = z.xml(part) if part else None
        if root is None:
            continue
        rows = []
        for r in root.iter(S + "row"):
            row = {}
            for c in r.findall(S + "c"):
                m = re.match(r"[A-Z]+", c.get("r") or "")
                col = 0
                for ch in m.group(0) if m else "":
                    col = col * 26 + ord(ch) - 64
                t = cell(c)
                if t:
                    row[col - 1 if col else len(row)] = re.sub(r"\s*\n\s*", " / ", t)
            if row:
                rows.append(f"{r.get('r') or len(rows) + 1}행: " + " | ".join(row.get(i, "") for i in range(min(max(row) + 1, 400))))
        for k in range(0, max(1, len(rows)), 60):      # 큰 시트는 60줄씩
            n += 1
            out.append({"n": n, "text": f"[시트 「{name}」" + (f" {k // 60 + 1}/{(len(rows) + 59) // 60}" if len(rows) > 60 else "") + "]\n" + "\n".join(rows[k:k + 60]), "pics": []})
    return {"kind": "xlsx", "unit": "시트", "pages": out, "zip": z}


def hwpx(path) -> dict:
    z, pages, cur = Zip(path), [], {"out": [], "pics": []}
    bins = {os.path.splitext(posixpath.basename(n))[0]: n for n in z.names if n.startswith("BinData/")}

    def words(p) -> str:
        """문단의 제 글만(그 안에 든 표와 글상자의 글은 따로)."""
        t = ""
        for run in p:
            if tag(run) != "run":
                continue
            for e in run:
                if tag(e) == "t":
                    t += (e.text or "") + "".join(("\n" if tag(x) == "lineBreak" else "\t" if tag(x) == "tab" else " " if "pace" in tag(x) else "") + (x.tail or "") for x in e)
        return t

    def walk(ps):
        nonlocal cur
        for p in ps:
            if p.get("pageBreak") == "1" and (cur["out"] or cur["pics"]):
                pages.append(cur)
                cur = {"out": [], "pics": []}
            t = words(p)
            if t.strip():
                cur["out"].append(t)
            for run in p:
                for e in run if tag(run) == "run" else []:
                    k = tag(e)
                    if k == "tbl":
                        cur["out"].append(table([["\n".join(words(x) for x in c.iter() if tag(x) == "p") for c in r if tag(c) == "tc"] for r in e if tag(r) == "tr"]))
                    if k in ("tbl", "pic", "container"):
                        cur["pics"] += [bins[x.get("binaryItemIDRef")] for x in e.iter() if tag(x) == "img" and x.get("binaryItemIDRef") in bins]
                    if k in ("rect", "ellipse", "footNote", "endNote", "ctrl", "container"):
                        walk([x for s in e.iter() if tag(s) == "subList" for x in s if tag(x) == "p"])
    names = sorted((n for n in z.names if re.fullmatch(r"Contents/section\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
    if not names:
        raise Say("이 한글 파일에서는 본문을 찾는 데서 멈췄습니다. 한글에서 hwpx 로 다시 저장해 올리면 읽습니다")
    for n in names:
        r = z.xml(n)
        if r is not None:
            walk([p for p in r if tag(p) == "p"])
    if cur["out"] or cur["pics"]:
        pages.append(cur)
    if len(pages) == 1 and sum(map(len, pages[0]["out"])) > 4000:
        ps = parts("\n".join(pages[0]["out"]))
        ps[0]["pics"] = pages[0]["pics"]
        return {"kind": "hwpx", "unit": "부분", "pages": ps, "zip": z}
    return {"kind": "hwpx", "unit": "쪽" if len(pages) > 1 else "부분", "pages": [{"n": i + 1, "text": "\n".join(p["out"]), "pics": p["pics"]} for i, p in enumerate(pages)], "zip": z}


def plain(path) -> dict:
    fr = conf.old("files_read")
    with open(path, "rb") as f:
        raw = f.read(BIG)
    if fr.is_binary(raw):
        raise Say("글이 든 파일이 아니라 읽는 데서 멈췄습니다. 사진 · 영상 · 소리는 그대로 올리면 보고 듣습니다")
    t, e = fr.decode_text(raw), os.path.splitext(path)[1].lower()
    if e in (".html", ".htm"):
        from html import unescape
        t = unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<(?:br|/p|/div|/li|/tr|/h\d)[^>]*>", "\n", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t))))
    return {"kind": "text", "unit": "부분", "pages": parts(t.replace("\r\n", "\n")), "note": ""}


OLD = {".hwp": "한글에서 「다른 이름으로 저장 → hwpx」 로", ".doc": "워드에서 docx 로", ".xls": "엑셀에서 xlsx 로", ".ppt": "파워포인트에서 pptx 로"}


def open_doc(path, stop=None, tell=None, py="") -> dict:
    e = os.path.splitext(path)[1].lower()
    if e in OLD:
        raise Say(f"옛 형식({e})이라 여는 데서 멈췄습니다. {OLD[e]} 저장해 올리면 읽습니다")
    d = pdf(path, stop, tell, py) if e == ".pdf" else {".docx": docx, ".pptx": pptx, ".xlsx": xlsx, ".hwpx": hwpx}.get(e, plain)(path)
    d.setdefault("note", "")
    return d
