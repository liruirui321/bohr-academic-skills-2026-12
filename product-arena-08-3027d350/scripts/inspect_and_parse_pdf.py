#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) layout-aware PDF & scientific document parser
for product-arena-08-3027d350 (Reading 01).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

GREEK_MATH_RE = re.compile(r"[α-ωΑ-ΩΔΣΠΩμ±≤≥≈≠×÷∑∫∂∇→←↔°℃]")
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")
HEADING_RE = re.compile(
    r"^(?:"
    r"(?:abstract|introduction|background|methods?|materials and methods|"
    r"results?|discussion|conclusions?|acknowledg(?:e)?ments?|references|appendix|"
    r"摘要|引言|前言|方法|实验部分|结果与讨论|结论|致谢|参考文献)\b"
    r"|(?:\d+(?:\.\d+){0,3}|[A-Z]\.\d+(?:\.\d+)*|[一二三四五六七八九十]+[、.])\s+\S+"
    r")",
    re.IGNORECASE,
)
FIG_CAPTION_RE = re.compile(r"^(?:Fig(?:ure)?\.?|图)\s*\d+[A-Za-z]?[:.\s]", re.IGNORECASE)
TABLE_CAPTION_RE = re.compile(r"^(?:Table|Tab\.?|表)\s*\d+[A-Za-z]?[:.\s]", re.IGNORECASE)
EQ_NUM_RE = re.compile(r"(?:Eq\.?\s*\(?\d+\)?|\(\d+(?:\.\d+)?\)\s*$|式\s*[（(]\d+[)）])")
PAGE_NUM_ONLY_RE = re.compile(r"^(?:[-–—]?\s*\d+\s*[-–—]?|page\s+\d+(?:\s+of\s+\d+)?|第?\s*\d+\s*页)$", re.I)


