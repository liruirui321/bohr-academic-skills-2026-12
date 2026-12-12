#!/usr/bin/env python3
"""
Unit, fatal-vs-warning negative integrity, domain edge-case, live compile,
and Harbor compliance tests for product-arena-07-865de7e4.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q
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
    return subprocess.run([sys.executable, "-B", str(script), *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True, check=False)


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
    assert 65 <= len(skill_lines) <= 74, f"SKILL.md lines={len(skill_lines)} outside [65, 74]"
    assert len(sm_text.encode("utf-8")) <= 5400, f"SKILL.md bytes > 5400"
    fm_match = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "error-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-07-865de7e4")


def test_domain_traps_and_auto_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({"case_id": "SYN-TRAPS-07"}), encoding="utf-8")
        (in_dir / "refs.bib").write_text("@comment{\n@article{ghost, title={Ghost}, year={2020}}\n}\n@article{real2024, title={Real}, author={Lin, Q.}, year={2024}}\n", encoding="utf-8")
        (in_dir / "main.tex").write_text(
            "\\documentclass{article}\n\\usepackage{amsmath}\n\\usepackage{cleveref}\n\\usepackage{hyperref}\n"
            "\\begin{document}\nModel_v2 in R&D gained 45% today}.\n"
            "\\begin{equation}\\label{eq:dup} x=1 \\end{equation}\n"
            "\\begin{equation}\\label{eq:dup} y=2 \\end{equation}\n"
            "\\begin{tabular}{p{2cm}cr}\nA & B & C \\\\\n\\multicolumn{2}{c}{AB} & C \\\\\n1 & 2 \\\\\n\\end{tabular}\n"
            "See \\cite{real2024}.\n\\end{document}\n",
            encoding="utf-8",
        )
        # Non-existent /input fallback + omitted --case-json
        p = run_py(AUDITOR, ["--input-dir", "/input", "--out", str(tmp / "audit.json")], cwd=tmp)
        assert p.returncode == 0, p.stderr
        audit = json.loads((tmp / "audit.json").read_text(encoding="utf-8"))
        assert audit["cross_ref_and_bib_audit"]["defined_bib_keys_count"] == 1
        assert "eq:dup" in audit["cross_ref_and_bib_audit"]["duplicate_labels"]
        cats = {d["category"] for d in audit["compile_diagnostics"]}
        assert {"duplicate_label", "table_alignment_error", "unescaped_percent_comment", "package_load_order_conflict", "math_mode_error"}.issubset(cats)
        tab_msgs = [d["message"] for d in audit["compile_diagnostics"] if "Tabular row" in d["message"]]
        assert len(tab_msgs) == 1 and "has 2 column(s), expected 3" in tab_msgs[0]


def test_w11_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()  # empty input/ must fall back to populated materials/
        mat = tmp / "materials"
        mat.mkdir()
        (mat / "case.json").write_text(json.dumps({"case_id": "REG-W11-07"}), encoding="utf-8")
        (mat / "stale.log").write_text("! Undefined control sequence.\nl.4 \\staleerr\n", encoding="utf-8")
        (mat / "stale.blg").write_text("ERROR - stale bib error\n", encoding="utf-8")
        (mat / "main.tex").write_text(
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            "\\begin{tabular}{l S[table-format=1.2]}\nA & 1.23 \\\\\n\\end{tabular}\n\\end{document}\n",
            encoding="utf-8",
        )
        aud_p = tmp / "work" / "clean_audit.json"
        p = run_py(AUDITOR, ["--compile", "--out", str(aud_p)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        aud = json.loads(aud_p.read_text(encoding="utf-8"))
        assert aud["input_dir_resolved"].endswith("materials")
        if shutil.which("pdflatex"):
            assert aud["compile_status"]["compile_passed"] is True
            assert aud["compile_status"]["error_count"] == 0 and aud["status"] == "success"
        assert not any(d["category"] == "table_alignment_error" for d in aud["compile_diagnostics"])

        # Bare '%' variants after digits (comma, paren, period, CJK)
        (mat / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n"
            "95%, and\n80% (approx)\n70%.\n95%，超过基线\n\\end{document}\n",
            encoding="utf-8",
        )
        p2 = run_py(AUDITOR, ["--out", str(tmp / "pct_audit.json")], cwd=tmp)
        assert p2.returncode == 0
        pct_diags = [d for d in json.loads((tmp / "pct_audit.json").read_text(encoding="utf-8"))["compile_diagnostics"] if d["category"] == "unescaped_percent_comment"]
        assert len(pct_diags) == 4


def test_audit_compile_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir(); work_dir.mkdir(); out_dir.mkdir()
        case_payload = {
            "case_id": "SYN-TEX-V2",
            "output_contract": {
                "case_id": "preserve", "deliverable": "editable main.tex", "preserved_facts": "preserve labels/bib",
                "evidence_map": "evidence", "change_log": "diff list",
                "main_tex": {"type": "path", "required": True, "value": "main.tex"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "main.tex").write_text(
            "\\documentclass{article}\n\\usepackage{amsmath}\n\\usepackage{cleveref}\n\\usepackage{hyperref}\n\\usepackage{graphicx}\n"
            "\\begin{document}\nSee \\eqref{eq:missing}, \\cite{doe2024}, and Figure~\\includegraphics{missing_fig.png}.\n\\[\nE = mc^2\n\\end{document}\n",
            encoding="utf-8",
        )
        (in_dir / "refs.bib").write_text("@article{doe2024,\n  title={Synthetic TeX},\n  author={Doe, J.},\n  year={2024}\n}\n", encoding="utf-8")
        (in_dir / "build.log").write_text("! Undefined control sequence.\nl.6 See \\badmacro\n", encoding="utf-8")
        (in_dir / "build.blg").write_text("Warning--empty journal in doe2024\n", encoding="utf-8")

        audit_path = work_dir / "latex_audit.json"
        p = run_py(AUDITOR, ["--out", str(audit_path)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        cats = {d["category"] for d in audit["compile_diagnostics"]}
        assert {"package_load_order_conflict", "undefined_reference_or_citation", "undefined_control_sequence", "bibtex_warning", "missing_figure_file", "math_mode_error"}.issubset(cats)

        fixed_dir = work_dir / "fixed_src"
        fixed_dir.mkdir()
        (fixed_dir / "main.tex").write_text(
            "\\documentclass{article}\n\\usepackage{amsmath}\n\\usepackage{hyperref}\n\\usepackage{cleveref}\n"
            "\\begin{document}\n\\begin{equation}\\label{eq:energy} E = mc^2 \\end{equation}\n"
            "See \\eqref{eq:energy} and \\cite{doe2024}.\n\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n",
            encoding="utf-8",
        )
        (fixed_dir / "refs.bib").write_text("@article{doe2024,\n  title={Synthetic TeX},\n  author={Doe, J.},\n  journal={J. Synth.},\n  year={2024}\n}\n", encoding="utf-8")

        comp_audit = work_dir / "latex_compile_audit.json"
        cp = run_py(AUDITOR, ["--input-dir", str(fixed_dir), "--case-json", str(case_path), "--compile", "--work-dir", str(work_dir), "--out", str(comp_audit), "--emit-result", "--out-dir", str(out_dir)])
        assert cp.returncode == 0, cp.stderr
        comp_data = json.loads(comp_audit.read_text(encoding="utf-8"))
        if shutil.which("pdflatex") and shutil.which("bibtex"):
            assert comp_data["compile_status"]["compile_passed"] is True, comp_data
            assert (out_dir / "main.pdf").exists()
        assert not list(out_dir.glob("preview_page*.png"))

        res_data = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        for k in ("case_id", "deliverable", "preserved_facts", "evidence_map", "change_log"):
            assert k in res_data, f"Missing output_contract field {k}"

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
        assert vp.returncode == 0 and json.loads(vp.stdout)["valid"] is True

        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(res_data))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            assert run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)]).returncode == 1, name

        expect_fatal("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fatal("F2_placeholder", lambda d: d.__setitem__("status_reason", "TODO finish later"))
        expect_fatal("F3_empty_deliverable", lambda d: [d.pop(k, None) for k in ("result", "deliverable", "preserved_facts", "evidence_map", "change_log")])
        expect_fatal("F4_fake_compile_passed_missing_pdf", lambda d: d["result"]["compile_status"].__setitem__("pdf_generated", "ghost.pdf"))
        expect_fatal("F5_empty_editable_tex_files", lambda d: d["result"].__setitem__("editable_tex_files", []))

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(res_data))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
            assert v.returncode == 0 and len(json.loads(v.stdout)["warnings"]) > 0, name

        expect_warning("W1_bad_status", lambda d: d.__setitem__("status", "ok"))
        expect_warning("W2_empty_recipe_engine", lambda d: d["result"]["reproducible_build_recipe"].__setitem__("engine", ""))
        expect_warning("W3_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "\\usepackage{nonexistent_xyz}"))

        (out_dir / "result.json").write_text(json.dumps(res_data, indent=2), encoding="utf-8")
        (out_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\nUnclosed {brace\n\\end{document}\n", encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and any("imbalance" in w for w in json.loads(vw.stdout)["warnings"])

        (out_dir / "main.tex").unlink()
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(comp_audit), "--out-dir", str(out_dir)]).returncode == 1
        (out_dir / "result.json").unlink()
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1


def test_adversarial_edge_cases() -> None:
    import os
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. Dotfile-only input/ must fall back to materials/, ignoring .DS_Store & ._main.tex
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_bytes(b"\x00\x01\xff")
        (tmp / "input" / "._main.tex").write_text("corrupt", encoding="utf-8")
        mat = tmp / "materials"
        mat.mkdir()
        (mat / "case.json").write_text("{corrupt json", encoding="utf-8")
        (mat / "main.tex").write_text(
            "\\documentclass{article}\n\\usepackage{amsmath,makecell}\n\\begin{document}\n"
            "$$\nE_k = mc^2\n$$\n"
            "\\begin{tabular}{ll}\n\\makecell{A \\\\ B} & C \\\\\n\\end{tabular}\n\\end{document}\n",
            encoding="utf-8",
        )
        # Missing compiler PATH="" must not crash
        env = dict(os.environ, PATH="")
        p = subprocess.run([sys.executable, "-B", str(AUDITOR), "--compile", "--emit-result"], cwd=str(tmp), env=env, capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stderr
        res = json.loads((tmp / "output" / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "partial"
        assert res["result"]["compile_status"]["compiler_status"] == "compiler_unavailable"
        assert not any(d["category"] == "table_alignment_error" for d in res["result"]["compile_diagnostics"])
        assert not any(d["severity"] == "error" and "Unescaped '_'" in d["message"] for d in res["result"]["compile_diagnostics"])
        assert any(u["issue_type"] == "invalid_case_json" for u in res["uncertainties"])

        # 2. Empty input + JSON list root case.json -> cannot_determine / failed, no crash
        empty_d = tmp / "empty_case"
        empty_d.mkdir()
        (empty_d / "case.json").write_text('["wrong_root"]', encoding="utf-8")
        p2 = run_py(AUDITOR, ["--input-dir", str(empty_d), "--out", str(tmp / "empty_aud.json")])
        assert p2.returncode == 0, p2.stderr
        assert json.loads((tmp / "empty_aud.json").read_text(encoding="utf-8"))["status"] == "failed"

        # 3. Space path + nested work_dir + parent-relative \input{../inc.tex} + non-UTF-8 + missing \begin{document}
        sp_dir = tmp / "my paper dir"
        sp_dir.mkdir()
        (tmp / "shared_inc.tex").write_text("Shared section text.\n", encoding="utf-8")
        (sp_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\input{../shared_inc}\n\\end{document}\n", encoding="utf-8")
        p3 = run_py(AUDITOR, ["--input-dir", str(sp_dir), "--work-dir", str(sp_dir / "work"), "--compile", "--emit-result", "--out-dir", str(tmp / "sp_out"), "--out", str(sp_dir / "work" / "aud.json")], cwd=sp_dir)
        assert p3.returncode == 0, p3.stderr
        assert (tmp / "sp_out" / "_external" / "shared_inc.tex").is_file()

        # 4. Non-UTF-8 byte + root tex lacking \begin{document} -> status='partial' with diagnostics
        bad_tex_d = tmp / "bad_tex"
        bad_tex_d.mkdir()
        (bad_tex_d / "broken.tex").write_bytes(b"\\documentclass{article}\n% \xff\xfe bad utf8\nHello.\n")
        p4 = run_py(AUDITOR, ["--input-dir", str(bad_tex_d), "--out", str(tmp / "bad_tex.json")])
        assert p4.returncode == 0
        b_aud = json.loads((tmp / "bad_tex.json").read_text(encoding="utf-8"))
        b_cats = {d["category"] for d in b_aud["compile_diagnostics"]}
        assert b_aud["status"] == "partial" and {"encoding_error", "missing_begin_document"}.issubset(b_cats)


if __name__ == "__main__":
    test_harbor_compliance()
    test_domain_traps_and_auto_discovery()
    test_w11_regressions()
    test_audit_compile_and_validator()
    test_adversarial_edge_cases()
