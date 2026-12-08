#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-60a8202d
(Citation Tracing & Related-Work Discovery).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_EDGE_TYPES = {"cites_backward", "cited_by_forward", "co_citation", "bibliographic_coupling", "shared_dataset_or_author"}
ALLOWED_ROLES = {"seed", "foundational_origin", "bridge_node", "recent_followup", "parallel_related", "retracted_or_corrected"}
HARD_PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum)\b|\[insert\b", re.I)
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_LIVE_RE = re.compile(
    r"(?:verified live remote citations|100% latest citations worldwide|guaranteed global novelty)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, trace_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if trace_data:
        chunks.append(json.dumps(trace_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    trace_json_path: Path | None,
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

    # 1. case_id
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract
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

    # 3. Top-level keys & status
    for req in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req not in res:
            errors.append(f"Missing top-level field '{req}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    # 4. Placeholder & false live/novelty claim ban (allow legitimate paper titles/DOIs/excerpts containing 'placeholder')
    raw_dump = json.dumps(res, ensure_ascii=False)
    sanitized = json.loads(raw_dump)
    for n in (sanitized.get("result") or {}).get("canonical_nodes") or []:
        if isinstance(n, dict):
            n.pop("title", None)
            n.pop("doi", None)
    for ev in sanitized.get("evidence") or []:
        if isinstance(ev, dict):
            ev.pop("verbatim_excerpt", None)
    if HARD_PLACEHOLDER_RE.search(raw_dump) or PLACEHOLDER_RE.search(json.dumps(sanitized, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_LIVE_RE.search(raw_dump):
        errors.append("Output makes unverified live-citation or global novelty claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    # 5. Graph summary conservation
    gs = body.get("graph_summary", {})
    for k in ("seed_count", "raw_node_count", "canonical_node_count", "edge_count"):
        if not isinstance(gs.get(k), int) or gs[k] < 0:
            errors.append(f"graph_summary.{k} must be a non-negative integer")
    if isinstance(gs.get("canonical_node_count"), int) and isinstance(gs.get("raw_node_count"), int):
        if gs["canonical_node_count"] > gs["raw_node_count"]:
            errors.append("Node conservation violation: canonical_node_count > raw_node_count")

    trace_data: dict[str, Any] | None = None
    if trace_json_path and trace_json_path.exists():
        trace_data = json.loads(trace_json_path.read_text(encoding="utf-8"))
        exp_canon = trace_data.get("graph_summary", {}).get("canonical_node_count")
        if isinstance(exp_canon, int) and isinstance(gs.get("canonical_node_count"), int) and gs["canonical_node_count"] != exp_canon:
            errors.append(f"canonical_node_count ({gs['canonical_node_count']}) diverges from trace ({exp_canon})")

    # 6. Canonical nodes check
    nodes = body.get("canonical_nodes", [])
    canon_ids: set[str] = set()
    retracted_seen = False
    if not isinstance(nodes, list) or not nodes:
        errors.append("canonical_nodes must be a non-empty list")
    else:
        if isinstance(gs.get("canonical_node_count"), int) and len(nodes) != gs["canonical_node_count"]:
            errors.append(f"canonical_nodes length ({len(nodes)}) != graph_summary.canonical_node_count ({gs['canonical_node_count']})")
        for idx, n in enumerate(nodes):
            if not isinstance(n, dict):
                errors.append(f"canonical_nodes[{idx}] must be an object")
                continue
            cid = str(n.get("canonical_node_id") or "")
            if not cid or cid in canon_ids:
                errors.append(f"canonical_nodes[{idx}] missing or duplicate canonical_node_id {cid!r}")
            canon_ids.add(cid)
            if n.get("network_role") not in ALLOWED_ROLES:
                errors.append(f"canonical_nodes[{idx}] invalid network_role {n.get('network_role')!r}")
            if n.get("retracted_or_corrected") is True:
                retracted_seen = True

    # 7. Citation edges direction & provenance check
    edges = body.get("citation_edges", [])
    if isinstance(edges, list):
        if isinstance(gs.get("edge_count"), int) and len(edges) != gs["edge_count"]:
            errors.append(f"citation_edges length ({len(edges)}) != graph_summary.edge_count ({gs['edge_count']})")
        for idx, e in enumerate(edges):
            if not isinstance(e, dict):
                errors.append(f"citation_edges[{idx}] must be an object")
                continue
            if e.get("edge_type") not in ALLOWED_EDGE_TYPES:
                errors.append(f"citation_edges[{idx}] invalid edge_type {e.get('edge_type')!r}")
            if not str(e.get("source_db") or "").strip():
                errors.append(f"citation_edges[{idx}] missing source_db provenance")
            if e.get("source_node_id") not in canon_ids or e.get("target_node_id") not in canon_ids:
                errors.append(f"citation_edges[{idx}] references unknown canonical_node_id")

    # 8. Citation paths connectivity & boundary declaration
    paths = body.get("citation_paths", [])
    if isinstance(paths, list):
        for idx, cp in enumerate(paths):
            if not isinstance(cp, dict):
                continue
            if cp.get("seed_id") not in canon_ids or cp.get("target_id") not in canon_ids:
                errors.append(f"citation_paths[{idx}] references unknown seed_id or target_id")
            hops = cp.get("hops", [])
            if not isinstance(hops, list) or not hops:
                errors.append(f"citation_paths[{idx}] must contain non-empty hops")
    bdec = body.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("global_novelty_claim") is True:
        errors.append("boundary_declaration must set global_novelty_claim=False")

    # 9. Evidence grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, trace_data)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{idx}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local corpus")

    # 10. Uncertainty honesty when retracted nodes exist
    unc = res.get("uncertainties", [])
    if retracted_seen and not unc and status == "success":
        errors.append("status cannot be 'success' with empty uncertainties when retracted/corrected nodes exist")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate citation tracing result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--trace-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.trace_json) if args.trace_json else None,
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
