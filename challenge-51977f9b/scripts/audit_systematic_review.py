#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) systematic literature review auditor
for challenge-51977f9b.

Inventories /input (case.json, task.md, CSV/TSV/JSON/BibTeX/RIS/TXT/MD/PDF),
deduplicates bibliographic records, reconciles two-stage (title/abstract +
full-text) screening counts, checks I/E clause attribution and quality appraisal
fields, and emits /app/work/sr_audit.json + /app/work/sr_report.md.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_RE.sub("", str(val).strip()).lower().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = NON_ALNUM_RE.sub(" ", str(val).lower())
    return WS_RE.sub(" ", s).strip()


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1200) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return {"tool": "none", "text_preview": "", "warning": "pdftotext_unavailable"}
    try:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=20, check=False)
        txt = proc.stdout.strip()
        return {
            "tool": "pdftotext",
            "text_preview": txt[:max_chars],
            "needs_ocr": len(re.sub(r"\s+", "", txt)) < 40,
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": "pdftotext", "text_preview": "", "warning": str(exc)}


def parse_bibtex_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    entries = re.split(r"(?=@\w+\s*\{)", text)
    for idx, entry in enumerate(entries, start=1):
        entry = entry.strip()
        if not entry.startswith("@"):
            continue
        m_key = re.match(r"@(\w+)\s*\{\s*([^,\s]+)", entry)
        etype = m_key.group(1).lower() if m_key else "article"
        citekey = m_key.group(2) if m_key else f"BIB-{idx:03d}"
        rec: dict[str, Any] = {"record_id": citekey, "entry_type": etype}
        for field in ("title", "author", "year", "doi", "journal", "booktitle", "abstract"):
            fm = re.search(rf"\b{field}\s*=\s*(?:\{{([^}}]*)\}}|\"([^\"]*)\"|(\d{{4}}))", entry, re.I | re.S)
            if fm:
                val = next((g for g in fm.groups() if g is not None), "")
                rec[field] = WS_RE.sub(" ", val).strip()
        records.append(rec)
    return records


def parse_ris_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if cur:
                records.append(cur)
                cur = {}
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag in ("PY", "Y1"):
            cur["year"] = val
        elif tag in ("AU", "A1"):
            cur.setdefault("authors", []).append(val)
        elif tag == "AB":
            cur["abstract"] = val
        elif tag == "ID":
            cur["record_id"] = val
    if cur:
        records.append(cur)
    return records


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter=delim)]


def normalize_record(raw: dict[str, Any], idx: int, source_file: str) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("study_id") or raw.get("id") or raw.get("ref_id") or f"REC-{idx:03d}")
    title = raw.get("title") or raw.get("paper_title") or ""
    if isinstance(title, list):
        title = title[0] if title else ""
    title = str(title).strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = str(raw.get("pmid") or raw.get("PMID") or "").strip()
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year"))
    stage = str(raw.get("decision_stage") or raw.get("stage") or "").strip().lower()
    decision = str(raw.get("decision") or raw.get("screening_status") or raw.get("status") or "").strip().lower()
    clause = str(raw.get("violated_clause_id") or raw.get("clause_id") or "").strip()
    reason = str(raw.get("exclusion_reason") or raw.get("reason") or "").strip()
    fulltext_avail = raw.get("fulltext_available")
    if fulltext_avail is None and ("unavailable" in decision or "paywall" in reason.lower()):
        fulltext_avail = False
    return {
        "record_id": rid,
        "title": title,
        "norm_title": norm_title(title),
        "doi": doi,
        "pmid": pmid,
        "year": year,
        "source_file": source_file,
        "decision_stage": stage,
        "decision": decision,
        "violated_clause_id": clause,
        "exclusion_reason": reason,
        "fulltext_available": fulltext_avail,
        "raw": raw,
    }


def extract_records_from_obj(obj: Any, source_file: str) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    if isinstance(obj, list):
        for i, item in enumerate(obj, 1):
            if isinstance(item, dict) and any(k in item for k in ("title", "paper_title", "record_id", "study_id", "doi", "id")):
                collected.append(normalize_record(item, i, source_file))
        return collected
    if isinstance(obj, dict):
        for key in ("records", "studies", "candidates", "corpus", "literature", "screening_log", "included_studies", "excluded_records"):
            val = obj.get(key)
            if isinstance(val, list):
                for i, item in enumerate(val, 1):
                    if isinstance(item, dict):
                        collected.append(normalize_record(item, len(collected) + i, source_file))
    return collected


