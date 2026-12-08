#!/usr/bin/env python3
"""
Deterministic Step-2 multi-document synthesis builder for challenge-95061011.
Transforms /app/work/corpus_index.json into contract-compliant /app/output/result.json
(and only emits extra contract files when explicitly required by output_contract).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def build_result_payload(cindex: dict[str, Any], case_data: dict[str, Any] | None = None) -> dict[str, Any]:
    case_d = case_data or {}
    case_id = str(case_d.get("case_id") or cindex.get("case_id") or "UNKNOWN_CASE")
    status = cindex.get("status", "success")
    if status not in ("success", "partial", "unreadable", "cannot_determine", "failed"):
        status = "success"

    result_obj = {
        "documents_covered": cindex.get("documents_covered", []),
        "excluded_or_unreadable_documents": cindex.get("excluded_or_unreadable_documents", []),
        "comparison_matrix": cindex.get("comparison_matrix", []),
        "comparability_assessment": cindex.get("comparability_assessment", {"axes_tested": [], "pairwise_or_group_checks": []}),
        "comparable_subsets": cindex.get("comparable_subsets", []),
        "noncomparable_conditions": cindex.get("noncomparable_conditions", []),
        "unreported_conditions": cindex.get("unreported_conditions", []),
        "synthesis_relations": cindex.get("synthesis_relations", []),
        "conflict_attributions": cindex.get("conflict_attributions", []),
        "minority_findings_preserved": cindex.get("minority_findings_preserved", []),
    }

    payload: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "status_reason": cindex.get("status_reason") or f"Synthesized {len(result_obj['documents_covered'])} document(s).",
        "result": result_obj,
        "evidence": cindex.get("evidence", []),
        "uncertainties": cindex.get("uncertainties", []),
    }

    contract = case_d.get("output_contract") or cindex.get("output_contract") or {}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if fname == "case_id" or (isinstance(spec, dict) and spec.get("type") == "path"):
                continue
            if fname not in payload:
                payload[fname] = payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    return payload


def write_outputs(payload: dict[str, Any], contract: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if isinstance(contract, dict):
        for _, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required") or spec.get("type") != "path":
                continue
            rel = str(spec.get("value", ""))
            if not rel or rel == "result.json":
                continue
            tf = out_dir / rel
            tf.parent.mkdir(parents=True, exist_ok=True)
            if rel.endswith(".md"):
                rows = payload["result"].get("comparison_matrix", [])
                lines = [f"# Comparison Matrix ({payload['case_id']})", ""]
                for r in rows:
                    lines.append(f"## {r.get('source_document_id')}")
                    for k, v in (r.get("fields") or {}).items():
                        lines.append(f"- **{k}**: {v.get('value')} (unit={v.get('unit', 'none')}, para={v.get('paragraph_id')})")
                tf.write_text("\n".join(lines) + "\n", encoding="utf-8")
            else:
                tf.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build /app/output/result.json from corpus_index.json.")
    parser.add_argument("--corpus-index", type=Path, required=True)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    cindex = json.loads(args.corpus_index.read_text(encoding="utf-8"))
    case_data = json.loads(args.case_json.read_text(encoding="utf-8")) if (args.case_json and args.case_json.exists()) else {}
    payload = build_result_payload(cindex, case_data)
    contract = case_data.get("output_contract") or cindex.get("output_contract") or {}
    write_outputs(payload, contract, args.out_dir)
    print(json.dumps({"case_id": payload["case_id"], "status": payload["status"], "docs": len(payload["result"]["documents_covered"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
