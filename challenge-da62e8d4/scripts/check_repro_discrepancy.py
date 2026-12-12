#!/usr/bin/env python3
"""
Deterministic Repro Discrepancy Matrix, NaN/Inf & Convergence Auditor,
and Output Contract Packager for challenge-da62e8d4.
"""

from __future__ import annotations
import argparse, json, math, re
from pathlib import Path
from typing import Any
from repro_common import apply_output_contract, discover_out_dir, discover_work_file, load_json_safe, write_json

SPLIT_PARAM_RE = re.compile(r"^(?:split|train_split|val_split|test_split|train_ratio|val_ratio|test_ratio|split_ratio)$", re.I)


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_non_finite_val(val: Any) -> bool:
    if isinstance(val, float) and not math.isfinite(val): return True
    return isinstance(val, str) and val.strip().lower() in ("nan", "inf", "+inf", "-inf", "infinity", "-infinity")


def _extract_metric_observation(parsed: dict[str, Any], metric_name: str) -> tuple[float | None, dict[str, Any] | None, bool]:
    """Return (observed_mean_or_val, stochastic_stats_or_none, non_finite_detected)."""
    runs_vals, seeds, non_finite = [], [], False
    if isinstance(parsed.get(f"{metric_name}_runs"), list):
        for x in parsed[f"{metric_name}_runs"]:
            if _is_non_finite_val(x): non_finite = True
            elif _is_finite_num(x): runs_vals.append(float(x))
        if isinstance(parsed.get("seeds"), list): seeds = parsed["seeds"]
    elif isinstance(parsed.get("runs"), list):
        for r in parsed["runs"]:
            if isinstance(r, dict) and (v := r.get(metric_name)) is not None:
                if _is_non_finite_val(v): non_finite = True
                elif _is_finite_num(v):
                    runs_vals.append(float(v))
                    if "seed" in r: seeds.append(r["seed"])
    elif isinstance(parsed.get("per_seed"), dict):
        for sk, sv in sorted(parsed["per_seed"].items()):
            if isinstance(sv, dict) and (v := sv.get(metric_name)) is not None:
                if _is_non_finite_val(v): non_finite = True
                elif _is_finite_num(v): runs_vals.append(float(v)); seeds.append(sk)

    if non_finite:
        return None, None, True
    if len(runs_vals) >= 2:
        n = len(runs_vals)
        mean_v = sum(runs_vals) / n
        std_v = math.sqrt(max(0.0, sum((x - mean_v) ** 2 for x in runs_vals) / (n - 1)))
        return round(mean_v, 8), {"n_seeds": n, "seeds": seeds[:n] if seeds else list(range(n)), "mean": round(mean_v, 8), "std": round(std_v, 8), "min": round(min(runs_vals), 8), "max": round(max(runs_vals), 8), "mean_plus_minus_std": f"{mean_v:.6g} ± {std_v:.6g}"}, False
    if len(runs_vals) == 1:
        return round(runs_vals[0], 8), None, False
    raw_v = parsed.get(metric_name)
    if _is_non_finite_val(raw_v):
        return None, None, True
    if _is_finite_num(raw_v):
        obs = float(raw_v)
        if _is_finite_num(std_raw := parsed.get(f"{metric_name}_std")) and float(std_raw) > 0:
            n_seeds = int(parsed.get("n_seeds") or len(parsed.get("seeds") or []) or 3)
            return obs, {"n_seeds": n_seeds, "seeds": parsed.get("seeds", []), "mean": obs, "std": float(std_raw), "min": round(obs - float(std_raw), 8), "max": round(obs + float(std_raw), 8), "mean_plus_minus_std": f"{obs:.6g} ± {float(std_raw):.6g}"}, False
        return obs, None, False
    return None, None, False


