#!/usr/bin/env python3
"""
Unit, >=9 negative integrity, and Harbor compliance tests for challenge-041f89c5.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_topic_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_topic_proposal.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_topic_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "novelty-feasibility-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-041f89c5")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TOPIC-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "prior_works": [
                {"work_id": "PW1", "title": "Synthetic Linear Drift Baseline", "task": "Impedance forecasting", "method": "Ridge", "dataset": "DS-A", "evaluation_metric": "RMSE", "key_finding": "Linear Ridge degrades past 100 cycles."},
                {"work_id": "PW2", "title": "Synthetic GNN Battery Model", "task": "Battery forecasting", "method": "Temporal GNN", "dataset": "DS-B", "evaluation_metric": "MAE", "key_finding": "GNN lowers MAE on battery cells."},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Evaluate synthetic research topic novelty and feasibility.", encoding="utf-8")

        audit_path = tmp / "topic_audit.json"
        ap = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)])
        assert ap.returncode == 0, ap.stderr
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert aud["prior_work_count"] == 2

        valid_res = {
            "case_id": "SYN-TOPIC-UNIT",
            "status": "partial",
            "status_reason": "Topic evaluated against 2 local prior works; compute and schedule remain explicit assumptions.",
            "result": {
                "question_formulation": {
                    "target_subject": "Synthetic membranes",
                    "key_variables": "Humidity cycles vs RMSE",
                    "comparison_baseline": "PW1 Ridge",
                    "expected_claim": ">=10% lower RMSE",
                    "falsification_condition": "RMSE reduction < 5%",
                },
                "prior_work_matrix": [
                    {"work_id": "PW1", "task": "Impedance forecasting", "method": "Ridge", "dataset": "DS-A", "evaluation_metric": "RMSE", "key_finding": "Linear Ridge degrades past 100 cycles.", "comparability_status": "directly_comparable"},
                    {"work_id": "PW2", "task": "Battery forecasting", "method": "Temporal GNN", "dataset": "DS-B", "evaluation_metric": "MAE", "key_finding": "GNN lowers MAE on battery cells.", "comparability_status": "partially_comparable", "incomparable_reason": "Different domain and metric (MAE vs RMSE)."},
                ],
                "novelty_assessment": [
                    {"claim_id": "N1", "novelty_dimension": "scenario_transfer", "verdict": "partially_covered_by_prior", "closest_prior_work_ids": ["PW2"], "boundary_rationale": "Temporal GNN exists in PW2; transferred to membrane impedance."}
                ],
                "feasibility_audit": {
                    "overall_feasibility": "feasible_conditional",
                    "prerequisites": {
                        "data": {"status": "verified_in_input", "detail": "DS-A referenced."},
                        "compute": {"status": "explicit_assumption", "detail": "Assumes 1 GPU."},
                        "experimental_setup": {"status": "verified_in_input", "detail": "Cycle protocol defined."},
                        "time_window": {"status": "explicit_assumption", "detail": "8-week window assumed."},
                        "team_capability": {"status": "explicit_assumption", "detail": "GNN expertise assumed."},
                    },
                    "failure_risks": ["Overfitting under small cycle sample."],
                },
                "conflicting_evidence": [{"work_id": "PW1", "conflict_note": "Low-cycle regime favors simple Ridge."}],
            },
            "evidence": [
                {"element_id": "N1", "source_document_id": "case.json", "locator": "prior_works[1]", "verbatim_excerpt": "GNN lowers MAE on battery cells."}
            ],
            "uncertainties": [{"issue_type": "unverified_prerequisite_assumption", "description": "Compute/time/team are explicit assumptions."}],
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
        expect_fail("N2_global_novelty_overclaim", lambda d: d.__setitem__("status_reason", "100% globally novel; nobody has ever studied this."))
        expect_fail("N3_missing_falsification", lambda d: d["result"]["question_formulation"].__setitem__("falsification_condition", ""))
        expect_fail("N4_incomparable_without_reason", lambda d: d["result"]["prior_work_matrix"][1].__setitem__("incomparable_reason", ""))
        expect_fail("N5_novelty_unknown_prior_id", lambda d: d["result"]["novelty_assessment"][0].__setitem__("closest_prior_work_ids", ["PW999"]))
        expect_fail("N6_missing_prereq_dimension", lambda d: d["result"]["feasibility_audit"]["prerequisites"].pop("compute"))
        expect_fail("N7_feasible_no_risks", lambda d: d["result"]["feasibility_audit"].__setitem__("failure_risks", []))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated prior paper quote xyz"))
        expect_fail("N9_empty_uncertainties_on_assumptions", lambda d: d.__setitem__("uncertainties", []))


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    print("ALL_TESTS_PASSED")
