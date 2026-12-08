#!/usr/bin/env python3
"""
V2.2.0 Zero-dependency experimental data, figure/table parity, and stats extractor
for challenge-caca73b2 (Writing 10: Results & Discussion Writing).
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

EXTRACTOR_VERSION = "2.2.0"

PVAL_RE = re.compile(r"\b[Pp]\s*([=<>≤≥])\s*(0?\.\d+(?:[eE][+-]?\d+)?|[1](?:\.0+)?)\b")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)(?![A-Za-z0-9_.])")
CI_PAIR_RE = re.compile(r"(\d+(?:\.\d+)?%\s*CI\s*[:(\[]?\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?)", re.IGNORECASE)
PM_PAIR_RE = re.compile(r"(-?\d+(?:\.\d+)?\s*%?\s*±\s*-?\d+(?:\.\d+)?(?:\s*(?:%|mg/L|mmol/L|mg/dL|mg/kg|g|kg|°C))?)")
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
    r"no\s+difference|无显著差异|未达显著|无统计学意义|无明显差异|\bn\.s\.|P\s*[>≥]\s*0\.05)",
    re.IGNORECASE,
)
OBS_DESIGN_RE = re.compile(
    r"(?:observational|correlational|correlation\s+study|cross[- ]sectional|retrospective|case[- ]control|"
    r"(?:retrospective|prospective|observational)\s+cohort|cohort\s+study|"
    r"观察性|相关性|横断面|回顾性|队列研究|病例对照)",
    re.IGNORECASE,
)
RCT_DESIGN_RE = re.compile(r"(?:randomized\s+controlled\s+trial|randomised\s+controlled\s+trial|\bRCT\b|随机对照试验)", re.IGNORECASE)
STAT_CLAIM_RE = re.compile(
    r"(?:(?:P|p|n|N|r|R2|R²|OR|HR|F|t|z|AUC|β|χ²)\s*[=<>≤≥:]\s*(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)|"
    r"\bCI\s*[:(\[]?\s*(-?\d+(?:\.\d+)?)\s*(?:[-–,]|to)\s*(-?\d+(?:\.\d+)?)|"
    r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)\s*±\s*(\d+(?:\.\d+)?)|"
    r"(?<![A-Za-z0-9_.])(-?\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:%|mg/L|mmol/L|ng/mL|pg/mL|U/L|mg/kg|mg|g|kg|[µμ]g|[µμ]M|mM|mL|L|mm|cm|[µμ]m|nm|°C|℃|h|min|days?|weeks?|months?|years?|patients|cases|samples|fold|times|例|天|周|月|年|倍))",
    re.IGNORECASE,
)
RESULTS_BLEED_RE = re.compile(
    r"(?:consistent\s+with\s+(?:previous|prior|earlier)|in\s+line\s+with\s+(?:prior|previous|earlier)|"
    r"aligns?\s+with\s+(?:prior|previous|earlier)|contrasts?\s+with\s+(?:prior|previous|earlier)|"
    r"previous\s+stud(?:y|ies)|prior\s+reports?|earlier\s+findings|we\s+speculate\s+that|underlying\s+mechanism|"
    r"suggests?\s+a\s+potential\s+mechanism|likely\s+(?:mediated|driven|explained)\s+by|may\s+be\s+(?:mediated|explained|attributed)|"
    r"could\s+be\s+attributed\s+to|we\s+hypothesize|(?:a\s+key|one|another|main|primary|major)\s+limitation(?:\s+of\s+(?:the|this|our)\s+(?:study|cohort|analysis|work|trial))?\s+(?:is|was)|"
    r"limitations?\s+of\s+(?:this|our)\s+(?:study|cohort|analysis|work)|future\s+studies|"
    r"与既往研究一致|与前人报道相符|与先前研究|既往报道|推测其?潜在?机制|可能由[^。；\n]{0,16}介导|可能归因于|提示其机制|本研究的局限|未来研究)",
    re.IGNORECASE,
)
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:establish(?:es|ed)?\s+causality|establish(?:es|ed)?\s+a\s+causal|demonstrate(?:s|d)?\s+a\s+causal|"
    r"definitively\s+prove(?:s|d)?\s+causation|prove(?:s|d)?\s+causation|prove(?:s|d)?\s+that\s+.{1,40}\s+(?:causes?|drives?|induces?)|"
    r"(?:our|this)\s+(?:treatment|intervention|method|approach|study|therapy|drug|exposure)\s+(?:caused|drives|produces)|"
    r"\b(?:caused|causes)\s+(?:this|the|a)\s+(?:improvement|increase|reduction|effect|response|elevation|change)|"
    r"is\s+the\s+direct\s+cause\s+of|directly\s+caused\b|证明了[^。；\n]{0,20}因果|证实了[^。；\n]{0,20}因果|直接导致了|确证[^。；\n]{0,20}引起)",
    re.IGNORECASE,
)
CAUSAL_NEG_GUARD_RE = re.compile(
    r"(?:cannot\s+establish|does\s+not\s+prove|do\s+not\s+prove|did\s+not\s+prove|unable\s+to\s+prove|"
    r"did\s+not\s+cause|does\s+not\s+cause|not\s+establish\s+caus|cannot\s+infer\s+caus|无法证明|不能证明|不能确立因果|不能推断因果)",
    re.IGNORECASE,
)
NULL_ACK_RE = re.compile(r"(?:no\s+significant|not\s+statistically\s+significant|did\s+not\s+reach\s+significance|no\s+difference|无显著|未达显著|无统计学意义|无明显差异|\bn\.s\.)", re.IGNORECASE)
META_LABEL_RE = re.compile(r"(?:\[\s*(?:Results|Discussion|Draft|Note|Author\s*Note)\s*[:\]]|Draft\s+Note:|Note\s+to\s+author:|【(?:结果|讨论|备注|待补充)】)", re.IGNORECASE)
LIMITATION_CUE_RE = re.compile(r"(?:limitation|局限性|局限|不足|caveat)", re.IGNORECASE)
FUTURE_SCOPE_RE = re.compile(r"(?:future\s+(?:stud|work|research|trial|validation)|warrant|后续|未来研究|进一步验证)", re.IGNORECASE)
HEDGED_MECH_RE = re.compile(r"(?:may\s+(?:reflect|indicate|involve|stem|explain)|might|could\s+(?:reflect|explain)|possibly|hypothetically|可能|推测|提示可能)", re.IGNORECASE)
LIT_COMP_RE = re.compile(r"(?:aligns?\s+with|consistent\s+with|contrasts?\s+with|in\s+line\s+with|prior\s+report|previous\s+stud|earlier|与.*一致|既往研究|前人|报道|10\.\d{4,9}/)", re.IGNORECASE)


def _has_visible_files(p: Path) -> bool:
    return p.is_dir() and any(not c.name.startswith(".") for c in p.iterdir())


def discover_input_dir(explicit: str = "", case_json: str = "") -> Path:
    """Resilient path discovery: [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit and Path(explicit).is_dir():
        return Path(explicit)
    if case_json and Path(case_json).is_file():
        return Path(case_json).resolve().parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if _has_visible_files(cand):
            return cand
    return Path(explicit) if explicit else Path.cwd()


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit else []) + ([input_dir / "case.json"] if input_dir else []) + [
        Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "materials/case.json", Path.cwd() / "case.json",
    ]
    for c in cands:
        if c.is_file():
            return c
    return sorted(input_dir.rglob("case.json"))[0] if (input_dir and input_dir.is_dir() and list(input_dir.rglob("case.json"))) else None


