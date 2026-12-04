#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) dataset, data-dictionary & SQLite profiler
for challenge-9562cc8d (Scientific Data Visualization, V2).

Features:
- Auto-discovers input_dir (/input, /app/input, ./input, cwd), case.json, and out_dir
- Tolerates missing case.json and varied filenames/encodings/delimiters without traceback
- Extracts column units & semantics from data dictionaries (.md, .txt, .json, .csv)
- Profiles CSV/TSV/JSON and multi-table SQLite DBs (with FK/join-key discovery)
- Detects skewness, IQR outliers, zero-variance, small-n, and log-scale candidates
- Emits plot_ready_specs (89/183 mm figsize, Okabe-Ito/NPG hexes, axis labels, caption template)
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

SENTINELS = {
    "", "na", "n/a", "nan", "null", "none", "nd", "n.d.", "<lod",
    "-999", "-999.0", "-9999", "-9999.0", "missing", "inf", "-inf",
}
NUMERIC_SENTINELS = {-999.0, -9999.0}

PALETTE_SPECS = {
    "okabe_ito_cvd_safe": {
        "series": ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000"],
        "control_muted": "#64748B",
        "tick_and_axis": "#1E293B",
    },
    "npg_nature_clean": {
        "series": ["#3C5488", "#E64B35", "#00A087", "#4DBBD5", "#F39B7F", "#8491B4", "#91D1C2"],
        "control_muted": "#94A3B8",
        "tick_and_axis": "#1E293B",
    },
}

UNIT_SUFFIX_MAP = {
    "mpa": "MPa",
    "gpa": "GPa",
    "kpa": "kPa",
    "pa": "Pa",
    "kg": "kg",
    "mg": "mg",
    "ug": "ug",
    "g": "g",
    "cm": "cm",
    "mm": "mm",
    "um": "um",
    "nm": "nm",
    "km": "km",
    "ms": "ms",
    "sec": "s",
    "min": "min",
    "hr": "h",
    "day": "days",
    "days": "days",
    "pct": "%",
    "percent": "%",
    "degc": "degC",
    "celsius": "degC",
    "kelvin": "K",
}


def _iter_input_files(input_dir: Path) -> list[Path]:
    """Enumerate files under input_dir without unbounded rglob on Path.cwd()."""
    if not input_dir.exists() or not input_dir.is_dir():
        return []
    skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv", "work", "output", "skills"}
    if input_dir.resolve() == Path.cwd().resolve():
        return sorted(p for p in input_dir.iterdir() if p.is_file() and not p.name.startswith("."))
    out: list[Path] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(input_dir).parts
        if any(part.startswith(".") or part in skip_dirs for part in rel_parts):
            continue
        out.append(p)
    return out


def discover_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    if case_json is not None and case_json.exists():
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            try:
                if any(cand.iterdir()):
                    return cand
            except OSError:
                continue
    cwd = Path.cwd()
    if (cwd / "case.json").exists() or (cwd / "task.md").exists():
        return cwd
    return cwd


def discover_case_json(explicit: Path | None, input_dir: Path) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (
        input_dir / "case.json",
        Path("/input/case.json"),
        Path("/app/input/case.json"),
        Path("./input/case.json"),
        Path("./case.json"),
    ):
        if cand.exists() and cand.is_file():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    return Path("/app/output") if Path("/app").exists() else Path("./output")


def default_profile_out(out_dir: Path) -> Path:
    if Path("/app").exists():
        return Path("/app/work/viz_profile.json")
    return out_dir.parent / "work" / "viz_profile.json"


