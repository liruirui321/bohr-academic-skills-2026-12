#!/usr/bin/env python3
"""
Multi-backend layout-aware scientific PDF & document parser (V2)
for product-arena-08-3027d350 (Reading 01).

Backends (in priority order, all gracefully optional with pure-stdlib fallback):
  1. PyMuPDF (`fitz`) — font-size heading hierarchy, superscript/subscript span
     flags, ruled/borderless `find_tables()`, embedded image/OCR detection.
  2. `pdfplumber` — word bbox & grid table fallback if PyMuPDF is absent.
  3. `pdftotext -bbox-layout` (poppler) — XHTML word/line bbox layout stream.
  4. `pypdf` / pure-stdlib zlib PDF stream extractor.
  + Non-PDF inputs: `material.json`, JATS/publisher XML, Markdown, TXT.

Auto-discovers `/input`, `/app/input`, `./input`, or cwd; works with or without
`case.json`; runs in <2s for typical papers.
"""

from __future__ import annotations

import argparse
import base64
import html.parser
import json
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    fitz = None

try:
    import pdfplumber  # type: ignore
except ImportError:  # pragma: no cover
    pdfplumber = None

try:
    from pypdf import PdfReader  # type: ignore
except ImportError:  # pragma: no cover
    PdfReader = None

GREEK_MATH_RE = re.compile(r"[α-ωΑ-ΩΔΣΠΩΦΨμ±≤≥≈≠×÷∑∫∂∇→←↔°℃Å]")
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")
NUM_QTY_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"[+-−]?\d+(?:\.\d+)?%?(?:\s*(?:±|\+/-)\s*\d+(?:\.\d+)?%?)?"
    r"(?:\s*[×x]\s*10\^?\{?[+-]?\d+\}?)?"
    r"(?:\s*(?:mg/kg|mg/mL|μg/mL|ug/mL|mmol/L|mol/L|mAh/g|Wh/kg|W/cm\^?2|mA/cm\^?2|mg/g|g/L|ng/mL|pg/mL|kcal/mol|kJ/mol|m/s|%|°C|℃|K|mV|eV|nm|μm|um|mm|cm|mL|mg|kg|M|Hz|kHz|MHz|GPa|MPa|kPa|bar|min|h|s))?"
)
HEADING_RE = re.compile(
    r"^(?:"
    r"(?:abstract|introduction|background|methods?|materials\s+and\s+methods|"
    r"results?(?:\s+and\s+discussion)?|discussion|conclusions?|acknowledg(?:e)?ments?|references|appendix|"
    r"摘要|引言|前言|材料与方法|实验部分|方法|结果(?:与讨论)?|讨论|结论|致谢|参考文献)\b"
    r"|(?:\d+(?:\.\d+){0,3}\.?|[A-Z]\.\d+(?:\.\d+)*\.?|[一二三四五六七八九十]+[、.])\s+\S+"
    r")",
    re.IGNORECASE,
)
FIG_CAPTION_RE = re.compile(r"^(?:Fig(?:ure)?\.?|图)\s*\d+[A-Za-z]?[:.\s]", re.IGNORECASE)
TABLE_CAPTION_RE = re.compile(r"^(?:Table|Tab\.?|表)\s*\d+[A-Za-z]?[:.\s]", re.IGNORECASE)
TABLE_CONT_RE = re.compile(r"(?:Table|Tab\.?|表)\s*(\d+[A-Za-z]?)\s*(?:\(|（)?(?:cont(?:inued)?\.?|续)", re.IGNORECASE)
FOOTNOTE_RE = re.compile(r"^(?:[*†‡§¶#]|\d{1,2}\s+[A-Za-z\u4e00-\u9fff]|Note:|注[:：])")
EQ_NUM_RE = re.compile(r"(?:Eq\.?\s*\(?\d+\)?|\(\d+(?:\.\d+)?\)\s*$|式\s*[（(]\d+[)）])")
PAGE_NUM_ONLY_RE = re.compile(r"^(?:[-–—]?\s*\d+\s*[-–—]?|page\s+\d+(?:\s+of\s+\d+)?|第?\s*\d+\s*页)$", re.I)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def discover_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    if case_json is not None:
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path("input")):
        if cand.is_dir() and any(cand.iterdir()):
            return cand
    return Path(".")


def iter_input_files(input_dir: Path) -> list[Path]:
    """Enumerate input files safely without ever running rglob over cwd or /app."""
    resolved = input_dir.resolve()
    is_dedicated = input_dir.name == "input" or resolved in (Path("/input"), Path("/app/input"))
    if is_dedicated:
        return sorted(p for p in input_dir.rglob("*") if p.is_file())
    files = [p for p in sorted(input_dir.iterdir()) if p.is_file()]
    art = input_dir / "artifacts"
    if art.is_dir():
        files.extend(p for p in sorted(art.rglob("*")) if p.is_file())
    return files


def default_work_dir() -> Path:
    if Path("/app/work").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/work")
    return Path("work")


def probe_tools() -> dict[str, Any]:
    return {
        "python_libs": {
            "pymupdf": fitz is not None,
            "pdfplumber": pdfplumber is not None,
            "pypdf": PdfReader is not None,
        },
        "cli_bins": {
            cmd: shutil.which(cmd)
            for cmd in ("pdfinfo", "pdftotext", "pdftoppm", "tesseract", "mutool")
        },
    }


def run_cmd(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def parse_pdf_info(pdf_path: Path, pdfinfo_bin: str | None) -> dict[str, Any]:
    info: dict[str, Any] = {"page_count": 0, "encrypted": False, "title": "", "raw": {}}
    if fitz is not None:
        try:
            doc = fitz.open(str(pdf_path))
            info["encrypted"] = bool(doc.is_encrypted or doc.needs_pass)
            info["page_count"] = len(doc) if not doc.needs_pass else 0
            meta = doc.metadata or {}
            info["title"] = str(meta.get("title") or "")
            doc.close()
            if info["page_count"] > 0 or info["encrypted"]:
                return info
        except Exception:
            pass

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
            info["encrypted"] = info["raw"].get("Encrypted", "").lower().startswith("yes")
            info["title"] = info["raw"].get("Title", "")
            return info
        if "password" in (err or "").lower() or "encrypted" in (err or "").lower():
            info["encrypted"] = True
            return info

    raw = pdf_path.read_bytes()
    if b"/Encrypt" in raw:
        info["encrypted"] = True
    pages = len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))
    info["page_count"] = max(pages, 1 if b"%PDF" in raw else 0)
    return info


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    out = bytearray()
    i, n = 0, len(raw_bytes)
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
                m = re.match(rb"[0-7]{1,3}", raw_bytes[i + 1 : i + 4])
                if m:
                    out.append(int(m.group(0), 8) & 0xFF)
                    i += 1 + len(m.group(0))
                    continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    if out.startswith(b"\xfe\xff"):
        return bytes(out[2:]).decode("utf-16-be", errors="replace")
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def _decode_pdf_hex(hex_bytes: bytes) -> str:
    cleaned = re.sub(rb"\s+", b"", hex_bytes)
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        raw = bytes.fromhex(cleaned.decode("ascii"))
    except ValueError:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def _decompress_pdf_stream(chunk: bytes) -> bytes:
    stripped = chunk.strip()
    try:
        return zlib.decompress(stripped)
    except zlib.error:
        pass
    if b"~>" in stripped:
        a85_src = stripped[: stripped.index(b"~>")]
        if a85_src.startswith(b"<~"):
            a85_src = a85_src[2:]
        try:
            dec85 = base64.a85decode(a85_src, adobe=False)
            try:
                return zlib.decompress(dec85)
            except zlib.error:
                return dec85
        except (ValueError, Exception):
            pass
    return chunk


def _scan_pdf_literal(st: bytes, start: int) -> tuple[bytes, int]:
    """Scan a PDF literal string starting at '(' with balanced parenthesis depth."""
    n = len(st)
    i = start + 1
    depth = 1
    buf = bytearray()
    while i < n and depth > 0:
        b = st[i]
        if b == 0x5C and i + 1 < n:
            buf.append(b)
            buf.append(st[i + 1])
            i += 2
            continue
        if b == 0x28:  # '('
            depth += 1
            buf.append(b)
        elif b == 0x29:  # ')'
            depth -= 1
            if depth > 0:
                buf.append(b)
        else:
            buf.append(b)
        i += 1
    return bytes(buf), i


