#!/usr/bin/env python3
"""Unit, crop/calibration, SVG, auto-discovery, zero-deadlock, and Harbor tests for challenge-f35e4ca5 (V2)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from digitize_plot_region import detect_plot_structure_and_crop, inspect_svg, run_calibration  # noqa: E402
from inspect_figure_scope import inspect_scope  # noqa: E402
from validate_figure_parse_output import validate  # noqa: E402

INSPECTOR = SCRIPTS_DIR / "inspect_figure_scope.py"
DIGITIZER = SCRIPTS_DIR / "digitize_plot_region.py"
VALIDATOR = SCRIPTS_DIR / "validate_figure_parse_output.py"


def make_synthetic_bar_plot(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (240, 180), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    # Axes spines
    draw.line([(40, 20), (40, 150)], fill=(0, 0, 0), width=2)
    draw.line([(40, 150), (220, 150)], fill=(0, 0, 0), width=2)
    # Blue bar at x=90..120, y=60..150; Red bar at x=150..180, y=40..150
    draw.rectangle([(90, 60), (120, 150)], fill=(30, 90, 220))
    draw.rectangle([(150, 40), (180, 150)], fill=(220, 50, 40))
    im.save(path, format="PNG")
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestFigureParserV2(unittest.TestCase):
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
        self.assertTrue(100 <= len(lines) <= 200, msg=f"SKILL.md lines={len(lines)}")
        m = re.match(r"^---\n(.*?)\n---", skill_md, re.DOTALL)
        self.assertIsNotNone(m)
        for k in ("name:", "version:", "description:"):
            self.assertIn(k, m.group(1))
        self.assertIn("/app/output/result.json", skill_md)

        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(gh, "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-f35e4ca5")

    def test_crop_ruler_color_sampling_svg_and_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_p = root / "fig1.png"
            make_synthetic_bar_plot(img_p)
            crop_dir = root / "crops"
            info = detect_plot_structure_and_crop(img_p, crop_dir)
            self.assertIn("y_axis_strip", info["crops"])
            self.assertIn("x_axis_strip", info["crops"])
            self.assertIn("ruler_overlay", info["crops"])
            self.assertTrue(Path(info["crops"]["ruler_overlay"]).exists())
            self.assertGreaterEqual(len(info["dominant_non_bg_colors"]), 2)

            # Calibrated log10 + dual_y + color sampling
            cal = run_calibration({
                "image_path": str(img_p),
                "axes": {
                    "x": {"px0": 40, "val0": 0.0, "px1": 220, "val1": 100.0, "scale": "linear"},
                    "y": {"px0": 150, "val0": 0.0, "px1": 20, "val1": 130.0, "scale": "linear"},
                    "y2": {"px0": 150, "val0": 1.0, "px1": 20, "val1": 100.0, "scale": "log10"},
                },
                "points_px": [
                    {"label": "mid", "px": 130, "py": 85, "axis": "y"},
                    {"label": "log_mid", "px": 130, "py": 85, "axis": "y2"},
                ],
                "sample_color_rgb": [30, 90, 220],
                "sample_x_px": [105],
            })
            self.assertAlmostEqual(cal["digitized_points"][0]["y"], 65.0, places=3)
            self.assertAlmostEqual(cal["digitized_points"][1]["y"], 10.0, places=2)
            self.assertEqual(len(cal["sampled_series"]), 1)
            self.assertTrue(cal["sampled_series"][0]["is_approximate"])

            # SVG inspection
            svg_p = root / "chart.svg"
            svg_p.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text x="10" y="20">Peak A (n=6, SD)</text><rect x="20" y="30" width="15" height="50" fill="#1e5adc"/></svg>', encoding="utf-8")
            sinfo = inspect_svg(svg_p)
            self.assertEqual(sinfo["texts"], ["Peak A (n=6, SD)"])
            self.assertEqual(sinfo["rect_count"], 1)

    def test_scope_auto_discovery_and_zero_deadlock_validator(self) -> None:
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
            # Run without case.json via auto-discovery
            p = subprocess.run([sys.executable, "-B", str(INSPECTOR)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p.returncode, 0, msg=p.stderr)
            inv = json.loads((work / "figure_scope_inventory.json").read_text(encoding="utf-8"))
            self.assertEqual(len(inv["required_actual_image_files"]), 1)
            self.assertEqual(inv["required_actual_image_files"][0]["sha256"], sha)
            self.assertEqual(inv["unprovided_caption_only_figures"], ["Fig. 2"])
            self.assertGreaterEqual(len(inv["figure_context_bindings"]), 1)
            self.assertIn("n = 6", inv["figure_context_bindings"][0]["sample_sizes_detected"])

            # Advisory mismatch exits 0; fatal placeholder exits 1
            (inp / "case.json").write_text(json.dumps({"case_id": "FIG-V2"}), encoding="utf-8")
            (out / "result.json").write_text(
                json.dumps({"case_id": "FIG-V2", "status": "answered", "result": {"figures": []}, "claims": [{"kind": "direct_visual_read", "evidence": "ok", "source_id": "fig1.png", "location": "A"}], "uncertainties": []}),
                encoding="utf-8",
            )
            rep = validate(inp / "case.json", work / "figure_scope_inventory.json", out, inp)
            self.assertTrue(rep["valid"])

            (out / "result.json").write_text(json.dumps({"case_id": "FIG-V2", "result": {"note": "TODO"}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out, inp)["valid"])


if __name__ == "__main__":
    unittest.main()
