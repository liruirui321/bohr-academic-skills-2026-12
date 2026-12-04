#!/usr/bin/env python3
"""
Zero-dependency literature corpus & evidence extractor for challenge-b810ef56 (Writing 05).
Extracts block-level text, study-design classification, sample sizes, DOIs, abstract-only /
preprint / retraction alerts, and numeric/citation anchors from /input.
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

EXTRACTOR_VERSION = "1.0.0"

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
SAMPLE_RE = re.compile(r"(?:\b[nN]\s*=\s*(\d+)|\b(\d+)\s*(?:patients|cases|participants|subjects|mice|samples|例|名))")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)(?![A-Za-z0-9_.])")

DESIGN_RULES = [
    ("systematic_review", ("systematic review", "meta-analysis", "系统综述", "荟萃分析", "meta 分析")),
    ("guideline", ("clinical guideline", "practice guideline", "consensus statement", "临床指南", "专家共识")),
    ("primary_rct", ("randomized controlled trial", "double-blind", "placebo-controlled", "随机对照试验", "双盲")),
    ("observational_cohort", ("observational", "retrospective", "cross-sectional", "cohort study", "观察性", "回顾性", "横断面", "队列研究")),
    ("in_vitro_preclinical", ("in vitro", "cell line", "xenograft", "mouse model", "体外实验", "细胞系", "小鼠模型")),
    ("preprint", ("preprint", "biorxiv", "medrxiv", "arxiv", "尚未同行评审", "预印本")),
]

RETRACTION_RE = re.compile(r"(?:retracted|retraction notice|erratum|expression of concern|撤稿|勘误)", re.IGNORECASE)
ABSTRACT_ONLY_RE = re.compile(r"(?:abstract only|only abstract available|full text unavailable|仅有摘要|全文不可得)", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_docx(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    out: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            for p in root.findall(f".//{w_ns}p"):
                txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
                if txt:
                    out.append(txt)
    return "\n\n".join(out)


def read_pdf_pages(path: Path) -> list[tuple[int, str]]:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            pages = proc.stdout.split("\f")
            return [(i + 1, p.strip()) for i, p in enumerate(pages) if p.strip()]
    raw = path.read_bytes()
    texts: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
        hits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", data)
        if hits:
            texts.append(" ".join(h.decode("latin-1", errors="replace") for h in hits))
    return [(1, "\n".join(texts))] if texts else []


def infer_study_design(text: str) -> str:
    tl = text.lower()
    for label, kws in DESIGN_RULES:
        if any(k in tl for k in kws):
            return label
    return "unknown"


def read_source_blocks(path: Path, rel_id: str) -> tuple[list[dict[str, Any]], str]:
    suf = path.suffix.lower()
    blocks: list[dict[str, Any]] = []
    full_parts: list[str] = []
    if suf == ".pdf":
        pages = read_pdf_pages(path)
        for pg, ptxt in pages:
            paras = [p.strip() for p in re.split(r"\n\s*\n+", ptxt) if p.strip()]
            for i, p in enumerate(paras, start=1):
                blocks.append({"block_id": f"{rel_id}#p{pg}_b{i:02d}", "page": pg, "text": p})
                full_parts.append(p)
        return blocks, "\n\n".join(full_parts)
    if suf == ".docx":
        raw = read_docx(path)
    elif suf in (".csv", ".tsv"):
        delim = "\t" if suf == ".tsv" else ","
        raw_txt = path.read_text(encoding="utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(raw_txt), delimiter=delim))
        raw = "\n".join(" | ".join(r) for r in rows if any(c.strip() for c in r))
    else:
        raw = path.read_text(encoding="utf-8", errors="replace")

    paras = [p.strip() for p in re.split(r"\n\s*\n+", raw.strip()) if p.strip()]
    if len(paras) <= 1 and "\n" in raw.strip():
        paras = [p.strip() for p in raw.splitlines() if p.strip()]
    for i, p in enumerate(paras, start=1):
        blocks.append({"block_id": f"{rel_id}#P{i:02d}", "page": None, "text": p})
    return blocks, raw


def extract_corpus(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    if not case_path.exists():
        return {"status": "failed", "error": f"Missing case.json at {case_path}"}
    case_data = json.loads(case_path.read_text(encoding="utf-8"))
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    sources: list[dict[str, Any]] = []
    alerts: list[str] = []
    all_dois: set[str] = set()
    all_nums: set[str] = set()

    files = [p for p in sorted(input_dir.rglob("*")) if p.is_file() and p.name not in ("case.json", "task.md")]
    for p in files:
        rel = p.relative_to(input_dir).as_posix()
        blocks, full_text = read_source_blocks(p, rel)
        dois = sorted(set(DOI_RE.findall(full_text)))
        all_dois.update(dois)
        all_nums.update(NUM_RE.findall(full_text))
        samples = sorted({m.group(1) or m.group(2) for m in SAMPLE_RE.finditer(full_text) if (m.group(1) or m.group(2))})
        design = infer_study_design(full_text)
        is_abstract_only = bool(ABSTRACT_ONLY_RE.search(full_text)) or (
            len(full_text.strip()) < 1600 and "abstract" in full_text.lower() and "methods" not in full_text.lower() and "results" not in full_text.lower()
        )
        has_retraction = bool(RETRACTION_RE.search(full_text))

        if is_abstract_only:
            alerts.append(f"abstract_only: {rel}")
        if has_retraction:
            alerts.append(f"retraction_or_erratum_cue: {rel}")
        if design == "preprint":
            alerts.append(f"preprint_unreviewed: {rel}")
        if not blocks:
            alerts.append(f"unreadable_or_empty: {rel}")

        sources.append(
            {
                "source_id": rel,
                "sha256": sha256_file(p),
                "bytes": p.stat().st_size,
                "study_design": design,
                "abstract_only": is_abstract_only,
                "retraction_or_erratum_cue": has_retraction,
                "sample_sizes": samples,
                "dois": dois,
                "block_count": len(blocks),
                "blocks": blocks,
                "full_text": full_text,
            }
        )

    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": case_data.get("case_id", ""),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:500],
        "output_contract": case_data.get("output_contract", {}),
        "status": "success" if sources else "partial",
        "sources": sources,
        "corpus_alerts": alerts,
        "global_dois": sorted(all_dois),
        "global_numbers": sorted(all_nums),
        "stats": {
            "source_count": len(sources),
            "alert_count": len(alerts),
            "doi_count": len(all_dois),
        },
    }


def to_markdown(c: dict[str, Any]) -> str:
    lines = [f"# Evidence Corpus (`{c.get('case_id')}`)", "", f"- Sources: {c.get('stats', {}).get('source_count', 0)}"]
    if c.get("corpus_alerts"):
        lines.append("- **Alerts**: " + "; ".join(c["corpus_alerts"]))
    lines.append("")
    for s in c.get("sources", []):
        lines.append(f"## `{s['source_id']}` (design={s['study_design']}, abstract_only={s['abstract_only']})")
        for b in s.get("blocks", [])[:8]:
            lines.append(f"- `{b['block_id']}`: {b['text'][:200]}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract literature evidence corpus for challenge-b810ef56")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out")
    args = parser.parse_args()

    res = extract_corpus(Path(args.input_dir))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(to_markdown(res), encoding="utf-8")
    print(f"[OK] Extracted evidence corpus {res.get('stats', {})} -> {out_p}")
    return 0 if res.get("status") != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
