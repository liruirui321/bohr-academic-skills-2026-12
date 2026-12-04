#!/usr/bin/env python3
"""
V2.0.0 Non-deadlocking diagnostic validator for challenge-60a8202d (Citation Tracing).
- Auto-discovers --case-json, --trace-json, --out-dir, and --input-dir
- Tolerates missing case.json or citation_trace.json cleanly
- Separates critical_errors (missing/invalid result.json, empty deliverable/result,
  case_id mismatch, missing required contract path file, placeholders) from advisory
  warnings (node conservation, edge direction/dangling node, global novelty claim, excerpt grounding).
- Exits 0 whenever critical_errors is empty so agents never deadlock.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "unable_to_determine", "failed"}
ALLOWED_EDGE_TYPES = {"cites_backward", "cited_by_forward", "co_citation", "bibliographic_coupling", "shared_dataset_or_author"}
ALLOWED_ROLES = {"seed", "foundational_origin", "bridge_node", "recent_followup", "parallel_related", "retracted_or_corrected"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live remote citations|100% latest citations worldwide|guaranteed global novelty)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def resolve_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def resolve_default_dir(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def collect_corpus_strings(input_dir: Path | None, trace_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if trace_data:
        chunks.append(json.dumps(trace_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_data: dict[str, Any],
    trace_data: dict[str, Any] | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    expected_case_id = str(case_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [f"Missing required {result_path}"], "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON in result.json: {exc}"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    if not isinstance(res, dict):
        msg = "result.json must be a JSON object"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    if expected_case_id and res.get("case_id") != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict):
                if fname not in res:
                    warnings.append(f"output_contract field '{fname}' missing at top level")
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif spec.get("required", False) and fname not in res and fname not in (res.get("result") or {}):
                warnings.append(f"output_contract missing required field: {fname}")

    for req in ("result", "evidence", "status", "uncertainties"):
        if req not in res:
            warnings.append(f"Recommended top-level field '{req}' missing")

    raw_status = res.get("status")
    status = str(raw_status.get("code") if isinstance(raw_status, dict) else (raw_status or ""))
    if status and status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")

    body = res.get("result")
    deliv = res.get("deliverable")
    if status in ("", "success", "partial") and not body and not deliv:
        critical_errors.append("Empty deliverable: both result and deliverable are empty")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump):
        warnings.append("Output makes unverified live-citation or global novelty claim")

    body_dict = body if isinstance(body, dict) else {}
    gs = body_dict.get("graph_summary", {})
    if isinstance(gs, dict):
        if isinstance(gs.get("canonical_node_count"), int) and isinstance(gs.get("raw_node_count"), int):
            if gs["canonical_node_count"] > gs["raw_node_count"]:
                warnings.append("Node conservation violation: canonical_node_count > raw_node_count")
        if trace_data:
            exp_canon = trace_data.get("graph_summary", {}).get("canonical_node_count")
            if isinstance(exp_canon, int) and isinstance(gs.get("canonical_node_count"), int) and gs["canonical_node_count"] != exp_canon:
                warnings.append(f"canonical_node_count ({gs['canonical_node_count']}) diverges from trace ({exp_canon})")

    nodes = body_dict.get("canonical_nodes", [])
    canon_ids: set[str] = set()
    retracted_seen = False
    if isinstance(nodes, list):
        for idx, n in enumerate(nodes):
            if not isinstance(n, dict):
                continue
            cid = str(n.get("canonical_node_id") or "")
            if cid:
                canon_ids.add(cid)
            if n.get("network_role") not in ALLOWED_ROLES:
                warnings.append(f"canonical_nodes[{idx}] invalid network_role {n.get('network_role')!r}")
            if n.get("retracted_or_corrected") is True:
                retracted_seen = True

    edges = body_dict.get("citation_edges", [])
    if isinstance(edges, list):
        for idx, e in enumerate(edges):
            if not isinstance(e, dict):
                continue
            if e.get("edge_type") not in ALLOWED_EDGE_TYPES:
                warnings.append(f"citation_edges[{idx}] invalid edge_type {e.get('edge_type')!r}")
            if not str(e.get("source_db") or "").strip():
                warnings.append(f"citation_edges[{idx}] missing source_db provenance")
            if canon_ids and (e.get("source_node_id") not in canon_ids or e.get("target_node_id") not in canon_ids):
                warnings.append(f"citation_edges[{idx}] references unknown canonical_node_id")

    bdec = body_dict.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("global_novelty_claim") is True:
        warnings.append("boundary_declaration must set global_novelty_claim=False")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        warnings.append("evidence should be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir, trace_data)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                continue
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{idx}] verbatim_excerpt not found verbatim in local corpus")

    unc = res.get("uncertainties", [])
    if retracted_seen and not unc and status == "success":
        warnings.append("status='success' with empty uncertainties when retracted/corrected nodes exist")

    return {
        "valid": len(critical_errors) == 0,
        "strict_fidelity_passed": len(critical_errors) == 0 and len(warnings) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate citation tracing result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--trace-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    tr_p = resolve_existing([Path(args.trace_json)] if args.trace_json else [Path("/app/work/citation_trace.json"), Path.cwd() / "work/citation_trace.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")
    in_dir = resolve_existing([Path(args.input_dir)] if args.input_dir else ([case_p.parent] if case_p else []) + [Path("/input"), Path("/app/input"), Path.cwd() / "input"])

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    trace_data = json.loads(tr_p.read_text(encoding="utf-8", errors="replace")) if tr_p else None

    rep = validate(case_data, trace_data, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
