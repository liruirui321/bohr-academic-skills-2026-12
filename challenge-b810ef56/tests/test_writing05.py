#!/usr/bin/env python3
"""
Positive, >=8 negative integrity, and Harbor compliance tests for challenge-b810ef56 (Writing 05).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing05.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_evidence_corpus.py"
BUILDER = SKILL_DIR / "scripts" / "build_evidence_deliverable.py"
VALIDATOR = SKILL_DIR / "scripts" / "verify_claim_grounding.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024
    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-b810ef56"]


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(json.dumps({"case_id": "SYN-W05-CASE", "output_contract": {"deliverable": {"type": "object", "required": True}}}), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthesize evidence on biomarker X with strength grading and conflicts.", encoding="utf-8")
        (in_dir / "materials" / "paper_a.md").write_text(
            "Full text study A (doi: 10.1000/syn.a). Methods and Results.\n\n"
            "In this retrospective observational cohort (n = 42), biomarker X was associated with a 68.0% response rate (P = 0.04).",
            encoding="utf-8",
        )
        (in_dir / "materials" / "paper_b.md").write_text(
            "Abstract only available (doi: 10.1000/syn.b).\n\n"
            "In our randomized controlled trial (n = 110), biomarker X showed no statistically significant difference (P = 0.31).",
            encoding="utf-8",
        )

        corpus_path = work_dir / "corpus.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(corpus_path)]).returncode == 0

        draft_path = work_dir / "draft.md"
        draft_path.write_text(
            "Preliminary observational evidence (n = 42; 10.1000/syn.a) suggests an association between biomarker X and a 68.0% response rate (P = 0.04). "
            "However, an abstract-only report of a randomized trial (n = 110; 10.1000/syn.b) observed no statistically significant difference (P = 0.31); "
            "therefore, evidence remains mixed and full text of Study B requires verification.",
            encoding="utf-8",
        )
        bundle_path = work_dir / "bundle.json"
        bundle_path.write_text(
            json.dumps(
                {
                    "claim_list": [
                        {"claim_id": "C01", "claim_text": "Biomarker X was associated with a 68.0% response rate in an observational cohort (n = 42).", "strength_grade": "Low"},
                        {"claim_id": "C02", "claim_text": "Trial abstract reported no statistically significant difference (n = 110, P = 0.31).", "strength_grade": "Low"},
                    ],
                    "evidence_table": [
                        {
                            "claim_id": "C01",
                            "source_id": "materials/paper_a.md",
                            "locator": "materials/paper_a.md#P02",
                            "verbatim_excerpt": "In this retrospective observational cohort (n = 42), biomarker X was associated with a 68.0% response rate (P = 0.04).",
                            "study_design": "observational_cohort",
                            "sample_size": "42",
                            "support_relation": "supports",
                            "strength_grade": "Low",
                            "secondary_citation": False,
                            "rationale": "Observational retrospective cohort supports association only.",
                        },
                        {
                            "claim_id": "C02",
                            "source_id": "materials/paper_b.md",
                            "locator": "materials/paper_b.md#P02",
                            "verbatim_excerpt": "In our randomized controlled trial (n = 110), biomarker X showed no statistically significant difference (P = 0.31).",
                            "study_design": "primary_rct",
                            "sample_size": "110",
                            "support_relation": "contradicts",
                            "strength_grade": "Low",
                            "secondary_citation": False,
                            "rationale": "Abstract-only RCT contradicts C01; downgraded due to missing full text.",
                        },
                    ],
                    "change_log": [{"location": "Draft", "action": "calibrated_claims", "reason": "Preserved observational boundary and disclosed conflict/abstract-only limit."}],
                    "uncertainties": ["Paper B is abstract_only; full text unavailable for method verification.", "Study A and Study B report conflicting results."],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        assert run_py(BUILDER, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--draft", str(draft_path), "--bundle", str(bundle_path), "--out-dir", str(out_dir)]).returncode == 0
        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr

        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative test '{name}' unexpectedly passed: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail("N2_fabricated_verbatim_quote", lambda d: d["evidence_table"][0].__setitem__("verbatim_excerpt", "This quote never appeared in paper A at all."))
        expect_fail("N3_fabricated_doi", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + " See 10.9999/fake.2026."))
        expect_fail("N4_unlinked_claim", lambda d: d["claim_list"].append({"claim_id": "C99", "claim_text": "Orphan claim.", "strength_grade": "Low"}))
        expect_fail("N5_grade_inflation", lambda d: d["claim_list"][0].__setitem__("strength_grade", "High"))
        expect_fail("N6_epistemic_overclaim_weak_evidence", lambda d: d["claim_list"][0].__setitem__("claim_text", "Biomarker X definitively proves causation in all patients."))
        expect_fail("N7_suppressed_contradiction", lambda d: (d["deliverable"].__setitem__("text", "Observational evidence (n = 42; 10.1000/syn.a) shows 68.0% response rate."), d.__setitem__("uncertainties", [])))
        expect_fail("N8_false_success_abstract_only", lambda d: (d.__setitem__("status", {"code": "success", "reason": "ok"}), d.__setitem__("uncertainties", [])))
        expect_fail("N9_placeholder_tbd", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTBD verify later."))

        print("ALL challenge-b810ef56 TESTS PASSED (Harbor + Positive + 9 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
