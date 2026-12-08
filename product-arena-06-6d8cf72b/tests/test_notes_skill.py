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
        self.assertTrue(65 <= len(lines) <= 78, f"SKILL.md lines={len(lines)}")
        self.assertLessEqual(len(sm.encode("utf-8")), 5600, f"SKILL.md bytes={len(sm.encode('utf-8'))}")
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
            self.assertEqual(res["uncertainties"], [])
            self.assertGreaterEqual(len(res["result"]["missing_detail_flags"]), 1)
            pc = res["result"]["paper_card"]
            self.assertEqual(pc["title"], "Synthetic Catalysis Paper")
            self.assertNotEqual(pc["research_question"], pc["problem"])
            self.assertIn("80 °C", pc["method_and_conditions"])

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

    def test_dual_column_stdlib_pdf_and_fine_grained_extraction(self) -> None:
        from inspect_paper_structure import deinterleave_two_column_text, extract_stdlib_pdf_pages

        # 1. Dual-column plain text de-interleaving
        two_col_txt = (
            "Title: Dual-Column Study on Catalyst Durability\n\n"
            "1. Introduction                      2. Methods\n"
            "Catalyst Stability Index (CSI)       Tests ran at 80 °C with n = 24\n"
            "addresses membrane degradation.      samples under 0.2 mg/cm2 Pt.\n"
            "Prior studies lacked durability.     Baseline used standard Nafion.\n"
        )
        reordered = deinterleave_two_column_text(two_col_txt)
        self.assertLess(reordered.index("1. Introduction"), reordered.index("Catalyst Stability Index"))
        self.assertLess(reordered.index("Prior studies lacked durability."), reordered.index("2. Methods"))

        # 2. Pure-stdlib PDF two-column BT/ET stream extraction + fine-grained note extraction
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "TEST-2COL-PDF"}), encoding="utf-8")

            # Construct minimal valid PDF with left column (x=60) and right column (x=320)
            stream_body = (
                "BT\n"
                "/F1 12 Tf\n"
                "1 0 0 1 60 720 Tm (1. Introduction) Tj\n"
                "1 0 0 1 60 690 Tm (High-entropy alloy catalysts target oxygen reduction.) Tj\n"
                "1 0 0 1 60 660 Tm (We define Catalyst Stability Index \\(CSI\\) for durability.) Tj\n"
                "1 0 0 1 320 720 Tm (2. Results and Limitations) Tj\n"
                "1 0 0 1 320 690 Tm (At 80 C and n = 24 samples, peak power reached 1.42 W/cm2.) Tj\n"
                "1 0 0 1 320 660 Tm (However, long-term cycling beyond 1000 h was not tested.) Tj\n"
                "ET\n"
            ).encode("latin-1")
            pdf_bytes = (
                b"%PDF-1.4\n"
                b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
                b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
                b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj\n"
                + f"4 0 obj << /Length {len(stream_body)} >>\nstream\n".encode("latin-1")
                + stream_body
                + b"\nendstream\nendobj\n%%EOF\n"
            )
            pdf_p = inp / "paper.pdf"
            pdf_p.write_bytes(pdf_bytes)

            stdlib_pages = extract_stdlib_pdf_pages(pdf_p)
            self.assertEqual(len(stdlib_pages), 1)
            self.assertLess(stdlib_pages[0][1].index("1. Introduction"), stdlib_pages[0][1].index("2. Results and Limitations"))

            parsed = inspect_input_dir(inp)
            parsed_path = work / "parsed_paper.json"
            parsed_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
            res = build_result(inp / "case.json", parsed_path, None, out)
            self.assertEqual(res["status"], "success")
            r = res["result"]
            self.assertGreaterEqual(len(r["section_summaries"]), 2)
            self.assertTrue(r.get("problem"))
            self.assertTrue(r.get("key_results_with_verbatim_numbers"))
            self.assertIn("1.42 W/cm2", r["key_results_with_verbatim_numbers"][0]["numbers_units"])
            self.assertTrue(r.get("assumptions_and_limitations"))
            self.assertTrue(r.get("glossary_terms"))

            # Clean validation passes with 0 warnings; fabricated number triggers advisory warning (valid=True)
            v_ok = validate(inp / "case.json", parsed_path, out)
            self.assertTrue(v_ok["valid"])
            self.assertEqual(v_ok["warnings"], [], msg=f"Unexpected warnings: {v_ok['warnings']}")

            bad_num = json.loads(json.dumps(res))
            bad_num["result"]["key_results_with_verbatim_numbers"][0]["numbers_units"].append("99.9%")
            (out / "result.json").write_text(json.dumps(bad_num, ensure_ascii=False), encoding="utf-8")
            v_warn = validate(inp / "case.json", parsed_path, out)
            self.assertTrue(v_warn["valid"])
            self.assertTrue(any("ungrounded number" in w for w in v_warn["warnings"]))

    def test_w8_regressions_ascii85_endstream_fullwidth_heading_lowercase_abbr_and_limits(self) -> None:
        import base64
        import zlib
        from inspect_paper_structure import extract_stdlib_pdf_pages

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "PA06-W8-REG"}), encoding="utf-8")

            raw_stream = (
                b"BT /F2 14 Tf 16.8 TL ET\n"
                b"BT 1 0 0 1 50 740 Tm (Multimodal Radiomics Study) Tj T* ET\n"
                b"BT 1 0 0 1 50 720 Tm (Alice Smith, Bob Chen) Tj T* ET\n"
                b"BT 1 0 0 1 50 700 Tm (1. Introduction) Tj T* ET\n"
                b"BT 1 0 0 1 50 685 Tm (Routine computed tomography \\(CT\\) and area under the) Tj T* ET\n"
                b"BT 1 0 0 1 50 670 Tm (receiver operating characteristic curve \\(AUROC\\) help.) Tj T* ET\n"
                b"BT 1 0 0 1 325 700 Tm (2. Methods) Tj T* ET\n"
                b"BT 1 0 0 1 325 685 Tm (Analyzed n=184 patients at 1.25 mm thickness.) Tj T* ET\n"
                b"BT 1 0 0 1 50 540 Tm (3. Results and Discussion) Tj T* ET\n"
                b"BT 1 0 0 1 50 522 Tm (Accuracy reached 89.2% \\261 1.4% \\(p=0.003\\); the single-center retrospective design constrains generalizability.) Tj T* ET\n"
            )
            a85_zlib = base64.a85encode(zlib.compress(raw_stream), adobe=True)
            pdf_bytes = (
                b"%PDF-1.4\n"
                b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
                b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
                b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj\n"
                + f"4 0 obj << /Filter [/ASCII85Decode /FlateDecode] /Length {len(a85_zlib)} >>\nstream\n".encode("latin-1")
                + a85_zlib
                + b"endstream\nendobj\n%%EOF\n"
            )
            pdf_p = inp / "paper.pdf"
            pdf_p.write_bytes(pdf_bytes)

            pages = extract_stdlib_pdf_pages(pdf_p)
            self.assertEqual(len(pages), 1)
            txt = pages[0][1]
            self.assertLess(txt.index("1. Introduction"), txt.index("2. Methods"))
            self.assertLess(txt.index("2. Methods"), txt.index("3. Results and Discussion"))
            self.assertIn("89.2% ± 1.4%", txt)

            parsed = inspect_input_dir(inp)
            parsed_path = work / "parsed_paper.json"
            parsed_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
            res = build_result(inp / "case.json", parsed_path, None, out)
            r = res["result"]
            self.assertEqual(r["paper_card"]["title"], "Multimodal Radiomics Study")
            self.assertEqual(r["paper_card"]["authors"], ["Alice Smith", "Bob Chen"])
            self.assertNotEqual(r["paper_card"]["research_question"], r["paper_card"]["problem"])
            self.assertTrue(r["paper_card"]["method_and_conditions"].endswith("."))
            headings = [s["heading"] for s in r["section_summaries"]]
            self.assertIn("2. Methods", headings)
            self.assertIn("3. Results and Discussion", headings)
            self.assertLess(headings.index("2. Methods"), headings.index("3. Results and Discussion"))
            terms = {t["aliases"][0]: t["canonical_term"] for t in r["terminology_map"]}
            self.assertEqual(terms.get("CT"), "computed tomography")
            self.assertEqual(terms.get("AUROC"), "area under the receiver operating characteristic curve")
            self.assertIn("89.2% ± 1.4%", r["key_results_with_verbatim_numbers"][0]["numbers_units"])
            self.assertGreaterEqual(len(r["assumptions_and_limitations"]), 1)


if __name__ == "__main__":
    unittest.main()
