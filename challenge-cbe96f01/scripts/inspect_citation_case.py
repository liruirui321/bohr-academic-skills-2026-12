#!/usr/bin/env python3
"""
Deterministic pre-flight inspector for Citation & Fact Verification (challenge-cbe96f01, V2).
Python 3.9+ stdlib-first with optional PyMuPDF (fitz) fallback alongside pdftotext.
Extracts text with line-break hyphenation cleanup and verbatim locators from
PDF/DOCX/TXT/MD/BIB/TEX/CSV/JSON, parses numbered + author-year + .bib citations,
and builds Claim-Citation and Numeric Verbatim Cross-Check tables in < 2s.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

try:
    import fitz  # type: ignore
except ImportError:
    fitz = None  # type: ignore

SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+.+|(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Background|Methods?|Materials and Methods|"
    r"Results?|Discussion|Conclusion|Conclusions|References|Bibliography|Literature Cited|Acknowledgments?|"
    r"Data Availability|Code Availability|Ethics|Conflict of Interest|Competing Interests|Funding|"
    r"摘要|引言|背景|方法|材料与方法|结果|讨论|结论|参考文献|致谢|数据可用性|伦理声明|利益冲突).*)$",
    re.IGNORECASE,
)

BRACKET_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
PAREN_BLOCK_RE = re.compile(r"\(([^()]{4,240})\)")
PAREN_AUTHOR_YEAR_ITEM_RE = re.compile(
    r"(?:^|[;,]\s*)(?:(?:see|e\.g\.|i\.e\.|cf\.|also)\s+)*"
    r"([A-Z][A-Za-z'\-]{1,30})(?:\s+(?:et\s+al\.|(?:and|&)\s+[A-Z][A-Za-z'\-]{1,30}))?"
    r"[,\s]+((?:19|20)\d{2}[a-z]?)\b"
)
NARRATIVE_AUTHOR_YEAR_RE = re.compile(
    r"\b([A-Z][A-Za-z'\-]{1,30})(?:\s+(?:et\s+al\.|(?:and|&)\s+[A-Z][A-Za-z'\-]{1,30}))?\s*"
    r"\(((?:19|20)\d{2}[a-z]?)\)"
)
STOP_SURNAMES = {
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "jan", "feb", "mar", "apr",
    "aug", "sep", "sept", "oct", "nov", "dec", "fig", "figure", "table",
    "section", "sec", "eq", "equation", "appendix", "study", "model", "version",
    "cohort", "phase", "trial", "protocol", "irb", "doi", "pmid", "pmcid",
    "arxiv", "biorxiv", "medrxiv", "ssrn", "usa", "uk", "china", "europe",
    "copyright", "received", "accepted", "published", "revised",
}

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
PREPRINT_RETRACTION_RE = re.compile(
    r"\b(bioRxiv|medRxiv|arXiv|Research\s+Square|SSRN|RETRACTED|Retraction|Withdrawn|Erratum|Corrigendum)\b|"
    r"(预印本|撤稿|勘误|更正)",
    re.IGNORECASE,
)

SAMPLE_N_RE = re.compile(r"\b[Nn]\s*=\s*\d+(?:,\d{3})*\b")
PCT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%")
PVAL_RE = re.compile(r"\bp\s*[<=>≤≥]\s*0?\.\d+(?:e[+-]?\d+)?", re.IGNORECASE)
CI_RE = re.compile(
    r"\b(?:9[059]%\s*)?CI\s*[:=]?\s*[\[\(]?\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|\bto\b)\s*-?\d+(?:\.\d+)?\s*[\]\)]?",
    re.IGNORECASE,
)
UNIT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg/kg|mg/mL|μM|uM|mM|nM|mg|kg|ml|mL|mm|cm|nm|Hz|kHz|ms|hours?|days?|weeks?|months?|years?|patients?|subjects?|participants?|samples?|cells?|mice)\b",
    re.IGNORECASE,
)
SAMPLE_NUM_RE = re.compile(
    r"\b[Nn]\s*=\s*\d+(?:,\d{3})*\b|\b\d+(?:\.\d+)?\s*%|\bp\s*[<=>≤≥]\s*0?\.\d+",
    re.IGNORECASE,
)
NORMS_CUE_RE = re.compile(
    r"(data\s+availability|code\s+availability|ethics|IRB|institutional\s+review|conflict\s+of\s+interest|"
    r"competing\s+interests|funding|author\s+contributions|CRediT|数据可用|代码可用|伦理|知情同意|利益冲突|基金)",
    re.IGNORECASE,
)
BIB_ENTRY_START_RE = re.compile(r"^@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,", re.MULTILINE)
AUTHOR_YEAR_REF_LINE_RE = re.compile(
    r"^(?:\[\d+\]\s*|\d+\.\s*)?([A-Z][A-Za-z'\-]{1,30})(?:,|\s+(?:et\s+al\.|and|&|[A-Z]\.))[\s\S]{0,180}?\b((?:19|20)\d{2}[a-z]?)\b"
)


def clean_hyphenation(text: str) -> str:
    """Normalize line endings, drop soft hyphens, and rejoin line-break hyphenated words."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "")
    return re.sub(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})", r"\1\2", text)