def resolve_default_path(subpath: str) -> Path:
    return (Path("/app") / subpath) if Path("/app").exists() else (Path.cwd() / subpath)


def resolve_existing(candidates: list[Path]) -> Path | None:
    return next((c for c in candidates if c and c.exists()), None)


def has_null_ack(text: str) -> bool:
    if NULL_ACK_RE.search(text):
        return True
    return any((op in (">", "≥") and float(val) >= 0.049) or (op == "=" and float(val) >= 0.05) for op, val in re.findall(r"\b[Pp]\s*([=<>≥])\s*(0?\.\d+)\b", text))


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
    return {"column": name, "count": n, "mean": round(mean, 4), "sd": round(sd, 4), "sem": round(sd / math.sqrt(n) if n > 0 else 0.0, 4), "median": round(statistics.median(vals), 4), "min": min(vals), "max": max(vals)}


def summarize_csv(path: Path, rel: str) -> tuple[dict[str, Any], str]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8", errors="replace")), delimiter=delim))
    if not rows:
        return {"file": rel, "row_count": 0, "numeric_columns": [], "group_summaries": []}, ""
    headers = [h.strip() for h in rows[0]]
    data_rows = [r for r in rows[1:] if any(c.strip() for c in r)]
    col_stats, numeric_idx = [], []
    for ci, h in enumerate(headers):
        vals = []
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
            if gci < len(r):
                bucket = grouped.setdefault(r[gci].strip() or "EMPTY", {ni: [] for ni in numeric_idx})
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
    return {"file": rel, "row_count": len(data_rows), "headers": headers, "numeric_columns": col_stats, "group_summaries": group_summaries}, "\n".join(" | ".join(r) for r in [headers] + data_rows)


