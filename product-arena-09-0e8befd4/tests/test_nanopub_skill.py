#!/usr/bin/env python3
"""Unit and negative tests for product-arena-09-0e8befd4 (Reading 14 Nanopublication skill)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from build_and_lint_nanopub import build_result  # noqa: E402
from inspect_nanopub_source import inspect_input_dir  # noqa: E402
from validate_nanopub_output import validate  # noqa: E402


def write_synthetic_case(inp: Path) -> None:
    (inp / "case.json").write_text(
        json.dumps(
            {
                "case_id": "TEST-NP-01",
                "title": "Synthetic Reaction Kinetics",
                "authors": ["Alice Test"],
                "year": "2026",
                "doi": "10.0000/syn.np",
                "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            }
        ),
        encoding="utf-8",
    )
    (inp / "task.md").write_text("Decompose conclusions into atomic Nanopublications with minimal evidence spans.", encoding="utf-8")
    (inp / "paper.md").write_text(
        "# Synthetic Reaction Kinetics\n\n"
        "## Results\n"
        "Catalyst C-9 achieved 94.2% conversion at 350 °C; whereas Baseline B-1 yielded 68.0% conversion under identical flow.\n",
        encoding="utf-8",
    )


class TestNanopublicationSkill(unittest.TestCase):
    def test_compound_split_and_jsonld_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_synthetic_case(inp)

            src_idx = inspect_input_dir(inp)
            src_path = work / "source_index.json"
            src_path.write_text(json.dumps(src_idx, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", src_path, None, out)
            self.assertGreaterEqual(len(res["result"]["nanopublications"]), 2)
            self.assertTrue((out / "nanopubs.jsonld").exists())

            report = validate(inp / "case.json", src_path, out)
            self.assertTrue(report["valid"], msg=f"Unexpected validation errors: {report['errors']}")

    def test_negative_rejects_compound_assertion_and_ungrounded_span(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_synthetic_case(inp)

            src_idx = inspect_input_dir(inp)
            src_path = work / "source_index.json"
            src_path.write_text(json.dumps(src_idx, ensure_ascii=False), encoding="utf-8")
            res = build_result(inp / "case.json", src_path, None, out)

            # Corrupt into compound unsplit assertion, bad predicate, and ungrounded span
            np0 = res["result"]["nanopublications"][0]
            np0["assertion"]["statement"] = "Catalyst C-9 achieved 94.2% conversion at 350 °C; whereas Baseline B-1 yielded 68.0% conversion under identical flow."
            np0["assertion"]["predicate"]["curie"] = "BAD:predicate"
            np0["provenance"]["minimal_evidence_span"] = "Nonexistent fabricated span"
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(inp / "case.json", src_path, out)
            self.assertFalse(report["valid"])
            err_blob = "\n".join(report["errors"])
            self.assertIn("multiple compound clauses", err_blob)
            self.assertIn("invalid controlled predicate", err_blob)
            self.assertIn("minimal_evidence_span not found", err_blob)


if __name__ == "__main__":
    unittest.main()
