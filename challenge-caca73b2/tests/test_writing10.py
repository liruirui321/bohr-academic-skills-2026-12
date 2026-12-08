#!/usr/bin/env python3
"""
V2.2.0 Unit, critical-gate, advisory-diagnostic, contract-purity, and Harbor compliance tests
for challenge-caca73b2 (Writing 10).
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
    assert 65 <= len(lines) <= 71, f"SKILL.md must be 65-71 lines, got {len(lines)}"
    assert len(sm.encode("utf-8")) <= 5200, f"SKILL.md > 5.2 KB: {len(sm.encode('utf-8'))} bytes"
    assert "--input-dir /input" not in sm and "--case-json /input/case.json" not in sm
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 840, f"scripts/*.py total {py_lines} > 840L"
    assert len(BUILDER.read_text(encoding="utf-8").splitlines()) <= 180
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-caca73b2"]


def test_empty_input_dir_with_ds_store_falls_back_to_materials() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_bytes(b"mac")
        (tmp / "materials").mkdir()
        (tmp / "materials" / "case.json").write_text(json.dumps({"case_id": "W10-FALLBACK"}), encoding="utf-8")
        (tmp / "materials" / "table1.csv").write_text("group,value\nhigh,14.0\nhigh,16.0\n", encoding="utf-8")
        (tmp / "work").mkdir()
        (tmp / "work" / "results_section.md").write_text("High group mean was 15.0 mg/L (n = 2; Fig. 1).", encoding="utf-8")
        (tmp / "work" / "discussion_section.md").write_text("Limitations include small sample size (n = 2).", encoding="utf-8")

        p1 = run_py(EXTRACTOR, ["--emit-result"], cwd=tmp)
        assert p1.returncode == 0, p1.stderr
        ext = json.loads((tmp / "work" / "extracted_data.json").read_text(encoding="utf-8"))
        assert Path(ext["input_dir"]).name == "materials"
        assert ext["case_id"] == "W10-FALLBACK"
        assert ext["csv_summaries"][0]["group_summaries"][0]["columns"][0]["mean"] == 15.0
        p2 = run_py(VALIDATOR, [], cwd=tmp)
        assert p2.returncode == 0, p2.stdout + p2.stderr
        assert json.loads(p2.stdout)["strict_fidelity_passed"] is True


def test_positive_contract_purity_symmetry_and_diagnostics() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(
            json.dumps({
                "case_id": "SYN-W10-CASE",
                "output_contract": {
                    "case_id": "preserve",
                    "deliverable": "results and discussion markdown",
                    "report_md": {"type": "path", "value": "custom_rd.md"},
                },
            }),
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
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--case-json", str(case_json), "--out", str(ext_path)]).returncode == 0
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        assert ext["csv_summaries"][0]["numeric_columns"][0]["mean"] == 12.6
        assert ext["stat_anchors"]["table_row_counts"]["materials/table1.csv"] == 4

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
            json.dumps({
                "evidence_map": [{"claim_id": "RD-01", "material_id": "materials/notes.md", "locator": "Fig. 1A", "support_status": "verified"}],
                "change_log": [{"location": "Results", "action": "kept_null_result", "reason": "Preserved P = 0.21 null subgroup"}],
            }),
            encoding="utf-8",
        )

        assert run_py(BUILDER, ["--case-json", str(case_json), "--extracted", str(ext_path), "--results-md", str(res_md), "--discussion-md", str(disc_md), "--meta", str(meta), "--out-dir", str(out_dir)]).returncode == 0
        assert (out_dir / "custom_rd.md").exists()
        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "report_md" not in valid_res
        assert valid_res["uncertainties"] == []
        assert valid_res["status"]["code"] == "success"
        assert valid_res["conservation_diff"]["null_outcomes_preserved"] is True

        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr
        assert json.loads(pos.stdout)["strict_fidelity_passed"] is True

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
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing '{substr}' in {rep['warnings']}"

        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_critical_fail("C2_empty_deliverable", lambda d: (d.__setitem__("results_section", ""), d.__setitem__("discussion_section", ""), d.__setitem__("deliverable", {"text": ""})))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + "\nTODO add refs."))
        expect_critical_fail("C4_copied_result_json_key", lambda d: d.__setitem__("result.json", "result.json"))
        expect_critical_fail("C5_copied_path_spec_dict", lambda d: d.__setitem__("report_md", {"type": "path", "value": "custom_rd.md"}))
        expect_critical_fail("C6_unexpected_top_key", lambda d: d.__setitem__("bogus_key", 1))

        # Unrequested sidecar rejection
        (out_dir / "result.json").write_text(json.dumps(valid_res, ensure_ascii=False, indent=2), encoding="utf-8")
        sidecar = out_dir / "junk_sidecar.txt"
        sidecar.write_text("junk", encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)]).returncode == 1
        sidecar.unlink()

        expect_advisory_warning("W1_results_bleed", lambda d: d.__setitem__("results_section", d["results_section"] + " This is consistent with previous studies."), "bleed")
        expect_advisory_warning("W2_invented_stat", lambda d: d.__setitem__("results_section", d["results_section"] + " Efficacy was 93.7% (P = 0.0002)."), "93.7%")
        expect_advisory_warning("W3_hidden_null", lambda d: d.__setitem__("results_section", "In the high-dose group (n = 24), mean concentration reached 15.0 mg/L (P = 0.008; Fig. 1A)."), "null")
        expect_advisory_warning("W4_nonsig_flipped", lambda d: d.__setitem__("results_section", "High-dose reached 15.0 mg/L (P = 0.008). Low-dose significantly increased concentration (P = 0.21)."), "0.21")
        expect_advisory_warning("W5_causal_overclaim", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " This establishes causality between dose and outcome."), "causal")
        expect_advisory_warning("W6_missing_limitations", lambda d: d.__setitem__("discussion_section", "The high-dose elevation aligns with prior reports (10.1000/syn.rd)."), "limitation")
        expect_advisory_warning("W7_unverified_doi", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " See 10.9999/fake.doi."), "10.9999/fake.doi")
        expect_advisory_warning("W8_unverified_citation", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " Compare with (GhostAuthor et al., 2025)."), "GhostAuthor et al., 2025")
        expect_advisory_warning("W9_meta_label", lambda d: d.__setitem__("discussion_section", d["discussion_section"] + " Draft Note: check wording."), "Meta-scaffolding")

        hedged_res = json.loads(json.dumps(valid_res))
        hedged_res["discussion_section"] += " Because this is observational, our data cannot establish causality, and future studies are warranted."
        (out_dir / "result.json").write_text(json.dumps(hedged_res, ensure_ascii=False, indent=2), encoding="utf-8")
        v_hedged = run_py(VALIDATOR, ["--case-json", str(case_json), "--extracted", str(ext_path), "--out-dir", str(out_dir)])
        assert v_hedged.returncode == 0 and json.loads(v_hedged.stdout)["warnings"] == []


def test_symmetry_and_unreadable_pdf() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_c, out_c = tmp / "in_c", tmp / "out_c"
        in_t, out_t = tmp / "in_t", tmp / "out_t"
        for d in (in_c, out_c, in_t, out_t):
            d.mkdir()
        (in_c / "case.json").write_text(json.dumps({"case_id": "W10-CLEAN", "output_contract": {"report_md": {"type": "path", "value": "results_and_discussion.md"}}}), encoding="utf-8")
        (in_c / "data.csv").write_text("group,val\na,10\nb,20\n", encoding="utf-8")
        (in_t / "case.json").write_text(json.dumps({"case_id": "W10-TRAP"}), encoding="utf-8")
        (in_t / "cohort.md").write_text("Retrospective cohort study (n = 60, mean ± SD) with citation (Lee et al., 2023) and P = 0.24.", encoding="utf-8")
        (in_t / "empty_scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")

        res_md, disc_md = tmp / "r.md", tmp / "d.md"
        res_md.write_text("Group b mean was 20 (n = 2; P = 0.24).", encoding="utf-8")
        disc_md.write_text("Limitations include retrospective design (n = 60).", encoding="utf-8")

        assert run_py(EXTRACTOR, ["--input-dir", str(in_c), "--out", str(tmp / "ec.json"), "--emit-result", "--results-md", str(res_md), "--discussion-md", str(disc_md), "--out-dir", str(out_c)]).returncode == 0
        assert run_py(EXTRACTOR, ["--input-dir", str(in_t), "--out", str(tmp / "et.json"), "--emit-result", "--results-md", str(res_md), "--discussion-md", str(disc_md), "--out-dir", str(out_t)]).returncode == 0
        et = json.loads((tmp / "et.json").read_text(encoding="utf-8"))
        assert et["observational_or_correlational"] is True and et["status"] == "partial"
        assert any("unreadable_or_empty: empty_scan.pdf" in g for g in et["data_gaps"])
        assert "Lee et al., 2023" in et["stat_anchors"]["citations"]
        rc = json.loads((out_c / "result.json").read_text(encoding="utf-8"))
        rt = json.loads((out_t / "result.json").read_text(encoding="utf-8"))
        assert set(rc.keys()) == set(rt.keys()), f"Key asymmetry: {set(rc.keys()) ^ set(rt.keys())}"


if __name__ == "__main__":
    test_harbor_compliance()
    test_empty_input_dir_with_ds_store_falls_back_to_materials()
    test_positive_contract_purity_symmetry_and_diagnostics()
    test_symmetry_and_unreadable_pdf()
