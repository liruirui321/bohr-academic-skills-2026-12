#!/usr/bin/env python3
"""
Deterministic <2s Frontier, Inflection, & Output Contract Packager
for challenge-073af7d3 (V2.1).

Builds volume-adjusted topic_evolution, multi-criteria representative_works,
exclusion-backed research_gaps, bursting keywords, co-occurrence clusters,
explicit snapshot/survivorship/venue caveats, and writes /app/output/result.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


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


def build_result_json(ana: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    cs = ana.get("corpus_summary", {})
    trends = ana.get("temporal_trends", [])
    recs = ana.get("deduplicated_records", [])
    years = [t["year"] for t in trends]
    span_label = f"{min(years)}-{max(years)}" if years else "undated"

    topic_evolution = [
        {
            "theme_id": f"T{i}",
            "topic": ft["topic"],
            "stage_label": span_label,
            "evolution_type": ft["evolution_signal"],
            "lifecycle_stage": ft.get("lifecycle_stage", ft["evolution_signal"]),
            "inflection_type": ft.get("inflection_type", "steady_or_plateau"),
            "cagr": ft.get("cagr"),
            "share_delta": ft.get("share_delta"),
            "volume_adjusted_velocity": ft.get("volume_adjusted_velocity"),
            "first_order_slope": ft.get("first_order_slope"),
            "second_order_slope": ft.get("second_order_slope"),
            "consecutive_growth_years": ft.get("consecutive_growth_years"),
            "citation_total": ft.get("citation_total", 0),
            "yearly_series": ft.get("yearly_series", []),
            "evidence_note": (
                f"Early={ft['early_count']} ({ft.get('share_early', 0):.1%}), "
                f"recent={ft['recent_count']} ({ft.get('share_recent', 0):.1%}), "
                f"share_delta={ft.get('share_delta', 0):+.2%}, CAGR={ft.get('cagr', 0):+.2%}, "
                f"slope2={ft.get('second_order_slope', 0):+.2f}, citations={ft.get('citation_total', 0)}."
            ),
        }
        for i, ft in enumerate(ana.get("frontier_topics", []), 1)
    ]

    representative_works = [
        {
            "record_id": rep["record_id"],
            "stage_label": str(rep.get("year") or "unknown"),
            "selection_criterion": rep["selection_criterion"],
            "composite_score": rep["composite_score"],
            "rationale": f"Selected via multi-criteria score={rep['composite_score']} ({rep['selection_criterion']}).",
        }
        for rep in ana.get("representative_candidates", [])[:8]
    ]

    gap_cells = ana.get("emerging_gap_matrix", [])
    s_gaps = [g for g in gap_cells if g.get("gap_classification") == "structural_whitespace"]
    h_gaps = [g for g in gap_cells if g.get("gap_classification") != "structural_whitespace"]
    chosen_gaps = s_gaps[:4] + h_gaps[:2]
    if len(chosen_gaps) < 6:
        chosen_gaps.extend([g for g in gap_cells if g not in chosen_gaps][: 6 - len(chosen_gaps)])
    research_gaps = [
        {
            "gap_id": f"G{i}",
            "gap_type": g.get("gap_classification", "structural_whitespace"),
            "gap_classification": g.get("gap_classification", "structural_whitespace"),
            "topic": g["topic"],
            "dimension": g["method_or_dimension"],
            "topic_record_count": g.get("topic_record_count", 0),
            "method_record_count": g.get("method_record_count", 0),
            "search_scope_checked": g["search_scope_checked"],
            "exclusion_evidence": (
                f"Zero co-occurrences of ({g['topic']} x {g['method_or_dimension']}) within bounded corpus "
                f"(topic_n={g.get('topic_record_count', 0)}, method_n={g.get('method_record_count', 0)}; "
                f"class={g.get('gap_classification', 'structural_whitespace')})."
            ),
            "supporting_record_ids": g.get("supporting_record_ids")
            or [r["record_id"] for r in recs if g["topic"] in r.get("topics", [])][:3]
            or ([recs[0]["record_id"]] if recs else []),
        }
        for i, g in enumerate(chosen_gaps, 1)
    ]
    if not research_gaps and recs:
        research_gaps = [
            {
                "gap_id": "G1",
                "gap_type": "bounded_corpus_coverage",
                "search_scope_checked": f"Local bounded corpus ({cs.get('deduplicated_record_count', 0)} records, {span_label})",
                "exclusion_evidence": "Additional external databases outside local bundle not queried.",
                "supporting_record_ids": [recs[0]["record_id"]],
            }
        ]

    evidence = [
        {
            "element_id": r["record_id"],
            "source_document_id": r.get("source_file", "corpus"),
            "locator": f"year={r.get('year')}",
            "verbatim_excerpt": r.get("title") or r["record_id"],
        }
        for r in recs[:15]
    ]

    small_n = any(t.get("record_count", 0) < 5 for t in trends)
    unknown_n = cs.get("unknown_year_count", 0) > 0
    caveats = ana.get("bias_and_coverage_caveats", {})
    uncertainties = []
    if small_n:
        uncertainties.append({"issue_type": "small_sample_warning", "description": "One or more annual bins have N < 5; percentage swings flagged as small_sample_fluctuation."})
    if unknown_n:
        uncertainties.append({"issue_type": "unknown_year_records", "description": f"{cs['unknown_year_count']} record(s) lack explicit year metadata."})
    if cs.get("date_stage_breakdown", {}).get("preprint", 0) > 0:
        uncertainties.append({"issue_type": "preprint_date_stage", "description": "Corpus contains preprints whose final publication year may shift."})
    uncertainties.append({
        "issue_type": "local_corpus_boundary",
        "description": (
            f"Finite snapshot coverage ({caveats.get('finite_snapshot_coverage', span_label)}); "
            f"survivorship bias ({caveats.get('survivorship_bias', 'unreported')}); "
            f"venue/indexing bias ({caveats.get('venue_and_indexing_bias', 'unreported')})."
        ),
    })

    status = "partial" if (small_n or unknown_n) and recs else ("success" if recs else "cannot_determine")
    status_reason = (
        f"Analyzed {cs.get('deduplicated_record_count', 0)} deduplicated record(s) across {span_label}; "
        f"{len(topic_evolution)} topic signals, {len(research_gaps)} exclusion-backed gap(s)."
    )

    payload: dict[str, Any] = {
        "case_id": ana.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "corpus_summary": cs,
            "temporal_trends": trends,
            "topic_evolution": topic_evolution,
            "terminology_drift_pairs": ana.get("terminology_drift_pairs", []),
            "bursting_keywords": ana.get("bursting_keywords", []),
            "cooccurrence_clusters": ana.get("cooccurrence_clusters", []),
            "representative_works": representative_works,
            "research_gaps": research_gaps,
            "bias_and_coverage_caveats": caveats,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    payload = apply_output_contract(payload, ana.get("output_contract", {}), out_dir)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build frontier & trend contract deliverable.")
    parser.add_argument("--analysis-json", default="/app/work/trend_analysis.json")
    parser.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()

    apath = Path(args.analysis_json)
    if args.analysis_json == "/app/work/trend_analysis.json" and not apath.exists():
        apath = Path.cwd() / "work" / "trend_analysis.json"
    ana = json.loads(apath.read_text(encoding="utf-8"))

    out_dir = Path(args.out_dir)
    if args.out_dir == "/app/output" and not Path("/app").exists():
        out_dir = Path.cwd() / "output"
    res = build_result_json(ana, out_dir)
    print(json.dumps({"case_id": res["case_id"], "gaps": len(res["result"]["research_gaps"]), "status": res["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