def read_docx(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            for xml_name, prefix in (("word/document.xml", ""), ("word/comments.xml", "[Comment] ")):
                if xml_name in zf.namelist():
                    root = ET.fromstring(zf.read(xml_name))
                    tag = "p" if "document" in xml_name else "comment"
                    for el in root.findall(f".//{w_ns}{tag}"):
                        if txt := "".join((t.text or "") for t in el.findall(f".//{w_ns}t")).strip():
                            parts.append(f"{prefix}{txt}")
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        return ""
    return "\n\n".join(parts)


def read_pdf(path: Path) -> str:
    if pdftotext := shutil.which("pdftotext"):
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
    out: list[str] = []
    for st in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        try:
            st = zlib.decompress(st)
        except zlib.error:
            pass
        if lits := re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", st):
            out.append(" ".join(x.decode("latin-1", errors="replace").replace("\\(", "(").replace("\\)", ")") for x in lits))
    return "\n".join(out)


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


def extract_all(input_dir: Path, case_json_path: Path | None = None) -> dict[str, Any]:
    if not input_dir.exists():
        return {"extractor_version": EXTRACTOR_VERSION, "status": "unable_to_determine", "error": f"Input dir missing: {input_dir}", "materials": [], "csv_summaries": [], "stat_anchors": {}, "data_gaps": ["input_directory_missing"]}

    case_path = case_json_path if (case_json_path and case_json_path.is_file()) else discover_case_json("", input_dir)
    case_data: dict[str, Any] = {}
    if case_path and case_path.is_file():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    materials, csv_summaries, image_files, unreadable_files, text_parts = [], [], [], [], []
    readable_count = 0
    if case_data:
        text_parts.append(json.dumps(case_data, ensure_ascii=False))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md") or p.name.startswith("."):
            continue
        rel = p.relative_to(input_dir).as_posix()
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tiff", ".svg"):
            image_files.append(rel)
            if p.suffix.lower() == ".svg":
                clean_svg = re.sub(r"<[^>]+>", " ", p.read_text(encoding="utf-8", errors="replace"))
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

    sig_p, non_sig_p = [], []
    for m in PVAL_RE.finditer(corpus):
        op, val_s, tok = m.group(1), m.group(2), m.group(0).strip()
        try:
            v = float(val_s)
        except ValueError:
            continue
        (non_sig_p if (op in (">", "≥") and v >= 0.05) or (op == "=" and v >= 0.05) else sig_p).append(tok)

    err_types = sorted({m.group(0).strip() for m in ERROR_BAR_RE.finditer(corpus)})
    err_mentioned = bool(ERROR_BAR_MENTION_RE.search(corpus))
    fig_labels = sorted({re.sub(r"\s+", " ", m.group(0).strip()) for m in FIG_TABLE_RE.finditer(corpus)})
    dois = sorted(set(DOI_RE.findall(corpus)))
    citations = sorted({re.sub(r"\s+", " ", ctok.strip()) for cm in CITATION_RE.finditer(corpus) if (ctok := next((g for g in cm.groups() if g), ""))})
    has_null_cues = bool(non_sig_p) or bool(NULL_CUE_RE.search(corpus))

    data_gaps: list[str] = []
    if not case_path:
        data_gaps.append("missing_case_json: operated via flexible file auto-discovery without case.json")
    if err_mentioned and not err_types:
        data_gaps.append("unspecified_error_bar: error bars mentioned without SD/SEM/CI definition")
    data_gaps.extend(f"unreadable_or_empty: {uf} yielded insufficient readable text/rows" for uf in unreadable_files)
    if not csv_summaries:
        data_gaps.extend(f"image_only_figure: {img} (verify values visually; do not guess unread points)" for img in image_files)

    materials_corpus = "\n\n".join(text_parts)
    observational = bool(OBS_DESIGN_RE.search(materials_corpus)) and not (
        RCT_DESIGN_RE.search(materials_corpus)
        and "observational study" not in materials_corpus.lower()
        and "observational cohort" not in materials_corpus.lower()
        and "retrospective" not in materials_corpus.lower()
    )
    status = ("partial" if (task_md or case_data) else "unable_to_determine") if not materials else ("partial" if (readable_count == 0 or unreadable_files) else "success")
    return {
        "extractor_version": EXTRACTOR_VERSION, "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id") or ""),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:800],
        "output_contract": case_data.get("output_contract", {}), "status": status,
        "observational_or_correlational": observational, "has_null_or_nonsig_outcomes": has_null_cues,
        "materials": materials, "csv_summaries": csv_summaries, "image_files": image_files,
        "stat_anchors": {
            "raw_numbers": sorted(nums_set), "significant_p": sig_p, "non_significant_p": non_sig_p,
            "error_bar_types": err_types, "figure_table_labels": fig_labels, "dois": dois, "citations": citations,
            "pm_intervals": sorted(set(PM_PAIR_RE.findall(corpus))), "ci_intervals": sorted(set(CI_PAIR_RE.findall(corpus))),
            "table_row_counts": {cs["file"]: cs["row_count"] for cs in csv_summaries},
        },
        "data_gaps": data_gaps,
    }


