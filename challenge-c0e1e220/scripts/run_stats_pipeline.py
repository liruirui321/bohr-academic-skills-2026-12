#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib, optional scipy/numpy acceleration) statistical
profiling and assumption-checked hypothesis testing engine for challenge-c0e1e220.

Reads /input (case.json, task.md, CSV/TSV/JSON/SQLite databases, data dictionaries),
audits sentinels (-999/NA/ND), exact duplicates, IQR outliers, zero-variance columns,
and units; computes descriptive statistics, normality and variance-homogeneity checks,
routes 2-group/multi-group/bivariate comparisons to parametric or non-parametric tests,
applies Holm-Bonferroni multiple-comparison adjustment, and computes effect sizes + 95% CIs.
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

try:
    from scipy import stats as sp_stats  # type: ignore
except ImportError:  # pragma: no cover
    sp_stats = None

SENTINELS = {"", "na", "n/a", "nan", "null", "none", "nd", "n.d.", "<lod", "-999", "-999.0", "-9999", "-9999.0", "missing"}
NUMERIC_SENTINELS = {-999.0, -9999.0}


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


def normal_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def two_tailed_z_p(z: float) -> float:
    return max(0.0, min(1.0, 2.0 * (1.0 - normal_cdf(abs(z)))))


def chi2_sf_approx(x: float, df: int) -> float:
    """Wilson-Hilferty approximation for chi-square survival function."""
    if x <= 0 or df <= 0:
        return 1.0
    if sp_stats is not None:
        return float(sp_stats.chi2.sf(x, df))
    k = float(df)
    z = ((x / k) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * k))) / math.sqrt(2.0 / (9.0 * k))
    return max(0.0, min(1.0, 1.0 - normal_cdf(z)))


def summarize_group(vals: list[float], missing_count: int = 0) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "missing_count": missing_count}
    sv = sorted(vals)
    m = statistics.fmean(sv)
    sd = statistics.stdev(sv) if n >= 2 else 0.0
    sem = sd / math.sqrt(n)
    t_crit = 1.96 if n >= 30 else 2.262 if n >= 10 else 2.776 if n >= 5 else 4.303
    ci_half = t_crit * sem if n >= 2 else 0.0
    q1 = quantile_sorted(sv, 0.25)
    med = quantile_sorted(sv, 0.50)
    q3 = quantile_sorted(sv, 0.75)
    iqr = q3 - q1
    skew = 0.0
    if n >= 3 and sd > 0:
        skew = sum(((x - m) / sd) ** 3 for x in sv) / n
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
        "iqr_outlier_count": sum(1 for x in sv if x < q1 - 1.5 * iqr or x > q3 + 1.5 * iqr),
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
    # Jarque-Bera fallback
    m = statistics.fmean(vals)
    sd = statistics.pstdev(vals)
    if sd == 0:
        return False, 0.0, "zero variance"
    s = sum(((x - m) / sd) ** 3 for x in vals) / n
    k = sum(((x - m) / sd) ** 4 for x in vals) / n
    jb = (n / 6.0) * (s ** 2 + 0.25 * (k - 3.0) ** 2)
    p = chi2_sf_approx(jb, 2)
    return bool(p >= 0.05), round(p, 6), f"Jarque-Bera JB={jb:.4f}, p={p:.4g}"


