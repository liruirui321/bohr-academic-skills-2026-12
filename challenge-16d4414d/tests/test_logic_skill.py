#!/usr/bin/env python3
"""
V2 Verification Suite for paper-logic-argument-auditor (challenge-16d4414d):
  1. Harbor compliance (UTF-8, size/count limits, no forbidden artifacts, SKILL.md 100-200 lines & frontmatter, stdlib-only scripts)
  2. PDF (with line-break hyphenation cleanup & PyMuPDF/pdftotext), DOCX, and TXT sentence indexing
  3. Cross-section pre-analyzer (unfulfilled_promises_candidates & cross_section_numeric_and_polarity_diffs)
  4. Expanded attribution, control, limitation & counterfactual guards
  5. Auto-discovery & missing case.json resilience (no traceback)
  6. Non-deadlocking validator: critical-fail -> exit 1; advisory warnings -> exit 0 + warnings[]

Run with: PYTHONDONTWRITEBYTECODE=1 python3 -B submissions/challenge-16d4414d/tests/test_logic_skill.py
"""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CID = "challenge-16d4414d"
INSPECT = SKILL_DIR / "scripts" / "inspect_logic_argument_case.py"
AUDIT = SKILL_DIR / "scripts" / "audit_logic_output.py"


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def make_synthetic_pdf(path: Path, pages_text: list[str]) -> None:
    import fitz

    doc = fitz.open()
    for ptxt in pages_text:
        page = doc.new_page()
        if ptxt.strip():
            page.insert_text((50, 72), ptxt, fontsize=11)
    doc.save(path)
    doc.close()


def make_synthetic_docx(path: Path, paragraphs: list[str]) -> None:
    from xml.sax.saxutils import escape

    body = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


def make_valid_result(
    case_id: str,
    fname: str,
    page_disc: int | None,
    page_intro: int | None,
    q_disc: str,
    q_intro: str,
) -> dict:
    return {
        "case_id": case_id,
        "result": {
            "summary": {"overall_assessment": "Sentence-level logic & argumentation audit complete."},
            "findings": [
                {
                    "finding_id": "L01",
                    "facet": "argument_chain",
                    "logic_dimension": "inference_chain",
                    "claim_attribution": "author_claim",
                    "category": "insufficient_evidence",
                    "severity": "critical",
                    "severity_rationale": "Main Discussion sentence claims causality from a single-timepoint cross-sectional survey.",
                    "verification_status": "verified_defect",
                    "location": {
                        "file": fname,
                        "section": "Discussion",
                        "page": page_disc,
                        "paragraph": 1,
                        "sentence": 1,
                        "locator_string": f"{fname}#P{page_disc or '-'}:Sec:Discussion:paragraph1:Sent1",
                    },
                    "source_quote": q_disc,
                    "claim_or_target": "Correlation-to-causation inference leap",
                    "judgment_basis": "Methods states cross-sectional survey design (n = 300), which cannot prove causality.",
                    "recommendation": "Revise Discussion paragraph 1 sentence 1 from 'prove that screen exposure causes' to 'suggest an association between screen exposure and'.",
                    "evidence_ids": ["E01"],
                },
                {
                    "finding_id": "L02",
                    "facet": "factual_verification",
                    "logic_dimension": "section_coherence",
                    "claim_attribution": "cross_section_comparison",
                    "category": "insufficient_evidence",
                    "severity": "major",
                    "severity_rationale": "Promised longitudinal 12-month subgroup evaluation in Introduction is missing from Results.",
                    "verification_status": "verified_defect",
                    "location": {
                        "file": fname,
                        "section": "Introduction",
                        "page": page_intro,
                        "paragraph": 1,
                        "sentence": 2,
                        "locator_string": f"{fname}#P{page_intro or '-'}:Sec:Introduction:paragraph1:Sent2",
                    },
                    "source_quote": q_intro,
                    "claim_or_target": "Unfulfilled promise in Introduction",
                    "judgment_basis": "Introduction promises 12-month longitudinal trajectories, yet Results only reports baseline cross-sectional metrics.",
                    "recommendation": "Either include the 12-month longitudinal subgroup results in Results or remove that promised scope from Introduction paragraph 1 sentence 2.",
                    "evidence_ids": ["E02"],
                },
            ],
            "facet_coverage": {
                "factual_verification": "issue_found",
                "citation_support": "checked",
                "method_design": "issue_found",
                "statistical_reporting": "issue_found",
                "argument_chain": "issue_found",
                "academic_norms": "checked",
                "claim_extraction": "checked",
                "evidence_support": "issue_found",
                "inference_chain": "issue_found",
                "section_coherence": "issue_found",
                "severity_and_revision": "checked",
            },
            "passed_items": [],
            "pending_review_items": [],
            "unchecked_items": [],
        },
        "evidence": [
            {
                "evidence_id": "E01",
                "finding_id": "L01",
                "source_file": fname,
                "locator": f"{fname}#P{page_disc or '-'}:Sec:Discussion:paragraph1:Sent1",
                "verbatim_excerpt": q_disc,
                "source_status": "verified_in_input",
            },
            {
                "evidence_id": "E02",
                "finding_id": "L02",
                "source_file": fname,
                "locator": f"{fname}#P{page_intro or '-'}:Sec:Introduction:paragraph1:Sent2",
                "verbatim_excerpt": q_intro,
                "source_status": "verified_in_input",
            },
        ],
        "status": {"code": "success", "reason": "Full manuscript audited at sentence granularity."},
        "uncertainties": [],
        "changes": [],
    }


