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
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}")
TABULAR_BEGIN_RE = re.compile(r"\\begin\{(tabular\*?|tabularx|longtable)\}(?:\[[^\]]*\])?\s*\{")
SAFE_ARG_CMD_RE = re.compile(r"\\(?:label|(?:eq|page|c|C|auto|name)?ref|(?:cite[pt]?|textcite|parencite|autocite|footcite|fullcite)\*?(?:\[[^\]]*\]){0,2}|includegraphics(?:\[[^\]]*\])?|input|include|bibliography|bibliographystyle|url|href)\{")

MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*", "eqnarray", "eqnarray*", "displaymath", "math", "flalign", "flalign*"}
ALIGN_ENVS = MATH_ENVS | {"tabular", "tabular*", "tabularx", "longtable", "array", "aligned", "cases", "matrix", "pmatrix", "bmatrix", "vmatrix", "split"}
VERBATIM_ENVS = {"verbatim", "verbatim*", "lstlisting", "minted"}
IMAGE_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", "compile_build"}


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    if explicit and Path(explicit).exists():
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for cand in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if cand.is_dir() and any(cand.iterdir()):
            return cand, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit and Path(explicit).exists() else []) + ([input_dir / "case.json"] if input_dir else []) + [
        Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")
    ]
    hit = next((c for c in cands if c.is_file()), None)
    return hit or (sorted(input_dir.rglob("case.json"))[0] if input_dir and input_dir.exists() and list(input_dir.rglob("case.json")) else None)


def default_out_dir(explicit: str = "") -> Path:
    return Path(explicit) if explicit else (Path("/app/output") if Path("/app").exists() else Path("output"))


def _find_unescaped_percent(line: str) -> int:
    i = 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line):
            i += 2
            continue
        if line[i] == "%":
            return i
        i += 1
    return -1


def strip_tex_comments(line: str) -> str:
    idx = _find_unescaped_percent(line)
    return line[:idx] if idx >= 0 else line


def extract_bib_keys(text: str) -> set[str]:
    """Brace-balanced BibTeX key extractor that cleanly ignores @comment/@preamble/@string."""
    keys: set[str] = set()
    at_re = re.compile(r"@([A-Za-z]+)\s*([{(])")
    pos, n = 0, len(text)
    while pos < n:
        m = at_re.search(text, pos)
        if not m:
            break
        etype, open_ch = m.group(1).lower(), m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        depth, i = 1, m.end()
        while i < n and depth > 0:
            if text[i] == "\\" and i + 1 < n:
                i += 2
                continue
            depth += (1 if text[i] == open_ch else (-1 if text[i] == close_ch else 0))
            i += 1
        block = text[m.end() : i - 1] if depth == 0 else text[m.end() :]
        pos = i
        if etype in ("comment", "preamble", "string"):
            continue
        if "," in block:
            k = block.split(",", 1)[0].strip()
            if k:
                keys.add(k)
    return keys


def _read_braced(text: str, start: int) -> tuple[str, int]:
    depth, i = 1, start
    while i < len(text) and depth > 0:
        if text[i] == "\\" and i + 1 < len(text):
            i += 2
            continue
        depth += (1 if text[i] == "{" else (-1 if text[i] == "}" else 0))
        i += 1
    return (text[start : i - 1] if depth == 0 else text[start:]), i


def count_tabular_cols(spec: str) -> int:
    """Count tabular columns accurately, handling S[table-format=1.2], p{2cm}, >{...}, @{...}, *{n}{spec}."""
    spec = re.sub(r"\[[^\]]*\]", "", spec)
    spec = re.sub(r"[<>@!]\{[^{}]*\}", "", spec)
    total = 0
    def _rep(m: re.Match[str]) -> str:
        nonlocal total
        total += int(m.group(1)) * count_tabular_cols(m.group(2))
        return ""
    prev = None
    while prev != spec:
        prev = spec
        spec = re.sub(r"\*\{(\d+)\}\{([^{}]*)\}", _rep, spec)
    spec = re.sub(r"[pmb]\{[^{}]*\}", "p", spec)
    return total + len(re.findall(r"[lcrpXSb]", spec))


def _mask_safe_args(line: str) -> str:
    """Replace contents of \\label{...}, \\ref{...}, \\cite{...}, \\includegraphics{...}, \\input{...} with spaces."""
    out = list(line)
    for m in SAFE_ARG_CMD_RE.finditer(line):
        depth, j = 1, m.end()
        while j < len(line) and depth > 0:
            if line[j] == "{":
                depth += 1
            elif line[j] == "}":
                depth -= 1
            if depth > 0:
                out[j] = " "
            j += 1
    # Mask \verb|...|
    for vm in re.finditer(r"\\verb\*?(\S).*?\1", line):
        for k in range(vm.start(), vm.end()):
            out[k] = " "
    return "".join(out)


