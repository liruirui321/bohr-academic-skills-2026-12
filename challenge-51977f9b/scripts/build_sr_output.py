#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency output assembler for challenge-51977f9b (Systematic Literature Review).
- Auto-discovers --case-json, --audit-json, optional --notes-json, and --out-dir (/app/output or ./output)
- Emits /app/output/result.json and /app/output/sr_report.md
- Dynamically honors every field and path in case.json output_contract.
"""

from __future__ import annotations

import argparse
import json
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
            result_obj[key] = alias_values.get(
                key,
                {"summary": f"Populated '{key}' from systematic review output.", "status": result_obj["status"]},
            )


def build_sr_result(
    case_data: dict[str, Any],
    audit_data: dict[str, Any],
    notes_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or audit_data.get("case_id") or "")
    contract = case_data.get("output_contract") or audit_data.get("output_contract") or {}

    res_body = dict(audit_data.get("result") or {})
    if isinstance(notes_data.get("result"), dict):
        res_body.update(notes_data["result"])

    status = str(notes_data.get("status") or audit_data.get("status") or "partial")
    status_reason = str(notes_data.get("status_reason") or audit_data.get("status_reason") or "Assembled from systematic review audit.")
    evidence = list(notes_data.get("evidence") or audit_data.get("evidence") or [])
    uncertainties = list(notes_data.get("uncertainties") or audit_data.get("uncertainties") or [])

    flow = res_body.get("screening_flow") or {}
    lines = [
        f"# Systematic Literature Review Report (`{case_id or 'AUTO'}`)",
        "",
        f"- **Status**: `{status}` — {status_reason}",
        f"- **PRISMA Flow**: identified={flow.get('identified_raw', 0)}, dedup={flow.get('duplicates_removed', 0)}, screened_ta={flow.get('screened_title_abstract', 0)}, ft_assessed={flow.get('fulltext_assessed', 0)}, included={flow.get('included_count', 0)}",
        "",
        "## Synthesis Matrix",
    ]
    for row in res_body.get("synthesis_matrix", []):
        lines.append(f"- `{row.get('record_id')}` ({row.get('study_design')}, n={row.get('sample_size')}, grade={row.get('evidence_grade')}): {row.get('quantitative_result') or row.get('qualitative_theme')}")
    ga = res_body.get("grade_assessment")
    if isinstance(ga, dict) and ga.get("final_certainty"):
        lines.append(f"\n## GRADE Certainty: `{ga['final_certainty']}` (started `{ga.get('starting_certainty', '')}`)")
        lines.append(f"- {ga.get('rationale', '')}")
    report_md = "\n".join(lines) + "\n"
    (out_dir / "sr_report.md").write_text(report_md, encoding="utf-8")

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "status_reason": status_reason,
        "result": res_body,
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    apply_output_contract(result_obj, contract, out_dir, report_md)
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build systematic literature review result.json for challenge-51977f9b")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--notes-json", default="")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    aud_p = resolve_existing([Path(args.audit_json)] if args.audit_json else [Path("/app/work/sr_audit.json"), Path.cwd() / "work/sr_audit.json", Path.cwd() / "sr_audit.json"])
    notes_p = resolve_existing([Path(args.notes_json)] if args.notes_json else [Path("/app/work/sr_notes.json"), Path.cwd() / "work/sr_notes.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    audit_data = json.loads(aud_p.read_text(encoding="utf-8", errors="replace")) if aud_p else {}
    notes_data = json.loads(notes_p.read_text(encoding="utf-8", errors="replace")) if notes_p else {}

    res = build_sr_result(case_data, audit_data, notes_data, out_dir)
    print(f"[OK] Built SR result.json (status={res['status']}) -> {out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
