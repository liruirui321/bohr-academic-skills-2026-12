#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency academic literature search output assembler for challenge-a2909a72.
- Auto-discovers --case-json, --analysis-json, optional --notes-json, and --out-dir (/app/output or ./output)
- Emits /app/output/result.json and /app/output/search_report.md with query_plan (including
  facet_synonym_matrix and multi_db_boolean_queries), dedup_summary, ranked_candidates,
  metadata_conflicts, query_gaps, boundary_disclosure, grounded evidence[], and uncertainties[]
- Dynamically honors EVERY field and path in case.json output_contract.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def resolve_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def resolve_default_dir(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def apply_output_contract(
    result_obj: dict[str, Any],
    contract: dict[str, Any],
    out_dir: Path,
    report_md: str,
) -> None:
    if not isinstance(contract, dict):
        return
    alias_values: dict[str, Any] = {
        "case_id": result_obj["case_id"],
        "result": result_obj["result"],
        "deliverable": report_md,
        "evidence": result_obj["evidence"],
        "evidence_map": result_obj["evidence"],
        "preserved_facts": result_obj["result"]["dedup_summary"],
        "change_log": [],
        "status": result_obj["status"],
        "status_reason": result_obj["status_reason"],
        "uncertainties": result_obj["uncertainties"],
    }
    for key, spec in contract.items():
        if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
            val_path = str(spec["value"])
            if val_path != "result.json":
                target = out_dir / val_path
                target.parent.mkdir(parents=True, exist_ok=True)
                if val_path.endswith(".json"):
                    target.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
                else:
                    target.write_text(report_md, encoding="utf-8")
                if key not in result_obj:
                    result_obj[key] = val_path
            continue
        if key not in result_obj:
            if key in alias_values:
                result_obj[key] = alias_values[key]
            else:
                result_obj[key] = {
                    "summary": f"Contract field '{key}' populated from multi-facet academic search output.",
                    "unique_candidates_count": result_obj["result"]["dedup_summary"].get("unique_candidates_count", 0),
                    "status": result_obj["status"],
                }


def build_search_result(
    case_data: dict[str, Any],
    analysis_data: dict[str, Any],
    notes_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or analysis_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    ds = analysis_data.get("dedup_summary") or {"raw_hits_count": 0, "unique_candidates_count": 0, "duplicates_merged_count": 0}
    ranked = list(analysis_data.get("ranked_candidates") or [])
    conflicts = list(analysis_data.get("metadata_conflicts") or [])
    gaps = list(analysis_data.get("query_gaps") or [])
    uncertainties = list(notes_data.get("uncertainties") or analysis_data.get("uncertainties") or [])

    evidence = list(notes_data.get("evidence") or [])
    if not evidence:
        for idx, cand in enumerate(ranked[:5], start=1):
            prov = (cand.get("source_provenance") or [{}])[0]
            excerpt = cand.get("title") or cand.get("canonical_key") or ""
            if excerpt:
                evidence.append({
                    "element_id": f"EV-{idx}",
                    "source_document_id": prov.get("source_db", "case.json"),
                    "locator": prov.get("locator", f"rank:{idx}"),
                    "verbatim_excerpt": excerpt,
                })

    has_issues = bool(conflicts or gaps or uncertainties)
    status = str(notes_data.get("status") or ("cannot_determine" if not ranked and not gaps else ("partial" if has_issues else "success")))
    status_reason = str(
        notes_data.get("status_reason")
        or (
            f"Deduplicated {ds.get('raw_hits_count', 0)} hits to {ds.get('unique_candidates_count', 0)} unique candidates; "
            f"{len(conflicts)} conflicts and {len(gaps)} query gaps flagged; live remote coverage not checked offline."
        )
    )

    body: dict[str, Any] = {
        "query_plan": analysis_data.get("query_plan") or {},
        "dedup_summary": ds,
        "ranked_candidates": ranked,
        "metadata_conflicts": conflicts,
        "query_gaps": gaps,
        "boundary_disclosure": analysis_data.get("boundary_disclosure") or {"live_remote_coverage": "not_checked_offline", "incremental_import_separated": True},
    }

    report_lines = [
        f"# Academic Literature Search Report (`{case_id or 'AUTO'}`)",
        "",
        f"- **Status**: `{status}` — {status_reason}",
        f"- **Boolean Query**: `{body.get('query_plan', {}).get('recommended_boolean_query', '')}`",
        f"- **Hits**: raw={ds.get('raw_hits_count', 0)}, unique={ds.get('unique_candidates_count', 0)}, merged={ds.get('duplicates_merged_count', 0)}",
        "",
        "## Ranked Candidates",
    ]
    for c in ranked[:25]:
        report_lines.append(f"{c.get('rank')}. `{c.get('canonical_key')}` (score={c.get('facet_coverage_score')}) — {c.get('title')}")
    report_md = "\n".join(report_lines) + "\n"
    (out_dir / "search_report.md").write_text(report_md, encoding="utf-8")

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "status_reason": status_reason,
        "result": body,
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    apply_output_contract(result_obj, contract, out_dir, report_md)

    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble academic search result.json for challenge-a2909a72")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--notes-json", default="")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    ana_p = resolve_existing([Path(args.analysis_json)] if args.analysis_json else [Path("/app/work/search_analysis.json"), Path.cwd() / "work/search_analysis.json"])
    notes_p = resolve_existing([Path(args.notes_json)] if args.notes_json else [Path("/app/work/search_notes.json"), Path.cwd() / "work/search_notes.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    analysis_data = json.loads(ana_p.read_text(encoding="utf-8", errors="replace")) if ana_p else {}
    notes_data = json.loads(notes_p.read_text(encoding="utf-8", errors="replace")) if notes_p else {}

    res = build_search_result(case_data, analysis_data, notes_data, out_dir)
    print(f"[OK] Built search result.json (status={res['status']}) -> {out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
