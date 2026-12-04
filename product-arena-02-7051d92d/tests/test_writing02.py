#!/usr/bin/env python3
"""
Positive, >=8 negative integrity, and Harbor compliance tests for product-arena-02-7051d92d (Writing 02).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing02.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_manuscript_polish.py"
BUILDER = SKILL_DIR / "scripts" / "build_polish_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_polish_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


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
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-02-7051d92d"]


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(json.dumps({"case_id": "SYN-W02-CASE", "output_contract": {"deliverable": {"type": "object", "required": True}}}), encoding="utf-8")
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
        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--audit", str(audit_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr

        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--audit", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative test '{name}' unexpectedly passed: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail("N2_dropped_number", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("0.015", "0.05")))
        expect_fail("N3_dropped_latex_cite", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("\\cite{lee2024}", "")))
        expect_fail("N4_broken_locked_span", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("-80 °C", "-20 °C")))
        expect_fail("N5_epistemic_escalation", lambda d: d["change_log"][1].__setitem__("revised", "These preliminary RNA-seq results definitively prove an association, although not all subgroups responded."))
        expect_fail("N6_dropped_negation", lambda d: d["change_log"][1].__setitem__("revised", "These preliminary RNA-seq results may suggest an association across all subgroups."))
        expect_fail("N7_unnormalized_term_variant", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("RNA-seq results", "RNA-Seq results")))
        expect_fail("N8_residual_hype_cliche", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + " This is a groundbreaking study."))
        expect_fail("N9_empty_change_log", lambda d: d.__setitem__("change_log", []))
        expect_fail("N10_placeholder_tbd", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTBD check later."))

        print("ALL product-arena-02-7051d92d TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
