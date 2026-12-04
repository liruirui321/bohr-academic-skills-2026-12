#!/usr/bin/env python3
"""
Non-deadlocking V2 validator for challenge-da62e8d4 (Paper Reproduction & Method Verification).

Critical errors (exit 1) ONLY on:
  - missing or invalid result.json
  - empty deliverable / result payload
  - missing or mismatched case_id (when present in live case.json)
  - unreplaced placeholder tokens (TODO/TBD/FIXME/lorem ipsum/EXAMPLE-NOT-A-TEST-CASE)
  - missing required output_contract fields or files declared in live case.json

All domain/math/provenance/style diagnostics emit structured `warnings[]` with exit 0
so the agent receives actionable feedback without getting trapped in retry loops.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed", "unable_to_determine"}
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
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)
OVERCLAIM_RE = re.compile(
    r"(?:full PMLB reproduction completed|original author repository executed in full|physical wet-lab experiment verified)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: str, input_dir: Path | None) -> Path | None:
    if explicit and Path(explicit).exists():
        return Path(explicit)
    search_dirs = [d for d in (input_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd()) if d and d.exists()]
    for d in search_dirs:
        for name in ("case.json", "input.json"):
            if (d / name).exists():
                return d / name
    return None


def discover_out_dir(explicit: str) -> Path:
    if explicit:
        return Path(explicit)
    if Path("/app/output").exists():
        return Path("/app/output")
    if (Path.cwd() / "output").exists():
        return Path.cwd() / "output"
    return Path("/app/output")


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists() and input_dir.resolve() != Path.cwd().resolve():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".py", ".csv", ".tsv", ".yaml", ".yml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json ({case_json_path}): {exc}")
    else:
        warnings.append("case.json not found; skipping strict case_id/contract comparison.")

    expected_case_id = str(case_data.get("case_id", "") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {
            "valid": False,
            "critical_errors": [f"Missing required {result_path}"],
            "errors": [f"Missing required {result_path}"],
            "warnings": warnings,
        }

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {
            "valid": False,
            "critical_errors": [f"Invalid JSON in result.json: {exc}"],
            "errors": [f"Invalid JSON in result.json: {exc}"],
            "warnings": warnings,
        }

    if not isinstance(res, dict):
        return {
            "valid": False,
            "critical_errors": ["result.json top-level value must be a JSON object"],
            "errors": ["result.json top-level value must be a JSON object"],
            "warnings": warnings,
        }

    # --- CRITICAL CHECK 1: case_id when expected ---
    if expected_case_id and str(res.get("case_id", "")).strip() != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # --- CRITICAL CHECK 2: live output_contract fields & files ---
    missing_fields: list[str] = []
    missing_files: list[str] = []
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    if spec.get("required", True):
                        missing_files.append(str(spec["value"]))
                    else:
                        warnings.append(f"Optional output_contract file missing: {spec['value']}")
            else:
                in_top = fname in res and res[fname] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and fname in res["result"]
                if not in_top and not in_nested:
                    missing_fields.append(fname)
                elif not in_top and in_nested:
                    warnings.append(f"output_contract field '{fname}' found inside result.{fname}; consider mirroring at top-level.")
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in res and not (isinstance(res.get("result"), dict) and fname in res["result"]):
                missing_fields.append(fname)

    for mf in missing_fields:
        critical_errors.append(f"output_contract missing required field: {mf}")
    for mfile in missing_files:
        critical_errors.append(f"output_contract missing or empty file: {mfile}")

    # --- CRITICAL CHECK 3: non-empty deliverable ---
    has_payload = any(
        bool(res.get(k))
        for k in ("result", "deliverable", "metric_comparisons", "parameter_table", "summary")
    )
    if not has_payload and res.get("status") not in ("failed", "cannot_determine", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json contains no substantive result/deliverable payload")

    # --- CRITICAL CHECK 4: unreplaced placeholders ---
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains forbidden unreplaced placeholder text")

    # --- ADVISORY DIAGNOSTICS (warnings only, non-deadlocking) ---
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}; expected one of {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason", "")).strip():
        warnings.append("status_reason is missing or empty")
    if OVERCLAIM_RE.search(raw_dump):
        warnings.append("Output may overclaim original author repo / physical experiment / full PMLB reproduction")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    verdict = body.get("repro_verdict")
    if verdict and verdict not in ALLOWED_VERDICTS:
        warnings.append(f"Non-standard repro_verdict {verdict!r}")
    env = body.get("environment_snapshot", {})
    if not isinstance(env, dict) or not env.get("python_version") or not isinstance(env.get("artifact_hashes"), dict):
        warnings.append("environment_snapshot should include python_version and artifact_hashes")

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        try:
            audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    declared_missing = (audit_data or {}).get("declared_missing_artifacts") or case_data.get("missing_artifacts") or []
    res_missing = body.get("missing_artifacts", [])
    if declared_missing and (not isinstance(res_missing, list) or len(res_missing) < len(declared_missing)):
        warnings.append("missing_artifacts omitted declared missing artifacts from input case")
    if res_missing and verdict == "reproducible":
        warnings.append("repro_verdict should not be 'reproducible' when missing_artifacts is non-empty")

    ptable = body.get("parameter_table", [])
    if not isinstance(ptable, list) or not ptable:
        warnings.append("parameter_table is empty; add provenance-tagged hyperparameters")
    else:
        for i, p in enumerate(ptable):
            if isinstance(p, dict):
                if p.get("provenance") not in ALLOWED_PROVENANCE:
                    warnings.append(f"parameter_table[{i}] non-standard provenance {p.get('provenance')!r}")
                if not str(p.get("name", "")).strip() or not str(p.get("source_locator", "")).strip():
                    warnings.append(f"parameter_table[{i}] missing name or source_locator")

    comps = body.get("metric_comparisons", [])
    any_failed_tol = False
    if not isinstance(comps, list) or not comps:
        warnings.append("metric_comparisons is empty")
    else:
        for i, mc in enumerate(comps):
            if not isinstance(mc, dict):
                continue
            if all(isinstance(mc.get(k), (int, float)) for k in ("target_value", "observed_value", "abs_diff", "abs_tol")):
                exp_diff = abs(float(mc["observed_value"]) - float(mc["target_value"]))
                if abs(float(mc["abs_diff"]) - exp_diff) > 1e-6:
                    warnings.append(f"metric_comparisons[{i}] abs_diff mismatch: got {mc['abs_diff']}, expected {exp_diff:.6g}")
                wt = mc.get("within_tolerance")
                if exp_diff > float(mc["abs_tol"]) + 1e-12 and wt is True:
                    warnings.append(f"metric_comparisons[{i}] claims within_tolerance=True despite abs_diff({exp_diff}) > abs_tol({mc['abs_tol']})")
                if wt is False:
                    any_failed_tol = True

    if any_failed_tol and verdict == "reproducible":
        warnings.append("repro_verdict should not be 'reproducible' when metrics fail tolerance")

    attrs = body.get("discrepancy_attributions", [])
    if any_failed_tol and (not isinstance(attrs, list) or not attrs):
        warnings.append("discrepancy_attributions should be non-empty when metrics fail tolerance")
    if isinstance(attrs, list):
        for i, da in enumerate(attrs):
            if isinstance(da, dict) and da.get("discrepancy_code") not in ALLOWED_DISCREPANCY:
                warnings.append(f"discrepancy_attributions[{i}] non-standard discrepancy_code {da.get('discrepancy_code')!r}")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        warnings.append("evidence should be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    if isinstance(evidence, list) and corpus_norm:
        for i, ev in enumerate(evidence):
            if isinstance(ev, dict):
                ex = str(ev.get("verbatim_excerpt", ""))
                if ex.strip() and norm_cmp(ex) not in corpus_norm:
                    warnings.append(f"evidence[{i}] verbatim_excerpt did not match raw text corpus verbatim")

    if (res_missing or any_failed_tol) and not res.get("uncertainties"):
        warnings.append("uncertainties should be non-empty when missing_artifacts or tolerance failures exist")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
        "contract_summary": {
            "case_id_expected": expected_case_id,
            "case_id_actual": res.get("case_id"),
            "missing_contract_fields": missing_fields,
            "missing_contract_files": missing_files,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking V2 validator for paper reproduction result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path:
        in_dir = case_path.parent
    out_dir = discover_out_dir(args.out_dir)
    audit_path = Path(args.audit_json) if args.audit_json else None
    if not audit_path:
        for cand in (Path("/app/work/repro_audit.json"), Path.cwd() / "work" / "repro_audit.json"):
            if cand.exists():
                audit_path = cand
                break

    rep = validate(case_path, audit_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
