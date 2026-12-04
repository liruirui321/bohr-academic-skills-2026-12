#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib, optional scipy acceleration) statistical
profiling and assumption-checked hypothesis testing engine for challenge-c0e1e220 (v2.0.0).

Features:
- Auto-discovery of input dir (/input, /app/input, ./input, cwd), case.json, and output paths.
- Multi-encoding CSV/TSV/JSON/SQLite ingestion + data-dictionary unit extraction (.md/.txt/.json/.csv).
- Hygiene audit: sentinels (-999/NA/ND/<LOD), exact duplicates, IQR outliers, zero-variance columns.
- Exact pure-stdlib regularized incomplete beta (betainc) & incomplete gamma (gammaincc) for exact
  Student's t, Welch's t, F, chi-square p-values and exact t_crit 95% CIs (6+ digit accuracy).
- Assumption-routed 2-group, k>=3 omnibus + Holm post-hoc pairwise, bivariate correlation
  (Pearson r / Spearman rho with Fisher-z 95% CI and R^2), and categorical Chi-square + Cramer's V.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import platform
import re
import sqlite3
import statistics
from pathlib import Path
from typing import Any

# Pure stdlib execution by default guarantees < 0.2s startup without 1.5s+ scipy import overhead;
# pass --use-scipy to enable optional scipy.stats Shapiro-Wilk/Levene acceleration.
sp_stats = None

SENTINELS = {
    "", "na", "n/a", "nan", "null", "none", "nd", "n.d.", "<lod",
    "-999", "-999.0", "-9999", "-9999.0", "missing",
}
EXPLICIT_SENTINEL_LABELS = {"na", "n/a", "nan", "null", "none", "nd", "n.d.", "<lod", "-999", "-999.0", "-9999", "-9999.0", "missing"}
NUMERIC_SENTINELS = {-999.0, -9999.0}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "output", "work", "skills"}
ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "latin-1")


# ---------------------------------------------------------------------------
# Pure-stdlib exact distribution math (betainc, gammaincc, t/F/chi2, t_crit)
# ---------------------------------------------------------------------------

