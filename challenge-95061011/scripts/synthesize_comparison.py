#!/usr/bin/env python3
"""Deterministic Step-2 multi-document synthesis builder for challenge-95061011."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inspect_corpus_workorder import discover_input_dir  # noqa: E402

_RESULT_KEYS = (
    "documents_covered", "excluded_or_unreadable_documents", "comparison_matrix",
    "comparability_assessment", "comparable_subsets", "noncomparable_conditions",
    "unreported_conditions", "synthesis_relations", "conflict_attributions",
    "minority_findings_preserved",
)


def build_result_payload(cindex: dict[str, Any], case_data: dict[str, Any] | None = None) -> dict[str, Any]:
    case_d = case_data or {}
    status = cindex.get("status", "success")
    if status not in ("success", "partial", "unreadable", "cannot_determine", "failed"):
        status = "success"
    result_obj = {k: cindex.get(k, {} if k == "comparability_assessment" else []) for k in _RESULT_KEYS}
    return {
        "case_id": str(case_d.get("case_id") or cindex.get("case_id") or "UNKNOWN_CASE"),
        "status": status,
        "status_reason": cindex.get("status_reason") or f"Synthesized {len(result_obj['documents_covered'])} document(s).",
        "result": result_obj,
        "evidence": cindex.get("evidence", []),
        "uncertainties": cindex.get("uncertainties", []),
    }


def write_outputs(payload: dict[str, Any], contract: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if isinstance(contract, dict):
        for spec in contract.values():
            if not isinstance(spec, dict) or not spec.get("required") or spec.get("type") != "path":
                continue
            rel = str(spec.get("value", ""))
            if not rel or rel == "result.json":
                continue
            tf = out_dir / rel
            tf.parent.mkdir(parents=True, exist_ok=True)
            if rel.endswith(".md"):
                lines = [f"# Comparison Matrix ({payload['case_id']})", ""]
                for r in payload["result"].get("comparison_matrix", []):
                    lines.append(f"## {r.get('source_document_id')}")
                    lines.extend(f"- **{k}**: {v.get('value')} (unit={v.get('unit', 'none')}, para={v.get('paragraph_id')})" for k, v in (r.get("fields") or {}).items())
                tf.write_text("\n".join(lines) + "\n", encoding="utf-8")
            else:
                tf.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build /app/output/result.json from corpus_index.json.")
    parser.add_argument("--corpus-index", type=Path, required=True)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    cindex = json.loads(args.corpus_index.read_text(encoding="utf-8"))
    case_p = args.case_json or (discover_input_dir(args.input_dir or None) / "case.json")
    case_data = json.loads(case_p.read_text(encoding="utf-8-sig")) if case_p.exists() else {}
    payload = build_result_payload(cindex, case_data)
    write_outputs(payload, case_data.get("output_contract") or cindex.get("output_contract") or {}, args.out_dir)
    print(json.dumps({"case_id": payload["case_id"], "status": payload["status"], "docs": len(payload["result"]["documents_covered"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