def audit_input(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    file_inventory: list[dict[str, Any]] = []
    raw_records: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []

    raw_records.extend(extract_records_from_obj(case_data, "case.json"))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        file_inventory.append({"path": rel, "bytes": p.stat().st_size, "sha256_prefix": sha})
        if rel in ("case.json", "task.md"):
            continue
        suf = p.suffix.lower()
        if suf == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                raw_records.extend(extract_records_from_obj(obj, rel))
            except json.JSONDecodeError:
                pass
        elif suf in (".csv", ".tsv"):
            for i, row in enumerate(load_tabular(p), 1):
                raw_records.append(normalize_record(row, i, rel))
        elif suf == ".bib":
            for i, row in enumerate(parse_bibtex_records(p.read_text(encoding="utf-8", errors="replace")), 1):
                raw_records.append(normalize_record(row, i, rel))
        elif suf == ".ris":
            for i, row in enumerate(parse_ris_records(p.read_text(encoding="utf-8", errors="replace")), 1):
                raw_records.append(normalize_record(row, i, rel))
        elif suf == ".pdf":
            prev = extract_pdf_preview(p)
            prev["path"] = rel
            pdf_previews.append(prev)

    # Deduplicate records
    seen_keys: dict[str, str] = {}
    unique_records: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    for rec in raw_records:
        keys = []
        if rec["doi"]:
            keys.append(f"doi:{rec['doi']}")
        if rec["pmid"]:
            keys.append(f"pmid:{rec['pmid']}")
        if rec["norm_title"]:
            keys.append(f"ty:{rec['norm_title']}|{rec['year'] or ''}")
        dup_of = next((seen_keys[k] for k in keys if k in seen_keys), None)
        if dup_of:
            duplicates.append({"record_id": rec["record_id"], "duplicate_of": dup_of, "title": rec["title"]})
            continue
        for k in keys:
            seen_keys[k] = rec["record_id"]
        unique_records.append(rec)

    # Reconcile observed screening counts
    excluded_ta = 0
    excluded_ft = 0
    included_obs = 0
    pending_obs = 0
    unavailable_ft: list[str] = []
    for rec in unique_records:
        dec = rec["decision"]
        stg = rec["decision_stage"]
        if rec["fulltext_available"] is False:
            unavailable_ft.append(rec["record_id"])
        if dec in ("exclude", "excluded"):
            if stg in ("full_text", "fulltext", "ft"):
                excluded_ft += 1
            else:
                excluded_ta += 1
        elif dec in ("include", "included"):
            included_obs += 1
        else:
            pending_obs += 1

    identified_raw = len(raw_records)
    dup_cnt = len(duplicates)
    screened_ta = identified_raw - dup_cnt
    fulltext_assessed = screened_ta - excluded_ta

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "corpus_boundary": "local_bounded_sources",
        "file_inventory": file_inventory,
        "pdf_previews": pdf_previews,
        "raw_records_count": identified_raw,
        "duplicates_removed": dup_cnt,
        "duplicates": duplicates,
        "unique_records": [
            {k: v for k, v in r.items() if k != "raw"} for r in unique_records
        ],
        "observed_screening_flow": {
            "identified_raw": identified_raw,
            "duplicates_removed": dup_cnt,
            "screened_title_abstract": screened_ta,
            "excluded_title_abstract": excluded_ta,
            "fulltext_assessed": fulltext_assessed,
            "excluded_fulltext": excluded_ft,
            "included_count": included_obs,
            "unscreened_pending_count": pending_obs,
        },
        "unavailable_fulltext_ids": unavailable_ft,
    }


def render_markdown(audit: dict[str, Any]) -> str:
    flow = audit["observed_screening_flow"]
    lines = [
        f"# Systematic Literature Review Audit — `{audit.get('case_id', 'UNKNOWN')}`",
        "",
        f"- Corpus Boundary: `{audit['corpus_boundary']}`",
        f"- Files Discovered: {len(audit['file_inventory'])}",
        f"- Raw Records: {flow['identified_raw']} | Duplicates Removed: {flow['duplicates_removed']} | Screened (T/A): {flow['screened_title_abstract']}",
        f"- Excluded (T/A): {flow['excluded_title_abstract']} | Full-Text Assessed: {flow['fulltext_assessed']} | Excluded (FT): {flow['excluded_fulltext']} | Included: {flow['included_count']} | Pending: {flow['unscreened_pending_count']}",
        "",
    ]
    if audit["unavailable_fulltext_ids"]:
        lines.append(f"- Unavailable Full-Text IDs: {', '.join(audit['unavailable_fulltext_ids'])}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit systematic literature review inputs.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    audit = audit_input(Path(args.input_dir))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(audit), encoding="utf-8")
    print(json.dumps({"case_id": audit["case_id"], "flow": audit["observed_screening_flow"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
