#!/usr/bin/env python3
"""Unit, SVG vector geometry, log10/linear scale, legend/error-bar, raster uncertainty, and Harbor tests for challenge-f35e4ca5."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from digitize_plot_region import (  # noqa: E402
    classify_trend,
    detect_axis_scale,
    detect_plot_structure_and_crop,
    extract_positive_err_terms,
    has_negated_error_bars,
    inspect_svg,
    parse_axis_label_and_unit,
    run_calibration,
)
from inspect_figure_scope import inspect_scope  # noqa: E402
from validate_figure_parse_output import validate  # noqa: E402

INSPECTOR = SCRIPTS_DIR / "inspect_figure_scope.py"
DIGITIZER = SCRIPTS_DIR / "digitize_plot_region.py"
VALIDATOR = SCRIPTS_DIR / "validate_figure_parse_output.py"


def make_synthetic_bar_plot(path: Path, blurry: bool = False) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = (90, 70) if blurry else (260, 200)
    im = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    if blurry:
        draw.line([(15, 10), (15, 55)], fill=(0, 0, 0), width=1)
        draw.line([(15, 55), (80, 55)], fill=(0, 0, 0), width=1)
        draw.rectangle([(30, 25), (45, 55)], fill=(30, 90, 220))
        im = im.filter(ImageFilter.GaussianBlur(radius=1.5))
    else:
        draw.line([(40, 20), (40, 160)], fill=(0, 0, 0), width=2)
        draw.line([(40, 160), (230, 160)], fill=(0, 0, 0), width=2)
        draw.rectangle([(80, 60), (110, 160)], fill=(30, 90, 220))
        draw.line([(95, 45), (95, 75)], fill=(0, 0, 0), width=2)
        draw.rectangle([(150, 40), (180, 160)], fill=(220, 50, 40))
        draw.line([(165, 30), (165, 50)], fill=(0, 0, 0), width=2)
    im.save(path, format="PNG")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_log10_svg(path: Path) -> str:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">
  <line x1="60" y1="30" x2="60" y2="240" stroke="#000000"/>
  <line x1="60" y1="240" x2="360" y2="240" stroke="#000000"/>
  <text x="52" y="244">1</text>
  <text x="52" y="174">10</text>
  <text x="52" y="104">100</text>
  <text x="52" y="34">1000</text>
  <text x="60" y="258">0</text>
  <text x="160" y="258">5</text>
  <text x="260" y="258">10</text>
  <text x="360" y="258">15</text>
  <text x="210" y="285">Time (min)</text>
  <text x="14" y="135" transform="rotate(-90 14 135)">Potential (mV)</text>
  <rect x="230" y="36" width="14" height="10" fill="#1e5adc"/>
  <text x="250" y="45">Catalyst A</text>
  <line x1="230" y1="58" x2="244" y2="58" stroke="#dc3228"/>
  <text x="250" y="62">Catalyst B (n=6, mean ± SD)</text>
  <polyline points="60,240 160,170 260,100 360,170" stroke="#1e5adc" fill="none"/>
  <polyline points="60,170 160,100 260,65 360,30" stroke="#dc3228" fill="none"/>
  <line x1="160" y1="156" x2="160" y2="184" stroke="#1e5adc"/>
</svg>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg, encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestFigureParserV3(unittest.TestCase):
    def test_harbor_package_compliance(self) -> None:
        files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
        self.assertTrue(1 <= len(files) <= 50)
        total_bytes = 0
        for f in files:
            self.assertFalse(f.is_symlink())
            rel = f.relative_to(SKILL_DIR).as_posix()
            self.assertNotIn("__pycache__", rel)
            self.assertFalse(rel.endswith((".pyc", ".log", ".pdf", ".docx")))
            sz = f.stat().st_size
            self.assertLessEqual(sz, 500 * 1024)
            total_bytes += sz
            f.read_text(encoding="utf-8")
        self.assertLessEqual(total_bytes, 2 * 1024 * 1024)

        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        lines = skill_md.splitlines()
        self.assertTrue(65 <= len(lines) <= 82, msg=f"SKILL.md lines={len(lines)}")
        self.assertLessEqual(len(skill_md.encode("utf-8")), 5800)
        m = re.match(r"^---\n(.*?)\n---", skill_md, re.DOTALL)
        self.assertIsNotNone(m)
        for k in ("name:", "version:", "description:"):
            self.assertIn(k, m.group(1))
        self.assertIn("/app/output/result.json", skill_md)

        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(gh, "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-f35e4ca5")

    def test_svg_log10_legend_errorbar_and_trend(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            svg_p = Path(td) / "kinetics.svg"
            make_log10_svg(svg_p)
            info = inspect_svg(svg_p)

            ax = info["axes_and_units"]
            self.assertTrue(ax["applicable"])
            self.assertEqual(ax["x_axis"]["scale"], "linear")
            self.assertEqual(ax["x_axis"]["unit"], "min")
            self.assertEqual(ax["y_axis"]["scale"], "log10")
            self.assertEqual(ax["y_axis"]["unit"], "mV")

            # Legend binding & trend direction
            leg = {item["series_name"]: item["color_hex"] for item in info["legend_series"]}
            self.assertEqual(leg["Catalyst A"], "#1e5adc")
            self.assertIn("Catalyst B (n=6, mean ± SD)", leg)

            by_name = {s["series_name"]: s for s in info["series_data"]}
            self.assertEqual(by_name["Catalyst A"]["trend"]["trend_direction"], "non_monotonic_peak")
            self.assertEqual(by_name["Catalyst B (n=6, mean ± SD)"]["trend"]["trend_direction"], "monotonically_increasing")

            # Error bar at x=5 -> center ~ 10.0 on log10 scale
            self.assertEqual(len(info["error_bars"]), 1)
            self.assertAlmostEqual(info["error_bars"][0]["x"], 5.0, places=2)
            self.assertGreater(info["error_bars"][0]["half_width_pm"], 1.0)
            self.assertEqual(info["error_bar_definition"], "SD")

            # Scale detection catches mismatched linear declaration on log10 ticks
            det = detect_axis_scale([1, 10, 100, 1000], [240, 170, 100, 30], declared_scale="linear")
            self.assertEqual(det["detected_scale"], "log10")
            self.assertTrue(det["scale_mismatch"])
            self.assertEqual(parse_axis_label_and_unit("Bias")["unit"], "unit_not_reported")
            self.assertEqual(classify_trend([(0, 10), (1, 5), (2, 2)])["trend_direction"], "monotonically_decreasing")

    def test_crop_ruler_color_sampling_and_raster_uncertainty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_p = root / "fig1.png"
            blur_p = root / "blur.png"
            make_synthetic_bar_plot(img_p, blurry=False)
            make_synthetic_bar_plot(blur_p, blurry=True)
            crop_dir = root / "crops"
            info = detect_plot_structure_and_crop(img_p, crop_dir)
            blur_info = detect_plot_structure_and_crop(blur_p, crop_dir, write_crops=False)
            self.assertIn("y_axis_strip", info["crops"])
            self.assertIn("x_axis_strip", info["crops"])
            self.assertIn("ruler_overlay", info["crops"])
            self.assertTrue(Path(info["crops"]["ruler_overlay"]).exists())
            self.assertGreaterEqual(len(info["dominant_non_bg_colors"]), 2)
            self.assertTrue(blur_info["pixel_uncertainty_bound"]["is_low_res_or_blurry"])
            self.assertGreater(blur_info["pixel_uncertainty_bound"]["px_err"], info["pixel_uncertainty_bound"]["px_err"])

            cal = run_calibration({
                "image_path": str(img_p),
                "axes": {
                    "x": {"px0": 40, "val0": 0.0, "px1": 230, "val1": 100.0, "scale": "linear"},
                    "y": {"px0": 160, "val0": 0.0, "px1": 20, "val1": 140.0, "scale": "linear"},
                    "y2": {"px0": 160, "val0": 1.0, "px1": 20, "val1": 100.0, "scale": "log10"},
                },
                "points_px": [
                    {"label": "mid", "px": 135, "py": 90, "axis": "y"},
                    {"label": "log_mid", "px": 135, "py": 90, "axis": "y2"},
                ],
                "sample_color_rgb": [30, 90, 220],
                "sample_x_px": [95],
                "series_specs": [
                    {"name": "Bars", "color_rgb": [30, 90, 220], "mode": "bar", "x_px": [95], "error_bar_rgb": [0, 0, 0]},
                ],
            })
            self.assertAlmostEqual(cal["digitized_points"][0]["y"], 70.0, places=3)
            self.assertAlmostEqual(cal["digitized_points"][1]["y"], 10.0, places=2)
            self.assertIn("pixel_uncertainty_bound", cal["digitized_points"][0])
            self.assertGreaterEqual(len(cal["sampled_series"]), 2)
            self.assertTrue(cal["sampled_series"][0]["is_approximate"])

    def test_scope_auto_discovery_corrupt_image_and_zero_deadlock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            sha = make_synthetic_bar_plot(inp / "artifacts" / "SYN-fig1.png")
            (inp / "material.json").write_text(
                json.dumps({
                    "paragraphs": [
                        {"id": "P1", "text": "Fig. 1 shows bar heights (n = 6, mean ± SD, p < 0.05). Fig. 2 was not provided."},
                        {"id": "T1", "headers": ["Group", "Val"], "rows": [["A", "90"], ["B", "110"]]},
                    ]
                }),
                encoding="utf-8",
            )
            p = subprocess.run([sys.executable, "-B", str(INSPECTOR)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p.returncode, 0, msg=p.stderr)
            inv = json.loads((work / "figure_scope_inventory.json").read_text(encoding="utf-8"))
            self.assertEqual(inv["status"], "success")
            self.assertEqual(len(inv["required_actual_image_files"]), 1)
            self.assertEqual(inv["required_actual_image_files"][0]["sha256"], sha)
            self.assertEqual(inv["unprovided_caption_only_figures"], ["Fig. 2"])
            self.assertIn("n = 6", inv["figure_context_bindings"][0]["sample_sizes_detected"])
            self.assertEqual(list(out.iterdir()), [])  # ZERO unrequested sidecars in output/

            # Corrupt image triggers honest partial without crash
            (inp / "artifacts" / "corrupt.png").write_bytes(b"NOT_A_PNG")
            inv_bad = inspect_scope(inp, crop_dir=work / "figure_crops")
            self.assertEqual(inv_bad["status"], "partial")
            self.assertTrue(any(u["issue_type"] == "corrupt_or_missing_image" for u in inv_bad["uncertainties"]))

            # Validator: clean success exits 0; unrequested PNG in out_dir warns (still exit 0); placeholder exits 1
            (inp / "case.json").write_text(json.dumps({"case_id": "FIG-V3"}), encoding="utf-8")
            (out / "result.json").write_text(
                json.dumps({"case_id": "FIG-V3", "status": "success", "result": {"figures": []}, "claims": [{"kind": "direct_visual_read", "evidence": "ok", "source_id": "fig1.png", "location": "A"}], "uncertainties": []}),
                encoding="utf-8",
            )
            (out / "debug_overlay.png").write_bytes(b"png")
            rep = validate(inp / "case.json", work / "figure_scope_inventory.json", out, inp)
            self.assertTrue(rep["valid"])
            self.assertTrue(any("Unrequested image sidecar" in w for w in rep["warnings"]))

            (out / "result.json").write_text(json.dumps({"case_id": "FIG-V3", "result": {"note": "TODO"}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out, inp)["valid"])

    def test_negated_sd_per_figure_binding_and_svg_tick_snapping(self) -> None:
        self.assertEqual(extract_positive_err_terms("no error bars plotted (SD not plotted)"), [])
        self.assertEqual(extract_positive_err_terms("Bars (SD omitted)"), [])
        self.assertEqual(extract_positive_err_terms("Fig. 1 shows mean ± SD"), ["SD"])
        self.assertTrue(has_negated_error_bars("Fig. 2 displays raw bars (SD not plotted; n = 8)."))
        self.assertFalse(has_negated_error_bars("Fig. 1 shows mean ± SD"))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp = root / "input"
            (inp / "artifacts").mkdir(parents=True)
            # Fig 1 SVG has error bar whisker, NO SD inside SVG, and tick <line> segments
            svg1 = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">
  <line x1="60" y1="30" x2="60" y2="240" stroke="#000000"/>
  <line x1="60" y1="240" x2="360" y2="240" stroke="#000000"/>
  <line x1="55" y1="240" x2="60" y2="240" stroke="#000000"/>
  <line x1="55" y1="170" x2="60" y2="170" stroke="#000000"/>
  <line x1="55" y1="100" x2="60" y2="100" stroke="#000000"/>
  <line x1="55" y1="30" x2="60" y2="30" stroke="#000000"/>
  <text x="48" y="244">1</text>
  <text x="48" y="174">10</text>
  <text x="48" y="104">100</text>
  <text x="48" y="34">1000</text>
  <text x="60" y="258">0</text>
  <text x="360" y="258">10</text>
  <text x="210" y="285">Time (min)</text>
  <text x="14" y="135" transform="rotate(-90 14 135)">Signal (mV)</text>
  <text x="220" y="40">Panel B: no error bars plotted (SD not plotted)</text>
  <polyline points="60,240 210,170 360,100" stroke="#1e5adc" fill="none"/>
  <line x1="210" y1="156" x2="210" y2="184" stroke="#1e5adc"/>
</svg>"""
            (inp / "artifacts" / "fig1.svg").write_text(svg1, encoding="utf-8")
            (inp / "artifacts" / "fig2.png").write_bytes(make_synthetic_bar_plot(inp / "artifacts" / "fig2.png") and (inp / "artifacts" / "fig2.png").read_bytes())
            # Unrelated Fig. 2 mentions SD, while Fig. 1 explicitly omits SD -> Fig. 1 MUST still flag error_definition_unreported!
            (inp / "material.json").write_text(
                json.dumps({
                    "paragraphs": [
                        {"id": "P1", "text": "Fig. 1 error bars are plotted (SD omitted)."},
                        {"id": "P2", "text": "Fig. 2 bars show mean ± SD."},
                    ]
                }),
                encoding="utf-8",
            )
            inv = inspect_scope(inp, crop_dir=root / "work" / "crops")
            svg_a = inv["required_actual_image_files"][0]["svg_analysis"]
            self.assertEqual(svg_a["error_bar_definition"], "unreported")
            # Tick <line> snapping eliminates +4px baseline shift: center of [156,184] is 170 -> exact 10.0!
            self.assertAlmostEqual(svg_a["error_bars"][0]["center_y"], 10.0, places=3)
            self.assertTrue(any(u["issue_type"] == "error_definition_unreported" for u in inv["uncertainties"]))
            self.assertEqual(inv["status"], "partial")


if __name__ == "__main__":
    unittest.main()
