#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-c0e1e220.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_stats_skill.py
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PIPELINE = SKILL_DIR / "scripts" / "run_stats_pipeline.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_stats_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total_bytes = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {rel}"
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("test-selection-rules.json", "config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-c0e1e220")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        db_path = in_dir / "assay.sqlite"
        conn = sqlite3.connect(str(db_path))
        conn.execute("CREATE TABLE readings (sample_id TEXT, arm TEXT, response REAL, covariate REAL)")
        rows = [
            ("S1", "Ctrl", 10.1, 1.0), ("S2", "Ctrl", 10.4, 1.1), ("S3", "Ctrl", 9.8, 0.9), ("S4", "Ctrl", 10.2, 1.0),
            ("S4", "Ctrl", 10.2, 1.0),  # exact duplicate
            ("S5", "Low", 14.0, 1.5), ("S6", "Low", 14.5, 1.6), ("S7", "Low", 13.8, 1.4), ("S8", "Low", 14.2, 1.5),
            ("S9", "High", 19.1, 2.0), ("S10", "High", 19.5, 2.1), ("S11", "High", 18.9, 1.9), ("S12", "High", -999.0, 2.0),
        ]
        for r in rows:
            conn.execute("INSERT INTO readings VALUES (?, ?, ?, ?)", r)
        conn.commit()
        conn.close()

        case_payload = {
            "case_id": "SYN-STAT-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Compare response and covariate across arm in assay.sqlite.", encoding="utf-8")

        ana_path = tmp / "stats_analysis.json"
        p = run_py(PIPELINE, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        t0 = ana["tables"][0]
        assert t0["exact_duplicates_removed"] == 1
        assert t0["analytic_rows"] == 12
        assert len(t0["inferential_tests"]) == 2
        assert all("adjusted_p_value" in it for it in t0["inferential_tests"])
        resp_desc = next(d for d in t0["descriptive_statistics"] if d["column"] == "response")
        assert resp_desc["n"] == 11 and resp_desc["missing_count"] == 1

        valid_result = {
            "case_id": "SYN-STAT-UNIT",
            "status": "success",
            "status_reason": "Removed 1 exact duplicate, treated -999 as missing, and ran assumption-checked tests with Holm adjustment.",
            "result": {
                "data_hygiene_summary": {"raw_rows": 13, "exact_duplicates_removed": 1, "analytic_rows": 12},
                "descriptive_statistics": t0["descriptive_statistics"],
                "inferential_tests": t0["inferential_tests"],
                "interpretation_summary": {"note": "Significant between-arm differences observed with large effect sizes; observational scope precludes causal proof."},
                "reproducibility": ana["environment"],
            },
            "evidence": [
                {"element_id": "EV1", "source_document_id": "assay.sqlite", "locator": "table:readings", "verbatim_excerpt": "High"}
            ],
            "uncertainties": [
                {"issue_type": "sentinel_excluded", "description": "S12 response=-999 treated as missing rather than 0."}
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "ok"))
        expect_fail("N3_3group_misused_t_test", lambda d: d["result"]["inferential_tests"][0].__setitem__("test_name", "two_sample_t_test"))
        expect_fail("N4_missing_assumption_check", lambda d: d["result"]["inferential_tests"][0].pop("assumptions_checked"))
        expect_fail("N5_missing_multiple_test_adj", lambda d: d["result"]["inferential_tests"][0].pop("adjusted_p_value"))
        expect_fail("N6_missing_effect_size", lambda d: d["result"]["inferential_tests"][0].pop("effect_size"))
        expect_fail("N7_ci_ordering_broken", lambda d: d["result"]["inferential_tests"][0]["confidence_interval"].__setitem__("ci_95_low", 9999.0))
        expect_fail("N8_descriptive_n_tampered", lambda d: d["result"]["descriptive_statistics"][0].__setitem__("n", 99))
        expect_fail("N9_proves_efficacy_overclaim", lambda d: d["result"]["interpretation_summary"].__setitem__("note", "p < 0.05 proves efficacy of High dose."))
        expect_fail("N10_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Nonexistent SQLite column xyz"))

        print("ALL challenge-c0e1e220 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
