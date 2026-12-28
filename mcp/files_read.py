#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 files_read — 이 PC 의 파일을 읽는다(읽기 전용, 지우기·고치기 없음). 이름만 적으면 「차선우 자료」 폴더에서 찾는다.

사용: python files_read.py --root "C:\\VTM\\chaseonu\\자료" [--max-chars 4000] [--keys-dir <로그인 열쇠 폴더>]

결정 40 E27: 자료 폴더 밖 · 바로가기 · 다른 형식도 읽는다. 읽지 않는 곳은 로그인 열쇠 폴더 하나(E28 — 바로가기로 돌아가도 실제 자리로 본다).
글: 어떤 글 파일이든 · pdf · docx · pptx · xlsx · hwpx. 글이 없는 파일(그림·영상·실행 파일)은 읽을 글이 없다고 말한다.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import zlib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402

TEXT_EXT = {".txt", ".md"}
PDF_EXT = {".pdf"}
MAX_FILE_BYTES = 20 * 1024 * 1024
LIST_MAX = 200
OTHER = "이 도구로는 못 읽습니다. 여기서 끝내지 말고 pc_run 으로 다른 길(파이썬이나 깔린 프로그램)을 한 번 해 보세요."



class Root:
    def __init__(self, root: str, deny=None, keys=""):
        self.root = os.path.realpath(root)
        self.secret = [d for d in [*(deny or []), keys] if d]

    def resolve(self, path: str) -> str:
        p = str(path or "").strip().strip('"')
        if "\x00" in p:
            raise base.ToolError("읽을 수 없는 이름입니다.", "이름 오류")
        if os.name != "nt" and not re.match(r"[A-Za-z]:", p):
            p = p.replace("\\", "/")
        real = os.path.realpath(os.path.join(self.root, os.path.expanduser(p)))
        if base.is_secret_place(real, self.secret):
            raise base.ToolError("로그인 열쇠를 두는 폴더라 읽지 않았습니다.", "열쇠 폴더")
        if not os.path.exists(real):
            raise base.ToolError("그 이름의 파일·폴더가 없습니다. 다른 폴더의 파일이면 전체 경로를 적으세요.", "없는 파일")
        return real


