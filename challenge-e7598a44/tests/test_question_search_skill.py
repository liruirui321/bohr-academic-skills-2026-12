#!/usr/bin/env python3
"""
Unit, V2 domain-upgrade, 10 negative integrity, and Harbor compliance tests for challenge-e7598a44.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_question_search_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PLANNER = SKILL_DIR / "scripts" / "plan_and_audit_search.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_question_search.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True, check=False)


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

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    sm_lines = sm_text.splitlines()
    assert 65 <= len(sm_lines) <= 72, f"SKILL.md line count {len(sm_lines)} outside [65, 72]"
    assert len(sm_text.encode("utf-8")) <= 5529, f"SKILL.md bytes {len(sm_text.encode('utf-8'))} > 5529"
    assert "--input-dir /input" not in sm_text and "--case-json /input/case.json" not in sm_text
    fm_match = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "convergence-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-e7598a44")


def test_clean_solvable_v2_facets() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        case_payload = {
            "case_id": "SYN-QDS-CLEAN",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "research_question": "Does Al2O3 ALD coating suppress dendrite growth vs bare LLZO in 2020-2025?",
            "pico_facets": {
                "population": ["LLZO"],
                "intervention_or_method": ["atomic layer deposition", "Al2O3"],
                "comparator": ["bare LLZO"],
                "outcome": ["critical current density", "dendrite suppression"],
                "constraints": ["2020-2025"],
            },
            "subquestions": [
                {
                    "subquestion_id": "SQ-1",
                    "question_text": "Dendrite suppression on LLZO with ALD Al2O3 vs bare LLZO",
                    "facets": {"object": "LLZO", "mechanism": "dendrite suppression", "method": "atomic layer deposition", "time_window": "2020-2025", "comparison": "bare LLZO", "evidence_requirement": "critical current density"},
                    "keywords": ["llzo", "dendrite suppression"],
                }
            ],
            "papers": [
                {
                    "paper_id": "P-FULL",
                    "doi": "10.9999/clean.1",
                    "year": 2023,
                    "title": "Al2O3 Atomic Layer Deposition on LLZO vs Bare LLZO",
                    "abstract": "Ultrathin Al2O3 ALD coating suppresses dendrite suppression and raises critical current density vs bare LLZO.",
                    "supports_subquestions": ["SQ-1"],
                },
                {
                    "paper_id": "P-PARTIAL",
                    "doi": "10.9999/clean.2",
                    "year": 2022,
                    "title": "LLZO Symmetric Cell Cycling Review",
                    "abstract": "Discusses LLZO critical current density in symmetric cells.",
                    "supports_subquestions": ["SQ-1"],
                },
            ],
            "query_rounds": [
                {"round_id": "R1", "target_subquestion_ids": ["SQ-1"], "query_string": "LLZO AND ALD AND bare LLZO AND critical current density AND 2020-2025", "results": [{"doi": "10.9999/clean.1", "title": "Al2O3 Atomic Layer Deposition on LLZO vs Bare LLZO"}]},
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Clean PICO search unit test.", encoding="utf-8")
        aud_p = tmp / "audit.json"
        p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(aud_p)])
        assert p.returncode == 0, p.stderr
        aud = json.loads(aud_p.read_text(encoding="utf-8"))
        assert aud["status"] == "success"
        assert aud["stopping_decision"]["stop_reason"] == "evidence_sufficient"
        assert aud["master_dropped_facets"] == []
        rf = {r["paper_id"]: r for r in aud["record_facet_matrix"]}
        assert rf["P-FULL"]["satisfies_all_required_facets"] is True
        assert rf["P-PARTIAL"]["satisfies_all_required_facets"] is False
        assert "comparator" in rf["P-PARTIAL"]["missing_facets"]


def test_redteam_w6_regressions() -> None:
    """Verify same-title/diff-DOI conflict, untagged noisy round, off-topic exclusion, and partial stop_reason."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        case_payload = {
            "case_id": "SYN-QDS-RT-REG",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "research_question": "Does MSN-siRNA reduce tumor volume vs naked siRNA in mouse xenografts (2021-2025)?",
            "time_window": "2021-2025",
            "pico_facets": {
                "population": ["mouse xenograft"],
                "intervention_or_method": ["mesoporous silica nanoparticle", "MSN-siRNA"],
                "comparator": ["naked siRNA"],
                "outcome": ["tumor volume reduction"],
                "constraints": ["2021-2025"],
            },
            "subquestions": [
                {
                    "subquestion_id": "SQ-1",
                    "question_text": "MSN-siRNA vs naked siRNA tumor volume reduction in mouse xenografts",
                    "facets": {"object": "mouse xenograft", "mechanism": "RNAi", "method": "MSN-siRNA", "time_window": "2021-2025", "comparison": "naked siRNA", "evidence_requirement": "tumor volume reduction"},
                    "keywords": ["mouse xenograft", "mesoporous silica nanoparticle", "tumor volume reduction"],
                }
            ],
            "papers": [
                {"paper_id": "R-01", "doi": "10.9999/rt.01", "year": 2023, "title": "Targeted MSN-siRNA Suppresses Xenograft Tumor Growth", "abstract": "Mouse xenograft model shows MSN-siRNA achieves tumor volume reduction vs naked siRNA."},
                {"paper_id": "R-02", "doi": "10.9999/rt.99", "year": 2023, "title": "Targeted MSN-siRNA Suppresses Xenograft Tumor Growth", "abstract": "Conflicting DOI duplicate for mouse xenograft MSN-siRNA tumor volume reduction vs naked siRNA."},
                {"paper_id": "R-OFF", "doi": "10.9999/rt.05", "year": 2022, "title": "Mesoporous Silica Nanoparticle Dye Adsorption in Textile Wastewater", "abstract": "Methylene blue dye adsorption onto mesoporous silica nanoparticle powders."},
            ],
            "query_rounds": [
                {
                    "round_id": "RT-NOISY",
                    "target_subquestion_ids": ["SQ-1"],
                    "query_string": "\"mesoporous silica nanoparticle\" AND \"tumor\"",
                    "results": [
                        {"id": "H1", "doi": "10.9999/rt.01", "title": "Targeted MSN-siRNA Suppresses Xenograft Tumor Growth"},
                        {"id": "H2", "doi": "10.9999/rt.05", "title": "Mesoporous Silica Nanoparticle Dye Adsorption in Textile Wastewater"},
                        {"id": "H3", "doi": "10.9999/rt.06", "title": "Brain Tumor Epidemiology Survey in Urban Hospitals"},
                    ],
                }
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Regression unit test.", encoding="utf-8")
        aud_p = tmp / "aud.json"
        p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(aud_p)])
        assert p.returncode == 0, p.stderr
        aud = json.loads(aud_p.read_text(encoding="utf-8"))

        # 1. Same title + different DOIs -> identifier_conflict & only 1 full_facet_match (no double count)
        uncs = {u["issue_type"] for u in aud["uncertainties"]}
        assert "identifier_conflict" in uncs
        assert aud["facet_summary"]["full_facet_match_count"] == 1
        assert aud["facet_summary"]["full_facet_match_ids"] == ["R-01"]

        # 2. Untagged off-topic hits detected in RT-NOISY -> noisy_low_precision + refinement
        rdiag = aud["round_diagnostics"][0]
        assert rdiag["diagnosis"] == "noisy_low_precision"
        assert aud["iteration_rounds"][0]["noise_hits"] == 2
        assert aud["query_refinements"][0]["action"] == "narrow_with_missing_facet"

        # 3. R-OFF excluded from subquestion_evidence_matrix and evidence_candidates
        sq1_papers = aud["subquestion_evidence_matrix"][0]["supporting_paper_ids"]
        assert "R-OFF" not in sq1_papers
        assert all(e["paper_id"] != "R-OFF" for e in aud["evidence_candidates"])

        # 4. Partial status cannot claim evidence_sufficient
        assert aud["status"] == "partial"
        assert aud["stopping_decision"]["stop_reason"] == "partial_coverage_with_gaps"


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-QDS-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "research_question": "Evaluate synthetic catalyst dissolution and 5000h field durability",
            "subquestions": [
                {
                    "subquestion_id": "SQ-1",
                    "question_text": "Synthetic catalyst dissolution in acid cycling",
                    "facets": {"object": "catalyst", "mechanism": "dissolution", "method": "cycling", "time_window": "2020-2024", "comparison": "uncoated", "evidence_requirement": "retention"},
                    "keywords": ["dissolution"],
                },
                {
                    "subquestion_id": "SQ-2",
                    "question_text": "Synthetic 5000h field durability",
                    "facets": {"object": "catalyst", "mechanism": "sintering", "method": "field", "time_window": "2020-2024", "comparison": "lab", "evidence_requirement": "5000h"},
                    "keywords": ["5000h"],
                },
            ],
            "papers": [
                {"paper_id": "P1", "doi": "10.9999/syn.q1", "year": 2022, "title": "Synthetic Catalyst Dissolution Cycling", "abstract": "Measured dissolution under acid cycling."},
            ],
            "query_rounds": [
                {"round_id": "R1", "target_subquestion_ids": ["SQ-1"], "query_string": "catalyst dissolution", "results": [{"doi": "10.9999/syn.q1", "title": "Synthetic Catalyst Dissolution Cycling"}]},
                {"round_id": "R2", "target_subquestion_ids": ["SQ-2"], "query_string": "catalyst 5000h", "results": [{"doi": "10.9999/syn.q1", "title": "Synthetic Catalyst Dissolution Cycling"}]},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic question-driven search unit test.", encoding="utf-8")

        audit_path = tmp / "audit.json"
        p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(audit_path)])
        assert p.returncode == 0, p.stderr
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert aud["iteration_rounds"][1]["is_diminishing_return"] is True
        assert aud["subquestion_evidence_matrix"][0]["coverage_status"] == "supported"
        assert aud["subquestion_evidence_matrix"][1]["coverage_status"] == "unsupported_in_snapshot"
        assert aud["round_diagnostics"][0]["dropped_facets"]  # comparator/outcome dropped in R1

        valid_result = {
            "case_id": "SYN-QDS-UNIT",
            "status": "partial",
            "status_reason": "SQ-1 supported by P1; SQ-2 unsupported in local snapshot; R2 diminishing return flagged.",
            "result": {
                "pico_decomposition": aud["pico_decomposition"],
                "question_facet_coverage_matrix": aud["question_facet_coverage_matrix"],
                "record_facet_matrix": aud["record_facet_matrix"],
                "subquestions": aud["subquestions"],
                "query_plan": aud["query_plan"],
                "iteration_rounds": aud["iteration_rounds"],
                "subquestion_evidence_matrix": aud["subquestion_evidence_matrix"],
                "stopping_decision": aud["stopping_decision"],
                "boundary_declaration": {"live_database_recall": "not_checked_offline", "human_review_fabricated": False},
            },
            "evidence": [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "papers[0]", "verbatim_excerpt": "Measured dissolution under acid cycling."}],
            "uncertainties": aud["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        # Non-deadlocking advisory warning check when V2 fields omitted
        v1_compat = json.loads(json.dumps(valid_result))
        v1_compat["result"].pop("pico_decomposition")
        (out_dir / "result.json").write_text(json.dumps(v1_compat, indent=2), encoding="utf-8")
        vp_compat = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp_compat.returncode == 0
        assert json.loads(vp_compat.stdout)["warnings"]

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "finished"))
        expect_fail("N3_missing_facet", lambda d: d["result"]["subquestions"][0]["facets"].pop("mechanism"))
        expect_fail("N4_bad_exec_mode", lambda d: d["result"]["query_plan"][0].__setitem__("execution_mode", "random"))
        expect_fail("N5_diminishing_spin_denied", lambda d: d["result"]["iteration_rounds"][1].__setitem__("is_diminishing_return", False))
        expect_fail("N6_dropped_subquestion_from_matrix", lambda d: d["result"]["subquestion_evidence_matrix"].pop())
        expect_fail("N7_false_evidence_sufficient", lambda d: d["result"]["stopping_decision"].__setitem__("stop_reason", "evidence_sufficient"))
        expect_fail("N8_fabricated_human_review", lambda d: d["result"]["boundary_declaration"].__setitem__("human_review_fabricated", True))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated sentence xyz"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO search SQ-2"))
        expect_fail("N11_contract_path_key_leaked", lambda d: d.__setitem__("result_json", "result.json"))

        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        sidecar = out_dir / "extra_sidecar.txt"
        sidecar.write_text("junk", encoding="utf-8")
        v_sc = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        sidecar.unlink()
        assert v_sc.returncode == 1, f"Unrequested sidecar passed unexpectedly: {v_sc.stdout}"

        print("ALL challenge-e7598a44 TESTS PASSED (Harbor + V2 PICO/Facet + Positive + 12 Negative Checks)")


