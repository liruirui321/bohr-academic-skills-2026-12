#!/usr/bin/env python3
"""
Zero-dependency material indexer, fact/citation extractor, & IMRaD section scaffold
generator for challenge-308a6fdc (Writing 01, V2).

Auto-discovers /input, /app/input, ./input (never runs rglob('*') over Path.cwd()),
tolerates missing case.json cleanly, indexes .txt/.md/.json/.csv/.tsv/.bib/.tex/.docx/.pdf,
and maps material blocks into an IMRaD section scaffold.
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

INDEXER_VERSION = "2.0.0"
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}

NUM_UNIT_RE = re.compile(
    r"(?:(?:HR|OR|RR|SD|SEM|IQR|CI|n|N|r|R2|R²|P|p|t|F|U)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?(?:\s*[-–~]\s*\d+(?:\.\d+)?)?|"
    r"[+-]?\d+(?:\.\d+)?\s*(?:%|‰|例|名|人|组|个|项|岁|天|周|月|年|mg|g|kg|µg|ug|mL|L|mm|cm|m|nm|µm|um|dB|Hz|°C|K|h|min|s|ms|M|mM|µM|mol|kcal|kJ|V|mV|W|patients|cases|samples|runs|replicates|centers|months|years|hours))",
    re.IGNORECASE,
)
STANDALONE_STAT_NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)(?![A-Za-z0-9_.])")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CITE_NUMERIC_RE = re.compile(r"\[\s*(\d+(?:\s*[-–,，]\s*\d+)*)\s*\]")
CITE_AY_RE = re.compile(
    r"\(([A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-']+)?,\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-']+)?,\s*\d{4}[a-z]?)*)\)"
)
CITE_TEX_RE = re.compile(r"\\cite[a-z]*\{([^}]+)\}")
FIG_TABLE_RE = re.compile(r"(?:(?:Fig(?:ure)?|Table|Tab\.|Scheme|图|表)\s*\.?\s*S?\d+[A-Za-z]?)", re.IGNORECASE)
LOCKED_CUE_RE = re.compile(r"(?:【\s*锁定\s*】|\[LOCKED\]|\[READ-ONLY\]|只读段|锁定段|不得修改)", re.IGNORECASE)

SECTION_KEYWORDS = {
    "abstract": ("abstract", "摘要"),
    "introduction": ("introduction", "background", "引言", "背景"),
    "methods": ("methods", "materials and methods", "methodology", "cohort", "实验方法", "方法", "材料与方法"),
    "results": ("results", "finding", "rate", "结果"),
    "discussion": ("discussion", "limitation", "讨论", "局限"),
    "conclusion": ("conclusion", "conclusions", "结论"),
    "references": ("references", "bibliography", "参考文献"),
    "declarations": ("data availability", "ethics", "competing interests", "funding", "数据可得性", "伦理", "利益冲突", "基金"),
}


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('*') over Path.cwd()."""
    if explicit and Path(explicit).exists() and Path(explicit).is_dir():
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if c.exists() and c.is_dir():
            return c, True
    return Path.cwd(), False


