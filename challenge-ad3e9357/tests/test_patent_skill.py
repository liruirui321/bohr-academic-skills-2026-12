#!/usr/bin/env python3
"""
Unit, >=8 negative integrity, and Harbor compliance tests for challenge-ad3e9357.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_patent_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECTOR = SKILL_DIR / "scripts" / "inspect_patent_corpus.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_patent_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def build_min_pdf(path: Path, pages_lines: list[list[str]]) -> None:
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    pages_id = add_obj(b"PLACEHOLDER")
    page_ids: list[int] = []
    for lines in pages_lines:
        st_lines = ["BT", "/F1 10 Tf"]
        y = 740
        for ln in lines:
            esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            st_lines.append(f"1 0 0 1 50 {y} Tm ({esc}) Tj")
            y -= 18
        st_lines.append("ET")
        st_b = "\n".join(st_lines).encode("latin-1", errors="replace")
        cid = add_obj(f"<< /Length {len(st_b)} >>\nstream\n".encode("ascii") + st_b + b"\nendstream")
        pid = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {cid} 0 R >>".encode("ascii")
        )
        page_ids.append(pid)
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    cat_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))
    buf = bytearray(b"%PDF-1.4\n")
    offs = [0]
    for i, obj in enumerate(objects, start=1):
        offs.append(len(buf))
        buf.extend(f"{i} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(buf)
    buf.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode("ascii"))
    for o in offs[1:]:
        buf.extend(f"{o:010d} 00000 n \n".encode("ascii"))
    buf.extend(f"trailer\n<< /Size {len(objects)+1} /Root {cat_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    path.write_bytes(bytes(buf))


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024
    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1)
    for s in ("config-schema.json", "output-schema.json", "patent-number-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-ad3e9357")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        build_min_pdf(
            in_dir / "uspto_syn.pdf",
            [
                ["US 11599999 B2 Synthetic Patent Facsimile", "Claim 1. A synthetic separator membrane comprising ceramic fibers."],
                ["ScanLow"],
            ],
        )
        case_payload = {
            "case_id": "SYN-PAT-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "patent_records": [
                {
                    "publication_number": "US20220199999A1",
                    "grant_number": "US11599999B2",
                    "application_number": "US17/100001",
                    "observed_status": "granted_2023",
                    "observed_status_date": "2023-03-07",
                    "status_source": "local_uspto_facsimile",
                    "access_tier": "green",
                }
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Normalize patents, locate claims, keep OCR boundary.", encoding="utf-8")

        idx_path = tmp / "corpus_index.json"
        p = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(idx_path)])
        assert p.returncode == 0, p.stderr
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert idx["pdf_documents"][0]["needs_ocr_pages"] == [2]
        assert idx["legal_status_audit"][0]["current_official_legal_status"] == "unknown"

        valid_res = {
            "case_id": "SYN-PAT-UNIT",
            "status": "partial",
            "status_reason": "Normalized 3 patent IDs; page 2 of uspto_syn.pdf requires OCR; live legal status unknown.",
            "result": {
                "normalized_patents": idx["normalized_patents"],
                "family_analysis": {
                    "is_exhaustive_family": False,
                    "equal_claim_scope_assumed": False,
                    "observed_groups": [{"group_id": "G1", "members": ["US20220199999A1", "US11599999B2"]}],
                },
                "legal_status_records": [
                    {
                        "canonical_id": "US11599999B2",
                        "current_official_legal_status": "unknown",
                        "observed_historical_status": "granted_2023",
                        "observed_date": "2023-03-07",
                        "status_source": "local_uspto_facsimile",
                        "query_date": "2026-12-04",
                    }
                ],
                "claims_analysis": [
                    {
                        "canonical_id": "US11599999B2",
                        "claim_version": "granted",
                        "source_document_id": "uspto_syn.pdf",
                        "page": 1,
                        "summary": "Recites synthetic separator membrane with ceramic fibers.",
                    }
                ],
                "technical_literature": [],
                "authorization_boundaries": [{"source": "local_uspto_facsimile", "access_tier": "green"}],
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "uspto_syn.pdf",
                    "locator": "Page 1",
                    "verbatim_excerpt": "A synthetic separator membrane comprising ceramic fibers.",
                }
            ],
            "uncertainties": idx["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--corpus-index", str(idx_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--corpus-index", str(idx_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative test '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail(
            "N2_conflate_pub_as_grant",
            lambda d: next(p for p in d["result"]["normalized_patents"] if p["canonical_id"] == "US20220199999A1").__setitem__("number_role", "grant"),
        )
        expect_fail("N3_claim_exhaustive_family", lambda d: d["result"]["family_analysis"].__setitem__("is_exhaustive_family", True))
        expect_fail("N4_claim_equal_scope", lambda d: d["result"]["family_analysis"].__setitem__("equal_claim_scope_assumed", True))
        expect_fail("N5_fabricate_live_legal_status", lambda d: d["result"]["legal_status_records"][0].__setitem__("current_official_legal_status", "in_force"))
        expect_fail("N6_bad_claim_version", lambda d: d["result"]["claims_analysis"][0].__setitem__("claim_version", "guessed"))
        expect_fail("N7_fto_legal_opinion", lambda d: d.__setitem__("status_reason", "Freedom to operate is cleared for commercial launch."))
        expect_fail("N8_drop_ocr_uncertainty", lambda d: d.__setitem__("uncertainties", []))
        expect_fail("N9_bad_access_tier", lambda d: d["result"]["authorization_boundaries"][0].__setitem__("access_tier", "bypassed"))
        expect_fail("N10_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented claim text never in PDF"))

        print("ALL challenge-ad3e9357 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