def _count_row_cols(row_text: str) -> int | None:
    """Count cells in a tabular row, accounting for \\multicolumn and skipping pure rule rows."""
    cleaned = re.sub(r"\\(?:hline|toprule|midrule|bottomrule|noalign)\b|\\(?:cline|cmidrule)(?:\([^)]*\))?\{[^}]*\}", "", row_text).strip()
    if not cleaned:
        return None
    extra_span = sum(max(0, int(m.group(1)) - 1) for m in re.finditer(r"\\multicolumn\{(\d+)\}", cleaned))
    amps, depth, i = 0, 0, 0
    while i < len(cleaned):
        if cleaned[i] == "\\" and i + 1 < len(cleaned):
            i += 2
            continue
        if cleaned[i] == "{":
            depth += 1
        elif cleaned[i] == "}":
            depth = max(0, depth - 1)
        elif cleaned[i] == "&" and depth == 0:
            amps += 1
        i += 1
    return amps + 1 + extra_span


def _diag(severity: str, category: str, file: str, line: int, message: str, root_cause: str) -> dict[str, Any]:
    return {"severity": severity, "category": category, "file": file, "line": line, "message": message, "root_cause": root_cause}


def check_syntax_and_math(text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    brace_depth = 0
    env_stack: list[tuple[str, int]] = []
    display_open: int | None = None
    paren_open: int | None = None
    in_inline_dollar = False
    tab_stack: list[tuple[str, int, list[str], int]] = []  # (env_name, expected_cols, buf_parts, start_line)

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        in_verb = any(e in VERBATIM_ENVS for e, _ in env_stack)
        pct = _find_unescaped_percent(raw_line)
        if not in_verb and pct >= 0:
            prefix, suffix = raw_line[:pct], raw_line[pct + 1 :]
            if (pct > 0 and prefix[-1].isdigit() and not re.search(r"\\(?:url|href)\{[^}]*$", prefix)) or (prefix.count("{") > prefix.count("}") and "}" in suffix):
                diags.append(_diag("error", "unescaped_percent_comment", rel_path, lineno, f"Possible unescaped '%' near '{prefix[-8:]}%' truncates line", "Escape literal percent as \\% so remainder of line is not commented out."))
        line = raw_line[:pct] if pct >= 0 else raw_line
        if not in_verb:
            masked = _mask_safe_args(line)
            i = 0
            while i < len(line):
                if line[i] == "\\" and i + 1 < len(line):
                    two = line[i : i + 2]
                    if two == "\\[":
                        if display_open is not None:
                            diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Nested \\[ inside unclosed display math", f"Previous \\[ at L{display_open} was not closed."))
                        display_open = lineno
                    elif two == "\\]":
                        if display_open is None:
                            diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Unmatched \\] without opening \\[", "Missing \\[ before \\]."))
                        display_open = None
                    elif two == "\\(":
                        paren_open = lineno
                    elif two == "\\)":
                        if paren_open is None:
                            diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Unmatched \\) without opening \\(", "Missing \\( before \\)."))
                        paren_open = None
                    i += 2
                    continue
                ch = line[i]
                if ch == "{":
                    brace_depth += 1
                elif ch == "}":
                    brace_depth -= 1
                    if brace_depth < 0:
                        diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, lineno, "Extra closing brace '}'", "Unmatched '}' closes scope prematurely."))
                        brace_depth = 0
                elif ch == "$":
                    if i + 1 < len(line) and line[i + 1] == "$":
                        diags.append(_diag("warning", "math_mode_error", rel_path, lineno, "Deprecated TeX $$...$$ display math delimiter detected; prefer \\[...\\] or align.", "Plain TeX $$ breaks amsmath spacing."))
                        i += 2
                        continue
                    in_inline_dollar = not in_inline_dollar
                elif masked[i] in ("_", "&"):
                    in_math = in_inline_dollar or display_open is not None or paren_open is not None or any(e in MATH_ENVS for e, _ in env_stack)
                    in_align = any(e in ALIGN_ENVS for e, _ in env_stack)
                    if masked[i] == "_" and not in_math:
                        diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Unescaped '_' outside math mode", "Escape literal underscore as \\_ or wrap math expression in $...$."))
                    elif masked[i] == "&" and not in_align:
                        diags.append(_diag("error", "table_alignment_error", rel_path, lineno, "Unescaped '&' outside tabular/alignment environment", "Escape literal ampersand as \\& in body text."))
                i += 1
            if in_inline_dollar:
                diags.append(_diag("warning", "math_mode_error", rel_path, lineno, "Odd number of unescaped '$' on line (possible unclosed inline math)", "Close $...$ or escape literal \\$."))
                in_inline_dollar = False

        # Tabular row column checking
        tm = TABULAR_BEGIN_RE.search(line)
        if tm:
            t_env = tm.group(1)
            spec, end_pos = _read_braced(line, tm.end())
            if t_env in ("tabularx", "tabular*"):
                rest = line[end_pos:].lstrip()
                if rest.startswith("{"):
                    spec, off = _read_braced(rest, 1)
                    end_pos = len(line) - len(rest) + off
            tab_stack.append((t_env, count_tabular_cols(spec), [], lineno))
            after_begin = line[end_pos:]
            line_for_tab = after_begin if after_begin.strip() else ""
        else:
            line_for_tab = line

        if tab_stack and not tm:
            pass
        if tab_stack and line_for_tab:
            t_env, exp_cols, buf, start_ln = tab_stack[-1]
            end_m = re.search(rf"\\end\{{{re.escape(t_env)}\}}", line_for_tab)
            body_part = line_for_tab[: end_m.start()] if end_m else line_for_tab
            chunks = re.split(r"(?:\\\\|\\tabularnewline)(?:\[[^\]]*\])?", body_part)
            for idx_c, ch_txt in enumerate(chunks):
                buf.append(ch_txt)
                if idx_c < len(chunks) - 1 or end_m:
                    full_row = " ".join(buf).strip()
                    buf.clear()
                    actual = _count_row_cols(full_row)
                    if actual is not None and exp_cols > 0 and actual != exp_cols:
                        diags.append(_diag("error", "table_alignment_error", rel_path, lineno, f"Tabular row has {actual} column(s), expected {exp_cols}", f"Row cell count ({actual}) disagrees with {{{exp_cols}-col}} spec."))
            if end_m:
                tab_stack.pop()

        for mb in BEGIN_ENV_RE.finditer(line):
            env_stack.append((mb.group(1), lineno))
        for me in END_ENV_RE.finditer(line):
            ename = me.group(1)
            if not env_stack:
                diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, lineno, f"Stray \\end{{{ename}}} without matching \\begin", f"Unmatched \\end{{{ename}}}."))
            elif env_stack[-1][0] != ename:
                oname, oline = env_stack[-1]
                diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, lineno, f"Environment mismatch: \\begin{{{oname}}} at L{oline} closed by \\end{{{ename}}}", f"Expected \\end{{{oname}}}."))
            else:
                env_stack.pop()

    last_ln = max(1, len(text.splitlines()))
    if brace_depth > 0:
        diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, last_ln, f"Unclosed '{{' brace(s) remaining at EOF (depth={brace_depth})", "Missing closing brace '}'."))
    if display_open is not None:
        diags.append(_diag("error", "math_mode_error", rel_path, display_open, "Unclosed \\[ display math delimiter", "Missing \\] closing display math."))
    if paren_open is not None:
        diags.append(_diag("error", "math_mode_error", rel_path, paren_open, "Unclosed \\( inline math delimiter", "Missing \\) closing inline math."))
    for oname, oline in env_stack:
        diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, oline, f"Unclosed environment \\begin{{{oname}}}", f"Missing \\end{{{oname}}}."))
    return diags