def _parse_stream_text_lines(st: bytes, page_h: float = 792.0) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    cur_x, cur_y = 0.0, 0.0
    line_leading = 14.0
    font_size = 10.0
    n = len(st)
    i = 0

    def _emit_line(raw_txt: str) -> None:
        raw_clean = re.sub(r"[ \t]*[\r\n]+[ \t]*", " ", raw_txt).strip()
        txt = norm_ws(raw_clean)
        if txt:
            ymin = max(0.0, page_h - cur_y)
            est_w = max(40.0, len(txt) * font_size * 0.43)
            lines.append({
                "xMin": cur_x,
                "yMin": ymin,
                "xMax": cur_x + est_w,
                "yMax": ymin + max(10.0, font_size * 1.2),
                "text": txt,
                "raw_text": raw_clean,
                "words": [],
                "font_size": round(font_size, 2),
                "is_bold": False,
            })

    num_pair_re = re.compile(rb"\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+(Td|TD)\b")
    tm_re = re.compile(
        rb"\s*[+-]?\d+(?:\.\d+)?\s+[+-]?\d+(?:\.\d+)?\s+[+-]?\d+(?:\.\d+)?\s+[+-]?\d+(?:\.\d+)?\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+Tm\b"
    )
    tl_re = re.compile(rb"\s*([+-]?\d+(?:\.\d+)?)\s+TL\b")
    tf_re = re.compile(rb"\s*/[^\s/<>\[\]()]+?\s+([+-]?\d+(?:\.\d+)?)\s+Tf\b")
    hex_tj_re = re.compile(rb"<([0-9A-Fa-f\s]+)>\s*(?:Tj|')")

    while i < n:
        ch = st[i]
        if ch in (9, 10, 12, 13, 32):
            i += 1
            continue
        if st[i : i + 2] == b"BT" and (i == 0 or st[i - 1] in b" \t\r\n") and (i + 2 == n or st[i + 2] in b" \t\r\n/<(["):
            cur_x, cur_y = 0.0, 0.0
            i += 2
            continue
        if st[i : i + 2] == b"ET" and (i == 0 or st[i - 1] in b" \t\r\n") and (i + 2 == n or st[i + 2] in b" \t\r\n/<(["):
            cur_x, cur_y = 0.0, 0.0
            i += 2
            continue
        if st[i : i + 2] == b"T*" and (i == 0 or st[i - 1] in b" \t\r\n") and (i + 2 == n or st[i + 2] in b" \t\r\n/<(["):
            cur_y -= line_leading
            i += 2
            continue
        if ch == 0x28:  # '('
            lit_bytes, nxt = _scan_pdf_literal(st, i)
            m_op = re.match(rb"\s*(?:Tj|')", st[nxt : nxt + 8])
            if m_op:
                _emit_line(_decode_pdf_literal(lit_bytes))
                i = nxt + m_op.end()
            else:
                i = nxt
            continue
        if ch == 0x5B:  # '[' TJ array
            j = i + 1
            parts: list[str] = []
            while j < n and st[j] != 0x5D:
                if st[j] == 0x28:
                    lit_b, j = _scan_pdf_literal(st, j)
                    parts.append(_decode_pdf_literal(lit_b))
                elif st[j] == 0x3C:
                    hm = re.match(rb"<([0-9A-Fa-f\s]+)>", st[j:])
                    if hm:
                        parts.append(_decode_pdf_hex(hm.group(1)))
                        j += hm.end()
                    else:
                        j += 1
                else:
                    nm = re.match(rb"([+-]?\d+(?:\.\d+)?)", st[j:])
                    if nm:
                        if float(nm.group(1)) <= -160.0:
                            parts.append(" ")
                        j += nm.end()
                    else:
                        j += 1
            if j < n and st[j] == 0x5D:
                j += 1
            m_tj = re.match(rb"\s*TJ\b", st[j : j + 8])
            if m_tj:
                _emit_line("".join(parts))
                i = j + m_tj.end()
            else:
                i = j
            continue
        if ch == 0x3C:
            hm = hex_tj_re.match(st, i)
            if hm:
                _emit_line(_decode_pdf_hex(hm.group(1)))
                i = hm.end()
                continue
        m_tm = tm_re.match(st, i)
        if m_tm:
            cur_x, cur_y = float(m_tm.group(1)), float(m_tm.group(2))
            i = m_tm.end()
            continue
        m_td = num_pair_re.match(st, i)
        if m_td:
            cur_x += float(m_td.group(1))
            cur_y += float(m_td.group(2))
            i = m_td.end()
            continue
        m_tf = tf_re.match(st, i)
        if m_tf:
            sz = abs(float(m_tf.group(1)))
            if sz > 0:
                font_size = sz
            i = m_tf.end()
            continue
        m_tl = tl_re.match(st, i)
        if m_tl:
            line_leading = abs(float(m_tl.group(1))) or 14.0
            i = m_tl.end()
            continue
        i += 1
    return lines


def fallback_stdlib_pdf_pages(pdf_path: Path) -> list[dict[str, Any]]:
    raw = pdf_path.read_bytes()
    obj_streams: dict[int, bytes] = {}
    for m in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", raw, re.DOTALL):
        obj_num = int(m.group(1))
        body = m.group(2)
        sm = re.search(rb"stream\r?\n(.*?)\r?\n?endstream", body, re.DOTALL)
        if sm:
            obj_streams[obj_num] = _decompress_pdf_stream(sm.group(1))

    # Map /Type /Page objects to their /Contents stream(s) when structured
    page_contents: list[tuple[float, float, list[int]]] = []
    for m in re.finditer(rb"\d+\s+\d+\s+obj\b(.*?)endobj", raw, re.DOTALL):
        body = m.group(1)
        if re.search(rb"/Type\s*/Page\b(?!s)", body):
            mb = re.search(rb"/MediaBox\s*\[\s*[+-]?\d+(?:\.\d+)?\s+[+-]?\d+(?:\.\d+)?\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\]", body)
            pw = float(mb.group(1)) if mb else 612.0
            ph = float(mb.group(2)) if mb else 792.0
            cm_arr = re.search(rb"/Contents\s*\[(.*?)\]", body, re.DOTALL)
            cm_one = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", body)
            refs: list[int] = []
            if cm_arr:
                refs = [int(r) for r in re.findall(rb"(\d+)\s+\d+\s+R", cm_arr.group(1))]
            elif cm_one:
                refs = [int(cm_one.group(1))]
            page_contents.append((pw, ph, refs))

    pages: list[dict[str, Any]] = []
    if page_contents:
        for pno, (pw, ph, refs) in enumerate(page_contents, start=1):
            lines: list[dict[str, Any]] = []
            for ref in refs:
                if ref in obj_streams:
                    lines.extend(_parse_stream_text_lines(obj_streams[ref], page_h=ph))
            if lines:
                med_sz = round(statistics.median(l["font_size"] for l in lines), 2)
                pages.append({"page": pno, "width": pw, "height": ph, "lines": lines, "native_tables": [], "image_count": 0, "body_font_size": med_sz, "method": "stdlib_pdf_stream"})
        if pages:
            return pages

    # Fallback: scan all streams in file order
    streams: list[bytes] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", raw, re.DOTALL):
        streams.append(_decompress_pdf_stream(m.group(1)))

    for idx, st in enumerate(streams, start=1):
        lines = _parse_stream_text_lines(st, page_h=792.0)
        if lines:
            med_sz = round(statistics.median(l["font_size"] for l in lines), 2)
            pages.append({"page": idx, "width": 612.0, "height": 792.0, "lines": lines, "native_tables": [], "image_count": 0, "body_font_size": med_sz, "method": "stdlib_pdf_stream"})
    return pages


