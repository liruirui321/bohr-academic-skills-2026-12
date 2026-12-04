#!/usr/bin/env python3
"""
Deterministic LaTeX project auditor, log root-cause parser, and optional
multi-pass compiler for product-arena-07-865de7e4 (LaTeX Writing & Compilation).

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

USEPACKAGE_RE = re.compile(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}")
DOC_CLASS_RE = re.compile(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}")
INPUT_RE = re.compile(r"\\(?:input|include)\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
REF_RE = re.compile(r"\\(?:eq|page|c|C|auto)?ref\{([^}]+)\}")
CITE_RE = re.compile(r"\\cite[pt]?\*?(?:\[[^\]]*\])?\{([^}]+)\}")
BEGIN_ENV_RE = re.compile(r"\\begin\{([A-Za-z0-9_*]+)\}")
END_ENV_RE = re.compile(r"\\end\{([A-Za-z0-9_*]+)\}")
BIB_KEY_RE = re.compile(r"@(?!string\b|preamble\b|comment\b)[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", re.I)
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}")


def strip_tex_comments(line: str) -> str:
    # Strip unescaped % comments
    out: list[str] = []
    i = 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line):
            out.append(line[i : i + 2])
            i += 2
            continue
        if line[i] == "%":
            break
        out.append(line[i])
        i += 1
    return "".join(out)


def check_brace_and_env_balance(text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    brace_depth = 0
    env_stack: list[tuple[str, int]] = []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = strip_tex_comments(raw_line)
        i = 0
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                i += 2
                continue
            if line[i] == "{":
                brace_depth += 1
            elif line[i] == "}":
                brace_depth -= 1
                if brace_depth < 0:
                    diags.append(
                        {
                            "severity": "error",
                            "category": "brace_or_environment_mismatch",
                            "file": rel_path,
                            "line": lineno,
                            "message": "Extra closing brace '}'",
                            "root_cause": "Unmatched '}' closes scope prematurely.",
                        }
                    )
                    brace_depth = 0
            i += 1

        for mb in BEGIN_ENV_RE.finditer(line):
            env_stack.append((mb.group(1), lineno))
        for me in END_ENV_RE.finditer(line):
            ename = me.group(1)
            if not env_stack:
                diags.append(
                    {
                        "severity": "error",
                        "category": "brace_or_environment_mismatch",
                        "file": rel_path,
                        "line": lineno,
                        "message": f"Stray \\end{{{ename}}} without matching \\begin",
                        "root_cause": f"Unmatched \\end{{{ename}}}.",
                    }
                )
            elif env_stack[-1][0] != ename:
                open_name, open_line = env_stack[-1]
                diags.append(
                    {
                        "severity": "error",
                        "category": "brace_or_environment_mismatch",
                        "file": rel_path,
                        "line": lineno,
                        "message": f"Environment mismatch: \\begin{{{open_name}}} at L{open_line} closed by \\end{{{ename}}}",
                        "root_cause": f"Expected \\end{{{open_name}}} before \\end{{{ename}}}.",
                    }
                )
            else:
                env_stack.pop()

    if brace_depth > 0:
        diags.append(
            {
                "severity": "error",
                "category": "brace_or_environment_mismatch",
                "file": rel_path,
                "line": len(text.splitlines()),
                "message": f"Unclosed '{{' brace(s) remaining at EOF (depth={brace_depth})",
                "root_cause": "Missing closing brace '}' before end of file.",
            }
        )
    for open_name, open_line in env_stack:
        diags.append(
            {
                "severity": "error",
                "category": "brace_or_environment_mismatch",
                "file": rel_path,
                "line": open_line,
                "message": f"Unclosed environment \\begin{{{open_name}}}",
                "root_cause": f"Missing \\end{{{open_name}}}.",
            }
        )
    return diags


def parse_tex_log(log_text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    lines = log_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("! "):
            err_msg = line[2:].strip()
            line_no = 0
            for j in range(i + 1, min(i + 8, len(lines))):
                lm = re.match(r"^l\.(\d+)\s*(.*)$", lines[j])
                if lm:
                    line_no = int(lm.group(1))
                    break
            cat = "undefined_control_sequence"
            if "File `" in err_msg and "not found" in err_msg:
                cat = "missing_package_or_cls"
            elif "Missing $" in err_msg or "Display math" in err_msg:
                cat = "math_mode_error"
            elif "ended by \\end" in err_msg or "Too many }" in err_msg:
                cat = "brace_or_environment_mismatch"
            elif "font" in err_msg.lower():
                cat = "font_not_found"
            diags.append(
                {
                    "severity": "error",
                    "category": cat,
                    "file": rel_path,
                    "line": line_no,
                    "message": err_msg,
                    "root_cause": err_msg,
                }
            )
        elif "LaTeX Warning: Reference `" in line or "LaTeX Warning: Citation `" in line:
            diags.append(
                {
                    "severity": "warning",
                    "category": "undefined_reference_or_citation",
                    "file": rel_path,
                    "line": 0,
                    "message": line.strip(),
                    "root_cause": "Unresolved reference or citation; requires label/bib entry or extra pass.",
                }
            )
        elif line.startswith("Overfull \\hbox"):
            diags.append(
                {
                    "severity": "warning",
                    "category": "float_or_overfull_box",
                    "file": rel_path,
                    "line": 0,
                    "message": line.strip(),
                    "root_cause": "Line or table exceeds column width.",
                }
            )
        i += 1
    return diags


def detect_tools() -> dict[str, str | None]:
    tools = ("pdflatex", "xelatex", "lualatex", "latexmk", "bibtex", "biber", "pdftoppm", "pdfinfo")
    return {t: shutil.which(t) for t in tools}


def analyze_project(input_dir: Path, run_compile: bool = False, work_dir: Path | None = None) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    tex_files: list[Path] = []
    bib_files: list[Path] = []
    log_files: list[Path] = []
    cls_sty_files: list[str] = []
    other_files: list[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        if ext == ".tex":
            tex_files.append(p)
        elif ext == ".bib":
            bib_files.append(p)
        elif ext in (".log", ".blg"):
            log_files.append(p)
        elif ext in (".cls", ".sty", ".bst"):
            cls_sty_files.append(rel)
        elif rel not in ("case.json", "task.md"):
            other_files.append(rel)

    packages_order: list[str] = []
    labels: set[str] = set()
    refs: list[tuple[str, str, int]] = []
    cites: list[tuple[str, str, int]] = []
    bib_keys: set[str] = set()
    doc_classes: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    main_tex: Path | None = None
    uses_biber = False

    for bf in bib_files:
        btxt = bf.read_text(encoding="utf-8", errors="replace")
        for km in BIB_KEY_RE.finditer(btxt):
            bib_keys.add(km.group(1).strip())

    for tf in tex_files:
        rel = tf.relative_to(input_dir).as_posix()
        txt = tf.read_text(encoding="utf-8", errors="replace")
        if "\\begin{document}" in txt and main_tex is None:
            main_tex = tf
        diagnostics.extend(check_brace_and_env_balance(txt, rel))

        for lineno, raw_line in enumerate(txt.splitlines(), start=1):
            line = strip_tex_comments(raw_line)
            for cm in DOC_CLASS_RE.finditer(line):
                doc_classes.append(cm.group(1).strip())
            for pm in USEPACKAGE_RE.finditer(line):
                for pkg in [x.strip() for x in pm.group(1).split(",") if x.strip()]:
                    packages_order.append(pkg)
                    if pkg == "biblatex":
                        uses_biber = True
            for lm in LABEL_RE.finditer(line):
                labels.add(lm.group(1).strip())
            for rm in REF_RE.finditer(line):
                for r in [x.strip() for x in rm.group(1).split(",") if x.strip()]:
                    refs.append((r, rel, lineno))
            for cm in CITE_RE.finditer(line):
                for k in [x.strip() for x in cm.group(1).split(",") if x.strip()]:
                    cites.append((k, rel, lineno))
            for bm in BIBITEM_RE.finditer(line):
                bib_keys.add(bm.group(1).strip())
            if "\\resizebox" in line and "tabular" in txt:
                diagnostics.append(
                    {
                        "severity": "warning",
                        "category": "float_or_overfull_box",
                        "file": rel,
                        "line": lineno,
                        "message": "Found \\resizebox near table; consider tabularx/p{} columns + booktabs.",
                        "root_cause": "\\resizebox distorts table font sizes below template readability.",
                    }
                )
            if "$$" in line:
                diagnostics.append(
                    {
                        "severity": "warning",
                        "category": "math_mode_error",
                        "file": rel,
                        "line": lineno,
                        "message": "Deprecated TeX $$...$$ display math delimiter detected; prefer \\[...\\] or align.",
                        "root_cause": "Plain TeX $$ breaks amsmath spacing and fleqn alignment.",
                    }
                )

    # Check package ordering rules
    if "hyperref" in packages_order and "cleveref" in packages_order:
        if packages_order.index("cleveref") < packages_order.index("hyperref"):
            diagnostics.append(
                {
                    "severity": "error",
                    "category": "package_load_order_conflict",
                    "file": main_tex.relative_to(input_dir).as_posix() if main_tex else "preamble",
                    "line": 1,
                    "message": "cleveref loaded before hyperref",
                    "root_cause": "cleveref must be loaded AFTER hyperref to patch reference hyperlinks properly.",
                }
            )
    if "hyperref" in packages_order:
        h_idx = packages_order.index("hyperref")
        for late_pkg in ("natbib", "geometry", "algorithm", "amsmath"):
            if late_pkg in packages_order and packages_order.index(late_pkg) > h_idx:
                diagnostics.append(
                    {
                        "severity": "warning",
                        "category": "package_load_order_conflict",
                        "file": main_tex.relative_to(input_dir).as_posix() if main_tex else "preamble",
                        "line": 1,
                        "message": f"{late_pkg} loaded after hyperref",
                        "root_cause": f"Load {late_pkg} before hyperref to avoid macro redefinition conflicts.",
                    }
                )

    # Cross-ref & bib check
    undefined_refs = sorted({r for r, _, _ in refs if r not in labels})
    undefined_cites = sorted({k for k, _, _ in cites if k not in bib_keys})
    for ur in undefined_refs:
        loc = next(((f, ln) for r, f, ln in refs if r == ur), ("", 0))
        diagnostics.append(
            {
                "severity": "error",
                "category": "undefined_reference_or_citation",
                "file": loc[0],
                "line": loc[1],
                "message": f"Undefined reference \\ref{{{ur}}}",
                "root_cause": f"No matching \\label{{{ur}}} found in project .tex files.",
            }
        )
    for uc in undefined_cites:
        loc = next(((f, ln) for k, f, ln in cites if k == uc), ("", 0))
        diagnostics.append(
            {
                "severity": "error",
                "category": "undefined_reference_or_citation",
                "file": loc[0],
                "line": loc[1],
                "message": f"Undefined citation \\cite{{{uc}}}",
                "root_cause": f"Citation key '{uc}' missing from .bib and \\bibitem entries.",
            }
        )

    for lf in log_files:
        diagnostics.extend(parse_tex_log(lf.read_text(encoding="utf-8", errors="replace"), lf.relative_to(input_dir).as_posix()))

    tools = detect_tools()
    unicode_pkgs = {"fontspec", "xeCJK", "ctex"}
    engine = "xelatex" if (unicode_pkgs & set(packages_order)) else "pdflatex"

    compile_status = {
        "compiler_status": "not_run",
        "compile_passed": False,
        "engine_used": engine,
        "error_count": sum(1 for d in diagnostics if d["severity"] == "error"),
        "warning_count": sum(1 for d in diagnostics if d["severity"] == "warning"),
    }

    if run_compile:
        if not tools.get(engine):
            compile_status["compiler_status"] = "compiler_unavailable"
        elif main_tex is None:
            compile_status["compiler_status"] = "failed"
        else:
            compile_dir = (work_dir or input_dir) / "compile_build"
            shutil.copytree(input_dir, compile_dir, dirs_exist_ok=True)
            target_tex = compile_dir / main_tex.relative_to(input_dir)
            cmd = [tools[engine], "-interaction=nonstopmode", "-halt-on-error", target_tex.name]
            proc = subprocess.run(cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False)
            if proc.returncode == 0 and bib_files and tools.get("biber" if uses_biber else "bibtex"):
                bib_tool = tools["biber" if uses_biber else "bibtex"]
                subprocess.run([bib_tool, target_tex.stem], cwd=target_tex.parent, capture_output=True, text=True, check=False)
                subprocess.run(cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False)
                proc = subprocess.run(cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False)
            compile_status["compiler_status"] = "passed" if proc.returncode == 0 else "failed"
            compile_status["compile_passed"] = proc.returncode == 0

    passes = [engine, "biber" if uses_biber else "bibtex", engine, engine] if bib_files else [engine, engine]
    return {
        "case_id": case_data.get("case_id", ""),
        "tools_available": {k: bool(v) for k, v in tools.items()},
        "project_inventory": {
            "main_tex": main_tex.relative_to(input_dir).as_posix() if main_tex else "",
            "tex_files": [p.relative_to(input_dir).as_posix() for p in tex_files],
            "bib_files": [p.relative_to(input_dir).as_posix() for p in bib_files],
            "log_files": [p.relative_to(input_dir).as_posix() for p in log_files],
            "cls_sty_files": cls_sty_files,
            "document_classes": doc_classes,
            "packages_order": packages_order,
        },
        "compile_status": compile_status,
        "compile_diagnostics": diagnostics,
        "cross_ref_and_bib_audit": {
            "defined_labels_count": len(labels),
            "defined_bib_keys_count": len(bib_keys),
            "undefined_refs": undefined_refs,
            "undefined_cites": undefined_cites,
        },
        "reproducible_build_recipe": {
            "engine": engine,
            "passes": passes,
            "commands": [f"{p} {main_tex.name if main_tex else 'main.tex'}" for p in passes],
            "required_packages": sorted(set(packages_order)),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and optionally compile a LaTeX project.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--compile", action="store_true")
    parser.add_argument("--work-dir", default="")
    args = parser.parse_args()

    in_dir = Path(args.input_dir)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    rep = analyze_project(in_dir, run_compile=args.compile, work_dir=Path(args.work_dir) if args.work_dir else None)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"case_id": rep["case_id"], "compile_status": rep["compile_status"], "diagnostics": len(rep["compile_diagnostics"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