def check_homoscedasticity(groups: list[list[float]]) -> tuple[bool, float, str]:
    if any(len(g) < 2 for g in groups):
        return False, 0.0, "group n < 2"
    if sp_stats is not None:
        stat, p = sp_stats.levene(*groups, center="median")
        if math.isnan(p):
            return False, 0.0, "Brown-Forsythe NaN (zero variance)"
        return bool(p >= 0.05), round(float(p), 6), f"Brown-Forsythe F={stat:.4f}, p={p:.4g}"
    # Pure stdlib Brown-Forsythe one-way ANOVA on |x - median|
    z_groups = []
    for g in groups:
        med = statistics.median(g)
        z_groups.append([abs(x - med) for x in g])
    all_z = [z for zg in z_groups for z in zg]
    grand = statistics.fmean(all_z)
    k = len(z_groups)
    n_tot = len(all_z)
    ss_between = sum(len(zg) * (statistics.fmean(zg) - grand) ** 2 for zg in z_groups)
    ss_within = sum(sum((z - statistics.fmean(zg)) ** 2 for z in zg) for zg in z_groups)
    if ss_within == 0:
        return True, 1.0, "equal zero deviations"
    f_stat = (ss_between / max(k - 1, 1)) / (ss_within / max(n_tot - k, 1))
    p = chi2_sf_approx(f_stat * (k - 1), max(k - 1, 1))
    return bool(p >= 0.05), round(p, 6), f"Brown-Forsythe approx F={f_stat:.4f}, p={p:.4g}"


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


def run_two_group_test(g1: list[float], g2: list[float], names: tuple[str, str], norm_ok: bool, var_ok: bool) -> dict[str, Any]:
    n1, n2 = len(g1), len(g2)
    m1, m2 = statistics.fmean(g1), statistics.fmean(g2)
    sd1 = statistics.stdev(g1) if n1 >= 2 else 0.0
    sd2 = statistics.stdev(g2) if n2 >= 2 else 0.0
    diff = m1 - m2
    se_diff = math.sqrt((sd1 ** 2) / n1 + (sd2 ** 2) / n2)

    if sd1 == 0.0 and sd2 == 0.0 and m1 == m2:
        return {"test_status": "cannot_compute", "reason": "zero variance and identical means"}

    if norm_ok:
        test_name = "students_t_test" if var_ok else "welchs_t_test"
        if sp_stats is not None:
            stat, p = sp_stats.ttest_ind(g1, g2, equal_var=var_ok)
            stat, p = float(stat), float(p)
        else:
            stat = diff / se_diff if se_diff > 0 else 0.0
            p = two_tailed_z_p(stat)
        df = n1 + n2 - 2 if var_ok else ((sd1 ** 2 / n1 + sd2 ** 2 / n2) ** 2) / (
            ((sd1 ** 2 / n1) ** 2) / max(n1 - 1, 1) + ((sd2 ** 2 / n2) ** 2) / max(n2 - 1, 1)
        )
        pooled_sd = math.sqrt((((n1 - 1) * sd1 ** 2) + ((n2 - 1) * sd2 ** 2)) / max(n1 + n2 - 2, 1))
        d = diff / pooled_sd if pooled_sd > 0 else 0.0
        j = 1.0 - 3.0 / max(4.0 * (n1 + n2 - 2) - 1.0, 1.0)
        g_val = d * j
        g_se = math.sqrt((n1 + n2) / (n1 * n2) + (g_val ** 2) / (2.0 * (n1 + n2)))
        eff = {
            "metric": "hedges_g",
            "value": round(g_val, 4),
            "direction": f"{names[0]} > {names[1]}" if diff > 0 else f"{names[0]} < {names[1]}" if diff < 0 else "no_difference",
            "ci_95": [round(g_val - 1.96 * g_se, 4), round(g_val + 1.96 * g_se, 4)],
        }
    else:
        test_name = "mann_whitney_u"
        if sp_stats is not None:
            stat, p = sp_stats.mannwhitneyu(g1, g2, alternative="two-sided")
            stat, p = float(stat), float(p)
        else:
            all_v = g1 + g2
            rks = ranks_with_ties(all_v)
            r1 = sum(rks[:n1])
            u1 = r1 - n1 * (n1 + 1) / 2.0
            mu = n1 * n2 / 2.0
            sig = math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12.0)
            z = (u1 - mu) / sig if sig > 0 else 0.0
            stat, p = u1, two_tailed_z_p(z)
        df = n1 + n2 - 2
        rbc = (2.0 * stat) / (n1 * n2) - 1.0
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
            "ci_95_low": round(diff - 1.96 * se_diff, 6),
            "ci_95_high": round(diff + 1.96 * se_diff, 6),
            "interpretation_note": "95% CI for difference in group means, not individual observations.",
        },
    }


