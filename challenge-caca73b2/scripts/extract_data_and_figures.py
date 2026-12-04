#!/usr/bin/env python3
"""
Zero-dependency experimental data, figure caption, and stats extractor for challenge-caca73b2 (Writing 10).
Computes descriptive statistics on CSV/TSV tables, extracts exact P-values (significant vs non-significant),
error-bar definitions, figure/table labels, DOIs, and image/error-bar data gaps.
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
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "1.0.0"

PVAL_RE = re.compile(r"\b[Pp]\s*([=<>≤≥])\s*(0?\.\d+(?:[eE][+-]?\d+)?|[1](?:\.0+)?)\b")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)(?![A-Za-z0-9_.])")
FIG_TABLE_RE = re.compile(r"(?:(?:Fig(?:ure)?|Table|Tab\.|图|表)\s*\.?\s*S?\d+[A-Za-z]?)", re.IGNORECASE)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
ERROR_BAR_RE = re.compile(r"(?:\b(?:SD|SEM|IQR|95%\s*CI|CI)\b|标准差|标准误|置信区间)", re.IGNORECASE)
ERROR_BAR_MENTION_RE = re.compile(r"(?:error\s*bars?|误差棒|误差线)", re.IGNORECASE)
NULL_CUE_RE = re.compile(
    r"(?:no\s+significant\s+difference|not\s+statistically\s+significant|did\s+not\s+reach\s+significance|"
    r"无显著差异|未达显著|无统计学意义|n\.s\.|P\s*[>≥]\s*0\.05)",
    re.IGNORECASE,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def summarize_csv(path: Path, rel: str) -> tuple[dict[str, Any], str]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    raw = path.read_text(encoding="utf-8", errors="replace")
    rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
    if not rows:
        return {"file": rel, "rows": 0, "columns": []}, ""
    headers = [h.strip() for h in rows[0]]
    data_rows = [r for r in rows[1:] if any(c.strip() for c in r)]
    col_stats: list[dict[str, Any]] = []
    for ci, h in enumerate(headers):
        vals: list[float] = []
        for r in data_rows:
            if ci < len(r):
                try:
                    vals.append(float(r[ci].strip()))
                except ValueError:
                    pass
        if vals:
            mean = sum(vals) / len(vals)
            sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (len(vals) - 1)) if len(vals) > 1 else 0.0
            col_stats.append(
                {
                    "column": h,
                    "count": len(vals),
                    "mean": round(mean, 4),
                    "sd": round(sd, 4),
                    "min": min(vals),
                    "max": max(vals),
                }
            )
    flat = "\n".join(" | ".join(r) for r in [headers] + data_rows)
    return {"file": rel, "row_count": len(data_rows), "numeric_columns": col_stats}, flat


def read_docx(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            for p in root.findall(f".//{w_ns}p"):
                txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
                if txt:
                    parts.append(txt)
    return "\n\n".join(parts)


def read_text_file(path: Path, rel: str) -> tuple[str, dict[str, Any] | None]:
    suf = path.suffix.lower()
    if suf in (".csv", ".tsv"):
        summary, flat = summarize_csv(path, rel)
        return flat, summary
    if suf == ".docx":
        return read_docx(path), None
    if suf == ".pdf":
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout, None
        return "", None
    return path.read_text(encoding="utf-8", errors="replace"), None


def extract_all(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    if not case_path.exists():
        return {"status": "failed", "error": f"Missing case.json at {case_path}"}
    case_data = json.loads(case_path.read_text(encoding="utf-8"))
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    materials: list[dict[str, Any]] = []
    csv_summaries: list[dict[str, Any]] = []
    image_files: list[str] = []
    text_parts: list[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tiff", ".svg"):
            image_files.append(rel)
            if p.suffix.lower() == ".svg":
                svg_txt = p.read_text(encoding="utf-8", errors="replace")
                text_parts.append(re.sub(r"<[^>]+>", " ", svg_txt))
            continue
        txt, csum = read_text_file(p, rel)
        if csum:
            csv_summaries.append(csum)
        text_parts.append(txt)
        materials.append({"material_id": rel, "sha256": sha256_file(p), "bytes": p.stat().st_size, "text": txt})

    corpus = "\n\n".join(text_parts + [task_md])
    all_nums = sorted(set(NUM_RE.findall(corpus)))
    for cs in csv_summaries:
        for nc in cs.get("numeric_columns", []):
            for k in ("count", "mean", "sd", "min", "max"):
                all_nums.append(str(nc[k]))
                if isinstance(nc[k], float):
                    all_nums.append(f"{nc[k]:.2f}")
                    all_nums.append(f"{nc[k]:.1f}")
    all_nums = sorted(set(all_nums))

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
    has_null_cues = bool(non_sig_p) or bool(NULL_CUE_RE.search(corpus))

    data_gaps: list[str] = []
    if err_mentioned and not err_types:
        data_gaps.append("unspecified_error_bar: error bars mentioned without SD/SEM/CI definition")
    for img in image_files:
        if not csv_summaries:
            data_gaps.append(f"image_only_figure: {img} (verify values visually; do not guess unread points)")

    observational = any(
        kw in corpus.lower()
        for kw in ("observational", "correlational", "correlation", "cross-sectional", "retrospective", "观察性", "相关性", "横断面", "回顾性")
    )

    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": case_data.get("case_id", ""),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:500],
        "output_contract": case_data.get("output_contract", {}),
        "status": "success" if materials else "partial",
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
        },
        "data_gaps": data_gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract experimental data and figure anchors for challenge-caca73b2")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out")
    args = parser.parse_args()

    res = extract_all(Path(args.input_dir))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# Extracted Experimental Data (`{res.get('case_id')}`)",
            f"- CSV tables: {len(res.get('csv_summaries', []))}",
            f"- Significant P: {res.get('stat_anchors', {}).get('significant_p', [])}",
            f"- Non-significant P: {res.get('stat_anchors', {}).get('non_significant_p', [])}",
            f"- Error bar types: {res.get('stat_anchors', {}).get('error_bar_types', [])}",
            f"- Data gaps: {res.get('data_gaps', [])}",
        ]
        md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] Extracted R&D data -> {out_p}")
    return 0 if res.get("status") != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