def extract_with_pymupdf(pdf_path: Path) -> list[dict[str, Any]]:
    """Rich layout + font-size + superscript/subscript + table extractor via PyMuPDF."""
    doc = fitz.open(str(pdf_path))
    if doc.needs_pass:
        doc.close()
        return []
    pages: list[dict[str, Any]] = []
    for pno, page in enumerate(doc, start=1):
        pw = float(page.rect.width or 612.0)
        ph = float(page.rect.height or 792.0)
        pdict = page.get_text("dict")
        lines: list[dict[str, Any]] = []
        span_sizes: list[float] = []

        for blk in pdict.get("blocks", []):
            if blk.get("type", 0) != 0:
                continue
            for ln in blk.get("lines", []):
                spans = ln.get("spans", [])
                if not spans:
                    continue
                # Split a PyMuPDF line into separate horizontal segments if a wide column gutter gap exists
                col_gap_thresh = max(18.0, 0.04 * pw)
                segments: list[list[dict[str, Any]]] = [[spans[0]]]
                for sp in spans[1:]:
                    prev_sp = segments[-1][-1]
                    prev_box = prev_sp.get("bbox") or [0, 0, 0, 0]
                    cur_box = sp.get("bbox") or [0, 0, 0, 0]
                    gap = float(cur_box[0]) - float(prev_box[2])
                    if gap >= col_gap_thresh:
                        segments.append([sp])
                    else:
                        segments[-1].append(sp)

                for seg in segments:
                    pieces: list[str] = []
                    sizes: list[float] = []
                    bold_chars = 0
                    total_chars = 0
                    x0s, y0s, x1s, y1s = [], [], [], []
                    for sp in seg:
                        stxt = sp.get("text", "")
                        if not stxt:
                            continue
                        sb = sp.get("bbox") or ln.get("bbox", [0, 0, 0, 0])
                        if pieces and x1s and (float(sb[0]) - x1s[-1]) >= 8.0:
                            pieces.append("   ")
                        x0s.append(float(sb[0]))
                        y0s.append(float(sb[1]))
                        x1s.append(float(sb[2]))
                        y1s.append(float(sb[3]))
                        sz = float(sp.get("size", 10.0) or 10.0)
                        flags = int(sp.get("flags", 0) or 0)
                        is_super = bool(flags & 1)
                        is_bold = bool(flags & 16) or ("bold" in str(sp.get("font", "")).lower())
                        if stxt.strip():
                            sizes.append(sz)
                            span_sizes.append(sz)
                            total_chars += len(stxt.strip())
                            if is_bold:
                                bold_chars += len(stxt.strip())
                        if is_super and len(stxt.strip()) <= 6 and pieces:
                            pieces.append(f"^{{{stxt.strip()}}}")
                        else:
                            pieces.append(stxt)
                    raw_joined = re.sub(r"[ \t]*[\r\n]+[ \t]*", " ", "".join(pieces)).strip()
                    joined = norm_ws(raw_joined)
                    if not joined or not x0s:
                        continue
                    avg_sz = round(sum(sizes) / len(sizes), 2) if sizes else 10.0
                    lines.append(
                        {
                            "xMin": min(x0s),
                            "yMin": min(y0s),
                            "xMax": max(x1s),
                            "yMax": max(y1s),
                            "text": joined,
                            "raw_text": raw_joined,
                            "words": [],
                            "font_size": avg_sz,
                            "is_bold": (bold_chars / max(1, total_chars)) > 0.6,
                        }
                    )

        native_tables: list[dict[str, Any]] = []
        if hasattr(page, "find_tables"):
            try:
                tf = page.find_tables()
                for ti, tbl in enumerate(getattr(tf, "tables", []) or [], start=1):
                    raw_rows = tbl.extract() or []
                    cleaned_rows: list[list[str]] = []
                    merged_warning = False
                    for r in raw_rows:
                        row_cells = [norm_ws(str(c or "")) for c in r]
                        if any(c == "" for c in row_cells) and any(c != "" for c in row_cells):
                            merged_warning = True
                        if any(row_cells):
                            cleaned_rows.append(row_cells)
                    if len(cleaned_rows) >= 2 and max(len(r) for r in cleaned_rows) >= 2:
                        native_tables.append(
                            {
                                "bbox": [round(float(v), 1) for v in tbl.bbox],
                                "rows": cleaned_rows,
                                "merged_cell_warning": merged_warning,
                                "method": "pymupdf_find_tables",
                            }
                        )
            except Exception:
                pass

        img_count = len(page.get_images(full=False))
        median_sz = statistics.median(span_sizes) if span_sizes else 10.0
        pages.append(
            {
                "page": pno,
                "width": pw,
                "height": ph,
                "lines": lines,
                "native_tables": native_tables,
                "image_count": img_count,
                "body_font_size": round(median_sz, 2),
                "method": "pymupdf",
            }
        )
    doc.close()
    return pages


def parse_bbox_xml(xml_text: str) -> list[dict[str, Any]]:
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
            words = [
                {
                    "xMin": float(w_el.attrib.get("xMin", "0")),
                    "yMin": float(w_el.attrib.get("yMin", "0")),
                    "xMax": float(w_el.attrib.get("xMax", "0")),
                    "yMax": float(w_el.attrib.get("yMax", "0")),
                    "text": (w_el.text or "").strip(),
                }
                for w_el in line_el
                if local(w_el.tag) == "word" and (w_el.text or "").strip()
            ]
            if not words:
                continue
            lines.append(
                {
                    "xMin": min(wd["xMin"] for wd in words),
                    "yMin": min(wd["yMin"] for wd in words),
                    "xMax": max(wd["xMax"] for wd in words),
                    "yMax": max(wd["yMax"] for wd in words),
                    "text": norm_ws(" ".join(wd["text"] for wd in words)),
                    "words": words,
                    "font_size": 10.0,
                    "is_bold": False,
                }
            )
        pages.append({"page": page_num, "width": w, "height": h, "lines": lines, "native_tables": [], "image_count": 0, "method": "pdftotext_bbox"})
    return pages


def detect_column_gutters(lines: list[dict[str, Any]], page_w: float) -> list[float]:
    narrow = [ln for ln in lines if (ln["xMax"] - ln["xMin"]) <= 0.56 * page_w]
    if len(narrow) < 4:
        return []
    bins = 100
    cov = [0] * bins
    for ln in narrow:
        b0 = max(0, min(bins - 1, int((ln["xMin"] / page_w) * bins)))
        b1 = max(0, min(bins - 1, int((ln["xMax"] / page_w) * bins)))
        for b in range(b0, b1 + 1):
            cov[b] += 1

    left_cnt = sum(1 for ln in narrow if ln["xMax"] <= 0.50 * page_w)
    right_cnt = sum(1 for ln in narrow if ln["xMin"] >= 0.50 * page_w)
    if left_cnt >= 2 and right_cnt >= 2:
        best_b = min(range(42, 59), key=lambda b: cov[b])
        if cov[best_b] <= max(1, int(0.15 * len(narrow))):
            return [((best_b + 0.5) / bins) * page_w]

    c1 = sum(1 for ln in narrow if ln["xMax"] <= 0.36 * page_w)
    c2 = sum(1 for ln in narrow if ln["xMin"] >= 0.31 * page_w and ln["xMax"] <= 0.69 * page_w)
    c3 = sum(1 for ln in narrow if ln["xMin"] >= 0.64 * page_w)
    if c1 >= 2 and c2 >= 2 and c3 >= 2:
        g1 = min(range(28, 40), key=lambda b: cov[b])
        g2 = min(range(60, 73), key=lambda b: cov[b])
        return [((g1 + 0.5) / bins) * page_w, ((g2 + 0.5) / bins) * page_w]
    return []


def assign_column(ln: dict[str, Any], gutters: list[float], page_w: float) -> tuple[bool, int]:
    width = ln["xMax"] - ln["xMin"]
    if not gutters:
        return True, 0
    if width > 0.60 * page_w:
        return True, 0
    pad = max(15.0, 0.03 * page_w)
    for g in gutters:
        if ln["xMin"] < g - pad and ln["xMax"] > g + pad and width > 0.35 * page_w:
            return True, 0
    cx = 0.5 * (ln["xMin"] + ln["xMax"])
    for idx, g in enumerate(gutters):
        if cx < g:
            return False, idx
    return False, len(gutters)


def strip_running_chrome(pages_raw: list[dict[str, Any]]) -> dict[int, dict[str, list[dict[str, Any]]]]:
    margin_counts: dict[str, set[int]] = {}
    if len(pages_raw) >= 2:
        for pg in pages_raw:
            ph = pg["height"] or 792.0
            for ln in pg["lines"]:
                if ln["yMin"] < 0.08 * ph or ln["yMax"] > 0.92 * ph:
                    norm_key = re.sub(r"\d+", "#", ln["text"].lower()).strip()
                    if norm_key:
                        margin_counts.setdefault(norm_key, set()).add(pg["page"])

    repeated_chrome = {k for k, ps in margin_counts.items() if len(ps) >= 2}
    single_chrome_re = re.compile(r"(?:©|copyright|preprint|manuscript|page\s+\d+\s+of\s+\d+)", re.I)
    out: dict[int, dict[str, list[dict[str, Any]]]] = {}
    for pg in pages_raw:
        ph = pg["height"] or 792.0
        headers, footers, body = [], [], []
        for ln in pg["lines"]:
            norm_key = re.sub(r"\d+", "#", ln["text"].lower()).strip()
            in_top = ln["yMin"] < 0.08 * ph
            in_bot = ln["yMax"] > 0.92 * ph
            in_edge = ln["yMin"] < 0.06 * ph or ln["yMax"] > 0.94 * ph
            is_single_chrome = in_edge and bool(single_chrome_re.search(ln["text"])) and len(ln["text"]) < 100
            if (in_top or in_bot) and (norm_key in repeated_chrome or PAGE_NUM_ONLY_RE.match(ln["text"]) or is_single_chrome):
                (headers if in_top else footers).append(ln)
            else:
                body.append(ln)
        out[pg["page"]] = {"headers": headers, "footers": footers, "body": body}
    return out