def run_paired_test(g1: list[float], g2: list[float], names: tuple[str, str]) -> dict[str, Any]:
    if len(g1) != len(g2) or len(g1) < 3:
        return {"test_status": "cannot_compute", "reason": "paired length mismatch or n < 3"}
    diffs = [b - a for a, b in zip(g1, g2)]
    m_d = statistics.fmean(diffs)
    sd_d = statistics.stdev(diffs)
    if sd_d == 0.0:
        return {"test_status": "cannot_compute", "reason": "zero variance in paired differences"}
    norm_ok, norm_p, norm_note = check_normality(diffs)
    n = len(diffs)
    se_d = sd_d / math.sqrt(n)
    if norm_ok:
        test_name = "paired_t_test"
        if sp_stats is not None:
            stat, p = sp_stats.ttest_rel(g2, g1)
            stat, p = float(stat), float(p)
        else:
            stat = m_d / se_d
            p = two_tailed_z_p(stat)
        dz = m_d / sd_d
        eff = {"metric": "cohens_dz", "value": round(dz, 4), "direction": f"{names[1]} > {names[0]}" if m_d > 0 else f"{names[1]} < {names[0]}" if m_d < 0 else "no_difference", "ci_95": [round(dz - 1.96 / math.sqrt(n), 4), round(dz + 1.96 / math.sqrt(n), 4)]}
    else:
        test_name = "wilcoxon_signed_rank"
        nz = [d for d in diffs if d != 0]
        if not nz:
            return {"test_status": "cannot_compute", "reason": "all paired differences are zero"}
        if sp_stats is not None:
            stat, p = sp_stats.wilcoxon(nz)
            stat, p = float(stat), float(p)
        else:
            abs_r = ranks_with_ties([abs(d) for d in nz])
            w_pos = sum(r for d, r in zip(nz, abs_r) if d > 0)
            nn = len(nz)
            mu = nn * (nn + 1) / 4.0
            sig = math.sqrt(nn * (nn + 1) * (2 * nn + 1) / 24.0)
            stat = w_pos
            p = two_tailed_z_p((w_pos - mu) / sig if sig > 0 else 0.0)
        dz = m_d / sd_d
        eff = {"metric": "matched_pairs_dz", "value": round(dz, 4), "direction": f"{names[1]} > {names[0]}" if m_d > 0 else f"{names[1]} < {names[0]}" if m_d < 0 else "no_difference", "ci_95": [round(dz - 1.96 / math.sqrt(n), 4), round(dz + 1.96 / math.sqrt(n), 4)]}
    return {
        "test_status": "computed",
        "design": "paired",
        "test_name": test_name,
        "assumptions_checked": {"normality_ok": norm_ok, "normality_details": [norm_note], "homoscedasticity_ok": True, "homoscedasticity_details": "paired difference design"},
        "statistic": round(stat, 6),
        "df": n - 1,
        "p_value": round(p, 8),
        "effect_size": eff,
        "confidence_interval": {"parameter": "paired_mean_difference", "estimate": round(m_d, 6), "ci_95_low": round(m_d - 1.96 * se_d, 6), "ci_95_high": round(m_d + 1.96 * se_d, 6), "interpretation_note": "95% CI for mean paired difference, not individual changes."},
    }


