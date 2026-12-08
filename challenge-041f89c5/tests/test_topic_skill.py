#!/usr/bin/env python3
"""
Unit, negative integrity, non-deadlocking validator, and domain checks
for challenge-041f89c5.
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
SCORER = SKILL_DIR / "scripts" / "score_topic_rubric.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_topic_output.py"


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
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        assert f.stat().st_size <= 500 * 1024
    sm_txt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    slines = sm_txt.splitlines()
    assert 65 <= len(slines) <= 74, f"SKILL.md lines={len(slines)}"
    assert len(sm_txt.encode("utf-8")) <= 5400, f"SKILL.md bytes={len(sm_txt.encode('utf-8'))}"
    assert re.match(r"^---\n.*name:.*\n---", sm_txt, re.DOTALL)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-041f89c5")


def test_clean_case_symmetry_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TOPIC-CLEAN",
            "output_contract": {"case_id": "preserve", "deliverable": "topic audit", "result_json": {"type": "path", "required": True, "value": "result.json"}},
            "proposal": {
                "subject": "Electrochemical Impedance Spectroscopy (EIS) conformal surrogate for solid-state cells",
                "problem": "Predict charge-transfer resistance",
                "method": "Conformal equivariant graph diffusion",
                "dataset": "EIS-Lab-5K",
                "scale": "5,000 cells",
                "expected_claim": "MAE < 0.15 ohm*cm2",
                "falsification_condition": "Refuted if MAE >= 0.22 ohm*cm2 or coverage < 0.85",
            },
            "constraints": {k: {"status": "verified_in_input", "detail": f"{k} staged"} for k in ("data", "compute", "experimental_setup", "time_window", "team_capability")},
            "prior_works": [
                {"work_id": "PW1", "title": "Linear Drift Baseline", "task": "Impedance forecasting", "method": "Ridge", "dataset": "DS-A", "evaluation_metric": "RMSE", "key_finding": "Linear Ridge degrades past 100 cycles, contradicting Prior-B."},
                {"work_id": "Prior-B", "title": "NegativeEIS Failure Study", "task": "Impedance forecasting", "method": "MLP", "dataset": "DS-B", "evaluation_metric": "RMSE", "key_finding": "High-frequency EIS noise causes variance collapse."},
                {"work_id": "PW3", "title": "Mechanical Modulus RF", "task": "Shear modulus", "method": "Random Forest", "dataset": "DS-C", "evaluation_metric": "R2", "key_finding": "R2=0.91"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")

        audit_path = work_dir / "topic_audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(SCORER, ["--audit-json", str(audit_path), "--out", str(work_dir / "rubric.json"), "--build-result", "--out-dir", str(out_dir)]).returncode == 0

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "SYN-TOPIC-CLEAN"
        assert res["status"] == "success" and res["uncertainties"] == []
        body = res["result"]
        assert body["prior_work_matrix"][1]["comparability_status"] == "partially_comparable"
        assert body["prior_work_matrix"][2]["comparability_status"] == "incomparable"
        assert all(k in body["novelty_decomposition"] for k in ("problem", "method", "data", "scale"))
        assert "0.22" in body["question_formulation"]["falsification_condition"]
        assert any(a["acronym"] == "EIS" and "Electrochemical Impedance Spectroscopy" in a["local_definition"] for a in body["acronym_isolation"])
        assert any("Prior-B" in json.dumps(c) for c in body["conflicting_evidence"])

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0 and json.loads(vp.stdout)["critical_errors"] == []

        bad_res = json.loads(json.dumps(res))
        bad_res["case_id"] = "BAD"
        (out_dir / "result.json").write_text(json.dumps(bad_res), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1


def test_overclaim_dedup_and_resilient_materials_fallback() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "materials").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "materials" / "proposal.md").write_text(
            "Target: Irregular-sampling temporal transformer for sepsis prediction on MIMIC-IV\n"
            "Hypothesis: First-in-class transformer achieves 0.89 AUROC\n"
            "Falsification: Refuted if AUROC <= 0.87\n"
            "Note: Does not specify an external matched baseline.\n",
            encoding="utf-8",
        )
        (tmp / "materials" / "refs.csv").write_text(
            "work_id,title,year,task,method,dataset,evaluation_metric,key_finding\n"
            "PW-1,Irregularly Sampled Temporal Transformer for Sepsis Prediction on MIMIC-IV,2024,Sepsis,Temporal transformer with time-decay attention,MIMIC-IV,AUROC,Achieves 0.89 AUROC.\n"
            "PW-1-DUP,Irregularly Sampled Temporal Transformer for Sepsis Prediction on MIMIC-IV,2024,Sepsis,Temporal transformer with time-decay attention,MIMIC-IV,AUROC,Achieves 0.89 AUROC.\n",
            encoding="utf-8",
        )
        assert run_py(AUDITOR, ["--out", str(tmp / "work" / "audit.json")], cwd=tmp).returncode == 0
        assert run_py(SCORER, ["--audit-json", str(tmp / "work" / "audit.json"), "--out", str(tmp / "work" / "rubric.json"), "--build-result", "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        res = json.loads((tmp / "output" / "result.json").read_text(encoding="utf-8"))
        assert len(res["result"]["prior_work_matrix"]) == 1
        assert res["result"]["novelty_inflation_guard"]["overclaim_guard_triggered"] is True
        assert res["result"]["rubric_scores"]["novelty_score"] <= 45
        assert res["status"] == "partial"
        assert "fallback_rule" in res["result"]["question_formulation"]["comparison_baseline"]
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output"), "--input-dir", str(tmp / "materials")], cwd=tmp).returncode == 0


def test_w11_blind_sim_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir(); work_dir.mkdir(); out_dir.mkdir()
        (in_dir / "task.md").write_text(
            "Proposal uses Electrochemical Impedance Spectroscopy (EIS) on CALCE-CS2 with RMSE.\n"
            "External corpus mentions Enterprise Information System (EIS) and Equipment Interface System (EIS).\n",
            encoding="utf-8",
        )
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "W11-REG-041F",
            "output_contract": {"result.json": {"type": "path", "value": "result.json", "required": True}},
            "proposal": {
                "subject": "First-ever dual-branch temporal convolution with EIS for lithium-ion cell state-of-health estimation",
                "problem": "Capacity fade estimation under dynamic load profiles",
                "method": "Dual-branch temporal convolutional network fusing frequency-domain EIS spectra",
                "dataset": "CALCE-CS2",
                "scale": "48 cells",
                "key_variables": "EIS spectra vs SOH RMSE (%)",
                "comparison_baseline": "",
                "expected_claim": "First-ever approach achieves 0.019 RMSE on CALCE-CS2.",
                "falsification_condition": "Refuted if RMSE > 0.030.",
            },
            "constraints": {"data": {"status": "verified_in_input", "detail": "ok"}, "compute": {"status": "verified_in_input", "detail": "ok"}},
            "prior_works": [
                {"work_id": "PW-001", "title": "Two-stream 1D-CNN integrating electrochemical impedance spectroscopy for Li-ion battery SOH", "year": 2024, "task": "Battery state-of-health estimation", "method": "Two-stream 1D convolutional neural network over electrochemical impedance spectroscopy", "dataset": "NASA-PCoE", "evaluation_metric": "MAPE", "key_finding": "Two-stream 1D-CNN achieves 0.019 RMSE and 1.4% MAPE on battery SOH."},
                {"work_id": "PW-004", "title": "EIS Feature Gating", "year": 2022, "task": "Battery state-of-health estimation", "method": "EIS gating", "dataset": "CALCE-CS2", "evaluation_metric": "RMSE", "key_finding": "Adding EIS features does not improve prediction error compared to simpler thermal models."},
            ],
        }), encoding="utf-8")
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(work_dir / "audit.json")]).returncode == 0
        assert run_py(SCORER, ["--audit-json", str(work_dir / "audit.json"), "--out", str(work_dir / "rubric.json"), "--build-result", "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        body = res["result"]
        assert body["novelty_inflation_guard"]["overclaim_guard_triggered"] is True
        assert body["rubric_scores"]["novelty_score"] <= 45
        assert body["prior_work_matrix"][0]["comparability_status"] == "partially_comparable"
        assert any(c["work_id"] == "PW-004" and c["evidence_role"] == "negative_or_counter_evidence" for c in body["conflicting_evidence"])
        eis = next(a for a in body["acronym_isolation"] if a["acronym"] == "EIS")
        assert len(eis["local_definitions"]) == 3 and eis["ambiguous_in_corpus"] is True
        assert any(u["issue_type"] == "missing_matched_baseline" for u in res["uncertainties"]) and res["status"] == "partial"


if __name__ == "__main__":
    test_harbor_compliance()
    test_clean_case_symmetry_and_validator()
    test_overclaim_dedup_and_resilient_materials_fallback()
    test_w11_blind_sim_regressions()
    print("ALL_TOPIC_V2_TESTS_PASSED")
