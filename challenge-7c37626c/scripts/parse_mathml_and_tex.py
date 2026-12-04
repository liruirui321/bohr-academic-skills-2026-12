#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) MathML / XML / LaTeX / PDF formula extractor
for challenge-7c37626c (Formula Parsing & Mathematical Reasoning).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

EQ_LINE_RE = re.compile(r"(?:\$\$.+?\$\$|\\\[.+?\\\]|[A-Za-zα-ωΑ-Ω]\w*\s*=\s*[^.;\n]{2,80})")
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


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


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
    """Recursively convert a MathML element tree into LaTeX preserving brackets & scripts."""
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
        num = mathml_to_latex(children[0])
        den = mathml_to_latex(children[1])
        return rf"\frac{{{num}}}{{{den}}}"
    if lt == "msup" and len(children) >= 2:
        base = mathml_to_latex(children[0])
        sup = mathml_to_latex(children[1])
        return f"{{{base}}}^{{{sup}}}"
    if lt == "msub" and len(children) >= 2:
        base = mathml_to_latex(children[0])
        sub = mathml_to_latex(children[1])
        return f"{{{base}}}_{{{sub}}}"
    if lt == "msubsup" and len(children) >= 3:
        base = mathml_to_latex(children[0])
        sub = mathml_to_latex(children[1])
        sup = mathml_to_latex(children[2])
        return f"{{{base}}}_{{{sub}}}^{{{sup}}}"
    if lt == "msqrt":
        inner = norm_ws(" ".join(mathml_to_latex(c) for c in children))
        return rf"\sqrt{{{inner}}}"
    if lt == "mroot" and len(children) >= 2:
        base = mathml_to_latex(children[0])
        idx = mathml_to_latex(children[1])
        return rf"\sqrt[{idx}]{{{base}}}"
    if lt == "mover" and len(children) >= 2:
        base = mathml_to_latex(children[0])
        over = mathml_to_latex(children[1])
        if over in ("^", r"\hat"):
            return rf"\hat{{{base}}}"
        if over in ("¯", "-", "_"):
            return rf"\bar{{{base}}}"
        return rf"\overset{{{over}}}{{{base}}}"
    if lt == "munder" and len(children) >= 2:
        base = mathml_to_latex(children[0])
        under = mathml_to_latex(children[1])
        return f"{base}_{{{under}}}"
    if lt == "munderover" and len(children) >= 3:
        base = mathml_to_latex(children[0])
        under = mathml_to_latex(children[1])
        over = mathml_to_latex(children[2])
        return f"{base}_{{{under}}}^{{{over}}}"
    if lt == "mfenced":
        op = el.attrib.get("open", "(")
        cl = el.attrib.get("close", ")")
        sep = el.attrib.get("separators", ",") or ","
        inner = f" {sep[0]} ".join(mathml_to_latex(c) for c in children)
        return rf"\left{op} {inner} \right{cl}"
    if lt == "mtable":
        rows = []
        for tr in children:
            if local_tag(tr.tag) == "mtr":
                cells = [mathml_to_latex(td) for td in tr if local_tag(td.tag) == "mtd"]
                rows.append(" & ".join(cells))
        return r"\begin{matrix} " + r" \\ ".join(rows) + r" \end{matrix}"

    # Generic fallback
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


