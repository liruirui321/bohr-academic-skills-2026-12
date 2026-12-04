#!/usr/bin/env python3
"""
Deterministic LaTeX project auditor, .log/.blg root-cause parser, live multi-pass
compiler wrapper, and output_contract result.json emitter for product-arena-07-865de7e4.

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
GRAPHICS_RE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}")
GRAPHICSPATH_RE = re.compile(r"\\graphicspath\{((?:\{[^}]+\}\s*)+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
REF_RE = re.compile(r"\\(?:eq|page|c|C|auto|name)?ref\{([^}]+)\}")
CITE_RE = re.compile(r"\\(?:cite[pt]?|textcite|parencite|autocite|footcite|fullcite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
BEGIN_ENV_RE = re.compile(r"\\begin\{([A-Za-z0-9_*]+)\}")
END_ENV_RE = re.compile(r"\\end\{([A-Za-z0-9_*]+)\}")
BIB_KEY_RE = re.compile(r"@(?!string\b|preamble\b|comment\b)[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", re.I)
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}")
TABULAR_SPEC_RE = re.compile(r"\\begin\{(?:tabular|tabularx|longtable)\}(?:\{[^}]*\})?\{([^}]+)\}")

IMAGE_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", "compile_build"}


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('.') over an arbitrary cwd."""
    if explicit:
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for cand in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if cand.exists() and cand.is_dir():
            return cand, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    if input_dir:
        candidates.append(input_dir / "case.json")
    candidates.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    if input_dir and input_dir.exists():
        found = sorted(input_dir.rglob("case.json"))
        if found:
            return found[0]
    return None


def default_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    return Path("/app/output") if Path("/app").exists() else Path("output")


def strip_tex_comments(line: str) -> str:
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


def count_unescaped_dollars(line: str) -> tuple[int, int]:
    """Return (single_dollar_count, double_dollar_count) on comment-stripped line."""
    single = 0
    double = 0
    i = 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line):
            i += 2
            continue
        if line[i] == "$":
            if i + 1 < len(line) and line[i + 1] == "$":
                double += 1
                i += 2
                continue
            single += 1
        i += 1
    return single, double


def count_tabular_cols(spec: str) -> int:
    clean = re.sub(r"@\{[^}]*\}|\*\{\d+\}\{[^}]*\}|[|!]", "", spec)
    # Handle *{n}{col} separately
    total = 0
    for m in re.finditer(r"\*\{(\d+)\}\{([^}]+)\}", spec):
        total += int(m.group(1)) * count_tabular_cols(m.group(2))
    total += len(re.findall(r"[lcrpXmSb]", clean))
    return total


