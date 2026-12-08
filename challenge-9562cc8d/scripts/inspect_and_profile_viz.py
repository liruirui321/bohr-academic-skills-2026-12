#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) dataset & SQLite profiler for challenge-9562cc8d
(Scientific Data Visualization).

Inventories /input (case.json, task.md, CSV/TSV/JSON/SQLite databases, data dictionaries),
computes exact verifiable summary statistics (overall & grouped), detects missing/sentinel
values, duplicates, outliers (IQR), zero-variance columns, and cardinality limits, and emits
chart-selection recommendations and rejection rationales to viz_profile.json + viz_profile.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sqlite3
import statistics
from pathlib import Path
from typing import Any

SENTINELS = {"", "na", "n/a", "nan", "null", "none", "nd", "n.d.", "<lod", "-999", "-999.0", "-9999", "-9999.0", "missing", "--"}
NUMERIC_SENTINELS = {-999.0, -9999.0}
T_CRIT_95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 14: 2.145, 19: 2.093, 29: 2.045}


def _norm_num_text(val: Any) -> str:
    return str(val).replace("\ufeff", "").replace("\u2212", "-").replace("\u2013", "-").strip()


def try_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if is_missing(val):
        return None
    s = _norm_num_text(val)
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if (s.count(",") > 1 or re.match(r"^[+-]?[1-9]\d{0,2},\d{3}$", s)) else s.replace(",", ".")
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def is_missing(val: Any) -> bool:
    if val is None:
        return True
    s = _norm_num_text(val).lower()
    if s in SENTINELS:
        return True
    try:
        if float(s) in NUMERIC_SENTINELS:
            return True
    except ValueError:
        pass
    return False


def quantile_sorted(vals: list[float], p: float) -> float:
    n = len(vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return vals[0]
    pos = (n - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return vals[lo]
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def summarize_numeric(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0}
    svals = sorted(vals)
    mean_v = statistics.fmean(svals)
    sd_v = statistics.stdev(svals) if n >= 2 else 0.0
    sem_v = sd_v / math.sqrt(n) if n >= 1 else 0.0
    df = max(1, n - 1)
    t_crit = 1.96 if df >= 30 else T_CRIT_95.get(df, min((v for k, v in T_CRIT_95.items() if k >= df), default=2.045))
    ci95_half = t_crit * sem_v if n >= 2 else 0.0
    q1 = quantile_sorted(svals, 0.25)
    med = quantile_sorted(svals, 0.50)
    q3 = quantile_sorted(svals, 0.75)
    iqr = q3 - q1
    lo_fence = q1 - 1.5 * iqr
    hi_fence = q3 + 1.5 * iqr
    outliers = [x for x in svals if x < lo_fence or x > hi_fence]
    return {
        "n": n,
        "mean": round(mean_v, 6),
        "sd": round(sd_v, 6),
        "sem": round(sem_v, 6),
        "ci95_half": round(ci95_half, 6),
        "ci95_low": round(mean_v - ci95_half, 6),
        "ci95_high": round(mean_v + ci95_half, 6),
        "median": round(med, 6),
        "q1": round(q1, 6),
        "q3": round(q3, 6),
        "iqr": round(iqr, 6),
        "min": round(svals[0], 6),
        "max": round(svals[-1], 6),
        "iqr_outlier_count": len(outliers),
        "non_positive_count": sum(1 for x in svals if x <= 0.0),
    }


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, Any]], str]:
    raw = path.read_bytes()
    encoding = "utf-8-sig"
    text = ""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            encoding = enc
            break
        except UnicodeDecodeError:
            continue
    lines = [ln for ln in text.splitlines() if ln.strip()]
    hdr_line = lines[0] if lines else ""
    delim = "\t" if path.suffix.lower() == ".tsv" else max((",", "\t", ";"), key=lambda d: hdr_line.count(d)) if any(d in hdr_line for d in (",", "\t", ";")) else ","
    reader = csv.DictReader(lines, delimiter=delim)
    headers = [str(h).replace("\ufeff", "").strip() for h in (reader.fieldnames or [])]
    rows = [{str(k).replace("\ufeff", "").strip(): v for k, v in r.items() if k is not None} for r in reader]
    return headers, rows, encoding