def safe_read_text(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def is_missing(val: Any) -> bool:
    if val is None or isinstance(val, (bytes, bytearray)):
        return val is None
    s = str(val).strip().lower()
    if s in SENTINELS:
        return True
    try:
        if float(s) in NUMERIC_SENTINELS:
            return True
    except ValueError:
        pass
    return False


def try_float(val: Any) -> float | None:
    if val is None or isinstance(val, (bool, bytes, bytearray)):
        return None
    if is_missing(val):
        return None
    try:
        x = float(str(val).strip())
        return x if math.isfinite(x) else None
    except ValueError:
        return None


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


def compute_skewness(vals: list[float], mean_v: float, sd_v: float) -> float | None:
    n = len(vals)
    if n < 3 or sd_v <= 0.0:
        return None
    m3 = sum(((x - mean_v) / sd_v) ** 3 for x in vals) / n
    adj = math.sqrt(n * (n - 1)) / (n - 2)
    return round(adj * m3, 4)


def summarize_numeric(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0}
    svals = sorted(vals)
    mean_v = statistics.fmean(svals)
    sd_v = statistics.stdev(svals) if n >= 2 else 0.0
    sem_v = sd_v / math.sqrt(n) if n >= 1 else 0.0
    t_crit = 1.96 if n >= 30 else 2.262 if n >= 10 else 2.776 if n >= 5 else 4.303
    ci95_half = t_crit * sem_v if n >= 2 else 0.0
    q1 = quantile_sorted(svals, 0.25)
    med = quantile_sorted(svals, 0.50)
    q3 = quantile_sorted(svals, 0.75)
    iqr = q3 - q1
    lo_fence = q1 - 1.5 * iqr
    hi_fence = q3 + 1.5 * iqr
    outliers = [x for x in svals if x < lo_fence or x > hi_fence]
    skew = compute_skewness(svals, mean_v, sd_v)
    min_v = svals[0]
    max_v = svals[-1]
    ratio = round(max_v / min_v, 3) if min_v > 0.0 else None
    log_cand = bool(min_v > 0.0 and ratio is not None and ratio > 50.0)
    skewed = bool(skew is not None and abs(skew) > 1.0)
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
        "min": round(min_v, 6),
        "max": round(max_v, 6),
        "skewness": skew,
        "skewed_abs_gt_1": skewed,
        "max_min_ratio": ratio,
        "log_scale_candidate": log_cand,
        "iqr_outlier_count": len(outliers),
        "non_positive_count": sum(1 for x in svals if x <= 0.0),
    }


def extract_unit_from_name_or_text(col: str, text: str = "") -> str:
    m = re.search(r"[\(\[（【]([^()\[\]（）【】]{1,24})[\)\]）】]\s*$", col.strip())
    if m:
        return m.group(1).strip()
    if text:
        m2 = re.search(r"(?:unit|units|单位)\s*[:=：]\s*([A-Za-z0-9%°/\-\^\.\u4e00-\u9fff]+)", text, re.I)
        if m2:
            return m2.group(1).strip()
        m3 = re.search(r"[\(\[（【]([A-Za-z0-9%°/\-\^\.]{1,20})[\)\]）】]", text)
        if m3:
            cand = m3.group(1).strip()
            if not cand.isdigit():
                return cand
    tokens = re.split(r"[_\s\-]+", col.strip().lower())
    for tok in reversed(tokens):
        if tok in UNIT_SUFFIX_MAP:
            return UNIT_SUFFIX_MAP[tok]
    return ""


