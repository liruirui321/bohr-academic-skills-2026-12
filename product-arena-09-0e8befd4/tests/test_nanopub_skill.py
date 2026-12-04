#!/usr/bin/env python3
"""V2 unit, negative, JSON-LD, and Harbor compliance tests for product-arena-09-0e8befd4."""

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

from build_and_lint_nanopub import build_result, decompose_clause_to_spo  # noqa: E402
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
                "output_contract": {
                    "case_id": "preserve",
                    "deliverable": "nanopubs",
                    "result_json": {"type": "path", "required": True, "value": "result.json"},
                },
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
    def test_harbor_compliance(self) -> None:
        files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
        self.assertTrue(1 <= len(files) <= 50)
        total = 0
        for f in files:
            self.assertFalse(f.is_symlink())
            rel = f.relative_to(SKILL_DIR).as_posix()
            self.assertNotIn("__pycache__", rel)
            self.assertFalse(rel.endswith((".pyc", ".log", ".pdf", ".docx")))
            total += f.stat().st_size
            f.read_text(encoding="utf-8")
        self.assertLessEqual(total, 2 * 1024 * 1024)
        slines = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines()
        self.assertTrue(100 <= len(slines) <= 200, f"SKILL.md lines={len(slines)}")
        self.assertTrue(re.match(r"^---\n.*name:.*\n---", "\n".join(slines), re.DOTALL))
        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(gh, ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-09-0e8befd4"])

    def test_semantic_spo_and_jsonld_export(self) -> None:
        subj, obj = decompose_clause_to_spo("Catalyst C-9 achieved 94.2% conversion at 350 °C")
        self.assertEqual(subj, "Catalyst C-9")
        self.assertTrue(obj.startswith("achieved 94.2%"))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_synthetic_case(inp)

            src_idx = inspect_input_dir(inp)
            self.assertGreaterEqual(len(src_idx["sources"][0]["atomic_candidates"]), 2)
            src_path = work / "source_index.json"
            src_path.write_text(json.dumps(src_idx, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", src_path, None, out)
            self.assertGreaterEqual(len(res["result"]["nanopublications"]), 2)
            self.assertIn("deliverable", res)
            self.assertTrue((out / "nanopubs.jsonld").exists())

            report = validate(inp / "case.json", src_path, out)
            self.assertTrue(report["valid"], msg=f"Unexpected critical errors: {report['critical_errors']}")
            self.assertTrue(report["lint_summary"]["jsonld_valid"])

    def test_missing_case_json_and_non_deadlocking_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            (inp / "paper.md").write_text("Method X outperformed Method Y by 12% F1.\n", encoding="utf-8")

            src_idx = inspect_input_dir(inp)
            src_path = work / "source_index.json"
            src_path.write_text(json.dumps(src_idx, ensure_ascii=False), encoding="utf-8")
            res = build_result(None, src_path, None, out)
            self.assertEqual(res["case_id"], "")

            # Corrupt compound statement, predicate, and span -> must emit warnings without exit-1 deadlock
            np0 = res["result"]["nanopublications"][0]
            np0["assertion"]["statement"] = "Clause one; whereas Clause two adds another long experimental statement here."
            np0["assertion"]["predicate"]["curie"] = "BAD:predicate"
            np0["provenance"]["minimal_evidence_span"] = "Nonexistent fabricated span"
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(None, src_path, out)
            self.assertTrue(report["valid"], "Advisory checks should warn, not deadlock")
            warn_blob = "\n".join(report["warnings"])
            self.assertIn("multiple compound clauses", warn_blob)
            self.assertIn("invalid controlled predicate", warn_blob)
            self.assertIn("minimal_evidence_span not found", warn_blob)

            # Critical failure: placeholder or missing result.json -> must fail (valid=False)
            res["status_reason"] = "TODO fix later"
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            crit = validate(None, src_path, out)
            self.assertFalse(crit["valid"])


if __name__ == "__main__":
    unittest.main()
