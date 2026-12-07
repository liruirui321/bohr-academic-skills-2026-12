#!/usr/bin/env python3
"""
Deterministic pre-flight & domain-expert inspector for Citation & Fact Verification (challenge-cbe96f01).
Python 3.9+ stdlib (optional fitz / pdftotext for PDF). Performs atomic claim-to-evidence
decomposition, numeric/unit/statistical-direction parity checks, scope-inflation detection,
author-year misattribution, retraction/preprint/secondary-laundering screening, cross-section
numeric reconciliation, and academic norm auditing.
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
    r"Results?|Discussion|Conclusion|Conclusions|References|Bibliography|Acknowledgments?|Data Availability|"
    r"Code Availability|Ethics|Conflict of Interest|Competing Interests|Funding|Table\s+\d+|Figure\s+\d+|"
    r"摘要|引言|背景|方法|材料与方法|结果|讨论|结论|参考文献|致谢|数据可用性|代码可用性|伦理声明|利益冲突).*)$",
    re.IGNORECASE,
)

BRACKET_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
AUTHOR_YEAR_RE = re.compile(
    r"\(([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-]+|and\s+[A-Z][A-Za-z\-]+))?,\s*(?:19|20)\d{2}[a-z]?)\)"
)
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})[a-z]?\b")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
PREPRINT_RE = re.compile(r"\b(bioRxiv|medRxiv|arXiv|Research\s+Square|SSRN)\b|预印本", re.IGNORECASE)
RETRACTION_RE = re.compile(r"\b(RETRACTED|Retraction|Withdrawn)\b|撤稿|撤回", re.IGNORECASE)
ERRATUM_RE = re.compile(r"\b(Erratum|Corrigendum|Correction)\b|勘误|更正", re.IGNORECASE)
SECONDARY_REVIEW_RE = re.compile(r"\b(review|textbook|meta-analysis|handbook)\b|综述|教科书", re.IGNORECASE)
LAUNDERING_RE = re.compile(
    r"\b(?:as\s+cited\s+in|cited\s+by|as\s+reviewed\s+in|reviewed\s+in|quoted\s+by|quoted\s+in|apud|"
    r"according\s+to\s+\[?\d+\]?\s+citing|via\s+\[\d+\])\b|转引自|据[^，。]{1,20}综述",
    re.IGNORECASE,
)

SAMPLE_NUM_RE = re.compile(r"\b[Nn]\s*=\s*\d+(?:,\d{3})*\b|\b\d+(?:\.\d+)?\s*%|\bp\s*[<=>]\s*0?\.\d+", re.IGNORECASE)
PCT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*%")
PVAL_RE = re.compile(r"\bp\s*([<=>])\s*(0?\.\d+)\b", re.IGNORECASE)
SAMPLE_SIZE_RE = re.compile(r"\b[Nn]\s*=\s*(\d+(?:,\d{3})*)\b")
NUM_UNIT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(mg/kg|ug/kg|μg/kg|ng/ml|mg/dl|mmol/l|mm|cm|nm|ms|s|min|h|hours?|days?|weeks?|months?|years?|fold|x)\b",
    re.IGNORECASE,
)

POS_DIR_RE = re.compile(
    r"\b(increas(?:e|ed|es|ing)|improv(?:e|ed|es|ing)|elevat(?:e|ed|es|ing)|enhanc(?:e|ed|es|ing)|"
    r"promot(?:e|ed|es|ing)|higher|greater|positive\s+correlation|positively\s+associated|"
    r"significant(?:ly)?\s+(?:higher|greater|increased|improved|reduced|cure|cures|effective))\b|"
    r"显著(?:提高|增加|改善|升高)|正相关|有效治疗|治愈",
    re.IGNORECASE,
)
NEG_DIR_RE = re.compile(
    r"\b(decreas(?:e|ed|es|ing)|reduc(?:e|ed|es|ing)|lower(?:ed|s|ing)?|inhibit(?:ed|s|ing)?|"
    r"declin(?:e|ed|es|ing)|worsen(?:ed|s|ing)?|suppress(?:ed|es|ing)?|negative\s+correlation|"
    r"negatively\s+associated|adverse)\b|降低|减少|抑制|下降|负相关|恶化",
    re.IGNORECASE,
)
NULL_DIR_RE = re.compile(
    r"\b(no\s+significant\s+(?:difference|effect|association|change|benefit)|not\s+significant(?:ly)?|"
    r"non-significant|failed\s+to\s+(?:show|improve|reduce|reach\s+significance)|did\s+not\s+(?:differ|improve|reduce)|"
    r"null\s+effect|no\s+effect|ns)\b|无显著差异|未见明显|未达到统计学意义",
    re.IGNORECASE,
)

IN_VITRO_RE = re.compile(r"\b(in\s+vitro|cell\s+culture|cell\s+line|hela|hek293|assay|petri)\b|体外|细胞实验", re.IGNORECASE)
ANIMAL_RE = re.compile(r"\b(mouse|mice|murine|rat|rats|rodent|zebrafish|preclinical|animal\s+model)\b|小鼠|大鼠|动物模型", re.IGNORECASE)
SUBGROUP_RE = re.compile(r"\b(subgroup|sub-analysis|post-hoc|male-only|female-only|pilot\s+cohort)\b|亚组|预实验", re.IGNORECASE)
HUMAN_CLINICAL_RE = re.compile(
    r"\b(patients?|clinical\s+(?:cure|efficacy|trial|benefit|outcome)|elderly|humans?|in\s+humans|general\s+population|all\s+patients)\b|"
    r"患者|临床(?:疗效|治愈)|人群|人体",
    re.IGNORECASE,
)
CAUSAL_RE = re.compile(r"\b(proves?|causes?|demonstrates?\s+causation|universally|always)\b|证明了|导致|普遍", re.IGNORECASE)

NORMS_PATTERNS = {
    "ethics_irb": re.compile(r"\b(ethics|IRB|institutional\s+review|helsinki|informed\s+consent|iacuc)\b|伦理|知情同意", re.IGNORECASE),
    "coi": re.compile(r"\b(conflict\s+of\s+interest|competing\s+interests|disclose|no\s+conflicts?)\b|利益冲突", re.IGNORECASE),
    "data_availability": re.compile(r"\b(data\s+availability|available\s+from|zenodo|figshare|geo\s+accession|dryad)\b|数据可用", re.IGNORECASE),
    "code_availability": re.compile(r"\b(code\s+availability|github\.com|gitlab\.com|source\s+code\s+available)\b|代码可用", re.IGNORECASE),
    "funding": re.compile(r"\b(funding|grant|supported\s+by|national\s+science)\b|基金|资助", re.IGNORECASE),
}

STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "were", "was", "are", "have", "has",
    "been", "their", "they", "which", "into", "than", "also", "such", "these", "those", "study",
    "studies", "results", "showed", "found", "reported", "prior", "using", "based", "among",
}


def expand_bracket_nums(spec: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*,\s*", spec.strip()):
        if re.match(r"^\d+\s*[-–]\s*\d+$", part):
            a_s, b_s = re.split(r"\s*[-–]\s*", part)
            a, b = int(a_s), int(b_s)
            if 0 < a <= b and (b - a) <= 50:
                nums.extend(range(a, b + 1))
        elif part.isdigit():
            nums.append(int(part))
    return nums


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def content_tokens(text: str) -> set[str]:
    toks = re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", (text or "").lower())
    return {t for t in toks if t not in STOPWORDS}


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
            if re.search(r"Encrypted:\s*yes", info.stdout, re.I):
                return [], declared_pages, list(range(1, max(declared_pages, 1) + 1)), "encrypted"

    raw_pages: list[str] = []
    used_extractor = False
    if pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, "-layout", str(path), "-"], capture_output=True, text=True, errors="replace", check=False)
        if proc.returncode == 0:
            used_extractor = True
            raw_pages = proc.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]

    if not used_extractor:
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(path))
            if doc.needs_pass:
                return [], len(doc), list(range(1, len(doc) + 1)), "encrypted"
            declared_pages = len(doc)
            raw_pages = [page.get_text("text") for page in doc]
            used_extractor = True
        except Exception:
            return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], "pdf_extractor_missing"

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
    elif declared_pages == 0:
        status = "scanned_or_empty"
        scanned_pages = [1]
    elif scanned_pages:
        status = "partial_scanned"
    else:
        status = "ok"
    return records, declared_pages, scanned_pages, status


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    suf = path.suffix.lower()
    if suf in (".csv", ".tsv"):
        delim = "\t" if suf == ".tsv" else ","
        rows: list[dict[str, Any]] = []
        reader = csv.reader(raw.splitlines(), delimiter=delim)
        for idx, row in enumerate(reader, start=1):
            line = " | ".join(cell.strip() for cell in row)
            if line.strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    if suf == ".jsonl":
        recs = []
        for idx, line in enumerate(raw.splitlines(), start=1):
            if line.strip():
                recs.append({"page": None, "kind": "jsonl_record", "index": idx, "text": line.strip()})
        return recs
    if suf == ".bib":
        entries = [e.strip() for e in re.split(r"(?m)^(?=@)", raw) if e.strip()]
        return [{"page": None, "kind": "bib_entry", "index": i, "text": e} for i, e in enumerate(entries, start=1)]
    if suf == ".ris":
        entries = [e.strip() for e in re.split(r"\nER\s*-\s*", raw) if e.strip()]
        return [{"page": None, "kind": "ris_entry", "index": i, "text": e} for i, e in enumerate(entries, start=1)]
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

    for key in ("materials", "files", "documents", "references", "manuscript", "input_files"):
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


def classify_source_tier(text: str) -> str:
    if RETRACTION_RE.search(text):
        return "retracted"
    if ERRATUM_RE.search(text):
        return "erratum"
    if PREPRINT_RE.search(text):
        return "preprint"
    if SECONDARY_REVIEW_RE.search(text):
        return "secondary_review"
    return "primary"


def parse_references_and_sources(chunks: list[dict[str, Any]]) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    refs_map: dict[str, str] = {}
    ref_entries: dict[str, dict[str, Any]] = {}

    def register_entry(rid: str, text: str, ch: dict[str, Any], is_evidence_source: bool) -> None:
        years = YEAR_RE.findall(text)
        author_m = re.match(r"^(?:\[\d+\]|\d+\.)?\s*([A-Z][A-Za-z\-]+)", text)
        doi_m = DOI_RE.search(text)
        tier = classify_source_tier(text)
        if rid not in ref_entries:
            ref_entries[rid] = {
                "ref_id": rid,
                "raw_text": text,
                "authors": author_m.group(1) if author_m else "",
                "year": years[0] if years else "",
                "doi": doi_m.group(0).rstrip(".,;)") if doi_m else "",
                "source_tier": tier,
                "source_file": ch["file"],
                "locator": ch["locator"],
                "evidence_text": text if is_evidence_source else "",
                "evidence_locator": ch["locator"] if is_evidence_source else "",
                "evidence_file": ch["file"] if is_evidence_source else "",
            }
        else:
            ent = ref_entries[rid]
            if is_evidence_source:
                ent["evidence_text"] = (ent["evidence_text"] + "\n" + text).strip()
                ent["evidence_locator"] = ent["evidence_locator"] or ch["locator"]
                ent["evidence_file"] = ent["evidence_file"] or ch["file"]
            if tier in ("retracted", "erratum", "preprint"):
                ent["source_tier"] = tier
            if not ent["year"] and years:
                ent["year"] = years[0]
            if not ent["authors"] and author_m:
                ent["authors"] = author_m.group(1)

    for ch in chunks:
        sec_low = ch["section"].lower()
        fname_low = ch["file"].lower()
        is_ref_sec = "reference" in sec_low or "bibliography" in sec_low or "参考文献" in ch["section"]
        is_source_file = any(k in fname_low for k in ("source", "evidence", "excerpt", "ref", "bib", "corpus"))
        if not (is_ref_sec or is_source_file):
            continue

        if ch["kind"] == "ris_entry":
            ref_id_m = re.search(r"^(?:ID)\s*-\s*(.+)$", ch["text"], re.M)
            ti_m = re.search(r"^(?:TI|T1)\s*-\s*(.+)$", ch["text"], re.M)
            au_ms = re.findall(r"^(?:AU|A1)\s*-\s*(.+)$", ch["text"], re.M)
            yr_m = re.search(r"^(?:PY|Y1)\s*-\s*(\d{4})", ch["text"], re.M)
            n1_m = re.search(r"^(?:N1|AB)\s*-\s*(.+)$", ch["text"], re.M)
            rid = ref_id_m.group(1).strip() if ref_id_m else f"ris_{ch['index']}"
            refs_map[rid] = ch["text"]
            ref_entries[rid] = {
                "ref_id": rid,
                "bib_key": rid,
                "raw_text": ch["text"],
                "authors": "; ".join(a.strip() for a in au_ms),
                "year": yr_m.group(1) if yr_m else "",
                "title": ti_m.group(1).strip() if ti_m else "",
                "doi": (DOI_RE.search(ch["text"]).group(0).rstrip(".,;)") if DOI_RE.search(ch["text"]) else ""),
                "source_tier": classify_source_tier(ch["text"]),
                "source_file": ch["file"],
                "locator": ch["locator"],
                "evidence_text": n1_m.group(1).strip() if n1_m else (ch["text"] if is_source_file else ""),
                "evidence_locator": ch["locator"],
                "evidence_file": ch["file"],
            }
            continue

        if ch["kind"] == "bib_entry":
            km = re.match(r"@\w+\s*\{\s*([^,\s]+)", ch["text"])
            key = km.group(1) if km else f"bib_{ch['index']}"
            refs_map[key] = ch["text"]
            title_m = re.search(r"title\s*=\s*[\{\"]([^\}\"]+)", ch["text"], re.I)
            author_m = re.search(r"author\s*=\s*[\{\"]([^\}\"]+)", ch["text"], re.I)
            year_m = re.search(r"year\s*=\s*[\{\"]?(\d{4})", ch["text"], re.I)
            note_m = re.search(r"(?:note|status|excerpt|finding)\s*=\s*[\{\"]([^\}\"]+)", ch["text"], re.I)
            num_m = re.search(r"(?:ref_id|id)\s*=\s*[\{\"]([^\}\"]+)", ch["text"], re.I)
            rid = num_m.group(1) if num_m else key
            ref_entries[rid] = {
                "ref_id": rid,
                "bib_key": key,
                "raw_text": ch["text"],
                "authors": author_m.group(1).strip() if author_m else "",
                "year": year_m.group(1) if year_m else "",
                "title": title_m.group(1).strip() if title_m else "",
                "doi": (DOI_RE.search(ch["text"]).group(0).rstrip(".,;)") if DOI_RE.search(ch["text"]) else ""),
                "source_tier": classify_source_tier(ch["text"]),
                "source_file": ch["file"],
                "locator": ch["locator"],
                "evidence_text": note_m.group(1).strip() if note_m else (ch["text"] if "source" in fname_low else ""),
                "evidence_locator": ch["locator"],
                "evidence_file": ch["file"],
            }
            continue

        for line in ch["text"].splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            m = re.match(r"^\[(\d+)\]\s+(.+)$", line_s) or re.match(r"^(\d+)\.\s+(.+)$", line_s)
            if m:
                rid, body = m.group(1), m.group(2).strip()
                refs_map[rid] = body
                # Detect if this is an evidence-bearing source excerpt vs bare bibliography line
                has_finding_text = (
                    is_source_file
                    and any(k in fname_low for k in ("source", "evidence", "excerpt"))
                    and not body.lower().startswith("no full text")
                ) or bool(re.search(r"(?:excerpt|finding|abstract|result|reported|observed|showed):", line_s, re.I))
                register_entry(rid, body, ch, is_evidence_source=has_finding_text)
            elif is_source_file and ("source" in fname_low or "evidence" in fname_low) and re.search(r"ref_id|citation", line_s, re.I):
                m2 = re.search(r"(\d+)", line_s)
                if m2:
                    register_entry(m2.group(1), line_s, ch, is_evidence_source=True)
            elif line_s.startswith("@"):
                rid = f"bib_{len(refs_map)+1}"
                refs_map[rid] = line_s
                register_entry(rid, line_s, ch, is_evidence_source=False)

    # Only treat single-entry standalone chunks (without multiple [N] lines) as whole-chunk evidence
    for ch in chunks:
        fname_low = ch["file"].lower()
        if any(k in fname_low for k in ("source", "evidence", "excerpt")):
            lines = [ln.strip() for ln in ch["text"].splitlines() if ln.strip()]
            num_prefixed = sum(1 for ln in lines if re.match(r"^(?:#{1,4}\s*)?\[(\d+)\]", ln))
            if num_prefixed <= 1:
                m = re.match(r"^(?:#{1,4}\s*)?\[(\d+)\]\s*(.+)", ch["text"], re.DOTALL)
                if m and not re.search(r"not\s+provided|unavailable|missing\s+full\s*text", m.group(2), re.I):
                    rid = m.group(1)
                    body_txt = m.group(2).strip()
                    if rid not in ref_entries or body_txt not in ref_entries[rid].get("evidence_text", ""):
                        register_entry(rid, body_txt, ch, is_evidence_source=True)

    return refs_map, ref_entries


def infer_direction(text: str) -> str:
    if NULL_DIR_RE.search(text):
        return "null_no_effect"
    pos = bool(POS_DIR_RE.search(text))
    neg = bool(NEG_DIR_RE.search(text))
    if pos and not neg:
        return "positive_increase"
    if neg and not pos:
        return "negative_decrease"
    return "neutral"


NEGATED_HUMAN_RE = re.compile(r"\b(?:no|not|without|non-?)\s+(?:human|clinical|patients?)\b(?:\s+were\s+enrolled|\s+enrolled)?", re.I)


def infer_scope(text: str, is_source: bool = False) -> str:
    cleaned = NEGATED_HUMAN_RE.sub("", text)
    has_human = bool(HUMAN_CLINICAL_RE.search(cleaned) or CAUSAL_RE.search(cleaned))
    if not is_source and has_human:
        return "human_clinical_or_causal"
    if IN_VITRO_RE.search(cleaned):
        return "in_vitro"
    if ANIMAL_RE.search(cleaned):
        return "animal_preclinical"
    if SUBGROUP_RE.search(cleaned):
        return "subgroup_or_pilot"
    if has_human:
        return "human_clinical_or_causal"
    return "general"


def extract_numbers_profile(text: str) -> dict[str, Any]:
    return {
        "percentages": [float(x) for x in PCT_RE.findall(text)],
        "p_values": [(op, float(val)) for op, val in PVAL_RE.findall(text)],
        "sample_sizes": [int(x.replace(",", "")) for x in SAMPLE_SIZE_RE.findall(text)],
        "num_units": [(float(n), u.lower()) for n, u in NUM_UNIT_RE.findall(text)],
    }


def split_sentences(text: str) -> list[str]:
    sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+|\n+", text) if s.strip()]
    return [s for s in sents if len(s) >= 12]


def analyze_claims_and_parity(
    chunks: list[dict[str, Any]],
    ref_entries: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    atomic_claims: list[dict[str, Any]] = []
    alignments: list[dict[str, Any]] = []
    cid_counter = 0

    for ch in chunks:
        sec_low = ch["section"].lower()
        fname_low = ch["file"].lower()
        if "reference" in sec_low or "bibliography" in sec_low or "参考文献" in ch["section"]:
            continue
        if any(k in fname_low for k in ("source", "evidence", "excerpt", ".bib", ".ris")):
            continue

        for sent in split_sentences(ch["text"]):
            bracket_refs = []
            for m in BRACKET_CITE_RE.finditer(sent):
                bracket_refs.extend([str(n) for n in expand_bracket_nums(m.group(1))])
            ay_refs = [m.group(1) for m in AUTHOR_YEAR_RE.finditer(sent)]
            has_quant = bool(SAMPLE_NUM_RE.search(sent) or NUM_UNIT_RE.search(sent))
            if not (bracket_refs or ay_refs or has_quant):
                continue

            refs_to_check: list[tuple[str, str]] = [("numeric", r) for r in bracket_refs] + [("author_year", r) for r in ay_refs]
            seen_rk: set[tuple[str, str]] = set()
            refs_to_check = [x for x in refs_to_check if not (x in seen_rk or seen_rk.add(x))]
            if not refs_to_check:
                refs_to_check = [("uncited", "NONE")]

            for rkind, rval in refs_to_check:
                cid_counter += 1
                claim_id = f"CLM-{cid_counter:03d}"
                num_prof = extract_numbers_profile(sent)
                direction = infer_direction(sent)
                scope = infer_scope(sent)
                laundering = bool(LAUNDERING_RE.search(sent))
                claim_rec = {
                    "claim_id": claim_id,
                    "locator": ch["locator"],
                    "file": ch["file"],
                    "section": ch["section"],
                    "page": ch["page"],
                    "paragraph": ch["index"],
                    "sentence": sent,
                    "ref_kind": rkind,
                    "cited_ref": rval,
                    "numbers": num_prof,
                    "direction_polarity": direction,
                    "scope_level": scope,
                    "laundering_cue": laundering,
                }
                atomic_claims.append(claim_rec)

                if rkind == "uncited":
                    continue

                # Match reference entry
                matched_ent: dict[str, Any] | None = None
                misattribution_issue = ""
                if rkind == "numeric":
                    matched_ent = ref_entries.get(rval)
                elif rkind == "author_year":
                    am = re.match(r"([A-Z][A-Za-z\-]+)", rval)
                    ym = YEAR_RE.search(rval)
                    c_auth = am.group(1).lower() if am else ""
                    c_year = ym.group(1) if ym else ""
                    for ent in ref_entries.values():
                        if c_auth and c_auth in (ent.get("authors", "") + " " + ent.get("raw_text", "")).lower():
                            matched_ent = ent
                            if c_year and ent.get("year") and c_year != ent["year"]:
                                misattribution_issue = f"Author-year mismatch: in-text cites ({rval}) but bibliography lists year {ent['year']}."
                            break

                parity_flags: list[str] = []
                basis_parts: list[str] = []
                verdict = "unable_to_determine"
                vstatus = "pending_review"
                category = "insufficient_evidence"
                severity = "minor"

                if matched_ent is None:
                    parity_flags.append("orphan_missing_reference")
                    basis_parts.append(f"Cited reference {rval!r} is absent from the bibliography/reference list.")
                    verdict = "unsupported"
                    vstatus = "verified_defect"
                    category = "factual_error" if rkind == "numeric" else "insufficient_evidence"
                    severity = "major"
                else:
                    if misattribution_issue:
                        parity_flags.append("citation_misattribution")
                        basis_parts.append(misattribution_issue)

                    tier = matched_ent.get("source_tier", "primary")
                    if tier == "retracted" and not RETRACTION_RE.search(sent):
                        parity_flags.append("retracted_source_cited")
                        basis_parts.append(f"Cited source [{rval}] carries a RETRACTED/Withdrawn notice.")
                    elif tier == "preprint" and scope == "human_clinical_or_causal" and not PREPRINT_RE.search(sent):
                        parity_flags.append("preprint_cited_as_settled")
                        basis_parts.append(f"Cited source [{rval}] is an unreviewed preprint presented as settled clinical fact.")
                    elif tier == "erratum":
                        parity_flags.append("erratum_notice")
                        basis_parts.append(f"Cited source [{rval}] carries an Erratum/Corrigendum notice.")

                    ref_laundering = (tier == "secondary_review" and (has_quant or direction != "neutral")) or bool(
                        re.search(
                            rf"(?:as\s+cited\s+in|cited\s+by|as\s+reviewed\s+in|reviewed\s+in|quoted\s+by|quoted\s+in|apud|via)\s*(?:\[{re.escape(rval)}\]|\({re.escape(rval)}\))",
                            sent,
                            re.I,
                        )
                    )
                    if ref_laundering:
                        parity_flags.append("secondary_citation_laundering")
                        basis_parts.append(f"Claim relies on secondary citation/review ([{rval}]) without verifying the primary study.")

                    ev_txt = matched_ent.get("evidence_text", "").strip()
                    if ev_txt:
                        c_toks = content_tokens(sent)
                        e_toks = content_tokens(ev_txt)
                        overlap = len(c_toks & e_toks) / max(len(c_toks), 1)
                        src_prof = extract_numbers_profile(ev_txt)
                        src_dir = infer_direction(ev_txt)
                        src_scope = infer_scope(ev_txt, is_source=True)

                        # Direction flip check
                        if (
                            (direction == "positive_increase" and src_dir in ("negative_decrease", "null_no_effect"))
                            or (direction == "negative_decrease" and src_dir in ("positive_increase", "null_no_effect"))
                            or (direction == "null_no_effect" and src_dir in ("positive_increase", "negative_decrease"))
                        ):
                            parity_flags.append("direction_flip")
                            basis_parts.append(f"Statistical/effect direction flipped: claim implies {direction} whereas source states {src_dir}.")

                        # Percentage mismatch
                        if num_prof["percentages"] and src_prof["percentages"]:
                            if not any(abs(a - b) <= 0.2 for a in num_prof["percentages"] for b in src_prof["percentages"]):
                                parity_flags.append("numeric_pct_mismatch")
                                basis_parts.append(f"Percentage mismatch: claim reports {num_prof['percentages']}% vs source {src_prof['percentages']}%.")

                        # P-value significance mismatch
                        if num_prof["p_values"] and src_prof["p_values"]:
                            c_sig = any((op in ("<", "=") and val <= 0.05) for op, val in num_prof["p_values"])
                            s_nonsig = any((op in ("=", ">") and val > 0.05) for op, val in src_prof["p_values"])
                            if c_sig and s_nonsig:
                                parity_flags.append("pvalue_significance_mismatch")
                                basis_parts.append(f"P-value contradiction: claim states {num_prof['p_values']} vs source {src_prof['p_values']}.")

                        # Unit mismatch (same number or measurement with different unit)
                        if num_prof["num_units"] and src_prof["num_units"]:
                            c_units = {u for _, u in num_prof["num_units"]}
                            s_units = {u for _, u in src_prof["num_units"]}
                            if c_units != s_units:
                                parity_flags.append("unit_mismatch")
                                basis_parts.append(f"Unit mismatch: claim uses {sorted(c_units)} vs source {sorted(s_units)}.")

                        # Scope inflation check
                        if src_scope in ("in_vitro", "animal_preclinical", "subgroup_or_pilot") and scope == "human_clinical_or_causal":
                            parity_flags.append("scope_inflation")
                            basis_parts.append(f"Scope inflation: source evidence is {src_scope} while claim generalizes to {scope}.")

                        # Decide verdict
                        if any(f in parity_flags for f in ("retracted_source_cited", "direction_flip", "numeric_pct_mismatch", "pvalue_significance_mismatch", "unit_mismatch")):
                            verdict = "unsupported"
                            vstatus = "verified_defect"
                            category = "factual_error"
                            severity = "critical" if ("retracted_source_cited" in parity_flags or "direction_flip" in parity_flags or "pvalue_significance_mismatch" in parity_flags) else "major"
                        elif any(f in parity_flags for f in ("scope_inflation", "secondary_citation_laundering", "preprint_cited_as_settled", "citation_misattribution")):
                            verdict = "partial_support" if "citation_misattribution" not in parity_flags else "unsupported"
                            vstatus = "verified_defect"
                            category = "factual_error" if "citation_misattribution" in parity_flags else "insufficient_evidence"
                            severity = "major"
                        elif overlap >= 0.12 or not parity_flags:
                            verdict = "full_support"
                            vstatus = "passed"
                            category = "passed"
                            severity = "info"
                            basis_parts.append("Provided source excerpt aligns in entity, numeric values, direction, and scope.")
                    else:
                        # No full text excerpt provided locally
                        if any(f in parity_flags for f in ("retracted_source_cited", "citation_misattribution")):
                            verdict = "unsupported"
                            vstatus = "verified_defect"
                            category = "factual_error"
                            severity = "critical" if "retracted_source_cited" in parity_flags else "minor"
                        elif "secondary_citation_laundering" in parity_flags or "preprint_cited_as_settled" in parity_flags:
                            verdict = "partial_support"
                            vstatus = "verified_defect"
                            category = "insufficient_evidence"
                            severity = "major"
                        else:
                            verdict = "unable_to_determine"
                            vstatus = "pending_review"
                            category = "insufficient_evidence"
                            severity = "minor"
                            basis_parts.append(f"Full text of reference [{rval}] is not provided in /input/; marked pending_review.")

                alignments.append({
                    "claim_id": claim_id,
                    "cited_ref": rval,
                    "ref_kind": rkind,
                    "locator": ch["locator"],
                    "file": ch["file"],
                    "section": ch["section"],
                    "page": ch["page"],
                    "paragraph": ch["index"],
                    "sentence": sent,
                    "matched_ref_locator": matched_ent.get("evidence_locator") or matched_ent.get("locator") if matched_ent else "",
                    "matched_ref_file": matched_ent.get("evidence_file") or matched_ent.get("source_file") if matched_ent else "",
                    "matched_ref_excerpt": (matched_ent.get("evidence_text") or matched_ent.get("raw_text") or "")[:300] if matched_ent else "",
                    "parity_flags": parity_flags,
                    "suggested_verdict": verdict,
                    "verification_status": vstatus,
                    "category": category,
                    "severity": severity,
                    "judgment_basis": " ".join(basis_parts).strip(),
                })

    return atomic_claims, alignments


def detect_cross_section_numeric_conflicts(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sample_mentions: list[dict[str, Any]] = []
    pval_mentions: list[dict[str, Any]] = []
    for ch in chunks:
        sec_low = ch["section"].lower()
        fname_low = ch["file"].lower()
        if "reference" in sec_low or "bibliography" in sec_low or any(k in fname_low for k in ("source", "evidence", ".bib", ".ris")):
            continue
        for sent in split_sentences(ch["text"]):
            for m in SAMPLE_SIZE_RE.finditer(sent):
                val = int(m.group(1).replace(",", ""))
                if val >= 5:
                    sample_mentions.append({"section": ch["section"], "locator": ch["locator"], "file": ch["file"], "page": ch["page"], "paragraph": ch["index"], "val": val, "quote": sent})
            for op, pval in PVAL_RE.findall(sent):
                pval_mentions.append({"section": ch["section"], "locator": ch["locator"], "file": ch["file"], "page": ch["page"], "paragraph": ch["index"], "op": op, "val": float(pval), "quote": sent})

    conflicts: list[dict[str, Any]] = []
    # Check primary total N contradiction (e.g. Abstract vs Methods/Results/Table)
    abs_n = [m for m in sample_mentions if "abstract" in m["section"].lower() or "摘要" in m["section"]]
    meth_n = [m for m in sample_mentions if any(k in m["section"].lower() for k in ("method", "result", "table", "方法", "结果"))]
    if abs_n and meth_n:
        a0 = abs_n[0]
        for m0 in meth_n:
            if a0["val"] != m0["val"] and "subgroup" not in m0["quote"].lower() and "arm" not in m0["quote"].lower():
                conflicts.append({
                    "conflict_type": "sample_size_contradiction",
                    "locator_a": a0["locator"],
                    "quote_a": a0["quote"],
                    "locator_b": m0["locator"],
                    "quote_b": m0["quote"],
                    "file": m0["file"],
                    "section": m0["section"],
                    "page": m0["page"],
                    "paragraph": m0["paragraph"],
                    "detail": f"Abstract reports N={a0['val']} whereas {m0['section']} reports n={m0['val']} without reconciliation.",
                })
                break

    # Check p-value significance flip across sections (e.g. Abstract/Results p<0.05 or p=0.01 vs Table p>0.05)
    sig_p = [p for p in pval_mentions if p["op"] in ("<", "=") and p["val"] <= 0.05]
    nonsig_p = [p for p in pval_mentions if p["op"] in ("=", ">") and p["val"] > 0.05]
    if sig_p and nonsig_p:
        s0, n0 = sig_p[0], nonsig_p[0]
        if s0["section"] != n0["section"]:
            conflicts.append({
                "conflict_type": "statistical_significance_contradiction",
                "locator_a": s0["locator"],
                "quote_a": s0["quote"],
                "locator_b": n0["locator"],
                "quote_b": n0["quote"],
                "file": n0["file"],
                "section": n0["section"],
                "page": n0["page"],
                "paragraph": n0["paragraph"],
                "detail": f"{s0['section']} claims significant p{s0['op']}{s0['val']} while {n0['section']} reports p{n0['op']}{n0['val']}.",
            })
    return conflicts


def audit_academic_norms(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    found: dict[str, list[dict[str, str]]] = {k: [] for k in NORMS_PATTERNS}
    for ch in chunks:
        if any(k in ch["file"].lower() for k in ("source", "evidence", ".bib", ".ris")):
            continue
        for key, pat in NORMS_PATTERNS.items():
            if pat.search(ch["text"]):
                found[key].append({"locator": ch["locator"], "file": ch["file"], "section": ch["section"], "quote": ch["text"][:220]})
    missing = [k for k, v in found.items() if not v]
    return {"found": found, "missing_norms": missing}


def inspect_case(case_json_path: Path, task_md_path: Path | None, input_dir: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    base_dir = input_dir or case_json_path.parent
    if task_md_path is None and (base_dir / "task.md").exists():
        task_md_path = base_dir / "task.md"
    task_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path and task_md_path.exists() else ""

    materials = discover_materials(case_data, base_dir)
    files_meta: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    scanned_warnings: list[str] = []

    for mpath in materials:
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf = mpath.suffix.lower()
        max_pages = None
        scanned_pages: list[int] = []
        ext_status = "ok"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status = extract_pdf_pages(mpath)
            if ext_status != "ok":
                scanned_warnings.append(f"{rel}: {ext_status} (scanned_pages={scanned_pages})")
        elif suf == ".docx":
            recs = extract_docx_text(mpath)
        elif suf in {".txt", ".md", ".tex", ".bib", ".ris", ".csv", ".json", ".jsonl", ".tsv", ".xml"}:
            recs = extract_plain_records(mpath)
        else:
            recs = []
            ext_status = f"unsupported_binary_or_format:{suf}"
            scanned_warnings.append(f"{rel}: {ext_status}")

        current_section = "Document"
        for rec in recs:
            first_line = rec["text"].splitlines()[0].strip() if rec["text"] else ""
            if len(first_line) <= 120 and SECTION_RE.match(first_line):
                current_section = re.sub(r"^#{1,4}\s*", "", first_line).strip()
            page_tag = f"P{rec['page']}" if rec["page"] is not None else "P-"
            loc = f"{rel}#{page_tag}:Sec:{current_section}:{rec['kind']}{rec['index']}"
            chunks.append({
                "locator": loc,
                "file": rel,
                "page": rec["page"],
                "section": current_section,
                "kind": rec["kind"],
                "index": rec["index"],
                "text": rec["text"],
            })
        files_meta.append({
            "file": rel,
            "suffix": suf,
            "bytes": mpath.stat().st_size,
            "max_pages": max_pages,
            "scanned_pages": scanned_pages,
            "extraction_status": ext_status,
            "chunk_count": sum(1 for c in chunks if c["file"] == rel),
        })

    refs_map, ref_entries = parse_references_and_sources(chunks)
    cited_nums: set[int] = set()
    author_year_cites: list[dict[str, str]] = []
    dois_found: set[str] = set()
    reliability_cues: list[dict[str, str]] = []
    numeric_by_section: dict[str, list[dict[str, str]]] = {}
    norms_cues: list[dict[str, str]] = []

    for ch in chunks:
        sec_low = ch["section"].lower()
        is_ref_sec = "reference" in sec_low or "bibliography" in sec_low or "参考文献" in ch["section"]
        if not is_ref_sec and not any(k in ch["file"].lower() for k in ("source", "evidence", ".bib", ".ris")):
            for m in BRACKET_CITE_RE.finditer(ch["text"]):
                for num in expand_bracket_nums(m.group(1)):
                    cited_nums.add(num)
            for m in AUTHOR_YEAR_RE.finditer(ch["text"]):
                author_year_cites.append({"locator": ch["locator"], "citation": m.group(1)})
        for m in DOI_RE.finditer(ch["text"]):
            dois_found.add(m.group(0).rstrip(".,;)"))
        for pat in (PREPRINT_RE, RETRACTION_RE, ERRATUM_RE):
            for m in pat.finditer(ch["text"]):
                reliability_cues.append({"locator": ch["locator"], "signal": m.group(0), "excerpt": ch["text"][:220]})
        nums = SAMPLE_NUM_RE.findall(ch["text"])
        if nums:
            numeric_by_section.setdefault(ch["section"], []).append({"locator": ch["locator"], "tokens": ", ".join(nums[:12])})
        if any(p.search(ch["text"]) for p in NORMS_PATTERNS.values()):
            norms_cues.append({"locator": ch["locator"], "section": ch["section"], "excerpt": ch["text"][:200]})

    defined_ref_nums = {int(k) for k in refs_map if k.isdigit()}
    orphan_citations = sorted(cited_nums - defined_ref_nums) if defined_ref_nums else sorted(cited_nums)
    uncited_references = sorted(defined_ref_nums - cited_nums)

    atomic_claims, alignments = analyze_claims_and_parity(chunks, ref_entries)
    cross_conflicts = detect_cross_section_numeric_conflicts(chunks)
    norms_audit = audit_academic_norms(chunks)

    has_incomplete = bool(scanned_warnings) or len(files_meta) == 0
    has_pending = any(a["suggested_verdict"] == "unable_to_determine" for a in alignments)
    rec_status = {
        "code": "partial" if (has_incomplete or has_pending) else "success",
        "reason": (
            "Incomplete extraction or unprovided external reference texts require pending_review."
            if (has_incomplete or has_pending)
            else "All local materials readable and all cited claims verified against provided sources."
        ),
    }

    inspection = {
        "case_id": case_data.get("case_id", ""),
        "task_excerpt": task_text[:1000],
        "output_contract": case_data.get("output_contract", {}),
        "review_facets": case_data.get("review_facets", []),
        "materials_count": len(files_meta),
        "files": files_meta,
        "extraction_warnings": scanned_warnings,
        "has_incomplete_extraction": has_incomplete,
        "citation_audit": {
            "in_text_numeric_citations": sorted(cited_nums),
            "defined_reference_numbers": sorted(defined_ref_nums),
            "orphan_numeric_citations": orphan_citations,
            "uncited_references": uncited_references,
            "author_year_citations_count": len(author_year_cites),
            "author_year_citations_sample": author_year_cites[:25],
            "dois_detected": sorted(dois_found),
            "references_count": len(refs_map),
        },
        "source_reliability_cues": reliability_cues[:40],
        "numeric_mentions_by_section": numeric_by_section,
        "norms_cues": norms_cues[:25],
        "atomic_claims": atomic_claims,
        "citation_claim_alignments": alignments,
        "cross_section_numeric_conflicts": cross_conflicts,
        "norms_audit": norms_audit,
        "recommended_status": rec_status,
        "status": rec_status["code"],
    }
    source_index = {
        "case_id": case_data.get("case_id", ""),
        "files": files_meta,
        "references": refs_map,
        "reference_entries": ref_entries,
        "chunks": chunks,
    }
    return inspection, source_index


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspector for citation & fact verification cases.")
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
    print(f"[INSPECT_OK] case_id={inspection['case_id']} files={inspection['materials_count']} chunks={len(source_index['chunks'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
