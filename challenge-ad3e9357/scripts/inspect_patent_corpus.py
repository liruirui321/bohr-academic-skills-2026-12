#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) patent corpus & technical literature inspector
for challenge-ad3e9357.

Normalizes patent identifiers (US/WO/EP/CN/JP/KR), separates application/publication/
grant/priority roles, extracts PDF facsimile pages via pdftotext/pdfinfo (with pure-stdlib
fallback), detects low-text or merged-OCR boundaries (e.g., USPTO facsimiles & WO merged
OCR docs), catalogs scientific comparison papers, and enforces unknown current official
legal status when live official registry data is absent.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import zlib
from pathlib import Path
from typing import Any

KIND_ROLE_MAP = {
    "A": "publication",
    "A1": "publication",
    "A2": "publication",
    "A3": "publication",
    "A8": "publication",
    "A9": "publication",
    "B": "grant",
    "B1": "grant",
    "B2": "grant",
    "C": "grant",
    "C1": "grant",
    "U": "grant",
    "U1": "publication",
}

PATENT_ID_RE = re.compile(
    r"\b(US|WO|EP|CN|JP|KR)\s*[-]?\s*(\d{4}/?\d{5,7}|\d{6,13})(?:\s*[-]?\s*([ABCU]\d?))?\b",
    re.I,
)
APP_NO_RE = re.compile(r"\b(?:PCT/[A-Z]{2}\d{4}/\d{5,6}|US\s*\d{2}/\d{3},?\d{3}|EP\d{8}\.\d|CN\d{12}\.[\dX])\b", re.I)
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")


def normalize_patent_number(raw: str, explicit_role: str = "") -> dict[str, Any]:
    s = (raw or "").strip()
    if not s:
        return {
            "raw_number": raw,
            "canonical_id": "",
            "country_code": "",
            "serial": "",
            "kind_code": "",
            "number_role": "unknown",
            "valid_format": False,
        }
    if APP_NO_RE.search(s):
        canon = re.sub(r"[\s,]+", "", s).upper()
        cc = canon[:2] if canon[:2].isalpha() else "PCT"
        return {
            "raw_number": raw,
            "canonical_id": canon,
            "country_code": cc,
            "serial": canon,
            "kind_code": "",
            "number_role": explicit_role or "application",
            "valid_format": True,
        }

    m = PATENT_ID_RE.search(s.upper())
    if not m:
        return {
            "raw_number": raw,
            "canonical_id": re.sub(r"\s+", "", s).upper(),
            "country_code": "",
            "serial": "",
            "kind_code": "",
            "number_role": explicit_role or "unknown",
            "valid_format": False,
        }
    cc = m.group(1).upper()
    serial = m.group(2).replace("/", "")
    kind = (m.group(3) or "").upper()
    canon = f"{cc}{serial}{kind}"
    inferred_role = KIND_ROLE_MAP.get(kind, "")
    if not inferred_role:
        if cc == "US" and len(serial) >= 10:
            inferred_role = "publication"
        elif cc == "US" and 6 <= len(serial) <= 8:
            inferred_role = "grant"
        elif cc == "WO":
            inferred_role = "publication"
        else:
            inferred_role = "unknown"
    role = explicit_role if explicit_role in ("application", "publication", "grant", "priority") else inferred_role
    role_conflict = bool(explicit_role and inferred_role != "unknown" and explicit_role != inferred_role)
    return {
        "raw_number": raw,
        "canonical_id": canon,
        "country_code": cc,
        "serial": serial,
        "kind_code": kind,
        "number_role": role,
        "inferred_role_from_kind": inferred_role,
        "role_conflict": role_conflict,
        "valid_format": True,
    }


def _stdlib_pdf_pages(pdf_path: Path) -> list[str]:
    raw = pdf_path.read_bytes()
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
    texts: list[str] = []
    for st in streams:
        data = st
        try:
            data = zlib.decompress(st)
        except zlib.error:
            pass
        # Extract literal strings inside (...) Tj / TJ
        lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
        if lits:
            joined = " ".join(x.decode("latin-1", errors="replace").replace("\\(", "(").replace("\\)", ")") for x in lits)
            if joined.strip():
                texts.append(joined)
    return texts if texts else [""]


