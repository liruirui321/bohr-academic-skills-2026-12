#!/usr/bin/env python3
"""
Deterministic pre-flight inspector & sentence-level indexer for
Paper Logic & Argumentation Review (challenge-16d4414d).
Python 3.9+ stdlib-only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+.+|(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Background|Methods?|Materials and Methods|"
    r"Results?|Discussion|Conclusion|Conclusions|Limitations|References|Data Availability|"
    r"摘要|引言|背景|研究方法|材料与方法|结果|讨论|局限性|结论|参考文献).*)$",
    re.IGNORECASE,
)

SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])(?=[^\s])")
INTRO_PROMISE_RE = re.compile(
    r"\b(we\s+(?:also\s+|further\s+)?(?:aim|investigate|examine|test|evaluate|propose)|our\s+goal|hypothesi[sz]e|research\s+question|"
    r"H[1-9]\b|objective\s+is)\b|(本文(?:亦|还|拟|旨在|探讨|检验)|本研究(?:旨在|假设|试图|考察))",
    re.IGNORECASE,
)
CAUSAL_VERB_RE = re.compile(
    r"\b(causes?|caused|causing|drives?|drove|leads?\s+to|proves?|proved|demonstrates?\s+causality|"
    r"determines?|triggers?|induces?)\b|(导致了?|证明了?.*因果|引发了?|决定了?)",
    re.IGNORECASE,
)
OBSERVATIONAL_DESIGN_RE = re.compile(
    r"\b(cross-sectional|observational|correlational|retrospective|survey|association|associated\s+with)\b|"
    r"(横断面|观察性|相关性|回顾性|问卷调查)",
    re.IGNORECASE,
)
ATTRIBUTED_OR_CONTROL_RE = re.compile(
    r"\b(et\s+al\.|according\s+to|previous\s+stud(?:y|ies)\s+(?:argued|claimed|suggested)|assuming\s+that|"
    r"if\s+[^.]{1,40}\s+were|hypothetical|negative\s+control|vehicle\s+control|control\s+group)\b|"
    r"(前人(?:认为|提出)|既往研究(?:表明|认为)|假定|假设情形|阴性对照|对照组中)",
    re.IGNORECASE,
)
DIRECTION_RE = re.compile(
    r"\b(increas(?:ed|es|ing)|decreas(?:ed|es|ing)|higher|lower|elevated|reduced|improved|worsened|"
    r"no\s+significant\s+difference|non-significant|significant(?:ly)?)\b|"
    r"(升高|上升|增加|降低|下降|减少|改善|恶化|无显著差异|显著)",
    re.IGNORECASE,
)


def split_sentences(text: str) -> list[str]:
    parts = [s.strip() for s in SENT_SPLIT_RE.split(text.strip()) if s.strip()]
    return parts if parts else ([text.strip()] if text.strip() else [])


def extract_docx_text(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" in names:
            root = ET.fromstring(zf.read("word/document.xml"))
            body = root.find(f"{w_ns}body")
            para_idx = 0
            table_idx = 0
            if body is not None:
                for child in list(body):
                    if child.tag == f"{w_ns}p":
                        txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
                        if txt:
                            para_idx += 1
                            records.append({"page": None, "kind": "paragraph", "index": para_idx, "text": txt})
                    elif child.tag == f"{w_ns}tbl":
                        table_idx += 1
                        rows: list[str] = []
                        for tr in child.findall(f".//{w_ns}tr"):
                            cells = [
                                "".join(t.text or "" for t in tc.iter(f"{w_ns}t")).strip()
                                for tc in tr.findall(f".//{w_ns}tc")
                            ]
                            if any(cells):
                                rows.append(" | ".join(cells))
                        if rows:
                            records.append({"page": None, "kind": f"table_{table_idx}", "index": table_idx, "text": "\n".join(rows)})
        for extra_xml, kind in [("word/footnotes.xml", "footnote"), ("word/comments.xml", "comment")]:
            if extra_xml in names:
                eroot = ET.fromstring(zf.read(extra_xml))
                idx = 0
                for p in eroot.iter(f"{w_ns}p"):
                    txt = "".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip()
                    if txt:
                        idx += 1
                        records.append({"page": None, "kind": kind, "index": idx, "text": txt})
    return records


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str]:
    pdftotext_bin = shutil.which("pdftotext")
    pdfinfo_bin = shutil.which("pdfinfo")
    declared_pages = 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        if info.returncode == 0:
            m = re.search(r"Pages:\s+(\d+)", info.stdout)
            if m:
                declared_pages = int(m.group(1))
    if not pdftotext_bin:
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], "pdf_extractor_missing"
    proc = subprocess.run([pdftotext_bin, "-layout", str(path), "-"], capture_output=True, text=True, errors="replace", check=False)
    if proc.returncode != 0:
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], f"pdftotext_error:{proc.returncode}"

    raw_pages = proc.stdout.split("\f")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages = raw_pages[:-1]
    if declared_pages == 0:
        declared_pages = len(raw_pages)

    records: list[dict[str, Any]] = []
    scanned_pages: list[int] = []
    for pno, page_txt in enumerate(raw_pages, start=1):
        cleaned = re.sub(r"\s+", " ", page_txt).strip()
        if len(cleaned) < 30:
            scanned_pages.append(pno)
        blocks = [b.strip() for b in re.split(r"\n\s*\n", page_txt) if b.strip()]
        for b_idx, blk in enumerate(blocks, start=1):
            records.append({"page": pno, "kind": "paragraph", "index": b_idx, "text": blk})

    if declared_pages > 0 and len(scanned_pages) >= declared_pages:
        status = "scanned_or_empty"
    elif scanned_pages:
        status = "partial_scanned"
    else:
        status = "ok"
    return records, declared_pages, scanned_pages, status


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".csv":
        rows: list[dict[str, Any]] = []
        for idx, row in enumerate(csv.reader(raw.splitlines()), start=1):
            line = " | ".join(c.strip() for c in row)
            if line.strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate(blocks, start=1)]


def discover_materials(case_data: dict[str, Any], input_dir: Path) -> list[Path]:
    discovered: list[Path] = []
    seen: set[Path] = set()

    def add_candidate(p: Path) -> None:
        rp = p.resolve()
        if rp.exists() and rp.is_file() and rp not in seen:
            seen.add(rp)
            discovered.append(p)

    for key in ("materials", "files", "documents", "manuscript", "input_files"):
        val = case_data.get(key)
        if isinstance(val, str):
            add_candidate(input_dir / val)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    add_candidate(input_dir / item)
                elif isinstance(item, dict) and isinstance(item.get("path"), str):
                    add_candidate(input_dir / item["path"])

    skip_names = {"case.json", "task.md"}
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.name not in skip_names and not p.name.startswith("."):
            add_candidate(p)
    return discovered


def inspect_case(case_json_path: Path, task_md_path: Path | None, input_dir: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    base_dir = input_dir or case_json_path.parent
    if task_md_path is None and (base_dir / "task.md").exists():
        task_md_path = base_dir / "task.md"
    task_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path and task_md_path.exists() else ""

    materials = discover_materials(case_data, base_dir)
    files_meta: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    warnings: list[str] = []
    sections_seen: list[str] = []
    total_chars = 0

    for mpath in materials:
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf = mpath.suffix.lower()
        max_pages = None
        scanned_pages: list[int] = []
        ext_status = "ok"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status = extract_pdf_pages(mpath)
            if ext_status != "ok":
                warnings.append(f"{rel}: {ext_status} (scanned_pages={scanned_pages})")
        elif suf == ".docx":
            recs = extract_docx_text(mpath)
        elif suf in {".txt", ".md", ".tex", ".bib", ".csv", ".json", ".tsv", ".xml"}:
            recs = extract_plain_records(mpath)
        else:
            recs = []
            ext_status = f"unsupported_format:{suf}"
            warnings.append(f"{rel}: {ext_status}")

        current_section = "Document"
        for rec in recs:
            first_line = rec["text"].splitlines()[0].strip() if rec["text"] else ""
            if len(first_line) <= 120 and SECTION_RE.match(first_line):
                current_section = re.sub(r"^#{1,4}\s*", "", first_line).strip()
            if current_section not in sections_seen:
                sections_seen.append(current_section)
            sents = split_sentences(rec["text"])
            page_tag = f"P{rec['page']}" if rec["page"] is not None else "P-"
            for s_idx, sent in enumerate(sents, start=1):
                loc = f"{rel}#{page_tag}:Sec:{current_section}:{rec['kind']}{rec['index']}:Sent{s_idx}"
                total_chars += len(sent)
                chunks.append(
                    {
                        "locator": loc,
                        "file": rel,
                        "page": rec["page"],
                        "section": current_section,
                        "kind": rec["kind"],
                        "paragraph": rec["index"],
                        "sentence": s_idx,
                        "text": sent,
                    }
                )
        files_meta.append(
            {
                "file": rel,
                "suffix": suf,
                "bytes": mpath.stat().st_size,
                "max_pages": max_pages,
                "scanned_pages": scanned_pages,
                "extraction_status": ext_status,
                "sentence_count": sum(1 for c in chunks if c["file"] == rel),
            }
        )

    intro_promises: list[dict[str, str]] = []
    causal_cues: list[dict[str, str]] = []
    observational_cues: list[dict[str, str]] = []
    guard_cues: list[dict[str, str]] = []
    direction_by_section: dict[str, list[dict[str, str]]] = {}

    for ch in chunks:
        txt = ch["text"]
        sec_low = ch["section"].lower()
        if ("abstract" in sec_low or "intro" in sec_low or "摘要" in ch["section"] or "引言" in ch["section"]) and INTRO_PROMISE_RE.search(txt):
            intro_promises.append({"locator": ch["locator"], "text": txt})
        if CAUSAL_VERB_RE.search(txt):
            causal_cues.append({"locator": ch["locator"], "section": ch["section"], "text": txt})
        if OBSERVATIONAL_DESIGN_RE.search(txt):
            observational_cues.append({"locator": ch["locator"], "section": ch["section"], "text": txt})
        if ATTRIBUTED_OR_CONTROL_RE.search(txt):
            guard_cues.append({"locator": ch["locator"], "section": ch["section"], "text": txt})
        if DIRECTION_RE.search(txt):
            direction_by_section.setdefault(ch["section"], []).append({"locator": ch["locator"], "text": txt[:200]})

    inspection = {
        "case_id": case_data.get("case_id", ""),
        "task_excerpt": task_text[:1000],
        "output_contract": case_data.get("output_contract", {}),
        "review_facets": case_data.get("review_facets", []),
        "coverage_inventory": {
            "materials_count": len(files_meta),
            "total_sentences": len(chunks),
            "total_chars": total_chars,
            "sections_detected": sections_seen,
            "truncation_applied": False,
        },
        "files": files_meta,
        "extraction_warnings": warnings,
        "has_incomplete_extraction": bool(warnings) or len(files_meta) == 0,
        "intro_promises": intro_promises[:25],
        "causal_vs_design_cues": {
            "observational_design_sentences": observational_cues[:20],
            "causal_claim_sentences": causal_cues[:25],
        },
        "attribution_and_control_guards": guard_cues[:30],
        "direction_cues_by_section": direction_by_section,
    }
    source_index = {
        "case_id": case_data.get("case_id", ""),
        "files": files_meta,
        "chunks": chunks,
    }
    return inspection, source_index


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspector for paper logic & argumentation cases.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/inspection.json"))
    parser.add_argument("--index-out", type=Path, default=None)
    args = parser.parse_args()

    if not args.case_json.exists():
        print(f"ERROR: case.json not found: {args.case_json}", file=sys.stderr)
        return 1

    inspection, source_index = inspect_case(args.case_json, args.task_md, args.input_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
    idx_path = args.index_out or (args.out.parent / "source_index.json")
    idx_path.write_text(json.dumps(source_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[INSPECT_OK] case_id={inspection['case_id']} files={inspection['coverage_inventory']['materials_count']} sentences={inspection['coverage_inventory']['total_sentences']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