def parse_dictionary_sources(input_dir: Path, case_data: dict[str, Any]) -> dict[str, dict[str, str]]:
    semantics: dict[str, dict[str, str]] = {}

    def record(col: str, unit: str = "", desc: str = "", source: str = "") -> None:
        key = col.strip().strip("`\"'")
        if not key or len(key) > 80:
            return
        cur = semantics.setdefault(key, {"unit": "", "description": "", "source": source})
        if unit and not cur["unit"]:
            cur["unit"] = unit.strip()
        if desc and not cur["description"]:
            cur["description"] = desc.strip()
        if source and not cur["source"]:
            cur["source"] = source

    # From case.json metadata/columns/data_dictionary if present
    for dict_key in ("data_dictionary", "columns", "schema", "field_definitions"):
        block = case_data.get(dict_key)
        if isinstance(block, dict):
            for k, v in block.items():
                if isinstance(v, dict):
                    record(
                        str(k),
                        str(v.get("unit") or v.get("units") or ""),
                        str(v.get("description") or v.get("meaning") or v.get("label") or ""),
                        "case.json",
                    )
                elif isinstance(v, str):
                    record(str(k), extract_unit_from_name_or_text(str(k), v), v, "case.json")

    if not input_dir.exists():
        return semantics

    for p in _iter_input_files(input_dir):
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        name_l = p.name.lower()

        if suf in (".md", ".txt"):
            text, _ = safe_read_text(p)
            for line in text.splitlines():
                s = line.strip()
                if not s:
                    continue
                # Markdown table row: | col | desc | unit |
                if s.startswith("|") and s.count("|") >= 2:
                    cells = [c.strip().strip("`") for c in s.strip("|").split("|")]
                    if cells and cells[0] and not set(cells[0]) <= set("-: ") and cells[0].lower() not in ("column", "field", "variable", "字段", "列名"):
                        col_name = cells[0]
                        rest = " ".join(cells[1:])
                        unit = cells[2] if len(cells) >= 3 and len(cells[2]) <= 24 else extract_unit_from_name_or_text(col_name, rest)
                        record(col_name, unit, rest, rel)
                    continue
                # Bullet or key: description
                m = re.match(r"^(?:[-*+]\s*)?[`'\"]?([A-Za-z0-9_\u4e00-\u9fff\-\.\(\)\[\]/]{1,50})[`'\"]?\s*(?::|：|-|—)\s+(.+)$", s)
                if m:
                    col_name, desc = m.group(1), m.group(2)
                    if col_name.lower() not in ("http", "https", "note", "step", "example"):
                        record(col_name, extract_unit_from_name_or_text(col_name, desc), desc, rel)

        elif suf == ".json" and p.name != "case.json":
            text, _ = safe_read_text(p)
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and not any(isinstance(obj.get(k), list) for k in ("data", "records", "rows")):
                for k, v in obj.items():
                    if isinstance(v, dict) and any(x in v for x in ("unit", "units", "description", "meaning", "type")):
                        record(
                            str(k),
                            str(v.get("unit") or v.get("units") or ""),
                            str(v.get("description") or v.get("meaning") or ""),
                            rel,
                        )
                    elif isinstance(v, str):
                        record(str(k), extract_unit_from_name_or_text(str(k), v), v, rel)

        elif suf in (".csv", ".tsv") and any(tok in name_l for tok in ("dict", "schema", "meta", "codebook", "glossary")):
            headers, rows, _ = read_csv_rows(p)
            hmap = {h.lower(): h for h in headers}
            col_k = next((hmap[k] for k in ("column", "field", "variable", "name", "col", "字段") if k in hmap), headers[0] if headers else None)
            unit_k = next((hmap[k] for k in ("unit", "units", "单位") if k in hmap), None)
            desc_k = next((hmap[k] for k in ("description", "meaning", "label", "definition", "说明", "含义") if k in hmap), None)
            if col_k:
                for r in rows:
                    cname = str(r.get(col_k) or "").strip()
                    if cname:
                        desc = str(r.get(desc_k) or "") if desc_k else ""
                        unit = str(r.get(unit_k) or "").strip() if unit_k else extract_unit_from_name_or_text(cname, desc)
                        record(cname, unit, desc, rel)

    return semantics


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, Any]], str]:
    text, encoding = safe_read_text(path)
    lines = text.splitlines()
    if not lines:
        return [], [], encoding
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    if path.suffix.lower() == ".csv":
        sample = "\n".join(lines[:10])
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            delim = dialect.delimiter
        except csv.Error:
            delim = ","
    reader = csv.DictReader(lines, delimiter=delim)
    headers = [str(h) for h in (reader.fieldnames or []) if h is not None]
    rows = [dict(r) for r in reader]
    return headers, rows, encoding


