#!/usr/bin/env python3
"""
Verification Suite for methodology-stats-reviewer (challenge-9e7302fd):
  1. Harbor & lean SKILL.md / script line-budget compliance
  2. Empty ./input/.DS_Store fallback to ./materials/
  3. Zero false positives on valid clean statistical tables & clean methods
  4. GRIM, exact p-value, CI-containing-mean, F-df, HARKing, baseline mismatch,
     leakage, batch confounding, pseudoreplication, and CSV recalculations
  5. Symmetric TOP_LEVEL_KEYS, copied contract key rejection, sidecar rejection
"""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECT = SKILL_DIR / "scripts" / "inspect_methodology_stats.py"
AUDIT = SKILL_DIR / "scripts" / "audit_methodology_output.py"


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def make_synthetic_docx(path: Path, paragraphs: list[str]) -> None:
    from xml.sax.saxutils import escape

    body = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


def make_valid_result(case_id: str, fname: str, quote: str) -> dict:
    return {
        "case_id": case_id,
        "result": {
            "summary": {"overall_assessment": "Itemized methodology & statistical review complete."},
            "findings": [
                {
                    "finding_id": "M01",
                    "facet": "statistical_reporting",
                    "method_dimension": "result_reporting",
                    "category": "factual_error",
                    "reporting_gap_type": "reporting_contradiction",
                    "severity": "critical",
                    "severity_rationale": "95% CI spans 1.0 yet claims p = 0.004 on the primary endpoint.",
                    "verification_status": "verified_defect",
                    "location": {
                        "file": fname,
                        "section": "Results",
                        "page": None,
                        "paragraph": 1,
                        "sentence": 1,
                        "locator_string": f"{fname}#P-:Sec:Results:paragraph1:Sent1",
                    },
                    "source_quote": quote,
                    "claim_or_target": "Primary OR and p-value consistency",
                    "judgment_basis": "Wald 95% CI [0.89, 2.15] includes null 1.0, contradicting p = 0.004.",
                    "recommendation": "Re-run logistic regression in Results paragraph 1 and reconcile the 95% CI bounds and exact p-value.",
                    "evidence_ids": ["E01"],
                }
            ],
            "facet_coverage": {
                "factual_verification": "issue_found",
                "citation_support": "checked",
                "method_design": "issue_found",
                "statistical_reporting": "issue_found",
                "argument_chain": "checked",
                "academic_norms": "checked",
                "study_design": "checked",
                "variable_definition": "issue_found",
                "statistical_methods": "issue_found",
                "sample_size_power": "checked",
                "result_reporting": "issue_found",
            },
            "passed_items": [],
            "pending_review_items": [],
            "unchecked_items": [],
        },
        "evidence": [
            {
                "evidence_id": "E01",
                "finding_id": "M01",
                "source_document_id": fname,
                "source_file": fname,
                "locator": f"{fname}#P-:Sec:Results:paragraph1:Sent1",
                "verbatim_excerpt": quote,
                "source_status": "verified_in_input",
            }
        ],
        "status": {"code": "success", "reason": "Full source text and CSV dataset audited."},
        "uncertainties": [],
        "changes": [],
    }


def test_harbor_compliance() -> None:
    files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file() or p.is_symlink())
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total_bytes = 0
    for p in files:
        assert not p.is_symlink(), f"Symlink forbidden: {p}"
        s = p.as_posix()
        assert "__pycache__" not in s and not p.name.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden: {p}"
        b = p.read_text(encoding="utf-8").encode("utf-8")
        assert len(b) <= 500 * 1024, f"File > 500KB: {p}"
        total_bytes += len(b)
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    sm_lines = sm_text.splitlines()
    assert 65 <= len(sm_lines) <= 72, f"SKILL.md line count {len(sm_lines)} outside [65, 72]"
    assert len(sm_text.encode("utf-8")) <= 5200, f"SKILL.md > 5200 bytes ({len(sm_text.encode('utf-8'))})"
    assert "--input-dir /input" not in sm_text and "--case-json /input/case.json" not in sm_text
    fm = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))

    py_files = sorted((SKILL_DIR / "scripts").glob("*.py"))
    total_py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in py_files)
    assert total_py_lines <= 880, f"scripts/*.py total {total_py_lines} > 880L"

    for pyf in py_files:
        tree = ast.parse(pyf.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module.split(".")[0]]
            for top in mods:
                if top in {"__future__", *sys.builtin_module_names}:
                    continue
                spec = importlib.util.find_spec(top)
                assert spec is not None and "site-packages" not in str(spec.origin or ""), f"Non-stdlib import {top}"