# ---------------------------------------------------------------------------
# 글 읽기
# ---------------------------------------------------------------------------
def decode_text(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def is_binary(raw: bytes) -> bool:
    head = raw[:8192]
    return not head.startswith((b"\xff\xfe", b"\xfe\xff")) and b"\x00" in head


_PART = {".docx": r"word/document\.xml", ".pptx": r"ppt/slides/slide\d+\.xml", ".xlsx": r"xl/worksheets/sheet\d+\.xml", ".hwpx": r"Contents/section\d+\.xml"}
OFFICE_EXT = set(_PART)
OFFICE_MAX = 60 * 1024 * 1024          # 풀었을 때 크기(작은 파일이 크게 부푸는 것 막기)


def office_text(raw: bytes, ext: str) -> str:
    """docx·pptx·xlsx·hwpx 의 글만(표준 라이브러리로)."""
    import io
    import zipfile
    from html import unescape
    num = lambda n: int((re.findall(r"\d+", n) or [0])[-1])      # noqa: E731
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        names = sorted((n for n in z.namelist() if re.fullmatch(_PART[ext], n)), key=num)
        shared = [n for n in z.namelist() if ext == ".xlsx" and n == "xl/sharedStrings.xml"]
        if sum(z.getinfo(n).file_size for n in names + shared) > OFFICE_MAX:
            raise base.ToolError("파일을 풀면 너무 커서 읽지 않았습니다.", "파일이 너무 큼")
        read = lambda n: z.read(n).decode("utf-8", "replace")      # noqa: E731
        strip = lambda x: unescape(re.sub(r"<[^>]+>", "", x))      # noqa: E731
        if ext != ".xlsx":
            return "\n\n".join(strip(re.sub(r"</(?:w:p|a:p|hp:p)>|<w:br[^>]*/>", "\n", re.sub(r"<w:tab[^>]*/>", "\t", read(n)))) for n in names)
        words = [strip(x) for n in shared for x in re.findall(r"<si>(.*?)</si>", read(n), re.S)]
        out = []
        for n in names:
            for row in re.findall(r"<row[^>]*>(.*?)</row>", read(n), re.S):
                cells = []
                for attr, body in re.findall(r"<c([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
                    v = re.search(r"<v>(.*?)</v>", body or "", re.S)
                    cells.append(words[int(v.group(1))] if v and 't="s"' in attr and int(v.group(1)) < len(words) else unescape(v.group(1)) if v else strip(body or ""))
                out.append("\t".join(cells))
            out.append("")
        return "\n".join(out)
    except (zipfile.BadZipFile, KeyError, ValueError, RuntimeError):
        return ""


_STREAM_RX = re.compile(rb"<<(.*?)>>\s*stream\r?\n(.*?)\r?\n?endstream", re.S)


def _unescape_literal(s: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(s):
        c = s[i]
        if c == 0x5C and i + 1 < len(s):  # backslash
            n = s[i + 1]
            m = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12,
                 ord("("): 40, ord(")"): 41, ord("\\"): 92}
            if n in m:
                out.append(m[n])
                i += 2
                continue
            if 48 <= n <= 55:
                j = i + 1
                oct_ = b""
                while j < len(s) and len(oct_) < 3 and 48 <= s[j] <= 55:
                    oct_ += bytes([s[j]])
                    j += 1
                out.append(int(oct_, 8) & 0xFF)
                i = j
                continue
            if n in (10, 13):
                i += 2
                continue
            out.append(n)
            i += 2
            continue
        out.append(c)
        i += 1
    return bytes(out)


def _parse_cmaps(streams: list[bytes]) -> dict:
    cmap: dict[int, str] = {}
    for st in streams:
        if b"begincmap" not in st:
            continue
        for blk in re.findall(rb"beginbfchar(.*?)endbfchar", st, re.S):
            for a, b in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
                try:
                    cmap[int(a, 16)] = bytes.fromhex(b.decode()).decode("utf-16-be", errors="ignore")
                except ValueError:
                    pass
        for blk in re.findall(rb"beginbfrange(.*?)endbfrange", st, re.S):
            for a, b, c in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
                try:
                    lo, hi, dst = int(a, 16), int(b, 16), int(c, 16)
                    for k in range(lo, min(hi, lo + 5000) + 1):
                        cmap[k] = chr(dst + (k - lo)) if dst + (k - lo) < 0x110000 else ""
                except ValueError:
                    pass
    return cmap


def _decode_pdf_string(raw: bytes, cmap: dict) -> str:
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="ignore")
    if cmap and len(raw) % 2 == 0 and len(raw) >= 2:
        codes = [int.from_bytes(raw[i:i + 2], "big") for i in range(0, len(raw), 2)]
        if all(c in cmap for c in codes):
            return "".join(cmap[c] for c in codes)
    if cmap and all(b in cmap for b in raw):
        return "".join(cmap[b] for b in raw)
    return raw.decode("latin-1")


_TOKEN_RX = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>|\[|\]|BT|ET|T\*|Tj|TJ|Td|TD|'|\"|-?\d+\.?\d*", re.S)


def pdf_text(raw: bytes) -> str:
    """표준 라이브러리로 가능한 만큼만: FlateDecode 흐름을 풀고 BT..ET 안의 Tj/TJ 글을 모은다."""
    streams = []
    for head, body in _STREAM_RX.findall(raw):
        data = body
        if b"FlateDecode" in head:
            try:
                data = zlib.decompress(body)
            except zlib.error:
                try:
                    data = zlib.decompressobj().decompress(body)
                except zlib.error:
                    continue
        elif b"/Filter" in head:
            continue  # 다른 압축은 표준 라이브러리로 못 품
        streams.append(data)
    cmap = _parse_cmaps(streams)
    out = []
    for st in streams:
        if b"BT" not in st:
            continue
        in_bt = False
        line = []
        for tok in _TOKEN_RX.findall(st):
            if tok == b"BT":
                in_bt = True
                continue
            if tok == b"ET":
                in_bt = False
                if line:
                    out.append("".join(line))
                    line = []
                continue
            if not in_bt:
                continue
            if tok in (b"T*", b"Td", b"TD", b"'", b'"'):
                if line:
                    out.append("".join(line))
                    line = []
                continue
            if tok.startswith(b"("):
                line.append(_decode_pdf_string(_unescape_literal(tok[1:-1]), cmap))
            elif tok.startswith(b"<"):
                hx = re.sub(rb"\s", b"", tok[1:-1])
                if len(hx) % 2:
                    hx += b"0"
                try:
                    line.append(_decode_pdf_string(bytes.fromhex(hx.decode()), cmap))
                except ValueError:
                    pass
            elif re.match(rb"-?\d", tok):
                try:
                    if float(tok) < -200 and line:
                        line.append(" ")   # TJ 안의 큰 간격 = 띄어쓰기
                except ValueError:
                    pass
        if line:
            out.append("".join(line))
    text = "\n".join(s.strip() for s in out if s.strip())
    return text


def looks_readable(text: str) -> bool:
    if len(text.strip()) < 3:
        return False
    good = sum(1 for ch in text if ch.isalnum() or ch.isspace() or ch in ".,!?;:'\"()-·%/")
    return good / max(1, len(text)) > 0.7


# ---------------------------------------------------------------------------
# 도구
# ---------------------------------------------------------------------------
def make_handlers(root: Root, max_chars: int):
    def list_files(args):
        rel = str(args.get("path") or "")
        target = root.resolve(rel)
        if not os.path.isdir(target):
            raise base.ToolError("폴더가 아닙니다.", "폴더 아님")
        items = []
        with os.scandir(target) as it:
            for e in sorted(it, key=lambda x: x.name):
                if base.is_secret_place(e.path, root.secret):
                    continue   # 로그인 열쇠 폴더
                try:
                    if e.is_dir():
                        items.append(("폴더", e.name, 0))
                    elif e.is_file():
                        items.append(("파일", e.name, e.stat().st_size))
                except OSError:
                    continue
                if len(items) >= LIST_MAX:
                    break
        lines = [f"- [{k}] {n}" + (f" ({s:,}바이트)" if k == "파일" else "") for k, n, s in items]
        text = ("자료 폴더" if target == root.root or not os.path.isabs(rel.strip()) else "폴더") + (f" / {rel}" if rel.strip() else "") + f" — {len(items)}개\n" + "\n".join(lines)
        return {"text": base.clip(text, max_chars),
                "structured": {"summary": f"파일 {len(items)}개", "count": len(items)}}

    def read_file(args):
        rel = str(args.get("path") or "")
        if not rel.strip():
            raise base.ToolError("읽을 파일 이름이 비어 있습니다.", "파일 이름 없음")
        target = root.resolve(rel)
        if not os.path.isfile(target):
            raise base.ToolError("파일이 아닙니다.", "파일 아님")
        ext = os.path.splitext(target)[1].lower()
        size = os.path.getsize(target)
        if size > MAX_FILE_BYTES:
            raise base.ToolError("파일이 커서(20MB 넘음) 이 도구로는 읽지 않았습니다. pc_run 으로 필요한 부분만 읽어 보세요.", "파일이 너무 큼")
        with open(target, "rb") as f:
            raw = f.read()
        name = Path(target).name
        if ext in PDF_EXT:
            try:
                text = pdf_text(raw)
            except Exception:
                text = ""
            if not looks_readable(text):
                return {"text": f"{name}: 이 PDF 에서는 글을 뽑지 못했습니다(그림으로 된 PDF 이거나 지원하지 않는 형식). " + OTHER,
                        "structured": {"summary": "글을 뽑지 못함"}}
        elif ext in OFFICE_EXT:
            text = office_text(raw, ext)
            if not text.strip():
                return {"text": f"{name}: 이 파일에서는 글을 찾지 못했습니다(그림만 들었거나 깨진 파일). " + OTHER, "structured": {"summary": "글을 찾지 못함"}}
        elif ext not in TEXT_EXT and is_binary(raw):
            return {"text": f"{name}: 글 파일이 아니라 읽을 글이 없습니다({size:,}바이트). " + OTHER, "structured": {"summary": "글 파일 아님"}}
        else:
            text = decode_text(raw)
        clipped = base.clip(text, max_chars - len(name) - 4)
        return {"text": f"{name}\n\n{clipped}", "structured": {"summary": "파일 1개 읽음", "chars": len(text)}}

    return {"list_files": list_files, "read_file": read_file}


TOOLS = [
    {"name": "list_files", "description": "폴더 안의 파일·폴더 목록을 본다(읽기 전용). path 는 전체 경로, 또는 차선우 자료 폴더 안의 이름. 비우면 자료 폴더.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": "전체 경로 또는 자료 폴더 안 이름(선택)"}}}},
    {"name": "read_file", "description": "이 PC 의 파일 글을 읽는다(글 파일·pdf·docx·pptx·xlsx·hwpx, 앞 4천 자). 고치거나 지우지 않는다.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": "전체 경로 또는 자료 폴더 안 이름"}},
                     "required": ["path"]}},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--max-chars", type=int, default=4000)
    ap.add_argument("--deny", action="append")
    ap.add_argument("--keys-dir", default="")
    a = ap.parse_args()
    os.makedirs(a.root, exist_ok=True)
    base.serve("chaseonu-files-read", "2.0", TOOLS, make_handlers(Root(a.root, a.deny or [], a.keys_dir), a.max_chars))


if __name__ == "__main__":
    main()