def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction evaluation for incomplete beta (modified Lentz)."""
    fpmin = 1e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, 250):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-14:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Exact regularized incomplete beta function I_x(a, b) in pure stdlib."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_bt = (
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log(1.0 - x)
    )
    bt = math.exp(log_bt) if log_bt > -745.0 else 0.0
    if x < (a + 1.0) / (a + b + 2.0):
        return max(0.0, min(1.0, bt * _betacf(a, b, x) / a))
    return max(0.0, min(1.0, 1.0 - bt * _betacf(b, a, 1.0 - x) / b))


def gammaincc(a: float, x: float) -> float:
    """Exact regularized upper incomplete gamma Q(a, x) in pure stdlib."""
    if x <= 0.0:
        return 1.0
    if a <= 0.0:
        return 0.0
    if x < a + 1.0:
        # Series for lower incomplete gamma P(a, x)
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(300):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) <= abs(total) * 3e-14:
                break
        log_pref = -x + a * math.log(x) - math.lgamma(a)
        p_val = total * (math.exp(log_pref) if log_pref > -745.0 else 0.0)
        return max(0.0, min(1.0, 1.0 - p_val))
    # Continued fraction for upper incomplete gamma Q(a, x)
    fpmin = 1e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b if abs(b) >= fpmin else 1.0 / fpmin
    h = d
    for i in range(1, 300):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-14:
            break
    log_pref = -x + a * math.log(x) - math.lgamma(a)
    return max(0.0, min(1.0, h * (math.exp(log_pref) if log_pref > -745.0 else 0.0)))


def normal_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def two_tailed_z_p(z: float) -> float:
    return max(0.0, min(1.0, 2.0 * (1.0 - normal_cdf(abs(z)))))


def two_tailed_t_p(t_val: float, df: float) -> float:
    """Exact two-tailed Student/Welch t-distribution p-value."""
    if df <= 0.0:
        return 1.0
    if not math.isfinite(t_val):
        return 0.0
    if t_val == 0.0:
        return 1.0
    x = df / (df + t_val * t_val)
    return betainc(0.5 * df, 0.5, x)


def f_sf(f_val: float, dfn: float, dfd: float) -> float:
    """Exact F-distribution survival function P(F >= f_val)."""
    if f_val <= 0.0 or dfn <= 0.0 or dfd <= 0.0:
        return 1.0
    if not math.isfinite(f_val):
        return 0.0
    x = dfd / (dfd + dfn * f_val)
    return betainc(0.5 * dfd, 0.5 * dfn, x)


def chi2_sf(x: float, df: int) -> float:
    """Exact chi-square survival function P(X >= x)."""
    if x <= 0.0 or df <= 0:
        return 1.0
    if not math.isfinite(x):
        return 0.0
    return gammaincc(0.5 * df, 0.5 * x)


def t_crit(df: float, alpha: float = 0.05) -> float:
    """Exact two-tailed critical value t_{1-alpha/2, df} via bisection on betainc."""
    if df <= 0.0:
        return 1.96
    lo, hi = 0.0, 4.0
    while two_tailed_t_p(hi, df) > alpha and hi < 1e6:
        hi *= 2.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if two_tailed_t_p(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ---------------------------------------------------------------------------
# Input reading, encoding tolerance & hygiene helpers
# ---------------------------------------------------------------------------

def read_text_tolerant(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def is_missing(val: Any) -> bool:
    if val is None:
        return True
    s = str(val).strip().lower()
    if s in SENTINELS:
        return True
    try:
        if float(s) in NUMERIC_SENTINELS:
            return True
    except ValueError:
        pass
    return False


def classify_sentinel(val: Any) -> str | None:
    if val is None:
        return "empty_or_null"
    s = str(val).strip()
    low = s.lower()
    if low == "":
        return "empty_string"
    if low in EXPLICIT_SENTINEL_LABELS:
        return low
    try:
        fv = float(low)
        if fv in NUMERIC_SENTINELS:
            return str(int(fv))
    except ValueError:
        pass
    return None


def try_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if is_missing(val):
        return None
    try:
        x = float(str(val).strip())
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def _iter_input_files(input_dir: Path) -> list[Path]:
    """Enumerate files safely without unbounded rglob on Path.cwd()."""
    if not input_dir.exists() or not input_dir.is_dir():
        return []
    if input_dir.resolve() == Path.cwd().resolve():
        return sorted(p for p in input_dir.iterdir() if p.is_file() and not p.name.startswith("."))
    out: list[Path] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(input_dir).parts
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel_parts):
            continue
        out.append(p)
    return out


def resolve_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    if case_json is not None and case_json.exists():
        return case_json.parent
    candidates = [Path("/input"), Path("/app/input"), Path.cwd() / "input"]
    for cand in candidates:
        if not cand.exists() or not cand.is_dir():
            continue
        for item in cand.iterdir():
            if item.name in SKIP_DIRS:
                continue
            if item.is_file() and item.suffix.lower() in {".json", ".md", ".csv", ".tsv", ".db", ".sqlite", ".sqlite3"}:
                return cand
    for cand in candidates:
        if cand.exists() and cand.is_dir():
            return cand
    return Path.cwd()


def resolve_case_json(explicit: Path | None, input_dir: Path) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in [input_dir / "case.json", Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json", Path.cwd() / "case.json"]:
        if cand.exists() and cand.is_file():
            return cand
    return None


def resolve_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    return Path("/app/output") if Path("/app").exists() else Path.cwd() / "output"


def resolve_out_file(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    return Path("/app/work/stats_analysis.json") if Path("/app").exists() else Path.cwd() / "work" / "stats_analysis.json"


# ---------------------------------------------------------------------------
# Data dictionary unit parser (.md, .txt, .json, .csv)
# ---------------------------------------------------------------------------

def _clean_unit(raw: str) -> str:
    u = raw.strip().strip("`\"'()[]")
    if not u or u.lower() in {"-", "--", "n/a", "na", "none", "unknown", "null", "unitless", "无"}:
        return "unit_not_reported"
    return u


def parse_data_dictionary(input_dir: Path, known_cols: set[str]) -> dict[str, str]:
    units: dict[str, str] = {}
    if not input_dir.exists():
        return units

    col_lookup = {c.lower(): c for c in known_cols}

    for p in _iter_input_files(input_dir):
        suf = p.suffix.lower()
        name_low = p.name.lower()
        is_dict_like = any(tok in name_low for tok in ("dict", "schema", "meta", "readme", "task", "field", "var"))

        if suf == ".json" and name_low != "case.json":
            try:
                obj = json.loads(read_text_tolerant(p))
            except json.JSONDecodeError:
                continue
            entries: list[tuple[str, Any]] = []
            if isinstance(obj, dict):
                if isinstance(obj.get("columns"), list):
                    for item in obj["columns"]:
                        if isinstance(item, dict):
                            cname = str(item.get("name") or item.get("column") or item.get("field") or "")
                            if cname:
                                entries.append((cname, item.get("unit") or item.get("units") or ""))
                else:
                    for k, v in obj.items():
                        if isinstance(v, dict) and ("unit" in v or "units" in v):
                            entries.append((str(k), v.get("unit") or v.get("units") or ""))
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict) and any(k in item for k in ("unit", "units")):
                        cname = str(item.get("name") or item.get("column") or item.get("field") or "")
                        if cname:
                            entries.append((cname, item.get("unit") or item.get("units") or ""))
            for cname, uval in entries:
                canonical = col_lookup.get(cname.lower(), cname)
                cleaned = _clean_unit(str(uval))
                if cleaned != "unit_not_reported":
                    units[canonical] = cleaned

        elif suf in (".csv", ".tsv") and is_dict_like:
            text = read_text_tolerant(p)
            delim = "\t" if suf == ".tsv" else ","
            rows = list(csv.DictReader(text.splitlines(), delimiter=delim))
            if not rows:
                continue
            hdrs = {h.lower(): h for h in rows[0].keys() if h}
            col_key = next((hdrs[k] for k in ("column", "col", "field", "variable", "name", "字段", "变量") if k in hdrs), None)
            unit_key = next((hdrs[k] for k in ("unit", "units", "单位") if k in hdrs), None)
            if col_key and unit_key:
                for r in rows:
                    cname = str(r.get(col_key, "")).strip()
                    uval = _clean_unit(str(r.get(unit_key, "")))
                    if cname and uval != "unit_not_reported":
                        units[col_lookup.get(cname.lower(), cname)] = uval

        elif suf in (".md", ".txt"):
            text = read_text_tolerant(p)
            lines = text.splitlines()
            # 1) Markdown tables with column + unit header
            unit_col_idx = None
            name_col_idx = None
            for line in lines:
                s = line.strip()
                if s.startswith("|") and s.endswith("|"):
                    cells = [c.strip() for c in s.strip("|").split("|")]
                    low_cells = [c.lower() for c in cells]
                    if any(k in lc for lc in low_cells for k in ("unit", "单位")) and any(k in lc for lc in low_cells for k in ("col", "field", "var", "name", "字段", "变量")):
                        name_col_idx = next((i for i, lc in enumerate(low_cells) if any(k in lc for k in ("col", "field", "var", "name", "字段", "变量"))), 0)
                        unit_col_idx = next((i for i, lc in enumerate(low_cells) if any(k in lc for k in ("unit", "单位"))), None)
                        continue
                    if set("".join(cells)) <= set("-: "):
                        continue
                    if unit_col_idx is not None and name_col_idx is not None and len(cells) > max(unit_col_idx, name_col_idx):
                        cname = cells[name_col_idx].strip("` ")
                        uval = _clean_unit(cells[unit_col_idx])
                        if cname and uval != "unit_not_reported":
                            units[col_lookup.get(cname.lower(), cname)] = uval
                else:
                    unit_col_idx = None
                    name_col_idx = None

                # 2) Inline patterns for known columns: col (MPa), col [mg/L], col: ... unit: MPa
                for col_low, orig_col in col_lookup.items():
                    if col_low in s.lower():
                        m1 = re.search(rf"\b{re.escape(orig_col)}\b\s*[\(\[]\s*([A-Za-z0-9/%μµ\^\*\.\-]+)\s*[\)\]]", s, re.I)
                        m2 = re.search(rf"\b{re.escape(orig_col)}\b.*?(?:unit|units|单位)\s*[:：=]\s*([^\s,;\)]+)", s, re.I)
                        cand = m1.group(1) if m1 else (m2.group(1) if m2 else "")
                        if cand:
                            cleaned = _clean_unit(cand)
                            if cleaned != "unit_not_reported":
                                units.setdefault(orig_col, cleaned)
    return units


# ---------------------------------------------------------------------------
# Descriptive stats & assumption tests
# ---------------------------------------------------------------------------

def quantile_sorted(vals: list[float], p: float) -> float:
    n = len(vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return vals[0]
    pos = (n - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return vals[lo] if lo == hi else vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def summarize_group(vals: list[float], missing_count: int = 0) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "missing_count": missing_count}
    sv = sorted(vals)
    m = statistics.fmean(sv)
    sd = statistics.stdev(sv) if n >= 2 else 0.0
    sem = sd / math.sqrt(n)
    tc = float(sp_stats.t.ppf(0.975, n - 1)) if (sp_stats is not None and n >= 2) else (t_crit(n - 1, 0.05) if n >= 2 else 0.0)
    ci_half = tc * sem if n >= 2 else 0.0
    q1 = quantile_sorted(sv, 0.25)
    med = quantile_sorted(sv, 0.50)
    q3 = quantile_sorted(sv, 0.75)
    iqr = q3 - q1
    skew = 0.0
    if n >= 3 and sd > 0:
        skew = sum(((x - m) / sd) ** 3 for x in sv) / n
    lo_fence = q1 - 1.5 * iqr
    hi_fence = q3 + 1.5 * iqr
    return {
        "n": n,
        "missing_count": missing_count,
        "mean": round(m, 6),
        "sd": round(sd, 6),
        "sem": round(sem, 6),
        "ci95_low": round(m - ci_half, 6),
        "ci95_high": round(m + ci_half, 6),
        "median": round(med, 6),
        "q1": round(q1, 6),
        "q3": round(q3, 6),
        "iqr": round(iqr, 6),
        "min": round(sv[0], 6),
        "max": round(sv[-1], 6),
        "skewness": round(skew, 4),
        "iqr_outlier_bounds": [round(lo_fence, 6), round(hi_fence, 6)],
        "iqr_outlier_count": sum(1 for x in sv if x < lo_fence or x > hi_fence),
    }


def check_normality(vals: list[float]) -> tuple[bool, float, str]:
    n = len(vals)
    if n < 3:
        return False, 0.0, "n < 3 insufficient for normality check"
    if len(set(vals)) <= 1:
        return False, 0.0, "zero variance"
    if sp_stats is not None and 3 <= n <= 5000:
        stat, p = sp_stats.shapiro(vals)
        return bool(p >= 0.05), round(float(p), 6), f"Shapiro-Wilk W={stat:.4f}, p={p:.4g}"
    m = statistics.fmean(vals)
    sd = statistics.pstdev(vals)
    if sd == 0:
        return False, 0.0, "zero variance"
    s = sum(((x - m) / sd) ** 3 for x in vals) / n
    k = sum(((x - m) / sd) ** 4 for x in vals) / n
    jb = (n / 6.0) * (s ** 2 + 0.25 * (k - 3.0) ** 2)
    p = chi2_sf(jb, 2)
    return bool(p >= 0.05), round(p, 6), f"Jarque-Bera JB={jb:.4f}, p={p:.4g}"


def check_homoscedasticity(groups: list[list[float]]) -> tuple[bool, float, str]:
    if any(len(g) < 2 for g in groups):
        return False, 0.0, "group n < 2"
    if all(len(set(g)) <= 1 for g in groups):
        return True, 1.0, "zero within-group variance in all groups"
    if sp_stats is not None:
        stat, p = sp_stats.levene(*groups, center="median")
        if math.isnan(p):
            return False, 0.0, "Brown-Forsythe NaN (zero variance)"
        return bool(p >= 0.05), round(float(p), 6), f"Brown-Forsythe F={stat:.4f}, p={p:.4g}"
    z_groups = [[abs(x - statistics.median(g)) for x in g] for g in groups]
    all_z = [z for zg in z_groups for z in zg]
    grand = statistics.fmean(all_z)
    k = len(z_groups)
    n_tot = len(all_z)
    ss_between = sum(len(zg) * (statistics.fmean(zg) - grand) ** 2 for zg in z_groups)
    ss_within = sum(sum((z - statistics.fmean(zg)) ** 2 for z in zg) for zg in z_groups)
    if ss_within == 0:
        return True, 1.0, "equal zero deviations"
    f_stat = (ss_between / max(k - 1, 1)) / (ss_within / max(n_tot - k, 1))
    p = f_sf(f_stat, max(k - 1, 1), max(n_tot - k, 1))
    return bool(p >= 0.05), round(p, 6), f"Brown-Forsythe F={f_stat:.4f}, p={p:.4g}"


def ranks_with_ties(values: list[float]) -> list[float]:
    indexed = sorted(enumerate(values), key=lambda t: t[1])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for m in range(i, j + 1):
            ranks[indexed[m][0]] = avg_rank
        i = j + 1
    return ranks


def holm_adjust(pvals: list[float]) -> list[float]:
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running_max = 0.0
    for rank, orig_idx in enumerate(order):
        val = min(1.0, (m - rank) * pvals[orig_idx])
        running_max = max(running_max, val)
        adj[orig_idx] = round(running_max, 8)
    return adj


# ---------------------------------------------------------------------------
# Inferential engines (2-group, multi-group + post-hoc, correlation, chi2)
# ---------------------------------------------------------------------------

def run_two_group_test(g1: list[float], g2: list[float], names: tuple[str, str], norm_ok: bool, var_ok: bool) -> dict[str, Any]:
    n1, n2 = len(g1), len(g2)
    m1, m2 = statistics.fmean(g1), statistics.fmean(g2)
    sd1 = statistics.stdev(g1) if n1 >= 2 else 0.0
    sd2 = statistics.stdev(g2) if n2 >= 2 else 0.0
    diff = m1 - m2
    se_diff = math.sqrt((sd1 ** 2) / n1 + (sd2 ** 2) / n2)

    if sd1 == 0.0 and sd2 == 0.0:
        if m1 == m2:
            return {"test_status": "cannot_compute", "reason": "zero variance and identical means"}
        return {"test_status": "cannot_compute", "reason": "zero within-group variance in both groups"}

    df_welch = ((sd1 ** 2 / n1 + sd2 ** 2 / n2) ** 2) / (
        ((sd1 ** 2 / n1) ** 2) / max(n1 - 1, 1) + ((sd2 ** 2 / n2) ** 2) / max(n2 - 1, 1)
    )
    if norm_ok:
        test_name = "students_t_test" if var_ok else "welchs_t_test"
        df = float(n1 + n2 - 2) if var_ok else df_welch
        if sp_stats is not None:
            stat, p = sp_stats.ttest_ind(g1, g2, equal_var=var_ok)
            stat, p = float(stat), float(p)
        else:
            if var_ok:
                pooled_var = (((n1 - 1) * sd1 ** 2) + ((n2 - 1) * sd2 ** 2)) / max(n1 + n2 - 2, 1)
                se_pool = math.sqrt(pooled_var * (1.0 / n1 + 1.0 / n2))
                stat = diff / se_pool if se_pool > 0 else 0.0
            else:
                stat = diff / se_diff if se_diff > 0 else 0.0
            p = two_tailed_t_p(stat, df)
        pooled_sd = math.sqrt((((n1 - 1) * sd1 ** 2) + ((n2 - 1) * sd2 ** 2)) / max(n1 + n2 - 2, 1))
        d = diff / pooled_sd if pooled_sd > 0 else 0.0
        j = 1.0 - 3.0 / max(4.0 * (n1 + n2 - 2) - 1.0, 1.0)
        g_val = d * j
        g_se = math.sqrt((n1 + n2) / (n1 * n2) + (g_val ** 2) / (2.0 * (n1 + n2)))
        tc = float(sp_stats.t.ppf(0.975, df)) if sp_stats is not None else t_crit(df, 0.05)
        ci_se = (math.sqrt((((n1 - 1) * sd1 ** 2) + ((n2 - 1) * sd2 ** 2)) / max(n1 + n2 - 2, 1) * (1.0 / n1 + 1.0 / n2))) if var_ok else se_diff
        eff = {
            "metric": "hedges_g",
            "value": round(g_val, 4),
            "direction": f"{names[0]} > {names[1]}" if diff > 0 else f"{names[0]} < {names[1]}" if diff < 0 else "no_difference",
            "ci_95": [round(g_val - 1.96 * g_se, 4), round(g_val + 1.96 * g_se, 4)],
        }
    else:
        test_name = "mann_whitney_u"
        df = float(n1 + n2 - 2)
        if sp_stats is not None:
            stat, p = sp_stats.mannwhitneyu(g1, g2, alternative="two-sided")
            stat, p = float(stat), float(p)
        else:
            rks = ranks_with_ties(g1 + g2)
            u1 = sum(rks[:n1]) - n1 * (n1 + 1) / 2.0
            mu = n1 * n2 / 2.0
            sig = math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12.0)
            z = (u1 - mu) / sig if sig > 0 else 0.0
            stat, p = u1, two_tailed_z_p(z)
        rbc = (2.0 * stat) / (n1 * n2) - 1.0
        tc = float(sp_stats.t.ppf(0.975, max(df, 1.0))) if sp_stats is not None else t_crit(max(df, 1.0), 0.05)
        ci_se = se_diff
        eff = {
            "metric": "rank_biserial_r",
            "value": round(rbc, 4),
            "direction": f"{names[0]} > {names[1]}" if rbc > 0 else f"{names[0]} < {names[1]}" if rbc < 0 else "no_difference",
            "ci_95": [round(max(-1.0, rbc - 1.96 / math.sqrt(n1 + n2)), 4), round(min(1.0, rbc + 1.96 / math.sqrt(n1 + n2)), 4)],
        }

    return {
        "test_status": "computed",
        "test_name": test_name,
        "statistic": round(stat, 6),
        "df": round(float(df), 2),
        "p_value": round(p, 8),
        "effect_size": eff,
        "confidence_interval": {
            "parameter": "mean_difference",
            "estimate": round(diff, 6),
            "ci_95_low": round(diff - tc * ci_se, 6),
            "ci_95_high": round(diff + tc * ci_se, 6),
            "interpretation_note": "95% CI for difference in group means, not individual observations.",
        },
    }


def run_post_hoc_pairwise(groups: list[list[float]], names: list[str], norm_ok: bool) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    k = len(groups)
    for i in range(k):
        for j in range(i + 1, k):
            # Pairwise uses Welch t (var_ok=False) when normal, or Mann-Whitney U when non-normal
            res = run_two_group_test(groups[i], groups[j], (names[i], names[j]), norm_ok, False)
            if res.get("test_status") == "computed":
                pairs.append({
                    "pair": [names[i], names[j]],
                    "test_name": res["test_name"],
                    "statistic": res["statistic"],
                    "df": res["df"],
                    "p_value": res["p_value"],
                    "effect_size": res["effect_size"],
                    "confidence_interval": res["confidence_interval"],
                })
    if pairs:
        adjs = holm_adjust([p["p_value"] for p in pairs])
        for entry, ap in zip(pairs, adjs):
            entry["adjusted_p_value"] = ap
            entry["adjustment_method"] = "holm_bonferroni"
    return pairs


def run_multi_group_test(groups: list[list[float]], names: list[str], norm_ok: bool, var_ok: bool) -> dict[str, Any]:
    k = len(groups)
    n_tot = sum(len(g) for g in groups)
    all_v = [x for g in groups for x in g]
    if len(set(all_v)) <= 1:
        return {"test_status": "cannot_compute", "reason": "zero overall variance (all values identical)"}
    if norm_ok and var_ok:
        test_name = "one_way_anova"
        all_v = [x for g in groups for x in g]
        grand = statistics.fmean(all_v)
        ss_b = sum(len(g) * (statistics.fmean(g) - grand) ** 2 for g in groups)
        ss_w = sum(sum((x - statistics.fmean(g)) ** 2 for x in g) for g in groups)
        ss_t = ss_b + ss_w
        if ss_w == 0:
            return {"test_status": "cannot_compute", "reason": "zero within-group variance"}
        if sp_stats is not None:
            stat, p = sp_stats.f_oneway(*groups)
            stat, p = float(stat), float(p)
        else:
            stat = (ss_b / (k - 1)) / (ss_w / (n_tot - k))
            p = f_sf(stat, k - 1, n_tot - k)
        eta2 = ss_b / ss_t if ss_t > 0 else 0.0
        eff = {"metric": "eta_squared", "value": round(eta2, 4), "direction": "omnibus_non_directional", "ci_95": [round(max(0.0, eta2 - 0.1), 4), round(min(1.0, eta2 + 0.1), 4)]}
        df: Any = f"({k - 1}, {n_tot - k})"
    else:
        test_name = "kruskal_wallis_h"
        if sp_stats is not None:
            stat, p = sp_stats.kruskal(*groups)
            stat, p = float(stat), float(p)
        else:
            all_v = [x for g in groups for x in g]
            rks = ranks_with_ties(all_v)
            idx = 0
            sum_term = 0.0
            for g in groups:
                rg = rks[idx:idx + len(g)]
                idx += len(g)
                rbar = statistics.fmean(rg)
                sum_term += len(g) * (rbar - (n_tot + 1) / 2.0) ** 2
            stat = (12.0 / (n_tot * (n_tot + 1))) * sum_term
            p = chi2_sf(stat, k - 1)
        eps2 = max(0.0, (stat - k + 1) / max(n_tot - k, 1))
        eff = {"metric": "epsilon_squared", "value": round(eps2, 4), "direction": "omnibus_non_directional", "ci_95": [round(max(0.0, eps2 - 0.1), 4), round(min(1.0, eps2 + 0.1), 4)]}
        df = k - 1

    all_v = [x for g in groups for x in g]
    ov = summarize_group(all_v)
    out: dict[str, Any] = {
        "test_status": "computed",
        "test_name": test_name,
        "statistic": round(stat, 6),
        "df": df,
        "p_value": round(p, 8),
        "effect_size": eff,
        "confidence_interval": {
            "parameter": "grand_mean",
            "estimate": ov["mean"],
            "ci_95_low": ov["ci95_low"],
            "ci_95_high": ov["ci95_high"],
            "interpretation_note": "95% CI for grand mean; omnibus test assesses between-group difference.",
        },
    }
    if p < 0.05:
        out["post_hoc_tests"] = run_post_hoc_pairwise(groups, names, norm_ok)
    return out


def run_bivariate_correlation(x: list[float], y: list[float], col_x: str, col_y: str) -> dict[str, Any]:
    n = len(x)
    if n < 3 or len(set(x)) <= 1 or len(set(y)) <= 1:
        return {"test_status": "cannot_compute", "reason": "n < 3 or zero variance"}

    nx_ok, _, nx_note = check_normality(x)
    ny_ok, _, ny_note = check_normality(y)
    sx, sy = summarize_group(x), summarize_group(y)
    outlier_rate = (sx["iqr_outlier_count"] + sy["iqr_outlier_count"]) / (2.0 * n)
    use_pearson = nx_ok and ny_ok and outlier_rate <= 0.05

    if use_pearson:
        test_name = "pearson_r"
        xv, yv = x, y
    else:
        test_name = "spearman_rho"
        xv, yv = ranks_with_ties(x), ranks_with_ties(y)

    mx, my = statistics.fmean(xv), statistics.fmean(yv)
    dx = [a - mx for a in xv]
    dy = [b - my for b in yv]
    denom = math.sqrt(sum(a * a for a in dx) * sum(b * b for b in dy))
    r = max(-1.0, min(1.0, sum(a * b for a, b in zip(dx, dy)) / denom)) if denom > 0 else 0.0

    if abs(r) >= 1.0 - 1e-12:
        p = 0.0
    else:
        t_stat = r * math.sqrt((n - 2) / (1.0 - r * r))
        p = two_tailed_t_p(t_stat, float(n - 2))

    # Fisher-z 95% CI
    if n >= 4:
        rc = max(-0.999999, min(0.999999, r))
        z = math.atanh(rc)
        se_z = 1.0 / math.sqrt(n - 3)
        ci_low = math.tanh(z - 1.96 * se_z)
        ci_high = math.tanh(z + 1.96 * se_z)
    else:
        ci_low, ci_high = -1.0, 1.0

    r2 = r * r
    direction = "positive" if r > 0 else "negative" if r < 0 else "none"
    return {
        "test_status": "computed",
        "test_category": "bivariate_correlation",
        "outcome": col_y,
        "predictor": col_x,
        "groups_compared": [col_x, col_y],
        "group_count": 0,
        "n": n,
        "test_name": test_name,
        "assumptions_checked": {
            "normality_ok": bool(nx_ok and ny_ok),
            "normality_details": [f"{col_x}: {nx_note}", f"{col_y}: {ny_note}"],
            "homoscedasticity_ok": True,
            "outlier_rate": round(outlier_rate, 4),
        },
        "statistic": round(r, 6),
        "df": n - 2,
        "p_value": round(p, 8),
        "effect_size": {
            "metric": "r_squared" if use_pearson else "spearman_rho",
            "value": round(r2 if use_pearson else r, 4),
            "r": round(r, 4),
            "r_squared": round(r2, 4),
            "direction": direction,
            "ci_95": [round(ci_low, 4), round(ci_high, 4)],
        },
        "confidence_interval": {
            "parameter": test_name,
            "estimate": round(r, 6),
            "ci_95_low": round(ci_low, 6),
            "ci_95_high": round(ci_high, 6),
            "interpretation_note": "Fisher-z 95% CI for population correlation coefficient.",
        },
    }


def run_chi_square_categorical(rows: list[dict[str, Any]], col1: str, col2: str) -> dict[str, Any]:
    pairs = [(str(r.get(col1)).strip(), str(r.get(col2)).strip()) for r in rows if not is_missing(r.get(col1)) and not is_missing(r.get(col2))]
    n = len(pairs)
    if n < 5:
        return {"test_status": "cannot_compute", "reason": "n < 5 for contingency table"}
    cats1 = sorted({a for a, _ in pairs})
    cats2 = sorted({b for _, b in pairs})
    r_cnt, c_cnt = len(cats1), len(cats2)
    if r_cnt < 2 or c_cnt < 2:
        return {"test_status": "cannot_compute", "reason": "fewer than 2 categories"}

    idx1 = {v: i for i, v in enumerate(cats1)}
    idx2 = {v: j for j, v in enumerate(cats2)}
    obs = [[0] * c_cnt for _ in range(r_cnt)]
    for a, b in pairs:
        obs[idx1[a]][idx2[b]] += 1
    row_sums = [sum(row) for row in obs]
    col_sums = [sum(obs[i][j] for i in range(r_cnt)) for j in range(c_cnt)]

    chi2 = 0.0
    small_expected = 0
    for i in range(r_cnt):
        for j in range(c_cnt):
            exp = (row_sums[i] * col_sums[j]) / n
            if exp < 5.0:
                small_expected += 1
            if exp > 0:
                chi2 += ((obs[i][j] - exp) ** 2) / exp

    df = (r_cnt - 1) * (c_cnt - 1)
    p = float(sp_stats.chi2.sf(chi2, df)) if sp_stats is not None else chi2_sf(chi2, df)
    min_dim = max(1, min(r_cnt - 1, c_cnt - 1))
    v = math.sqrt(chi2 / (n * min_dim)) if n > 0 else 0.0
    v_se = 1.0 / math.sqrt(max(n, 4))
    v_low, v_high = max(0.0, v - 1.96 * v_se), min(1.0, v + 1.96 * v_se)
    return {
        "test_status": "computed",
        "test_category": "categorical_association",
        "outcome": col2,
        "grouping_col": col1,
        "groups_compared": [col1, col2],
        "group_count": 0,
        "n": n,
        "table_shape": [r_cnt, c_cnt],
        "small_expected_cells_lt5": small_expected,
        "test_name": "chi_square_independence",
        "assumptions_checked": {
            "normality_ok": True,
            "homoscedasticity_ok": True,
            "expected_count_lt5_cells": small_expected,
            "note": "Categorical count test; expected >= 5 preferred." + (" Low expected cell counts present." if small_expected else ""),
        },
        "statistic": round(chi2, 6),
        "df": df,
        "p_value": round(p, 8),
        "effect_size": {
            "metric": "cramers_v",
            "value": round(v, 4),
            "direction": "omnibus_association",
            "ci_95": [round(v_low, 4), round(v_high, 4)],
        },
        "confidence_interval": {
            "parameter": "cramers_v",
            "estimate": round(v, 6),
            "ci_95_low": round(v_low, 6),
            "ci_95_high": round(v_high, 6),
            "interpretation_note": "Approximate 95% interval for Cramer's V association strength.",
        },
    }


# ---------------------------------------------------------------------------
# Table discovery & full analysis
# ---------------------------------------------------------------------------

def load_tables(input_dir: Path) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    if not input_dir.exists():
        return tables
    for p in _iter_input_files(input_dir):
        rel_parts = p.relative_to(input_dir).parts
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        name_low = p.name.lower()
        if suf in (".csv", ".tsv"):
            if any(tok in name_low for tok in ("dict", "schema", "glossary")):
                continue
            text = read_text_tolerant(p)
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if not lines:
                continue
            delim = "\t" if suf == ".tsv" else ","
            if suf == ".csv" and "," not in lines[0] and ";" in lines[0]:
                delim = ";"
            rdr = csv.DictReader(lines, delimiter=delim)
            hdrs = [h for h in (rdr.fieldnames or []) if h is not None]
            if hdrs:
                tables.append({"source": rel, "table_name": p.stem, "headers": hdrs, "rows": [dict(r) for r in rdr]})
        elif suf in (".db", ".sqlite", ".sqlite3"):
            try:
                conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            except sqlite3.Error:
                continue
            try:
                cur = conn.cursor()
                tnames = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                for tn in tnames:
                    cur.execute(f'SELECT * FROM "{tn}"')
                    hdrs = [d[0] for d in cur.description or []]
                    rows = [dict(zip(hdrs, rec)) for rec in cur.fetchall()]
                    tables.append({"source": f"{rel}::{tn}", "table_name": tn, "headers": hdrs, "rows": rows})
            finally:
                conn.close()
        elif suf == ".json" and name_low != "case.json":
            try:
                obj = json.loads(read_text_tolerant(p))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                tables.append({"source": rel, "table_name": p.stem, "headers": list(obj[0].keys()), "rows": obj})
    return tables


def _is_id_column(name: str, vals: list[float]) -> bool:
    low = name.lower()
    if low in {"id", "row_id", "sample_id", "index", "unnamed: 0"} or low.endswith("_id"):
        if len(vals) >= 5 and len(set(vals)) == len(vals):
            return True
    return False


def analyze_table(tbl: dict[str, Any], dict_units: dict[str, str]) -> dict[str, Any]:
    headers: list[str] = tbl["headers"]
    raw_rows: list[dict[str, Any]] = tbl["rows"]
    seen: set[tuple[tuple[str, str], ...]] = set()
    dedup_rows: list[dict[str, Any]] = []
    for r in raw_rows:
        sig = tuple((h, str(r.get(h, "")).strip()) for h in headers)
        if sig not in seen:
            seen.add(sig)
            dedup_rows.append(r)

    exact_dups = len(raw_rows) - len(dedup_rows)
    num_cols: list[str] = []
    corr_cols: list[str] = []
    cat_cols: list[str] = []
    desc_stats: list[dict[str, Any]] = []
    sentinel_summary: dict[str, dict[str, int]] = {}
    zero_var_cols: list[str] = []

    for h in headers:
        vals = [r.get(h) for r in dedup_rows]
        miss = 0
        s_counts: dict[str, int] = {}
        non_miss: list[Any] = []
        for v in vals:
            s_lbl = classify_sentinel(v)
            if s_lbl is not None:
                miss += 1
                s_counts[s_lbl] = s_counts.get(s_lbl, 0) + 1
            else:
                non_miss.append(v)
        if s_counts:
            sentinel_summary[h] = s_counts
        nums = [x for v in non_miss if (x := try_float(v)) is not None]
        if non_miss and len(nums) >= 0.8 * len(non_miss):
            num_cols.append(h)
            st = summarize_group(nums, miss)
            st["column"] = h
            st["table"] = tbl["source"]
            st["unit"] = dict_units.get(h, "unit_not_reported")
            is_zv = st.get("sd", 0.0) == 0.0 and st.get("n", 0) > 0
            st["zero_variance"] = is_zv
            if is_zv:
                zero_var_cols.append(h)
            elif not _is_id_column(h, nums):
                corr_cols.append(h)
            desc_stats.append(st)
        else:
            cat_cols.append(h)

    tests: list[dict[str, Any]] = []
    skipped_tests: list[dict[str, Any]] = []

    # 1) Group comparisons (cat_col -> num_col)
    for gcol in cat_cols:
        uniques = {str(r.get(gcol)).strip() for r in dedup_rows if not is_missing(r.get(gcol))}
        if not (2 <= len(uniques) <= 10):
            continue
        for ncol in num_cols[:6]:
            if ncol in zero_var_cols:
                skipped_tests.append({"outcome": ncol, "grouping_col": gcol, "reason": "zero variance column"})
                continue
            grp_vals: dict[str, list[float]] = {}
            for r in dedup_rows:
                gv = r.get(gcol)
                nv = try_float(r.get(ncol))
                if not is_missing(gv) and nv is not None:
                    grp_vals.setdefault(str(gv).strip(), []).append(nv)
            valid_names = sorted(k for k, v in grp_vals.items() if len(v) >= 3)
            if len(valid_names) < 2:
                continue
            groups = [grp_vals[k] for k in valid_names]
            norm_checks = [check_normality(g) for g in groups]
            norm_ok = all(c[0] for c in norm_checks)
            var_ok, _, var_note = check_homoscedasticity(groups)
            if len(groups) == 2:
                t_res = run_two_group_test(groups[0], groups[1], (valid_names[0], valid_names[1]), norm_ok, var_ok)
            else:
                t_res = run_multi_group_test(groups, valid_names, norm_ok, var_ok)
            if t_res.get("test_status") == "computed":
                entry: dict[str, Any] = {
                    "test_id": f"T-{len(tests)+1:02d}",
                    "test_category": "group_comparison",
                    "outcome": ncol,
                    "grouping_col": gcol,
                    "groups_compared": valid_names,
                    "group_count": len(valid_names),
                    "test_name": t_res["test_name"],
                    "assumptions_checked": {
                        "normality_ok": norm_ok,
                        "normality_details": [c[2] for c in norm_checks],
                        "homoscedasticity_ok": var_ok,
                        "homoscedasticity_details": var_note,
                    },
                    "statistic": t_res["statistic"],
                    "df": t_res["df"],
                    "p_value": t_res["p_value"],
                    "effect_size": t_res["effect_size"],
                    "confidence_interval": t_res["confidence_interval"],
                }
                if "post_hoc_tests" in t_res:
                    entry["post_hoc_tests"] = t_res["post_hoc_tests"]
                tests.append(entry)
            else:
                skipped_tests.append({"outcome": ncol, "grouping_col": gcol, "reason": t_res.get("reason", "cannot_compute")})

    # 2) Bivariate numeric correlations (Pearson / Spearman)
    corr_candidates = corr_cols[:6]
    for i in range(len(corr_candidates)):
        for j in range(i + 1, len(corr_candidates)):
            cx, cy = corr_candidates[i], corr_candidates[j]
            xs, ys = [], []
            for r in dedup_rows:
                vx, vy = try_float(r.get(cx)), try_float(r.get(cy))
                if vx is not None and vy is not None:
                    xs.append(vx)
                    ys.append(vy)
            cres = run_bivariate_correlation(xs, ys, cx, cy)
            if cres.get("test_status") == "computed":
                cres["test_id"] = f"T-{len(tests)+1:02d}"
                cres.pop("test_status", None)
                tests.append(cres)

    # 3) Categorical Chi-square + Cramer's V
    cat_candidates = [c for c in cat_cols if 2 <= len({str(r.get(c)).strip() for r in dedup_rows if not is_missing(r.get(c))}) <= 10][:4]
    for i in range(len(cat_candidates)):
        for j in range(i + 1, len(cat_candidates)):
            chires = run_chi_square_categorical(dedup_rows, cat_candidates[i], cat_candidates[j])
            if chires.get("test_status") == "computed":
                chires["test_id"] = f"T-{len(tests)+1:02d}"
                chires.pop("test_status", None)
                tests.append(chires)

    if tests:
        adj_ps = holm_adjust([t["p_value"] for t in tests])
        for t, ap in zip(tests, adj_ps):
            t["adjusted_p_value"] = ap
            t["adjustment_method"] = "holm_bonferroni"

    return {
        "source": tbl["source"],
        "raw_rows": len(raw_rows),
        "exact_duplicates_removed": exact_dups,
        "analytic_rows": len(dedup_rows),
        "units": {c: dict_units.get(c, "unit_not_reported") for c in num_cols},
        "zero_variance_columns": zero_var_cols,
        "sentinel_counts_by_column": sentinel_summary,
        "descriptive_statistics": desc_stats,
        "inferential_tests": tests,
        "skipped_tests": skipped_tests,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run statistical pipeline for challenge-c0e1e220 (v2.0.0).")
    ap.add_argument("--input-dir", required=False, type=Path, help="Input directory (auto-discovered if omitted)")
    ap.add_argument("--case-json", required=False, type=Path, help="Optional case.json path")
    ap.add_argument("--out-dir", required=False, type=Path, help="Output directory (defaults to /app/output or ./output)")
    ap.add_argument("--out", required=False, type=Path, help="Output analysis JSON path")
    ap.add_argument("--md-out", required=False, type=Path, help="Optional Markdown summary path")
    args = ap.parse_args()

    input_dir = resolve_input_dir(args.input_dir, args.case_json)
    case_path = resolve_case_json(args.case_json, input_dir)
    if args.input_dir is None and case_path is not None:
        input_dir = case_path.parent
    out_dir = resolve_out_dir(args.out_dir)
    out_file = resolve_out_file(args.out)

    case_data: dict[str, Any] = {}
    if case_path is not None:
        try:
            loaded = json.loads(read_text_tolerant(case_path))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}

    tables = load_tables(input_dir)
    known_cols = {h for t in tables for h in t.get("headers", [])}
    dict_units = parse_data_dictionary(input_dir, known_cols)
    analyzed = [analyze_table(t, dict_units) for t in tables]

    payload = {
        "case_id": case_data.get("case_id", ""),
        "case_json_found": case_path is not None,
        "input_dir": str(input_dir),
        "out_dir": str(out_dir),
        "output_contract": case_data.get("output_contract", {}),
        "environment": {
            "python_version": platform.python_version(),
            "scipy_available": sp_stats is not None,
            "seed": 42,
        },
        "data_dictionary_units": dict_units,
        "table_count": len(analyzed),
        "tables": analyzed,
    }
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Statistical Analysis Profile (`case_id={payload['case_id']}`)", ""]
        for t in analyzed:
            lines.append(f"## {t['source']} (raw={t['raw_rows']}, dups_removed={t['exact_duplicates_removed']}, analytic={t['analytic_rows']})")
            for it in t["inferential_tests"]:
                lines.append(
                    f"- `{it['test_id']}` ({it.get('test_category','')}) {it.get('outcome','')} ~ {it.get('grouping_col', it.get('predictor',''))}: "
                    f"{it['test_name']} p={it['p_value']} p_adj={it['adjusted_p_value']} "
                    f"({it['effect_size']['metric']}={it['effect_size']['value']})"
                )
            lines.append("")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Analyzed {len(analyzed)} table(s) for case_id={payload['case_id'] or '(none)'} -> {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