def expand_bracket_nums(spec: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*,\s*", spec.strip()):
        if re.match(r"^\d+\s*[-–]\s*\d+$", part):
            a_s, b_s = re.split(r"\s*[-–]\s*", part)
            a, b = int(a_s), int(b_s)
            if 0 < a <= b and (b - a) <= 50:
                nums.extend(range(a, b + 1))
        elif part.isdigit():
            nums.append(int(part))
    return nums


def extract_docx_text(path: Path) -> list[dict[str, Any]]:
    """Extract paragraphs, tables, footnotes, and comments from .docx via stdlib zipfile/XML."""
    records: list[dict[str, Any]] = []
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" in names:
            root = ET.fromstring(zf.read("word/document.xml"))
            body = root.find(f"{w_ns}body")
            para_idx = 0
            table_idx = 0
            if body is not None:
                for child in list(body):
                    if child.tag == f"{w_ns}p":
                        txt = clean_hyphenation("".join(t.text or "" for t in child.iter(f"{w_ns}t"))).strip()
                        if txt:
                            para_idx += 1
                            records.append({"page": None, "kind": "paragraph", "index": para_idx, "text": txt})
                    elif child.tag == f"{w_ns}tbl":
                        table_idx += 1
                        rows: list[str] = []
                        for tr in child.findall(f".//{w_ns}tr"):
                            cells = [
                                clean_hyphenation("".join(t.text or "" for t in tc.iter(f"{w_ns}t"))).strip()
                                for tc in tr.findall(f".//{w_ns}tc")
                            ]
                            if any(cells):
                                rows.append(" | ".join(cells))
                        if rows:
                            records.append(
                                {
                                    "page": None,
                                    "kind": f"table_{table_idx}",
                                    "index": table_idx,
                                    "text": "\n".join(rows),
                                }
                            )
        for extra_xml, kind in [("word/footnotes.xml", "footnote"), ("word/comments.xml", "comment")]:
            if extra_xml in names:
                eroot = ET.fromstring(zf.read(extra_xml))
                idx = 0
                for p in eroot.iter(f"{w_ns}p"):
                    txt = clean_hyphenation("".join(t.text or "" for t in p.iter(f"{w_ns}t"))).strip()
                    if txt:
                        idx += 1
                        records.append({"page": None, "kind": kind, "index": idx, "text": txt})
    return records


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str, str]:
    """Extract PDF page text using pdftotext with PyMuPDF (fitz) fallback and hyphenation cleanup."""
    pdftotext_bin = shutil.which("pdftotext")
    pdfinfo_bin = shutil.which("pdfinfo")
    declared_pages = 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        if info.returncode == 0:
            m = re.search(r"Pages:\s+(\d+)", info.stdout)
            if m:
                declared_pages = int(m.group(1))

    raw_pages: list[str] = []
    extractor_used = "none"

    if pdftotext_bin:
        proc = subprocess.run(
            [pdftotext_bin, "-layout", str(path), "-"],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        if proc.returncode == 0:
            raw_pages = proc.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            extractor_used = "pdftotext"

    fitz_pages: list[str] = []
    if fitz is not None:
        try:
            doc = fitz.open(str(path))
            if declared_pages == 0:
                declared_pages = doc.page_count
            fitz_pages = [page.get_text("text") or "" for page in doc]
            doc.close()
        except Exception:
            fitz_pages = []

    if not raw_pages and fitz_pages:
        raw_pages = fitz_pages
        extractor_used = "fitz"
    elif raw_pages and fitz_pages:
        merged_pages: list[str] = []
        used_fitz = False
        for idx, ptxt in enumerate(raw_pages):
            ptxt_clean = re.sub(r"\s+", " ", ptxt).strip()
            if len(ptxt_clean) < 30 and idx < len(fitz_pages):
                ftxt_clean = re.sub(r"\s+", " ", fitz_pages[idx]).strip()
                if len(ftxt_clean) >= 30:
                    merged_pages.append(fitz_pages[idx])
                    used_fitz = True
                    continue
            merged_pages.append(ptxt)
        raw_pages = merged_pages
        if used_fitz:
            extractor_used = "pdftotext+fitz"

    if not raw_pages:
        if pdftotext_bin is None and fitz is None:
            return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], "pdf_extractor_missing", "none"
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], "scanned_or_empty", extractor_used

    if declared_pages == 0:
        declared_pages = len(raw_pages)

    records: list[dict[str, Any]] = []
    scanned_pages: list[int] = []
    for pno, page_txt in enumerate(raw_pages, start=1):
        page_txt = clean_hyphenation(page_txt)
        cleaned = re.sub(r"\s+", " ", page_txt).strip()
        if len(cleaned) < 30:
            scanned_pages.append(pno)
        blocks = [b.strip() for b in re.split(r"\n\s*\n", page_txt) if b.strip()]
        for b_idx, blk in enumerate(blocks, start=1):
            records.append({"page": pno, "kind": "paragraph", "index": b_idx, "text": blk})

    if declared_pages > 0 and len(scanned_pages) >= declared_pages:
        status = "scanned_or_empty"
    elif scanned_pages:
        status = "partial_scanned"
    else:
        status = "ok"
    return records, declared_pages, scanned_pages, status, extractor_used


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = clean_hyphenation(path.read_text(encoding="utf-8", errors="replace"))
    if path.suffix.lower() == ".csv":
        rows: list[dict[str, Any]] = []
        reader = csv.reader(raw.splitlines())
        for idx, row in enumerate(reader, start=1):
            line = " | ".join(cell.strip() for cell in row)
            if line.strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    if path.suffix.lower() == ".bib":
        entries = re.split(r"(?m)(?=^@\w+\s*\{)", raw)
        recs = [
            {"page": None, "kind": "bib_entry", "index": i, "text": e.strip()}
            for i, e in enumerate((x for x in entries if x.strip()), start=1)
        ]
        if recs:
            return recs
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate(blocks, start=1)]