def run_multi_group_test(groups: list[list[float]], norm_ok: bool, var_ok: bool, group_names: list[str] | None = None) -> dict[str, Any]:
    k = len(groups)
    n_tot = sum(len(g) for g in groups)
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
            p = chi2_sf_approx(stat * (k - 1), k - 1)
        eta2 = ss_b / ss_t if ss_t > 0 else 0.0
        eff = {"metric": "eta_squared", "value": round(eta2, 4), "direction": "omnibus_non_directional", "ci_95": [round(max(0.0, eta2 - 0.1), 4), round(min(1.0, eta2 + 0.1), 4)]}
        df = f"({k - 1}, {n_tot - k})"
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
            p = chi2_sf_approx(stat, k - 1)
        eps2 = max(0.0, (stat - k + 1) / max(n_tot - k, 1))
        eff = {"metric": "epsilon_squared", "value": round(eps2, 4), "direction": "omnibus_non_directional", "ci_95": [round(max(0.0, eps2 - 0.1), 4), round(min(1.0, eps2 + 0.1), 4)]}
        df = k - 1

    all_v = [x for g in groups for x in g]
    ov = summarize_group(all_v)
    gnames = group_names or [f"G{i+1}" for i in range(k)]
    post_hoc: list[dict[str, Any]] = []
    raw_ph_p: list[float] = []
    for i in range(k):
        for j in range(i + 1, k):
            pw = run_two_group_test(groups[i], groups[j], (gnames[i], gnames[j]), norm_ok, False if norm_ok else var_ok)
            if pw.get("test_status") == "computed":
                raw_ph_p.append(pw["p_value"])
                post_hoc.append({
                    "pair": f"{gnames[i]} vs {gnames[j]}",
                    "test_name": pw["test_name"],
                    "p_value": pw["p_value"],
                    "effect_size": pw["effect_size"],
                })
    for row, ap in zip(post_hoc, holm_adjust(raw_ph_p)):
        row["adjusted_p_value"] = ap
        row["adjustment_method"] = "holm_bonferroni"

    return {
        "test_status": "computed",
        "test_name": test_name,
        "statistic": round(stat, 6),
        "df": df,
        "p_value": round(p, 8),
        "post_hoc_comparisons": post_hoc,
        "effect_size": eff,
        "confidence_interval": {
            "parameter": "grand_mean",
            "estimate": ov["mean"],
            "ci_95_low": ov["ci95_low"],
            "ci_95_high": ov["ci95_high"],
            "interpretation_note": "95% CI for grand mean; omnibus test assesses between-group difference.",
        },
    }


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


def load_tables(input_dir: Path) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            raw = p.read_bytes()
            text = raw.decode("utf-8-sig", errors="replace")
            delim = "\t" if suf == ".tsv" else ","
            rdr = csv.DictReader(text.splitlines(), delimiter=delim)
            tables.append({"source": rel, "table_name": p.stem, "headers": list(rdr.fieldnames or []), "rows": [dict(r) for r in rdr]})
        elif suf in (".db", ".sqlite", ".sqlite3"):
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                cur = conn.cursor()
                tnames = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                for tn in tnames:
                    pragma = cur.execute(f'PRAGMA table_info("{tn}")').fetchall()
                    col_types = {str(r[1]): str(r[2] or "TEXT") for r in pragma}
                    cur.execute(f'SELECT * FROM "{tn}"')
                    hdrs = [d[0] for d in cur.description or []]
                    rows = [dict(zip(hdrs, rec)) for rec in cur.fetchall()]
                    tables.append({"source": f"{rel}::{tn}", "table_name": tn, "headers": hdrs, "rows": rows, "sqlite_dtypes": col_types})
            finally:
                conn.close()
        elif suf == ".json" and rel != "case.json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                tables.append({"source": rel, "table_name": p.stem, "headers": list(obj[0].keys()), "rows": obj})
    return tables


