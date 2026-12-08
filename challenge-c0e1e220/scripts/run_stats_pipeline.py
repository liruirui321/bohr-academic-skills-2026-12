#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) statistical profiling and assumption-checked
hypothesis testing engine for challenge-c0e1e220.

Pure-Python special functions (betainc, gammaincc, erfc, Fisher exact) provide
exact p-values and small-sample t-critical 95% CIs with zero external packages.
Supports CSV/TSV/JSON/SQLite tables and data dictionaries, sentinel & duplicate
hygiene, assumption checks (normality + Brown-Forsythe), paired/2-group/multi-group
+ Holm post-hoc, Pearson/Spearman correlations, Chi-square/Fisher contingency
tests, matched effect sizes with 95% CIs, and Holm-Bonferroni correction.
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

SENTINELS = {
    "", "na", "n/a", "nan", "null", "none", "nd", "n.d.", "<lod",
    "-999", "-999.0", "-9999", "-9999.0", "missing",
}
NUMERIC_SENTINELS = {-999.0, -9999.0}
UNIT_TOKEN_RE = re.compile(r"\(([^)]+)\)|\[([^\]]+)\]")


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
    if val is None or isinstance(val, bool) or is_missing(val):
        return None
    try:
        x = float(str(val).strip())
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def normal_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def two_tailed_z_p(z: float) -> float:
    return max(0.0, min(1.0, math.erfc(abs(z) / math.sqrt(2.0))))


def _betacf(a: float, b: float, x: float) -> float:
    max_iter = 200
    eps = 3.0e-12
    fpmin = 1.0e-30
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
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
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b) in pure Python."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def gammaincc(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x) in pure Python."""
    if x <= 0.0:
        return 1.0
    if a <= 0.0:
        return 0.0
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(300):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 3.0e-12:
                break
        p_val = total * math.exp(-x + a * math.log(x) - math.lgamma(a))
        return max(0.0, min(1.0, 1.0 - p_val))
    fpmin = 1.0e-30
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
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
        if abs(delta - 1.0) < 3.0e-12:
            break
    return max(0.0, min(1.0, math.exp(-x + a * math.log(x) - math.lgamma(a)) * h))


def chi2_sf(x: float, df: int) -> float:
    if x <= 0.0 or df <= 0:
        return 1.0
    return gammaincc(0.5 * df, 0.5 * x)


def student_t_sf(t_abs: float, df: float) -> float:
    """Exact two-tailed Student-t p-value via betainc."""
    if df <= 0:
        return 1.0
    if t_abs == 0.0:
        return 1.0
    x = df / (df + t_abs * t_abs)
    return max(0.0, min(1.0, betainc(0.5 * df, 0.5, x)))