def test_harbor_compliance() -> None:
    files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file() or p.is_symlink())
    assert len(files) <= 50, f"Too many files: {len(files)}"
    total_bytes = 0
    for p in files:
        assert not p.is_symlink(), f"Symlink forbidden: {p}"
        s = str(p)
        assert "__pycache__" not in s and ".git/" not in s and not p.name.endswith(".pyc"), f"Forbidden file: {p}"
        assert p.suffix.lower() not in (".pdf", ".docx", ".png", ".zip", ".log"), f"Forbidden binary/log file: {p}"
        b = p.read_text(encoding="utf-8").encode("utf-8")
        assert len(b) <= 500 * 1024, f"File > 500KB: {p}"
        total_bytes += len(b)
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    skill_md = SKILL_DIR / "SKILL.md"
    skill_text = skill_md.read_text(encoding="utf-8")
    lines = skill_text.splitlines()
    assert 100 <= len(lines) <= 200, f"SKILL.md line count {len(lines)} not in [100, 200]"
    assert skill_text.startswith("---\nname: paper-logic-argument-auditor\nversion: 2.0.0\n"), "Invalid SKILL.md frontmatter"

    github_url = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip()
    assert github_url == f"https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/{CID}"

    # Verify scripts import stdlib modules only at AST top-level
    for pyf in sorted((SKILL_DIR / "scripts").glob("*.py")):
        tree = ast.parse(pyf.read_text(encoding="utf-8"))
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
                assert spec is not None and "site-packages" not in str(spec.origin or ""), f"Non-stdlib import {top} in {pyf.name}"

    print(f"[PASS] Harbor compliance ({len(files)} UTF-8 files, {total_bytes} bytes, SKILL.md {len(lines)} lines)")


