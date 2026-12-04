#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-bace1c46.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_quality_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INVENTORIER = SKILL_DIR / "scripts" / "inventory_and_assess_corpus.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_quality_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total_bytes = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {rel}"
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("appraisal-rubrics.json", "config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-bace1c46")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        ft_body = (
            "Methods: This randomized controlled trial enrolled 120 participants per arm using "
            "computer-generated block randomization with blinded outcome assessment. "
            "Results: Primary endpoint achieved 98% retention under intention-to-treat analysis. "
            "Declarations: Authors report no conflicts of interest. " * 6
        )
        case_payload = {
            "case_id": "SYN-QA-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "documents": [
                {"doc_id": "D1", "title": "Synthetic Fulltext RCT", "doi": "10.9999/d1", "full_text": ft_body},
                {"doc_id": "D2", "title": "Synthetic Abstract Only Cohort", "doi": "10.9999/d2", "abstract": "Cohort of 60 patients followed for 12 months showing trend in biomarker levels."},
            ],
            "incremental_import_states": [{"state_id": "IMP-1", "added_docs": ["D2"]}],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Evaluate study quality and risk of bias with evidence anchors.", encoding="utf-8")

        inv_path = tmp / "quality_inventory.json"
        p = run_py(INVENTORIER, ["--input-dir", str(in_dir), "--out", str(inv_path)])
        assert p.returncode == 0, p.stderr
        inv = json.loads(inv_path.read_text(encoding="utf-8"))
        assert inv["document_count"] == 2
        assert inv["documents"][0]["text_availability"] == "full_text"
        assert inv["documents"][1]["text_availability"] == "abstract_only"

        valid_result = {
            "case_id": "SYN-QA-UNIT",
            "status": "partial",
            "status_reason": "D1 appraised from full text; D2 abstract_only so full-text domains abstained as insufficient_evidence.",
            "result": {
                "corpus_screening_summary": {"total_documents": 2, "full_text": 1, "abstract_only": 1},
                "source_provenance_boundary": {"live_remote_coverage": "not_checked_offline", "incremental_imports_separated": True},
                "appraisals": [
                    {
                        "doc_id": "D1",
                        "text_availability": "full_text",
                        "study_design_detected": "rct",
                        "dimensions": [
                            {"dimension_group": "study_design", "checkpoint": "randomization", "judgment": "adequate", "rob_status": "no_indication", "evidence_locator": "D1 Methods", "rationale": "Block randomization reported."},
                            {"dimension_group": "evidence_sufficiency", "checkpoint": "sample_size", "judgment": "adequate", "rob_status": "no_indication", "evidence_locator": "D1 Methods", "rationale": "120 participants per arm."},
                            {"dimension_group": "risk_of_bias", "checkpoint": "blinding_and_itt", "judgment": "adequate", "rob_status": "no_indication", "evidence_locator": "D1 Results", "rationale": "Blinded assessment and 98% ITT retention."},
                            {"dimension_group": "reporting_completeness", "checkpoint": "coi", "judgment": "adequate", "rob_status": "no_indication", "evidence_locator": "D1 Declarations", "rationale": "No conflicts of interest stated."},
                        ],
                        "overall_grade": "high",
                        "grade_rationale": "Full text available; all 4 dimension groups show no_indication of bias.",
                    },
                    {
                        "doc_id": "D2",
                        "text_availability": "abstract_only",
                        "study_design_detected": "observational_cohort",
                        "dimensions": [
                            {"dimension_group": "study_design", "checkpoint": "cohort_frame", "judgment": "partial_abstract", "rob_status": "insufficient_evidence", "evidence_locator": "D2 Abstract", "rationale": "Abstract states cohort of 60 patients without selection protocol."},
                            {"dimension_group": "evidence_sufficiency", "checkpoint": "stats", "judgment": "cannot_evaluate", "rob_status": "insufficient_evidence", "rationale": "Full text unavailable."},
                            {"dimension_group": "risk_of_bias", "checkpoint": "confounding", "judgment": "cannot_evaluate", "rob_status": "insufficient_evidence", "rationale": "Full text unavailable."},
                            {"dimension_group": "reporting_completeness", "checkpoint": "methods_and_coi", "judgment": "cannot_evaluate", "rob_status": "insufficient_evidence", "rationale": "Full text unavailable."},
                        ],
                        "overall_grade": "cannot_determine",
                        "grade_rationale": "Abstract-only record; abstained on full-text quality and RoB checkpoints.",
                    },
                ],
            },
            "evidence": [
                {"element_id": "EV1", "source_document_id": "D1", "locator": "D1 Methods", "verbatim_excerpt": "computer-generated block randomization with blinded outcome assessment"}
            ],
            "uncertainties": [
                {"issue_type": "abstract_only_abstention", "description": "D2 lacks full text.", "manual_review_target": "D2"}
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--inventory-json", str(inv_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--inventory-json", str(inv_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "complete"))
        expect_fail("N3_fabricated_fulltext_rob_on_abstract_only", lambda d: d["result"]["appraisals"][1]["dimensions"][2].__setitem__("rob_status", "no_indication"))
        expect_fail("N4_fabricated_high_grade_on_abstract_only", lambda d: d["result"]["appraisals"][1].__setitem__("overall_grade", "high"))
        expect_fail("N5_isolated_grade_no_rationale", lambda d: d["result"]["appraisals"][0].__setitem__("grade_rationale", ""))
        expect_fail("N6_missing_dimension_group", lambda d: d["result"]["appraisals"][0]["dimensions"].pop())
        expect_fail("N7_non_insufficient_without_locator", lambda d: d["result"]["appraisals"][0]["dimensions"][0].pop("evidence_locator"))
        expect_fail("N8_false_live_remote_coverage", lambda d: d["result"]["source_provenance_boundary"].__setitem__("live_remote_coverage", "verified_live"))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Completely hallucinated sentence not in D1"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD finish D2 appraisal"))

        print("ALL challenge-bace1c46 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