def student_t_crit(df: float, alpha: float = 0.05) -> float:
    """Exact two-tailed t critical value via bisection."""
    if df <= 0:
        return 1.96
    if df > 10000:
        return 1.959964
    lo, hi = 0.0, 500.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if student_t_sf(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def f_sf(f_val: float, df1: float, df2: float) -> float:
    """Exact F-distribution survival function via betainc."""
    if f_val <= 0.0 or df1 <= 0.0 or df2 <= 0.0:
        return 1.0
    x = df2 / (df2 + df1 * f_val)
    return max(0.0, min(1.0, betainc(0.5 * df2, 0.5 * df1, x)))


def fisher_exact_2x2(a: int, b: int, c: int, d: int) -> float:
    """Exact two-sided Fisher's exact p-value using log-factorials."""
    n = a + b + c + d
    if n == 0:
        return 1.0
    r1, c1, c2 = a + b, a + c, b + d

    def _log_p(k: int) -> float:
        return (
            math.lgamma(r1 + 1) + math.lgamma(n - r1 + 1)
            + math.lgamma(c1 + 1) + math.lgamma(c2 + 1)
            - math.lgamma(n + 1)
            - math.lgamma(k + 1) - math.lgamma(r1 - k + 1)
            - math.lgamma(c1 - k + 1) - math.lgamma(c2 - r1 + k + 1)
        )

    lo = max(0, r1 - c2)
    hi = min(r1, c1)
    p_obs = math.exp(_log_p(a))
    total = sum(math.exp(_log_p(k)) for k in range(lo, hi + 1) if math.exp(_log_p(k)) <= p_obs * (1.0 + 1e-10))
    return max(0.0, min(1.0, total))


def quantile_sorted(vals: list[float], p: float) -> float:
    n = len(vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return vals[0]
    pos = (n - 1) * p
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return vals[lo] if lo == hi else vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def summarize_group(vals: list[float], missing_count: int = 0) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "missing_count": missing_count}
    sv = sorted(vals)
    m = statistics.fmean(sv)
    sd = statistics.stdev(sv) if n >= 2 else 0.0
    sem = sd / math.sqrt(n)
    t_crit = student_t_crit(n - 1, 0.05) if n >= 2 else 0.0
    ci_half = t_crit * sem if n >= 2 else 0.0
    q1, med, q3 = quantile_sorted(sv, 0.25), quantile_sorted(sv, 0.50), quantile_sorted(sv, 0.75)
    iqr = q3 - q1
    skew = sum(((x - m) / sd) ** 3 for x in sv) / n if (n >= 3 and sd > 0) else 0.0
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
    m = statistics.fmean(vals)
    sd = statistics.pstdev(vals)
    if sd == 0.0:
        return False, 0.0, "zero variance"
    s = sum(((x - m) / sd) ** 3 for x in vals) / n
    k = sum(((x - m) / sd) ** 4 for x in vals) / n
    jb = (n / 6.0) * (s ** 2 + 0.25 * (k - 3.0) ** 2)
    p = chi2_sf(jb, 2)
    skew_ok = abs(s) <= 1.5 and abs(k - 3.0) <= 3.5
    ok = bool(p >= 0.05 and skew_ok)
    return ok, round(p, 6), f"Jarque-Bera JB={jb:.4f}, skew={s:.3f}, kurt_ex={k - 3.0:.3f}, p={p:.4g}"


def check_homoscedasticity(groups: list[list[float]]) -> tuple[bool, float, str]:
    if any(len(g) < 2 for g in groups):
        return False, 0.0, "group n < 2"
    z_groups = [[abs(x - statistics.median(g)) for x in g] for g in groups]
    all_z = [z for zg in z_groups for z in zg]
    grand = statistics.fmean(all_z)
    k = len(z_groups)
    n_tot = len(all_z)
    ss_between = sum(len(zg) * (statistics.fmean(zg) - grand) ** 2 for zg in z_groups)
    ss_within = sum(sum((z - statistics.fmean(zg)) ** 2 for z in zg) for zg in z_groups)
    if ss_within == 0.0:
        return (ss_between == 0.0), (1.0 if ss_between == 0.0 else 0.0), "zero within-group median deviation"
    f_stat = (ss_between / max(k - 1, 1)) / (ss_within / max(n_tot - k, 1))
    p = f_sf(f_stat, k - 1, n_tot - k)
    return bool(p >= 0.05), round(p, 6), f"Brown-Forsythe F={f_stat:.4f}, p={p:.4g}"


def ranks_with_ties(values: list[float]) -> tuple[list[float], float]:
    """Return average ranks and tie-correction sum sum(t^3 - t)."""
    indexed = sorted(enumerate(values), key=lambda t: t[1])
    ranks = [0.0] * len(values)
    tie_sum = 0.0
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        t_cnt = j - i + 1
        if t_cnt > 1:
            tie_sum += float(t_cnt ** 3 - t_cnt)
        avg_rank = (i + j) / 2.0 + 1.0
        for m in range(i, j + 1):
            ranks[indexed[m][0]] = avg_rank
        i = j + 1
    return ranks, tie_sum


def run_two_group_test(
    g1: list[float], g2: list[float], names: tuple[str, str], norm_ok: bool, var_ok: bool
) -> dict[str, Any]:
    n1, n2 = len(g1), len(g2)
    m1, m2 = statistics.fmean(g1), statistics.fmean(g2)
    sd1 = statistics.stdev(g1) if n1 >= 2 else 0.0
    sd2 = statistics.stdev(g2) if n2 >= 2 else 0.0
    diff = m1 - m2
    se_diff = math.sqrt((sd1 ** 2) / n1 + (sd2 ** 2) / n2)

    if sd1 == 0.0 and sd2 == 0.0:
        return {"test_status": "cannot_compute", "reason": "zero variance in both groups"}

    if norm_ok:
        test_name = "students_t_test" if var_ok else "welchs_t_test"
        if var_ok:
            df = float(n1 + n2 - 2)
            sp2 = (((n1 - 1) * sd1 ** 2) + ((n2 - 1) * sd2 ** 2)) / max(df, 1.0)
            se_use = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
        else:
            v1, v2 = (sd1 ** 2) / n1, (sd2 ** 2) / n2
            se_use = math.sqrt(v1 + v2)
            df = ((v1 + v2) ** 2) / ((v1 ** 2) / max(n1 - 1, 1) + (v2 ** 2) / max(n2 - 1, 1))
        stat = diff / se_use if se_use > 0 else 0.0
        p = student_t_sf(abs(stat), df)
        t_crit = student_t_crit(df, 0.05)
        ci_lo, ci_hi = diff - t_crit * se_use, diff + t_crit * se_use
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
        all_v = g1 + g2
        n_tot = n1 + n2
        rks, tie_sum = ranks_with_ties(all_v)
        u1 = sum(rks[:n1]) - n1 * (n1 + 1) / 2.0
        mu = n1 * n2 / 2.0
        tie_corr = max(0.0, 1.0 - tie_sum / (n_tot ** 3 - n_tot)) if n_tot > 1 else 1.0
        sig = math.sqrt((n1 * n2 * (n_tot + 1) / 12.0) * tie_corr)
        z = (u1 - mu) / sig if sig > 0 else 0.0
        stat, p = u1, two_tailed_z_p(z)
        df = float(n1 + n2 - 2)
        rbc = (2.0 * u1) / (n1 * n2) - 1.0
        rbc_se = math.sqrt((n1 + n2 + 1) / (3.0 * n1 * n2))
        eff = {
            "metric": "rank_biserial_r",
            "value": round(rbc, 4),
            "direction": f"{names[0]} > {names[1]}" if rbc > 0 else f"{names[0]} < {names[1]}" if rbc < 0 else "no_difference",
            "ci_95": [round(max(-1.0, rbc - 1.96 * rbc_se), 4), round(min(1.0, rbc + 1.96 * rbc_se), 4)],
        }
        t_crit = student_t_crit(df, 0.05)
        ci_lo, ci_hi = diff - t_crit * se_diff, diff + t_crit * se_diff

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
            "ci_95_low": round(ci_lo, 6),
            "ci_95_high": round(ci_hi, 6),
            "interpretation_note": "95% CI for difference in group means, not individual observations.",
        },
    }


