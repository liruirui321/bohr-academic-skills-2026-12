#!/usr/bin/env python3
"""
Unit, multi-source PICO/RoB/conflict, auto-discovery, critical-fail vs advisory-warning,
and Harbor compliance tests for challenge-51977f9b (Harbor V2).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B submissions/challenge-51977f9b/tests/test_sr_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_systematic_review.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_sr_output.py"
EXPECTED_GH_URL = "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-51977f9b"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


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

    skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = skill_text.splitlines()
    assert 100 <= len(lines) <= 200, f"SKILL.md line count {len(lines)} outside [100, 200]"
    fm = re.match(r"^---\n(.*?)\n---", skill_text, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version: 2.0.0", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "ie-and-rob-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == [EXPECTED_GH_URL], f"Unexpected GITHUB_URL.txt: {gh}"


def test_multisource_audit_and_validation() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SR-V2",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "summary_md": {"type": "path", "required": True, "value": "summary.md"},
            },
            "records": [
                {
                    "record_id": "R1",
                    "title": "Synthetic Solid Electrolyte Kinetics Trial",
                    "doi": "10.9999/sr.1",
                    "year": 2022,
                    "decision_stage": "full_text",
                    "decision": "include",
                    "abstract": "Randomized controlled trial (n = 120 participants) with double-blind calibrated impedance assay and multivariate adjustment showing significantly improved proton conductivity.",
                },
                {
                    "record_id": "R1-DUP",
                    "title": "Synthetic Solid Electrolyte Kinetics Trial",
                    "doi": "https://doi.org/10.9999/SR.1",
                    "year": 2022,
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic V2 multi-source systematic review test.", encoding="utf-8")

        # BibTeX source (conflicting null outcome)
        (in_dir / "extra.bib").write_text(
            '@article{R4,\n  title = {Synthetic Solid Electrolyte Kinetics Reanalysis},\n  year = {2023},\n  doi = {10.9999/sr.4},\n  abstract = {Retrospective cohort study of 45 patients; unadjusted analysis showed no statistically significant difference in proton conductivity.}\n}\n',
            encoding="utf-8",
        )
        # RIS source (excluded at TA)
        (in_dir / "legacy.ris").write_text(
            "TY  - JOUR\nID  - R2\nTI  - Synthetic Legacy Liquid Cell\nDO  - 10.9999/sr.2\nPY  - 2016\nER  -\n",
            encoding="utf-8",
        )
        # CSV source (unavailable fulltext)
        (in_dir / "screening.csv").write_text(
            "record_id,title,doi,year,decision_stage,decision,violated_clause_id,fulltext_available\n"
            "R3,Synthetic Paywalled Anode Report,10.9999/sr.3,2023,full_text,exclude,E_UNAVAILABLE_FULLTEXT,false\n",
            encoding="utf-8",
        )
        # JSONL source (additional excluded TA record)
        (in_dir / "more.jsonl").write_text(
            json.dumps({
                "record_id": "R5",
                "title": "Editorial on Battery Membranes",
                "year": 2021,
                "decision_stage": "title_abstract",
                "decision": "exclude",
                "violated_clause_id": "E_WRONG_STUDY_TYPE",
            })
            + "\n",
            encoding="utf-8",
        )
        # TXT sidecar enriching R2 exclusion metadata via text record
        (in_dir / "notes.md").write_text(
            "### R2 Note\nRecord_ID: R2-NOTE\nTitle: Synthetic Legacy Liquid Cell Addendum\nDOI: 10.9999/sr.2b\nYear: 2016\nDecision_Stage: title_abstract\nDecision: exclude\nViolated_Clause_ID: E_OUTSIDE_TIME_WINDOW\n",
            encoding="utf-8",
        )

        audit_path = tmp / "work" / "sr_audit.json"
        t0 = time.monotonic()
        ap = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)])
        elapsed = time.monotonic() - t0
        assert ap.returncode == 0, ap.stderr
        assert elapsed < 2.0, f"Auditor took {elapsed:.3f}s (>= 2.0s)"

        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        flow = aud["observed_screening_flow"]
        assert flow["identified_raw"] == 7
        assert flow["duplicates_removed"] == 1
        assert flow["screened_title_abstract"] == 6
        assert aud["unavailable_fulltext_ids"] == ["R3"]

        by_id = {r["record_id"]: r for r in aud["unique_records"]}
        assert by_id["R1"]["profile_and_rob"]["study_design"] == "rct"
        assert by_id["R1"]["profile_and_rob"]["outcome_direction"] == "positive"
        assert by_id["R1"]["profile_and_rob"]["sample_size_mentions"]
        assert by_id["R1"]["profile_and_rob"]["rob_cues"]["selection_bias"]
        assert by_id["R1"]["profile_and_rob"]["rob_cues"]["measurement_validity"]
        assert by_id["R4"]["profile_and_rob"]["study_design"] == "cohort"
        assert by_id["R4"]["profile_and_rob"]["outcome_direction"] == "null"
        assert aud["conflicting_evidence_candidates"], "Expected R1 vs R4 conflict candidate"

        valid_res = {
            "case_id": "SYN-SR-V2",
            "status": "partial",
            "status_reason": "1/6 screened records explicitly included, 1 pending full-text review (R4), R3 lacked full text.",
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
                        {"clause_id": "E_WRONG_STUDY_TYPE", "rule": "Editorial excluded"},
                    ],
                },
                "screening_flow": {
                    "identified_raw": 7,
                    "duplicates_removed": 1,
                    "screened_title_abstract": 6,
                    "excluded_title_abstract": 2,
                    "fulltext_assessed": 4,
                    "excluded_fulltext": 2,
                    "included_count": 2,
                },
                "excluded_records": [
                    {"record_id": "R2-NOTE", "decision_stage": "title_abstract", "violated_clause_id": "E_OUTSIDE_TIME_WINDOW", "exclusion_reason": "Year 2016 < 2020", "screener": "rule"},
                    {"record_id": "R5", "decision_stage": "title_abstract", "violated_clause_id": "E_WRONG_STUDY_TYPE", "exclusion_reason": "Editorial", "screener": "rule"},
                    {"record_id": "R3", "decision_stage": "full_text", "violated_clause_id": "E_UNAVAILABLE_FULLTEXT", "exclusion_reason": "No local full text", "screener": "rule"},
                    {"record_id": "R2", "decision_stage": "full_text", "violated_clause_id": "E_OUTSIDE_TIME_WINDOW", "exclusion_reason": "Year 2016 < 2020", "screener": "rule"},
                ],
                "included_studies": [
                    {
                        "record_id": "R1",
                        "quality_appraisal": {
                            "dimensions": [
                                {"dimension": "selection_bias", "rating": "low_risk", "evidence_locator": "case.json#R1"},
                                {"dimension": "measurement_validity", "rating": "low_risk", "evidence_locator": "case.json#R1"},
                            ],
                            "overall_quality": "high",
                            "synthesis_weight_impact": "Primary RCT benchmark.",
                        },
                    },
                    {
                        "record_id": "R4",
                        "quality_appraisal": {
                            "dimensions": [
                                {"dimension": "selection_bias", "rating": "moderate_concern", "evidence_locator": "extra.bib#R4"},
                                {"dimension": "confounding_control", "rating": "high_risk", "evidence_locator": "extra.bib#R4"},
                            ],
                            "overall_quality": "moderate",
                            "synthesis_weight_impact": "Lower weight due to retrospective unadjusted design.",
                        },
                    },
                ],
                "synthesis_claims": [
                    {"claim_id": "C1", "claim_type": "direct_source_fact", "statement": "R1 reports improved conductivity while R4 finds no significant difference.", "supporting_record_ids": ["R1", "R4"]}
                ],
                "conflicting_evidence": [
                    {"pair_id": "CONF-001", "record_ids": ["R1", "R4"], "summary": "RCT positive vs retrospective cohort null."}
                ],
                "research_gaps": ["R3 full text needed."],
            },
            "evidence": [
                {"element_id": "C1", "source_document_id": "case.json", "locator": "records[0]", "verbatim_excerpt": "Synthetic Solid Electrolyte Kinetics Trial"}
            ],
            "uncertainties": [{"issue_type": "unavailable_fulltext", "description": "R3 full text missing locally."}],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        (out_dir / "summary.md").write_text("# Synthetic Summary\n", encoding="utf-8")

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vrep = json.loads(vp.stdout)
        assert vrep["valid"] is True and vrep["critical_errors"] == [] and vrep["warnings"] == [], vrep

        # Critical failures -> exit 1
        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
            assert v.returncode == 1, f"Critical check '{name}' passed unexpectedly: {v.stdout}"
            rep = json.loads(v.stdout)
            assert rep["critical_errors"], f"Critical check '{name}' missing critical_errors"

        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG_ID"))
        expect_critical_fail("C2_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("status_reason", "TODO finish synthesis"))
        expect_critical_fail("C4_placeholder_insert", lambda d: d["result"]["research_gaps"].__setitem__(0, "[insert gap here]"))

        # Missing required dynamic output_contract path -> exit 1
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        (out_dir / "summary.md").unlink()
        v_missing_contract = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert v_missing_contract.returncode == 1
        (out_dir / "summary.md").write_text("# Synthetic Summary\n", encoding="utf-8")

        # Invalid JSON -> exit 1
        (out_dir / "result.json").write_text("{broken json", encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1

        # Advisory warnings -> exit 0 + warning detected
        def expect_advisory_warning(name: str, mutator) -> None:
            warn_obj = json.loads(json.dumps(valid_res))
            mutator(warn_obj)
            (out_dir / "result.json").write_text(json.dumps(warn_obj, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
            assert v.returncode == 0, f"Advisory check '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert rep["critical_errors"] == [] and len(rep["warnings"]) >= 1, f"Advisory '{name}' missed warning: {rep}"

        expect_advisory_warning("W1_global_overclaim", lambda d: d.__setitem__("status_reason", "Achieved 100% global literature completeness."))
        expect_advisory_warning("W2_flat_query_missing_fields", lambda d: d["result"]["search_strategy"][0].__setitem__("search_fields", []))
        expect_advisory_warning("W3_flow_arithmetic_broken", lambda d: d["result"]["screening_flow"].__setitem__("fulltext_assessed", 99))
        expect_advisory_warning("W4_undeclared_clause", lambda d: d["result"]["excluded_records"][0].__setitem__("violated_clause_id", "UNDECLARED_E99"))
        expect_advisory_warning("W5_vague_quality_without_dims", lambda d: d["result"]["included_studies"][0]["quality_appraisal"].__setitem__("dimensions", []))
        expect_advisory_warning("W6_claim_cites_excluded_study", lambda d: d["result"]["synthesis_claims"][0].__setitem__("supporting_record_ids", ["R3"]))
        expect_advisory_warning("W7_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Fabricated non-existent text xyz"))
        expect_advisory_warning("W8_empty_conflict_list", lambda d: d["result"].__setitem__("conflicting_evidence", []))


def test_auto_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "papers.csv").write_text(
            "record_id,title,year,decision_stage,decision,abstract\n"
            "S1,Synthetic Auto-Discovered Study,2024,full_text,include,Double-blind randomized trial (N=80) significantly improved yield.\n",
            encoding="utf-8",
        )
        # Run auditor with NO --input-dir, NO --case-json, NO --out
        ap = run_py(AUDITOR, [], cwd=tmp)
        assert ap.returncode == 0, ap.stderr
        aud = json.loads((tmp / "work" / "sr_audit.json").read_text(encoding="utf-8"))
        assert aud["case_json_found"] is False
        assert aud["observed_screening_flow"]["included_count"] == 1

        (tmp / "output" / "result.json").write_text(
            json.dumps({
                "case_id": "",
                "status": "success",
                "status_reason": "Completed local audit without case.json.",
                "result": {"included_studies": [{"record_id": "S1"}]},
            }),
            encoding="utf-8",
        )
        # Run validator with NO flags at all from tmp cwd
        vp = run_py(VALIDATOR, [], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vrep = json.loads(vp.stdout)
        assert vrep["valid"] is True and vrep["critical_errors"] == []
        assert any("case.json not found" in w for w in vrep["warnings"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_multisource_audit_and_validation()
    test_auto_discovery_and_missing_case_json()
    print("ALL_TESTS_PASSED")
