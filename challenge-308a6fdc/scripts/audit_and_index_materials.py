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

INDEXER_VERSION = "2.1.0"
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}

NUM_UNIT_RE = re.compile(
    r"(?:(?:HR|OR|RR|SD|SEM|IQR|CI|AUC|AUROC|F1|ACC|RMSE|MAE|n|N|r|R2|R²|P|p|t|F|U)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?(?:\s*(?:±|\+/-)\s*\d+(?:\.\d+)?|\s*[-–~]\s*\d+(?:\.\d+)?)?%?|"
    r"[+-]?\d+(?:\.\d+)?(?:\s*(?:±|\+/-)\s*\d+(?:\.\d+)?)?\s*(?:%|‰|例|名|人|组|个|项|岁|天|周|月|年|mg|g|kg|µg|ug|mL|L|mm|cm|m|nm|µm|um|dB|Hz|°C|K|h|min|s|ms|M|mM|µM|mol|kcal|kJ|V|mV|W|patients|cases|samples|runs|replicates|centers|months|years|hours))",
    re.IGNORECASE,
)
LABELED_METRIC_RE = re.compile(
    r"\b(accuracy|acc|f1(?:-score)?|auc|auroc|sensitivity|specificity|precision|recall|rmse|mae|r2|r²|"
    r"recovery\s+rate|response\s+rate|survival\s+rate|mortality\s+rate|overall\s+rate|pass\s+rate|"
    r"or|hr|rr|mean|median|p(?:-value)?)\b\s*(?:of|was|were|is|reached|=|:)?\s*(-?\d+(?:\.\d+)?)\s*(%?)",
    re.IGNORECASE,
)
TABLE_METRIC_ROW_RE = re.compile(r"^\s*\|?([^|\n]+)\|([^|\n]+)(?:\|([^|\n]*))?\|?", re.MULTILINE)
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
                        parts.append("| " + " | ".join(cells) + " |")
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
        lines = ["| " + " | ".join(r) + " |" for r in rows if any(c.strip() for c in r)]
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


def _norm_metric_label(raw: str) -> str:
    k = re.sub(r"[\s_-]+", "_", raw.strip().lower())
    aliases = {
        "acc": "accuracy",
        "f1_score": "f1",
        "auroc": "auc",
        "p_value": "p",
        "r²": "r2",
    }
    return aliases.get(k, k)


def _detect_block_section(btxt: str, current_sec: str, material_id: str) -> str:
    first_line = btxt.splitlines()[0].strip().lower() if btxt.strip() else ""
    if re.match(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)?\s*(abstract|摘要)\b", first_line):
        return "abstract"
    if re.match(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)?\s*(introduction|background|引言|背景)\b", first_line):
        return "introduction"
    if re.match(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)?\s*(methods|materials and methods|methodology|方法|材料与方法)\b", first_line):
        return "methods"
    if re.match(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)?\s*(results|findings|结果)\b", first_line):
        return "results"
    if re.match(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)?\s*(discussion|讨论)\b", first_line):
        return "discussion"
    if re.match(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)?\s*(conclusions?|结论)\b", first_line):
        return "conclusion"
    if re.match(r"^(?:table\s*\d+|表\s*\d+)", first_line) or ("|" in btxt and "---" in btxt) or material_id.lower().endswith((".csv", ".tsv")):
        return "table"
    return current_sec


def _extract_metrics_from_text(text: str) -> dict[str, Any]:
    sample_sizes = sorted(
        {
            m.group(1) or m.group(2)
            for m in re.finditer(r"(?:n|N)\s*=\s*(\d+)|(\d+)\s*(?:例|名|patients|cases|samples|subjects)", text)
            if (m.group(1) or m.group(2))
        }
    )
    labeled: dict[str, list[str]] = {}
    for m in LABELED_METRIC_RE.finditer(text):
        lbl = _norm_metric_label(m.group(1))
        val = m.group(2) + (m.group(3) or "")
        labeled.setdefault(lbl, [])
        if val not in labeled[lbl]:
            labeled[lbl].append(val)
    for m in TABLE_METRIC_ROW_RE.finditer(text):
        c1, c2 = m.group(1).strip(), m.group(2).strip()
        if c1.startswith("---") or c2.startswith("---"):
            continue
        num_m = re.search(r"(-?\d+(?:\.\d+)?)\s*(%?)", c2)
        if num_m and re.search(r"[A-Za-z\u4e00-\u9fff]", c1):
            lbl = _norm_metric_label(re.sub(r"[^A-Za-z0-9\s_-]+", "", c1))
            if lbl:
                val = num_m.group(1) + (num_m.group(2) or "")
                labeled.setdefault(lbl, [])
                if val not in labeled[lbl]:
                    labeled[lbl].append(val)
    return {"sample_sizes": sample_sizes, "labeled_metrics": labeled}


