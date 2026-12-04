#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-bace1c46
(Literature Research Quality Appraisal & Source-Bound Audit).

Validates:
1. case_id exact match & output_contract compliance
2. Top-level keys & allowed status enum
3. Source provenance boundary (live_remote_coverage honest offline flag + incremental import separation)
4. Every appraised document covers all 4 required dimension groups
5. Every dimension item uses valid rob_status enum
6. Anti-hallucination abstention gate: abstract_only / metadata_only docs cannot have non-insufficient full-text judgments
7. Transparent grade aggregation (overall_grade + non-empty grade_rationale)
8. Verbatim source-grounded evidence excerpts
9. Anti-live-remote / global-novelty / latest-publication fabrication ban
10. Placeholder ban
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
REQUIRED_DIM_GROUPS = {"study_design", "evidence_sufficiency", "risk_of_bias", "reporting_completeness"}
ALLOWED_ROB = {"definitely_present", "probably_present", "no_indication", "insufficient_evidence"}
ALLOWED_GRADES = {"high", "moderate", "low", "critical_flaw", "cannot_determine"}
FULLTEXT_DEPENDENT_GROUPS = {"evidence_sufficiency", "risk_of_bias", "reporting_completeness"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FORBIDDEN_GLOBAL_RE = re.compile(
    r"(?:verified live remote coverage|100% global literature coverage|globally novel with no prior papers|all latest \d{4} publications worldwide)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, inv_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if inv_data:
        chunks.append(json.dumps(inv_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".xml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    inv_json_path: Path | None,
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

    # 1. case_id & output_contract
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing/empty file: {spec['value']}")
                elif fname not in res and fname not in res.get("result", {}):
                    errors.append(f"output_contract missing field: {fname}")

    # 2. Top-level keys & status
    for k in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            errors.append(f"Missing top-level field '{k}'")
    if res.get("status") not in ALLOWED_STATUS:
        errors.append(f"Invalid status {res.get('status')!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 3. Placeholder & forbidden global/live claims
    dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(dump):
        errors.append("Output contains forbidden placeholder text")
    if FORBIDDEN_GLOBAL_RE.search(dump):
        errors.append("Output makes unverified live-remote or global-novelty claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    # 4. Source provenance boundary
    spb = body.get("source_provenance_boundary", {})
    if not isinstance(spb, dict) or spb.get("live_remote_coverage") != "not_checked_offline":
        errors.append("source_provenance_boundary.live_remote_coverage must be 'not_checked_offline'")
    if spb.get("incremental_imports_separated") is not True:
        errors.append("source_provenance_boundary.incremental_imports_separated must be true")

    # 5. Inventory lookup for abstention checks
    inv_data = json.loads(inv_json_path.read_text(encoding="utf-8")) if inv_json_path and inv_json_path.exists() else None
    inv_avail: dict[str, str] = {}
    if inv_data:
        for d in inv_data.get("documents", []):
            inv_avail[str(d.get("doc_id", ""))] = str(d.get("text_availability", ""))

    # 6. Appraisals validation
    appraisals = body.get("appraisals", [])
    if res.get("status") in ("success", "partial") and (not isinstance(appraisals, list) or not appraisals):
        errors.append("appraisals must be non-empty for success/partial status")

    for idx, app in enumerate(appraisals if isinstance(appraisals, list) else []):
        if not isinstance(app, dict):
            errors.append(f"appraisals[{idx}] must be an object")
            continue
        did = str(app.get("doc_id", ""))
        avail = inv_avail.get(did) or str(app.get("text_availability", ""))
        grade = app.get("overall_grade")
        if grade not in ALLOWED_GRADES:
            errors.append(f"appraisals[{idx}] ({did}) invalid overall_grade {grade!r}")
        if not isinstance(app.get("grade_rationale"), str) or not app.get("grade_rationale", "").strip():
            errors.append(f"appraisals[{idx}] ({did}) missing grade_rationale (isolated grade prohibited)")

        dims = app.get("dimensions", [])
        if not isinstance(dims, list) or not dims:
            errors.append(f"appraisals[{idx}] ({did}) dimensions must be non-empty")
            continue

        seen_groups: set[str] = set()
        for d_idx, dim in enumerate(dims):
            if not isinstance(dim, dict):
                errors.append(f"appraisals[{idx}].dimensions[{d_idx}] must be an object")
                continue
            grp = str(dim.get("dimension_group", ""))
            rob = dim.get("rob_status")
            seen_groups.add(grp)
            if rob not in ALLOWED_ROB:
                errors.append(f"{did}.dimensions[{d_idx}] invalid rob_status {rob!r}")
            # Abstention check for abstract_only / metadata_only docs
            if avail in ("abstract_only", "metadata_only", "unreadable") and grp in FULLTEXT_DEPENDENT_GROUPS:
                if rob != "insufficient_evidence":
                    errors.append(
                        f"Abstention violation on {did} (availability={avail}): {grp} claimed rob_status={rob!r} without full text"
                    )
            if rob != "insufficient_evidence" and not dim.get("evidence_locator"):
                errors.append(f"{did}.dimensions[{d_idx}] non-insufficient judgment missing evidence_locator")

        missing_groups = REQUIRED_DIM_GROUPS - seen_groups
        if missing_groups:
            errors.append(f"appraisals[{idx}] ({did}) missing required dimension groups: {sorted(missing_groups)}")

        if avail in ("abstract_only", "metadata_only", "unreadable") and grade in ("high", "moderate"):
            errors.append(f"Abstention violation on {did}: cannot assign grade={grade!r} when text_availability={avail!r}")

    # 7. Evidence verbatim grounding
    corpus = collect_corpus_strings(input_dir, inv_data)
    ev_list = res.get("evidence", [])
    if res.get("status") in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list):
        errors.append("evidence must be non-empty")
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict) or not ev.get("source_document_id") or not ev.get("locator"):
            errors.append(f"evidence[{idx}] missing source_document_id or locator")
            continue
        ex = str(ev.get("verbatim_excerpt", ""))
        if not ex.strip():
            errors.append(f"evidence[{idx}] empty verbatim_excerpt")
        elif corpus and norm_cmp(ex) not in corpus:
            errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local corpus: {ex[:80]!r}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate quality appraisal outputs for challenge-bace1c46.")
    ap.add_argument("--case-json", required=True, type=Path)
    ap.add_argument("--inventory-json", required=False, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--input-dir", required=False, type=Path)
    ap.add_argument("--out", required=False, type=Path)
    args = ap.parse_args()

    in_dir = args.input_dir or args.case_json.parent
    report = validate(args.case_json, args.inventory_json, args.out_dir, in_dir)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
