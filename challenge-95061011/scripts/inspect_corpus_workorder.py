#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-document corpus & workorder indexer
for challenge-95061011 (Multi-Document Comparison & Synthesis).
Reads comparison-workorder.json + case.json + all supplied corpus documents,
preserving/assigning exact (source_document_id, paragraph_id) provenance and
surfacing candidate comparability clues across task, metric, units, material,
pollutant, and budget.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

UNITS_RE = re.compile(r"(?:\b(?:mg/g|mg·g⁻¹|mmol/g|mg/L|ppm|ppb|min⁻¹|min\^-1|h⁻¹|h\^-1|mV|kJ/mol|°C|nm|μm|ms|s)\b|%)")
COMPARABILITY_CUES = {
    "task": re.compile(r"\b(?:adsorption|photocataly\w+|degradation|catalysis|classification|regression|retrieval|extraction|synthesis|reduction|oxidation)\b", re.I),
    "metric": re.compile(r"\b(?:removal efficiency|degradation rate|rate constant|k_app|k1|capacity|q_e|yield|accuracy|f1|rmse|mae|auc|bleu|rouge)\b", re.I),
    "units": UNITS_RE,
    "budget": re.compile(r"\b(?:\d+(?:\.\d+)?\s*(?:min|h|hr|hours?|days?|g/L|mg/L|mM|rpm|W|mW/cm2|tokens?|requests?|steps?|epochs?))\b", re.I),
}


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def run_cmd(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(raw_bytes):
        ch = raw_bytes[i]
        if ch == 0x5C and i + 1 < len(raw_bytes):
            nxt = raw_bytes[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def extract_pdf_paragraphs(pdf_path: Path) -> list[dict[str, Any]]:
    pdftotext_bin = shutil.which("pdftotext")
    text_pages: list[tuple[int, str]] = []
    if pdftotext_bin:
        rc, out, _ = run_cmd([pdftotext_bin, "-layout", str(pdf_path), "-"])
        if rc == 0 and out.strip():
            chunks = out.split("\f")
            for idx, ch in enumerate(chunks, start=1):
                if idx == len(chunks) and not ch.strip():
                    continue
                text_pages.append((idx, ch))

    if not text_pages:
        raw = pdf_path.read_bytes()
        for idx, m in enumerate(re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL), start=1):
            chunk = m.group(1)
            try:
                chunk = zlib.decompress(chunk)
            except zlib.error:
                pass
            parts = [_decode_pdf_literal(t.group(1)) for t in re.finditer(rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|')", chunk, re.DOTALL)]
            if parts:
                text_pages.append((idx, "\n".join(parts)))

    paras: list[dict[str, Any]] = []
    pidx = 0
    for pg_num, pg_txt in text_pages:
        for chunk in re.split(r"\n\s*\n", pg_txt):
            cleaned = norm_ws(chunk)
            if cleaned:
                pidx += 1
                paras.append({"paragraph_id": f"P{pidx:03d}", "page": pg_num, "text": cleaned})
    return paras


def extract_document_paragraphs(path: Path) -> list[dict[str, Any]]:
    sfx = path.suffix.lower()
    if sfx == ".pdf":
        return extract_pdf_paragraphs(path)
    if sfx == ".docx":
        paras: list[dict[str, Any]] = []
        with zipfile.ZipFile(path) as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for p in root.iter():
                    if p.tag.endswith("}p"):
                        t = norm_ws("".join(el.text or "" for el in p.iter() if el.tag.endswith("}t")))
                        if t:
                            paras.append({"paragraph_id": f"P{len(paras)+1:03d}", "page": 1, "text": t})
        return paras
    if sfx == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("paragraphs"), list):
            out = []
            for idx, item in enumerate(data["paragraphs"], start=1):
                if isinstance(item, dict):
                    pid = str(item.get("paragraph_id") or f"P{idx:03d}")
                    txt = norm_ws(str(item.get("text") or item.get("content") or ""))
                    if txt:
                        out.append({"paragraph_id": pid, "page": int(item.get("page", 1)), "text": txt})
                elif isinstance(item, str) and norm_ws(item):
                    out.append({"paragraph_id": f"P{idx:03d}", "page": 1, "text": norm_ws(item)})
            return out
        return [{"paragraph_id": "P001", "page": 1, "text": norm_ws(json.dumps(data, ensure_ascii=False))}]
    if sfx in (".csv", ".tsv"):
        delim = "\t" if sfx == ".tsv" else ","
        out = []
        with path.open(encoding="utf-8", newline="") as fh:
            for idx, row in enumerate(csv.reader(fh, delimiter=delim), start=1):
                line = norm_ws(" | ".join(row))
                if line:
                    out.append({"paragraph_id": f"P{idx:03d}", "page": 1, "text": line})
        return out

    raw = path.read_text(encoding="utf-8", errors="replace")
    out = []
    for idx, chunk in enumerate(re.split(r"\n\s*\n", raw), start=1):
        txt = norm_ws(chunk)
        if txt:
            # Respect explicit [P001] prefixes if already present in synthetic text
            m = re.match(r"^\[?(P\d{2,4})\]?[:\s]+(.+)$", txt)
            if m:
                out.append({"paragraph_id": m.group(1), "page": 1, "text": norm_ws(m.group(2))})
            else:
                out.append({"paragraph_id": f"P{len(out)+1:03d}", "page": 1, "text": txt})
    return out


def extract_cues(paragraphs: list[dict[str, Any]]) -> dict[str, list[str]]:
    full = " ".join(p["text"] for p in paragraphs)
    cues: dict[str, list[str]] = {}
    for axis, pat in COMPARABILITY_CUES.items():
        vals = sorted({norm_ws(m.group(0)) for m in pat.finditer(full)})
        cues[axis] = vals[:15]
    return cues


def main() -> int:
    parser = argparse.ArgumentParser(description="Index comparison-workorder.json and corpus documents.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--workorder-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/corpus_index.json"))
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    input_dir = args.case_json.parent if args.case_json else args.input_dir
    case_path = args.case_json or (input_dir / "case.json")
    workorder_path = args.workorder_json or (input_dir / "comparison-workorder.json")

    case_data: dict[str, Any] = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    workorder: dict[str, Any] = json.loads(workorder_path.read_text(encoding="utf-8")) if workorder_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    skip_names = {"case.json", "task.md", "comparison-workorder.json"}
    corpus_files = sorted(
        p for p in input_dir.rglob("*")
        if p.is_file()
        and p.name not in skip_names
        and p.suffix.lower() in {".txt", ".md", ".json", ".pdf", ".docx", ".csv", ".tsv"}
    )

    documents: list[dict[str, Any]] = []
    seen_hashes: dict[str, str] = {}
    duplicates: list[dict[str, str]] = []

    # Include inline documents if workorder embeds corpus records directly
    for inline in workorder.get("documents", []) if isinstance(workorder.get("documents"), list) else []:
        if isinstance(inline, dict) and inline.get("source_document_id") and inline.get("paragraphs"):
            did = str(inline["source_document_id"])
            paras = [
                {
                    "paragraph_id": str(p.get("paragraph_id") or f"P{i+1:03d}"),
                    "page": int(p.get("page", 1)),
                    "text": norm_ws(str(p.get("text") or p.get("content") or "")),
                }
                for i, p in enumerate(inline["paragraphs"])
                if isinstance(p, dict) and norm_ws(str(p.get("text") or p.get("content") or ""))
            ]
            digest = hashlib.sha256(" ".join(p["text"] for p in paras).encode("utf-8")).hexdigest()
            documents.append(
                {
                    "source_document_id": did,
                    "path": f"inline:{did}",
                    "paragraph_count": len(paras),
                    "paragraphs": paras,
                    "comparability_cues": extract_cues(paras),
                    "sha256": digest,
                }
            )
            seen_hashes[digest] = did

    existing_ids = {d["source_document_id"] for d in documents}
    for fpath in corpus_files:
        rel_id = fpath.relative_to(input_dir).as_posix()
        # Use filename if unique, else relative path
        did = fpath.name if sum(1 for p in corpus_files if p.name == fpath.name) == 1 else rel_id
        if did in existing_ids:
            continue
        paras = extract_document_paragraphs(fpath)
        digest = hashlib.sha256(" ".join(p["text"] for p in paras).encode("utf-8")).hexdigest()
        if digest in seen_hashes:
            duplicates.append({"duplicate": did, "matches": seen_hashes[digest]})
        else:
            seen_hashes[digest] = did
        documents.append(
            {
                "source_document_id": did,
                "path": str(fpath),
                "paragraph_count": len(paras),
                "paragraphs": paras,
                "comparability_cues": extract_cues(paras),
                "sha256": digest,
            }
        )

    index_payload = {
        "case_id": case_data.get("case_id") or workorder.get("case_id") or "UNKNOWN_CASE",
        "output_contract": case_data.get("output_contract") or workorder.get("output_contract") or {},
        "workorder_present": workorder_path.exists(),
        "workorder": workorder,
        "mandatory_comparability_axes": ["task", "metric", "units", "material", "pollutant", "budget"],
        "document_count": len(documents),
        "duplicate_documents": duplicates,
        "documents": documents,
        "task_excerpt": task_md[:1500],
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(index_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.md_out:
        md = [
            f"# Corpus Index `{index_payload['case_id']}` ({len(documents)} documents)",
            f"- Mandatory comparability axes: {index_payload['mandatory_comparability_axes']}",
            "",
        ]
        for d in documents:
            md.append(f"## `{d['source_document_id']}` ({d['paragraph_count']} paragraphs)")
            for p in d["paragraphs"]:
                md.append(f"- **[{d['source_document_id']} | {p['paragraph_id']} | p.{p['page']}]** {p['text']}")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(md) + "\n", encoding="utf-8")

    print(json.dumps({"case_id": index_payload["case_id"], "documents": len(documents), "duplicates": len(duplicates)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