def test_empty_input_ds_store_fallback_and_zero_false_positives_on_clean_table() -> None:
    with tempfile.TemporaryDirectory() as td:
        ws = Path(td)
        (ws / "input").mkdir()
        (ws / "input" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
        (ws / "materials").mkdir()
        (ws / "work").mkdir()
        (ws / "output").mkdir()

        clean_txt = (
            "Abstract\nThis randomized controlled trial enrolled N = 20 patients (alpha = 0.05, power = 0.80, effect size d = 0.8).\n\n"
            "Methods\nPre- and post-treatment scores were compared using a paired t-test, and multiple endpoints were adjusted with Benjamini-Hochberg FDR.\n"
            "Feature scaling was performed strictly inside each training fold with no data leakage.\n"
            "Skewed triglycerides (mean 185 +/- 142 mg/dL) were analyzed using the Mann-Whitney U test.\n\n"
            "Results\nPrimary endpoint yielded mean = 15.20 (95% CI: 13.10-17.30), responder rate 14/20 (70.0%), and t(18) = 3.12, p = 0.0059.\n"
        )
        (ws / "materials" / "manuscript.md").write_text(clean_txt, encoding="utf-8")
        (ws / "materials" / "clean.csv").write_text(
            "subject_id,split,batch,group,baseline_age,score\n"
            "S1,train,B1,ctrl,45.0,50.1\nS2,train,B2,ctrl,46.0,50.5\nS3,test,B1,ctrl,44.0,49.8\n"
            "S4,train,B1,treat,45.5,41.0\nS5,train,B2,treat,45.2,41.4\nS6,test,B2,treat,46.1,40.8\n",
            encoding="utf-8",
        )
        (ws / "materials" / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-CLEAN-FALLBACK",
                "materials": ["manuscript.md", "clean.csv"],
                "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            }),
            encoding="utf-8",
        )

        insp_p = ws / "work" / "inspection.json"
        res_p = ws / "output" / "result.json"
        r = run_cli(INSPECT, ["--out", str(insp_p), "--emit-result", str(res_p)], cwd=ws)
        assert r.returncode == 0, r.stderr
        insp = json.loads(insp_p.read_text(encoding="utf-8"))
        assert insp["case_id"] == "SYN-CLEAN-FALLBACK"
        assert insp["status"] == "success"
        assert insp["math_consistency_alerts"] == []
        assert insp["data_leakage_and_batch_cues"] == []
        assert insp["pseudoreplication_and_multiplicity_cues"] == []
        assert insp["baseline_mismatch_cues"] == []
        assert insp["causal_overclaim_cues"] == []
        assert insp["recalculation_checks"]["discrepancies"] == []

        res = json.loads(res_p.read_text(encoding="utf-8"))
        assert res["status"] == {"code": "success", "reason": res["status"]["reason"]}
        assert res["uncertainties"] == []
        assert res["result"]["findings"] == []

        ar = run_cli(AUDIT, ["--inspection-json", str(insp_p), "--out-dir", str(ws / "output")], cwd=ws)
        assert ar.returncode == 0, ar.stdout + ar.stderr
        assert json.loads(ar.stdout)["critical_errors"] == []


def test_inspector_recalculation_leakage_grim_harking_and_guards() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cdir = tmp / "case_v2"
        cdir.mkdir()

        q_res = (
            "Treatment yielded OR = 1.45 (95% CI: 0.89-2.15), p = 0.004 with 12/30 (60.0%) responders and t(45) = 2.8 for N = 30. "
            "On the 5-point Likert item scale (N = 15), mean = 3.45, while t(18) = 0.85, p = 0.004 and mean = 12.5 (95% CI: 14.0-18.0)."
        )
        paper_txt = (
            "Abstract\nThis cross-sectional survey enrolled N = 120 adults and claims screen time causes anxiety.\n\n"
            "Methods\nFeature normalization and SMOTE were applied to the entire dataset before splitting into train and test folds.\n"
            "Pre- and post-treatment scores from the same 15 patients were compared using an independent-samples t-test.\n"
            "Twelve technical replicates per animal were treated as independent observations, and a post-hoc hypothesis was added via HARKing.\n"
            "Smith (2021) argued that caffeine impairs sleep; in the sham placebo control group no shift occurred.\n\n"
            f"Results\n{q_res}\n"
        )
        (cdir / "manuscript.txt").write_text(paper_txt, encoding="utf-8")
        csv_rows = [
            "subject_id,split,batch,group,baseline_age,score,responder",
            "S1,train,B1,ctrl,25.0,10.0,0",
            "S2,train,B1,ctrl,26.0,11.0,0",
            "S3,train,B1,ctrl,25.5,10.5,0",
            "S1,test,B2,treat,60.0,10.8,1",
            "S4,test,B2,treat,62.0,11.1,0",
            "S5,test,B2,treat,61.0,10.7,0",
        ]
        (cdir / "data.csv").write_text("\n".join(csv_rows) + "\n", encoding="utf-8")
        (cdir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-METH-V2",
                "materials": ["manuscript.txt", "data.csv"],
                "output_contract": {"result_json": {"type": "path", "value": "result.json", "required": True}},
            }),
            encoding="utf-8",
        )
        insp_p = tmp / "work" / "inspection.json"
        r = run_cli(INSPECT, ["--case-json", str(cdir / "case.json"), "--out", str(insp_p)])
        assert r.returncode == 0, r.stderr
        insp = json.loads(insp_p.read_text(encoding="utf-8"))

        alert_types = {a["alert_type"] for a in insp["math_consistency_alerts"]}
        assert {
            "CI_CROSSES_NULL_WITH_SIG_P",
            "PERCENTAGE_ARITHMETIC_MISMATCH",
            "DF_SAMPLE_SIZE_MISMATCH",
            "GRIM_INCONSISTENCY",
            "EXACT_P_VALUE_MISMATCH",
            "ESTIMATE_OUTSIDE_CI",
        }.issubset(alert_types), alert_types
        assert len(insp["data_leakage_and_batch_cues"]) >= 1
        assert len(insp["pseudoreplication_and_multiplicity_cues"]) >= 2
        assert len(insp["causal_overclaim_cues"]) >= 1
        guard_types = {gt for g in insp["attribution_and_control_guards"] for gt in g["guard_types"]}
        assert {"third_party_viewpoint", "experimental_control"}.issubset(guard_types)

        disc_types = {d["type"] for d in insp["recalculation_checks"]["discrepancies"]}
        assert {
            "TABULAR_TRAIN_TEST_SUBJECT_LEAKAGE",
            "TABULAR_COMPLETE_BATCH_CONFOUNDING",
            "TABULAR_BASELINE_IMBALANCE",
            "RECALCULATED_P_CONTRADICTS_CLAIMED_SIG",
        }.issubset(disc_types), disc_types

        # Verify DOCX + missing case.json resilience
        ws = tmp / "no_case_ws"
        (ws / "input").mkdir(parents=True)
        (ws / "output").mkdir(parents=True)
        make_synthetic_docx(ws / "input" / "draft.docx", ["Results", q_res])
        r2 = run_cli(INSPECT, [], cwd=ws)
        assert r2.returncode == 0, r2.stderr
        insp2 = json.loads((ws / "work" / "inspection.json").read_text(encoding="utf-8"))
        assert insp2["case_json_status"] == "missing"
        assert insp2["coverage_inventory"]["materials_count"] == 1

        # Non-deadlocking audit test: critical -> exit 1, advisory -> exit 0 + warnings[]
        out_dir = tmp / "out"
        out_dir.mkdir()
        valid = make_valid_result("SYN-METH-V2", "manuscript.txt", q_res)
        (out_dir / "result.json").write_text(json.dumps(valid, ensure_ascii=False, indent=2), encoding="utf-8")
        ar_ok = run_cli(AUDIT, ["--case-json", str(cdir / "case.json"), "--inspection-json", str(insp_p), "--out-dir", str(out_dir)])
        assert ar_ok.returncode == 0, ar_ok.stdout
        assert json.loads(ar_ok.stdout)["critical_errors"] == []

        def run_mut(tag: str, mutator) -> tuple[int, dict]:
            nd = tmp / f"mut_{tag}"
            shutil.copytree(out_dir, nd)
            obj = copy.deepcopy(valid)
            mutator(obj)
            (nd / "result.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
            res = run_cli(AUDIT, ["--case-json", str(cdir / "case.json"), "--inspection-json", str(insp_p), "--out-dir", str(nd)])
            return res.returncode, json.loads(res.stdout)

        rc, rep = run_mut("bad_id", lambda d: d.__setitem__("case_id", "WRONG"))
        assert rc == 1 and any("CASE_ID_MISMATCH" in e for e in rep["critical_errors"])
        rc, rep = run_mut("todo", lambda d: d["result"]["findings"][0].__setitem__("recommendation", "TODO finish"))
        assert rc == 1 and any("UNREPLACED_PLACEHOLDER" in e for e in rep["critical_errors"])
        rc, rep = run_mut("empty_res", lambda d: d.__setitem__("result", {}))
        assert rc == 1 and any("EMPTY_RESULT_DELIVERABLE" in e for e in rep["critical_errors"])
        rc, rep = run_mut("copied_contract", lambda d: d.__setitem__("result_json", {"type": "path", "value": "result.json"}))
        assert rc == 1 and any("COPIED_OUTPUT_CONTRACT_PATH_KEY" in e for e in rep["critical_errors"])

        # Sidecar rejection
        nd_side = tmp / "mut_sidecar"
        shutil.copytree(out_dir, nd_side)
        (nd_side / "extra_sidecar.md").write_text("junk", encoding="utf-8")
        res_side = run_cli(AUDIT, ["--case-json", str(cdir / "case.json"), "--inspection-json", str(insp_p), "--out-dir", str(nd_side)])
        assert res_side.returncode == 1 and any("UNREQUESTED_SIDECAR_FILE" in e for e in json.loads(res_side.stdout)["critical_errors"])

        # Advisory diagnostics MUST NOT exit 1
        rc, rep = run_mut("adv_vague", lambda d: d["result"]["findings"][0].__setitem__("recommendation", "建议修改"))
        assert rc == 0 and rep["critical_errors"] == [] and any("VAGUE_OR_EMPTY_RECOMMENDATION" in w for w in rep["warnings"])
        rc, rep = run_mut("adv_crit", lambda d: d["result"]["findings"][0].update({"category": "advisory", "severity": "critical"}))
        assert rc == 0 and rep["critical_errors"] == [] and any("ADVISORY_CANNOT_BE_CRITICAL" in w for w in rep["warnings"])
        rc, rep = run_mut("adv_not_rep", lambda d: d["result"]["findings"][0].update({"reporting_gap_type": "not_reported", "category": "factual_error"}))
        assert rc == 0 and rep["critical_errors"] == [] and any("NOT_REPORTED_MISLABELED_AS_ERROR" in w for w in rep["warnings"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_empty_input_ds_store_fallback_and_zero_false_positives_on_clean_table()
    test_inspector_recalculation_leakage_grim_harking_and_guards()
    print("ALL challenge-9e7302fd TESTS PASSED")
