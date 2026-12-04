#!/usr/bin/env python3
"""
Unit, >=11 negative integrity, and Harbor compliance tests for product-arena-07-865de7e4.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_latex_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_and_compile_latex.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_latex_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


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

    fm_match = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "error-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-07-865de7e4")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TEX-UNIT",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "main_tex": {"type": "path", "required": True, "value": "main.tex"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Fix LaTeX package ordering, undefined ref, and deliver clean editable main.tex.", encoding="utf-8")
        (in_dir / "main.tex").write_text(
            "\\documentclass{article}\n"
            "\\usepackage{amsmath}\n"
            "\\usepackage{cleveref}\n"
            "\\usepackage{hyperref}\n"
            "\\begin{document}\n"
            "See \\eqref{eq:missing} and \\cite{doe2024}.\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        (in_dir / "refs.bib").write_text("@article{doe2024,\n  title={Synthetic TeX},\n  author={Doe, J.},\n  year={2024}\n}\n", encoding="utf-8")
        (in_dir / "build.log").write_text("! Undefined control sequence.\nl.6 See \\badmacro\n", encoding="utf-8")

        audit_path = tmp / "latex_audit.json"
        p = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)])
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        cats = {d["category"] for d in audit["compile_diagnostics"]}
        assert "package_load_order_conflict" in cats
        assert "undefined_reference_or_citation" in cats
        assert "undefined_control_sequence" in cats

        # Fixed editable main.tex
        (out_dir / "main.tex").write_text(
            "\\documentclass{article}\n"
            "\\usepackage{amsmath}\n"
            "\\usepackage{hyperref}\n"
            "\\usepackage{cleveref}\n"
            "\\begin{document}\n"
            "\\begin{equation}\\label{eq:energy} E = mc^2 \\end{equation}\n"
            "See \\eqref{eq:energy} and \\cite{doe2024}.\n"
            "\\end{document}\n",
            encoding="utf-8",
        )

        valid_result = {
            "case_id": "SYN-TEX-UNIT",
            "status": "partial",
            "status_reason": "Fixed cleveref/hyperref order and eq:energy label in main.tex; compiler_unavailable in test sandbox.",
            "result": {
                "project_inventory": audit["project_inventory"],
                "compile_status": {
                    "compiler_status": "compiler_unavailable",
                    "compile_passed": False,
                    "engine_used": "pdflatex",
                    "error_count": 0,
                    "warning_count": 0,
                },
                "compile_diagnostics": audit["compile_diagnostics"],
                "cross_ref_and_bib_audit": {
                    "defined_labels_count": 1,
                    "defined_bib_keys_count": 1,
                    "undefined_refs": [],
                    "undefined_cites": [],
                },
                "editable_tex_files": ["main.tex"],
                "reproducible_build_recipe": audit["reproducible_build_recipe"],
                "change_log": [{"file": "main.tex", "change": "Reordered hyperref before cleveref and defined eq:energy."}],
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "main.tex",
                    "locator": "L3",
                    "verbatim_excerpt": "\\usepackage{cleveref}",
                }
            ],
            "uncertainties": [
                {
                    "issue_type": "compiler_unavailable",
                    "description": "pdflatex not executed in unit sandbox.",
                    "manual_review_target": "reproducible_build_recipe",
                }
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "ok"))
        expect_fail("N3_fake_compile_passed", lambda d: d["result"]["compile_status"].__setitem__("compile_passed", True))
        expect_fail("N4_success_when_compiler_unavailable", lambda d: d.__setitem__("status", "success"))
        expect_fail("N5_missing_editable_tex", lambda d: d["result"].__setitem__("editable_tex_files", ["missing.tex"]))
        expect_fail("N6_empty_recipe_engine", lambda d: d["result"]["reproducible_build_recipe"].__setitem__("engine", ""))
        expect_fail("N7_diag_missing_root_cause", lambda d: d["result"]["compile_diagnostics"][0].__setitem__("root_cause", ""))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "\\usepackage{nonexistent_xyz}"))
        expect_fail("N9_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO fix remaining warnings"))
        expect_fail("N10_empty_uncertainties_when_unavailable", lambda d: d.__setitem__("uncertainties", []))

        # N11: unbalanced braces in delivered .tex
        (out_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\nUnclosed {brace\n\\end{document}\n", encoding="utf-8")
        v11 = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert v11.returncode == 1, "Negative check N11_unbalanced_tex passed unexpectedly"

        print("ALL product-arena-07-865de7e4 TESTS PASSED (Harbor + Positive + 11 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
