#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency sentence-level polish auditor for product-arena-02-7051d92d (Writing 02).
- Auto-discovers input dir (--input-dir -> /input -> /app/input -> ./input -> cwd)
- Tolerates missing case.json and varied filenames (.md, .txt, .tex, .docx, .pdf, .json)
- Extracts protected invariants per sentence (numbers, units, citations, LaTeX macros,
  figure/table refs, negation/scope triggers, epistemic qualifier tier, locked spans),
  term/acronym variants, and Chinglish/hype/AI-tell clichés in < 1s.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

AUDITOR_VERSION = "2.0.0"

NUM_UNIT_RE = re.compile(
    r"(?:(?:HR|OR|RR|SD|SEM|CI|n|N|r|R2|R²|P|p)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?|"
    r"-?\d+(?:\.\d+)?\s*(?:%|‰|mg|g|kg|µg|mL|L|mm|cm|nm|µm|°C|h|min|s|patients|cases|samples|例))",
    re.IGNORECASE,
)
CITE_RE = re.compile(r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-']+[^)]{0,40},\s*\d{4}[a-z]?\)|\\cite[a-z]*\{[^}]+\})")
FIG_REF_RE = re.compile(r"(?:(?:Fig(?:ure)?|Table|Tab\.|图|表)\s*\.?\s*S?\d+[A-Za-z]?)", re.IGNORECASE)
LATEX_MACRO_RE = re.compile(r"\\(?:cite[a-z]*|ref|eqref|label)\{[^}]+\}|\$[^$\n]+\$")
LOCKED_RE = re.compile(r"(?:【\s*锁定\s*】|\[LOCKED\]|\[READ-ONLY\]|只读段|不得修改)", re.IGNORECASE)
NEG_RE = re.compile(r"\b(?:not|no|never|neither|nor|only|unless|except|without)\b|仅|除非|并非|未|无", re.IGNORECASE)

TENTATIVE_RE = re.compile(r"\b(?:may|might|could|suggests?|appears?\s+to|preliminary|potentially)\b|可能|提示|初步", re.IGNORECASE)
MODERATE_RE = re.compile(r"\b(?:indicates?|associated\s+with|supports?|correlates?)\b|表明|相关|支持", re.IGNORECASE)
DEFINITIVE_RE = re.compile(r"\b(?:proves?|demonstrates?|confirms?|establishes?|causes?)\b|证明|证实|确证|导致", re.IGNORECASE)

STYLE_SMELLS = [
    ("hype", re.compile(r"\b(?:groundbreaking|revolutionary|paradigm[- ]shift|perfectly\s+solves?|first\s+ever)\b|首次完美解决|颠覆性", re.IGNORECASE)),
    ("chinglish", re.compile(r"\b(?:with\s+the\s+rapid\s+development\s+of|there\s+are\s+many\s+factors|have\s+a\s+great\s+significance)\b|随着[^。；\n]{2,15}快速发展", re.IGNORECASE)),
    ("ai_tell", re.compile(r"(?:不是[^。；\n]{1,20}而是|综上所述[^。；\n]{0,15}重要意义|\bit\s+is\s+worth\s+noting\s+that\b|\bin\s+a\s+word\b)", re.IGNORECASE)),
]


def resolve_input_dir(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir() and any(cand.iterdir()):
            return cand
    if (Path.cwd() / "case.json").exists():
        return Path.cwd()
    return Path(explicit) if explicit else (Path.cwd() / "__no_input__")


def resolve_default_out(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_docx(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for p in root.findall(f".//{w_ns}p"):
                    txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
                    if txt:
                        parts.append(txt)
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        return ""
    return "\n\n".join(parts)


def read_pdf(path: Path) -> str:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
    out: list[str] = []
    for st in streams:
        data = st
        try:
            data = zlib.decompress(st)
        except zlib.error:
            pass
        lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
        if lits:
            out.append(" ".join(x.decode("latin-1", errors="replace").replace("\\(", "(").replace("\\)", ")") for x in lits))
    return "\n".join(out)


def read_any_text(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        return read_docx(path)
    if suf == ".pdf":
        return read_pdf(path)
    return path.read_text(encoding="utf-8", errors="replace")


def split_sentences(text: str) -> list[str]:
    safe = (
        text.replace("et al.", "et al<DOT>")
        .replace("Fig.", "Fig<DOT>")
        .replace("Tab.", "Tab<DOT>")
        .replace("Eq.", "Eq<DOT>")
        .replace("e.g.", "e<DOT>g<DOT>")
        .replace("i.e.", "i<DOT>e<DOT>")
    )
    chunks = re.split(r"(?<=[。！？!?\.])\s+|\n+", safe)
    return [c.replace("<DOT>", ".").strip() for c in chunks if c and c.strip()]


def classify_tier(sent: str) -> str:
    if TENTATIVE_RE.search(sent):
        return "tentative"
    if DEFINITIVE_RE.search(sent):
        return "definitive"
    if MODERATE_RE.search(sent):
        return "moderate"
    return "neutral"


def detect_term_variants(text: str) -> list[dict[str, Any]]:
    buckets: dict[str, set[str]] = {}
    for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{2,}\b", text):
        if "-" in tok or any(c.isupper() for c in tok[1:]):
            stem = re.sub(r"[-_]", "", tok).lower()
            buckets.setdefault(stem, set()).add(tok)
    return [{"stem": stem, "forms": sorted(forms)} for stem, forms in sorted(buckets.items()) if len(forms) > 1]


def audit_input(input_dir: Path) -> dict[str, Any]:
    if not input_dir.exists():
        return {"auditor_version": AUDITOR_VERSION, "status": "unable_to_determine", "error": f"Input dir missing: {input_dir}", "sentences": []}

    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}

    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    draft_files: list[Path] = []
    glossary_files: list[Path] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        nl = p.name.lower()
        if any(k in nl for k in ("glossary", "terms", "style")):
            glossary_files.append(p)
        elif p.suffix.lower() in (".md", ".txt", ".tex", ".docx", ".pdf", ".json"):
            draft_files.append(p)

    draft_text = ""
    draft_id = "case.json"
    if draft_files:
        # Prefer explicit draft/manuscript file, else concatenate readable drafts
        preferred = [p for p in draft_files if any(k in p.name.lower() for k in ("draft", "manuscript", "paper", "text", "abstract"))]
        chosen = preferred[0] if preferred else draft_files[0]
        draft_id = chosen.relative_to(input_dir).as_posix()
        draft_text = read_any_text(chosen)
        if not draft_text.strip() and len(draft_files) > 1:
            for alt in draft_files:
                cand_txt = read_any_text(alt)
                if cand_txt.strip():
                    draft_id = alt.relative_to(input_dir).as_posix()
                    draft_text = cand_txt
                    break
    if not draft_text.strip():
        for k in ("draft", "manuscript", "original", "text", "source_text"):
            if isinstance(case_data.get(k), str) and case_data[k].strip():
                draft_text = case_data[k]
                break

    if not draft_text.strip():
        return {
            "auditor_version": AUDITOR_VERSION,
            "input_dir": str(input_dir),
            "case_id": str(case_data.get("case_id") or ""),
            "output_contract": case_data.get("output_contract", {}),
            "status": "unable_to_determine",
            "error": "No manuscript text found to polish.",
            "sentences": [],
            "protected_invariants": {},
            "term_variants_detected": [],
            "glossary_inputs": [],
        }

    sents_raw = split_sentences(draft_text)
    sentences: list[dict[str, Any]] = []
    locked_spans: list[str] = []
    all_nums: set[str] = set()
    all_cites: set[str] = set()
    all_figs: set[str] = set()
    all_macros: set[str] = set()

    for idx, s in enumerate(sents_raw, start=1):
        is_locked = bool(LOCKED_RE.search(s))
        if is_locked:
            locked_spans.append(s)
        nums = [m.group(0).strip() for m in NUM_UNIT_RE.finditer(s)]
        cites = [m.group(0).strip() for m in CITE_RE.finditer(s)]
        figs = [m.group(0).strip() for m in FIG_REF_RE.finditer(s)]
        macros = [m.group(0).strip() for m in LATEX_MACRO_RE.finditer(s)]
        negs = [m.group(0).strip() for m in NEG_RE.finditer(s)]
        flags = [label for label, pat in STYLE_SMELLS if pat.search(s)]

        all_nums.update(nums)
        all_cites.update(cites)
        all_figs.update(figs)
        all_macros.update(macros)

        sentences.append(
            {
                "sentence_id": f"S{idx:03d}",
                "locked": is_locked,
                "text": s,
                "epistemic_tier": classify_tier(s),
                "numbers_units": nums,
                "citations": cites,
                "figure_table_refs": figs,
                "latex_macros": macros,
                "negation_cues": negs,
                "style_flags": flags,
            }
        )

    glossary_inputs = [
        {"file": p.relative_to(input_dir).as_posix(), "content": read_any_text(p)}
        for p in glossary_files
    ]
    term_variants = detect_term_variants(draft_text)

    return {
        "auditor_version": AUDITOR_VERSION,
        "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id") or ""),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:800],
        "output_contract": case_data.get("output_contract", {}),
        "status": "success",
        "draft_material_id": draft_id,
        "original_text": draft_text,
        "sentences": sentences,
        "locked_spans": locked_spans,
        "protected_invariants": {
            "numbers_and_units": sorted(all_nums),
            "citations": sorted(all_cites),
            "figure_table_refs": sorted(all_figs),
            "latex_macros": sorted(all_macros),
        },
        "term_variants_detected": term_variants,
        "glossary_inputs": glossary_inputs,
        "stats": {
            "sentence_count": len(sentences),
            "flagged_style_sentences": sum(1 for s in sentences if s["style_flags"]),
            "term_variant_groups": len(term_variants),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit manuscript for academic language polishing (product-arena-02-7051d92d)")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovered if omitted)")
    parser.add_argument("--out", default="", help="Output JSON path")
    parser.add_argument("--md-out", default="", help="Optional markdown summary path")
    args = parser.parse_args()

    in_dir = resolve_input_dir(args.input_dir or None)
    out_p = Path(args.out) if args.out else resolve_default_out("work/polish_audit.json")

    res = audit_input(in_dir)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# Polish Audit (`{res.get('case_id') or 'AUTO'}`)",
            f"- Input dir: `{in_dir}` | Draft: `{res.get('draft_material_id', '')}`",
            f"- Sentences: {res.get('stats', {}).get('sentence_count', 0)}",
            f"- Protected invariants: {res.get('protected_invariants', {})}",
            f"- Term variant groups: {res.get('term_variants_detected', [])}",
        ]
        md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] Audited polish invariants {res.get('stats', {})} -> {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
