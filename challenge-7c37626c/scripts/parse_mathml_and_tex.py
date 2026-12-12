#!/usr/bin/env python3
"""Multi-format MathML / XML / LaTeX / JSON / PDF formula and provenance extractor for challenge-7c37626c."""

from __future__ import annotations
import argparse, ast, json, re, shutil, subprocess, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from math_common import default_work_dir, discover_case_json, discover_input_dir, iter_visible_files, load_json_safe, norm_ws, write_json

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover
    fitz = None

DISPLAY_TEX_RE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\begin\{(?:equation|align|gather)\*?\}(.+?)\\end\{(?:equation|align|gather)\*?\}", re.DOTALL)
INLINE_TEX_RE = re.compile(r"(?<!\$)\$([^$\n]{1,120}=[^$\n]{1,120})\$(?!\$)")
SYMBOLIC_EQ_RE = re.compile(r"(?:[A-Za-zα-ωΑ-Ω][A-Za-z0-9_]*\s*(?:\([^)]{1,20}\))?\s*=\s*[^.;\n]{2,120})")
MATH_OP_RE = re.compile(r"[+\-*/^_]|\\frac|\\sum|\\int|\\sqrt|\\prod|\\exp|\\log|\\sin|\\cos")
METRIC_ASSIGN_RE = re.compile(r"\b(?:n|p|r|R2|R\^2|AUC|F1|accuracy|RMSE|MAE|SD|SEM)\s*[<≤=>≈]\s*[-+]?\d+(?:\.\d+)?%?", re.I)
VAR_VALUE_UNIT_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]{0,12})\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)(?![A-Za-z0-9_])(?:[ \t]+([A-Za-zμµΩ%°]+(?:/[A-Za-z0-9^²³·*]+|\^[+\-]?\d+)?))?")
PROSE_DEF_RE = re.compile(r"\bwhere\s+([A-Za-z][A-Za-z0-9_]{0,12})\s+(?:is|denotes|represents)\s+([^,.;\n]{3,70})", re.I)
NON_UNIT_WORDS = {"in", "is", "at", "by", "to", "on", "of", "for", "and", "or", "give", "gives", "with", "under", "from", "when", "where", "as"}
KNOWN_FUNCS = {"sin", "cos", "tan", "sinh", "cosh", "tanh", "asin", "acos", "atan", "exp", "log", "log10", "ln", "sqrt", "abs"}
TEX_SYMBOL_MAP = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\epsilon", "ζ": r"\zeta", "η": r"\eta",
    "θ": r"\theta", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi", "π": r"\pi",
    "ρ": r"\rho", "σ": r"\sigma", "τ": r"\tau", "φ": r"\phi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Δ": r"\Delta", "Σ": r"\Sigma", "Π": r"\Pi", "Ω": r"\Omega", "Φ": r"\Phi", "Ψ": r"\Psi",
    "×": r"\times", "÷": r"\div", "±": r"\pm", "≤": r"\le", "≥": r"\ge", "≈": r"\approx", "≠": r"\neq",
    "→": r"\to", "∑": r"\sum", "∫": r"\int", "∂": r"\partial", "∞": r"\infty", "·": r"\cdot",
}
GREEK_NAMES = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "kappa", "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "phi", "chi", "psi", "omega", "Delta", "Sigma", "Pi", "Omega", "Phi", "Psi"]


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _map_sym(tok: str) -> str:
    tok = norm_ws(tok)
    if tok in TEX_SYMBOL_MAP:
        return TEX_SYMBOL_MAP[tok]
    for k, v in TEX_SYMBOL_MAP.items():
        if k in tok:
            tok = tok.replace(k, v + " ")
    return norm_ws(tok)


