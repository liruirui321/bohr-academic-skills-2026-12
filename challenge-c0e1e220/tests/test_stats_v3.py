#!/usr/bin/env python3
"""Unit & regression tests for challenge-c0e1e220 V3 pure-stdlib upgrades."""

from __future__ import annotations

import csv
import json
import math
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from run_stats_pipeline import (  # noqa: E402
    analyze_table,
    betainc,
    chi2_sf,
    f_sf,
    fisher_exact_2x2,
    student_t_crit,
    student_t_sf,
)
from validate_stats_output import validate  # noqa: E402


def test_pure_stdlib_math_accuracy() -> None:
    """Verify pure-Python betainc, student_t_sf, student_t_crit, f_sf, chi2_sf, and fisher_exact_2x2."""
    # Student-t df=10, t=2.228139 -> two-tailed p ~= 0.05
    assert math.isclose(student_t_sf(2.22813885, 10), 0.05, abs_tol=1e-5)
    assert math.isclose(student_t_crit(10, 0.05), 2.22813885, abs_tol=1e-4)
    # F(2, 12) at 3.8853 -> p ~= 0.05
    assert math.isclose(f_sf(3.885294, 2, 12), 0.05, abs_tol=1e-5)
    # Chi2(2) at 5.991465 -> p ~= 0.05
    assert math.isclose(chi2_sf(5.9914645, 2), 0.05, abs_tol=1e-5)
    # Fisher 2x2 [[8, 2], [1, 5]] -> p ~= 0.034965
    assert math.isclose(fisher_exact_2x2(8, 2, 1, 5), 0.03496503, abs_tol=1e-5)
    assert 0.0 <= betainc(2.0, 3.0, 0.4) <= 1.0