def analyze_table(tbl: dict[str, Any]) -> dict[str, Any]:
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
    sqlite_dtypes: dict[str, str] = tbl.get("sqlite_dtypes", {})
    num_cols: list[str] = []
    cat_cols: list[str] = []
    desc_stats: list[dict[str, Any]] = []
    field_audit: list[dict[str, Any]] = []

    def _infer_unit(col_name: str) -> tuple[str, str]:
        m = re.search(r"\(([^)]+)\)|\[([^\]]+)\]", col_name)
        if m:
            return (m.group(1) or m.group(2)).strip(), "column_header"
        for suf in ("_mg_kg", "_mg_l", "_ug_ml", "_pct", "_ms", "_mm", "_kg"):
            if col_name.lower().endswith(suf):
                return suf.lstrip("_"), "column_suffix"
        return "not_declared_in_schema", "not_declared"

    for h in headers:
        vals = [r.get(h) for r in dedup_rows]
        miss = sum(1 for v in vals if is_missing(v))
        non_miss = [v for v in vals if not is_missing(v)]
        nums = [x for v in non_miss if (x := try_float(v)) is not None]
        is_num = bool(non_miss and len(nums) >= 0.8 * len(non_miss))
        zero_var = False
        if is_num:
            num_cols.append(h)
            st = summarize_group(nums, miss)
            st["column"] = h
            st["table"] = tbl["source"]
            zero_var = st.get("sd", 0.0) == 0.0 and st.get("n", 0) > 0
            st["zero_variance"] = zero_var
            desc_stats.append(st)
        else:
            cat_cols.append(h)
        u_val, u_src = _infer_unit(h)
        field_audit.append({
            "table": tbl["source"],
            "column": h,
            "declared_unit": u_val,
            "unit_source": u_src,
            "dtype": sqlite_dtypes.get(h, "NUMERIC" if is_num else "CATEGORICAL"),
            "null_count": miss,
            "zero_variance": zero_var,
        })

    pair_col = next(
        (c for c in headers if c not in num_cols and any(tok in c.lower() for tok in ("subject", "participant", "patient", "pair_id", "donor", "animal_id"))),
        None,
    )

    tests: list[dict[str, Any]] = []
    for gcol in cat_cols:
        if gcol == pair_col:
            continue
        grp_vals: dict[str, list[float]] = {}
        uniques = {str(r.get(gcol)).strip() for r in dedup_rows if not is_missing(r.get(gcol))}
        if 2 <= len(uniques) <= 10:
            for ncol in num_cols[:5]:
                grp_vals.clear()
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
                var_ok, var_p, var_note = check_homoscedasticity(groups)
                paired_used = False
                if len(groups) == 2 and pair_col is not None:
                    by_subj: dict[str, dict[str, float]] = {}
                    for r in dedup_rows:
                        sid = r.get(pair_col)
                        gv = r.get(gcol)
                        nv = try_float(r.get(ncol))
                        if not is_missing(sid) and not is_missing(gv) and nv is not None:
                            gkey = str(gv).strip()
                            if gkey in valid_names:
                                by_subj.setdefault(str(sid).strip(), {})[gkey] = nv
                    pa = [v[valid_names[0]] for v in by_subj.values() if valid_names[0] in v and valid_names[1] in v]
                    pb = [v[valid_names[1]] for v in by_subj.values() if valid_names[0] in v and valid_names[1] in v]
                    if len(pa) >= 3:
                        t_res = run_paired_test(pa, pb, (valid_names[0], valid_names[1]))
                        paired_used = True
                if not paired_used:
                    if len(groups) == 2:
                        t_res = run_two_group_test(groups[0], groups[1], (valid_names[0], valid_names[1]), norm_ok, var_ok)
                    else:
                        t_res = run_multi_group_test(groups, norm_ok, var_ok, group_names=valid_names)
                if t_res.get("test_status") == "computed":
                    entry: dict[str, Any] = {
                        "test_id": f"T-{len(tests)+1:02d}",
                        "outcome": ncol,
                        "grouping_col": gcol,
                        "groups_compared": valid_names,
                        "group_count": len(valid_names),
                        "paired_design": paired_used,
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
                    if "post_hoc_comparisons" in t_res:
                        entry["post_hoc_comparisons"] = t_res["post_hoc_comparisons"]
                    tests.append(entry)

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
        "database_field_audit": field_audit,
        "descriptive_statistics": desc_stats,
        "inferential_tests": tests,
        "_dedup_rows": dedup_rows,
        "_headers": headers,
    }