def load_tables_from_input(input_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tables: list[dict[str, Any]] = []
    sqlite_relationships: list[dict[str, Any]] = []
    if not input_dir.exists():
        return tables, sqlite_relationships

    for p in _iter_input_files(input_dir):
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            try:
                headers, rows, enc = read_csv_rows(p)
            except Exception:
                continue
            tables.append({
                "source": rel,
                "table_name": p.stem,
                "kind": suf.lstrip("."),
                "encoding": enc,
                "headers": headers,
                "rows": rows,
            })
        elif suf in (".db", ".sqlite", ".sqlite3"):
            conn = None
            try:
                conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            except sqlite3.Error:
                try:
                    conn = sqlite3.connect(str(p))
                except sqlite3.Error:
                    conn = None
            if conn is None:
                continue
            try:
                cur = conn.cursor()
                tbl_names = [
                    r[0]
                    for r in cur.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                    ).fetchall()
                ]
                table_cols: dict[str, set[str]] = {}
                for tname in tbl_names:
                    safe_t = tname.replace('"', '""')
                    cur.execute(f'SELECT * FROM "{safe_t}"')
                    headers = [d[0] for d in (cur.description or [])]
                    rows = []
                    for rec in cur.fetchall():
                        clean_rec = [
                            f"<blob:{len(v)}B>" if isinstance(v, (bytes, bytearray)) else v
                            for v in rec
                        ]
                        rows.append(dict(zip(headers, clean_rec)))
                    table_cols[tname] = set(headers)
                    fks = cur.execute(f'PRAGMA foreign_key_list("{safe_t}")').fetchall()
                    for fk in fks:
                        sqlite_relationships.append({
                            "db": rel,
                            "from_table": tname,
                            "from_col": fk[3],
                            "to_table": fk[2],
                            "to_col": fk[4],
                            "kind": "foreign_key",
                        })
                    tables.append({
                        "source": f"{rel}::{tname}",
                        "table_name": tname,
                        "kind": "sqlite",
                        "encoding": "utf-8",
                        "headers": headers,
                        "rows": rows,
                    })
                # Shared join-key heuristic across multi-table SQLite DBs
                tlist = sorted(table_cols.keys())
                for i in range(len(tlist)):
                    for j in range(i + 1, len(tlist)):
                        shared = sorted(table_cols[tlist[i]] & table_cols[tlist[j]])
                        if shared:
                            sqlite_relationships.append({
                                "db": rel,
                                "table_a": tlist[i],
                                "table_b": tlist[j],
                                "shared_columns": shared,
                                "kind": "shared_column_name",
                            })
            except sqlite3.Error:
                pass
            finally:
                conn.close()
        elif suf == ".json" and p.name != "case.json":
            text, enc = safe_read_text(p)
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                continue
            rows_list: list[dict[str, Any]] | None = None
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                rows_list = obj
            elif isinstance(obj, dict):
                for key in ("data", "records", "rows", "items"):
                    cand = obj.get(key)
                    if isinstance(cand, list) and cand and isinstance(cand[0], dict):
                        rows_list = cand
                        break
            if rows_list:
                headers = list(rows_list[0].keys())
                tables.append({
                    "source": rel,
                    "table_name": p.stem,
                    "kind": "json",
                    "encoding": enc,
                    "headers": headers,
                    "rows": rows_list,
                })
    return tables, sqlite_relationships


def format_pretty_col(col: str, unit: str) -> str:
    pretty = re.sub(r"[\(\[（【][^()\[\]（）【】]+[\)\]）】]\s*$", "", col).strip()
    pretty = pretty.replace("_", " ").strip()
    if unit:
        return f"{pretty} ({unit})"
    return f"{pretty} [unit unspecified]"


