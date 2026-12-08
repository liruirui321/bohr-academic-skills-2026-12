#!/usr/bin/env python3
"""
Zero-dependency material indexer, fact/citation extractor, & IMRaD section scaffold
generator for challenge-308a6fdc (Writing 01, V2.2).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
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

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from check_fact_preservation import (  # noqa: E402
    CITE_AY_RE, CITE_NUMERIC_RE, CITE_TEX_RE, DOI_RE, FIG_TABLE_RE,
    LOCKED_CUE_RE, NUM_UNIT_RE, canon_sec, compare_section_metrics,
    discover_case_json, discover_input_dir, extract_sec_metrics, resolve_app_path,
)

INDEXER_VERSION = "2.2.0"
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
STANDALONE_NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)(?![A-Za-z0-9_.])")
SECTION_KEYWORDS = {
    "abstract": ("abstract", "摘要"), "introduction": ("introduction", "background", "引言", "背景"),
    "methods": ("methods", "materials and methods", "methodology", "cohort", "实验方法", "方法", "材料与方法"),
    "results": ("results", "finding", "rate", "结果"), "discussion": ("discussion", "limitation", "讨论", "局限"),
    "conclusion": ("conclusion", "conclusions", "结论"), "references": ("references", "bibliography", "参考文献"),
    "declarations": ("data availability", "ethics", "competing interests", "funding", "数据可得性", "伦理", "利益冲突", "基金"),
}


def read_docx_text(path: Path) -> str:
    w_ns, parts = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}", []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            for p in root.findall(f".//{w_ns}p"):
                if txt := "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip():
                    parts.append(txt)
            for tbl in root.findall(f".//{w_ns}tbl"):
                for tr in tbl.findall(f".//{w_ns}tr"):
                    cells = ["".join((t.text or "") for t in tc.findall(f".//{w_ns}t")).strip() for tc in tr.findall(f".//{w_ns}tc")]
                    if any(cells):
                        parts.append("| " + " | ".join(cells) + " |")
    return "\n\n".join(parts)


def read_pdf_text(path: Path) -> tuple[str, list[str]]:
    notes: list[str] = []
    if pdftotext := shutil.which("pdftotext"):
        proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout, notes
        notes.append(f"pdftotext failed or empty for {path.name}")
    raw, chunks = path.read_bytes(), []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
        if hits := re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", data):
            chunks.append(" ".join(h.decode("latin-1", errors="replace").replace(r"\(", "(").replace(r"\)", ")") for h in hits))
    if not chunks:
        notes.append(f"PDF {path.name} yielded no extractable text (may require OCR)")
    return "\n".join(chunks), notes


def parse_bib_entries(text: str, material_id: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,([\s\S]*?)\n\}", text):
        etype, key, body = m.group(1).lower(), m.group(2).strip(), m.group(3)
        if etype in ("string", "preamble", "comment"):
            continue
        fields = {
            fm.group(1).lower(): re.sub(r"\s+", " ", fm.group(2) if fm.group(2) is not None else (fm.group(3) if fm.group(3) is not None else fm.group(4)) or "").strip()
            for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", body)
        }
        entries.append({"key": key, "entry_type": etype, "author": fields.get("author", ""), "year": fields.get("year", ""), "title": fields.get("title", ""), "journal": fields.get("journal", fields.get("booktitle", "")), "doi": fields.get("doi", ""), "material_id": material_id})
    return entries


def read_material_file(path: Path) -> tuple[str, list[str]]:
    suf = path.suffix.lower()
    if suf == ".docx":
        return read_docx_text(path), []
    if suf == ".pdf":
        return read_pdf_text(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    if suf in (".csv", ".tsv"):
        rows = list(csv.reader(io.StringIO(raw), delimiter="\t" if suf == ".tsv" else ","))
        return "\n".join("| " + " | ".join(r) + " |" for r in rows if any(c.strip() for c in r)), []
    if suf == ".json":
        try:
            return json.dumps(json.loads(raw), ensure_ascii=False, indent=2), []
        except json.JSONDecodeError:
            return raw, [f"Malformed JSON in {path.name}"]
    return raw, []


def discover_input_files(input_dir: Path, case_data: dict[str, Any], case_file: str, allow_recursive: bool) -> list[Path]:
    seen, files, skip = set(), [], {case_file, "case.json", "input.json", "task.md"}
    def add_path(p: Path) -> None:
        rp = p.resolve()
        if rp.is_file() and rp not in seen and rp.name not in skip and not any(part in SKIP_DIRS for part in rp.parts):
            seen.add(rp)
            files.append(rp)
    for key in ("materials", "files", "inputs", "references", "attachments"):
        for item in (case_data.get(key) if isinstance(case_data.get(key), list) else []):
            if isinstance(item, str):
                add_path(input_dir / item)
            elif isinstance(item, dict):
                for pk in ("path", "file", "file_path"):
                    if isinstance(item.get(pk), str):
                        add_path(input_dir / item[pk])
    if input_dir.is_dir():
        for p in (sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())):
            add_path(p)
    return files


def extract_facts_from_text(text: str) -> dict[str, Any]:
    cites = [f"[{m.group(1).strip()}]" for m in CITE_NUMERIC_RE.finditer(text)] + [f"({m.group(1).strip()})" for m in CITE_AY_RE.finditer(text)] + [k.strip() for m in CITE_TEX_RE.finditer(text) for k in m.group(1).split(",") if k.strip()]
    return {
        "numbers_and_units": list(dict.fromkeys(re.sub(r"\s+", " ", m.group(0).strip()) for m in NUM_UNIT_RE.finditer(text))),
        "raw_numbers": sorted(set(STANDALONE_NUM_RE.findall(text))),
        "sample_sizes": sorted({m.group(1) or m.group(2) for m in re.finditer(r"(?:n|N)\s*=\s*(\d+)|(\d+)\s*(?:例|名|patients|cases|samples|subjects)", text) if (m.group(1) or m.group(2))}),
        "dois": sorted(set(DOI_RE.findall(text))),
        "figure_table_labels": sorted(set(re.sub(r"\s+", " ", m.group(0).strip()) for m in FIG_TABLE_RE.finditer(text))),
        "inline_citations": list(dict.fromkeys(cites)),
    }


def _detect_block_section(btxt: str, current_sec: str, material_id: str) -> str:
    first = btxt.splitlines()[0].strip().lower() if btxt.strip() else ""
    if hm := re.match(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)([^\n}]+)", first):
        return canon_sec(hm.group(1))
    if re.match(r"^(?:table\s*\d+|表\s*\d+)", first) or ("|" in btxt and "---" in btxt) or material_id.lower().endswith((".csv", ".tsv")):
        return "table"
    return current_sec


def index_case(input_dir: Path, allow_recursive: bool = True, explicit_case: str = "") -> dict[str, Any]:
    case_path = discover_case_json(explicit_case, input_dir)
    case_file = case_path.name if case_path else ""
    try:
        case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path else {}
        if not isinstance(case_data, dict):
            case_data = {}
    except json.JSONDecodeError:
        case_data = {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""
    files = discover_input_files(input_dir, case_data, case_file, allow_recursive)

    materials, all_bib, all_chunks, parse_warnings, locked_spans, sizes_by_file = [], [], [], [], [], {}
    for k in ("draft", "manuscript", "context"):
        if isinstance(case_data.get(k), str) and case_data[k].strip():
            all_chunks.append(case_data[k].strip())
    if isinstance(case_data.get("source"), dict):
        all_chunks.append(json.dumps(case_data["source"], ensure_ascii=False))

    for p in files:
        try:
            rel = p.relative_to(input_dir.resolve()).as_posix()
        except ValueError:
            rel = p.name
        txt, notes = read_material_file(p)
        parse_warnings.extend(notes)
        all_chunks.append(txt)
        if p.suffix.lower() == ".bib":
            all_bib.extend(parse_bib_entries(txt, rel))
        elif p.suffix.lower() == ".json":
            try:
                jobj = json.loads(txt)
                if isinstance(jobj, list):
                    for it in jobj:
                        if isinstance(it, dict) and any(k in it for k in ("doi", "title", "author", "year")):
                            all_bib.append({"key": str(it.get("id") or it.get("key") or it.get("citation_key") or ""), "author": str(it.get("author") or it.get("authors") or ""), "year": str(it.get("year") or ""), "title": str(it.get("title") or ""), "journal": str(it.get("journal") or it.get("venue") or ""), "doi": str(it.get("doi") or ""), "material_id": rel})
            except Exception:
                pass
        blocks_raw = [b.strip() for b in re.split(r"\n\s*\n+", txt.strip()) if b.strip()]
        if len(blocks_raw) <= 1 and "\n" in txt.strip():
            blocks_raw = [b.strip() for b in txt.splitlines() if b.strip()]
        blocks = []
        for idx, btxt in enumerate(blocks_raw, 1):
            locked = bool(LOCKED_CUE_RE.search(btxt))
            if locked:
                locked_spans.append(btxt)
            blocks.append({"block_id": f"{rel}#B{idx:02d}", "locked": locked, "text": btxt})
        ff = extract_facts_from_text(txt)
        if ff["sample_sizes"]:
            sizes_by_file[rel] = set(ff["sample_sizes"])
        materials.append({"material_id": rel, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size, "block_count": len(blocks), "blocks": blocks, "facts": ff})

    mat_text = "\n\n".join(all_chunks)
    mat_low = mat_text.lower()
    global_facts = extract_facts_from_text(mat_text)
    conflicts = []
    if len(sizes_by_file) >= 2 and len(set().union(*sizes_by_file.values())) > 1:
        single = {f: next(iter(s)) for f, s in sizes_by_file.items() if len(s) == 1}
        if len(set(single.values())) > 1:
            conflicts.append({"type": "sample_size_mismatch", "details": single, "action": "Report discrepancy in uncertainties and request author confirmation."})

    sec_texts: dict[str, list[str]] = {}
    for m in materials:
        cur = "general"
        for b in m.get("blocks", []):
            sec = _detect_block_section(b["text"], cur, m["material_id"])
            if sec != "table":
                cur = sec
                prose = "\n".join(ln for ln in b["text"].splitlines() if not ln.strip().startswith("|")).strip()
                if prose:
                    sec_texts.setdefault(sec, []).append(prose)
                if tbl_lns := [ln for ln in b["text"].splitlines() if ln.strip().startswith("|")]:
                    sec_texts.setdefault("table", []).append("\n".join(tbl_lns))
            else:
                sec_texts.setdefault("table", []).append(b["text"])
    sec_metrics = {s: extract_sec_metrics("\n".join(ts)) for s, ts in sec_texts.items()}
    cs_incons = compare_section_metrics(sec_metrics)

    scaffold = []
    for sec, kws in SECTION_KEYWORDS.items():
        matched = [b["block_id"] for m in materials for b in m.get("blocks", []) if any(kw in b["text"].lower() for kw in kws)]
        status, note = ("grounded_ready", f"{len(all_bib)} bibliography entries available.") if (sec == "references" and all_bib) else (("grounded_ready", f"Mapped {len(matched)} material block(s).") if matched else ("missing_input", "No explicit material blocks mapped; mark gap or omit without fabricating."))
        scaffold.append({"section": sec, "status": status, "mapped_blocks": matched[:10], "guidance": note})

    elem_checks = [
        ("sample_size", r"(?:\bn\s*=\s*\d+|\d+\s*(?:patients|cases|samples|subjects|例|名))"),
        ("statistical_test", r"(?:\bp\s*[<≤=>]\s*0\.\d+|95%\s*ci|t-test|anova|wilcoxon|chi-square|mann-whitney|logistic|cox)"),
        ("baseline_comparison", r"(?:\bbaseline\b|\bcontrol\b|\bcomparator\b|\bplacebo\b|\bstandard\s+care\b|\b对照|\b基线)"),
        ("ethics_approval", r"(?:\bethics\b|\birb\b|\binstitutional\s+review\b|\bdeclaration\s+of\s+helsinki|\b伦理)"),
        ("data_availability", r"(?:\bdata\s+availability\b|\bgithub\b|\bzenodo\b|\bfigshare\b|\brepository\b|\b数据可得)"),
    ]
    missing_elems = [{"element": e, "status": "present" if re.search(pat, mat_low, re.I) else "missing_in_source", "detail": "Detected in input materials." if re.search(pat, mat_low, re.I) else f"'{e}' not reported in supplied materials; do not fabricate."} for e, pat in elem_checks]
    missing_elems.append({"element": "bibliography", "status": "present" if all_bib else "missing_in_source", "detail": f"{len(all_bib)} bibliography entries indexed." if all_bib else "No structured bibliography entries supplied."})
    ev_cands = [{"element_id": f"EV-{i}", "source_document_id": m["material_id"], "locator": b["block_id"], "verbatim_excerpt": b["text"][:200]} for i, (m, b) in enumerate(((m, b) for m in materials for b in m.get("blocks", [])[:3]), 1)]
    return {
        "indexer_version": INDEXER_VERSION, "input_dir": str(input_dir), "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:500],
        "output_contract": case_data.get("output_contract", {}),
        "status": "partial" if (parse_warnings or conflicts or cs_incons) else "success",
        "observational_design_detected": bool(re.search(r"\b(?:observational|cross-sectional|retrospective|correlational?|cohort\s+study)\b|观察性|横断面|回顾性|队列研究|相关性", mat_low)),
        "materials": materials, "bib_entries": all_bib, "fact_registry": global_facts, "locked_spans": locked_spans,
        "sections_signaled_in_materials": [s for s, kws in SECTION_KEYWORDS.items() if any(kw in mat_low for kw in kws)],
        "imrad_scaffold": scaffold, "section_metrics_summary": sec_metrics,
        "missing_study_elements": missing_elems, "evidence_candidates": ev_cands,
        "conflicts_and_gaps": {"conflicts": conflicts, "cross_section_inconsistencies": cs_incons, "parse_warnings": parse_warnings},
        "stats": {"material_count": len(materials), "bib_entry_count": len(all_bib), "number_anchor_count": len(global_facts["numbers_and_units"]), "doi_count": len(global_facts["dois"]), "conflict_count": len(conflicts) + len(cs_incons), "cross_section_inconsistency_count": len(cs_incons)},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit and index research materials + IMRaD scaffold (V2.2)")
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--case-json", default="")
    ap.add_argument("--out", default="/app/work/material_index.json")
    ap.add_argument("--md-out", default="")
    args = ap.parse_args()
    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    res = index_case(in_dir, allow_recursive=allow_rec, explicit_case=args.case_json)
    out_p = resolve_app_path(args.out, Path("work/material_index.json"))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = resolve_app_path(args.md_out, Path("work/material_index.md"))
        md_p.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"# Material Index (`{res.get('case_id') or 'NO_CASE_ID'}`)", "", f"- Materials: {res['stats']['material_count']} | Bib: {res['stats']['bib_entry_count']} | Observational: {res['observational_design_detected']}", ""] + [f"- `{s['section']}`: **{s['status']}** — {s['guidance']}" for s in res["imrad_scaffold"]]
        md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], **res["stats"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
