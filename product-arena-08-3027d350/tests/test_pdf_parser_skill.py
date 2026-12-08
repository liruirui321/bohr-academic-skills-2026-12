#!/usr/bin/env python3
"""Unit, negative, auto-discovery, zero-deadlock, and Harbor compliance tests for product-arena-08-3027d350 (V2)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from inspect_and_parse_pdf import inspect_and_parse  # noqa: E402
from validate_parse_output import validate  # noqa: E402

PARSER = SCRIPTS_DIR / "inspect_and_parse_pdf.py"
VALIDATOR = SCRIPTS_DIR / "validate_parse_output.py"


def build_synthetic_pdf(path: Path, pages_ops: list[list[tuple[float, float, str]]]) -> None:
    """Pure-stdlib PDF 1.4 writer with WinAnsiEncoding supporting ± ° µ."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    pages_id = add_obj(b"PLACEHOLDER_PAGES")
    page_ids: list[int] = []

    for ops in pages_ops:
        stream_lines = ["BT", "/F1 10 Tf"]
        for x, y, txt in ops:
            esc = txt.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream_lines.append(f"1 0 0 1 {x:.1f} {y:.1f} Tm ({esc}) Tj")
        stream_lines.append("ET")
        st_bytes = "\n".join(stream_lines).encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(st_bytes)} >>\nstream\n".encode("ascii") + st_bytes + b"\nendstream"
        )
        pid = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(pid)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(buf))


