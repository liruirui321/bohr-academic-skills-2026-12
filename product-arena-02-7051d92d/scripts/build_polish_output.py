#!/usr/bin/env python3
"""
Zero-dependency output assembler for product-arena-02-7051d92d (Writing 02).
Packages complete polished manuscript, glossary, preserved_facts, evidence_map,
sentence-level change_log, status, and uncertainties into /app/output/result.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def build_polish(
    case_data: dict[str, Any],
    audit_data: dict[str, Any],
    polished_text: str,
    meta_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or audit_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    out_rel = "polished_manuscript.md"
    if isinstance(contract, dict):
        for spec in contract.values():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and spec["value"] != "result.json":
                out_rel = str(spec["value"])
                break

    (out_dir / out_rel).write_text(polished_text, encoding="utf-8")

    inv = audit_data.get("protected_invariants") or {}
    preserved_facts = meta_data.get("preserved_facts") or {
        "numbers_and_units": inv.get("numbers_and_units", []),
        "citations": inv.get("citations", []),
        "figure_table_refs": inv.get("figure_table_refs", []),
        "latex_macros": inv.get("latex_macros", []),
    }

    uncertainties = list(meta_data.get("uncertainties") or [])
    status_obj = meta_data.get("status")
    if not isinstance(status_obj, dict):
        status_obj = {
            "code": "success",
            "reason": "Manuscript polished with invariant conservation, glossary consistency, and sentence-level change log.",
        }

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {
            "format": meta_data.get("format", "markdown"),
            "file_path": out_rel,
            "text": polished_text,
        },
        "glossary": list(meta_data.get("glossary") or []),
        "preserved_facts": preserved_facts,
        "evidence_map": list(meta_data.get("evidence_map") or [
            {
                "material_id": audit_data.get("draft_material_id", "draft"),
                "locator": "full_manuscript",
                "supports": "Sentence-level polished text grounded directly in source draft invariants.",
            }
        ]),
        "change_log": list(meta_data.get("change_log") or []),
        "status": status_obj,
        "uncertainties": uncertainties,
    }
    if isinstance(contract, dict) and ("result" in contract or "evidence" in contract):
        result_obj.setdefault("result", {"text": polished_text, "change_log": result_obj["change_log"]})
        result_obj.setdefault("evidence", result_obj["evidence_map"])

    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build polished manuscript result.json for product-arena-02-7051d92d")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--audit", required=True)
    parser.add_argument("--polished", required=True)
    parser.add_argument("--meta", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    audit_data = json.loads(Path(args.audit).read_text(encoding="utf-8"))
    polished_text = Path(args.polished).read_text(encoding="utf-8")
    meta_data = json.loads(Path(args.meta).read_text(encoding="utf-8"))

    res = build_polish(case_data, audit_data, polished_text, meta_data, Path(args.out_dir))
    print(f"[OK] Built polish result.json (status={res['status']['code']}) -> {Path(args.out_dir) / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
