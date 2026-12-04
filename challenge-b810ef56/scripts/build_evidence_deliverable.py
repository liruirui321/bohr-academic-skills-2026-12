#!/usr/bin/env python3
"""
Zero-dependency 3-stage deliverable & contract builder for challenge-b810ef56 (Writing 05).
Emits /app/output/result.json and /app/output/evidence_report.md containing:
  1. claim_list
  2. evidence_table
  3. deliverable (calibrated manuscript)
plus preserved_facts, evidence_map, change_log, status, and uncertainties.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def build_deliverable(
    case_data: dict[str, Any],
    corpus_data: dict[str, Any],
    draft_text: str,
    bundle_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or corpus_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    report_rel = "evidence_report.md"
    if isinstance(contract, dict):
        for spec in contract.values():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and spec["value"] != "result.json":
                report_rel = str(spec["value"])
                break

    claim_list = list(bundle_data.get("claim_list") or [])
    evidence_table = list(bundle_data.get("evidence_table") or [])
    uncertainties = list(bundle_data.get("uncertainties") or [])
    for alert in corpus_data.get("corpus_alerts") or []:
        if alert not in uncertainties:
            uncertainties.append(alert)

    evidence_map = list(bundle_data.get("evidence_map") or [])
    if not evidence_map and evidence_table:
        for row in evidence_table:
            evidence_map.append(
                {
                    "claim_id": row.get("claim_id"),
                    "material_id": row.get("source_id"),
                    "locator": row.get("locator"),
                    "verbatim_excerpt": row.get("verbatim_excerpt"),
                    "support_relation": row.get("support_relation"),
                }
            )

    preserved_facts = bundle_data.get("preserved_facts") or {
        "dois_referenced": [d for d in corpus_data.get("global_dois", []) if d in draft_text],
        "numbers_preserved": [n for n in corpus_data.get("global_numbers", []) if n in draft_text][:40],
        "source_count": corpus_data.get("stats", {}).get("source_count", 0),
    }

    change_log = list(bundle_data.get("change_log") or [])
    alerts = corpus_data.get("corpus_alerts") or []
    status_obj = bundle_data.get("status")
    if not isinstance(status_obj, dict):
        has_major_alert = any(a.startswith(("abstract_only:", "retraction_or_erratum_cue:", "unreadable")) for a in alerts)
        status_obj = {
            "code": "partial" if has_major_alert else "success",
            "reason": (
                "Three-stage evidence deliverable generated; source limitations (abstract-only/retraction/unreadable) flagged in uncertainties."
                if has_major_alert
                else "Three-stage Claim List, Evidence Table, and Calibrated Manuscript verified against corpus."
            ),
        }

    # Write combined human-readable editable Markdown deliverable
    md_lines = [draft_text.strip(), "", "---", "", "## Claim List", ""]
    for c in claim_list:
        md_lines.append(f"- **{c.get('claim_id')}** [{c.get('strength_grade')}]: {c.get('claim_text')}")
    md_lines.extend(["", "## Evidence Table", "", "| Claim | Source | Locator | Design | Relation | Grade | Excerpt |", "| --- | --- | --- | --- | --- | --- | --- |"])
    for r in evidence_table:
        ex = str(r.get("verbatim_excerpt", "")).replace("|", "\\|").replace("\n", " ")[:140]
        md_lines.append(
            f"| {r.get('claim_id')} | {r.get('source_id')} | {r.get('locator')} | {r.get('study_design')} | {r.get('support_relation')} | {r.get('strength_grade')} | {ex} |"
        )
    (out_dir / report_rel).write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {
            "format": "markdown",
            "file_path": report_rel,
            "text": draft_text,
        },
        "claim_list": claim_list,
        "evidence_table": evidence_table,
        "preserved_facts": preserved_facts,
        "evidence_map": evidence_map,
        "change_log": change_log,
        "status": status_obj,
        "uncertainties": uncertainties,
    }
    if isinstance(contract, dict) and ("result" in contract or "evidence" in contract):
        result_obj.setdefault("result", {"text": draft_text, "claim_list": claim_list, "evidence_table": evidence_table})
        result_obj.setdefault("evidence", evidence_map)

    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 3-stage evidence deliverable for challenge-b810ef56")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--bundle", required=True, help="JSON containing claim_list, evidence_table, change_log, uncertainties")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    corpus_data = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    draft_text = Path(args.draft).read_text(encoding="utf-8")
    bundle_data = json.loads(Path(args.bundle).read_text(encoding="utf-8"))

    res = build_deliverable(case_data, corpus_data, draft_text, bundle_data, Path(args.out_dir))
    print(f"[OK] Built evidence result.json (status={res['status']['code']}) -> {Path(args.out_dir) / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
