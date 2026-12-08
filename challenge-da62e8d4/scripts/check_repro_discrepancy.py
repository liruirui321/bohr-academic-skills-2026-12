#!/usr/bin/env python3
"""
Deterministic <2s Repro Discrepancy Matrix & Output Contract Packager
for challenge-da62e8d4 (V3.1).

Computes exact abs_diff/abs_delta, rel_diff/rel_delta, and within_tolerance across
deterministic and multi-seed stochastic runs (mean ± std), attributes root causes
per candidate script (deduplicated per script & discrepancy_code, reconciling
dataset_splits -> data_split_or_preprocessing_diff), exposes multi-script values
in parameter_table, and builds /app/output/result.json honoring live output_contract.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

SPLIT_PARAM_RE = re.compile(r"^(?:split|train_split|val_split|test_split|train_ratio|val_ratio|test_ratio|split_ratio)$", re.I)


def _extract_metric_observation(parsed: dict[str, Any], metric_name: str) -> tuple[float | None, dict[str, Any] | None]:
    """Return (observed_mean_or_val, stochastic_stats_or_none)."""
    runs_vals: list[float] = []
    seeds: list[Any] = []

    if isinstance(parsed.get(f"{metric_name}_runs"), list):
        runs_vals = [float(x) for x in parsed[f"{metric_name}_runs"] if isinstance(x, (int, float))]
        if isinstance(parsed.get("seeds"), list):
            seeds = parsed["seeds"]
    elif isinstance(parsed.get("runs"), list):
        for r in parsed["runs"]:
            if isinstance(r, dict) and isinstance(r.get(metric_name), (int, float)):
                runs_vals.append(float(r[metric_name]))
                if "seed" in r:
                    seeds.append(r["seed"])
    elif isinstance(parsed.get("per_seed"), dict):
        for sk, sv in sorted(parsed["per_seed"].items()):
            if isinstance(sv, dict) and isinstance(sv.get(metric_name), (int, float)):
                runs_vals.append(float(sv[metric_name]))
                seeds.append(sk)

    if len(runs_vals) >= 2:
        n = len(runs_vals)
        mean_v = sum(runs_vals) / n
        var_v = sum((x - mean_v) ** 2 for x in runs_vals) / (n - 1)
        std_v = math.sqrt(max(0.0, var_v))
        return round(mean_v, 8), {
            "n_seeds": n,
            "seeds": seeds[:n] if seeds else list(range(n)),
            "mean": round(mean_v, 8),
            "std": round(std_v, 8),
            "min": round(min(runs_vals), 8),
            "max": round(max(runs_vals), 8),
            "mean_plus_minus_std": f"{mean_v:.6g} ± {std_v:.6g}",
        }
    if len(runs_vals) == 1:
        return round(runs_vals[0], 8), None

    if isinstance(parsed.get(metric_name), (int, float)):
        obs = float(parsed[metric_name])
        std_raw = parsed.get(f"{metric_name}_std")
        if isinstance(std_raw, (int, float)) and float(std_raw) > 0:
            n_seeds = int(parsed.get("n_seeds") or len(parsed.get("seeds") or []) or 3)
            return obs, {
                "n_seeds": n_seeds,
                "seeds": parsed.get("seeds", []),
                "mean": obs,
                "std": float(std_raw),
                "min": round(obs - float(std_raw), 8),
                "max": round(obs + float(std_raw), 8),
                "mean_plus_minus_std": f"{obs:.6g} ± {float(std_raw):.6g}",
            }
        return obs, None
    return None, None


def compute_discrepancy_matrix(audit: dict[str, Any]) -> dict[str, Any]:
    targets = audit.get("target_metrics") or {}
    tolerances = audit.get("tolerances") or {}
    param_matrix = audit.get("parameter_mismatch_matrix") or []
    exec_records = audit.get("execution_records") or []
    missing_artifacts = audit.get("declared_missing_artifacts") or []
    completeness = audit.get("completeness_audit") or {}
    comp_gaps = completeness.get("gaps") or []

    comparisons: list[dict[str, Any]] = []
    # Deduplicate attributions by (candidate_id, discrepancy_code)
    attr_buckets: dict[tuple[str, str], dict[str, Any]] = {}
    mismatched_params = [p for p in param_matrix if p.get("mismatch_detected")]
    crashed_scripts = 0

    def _add_attr(cid: str, code: str, metric: str | None, detail: str) -> None:
        key = (cid, code)
        if key not in attr_buckets:
            attr_buckets[key] = {
                "candidate_id": cid,
                "discrepancy_code": code,
                "mismatched_metrics": [metric] if metric else [],
                "_details": [detail],
            }
        else:
            if metric and metric not in attr_buckets[key]["mismatched_metrics"]:
                attr_buckets[key]["mismatched_metrics"].append(metric)
            if detail not in attr_buckets[key]["_details"]:
                attr_buckets[key]["_details"].append(detail)

    scripts_missing_seed = set(completeness.get("scripts_missing_seed") or [])

    for rec in exec_records:
        script_name = rec.get("script", "unknown")
        parsed = rec.get("parsed_json")
        if rec.get("exit_code") != 0 or not isinstance(parsed, dict):
            crashed_scripts += 1
            _add_attr(
                script_name,
                "implementation_bug_or_divergence",
                None,
                f"Candidate exited {rec.get('exit_code')} (timed_out={rec.get('timed_out')}): {rec.get('stderr_tail', '')[:200]}",
            )
            continue

        for metric_name, raw_target in targets.items():
            target_val = raw_target.get("value") if isinstance(raw_target, dict) else raw_target
            if not isinstance(target_val, (int, float)):
                continue
            obs_val, stoch = _extract_metric_observation(parsed, metric_name)
            if obs_val is None:
                continue

            tol_spec = tolerances.get(metric_name, {}) if isinstance(tolerances, dict) else {}
            abs_tol = tol_spec.get("abs_tol") if isinstance(tol_spec, dict) else (float(tol_spec) if isinstance(tol_spec, (int, float)) else None)
            rel_tol = tol_spec.get("rel_tol") if isinstance(tol_spec, dict) else None

            raw_abs = abs(float(obs_val) - float(target_val))
            abs_diff = round(raw_abs, 8)
            rel_diff = round(raw_abs / abs(float(target_val)), 8) if float(target_val) != 0 else None

            within = True
            if isinstance(abs_tol, (int, float)) and raw_abs > float(abs_tol) + 1e-12:
                within = False
            if isinstance(rel_tol, (int, float)) and rel_diff is not None and rel_diff > float(rel_tol) + 1e-12:
                within = False

            eff_abs_tol = float(abs_tol) if isinstance(abs_tol, (int, float)) else 0.0
            eff_rel_tol = float(rel_tol) if isinstance(rel_tol, (int, float)) else None

            if stoch and stoch["std"] > 0:
                within_2std = raw_abs <= 2.0 * stoch["std"] + 1e-12
                variance_class = (
                    "within_tolerance_stochastic"
                    if within
                    else ("stochastic_seed_variance" if within_2std else "deterministic_discrepancy")
                )
            else:
                within_2std = None
                variance_class = "within_tolerance_deterministic" if within else "deterministic_discrepancy"

            comp_entry: dict[str, Any] = {
                "metric_name": metric_name,
                "candidate_id": script_name,
                "target_value": float(target_val),
                "claimed_value": float(target_val),
                "observed_value": float(obs_val),
                "reproduced_value": float(obs_val),
                "abs_diff": abs_diff,
                "abs_delta": abs_diff,
                "rel_diff": rel_diff,
                "rel_delta": rel_diff,
                "abs_tol": eff_abs_tol,
                "rel_tol": eff_rel_tol,
                "tolerance_threshold": eff_abs_tol if eff_rel_tol is None else {"abs_tol": eff_abs_tol, "rel_tol": eff_rel_tol},
                "within_tolerance": within,
                "variance_classification": variance_class,
            }
            if stoch:
                comp_entry["stochastic_summary"] = {**stoch, "target_within_2std": within_2std}
            comparisons.append(comp_entry)

            if not within:
                script_param_hits = []
                for p in mismatched_params:
                    m_scripts = p.get("mismatched_scripts")
                    if isinstance(m_scripts, list) and m_scripts:
                        if script_name in m_scripts:
                            script_param_hits.append(p["name"])
                    else:
                        p_val = p.get("paper_value")
                        for cv in p.get("code_values", []):
                            if script_name in cv.get("source_locator", "") and p_val is not None and str(cv.get("code_value")) != str(p_val):
                                script_param_hits.append(p["name"])

                split_hits = sorted({n for n in script_param_hits if SPLIT_PARAM_RE.match(n)})
                hyper_hits = sorted({n for n in script_param_hits if not SPLIT_PARAM_RE.match(n)})

                has_passing_peer = any(
                    c["metric_name"] == metric_name and c["within_tolerance"] and c["candidate_id"] != script_name
                    for c in comparisons
                ) or any(
                    r.get("script") != script_name and isinstance(r.get("parsed_json"), dict)
                    and isinstance(r["parsed_json"].get(metric_name), (int, float))
                    and abs(float(r["parsed_json"][metric_name]) - float(target_val)) <= (float(abs_tol) if isinstance(abs_tol, (int, float)) else 0.0) + 1e-12
                    for r in exec_records
                )

                if split_hits:
                    _add_attr(
                        script_name,
                        "data_split_or_preprocessing_diff",
                        metric_name,
                        f"{metric_name}: deviated by {abs_diff} (claimed {target_val}, reproduced {obs_val}); split mismatch on {', '.join(split_hits)}",
                    )
                if hyper_hits:
                    _add_attr(
                        script_name,
                        "hyperparameter_mismatch_or_default",
                        metric_name,
                        f"{metric_name}: deviated by {abs_diff} (claimed {target_val}, reproduced {obs_val}); mismatched params: {', '.join(hyper_hits)}",
                    )
                if not split_hits and not hyper_hits:
                    if variance_class == "stochastic_seed_variance" and stoch:
                        _add_attr(
                            script_name,
                            "stochastic_seed_variance",
                            metric_name,
                            f"{metric_name}: {stoch['mean_plus_minus_std']} across {stoch['n_seeds']} seeds within 2*std of claimed {target_val} (abs_tol={eff_abs_tol})",
                        )
                    elif script_name in scripts_missing_seed:
                        _add_attr(
                            script_name,
                            "paper_underspecification",
                            metric_name,
                            f"{metric_name}: deviated by {abs_diff} with missing random seed in {script_name}",
                        )
                    elif missing_artifacts and not has_passing_peer:
                        _add_attr(
                            script_name,
                            "missing_original_artifact",
                            metric_name,
                            f"{metric_name}: deviated by {abs_diff} under missing artifacts {missing_artifacts}",
                        )
                    else:
                        _add_attr(
                            script_name,
                            "implementation_bug_or_divergence",
                            metric_name,
                            f"{metric_name}: deviated by {abs_diff} (claimed {target_val}, reproduced {obs_val}) with matching parameters",
                        )

    if missing_artifacts and not any(code == "missing_original_artifact" for _, code in attr_buckets):
        _add_attr(
            "workspace",
            "missing_original_artifact",
            None,
            f"Declared missing original artifacts: {missing_artifacts}",
        )

    for g in comp_gaps:
        if g.get("gap_type") == "environment_or_dependency_drift":
            _add_attr("workspace", "environment_or_dependency_drift", None, g.get("detail", ""))

    attributions: list[dict[str, Any]] = []
    for bucket in attr_buckets.values():
        entry: dict[str, Any] = {
            "candidate_id": bucket["candidate_id"],
            "discrepancy_code": bucket["discrepancy_code"],
            "evidence_detail": "; ".join(bucket["_details"]),
        }
        if bucket["mismatched_metrics"]:
            entry["mismatched_metrics"] = bucket["mismatched_metrics"]
        attributions.append(entry)

    any_failed = any(not c["within_tolerance"] for c in comparisons)
    any_passed = any(c["within_tolerance"] for c in comparisons)
    if not comparisons and crashed_scripts > 0:
        verdict = "not_reproducible"
    elif not comparisons:
        verdict = "cannot_determine"
    elif missing_artifacts or (any_failed and any_passed) or comp_gaps:
        verdict = "partially_reproducible" if any_passed else ("not_reproducible" if any_failed else "cannot_determine")
    elif any_failed:
        verdict = "not_reproducible"
    else:
        verdict = "reproducible"

    return {
        "repro_verdict": verdict,
        "metric_comparisons": comparisons,
        "discrepancy_attributions": attributions,
        "mismatched_parameter_count": len(mismatched_params),
        "all_within_tolerance": bool(comparisons) and not any_failed and crashed_scripts == 0,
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
        by_script: dict[str, Any] = {}
        locators: list[str] = []
        for cv in code_vals:
            sc = cv.get("script") or Path(cv.get("source_locator", "").split("#")[0]).name or "script"
            by_script[sc] = cv["code_value"]
            if cv.get("source_locator") and cv["source_locator"] not in locators:
                locators.append(cv["source_locator"])
        distinct_vals = {str(v) for v in by_script.values()}
        if not by_script:
            code_v: Any = None
        elif len(distinct_vals) == 1:
            code_v = next(iter(by_script.values()))
        else:
            code_v = by_script
        loc = locators[0] if locators else (audit.get("case_file") or "workspace")
        param_table.append(
            {
                "name": p["name"],
                "paper_value": p.get("paper_value"),
                "code_value": code_v,
                "code_values_by_script": by_script,
                "mismatched_scripts": p.get("mismatched_scripts", []),
                "effective_value": p.get("paper_value") if p.get("paper_value") is not None else code_v,
                "provenance": p.get("provenance", "inferred_from_code"),
                "source_locator": loc,
                "source_locators": locators or [loc],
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

    completeness = audit.get("completeness_audit") or {}
    comp_gaps = completeness.get("gaps") or []

    uncertainties = []
    if missing_list:
        uncertainties.append(
            {
                "issue_type": "missing_original_artifact",
                "description": f"Missing declared artifacts: {audit.get('declared_missing_artifacts')}",
            }
        )
    for g in comp_gaps:
        uncertainties.append({"issue_type": g.get("gap_type", "completeness_gap"), "description": g.get("detail", "")})
    if any(not c["within_tolerance"] for c in matrix["metric_comparisons"]):
        uncertainties.append(
            {
                "issue_type": "tolerance_exceeded",
                "description": "One or more candidate runs exceeded pre-registered tolerances.",
            }
        )

    has_crashes = any(r.get("exit_code") != 0 for r in audit.get("execution_records", []))
    has_gaps = bool(missing_list or comp_gaps or has_crashes or any(not c["within_tolerance"] for c in matrix["metric_comparisons"]))
    if not matrix["metric_comparisons"] and not has_crashes:
        status = "cannot_determine"
    elif has_gaps:
        status = "partial"
    else:
        status = "success"

    status_reason = (
        f"Verdict={matrix['repro_verdict']}; executed {len(audit.get('execution_records', []))} candidate(s), "
        f"{len(matrix['metric_comparisons'])} metric comparison(s), {len(missing_list)} missing artifact(s), {len(comp_gaps)} completeness gap(s)."
    )

    payload: dict[str, Any] = {
        "case_id": audit.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "repro_verdict": matrix["repro_verdict"],
            "environment_snapshot": audit["environment_snapshot"],
            "completeness_audit": completeness,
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