def extract_pdf_pages(pdf_path: Path, min_chars: int = 40) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    pages: list[dict[str, Any]] = []
    method = "stdlib_fallback"
    raw_pages: list[str] = []

    if pdftotext:
        try:
            proc = subprocess.run(
                [pdftotext, str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            if proc.returncode == 0:
                method = "pdftotext"
                raw_pages = proc.stdout.split("\f")
                if len(raw_pages) > 1 and not raw_pages[-1].strip():
                    raw_pages = raw_pages[:-1]
        except (OSError, subprocess.TimeoutExpired):
            raw_pages = []

    if not raw_pages:
        raw_pages = _stdlib_pdf_pages(pdf_path)

    needs_ocr_pages: list[int] = []
    garbled_pages: list[int] = []
    for idx, txt in enumerate(raw_pages, start=1):
        clean_len = len(re.sub(r"\s+", "", txt))
        has_cid = bool(CID_PUA_RE.search(txt))
        needs_ocr = clean_len < min_chars
        if needs_ocr:
            needs_ocr_pages.append(idx)
        if has_cid:
            garbled_pages.append(idx)
        pages.append({
            "page": idx,
            "char_count": clean_len,
            "needs_ocr": needs_ocr,
            "has_garbled_glyphs": has_cid,
            "text_preview": txt.strip()[:600],
        })

    return {
        "source_document_id": pdf_path.name,
        "page_count": len(pages),
        "extraction_method": method,
        "needs_ocr_pages": needs_ocr_pages,
        "garbled_pages": garbled_pages,
        "pages": pages,
    }


def inspect_corpus(input_dir: Path, min_chars: int = 40) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    normalized_patents: list[dict[str, Any]] = []
    patent_records: list[dict[str, Any]] = []
    tech_papers: list[dict[str, Any]] = []
    pdf_docs: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    files_inventory: list[dict[str, Any]] = []

    # Check inline records in case.json
    for key in ("patent_records", "patents", "records"):
        if isinstance(case_data.get(key), list):
            patent_records.extend([r for r in case_data[key] if isinstance(r, dict)])
    for key in ("scientific_papers", "technical_literature", "comparison_papers"):
        if isinstance(case_data.get(key), list):
            tech_papers.extend([r for r in case_data[key] if isinstance(r, dict)])

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                if isinstance(obj.get("patents"), list):
                    patent_records.extend([x for x in obj["patents"] if isinstance(x, dict)])
                elif isinstance(obj.get("records"), list):
                    patent_records.extend([x for x in obj["records"] if isinstance(x, dict)])
                elif any(k in obj for k in ("publication_number", "patent_number", "grant_number", "application_number")):
                    patent_records.append(obj)
                elif any(k in obj for k in ("doi", "journal", "paper_id")):
                    tech_papers.append(obj)
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict):
                        if any(k in item for k in ("publication_number", "patent_number", "grant_number", "application_number")):
                            patent_records.append(item)
                        else:
                            tech_papers.append(item)
        elif ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh, delimiter=delim):
                    if any(k in row for k in ("publication_number", "patent_number", "grant_number", "application_number")):
                        patent_records.append(dict(row))
                    else:
                        tech_papers.append(dict(row))
        elif ext == ".pdf":
            parsed = extract_pdf_pages(p, min_chars=min_chars)
            pdf_docs.append(parsed)
            if parsed["needs_ocr_pages"] or parsed["garbled_pages"]:
                uncertainties.append({
                    "issue_type": "ocr_boundary_retained",
                    "source_document_id": p.name,
                    "description": f"PDF {p.name} has low-text pages {parsed['needs_ocr_pages']} and garbled pages {parsed['garbled_pages']}; OCR boundary retained without guessing text.",
                    "manual_review_target": f"{p.name} pages {parsed['needs_ocr_pages'] or parsed['garbled_pages']}",
                })
            # Extract patent IDs mentioned in extracted text
            full_txt = " ".join(pg["text_preview"] for pg in parsed["pages"])
            for m in PATENT_ID_RE.finditer(full_txt):
                normalized_patents.append(normalize_patent_number(m.group(0)))

    # Normalize structured patent records
    legal_status_audit: list[dict[str, Any]] = []
    for rec in patent_records:
        for field, role in (
            ("publication_number", "publication"),
            ("grant_number", "grant"),
            ("application_number", "application"),
            ("priority_number", "priority"),
            ("patent_number", ""),
        ):
            val = rec.get(field)
            if val:
                normed = normalize_patent_number(str(val), explicit_role=role)
                normalized_patents.append(normed)
                if normed.get("role_conflict"):
                    uncertainties.append({
                        "issue_type": "number_role_conflict",
                        "description": f"Number {val!r} supplied under field '{field}' conflicts with kind code role {normed['inferred_role_from_kind']!r}.",
                        "manual_review_target": f"patent:{val}",
                    })

        primary_id = str(
            rec.get("grant_number")
            or rec.get("publication_number")
            or rec.get("patent_number")
            or rec.get("application_number")
            or "UNKNOWN"
        )
        canon = normalize_patent_number(primary_id)["canonical_id"] or primary_id
        has_live = bool(rec.get("live_official_registry_verified"))
        legal_status_audit.append({
            "canonical_id": canon,
            "current_official_legal_status": str(rec.get("current_official_legal_status")) if has_live else "unknown",
            "observed_historical_status": str(rec.get("observed_status") or rec.get("legal_status") or "unspecified"),
            "observed_date": rec.get("observed_status_date") or rec.get("status_date") or None,
            "status_source": str(rec.get("status_source") or rec.get("source") or "local_corpus_snapshot"),
            "access_tier": str(rec.get("access_tier") or "green"),
        })

    # Deduplicate normalized_patents by (canonical_id, number_role)
    dedup_patents: list[dict[str, Any]] = []
    seen = set()
    for np in normalized_patents:
        key = (np["canonical_id"], np["number_role"])
        if np["canonical_id"] and key not in seen:
            seen.add(key)
            dedup_patents.append(np)

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1000],
        "corpus_boundary": {
            "finite_local_corpus": True,
            "current_official_legal_status_live_checked": False,
            "observed_links_exhaustive_family": False,
            "equal_claim_scope_assumed": False,
        },
        "files_inventory": files_inventory,
        "normalized_patents": dedup_patents,
        "legal_status_audit": legal_status_audit,
        "technical_papers": tech_papers,
        "pdf_documents": pdf_docs,
        "uncertainties": uncertainties,
    }