def build_plot_ready_specs(
    tbl: dict[str, Any],
    col_profiles: dict[str, Any],
    grouped_stats: dict[str, Any],
    numeric_cols: list[str],
    cat_cols: list[str],
    date_cols: list[str],
    recommendations: list[dict[str, Any]],
) -> dict[str, Any]:
    max_cats = max((col_profiles[c].get("unique_count", 0) for c in cat_cols), default=0)
    use_double = max_cats > 6 or len(numeric_cols) >= 4 or len(recommendations) >= 2
    width_mm, height_mm = (183, 110) if use_double else (89, 68)
    figsize_in = [round(width_mm / 25.4, 2), round(height_mm / 25.4, 2)]

    axis_labels_with_units: dict[str, str] = {}
    log_candidates: list[str] = []
    skewed_cols: list[str] = []
    for cname, cp in col_profiles.items():
        unit = cp.get("unit", "")
        lbl = format_pretty_col(cname, unit)
        if cp.get("inferred_type") == "numeric":
            st = cp.get("stats", {})
            if st.get("log_scale_candidate"):
                log_candidates.append(cname)
                lbl = f"{lbl} [log10 candidate: max/min={st.get('max_min_ratio')}]"
            if st.get("skewed_abs_gt_1"):
                skewed_cols.append(cname)
        axis_labels_with_units[cname] = lbl

    any_skewed = bool(skewed_cols) or any(
        g.get("skewed_abs_gt_1") or g.get("iqr_outlier_count", 0) > 0
        for gmap in grouped_stats.values()
        for g in gmap.values()
    )
    err_rec = (
        "non-parametric (median + IQR; box/violin + points)"
        if any_skewed
        else "parametric (mean +/- SD or 95% CI; show replicate points if n < 15)"
    )

    primary_y = numeric_cols[0] if numeric_cols else "value"
    primary_x = date_cols[0] if date_cols else (cat_cols[0] if cat_cols else (numeric_cols[1] if len(numeric_cols) > 1 else "index"))
    y_label = axis_labels_with_units.get(primary_y, primary_y)
    summary_mode = "median and IQR" if any_skewed else "mean +/- SD"
    caption_template = (
        f"{y_label} across {primary_x} from {tbl['source']} "
        f"(N={len(tbl['rows'])} total rows; error bars/intervals denote {summary_mode}; "
        f"colorblind-safe palette)."
    )

    return {
        "recommended_column_layout": "double_column" if use_double else "single_column",
        "recommended_figsize_mm": [width_mm, height_mm],
        "recommended_figsize_in": figsize_in,
        "recommended_palette": "okabe_ito_cvd_safe",
        "palette_hexes": PALETTE_SPECS,
        "axis_labels_with_units": axis_labels_with_units,
        "log_scale_candidates": log_candidates,
        "skewed_columns": skewed_cols,
        "error_bar_recommendation": err_rec,
        "caption_template": caption_template,
    }