def test_pdf_docx_txt_preanalyzer_and_guards() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1 = tmp / "case_pdf"
        c1.mkdir()

        # Deliberate line-break hyphenation: "longi-\ntudinal" -> "longitudinal"
        q_intro_raw = "We also evaluate longi-\ntudinal 12-month subgroup trajectories."
        q_intro_clean = "We also evaluate longitudinal 12-month subgroup trajectories."
        q_attr = "Smith (2020) argued that screen exposure improves recall, whereas [12] reported mixed outcomes."
        q_ctrl = "In the sham placebo control group, saline vehicle produced no behavioral change."
        q_lim = "A limitation of this retrospective design is potential unmeasured confounding."
        q_hyp = "Assuming linear decay in the absence of intervention, scores would have been lower."
        q_res = "Among N = 250 participants, cognitive score decreased by 12% (p = 0.24, non-significant)."
        q_disc = "Our findings prove that daily screen exposure causes increased cognitive decline in adults (p < 0.01, N = 300)."

        make_synthetic_pdf(
            c1 / "paper.pdf",
            [
                f"Abstract\nThis study enrolled N = 300 adults and reports significant improvement of 25%.\n\n"
                f"Introduction\n{q_attr}\n{q_intro_raw}\n\n"
                f"Methods\nThis cross-sectional survey enrolled N = 300 adults.\n{q_ctrl}",
                f"Results\n{q_res}\n\n"
                f"Discussion\n{q_disc}\n{q_lim}\n{q_hyp}",
            ],
        )
        (c1 / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "SYN-V2-PDF",
                    "materials": ["paper.pdf"],
                    "output_contract": {
                        "result": {"type": "path", "value": "result.json", "required": True},
                        "summary_md": {"type": "path", "value": "summary.md", "required": True},
                    },
                }
            ),
            encoding="utf-8",
        )
        insp1 = tmp / "work1" / "inspection.json"
        t0 = time.monotonic()
        r = run_cli(INSPECT, ["--case-json", str(c1 / "case.json"), "--out", str(insp1)])
        elapsed = time.monotonic() - t0
        assert r.returncode == 0, r.stderr
        assert elapsed < 2.0, f"Inspector took too long: {elapsed:.2f}s"

        insp_data = json.loads(insp1.read_text(encoding="utf-8"))
        idx_data = json.loads((tmp / "work1" / "source_index.json").read_text(encoding="utf-8"))
        all_indexed_text = " ".join(c["text"] for c in idx_data["chunks"])
        assert "longitudinal" in all_indexed_text, "Hyphenation cleanup failed: 'longitudinal' not found"
        assert "longi- tudinal" not in all_indexed_text

        # Pre-analyzer checks
        assert len(insp_data["unfulfilled_promises_candidates"]) >= 1, "Failed to detect unfulfilled longitudinal/subgroup promise"
        diff_types = {d["diff_type"] for d in insp_data["cross_section_numeric_and_polarity_diffs"]}
        assert "sample_size_mismatch" in diff_types, f"Expected sample_size_mismatch, got {diff_types}"
        assert "significance_polarity_conflict" in diff_types or "direction_polarity_conflict" in diff_types, f"Expected polarity conflict, got {diff_types}"

        # Expanded guards checks
        guard_types_seen = {gt for g in insp_data["expanded_attribution_control_guards"] for gt in g["guard_types"]}
        assert {
            "third_party_viewpoint",
            "experimental_control",
            "limitation_or_future_work",
            "counterfactual_hypothetical",
        }.issubset(guard_types_seen), f"Missing guard types: {guard_types_seen}"

        # Dynamic output_contract + clean pass
        out1 = tmp / "out1"
        out1.mkdir()
        valid1 = make_valid_result("SYN-V2-PDF", "paper.pdf", 2, 1, q_disc, q_intro_clean)
        (out1 / "result.json").write_text(json.dumps(valid1, ensure_ascii=False, indent=2), encoding="utf-8")
        (out1 / "summary.md").write_text("# Logic Audit Summary\nVerified 2 findings.\n", encoding="utf-8")
        ar = run_cli(AUDIT, ["--case-json", str(c1 / "case.json"), "--inspection-json", str(insp1), "--out-dir", str(out1)])
        assert ar.returncode == 0, ar.stdout + ar.stderr
        rep = json.loads(ar.stdout)
        assert rep["critical_errors"] == [], rep
        assert rep["warnings"] == [], f"Unexpected warnings on clean output: {rep['warnings']}"

        # DOCX + scanned PDF check
        c2 = tmp / "case_docx"
        c2.mkdir()
        make_synthetic_docx(c2 / "paper.docx", ["Introduction", q_intro_clean, "Discussion", q_disc])
        make_synthetic_pdf(c2 / "supp.pdf", [""])
        (c2 / "case.json").write_text(json.dumps({"case_id": "SYN-LOG-DOCX", "materials": ["paper.docx", "supp.pdf"]}), encoding="utf-8")
        insp2 = tmp / "work2" / "inspection.json"
        assert run_cli(INSPECT, ["--case-json", str(c2 / "case.json"), "--out", str(insp2)]).returncode == 0
        assert json.loads(insp2.read_text(encoding="utf-8"))["has_incomplete_extraction"] is True

        # Missing case.json + auto-discovery from cwd/input
        c3 = tmp / "no_case_json_ws"
        (c3 / "input").mkdir(parents=True)
        (c3 / "output").mkdir(parents=True)
        (c3 / "input" / "manuscript.txt").write_text(f"Introduction\n{q_intro_clean}\n\nDiscussion\n{q_disc}\n", encoding="utf-8")
        r3 = run_cli(INSPECT, [], cwd=c3)
        assert r3.returncode == 0, r3.stderr
        insp3_data = json.loads((c3 / "work" / "inspection.json").read_text(encoding="utf-8"))
        assert insp3_data["case_json_status"] == "missing"
        assert insp3_data["coverage_inventory"]["materials_count"] == 1
        valid3 = make_valid_result("", "manuscript.txt", None, None, q_disc, q_intro_clean)
        (c3 / "output" / "result.json").write_text(json.dumps(valid3, ensure_ascii=False, indent=2), encoding="utf-8")
        ar3 = run_cli(AUDIT, [], cwd=c3)
        assert ar3.returncode == 0, ar3.stdout + ar3.stderr
        assert json.loads(ar3.stdout)["critical_errors"] == []

        # Verify cwd fallback never recursively rglobs nested subdirectories
        c4 = tmp / "cwd_no_input"
        (c4 / "nested_subdir").mkdir(parents=True)
        (c4 / "nested_subdir" / "should_not_scan.txt").write_text("Nested text that must not be scanned.", encoding="utf-8")
        (c4 / "top_manuscript.txt").write_text(f"Introduction\n{q_intro_clean}\n", encoding="utf-8")
        r4 = run_cli(INSPECT, [], cwd=c4)
        assert r4.returncode == 0, r4.stderr
        insp4_files = [f["file"] for f in json.loads((c4 / "work" / "inspection.json").read_text(encoding="utf-8"))["files"]]
        assert insp4_files == ["top_manuscript.txt"], f"Expected shallow cwd scan only, got {insp4_files}"

    print("[PASS] PDF hyphenation/PyMuPDF, DOCX/TXT indexing, pre-analyzer, guards, and missing case.json resilience")