def load_tables_from_input(input_dir: Path) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            headers, rows, enc = read_csv_rows(p)
            tables.append({"source": rel, "table_name": p.stem, "kind": suf.lstrip("."), "encoding": enc, "headers": headers, "rows": rows})
        elif suf in (".db", ".sqlite", ".sqlite3"):
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                cur = conn.cursor()
                tbl_names = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                for tname in tbl_names:
                    cur.execute(f'SELECT * FROM "{tname}"')
                    headers = [d[0] for d in cur.description or []]
                    rows = [dict(zip(headers, rec)) for rec in cur.fetchall()]
                    tables.append({"source": f"{rel}::{tname}", "table_name": tname, "kind": "sqlite", "encoding": "utf-8", "headers": headers, "rows": rows})
            finally:
                conn.close()
        elif suf == ".json" and rel != "case.json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                headers = list(obj[0].keys())
                tables.append({"source": rel, "table_name": p.stem, "kind": "json", "encoding": "utf-8", "headers": headers, "rows": obj})
    return tables


def profile_table(tbl: dict[str, Any], dictionary: dict[str, Any] | None = None) -> dict[str, Any]:
    headers: list[str] = tbl["headers"]
    rows: list[dict[str, Any]] = tbl["rows"]
    row_sigs = [tuple((h, str(r.get(h, "")).strip()) for h in headers) for r in rows]
    dup_count = len(row_sigs) - len(set(row_sigs))
    dict_map = dictionary if isinstance(dictionary, dict) else {}

    col_profiles: dict[str, Any] = {}
    numeric_cols: list[str] = []
    cat_cols: list[str] = []
    date_cols: list[str] = []

    for h in headers:
        raw_vals = [r.get(h) for r in rows]
        miss_count = sum(1 for v in raw_vals if is_missing(v))
        non_miss = [v for v in raw_vals if not is_missing(v)]
        num_vals = [x for v in non_miss if (x := try_float(v)) is not None]
        fspec = dict_map.get(h, {}) if isinstance(dict_map.get(h), dict) else {}
        unit_val = str(fspec.get("unit") or fspec.get("target_unit") or "").strip()
        is_num = len(non_miss) > 0 and len(num_vals) >= 0.8 * len(non_miss)
        is_date = not is_num and len(non_miss) > 0 and sum(
            1 for v in non_miss if re.match(r"^\d{4}[-/]\d{1,2}([-/]\d{1,2})?", str(v).strip())
        ) >= 0.8 * len(non_miss)

        if not non_miss:
            col_profiles[h] = {
                "inferred_type": "empty_or_all_missing",
                "non_missing_count": 0,
                "missing_count": miss_count,
                "unit": unit_val,
            }
        elif is_num:
            numeric_cols.append(h)
            stats = summarize_numeric(num_vals)
            col_profiles[h] = {
                "inferred_type": "numeric",
                "non_missing_count": len(non_miss),
                "missing_count": miss_count,
                "unit": unit_val,
                "missing_unit": (h in dict_map and unit_val.lower() in ("", "unknown", "unspecified", "none")),
                "zero_variance": stats.get("sd", 0.0) == 0.0 and len(num_vals) > 0,
                "stats": stats,
            }
        elif is_date:
            date_cols.append(h)
            col_profiles[h] = {
                "inferred_type": "datetime_or_ordered",
                "non_missing_count": len(non_miss),
                "missing_count": miss_count,
                "unique_count": len(set(str(v).strip() for v in non_miss)),
            }
        else:
            cat_cols.append(h)
            counts: dict[str, int] = {}
            for v in non_miss:
                k = str(v).strip()
                counts[k] = counts.get(k, 0) + 1
            col_profiles[h] = {
                "inferred_type": "categorical",
                "non_missing_count": len(non_miss),
                "missing_count": miss_count,
                "unique_count": len(counts),
                "high_cardinality_gt10": len(counts) > 10,
                "top_counts": sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12],
            }

    grouped_stats: dict[str, Any] = {}
    for gcol in cat_cols:
        if 2 <= col_profiles[gcol]["unique_count"] <= 50:
            for ncol in numeric_cols[:6]:
                by_grp: dict[str, list[float]] = {}
                for r in rows:
                    gv = r.get(gcol)
                    nv = try_float(r.get(ncol))
                    if not is_missing(gv) and nv is not None:
                        by_grp.setdefault(str(gv).strip(), []).append(nv)
                if by_grp:
                    grouped_stats[f"{ncol}__by__{gcol}"] = {g: summarize_numeric(vs) for g, vs in sorted(by_grp.items())}

    recommendations: list[dict[str, Any]] = []
    if date_cols and numeric_cols:
        recommendations.append({
            "goal": "temporal_trend",
            "recommended_chart": "line_with_markers_and_ci_ribbon",
            "error_bar_type": "95% CI",
            "palette": "npg_nature_clean",
            "rejected": ["pie_chart", "unordered_grouped_bar"],
            "reason": "Ordered temporal axis detected; lines preserve continuity and slope.",
        })
    if cat_cols and numeric_cols:
        hi_card = any(col_profiles[c].get("high_cardinality_gt10") for c in cat_cols)
        small_n = any(
            g["n"] < 15
            for k, grp_map in grouped_stats.items()
            for g in grp_map.values()
        )
        recommendations.append({
            "goal": "group_comparison",
            "recommended_chart": (
                "horizontal_dot_or_lollipop_with_direct_labels"
                if hi_card
                else ("bar_or_dot_with_jittered_points_and_sd" if small_n else "boxplot_or_violin_with_points")
            ),
            "error_bar_type": "SD" if small_n else "IQR",
            "sample_size_n_required": True,
            "palette": "okabe_ito_cvd_safe",
            "rejected": ["naked_bar_without_points", "pie_chart", "3d_bar", "crowded_rotated_bar"],
            "reason": "Displays summary estimate, explicit dispersion, sample size n, and underlying points without label overlap.",
        })
    if len(numeric_cols) >= 2:
        recommendations.append({
            "goal": "bivariate_relationship",
            "recommended_chart": "scatter_with_fit_and_95ci_band",
            "error_bar_type": "95% CI",
            "palette": "npg_nature_clean",
            "rejected": ["binned_arbitrary_bars"],
            "reason": "Preserves raw paired observations, spread, and non-linearities.",
        })

    return {
        "source": tbl["source"],
        "table_name": tbl["table_name"],
        "kind": tbl["kind"],
        "encoding": tbl["encoding"],
        "row_count": len(rows),
        "column_count": len(headers),
        "exact_duplicate_rows": dup_count,
        "columns": col_profiles,
        "grouped_stats": grouped_stats,
        "chart_recommendations": recommendations,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Profile input datasets and SQLite DBs for challenge-9562cc8d.")
    ap.add_argument("--input-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--md-out", required=False, type=Path)
    args = ap.parse_args()

    case_path = args.input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    dictionary = case_data.get("data_dictionary") or case_data.get("dictionary") or {}
    if not dictionary and (args.input_dir / "data_dictionary.json").exists():
        try:
            dictionary = json.loads((args.input_dir / "data_dictionary.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            dictionary = {}
    tables = load_tables_from_input(args.input_dir)
    profiled = [profile_table(t, dictionary) for t in tables]

    uncertainties: list[dict[str, Any]] = []
    axis_units: dict[str, str] = {}
    if not profiled:
        uncertainties.append({"issue_type": "empty_dataset", "description": "No tabular datasets found in input directory."})
    for t in profiled:
        if t["row_count"] == 0:
            uncertainties.append({"issue_type": "empty_dataset", "source": t["source"], "description": f"{t['source']} has 0 data rows."})
        for col, cp in t["columns"].items():
            if cp.get("unit"):
                axis_units[col] = cp["unit"]
            if cp.get("inferred_type") == "empty_or_all_missing":
                uncertainties.append({"issue_type": "all_missing_column", "source": t["source"], "column": col, "description": f"Column '{col}' has 0 non-missing values."})
            elif cp.get("missing_unit"):
                uncertainties.append({"issue_type": "missing_axis_unit", "source": t["source"], "column": col, "description": f"Numeric column '{col}' is missing physical unit in data_dictionary."})
            elif cp.get("zero_variance"):
                uncertainties.append({"issue_type": "zero_variance_column", "source": t["source"], "column": col, "description": f"Numeric column '{col}' has zero variance (sd=0)."})
        for gkey, grp_map in t["grouped_stats"].items():
            low_n = [g for g, st in grp_map.items() if st.get("n", 0) < 2]
            if low_n:
                uncertainties.append({"issue_type": "insufficient_sample_size", "source": t["source"], "group_key": gkey, "groups": low_n, "description": f"Group(s) {low_n} in {gkey} have n < 2; dispersion/CI cannot be estimated reliably."})

    payload = {
        "case_id": case_data.get("case_id", ""),
        "status": "partial" if uncertainties else "success",
        "output_contract": case_data.get("output_contract", {}),
        "axis_units": axis_units,
        "table_count": len(profiled),
        "tables": profiled,
        "uncertainties": uncertainties,
        "input_files": sorted(
            p.relative_to(args.input_dir).as_posix()
            for p in args.input_dir.rglob("*")
            if p.is_file()
        ),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Visualization Profile (`case_id={payload['case_id']}`)", ""]
        for t in profiled:
            lines.append(f"## {t['source']} (rows={t['row_count']}, cols={t['column_count']}, exact_dups={t['exact_duplicate_rows']})")
            for cname, cp in t["columns"].items():
                lines.append(f"- `{cname}` ({cp['inferred_type']}): missing={cp['missing_count']}")
            lines.append("")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Profiled {len(profiled)} table(s) for case_id={payload['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
