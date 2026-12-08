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
AUTHOR_YEAR_RE = re.compile(r"\(([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\-]+|and\s+[A-Z][A-Za-z\-]+))?,\s*(?:19|20)\d{2}[a-z]?)\)")
NARRATIVE_AY_RE = re.compile(r"\b([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?)\s*\(((?:19|20)\d{2}[a-z]?)\)")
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
SAMPLE_NUM_RE = re.compile(r"\b[Nn]\s*=\s*\d+(?:,\d{3})*\b|[+-]?\b\d+(?:\.\d+)?\s*%|\bp\s*[<=>]\s*0?\.\d+", re.IGNORECASE)
PCT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*%")
PVAL_RE = re.compile(r"\bp\s*([<=>])\s*(0?\.\d+)\b", re.IGNORECASE)
SAMPLE_SIZE_RE = re.compile(r"\b[Nn]\s*=\s*(\d+(?:,\d{3})*)\b")
NUM_UNIT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(mg/kg|ug/kg|μg/kg|ng/ml|mg/dl|ug/ml|mg/l|mmol/l|mm|um|μm|nm|cm|ms|s|min|h|hours?|days?|weeks?|months?|years?|fold|x|mpa|kpa|u/l)\b",
    re.IGNORECASE,
)
STAT_METRIC_RE = re.compile(r"\b(SD|SEM|IQR|HR|RR|OR)\b")
NEGATION_TOKEN_RE = re.compile(
    r"\b(?:not|no|never|neither|nor|without|failed\s+to|did\s+not|does\s+not|cannot|unable\s+to|absent|undetected|unobserved|unaffected|unchanged)\b|"
    r"未|无|没有|未见|未能|并非|不含|缺乏",
    re.IGNORECASE,
)
CONDITION_CLAUSE_RE = re.compile(
    r"(?:\b(?:only\s+(?:at|in|when|under|if|for|with|among|above|below)|exclusively\s+(?:in|at|for)|restricted\s+to|solely\s+(?:in|at|when)|provided\s+that|unless|except\s+(?:in|for|when))\b\s*([^.;!?]+)|"
    r"(?:仅在|只在|限于|前提是|除非)([^。；！？]+))",
    re.IGNORECASE,
)
OBS_SOURCE_RE = re.compile(r"\b(?:observational|cross-sectional|retrospective|case-control|correlational|associated\s+with|correlation)\b|相关性|回顾性|横断面|观察性", re.IGNORECASE)
CAUSAL_CLAIM_RE = re.compile(r"\b(?:proves?|causes?|caused|causal|drives?|induces?|determines?|prevents?|cures?)\b|证明了|导致|引起|决定|治愈", re.IGNORECASE)
NARROW_POP_RE = re.compile(r"\b(?:healthy\s+volunteers?|pilot\s+cohort|postmenopausal\s+women|pediatric|elderly|male-only|female-only|single-center)\b|健康志愿者|绝经后|儿童|老年", re.IGNORECASE)
BROAD_POP_RE = re.compile(r"\b(?:all\s+patients|general\s+population|all\s+adults|universally|every\s+patient)\b|所有患者|普通人群|普遍适用于", re.IGNORECASE)
POS_DIR_RE = re.compile(
    r"\b(increas(?:e|ed|es|ing)|improv(?:e|ed|es|ing)|elevat(?:e|ed|es|ing)|enhanc(?:e|ed|es|ing)|"
    r"promot(?:e|ed|es|ing)|higher|greater|positive\s+correlation|positively\s+associated|"
    r"significant(?:ly)?\s+(?:higher|greater|increased|improved|reduced|cure|cures|effective))\b|显著(?:提高|增加|改善|升高)|正相关|有效治疗|治愈",
    re.IGNORECASE,
)
NEG_DIR_RE = re.compile(
    r"\b(decreas(?:e|ed|es|ing)|reduc(?:e|ed|es|ing)|lower(?:ed|s|ing)?|inhibit(?:ed|s|ing)?|"
    r"declin(?:e|ed|es|ing)|worsen(?:ed|s|ing)?|suppress(?:ed|es|ing)?|negative\s+correlation|negatively\s+associated|adverse)\b|降低|减少|抑制|下降|负相关|恶化",
    re.IGNORECASE,
)
NULL_DIR_RE = re.compile(
    r"\b(no\s+significant\s+(?:difference|effect|association|change|benefit)|not\s+significant(?:ly)?|"
    r"non-significant|failed\s+to\s+(?:show|improve|reduce|reach\s+significance)|did\s+not\s+(?:differ|improve|reduce)|null\s+effect|no\s+effect|ns)\b|无显著差异|未见明显|未达到统计学意义",
    re.IGNORECASE,
)
IN_VITRO_RE = re.compile(r"\b(in\s+vitro|cell\s+culture|cell\s+line|hela|hek293|assay|petri)\b|体外|细胞实验", re.IGNORECASE)
ANIMAL_RE = re.compile(r"\b(mouse|mice|murine|rat|rats|rodent|zebrafish|preclinical|animal\s+model)\b|小鼠|大鼠|动物模型", re.IGNORECASE)
SUBGROUP_RE = re.compile(r"\b(subgroup|sub-analysis|post-hoc|male-only|female-only|pilot\s+cohort)\b|亚组|预实验", re.IGNORECASE)
HUMAN_CLINICAL_RE = re.compile(r"\b(patients?|clinical\s+(?:cure|efficacy|trial|benefit|outcome)|elderly|humans?|in\s+humans|general\s+population|all\s+patients)\b|患者|临床(?:疗效|治愈)|人群|人体", re.IGNORECASE)
CAUSAL_RE = re.compile(r"\b(proves?|causes?|demonstrates?\s+causation|universally|always)\b|证明了|导致|普遍", re.IGNORECASE)
NEGATED_HUMAN_RE = re.compile(r"\b(?:no|not|without|non-?)\s+(?:human|clinical|patients?)\b(?:\s+were\s+enrolled|\s+enrolled)?", re.I)
ABBREV_DOT_RE = re.compile(r"\b(et\s+al|e\.g|i\.e|Fig|Eq|vs|Dr|Prof|Ref|No|Vol|pp?|ca)\.(?=\s)|\b([A-Z])\.(?=\s+[A-Z])", re.I)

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
TIER_RANK = {"retracted": 4, "erratum": 3, "preprint": 2, "secondary_review": 1, "primary": 0}
SOURCE_FILE_HINTS = ("source", "evidence", "excerpt", "ref", "bib", "corpus")