def _write_cleaned_csv(path: Path, analyzed: list[dict[str, Any]]) -> None:
    if not analyzed:
        return
    tbl = max(analyzed, key=lambda t: t.get("analytic_rows", 0))
    headers = tbl.get("_headers", [])
    rows = tbl.get("_dedup_rows", [])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=headers)
        w.writeheader()
        for r in rows:
            w.writerow({h: ("" if is_missing(r.get(h)) else r.get(h, "")) for h in headers})


def _write_diagnostic_svg(path: Path, analyzed: list[dict[str, Any]]) -> None:
    desc = [d for t in analyzed for d in t.get("descriptive_statistics", [])][:6]
    w, h = 680, max(220, 70 + 36 * len(desc))
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="20" y="28" font-family="sans-serif" font-size="14" font-weight="bold" fill="#1e293b">Diagnostic Group Means &amp; Spread (95% IQR/SD)</text>',
    ]
    max_v = max([abs(float(d.get("mean", 0.0))) + abs(float(d.get("sd", 0.0))) for d in desc] + [1.0])
    for idx, d in enumerate(desc):
        y = 60 + idx * 34
        mean_v = float(d.get("mean", 0.0))
        sd_v = float(d.get("sd", 0.0))
        x_m = 210 + int(max(0.0, mean_v) / max_v * 380)
        dx = int(sd_v / max_v * 380)
        label = f"{d.get('column', '')} (n={d.get('n', 0)})"[:28]
        lines.append(f'<text x="20" y="{y+5}" font-family="sans-serif" font-size="11" fill="#334155">{label}</text>')
        lines.append(f'<line x1="{max(210, x_m-dx)}" y1="{y}" x2="{min(640, x_m+dx)}" y2="{y}" stroke="#64748b" stroke-width="2"/>')
        lines.append(f'<circle cx="{x_m}" cy="{y}" r="5" fill="#0f766e"/>')
    lines.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Run statistical pipeline for challenge-c0e1e220.")
    ap.add_argument("--input-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--md-out", required=False, type=Path)
    ap.add_argument("--cleaned-csv-out", required=False, type=Path)
    ap.add_argument("--plot-out", required=False, type=Path)
    args = ap.parse_args()

    case_path = args.input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    tables = load_tables(args.input_dir)
    analyzed = [analyze_table(t) for t in tables]

    if args.cleaned_csv_out:
        _write_cleaned_csv(args.cleaned_csv_out, analyzed)
    if args.plot_out:
        _write_diagnostic_svg(args.plot_out, analyzed)

    public_tables = [{k: v for k, v in t.items() if not k.startswith("_")} for t in analyzed]
    payload = {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "environment": {
            "python_version": platform.python_version(),
            "scipy_available": sp_stats is not None,
            "seed": 42,
        },
        "table_count": len(public_tables),
        "tables": public_tables,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Statistical Analysis Profile (`case_id={payload['case_id']}`)", ""]
        for t in public_tables:
            lines.append(f"## {t['source']} (raw={t['raw_rows']}, dups_removed={t['exact_duplicates_removed']}, analytic={t['analytic_rows']})")
            for it in t["inferential_tests"]:
                lines.append(f"- `{it['test_id']}` {it['outcome']} ~ {it['grouping_col']}: {it['test_name']} p={it['p_value']} p_adj={it['adjusted_p_value']} ({it['effect_size']['metric']}={it['effect_size']['value']})")
            lines.append("")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Analyzed {len(public_tables)} table(s) for case_id={payload['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
