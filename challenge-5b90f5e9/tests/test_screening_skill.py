#!/usr/bin/env python3
"""
Unit, 10 negative integrity, and Harbor compliance tests for challenge-5b90f5e9.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_screening_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_screening.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_screening_output.py"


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

    fm_match = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "screening-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-5b90f5e9")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SCR-UNIT",
            "criteria_version": "v1.0",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "records": [
                {"record_id": "R1", "title": "Synthetic Human Cohort Study", "abstract": "Prospective human cohort evaluating biomarker.", "doi": "10.9999/syn.1", "authors": ["Lin, T."], "year": 2023, "source_db": "crossref_local"},
                {"record_id": "R1-DUP", "title": "Synthetic Human Cohort Study", "abstract": "Prospective human cohort evaluating biomarker.", "doi": "https://doi.org/10.9999/syn.1", "authors": ["Lin, T."], "year": 2023, "source_db": "europepmc_local", "is_synthetic_fixture": True},
                {"record_id": "R2", "title": "Synthetic Murine Model Note", "abstract": "In vitro murine cell line experiment.", "doi": "10.9999/syn.2", "authors": ["Wu, H."], "year": 2022, "source_db": "crossref_local"},
                {"record_id": "R3", "title": "Synthetic Pilot Brief Report", "abstract": "", "doi": "10.9999/syn.3", "authors": ["Xu, P."], "year": 2024, "source_db": "europepmc_local"},
            ],
            "reviewer_opinions": [
                {
                    "record_id": "R3",
                    "is_synthetic_fixture": True,
                    "reviewer_a": {"decision": "include", "reason_code": "INC_MEETS_ALL_CRITERIA"},
                    "reviewer_b": {"decision": "exclude", "reason_code": "EXC_WRONG_STUDY_DESIGN"},
                }
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic screening test.", encoding="utf-8")

        audit_path = tmp / "audit.json"
        p = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)])
        assert p.returncode == 0, p.stderr
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert aud["prisma_counts"]["raw_record_count"] == 4
        assert aud["prisma_counts"]["duplicate_removed_count"] == 1
        assert aud["prisma_counts"]["deduplicated_count"] == 3
        assert len(aud["detected_conflicts"]) == 1

        valid_result = {
            "case_id": "SYN-SCR-UNIT",
            "status": "partial",
            "status_reason": "Screened all 3 deduplicated records; R3 escalated for missing abstract and synthetic reviewer conflict.",
            "result": {
                "protocol_summary": {"criteria_version": "v1.0", "databases": ["crossref_local", "europepmc_local"], "search_queries": ["synthetic"]},
                "prisma_flow": {"raw_record_count": 4, "duplicate_removed_count": 1, "deduplicated_count": 3, "included_count": 1, "excluded_count": 1, "uncertain_count": 1},
                "deduplication_log": aud["deduplication_log"],
                "screening_decisions": [
                    {"record_id": "R1", "criteria_version": "v1.0", "decision": "include", "reason_code": "INC_MEETS_ALL_CRITERIA", "supporting_excerpt": "Prospective human cohort evaluating biomarker."},
                    {"record_id": "R2", "criteria_version": "v1.0", "decision": "exclude", "reason_code": "EXC_WRONG_POPULATION", "supporting_excerpt": "In vitro murine cell line experiment."},
                    {"record_id": "R3", "criteria_version": "v1.0", "decision": "uncertain_needs_human_review", "reason_code": "UNC_INSUFFICIENT_ABSTRACT_NEEDS_FULLTEXT", "supporting_excerpt": "Synthetic Pilot Brief Report"},
                ],
                "conflict_arbitration_log": [
                    {"record_id": "R3", "conflict_type": "inclusion_vs_exclusion", "arbitration_decision": "uncertain_needs_human_review", "arbitration_rationale": "Missing abstract requires human full-text verification."}
                ],
                "human_confirmation_queue": [{"record_id": "R3"}],
                "boundary_declaration": {"live_database_recall": "not_claimed_finite_snapshot", "human_review_fabricated": False},
            },
            "evidence": [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "records[0]", "verbatim_excerpt": "Prospective human cohort evaluating biomarker."}],
            "uncertainties": [{"issue_type": "missing_abstract", "description": "R3 abstract empty; escalated to human review.", "manual_review_target": "record:R3"}],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "finished"))
        expect_fail("N3_prisma_imbalance", lambda d: d["result"]["prisma_flow"].__setitem__("included_count", 2))
        expect_fail("N4_criteria_version_drift", lambda d: d["result"]["screening_decisions"][1].__setitem__("criteria_version", "v0.9"))
        expect_fail("N5_vague_reason_code", lambda d: d["result"]["screening_decisions"][1].__setitem__("reason_code", "IRRELEVANT"))
        expect_fail("N6_ungrounded_supporting_excerpt", lambda d: d["result"]["screening_decisions"][0].__setitem__("supporting_excerpt", "Invented phrase xyz"))
        expect_fail("N7_dropped_conflict_log", lambda d: d["result"].__setitem__("conflict_arbitration_log", []))
        expect_fail("N8_fabricated_human_review", lambda d: d["result"]["boundary_declaration"].__setitem__("human_review_fabricated", True))
        expect_fail("N9_ungrounded_evidence", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Not in input"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD finish screening"))

        print("ALL challenge-5b90f5e9 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
