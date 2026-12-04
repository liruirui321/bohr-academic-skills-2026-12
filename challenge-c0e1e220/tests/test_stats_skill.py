#!/usr/bin/env python3
"""
Unit, pure-stdlib precision, positive (SQLite/CSV/correlation/post-hoc/missing case.json),
critical-fail (exit 1), advisory-warning (exit 0), and Harbor compliance tests for challenge-c0e1e220 (v2.0.0).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_stats_skill.py
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PIPELINE = SKILL_DIR / "scripts" / "run_stats_pipeline.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_stats_output.py"
EXPECTED_GH_URL = "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-c0e1e220"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total_bytes = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx", ".git")), f"Forbidden: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {rel}"
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    line_count = len(skill_text.splitlines())
    assert 100 <= line_count <= 200, f"SKILL.md line count {line_count} outside [100, 200]"
    fm = re.match(r"^---\n(.*?)\n---", skill_text, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version: 2.0.0", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("test-selection-rules.json", "config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0] == EXPECTED_GH_URL, f"Unexpected GITHUB_URL.txt: {gh}"


def test_pure_stdlib_betainc_precision() -> None:
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("run_stats_pipeline", PIPELINE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    try:
        from scipy import stats as sp_stats  # type: ignore
    except ImportError:
        sp_stats = None

    if sp_stats is not None:
        for t_val, df in [(2.345, 3.0), (1.98, 14.37), (3.14159, 45.0), (0.5, 120.0)]:
            p_std = mod.two_tailed_t_p(t_val, df)
            p_sp = float(2.0 * sp_stats.t.sf(abs(t_val), df))
            assert abs(p_std - p_sp) < 1e-8, f"t_p mismatch: {p_std} vs {p_sp}"
            tc_std = mod.t_crit(df, 0.05)
            tc_sp = float(sp_stats.t.ppf(0.975, df))
            assert abs(tc_std - tc_sp) < 1e-7, f"t_crit mismatch: {tc_std} vs {tc_sp}"

        for f_val, dfn, dfd in [(4.2, 2.0, 18.0), (1.75, 5.0, 95.0), (12.8, 3.0, 27.0)]:
            fp_std = mod.f_sf(f_val, dfn, dfd)
            fp_sp = float(sp_stats.f.sf(f_val, dfn, dfd))
            assert abs(fp_std - fp_sp) < 1e-8, f"f_sf mismatch: {fp_std} vs {fp_sp}"

        for x_val, df in [(0.45, 1), (5.99, 2), (11.34, 4), (24.5, 9)]:
            cp_std = mod.chi2_sf(x_val, df)
            cp_sp = float(sp_stats.chi2.sf(x_val, df))
            assert abs(cp_std - cp_sp) < 1e-8, f"chi2_sf mismatch: {cp_std} vs {cp_sp}"


def test_positive_sqlite_csv_and_missing_case() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        # 1) SQLite with 3 arms, duplicate, sentinel -999, zero-var column, and covariate
        db_path = in_dir / "assay.sqlite"
        conn = sqlite3.connect(str(db_path))
        conn.execute("CREATE TABLE readings (sample_id TEXT, arm TEXT, cohort TEXT, response REAL, covariate REAL, const_flag REAL)")
        rows = [
            ("S1", "Ctrl", "A", 10.1, 1.0, 1.0), ("S2", "Ctrl", "A", 10.4, 1.1, 1.0),
            ("S3", "Ctrl", "B", 9.8, 0.9, 1.0), ("S4", "Ctrl", "B", 10.2, 1.0, 1.0),
            ("S4", "Ctrl", "B", 10.2, 1.0, 1.0),  # exact duplicate
            ("S5", "Low", "A", 14.0, 1.5, 1.0), ("S6", "Low", "A", 14.5, 1.6, 1.0),
            ("S7", "Low", "B", 13.8, 1.4, 1.0), ("S8", "Low", "B", 14.2, 1.5, 1.0),
            ("S9", "High", "A", 19.1, 2.0, 1.0), ("S10", "High", "B", 19.5, 2.1, 1.0),
            ("S11", "High", "B", 18.9, 1.9, 1.0), ("S12", "High", "B", -999.0, 2.0, 1.0),
        ]
        for r in rows:
            conn.execute("INSERT INTO readings VALUES (?, ?, ?, ?, ?, ?)", r)
        conn.commit()
        conn.close()

        # 2) CSV table with sentinels (NA, ND, <LOD) & IQR outlier
        csv_lines = [
            "subject_id,treatment,biomarker_x,biomarker_y",
            "P1,Placebo,5.1,10.2",
            "P2,Placebo,5.3,10.5",
            "P3,Placebo,4.9,9.8",
            "P4,Placebo,NA,10.1",
            "P5,Active,8.2,16.4",
            "P6,Active,8.5,17.1",
            "P7,Active,<LOD,16.0",
            "P8,Active,25.0,ND",  # outlier in biomarker_x, ND in biomarker_y
        ]
        (in_dir / "cohort.csv").write_text("\n".join(csv_lines), encoding="utf-8")

        # 3) Data dictionary (.md) with units for response & biomarker_x only
        (in_dir / "data_dictionary.md").write_text(
            "| column | unit | description |\n| --- | --- | --- |\n| response | mg/dL | Primary response |\n| biomarker_x | uM | Serum marker |\n",
            encoding="utf-8",
        )

        # 4) Test auto-discovery WITHOUT case.json first
        t0_time = time.monotonic()
        p_nocase = run_py(PIPELINE, ["--out", str(tmp / "work" / "stats_analysis.json")], cwd=tmp)
        elapsed = time.monotonic() - t0_time
        assert p_nocase.returncode == 0, p_nocase.stderr
        assert elapsed < 2.0, f"Pipeline exceeded 2s budget: {elapsed:.2f}s"

        ana = json.loads((tmp / "work" / "stats_analysis.json").read_text(encoding="utf-8"))
        assert ana["case_json_found"] is False
        assert ana["table_count"] == 2
        t_sql = next(t for t in ana["tables"] if "assay.sqlite" in t["source"])
        assert t_sql["exact_duplicates_removed"] == 1
        assert t_sql["analytic_rows"] == 12
        assert "const_flag" in t_sql["zero_variance_columns"]
        assert t_sql["units"]["response"] == "mg/dL"
        assert t_sql["units"]["covariate"] == "unit_not_reported"

        # Check omnibus + post-hoc + correlation + chi-square presence
        group_tests = [it for it in t_sql["inferential_tests"] if it.get("test_category") == "group_comparison"]
        corr_tests = [it for it in t_sql["inferential_tests"] if it.get("test_category") == "bivariate_correlation"]
        cat_tests = [it for it in t_sql["inferential_tests"] if it.get("test_category") == "categorical_association"]
        assert any(it["group_count"] == 3 and it["p_value"] < 0.05 and len(it.get("post_hoc_tests", [])) == 3 for it in group_tests)
        assert len(corr_tests) >= 1 and "r_squared" in corr_tests[0]["effect_size"]
        assert len(cat_tests) >= 1 and cat_tests[0]["effect_size"]["metric"] == "cramers_v"

        # Missing case.json validator check -> exit 0
        (out_dir / "result.json").write_text(json.dumps({
            "status": "success",
            "status_reason": "Completed without case.json.",
            "result": {"descriptive_statistics": t_sql["descriptive_statistics"], "inferential_tests": t_sql["inferential_tests"]},
            "evidence": [{"element_id": "EV1", "source_document_id": "assay.sqlite", "locator": "readings", "verbatim_excerpt": "High"}],
            "uncertainties": [],
        }), encoding="utf-8")
        v_nocase = run_py(VALIDATOR, [], cwd=tmp)
        assert v_nocase.returncode == 0, v_nocase.stdout + v_nocase.stderr

        # Now add case.json with dynamic output_contract (path + field)
        case_payload = {
            "case_id": "SYN-STAT-V2",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "summary_md": {"type": "path", "required": True, "value": "summary.md"},
                "interpretation_summary": {"type": "object", "required": True},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (out_dir / "summary.md").write_text("# Summary\nAll analyses completed.\n", encoding="utf-8")

        valid_result = {
            "case_id": "SYN-STAT-V2",
            "status": "success",
            "status_reason": "Removed 1 exact duplicate, preserved sentinels, and ran assumption-checked tests.",
            "result": {
                "data_hygiene_summary": {"raw_rows": 13, "exact_duplicates_removed": 1, "analytic_rows": 12},
                "descriptive_statistics": t_sql["descriptive_statistics"],
                "inferential_tests": t_sql["inferential_tests"],
                "interpretation_summary": {"note": "Significant between-arm differences with large effect sizes; observational design precludes causal proof."},
                "reproducibility": ana["environment"],
            },
            "evidence": [{"element_id": "EV1", "source_document_id": "assay.sqlite", "locator": "table:readings", "verbatim_excerpt": "High"}],
            "uncertainties": [{"issue_type": "sentinel_excluded", "description": "S12 response=-999 treated as missing."}],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(tmp / "work" / "stats_analysis.json"), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        v_rep = json.loads(vp.stdout)
        assert v_rep["valid"] is True and v_rep["critical_errors"] == [] and v_rep["warnings"] == []

        # --- CRITICAL FAILS (must exit 1) ---
        def expect_critical(name: str, action) -> None:
            bad = json.loads(json.dumps(valid_result))
            action(bad)
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(tmp / "work" / "stats_analysis.json"), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical check '{name}' unexpectedly exited 0: {v.stdout}"
            rep = json.loads(v.stdout)
            assert rep["valid"] is False and len(rep["critical_errors"]) >= 1
            # restore summary.md & result.json
            (out_dir / "summary.md").write_text("# Summary\nAll analyses completed.\n", encoding="utf-8")

        expect_critical("C1_wrong_case_id", lambda d: (d.__setitem__("case_id", "WRONG"), (out_dir / "result.json").write_text(json.dumps(d), encoding="utf-8")))
        expect_critical("C2_empty_result", lambda d: (d.__setitem__("result", {}), (out_dir / "result.json").write_text(json.dumps(d), encoding="utf-8")))
        expect_critical("C3_placeholder_todo", lambda d: (d["result"]["interpretation_summary"].__setitem__("note", "TODO fill later"), (out_dir / "result.json").write_text(json.dumps(d), encoding="utf-8")))
        expect_critical("C4_missing_contract_field", lambda d: (d["result"].pop("interpretation_summary"), (out_dir / "result.json").write_text(json.dumps(d), encoding="utf-8")))
        expect_critical("C5_missing_contract_file", lambda d: ((out_dir / "result.json").write_text(json.dumps(d), encoding="utf-8"), (out_dir / "summary.md").unlink()))
        expect_critical("C6_invalid_json", lambda _d: (out_dir / "result.json").write_text("{bad json", encoding="utf-8"))

        # --- ADVISORY WARNINGS (must exit 0 + populate warnings[]) ---
        def expect_warning(name: str, mutator) -> None:
            adv = json.loads(json.dumps(valid_result))
            mutator(adv)
            (out_dir / "result.json").write_text(json.dumps(adv, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(tmp / "work" / "stats_analysis.json"), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Advisory check '{name}' deadlocked with exit {v.returncode}: {v.stdout}"
            rep = json.loads(v.stdout)
            assert rep["valid"] is True and rep["critical_errors"] == [] and len(rep["warnings"]) >= 1, f"Expected warning for '{name}': {rep}"

        expect_warning("W1_bad_status", lambda d: d.__setitem__("status", "ok"))
        expect_warning("W2_3group_misused_t_test", lambda d: d["result"]["inferential_tests"][0].__setitem__("test_name", "two_sample_t_test"))
        expect_warning("W3_missing_assumption_check", lambda d: d["result"]["inferential_tests"][0].pop("assumptions_checked"))
        expect_warning("W4_missing_multiple_test_adj", lambda d: d["result"]["inferential_tests"][0].pop("adjusted_p_value"))
        expect_warning("W5_missing_effect_size", lambda d: d["result"]["inferential_tests"][0].pop("effect_size"))
        expect_warning("W6_ci_ordering_broken", lambda d: d["result"]["inferential_tests"][0]["confidence_interval"].__setitem__("ci_95_low", 9999.0))
        expect_warning("W7_descriptive_n_tampered", lambda d: d["result"]["descriptive_statistics"][0].__setitem__("n", 99))
        expect_warning("W8_proves_efficacy_overclaim", lambda d: d["result"]["interpretation_summary"].__setitem__("note", "p < 0.05 proves efficacy of High dose."))
        expect_warning("W9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Nonexistent SQLite column xyz"))

        print("ALL challenge-c0e1e220 V2 TESTS PASSED (Harbor + Pure-Stdlib Betainc + Positive/Missing-Case + 6 Critical + 9 Advisory Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_pure_stdlib_betainc_precision()
    test_positive_sqlite_csv_and_missing_case()
