#!/usr/bin/env python3
"""
10-point deterministic validator for product-arena-03-429cc14d
(Citation & Reference Management).

Checks:
1. case_id exact match
2. output_contract required files & fields
3. Top-level keys & allowed status
4. Placeholder & false-online-verification guardrail
5. Library deduplication arithmetic conservation (raw - merged == canonical)
6. Anti-false-merge & deduplication explanation completeness
7. Bidirectional body-to-bibliography sync & sequential 1..N continuity (no dangling or gap)
8. Claim-level citation consistency checks (support_status & evidence_basis)
9. Evidence verbatim_excerpt grounding in local corpus
10. Uncertainty honesty when dangling, missing_fulltext, or fabricated/unverified items exist
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_SUPPORT = {"supported", "weak_or_partial", "mismatch", "missing_fulltext", "fabricated_or_unverified"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_ONLINE_RE = re.compile(
    r"(?:verified live via crossref api|checked online pubmed database|live cnki lookup confirmed)",
    re.I,
)
NUMERIC_MARKER_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".bib", ".ris", ".txt", ".md", ".tex", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def expand_nums(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b and b - a <= 100:
                out.extend(range(a, b + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


def validate(
    case_json_path: Path,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}

    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id match
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract compliance
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            ftype = spec.get("type")
            fval = spec.get("value")
            if ftype == "path" and fval:
                target_file = out_dir / str(fval)
                if not target_file.exists() or target_file.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {fval}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level keys & status
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder & false online verification ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")
    if FALSE_ONLINE_RE.search(raw_dump):
        errors.append("Output claims live remote database verification in offline evaluation")

    # 5. Library deduplication arithmetic conservation
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    for rk in (
        "library_summary",
        "deduplication_log",
        "numbering_sync_map",
        "claim_citation_links",
        "formatted_bibliography",
        "updated_manuscript_text",
        "anomalies_and_fabricated_checks",
    ):
        if rk not in body:
            errors.append(f"result missing required field '{rk}'")

    lib = body.get("library_summary", {})
    if isinstance(lib, dict):
        for k in ("raw_entry_count", "merged_duplicate_count", "canonical_entry_count", "cited_count", "uncited_count", "dangling_citation_count"):
            if not isinstance(lib.get(k), int) or lib[k] < 0:
                errors.append(f"library_summary.{k} must be a non-negative integer")
        if all(isinstance(lib.get(k), int) for k in ("raw_entry_count", "merged_duplicate_count", "canonical_entry_count")):
            if lib["raw_entry_count"] - lib["merged_duplicate_count"] != lib["canonical_entry_count"]:
                errors.append("Library arithmetic mismatch: raw_entry_count - merged_duplicate_count != canonical_entry_count")
        if all(isinstance(lib.get(k), int) for k in ("cited_count", "uncited_count", "canonical_entry_count")):
            if lib["cited_count"] + lib["uncited_count"] != lib["canonical_entry_count"]:
                errors.append("Library arithmetic mismatch: cited_count + uncited_count != canonical_entry_count")

    # 6. Deduplication log completeness
    dedup = body.get("deduplication_log", [])
    if isinstance(dedup, list) and isinstance(lib.get("merged_duplicate_count"), int):
        merged_total = sum(len(d.get("merged_from_ids", [])) for d in dedup if isinstance(d, dict))
        if merged_total != lib["merged_duplicate_count"]:
            errors.append(f"deduplication_log merged ID count ({merged_total}) != merged_duplicate_count ({lib['merged_duplicate_count']})")
        for idx, d in enumerate(dedup):
            if not isinstance(d, dict) or not str(d.get("merge_reason", "")).strip() or not d.get("kept_id"):
                errors.append(f"deduplication_log[{idx}] missing kept_id or merge_reason")

    # 7. Bidirectional body-to-bibliography sync & sequential continuity
    ms_text = str(body.get("updated_manuscript_text", ""))
    bib = body.get("formatted_bibliography", [])
    bib_nums = {b.get("number") for b in bib if isinstance(b, dict) and isinstance(b.get("number"), int)}
    if isinstance(bib, list) and isinstance(lib.get("canonical_entry_count"), int):
        if len(bib) != lib["canonical_entry_count"]:
            errors.append(f"formatted_bibliography length ({len(bib)}) != canonical_entry_count ({lib['canonical_entry_count']})")

    in_text_nums: list[int] = []
    for m in NUMERIC_MARKER_RE.finditer(ms_text):
        in_text_nums.extend(expand_nums(m.group(1)))
    if in_text_nums:
        seen_order: list[int] = []
        for n in in_text_nums:
            if n not in bib_nums:
                errors.append(f"In-text citation [{n}] has no matching entry in formatted_bibliography")
            if n not in seen_order:
                seen_order.append(n)
        expected_seq = list(range(1, len(seen_order) + 1))
        if seen_order != expected_seq:
            errors.append(f"Numeric citations in updated_manuscript_text are not sequential 1..N in first-appearance order: got {seen_order}, expected {expected_seq}")

    # 8. Claim-level citation links validation
    claims = body.get("claim_citation_links", [])
    if isinstance(claims, list):
        for idx, cl in enumerate(claims):
            if not isinstance(cl, dict):
                errors.append(f"claim_citation_links[{idx}] must be an object")
                continue
            if cl.get("support_status") not in ALLOWED_SUPPORT:
                errors.append(f"claim_citation_links[{idx}] invalid support_status {cl.get('support_status')!r}")
            for req in ("claim_id", "claim_text", "evidence_basis"):
                if not str(cl.get(req, "")).strip():
                    errors.append(f"claim_citation_links[{idx}] missing non-empty '{req}'")

    # Cross-check against deterministic audit JSON if provided
    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        exp_raw = audit_data.get("library_summary", {}).get("raw_entry_count")
        if isinstance(exp_raw, int) and isinstance(lib.get("raw_entry_count"), int) and lib["raw_entry_count"] != exp_raw:
            errors.append(f"raw_entry_count ({lib['raw_entry_count']}) diverges from audited library ({exp_raw})")

    # 9. Evidence grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus(input_dir or case_json_path.parent, audit_data)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{idx}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/audit corpus")

    # 10. Uncertainty honesty when dangling/mismatch/fabricated references exist
    has_bad_claim = any(
        isinstance(c, dict) and c.get("support_status") in ("mismatch", "missing_fulltext", "fabricated_or_unverified")
        for c in (claims if isinstance(claims, list) else [])
    )
    dangling_c = lib.get("dangling_citation_count", 0) if isinstance(lib, dict) else 0
    unc = res.get("uncertainties", [])
    if (dangling_c > 0 or has_bad_claim) and status == "success" and (not isinstance(unc, list) or len(unc) == 0):
        errors.append("status cannot be 'success' with empty uncertainties when dangling citations or unsupported/mismatched claims exist")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate citation & reference result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.audit_json) if args.audit_json else None,
        Path(args.out_dir),
        Path(args.input_dir) if args.input_dir else None,
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
