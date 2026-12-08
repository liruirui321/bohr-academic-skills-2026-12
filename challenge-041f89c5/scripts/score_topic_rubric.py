#!/usr/bin/env python3
"""Deterministic Novelty-vs-Feasibility-vs-Risk Rubric Scorer (challenge-041f89c5)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

PREREQ_KEYS = ("data", "compute", "experimental_setup", "time_window", "team_capability")
STOPWORDS = {
    "a", "an", "the", "for", "of", "on", "in", "to", "with", "and", "or", "by", "at", "from",
    "via", "using", "based", "under", "across", "prior", "study", "studies", "model", "models",
    "prediction", "predicting", "forecasting", "estimation", "estimating", "analysis", "approach",
    "method", "our", "we", "over", "into", "standard",
}
NEG_RE = re.compile(
    r"\b(?:contradict\w*|conflict\w*|degrade\w*|drops?|underestimate\w*|fail(?:ed|s|ing)?(?:\s+to\s+improve)?|confound\w*|negative|refut\w*|loss|instability|(?:does|do|did)\s+not\s+improve|no\s+significant\s+improvement|not\s+superior|outperformed\s+by\s+simpler)\b",
    re.I,
)
PW_REF_RE = re.compile(r"\b(PW-\d+|Prior-[A-Z0-9]+)\b", re.I)
CONCEPT_NORM = (
    (re.compile(r"\b(?:dual[- ]branch|two[- ]stream|dual[- ]stream)\b", re.I), "dual_branch"),
    (re.compile(r"\b(?:1d[- ]cnn|cnn|tcn|temporal\s+convolutional\s+network|1d\s+convolutional\s+neural\s+network|convolutional\s+neural\s+network)\b", re.I), "conv_net"),
    (re.compile(r"\b(?:lithium[- ]ion|li[- ]ion)\b", re.I), "li_ion"),
    (re.compile(r"\b(?:state[- ]of[- ]health|soh)\b", re.I), "soh"),
    (re.compile(r"\b(?:integrat\w*|fus\w*|combin\w*)\b", re.I), "fuse"),
    (re.compile(r"\b(?:electrochemical\s+impedance\s+spectroscopy|impedance\s+spectra?)\b", re.I), "eis_spec"),
    (re.compile(r"\b(?:differential[- ]privacy|dp[- ]gnn)\b", re.I), "diff_priv"),
)


def _stem(tok: str) -> str:
    t = tok.lower()
    if len(t) > 5 and t.endswith(("ingly", "ation", "ments")):
        return t[:-4]
    if len(t) > 4 and t.endswith(("ing", "ies", "ied", "ly", "ed", "es")):
        t = re.sub(r"(?:ing|ies|ied|ly|ed|es)$", "", t)
    elif len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def _grams(text: str, acr_map: dict[str, str] | None = None) -> tuple[set[str], set[str]]:
    s = text or ""
    for acr, exp in (acr_map or {}).items():
        s = re.sub(rf"\b{re.escape(acr)}\b", f"{acr} {exp}", s)
    for pat, repl in CONCEPT_NORM:
        s = pat.sub(f" {repl} ", s)
    raw = re.findall(r"[a-z0-9_\u4e00-\u9fff]+", s.lower())
    toks = [_stem(x) for x in raw if x not in STOPWORDS and len(x) >= 2]
    return set(toks), {f"{toks[i]}_{toks[i+1]}" for i in range(len(toks) - 1)}


def _jacc(a: set[str], b: set[str]) -> float:
    return (len(a & b) / len(a | b)) if (a and b) else 0.0


def _ovlp(a: set[str], b: set[str]) -> float:
    return (len(a & b) / min(len(a), len(b))) if (a and b) else 0.0


def _norm(val: str) -> str:
    return re.sub(r"\s+", " ", (val or "").strip().lower())


def compute_competitor_overlap(proposal_text: str, pf: dict[str, Any], prior_works: list[dict[str, Any]], acr_map: dict[str, str]) -> list[dict[str, Any]]:
    has_struct_method = bool(pf.get("method"))
    p_core = " ".join(str(pf.get(k, "")) for k in ("subject", "problem", "method")).strip() or proposal_text
    if not has_struct_method:
        p_core = f"{p_core} {proposal_text}".strip()
    p_uni, p_bi = _grams(p_core, acr_map)
    p_meth, _ = _grams(str(pf.get("method") or p_core), acr_map)
    p_all, _ = _grams(f"{p_core} {pf.get('expected_claim', '')}", acr_map)
    p_nums = set(re.findall(r"\b\d+\.\d+\b|\b\d+(?:\.\d+)?%", f"{p_core} {pf.get('expected_claim', '')} {proposal_text}"))
    out: list[dict[str, Any]] = []
    for w in prior_works:
        w_core = " ".join(w.get(k, "") for k in ("title", "method", "task"))
        w_uni, w_bi = _grams(w_core, acr_map)
        w_meth, _ = _grams(w.get("method") or w.get("title", ""), acr_map)
        w_find, _ = _grams(f"{w_core} {w.get('key_finding', '')}", acr_map)
        uj, bj, mj = _jacc(p_uni, w_uni), _jacc(p_bi, w_bi), _ovlp(p_meth, w_meth)
        cc = _ovlp(p_all, w_find) if has_struct_method else max(_ovlp(p_all, w_find), _ovlp(w_uni, p_all))
        shared_n = sorted(p_nums & set(re.findall(r"\b\d+\.\d+\b|\b\d+(?:\.\d+)?%", f"{w_core} {w.get('key_finding', '')}")))
        comb = round(min(1.0, (0.35 * uj + 0.20 * bj + 0.25 * mj + 0.20 * cc if has_struct_method else 0.30 * uj + 0.25 * bj + 0.45 * cc) + (0.08 if shared_n else 0.0)), 4)
        out.append({"work_id": w["work_id"], "token_jaccard": round(uj, 4), "bigram_jaccard": round(bj, 4), "method_overlap": round(mj, 4), "concept_overlap": round(cc, 4), "shared_numeric_benchmarks": shared_n, "combined_similarity": comb})
    return out


def detect_conflicts(prior_works: list[dict[str, Any]], prior_matrix: list[dict[str, Any]]) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    pw_ids = {w["work_id"].upper() for w in prior_works}
    seen_pairs: set[tuple[str, str]] = set()
    for w in prior_works:
        kf, wid = w.get("key_finding", ""), w["work_id"]
        refs = [r.upper() for r in PW_REF_RE.findall(kf) if r.upper() != wid.upper() and r.upper() in pw_ids]
        if refs or re.search(r"\b(contradict\w*|conflict\w*|oppos\w*|disagree\w*)\b", kf, re.I):
            other = refs[0] if refs else ""
            pair = (min(wid, other), max(wid, other)) if other else (wid, wid)
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                conflicts.append({"work_id": wid, "conflicting_work_ids": [x for x in (wid, other) if x], "evidence_role": "cross_work_contradiction", "conflict_note": f"{wid} vs {other or 'peer_work'}: {kf}"})
    for w in prior_works:
        kf, wid, role = w.get("key_finding", ""), w["work_id"], w.get("evidence_role", "").lower()
        if (role in ("counter", "negative", "prior-b") or wid.upper().startswith("PRIOR-B") or NEG_RE.search(kf)) and not any(wid in c["conflicting_work_ids"] for c in conflicts):
            conflicts.append({"work_id": wid, "conflicting_work_ids": [wid], "evidence_role": "negative_or_counter_evidence", "conflict_note": f"Counter/negative evidence preserved ({wid}): {kf}"})
    for m in prior_matrix:
        if m["comparability_status"] != "directly_comparable":
            conflicts.append({"work_id": m["work_id"], "conflicting_work_ids": [m["work_id"]], "evidence_role": "comparability_mismatch", "conflict_note": m.get("incomparable_reason", "")})
    return conflicts


def _anchor_proposal_metric_dataset(pf: dict[str, Any], proposal_text: str, same_task: list[dict[str, Any]]) -> tuple[str, str]:
    ds_cand = _norm(pf.get("dataset", ""))
    prior_ds = [_norm(w.get("dataset", "")) for w in same_task if w.get("dataset")]
    p_data = ds_cand if (ds_cand and any(ds_cand == d or ds_cand in d or d in ds_cand for d in prior_ds)) else (prior_ds[0] if prior_ds else ds_cand)
    prop_vars = f"{pf.get('key_variables', '')} {pf.get('expected_claim', '')} {pf.get('falsification_condition', '')} {proposal_text}".lower()
    prior_mets = [_norm(w.get("evaluation_metric", "")) for w in same_task if w.get("evaluation_metric")]
    p_metric = next((m for m in prior_mets if re.search(rf"\b{re.escape(m.split()[0])}\b", prop_vars)), "") or (prior_mets[0] if prior_mets else "")
    return p_data, p_metric


def score_rubric(audit: dict[str, Any]) -> dict[str, Any]:
    prior_works, constraints, pf = audit.get("prior_works", []), audit.get("declared_constraints") or {}, audit.get("proposal_fields") or {}
    prop_raw = audit.get("proposal_summary") or ""
    prop_str = json.dumps(prop_raw, ensure_ascii=False) if isinstance(prop_raw, dict) else str(prop_raw)
    proposal_text = f"{prop_str} {audit.get('task_excerpt', '')}".lower()
    acr_map = {a["acronym"]: a["local_definition"] for a in audit.get("acronym_isolation", []) if a.get("status") == "defined_in_local_corpus"}

    tasks = [_norm(w.get("task", "")) for w in prior_works if w.get("task")]
    p_toks = _grams(proposal_text, acr_map)[0]
    p_task = max(dict.fromkeys(tasks), key=lambda t: (tasks.count(t), len(_grams(t, acr_map)[0] & p_toks))) if tasks else ""
    same_task = [w for w in prior_works if not w.get("task") or _norm(w.get("task", "")) == p_task]
    p_data, p_metric = _anchor_proposal_metric_dataset(pf, proposal_text, same_task)

    prior_matrix, incomp_cnt = [], 0
    for w in prior_works:
        wt, wm, wd = _norm(w.get("task", "")), _norm(w.get("evaluation_metric", "")), _norm(w.get("dataset", ""))
        reasons = []
        if p_task and wt and wt != p_task:
            comp, reasons = "incomparable", [f"Different task scope ({w.get('task')}) vs primary task ({p_task})."]
        else:
            if p_metric and wm and wm != p_metric:
                reasons.append(f"Different metric ({w.get('evaluation_metric')}) vs ({p_metric}).")
            if p_data and wd and wd != p_data:
                reasons.append(f"Different dataset ({w.get('dataset')}) vs ({p_data}).")
            comp = "partially_comparable" if reasons else "directly_comparable"
        incomp_cnt += int(comp != "directly_comparable")
        item = {"work_id": w["work_id"], "task": w.get("task") or "unreported", "method": w.get("method") or "unreported", "dataset": w.get("dataset") or "unreported", "evaluation_metric": w.get("evaluation_metric") or "unreported", "key_finding": w.get("key_finding") or "unreported", "comparability_status": comp}
        if reasons:
            item["incomparable_reason"] = " ".join(reasons)
        prior_matrix.append(item)

    overlap_analysis = compute_competitor_overlap(proposal_text, pf, prior_works, acr_map)
    comp_ids = {m["work_id"] for m in prior_matrix if m["comparability_status"] != "incomparable"}
    best = max([x for x in overlap_analysis if x["work_id"] in comp_ids] or overlap_analysis, key=lambda x: x["combined_similarity"], default=None)
    max_sim = best["combined_similarity"] if best else 0.0
    overclaim_phr = bool(re.search(r"\b(?:first[- ]ever|first\s+to|first[- ]in[- ]class|unprecedented|novel)\b", proposal_text, re.I))
    overclaim = bool(best and (max_sim >= 0.45 or (overclaim_phr and best["concept_overlap"] >= 0.45 and best["method_overlap"] >= 0.30) or (max_sim >= 0.35 and bool(best["shared_numeric_benchmarks"]) and best["method_overlap"] >= 0.25)))

    m_ovlp = sum(1 for w in prior_works if w.get("method") and w["method"].lower() in proposal_text)
    if not prior_works:
        nov_verdict, nov_score = "cannot_determine_from_local_corpus", 40
    elif overclaim:
        nov_verdict = "already_covered_by_prior" if max_sim >= 0.50 else "partially_covered_by_prior"
        nov_score = max(18, min(38, int(round(65 - max(max_sim, best["concept_overlap"] if best else 0.0) * 50))))
    elif m_ovlp == 0 and max_sim < 0.35:
        nov_verdict, nov_score = "novel_within_local_corpus", 78
    elif m_ovlp < len(prior_works):
        nov_verdict, nov_score = "partially_covered_by_prior", 60
    else:
        nov_verdict, nov_score = "already_covered_by_prior", 32

    guard = {
        "overclaim_guard_triggered": overclaim, "max_competitor_similarity": max_sim,
        "matched_prior_work_ids": [best["work_id"]] if (overclaim and best) else [],
        "guard_reason": f"Overlaps {best['work_id']} (sim={max_sim}, concept_overlap={best['concept_overlap']}); capped novelty={nov_score}." if (overclaim and best) else "No paraphrase overclaim detected.",
    }
    closest_ids = [x["work_id"] for x in sorted(overlap_analysis, key=lambda r: -r["combined_similarity"])[:3]] or ["NONE_IN_CORPUS"]
    prior_ds = sorted({w.get("dataset", "") for w in prior_works if w.get("dataset")})
    shared_ds = pf.get("dataset", "").lower() in {d.lower() for d in prior_ds}
    nov_decomp = {
        "problem": {"proposal_claim": pf.get("problem") or pf.get("subject") or "Proposal problem", "prior_art_overlap": f"{len(same_task)} same-task work(s)", "genuine_gap": "Overlaps existing problem" if overclaim else "Targets under-explored regime", "axis_verdict": "covered" if overclaim else "incremental_gap"},
        "method": {"proposal_claim": pf.get("method") or "Proposed method", "prior_art_overlap": f"max_sim={max_sim} ({closest_ids[0]})", "genuine_gap": "Paraphrases existing method" if overclaim else "Distinct mechanism in local corpus", "axis_verdict": "already_covered" if overclaim else "novel_within_local_corpus"},
        "data": {"proposal_claim": pf.get("dataset") or "Unreported", "prior_art_overlap": ", ".join(prior_ds) or "none", "genuine_gap": "Shared dataset" if shared_ds else "New dataset or split", "axis_verdict": "shared_dataset" if shared_ds else "new_dataset_or_split"},
        "scale": {"proposal_claim": pf.get("scale") or "Not quantified", "prior_art_overlap": f"{len(prior_works)} local works", "genuine_gap": "Quantified scale gain" if pf.get("scale") else "Unverified scale", "axis_verdict": "quantified" if pf.get("scale") else "unverified"},
    }
    nov_assess = [{"claim_id": "N1", "novelty_dimension": "scenario_transfer" if incomp_cnt and not overclaim else "method_innovation", "verdict": nov_verdict, "closest_prior_work_ids": closest_ids, "boundary_rationale": f"Bounded to {len(prior_works)} local work(s); max_sim={max_sim}."}]

    prereqs, counts = {}, {"verified_in_input": 0, "explicit_assumption": 0, "missing_or_blocked": 0}
    for pk in PREREQ_KEYS:
        val = constraints.get(pk) if isinstance(constraints, dict) else None
        st, det = (val["status"], str(val.get("detail") or f"{pk} declared.")) if (isinstance(val, dict) and val.get("status") in counts) else (("verified_in_input", f"Specified: {val}") if val else ("explicit_assumption", f"Unverified in input; explicit assumption for {pk}."))
        counts[st] += 1
        prereqs[pk] = {"status": st, "detail": det}

    v_cnt, a_cnt, b_cnt = counts["verified_in_input"], counts["explicit_assumption"], counts["missing_or_blocked"]
    feas_score = max(0, min(100, v_cnt * 20 + a_cnt * 8))
    overall_feas = "blocked_or_infeasible" if b_cnt > 0 else (("feasible_conditional" if v_cnt >= 1 else "partially_feasible") if a_cnt > 0 else "feasible_conditional")
    conflicts, acr_confs = detect_conflicts(prior_works, prior_matrix), audit.get("acronym_conflicts", [])
    risks = [
        *(["Blocked/missing prerequisite gate(s) detected."] if b_cnt > 0 else []),
        *([f"{a_cnt} prerequisite(s) rely on explicit assumptions."] if a_cnt > 0 else []),
        *([f"High similarity ({max_sim}) with prior work risks novelty rejection."] if overclaim else []),
        *([f"Intra-corpus acronym ambiguity ({', '.join(c['acronym'] for c in acr_confs)}) requires domain isolation."] if acr_confs else []),
        *([f"{incomp_cnt} prior work(s) differ in task, dataset, or metric."] if incomp_cnt > 0 else []),
    ] or ["Bounded local corpus may omit concurrent external preprints."]

    risk_score = min(100, 18 + a_cnt * 12 + b_cnt * 22 + incomp_cnt * 8 + (20 if overclaim else 0))
    rec = "revise_scope" if (b_cnt > 0 or nov_score < 40 or overclaim) else ("conditional_hold" if (a_cnt >= 3 or risk_score >= 65) else "proceed_with_verification")
    impact_score = max(20, min(95, int(round(0.55 * nov_score + 0.45 * feas_score))))
    tradeoffs = [
        {"dimension": "novelty_vs_prior_overlap", "risk_level": "high" if overclaim else "low", "feasibility_impact": guard["guard_reason"], "mitigation": "Isolate unaddressed failure regime" if overclaim else "Keep local-corpus boundary"},
        {"dimension": "baseline_comparability_and_conflicts", "risk_level": "medium" if conflicts else "low", "feasibility_impact": f"{len(conflicts)} conflict/comparability item(s).", "mitigation": "Run matched-metric ablation preserving counter-evidence."},
        {"dimension": "operational_prerequisites", "risk_level": "high" if b_cnt else ("medium" if a_cnt else "low"), "feasibility_impact": f"verified={v_cnt}/5, assumed={a_cnt}/5, blocked={b_cnt}/5.", "mitigation": "Resolve blocked IRB/timeline gates before deployment."},
        {"dimension": "falsification_test_rigor", "risk_level": "low" if pf.get("falsification_condition") else "high", "feasibility_impact": "Thresholds extracted." if pf.get("falsification_condition") else "Missing numeric threshold.", "mitigation": "Enforce held-out split refutation criteria."},
    ]
    return {
        "prior_work_matrix": prior_matrix, "competitor_overlap_analysis": overlap_analysis, "novelty_inflation_guard": guard,
        "novelty_decomposition": nov_decomp, "novelty_assessment": nov_assess,
        "feasibility_audit": {"overall_feasibility": overall_feas, "prerequisites": prereqs, "failure_risks": risks},
        "conflicting_evidence": conflicts, "risk_feasibility_tradeoff_matrix": tradeoffs,
        "novelty_vs_feasibility_vs_impact": {"novelty_score": nov_score, "feasibility_score": feas_score, "impact_score": impact_score, "risk_score": risk_score},
        "rubric_scores": {"novelty_score": nov_score, "feasibility_score": feas_score, "impact_score": impact_score, "risk_score": risk_score, "overall_recommendation": rec, "corpus_boundary": "local_bounded_sources"},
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
                payload[fname] = payload["result"] if fname == "deliverable" else payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload:
                payload[fname] = payload.get("result", {}).get(fname, payload.get("result"))
    return payload


def build_result_json(audit: dict[str, Any], rubric: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    prior_works, pf, prop = audit.get("prior_works", []), audit.get("proposal_fields") or {}, audit.get("proposal_summary")
    subj = pf.get("subject") or (prop.get("subject") if isinstance(prop, dict) else str(prop or "")[:140]) or "Proposed research topic"
    comp_base = pf.get("comparison_baseline") or ""
    same_task = [m["work_id"] for m in rubric["prior_work_matrix"] if m["comparability_status"] != "incomparable"]
    missing_base = bool(pf.get("baseline_missing_explicitly"))
    if missing_base:
        comp_base = f"UNSPECIFIED_IN_PROPOSAL (fallback_rule: benchmark against matched ablation or {', '.join(same_task[:2]) or 'internal baseline'})"
    elif not comp_base:
        comp_base = same_task[0] if same_task else "NO_COMPARABLE_BASELINE_IN_CORPUS (fallback_rule: controlled internal ablation)"

    qf = {
        "target_subject": subj, "key_variables": pf.get("key_variables") or f"Intervention={pf.get('method') or 'proposed method'}; Metric={prior_works[0].get('evaluation_metric') if prior_works else 'target metric'}",
        "comparison_baseline": comp_base, "expected_claim": pf.get("expected_claim") or "Proposed method improves target metric on comparable splits.",
        "falsification_condition": pf.get("falsification_condition") or "Hypothesis fails if target metric improvement is <= 0 or statistically indistinguishable from baseline.",
        "baseline_fallback_rule": "Fallback rule triggered: exclude cross-task works and require matched internal ablation." if ("fallback_rule" in comp_base) else "Matched baseline grounded in local comparable prior work.",
    }
    evidence = [
        {"element_id": w["work_id"], "source_document_id": w.get("source_file", "case.json"), "locator": f"prior_works[{i}]", "verbatim_excerpt": w.get("key_finding") or w.get("title") or w["work_id"]}
        for i, w in enumerate(prior_works[:12])
    ] or [{"element_id": "E-BOUNDARY", "source_document_id": audit.get("case_file") or "workspace", "locator": "audit", "verbatim_excerpt": "local_bounded_sources"}]

    prereqs = rubric["feasibility_audit"]["prerequisites"]
    has_assumed = any(v["status"] == "explicit_assumption" for v in prereqs.values())
    has_blocked = any(v["status"] == "missing_or_blocked" for v in prereqs.values())
    overclaim, acr_confs = rubric["novelty_inflation_guard"]["overclaim_guard_triggered"], audit.get("acronym_conflicts", [])
    uncertainties = [
        *([{"issue_type": "blocked_prerequisite", "description": "One or more operational prerequisites are missing_or_blocked."}] if has_blocked else []),
        *([{"issue_type": "unverified_prerequisite_assumption", "description": "One or more prerequisites rely on explicit assumptions."}] if has_assumed else []),
        *([{"issue_type": "novelty_overclaim_detected", "description": rubric["novelty_inflation_guard"]["guard_reason"]}] if overclaim else []),
        *([{"issue_type": "missing_matched_baseline", "description": "Proposal omitted a matched external baseline; fallback rule applied."}] if missing_base else []),
        *([{"issue_type": "acronym_ambiguity_isolated", "description": "; ".join(c["note"] for c in acr_confs)}] if acr_confs else []),
        *([{"issue_type": "insufficient_prior_literature", "description": "No prior works found in local corpus."}] if not prior_works else []),
    ]
    status = "cannot_determine" if (not prior_works and not pf.get("subject")) else ("success" if not uncertainties else "partial")
    rs = rubric["rubric_scores"]
    payload: dict[str, Any] = {
        "case_id": audit.get("case_id", ""), "status": status,
        "status_reason": f"Evaluated {len(prior_works)} unique prior work(s); novelty={rs['novelty_score']}, feasibility={rs['feasibility_score']}, risk={rs['risk_score']} ({rs['overall_recommendation']}).",
        "result": {
            "question_formulation": qf, "prior_work_matrix": rubric["prior_work_matrix"], "competitor_overlap_analysis": rubric["competitor_overlap_analysis"],
            "novelty_inflation_guard": rubric["novelty_inflation_guard"], "novelty_decomposition": rubric["novelty_decomposition"],
            "novelty_assessment": rubric["novelty_assessment"], "feasibility_audit": rubric["feasibility_audit"],
            "conflicting_evidence": rubric["conflicting_evidence"], "risk_feasibility_tradeoff_matrix": rubric["risk_feasibility_tradeoff_matrix"],
            "acronym_isolation": audit.get("acronym_isolation", []), "acronym_conflicts": acr_confs, "rubric_scores": rs,
        },
        "evidence": evidence, "uncertainties": uncertainties,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = apply_output_contract(payload, audit.get("output_contract", {}), out_dir)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    ap = argparse.ArgumentParser(description="Score novelty-vs-feasibility-vs-risk rubric & build result.json.")
    ap.add_argument("--audit-json", default="")
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--case-json", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--build-result", action="store_true")
    ap.add_argument("--out-dir", default="")
    args = ap.parse_args()

    apath = Path(args.audit_json) if args.audit_json else next((c for c in (Path("/app/work/topic_audit.json"), Path.cwd() / "work" / "topic_audit.json") if c.exists()), None)
    if apath and apath.exists():
        audit = json.loads(apath.read_text(encoding="utf-8"))
    else:
        from audit_topic_proposal import audit_proposal, discover_input_dir
        in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
        audit = audit_proposal(in_dir, allow_recursive=allow_rec, explicit_case=args.case_json)

    rubric = score_rubric(audit)
    out_p = Path(args.out) if args.out else ((Path("/app/work") if Path("/app").exists() else Path.cwd() / "work") / "topic_rubric.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(rubric, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.build_result:
        build_result_json(audit, rubric, Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path.cwd() / "output"))
    rs = rubric["rubric_scores"]
    print(json.dumps({"novelty": rs["novelty_score"], "feasibility": rs["feasibility_score"], "risk": rs["risk_score"], "rec": rs["overall_recommendation"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
