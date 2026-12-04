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
        self.assertTrue(100 <= len(lines) <= 200, msg=f"SKILL.md lines={len(lines)}")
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


if __name__ == "__main__":
    unittest.main()
