#!/usr/bin/env python3
"""
Multi-format MathML / XML / LaTeX / JSON / PDF formula, normalization, and
provenance extractor (V3) for challenge-7c37626c.

Auto-discovers /input, /app/input, ./input, or cwd (works with or without case.json).
Supports MathML, LaTeX normalization to Python/SymPy expressions, PDF/JSON/MD
extraction, explicit variable-unit binding, and prose-metric separation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    fitz = None

DISPLAY_TEX_RE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]", re.DOTALL)
SYMBOLIC_EQ_RE = re.compile(r"(?:[A-Za-zα-ωΑ-Ω][A-Za-z0-9_]*\s*(?:\([^)]{1,20}\))?\s*=\s*[^.;\n]{2,120})")
MATH_OP_RE = re.compile(r"[+\-*/^_]|\\frac|\\sum|\\int|\\sqrt|\\prod|\\exp|\\log|\\sin|\\cos")
METRIC_ASSIGN_RE = re.compile(r"\b(?:n|p|r|R2|R\^2|AUC|F1|accuracy|RMSE|MAE|SD|SEM)\s*[<≤=>≈]\s*[-+]?\d+(?:\.\d+)?%?", re.I)
VAR_VALUE_UNIT_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9_]{0,12})\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*"
    r"([A-Za-zμΩ%°]+(?:/[A-Za-z0-9^²³·*]+|\^[+\-]?\d+)?)"
)
KNOWN_FUNCS = {"sin", "cos", "tan", "exp", "log", "log10", "ln", "sqrt", "abs"}

TEX_SYMBOL_MAP = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\epsilon",
    "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "κ": r"\kappa", "λ": r"\lambda",
    "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi", "π": r"\pi", "ρ": r"\rho",
    "σ": r"\sigma", "τ": r"\tau", "φ": r"\phi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Δ": r"\Delta", "Σ": r"\Sigma", "Π": r"\Pi", "Ω": r"\Omega", "Φ": r"\Phi", "Ψ": r"\Psi",
    "×": r"\times", "÷": r"\div", "±": r"\pm", "≤": r"\le", "≥": r"\ge",
    "≈": r"\approx", "≠": r"\neq", "→": r"\to", "∑": r"\sum", "∫": r"\int", "∂": r"\partial",
    "∞": r"\infty", "·": r"\cdot",
}

GREEK_NAMES = [
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
    "kappa", "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau",
    "phi", "chi", "psi", "omega", "Delta", "Sigma", "Pi", "Omega", "Phi", "Psi",
]


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def discover_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    if case_json is not None:
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path("input")):
        if cand.is_dir() and any(cand.iterdir()):
            return cand
    return Path(".")


def default_work_dir() -> Path:
    if Path("/app/work").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/work")
    return Path("work")


def map_symbol(tok: str) -> str:
    tok = norm_ws(tok)
    if not tok:
        return ""
    if tok in TEX_SYMBOL_MAP:
        return TEX_SYMBOL_MAP[tok]
    out = tok
    for k, v in TEX_SYMBOL_MAP.items():
        if k in out:
            out = out.replace(k, v + " ")
    return norm_ws(out)


def mathml_to_latex(el: ET.Element) -> str:
    lt = local_tag(el.tag)
    children = list(el)
    if lt in ("math", "mrow", "mstyle", "mpadded", "mphantom", "semantics"):
        if lt == "semantics" and children:
            return mathml_to_latex(children[0])
        return norm_ws(" ".join(mathml_to_latex(c) for c in children))
    if lt in ("mi", "mn", "mo"):
        return map_symbol(el.text or "")
    if lt == "mtext":
        t = norm_ws(el.text or "")
        return rf"\text{{{t}}}" if t else ""
    if lt == "mspace":
        return " "
    if lt == "mfrac" and len(children) >= 2:
        return rf"\frac{{{mathml_to_latex(children[0])}}}{{{mathml_to_latex(children[1])}}}"
    if lt == "msup" and len(children) >= 2:
        return f"{{{mathml_to_latex(children[0])}}}^{{{mathml_to_latex(children[1])}}}"
    if lt == "msub" and len(children) >= 2:
        return f"{{{mathml_to_latex(children[0])}}}_{{{mathml_to_latex(children[1])}}}"
    if lt == "msubsup" and len(children) >= 3:
        return f"{{{mathml_to_latex(children[0])}}}_{{{mathml_to_latex(children[1])}}}^{{{mathml_to_latex(children[2])}}}"
    if lt == "mmultiscripts" and children:
        base = mathml_to_latex(children[0])
        rest = [mathml_to_latex(c) for c in children[1:] if local_tag(c.tag) not in ("mprescripts", "none")]
        return f"{{{base}}}_{{{' '.join(rest[:1])}}}^{{{' '.join(rest[1:2])}}}" if rest else base
    if lt == "msqrt":
        return rf"\sqrt{{{norm_ws(' '.join(mathml_to_latex(c) for c in children))}}}"
    if lt == "mroot" and len(children) >= 2:
        return rf"\sqrt[{mathml_to_latex(children[1])}]{{{mathml_to_latex(children[0])}}}"
    if lt == "mover" and len(children) >= 2:
        base, over = mathml_to_latex(children[0]), mathml_to_latex(children[1])
        if over in ("^", r"\hat"):
            return rf"\hat{{{base}}}"
        if over in ("¯", "-", "_"):
            return rf"\bar{{{base}}}"
        return rf"\overset{{{over}}}{{{base}}}"
    if lt == "munder" and len(children) >= 2:
        return f"{mathml_to_latex(children[0])}_{{{mathml_to_latex(children[1])}}}"
    if lt == "munderover" and len(children) >= 3:
        return f"{mathml_to_latex(children[0])}_{{{mathml_to_latex(children[1])}}}^{{{mathml_to_latex(children[2])}}}"
    if lt == "mfenced":
        op = el.attrib.get("open", "(")
        cl = el.attrib.get("close", ")")
        sep = (el.attrib.get("separators", ",") or ",")[0]
        inner = f" {sep} ".join(mathml_to_latex(c) for c in children)
        return rf"\left{op} {inner} \right{cl}"
    if lt == "menclose":
        return norm_ws(" ".join(mathml_to_latex(c) for c in children))
    if lt == "mtable":
        rows = []
        for tr in children:
            if local_tag(tr.tag) == "mtr":
                rows.append(" & ".join(mathml_to_latex(td) for td in tr if local_tag(td.tag) == "mtd"))
        return r"\begin{matrix} " + r" \\ ".join(rows) + r" \end{matrix}"
    parts = [map_symbol(el.text or "")] + [mathml_to_latex(c) for c in children]
    return norm_ws(" ".join(p for p in parts if p))


def check_brace_balance(latex: str) -> bool:
    depth = 0
    i = 0
    while i < len(latex):
        ch = latex[i]
        if ch == "\\" and i + 1 < len(latex):
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _extract_brace_group(s: str, pos: int) -> tuple[str, int] | None:
    if pos >= len(s) or s[pos] != "{":
        return None
    depth = 0
    start = pos + 1
    i = pos
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            i += 2
            continue
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[start:i], i + 1
        i += 1
    return None


def _replace_cmd_args(s: str, cmd: str, n_args: int, formatter: Any) -> str:
    out = s
    while True:
        idx = out.find(cmd)
        if idx == -1:
            break
        cur = idx + len(cmd)
        while cur < len(out) and out[cur] == " ":
            cur += 1
        args: list[str] = []
        ok = True
        for _ in range(n_args):
            while cur < len(out) and out[cur] == " ":
                cur += 1
            grp = _extract_brace_group(out, cur)
            if grp is None:
                ok = False
                break
            args.append(grp[0])
            cur = grp[1]
        if not ok:
            break
        out = out[:idx] + formatter(*args) + out[cur:]
    return out


def normalize_latex_to_expr(latex: str) -> dict[str, Any]:
    """Normalize LaTeX equation into Python/SymPy-compatible lhs_expr, rhs_expr, and symbol list."""
    s = (latex or "").strip()
    for ch, rep in (("−", "-"), ("×", "*"), ("·", "*"), ("÷", "/"), ("²", "**2"), ("³", "**3")):
        s = s.replace(ch, rep)
    s = re.sub(r"\\left\s*([(\[{])", r"\1", s)
    s = re.sub(r"\\right\s*([)\]}])", r"\1", s)
    s = re.sub(r"\\text\{([^{}]+)\}", r"\1", s)
    s = re.sub(r"\\(?:cdot|times)\b", "*", s)
    s = re.sub(r"\\div\b", "/", s)
    s = re.sub(r"\\ln\b", "log", s)
    for fn in ("sin", "cos", "tan", "exp", "log"):
        s = re.sub(rf"\\{fn}\b", fn, s)
    for g in GREEK_NAMES:
        s = re.sub(rf"\\{g}\b", g, s)
    # Handle subscripted tokens like {P}_{out} or P_{out} -> P_out
    s = re.sub(r"\{([A-Za-z][A-Za-z0-9]*)\}\s*_\s*\{([A-Za-z0-9_]+)\}", r"\1_\2", s)
    s = re.sub(r"([A-Za-z][A-Za-z0-9]*)\s*_\s*\{([A-Za-z0-9_]+)\}", r"\1_\2", s)
    s = re.sub(r"([A-Za-z][A-Za-z0-9]*)\s*_\s*([A-Za-z0-9]+)", r"\1_\2", s)
    s = _replace_cmd_args(s, r"\frac", 2, lambda a, b: f"(({a})/({b}))")
    s = re.sub(r"\\sqrt\[([^\]]+)\]\{([^{}]+)\}", r"((\2)**(1/(\1)))", s)
    s = _replace_cmd_args(s, r"\sqrt", 1, lambda a: f"sqrt({a})")
    # Powers: {x}^{2} or x^{a+1} -> (x)**(a+1)
    s = re.sub(r"\{([^{}]+)\}\s*\^\s*\{([^{}]+)\}", r"(\1)**(\2)", s)
    s = re.sub(r"\^\s*\{([^{}]+)\}", r"**(\1)", s)
    s = re.sub(r"\^\s*([A-Za-z0-9_]+)", r"**\1", s)
    s = s.replace("{", "(").replace("}", ")")

    def _insert_mul(expr: str) -> str:
        e = norm_ws(expr)
        # Insert * between number and identifier/paren: 2x -> 2*x, 2(a) -> 2*(a)
        e = re.sub(r"(\d)\s*([A-Za-z(])", r"\1*\2", e)
        # Insert * between ) and identifier/number/(: )( -> )*(, )x -> )*x
        e = re.sub(r"\)\s*([A-Za-z0-9(])", r")*\1", e)
        # Insert * between identifier and ( ONLY if identifier is not a known function
        e = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", lambda m: m.group(0) if m.group(1) in KNOWN_FUNCS else f"{m.group(1)}*(", e)
        # Insert * between space-separated identifiers/numbers (lookahead handles m g h -> m*g*h)
        e = re.sub(
            r"\b([A-Za-z_][A-Za-z0-9_]*)\s+(?=[A-Za-z0-9_(])",
            lambda m: m.group(1) if m.group(1) in KNOWN_FUNCS else f"{m.group(1)}*",
            e,
        )
        return e.replace(" ", "")

    parts = s.split("=", 1)
    lhs_expr = _insert_mul(parts[0]) if len(parts) == 2 else ""
    rhs_expr = _insert_mul(parts[1]) if len(parts) == 2 else _insert_mul(parts[0])
    tokens = re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", f"{lhs_expr} {rhs_expr}")
    symbols = sorted({t for t in tokens if t not in KNOWN_FUNCS and t not in ("pi", "e")})
    return {"lhs_expr": lhs_expr, "rhs_expr": rhs_expr, "symbols": symbols}


def _enrich_formula(entry: dict[str, Any]) -> dict[str, Any]:
    entry["normalized"] = normalize_latex_to_expr(entry.get("latex", ""))
    return entry


def scan_prose_formulas(text: str, pid: str, source_id: str, locator: str, start_idx: int) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for m in DISPLAY_TEX_RE.finditer(text):
        clean = norm_ws(m.group(1) or m.group(2) or "")
        if clean:
            found.append(_enrich_formula({
                "formula_id": f"{pid}-eq{start_idx + len(found) + 1}",
                "source_id": source_id,
                "kind": "display_tex",
                "latex": clean,
                "brace_balanced": check_brace_balance(clean),
                "locator": locator,
                "context_excerpt": text[:280],
                "raw_mathml": "",
            }))
    if found:
        return found
    for m in SYMBOLIC_EQ_RE.findall(text):
        cand = norm_ws(m)
        if not MATH_OP_RE.search(cand):
            continue
        if re.match(r"^(?:p|n|r|R2|accuracy|AUC|F1)\s*=", cand, re.I):
            continue
        found.append(_enrich_formula({
            "formula_id": f"{pid}-eq{start_idx + len(found) + 1}",
            "source_id": source_id,
            "kind": "text_equation",
            "latex": cand,
            "brace_balanced": check_brace_balance(cand),
            "locator": locator,
            "context_excerpt": text[:280],
            "raw_mathml": "",
        }))
    return found


def extract_from_xml(xml_path: Path, source_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    formulas: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    f_idx, p_idx = 0, 0

    for el in root.iter():
        lt = local_tag(el.tag)
        if lt == "p":
            txt = norm_ws("".join(el.itertext()))
            if txt:
                p_idx += 1
                pid = el.attrib.get("id") or f"{source_id}-p{p_idx}"
                paragraphs.append({"paragraph_id": pid, "section": "Body", "page": None, "text": txt})
        elif lt in ("disp-formula", "inline-formula", "formula") or (lt == "math" and el.attrib.get("id")):
            fid = el.attrib.get("id") or f"{source_id}-f{f_idx + 1}"
            math_nodes = [el] if lt == "math" else [sub for sub in el.iter() if local_tag(sub.tag) == "math"]
            if math_nodes:
                f_idx += 1
                latex = mathml_to_latex(math_nodes[0])
                formulas.append(_enrich_formula({
                    "formula_id": fid,
                    "source_id": source_id,
                    "kind": lt,
                    "latex": latex,
                    "brace_balanced": check_brace_balance(latex),
                    "locator": f"{xml_path.name}#{fid}",
                    "raw_mathml": ET.tostring(math_nodes[0], encoding="unicode")[:1200],
                }))
            else:
                txt = norm_ws("".join(el.itertext()))
                if txt:
                    f_idx += 1
                    formulas.append(_enrich_formula({
                        "formula_id": fid,
                        "source_id": source_id,
                        "kind": lt,
                        "latex": txt,
                        "brace_balanced": check_brace_balance(txt),
                        "locator": f"{xml_path.name}#{fid}",
                        "raw_mathml": "",
                    }))

    if not formulas:
        for el in root.iter():
            if local_tag(el.tag) == "math":
                f_idx += 1
                fid = el.attrib.get("id") or f"{source_id}-math-{f_idx}"
                latex = mathml_to_latex(el)
                formulas.append(_enrich_formula({
                    "formula_id": fid,
                    "source_id": source_id,
                    "kind": "mathml",
                    "latex": latex,
                    "brace_balanced": check_brace_balance(latex),
                    "locator": f"{xml_path.name}#{fid}",
                    "raw_mathml": ET.tostring(el, encoding="unicode")[:1200],
                }))
    return formulas, paragraphs


def extract_from_text_or_pdf(path: Path, source_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool, dict[str, Any]]:
    formulas: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    has_pdf = False
    structured: dict[str, Any] = {}

    if path.suffix.lower() == ".pdf":
        has_pdf = True
        page_texts: list[str] = []
        if fitz is not None:
            try:
                doc = fitz.open(str(path))
                if not doc.needs_pass:
                    page_texts = [pg.get_text("text") or "" for pg in doc]
                doc.close()
            except Exception:
                page_texts = []
        if not page_texts:
            pdftotext = shutil.which("pdftotext")
            if pdftotext:
                pr = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, check=False)
                if pr.returncode == 0:
                    page_texts = pr.stdout.split("\f")
        for pg_i, pg_txt in enumerate(page_texts, start=1):
            for b_i, chunk in enumerate(re.split(r"\n\s*\n", pg_txt), start=1):
                t = norm_ws(chunk)
                if t:
                    pid = f"{source_id}-p{pg_i}-b{b_i}"
                    paragraphs.append({"paragraph_id": pid, "section": f"page_{pg_i}", "page": pg_i, "text": t})
                    formulas.extend(scan_prose_formulas(t, pid, source_id, f"page {pg_i}, {pid}", len(formulas)))
    elif path.suffix.lower() in (".md", ".txt"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        for idx, chunk in enumerate(re.split(r"\n\s*\n", raw), start=1):
            t = norm_ws(chunk)
            if t:
                pid = f"{source_id}-p{idx}"
                paragraphs.append({"paragraph_id": pid, "section": "Body", "page": None, "text": t})
                formulas.extend(scan_prose_formulas(t, pid, source_id, pid, len(formulas)))
    elif path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            for key in ("variable_definitions", "derivation_steps", "symbolic_checks", "numerical_checks", "limit_checks"):
                if isinstance(data.get(key), list):
                    structured[key] = data[key]
            items: list[dict[str, Any]] = []
            for k in ("paragraphs", "blocks", "sections"):
                if isinstance(data.get(k), list):
                    for it in data[k]:
                        if isinstance(it, dict) and isinstance(it.get("paragraphs"), list):
                            items.extend(p for p in it["paragraphs"] if isinstance(p, dict))
                        elif isinstance(it, dict):
                            items.append(it)
            for idx, item in enumerate(items, start=1):
                t = norm_ws(str(item.get("text") or item.get("content") or ""))
                pid = str(item.get("paragraph_id") or item.get("id") or f"{source_id}-p{idx}")
                if t:
                    paragraphs.append({"paragraph_id": pid, "section": str(item.get("section") or "Body"), "page": None, "text": t})
                    formulas.extend(scan_prose_formulas(t, pid, source_id, pid, len(formulas)))
    return formulas, paragraphs, has_pdf, structured


def extract_prose_bindings(paragraphs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bindings: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in paragraphs:
        txt = p.get("text", "")
        pid = p.get("paragraph_id", "")
        for m in VAR_VALUE_UNIT_RE.finditer(txt):
            sym, val_s, unit = m.group(1), m.group(2), m.group(3)
            if sym.lower() in ("p", "n", "r", "r2", "f1", "auc", "fig", "eq"):
                continue
            if sym not in seen:
                seen.add(sym)
                bindings.append({
                    "symbol": sym,
                    "value": float(val_s),
                    "unit": unit,
                    "definition_source": "text_explicit",
                    "locator": pid,
                    "verbatim_excerpt": m.group(0),
                })
    return bindings


def inspect_input_dir(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    formulas: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    files_scanned: list[str] = []
    has_pdf_pages = False
    structured_all: dict[str, list[Any]] = {
        "variable_definitions": [], "derivation_steps": [], "symbolic_checks": [], "numerical_checks": [], "limit_checks": []
    }
    for k in structured_all:
        if isinstance(case_data.get(k), list):
            structured_all[k].extend(case_data[k])

    candidates: list[Path] = []
    art_dir = input_dir / "artifacts"
    if art_dir.is_dir():
        for name in ("source-formulas.xml", "publisher-source.xml"):
            if (art_dir / name).exists():
                candidates.append(art_dir / name)
        for p in sorted(art_dir.iterdir()):
            if p.is_file() and p not in candidates:
                candidates.append(p)
    for p in sorted(input_dir.iterdir()):
        if p.is_file() and p.name not in ("case.json", "task.md") and not p.name.startswith("."):
            candidates.append(p)

    seen_fids: set[str] = set()
    for fpath in candidates:
        files_scanned.append(str(fpath.relative_to(input_dir)))
        sid = fpath.stem
        if fpath.suffix.lower() == ".xml":
            fs, ps = extract_from_xml(fpath, sid)
        else:
            fs, ps, hp, st = extract_from_text_or_pdf(fpath, sid)
            has_pdf_pages = has_pdf_pages or hp
            for k, vals in st.items():
                structured_all[k].extend(vals)
        for f in fs:
            if f["formula_id"] not in seen_fids:
                seen_fids.add(f["formula_id"])
                formulas.append(f)
        paragraphs.extend(ps)

    reported_metrics = []
    for p in paragraphs:
        for m in METRIC_ASSIGN_RE.findall(p["text"]):
            reported_metrics.append({"paragraph_id": p["paragraph_id"], "metric_expr": m})

    prose_vars = extract_prose_bindings(paragraphs)
    missing_branch = len(formulas) == 0
    return {
        "case_id": str(case_data.get("case_id") or ""),
        "status": "partial" if missing_branch else "success",
        "input_dir": str(input_dir),
        "has_case_json": case_path.exists(),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_md[:2000],
        "files_scanned": files_scanned,
        "has_pdf_pages": has_pdf_pages,
        "missing_math_branch": missing_branch,
        "formulas": formulas,
        "prose_variable_bindings": prose_vars,
        "reported_metrics_in_text": reported_metrics,
        "paragraphs": paragraphs,
        **{k: v for k, v in structured_all.items() if v},
    }


def render_markdown(data: dict[str, Any]) -> str:
    lines = [
        f"# Extracted Formulas & Context (`case_id`: `{data.get('case_id', '')}`)",
        f"- Input dir: `{data.get('input_dir')}` | `status`: `{data.get('status')}` | `missing_math_branch`: `{data.get('missing_math_branch')}`",
        f"- Formulas parsed: {len(data.get('formulas', []))} | Reported metrics: {len(data.get('reported_metrics_in_text', []))}",
        "",
    ]
    for f in data.get("formulas", []):
        lines.append(f"## `{f['formula_id']}` (`{f['locator']}`)")
        lines.append(f"$$ {f['latex']} $$")
        lines.append(f"- `brace_balanced`: `{f['brace_balanced']}` | `normalized_rhs`: `{f.get('normalized', {}).get('rhs_expr', '')}`")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse MathML/XML/PDF/text formulas into LaTeX, normalized AST, and provenance (V3).")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    wdir = default_work_dir()
    out_path = args.out or (wdir / "formulas_extracted.json")
    md_path = args.md_out or (wdir / "formulas_extracted.md")

    res = inspect_input_dir(in_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown(res), encoding="utf-8")

    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "formulas": len(res["formulas"]), "missing_math_branch": res["missing_math_branch"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
