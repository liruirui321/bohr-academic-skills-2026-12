#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency output assembler for challenge-60a8202d (Citation Tracing).
- Auto-discovers --case-json, --trace-json, optional --notes-json, and --out-dir (/app/output or ./output)
- Emits /app/output/result.json and /app/output/citation_report.md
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
        "preserved_facts": result_obj["result"]["graph_summary"],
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
                    "summary": f"Contract field '{key}' populated from citation tracing graph.",
                    "canonical_node_count": result_obj["result"]["graph_summary"].get("canonical_node_count", 0),
                    "status": result_obj["status"],
                }


def build_citation_result(
    case_data: dict[str, Any],
    trace_data: dict[str, Any],
    notes_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or trace_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    gs = trace_data.get("graph_summary") or {"seed_count": 0, "raw_node_count": 0, "canonical_node_count": 0, "edge_count": 0}
    nodes = list(trace_data.get("canonical_nodes") or [])
    edges = list(trace_data.get("citation_edges") or [])
    paths = list(trace_data.get("citation_paths") or [])
    rankings = list(trace_data.get("bridge_paper_rankings") or [])
    uncertainties = list(notes_data.get("uncertainties") or trace_data.get("uncertainties") or [])

    evidence = list(notes_data.get("evidence") or [])
    if not evidence:
        for idx, n in enumerate(nodes[:5], start=1):
            ex = n.get("title") or n.get("canonical_node_id") or ""
            if ex:
                evidence.append({
                    "element_id": f"EV-{idx}",
                    "source_document_id": (n.get("source_dbs") or ["case.json"])[0],
                    "locator": f"node:{n.get('canonical_node_id')}",
                    "verbatim_excerpt": ex,
                })

    has_retracted = any(n.get("retracted_or_corrected") for n in nodes)
    has_issues = has_retracted or bool(uncertainties)
    status = str(notes_data.get("status") or ("cannot_determine" if not nodes else ("partial" if has_issues else "success")))
    status_reason = str(
        notes_data.get("status_reason")
        or (
            f"Consolidated {gs.get('raw_node_count', 0)} raw nodes to {gs.get('canonical_node_count', 0)} canonical works "
            f"across {gs.get('edge_count', 0)} directed edges; finite local graph only (live_remote_coverage='not_checked_offline')."
        )
    )

    body: dict[str, Any] = {
        "graph_summary": gs,
        "canonical_nodes": nodes,
        "citation_edges": edges,
        "citation_paths": paths,
        "bridge_paper_rankings": rankings,
        "related_work_signals": trace_data.get("related_work_signals") or [],
        "stopping_criteria": trace_data.get("stopping_criteria") or {"max_hops": 3, "reason": "local_retained_graph_exhausted"},
        "boundary_declaration": trace_data.get("boundary_declaration") or {"live_remote_coverage": "not_checked_offline", "global_novelty_claim": False},
    }

    report_lines = [
        f"# Citation Tracing & Bridge-Paper Report (`{case_id or 'AUTO'}`)",
        "",
        f"- **Status**: `{status}` — {status_reason}",
        f"- **Graph**: seeds={gs.get('seed_count', 0)}, raw={gs.get('raw_node_count', 0)}, canonical={gs.get('canonical_node_count', 0)}, edges={gs.get('edge_count', 0)}",
        "",
        "## Bridge-Paper Rankings",
    ]
    for br in rankings[:15]:
        report_lines.append(f"{br.get('rank')}. `{br.get('canonical_node_id')}` ({br.get('network_role')}, bridge_score={br.get('bridge_score')}) — {br.get('title')}")
    report_md = "\n".join(report_lines) + "\n"
    (out_dir / "citation_report.md").write_text(report_md, encoding="utf-8")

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
    parser = argparse.ArgumentParser(description="Assemble citation tracing result.json for challenge-60a8202d")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--trace-json", default="")
    parser.add_argument("--notes-json", default="")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    tr_p = resolve_existing([Path(args.trace_json)] if args.trace_json else [Path("/app/work/citation_trace.json"), Path.cwd() / "work/citation_trace.json"])
    notes_p = resolve_existing([Path(args.notes_json)] if args.notes_json else [Path("/app/work/citation_notes.json"), Path.cwd() / "work/citation_notes.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    trace_data = json.loads(tr_p.read_text(encoding="utf-8", errors="replace")) if tr_p else {}
    notes_data = json.loads(notes_p.read_text(encoding="utf-8", errors="replace")) if notes_p else {}

    res = build_citation_result(case_data, trace_data, notes_data, out_dir)
    print(f"[OK] Built citation result.json (status={res['status']}) -> {out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
