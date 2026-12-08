#!/usr/bin/env python3
"""
Unit, >=9 negative integrity, and Harbor compliance tests for challenge-9562cc8d.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_viz_skill.py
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
sys.path.insert(0, str(SKILL_DIR / "scripts"))
PROFILER = SKILL_DIR / "scripts" / "inspect_and_profile_viz.py"
AUDITOR = SKILL_DIR / "scripts" / "render_and_audit_figure.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_viz_output.py"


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
    for s in ("palette-and-journal-specs.json", "config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-9562cc8d")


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
    fig.savefig(out_dir / "figure1.png", dpi=300)
    fig.savefig(out_dir / "figure1.svg")
    plt.close(fig)


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        db_path = in_dir / "alloy.sqlite"
        conn = sqlite3.connect(str(db_path))
        conn.execute("CREATE TABLE measurements (id INTEGER PRIMARY KEY, grp TEXT, yield_mpa REAL)")
        data = [
            ("Ctrl", 40.0), ("Ctrl", 42.0), ("Ctrl", 41.0), ("Ctrl", 39.0), ("Ctrl", 43.0),
            ("TreatA", 50.0), ("TreatA", 52.0), ("TreatA", 54.0), ("TreatA", 51.0), ("TreatA", 53.0),
            ("TreatB", 60.0), ("TreatB", 62.0), ("TreatB", 61.0), ("TreatB", 59.0), ("TreatB", 63.0),
        ]
        for idx, (g, v) in enumerate(data, 1):
            conn.execute("INSERT INTO measurements VALUES (?, ?, ?)", (idx, g, v))
        conn.commit()
        conn.close()

        case_payload = {
            "case_id": "SYN-VIZ-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Compare yield_mpa across grp from alloy.sqlite.", encoding="utf-8")

        prof_path = tmp / "viz_profile.json"
        p = run_py(PROFILER, ["--input-dir", str(in_dir), "--out", str(prof_path)])
        assert p.returncode == 0, p.stderr
        prof = json.loads(prof_path.read_text(encoding="utf-8"))
        assert prof["table_count"] == 1
        gstats = prof["tables"][0]["grouped_stats"]["yield_mpa__by__grp"]
        assert gstats["Ctrl"]["n"] == 5 and abs(gstats["Ctrl"]["mean"] - 41.0) < 1e-6

        render_synthetic_plot(db_path, out_dir)
        (out_dir / "plot_figure.py").write_text("# reproducible synthetic plot script\nprint('ok')\n", encoding="utf-8")

        aud = run_py(AUDITOR, ["--figures-dir", str(out_dir)])
        assert aud.returncode == 0, aud.stdout + aud.stderr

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

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--profile-json", str(prof_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_fail("N3_truncated_bar_baseline", lambda d: d["result"]["visual_encoding"].__setitem__("baseline_zero_respected", False))
        expect_fail("N4_ambiguous_error_bar", lambda d: d["result"]["plotted_statistics"][0].__setitem__("error_bar_type", "error_bar"))
        expect_fail("N5_numeric_parity_mean_mismatch", lambda d: d["result"]["plotted_statistics"][0].__setitem__("summary_value", 99.9))
        expect_fail("N6_numeric_parity_n_mismatch", lambda d: d["result"]["plotted_statistics"][0].__setitem__("n", 99))
        expect_fail("N7_missing_figure_artifact", lambda d: d["result"]["figure_artifacts"].append({"path": "missing.png", "format": "png"}))
        expect_fail("N8_missing_repro_script", lambda d: d["result"]["reproducibility"].__setitem__("script_path", "missing_script.py"))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated text xyz"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO finalize figure"))
        expect_fail("N11_forbidden_jet_palette", lambda d: d["result"]["visual_encoding"].__setitem__("palette_name", "jet"))
        expect_fail("N12_caption_missing_error_bar", lambda d: d["result"]["annotations_and_caption"].__setitem__("figure_caption", "Compressive yield across groups (n=5)."))
        # N13: All error-bar types (when mixed, e.g. SD + 95% CI) must appear in caption
        def mix_eb(d):
            d["result"]["plotted_statistics"][1]["error_bar_type"] = "95% CI"
        expect_fail("N13_mixed_error_bars_partial_caption", mix_eb)

        # N14: SQLite corpus grounding works even WITHOUT --profile-json
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp_no_prof = run_py(VALIDATOR, ["--case-json", str(case_path), "--input-dir", str(in_dir), "--out-dir", str(out_dir)])
        assert vp_no_prof.returncode == 0, f"SQLite grounding without profile_json failed: {vp_no_prof.stdout}"

        # Check SVG overlap detector catches colliding text labels
        bad_svg = out_dir / "overlap.svg"
        bad_svg.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<g id="text_1"><!-- LongGroupLabelA --><g transform="translate(10 20) scale(0.1 -0.1)"></g></g>'
            '<g id="text_2"><!-- LongGroupLabelB --><g transform="translate(12 20) scale(0.1 -0.1)"></g></g>'
            '</svg>',
            encoding="utf-8",
        )
        aud_bad = run_py(AUDITOR, ["--figures-dir", str(out_dir)])
        assert aud_bad.returncode == 1 and "overlap" in aud_bad.stdout.lower()
        bad_svg.unlink()

        # Check outer_margin_ok detects BOTH clipped (<0.008) and excessive whitespace (>0.25) PNGs
        from PIL import Image, ImageDraw
        for fname, box in [("clipped.png", (0, 0, 999, 999)), ("whitespace.png", (350, 350, 650, 650))]:
            im = Image.new("RGB", (1000, 1000), "white")
            ImageDraw.Draw(im).rectangle(box, fill="black")
            p_img = tmp / fname
            im.save(p_img, dpi=(300, 300))
            from render_and_audit_figure import audit_png
            rep = audit_png(p_img, 300)
            assert rep["outer_margin_ok"] is False and rep["errors"], f"{fname} should fail margin audit: {rep}"

        # Check >12 categories (14 sites) still computes grouped_stats and SD recommendation
        semi_dir = tmp / "semi_in"
        semi_dir.mkdir()
        rows_txt = ["site;val"] + [f"Site_{i:02d};{10 + i + j}" for i in range(1, 15) for j in range(3)]
        (semi_dir / "sites.csv").write_text("\n".join(rows_txt), encoding="utf-8")
        semi_prof = tmp / "semi_prof.json"
        assert run_py(PROFILER, ["--input-dir", str(semi_dir), "--out", str(semi_prof)]).returncode == 0
        sp_data = json.loads(semi_prof.read_text(encoding="utf-8"))
        assert len(sp_data["tables"][0]["grouped_stats"]["val__by__site"]) == 14
        assert sp_data["tables"][0]["chart_recommendations"][0]["error_bar_type"] == "SD"

        print("ALL challenge-9562cc8d TESTS PASSED (Harbor + Positive + 13 Negative + Margin/Overlap/14-Group Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
