#!/usr/bin/env python3
"""
Deterministic <2s Repro Discrepancy Matrix & Output Contract Packager
for challenge-da62e8d4 (V2).

Computes exact abs_diff, rel_diff, and within_tolerance across candidate runs vs.
paper targets, links failed metrics to code/parameter mismatches or missing
artifacts, and optionally packages /app/output/result.json honoring live output_contract.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def compute_discrepancy_matrix(audit: dict[str, Any]) -> dict[str, Any]:
    targets = audit.get("target_metrics") or {}
    tolerances = audit.get("tolerances") or {}
    param_matrix = audit.get("parameter_mismatch_matrix") or []
    exec_records = audit.get("execution_records") or []
    missing_artifacts = audit.get("declared_missing_artifacts") or []

    comparisons: list[dict[str, Any]] = []
    attributions: list[dict[str, Any]] = []
    mismatched_params = [p for p in param_matrix if p.get("mismatch_detected")]

    for rec in exec_records:
        script_name = rec.get("script", "unknown")
        parsed = rec.get("parsed_json")
        if rec.get("exit_code") != 0 or not isinstance(parsed, dict):
            attributions.append(
                {
                    "candidate_id": script_name,
                    "discrepancy_code": "implementation_bug_or_divergence",
                    "evidence_detail": f"Candidate exited {rec.get('exit_code')} (timed_out={rec.get('timed_out')}): {rec.get('stderr_tail', '')[:200]}",
                }
            )
            continue

        for metric_name, target_val in targets.items():
            if not isinstance(target_val, (int, float)) or metric_name not in parsed:
                continue
            obs_val = parsed[metric_name]
            if not isinstance(obs_val, (int, float)):
                continue

            tol_spec = tolerances.get(metric_name, {}) if isinstance(tolerances, dict) else {}
            abs_tol = tol_spec.get("abs_tol") if isinstance(tol_spec, dict) else None
            rel_tol = tol_spec.get("rel_tol") if isinstance(tol_spec, dict) else None

            abs_diff = round(abs(float(obs_val) - float(target_val)), 8)
            rel_diff = round(abs_diff / abs(float(target_val)), 8) if float(target_val) != 0 else None

            within = True
            if isinstance(abs_tol, (int, float)) and abs_diff > float(abs_tol) + 1e-12:
                within = False
            if isinstance(rel_tol, (int, float)) and rel_diff is not None and rel_diff > float(rel_tol) + 1e-12:
                within = False

            comparisons.append(
                {
                    "metric_name": metric_name,
                    "candidate_id": script_name,
                    "target_value": float(target_val),
                    "observed_value": float(obs_val),
                    "abs_diff": abs_diff,
                    "rel_diff": rel_diff,
                    "abs_tol": float(abs_tol) if isinstance(abs_tol, (int, float)) else 0.0,
                    "rel_tol": float(rel_tol) if isinstance(rel_tol, (int, float)) else None,
                    "within_tolerance": within,
                }
            )

            if not within:
                script_param_hits = [
                    p["name"]
                    for p in mismatched_params
                    if any(script_name in c.get("source_locator", "") for c in p.get("code_values", []))
                ]
                if script_param_hits or mismatched_params:
                    names = script_param_hits or [p["name"] for p in mismatched_params]
                    attributions.append(
                        {
                            "candidate_id": script_name,
                            "discrepancy_code": "hyperparameter_mismatch_or_default",
                            "evidence_detail": f"Metric {metric_name} deviated by {abs_diff} (target {target_val}, observed {obs_val}); mismatched/fallback params: {', '.join(names)}.",
                        }
                    )
                elif missing_artifacts:
                    attributions.append(
                        {
                            "candidate_id": script_name,
                            "discrepancy_code": "missing_original_artifact",
                            "evidence_detail": f"Metric {metric_name} deviated by {abs_diff} under missing artifacts: {missing_artifacts}.",
                        }
                    )
                else:
                    attributions.append(
                        {
                            "candidate_id": script_name,
                            "discrepancy_code": "implementation_bug_or_divergence",
                            "evidence_detail": f"Metric {metric_name} deviated by {abs_diff} (target {target_val}, observed {obs_val}) without matching declared config params.",
                        }
                    )

    if missing_artifacts and not any(a["discrepancy_code"] == "missing_original_artifact" for a in attributions):
        attributions.append(
            {
                "candidate_id": "workspace",
                "discrepancy_code": "missing_original_artifact",
                "evidence_detail": f"Declared missing original artifacts: {missing_artifacts}",
            }
        )

    any_failed = any(not c["within_tolerance"] for c in comparisons)
    any_passed = any(c["within_tolerance"] for c in comparisons)
    if not comparisons and not exec_records:
        verdict = "cannot_determine"
    elif missing_artifacts or (any_failed and any_passed) or (any_failed and not any_passed and comparisons):
        verdict = "partially_reproducible" if any_passed else ("not_reproducible" if any_failed else "cannot_determine")
    else:
        verdict = "reproducible" if comparisons else "cannot_determine"

    return {
        "repro_verdict": verdict,
        "metric_comparisons": comparisons,
        "discrepancy_attributions": attributions,
        "mismatched_parameter_count": len(mismatched_params),
        "all_within_tolerance": bool(comparisons) and not any_failed,
    }


def apply_output_contract(payload: dict[str, Any], contract: Any, out_dir: Path) -> dict[str, Any]:
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if fname == "case_id":
                continue
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                rel = str(spec["value"])
                if rel != "result.json":
                    tf = out_dir / rel
                    tf.parent.mkdir(parents=True, exist_ok=True)
                    if rel.endswith(".json"):
                        tf.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    else:
                        tf.write_text(json.dumps(payload.get("result", {}), ensure_ascii=False, indent=2), encoding="utf-8")
            elif fname not in payload:
                if fname in payload.get("result", {}):
                    payload[fname] = payload["result"][fname]
                elif fname == "deliverable":
                    payload[fname] = payload["result"]
                elif fname in ("sources", "evidence_map"):
                    payload[fname] = payload.get("evidence", [])
                else:
                    payload[fname] = payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload:
                payload[fname] = payload.get("result", {}).get(fname, payload.get("result"))
    return payload


def build_result_json(audit: dict[str, Any], matrix: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    param_table = []
    for p in audit.get("parameter_mismatch_matrix", []):
        code_vals = p.get("code_values", [])
        code_v = code_vals[0]["code_value"] if code_vals else None
        loc = code_vals[0]["source_locator"] if code_vals else (audit.get("case_file") or "workspace")
        param_table.append(
            {
                "name": p["name"],
                "paper_value": p.get("paper_value"),
                "code_value": code_v,
                "effective_value": p.get("paper_value") if p.get("paper_value") is not None else code_v,
                "provenance": p.get("provenance", "inferred_from_code"),
                "source_locator": loc,
            }
        )

    missing_list = [
        {"artifact_id": str(m), "impact": "Original artifact absent; bounded to supplied inputs."}
        for m in (audit.get("declared_missing_artifacts") or [])
    ]

    evidence = []
    for i, rec in enumerate(audit.get("execution_records", []), 1):
        evidence.append(
            {
                "element_id": f"E-EXEC-{i}",
                "source_document_id": rec.get("script", "candidate"),
                "locator": "stdout",
                "verbatim_excerpt": (rec.get("stdout_tail") or rec.get("command") or "")[:200].strip() or rec.get("script", "exec"),
            }
        )
    if not evidence:
        evidence.append(
            {
                "element_id": "E-ENV-1",
                "source_document_id": audit.get("case_file") or "workspace",
                "locator": "environment_snapshot",
                "verbatim_excerpt": f"python_version={audit['environment_snapshot']['python_version']}",
            }
        )

    uncertainties = []
    if missing_list:
        uncertainties.append(
            {
                "issue_type": "missing_original_artifact",
                "description": f"Missing declared artifacts: {audit.get('declared_missing_artifacts')}",
            }
        )
    if any(not c["within_tolerance"] for c in matrix["metric_comparisons"]):
        uncertainties.append(
            {
                "issue_type": "tolerance_exceeded",
                "description": "One or more candidate runs exceeded pre-registered tolerances.",
            }
        )

    has_gaps = bool(missing_list or any(not c["within_tolerance"] for c in matrix["metric_comparisons"]))
    status = "partial" if (has_gaps and matrix["metric_comparisons"]) else ("success" if matrix["metric_comparisons"] else "cannot_determine")
    status_reason = (
        f"Verdict={matrix['repro_verdict']}; executed {len(audit.get('execution_records', []))} candidate(s), "
        f"{len(matrix['metric_comparisons'])} metric comparison(s), {len(missing_list)} missing artifact(s)."
    )

    payload: dict[str, Any] = {
        "case_id": audit.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "repro_verdict": matrix["repro_verdict"],
            "environment_snapshot": audit["environment_snapshot"],
            "missing_artifacts": missing_list,
            "parameter_table": param_table,
            "execution_records": audit.get("execution_records", []),
            "metric_comparisons": matrix["metric_comparisons"],
            "discrepancy_attributions": matrix["discrepancy_attributions"],
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    payload = apply_output_contract(payload, audit.get("output_contract", {}), out_dir)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute repro discrepancy matrix & optionally build result.json.")
    parser.add_argument("--audit-json", default="/app/work/repro_audit.json")
    parser.add_argument("--out", default="/app/work/discrepancy_matrix.json")
    parser.add_argument("--build-result", action="store_true", help="Write contract-compliant result.json under --out-dir.")
    parser.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()

    audit_path = Path(args.audit_json)
    if args.audit_json == "/app/work/repro_audit.json" and not audit_path.exists():
        audit_path = Path.cwd() / "work" / "repro_audit.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8"))

    matrix = compute_discrepancy_matrix(audit)
    out_path = Path(args.out)
    if args.out == "/app/work/discrepancy_matrix.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "discrepancy_matrix.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.build_result:
        res_dir = Path(args.out_dir)
        if args.out_dir == "/app/output" and not Path("/app").exists():
            res_dir = Path.cwd() / "output"
        build_result_json(audit, matrix, res_dir)

    print(json.dumps({"verdict": matrix["repro_verdict"], "comparisons": len(matrix["metric_comparisons"]), "attributions": len(matrix["discrepancy_attributions"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