def parse_tex_log(log_text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    lines = log_text.splitlines()
    for i, line in enumerate(lines):
        flm = re.match(r"^(?:\./)?([^:\s]+\.tex):(\d+):\s*(.+)$", line)
        if line.startswith("! ") or flm:
            err_file = flm.group(1) if flm else rel_path
            line_no = int(flm.group(2)) if flm else next((int(lm.group(1)) for j in range(i + 1, min(i + 10, len(lines))) if (lm := re.match(r"^l\.(\d+)", lines[j]))), 0)
            err_msg = (flm.group(3) if flm else line[2:]).strip()
            el = err_msg.lower()
            cat = "missing_package_or_cls" if ("file `" in el and "not found" in el) else (
                "math_mode_error" if ("missing $" in el or "display math" in el or "math mode" in el) else (
                    "brace_or_environment_mismatch" if ("ended by \\end" in el or "too many }" in el or "missing }" in el or "runaway argument" in el) else (
                        "font_not_found" if "font" in el else (
                            "table_alignment_error" if ("extra alignment tab" in el or "misplaced \\noalign" in el or "alignment tab" in el) else "undefined_control_sequence"
                        )
                    )
                )
            )
            diags.append(_diag("error", cat, err_file, line_no, err_msg, err_msg))
        elif "LaTeX Warning: Reference `" in line or "LaTeX Warning: Citation `" in line or "There were undefined references" in line:
            lm = re.search(r"on input line (\d+)", line)
            diags.append(_diag("warning", "undefined_reference_or_citation", rel_path, int(lm.group(1)) if lm else 0, line.strip(), "Unresolved reference or citation."))
        elif line.startswith("Package ") and ("Error:" in line or "Warning:" in line):
            lm = re.search(r"on input line (\d+)", line)
            diags.append(_diag("error" if "Error:" in line else "warning", "package_runtime_diagnostic", rel_path, int(lm.group(1)) if lm else 0, line.strip(), "Package-level conflict or missing option."))
        elif line.startswith(("Overfull \\hbox", "Overfull \\vbox")):
            lm = re.search(r"at lines? (\d+)", line)
            diags.append(_diag("warning", "float_or_overfull_box", rel_path, int(lm.group(1)) if lm else 0, line.strip(), "Content overflows column/page box."))
        elif "Rerun to get cross-references right" in line or "Label(s) may have changed" in line:
            diags.append(_diag("warning", "needs_extra_pass", rel_path, 0, line.strip(), "Run an additional LaTeX pass."))
    return diags


def parse_blg_log(blg_text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    for lineno, s in enumerate((ln.strip() for ln in blg_text.splitlines()), start=1):
        if s.startswith("Warning--") or "I didn't find a database entry for" in s:
            diags.append(_diag("warning", "bibtex_warning", rel_path, lineno, s, "Missing .bib field or citation key."))
        elif s.startswith(("Repeated entry", "I found no ", "ERROR -")):
            diags.append(_diag("error", "bibtex_error", rel_path, lineno, s, "BibTeX/Biber structural error."))
    return diags


def detect_tools() -> dict[str, str | None]:
    return {t: shutil.which(t) for t in ("pdflatex", "xelatex", "lualatex", "latexmk", "bibtex", "biber", "pdftoppm", "pdfinfo")}


def resolve_tex_include(base_dir: Path, raw_inc: str) -> Path | None:
    inc = raw_inc.strip()
    return next((c for c in (base_dir / inc, base_dir / f"{inc}.tex") if inc and c.is_file()), None)


def resolve_graphic(base_dir: Path, graphics_dirs: list[Path], raw_path: str) -> Path | None:
    g = raw_path.strip()
    if not g:
        return None
    for root in [base_dir, *graphics_dirs]:
        if (root / g).is_file():
            return root / g
        if not (root / g).suffix:
            for ext in IMAGE_EXTS:
                if (cand := root / f"{g}{ext}").is_file():
                    return cand
    return None


def analyze_project(input_dir: Path, run_compile: bool = False, work_dir: Path | None = None, case_json_path: Path | None = None, allow_recursive: bool = True) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data = json.loads(resolved_case.read_text(encoding="utf-8")) if (resolved_case and resolved_case.exists()) else {}

    existing_tex = [p for p in (input_dir.rglob("*.tex") if allow_recursive else input_dir.glob("*.tex")) if not any(sd in p.parts for sd in SKIP_DIRS)]
    scan_root = input_dir
    if not existing_tex and case_data:
        inline_tex = case_data.get("latex_source") or case_data.get("tex_content") or case_data.get("manuscript_tex")
        if isinstance(inline_tex, str) and inline_tex.strip():
            scan_root = (work_dir or input_dir / ".tex_work") / "materialized_src"
            scan_root.mkdir(parents=True, exist_ok=True)
            (scan_root / "main.tex").write_text(inline_tex, encoding="utf-8")
            inline_bib = case_data.get("bib_content") or case_data.get("bibtex")
            if isinstance(inline_bib, str) and inline_bib.strip():
                (scan_root / "refs.bib").write_text(inline_bib, encoding="utf-8")
            allow_recursive = True

    tex_files, bib_files, log_files, cls_sty_files, asset_files = [], [], [], [], []
    for p in sorted(scan_root.rglob("*") if allow_recursive else scan_root.iterdir()):
        if not p.is_file() or any(sd in p.parts for sd in SKIP_DIRS):
            continue
        rel, ext = p.relative_to(scan_root).as_posix(), p.suffix.lower()
        if ext == ".tex": tex_files.append(p)
        elif ext == ".bib": bib_files.append(p)
        elif ext in (".log", ".blg"): log_files.append(p)
        elif ext in (".cls", ".sty", ".bst"): cls_sty_files.append(rel)
        elif ext in IMAGE_EXTS: asset_files.append(rel)

    packages_order, doc_classes, diagnostics, evidence_candidates = [], [], [], []
    label_locs: dict[str, list[tuple[str, int]]] = {}
    refs: list[tuple[str, str, int]] = []
    cites: list[tuple[str, str, int]] = []
    bib_keys: set[str] = set()
    for bf in bib_files:
        bib_keys.update(extract_bib_keys(bf.read_text(encoding="utf-8", errors="replace")))

    main_tex = next((tf for tf in tex_files if "\\documentclass" in tf.read_text(encoding="utf-8", errors="replace")), tex_files[0] if tex_files else None)
    # Build ordered multi-file include graph from main_tex + remaining tex files
    include_graph: dict[str, list[str]] = {}
    ordered_tex: list[Path] = []
    visited: set[Path] = set()

    def _walk_tex(tf: Path) -> None:
        rtf = tf.resolve()
        if rtf in visited or not tf.exists():
            return
        visited.add(rtf)
        ordered_tex.append(tf)
        rel = tf.relative_to(scan_root).as_posix()
        children: list[str] = []
        for raw_ln in tf.read_text(encoding="utf-8", errors="replace").splitlines():
            for im in INPUT_RE.finditer(strip_tex_comments(raw_ln)):
                tgt = resolve_tex_include(tf.parent, im.group(1)) or resolve_tex_include(scan_root, im.group(1))
                if tgt is not None:
                    children.append(tgt.relative_to(scan_root).as_posix())
                    _walk_tex(tgt)
        include_graph[rel] = children

    if main_tex:
        _walk_tex(main_tex)
    for tf in tex_files:
        _walk_tex(tf)

    uses_biber = False
    graphics_dirs: list[Path] = []
    for tf in ordered_tex:
        rel = tf.relative_to(scan_root).as_posix()
        txt = tf.read_text(encoding="utf-8", errors="replace")
        diagnostics.extend(check_syntax_and_math(txt, rel))
        for gp_m in GRAPHICSPATH_RE.finditer(txt):
            for dir_m in re.finditer(r"\{([^}]+)\}", gp_m.group(1)):
                gp = (tf.parent / dir_m.group(1).strip()).resolve()
                if gp.exists() and gp not in graphics_dirs:
                    graphics_dirs.append(gp)
        for lineno, raw_line in enumerate(txt.splitlines(), start=1):
            line = strip_tex_comments(raw_line)
            for cm in DOC_CLASS_RE.finditer(line):
                doc_classes.append(cm.group(1).strip())
                evidence_candidates.append({"source_document_id": rel, "locator": f"L{lineno}", "verbatim_excerpt": raw_line.strip()})
            for pm in USEPACKAGE_RE.finditer(line):
                for pkg in (x.strip() for x in pm.group(1).split(",") if x.strip()):
                    packages_order.append(pkg)
                    if pkg == "biblatex":
                        uses_biber = True
            for im in INPUT_RE.finditer(line):
                inc = im.group(1).strip()
                if resolve_tex_include(tf.parent, inc) is None and resolve_tex_include(scan_root, inc) is None:
                    diagnostics.append(_diag("error", "missing_include_file", rel, lineno, f"Included file '{inc}' not found", f"\\input/\\include target '{inc}' missing."))
            for gm in GRAPHICS_RE.finditer(line):
                gp_str = gm.group(1).strip()
                if resolve_graphic(tf.parent, graphics_dirs + [scan_root], gp_str) is None:
                    diagnostics.append(_diag("warning", "missing_figure_file", rel, lineno, f"Figure '{gp_str}' not found on disk", f"Graphic '{gp_str}' missing."))
            for lm in LABEL_RE.finditer(line):
                label_locs.setdefault(lm.group(1).strip(), []).append((rel, lineno))
            for rm in REF_RE.finditer(line):
                refs.extend((r, rel, lineno) for r in (x.strip() for x in rm.group(1).split(",") if x.strip()))
            for cm in CITE_RE.finditer(line):
                cites.extend((k, rel, lineno) for k in (x.strip() for x in cm.group(1).split(",") if x.strip()))
            for bm in BIBITEM_RE.finditer(line):
                bib_keys.add(bm.group(1).strip())
            if "\\resizebox" in line and "tabular" in txt:
                diagnostics.append(_diag("warning", "float_or_overfull_box", rel, lineno, "Found \\resizebox near table; prefer tabularx/p{} + booktabs.", "\\resizebox distorts table readability."))

    # Package order & conflict rules
    main_rel = main_tex.relative_to(scan_root).as_posix() if main_tex else "preamble"
    if "hyperref" in packages_order and "cleveref" in packages_order and packages_order.index("cleveref") < packages_order.index("hyperref"):
        diagnostics.append(_diag("error", "package_load_order_conflict", main_rel, 1, "cleveref loaded before hyperref", "cleveref must be loaded AFTER hyperref."))
    if "hyperref" in packages_order:
        h_idx = packages_order.index("hyperref")
        for lp in ("natbib", "geometry", "algorithm", "algorithm2e", "amsmath", "booktabs"):
            if lp in packages_order and packages_order.index(lp) > h_idx:
                diagnostics.append(_diag("warning", "package_load_order_conflict", main_rel, 1, f"{lp} loaded after hyperref", f"Load {lp} before hyperref."))
    for p1, p2, msg in (("natbib", "biblatex", "Both natbib and biblatex loaded"), ("subfigure", "subcaption", "Both subfigure and subcaption loaded")):
        if p1 in packages_order and p2 in packages_order:
            diagnostics.append(_diag("error", "package_conflict", main_rel, 1, msg, f"{p1} and {p2} are incompatible."))

    # Cross-ref, duplicate labels & bib check
    labels = set(label_locs)
    duplicate_labels = sorted(k for k, locs in label_locs.items() if len(locs) > 1)
    for dl in duplicate_labels:
        f0, l0 = label_locs[dl][0]
        for fd, ld in label_locs[dl][1:]:
            diagnostics.append(_diag("error", "duplicate_label", fd, ld, f"Duplicate \\label{{{dl}}} (first defined at {f0}:L{l0})", "Each \\label must be unique."))
    undefined_refs = sorted({r for r, _, _ in refs if r not in labels})
    undefined_cites = sorted({k for k, _, _ in cites if k not in bib_keys})
    uncited_bib_keys = sorted(bib_keys - {k for k, _, _ in cites})
    for ur in undefined_refs:
        f, ln = next((f, ln) for r, f, ln in refs if r == ur)
        diagnostics.append(_diag("error", "undefined_reference_or_citation", f, ln, f"Undefined reference \\ref{{{ur}}}", f"No \\label{{{ur}}} found."))
    for uc in undefined_cites:
        f, ln = next((f, ln) for k, f, ln in cites if k == uc)
        diagnostics.append(_diag("error", "undefined_reference_or_citation", f, ln, f"Undefined citation \\cite{{{uc}}}", f"Citation key '{uc}' missing."))

    for lf in log_files:
        lrel, ltxt = lf.relative_to(scan_root).as_posix(), lf.read_text(encoding="utf-8", errors="replace")
        diagnostics.extend(parse_blg_log(ltxt, lrel) if lf.suffix.lower() == ".blg" else parse_tex_log(ltxt, lrel))

    tools = detect_tools()
    engine = "xelatex" if ({"fontspec", "xeCJK", "ctex"} & set(packages_order)) else "pdflatex"
    compile_status: dict[str, Any] = {
        "compiler_status": "not_run", "compile_passed": False, "engine_used": engine,
        "passes_executed": [], "pdf_generated": "",
        "error_count": sum(1 for d in diagnostics if d["severity"] == "error"),
        "warning_count": sum(1 for d in diagnostics if d["severity"] == "warning"),
    }
    compiled_pdf_path: Path | None = None
    if run_compile:
        if not tools.get(engine):
            compile_status.update(compiler_status="compiler_unavailable", missing_binary=engine)
        elif main_tex is None:
            compile_status["compiler_status"] = "failed"
        else:
            cdir = (work_dir or scan_root) / "compile_build"
            if cdir.resolve() != scan_root.resolve():
                if cdir.exists():
                    shutil.rmtree(cdir)
                shutil.copytree(scan_root, cdir, ignore=shutil.ignore_patterns(*SKIP_DIRS))
            target_tex = cdir / main_tex.relative_to(scan_root)
            tex_cmd = [tools[engine], "-interaction=nonstopmode", "-file-line-error", target_tex.name]
            passes_run = [engine]
            proc = subprocess.run(tex_cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=90)
            aux, bcf = target_tex.with_suffix(".aux"), target_tex.with_suffix(".bcf")
            needs_bib = bool(bib_files) or (aux.exists() and "\\bibdata" in aux.read_text(encoding="utf-8", errors="replace")) or bcf.exists()
            bib_bin = tools.get("biber" if uses_biber else "bibtex")
            if needs_bib and bib_bin:
                subprocess.run([bib_bin, target_tex.stem], cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=60)
                passes_run.append("biber" if uses_biber else "bibtex")
                proc = subprocess.run(tex_cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=90)
                passes_run.append(engine)
            proc = subprocess.run(tex_cmd, cwd=target_tex.parent, capture_output=True, text=True, check=False, timeout=90)
            passes_run.append(engine)

            live_diags: list[dict[str, Any]] = []
            if target_tex.with_suffix(".log").exists():
                live_diags.extend(parse_tex_log(target_tex.with_suffix(".log").read_text(encoding="utf-8", errors="replace"), main_tex.name))
            if target_tex.with_suffix(".blg").exists():
                live_diags.extend(parse_blg_log(target_tex.with_suffix(".blg").read_text(encoding="utf-8", errors="replace"), target_tex.with_suffix(".blg").name))
            pdf_out = target_tex.with_suffix(".pdf")
            passed = (proc.returncode == 0) and pdf_out.is_file() and pdf_out.stat().st_size > 0 and not any(d["severity"] == "error" for d in live_diags)
            compile_status.update(compiler_status="passed" if passed else "failed", compile_passed=passed, passes_executed=passes_run)
            if pdf_out.is_file():
                compiled_pdf_path = pdf_out
                compile_status["pdf_generated"] = pdf_out.name
            diagnostics = [d for d in diagnostics if not d["file"].endswith((".log", ".blg"))] + live_diags
            compile_status["error_count"] = sum(1 for d in diagnostics if d["severity"] == "error")
            compile_status["warning_count"] = sum(1 for d in diagnostics if d["severity"] == "warning")

    passes = [engine, "biber" if uses_biber else "bibtex", engine, engine] if bib_files else [engine, engine]
    has_xref = bool(undefined_refs or undefined_cites or duplicate_labels)
    status = "success" if (compile_status["compiler_status"] == "passed" and compile_status["error_count"] == 0 and not has_xref) else ("partial" if tex_files else "failed")
    uncertainties = [] if status == "success" else [{"issue_type": compile_status["compiler_status"], "description": f"compiler_status={compile_status['compiler_status']}, errors={compile_status['error_count']}"}]
    if undefined_cites:
        uncertainties.append({"issue_type": "missing_bib_entries", "description": f"Undefined citations: {undefined_cites}"})

    return {
        "case_id": case_data.get("case_id", ""),
        "status": status,
        "status_reason": f"Audited {len(tex_files)} .tex and {len(bib_files)} .bib file(s); compiler_status={compile_status['compiler_status']}, errors={compile_status['error_count']}.",
        "input_dir_resolved": str(input_dir),
        "tools_available": {k: bool(v) for k, v in tools.items()},
        "project_inventory": {
            "main_tex": main_rel if main_tex else "", "tex_files": [p.relative_to(scan_root).as_posix() for p in tex_files],
            "bib_files": [p.relative_to(scan_root).as_posix() for p in bib_files], "log_files": [p.relative_to(scan_root).as_posix() for p in log_files],
            "cls_sty_files": cls_sty_files, "asset_files": asset_files, "include_graph": include_graph,
            "document_classes": sorted(set(doc_classes)), "packages_order": packages_order,
        },
        "compile_status": compile_status,
        "compile_diagnostics": diagnostics,
        "cross_ref_and_bib_audit": {
            "defined_labels_count": len(labels), "defined_bib_keys_count": len(bib_keys),
            "duplicate_labels": duplicate_labels, "undefined_refs": undefined_refs,
            "undefined_cites": undefined_cites, "uncited_bib_keys": uncited_bib_keys,
        },
        "reproducible_build_recipe": {"engine": engine, "passes": passes, "commands": [f"{p} {main_tex.name if main_tex else 'main.tex'}" for p in passes], "required_packages": sorted(set(packages_order))},
        "evidence_candidates": evidence_candidates[:10],
        "uncertainties": uncertainties,
        "_compiled_pdf_path": str(compiled_pdf_path) if compiled_pdf_path else "",
        "_scan_root": str(scan_root),
    }


def emit_contract_result(report: dict[str, Any], case_data: dict[str, Any], out_dir: Path, change_log: list[dict[str, Any]] | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    scan_root = Path(report.get("_scan_root", "."))
    editable_files: list[str] = []
    for rel in report["project_inventory"].get("tex_files", []) + report["project_inventory"].get("bib_files", []):
        src, dst = scan_root / rel, out_dir / rel
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            editable_files.append(rel)

    pdf_src_str = report.get("_compiled_pdf_path", "")
    if pdf_src_str and Path(pdf_src_str).exists():
        pdf_src, pdf_dst = Path(pdf_src_str), out_dir / Path(pdf_src_str).name
        if pdf_src.resolve() != pdf_dst.resolve():
            shutil.copy2(pdf_src, pdf_dst)

    cs = report["compile_status"]
    cstat = cs["compiler_status"]
    status = report["status"]
    evidence = [{"element_id": f"EV-{i}", "source_document_id": c["source_document_id"], "locator": c["locator"], "verbatim_excerpt": c["verbatim_excerpt"]} for i, c in enumerate(report.get("evidence_candidates", [])[:5], start=1)]
    if not evidence:
        evidence = [{"element_id": f"EV-DIAG-{i}", "source_document_id": d["file"], "locator": f"L{d['line']}", "verbatim_excerpt": d["message"]} for i, d in enumerate(report["compile_diagnostics"][:3], start=1)]

    main_tex_rel = report["project_inventory"].get("main_tex") or (editable_files[0] if editable_files else "")
    main_tex_text = (out_dir / main_tex_rel).read_text(encoding="utf-8", errors="replace") if main_tex_rel and (out_dir / main_tex_rel).exists() else ""
    payload = {
        "project_inventory": report["project_inventory"], "compile_status": cs,
        "compile_diagnostics": report["compile_diagnostics"], "cross_ref_and_bib_audit": report["cross_ref_and_bib_audit"],
        "editable_tex_files": editable_files, "reproducible_build_recipe": report["reproducible_build_recipe"],
        "change_log": change_log or [{"action": "audit_and_build", "detail": report["status_reason"]}],
    }
    res_obj: dict[str, Any] = {
        "case_id": report.get("case_id") or case_data.get("case_id", ""), "status": status,
        "status_reason": report["status_reason"], "result": payload, "evidence": evidence, "uncertainties": report["uncertainties"],
    }
    contract = case_data.get("output_contract", {})
    if isinstance(contract, dict):
        if "deliverable" in contract:
            res_obj["deliverable"] = {"format": "latex", "main_tex": main_tex_rel, "editable_files": editable_files, "text": main_tex_text}
        if "preserved_facts" in contract:
            xref = report["cross_ref_and_bib_audit"]
            res_obj["preserved_facts"] = {"defined_labels_count": xref["defined_labels_count"], "defined_bib_keys_count": xref["defined_bib_keys_count"], "document_classes": report["project_inventory"]["document_classes"]}
        if "evidence_map" in contract:
            res_obj["evidence_map"] = evidence
        if "change_log" in contract:
            res_obj["change_log"] = payload["change_log"]
        for k, spec in contract.items():
            if k not in res_obj and not (isinstance(spec, dict) and spec.get("type") == "path"):
                res_obj[k] = payload.get(k, payload)
    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return res_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit and optionally compile a LaTeX project.")
    for flg, df in (("--input-dir", ""), ("--case-json", ""), ("--out", ""), ("--work-dir", ""), ("--out-dir", "")):
        ap.add_argument(flg, default=df)
    ap.add_argument("--compile", action="store_true")
    ap.add_argument("--emit-result", action="store_true")
    args = ap.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    case_path = discover_case_json(args.case_json, in_dir)
    work_dir = Path(args.work_dir) if args.work_dir else (Path("/app/work") if Path("/app").exists() else Path("work"))
    rep = analyze_project(in_dir, run_compile=args.compile, work_dir=work_dir, case_json_path=case_path, allow_recursive=allow_rec)
    public_rep = {k: v for k, v in rep.items() if not k.startswith("_")}
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(public_rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.emit_result:
        case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.exists()) else {}
        emit_contract_result(rep, case_data, default_out_dir(args.out_dir))
    print(json.dumps({"case_id": rep["case_id"], "main_tex": rep["project_inventory"]["main_tex"], "compile_status": rep["compile_status"], "diagnostics": len(rep["compile_diagnostics"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
