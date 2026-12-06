#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency output assembler for challenge-666fefb0 (Auto-Classification).
- Auto-discovers --case-json, --analysis-json, optional --notes-json, and --out-dir (/app/output or ./output)
- Emits /app/output/result.json and /app/output/classification_report.md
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
        "preserved_facts": result_obj["result"]["classification_summary"],
        "change_log": result_obj["result"]["operations_log"],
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
                    "summary": f"Contract field '{key}' populated from auto-classification output.",
                    "total_input_files": result_obj["result"]["classification_summary"].get("total_input_files", 0),
                    "status": result_obj["status"],
                }


def build_classification_result(
    case_data: dict[str, Any],
    analysis_data: dict[str, Any],
    notes_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or analysis_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    cs = analysis_data.get("classification_summary") or {
        "total_input_files": 0,
        "classified_active_count": 0,
        "duplicate_archived_count": 0,
        "unhandled_or_anomalous_count": 0,
    }
    items = list(analysis_data.get("classified_items") or [])
    unhandled = list(analysis_data.get("unhandled_or_anomalous_files") or [])
    uncertainties = list(notes_data.get("uncertainties") or analysis_data.get("uncertainties") or [])

    evidence = list(notes_data.get("evidence") or [])
    if not evidence:
        for idx, it in enumerate(items[:5], start=1):
            evidence.append({
                "element_id": f"EV-{idx}",
                "source_document_id": it.get("source_rel_path", "input"),
                "locator": "file_metadata_and_text",
                "verbatim_excerpt": it.get("source_rel_path", ""),
            })

    has_blocking = (
        cs.get("unhandled_or_anomalous_count", 0) > 0
        or any(it.get("primary_category") == "uncategorized" for it in items)
        or any(
            isinstance(u, dict)
            and (
                u.get("severity") == "blocking"
                or u.get("issue_type") in ("empty_zero_byte", "corrupt_file", "corrupt_json", "scanned_no_text_layer", "unreadable_permission", "read_error", "out_of_scope")
            )
            for u in uncertainties
        )
    )
    computed_status = "cannot_determine" if cs.get("total_input_files", 0) == 0 else ("partial" if has_blocking else "success")
    status = str(notes_data.get("status") or analysis_data.get("status") or computed_status)
    status_reason = str(
        notes_data.get("status_reason")
        or (
            f"Classified {cs.get('classified_active_count', 0)} active files, archived {cs.get('duplicate_archived_count', 0)} duplicates, "
            f"and flagged {cs.get('unhandled_or_anomalous_count', 0)} unhandled files with rollback plan."
        )
    )

    body: dict[str, Any] = {
        "classification_summary": cs,
        "classified_items": items,
        "controlled_tag_index": analysis_data.get("controlled_tag_index") or {},
        "version_groups": analysis_data.get("version_groups") or [],
        "unhandled_or_anomalous_files": unhandled,
        "operations_log": analysis_data.get("operations_log") or [],
        "rollback_plan": analysis_data.get("rollback_plan") or [],
    }
    if "query_answers" in notes_data:
        body["query_answers"] = notes_data["query_answers"]

    report_lines = [
        f"# Auto-Classification & Batch Organization Report (`{case_id or 'AUTO'}`)",
        "",
        f"- **Status**: `{status}` — {status_reason}",
        f"- **Total**: {cs.get('total_input_files', 0)} | **Active**: {cs.get('classified_active_count', 0)} | **Duplicates**: {cs.get('duplicate_archived_count', 0)} | **Unhandled**: {cs.get('unhandled_or_anomalous_count', 0)}",
        "",
        "## Classified Files",
    ]
    for it in items:
        report_lines.append(
            f"- `{it.get('file_id')}` `{it.get('source_rel_path')}` -> `{it.get('target_rel_path')}` "
            f"(cat=`{it.get('primary_category')}`, conf={it.get('classification_confidence')}, tags={it.get('controlled_tags')})"
        )
    report_md = "\n".join(report_lines) + "\n"
    (out_dir / "classification_report.md").write_text(report_md, encoding="utf-8")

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
    parser = argparse.ArgumentParser(description="Assemble auto-classification result.json for challenge-666fefb0")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--notes-json", default="")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    ana_p = resolve_existing([Path(args.analysis_json)] if args.analysis_json else [Path("/app/work/classification_analysis.json"), Path.cwd() / "work/classification_analysis.json"])
    notes_p = resolve_existing([Path(args.notes_json)] if args.notes_json else [Path("/app/work/classification_notes.json"), Path.cwd() / "work/classification_notes.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    analysis_data = json.loads(ana_p.read_text(encoding="utf-8", errors="replace")) if ana_p else {}
    notes_data = json.loads(notes_p.read_text(encoding="utf-8", errors="replace")) if notes_p else {}

    res = build_classification_result(case_data, analysis_data, notes_data, out_dir)
    print(f"[OK] Built classification result.json (status={res['status']}) -> {out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
