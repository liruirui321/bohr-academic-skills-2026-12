#!/usr/bin/env python3
"""Deterministic output & provenance validator for challenge-f4bca185."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clean_literature_data import discover_input_dir, norm_token  # noqa: E402

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_CONV_STATUS = {"converted", "already_canonical", "missing", "unknown_unit", "non_numeric"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
CANON_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
CANON_PMID_RE = re.compile(r"^\d{5,10}$")
VALID_RAW_YEAR_RE = re.compile(r"^(?:1[4-9]\d{2}|20\d{2}|2100)(?:[a-z]|[/-]\d{1,2}(?:[/-]\d{1,2})?)?$", re.I)
BLOCKING_ISSUE_TYPES = {
    "unknown_unit", "scientific_conflict", "unit_dimension_mismatch", "invalid_year", "invalid_doi",
    "invalid_pmid", "identifier_conflict", "encoding_artifact",
    "non_numeric_value", "unreadable_input_file",
}


def collect_corpus_norm(input_dir: Path | None, bundle_data: dict[str, Any] | None) -> str:
    chunks: list[str] = [json.dumps(bundle_data, ensure_ascii=False)] if bundle_data else []
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".bib", ".ris"):
                chunks.append(p.read_text(encoding="utf-8-sig", errors="replace"))
    return norm_token(" ".join(chunks))


def validate(case_json_path: Path, cleaned_bundle_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    errors: list[str] = []
    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    case_data = json.loads(case_json_path.read_text(encoding="utf-8-sig"))
    expected_case_id, contract = case_data.get("case_id", ""), case_data.get("output_contract", {})
    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}
    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path":
                if field_name in res:
                    errors.append(f"output_contract path spec '{field_name}' copied as top-level key in result.json")
                if spec.get("required", False) and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif isinstance(spec, dict) and spec.get("required", False) and field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")
    for bad_top in ("result.json", "result_json", "cleaned_csv"):
        if bad_top in res:
            errors.append(f"Forbidden path spec key '{bad_top}' at top level of result.json")
    allowed_top = {"case_id", "result", "evidence", "status", "status_reason", "uncertainties"} | (
        {k for k, v in contract.items() if not (isinstance(v, dict) and v.get("type") == "path")} if isinstance(contract, dict) else set()
    )
    extra_top = sorted(k for k in res if k not in allowed_top)
    if extra_top:
        errors.append(f"Unexpected top-level key(s) in result.json: {extra_top}")
    allowed_files = {"result.json", "cleaned_data.csv"} | (
        {str(v.get("value")) for v in contract.values() if isinstance(v, dict) and v.get("type") == "path" and v.get("value")} if isinstance(contract, dict) else set()
    )
    sidecars = sorted(p.name for p in out_dir.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in allowed_files)
    if sidecars:
        errors.append(f"Unrequested sidecar file(s) in output dir: {sidecars}")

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

    expected_ids: dict[str, Any] = {}
    if bundle_data:
        expected_ids = {r["source_row_id"]: r for r in bundle_data.get("cleaned_records", [])}
        for m in bundle_data.get("merged_duplicates", []):
            expected_ids[m["dropped_source_row_id"]] = {"source_row_id": m["dropped_source_row_id"]}
        seen_out = {str(r.get("source_row_id", "")) for r in cleaned if isinstance(r, dict)}
        seen_merged = {str(m.get("dropped_source_row_id", "")) for m in merged if isinstance(m, dict)}
        if (seen_out | seen_merged) != set(expected_ids.keys()):
            errors.append("Row identity conservation failed: input source_row_ids do not match cleaned_records U merged_duplicates")
        for r in cleaned:
            if isinstance(r, dict):
                rid = str(r.get("source_row_id", ""))
                if rid in expected_ids and "raw_value" in expected_ids[rid] and r.get("raw_value") != expected_ids[rid]["raw_value"]:
                    errors.append(f"Raw value tampered on row {rid}: expected {expected_ids[rid]['raw_value']!r}, got {r.get('raw_value')!r}")

    rc = body.get("count_reconciliation")
    if isinstance(rc, dict):
        raw_c, ex_d, nm_d, uniq_c = rc.get("raw_records", 0), rc.get("exact_duplicates_removed", 0), rc.get("normalized_duplicates_removed", 0), rc.get("unique_records", 0)
        if not isinstance(raw_c, int) or raw_c - ex_d - nm_d != uniq_c or uniq_c != len(cleaned):
            errors.append(f"Count reconciliation mismatch: {rc} vs len(cleaned_records)={len(cleaned)}")

    for idx, r in enumerate(cleaned):
        if not isinstance(r, dict):
            errors.append(f"cleaned_records[{idx}] must be an object")
            continue
        rid, cs = r.get("source_row_id"), r.get("conversion_status")
        if cs not in ALLOWED_CONV_STATUS:
            errors.append(f"cleaned_records[{idx}] invalid conversion_status {cs!r}")
        if cs in ("missing", "unknown_unit") and r.get("normalized_value") is not None:
            errors.append(f"{cs} guessing/imputation forbidden on row {rid}: normalized_value must be null")
        doi_c = r.get("doi_canonical")
        if doi_c is not None and (not isinstance(doi_c, str) or doi_c != doi_c.lower() or not CANON_DOI_RE.match(doi_c)):
            errors.append(f"Non-canonical doi_canonical on row {rid}: {doi_c!r}")
        pmid_c = r.get("pmid_canonical")
        if pmid_c is not None and (not isinstance(pmid_c, str) or not CANON_PMID_RE.match(pmid_c)):
            errors.append(f"Non-canonical pmid_canonical on row {rid}: {pmid_c!r}")
        yr_c = r.get("year_clean")
        if yr_c is not None and (not isinstance(yr_c, int) or yr_c < 1400 or yr_c > 2100):
            errors.append(f"Invalid year_clean on row {rid}: {yr_c!r}")
        if yr_c is not None and ("year_raw" in r) and (r.get("year_raw") is None or not VALID_RAW_YEAR_RE.match(str(r.get("year_raw")).strip())):
            errors.append(f"Fabricated non-null year_clean={yr_c!r} on missing/invalid year_raw={r.get('year_raw')!r} (row {rid})")
        if bundle_data and rid in expected_ids and "year_raw" in expected_ids[rid]:
            eyr = expected_ids[rid].get("year_raw")
            if yr_c is not None and (eyr is None or not VALID_RAW_YEAR_RE.match(str(eyr).strip())):
                errors.append(f"Fabricated non-null year_clean={yr_c!r} against bundle year_raw={eyr!r} (row {rid})")

    if bundle_data:
        all_cond = {r["source_row_id"]: r.get("condition_signature") for r in bundle_data.get("cleaned_records", [])}
        for idx, m in enumerate(merged):
            if not isinstance(m, dict):
                continue
            kept = str(m.get("kept_source_row_id", ""))
            if not str(m.get("rule_id", "")).strip():
                errors.append(f"merged_duplicates[{idx}] missing rule_id")
            if kept in all_cond and m.get("condition_signature") and m.get("condition_signature") != all_cond[kept]:
                errors.append(f"Cross-condition merge detected between {m.get('dropped_source_row_id')} and {kept}")

    for idx, ch in enumerate(changelog if isinstance(changelog, list) else []):
        if isinstance(ch, dict):
            for req in ("source_row_id", "field", "rule_id"):
                if not str(ch.get(req, "")).strip():
                    errors.append(f"change_log[{idx}] missing '{req}'")

    unc = res.get("uncertainties", [])
    unk_count = sum(1 for r in cleaned if isinstance(r, dict) and r.get("conversion_status") == "unknown_unit")
    if unk_count > 0 and not any(isinstance(p, dict) and p.get("issue_type") == "unknown_unit" for p in (pending if isinstance(pending, list) else [])):
        errors.append("Unknown-unit rows exist in cleaned_records but are missing from pending_review")
    if bundle_data and bundle_data.get("summary_stats", {}).get("scientific_conflict_count", 0) > 0:
        if not any(isinstance(p, dict) and p.get("issue_type") == "scientific_conflict" for p in (pending if isinstance(pending, list) else [])):
            errors.append("Scientific conflicts detected in bundle but missing from pending_review")
        if status == "success" and not unc:
            errors.append("status cannot be 'success' with empty uncertainties when scientific conflicts remain")

    if status == "success":
        found = [str(it["issue_type"]) for grp in (pending, unc, bundle_data.get("pending_review", []) if bundle_data else []) for it in (grp if isinstance(grp, list) else []) if isinstance(it, dict) and it.get("issue_type") in BLOCKING_ISSUE_TYPES]
        if unk_count > 0:
            found.append("unknown_unit")
        if found:
            errors.append(f"Forced status='success' rejected while unresolved errors remain: {sorted(set(found))}")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_norm(input_dir or case_json_path.parent, bundle_data)
    for idx, ev in enumerate(evidence if isinstance(evidence, list) else []):
        if not isinstance(ev, dict):
            errors.append(f"evidence[{idx}] must be an object")
            continue
        for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
            if not str(ev.get(req, "")).strip():
                errors.append(f"evidence[{idx}] missing '{req}'")
        ex = str(ev.get("verbatim_excerpt", ""))
        if ex.strip() and corpus_norm and norm_token(ex) not in corpus_norm:
            errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/bundle corpus")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": []}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate literature & bibliographic data cleaning outputs.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--cleaned-bundle", default="")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir or None, args.case_json or None)
    case_json_p = Path(args.case_json) if args.case_json else (in_dir / "case.json")
    rep = validate(
        case_json_p,
        Path(args.cleaned_bundle) if args.cleaned_bundle else None,
        Path(args.out_dir),
        in_dir,
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
