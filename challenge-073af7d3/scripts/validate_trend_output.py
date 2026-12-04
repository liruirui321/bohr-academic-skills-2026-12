#!/usr/bin/env python3
"""
10-point deterministic validator for challenge-073af7d3 (Research Frontier & Trend Analysis).

Checks case_id, output_contract, annual count conservation vs. deduplicated corpus,
date-stage provenance, small-sample (<5) fluctuation guardrails, topic evolution vs.
terminology drift taxonomy, multi-criteria stage-representative selection, exclusion-
backed research gaps (blocking 0-hit gap claims), grounded verbatim excerpts, and
placeholder/overclaim bans.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_SIGNALS = {"sustained_inflection", "small_sample_fluctuation", "steady_plateau", "insufficient_span"}
ALLOWED_EVOLUTION = {"emerging", "growing", "merging", "splitting", "declining", "terminology_drift"}
ALLOWED_REP_CRITERIA = {
    "foundational_method",
    "high_citation_anchor",
    "recent_frontier_shift",
    "contradictory_benchmark",
    "long_tail_originator",
}
ALLOWED_GAP_TYPES = {"recurring_unresolved_problem", "method_regime_failure", "unresolved_conflict"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
OVERCLAIM_RE = re.compile(
    r"(?:100% global frontier coverage|all worldwide publications analyzed|exhaustive global bibliometrics)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    analysis_json_path: Path | None,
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

    # 3. Placeholder & overclaim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if OVERCLAIM_RE.search(raw_dump):
        errors.append("Output makes unverified global frontier completeness claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))

    # 4. Corpus summary & annual count conservation
    cs = body.get("corpus_summary", {})
    trends = body.get("temporal_trends", [])
    has_small_sample = False
    if not isinstance(cs, dict) or not isinstance(cs.get("deduplicated_record_count"), int) or not isinstance(cs.get("unknown_year_count"), int):
        errors.append("corpus_summary missing integer deduplicated_record_count or unknown_year_count")
    elif not isinstance(trends, list) or not trends:
        errors.append("temporal_trends must be a non-empty array")
    else:
        year_sum = 0
        for i, row in enumerate(trends):
            if not isinstance(row, dict) or not isinstance(row.get("record_count"), int) or row["record_count"] < 0:
                errors.append(f"temporal_trends[{i}] missing non-negative integer record_count")
                continue
            cnt = row["record_count"]
            year_sum += cnt
            sig = row.get("signal_classification")
            if sig not in ALLOWED_SIGNALS:
                errors.append(f"temporal_trends[{i}] invalid signal_classification {sig!r}")
            if cnt < 5:
                has_small_sample = True
                if sig == "sustained_inflection":
                    errors.append(f"temporal_trends[{i}] (count={cnt} < 5) cannot claim 'sustained_inflection'")
        if year_sum + cs["unknown_year_count"] != cs["deduplicated_record_count"]:
            errors.append(
                f"Year count conservation broken: sum(years)={year_sum} + unknown({cs['unknown_year_count']}) != deduplicated({cs['deduplicated_record_count']})"
            )
        if not isinstance(cs.get("date_stage_breakdown"), dict) or not cs["date_stage_breakdown"]:
            errors.append("corpus_summary.date_stage_breakdown must be a non-empty object")
        if analysis_data:
            exp_dedup = analysis_data.get("corpus_summary", {}).get("deduplicated_record_count")
            if isinstance(exp_dedup, int) and cs["deduplicated_record_count"] != exp_dedup:
                errors.append(f"deduplicated_record_count ({cs['deduplicated_record_count']}) != analyzed ({exp_dedup})")

    # 5. Topic evolution taxonomy check
    evo = body.get("topic_evolution", [])
    if not isinstance(evo, list) or not evo:
        errors.append("result.topic_evolution must be a non-empty array")
    else:
        for i, ev_item in enumerate(evo):
            if not isinstance(ev_item, dict):
                errors.append(f"topic_evolution[{i}] must be an object")
                continue
            if ev_item.get("evolution_type") not in ALLOWED_EVOLUTION:
                errors.append(f"topic_evolution[{i}] invalid evolution_type {ev_item.get('evolution_type')!r}")
            if not str(ev_item.get("evidence_note", "")).strip():
                errors.append(f"topic_evolution[{i}] missing evidence_note")

    # 6. Multi-criteria representative works
    reps = body.get("representative_works", [])
    if not isinstance(reps, list) or not reps:
        errors.append("result.representative_works must be a non-empty array")
    else:
        for i, rw in enumerate(reps):
            if not isinstance(rw, dict):
                errors.append(f"representative_works[{i}] must be an object")
                continue
            if rw.get("selection_criterion") not in ALLOWED_REP_CRITERIA:
                errors.append(f"representative_works[{i}] invalid selection_criterion {rw.get('selection_criterion')!r}")
            for req in ("record_id", "stage_label", "rationale"):
                if not str(rw.get(req, "")).strip():
                    errors.append(f"representative_works[{i}] missing '{req}'")

    # 7. Exclusion-backed research gaps
    gaps = body.get("research_gaps", [])
    if not isinstance(gaps, list) or not gaps:
        errors.append("result.research_gaps must be a non-empty array")
    else:
        for i, gp in enumerate(gaps):
            if not isinstance(gp, dict):
                errors.append(f"research_gaps[{i}] must be an object")
                continue
            if gp.get("gap_type") not in ALLOWED_GAP_TYPES:
                errors.append(f"research_gaps[{i}] invalid gap_type {gp.get('gap_type')!r}")
            for req in ("gap_id", "search_scope_checked", "exclusion_evidence"):
                if not str(gp.get(req, "")).strip():
                    errors.append(f"research_gaps[{i}] missing '{req}'")
            sids = gp.get("supporting_record_ids", [])
            if not isinstance(sids, list) or not sids:
                errors.append(f"research_gaps[{i}] must cite supporting_record_ids[] (cannot equate 0 hits to a gap)")

    # 8. Evidence grounding
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, analysis_data)
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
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
                errors.append(f"evidence[{i}] verbatim_excerpt not grounded in local corpus")

    # 9. Small-sample / unknown-year uncertainty honesty
    if (has_small_sample or (isinstance(cs, dict) and cs.get("unknown_year_count", 0) > 0)) and not res.get("uncertainties"):
        errors.append("uncertainties cannot be empty when small-sample (<5) years or unknown_year records exist")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate research frontier & trend analysis result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.analysis_json) if args.analysis_json else None,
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
