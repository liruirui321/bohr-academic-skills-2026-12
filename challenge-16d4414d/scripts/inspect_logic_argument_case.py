#!/usr/bin/env python3
"""
Deterministic pre-flight inspector, sentence-level indexer, and cross-section
contradiction / promise-delivery pre-analyzer for Paper Logic & Argumentation
Review (challenge-16d4414d).
Python 3.9+ stdlib-only (optional PyMuPDF `fitz` / `pdftotext` fallback).
"""

from __future__ import annotations

import argparse
import csv
import importlib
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
    r"Results?|Discussion|Conclusion|Conclusions|Limitations?|References|Data Availability|"
    r"摘要|引言|背景|研究方法|材料与方法|结果|讨论|局限性|结论|参考文献)(?:\s*[:：]?.*)?)$",
    re.IGNORECASE,
)

SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])(?=[^\s])")
HYPHEN_BREAK_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")

INTRO_PROMISE_RE = re.compile(
    r"\b(we\s+(?:also\s+|further\s+)?(?:aim|investigate|examine|test|evaluate|propose|assess|explore)|"
    r"our\s+(?:goal|aim|objective)|hypothesi[sz]e|research\s+question|H[1-9]\b|objective\s+is|"
    r"longitudinal|subgroup|ablation|follow-?up|sensitivity\s+analys(?:is|es))\b|"
    r"(本文(?:亦|还|拟|旨在|探讨|检验|评估)|本研究(?:旨在|假设|试图|考察|评估)|假设[1-9]|纵向|亚组|消融|随访)",
    re.IGNORECASE,
)