def extract_from_xml(xml_path: Path, source_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    formulas: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    f_idx = 0
    p_idx = 0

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
                formulas.append(
                    {
                        "formula_id": fid,
                        "source_id": source_id,
                        "kind": lt,
                        "latex": latex,
                        "brace_balanced": check_brace_balance(latex),
                        "locator": f"{xml_path.name}#{fid}",
                        "raw_mathml": ET.tostring(math_nodes[0], encoding="unicode")[:1200],
                    }
                )
            else:
                txt = norm_ws("".join(el.itertext()))
                if txt:
                    f_idx += 1
                    formulas.append(
                        {
                            "formula_id": fid,
                            "source_id": source_id,
                            "kind": lt,
                            "latex": txt,
                            "brace_balanced": check_brace_balance(txt),
                            "locator": f"{xml_path.name}#{fid}",
                            "raw_mathml": "",
                        }
                    )

    # Catch standalone <mml:math> if not wrapped in disp-formula/inline-formula
    if not formulas:
        for el in root.iter():
            if local_tag(el.tag) == "math":
                f_idx += 1
                fid = el.attrib.get("id") or f"{source_id}-math-{f_idx}"
                latex = mathml_to_latex(el)
                formulas.append(
                    {
                        "formula_id": fid,
                        "source_id": source_id,
                        "kind": "mathml",
                        "latex": latex,
                        "brace_balanced": check_brace_balance(latex),
                        "locator": f"{xml_path.name}#{fid}",
                        "raw_mathml": ET.tostring(el, encoding="unicode")[:1200],
                    }
                )
    return formulas, paragraphs


def extract_from_text_or_pdf(path: Path, source_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    formulas: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    has_pdf = False

    if path.suffix.lower() == ".pdf":
        has_pdf = True
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            pr = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, check=False)
            if pr.returncode == 0:
                for pg_i, pg_txt in enumerate(pr.stdout.split("\f"), start=1):
                    for b_i, chunk in enumerate(re.split(r"\n\s*\n", pg_txt), start=1):
                        t = norm_ws(chunk)
                        if t:
                            pid = f"{source_id}-p{pg_i}-b{b_i}"
                            paragraphs.append({"paragraph_id": pid, "section": f"page_{pg_i}", "page": pg_i, "text": t})
                            for m in EQ_LINE_RE.findall(t):
                                clean = m.strip("$").strip("\\[").strip("\\]").strip()
                                formulas.append(
                                    {
                                        "formula_id": f"{pid}-eq{len(formulas) + 1}",
                                        "source_id": source_id,
                                        "kind": "text_equation",
                                        "latex": clean,
                                        "brace_balanced": check_brace_balance(clean),
                                        "locator": f"page {pg_i}, {pid}",
                                        "raw_mathml": "",
                                    }
                                )
    elif path.suffix.lower() in (".md", ".txt"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        for idx, chunk in enumerate(re.split(r"\n\s*\n", raw), start=1):
            t = norm_ws(chunk)
            if t:
                pid = f"{source_id}-p{idx}"
                paragraphs.append({"paragraph_id": pid, "section": "Body", "page": None, "text": t})
                for m in EQ_LINE_RE.findall(t):
                    clean = m.strip("$").strip("\\[").strip("\\]").strip()
                    formulas.append(
                        {
                            "formula_id": f"{pid}-eq{len(formulas) + 1}",
                            "source_id": source_id,
                            "kind": "text_equation",
                            "latex": clean,
                            "brace_balanced": check_brace_balance(clean),
                            "locator": pid,
                            "raw_mathml": "",
                        }
                    )
    elif path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            for idx, item in enumerate(data.get("paragraphs") or data.get("blocks") or [], start=1):
                if isinstance(item, dict):
                    t = norm_ws(str(item.get("text") or item.get("content") or ""))
                    pid = str(item.get("paragraph_id") or item.get("id") or f"{source_id}-p{idx}")
                    if t:
                        paragraphs.append({"paragraph_id": pid, "section": str(item.get("section") or "Body"), "page": None, "text": t})
                        for m in EQ_LINE_RE.findall(t):
                            clean = m.strip("$").strip("\\[").strip("\\]").strip()
                            formulas.append(
                                {
                                    "formula_id": f"{pid}-eq{len(formulas) + 1}",
                                    "source_id": source_id,
                                    "kind": "text_equation",
                                    "latex": clean,
                                    "brace_balanced": check_brace_balance(clean),
                                    "locator": pid,
                                    "raw_mathml": "",
                                }
                            )
    return formulas, paragraphs, has_pdf


def inspect_input_dir(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    formulas: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    files_scanned: list[str] = []
    has_pdf_pages = False

    # Prefer artifacts/source-formulas.xml and artifacts/publisher-source.xml if present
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
            for f in fs:
                if f["formula_id"] not in seen_fids:
                    seen_fids.add(f["formula_id"])
                    formulas.append(f)
            paragraphs.extend(ps)
        else:
            fs, ps, hp = extract_from_text_or_pdf(fpath, sid)
            has_pdf_pages = has_pdf_pages or hp
            for f in fs:
                if f["formula_id"] not in seen_fids:
                    seen_fids.add(f["formula_id"])
                    formulas.append(f)
            paragraphs.extend(ps)

    missing_math_branch = len(formulas) == 0
    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_md[:2000],
        "files_scanned": files_scanned,
        "has_pdf_pages": has_pdf_pages,
        "missing_math_branch": missing_math_branch,
        "formulas": formulas,
        "paragraphs": paragraphs,
    }


def render_markdown(data: dict[str, Any]) -> str:
    lines = [
        f"# Extracted Formulas & Context (`case_id`: `{data.get('case_id', '')}`)",
        f"- `missing_math_branch`: `{data.get('missing_math_branch')}`",
        f"- Formulas parsed: {len(data.get('formulas', []))}",
        "",
    ]
    for f in data.get("formulas", []):
        lines.append(f"## `{f['formula_id']}` (`{f['locator']}`)")
        lines.append(f"$$ {f['latex']} $$")
        lines.append(f"- `brace_balanced`: `{f['brace_balanced']}` | `kind`: `{f['kind']}`")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse MathML/XML/PDF/text formulas into LaTeX and provenance.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    res = inspect_input_dir(args.input_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "formulas": len(res["formulas"]), "missing_math_branch": res["missing_math_branch"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
