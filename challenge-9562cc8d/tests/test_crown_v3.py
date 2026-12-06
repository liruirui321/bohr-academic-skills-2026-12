import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from inspect_and_profile_viz import load_tables_from_input, profile_table
from render_and_audit_figure import audit_directory
from validate_viz_output import validate


def _make_chart_png(path: Path, colors: list[tuple[int, int, int]], dpi: int = 300) -> None:
    im = Image.new("RGB", (900, 600), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.line([(80, 520), (840, 520)], fill=(30, 41, 59), width=3)
    dr.line([(80, 60), (80, 520)], fill=(30, 41, 59), width=3)
    for idx, col in enumerate(colors):
        x0 = 150 + idx * 220
        dr.rectangle([x0, 180 + idx * 40, x0 + 100, 520], fill=col)
    im.save(path, dpi=(dpi, dpi))


def test_case1_sentinel_sqlite_and_plotted_values_parity(tmp_path: Path) -> None:
    """Case 1: SQLite DB + sentinel -999 + plotted_values.json strict parity check."""
    inp = tmp_path / "in1"
    out = tmp_path / "out1"
    inp.mkdir()
    out.mkdir()

    db_p = inp / "assay.sqlite"
    con = sqlite3.connect(db_p)
    con.execute("CREATE TABLE assay (group_name TEXT, response REAL)")
    rows = [("ctrl", 10.0), ("ctrl", 12.0), ("ctrl", -999.0), ("treat", 22.0), ("treat", 26.0)]
    con.executemany("INSERT INTO assay VALUES (?, ?)", rows)
    con.commit()
    con.close()

    case = {"case_id": "viz_c1", "output_contract": {"result_json": {"required": True, "type": "path", "value": "result.json"}}}
    (inp / "case.json").write_text(json.dumps(case), encoding="utf-8")

    prof = {"tables": [profile_table(t) for t in load_tables_from_input(inp)]}
    prof_p = tmp_path / "viz_profile.json"
    prof_p.write_text(json.dumps(prof), encoding="utf-8")

    _make_chart_png(out / "fig1.png", [(27, 158, 119), (217, 95, 2)], dpi=300)
    (out / "fig1.svg").write_text('<svg width="89mm" xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>', encoding="utf-8")
    (out / "plot_figure.py").write_text("print('reproducible')\n", encoding="utf-8")
    (out / "plotted_values.json").write_text(json.dumps([
        {"group_or_series": "ctrl", "summary_value": 11.0, "n": 2, "error_bar_type": "SD"},
        {"group_or_series": "treat", "summary_value": 24.0, "n": 2, "error_bar_type": "SD"},
    ]), encoding="utf-8")

    res = {
        "case_id": "viz_c1",
        "status": "success",
        "status_reason": "Cleaned sentinel -999 and rendered 300 dpi point+SD plot.",
        "result": {
            "chart_selection": {"recommended_chart": "dot_plot_with_sd", "rationale": "n=2 small replicate comparison", "rejected_alternatives": ["bar_only", "pie"]},
            "visual_encoding": {"cvd_safe": True, "baseline_zero_respected": True},
            "plotted_statistics": [
                {"group_key": "group_name", "group_or_series": "ctrl", "n": 2, "summary_metric": "mean", "summary_value": 11.0, "error_bar_type": "SD"},
                {"group_key": "group_name", "group_or_series": "treat", "n": 2, "summary_metric": "mean", "summary_value": 24.0, "error_bar_type": "SD"},
            ],
            "annotations_and_caption": {"figure_caption": "Response by group (mean ± SD, n=2).", "units": "a.u."},
            "figure_artifacts": [{"path": "fig1.png"}, {"path": "fig1.svg"}],
            "reproducibility": {"script_path": "plot_figure.py"},
        },
        "evidence": [{"source_document_id": "assay.sqlite::assay", "locator": "rows 1-5", "verbatim_excerpt": "ctrl"}],
        "uncertainties": ["Removed one -999 sentinel in ctrl"],
    }
    (out / "result.json").write_text(json.dumps(res), encoding="utf-8")

    rep = validate(inp / "case.json", prof_p, out, inp)
    assert rep["valid"], rep
    # Now corrupt plotted_values.json to verify parity mismatch is caught!
    (out / "plotted_values.json").write_text(json.dumps([{"group_or_series": "ctrl", "summary_value": 99.0, "n": 2}]), encoding="utf-8")
    bad = validate(inp / "case.json", prof_p, out, inp)
    assert not bad["valid"] and any("plotted_values.json parity" in e for e in bad["errors"])


def test_case2_palette_grayscale_and_cvd_warning(tmp_path: Path) -> None:
    """Case 2: Isoluminant red/green palette triggers grayscale + CVD warnings."""
    fig_dir = tmp_path / "figs"
    fig_dir.mkdir()
    # Two isoluminant red/green colors (Rec.601 L ~= 46 for both) causing grayscale collapse
    _make_chart_png(fig_dir / "bad_rg.png", [(200, 90, 40), (130, 128, 40)], dpi=300)
    rep = audit_directory(fig_dir, min_dpi=300)
    assert rep["valid"]
    png_art = rep["artifacts"][0]
    assert png_art["palette_audit"]["chromatic_clusters"] >= 2
    assert not png_art["palette_audit"]["grayscale_distinguishable"] or not png_art["palette_audit"]["cvd_safe_ok"]


def test_case3_truncated_bar_baseline_rejected(tmp_path: Path) -> None:
    """Case 3: Bar chart without baseline_zero_respected=true must fail validation."""
    inp, out = tmp_path / "in3", tmp_path / "out3"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "viz_c3"}), encoding="utf-8")
    (inp / "data.csv").write_text("g,v\nA,50\nB,52\n", encoding="utf-8")
    _make_chart_png(out / "bar.png", [(43, 76, 126)], dpi=300)
    (out / "plot_figure.py").write_text("print(1)\n", encoding="utf-8")
    (out / "result.json").write_text(json.dumps({
        "case_id": "viz_c3", "status": "success", "status_reason": "bar",
        "result": {
            "chart_selection": {"recommended_chart": "grouped_bar", "rationale": "x", "rejected_alternatives": ["pie"]},
            "visual_encoding": {"cvd_safe": True, "baseline_zero_respected": False},
            "plotted_statistics": [{"group_or_series": "A", "n": 1, "error_bar_type": "none"}],
            "annotations_and_caption": {"figure_caption": "cap", "units": "mg"},
            "figure_artifacts": [{"path": "bar.png"}],
            "reproducibility": {"script_path": "plot_figure.py"},
        },
        "evidence": [{"source_document_id": "data.csv", "locator": "row 1", "verbatim_excerpt": "A,50"}],
        "uncertainties": [],
    }), encoding="utf-8")
    rep = validate(inp / "case.json", None, out, inp)
    assert not rep["valid"] and any("baseline_zero_respected" in e for e in rep["errors"])