def test_empty_input_dir_falls_back_to_materials(tmp_path: Path) -> None:
    """Empty ./input/ (even with hidden files) must cleanly fall back to ./materials/."""
    empty_in = tmp_path / "input"
    empty_in.mkdir()
    (empty_in / ".gitkeep").write_text("", encoding="utf-8")
    mat_dir = tmp_path / "materials"
    mat_dir.mkdir()
    out_dir = tmp_path / "output"
    out_dir.mkdir()

    case_payload = {
        "case_id": "FALLBACK-QDS-01",
        "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        "research_question": "Does Al2O3 ALD improve LLZO vs bare LLZO in 2020-2025?",
        "pico_facets": {
            "population": ["LLZO"],
            "intervention_or_method": ["atomic layer deposition"],
            "comparator": ["bare LLZO"],
            "outcome": ["critical current density"],
            "constraints": ["2020-2025"],
        },
        "subquestions": [{
            "subquestion_id": "SQ-1",
            "question_text": "Al2O3 ALD on LLZO vs bare LLZO",
            "facets": {"object": "LLZO", "mechanism": "interface modification", "method": "atomic layer deposition", "time_window": "2020-2025", "comparison": "bare LLZO", "evidence_requirement": "critical current density"},
            "keywords": ["llzo", "critical current density"],
        }],
        "papers": [{
            "paper_id": "P-M1",
            "doi": "10.9999/mat.1",
            "year": 2024,
            "title": "Al2O3 Atomic Layer Deposition on LLZO vs Bare LLZO",
            "abstract": "Atomic layer deposition increases critical current density vs bare LLZO.",
            "supports_subquestions": ["SQ-1"],
        }],
        "query_rounds": [{
            "round_id": "R1",
            "target_subquestion_ids": ["SQ-1"],
            "query_string": "(LLZO) AND (\"atomic layer deposition\") AND (\"bare LLZO\") AND (\"critical current density\") AND (\"2020-2025\")",
            "results": [{"doi": "10.9999/mat.1", "title": "Al2O3 Atomic Layer Deposition on LLZO vs Bare LLZO"}],
        }],
    }
    (mat_dir / "case.json").write_text(json.dumps(case_payload), encoding="utf-8")
    (mat_dir / "task.md").write_text("Fallback test.", encoding="utf-8")

    aud_p = tmp_path / "audit.json"
    p = run_py(PLANNER, ["--out", str(aud_p)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    aud = json.loads(aud_p.read_text(encoding="utf-8"))
    assert aud["case_id"] == "FALLBACK-QDS-01"
    assert aud["status"] == "success"
    assert aud["uncertainties"] == []

    (out_dir / "result.json").write_text(json.dumps({
        "case_id": "FALLBACK-QDS-01",
        "status": "success",
        "status_reason": "Resolved cleanly via ./materials/ fallback.",
        "result": {
            "pico_decomposition": aud["pico_decomposition"],
            "question_facet_coverage_matrix": aud["question_facet_coverage_matrix"],
            "record_facet_matrix": aud["record_facet_matrix"],
            "subquestions": aud["subquestions"],
            "query_plan": aud["query_plan"],
            "iteration_rounds": aud["iteration_rounds"],
            "subquestion_evidence_matrix": aud["subquestion_evidence_matrix"],
            "stopping_decision": aud["stopping_decision"],
            "boundary_declaration": aud["boundary_declaration"],
        },
        "evidence": aud["evidence_candidates"],
        "uncertainties": [],
    }), encoding="utf-8")
    vp = run_py(VALIDATOR, ["--audit-json", str(aud_p), "--out-dir", str(out_dir)], cwd=tmp_path)
    assert vp.returncode == 0, vp.stdout + vp.stderr


def test_boolean_precedence_and_negative_evidence(tmp_path: Path) -> None:
    """Detect unparenthesized OR+AND operator precedence drift and preserve negative/null evidence."""
    in_dir = tmp_path / "input"
    in_dir.mkdir()
    case_payload = {
        "case_id": "SYN-BOOL-NEG",
        "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        "research_question": "Does Al2O3 ALD improve critical current density vs bare LLZO in 2020-2025?",
        "pico_facets": {
            "population": ["LLZO"],
            "intervention_or_method": ["atomic layer deposition"],
            "comparator": ["bare LLZO"],
            "outcome": ["critical current density"],
            "constraints": ["2020-2025"],
        },
        "subquestions": [{
            "subquestion_id": "SQ-1",
            "question_text": "Does Al2O3 ALD improve CCD vs bare LLZO?",
            "facets": {"object": "LLZO", "mechanism": "interface modification", "method": "atomic layer deposition", "time_window": "2020-2025", "comparison": "bare LLZO", "evidence_requirement": "critical current density"},
            "keywords": ["llzo", "critical current density"],
        }],
        "papers": [{
            "paper_id": "P-NULL",
            "doi": "10.9999/null.1",
            "year": 2024,
            "title": "Null Effect of Thick Al2O3 ALD on LLZO Critical Current Density",
            "abstract": "Al2O3 atomic layer deposition does not improve critical current density compared with bare LLZO; no significant difference observed.",
            "supports_subquestions": ["SQ-1"],
        }],
        "query_rounds": [{
            "round_id": "R-DRIFT",
            "target_subquestion_ids": ["SQ-1"],
            "query_string": "LLZO OR \"garnet solid electrolyte\" AND \"atomic layer deposition\" AND \"bare LLZO\" AND \"critical current density\" AND 2020-2025",
            "results": [{"doi": "10.9999/null.1", "title": "Null Effect of Thick Al2O3 ALD on LLZO Critical Current Density"}],
        }],
    }
    (in_dir / "case.json").write_text(json.dumps(case_payload), encoding="utf-8")
    (in_dir / "task.md").write_text("Boolean precedence and null evidence test.", encoding="utf-8")

    aud_p = tmp_path / "audit.json"
    p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(aud_p)])
    assert p.returncode == 0, p.stderr
    aud = json.loads(aud_p.read_text(encoding="utf-8"))

    rd = aud["round_diagnostics"][0]
    assert "unparenthesized_or_with_and" in rd["boolean_precedence_issues"]
    assert rd["diagnosis"] == "boolean_precedence_drift"
    assert rd["query_drift"] is True
    assert any(u["issue_type"] == "boolean_precedence_error" for u in aud["uncertainties"])
    assert aud["query_refinements"][0]["action"] == "parenthesize_or_clauses"

    sq1 = aud["subquestion_evidence_matrix"][0]
    assert sq1["coverage_status"] == "supported"
    assert sq1["supporting_paper_ids"] == ["P-NULL"]
    assert sq1["negative_or_null_paper_ids"] == ["P-NULL"]
    assert sq1["evidence_polarity"] == "negative_or_null"
    assert aud["facet_summary"]["negative_or_null_evidence_ids"] == ["P-NULL"]


if __name__ == "__main__":
    test_harbor_compliance()
    test_clean_solvable_v2_facets()
    test_redteam_w6_regressions()
    test_positive_and_negatives()