PROMISE_TOKEN_RE = re.compile(
    r"\b(H[1-9]|longitudinal|subgroup|ablation|follow-?up|mediation|moderation|sensitivity|"
    r"\d+-month|\d+-year|\d+-week|trajectory|trajectories|cross-validation|generalizability)\b|"
    r"(假设[1-9]|纵向|亚组|消融|随访|中介|调节|敏感性分析)",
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

THIRD_PARTY_VIEWPOINT_RE = re.compile(
    r"\b(et\s+al\.|according\s+to|previous\s+stud(?:y|ies)|prior\s+(?:work|stud(?:y|ies)|research)|"
    r"earlier\s+work|literature\s+(?:suggests?|reports?|shows?)|as\s+reported\s+by|"
    r"[A-Z][A-Za-z\-]+\s*\(\s*(?:19|20)\d{2}[a-z]?\s*\)\s*(?:argued|claimed|suggested|reported|found|showed|noted)|"
    r"\(\s*[A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-]+))?,\s*(?:19|20)\d{2}[a-z]?\s*\))\b|"
    r"\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]\s*(?:argued|claimed|suggested|reported|showed|found)|"
    r"(前人(?:认为|提出|指出)|既往研究(?:表明|认为|发现)|有学者(?:认为|指出)|文献报道|根据[^，。]{1,20}(?:研究|报道))",
    re.IGNORECASE,
)

LIMITATION_FUTURE_RE = re.compile(
    r"\b(limitation(?:s)?\b|a\s+caveat|caveats\b|future\s+(?:work|stud(?:y|ies)|research)|"
    r"warrants?\s+further\s+(?:investigation|study)|interpret(?:ed)?\s+with\s+caution|"
    r"cannot\s+rule\s+out|beyond\s+the\s+scope)\b|"
    r"(局限性|不足之处|未来研究|有待进一步(?:验证|探讨)|应谨慎解读)",
    re.IGNORECASE,
)

CONTROL_GROUP_RE = re.compile(
    r"\b(negative\s+control|positive\s+control|vehicle\s+control|sham(?:\s+group|\s+control)?|"
    r"placebo(?:\s+group|\s+control)?|mock(?:\s+control)?|control\s+group|untreated\s+control|"
    r"baseline\s+control|saline\s+vehicle)\b|"
    r"(阴性对照|阳性对照|安慰剂组?|假手术组?|空白对照|对照组中?)",
    re.IGNORECASE,
)

HYPOTHETICAL_RE = re.compile(
    r"\b(assuming\s+that|suppose\s+that|if\s+[^.]{1,50}\s+were|would\s+have\s+been|"
    r"hypothetical(?:ly)?|counterfactual(?:ly)?|in\s+a\s+thought\s+experiment|"
    r"in\s+the\s+absence\s+of)\b|"
    r"(假定|假设情形|若[^，。]{1,25}则|反事实)",
    re.IGNORECASE,
)

NON_SIG_RE = re.compile(
    r"\b(no\s+significant(?:\s+difference)?|not\s+(?:statistically\s+)?significant(?:ly)?|"
    r"non-?significant(?:ly)?|insignificant(?:ly)?|failed\s+to\s+reach\s+significance)\b|"
    r"(无显著(?:差异|变化|相关)?|未达显著|不显著)",
    re.IGNORECASE,
)
SIG_RE = re.compile(
    r"\b(statistically\s+significant(?:ly)?|significant(?:ly)?\s+(?:higher|lower|greater|increased|decreased|associated|different))\b|"
    r"(显著(?:升高|上升|增加|降低|下降|减少|差异|相关))",
    re.IGNORECASE,
)
POS_DIR_RE = re.compile(
    r"\b(increas(?:ed|es|ing)|higher|elevated|improved|upregulated|positively\s+associated)\b|"
    r"(升高|上升|增加|改善|上调|正相关)",
    re.IGNORECASE,
)
NEG_DIR_RE = re.compile(
    r"\b(decreas(?:ed|es|ing)|lower|reduced|worsened|declined|downregulated|negatively\s+associated)\b|"
    r"(降低|下降|减少|恶化|下调|负相关)",
    re.IGNORECASE,
)
DIRECTION_RE = re.compile(
    r"\b(increas(?:ed|es|ing)|decreas(?:ed|es|ing)|higher|lower|elevated|reduced|improved|worsened|"
    r"declined|no\s+significant\s+difference|non-?significant|significant(?:ly)?)\b|"
    r"(升高|上升|增加|降低|下降|减少|改善|恶化|无显著差异|显著)",
    re.IGNORECASE,
)

SAMPLE_N_RE = re.compile(r"\b[Nn]\s*=\s*(\d+(?:,\d{3})*)\b")
PERCENT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
PVAL_RE = re.compile(r"\b[Pp]\s*([<=>≤≥])\s*(0?\.\d+(?:[eE]-?\d+)?)\b")


def clean_pdf_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return HYPHEN_BREAK_RE.sub(r"\1\2", text)


def split_sentences(text: str) -> list[str]:
    normalized = re.sub(r"\s*\n\s*", " ", text.strip())
    parts = [s.strip() for s in SENT_SPLIT_RE.split(normalized) if s.strip()]
    return parts if parts else ([normalized] if normalized else [])


def _try_import_fitz() -> Any:
    try:
        return importlib.import_module("fitz")
    except Exception:
        return None


def _split_heading_and_body_blocks(page_txt: str) -> list[str]:
    """Split raw page text into paragraph blocks, isolating inline section headings."""
    raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", page_txt) if b.strip()]
    out: list[str] = []
    for blk in raw_blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        buf: list[str] = []
        for ln in lines:
            if len(ln) <= 120 and SECTION_RE.match(ln):
                if buf:
                    out.append("\n".join(buf))
                    buf = []
                out.append(ln)
            else:
                buf.append(ln)
        if buf:
            out.append("\n".join(buf))
    return out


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


def _extract_pdf_with_fitz(path: Path) -> tuple[list[str], int] | None:
    fitz_mod = _try_import_fitz()
    if fitz_mod is None:
        return None
    try:
        doc = fitz_mod.open(str(path))
        pages = [clean_pdf_text(page.get_text("text") or "") for page in doc]
        count = len(pages)
        doc.close()
        return pages, count
    except Exception:
        return None


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str, str]:
    pdftotext_bin = shutil.which("pdftotext")
    pdfinfo_bin = shutil.which("pdfinfo")
    declared_pages = 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        if info.returncode == 0:
            m = re.search(r"Pages:\s+(\d+)", info.stdout)
            if m:
                declared_pages = int(m.group(1))

    raw_pages: list[str] = []
    backend = "none"
    if pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, "-layout", str(path), "-"], capture_output=True, text=True, errors="replace", check=False)
        if proc.returncode == 0:
            raw_pages = [clean_pdf_text(p) for p in proc.stdout.split("\f")]
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            if declared_pages == 0:
                declared_pages = len(raw_pages)
            backend = "pdftotext"

    # Fallback or supplement via PyMuPDF (fitz) if pdftotext missing/failed or produced empty pages
    fitz_res = None
    if not raw_pages or any(len(re.sub(r"\s+", " ", p).strip()) < 30 for p in raw_pages):
        fitz_res = _extract_pdf_with_fitz(path)
        if fitz_res is not None:
            fitz_pages, fitz_count = fitz_res
            if not raw_pages:
                raw_pages = fitz_pages
                declared_pages = declared_pages or fitz_count
                backend = "pymupdf"
            else:
                replaced = False
                for idx in range(min(len(raw_pages), len(fitz_pages))):
                    if len(re.sub(r"\s+", " ", raw_pages[idx]).strip()) < 30 and len(re.sub(r"\s+", " ", fitz_pages[idx]).strip()) >= 30:
                        raw_pages[idx] = fitz_pages[idx]
                        replaced = True
                if replaced:
                    backend = "pdftotext+pymupdf"

    if not raw_pages:
        pages_missing = list(range(1, declared_pages + 1)) if declared_pages else [1]
        status = "pdf_extractor_missing" if not pdftotext_bin else "pdf_extract_failed"
        return [], declared_pages, pages_missing, status, backend

    records: list[dict[str, Any]] = []
    scanned_pages: list[int] = []
    for pno, page_txt in enumerate(raw_pages, start=1):
        cleaned = re.sub(r"\s+", " ", page_txt).strip()
        if len(cleaned) < 30:
            scanned_pages.append(pno)
        blocks = _split_heading_and_body_blocks(page_txt)
        for b_idx, blk in enumerate(blocks, start=1):
            records.append({"page": pno, "kind": "paragraph", "index": b_idx, "text": blk})

    if declared_pages > 0 and len(scanned_pages) >= declared_pages:
        status = "scanned_or_empty"
    elif scanned_pages:
        status = "partial_scanned"
    else:
        status = "ok"
    return records, declared_pages, scanned_pages, status, backend


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = clean_pdf_text(path.read_text(encoding="utf-8", errors="replace"))
    if path.suffix.lower() == ".csv":
        rows: list[dict[str, Any]] = []
        for idx, row in enumerate(csv.reader(raw.splitlines()), start=1):
            line = " | ".join(c.strip() for c in row)
            if line.strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    blocks = _split_heading_and_body_blocks(raw)
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate(blocks, start=1)]