def auto_discover_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    if case_json is not None and case_json.exists():
        return case_json.parent
    candidates = [Path("/input"), Path("/app/input"), Path("./input")]
    for cand in candidates:
        if cand.exists() and cand.is_dir():
            if (cand / "case.json").exists() or (cand / "task.md").exists():
                return cand
    for cand in candidates:
        if cand.exists() and cand.is_dir():
            return cand
    return Path.cwd()


def auto_discover_file(explicit: Path | None, input_dir: Path, filename: str) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in [
        input_dir / filename,
        Path("/input") / filename,
        Path("/app/input") / filename,
        Path("./input") / filename,
        Path.cwd() / filename,
    ]:
        if cand.exists() and cand.is_file():
            return cand
    return None


def default_out_path(explicit: Path | None, filename: str) -> Path:
    if explicit is not None:
        return explicit
    if Path("/app").exists():
        return Path("/app/work") / filename
    return Path("./work") / filename


def discover_materials(case_data: dict[str, Any], input_dir: Path) -> list[Path]:
    discovered: list[Path] = []
    seen: set[Path] = set()

    def add_candidate(p: Path) -> None:
        rp = p.resolve()
        if rp.exists() and rp.is_file() and rp not in seen:
            seen.add(rp)
            discovered.append(p)

    for key in ("materials", "files", "documents", "references", "manuscript", "input_files", "sources"):
        val = case_data.get(key)
        if isinstance(val, str):
            add_candidate(input_dir / val)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    add_candidate(input_dir / item)
                elif isinstance(item, dict) and isinstance(item.get("path"), str):
                    add_candidate(input_dir / item["path"])

    skip_names = {"case.json", "task.md", "inspection.json", "source_index.json", "result.json", "audit_report.json"}
    skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv"}
    if input_dir.resolve() == Path.cwd().resolve():
        skip_dirs |= {"work", "output", "skills"}

    if input_dir.exists():
        is_cwd = input_dir.resolve() == Path.cwd().resolve()
        candidates = (
            sorted(p for p in input_dir.iterdir() if p.is_file())
            if is_cwd
            else sorted(p for p in input_dir.rglob("*") if p.is_file())
        )
        for p in candidates:
            rel_parts = p.relative_to(input_dir).parts if p.is_relative_to(input_dir) else p.parts
            if any(part.startswith(".") or part in skip_dirs for part in rel_parts):
                continue
            if p.name in skip_names:
                continue
            add_candidate(p)
    return discovered


def reliability_flags_in_text(text: str) -> list[str]:
    flags: set[str] = set()
    for m in PREPRINT_RETRACTION_RE.finditer(text):
        tok = m.group(0).lower()
        if any(k in tok for k in ("retract", "撤稿")):
            flags.add("retracted")
        elif any(k in tok for k in ("withdrawn",)):
            flags.add("withdrawn")
        elif any(k in tok for k in ("erratum", "corrigendum", "勘误", "更正")):
            flags.add("erratum_or_corrigendum")
        else:
            flags.add(f"preprint:{m.group(0)}")
    return sorted(flags)


def parse_bib_field(entry_text: str, field: str) -> str:
    m = re.search(rf"(?is)\b{field}\s*=\s*(?:\{{([^{{}}]*(?:\{{[^{{}}]*\}}[^{{}}]*)*)\}}|\"([^\"]*)\"|(\d+))", entry_text)
    if not m:
        return ""
    val = m.group(1) or m.group(2) or m.group(3) or ""
    return re.sub(r"\s+", " ", val.replace("{", "").replace("}", "")).strip()


