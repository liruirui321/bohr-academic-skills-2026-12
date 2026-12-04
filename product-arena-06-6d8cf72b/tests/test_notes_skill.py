#!/usr/bin/env python3
"""Unit and negative tests for product-arena-06-6d8cf72b (Reading 10 Notes skill)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from build_structured_notes import build_result  # noqa: E402
from inspect_paper_structure import inspect_input_dir  # noqa: E402
from validate_notes_output import validate  # noqa: E402


def write_synthetic_markdown_case(inp: Path) -> None:
    (inp / "case.json").write_text(
        json.dumps(
            {
                "case_id": "TEST-NOTES-01",
                "doi": "10.0000/syn.notes",
                "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            }
        ),
        encoding="utf-8",
    )
    (inp / "task.md").write_text("Summarize paper aligned to native sections and retain conditions and anchors.", encoding="utf-8")
    (inp / "paper.md").write_text(
        "# Synthetic Catalysis Paper\n\n"
        "## 1. Introduction\n"
        "Proton Exchange Membrane (PEM) fuel cells require durable catalysts.\n\n"
        "## 2. Methods\n"
        "Tests were conducted at 80 °C using 0.2 mg/cm2 Pt loading under H2/air.\n\n"
        "## 3. Results and Limitations\n"
        "Peak power density reached 1.15 W/cm2; however, durability beyond 500 h was not reported.\n",
        encoding="utf-8",
    )


class TestStructuredNotesSkill(unittest.TestCase):
    def test_section_aligned_notes_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_synthetic_markdown_case(inp)

            parsed = inspect_input_dir(inp)
            self.assertGreaterEqual(len(parsed["headings"]), 3)
            self.assertEqual(parsed["terminology_candidates"][0]["aliases"], ["PEM"])
            parsed_path = work / "parsed_paper.json"
            parsed_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", parsed_path, None, out)
            self.assertTrue((out / "notes.md").exists())
            report = validate(inp / "case.json", parsed_path, out)
            self.assertTrue(report["valid"], msg=f"Unexpected errors: {report['errors']}")
            self.assertEqual(len(res["result"]["section_summaries"]), 3)

    def test_negative_rejects_reordered_sections_and_ungrounded_excerpt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_synthetic_markdown_case(inp)

            parsed = inspect_input_dir(inp)
            parsed_path = work / "parsed_paper.json"
            parsed_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
            res = build_result(inp / "case.json", parsed_path, None, out)

            # Corrupt section order and inject ungrounded excerpt + fabricated page
            res["result"]["section_summaries"][0]["heading"] = "3. Results and Limitations"
            res["result"]["section_summaries"][2]["heading"] = "1. Introduction"
            res["result"]["section_summaries"][0]["provenance_anchor"]["page"] = 1
            res["result"]["section_summaries"][0]["provenance_anchor"]["verbatim_excerpt"] = "Completely invented sentence not in paper"
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(inp / "case.json", parsed_path, out)
            self.assertFalse(report["valid"])
            err_blob = "\n".join(report["errors"])
            self.assertIn("diverges from paper's native heading sequence", err_blob)
            self.assertIn("fabricated page", err_blob)
            self.assertIn("verbatim_excerpt not found", err_blob)


if __name__ == "__main__":
    unittest.main()
