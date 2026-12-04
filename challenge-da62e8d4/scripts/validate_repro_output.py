#!/usr/bin/env python3
"""
10-point deterministic validator for challenge-da62e8d4 (Paper Reproduction & Method Verification).

Checks case_id, output_contract, environment snapshot, missing-artifact registration,
parameter provenance tags, pre-registered tolerance arithmetic, mandatory discrepancy
attribution on failed metrics, anti-overclaim/placeholder bans, and verbatim evidence grounding.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_VERDICTS = {"reproducible", "partially_reproducible", "not_reproducible", "cannot_determine"}
ALLOWED_PROVENANCE = {"explicit_in_paper", "inferred_from_code", "default_fallback", "conflict_unresolved"}
ALLOWED_DISCREPANCY = {
    "hyperparameter_mismatch_or_default",
    "environment_or_dependency_drift",
    "data_split_or_preprocessing_diff",
    "implementation_bug_or_divergence",
    "paper_underspecification",
    "stochastic_seed_variance",
    "missing_original_artifact",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
OVERCLAIM_RE = re.compile(
    r"(?:full PMLB reproduction completed|original author repository executed in full|physical wet-lab experiment verified)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".py", ".csv", ".tsv", ".yaml", ".yml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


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

    # 1. case_id & output_contract
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res and fname not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {fname}")

    # 2. Top-level fields & status
    for rk in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            errors.append(f"Missing top-level field '{rk}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    # 3. Placeholder & synthetic/full-benchmark overclaim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if OVERCLAIM_RE.search(raw_dump):
        errors.append("Output overclaims original author repo / physical experiment / full PMLB reproduction")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    # 4. repro_verdict & environment_snapshot
    verdict = body.get("repro_verdict")
    if verdict not in ALLOWED_VERDICTS:
        errors.append(f"Invalid repro_verdict {verdict!r}")
    env = body.get("environment_snapshot", {})
    if not isinstance(env, dict) or not env.get("python_version") or not isinstance(env.get("artifact_hashes"), dict):
        errors.append("environment_snapshot must include python_version and artifact_hashes")

    # 5. Missing artifact preservation
    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
    declared_missing = (audit_data or {}).get("declared_missing_artifacts") or case_data.get("missing_artifacts") or []
    res_missing = body.get("missing_artifacts", [])
    if declared_missing and (not isinstance(res_missing, list) or len(res_missing) < len(declared_missing)):
        errors.append("missing_artifacts omitted declared missing artifacts from input case")
    if res_missing and verdict == "reproducible":
        errors.append("repro_verdict cannot be 'reproducible' when missing_artifacts is non-empty")

    # 6. Parameter provenance table
    ptable = body.get("parameter_table", [])
    if not isinstance(ptable, list) or not ptable:
        errors.append("parameter_table must be a non-empty array")
    else:
        for i, p in enumerate(ptable):
            if not isinstance(p, dict):
                errors.append(f"parameter_table[{i}] must be an object")
                continue
            if p.get("provenance") not in ALLOWED_PROVENANCE:
                errors.append(f"parameter_table[{i}] invalid provenance {p.get('provenance')!r}")
            if not str(p.get("name", "")).strip() or not str(p.get("source_locator", "")).strip():
                errors.append(f"parameter_table[{i}] missing name or source_locator")

    # 7. Metric comparison & tolerance arithmetic
    comps = body.get("metric_comparisons", [])
    any_failed_tol = False
    if not isinstance(comps, list) or not comps:
        errors.append("metric_comparisons must be a non-empty array")
    else:
        for i, mc in enumerate(comps):
            if not isinstance(mc, dict):
                errors.append(f"metric_comparisons[{i}] must be an object")
                continue
            for num_f in ("target_value", "observed_value", "abs_diff", "abs_tol"):
                if not isinstance(mc.get(num_f), (int, float)):
                    errors.append(f"metric_comparisons[{i}].{num_f} must be numeric")
            if all(isinstance(mc.get(k), (int, float)) for k in ("target_value", "observed_value", "abs_diff", "abs_tol")):
                exp_diff = abs(float(mc["observed_value"]) - float(mc["target_value"]))
                if abs(float(mc["abs_diff"]) - exp_diff) > 1e-6:
                    errors.append(f"metric_comparisons[{i}] abs_diff arithmetic mismatch: got {mc['abs_diff']}, expected {exp_diff:.6g}")
                wt = mc.get("within_tolerance")
                if not isinstance(wt, bool):
                    errors.append(f"metric_comparisons[{i}].within_tolerance must be boolean")
                else:
                    if exp_diff > float(mc["abs_tol"]) + 1e-12 and wt is True:
                        errors.append(f"metric_comparisons[{i}] claims within_tolerance=True despite abs_diff({exp_diff}) > abs_tol({mc['abs_tol']})")
                    if wt is False:
                        any_failed_tol = True

    if any_failed_tol and verdict == "reproducible":
        errors.append("repro_verdict cannot be 'reproducible' when one or more metrics fail tolerance")

    # 8. Discrepancy attribution completeness
    attrs = body.get("discrepancy_attributions", [])
    if any_failed_tol and (not isinstance(attrs, list) or not attrs):
        errors.append("discrepancy_attributions must be non-empty when metrics fail tolerance")
    if isinstance(attrs, list):
        for i, da in enumerate(attrs):
            if not isinstance(da, dict):
                errors.append(f"discrepancy_attributions[{i}] must be an object")
                continue
            if da.get("discrepancy_code") not in ALLOWED_DISCREPANCY:
                errors.append(f"discrepancy_attributions[{i}] invalid discrepancy_code {da.get('discrepancy_code')!r}")
            if not str(da.get("evidence_detail", "")).strip():
                errors.append(f"discrepancy_attributions[{i}] missing evidence_detail")

    # 9. Evidence grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, audit_data)
    if isinstance(evidence, list):
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{i}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{i}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{i}] verbatim_excerpt not grounded in local input/execution corpus")

    # 10. Uncertainties honesty when partial / missing
    if (res_missing or any_failed_tol) and not res.get("uncertainties"):
        errors.append("uncertainties must be non-empty when missing_artifacts or tolerance failures exist")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate paper reproduction result.json.")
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
