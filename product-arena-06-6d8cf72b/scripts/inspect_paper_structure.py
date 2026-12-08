#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) paper structure, multi-column PDF/text layout,
heading skeleton, figure/table anchor, and bilingual terminology inspector
for product-arena-06-6d8cf72b (Reading 10: Structured Literature Notes).
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

HEADING_RE = re.compile(
    r"^(?:(?:abstract|introduction|background|related work|background and related work|problem formulation|"
    r"methods?|methodology|materials and methods|materials & methods|experimental|experimental setup|"
    r"evaluation|experiments|ablation study|case study|results?|results and discussion|discussion|"
    r"conclusions?|limitations?|acknowledg(?:e)?ments?|references|appendix|data availability|"
    r"ethics statement|supplementary(?: material)?|"
    r"摘要|引言|前言|研究背景|相关工作|理论分析|方法|实验设置|实验部分|实验结果|结果|结果与讨论|结果与分析|讨论|结论|结论与展望|局限性|参考文献)\b"
    r"|(?:\d+(?:\.\d+){1,3}\.?|\d+\.|[IVXLC]+\.|[A-Z]\.(?:\d+(?:\.\d+)*\.?)?|[一二三四五六七八九十]+[、.])\s+\S+)",
    re.I,
)
ABBR_EN_RE = re.compile(r"\b([A-Za-z][a-zA-Z0-9\-]*(?:\s+[a-zA-Z0-9\-]+){0,9})\s*\(([A-Z][A-Z0-9\-]{1,12})\)")
ABBR_STOP_LEAD = {"the", "a", "an", "in", "on", "of", "for", "with", "and", "or", "by", "from", "to", "via", "using", "routine", "standard", "is", "are", "was", "were", "remains", "challenging", "develop", "define", "showed", "analyzed", "trained"}
ABBR_CLAUSE_SPLIT = {"and", "or", "with", "using", "via", "by", "from", "is", "are", "was", "were", "develop", "define", "remains", "challenging"}
ABBR_ZH_RE = re.compile(r"([\u4e00-\u9fff]{2,14})\s*[（(]([A-Za-z][A-Za-z0-9\s\-]{1,30})[)）]")
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq\.?|图|表|式)\s*\d+[A-Za-z]?\b", re.I)
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}
PLACEHOLDER_META = {"untitled", "unknown", "anonymous", "unspecified", "none", "document", "n/a", "na"}
AFFIL_RE = re.compile(r"\b(?:university|department|institute|hospital|college|school|center|centre|laboratory|abstract|keywords|doi|correspondence|email)\b|@", re.I)
AUTHOR_NAME_RE = re.compile(r"^[A-Z][a-zA-Z\-']+(?:\s+(?:[A-Z]\.?|[A-Z][a-zA-Z\-']+)){1,3}$")


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('.') over an arbitrary cwd."""
    if explicit:
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if c.exists() and c.is_dir():
            return c, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit else []) + ([input_dir / "case.json"] if input_dir else [])
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    return next((c for c in cands if c.exists() and c.is_file()), None)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def dehyphenate(text: str) -> str:
    return re.sub(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})", r"\1\2", text)


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def is_probable_heading(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 100:
        return False
    if t.endswith((".", "。", ";", ",")) and not re.match(r"^(?:\d+(?:\.\d+)*|[IVXLC]+)\.\s+\S+$", t):
        return False
    return bool(HEADING_RE.match(t))


def heading_level_of(title: str, default_level: int = 1) -> int:
    m = re.match(r"^(\d+(?:\.\d+)*)\b", title.strip())
    return len(m.group(1).split(".")) if m else default_level


def _make_block(pid: str, section: str, page: int | None, is_hd: bool, level: int, text: str) -> dict[str, Any]:
    return {"paragraph_id": pid, "section": section, "page": page, "is_heading": is_hd, "heading_level": level, "text": text}


def _make_doc(
    sid: str, title: str, authors: list[str], doi: str | None, has_pdf: bool,
    blocks: list[dict[str, Any]], page_count: int = 0, encrypted: bool = False,
    needs_ocr: list[int] | None = None, enc_issues: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "source_id": sid, "title": title, "authors": authors, "doi": doi,
        "has_pdf_pages": has_pdf, "page_count": page_count, "encrypted": encrypted,
        "needs_ocr_pages": needs_ocr or [], "encoding_issues": enc_issues or [], "blocks": blocks,
    }


def _split_author_str(raw: str) -> list[str]:
    cleaned = re.sub(r"[*†‡§\d]+(?=\s*(?:,|;|$|\band\b))", "", re.sub(r"^(?:authors?|by)\s*[:\-]\s*", "", norm_ws(raw), flags=re.I))
    return [p for p in (norm_ws(x) for x in re.split(r"\s*;\s*|\s*,\s*|\s+\band\b\s+", cleaned)) if p and p.lower() not in PLACEHOLDER_META and not AFFIL_RE.search(p) and len(p) <= 60]


def _looks_like_author_line(txt: str) -> bool:
    s = txt.strip()
    if not s or len(s) > 180 or AFFIL_RE.search(s) or s.endswith((".", "。")):
        return False
    if re.match(r"^(?:authors?|by)\s*[:\-]", s, re.I):
        return bool(_split_author_str(s))
    parts = _split_author_str(s) if ("," in s or ";" in s or " and " in s) else []
    return bool(parts) and all(AUTHOR_NAME_RE.match(p) for p in parts)


def _extract_title_and_authors(blocks: list[dict[str, Any]], meta_title: str, meta_author: str, fallback_stem: str) -> tuple[str, list[str]]:
    title = "" if meta_title.strip().lower() in PLACEHOLDER_META or meta_title.strip() == fallback_stem else meta_title.strip()
    authors = _split_author_str(meta_author) if meta_author and meta_author.strip().lower() not in PLACEHOLDER_META else []
    front_blocks: list[dict[str, Any]] = []
    for b in blocks:
        if b.get("is_heading") and b.get("section") not in ("Front Matter", "Body"):
            break
        if (b.get("section") in ("Front Matter", "Body") and not b.get("is_heading")) or (b.get("is_heading") and b.get("heading_level") == 1 and not title):
            front_blocks.append(b)
    title_idx = -1
    if not title:
        for i, b in enumerate(front_blocks):
            t = re.sub(r"^title\s*:\s*", "", b["text"].strip(), flags=re.I)
            if not t or len(t) > 180 or re.match(r"^(?:authors?|by|doi|keywords?|abstract)\s*:", t, re.I) or (AFFIL_RE.search(t) and len(t.split()) > 6) or (t.endswith(".") and len(t.split()) > 12):
                continue
            title, title_idx = t, i
            break
    if not authors:
        start = title_idx + 1 if title_idx >= 0 else 0
        for b in front_blocks[start : start + 4]:
            txt = b["text"].strip()
            if txt and txt != title and not AFFIL_RE.search(txt) and (_looks_like_author_line(txt) or (len(txt) <= 180 and not txt.endswith((".", "。")) and AUTHOR_NAME_RE.match(txt))):
                authors = _split_author_str(txt)
                if authors:
                    break
    return title or fallback_stem, authors


def _top_section_num(text: str) -> int | None:
    m = re.match(r"^(\d+)(?:\.\d+)*\.?\s+\S+", text.strip())
    return int(m.group(1)) if m else None


def _order_two_column_blocks(blocks_meta: list[tuple[int, float, float, str]]) -> list[tuple[int, float, float, str]]:
    """Segment page by full-width spanning blocks and post-column standalone section headings."""
    if not blocks_meta:
        return []
    by_y = sorted(blocks_meta, key=lambda x: (x[1], x[2]))
    ordered: list[tuple[int, float, float, str]] = []
    band: list[tuple[int, float, float, str]] = []

    def flush_band() -> None:
        if not band:
            return
        ordered.extend(sorted((b for b in band if b[0] == 1), key=lambda x: (x[1], x[2])))
        ordered.extend(sorted((b for b in band if b[0] == 2), key=lambda x: (x[1], x[2])))
        band.clear()

    for idx, b in enumerate(by_y):
        if b[0] == 0:
            flush_band()
            ordered.append(b)
            continue
        if is_probable_heading(b[3]) and band:
            other_col = 2 if b[0] == 1 else 1
            if any(x[0] == other_col and x[1] < b[1] - 12.0 for x in band):
                rest_until_col0: list[tuple[int, float, float, str]] = []
                next_is_col0 = False
                for nx in by_y[idx + 1 :]:
                    if nx[0] == 0:
                        next_is_col0 = True
                        break
                    rest_until_col0.append(nx)
                if not any(nx[0] == other_col for nx in rest_until_col0):
                    cur_num = _top_section_num(b[3])
                    other_nums = [n for x in band if x[0] == other_col for n in [_top_section_num(x[3])] if n is not None]
                    if next_is_col0 or (cur_num is not None and bool(other_nums) and cur_num > max(other_nums)):
                        flush_band()
                        ordered.append(b)
                        continue
        band.append(b)
    flush_band()
    return ordered


def deinterleave_two_column_text(raw_page: str) -> str:
    """Reconstruct reading order for layout-preserved two-column plain text without column interleaving."""
    lines = raw_page.splitlines()
    if len(lines) < 3:
        return raw_page
    split_cands = [(i, m.start(1) + 1, m.start(2)) for i, ln in enumerate(lines)
                   if not ln.lstrip().startswith(("|", "```")) for m in [re.search(r"(\S)\s{4,}(\S)", ln)] if m and m.start(2) >= 24]
    if len(split_cands) < 3:
        return raw_page

    gutters = sorted(c[2] for c in split_cands)
    gutter_x, first_idx, last_idx = gutters[len(gutters) // 2], split_cands[0][0], split_cands[-1][0]
    header_lines = [ln.strip() for ln in lines[:first_idx] if ln.strip()]
    footer_lines = [ln.strip() for ln in lines[last_idx + 1 :] if ln.strip()]
    left_lines, right_lines = [], []

    for ln in lines[first_idx : last_idx + 1]:
        if not ln.strip():
            left_lines.append("")
            right_lines.append("")
            continue
        m = re.search(r"(\S)\s{4,}(\S)", ln)
        if m and abs(m.start(2) - gutter_x) <= 18:
            left_lines.append(ln[: m.start(1) + 1].strip())
            right_lines.append(ln[m.start(2) :].strip())
        elif len(ln) - len(ln.lstrip()) >= max(18, gutter_x - 8):
            right_lines.append(ln.strip())
        else:
            left_lines.append(ln.strip())

    parts = ["\n".join(header_lines)] if header_lines else []
    for side in ("\n".join(left_lines).strip(), "\n".join(right_lines).strip()):
        if side:
            parts.append(side)
    if footer_lines:
        parts.append("\n".join(footer_lines))
    return "\n\n".join(parts)


def extract_bbox_pages(pdf_path: Path) -> list[tuple[int, str]] | None:
    """Use pdftotext -bbox-layout to reconstruct column-ordered text per page."""
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return None
    proc = subprocess.run([pdftotext, "-bbox-layout", str(pdf_path), "-"], capture_output=True, text=True, check=False, timeout=30)
    if proc.returncode != 0 or "<page" not in proc.stdout:
        return None
    try:
        root = ET.fromstring(proc.stdout)
    except ET.ParseError:
        return None
    pages_out: list[tuple[int, str]] = []
    for page_el in root.iter():
        if local_tag(page_el.tag) != "page":
            continue
        pg_num = len(pages_out) + 1
        try:
            mid_x = float(page_el.attrib.get("width", "600")) / 2.0
        except ValueError:
            mid_x = 300.0
        blocks_meta: list[tuple[int, float, float, str]] = []
        for blk in page_el.iter():
            if local_tag(blk.tag) != "block":
                continue
            try:
                xmin, xmax, ymin = float(blk.attrib.get("xMin", "0")), float(blk.attrib.get("xMax", "0")), float(blk.attrib.get("yMin", "0"))
            except ValueError:
                xmin, xmax, ymin = 0.0, 0.0, 0.0
            btxt = norm_ws(" ".join(norm_ws("".join(w.itertext())) for w in blk.iter() if local_tag(w.tag) == "word"))
            if btxt:
                col = 0 if (xmin < mid_x - 20 and xmax > mid_x + 20) else (1 if xmax <= mid_x + 25 else 2)
                blocks_meta.append((col, ymin, xmin, btxt))
        ordered = _order_two_column_blocks(blocks_meta)
        pages_out.append((pg_num, "\n\n".join(b[3] for b in ordered)) if ordered else (pg_num, ""))
    return pages_out or None


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    txt = raw_bytes.decode("latin-1", errors="replace")
    for a, b in (("\\(", "("), ("\\)", ")"), ("\\\\", "\\"), ("\\n", "\n"), ("\\r", " "), ("\\t", " ")):
        txt = txt.replace(a, b)
    return re.sub(r"\\([0-7]{1,3})", lambda m: chr(int(m.group(1), 8)), txt)


def _decompress_pdf_stream(st: bytes) -> bytes:
    try:
        return zlib.decompress(st)
    except zlib.error:
        pass
    if b"~>" in st:
        try:
            dec85 = base64.a85decode(st.strip(), adobe=True)
            try:
                return zlib.decompress(dec85)
            except zlib.error:
                return dec85
        except Exception:
            pass
    return st


def extract_stdlib_pdf_pages(pdf_path: Path) -> list[tuple[int, str]]:
    """Pure-stdlib PDF content-stream parser with coordinate-aware dual-column reconstruction."""
    try:
        raw = pdf_path.read_bytes()
    except OSError:
        return []
    if b"/Encrypt" in raw:
        return []
    mb = re.search(rb"/MediaBox\s*\[\s*([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s*\]", raw)
    page_w, page_h = (float(mb.group(3)), float(mb.group(4))) if mb else (612.0, 792.0)
    mid_x = page_w / 2.0

    pages_out: list[tuple[int, str]] = []
    for st in re.findall(rb"stream\r?\n(.*?)(?:\r?\n)?endstream", raw, re.DOTALL):
        data = _decompress_pdf_stream(st)
        if b"BT" not in data and b"Tj" not in data and b"TJ" not in data:
            continue
        text_str = data.decode("latin-1", errors="replace")
        raw_items: list[tuple[float, float, str]] = []
        cur_x, cur_y, cur_tl = 0.0, page_h, 12.0
        for bt_blk in re.findall(r"BT(.*?)ET", text_str, re.DOTALL):
            for line in bt_blk.splitlines():
                m_tl = re.search(r"([\d.\-]+)\s+TL\b", line)
                if m_tl:
                    cur_tl = float(m_tl.group(1))
                m_tm = re.search(r"[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+([\d.\-]+)\s+([\d.\-]+)\s+Tm", line)
                if m_tm:
                    cur_x, cur_y = float(m_tm.group(1)), float(m_tm.group(2))
                m_td = re.search(r"([\d.\-]+)\s+([\d.\-]+)\s+T[dD]", line)
                if m_td:
                    cur_x += float(m_td.group(1))
                    cur_y += float(m_td.group(2))
                joined = norm_ws(" ".join(_decode_pdf_literal(lit.encode("latin-1")) for lit in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", line)))
                if joined:
                    raw_items.append((page_h - cur_y, cur_x, joined))
                if re.search(r"\bT\*", line):
                    cur_y -= cur_tl

        right_ys = [y for y, x, _ in raw_items if x >= mid_x - 10]
        positioned = [
            (0 if (x < mid_x - 30 and not any(abs(y - ry) < 14.0 for ry in right_ys) and len(j) > 65 and not is_probable_heading(j))
             else (1 if x < mid_x - 10 else 2), y, x, j)
            for y, x, j in raw_items
        ]
        if not positioned:
            fallback = norm_ws(" ".join(_decode_pdf_literal(x) for x in re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)))
            if fallback:
                pages_out.append((len(pages_out) + 1, fallback))
            continue

        paras, cur_buf, prev_col, prev_y = [], [], -1, -1.0
        for col, y_top, _x, txt in _order_two_column_blocks(positioned):
            if cur_buf and (col != prev_col or abs(y_top - prev_y) > 22.0 or is_probable_heading(txt) or is_probable_heading(cur_buf[0]) or _looks_like_author_line(txt) or _looks_like_author_line(cur_buf[0])):
                paras.append(dehyphenate("\n".join(cur_buf)))
                cur_buf.clear()
            cur_buf.append(txt)
            prev_col, prev_y = col, y_top
        if cur_buf:
            paras.append(dehyphenate("\n".join(cur_buf)))
        pages_out.append((len(pages_out) + 1, "\n\n".join(norm_ws(p) for p in paras if p.strip())))
    return pages_out


def parse_pdf(pdf_path: Path, source_id: str) -> dict[str, Any]:
    pdfinfo, pdftotext = shutil.which("pdfinfo"), shutil.which("pdftotext")
    encrypted, page_count, meta_title, meta_author = False, 0, "", ""
    if pdfinfo:
        p = subprocess.run([pdfinfo, str(pdf_path)], capture_output=True, text=True, check=False, timeout=20)
        if p.returncode == 0:
            for line in p.stdout.splitlines():
                if ":" in line:
                    k, v = (s.strip() for s in line.split(":", 1))
                    if k == "Pages":
                        page_count = int(v) if v.isdigit() else 0
                    elif k == "Encrypted" and v.lower().startswith("yes"):
                        encrypted = True
                    elif k == "Title" and v:
                        meta_title = v
                    elif k == "Author" and v:
                        meta_author = v
        elif any(w in (p.stderr or "").lower() for w in ("encrypted", "password")):
            encrypted = True

    blocks, needs_ocr_pages, encoding_issues = [], [], []
    if not encrypted:
        pages_list = extract_bbox_pages(pdf_path) or []
        if not pages_list and pdftotext:
            p = subprocess.run([pdftotext, "-layout", str(pdf_path), "-"], capture_output=True, text=True, check=False, timeout=30)
            if p.returncode == 0 and p.stdout.strip():
                pages_list = [(i + 1, deinterleave_two_column_text(pg)) for i, pg in enumerate(p.stdout.split("\f")) if pg.strip() or i == 0]
        if not pages_list:
            pages_list = extract_stdlib_pdf_pages(pdf_path)
        if pages_list:
            if page_count == 0:
                page_count = max(1, len([pg for _, pg in pages_list if pg.strip()]) or len(pages_list))
            cur_sec = "Front Matter"
            for pg_i, pg_txt in pages_list[:page_count]:
                pg_clean = dehyphenate(pg_txt)
                if len(re.sub(r"\s+", "", pg_clean)) < 40:
                    needs_ocr_pages.append(pg_i)
                for b_i, chunk in enumerate(re.split(r"\n\s*\n", pg_clean), start=1):
                    t = norm_ws(chunk)
                    if not t:
                        continue
                    is_hd = is_probable_heading(t)
                    if is_hd:
                        cur_sec = t
                    pid = f"{source_id}-p{pg_i}-b{b_i}"
                    if CID_PUA_RE.search(t):
                        encoding_issues.append({"page": pg_i, "paragraph_id": pid, "sample": t[:80]})
                    blocks.append(_make_block(pid, cur_sec, pg_i, is_hd, heading_level_of(t) if is_hd else 0, t))

    if not blocks and not encrypted:
        if b"/Encrypt" in pdf_path.read_bytes():
            encrypted = True
        else:
            needs_ocr_pages = list(range(1, max(1, page_count) + 1))

    title, authors = _extract_title_and_authors(blocks, meta_title, meta_author, pdf_path.stem)
    return _make_doc(source_id, title, authors, None, True, blocks, page_count, encrypted, needs_ocr_pages, encoding_issues)


def parse_docx(path: Path, source_id: str) -> dict[str, Any]:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    blocks, cur_sec = [], "Body"
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            for idx, p in enumerate(root.findall(f".//{w_ns}p"), start=1):
                txt = norm_ws("".join((t.text or "") for t in p.findall(f".//{w_ns}t")))
                if not txt:
                    continue
                ps_el = p.find(f".//{w_ns}pStyle")
                pstyle = ps_el.attrib.get(f"{w_ns}val", "") if ps_el is not None else ""
                is_hd = "heading" in pstyle.lower() or "title" in pstyle.lower() or is_probable_heading(txt)
                if is_hd:
                    cur_sec = txt
                blocks.append(_make_block(f"{source_id}-p{idx}", cur_sec, None, is_hd, heading_level_of(txt) if is_hd else 0, txt))
    title, authors = _extract_title_and_authors(blocks, "", "", path.stem)
    return _make_doc(source_id, title, authors, None, False, blocks)


def parse_markdown_or_text(path: Path, source_id: str) -> dict[str, Any]:
    raw = deinterleave_two_column_text(path.read_text(encoding="utf-8", errors="replace"))
    return parse_markdown_text(raw, source_id, path.stem)


def parse_markdown_text(raw: str, source_id: str, default_title: str = "Document") -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    cur_sec, title, buf, idx = "Body", default_title, [], 0

    def flush() -> None:
        nonlocal idx, cur_sec
        txt = norm_ws(" ".join(buf))
        buf.clear()
        if txt:
            idx += 1
            is_hd = is_probable_heading(txt)
            if is_hd:
                cur_sec = txt
            blocks.append(_make_block(f"{source_id}-p{idx}", cur_sec, None, is_hd, heading_level_of(txt) if is_hd else 0, txt))

    for line in raw.splitlines():
        s = line.strip()
        if not s:
            flush()
        elif s.startswith("#"):
            flush()
            lvl, hd = len(s) - len(s.lstrip("#")), s.lstrip("#").strip()
            if lvl == 1 and title == default_title:
                title = hd
            cur_sec = hd or cur_sec
            idx += 1
            blocks.append(_make_block(f"{source_id}-h{idx}", cur_sec, None, True, lvl, cur_sec))
        elif is_probable_heading(s) and not buf:
            buf.append(s)
            flush()
        elif _looks_like_author_line(s):
            flush()
            buf.append(s)
            flush()
        else:
            buf.append(s)
    flush()
    final_title, authors = _extract_title_and_authors(blocks, "" if title == default_title else title, "", default_title)
    return _make_doc(source_id, final_title, authors, None, False, blocks)


def parse_json_or_xml(path: Path, source_id: str) -> dict[str, Any]:
    if path.suffix.lower() == ".xml":
        root = ET.parse(path).getroot()
        title, doi, authors, blocks, counter = path.stem, None, [], [], [0]
        for el in root.iter():
            lt = local_tag(el.tag)
            if lt == "article-title" and title == path.stem:
                title = norm_ws("".join(el.itertext()))
            elif lt == "article-id" and el.attrib.get("pub-id-type") == "doi" and not doi:
                doi = norm_ws("".join(el.itertext()))
            elif lt == "contrib" and el.attrib.get("contrib-type", "author") == "author":
                given = norm_ws(" ".join("".join(c.itertext()) for c in el.iter() if local_tag(c.tag) == "given-names"))
                sur = norm_ws(" ".join("".join(c.itertext()) for c in el.iter() if local_tag(c.tag) == "surname"))
                full = norm_ws(f"{given} {sur}")
                if full and full not in authors:
                    authors.append(full)

        def walk(node: ET.Element, sec: str, lvl: int) -> None:
            cur_sec = sec
            for ch in node:
                lt = local_tag(ch.tag)
                if lt == "title" and local_tag(node.tag) in ("sec", "abstract"):
                    t = norm_ws("".join(ch.itertext()))
                    if t:
                        cur_sec = t
                        counter[0] += 1
                        blocks.append(_make_block(f"{source_id}-h{counter[0]}", cur_sec, None, True, lvl, cur_sec))
                elif lt == "p":
                    t = norm_ws("".join(ch.itertext()))
                    if t:
                        counter[0] += 1
                        blocks.append(_make_block(ch.attrib.get("id") or f"{source_id}-p{counter[0]}", cur_sec, None, False, 0, t))
                elif lt in ("sec", "abstract", "body", "back"):
                    walk(ch, "Abstract" if lt == "abstract" else cur_sec, lvl + (1 if lt == "sec" else 0))

        walk(root, "Body", 1)
        return _make_doc(source_id, title, authors, doi, False, blocks)

    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(data, dict):
        return _make_doc(source_id, path.stem, [], None, False, [])
    title = str(data.get("title") or path.stem)
    doi = data.get("doi")
    authors = data.get("authors", []) if isinstance(data.get("authors"), list) else []
    has_pdf = bool(data.get("has_pdf_pages", False))
    blocks, seen_secs = [], set()
    for idx, it in enumerate(data.get("sections") or data.get("paragraphs") or data.get("blocks") or [], start=1):
        if not isinstance(it, dict):
            continue
        sec = str(it.get("section") or it.get("heading") or it.get("title") or "Body")
        if sec not in seen_secs and sec != "Body":
            seen_secs.add(sec)
            blocks.append(_make_block(f"{source_id}-h{idx}", sec, it.get("page") if has_pdf else None, True, int(it.get("heading_level", heading_level_of(sec))), sec))
        if isinstance(it.get("paragraphs"), list):
            for j, sub in enumerate(it["paragraphs"], start=1):
                txt = norm_ws(str(sub.get("text", sub) if isinstance(sub, dict) else sub))
                pid = str(sub.get("paragraph_id") or sub.get("id") or f"{source_id}-s{idx}-p{j}") if isinstance(sub, dict) else f"{source_id}-s{idx}-p{j}"
                if txt:
                    blocks.append(_make_block(pid, sec, None, False, 0, txt))
        else:
            txt = norm_ws(str(it.get("text") or it.get("content") or ""))
            if txt:
                blocks.append(_make_block(str(it.get("paragraph_id") or it.get("id") or f"{source_id}-p{idx}"), sec, it.get("page") if has_pdf else None, False, 0, txt))
    return _make_doc(source_id, title, authors, doi, has_pdf, blocks)


def inspect_input_dir(
    input_dir: Path, case_json_path: Path | None = None, allow_recursive: bool = True
) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data = json.loads(resolved_case.read_text(encoding="utf-8")) if (resolved_case and resolved_case.exists()) else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    docs: list[dict[str, Any]] = []
    for fpath in sorted(input_dir.rglob("*") if allow_recursive else input_dir.iterdir()):
        if not fpath.is_file() or any(sd in fpath.parts for sd in SKIP_DIRS) or fpath.name in ("case.json", "task.md") or fpath.name.startswith("."):
            continue
        suf, sid = fpath.suffix.lower(), fpath.stem
        if suf == ".pdf":
            docs.append(parse_pdf(fpath, sid))
        elif suf == ".docx":
            docs.append(parse_docx(fpath, sid))
        elif suf in (".md", ".txt"):
            docs.append(parse_markdown_or_text(fpath, sid))
        elif suf in (".json", ".xml"):
            docs.append(parse_json_or_xml(fpath, sid))

    if not docs and isinstance(case_data.get("paper_text"), str) and case_data["paper_text"].strip():
        docs.append(parse_markdown_text(case_data["paper_text"], "case_paper", str(case_data.get("title") or "Paper")))

    headings, fig_table_refs, terminology_candidates, seen_abbr = [], [], [], set()
    for doc in docs:
        sid = doc["source_id"]
        if (not doc.get("title") or doc["title"] == sid) and case_data.get("title"):
            doc["title"] = case_data["title"]
        if not doc.get("doi") and case_data.get("doi"):
            doc["doi"] = case_data["doi"]
        if not doc.get("authors") and isinstance(case_data.get("authors"), list):
            doc["authors"] = case_data["authors"]

        for b in doc.get("blocks", []):
            if b.get("is_heading"):
                headings.append({"section_id": f"SEC-{len(headings) + 1}", "source_id": sid, "heading": b["text"],
                                 "heading_level": b.get("heading_level", 1), "paragraph_id": b["paragraph_id"], "page": b.get("page")})
            for ref in FIG_TAB_RE.findall(b["text"]):
                fig_table_refs.append({"source_id": sid, "ref": ref, "paragraph_id": b["paragraph_id"], "page": b.get("page")})
            for full_t, abbr in ABBR_EN_RE.findall(b["text"]):
                words = norm_ws(full_t).split()
                for wi in range(len(words) - 1, -1, -1):
                    w_low = words[wi].lower()
                    if w_low in ABBR_CLAUSE_SPLIT:
                        if (w_low not in ("and", "or")) or (wi > 0 and words[wi - 1][0].islower() and wi + 1 < len(words) and words[wi + 1][0].islower()):
                            words = words[wi + 1 :]
                            break
                while words and words[0].lower() in ABBR_STOP_LEAD:
                    words.pop(0)
                cleaned_t = " ".join(words)
                if len(cleaned_t) >= 3 and (cleaned_t, abbr) not in seen_abbr:
                    seen_abbr.add((cleaned_t, abbr))
                    terminology_candidates.append({"canonical_term": cleaned_t, "aliases": [abbr], "bilingual_pair": "",
                                                   "definition": f"{cleaned_t} ({abbr})", "source_id": sid, "paragraph_id": b["paragraph_id"]})
            for zh_t, en_t in ABBR_ZH_RE.findall(b["text"]):
                pair = (zh_t.strip(), en_t.strip())
                if pair not in seen_abbr:
                    seen_abbr.add(pair)
                    terminology_candidates.append({"canonical_term": pair[0], "aliases": [pair[1]], "bilingual_pair": f"{pair[0]} <-> {pair[1]}",
                                                   "definition": f"{pair[0]} ({pair[1]})", "source_id": sid, "paragraph_id": b["paragraph_id"]})

    return {
        "case_id": case_data.get("case_id", ""), "output_contract": case_data.get("output_contract", {}),
        "input_dir_resolved": str(input_dir), "task_excerpt": task_md[:2000], "documents": docs,
        "headings": headings, "figures_tables_refs": fig_table_refs, "terminology_candidates": terminology_candidates,
    }


def render_markdown(parsed: dict[str, Any]) -> str:
    lines = [f"# Parsed Paper Structure (`case_id`: `{parsed.get('case_id', '')}`)", "", "## Heading Skeleton"]
    for h in parsed.get("headings", []):
        lines.append(f"{'  ' * max(0, int(h.get('heading_level', 1)) - 1)}- **{h['heading']}** (`{h['paragraph_id']}`)")
    lines.append("")
    for d in parsed.get("documents", []):
        lines.append(f"## Document `{d['source_id']}`: {d.get('title', '')}")
        if d.get("authors"):
            lines.append(f"- Authors: {', '.join(d['authors'])}")
        if d.get("encrypted"):
            lines.append("- WARNING: Encrypted PDF")
        if d.get("needs_ocr_pages"):
            lines.append(f"- WARNING: Needs OCR on pages {d['needs_ocr_pages']}")
        for b in d.get("blocks", [])[:120]:
            pg = f"p.{b['page']} " if b.get("page") is not None else ""
            lines.append(f"- [{pg}{b['paragraph_id']}] ({b.get('section', '')}): {b['text']}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect paper structure, headings, and bilingual terminology.")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovers /input, /app/input, input, .)")
    parser.add_argument("--case-json", default="", help="Optional case.json path")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    parsed = inspect_input_dir(in_dir, case_json_path=discover_case_json(args.case_json, in_dir), allow_recursive=allow_rec)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(parsed), encoding="utf-8")
    print(json.dumps({"case_id": parsed["case_id"], "headings": len(parsed["headings"]), "docs": len(parsed["documents"]), "terms": len(parsed["terminology_candidates"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
