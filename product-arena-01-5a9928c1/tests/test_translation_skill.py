#!/usr/bin/env python3
"""Unit, negative, auditor, auto-discovery, and Harbor compliance tests for product-arena-01-5a9928c1 (V2)."""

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

from audit_bilingual_draft import audit_draft  # noqa: E402
from prepare_translation_workorder import prepare_workorder  # noqa: E402
from validate_translation_output import validate  # noqa: E402

WORKORDER_SCRIPT = SCRIPTS_DIR / "prepare_translation_workorder.py"
AUDITOR_SCRIPT = SCRIPTS_DIR / "audit_bilingual_draft.py"
VALIDATOR_SCRIPT = SCRIPTS_DIR / "validate_translation_output.py"


class TestTranslationSkillV2(unittest.TestCase):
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
        self.assertEqual(gh, "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-01-5a9928c1")

    def test_material_json_segmentation_and_no_case_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            (inp / "material.json").write_text(
                json.dumps(
                    {
                        "title": "Porous Carbon Electrodes",
                        "paragraphs": [
                            {"paragraph_id": "P1", "section": "Abstract", "text": "Capacitance reached 210 F/g at 25°C without decay [1]."},
                            {"paragraph_id": "P2", "section": "Results", "text": "Yield was significantly higher than baseline (p < 0.05)."},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (inp / "terms.json").write_text(
                json.dumps([{"source_term": "Porous Carbon", "target_term": "多孔碳"}]),
                encoding="utf-8",
            )

            proc = subprocess.run([sys.executable, "-B", str(WORKORDER_SCRIPT)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            wo = json.loads((work / "translation_workorder.json").read_text(encoding="utf-8"))
            self.assertFalse(wo["has_case_json"])
            self.assertEqual(wo["direction"], "en->zh")
            self.assertEqual(len(wo["segments"]), 3)  # title + 2 paragraphs, NOT stringified blob!

            (out / "result.json").write_text(
                json.dumps(
                    {
                        "case_id": "",
                        "status": "answered",
                        "result": {
                            "direction": "en->zh",
                            "terminology_table": wo["glossary"],
                            "bilingual_segments": [
                                {"segment_id": wo["segments"][0]["segment_id"], "source_text": wo["segments"][0]["source_text"], "translated_text": "多孔碳电极"},
                                {"segment_id": "P1", "source_text": wo["segments"][1]["source_text"], "translated_text": "在 25°C 下电容达到 210 F/g 且无衰减 [1]。"},
                                {"segment_id": "P2", "source_text": wo["segments"][2]["source_text"], "translated_text": "产率显著高于基线（p < 0.05）。"},
                            ],
                        },
                        "claims": [{"kind": "direct_translation", "evidence": "Yield was significantly higher than baseline (p < 0.05).", "source_id": "material.json", "location": "P2"}],
                        "uncertainties": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            v = subprocess.run([sys.executable, "-B", str(VALIDATOR_SCRIPT)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(v.returncode, 0, msg=v.stdout + v.stderr)
            rep = json.loads(v.stdout)
            self.assertEqual(rep["audit_summary"]["issue_count"], 0, msg=rep["warnings"])

    def test_auditor_catches_reversed_comparison_dropped_clause_and_drift(self) -> None:
        draft = {
            "result": {
                "direction": "en->zh",
                "terminology_table": [{"source_term": "adsorption", "target_term": "吸附", "locked": True}],
                "bilingual_segments": [
                    {
                        "segment_id": "S1",
                        "source_text": "Adsorption capacity was higher at 45°C [2]. Temperature stayed stable. No degradation occurred.",
                        "translated_text": "45°C 下的吸收容量低于基线。",
                    }
                ],
            }
        }
        rep = audit_draft(draft)
        cats = {iss["category"] for iss in rep["issues"]}
        self.assertIn("terminology_drift", cats)
        self.assertIn("dropped_citation", cats)
        self.assertIn("potential_dropped_clause", cats)
        self.assertIn("reversed_comparison", cats)
        self.assertIn("negation_flip_risk", cats)

    def test_zero_deadlock_vs_fatal_gates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, out = root / "input", root / "output"
            inp.mkdir()
            out.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "TR-01"}), encoding="utf-8")

            # Advisory mismatch should exit 0 with warnings (NO retry deadlock!)
            (out / "result.json").write_text(
                json.dumps(
                    {
                        "case_id": "TR-01",
                        "status": "answered",
                        "result": {
                            "bilingual_segments": [
                                {"segment_id": "S1", "source_text": "Value was 42.", "translated_text": "数值为四十二。"}
                            ]
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            rep = validate(inp / "case.json", None, out)
            self.assertTrue(rep["valid"])
            self.assertGreater(len(rep["warnings"]), 0)

            # Fatal: placeholder -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "TR-01", "result": {"text": "TBD"}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out)["valid"])

            # Fatal: wrong case_id -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "OTHER", "result": {"text": "ok"}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out)["valid"])


if __name__ == "__main__":
    unittest.main()
