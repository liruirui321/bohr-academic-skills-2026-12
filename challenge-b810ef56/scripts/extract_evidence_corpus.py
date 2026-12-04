#!/usr/bin/env python3
"""
Fast 1-call source fact/excerpt/DOI/study-design indexer & epistemic hedge recommender
for challenge-b810ef56 (Evidence-Driven Academic Writing, Writing 05).

Zero third-party Python dependencies (Python 3.9+ stdlib).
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

EXTRACTOR_VERSION = "2.0.0"

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
SAMPLE_RE = re.compile(r"(?:\b[nN]\s*=\s*(\d+)|\b(\d+)\s*(?:patients|cases|participants|subjects|mice|samples|例|名))")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)(?![A-Za-z0-9_.])")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}

DESIGN_RULES = [
    ("systematic_review", ("systematic review", "meta-analysis", "系统综述", "荟萃分析", "meta 分析"), "High"),
    ("guideline", ("clinical guideline", "practice guideline", "consensus statement", "临床指南", "专家共识"), "High"),
    ("primary_rct", ("randomized controlled trial", "double-blind", "placebo-controlled", "随机对照试验", "双盲"), "Moderate"),
    ("observational_cohort", ("observational", "retrospective", "cross-sectional", "cohort study", "观察性", "回顾性", "横断面", "队列研究"), "Low"),
    ("in_vitro_preclinical", ("in vitro", "cell line", "xenograft", "mouse model", "体外实验", "细胞系", "小鼠模型"), "Very Low"),
    ("preprint", ("preprint", "biorxiv", "medrxiv", "arxiv", "尚未同行评审", "预印本"), "Low"),
]

HEDGE_GUIDE = {
    "High": {"allowed": ["demonstrates", "consistent evidence indicates", "多项研究一致表明"], "forbidden": []},
    "Moderate": {"allowed": ["trial evidence indicates", "observed in RCT (n=...)", "试验提示"], "forbidden": ["universally established", "学界公认"]},
    "Low": {"allowed": ["observational evidence suggests", "associated with", "观察性队列提示", "相关性"], "forbidden": ["definitively proves causation", "必然导致", "直接证明了因果", "已被充分证实"]},
    "Very Low": {"allowed": ["preliminary preclinical data suggest", "hypothesis-generating", "初步体外/动物实验提示"], "forbidden": ["definitively proves", "clinically established", "临床公认", "必然导致"]},
}

RETRACTION_RE = re.compile(r"(?:retracted|retraction notice|erratum|expression of concern|撤稿|勘误)", re.IGNORECASE)
ABSTRACT_ONLY_RE = re.compile(r"(?:abstract only|only abstract available|full text unavailable|仅有摘要|全文不可得)", re.IGNORECASE)


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('.') over an arbitrary cwd."""
    if explicit:
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if c.exists() and c.is_dir():
            return c, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    if input_dir and input_dir.exists():
        found = sorted(input_dir.rglob("case.json"))
        if found:
            return found[0]
    return None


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
        proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, check=False, timeout=30)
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


def infer_study_design(text: str) -> tuple[str, str]:
    tl = text.lower()
    for label, kws, default_grade in DESIGN_RULES:
        if any(k in tl for k in kws):
            return label, default_grade
    return "unknown", "Low"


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


