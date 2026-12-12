#!/usr/bin/env python3
"""
V3 unit, negative integrity, stochastic variance, completeness audit,
non-deadlocking validator, and Harbor compliance tests for challenge-da62e8d4.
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
DISCREPANCY = SKILL_DIR / "scripts" / "check_repro_discrepancy.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_repro_output.py"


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

    raw_skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    skill_lines = raw_skill.splitlines()
    assert 65 <= len(skill_lines) <= 82, f"SKILL.md lines={len(skill_lines)}"
    assert len(raw_skill.encode("utf-8")) <= 5800, f"SKILL.md bytes={len(raw_skill.encode('utf-8'))}"
    fm = re.match(r"^---\n(.*?)\n---", "\n".join(skill_lines), re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "discrepancy-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0] == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-da62e8d4"


def test_flexible_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "solver_a.py").write_text(
            "ALPHA = 0.01\nimport json\nprint(json.dumps({'rmse': 0.05}))\n",
            encoding="utf-8",
        )
        ip = run_py(INSPECTOR, ["--out", str(tmp / "work" / "repro_audit.json")], cwd=tmp)
        assert ip.returncode == 0, ip.stderr
        aud = json.loads((tmp / "work" / "repro_audit.json").read_text(encoding="utf-8"))
        assert aud["case_id"] == ""
        assert len(aud["execution_records"]) == 1
        assert any(p["name"] == "ALPHA" for p in aud["code_parameter_candidates"])

        dp = run_py(
            DISCREPANCY,
            ["--audit-json", str(tmp / "work" / "repro_audit.json"), "--out", str(tmp / "work" / "matrix.json"), "--build-result", "--out-dir", str(tmp / "output")],
            cwd=tmp,
        )
        assert dp.returncode == 0, dp.stderr
        vp = run_py(VALIDATOR, ["--out-dir", str(tmp / "output"), "--input-dir", str(tmp / "input")], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr


def test_discrepancy_matrix_contract_and_validator_modes() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "cand_a.py").write_text("alpha = 0.01\nseed = 42\nimport json\nprint(json.dumps({'rmse': 0.051}))\n", encoding="utf-8")
        (in_dir / "cand_b.py").write_text("alpha = 0.1\nseed = 42\nimport json\nprint(json.dumps({'rmse': 0.095}))\n", encoding="utf-8")
        case_payload = {
            "case_id": "SYN-REPRO-V2",
            "output_contract": {
                "case_id": "preserve",
                "repro_verdict": "verdict",
                "result_json": {"type": "path", "required": True, "value": "result.json"},
            },
            "missing_artifacts": ["author_original_dataset"],
            "paper_parameters": {"alpha": 0.01, "seed": 42},
            "target_metrics": {"rmse": 0.05},
            "tolerances": {"rmse": {"abs_tol": 0.005}},
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Verify two synthetic candidate numerical solvers.", encoding="utf-8")

        audit_path = work_dir / "repro_audit.json"
        ip = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--work-dir", str(work_dir), "--out", str(audit_path)])
        assert ip.returncode == 0, ip.stderr
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert any(p["name"] == "alpha" and p["mismatch_detected"] for p in aud["parameter_mismatch_matrix"])

        matrix_path = work_dir / "discrepancy_matrix.json"
        dp = run_py(
            DISCREPANCY,
            ["--audit-json", str(audit_path), "--out", str(matrix_path), "--build-result", "--out-dir", str(out_dir)],
        )
        assert dp.returncode == 0, dp.stderr
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "SYN-REPRO-V2"
        assert res["repro_verdict"] == "partially_reproducible"
        assert res["result"]["metric_comparisons"][0]["within_tolerance"] is True
        assert res["result"]["metric_comparisons"][1]["within_tolerance"] is False
        assert any(a["discrepancy_code"] == "hyperparameter_mismatch_or_default" for a in res["result"]["discrepancy_attributions"])

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vrep = json.loads(vp.stdout)
        assert vrep["valid"] is True and vrep["critical_errors"] == []

        # Advisory warning checks MUST NOT deadlock (exit 0 with warnings populated)
        warn_case = json.loads(json.dumps(res))
        warn_case["result"]["metric_comparisons"][0]["abs_diff"] = 0.999
        warn_case["evidence"][0]["verbatim_excerpt"] = "Non-matching paraphrase"
        (out_dir / "result.json").write_text(json.dumps(warn_case, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vw.returncode == 0, f"Validator deadlocked on advisory warning: {vw.stdout}"
        wrep = json.loads(vw.stdout)
        assert wrep["valid"] is True and len(wrep["warnings"]) >= 2

        # Critical failure checks MUST fail (exit 1)
        def expect_critical(name: str, mutator) -> None:
            bad = json.loads(json.dumps(res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            vc = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert vc.returncode == 1, f"Critical check '{name}' passed unexpectedly"

        expect_critical("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_critical("C2_placeholder", lambda d: d.__setitem__("status_reason", "TODO fill later"))
        expect_critical("C3_missing_contract_field", lambda d: (d.pop("repro_verdict", None), d["result"].pop("repro_verdict", None)))
        expect_critical("C4_empty_deliverable", lambda d: d.__setitem__("result", {}))

        (out_dir / "result.json").unlink()
        vm = run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)])
        assert vm.returncode == 1


def test_per_script_attribution_stochastic_variance_and_clean_success() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        # cand_clean matches alpha=0.01 and reports multi-seed variance around target 0.85
        (in_dir / "cand_stoch.py").write_text(
            "alpha = 0.01\nseed = 42\nimport json\n"
            "print(json.dumps({'f1_runs': [0.842, 0.855, 0.848], 'seeds': [1, 2, 3]}))\n",
            encoding="utf-8",
        )
        # cand_bug matches alpha=0.01 too! So its failure MUST NOT be misattributed to hyperparam mismatch
        (in_dir / "cand_bug.py").write_text(
            "alpha = 0.01\nseed = 42\nimport json\n"
            "print(json.dumps({'f1': 0.62}))\n",
            encoding="utf-8",
        )
        # cand_param_drift has alpha=0.25 != 0.01
        (in_dir / "cand_param.py").write_text(
            "alpha = 0.25\nseed = 42\nimport json\n"
            "print(json.dumps({'f1': 0.71}))\n",
            encoding="utf-8",
        )
        case_payload = {
            "case_id": "ADV-REPRO-V3",
            "paper_parameters": {"alpha": 0.01, "seed": 42},
            "dataset_splits": {"train": 0.8, "test": 0.2},
            "claimed_metrics": {"f1": 0.85},
            "tolerances": {"f1": {"abs_tol": 0.01, "rel_tol": 0.05}},
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, indent=2), encoding="utf-8")

        audit_path = work_dir / "audit.json"
        assert run_py(INSPECTOR, ["--input-dir", str(in_dir), "--work-dir", str(work_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(DISCREPANCY, ["--audit-json", str(audit_path), "--out", str(work_dir / "m.json"), "--build-result", "--out-dir", str(out_dir)]).returncode == 0

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        attrs = {a["candidate_id"]: a["discrepancy_code"] for a in res["result"]["discrepancy_attributions"]}
        assert attrs.get("cand_bug.py") == "implementation_bug_or_divergence"
        assert attrs.get("cand_param.py") == "hyperparameter_mismatch_or_default"
        stoch_comp = next(c for c in res["result"]["metric_comparisons"] if c["candidate_id"] == "cand_stoch.py")
        assert stoch_comp["within_tolerance"] is True
        assert "stochastic_summary" in stoch_comp
        assert stoch_comp["stochastic_summary"]["n_seeds"] == 3


def test_helper_skip_split_reconcile_per_script_seed_and_dedup() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        # Helper module with arbitrary def helper(x=10) must NOT be run or scraped as hyperparam
        (in_dir / "utils.py").write_text("def helper(x=10):\n    return x * 2\n", encoding="utf-8")
        (in_dir / "cand_clean.py").write_text("import json\nlr = 0.001\nsplit = 0.8\nseed = 42\nprint(json.dumps({'acc': 0.92, 'f1': 0.89, 'seed': seed}))\n", encoding="utf-8")
        (in_dir / "cand_bad_split.py").write_text("import json\nlr = 0.001\ntrain_split = 0.6\nseed = 42\nprint(json.dumps({'acc': 0.84, 'f1': 0.80, 'seed': seed}))\n", encoding="utf-8")
        (in_dir / "cand_wrong_lr_noseed.py").write_text("import json\nlr = 0.05\nsplit = 0.8\nprint(json.dumps({'acc': 0.81, 'f1': 0.77}))\n", encoding="utf-8")

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "REG-DA62-W5",
            "paper_parameters": {"lr": 0.001, "seed": 42},
            "required_hyperparameters": ["lr", "seed"],
            "dataset_splits": {"train": 0.8, "val": 0.1, "test": 0.1},
            "claimed_metrics": {"acc": 0.92, "f1": 0.89},
            "tolerances": {"acc": {"abs_tol": 0.005}, "f1": {"abs_tol": 0.005}},
        }, indent=2), encoding="utf-8")

        audit_path = work_dir / "repro_audit.json"
        assert run_py(INSPECTOR, ["--input-dir", str(in_dir), "--work-dir", str(work_dir), "--out", str(audit_path)]).returncode == 0
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert aud["status"] == "partial"
        assert "utils.py" in aud.get("skipped_helper_modules", [])
        assert "utils.py" not in aud["candidate_scripts"]
        assert not any(p["name"] == "x" for p in aud["parameter_mismatch_matrix"])
        assert "cand_wrong_lr_noseed.py" in aud["completeness_audit"]["scripts_missing_seed"]
        assert aud["completeness_audit"]["seeds_specified"] is False

        assert run_py(DISCREPANCY, ["--audit-json", str(audit_path), "--out", str(work_dir / "m.json"), "--build-result", "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        attrs = res["result"]["discrepancy_attributions"]
        # Deduplicated per (candidate_id, discrepancy_code)
        bad_split_attrs = [a for a in attrs if a["candidate_id"] == "cand_bad_split.py"]
        assert len(bad_split_attrs) == 1
        assert bad_split_attrs[0]["discrepancy_code"] == "data_split_or_preprocessing_diff"
        assert set(bad_split_attrs[0]["mismatched_metrics"]) == {"acc", "f1"}

        wrong_lr_attrs = [a for a in attrs if a["candidate_id"] == "cand_wrong_lr_noseed.py"]
        assert len(wrong_lr_attrs) == 1
        assert wrong_lr_attrs[0]["discrepancy_code"] == "hyperparameter_mismatch_or_default"
        assert set(wrong_lr_attrs[0]["mismatched_metrics"]) == {"acc", "f1"}

        lr_row = next(p for p in res["result"]["parameter_table"] if p["name"] == "lr")
        assert lr_row["code_values_by_script"]["cand_clean.py"] == 0.001
        assert lr_row["code_values_by_script"]["cand_wrong_lr_noseed.py"] == 0.05


def test_nan_divergence_convergence_dotfiles_and_bounded_timeout() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_text("junk", encoding="utf-8")
        mat = tmp / "materials"
        mat.mkdir()
        (mat / ".hidden.py").write_text("print('{\"rmse\": 0.0}')\n", encoding="utf-8")
        (mat / "cand_nan.py").write_text(
            "alpha = 0.01\nseed = 42\nprint('rmse: nan')\n",
            encoding="utf-8",
        )
        (mat / "cand_conv.py").write_text(
            "import json\nalpha = 0.01\nseed = 42\n"
            "print(json.dumps({'rmse': 0.05, 'step_sizes': [0.2, 0.1, 0.05], 'errors': [0.04, 0.01, 0.0025], 'conservation_error': 1e-9}))\n",
            encoding="utf-8",
        )
        (mat / "cand_hang.py").write_text("import time\ntime.sleep(5)\nprint('rmse: 0.05')\n", encoding="utf-8")
        (mat / "case.json").write_text(
            json.dumps({
                "case_id": "ADV-NAN-CONV",
                "paper_parameters": {"alpha": 0.01, "seed": 42},
                "claimed_metrics": {"rmse": 0.05},
                "tolerances": {"rmse": {"abs_tol": 0.005}},
            }),
            encoding="utf-8",
        )
        ap = tmp / "work" / "audit.json"
        assert run_py(INSPECTOR, ["--out", str(ap), "--timeout", "1", "--work-dir", str(tmp / "work")], cwd=tmp).returncode == 0
        aud = json.loads(ap.read_text(encoding="utf-8"))
        assert all(not k.startswith(".") for k in aud["environment_snapshot"]["artifact_hashes"])
        hang_rec = next(r for r in aud["execution_records"] if r["script"] == "cand_hang.py")
        assert hang_rec["timed_out"] is True

        assert run_py(DISCREPANCY, ["--audit-json", str(ap), "--out", str(tmp / "work" / "m.json"), "--build-result", "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        res = json.loads((tmp / "output" / "result.json").read_text(encoding="utf-8"))
        nan_comp = next(c for c in res["result"]["metric_comparisons"] if c["candidate_id"] == "cand_nan.py")
        assert nan_comp["within_tolerance"] is False and nan_comp.get("non_finite_detected") is True
        conv_comp = next(c for c in res["result"]["metric_comparisons"] if c["candidate_id"] == "cand_conv.py")
        assert conv_comp["within_tolerance"] is True and "tolerance_sensitivity" in conv_comp
        assert res["result"]["stability_diagnostics"]["cand_conv.py"]["empirical_convergence_order"] == 2.0
        assert res["status"] == "partial"
        assert run_py(VALIDATOR, ["--case-json", str(mat / "case.json"), "--audit-json", str(ap), "--out-dir", str(tmp / "output"), "--input-dir", str(mat)], cwd=tmp).returncode == 0

        # Regression: strict RFC-8259 JSON (no NaN/Infinity literals), target=0.0 rel_tol bypass, negative/NaN tol, corrupt config, multi-line stdout_tail
        raw_res_txt = (tmp / "output" / "result.json").read_text(encoding="utf-8")
        json.loads(raw_res_txt, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-RFC8259 JSON constant: {c}")))
        sys.path.insert(0, str(SKILL_DIR / "scripts"))
        from check_repro_discrepancy import compute_discrepancy_matrix
        mat_zero = compute_discrepancy_matrix({
            "target_metrics": {"err": 0.0, "loss": 1.0},
            "tolerances": {"err": {"rel_tol": 0.05}, "loss": {"abs_tol": -0.1}},
            "execution_records": [{"script": "s.py", "exit_code": 0, "parsed_json": {"err": 999.0, "loss": 1.0}}],
        })
        assert all(c["within_tolerance"] is False for c in mat_zero["metric_comparisons"])

        # Corrupt config JSON warning + no duplicate case.json warning + multi-line stdout_tail evidence match
        t2 = tmp / "t2"
        (t2 / "input").mkdir(parents=True)
        (t2 / "work").mkdir()
        (t2 / "output").mkdir()
        (t2 / "input" / "case.json").write_text("{corrupt_case", encoding="utf-8")
        (t2 / "input" / "bad_cfg.json").write_text("{corrupt_cfg", encoding="utf-8")
        (t2 / "input" / "solver_ml.py").write_text("print('line1')\nprint('{\"rmse\": 0.05}')\n", encoding="utf-8")
        ap2 = t2 / "work" / "audit.json"
        assert run_py(INSPECTOR, ["--input-dir", str(t2 / "input"), "--work-dir", str(t2 / "work"), "--out", str(ap2)]).returncode == 0
        aud2 = json.loads(ap2.read_text(encoding="utf-8"))
        case_warns = [w for w in aud2["parse_warnings"] if "case.json" in w]
        cfg_warns = [w for w in aud2["parse_warnings"] if "bad_cfg.json" in w]
        assert len(case_warns) == 1 and len(cfg_warns) == 1
        assert run_py(DISCREPANCY, ["--audit-json", str(ap2), "--out", str(t2 / "work" / "m.json"), "--build-result", "--out-dir", str(t2 / "output")]).returncode == 0
        v2 = run_py(VALIDATOR, ["--audit-json", str(ap2), "--out-dir", str(t2 / "output"), "--input-dir", str(t2 / "input")])
        assert v2.returncode == 0
        assert not any("verbatim_excerpt" in w for w in json.loads(v2.stdout)["warnings"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_flexible_discovery_and_missing_case_json()
    test_discrepancy_matrix_contract_and_validator_modes()
    test_per_script_attribution_stochastic_variance_and_clean_success()
    test_helper_skip_split_reconcile_per_script_seed_and_dedup()
    test_nan_divergence_convergence_dotfiles_and_bounded_timeout()
    print("ALL_REPRO_V3_TESTS_PASSED")
