#!/usr/bin/env python3
"""
Zero-dependency output-contract assembler for challenge-308a6fdc (Writing 01).
Packages an editable manuscript draft + structured writing metadata into /app/output/result.json
(and any path-typed output_contract artifact such as manuscript.md), preserving case_id,
preserved_facts, evidence_map, change_log, status, and uncertainties.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HEADING_RE = re.compile(r"^(?:#{1,6}|\\(?:sub)*section\*?\{)([^\n}]+)", re.MULTILINE)


def extract_sections(text: str) -> list[str]:
    return [re.sub(r"[#*{}]", "", h).strip() for h in HEADING_RE.findall(text) if h.strip()]


def build_result(
    case_data: dict[str, Any],
    index_data: dict[str, Any],
    draft_text: str,
    meta_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or index_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    manuscript_rel = "manuscript.md"
    if isinstance(contract, dict):
        for k, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                val = str(spec["value"])
                if val != "result.json":
                    manuscript_rel = val
                    break

    manuscript_path = out_dir / manuscript_rel
    manuscript_path.parent.mkdir(parents=True, exist_ok=True)
    manuscript_path.write_text(draft_text, encoding="utf-8")

    fact_reg = index_data.get("fact_registry") or {}
    preserved_nums = [
        tok for tok in fact_reg.get("numbers_and_units", [])
        if (m := re.search(r"-?\d+(?:\.\d+)?", tok)) and m.group(0) in draft_text
    ]
    preserved_cites = [
        c for c in fact_reg.get("inline_citations", []) if c in draft_text
    ]
    preserved_figs = [
        f for f in fact_reg.get("figure_table_labels", []) if f.lower() in draft_text.lower()
    ]
    locked_ok = all(
        re.sub(r"\s+", "", span) in re.sub(r"\s+", "", draft_text)
        for span in index_data.get("locked_spans", [])
    )

    sections_present = extract_sections(draft_text)
    missing_sections = list(meta_data.get("missing_sections_or_fields") or [])
    uncertainties = list(meta_data.get("uncertainties") or [])
    for c in index_data.get("conflicts_and_gaps", {}).get("conflicts", []):
        msg = f"Material conflict ({c.get('type')}): {json.dumps(c.get('details'), ensure_ascii=False)}"
        if msg not in uncertainties:
            uncertainties.append(msg)

    status_obj = meta_data.get("status")
    if not isinstance(status_obj, dict):
        has_conflict = bool(index_data.get("conflicts_and_gaps", {}).get("conflicts"))
        status_obj = {
            "code": "partial" if (has_conflict or missing_sections) else "success",
            "reason": (
                "Grounded manuscript generated; cross-material conflicts or missing fields marked for human review."
                if (has_conflict or missing_sections)
                else "Complete manuscript synthesized and grounded against indexed materials."
            ),
        }

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {
            "format": meta_data.get("format", "markdown"),
            "file_path": manuscript_rel,
            "text": draft_text,
            "sections_present": sections_present,
            "missing_sections_or_fields": missing_sections,
        },
        "preserved_facts": {
            "numbers_and_units": preserved_nums,
            "citations_verified": preserved_cites,
            "figure_table_labels": preserved_figs,
            "locked_spans_preserved": locked_ok,
        },
        "evidence_map": list(meta_data.get("evidence_map") or []),
        "change_log": list(meta_data.get("change_log") or []),
        "status": status_obj,
        "uncertainties": uncertainties,
    }

    # Mirror any extra contract keys if a caller inspects nested `result` / `evidence`
    if isinstance(contract, dict) and ("result" in contract or "evidence" in contract):
        result_obj.setdefault("result", {"text": draft_text, "file_path": manuscript_rel})
        result_obj.setdefault("evidence", result_obj["evidence_map"])

    (out_dir / "result.json").write_text(
        json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build result.json and editable manuscript for challenge-308a6fdc")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--meta", help="Optional JSON with evidence_map, change_log, uncertainties, status")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    index_data = json.loads(Path(args.index).read_text(encoding="utf-8"))
    draft_text = Path(args.draft).read_text(encoding="utf-8")
    meta_data = json.loads(Path(args.meta).read_text(encoding="utf-8")) if args.meta and Path(args.meta).exists() else {}

    res = build_result(case_data, index_data, draft_text, meta_data, Path(args.out_dir))
    print(f"[OK] Built result.json (status={res['status']['code']}) -> {Path(args.out_dir) / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