def render_markdown(idx: dict[str, Any]) -> str:
    lines = [
        f"# Patent & Technical Literature Index (`{idx['case_id']}`)",
        "",
        f"- Normalized patent identifiers: **{len(idx['normalized_patents'])}**",
        f"- PDF facsimiles/documents: **{len(idx['pdf_documents'])}** | Technical papers: **{len(idx['technical_papers'])}**",
        f"- Legal status boundary: `current_official_legal_status_live_checked={idx['corpus_boundary']['current_official_legal_status_live_checked']}`",
        "",
        "## Normalized Patent Numbers",
        "| Canonical ID | Country | Role | Kind | Raw |",
        "| --- | --- | --- | --- | --- |",
    ]
    for p in idx["normalized_patents"]:
        lines.append(f"| {p['canonical_id']} | {p['country_code']} | {p['number_role']} | {p['kind_code']} | {p['raw_number']} |")
    lines.extend(["", "## PDF OCR & Facsimile Audit"])
    for d in idx["pdf_documents"]:
        lines.append(
            f"- `{d['source_document_id']}`: pages={d['page_count']}, method={d['extraction_method']}, needs_ocr={d['needs_ocr_pages']}, garbled={d['garbled_pages']}"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect finite patent corpus, PDF facsimiles, and technical literature.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--min-chars", type=int, default=40)
    args = parser.parse_args()

    res = inspect_corpus(Path(args.input_dir), min_chars=args.min_chars)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "normalized_patents": len(res["normalized_patents"]), "pdfs": len(res["pdf_documents"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
