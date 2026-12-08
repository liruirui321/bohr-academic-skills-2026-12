#!/usr/bin/env python3
"""
V3.0.0 Unit, critical-gate, advisory-diagnostic, clean-success, IPC/CPC, family collapse,
assignee-alias normalization, and Harbor compliance tests for challenge-ad3e9357.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_patent_skill.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECTOR = SKILL_DIR / "scripts" / "inspect_patent_corpus.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_patent_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, cwd=cwd, env=env, check=False)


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


def _assemble_result_from_index(case_data: dict, idx: dict, status_override: str | None = None) -> dict:
    norm_pats = idx.get("normalized_patents") or []
    claims = [
        {
            "canonical_id": norm_pats[0]["canonical_id"] if norm_pats else "UNSPECIFIED",
            "claim_version": cc.get("claim_version", "unverified_ocr"),
            "source_document_id": cc.get("source_document_id", ""),
            "page": cc.get("page", 1),
            "claim_type": cc.get("claim_type", "independent"),
            "summary": cc.get("verbatim_excerpt", ""),
        }
        for cc in (idx.get("claim_candidates") or [])
    ]
    evidence = [
        {
            "element_id": f"EV-{i:02d}",
            "source_document_id": cc.get("source_document_id", "pdf"),
            "locator": f"Page {cc.get('page', 1)}",
            "verbatim_excerpt": cc.get("verbatim_excerpt", ""),
        }
        for i, cc in enumerate(idx.get("claim_candidates") or [], start=1)
    ]
    if not evidence and norm_pats:
        evidence.append({
            "element_id": "EV-01",
            "source_document_id": "case.json",
            "locator": "patent_records",
            "verbatim_excerpt": norm_pats[0].get("raw_number") or norm_pats[0].get("canonical_id", ""),
        })
    status = status_override or idx.get("status") or "partial"
    return {
        "case_id": str(case_data.get("case_id") or idx.get("case_id") or ""),
        "status": status,
        "status_reason": f"Normalized {len(norm_pats)} patent IDs across {len(idx.get('observed_family_groups', []))} family group(s).",
        "result": {
            "normalized_patents": norm_pats,
            "normalized_ipc_cpc": idx.get("normalized_ipc_cpc") or [],
            "normalized_assignees": idx.get("normalized_assignees") or [],
            "family_analysis": {
                "is_exhaustive_family": False,
                "equal_claim_scope_assumed": False,
                "observed_groups": idx.get("observed_family_groups") or [],
            },
            "legal_status_records": idx.get("legal_status_audit") or [],
            "claims_analysis": claims,
            "technical_literature": idx.get("technical_papers") or [],
            "topic_query_expansion": idx.get("topic_query_expansion") or {},
            "whitespace_and_omission_analysis": idx.get("whitespace_and_omission_analysis") or {},
            "authorization_boundaries": [{"source": "local_patent_corpus", "access_tier": "green"}],
        },
        "evidence": evidence,
        "uncertainties": idx.get("uncertainties") or [],
    }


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
    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = sm.splitlines()
    assert 65 <= len(lines) <= 74, f"SKILL.md should be 65-74 lines, got {len(lines)}"
    assert len(sm.encode("utf-8")) <= 5600, f"SKILL.md bytes {len(sm.encode('utf-8'))} > 5600"
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))
    for s in ("config-schema.json", "output-schema.json", "patent-number-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-ad3e9357"]


def test_clean_success_family_collapse_and_assignee_norm() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir(); work_dir.mkdir(); out_dir.mkdir()
        build_min_pdf(
            in_dir / "uspto_clean.pdf",
            [["US 11599999 B2 Garnet Separator IPC H01M 50/403", "Claim 1. A synthetic ceramic separator comprising garnet oxide nanoparticles."]],
        )
        case_payload = {
            "case_id": "SYN-PAT-CLEAN",
            "topic_query": "garnet ceramic separator solid-state battery",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "patent_records": [
                {
                    "publication_number": "US20220199999A1",
                    "grant_number": "US11599999B2",
                    "priority_number": "US63/000001",
                    "priority_date": "2020-05-01",
                    "filing_date": "2021-04-30",
                    "assignee": "Samsung SDI Co., Ltd.",
                    "ipc": "H01M 50/403",
                    "observed_status": "granted_2023",
                    "observed_status_date": "2023-03-07",
                    "access_tier": "green",
                },
                {
                    "publication_number": "EP4012345A1",
                    "priority_number": "US63/000001",
                    "priority_date": "2020-05-01",
                    "filing_date": "2021-04-30",
                    "assignee": "SAMSUNG SDI CO LTD",
                    "cpc": "Y02E 60/10",
                    "observed_status": "published_2022",
                    "observed_status_date": "2022-06-15",
                    "access_tier": "green",
                },
            ],
            "scientific_papers": [
                {"paper_id": "NPL-1", "title": "Garnet Solid-State Battery Electrolyte Conductivity", "doi": "10.9999/npl.1", "year": 2024}
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload), encoding="utf-8")
        idx_path = work_dir / "patent_corpus_index.json"
        assert run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(idx_path)]).returncode == 0
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert idx["status"] == "success", f"Expected clean status='success', got {idx['status']}"
        assert idx["patent_dedup_summary"]["observed_family_groups_count"] == 1
        assert idx["observed_family_groups"][0]["jurisdictions"] == ["EP", "US"]
        assert idx["observed_family_groups"][0]["earliest_priority_date"] == "2020-05-01"
        assert idx["normalized_assignees"][0]["canonical_assignee"] == "Samsung SDI"
        assert idx["legal_status_audit"][0]["current_official_legal_status"] == "unknown"
        assert idx["legal_status_audit"][0]["nominal_20yr_window_end"] == "2041"
        assert idx["technical_papers"][0]["corpus_role"] == "non_patent_literature"

        res_obj = _assemble_result_from_index(case_payload, idx)
        (out_dir / "result.json").write_text(json.dumps(res_obj, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--corpus-index", str(idx_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0
        assert json.loads(vp.stdout)["strict_fidelity_passed"] is True


def test_auto_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "patents.json").write_text(
            json.dumps([{"publication_number": "US20220199999A1", "grant_number": "US11599999B2", "ipc": "H01M 50/403"}]),
            encoding="utf-8",
        )
        assert run_py(INSPECTOR, [], cwd=tmp).returncode == 0
        idx = json.loads((tmp / "work" / "patent_corpus_index.json").read_text(encoding="utf-8"))
        assert idx["normalized_ipc_cpc"][0]["canonical_code"] == "H01M50/403"
        assert idx["status"] == "partial"
        (tmp / "output" / "result.json").write_text(json.dumps(_assemble_result_from_index({}, idx)), encoding="utf-8")
        p3 = run_py(VALIDATOR, [], cwd=tmp)
        assert p3.returncode == 0, p3.stdout + p3.stderr


def test_positive_and_diagnostics() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir(); work_dir.mkdir(); out_dir.mkdir()

        build_min_pdf(
            in_dir / "uspto_syn.pdf",
            [
                ["US 11599999 B2 Synthetic Patent Facsimile IPC H01M 50/403", "Claim 1. A synthetic separator membrane comprising ceramic fibers."],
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
                    "priority_number": "US63/000001",
                    "ipc": "H01M 50/403",
                    "observed_status": "granted_2023",
                    "observed_status_date": "2023-03-07",
                    "status_source": "local_uspto_facsimile",
                    "access_tier": "green",
                }
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Normalize patents, IPC/CPC, locate claims, keep OCR boundary.", encoding="utf-8")

        idx_path = work_dir / "patent_corpus_index.json"
        p = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(idx_path)])
        assert p.returncode == 0, p.stderr
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert idx["pdf_documents"][0]["needs_ocr_pages"] == [2]
        assert idx["legal_status_audit"][0]["current_official_legal_status"] == "unknown"
        assert idx["status"] == "partial"

        valid_res = _assemble_result_from_index(case_payload, idx)
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--corpus-index", str(idx_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["strict_fidelity_passed"] is True

        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--corpus-index", str(idx_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical '{name}' exited 0 unexpectedly: {v.stdout}"

        def expect_advisory_warning(name: str, mutator, substr: str) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--corpus-index", str(idx_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
            assert v.returncode == 0, f"Advisory '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing warning '{substr}' in {rep['warnings']}"

        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_critical_fail("C2_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("status_reason", "TODO verify later"))

        expect_advisory_warning("W1_conflate_pub_as_grant", lambda d: next(p for p in d["result"]["normalized_patents"] if p["canonical_id"] == "US20220199999A1").__setitem__("number_role", "grant"), "conflated")
        expect_advisory_warning("W2_exhaustive_family", lambda d: d["result"]["family_analysis"].__setitem__("is_exhaustive_family", True), "exhaustive")
        expect_advisory_warning("W3_equal_scope", lambda d: d["result"]["family_analysis"].__setitem__("equal_claim_scope_assumed", True), "equal_claim_scope")
        expect_advisory_warning("W4_fabricate_live_status", lambda d: d["result"]["legal_status_records"][0].__setitem__("current_official_legal_status", "in_force"), "in_force")
        expect_advisory_warning("W5_bad_claim_version", lambda d: d["result"]["claims_analysis"][0].__setitem__("claim_version", "guessed"), "claim_version")
        expect_advisory_warning("W6_fto_advice", lambda d: d.__setitem__("status_reason", "Freedom to operate is cleared for commercial launch."), "fto")
        expect_advisory_warning("W7_drop_ocr_uncertainty", lambda d: d.__setitem__("uncertainties", []), "ocr")
        expect_advisory_warning("W8_bad_access_tier", lambda d: d["result"]["authorization_boundaries"][0].__setitem__("access_tier", "bypassed"), "access_tier")
        expect_advisory_warning("W9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented claim text never in PDF"), "verbatim_excerpt")
        expect_advisory_warning(
            "W10_invalid_patent_format",
            lambda d: d["result"]["normalized_patents"].append({"raw_number": "BAD", "canonical_id": "BAD", "country_code": "", "number_role": "unknown", "kind_code": "", "valid_format": False}),
            "valid_format=false",
        )
        expect_advisory_warning(
            "W11_empty_npl_stub",
            lambda d: d["result"]["technical_literature"].append({"paper_id": "NPL-EMPTY", "title": "", "doi": ""}),
            "empty title",
        )

        print("ALL challenge-ad3e9357 V3 TESTS PASSED (Harbor + Clean Success + Family/Assignee + 3 Critical + 11 Advisory)")


def test_comma_uspto_kr_jp_external_npl_and_long_pdf() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        long_filler = "Background electrolyte composition detail. " * 45
        build_min_pdf(
            in_dir / "long_facsimile.pdf",
            [[long_filler, "US 11,234,567 B2 IPC H01M 50/403", "Claim 1. A late-page sulfide separator with high ionic conductivity."]],
        )
        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-PAT-REGR",
                "patent_records": [
                    {"grant_number": "US 11,234,567 B2", "priority_number": "KR10-2020-0035123", "ipc": "H01M 50/403"},
                ],
            }),
            encoding="utf-8",
        )
        (in_dir / "extra_patents.csv").write_text(
            "patent_id,assignee,observed_status,ipc\nJP2021-123456A,Samsung Electronics,Active,H01M 10/0525\n",
            encoding="utf-8",
        )
        (in_dir / "npl_external.json").write_text(
            json.dumps({"papers": [{"paper_id": "NPL-EXT-1", "title": "Sulfide Electrolyte Benchmark", "doi": "10.1000/ext.1", "year": 2024}]}),
            encoding="utf-8",
        )
        idx_path = tmp / "idx.json"
        assert run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(idx_path)]).returncode == 0
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        by_cid = {p["canonical_id"]: p for p in idx["normalized_patents"]}
        assert by_cid["US11234567B2"]["valid_format"] is True and by_cid["US11234567B2"]["number_role"] == "grant"
        assert by_cid["KR1020200035123"]["valid_format"] is True and by_cid["KR1020200035123"]["country_code"] == "KR"
        assert by_cid["JP2021123456A"]["valid_format"] is True and by_cid["JP2021123456A"]["country_code"] == "JP"
        assert len(idx["technical_papers"]) == 1 and idx["technical_papers"][0]["paper_id"] == "NPL-EXT-1"
        assert any("late-page sulfide separator" in c["verbatim_excerpt"] for c in idx["claim_candidates"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_clean_success_family_collapse_and_assignee_norm()
    test_auto_discovery_and_missing_case_json()
    test_positive_and_diagnostics()
    test_comma_uspto_kr_jp_external_npl_and_long_pdf()
