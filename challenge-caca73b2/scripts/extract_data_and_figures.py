#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency experimental data, figure caption, and stats extractor for challenge-caca73b2 (Writing 10).
Features:
- Auto-discovers input directory (--input-dir -> /input -> /app/input -> ./input -> cwd)
- Tolerates missing case.json or varied filenames cleanly without traceback
- Parses CSV/TSV (overall + group-by summaries with mean/SD/SEM/median/min/max),
  JSON/JSONL, MD/TXT, DOCX (paragraphs, tables, comments), PDF (pdftotext/pypdf/stdlib), SVG
- Extracts numeric anchors, rounded variants, P-values (sig vs non-sig), error-bar types,
  figure/table labels, DOIs, null cues, and data gaps in < 1s.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "2.1.0"

PVAL_RE = re.compile(r"\b[Pp]\s*([=<>≤≥])\s*(0?\.\d+(?:[eE][+-]?\d+)?|[1](?:\.0+)?)\b")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)(?![A-Za-z0-9_.])")
FIG_TABLE_RE = re.compile(r"(?:(?:Fig(?:ure)?|Table|Tab\.|图|表)\s*\.?\s*S?\d+[A-Za-z]?)", re.IGNORECASE)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CITATION_RE = re.compile(
    r"\\cite(?:p|t|author)?\{([^}]+)\}"
    r"|\[(\d+(?:\s*[-–,]\s*\d+)*)\]"
    r"|([A-Z][A-Za-z-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z-]+|and\s+[A-Z][A-Za-z-]+))?,\s*\d{4}[a-z]?)"
    r"|([A-Z][A-Za-z-]+\s+et\s+al\.\s*\(\d{4}[a-z]?\))"
)
ERROR_BAR_RE = re.compile(r"(?:\b(?:SD|SEM|IQR|95%\s*CI|CI)\b|标准差|标准误|置信区间)", re.IGNORECASE)
ERROR_BAR_MENTION_RE = re.compile(r"(?:error\s*bars?|误差棒|误差线)", re.IGNORECASE)
NULL_CUE_RE = re.compile(
    r"(?:no\s+significant\s+difference|not\s+statistically\s+significant|did\s+not\s+reach\s+significance|"
    r"no\s+difference|无显著差异|未达显著|无统计学意义|无明显差异|n\.s\.|P\s*[>≥]\s*0\.05)",
    re.IGNORECASE,
)
OBS_DESIGN_RE = re.compile(
    r"(?:observational|correlational|correlation\s+study|cross[- ]sectional|retrospective|case[- ]control|"
    r"(?:retrospective|prospective|observational)\s+cohort|cohort\s+study|"
    r"观察性|相关性|横断面|回顾性|队列研究|病例对照)",
    re.IGNORECASE,
)
RCT_DESIGN_RE = re.compile(r"(?:randomized\s+controlled\s+trial|randomised\s+controlled\s+trial|\bRCT\b|随机对照试验)", re.IGNORECASE)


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


