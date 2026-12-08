#!/usr/bin/env python3
"""
Unit, 6-axis reproducibility, numeric/unit/± parity, anti-fabrication,
non-deadlocking validator, and Harbor compliance tests for product-arena-05-64faa4a2.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_methods_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_experiment_facts.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_methods_output.py"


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

    stxt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    slines = stxt.splitlines()
    sbytes = len(stxt.encode("utf-8"))
    assert 65 <= len(slines) <= 82, f"SKILL.md lines={len(slines)}"
    assert sbytes <= 5800, f"SKILL.md bytes={sbytes}"
    fm_match = re.match(r"^---\n(.*?)\n---", stxt, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "element-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-05-64faa4a2")


def test_clean_six_axis_success_and_parity() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-METH-CLEAN",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "methods_draft_md": {"type": "path", "required": True, "value": "methods_draft.md"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "config.json").write_text(
            json.dumps({"learning_rate": 0.0001, "batch_size": 32, "epochs": 40, "seeds": [11, 22, 33]}),
            encoding="utf-8",
        )
        (in_dir / "protocol.md").write_text(
            "Environment: Python 3.11.4, PyTorch 2.3.1, 2x NVIDIA A100 80GB.\n"
            "Dataset normalized via z-score and split 70/15/15 (train/val/test).\n"
            "Baseline ResNet-50 trained under equal budget; F1-score 84.2 ± 0.3 % (p < 0.01, Wilcoxon).\n"
            "Ablation without attention took 12 GPU hours.\n",
            encoding="utf-8",
        )

        ext_path = work_dir / "extracted_facts.json"
        draft_path = out_dir / "methods_draft.md"
        draft_text = (
            "## Methods\n"
            "We normalized inputs via z-score and used a 70/15/15 split on 2x NVIDIA A100 80GB (PyTorch 2.3.1). "
            "Training ran 40 epochs with learning_rate=1e-4, batch_size=32, seeds=[11, 22, 33] (3 independent runs). "
            "Compared against ResNet-50 under equal budget, achieving F1-score 84.2 ± 0.3 % (p < 0.01); ablation used 12 GPU hours.\n"
        )
        draft_path.write_text(draft_text, encoding="utf-8")

        p = run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_path), "--draft", str(draft_path)])
        assert p.returncode == 0, p.stderr
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        assert ext["status"] == "success", ext
        assert ext["conflicts"] == []
        assert ext["missing_reproducibility_signals"] == []
        assert all(ax["status"] == "present" for ax in ext["reproducibility_axes"]), ext["reproducibility_axes"]
        assert ext["draft_parity_audit"]["parity_ok"] is True

        res_obj = {
            "case_id": "SYN-METH-CLEAN",
            "status": "success",
            "status_reason": "All 6 reproducibility axes verified from source with zero conflicts.",
            "result": {
                "draft_section": {"format": "markdown", "text": draft_text, "output_file": "methods_draft.md"},
                "method_steps": [
                    {
                        "step_id": "S1",
                        "operation": "Normalize dataset and split 70/15/15",
                        "inputs": "Raw dataset",
                        "outputs": "Train/val/test splits",
                        "stop_or_decision_condition": "Stop at epoch 40",
                        "source_locator": "protocol.md:L2",
                    }
                ],
                "experimental_setup": {
                    "train": "40 epochs, lr=1e-4, batch_size=32",
                    "validation": "15% val split",
                    "test": "15% held-out test split",
                    "environment": "Python 3.11.4, PyTorch 2.3.1, 2x NVIDIA A100 80GB",
                    "seeds_and_repeats": "seeds=[11, 22, 33], 3 runs",
                },
                "parameters": [
                    {
                        "name": "learning_rate",
                        "value": "0.0001",
                        "unit": "",
                        "target_component": "optimizer",
                        "source_file": "config.json",
                        "locator": "learning_rate",
                        "verification_status": "verified_from_source",
                    }
                ],
                "datasets_and_splits": [{"split_spec": "70/15/15"}],
                "baselines_and_controls": [{"baseline": "ResNet-50", "equal_budget_status": "matched"}],
                "reproducibility_and_limitations": {
                    "reproducibility_checklist": {"axes": ext["reproducibility_axes"]},
                    "limitations": [{"failure_scenario": "Evaluated only on single-center split; domain shift unverified."}],
                },
                "conflicts_and_gaps": [],
                "author_confirmation_items": [],
            },
            "evidence": [
                {
                    "element_id": "E-1",
                    "source_document_id": "protocol.md",
                    "locator": "L1",
                    "verbatim_excerpt": "Environment: Python 3.11.4, PyTorch 2.3.1, 2x NVIDIA A100 80GB.",
                }
            ],
            "uncertainties": [],
        }
        (out_dir / "result.json").write_text(json.dumps(res_obj, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []


def test_conflicts_anti_fabrication_and_non_deadlocking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps({"case_id": "SYN-METH-TRAP"}), encoding="utf-8")
        (in_dir / "config.yaml").write_text("learning_rate: 1e-4\nbatch_size: 16\nepochs: 50\n", encoding="utf-8")
        (in_dir / "train.log").write_text("PyTorch 2.3.1 on 1x NVIDIA A100 40GB\nbatch_size: 32\nF1 84.2 ± 0.3 %\n", encoding="utf-8")

        ext_path = work_dir / "extracted_facts.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_path)]).returncode == 0
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        assert ext["status"] == "partial"
        assert any(c["parameter"] == "batch_size" for c in ext["conflicts"])
        assert any(m["name"] == "random_seed" and m["verification_status"] == "not_reported_in_source" for m in ext["missing_parameters"])

        clean_draft = "## Methods\nTrained for 50 epochs with learning_rate=1e-4 (batch_size conflict: 16 vs 32; random_seed not_reported_in_source); F1 84.2 ± 0.3 %.\n"
        (out_dir / "methods_draft.md").write_text(clean_draft, encoding="utf-8")
        base_res = {
            "case_id": "SYN-METH-TRAP",
            "status": "partial",
            "status_reason": "batch_size conflict (16 vs 32) and missing random_seed marked for author confirmation.",
            "result": {
                "draft_section": {"format": "markdown", "text": clean_draft, "output_file": "methods_draft.md"},
                "parameters": [
                    {"name": "random_seed", "value": "not_reported_in_source", "unit": "", "target_component": "repro", "source_file": "config.yaml", "locator": "N/A", "verification_status": "not_reported_in_source"}
                ],
                "conflicts_and_gaps": ext["conflicts"],
            },
            "evidence": [{"element_id": "E-1", "source_document_id": "config.yaml", "locator": "L1", "verbatim_excerpt": "learning_rate: 1e-4"}],
            "uncertainties": [{"issue_type": "missing_random_seed_or_repeats", "description": "random_seed not_reported_in_source"}],
        }
        (out_dir / "result.json").write_text(json.dumps(base_res, indent=2), encoding="utf-8")
        # Advisory warnings (missing optional sections) MUST NOT deadlock (exit 0)
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 1

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(base_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
            assert v.returncode == 1, f"Check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("F2_todo_placeholder", lambda d: d.__setitem__("status_reason", "TODO confirm seed"))
        expect_fail("F3_success_despite_conflict", lambda d: d.__setitem__("status", "success"))
        expect_fail("F4_fabricated_missing_seed", lambda d: d["result"]["draft_section"].__setitem__("text", clean_draft + " Using seed=42."))
        expect_fail("F5_numeric_drift_lr", lambda d: d["result"]["draft_section"].__setitem__("text", clean_draft.replace("1e-4", "1e-3")))
        expect_fail("F6_plus_minus_drift", lambda d: d["result"]["draft_section"].__setitem__("text", clean_draft.replace("84.2 ± 0.3", "84.2 ± 0.9")))


def test_missing_case_json_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "config.yaml").write_text("learning_rate: 0.001\nepochs: 10\n", encoding="utf-8")
        assert run_py(EXTRACTOR, ["--out", str(tmp / "work" / "extracted_facts.json")], cwd=tmp).returncode == 0
        (tmp / "output" / "result.json").write_text(json.dumps({"status": "partial", "result": {"draft_section": {"text": "Methods draft."}}}), encoding="utf-8")
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0


def test_unit_before_pm_keywordless_drift_and_ml_apparatus() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps({"case_id": "SYN-PM-UNIT-APP"}), encoding="utf-8")
        (in_dir / "config.yaml").write_text("learning_rate: 5e-4\nepochs: 30\nsplit: 80/10/10\n", encoding="utf-8")
        (in_dir / "protocol.md").write_text(
            "Environment: Python 3.10.12, PyTorch 2.2.0, HPLC apparatus.\n"
            "Thermal annealing used temperature = 350 °C ± 5 °C.\n"
            "Models ran 3 independent runs with seeds [11, 22, 33].\n"
            "Ablation without gating took 6 GPU hours.\n",
            encoding="utf-8",
        )

        ext_path = work_dir / "extracted_facts.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_path)]).returncode == 0
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        # 1. Unit BEFORE ± parsed cleanly
        temp_p = [p for p in ext["parameter_candidates"] if p["name"] == "temperature"]
        assert temp_p and temp_p[0]["value"] == "350" and temp_p[0]["unit"] == "°C" and temp_p[0]["tolerance"] == "5"
        assert any(pm["mean"] == "350" and pm["err"] == "5" and pm["unit"] == "°C" for pm in ext["plus_minus_detected"])
        # 2. ML compute (PyTorch + GPU hours) with HPLC but no GPU hardware MUST flag missing hardware
        assert any(m["field"] == "hardware" for m in ext["missing_reproducibility_signals"])
        assert ext["status"] == "partial"

        clean_draft = "## Methods\nTrained 30 epochs (learning_rate=5e-4, seeds=[11, 22, 33], 80/10/10); annealing at 350 °C ± 5 °C.\n"
        res_ok = {
            "case_id": "SYN-PM-UNIT-APP",
            "status": "partial",
            "status_reason": "Missing GPU hardware spec despite PyTorch + GPU hours.",
            "result": {"draft_section": {"format": "markdown", "text": clean_draft}},
            "evidence": [{"element_id": "E-1", "source_document_id": "config.yaml", "locator": "L1", "verbatim_excerpt": "learning_rate: 5e-4"}],
            "uncertainties": [{"issue_type": "missing_hardware_or_software_env", "description": "hardware missing"}],
        }
        (out_dir / "result.json").write_text(json.dumps(res_ok, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)]).returncode == 0

        # 3. Drifting tolerance: 350 °C ± 5 °C -> 350 °C ± 9 °C MUST fail (rc=1)
        bad_tol = json.loads(json.dumps(res_ok))
        bad_tol["result"]["draft_section"]["text"] = clean_draft.replace("350 °C ± 5 °C", "350 °C ± 9 °C")
        (out_dir / "result.json").write_text(json.dumps(bad_tol, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)]).returncode == 1

        # 4. Keywordless mean drift: "annealing at 300 °C ± 5 °C" MUST fail (rc=1)
        bad_mean = json.loads(json.dumps(res_ok))
        bad_mean["result"]["draft_section"]["text"] = clean_draft.replace("350 °C ± 5 °C", "300 °C ± 5 °C")
        (out_dir / "result.json").write_text(json.dumps(bad_mean, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)]).returncode == 1


def test_no_apparatus_neighbor_token_trap() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir = tmp / "input", tmp / "work"
        in_dir.mkdir()
        work_dir.mkdir()
        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-NO-APP-TRAP",
                "task_instruction": "Do not invent HPLC or 1x NVIDIA A100 when omitted.",
            }),
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("Avoid inventing HPLC, NMR, or 2x A100 80GB hardware.", encoding="utf-8")
        (in_dir / "config.yaml").write_text("learning_rate: 5e-4\nepochs: 30\nsplit: 80/10/10\napparatus: not_reported_in_source\n", encoding="utf-8")
        (in_dir / "protocol.md").write_text(
            "Environment: Python 3.10.12, PyTorch 2.2.0.\n"
            "No HPLC apparatus was used (e.g., NMR or 2x NVIDIA A100 were not used); non-HPLC assay.\n"
            "Ablation without residual gating required 6 GPU hours.\n",
            encoding="utf-8",
        )
        ext_path = work_dir / "extracted_facts.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_path)]).returncode == 0
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        assert ext["apparatus_detected"] == [], f"Hallucinated apparatus: {ext['apparatus_detected']}"
        assert ext["hardware_detected"] == [], f"Hallucinated hardware: {ext['hardware_detected']}"
        assert ext["status"] == "partial"
        assert any(m["field"] == "hardware" for m in ext["missing_reproducibility_signals"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_clean_six_axis_success_and_parity()
    test_conflicts_anti_fabrication_and_non_deadlocking()
    test_missing_case_json_discovery()
    test_unit_before_pm_keywordless_drift_and_ml_apparatus()
    test_no_apparatus_neighbor_token_trap()
    print("ALL_METHODS_V21_TESTS_PASSED")
