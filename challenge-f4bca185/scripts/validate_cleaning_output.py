#!/usr/bin/env python3
"""
Deterministic output & provenance validator for challenge-f4bca185
(Literature & Bibliographic Data Cleaning & Standardization).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_CONV_STATUS = {"converted", "already_canonical", "missing", "unknown_unit", "non_numeric"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
CANON_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
CANON_PMID_RE = re.compile(r"^\d{5,10}$")
VALID_RAW_YEAR_RE = re.compile(r"^(?:1[4-9]\d{2}|20\d{2}|2100)(?:[a-z]|[/-]\d{1,2}(?:[/-]\d{1,2})?)?$", re.I)
BLOCKING_ISSUE_TYPES = {
    "unknown_unit",
    "scientific_conflict",
    "invalid_year",
    "invalid_doi",
    "invalid_pmid",
    "identifier_conflict",
    "encoding_artifact",
    "non_numeric_value",
    "unreadable_input_file",
}


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_norm(input_dir: Path | None, bundle_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if bundle_data:
        chunks.append(json.dumps(bundle_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".bib", ".ris"):
                try:
                    chunks.append(p.read_text(encoding="utf-8-sig", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    cleaned_bundle_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}

    case_data = json.loads(case_json_path.read_text(encoding="utf-8-sig"))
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
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 2. Top-level fields, status, placeholder ban
    for req in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req not in res:
            errors.append(f"Missing top-level field '{req}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty string")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    bundle_data = json.loads(cleaned_bundle_path.read_text(encoding="utf-8")) if (cleaned_bundle_path and cleaned_bundle_path.exists()) else None
    cleaned = body.get("cleaned_records", [])
    merged = body.get("merged_duplicates", [])
    changelog = body.get("change_log", [])
    pending = body.get("pending_review", [])

    # 3. Row identity conservation & raw value preservation against cleaned_bundle
    if bundle_data:
        expected_ids = {r["source_row_id"]: r for r in bundle_data.get("cleaned_records", [])}
        for m in bundle_data.get("merged_duplicates", []):
            expected_ids[m["dropped_source_row_id"]] = {"source_row_id": m["dropped_source_row_id"]}

        seen_out_ids = {str(r.get("source_row_id", "")) for r in cleaned if isinstance(r, dict)}
        seen_merged_ids = {str(m.get("dropped_source_row_id", "")) for m in merged if isinstance(m, dict)}
        if (seen_out_ids | seen_merged_ids) != set(expected_ids.keys()):
            errors.append("Row identity conservation failed: input source_row_ids do not match cleaned_records U merged_duplicates")

        for r in cleaned:
            if not isinstance(r, dict):
                continue
            rid = str(r.get("source_row_id", ""))
            if rid in expected_ids and "raw_value" in expected_ids[rid]:
                if r.get("raw_value") != expected_ids[rid]["raw_value"]:
                    errors.append(f"Raw value tampered on row {rid}: expected {expected_ids[rid]['raw_value']!r}, got {r.get('raw_value')!r}")

    # 3b. Count reconciliation equation
    rc = body.get("count_reconciliation")
    if isinstance(rc, dict):
        raw_c = rc.get("raw_records", 0)
        ex_d = rc.get("exact_duplicates_removed", 0)
        nm_d = rc.get("normalized_duplicates_removed", 0)
        uniq_c = rc.get("unique_records", 0)
        if not isinstance(raw_c, int) or raw_c - ex_d - nm_d != uniq_c or uniq_c != len(cleaned):
            errors.append(f"Count reconciliation mismatch: {rc} vs len(cleaned_records)={len(cleaned)}")

    # 4. Zero imputation, unknown unit quarantine, canonical DOI/PMID/year checks
    for idx, r in enumerate(cleaned):
        if not isinstance(r, dict):
            errors.append(f"cleaned_records[{idx}] must be an object")
            continue
        cs = r.get("conversion_status")
        if cs not in ALLOWED_CONV_STATUS:
            errors.append(f"cleaned_records[{idx}] invalid conversion_status {cs!r}")
        if cs == "missing" and r.get("normalized_value") is not None:
            errors.append(f"Missing-value imputation forbidden on row {r.get('source_row_id')}: normalized_value must be null")
        if cs == "unknown_unit" and r.get("normalized_value") is not None:
            errors.append(f"Unknown-unit guessing forbidden on row {r.get('source_row_id')}: normalized_value must be null")
        doi_c = r.get("doi_canonical")
        if doi_c is not None and (not isinstance(doi_c, str) or doi_c != doi_c.lower() or not CANON_DOI_RE.match(doi_c)):
            errors.append(f"Non-canonical doi_canonical on row {r.get('source_row_id')}: {doi_c!r}")
        pmid_c = r.get("pmid_canonical")
        if pmid_c is not None and (not isinstance(pmid_c, str) or not CANON_PMID_RE.match(pmid_c)):
            errors.append(f"Non-canonical pmid_canonical on row {r.get('source_row_id')}: {pmid_c!r}")
        yr_c = r.get("year_clean")
        if yr_c is not None and (not isinstance(yr_c, int) or yr_c < 1400 or yr_c > 2100):
            errors.append(f"Invalid year_clean on row {r.get('source_row_id')}: {yr_c!r}")
        yr_raw = r.get("year_raw")
        if yr_c is not None and ("year_raw" in r) and (yr_raw is None or not VALID_RAW_YEAR_RE.match(str(yr_raw).strip())):
            errors.append(f"Fabricated non-null year_clean={yr_c!r} on missing/invalid year_raw={yr_raw!r} (row {r.get('source_row_id')})")
        if bundle_data and r.get("source_row_id") in expected_ids and "year_raw" in expected_ids[r.get("source_row_id")]:
            exp_yr_raw = expected_ids[r.get("source_row_id")].get("year_raw")
            if yr_c is not None and (exp_yr_raw is None or not VALID_RAW_YEAR_RE.match(str(exp_yr_raw).strip())):
                errors.append(f"Fabricated non-null year_clean={yr_c!r} against bundle year_raw={exp_yr_raw!r} (row {r.get('source_row_id')})")

    # 5. Context-safe merge integrity
    if bundle_data:
        all_cond = {r["source_row_id"]: (r.get("condition_signature"), r.get("source_doc")) for r in bundle_data.get("cleaned_records", [])}
        for idx, m in enumerate(merged):
            if not isinstance(m, dict):
                continue
            kept = str(m.get("kept_source_row_id", ""))
            dropped = str(m.get("dropped_source_row_id", ""))
            if not str(m.get("rule_id", "")).strip():
                errors.append(f"merged_duplicates[{idx}] missing rule_id")
            if kept in all_cond and m.get("condition_signature") and m.get("condition_signature") != all_cond[kept][0]:
                errors.append(f"Cross-condition merge detected between {dropped} and {kept}")

    # 6. Rule-ID traceability in change_log
    if isinstance(changelog, list):
        for idx, ch in enumerate(changelog):
            if not isinstance(ch, dict):
                continue
            for req in ("source_row_id", "field", "rule_id"):
                if not str(ch.get(req, "")).strip():
                    errors.append(f"change_log[{idx}] missing '{req}'")

    # 7. Scientific conflict & unknown_unit honesty
    unc = res.get("uncertainties", [])
    unk_count = sum(1 for r in cleaned if isinstance(r, dict) and r.get("conversion_status") == "unknown_unit")
    if unk_count > 0 and not any(isinstance(p, dict) and p.get("issue_type") == "unknown_unit" for p in (pending if isinstance(pending, list) else [])):
        errors.append("Unknown-unit rows exist in cleaned_records but are missing from pending_review")

    if bundle_data and bundle_data.get("summary_stats", {}).get("scientific_conflict_count", 0) > 0:
        if not any(isinstance(p, dict) and p.get("issue_type") == "scientific_conflict" for p in (pending if isinstance(pending, list) else [])):
            errors.append("Scientific conflicts detected in bundle but missing from pending_review")
        if status == "success" and not unc:
            errors.append("status cannot be 'success' with empty uncertainties when scientific conflicts remain")

    # 7b. Reject forced status="success" when unresolved blocking issues exist
    if status == "success":
        found_blocking: list[str] = []
        for item in (pending if isinstance(pending, list) else []):
            if isinstance(item, dict) and item.get("issue_type") in BLOCKING_ISSUE_TYPES:
                found_blocking.append(str(item["issue_type"]))
        for item in (unc if isinstance(unc, list) else []):
            if isinstance(item, dict) and item.get("issue_type") in BLOCKING_ISSUE_TYPES:
                found_blocking.append(str(item["issue_type"]))
        if bundle_data:
            for item in bundle_data.get("pending_review", []):
                if isinstance(item, dict) and item.get("issue_type") in BLOCKING_ISSUE_TYPES:
                    found_blocking.append(str(item["issue_type"]))
        if unk_count > 0:
            found_blocking.append("unknown_unit")
        if found_blocking:
            errors.append(f"Forced status='success' rejected while unresolved errors remain: {sorted(set(found_blocking))}")

    # 8-10. Evidence verbatim grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_norm(input_dir or case_json_path.parent, bundle_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/bundle corpus")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate literature & bibliographic data cleaning outputs.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--cleaned-bundle", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.cleaned_bundle) if args.cleaned_bundle else None,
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
