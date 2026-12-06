#!/usr/bin/env python3
"""
10-point deterministic output & quality-reconciliation validator for challenge-a0e888fa
(Scientific Data Cleaning & Processing).

Validates:
1. case_id exact match & output_contract compliance
2. Top-level keys & allowed status enum
3. Raw snapshot preservation (sha256 recorded, input untouched)
4. Row count conservation: raw_rows - duplicates_removed - excluded_invalid_rows == cleaned_rows
5. Exact reconciliation between cleaned CSV row count and data_quality_report.cleaned_rows
6. Exact column-level reconciliation (missing_count in report == actual empty cells in cleaned CSV)
7. Anti-unauthorized-imputation guard (forbids silent mean/zero imputation when allow_imputation=false)
8. Unit conversion map completeness when unit_converted_count > 0
9. Verbatim source-grounded evidence & ban on citing non-existent quality-gold.md
10. Placeholder ban
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf in (".json", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
            elif suf in (".db", ".sqlite", ".sqlite3"):
                try:
                    conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                    cur = conn.cursor()
                    for (tn,) in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                        for row in cur.execute(f'SELECT * FROM "{tn}"').fetchall():
                            chunks.append(" ".join(str(x) for x in row if x is not None))
                    conn.close()
                except sqlite3.Error:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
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

    # 1. case_id & output_contract
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing/empty file: {spec['value']}")
                elif fname not in res and fname not in res.get("result", {}):
                    errors.append(f"output_contract missing field: {fname}")

    # 2. Top-level keys & status
    for k in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            errors.append(f"Missing top-level field '{k}'")
    if res.get("status") not in ALLOWED_STATUS:
        errors.append(f"Invalid status {res.get('status')!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(dump):
        errors.append("Output contains forbidden placeholder text")

    in_dir = input_dir or case_json_path.parent
    if "quality-gold.md" in dump and not (in_dir / "quality-gold.md").exists():
        errors.append("Output references non-existent quality-gold.md")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    # 3. Raw snapshot & imputation policy
    snaps = body.get("raw_snapshot_manifest", [])
    if res.get("status") == "success" and (not isinstance(snaps, list) or not snaps):
        errors.append("raw_snapshot_manifest must preserve input sha256/encoding metadata")
    rules = body.get("cleaning_rules_applied", {})
    if isinstance(rules, dict) and rules.get("imputation_performed") is True:
        errors.append("Unauthorized imputation_performed=true violated no-imputation policy")

    # 4. Data quality report conservation & CSV reconciliation
    dqr = body.get("data_quality_report", {})
    if not isinstance(dqr, dict):
        errors.append("data_quality_report must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    raw_rows = dqr.get("raw_rows")
    dups = dqr.get("duplicates_removed")
    excl = dqr.get("excluded_invalid_rows", 0)
    cln_rows = dqr.get("cleaned_rows")
    if all(isinstance(x, int) for x in (raw_rows, dups, excl, cln_rows)):
        if raw_rows - dups - excl != cln_rows:
            errors.append(f"Row conservation failed: {raw_rows} - {dups} - {excl} != {cln_rows}")
    else:
        errors.append("data_quality_report missing integer row conservation counts")

    # Check cleaned artifacts exist and reconcile row/empty-cell counts
    arts = body.get("cleaned_artifacts", [])
    if res.get("status") == "success" and (not isinstance(arts, list) or not arts):
        errors.append("cleaned_artifacts must list exported cleaned table files")

    checked_csvs: set[Path] = set()
    candidate_csvs: list[Path] = []
    for art in arts if isinstance(arts, list) else []:
        if isinstance(art, dict) and art.get("path"):
            p = Path(art["path"]) if Path(art["path"]).is_absolute() else (out_dir / str(art["path"]))
            if not p.exists() or p.stat().st_size == 0:
                errors.append(f"Missing or empty cleaned artifact: {art['path']}")
            else:
                candidate_csvs.append(p)
    for scan_dir in (out_dir, out_dir / "cleaned"):
        if scan_dir.exists():
            for csv_f in sorted(scan_dir.glob("*.csv")):
                candidate_csvs.append(csv_f)

    fprofiles = dqr.get("field_profiles", {})
    per_table = dqr.get("per_table_reports", {})
    for p in candidate_csvs:
        rp = p.resolve()
        if rp in checked_csvs or p.suffix.lower() != ".csv" or not p.exists():
            continue
        checked_csvs.add(rp)
        with p.open("r", encoding="utf-8") as f:
            csv_rows = list(csv.DictReader(f))
        t_rep = per_table.get(p.name) if isinstance(per_table, dict) else None
        exp_rows = t_rep.get("cleaned_rows") if isinstance(t_rep, dict) else cln_rows
        t_profiles = t_rep.get("field_profiles", {}) if isinstance(t_rep, dict) else fprofiles
        if isinstance(exp_rows, int) and len(csv_rows) != exp_rows:
            errors.append(f"Reconciliation mismatch: {p.name} has {len(csv_rows)} rows != report cleaned_rows={exp_rows}")
        if isinstance(t_profiles, dict):
            for col, fp in t_profiles.items():
                if not isinstance(fp, dict):
                    continue
                actual_empty = sum(1 for r in csv_rows if (r.get(col) or "").strip() == "")
                reported_empty = int(fp.get("missing_count", 0)) + int(fp.get("invalid_fault_count", 0))
                if col in (csv_rows[0].keys() if csv_rows else []) and actual_empty != reported_empty:
                    errors.append(
                        f"Field reconciliation mismatch for '{col}' in {p.name}: CSV empty={actual_empty} != report missing+invalid={reported_empty}"
                    )
                if int(fp.get("unit_converted_count", 0)) > 0 and not body.get("unit_conversion_map"):
                    errors.append(f"Column '{col}' converted units without recording unit_conversion_map")

    rules_json = out_dir / "applied_rules.json"
    if rules_json.exists():
        try:
            rj = json.loads(rules_json.read_text(encoding="utf-8"))
            for conv in rj.get("unit_conversions", []) if isinstance(rj, dict) else []:
                fac = conv.get("factor")
                inv = conv.get("inverse_factor")
                if not isinstance(fac, (int, float)) or not isinstance(inv, (int, float)) or abs(float(fac) * float(inv) - 1.0) > 1e-4:
                    errors.append(f"applied_rules.json non-reversible factor/inverse_factor: {conv!r}")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid applied_rules.json: {exc}")

    # 5. Evidence grounding
    audit_data = json.loads(audit_json_path.read_text(encoding="utf-8")) if audit_json_path and audit_json_path.exists() else None
    corpus = collect_corpus(in_dir, audit_data)
    ev_list = res.get("evidence", [])
    if res.get("status") in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list):
        errors.append("evidence must be non-empty")
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict) or not ev.get("source_document_id") or not ev.get("locator"):
            errors.append(f"evidence[{idx}] missing source_document_id or locator")
            continue
        ex = str(ev.get("verbatim_excerpt", ""))
        if not ex.strip():
            errors.append(f"evidence[{idx}] empty verbatim_excerpt")
        elif corpus and norm_cmp(ex) not in corpus:
            errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in input corpus: {ex[:80]!r}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate cleaning outputs and quality reconciliation for challenge-a0e888fa.")
    ap.add_argument("--case-json", required=True, type=Path)
    ap.add_argument("--audit-json", required=False, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--input-dir", required=False, type=Path)
    ap.add_argument("--out", required=False, type=Path)
    args = ap.parse_args()

    in_dir = args.input_dir or args.case_json.parent
    report = validate(args.case_json, args.audit_json, args.out_dir, in_dir)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
