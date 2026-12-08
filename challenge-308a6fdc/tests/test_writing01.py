#!/usr/bin/env python3
"""
V2.1 positive, negative, cross-section consistency, non-deadlocking validator,
and Harbor compliance tests for challenge-308a6fdc (Writing 01).
Run: PYTHONDONTWRITEBYTECODE=1 pytest -q tests/test_writing01.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INDEXER = SKILL_DIR / "scripts" / "audit_and_index_materials.py"
CHECKER = SKILL_DIR / "scripts" / "check_fact_preservation.py"
BUILDER = SKILL_DIR / "scripts" / "build_result_contract.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_writing_output.py"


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
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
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

    stxt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    slines = stxt.splitlines()
    sbytes = len(stxt.encode("utf-8"))
    assert 65 <= len(slines) <= 82, f"SKILL.md lines={len(slines)}"
    assert sbytes <= 5800, f"SKILL.md bytes={sbytes}"
    m = re.match(r"^---\n(.*?)\n---", stxt, re.DOTALL)
    assert m
    for k in ("name:", "version:", "description:"):
        assert k in m.group(1)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-308a6fdc"]


def test_imrad_fact_check_and_non_deadlocking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(
            json.dumps(
                {
                    "case_id": "SYN-W01-V2",
                    "task_instruction": "Draft IMRaD manuscript from lab notes and refs.bib.",
                    "output_contract": {
                        "case_id": "preserve",
                        "deliverable": "manuscript",
                        "preserved_facts": "facts",
                        "evidence_map": "evidence",
                        "change_log": "log",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (in_dir / "materials" / "lab_notes.md").write_text(
            "Observational cohort study with n = 64 patients, mean age 54.2 years, compared against baseline care.\n\n"
            "Recovery rate was 78.1% (P = 0.012) as summarized in Table 1. Ethics IRB-2025-88 approved; data availability via Zenodo.\n\n"
            "[LOCKED] All assays followed ISO-9001 calibration.",
            encoding="utf-8",
        )
        (in_dir / "materials" / "refs.bib").write_text(
            "@article{chen2023cohort,\n  author={Chen, Wei},\n  year={2023},\n"
            "  title={Observational recovery dynamics},\n  journal={J. Clin. Notes},\n"
            "  doi={10.1000/syn.2023.01}\n}\n",
            encoding="utf-8",
        )

        idx_path = work_dir / "material_index.json"
        assert run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)]).returncode == 0
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert len(idx["imrad_scaffold"]) == 8
        assert idx["status"] == "success"
        assert all(e["status"] == "present" for e in idx["missing_study_elements"])

        draft_path = work_dir / "draft.md"
        draft_path.write_text(
            "## Abstract\nIn n = 64 patients, recovery rate was 78.1% (P = 0.012) vs baseline care.\n\n"
            "## Methods\nThis observational cohort enrolled n = 64 patients (mean age 54.2 years). "
            "[LOCKED] All assays followed ISO-9001 calibration.\n\n"
            "## Results\nThe recovery rate reached 78.1% (P = 0.012; Table 1), consistent with Chen (2023) [doi: 10.1000/syn.2023.01].\n\n"
            "| Metric | Value |\n| --- | --- |\n| Recovery rate | 78.1% |\n\n"
            "## Conclusion\nIn n = 64 patients, recovery rate remained 78.1% (P = 0.012).\n",
            encoding="utf-8",
        )

        rep_path = work_dir / "fact_rep.json"
        assert run_py(CHECKER, ["--index", str(idx_path), "--draft", str(draft_path), "--out", str(rep_path)]).returncode == 0
        rep_obj = json.loads(rep_path.read_text(encoding="utf-8"))
        assert rep_obj["fact_preservation_ok"] is True
        assert rep_obj["cross_section_consistent"] is True

        assert run_py(BUILDER, ["--case-json", str(case_json), "--index", str(idx_path), "--draft", str(draft_path), "--out-dir", str(out_dir)]).returncode == 0
        vp = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []

        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert valid_res["status"]["code"] == "success"
        assert valid_res["preserved_facts"]["cross_section_consistent"] is True
        assert len(valid_res["evidence"]) >= 1

        # Advisory warning checks MUST NOT deadlock (exit 0)
        warn_res = json.loads(json.dumps(valid_res))
        warn_res["deliverable"]["text"] += "\nExtra 99.9% (P = 0.0001) and 10.9999/fake.doi.2026 and definitively proves causation."
        (out_dir / "result.json").write_text(json.dumps(warn_res, ensure_ascii=False, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 3

        # Critical failure checks MUST fail (exit 1)
        def expect_crit(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            vc = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
            assert vc.returncode == 1, f"Critical check '{name}' passed unexpectedly"

        expect_crit("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_crit("C2_empty_deliverable", lambda d: d["deliverable"].__setitem__("text", ""))
        expect_crit("C3_placeholder_todo", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTODO fill"))


def test_cross_section_drift_and_missing_elements() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({"case_id": "SYN-DRIFT"}), encoding="utf-8")
        (in_dir / "manuscript_notes.md").write_text(
            "## Abstract\nIn n = 60 patients, accuracy was 88%.\n\n"
            "## Results\nAcross n = 64 patients, accuracy reached 88.4% (Table 1).\n\n"
            "| Metric | Value |\n| --- | --- |\n| Accuracy | 88.4% |\n\n"
            "## Conclusion\nAccuracy was 88.0%.\n",
            encoding="utf-8",
        )
        idx_path = work_dir / "material_index.json"
        assert run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)]).returncode == 0
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert idx["status"] == "partial"
        incons = idx["conflicts_and_gaps"]["cross_section_inconsistencies"]
        assert any(i["type"] == "cross_section_sample_size_mismatch" for i in incons)
        assert any(i["type"] == "cross_section_metric_drift" for i in incons)
        missing_elems = {e["element"] for e in idx["missing_study_elements"] if e["status"] == "missing_in_source"}
        assert {"ethics_approval", "baseline_comparison"}.issubset(missing_elems)

        draft_p = work_dir / "draft.md"
        draft_p.write_text((in_dir / "manuscript_notes.md").read_text(encoding="utf-8"), encoding="utf-8")
        rep_p = work_dir / "fact_rep.json"
        assert run_py(CHECKER, ["--index", str(idx_path), "--draft", str(draft_p), "--out", str(rep_p)]).returncode == 0
        rep = json.loads(rep_p.read_text(encoding="utf-8"))
        assert rep["cross_section_consistent"] is False
        assert len(rep["cross_section_mismatches"]) >= 2

        assert run_py(BUILDER, ["--case-json", str(in_dir / "case.json"), "--index", str(idx_path), "--draft", str(draft_p), "--out-dir", str(out_dir)]).returncode == 0
        vp = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--index", str(idx_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0
        v_obj = json.loads(vp.stdout)
        assert len(v_obj["cross_section_mismatches"]) >= 2


def test_missing_case_json_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "notes.md").write_text("Methods: n = 30 samples tested at 25 °C.\n", encoding="utf-8")
        assert run_py(INDEXER, ["--out", str(tmp / "work" / "material_index.json")], cwd=tmp).returncode == 0
        assert run_py(BUILDER, ["--index", str(tmp / "work" / "material_index.json"), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0


def test_csv_only_table_and_task_md_isolation() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({"case_id": "SYN-CSV-ISO"}), encoding="utf-8")
        # task.md mentions observational & ethics, which are NOT in materials!
        (in_dir / "task.md").write_text(
            "Check whether ethics approval / IRB or observational cohort design is present; do not invent ethics.",
            encoding="utf-8",
        )
        (in_dir / "materials" / "draft.md").write_text(
            "## Abstract\nAccuracy was 92%.\n\n"
            "## Results\nAccuracy was 92.4% (P = 0.002; Table 1).\n\n"
            "## Conclusion\nAccuracy reached 92.4%.\n",
            encoding="utf-8",
        )
        (in_dir / "materials" / "table1.csv").write_text("Metric,Value,Cohort_n,P_value\nAccuracy,91.8%,200,0.002\n", encoding="utf-8")

        idx_path = work_dir / "material_index.json"
        assert run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)]).returncode == 0
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        # task.md must NOT leak observational_design or declarations
        assert idx["observational_design_detected"] is False
        assert "declarations" not in idx["sections_signaled_in_materials"]
        # CSV Table 1 (91.8%) must be extracted and caught against 92% / 92.4%
        assert "table" in idx["section_metrics_summary"]
        assert idx["section_metrics_summary"]["table"]["labeled_metrics"].get("accuracy") == ["91.8%"]
        incons = idx["conflicts_and_gaps"]["cross_section_inconsistencies"]
        assert any(i["type"] == "cross_section_metric_drift" and "table" in i["sections"] for i in incons)

        draft_p = work_dir / "draft.md"
        draft_p.write_text((in_dir / "materials" / "draft.md").read_text(encoding="utf-8"), encoding="utf-8")
        assert run_py(BUILDER, ["--case-json", str(in_dir / "case.json"), "--index", str(idx_path), "--draft", str(draft_p), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"]["code"] == "partial"
        assert "ethics_approval" in res["deliverable"]["missing_sections_or_fields"]


def test_clean_imrad_no_false_partial_and_non_overwriting() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        mats, work_dir, out_dir = tmp / "materials", tmp / "work", tmp / "output"
        mats.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()
        (mats / "study.md").write_text(
            "## Abstract\nWith n = 40 samples, Accuracy was 91.2%.\n\n"
            "## Methods\nWe evaluated n = 40 samples against a baseline.\n\n"
            "## Results\nAccuracy reached 91.2% (P = 0.008).\n\n"
            "| Model | Accuracy | F1 |\n| --- | --- | --- |\n| Ours | 91.2% | 0.89 |\n\n"
            "## Conclusion\nAccuracy was 91.2%.\n",
            encoding="utf-8",
        )
        # No /input or ./input -> discovers ./materials cleanly from cwd=tmp
        idx_p = work_dir / "material_index.json"
        assert run_py(INDEXER, ["--out", str(idx_p)], cwd=tmp).returncode == 0
        idx = json.loads(idx_p.read_text(encoding="utf-8"))
        idx["task_instruction"] = "Draft a cohesive IMRaD manuscript."
        idx_p.write_text(json.dumps(idx), encoding="utf-8")

        draft_p = work_dir / "draft.md"
        draft_p.write_text((mats / "study.md").read_text(encoding="utf-8"), encoding="utf-8")
        assert run_py(BUILDER, ["--index", str(idx_p), "--draft", str(draft_p), "--out-dir", str(out_dir)], cwd=tmp).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"]["code"] == "success"
        assert res["uncertainties"] == []
        assert set(res.keys()) >= {"case_id", "deliverable", "preserved_facts", "evidence_map", "evidence", "change_log", "status", "uncertainties"}

        # Non-overwriting check: custom status_reason preserved without --force
        res["status"]["reason"] = "AGENT_CUSTOM_REASON"
        (out_dir / "result.json").write_text(json.dumps(res), encoding="utf-8")
        assert run_py(BUILDER, ["--index", str(idx_p), "--draft", str(draft_p), "--out-dir", str(out_dir)], cwd=tmp).returncode == 0
        res2 = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res2["status"]["reason"] == "AGENT_CUSTOM_REASON"


def test_w11_regressions_ci_range_or_conjunction_and_inline_case_pm() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir(); work_dir.mkdir(); out_dir.mkdir()
        case_json = in_dir / "case.json"
        case_json.write_text(json.dumps({
            "case_id": "W11-REG-01",
            "source": {"notes": "Mean biomarker was 42.5 ± 3.1 mg/L across 2 or 3 cohorts."},
        }), encoding="utf-8")
        (in_dir / "notes.md").write_text(
            "## Abstract\nCalibratedNet achieved accuracy of 86.2 ± 0.9% (95% CI: 83.8-88.6%, p=0.003), vs baseline 78.4 ± 1.2%.\n\n"
            "## Methods\nWe studied n=120 patients across 2 or 3 cohorts (IRB-2024-091, baseline standard care, data availability Zenodo).\n\n"
            "## Results\nCalibratedNet reached accuracy of 86.2 ± 0.9% and F1-score of 0.85 (p=0.003), whereas Baseline reached 78.4 ± 1.2% and F1-score of 0.76 (p=0.012).\n\n"
            "## Discussion\nExternal validation across 2 or 3 centers remains needed.\n\n"
            "## Conclusion\nIn n=120 patients, CalibratedNet demonstrated accuracy of 86.2 ± 0.9% (p=0.003).\n",
            encoding="utf-8",
        )
        (in_dir / "metrics.csv").write_text(
            "Model,Accuracy,F1-score,p-value,95% CI\nBaseline,78.4 ± 1.2%,0.76,p=0.012,75.1-81.7%\nCalibratedNet,86.2 ± 0.9%,0.85,p=0.003,83.8-88.6%\n",
            encoding="utf-8",
        )
        idx_p = work_dir / "material_index.json"
        assert run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_p)]).returncode == 0
        idx = json.loads(idx_p.read_text(encoding="utf-8"))
        assert idx["status"] == "success"
        assert idx["conflicts_and_gaps"]["cross_section_inconsistencies"] == []
        assert "or" not in idx["section_metrics_summary"].get("methods", {}).get("labeled_metrics", {})

        draft_p = work_dir / "draft.md"
        draft_p.write_text(
            (in_dir / "notes.md").read_text(encoding="utf-8")
            + "\n| Model | Accuracy | F1-score | p-value | 95% CI |\n| --- | --- | --- | --- | --- |\n"
            + "| Baseline | 78.4 ± 1.2% | 0.76 | p=0.012 | 75.1-81.7% |\n"
            + "| CalibratedNet | 86.2 ± 0.9% | 0.85 | p=0.003 | 83.8-88.6% |\n"
            + "\nBiomarker level was 42.5 ± 3.1 mg/L.\n",
            encoding="utf-8",
        )
        rep_p = work_dir / "fact.json"
        assert run_py(CHECKER, ["--index", str(idx_p), "--draft", str(draft_p), "--out", str(rep_p)]).returncode == 0
        rep = json.loads(rep_p.read_text(encoding="utf-8"))
        assert rep["ungrounded_numbers"] == []
        assert rep["cross_section_consistent"] is True
        assert rep["fact_preservation_ok"] is True

        assert run_py(BUILDER, ["--case-json", str(case_json), "--index", str(idx_p), "--draft", str(draft_p), "--out-dir", str(out_dir)]).returncode == 0
        vp = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_p), "--out-dir", str(out_dir)])
        assert vp.returncode == 0
        vobj = json.loads(vp.stdout)
        assert vobj["warnings"] == [] and vobj["cross_section_mismatches"] == [], vobj
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"]["code"] == "success" and res["uncertainties"] == []


if __name__ == "__main__":
    test_harbor_compliance()
    test_imrad_fact_check_and_non_deadlocking()
    test_cross_section_drift_and_missing_elements()
    test_missing_case_json_discovery()
    test_csv_only_table_and_task_md_isolation()
    test_clean_imrad_no_false_partial_and_non_overwriting()
    test_w11_regressions_ci_range_or_conjunction_and_inline_case_pm()
    print("ALL_WRITING01_V21_TESTS_PASSED")
