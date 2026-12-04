#!/usr/bin/env python3
"""
V2.0.0 Unit, critical-gate, advisory-diagnostic, dynamic-contract, IPC/CPC & family tests
for challenge-ad3e9357 (Patent & Technical Literature Search).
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
BUILDER = SKILL_DIR / "scripts" / "build_patent_output.py"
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
    assert 100 <= len(lines) <= 200, f"SKILL.md should be 100-200 lines, got {len(lines)}"
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))
    for s in ("config-schema.json", "output-schema.json", "patent-number-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-ad3e9357"]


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
        assert run_py(BUILDER, [], cwd=tmp).returncode == 0
        p3 = run_py(VALIDATOR, [], cwd=tmp)
        assert p3.returncode == 0, p3.stdout + p3.stderr


def test_positive_dynamic_contract_and_diagnostics() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        build_min_pdf(
            in_dir / "uspto_syn.pdf",
            [
                ["US 11599999 B2 Synthetic Patent Facsimile IPC H01M 50/403", "Claim 1. A synthetic separator membrane comprising ceramic fibers."],
                ["ScanLow"],
            ],
        )
        case_payload = {
            "case_id": "SYN-PAT-UNIT",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "custom_patent_matrix": "dynamic contract field",
                "summary_md": {"type": "path", "value": "custom_patent.md"},
            },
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
        assert idx["normalized_ipc_cpc"][0]["canonical_code"] == "H01M50/403"
        assert len(idx["observed_family_groups"]) == 1

        bp = run_py(BUILDER, ["--case-json", str(case_path), "--corpus-index", str(idx_path), "--out-dir", str(out_dir)])
        assert bp.returncode == 0, bp.stderr
        assert (out_dir / "custom_patent.md").exists()
        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "custom_patent_matrix" in valid_res

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--corpus-index", str(idx_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        v_rep = json.loads(vp.stdout)
        assert v_rep["strict_fidelity_passed"] is True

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

        # Critical gates
        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_critical_fail("C2_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("status_reason", "TODO verify later"))

        # Advisory diagnostics (non-deadlocking exit 0)
        expect_advisory_warning("W1_conflate_pub_as_grant", lambda d: next(p for p in d["result"]["normalized_patents"] if p["canonical_id"] == "US20220199999A1").__setitem__("number_role", "grant"), "conflated")
        expect_advisory_warning("W2_exhaustive_family", lambda d: d["result"]["family_analysis"].__setitem__("is_exhaustive_family", True), "exhaustive")
        expect_advisory_warning("W3_equal_scope", lambda d: d["result"]["family_analysis"].__setitem__("equal_claim_scope_assumed", True), "equal_claim_scope")
        expect_advisory_warning("W4_fabricate_live_status", lambda d: d["result"]["legal_status_records"][0].__setitem__("current_official_legal_status", "in_force"), "in_force")
        expect_advisory_warning("W5_bad_claim_version", lambda d: d["result"]["claims_analysis"][0].__setitem__("claim_version", "guessed"), "claim_version")
        expect_advisory_warning("W6_fto_advice", lambda d: d.__setitem__("status_reason", "Freedom to operate is cleared for commercial launch."), "fto")
        expect_advisory_warning("W7_drop_ocr_uncertainty", lambda d: d.__setitem__("uncertainties", []), "ocr")
        expect_advisory_warning("W8_bad_access_tier", lambda d: d["result"]["authorization_boundaries"][0].__setitem__("access_tier", "bypassed"), "access_tier")
        expect_advisory_warning("W9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented claim text never in PDF"), "verbatim_excerpt")

        print("ALL challenge-ad3e9357 V2 TESTS PASSED (Harbor + Auto-Discovery + Dynamic Contract + 3 Critical + 9 Advisory)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_auto_discovery_and_missing_case_json()
    test_positive_dynamic_contract_and_diagnostics()
