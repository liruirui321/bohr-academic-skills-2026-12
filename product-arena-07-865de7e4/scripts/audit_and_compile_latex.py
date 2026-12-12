#!/usr/bin/env python3
"""
Deterministic LaTeX project auditor, .log/.blg root-cause parser, crash-proof
multi-pass compiler wrapper, and output_contract result.json emitter for
product-arena-07-865de7e4 (Writing 13). Zero third-party dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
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
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")

MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*", "eqnarray", "eqnarray*", "displaymath", "math", "flalign", "flalign*"}
ALIGN_ENVS = MATH_ENVS | {"tabular", "tabular*", "tabularx", "longtable", "array", "aligned", "cases", "matrix", "pmatrix", "bmatrix", "vmatrix", "split"}
VERBATIM_ENVS = {"verbatim", "verbatim*", "lstlisting", "minted"}
IMAGE_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "node_modules", "compile_build"}


def _is_hidden(path: Path, root: Path | None = None) -> bool:
    try: parts = path.relative_to(root).parts if (root and path.resolve().is_relative_to(root.resolve())) else path.parts
    except ValueError: parts = path.parts
    return any(p in SKIP_DIRS or (p.startswith(".") and p not in (".", "..")) for p in parts)


def _has_visible_files(d: Path) -> bool:
    return d.is_dir() and any(p.is_file() and not _is_hidden(p, d) for p in d.rglob("*"))


def _rel_posix(path: Path, root: Path) -> str:
    rp, rr = path.resolve(), root.resolve()
    try:
        if rp.is_relative_to(rr): return rp.relative_to(rr).as_posix()
    except ValueError: pass
    return Path(os.path.relpath(rp, rr)).as_posix()


def _read_text_flagged(path: Path, rel: str, diags: list[dict[str, Any]]) -> str:
    try:
        txt = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        txt = path.read_text(encoding="utf-8", errors="replace")
        diags.append(_diag("error", "encoding_error", rel, 1, f"Non-UTF-8 bytes in '{rel}' (decoded with replacement)", "Save source file as valid UTF-8."))
    except OSError as exc:
        diags.append(_diag("error", "unreadable_file", rel, 1, f"Failed to read '{rel}': {exc}", "Ensure source file is readable."))
        return ""
    if "\ufffd" in txt:
        diags.append(_diag("error", "encoding_error", rel, 1, f"Replacement character U+FFFD in '{rel}'", "Replace corrupt characters with valid UTF-8."))
    return txt
def _load_json_dict(path: Path | None) -> tuple[dict[str, Any], str | None]:
    if not path or not path.is_file(): return {}, None
    try: raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc: return {}, f"Corrupt/unreadable {path.name}: {exc}"
    return (raw, None) if isinstance(raw, dict) else ({}, f"Expected JSON object in {path.name}, got {type(raw).__name__}")


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    if explicit and Path(explicit).is_dir(): return Path(explicit).resolve(), True
    if case_json and Path(case_json).is_file(): return Path(case_json).resolve().parent, True
    cwd = Path.cwd()
    for cand in (Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials"):
        if _has_visible_files(cand): return cand.resolve(), True
    return cwd.resolve(), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit else []) + ([input_dir / "case.json"] if input_dir else []) + [
        Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("materials/case.json"), Path("case.json"),
    ]
    for c in cands:
        if c.is_file(): return c.resolve()
    if input_dir and input_dir.is_dir():
        if hits := sorted(p for p in input_dir.rglob("case.json") if not _is_hidden(p, input_dir)): return hits[0].resolve()
    return None


def default_out_dir(explicit: str = "") -> Path:
    return Path(explicit) if explicit else (Path("/app/output") if Path("/app").exists() else Path("output"))


def _find_unescaped_percent(line: str) -> int:
    i = 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line): i += 2; continue
        if line[i] == "%": return i
        i += 1
    return -1


def strip_tex_comments(line: str) -> str:
    idx = _find_unescaped_percent(line)
    return line[:idx] if idx >= 0 else line


def extract_bib_keys(text: str) -> set[str]:
    """Brace-balanced BibTeX key extractor ignoring @comment/@preamble/@string."""
    keys, at_re, pos, n = set(), re.compile(r"@([A-Za-z]+)\s*([{(])"), 0, len(text)
    while pos < n and (m := at_re.search(text, pos)):
        etype, open_ch = m.group(1).lower(), m.group(2)
        close_ch, depth, i = ("}" if open_ch == "{" else ")"), 1, m.end()
        while i < n and depth > 0:
            if text[i] == "\\" and i + 1 < n: i += 2; continue
            depth += 1 if text[i] == open_ch else (-1 if text[i] == close_ch else 0); i += 1
        block, pos = (text[m.end() : i - 1] if depth == 0 else text[m.end() :]), i
        if etype not in ("comment", "preamble", "string") and "," in block and (k := block.split(",", 1)[0].strip()):
            keys.add(k)
    return keys


def _read_braced(text: str, start: int) -> tuple[str, int]:
    depth, i = 1, start
    while i < len(text) and depth > 0:
        if text[i] == "\\" and i + 1 < len(text): i += 2; continue
        depth += 1 if text[i] == "{" else (-1 if text[i] == "}" else 0); i += 1
    return (text[start : i - 1] if depth == 0 else text[start:]), i


def count_tabular_cols(spec: str) -> int:
    """Count tabular columns across S[...], p{...}, >{...}, @{...}, and *{n}{spec}."""
    spec = re.sub(r"[<>@!]\{[^{}]*\}", "", re.sub(r"\[[^\]]*\]", "", spec))
    total, prev = 0, None
    def _rep(m: re.Match[str]) -> str:
        nonlocal total
        total += int(m.group(1)) * count_tabular_cols(m.group(2))
        return ""
    while prev != spec:
        prev = spec
        spec = re.sub(r"\*\{(\d+)\}\{([^{}]*)\}", _rep, spec)
    spec = re.sub(r"[pmb]\{[^{}]*\}", "p", spec)
    return total + len(re.findall(r"[lcrpXSb]", spec))


def _mask_safe_args(line: str) -> str:
    out = list(line)
    for m in SAFE_ARG_CMD_RE.finditer(line):
        depth, j = 1, m.end()
        while j < len(line) and depth > 0:
            depth += 1 if line[j] == "{" else (-1 if line[j] == "}" else 0)
            if depth > 0:
                out[j] = " "
            j += 1
    for vm in re.finditer(r"\\verb\*?(\S).*?\1", line):
        out[vm.start() : vm.end()] = [" "] * (vm.end() - vm.start())
    return "".join(out)


def _split_tabular_rows(body_part: str) -> list[str]:
    """Split on \\\\ or \\tabularnewline only at brace depth 0 (preserves \\makecell{a\\\\b})."""
    parts, buf, depth, i, n = [], [], 0, 0, len(body_part)
    while i < n:
        ch = body_part[i]
        if ch == "{": depth += 1
        elif ch == "}": depth = max(0, depth - 1)
        elif depth == 0 and ch == "\\":
            if body_part.startswith("\\\\", i):
                parts.append("".join(buf)); buf.clear(); i += 2
                if i < n and body_part[i] == "[" and (eb := body_part.find("]", i)) != -1:
                    i = eb + 1
                continue
            if body_part.startswith("\\tabularnewline", i):
                parts.append("".join(buf)); buf.clear(); i += 15; continue
        buf.append(ch); i += 1
    parts.append("".join(buf))
    return parts


def _count_row_cols(row_text: str) -> int | None:
    cleaned = re.sub(r"\\(?:hline|toprule|midrule|bottomrule|noalign)\b|\\(?:cline|cmidrule)(?:\([^)]*\))?\{[^}]*\}", "", row_text).strip()
    if not cleaned:
        return None
    extra_span = sum(max(0, int(m.group(1)) - 1) for m in re.finditer(r"\\multicolumn\{(\d+)\}", cleaned))
    amps, depth, i = 0, 0, 0
    while i < len(cleaned):
        if cleaned[i] == "\\" and i + 1 < len(cleaned):
            i += 2; continue
        if cleaned[i] == "{": depth += 1
        elif cleaned[i] == "}": depth = max(0, depth - 1)
        elif cleaned[i] == "&" and depth == 0: amps += 1
        i += 1
    return amps + 1 + extra_span


def _diag(severity: str, category: str, file: str, line: int, message: str, root_cause: str) -> dict[str, Any]:
    return {"severity": severity, "category": category, "file": file, "line": line, "message": message, "root_cause": root_cause}


def check_syntax_and_math(text: str, rel_path: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    brace_depth, env_stack, display_open, paren_open = 0, [], None, None
    in_inline_dollar, in_double_dollar, tab_stack = False, False, []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        in_verb = any(e in VERBATIM_ENVS for e, _ in env_stack)
        pct = _find_unescaped_percent(raw_line)
        if not in_verb and pct >= 0:
            prefix, suffix = raw_line[:pct], raw_line[pct + 1 :]
            if (pct > 0 and prefix[-1].isdigit() and not re.search(r"\\(?:url|href)\{[^}]*$", prefix)) or (prefix.count("{") > prefix.count("}") and "}" in suffix):
                diags.append(_diag("error", "unescaped_percent_comment", rel_path, lineno, f"Possible unescaped '%' near '{prefix[-8:]}%' truncates line", "Escape literal percent as \\%."))
        line = raw_line[:pct] if pct >= 0 else raw_line
        if not in_verb:
            masked, i = _mask_safe_args(line), 0
            while i < len(line):
                if line[i] == "\\" and i + 1 < len(line):
                    two = line[i : i + 2]
                    if two == "\\[":
                        if display_open is not None: diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Nested \\[ inside unclosed display math", f"Previous \\[ at L{display_open} was not closed."))
                        display_open = lineno
                    elif two == "\\]":
                        if display_open is None: diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Unmatched \\] without opening \\[", "Missing \\[ before \\]."))
                        display_open = None
                    elif two == "\\(": paren_open = lineno
                    elif two == "\\)":
                        if paren_open is None: diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Unmatched \\) without opening \\(", "Missing \\( before \\)."))
                        paren_open = None
                    i += 2; continue
                ch = line[i]
                if ch == "{": brace_depth += 1
                elif ch == "}":
                    brace_depth -= 1
                    if brace_depth < 0: diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, lineno, "Extra closing brace '}'", "Unmatched '}' closes scope prematurely.")); brace_depth = 0
                elif ch == "$":
                    if i + 1 < len(line) and line[i + 1] == "$":
                        if not in_double_dollar: diags.append(_diag("warning", "math_mode_error", rel_path, lineno, "Deprecated TeX $$...$$ display math delimiter; prefer \\[...\\] or align.", "Plain TeX $$ breaks amsmath spacing."))
                        in_double_dollar = not in_double_dollar; i += 2; continue
                    in_inline_dollar = not in_inline_dollar
                elif masked[i] in ("_", "&"):
                    in_math = in_inline_dollar or in_double_dollar or display_open is not None or paren_open is not None or any(e in MATH_ENVS for e, _ in env_stack)
                    if masked[i] == "_" and not in_math: diags.append(_diag("error", "math_mode_error", rel_path, lineno, "Unescaped '_' outside math mode", "Escape literal underscore as \\_ or wrap in $...$."))
                    elif masked[i] == "&" and not any(e in ALIGN_ENVS for e, _ in env_stack): diags.append(_diag("error", "table_alignment_error", rel_path, lineno, "Unescaped '&' outside tabular/alignment environment", "Escape literal ampersand as \\& in body text."))
                i += 1
            if in_inline_dollar:
                diags.append(_diag("warning", "math_mode_error", rel_path, lineno, "Odd number of unescaped '$' on line (possible unclosed inline math)", "Close $...$ or escape literal \\$.")); in_inline_dollar = False

        if tm := TABULAR_BEGIN_RE.search(line):
            t_env = tm.group(1)
            spec, end_pos = _read_braced(line, tm.end())
            if t_env in ("tabularx", "tabular*") and (rest := line[end_pos:].lstrip()).startswith("{"):
                spec, off = _read_braced(rest, 1)
                end_pos = len(line) - len(rest) + off
            tab_stack.append((t_env, count_tabular_cols(spec), [], lineno))
            line_for_tab = line[end_pos:] if line[end_pos:].strip() else ""
        else:
            line_for_tab = line

        if tab_stack and line_for_tab:
            t_env, exp_cols, buf, _ = tab_stack[-1]
            end_m = re.search(rf"\\end\{{{re.escape(t_env)}\}}", line_for_tab)
            chunks = _split_tabular_rows(line_for_tab[: end_m.start()] if end_m else line_for_tab)
            for idx_c, ch_txt in enumerate(chunks):
                buf.append(ch_txt)
                if idx_c < len(chunks) - 1 or end_m:
                    actual = _count_row_cols(" ".join(buf).strip())
                    buf.clear()
                    if actual is not None and exp_cols > 0 and actual != exp_cols:
                        diags.append(_diag("error", "table_alignment_error", rel_path, lineno, f"Tabular row has {actual} column(s), expected {exp_cols}", f"Row cell count ({actual}) disagrees with {{{exp_cols}-col}} spec."))
            if end_m:
                tab_stack.pop()

        env_stack.extend((mb.group(1), lineno) for mb in BEGIN_ENV_RE.finditer(line))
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
    if brace_depth > 0: diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, last_ln, f"Unclosed '{{' brace(s) at EOF (depth={brace_depth})", "Missing closing brace '}'."))
    if display_open is not None: diags.append(_diag("error", "math_mode_error", rel_path, display_open, "Unclosed \\[ display math delimiter", "Missing \\] closing display math."))
    if paren_open is not None: diags.append(_diag("error", "math_mode_error", rel_path, paren_open, "Unclosed \\( inline math delimiter", "Missing \\) closing inline math."))
    if in_double_dollar: diags.append(_diag("error", "math_mode_error", rel_path, last_ln, "Unclosed $$ display math block", "Missing closing $$."))
    for oname, oline in env_stack:
        diags.append(_diag("error", "brace_or_environment_mismatch", rel_path, oline, f"Unclosed environment \\begin{{{oname}}}", f"Missing \\end{{{oname}}}."))
    return diags


def parse_tex_log(log_text: str, rel_path: str) -> list[dict[str, Any]]:
    diags, lines = [], log_text.splitlines()
    for i, line in enumerate(lines):
        flm = re.match(r"^(?:\./)?([^:\s]+\.tex):(\d+):\s*(.+)$", line)
        if line.startswith("! ") or flm:
            err_file = flm.group(1) if flm else rel_path
            line_no = int(flm.group(2)) if flm else next((int(lm.group(1)) for j in range(i + 1, min(i + 10, len(lines))) if (lm := re.match(r"^l\.(\d+)", lines[j]))), 0)
            err_msg = (flm.group(3) if flm else line[2:]).strip()
            el = err_msg.lower()
            cat = (
                "missing_package_or_cls" if (("file `" in el or "file '" in el) and "not found" in el)
                else "math_mode_error" if ("missing $" in el or "display math" in el or "math mode" in el)
                else "brace_or_environment_mismatch" if ("ended by \\end" in el or "too many }" in el or "missing }" in el or "runaway argument" in el)
                else "font_not_found" if "font" in el
                else "table_alignment_error" if ("extra alignment tab" in el or "misplaced \\noalign" in el or "alignment tab" in el)
                else "undefined_control_sequence"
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
    if not (g := raw_path.strip()): return None
    for root in [base_dir, *graphics_dirs]:
        if (root / g).is_file(): return root / g
        if not (root / g).suffix:
            for ext in IMAGE_EXTS:
                if (cand := root / f"{g}{ext}").is_file(): return cand
    return None


def _safe_run(cmd: list[str], cwd: Path, timeout: int = 45) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired: return -1, "", f"Command timed out after {timeout}s: {' '.join(cmd)}"
    except OSError as exc: return -1, "", f"Failed to execute {cmd[0]}: {exc}"


def _prepare_compile_dir(scan_root: Path, work_dir: Path | None) -> Path:
    if work_dir and work_dir.resolve() != scan_root.resolve() and not scan_root.resolve().is_relative_to(work_dir.resolve()) and not work_dir.resolve().is_relative_to(scan_root.resolve()):
        cdir = work_dir / "compile_build"
        if cdir.exists(): shutil.rmtree(cdir, ignore_errors=True)
    else:
        cdir = Path(tempfile.mkdtemp(prefix="tex_compile_"))

    def _ignore(src: str, names: list[str]) -> set[str]:
        bad = {n for n in names if n.startswith(".") or n in SKIP_DIRS}
        if work_dir and Path(src).resolve() == work_dir.parent.resolve(): bad.add(work_dir.name)
        return bad

    shutil.copytree(scan_root, cdir, ignore=_ignore, dirs_exist_ok=True, ignore_dangling_symlinks=True)
    return cdir


def analyze_project(input_dir: Path, run_compile: bool = False, work_dir: Path | None = None, case_json_path: Path | None = None, allow_recursive: bool = True) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data, case_err = _load_json_dict(resolved_case)

    existing_tex = [p for p in (input_dir.rglob("*") if allow_recursive else input_dir.iterdir()) if p.is_file() and p.suffix.lower() == ".tex" and not _is_hidden(p, input_dir)]
    scan_root = input_dir
    if not existing_tex and case_data:
        inline_tex = case_data.get("latex_source") or case_data.get("tex_content") or case_data.get("manuscript_tex")
        if isinstance(inline_tex, str) and inline_tex.strip():
            scan_root = (work_dir or Path(tempfile.mkdtemp(prefix="tex_mat_"))) / "materialized_src"
            scan_root.mkdir(parents=True, exist_ok=True)
            (scan_root / "main.tex").write_text(inline_tex, encoding="utf-8")
            if isinstance(inline_bib := case_data.get("bib_content") or case_data.get("bibtex"), str) and inline_bib.strip():
                (scan_root / "refs.bib").write_text(inline_bib, encoding="utf-8")
            allow_recursive = True

    tex_files, bib_files, log_files, cls_sty_files, asset_files = [], [], [], [], []
    for p in sorted(scan_root.rglob("*") if allow_recursive else scan_root.iterdir()):
        if not p.is_file() or _is_hidden(p, scan_root):
            continue
        rel, ext = _rel_posix(p, scan_root), p.suffix.lower()
        if ext == ".tex": tex_files.append(p)
        elif ext == ".bib": bib_files.append(p)
        elif ext in (".log", ".blg"): log_files.append(p)
        elif ext in (".cls", ".sty", ".bst"): cls_sty_files.append(rel)
        elif ext in IMAGE_EXTS: asset_files.append(rel)

    packages_order, doc_classes, diagnostics, evidence_candidates = [], [], [], []
    label_locs, refs, cites, bib_keys = {}, [], [], set()
    for bf in bib_files:
        bib_keys.update(extract_bib_keys(_read_text_flagged(bf, _rel_posix(bf, scan_root), diagnostics)))

    doc_tex = [tf for tf in tex_files if "\\documentclass" in tf.read_text(encoding="utf-8", errors="replace")]
    main_tex = next((tf for tf in doc_tex if tf.name in ("main.tex", "paper.tex", "manuscript.tex")), doc_tex[0] if doc_tex else (tex_files[0] if tex_files else None))
    include_graph, ordered_tex, visited, included_paths, extra_tex = {}, [], set(), set(), []

    def _walk_tex(tf: Path) -> None:
        rtf = tf.resolve()
        if rtf in visited or not tf.exists(): return
        visited.add(rtf); ordered_tex.append(tf)
        rel, children = _rel_posix(tf, scan_root), []
        for raw_ln in tf.read_text(encoding="utf-8", errors="replace").splitlines():
            for im in INPUT_RE.finditer(strip_tex_comments(raw_ln)):
                if (tgt := resolve_tex_include(tf.parent, im.group(1)) or resolve_tex_include(scan_root, im.group(1))) is not None:
                    rtgt = tgt.resolve(); included_paths.add(rtgt)
                    if not rtgt.is_relative_to(scan_root.resolve()) and rtgt not in extra_tex: extra_tex.append(rtgt)
                    children.append(_rel_posix(rtgt, scan_root)); _walk_tex(rtgt)
        include_graph[rel] = children

    if main_tex: _walk_tex(main_tex)
    for tf in tex_files: _walk_tex(tf)

    uses_biber, has_cjk, graphics_dirs = False, False, []
    for tf in ordered_tex:
        rel, txt = _rel_posix(tf, scan_root), _read_text_flagged(tf, _rel_posix(tf, scan_root), diagnostics)
        if tf.resolve() not in included_paths and "\\begin{document}" not in txt:
            diagnostics.append(_diag("error", "missing_begin_document", rel, 1, f"Root .tex '{rel}' lacks \\begin{{document}}", "Add \\begin{document}...\\end{document} or \\input from main.tex."))
        if CJK_CHAR_RE.search(txt): has_cjk = True
        diagnostics.extend(check_syntax_and_math(txt, rel))
        for gp_m in GRAPHICSPATH_RE.finditer(txt):
            for dir_m in re.finditer(r"\{([^}]+)\}", gp_m.group(1)):
                if (gp := (tf.parent / dir_m.group(1).strip()).resolve()).exists() and gp not in graphics_dirs:
                    graphics_dirs.append(gp)
        for lineno, raw_line in enumerate(txt.splitlines(), start=1):
            line = strip_tex_comments(raw_line)
            for cm in DOC_CLASS_RE.finditer(line):
                doc_classes.append(cm.group(1).strip())
                evidence_candidates.append({"source_document_id": rel, "locator": f"L{lineno}", "verbatim_excerpt": raw_line.strip()})
            for pm in USEPACKAGE_RE.finditer(line):
                for pkg in (x.strip() for x in pm.group(1).split(",") if x.strip()):
                    packages_order.append(pkg)
                    if pkg == "biblatex": uses_biber = True
            for im in INPUT_RE.finditer(line):
                inc = im.group(1).strip()
                if resolve_tex_include(tf.parent, inc) is None and resolve_tex_include(scan_root, inc) is None:
                    diagnostics.append(_diag("error", "missing_include_file", rel, lineno, f"Included file '{inc}' not found", f"\\input/\\include target '{inc}' missing."))
            for gm in GRAPHICS_RE.finditer(line):
                gp_str = gm.group(1).strip()
                if resolve_graphic(tf.parent, graphics_dirs + [scan_root], gp_str) is None:
                    diagnostics.append(_diag("warning", "missing_figure_file", rel, lineno, f"Figure '{gp_str}' not found on disk", f"Graphic '{gp_str}' missing."))
            for lm in LABEL_RE.finditer(line): label_locs.setdefault(lm.group(1).strip(), []).append((rel, lineno))
            for rm in REF_RE.finditer(line): refs.extend((r, rel, lineno) for r in (x.strip() for x in rm.group(1).split(",") if x.strip()))
            for cm in CITE_RE.finditer(line): cites.extend((k, rel, lineno) for k in (x.strip() for x in cm.group(1).split(",") if x.strip()))
            for bm in BIBITEM_RE.finditer(line): bib_keys.add(bm.group(1).strip())
            if "\\resizebox" in line and "tabular" in txt:
                diagnostics.append(_diag("warning", "float_or_overfull_box", rel, lineno, "Found \\resizebox near table; prefer tabularx/p{} + booktabs.", "\\resizebox distorts table readability."))

    main_rel = _rel_posix(main_tex, scan_root) if main_tex else "preamble"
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
    if has_cjk and not ({"ctex", "xeCJK", "CJK", "CJKutf8"} & set(packages_order)) and not any(c.startswith("ctex") for c in doc_classes):
        diagnostics.append(_diag("warning", "font_not_found", main_rel, 1, "CJK characters detected without ctex/xeCJK/CJK package", "Load xeCJK or ctex with xelatex."))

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
        lrel, ltxt = _rel_posix(lf, scan_root), lf.read_text(encoding="utf-8", errors="replace")
        diagnostics.extend(parse_blg_log(ltxt, lrel) if lf.suffix.lower() == ".blg" else parse_tex_log(ltxt, lrel))

    tools = detect_tools()
    engine = "xelatex" if ({"fontspec", "xeCJK", "ctex"} & set(packages_order)) or any(c.startswith("ctex") for c in doc_classes) else "pdflatex"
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
            cdir = _prepare_compile_dir(scan_root, work_dir)
            target_tex = cdir / _rel_posix(main_tex, scan_root)
            tex_cmd = [tools[engine], "-interaction=nonstopmode", "-file-line-error", target_tex.name]
            passes_run = [engine]
            rc, _, stderr_txt = _safe_run(tex_cmd, target_tex.parent, timeout=45)
            aux, bcf = target_tex.with_suffix(".aux"), target_tex.with_suffix(".bcf")
            needs_bib = bool(bib_files) or (aux.exists() and "\\bibdata" in aux.read_text(encoding="utf-8", errors="replace")) or bcf.exists()
            bib_bin = tools.get("biber" if uses_biber else "bibtex")
            if rc != -1 and needs_bib and bib_bin:
                _safe_run([bib_bin, target_tex.stem], target_tex.parent, timeout=30)
                passes_run.append("biber" if uses_biber else "bibtex")
                rc, _, stderr_txt = _safe_run(tex_cmd, target_tex.parent, timeout=45)
                passes_run.append(engine)
            if rc != -1:
                rc, _, stderr_txt = _safe_run(tex_cmd, target_tex.parent, timeout=45)
                passes_run.append(engine)

            live_diags: list[dict[str, Any]] = []
            if rc == -1 and stderr_txt:
                live_diags.append(_diag("error", "compiler_runtime_error", main_rel, 0, stderr_txt, "Compiler invocation timed out or failed."))
            if target_tex.with_suffix(".log").exists():
                live_diags.extend(parse_tex_log(target_tex.with_suffix(".log").read_text(encoding="utf-8", errors="replace"), main_tex.name))
            if target_tex.with_suffix(".blg").exists():
                live_diags.extend(parse_blg_log(target_tex.with_suffix(".blg").read_text(encoding="utf-8", errors="replace"), target_tex.with_suffix(".blg").name))
            pdf_out = target_tex.with_suffix(".pdf")
            passed = (rc == 0) and pdf_out.is_file() and pdf_out.stat().st_size > 0 and not any(d["severity"] == "error" for d in live_diags)
            compile_status.update(compiler_status="passed" if passed else "failed", compile_passed=passed, passes_executed=passes_run)
            if pdf_out.is_file() and pdf_out.stat().st_size > 0:
                compiled_pdf_path = pdf_out; compile_status["pdf_generated"] = pdf_out.name
            diagnostics = [d for d in diagnostics if not d["file"].endswith((".log", ".blg"))] + live_diags
            compile_status["error_count"] = sum(1 for d in diagnostics if d["severity"] == "error")
            compile_status["warning_count"] = sum(1 for d in diagnostics if d["severity"] == "warning")

    passes = [engine, "biber" if uses_biber else "bibtex", engine, engine] if bib_files else [engine, engine]
    has_xref = bool(undefined_refs or undefined_cites or duplicate_labels)
    if case_err and not tex_files: status = "failed"
    elif not tex_files: status = "cannot_determine"
    elif compile_status["compiler_status"] in ("passed", "not_run") and compile_status["error_count"] == 0 and not has_xref: status = "success"
    else: status = "partial"

    uncertainties = []
    if case_err: uncertainties.append({"issue_type": "invalid_case_json", "description": case_err})
    if status != "success": uncertainties.append({"issue_type": compile_status["compiler_status"] if tex_files else "missing_tex_sources", "description": f"compiler_status={compile_status['compiler_status']}, errors={compile_status['error_count']}"})
    if undefined_cites: uncertainties.append({"issue_type": "missing_bib_entries", "description": f"Undefined citations: {undefined_cites}"})

    return {
        "case_id": case_data.get("case_id", ""), "status": status,
        "status_reason": f"Audited {len(tex_files)} .tex and {len(bib_files)} .bib file(s); compiler_status={compile_status['compiler_status']}, errors={compile_status['error_count']}.",
        "input_dir_resolved": str(input_dir), "tools_available": {k: bool(v) for k, v in tools.items()},
        "project_inventory": {
            "main_tex": main_rel if main_tex else "", "tex_files": [_rel_posix(p, scan_root) for p in tex_files + extra_tex],
            "bib_files": [_rel_posix(p, scan_root) for p in bib_files], "log_files": [_rel_posix(p, scan_root) for p in log_files],
            "cls_sty_files": cls_sty_files, "asset_files": asset_files, "include_graph": include_graph,
            "document_classes": sorted(set(doc_classes)), "packages_order": packages_order,
        },
        "compile_status": compile_status, "compile_diagnostics": diagnostics,
        "cross_ref_and_bib_audit": {"defined_labels_count": len(labels), "defined_bib_keys_count": len(bib_keys), "duplicate_labels": duplicate_labels, "undefined_refs": undefined_refs, "undefined_cites": undefined_cites, "uncited_bib_keys": uncited_bib_keys},
        "reproducible_build_recipe": {"engine": engine, "passes": passes, "commands": [f"{p} {main_tex.name if main_tex else 'main.tex'}" for p in passes], "required_packages": sorted(set(packages_order))},
        "evidence_candidates": evidence_candidates[:10], "uncertainties": uncertainties,
        "_compiled_pdf_path": str(compiled_pdf_path) if compiled_pdf_path else "", "_scan_root": str(scan_root),
    }


def emit_contract_result(report: dict[str, Any], case_data: dict[str, Any], out_dir: Path, change_log: list[dict[str, Any]] | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    scan_root, editable_files = Path(report.get("_scan_root", ".")), []
    for rel in report["project_inventory"].get("tex_files", []) + report["project_inventory"].get("bib_files", []):
        src = (scan_root / rel).resolve()
        safe_rel = f"_external/{Path(rel).name}" if rel.startswith("..") else rel
        dst = out_dir / safe_rel
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src != dst.resolve(): shutil.copy2(src, dst)
            editable_files.append(safe_rel)
    if (pdf_src_str := report.get("_compiled_pdf_path", "")) and Path(pdf_src_str).exists():
        pdf_src, pdf_dst = Path(pdf_src_str), out_dir / Path(pdf_src_str).name
        if pdf_src.resolve() != pdf_dst.resolve(): shutil.copy2(pdf_src, pdf_dst)

    evidence = [{"element_id": f"EV-{i}", "source_document_id": c["source_document_id"], "locator": c["locator"], "verbatim_excerpt": c["verbatim_excerpt"]} for i, c in enumerate(report.get("evidence_candidates", [])[:5], start=1)]
    if not evidence:
        evidence = [{"element_id": f"EV-DIAG-{i}", "source_document_id": d["file"], "locator": f"L{d['line']}", "verbatim_excerpt": d["message"]} for i, d in enumerate(report["compile_diagnostics"][:3], start=1)]
    main_tex_rel = report["project_inventory"].get("main_tex") or (editable_files[0] if editable_files else "")
    main_tex_text = (out_dir / main_tex_rel).read_text(encoding="utf-8", errors="replace") if main_tex_rel and (out_dir / main_tex_rel).exists() else ""
    payload = {
        "project_inventory": report["project_inventory"], "compile_status": report["compile_status"],
        "compile_diagnostics": report["compile_diagnostics"], "cross_ref_and_bib_audit": report["cross_ref_and_bib_audit"],
        "editable_tex_files": editable_files, "reproducible_build_recipe": report["reproducible_build_recipe"],
        "change_log": change_log or [{"action": "audit_and_build", "detail": report["status_reason"]}],
    }
    res_obj: dict[str, Any] = {
        "case_id": report.get("case_id") or case_data.get("case_id", ""), "status": report["status"],
        "status_reason": report["status_reason"], "result": payload, "evidence": evidence, "uncertainties": report["uncertainties"],
    }
    if isinstance(contract := case_data.get("output_contract", {}), dict):
        if "deliverable" in contract: res_obj["deliverable"] = {"format": "latex", "main_tex": main_tex_rel, "editable_files": editable_files, "text": main_tex_text}
        if "preserved_facts" in contract:
            xref = report["cross_ref_and_bib_audit"]
            res_obj["preserved_facts"] = {"defined_labels_count": xref["defined_labels_count"], "defined_bib_keys_count": xref["defined_bib_keys_count"], "document_classes": report["project_inventory"]["document_classes"]}
        if "evidence_map" in contract: res_obj["evidence_map"] = evidence
        if "change_log" in contract: res_obj["change_log"] = payload["change_log"]
        for k, spec in contract.items():
            if k not in res_obj and not (isinstance(spec, dict) and spec.get("type") == "path"): res_obj[k] = payload.get(k, payload)
    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return res_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit and optionally compile a LaTeX project.")
    for flg in ("--input-dir", "--case-json", "--out", "--work-dir", "--out-dir"): ap.add_argument(flg, default="")
    ap.add_argument("--compile", action="store_true"); ap.add_argument("--emit-result", action="store_true"); args = ap.parse_args()
    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, in_dir)
    work_dir = Path(args.work_dir) if args.work_dir else (Path("/app/work") if Path("/app").exists() else Path("work"))
    rep = analyze_project(in_dir, run_compile=args.compile, work_dir=work_dir, case_json_path=case_path, allow_recursive=allow_rec)
    public_rep = {k: v for k, v in rep.items() if not k.startswith("_")}
    if args.out: Path(args.out).parent.mkdir(parents=True, exist_ok=True); Path(args.out).write_text(json.dumps(public_rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.emit_result:
        case_data, _ = _load_json_dict(case_path)
        emit_contract_result(rep, case_data, default_out_dir(args.out_dir))
    print(json.dumps({"case_id": rep["case_id"], "main_tex": rep["project_inventory"]["main_tex"], "compile_status": rep["compile_status"], "diagnostics": len(rep["compile_diagnostics"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__": raise SystemExit(main())