def _col_stats(name: str, vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    mean = sum(vals) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    sem = sd / math.sqrt(n) if n > 0 else 0.0
    med = statistics.median(vals)
    return {
        "column": name,
        "count": n,
        "mean": round(mean, 4),
        "sd": round(sd, 4),
        "sem": round(sem, 4),
        "median": round(med, 4),
        "min": min(vals),
        "max": max(vals),
    }


def summarize_csv(path: Path, rel: str) -> tuple[dict[str, Any], str]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    raw = path.read_text(encoding="utf-8", errors="replace")
    rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
    if not rows:
        return {"file": rel, "row_count": 0, "numeric_columns": [], "group_summaries": []}, ""
    headers = [h.strip() for h in rows[0]]
    data_rows = [r for r in rows[1:] if any(c.strip() for c in r)]

    col_stats: list[dict[str, Any]] = []
    numeric_idx: list[int] = []
    for ci, h in enumerate(headers):
        vals: list[float] = []
        for r in data_rows:
            if ci < len(r):
                try:
                    vals.append(float(r[ci].strip()))
                except ValueError:
                    pass
        if vals:
            numeric_idx.append(ci)
            col_stats.append(_col_stats(h, vals))

    group_summaries: list[dict[str, Any]] = []
    cat_cols = [ci for ci in range(len(headers)) if ci not in numeric_idx]
    if cat_cols and numeric_idx:
        gci = cat_cols[0]
        grouped: dict[str, dict[int, list[float]]] = {}
        for r in data_rows:
            if gci >= len(r):
                continue
            gval = r[gci].strip() or "EMPTY"
            bucket = grouped.setdefault(gval, {ni: [] for ni in numeric_idx})
            for ni in numeric_idx:
                if ni < len(r):
                    try:
                        bucket[ni].append(float(r[ni].strip()))
                    except ValueError:
                        pass
        if 1 <= len(grouped) <= 30:
            for gval, gmap in grouped.items():
                stats_list = [_col_stats(headers[ni], vals) for ni, vals in gmap.items() if vals]
                if stats_list:
                    group_summaries.append({"group_column": headers[gci], "group": gval, "columns": stats_list})

    flat = "\n".join(" | ".join(r) for r in [headers] + data_rows)
    return {
        "file": rel,
        "row_count": len(data_rows),
        "numeric_columns": col_stats,
        "group_summaries": group_summaries,
    }, flat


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
            if "word/comments.xml" in zf.namelist():
                croot = ET.fromstring(zf.read("word/comments.xml"))
                for c in croot.findall(f".//{w_ns}comment"):
                    txt = "".join((t.text or "") for t in c.findall(f".//{w_ns}t")).strip()
                    if txt:
                        parts.append(f"[Comment] {txt}")
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        return ""
    return "\n\n".join(parts)


def _stdlib_pdf_text(path: Path) -> str:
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


def read_pdf(path: Path) -> str:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass
    return _stdlib_pdf_text(path)


def read_text_file(path: Path, rel: str) -> tuple[str, dict[str, Any] | None]:
    suf = path.suffix.lower()
    if suf in (".csv", ".tsv"):
        summary, flat = summarize_csv(path, rel)
        return flat, summary
    if suf == ".docx":
        return read_docx(path), None
    if suf == ".pdf":
        return read_pdf(path), None
    if suf in (".png", ".jpg", ".jpeg", ".tiff", ".xlsx", ".zip"):
        return "", None
    return path.read_text(encoding="utf-8", errors="replace"), None


def _add_number_variants(target: set[str], val: Any) -> None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        target.add(str(val))
        if isinstance(val, float):
            for fmt in ("{:.0f}", "{:.1f}", "{:.2f}", "{:.3f}"):
                target.add(fmt.format(val))
            target.add(str(round(val, 2)))
            target.add(str(round(val, 1)))


def extract_all(input_dir: Path) -> dict[str, Any]:
    if not input_dir.exists():
        return {"extractor_version": EXTRACTOR_VERSION, "status": "unable_to_determine", "error": f"Input dir missing: {input_dir}", "materials": [], "csv_summaries": [], "stat_anchors": {}, "data_gaps": ["input_directory_missing"]}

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

    materials: list[dict[str, Any]] = []
    csv_summaries: list[dict[str, Any]] = []
    image_files: list[str] = []
    unreadable_files: list[str] = []
    readable_count = 0
    text_parts: list[str] = []

    if case_data:
        text_parts.append(json.dumps(case_data, ensure_ascii=False))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tiff", ".svg"):
            image_files.append(rel)
            if p.suffix.lower() == ".svg":
                svg_txt = p.read_text(encoding="utf-8", errors="replace")
                clean_svg = re.sub(r"<[^>]+>", " ", svg_txt)
                text_parts.append(clean_svg)
                if len(re.sub(r"\s+", "", clean_svg)) >= 20:
                    readable_count += 1
                materials.append({"material_id": rel, "sha256": sha256_file(p), "bytes": p.stat().st_size, "text": clean_svg[:4000]})
            else:
                materials.append({"material_id": rel, "sha256": sha256_file(p), "bytes": p.stat().st_size, "text": ""})
            continue
        txt, csum = read_text_file(p, rel)
        if csum:
            csv_summaries.append(csum)
            if csum.get("row_count", 0) > 0:
                readable_count += 1
            else:
                unreadable_files.append(rel)
        elif p.suffix.lower() in (".pdf", ".docx", ".md", ".txt", ".json"):
            if len(re.sub(r"\s+", "", txt)) >= 20:
                readable_count += 1
            else:
                unreadable_files.append(rel)
        text_parts.append(txt)
        materials.append({"material_id": rel, "sha256": sha256_file(p), "bytes": p.stat().st_size, "text": txt[:8000]})

    corpus = "\n\n".join(text_parts + [task_md])
    nums_set: set[str] = set()
    for raw_n in NUM_RE.findall(corpus):
        nums_set.add(raw_n)
        nums_set.add(raw_n.replace(",", ""))
    for cs in csv_summaries:
        _add_number_variants(nums_set, cs.get("row_count"))
        for nc in cs.get("numeric_columns", []):
            for k in ("count", "mean", "sd", "sem", "median", "min", "max"):
                _add_number_variants(nums_set, nc.get(k))
        for gs in cs.get("group_summaries", []):
            for nc in gs.get("columns", []):
                for k in ("count", "mean", "sd", "sem", "median", "min", "max"):
                    _add_number_variants(nums_set, nc.get(k))
    all_nums = sorted(nums_set)

    sig_p: list[str] = []
    non_sig_p: list[str] = []
    for m in PVAL_RE.finditer(corpus):
        op, val_s = m.group(1), m.group(2)
        tok = m.group(0).strip()
        try:
            v = float(val_s)
        except ValueError:
            continue
        if (op in (">", "≥") and v >= 0.05) or (op == "=" and v >= 0.05):
            non_sig_p.append(tok)
        else:
            sig_p.append(tok)

    err_types = sorted(set(m.group(0).strip() for m in ERROR_BAR_RE.finditer(corpus)))
    err_mentioned = bool(ERROR_BAR_MENTION_RE.search(corpus))
    fig_labels = sorted(set(re.sub(r"\s+", " ", m.group(0).strip()) for m in FIG_TABLE_RE.finditer(corpus)))
    dois = sorted(set(DOI_RE.findall(corpus)))
    citations: list[str] = []
    for cm in CITATION_RE.finditer(corpus):
        ctok = next((g for g in cm.groups() if g), "")
        if ctok:
            citations.append(re.sub(r"\s+", " ", ctok.strip()))
    citations = sorted(set(citations))
    has_null_cues = bool(non_sig_p) or bool(NULL_CUE_RE.search(corpus))

    data_gaps: list[str] = []
    if not case_path.exists():
        data_gaps.append("missing_case_json: operated via flexible file auto-discovery without case.json")
    if err_mentioned and not err_types:
        data_gaps.append("unspecified_error_bar: error bars mentioned without SD/SEM/CI definition")
    for uf in unreadable_files:
        data_gaps.append(f"unreadable_or_empty: {uf} yielded insufficient readable text/rows")
    for img in image_files:
        if not csv_summaries:
            data_gaps.append(f"image_only_figure: {img} (verify values visually; do not guess unread points)")

    materials_corpus = "\n\n".join(text_parts)
    observational = bool(OBS_DESIGN_RE.search(materials_corpus)) and not (
        RCT_DESIGN_RE.search(materials_corpus)
        and "observational study" not in materials_corpus.lower()
        and "observational cohort" not in materials_corpus.lower()
        and "retrospective" not in materials_corpus.lower()
    )

    if not materials:
        status = "partial" if (task_md or case_data) else "unable_to_determine"
    elif readable_count == 0 or unreadable_files:
        status = "partial"
    else:
        status = "success"
    return {
        "extractor_version": EXTRACTOR_VERSION,
        "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id") or ""),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:800],
        "output_contract": case_data.get("output_contract", {}),
        "status": status,
        "observational_or_correlational": observational,
        "has_null_or_nonsig_outcomes": has_null_cues,
        "materials": materials,
        "csv_summaries": csv_summaries,
        "image_files": image_files,
        "stat_anchors": {
            "raw_numbers": all_nums,
            "significant_p": sig_p,
            "non_significant_p": non_sig_p,
            "error_bar_types": err_types,
            "figure_table_labels": fig_labels,
            "dois": dois,
            "citations": citations,
        },
        "data_gaps": data_gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract experimental data and figure anchors for challenge-caca73b2")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovered if omitted)")
    parser.add_argument("--out", default="", help="Output JSON path")
    parser.add_argument("--md-out", default="", help="Optional markdown summary path")
    args = parser.parse_args()

    in_dir = resolve_input_dir(args.input_dir or None)
    out_p = Path(args.out) if args.out else resolve_default_out("work/extracted_data.json")

    res = extract_all(in_dir)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# Extracted Experimental Data (`{res.get('case_id') or 'AUTO'}`)",
            f"- Input dir: `{in_dir}`",
            f"- Materials: {len(res.get('materials', []))} | CSV tables: {len(res.get('csv_summaries', []))}",
            f"- Significant P: {res.get('stat_anchors', {}).get('significant_p', [])}",
            f"- Non-significant P: {res.get('stat_anchors', {}).get('non_significant_p', [])}",
            f"- Error bar types: {res.get('stat_anchors', {}).get('error_bar_types', [])}",
            f"- Data gaps: {res.get('data_gaps', [])}",
        ]
        md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] Extracted R&D data (materials={len(res.get('materials', []))}) -> {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
