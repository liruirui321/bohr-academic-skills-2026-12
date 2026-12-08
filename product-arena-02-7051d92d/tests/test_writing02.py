#!/usr/bin/env python3
"""
V2.2.0 Unit, critical-gate, advisory-diagnostic, contract-purity, and Harbor compliance tests
for product-arena-02-7051d92d (Writing 02).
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
        assert "build_polish_output.py" not in rel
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
    assert "build_polish_output.py" not in sm
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 840, f"scripts/*.py total {py_lines} > 840L"
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-02-7051d92d"]


def test_empty_input_dir_with_ds_store_falls_back_to_materials() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_bytes(b"mac")
        (tmp / "materials").mkdir()
        (tmp / "materials" / "case.json").write_text(json.dumps({"case_id": "PA02-EMPTY-FALLBACK"}), encoding="utf-8")
        (tmp / "materials" / "draft.md").write_text("This preliminary result may suggest a 12.5% gain (P = 0.03).", encoding="utf-8")
        (tmp / "work").mkdir()
        (tmp / "work" / "polished_manuscript.md").write_text("This preliminary result may suggest a 12.5% gain (P = 0.03).", encoding="utf-8")

        p1 = run_py(AUDITOR, ["--emit-result"], cwd=tmp)
        assert p1.returncode == 0, p1.stderr
        audit = json.loads((tmp / "work" / "polish_audit.json").read_text(encoding="utf-8"))
        assert Path(audit["input_dir"]).name == "materials"
        assert audit["case_id"] == "PA02-EMPTY-FALLBACK"
        assert audit["status"] == "success"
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
                "case_id": "SYN-W02-CASE",
                "output_contract": {
                    "case_id": "preserve",
                    "deliverable": {"type": "object", "required": True},
                    "polished_file": {"type": "path", "value": "custom_polished.md"},
                },
            }),
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("Polish draft minimally, preserve hedge strength and glossary consistency.", encoding="utf-8")
        (in_dir / "materials" / "draft.md").write_text(
            "With the rapid development of RNAseq, it have been widely used in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}. "
            "These preliminary RNA-Seq results may suggest an association, although not all subgroups responded. "
            "[LOCKED] All samples were stored at -80 °C.",
            encoding="utf-8",
        )

        polished_path = work_dir / "polished.md"
        polished_path.write_text(
            "RNA sequencing (RNA-seq) has been widely applied in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}. "
            "These preliminary RNA-seq results may suggest an association, although not all subgroups responded. "
            "[LOCKED] All samples were stored at -80 °C.",
            encoding="utf-8",
        )
        meta_path = work_dir / "meta.json"
        meta_path.write_text(
            json.dumps({
                "glossary": [{"canonical_term": "RNA-seq", "acronym": "RNA-seq", "variants_replaced": ["RNAseq", "RNA-Seq"]}],
                "change_log": [
                    {
                        "sentence_id": "S001",
                        "original": "With the rapid development of RNAseq, it have been widely used in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}.",
                        "revised": "RNA sequencing (RNA-seq) has been widely applied in Fig. 1 (n = 30; P = 0.015) \\cite{lee2024}.",
                        "edit_type": "chinglish_fix",
                        "reason": "Fixed Chinglish opener, grammar, acronym expansion, and canonical RNA-seq term while preserving Fig. 1 and stats.",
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
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        audit_path = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--case-json", str(case_json), "--out", str(audit_path), "--emit-result", "--polished", str(polished_path), "--meta", str(meta_path), "--out-dir", str(out_dir)]).returncode == 0
        assert (out_dir / "custom_polished.md").exists()
        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "polished_file" not in valid_res
        assert valid_res["uncertainties"] == []
        assert valid_res["status"]["code"] == "success"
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
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing '{substr}' in {rep['warnings']}"

        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_critical_fail("C2_empty_deliverable", lambda d: d["deliverable"].__setitem__("text", ""))
        expect_critical_fail("C3_placeholder_tbd", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTBD check later."))
        expect_critical_fail("C4_copied_path_spec_key", lambda d: d.__setitem__("polished_file", "custom_polished.md"))
        expect_critical_fail("C5_copied_result_json_key", lambda d: d.__setitem__("result.json", "result.json"))
        expect_critical_fail("C6_unexpected_top_key", lambda d: d.__setitem__("extra_bogus_key", 123))

        # Unrequested sidecar rejection
        (out_dir / "result.json").write_text(json.dumps(valid_res, ensure_ascii=False, indent=2), encoding="utf-8")
        sidecar = out_dir / "unrequested_notes.txt"
        sidecar.write_text("junk", encoding="utf-8")
        v_sc = run_py(VALIDATOR, ["--case-json", str(case_json), "--audit", str(audit_path), "--out-dir", str(out_dir)])
        assert v_sc.returncode == 1
        sidecar.unlink()

        expect_advisory_warning("W1_dropped_number", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("0.015", "0.05")), "0.015")
        expect_advisory_warning("W2_dropped_latex_cite", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("\\cite{lee2024}", "")), "citation")
        expect_advisory_warning("W3_broken_locked_span", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("-80 °C", "-20 °C")), "locked")
        expect_advisory_warning("W4_epistemic_escalation", lambda d: d["change_log"][1].__setitem__("revised", "These preliminary RNA-seq results definitively prove an association, although not all subgroups responded."), "escalation")
        expect_advisory_warning("W5_dropped_negation", lambda d: d["change_log"][1].__setitem__("revised", "These preliminary RNA-seq results may suggest an association across all subgroups."), "negation")
        expect_advisory_warning("W6_unnormalized_term", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("RNA-seq results", "RNA-Seq results")), "variant")
        expect_advisory_warning("W7_residual_hype", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + " This is a groundbreaking study."), "hype")
        expect_advisory_warning("W8_empty_change_log", lambda d: d.__setitem__("change_log", []), "change_log")
        expect_advisory_warning("W9_ungrounded_superlative", lambda d: d["change_log"][0].__setitem__("revised", d["change_log"][0]["revised"] + " This is unprecedented."), "superlative")


def test_symmetry_noop_and_w8_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_clean, out_clean = tmp / "in_clean", tmp / "out_clean"
        in_trap, out_trap = tmp / "in_trap", tmp / "out_trap"
        for d in (in_clean, out_clean, in_trap, out_trap):
            d.mkdir()
        (in_clean / "case.json").write_text(json.dumps({"case_id": "PA02-CLEAN"}), encoding="utf-8")
        (in_clean / "draft.md").write_text(
            "In order to evaluate efficacy, this study demonstrate a effective protocol between 20 to 40 mg/dL (P = 0.015). "
            "This exploratory study showed a correlation between lactate (1.8 ± 0.5 mmol/L) and outcome (95% CI: 0.72-1.23).",
            encoding="utf-8",
        )
        (in_trap / "case.json").write_text(json.dumps({"case_id": "PA02-TRAP", "output_contract": {"polished_file": {"type": "path", "value": "polished_manuscript.md"}}}), encoding="utf-8")
        (in_trap / "draft.md").write_text("We discuss about RNAseq and RNA-Seq.", encoding="utf-8")
        (in_trap / "glossary_a.md").write_text("RNAseq -> RNA-seq\n", encoding="utf-8")
        (in_trap / "glossary_b.md").write_text("RNAseq -> RNA-Seq\n", encoding="utf-8")

        assert run_py(AUDITOR, ["--input-dir", str(in_clean), "--out", str(tmp / "ac.json"), "--emit-result", "--out-dir", str(out_clean)]).returncode == 0
        assert run_py(AUDITOR, ["--input-dir", str(in_trap), "--out", str(tmp / "at.json"), "--emit-result", "--out-dir", str(out_trap)]).returncode == 0
        rc = json.loads((out_clean / "result.json").read_text(encoding="utf-8"))
        rt = json.loads((out_trap / "result.json").read_text(encoding="utf-8"))
        assert set(rc.keys()) == set(rt.keys()), f"Key asymmetry: {set(rc.keys()) ^ set(rt.keys())}"
        assert rc["status"]["code"] == "success" and rc["uncertainties"] == []
        assert rt["status"]["code"] == "partial" and len(rt["uncertainties"]) == 1
        assert "To evaluate efficacy, this study demonstrates an effective protocol between 20 and 40 mg/dL (P = 0.015)." in rc["deliverable"]["text"]
        assert rc["change_log"][1]["edit_type"] == "keep_as_is"


if __name__ == "__main__":
    test_harbor_compliance()
    test_empty_input_dir_with_ds_store_falls_back_to_materials()
    test_positive_contract_purity_symmetry_and_diagnostics()
    test_symmetry_noop_and_w8_regressions()