def probe_tools() -> dict[str, str | None]:
    return {
        cmd: shutil.which(cmd)
        for cmd in ("pdfinfo", "pdftotext", "pdftoppm", "tesseract", "mutool")
    }


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def run_cmd(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def parse_pdf_info(pdf_path: Path, pdfinfo_bin: str | None) -> dict[str, Any]:
    info: dict[str, Any] = {"page_count": 0, "encrypted": False, "title": "", "raw": {}}
    if pdfinfo_bin:
        rc, out, err = run_cmd([pdfinfo_bin, str(pdf_path)])
        if rc == 0:
            for line in out.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    info["raw"][k.strip()] = v.strip()
            if "Pages" in info["raw"]:
                try:
                    info["page_count"] = int(info["raw"]["Pages"])
                except ValueError:
                    pass
            enc = info["raw"].get("Encrypted", "").lower()
            info["encrypted"] = enc.startswith("yes")
            info["title"] = info["raw"].get("Title", "")
            return info
        if "password" in (err or "").lower() or "encrypted" in (err or "").lower():
            info["encrypted"] = True
            return info

    # Pure-stdlib fallback inspection
    raw = pdf_path.read_bytes()
    if b"/Encrypt" in raw:
        info["encrypted"] = True
    pages = len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))
    info["page_count"] = max(pages, 1 if b"%PDF" in raw else 0)
    return info


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(raw_bytes)
    while i < n:
        ch = raw_bytes[i]
        if ch == 0x5C and i + 1 < n:
            nxt = raw_bytes[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            if 0x30 <= nxt <= 0x37:
                oct_digits = raw_bytes[i + 1 : i + 4]
                m = re.match(rb"[0-7]{1,3}", oct_digits)
                if m:
                    out.append(int(m.group(0), 8) & 0xFF)
                    i += 1 + len(m.group(0))
                    continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def fallback_stdlib_pdf_pages(pdf_path: Path) -> list[dict[str, Any]]:
    """Pure-stdlib PDF content stream text extractor for simple/synthetic PDFs."""
    raw = pdf_path.read_bytes()
    streams: list[bytes] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        chunk = m.group(1)
        try:
            streams.append(zlib.decompress(chunk))
        except zlib.error:
            streams.append(chunk)

    pages: list[dict[str, Any]] = []
    for idx, st in enumerate(streams, start=1):
        lines: list[dict[str, Any]] = []
        # Extract literal strings from Tj / TJ / ' operators with optional Tm/Td y hints
        cur_y = 750.0
        cur_x = 50.0
        for tok in re.finditer(
            rb"([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+(?:Td|TD)\b|"
            rb"1\s+0\s+0\s+1\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+Tm\b|"
            rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|')|"
            rb"\[(.*?)\]\s*TJ",
            st,
            re.DOTALL,
        ):
            if tok.group(1) is not None:
                cur_x += float(tok.group(1))
                cur_y += float(tok.group(2))
            elif tok.group(3) is not None:
                cur_x = float(tok.group(3))
                cur_y = float(tok.group(4))
            elif tok.group(5) is not None:
                txt = norm_ws(_decode_pdf_literal(tok.group(5)))
                if txt:
                    lines.append({"xMin": cur_x, "yMin": 800.0 - cur_y, "xMax": cur_x + max(40.0, len(txt) * 5.0), "yMax": 812.0 - cur_y, "text": txt, "words": []})
            elif tok.group(6) is not None:
                parts = [_decode_pdf_literal(p.group(1)) for p in re.finditer(rb"\(((?:\\.|[^\\)])*)\)", tok.group(6))]
                txt = norm_ws("".join(parts))
                if txt:
                    lines.append({"xMin": cur_x, "yMin": 800.0 - cur_y, "xMax": cur_x + max(40.0, len(txt) * 5.0), "yMax": 812.0 - cur_y, "text": txt, "words": []})
        if lines:
            pages.append({"page": idx, "width": 612.0, "height": 792.0, "lines": lines, "method": "stdlib_pdf_stream"})
    return pages


def parse_bbox_xml(xml_text: str) -> list[dict[str, Any]]:
    """Parse XHTML output from `pdftotext -bbox-layout`."""
    root = ET.fromstring(xml_text)

    def local(tag: str) -> str:
        return tag.split("}", 1)[-1]

    pages: list[dict[str, Any]] = []
    page_num = 0
    for elem in root.iter():
        if local(elem.tag) != "page":
            continue
        page_num += 1
        w = float(elem.attrib.get("width", "612") or 612)
        h = float(elem.attrib.get("height", "792") or 792)
        lines: list[dict[str, Any]] = []
        for line_el in elem.iter():
            if local(line_el.tag) != "line":
                continue
            words: list[dict[str, Any]] = []
            for w_el in line_el:
                if local(w_el.tag) != "word":
                    continue
                wt = (w_el.text or "").strip()
                if not wt:
                    continue
                words.append(
                    {
                        "xMin": float(w_el.attrib.get("xMin", "0")),
                        "yMin": float(w_el.attrib.get("yMin", "0")),
                        "xMax": float(w_el.attrib.get("xMax", "0")),
                        "yMax": float(w_el.attrib.get("yMax", "0")),
                        "text": wt,
                    }
                )
            if not words:
                continue
            text = norm_ws(" ".join(wd["text"] for wd in words))
            if not text:
                continue
            lines.append(
                {
                    "xMin": min(wd["xMin"] for wd in words),
                    "yMin": min(wd["yMin"] for wd in words),
                    "xMax": max(wd["xMax"] for wd in words),
                    "yMax": max(wd["yMax"] for wd in words),
                    "text": text,
                    "words": words,
                }
            )
        pages.append({"page": page_num, "width": w, "height": h, "lines": lines, "method": "pdftotext_bbox"})
    return pages


def detect_columns_for_lines(lines: list[dict[str, Any]], page_w: float) -> tuple[str, list[float]]:
    """Detect vertical column split positions from narrow lines."""
    narrow = [ln for ln in lines if (ln["xMax"] - ln["xMin"]) <= 0.56 * page_w]
    if len(narrow) < 6:
        return "single_column", []

    # Check if mid-page gutter around 0.42..0.58 * W has low occupancy
    left_count = sum(1 for ln in narrow if ln["xMax"] <= 0.50 * page_w)
    right_count = sum(1 for ln in narrow if ln["xMin"] >= 0.50 * page_w)
    if left_count >= 3 and right_count >= 3:
        # Refine gutter x between max(left xMax) and min(right xMin) near center
        best_x = 0.50 * page_w
        best_hits = 10**9
        for frac in range(42, 59):
            gx = (frac / 100.0) * page_w
            hits = sum(1 for ln in narrow if ln["xMin"] < gx < ln["xMax"])
            if hits < best_hits:
                best_hits = hits
                best_x = gx
        if best_hits <= max(1, int(0.10 * len(narrow))):
            return "two_column", [best_x]

    # Check 3-column layout
    g1 = 0.34 * page_w
    g2 = 0.66 * page_w
    c1 = sum(1 for ln in narrow if ln["xMax"] <= g1 + 0.03 * page_w)
    c2 = sum(1 for ln in narrow if ln["xMin"] >= g1 - 0.03 * page_w and ln["xMax"] <= g2 + 0.03 * page_w)
    c3 = sum(1 for ln in narrow if ln["xMin"] >= g2 - 0.03 * page_w)
    if c1 >= 3 and c2 >= 3 and c3 >= 3:
        return "three_column", [g1, g2]

    return "single_column", []


def assign_column(ln: dict[str, Any], gutters: list[float], page_w: float) -> tuple[bool, int]:
    width = ln["xMax"] - ln["xMin"]
    if not gutters:
        return False, 0
    if width > 0.60 * page_w:
        return True, 0
    for g in gutters:
        if ln["xMin"] < g - 4.0 and ln["xMax"] > g + 4.0 and width > 0.32 * page_w:
            return True, 0
    cx = 0.5 * (ln["xMin"] + ln["xMax"])
    for idx, g in enumerate(gutters):
        if cx < g:
            return False, idx
    return False, len(gutters)


def order_page_lines_and_group_blocks(
    page_data: dict[str, Any],
    strip_chrome_norm: set[str],
    doc_id: str,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    page_num = page_data["page"]
    page_w = page_data["width"] or 612.0
    page_h = page_data["height"] or 792.0
    lines = page_data["lines"]

    chrome_blocks: list[dict[str, Any]] = []
    body_lines: list[dict[str, Any]] = []

    for ln in lines:
        txt = ln["text"]
        norm_key = re.sub(r"\d+", "#", txt.lower()).strip()
        is_top = ln["yMin"] < 0.08 * page_h
        is_bot = ln["yMax"] > 0.92 * page_h
        if (is_top or is_bot) and (norm_key in strip_chrome_norm or PAGE_NUM_ONLY_RE.match(txt)):
            chrome_blocks.append(
                {
                    "page": page_num,
                    "block_type": "running_header" if is_top else "running_footer",
                    "text": txt,
                    "bbox": [round(ln["xMin"], 1), round(ln["yMin"], 1), round(ln["xMax"], 1), round(ln["yMax"], 1)],
                }
            )
        else:
            body_lines.append(ln)

    layout_type, gutters = detect_columns_for_lines(body_lines, page_w)
    if gutters and any(assign_column(ln, gutters, page_w)[0] for ln in body_lines):
        layout_type = f"{layout_type}+spanning"

    # Sort all lines vertically first to slice into spanning bands
    body_lines.sort(key=lambda l: (round(l["yMin"], 1), round(l["xMin"], 1)))
    bands: list[list[dict[str, Any]]] = []
    cur_band: list[dict[str, Any]] = []
    for ln in body_lines:
        is_span, col_idx = assign_column(ln, gutters, page_w)
        ln["_is_span"] = is_span
        ln["_col"] = col_idx
        if is_span:
            if cur_band:
                bands.append(cur_band)
                cur_band = []
            bands.append([ln])
        else:
            cur_band.append(ln)
    if cur_band:
        bands.append(cur_band)

    ordered_lines: list[dict[str, Any]] = []
    for band in bands:
        if len(band) == 1 and band[0]["_is_span"]:
            ordered_lines.extend(band)
        else:
            band.sort(key=lambda l: (l["_col"], round(l["yMin"], 1), round(l["xMin"], 1)))
            ordered_lines.extend(band)

    # Group adjacent lines in same column into semantic blocks
    blocks: list[dict[str, Any]] = []
    cur_group: list[dict[str, Any]] = []

    def flush_group(grp: list[dict[str, Any]]) -> None:
        if not grp:
            return
        raw_lines = [g["text"] for g in grp]
        # De-hyphenate soft line breaks carefully
        joined = ""
        for idx, line_txt in enumerate(raw_lines):
            if idx == 0:
                joined = line_txt
            elif joined.endswith("-") and len(joined) >= 2 and joined[-2].isalpha() and line_txt and line_txt[0].islower():
                joined = joined[:-1] + line_txt
            else:
                joined = joined + " " + line_txt
        joined = norm_ws(joined)
        if not joined:
            return

        btype = "paragraph"
        heading_level = None
        if page_num == 1 and len(blocks) == 0 and grp[0]["_is_span"] and len(joined) < 220:
            btype = "title"
        elif TABLE_CAPTION_RE.match(joined):
            btype = "table_caption"
        elif FIG_CAPTION_RE.match(joined):
            btype = "figure_caption"
        elif HEADING_RE.match(joined) and len(joined) < 160:
            btype = "heading"
            m_num = re.match(r"^(\d+(?:\.\d+){0,3})\b", joined)
            heading_level = len(m_num.group(1).split(".")) if m_num else 1
        elif EQ_NUM_RE.search(joined) and (GREEK_MATH_RE.search(joined) or "=" in joined):
            btype = "equation"
        elif grp[0]["yMin"] > 0.86 * page_h and re.match(r"^(?:\[\d+\]|\*|\d+\s+[A-Z])", joined):
            btype = "footnote"

        b_idx = len(blocks) + 1
        blk: dict[str, Any] = {
            "block_id": f"P{page_num}-B{b_idx:03d}",
            "source_document_id": doc_id,
            "page": page_num,
            "column_index": int(grp[0]["_col"]),
            "spanning": bool(grp[0]["_is_span"]),
            "block_type": btype,
            "text": joined,
            "raw_lines": raw_lines,
            "bbox": [
                round(min(g["xMin"] for g in grp), 1),
                round(min(g["yMin"] for g in grp), 1),
                round(max(g["xMax"] for g in grp), 1),
                round(max(g["yMax"] for g in grp), 1),
            ],
            "extraction_method": page_data.get("method", "unknown"),
            "lines_detail": grp,
        }
        if heading_level is not None:
            blk["heading_level"] = heading_level
        blocks.append(blk)

    for ln in ordered_lines:
        if not cur_group:
            cur_group = [ln]
            continue
        prev = cur_group[-1]
        same_col = prev["_col"] == ln["_col"] and prev["_is_span"] == ln["_is_span"]
        y_gap = ln["yMin"] - prev["yMax"]
        is_new_struct = bool(
            HEADING_RE.match(ln["text"])
            or FIG_CAPTION_RE.match(ln["text"])
            or TABLE_CAPTION_RE.match(ln["text"])
        )
        prev_is_heading = bool(HEADING_RE.match(prev["text"]) and len(prev["text"]) < 120)
        if same_col and -4.0 <= y_gap <= 11.0 and not is_new_struct and not prev_is_heading:
            cur_group.append(ln)
        else:
            flush_group(cur_group)
            cur_group = [ln]
    flush_group(cur_group)

    return layout_type, blocks, chrome_blocks


def extract_tables_from_blocks(blocks: list[dict[str, Any]], doc_id: str) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    t_idx = 0
    i = 0
    while i < len(blocks):
        blk = blocks[i]
        if blk["block_type"] == "table_caption":
            caption = blk["text"]
            page_num = blk["page"]
            # Look ahead 1-2 blocks on same page for tabular lines
            candidate_lines: list[dict[str, Any]] = []
            j = i + 1
            while j < len(blocks) and blocks[j]["page"] == page_num and j <= i + 3:
                if blocks[j]["block_type"] in ("paragraph", "table_caption", "figure_caption") and blocks[j]["block_type"] != "paragraph":
                    break
                lns = blocks[j].get("lines_detail", [])
                if any(len(ln.get("words", [])) >= 2 for ln in lns):
                    candidate_lines.extend(lns)
                    if len(candidate_lines) >= 2:
                        break
                j += 1
            rows: list[list[str]] = []
            for ln in candidate_lines:
                words = ln.get("words", [])
                if words:
                    cells: list[str] = [words[0]["text"]]
                    for w_prev, w_cur in zip(words, words[1:]):
                        if w_cur["xMin"] - w_prev["xMax"] > 10.0:
                            cells.append(w_cur["text"])
                        else:
                            cells[-1] += " " + w_cur["text"]
                    if len(cells) >= 2:
                        rows.append([c.strip() for c in cells])
                else:
                    parts = [p.strip() for p in re.split(r"\s{2,}|\|", ln["text"]) if p.strip()]
                    if len(parts) >= 2:
                        rows.append(parts)
            if rows:
                t_idx += 1
                max_cols = max(len(r) for r in rows)
                norm_rows = [r + [""] * (max_cols - len(r)) for r in rows]
                md_lines = [
                    "| " + " | ".join(norm_rows[0]) + " |",
                    "| " + " | ".join(["---"] * max_cols) + " |",
                ]
                for r in norm_rows[1:]:
                    md_lines.append("| " + " | ".join(r) + " |")
                tables.append(
                    {
                        "table_id": f"T{t_idx}",
                        "source_document_id": doc_id,
                        "page": page_num,
                        "block_id": blk["block_id"],
                        "caption": caption,
                        "rows": norm_rows,
                        "markdown": "\n".join(md_lines),
                        "merged_cell_warning": len({len(r) for r in rows}) > 1,
                    }
                )
        i += 1
    return tables


def run_ocr_for_page(pdf_path: Path, page_num: int, pdftoppm_bin: str, tesseract_bin: str) -> str:
    with tempfile.TemporaryDirectory() as td:
        prefix = Path(td) / "page"
        rc, _, _ = run_cmd([pdftoppm_bin, "-png", "-r", "200", "-f", str(page_num), "-l", str(page_num), str(pdf_path), str(prefix)])
        if rc != 0:
            return ""
        imgs = sorted(Path(td).glob("page*.png"))
        if not imgs:
            return ""
        rc2, out2, _ = run_cmd([tesseract_bin, str(imgs[0]), "stdout"])
        return out2.strip() if rc2 == 0 else ""


def parse_pdf_document(pdf_path: Path, tools: dict[str, str | None], run_ocr: bool) -> dict[str, Any]:
    doc_id = pdf_path.name
    info = parse_pdf_info(pdf_path, tools["pdfinfo"])
    uncertainties: list[dict[str, Any]] = []

    if info["encrypted"]:
        return {
            "source_document_id": doc_id,
            "path": str(pdf_path),
            "page_count": info["page_count"],
            "encrypted": True,
            "layout_types_detected": [],
            "blocks": [],
            "tables": [],
            "equations": [],
            "headings": [],
            "running_chrome": [],
            "unreadable_pages": list(range(1, max(1, info["page_count"]) + 1)),
            "uncertainties": [
                {
                    "issue_type": "encrypted_pdf",
                    "page": None,
                    "description": f"{doc_id} is encrypted/password-protected and cannot be parsed.",
                    "manual_review_target": doc_id,
                }
            ],
        }

    pages: list[dict[str, Any]] = []
    if tools["pdftotext"]:
        rc, xml_out, _ = run_cmd([tools["pdftotext"], "-bbox-layout", str(pdf_path), "-"])
        if rc == 0 and "<page" in xml_out:
            pages = parse_bbox_xml(xml_out)

    if not pages and tools["pdftotext"]:
        rc, txt_out, _ = run_cmd([tools["pdftotext"], "-layout", str(pdf_path), "-"])
        if rc == 0 and txt_out.strip():
            raw_pages = txt_out.split("\f")
            for idx, ptxt in enumerate(raw_pages, start=1):
                if idx == len(raw_pages) and not ptxt.strip():
                    continue
                lns = []
                for li, ln_str in enumerate(ptxt.splitlines()):
                    if ln_str.strip():
                        lns.append({"xMin": 40.0, "yMin": 50.0 + li * 14.0, "xMax": 560.0, "yMax": 62.0 + li * 14.0, "text": norm_ws(ln_str), "words": []})
                pages.append({"page": idx, "width": 612.0, "height": 792.0, "lines": lns, "method": "pdftotext_layout"})

    if not pages:
        pages = fallback_stdlib_pdf_pages(pdf_path)

    # Identify repeated margin lines across >= 2 pages
    margin_counts: dict[str, set[int]] = {}
    if len(pages) >= 2:
        for pg in pages:
            ph = pg["height"] or 792.0
            for ln in pg["lines"]:
                if ln["yMin"] < 0.08 * ph or ln["yMax"] > 0.92 * ph:
                    nk = re.sub(r"\d+", "#", ln["text"].lower()).strip()
                    margin_counts.setdefault(nk, set()).add(pg["page"])
    strip_chrome_norm = {k for k, pset in margin_counts.items() if len(pset) >= 2}

    all_blocks: list[dict[str, Any]] = []
    all_chrome: list[dict[str, Any]] = []
    layout_types: list[str] = []
    unreadable_pages: list[int] = []

    for pg in pages:
        non_ws_chars = sum(len(re.sub(r"\s+", "", ln["text"])) for ln in pg["lines"])
        if non_ws_chars < 40:
            if run_ocr and tools["pdftoppm"] and tools["tesseract"]:
                ocr_txt = run_ocr_for_page(pdf_path, pg["page"], tools["pdftoppm"], tools["tesseract"])
                if len(re.sub(r"\s+", "", ocr_txt)) >= 20:
                    pg["method"] = "ocr"
                    pg["lines"] = [
                        {"xMin": 40.0, "yMin": 60.0 + li * 14.0, "xMax": 560.0, "yMax": 72.0 + li * 14.0, "text": norm_ws(l), "words": []}
                        for li, l in enumerate(ocr_txt.splitlines())
                        if l.strip()
                    ]
                    uncertainties.append(
                        {
                            "issue_type": "ocr_required",
                            "page": pg["page"],
                            "description": f"Page {pg['page']} had <40 text-layer chars and was parsed via OCR; verify symbols manually.",
                            "manual_review_target": f"{doc_id}#page={pg['page']}",
                        }
                    )
                else:
                    unreadable_pages.append(pg["page"])
            else:
                unreadable_pages.append(pg["page"])
                uncertainties.append(
                    {
                        "issue_type": "ocr_required",
                        "page": pg["page"],
                        "description": f"Page {pg['page']} has {non_ws_chars} selectable chars (<40) and requires OCR.",
                        "manual_review_target": f"{doc_id}#page={pg['page']}",
                    }
                )

        ltype, blocks, chrome = order_page_lines_and_group_blocks(pg, strip_chrome_norm, doc_id)
        if ltype not in layout_types:
            layout_types.append(ltype)
        all_chrome.extend(chrome)
        all_blocks.extend(blocks)

    tables = extract_tables_from_blocks(all_blocks, doc_id)

    # Detect cross-page / cross-column continuations & encoding anomalies
    for idx, blk in enumerate(all_blocks):
        if CID_PUA_RE.search(blk["text"]):
            uncertainties.append(
                {
                    "issue_type": "symbol_encoding_uncertainty",
                    "page": blk["page"],
                    "description": f"Block {blk['block_id']} contains CID/replacement/PUA glyphs; do not extrapolate symbols.",
                    "manual_review_target": f"{doc_id}#{blk['block_id']}",
                }
            )
        if idx > 0 and blk["block_type"] == "paragraph" and all_blocks[idx - 1]["block_type"] == "paragraph":
            prev_txt = all_blocks[idx - 1]["text"]
            if prev_txt and prev_txt[-1] not in ".?!:。？！：" and blk["text"] and blk["text"][0].islower():
                blk["continues_from_block"] = all_blocks[idx - 1]["block_id"]
        blk.pop("lines_detail", None)
    headings = [
        {"block_id": b["block_id"], "page": b["page"], "level": b.get("heading_level", 1), "text": b["text"]}
        for b in all_blocks
        if b["block_type"] == "heading"
    ]
    equations = [
        {"equation_id": f"EQ-{i+1}", "page": b["page"], "block_id": b["block_id"], "text": b["text"]}
        for i, b in enumerate(all_blocks)
        if b["block_type"] == "equation"
    ]

    return {
        "source_document_id": doc_id,
        "path": str(pdf_path),
        "page_count": max(info["page_count"], len(pages)),
        "encrypted": False,
        "layout_types_detected": layout_types,
        "blocks": all_blocks,
        "tables": tables,
        "equations": equations,
        "headings": headings,
        "running_chrome": all_chrome,
        "unreadable_pages": sorted(set(unreadable_pages)),
        "uncertainties": uncertainties,
    }


def parse_text_or_docx_fallback(path: Path) -> dict[str, Any]:
    doc_id = path.name
    paras: list[str] = []
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for p in root.iter():
                    if p.tag.endswith("}p"):
                        t = norm_ws("".join(el.text or "" for el in p.iter() if el.tag.endswith("}t")))
                        if t:
                            paras.append(t)
    else:
        raw = path.read_text(encoding="utf-8", errors="replace")
        paras = [norm_ws(chunk) for chunk in re.split(r"\n\s*\n", raw) if norm_ws(chunk)]

    blocks = []
    for i, ptxt in enumerate(paras, start=1):
        btype = "heading" if HEADING_RE.match(ptxt) and len(ptxt) < 160 else "paragraph"
        blocks.append(
            {
                "block_id": f"P1-B{i:03d}",
                "source_document_id": doc_id,
                "page": 1,
                "column_index": 0,
                "spanning": False,
                "block_type": btype,
                "text": ptxt,
                "extraction_method": "text_fallback",
            }
        )
    return {
        "source_document_id": doc_id,
        "path": str(path),
        "page_count": 1,
        "encrypted": False,
        "layout_types_detected": ["single_column"],
        "blocks": blocks,
        "tables": [],
        "equations": [],
        "headings": [{"block_id": b["block_id"], "page": 1, "level": 1, "text": b["text"]} for b in blocks if b["block_type"] == "heading"],
        "running_chrome": [],
        "unreadable_pages": [],
        "uncertainties": [],
    }


def render_markdown(parsed: dict[str, Any]) -> str:
    lines = [f"# Parsed Document Bundle: `{parsed['case_id']}`\n"]
    for doc in parsed["documents"]:
        lines.append(f"## Document `{doc['source_document_id']}` (Pages: {doc['page_count']}, Layouts: {', '.join(doc['layout_types_detected']) or 'none'})")
        if doc["unreadable_pages"]:
            lines.append(f"- **Unreadable / OCR-required pages**: {doc['unreadable_pages']}")
        for blk in doc["blocks"]:
            lines.append(f"- **[{blk['block_id']} | p.{blk['page']} | col.{blk['column_index']} | {blk['block_type']}]** {blk['text']}")
        if doc["tables"]:
            lines.append("\n### Extracted Tables")
            for tbl in doc["tables"]:
                lines.append(f"**{tbl['table_id']} (p.{tbl['page']}, {tbl['block_id']})**: {tbl['caption']}\n{tbl['markdown']}\n")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect case & parse PDF/document layout deterministically.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/parsed_document.json"))
    parser.add_argument("--md-out", type=Path, default=None)
    parser.add_argument("--run-ocr", action="store_true")
    args = parser.parse_args()

    input_dir = args.case_json.parent if args.case_json else args.input_dir
    case_path = args.case_json or (input_dir / "case.json")
    case_data: dict[str, Any] = {}
    if case_path.exists():
        case_data = json.loads(case_path.read_text(encoding="utf-8"))

    task_md = ""
    if (input_dir / "task.md").exists():
        task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace")

    tools = probe_tools()
    skip_names = {"case.json", "task.md"}
    pdfs = sorted(p for p in input_dir.rglob("*.pdf") if p.is_file())
    other_docs = sorted(
        p for p in input_dir.rglob("*")
        if p.is_file() and p.name not in skip_names and p.suffix.lower() in {".txt", ".md", ".docx"}
    )

    documents: list[dict[str, Any]] = []
    for pdf in pdfs:
        documents.append(parse_pdf_document(pdf, tools, run_ocr=args.run_ocr))
    if not documents:
        for doc_path in other_docs:
            documents.append(parse_text_or_docx_fallback(doc_path))

    uncertainties: list[dict[str, Any]] = []
    for d in documents:
        uncertainties.extend(d.get("uncertainties", []))
    if not documents:
        uncertainties.append(
            {
                "issue_type": "missing_material",
                "page": None,
                "description": f"No PDF or text documents found under {input_dir}.",
                "manual_review_target": str(input_dir),
            }
        )

    payload = {
        "case_id": case_data.get("case_id", "UNKNOWN_CASE"),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_md[:1500],
        "tools_probed": tools,
        "documents": documents,
        "uncertainties": uncertainties,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(payload), encoding="utf-8")

    print(json.dumps({"case_id": payload["case_id"], "doc_count": len(documents), "uncertainties": len(uncertainties)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
