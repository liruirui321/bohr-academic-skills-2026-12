#!/usr/bin/env python3
"""
Deterministic pre-flight inspector for Citation & Fact Verification (challenge-cbe96f01).
Python 3.9+ stdlib-only. Extracts text with verbatim locators from PDF/DOCX/TXT/MD/BIB/TEX/CSV/JSON,
flags scanned/empty PDFs honestly, and extracts citation/numeric/source-tier/norm cues.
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

SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+.+|(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Background|Methods?|Materials and Methods|"
    r"Results?|Discussion|Conclusion|Conclusions|References|Bibliography|Acknowledgments?|Data Availability|"
    r"Code Availability|Ethics|Conflict of Interest|Competing Interests|Funding|"
    r"摘要|引言|背景|方法|材料与方法|结果|讨论|结论|参考文献|致谢|数据可用性|伦理声明|利益冲突).*)$",
    re.IGNORECASE,
)

BRACKET_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
AUTHOR_YEAR_RE = re.compile(
    r"\(([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-]+|and\s+[A-Z][A-Za-z\-]+))?,\s*(?:19|20)\d{2}[a-z]?)\)"
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
PREPRINT_RETRACTION_RE = re.compile(
    r"\b(bioRxiv|medRxiv|arXiv|Research\s+Square|SSRN|RETRACTED|Retraction|Withdrawn|Erratum|Corrigendum)\b|"
    r"(预印本|撤稿|勘误|更正)",
    re.IGNORECASE,
)
SAMPLE_NUM_RE = re.compile(r"\b[Nn]\s*=\s*\d+(?:,\d{3})*\b|\b\d+(?:\.\d+)?\s*%|\bp\s*[<=>]\s*0?\.\d+", re.IGNORECASE)
NORMS_CUE_RE = re.compile(
    r"(data\s+availability|code\s+availability|ethics|IRB|institutional\s+review|conflict\s+of\s+interest|"
    r"competing\s+interests|funding|author\s+contributions|CRediT|数据可用|代码可用|伦理|知情同意|利益冲突|基金)",
    re.IGNORECASE,
)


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
                        txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
                        if txt:
                            para_idx += 1
                            records.append({"page": None, "kind": "paragraph", "index": para_idx, "text": txt})
                    elif child.tag == f"{w_ns}tbl":
                        table_idx += 1
                        rows: list[str] = []
                        for tr in child.findall(f".//{w_ns}tr"):
                            cells = [
                                "".join(t.text or "" for t in tc.iter(f"{w_ns}t")).strip()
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
                    txt = "".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip()
                    if txt:
                        idx += 1
                        records.append({"page": None, "kind": kind, "index": idx, "text": txt})
    return records


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str]:
    """Extract PDF page text using pdftotext/pdfinfo if available; detect scanned/empty pages honestly."""
    pdftotext_bin = shutil.which("pdftotext")
    pdfinfo_bin = shutil.which("pdfinfo")
    declared_pages = 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        if info.returncode == 0:
            m = re.search(r"Pages:\s+(\d+)", info.stdout)
            if m:
                declared_pages = int(m.group(1))

    if not pdftotext_bin:
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], "pdf_extractor_missing"

    proc = subprocess.run([pdftotext_bin, "-layout", str(path), "-"], capture_output=True, text=True, errors="replace", check=False)
    if proc.returncode != 0:
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], f"pdftotext_error:{proc.returncode}"

    raw_pages = proc.stdout.split("\f")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages = raw_pages[:-1]
    if declared_pages == 0:
        declared_pages = len(raw_pages)

    records: list[dict[str, Any]] = []
    scanned_pages: list[int] = []
    for pno, page_txt in enumerate(raw_pages, start=1):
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
    return records, declared_pages, scanned_pages, status


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".csv":
        rows: list[dict[str, Any]] = []
        reader = csv.reader(raw.splitlines())
        for idx, row in enumerate(reader, start=1):
            line = " | ".join(cell.strip() for cell in row)
            if line.strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate(blocks, start=1)]


def discover_materials(case_data: dict[str, Any], input_dir: Path) -> list[Path]:
    discovered: list[Path] = []
    seen: set[Path] = set()

    def add_candidate(p: Path) -> None:
        rp = p.resolve()
        if rp.exists() and rp.is_file() and rp not in seen:
            seen.add(rp)
            discovered.append(p)

    for key in ("materials", "files", "documents", "references", "manuscript", "input_files"):
        val = case_data.get(key)
        if isinstance(val, str):
            add_candidate(input_dir / val)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    add_candidate(input_dir / item)
                elif isinstance(item, dict) and isinstance(item.get("path"), str):
                    add_candidate(input_dir / item["path"])

    skip_names = {"case.json", "task.md"}
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.name not in skip_names and not p.name.startswith("."):
            add_candidate(p)
    return discovered


def parse_references_section(chunks: list[dict[str, Any]]) -> dict[str, str]:
    refs: dict[str, str] = {}
    in_refs = False
    for ch in chunks:
        sec = ch["section"].lower()
        if "reference" in sec or "bibliography" in sec or "参考文献" in ch["section"]:
            in_refs = True
        if not in_refs:
            continue
        for line in ch["text"].splitlines():
            line_s = line.strip()
            m = re.match(r"^\[(\d+)\]\s+(.+)$", line_s) or re.match(r"^(\d+)\.\s+(.+)$", line_s)
            if m:
                refs[m.group(1)] = m.group(2).strip()
            elif line_s.startswith("@"):
                refs[f"bib_{len(refs)+1}"] = line_s
    return refs


def inspect_case(case_json_path: Path, task_md_path: Path | None, input_dir: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    base_dir = input_dir or case_json_path.parent
    if task_md_path is None and (base_dir / "task.md").exists():
        task_md_path = base_dir / "task.md"
    task_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path and task_md_path.exists() else ""

    materials = discover_materials(case_data, base_dir)
    files_meta: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    scanned_warnings: list[str] = []

    for mpath in materials:
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf = mpath.suffix.lower()
        max_pages = None
        scanned_pages: list[int] = []
        ext_status = "ok"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status = extract_pdf_pages(mpath)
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
                "chunk_count": sum(1 for c in chunks if c["file"] == rel),
            }
        )

    # Extract citation audit cues
    refs_map = parse_references_section(chunks)
    cited_nums: set[int] = set()
    author_year_cites: list[dict[str, str]] = []
    dois_found: set[str] = set()
    reliability_cues: list[dict[str, str]] = []
    numeric_by_section: dict[str, list[dict[str, str]]] = {}
    norms_cues: list[dict[str, str]] = []

    for ch in chunks:
        sec_low = ch["section"].lower()
        is_ref_sec = "reference" in sec_low or "bibliography" in sec_low or "参考文献" in ch["section"]
        if not is_ref_sec:
            for m in BRACKET_CITE_RE.finditer(ch["text"]):
                for num in expand_bracket_nums(m.group(1)):
                    cited_nums.add(num)
            for m in AUTHOR_YEAR_RE.finditer(ch["text"]):
                author_year_cites.append({"locator": ch["locator"], "citation": m.group(1)})
        for m in DOI_RE.finditer(ch["text"]):
            dois_found.add(m.group(0).rstrip(".,;)"))
        for m in PREPRINT_RETRACTION_RE.finditer(ch["text"]):
            reliability_cues.append({"locator": ch["locator"], "signal": m.group(0), "excerpt": ch["text"][:220]})
        nums = SAMPLE_NUM_RE.findall(ch["text"])
        if nums:
            numeric_by_section.setdefault(ch["section"], []).append({"locator": ch["locator"], "tokens": ", ".join(nums[:12])})
        if NORMS_CUE_RE.search(ch["text"]):
            norms_cues.append({"locator": ch["locator"], "section": ch["section"], "excerpt": ch["text"][:200]})

    defined_ref_nums = {int(k) for k in refs_map if k.isdigit()}
    orphan_citations = sorted(cited_nums - defined_ref_nums) if defined_ref_nums else sorted(cited_nums)
    uncited_references = sorted(defined_ref_nums - cited_nums)

    inspection = {
        "case_id": case_data.get("case_id", ""),
        "task_excerpt": task_text[:1000],
        "output_contract": case_data.get("output_contract", {}),
        "review_facets": case_data.get("review_facets", []),
        "materials_count": len(files_meta),
        "files": files_meta,
        "extraction_warnings": scanned_warnings,
        "has_incomplete_extraction": bool(scanned_warnings) or len(files_meta) == 0,
        "citation_audit": {
            "in_text_numeric_citations": sorted(cited_nums),
            "defined_reference_numbers": sorted(defined_ref_nums),
            "orphan_numeric_citations": orphan_citations,
            "uncited_references": uncited_references,
            "author_year_citations_count": len(author_year_cites),
            "author_year_citations_sample": author_year_cites[:25],
            "dois_detected": sorted(dois_found),
            "references_count": len(refs_map),
        },
        "source_reliability_cues": reliability_cues[:40],
        "numeric_mentions_by_section": numeric_by_section,
        "norms_cues": norms_cues[:25],
    }
    source_index = {
        "case_id": case_data.get("case_id", ""),
        "files": files_meta,
        "references": refs_map,
        "chunks": chunks,
    }
    return inspection, source_index


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspector for citation & fact verification cases.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/inspection.json"))
    parser.add_argument("--index-out", type=Path, default=None)
    args = parser.parse_args()

    if not args.case_json.exists():
        print(f"ERROR: case.json not found: {args.case_json}", file=sys.stderr)
        return 1

    inspection, source_index = inspect_case(args.case_json, args.task_md, args.input_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")

    idx_path = args.index_out or (args.out.parent / "source_index.json")
    idx_path.write_text(json.dumps(source_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[INSPECT_OK] case_id={inspection['case_id']} files={inspection['materials_count']} chunks={len(source_index['chunks'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