def check_syntax_and_math(text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    brace_depth = 0
    env_stack: list[tuple[str, int]] = []
    display_bracket_open: int | None = None
    inline_paren_open: int | None = None

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = strip_tex_comments(raw_line)
        i = 0
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                two = line[i : i + 2]
                if two == "\\[":
                    if display_bracket_open is not None:
                        diags.append({
                            "severity": "error", "category": "math_mode_error",
                            "file": rel_path, "line": lineno,
                            "message": "Nested \\[ inside unclosed display math",
                            "root_cause": f"Previous \\[ at L{display_bracket_open} was not closed with \\].",
                        })
                    display_bracket_open = lineno
                elif two == "\\]":
                    if display_bracket_open is None:
                        diags.append({
                            "severity": "error", "category": "math_mode_error",
                            "file": rel_path, "line": lineno,
                            "message": "Unmatched \\] without opening \\[",
                            "root_cause": "Missing \\[ before \\].",
                        })
                    else:
                        display_bracket_open = None
                elif two == "\\(":
                    inline_paren_open = lineno
                elif two == "\\)":
                    if inline_paren_open is None:
                        diags.append({
                            "severity": "error", "category": "math_mode_error",
                            "file": rel_path, "line": lineno,
                            "message": "Unmatched \\) without opening \\(",
                            "root_cause": "Missing \\( before \\).",
                        })
                    else:
                        inline_paren_open = None
                i += 2
                continue
            if line[i] == "{":
                brace_depth += 1
            elif line[i] == "}":
                brace_depth -= 1
                if brace_depth < 0:
                    diags.append({
                        "severity": "error", "category": "brace_or_environment_mismatch",
                        "file": rel_path, "line": lineno,
                        "message": "Extra closing brace '}'",
                        "root_cause": "Unmatched '}' closes scope prematurely.",
                    })
                    brace_depth = 0
            i += 1

        s_dol, d_dol = count_unescaped_dollars(line)
        if d_dol > 0:
            diags.append({
                "severity": "warning", "category": "math_mode_error",
                "file": rel_path, "line": lineno,
                "message": "Deprecated TeX $$...$$ display math delimiter detected; prefer \\[...\\] or align.",
                "root_cause": "Plain TeX $$ breaks amsmath spacing and fleqn alignment.",
            })
        if s_dol % 2 == 1:
            diags.append({
                "severity": "warning", "category": "math_mode_error",
                "file": rel_path, "line": lineno,
                "message": "Odd number of unescaped '$' on line (possible unclosed inline math)",
                "root_cause": "Inline math $...$ should open and close cleanly or escape literal \\$.",
            })

        for mb in BEGIN_ENV_RE.finditer(line):
            env_stack.append((mb.group(1), lineno))
        for me in END_ENV_RE.finditer(line):
            ename = me.group(1)
            if not env_stack:
                diags.append({
                    "severity": "error", "category": "brace_or_environment_mismatch",
                    "file": rel_path, "line": lineno,
                    "message": f"Stray \\end{{{ename}}} without matching \\begin",
                    "root_cause": f"Unmatched \\end{{{ename}}}.",
                })
            elif env_stack[-1][0] != ename:
                open_name, open_line = env_stack[-1]
                diags.append({
                    "severity": "error", "category": "brace_or_environment_mismatch",
                    "file": rel_path, "line": lineno,
                    "message": f"Environment mismatch: \\begin{{{open_name}}} at L{open_line} closed by \\end{{{ename}}}",
                    "root_cause": f"Expected \\end{{{open_name}}} before \\end{{{ename}}}.",
                })
            else:
                env_stack.pop()

    if brace_depth > 0:
        diags.append({
            "severity": "error", "category": "brace_or_environment_mismatch",
            "file": rel_path, "line": max(1, len(text.splitlines())),
            "message": f"Unclosed '{{' brace(s) remaining at EOF (depth={brace_depth})",
            "root_cause": "Missing closing brace '}' before end of file.",
        })
    if display_bracket_open is not None:
        diags.append({
            "severity": "error", "category": "math_mode_error",
            "file": rel_path, "line": display_bracket_open,
            "message": "Unclosed \\[ display math delimiter",
            "root_cause": "Missing \\] closing display math block.",
        })
    if inline_paren_open is not None:
        diags.append({
            "severity": "error", "category": "math_mode_error",
            "file": rel_path, "line": inline_paren_open,
            "message": "Unclosed \\( inline math delimiter",
            "root_cause": "Missing \\) closing inline math block.",
        })
    for open_name, open_line in env_stack:
        diags.append({
            "severity": "error", "category": "brace_or_environment_mismatch",
            "file": rel_path, "line": open_line,
            "message": f"Unclosed environment \\begin{{{open_name}}}",
            "root_cause": f"Missing \\end{{{open_name}}}.",
        })
    return diags


def parse_tex_log(log_text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    lines = log_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        # Match both classic `! Error` and `-file-line-error` (`./main.tex:18: Error`)
        flm = re.match(r"^(?:\./)?([^:\s]+\.tex):(\d+):\s*(.+)$", line)
        if line.startswith("! ") or flm:
            if flm:
                err_file = flm.group(1)
                line_no = int(flm.group(2))
                err_msg = flm.group(3).strip()
            else:
                err_file = rel_path
                err_msg = line[2:].strip()
                line_no = 0
                for j in range(i + 1, min(i + 10, len(lines))):
                    lm = re.match(r"^l\.(\d+)\s*(.*)$", lines[j])
                    if lm:
                        line_no = int(lm.group(1))
                        break
            cat = "undefined_control_sequence"
            el = err_msg.lower()
            if "file `" in el and "not found" in el:
                cat = "missing_package_or_cls"
            elif "missing $" in el or "display math" in el or "math mode" in el:
                cat = "math_mode_error"
            elif "ended by \\end" in el or "too many }" in el or "missing }" in el:
                cat = "brace_or_environment_mismatch"
            elif "font" in el:
                cat = "font_not_found"
            elif "extra alignment tab" in el or "misplaced \\noalign" in el:
                cat = "table_alignment_error"
            elif "runaway argument" in el:
                cat = "brace_or_environment_mismatch"
            diags.append({
                "severity": "error",
                "category": cat,
                "file": err_file,
                "line": line_no,
                "message": err_msg,
                "root_cause": err_msg,
            })
        elif "LaTeX Warning: Reference `" in line or "LaTeX Warning: Citation `" in line or "There were undefined references" in line:
            lm_ref = re.search(r"on input line (\d+)", line)
            diags.append({
                "severity": "warning",
                "category": "undefined_reference_or_citation",
                "file": rel_path,
                "line": int(lm_ref.group(1)) if lm_ref else 0,
                "message": line.strip(),
                "root_cause": "Unresolved reference or citation; verify \\label/.bib key or run another pass.",
            })
        elif line.startswith("Package ") and ("Error:" in line or "Warning:" in line):
            sev = "error" if "Error:" in line else "warning"
            lm_pkg = re.search(r"on input line (\d+)", line)
            diags.append({
                "severity": sev,
                "category": "package_runtime_diagnostic",
                "file": rel_path,
                "line": int(lm_pkg.group(1)) if lm_pkg else 0,
                "message": line.strip(),
                "root_cause": "Package-level conflict, missing option, or deprecated command.",
            })
        elif line.startswith("Overfull \\hbox") or line.startswith("Overfull \\vbox"):
            lm_ov = re.search(r"at lines? (\d+)", line)
            diags.append({
                "severity": "warning",
                "category": "float_or_overfull_box",
                "file": rel_path,
                "line": int(lm_ov.group(1)) if lm_ov else 0,
                "message": line.strip(),
                "root_cause": "Content overflows column/page box; wrap math/table or adjust column widths.",
            })
        elif "Rerun to get cross-references right" in line or "Label(s) may have changed" in line:
            diags.append({
                "severity": "warning",
                "category": "needs_extra_pass",
                "file": rel_path,
                "line": 0,
                "message": line.strip(),
                "root_cause": "Cross-references have not converged yet; run an additional LaTeX pass.",
            })
        i += 1
    return diags


def parse_blg_log(blg_text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    for lineno, line in enumerate(blg_text.splitlines(), start=1):
        s = line.strip()
        if not s:
            continue
        if s.startswith("Warning--") or "I didn't find a database entry for" in s:
            diags.append({
                "severity": "warning",
                "category": "bibtex_warning",
                "file": rel_path,
                "line": lineno,
                "message": s,
                "root_cause": "Missing .bib field, missing citation key, or BibTeX style warning.",
            })
        elif s.startswith("Repeated entry") or s.startswith("I found no ") or s.startswith("ERROR -"):
            diags.append({
                "severity": "error",
                "category": "bibtex_error",
                "file": rel_path,
                "line": lineno,
                "message": s,
                "root_cause": "BibTeX/Biber structural error in .bib or .aux citations.",
            })
    return diags


def detect_tools() -> dict[str, str | None]:
    tools = ("pdflatex", "xelatex", "lualatex", "latexmk", "bibtex", "biber", "pdftoppm", "pdfinfo")
    return {t: shutil.which(t) for t in tools}


def resolve_tex_include(base_dir: Path, raw_inc: str) -> Path | None:
    inc = raw_inc.strip()
    if not inc:
        return None
    for cand in (base_dir / inc, base_dir / f"{inc}.tex"):
        if cand.exists() and cand.is_file():
            return cand
    return None


def resolve_graphic(base_dir: Path, graphics_dirs: list[Path], raw_path: str) -> Path | None:
    g = raw_path.strip()
    if not g:
        return None
    search_roots = [base_dir, *graphics_dirs]
    for root in search_roots:
        direct = root / g
        if direct.exists() and direct.is_file():
            return direct
        if not direct.suffix:
            for ext in IMAGE_EXTS:
                cand = root / f"{g}{ext}"
                if cand.exists() and cand.is_file():
                    return cand
    return None


def analyze_project(
    input_dir: Path,
    run_compile: bool = False,
    work_dir: Path | None = None,
    case_json_path: Path | None = None,
    allow_recursive: bool = True,
) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data: dict[str, Any] = {}
    if resolved_case and resolved_case.exists():
        try:
            case_data = json.loads(resolved_case.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    # Materialize inline TeX/BibTeX if case.json embeds them and no .tex files exist
    materialized_dir: Path | None = None
    existing_tex = [
        p for p in (input_dir.rglob("*.tex") if allow_recursive else input_dir.glob("*.tex"))
        if not any(sd in p.parts for sd in SKIP_DIRS)
    ]
    if not existing_tex and case_data:
        inline_tex = case_data.get("latex_source") or case_data.get("tex_content") or case_data.get("manuscript_tex")
        if isinstance(inline_tex, str) and inline_tex.strip():
            materialized_dir = (work_dir or input_dir / ".tex_work") / "materialized_src"
            materialized_dir.mkdir(parents=True, exist_ok=True)
            (materialized_dir / "main.tex").write_text(inline_tex, encoding="utf-8")
            inline_bib = case_data.get("bib_content") or case_data.get("bibtex")
            if isinstance(inline_bib, str) and inline_bib.strip():
                (materialized_dir / "refs.bib").write_text(inline_bib, encoding="utf-8")
            scan_root = materialized_dir
            allow_recursive = True
        else:
            scan_root = input_dir
    else:
        scan_root = input_dir

    tex_files: list[Path] = []
    bib_files: list[Path] = []
    log_files: list[Path] = []
    cls_sty_files: list[str] = []
    asset_files: list[str] = []

    walker = scan_root.rglob("*") if allow_recursive else scan_root.iterdir()
    for p in sorted(walker):
        if not p.is_file() or any(sd in p.parts for sd in SKIP_DIRS):
            continue
        rel = p.relative_to(scan_root).as_posix()
        ext = p.suffix.lower()
        if ext == ".tex":
            tex_files.append(p)
        elif ext == ".bib":
            bib_files.append(p)
        elif ext in (".log", ".blg"):
            log_files.append(p)
        elif ext in (".cls", ".sty", ".bst"):
            cls_sty_files.append(rel)
        elif ext in IMAGE_EXTS:
            asset_files.append(rel)

    packages_order: list[str] = []
    labels: set[str] = set()
    refs: list[tuple[str, str, int]] = []
    cites: list[tuple[str, str, int]] = []
    bib_keys: set[str] = set()
    doc_classes: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    main_tex: Path | None = None
    uses_biber = False
    graphics_dirs: list[Path] = []
    evidence_candidates: list[dict[str, Any]] = []

    for bf in bib_files:
        btxt = bf.read_text(encoding="utf-8", errors="replace")
        for km in BIB_KEY_RE.finditer(btxt):
            bib_keys.add(km.group(1).strip())

    for tf in tex_files:
        rel = tf.relative_to(scan_root).as_posix()
        txt = tf.read_text(encoding="utf-8", errors="replace")
        if ("\\documentclass" in txt and "\\begin{document}" in txt) and main_tex is None:
            main_tex = tf
        elif "\\begin{document}" in txt and main_tex is None:
            main_tex = tf

        diagnostics.extend(check_syntax_and_math(txt, rel))

        for gp_m in GRAPHICSPATH_RE.finditer(txt):
            for dir_m in re.finditer(r"\{([^}]+)\}", gp_m.group(1)):
                gp = (tf.parent / dir_m.group(1).strip()).resolve()
                if gp.exists() and gp not in graphics_dirs:
                    graphics_dirs.append(gp)

        lines = txt.splitlines()
        for lineno, raw_line in enumerate(lines, start=1):
            line = strip_tex_comments(raw_line)
            for cm in DOC_CLASS_RE.finditer(line):
                doc_classes.append(cm.group(1).strip())
                evidence_candidates.append({"source_document_id": rel, "locator": f"L{lineno}", "verbatim_excerpt": raw_line.strip()})
            for pm in USEPACKAGE_RE.finditer(line):
                for pkg in [x.strip() for x in pm.group(1).split(",") if x.strip()]:
                    packages_order.append(pkg)
                    if pkg == "biblatex":
                        uses_biber = True
            for im in INPUT_RE.finditer(line):
                inc_target = im.group(1).strip()
                if resolve_tex_include(tf.parent, inc_target) is None and resolve_tex_include(scan_root, inc_target) is None:
                    diagnostics.append({
                        "severity": "error", "category": "missing_include_file",
                        "file": rel, "line": lineno,
                        "message": f"Included file '{inc_target}' not found",
                        "root_cause": f"\\input/\\include target '{inc_target}' does not exist in project.",
                    })
            for gm in GRAPHICS_RE.finditer(line):
                gpath = gm.group(1).strip()
                if resolve_graphic(tf.parent, graphics_dirs + [scan_root], gpath) is None:
                    diagnostics.append({
                        "severity": "warning", "category": "missing_figure_file",
                        "file": rel, "line": lineno,
                        "message": f"Figure '{gpath}' not found on disk",
                        "root_cause": f"Graphic '{gpath}' missing from source dir and \\graphicspath.",
                    })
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
                diagnostics.append({
                    "severity": "warning", "category": "float_or_overfull_box",
                    "file": rel, "line": lineno,
                    "message": "Found \\resizebox near table; consider tabularx/p{} columns + booktabs.",
                    "root_cause": "\\resizebox distorts table font sizes below template readability.",
                })

    if main_tex is None and tex_files:
        main_tex = tex_files[0]

    # Package ordering & conflict checks
    if "hyperref" in packages_order and "cleveref" in packages_order:
        if packages_order.index("cleveref") < packages_order.index("hyperref"):
            diagnostics.append({
                "severity": "error", "category": "package_load_order_conflict",
                "file": main_tex.relative_to(scan_root).as_posix() if main_tex else "preamble",
                "line": 1,
                "message": "cleveref loaded before hyperref",
                "root_cause": "cleveref must be loaded AFTER hyperref to patch reference hyperlinks properly.",
            })
    if "hyperref" in packages_order:
        h_idx = packages_order.index("hyperref")
        for late_pkg in ("natbib", "geometry", "algorithm", "algorithm2e", "amsmath", "booktabs"):
            if late_pkg in packages_order and packages_order.index(late_pkg) > h_idx:
                diagnostics.append({
                    "severity": "warning", "category": "package_load_order_conflict",
                    "file": main_tex.relative_to(scan_root).as_posix() if main_tex else "preamble",
                    "line": 1,
                    "message": f"{late_pkg} loaded after hyperref",
                    "root_cause": f"Load {late_pkg} before hyperref to avoid macro redefinition conflicts.",
                })
    if "natbib" in packages_order and "biblatex" in packages_order:
        diagnostics.append({
            "severity": "error", "category": "package_conflict",
            "file": main_tex.relative_to(scan_root).as_posix() if main_tex else "preamble",
            "line": 1,
            "message": "Both natbib and biblatex loaded",
            "root_cause": "natbib and biblatex are mutually incompatible; remove one or use biblatex natbib=true.",
        })
    if "subfigure" in packages_order and "subcaption" in packages_order:
        diagnostics.append({
            "severity": "error", "category": "package_conflict",
            "file": main_tex.relative_to(scan_root).as_posix() if main_tex else "preamble",
            "line": 1,
            "message": "Both subfigure and subcaption loaded",
            "root_cause": "Obsolete subfigure clashes with subcaption; migrate \\subfigure to \\subcaptionbox.",
        })

    # Cross-ref & bib check
    undefined_refs = sorted({r for r, _, _ in refs if r not in labels})
    undefined_cites = sorted({k for k, _, _ in cites if k not in bib_keys})
    cited_keys_set = {k for k, _, _ in cites}
    uncited_bib_keys = sorted(bib_keys - cited_keys_set)

    for ur in undefined_refs:
        loc = next(((f, ln) for r, f, ln in refs if r == ur), ("", 0))
        diagnostics.append({
            "severity": "error", "category": "undefined_reference_or_citation",
            "file": loc[0], "line": loc[1],
            "message": f"Undefined reference \\ref{{{ur}}}",
            "root_cause": f"No matching \\label{{{ur}}} found in project .tex files.",
        })
    for uc in undefined_cites:
        loc = next(((f, ln) for k, f, ln in cites if k == uc), ("", 0))
        diagnostics.append({
            "severity": "error", "category": "undefined_reference_or_citation",
            "file": loc[0], "line": loc[1],
            "message": f"Undefined citation \\cite{{{uc}}}",
            "root_cause": f"Citation key '{uc}' missing from .bib and \\bibitem entries.",
        })

    for lf in log_files:
        lrel = lf.relative_to(scan_root).as_posix()
        ltxt = lf.read_text(encoding="utf-8", errors="replace")
        if lf.suffix.lower() == ".blg":
            diagnostics.extend(parse_blg_log(ltxt, lrel))
        else:
            diagnostics.extend(parse_tex_log(ltxt, lrel))

    tools = detect_tools()
    unicode_pkgs = {"fontspec", "xeCJK", "ctex"}
    engine = "xelatex" if (unicode_pkgs & set(packages_order)) else "pdflatex"

    compile_status: dict[str, Any] = {
        "compiler_status": "not_run",
        "compile_passed": False,
        "engine_used": engine,
        "passes_executed": [],
        "pdf_generated": "",
        "error_count": sum(1 for d in diagnostics if d["severity"] == "error"),
        "warning_count": sum(1 for d in diagnostics if d["severity"] == "warning"),
    }

    compiled_pdf_path: Path | None = None
    live_log_diags: list[dict[str, Any]] = []

    if run_compile:
        if not tools.get(engine):
            compile_status["compiler_status"] = "compiler_unavailable"
            compile_status["missing_binary"] = engine
        elif main_tex is None:
            compile_status["compiler_status"] = "failed"
        else:
            compile_dir = (work_dir or scan_root) / "compile_build"
            if compile_dir.resolve() != scan_root.resolve():
                if compile_dir.exists():
                    shutil.rmtree(compile_dir)
                shutil.copytree(scan_root, compile_dir, ignore=shutil.ignore_patterns(*SKIP_DIRS))
            target_tex = compile_dir / main_tex.relative_to(scan_root)
            tex_cmd = [tools[engine], "-interaction=nonstopmode", "-file-line-error", target_tex.name]

            passes_run: list[str] = []
            proc = subprocess.run(tex_cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=90)
            passes_run.append(engine)

            aux_file = target_tex.with_suffix(".aux")
            bcf_file = target_tex.with_suffix(".bcf")
            needs_bib = bool(bib_files) or (aux_file.exists() and "\\bibdata" in aux_file.read_text(encoding="utf-8", errors="replace")) or bcf_file.exists()
            bib_bin = tools.get("biber" if uses_biber else "bibtex")
            if needs_bib and bib_bin:
                subprocess.run([bib_bin, target_tex.stem], cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=60)
                passes_run.append("biber" if uses_biber else "bibtex")
                proc = subprocess.run(tex_cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=90)
                passes_run.append(engine)

            # Converge cross-references
            proc = subprocess.run(tex_cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=90)
            passes_run.append(engine)

            live_log = target_tex.with_suffix(".log")
            live_blg = target_tex.with_suffix(".blg")
            if live_log.exists():
                live_log_diags.extend(parse_tex_log(live_log.read_text(encoding="utf-8", errors="replace"), main_tex.name))
            if live_blg.exists():
                live_log_diags.extend(parse_blg_log(live_blg.read_text(encoding="utf-8", errors="replace"), live_blg.name))

            pdf_out = target_tex.with_suffix(".pdf")
            has_live_errors = any(d["severity"] == "error" for d in live_log_diags)
            passed = (proc.returncode == 0) and pdf_out.exists() and pdf_out.stat().st_size > 0 and not has_live_errors

            compile_status["compiler_status"] = "passed" if passed else "failed"
            compile_status["compile_passed"] = passed
            compile_status["passes_executed"] = passes_run
            if pdf_out.exists():
                compiled_pdf_path = pdf_out
                compile_status["pdf_generated"] = pdf_out.name

            # Recompute diagnostics from live build when compile ran cleanly
            if live_log_diags:
                diagnostics = [d for d in diagnostics if not d["file"].endswith((".log", ".blg"))] + live_log_diags
                compile_status["error_count"] = sum(1 for d in diagnostics if d["severity"] == "error")
                compile_status["warning_count"] = sum(1 for d in diagnostics if d["severity"] == "warning")

    passes = [engine, "biber" if uses_biber else "bibtex", engine, engine] if bib_files else [engine, engine]
    report: dict[str, Any] = {
        "case_id": case_data.get("case_id", ""),
        "input_dir_resolved": str(input_dir),
        "tools_available": {k: bool(v) for k, v in tools.items()},
        "project_inventory": {
            "main_tex": main_tex.relative_to(scan_root).as_posix() if main_tex else "",
            "tex_files": [p.relative_to(scan_root).as_posix() for p in tex_files],
            "bib_files": [p.relative_to(scan_root).as_posix() for p in bib_files],
            "log_files": [p.relative_to(scan_root).as_posix() for p in log_files],
            "cls_sty_files": cls_sty_files,
            "asset_files": asset_files,
            "document_classes": sorted(set(doc_classes)),
            "packages_order": packages_order,
        },
        "compile_status": compile_status,
        "compile_diagnostics": diagnostics,
        "cross_ref_and_bib_audit": {
            "defined_labels_count": len(labels),
            "defined_bib_keys_count": len(bib_keys),
            "undefined_refs": undefined_refs,
            "undefined_cites": undefined_cites,
            "uncited_bib_keys": uncited_bib_keys,
        },
        "reproducible_build_recipe": {
            "engine": engine,
            "passes": passes,
            "commands": [f"{p} {main_tex.name if main_tex else 'main.tex'}" for p in passes],
            "required_packages": sorted(set(packages_order)),
        },
        "evidence_candidates": evidence_candidates[:10],
        "_compiled_pdf_path": str(compiled_pdf_path) if compiled_pdf_path else "",
        "_scan_root": str(scan_root),
    }
    return report


def emit_contract_result(
    report: dict[str, Any],
    case_data: dict[str, Any],
    out_dir: Path,
    change_log: list[dict[str, Any]] | None = None,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    scan_root = Path(report.get("_scan_root", "."))

    editable_files: list[str] = []
    for rel in report["project_inventory"].get("tex_files", []) + report["project_inventory"].get("bib_files", []):
        src = scan_root / rel
        dst = out_dir / rel
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            editable_files.append(rel)

    pdf_src_str = report.get("_compiled_pdf_path", "")
    rendered_previews: list[str] = []
    if pdf_src_str and Path(pdf_src_str).exists():
        pdf_src = Path(pdf_src_str)
        pdf_dst = out_dir / pdf_src.name
        if pdf_src.resolve() != pdf_dst.resolve():
            shutil.copy2(pdf_src, pdf_dst)
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm:
            subprocess.run(
                [pdftoppm, "-png", "-r", "120", "-l", "2", str(pdf_dst), str(out_dir / "preview_page")],
                capture_output=True, text=True, check=False, timeout=30,
            )
            rendered_previews = sorted(p.name for p in out_dir.glob("preview_page*.png"))

    cs = report["compile_status"]
    cstat = cs["compiler_status"]
    status = "success" if cstat == "passed" and cs["error_count"] == 0 else ("partial" if editable_files else "failed")
    status_reason = (
        f"Multi-pass {cs['engine_used']} compilation passed with 0 errors and {len(editable_files)} editable source(s)."
        if status == "success"
        else f"Static audit completed (compiler_status={cstat}, error_count={cs['error_count']}); see compile_diagnostics and uncertainties."
    )

    uncertainties: list[dict[str, Any]] = []
    if cstat != "passed":
        uncertainties.append({
            "issue_type": cstat,
            "description": f"Compilation did not pass (compiler_status={cstat}, errors={cs['error_count']}).",
        })
    if report["cross_ref_and_bib_audit"]["undefined_cites"]:
        uncertainties.append({
            "issue_type": "missing_bib_entries",
            "description": f"Undefined citations remain: {report['cross_ref_and_bib_audit']['undefined_cites']}",
        })

    evidence: list[dict[str, Any]] = []
    for idx, cand in enumerate(report.get("evidence_candidates", [])[:5], start=1):
        evidence.append({
            "element_id": f"EV-{idx}",
            "source_document_id": cand["source_document_id"],
            "locator": cand["locator"],
            "verbatim_excerpt": cand["verbatim_excerpt"],
        })
    if not evidence:
        for idx, d in enumerate(report["compile_diagnostics"][:3], start=1):
            evidence.append({
                "element_id": f"EV-DIAG-{idx}",
                "source_document_id": d["file"],
                "locator": f"L{d['line']}",
                "verbatim_excerpt": d["message"],
            })

    main_tex_rel = report["project_inventory"].get("main_tex") or (editable_files[0] if editable_files else "")
    main_tex_text = (out_dir / main_tex_rel).read_text(encoding="utf-8", errors="replace") if main_tex_rel and (out_dir / main_tex_rel).exists() else ""

    clean_result_payload = {
        "project_inventory": report["project_inventory"],
        "compile_status": report["compile_status"],
        "compile_diagnostics": report["compile_diagnostics"],
        "cross_ref_and_bib_audit": report["cross_ref_and_bib_audit"],
        "editable_tex_files": editable_files,
        "rendered_previews": rendered_previews,
        "reproducible_build_recipe": report["reproducible_build_recipe"],
        "change_log": change_log or [{"action": "audit_and_build", "detail": status_reason}],
    }

    res_obj: dict[str, Any] = {
        "case_id": report.get("case_id") or case_data.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": clean_result_payload,
        "evidence": evidence,
        "uncertainties": uncertainties,
    }

    # Dynamically honor any extra output_contract keys from case.json
    contract = case_data.get("output_contract", {})
    if isinstance(contract, dict):
        if "deliverable" in contract and "deliverable" not in res_obj:
            res_obj["deliverable"] = {
                "format": "latex",
                "main_tex": main_tex_rel,
                "editable_files": editable_files,
                "text": main_tex_text,
            }
        if "preserved_facts" in contract and "preserved_facts" not in res_obj:
            res_obj["preserved_facts"] = {
                "defined_labels_count": report["cross_ref_and_bib_audit"]["defined_labels_count"],
                "defined_bib_keys_count": report["cross_ref_and_bib_audit"]["defined_bib_keys_count"],
                "document_classes": report["project_inventory"]["document_classes"],
            }
        if "evidence_map" in contract and "evidence_map" not in res_obj:
            res_obj["evidence_map"] = evidence
        if "change_log" in contract and "change_log" not in res_obj:
            res_obj["change_log"] = clean_result_payload["change_log"]
        for k, spec in contract.items():
            if k not in res_obj and not (isinstance(spec, dict) and spec.get("type") == "path"):
                res_obj[k] = clean_result_payload.get(k, clean_result_payload)

    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return res_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and optionally compile a LaTeX project.")
    parser.add_argument("--input-dir", default="", help="Project directory (auto-discovers /input, /app/input, input, .)")
    parser.add_argument("--case-json", default="", help="Optional path to case.json")
    parser.add_argument("--out", default="", help="Path for audit JSON report")
    parser.add_argument("--compile", action="store_true", help="Run multi-pass LaTeX compilation")
    parser.add_argument("--work-dir", default="", help="Working directory for isolated compile_build")
    parser.add_argument("--emit-result", action="store_true", help="Write result.json and copy editable sources into --out-dir")
    parser.add_argument("--out-dir", default="", help="Output directory for deliverables (default /app/output or ./output)")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    case_path = discover_case_json(args.case_json, in_dir)
    work_dir = Path(args.work_dir) if args.work_dir else (Path("/app/work") if Path("/app").exists() else Path("work"))

    rep = analyze_project(in_dir, run_compile=args.compile, work_dir=work_dir, case_json_path=case_path, allow_recursive=allow_rec)

    public_rep = {k: v for k, v in rep.items() if not k.startswith("_")}
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(public_rep, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.emit_result:
        case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.exists()) else {}
        out_dir = default_out_dir(args.out_dir)
        emit_contract_result(rep, case_data, out_dir)

    print(json.dumps({
        "case_id": rep["case_id"],
        "main_tex": rep["project_inventory"]["main_tex"],
        "compile_status": rep["compile_status"],
        "diagnostics": len(rep["compile_diagnostics"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