def profile_table(tbl: dict[str, Any], semantics: dict[str, dict[str, str]]) -> dict[str, Any]:
    headers: list[str] = tbl["headers"]
    rows: list[dict[str, Any]] = tbl["rows"]
    row_sigs = [tuple((h, str(r.get(h, "")).strip()) for h in headers) for r in rows]
    dup_count = len(row_sigs) - len(set(row_sigs))

    col_profiles: dict[str, Any] = {}
    numeric_cols: list[str] = []
    cat_cols: list[str] = []
    date_cols: list[str] = []

    for h in headers:
        raw_vals = [r.get(h) for r in rows]
        miss_count = sum(1 for v in raw_vals if is_missing(v))
        non_miss = [v for v in raw_vals if not is_missing(v)]
        num_vals = [x for v in non_miss if (x := try_float(v)) is not None]
        is_num = len(non_miss) > 0 and len(num_vals) >= 0.8 * len(non_miss)
        is_date = not is_num and len(non_miss) > 0 and sum(
            1 for v in non_miss if re.match(r"^\d{4}[-/]\d{1,2}([-/]\d{1,2})?", str(v).strip())
        ) >= 0.8 * len(non_miss)

        sem_info = semantics.get(h) or semantics.get(h.lower()) or {}
        unit = sem_info.get("unit") or extract_unit_from_name_or_text(h)
        desc = sem_info.get("description", "")

        if is_num:
            numeric_cols.append(h)
            stats = summarize_numeric(num_vals)
            col_profiles[h] = {
                "inferred_type": "numeric",
                "unit": unit,
                "description": desc,
                "non_missing_count": len(non_miss),
                "missing_count": miss_count,
                "zero_variance": stats.get("sd", 0.0) == 0.0 and len(num_vals) > 0,
                "stats": stats,
            }
        elif is_date:
            date_cols.append(h)
            col_profiles[h] = {
                "inferred_type": "datetime_or_ordered",
                "unit": unit,
                "description": desc,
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
                "unit": unit,
                "description": desc,
                "non_missing_count": len(non_miss),
                "missing_count": miss_count,
                "unique_count": len(counts),
                "high_cardinality_gt10": len(counts) > 10,
                "top_counts": sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12],
            }

    grouped_stats: dict[str, Any] = {}
    for gcol in cat_cols:
        uc = col_profiles[gcol]["unique_count"]
        if 2 <= uc <= 12:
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
            "rejected": ["pie_chart", "unordered_grouped_bar"],
            "reason": "Ordered temporal axis detected; lines preserve continuity and slope.",
        })
    if cat_cols and numeric_cols:
        small_n = any(
            g["n"] < 15
            for grp_map in grouped_stats.values()
            for g in grp_map.values()
        )
        recommendations.append({
            "goal": "group_comparison",
            "recommended_chart": "bar_or_dot_with_jittered_points_and_error_bars" if small_n else "boxplot_or_violin_with_points",
            "rejected": ["naked_bar_without_points", "pie_chart", "3d_bar"],
            "reason": "Displays both summary estimate and underlying sample distribution/outliers.",
        })
    if len(numeric_cols) >= 2:
        recommendations.append({
            "goal": "bivariate_relationship",
            "recommended_chart": "scatter_with_fit_and_95ci_band",
            "rejected": ["binned_arbitrary_bars"],
            "reason": "Preserves raw paired observations, spread, and non-linearities.",
        })

    plot_specs = build_plot_ready_specs(
        tbl, col_profiles, grouped_stats, numeric_cols, cat_cols, date_cols, recommendations
    )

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
        "plot_ready_specs": plot_specs,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Profile input datasets, dictionaries, and SQLite DBs for challenge-9562cc8d.")
    ap.add_argument("--input-dir", required=False, type=Path, default=None)
    ap.add_argument("--case-json", required=False, type=Path, default=None)
    ap.add_argument("--out-dir", required=False, type=Path, default=None)
    ap.add_argument("--out", required=False, type=Path, default=None)
    ap.add_argument("--md-out", required=False, type=Path, default=None)
    args = ap.parse_args()

    input_dir = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, input_dir)
    if args.input_dir is None and case_path is not None:
        input_dir = case_path.parent
    out_dir = discover_out_dir(args.out_dir)
    out_path = args.out or default_profile_out(out_dir)

    case_data: dict[str, Any] = {}
    if case_path is not None and case_path.exists():
        try:
            text, _ = safe_read_text(case_path)
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                case_data = parsed
        except (json.JSONDecodeError, OSError):
            case_data = {}

    semantics = parse_dictionary_sources(input_dir, case_data)
    tables, sqlite_rels = load_tables_from_input(input_dir)
    profiled = [profile_table(t, semantics) for t in tables]

    input_files = sorted(p.relative_to(input_dir).as_posix() for p in _iter_input_files(input_dir))

    payload = {
        "case_id": case_data.get("case_id", ""),
        "case_json_found": bool(case_path is not None and case_path.exists()),
        "input_dir": str(input_dir),
        "out_dir": str(out_dir),
        "output_contract": case_data.get("output_contract", {}),
        "data_dictionary_columns": semantics,
        "sqlite_relationships": sqlite_rels,
        "table_count": len(profiled),
        "tables": profiled,
        "input_files": input_files,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Visualization Profile (`case_id={payload['case_id']}`)", ""]
        for t in profiled:
            lines.append(f"## {t['source']} (rows={t['row_count']}, cols={t['column_count']}, exact_dups={t['exact_duplicate_rows']})")
            for cname, cp in t["columns"].items():
                u = f", unit={cp['unit']}" if cp.get("unit") else ""
                lines.append(f"- `{cname}` ({cp['inferred_type']}{u}): missing={cp['missing_count']}")
            lines.append("")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Profiled {len(profiled)} table(s) for case_id={payload['case_id']} -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