def discover_input_dir(
    input_dir: Path | None,
    case_json: Path | None,
) -> tuple[Path, bool]:
    """Resolve input directory safely without unbounded cwd scanning.

    Order:
      1. Explicit --input-dir
      2. Derived from --case-json (case_json.parent)
      3. /input, /app/input, Path.cwd() / "input"
      4. Last resort: Path.cwd() with shallow_only=True (never rglob on cwd)
    """
    if input_dir is not None:
        return input_dir, False
    if case_json is not None:
        return case_json.parent, False
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            return cand, False
    return Path.cwd(), True


def resolve_inputs(
    case_json: Path | None,
    task_md: Path | None,
    input_dir: Path | None,
) -> tuple[Path | None, Path | None, Path, bool, list[str]]:
    notes: list[str] = []
    resolved_dir, is_cwd_fallback = discover_input_dir(input_dir, case_json)

    resolved_case = case_json
    if resolved_case is None:
        for d in (resolved_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input"):
            cand = d / "case.json"
            if cand.exists():
                resolved_case = cand
                break
    elif not resolved_case.exists():
        notes.append(f"specified case_json not found: {resolved_case}; continuing without case.json")
        resolved_case = None

    resolved_task = task_md
    if resolved_task is None:
        for d in (resolved_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input"):
            cand = d / "task.md"
            if cand.exists():
                resolved_task = cand
                break
    elif not resolved_task.exists():
        notes.append(f"specified task_md not found: {resolved_task}")
        resolved_task = None

    return resolved_case, resolved_task, resolved_dir, is_cwd_fallback, notes


def discover_materials(case_data: dict[str, Any], input_dir: Path, shallow_only: bool = False) -> list[Path]:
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

    skip_names = {
        "case.json", "task.md", "result.json", "inspection.json",
        "source_index.json", "audit_report.json", "SKILL.md", "README.md",
    }
    supported_suffixes = {".pdf", ".docx", ".txt", ".md", ".tex", ".bib", ".csv", ".json", ".tsv", ".xml"}
    if input_dir.exists() and input_dir.is_dir():
        iterator = sorted(input_dir.iterdir()) if shallow_only else sorted(input_dir.rglob("*"))
        for p in iterator:
            if p.is_file() and p.name not in skip_names and not p.name.startswith("."):
                if p.suffix.lower() in supported_suffixes or (not shallow_only and case_data):
                    add_candidate(p)
    return discovered


def classify_macro_section(section: str, kind: str) -> str:
    sec = section.lower()
    if kind.startswith("table_"):
        return "results"
    if "abstract" in sec or "摘要" in sec:
        return "abstract"
    if "intro" in sec or "background" in sec or "引言" in sec or "背景" in sec:
        return "introduction"
    if "method" in sec or "material" in sec or "研究方法" in sec or "材料与方法" in sec:
        return "methods"
    if "result" in sec or "table" in sec or "结果" in sec:
        return "results"
    if "limit" in sec or "局限" in sec:
        return "limitations"
    if "discuss" in sec or "conclu" in sec or "讨论" in sec or "结论" in sec:
        return "discussion"
    if "reference" in sec or "bibliograph" in sec or "参考文献" in sec:
        return "references"
    return "other"


def classify_guards(text: str) -> list[str]:
    guards: list[str] = []
    if THIRD_PARTY_VIEWPOINT_RE.search(text):
        guards.append("third_party_viewpoint")
    if LIMITATION_FUTURE_RE.search(text):
        guards.append("limitation_or_future_work")
    if CONTROL_GROUP_RE.search(text):
        guards.append("experimental_control")
    if HYPOTHETICAL_RE.search(text):
        guards.append("counterfactual_hypothetical")
    return guards


def analyze_cross_section_and_promises(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    methods_text = " ".join(
        ch["text"].lower()
        for ch in chunks
        if classify_macro_section(ch["section"], ch["kind"]) == "methods"
    )
    results_text = " ".join(
        ch["text"].lower()
        for ch in chunks
        if classify_macro_section(ch["section"], ch["kind"]) == "results"
    )

    unfulfilled: list[dict[str, Any]] = []
    for ch in chunks:
        macro = classify_macro_section(ch["section"], ch["kind"])
        if macro not in {"abstract", "introduction"}:
            continue
        guards = classify_guards(ch["text"])
        if "third_party_viewpoint" in guards:
            continue
        if not INTRO_PROMISE_RE.search(ch["text"]):
            continue
        tokens = [m.group(0) for m in PROMISE_TOKEN_RE.finditer(ch["text"])]
        unique_tokens = list(dict.fromkeys(t.lower() for t in tokens))
        if not unique_tokens:
            continue
        missing_methods = [t for t in unique_tokens if t not in methods_text] if methods_text else unique_tokens
        missing_results = [t for t in unique_tokens if t not in results_text] if results_text else unique_tokens
        if missing_results:
            unfulfilled.append(
                {
                    "locator": ch["locator"],
                    "section": ch["section"],
                    "text": ch["text"],
                    "promised_tokens": unique_tokens,
                    "missing_in_methods": missing_methods,
                    "missing_in_results": missing_results,
                    "status": "missing_in_methods_and_results" if missing_methods == missing_results else "missing_in_results",
                }
            )

    # Numeric, p-value, significance, and direction comparison across Abstract/Results/Discussion
    sec_n: dict[str, list[dict[str, Any]]] = {}
    sec_pct: dict[str, list[dict[str, Any]]] = {}
    sec_sig: dict[str, list[dict[str, Any]]] = {}
    sec_dir: dict[str, list[dict[str, Any]]] = {}

    for ch in chunks:
        macro = classify_macro_section(ch["section"], ch["kind"])
        if macro not in {"abstract", "methods", "results", "discussion"}:
            continue
        guards = classify_guards(ch["text"])
        if any(g in guards for g in ("third_party_viewpoint", "experimental_control", "counterfactual_hypothetical")):
            continue
        txt = ch["text"]
        for m in SAMPLE_N_RE.finditer(txt):
            sec_n.setdefault(macro, []).append({"value": m.group(1).replace(",", ""), "locator": ch["locator"], "text": txt[:200]})
        for m in PERCENT_RE.finditer(txt):
            sec_pct.setdefault(macro, []).append({"value": m.group(1), "locator": ch["locator"], "text": txt[:200]})

        if NON_SIG_RE.search(txt):
            sec_sig.setdefault(macro, []).append({"polarity": "non_significant", "locator": ch["locator"], "text": txt[:200]})
        elif SIG_RE.search(txt):
            sec_sig.setdefault(macro, []).append({"polarity": "significant", "locator": ch["locator"], "text": txt[:200]})
        else:
            for pm in PVAL_RE.finditer(txt):
                op, val_s = pm.group(1), pm.group(2)
                try:
                    val = float(val_s)
                except ValueError:
                    continue
                pol = "non_significant" if (op in {">", ">=", "≥"} and val >= 0.05) or (op == "=" and val > 0.05) else (
                    "significant" if (op in {"<", "<=", "≤"} and val <= 0.05) or (op == "=" and val < 0.05) else ""
                )
                if pol:
                    sec_sig.setdefault(macro, []).append({"polarity": pol, "locator": ch["locator"], "text": txt[:200]})

        has_pos = bool(POS_DIR_RE.search(txt))
        has_neg = bool(NEG_DIR_RE.search(txt))
        if has_pos and not has_neg:
            sec_dir.setdefault(macro, []).append({"direction": "increase", "locator": ch["locator"], "text": txt[:200]})
        elif has_neg and not has_pos:
            sec_dir.setdefault(macro, []).append({"direction": "decrease", "locator": ch["locator"], "text": txt[:200]})

    diffs: list[dict[str, Any]] = []

    # Sample size diffs across Abstract/Methods vs Results/Discussion
    ref_n_secs = [s for s in ("abstract", "methods") if sec_n.get(s)]
    tgt_n_secs = [s for s in ("results", "discussion") if sec_n.get(s)]
    for rs in ref_n_secs:
        r_vals = {x["value"] for x in sec_n[rs]}
        for ts in tgt_n_secs:
            t_vals = {x["value"] for x in sec_n[ts]}
            if r_vals and t_vals and r_vals.isdisjoint(t_vals):
                diffs.append(
                    {
                        "diff_type": "sample_size_mismatch",
                        "sections": [rs, ts],
                        "left": sec_n[rs][0],
                        "right": sec_n[ts][0],
                    }
                )

    # Percentage diffs when Abstract/Discussion cites a % absent from Results
    if sec_pct.get("results"):
        res_pcts = {x["value"] for x in sec_pct["results"]}
        for cmp_sec in ("abstract", "discussion"):
            for item in sec_pct.get(cmp_sec, []):
                if item["value"] not in res_pcts:
                    diffs.append(
                        {
                            "diff_type": "percentage_mismatch",
                            "sections": [cmp_sec, "results"],
                            "left": item,
                            "right": sec_pct["results"][0],
                        }
                    )
                    break

    # Significance polarity diffs between Results and Abstract/Discussion
    res_sigs = {x["polarity"] for x in sec_sig.get("results", [])}
    if len(res_sigs) == 1:
        res_pol = next(iter(res_sigs))
        for cmp_sec in ("abstract", "discussion"):
            for item in sec_sig.get(cmp_sec, []):
                if item["polarity"] != res_pol:
                    diffs.append(
                        {
                            "diff_type": "significance_polarity_conflict",
                            "sections": [cmp_sec, "results"],
                            "left": item,
                            "right": sec_sig["results"][0],
                        }
                    )
                    break

    # Direction polarity diffs between Results and Abstract/Discussion
    res_dirs = {x["direction"] for x in sec_dir.get("results", [])}
    if len(res_dirs) == 1:
        r_dir = next(iter(res_dirs))
        for cmp_sec in ("abstract", "discussion"):
            for item in sec_dir.get(cmp_sec, []):
                if item["direction"] != r_dir:
                    diffs.append(
                        {
                            "diff_type": "direction_polarity_conflict",
                            "sections": [cmp_sec, "results"],
                            "left": item,
                            "right": sec_dir["results"][0],
                        }
                    )
                    break

    return {
        "unfulfilled_promises_candidates": unfulfilled[:25],
        "cross_section_numeric_and_polarity_diffs": diffs[:25],
    }


def inspect_case(
    case_json_path: Path | None,
    task_md_path: Path | None,
    input_dir: Path | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    resolved_case, resolved_task, base_dir, is_cwd_fallback, discovery_notes = resolve_inputs(
        case_json_path, task_md_path, input_dir
    )

    case_data: dict[str, Any] = {}
    case_json_status = "missing"
    if resolved_case is not None and resolved_case.exists():
        try:
            loaded = json.loads(resolved_case.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
                case_json_status = "ok"
            else:
                case_json_status = "invalid_non_object"
                discovery_notes.append(f"case.json is not a JSON object: {resolved_case}")
        except Exception as exc:
            case_json_status = f"invalid_json:{exc}"
            discovery_notes.append(f"failed to parse case.json ({resolved_case}): {exc}")

    task_text = (
        resolved_task.read_text(encoding="utf-8", errors="replace")
        if resolved_task and resolved_task.exists()
        else ""
    )

    materials = discover_materials(case_data, base_dir, shallow_only=is_cwd_fallback)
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
        backend = "stdlib"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status, backend = extract_pdf_pages(mpath)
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
            lines = rec["text"].splitlines()
            first_line = lines[0].strip() if lines else ""
            body_text = rec["text"]
            if len(first_line) <= 120 and SECTION_RE.match(first_line):
                current_section = re.sub(r"^#{1,4}\s*", "", first_line).strip()
                if current_section not in sections_seen:
                    sections_seen.append(current_section)
                if len(lines) == 1:
                    continue
                body_text = "\n".join(lines[1:])
            if current_section not in sections_seen:
                sections_seen.append(current_section)

            sents = split_sentences(body_text)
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
                "extraction_backend": backend,
                "sentence_count": sum(1 for c in chunks if c["file"] == rel),
            }
        )

    intro_promises: list[dict[str, str]] = []
    causal_cues: list[dict[str, str]] = []
    observational_cues: list[dict[str, str]] = []
    guard_cues: list[dict[str, Any]] = []
    direction_by_section: dict[str, list[dict[str, str]]] = {}

    for ch in chunks:
        txt = ch["text"]
        macro = classify_macro_section(ch["section"], ch["kind"])
        if macro in {"abstract", "introduction"} and INTRO_PROMISE_RE.search(txt):
            intro_promises.append({"locator": ch["locator"], "text": txt})
        if CAUSAL_VERB_RE.search(txt):
            causal_cues.append({"locator": ch["locator"], "section": ch["section"], "text": txt})
        if OBSERVATIONAL_DESIGN_RE.search(txt):
            observational_cues.append({"locator": ch["locator"], "section": ch["section"], "text": txt})
        gtypes = classify_guards(txt)
        if gtypes:
            guard_cues.append(
                {
                    "locator": ch["locator"],
                    "section": ch["section"],
                    "guard_types": gtypes,
                    "text": txt,
                }
            )
        if DIRECTION_RE.search(txt):
            direction_by_section.setdefault(ch["section"], []).append({"locator": ch["locator"], "text": txt[:200]})

    cross_section = analyze_cross_section_and_promises(chunks)

    inspection = {
        "case_id": case_data.get("case_id", ""),
        "case_json_status": case_json_status,
        "resolved_input_dir": str(base_dir),
        "discovery_notes": discovery_notes,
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
        "expanded_attribution_control_guards": guard_cues[:50],
        "unfulfilled_promises_candidates": cross_section["unfulfilled_promises_candidates"],
        "cross_section_numeric_and_polarity_diffs": cross_section["cross_section_numeric_and_polarity_diffs"],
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
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--index-out", type=Path, default=None)
    args = parser.parse_args()

    out_path = args.out
    if out_path is None:
        out_path = Path("/app/work/inspection.json") if Path("/app").exists() else Path("./work/inspection.json")

    inspection, source_index = inspect_case(args.case_json, args.task_md, args.input_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
    idx_path = args.index_out or (out_path.parent / "source_index.json")
    idx_path.write_text(json.dumps(source_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[INSPECT_OK] case_id={inspection['case_id']} case_json={inspection['case_json_status']} "
        f"files={inspection['coverage_inventory']['materials_count']} sentences={inspection['coverage_inventory']['total_sentences']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
