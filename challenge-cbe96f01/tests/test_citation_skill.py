#!/usr/bin/env python3
"""
Self-contained V2 verification suite for challenge-cbe96f01 (citation-fact-verifier).
Covers:
  - Harbor UTF-8 / size / file-count / no-forbidden-files / YAML frontmatter compliance
  - PDF (with hyphenation cleanup), DOCX, BIB, TXT extraction & < 2s preflight
  - Numbered [k], author-year (Author, Year), and .bib orphan/uncited detection
  - Claim-citation cross-check + numeric verbatim cross-check (N/n, %, p-values, CI)
  - Missing case.json + flexible auto-discovery resilience (zero traceback)
  - Dynamic output_contract enforcement
  - Non-deadlocking validator: critical_errors -> exit 1, advisory warnings -> exit 0 + warning detected

Run with: PYTHONDONTWRITEBYTECODE=1 python3 -B submissions/challenge-cbe96f01/tests/test_citation_skill.py
"""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

try:
    import fitz  # PyMuPDF (used only for generating temporary test PDF fixtures)
except ImportError:
    fitz = None  # type: ignore

SKILL_DIR = Path(__file__).resolve().parents[1]
INSPECT = SKILL_DIR / "scripts" / "inspect_citation_case.py"
AUDIT = SKILL_DIR / "scripts" / "audit_citation_output.py"
EXPECTED_GH_URL = "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-cbe96f01"


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def make_synthetic_docx(path: Path, paragraphs: list[str]) -> None:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


