#!/usr/bin/env python3
"""
Unit, >=9 negative integrity, and Harbor compliance tests for challenge-da62e8d4.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_repro_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECTOR = SKILL_DIR / "scripts" / "inspect_repro_workspace.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_repro_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "discrepancy-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-da62e8d4")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "cand_a.py").write_text('import json\nprint(json.dumps({"rmse": 0.051}))\n', encoding="utf-8")
        (in_dir / "cand_b.py").write_text('import json\nprint(json.dumps({"rmse": 0.095}))\n', encoding="utf-8")
        case_payload = {
            "case_id": "SYN-REPRO-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "missing_artifacts": ["author_original_dataset"],
            "target_metrics": {"rmse": 0.05},
            "tolerances": {"rmse": {"abs_tol": 0.005}},
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Verify two synthetic candidate numerical solvers.", encoding="utf-8")

        audit_path = work_dir / "repro_audit.json"
        ip = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--exec-candidates", "--work-dir", str(work_dir), "--out", str(audit_path)])
        assert ip.returncode == 0, ip.stderr
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert len(aud["execution_records"]) == 2
        assert aud["execution_records"][0]["parsed_json"]["rmse"] == 0.051

        valid_res = {
            "case_id": "SYN-REPRO-UNIT",
            "status": "partial",
            "status_reason": "cand_a within tolerance; cand_b failed tolerance; author_original_dataset missing.",
            "result": {
                "repro_verdict": "partially_reproducible",
                "environment_snapshot": aud["environment_snapshot"],
                "missing_artifacts": [{"artifact_id": "author_original_dataset", "impact": "Synthetic input only"}],
                "parameter_table": [
                    {"name": "alpha", "paper_value": 0.01, "code_value": 0.1, "effective_value": 0.01, "provenance": "explicit_in_paper", "source_locator": "case.json#target_metrics"}
                ],
                "execution_records": aud["execution_records"],
                "metric_comparisons": [
                    {"metric_name": "rmse", "candidate_id": "cand_a", "target_value": 0.05, "observed_value": 0.051, "abs_diff": 0.001, "abs_tol": 0.005, "within_tolerance": True},
                    {"metric_name": "rmse", "candidate_id": "cand_b", "target_value": 0.05, "observed_value": 0.095, "abs_diff": 0.045, "abs_tol": 0.005, "within_tolerance": False},
                ],
                "discrepancy_attributions": [
                    {"candidate_id": "cand_b", "discrepancy_code": "hyperparameter_mismatch_or_default", "evidence_detail": "Default alpha=0.1 shifted rmse by 0.045."}
                ],
            },
            "evidence": [
                {"element_id": "E1", "source_document_id": "case.json", "locator": "missing_artifacts[0]", "verbatim_excerpt": "author_original_dataset"}
            ],
            "uncertainties": [{"issue_type": "missing_original_artifact", "description": "author_original_dataset not provided."}],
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

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_full_pmlb_overclaim", lambda d: d.__setitem__("status_reason", "Full PMLB reproduction completed."))
        expect_fail("N3_dropped_missing_artifact", lambda d: d["result"].__setitem__("missing_artifacts", []))
        expect_fail("N4_bad_param_provenance", lambda d: d["result"]["parameter_table"][0].__setitem__("provenance", "guessed"))
        expect_fail("N5_false_within_tolerance", lambda d: d["result"]["metric_comparisons"][1].__setitem__("within_tolerance", True))
        expect_fail("N6_abs_diff_math_wrong", lambda d: d["result"]["metric_comparisons"][0].__setitem__("abs_diff", 0.999))
        expect_fail("N7_missing_discrepancy_attr", lambda d: d["result"].__setitem__("discrepancy_attributions", []))
        expect_fail("N8_reproducible_verdict_on_fail", lambda d: d["result"].__setitem__("repro_verdict", "reproducible"))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented log line xyz"))


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    print("ALL_TESTS_PASSED")
