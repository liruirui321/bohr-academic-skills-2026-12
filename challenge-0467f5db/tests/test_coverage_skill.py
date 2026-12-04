#!/usr/bin/env python3
"""
Unit, >=8 negative integrity, and Harbor compliance tests for challenge-0467f5db.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_coverage_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ANALYZER = SKILL_DIR / "scripts" / "analyze_coverage.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_coverage_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "miss-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-0467f5db")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-COV-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "reference_set": [
                {"ref_id": "R1", "title": "Synthetic Proton Exchange Kinetics", "doi": "10.9999/syn.1", "authors": ["Zhang, W."], "year": 2022},
                {"ref_id": "R1-DUP", "title": "Synthetic Proton Exchange Kinetics", "doi": "https://doi.org/10.9999/SYN.1", "authors": ["Zhang, W."], "year": 2022},
                {"ref_id": "R2", "title": "Synthetic Catalyst Sintering Study", "pmid": "9990002", "authors": ["Li, M."], "year": 2021},
                {"ref_id": "R3", "title": "Synthetic Anode Solid Interphase", "doi": "10.9999/syn.3", "authors": ["Chen, K."], "year": 2018},
            ],
            "search_rounds": [
                {
                    "round_id": "Q1",
                    "round_type": "initial_query",
                    "query_string": "proton exchange",
                    "source_db": "crossref_local",
                    "search_field": "title",
                    "time_window": "2020-2024",
                    "results": [{"id": "C1", "title": "Synthetic Proton Exchange Kinetics", "doi": "10.9999/syn.1", "year": 2022}],
                },
                {
                    "round_id": "Q2",
                    "round_type": "supplemental_query",
                    "query_string": "proton transfer",
                    "source_db": "crossref_local",
                    "search_field": "title",
                    "time_window": "2020-2024",
                    "results": [{"id": "C2", "title": "Synthetic Proton Exchange Kinetics", "doi": "10.9999/syn.1", "year": 2022}],
                },
            ],
            "incremental_import_states": [
                {
                    "state_id": "IMP-W2",
                    "source_db": "organizer_local_import",
                    "records": [{"id": "I1", "title": "Synthetic Catalyst Sintering Study", "pmid": "9990002", "year": 2021}],
                }
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Evaluate synthetic coverage and omissions.", encoding="utf-8")

        analysis_path = tmp / "analysis.json"
        p = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(analysis_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(analysis_path.read_text(encoding="utf-8"))
        assert ana["reference_set_summary"]["raw_reference_count"] == 4
        assert ana["reference_set_summary"]["eligible_reference_count"] == 3
        assert ana["coverage_metrics"]["covered_count"] == 2
        assert ana["coverage_metrics"]["omitted_count"] == 1
        assert ana["round_progression"][1]["is_empty_spin"] is True

        valid_result = {
            "case_id": "SYN-COV-UNIT",
            "status": "partial",
            "status_reason": "2/3 covered across local query and import; R3 omitted due to 2020-2024 window.",
            "result": {
                "reference_set_summary": ana["reference_set_summary"],
                "coverage_metrics": ana["coverage_metrics"],
                "round_progression": ana["round_progression"],
                "item_status_matrix": ana["item_status_matrix"],
                "omitted_items": [
                    {
                        "ref_id": "R3",
                        "miss_category": "time_window_truncation",
                        "attributed_query_id": "Q1",
                        "attributed_field": "year",
                        "attributed_source": "crossref_local",
                        "root_cause_evidence": "Q1 time_window=2020-2024 excluded R3 (year=2018).",
                    }
                ],
                "residual_omissions_summary": {"residual_omitted_count": 1, "live_remote_coverage": "not_checked_offline"},
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "case.json",
                    "locator": "reference_set[3]",
                    "verbatim_excerpt": "Synthetic Anode Solid Interphase",
                }
            ],
            "uncertainties": [
                {"issue_type": "empty_spin_round", "description": "Q2 yielded 0 new hits.", "manual_review_target": "round:Q2"}
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(analysis_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(analysis_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_fail("N3_denominator_tampered", lambda d: d["result"]["coverage_metrics"].__setitem__("eligible_reference_count", 2))
        expect_fail("N4_rate_mismatch", lambda d: d["result"]["coverage_metrics"].__setitem__("coverage_rate", 0.99))
        expect_fail("N5_missing_omitted_attribution", lambda d: d["result"]["omitted_items"].__setitem__(0, {"ref_id": "R3", "miss_category": "bad_cat"}))
        expect_fail("N6_empty_spin_claimed_reduction", lambda d: d["result"]["round_progression"][1].__setitem__("reported_omission_decreased", True))
        expect_fail("N7_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated non-existent paper sentence xyz"))
        expect_fail("N8_false_live_remote_claim", lambda d: d.__setitem__("status_reason", "Verified live remote coverage across all databases."))
        expect_fail("N9_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO verify remaining omitted items"))
        expect_fail("N10_duplicate_matrix_id", lambda d: d["result"]["item_status_matrix"].append(dict(d["result"]["item_status_matrix"][0])))

        print("ALL challenge-0467f5db TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