def make_synthetic_pdf(path: Path, pages_text: list[str]) -> None:
    if fitz is not None:
        doc = fitz.open()
        for ptxt in pages_text:
            page = doc.new_page()
            if ptxt.strip():
                page.insert_text((50, 72), ptxt, fontsize=11)
        doc.save(path)
        doc.close()
        return
    # Pure-stdlib minimal PDF writer fallback
    objects: list[bytes] = []
    page_ids: list[int] = []
    next_id = 3
    for ptxt in pages_text:
        content_lines = ["BT", "/F1 11 Tf", "50 750 Td"]
        for line in ptxt.splitlines():
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            content_lines.append(f"({safe}) Tj T*")
        content_lines.append("ET")
        stream_bytes = "\n".join(content_lines).encode("latin-1", errors="replace")
        content_id = next_id
        page_id = next_id + 1
        next_id += 2
        page_ids.append(page_id)
        objects.append(f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode() + stream_bytes + b"\nendstream\nendobj\n")
        objects.append(f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> /Contents {content_id} 0 R >>\nendobj\n".encode())
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    header = b"%PDF-1.4\n"
    catalog = b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    pages_obj = f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>\nendobj\n".encode()
    all_objs = [catalog, pages_obj] + objects
    out = bytearray(header)
    offsets = [0]
    for obj in all_objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    path.write_bytes(bytes(out))


def base_valid_result(
    case_id: str,
    file_name: str,
    page: int | None,
    loc: str,
    quote: str,
    ref_file: str,
    ref_loc: str,
    ref_quote: str,
) -> dict:
    return {
        "case_id": case_id,
        "result": {
            "summary": {"overall_assessment": "Verified citation & fact audit."},
            "findings": [
                {
                    "finding_id": "F01",
                    "facet": "citation_support",
                    "category": "insufficient_evidence",
                    "severity": "major",
                    "severity_rationale": "Over-claim extends in-vitro result to clinical outcome.",
                    "citation_support_verdict": "partial_support",
                    "verification_status": "verified_defect",
                    "location": {
                        "file": file_name,
                        "section": "Introduction",
                        "page": page,
                        "paragraph": 1,
                        "locator_string": loc,
                    },
                    "source_quote": quote,
                    "claim_or_target": "Clinical cure claim citing [1]",
                    "judgment_basis": "Provided source excerpt [1] only supports in-vitro inhibition.",
                    "recommendation": "Revise Introduction sentence citing [1] to reflect in-vitro evidence only.",
                    "evidence_ids": ["E01", "E02"],
                },
                {
                    "finding_id": "F02",
                    "facet": "citation_support",
                    "category": "insufficient_evidence",
                    "severity": "minor",
                    "severity_rationale": "External citation [2] absent from input bundle.",
                    "citation_support_verdict": "unable_to_determine",
                    "verification_status": "pending_review",
                    "location": {
                        "file": file_name,
                        "section": "Introduction",
                        "page": page,
                        "paragraph": 1,
                        "locator_string": loc,
                    },
                    "source_quote": quote,
                    "claim_or_target": "External claim [2] pending full text",
                    "judgment_basis": "Full text for [2] is not provided offline; marked pending_review.",
                    "recommendation": "Provide reference [2] PDF or verified excerpt before final sign-off.",
                    "evidence_ids": ["E01"],
                },
            ],
            "facet_coverage": {
                "factual_verification": "issue_found",
                "citation_support": "issue_found",
                "method_design": "checked",
                "statistical_reporting": "checked",
                "argument_chain": "issue_found",
                "academic_norms": "checked",
            },
            "passed_items": [],
            "pending_review_items": [{"finding_id": "F02", "reason": "External reference [2] not provided."}],
            "unchecked_items": [],
        },
        "evidence": [
            {
                "evidence_id": "E01",
                "finding_id": "F01",
                "source_file": file_name,
                "locator": loc,
                "verbatim_excerpt": quote,
                "source_status": "verified_in_input",
            },
            {
                "evidence_id": "E02",
                "finding_id": "F01",
                "source_file": ref_file,
                "locator": ref_loc,
                "verbatim_excerpt": ref_quote,
                "source_status": "verified_in_input",
            },
        ],
        "status": {"code": "partial", "reason": "Reference [2] full text unavailable offline."},
        "uncertainties": ["Reference [2] full text missing from bundle."],
        "changes": [],
    }


def test_pdf_bib_author_year_numeric_and_cross_checks() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1 = tmp / "case_v2"
        c1.mkdir()

        # Multi-page PDF with hyphenation, numbered [1]/[2]/[9], author-year (Smith, 2020) and orphan (Ghost, 2018),
        # plus cross-section numeric discrepancies (N=120 vs n=75, 42%, p<0.01, 95% CI 1.1-2.4)
        p1 = (
            "Abstract\nWe enrolled N = 120 patients with hyper-\ntension (p < 0.01, 95% CI 1.1-2.4).\n\n"
            "Introduction\nCompound X cures hypertension in elderly patients [1].\n"
            "Prior work (Smith, 2020) and (Ghost, 2018)\nexplored baselines [2] [9]."
        )
        p2 = (
            "Methods\nWe enrolled n = 75 patients in total (42% female). Ethics IRB-2025 approved.\n\n"
            "References\n[1] Doe et al., 2023. bioRxiv preprint.\n[2] Park et al., 2022."
        )
        make_synthetic_pdf(c1 / "paper.pdf", [p1, p2])
        (c1 / "refs.bib").write_text(
            "@article{smith2020,\n  author = {Smith, Alice and Lee, Bob},\n  title = {Baseline Hypertension},\n  journal = {medRxiv},\n  year = {2020},\n  note = {RETRACTED notice 2022}\n}\n\n"
            "@article{unused2019,\n  author = {Unused, Carl},\n  title = {Uncited Study},\n  year = {2019}\n}\n",
            encoding="utf-8",
        )
        (c1 / "sources.txt").write_text(
            "[1] Doe et al. (2023): Compound X inhibited ACE in vitro by 42%.\n",
            encoding="utf-8",
        )
        (c1 / "task.md").write_text("Verify citations, numeric consistency, and source reliability.", encoding="utf-8")
        (c1 / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "SYN-V2-01",
                    "materials": ["paper.pdf", "refs.bib", "sources.txt"],
                    "output_contract": {
                        "result": {"type": "path", "value": "result.json", "required": True},
                        "report": {"type": "path", "value": "review_report.md", "required": True},
                    },
                }
            ),
            encoding="utf-8",
        )

        insp_path = tmp / "work" / "inspection.json"
        t0 = time.monotonic()
        r = run_cli(INSPECT, ["--case-json", str(c1 / "case.json"), "--out", str(insp_path)])
        elapsed = time.monotonic() - t0
        assert r.returncode == 0, r.stderr
        assert elapsed < 2.0, f"Inspector took {elapsed:.2f}s (>= 2s)"

        insp = json.loads(insp_path.read_text(encoding="utf-8"))
        ca = insp["citation_audit"]
        assert 9 in ca["orphan_numeric_citations"], ca
        assert any(o["key"] == "ghost_2018" for o in ca["author_year_orphan_citations"]), ca
        assert any("unused2019" in u["ref_id"] for u in ca["uncited_author_year_refs"]), ca

        # Hyphenation cleanup check
        idx_data = json.loads((insp_path.parent / "source_index.json").read_text(encoding="utf-8"))
        joined = " ".join(ch["text"] for ch in idx_data["chunks"])
        assert "hypertension" in joined

        # Claim-citation cross-check + reliability flags
        cc = insp["claim_citation_cross_check"]
        assert len(cc) >= 1
        assert any(row["matched_local_sources"] for row in cc), cc
        assert any("retracted" in row["reliability_flags"] for row in cc), cc

        # Numeric cross-check table
        num_cc = insp["numeric_cross_check_table"]
        assert num_cc["cross_section_summary"]["sample_size_mismatch_suspected"] is True, num_cc
        assert "Abstract" in num_cc["cross_section_summary"]["pvalue_by_section"]
        assert "Abstract" in num_cc["cross_section_summary"]["ci_by_section"]

        # Valid output + dynamic output_contract
        out_dir = tmp / "output"
        out_dir.mkdir()
        valid = base_valid_result(
            "SYN-V2-01",
            "paper.pdf",
            1,
            "paper.pdf#P1:Sec:Introduction:paragraph1",
            "Compound X cures hypertension in elderly patients [1].",
            "sources.txt",
            "sources.txt#P-:Sec:Document:paragraph1",
            "[1] Doe et al. (2023): Compound X inhibited ACE in vitro by 42%.",
        )
        (out_dir / "result.json").write_text(json.dumps(valid, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "review_report.md").write_text("# Review Report\nVerified findings for SYN-V2-01.\n", encoding="utf-8")
        ar = run_cli(AUDIT, ["--case-json", str(c1 / "case.json"), "--inspection-json", str(insp_path), "--out-dir", str(out_dir)])
        assert ar.returncode == 0, ar.stdout + ar.stderr
        ar_json = json.loads(ar.stdout)
        assert ar_json["passed"] is True
        assert ar_json["critical_errors"] == []

        # Critical-fail tests (must exit 1 with critical_errors non-empty)
        def expect_critical_fail(tag: str, mutator) -> None:
            nd = tmp / f"crit_{tag}"
            shutil.copytree(out_dir, nd)
            mutator(nd)
            res = run_cli(AUDIT, ["--case-json", str(c1 / "case.json"), "--inspection-json", str(insp_path), "--out-dir", str(nd)])
            assert res.returncode == 1, f"Expected exit 1 for {tag}, got {res.returncode}: {res.stdout}"
            rep = json.loads(res.stdout)
            assert len(rep["critical_errors"]) >= 1

        expect_critical_fail("missing_result", lambda d: (d / "result.json").unlink())
        expect_critical_fail("invalid_json", lambda d: (d / "result.json").write_text("{broken", encoding="utf-8"))
        expect_critical_fail("empty_result", lambda d: (d / "result.json").write_text(json.dumps({**valid, "result": {}}), encoding="utf-8"))
        expect_critical_fail("case_id_mismatch", lambda d: (d / "result.json").write_text(json.dumps({**valid, "case_id": "WRONG-ID"}), encoding="utf-8"))
        expect_critical_fail("missing_contract_path", lambda d: (d / "review_report.md").unlink())
        expect_critical_fail("unreplaced_placeholder", lambda d: (d / "result.json").write_text(
            json.dumps((lambda x: (x["result"]["summary"].update({"overall_assessment": "TODO finish summary"}), x)[1])(copy.deepcopy(valid))),
            encoding="utf-8",
        ))
        expect_critical_fail("placeholder_in_contract_md", lambda d: (d / "review_report.md").write_text("# Report\n[insert citation here]\n", encoding="utf-8"))

        # Advisory warning tests (MUST exit 0 AND emit non-empty warnings)
        def expect_advisory_warning(tag: str, mutator, expected_substr: str) -> None:
            nd = tmp / f"warn_{tag}"
            shutil.copytree(out_dir, nd)
            mutator(nd)
            res = run_cli(AUDIT, ["--case-json", str(c1 / "case.json"), "--inspection-json", str(insp_path), "--out-dir", str(nd)])
            assert res.returncode == 0, f"Expected exit 0 (non-deadlocking) for {tag}, got {res.returncode}: {res.stdout}"
            rep = json.loads(res.stdout)
            assert rep["critical_errors"] == []
            assert any(expected_substr in w for w in rep["warnings"]), f"Missing {expected_substr} in {rep['warnings']}"

        expect_advisory_warning(
            "quote_not_found",
            lambda d: (d / "result.json").write_text(
                json.dumps((lambda x: (x["result"]["findings"][0].update({"source_quote": "Nonexistent paraphrased sentence."}), x)[1])(copy.deepcopy(valid))),
                encoding="utf-8",
            ),
            "QUOTE_NOT_FOUND_IN_SOURCE",
        )
        expect_advisory_warning(
            "page_out_of_range",
            lambda d: (d / "result.json").write_text(
                json.dumps((lambda x: (x["result"]["findings"][0]["location"].update({"page": 99}), x)[1])(copy.deepcopy(valid))),
                encoding="utf-8",
            ),
            "PAGE_OUT_OF_RANGE",
        )
        expect_advisory_warning(
            "unable_to_determine_not_pending",
            lambda d: (d / "result.json").write_text(
                json.dumps((lambda x: (x["result"]["findings"][1].update({"verification_status": "verified_defect"}), x)[1])(copy.deepcopy(valid))),
                encoding="utf-8",
            ),
            "UNVERIFIED_CLAIM_NOT_MARKED_PENDING",
        )
        expect_advisory_warning(
            "vague_recommendation",
            lambda d: (d / "result.json").write_text(
                json.dumps((lambda x: (x["result"]["findings"][0].update({"recommendation": "建议修改"}), x)[1])(copy.deepcopy(valid))),
                encoding="utf-8",
            ),
            "VAGUE_OR_EMPTY_RECOMMENDATION",
        )
        expect_advisory_warning(
            "missing_facet",
            lambda d: (d / "result.json").write_text(
                json.dumps((lambda x: (x["result"]["facet_coverage"].pop("academic_norms"), x)[1])(copy.deepcopy(valid))),
                encoding="utf-8",
            ),
            "MISSING_REQUIRED_FACETS",
        )


def test_docx_scanned_and_missing_case_json_resilience() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # Missing case.json + auto-discovery in ./input and ./output from cwd
        in_dir = tmp / "input"
        in_dir.mkdir()
        make_synthetic_docx(in_dir / "manuscript.docx", ["Abstract", "We studied n = 50 patients [1].", "References", "[1] Li et al. 2024."])
        make_synthetic_pdf(in_dir / "scan.pdf", ["", ""])

        ir = run_cli(INSPECT, [], cwd=tmp)
        assert ir.returncode == 0, ir.stderr
        insp_path = tmp / "work" / "inspection.json"
        assert insp_path.exists()
        insp = json.loads(insp_path.read_text(encoding="utf-8"))
        assert insp["case_json_present"] is False
        assert insp["has_incomplete_extraction"] is True

        out_dir = tmp / "output"
        out_dir.mkdir()
        res_payload = base_valid_result(
            "",
            "manuscript.docx",
            None,
            "manuscript.docx#P-:Sec:Abstract:paragraph2",
            "We studied n = 50 patients [1].",
            "manuscript.docx",
            "manuscript.docx#P-:Sec:References:paragraph4",
            "[1] Li et al. 2024.",
        )
        res_payload["status"] = {"code": "success", "reason": "All done"}
        res_payload["uncertainties"] = []
        (out_dir / "result.json").write_text(json.dumps(res_payload, ensure_ascii=False), encoding="utf-8")

        # Audit with NO flags, NO case.json -> must exit 0 cleanly and warn on dishonest status + absent case.json
        ar = run_cli(AUDIT, [], cwd=tmp)
        assert ar.returncode == 0, ar.stdout + ar.stderr
        rep = json.loads(ar.stdout)
        assert rep["critical_errors"] == []
        assert any("CASE_JSON_ABSENT" in w for w in rep["warnings"])
        assert any("DISHONEST_STATUS_ON_INCOMPLETE_INPUT" in w for w in rep["warnings"])


def test_harbor_compliance_and_stdlib_audit() -> None:
    # Audit script must be pure stdlib
    tree = ast.parse(AUDIT.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        mods: list[str] = []
        if isinstance(node, ast.Import):
            mods = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods = [node.module.split(".")[0]]
        for top in mods:
            if top in {"__future__", *sys.builtin_module_names}:
                continue
            spec = importlib.util.find_spec(top)
            assert spec is not None and "site-packages" not in str(spec.origin or ""), f"Non-stdlib import {top} in audit script"

    # Harbor package constraints
    files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file())
    assert len(files) <= 50, f"Too many files: {len(files)}"
    total_bytes = 0
    for p in files:
        assert not p.is_symlink(), f"Symlink forbidden: {p}"
        s = str(p)
        assert "__pycache__" not in s and ".git/" not in s and not p.name.endswith(".pyc")
        assert p.suffix.lower() not in (".pdf", ".docx", ".png", ".zip", ".log"), f"Forbidden file type: {p}"
        b = p.read_text(encoding="utf-8").encode("utf-8")
        assert len(b) <= 500 * 1024, f"File exceeds 500KB: {p}"
        total_bytes += len(b)
    assert total_bytes <= 2 * 1024 * 1024, f"Total exceeds 2MB: {total_bytes}"

    assert (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip() == EXPECTED_GH_URL

    skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    skill_lines = skill_text.splitlines()
    assert 100 <= len(skill_lines) <= 200, f"SKILL.md must be 100-200 lines, got {len(skill_lines)}"
    assert skill_text.startswith("---\nname: citation-fact-verifier\nversion: 2.0.0\ndescription:")


def main() -> int:
    test_pdf_bib_author_year_numeric_and_cross_checks()
    test_docx_scanned_and_missing_case_json_resilience()
    test_harbor_compliance_and_stdlib_audit()
    print("[PASS] ALL V2 citation-fact-verifier tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