def run_paired_test(g1: list[float], g2: list[float], names: tuple[str, str]) -> dict[str, Any]:
    if len(g1) != len(g2) or len(g1) < 3:
        return {"test_status": "cannot_compute", "reason": "paired n < 3 or length mismatch"}
    diffs = [b - a for a, b in zip(g1, g2)]
    m_d = statistics.fmean(diffs)
    sd_d = statistics.stdev(diffs)
    if sd_d == 0.0:
        return {"test_status": "cannot_compute", "reason": "zero variance in paired differences"}
    norm_ok, _, norm_note = check_normality(diffs)
    n = len(diffs)
    se_d = sd_d / math.sqrt(n)
    t_crit = student_t_crit(n - 1, 0.05)
    dz = m_d / sd_d
    dz_se = math.sqrt(1.0 / n + (dz ** 2) / (2.0 * n))
    if norm_ok:
        test_name = "paired_t_test"
        stat = m_d / se_d
        p = student_t_sf(abs(stat), n - 1)
        eff = {
            "metric": "cohens_dz",
            "value": round(dz, 4),
            "direction": f"{names[1]} > {names[0]}" if m_d > 0 else f"{names[1]} < {names[0]}" if m_d < 0 else "no_difference",
            "ci_95": [round(dz - 1.96 * dz_se, 4), round(dz + 1.96 * dz_se, 4)],
        }
    else:
        test_name = "wilcoxon_signed_rank"
        nz = [d for d in diffs if d != 0.0]
        if not nz:
            return {"test_status": "cannot_compute", "reason": "all paired differences are zero"}
        abs_r, tie_sum = ranks_with_ties([abs(d) for d in nz])
        w_pos = sum(r for d, r in zip(nz, abs_r) if d > 0)
        nn = len(nz)
        mu = nn * (nn + 1) / 4.0
        var_w = (nn * (nn + 1) * (2 * nn + 1) / 24.0) - (tie_sum / 48.0)
        sig = math.sqrt(max(var_w, 1e-12))
        stat = w_pos
        p = two_tailed_z_p((w_pos - mu) / sig)
        r_rb = (2.0 * w_pos) / (nn * (nn + 1) / 2.0) - 1.0
        eff = {
            "metric": "matched_pairs_rank_biserial_r",
            "value": round(r_rb, 4),
            "direction": f"{names[1]} > {names[0]}" if r_rb > 0 else f"{names[1]} < {names[0]}" if r_rb < 0 else "no_difference",
            "ci_95": [round(max(-1.0, r_rb - 1.96 / math.sqrt(nn)), 4), round(min(1.0, r_rb + 1.96 / math.sqrt(nn)), 4)],
        }
    return {
        "test_status": "computed",
        "design": "paired",
        "test_name": test_name,
        "assumptions_checked": {
            "normality_ok": norm_ok,
            "normality_details": [norm_note],
            "homoscedasticity_ok": True,
            "homoscedasticity_details": "paired difference design",
        },
        "statistic": round(stat, 6),
        "df": n - 1,
        "p_value": round(p, 8),
        "effect_size": eff,
        "confidence_interval": {
            "parameter": "paired_mean_difference",
            "estimate": round(m_d, 6),
            "ci_95_low": round(m_d - t_crit * se_d, 6),
            "ci_95_high": round(m_d + t_crit * se_d, 6),
            "interpretation_note": "95% CI for mean paired difference, not individual changes.",
        },
    }


