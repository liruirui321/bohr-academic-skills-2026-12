#!/usr/bin/env python3
"""
Positive, auto-hedge, fatal-vs-warning negative checks, and Harbor compliance tests
for challenge-b810ef56 V2 (Writing 05).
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
    lines = sm.splitlines()
    assert 100 <= len(lines) <= 200, f"SKILL.md lines={len(lines)} outside 100..200"
    assert "/app/output/result.json" in sm
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-b810ef56"]


def test_positive_autohedge_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(
            json.dumps({
                "case_id": "SYN-W05-V2",
                "output_contract": {
                    "case_id": "preserve",
                    "deliverable": "calibrated prose",
                    "preserved_facts": "numbers and DOIs",
                    "evidence_map": "claim->source",
                    "change_log": "edits",
                },
            }),
            encoding="utf-8",
        )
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

        # 1. Auto-discovery from cwd
        corpus_path = work_dir / "corpus.json"
        assert run_py(EXTRACTOR, ["--out", str(corpus_path)], cwd=tmp).returncode == 0
        corpus_data = json.loads(corpus_path.read_text(encoding="utf-8"))
        assert corpus_data["stats"]["source_count"] == 2
        assert corpus_data["sources"][0]["recommended_strength_grade"] in ("Low", "Moderate")

        # 2. Build without --bundle (auto-extract + auto-hedge calibration)
        draft_path = work_dir / "draft.md"
        draft_path.write_text(
            "Biomarker X definitively proves causation for a 68.0% response rate (n = 42; 10.1000/syn.a).\n"
            "However, an abstract-only trial (n = 110; 10.1000/syn.b) found no statistically significant difference (P = 0.31).",
            encoding="utf-8",
        )
        assert run_py(BUILDER, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--draft", str(draft_path), "--out-dir", str(out_dir)]).returncode == 0
        res_data = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "definitively proves causation" not in res_data["deliverable"]["text"].lower()
        assert len(res_data["epistemic_calibration_log"]) >= 1
        assert len(res_data["claim_list"]) == 2
        assert len(res_data["evidence_table"]) == 2

        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr
        assert json.loads(pos.stdout)["errors"] == []

        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(res_data))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Fatal test '{name}' passed unexpectedly: {v.stdout}"

        expect_fatal("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fatal("F2_placeholder_tbd", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTBD verify later."))
        expect_fatal("F3_empty_deliverable", lambda d: (d["deliverable"].__setitem__("text", ""), d.__setitem__("result", {})))

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(res_data))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Warning check '{name}' deadlocked: {v.stdout}"
            assert len(json.loads(v.stdout)["warnings"]) > 0, f"Warning check '{name}' produced no warning"

        expect_warning("W1_fabricated_quote", lambda d: d["evidence_table"][0].__setitem__("verbatim_excerpt", "This quote never appeared in paper A."))
        expect_warning("W2_fabricated_doi", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + " See 10.9999/fake.2026."))
        expect_warning("W3_epistemic_overclaim", lambda d: d["claim_list"][0].__setitem__("claim_text", "Biomarker X definitively proves causation in all patients."))
        expect_warning("W4_false_success_abstract_only", lambda d: (d.__setitem__("status", {"code": "success", "reason": "ok"}), d.__setitem__("uncertainties", [])))

        print("ALL challenge-b810ef56 V2 TESTS PASSED")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_autohedge_and_negatives()
