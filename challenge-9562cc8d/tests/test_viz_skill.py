#!/usr/bin/env python3
"""
Unit, Harbor compliance, visual QC, critical-fail, and advisory-warning tests
for challenge-9562cc8d (V2).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B submissions/challenge-9562cc8d/tests/test_viz_skill.py
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
PROFILER = SCRIPTS_DIR / "inspect_and_profile_viz.py"
AUDITOR = SCRIPTS_DIR / "render_and_audit_figure.py"
VALIDATOR = SCRIPTS_DIR / "validate_viz_output.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
        check=False,
    )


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

    skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    skill_lines = skill_text.splitlines()
    assert 100 <= len(skill_lines) <= 200, f"SKILL.md line count {len(skill_lines)} outside [100, 200]"
    fm = re.match(r"^---\n(.*?)\n---", skill_text, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version: 2.0.0", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("palette-and-journal-specs.json", "config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-9562cc8d"]


def render_synthetic_plot(db_path: Path, out_dir: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT grp, yield_mpa FROM measurements ORDER BY grp").fetchall()
    conn.close()
    groups: dict[str, list[float]] = {}
    for g, v in rows:
        groups.setdefault(g, []).append(float(v))

    labels = sorted(groups.keys())
    means = [sum(groups[g]) / len(groups[g]) for g in labels]
    sds = [
        (sum((x - m) ** 2 for x in groups[g]) / (len(groups[g]) - 1)) ** 0.5
        for g, m in zip(labels, means)
    ]
    colors = ["#94A3B8", "#3C5488", "#E64B35"]
    fig, ax = plt.subplots(figsize=(3.5, 2.8), dpi=300)
    ax.bar(labels, means, yerr=sds, capsize=4, color=colors[:len(labels)], alpha=0.85, edgecolor="#1E293B", linewidth=0.75)
    for idx, g in enumerate(labels):
        ax.scatter([idx] * len(groups[g]), groups[g], color="#1E293B", s=16, zorder=3)
    ax.set_ylim(0, max(means) + max(sds) + 12)
    ax.set_ylabel("Compressive Yield (MPa)")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    fig.savefig(out_dir / "figure1.png", dpi=300, bbox_inches="tight", pad_inches=0.06)
    fig.savefig(out_dir / "figure1.svg", bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)


def test_positive_sqlite_and_non_deadlocking_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        db_path = in_dir / "alloy.sqlite"
        conn = sqlite3.connect(str(db_path))
        conn.execute("CREATE TABLE samples (sample_id INTEGER PRIMARY KEY, grp TEXT, batch TEXT)")
        conn.execute("CREATE TABLE measurements (id INTEGER PRIMARY KEY, sample_id INTEGER, grp TEXT, yield_mpa REAL)")
        data = [
            ("Ctrl", 40.0), ("Ctrl", 42.0), ("Ctrl", 41.0), ("Ctrl", 39.0), ("Ctrl", 43.0),
            ("TreatA", 50.0), ("TreatA", 52.0), ("TreatA", 54.0), ("TreatA", 51.0), ("TreatA", 53.0),
            ("TreatB", 60.0), ("TreatB", 62.0), ("TreatB", 61.0), ("TreatB", 59.0), ("TreatB", 63.0),
        ]
        for idx, (g, v) in enumerate(data, 1):
            conn.execute("INSERT INTO samples VALUES (?, ?, ?)", (idx, g, "B1"))
            conn.execute("INSERT INTO measurements VALUES (?, ?, ?, ?)", (idx, idx, g, v))
        conn.commit()
        conn.close()

        case_payload = {
            "case_id": "SYN-VIZ-UNIT",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "figure_png": {"type": "path", "required": True, "value": "figure1.png"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Compare yield_mpa across grp from alloy.sqlite.", encoding="utf-8")

        prof_path = tmp / "viz_profile.json"
        t0 = time.monotonic()
        p = run_py(PROFILER, ["--input-dir", str(in_dir), "--out", str(prof_path)])
        elapsed = time.monotonic() - t0
        assert p.returncode == 0, p.stderr
        assert elapsed < 2.0, f"Profiler too slow: {elapsed:.2f}s"

        prof = json.loads(prof_path.read_text(encoding="utf-8"))
        assert prof["table_count"] == 2
        assert len(prof["sqlite_relationships"]) >= 1
        meas = next(t for t in prof["tables"] if t["table_name"] == "measurements")
        gstats = meas["grouped_stats"]["yield_mpa__by__grp"]
        assert gstats["Ctrl"]["n"] == 5 and abs(gstats["Ctrl"]["mean"] - 41.0) < 1e-6
        assert "plot_ready_specs" in meas and "recommended_figsize_mm" in meas["plot_ready_specs"]

        render_synthetic_plot(db_path, out_dir)
        (out_dir / "plot_figure.py").write_text("# reproducible synthetic plot script\nprint('ok')\n", encoding="utf-8")

        aud = run_py(AUDITOR, ["--out-dir", str(out_dir)])
        assert aud.returncode == 0, aud.stdout + aud.stderr
        aud_json = json.loads(aud.stdout)
        assert aud_json["valid"] is True and aud_json["critical_errors"] == []

        valid_result = {
            "case_id": "SYN-VIZ-UNIT",
            "status": "success",
            "status_reason": "Profiled alloy.sqlite and rendered 300 dpi PNG + SVG with parity verified.",
            "result": {
                "dataset_summary": {"source": "alloy.sqlite::measurements", "row_count": 15},
                "cleaning_and_rules": {"missing_count": 0, "duplicates": 0},
                "chart_selection": {
                    "recommended_chart": "bar_with_jittered_points_and_sd",
                    "rationale": "n=5 per group; bar + points + SD shows both central tendency and spread.",
                    "rejected_alternatives": [{"chart": "pie_chart", "reason": "Angle encoding unsuitable for continuous data."}],
                },
                "visual_encoding": {
                    "x_axis": "grp",
                    "y_axis": "yield_mpa (MPa)",
                    "baseline_zero_respected": True,
                    "palette_name": "npg_nature_clean",
                    "cvd_safe": True,
                },
                "plotted_statistics": [
                    {"group_key": "yield_mpa__by__grp", "group_or_series": "Ctrl", "n": 5, "summary_metric": "mean", "summary_value": gstats["Ctrl"]["mean"], "error_bar_type": "SD"},
                    {"group_key": "yield_mpa__by__grp", "group_or_series": "TreatA", "n": 5, "summary_metric": "mean", "summary_value": gstats["TreatA"]["mean"], "error_bar_type": "SD"},
                    {"group_key": "yield_mpa__by__grp", "group_or_series": "TreatB", "n": 5, "summary_metric": "mean", "summary_value": gstats["TreatB"]["mean"], "error_bar_type": "SD"},
                ],
                "annotations_and_caption": {
                    "figure_caption": "Compressive yield (MPa) across treatments (mean +/- SD, n=5/group).",
                    "units": "MPa",
                    "sample_size_note": "n=5 per group",
                },
                "figure_artifacts": [
                    {"path": "figure1.png", "format": "png"},
                    {"path": "figure1.svg", "format": "svg"},
                ],
                "reproducibility": {"script_path": "plot_figure.py", "seed": 42},
            },
            "evidence": [
                {"element_id": "EV1", "source_document_id": "alloy.sqlite", "locator": "table:measurements", "verbatim_excerpt": "TreatA"}
            ],
            "uncertainties": [],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--profile-json", str(prof_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vjson = json.loads(vp.stdout)
        assert vjson["valid"] is True and vjson["critical_errors"] == []

        # Critical failures MUST exit 1
        def expect_critical_fail(name: str, setup_fn) -> None:
            saved_res = (out_dir / "result.json").read_text(encoding="utf-8")
            saved_fig = (out_dir / "figure1.png").read_bytes()
            try:
                setup_fn()
                v = run_py(VALIDATOR, ["--case-json", str(case_path), "--profile-json", str(prof_path), "--out-dir", str(out_dir)])
                assert v.returncode == 1, f"Critical check '{name}' passed unexpectedly: {v.stdout}"
                vj = json.loads(v.stdout)
                assert vj["valid"] is False and len(vj["critical_errors"]) >= 1
            finally:
                (out_dir / "result.json").write_text(saved_res, encoding="utf-8")
                (out_dir / "figure1.png").write_bytes(saved_fig)

        def write_mutated(mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")

        expect_critical_fail("C1_missing_result_json", lambda: (out_dir / "result.json").unlink())
        expect_critical_fail("C2_invalid_json", lambda: (out_dir / "result.json").write_text("{not-json", encoding="utf-8"))
        expect_critical_fail("C3_empty_result_dict", lambda: write_mutated(lambda d: d.__setitem__("result", {})))
        expect_critical_fail("C4_missing_contract_path_file", lambda: (out_dir / "figure1.png").unlink())
        expect_critical_fail("C5_wrong_case_id", lambda: write_mutated(lambda d: d.__setitem__("case_id", "WRONG")))
        expect_critical_fail("C6_missing_case_id", lambda: write_mutated(lambda d: d.pop("case_id", None)))
        expect_critical_fail("C7_placeholder_TODO", lambda: write_mutated(lambda d: d.__setitem__("status_reason", "TODO finalize figure")))
        expect_critical_fail("C8_placeholder_insert", lambda: write_mutated(lambda d: d["result"]["annotations_and_caption"].__setitem__("figure_caption", "[insert caption]")))

        # Advisory warnings MUST exit 0 and populate warnings[]
        def expect_advisory_warning(name: str, mutator, substr: str) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--profile-json", str(prof_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Advisory check '{name}' deadlocked with exit 1: {v.stdout}"
            vj = json.loads(v.stdout)
            assert vj["valid"] is True and vj["critical_errors"] == []
            assert vj["advisory_count"] > 0 and any(substr in w for w in vj["warnings"]), f"{name}: missing {substr!r} in {vj['warnings']}"

        expect_advisory_warning("W1_bad_status", lambda d: d.__setitem__("status", "done"), "Non-standard status")
        expect_advisory_warning("W2_truncated_baseline", lambda d: d["result"]["visual_encoding"].__setitem__("baseline_zero_respected", False), "baseline_zero_respected")
        expect_advisory_warning("W3_ambiguous_error_bar", lambda d: d["result"]["plotted_statistics"][0].__setitem__("error_bar_type", "error_bar"), "error_bar_type")
        expect_advisory_warning("W4_parity_mean", lambda d: d["result"]["plotted_statistics"][0].__setitem__("summary_value", 99.9), "Numeric parity mismatch")
        expect_advisory_warning("W5_parity_n", lambda d: d["result"]["plotted_statistics"][0].__setitem__("n", 99), "Numeric parity mismatch")
        expect_advisory_warning("W6_missing_artifact", lambda d: d["result"]["figure_artifacts"].append({"path": "missing.png", "format": "png"}), "missing.png")
        expect_advisory_warning("W7_missing_repro", lambda d: d["result"]["reproducibility"].__setitem__("script_path", "missing_script.py"), "missing_script.py")
        expect_advisory_warning("W8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated text xyz"), "verbatim_excerpt")


def test_csv_dictionary_and_missing_case_resilience() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        # Semicolon CSV with skewed / log-scale values (1 -> 400, ratio=400 > 50) + GB18030 dictionary
        (in_dir / "data_dictionary.md").write_text(
            "| column | description | unit |\n|---|---|---|\n| biomarker_conc | Serum biomarker | ng/mL |\n",
            encoding="utf-8",
        )
        csv_text = "cohort;biomarker_conc\nA;1.0\nA;1.2\nA;1.5\nB;12.0\nB;45.0\nB;400.0\n"
        (in_dir / "cohort.csv").write_bytes(csv_text.encode("gb18030"))

        # Run profiler with ZERO flags from cwd=tmp (auto-discovers ./input, tolerates missing case.json)
        p = run_py(PROFILER, [], cwd=tmp)
        assert p.returncode == 0, p.stderr
        prof_path = tmp / "work" / "viz_profile.json"
        assert prof_path.exists()
        prof = json.loads(prof_path.read_text(encoding="utf-8"))
        assert prof["case_json_found"] is False
        assert prof["data_dictionary_columns"]["biomarker_conc"]["unit"] == "ng/mL"
        tbl = prof["tables"][0]
        col_stats = tbl["columns"]["biomarker_conc"]["stats"]
        assert col_stats["log_scale_candidate"] is True
        assert col_stats["skewed_abs_gt_1"] is True
        assert "biomarker_conc" in tbl["plot_ready_specs"]["log_scale_candidates"]

        # Validator without case.json (auto-discovery from cwd=tmp)
        (out_dir / "result.json").write_text(
            json.dumps({
                "case_id": "",
                "status": "success",
                "status_reason": "Rendered synthetic log-scale cohort comparison.",
                "result": {"chart_selection": {"recommended_chart": "dot_plot", "rationale": "Skewed", "rejected_alternatives": [{"chart": "pie", "reason": "bad"}]}},
                "evidence": [],
                "uncertainties": [],
            }),
            encoding="utf-8",
        )
        v = run_py(VALIDATOR, [], cwd=tmp)
        assert v.returncode == 0, v.stdout + v.stderr
        vj = json.loads(v.stdout)
        assert vj["valid"] is True
        assert any("case.json not found" in w for w in vj["warnings"])


def test_visual_audit_qc_diagnostics() -> None:
    from PIL import Image, ImageDraw
    from render_and_audit_figure import _pure_png_scan_metrics

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        blank_dir = tmp / "blank"
        blank_dir.mkdir()
        Image.new("RGB", (400, 300), (255, 255, 255)).save(blank_dir / "blank.png", dpi=(300, 300))
        r_blank = run_py(AUDITOR, ["--out-dir", str(blank_dir)])
        assert r_blank.returncode == 1
        jb = json.loads(r_blank.stdout)
        assert jb["valid"] is False and any("blank" in e.lower() for e in jb["critical_errors"])

        clip_dir = tmp / "clipped"
        clip_dir.mkdir()
        im = Image.new("RGB", (500, 400), (255, 255, 255))
        draw = ImageDraw.Draw(im)
        # Touch top/left 2px border + small bbox coverage
        draw.rectangle([0, 0, 80, 60], fill=(10, 40, 120))
        clipped_png = clip_dir / "clipped.png"
        im.save(clipped_png, dpi=(72, 72))

        r_clip = run_py(AUDITOR, ["--out-dir", str(clip_dir)])
        assert r_clip.returncode == 0, r_clip.stdout
        jc = json.loads(r_clip.stdout)
        assert jc["valid"] is True
        assert any("Edge ink clipping" in w for w in jc["warnings"])
        assert any("DPI below recommended 300" in w for w in jc["warnings"])
        assert any("Low ink bounding-box coverage" in w for w in jc["warnings"])

        # Pure-Python fallback scan check
        pure_metrics = _pure_png_scan_metrics(clipped_png)
        assert pure_metrics is not None
        assert "top" in pure_metrics["edge_clipped_2px"] and "left" in pure_metrics["edge_clipped_2px"]


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_sqlite_and_non_deadlocking_validator()
    test_csv_dictionary_and_missing_case_resilience()
    test_visual_audit_qc_diagnostics()
    print("ALL challenge-9562cc8d V2 TESTS PASSED (Harbor + SQLite + CSV/Dict/MissingCase + VisualQC + Critical/Advisory)")
