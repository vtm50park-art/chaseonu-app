# -*- coding: utf-8 -*-
"""내보내기 — docx · epub · txt 는 표준 라이브러리로, pdf 는 이 PC 의 크롬 인쇄로(없으면 리브레오피스)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from .common import QUIET, Say, free_name

FMT = ("docx", "epub", "pdf", "txt")
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")


def x(t) -> str:
    return escape(_BAD.sub("", str(t or "")), {'"': "&quot;"})


def paras(t) -> list:
    """빈 줄은 장면 사이(None), 나머지는 문단."""
    out = []
    for p in _BAD.sub("", t).replace("\r\n", "\n").strip().split("\n"):
        if p.strip():
            out.append(p.strip())
    return out


def txt(b, cs, path):
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(b["title"] + "\n\n\n" + "\n\n\n".join(f"{c['title']}\n\n{c['text'].strip()}" for c in cs) + "\n")


def docx(b, cs, path):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    p = lambda t, st="", br="": f'<w:p><w:pPr>{f"<w:pStyle w:val={chr(34)}{st}{chr(34)}/>" if st else ""}{br}</w:pPr><w:r><w:t xml:space="preserve">{x(t)}</w:t></w:r></w:p>'      # noqa: E731
    body = p(b["title"], "Title")
    for c in cs:
        body += p(c["title"], "Heading1", "<w:pageBreakBefore/>") + "".join(p(t) for t in paras(c["text"]))
    body += '<w:sectPr><w:footerReference w:type="default" r:id="rId2"/><w:pgSz w:w="8391" w:h="11906"/><w:pgMar w:top="1134" w:right="964" w:bottom="1134" w:left="964" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>'      # A5
    font = '<w:rFonts w:ascii="Batang" w:hAnsi="Batang" w:eastAsia="바탕" w:cs="Batang"/>'
    head = '<w:rFonts w:ascii="Malgun Gothic" w:hAnsi="Malgun Gothic" w:eastAsia="맑은 고딕"/>'
    styles = (f'<w:styles {ns}><w:docDefaults><w:rPrDefault><w:rPr>{font}<w:sz w:val="20"/><w:lang w:val="ko-KR" w:eastAsia="ko-KR"/></w:rPr></w:rPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:line="380" w:lineRule="auto"/><w:ind w:firstLine="200"/><w:jc w:val="both"/></w:pPr></w:style>'
              f'<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="3600" w:after="400"/><w:ind w:firstLine="0"/><w:jc w:val="center"/></w:pPr><w:rPr>{head}<w:b/><w:sz w:val="44"/></w:rPr></w:style>'
              f'<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="600" w:after="500"/><w:ind w:firstLine="0"/><w:jc w:val="left"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr>{head}<w:b/><w:sz w:val="30"/></w:rPr></w:style></w:styles>')
    foot = f'<w:ftr {ns}><w:p><w:pPr><w:ind w:firstLine="0"/><w:jc w:val="center"/></w:pPr><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>PAGE</w:instrText></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>'
    H = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    T = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    PR = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", H + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/word/document.xml" ContentType="{T}document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{T}styles+xml"/><Override PartName="/word/footer1.xml" ContentType="{T}footer+xml"/>'
                   '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
        z.writestr("_rels/.rels", H + PR + f'<Relationship Id="rId1" Type="{R}officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels", H + PR + f'<Relationship Id="rId1" Type="{R}styles" Target="styles.xml"/><Relationship Id="rId2" Type="{R}footer" Target="footer1.xml"/></Relationships>')
        z.writestr("word/styles.xml", H + styles)
        z.writestr("word/footer1.xml", H + foot)
        z.writestr("docProps/core.xml", H + f'<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{x(b["title"])}</dc:title></cp:coreProperties>')
        z.writestr("word/document.xml", H + f"<w:document {ns}><w:body>{body}</w:body></w:document>")


CSS = "body{font-family:'KoPubWorldBatang','Batang','바탕','Noto Serif KR',serif;line-height:1.9;word-break:keep-all;overflow-wrap:break-word}p{margin:0;text-indent:1em;text-align:justify}h1{font-family:'Malgun Gothic','맑은 고딕',sans-serif;font-size:1.4em;margin:2.5em 0 2em;font-weight:700}h1.t{font-size:2em;text-align:center;margin-top:35%}"


def epub(b, cs, path):
    doc = lambda t, inner: f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="ko" xml:lang="ko"><head><meta charset="utf-8"/><title>{x(t)}</title><link rel="stylesheet" type="text/css" href="s.css"/></head><body>{inner}</body></html>'      # noqa: E731
    uid, n = f"urn:uuid:{uuid.uuid4()}", range(1, len(cs) + 1)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="b/c.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("b/s.css", CSS)
        z.writestr("b/t.xhtml", doc(b["title"], f'<h1 class="t">{x(b["title"])}</h1>'))
        for i, c in zip(n, cs):
            z.writestr(f"b/c{i}.xhtml", doc(c["title"], f"<h1>{x(c['title'])}</h1>" + "".join(f"<p>{x(p)}</p>" for p in paras(c["text"]))))
        z.writestr("b/nav.xhtml", doc("차례", '<nav epub:type="toc"><h1>차례</h1><ol>' + "".join(f'<li><a href="c{i}.xhtml">{x(c["title"])}</a></li>' for i, c in zip(n, cs)) + "</ol></nav>"))
        z.writestr("b/toc.ncx", f'<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{x(b["title"])}</text></docTitle><navMap>'
                   + "".join(f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{x(c["title"])}</text></navLabel><content src="c{i}.xhtml"/></navPoint>' for i, c in zip(n, cs)) + "</navMap></ncx>")
        z.writestr("b/c.opf", f'<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="u" xml:lang="ko"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="u">{uid}</dc:identifier><dc:title>{x(b["title"])}</dc:title><dc:language>ko</dc:language>'
                   f'<meta property="dcterms:modified">{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}</meta></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/><item id="s" href="s.css" media-type="text/css"/><item id="t" href="t.xhtml" media-type="application/xhtml+xml"/>'
                   + "".join(f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>' for i in n) + '</manifest><spine toc="ncx"><itemref idref="t"/>' + "".join(f'<itemref idref="c{i}"/>' for i in n) + "</spine></package>")


def chrome(exe="") -> str:
    env = os.environ.get
    places = [exe, *(os.path.join(env(v) or "", r"Google\Chrome\Application\chrome.exe") for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")), *(os.path.join(env(v) or "", r"Microsoft\Edge\Application\msedge.exe") for v in ("ProgramFiles(x86)", "ProgramFiles"))]
    return next((p for p in places if p and os.path.isfile(p)), "") or next((w for w in map(shutil.which, ("google-chrome", "chromium", "chrome", "msedge")) if w), "")


def pdf(b, cs, path, exe=""):
    page = f"<!doctype html><html lang=ko><meta charset=utf-8><title>{x(b['title'])}</title><style>@page{{size:A5;margin:18mm 16mm 20mm}}{CSS}body{{font-size:10pt}}section{{break-before:page}}p{{orphans:2;widows:2}}</style><h1 class=t>{x(b['title'])}</h1>" + \
        "".join(f"<section><h1>{x(c['title'])}</h1>" + "".join(f"<p>{x(p)}</p>" for p in paras(c["text"])) + "</section>" for c in cs)
    c = chrome(exe)
    with tempfile.TemporaryDirectory(prefix="house_pdf_", ignore_cleanup_errors=True) as d:
        h = os.path.join(d, "b.html")
        with open(h, "w", encoding="utf-8") as f:
            f.write(page)
        if c:      # 주인의 크롬 창과 섞이지 않게 빈 프로필로 따로
            cmd = [c, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions", f"--user-data-dir={os.path.join(d, 'p')}", "--no-pdf-header-footer", f"--print-to-pdf={path}", Path(h).as_uri()]
            if os.name != "nt" and os.geteuid() == 0:
                cmd.insert(1, "--no-sandbox")
            try:
                subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300, **QUIET)
            except (OSError, subprocess.TimeoutExpired):
                pass
        s = shutil.which("soffice")
        if not os.path.isfile(path) and s:
            w = os.path.join(d, "b.docx")
            docx(b, cs, w)
            try:
                subprocess.run([s, "--headless", f"-env:UserInstallation={Path(d, 'lo').as_uri()}", "--convert-to", "pdf", "--outdir", d, w], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300, **QUIET)
                shutil.move(os.path.join(d, "b.pdf"), path)
            except (OSError, subprocess.TimeoutExpired):
                pass
    if not os.path.isfile(path) or os.path.getsize(path) < 500:
        raise Say("PDF 로 찍을 크롬을 여는 데서 멈췄습니다. 크롬을 깔거나, docx 로 내보낸 뒤 워드에서 PDF 로 저장하면 됩니다")


def write(b, cs, fmt, folder, exe="") -> str:
    fmt = str(fmt or "").lower().strip(".")
    if fmt not in FMT:
        raise Say("docx · epub · pdf · txt 가운데 고르면 내보냅니다")
    os.makedirs(folder, exist_ok=True)
    path = free_name(folder, f"{time.strftime('%Y-%m-%d')}_{b['title']}", "." + fmt)
    pdf(b, cs, path, exe) if fmt == "pdf" else {"docx": docx, "epub": epub, "txt": txt}[fmt](b, cs, path)
    return path
