#!/usr/bin/env python3
"""
Unit, fatal-vs-warning negative integrity, live compile, and Harbor compliance tests
for product-arena-07-865de7e4 V2.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_latex_skill.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_and_compile_latex.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_latex_output.py"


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

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    skill_lines = sm_text.splitlines()
    sm_bytes = len(sm_text.encode("utf-8"))
    assert 65 <= len(skill_lines) <= 82, f"SKILL.md lines={len(skill_lines)} outside [65, 82]"
    assert sm_bytes <= 5800, f"SKILL.md bytes={sm_bytes} > 5800"
    fm_match = re.match(r"^---\n(.*?)\n---", "\n".join(skill_lines), re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "error-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-07-865de7e4")


def test_audit_compile_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TEX-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "editable main.tex",
                "preserved_facts": "preserve labels/bib",
                "evidence_map": "evidence",
                "change_log": "diff list",
                "main_tex": {"type": "path", "required": True, "value": "main.tex"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Fix LaTeX package ordering, math delimiters, undefined ref, and compile.", encoding="utf-8")
        (in_dir / "main.tex").write_text(
            "\\documentclass{article}\n"
            "\\usepackage{amsmath}\n"
            "\\usepackage{cleveref}\n"
            "\\usepackage{hyperref}\n"
            "\\usepackage{graphicx}\n"
            "\\begin{document}\n"
            "See \\eqref{eq:missing}, \\cite{doe2024}, \\cite{commented_fake}, and Figure~\\includegraphics{missing_fig.png}.\n"
            "Bad prose_underscore and R&D ampersand and 50% gain}.\n"
            "\\begin{equation}\\label{eq:dup} x = 1 \\end{equation}\n"
            "\\begin{equation}\\label{eq:dup} y = 2 \\end{equation}\n"
            "\\begin{tabular}{ccc}\n"
            "A & B & C \\\\\n"
            "1 & 2 \\\\\n"
            "\\end{tabular}\n"
            "\\[\nE = mc^2\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        (in_dir / "refs.bib").write_text(
            "@comment{\n@article{commented_fake, title={Ignore}, author={Fake, A.}, year={2020}}\n}\n"
            "@article{doe2024,\n  title={Synthetic TeX},\n  author={Doe, J.},\n  year={2024}\n}\n",
            encoding="utf-8",
        )
        (in_dir / "build.log").write_text("! Undefined control sequence.\nl.6 See \\badmacro\n", encoding="utf-8")
        (in_dir / "build.blg").write_text("Warning--empty journal in doe2024\n", encoding="utf-8")

        # 1. Auto-discovery from cwd + static audit
        audit_path = work_dir / "latex_audit.json"
        p = run_py(AUDITOR, ["--out", str(audit_path)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        cats = {d["category"] for d in audit["compile_diagnostics"]}
        assert "package_load_order_conflict" in cats
        assert "undefined_reference_or_citation" in cats
        assert "undefined_control_sequence" in cats
        assert "bibtex_warning" in cats
        assert "missing_figure_file" in cats
        assert "math_mode_error" in cats
        assert "duplicate_label" in cats
        assert "table_alignment_error" in cats
        assert "unescaped_percent_comment" in cats
        assert "commented_fake" in audit["cross_ref_and_bib_audit"]["undefined_cites"]
        assert "eq:dup" in audit["cross_ref_and_bib_audit"]["duplicate_labels"]

        # 2. Fixed clean source + live compile + emit result
        fixed_dir = work_dir / "fixed_src"
        fixed_dir.mkdir()
        (fixed_dir / "main.tex").write_text(
            "\\documentclass{article}\n"
            "\\usepackage{amsmath}\n"
            "\\usepackage{array}\n"
            "\\usepackage{hyperref}\n"
            "\\usepackage{cleveref}\n"
            "\\begin{document}\n"
            "\\begin{equation}\\label{eq:energy} E = mc^2 \\end{equation}\n"
            "\\begin{tabular}{p{2cm}lc}\n"
            "Col1 & Col2 & Col3 \\\\\n"
            "A & B & C \\\\\n"
            "\\end{tabular}\n"
            "See \\eqref{eq:energy} and \\cite{doe2024}.\n"
            "\\bibliographystyle{plain}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        (fixed_dir / "refs.bib").write_text(
            "@article{doe2024,\n  title={Synthetic TeX},\n  author={Doe, J.},\n  journal={J. Synth.},\n  year={2024}\n}\n",
            encoding="utf-8",
        )

        comp_audit = work_dir / "latex_compile_audit.json"
        cp = run_py(
            AUDITOR,
            [
                "--input-dir", str(fixed_dir),
                "--case-json", str(case_path),
                "--compile",
                "--work-dir", str(work_dir),
                "--out", str(comp_audit),
                "--emit-result",
                "--out-dir", str(out_dir),
            ],
        )
        assert cp.returncode == 0, cp.stderr
        comp_data = json.loads(comp_audit.read_text(encoding="utf-8"))
        assert not any(d["category"] == "table_alignment_error" for d in comp_data["compile_diagnostics"]), comp_data["compile_diagnostics"]
        if shutil.which("pdflatex") and shutil.which("bibtex"):
            assert comp_data["compile_status"]["compile_passed"] is True, comp_data
            # Without .pdf/preview in output_contract, main.pdf & preview PNGs stay in work_dir, not out_dir
            assert not (out_dir / "main.pdf").exists()
            assert not list(out_dir.glob("preview_page*.png"))
            assert (work_dir / "compile_build" / "main.pdf").exists()

        res_data = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        for k in ("case_id", "deliverable", "preserved_facts", "evidence_map", "change_log"):
            assert k in res_data, f"Missing output_contract field {k}"

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vrep = json.loads(vp.stdout)
        assert vrep["valid"] is True and vrep["errors"] == []

        # 3. Fatal exit 1 checks ONLY on missing/invalid result.json, wrong case_id, empty deliverable, missing required path, placeholder
        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(res_data))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Fatal check '{name}' unexpectedly returned 0: {v.stdout}"

        expect_fatal("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fatal("F2_placeholder", lambda d: d.__setitem__("status_reason", "TODO finish later"))
        expect_fatal(
            "F3_fabricated_compile_pass",
            lambda d: d["result"]["compile_status"].update({"compiler_status": "compiler_unavailable", "compile_passed": True}),
        )
        expect_fatal(
            "F4_empty_deliverable",
            lambda d: [d.pop(k, None) for k in ("result", "deliverable", "preserved_facts", "evidence_map", "change_log")],
        )

        # 4. Non-blocking warning checks (exit 0 with warnings[], zero deadlock)
        def expect_warning(name: str, mutator) -> None:
            warn_obj = json.loads(json.dumps(res_data))
            mutator(warn_obj)
            (out_dir / "result.json").write_text(json.dumps(warn_obj, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Warning check '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert len(rep["warnings"]) > 0, f"Warning check '{name}' produced no warnings"

        expect_warning("W1_bad_status", lambda d: d.__setitem__("status", "ok"))
        expect_warning("W2_empty_recipe_engine", lambda d: d["result"]["reproducible_build_recipe"].__setitem__("engine", ""))
        expect_warning("W3_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "\\usepackage{nonexistent_xyz}"))

        # Restore clean result.json and test unbalanced tex warning
        (out_dir / "result.json").write_text(json.dumps(res_data, indent=2), encoding="utf-8")
        (out_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\nUnclosed {brace\n\\end{document}\n", encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and any("imbalance" in w for w in json.loads(vw.stdout)["warnings"])

        # Missing required output_contract file is fatal
        (out_dir / "main.tex").unlink()
        vf = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
        assert vf.returncode == 1

        # Missing result.json is fatal
        (out_dir / "result.json").unlink()
        vm = run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)])
        assert vm.returncode == 1

        # Static clean without --compile -> status='success' and compile_passed=False (never fabricated)
        no_comp_out = tmp / "no_comp_out"
        np = run_py(
            AUDITOR,
            ["--input-dir", str(fixed_dir), "--case-json", str(case_path), "--out", str(work_dir / "static_clean.json"), "--emit-result", "--out-dir", str(no_comp_out)],
        )
        assert np.returncode == 0
        nc_res = json.loads((no_comp_out / "result.json").read_text(encoding="utf-8"))
        assert nc_res["status"] == "success"
        assert nc_res["result"]["compile_status"]["compile_passed"] is False

        print("ALL product-arena-07-865de7e4 V2 TESTS PASSED")


if __name__ == "__main__":
    test_harbor_compliance()
    test_audit_compile_and_validator()
