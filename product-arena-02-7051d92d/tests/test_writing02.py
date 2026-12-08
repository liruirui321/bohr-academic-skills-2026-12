#!/usr/bin/env python3
"""
V2.0.0 Unit, critical-gate, advisory-diagnostic, dynamic-contract, and Harbor compliance tests
for product-arena-02-7051d92d (Writing 02).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing02.py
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
AUDITOR = SKILL_DIR / "scripts" / "audit_manuscript_polish.py"
BUILDER = SKILL_DIR / "scripts" / "build_polish_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_polish_output.py"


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
    assert len(sm.encode("utf-8")) <= 5800, f"SKILL.md too large: {len(sm.encode('utf-8'))} bytes"
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-02-7051d92d"]


def test_auto_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "draft.md").write_text("This preliminary result may suggest a 12.5% gain (P = 0.03).", encoding="utf-8")
        (tmp / "work" / "polished_manuscript.md").write_text("This preliminary result may suggest a 12.5% gain (P = 0.03).", encoding="utf-8")

        assert run_py(AUDITOR, [], cwd=tmp).returncode == 0
        assert run_py(BUILDER, [], cwd=tmp).returncode == 0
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
                    "case_id": "SYN-W02-CASE",
                    "output_contract": {
                        "case_id": "preserve",
                        "deliverable": {"type": "object", "required": True},
                        "custom_polish_tag": "dynamic contract field",
                        "polished_file": {"type": "path", "value": "custom_polished.md"},
                    },
                }
            ),
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("Polish draft minimally, preserve hedge strength and glossary consistency.", encoding="utf-8")
        (in_dir / "materials" / "draft.md").write_text(
            "With the rapid development of RNAseq, it have been widely used in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}. "
            "These preliminary RNA-Seq results may suggest an association, although not all subgroups responded. "
            "[LOCKED] All samples were stored at -80 °C.",
            encoding="utf-8",
        )

        audit_path = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)]).returncode == 0
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["term_variants_detected"][0]["stem"] == "rnaseq"

        polished_path = work_dir / "polished.md"
        polished_path.write_text(
            "RNA sequencing (RNA-seq) has been widely applied in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}. "
            "These preliminary RNA-seq results may suggest an association, although not all subgroups responded. "
            "[LOCKED] All samples were stored at -80 °C.",
            encoding="utf-8",
        )
        meta_path = work_dir / "meta.json"
        meta_path.write_text(
            json.dumps(
                {
                    "glossary": [{"canonical_term": "RNA-seq", "acronym": "RNA-seq", "variants_replaced": ["RNAseq", "RNA-Seq"]}],
                    "change_log": [
                        {
                            "sentence_id": "S001",
                            "original": "With the rapid development of RNAseq, it have been widely used in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}.",
                            "revised": "RNA sequencing (RNA-seq) has been widely applied in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}.",
                            "edit_type": "chinglish_fix",
                            "reason": "Fixed Chinglish opener, grammar, acronym expansion, and canonical RNA-seq term.",
                            "strength_preserved": True,
                        },
                        {
                            "sentence_id": "S002",
                            "original": "These preliminary RNA-Seq results may suggest an association, although not all subgroups responded.",
                            "revised": "These preliminary RNA-seq results may suggest an association, although not all subgroups responded.",
                            "edit_type": "terminology",
                            "reason": "Unified RNA-seq casing while keeping 'may suggest' and 'not all' intact.",
                            "strength_preserved": True,
                        },
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        assert run_py(BUILDER, ["--case-json", str(case_json), "--audit", str(audit_path), "--polished", str(polished_path), "--meta", str(meta_path), "--out-dir", str(out_dir)]).returncode == 0
        assert (out_dir / "custom_polished.md").exists()
        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "custom_polish_tag" in valid_res
        assert valid_res["conservation_diff"]["all_invariants_conserved"] is True

        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--audit", str(audit_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr
        assert json.loads(pos.stdout)["strict_fidelity_passed"] is True

        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--audit", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical negative '{name}' unexpectedly exited 0: {v.stdout}"

        def expect_advisory_warning(name: str, mutator, substr: str) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--audit", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Advisory negative '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing advisory warning '{substr}' in {rep['warnings']}"

        # Critical failures (exit 1)
        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_critical_fail("C2_empty_deliverable", lambda d: (d["deliverable"].__setitem__("text", ""), d.get("result", {}).__setitem__("text", "") if isinstance(d.get("result"), dict) else None))
        expect_critical_fail("C3_placeholder_tbd", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTBD check later."))

        # Advisory diagnostics (non-deadlocking exit 0 + warnings)
        expect_advisory_warning("W1_dropped_number", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("0.015", "0.05")), "0.015")
        expect_advisory_warning("W2_dropped_latex_cite", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("\\cite{lee2024}", "")), "citation")
        expect_advisory_warning("W3_broken_locked_span", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("-80 °C", "-20 °C")), "locked")
        expect_advisory_warning("W4_epistemic_escalation", lambda d: d["change_log"][1].__setitem__("revised", "These preliminary RNA-seq results definitively prove an association, although not all subgroups responded."), "escalation")
        expect_advisory_warning("W5_dropped_negation", lambda d: d["change_log"][1].__setitem__("revised", "These preliminary RNA-seq results may suggest an association across all subgroups."), "negation")
        expect_advisory_warning("W6_unnormalized_term", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("RNA-seq results", "RNA-Seq results")), "variant")
        expect_advisory_warning("W7_residual_hype", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + " This is a groundbreaking study."), "hype")
        expect_advisory_warning("W8_empty_change_log", lambda d: d.__setitem__("change_log", []), "change_log")

        print("ALL product-arena-02-7051d92d V2 TESTS PASSED (Harbor + Auto-Discovery + Dynamic Contract + 3 Critical + 8 Advisory)")


def test_surgical_noop_causal_overclaim_and_glossary_conflicts() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "case.json").write_text(json.dumps({"case_id": "PA02-UNIT-ADV"}), encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "In order to evaluate efficacy, this study demonstrate a effective protocol between 20 to 40 mg/dL (P = 0.015). "
            "In preliminary subgroup analysis, the treatment was associated with higher survival (HR = 0.68, 95% CI 0.51-0.90), "
            "while overall mortality difference was not statistically significant and showed no benefit in controls.",
            encoding="utf-8",
        )

        audit_p = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_p)]).returncode == 0
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        assert audit["status"] == "success"
        assert audit["sentences"][0]["clean_no_op"] is False
        assert audit["sentences"][1]["clean_no_op"] is True

        # Omit --polished/--meta to test deterministic surgical fallback + no-op protection on S002
        assert run_py(BUILDER, ["--case-json", str(in_dir / "case.json"), "--audit", str(audit_p), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        polished = res["deliverable"]["text"]
        assert "To evaluate efficacy, this study demonstrates an effective protocol between 20 and 40 mg/dL (P = 0.015)." in polished
        assert res["change_log"][1]["edit_type"] == "keep_as_is"
        assert res["conservation_diff"]["all_invariants_conserved"] is True

        # Adversarial: causal overclaim on moderate sentence + dropping 'not statistically significant' + cosmetic churn on clean S002
        adv = json.loads(json.dumps(res))
        adv["change_log"][1]["revised"] = "In subgroup analysis, the treatment definitively causes higher survival, while overall mortality difference was statistically significant."
        (out_dir / "result.json").write_text(json.dumps(adv, ensure_ascii=False), encoding="utf-8")
        v_adv = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--audit", str(audit_p), "--out-dir", str(out_dir)])
        assert v_adv.returncode == 0
        w_blob = " | ".join(json.loads(v_adv.stdout)["warnings"]).lower()
        assert "escalation" in w_blob
        assert "negation" in w_blob
        assert "cosmetic rewrite" in w_blob

        # Glossary conflict triggers partial + uncertainties
        (in_dir / "glossary_a.md").write_text("RNAseq -> RNA-seq\n", encoding="utf-8")
        (in_dir / "glossary_b.md").write_text("RNAseq -> RNA-Seq\n", encoding="utf-8")
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_p)]).returncode == 0
        audit_c = json.loads(audit_p.read_text(encoding="utf-8"))
        assert audit_c["status"] == "partial"
        assert len(audit_c["glossary_conflicts"]) == 1


def test_w8_regressions_unit_pm_sentence_cap_and_exploratory_escalation() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "case.json").write_text(json.dumps({"case_id": "PA02-W8-REG"}), encoding="utf-8")
        (in_dir / "draft.md").write_text(
            "High-throughput screening identified two candidates (n = 48).\n"
            "In addition, high-throughput validation was performed across three cohorts.\n"
            "This exploratory study showed a correlation between lactate (1.8 ± 0.5 mmol/L) and outcome (95% CI: 0.72-1.23).\n",
            encoding="utf-8",
        )
        audit_p = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_p)]).returncode == 0
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        assert audit["term_variants_detected"] == []
        assert all(s["clean_no_op"] is True for s in audit["sentences"])
        assert "95% CI: 0.72-1.23" in audit["protected_invariants"]["numbers_and_units"]

        assert run_py(BUILDER, ["--case-json", str(in_dir / "case.json"), "--audit", str(audit_p), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "In addition, high-throughput validation" in res["deliverable"]["text"]

        # Mutate ± -> to, mmol/L -> mg/L, 95% -> 95, exploratory correlation -> definitively proves causes
        mut = json.loads(json.dumps(res))
        mut["deliverable"]["text"] = mut["deliverable"]["text"].replace("1.8 ± 0.5 mmol/L", "1.8 to 0.5 mg/L").replace("95% CI: 0.72-1.23", "95 CI: 0.72-1.23")
        mut["change_log"][2]["revised"] = "This study definitively proves that lactate (1.8 to 0.5 mg/L) causes outcome (95 CI: 0.72-1.23)."
        (out_dir / "result.json").write_text(json.dumps(mut, ensure_ascii=False), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--audit", str(audit_p), "--out-dir", str(out_dir)])
        assert vp.returncode == 0
        warnings = json.loads(vp.stdout)["warnings"]
        w_blob = " | ".join(warnings).lower()
        assert "1.8 ± 0.5 mmol/l" in w_blob
        assert "95% ci: 0.72-1.23" in w_blob
        assert "escalation" in w_blob


if __name__ == "__main__":
    test_harbor_compliance()
    test_auto_discovery_and_missing_case_json()
    test_positive_dynamic_contract_and_diagnostics()
    test_surgical_noop_causal_overclaim_and_glossary_conflicts()
    test_w8_regressions_unit_pm_sentence_cap_and_exploratory_escalation()