def test_non_deadlocking_critical_vs_advisory() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1 = tmp / "case"
        c1.mkdir()
        q_intro = "We also evaluate longitudinal 12-month trajectories."
        q_attr = "According to Miller et al. (2020), short sleep correlates with reaction time."
        q_disc = "Our findings prove that daily screen exposure causes cognitive decline in adults."
        (c1 / "paper.txt").write_text(
            f"Introduction\n{q_attr}\n{q_intro}\n\nMethods\nCross-sectional survey (N = 300).\n\nDiscussion\n{q_disc}\n",
            encoding="utf-8",
        )
        (c1 / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "SYN-CRIT-WARN",
                    "materials": ["paper.txt"],
                    "output_contract": {
                        "result": {"type": "path", "value": "result.json", "required": True},
                        "report_md": {"type": "path", "value": "report.md", "required": True},
                    },
                }
            ),
            encoding="utf-8",
        )
        insp = tmp / "work" / "inspection.json"
        assert run_cli(INSPECT, ["--case-json", str(c1 / "case.json"), "--out", str(insp)]).returncode == 0

        base_out = tmp / "base_out"
        base_out.mkdir()
        valid = make_valid_result("SYN-CRIT-WARN", "paper.txt", None, None, q_disc, q_intro)
        (base_out / "result.json").write_text(json.dumps(valid, ensure_ascii=False, indent=2), encoding="utf-8")
        (base_out / "report.md").write_text("# Audit Report\nComplete.\n", encoding="utf-8")

        def run_case(tag: str, mutator) -> tuple[int, dict]:
            nd = tmp / f"case_{tag}"
            shutil.copytree(base_out, nd)
            mutator(nd)
            res = run_cli(AUDIT, ["--case-json", str(c1 / "case.json"), "--inspection-json", str(insp), "--out-dir", str(nd)])
            return res.returncode, json.loads(res.stdout)

        # Critical errors MUST exit 1
        rc, rep = run_case("missing_result", lambda d: (d / "result.json").unlink())
        assert rc == 1 and any("MISSING_RESULT_JSON" in e for e in rep["critical_errors"])

        rc, rep = run_case("invalid_json", lambda d: (d / "result.json").write_text("{bad json", encoding="utf-8"))
        assert rc == 1 and any("INVALID_RESULT_JSON" in e for e in rep["critical_errors"])

        rc, rep = run_case("empty_result", lambda d: (d / "result.json").write_text(json.dumps({**valid, "result": {}}), encoding="utf-8"))
        assert rc == 1 and any("EMPTY_RESULT_DELIVERABLE" in e for e in rep["critical_errors"])

        rc, rep = run_case("missing_contract_file", lambda d: (d / "report.md").unlink())
        assert rc == 1 and any("MISSING_CONTRACT_FILE" in e for e in rep["critical_errors"])

        rc, rep = run_case("case_id_mismatch", lambda d: (d / "result.json").write_text(json.dumps({**valid, "case_id": "WRONG"}), encoding="utf-8"))
        assert rc == 1 and any("CASE_ID_MISMATCH" in e for e in rep["critical_errors"])

        rc, rep = run_case("placeholder_todo", lambda d: (d / "result.json").write_text(
            json.dumps((lambda x: (x["result"]["findings"][0].update({"recommendation": "TODO: finish later"}), x)[1])(copy.deepcopy(valid))),
            encoding="utf-8",
        ))
        assert rc == 1 and any("UNREPLACED_PLACEHOLDER" in e for e in rep["critical_errors"])

        # Advisory diagnostics MUST exit 0 and populate warnings[]
        advisory_mutations = [
            ("section_only_locator", lambda x: x["result"]["findings"][0]["location"].update({"sentence": None, "locator_string": "paper.txt#Sec:Discussion"})),
            ("attributed_misread", lambda x: x["result"]["findings"][0].update({"claim_attribution": "author_claim", "source_quote": q_attr})),
            ("vague_recommendation", lambda x: x["result"]["findings"][0].update({"recommendation": "建议补充论证"})),
            ("missing_logic_dimension", lambda x: x["result"]["facet_coverage"].pop("inference_chain")),
            ("fabricated_quote", lambda x: x["result"]["findings"][0].update({"source_quote": "Nonexistent sentence in source."})),
            ("advisory_critical", lambda x: x["result"]["findings"][0].update({"category": "advisory", "severity": "critical"})),
        ]
        for tag, mut in advisory_mutations:
            def _apply(d: Path, m=mut) -> None:
                obj = copy.deepcopy(valid)
                m(obj)
                (d / "result.json").write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")

            rc, rep = run_case(f"warn_{tag}", _apply)
            assert rc == 0, f"Advisory issue {tag} should exit 0, got {rc}: {rep}"
            assert rep["critical_errors"] == [], f"Unexpected critical error for {tag}: {rep['critical_errors']}"
            assert len(rep["warnings"]) >= 1, f"Expected warning for {tag}, got none"

    print("[PASS] Non-deadlocking validator: 6 critical fails -> exit 1; 6 advisory issues -> exit 0 + warnings[]")


def main() -> int:
    test_harbor_compliance()
    test_pdf_docx_txt_preanalyzer_and_guards()
    test_non_deadlocking_critical_vs_advisory()
    print(f"ALL V2 TESTS PASSED FOR {CID}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