def expand_bracket_nums(spec: str) -> list[int]:
    nums: list[int] = []
    for part in re.split(r"\s*,\s*", spec.strip()):
        if re.match(r"^\d+\s*[-–]\s*\d+$", part):
            a, b = (int(x) for x in re.split(r"\s*[-–]\s*", part))
            if 0 < a <= b and (b - a) <= 50:
                nums.extend(range(a, b + 1))
        elif part.isdigit():
            nums.append(int(part))
    return nums


def content_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", (text or "").lower()) if t not in STOPWORDS}


def _extract_doi(text: str) -> str:
    m = DOI_RE.search(text or "")
    return m.group(0).rstrip(".,;)") if m else ""


def extract_docx_text(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" in names and (body := ET.fromstring(zf.read("word/document.xml")).find(f"{w_ns}body")) is not None:
            para_idx = table_idx = 0
            for child in list(body):
                if child.tag == f"{w_ns}p":
                    if (txt := "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()):
                        para_idx += 1
                        records.append({"page": None, "kind": "paragraph", "index": para_idx, "text": txt})
                elif child.tag == f"{w_ns}tbl":
                    table_idx += 1
                    rows = [
                        " | ".join("".join(t.text or "" for t in tc.iter(f"{w_ns}t")).strip() for tc in tr.findall(f".//{w_ns}tc"))
                        for tr in child.findall(f".//{w_ns}tr")
                    ]
                    rows = [r for r in rows if r.replace("|", "").strip()]
                    if rows:
                        records.append({"page": None, "kind": f"table_{table_idx}", "index": table_idx, "text": "\n".join(rows)})
        for extra_xml, kind in (("word/footnotes.xml", "footnote"), ("word/comments.xml", "comment")):
            if extra_xml in names:
                idx = 0
                for p in ET.fromstring(zf.read(extra_xml)).iter(f"{w_ns}p"):
                    if (txt := "".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip()):
                        idx += 1
                        records.append({"page": None, "kind": kind, "index": idx, "text": txt})
    return records


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str]:
    pdftotext_bin, pdfinfo_bin = shutil.which("pdftotext"), shutil.which("pdfinfo")
    declared_pages = 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        if info.returncode == 0:
            if (m := re.search(r"Pages:\s+(\d+)", info.stdout)):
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
            declared_pages, raw_pages = len(doc), [page.get_text("text") for page in doc]
        except Exception:
            return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], "pdf_extractor_missing"

    declared_pages = declared_pages or len(raw_pages)
    records, scanned_pages = [], []
    for pno, page_txt in enumerate(raw_pages, start=1):
        if len(re.sub(r"\s+", " ", page_txt).strip()) < 30:
            scanned_pages.append(pno)
        for b_idx, blk in enumerate((b.strip() for b in re.split(r"\n\s*\n", page_txt) if b.strip()), start=1):
            records.append({"page": pno, "kind": "paragraph", "index": b_idx, "text": blk})

    if declared_pages == 0:
        status, scanned_pages = "scanned_or_empty", [1]
    elif len(scanned_pages) >= declared_pages:
        status = "scanned_or_empty"
    else:
        status = "partial_scanned" if scanned_pages else "ok"
    return records, declared_pages, scanned_pages, status


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw, suf = path.read_text(encoding="utf-8", errors="replace"), path.suffix.lower()
    if suf in (".csv", ".tsv"):
        rows = []
        for idx, row in enumerate(csv.reader(raw.splitlines(), delimiter="\t" if suf == ".tsv" else ","), start=1):
            if (line := " | ".join(cell.strip() for cell in row)).strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    if suf == ".jsonl":
        recs = []
        for idx, line in enumerate(raw.splitlines(), start=1):
            if (s := line.strip()):
                try:
                    s = json.dumps(json.loads(s), ensure_ascii=False)
                except json.JSONDecodeError:
                    pass
                recs.append({"page": None, "kind": "jsonl_record", "index": idx, "text": s})
        return recs
    if suf == ".bib":
        return [{"page": None, "kind": "bib_entry", "index": i, "text": e} for i, e in enumerate((x.strip() for x in re.split(r"(?m)^(?=@)", raw) if x.strip()), start=1)]
    if suf == ".ris":
        return [{"page": None, "kind": "ris_entry", "index": i, "text": e} for i, e in enumerate((x.strip() for x in re.split(r"\nER\s*-\s*", raw) if x.strip()), start=1)]
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate((x.strip() for x in re.split(r"\n\s*\n", raw) if x.strip()), start=1)]


def discover_materials(case_data: dict[str, Any], input_dir: Path) -> list[Path]:
    discovered, seen = [], set()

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
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.name not in {"case.json", "task.md"} and not p.name.startswith("."):
            add_candidate(p)
    return discovered


