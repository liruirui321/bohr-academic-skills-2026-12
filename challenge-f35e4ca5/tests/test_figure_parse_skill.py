#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-f35e4ca5.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_figure_parse_skill.py
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECTOR = SKILL_DIR / "scripts" / "inspect_figure_scope.py"
DIGITIZER = SKILL_DIR / "scripts" / "digitize_plot_region.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_figure_parse_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def write_minimal_png(path: Path, width: int = 40, height: int = 30) -> str:
    def chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return hashlib.sha256(png).hexdigest()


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
    for s in ("config-schema.json", "output-contract-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-f35e4ca5")


def test_digitizer() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        spec_path = tmp / "spec.json"
        out_path = tmp / "pts.json"
        spec = {
            "axes": {
                "x": {"px0": 100, "val0": 0.0, "px1": 500, "val1": 100.0, "scale": "linear"},
                "y": {"px0": 400, "val0": 1.0, "px1": 100, "val1": 1000.0, "scale": "log10"},
            },
            "points_px": [{"label": "P1", "px": 300, "py": 200}],
        }
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        p = run_py(DIGITIZER, ["--spec", str(spec_path), "--out", str(out_path)])
        assert p.returncode == 0, p.stderr
        res = json.loads(out_path.read_text(encoding="utf-8"))
        pt = res["digitized_points"][0]
        assert abs(pt["x"] - 50.0) < 1e-4
        assert abs(pt["y"] - 100.0) < 1e-3
        assert pt["is_approximate"] is True


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        img_rel = "artifacts/SYN-fig1.png"
        sha = write_minimal_png(in_dir / img_rel)
        material_payload = {
            "paragraphs": [
                {"id": "SYN-P001", "text": "Fig. 1 shows the fixture schematic, while Fig. 2 summarizes unseen fatigue cycles."},
                {"id": "SYN-P010", "headers": ["Group", "Peak_Value"], "rows": [["Baseline", "1420"], ["Reinforced", "1890"]]},
            ]
        }
        (in_dir / "material.json").write_text(json.dumps(material_payload, indent=2), encoding="utf-8")

        case_payload = {
            "case_id": "SYN-FIG-UNIT",
            "output_contract": {
                "case_id": "原样保留",
                "status": "answered|partial|insufficient_evidence|input_error",
                "result": "结构化解析结果",
                "claims": "带kind/evidence/source_id/location",
                "uncertainties": "缺口与不确定性",
            },
            "organizer_supplied_scope": {
                "required_actual_image_files": [{"file": img_rel, "sha256": sha}],
                "required_literal_source_table_ids": ["SYN-P010"],
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Parse supplied figure and literal table.", encoding="utf-8")

        inv_path = tmp / "inv.json"
        p = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(inv_path)])
        assert p.returncode == 0, p.stderr
        inv = json.loads(inv_path.read_text(encoding="utf-8"))
        assert inv["required_actual_image_files"][0]["sha256_match"] is True
        assert "Fig. 2" in inv["unprovided_caption_only_figures"]

        valid_result = {
            "case_id": "SYN-FIG-UNIT",
            "status": "answered",
            "status_reason": "Parsed provided fig1 schematic and SYN-P010 literal table; Fig. 2 unprovided gap recorded.",
            "result": {
                "figures": [
                    {
                        "file": img_rel,
                        "sha256": sha,
                        "figure_type": "photo_or_schematic",
                        "axes_and_units": {"applicable": False, "x_unit": "unit_not_reported", "y_unit": "unit_not_reported"},
                        "elements_extracted": ["Fixture schematic"],
                    }
                ],
                "source_tables": [
                    {"table_id": "SYN-P010", "headers": ["Group", "Peak_Value"], "rows": [["Baseline", "1420"], ["Reinforced", "1890"]]}
                ],
                "unprovided_objects_gaps": [
                    {"figure_label": "Fig. 2", "reason": "Caption only in material.json; no image file supplied."}
                ],
            },
            "claims": [
                {"kind": "literal_table_value", "evidence": "1890", "source_id": "SYN-P010", "location": "material.json#SYN-P010"}
            ],
            "uncertainties": [
                {"issue_type": "unprovided_figure", "description": "Fig. 2 pixels not provided."}
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--inventory-json", str(inv_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--inventory-json", str(inv_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "success"))
        expect_fail("N3_missing_required_image", lambda d: d["result"]["figures"].clear())
        expect_fail("N4_missing_required_table", lambda d: d["result"]["source_tables"].clear())
        expect_fail("N5_sha256_mismatch", lambda d: d["result"]["figures"][0].__setitem__("sha256", "0" * 64))
        expect_fail("N6_photo_with_quantitative_axes", lambda d: d["result"]["figures"][0]["axes_and_units"].__setitem__("applicable", True))
        expect_fail("N7_assumed_dimensionless", lambda d: d["result"]["figures"][0]["axes_and_units"].__setitem__("x_unit", "dimensionless"))
        expect_fail("N8_altered_table_cell", lambda d: d["result"]["source_tables"][0]["rows"][1].__setitem__(1, "9999"))
        expect_fail("N9_fabricated_gap_points", lambda d: d["result"]["unprovided_objects_gaps"][0].__setitem__("digitized_points", [{"x": 1, "y": 2}]))
        expect_fail("N10_bad_claim_kind", lambda d: d["claims"][0].__setitem__("kind", "guessed"))

        print("ALL challenge-f35e4ca5 TESTS PASSED (Harbor + Digitizer + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_digitizer()
    test_positive_and_negatives()
