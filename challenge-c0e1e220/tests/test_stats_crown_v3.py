import csv
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from run_stats_pipeline import analyze_table, load_tables  # noqa: E402
from validate_stats_output import validate  # noqa: E402


def test_case1_sqlite_units_sentinel_and_paired_routing(tmp_path: Path) -> None:
    """Case 1: SQLite schema audit + -999 sentinel + paired subject_id routes to paired test."""
    inp, out = tmp_path / "in1", tmp_path / "out1"
    inp.mkdir(); out.mkdir()

    db_p = inp / "trial.sqlite"
    con = sqlite3.connect(db_p)
    con.execute("CREATE TABLE bp_trial (subject_id TEXT, phase TEXT, sbp_mmHg REAL)")
    # Wait: use explicit (mmHg) unit in col name too
    con.execute("DROP TABLE bp_trial")
    con.execute("CREATE TABLE bp_trial (subject_id TEXT, phase TEXT, [sbp (mmHg)] REAL)")
    rows = [
        ("S1", "pre", 142.0), ("S1", "post", 128.0),
        ("S2", "pre", 148.0), ("S2", "post", 131.0),
        ("S3", "pre", 139.0), ("S3", "post", 124.0),
        ("S4", "pre", 152.0), ("S4", "post", 134.0),
        ("S5", "pre", -999.0), ("S5", "post", 130.0),
    ]
    con.executemany("INSERT INTO bp_trial VALUES (?, ?, ?)", rows)
    con.commit()
    con.close()

    (inp / "case.json").write_text(json.dumps({
        "case_id": "stats_c1",
        "output_contract": {"result_json": {"required": True, "type": "path", "value": "result.json"}},
    }), encoding="utf-8")

    analysis_p = tmp_path / "stats_analysis.json"
    cleaned_p = out / "cleaned_table.csv"
    plot_p = out / "diagnostic_plot.svg"
    rc = subprocess.run([
        sys.executable, str(SCRIPTS / "run_stats_pipeline.py"),
        "--input-dir", str(inp),
        "--out", str(analysis_p),
        "--cleaned-csv-out", str(cleaned_p),
        "--plot-out", str(plot_p),
    ], check=True).returncode
    assert rc == 0
    assert cleaned_p.exists() and plot_p.exists()
    ap = json.loads(analysis_p.read_text(encoding="utf-8"))
    t0 = ap["tables"][0]
    audit = {c["column"]: c for c in t0["database_field_audit"]}
    assert audit["sbp (mmHg)"]["declared_unit"] == "mmHg"
    assert audit["sbp (mmHg)"]["null_count"] == 1
    assert any(it["paired_design"] and "paired" in it["test_name"] or "wilcoxon" in it["test_name"] for it in t0["inferential_tests"])


def test_case2_multigroup_posthoc_and_cleaned_csv_parity(tmp_path: Path) -> None:
    """Case 2: k>=3 group analysis generates Holm post_hoc_comparisons and matches cleaned_table.csv."""
    inp, out = tmp_path / "in2", tmp_path / "out2"
    inp.mkdir(); out.mkdir()

    csv_p = inp / "dose.csv"
    with csv_p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["arm", "score"])
        for grp, vals in [("placebo", [10, 11, 9, 12]), ("low", [14, 15, 13, 16]), ("high", [22, 23, 21, 24])]:
            for v in vals:
                w.writerow([grp, v])

    (inp / "case.json").write_text(json.dumps({"case_id": "stats_c2"}), encoding="utf-8")
    analysis_p = tmp_path / "stats_analysis.json"
    cleaned_p = out / "cleaned_table.csv"
    subprocess.run([
        sys.executable, str(SCRIPTS / "run_stats_pipeline.py"),
        "--input-dir", str(inp),
        "--out", str(analysis_p),
        "--cleaned-csv-out", str(cleaned_p),
    ], check=True)
    ap = json.loads(analysis_p.read_text(encoding="utf-8"))
    t0 = ap["tables"][0]
    it0 = t0["inferential_tests"][0]
    assert it0["group_count"] == 3
    assert len(it0.get("post_hoc_comparisons", [])) == 3
    assert all("adjusted_p_value" in ph for ph in it0["post_hoc_comparisons"])

    res = {
        "case_id": "stats_c2",
        "status": "success",
        "status_reason": "3-arm dose comparison completed.",
        "result": {
            "descriptive_statistics": t0["descriptive_statistics"],
            "inferential_tests": t0["inferential_tests"],
            "interpretation_summary": {
                "per_conclusion": [{"test_id": it0["test_id"], "conclusion": "High dose higher than placebo", "human_review_required": False}],
            },
        },
        "evidence": [{"source_document_id": "dose.csv", "locator": "row 1", "verbatim_excerpt": "placebo,10"}],
        "uncertainties": [],
    }
    (out / "result.json").write_text(json.dumps(res), encoding="utf-8")
    rep = validate(inp / "case.json", analysis_p, out, inp)
    assert rep["valid"], rep


def test_case3_overclaim_and_missing_posthoc_rejected(tmp_path: Path) -> None:
    """Case 3: Validator rejects k>=3 missing post-hoc AND rejects 'proves efficacy' overclaim."""
    inp, out = tmp_path / "in3", tmp_path / "out3"
    inp.mkdir(); out.mkdir()
    (inp / "data.csv").write_text("arm,score\nA,1\nB,2\nC,3\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "stats_c3"}), encoding="utf-8")
    (out / "result.json").write_text(json.dumps({
        "case_id": "stats_c3",
        "status": "success",
        "status_reason": "This result proves efficacy of drug C.",
        "result": {
            "inferential_tests": [{
                "test_id": "T-01",
                "group_count": 3,
                "test_name": "one_way_anova",
                "assumptions_checked": {"normality_ok": True, "homoscedasticity_ok": True},
                "p_value": 0.01,
                "effect_size": {"metric": "eta_squared", "value": 0.4},
                "confidence_interval": {"estimate": 0.4, "ci_95_low": 0.1, "ci_95_high": 0.7},
            }],
        },
        "evidence": [{"source_document_id": "data.csv", "locator": "row 1", "verbatim_excerpt": "A,1"}],
        "uncertainties": [],
    }), encoding="utf-8")
    rep = validate(inp / "case.json", None, out, inp)
    assert not rep["valid"]
    assert any("overclaim" in e for e in rep["errors"])
    assert any("post_hoc_comparisons" in e for e in rep["errors"])