def _audit_cross_section_consistency(materials: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    sec_texts: dict[str, list[str]] = {}
    for m in materials:
        cur_sec = "general"
        for b in m.get("blocks", []):
            sec = _detect_block_section(b["text"], cur_sec, m["material_id"])
            cur_sec = sec if sec != "table" else cur_sec
            sec_texts.setdefault(sec, []).append(b["text"])
            if sec != "table" and ("|" in b["text"] and "\n|" in b["text"]):
                sec_texts.setdefault("table", []).append(b["text"])

    sec_metrics = {sec: _extract_metrics_from_text("\n".join(txts)) for sec, txts in sec_texts.items()}
    inconsistencies: list[dict[str, Any]] = []

    # 1. Sample size parity across key IMRaD sections
    anchor_sizes: set[str] = set()
    for s in ("methods", "results", "table"):
        anchor_sizes.update(sec_metrics.get(s, {}).get("sample_sizes", []))
    if anchor_sizes:
        for s in ("abstract", "conclusion"):
            for nval in sec_metrics.get(s, {}).get("sample_sizes", []):
                if nval not in anchor_sizes:
                    inconsistencies.append(
                        {
                            "type": "cross_section_sample_size_mismatch",
                            "section": s,
                            "value": nval,
                            "expected_any_of": sorted(anchor_sizes),
                            "detail": f"Section '{s}' states n={nval} while methods/results/table report {sorted(anchor_sizes)}.",
                        }
                    )

    # 2. Labeled metric parity / silent rounding drift across abstract, results, conclusion, table
    target_secs = [s for s in ("abstract", "results", "conclusion", "table") if s in sec_metrics]
    all_labels: set[str] = set()
    for s in target_secs:
        all_labels.update(sec_metrics[s]["labeled_metrics"].keys())
    for lbl in sorted(all_labels):
        observed: dict[str, list[str]] = {}
        flat_vals: set[str] = set()
        for s in target_secs:
            vals = sec_metrics[s]["labeled_metrics"].get(lbl, [])
            if vals:
                observed[s] = vals
                for v in vals:
                    flat_vals.add(v.rstrip("%"))
        if len(observed) >= 2 and len(flat_vals) > 1:
            # Check if numeric values actually differ (including silent rounding drift like 78 vs 78.1)
            inconsistencies.append(
                {
                    "type": "cross_section_metric_drift",
                    "metric": lbl,
                    "sections": observed,
                    "detail": f"Metric '{lbl}' differs across sections: {observed}",
                }
            )
    return sec_metrics, inconsistencies


def _audit_missing_study_elements(corpus_lower: str, bib_entries: list[dict[str, Any]]) -> list[dict[str, str]]:
    checks = [
        ("sample_size", r"(?:\bn\s*=\s*\d+|\d+\s*(?:patients|cases|samples|subjects|例|名))"),
        ("statistical_test", r"(?:\bp\s*[<≤=>]\s*0\.\d+|95%\s*ci|t-test|anova|wilcoxon|chi-square|mann-whitney|logistic|cox)"),
        ("baseline_comparison", r"(?:\bbaseline\b|\bcontrol\b|\bcomparator\b|\bplacebo\b|\bstandard\s+care\b|\b对照|\b基线)"),
        ("ethics_approval", r"(?:\bethics\b|\birb\b|\binstitutional\s+review\b|\bdeclaration\s+of\s+helsinki|\b伦理)"),
        ("data_availability", r"(?:\bdata\s+availability\b|\bgithub\b|\bzenodo\b|\bfigshare\b|\brepository\b|\b数据可得)"),
    ]
    out: list[dict[str, str]] = []
    for elem, pat in checks:
        present = bool(re.search(pat, corpus_lower, re.IGNORECASE))
        out.append(
            {
                "element": elem,
                "status": "present" if present else "missing_in_source",
                "detail": "Detected in input materials." if present else f"'{elem}' not reported in supplied materials; do not fabricate.",
            }
        )
    out.append(
        {
            "element": "bibliography",
            "status": "present" if bib_entries else "missing_in_source",
            "detail": f"{len(bib_entries)} bibliography entries indexed." if bib_entries else "No structured bibliography entries supplied.",
        }
    )
    return out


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
    for k in ("draft", "manuscript", "context"):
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

    materials_only_text = "\n\n".join(all_text_chunks)
    global_facts = extract_facts_from_text(materials_only_text)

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

    materials_only_lower = materials_only_text.lower()
    observational_design = bool(
        re.search(
            r"\b(?:observational|cross-sectional|retrospective|correlational?|cohort\s+study)\b|观察性|横断面|回顾性|队列研究|相关性",
            materials_only_lower,
        )
    )
    present_sections = [sec for sec, kws in SECTION_KEYWORDS.items() if any(kw in materials_only_lower for kw in kws)]
    imrad_scaffold = build_imrad_scaffold(materials, all_bib_entries)
    section_metrics_summary, cross_section_inconsistencies = _audit_cross_section_consistency(materials)
    missing_study_elements = _audit_missing_study_elements(materials_only_lower, all_bib_entries)

    evidence_candidates: list[dict[str, str]] = []
    for m in materials:
        for b in m.get("blocks", [])[:3]:
            evidence_candidates.append(
                {
                    "element_id": f"EV-{len(evidence_candidates) + 1}",
                    "source_document_id": m["material_id"],
                    "locator": b["block_id"],
                    "verbatim_excerpt": b["text"][:200],
                }
            )

    has_issue = bool(parse_warnings or conflicts or cross_section_inconsistencies)
    return {
        "indexer_version": INDEXER_VERSION,
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:500],
        "output_contract": case_data.get("output_contract", {}),
        "status": "partial" if has_issue else "success",
        "observational_design_detected": observational_design,
        "materials": materials,
        "bib_entries": all_bib_entries,
        "fact_registry": global_facts,
        "locked_spans": locked_spans,
        "sections_signaled_in_materials": present_sections,
        "imrad_scaffold": imrad_scaffold,
        "section_metrics_summary": section_metrics_summary,
        "missing_study_elements": missing_study_elements,
        "evidence_candidates": evidence_candidates,
        "conflicts_and_gaps": {
            "conflicts": conflicts,
            "cross_section_inconsistencies": cross_section_inconsistencies,
            "parse_warnings": parse_warnings,
        },
        "stats": {
            "material_count": len(materials),
            "bib_entry_count": len(all_bib_entries),
            "number_anchor_count": len(global_facts["numbers_and_units"]),
            "doi_count": len(global_facts["dois"]),
            "conflict_count": len(conflicts) + len(cross_section_inconsistencies),
            "cross_section_inconsistency_count": len(cross_section_inconsistencies),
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
