#!/usr/bin/env python3
"""
Positive, >=8 negative integrity, and Harbor compliance tests for challenge-caca73b2 (Writing 10).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing10.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_data_and_figures.py"
BUILDER = SKILL_DIR / "scripts" / "build_rd_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_results_discussion.py"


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
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-caca73b2"]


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
        case_json.write_text(json.dumps({"case_id": "SYN-W10-CASE", "output_contract": {"deliverable": {"type": "object", "required": True}}}), encoding="utf-8")
        (in_dir / "task.md").write_text("Write Results and Discussion from table1.csv and notes.md.", encoding="utf-8")
        (in_dir / "materials" / "table1.csv").write_text("group,value\nhigh,14.0\nhigh,16.0\nlow,10.0\nlow,10.4\n", encoding="utf-8")
        (in_dir / "materials" / "notes.md").write_text(
            "Retrospective observational study (n = 48; 24 per group). Fig. 1A bars show mean ± SD.\n"
            "High-dose increased to 15.0 mg/L (P = 0.008), whereas low-dose showed no significant difference (P = 0.21).\n"
            "Prior study DOI: 10.1000/syn.rd.\n",
            encoding="utf-8",
        )

        ext_path = work_dir / "extracted.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_path)]).returncode == 0
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        assert ext["csv_summaries"][0]["numeric_columns"][0]["mean"] == 12.6

        res_md = work_dir / "results.md"
        res_md.write_text(
            "In the high-dose group (n = 24), mean concentration reached 15.0 mg/L (P = 0.008; Fig. 1A, mean ± SD). "
            "However, the low-dose group (n = 24) showed no significant difference (P = 0.21).",
            encoding="utf-8",
        )
        disc_md = work_dir / "discussion.md"
        disc_md.write_text(
            "The high-dose elevation aligns with prior reports (10.1000/syn.rd), whereas the null low-dose response may reflect a threshold effect. "
            "Limitations include the retrospective observational single-center design (n = 48).",
            encoding="utf-8",
        )
        meta = work_dir / "meta.json"
        meta.write_text(
            json.dumps(
                {
                    "evidence_map": [{"claim_id": "RD-01", "material_id": "materials/notes.md", "locator": "Fig. 1A", "support_status": "verified"}],
                    "change_log": [{"location": "Results", "action": "kept_null_result", "reason": "Preserved P = 0.21 null subgroup"}],
                }
            ),
            encoding="utf-8",
        )

        assert run_py(BUILDER, ["--case-json", str(case_json), "--extracted", str(ext_path), "--results-md", str(res_md), "--discussion-md", str(disc_md), "--meta", str(meta), "--out-dir", str(out_dir)]).returncode == 0
        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr

        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative test '{name}' unexpectedly passed: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail("N2_results_discussion_bleed", lambda d: d.__setitem__("results_section", d["results_section"] + " This is consistent with previous studies and we speculate that pathways activate."))
        expect_fail("N3_invented_stat_number", lambda d: d.__setitem__("results_section", d["results_section"] + " Efficacy was 93.7% (P = 0.0002)."))
        expect_fail("N4_hidden_null_finding", lambda d: d.__setitem__("results_section", "In the high-dose group (n = 24), mean concentration reached 15.0 mg/L (P = 0.008; Fig. 1A)."))
        expect_fail("N5_nonsig_flipped_positive", lambda d: d.__setitem__("results_section", "High-dose reached 15.0 mg/L (P = 0.008). Low-dose significantly increased concentration (P = 0.21)."))
        expect_fail("N6_causal_overclaim", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " This definitively proves causation."))
        expect_fail("N7_missing_limitations", lambda d: d.__setitem__("discussion_section", "The high-dose elevation aligns with prior reports (10.1000/syn.rd)."))
        expect_fail("N8_fabricated_doi", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " See 10.9999/fake.doi."))
        expect_fail("N9_placeholder_todo", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + "\nTODO add refs."))

        print("ALL challenge-caca73b2 TESTS PASSED (Harbor + Positive + 9 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
