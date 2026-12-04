#!/usr/bin/env python3
"""
Deterministic <2s Novelty-vs-Feasibility-vs-Risk Rubric Scorer & Contract
Packager for challenge-041f89c5 (V2).

Computes explicit 0-100 rubric scores across:
  1. Novelty (4 axes, strictly bounded to local_bounded_sources)
  2. Conditional Feasibility (5 prerequisites: data, compute, experimental_setup, time_window, team_capability)
  3. Risk & Comparability (metric mismatch, baseline conflict, assumption count)
and optionally packages /app/output/result.json honoring live output_contract.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

PREREQ_KEYS = ("data", "compute", "experimental_setup", "time_window", "team_capability")


def score_rubric(audit: dict[str, Any]) -> dict[str, Any]:
    prior_works = audit.get("prior_works", [])
    constraints = audit.get("declared_constraints") or {}
    proposal_raw = audit.get("proposal_summary") or ""
    proposal_text = json.dumps(proposal_raw, ensure_ascii=False).lower() if isinstance(proposal_raw, dict) else str(proposal_raw).lower()

    # 1. Prior work comparability matrix (anchored deterministically to first work)
    tasks = {w.get("task", "").lower() for w in prior_works if w.get("task")}
    metrics = {w.get("evaluation_metric", "").lower() for w in prior_works if w.get("evaluation_metric")}
    primary_task = next((w.get("task", "").lower() for w in prior_works if w.get("task")), "")
    primary_metric = next((w.get("evaluation_metric", "").lower() for w in prior_works if w.get("evaluation_metric")), "")

    prior_matrix = []
    incomparable_count = 0
    for w in prior_works:
        wt = w.get("task", "").lower()
        wm = w.get("evaluation_metric", "").lower()
        if len(tasks) > 1 and wt and wt != primary_task:
            comp = "incomparable"
            reason = f"Different task scope ({w.get('task')}) vs primary task ({primary_task})."
            incomparable_count += 1
        elif len(metrics) > 1 and wm and wm != primary_metric:
            comp = "partially_comparable"
            reason = f"Different evaluation metric ({w.get('evaluation_metric')}) vs ({primary_metric})."
            incomparable_count += 1
        else:
            comp = "directly_comparable"
            reason = ""
        item = {
            "work_id": w["work_id"],
            "task": w.get("task") or "unreported",
            "method": w.get("method") or "unreported",
            "dataset": w.get("dataset") or "unreported",
            "evaluation_metric": w.get("evaluation_metric") or "unreported",
            "key_finding": w.get("key_finding") or "unreported",
            "comparability_status": comp,
        }
        if reason:
            item["incomparable_reason"] = reason
        prior_matrix.append(item)

    # 2. Novelty score (bounded to local corpus)
    method_overlap = sum(1 for w in prior_works if w.get("method") and w["method"].lower() in proposal_text)
    if not prior_works:
        nov_verdict = "cannot_determine_from_local_corpus"
        novelty_score = 40
    elif method_overlap == 0:
        nov_verdict = "novel_within_local_corpus"
        novelty_score = 78
    elif method_overlap < len(prior_works):
        nov_verdict = "partially_covered_by_prior"
        novelty_score = 62
    else:
        nov_verdict = "already_covered_by_prior"
        novelty_score = 32

    novelty_assessment = [
        {
            "claim_id": "N1",
            "novelty_dimension": "scenario_transfer" if incomparable_count else "method_innovation",
            "verdict": nov_verdict,
            "closest_prior_work_ids": [w["work_id"] for w in prior_works[:3]] or ["NONE_IN_CORPUS"],
            "boundary_rationale": f"Bounded strictly to {len(prior_works)} local prior work(s); method overlap={method_overlap}.",
        }
    ]

    # 3. Feasibility prerequisites & score
    prereqs: dict[str, dict[str, str]] = {}
    verified_cnt = 0
    assumed_cnt = 0
    blocked_cnt = 0
    for pk in PREREQ_KEYS:
        val = constraints.get(pk) if isinstance(constraints, dict) else None
        if isinstance(val, dict) and val.get("status") in ("verified_in_input", "explicit_assumption", "missing_or_blocked"):
            st = val["status"]
            det = str(val.get("detail") or f"{pk} declared in input constraints.")
        elif val:
            st = "verified_in_input"
            det = f"Specified in constraints: {val}"
        else:
            st = "explicit_assumption"
            det = f"Not explicitly verified in local input; treated as explicit assumption for {pk}."
        if st == "verified_in_input":
            verified_cnt += 1
        elif st == "explicit_assumption":
            assumed_cnt += 1
        else:
            blocked_cnt += 1
        prereqs[pk] = {"status": st, "detail": det}

    feasibility_score = max(0, min(100, verified_cnt * 20 + assumed_cnt * 8))
    if blocked_cnt > 0:
        overall_feas = "blocked_or_infeasible"
    elif assumed_cnt > 0:
        overall_feas = "feasible_conditional" if verified_cnt >= 1 else "partially_feasible"
    else:
        overall_feas = "feasible_conditional"

    failure_risks = []
    if assumed_cnt > 0:
        failure_risks.append(f"{assumed_cnt} prerequisite(s) remain unverified explicit assumptions.")
    if incomparable_count > 0:
        failure_risks.append(f"{incomparable_count} prior work(s) use non-aligned metrics or task scopes.")
    if not failure_risks:
        failure_risks.append("Local corpus coverage may omit concurrent unindexed benchmarks.")

    # 4. Risk score (0-100, higher = more risk)
    risk_score = min(100, 20 + assumed_cnt * 12 + blocked_cnt * 20 + incomparable_count * 10)
    if blocked_cnt > 0 or novelty_score < 40:
        rec = "revise_scope"
    elif assumed_cnt >= 3 or risk_score >= 65:
        rec = "conditional_hold"
    else:
        rec = "proceed_with_verification"

    return {
        "prior_work_matrix": prior_matrix,
        "novelty_assessment": novelty_assessment,
        "feasibility_audit": {
            "overall_feasibility": overall_feas,
            "prerequisites": prereqs,
            "failure_risks": failure_risks,
        },
        "rubric_scores": {
            "novelty_score": novelty_score,
            "feasibility_score": feasibility_score,
            "risk_score": risk_score,
            "overall_recommendation": rec,
            "corpus_boundary": "local_bounded_sources",
        },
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
                    tf.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            elif fname not in payload:
                if fname == "deliverable":
                    payload[fname] = payload["result"]
                elif fname in payload.get("result", {}):
                    payload[fname] = payload["result"][fname]
                else:
                    payload[fname] = payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload:
                payload[fname] = payload.get("result", {}).get(fname, payload.get("result"))
    return payload


def build_result_json(audit: dict[str, Any], rubric: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    prior_works = audit.get("prior_works", [])
    prop = audit.get("proposal_summary")
    subj = prop.get("subject", "Proposed research topic") if isinstance(prop, dict) else (str(prop)[:120] or "Proposed research topic")

    question_formulation = {
        "target_subject": subj,
        "key_variables": "Independent intervention/method vs. primary evaluation metric under controlled confounders",
        "comparison_baseline": prior_works[0]["work_id"] if prior_works else "Unreported baseline",
        "expected_claim": "Proposed approach improves target metric on comparable splits without inflating compute cost",
        "falsification_condition": "Hypothesis fails if target metric improvement is <= 0 or statistically indistinguishable from baseline",
    }

    conflicting_evidence = [
        {"work_id": w["work_id"], "conflict_note": w.get("incomparable_reason", "")}
        for w in rubric["prior_work_matrix"]
        if w["comparability_status"] != "directly_comparable"
    ]

    evidence = [
        {
            "element_id": w["work_id"],
            "source_document_id": w.get("source_file", "case.json"),
            "locator": f"prior_works[{i}]",
            "verbatim_excerpt": w.get("key_finding") or w.get("title") or w["work_id"],
        }
        for i, w in enumerate(prior_works[:12])
    ]
    if not evidence:
        evidence.append(
            {
                "element_id": "E-BOUNDARY",
                "source_document_id": audit.get("case_file") or "workspace",
                "locator": "audit",
                "verbatim_excerpt": "local_bounded_sources",
            }
        )

    prereqs = rubric["feasibility_audit"]["prerequisites"]
    has_assumptions = any(v["status"] != "verified_in_input" for v in prereqs.values())
    uncertainties = []
    if has_assumptions:
        uncertainties.append(
            {
                "issue_type": "unverified_prerequisite_assumption",
                "description": "One or more feasibility prerequisites rely on explicit assumptions or remain blocked.",
            }
        )
    uncertainties.append(
        {
            "issue_type": "local_corpus_boundary",
            "description": f"Novelty evaluated strictly against {len(prior_works)} local prior work(s).",
        }
    )

    rs = rubric["rubric_scores"]
    status = "partial" if (has_assumptions or not prior_works) else "success"
    status_reason = (
        f"Evaluated {len(prior_works)} prior work(s); novelty={rs['novelty_score']}, "
        f"feasibility={rs['feasibility_score']}, risk={rs['risk_score']} ({rs['overall_recommendation']})."
    )

    payload: dict[str, Any] = {
        "case_id": audit.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "question_formulation": question_formulation,
            "prior_work_matrix": rubric["prior_work_matrix"],
            "novelty_assessment": rubric["novelty_assessment"],
            "feasibility_audit": rubric["feasibility_audit"],
            "conflicting_evidence": conflicting_evidence,
            "rubric_scores": rs,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    payload = apply_output_contract(payload, audit.get("output_contract", {}), out_dir)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Score novelty-vs-feasibility-vs-risk rubric & optionally build result.json.")
    parser.add_argument("--audit-json", default="/app/work/topic_audit.json")
    parser.add_argument("--out", default="/app/work/topic_rubric.json")
    parser.add_argument("--build-result", action="store_true")
    parser.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()

    apath = Path(args.audit_json)
    if args.audit_json == "/app/work/topic_audit.json" and not apath.exists():
        apath = Path.cwd() / "work" / "topic_audit.json"
    audit = json.loads(apath.read_text(encoding="utf-8"))

    rubric = score_rubric(audit)
    out_path = Path(args.out)
    if args.out == "/app/work/topic_rubric.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "topic_rubric.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rubric, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.build_result:
        res_dir = Path(args.out_dir)
        if args.out_dir == "/app/output" and not Path("/app").exists():
            res_dir = Path.cwd() / "output"
        build_result_json(audit, rubric, res_dir)

    rs = rubric["rubric_scores"]
    print(json.dumps({"novelty": rs["novelty_score"], "feasibility": rs["feasibility_score"], "risk": rs["risk_score"], "rec": rs["overall_recommendation"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
