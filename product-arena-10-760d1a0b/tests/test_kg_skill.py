#!/usr/bin/env python3
"""Unit, multi-hop query, conflict audit, auto-discovery, and Harbor tests for product-arena-10-760d1a0b (V2)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from build_and_query_kg import build_result, execute_graph_query  # noqa: E402
from inspect_corpus import inspect_input_dir  # noqa: E402
from validate_kg_output import validate  # noqa: E402

INSPECTOR = SCRIPTS_DIR / "inspect_corpus.py"
BUILDER = SCRIPTS_DIR / "build_and_query_kg.py"
VALIDATOR = SCRIPTS_DIR / "validate_kg_output.py"


class TestKnowledgeGraphSkillV2(unittest.TestCase):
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
        self.assertEqual(gh, "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-10-760d1a0b")

    def test_multipaper_kg_multihop_conflicts_and_auto_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()

            (inp / "primary-material.json").write_text(
                json.dumps({
                    "source_id": "paper_1",
                    "doi": "10.1000/syn.p1",
                    "title": "Paper One Catalyst Study",
                    "authors": ["Alice Chen"],
                    "paragraphs": [
                        {"paragraph_id": "P1-1", "section": "Methods", "text": "We used Graph Attention Network (GAT) evaluated on Tox21 dataset, reaching AUC of 0.91 and outperforming baseline."},
                        {"paragraph_id": "P1-2", "section": "Discussion", "text": "Previous studies [1] suggested Selective Catalyst (SC) may vary."},
                    ],
                }),
                encoding="utf-8",
            )
            (inp / "secondary-material.json").write_text(
                json.dumps({
                    "source_id": "paper_2",
                    "doi": "10.1000/syn.p2",
                    "title": "Paper Two Polymer Study",
                    "authors": ["Bob Lin"],
                    "paragraphs": [
                        {"paragraph_id": "P2-1", "section": "Results", "text": "Graph Attention Network (GAT) was tested on ESOL dataset with RMSE of 0.42. Super Capacitor (SC) showed high stability."}
                    ],
                }),
                encoding="utf-8",
            )
            # Same-paper XML format for paper_2 must deduplicate under paper_2
            (inp / "secondary-publisher.xml").write_text(
                "<article><front><article-meta><article-id pub-id-type='doi'>10.1000/syn.p2</article-id><title-group><article-title>Paper Two Polymer Study</article-title></title-group></article-meta></front><body><p id='P2-1'>Graph Attention Network (GAT) XML copy.</p></body></article>",
                encoding="utf-8",
            )

            # Run WITHOUT case.json via cwd auto-discovery
            p1 = subprocess.run([sys.executable, "-B", str(INSPECTOR)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p1.returncode, 0, msg=p1.stderr)
            idx = json.loads((work / "corpus_index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["document_count"], 2)

            p2 = subprocess.run([sys.executable, "-B", str(BUILDER)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p2.returncode, 0, msg=p2.stderr)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "answered")
            self.assertTrue((out / "knowledge_graph.json").exists())
            self.assertTrue((out / "knowledge_graph.cypher").exists())
            # Cross-paper shared concept GAT merged as abstract concept, while homonym SC kept separate!
            self.assertTrue(any("GAT" in m["variants"] for m in res["result"]["merge_decisions"]))
            self.assertTrue(any(c["candidate_term"] == "SC" for c in res["result"]["non_merge_conflicts"]))
            self.assertGreaterEqual(len(res["result"]["queries"]), 3)
            self.assertGreaterEqual(res["result"]["queries"][0]["matched_paths_count"], 1)

            # Direct multi-hop traversal test
            mh = execute_graph_query(res["result"]["nodes"], res["result"]["edges"], start_types={"Sample"}, max_hops=2)
            self.assertTrue(any(len(path) >= 3 for path in mh["paths"]))

            p3 = subprocess.run([sys.executable, "-B", str(VALIDATOR)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p3.returncode, 0, msg=p3.stdout + p3.stderr)

    def test_zero_deadlock_vs_fatal_gates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, out = root / "input", root / "output"
            inp.mkdir()
            out.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "KG-V2"}), encoding="utf-8")

            # Advisory check (<3 queries, missing non_merge_conflicts) exits 0 with warnings
            (out / "result.json").write_text(json.dumps({"case_id": "KG-V2", "status": "answered", "result": {"nodes": [], "queries": []}}), encoding="utf-8")
            rep = validate(inp / "case.json", None, out)
            self.assertTrue(rep["valid"])
            self.assertGreater(len(rep["warnings"]), 0)

            # Fatal: placeholder -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "KG-V2", "result": {"note": "TBD"}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out)["valid"])

            # Fatal: wrong case_id -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "WRONG", "result": {"a": 1}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out)["valid"])


if __name__ == "__main__":
    unittest.main()
