#!/usr/bin/env python3
"""
Zero-deadlock validator for product-arena-01-5a9928c1 (Reading 03, V2).

Exits 1 ONLY on fatal failures:
  1. Missing or invalid JSON in result.json
  2. Empty deliverable (or missing required output_contract path)
  3. Wrong case_id when case.json specifies a non-empty case_id
  4. Unreplaced placeholder strings (TODO/TBD/FIXME/lorem ipsum/placeholder)

Runs `audit_bilingual_draft` and attaches all terminology, numeric, unit,
citation, dropped-clause, and reversed-comparison findings as advisory warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from audit_bilingual_draft import audit_draft

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def discover_case_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")):
        if cand.exists():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    for cand in (Path("/app/output"), Path("output")):
        if (cand / "result.json").exists():
            return cand
    if Path("/app/output").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/output")
    return Path("output")


def discover_workorder(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/translation_workorder.json"), Path("work/translation_workorder.json")):
        if cand.exists():
            return cand
    return None


def validate(case_json_path: Path | None, workorder_path: Path | None, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings.append(f"Could not parse case.json ({case_json_path}): {exc}")
    else:
        warnings.append("No case.json found; skipping case_id and output_contract file checks.")

    expected_cid = str(case_data.get("case_id") or "")
    contract = case_data.get("output_contract", {})

    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "errors": [f"Missing required {res_path}"], "warnings": warnings}

    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict) or not res:
        return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": warnings}

    # Fatal 1: case_id match when present
    if expected_cid and res.get("case_id") != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")

    # Fatal 2: required output_contract paths & non-empty deliverable
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res and fname not in (res.get("result") or {}):
                warnings.append(f"output_contract field '{fname}' missing at top-level/result")

    has_body = bool(res.get("result")) or bool(res.get("claims")) or bool(res.get("evidence"))
    if not has_body:
        errors.append("result.json deliverable is empty (missing result, claims, and evidence)")

    # Fatal 3: unreplaced placeholders
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # Advisory bilingual audit
    wo_data = None
    if workorder_path and workorder_path.exists():
        try:
            wo_data = json.loads(workorder_path.read_text(encoding="utf-8"))
        except Exception:
            wo_data = None

    audit = audit_draft(res, wo_data)
    for iss in audit.get("issues", []):
        warnings.append(f"[{iss['category']}] {iss['segment_id']}: {iss['detail']}")

    if wo_data:
        uncs = res.get("uncertainties") if isinstance(res.get("uncertainties"), list) else []
        if wo_data.get("glossary_conflicts") and not uncs:
            warnings.append("Workorder contains glossary_conflicts not noted in uncertainties.")
        if wo_data.get("unreadable_pages") and not uncs:
            warnings.append("Workorder contains unreadable_pages not noted in uncertainties.")

    if not res.get("status"):
        warnings.append("Missing top-level 'status' field.")
    if "uncertainties" not in res:
        warnings.append("Missing top-level 'uncertainties' field.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "audit_summary": {
            "checked_segments": audit["checked_segments"],
            "locked_terms_checked": audit["locked_terms_checked"],
            "issue_count": audit["issue_count"],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-deadlock validator for Reading 03 translation (V2).")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--workorder-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    case_path = discover_case_json(args.case_json)
    out_dir = discover_out_dir(args.out_dir)
    wo_path = discover_workorder(args.workorder_json)

    report = validate(case_path, wo_path, out_dir)
    out_txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out_txt, encoding="utf-8")
    print(out_txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