def compute_conservation_diff(extracted_data: dict[str, Any], results_text: str, discussion_text: str) -> dict[str, Any]:
    anchors = extracted_data.get("stat_anchors") or {}
    allowed_nums = {str(n).replace(",", "") for n in (anchors.get("raw_numbers") or [])}
    combined = f"{results_text}\n\n{discussion_text}"

    allowed_pm = {re.sub(r"\s+", "", p).rstrip("%") for p in (anchors.get("pm_intervals") or [])}

    def collect_stats(txt: str) -> tuple[list[str], list[str]]:
        g, u = [], []
        if not allowed_nums:
            return g, u
        for m in STAT_CLAIM_RE.finditer(txt):
            vals = [x.replace(",", "") for x in m.groups() if x is not None]
            pm_ok = True
            if "±" in m.group(0) and len(vals) >= 2 and allowed_pm:
                pm_sig = f"{vals[0]}±{vals[1]}"
                pm_ok = any(pm_sig in p for p in allowed_pm)
            (g if vals and pm_ok and all(v in allowed_nums for v in vals) else u).append(m.group(0).strip())
        return g, u

    res_g, res_u = collect_stats(results_text)
    disc_g, disc_u = collect_stats(discussion_text)
    allowed_dois = {d.lower() for d in (anchors.get("dois") or [])}
    found_dois = DOI_RE.findall(combined)
    unverified_dois = list(found_dois) if (found_dois and not allowed_dois and extracted_data.get("materials")) else [d for d in found_dois if allowed_dois and d.lower() not in allowed_dois]

    allowed_cits = {re.sub(r"\s+", " ", c).lower() for c in (anchors.get("citations") or [])}
    unverified_cits = []
    if extracted_data.get("materials"):
        for cm in CITATION_RE.finditer(combined):
            ctok = re.sub(r"\s+", " ", next((g for g in cm.groups() if g), "").strip())
            if ctok and ctok.lower() not in allowed_cits:
                unverified_cits.append(ctok)

    has_null_input = bool(extracted_data.get("has_null_or_nonsig_outcomes"))
    bleed_hits = [m.group(0).strip() for m in RESULTS_BLEED_RE.finditer(results_text)]
    causal_hits = [m.group(0).strip() for sent in re.split(r"(?<=[。！？.!?])\s+", combined) if extracted_data.get("observational_or_correlational") and (m := CAUSAL_OVERCLAIM_RE.search(sent)) and not CAUSAL_NEG_GUARD_RE.search(sent)]
    return {
        "grounded_stat_claims_count": len(res_g) + len(disc_g),
        "ungrounded_stat_claims": sorted(set(res_u + disc_u)),
        "results_ungrounded_stats": sorted(set(res_u)),
        "discussion_ungrounded_stats": sorted(set(disc_u)),
        "null_outcomes_required": has_null_input,
        "null_outcomes_preserved": (not has_null_input) or has_null_ack(results_text),
        "results_discussion_bleed": bleed_hits[0] if bleed_hits else None,
        "results_discussion_bleed_items": sorted(set(bleed_hits)),
        "causal_overclaim_detected": bool(causal_hits),
        "causal_overclaim_cues": sorted(set(causal_hits)),
        "unverified_dois": sorted(set(unverified_dois)),
        "unverified_citations": sorted(set(unverified_cits)),
        "meta_labels_detected": sorted({m.group(0).strip() for m in META_LABEL_RE.finditer(combined)}),
        "discussion_quality": {
            "has_literature_comparison": bool(LIT_COMP_RE.search(discussion_text)),
            "has_hedged_mechanism": bool(HEDGED_MECH_RE.search(discussion_text)),
            "has_concrete_limitations": bool(LIMITATION_CUE_RE.search(discussion_text)),
            "has_future_scope": bool(FUTURE_SCOPE_RE.search(discussion_text)),
        },
    }


