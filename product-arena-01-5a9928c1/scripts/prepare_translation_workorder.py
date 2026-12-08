#!/usr/bin/env python3
"""
Multi-format literature translation workorder builder (V2)
for product-arena-01-5a9928c1 (Reading 03).

Auto-discovers /input, /app/input, ./input, or cwd (works with or without case.json).
Supports PDF (PyMuPDF -> pdftotext -bbox-layout -> pypdf -> stdlib), DOCX,
JATS/publisher XML, structured JSON (material.json / segments / paragraphs / sections),
Markdown, and TXT; extracts glossaries, candidate acronyms, and protected tokens.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    fitz = None

try:
    from pypdf import PdfReader  # type: ignore
except ImportError:  # pragma: no cover
    PdfReader = None

HEADING_RE = re.compile(
    r"^(?:(?:abstract|introduction|background|methods?|materials\s+and\s+methods|results?(?:\s+and\s+discussion)?|discussion|conclusions?|references|摘要|引言|方法|结果|讨论|结论|参考文献)\b"
    r"|(?:\d+(?:\.\d+){0,3}\.?|[A-Z]\.\d+\.?|[一二三四五六七八九十]+[、.])\s+\S+)",
    re.IGNORECASE,
)
CAPTION_RE = re.compile(r"^(?:Fig(?:ure)?\.?|Table|Tab\.?|图|表)\s*\d+[A-Za-z]?[:.\s]", re.IGNORECASE)
CITATION_RE = re.compile(
    r"\\cite(?:p|t|author)?(?:\[[^\]]*\])?\{[^}]+\}"
    r"|\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]"
    r"|\([A-Z][A-Za-z-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z-]+|and\s+[A-Z][A-Za-z-]+))?,\s*\d{4}[a-z]?\)"
    r"|[A-Z][A-Za-z-]+\s+et\s+al\.\s*\(\d{4}[a-z]?\)"
)
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq\.?)\s*\(?S?\d+[A-Za-z]?\)?|(?:图|表|式)\s*[（(]?S?\d+[A-Za-z]?[)）]?", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)%?")
UNIT_RE = re.compile(r"\b(?:F/g|mAh/g|S/cm|S·cm⁻¹|mg/g|mg·L⁻¹|mg/L|μm|µm|nm|mm|cm|mV|kV|kPa|MPa|GPa|wt%|vol%|rpm|Hz|kHz|MHz|mol/L|mmol|μmol|h|min|s|K)\b|°C|℃")
PLUS_MINUS_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:±|\+/-)\s*\d+(?:\.\d+)?")
PVAL_RE = re.compile(r"\b[Pp]\s*[=<>≤≥]\s*0?\.\d+(?:[eE][+-]?\d+)?\b")
CHEM_FORMULA_RE = re.compile(r"\b(?:[A-Z][a-z]?(?:\d+|[₀-₉]+)){2,}\b|\b(?:CO2|CO₂|H2O|H₂O|O2|O₂|N2|N₂|CH4|NH3|SO2|NO2)\b")
INLINE_EQ_RE = re.compile(r"\$[^$]+\$|\(\d+(?:\.\d+)?\)\s*$")
EN_NEG_RE = re.compile(
    r"\b(?:not(?:\s+statistically\s+significant)?|never|no\s+(?:statistically\s+)?significant|without|neither|nor|"
    r"fails?\s+to|failed\s+to|unable\s+to|non-significant|non-randomized|non-blinded|"
    r"absence\s+of|lack\s+of|insufficient|cannot|did\s+not|does\s+not|only\s+if|unless|except\s+when)\b",
    re.IGNORECASE,
)
EN_HEDGE_RE = re.compile(
    r"\b(?:preliminary|tentative|exploratory|may|might|could|suggests?|appears?\s+to|potentially|correlational)\b",
    re.IGNORECASE,
)
ZH_NEG_RE = re.compile(r"(?:未见|未出现|没有|并不|并非|不能|未能|不显著|无显著|非随机|未达显著|仅当|除非|除了)")
ZH_HEDGE_RE = re.compile(r"(?:初步|暂定|探索性|可能|提示|倾向于|相关性)")
ACRONYM_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\s/-]{3,50})\s*\(([A-Z][A-Z0-9-]{1,12})\)")
TERM_STOPWORDS = {
    "with", "from", "that", "this", "these", "those", "were", "been", "have", "has",
    "showed", "exhibited", "remained", "compared", "between", "among", "under", "into",
    "onto", "about", "after", "before", "during", "without", "within", "through",
    "across", "while", "whereas", "achieved", "reached", "reported", "using", "based",
    "study", "results", "abstract", "also", "more", "higher", "lower", "both", "each",
    "such", "than", "when", "where", "which", "there", "their", "could", "would",
    "should", "only", "other", "very", "most", "effect", "differences", "difference",
}
TERM_PHRASE_RE = re.compile(
    r"\b([a-z][a-z0-9]+(?:-[a-z0-9]+)+|"
    r"[a-z]{3,}(?:-[a-z]+)?\s+(?:[a-z]{3,}(?:-[a-z]+)?))\b",
    re.I,
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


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
    """Enumerate input files safely without running rglob over cwd or /app."""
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


def run_cmd(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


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
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def extract_pdf_pages_ordered(pdf_path: Path) -> tuple[list[dict[str, Any]], list[int]]:
    pages_lines: list[dict[str, Any]] = []

    if fitz is not None:
        try:
            doc = fitz.open(str(pdf_path))
            if not doc.needs_pass:
                for pno, page in enumerate(doc, start=1):
                    pw, ph = float(page.rect.width or 612.0), float(page.rect.height or 792.0)
                    lns: list[dict[str, Any]] = []
                    for blk in page.get_text("dict").get("blocks", []):
                        if blk.get("type", 0) != 0:
                            continue
                        for ln in blk.get("lines", []):
                            txt = norm_ws("".join(sp.get("text", "") for sp in ln.get("spans", [])))
                            if not txt:
                                continue
                            bb = ln.get("bbox", [0, 0, 0, 0])
                            lns.append({"xMin": float(bb[0]), "yMin": float(bb[1]), "xMax": float(bb[2]), "yMax": float(bb[3]), "text": txt})
                    pages_lines.append({"page": pno, "width": pw, "height": ph, "lines": lns})
            doc.close()
        except Exception:
            pages_lines = []

    if not pages_lines:
        pdftotext_bin = shutil.which("pdftotext")
        if pdftotext_bin:
            rc, xml_out, _ = run_cmd([pdftotext_bin, "-bbox-layout", str(pdf_path), "-"])
            if rc == 0 and "<page" in xml_out:
                root = ET.fromstring(xml_out)
                pnum = 0
                for elem in root.iter():
                    if local_tag(elem.tag) != "page":
                        continue
                    pnum += 1
                    w = float(elem.attrib.get("width", "612") or 612)
                    h = float(elem.attrib.get("height", "792") or 792)
                    lns = []
                    for line_el in elem.iter():
                        if local_tag(line_el.tag) != "line":
                            continue
                        words = [
                            {
                                "xMin": float(we.attrib.get("xMin", "0")),
                                "yMin": float(we.attrib.get("yMin", "0")),
                                "xMax": float(we.attrib.get("xMax", "0")),
                                "yMax": float(we.attrib.get("yMax", "0")),
                                "text": (we.text or "").strip(),
                            }
                            for we in line_el
                            if local_tag(we.tag) == "word" and (we.text or "").strip()
                        ]
                        if words:
                            lns.append(
                                {
                                    "xMin": min(wd["xMin"] for wd in words),
                                    "yMin": min(wd["yMin"] for wd in words),
                                    "xMax": max(wd["xMax"] for wd in words),
                                    "yMax": max(wd["yMax"] for wd in words),
                                    "text": norm_ws(" ".join(wd["text"] for wd in words)),
                                }
                            )
                    pages_lines.append({"page": pnum, "width": w, "height": h, "lines": lns})

    if not pages_lines and PdfReader is not None:
        try:
            reader = PdfReader(str(pdf_path))
            for pno, pg in enumerate(reader.pages, start=1):
                txt = pg.extract_text() or ""
                lns = [{"xMin": 50.0, "yMin": 60.0 + i * 14.0, "xMax": 540.0, "yMax": 72.0 + i * 14.0, "text": norm_ws(ln)} for i, ln in enumerate(txt.splitlines()) if norm_ws(ln)]
                pages_lines.append({"page": pno, "width": 612.0, "height": 792.0, "lines": lns})
        except Exception:
            pages_lines = []

    if not pages_lines:
        raw = pdf_path.read_bytes()
        streams: list[bytes] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
            try:
                streams.append(zlib.decompress(m.group(1)))
            except zlib.error:
                streams.append(m.group(1))
        for idx, st in enumerate(streams, start=1):
            lns = []
            cur_x, cur_y = 50.0, 750.0
            for tok in re.finditer(
                rb"1\s+0\s+0\s+1\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+Tm\b|"
                rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|')",
                st,
                re.DOTALL,
            ):
                if tok.group(1) is not None:
                    cur_x, cur_y = float(tok.group(1)), float(tok.group(2))
                elif tok.group(3) is not None:
                    txt = norm_ws(_decode_pdf_literal(tok.group(3)))
                    if txt:
                        lns.append({"xMin": cur_x, "yMin": 800.0 - cur_y, "xMax": cur_x + max(40.0, len(txt) * 5.0), "yMax": 812.0 - cur_y, "text": txt})
            if lns:
                pages_lines.append({"page": idx, "width": 612.0, "height": 792.0, "lines": lns})

    unreadable_pages: list[int] = []
    margin_counts: dict[str, set[int]] = {}
    if len(pages_lines) >= 2:
        for pg in pages_lines:
            ph = pg["height"] or 792.0
            for ln in pg["lines"]:
                if ln["yMin"] < 0.08 * ph or ln["yMax"] > 0.92 * ph:
                    nk = re.sub(r"\d+", "#", ln["text"].lower()).strip()
                    margin_counts.setdefault(nk, set()).add(pg["page"])
    chrome_norm = {k for k, ps in margin_counts.items() if len(ps) >= 2}

    ordered_pages: list[dict[str, Any]] = []
    for pg in pages_lines:
        pw, ph = pg["width"] or 612.0, pg["height"] or 792.0
        body = [
            ln for ln in pg["lines"]
            if not ((ln["yMin"] < 0.08 * ph or ln["yMax"] > 0.92 * ph) and (re.sub(r"\d+", "#", ln["text"].lower()).strip() in chrome_norm or re.match(r"^\d+$", ln["text"])))
        ]
        if sum(len(re.sub(r"\s+", "", ln["text"])) for ln in body) < 25:
            unreadable_pages.append(pg["page"])

        narrow = [ln for ln in body if (ln["xMax"] - ln["xMin"]) <= 0.56 * pw]
        gutter = None
        if len(narrow) >= 4:
            lcnt = sum(1 for ln in narrow if ln["xMax"] <= 0.50 * pw)
            rcnt = sum(1 for ln in narrow if ln["xMin"] >= 0.50 * pw)
            if lcnt >= 2 and rcnt >= 2:
                gutter = 0.50 * pw

        body.sort(key=lambda l: (round(l["yMin"], 1), round(l["xMin"], 1)))
        bands: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        for ln in body:
            is_span = gutter is None or (ln["xMax"] - ln["xMin"]) > 0.60 * pw or (ln["xMin"] < gutter - 4 and ln["xMax"] > gutter + 4 and (ln["xMax"] - ln["xMin"]) > 0.32 * pw)
            ln["_span"] = is_span
            ln["_col"] = 0 if (is_span or gutter is None or 0.5 * (ln["xMin"] + ln["xMax"]) < gutter) else 1
            if is_span:
                if cur:
                    bands.append(cur)
                    cur = []
                bands.append([ln])
            else:
                cur.append(ln)
        if cur:
            bands.append(cur)

        ordered_lns: list[dict[str, Any]] = []
        for b in bands:
            if not (len(b) == 1 and b[0]["_span"]):
                b.sort(key=lambda l: (l["_col"], round(l["yMin"], 1), round(l["xMin"], 1)))
            ordered_lns.extend(b)

        paras: list[str] = []
        grp: list[dict[str, Any]] = []

        def flush() -> None:
            if not grp:
                return
            joined = ""
            for i, g in enumerate(grp):
                t = g["text"]
                if i == 0:
                    joined = t
                elif joined.endswith("-") and len(joined) >= 2 and joined[-2].isalpha() and t and t[0].islower():
                    joined = joined[:-1] + t
                else:
                    joined += " " + t
            joined = norm_ws(joined)
            if joined:
                paras.append(joined)

        for ln in ordered_lns:
            if not grp:
                grp = [ln]
                continue
            prev = grp[-1]
            same_col = prev["_col"] == ln["_col"] and prev["_span"] == ln["_span"]
            gap = ln["yMin"] - prev["yMax"]
            if same_col and -4.0 <= gap <= 11.0 and not HEADING_RE.match(ln["text"]) and not CAPTION_RE.match(ln["text"]) and not (HEADING_RE.match(prev["text"]) and len(prev["text"]) < 120):
                grp.append(ln)
            else:
                flush()
                grp = [ln]
        flush()
        ordered_pages.append({"page": pg["page"], "paragraphs": paras})

    if not ordered_pages or all(not pg["paragraphs"] for pg in ordered_pages):
        if not unreadable_pages:
            unreadable_pages = [1]
    return ordered_pages, sorted(set(unreadable_pages))


def load_glossaries(input_dir: Path, case_data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    glossary: list[dict[str, Any]] = []
    conflicts: list[dict[str, str]] = []
    seen_src: dict[str, str] = {}

    def add_entry(src: str, tgt: str, aliases: list[str] | None = None, origin: str = "case_glossary") -> None:
        src_c, tgt_c = norm_ws(src), norm_ws(tgt)
        if not src_c or not tgt_c:
            return
        k = src_c.lower()
        if k in seen_src:
            if seen_src[k] != tgt_c:
                conflicts.append({"source_term": src_c, "existing_target": seen_src[k], "conflicting_target": tgt_c, "source": origin})
            return
        seen_src[k] = tgt_c
        glossary.append(
            {
                "term_id": f"TERM-{len(glossary) + 1:03d}",
                "source_term": src_c,
                "target_term": tgt_c,
                "aliases": aliases or [],
                "locked": True,
                "source": origin,
            }
        )

    def ingest_obj(obj: Any, origin: str) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str):
                    add_entry(str(k), v, origin=origin)
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    add_entry(
                        str(item.get("source_term") or item.get("en") or item.get("source") or item.get("term") or ""),
                        str(item.get("target_term") or item.get("zh") or item.get("target") or item.get("translation") or ""),
                        item.get("aliases") or [],
                        origin=origin,
                    )

    for key in ("terms", "glossary"):
        if key in case_data:
            ingest_obj(case_data.get(key), "case.json")

    for fname in ("terms.json", "glossary.json"):
        fpath = input_dir / fname
        if fpath.exists():
            data = json.loads(fpath.read_text(encoding="utf-8"))
            items = data.get("terms", data.get("glossary", data)) if isinstance(data, dict) else data
            ingest_obj(items, fname)

    for fname in ("terms.csv", "glossary.csv"):
        fpath = input_dir / fname
        if fpath.exists():
            with fpath.open(encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    add_entry(str(row.get("source_term") or row.get("en") or row.get("source") or ""), str(row.get("target_term") or row.get("zh") or row.get("target") or ""), origin=fname)
    return glossary, conflicts


def extract_segments_from_json(doc_path: Path) -> list[dict[str, Any]]:
    data = json.loads(doc_path.read_text(encoding="utf-8"))
    segs: list[dict[str, Any]] = []
    idx = 0

    def add_seg(txt: str, sid: str = "", sec: str = "Body", btype: str = "paragraph", page: int | None = None) -> None:
        nonlocal idx
        clean = norm_ws(txt)
        if not clean:
            return
        idx += 1
        segs.append(
            {
                "segment_id": sid or f"S{idx:03d}",
                "source_document_id": doc_path.name,
                "page": page,
                "section": sec,
                "block_type": btype,
                "source_text": clean,
            }
        )

    if isinstance(data, dict):
        if data.get("title"):
            add_seg(str(data["title"]), sid=f"{doc_path.stem}-title", sec="Title", btype="title")
        if isinstance(data.get("abstract"), str):
            add_seg(data["abstract"], sid=f"{doc_path.stem}-abs", sec="Abstract", btype="abstract")
        for key in ("segments", "paragraphs", "blocks", "sections", "content"):
            items = data.get(key)
            if not isinstance(items, list) or not items:
                continue
            for item in items:
                if isinstance(item, str):
                    add_seg(item)
                elif isinstance(item, dict):
                    sec = str(item.get("section") or item.get("heading") or item.get("title") or "Body")
                    pg = item.get("page") if isinstance(item.get("page"), int) else None
                    if isinstance(item.get("paragraphs"), list):
                        for sp in item["paragraphs"]:
                            if isinstance(sp, dict):
                                add_seg(str(sp.get("source_text") or sp.get("text") or sp.get("content") or ""), sid=str(sp.get("segment_id") or sp.get("paragraph_id") or sp.get("id") or ""), sec=sec, page=pg)
                            else:
                                add_seg(str(sp), sec=sec, page=pg)
                    else:
                        add_seg(
                            str(item.get("source_text") or item.get("text") or item.get("content") or item.get("caption") or ""),
                            sid=str(item.get("segment_id") or item.get("paragraph_id") or item.get("id") or ""),
                            sec=sec,
                            btype=str(item.get("block_type") or "paragraph"),
                            page=pg,
                        )
            if segs:
                break
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                add_seg(str(item.get("source_text") or item.get("text") or item.get("content") or ""), sid=str(item.get("segment_id") or item.get("paragraph_id") or item.get("id") or ""), sec=str(item.get("section") or "Body"))
            elif isinstance(item, str):
                add_seg(item)
    return segs


def extract_segments_from_xml(xml_path: Path) -> list[dict[str, Any]]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    segs: list[dict[str, Any]] = []
    idx = 0
    for el in root.iter():
        lt = local_tag(el.tag)
        if lt in ("article-title", "p", "caption"):
            txt = norm_ws("".join(el.itertext()))
            if not txt:
                continue
            idx += 1
            segs.append(
                {
                    "segment_id": el.attrib.get("id") or f"S{idx:03d}",
                    "source_document_id": xml_path.name,
                    "page": None,
                    "section": "Title" if lt == "article-title" else ("Caption" if lt == "caption" else "Body"),
                    "block_type": "title" if lt == "article-title" else ("caption" if lt == "caption" else "paragraph"),
                    "source_text": txt,
                }
            )
    return segs


def extract_segments_from_doc(doc_path: Path) -> tuple[list[dict[str, Any]], list[int]]:
    sfx = doc_path.suffix.lower()
    if sfx == ".json":
        return extract_segments_from_json(doc_path), []
    if sfx == ".xml":
        return extract_segments_from_xml(doc_path), []

    raw_pages: list[dict[str, Any]] = []
    unreadable_pages: list[int] = []
    if sfx == ".pdf":
        raw_pages, unreadable_pages = extract_pdf_pages_ordered(doc_path)
    elif sfx == ".docx":
        paras: list[str] = []
        with zipfile.ZipFile(doc_path) as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for p in root.iter():
                    if p.tag.endswith("}p"):
                        t = norm_ws("".join(el.text or "" for el in p.iter() if el.tag.endswith("}t")))
                        if t:
                            paras.append(t)
        raw_pages = [{"page": None, "paragraphs": paras}]
    else:
        txt = doc_path.read_text(encoding="utf-8", errors="replace")
        paras = [norm_ws(chunk) for chunk in re.split(r"\n\s*\n", txt) if norm_ws(chunk)]
        raw_pages = [{"page": None, "paragraphs": paras}]

    segments: list[dict[str, Any]] = []
    cur_section = "Title / Frontmatter"
    seg_idx = 0
    for pg in raw_pages:
        pnum = pg["page"]
        for ptxt in pg["paragraphs"]:
            seg_idx += 1
            btype = "paragraph"
            if seg_idx == 1 and len(ptxt) < 200 and not CAPTION_RE.match(ptxt):
                btype = "title"
                cur_section = "Title"
            elif CAPTION_RE.match(ptxt):
                btype = "caption"
            elif HEADING_RE.match(ptxt) and len(ptxt) < 160:
                btype = "heading"
                cur_section = ptxt
            segments.append(
                {
                    "segment_id": f"S{seg_idx:03d}",
                    "source_document_id": doc_path.name,
                    "page": pnum,
                    "section": cur_section,
                    "block_type": btype,
                    "source_text": ptxt,
                }
            )
    return segments, unreadable_pages


def infer_direction(case_data: dict[str, Any], task_md: str, segments: list[dict[str, Any]]) -> str:
    explicit = str(case_data.get("direction", "")).lower().strip()
    if explicit in ("en->zh", "zh->en"):
        return explicit
    if re.search(r"英译中|翻译成中文|译为中文|translate\s+to\s+chinese|en\s*->\s*zh", task_md, re.I):
        return "en->zh"
    if re.search(r"中译英|翻译成英文|译为英文|translate\s+to\s+english|zh\s*->\s*en", task_md, re.I):
        return "zh->en"
    sample = " ".join(s["source_text"] for s in segments[:10])
    return "zh->en" if len(CJK_RE.findall(sample)) > len(LATIN_RE.findall(sample)) else "en->zh"


def attach_protected_tokens(segments: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    candidates: list[str] = []
    seen_cand: set[str] = set()
    phrase_seg_counts: dict[str, set[str]] = {}
    phrase_canon: dict[str, str] = {}

    for seg in segments:
        txt = seg["source_text"]
        citations = CITATION_RE.findall(txt)
        fig_refs = FIG_TAB_RE.findall(txt)
        equations = INLINE_EQ_RE.findall(txt)
        txt_no_cit = CITATION_RE.sub(" ", txt)
        numbers = NUMBER_RE.findall(txt_no_cit)
        units = UNIT_RE.findall(txt)
        plus_minus = PLUS_MINUS_RE.findall(txt)
        p_values = PVAL_RE.findall(txt)
        chem_formulas = CHEM_FORMULA_RE.findall(txt)
        neg_cues = EN_NEG_RE.findall(txt) + ZH_NEG_RE.findall(txt)
        hedge_cues = EN_HEDGE_RE.findall(txt) + ZH_HEDGE_RE.findall(txt)
        seg["protected_tokens"] = {
            "numbers": numbers,
            "units": units,
            "plus_minus": plus_minus,
            "p_values": p_values,
            "chemical_formulas": chem_formulas,
            "citations": citations,
            "figure_table_refs": fig_refs,
            "equations": equations,
            "negation_cues": neg_cues,
            "epistemic_hedges": hedge_cues,
        }
        for full, acro in ACRONYM_RE.findall(txt):
            key = f"{norm_ws(full)} ({acro})"
            if key.lower() not in seen_cand:
                seen_cand.add(key.lower())
                candidates.append(key)
        for pm in TERM_PHRASE_RE.findall(txt):
            p_norm = norm_ws(pm).lower()
            words = p_norm.split()
            if len(p_norm) >= 5 and not any(w in TERM_STOPWORDS for w in words):
                phrase_seg_counts.setdefault(p_norm, set()).add(seg["segment_id"])
                phrase_canon.setdefault(p_norm, norm_ws(pm))

    recurring_terms = [
        phrase_canon[k] for k, sids in sorted(phrase_seg_counts.items()) if len(sids) >= 2
    ]
    return candidates, recurring_terms


def resolve_clean_status(case_data: dict[str, Any] | None = None) -> str:
    """Default clean status is 'success'; honor 'answered' only when output_contract lists it without 'success'."""
    contract = (case_data or {}).get("output_contract")
    if isinstance(contract, dict):
        spec = contract.get("status")
        if isinstance(spec, list):
            tokens = [str(x).strip().lower() for x in spec]
        elif isinstance(spec, dict) and isinstance(spec.get("enum"), list):
            tokens = [str(x).strip().lower() for x in spec["enum"]]
        elif isinstance(spec, str):
            tokens = [t.strip().lower() for t in re.split(r"[|,/\s]+", spec) if t.strip()]
        else:
            tokens = []
        if "answered" in tokens and "success" not in tokens:
            return "answered"
    return "success"


def prepare_workorder(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    glossary, glossary_conflicts = load_glossaries(input_dir, case_data)
    skip_files = {"case.json", "task.md", "terms.json", "glossary.json", "terms.csv", "glossary.csv", "corpus-manifest.json"}
    docs = sorted(
        p for p in iter_input_files(input_dir)
        if p.name not in skip_files and p.suffix.lower() in {".pdf", ".docx", ".txt", ".md", ".json", ".xml"}
    )

    all_segments: list[dict[str, Any]] = []
    unreadable_pages: list[dict[str, Any]] = []
    for d in docs:
        segs, bad_pgs = extract_segments_from_doc(d)
        all_segments.extend(segs)
        for pg in bad_pgs:
            unreadable_pages.append({"source_document_id": d.name, "page": pg})

    # Ensure unique segment_ids across multi-doc inputs
    seen_sids: set[str] = set()
    for idx, seg in enumerate(all_segments, start=1):
        if seg["segment_id"] in seen_sids:
            seg["segment_id"] = f"S{idx:03d}"
        seen_sids.add(seg["segment_id"])

    direction = infer_direction(case_data, task_md, all_segments)
    candidate_terms, recurring_terms = attach_protected_tokens(all_segments)

    if not all_segments:
        status = "insufficient_evidence"
    elif unreadable_pages or glossary_conflicts:
        status = "partial"
    else:
        status = "success"

    return {
        "case_id": str(case_data.get("case_id") or ""),
        "input_dir": str(input_dir),
        "has_case_json": case_path.exists(),
        "status": status,
        "direction": direction,
        "output_contract": case_data.get("output_contract", {}),
        "source_documents": [d.name for d in docs],
        "glossary": glossary,
        "glossary_conflicts": glossary_conflicts,
        "candidate_acronyms": candidate_terms,
        "recurring_terms": recurring_terms,
        "segments": all_segments,
        "unreadable_pages": unreadable_pages,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Reading 03 translation workorder (V2).")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    wdir = default_work_dir()
    out_path = args.out or (wdir / "translation_workorder.json")
    md_path = args.md_out or (wdir / "translation_workorder.md")

    workorder = prepare_workorder(in_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(workorder, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# Translation Workorder `{workorder['case_id']}` ({workorder['direction']})",
        f"- Input dir: `{in_dir}` | Source docs: {workorder['source_documents']}",
        f"- Locked glossary terms: {len(workorder['glossary'])} | Segments: {len(workorder['segments'])}",
        "",
        "## Locked Glossary",
    ]
    for g in workorder["glossary"]:
        md.append(f"- `{g['term_id']}`: **{g['source_term']}** -> **{g['target_term']}**")
    md.append("\n## Segments")
    for s in workorder["segments"][:120]:
        pg_lbl = f"p.{s['page']}" if s.get("page") is not None else "no_pdf_page"
        md.append(f"- **[{s['segment_id']} | {pg_lbl} | {s['section']} | {s['block_type']}]** {s['source_text']}")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")

    print(json.dumps({"case_id": workorder["case_id"], "direction": workorder["direction"], "segments": len(workorder["segments"]), "locked_terms": len(workorder["glossary"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
