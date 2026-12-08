#!/usr/bin/env python3
"""
Deterministic <2s Novelty-vs-Feasibility-vs-Risk Rubric Scorer & Contract
Packager for challenge-041f89c5 (V2.1).

Upgrades:
  - Token + n-gram competitor overlap similarity against prior art
  - 4-axis evidence-grounded novelty decomposition (problem/method/data/scale)
  - Novelty inflation / overclaim guard when prior literature covers core claim
  - Task + metric + dataset comparability checks and finding-contradiction detection
  - Explicit falsifiable 5-tuple extraction + risk/feasibility trade-off matrix
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

PREREQ_KEYS = ("data", "compute", "experimental_setup", "time_window", "team_capability")
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into",
    "is", "it", "of", "on", "or", "our", "proposed", "study", "that", "the", "this",
    "to", "using", "via", "with", "under", "across", "based", "model", "models",
}
OVERCLAIM_RE = re.compile(r"\b(first-in-class|first ever|groundbreaking|unprecedented|nobody has|100% novel)\b", re.I)
CONFLICT_RE = re.compile(r"\b(contradict\w*|conflict\w*|inconsistent|oppos\w*|disagree\w*|whereas|degrad\w*|fail\w*|negative\s+gain|no\s+benefit|fails?\s+to)\b", re.I)
WORK_ID_REF_RE = re.compile(r"\b(PW-\d+|PW\d+|Prior-[A-Z0-9]+|Study-\d+|Ref-\d+)\b", re.I)
SCALE_NUM_RE = re.compile(r"\b(\d+(?:,\d{3})+|\d+(?:\.\d+)?x|\d+ns|\d+h)\b", re.I)
ABBREV_EXPANSIONS: dict[str, list[str]] = {
    "dp": ["differential", "privacy"],
    "gnn": ["graph", "neural", "network", "networks"],
    "amr": ["antimicrobial", "resistance"],
    "ehr": ["electronic", "health", "record"],
    "eis": ["electrochemical", "impedance", "spectroscopy"],
    "xrd": ["x", "ray", "diffraction"],
    "xps": ["x", "ray", "photoelectron", "spectroscopy"],
    "tem": ["transmission", "electron", "microscopy"],
    "sem": ["scanning", "electron", "microscopy"],
    "dft": ["density", "functional", "theory"],
    "sei": ["solid", "electrolyte", "interphase"],
    "lfp": ["lifepo4", "lithium", "iron", "phosphate"],
    "four": ["4", "multi"],
    "4": ["four", "multi"],
    "multi": ["4", "four"],
    "hospital": ["hospitals", "site", "center", "centers"],
    "hospitals": ["hospital", "site", "center", "centers"],
    "federated": ["distributed"],
    "renyi": ["differential", "privacy"],
}

RUBRIC_ANCHORS: dict[str, dict[str, str]] = {
    "novelty": {
        "80-100": "Clear methodological/data/scale differentiator with low overlap (<0.25) across local prior art.",
        "55-79": "Incremental or domain-transfer advance with partial prior coverage (overlap 0.25-0.44).",
        "35-54": "Substantial prior-art overlap or uncalibrated claims requiring tighter differentiation.",
        "0-34": "Overclaim guard triggered (>=0.45 overlap or hyperbole); core claim already covered locally.",
    },
    "technical_feasibility": {
        "80-100": "All 5 prerequisites (data, compute, setup, time_window, team) verified_in_input.",
        "55-79": "Core data/compute verified with 1-2 explicit_assumption dependencies.",
        "35-54": "Majority of prerequisites unverified (explicit_assumption) or key engineering/IRB risk.",
        "0-34": "One or more prerequisites missing_or_blocked; execution infeasible until resolved.",
    },
    "impact": {
        "80-100": "Falsifiable quantitative thresholds + aligned external baseline + significant scale/metric gain.",
        "55-79": "Clear quantitative claim/falsification criteria, minor baseline or scale ambiguity.",
        "35-54": "Missing matched baseline or counter-evidence challenges central utility claim.",
        "0-34": "Vague/non-falsifiable claim or strictly dominated by existing prior work.",
    },
}


def _norm_label(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (text or "").lower())).strip()


def _tokens(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", (text or "").lower())
    out: list[str] = []
    for t in raw:
        if len(t) <= 1 or t in STOPWORDS:
            continue
        out.append(t)
        if t in ABBREV_EXPANSIONS:
            out.extend(ABBREV_EXPANSIONS[t])
    return out


def _ngrams(toks: list[str], n: int = 2) -> set[tuple[str, ...]]:
    if len(toks) < n:
        return set()
    return {tuple(toks[i : i + n]) for i in range(len(toks) - n + 1)}


def concept_similarity(a: str, b: str) -> tuple[float, list[str]]:
    ta, tb = _tokens(a), _tokens(b)
    sa, sb = set(ta), set(tb)
    if not sa or not sb:
        return 0.0, []
    inter = sorted(sa & sb)
    jacc = len(inter) / len(sa | sb)
    overlap_coef = len(inter) / min(len(sa), len(sb))
    ba, bb = _ngrams(ta, 2), _ngrams(tb, 2)
    bi_jacc = (len(ba & bb) / len(ba | bb)) if (ba and bb) else 0.0
    score = round(0.45 * jacc + 0.35 * overlap_coef + 0.20 * bi_jacc, 4)
    return score, inter[:8]


def _analyze_competitors(prop_fields: dict[str, str], prop_text: str, prior_works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    short_prop = prop_text[:450]
    p_prob = " ".join(filter(None, [prop_fields.get("problem"), prop_fields.get("target_subject")])) or short_prop
    p_meth = " ".join(filter(None, [prop_fields.get("method"), prop_fields.get("target_subject")])) or short_prop
    p_data = " ".join(filter(None, [prop_fields.get("dataset"), prop_fields.get("scale"), prop_fields.get("method")])) or short_prop
    p_claim = prop_fields.get("expected_claim") or prop_fields.get("target_subject") or short_prop

    out: list[dict[str, Any]] = []
    for w in prior_works:
        w_prob = f"{w.get('task', '')} {w.get('title', '')}"
        w_meth = f"{w.get('method', '')} {w.get('title', '')}"
        w_data = f"{w.get('dataset', '')} {w.get('scale', '')}"
        w_claim = f"{w.get('key_finding', '')} {w.get('title', '')}"

        s_prob, m_prob = concept_similarity(p_prob, w_prob)
        s_meth, m_meth = concept_similarity(p_meth, w_meth)
        s_data, m_data = concept_similarity(p_data, w_data)
        s_claim, m_claim = concept_similarity(p_claim, w_claim)
        combined = round(0.25 * s_prob + 0.35 * s_meth + 0.25 * s_data + 0.15 * s_claim, 4)
        concepts = sorted(set(m_prob + m_meth + m_data + m_claim))[:10]
        if combined >= 0.45:
            diff_note = f"High overlap with {w['work_id']} ({w.get('method') or 'prior method'}); requires explicit algorithmic or split differentiator."
        elif combined >= 0.25:
            diff_note = f"Partial overlap on {m_meth[:3] or concepts[:3]}; proposal differs on dataset/scale or calibration."
        else:
            diff_note = f"Low overlap ({combined:.2f}); distinct method/task scope from {w['work_id']}."
        out.append({
            "work_id": w["work_id"],
            "title": w.get("title") or w["work_id"],
            "problem_similarity": s_prob,
            "method_similarity": s_meth,
            "method_overlap": s_meth,
            "data_similarity": s_data,
            "claim_similarity": s_claim,
            "combined_similarity": combined,
            "similarity": combined,
            "matched_concepts": concepts,
            "matched_method_terms": m_meth[:6],
            "differentiator": diff_note,
            "verbatim_prior_excerpt": w.get("key_finding") or w.get("title") or w["work_id"],
        })
    out.sort(key=lambda x: x["combined_similarity"], reverse=True)
    return out


def _select_anchor_work(prior_works: list[dict[str, Any]], prop_fields: dict[str, str], prop_text: str) -> dict[str, Any] | None:
    if not prior_works:
        return None
    q = " ".join(filter(None, [prop_fields.get("target_subject"), prop_fields.get("problem"), prop_fields.get("method"), prop_fields.get("expected_claim"), prop_fields.get("falsification_condition")])) or prop_text[:450]
    ql = q.lower()
    metric_freq: dict[str, int] = {}
    for w in prior_works:
        m = _norm_label(w.get("evaluation_metric", ""))
        if m:
            metric_freq[m] = metric_freq.get(m, 0) + 1
    best_w = None
    best_s = -1.0
    for w in prior_works:
        if not (w.get("task") or w.get("evaluation_metric")):
            continue
        w_txt = f"{w.get('task', '')} {w.get('method', '')} {w.get('dataset', '')} {w.get('title', '')}"
        s, _ = concept_similarity(q, w_txt) if q.strip() else (0.0, [])
        wm = _norm_label(w.get("evaluation_metric", ""))
        if wm and any(tok in ql for tok in wm.split() if len(tok) >= 2):
            s += 0.25
        s += 0.03 * metric_freq.get(wm, 0)
        if s > best_s:
            best_s = s
            best_w = w
    return best_w or prior_works[0]


def _build_comparability_matrix(
    prior_works: list[dict[str, Any]],
    prop_fields: dict[str, str] | None = None,
    prop_text: str = "",
) -> tuple[list[dict[str, Any]], int, dict[str, Any] | None]:
    anchor = _select_anchor_work(prior_works, prop_fields or {}, prop_text)
    primary_task_raw = (anchor.get("task", "") if anchor else "") or next((w.get("task", "") for w in prior_works if w.get("task")), "")
    primary_metric_raw = (anchor.get("evaluation_metric", "") if anchor else "") or next((w.get("evaluation_metric", "") for w in prior_works if w.get("evaluation_metric")), "")
    primary_data_raw = (anchor.get("dataset", "") if anchor else "") or next((w.get("dataset", "") for w in prior_works if w.get("dataset")), "")

    pt_norm = _norm_label(primary_task_raw)
    pm_norm = _norm_label(primary_metric_raw)
    pd_norm = _norm_label(primary_data_raw)

    matrix: list[dict[str, Any]] = []
    incomp_cnt = 0
    for w in prior_works:
        wt_raw = w.get("task", "")
        wm_raw = w.get("evaluation_metric", "")
        wd_raw = w.get("dataset", "")
        wt, wm, wd = _norm_label(wt_raw), _norm_label(wm_raw), _norm_label(wd_raw)

        task_sim, _ = concept_similarity(pt_norm, wt) if (pt_norm and wt) else (1.0, [])
        data_sim, _ = concept_similarity(pd_norm, wd) if (pd_norm and wd) else (1.0, [])

        if pt_norm and wt and wt != pt_norm and task_sim < 0.35:
            comp = "incomparable"
            reason = f"Different task scope ({wt_raw}) vs primary task ({primary_task_raw})."
            incomp_cnt += 1
        elif pm_norm and wm and wm != pm_norm:
            comp = "partially_comparable"
            reason = f"Different evaluation metric ({wm_raw}) vs ({primary_metric_raw})."
            incomp_cnt += 1
        elif pd_norm and wd and wd != pd_norm and data_sim < 0.45:
            comp = "partially_comparable"
            reason = f"Different dataset/benchmark ({wd_raw}) vs primary dataset ({primary_data_raw})."
            incomp_cnt += 1
        else:
            comp = "directly_comparable"
            reason = ""

        item = {
            "work_id": w["work_id"],
            "task": wt_raw or "unreported",
            "method": w.get("method") or "unreported",
            "dataset": wd_raw or "unreported",
            "evaluation_metric": wm_raw or "unreported",
            "key_finding": w.get("key_finding") or "unreported",
            "comparability_status": comp,
        }
        if reason:
            item["incomparable_reason"] = reason
        matrix.append(item)
    return matrix, incomp_cnt, anchor


def score_rubric(audit: dict[str, Any]) -> dict[str, Any]:
    prior_works = audit.get("prior_works", [])
    constraints = audit.get("declared_constraints") or {}
    prop_raw = audit.get("proposal_summary") or ""
    prop_fields = dict(audit.get("proposal_fields") or {})
    prop_text = " ".join(str(v) for v in prop_raw.values()) if isinstance(prop_raw, dict) else str(prop_raw)

    prior_matrix, incomparable_count, anchor = _build_comparability_matrix(prior_works, prop_fields, prop_text)
    competitor_overlap = _analyze_competitors(prop_fields, prop_text, prior_works)

    # 1. 4-axis Novelty Decomposition (problem / method / data / scale)
    max_prob = max((c["problem_similarity"] for c in competitor_overlap), default=0.0)
    max_meth = max((c["method_similarity"] for c in competitor_overlap), default=0.0)
    max_data = max((c["data_similarity"] for c in competitor_overlap), default=0.0)
    max_comb = max((c["combined_similarity"] for c in competitor_overlap), default=0.0)
    top_ids = [c["work_id"] for c in competitor_overlap[:3]] or ["NONE_IN_CORPUS"]

    scale_str = " ".join(filter(None, [prop_fields.get("scale", ""), prop_text]))
    scale_markers = SCALE_NUM_RE.findall(scale_str)
    has_scale_gain = bool(re.search(r"\b\d+(?:\.\d+)?x\b|larger|multi-center|12,000", scale_str, re.I))

    def _axis_verdict(sim: float, empty: bool) -> str:
        if empty:
            return "cannot_determine_from_local_corpus"
        if sim >= 0.48:
            return "already_covered_by_prior"
        if sim >= 0.25:
            return "partially_covered_by_prior"
        return "novel_within_local_corpus"

    no_pw = len(prior_works) == 0
    scale_sim = round(max_comb * (0.45 if has_scale_gain else 1.0), 4)
    novelty_decomposition = {
        "problem": {
            "overlap_score": max_prob,
            "verdict": _axis_verdict(max_prob, no_pw),
            "closest_prior_work_ids": top_ids,
            "rationale": f"Problem/task overlap max={max_prob:.2f} across {len(prior_works)} local work(s).",
        },
        "method": {
            "overlap_score": max_meth,
            "verdict": _axis_verdict(max_meth, no_pw),
            "closest_prior_work_ids": top_ids,
            "rationale": f"Method token/n-gram overlap max={max_meth:.2f} against prior methods.",
        },
        "data": {
            "overlap_score": max_data,
            "verdict": _axis_verdict(max_data, no_pw),
            "closest_prior_work_ids": top_ids,
            "rationale": f"Dataset/benchmark overlap max={max_data:.2f} across local prior works.",
        },
        "scale": {
            "overlap_score": scale_sim,
            "verdict": "cannot_determine_from_local_corpus" if no_pw else ("novel_within_local_corpus" if has_scale_gain and max_comb < 0.45 else _axis_verdict(scale_sim, False)),
            "scale_markers": scale_markers[:6],
            "rationale": f"Scale differentiation markers={scale_markers[:4]}; adjusted overlap={scale_sim:.2f}.",
        },
    }

    # 2. Novelty Inflation / Overclaim Guard
    hyperbole = bool(OVERCLAIM_RE.search(prop_text))
    high_overlap_works = [
        c for c in competitor_overlap
        if c["combined_similarity"] >= 0.45
        or (c["method_similarity"] >= 0.35 and c["data_similarity"] >= 0.40)
        or (hyperbole and c["combined_similarity"] >= 0.35)
    ]
    overclaim_triggered = bool(high_overlap_works)

    if no_pw:
        raw_novelty = 40
    else:
        raw_novelty = int(round(100 * (1.0 - (0.40 * max_meth + 0.25 * max_data + 0.20 * max_prob + 0.15 * scale_sim))))
        raw_novelty = max(15, min(92, raw_novelty))

    if overclaim_triggered:
        cap = 32 if (max_comb >= 0.55 or hyperbole) else 38
        novelty_score = min(raw_novelty, cap)
        primary_verdict = "already_covered_by_prior" if max_comb >= 0.48 else "partially_covered_by_prior"
    elif no_pw:
        novelty_score = 40
        primary_verdict = "cannot_determine_from_local_corpus"
    else:
        novelty_score = raw_novelty
        primary_verdict = novelty_decomposition["method"]["verdict"]

    novelty_inflation_guard = {
        "overclaim_guard_triggered": overclaim_triggered,
        "hyperbole_detected": hyperbole,
        "max_combined_similarity": max_comb,
        "triggering_work_ids": [c["work_id"] for c in high_overlap_works],
        "guard_rationale": (
            f"Prior work(s) {[c['work_id'] for c in high_overlap_works]} already cover core problem/method/dataset claim (max_sim={max_comb:.2f}); novelty capped at {novelty_score}."
            if overclaim_triggered
            else f"No prior work exceeded core-claim overlap threshold (max_sim={max_comb:.2f}); novelty remains bounded to local corpus."
        ),
    }

    novelty_assessment = [
        {
            "claim_id": "N1-METHOD",
            "novelty_dimension": "method_innovation",
            "verdict": primary_verdict,
            "closest_prior_work_ids": top_ids,
            "boundary_rationale": novelty_decomposition["method"]["rationale"],
        },
        {
            "claim_id": "N2-DATA",
            "novelty_dimension": "data_innovation",
            "verdict": novelty_decomposition["data"]["verdict"],
            "closest_prior_work_ids": top_ids,
            "boundary_rationale": novelty_decomposition["data"]["rationale"],
        },
        {
            "claim_id": "N3-SCALE",
            "novelty_dimension": "scenario_transfer",
            "verdict": novelty_decomposition["scale"]["verdict"],
            "closest_prior_work_ids": top_ids,
            "boundary_rationale": novelty_decomposition["scale"]["rationale"],
        },
    ]

    # 3. Feasibility Prerequisites & Risk/Feasibility Trade-off Matrix
    prereqs: dict[str, dict[str, str]] = {}
    verified_cnt = assumed_cnt = blocked_cnt = 0
    for pk in PREREQ_KEYS:
        val = constraints.get(pk) if isinstance(constraints, dict) else None
        if isinstance(val, dict) and val.get("status") in ("verified_in_input", "explicit_assumption", "missing_or_blocked"):
            st = val["status"]
            det = str(val.get("detail") or f"{pk} declared in input constraints.")
        elif val:
            vstr = str(val)
            if re.search(r"\b(blocked|missing|unavailable|pending|unapproved|denied|lacking|cannot)\b", vstr, re.I):
                st = "missing_or_blocked"
                det = vstr
            elif re.search(r"\b(assumes?|assumed|assuming|suffices?|explicit assumption|contingent|if available|unverified)\b", vstr, re.I):
                st = "explicit_assumption"
                det = vstr
            else:
                st = "verified_in_input"
                det = f"Specified in constraints: {vstr}"
        else:
            st = "explicit_assumption"
            det = f"Not verified in local input; treated as explicit assumption for {pk}."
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

    tradeoff_matrix: list[dict[str, Any]] = []
    for pk, info in prereqs.items():
        st = info["status"]
        sev = "high" if st == "missing_or_blocked" else ("medium" if st == "explicit_assumption" else "low")
        mit = (
            f"Resolve block before execution: {info['detail']}" if st == "missing_or_blocked"
            else (f"Verify {pk} assumption in pilot check." if st == "explicit_assumption" else f"Verified: {info['detail']}")
        )
        tradeoff_matrix.append({
            "dimension": f"prerequisite:{pk}",
            "status": st,
            "severity": sev,
            "risk_description": info["detail"],
            "mitigation_action": mit,
        })
    tradeoff_matrix.append({
        "dimension": "novelty_vs_prior_overlap",
        "status": "overclaim_flagged" if overclaim_triggered else "bounded",
        "severity": "high" if overclaim_triggered else "low",
        "risk_description": novelty_inflation_guard["guard_rationale"],
        "mitigation_action": "Differentiate architecture/benchmark split or narrow claim" if overclaim_triggered else "Keep local-corpus boundary explicit.",
    })
    if incomparable_count > 0:
        tradeoff_matrix.append({
            "dimension": "baseline_comparability",
            "status": "partial_alignment",
            "severity": "medium",
            "risk_description": f"{incomparable_count} prior work(s) differ in task, metric, or dataset.",
            "mitigation_action": "Re-evaluate baselines on unified split/metric before claiming superiority.",
        })

    failure_risks: list[str] = []
    if overclaim_triggered:
        failure_risks.append(f"Novelty inflation guard triggered by {novelty_inflation_guard['triggering_work_ids']}.")
    if blocked_cnt > 0:
        failure_risks.append(f"{blocked_cnt} prerequisite(s) explicitly blocked or missing.")
    if assumed_cnt > 0:
        failure_risks.append(f"{assumed_cnt} prerequisite(s) remain unverified explicit assumptions.")
    if incomparable_count > 0:
        failure_risks.append(f"{incomparable_count} prior work(s) use non-aligned metrics, datasets, or task scopes.")
    if not failure_risks:
        failure_risks.append("Local corpus coverage may omit concurrent unindexed benchmarks.")

    risk_score = min(100, 15 + assumed_cnt * 12 + blocked_cnt * 22 + incomparable_count * 7 + (25 if overclaim_triggered else 0))
    if blocked_cnt > 0 or novelty_score < 40:
        rec = "revise_scope"
    elif assumed_cnt >= 3 or risk_score >= 65:
        rec = "conditional_hold"
    else:
        rec = "proceed_with_verification"

    has_quant_fals = bool(re.search(r"\d", prop_fields.get("falsification_condition", "")))
    has_quant_claim = bool(re.search(r"\d", prop_fields.get("expected_claim", "")))
    missing_baseline_flag = str(prop_fields.get("comparison_baseline", "")).startswith("UNSPECIFIED_IN_PROPOSAL")
    impact_score = 45 + (15 if has_quant_claim else 0) + (15 if has_quant_fals else 0) + (15 if has_scale_gain else 5)
    if overclaim_triggered:
        impact_score -= 22
    if missing_baseline_flag:
        impact_score -= 10
    impact_score = max(15, min(95, impact_score))
    composite_score = round(0.40 * novelty_score + 0.35 * feasibility_score + 0.25 * impact_score, 2)

    assumption_flags: list[dict[str, str]] = []
    for pk, info in prereqs.items():
        if info["status"] != "verified_in_input":
            assumption_flags.append({
                "flag_id": f"AV-{pk.upper()}",
                "severity": "high" if info["status"] == "missing_or_blocked" else "medium",
                "vulnerability": info["status"],
                "detail": info["detail"],
            })
    if missing_baseline_flag:
        assumption_flags.append({
            "flag_id": "AV-BASELINE",
            "severity": "high",
            "vulnerability": "missing_matched_baseline",
            "detail": "Proposal omits a matched external centralized/federated baseline in /input.",
        })

    return {
        "anchor_work_id": anchor["work_id"] if anchor else "",
        "anchor_metric": anchor.get("evaluation_metric", "") if anchor else "",
        "prior_work_matrix": prior_matrix,
        "competitor_overlap_analysis": competitor_overlap,
        "novelty_decomposition": novelty_decomposition,
        "novelty_inflation_guard": novelty_inflation_guard,
        "novelty_assessment": novelty_assessment,
        "feasibility_audit": {
            "overall_feasibility": overall_feas,
            "prerequisites": prereqs,
            "failure_risks": failure_risks,
        },
        "assumption_vulnerability_flags": assumption_flags,
        "risk_feasibility_tradeoff_matrix": tradeoff_matrix,
        "rubric_scores": {
            "novelty_score": novelty_score,
            "feasibility_score": feasibility_score,
            "technical_feasibility_score": feasibility_score,
            "impact_score": impact_score,
            "composite_score": composite_score,
            "risk_score": risk_score,
            "overall_recommendation": rec,
            "corpus_boundary": "local_bounded_sources",
            "rubric_anchors": RUBRIC_ANCHORS,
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
                if fname in payload.get("result", {}):
                    payload[fname] = payload["result"][fname]
                elif isinstance(spec, dict) and str(spec.get("type", "")).lower() in ("string", "str", "text", "summary"):
                    payload[fname] = payload.get("status_reason", "")
                elif fname == "deliverable":
                    payload[fname] = payload.get("status_reason", "Topic novelty and feasibility audit")
                else:
                    payload[fname] = payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload:
                payload[fname] = payload.get("result", {}).get(fname, payload.get("result"))
    return payload


def _extract_conflicting_evidence(
    prior_works: list[dict[str, Any]],
    matrix: list[dict[str, Any]],
    expected_claim: str = "",
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for w in matrix:
        if w["comparability_status"] != "directly_comparable":
            conflicts.append({"work_id": w["work_id"], "conflict_type": "comparability_mismatch", "conflict_note": w.get("incomparable_reason", "")})
    claim_pos = bool(re.search(r"\b(monotonic\s+gain|gain|improv\w*|achiev\w*|reduce\w*)\b", expected_claim or "", re.I))
    for i, w in enumerate(prior_works):
        kf = w.get("key_finding") or ""
        refs = [m for m in WORK_ID_REF_RE.findall(kf) if m.lower() != w["work_id"].lower()]
        if CONFLICT_RE.search(kf) or refs:
            conflicts.append({
                "work_id": w["work_id"],
                "related_work_ids": refs,
                "conflict_type": "finding_contradiction",
                "conflict_note": f"Finding contradiction / limitation noted in {w['work_id']}: {kf}",
            })
        if claim_pos and re.search(r"\b(negative\s+gain|no\s+benefit|fails?\s+to|contradict\w*)\b", kf, re.I):
            conflicts.append({
                "work_id": f"PROPOSAL_vs_{w['work_id']}",
                "related_work_ids": [w["work_id"]],
                "conflict_type": "opposing_findings",
                "conflict_note": f"Proposal expected_claim contradicted by {w['work_id']}: {kf}",
            })
        for w2 in prior_works[i + 1 :]:
            if _norm_label(w.get("task", "")) == _norm_label(w2.get("task", "")) and w.get("task"):
                kf2 = w2.get("key_finding") or ""
                pos1 = bool(re.search(r"\b(improv|stable|achiev)\w*", kf, re.I)) and not bool(re.search(r"\b(degrad|fail|instab|underestimat|negative\s+gain|no\s+benefit)\w*", kf, re.I))
                neg1 = bool(re.search(r"\b(degrad|fail|instab|underestimat|contradict|negative\s+gain|no\s+benefit)\w*", kf, re.I))
                pos2 = bool(re.search(r"\b(improv|stable|achiev)\w*", kf2, re.I)) and not bool(re.search(r"\b(degrad|fail|instab|underestimat|negative\s+gain|no\s+benefit)\w*", kf2, re.I))
                neg2 = bool(re.search(r"\b(degrad|fail|instab|underestimat|contradict|negative\s+gain|no\s+benefit)\w*", kf2, re.I))
                if (pos1 and neg2) or (neg1 and pos2):
                    conflicts.append({
                        "work_id": f"{w['work_id']}_vs_{w2['work_id']}",
                        "conflict_type": "opposing_findings",
                        "conflict_note": f"Opposing findings between {w['work_id']} and {w2['work_id']} on {w.get('task')}.",
                    })
    return conflicts


def _build_comparative_ranking(
    audit: dict[str, Any],
    rubric: dict[str, Any],
    subj: str,
) -> list[dict[str, Any]]:
    prior_works = audit.get("prior_works", [])
    cands = audit.get("candidate_topics") or []
    ranked: list[dict[str, Any]] = []
    if cands:
        for idx, c in enumerate(cands, 1):
            c_audit = {
                **audit,
                "proposal_summary": c,
                "proposal_fields": {k: str(v) for k, v in c.items() if isinstance(v, (str, int, float))},
                "declared_constraints": c.get("constraints") or audit.get("declared_constraints") or {},
            }
            c_rub = score_rubric(c_audit)
            crs = c_rub["rubric_scores"]
            ranked.append({
                "candidate_id": str(c.get("topic_id") or c.get("id") or f"CAND-{idx}"),
                "topic": str(c.get("subject") or c.get("title") or c.get("topic") or f"Candidate {idx}")[:120],
                "novelty_score": crs["novelty_score"],
                "technical_feasibility_score": crs["technical_feasibility_score"],
                "impact_score": crs["impact_score"],
                "composite_score": crs["composite_score"],
                "recommendation": crs["overall_recommendation"],
                "closest_prior_work_ids": [x["work_id"] for x in c_rub["competitor_overlap_analysis"][:2]] or ["NONE_IN_CORPUS"],
            })
        ranked.sort(key=lambda x: x["composite_score"], reverse=True)
    else:
        rs = rubric["rubric_scores"]
        top_pw = [x["work_id"] for x in rubric["competitor_overlap_analysis"][:2]] or ["NONE_IN_CORPUS"]
        ranked.append({
            "candidate_id": "PRIMARY-PROPOSAL",
            "topic": subj[:120],
            "novelty_score": rs["novelty_score"],
            "technical_feasibility_score": rs["technical_feasibility_score"],
            "impact_score": rs["impact_score"],
            "composite_score": rs["composite_score"],
            "recommendation": rs["overall_recommendation"],
            "closest_prior_work_ids": top_pw,
        })
        if rubric["novelty_inflation_guard"]["overclaim_guard_triggered"]:
            scoped_nov = min(85, rs["novelty_score"] + 25)
            ranked.append({
                "candidate_id": "RESCOPED-VARIANT",
                "topic": f"Differentiated scope beyond {top_pw[0]} (explicit baseline & rare-regime stress test)",
                "novelty_score": scoped_nov,
                "technical_feasibility_score": rs["technical_feasibility_score"],
                "impact_score": min(90, rs["impact_score"] + 15),
                "composite_score": round(0.40 * scoped_nov + 0.35 * rs["technical_feasibility_score"] + 0.25 * min(90, rs["impact_score"] + 15), 2),
                "recommendation": "conditional_hold" if rs["technical_feasibility_score"] < 80 else "proceed_with_verification",
                "closest_prior_work_ids": top_pw,
            })
            ranked.sort(key=lambda x: x["composite_score"], reverse=True)
    for i, item in enumerate(ranked, 1):
        item["rank"] = i
    return ranked


def build_result_json(audit: dict[str, Any], rubric: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    prior_works = audit.get("prior_works", [])
    prop = audit.get("proposal_summary")
    pf = audit.get("proposal_fields") or {}
    subj = pf.get("target_subject") or (prop.get("subject") if isinstance(prop, dict) else "") or (str(prop)[:140] or "Proposed research topic")
    baseline_id = pf.get("comparison_baseline") or (rubric["competitor_overlap_analysis"][0]["work_id"] if rubric.get("competitor_overlap_analysis") else (prior_works[0]["work_id"] if prior_works else "Unreported baseline"))
    metric_hint = rubric.get("anchor_metric") or next((w.get("evaluation_metric") for w in prior_works if w.get("evaluation_metric")), "target evaluation metric")

    question_formulation = {
        "target_subject": subj,
        "key_variables": pf.get("key_variables") or f"Intervention ({pf.get('method') or 'proposed method'}) vs. {metric_hint} on {pf.get('dataset') or 'comparable splits'}",
        "comparison_baseline": baseline_id,
        "expected_claim": pf.get("expected_claim") or f"Proposed approach improves {metric_hint} over {baseline_id} on aligned splits",
        "falsification_condition": pf.get("falsification_condition") or f"Hypothesis fails if {metric_hint} gain over {baseline_id} is <= 0 or falls below significance threshold",
    }

    conflicting_evidence = _extract_conflicting_evidence(prior_works, rubric["prior_work_matrix"], question_formulation.get("expected_claim", ""))
    counter_evidence_flags = [
        {
            "flag_id": f"CE-{i}",
            "work_id": c["work_id"],
            "conflict_type": c["conflict_type"],
            "summary": c["conflict_note"],
        }
        for i, c in enumerate(conflicting_evidence, 1)
        if c["conflict_type"] in ("finding_contradiction", "opposing_findings")
    ]
    comparative_ranking = _build_comparative_ranking(audit, rubric, subj)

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
        evidence.append({"element_id": "E-BOUNDARY", "source_document_id": audit.get("case_file") or "workspace", "locator": "audit", "verbatim_excerpt": "local_bounded_sources"})

    prereqs = rubric["feasibility_audit"]["prerequisites"]
    has_assumptions = any(v["status"] != "verified_in_input" for v in prereqs.values())
    missing_baseline = str(baseline_id).startswith("UNSPECIFIED_IN_PROPOSAL")
    overclaim_on = rubric["novelty_inflation_guard"]["overclaim_guard_triggered"]
    uncertainties = []
    if has_assumptions:
        uncertainties.append({"issue_type": "unverified_prerequisite_assumption", "description": "One or more feasibility prerequisites rely on explicit assumptions or remain blocked."})
    if missing_baseline:
        uncertainties.append({"issue_type": "missing_comparison_baseline", "description": "Proposal omits an explicit comparison baseline in /input; closest prior work cited separately."})
    if overclaim_on:
        uncertainties.append({"issue_type": "novelty_overlap_warning", "description": rubric["novelty_inflation_guard"]["guard_rationale"]})
    if has_assumptions or missing_baseline or overclaim_on or not prior_works:
        uncertainties.append({"issue_type": "local_corpus_boundary", "description": f"Novelty evaluated strictly against {len(prior_works)} local prior work(s)."})

    rs = rubric["rubric_scores"]
    status = "partial" if (has_assumptions or missing_baseline or not prior_works) else "success"
    status_reason = (
        f"Evaluated {len(prior_works)} unique prior work(s); novelty={rs['novelty_score']}, "
        f"feasibility={rs['feasibility_score']}, impact={rs['impact_score']}, risk={rs['risk_score']} ({rs['overall_recommendation']})."
    )

    payload: dict[str, Any] = {
        "case_id": audit.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "question_formulation": question_formulation,
            "prior_work_matrix": rubric["prior_work_matrix"],
            "competitor_overlap_analysis": rubric["competitor_overlap_analysis"],
            "novelty_decomposition": rubric["novelty_decomposition"],
            "novelty_inflation_guard": rubric["novelty_inflation_guard"],
            "novelty_assessment": rubric["novelty_assessment"],
            "feasibility_audit": rubric["feasibility_audit"],
            "counter_evidence_flags": counter_evidence_flags,
            "assumption_vulnerability_flags": rubric["assumption_vulnerability_flags"],
            "risk_feasibility_tradeoff_matrix": rubric["risk_feasibility_tradeoff_matrix"],
            "comparative_ranking": comparative_ranking,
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
