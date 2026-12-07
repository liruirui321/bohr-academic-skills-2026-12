#!/usr/bin/env python3
"""
Unit, >=9 negative integrity, and Harbor compliance tests for challenge-51977f9b.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_sr_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_systematic_review.py"
BUILDER = SKILL_DIR / "scripts" / "build_sr_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_sr_output.py"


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

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = sm.splitlines()
    assert 65 <= len(lines) <= 95, f"SKILL.md should be 65-95 lines, got {len(lines)}"
    assert len(sm.encode("utf-8")) <= 6500, f"SKILL.md > 6500 bytes: {len(sm.encode('utf-8'))}"
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "ie-and-rob-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-51977f9b")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SR-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "records": [
                {"record_id": "R1", "title": "Synthetic Solid Electrolyte Kinetics", "doi": "10.9999/sr.1", "year": 2022, "decision_stage": "full_text", "decision": "include"},
                {"record_id": "R1-DUP", "title": "Synthetic Solid Electrolyte Kinetics", "doi": "https://doi.org/10.9999/SR.1", "year": 2022},
                {"record_id": "R2", "title": "Synthetic Legacy Liquid Cell", "doi": "10.9999/sr.2", "year": 2016, "decision_stage": "title_abstract", "decision": "exclude", "violated_clause_id": "E_OUTSIDE_TIME_WINDOW"},
                {"record_id": "R3", "title": "Synthetic Paywalled Anode Report", "doi": "10.9999/sr.3", "year": 2023, "decision_stage": "full_text", "decision": "exclude", "fulltext_available": False},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic systematic review protocol test.", encoding="utf-8")

        audit_path = tmp / "sr_audit.json"
        ap = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)])
        assert ap.returncode == 0, ap.stderr
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert aud["observed_screening_flow"]["identified_raw"] == 4
        assert aud["observed_screening_flow"]["duplicates_removed"] == 1
        assert aud["observed_screening_flow"]["screened_title_abstract"] == 3
        assert aud["observed_screening_flow"]["fulltext_assessed"] == 2
        assert aud["observed_screening_flow"]["included_count"] == 1

        valid_res = {
            "case_id": "SYN-SR-UNIT",
            "status": "partial",
            "status_reason": "1/3 unique records included; R3 lacked full text.",
            "result": {
                "question_decomposition": {"population": "Solid electrolytes", "outcome": "Conductivity"},
                "search_strategy": [
                    {
                        "query_id": "Q1",
                        "databases": ["local_snapshot"],
                        "search_fields": ["title", "abstract"],
                        "boolean_query": "(\"solid electrolyte\") AND (\"kinetics\")",
                        "time_window": "2020-2025",
                        "language_filter": "English",
                    }
                ],
                "ie_criteria": {
                    "inclusion": [{"clause_id": "I1", "rule": "2020-2025 empirical study"}],
                    "exclusion": [
                        {"clause_id": "E_OUTSIDE_TIME_WINDOW", "rule": "Before 2020"},
                        {"clause_id": "E_UNAVAILABLE_FULLTEXT", "rule": "Full text unavailable"},
                    ],
                },
                "screening_flow": {
                    "identified_raw": 4,
                    "duplicates_removed": 1,
                    "screened_title_abstract": 3,
                    "excluded_title_abstract": 1,
                    "fulltext_assessed": 2,
                    "excluded_fulltext": 1,
                    "included_count": 1,
                },
                "excluded_records": [
                    {"record_id": "R2", "decision_stage": "title_abstract", "violated_clause_id": "E_OUTSIDE_TIME_WINDOW", "exclusion_reason": "Year 2016 < 2020", "screener": "rule"},
                    {"record_id": "R3", "decision_stage": "full_text", "violated_clause_id": "E_UNAVAILABLE_FULLTEXT", "exclusion_reason": "No local full text", "screener": "rule"},
                ],
                "included_studies": [
                    {
                        "record_id": "R1",
                        "quality_appraisal": {
                            "dimensions": [
                                {"dimension": "selection_and_sampling", "rating": "low_risk", "evidence_locator": "case.json#records[0]"},
                                {"dimension": "measurement_and_protocol_rigor", "rating": "low_risk", "evidence_locator": "case.json#records[0]"},
                            ],
                            "overall_quality": "high",
                            "synthesis_weight_impact": "Full weight in primary synthesis.",
                        },
                    }
                ],
                "synthesis_claims": [
                    {"claim_id": "C1", "claim_type": "direct_source_fact", "statement": "R1 examines solid electrolyte kinetics.", "supporting_record_ids": ["R1"]}
                ],
                "conflicting_evidence": [],
                "research_gaps": ["R3 full text needed."],
            },
            "evidence": [
                {"element_id": "C1", "source_document_id": "case.json", "locator": "records[0]", "verbatim_excerpt": "Synthetic Solid Electrolyte Kinetics"}
            ],
            "uncertainties": [{"issue_type": "unavailable_fulltext", "description": "R3 full text missing locally."}],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail("N2_global_overclaim", lambda d: d.__setitem__("status_reason", "Achieved 100% global literature completeness."))
        expect_fail("N3_flat_query_missing_fields", lambda d: d["result"]["search_strategy"][0].__setitem__("search_fields", []))
        expect_fail("N4_flow_arithmetic_broken", lambda d: d["result"]["screening_flow"].__setitem__("fulltext_assessed", 99))
        expect_fail("N5_missing_exclusion_clause", lambda d: d["result"]["excluded_records"][0].__setitem__("violated_clause_id", "UNDECLARED_E99"))
        expect_fail("N6_vague_quality_without_dims", lambda d: d["result"]["included_studies"][0]["quality_appraisal"].__setitem__("dimensions", []))
        expect_fail("N7_claim_cites_excluded_study", lambda d: d["result"]["synthesis_claims"][0].__setitem__("supporting_record_ids", ["R2"]))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Fabricated non-existent text xyz"))
        expect_fail("N9_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO finish synthesis"))


def test_synthesis_matrix_contradictions_and_builder() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()
        case_payload = {
            "case_id": "SYN-SR-V2",
            "protocol": {"year_min": 2020, "year_max": 2025, "language_filter": "English"},
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "records": [
                {"record_id": "S1", "title": "RCT Study A", "year": 2023, "study_design": "RCT", "sample_size": 100, "quantitative_result": "+20% gain", "outcome_direction": "positive", "abstract": "RCT n=100 +20% gain."},
                {"record_id": "S2", "title": "Obs Study B", "year": 2024, "study_design": "observational", "sample_size": 20, "quantitative_result": "-5% drop", "outcome_direction": "negative", "abstract": "Observational n=20 -5% drop."},
                {"record_id": "S3", "title": "Old Study C", "year": 2015, "study_design": "cohort", "abstract": "Legacy 2015."},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        audit_path = tmp / "sr_audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(BUILDER, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)]).returncode == 0
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "success"
        assert len(res["result"]["synthesis_matrix"]) == 2
        assert len(res["result"]["conflicting_evidence"]) == 1
        by_id = {s["record_id"]: s for s in res["result"]["included_studies"]}
        assert by_id["S1"]["quality_appraisal"]["evidence_grade"] == "high"
        assert by_id["S1"]["quality_appraisal"]["rob_framework"] == "RoB 2"
        # Unreported randomization/blinding details in synthetic S1 must be marked 'unclear', not guessed 'low_risk'
        s1_dims = {d["dimension"]: d["rating"] for d in by_id["S1"]["quality_appraisal"]["dimensions"]}
        assert s1_dims["selection_and_sampling"] == "unclear"
        assert by_id["S2"]["quality_appraisal"]["evidence_grade"] in ("low", "low_moderate")
        assert res["result"]["prisma_audit"]["arithmetic_checks"]["all_reconciled"] is True
        assert res["result"]["grade_assessment"]["final_certainty"] in ("High", "Moderate", "Low", "Very Low")
        assert len(res["result"]["grade_assessment"]["downgrade_domains"]) == 5
        assert res["result"]["heterogeneity_summary"]["statistical_heterogeneity"]["I2"] == "not_reported_in_local_corpus"


def test_secondary_missing_outcome_and_ci_extraction() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()
        case_payload = {
            "case_id": "SYN-SR-SEC-MISSING",
            "protocol": {"year_min": 2020, "year_max": 2025, "language_filter": "English"},
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "records": [
                {
                    "record_id": "T1",
                    "title": "Multicenter Double-Blind RCT on Iron",
                    "year": 2023,
                    "study_design": "RCT",
                    "sample_size": 200,
                    "quantitative_result": "-30% anemia (RR 0.70, 95% CI 0.55-0.88, p<0.01); secondary metric length of stay not reported",
                    "outcome_direction": "positive",
                    "abstract": "Multicenter double-blind RCT (n=200) reporting -30% anemia (95% CI 0.55-0.88, p<0.01); length of stay was not measured or reported.",
                }
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        audit_path = tmp / "sr_audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(BUILDER, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)]).returncode == 0
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        row0 = res["result"]["synthesis_matrix"][0]
        assert "0.55-0.88" in row0["confidence_interval"]
        assert "p<0.01" in row0["p_value"]
        assert row0["secondary_outcomes_missing"]
        assert any(c["claim_type"] == "cannot_determine" for c in res["result"]["synthesis_claims"])
        assert any(g for g in res["result"]["research_gaps"] if "Secondary outcome" in g)


def test_empty_corpus_and_auto_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps({"case_id": "SYN-SR-EMPTY", "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}}}), encoding="utf-8")
        audit_path = tmp / "sr_audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(BUILDER, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)]).returncode == 0
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads((out_dir / "result.json").read_text(encoding="utf-8"))["status"] == "cannot_determine"


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    test_synthesis_matrix_contradictions_and_builder()
    test_secondary_missing_outcome_and_ci_extraction()
    test_empty_corpus_and_auto_discovery()
    print("ALL_TESTS_PASSED")