def mathml_to_latex(el: ET.Element) -> str:
    lt, ch = _local(el.tag), list(el)
    if lt in ("math", "mrow", "mstyle", "mpadded", "mphantom", "menclose", "semantics"):
        return mathml_to_latex(ch[0]) if (lt == "semantics" and ch) else norm_ws(" ".join(mathml_to_latex(c) for c in ch))
    if lt in ("mi", "mn", "mo"): return _map_sym(el.text or "")
    if lt == "mtext": return rf"\text{{{t}}}" if (t := norm_ws(el.text or "")) else ""
    if lt == "mspace": return " "
    if lt == "mfrac" and len(ch) >= 2: return rf"\frac{{{mathml_to_latex(ch[0])}}}{{{mathml_to_latex(ch[1])}}}"
    if lt == "msup" and len(ch) >= 2: return f"{{{mathml_to_latex(ch[0])}}}^{{{mathml_to_latex(ch[1])}}}"
    if lt in ("msub", "munder") and len(ch) >= 2: return (f"{{{mathml_to_latex(ch[0])}}}" if lt == "msub" else mathml_to_latex(ch[0])) + f"_{{{mathml_to_latex(ch[1])}}}"
    if lt in ("msubsup", "munderover") and len(ch) >= 3: return (f"{{{mathml_to_latex(ch[0])}}}" if lt == "msubsup" else mathml_to_latex(ch[0])) + f"_{{{mathml_to_latex(ch[1])}}}^{{{mathml_to_latex(ch[2])}}}"
    if lt == "mmultiscripts" and ch:
        rest, b = [mathml_to_latex(c) for c in ch[1:] if _local(c.tag) not in ("mprescripts", "none")], mathml_to_latex(ch[0])
        return f"{{{b}}}_{{{' '.join(rest[:1])}}}^{{{' '.join(rest[1:2])}}}" if rest else b
    if lt == "msqrt": return rf"\sqrt{{{norm_ws(' '.join(mathml_to_latex(c) for c in ch))}}}"
    if lt == "mroot" and len(ch) >= 2: return rf"\sqrt[{mathml_to_latex(ch[1])}]{{{mathml_to_latex(ch[0])}}}"
    if lt == "mover" and len(ch) >= 2:
        b, over = mathml_to_latex(ch[0]), mathml_to_latex(ch[1])
        return rf"\hat{{{b}}}" if over in ("^", r"\hat") else (rf"\bar{{{b}}}" if over in ("¯", "-", "_") else rf"\overset{{{over}}}{{{b}}}")
    if lt == "mfenced":
        op, cl, sep = el.attrib.get("open", "("), el.attrib.get("close", ")"), (el.attrib.get("separators", ",") or ",")[0]
        return rf"\left{op} {f' {sep} '.join(mathml_to_latex(c) for c in ch)} \right{cl}"
    if lt == "mtable":
        return r"\begin{matrix} " + r" \\ ".join(" & ".join(mathml_to_latex(td) for td in tr if _local(td.tag) == "mtd") for tr in ch if _local(tr.tag) == "mtr") + r" \end{matrix}"
    return norm_ws(" ".join(p for p in [_map_sym(el.text or "")] + [mathml_to_latex(c) for c in ch] if p))


def check_brace_balance(latex: str) -> bool:
    depth, i = 0, 0
    while i < len(latex):
        if latex[i] == "\\" and i + 1 < len(latex):
            i += 2; continue
        depth += (latex[i] == "{") - (latex[i] == "}")
        if depth < 0:
            return False
        i += 1
    return depth == 0


def _replace_cmd_args(s: str, cmd: str, n_args: int, fmt: Any) -> str:
    out = s
    while (idx := out.find(cmd)) != -1:
        cur, args, ok = idx + len(cmd), [], True
        for _ in range(n_args):
            while cur < len(out) and out[cur] == " ":
                cur += 1
            if cur >= len(out) or out[cur] != "{":
                ok = False; break
            depth, start, j = 0, cur + 1, cur
            while j < len(out):
                if out[j] == "\\" and j + 1 < len(out):
                    j += 2; continue
                depth += (out[j] == "{") - (out[j] == "}")
                if depth == 0:
                    args.append(out[start:j]); cur = j + 1; break
                j += 1
            else:
                ok = False; break
        if not ok:
            break
        out = out[:idx] + fmt(*args) + out[cur:]
    return out


