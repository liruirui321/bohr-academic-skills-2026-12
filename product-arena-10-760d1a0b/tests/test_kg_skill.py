#!/usr/bin/env python3
"""Unit, negative, normalization, polarity, conflict, and Harbor compliance tests for product-arena-10-760d1a0b."""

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

from build_and_query_kg import build_result, normalize_entity_key  # noqa: E402
from inspect_corpus import inspect_input_dir  # noqa: E402
from validate_kg_output import validate  # noqa: E402


def create_synthetic_two_paper_case(root: Path) -> None:
    (root / "case.json").write_text(
        json.dumps(
            {
                "case_id": "TEST-KG-2P",
                "doi": "10.0000/paper1",
                "title": "Synthetic Polymer & Checkpoint Study One",
                "authors": ["Author A"],
                "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            }
        ),
        encoding="utf-8",
    )
    (root / "task.md").write_text("Build a provenance-bound knowledge graph across two papers and run 3 queries.", encoding="utf-8")
    (root / "corpus-manifest.json").write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "paper_1",
                        "doi": "10.0000/paper1",
                        "title": "Synthetic Polymer & Checkpoint Study One",
                        "authors": ["Author A"],
                        "license": "CC-BY-4.0",
                        "files": ["primary-material.json"],
                        "has_pdf_pages": False,
                    },
                    {
                        "source_id": "paper_2",
                        "doi": "10.0000/paper2",
                        "title": "Synthetic Catalyst & Checkpoint Study Two",
                        "authors": ["Author B"],
                        "license": "CC-BY-4.0",
                        "files": ["secondary-material.json", "secondary-publisher.xml"],
                        "has_pdf_pages": False,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    (root / "primary-material.json").write_text(
        json.dumps(
            {
                "source_id": "paper_1",
                "paragraphs": [
                    {
                        "paragraph_id": "p1-1",
                        "section": "Methods",
                        "text": "Sample S1 was characterized via Programmed cell death 1 (PD-1) assay and achieved 91% accuracy. Agent X inhibits PD-1 at 5 uM.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "secondary-material.json").write_text(
        json.dumps(
            {
                "source_id": "paper_2",
                "paragraphs": [
                    {
                        "paragraph_id": "p2-1",
                        "section": "Results",
                        "text": "Catalyst C2 was measured with programmed cell death-1 (PD1) assay and showed 84% yield; previous studies [4] suggested higher selectivity. Agent X does not inhibit PD1 in resistant cells.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "secondary-publisher.xml").write_text(
        "<article><front><article-meta><article-id pub-id-type='doi'>10.0000/paper2</article-id>"
        "<title-group><article-title>Synthetic Catalyst &amp; Checkpoint Study Two</article-title></title-group>"
        "</article-meta></front><body><sec><title>Results</title>"
        "<p id='p2-1'>Catalyst C2 was measured with programmed cell death-1 (PD1) assay and showed 84% yield; previous studies [4] suggested higher selectivity. Agent X does not inhibit PD1 in resistant cells.</p>"
        "</sec></body></article>",
        encoding="utf-8",
    )


class TestKnowledgeGraphSkill(unittest.TestCase):
    def test_harbor_compliance_and_normalization(self) -> None:
        stxt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        slines = stxt.splitlines()
        self.assertTrue(65 <= len(slines) <= 74, f"SKILL.md lines={len(slines)}")
        self.assertLessEqual(len(stxt.encode("utf-8")), 5600)
        self.assertTrue(re.match(r"^---\n.*name:.*\n---", stxt, re.DOTALL))
        self.assertEqual(normalize_entity_key("PD-1"), normalize_entity_key("PD1"))
        self.assertEqual(normalize_entity_key("Programmed cell death 1"), normalize_entity_key("programmed cell death-1"))
        self.assertEqual(normalize_entity_key("catalysts"), normalize_entity_key("catalyst"))

    def test_end_to_end_two_paper_pipeline_polarity_conflicts_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            create_synthetic_two_paper_case(inp)

            corpus = inspect_input_dir(inp)
            self.assertEqual(corpus["document_count"], 2)
            self.assertEqual(corpus["documents"][0]["doi"], "10.0000/paper1")
            self.assertEqual(corpus["documents"][1]["doi"], "10.0000/paper2")
            self.assertFalse(corpus["documents"][1]["has_pdf_pages"])

            corpus_path = work / "corpus_index.json"
            corpus_path.write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", corpus_path, None, out)
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(inp / "case.json", corpus_path, out)
            self.assertTrue(report["valid"], msg=f"Unexpected validation errors: {report['errors']}")
            self.assertEqual(report["warnings"], [], msg=f"Unexpected warnings: {report['warnings']}")
            self.assertEqual(res["status"], "success")
            self.assertGreaterEqual(len(res["result"]["queries"]), 3)
            self.assertTrue(len(res["result"]["merge_decisions"]) >= 1)
            self.assertTrue(len(res["result"]["non_merge_conflicts"]) >= 1)

            edges = res["result"]["edges"]
            self.assertTrue(any(e.get("polarity") == "negative" and e.get("negation_cue") == "does not" for e in edges))
            self.assertTrue(any(e.get("relation_type") == "CONTRADICTS" for e in edges))
            ga = res["result"]["graph_audit"]
            self.assertEqual(ga["orphan_nodes"], [])
            self.assertEqual(ga["self_loops"], [])
            self.assertGreaterEqual(len(ga["polarity_conflicts"]), 1)

    def test_negative_rejects_fabricated_pdf_page_and_doi_bleed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            create_synthetic_two_paper_case(inp)

            corpus = inspect_input_dir(inp)
            corpus_path = work / "corpus_index.json"
            corpus_path.write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")
            res = build_result(inp / "case.json", corpus_path, None, out)

            res["result"]["documents"][1]["doi"] = res["result"]["documents"][0]["doi"]
            res["result"]["nodes"][0]["provenance"][0]["page"] = 1
            res["result"]["nodes"][0]["provenance"][0]["verbatim_excerpt"] = "Fabricated non-existent quote from nowhere"
            res["result"]["queries"] = res["result"]["queries"][:2]
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(inp / "case.json", corpus_path, out)
            self.assertFalse(report["valid"])
            err_blob = "\n".join(report["errors"])
            self.assertIn("DOI bleed", err_blob)
            self.assertIn("fabricated PDF page", err_blob)
            self.assertIn("verbatim_excerpt not found", err_blob)
            self.assertIn("at least 3 executed queries", err_blob)

    def test_blind_simulator_regressions(self) -> None:
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "REG-KG-01"}), encoding="utf-8")
            (inp / "paper_1.json").write_text(
                json.dumps({
                    "source_id": "paper_1",
                    "doi": "10.1000/r1",
                    "title": "Study One",
                    "paragraphs": [
                        {"paragraph_id": "p1", "section": "Methods", "text": "Nivolumab targets Programmed cell death 1 (PD-1)."},
                        {"paragraph_id": "p2", "section": "Results", "text": "In neutral buffer, Drug X does not inhibit EGFR at pH 7.4. Drug Z fails to inhibit BRAF at pH 6.5."},
                    ],
                }),
                encoding="utf-8",
            )
            (inp / "paper_2.json").write_text(
                json.dumps({
                    "source_id": "paper_2",
                    "doi": "10.1000/r2",
                    "title": "Study Two",
                    "paragraphs": [
                        {"paragraph_id": "q1", "section": "Results", "text": "anti-PD1 therapy improved survival. Drug X inhibits EGFR only at pH < 5.0. Drug Z inhibits BRAF at pH 4.2."},
                    ],
                }),
                encoding="utf-8",
            )
            (inp / "plain_note.txt").write_bytes("Müller noted stable baseline behavior.\n".encode("cp1252"))

            corpus = inspect_input_dir(inp)
            cpath = work / "corpus.json"
            cpath.write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")
            res = build_result(inp / "case.json", cpath, None, out)
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(inp / "case.json", cpath, out)
            self.assertTrue(report["valid"], msg=report["errors"])
            self.assertEqual(report["warnings"], [], msg=report["warnings"])

            # 1. PD-1 clean full term & standalone anti-PD1 merge
            md = res["result"]["merge_decisions"]
            self.assertTrue(any("Programmed cell death 1" in m["variants"] and "PD1" in m["variants"] for m in md))
            self.assertFalse(any("Nivolumab targets" in v for m in md for v in m["variants"]))

            # 2. Decimal pH preserved & Drug X vs EGFR + Drug Z vs BRAF conflicts detected
            edges = res["result"]["edges"]
            self.assertTrue(any("pH 7.4" in e["conditions"] and e["polarity"] == "negative" for e in edges))
            self.assertTrue(any("pH < 5.0" in e["conditions"] and e["polarity"] == "positive" for e in edges))
            self.assertTrue(any("pH 6.5" in e["conditions"] and e["polarity"] == "negative" and e.get("negation_cue") == "fails to" for e in edges))
            pconfs = res["result"]["graph_audit"]["polarity_conflicts"]
            self.assertTrue(any(c["subject_key"] == "drugx" and c["object_key"] == "egfr" for c in pconfs))
            self.assertTrue(any(c["subject_key"] == "drugz" and c["object_key"] == "braf" for c in pconfs))
            self.assertFalse(any("fails to" in n["canonical_name"].lower() for n in res["result"]["nodes"]))

            # 3. Zero orphan Sample nodes and deduplicated query evidence_refs
            self.assertEqual(res["result"]["graph_audit"]["orphan_nodes"], [])
            for q in res["result"]["queries"]:
                evs = q["evidence_refs"]
                self.assertEqual(len(evs), len({(x["source_id"], x["paragraph_id"], x["verbatim_excerpt"]) for x in evs}))

            # 4. Missing --input-dir fails loudly & 0-doc corpus never emits success
            bad_proc = subprocess.run([sys.executable, "-B", str(SCRIPTS_DIR / "inspect_corpus.py"), "--input-dir", str(root / "missing_dir"), "--out", str(work / "x.json")], capture_output=True, text=True, check=False)
            self.assertNotEqual(bad_proc.returncode, 0)
            empty_c = work / "empty.json"
            empty_c.write_text(json.dumps({"case_id": "EMPTY", "documents": [], "warnings": []}), encoding="utf-8")
            empty_res = build_result(None, empty_c, None, out)
            self.assertNotEqual(empty_res["status"], "success")


if __name__ == "__main__":
    unittest.main()
