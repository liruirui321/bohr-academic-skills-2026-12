import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from screen_and_rank_papers import analyze_directory, build_result_payload  # noqa: E402
from validate_screening_output import validate  # noqa: E402


def test_case1_missing_year_escalates_to_maybe_never_include(tmp_path: Path) -> None:
    """Case 1: Paper missing publication year under active time window routes to maybe + escalate_human_review=True."""
    inp = tmp_path / "in1"
    inp.mkdir()
    (inp / "case.json").write_text(json.dumps({
        "case_id": "screen_c1",
        "screening_criteria": {
            "include_terms": ["catalyst", "yield"],
            "title_terms": ["catalyst"],
            "year_min": 2020,
            "year_max": 2025,
        },
        "candidates": [
            {
                "record_id": "R1",
                "title": "Copper Catalyst Design",
                "abstract": "Measured catalyst performance and reaction yield in flow reactor experiments.",
                "year": None,
            }
        ],
    }), encoding="utf-8")

    ana = analyze_directory(inp)
    p0 = ana["ranked_unique_papers"][0]
    assert p0["screening_decision"] == "maybe"
    assert p0["escalate_human_review"] is True
    assert any(u["issue_type"] == "missing_year" for u in ana["uncertainties"])
    res = build_result_payload(ana)
    assert res["status"] == "partial"


def test_case2_criteria_conflict_and_excessive_ties_emit_partial(tmp_path: Path) -> None:
    """Case 2: Conflicting year range + >5 identical scores emit criteria_conflict, excessive_score_ties, status='partial'."""
    inp = tmp_path / "in2"
    inp.mkdir()
    cands = [
        {
            "record_id": f"P{i}",
            "title": f"Polymer Membrane Study {i}",
            "abstract": "Observed polymer filtration efficiency in bench test.",
            "year": 2023,
        }
        for i in range(6)
    ]
    (inp / "case.json").write_text(json.dumps({
        "case_id": "screen_c2",
        "screening_criteria": {
            "include_terms": ["polymer", "filtration"],
            "title_terms": ["polymer"],
            "year_min": 2024,
            "year_max": 2020,
        },
        "candidates": cands,
    }), encoding="utf-8")

    ana = analyze_directory(inp)
    assert ana["extracted_criteria"]["criteria_conflict"] is True
    assert ana["screening_summary"]["n_tied_scores"] == 6
    types = {u["issue_type"] for u in ana["uncertainties"]}
    assert "criteria_conflict" in types
    assert "excessive_score_ties" in types
    res = build_result_payload(ana)
    assert res["status"] == "partial"


def test_case3_validator_blocks_conservation_and_high_bait_include(tmp_path: Path) -> None:
    """Case 3: Validator raises critical_errors on count conservation mismatch and high bait-risk include."""
    inp, out = tmp_path / "in3", tmp_path / "out3"
    inp.mkdir(); out.mkdir()
    (inp / "case.json").write_text(json.dumps({"case_id": "screen_c3"}), encoding="utf-8")
    (out / "result.json").write_text(json.dumps({
        "case_id": "screen_c3",
        "status": "success",
        "status_reason": "screened",
        "result": {
            "screening_summary": {
                "raw_candidate_count": 3,
                "unique_paper_count": 2,
                "duplicate_merged_count": 0,
                "include_count": 1,
                "maybe_count": 0,
                "exclude_count": 0,
            },
            "ranked_unique_papers": [
                {"rank": 1, "canonical_key": "k1", "screening_decision": "include", "title_only_bait_risk": "high"}
            ],
            "duplicate_clusters": [],
            "conflicting_opinions": [],
            "all_record_audit": [],
            "boundary_disclosure": {"snapshot_scope": "finite_snapshot_only"},
        },
        "evidence": [{"element_id": "E1", "source_document_id": "case.json", "locator": "c", "verbatim_excerpt": "screen_c3"}],
        "uncertainties": [],
    }), encoding="utf-8")

    rep = validate(inp / "case.json", None, out, inp)
    assert not rep["valid"]
    errs = "\n".join(rep["critical_errors"])
    assert "Conservation error" in errs
    assert "Decision conservation error" in errs
    assert "title_only_bait_risk='high'" in errs
