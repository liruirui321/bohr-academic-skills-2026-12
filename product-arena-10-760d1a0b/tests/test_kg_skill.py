#!/usr/bin/env python3
"""Unit and negative tests for product-arena-10-760d1a0b (Reading 15 KG skill)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from build_and_query_kg import build_result  # noqa: E402
from inspect_corpus import inspect_input_dir  # noqa: E402
from validate_kg_output import validate  # noqa: E402


def create_synthetic_two_paper_case(root: Path) -> None:
    (root / "case.json").write_text(
        json.dumps(
            {
                "case_id": "TEST-KG-2P",
                "doi": "10.0000/paper1",
                "title": "Synthetic Polymer Study One",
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
                        "title": "Synthetic Polymer Study One",
                        "authors": ["Author A"],
                        "license": "CC-BY-4.0",
                        "files": ["primary-material.json"],
                        "has_pdf_pages": False,
                    },
                    {
                        "source_id": "paper_2",
                        "doi": "10.0000/paper2",
                        "title": "Synthetic Catalyst Study Two",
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
                        "text": "Sample S1 was characterized via X-Ray Diffraction (XRD) and achieved 91% accuracy.",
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
                        "text": "Catalyst C2 was measured with X-Ray Diffraction (XRD) and showed 84% yield; previous studies [4] suggested higher selectivity.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "secondary-publisher.xml").write_text(
        "<article><front><article-meta><article-id pub-id-type='doi'>10.0000/paper2</article-id>"
        "<title-group><article-title>Synthetic Catalyst Study Two</article-title></title-group>"
        "</article-meta></front><body><sec><title>Results</title>"
        "<p id='p2-1'>Catalyst C2 was measured with X-Ray Diffraction (XRD) and showed 84% yield; previous studies [4] suggested higher selectivity.</p>"
        "</sec></body></article>",
        encoding="utf-8",
    )


class TestKnowledgeGraphSkill(unittest.TestCase):
    def test_end_to_end_two_paper_pipeline_and_validator(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp = root / "input"
            work = root / "work"
            out = root / "output"
            inp.mkdir()
            work.mkdir()
            create_synthetic_two_paper_case(inp)

            corpus = inspect_input_dir(inp)
            self.assertEqual(corpus["document_count"], 2)
            self.assertEqual(corpus["documents"][0]["doi"], "10.0000/paper1")
            self.assertEqual(corpus["documents"][1]["doi"], "10.0000/paper2")
            self.assertFalse(corpus["documents"][1]["has_pdf_pages"])

            corpus_path = work / "corpus_index.json"
            corpus_path.write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", corpus_path, None)
            out.mkdir()
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")

            report = validate(inp / "case.json", corpus_path, out)
            self.assertTrue(report["valid"], msg=f"Unexpected validation errors: {report['errors']}")
            self.assertGreaterEqual(len(res["result"]["queries"]), 3)
            self.assertTrue(len(res["result"]["merge_decisions"]) >= 1)
            self.assertTrue(len(res["result"]["non_merge_conflicts"]) >= 1)

    def test_negative_rejects_fabricated_pdf_page_and_doi_bleed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp = root / "input"
            work = root / "work"
            out = root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            create_synthetic_two_paper_case(inp)

            corpus = inspect_input_dir(inp)
            corpus_path = work / "corpus_index.json"
            corpus_path.write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")
            res = build_result(inp / "case.json", corpus_path, None)

            # Inject forbidden mutations: fabricated PDF page=1 + DOI bleed + placeholder + <3 queries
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


if __name__ == "__main__":
    unittest.main()