def _numerical_diagnostics(parsed: dict[str, Any]) -> dict[str, Any] | None:
    diag: dict[str, Any] = {}
    errs = [float(x) for x in (parsed.get("errors") or parsed.get("residuals") or []) if _is_finite_num(x) and float(x) > 0]
    steps = [float(x) for x in (parsed.get("step_sizes") or parsed.get("dt_steps") or []) if _is_finite_num(x) and float(x) > 0]
    if len(errs) >= 2:
        diag["monotone_decay"] = all(errs[i + 1] <= errs[i] for i in range(len(errs) - 1))
        if len(steps) == len(errs):
            orders = [math.log(errs[i] / errs[i + 1]) / math.log(steps[i] / steps[i + 1]) for i in range(len(errs) - 1) if abs(math.log(steps[i] / steps[i + 1])) > 1e-12]
            if orders: diag["empirical_convergence_order"] = round(sum(orders) / len(orders), 4)
    if _is_finite_num(ce := parsed.get("conservation_error") or parsed.get("invariant_drift")):
        diag["conservation_error"] = float(ce)
    return diag or None


def compute_discrepancy_matrix(audit: dict[str, Any]) -> dict[str, Any]:
    targets, tolerances = audit.get("target_metrics") or {}, audit.get("tolerances") or {}
    param_matrix, exec_records = audit.get("parameter_mismatch_matrix") or [], audit.get("execution_records") or []
    missing_artifacts, completeness = audit.get("declared_missing_artifacts") or [], audit.get("completeness_audit") or {}
    comp_gaps, mismatched_params = completeness.get("gaps") or [], [p for p in param_matrix if p.get("mismatch_detected")]
    scripts_missing_seed = set(completeness.get("scripts_missing_seed") or [])
    comparisons, attr_buckets, crashed_scripts, stability_diags = [], {}, 0, {}

    def _add_attr(cid: str, code: str, metric: str | None, detail: str) -> None:
        bucket = attr_buckets.setdefault((cid, code), {"candidate_id": cid, "discrepancy_code": code, "mismatched_metrics": [], "_details": []})
        if metric and metric not in bucket["mismatched_metrics"]: bucket["mismatched_metrics"].append(metric)
        if detail not in bucket["_details"]: bucket["_details"].append(detail)

    for rec in exec_records:
        script_name, parsed = rec.get("script", "unknown"), rec.get("parsed_json")
        if rec.get("exit_code") != 0 or not isinstance(parsed, dict):
            crashed_scripts += 1
            _add_attr(script_name, "implementation_bug_or_divergence", None, f"Candidate exited {rec.get('exit_code')} (timed_out={rec.get('timed_out')}): {rec.get('stderr_tail', '')[:200]}")
            continue
        if nd := _numerical_diagnostics(parsed): stability_diags[script_name] = nd

        for metric_name, raw_target in targets.items():
            target_val = raw_target.get("value") if isinstance(raw_target, dict) else raw_target
            if not _is_finite_num(target_val): continue
            obs_val, stoch, non_finite = _extract_metric_observation(parsed, metric_name)
            if obs_val is None and not non_finite: continue

            tol_spec = tolerances.get(metric_name, {}) if isinstance(tolerances, dict) else {}
            raw_abs_tol = tol_spec.get("abs_tol") if isinstance(tol_spec, dict) else (tol_spec if isinstance(tol_spec, (int, float)) else None)
            raw_rel_tol = tol_spec.get("rel_tol") if isinstance(tol_spec, dict) else None
            bad_abs_tol = raw_abs_tol is not None and (not _is_finite_num(raw_abs_tol) or float(raw_abs_tol) < 0)
            bad_rel_tol = raw_rel_tol is not None and (not _is_finite_num(raw_rel_tol) or float(raw_rel_tol) < 0)
            abs_tol = float(raw_abs_tol) if (_is_finite_num(raw_abs_tol) and float(raw_abs_tol) >= 0) else None
            rel_tol = float(raw_rel_tol) if (_is_finite_num(raw_rel_tol) and float(raw_rel_tol) >= 0) else None
            eff_abs = abs_tol if abs_tol is not None else 0.0
            eff_rel = rel_tol

            if non_finite or obs_val is None or not math.isfinite(obs_val):
                comparisons.append({
                    "metric_name": metric_name, "candidate_id": script_name, "target_value": float(target_val), "claimed_value": float(target_val),
                    "observed_value": None, "reproduced_value": None, "abs_diff": None, "abs_delta": None, "rel_diff": None, "rel_delta": None,
                    "abs_tol": eff_abs, "rel_tol": eff_rel, "tolerance_threshold": eff_abs if eff_rel is None else {"abs_tol": eff_abs, "rel_tol": eff_rel},
                    "within_tolerance": False, "non_finite_detected": True, "variance_classification": "numerical_divergence_or_nan",
                })
                _add_attr(script_name, "implementation_bug_or_divergence", metric_name, f"{metric_name}: non-finite (NaN/Inf) output observed vs claimed {target_val}")
                continue

            raw_abs = abs(float(obs_val) - float(target_val))
            abs_diff = round(raw_abs, 8)
            rel_diff = round(raw_abs / abs(float(target_val)), 8) if float(target_val) != 0 else None
            if bad_abs_tol or bad_rel_tol:
                within = False
            elif abs_tol is None and rel_tol is None:
                within = raw_abs <= 1e-12
            elif float(target_val) == 0.0 and abs_tol is None:
                within = raw_abs <= 1e-12
            else:
                within = not ((abs_tol is not None and raw_abs > abs_tol + 1e-12) or (rel_tol is not None and rel_diff is not None and rel_diff > rel_tol + 1e-12))

            if stoch and stoch["std"] > 0:
                within_2std = raw_abs <= 2.0 * stoch["std"] + 1e-12
                v_cls = "within_tolerance_stochastic" if within else ("stochastic_seed_variance" if within_2std else "deterministic_discrepancy")
            else:
                within_2std, v_cls = None, ("within_tolerance_deterministic" if within else "deterministic_discrepancy")

            tol_grid = [round(eff_abs * m, 8) for m in (0.5, 1.0, 2.0, 5.0)] if eff_abs > 0 else [1e-4, 1e-3, 1e-2, 5e-2]
            comp_entry: dict[str, Any] = {
                "metric_name": metric_name, "candidate_id": script_name, "target_value": float(target_val), "claimed_value": float(target_val),
                "observed_value": float(obs_val), "reproduced_value": float(obs_val), "abs_diff": abs_diff, "abs_delta": abs_diff,
                "rel_diff": rel_diff, "rel_delta": rel_diff, "abs_tol": eff_abs, "rel_tol": eff_rel,
                "tolerance_threshold": eff_abs if eff_rel is None else {"abs_tol": eff_abs, "rel_tol": eff_rel},
                "tolerance_sensitivity": {f"abs_tol_{t}": raw_abs <= t + 1e-12 for t in tol_grid},
                "within_tolerance": within, "variance_classification": v_cls,
            }
            if stoch: comp_entry["stochastic_summary"] = {**stoch, "target_within_2std": within_2std}
            comparisons.append(comp_entry)

            if not within:
                script_hits = []
                for p in mismatched_params:
                    if isinstance(ms := p.get("mismatched_scripts"), list) and ms:
                        if script_name in ms: script_hits.append(p["name"])
                    elif any(script_name in cv.get("source_locator", "") and p.get("paper_value") is not None and str(cv.get("code_value")) != str(p["paper_value"]) for cv in p.get("code_values", [])):
                        script_hits.append(p["name"])
                split_hits, hyper_hits = sorted({n for n in script_hits if SPLIT_PARAM_RE.match(n)}), sorted({n for n in script_hits if not SPLIT_PARAM_RE.match(n)})
                has_peer = any(r.get("script") != script_name and isinstance(pj := r.get("parsed_json"), dict) and _is_finite_num(pj.get(metric_name)) and abs(float(pj[metric_name]) - float(target_val)) <= eff_abs + 1e-12 for r in exec_records)
                if split_hits: _add_attr(script_name, "data_split_or_preprocessing_diff", metric_name, f"{metric_name}: deviated by {abs_diff}; split mismatch on {', '.join(split_hits)}")
                if hyper_hits: _add_attr(script_name, "hyperparameter_mismatch_or_default", metric_name, f"{metric_name}: deviated by {abs_diff}; mismatched params: {', '.join(hyper_hits)}")
                if not split_hits and not hyper_hits:
                    if v_cls == "stochastic_seed_variance" and stoch: _add_attr(script_name, "stochastic_seed_variance", metric_name, f"{metric_name}: {stoch['mean_plus_minus_std']} across {stoch['n_seeds']} seeds within 2*std of {target_val}")
                    elif script_name in scripts_missing_seed: _add_attr(script_name, "paper_underspecification", metric_name, f"{metric_name}: deviated by {abs_diff} with missing random seed in {script_name}")
                    elif missing_artifacts and not has_peer: _add_attr(script_name, "missing_original_artifact", metric_name, f"{metric_name}: deviated by {abs_diff} under missing artifacts {missing_artifacts}")
                    else: _add_attr(script_name, "implementation_bug_or_divergence", metric_name, f"{metric_name}: deviated by {abs_diff} (claimed {target_val}, reproduced {obs_val}) with matching parameters")

    if missing_artifacts and not any(code == "missing_original_artifact" for _, code in attr_buckets):
        _add_attr("workspace", "missing_original_artifact", None, f"Declared missing original artifacts: {missing_artifacts}")
    for g in comp_gaps:
        if g.get("gap_type") == "environment_or_dependency_drift": _add_attr("workspace", "environment_or_dependency_drift", None, g.get("detail", ""))

    attributions = [{"candidate_id": b["candidate_id"], "discrepancy_code": b["discrepancy_code"], "evidence_detail": "; ".join(b["_details"]), **({"mismatched_metrics": b["mismatched_metrics"]} if b["mismatched_metrics"] else {})} for b in attr_buckets.values()]
    any_failed, any_passed = any(not c["within_tolerance"] for c in comparisons), any(c["within_tolerance"] for c in comparisons)
    verdict = "not_reproducible" if (not comparisons and crashed_scripts > 0) else ("cannot_determine" if not comparisons else (("partially_reproducible" if any_passed else ("not_reproducible" if any_failed else "cannot_determine")) if (missing_artifacts or (any_failed and any_passed) or comp_gaps) else ("not_reproducible" if any_failed else "reproducible")))
    return {"repro_verdict": verdict, "metric_comparisons": comparisons, "discrepancy_attributions": attributions, "mismatched_parameter_count": len(mismatched_params), "all_within_tolerance": bool(comparisons) and not any_failed and crashed_scripts == 0, **({"stability_diagnostics": stability_diags} if stability_diags else {})}


