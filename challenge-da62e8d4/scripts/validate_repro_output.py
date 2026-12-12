#!/usr/bin/env python3
"""Non-deadlocking validator for challenge-da62e8d4 (Paper Reproduction & Method Verification)."""

from __future__ import annotations
import argparse, json, re
from pathlib import Path
from typing import Any
from repro_common import discover_case_json, discover_out_dir, discover_work_file, iter_visible_files, load_json_safe, norm_cmp, write_json

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed", "unable_to_determine"}
ALLOWED_VERDICTS = {"reproducible", "partially_reproducible", "not_reproducible", "cannot_determine"}
ALLOWED_PROVENANCE = {"explicit_in_paper", "inferred_from_code", "default_fallback", "conflict_unresolved"}
ALLOWED_DISCREPANCY = {"hyperparameter_mismatch_or_default", "environment_or_dependency_drift", "data_split_or_preprocessing_diff", "implementation_bug_or_divergence", "paper_underspecification", "stochastic_seed_variance", "missing_original_artifact"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)
OVERCLAIM_RE = re.compile(r"(?:full PMLB reproduction completed|original author repository executed in full|physical wet-lab experiment verified)", re.I)


def _flatten_strings(obj: Any, out: list[str]) -> None:
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values(): _flatten_strings(v, out)
    elif isinstance(obj, list):
        for v in obj: _flatten_strings(v, out)


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        _flatten_strings(audit_data, chunks)
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.is_dir() and input_dir.resolve() != Path.cwd().resolve():
        for p in iter_visible_files(input_dir, recursive=True):
            if p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".py", ".csv", ".tsv", ".yaml", ".yml"):
                try: chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError: pass
    return norm_cmp(" ".join(chunks))


