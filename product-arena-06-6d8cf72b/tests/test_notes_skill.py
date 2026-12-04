#!/usr/bin/env python3
"""
Unit, bilingual terminology, fatal-vs-warning negative checks, and Harbor compliance
tests for product-arena-06-6d8cf72b V2 (Reading 10 Notes skill).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_notes_skill.py
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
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
                "output_contract": {
                    "case_id": "preserve",
                    "deliverable": "structured notes",
                    "result_json": {"type": "path", "required": True, "value": "result.json"},
                },
            }
        ),
        encoding="utf-8",
    )
    (inp / "task.md").write_text("Summarize paper aligned to native sections and retain conditions and anchors.", encoding="utf-8")
    (inp / "paper.md").write_text(
        "# Synthetic Catalysis Paper\n\n"
        "## 1. Introduction\n"
        "Proton Exchange Membrane (PEM) fuel cells and 质子交换膜 (Proton Exchange Membrane) require durable catalysts.\n\n"
        "## 2. Methods\n"
        "Tests were conducted at 80 °C using 0.2 mg/cm2 Pt loading under H2/air.\n\n"
        "## 3. Results and Limitations\n"
        "Peak power density reached 1.15 W/cm2; however, durability beyond 500 h was not reported.\n",
        encoding="utf-8",
    )


class TestStructuredNotesSkill(unittest.TestCase):
    def test_harbor_compliance(self) -> None:
        files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
        self.assertTrue(1 <= len(files) <= 50)
        total = 0
        for f in files:
            self.assertFalse(f.is_symlink())
            rel = f.relative_to(SKILL_DIR).as_posix()
            self.assertNotIn("__pycache__", rel)
            self.assertFalse(rel.endswith((".pyc", ".log", ".pdf", ".docx")))
            sz = f.stat().st_size
            self.assertLessEqual(sz, 500 * 1024)
            total += sz
            f.read_text(encoding="utf-8")
        self.assertLessEqual(total, 2 * 1024 * 1024)
        sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        lines = sm.splitlines()
        self.assertTrue(100 <= len(lines) <= 200, f"SKILL.md lines={len(lines)}")
        self.assertRegex(sm, re.compile(r"^---\n.*?name:.*?version:.*?description:.*?\n---", re.DOTALL))
        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(gh, ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-06-6d8cf72b"])

    def test_section_aligned_notes_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_synthetic_markdown_case(inp)

            parsed = inspect_input_dir(inp)
            self.assertGreaterEqual(len(parsed["headings"]), 3)
            aliases = [t["aliases"][0] for t in parsed["terminology_candidates"]]
            self.assertIn("PEM", aliases)
            self.assertIn("Proton Exchange Membrane", aliases)
            parsed_path = work / "parsed_paper.json"
            parsed_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", parsed_path, None, out)
            self.assertTrue((out / "notes.md").exists())
            self.assertIn("deliverable", res)
            self.assertGreaterEqual(len(res["result"]["missing_detail_flags"]), 1)

            report = validate(inp / "case.json", parsed_path, out)
            self.assertTrue(report["valid"], msg=f"Unexpected errors: {report['errors']}")
            self.assertEqual(report["warnings"], [], msg=f"Unexpected warnings: {report['warnings']}")
            self.assertEqual(len(res["result"]["section_summaries"]), 3)

    def test_fatal_vs_warning_negatives(self) -> None:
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

            # Non-blocking warnings: reordered section + fabricated page + ungrounded excerpt -> valid=True, warnings non-empty
            warn_res = json.loads(json.dumps(res))
            warn_res["result"]["section_summaries"][0]["heading"] = "3. Results and Limitations"
            warn_res["result"]["section_summaries"][2]["heading"] = "1. Introduction"
            warn_res["result"]["section_summaries"][0]["provenance_anchor"]["page"] = 1
            warn_res["result"]["section_summaries"][0]["provenance_anchor"]["verbatim_excerpt"] = "Completely invented sentence not in paper"
            (out / "result.json").write_text(json.dumps(warn_res, ensure_ascii=False), encoding="utf-8")

            wrep = validate(inp / "case.json", parsed_path, out)
            self.assertTrue(wrep["valid"], "Validator deadlocked on style/provenance warnings")
            warn_blob = "\n".join(wrep["warnings"])
            self.assertIn("diverges from paper's native heading sequence", warn_blob)
            self.assertIn("page=1", warn_blob)
            self.assertIn("verbatim_excerpt not verbatim-matched", warn_blob)

            # Fatal errors: wrong case_id and placeholder
            bad_res = json.loads(json.dumps(res))
            bad_res["case_id"] = "WRONG"
            (out / "result.json").write_text(json.dumps(bad_res, ensure_ascii=False), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", parsed_path, out)["valid"])

            bad_res2 = json.loads(json.dumps(res))
            bad_res2["status_reason"] = "TODO complete later"
            (out / "result.json").write_text(json.dumps(bad_res2, ensure_ascii=False), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", parsed_path, out)["valid"])


if __name__ == "__main__":
    unittest.main()