def run_multi_group_test(
    groups: list[list[float]], norm_ok: bool, var_ok: bool, group_names: list[str] | None = None
) -> dict[str, Any]:
    k = len(groups)
    n_tot = sum(len(g) for g in groups)
    if norm_ok and var_ok:
        test_name = "one_way_anova"
        all_v = [x for g in groups for x in g]
        grand = statistics.fmean(all_v)
        ss_b = sum(len(g) * (statistics.fmean(g) - grand) ** 2 for g in groups)
        ss_w = sum(sum((x - statistics.fmean(g)) ** 2 for x in g) for g in groups)
        ss_t = ss_b + ss_w
        if ss_w == 0.0:
            return {"test_status": "cannot_compute", "reason": "zero within-group variance"}
        stat = (ss_b / (k - 1)) / (ss_w / (n_tot - k))
        p = f_sf(stat, k - 1, n_tot - k)
        eta2 = ss_b / ss_t if ss_t > 0 else 0.0
        se_eta = math.sqrt((4.0 * eta2 * ((1.0 - eta2) ** 2)) / max(n_tot - k, 1))
        eff = {
            "metric": "eta_squared",
            "value": round(eta2, 4),
            "direction": "omnibus_non_directional",
            "ci_95": [round(max(0.0, eta2 - 1.96 * se_eta), 4), round(min(1.0, eta2 + 1.96 * se_eta), 4)],
        }
        df: Any = f"({k - 1}, {n_tot - k})"
    else:
        test_name = "kruskal_wallis_h"
        all_v = [x for g in groups for x in g]
        rks, tie_sum = ranks_with_ties(all_v)
        idx = 0
        sum_term = 0.0
        for g in groups:
            rg = rks[idx:idx + len(g)]
            idx += len(g)
            sum_term += len(g) * (statistics.fmean(rg) - (n_tot + 1) / 2.0) ** 2
        tie_corr = max(1e-12, 1.0 - tie_sum / (n_tot ** 3 - n_tot)) if n_tot > 1 else 1.0
        stat = ((12.0 / (n_tot * (n_tot + 1))) * sum_term) / tie_corr
        p = chi2_sf(stat, k - 1)
        eps2 = max(0.0, (stat - k + 1) / max(n_tot - k, 1))
        se_eps = math.sqrt((4.0 * eps2 * ((1.0 - eps2) ** 2)) / max(n_tot - k, 1))
        eff = {
            "metric": "epsilon_squared",
            "value": round(eps2, 4),
            "direction": "omnibus_non_directional",
            "ci_95": [round(max(0.0, eps2 - 1.96 * se_eps), 4), round(min(1.0, eps2 + 1.96 * se_eps), 4)],
        }
        df = k - 1

    gnames = group_names or [f"G{i+1}" for i in range(k)]
    post_hoc: list[dict[str, Any]] = []
    raw_ph_p: list[float] = []
    for i in range(k):
        for j in range(i + 1, k):
            pw = run_two_group_test(groups[i], groups[j], (gnames[i], gnames[j]), norm_ok, var_ok if norm_ok else False)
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

    all_v = [x for g in groups for x in g]
    ov = summarize_group(all_v)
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