def classify_source_tier(text: str) -> str:
    if RETRACTION_RE.search(text):
        return "retracted"
    if ERRATUM_RE.search(text):
        return "erratum"
    if PREPRINT_RE.search(text):
        return "preprint"
    return "secondary_review" if SECONDARY_REVIEW_RE.search(text) else "primary"


def _ay_key(ent: dict[str, Any]) -> tuple[str, str] | None:
    au = (ent.get("authors") or "").split(";")[0].split(",")[0].strip().lower()
    au_m = re.match(r"([a-z\-]+)", au)
    return (au_m.group(1), ent["year"]) if au_m and ent.get("year") else None


def parse_references_and_sources(chunks: list[dict[str, Any]]) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    refs_map: dict[str, str] = {}
    ref_entries: dict[str, dict[str, Any]] = {}

    def merge_entry(rid: str, raw_text: str, ch: dict[str, Any], authors: str = "", year: str = "", title: str = "", doi: str = "", tier: str = "primary", evidence_text: str = "", bib_key: str = "") -> None:
        if rid not in ref_entries:
            ref_entries[rid] = {
                "ref_id": rid, "bib_key": bib_key or rid, "raw_text": raw_text,
                "authors": authors, "year": year, "title": title, "doi": doi, "source_tier": tier,
                "source_file": ch["file"], "locator": ch["locator"],
                "evidence_text": evidence_text,
                "evidence_locator": ch["locator"] if evidence_text else "",
                "evidence_file": ch["file"] if evidence_text else "",
            }
            return
        ent = ref_entries[rid]
        if evidence_text and evidence_text not in ent.get("evidence_text", ""):
            ent["evidence_text"] = (ent.get("evidence_text", "") + "\n" + evidence_text).strip()
            ent["evidence_locator"] = ent.get("evidence_locator") or ch["locator"]
            ent["evidence_file"] = ent.get("evidence_file") or ch["file"]
        if TIER_RANK.get(tier, 0) > TIER_RANK.get(ent.get("source_tier", "primary"), 0):
            ent["source_tier"] = tier
        for k, v in (("authors", authors), ("year", year), ("title", title), ("doi", doi), ("bib_key", bib_key)):
            if v and not ent.get(k):
                ent[k] = v

    def register_entry(rid: str, text: str, ch: dict[str, Any], is_evidence_source: bool) -> None:
        years = YEAR_RE.findall(text)
        author_m = re.match(r"^(?:\[\d+\]|\d+\.)?\s*([A-Z][A-Za-z\-]+)", text)
        merge_entry(rid, text, ch, authors=author_m.group(1) if author_m else "", year=years[0] if years else "", doi=_extract_doi(text), tier=classify_source_tier(text), evidence_text=text if is_evidence_source else "")

    for ch in chunks:
        sec_low, fname_low = ch["section"].lower(), ch["file"].lower()
        is_ref_sec = "reference" in sec_low or "bibliography" in sec_low or "参考文献" in ch["section"]
        is_source_file = any(k in fname_low for k in SOURCE_FILE_HINTS)
        if not (is_ref_sec or is_source_file):
            continue

        if ch["kind"] == "ris_entry":
            txt = ch["text"]
            rid = m.group(1).strip() if (m := re.search(r"^(?:ID)\s*-\s*(.+)$", txt, re.M)) else f"ris_{ch['index']}"
            refs_map[rid] = txt
            n1_m = re.search(r"^(?:N1|AB)\s*-\s*(.+)$", txt, re.M)
            merge_entry(
                rid, txt, ch, bib_key=rid,
                authors="; ".join(a.strip() for a in re.findall(r"^(?:AU|A1)\s*-\s*(.+)$", txt, re.M)),
                year=ym.group(1) if (ym := re.search(r"^(?:PY|Y1)\s*-\s*(\d{4})", txt, re.M)) else "",
                title=tm.group(1).strip() if (tm := re.search(r"^(?:TI|T1)\s*-\s*(.+)$", txt, re.M)) else "",
                doi=_extract_doi(txt), tier=classify_source_tier(txt),
                evidence_text=n1_m.group(1).strip() if n1_m else (txt if is_source_file else ""),
            )
            continue

        if ch["kind"] == "bib_entry":
            txt = ch["text"]
            key = km.group(1) if (km := re.match(r"@\w+\s*\{\s*([^,\s]+)", txt)) else f"bib_{ch['index']}"
            refs_map[key] = txt
            rid = nm.group(1) if (nm := re.search(r"(?:ref_id|id)\s*=\s*[\{\"]([^\}\"]+)", txt, re.I)) else key
            note_m = re.search(r"(?:note|status|excerpt|finding)\s*=\s*[\{\"]([^\}\"]+)", txt, re.I)
            merge_entry(
                rid, txt, ch, bib_key=key,
                authors=am.group(1).strip() if (am := re.search(r"author\s*=\s*[\{\"]([^\}\"]+)", txt, re.I)) else "",
                year=ym.group(1) if (ym := re.search(r"year\s*=\s*[\{\"]?(\d{4})", txt, re.I)) else "",
                title=tm.group(1).strip() if (tm := re.search(r"title\s*=\s*[\{\"]([^\}\"]+)", txt, re.I)) else "",
                doi=_extract_doi(txt), tier=classify_source_tier(txt),
                evidence_text=note_m.group(1).strip() if note_m else (txt if "source" in fname_low else ""),
            )
            continue

        if ch["kind"] == "jsonl_record":
            try:
                obj = json.loads(ch["text"])
            except json.JSONDecodeError:
                obj = None
            if isinstance(obj, dict):
                rid = str(obj.get("ref_id") or obj.get("id") or f"jsonl_{ch['index']}")
                cit = str(obj.get("citation") or obj.get("authors") or "")
                st_raw = str(obj.get("status") or obj.get("tier") or "")
                ex = str(obj.get("excerpt") or obj.get("text") or obj.get("finding") or "")
                combined = f"{cit} {st_raw} {ex}".strip()
                refs_map[rid] = combined
                years = YEAR_RE.findall(cit)
                au_m = re.match(r"([A-Z][A-Za-z\-]+)", cit)
                ev_use = ex if (ex and not re.search(r"not\s+provided|unavailable", ex, re.I)) else ""
                merge_entry(
                    rid, combined, ch, authors=au_m.group(1) if au_m else "", year=years[0] if years else "",
                    doi=str(obj.get("doi") or "") or _extract_doi(f"{cit} {ex}"),
                    tier=classify_source_tier(f"{st_raw} {ex}"), evidence_text=ev_use,
                )
                continue

        for line in ch["text"].splitlines():
            if not (line_s := line.strip()):
                continue
            if (m := re.match(r"^\[(\d+)\]\s+(.+)$", line_s) or re.match(r"^(\d+)\.\s+(.+)$", line_s)):
                rid, body = m.group(1), m.group(2).strip()
                refs_map[rid] = body
                has_finding_text = (is_source_file and any(k in fname_low for k in ("source", "evidence", "excerpt")) and not body.lower().startswith("no full text")) or bool(re.search(r"(?:excerpt|finding|abstract|result|reported|observed|showed):", line_s, re.I))
                register_entry(rid, body, ch, is_evidence_source=has_finding_text)
            elif is_source_file and ("source" in fname_low or "evidence" in fname_low) and re.search(r"ref_id|citation", line_s, re.I):
                if (m2 := re.search(r"(\d+)", line_s)):
                    register_entry(m2.group(1), line_s, ch, is_evidence_source=True)
            elif line_s.startswith("@"):
                rid = f"bib_{len(refs_map)+1}"
                refs_map[rid] = line_s
                register_entry(rid, line_s, ch, is_evidence_source=False)

    for ch in chunks:
        if any(k in ch["file"].lower() for k in ("source", "evidence", "excerpt")):
            lines = [ln.strip() for ln in ch["text"].splitlines() if ln.strip()]
            if sum(1 for ln in lines if re.match(r"^(?:#{1,4}\s*)?\[(\d+)\]", ln)) <= 1:
                if (m := re.match(r"^(?:#{1,4}\s*)?\[(\d+)\]\s*(.+)", ch["text"], re.DOTALL)) and not re.search(r"not\s+provided|unavailable|missing\s+full\s*text", m.group(2), re.I):
                    rid, body_txt = m.group(1), m.group(2).strip()
                    if rid not in ref_entries or body_txt not in ref_entries[rid].get("evidence_text", ""):
                        register_entry(rid, body_txt, ch, is_evidence_source=True)

    bad_dois: dict[str, tuple[str, str]] = {}
    bad_ay: dict[tuple[str, str], tuple[str, str]] = {}
    for ent in ref_entries.values():
        if (t := ent.get("source_tier", "primary")) in ("retracted", "erratum"):
            note_ex = ent.get("evidence_text", "")
            if ent.get("doi"):
                bad_dois[ent["doi"].lower()] = (t, note_ex)
            if (ay := _ay_key(ent)):
                bad_ay[ay] = (t, note_ex)
    for ent in ref_entries.values():
        hit = bad_dois.get((ent.get("doi") or "").lower()) or (bad_ay.get(ay) if (ay := _ay_key(ent)) else None)
        if hit:
            t, note_ex = hit
            if TIER_RANK.get(t, 0) > TIER_RANK.get(ent.get("source_tier", "primary"), 0):
                ent["source_tier"] = t
            if note_ex and note_ex not in ent.get("evidence_text", ""):
                ent["evidence_text"] = (ent.get("evidence_text", "") + "\n" + note_ex).strip()
    return refs_map, ref_entries