def validate(case_json_path: Path | None, audit_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    critical_errors, warnings, case_data = [], [], {}
    if case_json_path and case_json_path.exists():
        raw_c, cerr = load_json_safe(case_json_path)
        if cerr or not isinstance(raw_c, dict): warnings.append(f"Could not parse case.json ({case_json_path}): {cerr or 'non-object root'}")
        else: case_data = raw_c
    else: warnings.append("case.json not found; skipping strict case_id/contract comparison.")

    expected_case_id, contract = str(case_data.get("case_id", "") or "").strip(), case_data.get("output_contract", {})
    res, rerr = load_json_safe(out_dir / "result.json")
    if rerr: return {"valid": False, "critical_errors": [rerr], "errors": [rerr], "warnings": warnings}
    if not isinstance(res, dict): return {"valid": False, "critical_errors": ["result.json top-level value must be a JSON object"], "errors": ["result.json top-level value must be a JSON object"], "warnings": warnings}
    if expected_case_id and str(res.get("case_id", "")).strip() != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    missing_fields, missing_files = [], []
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    if spec.get("required", True): missing_files.append(str(spec["value"]))
                    else: warnings.append(f"Optional output_contract file missing: {spec['value']}")
            else:
                in_top = fname in res and res[fname] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and fname in res["result"]
                if not in_top and not in_nested: missing_fields.append(fname)
                elif not in_top and in_nested: warnings.append(f"output_contract field '{fname}' found inside result.{fname}; consider mirroring at top-level.")
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in res and not (isinstance(res.get("result"), dict) and fname in res["result"]):
                missing_fields.append(fname)
    critical_errors += [f"output_contract missing required field: {mf}" for mf in missing_fields] + [f"output_contract missing or empty file: {mf}" for mf in missing_files]

    if not any(bool(res.get(k)) for k in ("result", "deliverable", "metric_comparisons", "parameter_table", "summary")) and res.get("status") not in ("failed", "cannot_determine", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json contains no substantive result/deliverable payload")
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump): critical_errors.append("Output contains forbidden unreplaced placeholder text")

    if (status := res.get("status")) not in ALLOWED_STATUS: warnings.append(f"Non-standard status {status!r}; expected one of {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason", "")).strip(): warnings.append("status_reason is missing or empty")
    if OVERCLAIM_RE.search(raw_dump): warnings.append("Output may overclaim original author repo / physical experiment / full PMLB reproduction")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    if (verdict := body.get("repro_verdict")) and verdict not in ALLOWED_VERDICTS: warnings.append(f"Non-standard repro_verdict {verdict!r}")
    if not isinstance(env := body.get("environment_snapshot", {}), dict) or not env.get("python_version") or not isinstance(env.get("artifact_hashes"), dict):
        warnings.append("environment_snapshot should include python_version and artifact_hashes")

    raw_a, _ = load_json_safe(audit_json_path) if (audit_json_path and audit_json_path.exists()) else (None, None)
    audit_data = raw_a if isinstance(raw_a, dict) else None
    declared_missing = (audit_data or {}).get("declared_missing_artifacts") or case_data.get("missing_artifacts") or []
    res_missing = body.get("missing_artifacts", [])
    if declared_missing and (not isinstance(res_missing, list) or len(res_missing) < len(declared_missing)): warnings.append("missing_artifacts omitted declared missing artifacts from input case")
    if res_missing and verdict == "reproducible": warnings.append("repro_verdict should not be 'reproducible' when missing_artifacts is non-empty")
    if res_missing and status == "success": warnings.append("status should not be 'success' when missing_artifacts is non-empty")

    for i, p in enumerate(body.get("parameter_table", []) if isinstance(body.get("parameter_table"), list) else []):
        if isinstance(p, dict):
            if p.get("provenance") not in ALLOWED_PROVENANCE: warnings.append(f"parameter_table[{i}] non-standard provenance {p.get('provenance')!r}")
            if not str(p.get("name", "")).strip() or not str(p.get("source_locator", "")).strip(): warnings.append(f"parameter_table[{i}] missing name or source_locator")

    comps, any_failed_tol = body.get("metric_comparisons", []), False
    if not isinstance(comps, list) or (not comps and status != "cannot_determine"):
        warnings.append("metric_comparisons is empty")
    elif isinstance(comps, list):
        for i, mc in enumerate(comps):
            if not isinstance(mc, dict): continue
            if mc.get("non_finite_detected") and mc.get("within_tolerance") is True:
                warnings.append(f"metric_comparisons[{i}] claims within_tolerance=True despite non-finite output")
            if all(isinstance(mc.get(k), (int, float)) for k in ("target_value", "observed_value", "abs_diff", "abs_tol")):
                exp_diff = abs(float(mc["observed_value"]) - float(mc["target_value"]))
                if abs(float(mc["abs_diff"]) - exp_diff) > 1e-6: warnings.append(f"metric_comparisons[{i}] abs_diff mismatch: got {mc['abs_diff']}, expected {exp_diff:.6g}")
                if exp_diff > float(mc["abs_tol"]) + 1e-12 and mc.get("within_tolerance") is True: warnings.append(f"metric_comparisons[{i}] claims within_tolerance=True despite exceeding abs_tol")
            if mc.get("within_tolerance") is False: any_failed_tol = True

    if any_failed_tol and verdict == "reproducible": warnings.append("repro_verdict should not be 'reproducible' when metrics fail tolerance")
    attrs = body.get("discrepancy_attributions", [])
    if any_failed_tol and (not isinstance(attrs, list) or not attrs): warnings.append("discrepancy_attributions should be non-empty when metrics fail tolerance")
    for i, da in enumerate(attrs if isinstance(attrs, list) else []):
        if isinstance(da, dict) and da.get("discrepancy_code") not in ALLOWED_DISCREPANCY: warnings.append(f"discrepancy_attributions[{i}] non-standard discrepancy_code {da.get('discrepancy_code')!r}")

    ev_list = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list): warnings.append("evidence should be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    if isinstance(ev_list, list) and corpus_norm:
        for i, ev in enumerate(ev_list):
            if isinstance(ev, dict) and (ex := str(ev.get("verbatim_excerpt", ""))).strip() and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{i}] verbatim_excerpt did not match raw text corpus verbatim")
    if (res_missing or any_failed_tol) and not res.get("uncertainties"): warnings.append("uncertainties should be non-empty when missing_artifacts or tolerance failures exist")
    return {"valid": len(critical_errors) == 0, "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings, "contract_summary": {"case_id_expected": expected_case_id, "case_id_actual": res.get("case_id"), "missing_contract_fields": missing_fields, "missing_contract_files": missing_files}}


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-deadlocking validator for paper reproduction result.json.")
    ap.add_argument("--case-json", default=""); ap.add_argument("--audit-json", default=""); ap.add_argument("--out-dir", default=""); ap.add_argument("--input-dir", default=""); ap.add_argument("--out", default="")
    args = ap.parse_args()
    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path: in_dir = case_path.parent
    rep = validate(case_path, discover_work_file(args.audit_json, "repro_audit.json"), discover_out_dir(args.out_dir), in_dir)
    if args.out: write_json(Path(args.out), rep)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
