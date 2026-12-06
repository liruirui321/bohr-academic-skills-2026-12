#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) workorder-driven data cleaner and quality auditor
for challenge-a0e888fa (Scientific Data Cleaning & Processing).

Reads /input (case.json, task.md, data dictionary, unit/QC rules, cleaning workorder,
CSV/TSV/JSON/SQLite tables), records immutable raw SHA-256 snapshots, repairs storage/
encoding faults (BOM, gb18030/latin-1, unicode minus, comma thousands, delimiter shifts),
classifies missing_unreported / below_lod / invalid_or_corrupt / true_zero WITHOUT
unauthorized mean/zero imputation, deduplicates on normalized primary keys, executes
reversible unit conversions, writes cleaned CSVs, and emits a 100%-reconciled
field-level quality audit JSON + Markdown report.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-999", "-999.0", "-9999", "-9999.0", "missing", "--"}
NUMERIC_SENTINELS = {-999.0, -9999.0}
BELOW_LOD_TOKENS = {"nd", "n.d.", "<lod", "bdl", "<dl"}
BELOW_LOD_RE = re.compile(r"^<\s*\d+(?:\.\d+)?$")
UNIT_FACTORS = {
    ("ug/l", "mg/l"): 0.001,
    ("μg/l", "mg/l"): 0.001,
    ("ug/ml", "mg/l"): 1.0,
    ("μg/ml", "mg/l"): 1.0,
    ("mg/ml", "mg/l"): 1000.0,
    ("g/l", "mg/l"): 1000.0,
    ("mg/kg", "ug/g"): 1.0,
    ("ppm", "mg/l"): 1.0,
    ("ppb", "ug/l"): 1.0,
    ("cm", "mm"): 10.0,
    ("m", "mm"): 1000.0,
    ("um", "mm"): 0.001,
    ("μm", "mm"): 0.001,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def repair_unicode(s: str) -> str:
    return (
        s.replace("\ufeff", "")
        .replace("\u2212", "-")
        .replace("\u2013", "-")
        .replace("\u00a0", " ")
        .strip()
    )


def sniff_decode(raw: bytes) -> tuple[str, str, bool]:
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            txt = raw.decode(enc)
            return txt, enc, had_bom
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace", had_bom


def detect_delimiter(header_line: str, default_delim: str) -> str:
    counts = {d: header_line.count(d) for d in (",", "\t", ";")}
    best = max(counts.items(), key=lambda kv: kv[1])
    return best[0] if best[1] > 0 else default_delim


def norm_key(val: str) -> str:
    return re.sub(r"[\s_\-]+", "", repair_unicode(val).lower())


def load_sentinel_rules(input_dir: Path, case_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rules: dict[str, dict[str, Any]] = {}
    raw_rules = case_data.get("sentinel_and_unit_rules") or case_data.get("field_rules") or {}
    if isinstance(raw_rules, dict):
        for k, v in raw_rules.items():
            if isinstance(v, dict):
                rules[str(k)] = dict(v)
    for fname in ("sentinel-and-unit-rules.json", "sentinel_rules.json"):
        p = input_dir / fname
        if p.exists():
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
                fields = obj.get("fields", obj) if isinstance(obj, dict) else {}
                if isinstance(fields, dict):
                    for k, v in fields.items():
                        if isinstance(v, dict):
                            rules[str(k)] = {**rules.get(str(k), {}), **v}
            except json.JSONDecodeError:
                pass
    return rules


def parse_numeric_with_inline_unit(
    raw_val: str,
    field_rule: dict[str, Any] | None = None,
) -> tuple[str, float | None, str]:
    s = repair_unicode(raw_val)
    low = s.lower()
    rule = field_rule or {}
    fld_missing = {str(x).lower() for x in rule.get("missing_tokens", [])}
    fld_lod = {str(x).lower() for x in rule.get("below_lod_tokens", [])}
    preserve_neg = bool(rule.get("preserve_negative_sentinels", False))

    if low in (MISSING_TOKENS - {"-999", "-999.0", "-9999", "-9999.0"}) or low in fld_missing:
        return "missing_unreported", None, ""
    if (not preserve_neg and not rule.get("missing_tokens")) and low in {"-999", "-999.0", "-9999", "-9999.0"}:
        return "missing_unreported", None, ""
    if low in BELOW_LOD_TOKENS or low in fld_lod or BELOW_LOD_RE.match(low):
        return "below_lod", None, ""
    # Check inline unit like "5000 ug/L" or "1,250.5 mg/L"
    m = re.match(r"^([+-]?[\d,]+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([a-zA-Zμ/]+)?$", s)
    if m:
        num_str = m.group(1).replace(",", "")
        unit_str = (m.group(2) or "").strip()
        try:
            v = float(num_str)
            if not math.isfinite(v):
                return "missing_unreported", None, ""
            if (not preserve_neg and not rule.get("missing_tokens")) and v in NUMERIC_SENTINELS:
                return "missing_unreported", None, ""
            if fld_missing and str(int(v) if v.is_integer() else v) in fld_missing:
                return "missing_unreported", None, ""
            if v == 0.0:
                return "true_zero", 0.0, unit_str
            return "numeric", v, unit_str
        except ValueError:
            return "invalid_or_corrupt", None, ""
    return "invalid_or_corrupt", None, ""


def norm_date(raw_val: str) -> str | None:
    s = repair_unicode(raw_val)
    m = re.match(r"^(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})(?:[T\s].*)?$", s)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


def load_raw_tables(input_dir: Path) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            raw = p.read_bytes()
            txt, enc, had_bom = sniff_decode(raw)
            lines = [ln for ln in txt.splitlines() if ln.strip() != ""]
            delim = detect_delimiter(lines[0] if lines else ",", "\t" if suf == ".tsv" else ",")
            rdr = csv.DictReader(lines, delimiter=delim)
            hdrs = [repair_unicode(h) for h in (rdr.fieldnames or [])]
            rows = [{repair_unicode(k): v for k, v in r.items() if k is not None} for r in rdr]
            tables.append({
                "source": rel,
                "name": p.stem,
                "sha256": sha256_file(p),
                "encoding_detected": enc,
                "had_bom": had_bom,
                "delimiter_detected": delim,
                "headers": hdrs,
                "rows": rows,
            })
        elif suf in (".db", ".sqlite", ".sqlite3"):
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                cur = conn.cursor()
                tnames = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                for tn in tnames:
                    cur.execute(f'SELECT * FROM "{tn}"')
                    hdrs = [d[0] for d in cur.description or []]
                    rows = [dict(zip(hdrs, rec)) for rec in cur.fetchall()]
                    tables.append({
                        "source": f"{rel}::{tn}",
                        "name": tn,
                        "sha256": sha256_file(p),
                        "encoding_detected": "utf-8",
                        "had_bom": False,
                        "delimiter_detected": "sqlite",
                        "headers": hdrs,
                        "rows": rows,
                    })
            finally:
                conn.close()
    return tables


def clean_table(
    tbl: dict[str, Any],
    dictionary: dict[str, Any],
    workorder: dict[str, Any],
    out_dir: Path,
    sentinel_rules: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    headers: list[str] = tbl["headers"]
    raw_rows: list[dict[str, Any]] = tbl["rows"]
    pk_cols: list[str] = [c for c in workorder.get("primary_key", []) if c in headers]
    if not pk_cols:
        for cand in ("sample_id", "record_id", "id"):
            if cand in headers:
                pk_cols = [cand]
                break

    # Deduplicate (exact + normalized primary key)
    seen_exact: set[tuple[tuple[str, str], ...]] = set()
    seen_pk: dict[tuple[str, ...], int] = {}
    kept_rows: list[dict[str, Any]] = []
    dedup_log: list[dict[str, Any]] = []

    for r_idx, row in enumerate(raw_rows):
        sig = tuple((h, repair_unicode(str(row.get(h, "") or ""))) for h in headers)
        if sig in seen_exact:
            dedup_log.append({"dropped_row_index": r_idx, "reason": "exact_duplicate"})
            continue
        seen_exact.add(sig)
        if pk_cols:
            pk_val = tuple(norm_key(str(row.get(c, "") or "")) for c in pk_cols)
            if all(pk_val) and pk_val in seen_pk:
                dedup_log.append({
                    "dropped_row_index": r_idx,
                    "kept_row_index": seen_pk[pk_val],
                    "reason": "normalized_primary_key_duplicate",
                    "key": list(pk_val),
                })
                continue
            seen_pk[pk_val] = len(kept_rows)
        kept_rows.append(dict(row))

    field_profiles: dict[str, Any] = {}
    cleaned_rows: list[dict[str, Any]] = [dict() for _ in kept_rows]
    change_log: list[dict[str, Any]] = []
    unit_conversion_map: list[dict[str, Any]] = []

    for h in headers:
        fspec = dictionary.get(h, {}) if isinstance(dictionary, dict) else {}
        frule = (sentinel_rules or {}).get(h, {})
        ftype = str(fspec.get("type", "")).lower()
        target_unit = str(fspec.get("target_unit") or fspec.get("unit") or frule.get("target_unit") or "").strip()
        src_unit_default = str(fspec.get("source_unit") or frule.get("source_unit") or target_unit).strip()
        qc_min = fspec.get("min", frule.get("min"))
        qc_max = fspec.get("max", frule.get("max"))

        # Auto-infer numeric if not specified in dictionary
        if not ftype:
            non_empty = [repair_unicode(str(r.get(h, "") or "")) for r in kept_rows if repair_unicode(str(r.get(h, "") or ""))]
            num_hits = sum(1 for v in non_empty if parse_numeric_with_inline_unit(v, frule)[0] in ("numeric", "true_zero"))
            if non_empty and num_hits >= 0.5 * len(non_empty):
                ftype = "numeric"
            elif non_empty and sum(1 for v in non_empty if norm_date(v) is not None) >= 0.6 * len(non_empty):
                ftype = "date"
            else:
                ftype = "string"

        stats = {
            "inferred_or_dict_type": ftype,
            "target_unit": target_unit or "unit_not_reported",
            "sentinel_rule_source": "per_field_rule" if frule else "default_standard",
            "valid_count": 0,
            "missing_count": 0,
            "below_lod_count": 0,
            "invalid_fault_count": 0,
            "true_zero_count": 0,
            "unit_converted_count": 0,
            "qc_out_of_bounds_count": 0,
        }

        conv_seen: set[tuple[str, str, float]] = set()
        for r_idx, row in enumerate(kept_rows):
            raw_val = "" if row.get(h) is None else str(row.get(h))
            rep_val = repair_unicode(raw_val)

            if ftype in ("numeric", "float", "int", "number"):
                kind, num_v, inline_unit = parse_numeric_with_inline_unit(rep_val, frule)
                if kind == "missing_unreported":
                    stats["missing_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                    if rep_val != "":
                        change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": "", "action": "sentinel_to_null_no_imputation"})
                elif kind == "below_lod":
                    stats["below_lod_count"] += 1
                    cleaned_rows[r_idx][h] = rep_val
                    change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": rep_val, "action": "flagged_below_lod_preserved"})
                elif kind == "invalid_or_corrupt":
                    stats["invalid_fault_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                    change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": "", "action": "corrupt_value_cleared_no_imputation"})
                else:
                    if kind == "true_zero":
                        stats["true_zero_count"] += 1
                    used_unit = inline_unit or src_unit_default
                    final_v = float(num_v)  # type: ignore[arg-type]
                    if target_unit and used_unit and used_unit.lower() != target_unit.lower():
                        factor = UNIT_FACTORS.get((used_unit.lower(), target_unit.lower()))
                        if factor is not None:
                            final_v = round(final_v * factor, 8)
                            stats["unit_converted_count"] += 1
                            if (used_unit, target_unit, factor) not in conv_seen:
                                conv_seen.add((used_unit, target_unit, factor))
                                unit_conversion_map.append({
                                    "column": h,
                                    "from_unit": used_unit,
                                    "to_unit": target_unit,
                                    "factor": factor,
                                    "inverse_factor": round(1.0 / factor, 12),
                                })
                            change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": str(final_v), "action": f"unit_convert_{used_unit}_to_{target_unit}"})
                    if (qc_min is not None and final_v < float(qc_min)) or (qc_max is not None and final_v > float(qc_max)):
                        stats["qc_out_of_bounds_count"] += 1
                        change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": str(final_v), "action": "flagged_qc_out_of_bounds"})
                    stats["valid_count"] += 1
                    cleaned_rows[r_idx][h] = str(final_v)
            elif ftype == "date":
                if rep_val.lower() in MISSING_TOKENS:
                    stats["missing_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                else:
                    nd = norm_date(rep_val)
                    if nd is None:
                        stats["invalid_fault_count"] += 1
                        cleaned_rows[r_idx][h] = rep_val
                    else:
                        stats["valid_count"] += 1
                        cleaned_rows[r_idx][h] = nd
                        if nd != raw_val:
                            change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": nd, "action": "iso_date_normalized"})
            else:
                if rep_val.lower() in MISSING_TOKENS:
                    stats["missing_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                else:
                    stats["valid_count"] += 1
                    cleaned_rows[r_idx][h] = rep_val

        field_profiles[h] = stats

    out_csv_name = f"cleaned_{tbl['name']}.csv"
    out_csv_path = out_dir / out_csv_name
    out_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with out_csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=headers)
        w.writeheader()
        w.writerows(cleaned_rows)

    return {
        "source": tbl["source"],
        "cleaned_csv": out_csv_name,
        "raw_snapshot": {
            "sha256": tbl["sha256"],
            "encoding_detected": tbl["encoding_detected"],
            "had_bom": tbl["had_bom"],
            "delimiter_detected": tbl["delimiter_detected"],
        },
        "row_conservation": {
            "raw_rows": len(raw_rows),
            "duplicates_removed": len(dedup_log),
            "excluded_invalid_rows": 0,
            "cleaned_rows": len(cleaned_rows),
        },
        "deduplication_log": dedup_log,
        "unit_conversion_map": unit_conversion_map,
        "field_profiles": field_profiles,
        "change_log_count": len(change_log),
        "change_log_sample": change_log[:50],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Workorder-driven data cleaner & quality auditor for challenge-a0e888fa.")
    ap.add_argument("--input-dir", required=True, type=Path)
    ap.add_argument("--work-dir", required=False, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--rules-out", required=False, type=Path)
    ap.add_argument("--md-out", required=False, type=Path)
    args = ap.parse_args()

    case_path = args.input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    dictionary = case_data.get("data_dictionary", {}) or case_data.get("dictionary", {})
    workorder = case_data.get("cleaning_workorder", {}) or case_data.get("workorder", {})
    sentinel_rules = load_sentinel_rules(args.input_dir, case_data)

    raw_tables = load_raw_tables(args.input_dir)
    cleaned_reports = [clean_table(t, dictionary, workorder, args.out_dir, sentinel_rules=sentinel_rules) for t in raw_tables]

    all_convs = [c for rep in cleaned_reports for c in rep.get("unit_conversion_map", [])]
    applied_rules = {
        "case_id": case_data.get("case_id", ""),
        "canonical_pk_normalization": "lower().strip().replace(/[\\s_\\-]+/, '')",
        "imputation_performed": False,
        "per_field_sentinel_rules": sentinel_rules,
        "unit_conversions": all_convs,
    }
    rules_path = args.rules_out or (args.out_dir / "applied_rules.json")
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    rules_path.write_text(json.dumps(applied_rules, indent=2, ensure_ascii=False), encoding="utf-8")

    payload = {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "imputation_performed": False,
        "applied_rules_path": rules_path.name,
        "table_count": len(cleaned_reports),
        "tables": cleaned_reports,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Data Cleaning Audit (`case_id={payload['case_id']}`)", ""]
        for t in cleaned_reports:
            rc = t["row_conservation"]
            lines.append(f"## {t['source']} -> `{t['cleaned_csv']}` (raw={rc['raw_rows']}, dups_removed={rc['duplicates_removed']}, cleaned={rc['cleaned_rows']})")
            for cname, fp in t["field_profiles"].items():
                lines.append(f"- `{cname}`: valid={fp['valid_count']}, missing={fp['missing_count']}, below_lod={fp['below_lod_count']}, invalid={fp['invalid_fault_count']}, zero={fp['true_zero_count']}, converted={fp['unit_converted_count']}")
            lines.append("")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Cleaned {len(cleaned_reports)} table(s) for case_id={payload['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
