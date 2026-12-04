#!/usr/bin/env python3
"""
12-point deterministic validator for product-arena-10-760d1a0b (Reading 15: Literature Knowledge Graph).
Checks case_id, output_contract, multi-paper metadata isolation, no fabricated PDF pages,
verbatim paragraph grounding, relation integrity, cross-paper merge/non-merge audit,
>=3 executed queries, and anti-placeholder rules.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "unreadable", "failed"}
ALLOWED_RELATIONS = {
    "USES", "APPLIES_TO", "MEASURED_BY", "COMPARES_WITH", "OUTPERFORMS",
    "SUPPORTS", "CONTRADICTS", "PART_OF", "CAUSES_OR_ASSOCIATED_WITH", "REPORTED_IN",
}
ALLOWED_ORIGINS = {"author_direct", "cited_review", "speculative"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def validate(case_json_path: Path, corpus_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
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

    # 1. case_id exact match
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract checks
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

    # 3. Top-level fields & status
    for rk in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            errors.append(f"Missing top-level field '{rk}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder check
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    # 5. Load corpus index for provenance & metadata isolation
    corpus_docs: dict[str, dict[str, Any]] = {}
    corpus_text_by_sid: dict[str, str] = {}
    if corpus_json_path and corpus_json_path.exists():
        cdata = json.loads(corpus_json_path.read_text(encoding="utf-8"))
        for d in cdata.get("documents", []):
            sid = d["source_id"]
            corpus_docs[sid] = d
            corpus_text_by_sid[sid] = norm_cmp(" ".join(p.get("text", "") for p in d.get("paragraphs", [])))

    result_obj = res.get("result", {})
    if not isinstance(result_obj, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    # 6. Multi-paper metadata isolation check
    out_docs = result_obj.get("documents", [])
    if len(corpus_docs) >= 2:
        out_sids = {d.get("source_id") for d in out_docs if isinstance(d, dict)}
        missing_sids = set(corpus_docs.keys()) - out_sids
        if missing_sids:
            errors.append(f"result.documents missing independent source_id(s): {sorted(missing_sids)}")
        # Ensure Paper 1 DOI/title is not copied onto Paper 2
        if len(out_docs) >= 2:
            d0, d1 = out_docs[0], out_docs[1]
            if d0.get("doi") and d1.get("doi") and d0["doi"] == d1["doi"] and d0["source_id"] != d1["source_id"]:
                errors.append(f"Cross-paper DOI bleed detected between {d0['source_id']} and {d1['source_id']}")
            if d0.get("title") and d1.get("title") and d0["title"] == d1["title"] and d0["source_id"] != d1["source_id"]:
                errors.append(f"Cross-paper title bleed detected between {d0['source_id']} and {d1['source_id']}")

    # Helper to validate provenance entries
    def check_prov(pv: dict[str, Any], ctx: str) -> None:
        sid = str(pv.get("source_id", ""))
        pid = str(pv.get("paragraph_id", ""))
        exc = str(pv.get("verbatim_excerpt", ""))
        pg = pv.get("page")
        if not sid or not pid or not exc.strip():
            errors.append(f"{ctx}: provenance missing source_id, paragraph_id, or verbatim_excerpt")
            return
        if corpus_docs:
            if sid not in corpus_docs:
                errors.append(f"{ctx}: unknown source_id {sid!r}")
                return
            has_pdf = bool(corpus_docs[sid].get("has_pdf_pages", False))
            if not has_pdf and pg is not None:
                errors.append(f"{ctx}: fabricated PDF page={pg!r} for non-PDF source {sid!r} (has_pdf_pages=false)")
            ex_n = norm_cmp(exc)
            if len(ex_n) >= 8 and ex_n not in corpus_text_by_sid.get(sid, ""):
                errors.append(f"{ctx}: verbatim_excerpt not found in {sid!r}: {exc[:70]!r}")

    # 7. Nodes check
    nodes = result_obj.get("nodes", [])
    node_ids: set[str] = set()
    if status in ("success", "partial") and not nodes:
        errors.append("result.nodes cannot be empty when status is success/partial")
    for idx, n in enumerate(nodes):
        nid = str(n.get("node_id", ""))
        if not nid:
            errors.append(f"nodes[{idx}] missing node_id")
        elif nid in node_ids:
            errors.append(f"Duplicate node_id: {nid}")
        node_ids.add(nid)
        pvs = n.get("provenance", [])
        if not isinstance(pvs, list) or not pvs:
            errors.append(f"nodes[{idx}] ({nid}) missing provenance")
        else:
            for j, pv in enumerate(pvs):
                check_prov(pv, f"nodes[{idx}].provenance[{j}]")

    # 8. Edges check
    edges = result_obj.get("edges", [])
    edge_ids: set[str] = set()
    for idx, e in enumerate(edges):
        eid = str(e.get("edge_id", ""))
        if not eid:
            errors.append(f"edges[{idx}] missing edge_id")
        elif eid in edge_ids:
            errors.append(f"Duplicate edge_id: {eid}")
        edge_ids.add(eid)
        if e.get("source_node") not in node_ids or e.get("target_node") not in node_ids:
            errors.append(f"edges[{idx}] ({eid}) references unknown node ID")
        if e.get("relation_type") not in ALLOWED_RELATIONS:
            errors.append(f"edges[{idx}] ({eid}) invalid relation_type {e.get('relation_type')!r}")
        if e.get("assertion_origin") not in ALLOWED_ORIGINS:
            errors.append(f"edges[{idx}] ({eid}) invalid assertion_origin {e.get('assertion_origin')!r}")
        pvs = e.get("provenance", [])
        if not isinstance(pvs, list) or not pvs:
            errors.append(f"edges[{idx}] ({eid}) missing provenance")
        else:
            for j, pv in enumerate(pvs):
                check_prov(pv, f"edges[{idx}].provenance[{j}]")

    # 9. Cross-paper alignment & anti-conflation audit
    if len(corpus_docs) >= 2:
        if not isinstance(result_obj.get("merge_decisions"), list):
            errors.append("merge_decisions must be a list")
        nmc = result_obj.get("non_merge_conflicts")
        if not isinstance(nmc, list) or len(nmc) == 0:
            errors.append("non_merge_conflicts must be a non-empty list for multi-paper corpora")

    # 10. >=3 executed queries check
    queries = result_obj.get("queries", [])
    if not isinstance(queries, list) or len(queries) < 3:
        errors.append(f"result.queries must include at least 3 executed queries (got {len(queries) if isinstance(queries, list) else 0})")
    else:
        for qi, q in enumerate(queries):
            if not isinstance(q, dict):
                errors.append(f"queries[{qi}] must be an object")
                continue
            for req in ("query_id", "query_text", "subgraph_node_ids", "subgraph_edge_ids", "answer_summary", "evidence_refs", "unconfirmed_or_missing"):
                if req not in q:
                    errors.append(f"queries[{qi}] missing '{req}'")

    # 11. Top-level evidence check
    evs = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evs, list) or len(evs) == 0):
        errors.append("Top-level evidence must be non-empty")
    for idx, ev in enumerate(evs if isinstance(evs, list) else []):
        if isinstance(ev, dict):
            check_prov(ev, f"evidence[{idx}]")

    # 12. Uncertainties list check
    if not isinstance(res.get("uncertainties"), list):
        errors.append("uncertainties must be a list")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Reading 15 Knowledge Graph output.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--corpus-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = validate(args.case_json, args.corpus_json, args.out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