def first_author_surname(author_str: str) -> str:
    if not author_str:
        return ""
    first = re.split(r"\s+and\s+|;", author_str, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    if "," in first:
        surname = first.split(",", 1)[0].strip()
    else:
        tokens = [t for t in re.split(r"\s+", first) if t]
        surname = tokens[-1] if tokens else ""
    surname = re.sub(r"[^A-Za-z'\-]", "", surname)
    return surname


def is_reference_file(filename: str) -> bool:
    low = filename.lower()
    return low.endswith(".bib") or any(k in low for k in ("source", "ref", "bib", "citation", "literature"))


def is_reference_chunk(ch: dict[str, Any]) -> bool:
    sec = ch["section"].lower()
    return (
        "reference" in sec
        or "bibliography" in sec
        or "literature cited" in sec
        or "参考文献" in ch["section"]
        or is_reference_file(ch["file"])
    )


def extract_author_year_mentions(text: str) -> list[dict[str, str]]:
    """Extract normalized author-year citation mentions from prose text."""
    hits: list[dict[str, str]] = []
    seen_spans: set[tuple[int, int]] = set()

    for pb in PAREN_BLOCK_RE.finditer(text):
        inner = pb.group(1)
        if not re.search(r"\b(?:19|20)\d{2}[a-z]?\b", inner):
            continue
        for m in PAREN_AUTHOR_YEAR_ITEM_RE.finditer(inner):
            surname = m.group(1).strip(".,;:")
            year = m.group(2).lower()
            if surname.lower() in STOP_SURNAMES:
                continue
            key = f"{surname.lower()}_{year}"
            hits.append(
                {
                    "surname": surname,
                    "year": year,
                    "key": key,
                    "base_key": f"{surname.lower()}_{year[:4]}",
                    "raw": f"({surname}, {m.group(2)})",
                }
            )
            seen_spans.add((pb.start(), pb.end()))

    for m in NARRATIVE_AUTHOR_YEAR_RE.finditer(text):
        if any(s <= m.start() and m.end() <= e for s, e in seen_spans):
            continue
        surname = m.group(1).strip(".,;:")
        year = m.group(2).lower()
        if surname.lower() in STOP_SURNAMES:
            continue
        hits.append(
            {
                "surname": surname,
                "year": year,
                "key": f"{surname.lower()}_{year}",
                "base_key": f"{surname.lower()}_{year[:4]}",
                "raw": m.group(0),
            }
        )
    return hits


def parse_bibliography(
    chunks: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Parse numbered [k]/k., author-year entries, and .bib entries into structured lookups."""
    numbered_refs: dict[str, dict[str, Any]] = {}
    author_year_refs: dict[str, dict[str, Any]] = {}
    bib_entries: list[dict[str, Any]] = []

    for ch in chunks:
        if not is_reference_chunk(ch):
            continue
        txt = ch["text"]
        # 1) Parse .bib entries
        if ch["file"].lower().endswith(".bib") or txt.lstrip().startswith("@"):
            for m in BIB_ENTRY_START_RE.finditer(txt):
                etype, bkey = m.group(1).lower(), m.group(2)
                start = m.start()
                entry_slice = txt[start:]
                author = parse_bib_field(entry_slice, "author")
                year = parse_bib_field(entry_slice, "year")
                title = parse_bib_field(entry_slice, "title")
                journal = parse_bib_field(entry_slice, "journal") or parse_bib_field(entry_slice, "booktitle")
                doi = parse_bib_field(entry_slice, "doi")
                note = parse_bib_field(entry_slice, "note")
                eprint = parse_bib_field(entry_slice, "eprint") or parse_bib_field(entry_slice, "archiveprefix")
                flags = reliability_flags_in_text(" ".join([etype, journal, note, eprint, entry_slice[:400]]))
                surname = first_author_surname(author)
                entry_obj = {
                    "ref_id": f"bib:{bkey}",
                    "bib_key": bkey,
                    "entry_type": etype,
                    "first_author": surname,
                    "year": year.lower(),
                    "title": title,
                    "doi": doi,
                    "locator": ch["locator"],
                    "file": ch["file"],
                    "text": re.sub(r"\s+", " ", entry_slice[:500]).strip(),
                    "reliability_flags": flags,
                    "from_numbered": False,
                }
                bib_entries.append(entry_obj)
                if surname and year and re.match(r"^(?:19|20)\d{2}[a-z]?$", year.lower()):
                    ay_key = f"{surname.lower()}_{year.lower()}"
                    author_year_refs.setdefault(ay_key, entry_obj)
                    base_key = f"{surname.lower()}_{year[:4]}"
                    author_year_refs.setdefault(base_key, entry_obj)
            continue

        # 2) Parse numbered and/or author-year lines in References/sources
        lines = txt.splitlines()
        cur_num: str | None = None
        cur_buf: list[str] = []

        def flush_numbered() -> None:
            nonlocal cur_num, cur_buf
            if cur_num is None or not cur_buf:
                cur_num = None
                cur_buf = []
                return
            joined = re.sub(r"\s+", " ", " ".join(cur_buf)).strip()
            flags = reliability_flags_in_text(joined)
            entry_obj: dict[str, Any] = {
                "ref_id": cur_num,
                "locator": ch["locator"],
                "file": ch["file"],
                "text": joined,
                "reliability_flags": flags,
                "from_numbered": True,
                "num_id": int(cur_num) if cur_num.isdigit() else None,
            }
            numbered_refs.setdefault(cur_num, entry_obj)
            ay_m = AUTHOR_YEAR_REF_LINE_RE.match(joined)
            if ay_m:
                surname = ay_m.group(1)
                yr = ay_m.group(2).lower()
                if surname.lower() not in STOP_SURNAMES:
                    entry_obj["first_author"] = surname
                    entry_obj["year"] = yr
                    author_year_refs.setdefault(f"{surname.lower()}_{yr}", entry_obj)
                    author_year_refs.setdefault(f"{surname.lower()}_{yr[:4]}", entry_obj)
            cur_num = None
            cur_buf = []

        for line in lines:
            ls = line.strip()
            if not ls:
                flush_numbered()
                continue
            m = re.match(r"^\[(\d+)\]\s+(.+)$", ls) or re.match(r"^(\d+)\.\s+(.+)$", ls)
            if m:
                flush_numbered()
                cur_num = m.group(1)
                cur_buf = [m.group(2).strip()]
            elif cur_num is not None:
                cur_buf.append(ls)
            else:
                # Unnumbered author-year reference line
                ay_m = AUTHOR_YEAR_REF_LINE_RE.match(ls)
                if ay_m:
                    surname = ay_m.group(1)
                    yr = ay_m.group(2).lower()
                    if surname.lower() not in STOP_SURNAMES:
                        ay_key = f"{surname.lower()}_{yr}"
                        entry_obj = {
                            "ref_id": ay_key,
                            "first_author": surname,
                            "year": yr,
                            "locator": ch["locator"],
                            "file": ch["file"],
                            "text": ls,
                            "reliability_flags": reliability_flags_in_text(ls),
                            "from_numbered": False,
                        }
                        author_year_refs.setdefault(ay_key, entry_obj)
                        author_year_refs.setdefault(f"{surname.lower()}_{yr[:4]}", entry_obj)
        flush_numbered()

    return numbered_refs, author_year_refs, bib_entries


def normalize_section_bucket(section: str, kind: str) -> str:
    if kind.startswith("table"):
        return "Tables"
    s = section.lower()
    if "abstract" in s or "摘要" in section:
        return "Abstract"
    if "intro" in s or "background" in s or "引言" in section or "背景" in section:
        return "Introduction"
    if "method" in s or "material" in s or "方法" in section:
        return "Methods"
    if "result" in s or "结果" in section:
        return "Results"
    if "discuss" in s or "conclu" in s or "讨论" in section or "结论" in section:
        return "Discussion"
    if "reference" in s or "bib" in s or "文献" in section:
        return "References"
    if "table" in s or "表" in section:
        return "Tables"
    if "fig" in s or "图" in section:
        return "Figures"
    return "Other"


def build_numeric_cross_check(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    by_section: dict[str, list[dict[str, Any]]] = {}
    sample_n_by_sec: dict[str, list[str]] = {}
    pct_by_sec: dict[str, list[str]] = {}
    pval_by_sec: dict[str, list[str]] = {}
    ci_by_sec: dict[str, list[str]] = {}

    patterns = [
        ("sample_size", SAMPLE_N_RE, sample_n_by_sec),
        ("percentage", PCT_RE, pct_by_sec),
        ("pvalue", PVAL_RE, pval_by_sec),
        ("ci", CI_RE, ci_by_sec),
        ("unit_metric", UNIT_RE, None),
    ]

    for ch in chunks:
        bucket = normalize_section_bucket(ch["section"], ch["kind"])
        txt = ch["text"]
        for kind_name, pat, summary_map in patterns:
            for m in pat.finditer(txt):
                val = re.sub(r"\s+", " ", m.group(0)).strip()
                start = max(0, m.start() - 45)
                end = min(len(txt), m.end() + 45)
                ctx = re.sub(r"\s+", " ", txt[start:end]).strip()
                by_section.setdefault(bucket, []).append(
                    {
                        "locator": ch["locator"],
                        "section": ch["section"],
                        "kind": kind_name,
                        "value": val,
                        "context": ctx,
                    }
                )
                if summary_map is not None:
                    lst = summary_map.setdefault(bucket, [])
                    if val not in lst:
                        lst.append(val)

    # Check if core N/n sample sizes differ across Abstract, Methods, Results
    core_nums: dict[str, set[int]] = {}
    for sec in ("Abstract", "Methods", "Results"):
        for val in sample_n_by_sec.get(sec, []):
            digits = re.sub(r"[^\d]", "", val)
            if digits:
                core_nums.setdefault(sec, set()).add(int(digits))
    all_core_sets = [s for s in core_nums.values() if s]
    sample_mismatch_suspected = len(all_core_sets) >= 2 and len(set().union(*all_core_sets)) > 1

    return {
        "by_section": {k: v[:40] for k, v in by_section.items()},
        "cross_section_summary": {
            "sample_size_by_section": sample_n_by_sec,
            "percentage_by_section": pct_by_sec,
            "pvalue_by_section": pval_by_sec,
            "ci_by_section": ci_by_sec,
            "sample_size_mismatch_suspected": sample_mismatch_suspected,
        },
    }


def build_claim_citation_cross_check(
    chunks: list[dict[str, Any]],
    numbered_refs: dict[str, dict[str, Any]],
    author_year_refs: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Link in-text claims to bibliography entries and separate local reference/source files."""
    # Separate dedicated source/reference file chunks (non-bib) for semantic cross-checking
    local_source_chunks = [ch for ch in chunks if is_reference_file(ch["file"]) and not ch["file"].lower().endswith(".bib")]
    rows: list[dict[str, Any]] = []

    for ch in chunks:
        if is_reference_chunk(ch):
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+|\n+", ch["text"]) if s.strip()]
        for sent in sentences:
            num_cites: list[int] = []
            for m in BRACKET_CITE_RE.finditer(sent):
                num_cites.extend(expand_bracket_nums(m.group(1)))
            ay_cites = extract_author_year_mentions(sent)
            if not num_cites and not ay_cites:
                continue

            matched_bibs: list[dict[str, Any]] = []
            matched_locals: list[dict[str, Any]] = []
            flags: set[str] = set(reliability_flags_in_text(sent))
            has_orphan = False

            for n in sorted(set(num_cites)):
                n_str = str(n)
                ref = numbered_refs.get(n_str)
                if ref:
                    matched_bibs.append(
                        {
                            "ref_id": n_str,
                            "locator": ref["locator"],
                            "text": ref["text"][:280],
                            "reliability_flags": ref["reliability_flags"],
                        }
                    )
                    flags.update(ref["reliability_flags"])
                else:
                    has_orphan = True

                # Match local reference files (e.g. sources.txt containing "[1] ..." or ref1.pdf)
                for lch in local_source_chunks:
                    if re.search(rf"(?m)(?:^|\s)\[{n}\](?:\s|$)|ref(?:erence)?[_\- ]?{n}\b", lch["text"], re.IGNORECASE) or re.search(rf"ref{n}\b", lch["file"], re.IGNORECASE):
                        if not any(x["locator"] == lch["locator"] for x in matched_locals):
                            lflags = reliability_flags_in_text(lch["text"])
                            flags.update(lflags)
                            matched_locals.append(
                                {
                                    "file": lch["file"],
                                    "locator": lch["locator"],
                                    "excerpt": re.sub(r"\s+", " ", lch["text"][:280]),
                                    "reliability_flags": lflags,
                                }
                            )

            for ay in ay_cites:
                ref = author_year_refs.get(ay["key"]) or author_year_refs.get(ay["base_key"])
                if ref:
                    if not any(x["ref_id"] == ref["ref_id"] for x in matched_bibs):
                        matched_bibs.append(
                            {
                                "ref_id": ref["ref_id"],
                                "locator": ref["locator"],
                                "text": ref["text"][:280],
                                "reliability_flags": ref["reliability_flags"],
                            }
                        )
                    flags.update(ref["reliability_flags"])
                else:
                    has_orphan = True

                for lch in local_source_chunks:
                    if ay["surname"].lower() in lch["text"].lower() and ay["year"][:4] in lch["text"]:
                        if not any(x["locator"] == lch["locator"] for x in matched_locals):
                            lflags = reliability_flags_in_text(lch["text"])
                            flags.update(lflags)
                            matched_locals.append(
                                {
                                    "file": lch["file"],
                                    "locator": lch["locator"],
                                    "excerpt": re.sub(r"\s+", " ", lch["text"][:280]),
                                    "reliability_flags": lflags,
                                }
                            )

            if has_orphan and not matched_bibs:
                hint = "orphan_citation"
            elif flags:
                hint = "reliability_alert"
            elif matched_locals:
                hint = "local_source_available"
            else:
                hint = "external_fulltext_missing"

            tokens = [f"[{n}]" for n in sorted(set(num_cites))] + [ay["raw"] for ay in ay_cites]
            rows.append(
                {
                    "claim_locator": ch["locator"],
                    "section": ch["section"],
                    "claim_excerpt": sent[:280],
                    "citation_tokens": tokens,
                    "matched_bib_entries": matched_bibs,
                    "matched_local_sources": matched_locals,
                    "reliability_flags": sorted(flags),
                    "status_hint": hint,
                }
            )
            if len(rows) >= 150:
                return rows
    return rows


def inspect_case(case_json_path: Path | None, task_md_path: Path | None, input_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    case_data: dict[str, Any] = {}
    scanned_warnings: list[str] = []
    if case_json_path is not None and case_json_path.exists():
        try:
            loaded = json.loads(case_json_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                scanned_warnings.append("case.json is not a JSON object; using auto-discovery.")
        except Exception as exc:
            scanned_warnings.append(f"case.json parse error ({exc}); using auto-discovery.")
    else:
        scanned_warnings.append("case.json not found; operating in flexible auto-discovery mode.")

    base_dir = input_dir
    if task_md_path is None:
        task_md_path = auto_discover_file(None, base_dir, "task.md")
    task_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path and task_md_path.exists() else ""

    materials = discover_materials(case_data, base_dir)
    files_meta: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []

    for mpath in materials:
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf = mpath.suffix.lower()
        max_pages = None
        scanned_pages: list[int] = []
        ext_status = "ok"
        extractor_used = "stdlib"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status, extractor_used = extract_pdf_pages(mpath)
            if ext_status != "ok":
                scanned_warnings.append(f"{rel}: {ext_status} (scanned_pages={scanned_pages})")
        elif suf == ".docx":
            recs = extract_docx_text(mpath)
        elif suf in {".txt", ".md", ".tex", ".bib", ".csv", ".json", ".tsv", ".xml"}:
            recs = extract_plain_records(mpath)
        else:
            recs = []
            ext_status = f"unsupported_binary_or_format:{suf}"
            scanned_warnings.append(f"{rel}: {ext_status}")

        current_section = "Document"
        for rec in recs:
            first_line = rec["text"].splitlines()[0].strip() if rec["text"] else ""
            if len(first_line) <= 120 and SECTION_RE.match(first_line):
                current_section = re.sub(r"^#{1,4}\s*", "", first_line).strip()
            page_tag = f"P{rec['page']}" if rec["page"] is not None else "P-"
            loc = f"{rel}#{page_tag}:Sec:{current_section}:{rec['kind']}{rec['index']}"
            chunks.append(
                {
                    "locator": loc,
                    "file": rel,
                    "page": rec["page"],
                    "section": current_section,
                    "kind": rec["kind"],
                    "index": rec["index"],
                    "text": rec["text"],
                }
            )
        files_meta.append(
            {
                "file": rel,
                "suffix": suf,
                "bytes": mpath.stat().st_size,
                "max_pages": max_pages,
                "scanned_pages": scanned_pages,
                "extraction_status": ext_status,
                "extractor_used": extractor_used,
                "chunk_count": sum(1 for c in chunks if c["file"] == rel),
            }
        )

    numbered_refs, author_year_refs, bib_entries = parse_bibliography(chunks)
    cited_nums: set[int] = set()
    author_year_cites: list[dict[str, str]] = []
    cited_ay_keys: set[str] = set()
    dois_found: set[str] = set()
    reliability_cues: list[dict[str, str]] = []
    numeric_by_section: dict[str, list[dict[str, str]]] = {}
    norms_cues: list[dict[str, str]] = []

    for ch in chunks:
        if not is_reference_chunk(ch):
            for m in BRACKET_CITE_RE.finditer(ch["text"]):
                for num in expand_bracket_nums(m.group(1)):
                    cited_nums.add(num)
            for ay in extract_author_year_mentions(ch["text"]):
                author_year_cites.append({"locator": ch["locator"], "citation": ay["raw"], "key": ay["key"], "base_key": ay["base_key"]})
                cited_ay_keys.add(ay["key"])
                cited_ay_keys.add(ay["base_key"])
        for m in DOI_RE.finditer(ch["text"]):
            dois_found.add(m.group(0).rstrip(".,;)"))
        for m in PREPRINT_RETRACTION_RE.finditer(ch["text"]):
            reliability_cues.append({"locator": ch["locator"], "signal": m.group(0), "excerpt": ch["text"][:220]})
        nums = SAMPLE_NUM_RE.findall(ch["text"])
        if nums:
            numeric_by_section.setdefault(ch["section"], []).append({"locator": ch["locator"], "tokens": ", ".join(nums[:12])})
        if NORMS_CUE_RE.search(ch["text"]):
            norms_cues.append({"locator": ch["locator"], "section": ch["section"], "excerpt": ch["text"][:200]})

    defined_ref_nums = {int(k) for k in numbered_refs if k.isdigit()}
    orphan_citations = sorted(cited_nums - defined_ref_nums) if defined_ref_nums else sorted(cited_nums)
    uncited_references = sorted(defined_ref_nums - cited_nums)

    # Author-year orphan citations & uncited author-year refs
    ay_orphans: list[dict[str, str]] = []
    seen_orphan_keys: set[tuple[str, str]] = set()
    for ay in author_year_cites:
        if ay["key"] not in author_year_refs and ay["base_key"] not in author_year_refs:
            pair = (ay["locator"], ay["key"])
            if pair not in seen_orphan_keys:
                seen_orphan_keys.add(pair)
                ay_orphans.append({"locator": ay["locator"], "citation": ay["citation"], "key": ay["key"]})

    # Deduplicate author-year refs by ref_id (excluding numbered entries whose [k] was cited)
    unique_ay_refs: dict[str, dict[str, Any]] = {}
    for k, ref_obj in author_year_refs.items():
        rid = ref_obj["ref_id"]
        if rid not in unique_ay_refs:
            unique_ay_refs[rid] = ref_obj
    uncited_ay_refs: list[dict[str, str]] = []
    for rid, ref_obj in unique_ay_refs.items():
        if ref_obj.get("from_numbered") and ref_obj.get("num_id") in cited_nums:
            continue
        fa = str(ref_obj.get("first_author", "")).lower()
        yr = str(ref_obj.get("year", "")).lower()
        k_full = f"{fa}_{yr}"
        k_base = f"{fa}_{yr[:4]}"
        if k_full not in cited_ay_keys and k_base not in cited_ay_keys:
            uncited_ay_refs.append({"ref_id": rid, "locator": ref_obj["locator"], "text": ref_obj["text"][:200]})

    claim_citation_table = build_claim_citation_cross_check(chunks, numbered_refs, author_year_refs)
    numeric_cross_check = build_numeric_cross_check(chunks)

    refs_flat: dict[str, str] = {k: v["text"] for k, v in numbered_refs.items()}
    for k, v in unique_ay_refs.items():
        if k not in refs_flat:
            refs_flat[k] = v["text"]

    case_id = str(case_data.get("case_id", ""))
    inspection = {
        "case_id": case_id,
        "case_json_present": bool(case_json_path and case_json_path.exists()),
        "input_dir": str(base_dir),
        "task_excerpt": task_text[:1000],
        "output_contract": case_data.get("output_contract", {}),
        "review_facets": case_data.get("review_facets", []),
        "materials_count": len(files_meta),
        "files": files_meta,
        "extraction_warnings": scanned_warnings,
        "has_incomplete_extraction": any(
            w for w in scanned_warnings if "case.json" not in w
        ) or len(files_meta) == 0,
        "citation_audit": {
            "in_text_numeric_citations": sorted(cited_nums),
            "defined_reference_numbers": sorted(defined_ref_nums),
            "orphan_numeric_citations": orphan_citations,
            "uncited_references": uncited_references,
            "author_year_citations_count": len(author_year_cites),
            "author_year_citations_sample": author_year_cites[:25],
            "defined_author_year_refs_count": len(unique_ay_refs),
            "bib_entries_count": len(bib_entries),
            "author_year_orphan_citations": ay_orphans[:50],
            "uncited_author_year_refs": uncited_ay_refs[:50],
            "dois_detected": sorted(dois_found),
            "references_count": len(refs_flat),
        },
        "claim_citation_cross_check": claim_citation_table,
        "numeric_cross_check_table": numeric_cross_check,
        "source_reliability_cues": reliability_cues[:40],
        "numeric_mentions_by_section": numeric_by_section,
        "norms_cues": norms_cues[:25],
    }
    source_index = {
        "case_id": case_id,
        "files": files_meta,
        "references": refs_flat,
        "bib_entries": bib_entries,
        "chunks": chunks,
    }
    return inspection, source_index


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspector for citation & fact verification cases.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--index-out", type=Path, default=None)
    args = parser.parse_args()

    input_dir = auto_discover_input_dir(args.input_dir, args.case_json)
    case_json = auto_discover_file(args.case_json, input_dir, "case.json")
    if case_json is not None and args.input_dir is None:
        input_dir = case_json.parent
    task_md = auto_discover_file(args.task_md, input_dir, "task.md")
    out_path = default_out_path(args.out, "inspection.json")

    inspection, source_index = inspect_case(case_json, task_md, input_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")

    idx_path = args.index_out or (out_path.parent / "source_index.json")
    idx_path.write_text(json.dumps(source_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[INSPECT_OK] case_id={inspection['case_id'] or '(none)'} "
        f"files={inspection['materials_count']} chunks={len(source_index['chunks'])} "
        f"cross_checks={len(inspection['claim_citation_cross_check'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