def load_case_data(input_dir: Path) -> tuple[dict[str, Any], str]:
    for name in ("case.json", "input.json"):
        p = input_dir / name
        if p.exists() and p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(d, dict):
                    return d, p.relative_to(input_dir).as_posix()
            except json.JSONDecodeError:
                pass
    return {}, ""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_docx_text(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            for p in root.findall(f".//{w_ns}p"):
                txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
                if txt:
                    parts.append(txt)
            for tbl in root.findall(f".//{w_ns}tbl"):
                for tr in tbl.findall(f".//{w_ns}tr"):
                    cells = [
                        "".join((t.text or "") for t in tc.findall(f".//{w_ns}t")).strip()
                        for tc in tr.findall(f".//{w_ns}tc")
                    ]
                    if any(cells):
                        parts.append(" | ".join(cells))
    return "\n\n".join(parts)


def read_pdf_text(path: Path) -> tuple[str, list[str]]:
    notes: list[str] = []
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout, notes
        notes.append(f"pdftotext failed or empty for {path.name}")

    raw = path.read_bytes()
    chunks: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        stream_data = m.group(1)
        data = stream_data
        try:
            data = zlib.decompress(stream_data)
        except zlib.error:
            pass
        text_hits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", data)
        if text_hits:
            decoded = " ".join(
                h.decode("latin-1", errors="replace").replace(r"\(", "(").replace(r"\)", ")")
                for h in text_hits
            )
            chunks.append(decoded)
    if not chunks:
        notes.append(f"PDF {path.name} yielded no extractable text (may require OCR)")
    return "\n".join(chunks), notes


def parse_bib_entries(text: str, material_id: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,([\s\S]*?)\n\}", text):
        etype, key, body = m.group(1).lower(), m.group(2).strip(), m.group(3)
        fields: dict[str, str] = {}
        for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", body):
            val = fm.group(2) if fm.group(2) is not None else (fm.group(3) if fm.group(3) is not None else fm.group(4))
            fields[fm.group(1).lower()] = re.sub(r"\s+", " ", val or "").strip()
        entries.append(
            {
                "key": key,
                "entry_type": etype,
                "author": fields.get("author", ""),
                "year": fields.get("year", ""),
                "title": fields.get("title", ""),
                "journal": fields.get("journal", fields.get("booktitle", "")),
                "doi": fields.get("doi", ""),
                "material_id": material_id,
            }
        )
    return entries


def read_material_file(path: Path) -> tuple[str, list[str]]:
    suf = path.suffix.lower()
    if suf == ".docx":
        return read_docx_text(path), []
    if suf == ".pdf":
        return read_pdf_text(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    if suf in (".csv", ".tsv"):
        delim = "\t" if suf == ".tsv" else ","
        reader = csv.reader(io.StringIO(raw), delimiter=delim)
        rows = list(reader)
        lines = [" | ".join(r) for r in rows if any(c.strip() for c in r)]
        return "\n".join(lines), []
    if suf == ".json":
        try:
            obj = json.loads(raw)
            return json.dumps(obj, ensure_ascii=False, indent=2), []
        except json.JSONDecodeError:
            return raw, [f"Malformed JSON in {path.name}"]
    return raw, []


def discover_input_files(input_dir: Path, case_data: dict[str, Any], case_file: str, allow_recursive: bool) -> list[Path]:
    seen: set[Path] = set()
    files: list[Path] = []

    def add_path(p: Path) -> None:
        rp = p.resolve()
        if rp.exists() and rp.is_file() and rp not in seen:
            if rp.name in (case_file, "case.json", "input.json", "task.md"):
                return
            if any(part in SKIP_DIRS for part in rp.parts):
                return
            seen.add(rp)
            files.append(rp)

    for key in ("materials", "files", "inputs", "references", "attachments"):
        val = case_data.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    add_path(input_dir / item)
                elif isinstance(item, dict):
                    for pk in ("path", "file", "file_path"):
                        if isinstance(item.get(pk), str):
                            add_path(input_dir / item[pk])

    if input_dir.exists():
        it = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for p in it:
            if p.is_file() and p.name not in (case_file, "case.json", "input.json", "task.md"):
                add_path(p)
    return files


def extract_facts_from_text(text: str) -> dict[str, Any]:
    nums_units: list[str] = []
    seen_nu: set[str] = set()
    for m in NUM_UNIT_RE.finditer(text):
        tok = re.sub(r"\s+", " ", m.group(0).strip())
        if tok not in seen_nu:
            seen_nu.add(tok)
            nums_units.append(tok)

    raw_numbers = sorted(set(STANDALONE_STAT_NUM_RE.findall(text)))
    dois = sorted(set(DOI_RE.findall(text)))
    fig_labels = sorted(set(re.sub(r"\s+", " ", m.group(0).strip()) for m in FIG_TABLE_RE.finditer(text)))

    cites: list[str] = []
    for m in CITE_NUMERIC_RE.finditer(text):
        cites.append(f"[{m.group(1).strip()}]")
    for m in CITE_AY_RE.finditer(text):
        cites.append(f"({m.group(1).strip()})")
    for m in CITE_TEX_RE.finditer(text):
        for k in m.group(1).split(","):
            if k.strip():
                cites.append(k.strip())
    cites = list(dict.fromkeys(cites))

    sample_sizes: list[str] = []
    for m in re.finditer(r"(?:n|N)\s*=\s*(\d+)|(\d+)\s*(?:例|名|patients|cases|samples|subjects)", text):
        val = m.group(1) or m.group(2)
        if val:
            sample_sizes.append(val)

    return {
        "numbers_and_units": nums_units,
        "raw_numbers": raw_numbers,
        "sample_sizes": sorted(set(sample_sizes)),
        "dois": dois,
        "figure_table_labels": fig_labels,
        "inline_citations": cites,
    }


def build_imrad_scaffold(materials: list[dict[str, Any]], bib_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scaffold: list[dict[str, Any]] = []
    for sec, kws in SECTION_KEYWORDS.items():
        matched_blocks: list[str] = []
        for m in materials:
            for b in m.get("blocks", []):
                low = b["text"].lower()
                if any(kw in low for kw in kws):
                    matched_blocks.append(b["block_id"])
        if sec == "references" and bib_entries:
            status = "grounded_ready"
            note = f"{len(bib_entries)} bibliography entries available."
        elif matched_blocks:
            status = "grounded_ready"
            note = f"Mapped {len(matched_blocks)} material block(s)."
        else:
            status = "missing_input"
            note = "No explicit material blocks mapped; mark gap or omit without fabricating."
        scaffold.append(
            {
                "section": sec,
                "status": status,
                "mapped_blocks": matched_blocks[:10],
                "guidance": note,
            }
        )
    return scaffold


def index_case(input_dir: Path, allow_recursive: bool = True) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_md_path = input_dir / "task.md"
    task_md = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path.exists() else ""
    files = discover_input_files(input_dir, case_data, case_file, allow_recursive)

    materials: list[dict[str, Any]] = []
    all_bib_entries: list[dict[str, Any]] = []
    all_text_chunks: list[str] = []
    parse_warnings: list[str] = []
    locked_spans: list[str] = []
    sample_sizes_by_file: dict[str, set[str]] = {}

    case_embedded_parts: list[str] = []
    for k in ("task_instruction", "task", "draft", "manuscript", "prompt", "context"):
        v = case_data.get(k)
        if isinstance(v, str) and v.strip():
            case_embedded_parts.append(v.strip())
    if isinstance(case_data.get("source"), dict):
        case_embedded_parts.append(json.dumps(case_data["source"], ensure_ascii=False))
    if case_embedded_parts:
        all_text_chunks.append("\n".join(case_embedded_parts))

    for p in files:
        try:
            rel = p.relative_to(input_dir.resolve()).as_posix()
        except ValueError:
            rel = p.name
        txt, notes = read_material_file(p)
        parse_warnings.extend(notes)
        all_text_chunks.append(txt)

        if p.suffix.lower() == ".bib":
            all_bib_entries.extend(parse_bib_entries(txt, rel))

        blocks_raw = [b.strip() for b in re.split(r"\n\s*\n+", txt.strip()) if b.strip()]
        if len(blocks_raw) <= 1 and "\n" in txt.strip():
            blocks_raw = [b.strip() for b in txt.splitlines() if b.strip()]

        blocks: list[dict[str, Any]] = []
        for idx, btxt in enumerate(blocks_raw, start=1):
            is_locked = bool(LOCKED_CUE_RE.search(btxt))
            if is_locked:
                locked_spans.append(btxt)
            blocks.append({"block_id": f"{rel}#B{idx:02d}", "locked": is_locked, "text": btxt})

        file_facts = extract_facts_from_text(txt)
        if file_facts["sample_sizes"]:
            sample_sizes_by_file[rel] = set(file_facts["sample_sizes"])

        if p.suffix.lower() == ".json":
            try:
                jobj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(jobj, list):
                    for item in jobj:
                        if isinstance(item, dict) and any(k in item for k in ("doi", "title", "author", "year")):
                            all_bib_entries.append({
                                "key": str(item.get("id") or item.get("key") or item.get("citation_key") or ""),
                                "author": str(item.get("author") or item.get("authors") or ""),
                                "year": str(item.get("year") or ""),
                                "title": str(item.get("title") or ""),
                                "journal": str(item.get("journal") or item.get("venue") or ""),
                                "doi": str(item.get("doi") or ""),
                                "material_id": rel,
                            })
            except Exception:
                pass

        materials.append(
            {
                "material_id": rel,
                "sha256": sha256_file(p),
                "bytes": p.stat().st_size,
                "block_count": len(blocks),
                "blocks": blocks,
                "facts": file_facts,
            }
        )

    corpus_text = "\n\n".join(all_text_chunks + [task_md])
    global_facts = extract_facts_from_text(corpus_text)

    conflicts: list[dict[str, Any]] = []
    if len(sample_sizes_by_file) >= 2:
        union_sizes = set().union(*sample_sizes_by_file.values())
        if len(union_sizes) > 1:
            single_size_files = {f: next(iter(s)) for f, s in sample_sizes_by_file.items() if len(s) == 1}
            if len(set(single_size_files.values())) > 1:
                conflicts.append(
                    {
                        "type": "sample_size_mismatch",
                        "details": single_size_files,
                        "action": "Report discrepancy in uncertainties and request author confirmation.",
                    }
                )

    corpus_lower = corpus_text.lower()
    observational_design = any(
        kw in corpus_lower
        for kw in ("observational", "cross-sectional", "retrospective", "cohort", "correlation", "观察性", "横断面", "回顾性", "队列", "相关性")
    )
    present_sections = [sec for sec, kws in SECTION_KEYWORDS.items() if any(kw in corpus_lower for kw in kws)]
    imrad_scaffold = build_imrad_scaffold(materials, all_bib_entries)

    return {
        "indexer_version": INDEXER_VERSION,
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:500],
        "output_contract": case_data.get("output_contract", {}),
        "status": "success" if not parse_warnings else "partial",
        "observational_design_detected": observational_design,
        "materials": materials,
        "bib_entries": all_bib_entries,
        "fact_registry": global_facts,
        "locked_spans": locked_spans,
        "sections_signaled_in_materials": present_sections,
        "imrad_scaffold": imrad_scaffold,
        "conflicts_and_gaps": {
            "conflicts": conflicts,
            "parse_warnings": parse_warnings,
        },
        "stats": {
            "material_count": len(materials),
            "bib_entry_count": len(all_bib_entries),
            "number_anchor_count": len(global_facts["numbers_and_units"]),
            "doi_count": len(global_facts["dois"]),
            "conflict_count": len(conflicts),
        },
    }


def to_markdown(idx: dict[str, Any]) -> str:
    lines = [
        f"# Material Index & IMRaD Scaffold (`{idx.get('case_id') or 'NO_CASE_ID'}`)",
        "",
        f"- Materials indexed: {idx.get('stats', {}).get('material_count', 0)} | Bib entries: {idx.get('stats', {}).get('bib_entry_count', 0)}",
        f"- Number/unit anchors: {idx.get('stats', {}).get('number_anchor_count', 0)} | Observational design: {idx.get('observational_design_detected')}",
        "",
        "## IMRaD Scaffold",
    ]
    for s in idx.get("imrad_scaffold", []):
        lines.append(f"- `{s['section']}`: **{s['status']}** — {s['guidance']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and index research materials + IMRaD scaffold (V2)")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out", default="/app/work/material_index.json")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    res = index_case(in_dir, allow_recursive=allow_rec)
    out_p = Path(args.out)
    if args.out == "/app/work/material_index.json" and not Path("/app").exists():
        out_p = Path.cwd() / "work" / "material_index.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(to_markdown(res), encoding="utf-8")

    print(json.dumps({"case_id": res["case_id"], **res.get("stats", {})}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
