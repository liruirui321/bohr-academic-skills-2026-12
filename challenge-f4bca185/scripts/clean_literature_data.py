#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) literature data cleaner & standardizer
for challenge-f4bca185.

Reads /input (case.json, CSV/TSV/JSON/JSONL extracted records), loads numbered
rules from references/cleaning-rules.json, aligns fields, preserves raw values
and missingness, converts known units with explicit formulas, quarantines unknown
units, deduplicates only identical source/condition duplicates, flags scientific
conflicts rather than overwriting them, and emits row-level rule_id change logs.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any

RULES_PATH = Path(__file__).resolve().parent.parent / "references" / "cleaning-rules.json"
PM_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(\d+(?:\.\d+)?)\s*$")
RANGE_RE = re.compile(r"^\s*\[?\s*([+-]?\d+(?:\.\d+)?)\s*(?:[-–—~]|to|,)\s*([+-]?\d+(?:\.\d+)?)\s*\]?\s*$", re.I)
INEQ_RE = re.compile(r"^\s*([<>≤≥]=?)\s*([+-]?\d+(?:\.\d+)?)\s*$")
NUM_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*$")


def load_rules() -> dict[str, Any]:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def build_alias_lookup(field_aliases: dict[str, list[str]]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for canon, aliases in field_aliases.items():
        for al in aliases:
            lookup[al.strip().lower()] = canon
    return lookup


def parse_numeric_expression(raw: Any, missing_tokens: set[str]) -> dict[str, Any]:
    if raw is None:
        return {"is_missing": True, "kind": "missing", "numeric": None}
    s = str(raw).strip()
    if s.lower() in missing_tokens:
        return {"is_missing": True, "kind": "missing", "numeric": None}
    m_num = NUM_RE.match(s)
    if m_num:
        return {"is_missing": False, "kind": "scalar", "numeric": float(m_num.group(1)), "comparator": "="}
    m_pm = PM_RE.match(s)
    if m_pm:
        return {
            "is_missing": False,
            "kind": "plus_minus",
            "numeric": float(m_pm.group(1)),
            "uncertainty": float(m_pm.group(2)),
            "comparator": "=",
        }
    m_rng = RANGE_RE.match(s)
    if m_rng:
        lo, hi = float(m_rng.group(1)), float(m_rng.group(2))
        return {
            "is_missing": False,
            "kind": "range",
            "range_low": lo,
            "range_high": hi,
            "numeric": (lo + hi) / 2.0,
            "comparator": "range",
        }
    m_ineq = INEQ_RE.match(s)
    if m_ineq:
        return {
            "is_missing": False,
            "kind": "inequality",
            "comparator": m_ineq.group(1),
            "numeric": float(m_ineq.group(2)),
        }
    return {"is_missing": False, "kind": "non_numeric", "numeric": None}


def build_unit_index(unit_conversions: dict[str, Any]) -> dict[str, tuple[str, str, dict[str, Any]]]:
    idx: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for dim, spec in unit_conversions.items():
        canon = spec["canonical"]
        for u_key, u_rule in spec["units"].items():
            idx[u_key.lower().strip()] = (dim, canon, u_rule)
    return idx


def norm_token(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip().lower()


def load_input_rows(input_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    rows: list[dict[str, Any]] = []
    inventory: list[dict[str, Any]] = []

    for key in ("records", "extracted_records", "rows", "data"):
        if isinstance(case_data.get(key), list):
            for r in case_data[key]:
                if isinstance(r, dict):
                    rows.append({"__source_file": "case.json", **r})

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        inventory.append({"path": rel, "bytes": p.stat().st_size})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh, delimiter=delim):
                    rows.append({"__source_file": rel, **dict(row)})
        elif ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, list):
                rows.extend([{"__source_file": rel, **x} for x in obj if isinstance(x, dict)])
            elif isinstance(obj, dict):
                for key in ("records", "rows", "data"):
                    if isinstance(obj.get(key), list):
                        rows.extend([{"__source_file": rel, **x} for x in obj[key] if isinstance(x, dict)])
        elif ext == ".jsonl":
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip():
                    try:
                        obj = json.loads(ln)
                        if isinstance(obj, dict):
                            rows.append({"__source_file": rel, **obj})
                    except json.JSONDecodeError:
                        continue
    return case_data, rows, inventory


def clean_dataset(input_dir: Path, conflict_tol: float = 0.05) -> dict[str, Any]:
    rules = load_rules()
    alias_lookup = build_alias_lookup(rules["field_aliases"])
    missing_tokens = {t.lower() for t in rules["missing_tokens"]}
    unit_idx = build_unit_index(rules["unit_conversions"])

    case_data, raw_rows, inventory = load_input_rows(input_dir)
    unmapped_cols: set[str] = set()
    change_log: list[dict[str, Any]] = []
    pending_review: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    standardized_rows: list[dict[str, Any]] = []

    for r_idx, raw_r in enumerate(raw_rows, start=1):
        mapped: dict[str, Any] = {}
        extra: dict[str, Any] = {}
        for k, v in raw_r.items():
            if k == "__source_file":
                continue
            ck = alias_lookup.get(k.strip().lower())
            if ck:
                if ck not in mapped or (mapped[ck] in ("", None) and v not in ("", None)):
                    mapped[ck] = v
                if k.strip().lower() != ck:
                    # Record schema alignment rule R002
                    pass
            else:
                unmapped_cols.add(k)
                extra[k] = v

        row_id = str(mapped.get("source_row_id") or f"ROW-{r_idx:04d}")
        source_doc = str(mapped.get("source_doc") or raw_r.get("__source_file") or "unknown_source")
        page = mapped.get("page")
        table_id = str(mapped.get("table_id") or "")
        entity_raw = str(mapped.get("entity") or "")
        metric_raw = str(mapped.get("metric") or "")
        entity_canon = norm_token(entity_raw).replace(" ", "_")
        metric_canon = norm_token(metric_raw).replace(" ", "_")

        cond_parts = []
        for ck in ("temperature", "pressure", "condition"):
            if mapped.get(ck) not in (None, ""):
                cond_parts.append(f"{ck}={norm_token(mapped[ck])}")
        condition_sig = "|".join(cond_parts) if cond_parts else "unspecified_condition"

        raw_val = mapped.get("value")
        raw_unit = mapped.get("unit")
        raw_unit_str = str(raw_unit).strip() if raw_unit is not None else ""
        if "\ufffd" in json.dumps(raw_r, ensure_ascii=False):
            uncertainties.append({
                "issue_type": "encoding_artifact",
                "source_row_id": row_id,
                "description": f"Row {row_id} contains Unicode replacement character (\\ufffd).",
                "manual_review_target": f"row:{row_id}",
            })

        parsed_v = parse_numeric_expression(raw_val, missing_tokens)
        norm_val: float | None = None
        norm_unit: str | None = None
        conv_status = "missing"

        if parsed_v["is_missing"]:
            conv_status = "missing"
        elif parsed_v["kind"] == "non_numeric":
            conv_status = "non_numeric"
            pending_review.append({
                "issue_type": "non_numeric_value",
                "source_row_id": row_id,
                "raw_value": raw_val,
                "reason": "Value could not be parsed as scalar, +/-, range, or inequality.",
            })
        else:
            u_low = raw_unit_str.lower()
            if u_low in unit_idx:
                _dim, canon_u, u_rule = unit_idx[u_low]
                val_num = float(parsed_v["numeric"])
                converted = round(val_num * u_rule["scale"] + u_rule["offset"], 6)
                norm_val = converted
                norm_unit = canon_u
                conv_status = "already_canonical" if (u_rule["scale"] == 1.0 and u_rule["offset"] == 0.0 and raw_unit_str == canon_u) else "converted"
                if conv_status == "converted" or parsed_v["kind"] != "scalar":
                    change_log.append({
                        "source_row_id": row_id,
                        "field": "value_unit",
                        "rule_id": "R010" if conv_status == "converted" else "R008",
                        "before": {"value": raw_val, "unit": raw_unit_str},
                        "after": {"value": norm_val, "unit": norm_unit},
                        "formula": u_rule["formula"],
                    })
            else:
                conv_status = "unknown_unit"
                pending_review.append({
                    "issue_type": "unknown_unit",
                    "source_row_id": row_id,
                    "raw_value": raw_val,
                    "raw_unit": raw_unit_str,
                    "reason": f"Unit {raw_unit_str!r} is unrecognized or unmapped; left unconverted.",
                })
                uncertainties.append({
                    "issue_type": "unknown_unit",
                    "source_row_id": row_id,
                    "description": f"Row {row_id} has unrecognized unit {raw_unit_str!r}; normalized_value kept null.",
                    "manual_review_target": f"row:{row_id}",
                })

        standardized_rows.append({
            "source_row_id": row_id,
            "source_doc": source_doc,
            "page": page,
            "table_id": table_id,
            "entity_raw": entity_raw,
            "entity_canonical": entity_canon,
            "metric_raw": metric_raw,
            "metric_canonical": metric_canon,
            "condition_signature": condition_sig,
            "raw_value": raw_val,
            "raw_unit": raw_unit_str if raw_unit is not None else None,
            "parsed_kind": parsed_v["kind"],
            "normalized_value": norm_val,
            "normalized_unit": norm_unit,
            "conversion_status": conv_status,
            "extra_fields": extra,
        })

    # Context-safe deduplication (R020): merge ONLY exact (source_doc, entity, metric, condition_signature, normalized_value)
    dedup_seen: dict[tuple[Any, ...], str] = {}
    cleaned_records: list[dict[str, Any]] = []
    merged_duplicates: list[dict[str, Any]] = []

    for rec in standardized_rows:
        dup_key = (
            norm_token(rec["source_doc"]),
            rec["entity_canonical"],
            rec["metric_canonical"],
            rec["condition_signature"],
            rec["normalized_value"],
            rec["normalized_unit"],
            str(rec["raw_value"]),
        )
        if dup_key in dedup_seen:
            kept_id = dedup_seen[dup_key]
            merged_duplicates.append({
                "dropped_source_row_id": rec["source_row_id"],
                "kept_source_row_id": kept_id,
                "rule_id": "R020",
                "condition_signature": rec["condition_signature"],
                "source_doc": rec["source_doc"],
                "reason": "Identical source_doc, entity, metric, condition_signature, and value (duplicate extraction).",
            })
            change_log.append({
                "source_row_id": rec["source_row_id"],
                "field": "record_merge",
                "rule_id": "R020",
                "before": rec["source_row_id"],
                "after": kept_id,
                "formula": "exact_context_and_source_duplicate_merge",
            })
        else:
            dedup_seen[dup_key] = rec["source_row_id"]
            cleaned_records.append(rec)

    # Scientific conflict detection (R021): same (entity_canonical, metric_canonical, condition_signature), different numeric values
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for rec in cleaned_records:
        if rec["normalized_value"] is not None:
            gk = (rec["entity_canonical"], rec["metric_canonical"], rec["condition_signature"])
            groups.setdefault(gk, []).append(rec)

    conflict_count = 0
    for gk, grp in groups.items():
        if len(grp) < 2:
            continue
        vals = [float(x["normalized_value"]) for x in grp]
        v_min, v_max = min(vals), max(vals)
        denom = max(abs(v_max), abs(v_min), 1e-12)
        if (v_max - v_min) / denom > conflict_tol:
            conflict_count += 1
            row_ids = [x["source_row_id"] for x in grp]
            pending_review.append({
                "issue_type": "scientific_conflict",
                "row_ids": row_ids,
                "entity_canonical": gk[0],
                "metric_canonical": gk[1],
                "condition_signature": gk[2],
                "values": vals,
                "reason": "Conflicting values under identical condition_signature; preserved separately for scientific adjudication.",
            })
            uncertainties.append({
                "issue_type": "scientific_conflict",
                "description": f"Scientific conflict across rows {row_ids} for {gk}: values={vals} {grp[0]['normalized_unit']}.",
                "manual_review_target": ",".join(row_ids),
            })

    summary_stats = {
        "input_row_count": len(standardized_rows),
        "output_row_count": len(cleaned_records),
        "merged_duplicate_count": len(merged_duplicates),
        "unknown_unit_count": sum(1 for r in cleaned_records if r["conversion_status"] == "unknown_unit"),
        "missing_value_count": sum(1 for r in cleaned_records if r["conversion_status"] == "missing"),
        "scientific_conflict_count": conflict_count,
    }

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "files_inventory": inventory,
        "summary_stats": summary_stats,
        "cleaned_records": cleaned_records,
        "merged_duplicates": merged_duplicates,
        "change_log": change_log,
        "pending_review": pending_review,
        "unmapped_columns": sorted(unmapped_cols),
        "uncertainties": uncertainties,
    }


