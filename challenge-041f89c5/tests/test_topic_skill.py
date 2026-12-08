#!/usr/bin/env python3
"""
V2 unit, negative integrity, non-deadlocking validator, and Harbor compliance tests
for challenge-041f89c5.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_topic_skill.py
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
    total_bytes = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024
    stext = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    slines = stext.splitlines()
    assert 65 <= len(slines) <= 90, f"SKILL.md lines={len(slines)}"
    assert len(stext.encode("utf-8")) <= 6500, f"SKILL.md bytes={len(stext.encode('utf-8'))}"
    assert re.match(r"^---\n.*name:.*\n---", "\n".join(slines), re.DOTALL)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0] == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-041f89c5"


def test_rubric_scorer_contract_and_non_deadlocking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TOPIC-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "topic audit",
                "result_json": {"type": "path", "required": True, "value": "result.json"},
            },
            "constraints": {"data": "DS-A verified", "experimental_setup": "Cycle protocol verified"},
            "prior_works": [
                {"work_id": "PW1", "title": "Synthetic Linear Drift Baseline", "task": "Impedance forecasting", "method": "Ridge", "dataset": "DS-A", "evaluation_metric": "RMSE", "key_finding": "Linear Ridge degrades past 100 cycles."},
                {"work_id": "PW2", "title": "Synthetic GNN Battery Model", "task": "Battery forecasting", "method": "Temporal GNN", "dataset": "DS-B", "evaluation_metric": "MAE", "key_finding": "GNN lowers MAE on battery cells."},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")

        audit_path = work_dir / "topic_audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(
            SCORER,
            ["--audit-json", str(audit_path), "--out", str(work_dir / "rubric.json"), "--build-result", "--out-dir", str(out_dir)],
        ).returncode == 0

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "SYN-TOPIC-V2"
        assert "deliverable" in res
        assert "rubric_scores" in res["result"]
        assert res["result"]["prior_work_matrix"][1]["comparability_status"] == "incomparable"

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []

        # Advisory warning checks MUST NOT deadlock (exit 0)
        warn_res = json.loads(json.dumps(res))
        warn_res["status_reason"] = "100% globally novel; nobody has ever studied this."
        warn_res["result"]["question_formulation"]["falsification_condition"] = ""
        (out_dir / "result.json").write_text(json.dumps(warn_res, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 2

        # Critical failure checks MUST fail (exit 1)
        bad_res = json.loads(json.dumps(res))
        bad_res["case_id"] = "BAD"
        (out_dir / "result.json").write_text(json.dumps(bad_res, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1


def test_missing_case_json_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "proposal.md").write_text("Evaluate catalyst membrane surrogate modeling feasibility.\n", encoding="utf-8")
        assert run_py(AUDITOR, ["--out", str(tmp / "work" / "audit.json")], cwd=tmp).returncode == 0
        assert run_py(SCORER, ["--audit-json", str(tmp / "work" / "audit.json"), "--out", str(tmp / "work" / "rubric.json"), "--build-result", "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output"), "--input-dir", str(tmp / "input")], cwd=tmp).returncode == 0


def test_overclaim_guard_and_4axis_decomposition() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        case_payload = {
            "case_id": "SYN-OVERCLAIM-V21",
            "output_contract": {"case_id": "preserve", "deliverable": "audit"},
            "proposal": {
                "subject": "Irregular-sampling temporal transformer for sepsis prediction on MIMIC-IV",
                "method": "Temporal transformer with irregular time-decay attention",
                "dataset": "MIMIC-IV",
                "expected_claim": "First-in-class 0.89 AUROC 6h before sepsis onset",
                "falsification_condition": "Falsified if AUROC <= 0.86",
            },
            "constraints": {
                "data": {"status": "verified_in_input", "detail": "MIMIC-IV ready"},
                "time_window": {"status": "missing_or_blocked", "detail": "IRB pending"},
            },
            "prior_works": [
                {
                    "work_id": "PW1",
                    "title": "Irregularly Sampled Temporal Transformer for Sepsis Prediction on MIMIC-IV",
                    "task": "Sepsis prediction",
                    "method": "Temporal Transformer with continuous time-decay attention",
                    "dataset": "MIMIC-IV",
                    "evaluation_metric": "AUROC",
                    "key_finding": "Achieves 0.89 AUROC 6h prior to sepsis onset.",
                }
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        audit_path = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(SCORER, ["--audit-json", str(audit_path), "--out", str(work_dir / "rubric.json"), "--build-result", "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        body = res["result"]
        assert body["novelty_inflation_guard"]["overclaim_guard_triggered"] is True
        assert body["rubric_scores"]["novelty_score"] <= 40
        assert all(k in body["novelty_decomposition"] for k in ("problem", "method", "data", "scale"))
        assert len(body["risk_feasibility_tradeoff_matrix"]) >= 5
        assert body["rubric_scores"]["overall_recommendation"] == "revise_scope"


def test_prose_extraction_3axis_and_counter_evidence() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "SYN-PROSE-V22",
            "output_contract": {"case_id": "preserve", "deliverable": "audit"},
        }), encoding="utf-8")
        (in_dir / "task.md").write_text(
            "# Research Topic Proposal: Cross-Hospital AMR Forecasting\n\n"
            "We propose evaluating a federated differential-privacy graph neural network on cross-hospital patient-transfer graphs for antimicrobial resistance (AMR) prediction across four regional medical centers. "
            "In this study, the independent intervention varies epsilon (1.0 to 4.0) while measuring cross-site AUPRC and MIA AUC as dependent outcomes. "
            "The proposal claims our federated DP-GNN will achieve at least 0.86 AUPRC at epsilon <= 2.0. "
            "Note that the current draft does not specify an external matched baseline model. "
            "The hypothesis will be falsified if AUPRC drops below 0.80 at epsilon = 2.0.\n\n"
            "EHR transfer snapshots are staged locally, and two RTX 4090 GPUs are allocated for the 6-week pilot window. "
            "However, prospective deployment requires IRB approval that is currently pending/blocked, and the team assumes external engineering support will be available.\n",
            encoding="utf-8",
        )
        (in_dir / "prior.jsonl").write_text(
            json.dumps({
                "work_id": "PW-A",
                "title": "Federated Privacy-Preserving Graph Neural Networks for Multi-Hospital Antimicrobial Resistance Forecasting",
                "task": "Cross-hospital AMR prediction",
                "method": "Federated GNN with Renyi differential privacy on patient-transfer graphs",
                "dataset": "4-Hospital Regional EHR Transfer Cohort",
                "evaluation_metric": "AUPRC",
                "key_finding": "Achieves 0.85 AUPRC at epsilon=2.0 across four hospitals.",
            }) + "\n" +
            json.dumps({
                "work_id": "PW-B",
                "title": "Privacy-Utility Degradation in Rare-Strain Surveillance",
                "task": "Cross-hospital AMR prediction",
                "method": "DP federated baselines",
                "dataset": "Multi-Center EHR AMR Benchmark",
                "evaluation_metric": "AUPRC",
                "key_finding": "Degrades rare-strain AUPRC by 18% at epsilon <= 2.5, contradicting lossless utility claims.",
            }) + "\n",
            encoding="utf-8",
        )

        audit_path = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        assert run_py(SCORER, ["--audit-json", str(audit_path), "--out", str(work_dir / "rubric.json"), "--build-result", "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        b = res["result"]
        assert b["question_formulation"]["comparison_baseline"].startswith("UNSPECIFIED_IN_PROPOSAL")
        assert "0.80" in b["question_formulation"]["falsification_condition"]
        prereqs = b["feasibility_audit"]["prerequisites"]
        assert prereqs["time_window"]["status"] == "verified_in_input"
        assert prereqs["team_capability"]["status"] == "explicit_assumption"
        assert prereqs["experimental_setup"]["status"] == "missing_or_blocked"
        assert b["novelty_inflation_guard"]["overclaim_guard_triggered"] is True
        assert all(k in b["competitor_overlap_analysis"][0] for k in ("similarity", "method_overlap", "differentiator", "verbatim_prior_excerpt"))
        assert all(k in b["rubric_scores"] for k in ("novelty_score", "technical_feasibility_score", "impact_score", "rubric_anchors"))
        assert len(b["counter_evidence_flags"]) >= 1
        assert any(f["flag_id"] == "AV-BASELINE" for f in b["assumption_vulnerability_flags"])
        assert len(b["comparative_ranking"]) >= 1


def test_prose_missing_baseline_eis_and_10hz_assumption() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "SYN-EIS-W5",
            "output_contract": {"case_id": "preserve", "deliverable": "audit"},
            "constraints": {
                "data": {"status": "verified_in_input", "detail": "LFP-Cycle-500 staged."},
                "compute": {"status": "verified_in_input", "detail": "2x A100 allocated."},
                "time_window": {"status": "verified_in_input", "detail": "6-week window approved."},
                "team_capability": {"status": "verified_in_input", "detail": "Electrochemist assigned."},
            },
        }), encoding="utf-8")
        (in_dir / "proposal.md").write_text(
            "# Research Topic Proposal: GNN Surrogate on EIS Spectra for Battery Cycling Stability\n\n"
            "We propose building a GNN over raw EIS Nyquist spectra to predict lithium-ion battery cycling stability across 500 charge-discharge cycles on LFP-Cycle-500.\n"
            "The proposal claims monotonic gain in cycling stability prediction accuracy across all aging regimes and C-rates.\n"
            "The hypothesis will be falsified if cycle-life RMSE exceeds 25 cycles on held-out high-rate cells.\n"
            "The experimental setup assumes 10 Hz sampling suffices for capturing high-frequency SEI impedance arcs during fast charging.\n",
            encoding="utf-8",
        )
        (in_dir / "literature.csv").write_text(
            "work_id,title,year,task,method,dataset,evaluation_metric,key_finding\n"
            "Prior-A,Graph Neural Network Modeling of Electrochemical Impedance Spectroscopy for Battery Cycling Stability,2024,Battery cycling stability prediction,Graph Neural Network on Electrochemical Impedance Spectroscopy,LFP-Cycle-500,RMSE (cycles),Graph Neural Network on Electrochemical Impedance Spectroscopy achieves 18-cycle RMSE on LFP-Cycle-500 cycling stability.\n"
            "Prior-B,Limits of Impedance Surrogates Under Fast-Charge Aging,2024,Battery cycling stability prediction,CNN on Nyquist Spectra,LFP-Cycle-500,RMSE (cycles),Prior-B shows negative gain (-12% accuracy) on cycling stability at 4C fast charging when EIS sampling is below 100 Hz.\n",
            encoding="utf-8",
        )

        audit_path = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        aud = json.loads(audit_path.read_text(encoding="utf-8"))
        assert aud["proposal_fields"].get("dataset") == "LFP-Cycle-500"
        assert "10 Hz" in str(aud["declared_constraints"].get("experimental_setup", ""))

        assert run_py(SCORER, ["--audit-json", str(audit_path), "--out", str(work_dir / "rubric.json"), "--build-result", "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        b = res["result"]
        assert b["question_formulation"]["comparison_baseline"] == "UNSPECIFIED_IN_PROPOSAL"
        assert b["feasibility_audit"]["prerequisites"]["experimental_setup"]["status"] == "explicit_assumption"
        assert "10 Hz" in b["feasibility_audit"]["prerequisites"]["experimental_setup"]["detail"]
        assert b["novelty_inflation_guard"]["overclaim_guard_triggered"] is True
        assert "Prior-A" in b["novelty_inflation_guard"]["triggering_work_ids"]
        assert any(f["flag_id"] == "AV-BASELINE" for f in b["assumption_vulnerability_flags"])
        assert any("Prior-B" in f["work_id"] for f in b["counter_evidence_flags"])
        assert any(u.get("issue_type") == "missing_comparison_baseline" for u in res["uncertainties"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_rubric_scorer_contract_and_non_deadlocking()
    test_missing_case_json_discovery()
    test_overclaim_guard_and_4axis_decomposition()
    test_prose_extraction_3axis_and_counter_evidence()
    test_prose_missing_baseline_eis_and_10hz_assumption()
    print("ALL_TOPIC_V2_TESTS_PASSED")
