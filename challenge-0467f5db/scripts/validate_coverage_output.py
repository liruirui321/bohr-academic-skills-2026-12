#!/usr/bin/env python3
"""
Non-deadlocking deterministic output & provenance validator for challenge-0467f5db
(Search Coverage & Omission Analysis, V2).

Critical integrity checks (exit 1, valid=False):
  case_id match, output_contract compliance, top-level schema & status enum,
  placeholder/false-live-claim bans, denominator conservation, matrix parity,
  omitted-item attribution completeness, anti-empty-spin integrity, grounded
  verbatim_excerpt, and uncertainty honesty when retracted/unavailable exist.

Advisory richness checks (exit 0, warnings[]):
  anchor_seed_recall, pico_concept_coverage_matrix, database_contribution_matrix,
  snowballing_analysis, leakage_attribution, and refined_query_proposals.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_MISS_CATS = {
    "query_synonym_miss",
    "field_restriction_too_narrow",
    "time_window_truncation",
    "source_db_not_indexed",
    "identifier_anomaly_or_conflict",
    "retracted_or_unavailable",
    "screening_false_exclusion",
    "incremental_import_pending",
    "language_filter_leakage",
    "preprint_filter_leakage",
    "other",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live remote coverage|100% global literature coverage|all latest \d{4} publications worldwide)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _resolve_paths(
    case_json: Path | None,
    analysis_json: Path | None,
    out_dir: Path | None,
    input_dir: Path | None,
) -> tuple[Path | None, Path | None, Path, Path | None]:
    resolved_in = input_dir or (case_json.parent if case_json else None)
    if resolved_in is None:
        for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
            if cand.exists() and cand.is_dir():
                resolved_in = cand
                break

    resolved_case = case_json
    if resolved_case is None and resolved_in is not None:
        cand = resolved_in / "case.json"
        if cand.exists():
            resolved_case = cand

    resolved_ana = analysis_json
    if resolved_ana is None:
        for cand in (Path("/app/work/coverage_analysis.json"), Path("./work/coverage_analysis.json")):
            if cand.exists():
                resolved_ana = cand
                break

    resolved_out = out_dir or (Path("/app/output") if Path("/app").exists() else Path("./output"))
    return resolved_case, resolved_ana, resolved_out, resolved_in


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    analysis_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid case.json: {exc}")
    else:
        warnings.append("case.json not found; skipping case_id/output_contract strict comparison")

    expected_case_id = str(case_data.get("case_id", ""))
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    # 1. case_id match
    if expected_case_id and res.get("case_id") != expected_case_id:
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

    # 3. Top-level keys & status enum
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder ban & false live-coverage claim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/placeholder/lorem ipsum)")
    if FALSE_LIVE_RE.search(raw_dump):
        errors.append("Output makes unverified live-remote or global completeness claim")

    # 5. Coverage denominator & arithmetic conservation
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    ref_sum = body.get("reference_set_summary", {})
    cov_m = body.get("coverage_metrics", {})
    for k in ("raw_reference_count", "eligible_reference_count", "duplicate_count", "retracted_or_unavailable_count"):
        if k not in ref_sum or not isinstance(ref_sum.get(k), int) or ref_sum[k] < 0:
            errors.append(f"reference_set_summary.{k} must be a non-negative integer")
    for k in ("covered_count", "omitted_count", "eligible_reference_count", "coverage_rate", "omission_rate"):
        if k not in cov_m:
            errors.append(f"coverage_metrics missing '{k}'")

    if all(isinstance(cov_m.get(k), int) for k in ("covered_count", "omitted_count", "eligible_reference_count")):
        cov_c = cov_m["covered_count"]
        omit_c = cov_m["omitted_count"]
        elig_c = cov_m["eligible_reference_count"]
        if cov_c + omit_c != elig_c:
            errors.append(f"Denominator mismatch: covered_count({cov_c}) + omitted_count({omit_c}) != eligible_reference_count({elig_c})")
        if isinstance(ref_sum.get("eligible_reference_count"), int) and elig_c != ref_sum["eligible_reference_count"]:
            errors.append("coverage_metrics.eligible_reference_count != reference_set_summary.eligible_reference_count")
        if elig_c > 0:
            exp_cov = cov_c / elig_c
            exp_omit = omit_c / elig_c
            if abs(float(cov_m.get("coverage_rate", -1)) - exp_cov) > 1e-3:
                errors.append(f"coverage_rate arithmetic mismatch: got {cov_m.get('coverage_rate')}, expected {exp_cov:.6f}")
            if abs(float(cov_m.get("omission_rate", -1)) - exp_omit) > 1e-3:
                errors.append(f"omission_rate arithmetic mismatch: got {cov_m.get('omission_rate')}, expected {exp_omit:.6f}")

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))
        exp_elig = analysis_data.get("coverage_metrics", {}).get("eligible_reference_count")
        if isinstance(exp_elig, int) and isinstance(cov_m.get("eligible_reference_count"), int):
            if cov_m["eligible_reference_count"] != exp_elig:
                errors.append(
                    f"Result denominator ({cov_m['eligible_reference_count']}) diverges from frozen reference denominator ({exp_elig})"
                )

    # 6. Item status matrix consistency
    matrix = body.get("item_status_matrix", [])
    if isinstance(matrix, list) and isinstance(cov_m.get("eligible_reference_count"), int) and matrix:
        mat_ids = [str(x.get("ref_id", "")) for x in matrix if isinstance(x, dict)]
        if len(mat_ids) != len(set(mat_ids)):
            errors.append("Duplicate ref_id found in item_status_matrix")
        if len(matrix) != cov_m["eligible_reference_count"]:
            errors.append(f"item_status_matrix length ({len(matrix)}) != eligible_reference_count ({cov_m['eligible_reference_count']})")

    # 7. Omitted items root-cause attribution completeness
    omitted_list = body.get("omitted_items", [])
    if isinstance(omitted_list, list) and isinstance(cov_m.get("omitted_count"), int):
        if len(omitted_list) != cov_m["omitted_count"]:
            errors.append(f"omitted_items count ({len(omitted_list)}) != coverage_metrics.omitted_count ({cov_m['omitted_count']})")
        for idx, item in enumerate(omitted_list):
            if not isinstance(item, dict):
                errors.append(f"omitted_items[{idx}] must be an object")
                continue
            cat = item.get("miss_category")
            if cat not in ALLOWED_MISS_CATS:
                errors.append(f"omitted_items[{idx}] invalid miss_category {cat!r}")
            for req in ("ref_id", "attributed_query_id", "attributed_field", "attributed_source", "root_cause_evidence"):
                if not str(item.get(req, "")).strip():
                    errors.append(f"omitted_items[{idx}] missing non-empty '{req}'")

    # 8. Anti-empty-spin ("补检空转") check
    rounds = body.get("round_progression", [])
    if isinstance(rounds, list):
        for idx, rnd in enumerate(rounds):
            if not isinstance(rnd, dict):
                continue
            new_hits = rnd.get("new_unique_hits", 0)
            if new_hits == 0 and rnd.get("reported_omission_decreased") is True:
                errors.append(f"Empty-spin violation in round_progression[{idx}] ({rnd.get('round_id')}): new_unique_hits==0 yet reported_omission_decreased==True")
            if rnd.get("round_type") == "supplemental_query" and new_hits == 0 and rnd.get("is_empty_spin") is not True:
                errors.append(f"Supplemental round {rnd.get('round_id')} with 0 new hits must set is_empty_spin=True")

    # 9. Evidence grounding check
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), analysis_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/analysis corpus")

    # 10. Uncertainty honesty when retracted/unavailable exist
    unc = res.get("uncertainties", [])
    if isinstance(ref_sum.get("retracted_or_unavailable_count"), int) and ref_sum["retracted_or_unavailable_count"] > 0:
        if not unc and status == "success":
            errors.append("status cannot be 'success' with empty uncertainties when retracted/unavailable references exist")

    # Non-blocking V2 advisory richness diagnostics (exit 0)
    for opt_field in (
        "anchor_seed_recall",
        "database_contribution_matrix",
        "snowballing_analysis",
        "leakage_attribution",
        "refined_query_proposals",
        "pico_concept_coverage_matrix",
    ):
        if opt_field not in body:
            warnings.append(f"ADVISORY_MISSING_FIELD: result.{opt_field} recommended for complete V2 recall audit")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate search coverage & omission result.json.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--analysis-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rcase, rana, rout, rin = _resolve_paths(args.case_json, args.analysis_json, args.out_dir, args.input_dir)
    rep = validate(rcase, rana, rout, rin)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