def infer_direction(text: str) -> str:
    if NULL_DIR_RE.search(text):
        return "null_no_effect"
    pos, neg = bool(POS_DIR_RE.search(text)), bool(NEG_DIR_RE.search(text))
    if pos != neg:
        return "positive_increase" if pos else "negative_decrease"
    signed = PCT_RE.findall(text)
    has_pos, has_neg = any(s.startswith("+") for s in signed), any(s.startswith("-") for s in signed)
    if has_pos != has_neg:
        return "positive_increase" if has_pos else "negative_decrease"
    return "neutral"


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
    return "human_clinical_or_causal" if has_human else "general"


def extract_numbers_profile(text: str) -> dict[str, Any]:
    return {
        "percentages": [float(x) for x in PCT_RE.findall(text)],
        "signed_pcts": PCT_RE.findall(text),
        "p_values": [(op, float(val)) for op, val in PVAL_RE.findall(text)],
        "sample_sizes": [int(x.replace(",", "")) for x in SAMPLE_SIZE_RE.findall(text)],
        "num_units": [(float(n), u.lower()) for n, u in NUM_UNIT_RE.findall(text)],
        "stat_metrics": STAT_METRIC_RE.findall(text),
    }


def split_sentences(text: str) -> list[str]:
    protected = ABBREV_DOT_RE.sub(lambda m: (m.group(1) or m.group(2)) + "<DOT>", text)
    return [s for s in (x.replace("<DOT>", ".").strip() for x in re.split(r"(?<=[.!?。！？])\s+|\n+", protected)) if len(s) >= 12]