def write_csv(records: list[dict[str, Any]], csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "source_row_id",
        "source_doc",
        "page",
        "table_id",
        "entity_canonical",
        "metric_canonical",
        "condition_signature",
        "raw_value",
        "raw_unit",
        "normalized_value",
        "normalized_unit",
        "conversion_status",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in records:
            writer.writerow({k: r.get(k) for k in fields})


def render_markdown(bundle: dict[str, Any]) -> str:
    s = bundle["summary_stats"]
    lines = [
        f"# Literature Data Cleaning Report (`{bundle['case_id']}`)",
        "",
        f"- Input rows: **{s['input_row_count']}** | Output rows: **{s['output_row_count']}** | Merged exact duplicates: **{s['merged_duplicate_count']}**",
        f"- Unknown units quarantined: **{s['unknown_unit_count']}** | Missing preserved: **{s['missing_value_count']}** | Scientific conflicts: **{s['scientific_conflict_count']}**",
        f"- Unmapped columns: `{bundle['unmapped_columns']}`",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean and standardize extracted literature tables with provenance.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-csv", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--conflict-tol", type=float, default=0.05)
    args = parser.parse_args()

    bundle = clean_dataset(Path(args.input_dir), conflict_tol=args.conflict_tol)
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(bundle["cleaned_records"], Path(args.out_csv))
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(bundle), encoding="utf-8")
    print(json.dumps({"case_id": bundle["case_id"], "summary_stats": bundle["summary_stats"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
