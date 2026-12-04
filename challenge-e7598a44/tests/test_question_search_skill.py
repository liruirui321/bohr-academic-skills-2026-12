#!/usr/bin/env python3
"""
Unit, 10 negative integrity, and Harbor compliance tests for challenge-e7598a44.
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
    for s in ("config-schema.json", "output-schema.json", "convergence-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-e7598a44")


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
                {"paper_id": "P1", "doi": "10.9999/syn.q1", "title": "Synthetic Catalyst Dissolution Cycling", "abstract": "Measured dissolution under acid cycling."},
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

        valid_result = {
            "case_id": "SYN-QDS-UNIT",
            "status": "partial",
            "status_reason": "SQ-1 supported by P1; SQ-2 unsupported in local snapshot; R2 diminishing return flagged.",
            "result": {
                "subquestions": aud["subquestions"],
                "query_plan": [
                    {"plan_id": "QP-1", "subquestion_id": "SQ-1", "execution_mode": "prerequisite"},
                    {"plan_id": "QP-2", "subquestion_id": "SQ-2", "execution_mode": "parallel"},
                ],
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

        print("ALL challenge-e7598a44 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
