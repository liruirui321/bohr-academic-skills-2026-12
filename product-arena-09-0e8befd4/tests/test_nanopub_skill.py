#!/usr/bin/env python3
"""Unit, negative, 4-graph JSON-LD/TriG, polarity, and Harbor compliance tests for product-arena-09-0e8befd4."""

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
        "Catalyst C-9 achieved 94.2% conversion at 350 °C; whereas Baseline B-1 yielded 68.0% conversion under identical flow.\n"
        "Samples S1 and S2 achieved 91% and 77% selectivity, respectively.\n",
        encoding="utf-8",
    )


class TestNanopublicationSkill(unittest.TestCase):
    def test_harbor_compliance(self) -> None:
        files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        self.assertTrue(1 <= len(files) <= 50)
        total = 0
        for f in files:
            self.assertFalse(f.is_symlink())
            rel = f.relative_to(SKILL_DIR).as_posix()
            self.assertFalse(rel.endswith((".pyc", ".log", ".pdf", ".docx")))
            total += f.stat().st_size
            f.read_text(encoding="utf-8")
        self.assertLessEqual(total, 2 * 1024 * 1024)
        stxt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        slines = stxt.splitlines()
        self.assertTrue(65 <= len(slines) <= 74, f"SKILL.md lines={len(slines)}")
        self.assertLessEqual(len(stxt.encode("utf-8")), 5600)
        self.assertTrue(re.match(r"^---\n.*name:.*\n---", stxt, re.DOTALL))
        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(gh, ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-09-0e8befd4"])

    def test_semantic_spo_four_graph_jsonld_and_trig(self) -> None:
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
            self.assertGreaterEqual(len(src_idx["sources"][0]["atomic_candidates"]), 4)
            src_path = work / "source_index.json"
            src_path.write_text(json.dumps(src_idx, ensure_ascii=False), encoding="utf-8")

            trig_path = work / "nanopubs.trig"
            res = build_result(inp / "case.json", src_path, None, out, trig_out=trig_path)
            self.assertEqual(res["status"], "success")
            self.assertGreaterEqual(len(res["result"]["nanopublications"]), 4)
            self.assertIn("deliverable", res)
            self.assertTrue((out / "nanopubs.jsonld").exists())
            self.assertFalse((out / "nanopubs.trig").exists())

            jld = json.loads((out / "nanopubs.jsonld").read_text(encoding="utf-8"))
            types = {n.get("@type") for n in jld["@graph"]}
            self.assertEqual(types, {"np:Nanopublication", "np:Assertion", "np:Provenance", "np:PublicationInfo"})

            report = validate(inp / "case.json", src_path, out, trig_path=trig_path)
            self.assertTrue(report["valid"], msg=f"Unexpected critical errors: {report['critical_errors']}")
            self.assertEqual(report["warnings"], [], msg=f"Unexpected warnings: {report['warnings']}")
            self.assertTrue(report["lint_summary"]["jsonld_valid"])
            self.assertTrue(report["lint_summary"]["trig_valid"])

    def test_negative_polarity_contradiction_and_non_deadlocking_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            # Latin-1 encoded source with negative polarity + contradiction
            (inp / "paper.md").write_bytes(
                (
                    "# Assay Study by Müller\n\n"
                    "Agent X inhibited Kinase K at 5 uM.\n"
                    "Agent X does not inhibit Kinase K at 5 uM in resistant cells.\n"
                ).encode("latin-1")
            )

            src_idx = inspect_input_dir(inp)
            src_path = work / "source_index.json"
            src_path.write_text(json.dumps(src_idx, ensure_ascii=False), encoding="utf-8")
            res = build_result(None, src_path, None, out)
            self.assertEqual(res["case_id"], "")
            self.assertEqual(res["status"], "success")
            nps = res["result"]["nanopublications"]
            pols = [n["assertion"]["polarity"] for n in nps]
            self.assertEqual(pols, ["positive", "negative"])
            self.assertTrue(nps[1]["assertion"]["negated"])
            self.assertGreaterEqual(len(res["result"]["quality_audit"]["contradictions"]), 1)

            # Corrupt compound statement, predicate, polarity, and span -> must warn without exit-1 deadlock
            np0 = nps[0]
            np0["assertion"]["statement"] = "Agent X does not inhibit Kinase K; whereas Clause two adds another long experimental statement here."
            np0["assertion"]["polarity"] = "positive"
            np0["assertion"]["predicate"]["curie"] = "BAD:predicate"
            np0["provenance"]["minimal_evidence_span"] = "Nonexistent fabricated span"
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(None, src_path, out)
            self.assertTrue(report["valid"], "Advisory checks should warn, not deadlock")
            warn_blob = "\n".join(report["warnings"])
            self.assertIn("multiple compound clauses", warn_blob)
            self.assertIn("negative cue in statement", warn_blob)
            self.assertIn("invalid controlled predicate", warn_blob)
            self.assertIn("minimal_evidence_span not found", warn_blob)

            # Critical failure: placeholder -> must fail (valid=False)
            res["status_reason"] = "TODO fix later"
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            crit = validate(None, src_path, out)
            self.assertFalse(crit["valid"])

    def test_blind_simulator_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            (inp / "paper.md").write_text(
                "# Regression Traps\n\n"
                "## Findings\n"
                "Compound X and Compound Y inhibited TNF-alpha and IL-6 by 80% and 45%, respectively.\n"
                "Additive-M failed to improve cycling stability over 200 cycles.\n"
                "Polymer-P achieved 95% retention without capacity fading.\n"
                "Figure 2 shows improved stability under high voltage.\n"
                "As shown in Table 1, Alloy-Z outperformed Alloy-W.\n"
                "As shown in Figure 3, Alloy-Z achieved 88.4% retention at 45 °C.\n"
                "Ligand-K inhibited pathway-Alpha by 65.0% in vitro.\n"
                "Ligand-K did not inhibit pathway-Beta.\n"
                "Coating-C improved cycle life by 40%.\n"
                "Coating-C failed to improve cycle life.\n",
                encoding="utf-8",
            )
            src_idx = inspect_input_dir(inp)
            src_path = work / "source_index.json"
            src_path.write_text(json.dumps(src_idx, ensure_ascii=False), encoding="utf-8")
            res = build_result(None, src_path, None, out)
            nps = {n["assertion"]["statement"]: n for n in res["result"]["nanopublications"]}

            self.assertIn("Compound X inhibited TNF-alpha by 80%", nps)
            self.assertIn("Compound Y inhibited IL-6 by 45%", nps)
            self.assertNotEqual(nps["Additive-M failed to improve cycling stability over 200 cycles."]["assertion"]["predicate"]["curie"], "RO:causes")
            self.assertEqual(nps["Additive-M failed to improve cycling stability over 200 cycles."]["assertion"]["polarity"], "negative")
            self.assertEqual(nps["Polymer-P achieved 95% retention without capacity fading."]["assertion"]["polarity"], "positive")
            self.assertEqual(nps["Figure 2 shows improved stability under high voltage."]["provenance"]["evidence_type"], "unverified")
            self.assertEqual(nps["As shown in Table 1, Alloy-Z outperformed Alloy-W."]["provenance"]["evidence_type"], "unverified")
            self.assertEqual(nps["As shown in Figure 3, Alloy-Z achieved 88.4% retention at 45 °C."]["provenance"]["evidence_type"], "direct_evidence")
            self.assertEqual(nps["Coating-C improved cycle life by 40%."]["assertion"]["predicate"]["curie"], "IAO:measured_in")

            contras = res["result"]["quality_audit"]["contradictions"]
            self.assertEqual(len(contras), 1)
            self.assertEqual(contras[0]["subject"], "Coating-C")


if __name__ == "__main__":
    unittest.main()