def run_correlation_test(x: list[float], y: list[float], col_x: str, col_y: str) -> dict[str, Any]:
    n = len(x)
    if n < 4 or len(set(x)) <= 1 or len(set(y)) <= 1:
        return {"test_status": "cannot_compute", "reason": "n < 4 or zero variance"}
    nx_ok, _, nx_note = check_normality(x)
    ny_ok, _, ny_note = check_normality(y)
    both_norm = nx_ok and ny_ok

    if both_norm:
        test_name = "pearson_r"
        xv, yv = x, y
    else:
        test_name = "spearman_rho"
        xv, _ = ranks_with_ties(x)
        yv, _ = ranks_with_ties(y)

    mx, my = statistics.fmean(xv), statistics.fmean(yv)
    num = sum((a - mx) * (b - my) for a, b in zip(xv, yv))
    dx = math.sqrt(sum((a - mx) ** 2 for a in xv))
    dy = math.sqrt(sum((b - my) ** 2 for b in yv))
    if dx == 0.0 or dy == 0.0:
        return {"test_status": "cannot_compute", "reason": "zero variance after ranking"}
    r = max(-1.0, min(1.0, num / (dx * dy)))
    if abs(r) >= 1.0 - 1e-12:
        t_stat = math.copysign(1e6, r)
        p = 0.0
    else:
        t_stat = r * math.sqrt((n - 2) / (1.0 - r * r))
        p = student_t_sf(abs(t_stat), n - 2)

    r_clamped = max(-0.999999, min(0.999999, r))
    z_r = math.atanh(r_clamped)
    se_z = 1.0 / math.sqrt(max(n - 3, 1))
    ci_lo = math.tanh(z_r - 1.96 * se_z)
    ci_hi = math.tanh(z_r + 1.96 * se_z)
    r2 = r * r
    return {
        "test_status": "computed",
        "design": "observational_correlational",
        "causal_inference_allowed": False,
        "test_name": test_name,
        "assumptions_checked": {
            "normality_ok": both_norm,
            "normality_details": [f"{col_x}: {nx_note}", f"{col_y}: {ny_note}"],
            "homoscedasticity_ok": True,
            "homoscedasticity_details": "bivariate association",
        },
        "statistic": round(r, 6),
        "df": n - 2,
        "p_value": round(p, 8),
        "effect_size": {
            "metric": "r_squared",
            "value": round(r2, 4),
            "direction": "positive" if r > 0 else "negative" if r < 0 else "none",
            "ci_95": [round(max(0.0, ci_lo ** 2 if ci_lo * ci_hi > 0 else 0.0), 4), round(max(ci_lo ** 2, ci_hi ** 2), 4)],
        },
        "confidence_interval": {
            "parameter": "correlation_coefficient",
            "estimate": round(r, 6),
            "ci_95_low": round(ci_lo, 6),
            "ci_95_high": round(ci_hi, 6),
            "interpretation_note": "95% CI for population correlation; association does not imply causation.",
        },
    }


