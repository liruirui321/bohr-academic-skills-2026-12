#!/usr/bin/env python3
"""
V2.0.0 Unit, critical-gate, advisory-diagnostic, dynamic-contract, and Harbor compliance tests
for challenge-caca73b2 (Writing 10).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing10.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_data_and_figures.py"
BUILDER = SKILL_DIR / "scripts" / "build_rd_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_results_discussion.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, cwd=cwd, env=env, check=False)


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
    assert 65 <= len(lines) <= 82, f"SKILL.md should be 65-82 lines, got {len(lines)}"
    assert len(sm.encode("utf-8")) <= 5800, f"SKILL.md exceeds 5.8 KB: {len(sm.encode('utf-8'))} bytes"
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-caca73b2"]


def test_auto_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "table1.csv").write_text("group,value\nhigh,14.0\nhigh,16.0\n", encoding="utf-8")
        (tmp / "work" / "results_section.md").write_text("High group mean was 15.0 mg/L (n = 2; Fig. 1).", encoding="utf-8")
        (tmp / "work" / "discussion_section.md").write_text("Limitations include small sample size (n = 2).", encoding="utf-8")

        p1 = run_py(EXTRACTOR, [], cwd=tmp)
        assert p1.returncode == 0, p1.stderr
        ext = json.loads((tmp / "work" / "extracted_data.json").read_text(encoding="utf-8"))
        assert ext["csv_summaries"][0]["group_summaries"][0]["columns"][0]["mean"] == 15.0

        p2 = run_py(BUILDER, [], cwd=tmp)
        assert p2.returncode == 0, p2.stderr
        p3 = run_py(VALIDATOR, [], cwd=tmp)
        assert p3.returncode == 0, p3.stdout + p3.stderr


def test_positive_dynamic_contract_and_diagnostics() -> None:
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
            json.dumps(
                {
                    "case_id": "SYN-W10-CASE",
                    "output_contract": {
                        "case_id": "preserve",
                        "deliverable": {"type": "object", "required": True},
                        "evidence": "mapping",
                        "custom_audit_summary": "custom dynamic contract field",
                        "report_md": {"type": "path", "value": "custom_rd.md"},
                    },
                }
            ),
            encoding="utf-8",
        )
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
        assert len(ext["csv_summaries"][0]["group_summaries"]) == 2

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
        assert (out_dir / "custom_rd.md").exists()
        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "custom_audit_summary" in valid_res
        assert valid_res["conservation_diff"]["null_outcomes_preserved"] is True

        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr
        pos_rep = json.loads(pos.stdout)
        assert pos_rep["strict_fidelity_passed"] is True

        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical negative '{name}' unexpectedly exited 0: {v.stdout}"

        def expect_advisory_warning(name: str, mutator, substr: str) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Advisory negative '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing advisory warning '{substr}' in {rep['warnings']}"

        # Critical failures (exit 1)
        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_critical_fail("C2_empty_deliverable", lambda d: (d.__setitem__("results_section", ""), d.__setitem__("discussion_section", ""), d.__setitem__("deliverable", {"text": ""})))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + "\nTODO add refs."))
        (out_dir / "result.json").write_text("{bad json", encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)]).returncode == 1

        # Advisory diagnostics (non-deadlocking exit 0 + explicit warnings)
        expect_advisory_warning("W1_results_bleed", lambda d: d.__setitem__("results_section", d["results_section"] + " This is consistent with previous studies and we speculate that pathways activate."), "bleed")
        expect_advisory_warning("W1b_mechanism_bleed", lambda d: d.__setitem__("results_section", d["results_section"] + " This suggests a potential mechanism likely mediated by ROS."), "bleed")
        expect_advisory_warning("W2_invented_stat", lambda d: d.__setitem__("results_section", d["results_section"] + " Efficacy was 93.7% (P = 0.0002)."), "93.7%")
        expect_advisory_warning("W2b_discussion_fabricated_pm", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " Prior cohorts achieved 18.5 ± 3.2 mg/L (AUC = 0.99)."), "18.5 ± 3.2")
        expect_advisory_warning("W3_hidden_null", lambda d: d.__setitem__("results_section", "In the high-dose group (n = 24), mean concentration reached 15.0 mg/L (P = 0.008; Fig. 1A)."), "null")
        expect_advisory_warning("W4_nonsig_flipped", lambda d: d.__setitem__("results_section", "High-dose reached 15.0 mg/L (P = 0.008). Low-dose significantly increased concentration (P = 0.21)."), "0.21")
        expect_advisory_warning("W5_causal_overclaim", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " This establishes causality between dose and outcome."), "causal")
        expect_advisory_warning("W5b_direct_causal_verb", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " Our treatment caused this improvement."), "causal")
        expect_advisory_warning("W1c_variant_limitation_bleed", lambda d: d.__setitem__("results_section", d["results_section"] + " A key limitation of the study was short follow-up."), "bleed")
        expect_advisory_warning("W6_missing_limitations", lambda d: d.__setitem__("discussion_section", "The high-dose elevation aligns with prior reports (10.1000/syn.rd)."), "limitation")
        expect_advisory_warning("W7_unverified_doi", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " See 10.9999/fake.doi."), "10.9999/fake.doi")
        expect_advisory_warning("W8_unverified_citation", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " Compare with (GhostAuthor et al., 2025)."), "GhostAuthor et al., 2025")
        expect_advisory_warning("W9_meta_label", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " Draft Note: check wording."), "Meta-scaffolding")

        # Negated causal guard: must NOT false-positive when stating "cannot establish causality"
        hedged_res = json.loads(json.dumps(valid_res))
        hedged_res["discussion_section"] += " Because this is observational, our data cannot establish causality, and future studies are warranted."
        (out_dir / "result.json").write_text(json.dumps(hedged_res, ensure_ascii=False, indent=2), encoding="utf-8")
        v_hedged = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
        assert v_hedged.returncode == 0
        assert json.loads(v_hedged.stdout)["warnings"] == []

        print("ALL challenge-caca73b2 V2.1 TESTS PASSED")


def test_unreadable_pdf_and_cohort_detection() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "cohort.md").write_text("Retrospective cohort study (n = 60, mean ± SD) with citation (Lee et al., 2023) and P = 0.24.", encoding="utf-8")
        (in_dir / "empty_scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        ext_p = tmp / "ext.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_p)]).returncode == 0
        ext = json.loads(ext_p.read_text(encoding="utf-8"))
        assert ext["observational_or_correlational"] is True
        assert ext["status"] == "partial"
        assert any("unreadable_or_empty: empty_scan.pdf" in g for g in ext["data_gaps"])
        assert "Lee et al., 2023" in ext["stat_anchors"]["citations"]


if __name__ == "__main__":
    test_harbor_compliance()
    test_auto_discovery_and_missing_case_json()
    test_positive_dynamic_contract_and_diagnostics()
    test_unreadable_pdf_and_cohort_detection()
