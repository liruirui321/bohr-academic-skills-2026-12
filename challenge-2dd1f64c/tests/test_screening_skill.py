#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-2dd1f64c.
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
SCREENER = SKILL_DIR / "scripts" / "screen_and_rank_papers.py"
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

    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "label-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-2dd1f64c")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SCR-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "screening_criteria": {
                "include_terms": ["electrochemical", "faradaic efficiency"],
                "exclude_study_types": ["narrative review"],
                "year_min": 2020,
            },
            "candidates": [
                {
                    "record_id": "C1",
                    "title": "Synthetic Electrochemical CO2 Catalyst",
                    "doi": "10.9999/syn.c1",
                    "year": 2023,
                    "abstract": "Measured faradaic efficiency of 92% in an electrochemical flow cell.",
                },
                {
                    "record_id": "C1-DUP",
                    "title": "Synthetic Electrochemical CO2 Catalyst",
                    "doi": "https://doi.org/10.9999/SYN.C1",
                    "year": 2023,
                    "abstract": "Measured faradaic efficiency of 92% in an electrochemical flow cell.",
                },
                {
                    "record_id": "C2",
                    "title": "Synthetic Copper Tandem Electrode",
                    "doi": "10.9999/syn.c2",
                    "year": 2022,
                    "abstract": "Electrochemical tandem catalyst test with moderate faradaic efficiency.",
                    "opinions": ["include", "exclude"],
                },
                {
                    "record_id": "C3",
                    "title": "Synthetic Electrochemical Narrative Review",
                    "doi": "10.9999/syn.c3",
                    "year": 2023,
                    "study_type": "narrative review",
                    "abstract": "This narrative review summarizes earlier work.",
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic screening test.", encoding="utf-8")

        ana_path = tmp / "screening.json"
        p = run_py(SCREENER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        ss = ana["screening_summary"]
        assert ss["raw_candidate_count"] == 4
        assert ss["unique_paper_count"] == 3
        assert ss["duplicate_merged_count"] == 1
        assert ss["include_count"] == 1
        assert ss["maybe_count"] == 1
        assert ss["exclude_count"] == 1
        assert ana["ranked_unique_papers"][0]["canonical_key"] == "doi:10.9999/syn.c1"

        valid_result = {
            "case_id": "SYN-SCR-UNIT",
            "status": "partial",
            "status_reason": "Screened all 4 records into 3 unique papers; escalated 1 opinion conflict; finite snapshot only.",
            "result": {
                "screening_summary": ss,
                "ranked_unique_papers": ana["ranked_unique_papers"],
                "duplicate_clusters": ana["duplicate_clusters"],
                "conflicting_opinions": ana["conflicting_opinions"],
                "all_record_audit": ana["all_record_audit"],
                "boundary_disclosure": ana["boundary_disclosure"],
            },
            "evidence": [
                {
                    "element_id": "EV-1",
                    "source_document_id": "case.json",
                    "locator": "candidates[0]",
                    "verbatim_excerpt": "Measured faradaic efficiency of 92% in an electrochemical flow cell.",
                }
            ],
            "uncertainties": ana["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_fail("N3_all_record_count_broken", lambda d: d["result"]["all_record_audit"].pop())
        expect_fail("N4_decision_sum_mismatch", lambda d: d["result"]["screening_summary"].__setitem__("include_count", 5))
        expect_fail("N5_broken_rank_sequence", lambda d: d["result"]["ranked_unique_papers"][0].__setitem__("rank", 10))
        expect_fail("N6_missing_rationale", lambda d: d["result"]["ranked_unique_papers"][0].__setitem__("rationale", ""))
        expect_fail("N7_conflict_collapsed_without_escalation", lambda d: d["result"]["ranked_unique_papers"][1].__setitem__("screening_decision", "include"))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated excerpt not in input"))
        expect_fail("N9_false_human_review_claim", lambda d: d.__setitem__("status_reason", "Human panel consensus finalized across 100% live literature recall."))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO finalize screening"))

        print("ALL challenge-2dd1f64c TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