def order_page_lines(body_lines: list[dict[str, Any]], gutters: list[float], page_w: float) -> list[dict[str, Any]]:
    if not body_lines:
        return []
    tagged: list[dict[str, Any]] = []
    for ln in sorted(body_lines, key=lambda l: (round(l["yMin"], 1), round(l["xMin"], 1))):
        is_span, col = assign_column(ln, gutters, page_w)
        tagged.append({**ln, "_is_spanning": is_span, "_col": col})

    bands: list[list[dict[str, Any]]] = []
    cur_band: list[dict[str, Any]] = []
    for ln in tagged:
        if ln["_is_spanning"]:
            if cur_band:
                bands.append(cur_band)
                cur_band = []
            bands.append([ln])
        else:
            cur_band.append(ln)
    if cur_band:
        bands.append(cur_band)

    ordered: list[dict[str, Any]] = []
    for band in bands:
        if len(band) == 1 and band[0]["_is_spanning"]:
            ordered.append(band[0])
        else:
            ordered.extend(sorted(band, key=lambda l: (l["_col"], round(l["yMin"], 1), round(l["xMin"], 1))))
    return ordered


def infer_heading_level(text: str, font_size: float, body_font: float, is_bold: bool) -> int | None:
    if re.match(r"^(?:abstract|introduction|methods?|materials\s+and\s+methods|results?|discussion|conclusions?|references|摘要|引言|方法|结果|讨论|结论|参考文献)\b", text, re.I):
        return 1
    if re.match(r"^\d+\.\d+\.\d+\s+", text):
        return 3
    if re.match(r"^\d+\.\d+\s+", text):
        return 2
    if re.match(r"^(?:\d+|[A-Z]\.\d+|[一二三四五六七八九十]+)[、.\s]+\S+", text):
        return 1
    if body_font > 0 and font_size >= body_font * 1.18 and len(text) < 120:
        return 1 if font_size >= body_font * 1.35 else 2
    if is_bold and len(text) < 80 and not text.endswith((".", "。", ",")):
        return 2
    return None


def group_lines_into_blocks(ordered_lines: list[dict[str, Any]], page_num: int, doc_id: str, body_font: float, page_h: float) -> list[dict[str, Any]]:
    if not ordered_lines:
        return []
    blocks: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []

    def classify_block(lines_grp: list[dict[str, Any]]) -> str:
        joined = norm_ws(" ".join(l["text"] for l in lines_grp))
        avg_sz = sum(l.get("font_size", 10.0) for l in lines_grp) / len(lines_grp)
        any_bold = any(l.get("is_bold", False) for l in lines_grp)
        if FIG_CAPTION_RE.match(joined):
            return "figure_caption"
        if TABLE_CAPTION_RE.match(joined):
            return "table_caption"
        if EQ_NUM_RE.search(joined) and len(joined) < 160:
            return "equation"
        if infer_heading_level(joined, avg_sz, body_font, any_bold) is not None and len(joined) < 140:
            return "heading"
        if lines_grp[0]["yMin"] > 0.80 * page_h and avg_sz < body_font * 0.92 and FOOTNOTE_RE.match(joined):
            return "footnote"
        return "paragraph"

    def flush() -> None:
        if not buf:
            return
        text_parts: list[str] = []
        hyphen_rejoined = False
        for l in buf:
            t = l["text"]
            if text_parts and text_parts[-1].endswith("-") and re.match(r"^[a-z]", t):
                text_parts[-1] = text_parts[-1][:-1] + t
                hyphen_rejoined = True
            else:
                text_parts.append(t)
        joined = norm_ws(" ".join(text_parts))
        if not joined:
            buf.clear()
            return
        btype = classify_block(buf)
        avg_sz = round(sum(l.get("font_size", 10.0) for l in buf) / len(buf), 2)
        h_lvl = infer_heading_level(joined, avg_sz, body_font, any(l.get("is_bold", False) for l in buf)) if btype == "heading" else None
        bid = f"{doc_id}-p{page_num}-b{len(blocks) + 1}"
        blocks.append(
            {
                "block_id": bid,
                "page": page_num,
                "column_index": int(buf[0].get("_col", 0)),
                "is_spanning": bool(buf[0].get("_is_spanning", False)),
                "block_type": btype,
                "heading_level": h_lvl,
                "font_size": avg_sz,
                "bbox": [
                    round(min(l["xMin"] for l in buf), 1),
                    round(min(l["yMin"] for l in buf), 1),
                    round(max(l["xMax"] for l in buf), 1),
                    round(max(l["yMax"] for l in buf), 1),
                ],
                "text": joined,
                "hyphen_rejoined": hyphen_rejoined,
                "has_special_symbols": bool(GREEK_MATH_RE.search(joined)),
                "has_encoding_anomaly": bool(CID_PUA_RE.search(joined)),
            }
        )
        buf.clear()

    for ln in ordered_lines:
        if not buf:
            buf.append(ln)
            continue
        prev = buf[-1]
        same_col = ln["_col"] == prev["_col"] and ln["_is_spanning"] == prev["_is_spanning"]
        y_gap = ln["yMin"] - prev["yMax"]
        prev_h = max(8.0, prev["yMax"] - prev["yMin"])
        starts_structural = bool(
            HEADING_RE.match(ln["text"]) or FIG_CAPTION_RE.match(ln["text"]) or TABLE_CAPTION_RE.match(ln["text"])
            or len(split_row_by_gaps(ln)) >= 2
        )
        prev_is_heading = bool(HEADING_RE.match(prev["text"]) and len(prev["text"]) < 120)
        prev_is_caption = bool((TABLE_CAPTION_RE.match(prev["text"]) or FIG_CAPTION_RE.match(prev["text"])) and len(prev["text"]) < 140)
        if not same_col or y_gap > 1.35 * prev_h or starts_structural or prev_is_heading or prev_is_caption:
            flush()
        buf.append(ln)
    flush()
    return blocks


def format_markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    max_cols = max(len(r) for r in rows)
    norm_rows = [r + [""] * (max_cols - len(r)) for r in rows]
    hdr = "| " + " | ".join(norm_rows[0]) + " |"
    sep = "| " + " | ".join(["---"] * max_cols) + " |"
    body = ["| " + " | ".join(r) + " |" for r in norm_rows[1:]]
    return "\n".join([hdr, sep, *body])