class TestPdfParserV2(unittest.TestCase):
    def test_harbor_package_compliance(self) -> None:
        files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
        self.assertTrue(1 <= len(files) <= 50)
        total_bytes = 0
        for f in files:
            self.assertFalse(f.is_symlink(), msg=f"Symlink forbidden: {f}")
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
        self.assertTrue(65 <= len(lines) <= 74, msg=f"SKILL.md lines={len(lines)}")
        self.assertLessEqual(len(skill_md.encode("utf-8")), 5600, msg="SKILL.md exceeds 5.6KB")
        m = re.match(r"^---\n(.*?)\n---", skill_md, re.DOTALL)
        self.assertIsNotNone(m)
        for k in ("name:", "version:", "description:"):
            self.assertIn(k, m.group(1))
        self.assertIn("/app/output/result.json", skill_md)

        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(gh, "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-08-3027d350")

    def test_multicolumn_table_and_no_case_json_auto_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp = root / "input"
            work = root / "work"
            out = root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()

            build_synthetic_pdf(
                inp / "two_col.pdf",
                [
                    [
                        (50, 760, "Journal Header 2026"),
                        (120, 720, "Two-Column Synthetic Study"),
                        (50, 680, "1. Introduction"),
                        (50, 662, "Left column first paragraph at 45°C ± 0.5°C."),
                        (330, 680, "2. Results"),
                        (330, 662, "Right column uptake reached 142.5 mg/g."),
                        (290, 30, "1"),
                    ],
                    [
                        (50, 760, "Journal Header 2026"),
                        (50, 710, "Table 1. Synthetic Uptake Summary"),
                        (50, 690, "Material"), (200, 690, "Temp (°C)"), (330, 690, "Uptake (mg/g)"),
                        (50, 674, "MOF-Syn1"), (200, 674, "45"), (330, 674, "142.5"),
                        (290, 30, "2"),
                    ],
                ],
            )
            # Run parser via cwd auto-discovery WITHOUT case.json
            proc = subprocess.run(
                [sys.executable, "-B", str(PARSER)],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            parsed = json.loads((work / "parsed_document.json").read_text(encoding="utf-8"))
            self.assertFalse(parsed["has_case_json"])
            doc = parsed["documents"][0]
            self.assertEqual(doc["page_count"], 2)
            self.assertIn("two_column", doc["layout_types_detected"])
            texts = [b["text"] for b in doc["blocks"] if b["page"] == 1]
            intro_idx = next(i for i, t in enumerate(texts) if "Introduction" in t)
            left_idx = next(i for i, t in enumerate(texts) if "Left column" in t)
            right_idx = next(i for i, t in enumerate(texts) if "Right column" in t)
            self.assertLess(intro_idx, left_idx)
            self.assertLess(left_idx, right_idx)
            self.assertGreaterEqual(len(doc["tables"]), 1)

            # Write result.json using answered/claims style (zero deadlock!)
            (out / "result.json").write_text(
                json.dumps(
                    {
                        "case_id": "",
                        "status": "answered",
                        "result": {"tables": doc["tables"], "answers": [{"q": "uptake", "a": "142.5 mg/g"}]},
                        "claims": [{"kind": "direct_extract", "evidence": "Right column uptake reached 142.5 mg/g.", "source_id": "two_col.pdf", "location": "p.1"}],
                        "uncertainties": [],
                    }
                ),
                encoding="utf-8",
            )
            v = subprocess.run([sys.executable, "-B", str(VALIDATOR)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(v.returncode, 0, msg=v.stdout + v.stderr)

    def test_zero_deadlock_advisory_warnings_vs_fatal_gates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, out = root / "input", root / "output"
            inp.mkdir()
            out.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "READ01-TEST"}), encoding="utf-8")

            # 1. Advisory schema style differences should exit 0 with warnings
            (out / "result.json").write_text(
                json.dumps({"case_id": "READ01-TEST", "status": "answered", "result": {"summary": "Parsed cleanly."}}),
                encoding="utf-8",
            )
            rep = validate(inp / "case.json", None, out)
            self.assertTrue(rep["valid"])
            self.assertGreater(len(rep["warnings"]), 0)

            # 2. Fatal: wrong case_id -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "WRONG", "result": {"a": 1}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out)["valid"])

            # 3. Fatal: placeholder -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "READ01-TEST", "result": {"a": "TODO fill"}}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out)["valid"])

            # 4. Fatal: empty deliverable -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "READ01-TEST", "result": {}, "claims": []}), encoding="utf-8")
            self.assertFalse(validate(inp / "case.json", None, out)["valid"])

    def test_ascii85_flatedecode_and_reading_order_and_non_pdf(self) -> None:
        import base64
        import zlib
        from inspect_and_parse_pdf import fallback_stdlib_pdf_pages

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp = root / "input"
            inp.mkdir()

            # Build an ASCII85+FlateDecode PDF where 3. Results is at higher Y in col 1 than 2. Methods in col 0
            stream_txt = "\n".join([
                "BT", "/F1 10 Tf",
                "1 0 0 1 120 740 Tm (Two-Column Precision Study) Tj",
                "1 0 0 1 50 680 Tm (1. Introduction) Tj",
                "1 0 0 1 50 660 Tm (Baseline potential was -12.4) Tj",
                "1 0 0 1 50 640 Tm (2. Methods) Tj",
                "1 0 0 1 50 620 Tm (Sample thickness was 80 um at 45 C.) Tj",
                "1 0 0 1 330 680 Tm (3. Results) Tj",
                "1 0 0 1 330 660 Tm (Power density reached 1.42 W/cm2 with -0.3% drift.) Tj",
                "ET",
            ]).encode("latin-1")
            comp = base64.a85encode(zlib.compress(stream_txt), adobe=True)
            pdf_bytes = (
                b"%PDF-1.4\n"
                b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
                b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
                b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n"
                b"4 0 obj\n<< /Filter [/ASCII85Decode /FlateDecode] /Length " + str(len(comp)).encode("ascii") + b" >>\nstream\n"
                + comp + b"\nendstream\nendobj\n%%EOF\n"
            )
            a85_pdf = inp / "a85_two_col.pdf"
            a85_pdf.write_bytes(pdf_bytes)

            # Verify stdlib ASCII85+FlateDecode fallback directly
            raw_pages = fallback_stdlib_pdf_pages(a85_pdf)
            self.assertEqual(len(raw_pages), 1)
            raw_joined = " ".join(l["text"] for l in raw_pages[0]["lines"])
            self.assertIn("2. Methods", raw_joined)
            self.assertIn("3. Results", raw_joined)

            # Companion HTML, XML, LaTeX, Markdown inputs
            (inp / "supp.html").write_text(
                "<html><body><h1>4. Supplementary</h1><p>Shift was -12.4 ± 0.3%.</p>"
                "<table><caption>Table S1</caption><tr><th>A</th><th>B</th></tr><tr><td>X</td><td>1.42 W/cm2</td></tr></table>"
                "</body></html>",
                encoding="utf-8",
            )
            (inp / "supp.tex").write_text(
                "\\section{5. Appendix}\n\\begin{tabular}{ll}\nIon & Value \\\\\nLi & 45 \\\\\n\\end{tabular}\n",
                encoding="utf-8",
            )

            parsed = inspect_and_parse(inp)
            self.assertEqual(parsed["status"], "success")
            pdf_doc = next(d for d in parsed["documents"] if d["source_document_id"] == "a85_two_col.pdf")
            joined = " ".join(b["text"] for b in pdf_doc["blocks"])
            self.assertLess(joined.index("2. Methods"), joined.index("3. Results"))
            self.assertIn("-0.3%", joined)
            self.assertIn("1.42 W/cm2", joined)

            html_doc = next(d for d in parsed["documents"] if d["source_document_id"] == "supp.html")
            self.assertEqual(len(html_doc["tables"]), 1)
            self.assertTrue(any("-12.4 ± 0.3%" in q["value"] for q in html_doc["numerical_quantities"]))

            tex_doc = next(d for d in parsed["documents"] if d["source_document_id"] == "supp.tex")
            self.assertEqual(len(tex_doc["tables"]), 1)

    def test_degraded_encrypted_scanned_and_cid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp = root / "input"
            inp.mkdir()
            # 1. Encrypted PDF stub
            (inp / "locked.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Encrypt 2 0 R >>\nendobj\n%%EOF\n")
            # 2. Scanned PDF with no text layer
            build_synthetic_pdf(inp / "scanned.pdf", [[]])
            # 3. PDF with CID / PUA encoding anomaly
            build_synthetic_pdf(inp / "garbled.pdf", [[(50, 700, "1. Introduction"), (50, 680, "Delta (cid:12) value was 5.0 mg/g.")]])

            parsed = inspect_and_parse(inp)
            self.assertEqual(parsed["status"], "partial")
            by_id = {d["source_document_id"]: d for d in parsed["documents"]}
            self.assertTrue(by_id["locked.pdf"]["encrypted"])
            self.assertEqual(by_id["scanned.pdf"]["unreadable_pages"], [1])
            garbled_issues = {u["issue_type"] for u in by_id["garbled.pdf"]["uncertainties"]}
            self.assertIn("symbol_encoding_uncertainty", garbled_issues)

    def test_blind_sim2_regressions(self) -> None:
        import base64
        import zlib
        from inspect_and_parse_pdf import fallback_stdlib_pdf_pages

        with tempfile.TemporaryDirectory() as td:
            inp = Path(td) / "input"
            inp.mkdir()

            # 1. Stdlib PDF: nested parens + <~...~> + Td reset across BT..ET
            st = "\n".join([
                "BT", "55 700 Td", "(Table 1 (continued). Summary) Tj", "ET",
                "BT", "55 680 Td", "(Cohort A    -12.4% +/- 0.8%    15.0 mg/kg) Tj", "ET",
                "BT", "55 660 Td", "(Cohort B    -3.2% +/- 0.4%     5.0 mg/kg) Tj", "ET",
            ]).encode("latin-1")
            comp = base64.a85encode(zlib.compress(st), adobe=True)
            pdf_bytes = (
                b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
                b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
                b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n"
                b"4 0 obj\n<< /Filter [/ASCII85Decode /FlateDecode] /Length " + str(len(comp)).encode("ascii") + b" >>\nstream\n"
                + comp + b"\nendstream\nendobj\n%%EOF\n"
            )
            (inp / "borderless.pdf").write_bytes(pdf_bytes)
            raw_p = fallback_stdlib_pdf_pages(inp / "borderless.pdf")
            self.assertEqual(len(raw_p), 1)
            self.assertEqual(raw_p[0]["lines"][0]["text"], "Table 1 (continued). Summary")
            # Verify Td did NOT accumulate (xMin should stay 55.0 on 3rd BT block, not 165.0)
            self.assertEqual(raw_p[0]["lines"][2]["xMin"], 55.0)

            # 2. HTML colspan merged_cell_warning + compound unit mg/kg
            (inp / "t.html").write_text(
                "<html><body><table><caption>Table 1</caption>"
                "<tr><th colspan=\"2\">Arm</th><th>Dose</th></tr>"
                "<tr><td>Cohort A</td><td>-12.4% &plusmn; 0.8%</td><td>15.0 mg/kg</td></tr>"
                "</table></body></html>",
                encoding="utf-8",
            )
            # 3. Markdown table numerical_quantities
            (inp / "t.md").write_text(
                "## Table 1\n\n| Group | Delta | Dose |\n| --- | --- | --- |\n| A | -12.4% ± 0.8% | 15.0 mg/kg |\n",
                encoding="utf-8",
            )
            # 4. LaTeX table caption, no duplicate para, \pm -> ±
            (inp / "t.tex").write_text(
                "\\section{3. Results}\nObserved $-12.4\\% \\pm 0.8\\%$ at $15.0\\text{ mg/kg}$.\n"
                "\\begin{tabular}{lll}\nGroup & Change & Dose \\\\\nA & -12.4\\% \\pm 0.8\\% & 15.0 mg/kg \\\\\n\\end{tabular}\n"
                "\\caption{Table 1 (continued). LaTeX summary}\n",
                encoding="utf-8",
            )

            parsed = inspect_and_parse(inp)
            self.assertEqual(parsed["status"], "success")
            by_id = {d["source_document_id"]: d for d in parsed["documents"]}

            bdoc = by_id["borderless.pdf"]
            self.assertEqual(len(bdoc["tables"]), 1)
            self.assertEqual(bdoc["tables"][0]["continues_table_num"], "1")
            self.assertIn("15.0 mg/kg", [q["value"] for q in bdoc["numerical_quantities"]])

            hdoc = by_id["t.html"]
            self.assertTrue(hdoc["tables"][0]["merged_cell_warning"])

            mdoc = by_id["t.md"]
            mvals = [q["value"] for q in mdoc["numerical_quantities"]]
            self.assertIn("15.0 mg/kg", mvals)
            self.assertIn("-12.4% ± 0.8%", mvals)

            tdoc = by_id["t.tex"]
            self.assertEqual(tdoc["captions"][0]["kind"], "table_caption")
            self.assertEqual(tdoc["tables"][0]["continues_table_num"], "1")
            self.assertEqual(len([b for b in tdoc["blocks"] if "LaTeX summary" in b["text"]]), 1)
            self.assertIn("-12.4% ± 0.8%", " ".join(b["text"] for b in tdoc["blocks"]))

    def test_stdlib_tf_fontsize_and_wrapped_twocol_gutter(self) -> None:
        import base64
        import zlib
        from inspect_and_parse_pdf import parse_single_pdf, probe_tools

        with tempfile.TemporaryDirectory() as td:
            st = "\n".join([
                "BT /F1 14 Tf 55 700 Td (A Spanning Study on Dual-Column Dose Response Kinetics) Tj ET",
                "BT /F1 10 Tf 55 630 Td (2. Methods) Tj ET",
                "BT /F1 10 Tf 55 610 Td (Mice received 15.0 mg/kg intravenously and were) Tj ET",
                "BT /F1 10 Tf 55 594 Td (Control cohorts received saline vehicle without drug.) Tj ET",
                "BT /F1 10 Tf 330 638 Td (3. Results) Tj ET",
                "BT /F1 10 Tf 330 618 Td (Treatment induced a -12.4% +/- 0.8% volume reduction.) Tj ET",
            ]).encode("latin-1")
            comp = base64.a85encode(zlib.compress(st), adobe=True)
            pdf_bytes = (
                b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
                b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
                b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n"
                b"4 0 obj\n<< /Filter [/ASCII85Decode /FlateDecode] /Length " + str(len(comp)).encode("ascii") + b" >>\nstream\n"
                + comp + b"\nendstream\nendobj\n%%EOF\n"
            )
            p = Path(td) / "wrapped_a85.pdf"
            p.write_bytes(pdf_bytes)
            doc = parse_single_pdf(p, probe_tools())
            self.assertEqual(doc["extraction_backend"], "stdlib_pdf_stream")
            self.assertIn("two_column", doc["layout_types_detected"])
            self.assertEqual(doc["blocks"][0]["font_size"], 14.0)
            self.assertTrue(doc["blocks"][0]["is_spanning"])
            self.assertEqual(doc["blocks"][0]["block_type"], "heading")
            joined = " ".join(b["text"] for b in doc["blocks"])
            self.assertLess(joined.index("2. Methods"), joined.index("3. Results"))


if __name__ == "__main__":
    unittest.main()