def normalize_latex_to_expr(latex: str) -> dict[str, Any]:
    s = (latex or "").strip()
    for ch, rep in (("−", "-"), ("×", "*"), ("·", "*"), ("÷", "/"), ("²", "**2"), ("³", "**3")):
        s = s.replace(ch, rep)
    s = re.sub(r"\\left\s*\|(.+?)\\right\s*\|", r"abs(\1)", s)
    s = re.sub(r"\\left\s*([(\[{])", r"\1", re.sub(r"\\right\s*([)\]}])", r"\1", s))
    for cmd in ("text", "mathrm", "mathbf", "mathit", "operatorname", "hat", "bar", "overline", "tilde", "vec"):
        s = _replace_cmd_args(s, rf"\{cmd}", 1, lambda a: a)
    s = re.sub(r"\\(?:cdot|times)\b", "*", re.sub(r"\\ln\b", "log", re.sub(r"\\div\b", "/", s)))
    for fn in ("sin", "cos", "tan", "sinh", "cosh", "tanh", "exp", "log", "abs"):
        s = re.sub(rf"\\{fn}\b", fn, s)
    for g in GREEK_NAMES:
        s = re.sub(rf"\\{g}\b", g, s)
    s = re.sub(r"\{?([A-Za-z][A-Za-z0-9]*)\}?\s*_\s*\{([A-Za-z0-9_]+)\}", r"\1_\2", s)
    s = re.sub(r"([A-Za-z][A-Za-z0-9]*)\s*_\s*([A-Za-z0-9]+)", r"\1_\2", s)
    s = _replace_cmd_args(s, r"\frac", 2, lambda a, b: f"(({a})/({b}))")
    s = re.sub(r"\\sqrt\[([^\]]+)\]\{([^{}]+)\}", r"((\2)**(1/(\1)))", s)
    s = _replace_cmd_args(s, r"\sqrt", 1, lambda a: f"sqrt({a})")
    s = re.sub(r"\{([^{}]+)\}\s*\^\s*\{([^{}]+)\}", r"(\1)**(\2)", s)
    s = re.sub(r"\^\s*\{([^{}]+)\}", r"**(\1)", re.sub(r"\^\s*([A-Za-z0-9_]+)", r"**\1", s)).replace("{", "(").replace("}", ")")

    def _ins(expr: str) -> str:
        e = re.sub(r"(\d)(?![eE][+-]?\d)\s*([A-Za-z(])", r"\1*\2", norm_ws(expr))
        e = re.sub(r"\)\s*([A-Za-z0-9(])", r")*\1", e)
        e = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", lambda m: m.group(0) if m.group(1) in KNOWN_FUNCS else f"{m.group(1)}*(", e)
        return re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\s+(?=[A-Za-z0-9_(])", lambda m: m.group(1) if m.group(1) in KNOWN_FUNCS else f"{m.group(1)}*", e).replace(" ", "")

    parts = s.split("=", 1)
    lhs, rhs = (_ins(parts[0]), _ins(parts[1])) if len(parts) == 2 else ("", _ins(parts[0]))
    syms = sorted({t for t in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", f"{lhs} {rhs}") if t not in KNOWN_FUNCS and t not in ("pi", "e")})
    syntax_ok = False
    if rhs:
        try:
            ast.parse(rhs.replace("^", "**"), mode="eval"); syntax_ok = True
        except SyntaxError:
            pass
    return {"lhs_expr": lhs, "rhs_expr": rhs, "symbols": syms, "syntax_valid": syntax_ok}


def _mk_f(fid: str, sid: str, kind: str, latex: str, loc: str, ex: str = "", mml: str = "") -> dict[str, Any]:
    return {"formula_id": fid, "source_id": sid, "kind": kind, "latex": latex, "brace_balanced": check_brace_balance(latex), "locator": loc, "context_excerpt": ex[:280], "raw_mathml": mml[:1200], "normalized": normalize_latex_to_expr(latex)}


def scan_prose_formulas(text: str, pid: str, sid: str, loc: str, idx0: int) -> list[dict[str, Any]]:
    if f1 := [_mk_f(f"{pid}-eq{idx0 + i + 1}", sid, "display_tex", c, loc, text) for i, m in enumerate(DISPLAY_TEX_RE.finditer(text)) if (c := norm_ws(m.group(1) or m.group(2) or m.group(3) or ""))]:
        return f1
    if f2 := [_mk_f(f"{pid}-eq{idx0 + i + 1}", sid, "inline_tex", c, loc, text) for i, m in enumerate(INLINE_TEX_RE.finditer(text)) if (c := norm_ws(m.group(1))) and MATH_OP_RE.search(c)]:
        return f2
    return [_mk_f(f"{pid}-eq{idx0 + i + 1}", sid, "text_equation", norm_ws(m), loc, text) for i, m in enumerate(SYMBOLIC_EQ_RE.findall(text)) if MATH_OP_RE.search(norm_ws(m)) and not re.match(r"^(?:p|n|r|R2|accuracy|AUC|F1)\s*=", norm_ws(m), re.I)]


def extract_from_xml(xml_path: Path, sid: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    try:
        root = ET.parse(xml_path).getroot()
    except (ET.ParseError, OSError) as exc:
        return [], [], [f"Malformed XML skipped ({xml_path.name}): {exc}"]
    formulas, paragraphs, f_idx, p_idx = [], [], 0, 0
    for el in root.iter():
        lt = _local(el.tag)
        if lt == "p" and (txt := norm_ws("".join(el.itertext()))):
            p_idx += 1; paragraphs.append({"paragraph_id": el.attrib.get("id") or f"{sid}-p{p_idx}", "section": "Body", "page": None, "text": txt})
        elif lt in ("disp-formula", "inline-formula", "formula") or (lt == "math" and el.attrib.get("id")):
            fid, f_idx = (el.attrib.get("id") or f"{sid}-f{f_idx + 1}"), f_idx + 1
            mn = [el] if lt == "math" else [s for s in el.iter() if _local(s.tag) == "math"]
            if mn:
                formulas.append(_mk_f(fid, sid, lt, mathml_to_latex(mn[0]), f"{xml_path.name}#{fid}", mml=ET.tostring(mn[0], encoding="unicode")))
            elif txt := norm_ws("".join(el.itertext())):
                formulas.append(_mk_f(fid, sid, lt, txt, f"{xml_path.name}#{fid}"))
    if not formulas:
        for el in root.iter():
            if _local(el.tag) == "math":
                f_idx += 1; fid = el.attrib.get("id") or f"{sid}-math-{f_idx}"
                formulas.append(_mk_f(fid, sid, "mathml", mathml_to_latex(el), f"{xml_path.name}#{fid}", mml=ET.tostring(el, encoding="unicode")))
    return formulas, paragraphs, []


def extract_from_text_or_pdf(path: Path, sid: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool, dict[str, Any], list[str]]:
    formulas, paragraphs, warnings, has_pdf, structured, suf = [], [], [], False, {}, path.suffix.lower()
    if suf == ".pdf":
        has_pdf, page_texts = True, []
        if fitz is not None:
            try:
                doc = fitz.open(str(path))
                page_texts = [pg.get_text("text") or "" for pg in doc] if not doc.needs_pass else []
                if doc.needs_pass: warnings.append(f"Encrypted PDF skipped: {path.name}")
                doc.close()
            except Exception as exc:
                warnings.append(f"PDF read error ({path.name}): {exc}")
        if not page_texts and (pdftotext := shutil.which("pdftotext")):
            pr = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, timeout=20, check=False)
            page_texts = pr.stdout.split("\f") if pr.returncode == 0 else []
        for pg_i, pg_txt in enumerate(page_texts, 1):
            for b_i, chunk in enumerate(re.split(r"\n\s*\n", pg_txt), 1):
                if t := norm_ws(chunk):
                    pid = f"{sid}-p{pg_i}-b{b_i}"
                    paragraphs.append({"paragraph_id": pid, "section": f"page_{pg_i}", "page": pg_i, "text": t})
                    formulas.extend(scan_prose_formulas(t, pid, sid, f"page {pg_i}, {pid}", len(formulas)))
    elif suf in (".md", ".txt", ".tex"):
        for idx, chunk in enumerate(re.split(r"\n\s*\n", path.read_text(encoding="utf-8", errors="replace")), 1):
            if t := norm_ws(chunk):
                pid = f"{sid}-p{idx}"
                paragraphs.append({"paragraph_id": pid, "section": "Body", "page": None, "text": t})
                formulas.extend(scan_prose_formulas(t, pid, sid, pid, len(formulas)))
    elif suf == ".json":
        data, err = load_json_safe(path)
        if err: warnings.append(err)
        elif isinstance(data, dict):
            structured = {k: data[k] for k in ("variable_definitions", "derivation_steps", "symbolic_checks", "numerical_checks", "limit_checks") if isinstance(data.get(k), list)}
            items = [sub for k in ("paragraphs", "blocks", "sections") for it in (data.get(k) if isinstance(data.get(k), list) else []) if isinstance(it, dict) for sub in (it["paragraphs"] if isinstance(it.get("paragraphs"), list) else [it]) if isinstance(sub, dict)]
            for idx, item in enumerate(items, 1):
                if t := norm_ws(str(item.get("text") or item.get("content") or "")):
                    pid = str(item.get("paragraph_id") or item.get("id") or f"{sid}-p{idx}")
                    paragraphs.append({"paragraph_id": pid, "section": str(item.get("section") or "Body"), "page": None, "text": t})
                    formulas.extend(scan_prose_formulas(t, pid, sid, pid, len(formulas)))
    return formulas, paragraphs, has_pdf, structured, warnings


def extract_prose_bindings(paragraphs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bindings, seen, skip = [], set(), {"p", "n", "r", "r2", "f1", "auc", "fig", "eq"}
    for p in paragraphs:
        txt, pid = p.get("text", ""), p.get("paragraph_id", "")
        for m in VAR_VALUE_UNIT_RE.finditer(txt):
            if (sym := m.group(1)).lower() not in skip and sym not in seen:
                raw_u = m.group(3) or "unreported"
                unit = "unreported" if raw_u.lower() in NON_UNIT_WORDS else raw_u
                seen.add(sym); bindings.append({"symbol": sym, "value": float(m.group(2)), "unit": unit, "definition_source": "text_explicit", "locator": pid, "verbatim_excerpt": m.group(0)})
        for m in PROSE_DEF_RE.finditer(txt):
            if (sym := m.group(1)).lower() not in skip and sym not in seen:
                seen.add(sym); bindings.append({"symbol": sym, "value": None, "unit": "unreported", "meaning": norm_ws(m.group(2)), "definition_source": "context_inferred", "locator": pid, "verbatim_excerpt": m.group(0)})
    return bindings


def inspect_input_dir(input_dir: Path) -> dict[str, Any]:
    case_path = discover_case_json(None, input_dir)
    raw_case, case_err = load_json_safe(case_path) if case_path else ({}, None)
    case_data = raw_case if isinstance(raw_case, dict) else {}
    parse_warnings: list[str] = [case_err] if (case_path and case_err) else ([] if isinstance(raw_case, dict) else ["case.json root must be a JSON object"])
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""
    structured_all = {k: list(case_data[k]) if isinstance(case_data.get(k), list) else [] for k in ("variable_definitions", "derivation_steps", "symbolic_checks", "numerical_checks", "limit_checks")}
    candidates: list[Path] = []
    if (art_dir := input_dir / "artifacts").is_dir():
        candidates.extend(art_dir / n for n in ("source-formulas.xml", "publisher-source.xml") if (art_dir / n).is_file())
        candidates.extend(p for p in iter_visible_files(art_dir, False) if p not in candidates)
    candidates.extend(p for p in iter_visible_files(input_dir, False) if p.name not in ("case.json", "input.json", "task.md"))

    formulas, paragraphs, files_scanned, has_pdf_pages, seen_fids = [], [], [], False, set()
    for fpath in candidates:
        files_scanned.append(fpath.relative_to(input_dir).as_posix())
        if fpath.suffix.lower() == ".xml":
            fs, ps, ws = extract_from_xml(fpath, fpath.stem)
        else:
            fs, ps, hp, st, ws = extract_from_text_or_pdf(fpath, fpath.stem)
            has_pdf_pages = has_pdf_pages or hp
            for k, vals in st.items():
                structured_all[k].extend(vals)
        parse_warnings.extend(ws)
        for f in fs:
            if f["formula_id"] not in seen_fids:
                seen_fids.add(f["formula_id"]); formulas.append(f)
        paragraphs.extend(ps)

    reported = [{"paragraph_id": p["paragraph_id"], "metric_expr": m} for p in paragraphs for m in METRIC_ASSIGN_RE.findall(p["text"])]
    missing_branch = len(formulas) == 0
    return {
        "case_id": str(case_data.get("case_id") or ""), "status": "partial" if missing_branch else "success",
        "input_dir": str(input_dir), "has_case_json": case_path is not None, "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_md[:2000], "files_scanned": files_scanned, "has_pdf_pages": has_pdf_pages,
        "missing_math_branch": missing_branch, "parse_warnings": parse_warnings, "formulas": formulas,
        "prose_variable_bindings": extract_prose_bindings(paragraphs), "reported_metrics_in_text": reported, "paragraphs": paragraphs,
        **{k: v for k, v in structured_all.items() if v},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Parse MathML/XML/PDF/text formulas into LaTeX, normalized AST, and provenance.")
    ap.add_argument("--input-dir", type=Path, default=None); ap.add_argument("--case-json", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None); ap.add_argument("--md-out", type=Path, default=None)
    args = ap.parse_args()
    wdir, res = default_work_dir(), inspect_input_dir(discover_input_dir(args.input_dir, args.case_json))
    write_json(args.out or (wdir / "formulas_extracted.json"), res)
    md_path = args.md_out or (wdir / "formulas_extracted.md")
    md_lines = [f"# Extracted Formulas (`{res.get('case_id', '')}`)", f"- Status: `{res['status']}` | Formulas: {len(res['formulas'])} | Missing Branch: `{res['missing_math_branch']}`"] + [f"## `{f['formula_id']}` (`{f['locator']}`)\n$$ {f['latex']} $$" for f in res["formulas"]]
    md_path.parent.mkdir(parents=True, exist_ok=True); md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "formulas": len(res["formulas"]), "missing_math_branch": res["missing_math_branch"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