def test_skewed_routes_to_mann_whitney_and_spearman(tmp_path: Path) -> None:
    """Skewed groups route to Mann-Whitney U and Spearman rho without scipy."""
    inp = tmp_path / "in"
    inp.mkdir()
    with (inp / "skew.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["group", "marker", "biomarker_b"])
        for v, b in [(1.0, 10.0), (1.1, 11.0), (1.2, 12.0), (1.3, 13.0), (1.4, 14.0), (50.0, 500.0)]:
            w.writerow(["A", v, b])
        for v, b in [(5.0, 20.0), (5.2, 21.0), (5.5, 22.0), (5.8, 23.0), (6.0, 24.0), (95.0, 900.0)]:
            w.writerow(["B", v, b])
    (inp / "case.json").write_text(json.dumps({"case_id": "SKEW-1"}), encoding="utf-8")
    ana_p = tmp_path / "ana.json"
    rc = subprocess.run([sys.executable, "-B", str(SCRIPTS / "run_stats_pipeline.py"), "--input-dir", str(inp), "--out", str(ana_p)], check=False).returncode
    assert rc == 0
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    assert ana["status"] == "success"
    tests = ana["tables"][0]["inferential_tests"]
    names = {t["test_name"] for t in tests}
    assert "mann_whitney_u" in names
    assert "spearman_rho" in names
    corr_t = next(t for t in tests if t["test_name"] == "spearman_rho")
    assert corr_t["causal_inference_allowed"] is False
    assert corr_t["effect_size"]["metric"] == "r_squared"
    assert all("adjusted_p_value" in t for t in tests)


def test_paired_sqlite_units_and_contingency_fisher(tmp_path: Path) -> None:
    """SQLite PRAGMA + data_dictionary units + paired design + 2x2 Fisher exact."""
    inp, out = tmp_path / "in2", tmp_path / "out2"
    inp.mkdir(); out.mkdir()
    db_p = inp / "clinical.sqlite"
    con = sqlite3.connect(db_p)
    con.execute("CREATE TABLE trial (subject_id TEXT, arm TEXT, sex TEXT, responder TEXT, [sbp (mmHg)] REAL)")
    rows = [
        ("S1", "pre", "F", "yes", 142.0), ("S1", "post", "F", "yes", 128.0),
        ("S2", "pre", "F", "yes", 148.0), ("S2", "post", "F", "yes", 131.0),
        ("S3", "pre", "M", "no", 139.0), ("S3", "post", "M", "no", 124.0),
        ("S4", "pre", "M", "no", 152.0), ("S4", "post", "M", "no", 134.0),
        ("S5", "pre", "F", "yes", -999.0), ("S5", "post", "F", "yes", 130.0),
    ]
    con.executemany("INSERT INTO trial VALUES (?, ?, ?, ?, ?)", rows)
    con.commit()
    con.close()

    (inp / "case.json").write_text(json.dumps({
        "case_id": "CLIN-PAIRED",
        "data_dictionary": {"sbp (mmHg)": "mmHg"},
        "output_contract": {"result_json": {"required": True, "type": "path", "value": "result.json"}},
    }), encoding="utf-8")
    ana_p = tmp_path / "ana2.json"
    subprocess.run([sys.executable, "-B", str(SCRIPTS / "run_stats_pipeline.py"), "--input-dir", str(inp), "--out", str(ana_p)], check=True)
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    t0 = ana["tables"][0]
    audit = {c["column"]: c for c in t0["database_field_audit"]}
    assert audit["sbp (mmHg)"]["declared_unit"] == "mmHg"
    assert audit["sbp (mmHg)"]["null_or_sentinel_count"] == 1
    assert audit["arm"]["declared_unit"] == "unit_not_reported"
    tnames = {t["test_name"] for t in t0["inferential_tests"]}
    assert "paired_t_test" in tnames
    assert "fisher_exact_2x2" in tnames


def test_multigroup_zero_var_guard_and_non_deadlocking_validator(tmp_path: Path) -> None:
    """Zero-variance group emits cannot_compute; validator exits 0 on warnings and blocks causal overclaims."""
    inp, out = tmp_path / "in3", tmp_path / "out3"
    inp.mkdir(); out.mkdir()
    (inp / "const.csv").write_text("id,arm,score\n1,A,5\n2,A,5\n3,A,5\n4,B,5\n5,B,5\n6,B,5\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "ZV-1"}), encoding="utf-8")
    ana_p = tmp_path / "ana3.json"
    subprocess.run([sys.executable, "-B", str(SCRIPTS / "run_stats_pipeline.py"), "--input-dir", str(inp), "--out", str(ana_p)], check=True)
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    assert ana["status"] == "partial"
    assert len(ana["tables"][0]["skipped_or_uncomputable_tests"]) == 1

    # Warnings-only result (k>=3 without post_hoc_comparisons) still exits 0 (non-deadlocking)
    (out / "result.json").write_text(json.dumps({
        "case_id": "ZV-1",
        "status": "partial",
        "status_reason": "Zero variance prevents t-test.",
        "result": {
            "descriptive_statistics": ana["tables"][0]["descriptive_statistics"],
            "inferential_tests": [{
                "test_id": "T-1",
                "group_count": 3,
                "test_name": "one_way_anova",
                "assumptions_checked": {"normality_ok": True, "homoscedasticity_ok": True},
                "p_value": 0.25,
                "effect_size": {"metric": "eta_squared", "value": 0.05},
                "confidence_interval": {"estimate": 5.0, "ci_95_low": 4.5, "ci_95_high": 5.5},
            }],
            "interpretation_summary": {"note": "Association does not prove causality."},
        },
        "evidence": [{"source_document_id": "const.csv", "locator": "row 1", "verbatim_excerpt": "A,5"}],
        "uncertainties": [{"issue_type": "zero_variance", "description": "Zero variance in both arms."}],
    }), encoding="utf-8")
    rep = validate(inp / "case.json", ana_p, out, inp)
    assert rep["valid"] is True and len(rep["warnings"]) >= 1

    # Direct causal claim fails validation
    bad = json.loads((out / "result.json").read_text(encoding="utf-8"))
    bad["result"]["interpretation_summary"]["note"] = "This directly causes the effect and proves causality."
    (out / "result.json").write_text(json.dumps(bad), encoding="utf-8")
    rep_bad = validate(inp / "case.json", ana_p, out, inp)
    assert rep_bad["valid"] is False


def test_round3_small_group_negated_overclaims_and_multitable_parity(tmp_path: Path) -> None:
    """Round 3: n<3 group logged -> status='partial'; negated causal clauses pass; shared col parity."""
    inp, out = tmp_path / "in4", tmp_path / "out4"
    inp.mkdir(); out.mkdir()
    with (inp / "t1.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["arm", "score"])
        for v in [10, 11, 12, 11]:
            w.writerow(["Ctrl", v])
        for v in [20, 21, 22, 21]:
            w.writerow(["Trt", v])
        for v in [15, 16]:
            w.writerow(["TinyPilot", v])
    with (inp / "t2.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["arm", "score"])
        for v in [100, 110, 120, 130, 140, 150, 160]:
            w.writerow(["CohortX", v])
    (inp / "case.json").write_text(json.dumps({"case_id": "R3-MULTI"}), encoding="utf-8")
    ana_p = tmp_path / "ana4.json"
    subprocess.run([sys.executable, "-B", str(SCRIPTS / "run_stats_pipeline.py"), "--input-dir", str(inp), "--out", str(ana_p)], check=True)
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    assert ana["status"] == "partial"
    t1_skips = ana["tables"][0]["skipped_or_uncomputable_tests"]
    assert any(s.get("excluded_group") == "TinyPilot" and s.get("reason") == "insufficient_sample_size_n_lt_3" for s in t1_skips)
    assert any(u.get("issue_type") == "insufficient_sample_size_n_lt_3" for u in ana["uncertainties"])

    all_desc = [d for t in ana["tables"] for d in t["descriptive_statistics"]]
    all_tests = [it for t in ana["tables"] for it in t["inferential_tests"]]
    for negated in (
        "Correlation cannot be used to prove causality.",
        "Correlation does not  prove causality.",
    ):
        (out / "result.json").write_text(json.dumps({
            "case_id": "R3-MULTI",
            "status": "partial",
            "status_reason": negated,
            "result": {
                "descriptive_statistics": all_desc,
                "inferential_tests": all_tests,
            },
            "evidence": [{"source_document_id": "t1.csv", "locator": "row 1", "verbatim_excerpt": "TinyPilot"}],
            "uncertainties": ana["uncertainties"],
        }), encoding="utf-8")
        rep = validate(inp / "case.json", ana_p, out, inp)
        assert rep["valid"] is True, f"Failed for negated={negated!r}: {rep}"

    for pos in ("Higher score directly causes recovery.", "This result proves causality."):
        bad = json.loads((out / "result.json").read_text(encoding="utf-8"))
        bad["status_reason"] = pos
        (out / "result.json").write_text(json.dumps(bad), encoding="utf-8")
        assert validate(inp / "case.json", ana_p, out, inp)["valid"] is False