def split_row_by_gaps(ln: dict[str, Any]) -> list[str]:
    words = ln.get("words") or []
    if len(words) >= 2:
        gaps = [words[i + 1]["xMin"] - words[i]["xMax"] for i in range(len(words) - 1)]
        pos_gaps = sorted(g for g in gaps if g > 0)
        med = pos_gaps[len(pos_gaps) // 2] if pos_gaps else 4.0
        thresh = max(12.0, med * 2.4)
        cells: list[str] = [words[0]["text"]]
        for i in range(len(words) - 1):
            if (words[i + 1]["xMin"] - words[i]["xMax"]) >= thresh:
                cells.append(words[i + 1]["text"])
            else:
                cells[-1] = cells[-1] + " " + words[i + 1]["text"]
        return [norm_ws(c) for c in cells]
    return [norm_ws(c) for c in re.split(r"\s{2,}|\t", ln.get("raw_text") or ln["text"]) if norm_ws(c)]


def extract_tables_from_page(page_meta: dict[str, Any], body_lines: list[dict[str, Any]], blocks: list[dict[str, Any]], doc_id: str) -> list[dict[str, Any]]:
    page_num = page_meta["page"]
    tables: list[dict[str, Any]] = []
    tbl_caps = [b for b in blocks if b["block_type"] == "table_caption"]

    # Prefer native PyMuPDF table grids if found
    for idx, nt in enumerate(page_meta.get("native_tables", []), start=1):
        rows = nt["rows"]
        cap = tbl_caps[idx - 1]["text"] if idx - 1 < len(tbl_caps) else ""
        cont_m = TABLE_CONT_RE.search(cap)
        tables.append(
            {
                "table_id": f"{doc_id}-p{page_num}-t{idx}",
                "page": page_num,
                "caption": cap,
                "col_count": max(len(r) for r in rows),
                "rows": rows,
                "markdown": format_markdown_table(rows),
                "merged_cell_warning": bool(nt.get("merged_cell_warning", False)),
                "continues_table_num": cont_m.group(1) if cont_m else None,
                "extraction_method": nt.get("method", "pymupdf_find_tables"),
                "bbox": nt.get("bbox"),
            }
        )
    if tables:
        return tables

    # Heuristic gap-based table reconstruction fallback
    y_sorted = sorted(body_lines, key=lambda l: (round(l["yMin"], 1), round(l["xMin"], 1)))
    by_y: list[list[dict[str, Any]]] = []
    for ln in y_sorted:
        if by_y and abs(ln["yMin"] - by_y[-1][0]["yMin"]) <= 4.0:
            by_y[-1].append(ln)
        else:
            by_y.append([ln])

    candidate_rows: list[list[str]] = []
    for row_lns in by_y:
        row_lns_sorted = sorted(row_lns, key=lambda l: l["xMin"])
        if len(row_lns_sorted) >= 2:
            cells = [norm_ws(l["text"]) for l in row_lns_sorted]
        else:
            cells = split_row_by_gaps(row_lns_sorted[0])
        if len(cells) >= 2:
            candidate_rows.append(cells)
        else:
            if len(candidate_rows) >= 2:
                cap = tbl_caps[len(tables)]["text"] if len(tables) < len(tbl_caps) else ""
                cont_m = TABLE_CONT_RE.search(cap)
                widths = {len(r) for r in candidate_rows}
                tables.append(
                    {
                        "table_id": f"{doc_id}-p{page_num}-t{len(tables) + 1}",
                        "page": page_num,
                        "caption": cap,
                        "col_count": max(widths),
                        "rows": candidate_rows,
                        "markdown": format_markdown_table(candidate_rows),
                        "merged_cell_warning": len(widths) > 1,
                        "continues_table_num": cont_m.group(1) if cont_m else None,
                        "extraction_method": "bbox_gap_grid",
                    }
                )
            candidate_rows = []
    if len(candidate_rows) >= 2:
        cap = tbl_caps[len(tables)]["text"] if len(tables) < len(tbl_caps) else ""
        cont_m = TABLE_CONT_RE.search(cap)
        widths = {len(r) for r in candidate_rows}
        tables.append(
            {
                "table_id": f"{doc_id}-p{page_num}-t{len(tables) + 1}",
                "page": page_num,
                "caption": cap,
                "col_count": max(widths),
                "rows": candidate_rows,
                "markdown": format_markdown_table(candidate_rows),
                "merged_cell_warning": len(widths) > 1,
                "continues_table_num": cont_m.group(1) if cont_m else None,
                "extraction_method": "bbox_gap_grid",
            }
        )
    return tables


def run_ocr_on_page(pdf_path: Path, page_num: int, pdftoppm_bin: str, tesseract_bin: str) -> str:
    with tempfile.TemporaryDirectory() as td:
        prefix = Path(td) / "page"
        rc, _, _ = run_cmd([pdftoppm_bin, "-png", "-r", "200", "-f", str(page_num), "-l", str(page_num), str(pdf_path), str(prefix)], timeout=90)
        if rc != 0:
            return ""
        imgs = sorted(Path(td).glob("page*.png"))
        if not imgs:
            return ""
        rc2, out, _ = run_cmd([tesseract_bin, str(imgs[0]), "stdout"], timeout=90)
        return norm_ws(out) if rc2 == 0 else ""


def parse_single_pdf(pdf_path: Path, tools: dict[str, Any], run_ocr: bool = False) -> dict[str, Any]:
    doc_id = pdf_path.name
    bins = tools["cli_bins"]
    info = parse_pdf_info(pdf_path, bins.get("pdfinfo"))
    doc_rec: dict[str, Any] = {
        "source_document_id": doc_id,
        "file_path": str(pdf_path),
        "page_count": info["page_count"],
        "encrypted": info["encrypted"],
        "title_metadata": info["title"],
        "extraction_backend": "none",
        "layout_types_detected": [],
        "unreadable_pages": [],
        "running_headers_footers": [],
        "blocks": [],
        "headings": [],
        "tables": [],
        "equations": [],
        "captions": [],
        "footnotes": [],
        "uncertainties": [],
    }
    if info["encrypted"]:
        doc_rec["uncertainties"].append(
            {
                "issue_type": "encrypted_pdf",
                "page": None,
                "description": f"{doc_id} is encrypted/password-protected and cannot be text-parsed without decryption.",
                "manual_review_target": doc_id,
            }
        )
        return doc_rec

    pages_raw: list[dict[str, Any]] = []
    empty_pages_meta: list[dict[str, Any]] = []

    def _has_text(pages: list[dict[str, Any]]) -> bool:
        return any(bool(pg.get("lines")) for pg in pages)

    if fitz is not None:
        try:
            cand = extract_with_pymupdf(pdf_path)
            if _has_text(cand):
                pages_raw = cand
                doc_rec["extraction_backend"] = "pymupdf"
            elif cand:
                empty_pages_meta = cand
        except Exception:
            pages_raw = []

    if not pages_raw and pdfplumber is not None:
        try:
            cand = []
            with pdfplumber.open(str(pdf_path)) as pdf:
                for pno, pg in enumerate(pdf.pages, start=1):
                    pw = float(pg.width or 612.0)
                    words = sorted(pg.extract_words() or [], key=lambda w: (round(float(w["top"]), 1), float(w["x0"])))
                    grouped_rows: list[list[dict[str, Any]]] = []
                    for w in words:
                        if grouped_rows and abs(float(w["top"]) - float(grouped_rows[-1][0]["top"])) <= 3.0:
                            grouped_rows[-1].append(w)
                        else:
                            grouped_rows.append([w])
                    lns: list[dict[str, Any]] = []
                    gap_thresh = max(18.0, 0.04 * pw)
                    for row_w in grouped_rows:
                        row_w.sort(key=lambda w: float(w["x0"]))
                        segs: list[list[dict[str, Any]]] = [[row_w[0]]]
                        for w in row_w[1:]:
                            if float(w["x0"]) - float(segs[-1][-1]["x1"]) >= gap_thresh:
                                segs.append([w])
                            else:
                                segs[-1].append(w)
                        for seg in segs:
                            lns.append({
                                "xMin": min(float(w["x0"]) for w in seg),
                                "yMin": min(float(w["top"]) for w in seg),
                                "xMax": max(float(w["x1"]) for w in seg),
                                "yMax": max(float(w["bottom"]) for w in seg),
                                "text": norm_ws(" ".join(w["text"] for w in seg)),
                                "words": [{"xMin": float(w["x0"]), "yMin": float(w["top"]), "xMax": float(w["x1"]), "yMax": float(w["bottom"]), "text": w["text"]} for w in seg],
                                "font_size": 10.0,
                                "is_bold": False,
                            })
                    cand.append({"page": pno, "width": pw, "height": float(pg.height), "lines": lns, "native_tables": [], "image_count": len(pg.images or []), "method": "pdfplumber"})
            if _has_text(cand):
                pages_raw = cand
                doc_rec["extraction_backend"] = "pdfplumber"
            elif cand and not empty_pages_meta:
                empty_pages_meta = cand
        except Exception:
            pages_raw = []

    if not pages_raw and bins.get("pdftotext"):
        rc, xml_out, _ = run_cmd([bins["pdftotext"], "-bbox-layout", str(pdf_path), "-"])
        if rc == 0 and "<page" in xml_out:
            cand = parse_bbox_xml(xml_out)
            if _has_text(cand):
                pages_raw = cand
                doc_rec["extraction_backend"] = "pdftotext_bbox"

    # Prefer stdlib_pdf_stream (which keeps real X/Y coords for 2-col & chrome isolation) before pypdf flat text
    if not pages_raw:
        cand = fallback_stdlib_pdf_pages(pdf_path)
        if _has_text(cand):
            pages_raw = cand
            doc_rec["extraction_backend"] = "stdlib_pdf_stream"

    if not pages_raw and PdfReader is not None:
        try:
            reader = PdfReader(str(pdf_path))
            cand = []
            for pno, pg in enumerate(reader.pages, start=1):
                txt = pg.extract_text() or ""
                raw_lns = [ln.rstrip() for ln in txt.splitlines() if norm_ws(ln)]
                lns = []
                for i, raw_ln in enumerate(raw_lns):
                    clean_ln = norm_ws(raw_ln)
                    is_footer = bool(PAGE_NUM_ONLY_RE.match(clean_ln)) and (i <= 1 or i >= len(raw_lns) - 2)
                    y_val = 760.0 if is_footer and i >= len(raw_lns) - 2 else (20.0 if is_footer else 70.0 + i * 14.0)
                    lns.append({"xMin": 50.0, "yMin": y_val, "xMax": 540.0, "yMax": y_val + 12.0, "text": clean_ln, "raw_text": raw_ln, "words": [], "font_size": 10.0, "is_bold": False})
                cand.append({"page": pno, "width": 612.0, "height": 792.0, "lines": lns, "native_tables": [], "image_count": 0, "method": "pypdf"})
            if _has_text(cand):
                pages_raw = cand
                doc_rec["extraction_backend"] = "pypdf"
        except Exception:
            pages_raw = []

    if not pages_raw and empty_pages_meta:
        pages_raw = empty_pages_meta

    if not pages_raw and info["page_count"] > 0:
        pages_raw = [{"page": p, "width": 612.0, "height": 792.0, "lines": [], "native_tables": [], "image_count": 1, "method": "none"} for p in range(1, info["page_count"] + 1)]

    doc_rec["page_count"] = max(doc_rec["page_count"], len(pages_raw))
    chrome_map = strip_running_chrome(pages_raw)
    layout_set: set[str] = set()
    all_blocks: list[dict[str, Any]] = []

    for pg in pages_raw:
        pno = pg["page"]
        pw, ph = pg["width"] or 612.0, pg["height"] or 792.0
        body_font = float(pg.get("body_font_size", 10.0) or 10.0)
        cm = chrome_map[pno]
        for h in cm["headers"]:
            doc_rec["running_headers_footers"].append({"page": pno, "kind": "running_header", "text": h["text"]})
        for f in cm["footers"]:
            doc_rec["running_headers_footers"].append({"page": pno, "kind": "running_footer", "text": f["text"]})

        body_lines = cm["body"]
        non_ws_chars = sum(len(re.sub(r"\s+", "", ln["text"])) for ln in body_lines)
        if non_ws_chars < 30:
            ocr_txt = ""
            if run_ocr and bins.get("pdftoppm") and bins.get("tesseract"):
                ocr_txt = run_ocr_on_page(pdf_path, pno, bins["pdftoppm"], bins["tesseract"])
            if ocr_txt:
                bid = f"{doc_id}-p{pno}-ocr1"
                all_blocks.append({"block_id": bid, "page": pno, "column_index": 0, "is_spanning": True, "block_type": "ocr_paragraph", "heading_level": None, "text": ocr_txt, "extraction_method": "ocr"})
                layout_set.add("scanned_ocr")
            else:
                doc_rec["unreadable_pages"].append(pno)
                layout_set.add("scanned_or_image_only")
                doc_rec["uncertainties"].append(
                    {
                        "issue_type": "ocr_required",
                        "page": pno,
                        "description": f"Page {pno} has insufficient text layer ({non_ws_chars} non-ws chars, images={pg.get('image_count', 0)}); OCR or image inspection required.",
                        "manual_review_target": f"{doc_id}#page={pno}",
                    }
                )
            continue

        gutters = detect_column_gutters(body_lines, pw)
        if len(gutters) == 2:
            layout_set.add("three_column")
        elif len(gutters) == 1:
            layout_set.add("two_column")
        else:
            layout_set.add("single_column")

        ordered = order_page_lines(body_lines, gutters, pw)
        blocks = group_lines_into_blocks(ordered, pno, doc_id, body_font, ph)
        all_blocks.extend(blocks)

        page_tables = extract_tables_from_page(pg, body_lines, blocks, doc_id)
        doc_rec["tables"].extend(page_tables)

        # Flag image-only table if a table caption exists on a page with images but 0 extracted tables
        if not page_tables and pg.get("image_count", 0) > 0:
            for b in blocks:
                if b["block_type"] == "table_caption":
                    doc_rec["uncertainties"].append(
                        {
                            "issue_type": "image_only_table",
                            "page": pno,
                            "description": f"Table caption '{b['text'][:80]}' on page {pno} has embedded image(s) and no machine-extractable table rows.",
                            "manual_review_target": f"{doc_id}#page={pno}",
                        }
                    )

    # Cross-block / cross-page continuations & structural index
    prev_prose: dict[str, Any] | None = None
    for b in all_blocks:
        if b.get("has_encoding_anomaly"):
            doc_rec["uncertainties"].append(
                {
                    "issue_type": "symbol_encoding_uncertainty",
                    "page": b["page"],
                    "description": f"CID/PUA/replacement glyph detected in {b['block_id']}: {b['text'][:100]}",
                    "manual_review_target": b["block_id"],
                }
            )
        if b["block_type"] == "heading":
            doc_rec["headings"].append({"block_id": b["block_id"], "page": b["page"], "level": b.get("heading_level") or 1, "text": b["text"]})
        elif b["block_type"] == "equation":
            doc_rec["equations"].append({"equation_id": f"{b['block_id']}-eq", "page": b["page"], "block_id": b["block_id"], "text": b["text"]})
        elif b["block_type"] in ("figure_caption", "table_caption"):
            doc_rec["captions"].append({"block_id": b["block_id"], "page": b["page"], "kind": b["block_type"], "text": b["text"]})
        elif b["block_type"] == "footnote":
            doc_rec["footnotes"].append({"block_id": b["block_id"], "page": b["page"], "text": b["text"]})
        elif b["block_type"] == "paragraph":
            if prev_prose and not re.search(r"[.。?!:]$", prev_prose["text"]) and re.match(r"^[a-z]", b["text"]):
                b["continues_from_block"] = prev_prose["block_id"]
                if b["page"] != prev_prose["page"]:
                    doc_rec["uncertainties"].append(
                        {
                            "issue_type": "cross_page_break",
                            "page": b["page"],
                            "description": f"Sentence continues from page {prev_prose['page']} ({prev_prose['block_id']}) to page {b['page']} ({b['block_id']}).",
                            "manual_review_target": b["block_id"],
                        }
                    )
            prev_prose = b

    # Link cross-page continued tables and collect numerical quantities
    first_table_by_num: dict[str, str] = {}
    for tbl in doc_rec["tables"]:
        cap = tbl.get("caption") or ""
        m_num = TABLE_CAPTION_RE.match(cap)
        tnum = tbl.get("continues_table_num")
        if tnum and tnum in first_table_by_num:
            tbl["continues_from_table_id"] = first_table_by_num[tnum]
        elif m_num:
            num_m = re.search(r"\d+[A-Za-z]?", m_num.group(0))
            if num_m:
                first_table_by_num.setdefault(num_m.group(0), tbl["table_id"])

    num_samples: list[dict[str, Any]] = []
    seen_num: set[tuple[str, str]] = set()
    for b in all_blocks:
        for m in NUM_QTY_RE.finditer(b["text"]):
            val = norm_ws(m.group(0))
            if len(val) >= 2 and (b["block_id"], val) not in seen_num:
                seen_num.add((b["block_id"], val))
                num_samples.append({"value": val, "page": b["page"], "block_id": b["block_id"]})
    doc_rec["blocks"] = all_blocks
    doc_rec["numerical_quantities"] = num_samples[:120]
    doc_rec["layout_types_detected"] = sorted(layout_set)
    return doc_rec


class _SimpleHTMLDocParser(html.parser.HTMLParser):
    """Stdlib HTML structural extractor preserving headings, paragraphs, captions, and tables."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[dict[str, Any]] = []
        self._tag_stack: list[str] = []
        self._buf: list[str] = []
        self._in_table = False
        self._cur_rows: list[list[str]] = []
        self._cur_row: list[str] = []
        self._in_cell = False
        self._cell_colspan = 1
        self._has_span = False
        self._cell_buf: list[str] = []
        self._table_caption = ""
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        self._tag_stack.append(t)
        if t in ("script", "style"):
            self._skip += 1
            return
        if t == "table":
            self._in_table = True
            self._cur_rows = []
            self._table_caption = ""
            self._has_span = False
        elif t == "tr" and self._in_table:
            self._cur_row = []
        elif t in ("td", "th") and self._in_table:
            self._in_cell = True
            self._cell_buf = []
            amap = dict(attrs)
            try:
                self._cell_colspan = max(1, int(amap.get("colspan") or 1))
            except ValueError:
                self._cell_colspan = 1
            try:
                rowspan = max(1, int(amap.get("rowspan") or 1))
            except ValueError:
                rowspan = 1
            if self._cell_colspan > 1 or rowspan > 1:
                self._has_span = True
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "figcaption", "caption", "li"):
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._skip > 0:
            return
        if self._in_cell:
            self._cell_buf.append(data)
        else:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._tag_stack and self._tag_stack[-1] == t:
            self._tag_stack.pop()
        if t in ("script", "style"):
            self._skip = max(0, self._skip - 1)
            return
        if t in ("td", "th") and self._in_table and self._in_cell:
            cell = norm_ws("".join(self._cell_buf))
            self._cur_row.append(cell)
            for _ in range(self._cell_colspan - 1):
                self._cur_row.append("")
            self._in_cell = False
            self._cell_buf = []
        elif t == "tr" and self._in_table:
            if any(self._cur_row):
                self._cur_rows.append(self._cur_row)
            self._cur_row = []
        elif t == "caption" and self._in_table:
            self._table_caption = norm_ws("".join(self._buf))
            self._buf = []
        elif t == "table" and self._in_table:
            if self._cur_rows:
                self.elements.append({"kind": "table", "caption": self._table_caption, "rows": self._cur_rows, "has_span": self._has_span})
            self._in_table = False
            self._cur_rows = []
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6") and not self._in_table:
            txt = norm_ws("".join(self._buf))
            if txt:
                self.elements.append({"kind": "heading", "level": int(t[1]), "text": txt})
            self._buf = []
        elif t in ("p", "figcaption", "li") and not self._in_table:
            txt = norm_ws("".join(self._buf))
            if txt:
                kind = "figure_caption" if t == "figcaption" else "paragraph"
                self.elements.append({"kind": kind, "text": txt})
            self._buf = []


def _finalize_non_pdf(path: Path, blocks: list[dict[str, Any]], tables: list[dict[str, Any]], layout: str) -> dict[str, Any] | None:
    if not blocks and not tables:
        return None
    headings, equations, captions, footnotes, nums = [], [], [], [], []
    seen_num: set[tuple[str, str]] = set()
    for b in blocks:
        btype = b["block_type"]
        if btype == "heading":
            headings.append({"block_id": b["block_id"], "page": 1, "level": b.get("heading_level") or 1, "text": b["text"]})
        elif btype == "equation":
            equations.append({"equation_id": f"{b['block_id']}-eq", "page": 1, "block_id": b["block_id"], "text": b["text"]})
        elif btype in ("figure_caption", "table_caption"):
            captions.append({"block_id": b["block_id"], "page": 1, "kind": btype, "text": b["text"]})
        elif btype == "footnote":
            footnotes.append({"block_id": b["block_id"], "page": 1, "text": b["text"]})
        for m in NUM_QTY_RE.finditer(b["text"]):
            val = norm_ws(m.group(0))
            if len(val) >= 2 and (b["block_id"], val) not in seen_num:
                seen_num.add((b["block_id"], val))
                nums.append({"value": val, "page": 1, "block_id": b["block_id"]})
    for tbl in tables:
        tid = tbl.get("table_id", f"{path.name}-t")
        for cell in [tbl.get("caption", ""), *(str(c) for r in tbl.get("rows", []) for c in r)]:
            for m in NUM_QTY_RE.finditer(cell):
                val = norm_ws(m.group(0))
                if len(val) >= 2 and (tid, val) not in seen_num:
                    seen_num.add((tid, val))
                    nums.append({"value": val, "page": 1, "block_id": tid})
    return {
        "source_document_id": path.name,
        "file_path": str(path),
        "page_count": 1,
        "encrypted": False,
        "extraction_backend": f"text_{path.suffix.lower().lstrip('.')}",
        "layout_types_detected": [layout],
        "unreadable_pages": [],
        "running_headers_footers": [],
        "blocks": blocks,
        "headings": headings,
        "tables": tables,
        "equations": equations,
        "captions": captions,
        "footnotes": footnotes,
        "numerical_quantities": nums[:120],
        "uncertainties": [],
    }


def parse_non_pdf_file(path: Path) -> dict[str, Any] | None:
    suf = path.suffix.lower()
    blocks: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []

    def add_blk(btype: str, text: str, level: int | None = None, bid: str | None = None) -> None:
        t = norm_ws(text)
        if not t:
            return
        blocks.append({
            "block_id": bid or f"{path.name}-b{len(blocks) + 1}",
            "page": 1,
            "column_index": 0,
            "block_type": btype,
            "heading_level": level,
            "text": t,
            "has_special_symbols": bool(GREEK_MATH_RE.search(t)),
            "has_encoding_anomaly": bool(CID_PUA_RE.search(t)),
        })

    if suf in (".md", ".txt"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        for chunk in re.split(r"\n\s*\n", raw):
            lines = [ln.rstrip() for ln in chunk.splitlines() if ln.strip()]
            if not lines:
                continue
            if len(lines) >= 2 and all("|" in ln for ln in lines[:2]):
                rows = []
                for idx_r, ln in enumerate(lines):
                    if idx_r == 1 and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", ln):
                        continue
                    cells = [norm_ws(c) for c in ln.strip().strip("|").split("|")]
                    if any(cells):
                        rows.append(cells)
                if rows:
                    tables.append({
                        "table_id": f"{path.name}-t{len(tables) + 1}",
                        "page": 1,
                        "caption": "",
                        "col_count": max(len(r) for r in rows),
                        "rows": rows,
                        "markdown": format_markdown_table(rows),
                        "merged_cell_warning": len({len(r) for r in rows}) > 1,
                    })
                    continue
            t = norm_ws(" ".join(lines))
            if lines[0].lstrip().startswith("#"):
                lvl = len(lines[0].lstrip()) - len(lines[0].lstrip().lstrip("#"))
                add_blk("heading", t.lstrip("#").strip(), level=min(6, max(1, lvl)))
            elif FIG_CAPTION_RE.match(t):
                add_blk("figure_caption", t)
            elif TABLE_CAPTION_RE.match(t):
                add_blk("table_caption", t)
            elif EQ_NUM_RE.search(t) or (t.startswith("$$") and t.endswith("$$")):
                add_blk("equation", t)
            elif FOOTNOTE_RE.match(t) or t.startswith("[^"):
                add_blk("footnote", t)
            else:
                lvl = infer_heading_level(t, 10.0, 10.0, False)
                add_blk("heading" if (lvl is not None and len(t) < 120) else "paragraph", t, level=lvl if lvl is not None and len(t) < 120 else None)
        return _finalize_non_pdf(path, blocks, tables, "markdown_stream")

    if suf in (".html", ".htm"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        hp = _SimpleHTMLDocParser()
        hp.feed(raw)
        hp.close()
        for el in hp.elements:
            if el["kind"] == "table":
                rows = el["rows"]
                tables.append({
                    "table_id": f"{path.name}-t{len(tables) + 1}",
                    "page": 1,
                    "caption": el.get("caption", ""),
                    "col_count": max(len(r) for r in rows),
                    "rows": rows,
                    "markdown": format_markdown_table(rows),
                    "merged_cell_warning": bool(el.get("has_span")) or len({len(r) for r in rows}) > 1,
                })
            elif el["kind"] == "heading":
                add_blk("heading", el["text"], level=el.get("level", 1))
            elif el["kind"] == "figure_caption":
                add_blk("figure_caption", el["text"])
            else:
                t = el["text"]
                btype = "table_caption" if TABLE_CAPTION_RE.match(t) else ("equation" if EQ_NUM_RE.search(t) else "paragraph")
                add_blk(btype, t)
        return _finalize_non_pdf(path, blocks, tables, "html_dom")

    if suf == ".xml":
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return None
        for elem in root.iter():
            tag = elem.tag.split("}", 1)[-1].lower()
            if tag in ("article-title", "title"):
                add_blk("heading", "".join(elem.itertext()), level=1)
            elif tag == "p":
                add_blk("paragraph", "".join(elem.itertext()))
            elif tag in ("disp-formula", "formula"):
                add_blk("equation", "".join(elem.itertext()))
            elif tag == "caption":
                add_blk("figure_caption", "".join(elem.itertext()))
            elif tag == "fn":
                add_blk("footnote", "".join(elem.itertext()))
            elif tag == "table":
                rows = []
                for tr in elem.iter():
                    if tr.tag.split("}", 1)[-1].lower() == "tr":
                        rcells = [norm_ws("".join(c.itertext())) for c in tr if c.tag.split("}", 1)[-1].lower() in ("td", "th")]
                        if any(rcells):
                            rows.append(rcells)
                if rows:
                    tables.append({
                        "table_id": f"{path.name}-t{len(tables) + 1}",
                        "page": 1,
                        "caption": "",
                        "col_count": max(len(r) for r in rows),
                        "rows": rows,
                        "markdown": format_markdown_table(rows),
                        "merged_cell_warning": len({len(r) for r in rows}) > 1,
                    })
        return _finalize_non_pdf(path, blocks, tables, "xml_dom")

    if suf == ".tex":
        def _norm_tex(s: str) -> str:
            s = s.replace(r"\%", "%").replace(r"\pm", "±")
            s = re.sub(r"\\text\{([^{}]*)\}", r"\1", s)
            s = s.replace("$", "")
            return norm_ws(s)

        raw = path.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"\\(title|section|subsection|subsubsection)\*?\{([^{}]+)\}|\\begin\{(equation|align)\*?\}(.*?)\\end\{\3\*?\}|\\begin\{tabular\}\{[^}]*\}(.*?)\\end\{tabular\}|\\caption\{([^{}]+)\}", raw, re.DOTALL):
            if m.group(1):
                lvl_map = {"title": 1, "section": 1, "subsection": 2, "subsubsection": 3}
                add_blk("heading", _norm_tex(m.group(2)), level=lvl_map[m.group(1)])
            elif m.group(4):
                add_blk("equation", _norm_tex(m.group(4)))
            elif m.group(5):
                rows = []
                for rline in re.split(r"\\\\", m.group(5)):
                    cleaned = re.sub(r"\\(?:hline|toprule|midrule|bottomrule)\b", "", rline)
                    cells = [_norm_tex(c) for c in cleaned.split("&")]
                    if any(cells):
                        rows.append(cells)
                if rows:
                    tables.append({
                        "table_id": f"{path.name}-t{len(tables) + 1}",
                        "page": 1,
                        "caption": "",
                        "col_count": max(len(r) for r in rows),
                        "rows": rows,
                        "markdown": format_markdown_table(rows),
                        "merged_cell_warning": len({len(r) for r in rows}) > 1,
                    })
            elif m.group(6):
                cap_txt = _norm_tex(m.group(6))
                btype = "table_caption" if TABLE_CAPTION_RE.match(cap_txt) else "figure_caption"
                add_blk(btype, cap_txt)
                if btype == "table_caption" and tables and not tables[-1].get("caption"):
                    tables[-1]["caption"] = cap_txt
                    cont_m = TABLE_CONT_RE.search(cap_txt)
                    if cont_m:
                        tables[-1]["continues_table_num"] = cont_m.group(1)
        # Also extract plain paragraphs between structured environments without duplicating headings/captions
        body_clean = re.sub(r"\\begin\{tabular\}.*?\\end\{tabular\}", "\n\n", raw, flags=re.DOTALL)
        body_clean = re.sub(r"\\begin\{(equation|align)\*?\}.*?\\end\{\1\*?\}", "\n\n", body_clean, flags=re.DOTALL)
        body_clean = re.sub(r"\\(?:title|section|subsection|subsubsection|caption)\*?\{[^{}]+\}", "\n\n", body_clean)
        for chunk in re.split(r"\n\s*\n", body_clean):
            t_pre = re.sub(r"\\text\{([^{}]*)\}", r"\1", chunk.replace(r"\%", "%").replace(r"\pm", "±"))
            t = norm_ws(re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", t_pre).replace("{", "").replace("}", "").replace("$", ""))
            if len(t) > 15 and not t.startswith("%"):
                add_blk("paragraph", t)
        return _finalize_non_pdf(path, blocks, tables, "latex_source")

    if suf == ".json" and path.name != "case.json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        paras = data.get("paragraphs") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        for idx, p in enumerate(paras or [], start=1):
            if isinstance(p, dict):
                t = norm_ws(str(p.get("text") or p.get("content") or ""))
                pid = str(p.get("paragraph_id") or p.get("id") or f"{path.name}-b{idx}")
            else:
                t = norm_ws(str(p))
                pid = f"{path.name}-b{idx}"
            if t:
                add_blk("paragraph", t, bid=pid)
        return _finalize_non_pdf(path, blocks, tables, "json_stream")

    return None


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        f"# Parsed Scientific Document Inventory (`case_id={payload.get('case_id', '')}`)",
        "",
        f"- **Input Dir**: `{payload.get('input_dir')}`",
        f"- **Documents**: {len(payload.get('documents', []))}",
        "",
    ]
    for doc in payload.get("documents", []):
        lines.append(f"## Document: `{doc['source_document_id']}` (backend={doc.get('extraction_backend')}, pages={doc['page_count']}, layouts={doc['layout_types_detected']})")
        if doc["unreadable_pages"]:
            lines.append(f"- **Unreadable / OCR-required pages**: {doc['unreadable_pages']}")
        for b in doc["blocks"][:100]:
            prefix = f"[p.{b['page']} | col {b['column_index']} | {b['block_id']} | {b['block_type']}]"
            lines.append(f"- {prefix} {b['text']}")
        for tbl in doc["tables"]:
            lines.append(f"\n### {tbl['table_id']} (Page {tbl['page']})\n")
            if tbl.get("caption"):
                lines.append(f"*{tbl['caption']}*\n")
            lines.append(tbl["markdown"])
        lines.append("")
    return "\n".join(lines)


def inspect_and_parse(input_dir: Path, run_ocr: bool = False) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""
    tools = probe_tools()

    documents: list[dict[str, Any]] = []
    for p in iter_input_files(input_dir):
        if p.suffix.lower() == ".pdf":
            documents.append(parse_single_pdf(p, tools, run_ocr=run_ocr))
        elif p.name not in ("case.json", "task.md") and p.suffix.lower() in (".json", ".md", ".txt", ".html", ".htm", ".xml", ".tex"):
            non_pdf = parse_non_pdf_file(p)
            if non_pdf:
                documents.append(non_pdf)

    all_unc = [u for d in documents for u in d.get("uncertainties", [])]
    has_blocking = any(
        d.get("encrypted") or d.get("unreadable_pages")
        or any(u.get("issue_type") in ("encrypted_pdf", "ocr_required", "image_only_table", "symbol_encoding_uncertainty") for u in d.get("uncertainties", []))
        for d in documents
    )
    if not documents or all(d.get("encrypted") or (d.get("page_count", 0) > 0 and len(d.get("unreadable_pages", [])) >= d.get("page_count", 0) and not d.get("blocks")) for d in documents):
        status = "unreadable"
    elif has_blocking:
        status = "partial"
    else:
        status = "success"

    return {
        "case_id": case_data.get("case_id", ""),
        "status": status,
        "input_dir": str(input_dir),
        "has_case_json": case_path.exists(),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1500],
        "tools": tools,
        "documents": documents,
        "uncertainties": all_unc,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-backend layout-aware PDF & document parser (V2).")
    parser.add_argument("--input-dir", type=Path, default=None, help="Input directory (auto-discovered if omitted)")
    parser.add_argument("--case-json", type=Path, default=None, help="Optional case.json path (derives input_dir if --input-dir omitted)")
    parser.add_argument("--out", type=Path, default=None, help="Output JSON path (default: <work>/parsed_document.json)")
    parser.add_argument("--md-out", type=Path, default=None, help="Optional Markdown reading-order summary")
    parser.add_argument("--run-ocr", action="store_true", help="Run OCR on unreadable pages when pdftoppm+tesseract exist")
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    wdir = default_work_dir()
    out_path = args.out or (wdir / "parsed_document.json")
    md_path = args.md_out or (wdir / "parsed_document.md")

    payload = inspect_and_parse(in_dir, run_ocr=args.run_ocr)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown(payload), encoding="utf-8")

    summary = {
        "case_id": payload["case_id"],
        "input_dir": str(in_dir),
        "out": str(out_path),
        "documents": len(payload["documents"]),
        "backends": [d.get("extraction_backend") for d in payload["documents"]],
        "blocks": sum(len(d["blocks"]) for d in payload["documents"]),
        "tables": sum(len(d["tables"]) for d in payload["documents"]),
        "unreadable_pages": {d["source_document_id"]: d["unreadable_pages"] for d in payload["documents"] if d["unreadable_pages"]},
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
