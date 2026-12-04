#!/usr/bin/env python3
"""
Zero-dependency Results & Discussion deliverable assembler for challenge-caca73b2 (Writing 10).
Writes /app/output/result.json and /app/output/results_and_discussion.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def build_rd(
    case_data: dict[str, Any],
    extracted_data: dict[str, Any],
    results_text: str,
    discussion_text: str,
    meta_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or extracted_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    md_rel = "results_and_discussion.md"
    if isinstance(contract, dict):
        for spec in contract.values():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and spec["value"] != "result.json":
                md_rel = str(spec["value"])
                break

    combined_md = f"## Results\n\n{results_text.strip()}\n\n## Discussion\n\n{discussion_text.strip()}\n"
    (out_dir / md_rel).write_text(combined_md, encoding="utf-8")

    anchors = extracted_data.get("stat_anchors") or {}
    uncertainties = list(meta_data.get("uncertainties") or [])
    for g in extracted_data.get("data_gaps") or []:
        if g not in uncertainties:
            uncertainties.append(g)

    gaps = extracted_data.get("data_gaps") or []
    status_obj = meta_data.get("status")
    if not isinstance(status_obj, dict):
        status_obj = {
            "code": "partial" if gaps else "success",
            "reason": (
                "Results and Discussion drafted; unresolved data/error-bar gaps flagged in uncertainties."
                if gaps
                else "Data-grounded Results and Discussion drafted with section separation and provenance."
            ),
        }

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {
            "format": "markdown",
            "file_path": md_rel,
            "text": combined_md,
        },
        "results_section": results_text.strip(),
        "discussion_section": discussion_text.strip(),
        "preserved_facts": meta_data.get("preserved_facts") or {
            "figure_table_labels": [f for f in anchors.get("figure_table_labels", []) if f.lower() in combined_md.lower()],
            "error_bar_types": anchors.get("error_bar_types", []),
            "dois_referenced": [d for d in anchors.get("dois", []) if d in combined_md],
        },
        "evidence_map": list(meta_data.get("evidence_map") or []),
        "change_log": list(meta_data.get("change_log") or []),
        "status": status_obj,
        "uncertainties": uncertainties,
    }
    if isinstance(contract, dict) and ("result" in contract or "evidence" in contract):
        result_obj.setdefault("result", {"text": combined_md, "results_section": results_text.strip(), "discussion_section": discussion_text.strip()})
        result_obj.setdefault("evidence", result_obj["evidence_map"])

    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Results & Discussion output for challenge-caca73b2")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--extracted", required=True)
    parser.add_argument("--results-md", required=True)
    parser.add_argument("--discussion-md", required=True)
    parser.add_argument("--meta")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    extracted_data = json.loads(Path(args.extracted).read_text(encoding="utf-8"))
    results_text = Path(args.results_md).read_text(encoding="utf-8")
    discussion_text = Path(args.discussion_md).read_text(encoding="utf-8")
    meta_data = json.loads(Path(args.meta).read_text(encoding="utf-8")) if args.meta and Path(args.meta).exists() else {}

    res = build_rd(case_data, extracted_data, results_text, discussion_text, meta_data, Path(args.out_dir))
    print(f"[OK] Built R&D result.json (status={res['status']['code']}) -> {Path(args.out_dir) / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