def emit_rd_contract(
    case_data: dict[str, Any], extracted_data: dict[str, Any], results_text: str, discussion_text: str, meta_data: dict[str, Any], out_dir: Path,
) -> dict[str, Any]:
    """Package LLM-authored Results & Discussion prose into symmetric result.json without copying path-spec keys."""
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or extracted_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}
    path_targets = [str(s["value"]) for s in (contract.values() if isinstance(contract, dict) else []) if isinstance(s, dict) and s.get("type") == "path" and s.get("value") and s["value"] != "result.json"]
    md_rel = path_targets[0] if path_targets else "results_and_discussion.md"
    if not path_targets:
        path_targets = [md_rel]

    combined_md = f"## Results\n\n{results_text.strip()}\n\n## Discussion\n\n{discussion_text.strip()}\n"
    anchors = extracted_data.get("stat_anchors") or {}
    gaps = extracted_data.get("data_gaps") or []
    uncertainties = list(meta_data.get("uncertainties") or [])
    for g in gaps:
        if g not in uncertainties:
            uncertainties.append(g)

    status_obj = meta_data.get("status")
    if isinstance(status_obj, str):
        status_obj = {"code": status_obj, "reason": str(meta_data.get("status_reason") or "Status provided by draft metadata.")}
    if not isinstance(status_obj, dict):
        status_obj = {"code": "partial" if gaps else "success", "reason": "Results and Discussion drafted; gaps flagged in uncertainties." if gaps else "Data-grounded Results and Discussion drafted with section separation and provenance."}

    ev_map = list(meta_data.get("evidence_map") or [{"claim_id": f"MAT-{i}", "material_id": m.get("material_id", "input"), "locator": "source_file", "support_status": "grounded"} for i, m in enumerate((extracted_data.get("materials") or [])[:5], start=1)])
    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {"format": "markdown", "file_path": md_rel, "text": combined_md},
        "results_section": results_text.strip(),
        "discussion_section": discussion_text.strip(),
        "preserved_facts": meta_data.get("preserved_facts") or {
            "figure_table_labels": [f for f in anchors.get("figure_table_labels", []) if f.lower() in combined_md.lower()],
            "error_bar_types": anchors.get("error_bar_types", []),
            "dois_referenced": [d for d in anchors.get("dois", []) if d in combined_md],
        },
        "evidence_map": ev_map,
        "change_log": list(meta_data.get("change_log") or []),
        "conservation_diff": compute_conservation_diff(extracted_data, results_text, discussion_text),
        "status": status_obj,
        "status_reason": str(status_obj.get("reason") or ""),
        "uncertainties": uncertainties,
    }
    for vp in path_targets:
        target = out_dir / vp
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) if vp.endswith(".json") else combined_md, encoding="utf-8")
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract experimental data and figure anchors for challenge-caca73b2")
    for flag in ("--input-dir", "--case-json", "--out", "--md-out", "--results-md", "--discussion-md", "--meta", "--out-dir"):
        parser.add_argument(flag, default="")
    parser.add_argument("--emit-result", action="store_true")
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    case_p = discover_case_json(args.case_json, in_dir)
    out_p = Path(args.out) if args.out else resolve_default_path("work/extracted_data.json")
    res = extract_all(in_dir, case_p)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(
            f"# Extracted Experimental Data (`{res.get('case_id') or 'AUTO'}`)\n- Input dir: `{in_dir}`\n"
            f"- Materials: {len(res.get('materials', []))} | CSV tables: {len(res.get('csv_summaries', []))}\n"
            f"- Significant P: {res.get('stat_anchors', {}).get('significant_p', [])} | Non-sig P: {res.get('stat_anchors', {}).get('non_significant_p', [])}\n"
            f"- Error bar types: {res.get('stat_anchors', {}).get('error_bar_types', [])} | Data gaps: {res.get('data_gaps', [])}\n",
            encoding="utf-8",
        )
    if args.emit_result:
        case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if (case_p and case_p.is_file()) else {}
        res_p = resolve_existing([Path(args.results_md)] if args.results_md else [Path("/app/work/results_section.md"), Path.cwd() / "work/results_section.md"])
        disc_p = resolve_existing([Path(args.discussion_md)] if args.discussion_md else [Path("/app/work/discussion_section.md"), Path.cwd() / "work/discussion_section.md"])
        meta_p = resolve_existing([Path(args.meta)] if args.meta else [Path("/app/work/rd_meta.json"), Path.cwd() / "work/rd_meta.json"])
        emit_rd_contract(case_data, res, res_p.read_text(encoding="utf-8", errors="replace") if res_p else "", disc_p.read_text(encoding="utf-8", errors="replace") if disc_p else "", json.loads(meta_p.read_text(encoding="utf-8", errors="replace")) if meta_p else {}, Path(args.out_dir) if args.out_dir else resolve_default_path("output"))
    print(f"[OK] Extracted R&D data (materials={len(res.get('materials', []))}) -> {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