def build_source_record(rel_id: str, blocks: list[dict[str, Any]], full_text: str, sha: str, nbytes: int) -> tuple[dict[str, Any], list[str]]:
    dois = sorted(set(DOI_RE.findall(full_text)))
    samples = sorted({m.group(1) or m.group(2) for m in SAMPLE_RE.finditer(full_text) if (m.group(1) or m.group(2))})
    design, default_grade = infer_study_design(full_text)
    is_abstract_only = bool(ABSTRACT_ONLY_RE.search(full_text)) or (
        len(full_text.strip()) < 1600 and "abstract" in full_text.lower() and "methods" not in full_text.lower() and "results" not in full_text.lower()
    )
    has_retraction = bool(RETRACTION_RE.search(full_text))
    if is_abstract_only and default_grade in ("High", "Moderate"):
        default_grade = "Low"
    if has_retraction:
        default_grade = "Very Low"

    alerts: list[str] = []
    if is_abstract_only:
        alerts.append(f"abstract_only: {rel_id}")
    if has_retraction:
        alerts.append(f"retraction_or_erratum_cue: {rel_id}")
    if design == "preprint":
        alerts.append(f"preprint_unreviewed: {rel_id}")
    if not blocks:
        alerts.append(f"unreadable_or_empty: {rel_id}")

    rec = {
        "source_id": rel_id,
        "sha256": sha,
        "bytes": nbytes,
        "study_design": design,
        "recommended_strength_grade": default_grade,
        "epistemic_hedge_guide": HEDGE_GUIDE.get(default_grade, HEDGE_GUIDE["Low"]),
        "abstract_only": is_abstract_only,
        "retraction_or_erratum_cue": has_retraction,
        "sample_sizes": samples,
        "dois": dois,
        "block_count": len(blocks),
        "blocks": blocks,
        "full_text": full_text,
    }
    return rec, alerts


def extract_corpus(input_dir: Path, case_json_path: Path | None = None, allow_recursive: bool = True) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data: dict[str, Any] = {}
    if resolved_case and resolved_case.exists():
        try:
            case_data = json.loads(resolved_case.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    task_path = input_dir / "task.md"
    task_md = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    sources: list[dict[str, Any]] = []
    alerts: list[str] = []
    all_dois: set[str] = set()
    all_nums: set[str] = set()

    walker = input_dir.rglob("*") if allow_recursive else input_dir.iterdir()
    files = [
        p for p in sorted(walker)
        if p.is_file() and not any(sd in p.parts for sd in SKIP_DIRS) and p.name not in ("case.json", "task.md")
    ]
    for p in files:
        rel = p.relative_to(input_dir).as_posix()
        blocks, full_text = read_source_blocks(p, rel)
        rec, s_alerts = build_source_record(rel, blocks, full_text, sha256_file(p), p.stat().st_size)
        sources.append(rec)
        alerts.extend(s_alerts)
        all_dois.update(rec["dois"])
        all_nums.update(NUM_RE.findall(full_text))

    # Also index inline sources embedded inside case.json if present
    for key in ("sources", "references", "literature", "materials"):
        inline_list = case_data.get(key)
        if isinstance(inline_list, list):
            for idx, item in enumerate(inline_list, start=1):
                if isinstance(item, dict):
                    sid = str(item.get("source_id") or item.get("id") or f"case.json#{key}_{idx}")
                    txt = str(item.get("full_text") or item.get("text") or item.get("abstract") or item.get("summary") or json.dumps(item, ensure_ascii=False))
                    blocks = [{"block_id": f"{sid}#P01", "page": None, "text": txt}]
                    rec, s_alerts = build_source_record(sid, blocks, txt, hashlib.sha256(txt.encode("utf-8")).hexdigest(), len(txt.encode("utf-8")))
                    sources.append(rec)
                    alerts.extend(s_alerts)
                    all_dois.update(rec["dois"])
                    all_nums.update(NUM_RE.findall(txt))

    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": case_data.get("case_id", ""),
        "input_dir_resolved": str(input_dir),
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
        lines.append(
            f"## `{s['source_id']}` (design={s['study_design']}, grade={s['recommended_strength_grade']}, abstract_only={s['abstract_only']})"
        )
        for b in s.get("blocks", [])[:8]:
            lines.append(f"- `{b['block_id']}`: {b['text'][:220]}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract literature evidence corpus for challenge-b810ef56")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovers /input, /app/input, input, .)")
    parser.add_argument("--case-json", default="", help="Optional case.json path")
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    case_path = discover_case_json(args.case_json, in_dir)
    res = extract_corpus(in_dir, case_json_path=case_path, allow_recursive=allow_rec)

    out_p = Path(args.out)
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