def run_contingency_test(rows: list[dict[str, Any]], col_a: str, col_b: str) -> dict[str, Any]:
    pairs = [
        (str(r.get(col_a)).strip(), str(r.get(col_b)).strip())
        for r in rows
        if not is_missing(r.get(col_a)) and not is_missing(r.get(col_b))
    ]
    if len(pairs) < 4:
        return {"test_status": "cannot_compute", "reason": "contingency n < 4"}
    levels_a = sorted({a for a, _ in pairs})
    levels_b = sorted({b for _, b in pairs})
    if not (2 <= len(levels_a) <= 6 and 2 <= len(levels_b) <= 6):
        return {"test_status": "cannot_compute", "reason": "levels outside [2, 6]"}
    counts: dict[tuple[str, str], int] = {}
    for a, b in pairs:
        counts[(a, b)] = counts.get((a, b), 0) + 1
    n_tot = len(pairs)
    row_sums = {a: sum(counts.get((a, b), 0) for b in levels_b) for a in levels_a}
    col_sums = {b: sum(counts.get((a, b), 0) for a in levels_a) for b in levels_b}
    min_exp = min(row_sums[a] * col_sums[b] / n_tot for a in levels_a for b in levels_b)
    chi2 = sum(
        ((counts.get((a, b), 0) - (row_sums[a] * col_sums[b] / n_tot)) ** 2)
        / (row_sums[a] * col_sums[b] / n_tot)
        for a in levels_a for b in levels_b
        if row_sums[a] * col_sums[b] > 0
    )
    df_val = (len(levels_a) - 1) * (len(levels_b) - 1)
    if len(levels_a) == 2 and len(levels_b) == 2 and min_exp < 5.0:
        test_name = "fisher_exact_2x2"
        a11 = counts.get((levels_a[0], levels_b[0]), 0)
        a12 = counts.get((levels_a[0], levels_b[1]), 0)
        a21 = counts.get((levels_a[1], levels_b[0]), 0)
        a22 = counts.get((levels_a[1], levels_b[1]), 0)
        p = fisher_exact_2x2(a11, a12, a21, a22)
        stat = chi2
    else:
        test_name = "chi_square_independence"
        stat = chi2
        p = chi2_sf(chi2, df_val)

    k_min = max(1, min(len(levels_a) - 1, len(levels_b) - 1))
    v = math.sqrt(chi2 / (n_tot * k_min)) if n_tot > 0 else 0.0
    se_v = math.sqrt((1.0 - v * v) / max(n_tot - 1, 1)) if n_tot > 1 else 0.0
    ci_lo, ci_hi = max(0.0, v - 1.96 * se_v), min(1.0, v + 1.96 * se_v)
    return {
        "test_status": "computed",
        "design": "categorical_contingency",
        "causal_inference_allowed": False,
        "test_name": test_name,
        "groups_compared": levels_a,
        "group_count": len(levels_a),
        "assumptions_checked": {
            "normality_ok": True,
            "homoscedasticity_ok": True,
            "expected_min_count": round(min_exp, 3),
            "expected_count_ge_5": bool(min_exp >= 5.0),
        },
        "statistic": round(stat, 6),
        "df": df_val,
        "p_value": round(p, 8),
        "effect_size": {
            "metric": "cramers_v",
            "value": round(v, 4),
            "direction": "omnibus_non_directional",
            "ci_95": [round(ci_lo, 4), round(ci_hi, 4)],
        },
        "confidence_interval": {
            "parameter": "cramers_v",
            "estimate": round(v, 6),
            "ci_95_low": round(ci_lo, 6),
            "ci_95_high": round(ci_hi, 6),
            "interpretation_note": "95% CI for Cramer's V association strength.",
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


def load_data_dictionary(input_dir: Path, case_data: dict[str, Any]) -> dict[str, str]:
    units: dict[str, str] = {}
    for src_key in ("data_dictionary", "field_units", "units", "schema"):
        sec = case_data.get(src_key)
        if isinstance(sec, dict):
            for col, info in sec.items():
                if isinstance(info, str) and info.strip():
                    units[str(col)] = info.strip()
                elif isinstance(info, dict) and info.get("unit"):
                    units[str(col)] = str(info["unit"]).strip()
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name == "case.json":
            continue
        low = p.name.lower()
        if "dict" not in low and "schema" not in low:
            continue
        if p.suffix.lower() == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if isinstance(v, str) and v.strip():
                            units[str(k)] = v.strip()
                        elif isinstance(v, dict) and v.get("unit"):
                            units[str(k)] = str(v["unit"]).strip()
            except json.JSONDecodeError:
                pass
        elif p.suffix.lower() in (".csv", ".tsv"):
            delim = "\t" if p.suffix.lower() == ".tsv" else ","
            for row in csv.DictReader(p.read_text(encoding="utf-8", errors="replace").splitlines(), delimiter=delim):
                col = str(row.get("column") or row.get("field") or row.get("name") or "").strip()
                u = str(row.get("unit") or row.get("units") or "").strip()
                if col and u:
                    units[col] = u
    return units


def load_tables(input_dir: Path) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        low = p.name.lower()
        if "dict" in low or "schema" in low:
            continue
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            text = p.read_bytes().decode("utf-8-sig", errors="replace")
            delim = "\t" if suf == ".tsv" else ","
            rdr = csv.DictReader(text.splitlines(), delimiter=delim)
            tables.append({"source": rel, "table_name": p.stem, "headers": list(rdr.fieldnames or []), "rows": [dict(r) for r in rdr], "sqlite_dtypes": {}})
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
                tables.append({"source": rel, "table_name": p.stem, "headers": list(obj[0].keys()), "rows": obj, "sqlite_dtypes": {}})
    return tables


def analyze_table(tbl: dict[str, Any], dict_units: dict[str, str] | None = None) -> dict[str, Any]:
    headers: list[str] = tbl["headers"]
    raw_rows: list[dict[str, Any]] = tbl["rows"]
    dict_units = dict_units or {}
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
    sentinel_total = 0

    def _infer_unit(col_name: str) -> tuple[str, str]:
        if col_name in dict_units:
            return dict_units[col_name], "data_dictionary"
        m = UNIT_TOKEN_RE.search(col_name)
        if m:
            return (m.group(1) or m.group(2)).strip(), "column_header"
        for suf in ("_mg_kg", "_mg_l", "_ug_ml", "_mmhg", "_mpa", "_pct", "_ms", "_mm", "_kg"):
            if col_name.lower().endswith(suf):
                return suf.lstrip("_"), "column_suffix"
        return "unit_not_reported", "not_declared"

    for h in headers:
        vals = [r.get(h) for r in dedup_rows]
        miss = sum(1 for v in vals if is_missing(v))
        sentinel_total += sum(1 for v in vals if v is not None and str(v).strip() != "" and is_missing(v))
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
            "null_or_sentinel_count": miss,
            "zero_variance": zero_var,
        })

    pair_col = next(
        (c for c in headers if c not in num_cols and any(tok in c.lower() for tok in ("subject", "participant", "patient", "pair_id", "donor", "animal_id"))),
        None,
    )
    id_like = {c for c in cat_cols if c == pair_col or c.lower().endswith("_id") or c.lower() == "id"}

    tests: list[dict[str, Any]] = []
    skipped_tests: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []

    # 1. Group comparison tests (paired or independent 2-group / multi-group)
    for gcol in cat_cols:
        if gcol in id_like:
            continue
        uniques = {str(r.get(gcol)).strip() for r in dedup_rows if not is_missing(r.get(gcol))}
        if not (2 <= len(uniques) <= 10):
            continue
        for ncol in num_cols[:5]:
            grp_vals: dict[str, list[float]] = {}
            for r in dedup_rows:
                gv, nv = r.get(gcol), try_float(r.get(ncol))
                if not is_missing(gv) and nv is not None:
                    grp_vals.setdefault(str(gv).strip(), []).append(nv)
            valid_names = sorted(k for k, v in grp_vals.items() if len(v) >= 3)
            small_groups = sorted(k for k, v in grp_vals.items() if len(v) < 3)
            for sg in small_groups:
                sg_n = len(grp_vals[sg])
                skipped_tests.append({
                    "outcome": ncol,
                    "grouping_col": gcol,
                    "excluded_group": sg,
                    "n": sg_n,
                    "test_status": "cannot_compute",
                    "reason": "insufficient_sample_size_n_lt_3",
                })
                uncertainties.append({
                    "issue_type": "insufficient_sample_size_n_lt_3",
                    "description": f"Excluded group '{sg}' (n={sg_n}) from {ncol} ~ {gcol} comparison (n < 3).",
                })
            if len(valid_names) < 2:
                if not small_groups:
                    skipped_tests.append({
                        "outcome": ncol,
                        "grouping_col": gcol,
                        "test_status": "cannot_compute",
                        "reason": "insufficient_sample_size_n_lt_3",
                    })
                continue
            groups = [grp_vals[k] for k in valid_names]
            norm_checks = [check_normality(g) for g in groups]
            norm_ok = all(c[0] for c in norm_checks)
            var_ok, _, var_note = check_homoscedasticity(groups)
            paired_used = False
            if len(groups) == 2 and pair_col is not None:
                by_subj: dict[str, dict[str, float]] = {}
                for r in dedup_rows:
                    sid, gv, nv = r.get(pair_col), r.get(gcol), try_float(r.get(ncol))
                    if not is_missing(sid) and not is_missing(gv) and nv is not None:
                        gk = str(gv).strip()
                        if gk in valid_names:
                            by_subj.setdefault(str(sid).strip(), {})[gk] = nv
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
                    "assumptions_checked": t_res.get("assumptions_checked") or {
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
            else:
                reason = t_res.get("reason", "uncomputable")
                skipped_tests.append({"outcome": ncol, "grouping_col": gcol, "test_status": "cannot_compute", "reason": reason})
                uncertainties.append({
                    "issue_type": "uncomputable_test",
                    "description": f"Skipped {ncol} ~ {gcol}: {reason}.",
                })

    # 2. Bivariate continuous correlations (when >= 2 non-zero-variance numeric cols)
    active_num = [c for c in num_cols if not any(d["column"] == c and d["zero_variance"] for d in desc_stats)]
    for i in range(min(len(active_num), 4)):
        for j in range(i + 1, min(len(active_num), 4)):
            cx, cy = active_num[i], active_num[j]
            pairs = [(try_float(r.get(cx)), try_float(r.get(cy))) for r in dedup_rows]
            valid_xy = [(a, b) for a, b in pairs if a is not None and b is not None]
            if len(valid_xy) >= 4:
                c_res = run_correlation_test([a for a, _ in valid_xy], [b for _, b in valid_xy], cx, cy)
                if c_res.get("test_status") == "computed":
                    tests.append({
                        "test_id": f"T-{len(tests)+1:02d}",
                        "outcome": f"{cx} ~ {cy}",
                        "grouping_col": "bivariate_continuous",
                        "groups_compared": [cx, cy],
                        "group_count": 2,
                        "design": c_res["design"],
                        "causal_inference_allowed": False,
                        "test_name": c_res["test_name"],
                        "assumptions_checked": c_res["assumptions_checked"],
                        "statistic": c_res["statistic"],
                        "df": c_res["df"],
                        "p_value": c_res["p_value"],
                        "effect_size": c_res["effect_size"],
                        "confidence_interval": c_res["confidence_interval"],
                    })

    # 3. Categorical contingency tests (if >= 2 non-ID categorical cols with 2..6 levels)
    non_id_cats = [c for c in cat_cols if c not in id_like and 2 <= len({str(r.get(c)).strip() for r in dedup_rows if not is_missing(r.get(c))}) <= 6]
    for i in range(min(len(non_id_cats), 3)):
        for j in range(i + 1, min(len(non_id_cats), 3)):
            ca, cb = non_id_cats[i], non_id_cats[j]
            ct_res = run_contingency_test(dedup_rows, ca, cb)
            if ct_res.get("test_status") == "computed":
                tests.append({
                    "test_id": f"T-{len(tests)+1:02d}",
                    "outcome": cb,
                    "grouping_col": ca,
                    "groups_compared": ct_res["groups_compared"],
                    "group_count": ct_res["group_count"],
                    "design": ct_res["design"],
                    "causal_inference_allowed": False,
                    "test_name": ct_res["test_name"],
                    "assumptions_checked": ct_res["assumptions_checked"],
                    "statistic": ct_res["statistic"],
                    "df": ct_res["df"],
                    "p_value": ct_res["p_value"],
                    "effect_size": ct_res["effect_size"],
                    "confidence_interval": ct_res["confidence_interval"],
                })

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
        "sentinel_values_detected": sentinel_total,
        "database_field_audit": field_audit,
        "descriptive_statistics": desc_stats,
        "inferential_tests": tests,
        "skipped_or_uncomputable_tests": skipped_tests,
        "uncertainties": uncertainties,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run statistical pipeline for challenge-c0e1e220.")
    ap.add_argument("--input-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--md-out", required=False, type=Path)
    args = ap.parse_args()

    case_path = args.input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    dict_units = load_data_dictionary(args.input_dir, case_data)
    tables = load_tables(args.input_dir)
    analyzed = [analyze_table(t, dict_units) for t in tables]

    total_analytic = sum(t["analytic_rows"] for t in analyzed)
    total_skipped = sum(len(t["skipped_or_uncomputable_tests"]) for t in analyzed)
    all_uncertainties = [u for t in analyzed for u in t.get("uncertainties", [])]
    if not analyzed or total_analytic == 0:
        status = "cannot_determine"
    elif total_skipped > 0:
        status = "partial"
    else:
        status = "success"

    payload = {
        "case_id": case_data.get("case_id", ""),
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "environment": {
            "python_version": platform.python_version(),
            "math_backend": "pure_stdlib_betainc_gammaincc_erfc",
            "scipy_required": False,
            "seed": 42,
        },
        "table_count": len(analyzed),
        "tables": analyzed,
        "uncertainties": all_uncertainties,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Statistical Analysis Profile (`case_id={payload['case_id']}`)", ""]
        for t in analyzed:
            lines.append(f"## {t['source']} (raw={t['raw_rows']}, dups_removed={t['exact_duplicates_removed']}, analytic={t['analytic_rows']})")
            for it in t["inferential_tests"]:
                lines.append(f"- `{it['test_id']}` {it['outcome']} ~ {it['grouping_col']}: {it['test_name']} p={it['p_value']} p_adj={it['adjusted_p_value']} ({it['effect_size']['metric']}={it['effect_size']['value']})")
            lines.append("")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Analyzed {len(analyzed)} table(s) for case_id={payload['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