def build_result_json(audit: dict[str, Any], matrix: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    param_table = []
    for p in audit.get("parameter_mismatch_matrix", []):
        by_script, locators = {}, []
        for cv in p.get("code_values", []):
            sc = cv.get("script") or Path(cv.get("source_locator", "").split("#")[0]).name or "script"
            by_script[sc] = cv["code_value"]
            if cv.get("source_locator") and cv["source_locator"] not in locators: locators.append(cv["source_locator"])
        code_v = None if not by_script else (next(iter(by_script.values())) if len({str(v) for v in by_script.values()}) == 1 else by_script)
        loc = locators[0] if locators else (audit.get("case_file") or "workspace")
        param_table.append({"name": p["name"], "paper_value": p.get("paper_value"), "code_value": code_v, "code_values_by_script": by_script, "mismatched_scripts": p.get("mismatched_scripts", []), "effective_value": p.get("paper_value") if p.get("paper_value") is not None else code_v, "provenance": p.get("provenance", "inferred_from_code"), "source_locator": loc, "source_locators": locators or [loc]})

    missing_list = [{"artifact_id": str(m), "impact": "Original artifact absent; bounded to supplied inputs."} for m in (audit.get("declared_missing_artifacts") or [])]
    evidence = [{"element_id": f"E-EXEC-{i}", "source_document_id": r.get("script", "candidate"), "locator": "stdout", "verbatim_excerpt": (r.get("stdout_tail") or r.get("command") or "")[:200].strip() or r.get("script", "exec")} for i, r in enumerate(audit.get("execution_records", []), 1)]
    if not evidence:
        evidence.append({"element_id": "E-ENV-1", "source_document_id": audit.get("case_file") or "workspace", "locator": "environment_snapshot", "verbatim_excerpt": f"python_version={audit['environment_snapshot']['python_version']}"})

    completeness = audit.get("completeness_audit") or {}
    comp_gaps = completeness.get("gaps") or []
    uncertainties = ([{"issue_type": "missing_original_artifact", "description": f"Missing declared artifacts: {audit.get('declared_missing_artifacts')}"}] if missing_list else []) + [{"issue_type": g.get("gap_type", "completeness_gap"), "description": g.get("detail", "")} for g in comp_gaps] + [{"issue_type": "parse_warning", "description": w} for w in audit.get("parse_warnings", [])]
    if any(not c["within_tolerance"] for c in matrix["metric_comparisons"]):
        uncertainties.append({"issue_type": "tolerance_exceeded", "description": "One or more candidate runs exceeded pre-registered tolerances or emitted non-finite values."})

    has_crashes = any(r.get("exit_code") != 0 for r in audit.get("execution_records", []))
    has_gaps = bool(missing_list or comp_gaps or has_crashes or any(not c["within_tolerance"] for c in matrix["metric_comparisons"]) or audit.get("parse_warnings"))
    status = "cannot_determine" if (not matrix["metric_comparisons"] and not has_crashes) else ("partial" if has_gaps else "success")
    payload: dict[str, Any] = {
        "case_id": audit.get("case_id", ""), "status": status,
        "status_reason": f"Verdict={matrix['repro_verdict']}; executed {len(audit.get('execution_records', []))} candidate(s), {len(matrix['metric_comparisons'])} metric comparison(s), {len(missing_list)} missing artifact(s), {len(comp_gaps)} completeness gap(s).",
        "result": {"repro_verdict": matrix["repro_verdict"], "environment_snapshot": audit["environment_snapshot"], "completeness_audit": completeness, "missing_artifacts": missing_list, "parameter_table": param_table, "execution_records": audit.get("execution_records", []), "metric_comparisons": matrix["metric_comparisons"], "discrepancy_attributions": matrix["discrepancy_attributions"], **({"stability_diagnostics": matrix["stability_diagnostics"]} if "stability_diagnostics" in matrix else {})},
        "evidence": evidence, "uncertainties": uncertainties,
    }
    payload = apply_output_contract(payload, audit.get("output_contract", {}), out_dir)
    write_json(out_dir / "result.json", payload)
    return payload


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute repro discrepancy matrix & optionally build result.json.")
    ap.add_argument("--audit-json", default=""); ap.add_argument("--out", default="/app/work/discrepancy_matrix.json")
    ap.add_argument("--build-result", action="store_true"); ap.add_argument("--out-dir", default="")
    args = ap.parse_args()
    audit_path = discover_work_file(args.audit_json, "repro_audit.json")
    audit, err = load_json_safe(audit_path)
    if err or not isinstance(audit, dict): raise ValueError(f"Invalid audit JSON ({audit_path}): {err}")
    matrix = compute_discrepancy_matrix(audit)
    out_path = Path.cwd() / "work" / "discrepancy_matrix.json" if (args.out == "/app/work/discrepancy_matrix.json" and not Path("/app").exists()) else Path(args.out)
    write_json(out_path, matrix)
    if args.build_result: build_result_json(audit, matrix, discover_out_dir(args.out_dir))
    print(json.dumps({"verdict": matrix["repro_verdict"], "comparisons": len(matrix["metric_comparisons"]), "attributions": len(matrix["discrepancy_attributions"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