def _check_ay_mismatch(au_q: str, yr_q: str, label: str, rval: str, matched_ent: dict[str, Any], adj: bool) -> str:
    ent_blob = (matched_ent.get("authors", "") + " " + matched_ent.get("raw_text", "")).lower()
    ent_year = str(matched_ent.get("year") or "")
    has_ev = bool(matched_ent.get("evidence_text", "").strip())
    if au_q and au_q not in ent_blob:
        verb = "in-text cites" if adj else "sentence attributes claim to"
        prep = "but" if adj else "whereas"
        return f"Citation misattribution: {verb} ({label}) [{rval}] {prep} [{rval}] belongs to {matched_ent.get('authors', 'another author')}."
    if has_ev and ent_year and yr_q and yr_q != ent_year:
        if adj:
            return f"Citation misattribution: in-text cites ({label}) [{rval}] but [{rval}] is published in {ent_year}."
        return f"Citation misattribution: sentence cites ({label}) [{rval}] whereas [{rval}] is dated {ent_year}."
    return ""


def analyze_claims_and_parity(chunks: list[dict[str, Any]], ref_entries: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    atomic_claims: list[dict[str, Any]] = []
    alignments: list[dict[str, Any]] = []
    cid_counter = 0

    for ch in chunks:
        sec_low, fname_low = ch["section"].lower(), ch["file"].lower()
        if "reference" in sec_low or "bibliography" in sec_low or "参考文献" in ch["section"] or any(k in fname_low for k in ("source", "evidence", "excerpt", ".bib", ".ris")):
            continue

        for sent in split_sentences(ch["text"]):
            if re.match(r"^(?:\[\d+\]|\d+\.)\s+[A-Z]", sent):
                continue
            bracket_refs = [str(n) for m in BRACKET_CITE_RE.finditer(sent) for n in expand_bracket_nums(m.group(1))]
            ay_refs = [m.group(1) for m in AUTHOR_YEAR_RE.finditer(sent)]
            for nm in NARRATIVE_AY_RE.finditer(sent):
                cand = f"{nm.group(1)}, {nm.group(2)}"
                if not any(nm.group(1).split()[0].lower() in x.lower() and nm.group(2) in x for x in ay_refs):
                    ay_refs.append(cand)
            has_quant = bool(SAMPLE_NUM_RE.search(sent) or NUM_UNIT_RE.search(sent))
            if not (bracket_refs or ay_refs or has_quant):
                continue

            seen_rk: set[tuple[str, str]] = set()
            refs_to_check = [x for x in ([("numeric", r) for r in bracket_refs] + [("author_year", r) for r in ay_refs]) if not (x in seen_rk or seen_rk.add(x))] or [("uncited", "NONE")]

            for rkind, rval in refs_to_check:
                cid_counter += 1
                claim_id = f"CLM-{cid_counter:03d}"
                num_prof, direction, scope = extract_numbers_profile(sent), infer_direction(sent), infer_scope(sent)
                atomic_claims.append({
                    "claim_id": claim_id, "locator": ch["locator"], "file": ch["file"], "section": ch["section"],
                    "page": ch["page"], "paragraph": ch["index"], "sentence": sent, "ref_kind": rkind,
                    "cited_ref": rval, "numbers": num_prof, "direction_polarity": direction,
                    "scope_level": scope, "laundering_cue": bool(LAUNDERING_RE.search(sent)),
                })
                if rkind == "uncited":
                    continue

                matched_ent: dict[str, Any] | None = None
                misattribution_issue = ""
                if rkind == "numeric":
                    if (matched_ent := ref_entries.get(rval)):
                        if (adj_ay := re.search(rf"\(([A-Z][A-Za-z\-]+)(?:\s+et\s+al\.)?,\s*((?:19|20)\d{{2}})\)\s*\[[^\]]*\b{re.escape(rval)}\b", sent)):
                            misattribution_issue = _check_ay_mismatch(adj_ay.group(1).lower(), adj_ay.group(2), f"{adj_ay.group(1)}, {adj_ay.group(2)}", rval, matched_ent, True)
                        elif len(bracket_refs) == 1 and len(ay_refs) == 1:
                            am, ym = re.match(r"([A-Z][A-Za-z\-]+)", ay_refs[0]), YEAR_RE.search(ay_refs[0])
                            misattribution_issue = _check_ay_mismatch(am.group(1).lower() if am else "", ym.group(1) if ym else "", ay_refs[0], rval, matched_ent, False)
                elif rkind == "author_year":
                    am, ym = re.match(r"([A-Z][A-Za-z\-]+)", rval), YEAR_RE.search(rval)
                    c_auth, c_year = (am.group(1).lower() if am else ""), (ym.group(1) if ym else "")
                    for ent in ref_entries.values():
                        if c_auth and c_auth in (ent.get("authors", "") + " " + ent.get("raw_text", "")).lower():
                            matched_ent = ent
                            if c_year and ent.get("year") and c_year != ent["year"]:
                                misattribution_issue = f"Author-year mismatch: in-text cites ({rval}) but bibliography lists year {ent['year']}."
                            break

                parity_flags, basis_parts = [], []
                verdict, vstatus, category, severity = "unable_to_determine", "pending_review", "insufficient_evidence", "minor"

                if matched_ent is None:
                    parity_flags.append("orphan_missing_reference")
                    basis_parts.append(f"Cited reference {rval!r} is absent from the bibliography/reference list.")
                    verdict, vstatus, category, severity = "unsupported", "verified_defect", ("factual_error" if rkind == "numeric" else "insufficient_evidence"), "major"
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
                    elif tier == "erratum" and not ERRATUM_RE.search(sent):
                        parity_flags.append("erratum_notice")
                        basis_parts.append(f"Cited source [{rval}] carries an Erratum/Corrigendum notice not disclosed in claim.")
                    if (tier == "secondary_review" and (has_quant or direction != "neutral")) or re.search(rf"(?:as\s+cited\s+in|cited\s+by|as\s+reviewed\s+in|reviewed\s+in|quoted\s+by|quoted\s+in|apud|via)\s*(?:\[{re.escape(rval)}\]|\({re.escape(rval)}\))", sent, re.I):
                        parity_flags.append("secondary_citation_laundering")
                        basis_parts.append(f"Claim relies on secondary citation/review ([{rval}]) without verifying the primary study.")

                    if (ev_txt := matched_ent.get("evidence_text", "").strip()):
                        c_toks = content_tokens(sent)
                        overlap = len(c_toks & content_tokens(ev_txt)) / max(len(c_toks), 1)
                        src_prof, src_dir, src_scope = extract_numbers_profile(ev_txt), infer_direction(ev_txt), infer_scope(ev_txt, is_source=True)

                        if (direction == "positive_increase" and src_dir in ("negative_decrease", "null_no_effect")) or (direction == "negative_decrease" and src_dir in ("positive_increase", "null_no_effect")) or (direction == "null_no_effect" and src_dir in ("positive_increase", "negative_decrease")):
                            parity_flags.append("direction_flip")
                            basis_parts.append(f"Statistical/effect direction flipped: claim implies {direction} whereas source states {src_dir}.")
                        if overlap >= 0.12 and bool(NEGATION_TOKEN_RE.search(NEGATED_HUMAN_RE.sub("", sent))) != bool(NEGATION_TOKEN_RE.search(NEGATED_HUMAN_RE.sub("", ev_txt))) and "direction_flip" not in parity_flags:
                            parity_flags.append("negation_flip")
                            basis_parts.append("Quote-drift negation mismatch between manuscript claim and source excerpt.")
                        if (cond_m := CONDITION_CLAUSE_RE.search(ev_txt)) and overlap >= 0.12:
                            cond_str, sent_low = (cond_m.group(1) or cond_m.group(2) or "").strip(), sent.lower()
                            thresh_toks = re.findall(r"[<>≤≥]=?\s*\d+(?:\.\d+)?|\bph\b", cond_str.lower())
                            if thresh_toks:
                                missing_req = any(tt not in sent_low for tt in thresh_toks)
                            else:
                                cond_toks = content_tokens(cond_str) - {"buffer", "solution", "media", "water", "assay", "study", "group", "cells", "mice", "rats", "patients", "subjects"}
                                missing_req = bool(cond_toks) and not any(ct in sent_low for ct in cond_toks)
                            if missing_req:
                                parity_flags.append("dropped_condition")
                                basis_parts.append(f"Quote-drift dropped qualifying source condition: {cond_m.group(0).strip()!r}.")
                        if num_prof["percentages"] and src_prof["percentages"] and not any(abs(a - b) <= 0.2 for a in num_prof["percentages"] for b in src_prof["percentages"]):
                            parity_flags.append("numeric_pct_mismatch")
                            basis_parts.append(f"Percentage mismatch: claim reports {num_prof['percentages']}% vs source {src_prof['percentages']}%.")
                        if num_prof["p_values"] and src_prof["p_values"] and any(op in ("<", "=") and val <= 0.05 for op, val in num_prof["p_values"]) and any(op in ("=", ">") and val > 0.05 for op, val in src_prof["p_values"]):
                            parity_flags.append("pvalue_significance_mismatch")
                            basis_parts.append(f"P-value contradiction: claim states {num_prof['p_values']} vs source {src_prof['p_values']}.")
                        if num_prof["num_units"] and src_prof["num_units"]:
                            c_units, s_units = {u for _, u in num_prof["num_units"]}, {u for _, u in src_prof["num_units"]}
                            if c_units != s_units:
                                parity_flags.append("unit_mismatch")
                                basis_parts.append(f"Unit mismatch: claim uses {sorted(c_units)} vs source {sorted(s_units)}.")
                            else:
                                for cv, cu in num_prof["num_units"]:
                                    s_vals = [sv for sv, su in src_prof["num_units"] if su == cu]
                                    if s_vals and not any(abs(cv - sv) <= max(0.05, 0.02 * abs(sv)) for sv in s_vals):
                                        parity_flags.append("numeric_value_mismatch")
                                        basis_parts.append(f"Numeric value mismatch for unit {cu}: claim reports {cv} vs source {s_vals}.")
                                        break
                        if num_prof["stat_metrics"] and src_prof["stat_metrics"] and set(num_prof["stat_metrics"]) != set(src_prof["stat_metrics"]):
                            parity_flags.append("statistical_metric_swap")
                            basis_parts.append(f"Statistical metric swap: claim uses {sorted(set(num_prof['stat_metrics']))} vs source {sorted(set(src_prof['stat_metrics']))}.")
                        if src_scope in ("in_vitro", "animal_preclinical", "subgroup_or_pilot") and scope == "human_clinical_or_causal":
                            parity_flags.append("scope_inflation")
                            basis_parts.append(f"Scope inflation: source evidence is {src_scope} while claim generalizes to {scope}.")
                        elif NARROW_POP_RE.search(ev_txt) and BROAD_POP_RE.search(sent):
                            parity_flags.append("scope_inflation")
                            basis_parts.append("Population extrapolation: source studied a restricted group while claim generalizes to all patients/general population.")
                        if OBS_SOURCE_RE.search(ev_txt) and not re.search(r"\b(?:randomized|RCT|placebo-controlled)\b", ev_txt, re.I) and CAUSAL_CLAIM_RE.search(sent):
                            parity_flags.append("causal_extrapolation")
                            basis_parts.append("Unsupported causal extrapolation from observational/correlational source evidence.")

                        if any(f in parity_flags for f in ("retracted_source_cited", "direction_flip", "negation_flip", "numeric_pct_mismatch", "pvalue_significance_mismatch", "unit_mismatch", "numeric_value_mismatch", "statistical_metric_swap")):
                            verdict, vstatus, category = "unsupported", "verified_defect", "factual_error"
                            severity = "critical" if any(f in parity_flags for f in ("retracted_source_cited", "direction_flip", "negation_flip", "pvalue_significance_mismatch")) else "major"
                        elif any(f in parity_flags for f in ("scope_inflation", "causal_extrapolation", "dropped_condition", "secondary_citation_laundering", "preprint_cited_as_settled", "erratum_notice", "citation_misattribution")):
                            verdict = "partial_support" if "citation_misattribution" not in parity_flags else "unsupported"
                            vstatus, severity = "verified_defect", "major"
                            category = "factual_error" if "citation_misattribution" in parity_flags else "insufficient_evidence"
                        elif overlap >= 0.12 or not parity_flags:
                            verdict, vstatus, category, severity = "full_support", "passed", "passed", "info"
                            basis_parts.append("Provided source excerpt aligns in entity, numeric values, direction, and scope.")
                    else:
                        if any(f in parity_flags for f in ("retracted_source_cited", "citation_misattribution")):
                            verdict, vstatus, category = "unsupported", "verified_defect", "factual_error"
                            severity = "critical" if "retracted_source_cited" in parity_flags else "minor"
                        elif any(f in parity_flags for f in ("secondary_citation_laundering", "preprint_cited_as_settled", "erratum_notice")):
                            verdict, vstatus, category, severity = "partial_support", "verified_defect", "insufficient_evidence", "major"
                        else:
                            basis_parts.append(f"Full text of reference [{rval}] is not provided in /input/; marked pending_review.")

                alignments.append({
                    "claim_id": claim_id, "cited_ref": rval, "ref_kind": rkind, "locator": ch["locator"],
                    "file": ch["file"], "section": ch["section"], "page": ch["page"], "paragraph": ch["index"], "sentence": sent,
                    "matched_ref_locator": matched_ent.get("evidence_locator") or matched_ent.get("locator") if matched_ent else "",
                    "matched_ref_file": matched_ent.get("evidence_file") or matched_ent.get("source_file") if matched_ent else "",
                    "matched_ref_excerpt": (matched_ent.get("evidence_text") or matched_ent.get("raw_text") or "")[:300] if matched_ent else "",
                    "parity_flags": parity_flags, "suggested_verdict": verdict, "verification_status": vstatus,
                    "category": category, "severity": severity, "judgment_basis": " ".join(basis_parts).strip(),
                })
    return atomic_claims, alignments


def detect_cross_section_numeric_conflicts(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sample_mentions, pval_mentions = [], []
    for ch in chunks:
        sec_low, fname_low = ch["section"].lower(), ch["file"].lower()
        if "reference" in sec_low or "bibliography" in sec_low or any(k in fname_low for k in ("source", "evidence", ".bib", ".ris")):
            continue
        for sent in split_sentences(ch["text"]):
            base = {"section": ch["section"], "locator": ch["locator"], "file": ch["file"], "page": ch["page"], "paragraph": ch["index"], "quote": sent}
            for m in SAMPLE_SIZE_RE.finditer(sent):
                if (val := int(m.group(1).replace(",", ""))) >= 5:
                    sample_mentions.append({**base, "val": val})
            for op, pval in PVAL_RE.findall(sent):
                pval_mentions.append({**base, "op": op, "val": float(pval)})

    def mk_conflict(ctype: str, a: dict[str, Any], b: dict[str, Any], detail: str) -> dict[str, Any]:
        return {
            "conflict_type": ctype, "locator_a": a["locator"], "quote_a": a["quote"],
            "locator_b": b["locator"], "quote_b": b["quote"], "file": b["file"],
            "section": b["section"], "page": b["page"], "paragraph": b["paragraph"], "detail": detail,
        }

    conflicts: list[dict[str, Any]] = []
    abs_n = [m for m in sample_mentions if "abstract" in m["section"].lower() or "摘要" in m["section"]]
    meth_n = [m for m in sample_mentions if any(k in m["section"].lower() for k in ("method", "result", "table", "方法", "结果"))]
    if abs_n and meth_n:
        a0 = abs_n[0]
        for m0 in meth_n:
            if a0["val"] != m0["val"] and "subgroup" not in m0["quote"].lower() and "arm" not in m0["quote"].lower():
                conflicts.append(mk_conflict("sample_size_contradiction", a0, m0, f"Abstract reports N={a0['val']} whereas {m0['section']} reports n={m0['val']} without reconciliation."))
                break
    sig_p = [p for p in pval_mentions if p["op"] in ("<", "=") and p["val"] <= 0.05]
    nonsig_p = [p for p in pval_mentions if p["op"] in ("=", ">") and p["val"] > 0.05]
    if sig_p and nonsig_p and sig_p[0]["section"] != nonsig_p[0]["section"]:
        s0, n0 = sig_p[0], nonsig_p[0]
        conflicts.append(mk_conflict("statistical_significance_contradiction", s0, n0, f"{s0['section']} claims significant p{s0['op']}{s0['val']} while {n0['section']} reports p{n0['op']}{n0['val']}."))
    return conflicts


def audit_academic_norms(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    found: dict[str, list[dict[str, str]]] = {k: [] for k in NORMS_PATTERNS}
    for ch in chunks:
        if any(k in ch["file"].lower() for k in ("source", "evidence", ".bib", ".ris")):
            continue
        for key, pat in NORMS_PATTERNS.items():
            if pat.search(ch["text"]):
                found[key].append({"locator": ch["locator"], "file": ch["file"], "section": ch["section"], "quote": ch["text"][:220]})
    return {"found": found, "missing_norms": [k for k, v in found.items() if not v]}


def inspect_case(case_json_path: Path, task_md_path: Path | None, input_dir: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    base_dir = input_dir or case_json_path.parent
    if task_md_path is None and (base_dir / "task.md").exists():
        task_md_path = base_dir / "task.md"
    task_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path and task_md_path.exists() else ""

    files_meta, chunks, scanned_warnings = [], [], []
    for mpath in discover_materials(case_data, base_dir):
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf, max_pages, scanned_pages, ext_status = mpath.suffix.lower(), None, [], "ok"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status = extract_pdf_pages(mpath)
            if ext_status != "ok":
                scanned_warnings.append(f"{rel}: {ext_status} (scanned_pages={scanned_pages})")
        elif suf == ".docx":
            recs = extract_docx_text(mpath)
        elif suf in {".txt", ".md", ".tex", ".bib", ".ris", ".csv", ".json", ".jsonl", ".tsv", ".xml"}:
            recs = extract_plain_records(mpath)
        else:
            recs, ext_status = [], f"unsupported_binary_or_format:{suf}"
            scanned_warnings.append(f"{rel}: {ext_status}")

        current_section = "Document"
        for rec in recs:
            first_line = rec["text"].splitlines()[0].strip() if rec["text"] else ""
            if len(first_line) <= 120 and SECTION_RE.match(first_line):
                current_section = re.sub(r"^#{1,4}\s*", "", first_line).strip()
            page_tag = f"P{rec['page']}" if rec["page"] is not None else "P-"
            chunks.append({
                "locator": f"{rel}#{page_tag}:Sec:{current_section}:{rec['kind']}{rec['index']}",
                "file": rel, "page": rec["page"], "section": current_section,
                "kind": rec["kind"], "index": rec["index"], "text": rec["text"],
            })
        files_meta.append({
            "file": rel, "suffix": suf, "bytes": mpath.stat().st_size, "max_pages": max_pages,
            "scanned_pages": scanned_pages, "extraction_status": ext_status,
            "chunk_count": sum(1 for c in chunks if c["file"] == rel),
        })

    refs_map, ref_entries = parse_references_and_sources(chunks)
    cited_nums, author_year_cites, dois_found, reliability_cues, numeric_by_section, norms_cues = set(), [], set(), [], {}, []
    for ch in chunks:
        sec_low = ch["section"].lower()
        is_ref_sec = "reference" in sec_low or "bibliography" in sec_low or "参考文献" in ch["section"]
        if not is_ref_sec and not any(k in ch["file"].lower() for k in ("source", "evidence", ".bib", ".ris")):
            for m in BRACKET_CITE_RE.finditer(ch["text"]):
                cited_nums.update(expand_bracket_nums(m.group(1)))
            for m in AUTHOR_YEAR_RE.finditer(ch["text"]):
                author_year_cites.append({"locator": ch["locator"], "citation": m.group(1)})
        for m in DOI_RE.finditer(ch["text"]):
            dois_found.add(m.group(0).rstrip(".,;)"))
        for pat in (PREPRINT_RE, RETRACTION_RE, ERRATUM_RE):
            for m in pat.finditer(ch["text"]):
                reliability_cues.append({"locator": ch["locator"], "signal": m.group(0), "excerpt": ch["text"][:220]})
        if (nums := SAMPLE_NUM_RE.findall(ch["text"])):
            numeric_by_section.setdefault(ch["section"], []).append({"locator": ch["locator"], "tokens": ", ".join(nums[:12])})
        if any(p.search(ch["text"]) for p in NORMS_PATTERNS.values()):
            norms_cues.append({"locator": ch["locator"], "section": ch["section"], "excerpt": ch["text"][:200]})

    defined_ref_nums = {int(k) for k in refs_map if k.isdigit()}
    atomic_claims, alignments = analyze_claims_and_parity(chunks, ref_entries)
    cross_conflicts, norms_audit = detect_cross_section_numeric_conflicts(chunks), audit_academic_norms(chunks)
    has_incomplete = bool(scanned_warnings) or len(files_meta) == 0
    has_pending = any(a["suggested_verdict"] == "unable_to_determine" for a in alignments)
    rec_status = {
        "code": "partial" if (has_incomplete or has_pending) else "success",
        "reason": "Incomplete extraction or unprovided external reference texts require pending_review." if (has_incomplete or has_pending) else "All local materials readable and all cited claims verified against provided sources.",
    }

    inspection = {
        "case_id": case_data.get("case_id", ""), "task_excerpt": task_text[:1000],
        "output_contract": case_data.get("output_contract", {}), "review_facets": case_data.get("review_facets", []),
        "materials_count": len(files_meta), "files": files_meta, "extraction_warnings": scanned_warnings,
        "has_incomplete_extraction": has_incomplete,
        "citation_audit": {
            "in_text_numeric_citations": sorted(cited_nums), "defined_reference_numbers": sorted(defined_ref_nums),
            "orphan_numeric_citations": sorted(cited_nums - defined_ref_nums) if defined_ref_nums else sorted(cited_nums),
            "uncited_references": sorted(defined_ref_nums - cited_nums),
            "author_year_citations_count": len(author_year_cites), "author_year_citations_sample": author_year_cites[:25],
            "dois_detected": sorted(dois_found), "references_count": len(refs_map),
        },
        "source_reliability_cues": reliability_cues[:40], "numeric_mentions_by_section": numeric_by_section,
        "norms_cues": norms_cues[:25], "atomic_claims": atomic_claims, "citation_claim_alignments": alignments,
        "cross_section_numeric_conflicts": cross_conflicts, "norms_audit": norms_audit,
        "recommended_status": rec_status, "status": rec_status["code"],
    }
    source_index = {"case_id": case_data.get("case_id", ""), "files": files_meta, "references": refs_map, "reference_entries": ref_entries, "chunks": chunks}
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
